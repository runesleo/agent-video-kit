#!/usr/bin/env python3
"""
tts_kokoro.py — Generate WAV files for each slide with the optional local Kokoro backend.

Opt-in only: used when TTS_BACKEND=kokoro. The default backend stays CosyVoice,
and Kokoro is never used as an automatic fallback.

Usage:
    TTS_BACKEND=kokoro ./scripts/render.sh examples/my-first
    python scripts/tts_kokoro.py examples/my-first
    python scripts/tts_kokoro.py --check          # report dependency/model status, no synthesis

Reads:
    <project>/script.json

Writes:
    <project>/workspace/<slide_idx>.wav   (24 kHz mono PCM)

Env:
    KOKORO_VOICE      — voice name (default: af_heart for English, zf_xiaoxiao for Chinese text)
    KOKORO_LANG       — phonemizer language (default: cmn for Chinese text, otherwise en-us)
    KOKORO_SPEED      — speech speed, 0.5 to 2.0 (default: 1.0)
    KOKORO_MODEL_DIR  — where model files are cached
                        (default: $XDG_CACHE_HOME/claude-video-kit/kokoro or ~/.cache/claude-video-kit/kokoro)
    KOKORO_OFFLINE=1  — never download; fail with a message if model files are missing
    KOKORO_FORCE=1    — regenerate even if workspace/<idx>.wav already exists

Setup (optional dependency, installed by the user):
    python3 -m pip install -r scripts/requirements-kokoro.txt

Model files (not stored in git) are downloaded on first use from the public
kokoro-onnx release model-files-v1.0 and verified by size and SHA-256:
    kokoro-v1.0.onnx, voices-v1.0.bin
See docs/kokoro.md.
"""
import hashlib
import json
import os
import sys
import time
import urllib.request
import wave
from pathlib import Path

MODEL_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
MODEL_FILES = {
    "kokoro-v1.0.onnx": {
        "size": 325532387,
        "sha256": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    },
    "voices-v1.0.bin": {
        "size": 28214398,
        "sha256": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    },
}
INSTALL_HINT = (
    "Kokoro backend is not installed. Install its optional dependencies with the render interpreter:\n"
    "    python3 -m pip install -r scripts/requirements-kokoro.txt\n"
    "Kokoro is opt-in (TTS_BACKEND=kokoro); the default backend remains CosyVoice."
)


class KokoroError(Exception):
    pass


