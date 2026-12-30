"""Sync device clock (same frame as the app's sendLocalTime)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import JebaoEntity
from .protocol import PRODUCT_DOSER_56, clock_values


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    entities: list[ButtonEntity] = [JebaoSyncClock(c, entry, "sync_clock")]
    if c.client.schema.product_key == PRODUCT_DOSER_56:
        entities.extend(
            JebaoDoserDoseButton(c, entry, channel) for channel in range(1, 9)
        )
    async_add_entities(entities)


class JebaoDoserDoseButton(JebaoEntity, ButtonEntity):
    """Trigger a fresh manual run by creating a rising edge on a channel flag."""

    _attr_icon = "mdi:water-pump"

    def __init__(self, coordinator, entry: ConfigEntry, channel: int) -> None:
        super().__init__(coordinator, entry, f"doser_dose_{channel}")
        self._channel = channel
        self._attribute = f"channe{channel}"
        self._requires = ("switch", "channelTTL", self._attribute)

    @property
    def available(self) -> bool:
        return super().available and self._channel <= int(self.data.get("channelTTL", 0))

    async def async_press(self) -> None:
        if not self.data.get("switch"):
            raise HomeAssistantError("Turn on Doser power before starting a channel")
        if self.data.get(self._attribute):
            await self._write([{self._attribute: False}], {self._attribute: False})
        await self._write([{self._attribute: True}], {self._attribute: True})


class JebaoSyncClock(JebaoEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-check-outline"

    async def async_press(self) -> None:
        now = dt_util.now()
        vals = clock_values(now.year, now.month, now.day, now.hour, now.minute, now.second)
        await self._write([vals], {"YMDData": vals["YMDData"].hex()})
