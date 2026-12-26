# From two directories to a page plan

[Quick start](../README.md) · [Image processing](../scanpair/images.py) · [Assignment](../scanpair/assignment.py) · [Review rules](../scanpair/core.py)

## Layout signatures

The decoder applies EXIF orientation, composites transparency on white and reduces each page to at most 960 pixels on its longest side. The algorithm estimates the paper and ink intensities using grayscale percentiles. Very little ink, a dark background, too much ink or insufficient contrast produces an unreadable page.

For a small skew, the matcher tests projection sharpness from −5° to +5° in 0.5° steps. It accepts a correction only if it improves the original concentration by at least 6%. It trims each outer 0.1% of ink mass along each axis to reduce the impact of margins and resizes the remaining layout to a 56 × 76 grid. This discards color and fine text. The JSON records the estimated small correction separately from quarter turns.

For each pair, the matcher chooses the best of four relative orientations. Let `A` and `B` be the nonnegative ink grids. The similarity is `1 − sum(abs(A − B)) / (sum(A) + sum(B))`. Blank pages score zero. A score of 0.95 is a shape similarity, with no probabilistic interpretation.

## Rejecting a weak assignment

The optimizer maximizes total similarity above `--floor` (default 0.72). A private rejection slot per reference contributes zero, so leaving a page unmatched is always feasible. In the matrix below a greedy match of A to X would leave B stranded.

| Reference | Scan X | Scan Y |
|---|---:|---:|
| A | 0.96 | 0.92 |
| B | 0.95 | 0.20 |

The [rectangular Hungarian implementation](../scanpair/assignment.py) chooses A → Y and B → X. The [exhaustive oracle](../tests/test_assignment.py) checks the objective for small random rectangles. With `n` originals and `m` scans, assignment costs `O(n²(m + n))` after computing the `n × m` similarity table. The program caps both packets at 80 images.

Matching and review are distinct. A competing scan **or reference** within `--margin` (default 0.04), or a score just above the rejection floor, yields `ambiguous`. In an ambiguous pair, `alternatives` lists competing scan numbers and `competing_references` lists other originals that could use the same scan. Unmatched pages with a nearby candidate are labelled uncertain. Unused scans with a strong match to an already paired reference become `possible_duplicate`. Order conflicts count only inversions between strong correspondences. A missing sheet can shift all later indices without creating an inversion.

The `localized_change` heuristic reduces the absolute difference grid to 70 tiles and flags a concentrated residual. This can catch an isolated mark. A rescan can scatter the residual across the page, hiding changes. On identical templates, two pages that differ only in names or numbers may be indistinguishable. For repeated forms, use a reliable external page identifier or manual inspection. Choose thresholds using examples from your own scanner and paper stock.

## Human review

The [review sheet](../scanpair/worksheet.py) stores a SHA-256 digest over the two ordered lists of filenames and binary file hashes. A changed filename, page order or file content invalidates an earlier decision. This detects drift in local inputs. It does not authenticate the reviewer or prevent someone from editing a sheet.

For example, a two-page original is rescanned as page 2, page 1, page 1 again. A reviewer inspects both copies and prefers the last. In the generated sheet keep the original `version` and `inputs` fields. Edit the other two arrays as follows.

```json
{
  "pages": [
    {"reference": 1, "scan": 3, "rotate_ccw": 0, "verified": true},
    {"reference": 2, "scan": 1, "rotate_ccw": 0, "verified": true}
  ],
  "exclude": [{"scan": 2, "reason": "extra copy"}]
}
```

The [end-to-end test](../tests/test_worksheet.py) runs this example, then replaces the first scan to check that an old approval fails. A plan covers all original pages exactly once, with each scan assigned or explicitly excluded. The only allowed rotations are 0°, 90°, 180° and 270° counterclockwise. Scans declared unreadable can only be excluded. For deskewing or image changes, use the original image editor and repeat the comparison.

## Synthetic experiment

```bash
python -m scanpair.benchmark --start 1300
```

[Raw results](synthetic-results.json) · [Generator](../scanpair/fixtures.py) · [Calculation](../scanpair/benchmark.py)

Python 3.12 and Pillow 13.0.0 generated 12 synthetic forms with seeds 1300–1311, with headings, rectangles and simulated text. Every trial reverses the order of the candidate packet. The benchmark counts correct *pairings* by known source index even if the packet requires reordering. Unrelated replacements use seeds 1400–1411. Every trial reuses the 12 references so the individual conditions are dependent.

| Perturbation | Layout matches | Correct original content | Local changes flagged |
|---|---:|---:|---:|
| Downscale, blur, JPEG quality 70 | 12 | 12 | 0 |
| Quarter turn | 12 | 12 | 0 |
| Half turn | 12 | 12 | 0 |
| Added margins | 12 | 12 | 0 |
| Contrast reduced to 52% | 12 | 12 | 0 |
| 3° skew | 12 | 12 | 0 |
| Unrelated layouts | 0 | 0 | 0 |
| Header text replaced | 6 | 0 | 6 |
| Header replaced, then downscaled and JPEG-compressed | 12 | 0 | 0 |

The last two rows are counterexamples to using layout similarity as proof of identical content. Synthetic bars, known fonts and regular spacing simplify the task. Handwriting, camera perspective, shadows, stamps, folded pages and real scanning hardware are outside the evidence. Different Pillow versions can change rasterization.
