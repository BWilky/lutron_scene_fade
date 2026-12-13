"""Home Assistant side: load scenes, map them to entities, drive the fade engine."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any

import aiohttp

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_SUPPORTED_COLOR_MODES, ATTR_TRANSITION, brightness_supported
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, SERVICE_TURN_ON, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    COMMAND_SPACING,
    DOMAIN,
    EVENT_FINISHED,
    EVENT_RELEASED,
    FETCH_TIMEOUT,
    LOAD_RETRY_DELAYS,
    LUTRON_DOMAIN,
    OVERRIDE_TOLERANCE,
)
from .dbxml import ButtonScene, GOTO_LEVEL, Output, Ra2Database, parse_dbxml
from .fader import FadeJob, FadeManager
from .planner import Step, brightness_to_pct, pct_to_brightness, plan_dimmed, plan_switched

_LOGGER = logging.getLogger(__name__)


@dataclass
class FadeOptions:
    duration: float
    curve: str
    min_step: float
    min_interval: float
    max_interval: float
    include_trim: bool = False


class FadeRuntime:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, host: str, guid: str | None) -> None:
        self.hass = hass
        self.entry = entry
        self.host = host
        self.guid = guid or ""
        self.db: Ra2Database | None = None
        self._unsubs: dict[int, Any] = {}
        self.manager = FadeManager(
            self._async_send,
            clock=hass.loop.time,
            sleep=asyncio.sleep,
            spacing=COMMAND_SPACING,
            tolerance=OVERRIDE_TOLERANCE,
            on_release=self._on_release,
            on_finish=self._on_finish,
            on_job_end=self._on_job_end,
        )

    # -- loading -----------------------------------------------------------

    async def async_fetch(self) -> bytes:
        session = async_get_clientsession(self.hass)
        async with session.get(
            f"http://{self.host}/DbXmlInfo.xml",
            timeout=aiohttp.ClientTimeout(total=FETCH_TIMEOUT),
        ) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def async_load(self) -> Ra2Database:
        data = await self.async_fetch()
        db = await self.hass.async_add_executor_job(parse_dbxml, data)
        if not self.guid:
            self.guid = db.guid
        elif db.guid and db.guid != self.guid:
            _LOGGER.warning("Repeater GUID %s differs from the lutron entry's %s", db.guid, self.guid)
        self.db = db
        _LOGGER.info("Loaded %d button scenes and %d outputs from %s", len(db.scenes), len(db.outputs), self.host)
        return db

    async def async_load_with_retry(self) -> None:
        for attempt, delay in enumerate((0, *LOAD_RETRY_DELAYS)):
            if delay:
                await asyncio.sleep(delay)
            try:
                await self.async_load()
                return
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                _LOGGER.warning("Loading DbXmlInfo.xml from %s failed (attempt %d): %s", self.host, attempt + 1, err)
        _LOGGER.error("Giving up loading scenes; call %s.reload once the repeater is reachable", DOMAIN)

    # -- lookups -----------------------------------------------------------

    def _require_db(self) -> Ra2Database:
        if self.db is None:
            raise ServiceValidationError(
                "Lutron scenes are not loaded yet. Wait for startup or call lutron_scene_fade.reload."
            )
        return self.db

    def resolve_scene(self, scene_entity_id: str) -> ButtonScene:
        db = self._require_db()
        entry = er.async_get(self.hass).async_get(scene_entity_id)
        if entry is None or entry.platform != LUTRON_DOMAIN:
            raise ServiceValidationError(f"{scene_entity_id} is not a Lutron (RadioRA 2) scene entity")
        button_uuid = entry.unique_id.rsplit("_", 1)[-1]
        scene = db.scene_by_button_uuid(button_uuid, "Press")
        if scene is None:
            raise ServiceValidationError(
                f"{scene_entity_id} (button UUID {button_uuid}) has no level programming in DbXmlInfo.xml"
            )
        return scene

    def output_entity(self, output: Output) -> str | None:
        registry = er.async_get(self.hass)
        unique_id = f"{self.guid}_{output.uuid}"
        for domain in ("light", "switch"):
            if entity_id := registry.async_get_entity_id(domain, LUTRON_DOMAIN, unique_id):
                return entity_id
        for state in self.hass.states.async_all("light"):  # fallback: attribute set by the lutron integration
            if state.attributes.get("lutron_integration_id") == output.integration_id:
                return state.entity_id
        return None

    @staticmethod
    def _is_dimmable(state: State) -> bool:
        return state.domain == "light" and brightness_supported(state.attributes.get(ATTR_SUPPORTED_COLOR_MODES))

    @staticmethod
    def brightness_of(state: State | None) -> int | None:
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        if state.state == STATE_OFF:
            return 0
        if state.state == STATE_ON:
            value = state.attributes.get(ATTR_BRIGHTNESS)
            return 255 if value is None else int(value)
        return None

    # -- fading ------------------------------------------------------------

    def scene_details(self, scene: ButtonScene, include_trim: bool = False) -> dict[str, Any]:
        db = self._require_db()
        loads = []
        for assignment in scene.assignments:
            output = db.outputs.get(assignment.output_id)
            loads.append(
                {
                    "output_id": assignment.output_id,
                    "name": output.name if output else None,
                    "entity_id": self.output_entity(output) if output else None,
                    "level": assignment.level,
                    "kind": assignment.kind,
                    "used": assignment.kind == GOTO_LEVEL or include_trim,
                }
            )
        return {
            "label": scene.label,
            "keypad_integration_id": scene.device_id,
            "button": scene.component,
            "button_uuid": scene.button_uuid,
            "programmed_fade_s": max((a.fade_s for a in scene.assignments), default=0.0),
            "loads": loads,
        }

    def build_plan(self, scene: ButtonScene, opts: FadeOptions) -> tuple[list[Step], dict[str, int], dict[str, Any]]:
        db = self._require_db()
        steps: list[Step] = []
        starts: dict[str, int] = {}
        outputs_info: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []

        for oid, level in scene.levels(opts.include_trim).items():
            output = db.outputs.get(oid)
            entity_id = self.output_entity(output) if output else None
            state = self.hass.states.get(entity_id) if entity_id else None
            start = self.brightness_of(state)
            if output is None or entity_id is None or state is None or start is None:
                skipped.append({"output_id": oid, "entity_id": entity_id, "reason": "no usable entity"})
                continue
            target = pct_to_brightness(level)
            if self._is_dimmable(state):
                entity_steps = plan_dimmed(
                    entity_id, start, target, opts.duration,
                    curve=opts.curve, min_step=opts.min_step,
                    min_interval=opts.min_interval, max_interval=opts.max_interval,
                )
            else:
                entity_steps = plan_switched(entity_id, state.domain, start > 0, target > 0, opts.duration)
            starts[entity_id] = start
            steps.extend(entity_steps)
            outputs_info.append(
                {
                    "entity_id": entity_id,
                    "from_pct": round(brightness_to_pct(start), 1),
                    "to_pct": round(level, 2),
                    "steps": len(entity_steps),
                    "interval_s": round(entity_steps[0].transition, 1) if entity_steps and entity_steps[0].transition else None,
                }
            )

        summary = {
            "scene": scene.label,
            "duration_s": opts.duration,
            "commands": len(steps),
            "outputs": outputs_info,
            "skipped": skipped,
        }
        return steps, starts, summary

    def start_fade(self, scene: ButtonScene, opts: FadeOptions) -> dict[str, Any]:
        steps, starts, summary = self.build_plan(scene, opts)
        if not steps:
            summary["job_id"] = None
            return summary
        job = FadeJob(label=scene.label, duration=opts.duration, steps=steps, start_levels=starts, context=Context())
        self.manager.start(
            job,
            lambda coro: self.entry.async_create_background_task(self.hass, coro, f"{DOMAIN} job {job.job_id}"),
        )
        self._unsubs[job.job_id] = async_track_state_change_event(
            self.hass, sorted(job.entities), self._state_listener
        )
        summary["job_id"] = job.job_id
        return summary

    async def _async_send(self, step: Step, transition: float, context: Context) -> None:
        data: dict[str, Any] = {ATTR_ENTITY_ID: step.entity_id}
        if step.domain == "light":
            if step.brightness > 0:
                service = SERVICE_TURN_ON
                data[ATTR_BRIGHTNESS] = step.brightness
            else:
                service = SERVICE_TURN_OFF
            if step.transition > 0:
                data[ATTR_TRANSITION] = int(transition)
        else:
            service = SERVICE_TURN_ON if step.brightness > 0 else SERVICE_TURN_OFF
        await self.hass.services.async_call(step.domain, service, data, blocking=True, context=context)

    @callback
    def _state_listener(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if new_state is None:
            return
        self.manager.handle_state(
            event.data["entity_id"],
            self.brightness_of(new_state),
            new_state.context.id,
            new_state.context.parent_id,
        )

    @callback
    def _on_release(self, job: FadeJob, entity_id: str, reason: str) -> None:
        self.hass.bus.async_fire(
            EVENT_RELEASED, {"entity_id": entity_id, "reason": reason, "scene": job.label, "job_id": job.job_id}
        )

    @callback
    def _on_finish(self, job: FadeJob) -> None:
        self.hass.bus.async_fire(
            EVENT_FINISHED, {"scene": job.label, "job_id": job.job_id, "entity_ids": sorted(job.entities)}
        )

    @callback
    def _on_job_end(self, job: FadeJob) -> None:
        if unsub := self._unsubs.pop(job.job_id, None):
            unsub()

    def shutdown(self) -> None:
        self.manager.stop_all()
        for unsub in self._unsubs.values():
            unsub()
        self._unsubs.clear()
