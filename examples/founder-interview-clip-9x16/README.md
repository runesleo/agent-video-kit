# Bilingual founder interview example

This 78-second TikTok preset shows 20 English/Chinese cue pairs at 30 fps on a 1080 × 1920 canvas. It uses a placeholder for the interview footage. No media download is needed.

From the repository root with Node.js 20+, install dependencies once and validate both files.

```bash
npm ci --prefix remotion
node scripts/validate-interview-clip.mjs \
  --config examples/founder-interview-clip-9x16/clip-config.json \
  --srt examples/founder-interview-clip-9x16/subtitles-bilingual.srt --strict
```

Expect 2340 frames, zero errors and zero warnings. Open Studio from the repository root.

```bash
(cd remotion && npx remotion studio src/index.ts \
  --props=../examples/founder-interview-clip-9x16/clip-config.json)
```

Select **InterviewClip** and scrub past four seconds to see both subtitles change. Studio uses the cues in `clip-config.json`. The validator checks them against `subtitles-bilingual.srt`.

See the [InterviewClip quickstart](../../docs/INTERVIEW_CLIP_QUICKSTART.md) to add footage, import edited subtitles and render an MP4.
