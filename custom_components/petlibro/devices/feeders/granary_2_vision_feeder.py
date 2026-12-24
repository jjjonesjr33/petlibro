import aiohttp
from logging import getLogger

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

    async def set_manual_feed(self) -> None:
        """Trigger manual feeding, dispensing into both bowls in dual-bowl mode.

        On dual-bowl devices grainNum alone is silently ignored by
        /device/device/manualFeeding, so the per-bowl amounts
        leftGrainNum/rightGrainNum have to be sent as well.
        """
        _LOGGER.debug(f"Triggering manual feed for {self.serial}")
        try:
            feed_quantity = getattr(self, "manual_feed_quantity", 1)  # Default to 1 if not set
            bowls = ["left", "right"] if self.supports_dual_bowl else None
            await self.api.set_manual_feed(self.serial, feed_quantity, bowls=bowls)
            await self.refresh()  # Refresh the state after the action
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger manual feed for {self.serial}: {err}")
            raise PetLibroAPIError(f"Error triggering manual feed: {err}")
