"""Service handlers for Lutron Scene Fade."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_CURVE,
    ATTR_DURATION,
    ATTR_INCLUDE_TRIM,
    ATTR_MAX_INTERVAL,
    ATTR_MIN_INTERVAL,
    ATTR_MIN_STEP,
    ATTR_SCENE,
    DEFAULT_CURVE,
    DEFAULT_MAX_INTERVAL,
    DEFAULT_MIN_INTERVAL,
    DEFAULT_MIN_STEP,
    DOMAIN,
    SERVICE_FADE_TO_SCENE,
    SERVICE_GET_SCENE,
    SERVICE_RELOAD,
    SERVICE_STOP,
)
from .planner import CURVES
from .runtime import FadeOptions, FadeRuntime

_seconds = vol.All(vol.Coerce(float), vol.Range(min=1, max=3600))

FADE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_SCENE): cv.entity_domain("scene"),
        vol.Required(ATTR_DURATION): cv.positive_time_period,
        vol.Optional(ATTR_CURVE, default=DEFAULT_CURVE): vol.In(list(CURVES)),
        vol.Optional(ATTR_MIN_STEP, default=DEFAULT_MIN_STEP): vol.All(vol.Coerce(float), vol.Range(min=0.4, max=25)),
        vol.Optional(ATTR_MIN_INTERVAL, default=DEFAULT_MIN_INTERVAL): _seconds,
        vol.Optional(ATTR_MAX_INTERVAL, default=DEFAULT_MAX_INTERVAL): _seconds,
        vol.Optional(ATTR_INCLUDE_TRIM, default=False): cv.boolean,
    }
)
STOP_SCHEMA = vol.Schema({vol.Optional(ATTR_ENTITY_ID): cv.entity_ids})
GET_SCENE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_SCENE): cv.entity_domain("scene"),
        vol.Optional(ATTR_INCLUDE_TRIM, default=False): cv.boolean,
    }
)


def _runtime(hass: HomeAssistant) -> FadeRuntime:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("Lutron Scene Fade is not set up")


def async_register_services(hass: HomeAssistant) -> None:
    async def fade_to_scene(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        opts = FadeOptions(
            duration=call.data[ATTR_DURATION].total_seconds(),
            curve=call.data[ATTR_CURVE],
            min_step=call.data[ATTR_MIN_STEP],
            min_interval=call.data[ATTR_MIN_INTERVAL],
            max_interval=call.data[ATTR_MAX_INTERVAL],
            include_trim=call.data[ATTR_INCLUDE_TRIM],
        )
        if opts.min_interval > opts.max_interval:
            raise ServiceValidationError("min_interval must not be larger than max_interval")
        scene = runtime.resolve_scene(call.data[ATTR_SCENE])
        summary = runtime.start_fade(scene, opts)
        return summary if call.return_response else None

    async def stop(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        stopped = runtime.manager.stop(call.data.get(ATTR_ENTITY_ID))
        return {"stopped": stopped} if call.return_response else None

    async def get_scene(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        scene = runtime.resolve_scene(call.data[ATTR_SCENE])
        details = runtime.scene_details(scene, call.data[ATTR_INCLUDE_TRIM])
        details["active_fades"] = [job.summary(hass.loop.time()) for job in runtime.manager.jobs]
        return details

    async def reload(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        try:
            db = await runtime.async_load()
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Could not load DbXmlInfo.xml from {runtime.host}: {err}") from err
        result: dict[str, Any] = {"scenes": len(db.scenes), "outputs": len(db.outputs)}
        return result if call.return_response else None

    hass.services.async_register(
        DOMAIN, SERVICE_FADE_TO_SCENE, fade_to_scene, schema=FADE_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, SERVICE_STOP, stop, schema=STOP_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, SERVICE_GET_SCENE, get_scene, schema=GET_SCENE_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(DOMAIN, SERVICE_RELOAD, reload, supports_response=SupportsResponse.OPTIONAL)
