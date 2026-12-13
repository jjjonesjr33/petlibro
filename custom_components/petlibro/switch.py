"""Support for PETLIBRO switches."""
from __future__ import annotations
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Generic
import logging
from .const import DOMAIN
from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry  # Added ConfigEntry import
from .hub import PetLibroHub  # Adjust the import path as necessary

from .entity import PetLibroEntity, _DeviceT, PetLibroEntityDescription
from .devices import Device
from .devices.feeders.feeder import Feeder
from .devices.feeders.air_smart_feeder import AirSmartFeeder
from .devices.feeders.granary_smart_feeder import GranarySmartFeeder
from .devices.feeders.granary_smart_camera_feeder import GranarySmartCameraFeeder
from .devices.feeders.one_rfid_smart_feeder import OneRFIDSmartFeeder
from .devices.feeders.polar_wet_food_feeder import PolarWetFoodFeeder
from .devices.feeders.space_smart_feeder import SpaceSmartFeeder
from .devices.fountains.dockstream_smart_fountain import DockstreamSmartFountain
from .devices.fountains.dockstream_smart_rfid_fountain import DockstreamSmartRFIDFountain
from .devices.fountains.dockstream_2_smart_cordless_fountain import Dockstream2SmartCordlessFountain
from .devices.fountains.dockstream_2_smart_fountain import Dockstream2SmartFountain
from .devices.litterboxes.luma_smart_litter_box import LumaSmartLitterBox
from .pets.entity import PL_PetSwitchEntity


_LOGGER = logging.getLogger(__name__)

@dataclass(frozen=True)
class RequiredKeysMixin(Generic[_DeviceT]):
    """A class that describes devices switch entity required keys."""

    set_fn: Callable[[_DeviceT, bool], Coroutine[Any, Any, None]]

@dataclass(frozen=True)
class PetLibroSwitchEntityDescription(SwitchEntityDescription, PetLibroEntityDescription[_DeviceT], RequiredKeysMixin[_DeviceT]):
    """A class that describes device switch entities."""

    entity_category: EntityCategory = EntityCategory.CONFIG

DEVICE_SWITCH_MAP: dict[type[Device], list[PetLibroSwitchEntityDescription]] = {
    Feeder: [
    ],
    AirSmartFeeder: [
    ],
    GranarySmartFeeder: [
    ],
    GranarySmartCameraFeeder: [
    ],
    OneRFIDSmartFeeder: [
    ],
    PolarWetFoodFeeder: [
        PetLibroSwitchEntityDescription[PolarWetFoodFeeder](
            key="manual_feed_now",
            translation_key="manual_feed_now",
            set_fn=lambda device, value: device.set_manual_feed_now(value, device.plate_position),
            name="Manually Open/Close Lid"
        ),
    ],
    SpaceSmartFeeder: [
    ],
    DockstreamSmartFountain: [
    ],
    DockstreamSmartRFIDFountain: [
    ],
    Dockstream2SmartCordlessFountain: [
    ],
    Dockstream2SmartFountain: [
    ],
    LumaSmartLitterBox: [
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="sound_switch",
            translation_key="sound_switch",
            set_fn=lambda device, value: device.set_sound_switch(value),
            name="Sound",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="light_switch",
            translation_key="light_switch",
            set_fn=lambda device, value: device.set_light_switch(value),
            name="Indicator Lights",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="deodorization_mode_switch",
            translation_key="deodorization_mode_switch",
            set_fn=lambda device, value: device.set_deodorization_switch(value),
            name="Deodorization",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="manual_deodorization_switch",
            translation_key="manual_deodorization_switch",
            icon="mdi:fan",
            set_fn=lambda device, value: device.set_manual_deodorization(value),
            name="Manual odor control",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="deodorization_timer_off_switch",
            translation_key="deodorization_timer_off_switch",
            icon="mdi:timer-off-outline",
            set_fn=lambda device, value: device.set_deodorization_timer_off(value),
            name="Manual odor control timed shut-off",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="camera_fill_light",
            translation_key="camera_fill_light",
            icon="mdi:lightbulb-on-outline",
            set_fn=lambda device, value: device.set_camera_fill_light(value),
            name="Fill Light",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="camera_audio_recording",
            translation_key="camera_audio_recording",
            icon="mdi:microphone",
            set_fn=lambda device, value: device.set_camera_audio_recording(value),
            name="Audio Recording",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="camera_auto_night_vision",
            translation_key="camera_auto_night_vision",
            icon="mdi:weather-night",
            set_fn=lambda device, value: device.set_camera_auto_night_vision(value),
            name="Automatic Night Vision",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="disable_hardware_button",
            translation_key="hardware_button_lock",
            icon="mdi:lock",
            set_fn=lambda device, value: device.set_hardware_button_lock(value),
            name="Child Lock",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="clean_mode_enable",
            translation_key="clean_mode_enable",
            icon="mdi:broom",
            set_fn=lambda device, value: device.set_clean_mode_enable(value),
            name="Cleaning Mode",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="avoid_repeat_clean",
            translation_key="avoid_repeat_clean",
            icon="mdi:repeat-off",
            set_fn=lambda device, value: device.set_avoid_repeat_clean(value),
            name="Avoid Repeated Cleaning",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="waste_cover_assist",
            translation_key="waste_cover_assist",
            icon="mdi:delete-variant",
            set_fn=lambda device, value: device.set_waste_cover_assist(value),
            name="Waste Cover Assist",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="enable_sleep_mode",
            translation_key="enable_sleep_mode",
            icon="mdi:sleep",
            set_fn=lambda device, value: device.set_sleep_mode(value),
            name="Enable Sleep Mode",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="sleep_auto_clean",
            translation_key="sleep_auto_clean",
            icon="mdi:broom",
            set_fn=lambda device, value: device.set_sleep_auto_clean(value),
            name="Clean in Sleep Mode",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="sleep_deodorization",
            translation_key="sleep_deodorization",
            icon="mdi:air-filter",
            set_fn=lambda device, value: device.set_sleep_deodorization(value),
            name="Odor Control in Sleep Mode",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notifications_enabled",
            translation_key="notifications_enabled",
            icon="mdi:bell",
            set_fn=lambda device, value: device.set_notifications_enabled(value),
            name="Notifications",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_pet_entered",
            translation_key="notice_pet_entered",
            icon="mdi:cat",
            set_fn=lambda device, value, key="notice_pet_entered": device.set_notice(key, value),
            name="Notification: Pet Entered",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_toilet_finished",
            translation_key="notice_toilet_finished",
            icon="mdi:cat",
            set_fn=lambda device, value, key="notice_toilet_finished": device.set_notice(key, value),
            name="Notification: Toilet Use Finished",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_cleaning_completed",
            translation_key="notice_cleaning_completed",
            icon="mdi:broom",
            set_fn=lambda device, value, key="notice_cleaning_completed": device.set_notice(key, value),
            name="Notification: Cleaning Completed",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_waste_bin_full",
            translation_key="notice_waste_bin_full",
            icon="mdi:delete-alert",
            set_fn=lambda device, value, key="notice_waste_bin_full": device.set_notice(key, value),
            name="Notification: Waste Bin Full",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_low_litter",
            translation_key="notice_low_litter",
            icon="mdi:alert-outline",
            set_fn=lambda device, value, key="notice_low_litter": device.set_notice(key, value),
            name="Notification: Low Litter",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_filter_replacement",
            translation_key="notice_filter_replacement",
            icon="mdi:air-filter",
            set_fn=lambda device, value, key="notice_filter_replacement": device.set_notice(key, value),
            name="Notification: Filter Replacement",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_device_cleaning",
            translation_key="notice_device_cleaning",
            icon="mdi:spray-bottle",
            set_fn=lambda device, value, key="notice_device_cleaning": device.set_notice(key, value),
            name="Notification: Device Cleaning",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_health",
            translation_key="notice_health",
            icon="mdi:heart-pulse",
            set_fn=lambda device, value, key="notice_health": device.set_notice(key, value),
            name="Notification: Health",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_garbage_bag",
            translation_key="notice_garbage_bag",
            icon="mdi:sack",
            set_fn=lambda device, value, key="notice_garbage_bag": device.set_notice(key, value),
            name="Notification: Garbage Bag Replacement",
        ),
        PetLibroSwitchEntityDescription[LumaSmartLitterBox](
            key="notice_mat_replacement",
            translation_key="notice_mat_replacement",
            icon="mdi:rug",
            set_fn=lambda device, value, key="notice_mat_replacement": device.set_notice(key, value),
            name="Notification: Mat Replacement",
        ),
    ],
}

