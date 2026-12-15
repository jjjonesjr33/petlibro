"""Support for PETLIBRO binary sensors."""
from __future__ import annotations
import json
import aiohttp
from aiohttp import ClientSession, ClientError
from dataclasses import dataclass
from collections.abc import Callable
from functools import cached_property
from typing import Optional
import logging
from .const import DOMAIN, Unit, APIKey as API, VALID_UNIT_TYPES
from homeassistant.const import Platform
from homeassistant.util.dt import now as ha_now
from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
    BinarySensorDeviceClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from .hub import PetLibroHub

_LOGGER = logging.getLogger(__name__)

from .devices import Device
from .devices.device import Device
from .devices.feeders.feeder import Feeder
from .devices.feeders.air_smart_feeder import AirSmartFeeder
from .devices.feeders.granary_smart_feeder import GranarySmartFeeder
from .devices.feeders.granary_smart_camera_feeder import GranarySmartCameraFeeder
from .devices.feeders.granary_2_vision_feeder import Granary2VisionFeeder
from .devices.feeders.one_rfid_smart_feeder import OneRFIDSmartFeeder
from .devices.feeders.polar_wet_food_feeder import PolarWetFoodFeeder
from .devices.feeders.space_smart_feeder import SpaceSmartFeeder
from .devices.fountains.dockstream_smart_fountain import DockstreamSmartFountain
from .devices.fountains.dockstream_smart_rfid_fountain import DockstreamSmartRFIDFountain
from .devices.fountains.dockstream_2_smart_cordless_fountain import Dockstream2SmartCordlessFountain
from .devices.fountains.dockstream_2_smart_fountain import Dockstream2SmartFountain
from .devices.litterboxes.luma_smart_litter_box import LumaSmartLitterBox
from .entity import (
    PetLibroEntity,
    PetLibroEntityDescription,
    _DeviceT,
    disable_unsupported_entity_entries,
)
from .local_motion import PetLibroLocalMotionEntity


@dataclass(frozen=True)
class PetLibroBinarySensorEntityDescription(BinarySensorEntityDescription, PetLibroEntityDescription[_DeviceT]):
    """A class that describes device binary sensor entities."""

    device_class_fn: Callable[[_DeviceT], BinarySensorDeviceClass | None] = lambda _: None
    should_report: Callable[[_DeviceT], bool] = lambda _: True
    available_fn: Callable[[_DeviceT], bool] = lambda _: True
    supported_fn: Callable[[_DeviceT], bool] = lambda _: True
    device_class: Optional[BinarySensorDeviceClass] = None
    # Optional override for is_on — use when the entity key differs from the device property
    value_fn: Callable | None = None


