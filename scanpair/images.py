"""Discard color, normalize border whitespace and compare the spatial distribution of ink."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from itertools import accumulate
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageStat

LIMIT = 80
EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
GRID = (56, 76)


class PacketError(ValueError):
    pass


@dataclass(frozen=True)
class Page:
    label: str
    grids: tuple[Image.Image, ...]
    ink: float
    skew_correction: float = 0.0
    digest: str | None = None

    @property
    def blank(self) -> bool:
        return not self.grids


def _projection(image: Image.Image, vertical: bool) -> list[int]:
    size = (image.width, 1) if vertical else (1, image.height)
    return list(image.resize(size, Image.Resampling.BOX).tobytes())


def _concentration(image: Image.Image) -> int:
    # Text rows or table columns produce a sharper projection when level.
    return max(sum(x * x for x in _projection(image, axis)) for axis in (True, False))


def _deskew(image: Image.Image) -> tuple[Image.Image, float]:
    probe = image.copy()
    probe.thumbnail((300, 300), Image.Resampling.BOX)
    original = _concentration(probe)
    best, correction = original, 0.0
    for i in range(-10, 11):
        if not i:
            continue
        score = _concentration(probe.rotate(i / 2, resample=Image.Resampling.BILINEAR))
        if score > best:
            best, correction = score, i / 2
    if best < original * 1.06:
        return image, 0.0
    return image.rotate(correction, expand=True, resample=Image.Resampling.BILINEAR), correction


def _span(profile: list[int]) -> tuple[int, int]:
    # Trim by ink mass, not by page dimensions. A different scanner border should
    # not shift every line by a fixed fraction of the paper width.
    total = sum(profile)
    if not total:
        return 0, len(profile)
    lo = next(i for i, x in enumerate(accumulate(profile)) if x > total * 0.001)
    hi = next(i for i, x in enumerate(accumulate(reversed(profile))) if x > total * 0.001)
    return lo, len(profile) - hi


def fingerprint(image: Image.Image, label: str) -> Page:
    if min(image.size) < 48 or image.width * image.height > 20_000_000:
        raise PacketError("Pages must be at least 48 px per side and at most 20 MP")
    page = ImageOps.exif_transpose(image)
    if page.mode.startswith("I;16"):
        # Pillow clamps values above 255 on direct L conversion. Decode the
        # source byte order before scaling the full 16-bit grayscale range.
        if page.has_transparency_data:
            raise PacketError("Flatten 16-bit transparency before comparison")
        page = page.convert("I").point(lambda v: (v + 128) / 257).convert("L")
    elif page.mode in ("I", "F"):
        raise PacketError("Convert signed or floating-point pages to unsigned grayscale")
    page.thumbnail((960, 960), Image.Resampling.LANCZOS)
    if page.has_transparency_data:
        canvas = Image.new("RGBA", page.size, "white")
        canvas.alpha_composite(page.convert("RGBA"))
        page = canvas
    gray = ImageOps.grayscale(page)
    hist = gray.histogram()
    total = gray.width * gray.height
    cdf = list(accumulate(hist))
    background = next(i for i, n in enumerate(cdf) if n >= 0.85 * total)
    text = next(i for i, n in enumerate(cdf) if n >= 0.002 * total)
    spread = background - text
    ink = sum(hist[: max(0, background - max(20, round(0.17 * spread)))]) / total
    if ink < 0.002 or ink > 0.65 or background < 100 or spread < 30:
        return Page(label, (), ink)
    scale = 255 / (0.72 * spread)
    strength = gray.point(
        [round(min(255, max(0, (background - 0.14 * spread - i) * scale))) for i in range(256)]
    )
    strength, skew = _deskew(strength)
    left, right = _span(_projection(strength, True))
    top, bottom = _span(_projection(strength, False))
    if right - left < 8 or bottom - top < 8:
        return Page(label, (), ink)
    area = strength.crop((left, top, right, bottom))
    normal = area.resize(GRID, Image.Resampling.BOX)
    turned = area.transpose(Image.Transpose.ROTATE_90).resize(GRID, Image.Resampling.BOX)
    transforms = (
        normal,
        turned,
        area.transpose(Image.Transpose.ROTATE_180).resize(GRID, Image.Resampling.BOX),
        area.transpose(Image.Transpose.ROTATE_270).resize(GRID, Image.Resampling.BOX),
    )
    return Page(label, transforms, ink, skew)


def best_orientation(left: Page, right: Page) -> tuple[float, int]:
    if left.blank or right.blank:
        return 0.0, 0
    a = left.grids[0]
    reference_mass = ImageStat.Stat(a).sum[0]
    scores = []
    for b in right.grids:
        # Each orientation is resampled independently, even a half-turn.
        denom = reference_mass + ImageStat.Stat(b).sum[0]
        diff = ImageStat.Stat(ImageChops.difference(a, b)).sum[0]
        scores.append(max(0.0, 1 - diff / denom) if denom else 0.0)
    best = max(range(4), key=lambda index: scores[index])
    return scores[best], best * 90


def localized_change(left: Page, right: Page, angle: int) -> bool:
    """Flag a small concentrated residual. Scanner noise usually spans many tiles."""
    first, second = left.grids[0], right.grids[angle // 90]
    diff = ImageChops.difference(first, second)
    cells = diff.resize((7, 10), Image.Resampling.BOX).tobytes()
    # A shape change localized to a single patch deserves manual inspection even
    # when the total layout score is near 1. This cannot validate text content.
    peak = max(cells)
    # A small border shift can add a low residual over several rows. Compare
    # a conspicuous local patch to the mean of all 70 tiles as well.
    if not peak:
        return False
    return peak * 2 >= sum(cells) or (peak >= 20 and peak * 7 >= sum(cells))


def _sort_key(path: Path) -> list[tuple[int, int | str]]:
    return [
        (0, int(piece)) if piece.isascii() and piece.isdigit() else (1, piece.casefold())
        for piece in re.split(r"([0-9]+)", path.name)
    ]


def read_packet(directory: Path) -> list[Page]:
    if not directory.is_dir():
        raise PacketError("Expected a directory with one image per page")
    paths = sorted(
        (p for p in directory.iterdir() if not p.name.startswith(".")),
        key=lambda p: (_sort_key(p), p.name),
    )
    if not paths or len(paths) > LIMIT:
        raise PacketError(f"Expected between 1 and {LIMIT} pages per packet")
    pages = []
    for index, path in enumerate(paths, 1):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in EXTENSIONS:
            raise PacketError(f"Entry {index}: expected a regular PNG, JPEG or single-page TIFF")
        try:
            with path.open("rb") as f:
                raw = f.read(40_000_001)
            if len(raw) > 40_000_000:
                raise PacketError(f"Page {index} is larger than 40 MB")
            with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "TIFF"]) as original:
                if getattr(original, "n_frames", 1) != 1:
                    raise PacketError(f"Page {index}: split multi-frame images before comparison")
                pages.append(
                    replace(fingerprint(original, path.name), digest=sha256(raw).hexdigest())
                )
        except (OSError, Image.DecompressionBombError, SyntaxError, EOFError) as exc:
            raise PacketError(f"Page {index} cannot be decoded") from exc
    return pages
