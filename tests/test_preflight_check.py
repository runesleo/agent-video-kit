"""Offline CLI regression tests for project preflight."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/preflight_check.py"


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.script = self.project / "script.json"
        self.storyboard = self.project / "motion-storyboard.json"
        self.write(slides=[{"type": "cover"}])

    def write(self, **data):
        self.script.write_text(json.dumps(data), encoding="utf-8")

    def check(self, *flags, path=None, fail=False):
        proc = subprocess.run([sys.executable, str(CLI), str(path or self.project), "--json", *flags],
                              cwd=self.project.parent, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2 if fail else 0, proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "fail" if fail else "pass")
        self.assertEqual(bool(data["errors"]), fail)
        self.assertIsInstance(data["summary"], dict)
        for issue in data["errors"] + data["warnings"]:
            for key in ("code", "path", "message", "hint"):
                self.assertTrue(issue[key])
        return data

    def test_all_examples(self):
        scripts = sorted(ROOT.glob("examples/*/script.json"))
        self.assertTrue(scripts)
        for script in scripts:
            with self.subTest(script=script):
                result = self.check(path=script)
                self.assertFalse(result["warnings"])
                self.assertEqual(result["summary"]["slides"], len(json.loads(script.read_text())["slides"]))

    def test_invalid_documents(self):
        self.script.unlink()
        self.assertEqual(self.check(fail=True)["errors"][0]["code"], "unreadable_file")
        for raw, code in [("{", "invalid_json"), ('{"slides":[NaN]}', "invalid_json"),
                          ("[]", "invalid_root"), ("null", "invalid_root"), ("{}", "invalid_list"),
                          ('{"slides":[]}', "invalid_list"), ('{"scenes":{}}', "invalid_list"),
                          ('{"slides":[false]}', "invalid_scene")]:
            with self.subTest(raw=raw):
                self.script.write_text(raw)
                self.assertEqual(self.check(fail=True)["errors"][0]["code"], code)

    def test_canvas_and_presets(self):
        for canvas in [dict(width=0, height=1920), dict(height=-1), dict(width=True, height=16),
                       dict(width=640, height=480), dict(aspectRatio="1:0"), dict(canvasFormat="wide"),
                       dict(canvas={"width": "1080", "height": 1920}), dict(resolution="1080x"),
                       dict(resolution="0x0"), dict(preset=[]), dict(fps=0),
                       dict(preset="shorts", width=1920, height=1080)]:
            with self.subTest(canvas=canvas):
                self.write(slides=[{}], **canvas)
                self.check(fail=True)
        self.write(scenes=[{}], canvas_format="horizontal", resolution="1280x720", aspect_ratio="16:9", preset="mid")
        self.assertEqual(self.check()["summary"]["scenes"], 1)

    def test_timing(self):
        self.write(slides=[dict(duration=0), dict(duration_s=-1), dict(durationInFrames=1.5),
                           dict(duration_hint_s=True), dict(durationSec="five")])
        self.assertEqual([e["code"] for e in self.check(fail=True)["errors"]], ["invalid_duration"] * 5)
        self.write(scenes=[dict(duration=2, narration="word " * 15), dict(duration=60, voice_text="你好")])
        self.assertEqual([w["code"] for w in self.check()["warnings"]], ["narration_pacing"] * 2)
        self.write(fps=60, slides=[dict(durationInFrames=60, voice_text="测试" * 12),
                                   dict(duration=1, narration="word " * 30)])
        result = self.check(fail=True)
        self.assertEqual([e["path"] for e in result["errors"]], ["slides[0]", "slides[1]"])

    def test_local_media(self):
        self.write(bgm="music.mp3", cover="cover.png", scenes=[
            dict(videoClip={"src": "clips/a.mov"}, image="photo.jpg", bgImage="sky.png"),
            dict(videoClip="https://example.invalid/a.mp4", image="gradient", cover="data:image/png;base64,abc"),
            dict(video="http://example.invalid/clip", bgImage="//example.invalid/img.png"),
        ])
        errors = self.check(path=self.script, fail=True)["errors"]
        self.assertEqual({e["path"] for e in errors}, {"bgm", "cover", "scenes[0].videoClip.src",
                                                     "scenes[0].image", "scenes[0].bgImage"})
        (self.project / "clips").mkdir()
        for name in ("music.mp3", "cover.png", "clips/a.mov", "photo.jpg", "sky.png"):
            (self.project / name).touch()
        self.check(path=self.script)
        self.check()

    def test_watermark_options(self):
        self.check("--watermark-text", "品牌", "--watermark-opacity", "1",
                   "--watermark-position", "top-left", "--watermark-backend", "overlay")
        errors = self.check("--watermark-text", " ", "--watermark-opacity", "0", "--watermark-position", "center",
                            "--watermark-backend", "other", fail=True)["errors"]
        self.assertEqual(len(errors), 4)
        for value in ("1.01", "-1", "nan", "abc"):
            self.assertEqual(self.check("--watermark-opacity", value, fail=True)["errors"][0]["code"], "invalid_opacity")

    def test_optional_storyboard(self):
        self.storyboard.write_text("{")
        self.assertEqual(self.check(fail=True)["errors"][0]["path"], "motion-storyboard.json")
        self.storyboard.write_text('{"scenes":[]}')
        self.assertEqual(len(self.check(fail=True)["errors"]), 2)
        scenes = [dict(id=str(i), duration_hint_s=4, information_purpose="Show the change",
                       visual_metaphor="Rising line", motion_grammar=["trajectory"],
                       why_motion_beats_card="Tracks change over time", three_d={"used": False})
                  for i in range(3)]
        board = dict(schema="motion-storyboard/v1", scenes=scenes)
        self.storyboard.write_text(json.dumps(board))
        self.assertEqual(self.check(path=self.script)["summary"]["storyboard_scenes"], 3)
        scenes[1].update(id="0", duration_hint_s=-1, motion_grammar=[], three_d={}, visual_metaphor="")
        self.storyboard.write_text(json.dumps(board))
        errors = self.check(fail=True)["errors"]
        self.assertEqual({e["code"] for e in errors},
                         {"duplicate_id", "invalid_duration", "invalid_motion", "invalid_3d", "missing_field"})


if __name__ == "__main__":
    unittest.main()
