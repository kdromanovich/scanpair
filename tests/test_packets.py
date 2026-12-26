import hashlib
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from scanpair import PacketError, compare, fingerprint, read_packet
from scanpair.cli import main
from scanpair.fixtures import fixture, page, rescan
from scanpair.images import Page, best_orientation


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs = [fingerprint(page(k), str(k)) for k in range(1, 5)]

    def test_order_inversions_ignore_simple_gaps(self):
        a, b, c, d = self.refs
        gap = compare(self.refs, [a, c, d])
        self.assertEqual(gap.inversions, ())
        self.assertEqual(gap.findings[1].status, "missing")
        self.assertEqual(compare(self.refs, [a, d, b, c]).inversions, ((2, 4), (3, 4)))
        self.assertFalse(compare(self.refs, self.refs).review)

    def test_duplicate_sheets_and_repeated_templates_need_review(self):
        a = self.refs[0]
        result = compare([a], [a, a])
        self.assertTrue(result.review)
        self.assertCountEqual(
            [f.status for f in result.findings], ["ambiguous", "possible_duplicate"]
        )
        mirrored = compare([a, a], [a])
        self.assertCountEqual(
            [f.status for f in mirrored.findings], ["ambiguous", "uncertain_reference"]
        )
        self.assertEqual(mirrored.inversions, ())
        chosen = next(f for f in mirrored.findings if f.status == "ambiguous")
        self.assertCountEqual([chosen.reference, *chosen.competing_references], [1, 2])

    def test_half_turn_uses_its_own_resampled_ink_mass(self):
        target = Image.new("L", (3, 3), 100)
        turned = Image.new("L", (3, 3), 99)
        dark = Image.new("L", (3, 3), 1)
        score, angle = best_orientation(
            Page("r", (target,) * 4, 0.1), Page("s", (dark, dark, turned, dark), 0.1)
        )
        self.assertEqual(angle, 180)
        self.assertAlmostEqual(score, 1 - 1 / 199)

    def test_rotate_deskew_and_crop(self):
        variants = ["quarter", "inverted", "margins", "skew"]
        samples = [fingerprint(rescan(page(i), v), v) for i, v in enumerate(variants, 1)]
        result = compare(self.refs, samples)
        self.assertEqual([f.rotate_ccw for f in result.findings], [90, 180, 0, 0])
        self.assertEqual([f.status for f in result.findings], ["match"] * 4)
        self.assertAlmostEqual(result.scan_deskew_degrees[-1], -3, delta=0.5)
        self.assertTrue(result.review)

    def test_a_concentrated_difference_can_be_more_important_than_overall_score(self):
        source = page(20)
        other = source.copy()
        ImageDraw.Draw(other).rectangle((100, 250, 160, 272), fill=0)
        report = compare([fingerprint(source, "before")], [fingerprint(other, "after")])
        self.assertEqual(report.findings[0].status, "localized_change")
        self.assertGreater(report.findings[0].score, 0.95)
        self.assertTrue(report.review)

    def test_uniform_or_transparent_sheets_are_not_matches(self):
        for image in [Image.new("L", (80, 100), v) for v in [0, 125, 255]] + [
            Image.new("RGBA", (80, 100), (0, 0, 0, 0))
        ]:
            blank = fingerprint(image, "blank")
            self.assertTrue(blank.blank)
            self.assertEqual(
                [x.status for x in compare([blank], [blank]).findings],
                ["unreadable_reference", "unreadable_scan"],
            )
        with self.assertRaises(PacketError):
            fingerprint(Image.new("L", (47, 200)), "tiny")

    def test_invalid_controls(self):
        for controls in ({"floor": 0}, {"floor": float("nan")}, {"margin": 0}, {"margin": 1}):
            with self.assertRaises(PacketError):
                compare(self.refs, self.refs, **controls)


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def test_demo_packet_has_review_evidence_and_preserves_inputs(self):
        left, right = fixture(self.root)

        def fingerprints():
            return {
                p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.glob("*/*.png")
            }

        original = fingerprints()
        path = self.root / "review.png"
        code, output, err = self.run_cli("check", left, right, "--json", "--map", path)
        self.assertEqual((code, err), (1, ""))
        result = json.loads(output)
        self.assertEqual(result["inversions"], [[2, 4]])
        self.assertEqual(len(result["findings"]), 9)
        self.assertEqual(
            [r["reference"] for r in result["findings"] if r["status"] == "missing"], [3]
        )
        self.assertEqual(result["findings"][3]["rotate_ccw"], 90)
        with Image.open(path) as rendered:
            rendered.verify()
        self.assertEqual(original, fingerprints())
        with self.assertRaises(FileExistsError):
            fixture(self.root)

    def test_demo_cannot_mix_synthetic_files_into_an_existing_folder(self):
        original = self.root / "original.png"
        page(4).save(original)
        before = original.read_bytes()
        self.assertEqual(self.run_cli("demo", "--save", self.root)[0], 2)
        self.assertEqual(list(self.root.iterdir()), [original])
        self.assertEqual(original.read_bytes(), before)
        out = self.root / "fresh"
        self.assertEqual(self.run_cli("demo", "--save", out)[0], 0)
        self.assertEqual(len(list(out.glob("*/*.png"))), 14)
        self.assertEqual(self.run_cli("demo", "--save", out)[0], 2)

    def test_grayscale_png_and_both_tiff_byte_orders_keep_their_ink(self):
        from array import array

        original = page(139)
        gray = original.convert("I").point(lambda x: x * 257).convert("I;16")
        gray.save(self.root / "a.png")
        gray.save(self.root / "b.tiff")
        data = array("H", gray.tobytes())
        data.byteswap()
        Image.frombytes("I;16B", gray.size, data.tobytes()).save(self.root / "c.tif")
        reference = fingerprint(original, "ref")
        self.assertFalse(reference.blank)
        scans = read_packet(self.root)
        self.assertEqual(len(scans), 3)
        for scan in scans:
            self.assertEqual(best_orientation(reference, scan), (1.0, 0))
            self.assertEqual(scan.ink, reference.ink)

    def test_natural_order_and_no_overwrite(self):
        for i in (2, 10, 1):
            page(i).save(self.root / f"form-{i}.png")
        existing = self.root / "form-2.png"
        original = existing.read_bytes()
        code, text, _ = self.run_cli("check", self.root, self.root, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(text)["references"], ["form-1.png", "form-2.png", "form-10.png"]
        )
        self.assertEqual(self.run_cli("check", self.root, self.root, "--map", existing)[0], 2)
        self.assertEqual(existing.read_bytes(), original)

    def test_reject_incomplete_unsupported_or_ambiguous_inputs(self):
        self.assertEqual(self.run_cli("check", self.root, self.root)[0], 2)
        bad = self.root / "bad.png"
        bad.write_bytes(b"truncated")
        self.assertEqual(self.run_cli("check", self.root, self.root)[0], 2)
        page(1).save(bad, save_all=True, append_images=[page(2)])
        with self.assertRaisesRegex(PacketError, "multi-frame"):
            read_packet(self.root)
        (self.root / "a.pdf").write_bytes(b"%PDF")
        with self.assertRaisesRegex(PacketError, "PNG"):
            read_packet(self.root)
