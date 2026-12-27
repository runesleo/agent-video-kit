# Make a bilingual founder interview clip

Use `InterviewClip` to put a 60–120 second interview excerpt inside a vertical 9:16 frame with English and Chinese captions. The [example](../examples/founder-interview-clip-9x16/) runs without footage. It shows a placeholder, a progress bar and 20 timed caption pairs over 78 seconds.

## 1. Validate the example

Start at the repository root with Node.js 20+ and npm. Install the Remotion dependencies once. The validator uses the TypeScript compiler from that installation.

```bash
npm ci --prefix remotion
example=examples/founder-interview-clip-9x16
node scripts/validate-interview-clip.mjs \
  --config "$example/clip-config.json" \
  --srt "$example/subtitles-bilingual.srt" --strict
```

Expect `PASS · 20 cues · 2340 frames at 30 fps · 0 errors, 0 warnings`. This checks timing, text and geometry. It does not open the media or check the translation.

## 2. Preview in Remotion Studio

Run this from the repository root. The parentheses keep your shell in the same directory after Studio closes.

```bash
(cd remotion && npx remotion studio src/index.ts \
  --props=../examples/founder-interview-clip-9x16/clip-config.json)
```

Select **InterviewClip**. Scrub from frame 119 to 120 to see both languages change together. If Chinese glyphs appear as boxes, install a CJK font such as Noto Sans CJK SC on the preview and render machines, then restart Studio.

## 3. Prepare your own cut

Copy the example into a fresh working directory. Trim your source to the chosen excerpt first, with audio and video starting together at time zero. Replace the media path below with your own.

```bash
mkdir -p out/founder/media
cp examples/founder-interview-clip-9x16/{clip-config.json,subtitles-bilingual.srt} out/founder/
cp /path/to/trimmed-interview.mp4 out/founder/media/interview.mp4
```

Edit `out/founder/clip-config.json` and the copied SRT.

- Add `"videoSrc": "interview.mp4"` to the JSON object. The filename is relative to the public directory passed below. The video fills a 16:9 viewport, so check the crop if your source has a different aspect ratio.
- Set `durationSeconds` to the cut length and choose `fps` (default 30), `platform` and `primary` (`zh` by default, or `en` for English first). Keep the default 1080 × 1920 canvas or set both dimensions in exact 9:16.
- Replace the two-line `hook`, the one-line `speaker` / `source` badge and the optional one-line `footer`. Omit labels you don't need.
- Replace the sample `cues` with your timed translations. **Remotion reads the JSON cues.** Passing an SRT to the validator leaves your JSON unchanged. If you author in SRT, use the parser below to update the copied JSON after editing your labels and settings.

```bash
node --input-type=module <<'JS'
import {readFileSync, writeFileSync} from 'node:fs'
import {parseConfig, parseSrt} from './scripts/lib/interview-clip.mjs'
const path = 'out/founder/clip-config.json'
const config = parseConfig(readFileSync(path, 'utf8'))
const {cues, errors} = parseSrt(readFileSync('out/founder/subtitles-bilingual.srt', 'utf8'))
if (errors.length) throw new Error(JSON.stringify(errors))
writeFileSync(path, JSON.stringify({...config, cues}, null, 2) + '\n')
JS
```

## 4. Check, preview and render

Run each command from the repository root. Resolve validation issues before rendering. Stop Studio with Ctrl+C when you're done previewing.

```bash
node scripts/validate-interview-clip.mjs --config out/founder/clip-config.json \
  --srt out/founder/subtitles-bilingual.srt --strict

(cd remotion && npx remotion studio src/index.ts \
  --props=../out/founder/clip-config.json --public-dir=../out/founder/media)

(cd remotion && npx remotion render src/index.ts InterviewClip ../out/founder/interview.mp4 \
  --props=../out/founder/clip-config.json --public-dir=../out/founder/media)
```

Watch the exported MP4 with sound. Check the first and last words, the speaker's face, caption timing and the destination app's overlays on a phone.

## How the layout works

[InterviewClip](../remotion/src/compositions/InterviewClip.tsx) and the [Node adapter](../scripts/lib/interview-clip.mjs) share [one layout and timing module](../remotion/src/compositions/interviewClipLayout.ts). Remotion derives canvas size, frame rate and frame count from the props. The CLI adds the editorial duration window and optional SRT comparison.

The safe area excludes top navigation, the right engagement rail, bottom overlays and a left gutter. These editorial presets are starting points. Insets below are pixels at 1080 × 1920 and scale with canvas width.

| Platform | Top | Right | Bottom | Left |
| --- | ---: | ---: | ---: | ---: |
| `generic` (default) | 144 | 132 | 300 | 60 |
| `x` | 120 | 96 | 264 | 60 |
| `shorts` | 144 | 156 | 336 | 60 |
| `reels` | 192 | 144 | 384 | 60 |
| `tiktok` | 180 | 168 | 408 | 60 |

The centered stack contains a header, 16:9 video, subtitles and an optional footer. At design size, gaps default to 32 px with a 16 px minimum. For custom placement, set individual `margins` or override `left`, `top`, `width` and `height` in `bands.header`, `bands.video`, `bands.subtitles` or `bands.footer`. Overrides use actual canvas pixels. Moving one band leaves the others at their calculated positions. Inspect `--json` for the resulting rectangles.

