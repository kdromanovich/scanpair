from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .assignment import assign
from .images import LIMIT, PacketError, Page, best_orientation, localized_change


@dataclass(frozen=True)
class Finding:
    reference: int | None
    scan: int | None
    status: str
    score: float | None = None
    rotate_ccw: int | None = None
    alternatives: tuple[int, ...] = ()
    competing_references: tuple[int, ...] = ()


@dataclass(frozen=True)
class Report:
    references: tuple[str, ...]
    scans: tuple[str, ...]
    floor: float
    margin: float
    findings: tuple[Finding, ...]
    inversions: tuple[tuple[int, int], ...]
    scan_deskew_degrees: tuple[float, ...]

    @property
    def review(self) -> bool:
        return bool(
            self.inversions or any(row.status != "match" or row.rotate_ccw for row in self.findings)
        )

    def to_dict(self) -> dict[str, Any]:
        return {"decision": "review" if self.review else "aligned", **asdict(self)}


def compare(
    reference: Sequence[Page], scan: Sequence[Page], *, floor: float = 0.72, margin: float = 0.04
) -> Report:
    if not (1 <= len(reference) <= LIMIT and 1 <= len(scan) <= LIMIT):
        raise PacketError(f"Both packets must have between 1 and {LIMIT} pages")
    if not 0 < floor < 1 or not 0 < margin < 1:
        raise PacketError("floor and margin must be strictly between 0 and 1")
    table = [[best_orientation(a, b) for b in scan] for a in reference]
    scores = [[pair[0] for pair in row] for row in table]
    selected = assign(scores, floor)
    rows: list[Finding] = []
    accepted: list[tuple[int, int]] = []
    used = set(selected)
    for i, j in enumerate(selected):
        if reference[i].blank:
            rows.append(Finding(i + 1, None, "unreadable_reference"))
        elif j is None:
            candidates = tuple(k + 1 for k, x in enumerate(scores[i]) if x >= floor - margin)
            rows.append(
                Finding(
                    i + 1,
                    None,
                    "uncertain_reference" if candidates else "missing",
                    round(max(scores[i]), 4),
                    alternatives=candidates,
                )
            )
        else:
            similarity, angle = table[i][j]
            rivals = tuple(
                k + 1 for k, x in enumerate(scores[i]) if k != j and x >= similarity - margin
            )
            competitors = tuple(
                k + 1
                for k in range(len(reference))
                if k != i and scores[k][j] >= similarity - margin
            )
            status = (
                "ambiguous" if rivals or competitors or similarity - floor < margin else "match"
            )
            if status == "match":
                accepted.append((i + 1, j + 1))
                if localized_change(reference[i], scan[j], angle):
                    status = "localized_change"
            rows.append(
                Finding(i + 1, j + 1, status, round(similarity, 4), angle, rivals, competitors)
            )
    for j, page in enumerate(scan):
        if j in used:
            continue
        closest = max(range(len(reference)), key=lambda i: scores[i][j])
        high = scores[closest][j]
        if page.blank:
            rows.append(Finding(None, j + 1, "unreadable_scan"))
        elif high > floor and selected[closest] is not None:
            rows.append(
                Finding(
                    None, j + 1, "possible_duplicate", round(high, 4), alternatives=(closest + 1,)
                )
            )
        else:
            uncertain = high >= floor - margin
            rows.append(
                Finding(
                    None,
                    j + 1,
                    "uncertain_scan" if uncertain else "extra",
                    round(high, 4),
                    alternatives=(closest + 1,) if uncertain else (),
                )
            )
    # A missing page shifts later indices. Only an inversion proves an order change.
    inversions = tuple(
        (a, b) for index, (a, x) in enumerate(accepted) for b, y in accepted[index + 1 :] if x > y
    )
    return Report(
        tuple(p.label for p in reference),
        tuple(p.label for p in scan),
        floor,
        margin,
        tuple(rows),
        inversions,
        tuple(p.skew_correction for p in scan),
    )
