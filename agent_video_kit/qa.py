"""Full-stream black/freeze detection and nine-frame visual review."""
from __future__ import annotations

import math
import re
from fractions import Fraction
from pathlib import Path

from ._media import MediaError, candidate, ffmpeg, probe


def _video(path: str | Path) -> dict:
    stream = probe(path, "V:0")
    if not stream.get("nb_frames"):
        stream = probe(path, "V:0", count=True)
    frames = int(stream.get("nb_frames") or stream.get("nb_read_frames") or 0)
    if frames <= 0:
        raise MediaError("no video frames")
    if stream.get("duration"):
        duration = float(stream["duration"])
    else:
        # Avoid using container duration when an audio track outlasts video.
        try:
            duration = frames / float(Fraction(stream["avg_frame_rate"]))
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            raise MediaError("cannot determine video duration") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise MediaError("invalid video duration")
    return {"frames": frames, "duration_s": duration}


def _intervals(log: str, key: str, duration: float, minimum: float) -> list[dict]:
    # FFmpeg emits start metadata but no end when a segment runs through EOF.
    events = re.findall(rf"^{re.escape(key)}_(start|end)=(\S+)$", log, re.M)
    result = []
    start = None
    for event, value in events + [("end", str(duration))]:
        stamp = float(value)
        if not math.isfinite(stamp) or stamp < 0:
            raise MediaError("invalid detector timestamp")
        if event == "start":
            start = stamp
        elif start is not None:
            span = round(stamp - start, 6)
            if span >= minimum:
                result.append({"start_s": start, "end_s": stamp, "duration_s": span})
            start = None
    return result


def detect_frames(path: str | Path, *, black_min: float = 0.1, freeze_min: float = 0.5,
                  black_pixel: float = 0.04, black_ratio: float = 0.98,
                  noise: float = 0.001) -> dict:
    """Return half-open intervals in seconds relative to the first video frame."""
    if not all(math.isfinite(x) and x > 0 for x in (black_min, freeze_min)):
        raise ValueError("minimum durations must be positive and finite")
    if not (0 <= black_pixel <= 1 and 0 < black_ratio <= 1 and 0 <= noise <= 1):
        raise ValueError("detector thresholds must be in [0,1], with black_ratio > 0")
    media = _video(path)
    # Trigger early enough to include the last frame's display duration at EOF.
    # Apply the user threshold to each completed interval below.
    filters = ("setpts=PTS-STARTPTS,metadata=mode=delete,"
               f"blackdetect=d=0:pix_th={black_pixel}:pic_th={black_ratio},"
               f"freezedetect=d={freeze_min / 2:.6f}:n={noise},metadata=mode=print:file=-")
    log = ffmpeg(path, "-map", "0:V:0", "-vf", filters, "-f", "null", "-").stdout
    # At low frame rates a single frame can outlast the trigger threshold.
    # A start and end on the same comparison means no second frame matched.
    log = re.sub(r"^lavfi\.freezedetect\.freeze_start=.*\n"
                 r"lavfi\.freezedetect\.freeze_duration=.*\n"
                 r"lavfi\.freezedetect\.freeze_end=.*$", "", log, flags=re.M)
    duration = media["duration_s"]
    return {**media, "black": _intervals(log, "lavfi.black", duration, black_min),
            "freeze": _intervals(log, "lavfi.freezedetect.freeze", duration, freeze_min)}


def _indices(frames: int) -> list[int]:
    if frames < 9:
        raise MediaError("a 3×3 sheet needs at least nine decoded frames")
    return [(2 * n + 1) * frames // 18 for n in range(9)]


def contact_sheet(path: str | Path, output: str | Path, *, width: int = 320) -> dict:
    """Write nine labeled frames as one PNG. Width is per tile in pixels."""
    dst = Path(output)
    if dst.suffix.lower() != ".png":
        raise ValueError("contact sheet output must be a PNG")
    if type(width) is not int or not 96 <= width <= 1280:
        raise ValueError("tile width must be an integer between 96 and 1280")
    indices = _indices(_video(path)["frames"])
    select = "+".join(f"eq(n,{i})" for i in indices)
    filters = (f"setpts=PTS-STARTPTS,select='{select}',showinfo,"
               f"scale={width}:max(2\\,round({width}/dar)),setsar=1,format=rgb24,"
               "pad=iw:ih+26:0:0:color=0x122235,"
               r"drawtext=text='%{pts\:hms}':fontcolor=white:fontsize=12:x=5:y=h-18,"
               "tile=3x3:padding=2:color=white")
    with candidate(path, dst) as temp:
        proc = ffmpeg(path, "-map", "0:V:0", "-vf", filters, "-frames:v", "1",
                      "-threads", "1", "-f", "image2", "-update", "1", str(temp))
        times = re.findall(r"\[Parsed_showinfo_[^\]]+\].*?pts_time:\s*(\S+)", proc.stderr)
        if len(times) != 9:
            raise MediaError(f"expected nine frames, found {len(times)}")
        timestamps = [float(t) for t in times]
        image = probe(temp, "V:0")
    return {"file": str(dst), "frames": 9, "cols": 3, "rows": 3, "indices": indices,
            "timestamps_s": timestamps, "width": image["width"], "height": image["height"]}
