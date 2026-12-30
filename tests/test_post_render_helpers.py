"""Unit tests for the v0.3.0 post-render helpers (stdlib only; ffmpeg optional)."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


canvas_format = load("canvas_format")
normalize_loudness = load("normalize_loudness")
qa_receipt = load("qa_receipt")
package_release = load("package_release")

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


class CanvasFormatTests(unittest.TestCase):
    def test_default_is_portrait(self):
        self.assertEqual(canvas_format.effective_canvas({}),
                         {"width": 1080, "height": 1920, "fps": 30, "source": "default"})

    def test_aliases(self):
        for alias in ("landscape", "16:9", "Horizontal"):
            self.assertEqual(canvas_format.normalize_format(alias), "landscape")
        for alias in ("portrait", "9:16", "vertical"):
            self.assertEqual(canvas_format.normalize_format(alias), "portrait")
        with self.assertRaises(ValueError):
            canvas_format.normalize_format("4:3")

    def test_apply_landscape_preserves_other_fields(self):
        script = {"title": "t", "slides": [{"type": "text"}], "brand": {"a": 1}}
        out, notes = canvas_format.apply_format(script, "16:9")
        self.assertEqual((out["width"], out["height"], out["fps"]), (1920, 1080, 30))
        self.assertEqual(out["slides"], script["slides"])
        self.assertEqual(out["title"], "t")
        self.assertNotIn("width", script)  # input not mutated
        self.assertTrue(notes)

    def test_shorts_preset_switches_to_mid_for_landscape(self):
        out, notes = canvas_format.apply_format({"preset": "shorts"}, "landscape")
        self.assertEqual(out["preset"], "mid")
        self.assertEqual(canvas_format.effective_canvas(out)["width"], 1920)
        back, _ = canvas_format.apply_format(out, "portrait")
        self.assertEqual(back["preset"], "shorts")
        self.assertEqual(canvas_format.effective_canvas(back)["height"], 1920)

    def test_cli_apply_and_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "script.json"
            path.write_text(json.dumps({"title": "x", "slides": []}))
            cli = [sys.executable, str(SCRIPTS / "canvas_format.py"), "apply", tmp, "--format", "landscape"]
            self.assertEqual(run(cli + ["--dry-run"]).returncode, 0)
            self.assertNotIn("width", json.loads(path.read_text()))
            self.assertEqual(run(cli).returncode, 0)
            data = json.loads(path.read_text())
            self.assertEqual((data["width"], data["height"]), (1920, 1080))
            bad = run([sys.executable, str(SCRIPTS / "canvas_format.py"), "apply", tmp, "--format", "wide"])
            self.assertEqual(bad.returncode, 2)


class LoudnessHelperTests(unittest.TestCase):
    def test_parse_loudnorm_json(self):
        stderr = 'noise\n{\n\t"input_i" : "-20.10",\n\t"input_tp" : "-3.0"\n}\n'
        self.assertEqual(normalize_loudness.parse_loudnorm_json(stderr)["input_i"], "-20.10")
        with self.assertRaises(RuntimeError):
            normalize_loudness.parse_loudnorm_json("no json here")

    def test_pass2_filter_uses_measurements_and_falls_back_when_silent(self):
        first = {"_raw": {"input_i": "-20.1", "input_tp": "-3.0", "input_lra": "2.0",
                          "input_thresh": "-30.0", "target_offset": "0.1"}}
        f = normalize_loudness.pass2_filter(first, -14.0, -1.5, 11.0)
        self.assertIn("linear=true", f)
        self.assertIn("measured_I=-20.1", f)
        silent = {"_raw": {"input_i": "-inf", "input_tp": "-inf", "input_lra": "0.0",
                           "input_thresh": "-inf", "target_offset": "inf"}}
        self.assertNotIn("measured_", normalize_loudness.pass2_filter(silent, -14.0, -1.5, 11.0))

    def test_output_layout_caps_sample_rate_and_channels(self):
        self.assertEqual(normalize_loudness.output_layout({"sample_rate": 192000, "channels": 2}), (48000, 2))
        self.assertEqual(normalize_loudness.output_layout({"sample_rate": 22050, "channels": 1}), (22050, 1))
        self.assertEqual(normalize_loudness.output_layout({"sample_rate": 48000, "channels": 6}), (48000, 2))

    def test_defaults_match_release_gate(self):
        self.assertEqual(normalize_loudness.DEFAULT_LUFS, -14.0)
        self.assertEqual(normalize_loudness.DEFAULT_TP, -1.5)


class QaReceiptLogicTests(unittest.TestCase):
    def test_timestamps_and_grid(self):
        ts = qa_receipt.frame_timestamps(12.0, 4)
        self.assertEqual(ts, [1.5, 4.5, 7.5, 10.5])
        self.assertEqual(qa_receipt.grid_shape(12, None), (4, 3))
        self.assertEqual(qa_receipt.grid_shape(16, 4), (4, 4))
        self.assertEqual(qa_receipt.grid_shape(5, 4), (4, 2))
        self.assertEqual(qa_receipt.grid_shape(2, 8), (2, 1))

    def test_aspect_and_expect(self):
        self.assertEqual(qa_receipt.aspect_name(1920, 1080), "landscape")
        self.assertEqual(qa_receipt.aspect_name(1080, 1920), "portrait")
        self.assertEqual(qa_receipt.aspect_name(1000, 1000), "square")
        self.assertEqual(qa_receipt.normalize_expect("16:9"), "landscape")
        with self.assertRaises(ValueError):
            qa_receipt.normalize_expect("4:3")

    def _media(self, **kw):
        base = {"duration_s": 10.0, "width": 1920, "height": 1080, "fps": 30.0, "has_audio": True,
                "audio": {"codec": "aac", "sample_rate": 48000, "layout": "stereo"}}
        base.update(kw)
        return base

    def test_loudness_requires_both_finite_measurements_within_release_limits(self):
        for lufs, peak in [(-15, -1.5), (-13, -1.5), (-15.01, -2), (-12.99, -2),
                           (-14, -1.49), (-14, None), (-14, float("-inf")),
                           (float("nan"), -2), (-14, "-2")]:
            with self.subTest(lufs=lufs, peak=peak):
                loud = dict(measured=True, integrated_lufs=lufs, true_peak_dbtp=peak)
                checks = qa_receipt.evaluate(self._media(), loud, [], [], None, 30)
                expected = "pass" if lufs in (-15, -13) else "warn"
                self.assertEqual(qa_receipt.overall_status(checks), expected)

    def test_evaluate_pass_warn_fail(self):
        loud = {"measured": True, "integrated_lufs": -14.2, "true_peak_dbtp": -1.8}
        checks = qa_receipt.evaluate(self._media(), loud, [], [], "landscape", 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "pass")
        quiet = {"measured": True, "integrated_lufs": -21.0, "true_peak_dbtp": -1.8}
        checks = qa_receipt.evaluate(self._media(), quiet, [], [], "landscape", 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "warn")
        checks = qa_receipt.evaluate(self._media(has_audio=False, audio=None), None, [], [], None, 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "warn")
        checks = qa_receipt.evaluate(self._media(width=1080, height=1920), loud, [], [], "landscape", 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "fail")
        checks = qa_receipt.evaluate(self._media(duration_s=0.0), loud, [], [], None, 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "fail")
        black = [{"start_s": 1.0, "end_s": 2.0, "duration_s": 1.0}]
        checks = qa_receipt.evaluate(self._media(), loud, black, [1.5], None, 30.0)
        self.assertEqual(qa_receipt.overall_status(checks), "warn")


def make_video(path, size="1920x1080", audio=True, black=False, volume=None):
    src = f"color=c=black:s={size}:r=30:d=3" if black else f"testsrc2=s={size}:r=30:d=3"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=f=440:r=48000:d=3"]
        if volume is not None:
            cmd += ["-af", f"volume={volume}dB"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd += [str(path)]
    res = run(cmd)
    assert res.returncode == 0, res.stderr


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe required")
class MediaIntegrationTests(unittest.TestCase):
    def test_incomplete_contact_sheet_cannot_claim_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "short.mp4"
            make_video(video, size="320x180")
            with self.assertRaisesRegex(RuntimeError, "frame"):
                qa_receipt.build_contact_sheet(video, [0.5, 99.0, 2.0], root / "sheet.png", 3)

    def test_bundle_rejects_stale_pass_for_quiet_audio_and_changed_sheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video, cover = root / "quiet.mp4", root / "cover.png"
            make_video(video, size="320x180", volume=-24)
            qa = qa_receipt.build_receipt(video, root, frames=2)
            sheet = root / "contact-sheet.png"
            shutil.copyfile(sheet, cover)
            qa["status"] = "pass"
            qa["loudness"].update(integrated_lufs=-14, true_peak_dbtp=-2)
            for check in qa["checks"]:
                check["status"] = "pass"
            receipt = root / "RECEIPT.json"
            receipt.write_text(json.dumps(qa))
            args = (video, cover, "Test", "Desc", "Info", root / "bundle", receipt)
            with self.assertRaisesRegex(RuntimeError, "loudness"):
                package_release.build_bundle(*args)
            self.assertFalse((root / "bundle" / "04-video.mp4").exists())
            failed = package_release.build_bundle(*args, allow_qa_fail=True)
            self.assertEqual(failed["status"], "fail")
            self.assertLess(failed["qa"]["loudness"]["integrated_lufs"], -15)
            sheet.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "contact.sheet"):
                package_release.build_bundle(*args, allow_qa_fail=True, force=True)

    def test_landscape_convert_loudness_qa_and_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            portrait = root / "portrait.mp4"
            make_video(portrait, "1080x1920", volume=-25)
            land = root / "land.mp4"
            res = run([sys.executable, str(SCRIPTS / "canvas_format.py"), "convert", str(portrait),
                       "-o", str(land)])
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(canvas_format.probe_video(land)["width"], 1920)
            self.assertEqual(canvas_format.probe_video(land)["height"], 1080)

            norm = root / "norm.mp4"
            res = run([sys.executable, str(SCRIPTS / "normalize_loudness.py"), str(land), "-o", str(norm)])
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            loud = json.loads(res.stdout)
            self.assertTrue(loud["within_target"])
            self.assertAlmostEqual(loud["after"]["integrated_lufs"], -14.0, delta=1.0)
            self.assertLessEqual(loud["after"]["true_peak_dbtp"], -1.5)
            self.assertEqual(loud["output_audio"]["sample_rate"], 48000)
            same = run([sys.executable, str(SCRIPTS / "normalize_loudness.py"), str(land), "-o", str(land)])
            self.assertEqual(same.returncode, 2)

            qa_dir = root / "qa"
            res = run([sys.executable, str(SCRIPTS / "qa_receipt.py"), str(norm), "--out-dir", str(qa_dir),
                       "--expect", "landscape", "--frames", "6"])
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            receipt = json.loads((qa_dir / "RECEIPT.json").read_text())
            self.assertEqual(receipt["schema"], "agent_video_kit.qa_receipt.v1")
            self.assertEqual(receipt["status"], "pass")
            self.assertEqual(receipt["video"]["sha256"], qa_receipt.sha256_file(norm))
            self.assertEqual(receipt["visual_qa"]["contact_sheet"]["frames"], 6)
            self.assertTrue((qa_dir / "contact-sheet.png").stat().st_size > 0)
            self.assertFalse(receipt["published"])

            cover = root / "cover.png"
            self.assertEqual(run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=navy:s=1280x720",
                                  "-frames:v", "1", str(cover)]).returncode, 0)
            bundle = root / "release"
            cmd = [sys.executable, str(SCRIPTS / "package_release.py"), "--video", str(norm),
                   "--cover", str(cover), "--title", "Title", "--description", "Desc",
                   "--pinned-comment", "Pinned", "--out-dir", str(bundle),
                   "--qa-receipt", str(qa_dir / "RECEIPT.json")]
            res = run(cmd)
            self.assertEqual(res.returncode, 0, res.stderr)
            names = sorted(p.name for p in bundle.iterdir())
            self.assertEqual(names, sorted(["00-cover.png", "01-title.txt", "02-description.txt",
                                            "03-pinned-comment.txt", "04-video.mp4", "RECEIPT.json",
                                            "contact-sheet.png"]))
            self.assertEqual((bundle / "01-title.txt").read_text(), "Title\n")
            manifest = json.loads((bundle / "RECEIPT.json").read_text())
            self.assertEqual(manifest["schema"], "agent_video_kit.release_bundle.v1")
            self.assertTrue(manifest["video"]["matches_qa_receipt"])
            self.assertEqual(qa_receipt.sha256_file(bundle / "04-video.mp4"), receipt["video"]["sha256"])
            for entry in manifest["files"]:
                self.assertEqual(entry["sha256"], qa_receipt.sha256_file(bundle / entry["file"]))
            # Refuses to overwrite without --force; refuses a receipt for another video.
            self.assertEqual(run(cmd).returncode, 2)
            other = list(cmd)
            other[other.index("--video") + 1] = str(land)
            other[other.index("--out-dir") + 1] = str(root / "release2")
            res = run(other)
            self.assertEqual(res.returncode, 2)
            self.assertIn("SHA-256 mismatch", res.stderr)

    def test_qa_flags_portrait_when_landscape_expected_black_and_no_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            portrait = root / "p.mp4"
            make_video(portrait, "1080x1920")
            res = run([sys.executable, str(SCRIPTS / "qa_receipt.py"), str(portrait),
                       "--out-dir", str(root / "qa1"), "--expect", "landscape"])
            self.assertEqual(res.returncode, 1)
            self.assertEqual(json.loads((root / "qa1" / "RECEIPT.json").read_text())["status"], "fail")

            black = root / "b.mp4"
            make_video(black, black=True)
            res = run([sys.executable, str(SCRIPTS / "qa_receipt.py"), str(black), "--out-dir", str(root / "qa2")])
            self.assertEqual(res.returncode, 0, res.stderr)
            checks = {c["id"]: c["status"] for c in json.loads((root / "qa2" / "RECEIPT.json").read_text())["checks"]}
            self.assertEqual(checks["black_frames"], "warn")

            dark = root / "d.mp4"
            make_video(dark, size="1920x1080")
            run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x0b0b0f:s=1920x1080:r=30:d=3",
                 "-f", "lavfi", "-i", "sine=f=440:r=48000:d=3", "-vf",
                 "drawtext=text='Dark theme title':fontsize=72:fontcolor=white:x=(w-tw)/2:y=(h-th)/2",
                 "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dark)])
            res = run([sys.executable, str(SCRIPTS / "qa_receipt.py"), str(dark), "--out-dir", str(root / "qa4")])
            self.assertEqual(res.returncode, 0, res.stderr)
            checks = {c["id"]: c["status"] for c in json.loads((root / "qa4" / "RECEIPT.json").read_text())["checks"]}
            self.assertEqual(checks["black_frames"], "pass")

            silent = root / "s.mp4"
            make_video(silent, audio=False)
            res = run([sys.executable, str(SCRIPTS / "qa_receipt.py"), str(silent), "--out-dir", str(root / "qa3")])
            self.assertEqual(res.returncode, 0, res.stderr)
            checks = {c["id"]: c["status"] for c in json.loads((root / "qa3" / "RECEIPT.json").read_text())["checks"]}
            self.assertEqual(checks["audio"], "warn")
            self.assertEqual(checks["loudness"], "skip")

            bundle = run([sys.executable, str(SCRIPTS / "package_release.py"), "--video", str(portrait),
                          "--cover", str(root / "missing.png"), "--title", "t", "--out-dir", str(root / "r")])
            self.assertEqual(bundle.returncode, 2)


if __name__ == "__main__":
    unittest.main()
