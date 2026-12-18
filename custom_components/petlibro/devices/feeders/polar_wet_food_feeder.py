import aiohttp

from aiohttp import ClientSession, ClientError
import asyncio
from datetime import datetime
from ...exceptions import PetLibroAPIError
from ..device import Device
from typing import cast
from logging import getLogger
from homeassistant.util import dt as dt_util

_LOGGER = getLogger(__name__)

class PolarWetFoodFeeder(Device):
    async def refresh(self):
        """Refresh the device data from the API."""
        try:
            await super().refresh()  # This calls the refresh method in GranaryFeeder (which also inherits from Device)
    
            # Fetch specific data for this device
            grain_status = await self.api.device_grain_status(self.serial)
            real_info = await self.api.device_real_info(self.serial)
            attribute_settings = await self.api.device_attribute_settings(self.serial)
            get_upgrade = await self.api.get_device_upgrade(self.serial)
            wet_feeding_plan = await self.api.device_wet_feeding_plan(self.serial)
            get_feeding_plan_today = await self.api.device_feeding_plan_today_new(self.serial)
    
            # Update internal data with fetched API data
            self.update_data({
                "grainStatus": grain_status or {},
                "realInfo": real_info or {},
                "getAttributeSetting": attribute_settings or {},
                "getUpgrade": get_upgrade or {},
                "wetFeedingPlan": wet_feeding_plan or {},
                "getfeedingplantoday": get_feeding_plan_today or {}
            })
            if self.manual_feed_id is not None:
                self._manual_feed_active = True
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing data for PolarWetFoodFeeder: {err}")

    @property
    def available(self) -> bool:
        _LOGGER.debug(f"Device {self.device.name} availability: {self.device.online}")
        return self.device.online if hasattr(self.device, 'online') else True

    @property
    def battery_state(self) -> str:
        return cast(str, self._data.get("batteryState", "unknown"))  # Battery status is low or unknown
    
    @property
    def battery_display_type(self) -> float:
        """Get the battery percentage state."""
        try:
            value = str(self._data.get("realInfo", {}).get("batteryDisplayType", "percentage"))
            # Attempt to convert the value to a float
            return cast(float, float(value))
        except (TypeError, ValueError):
            # Handle the case where the value is None or not a valid float
            return 0.0

    @property
    def device_sn(self) -> str:
        """Returns the serial number of the device."""
        return self._data.get("deviceSn", "unknown")

    @property
    def door_blocked(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("barnDoorError", False))

    @property
    def electric_quantity(self) -> float:
        """Electric quantity (battery percentage or power state)."""
        quantity = self._data.get("electricQuantity")
        return quantity if isinstance(quantity, (float, int)) else 0

    @property
    def feeding_plan_state(self) -> bool:
        """Return the state of the feeding plan from wetFeedingPlan data."""
        wet_plan = self._data.get("wetFeedingPlan", {})
        # API does not provide an explicit enabled flag for wet plans; non-empty plan = enabled
        if not wet_plan or not wet_plan.get("templateName"):
            return False
        plan_entries = wet_plan.get("plan", [])
        return bool(plan_entries)

    # Wet plan entry states as the PETLIBRO app shows them (observed: 1 upcoming, 6 completed).
    WET_MEAL_STATES = {1: "upcoming", 6: "completed"}

    @property
    def wet_meals(self) -> list:
        """Every meal in the wet feeding plan for its execution day: label, window, plate and status."""
        out = []
        for entry in (self._data.get("wetFeedingPlan") or {}).get("plan", []) or []:
            if not isinstance(entry, dict):
                continue
            start = str(entry.get("executionStartTime") or "")
            end = str(entry.get("executionEndTime") or "")
            out.append({
                "label": entry.get("label"),
                "day": entry.get("executionDay"),
                "start": start[11:16] or entry.get("executionTime"),
                "end": end[11:16] or None,
                "plate": entry.get("plate"),
                "status": self.WET_MEAL_STATES.get(entry.get("state"), "unknown"),
                "state_code": entry.get("state"),
            })
        return out

    @property
    def today_eating_times(self) -> int | None:
        """Today's feeder visits (the app's "Today's feeder visits")."""
        value = (self._data.get("grainStatus") or {}).get("todayEatingTimes")
        return value if isinstance(value, int) else None

    @property
    def today_eating_seconds(self) -> int | None:
        """Today's eating duration in seconds (the app's "Today's eating duration")."""
        value = (self._data.get("grainStatus") or {}).get("petEatingTime")
        return value if isinstance(value, int) else None

    @property
    def food_low(self) -> bool:
        return not bool(self._data.get("surplusGrain", True))  # Surplus grain available

    @property
    def mac_address(self) -> str:
        """Returns the MAC address of the device."""
        return self._data.get("mac", "unknown")

    @property
    def next_feeding_day(self) -> str:
        """Returns the next feeding day."""
        return self._data.get("nextFeedingDay", "unknown")

    @property
    def next_feeding_time(self) -> str:
        """Returns the next feeding start time in AM/PM format."""
        raw_time = self._data.get("nextFeedingTime", "unknown")
        if raw_time == "unknown":
            return raw_time
        try:
            # Convert 24-hour time to 12-hour format with AM/PM
            time_obj = datetime.strptime(raw_time, "%H:%M")
            return time_obj.strftime("%I:%M %p")  # "08:00 AM" or "11:00 PM"
        except ValueError:
            return "Invalid time"

    @property
    def next_feeding_end_time(self) -> str:
        """Returns the next feeding end time in AM/PM format."""
        raw_time = self._data.get("nextFeedingEndTime", "unknown")
        if raw_time == "unknown":
            return raw_time
        try:
            # Convert 24-hour time to 12-hour format with AM/PM
            time_obj = datetime.strptime(raw_time, "%H:%M")
            return time_obj.strftime("%I:%M %p")  # "08:00 AM" or "11:00 PM"
        except ValueError:
            return "Invalid time"
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._rotating = False
        self._manual_feed_active = False

    @property
    def manual_feed_id(self) -> int:
        """Returns the manual feed ID."""
        return self._data.get("wetFeedingPlan", {}).get("manualFeedId", None)
        
    @property
    def manual_feed_now(self) -> bool:
        """Returns whether the feeder is set to feed now or not."""
        return self._manual_feed_active

    @property
    def online(self) -> bool:
        """Returns the online status of the device."""
        return self._data.get("online", False)

    @property
    def online_list(self) -> list:
        """Returns a list of online status records with timestamps."""
        return self._data.get("realInfo", {}).get("onlineList", [])

    @property
    def plate_position(self) -> int:
        """Returns the current position of the plate, if applicable."""
        return self._data.get("realInfo", {}).get("platePosition", 0)

    @property
    def temperature(self) -> float:
        """Returns the current temperature in Fahrenheit, rounded to 1 decimal place."""
        celsius = self._data.get("realInfo", {}).get("temperature", 0.0)
        fahrenheit = celsius * 9 / 5 + 32
        return round(fahrenheit, 1)  # Round to 1 decimal place

    @property
    def remaining_cleaning_days(self) -> float | None:
        """Get the remaining cleaning days."""
        value = self._data.get("realInfo", {}).get("remainingCleaningDays")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def last_clean_date(self) -> datetime | None:
        """Return the timestamp of the last machine cleaning as a datetime object (UTC)."""
        timestamp_ms = self._data.get("realInfo", {}).get("machineCleaningTime")
        if not timestamp_ms:
            return None
        try:
            return dt_util.utc_from_timestamp(timestamp_ms / 1000)
        except (TypeError, ValueError, OverflowError, OSError):
            return None

    @property
    def next_clean_date(self) -> datetime | None:
        """Return the timestamp of the next machine cleaning as a datetime object (UTC)."""
        timestamp_ms = self._data.get("realInfo", {}).get("machineNextCleaningTime")
        if not timestamp_ms:
            return None
        try:
            return dt_util.utc_from_timestamp(timestamp_ms / 1000)
        except (TypeError, ValueError, OverflowError, OSError):
            return None

    async def set_cleaning_reset(self) -> None:
        _LOGGER.debug(f"Triggering machine cleaning reset for {self.serial}")
        try:
            await self.api.set_cleaning_reset(self.serial)
            await self.refresh()  # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger machine cleaning reset for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error triggering machine cleaning reset: {err}")

    @property
    def unit_type(self) -> int:
        return self._data.get("realInfo", {}).get("unitType", 1)

    @property
    def whether_in_sleep_mode(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("enableSleepMode", False))

    @property
    def enable_low_battery_notice(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("enableLowBatteryNotice", False))
    
    @property
    def wifi_rssi(self) -> int:
        wifi_rssi = self._data.get("wifiRssi")
        return wifi_rssi if isinstance(wifi_rssi, int) else -100  # WiFi signal strength

    @property
    def wifi_ssid(self) -> str:
        return self._data.get("realInfo", {}).get("wifiSsid", "unknown")

    @property
    def feeding_plan_today_data(self) -> str:
        return self._data.get("getfeedingplantoday", {})

    @property
    def light_switch(self) -> bool:
        """Check if the light is enabled."""
        return bool(self._data.get("realInfo", {}).get("lightSwitch", False))

    async def set_manual_feed_now(self, start: bool, plate: int) -> None:
        plate = plate if plate is not None else self.plate_position
        try:
            if start:
                _LOGGER.debug(f"Triggering manual feed now for {self.serial} with plate no.{plate}")
                await self.api.set_manual_feed_now(self.serial, plate)
            else:
                _LOGGER.debug(f"Triggering stop feed now for {self.serial}")
                if self.manual_feed_id is None:
                    _LOGGER.warning("No manual feed ID available to stop for %s", self.serial)
                else:
                    await self.api.set_stop_feed_now(self.serial, self.manual_feed_id)

            self._manual_feed_active = start
            await self.refresh()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger manual feed now for {self.serial} with plate no.{plate}: {err}")
            raise PetLibroAPIError(f"Error triggering manual feed now: {err}")
    
    async def set_plate_position(self, value: str | int) -> None:
        """Rotate bowl to requested plate (1-3)"""
        if self._rotating:
            _LOGGER.warning("Rotation already in progress for %s", self.serial)
            return
        try:
            target = int(value)
        except (TypeError, ValueError):
            raise PetLibroAPIError(f"Invalid plate value: {value!r}")
        if target not in (1, 2, 3):
            raise PetLibroAPIError(f"Plate must be 1, 2, or 3, got {target}")

        # Acquire the lock before the first await so concurrent calls can't
        # both pass the guard above (TOCTOU).
        self._rotating = True
        try:
            if not self.plate_position:
                await self.refresh()
            curr = self.plate_position or 1

            steps = (target - curr) % 3
            _LOGGER.debug("Rotate-to-plate: curr=%s target=%s steps=%s for %s", curr, target, steps, self.serial)

            ROTATE_COOLDOWN = 2.0
            for _ in range(steps):
                await self.api.set_rotate_food_bowl(self.serial)
                await asyncio.sleep(ROTATE_COOLDOWN)
                await self.refresh()

            await self.refresh()
        finally:
            self._rotating = False

    async def rotate_food_bowl(self) -> None:
        if self._rotating:
            _LOGGER.warning("Rotation already in progress for %s", self.serial)
            return
        _LOGGER.debug(f"Triggering rotate food bowl for {self.serial}")

        self._rotating = True
        try:
            await self.api.set_rotate_food_bowl(self.serial)
            await self.refresh()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger rotate food bowl for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error triggering rotate food bowl: {err}")
        finally:
            self._rotating = False

    async def feed_audio(self) -> None:
        _LOGGER.debug(f"Triggering feed audio for {self.serial}")

        try:
            await self.api.set_feed_audio(self.serial)
            await self.refresh()  # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger feed audio for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error triggering feed audio: {err}")

    async def reposition_schedule(self) -> None:
        _LOGGER.debug(f"Triggering reposition the schedule for {self.serial}")

        if not self._data.get("wetFeedingPlan"):
            _LOGGER.debug(f"Triggering device data refresh because wet feeding plan data is missing for {self.serial}")
            # Refresh the state to ensure the wet feeding plan is already fetched
            try:
                await self.refresh()
            except aiohttp.ClientError as err:
                _LOGGER.error(f"Failed to refresh device data for triggering reposition the schedule for {self.serial}: {err}")
                raise PetLibroAPIError(f"Error refresh device data for triggering reposition schedule: {err}")

        wet_plan = self._data.get("wetFeedingPlan", {})
        plan_name = wet_plan.get("templateName")

        if not plan_name:
            _LOGGER.error(f"Missing template name in wetFeedingPlan for {self.serial}")
            raise PetLibroAPIError("Missing template name in wetFeedingPlan")

        plan_data = wet_plan.get("plan", [])
        if not isinstance(plan_data, list):
            _LOGGER.error(f"Unexpected format for wet feeding plan: {plan_data}")
            raise PetLibroAPIError("Invalid wet feeding plan format")

        current_feeding_plan = [
            {
                "id": plate.get("id"),
                "plate": plate.get("plate"),
                "label": plate.get("label"),
                "executionStartTime": plate.get("executionStartTime"),
                "executionEndTime": plate.get("executionEndTime"),
            }
            for plate in self._data.get("wetFeedingPlan", {}).get("plan", [])
        ]

        try:
            await self.api.set_reposition_schedule(self.serial, current_feeding_plan, plan_name)
            await self.refresh() # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger reposition the schedule for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error triggering reposition schedule: {err}")

    # Method for indicator turn on
    async def set_light_on(self) -> None:
        _LOGGER.debug(f"Turning on the indicator for {self.serial}")
        try:
            await self.api.set_light_on(self.serial)
            await self.refresh()  # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to turn on the indicator for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error turning on the indicator: {err}")

    # Method for indicator turn off
    async def set_light_off(self) -> None:
        _LOGGER.debug(f"Turning off the indicator for {self.serial}")
        try:
            await self.api.set_light_off(self.serial)
            await self.refresh()  # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to turn off the indicator for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error turning off the indicator: {err}")

    @property
    def update_available(self) -> bool:
        """Return True if an update is available, False otherwise."""
        return bool(self._data.get("getUpgrade", {}).get("jobItemId"))
    
    @property
    def update_release_notes(self) -> str | None:
        """Return release notes if available, else None."""
        upgrade_data = self._data.get("getUpgrade")
        return upgrade_data.get("upgradeDesc") if upgrade_data else None
    
    @property
    def update_version(self) -> str | None:
        """Return target version if available, else None."""
        upgrade_data = self._data.get("getUpgrade")
        return upgrade_data.get("targetVersion") if upgrade_data else None
    
    @property
    def update_name(self) -> str | None:
        """Return update job name if available, else None."""
        upgrade_data = self._data.get("getUpgrade")
        return upgrade_data.get("jobName") if upgrade_data else None
    
    @property
    def update_progress(self) -> float:
        """Return update progress as a float, or 0 if not updating."""
        upgrade_data = self._data.get("getUpgrade")
        if not upgrade_data:
            return 0.0

        progress = upgrade_data.get("progress")
        return float(progress) if progress is not None else 0.0
