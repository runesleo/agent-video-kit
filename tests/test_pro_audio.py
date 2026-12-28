"""Audio acceptance tests use a separate ebur128 filter on the decoded master."""
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_video_kit import MediaError, measure, normalize
from agent_video_kit.audio import _target, _within, parse_loudnorm_json, pass2_filter


class AudioRules(unittest.TestCase):
    def test_last_json_block_with_reordered_keys(self):
        log = '{"input_i": "-99"}\nother output\n{"input_tp": "-1.9", "input_i": "-14"}'
        self.assertEqual(parse_loudnorm_json(log)["input_i"], "-14")

    def test_corrupt_summary(self):
        with self.assertRaises(MediaError):
            parse_loudnorm_json('{"input_i": junk}')

    def test_missing_summary(self):
        with self.assertRaises(MediaError):
            parse_loudnorm_json("normal exit")

    def test_pass_two_uses_all_measurements(self):
        stats = dict(integrated_lufs=-30, true_peak_dbtp=-11, lra_lu=4,
                     threshold_lufs=-40, target_offset=0.2)
        filt = pass2_filter(stats, -14, -1.5, 11)
        for option in ("linear=true", "measured_I=-30", "measured_TP=-11",
                       "measured_LRA=4", "measured_thresh=-40", "offset=0.2"):
            self.assertIn(option, filt.split(":"))

    def test_nonfinite_targets(self):
        for key in range(3):
            args = [-14, -1.5, 11]
            args[key] = math.nan
            with self.assertRaises(ValueError):
                _target(*args)

    def test_impossible_targets(self):
        for args in ((-71, -1, 5), (-14, 1, 5), (-14, -1, 0)):
            with self.assertRaises(ValueError):
                _target(*args)

    def test_exact_peak_boundary(self):
        stats = dict(integrated_lufs=-14.0, true_peak_dbtp=-1.5)
        self.assertTrue(_within(stats, -14, -1.5))
        stats["true_peak_dbtp"] = -1.49
        self.assertFalse(_within(stats, -14, -1.5))

    def test_loudness_window_is_symmetric(self):
        for value, ok in ((-14.1, True), (-13.9, True), (-14.11, False), (-13.89, False)):
            self.assertEqual(_within(dict(integrated_lufs=value, true_peak_dbtp=-4),
                                     -14, -1.5), ok)

    def test_no_pass_without_a_measurement(self):
        for value in (None, math.nan):
            self.assertFalse(_within(dict(integrated_lufs=value, true_peak_dbtp=-3), -14, -1.5))
            self.assertFalse(_within(dict(integrated_lufs=-14, true_peak_dbtp=value), -14, -1.5))


