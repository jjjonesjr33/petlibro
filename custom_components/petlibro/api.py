"Standalone PETLIBRO API"
## API Info
# https://api.us.petlibro.com/device/device/list
# https://api.us.petlibro.com/device/device/baseInfo
# https://api.us.petlibro.com/device/device/realInfo
# https://api.us.petlibro.com/data/data/realInfo
# https://api.us.petlibro.com/data/deviceDrinkWater/todayDrinkData
# https://api.us.petlibro.com/device/setting/getAttributeSetting
# https://api.us.petlibro.com/data/event/deviceEventsV2
# https://api.us.petlibro.com/device/ota/getUpgrade
# https://api.us.petlibro.com/device/data/grainStatus
# https://api.us.petlibro.com/device/feedingPlan/todayNew
# https://api.us.petlibro.com/device/feedingPlan/list
# https://api.us.petlibro.com/device/wetFeedingPlan/wetListV3

import asyncio
from logging import getLogger
from hashlib import md5
import sys
from urllib.parse import urljoin
from typing import Any, Dict, List, TypeAlias
from datetime import timedelta
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.dt import utcnow
from .exceptions import PetLibroAPIError, PetLibroInvalidAuth
from aiohttp import ClientSession

import aiohttp
import uuid  # To generate unique request IDs

JSON: TypeAlias = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None
_LOGGER = getLogger(__name__)

class PetLibroSession:
    """PetLibro AIOHTTP session"""
    
    def __init__(self, base_url: str, websession: ClientSession, email: str, password: str, region: str, token: str | None = None, time_zone: str | None = None):
        self.base_url = base_url
        self.websession = websession
        self.token = token
        self.email = email
        self.password = password
        self.region = region
        self.headers = {
            "source": "ANDROID",
            "language": "EN",
            "timezone": time_zone or "America/Chicago",
            "version": "1.3.45",
        }

    async def post(self, path: str, **kwargs: Any) -> JSON:
        """POST method for PetLibro API."""
        return await self.request("POST", path, **kwargs)

    async def post_serial(self, path: str, serial: str, **kwargs: Any) -> JSON:
        """POST request with device serial in the payload."""
        json_data = kwargs.get("json", {})
        json_data["id"] = serial  # Add serial as 'id'
        json_data["deviceSn"] = serial  # Add serial as 'deviceSn'
        kwargs["json"] = json_data
        return await self.request("POST", path, **kwargs)

    async def get(self, path: str, params: dict = None, **kwargs: Any) -> JSON:
        """GET method for the PetLibro API."""
        return await self.request("GET", path, params=params, **kwargs)

    async def request(self, method: str, url: str, **kwargs: Any) -> JSON:
        """Make a request."""
        joined_url = urljoin(self.base_url, url)
        _LOGGER.debug(f"Making {method} request to {joined_url}")

        if "headers" not in kwargs:
            kwargs["headers"] = {}

        # Add default headers
        headers = self.headers.copy()
        headers.update(kwargs["headers"].copy())
        kwargs["headers"] = headers

        # Set Content-Type to JSON explicitly
        kwargs["headers"]["Content-Type"] = "application/json"

        if self.token is not None:
            kwargs["headers"]["token"] = self.token
            _LOGGER.debug("Using token from config entry")
        else:
            _LOGGER.warning("No token available for request. Attempting to log in...")

        # Send the request, retrying on 5xx server errors before parsing JSON.
        # Each response stays in its own context so .json() is always called
        # while the response is still alive and every response is released.
        max_retries = 3  # initial request + 2 retries
        retry_delay = 2
        resp_status = None
        data = None
        for attempt in range(max_retries):
            async with self.websession.request(method, joined_url, **kwargs) as resp:
                _LOGGER.debug(f"Received response status: {resp.status}")
                resp_status = resp.status

                if resp.status >= 500 and attempt < max_retries - 1:
                    _LOGGER.warning(
                        "Retrying %s %s (attempt %d/%d) after status %d",
                        method, joined_url, attempt + 1, max_retries - 1, resp.status,
                    )
                    await asyncio.sleep(retry_delay)
                    continue

                try:
                    data = await resp.json()
                except Exception as e:
                    raise PetLibroAPIError(f"Error parsing response JSON: {e}")

                _LOGGER.debug(f"Response data: {data}")

                if resp.status != 200:
                    raise PetLibroAPIError(f"Request failed with status: {resp.status}")

                break

        if resp_status is not None and resp_status != 200:
            raise PetLibroAPIError(f"Request failed with status: {resp_status}")

        if data.get("code") == 1009:  # NOT_YET_LOGIN error code
            _LOGGER.debug(f"NOT_YET_LOGIN error occurred for {joined_url}. Trying re-login.")
            # Trigger a re-login and get the new token
            new_token = await self.re_login()
            kwargs["headers"]["token"] = new_token
            _LOGGER.debug(f"Retrying request with new token: {new_token}")

            # Retry the request with the new token
            async with self.websession.request(method, joined_url, **kwargs) as retry_resp:
                retry_data = await retry_resp.json()
                _LOGGER.debug(f"Retry response: {retry_data}")
                return retry_data.get("data")

        if data.get("code") == 1102:  # ILLEGAL_PASSWORD error code
            raise PetLibroInvalidAuth(f"Code: {data.get('code')}, Message: {data.get('msg')}")

        if data.get("code") != 0:
            raise PetLibroAPIError(f"Code: {data.get('code')}, Message: {data.get('msg')}")

        return data.get("data") or {}

    async def re_login(self) -> str:
        """Re-login to get a new token when the old one expires."""
        try:
            _LOGGER.debug(f"Attempting re-login with email: {self.email} and region: {self.region}")

            async with self.websession.post(
                urljoin(self.base_url, "/member/auth/login"),
                json={
                    "appId": PetLibroAPI.APPID,
                    "appSn": PetLibroAPI.APPSN,
                    "country": self.region,
                    "email": self.email,
                    "password": PetLibroAPI.hash_password(self.password),
                    "phoneBrand": "",
                    "phoneSystemVersion": "",
                    "timezone": self.headers["timezone"],
                    "thirdId": None,
                    "type": None
                },
                headers=self.headers
            ) as response:
                _LOGGER.debug(f"Re-login response status: {response.status}")

                if response.status != 200:
                    raise PetLibroAPIError(f"Failed to login, status: {response.status}")

                response_data = await response.json()
                _LOGGER.debug(f"Re-login response data: {response_data}")

                if not isinstance(response_data, dict) or "token" not in response_data.get("data", {}):
                    raise PetLibroAPIError("Token not found during login.")

                # Get the new token from response data
                new_token = response_data["data"]["token"]
                self.token = new_token  # Update the session token

                # Save the new token in the config entry
                if hasattr(self, 'api') and self.api.hass and self.api.config_entry:
                    _LOGGER.debug(f"Saving new token to config entry: {self.token}")
                    self.api.hass.config_entries.async_update_entry(
                        self.api.config_entry,
                        data={**self.api.config_entry.data, "token": self.token}
                    )

                return new_token

        except aiohttp.ClientError as e:
            _LOGGER.error(f"Re-login failed due to a client error: {e}")
            raise PetLibroAPIError(f"Client error during re-login: {e}")

        except Exception as e:
            _LOGGER.error(f"Re-login attempt failed due to an unexpected error: {e}")
            raise PetLibroAPIError(f"Unexpected error during re-login: {e}")

