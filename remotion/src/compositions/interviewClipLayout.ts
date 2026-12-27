/// <reference lib="es2022.intl" />

// Design insets at 1080 × 1920. Order is top navigation, engagement
// rail, account/caption overlay and left gutter. These are editorial defaults.
export const margins = {
  generic: {top: 144, right: 132, bottom: 300, left: 60},
  x:       {top: 120, right: 96, bottom: 264, left: 60},
  shorts:  {top: 144, right: 156, bottom: 336, left: 60},
  reels:   {top: 192, right: 144, bottom: 384, left: 60},
  tiktok:  {top: 180, right: 168, bottom: 408, left: 60},
};

type Track = "zh" | "en";
export type Cue = {startMs: number; endMs: number; zh: string; en: string};
export type Rect = {left: number; top: number; width: number; height: number};
type Band = "header" | "video" | "subtitles" | "footer";
export type InterviewProps = {
  durationSeconds: number;
  cues: Cue[];
  width?: number;
  height?: number;
  fps?: number;
  platform?: keyof typeof margins;
  margins?: Partial<typeof margins.generic>;
  bands?: Partial<Record<Band, Partial<Rect>>>;
  primary?: Track;
  hook?: string;
  speaker?: string;
  source?: string;
  footer?: string;
  videoSrc?: string;
};
export type Issue = {code: string; message: string; cue?: number};

const segmenter = new Intl.Segmenter("en", {granularity: "grapheme"});
const wide = /[\p{Script=Han}\p{Script=Hangul}\p{Script=Hiragana}\p{Script=Katakana}\p{Emoji_Presentation}\u2e80-\u303f\uff01-\uff60\uffe0-\uffe6\ufe0f\u20e3]/u;
const closingMarks = "，。！？、：；》」】）』〉…％”’〕〗〙〛］｝";
const closing = new RegExp(`^[${closingMarks}]`, "u");
const closingTail = new RegExp(`[${closingMarks}]+$`, "u");
const glyphWidth = (s: string) => wide.test(s) ? 2 : 1;

// Units are half-em cells. Segment first so combining marks, flags and
// joined emoji never get split or charged once per code point.
export function visualWidth(text: string) {
  let width = 0;
  for (const {segment} of segmenter.segment(text)) width += glyphWidth(segment);
  return width;
}

export function wrapSubtitle(text: string, budget: number, maxLines = 2) {
  const tokens: {text: string; width: number; space: boolean}[] = [];
  let space = false;
  let latin = false;
  for (const {segment} of segmenter.segment(text.trim())) {
    if (/^\s/u.test(segment)) {
      space = true;
      continue;
    }
    const width = glyphWidth(segment);
    const last = tokens[tokens.length - 1];
    if (last && (closing.test(segment) || (!space && latin && width === 1))) {
      last.text += segment;
      last.width += width;
    } else {
      tokens.push({text: segment, width, space});
    }
    latin = width === 1 && (!closing.test(segment) || latin);
    space = false;
  }

  const lines: string[] = [];
  let line = "";
  let used = 0;
  let overflow = false;
  function append(piece: string, width: number, space: boolean) {
    if (line && used + Number(space) + width > budget) {
      lines.push(line);
      line = "";
      used = 0;
    }
    if (!line && closing.test(piece)) overflow = true;
    if (line && space) {
      line += " ";
      used++;
    }
    line += piece;
    used += width;
    if (used > budget) overflow = true;
  }
  for (const token of tokens) {
    if (token.width <= budget) {
      append(token.text, token.width, token.space);
    } else {
      // Keep the final glyph with its closing punctuation even for long URLs.
      const tail = token.text.match(closingTail)?.[0] ?? "";
      const body = token.text.slice(0, token.text.length - tail.length);
      const glyphs = Array.from(segmenter.segment(body), g => g.segment);
      if (glyphs.length) glyphs[glyphs.length - 1] += tail;
      else glyphs.push(tail);
      glyphs.forEach((g, i) => append(g, visualWidth(g), i === 0 && token.space));
    }
  }
  if (line) lines.push(line);
  const truncated = lines.length > maxLines;
  return {lines: lines.slice(0, maxLines), overflow: overflow || truncated, truncated};
}

const record = (v: unknown) => v !== null && typeof v === "object" && !Array.isArray(v);
const positive = (v: number) => Number.isFinite(v) && v > 0;

