"""Local motion detection for the Granary Smart Camera Feeder (PLAF203).

The feeder's own (cloud) motion detection produces no usable events, but the
integration already streams the camera locally. While local motion detection
is switched on, LocalMotionDetector fetches one still from the integration's
camera entity every ``interval`` seconds and compares it with the previous
one (motion.tier1). On a candidate it fetches a short burst of stills and
confirms with motion.decide(). All image maths runs in the executor.
Accepted events are saved as up to 3 JPEG snapshots (see snapshots.py).

Settings are kept per device in a Store (not in the config entry options, so
changing them does not reload the integration).
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import os
import time
from typing import Any

from aiohttp import web

from homeassistant.components.camera import async_get_image
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from PIL import Image

from . import motion, snapshots
from .const import DOMAIN
from .devices.event import EVENT_UPDATE
from .devices.feeders.granary_smart_camera_feeder import GranarySmartCameraFeeder
from .entity import PetLibroEntity

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
FETCH_TIMEOUT = 20  # s; go2rtc's frame.jpeg waits for a keyframe (1-13 s seen)
SMEAR_RETRIES = 2  # refetches of a corrupt frame
SMEAR_RETRY_DELAY = 0.5  # s
BURST = 3  # extra frames fetched on a candidate
BURST_GAP = 1.5  # s between burst frames (real offsets are recorded)
REJECT_COOLDOWN = 20  # s without a new candidate after a rejected one
QUIET_POLLS_OFF = 3  # polls without a tier-1 change that end a motion
IDLE_RECHECK = 60  # s between checks while detection cannot run
SNAPSHOT_CLEANUP_INTERVAL = timedelta(hours=1)
SNAPSHOT_URL = "/api/petlibro/snapshots/{serial}/{filename}"
_VIEW_REGISTERED = f"{DOMAIN}_snapshot_view"

# setting -> (default, min, max); sensitivity is one of motion.SENSITIVITIES
RECENT_EVENTS = 6  # events exposed as "Recent Motion Event N" image entities

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "interval": 10,
    "cooldown": 120,
    "sensitivity": "medium",
    "snapshot_retention": 14,  # days, 0 = keep forever
}
LIMITS: dict[str, tuple[int, int]] = {
    "interval": (5, 300),
    "cooldown": (0, 3600),
    "snapshot_retention": (0, 365),
}


def _valid(key: str, value: Any) -> Any:
    """Return value if it is valid for the setting, else the default."""
    if key == "enabled":
        return value if isinstance(value, bool) else DEFAULTS[key]
    if key == "sensitivity":
        return value if value in motion.SENSITIVITIES else DEFAULTS[key]
    low, high = LIMITS[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULTS[key]
    return int(min(high, max(low, value)))


class LocalMotionStore:
    """Local motion settings of every camera feeder of a config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, dict[str, Any]]] = Store(
            hass, STORAGE_VERSION, storage_key(entry_id)
        )
        self._data: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load()
        self._data = data if isinstance(data, dict) else {}

    def settings(self, serial: str) -> dict[str, Any]:
        """Validated settings for a device (defaults for anything missing)."""
        stored = self._data.get(serial)
        stored = stored if isinstance(stored, dict) else {}
        return {key: _valid(key, stored.get(key, default)) for key, default in DEFAULTS.items()}

    async def async_update(self, serial: str, settings: dict[str, Any]) -> None:
        self._data[serial] = dict(settings)
        await self._store.async_save(self._data)


def storage_key(entry_id: str) -> str:
    return f"{DOMAIN}.local_motion.{entry_id}"


