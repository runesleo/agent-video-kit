#!/usr/bin/env python3
"""Check a project directory or script.json offline before narration and rendering."""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

from brand_watermark import BACKENDS, POSITIONS, DEFAULT_TEXT, DEFAULT_OPACITY
from canvas_format import PRESET_CANVAS, effective_canvas, normalize_format
from check_storyboard import REQUIRED_TEXT_FIELDS, SCHEMA

MEDIA_FIELDS = {
    "videoClip", "video", "image", "bgImage", "backgroundImage", "backgroundVideo",
    "audio", "bgm", "cover", "coverImage", "logoSrc", "thumbnail", "poster",
}
DURATIONS = ("duration", "duration_s", "durationSec", "durationSeconds", "duration_hint_s", "durationInFrames")


def positive(value):
    return type(value) in (int, float) and 0 < value < math.inf


def nonempty(value):
    return isinstance(value, str) and value.strip()


def reject_constant(value):
    raise ValueError(f"Invalid JSON number {value}")


class Preflight:
    def __init__(self, path: Path):
        self.script = path / "script.json" if path.is_dir() else path
        self.errors = []
        self.warnings = []
        self.summary = {"script": str(self.script), "slides": 0, "scenes": 0, "storyboard_scenes": 0}

    def issue(self, code, path, message, hint, *, warning=False):
        target = self.warnings if warning else self.errors
        target.append(dict(code=code, path=path, message=message, hint=hint))

    def read(self, path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
        except OSError as exc:
            self.issue("unreadable_file", path.name, str(exc), "Check the project path and file permissions.")
        except (ValueError, RecursionError) as exc:
            self.issue("invalid_json", path.name, str(exc), "Provide valid UTF-8 JSON.")
        else:
            if isinstance(data, dict):
                return data
            self.issue("invalid_root", path.name, "Expected a JSON object.", "Use an object containing slides or scenes.")

    def canvas(self, data):
        formats = []
        for key in ("aspectRatio", "aspect_ratio", "format", "canvasFormat", "canvas_format", "canvas"):
            if key not in data:
                continue
            if key == "canvas" and isinstance(data[key], dict):
                continue
            try:
                formats.append((key, normalize_format(data[key])))
            except ValueError:
                self.issue("invalid_format", key, "Unsupported canvas format.", "Use portrait (9:16) or landscape (16:9).")
        preset = data.get("preset")
        if "preset" in data and (not isinstance(preset, str) or preset not in PRESET_CANVAS):
            self.issue("invalid_preset", "preset", "Unknown preset.", "Use shorts, mid or long.")
            preset = None
        if preset:
            formats.append(("preset", PRESET_CANVAS[preset]))

        def dimensions(path, w, h):
            if any(type(n) is not int or n <= 0 for n in (w, h)):
                self.issue("invalid_resolution", path, "Invalid dimensions.", "Supply positive integer width and height.")
            elif w * 16 == h * 9:
                formats.append((path, "portrait"))
            elif w * 9 == h * 16:
                formats.append((path, "landscape"))
            else:
                self.issue("invalid_aspect", path, f"Unsupported aspect ratio for {w}x{h}.", "Use 9:16 or 16:9.")

        if "width" in data or "height" in data:
            dimensions("width/height", data.get("width"), data.get("height"))
        if isinstance(data.get("canvas"), dict):
            dimensions("canvas", data["canvas"].get("width"), data["canvas"].get("height"))
        if "resolution" in data:
            res = data["resolution"]
            if isinstance(res, dict):
                dimensions("resolution", res.get("width"), res.get("height"))
            elif isinstance(res, str) and (match := re.fullmatch(r"([0-9]{1,9})[xX×]([0-9]{1,9})", res)):
                dimensions("resolution", *map(int, match.groups()))
            else:
                self.issue("invalid_resolution", "resolution", "Malformed resolution.", "Use WIDTHxHEIGHT, e.g. 1080x1920.")
        for key, fmt in formats[1:]:
            if fmt != formats[0][1]:
                self.issue("canvas_conflict", key, f"Conflicts with {formats[0][0]}.", "Align the canvas and preset.")
        if not positive(data.get("fps", 30)):
            self.issue("invalid_fps", "fps", "Invalid frame rate.", "Use a positive number.")
            return 30
        canvas = effective_canvas(dict(data, preset=preset))
        if "slides" in data and preset and data.get("fps", canvas["fps"]) != canvas["fps"]:
            self.issue("canvas_conflict", "fps", "Script and preset frame rates differ.",
                       f"Remove fps or set it to {canvas['fps']} to keep audio in sync.")
        if ("slides" in data and not preset and "width" not in data and "height" not in data
                and formats and formats[0][1] == "landscape"):
            self.issue("canvas_conflict", formats[0][0], "The renderer defaults to portrait.",
                       "Set width and height explicitly or use a landscape preset.")
        return canvas["fps"]

    def media(self, obj, prefix):
        for key, value in obj.items():
            if key not in MEDIA_FIELDS:
                continue
            path = prefix + key
            if isinstance(value, dict):
                for field in ("src", "path", "file", "url"):
                    if field in value:
                        value = value[field]
                        path += "." + field
                        break
            if not nonempty(value) or re.match(r"^(?:[a-z][\w+.-]*://|//|data:|blob:)", value, re.I):
                continue
            if not Path(value).suffix and "/" not in value and "\\" not in value:
                continue
            asset = self.script.parent / value
            try:
                exists = asset.is_file()
            except (OSError, ValueError):
                exists = False
            if not exists:
                self.issue("missing_asset", path, f"Local media not found: {value}",
                           "Add the file or correct the path relative to the project directory.")

    def timing(self, item, prefix, fps, storyboard=False):
        seconds = None
        for key in DURATIONS:
            if key not in item and not (storyboard and key == "duration_hint_s"):
                continue
            value = item.get(key)
            if not positive(value) or (key == "durationInFrames" and type(value) is not int):
                self.issue("invalid_duration", prefix + key, "Invalid duration.",
                           "Use positive seconds or a positive integer frame count.")
            elif seconds is None:
                seconds = value / fps if key == "durationInFrames" else value
        if not seconds:
            return
        voice = next((item[k] for k in ("voice_text", "narration", "voiceover") if nonempty(item.get(k))), "")
        # Estimate 5 CJK characters or 2.5 words per second. Allow pauses and expressive delivery.
        cjk = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"
        words = re.findall(r"\w+", re.sub(cjk, " ", voice))
        estimate = len(re.findall(cjk, voice)) / 5 + sum(max(1, len(word) / 12) for word in words) / 2.5
        if estimate > 2 * seconds or (estimate and seconds > max(15, 5 * estimate)):
            self.issue("narration_pacing", prefix.rstrip("."),
                       f"Narration needs roughly {estimate:.1f}s for {seconds:g}s planned.",
                       "Review the voice text, pauses and planned duration.", warning=estimate <= 4 * seconds)

    def storyboard_scene(self, scene, prefix, ids):
        for field in REQUIRED_TEXT_FIELDS:
            if not nonempty(scene.get(field)):
                self.issue("missing_field", prefix + field, "Missing storyboard text.", "Provide a non-empty string.")
        sid = scene.get("id")
        if nonempty(sid):
            if sid.strip() in ids:
                self.issue("duplicate_id", prefix + "id", "Duplicate scene ID.", "Assign a unique ID.")
            ids.add(sid.strip())
        grammar = scene.get("motion_grammar")
        if not isinstance(grammar, list) or not grammar or not all(map(nonempty, grammar)):
            self.issue("invalid_motion", prefix + "motion_grammar", "Invalid motion grammar.", "List non-empty strings.")
        three_d = scene.get("three_d")
        if not isinstance(three_d, dict) or not isinstance(three_d.get("used"), bool):
            self.issue("invalid_3d", prefix + "three_d.used", "Missing 3D decision.", "Set used to true or false.")
        elif three_d["used"] and not nonempty(three_d.get("reason")):
            self.issue("missing_field", prefix + "three_d.reason", "Missing 3D reason.", "Explain the value of 3D.")

    def document(self, data, storyboard=False):
        prefix = "motion-storyboard.json." if storyboard else ""
        if storyboard and data.get("schema") != SCHEMA:
            self.issue("invalid_schema", prefix + "schema", "Wrong storyboard schema.", f"Use {SCHEMA}.")
        fps = 30 if storyboard else self.canvas(data)
        self.media(data, prefix)
        self.timing(data, prefix, fps)
        key = "scenes" if storyboard or ("slides" not in data and "scenes" in data) else "slides"
        items = data.get(key)
        minimum = 3 if storyboard else 1
        if not isinstance(items, list) or len(items) < minimum:
            self.issue("invalid_list", prefix + key, f"Expected at least {minimum} {key}.", "Supply an array of objects.")
            if not isinstance(items, list):
                return
        self.summary["storyboard_scenes" if storyboard else key] = len(items)
        ids = set()
        for index, item in enumerate(items):
            path = f"{prefix}{key}[{index}]"
            if not isinstance(item, dict):
                self.issue("invalid_scene", path, "Expected an object.", "Provide a slide or scene object.")
                continue
            self.timing(item, path + ".", fps, storyboard)
            self.media(item, path + ".")
            if storyboard:
                self.storyboard_scene(item, path + ".", ids)

    def watermark(self, args):
        if not args.watermark_text.strip():
            self.issue("empty_text", "--watermark-text", "Empty watermark.", "Supply visible text.")
        try:
            valid = 0 < float(args.watermark_opacity) <= 1
        except ValueError:
            valid = False
        if not valid:
            self.issue("invalid_opacity", "--watermark-opacity", "Opacity outside (0, 1].", "Try 0.55.")
        for field, value, choices in [("position", args.watermark_position, POSITIONS),
                                      ("backend", args.watermark_backend, BACKENDS)]:
            if value not in choices:
                self.issue("invalid_" + field, "--watermark-" + field, f"Unknown {field}.", "Use " + ", ".join(choices))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--watermark-text", default=DEFAULT_TEXT)
    parser.add_argument("--watermark-opacity", default=DEFAULT_OPACITY)
    parser.add_argument("--watermark-position", default="bottom-right")
    parser.add_argument("--watermark-backend", default="auto")
    args = parser.parse_args()
    check = Preflight(args.project)
    script = check.read(check.script)
    if script is not None:
        check.document(script)
    path = check.script.parent / "motion-storyboard.json"
    if path.exists():
        storyboard = check.read(path)
        if storyboard is not None:
            check.document(storyboard, storyboard=True)
    check.watermark(args)
    status = "fail" if check.errors else "pass"
    if args.json:
        print(json.dumps(dict(status=status, errors=check.errors, warnings=check.warnings,
                              summary=check.summary), ensure_ascii=False, indent=2))
    else:
        print(f"Preflight {status.upper()} · {check.script} · {len(check.errors)} errors · {len(check.warnings)} warnings")
        for level, findings in (("error", check.errors), ("warning", check.warnings)):
            for finding in findings:
                print(level, "{code} at {path}: {message} {hint}".format(**finding))
    return 2 if check.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
