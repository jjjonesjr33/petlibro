"""Local motion snapshots in the media browser.

PETLIBRO -> camera feeder -> day (newest first) -> snapshots (newest first).
The files are served by the authenticated PetLibroSnapshotView
(local_motion.py); the media browser signs the resolved URL and fetches
thumbnails with the user's credentials.
"""
from __future__ import annotations

import os
import re

from homeassistant.components.media_player import BrowseError, MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .local_motion import is_snapshot_file, known_feeders, snapshot_dir, snapshot_url
from .snapshots import SNAPSHOT_RE, list_snapshots

DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
MIME_TYPE = "image/jpeg"


async def async_get_media_source(hass: HomeAssistant) -> PetLibroMediaSource:
    """Set up the PETLIBRO media source."""
    return PetLibroMediaSource(hass)


class PetLibroMediaSource(MediaSource):
    """Local motion snapshots of PETLIBRO camera feeders."""

    name = "PETLIBRO"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    def _parse(self, identifier: str | None) -> tuple[str | None, str | None, str | None]:
        """(serial, day, filename) of an identifier; raises ValueError if invalid."""
        if not identifier:
            return None, None, None
        serial, _, rest = identifier.partition("/")
        if serial not in known_feeders(self.hass):
            raise ValueError("unknown device")
        if not rest:
            return serial, None, None
        if DAY_RE.fullmatch(rest):
            return serial, rest, None
        if SNAPSHOT_RE.fullmatch(rest):
            return serial, None, rest
        raise ValueError("invalid identifier")

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        try:
            serial, _day, filename = self._parse(item.identifier)
        except ValueError as err:
            raise Unresolvable(f"Unknown PETLIBRO media item: {item.identifier}") from err
        if filename is None:
            raise Unresolvable(f"Not a PETLIBRO snapshot: {item.identifier}")
        path = os.path.join(snapshot_dir(self.hass, serial), filename)
        if not await self.hass.async_add_executor_job(is_snapshot_file, path):
            raise Unresolvable(f"PETLIBRO snapshot not found: {item.identifier}")
        return PlayMedia(snapshot_url(serial, filename), MIME_TYPE)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        try:
            serial, day, filename = self._parse(item.identifier)
        except ValueError as err:
            raise BrowseError(f"Unknown PETLIBRO media item: {item.identifier}") from err
        if filename is not None:
            raise BrowseError("A snapshot cannot be browsed")
        if serial is None:
            feeders = known_feeders(self.hass)
            if len(feeders) != 1:
                return self._root()
            serial = next(iter(feeders))  # a single feeder: skip the device level
        names = [
            name for name, _ in await self.hass.async_add_executor_job(
                list_snapshots, snapshot_dir(self.hass, serial)
            )
        ]
        if day is None:
            return self._device(serial, names)
        return self._day(serial, day, names)

    def _folder(
        self, identifier: str | None, title: str, children: list, children_class: MediaClass
    ) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=identifier,
            media_class=MediaClass.DIRECTORY,
            media_content_type="",
            title=title,
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=children_class,
        )

    def _root(self) -> BrowseMediaSource:
        children = [
            self._folder(serial, device.name or serial, [], MediaClass.DIRECTORY)
            for serial, device in sorted(known_feeders(self.hass).items())
        ]
        return self._folder(None, self.name, children, MediaClass.DIRECTORY)

    def _device(self, serial: str, names: list[str]) -> BrowseMediaSource:
        days = sorted({f"{n[0:4]}-{n[4:6]}-{n[6:8]}" for n in names}, reverse=True)
        device = known_feeders(self.hass)[serial]
        children = [self._folder(f"{serial}/{day}", day, [], MediaClass.IMAGE) for day in days]
        return self._folder(serial, device.name or serial, children, MediaClass.DIRECTORY)

    def _day(self, serial: str, day: str, names: list[str]) -> BrowseMediaSource:
        prefix = day.replace("-", "")
        children = [
            BrowseMediaSource(
                domain=DOMAIN,
                identifier=f"{serial}/{name}",
                media_class=MediaClass.IMAGE,
                media_content_type=MIME_TYPE,
                title=f"{name[9:11]}:{name[11:13]}:{name[13:15]} ({name[16]})",
                can_play=True,
                can_expand=False,
                thumbnail=snapshot_url(serial, name),
            )
            for name in reversed(names)
            if name.startswith(prefix)
        ]
        return self._folder(f"{serial}/{day}", day, children, MediaClass.IMAGE)
