"""Unit tests for scripts/brand_watermark.py (stdlib only; ffmpeg optional)."""
import hashlib
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
spec = importlib.util.spec_from_file_location("brand_watermark", SCRIPTS / "brand_watermark.py")
bw = importlib.util.module_from_spec(spec)
sys.modules["brand_watermark"] = bw
spec.loader.exec_module(bw)

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class FilterTests(unittest.TestCase):
    def test_default_text_is_subtle_bottom_right(self):
        vf = bw.drawtext_filter(bw.DEFAULT_TEXT, 1920, 1080, "/f.ttf")
        self.assertIn("text='agent-video-kit · leolabs.me'", vf)
        self.assertIn("x=w-tw-32", vf)
        self.assertIn("y=h-th-32", vf)
        self.assertIn("fontcolor=white@0.55", vf)
        self.assertIn("fontsize=24", vf)

    def test_portrait_scales_with_short_side(self):
        self.assertEqual(bw.layout(1080, 1920)["fontsize"], bw.layout(1920, 1080)["fontsize"])

    def test_positions(self):
        self.assertEqual(bw.position_expr("top-left"), ("{m}", "{m}"))
        self.assertEqual(bw.position_expr("bottom-left"), ("{m}", "h-th-{m}"))
        with self.assertRaises(ValueError):
            bw.position_expr("middle")

    def test_escaping(self):
        self.assertEqual(bw.escape_drawtext("a:b'c%d"), "a\\:b\\'c\\%d")
        self.assertEqual(bw.escape_drawtext("x\ny".replace("\\n", "\n")), "x y")

    def test_bad_opacity_and_empty_text(self):
        with self.assertRaises(ValueError):
            bw.drawtext_filter("x", 1280, 720, opacity=0)
        with self.assertRaises(ValueError):
            bw.drawtext_filter("  ", 1280, 720)

    def test_explicit_missing_font_errors(self):
        with self.assertRaises(RuntimeError):
            bw.resolve_font("/definitely/missing/font.ttf")

    def test_audio_is_copied(self):
        cmd = bw.watermark_command(Path("a.mp4"), Path("b.mp4"), "drawtext=x", True)
        self.assertIn("copy", cmd[cmd.index("-c:a") + 1])
        self.assertNotIn("-c:a", bw.watermark_command(Path("a.mp4"), Path("b.mp4"), "drawtext=x", False))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.src = cls.dir / "src.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cls.src)],
                       check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "brand_watermark.py"), *args],
                              capture_output=True, text=True)

    def test_watermark_renders_and_changes_pixels(self):
        out = self.dir / "signed.mp4"
        r = self.cli(str(self.src), "-o", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.is_file())
        info = bw.probe(out)
        self.assertEqual((info["width"], info["height"]), (640, 360))
        self.assertTrue(info["has_audio"])
        self.assertNotEqual(sha(out), sha(self.src))
        # Corner region should differ from the source; top-left should stay close.
        def crop(p, xy):
            return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(p),
                                   "-frames:v", "1", "-vf", f"crop=220:40:{xy}", "-f", "rawvideo", "-"],
                                  capture_output=True).stdout
        self.assertNotEqual(crop(self.src, "420:320"), crop(out, "420:320"))

    def test_no_watermark_copies_bytes(self):
        out = self.dir / "plain.mp4"
        r = self.cli(str(self.src), "-o", str(out), "--no-watermark")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sha(out), sha(self.src))

    def test_refuses_overwrite_input_and_existing(self):
        r = self.cli(str(self.src), "-o", str(self.src))
        self.assertEqual(r.returncode, 2)
        out = self.dir / "exists.mp4"
        out.write_bytes(b"x")
        self.assertEqual(self.cli(str(self.src), "-o", str(out)).returncode, 2)
        self.assertEqual(self.cli(str(self.src), "-o", str(out), "--force", "--dry-run").returncode, 0)

    def test_dry_run_writes_nothing(self):
        out = self.dir / "dry.mp4"
        r = self.cli(str(self.src), "-o", str(out), "--dry-run", "--watermark-text", "custom: brand")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(out.exists())
        self.assertIn("custom: brand", r.stdout)


if __name__ == "__main__":
    unittest.main()
