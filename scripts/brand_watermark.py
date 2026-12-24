#!/usr/bin/env python3
"""brand_watermark.py: optional, subtle corner signature for a finished video.

Adds a small, low-opacity text signature in the bottom-right corner with ffmpeg
drawtext or a Pillow PNG overlay. It is OFF unless you ask for it: nothing else in the kit calls this
script, so existing renders and release bundles stay unchanged.

    # Opt in (default text: "agent-video-kit · leolabs.me")
    python3 scripts/brand_watermark.py out/full.mp4 -o out/full-signed.mp4

    # Customize or turn it off explicitly
    python3 scripts/brand_watermark.py in.mp4 -o out.mp4 --watermark-text "my-brand.example"
    python3 scripts/brand_watermark.py in.mp4 -o out.mp4 --no-watermark   # plain copy, no re-encode

    # See the ffmpeg command and chosen font without rendering
    python3 scripts/brand_watermark.py in.mp4 -o out.mp4 --dry-run

Defaults are deliberately quiet: 2.2% of the shorter side in font size, 55%
white text with a faint shadow, 3% margin. Fonts fall back across macOS,
Linux and Windows (override with --font or AVK_WATERMARK_FONT). Audio is
copied, never re-encoded, so loudness stays as it was. The input is never
overwritten. Requires ffmpeg/ffprobe. Only the overlay backend needs Pillow.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_TEXT = "agent-video-kit · leolabs.me"
DEFAULT_OPACITY = 0.55
DEFAULT_SIZE_RATIO = 0.022
DEFAULT_MARGIN_RATIO = 0.03
BACKENDS = ("auto", "drawtext", "overlay")
POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left")

FONT_CANDIDATES = (
    # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    # Windows
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
)


CJK_FONT_CANDIDATES = (
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)


def ffmpeg_supports_drawtext(ffmpeg_bin: str = "ffmpeg") -> bool:
    proc = subprocess.run([ffmpeg_bin, "-hide_banner", "-filters"], capture_output=True, text=True)
    return proc.returncode == 0 and any(
        len(fields) >= 2 and fields[1] == "drawtext"
        for fields in (line.split() for line in proc.stdout.splitlines())
    )


def needs_cjk(text: str) -> bool:
    return any(ord(ch) > 0x2E7F for ch in text)


def resolve_font(explicit: str | None = None, text: str = "") -> str | None:
    """Pick a font file: --font, then AVK_WATERMARK_FONT, then platform fallbacks.

    When the text has CJK characters, CJK-capable fonts are tried first so the
    signature does not render as empty boxes.
    """
    for cand in (explicit, os.environ.get("AVK_WATERMARK_FONT", "").strip() or None):
        if cand:
            p = Path(cand).expanduser()
            if not p.is_file():
                raise RuntimeError(f"font not found: {cand}")
            return str(p)
    order = list(FONT_CANDIDATES)
    if needs_cjk(text):
        order = list(CJK_FONT_CANDIDATES) + [c for c in order if c not in CJK_FONT_CANDIDATES]
    for cand in order:
        if Path(cand).is_file():
            return cand
    return None  # let fontconfig inside drawtext choose


def escape_drawtext(text: str) -> str:
    """Escape text for use inside a single-quoted drawtext text='...' value.

    The value is passed as one argv element (no shell), so only drawtext's own
    special characters matter: backslash, quote, colon, percent, and newlines.
    """
    out = text.replace("\\", "\\\\")
    for ch in ("'", ":", "%"):
        out = out.replace(ch, "\\" + ch)
    return out.replace("\r", "").replace("\n", " ")


def escape_filter_path(path: str) -> str:
    out = path.replace("\\", "/")
    for ch in ("'", ":", ",", "[", "]", ";"):
        out = out.replace(ch, "\\" + ch)
    return out


def probe(path: Path) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                           "stream=codec_type,width,height:stream_side_data=rotation:stream_tags=rotate:format=duration",
                           "-of", "json", str(path)],
                          capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout)
        v = next(s for s in data["streams"] if s.get("codec_type") == "video")
        width, height = int(v["width"]), int(v["height"])
        # FFmpeg autorotates the main input before applying the PNG overlay.
        rotation = next((d["rotation"] for d in v.get("side_data_list", []) if "rotation" in d),
                        v.get("tags", {}).get("rotate", 0))
        if float(rotation) % 180 == 90:
            width, height = height, width
        return {"width": width, "height": height,
                "has_audio": any(s.get("codec_type") == "audio" for s in data["streams"]),
                "duration": float(data.get("format", {}).get("duration") or 0)}
    except Exception:
        raise RuntimeError(f"not a readable video: {path}")


def layout(width: int, height: int, size_ratio: float = DEFAULT_SIZE_RATIO,
           margin_ratio: float = DEFAULT_MARGIN_RATIO) -> dict:
    short = min(width, height)
    return {"fontsize": max(10, round(short * size_ratio)), "margin": max(6, round(short * margin_ratio))}


def position_expr(position: str) -> tuple[str, str]:
    if position not in POSITIONS:
        raise ValueError(f"unknown position {position!r}; expected one of {', '.join(POSITIONS)}")
    vert, horiz = position.split("-")
    x = "w-tw-{m}" if horiz == "right" else "{m}"
    y = "h-th-{m}" if vert == "bottom" else "{m}"
    return x, y


def drawtext_filter(text: str, width: int, height: int, font: str | None = None,
                    opacity: float = DEFAULT_OPACITY, position: str = "bottom-right",
                    size_ratio: float = DEFAULT_SIZE_RATIO, margin_ratio: float = DEFAULT_MARGIN_RATIO,
                    textfile: str | None = None) -> str:
    if not 0 < opacity <= 1:
        raise ValueError("opacity must be in (0, 1]")
    if not text.strip():
        raise ValueError("watermark text is empty")
    lay = layout(width, height, size_ratio, margin_ratio)
    m = lay["margin"]
    x, y = (e.format(m=m) for e in position_expr(position))
    parts = []
    if font:
        parts.append(f"fontfile='{escape_filter_path(font)}'")
    if textfile:
        parts.append(f"textfile='{escape_filter_path(textfile)}'")
    else:
        parts.append(f"text='{escape_drawtext(text)}'")
    parts += [
        "expansion=none",
        f"fontsize={lay['fontsize']}",
        f"fontcolor=white@{opacity:.2f}",
        f"shadowcolor=black@{min(opacity, 0.35):.2f}",
        "shadowx=1", "shadowy=1",
        f"x={x}", f"y={y}",
    ]
    return "drawtext=" + ":".join(parts)


def render_overlay_png(path: Path, text: str, width: int, height: int, font: str | None = None,
                       opacity: float = DEFAULT_OPACITY, position: str = "bottom-right") -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("PNG overlay requires Pillow. Run: pip install Pillow") from exc

    if not text.strip() or not 0 < opacity <= 1 or position not in POSITIONS:
        raise ValueError("invalid watermark text, opacity or position")
    if not font:
        raise RuntimeError("no suitable font found for PNG overlay (specify --font)")
    lay = layout(width, height)
    face = ImageFont.truetype(font, lay["fontsize"])
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    # Align the actual ink bounds, including font bearings and descenders.
    left, top, right, bottom = draw.textbbox((0, 0), text, font=face)
    margin = lay["margin"]
    x = width - margin - right if position.endswith("right") else margin - left
    y = height - margin - bottom if position.startswith("bottom") else margin - top
    draw.text((x + 1, y + 1), text, font=face, fill=(0, 0, 0, round(255 * min(opacity, 0.35))))
    draw.text((x, y), text, font=face, fill=(255, 255, 255, round(255 * opacity)))
    image.save(path, "PNG")


def watermark_command(src: Path, dst: Path, vf: str, has_audio: bool, crf: int = 18,
                      png: Path | None = None) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(src)]
    if png:
        cmd += ["-i", str(png), "-filter_complex", vf, "-map", "[signed]"]
    else:
        cmd += ["-vf", vf, "-map", "0:v:0"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-map", "0:a?", "-c:a", "copy"]
    cmd += ["-movflags", "+faststart", str(dst)]
    return cmd


def apply_watermark(src: Path, dst: Path, text: str = DEFAULT_TEXT, enabled: bool = True,
                    font: str | None = None, opacity: float = DEFAULT_OPACITY,
                    position: str = "bottom-right", crf: int = 18, force: bool = False,
                    dry_run: bool = False, backend: str = "auto") -> dict:
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise RuntimeError(f"video not found: {src}")
    if src.resolve() == dst.resolve():
        raise RuntimeError("output must differ from input (the input is never overwritten)")
    if dst.exists() and not force:
        raise RuntimeError(f"output exists: {dst} (use --force)")
    result: dict = {"input": str(src), "output": str(dst), "watermark": bool(enabled)}
    if not enabled or not text.strip():
        result.update(watermark=False, mode="copy", backend=None)
        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return result
    if backend not in BACKENDS:
        raise ValueError(f"unknown watermark backend: {backend}")
    if backend == "auto":
        backend = "drawtext" if ffmpeg_supports_drawtext() else "overlay"
    info = probe(src)
    text = text.strip()
    font_path = resolve_font(font, text)
    with tempfile.TemporaryDirectory() as tmp:
        png = None
        if backend == "overlay":
            png = Path(tmp) / "wm.png"
            render_overlay_png(png, text, info["width"], info["height"], font_path, opacity, position)
            vf = "[0:v:0][1:v:0]overlay=0:0:repeatlast=1[signed]"
        else:
            # A text file avoids escaping edge cases with unusual characters.
            tf = Path(tmp) / "wm.txt"
            tf.write_text(text, encoding="utf-8")
            vf = drawtext_filter(text, info["width"], info["height"], font_path, opacity, position, textfile=str(tf))
        cmd = watermark_command(src, dst, vf, info["has_audio"], crf, png)
        result.update(mode=backend, backend=backend, text=text, font=font_path or "fontconfig-default",
                      opacity=opacity, position=position, filter=vf, command=cmd,
                      canvas=f"{info['width']}x{info['height']}")
        if dry_run:
            return result
        dst.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + proc.stderr.strip()[-800:])
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Add an optional subtle corner signature to a video (off unless you run it).")
    p.add_argument("video")
    p.add_argument("-o", "--output", required=True)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--watermark", action="store_true", help="add the signature (default when this script is run)")
    g.add_argument("--no-watermark", action="store_true", help="skip the signature and copy the input unchanged")
    p.add_argument("--watermark-text", default=DEFAULT_TEXT)
    p.add_argument("--font", help="font file (default: AVK_WATERMARK_FONT or a macOS/Linux/Windows fallback)")
    p.add_argument("--opacity", type=float, default=DEFAULT_OPACITY)
    p.add_argument("--position", choices=POSITIONS, default="bottom-right")
    p.add_argument("--backend", choices=BACKENDS, default=os.environ.get("AVK_WATERMARK_BACKEND", "auto"))
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    try:
        for tool in (() if a.no_watermark else ("ffmpeg", "ffprobe")):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} not found")
        res = apply_watermark(Path(a.video), Path(a.output), a.watermark_text, not a.no_watermark,
                              a.font, a.opacity, a.position, a.crf, a.force, a.dry_run, a.backend)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"brand_watermark: {exc}", file=sys.stderr)
        return 2
    if not a.dry_run:
        res.pop("command", None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
