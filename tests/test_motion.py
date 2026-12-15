"""Tests for custom_components/petlibro/motion.py (local motion detection maths).

motion.py is loaded by file path, so neither Home Assistant nor the
integration package is imported. Synthetic Pillow images only.

Run with ``python3 -m pytest tests/test_motion.py`` or, without pytest,
``python3 tests/test_motion.py``.
"""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import random
import sys

from PIL import Image

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "petlibro" / "motion.py"
_before = set(sys.modules)
_spec = importlib.util.spec_from_file_location("petlibro_motion_under_test", _PATH)
motion = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = motion  # dataclasses look the module up while it executes
_spec.loader.exec_module(motion)
_IMPORTED = set(sys.modules) - _before - {_spec.name}

TW, TH = motion.TW, motion.TH
P = motion.MotionParams()


def texture(seed: int, lo: int = 40, hi: int = 140) -> Image.Image:
    """Random textured greyscale scene (values lo..hi, no clipping when brightened)."""
    rnd = random.Random(seed)
    return Image.frombytes("L", (TW, TH), bytes(rnd.randint(lo, hi) for _ in range(TW * TH)))


def noisy(im: Image.Image, seed: int, amount: int = 3) -> Image.Image:
    """Same scene with a little sensor noise."""
    rnd = random.Random(seed)
    return Image.frombytes(
        "L", im.size, bytes(max(0, min(255, p + rnd.randint(-amount, amount))) for p in im.tobytes())
    )


def brighter(im: Image.Image, k: float) -> Image.Image:
    return im.point(lambda p: min(255, int(p * k)))


def checkers(w: int, h: int) -> Image.Image:
    """High-contrast object: 0/255 checkerboard, 4 px squares."""
    return Image.frombytes(
        "L", (w, h), bytes(255 if (x // 4 + y // 4) % 2 else 0 for y in range(h) for x in range(w))
    )


def with_object(im: Image.Image, x: int, y: int, w: int = 60, h: int = 30) -> Image.Image:
    im = im.copy()
    im.paste(checkers(w, h), (x, y))
    return im


SCENE = texture(1)


def test_no_home_assistant_import() -> None:
    assert not any(m == "homeassistant" or m.startswith("homeassistant.") for m in _IMPORTED)


def test_thumb_from_jpeg_bytes() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (1920, 1080), (90, 120, 150)).save(buf, "JPEG")
    th = motion.thumb(buf.getvalue())
    assert th.size == (TW, TH) and th.mode == "L"


def test_static_scene_is_no_candidate() -> None:
    a, b = noisy(SCENE, 10), noisy(SCENE, 11)
    cand, light, blob, *_ = motion.tier1(motion.normalise(a), motion.normalise(b), P)
    assert not cand and not light and blob == 0


def test_global_brightness_change_is_no_candidate_and_rejected() -> None:
    a, b = noisy(SCENE, 10), noisy(brighter(SCENE, 1.6), 11)
    cand, _light, _blob, *_ = motion.tier1(motion.normalise(a), motion.normalise(b), P)
    assert not cand
    frames = [(0.0, b), (1.5, noisy(brighter(SCENE, 1.6), 12)), (3.0, noisy(brighter(SCENE, 1.7), 13)),
              (4.5, noisy(brighter(SCENE, 1.8), 14))]
    ok, det = motion.decide(a, frames, P)
    assert not ok and det["struct_blob"] == 0


def test_whole_frame_change_is_lighting_not_candidate() -> None:
    cand, light, *_ = motion.tier1(motion.normalise(SCENE), motion.normalise(texture(2)), P)
    assert light and not cand


def test_object_appears_and_stays_is_candidate_but_rejected() -> None:
    """Kibble drop / bowl emptied: the scene changes once, then stays still."""
    before = noisy(SCENE, 20)
    dropped = with_object(SCENE, 90, 80)
    trigger = noisy(dropped, 21)
    cand, light, blob, *_ = motion.tier1(motion.normalise(before), motion.normalise(trigger), P)
    assert cand and not light and blob >= P.min_blob_cells
    frames = [(0.0, trigger), (1.5, noisy(dropped, 22)), (3.0, noisy(dropped, 23)), (4.5, noisy(dropped, 24))]
    ok, det = motion.decide(before, frames, P)
    assert det["struct_blob"] >= P.min_struct_cells
    assert det["motion_blob"] < P.min_motion_cells
    assert not ok


def test_object_keeps_moving_is_accepted() -> None:
    before = noisy(SCENE, 30)
    trigger = noisy(with_object(SCENE, 20, 70), 31)
    cand, *_ = motion.tier1(motion.normalise(before), motion.normalise(trigger), P)
    assert cand
    frames = [(0.0, trigger), (1.5, noisy(with_object(SCENE, 60, 80), 32)),
              (3.0, noisy(with_object(SCENE, 110, 90), 33)), (4.5, noisy(with_object(SCENE, 160, 75), 34))]
    ok, det = motion.decide(before, frames, P)
    assert ok, det
    assert len(det["change"]) == 3


def test_motion_that_stops_before_min_duration_is_rejected() -> None:
    before = noisy(SCENE, 40)
    still = with_object(SCENE, 110, 90)
    frames = [(0.0, noisy(with_object(SCENE, 20, 70), 41)), (1.5, noisy(still, 42)),
              (3.0, noisy(still, 43)), (4.5, noisy(still, 44))]
    assert not motion.decide(before, frames, P)[0]


def test_no_burst_frames_is_rejected() -> None:
    assert not motion.decide(noisy(SCENE, 50), [(0.0, with_object(SCENE, 20, 70))], P)[0]


def test_sensitivity_presets() -> None:
    assert motion.params_for("medium") == P
    low, high = motion.params_for("low"), motion.params_for("high")
    assert (low.min_blob_cells, low.min_struct_cells, low.min_motion_cells) == (3, 5, 3)
    assert (high.min_blob_cells, high.min_struct_cells, high.min_motion_cells) == (2, 2, 1)
    assert motion.params_for("bogus") == P


def test_vertical_streak_frame_is_smeared() -> None:
    """Corrupt decode: from some row on, every row repeats the same values (vertical streaks)."""
    im = SCENE.copy()
    row = [im.getpixel((x, 60)) for x in range(TW)]
    for y in range(60, TH):
        for x in range(TW):
            im.putpixel((x, y), row[x])
    assert motion.smear_blocks(im) >= P.smear_min_blocks


def test_normal_flat_and_saturated_frames_are_not_smeared() -> None:
    assert motion.smear_blocks(noisy(SCENE, 60)) < P.smear_min_blocks
    assert motion.smear_blocks(with_object(SCENE, 90, 80)) < P.smear_min_blocks
    assert motion.smear_blocks(Image.new("L", (TW, TH), 128)) == 0
    assert motion.smear_blocks(Image.new("L", (TW, TH), 255)) == 0
    assert motion.smear_blocks(Image.new("L", (TW, TH), 0)) == 0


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
