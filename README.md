# agent-video-kit · Video Explainer Kit

_Formerly `claude-video-kit`. Old links redirect here._

[![HOL registry trust and scan](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dleo%252Fvideo-explainer-kit%26metric%3Drelease)](https://hol.org/registry/plugins/leo%2Fvideo-explainer-kit)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**Build narrated, captioned 9:16 explainers and product demos with Claude Code, Codex, Cursor or another AI agent.**

Start with a brief, a script or an existing MP4. The `video-explainer` Skill can generate video directly, orchestrate your tools or run a local pipeline with TTS, caption alignment and Remotion. Check inputs before spending time on narration, then use review receipts to verify exactly which MP4 was approved.

<!-- Hero demo GIF pending (demo shot list #1). Once recorded, add: assets/cvk-hero-demo.gif -->
<!-- <p align="center"><img src="assets/cvk-hero-demo.gif" alt="Brief, storyboard, review receipt, narrated 9:16 video" width="420"></p> -->

**English** · [中文](./README.zh.md) · [Quickstart](#30-second-quickstart) · [中文快速上手](./README.zh-CN.md)

The local pipeline is reproducible. Bring your own model for direct video generation.

> **[v0.3.0-rc.3](https://github.com/runesleo/agent-video-kit/releases/tag/v0.3.0-rc.3) (public release candidate):** installable `video-explainer` Agent Skill. The `legacy_remotion` path requires an independent, script-hash-bound pre-render review; every strategy requires verification and an independent review bound to the exact final MP4. The Skill never uploads or publishes.

## 30-second quickstart

With Node.js 20+, npm and Python 3.10+ installed, run the last line from your clone. It creates a 16:9 project and checks the script and motion storyboard locally. No package install, API key or renderer is needed for this check.

```bash
git clone https://github.com/runesleo/agent-video-kit.git
cd agent-video-kit
npm run init -- --template explainer --dir out/lesson && npm run preflight -- out/lesson
```

Look for `Preflight PASS`. Edit the narration in `out/lesson/script.json` and the three corresponding scenes in `motion-storyboard.json`. Run `npm run preflight -- out/lesson` again after edits. For a Python-only trial, run `python3 scripts/preflight_check.py examples/video-explainer-demo`.

To generate files with Node.js alone, run `node scripts/kit-init.mjs --template shorts --dir out/short`. Run `npm run init -- --list` to see the templates. Use `shorts` for 9:16 or `chart` for a 16:9 bar chart. Choose a new `--dir` for each episode. A name collision stops initialization unless you pass `--force`, which replaces matching scaffold files, including the project README.

For a bilingual 9:16 interview, start with synced English and Chinese captions and a placeholder for footage. The [interview validator](docs/INTERVIEW_CLIP_QUICKSTART.md) needs the Remotion dependencies once.

```bash
npm run init -- --template interview-clip --dir out/interview
npm ci --prefix remotion
node scripts/validate-interview-clip.mjs --config out/interview/clip-config.json --srt out/interview/subtitles-bilingual.srt --strict
```

[Star the repository](https://github.com/runesleo/agent-video-kit) to find it again for your next episode. For a series, [Leo Labs](https://leolabs.me/workflows?utm_source=github&utm_medium=readme&utm_campaign=agent-video-kit&utm_content=init-en) offers a video workflow template and sample configuration, or remote setup of one workflow with a test run and handoff notes.

To render your first video, follow the manual setup below or paste this request into your agent.

> Set up agent-video-kit on this computer by following the official instructions at https://github.com/runesleo/agent-video-kit/blob/main/install.md.

The [setup instructions](./install.md) cover cloning the repo, installing rendering dependencies and the Skill, running the read-only doctor and making a no-key demo on macOS.

## Install as a plugin

- **Claude Code**: add the existing marketplace, then install its named entry:

  ```text
  /plugin marketplace add runesleo/x-reader
  /plugin install video-explainer-kit@runesleo
  ```

- **Codex**: `codex plugin marketplace add runesleo/x-reader`, then `codex plugin add video-explainer-kit@runesleo`

The existing [runesleo/x-reader](https://github.com/runesleo/x-reader) marketplace remains supported and pins release commits. To make the HOL directory's one-repository install route work, this same source repository also provides a single-entry compatibility marketplace (no second codebase):

```text
/plugin marketplace add runesleo/agent-video-kit
/plugin install video-explainer-kit@video-explainer
```

Both routes install the same `video-explainer-kit` source. For Skill-only installation, use `npx skills add` below. Neither route installs local rendering dependencies.

## Render the no-key demo on macOS

From the clone above, run these commands with Node.js 20+, npm, ffmpeg and ffprobe installed.

```bash
npm ci --prefix remotion
npx skills add runesleo/agent-video-kit --skill video-explainer
npm run doctor -- --demo
npm run demo   # macOS + built-in say only; writes a new timestamped demo folder

# npm scripts are thin wrappers — the underlying command works the same:
#   node scripts/video-explainer.mjs demo --output /tmp/video-explainer-first-success
```

The no-key `demo` exercises this local clone's Remotion fallback **on macOS**. It uses the built-in `say` voice and script-timed captions, writes a new timestamped output folder, checks a 1080×1920 MP4, and **does not** perform final-artifact review or qualify the video for publication. For real `legacy_remotion` projects, first prepare a motion storyboard, then run `review` and `render`; `fix`, `block`, missing, or stale receipts stop rendering. The eleven pre-render checks are judged by an independent reviewer — the tool enforces the recorded process, not the truth of those judgments. Direct/agent-orchestrated strategies may skip legacy intermediate files but must pass final MP4 review and release gates.

Use `npm run doctor` without `--demo` for your selected production backend: it follows `TTS_BACKEND`, defaulting to CosyVoice. Doctor checks local prerequisites and exported configuration; it does not authenticate with a provider or generate narration. See [setup and doctor](skills/video-explainer/references/setup-and-doctor.md).

> Editing scripts or compositions? Read [docs/DESIGN.md](docs/DESIGN.md) first — it's the design system contract.

## Check inputs and add an optional watermark

Before TTS, run `scripts/preflight_check.py` offline to check canvas settings, durations, narration pacing, local media paths and the structure of any `motion-storyboard.json`. Warnings allow the check to pass. Errors exit with code 2. Production storyboard and independent review gates still apply.

```bash
npm run preflight -- examples/video-explainer-demo
python3 scripts/preflight_check.py examples/video-explainer-demo/script.json --json
```

Check proposed settings with `--watermark-text`, `--watermark-opacity`, `--watermark-position` and `--watermark-backend`. **Watermarking is off by default.** To sign a rendered file, run this separate step before final QA and review.

```bash
python3 scripts/brand_watermark.py out/full.mp4 -o out/signed.mp4 --watermark-text "My Studio"
```

`--backend auto` uses ffmpeg’s `drawtext` when available. On builds without it, including some macOS Homebrew builds, Pillow draws a transparent PNG and ffmpeg composites it with `overlay`. Only this fallback needs `pip install Pillow`. Both paths copy audio unchanged. Use `--dry-run` to see the selected backend and `--font` to supply a CJK font. Verify and review the signed MP4.

## Final release gate

The canonical `video-release-gate` implementation now lives in this pipeline:
[`scripts/video_release_gate.py`](scripts/video_release_gate.py) and
[`config/video_quality_profile.json`](config/video_quality_profile.json).
Keep the pre-render receipt, `review-render`, and `verify-shorts`; then evaluate
the **final master after all edits**, with hash-bound QA and independent review.
`build-distribute-pack` requires a current release receipt and verifies it before
writing any handoff. Downstream uploaders must verify again immediately before an
authorized action. No uploader or automatic publication is added.

See [the complete evaluate → verify → handoff commands](docs/RELEASE_GATE.md).

## What you get

- **Guarded Remotion fallback** — once a project has the required storyboard and current pass receipt, `render` orchestrates TTS, alignment, metadata, and Remotion; use `npm run demo` for a keyless first run on macOS.
- **Metadata-driven timing** — slide durations computed from actual WAV length, no manual frame counting.
- **Composable slides** — `cover`, `text`, `code` compositions out of the box, each drop-in replaceable.
- **Explicit TTS backends** — `render.sh` defaults to CosyVoice (requires your DashScope key and cloned voice ID); Fish Audio is opt-in via `TTS_BACKEND=fish`, and local IndexTTS2 requires its own setup. The no-key demo deliberately uses macOS `say`.
- **Word-level captions** — faster-whisper produces frame-accurate caption tracks that burn into the render.
- **Remotion Studio hot reload** — iterate on compositions in React with live preview.

## How the deterministic Remotion fallback works

```
script.json ──▶ TTS ──▶ *.wav ──▶ Whisper align ──▶ captions.json
                                                            │
                                  build-metadata ◀──────────┘
                                         │
                                         ▼
                                  Remotion render ──▶ out/full.mp4
```

**Input** (`examples/my-first/script.json`):
```json
{
  "title": "My first AI video",
  "fps": 30,
  "width": 1080,
  "height": 1920,
  "slides": [
    { "type": "cover", "title": "Hello world", "subtitle": "in 10 seconds" },
    { "type": "text",  "text": "This is my first AI-rendered video.",
      "voice_text": "This is my first AI-rendered video." },
    { "type": "code",  "language": "ts",
      "code": "const video = await kit.render(script);",
      "voice_text": "One function call, one video file." }
  ]
}
```

**First run (macOS, no keys)**:
```bash
npm run demo
```

**Output**: `out/video-explainer-demo-*/out/full.mp4` — a 1080×1920 demo-quality vertical video. `examples/my-first/script.json` remains a legacy input example; calling `render.sh` directly on that example without the required motion storyboard is **not** a supported current first-run path.

## Setup

**Clone and install:**
```bash
git clone https://github.com/runesleo/agent-video-kit.git
cd agent-video-kit
cd remotion && npm install && cd ..
pip install -r scripts/requirements.txt
cp .env.example .env   # optional: only if you choose a provider that reads these settings
```

**AI coding agents:** start with the [Agent Skill](skills/video-explainer/SKILL.md) and [current quickstart](docs/quickstart.md). Production requires its documented storyboard/review/final-MP4 gates; do not treat old single-script examples as current first-run recipes.

## Requirements

- Node 20+
- Python 3.10+
- ffmpeg (`brew install ffmpeg`)
- **Keyless demo:** macOS built-in `say` (the `demo` command intentionally clears Fish credentials; it is not the Linux/Windows demo path).
- **Production Remotion narration:** default `cosyvoice` requires `DASHSCOPE_API_KEY`, `COSYVOICE_VOICE_ID`, and the `dashscope` Python package; optional Fish Audio requires its own key/voice and an explicitly set `TTS_BACKEND=fish` environment variable.
- (Optional) CUDA GPU if you separately configure local IndexTTS2.

Fish Audio is an optional provider, not a requirement for this kit. Its [signup link](https://fish.audio/?code=VCG6XOES4XIY2) is relevant only if you choose that backend.

That's it. No video editor, no recording gear, no timeline.

## Supported slide types

| Type | Purpose | Required fields | Optional fields |
|------|---------|----------------|----------------|
| `cover` | Opening / closing cards | `title` | `subtitle` |
| `text` | Narrated text slide | `text`, `voice_text` | `voice`, `textMode` (`"hero"` for big-font shorts hook), `textReveal` (`"spring"` \| `"typewriter"`), `accentColor` |
| `code` | Code-as-video blocks | `code`, `language`, `voice_text` | `voice` |
| `numberHero` | Big-number data hook (shorts) | `heroValue` | `heroLabel`, `heroBadge`, `heroPrefix`, `heroSuffix`, `heroAccentColor` |
| `chart` | Data as animated SVG (bar or line) | `title`, `chart.items` | `subtitle`, `footnote`, `chart.kind` (`"bar"` \| `"line"`), `chart.unit`, `chart.decimals`, `voice_text` |

**`voice_text`** is the narration script — kept separate from on-screen `text` so your voice-over can be more natural than what the slide shows. **`voice`** can override a per-slide provider voice where the selected backend supports it (including Fish Audio); do not assume the override behaves identically across backends.

Add your own slide type by dropping a new composition into `remotion/src/compositions/` and registering it in `Root.tsx`. See `docs/quickstart.md`.

## Shorts pipeline (vertical 9:16)

Phase 1 adds a vertical short-video pipeline: 1080×1920 canvas, dense motion, big text — built for YouTube Shorts / 抖音 / TikTok / 小红书 / B 站 Shorts. Set `"preset": "shorts"` in metadata to flip canvas + font scale in one place; render normally, then run `node scripts/verify-shorts.mjs <out.mp4> --format shorts --check-audio` for a technical preflight (9:16 canvas, recipe duration and shared release-gate audio rules). A 720×1280 vertical video is accepted with a resolution warning; scene-cut rhythm and opening-cut detection are review prompts, not hard failures or aesthetic scores. For longer vertical explainers, use `--format explainer`. Every final video still needs independent visual/factual review and the separate release gate before distribution. See [`docs/SHORTS_PIPELINE.md`](docs/SHORTS_PIPELINE.md) for slide-type schema, captions config, and rhythm guidance.

## Landscape 16:9, loudness, QA receipts and release bundles (v0.3.0 additions)

Optional post-render helpers. The default canvas stays vertical 9:16 (1080×1920), and the CosyVoice/Kokoro TTS backends are unchanged. All four scripts use only the Python standard library plus `ffmpeg`/`ffprobe`, never upload anything, and never publish.

**1. 16:9 landscape + −14 LUFS loudness**

```bash
# Render in 16:9: writes 1920x1080 @ 30fps into <project>/script.json (a "shorts" preset becomes "mid")
python3 scripts/canvas_format.py apply <project_dir> --format landscape
./scripts/render.sh <project_dir>

# Or convert a finished portrait MP4 to 16:9 (letterboxed by default; --mode crop to fill)
python3 scripts/canvas_format.py convert out/full.mp4 -o out/full-16x9.mp4

# Two-pass EBU R128 normalization, default -14 LUFS / -1.5 dBTP (same limits as the release gate)
python3 scripts/normalize_loudness.py out/full-16x9.mp4 -o out/full-16x9-norm.mp4
```

`normalize_loudness.py` copies the video stream and keeps the source sample rate (never above 48 kHz) and channel layout, because `loudnorm` can otherwise silently upsample to 192 kHz. It measures the output again and exits 1 if it is more than 1 LU from target. Use `--tp -1.0` if a platform only asks for −1.0 dBTP. Slide layouts were designed for 9:16, so review a landscape render's framing before shipping.

**2. Contact-sheet visual QA + `RECEIPT.json`**

```bash
python3 scripts/qa_receipt.py out/final.mp4 --out-dir qa/ --expect landscape --frames 12
```

Writes `qa/contact-sheet.png` (evenly spaced frames in a grid) and `qa/RECEIPT.json`, bound to the MP4 SHA-256. Checks: duration, resolution/aspect, fps, audio presence, black segments, and loudness (−14 ±1.5 LUFS, true peak ≤ −1.5 dBTP). Overall status is `pass`, `warn`, or `fail` (exit 1 on fail). This is an objective preflight; subtitle overlap, layout, facts and aesthetics still need a human look at the contact sheet and the independent review.

**3. Standard release bundle**

```bash
python3 scripts/package_release.py --video out/final.mp4 --cover cover.png \
  --title-file title.txt --description-file description.txt --pinned-comment-file pinned.txt \
  --qa-receipt qa/RECEIPT.json --out-dir release/<platform>
```

Writes `00-cover.png`, `01-title.txt`, `02-description.txt`, `03-pinned-comment.txt`, `04-video.mp4`, `contact-sheet.png` and a bundle `RECEIPT.json` with the SHA-256 of every file. A QA receipt made for a different video is rejected, QA `fail` blocks the bundle unless `--allow-qa-fail`, and existing bundles are not overwritten without `--force`. The bundle is for manual upload; nothing is published. The gated per-platform handoff in `build-distribute-pack.mjs` and the release gate are unchanged.

## Examples in this repo

- **`examples/my-first/`** — a legacy 3-slide `script.json` example, not a current production-ready project. For a first run, use the guarded `npm run demo` path.
- **`examples/schoger-demo/`** — the script behind [my first AI-generated short on X](https://x.com/runes_leo). A worked example of a real shipped video, kept for reference (assets not included, only the script).

## Historical verification (v0.1)

The original v0.1 release was end-to-end tested on macOS (Apple Silicon) with `examples/my-first`. This historical result is **not** a fresh-install acceptance test of all v0.3.0-rc.2 strategies. The shipped pipeline produces a **1080×1920 @ 30fps, 8 seconds, 442 KB** vertical mp4 — narration via Fish Audio (or `say` fallback if no API key), captions via Whisper, render via Remotion. See `docs/quickstart.md` for first-run notes (including China network setup).

## Historical limitations (v0.1; some may be superseded)

- **The `say` fallback is rough and never qualifies a demo for publication.** Without an API key the pipeline degrades to macOS `say`, which is fine for "does my pipeline run end-to-end" but ships with two real annoyances: (a) it can't disambiguate Chinese homographs, e.g. `行` in `一行代码` gets read as `háng` instead of `xíng`; (b) Whisper's `base` model struggles to align robotic synthetic voices, so captions drift by a beat. A better voice backend may help, but pronunciation and caption alignment still need explicit review.
- No automatic cover generator — covers are whatever the `cover` slide renders
- No B-roll / video clip support — slides are still-frame + audio + captions
- Single voice per video (per-slide voice override is in the schema but undertested)
- IndexTTS2 backend is a placeholder — script is documented, CUDA wiring is left to the user
- Chinese is the primary tested language; other languages work but captioning quality scales with Whisper model size (`base` → `medium` → `large-v3`)

## What's new in v0.2 — post-render pipeline

The v0.1 pipeline stopped at `out/full.mp4`. v0.2 adds the "every time you make
a video, you end up redoing this" steps into composable scripts you can chain
or compose; the release gate is mandatory before handoff:

- **`scripts/prepend-cover.sh`** — prepend a still-image cover clip (default
  3s) to the rendered video. Probes the main video's width/height/fps and
  matches them exactly so concat stays lossless. Falls back to re-encode only
  if codec params differ.
- **`scripts/shift-subtitles.py`** — shift every timestamp in an `.srt` by a
  fixed offset. Pair with `prepend-cover.sh` when you need captions to stay
  aligned after adding an intro.
- **`scripts/build-distribute-pack.mjs`** — emit per-platform upload packages
  (one of Bilibili / Xiaohongshu / Douyin per invocation) after release verification, with chapter timestamps derived
  from `metadata.json`. Supports a blacklist-based compliance pass that strips
  regulator-sensitive words while keeping brand names — stripping brands costs
  vertical-search discoverability.
- **Pre-render review gate** (historical v0.2 description; see the current [`video-explainer` Skill](skills/video-explainer/SKILL.md))
  — originally a manual convention, now enforced through a script-hash-bound review receipt for the legacy Remotion path. Have an independent reviewer read the
  script. TTS + render costs ~30 min per iteration; 5 min of review usually
  avoids 2 hours of rerun.

Historical v0.2 chained usage (not a current first-run recipe; current storyboard, review, and final-release gates still apply):

```bash
# 1. Render as usual (v0.1)
./scripts/render.sh examples/my-first

# 2. Prepend cover
./scripts/prepend-cover.sh \
  --cover my-cover.png \
  --video examples/my-first/out/full.mp4 \
  --duration 3 \
  --out examples/my-first/out/full-with-cover.mp4

# 3. Complete final QA/review and evaluate full-with-cover.mp4 (see docs/RELEASE_GATE.md).
# 4. Verify and build one platform's handoff; repeat with each platform's evidence.
node ./scripts/build-distribute-pack.mjs examples/my-first --intro-offset 3 \
  --platform bilibili --video examples/my-first/out/full-with-cover.mp4 \
  --cover examples/my-first/cover-bilibili.png \
  --release-receipt examples/my-first/VIDEO-RELEASE-GATE-bilibili.json
```

`shift-subtitles.py` is an optional utility for the case where you keep a
separate `.srt` file outside the v0.1 pipeline (e.g. exported from Whisper
and used as an overlay). The v0.1 pipeline burns captions during Remotion
render, so most users don't need it.

```bash
./scripts/shift-subtitles.py \
  --input path/to/captions.srt \
  --offset-seconds 3 \
  --output path/to/captions-with-intro.srt
```

Each script is self-contained and independently runnable — use the ones you
need, skip the rest.

## Roadmap

Help a creator go from an empty directory to a playable short video they can edit.

### Now

- [ ] Test the proposed initializer from a clean directory. Render the sample and verify that existing project files are protected.
- [ ] Render a chart and a before-and-after comparison in one sample. Check values, long captions, audio sync and readability at phone size.

Verify the same revision against these checks. Where a candidate already exists, test it before starting another implementation.

### Next

After two real uses, improve the step that costs creators the most time.

### Later

Require demand and cost evidence for generated media, multiple voices, browser editing or hosted rendering.

### Previous milestones and proposals

Unscheduled ideas below need evidence of demand.

**Pipeline**
- v0.3 — AI-generated B-roll clips (SDXL / video models for visual variety)
- v0.4 — Auto cover image generator (1080×1920, platform-aware)
- v0.5 — Multi-voice conversations (multiple voice IDs per script)

**Compositions**
- Chart slide (render data as animated SVG) — implemented as `chart`
- Diff slide (before/after comparison, Schoger-style)
- Diagram slide (Mermaid → animated reveal)

**Tooling**
- Web UI — non-coders can edit scripts in a browser
- `kit init` CLI — scaffold new video projects without copying examples

**API** (planned)
- REST endpoint for render-as-a-service — POST a script, receive an MP4

## Community & Contact

Leo is an independent AI and crypto developer building data and trading systems with Claude Code and Codex.

- Find demos and articles on X [@runes_leo](https://x.com/runes_leo) and [leolabs.me](https://leolabs.me).
- Follow [Leo Labs Alpha](https://t.me/runesgangalpha) for release notes or join the [Telegram group](https://t.me/runesgang) for discussion.
- For custom videos or pipeline setup, email [hello@leolabs.me](mailto:hello@leolabs.me) with `video-kit` in the subject and a short description of what you want to make.

## Data and network access

The kit runs on your machine. There is no telemetry, and nothing is sent to the author's servers. The offline demo (`node scripts/video-explainer.mjs demo`) uses the local macOS `say` voice and script-timed captions, so it calls no API.

When you render your own video, data goes only to the services you choose:

| What | Where it goes |
|---|---|
| Narration text, default `cosyvoice` backend | Alibaba Cloud DashScope (`wss://dashscope.aliyuncs.com`, or `DASHSCOPE_WS_URL`), with your `DASHSCOPE_API_KEY` |
| Narration text, `fish` backend | `api.fish.audio`, only if you set `FISH_AUDIO_API_KEY` and `FISH_AUDIO_VOICE_ID`; without them it falls back to the local `say` command |
| Narration text, `indextts2` backend | Nowhere: it runs your local IndexTTS2 checkout with network downloads turned off |
| Narration text and your voice reference audio, optional `scripts/modal_tts_batch.py` | Modal, only when you run it yourself with `modal run`; the Modal image clones `github.com/index-tts/index-tts` |
| Word-level caption alignment | Runs locally with faster-whisper, which downloads the Whisper model from Hugging Face on first use |
| Video rendering | Runs locally with Remotion, which downloads Chrome Headless Shell into `remotion/node_modules` on the first render |

Setup downloads dependencies you install yourself: Remotion and its packages from the npm registry (`npm ci --prefix remotion`), and the Python packages in `scripts/requirements.txt` (plus `dashscope` for CosyVoice) from PyPI.

TTS backends read credentials from their supported process environment; Fish Audio's script also attempts `.env` loading. Simply editing `.env` does **not** set `TTS_BACKEND` for `render.sh`. Credentials are used only when you explicitly choose the corresponding provider; the keyless demo clears Fish credentials.

Stored only on your machine: everything a render produces inside your project folder (`workspace/` audio and captions, `metadata.json`, `out/full.mp4`, review and gate receipts), demo output (`out/video-explainer-demo-*` in the kit, or the path you pass with `--output`), and model caches (Hugging Face cache for Whisper, Chrome Headless Shell under `remotion/node_modules`).

## License

MIT
