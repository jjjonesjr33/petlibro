import aiohttp
from logging import getLogger
from zoneinfo import ZoneInfo

from homeassistant.util import dt as dt_util

from ...exceptions import PetLibroAPIError
from .granary_smart_camera_feeder import GranarySmartCameraFeeder

_LOGGER = getLogger(__name__)


def _numeric_value(value: object) -> float | None:
    """Return an API number as a float without treating booleans as numbers."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class Granary2VisionFeeder(GranarySmartCameraFeeder):
    """Represents the Granary 2 Vision feeder.

    Subclass of GranarySmartCameraFeeder so the device loads and
    reuses its entities. Can be split into a standalone class if desired.
    """

    async def refresh(self):
        """Refresh the device data from the API."""
        await super().refresh()
        try:
            free_feeding_setting = await self.api.device_get_free_feeding_setting(self.serial)
            self.update_data({
                "freeFeedingSetting": free_feeding_setting or {},
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing free feeding setting for Granary2VisionFeeder: {err}")

        # Isolated in its own error handler: TUTK credential retrieval failing
        # (e.g. no camera entitlement) shouldn't disrupt the rest of the refresh.
        try:
            tutk_info = await self.api.device_tutk_info(self.serial)
            self.update_data({
                "tutkInfo": tutk_info or {},
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing TUTK camera info for Granary2VisionFeeder: {err}")

        try:
            data_real_info = await self.api.device_data_real_info(self.serial)
            self.update_data({
                "dataRealInfo": data_real_info or {},
            })
        except PetLibroAPIError as err:
            self.update_data({"dataRealInfo": {}})
            _LOGGER.error(f"Error refreshing data real info for Granary2VisionFeeder: {err}")

        try:
            calendar_today = await self.api.device_feeding_plan_calendar_today(self.serial)
            self.update_data({
                "calendarFeedingPlanToday": calendar_today or {},
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing calendar today feeding plan for Granary2VisionFeeder: {err}")

        try:
            calendar_list = await self.api.device_feeding_plan_calendar_list(
                self.serial, self._today_execution_day()
            )
            plans = (
                calendar_list.get("plans", [])
                if isinstance(calendar_list, dict)
                else (calendar_list or [])
            )
            self.update_data({
                "calendarFeedingPlan": self._normalize_calendar_plans(plans),
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Error refreshing calendar feeding plan list for Granary2VisionFeeder: {err}")

    def _device_timezone_name(self) -> str:
        """Return the device's IANA timezone name, falling back to Home Assistant's timezone."""
        for section in ("dataRealInfo", "realInfo"):
            tz = (self._data.get(section) or {}).get("timezone")
            if isinstance(tz, str) and tz:
                return tz
        return str(dt_util.DEFAULT_TIME_ZONE)

    def _today_execution_day(self) -> str:
        """Return today's YYYY-MM-DD date in the device's timezone."""
        tz_name = self._device_timezone_name()
        try:
            return dt_util.now(ZoneInfo(tz_name)).strftime("%Y-%m-%d")
        except Exception:
            return dt_util.now().strftime("%Y-%m-%d")

    def _normalize_calendar_plans(self, plans: list) -> list[dict]:
        """Normalize calendar feeding plan entries to match the legacy plan schema."""
        timezone = self._device_timezone_name()
        meal_call_switch = bool(
            self._data.get("dataRealInfo", {}).get("mealCallSwitch", False)
        )
        normalized: list[dict] = []
        for plan in plans:
            if not isinstance(plan, dict):
                continue
            plan_id = plan.get("id") or plan.get("planId")
            if plan_id is None:
                continue
            normalized.append({
                **plan,
                "id": plan_id,
                "timezone": plan.get("timezone") or timezone,
                "repeatDay": plan.get("repeatDay") or "[]",
                "enableAudio": plan.get("enableAudio", meal_call_switch),
            })
        return normalized

    @property
    def feeding_plan_state(self) -> bool:
        """Return True when the device is in schedule-based ('PLAN') feeding mode."""
        if self.feeding_mode is not None:
            return self.feeding_mode == "PLAN"
        return super().feeding_plan_state

    @property
    def enable_feeding_plan(self) -> bool:
        """Return whether schedule-based feeding is currently active."""
        return self.feeding_plan_state

    @property
    def feeding_plan_today_data(self) -> dict:
        """Return today's feeding plan data from the calendar API."""
        return self._data.get("calendarFeedingPlanToday", {})

    @property
    def feeding_plan_data(self) -> dict:
        """Return the normalized calendar feeding plans keyed by string plan ID."""
        return {
            str(plan["id"]): plan
            for plan in self._data.get("calendarFeedingPlan", [])
            if isinstance(plan, dict) and "id" in plan
        } or {}

    @property
    def get_next_feed(self) -> dict:
        """Return the next scheduled feed when in PLAN mode, or empty in FREE mode."""
        if self.feeding_mode == "FREE":
            return {}
        return super().get_next_feed

    @property
    def night_vision(self) -> str:
        """Return the current night vision mode.

        Unlike the Granary Smart Camera Feeder, this device reports night
        vision under getAttributeSetting.nightVisionMode; realInfo.nightVision
        is always null.
        """
        return self._data.get("getAttributeSetting", {}).get("nightVisionMode", "unknown")

    @property
    def left_food_low(self) -> bool | None:
        """Return True if the left grain warehouse is low, or None if this unit doesn't report it."""
        if not self.supports_dual_bowl:
            return None
        value = self._data.get("realInfo", {}).get("leftWarehouseSurplusGrain")
        if value is None:
            return None
        return not bool(value)

    @property
    def right_food_low(self) -> bool | None:
        """Return True if the right grain warehouse is low, or None if this unit doesn't report it."""
        if not self.supports_dual_bowl:
            return None
        value = self._data.get("realInfo", {}).get("rightWarehouseSurplusGrain")
        if value is None:
            return None
        return not bool(value)

    @property
    def pet_detection_enabled(self) -> bool:
        """Return whether AI pet detection is enabled."""
        return bool(self._data.get("getAttributeSetting", {}).get("petDetectionSwitch", False))

    @property
    def human_detection_enabled(self) -> bool:
        """Return whether AI human detection is enabled."""
        return bool(self._data.get("realInfo", {}).get("enableHumanDetection", False))

    @property
    def talk_channel_active(self) -> bool:
        """Return whether a 2-way talk session is currently active."""
        return bool(self._data.get("realInfo", {}).get("talkChannelState", False))

    @property
    def radar_sensing_level(self) -> str:
        """Return the current radar sensing/trigger level."""
        return self._data.get("realInfo", {}).get("radarSensingLevel", "unknown")

    @property
    def free_feeding_per_grain(self) -> float | None:
        """Return the amount dispensed per Free Feeding (Smart Feed) top-up."""
        value = self._data.get("freeFeedingSetting", {}).get("freePerGrainNum")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def free_feeding_daily_max(self) -> float | None:
        """Return the max number of Free Feeding top-ups allowed per day."""
        value = self._data.get("freeFeedingSetting", {}).get("freeDailyMaxNum")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def free_feeding_leftover_weight(self) -> float | None:
        """Return the minimum food-left threshold that pauses Free Feeding."""
        value = self._data.get("freeFeedingSetting", {}).get("freeLeftoverWeight")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def free_feeding_wait_seconds(self) -> float | None:
        """Return the wait time (seconds) Free Feeding uses between checks."""
        value = self._data.get("freeFeedingSetting", {}).get("freeWaitSeconds")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def feeding_mode(self) -> str | None:
        """Return the device's current feeding mode: 'FREE' (Smart Feed) or 'PLAN' (schedule-based)."""
        return self._data.get("dataRealInfo", {}).get("feedingMode")

    @property
    def bowl_mode(self) -> str | None:
        """Return the configured bowl mode."""
        value = self._data.get("bowlMode")
        if not isinstance(value, str):
            value = self._data.get("dataRealInfo", {}).get("bowlMode")
        return value if isinstance(value, str) else None

    @property
    def supports_single_bowl(self) -> bool:
        """Return whether this product uses combined single-bowl telemetry."""
        return self.bowl_mode == "SINGLE_BOWL"

    @property
    def supports_dual_bowl(self) -> bool:
        """Return whether this product reports separate left/right bowl telemetry."""
        return self.bowl_mode not in (None, "SINGLE_BOWL")

    @property
    def remaining_food_weight(self) -> float | None:
        """Return the food remaining in a single bowl, in grams."""
        if not self.supports_single_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("remainingGrain"))

    @property
    def left_remaining_food_weight(self) -> float | None:
        """Return the food remaining in the left bowl, in grams."""
        if not self.supports_dual_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("leftRemainingGrain"))

    @property
    def right_remaining_food_weight(self) -> float | None:
        """Return the food remaining in the right bowl, in grams."""
        if not self.supports_dual_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("rightRemainingGrain"))

    @property
    def auto_feed_max_weight(self) -> float | None:
        """Return the configured automatic-feed bowl maximum, in grams."""
        return _numeric_value(self._data.get("dataRealInfo", {}).get("autoFeedMaxWeight"))

    @property
    def max_feedable(self) -> float | None:
        """Return the number of additional portions feedable into a single bowl."""
        if not self.supports_single_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("maxFeedable"))

    @property
    def left_max_feedable(self) -> float | None:
        """Return the number of additional portions feedable into the left bowl."""
        if not self.supports_dual_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("leftMaxFeedable"))

    @property
    def right_max_feedable(self) -> float | None:
        """Return the number of additional portions feedable into the right bowl."""
        if not self.supports_dual_bowl:
            return None
        return _numeric_value(self._data.get("dataRealInfo", {}).get("rightMaxFeedable"))

    @property
    def portion_to_gram_ratio(self) -> float | None:
        """Return the number of grams represented by one feeder portion."""
        return _numeric_value(self._data.get("dataRealInfo", {}).get("portionToGramRatio"))

    @property
    def auto_stop_feed_enabled(self) -> bool | None:
        """Return whether feeding stops at the configured bowl maximum."""
        value = self._data.get("dataRealInfo", {}).get("autoStopFeedSwitch")
        return value if isinstance(value, bool) else None

    @property
    def camera_auth_info(self) -> str | None:
        """Return the Kalay/TUTK per-device camera auth info string.

        Not returned by /member/third/tutk/info (that endpoint only returns
        the account-level userToken/appTutkUrl) - this comes from realInfo.
        """
        return self._data.get("realInfo", {}).get("cameraAuthInfo")

    @property
    def tutk_user_token(self) -> str | None:
        """Return the Kalay/TUTK user token used to establish a P2P session."""
        return self._data.get("tutkInfo", {}).get("userToken")

    @property
    def tutk_app_url(self) -> str | None:
        """Return the Kalay/TUTK app URL/endpoint for this account."""
        return self._data.get("tutkInfo", {}).get("appTutkUrl")

    async def set_free_feeding_mode(self) -> None:
        """Enable Free Feeding (Smart Feed) mode."""
        _LOGGER.debug(f"Enabling Free Feeding mode for {self.serial}")
        try:
            await self.api.set_feeding_mode(self.serial, "FREE")
            await self.refresh()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to enable Free Feeding mode for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error enabling Free Feeding mode: {err}")

    async def set_plan_feeding_mode(self) -> None:
        """Switch back to schedule-based (Feeding Plan) mode."""
        _LOGGER.debug(f"Enabling Plan feeding mode for {self.serial}")
        try:
            await self.api.set_feeding_mode(self.serial, "PLAN")
            await self.refresh()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to enable Plan feeding mode for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error enabling Plan feeding mode: {err}")

    async def feeding_plan_toggle(self, plan: dict) -> None:
        """Enable or disable a feeding plan via the calendar API."""
        execution_day = plan.get("executionDay") or self._today_execution_day()
        await self.api.feeding_plan_calendar_enable(
            self.serial,
            plan["id"],
            bool(plan.get("enable", True)),
            execution_day,
        )

    async def feeding_plan_delete(self, plan_id: int) -> None:
        """Remove a feeding plan via the calendar API."""
        existing = self.feeding_plan_data.get(str(plan_id), {})
        execution_day = existing.get("executionDay") or self._today_execution_day()
        await self.api.feeding_plan_calendar_remove(self.serial, plan_id, execution_day)

    async def feeding_plan_today_skip(self, plan_id: int, skip: bool) -> None:
        """Skip or un-skip a feeding plan for today via the calendar API."""
        await self.api.feeding_plan_calendar_enable(
            self.serial,
            plan_id,
            not skip,
            self._today_execution_day(),
        )

    async def feeding_plan_add(self, plan: dict) -> None:
        """Create a new feeding plan via the calendar API."""
        await self.api.feeding_plan_calendar_create(
            self.serial, plan, self._today_execution_day()
        )

    async def feeding_plan_update(self, plan: dict) -> None:
        """Update an existing feeding plan via the calendar API."""
        await self.api.feeding_plan_calendar_update(
            self.serial, plan, self._today_execution_day()
        )
