# agent-video-kit

Master a voiceover at **−14.0 LUFS**, reject encoded peaks above **−1.5 dBTP** and find black or frozen footage before upload. One Python call creates a timestamped 3×3 review sheet. A separate scan checks every frame, including cuts between samples.

[Benchmark and raw timings](bench/BENCHMARK_REPORT.md) · [Local test evidence](VALUE_GATE.md) · [Video Explainer guide](VIDEO_EXPLAINER.md) · [中文](README.zh.md) · [MIT](LICENSE)

## Install the Python library

From this checkout, use Python 3.10+ with FFmpeg and FFprobe on `PATH`. The library has no third-party Python runtime dependencies. The build uses setuptools 77+. The examples use an FFmpeg build with AAC, libx264, PNG, loudnorm, alimiter, blackdetect, freezedetect, drawtext and a system font. The local run used FFmpeg 7.1.6.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

## Try a two-second render

The clip contains a quiet 1 kHz test tone, a black cut and a blue hold. Use a new directory so the example outputs have their own names.

```sh
mkdir review-demo && cd review-demo
ffmpeg -v error -f lavfi -i testsrc2=s=640x360:r=30:d=2 \
  -f lavfi -i sine=f=1000:r=48000:d=2 -af volume=-16dB -ac 2 \
  -vf "drawbox=c=black:t=fill:enable='between(n,6,11)',drawbox=c=blue:t=fill:enable='between(n,30,47)'" \
  -c:v libx264 -preset ultrafast -c:a aac -b:a 192k input.mp4
python - <<'PY'
from agent_video_kit import contact_sheet, detect_frames, normalize

result = normalize("input.mp4", "master.mp4")
print(result["after"])
scan = detect_frames("master.mp4")
for kind in ("black", "freeze"):
    for interval in scan[kind]:
        print(kind, interval["start_s"], interval["end_s"])
print(contact_sheet("master.mp4", "qa.png")["timestamps_s"])
PY
cd ..
```

Expect black from 0.20 to 0.40 seconds and a freeze from 1.00 to 1.60 seconds. Check the second tile and the three consecutive blue tiles in this [sample sheet](bench/sample-qa.png). A still title card can trigger the same warning.

## Use it in a pipeline

| Call | Result |
|---|---|
| `measure(path)` | First audio stream’s integrated LUFS, true peak in dBTP, range in LU, threshold and offset. Unmeasurable fields are `None`. |
| `normalize(src, dst, lufs=-14.0, tp=-1.5, lra=11.0, bitrate="192k")` | A receipt with `before`, `after`, `target`, `output_audio` and `encode_attempts`. |
| `detect_frames(path, black_min=0.1, freeze_min=0.5)` | Duration, frame count and two lists of half-open intervals in seconds from the first video frame. A black hold can belong to both lists. |
| `contact_sheet(path, output, width=320)` | PNG path, dimensions, zero-based frame indices and actual presentation times. Width applies to each tile. |

FFmpeg measures the intended audio layout in pass one. Pass two supplies those measurements to `loudnorm`. The library decodes the candidate and requires integrated loudness within **±0.10 LU** and true peak **at or below the specified ceiling**, with no extra peak allowance. Codec rounding and meter resolution can move the reading slightly. The peak limit is a ceiling. A steady tone will usually peak well below it.

If the first encode misses, up to two retries apply gain correction and an oversampled limiter from the original source. Silence, unmeasurable audio and persistent target misses raise `MediaError`. Existing outputs survive failed checks. Successful writes atomically replace the destination. Keep inputs and outputs separate. Invalid options raise `ValueError` and missing files raise `FileNotFoundError`.

- WAV uses 24-bit PCM. M4A uses AAC. MP4, MOV and MKV copy the first video stream when present and encode the first audio stream as AAC. Other tracks and subtitles are omitted. Mono stays mono, multichannel audio becomes stereo, and output is capped at 48 kHz.
- Black detection defaults to a 0.04 luma threshold over 98% of pixels. To catch a single black frame at 30 fps, use `black_min=0.03`. Freeze detection defaults to a noise tolerance of 0.001. Inspect flagged ranges before rejecting intentional pauses.
- The sheet takes the middle frame of each of nine equal frame-count bins in reading order. Fewer than nine frames raise `MediaError`. With variable frame rates the time gaps can vary. If the video stream lacks duration metadata, the scan estimates its end from frame count and average frame rate.

## Check a local build

Run these commands from the repository root. The focused tests create temporary media and cross-check decoded audio with FFmpeg’s separate `ebur128` filter. The benchmark overwrites the local measurement files in `bench/`.

```sh
python -m unittest discover -s tests -p 'test_pro_*.py' -v
python bench/run_bench.py --runs 5
```

The repository also provides JSON command-line tools. The QA receipt includes the master and sheet hashes. Check its warnings even when the command succeeds.

```sh
python scripts/normalize_loudness.py review-demo/input.mp4 -o review-demo/master.mp4
python scripts/qa_receipt.py review-demo/master.mp4 --frames 9 --out-dir review-demo/qa
```

For publication, follow the [release gate and independent review](docs/RELEASE_GATE.md). A sample grid cannot establish subtitle legibility, factual accuracy or production approval.

## Install as a plugin

The separate Video Explainer 0.3.0-rc.3 workflow includes narration, captions and rendering. See the [installation guide](install.md) for prerequisites. The local demo uses macOS and its built-in voice.

```sh
npx skills add runesleo/agent-video-kit --skill video-explainer
node scripts/video-explainer.mjs demo
```

For examples of connecting render checks to a publishing pipeline, [explore Leo’s workflows](https://leolabs.me/workflows/).

## Project scaffolding (`kit init`)

Scaffold a new video project (templates: `explainer`, `shorts`, `chart`, `interview-clip`) in one command:

```bash
npm run kit -- init my-video --template explainer
```

## Community & contact

- Chinese README: [README.zh-CN.md](./README.zh-CN.md)
- Updates & demos: [@runes_leo](https://x.com/runes_leo) · [Telegram channel](https://t.me/runesgangalpha) · [Telegram group](https://t.me/runesgang)
- Commercial workflows & custom pipelines: `hello@leolabs.me` (WeChat: `LeolabsAI`)