## Subtitle format and checks

Save UTF-8 SRT with a blank line between blocks. An initial BOM, CRLF, optional numeric indices and either language order are supported.

```srt
1
00:00:00,000 --> 00:00:04,000
Our first customer was a bakery.
我们的第一个客户是一家面包店。

2
00:00:04,000 --> 00:00:08,400
I got there at four in the morning.
那天我凌晨四点就到了。
```

- Use at least two hour digits, minutes and seconds from 00 through 59, and exactly three millisecond digits. A decimal point also works. Each line containing Han characters goes to `zh`. Other lines go to `en`. Chinese lines concatenate and English lines join with a space. Keep each translation on its own line to avoid misclassifying mixed text.
- Each JSON cue has integer `startMs` and `endMs` plus nonempty `zh` and `en` strings. The first example spans 0 to 4000 ms. Sort by start time, keep cues inside the cut and allow adjacent cues to share an endpoint.
- The renderer wraps each track to at most two lines. Most CJK characters, fullwidth punctuation and emoji occupy two cells. Latin letters and spaces usually occupy one. Combining marks and joined emoji stay with their grapheme. Whitespace collapses to a single space between words. Oversized words can split at grapheme boundaries.
- The primary track is larger and has less room. The example allows 27 cells per primary line and 35 per secondary line. Keep closing punctuation such as `，。！？、》」）` with the preceding character. A leading closing mark or a third line triggers overflow.
- Aim for 0.8–7 seconds per cue, at most 7 Han characters/second and 3.5 whitespace-separated English words/second. Positive gaps under 100 ms between cues can flicker. Gaps over 2 seconds also warn, including at the beginning and end.
- Each endpoint rounds to `Math.round(ms * fps / 1000)`. The start frame is included and the end frame excluded. At 30 fps, 0–1 ms rounds to an empty range. Lengthen the cue and recheck at your delivery frame rate.

## Validator CLI

```text
node scripts/validate-interview-clip.mjs --config <path> [--srt <path>]
  [--platform <preset>] [--fps <n>] [--min-duration <sec>]
  [--max-duration <sec>] [--strict] [--json]
node scripts/validate-interview-clip.mjs --help
```

The npm alias is `npm run validate:interview -- <flags>`. Use each option once. Overrides apply only to that validation run. Save the intended platform and fps in the JSON before rendering.

| Option | Behavior |
| --- | --- |
| `--config <path>` | Required JSON object with `durationSeconds` and either inline `cues` or a separate SRT. |
| `--srt <path>` | Supplies missing cues. When both sources exist, count, order, millisecond timing and both parsed strings must match exactly. |
| `--platform <preset>` | Override with `x`, `shorts`, `reels`, `tiktok` or `generic`. |
| `--fps <n>` | Override with a positive finite frame rate. |
| `--min-duration <sec>` | Inclusive positive lower bound, default 60. |
| `--max-duration <sec>` | Inclusive positive upper bound, default 120. Must be at least the minimum. |
| `--strict` | Any warning also fails validation. Warnings retain their category. |
| `--json` | Print one JSON object on stdout. Use the direct Node command for pipelines. |
| `--help` | Print usage and exit without reading files. |

**Exit codes** are `0` for success or help, `1` for validation errors or strict warnings, and `2` for argument, file or JSON input failures. In text mode the summary goes to stdout and diagnostics to stderr.

A normal JSON report includes `ok`, `summary` (`fps`, `durationInFrames`, `cueCount`, `platform`), `safe`, `rects`, `errors` and `warnings`. Each issue has a `code`, a `message` and sometimes a one-based `cue`. Input failures return only `ok: false`, `errors` and `warnings`.

## Troubleshooting

| Diagnostic | Fix |
| --- | --- |
| `INPUT`, `FILE_NOT_FOUND` | Check relative paths, JSON syntax, repeated flags and numeric bounds. |
| `NO_CUES`, `EMPTY_CUE`, `SRT_TIMESTAMP` | Supply both languages, check timestamps and separate blocks with a blank line. |
| `SRT_MISMATCH` | Compare the first reported difference or regenerate JSON cues from the corrected SRT. |
| `CLIP_DURATION`, `CUE_OUTSIDE` | Match the cut length and rebase timestamps to the start of the excerpt. |
| `CUE_TIME`, `CUE_ORDER`, `CUE_OVERLAP`, `FRAME_OVERLAP` | Sort cues, remove negative or inverted ranges and trim overlapping endpoints. |
| `FRAME_RATE`, `ZERO_FRAMES` | Set a positive fps and ensure each cue spans at least one rounded frame. |
| `SUBTITLE_OVERFLOW`, `LABEL_OVERFLOW` | Shorten the wording or split a cue at a natural pause and retime both languages. |
| `ZH_SPEED`, `EN_SPEED`, `CUE_DURATION`, `GAP`, `FLICKER` | Condense translations, adjust timing and check pauses against the audio. |
| `CANVAS_ASPECT`, `VIDEO_ASPECT` | Use a vertical 9:16 canvas and a horizontal 16:9 video band. |
| `CHROME`, `OUT_OF_BOUNDS`, `BAND_OVERLAP`, `BAND_PADDING`, `BAND_SIZE` | Restore preset margins and default bands, then inspect `safe` and `rects` before adding overrides. |
