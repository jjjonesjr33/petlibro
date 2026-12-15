"""Local motion detection maths for camera feeders.

Pure functions on small greyscale thumbnails, Pillow and the standard library
only (no Home Assistant imports, so they can be tested on their own). They
are CPU work: call them from an executor job, never in the event loop.

Two tiers:
- tier1(): every poll, compare a brightness-normalised thumbnail with the
  previous poll. A blob of changed grid cells in the watched region is a
  candidate, unless most of the whole frame changed (a lighting change).
- decide(): on a candidate, a few more frames are fetched. Accept when the
  structure changed between the poll before the trigger and the trigger
  (per-cell ZNCC), and the scene is still changing at least
  ``min_duration`` seconds after the trigger. A dropped kibble or an emptied
  bowl changes the scene once; a pet keeps moving.

smear_blocks() spots frames with a corrupt decode (lower rows repeated as
vertical streaks), which must be refetched and never used as a reference.
"""
from __future__ import annotations

from dataclasses import dataclass
import io
import math

from PIL import Image, ImageChops, ImageStat

TW, TH = 240, 135  # thumbnail size


@dataclass(frozen=True)
class MotionParams:
    """Detector parameters (defaults = the "medium" sensitivity)."""

    roi: tuple[float, float, float, float] = (0.0, 0.40, 1.0, 1.0)  # left, top, right, bottom (fractions)
    grid: tuple[int, int] = (8, 6)  # cells across, down
    pixel_delta: int = 30  # tier 1: a pixel changed if it differs by more than this
    cell_fraction: float = 0.25  # tier 1: a cell changed if more than this share of its pixels did
    min_blob_cells: int = 2  # tier 1: touching changed cells for a candidate
    lighting_fraction: float = 0.70  # tier 1: share of whole-frame cells that means "lighting change"
    zncc_threshold: float = 0.5  # tier 2: ZNCC below this = structure changed
    min_struct_cells: int = 3  # tier 2: touching cells changed before -> trigger
    min_duration: float = 2.5  # tier 2: s after the trigger that the scene must still change
    min_motion_cells: int = 2  # tier 2: touching cells changed between burst frames
    smear_min_blocks: int = 8  # this many streak blocks = corrupt frame


SENSITIVITIES = ("low", "medium", "high")
_SENSITIVITY_CELLS = {  # min_blob_cells, min_struct_cells, min_motion_cells
    "low": (3, 5, 3),
    "medium": (2, 3, 2),
    "high": (2, 2, 1),
}


def params_for(sensitivity: str) -> MotionParams:
    """Parameters for a sensitivity level (unknown values give "medium")."""
    blob_cells, struct_cells, motion_cells = _SENSITIVITY_CELLS.get(
        sensitivity, _SENSITIVITY_CELLS["medium"]
    )
    return MotionParams(
        min_blob_cells=blob_cells,
        min_struct_cells=struct_cells,
        min_motion_cells=motion_cells,
    )


def thumb(src: bytes | str) -> Image.Image:
    """240x135 greyscale thumbnail from JPEG bytes or a path (JPEG draft mode = cheap decode)."""
    im = Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
    im.draft("L", (TW, TH))
    return im.convert("L").resize((TW, TH))


def normalise(im: Image.Image) -> Image.Image:
    """Scale brightness so the mean is 128 (tier 1 compares normalised thumbnails)."""
    k = 128.0 / (ImageStat.Stat(im).mean[0] or 1.0)
    return im.point(lambda p: min(255, int(p * k)))


def smear_blocks(im: Image.Image) -> int:
    """Count 16x8 blocks that are vertical streaks (rows identical, columns vary) = corrupt decode."""
    px = list(im.tobytes())  # mode L: one byte per pixel (getdata() is deprecated in Pillow 13)
    n = 0
    for by in range(0, TH - 8, 8):
        for bx in range(0, TW, 16):
            vd = 0
            cols = []
            for x in range(bx, bx + 16):
                c = [px[(by + y) * TW + x] for y in range(8)]
                cols.append(c[0])
                vd += max(c) - min(c)
            if vd <= 16 and max(cols) - min(cols) >= 12:
                n += 1
    return n


def roi_box(params: MotionParams) -> tuple[int, int, int, int]:
    """Watched region in thumbnail pixels."""
    r = params.roi
    return (int(r[0] * TW), int(r[1] * TH), int(r[2] * TW), int(r[3] * TH))


