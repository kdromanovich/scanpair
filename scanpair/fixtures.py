"""Synthetic page layouts for a reproducible, account-free packet exercise."""

from __future__ import annotations

import random
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def page(seed: int) -> Image.Image:
    """Build a layout with headings, tables and text-like bars. All content is fictional."""
    randomizer = random.Random(seed)
    image = Image.new("L", (600, 840), 255)
    draw = ImageDraw.Draw(image)
    draw.text((48, 42), f"Example file {seed:02d}", fill=15)
    draw.rectangle((48, 65, randomizer.randint(300, 550), 81), fill=32)
    y = 113
    while y < 720:
        x = 48 + randomizer.choice([0, 0, 0, 58])
        if randomizer.random() < 0.38:
            columns = randomizer.randint(2, 5)
            right = randomizer.randint(390, 550)
            h = randomizer.randint(55, 98)
            draw.rectangle((x, y, right, y + h), outline=60, width=2)
            draw.rectangle((x, y, right, y + 12), fill=80)
            for i in range(1, columns):
                offset = x + (right - x) * i // columns
                draw.line((offset, y, offset, y + h), fill=50, width=2)
            y += h + 30
        else:
            for _ in range(randomizer.randint(2, 7)):
                cursor = x
                end = randomizer.randint(270, 540)
                while cursor < end:
                    width = randomizer.randint(16, 72)
                    draw.rectangle((cursor, y, cursor + width, y + 5), fill=30)
                    cursor += width + 8
                y += 13
            y += randomizer.randint(14, 39)
    draw.line((48, 795, 550, 795), fill=40, width=2)
    return image


def rescan(image: Image.Image, variant: str = "copy") -> Image.Image:
    if variant == "quarter":
        return image.transpose(Image.Transpose.ROTATE_270)
    if variant == "inverted":
        return image.transpose(Image.Transpose.ROTATE_180)
    if variant == "margins":
        return ImageOps.expand(image, border=(17, 8, 42, 35), fill=255)
    if variant == "skew":
        return image.rotate(3, resample=Image.Resampling.BICUBIC, fillcolor=255)
    if variant == "low-contrast":
        return ImageEnhance.Contrast(image).enhance(0.52)
    if variant != "copy":
        raise ValueError(variant)
    with BytesIO() as stream:
        softened = image.resize((450, 630), Image.Resampling.LANCZOS).filter(
            ImageFilter.GaussianBlur(0.65)
        )
        softened.save(stream, format="JPEG", quality=70)
        stream.seek(0)
        with Image.open(stream) as decoded:
            return decoded.copy()


def fixture(directory: Path) -> tuple[Path, Path]:
    reference = directory / "reference"
    scan = directory / "scan"
    if directory.exists() and any(directory.iterdir()):
        raise FileExistsError("Use a fresh directory for the synthetic example")
    reference.mkdir(parents=True)
    scan.mkdir()
    for i in range(1, 7):
        page(i).save(reference / f"form-{i}.png")
    # Page 3 missing. A rotated page 4 precedes 2. The last form is repeated.
    for i, (key, variant) in enumerate(
        (
            (1, "copy"),
            (4, "quarter"),
            (2, "copy"),
            (5, "copy"),
            (6, "copy"),
            (6, "copy"),
            (12, "copy"),
        ),
        1,
    ):
        rescan(page(key), variant).save(scan / f"img-{i}.png")
    Image.new("L", (600, 840), 255).save(scan / "img-8.png")
    return reference, scan
