"""Support for PETLIBRO time entities."""
from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import time
import logging
from typing import Any

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .devices import Device
from .devices.litterboxes.luma_smart_litter_box import LumaSmartLitterBox
from .entity import PetLibroEntity, PetLibroEntityDescription, _DeviceT
from .hub import PetLibroHub

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class PetLibroTimeEntityDescription(TimeEntityDescription, PetLibroEntityDescription[_DeviceT]):
    """A class that describes device time entities."""

    value_fn: Callable[[_DeviceT], time | None]
    set_fn: Callable[[_DeviceT, time], Coroutine[Any, Any, None]]


class PetLibroTimeEntity(PetLibroEntity[_DeviceT], TimeEntity):
    """PETLIBRO time entity."""

    entity_description: PetLibroTimeEntityDescription[_DeviceT]

    @property
    def native_value(self) -> time | None:
        return self.entity_description.value_fn(self.device)

    async def async_set_value(self, value: time) -> None:
        await self.entity_description.set_fn(self.device, value)
        self.async_write_ha_state()


DEVICE_TIME_MAP: dict[type[Device], list[PetLibroTimeEntityDescription]] = {
    LumaSmartLitterBox: [
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="deodorization_start_time",
            translation_key="deodorization_start_time",
            icon="mdi:clock-start",
            value_fn=lambda d: d.deodorization_start_time,
            set_fn=lambda d, value: d.set_deodorization_start_time(value),
            name="Odor control schedule start",
        ),
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="deodorization_end_time",
            translation_key="deodorization_end_time",
            icon="mdi:clock-end",
            value_fn=lambda d: d.deodorization_end_time,
            set_fn=lambda d, value: d.set_deodorization_end_time(value),
            name="Odor control schedule end",
        ),
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="camera_start_time",
            translation_key="camera_start_time",
            icon="mdi:clock-start",
            value_fn=lambda d: d.camera_start_time,
            set_fn=lambda d, value: d.set_camera_start_time(value),
            name="Camera Active Hours Start",
        ),
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="camera_end_time",
            translation_key="camera_end_time",
            icon="mdi:clock-end",
            value_fn=lambda d: d.camera_end_time,
            set_fn=lambda d, value: d.set_camera_end_time(value),
            name="Camera Active Hours End",
        ),
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="sleep_start_time",
            translation_key="sleep_start_time",
            icon="mdi:sleep",
            value_fn=lambda d: d.sleep_start_time,
            set_fn=lambda d, value: d.set_sleep_start_time(value),
            name="Sleep Mode Start",
        ),
        PetLibroTimeEntityDescription[LumaSmartLitterBox](
            key="sleep_end_time",
            translation_key="sleep_end_time",
            icon="mdi:sleep-off",
            value_fn=lambda d: d.sleep_end_time,
            set_fn=lambda d, value: d.set_sleep_end_time(value),
            name="Sleep Mode End",
        ),
    ],
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PETLIBRO time entities using config entry."""
    hub: PetLibroHub = hass.data[DOMAIN].get(entry.entry_id)
    if not hub:
        _LOGGER.error("Hub not found for entry: %s", entry.entry_id)
        return

    entities = [
        PetLibroTimeEntity(device, hub, description)
        for device in (hub.devices or {}).values()
        for device_type, descriptions in DEVICE_TIME_MAP.items()
        if isinstance(device, device_type)
        for description in descriptions
    ]
    if entities:
        async_add_entities(entities)
