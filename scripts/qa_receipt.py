#!/usr/bin/env python3
"""qa_receipt.py: automated post-render QA with a contact sheet and RECEIPT.json.

    python3 scripts/qa_receipt.py out/final.mp4 --out-dir qa/
    python3 scripts/qa_receipt.py out/final.mp4 --out-dir qa/ --expect landscape
    python3 scripts/qa_receipt.py out/final.mp4 --out-dir qa/ --frames 16 --cols 4

Probes the MP4 with ffprobe, samples evenly spaced frames into a grid
(contact-sheet.png), and checks duration, resolution/aspect, fps, audio
presence, black frames/segments and loudness (-14 LUFS +/-1.5 LU, true peak
<= -1.5 dBTP, the same limits as the kit release gate). Writes RECEIPT.json
bound to the MP4 SHA-256 with status pass / warn / fail.

This is an objective technical preflight. It does not judge subtitle overlap,
layout, facts or aesthetics, and it never replaces human or independent review.
Exit code: 0 pass/warn, 1 fail, 2 usage/tool error. Stdlib only; needs ffmpeg/ffprobe.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

SCHEMA = "agent_video_kit.qa_receipt.v1"
TARGET_LUFS = -14.0
LUFS_TOLERANCE = 1.5
MAX_TRUE_PEAK_DBTP = -1.5
# Pixel threshold for "black". The ffmpeg default (0.10) flags the kit's dark theme
# background (#0b0b0f) as black; 0.04 keeps real black frames detectable.
BLACK_PIX_TH = 0.04
ASPECTS = {"landscape": 16 / 9, "portrait": 9 / 16, "square": 1.0}
ASPECT_ALIASES = {"16:9": "landscape", "horizontal": "landscape", "9:16": "portrait",
                  "vertical": "portrait", "1:1": "square"}


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _float(value, default=None):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def probe(path: Path) -> dict:
    proc = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)])
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip()[-500:]}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise RuntimeError("no video stream found")
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        fps = float(Fraction(rate))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    duration = _float(data.get("format", {}).get("duration")) or _float(video.get("duration")) or 0.0
    info = {
        "duration_s": round(duration, 3),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": round(fps, 3),
        "video_codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "has_audio": audio is not None,
        "audio": None,
    }
    if audio is not None:
        ch = int(audio.get("channels") or 0)
        info["audio"] = {
            "codec": audio.get("codec_name"),
            "sample_rate": int(audio.get("sample_rate") or 0),
            "channels": ch,
            "layout": audio.get("channel_layout") or ("mono" if ch == 1 else "stereo" if ch == 2 else str(ch)),
        }
    return info


def measure_loudness(path: Path) -> dict:
    proc = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-vn",
                "-af", f"loudnorm=I={TARGET_LUFS}:TP={MAX_TRUE_PEAK_DBTP}:LRA=11:print_format=json",
                "-f", "null", "-"])
    matches = re.findall(r"\{\s*\"input_i\".*?\}", proc.stderr, flags=re.S)
    if proc.returncode != 0 or not matches:
        return {"measured": False, "error": proc.stderr.strip()[-300:]}
    d = json.loads(matches[-1])
    return {"measured": True, "integrated_lufs": _float(d.get("input_i")),
            "true_peak_dbtp": _float(d.get("input_tp")), "lra_lu": _float(d.get("input_lra"))}


def detect_black(path: Path, min_duration: float = 0.1) -> list[dict]:
    proc = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an",
                "-vf", f"blackdetect=d={min_duration}:pic_th=0.98:pix_th={BLACK_PIX_TH}", "-f", "null", "-"])
    segments = []
    for m in re.finditer(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)", proc.stderr):
        segments.append({"start_s": float(m.group(1)), "end_s": float(m.group(2)),
                         "duration_s": float(m.group(3))})
    return segments


def frame_timestamps(duration: float, count: int) -> list[float]:
    if duration <= 0 or count <= 0:
        return []
    return [round(duration * (i + 0.5) / count, 3) for i in range(count)]


def grid_shape(count: int, cols: int | None) -> tuple[int, int]:
    if cols is None or cols <= 0:
        cols = max(1, math.ceil(math.sqrt(count)))
    cols = min(cols, max(1, count))
    rows = math.ceil(count / cols)
    return cols, rows


def build_contact_sheet(path: Path, timestamps: list[float], out_png: Path, cols: int | None,
                        tile_width: int = 480) -> dict:
    cols, rows = grid_shape(len(timestamps), cols)
    padded = cols * rows
    with tempfile.TemporaryDirectory(prefix="qa-frames-") as tmp:
        tmpdir = Path(tmp)
        written = 0
        for i, ts in enumerate(timestamps):
            frame = tmpdir / f"f{i:03d}.png"
            proc = run(["ffmpeg", "-hide_banner", "-nostats", "-y", "-ss", f"{ts:.3f}", "-i", str(path),
                        "-frames:v", "1", "-vf", f"scale={tile_width}:-2", str(frame)])
            if proc.returncode == 0 and frame.is_file():
                if written != i:
                    frame.rename(tmpdir / f"f{written:03d}.png")
                written += 1
        if written == 0:
            raise RuntimeError("could not extract any frame for the contact sheet")
        cols, rows = grid_shape(written, cols)
        padded = cols * rows
        # Pad missing cells with neutral gray so the grid stays rectangular.
        vf = f"tile={cols}x{rows}:padding=6:margin=6:color=0x303030"
        if padded > written:
            vf = f"tpad=stop={padded - written}:stop_mode=add:color=0x808080," + vf
        proc = run(["ffmpeg", "-hide_banner", "-nostats", "-y", "-framerate", "1", "-start_number", "0",
                    "-i", str(tmpdir / "f%03d.png"), "-vf", vf, "-frames:v", "1", str(out_png)])
        if proc.returncode != 0 or not out_png.is_file():
            raise RuntimeError(f"contact sheet failed: {proc.stderr.strip()[-500:]}")
    size = {}
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "json", str(out_png)])
    try:
        s = json.loads(p.stdout)["streams"][0]
        size = {"width": int(s["width"]), "height": int(s["height"])}
    except Exception:
        pass
    return {"file": out_png.name, "frames": written, "cols": cols, "rows": rows,
            "timestamps_s": timestamps[:written], **size, "sha256": sha256_file(out_png)}


def aspect_name(width: int, height: int) -> str | None:
    if not width or not height:
        return None
    ratio = width / height
    for name, target in ASPECTS.items():
        if abs(ratio - target) / target <= 0.02:
            return name
    return "other"


def evaluate(media: dict, loudness: dict | None, black: list[dict], sampled_black: list[float],
             expect: str | None, expect_fps: float | None) -> list[dict]:
    checks: list[dict] = []

    def add(cid, status, detail):
        checks.append({"id": cid, "status": status, "detail": detail})

    d = media["duration_s"]
    add("duration", "pass" if d > 0 else "fail", f"{d:.2f}s")

    aspect = aspect_name(media["width"], media["height"])
    res = f"{media['width']}x{media['height']}"
    if expect:
        add("resolution", "pass" if aspect == expect else "fail",
            f"{res} ({aspect}); expected {expect}")
    else:
        add("resolution", "pass" if media["width"] > 0 and media["height"] > 0 else "fail",
            f"{res} ({aspect})")

    fps = media["fps"]
    if expect_fps:
        add("fps", "pass" if abs(fps - expect_fps) <= 0.05 else "warn", f"{fps} fps; expected {expect_fps}")
    else:
        add("fps", "pass" if fps > 0 else "fail", f"{fps} fps")

    if media["has_audio"]:
        a = media["audio"]
        add("audio", "pass", f"{a['codec']} {a['sample_rate']} Hz {a['layout']}")
    else:
        add("audio", "warn", "no audio stream")

    if black or sampled_black:
        add("black_frames", "warn",
            f"{len(black)} black segment(s) >= 0.1s; {len(sampled_black)} sampled frame(s) inside black")
    else:
        add("black_frames", "pass", "no black segments >= 0.1s")

    if not media["has_audio"]:
        add("loudness", "skip", "no audio stream")
    elif not loudness or not loudness.get("measured") or loudness.get("integrated_lufs") is None:
        add("loudness", "warn", "loudness could not be measured")
    else:
        lufs, tp = loudness["integrated_lufs"], loudness.get("true_peak_dbtp")
        problems = []
        if abs(lufs - TARGET_LUFS) > LUFS_TOLERANCE:
            problems.append(f"{lufs:.1f} LUFS outside {TARGET_LUFS:.1f}+/-{LUFS_TOLERANCE:.1f}")
        if tp is not None and tp > MAX_TRUE_PEAK_DBTP:
            problems.append(f"true peak {tp:.1f} dBTP above {MAX_TRUE_PEAK_DBTP:.1f}")
        detail = f"{lufs:.1f} LUFS, true peak {tp if tp is None else round(tp, 1)} dBTP"
        add("loudness", "warn" if problems else "pass", "; ".join(problems) or detail)
    return checks


def overall_status(checks: list[dict]) -> str:
    statuses = {c["status"] for c in checks}
    if "fail" in statuses:
        return "fail"
    if "warn" in statuses:
        return "warn"
    return "pass"


def normalize_expect(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip().lower()
    v = ASPECT_ALIASES.get(v, v)
    if v not in ASPECTS:
        raise ValueError(f"unknown --expect {value!r}; use landscape, portrait or square")
    return v


def build_receipt(video: Path, out_dir: Path, frames: int = 12, cols: int | None = None,
                  expect: str | None = None, expect_fps: float | None = 30.0) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    media = probe(video)
    timestamps = frame_timestamps(media["duration_s"], frames)
    sheet = build_contact_sheet(video, timestamps, out_dir / "contact-sheet.png", cols)
    black = detect_black(video)
    sampled_black = [t for t in sheet["timestamps_s"]
                     if any(seg["start_s"] <= t <= seg["end_s"] for seg in black)]
    loudness = measure_loudness(video) if media["has_audio"] else None
    checks = evaluate(media, loudness, black, sampled_black, expect, expect_fps)
    receipt = {
        "schema": SCHEMA,
        "status": overall_status(checks),
        "generated_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "video": {"file": video.name, "sha256": sha256_file(video), "bytes": video.stat().st_size, **media},
        "visual_qa": {
            "contact_sheet": sheet,
            "black_segments": black,
            "sampled_black_frames": sampled_black,
            "note": "Objective preflight only; subtitle overlap, layout, facts and aesthetics still need human review of contact-sheet.png.",
        },
        "loudness": loudness,
        "checks": checks,
        "published": False,
    }
    (out_dir / "RECEIPT.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    return receipt


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Contact-sheet visual QA + RECEIPT.json for a rendered MP4.")
    p.add_argument("video")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--frames", type=int, default=12)
    p.add_argument("--cols", type=int, default=None)
    p.add_argument("--expect", default=None, help="landscape | portrait | square (aliases 16:9, 9:16, 1:1)")
    p.add_argument("--expect-fps", type=float, default=30.0, help="0 disables the fps check")
    args = p.parse_args(argv)
    try:
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} not found")
        video = Path(args.video)
        if not video.is_file():
            raise RuntimeError(f"video not found: {video}")
        if args.frames < 1 or args.frames > 64:
            raise RuntimeError("--frames must be between 1 and 64")
        receipt = build_receipt(video, Path(args.out_dir), args.frames, args.cols,
                                normalize_expect(args.expect), args.expect_fps or None)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"qa_receipt: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": receipt["status"], "receipt": str(Path(args.out_dir) / "RECEIPT.json"),
                      "contact_sheet": str(Path(args.out_dir) / "contact-sheet.png"),
                      "checks": receipt["checks"]}, ensure_ascii=False, indent=2))
    return 1 if receipt["status"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
