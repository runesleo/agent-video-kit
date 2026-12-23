# Kokoro TTS backend (optional)

Kokoro is an optional, local text-to-speech backend. It runs on CPU, needs no API key,
and works on Linux and cloud machines. It uses generic voices; it is not the default
CosyVoice voice and not a clone of your own voice.

The default backend stays CosyVoice. Kokoro is used only when you set
TTS_BACKEND=kokoro, and it is never selected automatically or as a fallback.

## Setup

Install the optional dependency with the same Python interpreter that render.sh uses:

```bash
python3 -m pip install -r scripts/requirements-kokoro.txt
```

If it is not installed, the Kokoro backend stops with this install command instead of
switching to another backend.

Model files are not stored in this repository. On the first Kokoro run they are
downloaded from the public kokoro-onnx release model-files-v1.0 and checked by size
and SHA-256 before use:

| File | Size | Purpose |
|---|---|---|
| kokoro-v1.0.onnx | 325,532,387 bytes | Kokoro model |
| voices-v1.0.bin | 28,214,398 bytes | Voice styles |

The default cache directory is $XDG_CACHE_HOME/claude-video-kit/kokoro, or
~/.cache/claude-video-kit/kokoro when XDG_CACHE_HOME is not set. The directory keeps
its original name so existing caches stay valid after the repository rename.

Check the status without generating audio:

```bash
python3 scripts/tts_kokoro.py --check
TTS_BACKEND=kokoro node scripts/video-explainer.mjs doctor
```

## Use

```bash
TTS_BACKEND=kokoro ./scripts/render.sh examples/my-first
```

The backend reads <project>/script.json and writes <project>/workspace/<NN>.wav
(24 kHz mono), the same layout as the other local backends. Existing WAV files
larger than 1 KB are kept unless KOKORO_FORCE=1. videoClip slides and slides
without voice text are skipped.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| TTS_BACKEND=kokoro | cosyvoice | Explicitly select Kokoro |
| KOKORO_VOICE | af_heart; zf_xiaoxiao when the text contains Chinese characters | Voice name |
| KOKORO_LANG | en-us; cmn when the text contains Chinese characters | Phonemizer language |
| KOKORO_SPEED | 1.0 | Speed, from 0.5 to 2.0 |
| KOKORO_MODEL_DIR | user cache directory above | Where model files are stored |
| KOKORO_OFFLINE=1 | off | Never download; fail with a message if files are missing or invalid |
| KOKORO_FORCE=1 | off | Regenerate WAV files that already exist |

## Licenses of third-party components

| Component | License |
|---|---|
| Kokoro-82M model weights | Apache-2.0 |
| kokoro-onnx | MIT |
| onnxruntime | MIT |
| phonemizer (dependency of kokoro-onnx) | GPL-3.0 or later |
| espeak-ng (loaded by espeakng-loader) | GPL-3.0 |

This repository does not bundle kokoro-onnx, phonemizer, espeak-ng, or the model
files. You install the optional dependency yourself, and the backend runs it as a
separate Python process.

## Known limitations

- Chinese voice quality has not been evaluated for release. Do not assume it matches CosyVoice.
- Voices are generic. Use CosyVoice or IndexTTS2 if you need your own cloned voice.
