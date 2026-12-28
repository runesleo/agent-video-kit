"""Shared process and output handling for local media."""
from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


class MediaError(RuntimeError):
    """The media could not be decoded, measured or safely written."""


def run(*args: str) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace")
    except FileNotFoundError as exc:
        raise MediaError(f"{args[0]} not found on PATH") from exc
    if proc.returncode:
        raise MediaError(f"{args[0]} failed ({proc.returncode})\n{proc.stderr.strip()[-1200:]}")
    return proc


def source(path: str | Path) -> str:
    result = Path(path).resolve()
    if not result.is_file():
        raise FileNotFoundError(result)
    return str(result)


def probe(path: str | Path, stream: str, *, count: bool = False) -> dict:
    args = ["-count_frames"] if count else []
    proc = run("ffprobe", "-v", "error", "-select_streams", stream, *args,
               "-show_streams", "-of", "json", source(path))
    streams = json.loads(proc.stdout)["streams"]
    if not streams:
        kind = "audio" if stream.startswith("a") else "video"
        raise MediaError(f"input has no {kind} stream")
    return streams[0]


def ffmpeg(path: str | Path, *args: str) -> subprocess.CompletedProcess:
    return run("ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-xerror",
               "-i", source(path), *args)


@contextmanager
def candidate(src: str | Path, dst: Path):
    """Commit a complete output on the same filesystem after all checks pass."""
    if dst.is_symlink() or (dst.exists() and dst.samefile(src)):
        raise ValueError("output must differ from input and cannot be a symlink")
    if dst.exists() and not dst.is_file():
        raise ValueError("output must be a regular file")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".avk-", dir=dst.parent) as folder:
        temp = Path(folder).resolve() / ("candidate" + dst.suffix.lower())
        yield temp
        if not temp.is_file() or not temp.stat().st_size:
            raise MediaError("FFmpeg produced no output")
        temp.replace(dst)