class PetLibroBinarySensorEntity(PetLibroEntity[_DeviceT], BinarySensorEntity):
    """PETLIBRO binary sensor entity."""

    entity_description: PetLibroBinarySensorEntityDescription[_DeviceT]

    @cached_property
    def device_class(self) -> BinarySensorDeviceClass | None:
        """Return the device class to use in the frontend, if any."""
        return self.entity_description.device_class

    @property
    def available(self) -> bool:
        """Return whether this binary sensor has a current API value."""
        return (
            super().available
            and self.entity_description.supported_fn(self.device)
            and self.entity_description.available_fn(self.device)
        )

    @property
    def entity_registry_enabled_default(self) -> bool:
        """Return whether this binary sensor should be enabled when first added."""
        return self.entity_description.supported_fn(self.device)

    @property
    def entity_registry_visible_default(self) -> bool:
        """Return whether this binary sensor should be visible when first added."""
        return self.entity_description.supported_fn(self.device)

    @property
    def is_on(self) -> bool:
        """Return True if the binary sensor is on."""
        if not self.entity_description.should_report(self.device):
            return False

        # Use value_fn override when the key doesn't match a device property directly
        if self.entity_description.value_fn is not None:
            return bool(self.entity_description.value_fn(self.device))

        state = getattr(self.device, self.entity_description.key, None)

        last_state = getattr(self, '_last_state', None)
        initial_log_done = getattr(self, '_initial_log_done', False)

        if not initial_log_done:
            self._initial_log_done = True
        elif last_state != state:
            if state:
                _LOGGER.info(f"Device {self.device.name} is online.")
            else:
                _LOGGER.warning(f"Device {self.device.name} is offline.")

        self._last_state = state
        return bool(state)

    @property
    def extra_state_attributes(self):
        """Return entity specific state attributes."""
        match self.key:
            case "feeding_schedule":
                # Full recurring schedule as a list with all unit amounts + today's state
                plans = getattr(self.device, "feeding_plan_data", {})
                conv = getattr(self.device, "feed_conv_factor", 1)
                today_weekday = ha_now().isoweekday()  # 1=Mon … 7=Sun, matches repeatDay format
                # Build lookup of today's feed states and data by planId
                today_data = getattr(self.device, "feeding_plan_today_data", {})
                today_plans = today_data.get("plans", []) if isinstance(today_data, dict) else []
                today_state_map = {p["planId"]: p.get("state") for p in today_plans}
                state_map = {1: "pending", 2: "to_be_skipped", 3: "dispensed", 4: "skipped", 5: "state_5", 6: "unknown"}
                schedule = []
                seen_plan_ids = set()
                # First pass: plans from the full schedule list
                for plan_id, plan in plans.items():
                    raw_repeat = plan.get("repeatDay", "[]")
                    try:
                        repeat_list = json.loads(raw_repeat) if isinstance(raw_repeat, str) else raw_repeat
                    except (json.JSONDecodeError, TypeError):
                        repeat_list = []
                    pid = int(plan_id)
                    seen_plan_ids.add(pid)
                    in_today = pid in today_state_map
                    today = in_today or (today_weekday in repeat_list)
                    if in_today:
                        raw_state = today_state_map.get(pid)
                        state = state_map.get(raw_state, "unknown")
                    else:
                        state = "pending"
                    schedule.append({
                        "id": pid,
                        "label": plan.get("label", ""),
                        "time": plan.get("executionTime"),
                        **{
                            f"amount_{unit.symbol.lower()}": Unit.convert_feed(plan.get("grainNum", 0) * conv, None, unit, True)
                            for unit in VALID_UNIT_TYPES[API.FEED_UNIT] if unit
                        },
                        "amount_raw": plan.get("grainNum", 0),
                        "enabled": plan.get("enable", False),
                        "recurring": bool(repeat_list),
                        "repeat_days": repeat_list,
                        "sound": plan.get("enableAudio", False),
                        "today": today,
                        "state": state,
                    })
                # Second pass: today-only plans not in the full schedule (e.g. non-recurring one-time feeds)
                for tp in today_plans:
                    pid = tp["planId"]
                    if pid in seen_plan_ids:
                        continue
                    raw_state = tp.get("state")
                    state = state_map.get(raw_state, "unknown")
                    schedule.append({
                        "id": pid,
                        "label": "",
                        "time": tp.get("time"),
                        **{
                            f"amount_{unit.symbol.lower()}": Unit.convert_feed(tp.get("grainNum", 0) * conv, None, unit, True)
                            for unit in VALID_UNIT_TYPES[API.FEED_UNIT] if unit
                        },
                        "amount_raw": tp.get("grainNum", 0),
                        "enabled": True,
                        "recurring": False,
                        "repeat_days": [],
                        "sound": False,
                        "today": True,
                        "state": state,
                    })
                if not schedule:
                    return {"feed_conv_factor": conv, "schedule": []}
                return {"feed_conv_factor": conv, "schedule": schedule}
        return {}


class PetLibroLocalMotionBinarySensorEntity(PetLibroLocalMotionEntity, BinarySensorEntity):
    """Motion found by local motion detection on the camera stills."""

    @property
    def is_on(self) -> bool:
        return self.detector.motion

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "last_motion": self.detector.last_motion,
            "last_snapshot": self.detector.latest_snapshot,
        }


LOCAL_MOTION_BINARY_SENSOR = PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
    key="local_motion",
    translation_key="local_motion",
    device_class=BinarySensorDeviceClass.MOTION,
    name="Local Motion",
)


