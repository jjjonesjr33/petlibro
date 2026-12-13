"""Luma Smart Litter Box (PLLB001)"""
from logging import getLogger
from datetime import time
from typing import Any, Awaitable, cast

from homeassistant.exceptions import HomeAssistantError

from ...exceptions import PetLibroAPIError
from ..device import Device

_LOGGER = getLogger(__name__)


class LumaSmartLitterBox(Device):
    """Represents the Luma Smart Litter Box device (PLLB001).

    Data sources (confirmed from live API):
      - realInfo:             connectivity, hardware, vacuum, light/sound, filter/cleaning
                              schedules, weight, camera, sleep, door error, warehouse states
      - dataRealInfo:         filterState, cleanState, matState, doorState, remainingMatDays,
                              exceptionMessage, actDeodorizationMode, deodorization states,
                              motionSensitivityLevel, batterySupply8Hours
      - getAttributeSetting:  sleep mode, clean mode, deodorization config, camera config,
                              night vision, pet detection, hardware button lock
      - getUpgrade:           OTA firmware info (null when up-to-date)
    """

    async def refresh(self):
        """Refresh the device data from the API."""
        try:
            await super().refresh()

            real_info = await self.api.device_real_info(self.serial)
            data_real_info = await self.api.device_data_real_info(self.serial)
            attribute_settings = await self.api.device_attribute_settings(self.serial)
            get_upgrade = await self.api.get_device_upgrade(self.serial)
            notice_settings = await self.api.device_notice_settings(self.serial)

            self.update_data({
                "realInfo": real_info or {},
                "dataRealInfo": data_real_info or {},
                "getAttributeSetting": attribute_settings or {},
                "getUpgrade": get_upgrade or {},
                "getNoticeSetting": notice_settings or {},
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing data for LumaSmartLitterBox: {err}")

    @property
    def available(self) -> bool:
        return self.online

    # ── Connectivity ──────────────────────────────────────────

    @property
    def online(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("online", False))

    @property
    def wifi_ssid(self) -> str:
        return self._data.get("realInfo", {}).get("wifiSsid", "unknown")

    @property
    def wifi_rssi(self) -> int:
        val = self._data.get("realInfo", {}).get("wifiRssi")
        return val if isinstance(val, int) else -100

    @property
    def wifi_rssi_level(self) -> int:
        return self._data.get("realInfo", {}).get("wifiRssiLevel", 0)

    # ── Power / Battery ───────────────────────────────────────

    @property
    def battery_state(self) -> str:
        """Battery state string (e.g. 'low', 'normal', 'charging')."""
        return cast(str, self._data.get("realInfo", {}).get("batteryState", "unknown"))

    @property
    def electric_quantity(self) -> int:
        """Battery percentage (0-100). 0 when on AC power."""
        val = self._data.get("realInfo", {}).get("electricQuantity")
        return val if isinstance(val, int) else 0

    @property
    def power_mode(self) -> int:
        """Power mode (1 = AC, etc.)."""
        return self._data.get("realInfo", {}).get("powerMode", 0)

    @property
    def power_type(self) -> int:
        return self._data.get("realInfo", {}).get("powerType", 0)

    # ── Litter Weight / Level ─────────────────────────────────

    @property
    def weight(self) -> float:
        """Current reading of the built-in scale (the scale weighs the cat)."""
        val = self._data.get("realInfo", {}).get("weight")
        return float(val) if val is not None else 0.0

    @property
    def weight_percent(self) -> int:
        """Scale reading in percent (0-100); meaning not confirmed."""
        val = self._data.get("realInfo", {}).get("weightPercent")
        return val if isinstance(val, int) else 0

    @property
    def weight_state(self) -> str:
        """Litter weight state (NORMAL, LOW, etc.)."""
        return self._data.get("realInfo", {}).get("weightState", "NORMAL")

    # ── Waste Management ──────────────────────────────────────

    @property
    def rubbish_full_state(self) -> bool:
        """Waste bin full indicator."""
        return bool(self._data.get("realInfo", {}).get("rubbishFullState", False))

    @property
    def rubbish_inplace_state(self) -> bool:
        """Waste bin installed/in-place."""
        return bool(self._data.get("realInfo", {}).get("rubbishInplaceState", False))

    @property
    def garbage_warehouse_state(self) -> str:
        """Garbage warehouse state (NORMAL, etc.)."""
        return self._data.get("realInfo", {}).get("garbageWarehouseState", "NORMAL")

    @property
    def garbage_warehouse_leave_state(self) -> str:
        return self._data.get("realInfo", {}).get("garbageWarehouseLeaveState", "NORMAL")

    @property
    def warehouse_surplus_grain(self) -> str:
        """Overall litter warehouse supply (GOOD, LOW, etc.)."""
        return self._data.get("realInfo", {}).get("warehouseSurplusGrain", "GOOD")

    @property
    def left_warehouse_surplus_grain(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("leftWarehouseSurplusGrain", True))

    @property
    def right_warehouse_surplus_grain(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("rightWarehouseSurplusGrain", True))

    # ── Maintenance ───────────────────────────────────────────

    @property
    def filter_state(self) -> str:
        """Filter condition (GOOD, etc.) – from dataRealInfo."""
        return self._data.get("dataRealInfo", {}).get("filterState", "GOOD")

    @property
    def remaining_replacement_days(self) -> int:
        """Days until filter needs replacement – from realInfo."""
        val = self._data.get("realInfo", {}).get("remainingReplacementDays")
        return val if isinstance(val, int) else 0

    @property
    def filter_replacement_frequency(self) -> int:
        """Filter replacement cycle in days."""
        return self._data.get("realInfo", {}).get("filterReplacementFrequency", 90)

    @property
    def clean_state(self) -> str:
        """Machine cleanliness state – from dataRealInfo."""
        return self._data.get("dataRealInfo", {}).get("cleanState", "GOOD")

    @property
    def remaining_cleaning_days(self) -> int:
        """Days until machine cleaning needed – from realInfo."""
        val = self._data.get("realInfo", {}).get("remainingCleaningDays")
        return val if isinstance(val, int) else 0

    @property
    def machine_cleaning_frequency(self) -> int:
        """Machine cleaning cycle in days."""
        return self._data.get("realInfo", {}).get("machineCleaningFrequency", 90)

    @property
    def mat_state(self) -> str:
        """Mat condition – from dataRealInfo."""
        return self._data.get("dataRealInfo", {}).get("matState", "GOOD")

    @property
    def remaining_mat_days(self) -> int:
        """Days until mat replacement needed – from dataRealInfo."""
        val = self._data.get("dataRealInfo", {}).get("remainingMatDays")
        return val if isinstance(val, int) else 0

    # ── Door ──────────────────────────────────────────────────

    @property
    def door_state(self) -> str:
        """Door state (OPEN/CLOSE) – from dataRealInfo."""
        return self._data.get("dataRealInfo", {}).get("doorState", "CLOSE")

    @property
    def door_open(self) -> bool:
        return self.door_state == "OPEN"

    @property
    def barn_door_error(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("barnDoorError", False))

    @property
    def door_error_state(self) -> str:
        return self._data.get("realInfo", {}).get("doorErrorState", "NORMAL")

    # ── Vacuum / Cleaning ─────────────────────────────────────

    @property
    def vacuum_state(self) -> bool:
        """Whether the vacuum/self-clean system is active."""
        return bool(self._data.get("realInfo", {}).get("vacuumState", False))

    @property
    def vacuum_mode(self) -> str:
        return self._data.get("realInfo", {}).get("vacuumMode", "NORMAL")

    @property
    def pump_air_state(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("pumpAirState", False))

    @property
    def throw_mode(self) -> str:
        return self._data.get("realInfo", {}).get("throwMode", "NORMAL")

    @property
    def clean_mode(self) -> str:
        """Auto-clean mode (AUTO, MANUAL, etc.) – from attributeSettings."""
        return self._data.get("getAttributeSetting", {}).get("cleanMode", "AUTO")

    @property
    def clean_mode_enable(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("cleanModeEnable", False))

    @property
    def auto_delay_sec(self) -> int:
        """Delay in seconds before auto-clean triggers after use."""
        return self._data.get("getAttributeSetting", {}).get("autoDelaySec", 60)

    @property
    def clean_delay_minutes(self) -> float | None:
        """Cleaning delay in minutes ("Cleaning Delay" in the app, 1-60 min)."""
        val = self._data.get("getAttributeSetting", {}).get("autoDelaySec")
        return val / 60 if isinstance(val, (int, float)) else None

    @property
    def avoid_repeat_clean(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("avoidRepeatClean", False))

    @property
    def waste_cover_assist(self) -> bool:
        """"Waste Cover Assist" in the app (enableAdsorption)."""
        return bool(self._data.get("getAttributeSetting", {}).get("enableAdsorption", False))

    # ── Deodorization ─────────────────────────────────────────

    @property
    def deodorization_mode(self) -> str:
        """Odor control mode as configured in the app.

        SMART = "Enable During Cleaning",
        PERIOD = "Set a Schedule".
        dataRealInfo.actDeodorizationMode is not used: it is a stale runtime
        value that does not follow changes made in the app.
        """
        for source in ("getAttributeSetting", "realInfo"):
            mode = self._data.get(source, {}).get("deodorizationMode")
            if mode:
                return mode
        return self._data.get("dataRealInfo", {}).get("actDeodorizationMode", "SMART")

    @staticmethod
    def _parse_hhmm(value: Any) -> time | None:
        try:
            hours, minutes = str(value).split(":")[:2]
            return time(int(hours), int(minutes))
        except (TypeError, ValueError):
            return None

    @property
    def deodorization_start_time(self) -> time | None:
        """Start of the odor control schedule (PERIOD mode)."""
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("deodorizationStartTime"))

    @property
    def deodorization_end_time(self) -> time | None:
        """End of the odor control schedule (PERIOD mode)."""
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("deodorizationEndTime"))

    @property
    def deodorization_state_on(self) -> bool:
        return bool(self._data.get("dataRealInfo", {}).get("deodorizationStateOn", False))

    @property
    def deodorization_mode_switch(self) -> bool:
        """Master deodorization on/off – from attributeSettings."""
        return bool(self._data.get("getAttributeSetting", {}).get("deodorizationModeSwitch", False))

    @property
    def manual_deodorization_switch(self) -> bool:
        """Manual odor control ("Manual Odor Control" in the app) is running."""
        return bool(self._data.get("getAttributeSetting", {}).get("manualDeodorizationSwitch", False))

    @property
    def deodorization_wind_speed(self) -> str:
        return self._data.get("getAttributeSetting", {}).get("deodorizationWindSpeed", "LOW")

    @property
    def deodorization_timer_off_switch(self) -> bool:
        """Manual odor control: timed shut-off on/off ("Timed Shut-Off" in the app)."""
        attrs = self._data.get("getAttributeSetting", {})
        if "deodorizationTimerOffSwitch" in attrs:
            return bool(attrs["deodorizationTimerOffSwitch"])
        return bool(self._data.get("dataRealInfo", {}).get("deodorizationTimerOffSwitch", False))

    @property
    def deodorization_timer_off_interval(self) -> int | None:
        """Manual odor control: shut off after this many minutes."""
        val = self._data.get("getAttributeSetting", {}).get("deodorizationTimerOffInterval")
        return val if isinstance(val, int) else None

    @property
    def manual_deodorization_wind_speed(self) -> str:
        """Manual odor control fan speed: LOW or HIGH."""
        return self._data.get("getAttributeSetting", {}).get("manualDeodorizationWindSpeed", "LOW")

    # ── Camera ────────────────────────────────────────────────

    @property
    def enable_camera(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("enableCamera", False))

    @property
    def camera_switch(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("cameraSwitch", False))

    @property
    def resolution(self) -> str:
        return self._data.get("realInfo", {}).get("resolution", "P1080")

    @property
    def cloud_video_record_switch(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("cloudVideoRecordSwitch", False))

    @property
    def night_vision_mode(self) -> str:
        return self._data.get("getAttributeSetting", {}).get("nightVisionMode", "AUTO_BLACK_WHITE")

    @property
    def pet_detection_switch(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("petDetectionSwitch", False))

    @property
    def enable_human_detection(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("enableHumanDetection", False))

    # ── Sound / Light / Volume ────────────────────────────────

    @property
    def enable_sound(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("enableSound", False))

    @property
    def sound_switch(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("soundSwitch", False))

    @property
    def enable_light(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("enableLight", False))

    @property
    def light_switch(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("lightSwitch", False))

    @property
    def volume(self) -> int:
        """Speaker volume (0-100)."""
        val = self._data.get("realInfo", {}).get("volume")
        return val if isinstance(val, int) else 0

    # ── Device Status ─────────────────────────────────────────

    @property
    def running_state(self) -> str:
        """Running state (IDLE, RUNNING, etc.)."""
        return self._data.get("realInfo", {}).get("runningState", "IDLE")

    @property
    def device_stopped_working(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("deviceStoppedWorking", False))

    @property
    def exception_message(self) -> str:
        """Exception message – from dataRealInfo."""
        return self._data.get("dataRealInfo", {}).get("exceptionMessage", "")

    @property
    def calibration(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("calibration", False))

    # ── Sleep Mode ────────────────────────────────────────────

    @property
    def whether_in_sleep_mode(self) -> bool:
        return bool(self._data.get("realInfo", {}).get("whetherInSleepMode", False))

    @property
    def enable_sleep_mode(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("enableSleepMode", False))

    @property
    def sleep_start_time(self) -> time | None:
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("sleepStartTime"))

    @property
    def sleep_end_time(self) -> time | None:
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("sleepEndTime"))

    @property
    def sleep_auto_clean(self) -> bool:
        """Clean while in sleep mode (enableAutoCleanInSleepMode)."""
        return bool(self._data.get("getAttributeSetting", {}).get("enableAutoCleanInSleepMode", False))

    @property
    def sleep_deodorization(self) -> bool:
        """Odor control while in sleep mode (enableDeodorizationInSleepMode)."""
        return bool(self._data.get("getAttributeSetting", {}).get("enableDeodorizationInSleepMode", False))

    # ── Notifications ─────────────────────────────────────────

    # switch key -> getNoticeSetting / updateLitterBoxNoticeSetting field
    NOTICE_FIELDS = {
        "notice_pet_entered": "petEnteredLitterBoxNoticeSwitch",
        "notice_toilet_finished": "petToiletFinishedNoticeSwitch",
        "notice_cleaning_completed": "cleaningCompletedNoticeSwitch",
        "notice_waste_bin_full": "wasteBinFullNoticeSwitch",
        "notice_low_litter": "lowLitterNoticeSwitch",
        "notice_filter_replacement": "filterReplacementNeededNoticeSwitch",
        "notice_device_cleaning": "deviceCleaningNeededNoticeSwitch",
        "notice_health": "healthNoticeSwitch",
        "notice_garbage_bag": "garbageBagReplacementNoticeSwitch",
        "notice_mat_replacement": "matReplacementNoticeSwitch",
    }

    @property
    def notifications_enabled(self) -> bool:
        return bool(self._data.get("getNoticeSetting", {}).get("enableNotice", False))

    # ── Hardware Button Lock ──────────────────────────────────

    @property
    def disable_hardware_button(self) -> bool:
        """Child lock: hardware buttons disabled."""
        return bool(self._data.get("getAttributeSetting", {}).get("disableHardwareButton", False))

    # ── Camera settings ───────────────────────────────────────

    # reidThreshold -> recognition level of the app's 3-step slider
    _RECOGNITION_LEVELS = {"lowest": ("2", 0.75), "medium": ("1", 0.65), "highest": ("0", 0.55)}
    DEFAULT_CAMERA_START = time(8, 0)
    DEFAULT_CAMERA_END = time(20, 0)

    @property
    def camera_active_hours(self) -> str | None:
        """"all_day" (cameraAgingType 1) or "custom" (2)."""
        return {1: "all_day", 2: "custom"}.get(self._data.get("getAttributeSetting", {}).get("cameraAgingType"))

    @property
    def camera_start_time(self) -> time | None:
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("cameraStartTime"))

    @property
    def camera_end_time(self) -> time | None:
        return self._parse_hhmm(self._data.get("getAttributeSetting", {}).get("cameraEndTime"))

    @property
    def recognition_sensitivity(self) -> str | None:
        val = self._data.get("getAttributeSetting", {}).get("reidThreshold")
        if not isinstance(val, (int, float)):
            return None
        return next((k for k, (_, thr) in self._RECOGNITION_LEVELS.items() if abs(val - thr) < 0.001), None)

    @property
    def camera_fill_light(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("enableFillLight", False))

    @property
    def camera_audio_recording(self) -> bool:
        return bool(self._data.get("getAttributeSetting", {}).get("enableAudioRecording", False))

    @property
    def camera_auto_night_vision(self) -> bool:
        """Automatic night vision: AUTO_BLACK_WHITE = on, AUTO_FULL_COLOR = off."""
        return self._data.get("getAttributeSetting", {}).get("nightVisionMode") == "AUTO_BLACK_WHITE"

    # ── Firmware / OTA ────────────────────────────────────────

    @property
    def update_available(self) -> bool:
        upgrade = self._data.get("getUpgrade")
        return bool(upgrade and upgrade.get("jobItemId"))

    @property
    def update_release_notes(self) -> str | None:
        upgrade = self._data.get("getUpgrade")
        return upgrade.get("upgradeDesc") if upgrade else None

    @property
    def update_version(self) -> str | None:
        upgrade = self._data.get("getUpgrade")
        return upgrade.get("targetVersion") if upgrade else None

    @property
    def update_name(self) -> str | None:
        upgrade = self._data.get("getUpgrade")
        return upgrade.get("jobName") if upgrade else None

    @property
    def update_progress(self) -> float:
        upgrade = self._data.get("getUpgrade")
        if not upgrade:
            return 0.0
        progress = upgrade.get("progress")
        return float(progress) if progress is not None else 0.0

    # ── Control Methods ───────────────────────────────────────

    async def _call(self, action: str, request: Awaitable[Any], refresh: bool = False) -> None:
        """Run an API request and raise HomeAssistantError if it fails.

        Raising (instead of only logging) lets the UI and automations see
        that the PETLIBRO cloud refused the command.
        """
        _LOGGER.debug(f"{action} for {self.serial}")
        try:
            await request
        except Exception as err:
            _LOGGER.error(f"Failed to {action} for {self.serial}: {err}")
            raise HomeAssistantError(f"Failed to {action} on {self.name}: {err}") from err
        if refresh:
            await self.refresh()

    async def trigger_manual_clean(self) -> None:
        """Trigger a manual clean cycle. Returns immediately; device response is async."""
        await self._start("CLEAN", "trigger manual clean", self.api.trigger_manual_clean(self.serial))

    async def trigger_empty_waste(self) -> None:
        """Empty all litter from the drum into the waste bin ("Empty All" in the app)."""
        await self._start("EMPTY", "trigger empty waste", self.api.trigger_empty_waste(self.serial))

    async def trigger_level_litter(self) -> None:
        """Trigger litter leveling."""
        await self._start("LEVELING", "trigger level litter", self.api.trigger_level_litter(self.serial))

    # The app has no generic STOP for the Luma, only one cancel action per
    # operation. runningState stays IDLE while an operation runs (the app gets
    # the live state via push), and the device accepts every STOP_* action
    # whether or not that operation runs, so the running operation cannot be
    # detected. Sending all of them cancels whatever runs.
    _STOP_ACTIONS = {"CLEAN": "STOP_CLEAN", "EMPTY": "STOP_EMPTY", "LEVELING": "STOP_LEVELING"}

    async def _start(self, operation: str, action: str, request) -> None:
        await self._call(action, request)
        self._last_started_operation = operation

    async def trigger_stop_action(self) -> None:
        """Cancel the running clean, empty or level operation.

        Sends STOP_CLEAN, STOP_EMPTY and STOP_LEVELING, the one of the
        operation last started from Home Assistant first.
        """
        last = getattr(self, "_last_started_operation", None)
        order = sorted(self._STOP_ACTIONS, key=lambda op: op != last)
        accepted, refused = [], []
        for operation in order:
            action = self._STOP_ACTIONS[operation]
            try:
                await self.api.exec_device_command(self.serial, action, log_errors=False)
            except Exception as err:
                refused.append(f"{action}: {err}")
            else:
                accepted.append(action)
        self._last_started_operation = None
        _LOGGER.debug(f"{self.serial}: cancel accepted={accepted} refused={refused}")
        if not accepted:
            if all("Code: 2039" in r for r in refused):
                # 2039 ("device busy") is also returned when nothing can be cancelled.
                raise HomeAssistantError(
                    f"{self.name} refused to cancel (code 2039, \"device busy\"). "
                    "The Luma also reports this when no operation is running."
                )
            raise HomeAssistantError(f"Failed to cancel the current operation on {self.name}: {'; '.join(refused)}")

    async def trigger_open_door(self) -> None:
        """Open the litter box door."""
        await self._call("open door", self.api.trigger_open_door(self.serial))

    async def trigger_close_door(self) -> None:
        """Close the litter box door."""
        await self._call("close door", self.api.trigger_close_door(self.serial))

    async def set_manual_lid_open(self) -> None:
        """Open the barn door / lid (legacy doorStateChange endpoint)."""
        await self._call("open lid", self.api.set_manual_lid_open(self.serial))

    async def set_sound_switch(self, value: bool) -> None:
        request = self.api.set_sound_on(self.serial) if value else self.api.set_sound_off(self.serial)
        await self._call(f"set sound switch to {value}", request, refresh=True)

    async def set_light_switch(self, value: bool) -> None:
        request = self.api.set_light_on(self.serial) if value else self.api.set_light_off(self.serial)
        await self._call(f"set light switch to {value}", request, refresh=True)

    async def set_deodorization_switch(self, value: bool) -> None:
        """Enable/disable deodorization, keeping the configured mode."""
        await self._call(
            f"set deodorization switch to {value}",
            self.api.set_deodorization_setting(self.serial, self.deodorization_mode, value),
            refresh=True,
        )

    # Defaults the app shows for a schedule that was never set.
    DEFAULT_DEODORIZATION_START = time(8, 0)
    DEFAULT_DEODORIZATION_END = time(20, 0)

    async def _update_deodorization(self, action: str, **fields: Any) -> None:
        """Send the configured mode and master switch together with the changes.

        updateDeodorizationSetting accepts partial updates (other odor control
        settings are kept), but mode and switch are always sent so a request
        can never fall back to a different mode.
        """
        payload = {
            "deodorizationMode": self.deodorization_mode,
            "deodorizationModeSwitch": self.deodorization_mode_switch,
            **fields,
        }
        await self._call(action, self.api.update_deodorization_setting(self.serial, payload), refresh=True)

    def _schedule_fields(self, start: time, end: time) -> dict[str, str]:
        start_s, end_s = start.strftime("%H:%M"), end.strftime("%H:%M")
        # The app stores the same "HH:MM" values in the *Utc fields as well.
        return {
            "deodorizationStartTime": start_s,
            "deodorizationEndTime": end_s,
            "deodorizationStartTimeUtc": start_s,
            "deodorizationEndTimeUtc": end_s,
        }

    async def set_deodorization_mode(self, mode: str) -> None:
        """Set odor control mode: SMART (during cleaning) or PERIOD (schedule)."""
        fields: dict[str, Any] = {"deodorizationMode": mode}
        if mode == "PERIOD":
            fields.update(self._schedule_fields(
                self.deodorization_start_time or self.DEFAULT_DEODORIZATION_START,
                self.deodorization_end_time or self.DEFAULT_DEODORIZATION_END,
            ))
        await self._update_deodorization(f"set odor control mode to {mode}", **fields)

    async def set_manual_deodorization(self, value: bool) -> None:
        """Start or stop manual odor control ("Manual Odor Control" in the app).

        The Luma has no air purifier command: execCmdService VACUUM and PURIFY
        are both refused with SYSTEM_ERROR (1001).
        """
        await self._update_deodorization(
            f"set manual odor control to {value}", manualDeodorizationSwitch=value
        )

    async def set_manual_deodorization_wind_speed(self, speed: str) -> None:
        """Set manual odor control fan speed: LOW or HIGH."""
        await self._update_deodorization(
            f"set manual odor control fan speed to {speed}", manualDeodorizationWindSpeed=speed
        )

    async def set_deodorization_timer_off(self, value: bool) -> None:
        """Turn the timed shut-off of manual odor control on or off."""
        await self._update_deodorization(
            f"set odor control timed shut-off to {value}", deodorizationTimerOffSwitch=value
        )

    async def set_deodorization_timer_off_interval(self, minutes: int) -> None:
        """Set after how many minutes manual odor control shuts off."""
        await self._update_deodorization(
            f"set odor control shut-off to {minutes} min", deodorizationTimerOffInterval=minutes
        )

    async def set_deodorization_wind_speed(self, speed: str) -> None:
        """Set odor control fan speed: LOW or HIGH."""
        await self._update_deodorization(
            f"set odor control fan speed to {speed}", deodorizationWindSpeed=speed
        )

    async def set_deodorization_start_time(self, value: time) -> None:
        await self._update_deodorization(
            f"set odor control schedule start to {value:%H:%M}",
            **self._schedule_fields(value, self.deodorization_end_time or self.DEFAULT_DEODORIZATION_END),
        )

    async def set_deodorization_end_time(self, value: time) -> None:
        await self._update_deodorization(
            f"set odor control schedule end to {value:%H:%M}",
            **self._schedule_fields(self.deodorization_start_time or self.DEFAULT_DEODORIZATION_START, value),
        )

    async def _update_camera(self, action: str, **fields: Any) -> None:
        await self._call(action, self.api.update_pc_camera_setting(self.serial, fields), refresh=True)

    async def set_camera_fill_light(self, value: bool) -> None:
        await self._update_camera(f"set fill light to {value}", enableFillLight=value)

    async def set_camera_audio_recording(self, value: bool) -> None:
        await self._update_camera(f"set audio recording to {value}", enableAudioRecording=value)

    async def set_camera_auto_night_vision(self, value: bool) -> None:
        mode = "AUTO_BLACK_WHITE" if value else "AUTO_FULL_COLOR"
        await self._update_camera(f"set night vision to {mode}", nightVisionMode=mode)

    async def set_camera_active_hours(self, mode: str) -> None:
        """mode: "all_day" or "custom" (uses the stored times, else 08:00-20:00)."""
        if mode == "all_day":
            await self._update_camera("set camera active hours to all day", cameraAgingType=1)
            return
        start = self.camera_start_time or self.DEFAULT_CAMERA_START
        end = self.camera_end_time or self.DEFAULT_CAMERA_END
        await self._update_camera(
            "set camera active hours to custom", cameraAgingType=2,
            cameraStartTime=start.strftime("%H:%M"), cameraEndTime=end.strftime("%H:%M"),
        )

    async def _set_camera_times(self, start: time, end: time) -> None:
        times = {"cameraStartTime": start.strftime("%H:%M"), "cameraEndTime": end.strftime("%H:%M")}
        if self.camera_active_hours == "custom":
            await self._update_camera("set camera active hours", cameraAgingType=2, **times)
            return
        # With "all day" the server ignores the times; store them via "custom"
        # and switch back, so the mode does not change.
        await self._call("store camera active hours", self.api.update_pc_camera_setting(self.serial, {"cameraAgingType": 2, **times}))
        await self._update_camera("restore camera all day", cameraAgingType=1)

    async def set_camera_start_time(self, value: time) -> None:
        await self._set_camera_times(value, self.camera_end_time or self.DEFAULT_CAMERA_END)

    async def set_camera_end_time(self, value: time) -> None:
        await self._set_camera_times(self.camera_start_time or self.DEFAULT_CAMERA_START, value)

    async def set_recognition_sensitivity(self, level: str) -> None:
        """level: "lowest", "medium" or "highest"."""
        await self._call(
            f"set pet recognition sensitivity to {level}",
            self.api.update_ai_threshold_level(self.serial, self._RECOGNITION_LEVELS[level][0]),
            refresh=True,
        )

    async def set_hardware_button_lock(self, value: bool) -> None:
        await self._call(f"set child lock to {value}", self.api.set_hardware_button_lock(self.serial, value), refresh=True)

    async def _update_sleep(self, action: str, **fields: Any) -> None:
        await self._call(action, self.api.update_sleep_mode_setting(self.serial, fields), refresh=True)

    async def set_sleep_mode(self, value: bool) -> None:
        await self._update_sleep(f"set sleep mode to {value}", enableSleepMode=value)

    async def set_sleep_auto_clean(self, value: bool) -> None:
        await self._update_sleep(f"set cleaning in sleep mode to {value}", enableAutoCleanInSleepMode=value)

    async def set_sleep_deodorization(self, value: bool) -> None:
        await self._update_sleep(f"set odor control in sleep mode to {value}", enableDeodorizationInSleepMode=value)

    async def _set_sleep_times(self, start: time, end: time) -> None:
        # The times are only stored together with sleepModeType 2.
        await self._update_sleep(
            "set sleep mode times", sleepModeType=2,
            sleepStartTime=start.strftime("%H:%M"), sleepEndTime=end.strftime("%H:%M"),
        )

    async def set_sleep_start_time(self, value: time) -> None:
        await self._set_sleep_times(value, self.sleep_end_time or time(22, 0))

    async def set_sleep_end_time(self, value: time) -> None:
        await self._set_sleep_times(self.sleep_start_time or time(7, 0), value)

    async def set_notice(self, key: str, value: bool) -> None:
        field = self.NOTICE_FIELDS[key]
        await self._call(f"set {field} to {value}", self.api.update_litter_box_notice_setting(self.serial, {field: value}), refresh=True)

    async def set_notifications_enabled(self, value: bool) -> None:
        notice = self._data.get("getNoticeSetting", {})
        fields = {"enableNotice": value}
        # keep the notification time window as it is
        for key in ("noticeType", "noticeStartTime", "noticeEndTime"):
            if key in notice:
                fields[key] = notice[key]
        await self._call(f"set notifications to {value}", self.api.update_notice_setting(self.serial, fields), refresh=True)

    async def set_cleaning_reset(self) -> None:
        """Reset the machine-cleaning countdown (remainingCleaningDays / cleanState)."""
        await self._call("reset machine cleaning", self.api.set_cleaning_reset(self.serial), refresh=True)

    async def set_filter_reset(self) -> None:
        """Reset the filter-replacement countdown (remainingReplacementDays / filterState)."""
        await self._call("reset filter", self.api.set_filter_reset(self.serial), refresh=True)

    async def _update_clean_mode(self, action: str, **fields: Any) -> None:
        await self._call(action, self.api.update_clean_mode_setting(self.serial, fields), refresh=True)

    async def set_clean_mode(self, mode: str) -> None:
        """Set clean mode: AUTO (auto clean) or PLAN (scheduled cleaning)."""
        await self._update_clean_mode(f"set clean mode to {mode}", cleanMode=mode)

    async def set_clean_mode_enable(self, value: bool) -> None:
        await self._update_clean_mode(f"set cleaning mode to {value}", cleanModeEnable=value)

    async def set_clean_delay_minutes(self, minutes: float) -> None:
        await self._update_clean_mode(f"set cleaning delay to {minutes:g} min", autoDelaySec=int(round(minutes)) * 60)

    async def set_avoid_repeat_clean(self, value: bool) -> None:
        await self._update_clean_mode(f"set avoid repeated cleaning to {value}", avoidRepeatClean=value)

    async def set_waste_cover_assist(self, value: bool) -> None:
        await self._update_clean_mode(f"set waste cover assist to {value}", enableAdsorption=value)

    async def set_volume(self, volume: int) -> None:
        """Set speaker volume (0-100)."""
        await self._call(f"set volume to {volume}", self.api.set_volume(self.serial, volume), refresh=True)


def _notice_property(field: str) -> property:
    return property(lambda self: bool(self._data.get("getNoticeSetting", {}).get(field, False)))


# One read-only property per notification switch, e.g. notice_low_litter.
for _key, _field in LumaSmartLitterBox.NOTICE_FIELDS.items():
    setattr(LumaSmartLitterBox, _key, _notice_property(_field))