def zncc_grid(
    a: Image.Image, b: Image.Image, roi: tuple[int, int, int, int], grid: tuple[int, int]
) -> list[list[float]]:
    """Per-cell zero-mean normalised cross-correlation (1 = same structure)."""
    gx_n, gy_n = grid
    pa = list(a.tobytes())  # mode L, see smear_blocks()
    pb = list(b.tobytes())
    x0, y0, x1, y1 = roi
    w = (x1 - x0) // gx_n
    h = (y1 - y0) // gy_n
    g = []
    for gy in range(gy_n):
        row = []
        for gx in range(gx_n):
            va_px: list[int] = []
            vb_px: list[int] = []
            for y in range(y0 + gy * h, y0 + gy * h + h):
                o = y * TW + x0 + gx * w
                va_px += pa[o:o + w]
                vb_px += pb[o:o + w]
            n = len(va_px)
            ma = sum(va_px) / n
            mb = sum(vb_px) / n
            va = sum((v - ma) ** 2 for v in va_px) / n
            vb = sum((v - mb) ** 2 for v in vb_px) / n
            if va < 16 and vb < 16:  # both flat: nothing to compare
                row.append(1.0)
                continue
            if va < 16 or vb < 16:
                row.append(0.0)
                continue
            row.append(
                sum((va_px[i] - ma) * (vb_px[i] - mb) for i in range(n)) / n / math.sqrt(va * vb)
            )
        g.append(row)
    return g


def blob(g: list[list[float]], thr: float) -> int:
    """Size of the largest 4-connected group of cells with value < thr."""
    gy_n, gx_n = len(g), len(g[0])
    seen = set()
    best = 0
    for y in range(gy_n):
        for x in range(gx_n):
            if g[y][x] < thr and (x, y) not in seen:
                stack = [(x, y)]
                seen.add((x, y))
                n = 0
                while stack:
                    cx, cy = stack.pop()
                    n += 1
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if 0 <= nx < gx_n and 0 <= ny < gy_n and g[ny][nx] < thr and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            stack.append((nx, ny))
                best = max(best, n)
    return best


def diff_cells(
    a: Image.Image, b: Image.Image, box: tuple[int, int, int, int], params: MotionParams
) -> list[list[int]]:
    """Tier 1 grid: a cell changed if > cell_fraction of its pixels differ by > pixel_delta. 0/1 grid."""
    gx_n, gy_n = params.grid
    pd = int(params.pixel_delta)
    d = ImageChops.difference(a, b).point(lambda p: 255 if p > pd else 0).crop(box)
    w, h = d.size
    out = []
    for gy in range(gy_n):
        row = []
        for gx in range(gx_n):
            c = d.crop((gx * w // gx_n, gy * h // gy_n, (gx + 1) * w // gx_n, (gy + 1) * h // gy_n))
            n = c.size[0] * c.size[1]
            row.append(1 if n and c.histogram()[255] / n > params.cell_fraction else 0)
        out.append(row)
    return out


def tier1(
    prev: Image.Image, cur: Image.Image, params: MotionParams
) -> tuple[bool, bool, int, int, int]:
    """prev/cur: normalised thumbnails. Returns (candidate, lighting, blob, active_roi, active_whole)."""
    g = diff_cells(prev, cur, roi_box(params), params)
    gw = diff_cells(prev, cur, (0, 0, TW, TH), params)
    b = blob([[1 - v for v in r] for r in g], 0.5)  # blob() counts cells < thr: invert 0/1
    aw = sum(map(sum, gw))
    light = aw / (params.grid[0] * params.grid[1]) >= params.lighting_fraction
    return (b >= params.min_blob_cells and not light), light, b, sum(map(sum, g)), aw


def decide(
    before: Image.Image, frames: list[tuple[float, Image.Image]], params: MotionParams
) -> tuple[bool, dict]:
    """Tier 2.

    before: thumbnail of the poll before the trigger; frames: [(offset_s, thumb), ...]
    starting with the trigger at offset 0. Accept when (1) structure changed
    before->trigger (blob >= min_struct_cells) and (2) a consecutive pair of frames
    whose later one is >= min_duration after the trigger has a blob >= min_motion_cells.
    details["change"] = cells differing from `before` per burst frame (for picking stills).
    """
    roi, grid, thr = roi_box(params), params.grid, params.zncc_threshold
    struct = blob(zncc_grid(before, frames[0][1], roi, grid), thr)
    pairs = []
    for (o1, f1), (o2, f2) in zip(frames, frames[1:]):
        if o2 >= params.min_duration:
            pairs.append((round(o1, 1), round(o2, 1), blob(zncc_grid(f1, f2, roi, grid), thr)))
    motion = max((p[2] for p in pairs), default=0)
    change = [sum(v < thr for r in zncc_grid(before, f, roi, grid) for v in r) for _, f in frames[1:]]
    ok = struct >= params.min_struct_cells and motion >= params.min_motion_cells
    return ok, {"struct_blob": struct, "motion_blob": motion, "pairs": pairs, "change": change}
