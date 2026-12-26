"""Measure the matcher on synthetic perturbations, including hard negatives."""

from __future__ import annotations

from PIL import ImageDraw

from .core import compare
from .fixtures import page, rescan
from .images import fingerprint


def benchmark(count: int = 12, start: int = 1300) -> list[dict[str, int | str]]:
    masters = [page(seed + start) for seed in range(count)]
    refs = [fingerprint(img, str(i)) for i, img in enumerate(masters)]
    result = []
    for variant in (
        "copy",
        "quarter",
        "inverted",
        "margins",
        "low-contrast",
        "skew",
        "unrelated",
        "small-edit",
        "edit-rescanned",
    ):
        scans = []
        for i in range(count - 1, -1, -1):
            img = masters[i]
            if variant == "unrelated":
                candidate = page(i + start + 100)
            elif variant in ("small-edit", "edit-rescanned"):
                candidate = img.copy()
                draw = ImageDraw.Draw(candidate)
                draw.rectangle((48, 40, 200, 57), fill=255)
                draw.text((48, 42), "Changed total", fill=10)
                if variant == "edit-rescanned":
                    candidate = rescan(candidate, "copy")
            else:
                candidate = rescan(img, variant)
            scans.append(fingerprint(candidate, str(i)))
        report = compare(refs, scans)
        matches = [r for r in report.findings if r.status == "match"]
        # Small edits and unrelated layouts have no exact page-identity match.
        correct = (
            sum(r.reference is not None and r.scan == count - r.reference + 1 for r in matches)
            if variant not in ("unrelated", "small-edit", "edit-rescanned")
            else 0
        )
        result.append(
            {
                "variant": variant,
                "references": count,
                "matches": len(matches),
                "same_page": correct,
                "different_content": len(matches) - correct,
                "localized_change": sum(f.status == "localized_change" for f in report.findings),
            }
        )
    return result


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=1300, help="First synthetic page seed")
    args = parser.parse_args()
    print(json.dumps(benchmark(start=args.start), indent=2))