export function layoutClip(config: Partial<InterviewProps> = {}) {
  const errors: Issue[] = [], warnings: Issue[] = [];
  const {width = 1080, height = 1920, platform = "generic"} = config;
  if (![width, height].every(n => Number.isSafeInteger(n) && positive(n)) || width * 16 !== height * 9)
    errors.push({code: "CANVAS_ASPECT", message: "Use positive integer dimensions in exact 9:16."});
  const scale = positive(width) ? width / 1080 : 1;
  const validPlatform = typeof platform === "string" && Object.prototype.hasOwnProperty.call(margins, platform);
  if (!validPlatform) errors.push({code: "PLATFORM", message: "Choose " + Object.keys(margins).join(", ")});
  const preset = margins[validPlatform ? platform : "generic"];
  const inset = {...preset};
  const custom = config.margins === undefined ? {} : config.margins;
  if (!record(custom) || Object.keys(custom).some(k => !Object.prototype.hasOwnProperty.call(preset, k)))
    errors.push({code: "MARGINS", message: "Specify top/right/bottom/left margins in canvas pixels."});
  for (const key of Object.keys(preset) as (keyof typeof preset)[]) {
    const value = custom?.[key] === undefined ? preset[key] * scale : custom[key]!;
    if (!Number.isFinite(value) || value < 0)
      errors.push({code: "MARGINS", message: key + " margin must be non-negative."});
    else {
      inset[key] = value;
      if (value < preset[key] * scale)
        warnings.push({code: "CHROME", message: key + " margin is smaller than the platform inset."});
    }
  }
  const {left, top, right, bottom} = inset;
  const safe = {left, top, width: width - left - right, height: height - top - bottom};
  const gap = 32 * scale;
  const heights = {header: 204 * scale, video: safe.width * 9 / 16, subtitles: 332 * scale, footer: 84 * scale};
  const names: Band[] = ["header", "video", "subtitles"];
  if (config.footer || config.bands?.footer !== undefined) names.push("footer");
  const total = names.reduce((sum, name) => sum + heights[name], gap * (names.length - 1));
  let y = top + (safe.height - total) / 2;
  const rects = {} as Record<Exclude<Band, "footer">, Rect> & {footer?: Rect};
  const bands = config.bands === undefined ? {} : config.bands;
  if (!record(bands) || Object.keys(bands).some(k => !Object.prototype.hasOwnProperty.call(heights, k)))
    errors.push({code: "BANDS", message: "Expected header, video, subtitles or footer rectangles."});
  let previousBottom = -Infinity;
  for (const name of names) {
    const override = bands?.[name];
    const rect = {left, top: y, width: safe.width, height: heights[name], ...override};
    rects[name] = rect;
    y += heights[name] + gap;
    if ((override !== undefined && !record(override)) ||
        Object.keys(rect).some(k => !Object.prototype.hasOwnProperty.call(safe, k)) ||
        !Object.values(rect).every(Number.isFinite) || !positive(rect.width) || !positive(rect.height)) {
      errors.push({code: "INVALID_RECT", message: name + " needs finite coordinates and positive dimensions."});
      continue;
    }
    if (rect.left < left || rect.top < top || rect.left + rect.width > width - right + 1e-6 ||
        rect.top + rect.height > height - bottom + 1e-6)
      errors.push({code: "OUT_OF_BOUNDS", message: name + " extends beyond the safe zone."});
    if (rect.top < previousBottom)
      errors.push({code: "BAND_OVERLAP", message: name + " overlaps or precedes an earlier band."});
    else if (rect.top - previousBottom < 16 * scale - 1e-6)
      errors.push({code: "BAND_PADDING", message: "Leave at least " + 16 * scale + "px before " + name});
    previousBottom = Math.max(previousBottom, rect.top + rect.height);
    if (name === "video" && Math.abs(rect.height - rect.width * 9 / 16) > 0.5)
      errors.push({code: "VIDEO_ASPECT", message: "Use a 16:9 video viewport."});
    if (rect.width < 480 * scale || (name !== "video" && rect.height < heights[name]))
      errors.push({code: "BAND_SIZE", message: name + " is too small for this template."});
  }
  return {errors, warnings, safe, rects, scale, width, height};
}

export const frameAt = (ms: number, fps: number) => Math.round(ms * fps / 1000);

export function captionTracks(cue: Cue, primary: Track, layout: ReturnType<typeof layoutClip>) {
  const order: Track[] = primary === "en" ? ["en", "zh"] : ["zh", "en"];
  return order.map((lang, i) => {
    const fontSize = (i ? 40 : 52) * layout.scale;
    const budget = Math.floor((layout.rects.subtitles.width - 64 * layout.scale) / (fontSize * 0.56));
    return {lang, fontSize, budget, ...wrapSubtitle(cue[lang], budget)};
  });
}

