"""Unit tests for the optional Kokoro TTS backend.

kokoro_onnx is mocked, and model downloads are stubbed, so these tests never
install Kokoro or download model files.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

KIT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = KIT_ROOT / "scripts" / "tts_kokoro.py"

spec = importlib.util.spec_from_file_location("tts_kokoro", SCRIPT)
tts_kokoro = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tts_kokoro)


class FakeKokoro:
    calls = []

    def __init__(self, model_path, voices_path):
        self.model_path = model_path
        self.voices_path = voices_path

    def create(self, text, voice, speed=1.0, lang="en-us"):
        FakeKokoro.calls.append({"text": text, "voice": voice, "speed": speed, "lang": lang})
        return [0.0] * 2400, 24000


def fake_module():
    module = types.ModuleType("kokoro_onnx")
    module.Kokoro = FakeKokoro
    return module


_MISSING = object()


def _restore_module(name, previous):
    if previous is _MISSING:
        sys.modules.pop(name, None)
    else:
        sys.modules[name] = previous


class KokoroBackendTest(unittest.TestCase):
    def setUp(self):
        FakeKokoro.calls = []
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.models = self.root / "models"
        self.env = mock.patch.dict(os.environ, {
            "KOKORO_MODEL_DIR": str(self.models),
            "KOKORO_OFFLINE": "1",
        })
        self.env.start()
        for key in ("KOKORO_VOICE", "KOKORO_LANG", "KOKORO_SPEED", "KOKORO_FORCE"):
            os.environ.pop(key, None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write_script(self, slides):
        (self.project / "script.json").write_text(json.dumps({"slides": slides}), encoding="utf-8")

    def run_main(self, *args):
        argv = ["tts_kokoro.py", *(args or (str(self.project),))]
        with mock.patch.object(sys, "argv", argv):
            return tts_kokoro.main()

    def with_fake_kokoro(self):
        # The package is not installed in CI, so report it as available and
        # supply the fake module for the import inside load_engine.
        from contextlib import ExitStack
        stack = ExitStack()
        # Save and restore only this entry. mock.patch.dict would reset all of
        # sys.modules and unload numpy, which cannot be re-imported.
        stack.callback(_restore_module, "kokoro_onnx", sys.modules.get("kokoro_onnx", _MISSING))
        sys.modules["kokoro_onnx"] = fake_module()
        stack.enter_context(mock.patch.object(tts_kokoro, "kokoro_available", return_value=True))
        return stack

    def test_generates_wav_per_slide_with_mock(self):
        self.write_script([
            {"type": "cover", "title": "Hello", "subtitle": "world"},
            {"type": "text", "text": "shown", "voice_text": "Spoken line."},
            {"type": "videoClip"},
            {"type": "text", "text": ""},
        ])
        with self.with_fake_kokoro(), mock.patch.object(tts_kokoro, "ensure_models", return_value={
            "kokoro-v1.0.onnx": self.models / "kokoro-v1.0.onnx",
            "voices-v1.0.bin": self.models / "voices-v1.0.bin",
        }):
            self.assertEqual(self.run_main(), 0)
        workspace = self.project / "workspace"
        self.assertTrue((workspace / "00.wav").is_file())
        self.assertTrue((workspace / "01.wav").is_file())
        self.assertFalse((workspace / "02.wav").exists())
        with wave.open(str(workspace / "01.wav")) as wf:
            self.assertEqual(wf.getframerate(), 24000)
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getnframes(), 2400)
        self.assertEqual([c["text"] for c in FakeKokoro.calls], ["Hello world", "Spoken line."])
        self.assertEqual(FakeKokoro.calls[0]["voice"], "af_heart")
        self.assertEqual(FakeKokoro.calls[0]["lang"], "en-us")

    def test_chinese_text_selects_chinese_voice_and_lang(self):
        self.write_script([{"type": "text", "voice_text": "这是一段中文旁白。"}])
        with self.with_fake_kokoro(), mock.patch.object(tts_kokoro, "ensure_models", return_value={
            "kokoro-v1.0.onnx": self.models / "a", "voices-v1.0.bin": self.models / "b",
        }):
            self.assertEqual(self.run_main(), 0)
        self.assertEqual(FakeKokoro.calls[0]["voice"], "zf_xiaoxiao")
        self.assertEqual(FakeKokoro.calls[0]["lang"], "cmn")

    def test_existing_wav_is_skipped_unless_forced(self):
        self.write_script([{"type": "text", "voice_text": "One."}])
        workspace = self.project / "workspace"
        workspace.mkdir()
        (workspace / "00.wav").write_bytes(b"x" * 2048)
        with self.with_fake_kokoro(), mock.patch.object(tts_kokoro, "ensure_models", return_value={
            "kokoro-v1.0.onnx": self.models / "a", "voices-v1.0.bin": self.models / "b",
        }):
            self.assertEqual(self.run_main(), 0)
            self.assertEqual(FakeKokoro.calls, [])
            os.environ["KOKORO_FORCE"] = "1"
            self.assertEqual(self.run_main(), 0)
        self.assertEqual(len(FakeKokoro.calls), 1)

    def test_missing_package_gives_install_hint(self):
        self.write_script([{"type": "text", "voice_text": "One."}])
        with mock.patch.object(tts_kokoro, "kokoro_available", return_value=False), \
                mock.patch.object(tts_kokoro, "kokoro_available", return_value=False):
            import io
            from contextlib import redirect_stderr
            err = io.StringIO()
            with redirect_stderr(err):
                code = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("requirements-kokoro.txt", err.getvalue())
        self.assertFalse((self.project / "workspace" / "00.wav").exists())

    def test_offline_without_models_does_not_download(self):
        with mock.patch.object(tts_kokoro, "download", side_effect=AssertionError("must not download")):
            with self.assertRaises(tts_kokoro.KokoroError) as ctx:
                tts_kokoro.ensure_models()
        self.assertIn("KOKORO_OFFLINE", str(ctx.exception))

    def test_download_rejects_bad_checksum(self):
        dest = self.root / "kokoro-v1.0.onnx"
        spec_ = {"size": 3, "sha256": "0" * 64}

        class Resp:
            def __init__(self):
                self.data = b"abc"
            def read(self, n):
                d, self.data = self.data, b""
                return d
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with mock.patch.object(tts_kokoro.urllib.request, "urlopen", return_value=Resp()):
            with self.assertRaises(tts_kokoro.KokoroError):
                tts_kokoro.download("https://example.invalid/x", dest, spec_)
        self.assertFalse(dest.exists())
        self.assertFalse((self.root / "kokoro-v1.0.onnx.part").exists())

    def test_invalid_speed_is_rejected(self):
        self.write_script([{"type": "text", "voice_text": "One."}])
        os.environ["KOKORO_SPEED"] = "fast"
        self.assertEqual(self.run_main(), 1)

    def test_check_reports_missing_package(self):
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        with mock.patch.object(tts_kokoro, "kokoro_available", return_value=False), redirect_stdout(out):
            code = tts_kokoro.check()
        status = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertFalse(status["ready"])
        self.assertIn("requirements-kokoro.txt", status["next"])


if __name__ == "__main__":
    unittest.main()
