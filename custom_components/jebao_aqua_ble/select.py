"""Wave mode and pulse type selects (wavemaker masters/independents only)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import JebaoEntity
from .protocol import PRODUCT_DOSER_56

WAVE_MODES = ["classic", "sine", "random", "constant"]
# App: PulseTide false = "Pulse", true = "Cross-flow"; only offered in Classic.
PULSE_TYPES = ["pulse", "cross_flow"]
DOSER_CHANNELS = [f"channel_{i}" for i in range(1, 9)]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    if c.client.schema.product_key == PRODUCT_DOSER_56:
        async_add_entities([JebaoDoserCalibrationChannel(c, entry, "doser_calibration_channel")])
        return
    if c.client.schema.model.endswith("pump"):
        return
    async_add_entities([JebaoWaveMode(c, entry, "wave_mode"), JebaoPulseType(c, entry, "pulse_type")])


class _MasterOnly(JebaoEntity, SelectEntity):
    @property
    def available(self) -> bool:
        return super().available and self.data.get("Linkage") != "slave"


class JebaoWaveMode(_MasterOnly):
    _attr_options = WAVE_MODES
    _attr_icon = "mdi:waves"
    _requires = ("Mode",)

    @property
    def current_option(self) -> str | None:
        v = self.data.get("Mode")
        return v if v in WAVE_MODES else None

    async def async_select_option(self, option: str) -> None:
        await self._write(self._schedule_off_first() + [{"Mode": option}], {"Mode": option})


class JebaoPulseType(_MasterOnly):
    _attr_options = PULSE_TYPES
    _attr_icon = "mdi:pulse"
    _requires = ("PulseTide", "Mode")

    @property
    def available(self) -> bool:
        return super().available and self.data.get("Mode") == "classic"

    @property
    def current_option(self) -> str | None:
        return PULSE_TYPES[1] if self.data.get("PulseTide") else PULSE_TYPES[0]

    async def async_select_option(self, option: str) -> None:
        v = option == "cross_flow"
        await self._write(self._schedule_off_first() + [{"PulseTide": v}], {"PulseTide": v})


class JebaoDoserCalibrationChannel(JebaoEntity, SelectEntity):
    """Select the head used by the app's calibration action."""

    _attr_icon = "mdi:counter"
    _attr_entity_category = EntityCategory.CONFIG
    _requires = ("CALSet", "channelTTL")

    @property
    def options(self) -> list[str]:
        count = int(self.data.get("channelTTL", 0))
        return DOSER_CHANNELS[:count] if count else DOSER_CHANNELS

    @property
    def current_option(self) -> str | None:
        value = self.data.get("CALSet")
        return value if value in self.options else None

    async def async_select_option(self, option: str) -> None:
        if option not in DOSER_CHANNELS:
            raise ServiceValidationError("Unknown doser calibration channel")
        channel = DOSER_CHANNELS.index(option) + 1
        if channel > int(self.data.get("channelTTL", 0)):
            raise ServiceValidationError("Selected channel is not configured on this doser")
        await self._write([{"CALSet": option}], {"CALSet": option})
