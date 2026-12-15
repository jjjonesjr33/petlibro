"""Support for PETLIBRO image entities."""
from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Callable
import logging
import os
from .const import DOMAIN
from homeassistant.components.image import ImageEntity, ImageEntityDescription

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from .hub import PetLibroHub

from .devices import Device
from .devices.feeders.granary_smart_camera_feeder import GranarySmartCameraFeeder
from .local_motion import PetLibroLocalMotionEntity
from .pets.entity import PL_PetImageEntity
from .entity import PetLibroEntity, _DeviceT, PetLibroEntityDescription


_LOGGER = logging.getLogger(__name__)

@dataclass(frozen=True)
class PetLibroImageEntityDescription(ImageEntityDescription, PetLibroEntityDescription[_DeviceT]):
    """A class that describes device image entities."""

class PetLibroImageEntity(PetLibroEntity[_DeviceT], ImageEntity):
    """PETLIBRO image entity."""

    entity_description: PetLibroImageEntityDescription[_DeviceT]

    def __init__(self, device, hub, description) -> None:
        """Initialise the image entity."""
        super().__init__(device, hub, description)
        ImageEntity.__init__(self, hub.hass)

            
DEVICE_IMAGE_MAP: dict[type[Device], list[PetLibroImageEntityDescription]] = {}


class PetLibroLocalMotionImageEntity(PetLibroLocalMotionEntity, ImageEntity):
    """The newest local motion snapshot of a camera feeder."""

    _attr_content_type = "image/jpeg"

    def __init__(self, device, hub, description) -> None:
        super().__init__(device, hub, description)
        ImageEntity.__init__(self, hub.hass)
        self._shown: str | None = None

    @property
    def image_last_updated(self):
        return self.detector.latest_snapshot_time

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "snapshots": self.detector.snapshot_count,
            "event_snapshots": list(self.detector.event_snapshots),
        }

    def image(self) -> bytes | None:
        """Executor job: bytes of the newest snapshot."""
        if (name := self.detector.latest_snapshot) is None:
            return None
        try:
            with open(os.path.join(self.detector.snapshot_dir, name), "rb") as file:
                return file.read()
        except OSError:
            return None

    @callback
    def _handle_detector_update(self) -> None:
        if self.detector.latest_snapshot != self._shown:
            self._shown = self.detector.latest_snapshot
            self.async_update_token()  # new URL, so browsers do not show a cached image
        super()._handle_detector_update()


LOCAL_MOTION_IMAGE = PetLibroImageEntityDescription[GranarySmartCameraFeeder](
    key="last_motion_snapshot",
    translation_key="last_motion_snapshot",
    icon="mdi:camera-image",
    name="Last Motion Snapshot",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Petlibro images using config entry."""

    hub: PetLibroHub = hass.data[DOMAIN].get(entry.entry_id)

    if not hub:
        _LOGGER.error("Hub not found for entry: %s", entry.entry_id)
        return

    # ↓ Uncomment if device entities are added ↓
    """
    # Ensure that the devices are loaded
    if not (devices := hub.devices):
        _LOGGER.warning("No devices found in hub during image setup.")
    """

    # Ensure that the pets are loaded
    if not (pets := hub.pets):
        _LOGGER.debug("No pets found in hub during image setup.")

    entities = [
        PetLibroLocalMotionImageEntity(device, hub, LOCAL_MOTION_IMAGE)
        for device in hub.devices.values()
        if getattr(device, "local_motion", None) is not None
    ]

    if not (pets or entities): # or devices
        return

    # ↓ Uncomment if device entities are added ↓
    """
    if devices:
        # Log the contents of the hub data for debugging
        _LOGGER.debug("Hub data: %s", hub)

        # Devices should already be loaded in the hub
        _LOGGER.debug("Devices in hub: %s", devices)

        # Create image entities for each device based on the image map
        entities.extend(
            [
                PetLibroImageEntity(device, hub, description)
                for device in devices.values()  # Iterate through devices from the hub
                for device_type, entity_descriptions in DEVICE_IMAGE_MAP.items()
                if isinstance(device, device_type)
                for description in entity_descriptions
            ]
        )

    if not entities:
        _LOGGER.warning("No device images added, entities list is empty!")
    else:
        # Log the number of entities and their details
        _LOGGER.debug("Adding %d PetLibro images", len(entities))
        for entity in entities:
            _LOGGER.debug("Adding image entity: %s for device %s", entity.entity_description.name, entity.device.name)
    """
    
    if pets:
        for pet in pets.values():
            entities.extend(pet.entities(PL_PetImageEntity, hub))

    if entities:
        # Add image entities to Home Assistant
        async_add_entities(entities)
