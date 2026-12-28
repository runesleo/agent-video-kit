"""Synthetic footage tests for interval accuracy and the actual contact sheet."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_video_kit import MediaError, contact_sheet, detect_frames, normalize
from agent_video_kit.qa import _indices, _intervals


class FrameRules(unittest.TestCase):
    def test_nine_frames_used_once(self):
        self.assertEqual(_indices(9), list(range(9)))

    def test_stratified_midpoints(self):
        self.assertEqual(_indices(90), list(range(5, 90, 10)))

    def test_short_input_does_not_pad(self):
        with self.assertRaises(MediaError):
            _indices(8)

    def test_half_open_intervals_and_eof(self):
        events = "lavfi.black_start=0\nlavfi.black_end=0.125\nlavfi.black_start=1.7"
        self.assertEqual(_intervals(events, "lavfi.black", 2, 0.1), [
            dict(start_s=0, end_s=0.125, duration_s=0.125),
            dict(start_s=1.7, end_s=2, duration_s=0.3)])

    def test_subthreshold_black_is_filtered(self):
        log = "lavfi.black_start=0.4\nlavfi.black_end=0.45"
        self.assertEqual(_intervals(log, "lavfi.black", 2, 0.1), [])

    def test_unrelated_metadata_is_ignored(self):
        self.assertEqual(_intervals("title=lavfi.black_start=0", "lavfi.black", 2, 0.1), [])

    def test_invalid_parameters(self):
        for args in (dict(black_min=0), dict(freeze_min=float("nan")), dict(black_ratio=1.2),
                     dict(noise=-1), dict(black_pixel=-0.01)):
            with self.assertRaises(ValueError):
                detect_frames("missing.mp4", **args)

    def test_invalid_tile_size(self):
        for width in (0, 300.5, 8000):
            with self.assertRaises(ValueError):
                contact_sheet("missing.mp4", "qa.png", width=width)

    def test_no_mislabeled_png(self):
        with self.assertRaises(ValueError):
            contact_sheet("missing.mp4", "qa.jpg")


class FrameMedia(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sheet = self.root / "qa sheet.png"

    def clip(self, source="testsrc2=s=160x90:r=20:d=2", *filters, ext=".mp4"):
        path = self.root / ("silent video" + ext)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source,
                        *filters, "-c:v", "libx264", "-crf", "0", "-preset", "ultrafast",
                        str(path)], check=True)
        return path

    def test_low_fps_distinct_frames_are_not_freezes(self):
        src = self.clip("testsrc2=s=160x90:r=2:d=2")
        self.assertFalse(detect_frames(src)["freeze"])

    def test_continuous_motion_clean(self):
        report = detect_frames(self.clip())
        self.assertEqual((report["black"], report["freeze"]), ([], []))

    def test_black_and_frozen_at_eof(self):
        report = detect_frames(self.clip("color=black:s=160x90:r=20:d=2"))
        self.assertEqual(report["black"], [dict(start_s=0, end_s=2, duration_s=2)])
        self.assertEqual(report["freeze"], report["black"])

    def test_dark_title_is_static_but_not_black(self):
        report = detect_frames(self.clip("color=0x0b0b0f:s=160x90:r=20:d=2"))
        self.assertFalse(report["black"])
        self.assertEqual(report["freeze"][0]["duration_s"], 2)

    def test_interior_freeze_on_nonblack_frame(self):
        src = self.clip("testsrc2=s=160x90:r=20:d=0.5[a];color=blue:s=160x90:r=20:d=0.75[b];"
                        "testsrc2=s=160x90:r=20:d=0.75[c];[a][b][c]concat=n=3:v=1:a=0",
                        "-r", "20")
        report = detect_frames(src)
        self.assertEqual(report["freeze"], [dict(start_s=0.5, end_s=1.25, duration_s=0.75)])
        self.assertEqual(report["black"], [])

    def test_multiple_black_cuts(self):
        src = self.clip("testsrc2=s=160x90:r=20:d=2", "-vf",
                        "drawbox=c=black:t=fill:enable='between(n,4,7)+between(n,20,23)'")
        report = detect_frames(src)
        self.assertEqual(report["black"], [dict(start_s=0.2, end_s=0.4, duration_s=0.2),
                                           dict(start_s=1, end_s=1.2, duration_s=0.2)])
        self.assertFalse(report["freeze"])

    def test_single_frame_flash_with_custom_threshold(self):
        src = self.clip("testsrc2=s=160x90:r=20:d=2", "-vf",
                        "drawbox=c=black:t=fill:enable='eq(n,8)'")
        self.assertFalse(detect_frames(src)["black"])
        self.assertEqual(detect_frames(src, black_min=0.05)["black"],
                         [dict(start_s=0.4, end_s=0.45, duration_s=0.05)])

    def test_trailing_freeze_exactly_at_threshold(self):
        src = self.clip("testsrc2=s=160x90:r=20:d=2", "-vf",
                        "drawbox=c=yellow:t=fill:enable='gte(n,30)'", ext=".mkv")
        self.assertEqual(detect_frames(src)["freeze"],
                         [dict(start_s=1.5, end_s=2.0, duration_s=0.5)])

    def test_missing_audio_rejected_by_master(self):
        with self.assertRaisesRegex(MediaError, "no audio"):
            normalize(self.clip(), self.root / "master.mp4")

    def test_no_video_rejected(self):
        path = self.root / "audio.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "sine=d=2", str(path)], check=True)
        with self.assertRaisesRegex(MediaError, "no video"):
            detect_frames(path)
        with self.assertRaisesRegex(MediaError, "no video"):
            contact_sheet(path, self.sheet)

    def test_short_video_keeps_previous_sheet(self):
        self.sheet.write_bytes(b"previous")
        with self.assertRaisesRegex(MediaError, "nine"):
            contact_sheet(self.clip("testsrc2=s=160x90:r=4:d=2"), self.sheet)
        self.assertEqual(self.sheet.read_bytes(), b"previous")

    def test_portrait_sheet_and_timestamps(self):
        src = self.clip("testsrc2=s=90x160:r=18:d=2")
        sheet = contact_sheet(src, self.sheet, width=180)
        self.assertEqual((sheet["width"], sheet["height"]), (544, 1042))
        self.assertEqual(len(sheet["timestamps_s"]), 9)
        for index, timestamp in zip(sheet["indices"], sheet["timestamps_s"]):
            self.assertAlmostEqual(timestamp, index / 18, places=5)
        self.assertEqual(self.sheet.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_nine_distinct_tiles_in_reading_order(self):
        src = self.clip("nullsrc=s=160x90:r=9:d=2,geq=lum='24+20*floor(N/2)':cb=128:cr=128")
        sheet = contact_sheet(src, self.sheet, width=160)
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(self.sheet),
                                          "-pix_fmt", "gray", "-f", "rawvideo", "-"])
        values = [pixels[(y * 118 + 45) * sheet["width"] + x * 162 + 80]
                  for y in range(3) for x in range(3)]
        for index, value in enumerate(values):
            self.assertAlmostEqual(value, (8 + 20 * index) * 255 / 219, delta=3)

    def test_cli_receipt_binds_sheet_and_freezes(self):
        src = self.clip("color=green:s=160x90:r=20:d=2")
        subprocess.check_output([sys.executable, "scripts/qa_receipt.py", str(src),
                                 "--frames", "9", "--out-dir", str(self.root)])
        report = json.loads((self.root / "RECEIPT.json").read_text())
        sheet = report["visual_qa"]["contact_sheet"]
        self.assertEqual((sheet["cols"], sheet["rows"]), (3, 3))
        digest = hashlib.sha256((self.root / sheet["file"]).read_bytes()).hexdigest()
        self.assertEqual(sheet["sha256"], digest)
        self.assertEqual(report["visual_qa"]["freeze_segments"][0]["duration_s"], 2)
        self.assertEqual(report["status"], "warn")
