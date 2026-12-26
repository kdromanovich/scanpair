from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import Report, compare
from .fixtures import fixture
from .images import PacketError, read_packet
from .review import draw_map
from .worksheet import read_sheet, review_plan, worksheet


def table(report: Report) -> str:
    decision = "REVIEW" if report.review else "ALIGNED"
    lines = [
        f"{decision}   {len(report.references)} references / {len(report.scans)} scans",
        " Ref  Scan    Score  Rotate CCW   Finding",
    ]
    for row in report.findings:
        score = f"{row.score:.3f}" if row.score is not None else "-"
        angle = f"{row.rotate_ccw} deg" if row.rotate_ccw else "-"
        flag = row.status
        if row.alternatives:
            kind = "scan" if row.reference else "ref"
            flag += "   " + kind + " " + ",".join(str(n) for n in row.alternatives)
        if row.competing_references:
            flag += "   competing ref " + ",".join(map(str, row.competing_references))
        lines.append(
            f"{row.reference or '-':>4}  {row.scan or '-':>4}    {score:>5}  {angle:>10}   {flag}"
        )
    for earlier, later in report.inversions:
        lines.append(f"Order conflict: reference {later} occurs before {earlier}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scanpair", description="Check page correspondence between two image directories."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Evaluate synthetic pages. No inputs are required.")
    demo.add_argument("--save", type=Path, help="Save synthetic documents in a new directory")
    check = commands.add_parser("check", help="Compare a reference with a rescan")
    check.add_argument("reference", type=Path)
    check.add_argument("scan", type=Path)
    check.add_argument(
        "--sheet", type=Path, help="Create a new JSON review sheet outside the input folders"
    )
    plan = commands.add_parser("plan", help="Validate a reviewed sheet and print the page order")
    plan.add_argument("reference", type=Path)
    plan.add_argument("scan", type=Path)
    plan.add_argument("sheet", type=Path)
    check.add_argument("--floor", type=float, default=0.72)
    check.add_argument("--margin", type=float, default=0.04)
    for cmd in (check, demo):
        cmd.add_argument("--json", action="store_true")
        cmd.add_argument("--map", type=Path, help="Save a new PNG with normalized ink maps")
    args = parser.parse_args(argv)
    try:
        with TemporaryDirectory() as tmp:
            demo_mode = args.command == "demo"
            if demo_mode:
                if args.save is not None:
                    # Claim the root before creating either synthetic packet.
                    args.save.mkdir(parents=True, exist_ok=False)
                left, right = fixture(args.save or Path(tmp))
            else:
                left, right = args.reference, args.scan
            refs, scans = read_packet(left), read_packet(right)
            if args.command == "plan":
                reviewed = review_plan(read_sheet(args.sheet), refs, scans)
                print(json.dumps(reviewed, indent=2))
                return 0
            report = (
                compare(refs, scans)
                if demo_mode
                else compare(refs, scans, floor=args.floor, margin=args.margin)
            )
            out_sheet = None if demo_mode else args.sheet
            outputs = [p.resolve() for p in (args.map, out_sheet) if p]
            if len(set(outputs)) != len(outputs) or any(p.exists() for p in outputs):
                raise PacketError("Choose a separate unused path for each output")
            if any(base.resolve() in p.parents for base in (left, right) for p in outputs):
                raise PacketError("Keep outputs outside the input directories")
            if out_sheet and out_sheet.suffix.lower() != ".json":
                raise PacketError("The review sheet must have a .json extension")
            if args.map:
                draw_map(report, refs, scans, args.map)
            if out_sheet:
                with out_sheet.open("x", encoding="utf-8") as f:
                    json.dump(worksheet(report, refs, scans), f, indent=2)
                    f.write("\n")
        print(json.dumps(report.to_dict(), indent=2) if args.json else table(report))
        return int(report.review and args.command == "check")
    except (PacketError, OSError) as exc:
        print(f"scanpair: {exc}", file=sys.stderr)
        return 2
