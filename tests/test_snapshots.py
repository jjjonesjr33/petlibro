"""Tests for custom_components/petlibro/snapshots.py (snapshot files of local motion events).

snapshots.py is loaded by file path (no Home Assistant import). Uses a temporary directory.
Run with ``python3 -m pytest tests/test_snapshots.py`` or ``python3 tests/test_snapshots.py``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
import sys
import tempfile

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "petlibro" / "snapshots.py"
_spec = importlib.util.spec_from_file_location("petlibro_snapshots_under_test", _PATH)
snapshots = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = snapshots
_spec.loader.exec_module(snapshots)

TZ = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=TZ)


def stamp(age: timedelta) -> str:
    return (NOW - age).strftime(snapshots.STAMP_FORMAT)


def make(directory: str, name: str, size: int = 10) -> str:
    path = os.path.join(directory, name)
    with open(path, "wb") as file:
        file.write(b"x" * size)
    return path


def test_pick_frames_matches_reference() -> None:
    # reference: best = sorted(range(1, len(jpegs)), key=lambda i: -change[i - 1])[:2]; [0] + sorted(best)
    assert snapshots.pick_frames([5, 9, 7]) == [0, 2, 3]
    assert snapshots.pick_frames([4, 4, 4]) == [0, 1, 2]
    assert snapshots.pick_frames([3]) == [0, 1]
    assert snapshots.pick_frames([]) == [0]


def test_save_event_names_and_no_overwrite() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "media", "petlibro", "SN1")
        names = snapshots.save_event(d, "20261215-101500", [b"a", b"b", b"c"])
        assert names == ["20261215-101500-1.jpg", "20261215-101500-2.jpg", "20261215-101500-3.jpg"]
        assert snapshots.save_event(d, "20261215-101500", [b"zz"]) == []
        assert open(os.path.join(d, names[0]), "rb").read() == b"a"


def test_save_event_does_not_write_through_symlink() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        target = make(tmp, "elsewhere.txt")
        d = os.path.join(tmp, "dev")
        os.mkdir(d)
        os.symlink(target, os.path.join(d, "20261215-101500-1.jpg"))
        assert snapshots.save_event(d, "20261215-101500", [b"new"]) == []
        assert open(target, "rb").read() == b"x" * 10


def test_list_only_own_regular_files() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        own = [make(tmp, "20261215-101500-1.jpg"), make(tmp, "20261214-090000-3.jpg")]
        foreign = [make(tmp, "holiday.jpg"), make(tmp, "20261215-101500.jpg"), make(tmp, "20261215-101500-12.jpg"),
                   make(tmp, "20261215-101500-1.jpg.bak"), make(tmp, "20261215-101500-1.jpg\n"),
                   make(tmp, "\u0662" * 8 + "-101500-1.jpg")]
        os.mkdir(os.path.join(tmp, "20261215-111111-1.jpg"))  # a directory with a matching name
        os.symlink(own[0], os.path.join(tmp, "20261215-121212-1.jpg"))
        names = [n for n, _ in snapshots.list_snapshots(tmp)]
        assert names == ["20261214-090000-3.jpg", "20261215-101500-1.jpg"]
        assert all(os.path.exists(p) for p in foreign)


def test_cleanup_retention_and_forever() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old = make(tmp, f"{stamp(timedelta(days=15))}-1.jpg")
        new = make(tmp, f"{stamp(timedelta(days=13))}-1.jpg")
        assert snapshots.cleanup(tmp, 0, NOW) == 0 and os.path.exists(old)
        assert snapshots.cleanup(tmp, 14, NOW) == 1
        assert not os.path.exists(old) and os.path.exists(new)


def test_cleanup_size_cap_oldest_first() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        files = [make(tmp, f"{stamp(timedelta(hours=h))}-1.jpg", 100) for h in (5, 4, 3, 2, 1)]
        foreign = make(tmp, "big-foreign.jpg", 10_000)
        assert snapshots.cleanup(tmp, 14, NOW, max_bytes=250) == 3
        assert [os.path.exists(p) for p in files] == [False, False, False, True, True]
        assert os.path.exists(foreign)  # neither deleted nor counted


def test_cleanup_never_touches_foreign_files_or_follows_symlinks() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        outside = os.path.join(tmp, "outside")
        os.mkdir(outside)
        victim = make(outside, f"{stamp(timedelta(days=99))}-1.jpg")
        d = os.path.join(tmp, "dev")
        os.mkdir(d)
        foreign = [make(d, "notes.txt"), make(d, f"{stamp(timedelta(days=99))}.jpg")]
        sub = os.path.join(d, "sub")
        os.mkdir(sub)
        nested = make(sub, f"{stamp(timedelta(days=99))}-1.jpg")
        link = os.path.join(d, f"{stamp(timedelta(days=98))}-1.jpg")
        os.symlink(victim, link)
        snapshots.cleanup(d, 1, NOW, max_bytes=0)
        assert all(os.path.exists(p) for p in foreign + [nested, victim])
        assert os.path.islink(link)
        # a symlinked device directory is refused altogether
        linked_dir = os.path.join(tmp, "linked")
        os.symlink(outside, linked_dir)
        assert snapshots.cleanup(linked_dir, 1, NOW, max_bytes=0) == 0 and os.path.exists(victim)


def test_snapshot_time() -> None:
    assert snapshots.snapshot_time("20261215-101500-1.jpg", TZ) == datetime(2026, 12, 15, 10, 15, tzinfo=TZ)
    assert snapshots.snapshot_time("20261399-101500-1.jpg", TZ) is None


if __name__ == "__main__":  # fallback when pytest is not installed
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except Exception as err:  # noqa: BLE001
                failed += 1
                print(f"FAIL  {name}: {type(err).__name__}: {err}")
    sys.exit(1 if failed else 0)
