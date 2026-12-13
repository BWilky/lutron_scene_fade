"""End-to-end in a real (test) Home Assistant: no Lutron hardware, light services are mocked."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant import config_entries
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.lutron_scene_fade.const import CONF_LUTRON_ENTRY_ID, DOMAIN, EVENT_FINISHED, EVENT_RELEASED
from custom_components.lutron_scene_fade.runtime import FadeRuntime

from .fixture_dbxml import FIXTURE, GUID
from .test_fader import FakeClock

DIMMABLE = {"supported_color_modes": ["brightness"], "color_mode": "brightness"}


@pytest.fixture
async def setup(hass: HomeAssistant):
    lutron = MockConfigEntry(domain="lutron", data={"host": "10.0.0.24", "username": "u", "password": "p"}, unique_id=GUID)
    lutron.add_to_hass(hass)
    reg = er.async_get(hass)
    for domain, uid, obj in [
        ("light", "1903", "sconces"),
        ("light", "1904", "cans"),
        ("switch", "1905", "sign"),
        ("scene", "7679", "kp_store_phantom_bright"),
        ("scene", "11", "enclosure_device_001_int_full"),
    ]:
        reg.async_get_or_create(domain, "lutron", f"{GUID}_{uid}", suggested_object_id=obj, config_entry=lutron)
    hass.states.async_set("light.sconces", "off", DIMMABLE)
    hass.states.async_set("light.cans", "on", {**DIMMABLE, "brightness": 255})
    hass.states.async_set("switch.sign", "off")

    calls = {
        ("light", "turn_on"): async_mock_service(hass, "light", "turn_on"),
        ("light", "turn_off"): async_mock_service(hass, "light", "turn_off"),
        ("switch", "turn_on"): async_mock_service(hass, "switch", "turn_on"),
        ("switch", "turn_off"): async_mock_service(hass, "switch", "turn_off"),
    }

    entry = MockConfigEntry(domain=DOMAIN, data={CONF_LUTRON_ENTRY_ID: lutron.entry_id}, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    with patch.object(FadeRuntime, "async_fetch", return_value=FIXTURE.encode()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    runtime: FadeRuntime = entry.runtime_data
    clock = FakeClock()
    runtime.manager._clock = clock
    runtime.manager._sleep = clock.sleep
    return SimpleNamespace(entry=entry, runtime=runtime, calls=calls, clock=clock)


async def test_config_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "lutron_not_configured"

    MockConfigEntry(domain="lutron", data={"host": "10.0.0.24"}, unique_id=GUID).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch.object(FadeRuntime, "async_fetch", return_value=FIXTURE.encode()):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_get_scene(hass: HomeAssistant, setup):
    resp = await hass.services.async_call(
        DOMAIN, "get_scene", {"scene": "scene.kp_store_phantom_bright"}, blocking=True, return_response=True
    )
    assert resp["label"] == "Store / KP_STORE_PHANTOM / Bright"
    assert {l["entity_id"]: l["level"] for l in resp["loads"]} == {
        "light.sconces": 60.0, "light.cans": 50.0, "switch.sign": 100.0
    }
    assert resp["programmed_fade_s"] == 2.0


async def test_fade_to_scene_end_to_end(hass: HomeAssistant, setup):
    finished = []
    hass.bus.async_listen(EVENT_FINISHED, lambda e: finished.append(e.data))

    summary = await hass.services.async_call(
        DOMAIN,
        "fade_to_scene",
        {"scene": "scene.kp_store_phantom_bright", "duration": {"minutes": 30}},
        blocking=True,
        return_response=True,
    )
    by_entity = {o["entity_id"]: o for o in summary["outputs"]}
    assert by_entity["light.sconces"]["to_pct"] == 60.0 and by_entity["light.sconces"]["from_pct"] == 0.0
    assert by_entity["light.cans"]["interval_s"] == 36.0  # 50% change -> 1% per 36 s
    assert summary["skipped"] == []

    job = setup.runtime.manager.jobs[0]
    await job.task
    await hass.async_block_till_done()

    on = setup.calls[("light", "turn_on")]
    sconces = [c.data for c in on if c.data["entity_id"] == "light.sconces"]
    cans = [c.data for c in on if c.data["entity_id"] == "light.cans"]
    assert len(sconces) == 60  # 60% in ~1% glides
    assert [c["brightness"] for c in sconces] == sorted(c["brightness"] for c in sconces)
    assert sconces[-1]["brightness"] == 153 and all(c["transition"] in (29, 30, 31) for c in sconces)  # 60% -> 1% per 30 s
    assert cans[-1]["brightness"] == 128 and all(c["transition"] in (35, 36, 37) for c in cans)
    assert [c["brightness"] for c in cans] == sorted((c["brightness"] for c in cans), reverse=True)
    assert [c.data["entity_id"] for c in setup.calls[("switch", "turn_on")]] == ["switch.sign"]
    assert setup.calls[("light", "turn_off")] == []
    assert finished and finished[0]["scene"] == "Store / KP_STORE_PHANTOM / Bright"
    assert set(finished[0]["entity_ids"]) == {"light.sconces", "light.cans", "switch.sign"}


async def test_manual_change_releases_light(hass: HomeAssistant, setup):
    released = []
    hass.bus.async_listen(EVENT_RELEASED, lambda e: released.append(e.data))

    # Hold the fade at its first step so we can poke it mid-run.
    gate = __import__("asyncio").Event()
    real_sleep = setup.clock.sleep

    async def gated_sleep(seconds):
        await gate.wait()
        await real_sleep(seconds)

    setup.runtime.manager._sleep = gated_sleep

    await hass.services.async_call(
        DOMAIN, "fade_to_scene", {"scene": "scene.kp_store_phantom_bright", "duration": "00:10:00"}, blocking=True
    )
    await hass.async_block_till_done()
    job = setup.runtime.manager.jobs[0]

    # Lutron echo of a level we sent -> ignored
    sent = job.expected["light.sconces"][-1]
    hass.states.async_set("light.sconces", "on", {**DIMMABLE, "brightness": sent}, context=Context())
    # Someone presses a keypad: cans jump to 10
    hass.states.async_set("light.cans", "on", {**DIMMABLE, "brightness": 10}, context=Context())
    await hass.async_block_till_done()

    assert [r["entity_id"] for r in released] == ["light.cans"] and released[0]["reason"] == "override"
    assert setup.runtime.manager.owner("light.sconces") is job

    gate.set()
    await job.task
    assert all(c.data["entity_id"] != "light.cans" for c in setup.calls[("light", "turn_on")][2:])


async def test_rejects_non_lutron_scene(hass: HomeAssistant, setup):
    from homeassistant.exceptions import ServiceValidationError

    hass.states.async_set("scene.other", "scening")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "fade_to_scene", {"scene": "scene.other", "duration": 60}, blocking=True
        )


async def test_unload_stops_fades(hass: HomeAssistant, setup):
    await hass.services.async_call(
        DOMAIN, "fade_to_scene", {"scene": "scene.kp_store_phantom_bright", "duration": 3600}, blocking=True
    )
    job = setup.runtime.manager.jobs[0]
    assert await hass.config_entries.async_unload(setup.entry.entry_id)
    await hass.async_block_till_done()
    assert job.task.done()