class PetLibroSwitchEntity(PetLibroEntity[_DeviceT], SwitchEntity):
    """PETLIBRO switch entity."""

    entity_description: PetLibroSwitchEntityDescription[_DeviceT]  # type: ignore [reportIncompatibleVariableOverride]

    @property
    def is_on(self) -> bool | None:
        """Return true if switch is on."""
        return bool(getattr(self.device, self.entity_description.key))

    @property
    def available(self) -> bool:
        """Check if the device is available."""
        return getattr(self.device, 'online', False)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        await self.entity_description.set_fn(self.device, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await self.entity_description.set_fn(self.device, False)

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PETLIBRO switches using config entry."""
    # Retrieve the hub from hass.data that was set up in __init__.py
    hub: PetLibroHub = hass.data[DOMAIN].get(entry.entry_id)

    if not hub:
        _LOGGER.error("Hub not found for entry: %s", entry.entry_id)
        return

    # Ensure that the devices are loaded
    if not (devices := hub.devices):
        _LOGGER.warning("No devices found in hub during switch setup.")

    # Ensure that the pets are loaded
    if not (pets := hub.pets):
        _LOGGER.debug("No pets found in hub during switch setup.")

    if not (devices or pets):
        return

    entities = []

    # Log the contents of the hub data for debugging
    _LOGGER.debug("Hub data: %s", hub)

    if devices:
        # Devices should already be loaded in the hub
        _LOGGER.debug("Devices in hub: %s", devices)

        # Create switch entities for each device based on the switch map
        entities.extend(
            [
                PetLibroSwitchEntity(device, hub, description)
                for device in devices.values()  # Iterate through devices from the hub
                for device_type, entity_descriptions in DEVICE_SWITCH_MAP.items()
                if isinstance(device, device_type)
                for description in entity_descriptions
            ]
        )

    if not entities:
        _LOGGER.debug("No switches added, entities list is empty!")
    else:
        # Log the number of entities and their details
        _LOGGER.debug("Adding %d PetLibro switches", len(entities))
        for entity in entities:
            _LOGGER.debug("Adding switch entity: %s for device %s", entity.entity_description.name, entity.device.name)

    if pets:
        for pet in pets.values():
            entities.extend(pet.entities(PL_PetSwitchEntity, hub))

    if entities:
        # Add switch entities to Home Assistant
        async_add_entities(entities)
