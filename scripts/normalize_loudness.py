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
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_video_kit import audio
from agent_video_kit.audio import (
    DEFAULT_LRA, DEFAULT_LUFS, DEFAULT_TP, TOLERANCE_LU, measure, normalize,
    output_layout, parse_loudnorm_json, probe_audio,
)


def pass2_filter(first, lufs, tp, lra):
    """Keep the legacy raw-summary helper for scripts importing this module."""
    if "_raw" in first:
        raw = first["_raw"]
        first = {name: audio._finite(raw.get(key)) for key, name in audio._FIELDS.items()}
        if None in first.values():
            return audio._target(lufs, tp, lra)
    return audio.pass2_filter(first, lufs, tp, lra)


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
            info = probe_audio(src)
            m = measure(src, args.lufs, args.tp, args.lra)
            print(json.dumps({"input": str(src), "audio": info,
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
    except audio.TargetError as exc:
        print(f"normalize_loudness: {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"normalize_loudness: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
