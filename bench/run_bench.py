"""Time public API calls on reproducible synthetic clips and check every result."""
import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from agent_video_kit import contact_sheet, detect_frames, normalize


def fixture(src, size, seconds):
    # Both injected segments fall on frame boundaries at 30 fps.
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seconds}",
        "-f", "lavfi", "-i", f"sine=f=1000:r=48000:d={seconds}",
        "-af", "volume=-16dB", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
        "-vf", "drawbox=c=black:t=fill:enable='between(n,6,11)',"
               "drawbox=c=blue:t=fill:enable='between(n,30,47)'",
        "-c:v", "libx264", "-preset", "ultrafast", "-threads", "2", str(src)
    ], check=True)


def trial(src, dst, png):
    start = time.perf_counter()
    audio = normalize(src, dst)
    mastered = time.perf_counter()
    defects = detect_frames(dst)
    scanned = time.perf_counter()
    sheet = contact_sheet(dst, png)
    end = time.perf_counter()
    after = audio["after"]
    if not (-14.1 <= after["integrated_lufs"] <= -13.9 and after["true_peak_dbtp"] <= -1.5):
        raise RuntimeError(after)
    if (defects["black"] != [dict(start_s=0.2, end_s=0.4, duration_s=0.2)] or
            defects["freeze"] != [dict(start_s=1, end_s=1.6, duration_s=0.6)]):
        raise RuntimeError(defects)
    if len(set(sheet["timestamps_s"])) != 9 or not png.stat().st_size:
        raise RuntimeError(sheet)
    return {"seconds": {"Master": mastered - start, "Scan": scanned - mastered,
                        "Sheet": end - scanned, "Total": end - start},
            "lufs": after["integrated_lufs"], "dbtp": after["true_peak_dbtp"],
            "encodes": audio["encode_attempts"], "scan": defects, "sheet": sheet["timestamps_s"]}


def profile(size, seconds, runs):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, dst, png = root / "input.mp4", root / "output.mp4", root / "qa.png"
        fixture(src, size, seconds)
        trial(src, dst, png)
        samples = [trial(src, dst, png) for _ in range(runs)]
        if seconds == 2:
            (HERE / "sample-qa.png").write_bytes(png.read_bytes())
    return {"size": size, "duration": seconds, "samples": samples}


def report(data):
    n = data["runs"]
    lines = ["# Local mastering and QA benchmark", "",
             f"Measured {data['date']} on {data['system']} with Python {data['python']} "
             f"and FFmpeg {data['ffmpeg']}. "
             f"The host reported {data['cpu']} and {data['cpus']} logical CPUs. "
             "CPU time was shared.", "",
             f"Run `python3 bench/run_bench.py --runs {n}` from the repository root. "
             "The script replaces this report, [raw measurements](results.json) and "
             "the [two-second QA sheet](sample-qa.png).", "",
             "Each row summarizes wall time after one untimed warm-up per clip. "
             f"All {n} timed runs per clip use the same source and run sequentially. "
             "Speed divides media duration by median wall time. Total is measured directly.", "",
             "| Input | Operation | Median (s) | Min–max (s) | Speed |",
             "|---|---|---:|---:|---:|"]
    for case in data["cases"]:
        samples, duration = case["samples"], case["duration"]
        for stage in samples[0]["seconds"]:
            times = [sample["seconds"][stage] for sample in samples]
            median = statistics.median(times)
            lines.append(f"| {case['size']} · {duration} s | {stage} | {median:.3f} | "
                         f"{min(times):.3f}–{max(times):.3f} | {duration / median:.2f}× |")
    lines += ["", "## Decoded output", "",
              "| Input | Integrated (LUFS) | True peak (dBTP) | Encodes per run |",
              "|---|---:|---:|---:|"]
    for case in data["cases"]:
        values = [" / ".join(str(v) for v in sorted({row[k] for row in case["samples"]}))
                  for k in ("lufs", "dbtp", "encodes")]
        lines.append(f"| {case['size']} | " + " | ".join(values) + " |")
    lines += ["", "Every run checked for a black interval from 0.20 to 0.40 s, "
              "a blue freeze from 1.00 to 1.60 s and nine distinct sample times. "
              "The scan covers every frame, including gaps between the samples.", "",
              "## Scope", "",
              "FFmpeg generated 30 fps H.264 test patterns with stereo 48 kHz AAC, "
              "a 1 kHz sine attenuated by 16 dB. Fixture generation and report writing "
              "are excluded. Timings include process startup, probes and local file I/O. "
              "Master copies video, encodes audio and measures the decoded result. "
              "Scan runs both detectors together. Sheet writes a labeled PNG at 320 px per tile.", "",
              "These are short, warm-cache runs on a shared host. Startup affects the "
              "two-second case heavily. Speech, transient limiting, complex GOPs, other "
              "codecs and storage can change throughput. No rendering or upload was timed.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    version = subprocess.check_output(["ffmpeg", "-version"], text=True).split()[2]
    cpu = platform.processor() or platform.machine()
    if Path("/proc/cpuinfo").is_file():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.partition(":")[2].strip()
                break
    data = {"cpu": cpu, "cpus": os.cpu_count(), "date": datetime.now(timezone.utc).date().isoformat(), "runs": args.runs,
            "system": f"{platform.system()} {platform.machine()}", "python": platform.python_version(),
            "ffmpeg": version, "cases": [profile("640x360", 2, args.runs),
                                         profile("1920x1080", 10, args.runs)]}
    contents = report(data)
    (HERE / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (HERE / "BENCHMARK_REPORT.md").write_text(contents, encoding="utf-8")
    print(contents)


if __name__ == "__main__":
    main()