def truthy(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes")


def model_dir() -> Path:
    explicit = os.environ.get("KOKORO_MODEL_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    base = os.environ.get("XDG_CACHE_HOME", "").strip() or str(Path.home() / ".cache")
    return Path(base).expanduser() / "claude-video-kit" / "kokoro"


def file_ok(path: Path, spec: dict) -> bool:
    if not path.is_file() or path.stat().st_size != spec["size"]:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() == spec["sha256"]


def download(url: str, dest: Path, spec: dict) -> None:
    tmp = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, tmp.open("wb") as out:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
    except Exception as exc:  # network errors, HTTP errors
        tmp.unlink(missing_ok=True)
        raise KokoroError(f"Could not download {url}: {exc}") from exc
    if not file_ok(tmp, spec):
        tmp.unlink(missing_ok=True)
        raise KokoroError(f"Downloaded {dest.name} failed the size/SHA-256 check; file discarded.")
    tmp.replace(dest)


def ensure_models(verify: bool = True) -> dict:
    """Return paths of verified model files, downloading missing ones unless offline."""
    directory = model_dir()
    offline = truthy(os.environ.get("KOKORO_OFFLINE", ""))
    paths = {}
    for name, spec in MODEL_FILES.items():
        path = directory / name
        present = path.is_file() and (file_ok(path, spec) if verify else path.stat().st_size == spec["size"])
        if not present:
            if offline:
                raise KokoroError(
                    f"Kokoro model file missing or invalid: {path}\n"
                    "KOKORO_OFFLINE is set, so nothing was downloaded. "
                    "Unset KOKORO_OFFLINE or place the verified files in KOKORO_MODEL_DIR."
                )
            directory.mkdir(parents=True, exist_ok=True)
            print(f"Downloading {name} ({spec['size'] / 1e6:.0f} MB) to {directory} ...", flush=True)
            download(f"{MODEL_RELEASE}/{name}", path, spec)
        paths[name] = path
    return paths


def kokoro_available() -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec("kokoro_onnx") is not None
    except (ImportError, ValueError):
        return False


def is_chinese(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def choose_voice(text: str) -> str:
    explicit = os.environ.get("KOKORO_VOICE", "").strip()
    if explicit:
        return explicit
    return "zf_xiaoxiao" if is_chinese(text) else "af_heart"


def choose_lang(text: str) -> str:
    explicit = os.environ.get("KOKORO_LANG", "").strip()
    if explicit:
        return explicit
    return "cmn" if is_chinese(text) else "en-us"


def extract_text(slide: dict) -> str:
    """Same narration-text selection as the other backends."""
    tt = slide.get("tts_text")
    if isinstance(tt, str) and tt.strip():
        return tt.strip()
    if "voice_text" in slide:
        return slide["voice_text"]
    if "narration" in slide:
        return slide["narration"]
    if slide.get("type") == "cover":
        parts = [slide.get("title", ""), slide.get("subtitle", "")]
        return " ".join(p for p in parts if p)
    return slide.get("text", "")


def write_wav(path: Path, samples, sample_rate: int) -> None:
    import array

    # Pure standard library so the backend does not depend on numpy directly;
    # kokoro-onnx already brings numpy in when it is installed.
    values = samples.tolist() if hasattr(samples, "tolist") else list(samples)
    pcm = array.array("h", (int(max(-1.0, min(1.0, float(v))) * 32767) for v in values))
    if sys.byteorder != "little":
        pcm.byteswap()
    tmp = path.with_name(path.name + ".part")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    tmp.replace(path)


def load_engine():
    if not kokoro_available():
        raise KokoroError(INSTALL_HINT)
    paths = ensure_models()
    from kokoro_onnx import Kokoro

    return Kokoro(str(paths["kokoro-v1.0.onnx"]), str(paths["voices-v1.0.bin"]))


def check() -> int:
    status = {"backend": "kokoro", "package": kokoro_available(), "modelDir": str(model_dir())}
    directory = model_dir()
    status["models"] = {
        name: (directory / name).is_file() and (directory / name).stat().st_size == spec["size"]
        for name, spec in MODEL_FILES.items()
    }
    status["offline"] = truthy(os.environ.get("KOKORO_OFFLINE", ""))
    status["ready"] = status["package"]
    if not status["package"]:
        status["next"] = INSTALL_HINT
    elif not all(status["models"].values()):
        status["next"] = "Model files are downloaded and verified on the first Kokoro run."
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status["ready"] else 1


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--check":
        return check()
    if len(sys.argv) < 2:
        print("usage: tts_kokoro.py <project_dir> | --check", file=sys.stderr)
        return 1

    project = Path(sys.argv[1])
    script_path = project / "script.json"
    if not script_path.exists():
        print(f"script.json not found at {script_path}", file=sys.stderr)
        return 1

    try:
        speed = float(os.environ.get("KOKORO_SPEED", "1.0"))
    except ValueError:
        print("KOKORO_SPEED must be a number between 0.5 and 2.0", file=sys.stderr)
        return 1
    if not 0.5 <= speed <= 2.0:
        print("KOKORO_SPEED must be between 0.5 and 2.0", file=sys.stderr)
        return 1

    script = json.loads(script_path.read_text(encoding="utf-8"))
    slides = script.get("slides", script) if isinstance(script, dict) else script
    workspace = project / "workspace"
    workspace.mkdir(exist_ok=True)
    force = truthy(os.environ.get("KOKORO_FORCE", ""))

    engine = None
    total = len(slides)
    success = 0
    failures = 0
    for i, slide in enumerate(slides):
        if isinstance(slide, dict) and slide.get("type") == "videoClip":
            print(f"[{i}/{total}] videoClip — skip wav generation (uses clip's own audio)", flush=True)
            continue
        text = extract_text(slide) if isinstance(slide, dict) else str(slide)
        if not text or not text.strip():
            print(f"[{i}/{total}] no voice text, skipping", flush=True)
            continue
        out = workspace / f"{i:02d}.wav"
        if out.exists() and out.stat().st_size > 1024 and not force:
            print(f"[{i}/{total}] {out.name}: already exists, skip", flush=True)
            success += 1
            continue
        if engine is None:
            try:
                engine = load_engine()
            except KokoroError as exc:
                print(str(exc), file=sys.stderr)
                return 1
        voice = choose_voice(text)
        lang = choose_lang(text)
        print(f"[{i}/{total}] {out.name}: {text[:50]}... (voice={voice}, lang={lang})", flush=True)
        t0 = time.time()
        try:
            samples, sample_rate = engine.create(text, voice=voice, speed=speed, lang=lang)
            write_wav(out, samples, sample_rate)
        except Exception as exc:
            print(f"  Kokoro synthesis failed for slide {i}: {exc}", file=sys.stderr)
            failures += 1
            continue
        print(f"  {out.stat().st_size / 1024:.0f} KB, {time.time() - t0:.1f}s", flush=True)
        success += 1

    print(f"\nDone: {success}/{total} slides generated → {workspace}/", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
