"""Config flow: one confirm step, reusing the existing lutron entry's host."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST

from .const import CONF_LUTRON_ENTRY_ID, DOMAIN, LUTRON_DOMAIN


class LutronSceneFadeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        lutron_entries = self.hass.config_entries.async_entries(LUTRON_DOMAIN)
        if not lutron_entries:
            return self.async_abort(reason="lutron_not_configured")
        lutron_entry = lutron_entries[0]

        if user_input is not None:
            return self.async_create_entry(
                title="Lutron Scene Fade",
                data={CONF_LUTRON_ENTRY_ID: lutron_entry.entry_id},
            )
        return self.async_show_form(
            step_id="user",
            description_placeholders={"host": lutron_entry.data.get(CONF_HOST, "?")},
        )
