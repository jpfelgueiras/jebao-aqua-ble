"""Fault and program binary sensors."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import JebaoEntity
from .protocol import PRODUCT_DOSER_56, active_faults


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    if c.client.schema.product_key == PRODUCT_DOSER_56:
        async_add_entities([JebaoDoserProblem(c, entry, "doser_problem")])
        return
    async_add_entities([JebaoProblem(c, entry, "problem"), JebaoProgram(c, entry, "program")])


class JebaoProblem(JebaoEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _requires = ("Fault_UART",)

    @property
    def is_on(self) -> bool:
        return bool(active_faults(self.data))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"faults": active_faults(self.data)}


class JebaoProgram(JebaoEntity, BinarySensorEntity):
    """The device's own timer program (app "Program" mode)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:calendar-clock"
    _requires = ("TimerON",)

    @property
    def is_on(self) -> bool:
        return bool(self.data.get("TimerON"))


class JebaoDoserProblem(JebaoEntity, BinarySensorEntity):
    """Doser circuit and UART fault flags."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _requires = ("OpenCircuit", "Fault_UART")

    @property
    def is_on(self) -> bool:
        return bool(self.data.get("OpenCircuit") or self.data.get("Fault_UART"))

    @property
    def extra_state_attributes(self) -> dict[str, bool]:
        return {
            "open_circuit": bool(self.data.get("OpenCircuit")),
            "uart_fault": bool(self.data.get("Fault_UART")),
        }