export function validateClip(config: InterviewProps, min = 60, max = 120) {
  const layout = layoutClip(config);
  const {errors, warnings, rects, scale} = layout;
  const {fps = 30, durationSeconds, cues, primary = "zh"} = config;
  const durationMs = Math.round(durationSeconds * 1000);
  const durationInFrames = frameAt(durationMs, fps);
  if (!positive(fps) || !Number.isSafeInteger(durationInFrames) || durationInFrames < 1)
    errors.push({code: "FRAME_RATE", message: "Set a positive fps and a duration of at least one frame."});
  if (!positive(durationSeconds) || durationSeconds < min || durationSeconds > max)
    errors.push({code: "CLIP_DURATION", message: `Set durationSeconds between ${min} and ${max}.`});
  if (primary !== "zh" && primary !== "en")
    errors.push({code: "PRIMARY", message: "Set primary to zh or en."});
  for (const key of ["speaker", "source", "hook", "footer", "videoSrc"] as const) {
    if (config[key] !== undefined && typeof config[key] !== "string")
      errors.push({code: "PROP_TYPE", message: key + " must be a string."});
  }
  const badge = [config.speaker, config.source].filter(v => typeof v === "string" && v).join("  /  ");
  const hook = wrapSubtitle(typeof config.hook === "string" ? config.hook : "", Math.floor(rects.header.width / (32 * scale)));
  if (hook.overflow || visualWidth(badge) * 17 * scale > rects.header.width ||
      (rects.footer && typeof config.footer === "string" && visualWidth(config.footer) * 18 * scale > rects.footer.width))
    errors.push({code: "LABEL_OVERFLOW", message: "Shorten the hook (two lines), speaker/source or footer (one line)."});
  if (!Array.isArray(cues) || !cues.length)
    errors.push({code: "NO_CUES", message: "Supply a nonempty cues array or SRT."});

  let previousStart = -1, latestEnd = 0;
  if (Array.isArray(cues)) cues.forEach((item, index) => {
    const cue = index + 1;
    const error = (code: string, message: string) => errors.push({code, message, cue});
    const warn = (code: string, message: string) => warnings.push({code, message, cue});
    if (!record(item)) return error("INVALID_CUE", "Expected a cue object.");
    const {startMs, endMs, zh, en} = item;
    const validText = [zh, en].every(v => typeof v === "string" && v.trim());
    if (!validText) error("EMPTY_CUE", "Provide nonempty zh and en strings.");
    else for (const track of captionTracks(item, primary, layout)) {
      if (track.overflow)
        error("SUBTITLE_OVERFLOW", `Rephrase ${track.lang} to fit two lines of ${track.budget} cells without leading punctuation.`);
    }
    if (![startMs, endMs].every(Number.isSafeInteger) || startMs < 0 || endMs <= startMs)
      return error("CUE_TIME", "Use integer milliseconds with 0 <= startMs < endMs.");
    if (endMs > durationMs) error("CUE_OUTSIDE", "Cue ends after the clip.");
    const from = frameAt(startMs, fps), to = frameAt(endMs, fps);
    if (to <= from) error("ZERO_FRAMES", "Lengthen cue to cover at least one frame.");
    if (startMs < previousStart) error("CUE_ORDER", "Sort cues by startMs.");
    if (startMs < latestEnd) error("CUE_OVERLAP", "Start cue after the previous cue ends.");
    if (from < frameAt(latestEnd, fps)) error("FRAME_OVERLAP", "Overlapping frame ranges at " + fps + " fps.");
    const gap = startMs - latestEnd;
    if (previousStart >= 0 && gap > 0 && gap < 100) warn("FLICKER", "Close the " + gap + "ms gap.");
    if (gap > 2000) warn("GAP", "Check " + gap + "ms of missing captions before cue.");
    previousStart = startMs;
    latestEnd = Math.max(latestEnd, endMs);
    const seconds = (endMs - startMs) / 1000;
    if (seconds < 0.8 || seconds > 7) warn("CUE_DURATION", "Aim for 0.8 to 7 seconds per cue.");
    if (validText) {
      if ((zh.match(/\p{Script=Han}/gu)?.length ?? 0) > 7 * seconds) warn("ZH_SPEED", "Exceeds 7 Han characters/s.");
      if (en.trim().split(/\s+/).length > 3.5 * seconds) warn("EN_SPEED", "Exceeds 3.5 words/s.");
    }
  });
  if (latestEnd && durationMs - latestEnd > 2000)
    warnings.push({code: "GAP", message: "Check uncaptioned time at clip end."});
  return {layout, badge, hook: hook.lines, durationInFrames, fps};
}