class AudioMedia(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def tone(self, expression="sine=f=1000:r=48000:d=2", *args):
        path = self.root / "tone & source.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", expression,
                        *args, str(path)], check=True)
        return path

    def master(self, src, name="audio.wav", **kwargs):
        dst = self.root / name
        receipt = normalize(src, dst, **kwargs)
        target = kwargs.get("lufs", -14)
        ceiling = kwargs.get("tp", -1.5)
        stats = measure(dst)
        self.assertEqual(receipt["after"], stats)
        self.assertAlmostEqual(stats["integrated_lufs"], target, delta=0.1)
        self.assertLessEqual(stats["true_peak_dbtp"], ceiling)
        log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(dst),
                              "-map", "0:a:0", "-af", "ebur128=peak=true:framelog=verbose",
                              "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
        integrated = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])
        peak = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)[-1])
        self.assertAlmostEqual(integrated, target, delta=0.1)
        self.assertLessEqual(peak, ceiling)
        return receipt

    def test_quiet_tone_pcm(self):
        result = self.master(self.tone("sine=f=440:r=48000:d=2", "-af", "volume=-25dB"))
        self.assertLess(result["before"]["integrated_lufs"], -40)
        self.assertEqual(result["output_audio"]["codec"], "pcm_s24le")

    def test_loud_stereo_aac(self):
        result = self.master(self.tone("sine=f=800:r=44100:d=2", "-af", "volume=15dB",
                                       "-ac", "2"), "nested/stereo.m4a")
        self.assertGreater(result["before"]["integrated_lufs"], -14)
        self.assertEqual(result["output_audio"], dict(codec="aac", sample_rate=44100, channels=2))

    def test_high_rate_source_keeps_mono(self):
        report = self.master(self.tone("sine=r=96000:d=2"))
        self.assertEqual(report["output_audio"]["sample_rate"], 48000)
        self.assertEqual(report["output_audio"]["channels"], 1)

    def test_custom_targets(self):
        self.master(self.tone(), lufs=-18, tp=-3, lra=7)

    def test_transient_would_clip_with_linear_gain(self):
        src = self.tone(r"aevalsrc=0.04*sin(2*PI*440*t)+0.9*eq(n\,48000):s=48000:d=2")
        report = self.master(src, "limited.m4a")
        before = report["before"]
        self.assertGreater(before["true_peak_dbtp"] - before["integrated_lufs"] - 14, 0)
        self.assertGreater(report["after"]["true_peak_dbtp"], -6)

    def test_repeatable_measurements(self):
        src = self.tone()
        a = normalize(src, self.root / "a.wav")
        b = normalize(src, self.root / "b.wav")
        self.assertEqual(a["after"], b["after"])
        self.assertEqual((self.root / "a.wav").read_bytes(), (self.root / "b.wav").read_bytes())

    def test_silence_does_not_replace_master(self):
        src = self.tone("anullsrc=r=48000:cl=mono:d=2")
        dst = self.root / "saved.wav"
        dst.write_bytes(b"previous")
        self.assertIsNone(measure(src)["integrated_lufs"])
        with self.assertRaisesRegex(MediaError, "silence"):
            normalize(src, dst)
        self.assertEqual(dst.read_bytes(), b"previous")
        self.assertFalse(list(self.root.glob(".avk-*")))

    def test_too_short_to_measure(self):
        with self.assertRaises(MediaError):
            normalize(self.tone("sine=d=0.15"), self.root / "short.wav")

    def test_incompatible_loudness_and_peak_preserve_previous_master(self):
        dst = self.root / "existing.wav"
        dst.write_bytes(b"existing master")
        with self.assertRaisesRegex(MediaError, "encoded output outside target"):
            normalize(self.tone(), dst, lufs=-5, tp=-9)
        self.assertEqual(dst.read_bytes(), b"existing master")
        self.assertFalse(list(self.root.glob(".avk-*")))

    def test_failed_encoder_preserves_existing_file(self):
        src = self.tone()
        dst = self.root / "saved.m4a"
        dst.write_bytes(b"original")
        with self.assertRaises(MediaError):
            normalize(src, dst, bitrate="bad-rate")
        self.assertEqual(dst.read_bytes(), b"original")

    def test_input_cannot_be_overwritten_via_alias(self):
        src = self.tone()
        alias = self.root / "alias.wav"
        alias.hardlink_to(src)
        for dest in (src, alias):
            with self.assertRaises(ValueError):
                normalize(src, dest)

    def test_bad_extension(self):
        with self.assertRaises(ValueError):
            normalize(self.tone(), self.root / "audio.txt")

    def test_missing_source(self):
        with self.assertRaises(FileNotFoundError):
            measure(self.root / "absent.wav")

    def test_master_stream_copies_video(self):
        src = self.root / "source.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:d=2",
                        "-f", "lavfi", "-i", "sine=r=48000:d=2", "-c:v", "libx264",
                        "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
        self.master(src, "master.mp4")

        def packets(path):
            return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path),
                                            "-map", "0:v:0", "-c", "copy", "-f", "hash", "-"])

        self.assertEqual(packets(src), packets(self.root / "master.mp4"))

    def test_cli_measures_without_writing(self):
        src = self.tone()
        output = subprocess.check_output([sys.executable, "scripts/normalize_loudness.py",
                                          str(src), "--measure-only"])
        self.assertEqual(json.loads(output)["integrated_lufs"], measure(src)["integrated_lufs"])
        self.assertEqual(list(self.root.iterdir()), [src])
