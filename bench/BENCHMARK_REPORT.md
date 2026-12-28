# Local mastering and QA benchmark

Measured 2026-12-28 on Linux x86_64 with Python 3.13.5 and FFmpeg 7.1.6-0+deb13u1. The host reported Intel(R) Xeon(R) Processor and 8 logical CPUs. CPU time was shared.

Run `python3 bench/run_bench.py --runs 5` from the repository root. The script replaces this report, [raw measurements](results.json) and the [two-second QA sheet](sample-qa.png).

Each row summarizes wall time after one untimed warm-up per clip. All 5 timed runs per clip use the same source and run sequentially. Speed divides media duration by median wall time. Total is measured directly.

| Input | Operation | Median (s) | Min–max (s) | Speed |
|---|---|---:|---:|---:|
| 640x360 · 2 s | Master | 0.777 | 0.679–0.873 | 2.58× |
| 640x360 · 2 s | Scan | 0.218 | 0.182–0.265 | 9.19× |
| 640x360 · 2 s | Sheet | 0.413 | 0.330–0.456 | 4.84× |
| 640x360 · 2 s | Total | 1.438 | 1.190–1.558 | 1.39× |
| 1920x1080 · 10 s | Master | 2.044 | 1.947–2.244 | 4.89× |
| 1920x1080 · 10 s | Scan | 0.758 | 0.750–0.857 | 13.20× |
| 1920x1080 · 10 s | Sheet | 0.664 | 0.639–0.773 | 15.06× |
| 1920x1080 · 10 s | Total | 3.538 | 3.420–3.660 | 2.83× |

## Decoded output

| Input | Integrated (LUFS) | True peak (dBTP) | Encodes per run |
|---|---:|---:|---:|
| 640x360 | -13.95 | -13.19 | 1 |
| 1920x1080 | -14.05 | -13.35 | 1 |

Every run checked for a black interval from 0.20 to 0.40 s, a blue freeze from 1.00 to 1.60 s and nine distinct sample times. The scan covers every frame, including gaps between the samples.

## Scope

FFmpeg generated 30 fps H.264 test patterns with stereo 48 kHz AAC, a 1 kHz sine attenuated by 16 dB. Fixture generation and report writing are excluded. Timings include process startup, probes and local file I/O. Master copies video, encodes audio and measures the decoded result. Scan runs both detectors together. Sheet writes a labeled PNG at 320 px per tile.

These are short, warm-cache runs on a shared host. Startup affects the two-second case heavily. Speech, transient limiting, complex GOPs, other codecs and storage can change throughput. No rendering or upload was timed.
