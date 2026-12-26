# Scanpair

Check a packet of rescanned forms before indexing it. Scanpair pairs pages by their visual layout, finds gaps and repeated sheets, and proposes an order a person can verify. It runs offline with Python and Pillow. The original files stay in place.

[Русская версия](README_RU.md) · [Full output](docs/demo.txt) · [Matching method](docs/method.md) · [Test cases](tests/)

## Find the missing page

In a Python 3.11+ virtual environment, install from this checkout and run the synthetic exercise.

```bash
python -m pip install .
scanpair demo
```

Already have Pillow 11.3–13? Run `python -m scanpair demo` directly.

The rescan has **eight images for six pages**, yet page 3 is missing. Page 4 appears before page 2 and needs a 90° counterclockwise rotation. Two candidates could be page 6. One file belongs to a different packet and the last scan is blank.

![Actual demo. Nine rows compare the reference, the aligned scan and the residual ink. The third reference has no match.](docs/review.png)

Generate the [same map](scanpair/review.py) and inspect the source pages locally. Choose fresh output paths each time. The directory given to `--save` must not already exist.

```bash
scanpair demo --save sample-packet --map review.png
scanpair check sample-packet/reference sample-packet/scan --json --sheet packet.review.json
```

`check` exits **1** on this packet. That means a review is required. A successful demonstration itself returns 0.

## Use your own pages

Put one image per page in each of two directories. Names are sorted naturally, so `page-2.png` precedes `page-10.png`. Hidden entries are ignored. Visible entries must be regular, single-frame PNG, JPEG or TIFF files. Use 1–80 pages on each side, at least 48 pixels per side and at most 20 megapixels and 40 MB per file. Unsigned 16-bit grayscale is scaled to 8-bit before matching. Flatten 16-bit transparency and convert signed or floating-point images first. Split PDFs or multipage TIFFs first.

```bash
scanpair check originals/ scans/ --map comparison.png --sheet order.review.json
```

- **0** means the layouts align in order. **1** means a human should review gaps, rotations, extra pages, inversions or uncertain matches. **2** indicates invalid input or a file error.
- `--json` includes filenames, one-based indices, deskew estimates and competing matches. A high similarity measures layout agreement. **A changed number or signature can pass this check.** Always verify sensitive content against the originals.
- Keep the JSON and PNG private when handling sensitive documents. Filenames and reduced ink patterns can identify material. No image is uploaded.

### Turn a review into an order

Inspect the actual pages. In `order.review.json`, choose a unique `scan` for each reference, enter the quarter-turn correction in `rotate_ccw` and set `verified` to `true` for each checked row. List every unused scan in `exclude` with a reason. For a genuinely missing page, obtain a replacement and rerun `check`.

```bash
scanpair plan originals/ scans/ order.review.json
```

The command prints an ordered JSON plan without changing the images. It rejects changed files, incomplete decisions, double use and unreadable chosen pages. It cannot know who verified a page or whether the decision is correct. [Review contract and worked example](docs/method.md#human-review).

## What the matcher can and cannot distinguish

On a [synthetic run](docs/synthetic-results.json) with 12 different layouts per condition, the matcher paired all 12 in each of six image transformations. It accepted none of the 12 unrelated layouts. **All 12 small text edits survived as layout matches after a simulated rescan.** The [experiment](docs/method.md#synthetic-experiment) explains why that failure matters. No accuracy on real customer documents is claimed.

For an application that needs the same result in memory, use the [Python API](scanpair/__init__.py).

```python
from pathlib import Path
from scanpair import compare, read_packet

report = compare(read_packet(Path("originals")), read_packet(Path("scans")))
for item in report.findings:
    if item.status != "match":
        print(item.reference, item.scan, item.status, item.alternatives)
```

## Develop

```bash
python -m pip install -e '.[dev]'
ruff format --check . && ruff check . && mypy
python -m unittest discover -s tests -v
python -m scanpair.benchmark --start 1300
python -m build
```

[CI](.github/workflows/verify.yml) runs these checks on the package and exercises the installed wheel in another directory. The benchmark is a separate local experiment.

[MIT](LICENSE)
