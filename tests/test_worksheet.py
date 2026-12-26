import copy
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from scanpair import PacketError, compare, read_packet
from scanpair.cli import main
from scanpair.fixtures import page
from scanpair.worksheet import read_sheet, review_plan, worksheet


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.first, self.second = root / "a", root / "b"
        self.first.mkdir()
        self.second.mkdir()
        self.path = root / "review.json"
        for i in (1, 2):
            page(i).save(self.first / f"r{i}.png")
            page(i).save(self.second / f"s{3 - i}.png")
        page(1).save(self.second / "s3.png")

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_explicit_review_and_stale_sheet(self):
        args = [self.first, self.second]
        self.assertEqual(self.run_cli("check", *args, "--sheet", self.path)[0], 1)
        data = read_sheet(self.path)
        self.assertEqual(self.run_cli("plan", *args, self.path)[0], 2)
        for row, chosen in zip(data["pages"], [3, 1], strict=True):
            row.update(verified=True, scan=chosen)
        data["exclude"] = [{"scan": 2, "reason": "extra copy"}]
        self.path.write_text(json.dumps(data))
        code, output, err = self.run_cli("plan", *args, self.path)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([r["scan"] for r in json.loads(output)["ordered"]], ["s3.png", "s1.png"])
        page(5).save(self.second / "s1.png")
        code, _, err = self.run_cli("plan", *args, self.path)
        self.assertEqual(code, 2)
        self.assertIn("Files changed", err)

    def test_no_double_use_missing_or_implicit_consent(self):
        a, b = read_packet(self.first), read_packet(self.second)
        data = worksheet(compare(a, b), a, b)
        for row in data["pages"]:
            row["verified"] = True
        data["exclude"][0]["reason"] = "duplicate"
        review_plan(data, a, b)
        for change in (
            lambda d: d["pages"][0].update(scan=1),
            lambda d: d["pages"][0].update(verified=1),
            lambda d: d["pages"][0].update(scan=True),
            lambda d: d["pages"][1].update(rotate_ccw=45),
            lambda d: d["exclude"].clear(),
            lambda d: d["pages"].reverse(),
            lambda d: d["exclude"][0].update(reason=" "),
            lambda d: d["pages"].pop(),
            lambda d: d.update(version=True),
            lambda d: d.update(pages=["x", None]),
        ):
            broken = copy.deepcopy(data)
            change(broken)
            with self.assertRaises(PacketError):
                review_plan(broken, a, b)

    def test_oversized_integer_is_a_controlled_cli_error(self):
        self.path.write_text('{"version":' + "9" * 5000 + "}")
        code, output, err = self.run_cli("plan", self.first, self.second, self.path)
        self.assertEqual((code, output), (2, ""))
        self.assertIn("scanpair:", err)

    def test_reject_duplicate_json_keys_and_avoid_overwrite(self):
        self.path.write_text('{"version":1,"version":2}')
        with self.assertRaisesRegex(PacketError, "Duplicate"):
            read_sheet(self.path)
        self.assertEqual(self.run_cli("check", self.first, self.second, "--sheet", self.path)[0], 2)
        self.assertEqual(self.path.read_text(), '{"version":1,"version":2}')
