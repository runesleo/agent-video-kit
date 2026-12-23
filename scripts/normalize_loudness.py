#!/usr/bin/env python3
"""normalize_loudness.py: two-pass EBU R128 loudness normalization for a finished video.

Default target matches common streaming/platform loudness: -14 LUFS integrated,
true peak <= -1.5 dBTP (the kit's release gate caps true peak at -1.5 dBTP;
use --tp -1.0 if a platform only asks for -1.0 dBTP).

    python3 scripts/normalize_loudness.py in.mp4 -o out.mp4
    python3 scripts/normalize_loudness.py in.mp4 -o out.mp4 --lufs -14 --tp -1.5 --lra 11
    python3 scripts/normalize_loudness.py in.mp4 --measure-only

Video is stream-copied; audio is re-encoded to AAC, keeping the source sample
rate (never above 48 kHz) and channel count (mono stays mono, otherwise stereo),
because loudnorm can otherwise silently upsample to 192 kHz. The output is
measured again and the before/after numbers are printed as JSON.
Stdlib only; requires ffmpeg/ffprobe. No network, no upload.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_LUFS = -14.0
DEFAULT_TP = -1.5
DEFAULT_LRA = 11.0
TOLERANCE_LU = 1.0


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def parse_loudnorm_json(stderr: str) -> dict:
    matches = re.findall(r"\{\s*\"input_i\".*?\}", stderr, flags=re.S)
    if not matches:
        raise RuntimeError("loudnorm JSON summary not found in ffmpeg output")
    return json.loads(matches[-1])


def _finite(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def probe_audio(path: Path) -> dict:
    proc = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                "stream=codec_name,sample_rate,channels", "-of", "json", str(path)])
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip()[-500:]}")
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    if not streams:
        raise RuntimeError("input has no audio stream")
    s = streams[0]
    return {"codec": s.get("codec_name"), "sample_rate": int(s.get("sample_rate") or 48000),
            "channels": int(s.get("channels") or 2)}


def measure(path: Path, lufs: float, tp: float, lra: float) -> dict:
    proc = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-vn",
                "-af", f"loudnorm=I={lufs}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"])
    if proc.returncode != 0:
        raise RuntimeError(f"loudness measurement failed: {proc.stderr.strip()[-800:]}")
    data = parse_loudnorm_json(proc.stderr)
    return {
        "integrated_lufs": _finite(data.get("input_i")),
        "true_peak_dbtp": _finite(data.get("input_tp")),
        "lra_lu": _finite(data.get("input_lra")),
        "threshold_lufs": _finite(data.get("input_thresh")),
        "target_offset": _finite(data.get("target_offset")),
        "_raw": data,
    }


def pass2_filter(first: dict, lufs: float, tp: float, lra: float) -> str:
    raw = first["_raw"]
    needed = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    if any(_finite(raw.get(k)) is None for k in needed):
        # Silent or unmeasurable audio: fall back to single-pass dynamic mode.
        return f"loudnorm=I={lufs}:TP={tp}:LRA={lra}"
    return (f"loudnorm=I={lufs}:TP={tp}:LRA={lra}:linear=true"
            f":measured_I={raw['input_i']}:measured_TP={raw['input_tp']}"
            f":measured_LRA={raw['input_lra']}:measured_thresh={raw['input_thresh']}"
            f":offset={raw['target_offset']}")


def output_layout(audio: dict) -> tuple[int, int]:
    rate = audio["sample_rate"]
    rate = 48000 if rate > 48000 or rate <= 0 else rate
    channels = 1 if audio["channels"] == 1 else 2
    return rate, channels


def normalize(src: Path, dst: Path, lufs: float = DEFAULT_LUFS, tp: float = DEFAULT_TP,
              lra: float = DEFAULT_LRA, bitrate: str = "192k") -> dict:
    audio = probe_audio(src)
    before = measure(src, lufs, tp, lra)
    rate, channels = output_layout(audio)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".loudnorm-tmp" + (dst.suffix or ".mp4"))
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(src),
           "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy",
           "-af", pass2_filter(before, lufs, tp, lra) + f",aresample={rate}",
           "-ar", str(rate), "-ac", str(channels),
           "-c:a", "aac", "-b:a", bitrate, "-movflags", "+faststart", str(tmp)]
    proc = run(cmd)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"normalization failed: {proc.stderr.strip()[-800:]}")
    tmp.replace(dst)
    after = measure(dst, lufs, tp, lra)
    out_audio = probe_audio(dst)
    within = (after["integrated_lufs"] is not None
              and abs(after["integrated_lufs"] - lufs) <= TOLERANCE_LU
              and after["true_peak_dbtp"] is not None
              and after["true_peak_dbtp"] <= tp + 0.1)
    strip = lambda d: {k: v for k, v in d.items() if k != "_raw"}
    return {
        "input": str(src),
        "output": str(dst),
        "target": {"integrated_lufs": lufs, "true_peak_dbtp": tp, "lra_lu": lra,
                   "tolerance_lu": TOLERANCE_LU},
        "before": strip(before),
        "after": strip(after),
        "output_audio": out_audio,
        "within_target": within,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Two-pass loudness normalization (default -14 LUFS / -1.5 dBTP).")
    p.add_argument("video")
    p.add_argument("-o", "--output")
    p.add_argument("--lufs", type=float, default=DEFAULT_LUFS)
    p.add_argument("--tp", type=float, default=DEFAULT_TP, help="true-peak ceiling in dBTP (default -1.5)")
    p.add_argument("--lra", type=float, default=DEFAULT_LRA)
    p.add_argument("--audio-bitrate", default="192k")
    p.add_argument("--measure-only", action="store_true")
    args = p.parse_args(argv)
    try:
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} not found")
        src = Path(args.video)
        if not src.is_file():
            raise RuntimeError(f"input not found: {src}")
        if args.measure_only:
            audio = probe_audio(src)
            m = measure(src, args.lufs, args.tp, args.lra)
            print(json.dumps({"input": str(src), "audio": audio,
                              **{k: v for k, v in m.items() if k != "_raw"}}, indent=2))
            return 0
        if not args.output:
            raise RuntimeError("-o/--output is required unless --measure-only")
        dst = Path(args.output)
        if src.resolve() == dst.resolve():
            raise RuntimeError("output must differ from input (write a new file, then swap)")
        result = normalize(src, dst, args.lufs, args.tp, args.lra, args.audio_bitrate)
        print(json.dumps(result, indent=2))
        return 0 if result["within_target"] else 1
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"normalize_loudness: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