async def async_setup_local_motion(
    hass: HomeAssistant, entry: ConfigEntry, devices: list
) -> None:
    """Create a detector for every PLAF203 and start its loop.

    Granary 2 Vision subclasses GranarySmartCameraFeeder; it is not in scope.
    """
    feeders = [d for d in devices if type(d) is GranarySmartCameraFeeder]
    if not feeders:
        return
    store = LocalMotionStore(hass, entry.entry_id)
    await store.async_load()
    detectors = []
    for device in feeders:
        detector = LocalMotionDetector(hass, entry, device, store)
        device.local_motion = detector
        detectors.append(detector)
        entry.async_on_unload(detector.async_stop)
        entry.async_create_background_task(
            hass, detector.async_run(), f"petlibro local motion {device.serial}"
        )

    async def _async_hourly_cleanup(_now: datetime) -> None:
        for detector in detectors:
            await detector.async_cleanup_snapshots()

    entry.async_on_unload(
        async_track_time_interval(hass, _async_hourly_cleanup, SNAPSHOT_CLEANUP_INTERVAL)
    )
    if not hass.data.get(_VIEW_REGISTERED):  # once per run; config entries may be reloaded
        hass.http.register_view(PetLibroSnapshotView())
        hass.data[_VIEW_REGISTERED] = True


