"""Snapshot files of local motion events.

Blocking file system helpers (run them in the executor), standard library
only, no Home Assistant imports. Each camera feeder has its own directory
(``<config>/media/petlibro/<serial>``) holding ``YYYYmmdd-HHMMSS-N.jpg``
files (local time of the event, N = 1..3). Only names matching SNAPSHOT_RE
directly inside that directory are ever listed or deleted; symbolic links
are never followed.
"""
from __future__ import annotations

from datetime import datetime, tzinfo
import os
import re

SNAPSHOT_RE = re.compile(r"^\d{8}-\d{6}-\d\.jpg$", re.ASCII)  # use fullmatch()
STAMP_FORMAT = "%Y%m%d-%H%M%S"
MAX_BYTES = 500 * 1000 * 1000  # per device


def pick_frames(change: list[int], extra: int = 2) -> list[int]:
    """Indexes of the frames to keep: the trigger (0) and the `extra` burst frames
    that differ most from the frame before the event (`change` = decide() details,
    one value per burst frame), in time order."""
    best = sorted(range(1, len(change) + 1), key=lambda i: -change[i - 1])[:extra]
    return [0] + sorted(best)


def snapshot_time(name: str, tz: tzinfo) -> datetime | None:
    """Time of a snapshot from its name, or None if the name has no valid stamp."""
    try:
        return datetime.strptime(name[:15], STAMP_FORMAT).replace(tzinfo=tz)
    except ValueError:
        return None


def list_snapshots(directory: str) -> list[tuple[str, int]]:
    """(name, size) of the snapshot files in directory, oldest first.

    Only regular files (not symlinks) whose name matches SNAPSHOT_RE.
    """
    if os.path.islink(directory):
        return []
    try:
        with os.scandir(directory) as it:
            found = [
                (entry.name, entry.stat(follow_symlinks=False).st_size)
                for entry in it
                if SNAPSHOT_RE.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
            ]
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(found)


def save_event(directory: str, stamp: str, jpegs: list[bytes]) -> list[str]:
    """Write the stills of one event as <stamp>-1.jpg, -2.jpg ...; returns the names written.

    Existing files are never overwritten.
    """
    if len(jpegs) > 9:
        raise ValueError("at most 9 stills per event")
    os.makedirs(directory, exist_ok=True)
    if os.path.islink(directory):
        raise OSError(f"{directory} is a symbolic link")
    names = []
    for number, data in enumerate(jpegs, 1):
        name = f"{stamp}-{number}.jpg"
        path = os.path.join(directory, name)
        try:
            file = open(path, "xb")  # noqa: SIM115 - fails if the name exists (even as a symlink)
        except FileExistsError:
            continue
        try:
            with file:
                file.write(data)
        except BaseException:
            os.unlink(path)  # do not leave a truncated still behind
            raise
        names.append(name)
    return names


def cleanup(
    directory: str, retention_days: int, now: datetime, max_bytes: int = MAX_BYTES
) -> int:
    """Delete snapshots older than retention_days (0 = keep forever), then the oldest
    ones until the remaining snapshots take at most max_bytes. Returns the number
    of files deleted."""
    snapshots = list_snapshots(directory)
    deleted = 0
    kept = []
    for name, size in snapshots:
        taken = snapshot_time(name, now.tzinfo)
        if retention_days > 0 and taken is not None and (now - taken).total_seconds() > retention_days * 86400:
            if _remove(directory, name):
                deleted += 1
                continue
        kept.append((name, size))
    total = sum(size for _, size in kept)
    for name, size in kept:  # oldest first
        if total <= max_bytes:
            break
        if _remove(directory, name):
            deleted += 1
            total -= size
    return deleted


def _remove(directory: str, name: str) -> bool:
    if not SNAPSHOT_RE.fullmatch(name):  # never delete anything else
        return False
    try:
        os.unlink(os.path.join(directory, name))  # unlink never follows a symlink
    except FileNotFoundError:
        return False
    return True
