"""Two-pass EBU R128 mastering with an independent decode of the finished file."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ._media import MediaError, candidate, ffmpeg, probe

DEFAULT_LUFS = -14.0
DEFAULT_TP = -1.5
DEFAULT_LRA = 11.0
TOLERANCE_LU = 0.1
RELEASE_TOLERANCE_LU = 1.0
_FIELDS = {
    "input_i": "integrated_lufs",
    "input_tp": "true_peak_dbtp",
    "input_lra": "lra_lu",
    "input_thresh": "threshold_lufs",
    "target_offset": "target_offset",
}


class TargetError(MediaError):
    """The decoded master missed the requested loudness or peak limit."""


def parse_loudnorm_json(stderr: str) -> dict:
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', stderr)
    if not blocks:
        raise MediaError("missing loudnorm JSON summary")
    try:
        return json.loads(blocks[-1])
    except ValueError as exc:
        raise MediaError("invalid loudnorm JSON summary") from exc


def _finite(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _target(lufs: float, tp: float, lra: float) -> str:
    if not (-70 <= lufs <= -5 and -9 <= tp <= 0 and 1 <= lra <= 50):
        raise ValueError("expected LUFS in [-70,-5], TP in [-9,0] and LRA in [1,50]")
    return f"loudnorm=I={lufs}:TP={tp}:LRA={lra}"


def probe_audio(path: str | Path) -> dict:
    stream = probe(path, "a:0")
    return {"codec": stream["codec_name"], "sample_rate": int(stream["sample_rate"]),
            "channels": int(stream["channels"])}


def output_layout(audio: dict) -> tuple[int, int]:
    rate = audio["sample_rate"]
    return (rate if 0 < rate <= 48000 else 48000, min(audio["channels"], 2))


def _analyze(path, lufs, tp, lra, prefix="") -> dict:
    filt = prefix + _target(lufs, tp, lra) + ":print_format=json"
    proc = ffmpeg(path, "-map", "0:a:0", "-vn", "-af", filt, "-f", "null", "-")
    raw = parse_loudnorm_json(proc.stderr)
    if not _FIELDS.keys() <= raw.keys():
        raise MediaError("incomplete loudnorm JSON summary")
    return {name: _finite(raw[key]) for key, name in _FIELDS.items()}


def measure(path: str | Path, lufs: float = DEFAULT_LUFS, tp: float = DEFAULT_TP,
            lra: float = DEFAULT_LRA) -> dict:
    """Measure the first audio stream. Unmeasurable fields are None."""
    return _analyze(path, lufs, tp, lra)


def pass2_filter(first: dict, lufs: float, tp: float, lra: float) -> str:
    base = _target(lufs, tp, lra)
    i, peak, spread, threshold, offset = (first[key] for key in _FIELDS.values())
    if None in (i, peak, spread, threshold, offset):
        raise MediaError("cannot master silence or audio too short for integrated loudness")
    return (f"{base}:linear=true:measured_I={i}:measured_TP={peak}"
            f":measured_LRA={spread}:measured_thresh={threshold}:offset={offset}")


def release_loudness_failures(stats: dict) -> list[str]:
    """Apply release limits to decoded measurements, before display rounding."""
    errors = []
    for key in ("integrated_lufs", "true_peak_dbtp"):
        value = stats.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            errors.append(f"audio metric missing or non-finite: {key}")
    if errors:
        return errors
    lufs, peak = stats["integrated_lufs"], stats["true_peak_dbtp"]
    if abs(lufs - DEFAULT_LUFS) > RELEASE_TOLERANCE_LU:
        errors.append(f"integrated loudness {lufs} LUFS outside {DEFAULT_LUFS}±{RELEASE_TOLERANCE_LU} LU")
    if peak > DEFAULT_TP:
        errors.append(f"true peak {peak} dBTP exceeds {DEFAULT_TP} dBTP")
    return errors


def _within(stats: dict, lufs: float, tp: float) -> bool:
    i, peak = stats["integrated_lufs"], stats["true_peak_dbtp"]
    return (i is not None and peak is not None and peak <= tp
            and lufs - TOLERANCE_LU <= i <= lufs + TOLERANCE_LU)


def normalize(src: str | Path, dst: str | Path, lufs: float = DEFAULT_LUFS,
              tp: float = DEFAULT_TP, lra: float = DEFAULT_LRA, bitrate: str = "192k") -> dict:
    """Master to WAV or AAC. Only replace dst if the encoded audio passes."""
    dst = Path(dst)
    suffix = dst.suffix.lower()
    if suffix not in {".wav", ".mp4", ".mov", ".m4a", ".mkv"}:
        raise ValueError("choose .wav, .m4a, .mp4, .mov or .mkv output")
    _target(lufs, tp, lra)
    with candidate(src, dst) as temp:
        audio = probe_audio(src)
        rate, channels = output_layout(audio)
        # Measure the same downmix and sample rate that the second pass receives.
        layout = "mono" if channels == 1 else "stereo"
        prefix = f"aformat=sample_rates={rate}:channel_layouts={layout},"
        before = _analyze(src, lufs, tp, lra, prefix)
        filt = prefix + pass2_filter(before, lufs, tp, lra)
        video = [] if suffix in {".wav", ".m4a"} else ["-map", "0:V:0?", "-c:v", "copy"]
        codec = ["-c:a", "pcm_s24le"] if suffix == ".wav" else ["-c:a", "aac", "-b:a", bitrate]
        flags = ["-movflags", "+faststart"] if suffix in {".mp4", ".mov", ".m4a"} else []
        # Never re-encode a lossy candidate. A short transient can make loudnorm
        # attenuate the entire clip. AAC can introduce new peaks as well.
        gain = 0.0
        headroom = 0.0
        correction = ""
        for attempt in range(1, 4):
            ffmpeg(src, "-y", *video, "-map", "0:a:0", "-af", filt + correction,
                   "-ar", str(rate), "-ac", str(channels), *codec, *flags, str(temp))
            after = measure(temp, lufs, tp, lra)
            if _within(after, lufs, tp):
                break
            i, peak = after["integrated_lufs"], after["true_peak_dbtp"]
            if i is None or peak is None:
                break
            gain += lufs - i
            headroom += 0.35 + max(0, peak - tp)
            limit = 10 ** ((tp - min(headroom, 6)) / 20)
            correction = (f",aresample=192000,volume={gain:.5f}dB,"
                          f"alimiter=limit={limit:.8f}:level=false:latency=true")
        if not _within(after, lufs, tp):
            raise TargetError(f"encoded output outside target ({lufs} ± {TOLERANCE_LU} LUFS,"
                             f" <= {tp} dBTP), measured {after['integrated_lufs']} LUFS,"
                             f" {after['true_peak_dbtp']} dBTP")
        out_audio = probe_audio(temp)
    return {
        "input": str(src), "output": str(dst),
        "target": {"integrated_lufs": lufs, "true_peak_dbtp": tp, "lra_lu": lra,
                   "tolerance_lu": TOLERANCE_LU},
        "encode_attempts": attempt, "before": before, "after": after, "output_audio": out_audio, "within_target": True,
    }