async def async_remove_local_motion(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the stored settings of a removed config entry."""
    await Store(hass, STORAGE_VERSION, storage_key(entry_id)).async_remove()


class LocalMotionDetector:
    """Polls the camera of one feeder and reports local motion."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        device: GranarySmartCameraFeeder,
        store: LocalMotionStore,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.device = device
        self.serial = device.serial
        self._store = store
        self._settings = store.settings(device.serial)
        self.signal = f"{DOMAIN}_local_motion_{device.serial}"
        self.motion = False
        self.last_motion: datetime | None = None
        self._quiet_polls = 0
        self._available: bool | None = None
        self._wake = asyncio.Event()
        self.snapshot_dir = snapshot_dir(hass, device.serial)
        self.snapshot_count = 0
        self.latest_snapshot: str | None = None
        self.event_snapshots: list[str] = []
        self.recent_events: list[list[str]] = []  # newest first, at most RECENT_EVENTS
        self._snapshot_lock = asyncio.Lock()
        self._unsub_device: Callable[[], None] | None = device.on(
            EVENT_UPDATE, self._handle_device_update
        )
        self._handle_device_update()

    # ------------------------------------------------------------ settings
    @property
    def enabled(self) -> bool:
        return self._settings["enabled"]

    @property
    def interval(self) -> int:
        return self._settings["interval"]

    @property
    def cooldown(self) -> int:
        return self._settings["cooldown"]

    @property
    def sensitivity(self) -> str:
        return self._settings["sensitivity"]

    @property
    def snapshot_retention(self) -> int:
        return self._settings["snapshot_retention"]

    async def async_set_enabled(self, value: bool) -> None:
        if value and self.device.camera_switched_off:
            raise HomeAssistantError(
                f"The camera of {self.label} is switched off. "
                "Turn the camera on before enabling local motion detection."
            )
        await self._async_update(enabled=bool(value))

    async def async_set_interval(self, value: float) -> None:
        await self._async_update(interval=_valid("interval", value))

    async def async_set_cooldown(self, value: float) -> None:
        await self._async_update(cooldown=_valid("cooldown", value))

    async def async_set_sensitivity(self, value: str) -> None:
        if value not in motion.SENSITIVITIES:
            raise HomeAssistantError(f"Invalid sensitivity: {value}")
        await self._async_update(sensitivity=value)

    async def async_set_snapshot_retention(self, value: float) -> None:
        await self._async_update(snapshot_retention=_valid("snapshot_retention", value))
        await self.async_cleanup_snapshots()

    async def _async_update(self, **changes: Any) -> None:
        if "enabled" in changes and changes["enabled"] != self.enabled:
            _LOGGER.info(
                "Local motion detection for %s turned %s",
                self.label, "on" if changes["enabled"] else "off",
            )
        self._settings.update(changes)
        self._wake.set()
        self._notify()
        await self._store.async_update(self.serial, self._settings)

    @callback
    def _handle_device_update(self) -> None:
        """Switch detection off when the camera is switched off in the app."""
        if self.enabled and self.device.camera_switched_off:
            _LOGGER.info(
                "Camera of %s is switched off: turning local motion detection off",
                self.label,
            )
            self._settings["enabled"] = False  # at once: refresh() emits several updates
            self._wake.set()
            self._notify()
            self.entry.async_create_task(
                self.hass, self._store.async_update(self.serial, self._settings),
                "petlibro local motion off",
            )

    # ------------------------------------------------------------ state
    @property
    def camera_entity_id(self) -> str | None:
        """The integration's camera entity, if it is set up right now."""
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "camera", DOMAIN, f"{self.serial}-camera"
        )
        if entity_id is None:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.attributes.get(ATTR_RESTORED):
            return None  # registered earlier, but not set up (camera streaming disabled)
        return entity_id

    @property
    def label(self) -> str:
        """Name for log and error messages (shared devices can have an empty name)."""
        return self.device.name or self.device.serial

    @property
    def available(self) -> bool:
        return self.camera_entity_id is not None

    @property
    def running(self) -> bool:
        """Whether stills may be fetched now."""
        return (
            self.enabled
            and self.device.enable_camera
            and not self.device.camera_switched_off
            and self.available
        )

    @callback
    def _notify(self) -> None:
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def _set_motion(self, value: bool) -> None:
        if value:
            self.last_motion = dt_util.utcnow()
            self._quiet_polls = 0
        if value != self.motion:
            _LOGGER.info("Local motion %s for %s", "detected" if value else "cleared", self.label)
        self.motion = value
        self._notify()

    @callback
    def async_stop(self) -> None:
        if self._unsub_device:
            self._unsub_device()
            self._unsub_device = None

    # ------------------------------------------------------------ loop
    async def _async_sleep(self, seconds: float) -> None:
        """Sleep, waking early when a setting changes."""
        try:
            async with asyncio.timeout(max(0.5, seconds)):
                await self._wake.wait()
        except TimeoutError:
            pass

    async def async_run(self) -> None:
        """Background task: runs until the config entry is unloaded."""
        prev: Frame | None = None  # last good poll
        next_candidate = 0.0  # monotonic time before which no candidate is evaluated
        await self.async_cleanup_snapshots()  # also restores the snapshot state from disk
        while True:
            self._wake.clear()
            started = time.monotonic()
            available = self.available
            if available != self._available:
                self._available = available
                self._notify()
            if not self.running:
                prev = None
                if self.motion:
                    self._set_motion(False)
                await self._async_sleep(self.interval if self.enabled else IDLE_RECHECK)
                continue
            try:
                cur = await self._async_fetch()
                if cur is None:
                    self._quiet_poll()
                elif prev is not None:
                    cur, next_candidate = await self._async_compare(prev, cur, next_candidate)
                prev = cur
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - one bad poll must not end the loop
                _LOGGER.debug("Local motion poll for %s failed", self.label, exc_info=True)
                prev = None
            await self._async_sleep(self.interval - (time.monotonic() - started))

    @callback
    def _quiet_poll(self) -> None:
        self._quiet_polls += 1
        if self.motion and self._quiet_polls >= QUIET_POLLS_OFF:
            self._set_motion(False)

    async def _async_compare(
        self, prev: Frame, cur: Frame, next_candidate: float
    ) -> tuple[Frame | None, float]:
        """Tier 1 against the previous poll, tier 2 on a candidate.

        Returns the new reference frame and the updated next_candidate.
        """
        params = motion.params_for(self.sensitivity)
        candidate, lighting, blob, roi_cells, whole_cells = await self.hass.async_add_executor_job(
            motion.tier1, prev.norm, cur.norm, params
        )
        if not candidate:
            if lighting:
                _LOGGER.debug("%s: lighting change (%s cells), no candidate", self.label, whole_cells)
            self._quiet_poll()
            return cur, next_candidate
        self._quiet_polls = 0
        if time.monotonic() < next_candidate:
            _LOGGER.debug("%s: change (blob %s) during cooldown", self.label, blob)
            return cur, next_candidate
        _LOGGER.debug("%s: candidate, blob %s, %s ROI cells", self.label, blob, roi_cells)
        stamp = dt_util.now().strftime(snapshots.STAMP_FORMAT)
        accepted, details, frames = await self._async_confirm(prev, cur, params)
        next_candidate = time.monotonic() + (self.cooldown if accepted else REJECT_COOLDOWN)
        if accepted:
            await self._async_save_snapshots(stamp, frames, details)
            self._set_motion(True)
        return await self._async_fetch(), next_candidate  # fresh reference after the burst

    async def _async_confirm(
        self, before: Frame, trigger: Frame, params: motion.MotionParams
    ) -> tuple[bool, dict[str, Any], list[Frame]]:
        """Fetch the burst and run decide(). Returns (accepted, details, frames incl. the trigger)."""
        start = time.monotonic()
        offsets = [0.0]
        frames = [trigger]
        for i in range(BURST):
            await asyncio.sleep(max(0.0, start + (i + 1) * BURST_GAP - time.monotonic()))
            frame = await self._async_fetch()
            if frame is not None:
                offsets.append(time.monotonic() - start)
                frames.append(frame)
        accepted, details = await self.hass.async_add_executor_job(
            motion.decide, before.thumb, [(o, f.thumb) for o, f in zip(offsets, frames)], params
        )
        _LOGGER.debug(
            "%s: candidate %s, offsets %s, %s", self.label,
            "accepted" if accepted else "rejected", [round(o, 1) for o in offsets], details,
        )
        return accepted, details, frames

    async def _async_fetch(self) -> Frame | None:
        """A good still, or None. Corrupt (smeared) frames are refetched up to SMEAR_RETRIES times."""
        for attempt in range(SMEAR_RETRIES + 1):
            entity_id = self.camera_entity_id
            if entity_id is None:
                return None
            try:
                image = await async_get_image(self.hass, entity_id, timeout=FETCH_TIMEOUT)
            except HomeAssistantError as err:
                _LOGGER.debug("%s: no still from %s: %s", self.label, entity_id, err)
                return None
            try:
                frame, smear = await self.hass.async_add_executor_job(_analyse, image.content)
            except (OSError, ValueError) as err:  # not a decodable image
                _LOGGER.debug("%s: cannot decode still: %s", self.label, err)
                return None
            if smear < motion.MotionParams.smear_min_blocks:
                return frame
            _LOGGER.debug(
                "%s: corrupt frame (%s smear blocks), retry %s", self.label, smear, attempt + 1
            )
            await asyncio.sleep(SMEAR_RETRY_DELAY)
        return None

    # ------------------------------------------------------------ snapshots
    @property
    def latest_snapshot_time(self) -> datetime | None:
        if self.latest_snapshot is None:
            return None
        return snapshots.snapshot_time(self.latest_snapshot, dt_util.get_default_time_zone())

    async def _async_save_snapshots(self, stamp: str, frames: list[Frame], details: dict[str, Any]) -> None:
        """Save the trigger and the 2 burst frames that differ most from the frame before."""
        jpegs = [frames[i].jpeg for i in snapshots.pick_frames(details["change"]) if i < len(frames)]
        async with self._snapshot_lock:
            try:
                names = await self.hass.async_add_executor_job(
                    snapshots.save_event, self.snapshot_dir, stamp, jpegs
                )
            except OSError as err:
                _LOGGER.warning("Cannot save motion snapshots of %s: %s", self.label, err)
                return
            await self._async_scan_snapshots()
        _LOGGER.debug("%s: saved snapshots %s", self.label, names)

    async def async_cleanup_snapshots(self) -> None:
        """Apply the retention and size cap, then refresh the snapshot state."""
        async with self._snapshot_lock:
            try:
                deleted = await self.hass.async_add_executor_job(
                    snapshots.cleanup, self.snapshot_dir, self.snapshot_retention, dt_util.now()
                )
            except OSError as err:
                _LOGGER.warning("Cannot clean up motion snapshots of %s: %s", self.label, err)
            else:
                if deleted:
                    _LOGGER.debug("%s: deleted %s old snapshots", self.label, deleted)
            await self._async_scan_snapshots()

    async def _async_scan_snapshots(self) -> None:
        """Refresh count, latest snapshot and latest event from disk."""
        try:
            names = [name for name, _ in await self.hass.async_add_executor_job(
                snapshots.list_snapshots, self.snapshot_dir
            )]
        except OSError as err:
            _LOGGER.debug("%s: cannot list snapshots: %s", self.label, err)
            return
        latest = names[-1] if names else None
        events: dict[str, list[str]] = {}
        for name in names:
            events.setdefault(name[:15], []).append(name)
        recent = [events[stamp] for stamp in sorted(events, reverse=True)[:RECENT_EVENTS]]
        event = recent[0] if recent else []
        if (len(names), latest, recent) != (self.snapshot_count, self.latest_snapshot, self.recent_events):
            self.snapshot_count, self.latest_snapshot, self.event_snapshots = len(names), latest, event
            self.recent_events = recent
            self._notify()