DEVICE_BINARY_SENSOR_MAP: dict[type[Device], list[PetLibroBinarySensorEntityDescription]] = {
    Feeder: [
    ],
    AirSmartFeeder: [
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="food_dispenser_state",
            translation_key="food_dispenser_state",
            icon="mdi:bowl-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_dispenser_state is not None,
            name="Food Dispenser"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="today_feeding_schedule",
            translation_key="today_feeding_schedule",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_today_data is not None,
            value_fn=lambda device: not device.today_feeding_plan_state,
            name="Today's Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="feeding_schedule",
            translation_key="feeding_schedule",
            icon="mdi:calendar-clock",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: device.feeding_plan_state,
            name="Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[AirSmartFeeder](
            key="power_connected",
            translation_key="power_connected",
            icon="mdi:power-plug",
            device_class=BinarySensorDeviceClass.PLUG,
            should_report=lambda device: device.power_connected is not None,
            name="Power Connected"
        ),
    ],
    GranarySmartFeeder: [
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="food_dispenser_state",
            translation_key="food_dispenser_state",
            icon="mdi:bowl-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_dispenser_state is not None,
            name="Food Dispenser"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="today_feeding_schedule",
            translation_key="today_feeding_schedule",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_today_data is not None,
            value_fn=lambda device: not device.today_feeding_plan_state,
            name="Today's Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="feeding_schedule",
            translation_key="feeding_schedule",
            icon="mdi:calendar-clock",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: device.feeding_plan_state,
            name="Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="left_food_low",
            translation_key="left_food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.left_food_low is not None,
            name="Left Food Status"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartFeeder](
            key="right_food_low",
            translation_key="right_food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.right_food_low is not None,
            name="Right Food Status"
        ),
    ],
    GranarySmartCameraFeeder: [
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="food_dispenser_state",
            translation_key="food_dispenser_state",
            icon="mdi:bowl-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_dispenser_state is not None,
            name="Food Dispenser"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="today_feeding_schedule",
            translation_key="today_feeding_schedule",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_today_data is not None,
            value_fn=lambda device: not device.today_feeding_plan_state,
            name="Today's Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="feeding_schedule",
            translation_key="feeding_schedule",
            icon="mdi:calendar-clock",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: device.feeding_plan_state,
            name="Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="motion_detected",
            translation_key="motion_detected",
            icon="mdi:motion-sensor",
            device_class=BinarySensorDeviceClass.MOTION,
            should_report=lambda device: device.motion_detected is not None,
            name="Motion Detected"
        ),
        PetLibroBinarySensorEntityDescription[GranarySmartCameraFeeder](
            key="sound_detected",
            translation_key="sound_detected",
            icon="mdi:ear-hearing",
            device_class=BinarySensorDeviceClass.SOUND,
            should_report=lambda device: device.sound_detected is not None,
            name="Sound Detected"
        ),
    ],
    Granary2VisionFeeder: [
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="left_food_low",
            translation_key="left_food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            supported_fn=lambda device: device.supports_dual_bowl,
            should_report=lambda device: device.left_food_low is not None,
            name="Left Food Status"
        ),
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="right_food_low",
            translation_key="right_food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            supported_fn=lambda device: device.supports_dual_bowl,
            should_report=lambda device: device.right_food_low is not None,
            name="Right Food Status"
        ),
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="pet_detection_enabled",
            translation_key="pet_detection_enabled",
            icon="mdi:paw",
            should_report=lambda device: device.pet_detection_enabled is not None,
            name="AI Pet Detection"
        ),
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="human_detection_enabled",
            translation_key="human_detection_enabled",
            icon="mdi:human",
            should_report=lambda device: device.human_detection_enabled is not None,
            name="Human Detection"
        ),
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="talk_channel_active",
            translation_key="talk_channel_active",
            icon="mdi:phone-in-talk",
            should_report=lambda device: device.talk_channel_active is not None,
            name="Two-Way Talk Active"
        ),
        PetLibroBinarySensorEntityDescription[Granary2VisionFeeder](
            key="auto_stop_feed_enabled",
            translation_key="auto_stop_feed_enabled",
            icon="mdi:food-off",
            should_report=lambda device: device.auto_stop_feed_enabled is not None,
            available_fn=lambda device: device.auto_stop_feed_enabled is not None,
            name="Auto Stop Feed"
        ),
    ],
    OneRFIDSmartFeeder: [
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="door_state",
            translation_key="door_state",
            icon="mdi:door",
            device_class=BinarySensorDeviceClass.DOOR,
            should_report=lambda device: device.door_state is not None,
            name="Lid"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="food_dispenser_state",
            translation_key="food_dispenser_state",
            icon="mdi:bowl-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_dispenser_state is not None,
            name="Food Dispenser"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="door_blocked",
            translation_key="door_blocked",
            icon="mdi:door",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.door_blocked is not None,
            name="Lid Status"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="sound_switch",
            translation_key="sound_switch",
            icon="mdi:volume-high",
            should_report=lambda device: device.sound_switch is not None,
            name="Sound Status"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="child_lock_switch",
            translation_key="child_lock_switch",
            icon="mdi:lock",
            device_class=BinarySensorDeviceClass.LOCK,
            should_report=lambda device: device.child_lock_switch is not None,
            name="Buttons Lock"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="display_switch",
            translation_key="display_switch",
            icon="mdi:monitor-star",
            should_report=lambda device: device.display_switch is not None,
            name="Display Status"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="today_feeding_schedule",
            translation_key="today_feeding_schedule",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_today_data is not None,
            value_fn=lambda device: not device.today_feeding_plan_state,
            name="Today's Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="feeding_schedule",
            translation_key="feeding_schedule",
            icon="mdi:calendar-clock",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: device.feeding_plan_state,
            name="Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[OneRFIDSmartFeeder](
            key="rotor_stuck",
            translation_key="rotor_stuck",
            icon="mdi:alert",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.rotor_stuck is not None,
            name="Rotor Status"
        ),
    ],
    PolarWetFoodFeeder: [
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="door_blocked",
            translation_key="door_blocked",
            icon="mdi:door-closed-lock",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.door_blocked is not None,
            name="Lid Status"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[PolarWetFoodFeeder](
            key="feeding_plan_state",
            translation_key="feeding_plan_state",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: not device.feeding_plan_today_data.get("allSkipped", False),
            name="Today's Feeding Schedule"
        ),
    ],
    SpaceSmartFeeder: [
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="food_dispenser_state",
            translation_key="food_dispenser_state",
            icon="mdi:bowl-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_dispenser_state is not None,
            name="Food Dispenser"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="food_outlet_state",
            translation_key="food_outlet_state",
            icon="mdi:door",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_outlet_state is not None,
            name="Food Outlet"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="vacuum_state",
            translation_key="vacuum_state",
            icon="mdi:air-filter",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.vacuum_state is not None,
            name="Vacuum State"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="food_low",
            translation_key="food_low",
            icon="mdi:bowl-mix-outline",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.food_low is not None,
            name="Food Status"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="enable_low_battery_notice",
            translation_key="enable_low_battery_notice",
            icon="mdi:battery-alert",
            device_class=BinarySensorDeviceClass.BATTERY,
            should_report=lambda device: device.enable_low_battery_notice is not None,
            name="Battery Status"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="sound_switch",
            translation_key="sound_switch",
            icon="mdi:volume-high",
            should_report=lambda device: device.sound_switch is not None,
            name="Sound Status"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="today_feeding_schedule",
            translation_key="today_feeding_schedule",
            icon="mdi:calendar-check",
            should_report=lambda device: device.feeding_plan_today_data is not None,
            value_fn=lambda device: not device.today_feeding_plan_state,
            name="Today's Feeding Schedule"
        ),
        PetLibroBinarySensorEntityDescription[SpaceSmartFeeder](
            key="feeding_schedule",
            translation_key="feeding_schedule",
            icon="mdi:calendar-clock",
            should_report=lambda device: device.feeding_plan_state is not None,
            value_fn=lambda device: device.feeding_plan_state,
            name="Feeding Schedule"
        ),
    ],
    DockstreamSmartFountain: [
        PetLibroBinarySensorEntityDescription[DockstreamSmartFountain](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[DockstreamSmartFountain](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[DockstreamSmartFountain](
            key="weight_calibration_error",
            translation_key="weight_calibration_error",
            icon="mdi:alert",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.weight_calibration_error is not None,
            name="Weight Calibration Error"
        ),
    ],
    DockstreamSmartRFIDFountain: [
        PetLibroBinarySensorEntityDescription[DockstreamSmartRFIDFountain](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[DockstreamSmartRFIDFountain](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
    ],
    Dockstream2SmartCordlessFountain: [
        PetLibroBinarySensorEntityDescription[Dockstream2SmartCordlessFountain](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[Dockstream2SmartCordlessFountain](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[Dockstream2SmartCordlessFountain](
            key="power_state",
            translation_key="power_state",
            icon="mdi:power-plug",
            device_class=BinarySensorDeviceClass.PLUG,
            should_report=lambda device: device.power_state is not None,
            name="Power State"
        ),
        PetLibroBinarySensorEntityDescription[Dockstream2SmartCordlessFountain](
            key="water_state",
            translation_key="water_state",
            icon="mdi:water",
            device_class=BinarySensorDeviceClass.MOISTURE,
            should_report=lambda device: device.water_state is not None,
            name="Water Dispensing State"
        ),
    ],
    Dockstream2SmartFountain: [
        PetLibroBinarySensorEntityDescription[Dockstream2SmartFountain](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[Dockstream2SmartFountain](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[Dockstream2SmartFountain](
            key="water_state",
            translation_key="water_state",
            icon="mdi:water",
            device_class=BinarySensorDeviceClass.MOISTURE,
            should_report=lambda device: device.water_state is not None,
            name="Water Dispensing State"
        ),
    ],
    LumaSmartLitterBox: [
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="online",
            translation_key="online",
            icon="mdi:wifi",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            should_report=lambda device: device.online is not None,
            name="Wi-Fi"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="rubbish_full_state",
            translation_key="rubbish_full_state",
            icon="mdi:delete-alert",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.rubbish_full_state is not None,
            name="Waste Bin Full"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="rubbish_inplace_state",
            translation_key="rubbish_inplace_state",
            icon="mdi:delete-variant",
            device_class=BinarySensorDeviceClass.PRESENCE,
            should_report=lambda device: device.rubbish_inplace_state is not None,
            name="Waste Bin Installed"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="vacuum_state",
            translation_key="vacuum_state",
            icon="mdi:robot-vacuum",
            should_report=lambda device: device.vacuum_state is not None,
            name="Vacuum Active"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="deodorization_state_on",
            translation_key="deodorization_state_on",
            icon="mdi:air-purifier",
            should_report=lambda device: device.deodorization_state_on is not None,
            name="Deodorization Active"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="door_open",
            translation_key="door_open",
            icon="mdi:door-open",
            device_class=BinarySensorDeviceClass.DOOR,
            should_report=lambda device: device.door_open is not None,
            name="Door"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="device_stopped_working",
            translation_key="device_stopped_working",
            icon="mdi:alert-octagon",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.device_stopped_working is not None,
            name="Device Error"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="light_switch",
            translation_key="light_switch",
            icon="mdi:lightbulb",
            should_report=lambda device: device.light_switch is not None,
            name="Indicator"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="whether_in_sleep_mode",
            translation_key="whether_in_sleep_mode",
            icon="mdi:sleep",
            should_report=lambda device: device.whether_in_sleep_mode is not None,
            name="Sleep Mode"
        ),
        PetLibroBinarySensorEntityDescription[LumaSmartLitterBox](
            key="barn_door_error",
            translation_key="barn_door_error",
            icon="mdi:door-sliding-open",
            device_class=BinarySensorDeviceClass.PROBLEM,
            should_report=lambda device: device.barn_door_error is not None,
            name="Door Error"
        ),
    ],
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PETLIBRO binary sensors using config entry."""
    hub: PetLibroHub = hass.data[DOMAIN].get(entry.entry_id)

    if not hub:
        _LOGGER.error("Hub not found for entry: %s", entry.entry_id)
        return

    if not hub.devices:
        _LOGGER.warning("No devices found in hub during binary sensor setup.")
        return

    _LOGGER.debug("Hub data: %s", hub)
    devices = hub.devices
    _LOGGER.debug("Devices in hub: %s", devices)

    entities = [
        PetLibroBinarySensorEntity(device, hub, description)
        for device in devices.values()
        for device_type, entity_descriptions in DEVICE_BINARY_SENSOR_MAP.items()
        if isinstance(device, device_type)
        for description in entity_descriptions
    ]
    disable_unsupported_entity_entries(hass, Platform.BINARY_SENSOR, entities)
    entities.extend(
        PetLibroLocalMotionBinarySensorEntity(device, hub, LOCAL_MOTION_BINARY_SENSOR)
        for device in devices.values()
        if getattr(device, "local_motion", None) is not None
    )

    if not entities:
        _LOGGER.warning("No binary sensors added, entities list is empty!")
    else:
        _LOGGER.debug("Adding %d PetLibro binary sensors", len(entities))
        for entity in entities:
            _LOGGER.debug(
                "Adding binary sensor entity: %s for device %s",
                entity.entity_description.name,
                entity.device.name,
            )
        async_add_entities(entities)