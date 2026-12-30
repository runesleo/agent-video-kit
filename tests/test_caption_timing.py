import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def write_one_second(path):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        wav.writeframes(bytes(96000))


class CaptionTimingTests(unittest.TestCase):
    def test_whisper_boundary_excludes_the_next_word(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import align
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "00.wav"
            write_one_second(wav_path)
            words = [SimpleNamespace(word="甲", start=0, end=0.4),
                     SimpleNamespace(word="乙", start=0.4, end=1.0)]
            model = SimpleNamespace(transcribe=lambda *a, **kw: ([SimpleNamespace(words=words)], None))
            cues = align.captions_from_script_whisper_aligned("甲，乙", wav_path, 30, model)
            self.assertEqual([(c["from"], c["to"]) for c in cues], [(0, 12), (12, 30)])
            with self.assertRaises(ValueError):
                align.normalize_caption_segments(cues, 1, 1)

    def test_script_fps_and_frame_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            workspace = project / "workspace"
            workspace.mkdir()
            write_one_second(workspace / "00.wav")
            script = {"fps": 60, "slides": [{"voice_text": "短，第二句。"}]}
            (project / "script.json").write_text(json.dumps(script))
            for flags, frames in [([], 60), (["--fps", "24"], 24), (["--fps", "2"], 2)]:
                with self.subTest(frames=frames):
                    subprocess.run([sys.executable, str(SCRIPTS / "align.py"), tmp,
                                    "--legacy-char-ratio", *flags], check=True, capture_output=True)
                    cues = json.loads((workspace / "captions.json").read_text())["00"]
                    self.assertEqual([c["text"] for c in cues], ["短", "第二句"])
                    self.assertEqual(cues[-1]["to"], frames)
                    self.assertEqual(cues[0]["to"], cues[1]["from"])
                    self.assertTrue(all(0 <= c["from"] < c["to"] <= frames for c in cues))

    def test_failed_alignment_stops_before_reusing_stale_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "motion-storyboard.json").write_text("{}")
            (project / "workspace").mkdir()
            (project / "workspace/captions.json").write_text('{"00": []}')
            (project / "script.json").write_text('{"slides": []}')
            # Isolate shell control flow without contacting a voice service.
            runner = project / "runner"
            runner.write_text('#!/bin/sh\ncase "$1" in */align.py) exit 17;; esac\n')
            runner.chmod(0o755)
            (project / "node").symlink_to("/bin/false")
            result = subprocess.run(["bash", str(SCRIPTS / "render.sh"), tmp],
                                    env={"PYTHON": str(runner), "PATH": f"{project}:/usr/bin:/bin"},
                                    capture_output=True, text=True)
            self.assertNotIn("Build metadata", result.stdout)
            self.assertEqual(result.returncode, 17)
