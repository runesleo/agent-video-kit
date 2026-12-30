#!/usr/bin/env python3
"""package_release.py: build a standard local release bundle for manual multi-platform upload.

    python3 scripts/package_release.py --video final.mp4 --cover cover.png \\
        --title "My title" --description-file desc.txt --pinned-comment "..." \\
        --out-dir release/youtube

Writes exactly this layout (nothing is uploaded or published):

    00-cover.png
    01-title.txt
    02-description.txt
    03-pinned-comment.txt
    04-video.mp4
    RECEIPT.json        bundle manifest: SHA-256 of every file, QA status, video bound to its QA receipt

Metadata can come inline (--title/--description/--pinned-comment) or from files
(--title-file/...). Pass --qa-receipt <dir>/RECEIPT.json from scripts/qa_receipt.py
to carry its status and contact sheet into the bundle; without it, QA runs here.
Failed QA or missing/out-of-range loudness blocks packaging by default.
--allow-qa-fail marks such local bundles as failed.
Existing bundles are not overwritten unless --force. Stdlib only; needs ffmpeg/ffprobe.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_receipt  # noqa: E402
from agent_video_kit.audio import release_loudness_failures

SCHEMA = "agent_video_kit.release_bundle.v1"
BUNDLE_FILES = ["00-cover.png", "01-title.txt", "02-description.txt", "03-pinned-comment.txt", "04-video.mp4"]
COVER_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def read_text_arg(inline: str | None, file: str | None, name: str, required: bool) -> str:
    if inline is not None and file is not None:
        raise ValueError(f"pass either --{name} or --{name}-file, not both")
    if file is not None:
        text = Path(file).read_text(encoding="utf-8")
    elif inline is not None:
        text = inline
    elif required:
        raise ValueError(f"--{name} or --{name}-file is required")
    else:
        text = ""
    return text.replace("\r\n", "\n").strip() + "\n" if text.strip() else ""


def probe_image(path: Path) -> dict:
    import subprocess
    proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=width,height,codec_name", "-of", "json", str(path)],
                          capture_output=True, text=True)
    try:
        s = json.loads(proc.stdout)["streams"][0]
        return {"width": int(s["width"]), "height": int(s["height"]), "codec": s.get("codec_name")}
    except Exception:
        raise RuntimeError(f"cover is not a readable image: {path}")


def build_bundle(video: Path, cover: Path, title: str, description: str, pinned: str, out_dir: Path,
                 qa_receipt_path: Path | None = None, platform: str | None = None,
                 expect: str | None = None, force: bool = False, allow_qa_fail: bool = False) -> dict:
    if not video.is_file():
        raise RuntimeError(f"video not found: {video}")
    if not cover.is_file():
        raise RuntimeError(f"cover not found: {cover}")
    if cover.suffix.lower() not in COVER_SUFFIXES:
        raise RuntimeError(f"cover must be an image ({', '.join(sorted(COVER_SUFFIXES))})")
    if not title.strip():
        raise RuntimeError("title is empty")
    cover_name = "00-cover" + (".png" if cover.suffix.lower() == ".png" else cover.suffix.lower())
    files = [cover_name] + BUNDLE_FILES[1:]
    existing = [f for f in files + ["RECEIPT.json", "contact-sheet.png"] if (out_dir / f).exists()]
    if existing and not force:
        raise RuntimeError(f"bundle already exists in {out_dir} ({', '.join(existing)}); use --force to replace")
    cover_info = probe_image(cover)
    out_dir.mkdir(parents=True, exist_ok=True)

    video_sha = qa_receipt.sha256_file(video)
    if qa_receipt_path is not None:
        qa = json.loads(qa_receipt_path.read_text(encoding="utf-8"))
        if not isinstance(qa, dict) or qa.get("schema") != qa_receipt.SCHEMA:
            raise RuntimeError(f"--qa-receipt is not a {qa_receipt.SCHEMA} file")
        qa_source = str(qa_receipt_path)
        sheet_src = qa_receipt_path.parent / "contact-sheet.png"
    else:
        qa = qa_receipt.build_receipt(video, out_dir, expect=qa_receipt.normalize_expect(expect))
        qa_source = "generated"
        sheet_src = out_dir / "contact-sheet.png"

    if not isinstance(qa.get("video"), dict) or qa["video"].get("sha256") != video_sha:
        raise RuntimeError("QA was generated for a different video (SHA-256 mismatch)")
    visual = qa.get("visual_qa")
    sheet = visual.get("contact_sheet") if isinstance(visual, dict) else None
    if (not isinstance(sheet, dict) or sheet.get("file") != sheet_src.name or
            sheet_src.is_symlink() or not sheet_src.is_file() or
            qa_receipt.sha256_file(sheet_src) != sheet.get("sha256")):
        raise RuntimeError("missing or changed QA contact sheet")
    checks = qa.get("checks")
    if (not isinstance(checks, list) or not checks or
            any(not isinstance(c, dict) or c.get("status") not in ("pass", "warn", "skip", "fail")
                for c in checks) or qa.get("status") != qa_receipt.overall_status(checks)):
        raise RuntimeError("missing or inconsistent QA status")

    # A matching video hash alone cannot attest to measurements in an imported receipt.
    if qa_receipt_path is not None:
        qa["loudness"] = qa_receipt.measure_loudness(video)
    problems = release_loudness_failures(qa.get("loudness") or {})
    if problems:
        qa["status"] = "fail"
        qa["checks"] = [c for c in checks if c.get("id") != "loudness"] + [
            {"id": "loudness", "status": "fail", "detail": "; ".join(problems)}]
    if qa["status"] == "fail" and not allow_qa_fail:
        reason = "loudness: " + "; ".join(problems) if problems else "QA receipt status is fail"
        raise RuntimeError(reason + ". Fix the video or pass --allow-qa-fail")

    sheet_dst = out_dir / "contact-sheet.png"
    if sheet_src.resolve() != sheet_dst.resolve():
        shutil.copyfile(sheet_src, sheet_dst)
        if qa_receipt.sha256_file(sheet_dst) != sheet["sha256"]:
            raise RuntimeError("copied contact sheet hash mismatch")
    shutil.copyfile(cover, out_dir / cover_name)
    (out_dir / "01-title.txt").write_text(title, encoding="utf-8")
    (out_dir / "02-description.txt").write_text(description, encoding="utf-8")
    (out_dir / "03-pinned-comment.txt").write_text(pinned, encoding="utf-8")
    shutil.copyfile(video, out_dir / "04-video.mp4")

    if qa_receipt.sha256_file(out_dir / "04-video.mp4") != video_sha:
        raise RuntimeError("copied video hash mismatch")

    manifest_files = []
    for name in files + (["contact-sheet.png"] if (out_dir / "contact-sheet.png").is_file() else []):
        p = out_dir / name
        manifest_files.append({"file": name, "sha256": qa_receipt.sha256_file(p), "bytes": p.stat().st_size})

    warnings = []
    if not description.strip():
        warnings.append("description is empty")
    if not pinned.strip():
        warnings.append("pinned comment is empty")
    if cover_name != "00-cover.png":
        warnings.append(f"cover kept original format as {cover_name}; some platforms prefer PNG")

    receipt = {
        "schema": SCHEMA,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "platform": platform,
        "status": qa.get("status"),
        "published": False,
        "files": manifest_files,
        "video": {"file": "04-video.mp4", "sha256": video_sha,
                  "matches_qa_receipt": qa.get("video", {}).get("sha256") == video_sha,
                  **{k: qa.get("video", {}).get(k) for k in
                     ("duration_s", "width", "height", "fps", "video_codec", "audio")}},
        "cover": {"file": cover_name, **cover_info},
        "metadata": {"title_chars": len(title.strip()), "description_chars": len(description.strip()),
                     "pinned_comment_chars": len(pinned.strip())},
        "qa": {"source": qa_source, "status": qa.get("status"), "checks": qa.get("checks"),
               "loudness": qa.get("loudness"),
               "contact_sheet": "contact-sheet.png" if (out_dir / "contact-sheet.png").is_file() else None},
        "warnings": warnings,
        "note": "Local bundle only. Nothing was uploaded or published.",
    }
    (out_dir / "RECEIPT.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    return receipt


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Package a finished video into a standard release bundle (no upload).")
    p.add_argument("--video", required=True)
    p.add_argument("--cover", required=True)
    p.add_argument("--title")
    p.add_argument("--title-file")
    p.add_argument("--description")
    p.add_argument("--description-file")
    p.add_argument("--pinned-comment")
    p.add_argument("--pinned-comment-file")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--qa-receipt")
    p.add_argument("--platform", help="optional label recorded in RECEIPT.json (e.g. youtube)")
    p.add_argument("--expect", help="expected aspect when QA runs here: landscape | portrait | square")
    p.add_argument("--force", action="store_true")
    p.add_argument("--allow-qa-fail", action="store_true")
    args = p.parse_args(argv)
    try:
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise RuntimeError(f"{tool} not found")
        receipt = build_bundle(
            Path(args.video), Path(args.cover),
            read_text_arg(args.title, args.title_file, "title", True),
            read_text_arg(args.description, args.description_file, "description", False),
            read_text_arg(args.pinned_comment, args.pinned_comment_file, "pinned-comment", False),
            Path(args.out_dir), Path(args.qa_receipt) if args.qa_receipt else None,
            args.platform, args.expect, args.force, args.allow_qa_fail)
    except (OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(f"package_release: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"out_dir": args.out_dir, "status": receipt["status"],
                      "files": [f["file"] for f in receipt["files"]] + ["RECEIPT.json"],
                      "warnings": receipt["warnings"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
