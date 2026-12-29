"""Feeding end, linkage and device clock sensors."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import JebaoEntity
from .protocol import PRODUCT_DOSER_56, decode_clock


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    if c.client.schema.product_key == PRODUCT_DOSER_56:
        async_add_entities([JebaoDoserProbe(c, entry, "doser_probe")])
        return
    entities: list[SensorEntity] = [
        JebaoFeedEnds(c, entry, "feeding_ends"),
        JebaoClockOffset(c, entry, "clock_offset"),
    ]
    if not c.client.schema.model.endswith("pump"):
        entities.append(JebaoLinkage(c, entry, "linkage"))
    async_add_entities(entities)


class JebaoDoserProbe(JebaoEntity, SensorEntity):
    """Read-only snapshot while the Doser 5.6 attribute layout is verified."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:flask-outline"
    _requires = ("SwitchON",)

    @property
    def native_value(self) -> str:
        return "received"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        scalar_fields = {
            key: value
            for key, value in self.data.items()
            if not (key.startswith("CH") and key.endswith("SWTime"))
        }
        schedule_lengths = {
            key: len(value) // 2
            for key, value in self.data.items()
            if key.startswith("CH") and key.endswith("SWTime") and isinstance(value, str)
        }
        return {
            "read_only": True,
            "schema_verified": False,
            "scalar_fields": scalar_fields,
            "schedule_field_lengths_bytes": schedule_lengths,
        }


class JebaoFeedEnds(JebaoEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:timer-sand"
    _requires = ("FeedSwitch",)

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.feed_ends


class JebaoLinkage(JebaoEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["independent", "master", "slave"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:link-variant"
    _requires = ("Linkage",)

    @property
    def native_value(self) -> str | None:
        v = self.data.get("Linkage")
        return v if v in self._attr_options else None


class JebaoClockOffset(JebaoEntity, SensorEntity):
    """Device clock minus HA local time at the last verified read (programs use it)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = True
    _attr_icon = "mdi:clock-alert-outline"
    _requires = ("YMDData", "HMSData")

    @property
    def native_value(self) -> int | None:
        parts = decode_clock(self.data)
        ref = self.coordinator.last_ok
        if not parts or ref is None:
            return None
        try:
            device = datetime(*parts, tzinfo=dt_util.get_default_time_zone())
        except ValueError:
            return None
        return int((device - ref).total_seconds())
