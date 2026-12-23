#!/usr/bin/env python3
"""canvas_format.py: opt-in 16:9 landscape canvas for a rendered video.

The kit default stays vertical 9:16 (1080x1920 @ 30fps). Landscape is opt-in:

    # Before rendering: write 1920x1080 @ 30fps into <project>/script.json
    python3 scripts/canvas_format.py apply <project_dir> --format landscape
    ./scripts/render.sh <project_dir>

    # Or render first (portrait) and convert the finished MP4 (letterbox/pad):
    python3 scripts/canvas_format.py convert out/full.mp4 -o out/full-16x9.mp4

    python3 scripts/canvas_format.py show <project_dir|video.mp4>

`apply` edits only width/height/fps (plus `preset` when it would override the
canvas). Everything else in script.json is preserved. No network, no upload.
Stdlib only; requires ffmpeg/ffprobe for `convert`.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

FORMATS = {
    "portrait": {"width": 1080, "height": 1920, "fps": 30},
    "landscape": {"width": 1920, "height": 1080, "fps": 30},
}
ALIASES = {
    "portrait": "portrait", "9:16": "portrait", "vertical": "portrait", "shorts": "portrait",
    "landscape": "landscape", "16:9": "landscape", "horizontal": "landscape",
}
# Presets override width/height at render time (remotion/src/presets.ts).
PRESET_CANVAS = {"shorts": "portrait", "mid": "landscape", "long": "landscape"}


def normalize_format(name: str) -> str:
    key = ALIASES.get(str(name).strip().lower())
    if key is None:
        raise ValueError(f"unknown format {name!r}; expected portrait (9:16) or landscape (16:9)")
    return key


def effective_canvas(script: dict) -> dict:
    preset = script.get("preset")
    if preset in PRESET_CANVAS:
        return dict(FORMATS[PRESET_CANVAS[preset]], source=f"preset:{preset}")
    return {
        "width": script.get("width", 1080),
        "height": script.get("height", 1920),
        "fps": script.get("fps", 30),
        "source": "script" if ("width" in script or "height" in script) else "default",
    }


def apply_format(script: dict, fmt: str) -> tuple[dict, list[str]]:
    """Return a copy of script with the requested canvas, plus change notes."""
    fmt = normalize_format(fmt)
    target = FORMATS[fmt]
    out = dict(script)
    notes: list[str] = []
    preset = out.get("preset")
    if preset is not None and preset in PRESET_CANVAS and PRESET_CANVAS[preset] != fmt:
        if fmt == "landscape":
            out["preset"] = "mid"
            notes.append(f"preset {preset!r} forces a portrait canvas; switched to 'mid' (1920x1080)")
        else:
            out["preset"] = "shorts"
            notes.append(f"preset {preset!r} forces a landscape canvas; switched to 'shorts' (1080x1920)")
    elif preset is not None and preset not in PRESET_CANVAS:
        notes.append(f"unknown preset {preset!r} left unchanged")
    for key in ("width", "height", "fps"):
        if out.get(key) != target[key]:
            notes.append(f"{key}: {out.get(key, 'unset')} -> {target[key]}")
        out[key] = target[key]
    return out, notes


def probe_video(path: Path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate", "-of", "json", str(path)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip()[-500:]}")
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    if not streams:
        raise RuntimeError("no video stream found")
    s = streams[0]
    rate = s.get("avg_frame_rate") or s.get("r_frame_rate") or "0/1"
    num, _, den = rate.partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {"width": int(s["width"]), "height": int(s["height"]), "fps": round(fps, 3)}


def convert_command(src: Path, dst: Path, fmt: str, fps: int, mode: str, crf: int) -> list[str]:
    t = FORMATS[normalize_format(fmt)]
    w, h = t["width"], t["height"]
    if mode == "crop":
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    else:
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
              f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black")
    return ["ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(src),
            "-vf", f"{vf},setsar=1,format=yuv420p", "-r", str(fps),
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-c:a", "copy", "-movflags", "+faststart", str(dst)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in 16:9 landscape canvas helper (default stays 9:16).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_apply = sub.add_parser("apply", help="set canvas in <project>/script.json")
    p_apply.add_argument("project")
    p_apply.add_argument("--format", required=True)
    p_apply.add_argument("--dry-run", action="store_true")
    p_conv = sub.add_parser("convert", help="convert a finished MP4 to the target canvas")
    p_conv.add_argument("video")
    p_conv.add_argument("-o", "--output", required=True)
    p_conv.add_argument("--format", default="landscape")
    p_conv.add_argument("--fps", type=int, default=30)
    p_conv.add_argument("--mode", choices=("pad", "crop"), default="pad")
    p_conv.add_argument("--crf", type=int, default=18)
    p_show = sub.add_parser("show", help="print the canvas of a project or MP4")
    p_show.add_argument("target")
    args = parser.parse_args(argv)

    try:
        if args.cmd == "apply":
            path = Path(args.project) / "script.json"
            script = json.loads(path.read_text(encoding="utf-8"))
            updated, notes = apply_format(script, args.format)
            if not args.dry_run and updated != script:
                path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            canvas = effective_canvas(updated)
            print(json.dumps({"script": str(path), "format": normalize_format(args.format),
                              "dry_run": args.dry_run, "changes": notes,
                              "effective_canvas": canvas}, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "convert":
            for tool in ("ffmpeg", "ffprobe"):
                if not shutil.which(tool):
                    raise RuntimeError(f"{tool} not found")
            src, dst = Path(args.video), Path(args.output)
            if src.resolve() == dst.resolve():
                raise RuntimeError("output must differ from input")
            dst.parent.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(convert_command(src, dst, args.format, args.fps, args.mode, args.crf),
                                  capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[-800:]}")
            print(json.dumps({"output": str(dst), **probe_video(dst)}, indent=2))
            return 0
        target = Path(args.target)
        if target.is_dir():
            script = json.loads((target / "script.json").read_text(encoding="utf-8"))
            print(json.dumps(effective_canvas(script), indent=2))
        else:
            print(json.dumps(probe_video(target), indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"canvas_format: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