def snapshot_dir(hass: HomeAssistant, serial: str) -> str:
    """Directory holding the motion snapshots of a feeder."""
    return hass.config.path("media", DOMAIN, serial)


def snapshot_url(serial: str, filename: str) -> str:
    return SNAPSHOT_URL.format(serial=serial, filename=filename)


def is_snapshot_file(path: str) -> bool:
    """Blocking: path is a regular file, not a symlink."""
    return os.path.isfile(path) and not os.path.islink(path)


class PetLibroSnapshotView(HomeAssistantView):
    """Serves local motion snapshots to authenticated users."""

    url = SNAPSHOT_URL
    name = "api:petlibro:snapshots"
    requires_auth = True

    async def get(self, request: web.Request, serial: str, filename: str) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        if not snapshots.SNAPSHOT_RE.fullmatch(filename) or serial not in known_feeders(hass):
            raise web.HTTPNotFound
        path = os.path.join(snapshot_dir(hass, serial), filename)
        if not await hass.async_add_executor_job(is_snapshot_file, path):
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Content-Type": "image/jpeg"})


def known_feeders(hass: HomeAssistant) -> dict[str, GranarySmartCameraFeeder]:
    """Camera feeders with local motion detection, by serial, of all config entries."""
    return {
        serial: device
        for hub in hass.data.get(DOMAIN, {}).values()
        for serial, device in getattr(hub, "devices", {}).items()
        if getattr(device, "local_motion", None) is not None
    }


@dataclass(frozen=True, slots=True)
class Frame:
    """A good still: JPEG bytes, thumbnail (tier 2) and normalised thumbnail (tier 1)."""

    jpeg: bytes
    thumb: Image.Image
    norm: Image.Image


def _analyse(jpeg: bytes) -> tuple[Frame, int]:
    """Executor job: decode a still; returns the frame and its smear block count."""
    thumb = motion.thumb(jpeg)
    return Frame(jpeg, thumb, motion.normalise(thumb)), motion.smear_blocks(thumb)


class PetLibroLocalMotionEntity(PetLibroEntity[GranarySmartCameraFeeder]):
    """Base of the local motion entities of a camera feeder."""

    def __init__(self, device: GranarySmartCameraFeeder, hub, description) -> None:
        super().__init__(device, hub, description)
        self.detector: LocalMotionDetector = device.local_motion

    @property
    def available(self) -> bool:
        """Unavailable while the integration's camera entity is not set up."""
        return self.detector.available

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self.detector.signal, self._handle_detector_update)
        )

    @callback
    def _handle_detector_update(self) -> None:
        """The detector's state or settings changed."""
        self.async_write_ha_state()
