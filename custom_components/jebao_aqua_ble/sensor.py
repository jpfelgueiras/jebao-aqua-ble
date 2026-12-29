"""Feeding end, linkage and device clock sensors."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import JebaoEntity
from .protocol import PRODUCT_DOSER_56, ProtocolError, decode_clock, decode_doser_schedule


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    if c.client.schema.product_key == PRODUCT_DOSER_56:
        entities: list[SensorEntity] = [
            JebaoDoserProbe(c, entry, "doser_status"),
            JebaoDoserCalibrationTime(c, entry, "doser_calibration_time"),
        ]
        for channel in range(1, 9):
            entities.extend(
                [
                    JebaoDoserScheduleSensor(c, entry, channel),
                    JebaoDoserVolumeSensor(c, entry, channel),
                ]
            )
        async_add_entities(entities)
        return
    entities: list[SensorEntity] = [
        JebaoFeedEnds(c, entry, "feeding_ends"),
        JebaoClockOffset(c, entry, "clock_offset"),
    ]
    if not c.client.schema.model.endswith("pump"):
        entities.append(JebaoLinkage(c, entry, "linkage"))
    async_add_entities(entities)


class JebaoDoserProbe(JebaoEntity, SensorEntity):
    """Diagnostic status based on the APK-defined doser attribute layout."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:check-network-outline"
    _requires = ("switch", "channelTTL", "CALSet", "time1", "YMDData", "HMSData")

    @property
    def native_value(self) -> str:
        return "online"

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
            "device_powered": bool(self.data.get("switch")),
            "channel_count": self.data.get("channelTTL"),
            "calibration_channel": self.data.get("CALSet"),
            "calibration_time_seconds": self.data.get("time1"),
            "scalar_fields": scalar_fields,
            "schedule_field_lengths_bytes": schedule_lengths,
            "schema_source": "Jebao Aqua 3.4.76 APK product configuration",
        }


class JebaoDoserScheduleSensor(JebaoEntity, SensorEntity):
    """Readable channel schedule, parsed from the app's 96-byte field."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator, entry, channel: int) -> None:
        super().__init__(coordinator, entry, f"doser_schedule_{channel}")
        self._channel = channel
        self._schedule_attr = f"CH{channel}SWTime"
        self._requires = (self._schedule_attr, "channelTTL")

    @property
    def available(self) -> bool:
        return super().available and self._channel <= int(self.data.get("channelTTL", 0))

    def _doses(self) -> list[dict[str, int | str]]:
        raw = self.data.get(self._schedule_attr)
        if not isinstance(raw, (str, bytes)):
            return []
        try:
            return decode_doser_schedule(raw)
        except ProtocolError:
            return []

    def _next_dose(
        self, doses: list[dict[str, int | str]]
    ) -> dict[str, int | str] | None:
        if not doses:
            return None
        parts = decode_clock(self.data)
        try:
            now = (
                datetime(*parts, tzinfo=dt_util.get_default_time_zone())
                if parts
                else dt_util.now()
            )
        except (IndexError, ValueError):
            now = dt_util.now()
        current_minute = now.hour * 60 + now.minute
        return next(
            (
                dose
                for dose in doses
                if int(dose["hour"]) * 60 + int(dose["minute"]) > current_minute
            ),
            doses[0],
        )

    @property
    def native_value(self) -> str:
        doses = self._doses()
        if not doses:
            return "No doses"
        interval = self.data.get(f"IntervalT{self._channel}")
        if interval == 0:
            dose = self._next_dose(doses)
            if dose:
                return f"Next: {dose['time']} — {dose['dose_ml']} mL"
        total = sum(int(dose["dose_ml"]) for dose in doses)
        return f"{len(doses)} doses, {total} mL per cycle"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        doses = self._doses()
        interval = self.data.get(f"IntervalT{self._channel}")
        attrs: dict[str, object] = {
            "doses": doses,
            "dose_count": len(doses),
            "volume_per_cycle_ml": sum(int(dose["dose_ml"]) for dose in doses),
            "timer_enabled": bool(self.data.get(f"Timer{self._channel}ON")),
            "manual_channel_active": bool(self.data.get(f"channe{self._channel}")),
            "interval_setting": interval,
        }
        next_dose = self._next_dose(doses) if interval == 0 else None
        if next_dose:
            attrs["next_dose_time"] = next_dose["time"]
            attrs["next_dose_ml"] = next_dose["dose_ml"]
        return attrs


class JebaoDoserVolumeSensor(JebaoDoserScheduleSensor):
    """Sum of configured doses in one channel's daily/cycle schedule."""

    _attr_device_class = SensorDeviceClass.VOLUME
    _attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
    _attr_icon = "mdi:water-outline"

    def __init__(self, coordinator, entry, channel: int) -> None:
        JebaoEntity.__init__(self, coordinator, entry, f"doser_volume_{channel}")
        self._channel = channel
        self._schedule_attr = f"CH{channel}SWTime"
        self._requires = (self._schedule_attr, "channelTTL")

    @property
    def native_value(self) -> int:
        return sum(int(dose["dose_ml"]) for dose in self._doses())


class JebaoDoserCalibrationTime(JebaoEntity, SensorEntity):
    """Measured duration from the app's calibration process, in seconds."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:timer-outline"
    _requires = ("time1",)

    @property
    def native_value(self) -> int | None:
        value = self.data.get("time1")
        return int(value) if value is not None else None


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
