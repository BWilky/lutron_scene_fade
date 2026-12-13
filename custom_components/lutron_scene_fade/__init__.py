"""Lutron Scene Fade: fade RadioRA 2 keypad scenes over long periods.

Reads each keypad button's programmed levels from the main repeater's
DbXmlInfo.xml, then ramps every light in the scene toward its level with a
chain of short Lutron glides, sent through Home Assistant's own lutron
light/switch entities.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import CONF_LUTRON_ENTRY_ID, DOMAIN, LUTRON_DOMAIN
from .runtime import FadeRuntime
from .services import async_register_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type LutronSceneFadeConfigEntry = ConfigEntry[FadeRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LutronSceneFadeConfigEntry) -> bool:
    lutron_entry = hass.config_entries.async_get_entry(entry.data.get(CONF_LUTRON_ENTRY_ID, ""))
    if lutron_entry is None:
        candidates = hass.config_entries.async_entries(LUTRON_DOMAIN)
        lutron_entry = candidates[0] if candidates else None
    if lutron_entry is None or CONF_HOST not in lutron_entry.data:
        raise ConfigEntryError("The Lutron (RadioRA 2) integration must be set up first")

    runtime = FadeRuntime(hass, entry, lutron_entry.data[CONF_HOST], lutron_entry.unique_id)
    entry.runtime_data = runtime
    # The repeater can take ~30 s to build the XML; don't hold up startup.
    entry.async_create_background_task(hass, runtime.async_load_with_retry(), f"{DOMAIN} load scenes")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LutronSceneFadeConfigEntry) -> bool:
    entry.runtime_data.shutdown()
    return True
