"""Optional review artifact rendered from the actual ink maps used for matching."""

from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from .core import Report
from .images import PacketError, Page


def draw_map(report: Report, reference: Sequence[Page], scan: Sequence[Page], path: Path) -> None:
    if path.suffix.lower() != ".png":
        raise PacketError("The review map must have a .png extension")
    dark, teal, amber, muted = "#13293b", "#00796c", "#9e4510", "#4b6272"
    height = 118
    sheet = Image.new("RGB", (806, 116 + len(report.findings) * height + 52), "#ffffff")
    draw = ImageDraw.Draw(sheet)
    regular = ImageFont.load_default(size=16)
    large = ImageFont.load_default(size=21)
    draw.rectangle((0, 0, 805, 66), fill=dark)
    draw.text((24, 20), "Scanpair    /    Page correspondence", font=large, fill="white")
    draw.text((676, 23), "REVIEW" if report.review else "ALIGNED", font=regular, fill="#9fe9d6")
    for x, text in [
        (24, "Reference"),
        (167, "Rescan"),
        (307, "Residual"),
        (447, "Score"),
        (558, "Finding"),
    ]:
        draw.text((x, 81), text, font=regular, fill=muted)
    for n, row in enumerate(report.findings):
        y = 116 + n * height
        draw.line((17, y, 789, y), fill="#d4dfe5")
        a = reference[row.reference - 1] if row.reference else None
        b = scan[row.scan - 1] if row.scan else None
        first = a.grids[0] if a and not a.blank else None
        second = b.grids[(row.rotate_ccw or 0) // 90] if b and not b.blank else None
        for x, grid, number in [(24, first, row.reference), (167, second, row.scan)]:
            if number:
                draw.text((x, y + 44), str(number), font=large, fill=dark)
            if grid is not None:
                page = ImageOps.colorize(grid, black="#f6f8fa", white=dark)
                sheet.paste(page.resize((72, 97), Image.Resampling.NEAREST), (x + 35, y + 10))
        if first is not None and second is not None:
            difference = ImageChops.difference(first, second)
            heat = ImageOps.colorize(difference, black="#f8f5f0", white="#b3470d")
            sheet.paste(heat.resize((72, 97), Image.Resampling.NEAREST), (309, y + 10))
        if row.score is not None:
            draw.text((447, y + 45), f"{row.score:.3f}", font=large, fill=dark)
        flag = teal if row.status == "match" and not row.rotate_ccw else amber
        draw.text((558, y + 32), row.status.replace("_", " ").capitalize(), font=large, fill=flag)
        if row.rotate_ccw:
            draw.text(
                (558, y + 65), f"Rotate {row.rotate_ccw} degrees CCW", font=regular, fill=muted
            )
        elif row.alternatives:
            kind = "scan" if row.reference else "reference"
            extra = ", ..." if len(row.alternatives) > 2 else ""
            options = ", ".join(str(v) for v in row.alternatives[:2])
            draw.text((558, y + 65), f"See {kind} {options}{extra}", font=regular, fill=muted)
    footer = 116 + len(report.findings) * height
    draw.rectangle((0, footer, 805, footer + 52), fill="#edf3f5")
    draw.text(
        (24, footer + 16),
        f"Order inversions: {len(report.inversions)}     /     Scores measure layout similarity. Check the original text.",
        font=regular,
        fill=dark,
    )
    with path.open("xb") as f:
        sheet.save(f, format="PNG", compress_level=6)
