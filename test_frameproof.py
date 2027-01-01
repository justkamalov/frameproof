"""Run with python -B -m unittest -v from a writable checkout."""

import array
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import frameproof as fp


SCRIPT = Path(fp.__file__).resolve()
REGION = "64,1000,592,168"
TRIM = ("--start", "12", "--frames", "48")


def cli(*args, code=0):
    result = subprocess.run([sys.executable, "-I", "-B", "-S", str(SCRIPT), *map(str, args)],
                            capture_output=True, text=True, timeout=80)
    if result.returncode != code:
        raise AssertionError(f"CLI exited {result.returncode}, expected {code}. {result.stderr}")
    if code == 2:
        if result.stdout or "Traceback" in result.stderr:
            raise AssertionError("Unexpected diagnostic output")
        return result.stderr
    return json.loads(result.stdout)


class Rules(unittest.TestCase):
    clip = fp.Clip(180, 320, 24, fp.Fraction(24), 0, 0)

    def test_ranges(self):
        self.assertEqual(fp.window(self.clip, 16, None), 8)
        for start, count in ((-1, 1), (0, 0), (24, None), (0, 25)):
            with self.assertRaises(fp.Error):
                fp.window(self.clip, start, count)

    def test_geometry(self):
        self.assertEqual(fp.rectangle("0,0,180,320", self.clip), (0, 0, 180, 320))
        for value in ("1,0,32,32", "0,0,3,2", "0,0,180,322", "0,0,20,17", "abcd", ""):
            with self.assertRaises(fp.Error):
                fp.rectangle(value, self.clip)

    def test_paths(self):
        for path in ("../out.mp4", "a.mov", "//host/item.mp4", "file:test.mp4",
                     "https://example.invalid/video.mp4", "pipe:0", ""):
            with self.assertRaises(fp.Error):
                fp.local_path(path, new=True)

    def test_tool_lookup_excludes_working_directory(self):
        with patch.dict(os.environ, {"PATH": os.pathsep.join((".", str(Path.cwd())))}):
            with self.assertRaises(fp.Error):
                fp.executable("ffmpeg")

    def test_no_pass_for_missing_frames(self):
        with patch.object(fp, "run", return_value=b"n:1 Y:1.0 All:1.0\n"):
            with self.assertRaises(fp.Error):
                fp.compare(Path("a.mp4"), Path("b.mp4"), 0, 2, (0, 0, 20, 20), 0.9)

    def test_boundary_rejects_nonfinite_threshold(self):
        for threshold in (float("nan"), float("inf"), 0, 1.1):
            with self.assertRaises(fp.Error):
                fp.check(Path("a.mp4"), Path("b.mp4"), 0, 1, [REGION], threshold)

    def test_no_replace_even_at_commit(self):
        with TemporaryDirectory(dir=Path.cwd()) as scratch:
            staged, final = Path(scratch) / "a.mp4", Path(scratch) / "b.mp4"
            staged.write_bytes(b"new")
            final.write_bytes(b"old")
            with self.assertRaises(FileExistsError):
                fp.commit_new_file(staged, final)
            self.assertEqual(final.read_bytes(), b"old")


class Workflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory(dir=Path.cwd())
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.folder = cls.root / "demo"
        cls.result = cli("demo", cls.folder)
        cls.source = cls.folder / "source.mp4"
        cls.clear = cls.folder / "clear.mp4"
        cls.covered = cls.folder / "covered.mp4"

    def test_demo_verdicts_and_repeat(self):
        self.assertEqual(self.result["clear"]["status"], "pass")
        self.assertEqual(self.result["covered"]["regions"][0]["below_threshold"], 48)
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        self.assertEqual(set(before), {"source.mp4", "clear.mp4", "covered.mp4"})
        cli("demo", self.folder, code=2)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})

    def test_check_exit_and_multiple_regions(self):
        report = cli("check", self.source, self.covered, *TRIM, "--protect", REGION,
                     "--protect", "128,320,448,448", code=1)
        self.assertEqual([r["below_threshold"] for r in report["regions"]], [48, 0])
        self.assertNotIn(self.source.name, json.dumps(report))

    def test_single_frame_obstruction(self):
        flash = self.root / "flash.mp4"
        fp.run("ffmpeg", [*fp.media_input(self.source), "-vf",
                          "drawbox=64:1000:592:168:color=0xFFFFFF:t=fill:enable='eq(n,17)'",
                          "-c:a", "copy", *fp.output_args(flash)])
        report = cli("check", self.source, flash, "--protect", REGION, code=1)
        self.assertEqual(report["regions"][0]["below_threshold"], 1)
        self.assertEqual(report["regions"][0]["worst_frame"], 17)

    def test_edit_removes_tags_preserves_tone(self):
        tagged = self.root / "tagged.mp4"
        fp.run("ffmpeg", [*fp.media_input(self.source), "-c", "copy",
                          "-metadata", "title=demo-marker", "-metadata", "artist=demo-marker",
                          "-metadata", "creation_time=2001-02-03T00:00:00Z",
                          "-metadata:s:a:0", "handler_name=demo-marker", str(tagged)])
        before = tagged.read_bytes()
        out = self.root / "edit with spaces.mp4"
        info = cli("edit", tagged, out, *TRIM, "--mark", "64,296,592,592",
                   "--color", "FFFFFF", "--stroke", "6")
        self.assertEqual((info["frames"], info["audio_channels"]), (48, 1))
        tags = fp.run("ffprobe", ["-show_entries", "stream_tags:format_tags", *fp.media_input(out)])
        self.assertNotIn(b"demo-marker", tags)
        self.assertNotIn(b"2001-02-03", tags)
        pcm = array.array("h")
        pcm.frombytes(fp.run("ffmpeg", [*fp.media_input(out), "-vn", "-f", "s16le", "-"]))
        if sys.byteorder != "little":
            pcm.byteswap()
        crossings = sum(a < 0 <= b for a, b in zip(pcm, pcm[1:]))
        self.assertLess(abs(len(pcm) - 96000), 1100)
        self.assertAlmostEqual(crossings / 2, 440, delta=3)
        self.assertEqual(cli("check", tagged, out, *TRIM, "--protect", REGION)["status"], "pass")
        cli("edit", tagged, out, code=2)
        self.assertEqual(before, tagged.read_bytes())

    def test_silent_video_and_layout_mismatch(self):
        silent = self.root / "silent.mp4"
        fp.run("ffmpeg", [*fp.media_input(self.source), "-an", "-c:v", "copy", str(silent)])
        copy = self.root / "still-silent.mp4"
        self.assertEqual(cli("edit", silent, copy, *TRIM)["audio_channels"], 0)
        self.assertIn("reason", cli("check", self.source, copy, *TRIM, "--protect", REGION, code=1))
        self.assertIn("reason", cli("check", self.source, self.clear, "--protect", REGION, code=1))

    def test_malformed_media_and_retry(self):
        invalid = self.root / "synthetic-marker.mp4"
        invalid.write_bytes(b"1234ftyp" + bytes(16))
        out = self.root / "retry.mp4"
        error = cli("edit", invalid, out, code=2)
        self.assertNotIn("synthetic-marker", error)
        self.assertNotIn(str(self.root), error)
        self.assertFalse(out.exists())
        cli("edit", self.source, out, "--mark", "0,0,16,16", "--color", "abc", code=2)
        self.assertFalse(out.exists())
        cli("edit", self.source, out, *TRIM)
        self.assertTrue(out.is_file())

    def test_reject_rotation(self):
        rotated = self.root / "rotation.mp4"
        fp.run("ffmpeg", ["-display_rotation", "90", *fp.media_input(self.source),
                          "-c", "copy", str(rotated)])
        out = self.root / "rejected.mp4"
        cli("edit", rotated, out, code=2)
        self.assertFalse(out.exists())

    def test_reject_variable_rate(self):
        vfr = self.root / "variable.mp4"
        fp.run("ffmpeg", [*fp.media_input(self.source), "-an", "-vf",
                          "select='not(eq(n,17))'", *fp.output_args(vfr)])
        out = self.root / "variable-edit.mp4"
        cli("edit", vfr, out, code=2)
        self.assertFalse(out.exists())

    def test_fractional_rate(self):
        ntsc = self.root / "fractional.mp4"
        fp.run("ffmpeg", [*fp.media_input(self.source), "-vf", "fps=30000/1001",
                          "-c:a", "copy", *fp.output_args(ntsc)])
        out = self.root / "fractional-edit.mp4"
        self.assertEqual(cli("edit", ntsc, out, *TRIM)["fps"], "30000/1001")
        self.assertEqual(cli("check", ntsc, out, *TRIM, "--protect", REGION)["status"], "pass")


if __name__ == "__main__":
    unittest.main()