class PetLibroAPI:
    """PetLibro API class"""

    APPID = 1
    APPSN = "c35772530d1041699c87fe62348507a8"
    API_URLS = {
        "US": "https://api.us.petlibro.com"
    }

    def __init__(self, session: ClientSession, time_zone: str, region: str, email: str, password: str, token: str | None = None, config_entry=None, hass=None):
        """Initialize."""
        self.session = PetLibroSession(self.API_URLS[region], session, email, password, region, token, time_zone)
        self.region = region
        self.time_zone = time_zone
        self.email = email  # Store email for login/re-login
        self.password = password  # Store password for login/re-login
        self.token = token
        self.config_entry = config_entry
        self.hass = hass

        # Inject the API reference into the session for token saving
        self.session.api = self

        # Load the saved token if available
        if config_entry and "token" in config_entry.data:
            self.token = config_entry.data["token"]
            _LOGGER.debug(f"Loaded saved token: {self.token}")

        self._last_api_call_times = {}  # To store last call time per device
        self._cached_responses = {}  # To store cached responses for short periods

        if "PL_PetAPI" not in sys.modules:
            from .pets.api import PL_PetAPI
        self.pets = PL_PetAPI(self.hass, self.config_entry, self.session)

    @staticmethod
    def hash_password(password: str) -> str:
        """Generate the password hash for the API"""
        return md5(password.encode("UTF-8")).hexdigest()

    async def login(self, email: str, password: str) -> str:
        """Login to the API and retrieve the token"""
        _LOGGER.debug("Attempting to log in with email: %s", email)
        
        try:
            # Use the request method with "POST" instead of post()
            data = await self.session.request("POST", "/member/auth/login", json={
                "appId": self.APPID,
                "appSn": self.APPSN,
                "country": self.region,
                "email": email,
                "password": self.hash_password(password),
                "phoneBrand": "",
                "phoneSystemVersion": "",
                "timezone": self.time_zone,
                "thirdId": None,
                "type": None
            })

            if not isinstance(data, dict) or "token" not in data or not isinstance(data["token"], str):
                _LOGGER.error("No token found during login. Response data: %s", data)
                raise PetLibroAPIError("No token found during login.")

            self.session.token = data["token"]
            _LOGGER.debug("Login successful")
            return self.session.token

        except PetLibroInvalidAuth as e:
            _LOGGER.error(f"Login failed: {e}")
            raise
        except Exception as e:
            _LOGGER.error(f"Login failed: {e}")
            raise PetLibroAPIError(f"Login attempt failed: {e}")

    async def get_device_real_info(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_realInfo")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping realInfo request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_realInfo", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/device/device/realInfo", json={
                "id": device_id,
                "deviceSn": device_id
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_realInfo"] = now
            self._cached_responses[f"{device_id}_realInfo"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching realInfo for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching realInfo for device {device_id}: {e}")

    async def get_device_data_real_info(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_dataRealInfo")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping dataRealInfo request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_dataRealInfo", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/data/data/realInfo", json={
                "id": device_id,
                "deviceSn": device_id
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_dataRealInfo"] = now
            self._cached_responses[f"{device_id}_dataRealInfo"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching _dataRealInfo for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching _dataRealInfo for device {device_id}: {e}")

    async def get_device_drink_water(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_drinkWater")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping drinkWater request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_drinkWater", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/data/deviceDrinkWater/todayDrinkData", json={
                "id": device_id,
                "deviceSn": device_id
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_drinkWater"] = now
            self._cached_responses[f"{device_id}_drinkWater"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching _drinkWater for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching _drinkWater for device {device_id}: {e}")

    async def get_device_attribute_settings(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_getAttributeSetting")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping getAttributeSetting request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_getAttributeSetting", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/device/setting/getAttributeSetting", json={
                "id": device_id,
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_getAttributeSetting"] = now
            self._cached_responses[f"{device_id}_getAttributeSetting"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching getAttributeSetting for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching getAttributeSetting for device {device_id}: {e}")

    async def get_device_upgrade(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_getUpgrade")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping getUpgrade request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_getUpgrade", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/device/ota/getUpgrade", json={
                "id": device_id,
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_getUpgrade"] = now
            self._cached_responses[f"{device_id}_getUpgrade"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching getUpgrade for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching getUpgrade for device {device_id}: {e}")

    async def get_device_base_info(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_baseInfo")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping baseInfo request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_baseInfo", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/device/setting/baseInfo", json={
                "id": device_id,
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_baseInfo"] = now
            self._cached_responses[f"{device_id}_baseInfo"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching baseInfo for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching baseInfo for device {device_id}: {e}")

    async def get_device_work_record(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_work_record")

        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping workRecord request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_work_record", {})

        try:
            thirty_days_ago = now - timedelta(days=30)
            start_time = int(thirty_days_ago.timestamp() * 1000)
            end_time = int(now.timestamp() * 1000)

            # Make the actual POST request
            response_data = await self.session.request("POST", "/device/workRecord/list", json={
                "deviceSn": device_id,
                "startTime": start_time,
                "endTime": end_time,
                "size": 25,
                "type": ["GRAIN_OUTPUT_SUCCESS"]
            })

            # Log and inspect what actually came back
            _LOGGER.debug("Raw response_data from workRecord: %s", response_data)
            _LOGGER.debug("Type of response_data: %s", type(response_data))

            # Just save whatever we got — don't attempt .json()
            self._last_api_call_times[f"{device_id}_work_record"] = now
            self._cached_responses[f"{device_id}_work_record"] = response_data

            return response_data

        except Exception as e:
            _LOGGER.error(f"Error fetching workRecord for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching workRecord for device {device_id}: {e}")

    async def get_device_events(self, device_id: str) -> dict:
        """Fetch real-time information for a device, with caching to prevent frequent requests."""
        now = utcnow()
        last_call_time = self._last_api_call_times.get(f"{device_id}_events")

        # If we made the request within the last 10 seconds, return cached response
        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping deviceEvents request for {device_id}, using cached response.")
            return self._cached_responses.get(f"{device_id}_events", {})

        # Otherwise, make the API call and update cache
        try:
            response = await self.session.request("POST", "/data/event/deviceEventsV2", json={
                "id": device_id,
            })

            # Store the time of the API call and the cached response
            self._last_api_call_times[f"{device_id}_events"] = now
            self._cached_responses[f"{device_id}_events"] = response

            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching deviceEvents for device {device_id}: {e}")
            raise PetLibroAPIError(f"Error fetching deviceEvents for device {device_id}: {e}")

    async def get_default_matrix(self, device_sn: str) -> dict:
        """
        Fetch the default matrix for a device using a GET request.
        
        :param device_sn: The serial number of the device.
        :return: The default matrix data.
        """
        # Check cache for recently fetched data
        now = utcnow()
        cache_key = f"{device_sn}_getDefaultMatrix"
        last_call_time = self._last_api_call_times.get(cache_key)

        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Using cached response for getDefaultMatrix: {device_sn}")
            return self._cached_responses.get(cache_key, {})

        # Make the API call
        try:
            # Copy the default headers to include them in the request
            headers = self.session.headers.copy()
            headers.update({
                "accept-encoding": "gzip",
            })

            response = await self.session.get(
                path="/device/device/getDefaultMatrix",
                params={"deviceSn": device_sn},
                headers=headers
            )

            # Cache the response
            self._last_api_call_times[cache_key] = now
            self._cached_responses[cache_key] = response
            return response
        except Exception as e:
            _LOGGER.error(f"Error fetching default matrix for device {device_sn}: {e}")
            raise PetLibroAPIError(f"Failed to fetch default matrix: {e}")

    async def logout(self):
        """Logout of the API and reset the token"""
        await self.session.post("/member/auth/logout")
        self.session.token = None
        _LOGGER.debug("Logout successful, token cleared.")

    async def list_devices(self) -> List[dict]:
        """
        List all account devices.

        :raises PetLibroAPIError: In case of API error
        :return: List of devices
        """
        _LOGGER.debug("Requesting list of devices")
        return await self.session.post("/device/device/list", json={})  # Ensure JSON is passed here

    async def device_base_info(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/device/baseInfo", serial)

    async def device_real_info(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/device/realInfo", serial)

    async def device_data_real_info(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/data/data/realInfo", serial)

    async def device_drink_water(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/data/deviceDrinkWater/todayDrinkData", serial)

    async def device_attribute_settings(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/setting/getAttributeSetting", serial)

    async def device_events(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/data/event/deviceEventsV2", serial)

    async def tutk_info(self) -> Dict[str, Any]:
        """Fetch the TUTK/Kalay session info (userToken + appTutkUrl) for the account.

        The endpoint is account-scoped (member/third) and returns the same
        credentials to primary and shared accounts; see issue #267. Uses an
        empty payload.
        """
        _LOGGER.debug("Requesting TUTK session info")
        return await self.session.post("/member/third/tutk/info", json={})

    async def device_upgrade(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/ota/getUpgrade", serial)

    async def device_grain_status(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/data/grainStatus", serial)

    async def device_feeding_plan_today_new(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/feedingPlan/todayNew", serial)

    async def device_feeding_plan_list(self, serial: str) -> List[Dict[str, Any]]:
        return await self.session.post_serial("/device/feedingPlan/list", serial)

    async def device_wet_feeding_plan(self, serial: str) -> Dict[str, Any]:
        return await self.session.post_serial("/device/wetFeedingPlan/wetListV3", serial)

    async def device_get_free_feeding_setting(self, serial: str) -> Dict[str, Any]:
        """Get Free Feeding (Smart Feed) mode settings: per-feed amount, daily max, leftover threshold, wait time."""
        return await self.session.post_serial("/device/device/getFreeFeedingSetting", serial)

    async def set_feeding_mode(self, serial: str, mode: str) -> None:
        """Set the device's feeding mode (e.g. 'FREE' for Free/Smart Feeding)."""
        await self.session.post("/device/device/updateFeedingMode", json={
            "deviceSn": serial,
            "mode": mode
        })

    async def device_tutk_info(self, serial: str) -> Dict[str, Any]:
        """Get Kalay/TUTK P2P camera credentials (UID, auth token, app URL) for a camera-equipped device.

        This is the credential layer only - it does not itself provide a video stream.
        An external TUTK-compatible client/bridge is needed to actually pull video.
        """
        return await self.session.post_serial("/member/third/tutk/info", serial)

    async def device_get_bound_pets(self, device_sn: str) -> list[dict]:
        """Get pets bound to a device."""
        _LOGGER.debug("Requesting pets bound to device sn: %s", device_sn)

        try:
            data = await self.session.post("/device/devicePetRelation/getBoundPets", json={"deviceSn": device_sn})
        except Exception as exc:
            raise PetLibroAPIError("Failed to fetch list of bound pets") from exc

        if data and not isinstance(data, list):
            raise PetLibroAPIError(f"Invalid bound pets response format: {data}")
        
        _LOGGER.debug("Bound pets retrieved successfully")
        return data or []

    async def device_wear_list(self, device_sn: str) -> list[dict]:
        """Get wear/RFID data for pets bound to a device, with caching."""
        now = utcnow()
        cache_key = f"{device_sn}_wearListV2"
        last_call_time = self._last_api_call_times.get(cache_key)

        if last_call_time and (now - last_call_time) < timedelta(seconds=10):
            _LOGGER.debug(f"Skipping wearListV2 request for {device_sn}, using cached response.")
            return self._cached_responses.get(cache_key, [])

        try:
            response = await self.session.request("POST", "/device/device/wear/wearListV2", json={
                "deviceSn": device_sn,
                "type": 1
            })

            self._last_api_call_times[cache_key] = now
            self._cached_responses[cache_key] = response if isinstance(response, list) else []

            return self._cached_responses[cache_key]
        except Exception as e:
            _LOGGER.error(f"Error fetching wearListV2 for device {device_sn}: {e}")
            raise PetLibroAPIError(f"Error fetching wearListV2 for device {device_sn}: {e}")
    async def pet_bathroom_history(
        self,
        device_sn: str,
        pet_id: int,
        start_time: int,
        end_time: int,
    ) -> dict:
        """Get detailed bathroom history for one pet on a Luma litter box.

        Note: Petlibro appears to return empty data for shared accounts.
        """
        response = await self.session.request(
            "POST",
            "/data/petCare/bathroom/history",
            headers={"timezone": "UTC"},
            json={
                "deviceSn": device_sn,
                "petId": pet_id,
                "startTime": start_time,
                "endTime": end_time,
                "dimensionParam": 1,
            },
        )
        return response if isinstance(response, dict) else {}

    async def device_potty_today(self, device_sn: str) -> dict:
        """Get today's per-pet potty totals for a Luma litter box.

        This device-scoped endpoint works for shared accounts.
        """
        response = await self.session.request(
            "POST",
            "/data/pet/potty/today",
            json={
                "deviceSn": device_sn,
            },
        )
        return response if isinstance(response, dict) else {}

    # Support for new switch functions
    async def set_feeding_plan(self, serial: str, enable: bool):
        """Set the feeding plan on/off."""
        await self.session.post("/device/setting/updateFeedingPlanSwitch", json={
            "deviceSn": serial,
            "enable": enable
        })

    async def set_child_lock(self, serial: str, enable: bool):
        """Enable or disable the child lock functionality."""
        try:
            response = await self.session.post(
                "/device/setting/updateChildLockSwitch",
                json={"deviceSn": serial, "enable": enable}
            )

            _LOGGER.debug(f"Child lock response status: {response.status}")
            _LOGGER.debug(f"Child lock response data: {await response.text()}")

            response.raise_for_status()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to set child lock for device {serial}: {err}")
            raise PetLibroAPIError(f"Error setting child lock: {err}")

    async def set_light_enable(self, serial: str, enable: bool):
        """Enable or disable the light functionality with error handling."""
        try:
            response = await self.session.post(
                "/device/setting/updateLightEnableSwitch",
                json={"deviceSn": serial, "enable": enable}
            )
            response.raise_for_status()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to set light enable for device {serial}: {err}")
            raise PetLibroAPIError(f"Error setting light enable: {err}")

    async def set_light_switch(self, serial: str, enable: bool):
        """Turn the light on or off."""
        await self.session.post("/device/setting/updateLightSwitch", json={
            "deviceSn": serial,
            "enable": enable
        })

    async def set_sound_enable(self, serial: str, enable: bool):
        """Enable or disable the sound functionality."""
        try:
            response = await self.session.post("/device/setting/updateSoundEnableSwitch", json={"deviceSn": serial, "enable": enable}
            )
            response.raise_for_status()
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to set sound enable for device {serial}: {err}")
            raise PetLibroAPIError(f"Error setting sound enable: {err}")

    async def set_desiccant_cycle(self, serial: str, value: float, key: str) -> JSON:
        """Set the desiccant cycle."""
        _LOGGER.debug(f"Setting desiccant cycle: serial={serial}, value={value}, key={key}")
        try:
            # Generate a dynamic request ID for the desiccant cycle.
            request_id = str(uuid.uuid4()).replace("-", "")

            response = await self.session.post("/device/device/maintenanceFrequencySetting", json={
                    "deviceSn": serial,
                    "key": key,
                    "frequency": value,
                    "requestId": request_id,
                    "timeout": 5000
                },
            )
            _LOGGER.debug(f"Desiccant cycle set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set desiccant cycle for device {serial}: {e}")
            raise

    async def set_sound_switch(self, serial: str, enable: bool):
        """Turn the sound on or off."""
        await self.session.post("/device/setting/updateSoundSwitch", json={
            "deviceSn": serial,
            "enable": enable
        })

    async def set_sound_level(self, serial: str, value: float):
        """Set the sound level."""
        _LOGGER.debug(f"Setting sound level: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/setting/updateVolumeSetting", json={
                "deviceSn": serial,
                "volume": value
            })
            _LOGGER.debug(f"Sound level set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set sound level for device {serial}: {e}")
            raise

    async def set_lid_close_time(self, serial: str, value: float):
        """Set the lid close time."""
        _LOGGER.debug(f"Setting lid close time: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/setting/updateCoverSetting", json={
                "deviceSn": serial,
                "coverOpenMode": None,
                "coverCloseSpeed": None,
                "closeDoorTimeSec": value
            })
            _LOGGER.debug(f"Lid close time set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set lid close time for device {serial}: {e}")
            raise


    async def set_lid_speed(self, serial: str, value: str):
        """Set the lid speed."""
        _LOGGER.debug(f"Setting lid speed: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/setting/updateCoverSetting", json={
                "deviceSn": serial,
                "coverOpenMode": None,
                "coverCloseSpeed": value,
                "closeDoorTimeSec": None
            })
            _LOGGER.debug(f"Lid speed set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set lid speed for device {serial}: {e}")
            raise

    async def set_vacuum_mode(self, serial: str, value: str):
        """Set the vacuum mode."""
        _LOGGER.debug(f"Setting vacuum mode: serial={serial}, value={value}")
        try:
            # Generate a dynamic request ID for the vacuum mode.
            request_id = str(uuid.uuid4()).replace("-", "")

            response = await self.session.post("/device/device/vacuum", json={
                "deviceSn": serial,
                "vacuumMode": value,
                "requestId": request_id
            })

            # Check if response is already parsed (since response is an integer here)\
            _LOGGER.debug(f"Vacuum mode successful, returned code: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set water dispensing mode for device {serial}: {e}")
            raise


    async def exec_device_command(self, serial: str, action: str, log_errors: bool = True):
        """Execute a device command via execCmdService.

        Discovered actions for the Luma Smart Litter Box:
          CLEAN / STOP_CLEAN / SUSPEND_CLEAN / RESTART_CLEAN
          EMPTY / STOP_EMPTY / SUSPEND_EMPTY / RESTART_EMPTY
          LEVELING / STOP_LEVELING / SUSPEND_LEVELING / RESTART_LEVELING
          OPEN_DOOR / CLOSE_DOOR
        The PETLIBRO app (1.9.80) has no plain STOP action for the Luma; it
        is refused with SYSTEM_ERROR (1001).
        """
        _LOGGER.debug(f"Executing device command: serial={serial}, action={action}")
        try:
            request_id = str(uuid.uuid4()).replace("-", "")
            response = await self.session.post("/device/device/execCmdService", json={
                "deviceSn": serial,
                "action": action,
                "requestId": request_id,
            })
            _LOGGER.debug(f"execCmdService({action}) returned: {response}")
            return response
        except Exception as e:
            if log_errors:
                _LOGGER.error(f"Failed to exec command {action} for device {serial}: {e}")
            raise

    async def trigger_manual_clean(self, serial: str):
        """Trigger a manual clean cycle on a litter box device."""
        return await self.exec_device_command(serial, "CLEAN")

    async def trigger_empty_waste(self, serial: str):
        """Trigger waste bin emptying on a litter box device."""
        return await self.exec_device_command(serial, "EMPTY")

    async def trigger_level_litter(self, serial: str):
        """Trigger litter leveling on a litter box device."""
        return await self.exec_device_command(serial, "LEVELING")

    async def trigger_stop_device_action(self, serial: str):
        """Stop the current device action."""
        return await self.exec_device_command(serial, "STOP")

    async def trigger_open_door(self, serial: str):
        """Open the litter box door."""
        return await self.exec_device_command(serial, "OPEN_DOOR")

    async def trigger_close_door(self, serial: str):
        """Close the litter box door."""
        return await self.exec_device_command(serial, "CLOSE_DOOR")

    async def set_clean_mode(self, serial: str, clean_mode: str, auto_delay_sec: int = 60):
        """Set the litter box clean mode (AUTO/MANUAL) and auto-delay."""
        _LOGGER.debug(f"Setting clean mode: serial={serial}, mode={clean_mode}, delay={auto_delay_sec}")
        try:
            response = await self.session.post("/device/setting/updateCleanModeSetting", json={
                "deviceSn": serial,
                "cleanMode": clean_mode,
                "autoDelaySec": auto_delay_sec,
            })
            _LOGGER.debug(f"Clean mode update returned code: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set clean mode for device {serial}: {e}")
            raise

    async def set_deodorization_setting(self, serial: str, mode: str, switch: bool):
        """Update deodorization mode and master switch."""
        _LOGGER.debug(f"Setting deodorization: serial={serial}, mode={mode}, switch={switch}")
        try:
            response = await self.session.post("/device/setting/updateDeodorizationSetting", json={
                "deviceSn": serial,
                "deodorizationMode": mode,
                "deodorizationModeSwitch": switch,
            })
            _LOGGER.debug(f"Deodorization setting returned code: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set deodorization for device {serial}: {e}")
            raise

    async def update_deodorization_setting(self, serial: str, fields: dict):
        """Update odor control settings ("Automatic Odor Control" / "Manual Odor Control" in the app).

        Fields as returned by getAttributeSetting, e.g. deodorizationMode,
        deodorizationModeSwitch, deodorizationWindSpeed,
        deodorizationStartTime / deodorizationEndTime ("HH:MM").
        """
        _LOGGER.debug(f"Updating deodorization setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updateDeodorizationSetting", json={
            "deviceSn": serial,
            **fields,
        })

    async def device_notice_settings(self, serial: str) -> Dict[str, Any]:
        """Notification settings of a device (getNoticeSetting)."""
        return await self.session.post_serial("/device/setting/getNoticeSetting", serial)

    async def update_litter_box_notice_setting(self, serial: str, fields: dict):
        """Update litter box notification switches (partial updates), e.g. lowLitterNoticeSwitch."""
        _LOGGER.debug(f"Updating litter box notice setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updateLitterBoxNoticeSetting", json={"deviceSn": serial, **fields})

    async def update_notice_setting(self, serial: str, fields: dict):
        """Update the general notification settings (enableNotice, noticeType, notice times)."""
        _LOGGER.debug(f"Updating notice setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updateNoticeSetting", json={"deviceSn": serial, **fields})

    async def update_sleep_mode_setting(self, serial: str, fields: dict):
        """Update sleep mode settings (partial updates): enableSleepMode, sleepModeType,
        sleepStartTime / sleepEndTime ("HH:MM", only stored with sleepModeType 2),
        enableAutoCleanInSleepMode, enableDeodorizationInSleepMode."""
        _LOGGER.debug(f"Updating sleep mode setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updateSleepModeSetting", json={"deviceSn": serial, **fields})

    async def update_clean_mode_setting(self, serial: str, fields: dict):
        """Update litter box cleaning settings (partial updates).

        Fields as returned by getAttributeSetting: cleanModeEnable, cleanMode
        (AUTO / PLAN), autoDelaySec, avoidRepeatClean, enableAdsorption.
        """
        _LOGGER.debug(f"Updating clean mode setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updateCleanModeSetting", json={"deviceSn": serial, **fields})

    async def update_pc_camera_setting(self, serial: str, fields: dict):
        """Update camera settings of the Luma (updatePCCameraSetting, partial updates).

        Fields as returned by getAttributeSetting: enableFillLight,
        enableAudioRecording, nightVisionMode, cameraAgingType,
        cameraStartTime / cameraEndTime ("HH:MM").
        """
        _LOGGER.debug(f"Updating camera setting: serial={serial}, fields={fields}")
        return await self.session.post("/device/setting/updatePCCameraSetting", json={"deviceSn": serial, **fields})

    async def update_ai_threshold_level(self, serial: str, reid_level: str):
        """Set the pet recognition level ("0" highest ... "2" lowest sensitivity)."""
        _LOGGER.debug(f"Updating AI threshold level: serial={serial}, reidLevel={reid_level}")
        return await self.session.post("/device/setting/updateAiThresholdLevel", json={"deviceSn": serial, "reidLevel": reid_level})

    async def set_hardware_button_lock(self, serial: str, enable: bool):
        """Lock or unlock the device's hardware buttons (child lock)."""
        _LOGGER.debug(f"Setting hardware button lock: serial={serial}, enable={enable}")
        return await self.session.post("/device/setting/disableHardwareButton", json={"deviceSn": serial, "enable": enable})

    async def set_volume(self, serial: str, volume: int):
        """Set speaker volume (0-100)."""
        _LOGGER.debug(f"Setting volume: serial={serial}, volume={volume}")
        try:
            response = await self.session.post("/device/setting/updateVolumeSetting", json={
                "deviceSn": serial,
                "volume": volume,
            })
            _LOGGER.debug(f"Volume setting returned code: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set volume for device {serial}: {e}")
            raise

    # Not supported by the dockstream device firmware yet. hoping that maybe it will be in the future, so leaving code here.
    # async def set_water_sensing_delay(self, serial: str, value: float, current_mode: int):
    #     """Set the water sensing delay."""
    #     _LOGGER.debug(f"Setting water sensing delay duration: serial={serial}, value={value}")
    #     try:
    #         # Generate a dynamic request ID for water sensing delay.
    #         request_id = str(uuid.uuid4()).replace("-", "")
    #         response = await self.session.post("/device/device/waterModeSetting", json={
    #             "deviceSn": serial,
    #             "requestId": request_id,
    #             "useWaterType": current_mode,
    #             "useWaterInterval": None,
    #             "useWaterDuration": None,
    #             "sensingWaterDuration": value
    #         })
    #         _LOGGER.debug(f"Water sensing delay set successfully: {response}")
    #         return response
    #     except Exception as e:
    #         _LOGGER.error(f"Failed to set water sensing delay for device {serial}: {e}")
    #         raise

    async def set_water_low_threshold(self, serial: str, value: float):
        """Set the water low threshold."""
        _LOGGER.debug(f"Setting water low threshold: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/setting/updateLowWaterSetting", json={
                "deviceSn": serial,
                "lowWater": value,
            })
            _LOGGER.debug(f"Water low threshold set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set water low threshold for device {serial}: {e}")
            raise

    async def set_water_interval(self, serial: str, value: float, current_mode: int, current_duration: float):
        """Set the water interval."""
        _LOGGER.debug(f"Setting water interval: serial={serial}, value={value}")
        try:
            # Generate a dynamic request ID for water interval.
            request_id = str(uuid.uuid4()).replace("-", "")
            response = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": current_mode,
                "useWaterInterval": value,
                "useWaterDuration": current_duration
            })
            _LOGGER.debug(f"Water interval set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set water interval for device {serial}: {e}")
            raise

    async def set_water_dispensing_duration(self, serial: str, value: float, current_mode: int, current_interval: float):
        """Set the water interval."""
        _LOGGER.debug(f"Setting water dispensing duration: serial={serial}, value={value}")
        try:
            # Generate a dynamic request ID for water dispensing duration.
            request_id = str(uuid.uuid4()).replace("-", "")
            response = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": current_mode,
                "useWaterInterval": current_interval,
                "useWaterDuration": value
            })
            _LOGGER.debug(f"Water dispensing duration set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set water dispensing duration for device {serial}: {e}")
            raise

    async def set_cleaning_cycle(self, serial: str, value: float, key: str) -> JSON:
        """Set the machine cleaning cycle."""
        _LOGGER.debug(f"Setting machine cleaning cycle: serial={serial}, value={value}, key={key}")
        try:
            # Generate a dynamic request ID for the cleaning cycle
            request_id = str(uuid.uuid4()).replace("-", "")

            response = await self.session.post("/device/device/maintenanceFrequencySetting", json={
                    "deviceSn": serial,
                    "key": key,
                    "frequency": value,
                    "requestId": request_id,
                    "timeout": 5000
                },
            )
            _LOGGER.debug(f"Machine cleaning cycle set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set machine cleaning cycle for device {serial}: {e}")
            raise

    async def set_filter_cycle(self, serial: str, value: float, key: str) -> JSON:
        """Set the filter cycle."""
        _LOGGER.debug(f"Setting filter cycle: serial={serial}, value={value}, key={key}")
        try:
            # Generate a dynamic request ID for the filter cycle
            request_id = str(uuid.uuid4()).replace("-", "")

            response = await self.session.post("/device/device/maintenanceFrequencySetting", json={
                    "deviceSn": serial,
                    "key": key,
                    "frequency": value,
                    "requestId": request_id,
                    "timeout": 5000
                },
            )
            _LOGGER.debug(f"Filter cycle set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set filter cycle for device {serial}: {e}")
            raise

    async def set_lid_mode(self, serial: str, value: str):
        """Set the lid mode."""
        _LOGGER.debug(f"Setting lid mode: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/setting/updateCoverSetting", json={
                "deviceSn": serial,
                "coverOpenMode": value,
                "coverCloseSpeed": None,
                "closeDoorTimeSec": None
            })
            _LOGGER.debug(f"Lid mode set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set lid mode for device {serial}: {e}")
            raise

    async def set_water_mode_off(self, serial: str):
        """Off: stop switch ON (True = off)."""
        _LOGGER.debug(f"set_water_mode_off: serial={serial}")
        try:
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "waterStopSwitch": True,
            })
            _LOGGER.debug(f"OFF set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set OFF for {serial}: {e}")
            raise

    async def set_water_mode_on(self, serial: str):
        """ON: stop switch OFF (False = on)."""
        _LOGGER.debug(f"set_water_mode_on: serial={serial}")
        try:
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "waterStopSwitch": False,
            })
            _LOGGER.debug(f"ON set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set ON for {serial}: {e}")
            raise

    async def set_water_mode_radar_near(self, serial: str, interval: int, duration: int | None = None, *, currently_off: bool | None = None):
        """Sensed (Near): set radar to NearTrigger, then useWaterType=2."""
        _LOGGER.debug(f"set_water_mode_radar_near: serial={serial}")
        try:
            if currently_off:
                await self.set_water_mode_on(serial)

            radar_resp = await self.session.post("/device/setting/updateRadarSetting", json={
                "deviceSn": serial,
                "radarSensingLevel": "NearTrigger",
            })
            _LOGGER.debug(f"Radar Near updated: {radar_resp}")

            request_id = str(uuid.uuid4()).replace("-", "")
            mode_resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 2,             # sensed
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Sensed mode (Near) set: {mode_resp}")
            return mode_resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Sensed Near for {serial}: {e}")
            raise

    async def set_water_mode_radar_far(self, serial: str, interval: int, duration: int | None = None, *, currently_off: bool | None = None):
        """Sensed (Far): set radar to FarTrigger, then useWaterType=2."""
        _LOGGER.debug(f"set_water_mode_radar_far: serial={serial}")
        try:
            if currently_off:
                await self.set_water_mode_on(serial)

            radar_resp = await self.session.post("/device/setting/updateRadarSetting", json={
                "deviceSn": serial,
                "radarSensingLevel": "FarTrigger",
            })
            _LOGGER.debug(f"Radar Near updated: {radar_resp}")

            request_id = str(uuid.uuid4()).replace("-", "")
            mode_resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 2,             # sensed
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Sensed mode (Far) set: {mode_resp}")
            return mode_resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Sensed Far for {serial}: {e}")
            raise

    async def set_new_water_mode_intermittent(self, serial: str, interval: int, duration: int  | None = None, *, currently_off: bool | None = None):
        """Intermittent (Scheduled): useWaterType=1; """
        _LOGGER.debug(f"set_water_mode_intermittent: serial={serial}")
        try:
            if currently_off:
                await self.set_water_mode_on(serial)

            request_id = str(uuid.uuid4()).replace("-", "")
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 1,             # intermittent
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Intermittent set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Intermittent for {serial}: {e}")
            raise

    async def set_new_water_mode_constant(self, serial: str, interval: int, duration: int | None = None, *, currently_off: bool | None = None):
        """Constant: useWaterType=0."""
        _LOGGER.debug(f"set_water_mode_constant: serial={serial}")
        try:
            if currently_off:
                await self.set_water_mode_on(serial)

            request_id = str(uuid.uuid4()).replace("-", "")
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 0,             # constant
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Constant set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Constant for {serial}: {e}")
            raise

    async def set_water_mode_intermittent(self, serial: str, interval: int, duration: int  | None = None):
        """Intermittent (Scheduled): useWaterType=1; """
        _LOGGER.debug(f"set_water_mode_intermittent: serial={serial}")
        try:
            request_id = str(uuid.uuid4()).replace("-", "")
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 1,             # intermittent
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Intermittent set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Intermittent for {serial}: {e}")
            raise

    async def set_water_mode_constant(self, serial: str, interval: int, duration: int | None = None):
        """Constant: useWaterType=0."""
        _LOGGER.debug(f"set_water_mode_constant: serial={serial}")
        try:
            request_id = str(uuid.uuid4()).replace("-", "")
            resp = await self.session.post("/device/device/waterModeSetting", json={
                "deviceSn": serial,
                "requestId": request_id,
                "useWaterType": 0,             # constant
                "useWaterInterval": interval,
                "useWaterDuration": duration,
            })
            _LOGGER.debug(f"Constant set successfully: {resp}")
            return resp
        except Exception as e:
            _LOGGER.error(f"Failed to set Constant for {serial}: {e}")
            raise

    async def set_display_icon(self, serial: str, value: float):
        """Set the display icon."""
        _LOGGER.debug(f"Setting display icon: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/device/displayMatrix", json={
                "deviceSn": serial,
                "screenDisplayId": value,
                "screenDisplayMatrix": None,
                "screenLetter": None
            })
            _LOGGER.debug(f"Display icon set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set display icon for device {serial}: {e}")
            raise

    async def set_display_text(self, serial: str, value: str):
        """Set the display text."""
        _LOGGER.debug(f"Setting display text: serial={serial}, value={value}")
        try:
            response = await self.session.post("/device/device/displayMatrix", json={
                "deviceSn": serial,
                "screenDisplayId": None,
                "screenDisplayMatrix": None,
                "screenLetter": value
            })
            _LOGGER.debug(f"Display text set successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to set display text for device {serial}: {e}")
            raise

    async def set_manual_feed(self, serial: str, feed_value=1) -> JSON: # Provide a default argument for the feed value just in case this works differently with other feeders
        """Trigger manual feeding for a specific device."""
        _LOGGER.debug(f"Triggering manual feeding for device with serial: {serial}")
        try:
            # Generate a dynamic request ID for the manual feeding
            request_id = str(uuid.uuid4()).replace("-", "")

            # Send the POST request to trigger manual feeding
            response = await self.session.post("/device/device/manualFeeding", json={
                "deviceSn": serial,
                "grainNum": int(feed_value),  # Number of grains dispensed, make sure it's an integer and not a float
                "requestId": request_id  # Use dynamic request ID
            })

            # Check if response is already parsed (since response is an integer here)
            if isinstance(response, int):
                _LOGGER.debug(f"Manual feeding successful, returned code: {response}")
                return response
            
            # If response is a dictionary (JSON), handle it
            response_data = await response.json()
            _LOGGER.debug(f"Manual feeding response data: {response_data}")
            
            # Check if the response indicates success
            if response.status != 200 or response_data.get("code") != 0:
                raise PetLibroAPIError(f"Failed to trigger manual feeding: {response_data.get('msg')}")

            return response_data

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger manual feeding for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering manual feeding: {err}")

    async def set_manual_feed_now(self, serial: str, plate: int):
        """Trigger manual feed now for a specific device. This opens the food bowl door."""
        _LOGGER.debug(f"Triggering manual feed now for device with serial: {serial}")
        
        try:
            # Send the POST request to trigger manual feeding
            await self.session.post("/device/wetFeedingPlan/manualFeedNow", json={
                "deviceSn": serial,
                "plate": plate 
            })

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger manual feed now for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering manual feed now: {err}")
        
    async def set_stop_feed_now(self, serial: str, manual_feed_id: int):
        """Trigger stop feed now for a specific device. This closes the food bowl door."""
        _LOGGER.debug(f"Triggering stop feed now for device with serial: {serial}")
        
        try:
            # Send the POST request to trigger stop feeding
            await self.session.post("/device/wetFeedingPlan/stopFeedNow", json={
                "deviceSn": serial,
                "feedId": manual_feed_id
            })

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger stop feed now for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering stop feed now: {err}")
        
    async def set_rotate_food_bowl(self, serial: str) -> int:
        """Trigger rotate food bowl for a specific device. This rotates the bowls counter-clockwise by one bowl."""
        _LOGGER.debug(f"Triggering rotate food bowl for device with serial: {serial}")
        
        try:
            # Send the POST request to trigger plate position change
            response = await self.session.post("/device/wetFeedingPlan/platePositionChange", json={
                "deviceSn": serial,
                # The plate ID doesn't matter here - the device will always rotate one bowl counter-clockwise regardless of what the plate ID is.
                "plate": 1
            })

            _LOGGER.debug(f"Rotate food bowl successful, new plate position: {response}")
            return response

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger rotate food bowl for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering rotate food bowl: {err}")
        
    async def set_feed_audio(self, serial: str):
        """Trigger feed audio for a specific device."""
        _LOGGER.debug(f"Triggering feed audio for device with serial: {serial}")
        
        try:
            # Send the POST request to trigger feed audio
            await self.session.post("/device/wetFeedingPlan/feedAudio", json={
                "deviceSn": serial
            })

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger feed audio for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering feed audio: {err}")

    async def set_desiccant_reset(self, serial: str) -> JSON:
        """Trigger desiccant reset for a specific device."""
        _LOGGER.debug(f"Triggering desiccant reset for device with serial: {serial}")

        try:
            # Generate a dynamic request ID for the desiccant reset
            request_id = str(uuid.uuid4()).replace("-", "")

            # Send the POST request to trigger desiccant reset
            response = await self.session.post("/device/device/desiccantReset", json={
                "deviceSn": serial,
                "requestId": request_id,  # Use dynamic request ID
                "timeout": 5000
            })

            # Granary smart feeder quirk: response can be None on success
            if response is None or response == {}:
                _LOGGER.debug("Desiccant reset set successfully, got no extra data")
                return

            # Check if response is already parsed (since response is an integer here)
            if isinstance(response, int):
                _LOGGER.debug(f"Desiccant reset set successfully, returned code: {response}")
                return response
            
            # Check if response code indicates success
            if response.code == 200 or response.code == 0:
                _LOGGER.debug(f"Desiccant reset set successfully, returned code: {response.status}")
                return response

            # If not response 200 assume failure
            else:
                raise PetLibroAPIError(f"Failed to trigger desiccant reset: {response.msg}")

            return response

        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger desiccant reset for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering desiccant reset: {err}")

    async def trigger_firmware_upgrade(self, serial: str, job_item_id: str):
        """Trigger the firmware upgrade for the device."""
        _LOGGER.debug(f"Triggering firmware upgrade: serial={serial}, jobItemId={job_item_id}")
        try:
            response = await self.session.post("/device/ota/doUpgrade", json={
                "deviceSn": serial,
                "jobItemId": job_item_id
            })
            _LOGGER.debug(f"Firmware upgrade triggered successfully: {response}")
            return response
        except Exception as e:
            _LOGGER.error(f"Failed to trigger firmware upgrade for device {serial}: {e}")
            raise

    async def set_cleaning_reset(self, serial: str) -> JSON:
        """Trigger machine cleaning reset for a specific device."""
        _LOGGER.debug(f"Triggering machine cleaning reset for device with serial: {serial}")
        
        try:
            # Generate a dynamic request ID for the machine cleaning reset
            request_id = str(uuid.uuid4()).replace("-", "")

            # Send the POST request to trigger machine cleaning reset
            response = await self.session.post("/device/device/machineCleaningReset", json={
                "deviceSn": serial,
                "requestId": request_id,  # Use dynamic request ID
                "timeout": 5000
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Failed to trigger machine cleaning reset: {err}")
            raise
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger machine cleaning reset for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering machine cleaning reset: {err}")

        # session.post already returns the parsed "data" payload and raises on a non-zero code
        _LOGGER.debug(f"Machine cleaning reset set successfully, response data: {response}")
        return response

    async def set_filter_reset(self, serial: str) -> JSON:
        """Trigger machine cleaning reset for a specific device."""
        _LOGGER.debug(f"Triggering filter reset for device with serial: {serial}")
        
        try:
            # Generate a dynamic request ID for the machine cleaning reset
            request_id = str(uuid.uuid4()).replace("-", "")

            # Send the POST request to trigger machine cleaning reset
            response = await self.session.post("/device/device/filterReset", json={
                "deviceSn": serial,
                "requestId": request_id,  # Use dynamic request ID
                "timeout": 5000
            })
        except PetLibroAPIError as err:
            _LOGGER.error(f"Failed to trigger machine filter reset: {err}")
            raise
        except aiohttp.ClientError as err:
            _LOGGER.error(f"Failed to trigger machine cleaning reset for device {serial}: {err}")
            raise PetLibroAPIError(f"Error triggering machine cleaning reset: {err}")

        # session.post already returns the parsed "data" payload and raises on a non-zero code
        _LOGGER.debug(f"Filter reset set successfully, response data: {response}")
        return response

    async def set_manual_lid_open(self, serial: str):
        """Trigger manual lid opening for a specific device."""
        await self.session.post("/device/device/doorStateChange", json={
            "deviceSn": serial,
            "barnDoorState": True,
            "timeout": 8000
        })
    
    async def set_display_on(self, serial: str):
        """Trigger turn display on"""
        await self.session.post("/device/setting/updateDisplayMatrixSetting", json={
            "deviceSn": serial,
            "screenDisplayAgingType": 1,
            "screenDisplayStartTime": None,
            "screenDisplayEndTime": None,
            "screenDisplaySwitch": True
        })
    
    async def set_display_off(self, serial: str):
        """Trigger turn display off"""
        await self.session.post("/device/setting/updateDisplayMatrixSetting", json={
            "deviceSn": serial,
            "screenDisplayAgingType": 1,
            "screenDisplayStartTime": None,
            "screenDisplayEndTime": None,
            "screenDisplaySwitch": False
        })

    async def set_light_on(self, serial: str):
        """Trigger turn indicator on"""
        await self.session.post("/device/setting/updateLightingSetting", json={
            "deviceSn": serial,
            "lightAgingType": 1,
            "lightingStartTime": None,
            "lightingEndTime": None,
            "lightSwitch": True
        })
    
    async def set_light_off(self, serial: str):
        """Trigger turn indicator off"""
        await self.session.post("/device/setting/updateLightingSetting", json={
            "deviceSn": serial,
            "lightAgingType": 1,
            "lightingStartTime": None,
            "lightingEndTime": None,
            "lightSwitch": False
        })

    async def set_sound_on(self, serial: str):
        """Trigger turn sound on"""
        await self.session.post("/device/setting/updateSoundSetting", json={
            "deviceSn": serial,
            "soundSwitch": True,
            "soundAgingType": 1,
            "soundStartTime": None,
            "soundEndTime": None
        })
    
    async def set_sound_off(self, serial: str):
        """Trigger turn sound off"""
        await self.session.post("/device/setting/updateSoundSetting", json={
            "deviceSn": serial,
            "soundSwitch": False,
            "soundAgingType": 1,
            "soundStartTime": None,
            "soundEndTime": None
        })

    async def set_sleep_on(self, serial: str):
        """Trigger turn sleep mode on"""
        await self.session.post("/device/setting/updateSleepModeSetting", json={
            "deviceSn": serial,
            "enableSleepMode": True,
            "sleepEndTime": None,
            "sleepStartTime": None
        })
    
    async def set_sleep_off(self, serial: str):
        """Trigger turn sleep mode off"""
        await self.session.post("/device/setting/updateSleepModeSetting", json={
            "deviceSn": serial,
            "enableSleepMode": False,
            "sleepEndTime": None,
            "sleepStartTime": None
        })

    async def set_reposition_schedule(self, serial: str, plan: dict, template_name: str):
        """Reposition the schedule"""
        _LOGGER.debug(f"Triggering reposition schedule for device with serial: {serial}")
        await self.session.post("/device/wetFeedingPlan/reposition", json={
            "deviceSn": serial,
            "plan": plan,
            "templateName": template_name,
        })

    async def member_info(self) -> dict[str, Any]:
        """Request Petlibro Account data."""
        _LOGGER.debug("Requesting member information")

        try:
            data = await self.session.post("/member/member/info", json={})
        except Exception as exc:
            _LOGGER.exception("Failed to fetch member information")
            raise PetLibroAPIError("Failed to fetch member information") from exc

        if not isinstance(data, dict):
            raise PetLibroAPIError(f"Invalid member info response format: {data}")

        if not data.get("email"):
            _LOGGER.warning("Member info response missing email: %s", data)

        _LOGGER.debug("Member info retrieved successfully")
        return data

    async def member_update_info(
        self, update_info: dict[str, Any], update_setting: dict[str, Any]
    ) -> bool:
        """Update Petlibro account settings."""
        if not (update_info or update_setting):
            _LOGGER.debug("No member settings provided for update; skipping request.")
            return True  # Nothing to update, considered successful.

        _LOGGER.debug(
            "Attempting to update member settings. Info: %s, Settings: %s",
            update_info,
            update_setting,
        )

        async def _post_update(endpoint: str, payload: dict[str, Any]) -> bool:
            """Helper to send settings and handle logging."""
            try:
                result = await self.session.post(endpoint, json=payload or {})
            except Exception:
                _LOGGER.exception("Failed to update via %s", endpoint)
                return False
            _LOGGER.debug("%s response (should be None): %s", endpoint, result)
            return True

        success = True
        if update_info:
            success &= await _post_update("/member/member/updateInfo", update_info)
        if update_setting:
            success &= await _post_update("/member/member/updateSetting", update_setting)

        if success:
            _LOGGER.debug("Updating member settings successful.")
        else:
            _LOGGER.error("One or more member setting updates failed.")

        return success

    async def feeding_plan_toggle(self, serial: str, plan: dict) -> None:
        """Enable or disable an existing feeding plan via the /enable endpoint."""
        await self.session.post("/device/feedingPlan/enable", json={
            "deviceSn": serial,
            "planId": plan["id"],
            "enable": plan["enable"],
        })

    async def feeding_plan_delete(self, serial: str, plan_id: int) -> None:
        """Permanently remove a feeding plan."""
        await self.session.post("/device/feedingPlan/remove", json={
            "deviceSn": serial,
            "planId": plan_id,
        })

    async def feeding_plan_add(self, serial: str, plan: dict) -> None:
        """Create a new feeding plan."""
        await self.session.post("/device/feedingPlan/add", json={
            "id": 0,
            "deviceSn": serial,
            "executionTime": plan.get("executionTime"),
            "repeatDay": plan.get("repeatDay", "[]"),
            "label": plan.get("label", ""),
            "enable": True,
            "enableAudio": plan.get("enableAudio", False),
            "audioTimes": 2,
            "grainNum": plan.get("grainNum"),
            "petIds": [],
        })

    async def feeding_plan_today_skip(self, serial: str, plan_id: int, skip: bool) -> None:
        """Skip or un-skip a single feeding plan event for today only."""
        await self.session.post("/device/feedingPlan/enableTodaySingle", json={
            "deviceSn": serial,
            "planId": plan_id,
            "enable": not skip,
        })
        
    async def feeding_plan_update(self, serial: str, plan: dict) -> None:
        """Enable, disable, or edit an existing feeding plan."""
        await self.session.post("/device/feedingPlan/update", json={
            "id": plan["id"],
            "deviceSn": serial,
            "executionTime": plan.get("executionTime"),
            "repeatDay": plan.get("repeatDay", "[]"),
            "label": plan.get("label", ""),
            "enable": plan.get("enable", True),
            "enableAudio": plan.get("enableAudio", False),
            "audioTimes": plan.get("audioTimes", 2),
            "grainNum": plan.get("grainNum"),
            "petIds": [],
        })

    async def feeding_plan_today_all(self, serial: str, enable: bool) -> None:
        """Enable or disable ALL feeding plan events for today."""
        await self.session.post("/device/feedingPlan/enableTodayAll", json={
            "deviceSn": serial,
            "enable": enable,
        })

## Added this to fix dupe logs
class PetLibroDataCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, api):
        self.api = api
        super().__init__(hass, _LOGGER, name="PetLibroData", update_interval=timedelta(minutes=1))

    async def _async_update_data(self):
        # Fetch data from the API once per update cycle
        return await self.api.fetch_device_data()
