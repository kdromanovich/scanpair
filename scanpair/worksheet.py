"""Bind a human's explicit ordering decisions to the files they inspected."""

from __future__ import annotations

import json
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

from .core import Report
from .images import PacketError, Page


def _identity(refs: Sequence[Page], scans: Sequence[Page]) -> str:
    source = [[(p.label, p.digest) for p in group] for group in (refs, scans)]
    if not all(digest for group in source for _, digest in group):
        raise PacketError("A review sheet requires file-backed inputs")
    return sha256(json.dumps(source, separators=(",", ":")).encode()).hexdigest()


def worksheet(report: Report, refs: Sequence[Page], scans: Sequence[Page]) -> dict[str, Any]:
    return {
        "version": 1,
        "inputs": _identity(refs, scans),
        "pages": [
            {
                "reference": f.reference,
                "scan": f.scan,
                "rotate_ccw": f.rotate_ccw,
                "verified": False,
            }
            for f in report.findings
            if f.reference is not None
        ],
        "exclude": [{"scan": f.scan, "reason": ""} for f in report.findings if f.reference is None],
    }


def _object(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(fields)
    if len(obj) != len(fields):
        raise PacketError("Duplicate JSON key in review sheet")
    return obj


def read_sheet(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size > 262144:
        raise PacketError("Expected a review JSON file no larger than 256 KiB")
    try:
        obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    except PacketError:
        raise
    except (ValueError, RecursionError) as err:
        raise PacketError("Invalid review JSON") from err
    if not isinstance(obj, dict):
        raise PacketError("Expected a review object")
    return obj


def _number(value: object, count: int) -> int:
    if type(value) is not int or not 1 <= value <= count:
        raise PacketError(f"Expected a page number between 1 and {count}")
    return value


def review_plan(
    sheet: dict[str, Any], refs: Sequence[Page], scans: Sequence[Page]
) -> dict[str, Any]:
    """Return a complete plan. Never move a file or infer an approval."""
    if (
        set(sheet) != {"version", "inputs", "pages", "exclude"}
        or type(sheet["version"]) is not int
        or sheet["version"] != 1
        or not isinstance(sheet["pages"], list)
        or not isinstance(sheet["exclude"], list)
    ):
        raise PacketError("Unsupported review sheet structure")
    if sheet["inputs"] != _identity(refs, scans):
        raise PacketError("Files changed. Generate a new review sheet and check the originals")
    if len(sheet["pages"]) != len(refs):
        raise PacketError("Every reference needs one decision")
    seen: set[int] = set()
    ordered = []
    for i, row in enumerate(sheet["pages"], 1):
        fields = {"reference", "scan", "rotate_ccw", "verified"}
        if not isinstance(row, dict) or set(row) != fields:
            raise PacketError(f"Invalid decision for reference {i}")
        if _number(row["reference"], len(refs)) != i or row["verified"] is not True:
            raise PacketError(f"Check and verify reference {i} in order")
        j = _number(row["scan"], len(scans))
        angle = row["rotate_ccw"]
        if type(angle) is not int or angle not in (0, 90, 180, 270):
            raise PacketError("Rotation must be 0, 90, 180 or 270 degrees")
        if refs[i - 1].blank or scans[j - 1].blank:
            raise PacketError("Replace unreadable pages before review")
        if j in seen:
            raise PacketError(f"Scan {j} appears more than once")
        seen.add(j)
        ordered.append(
            {"reference": refs[i - 1].label, "scan": scans[j - 1].label, "rotate_ccw": angle}
        )
    for row in sheet["exclude"]:
        if not isinstance(row, dict) or set(row) != {"scan", "reason"}:
            raise PacketError("Invalid exclusion")
        j = _number(row["scan"], len(scans))
        if j in seen:
            raise PacketError(f"Scan {j} appears more than once")
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise PacketError(f"Explain why scan {j} was excluded")
        seen.add(j)
    if len(seen) != len(scans):
        raise PacketError("Include or explicitly exclude every scan")
    return {"inputs": sheet["inputs"], "ordered": ordered, "excluded": sheet["exclude"]}
