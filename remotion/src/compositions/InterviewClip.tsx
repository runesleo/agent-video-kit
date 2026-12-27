import React, {useMemo} from "react";
import {AbsoluteFill, OffthreadVideo, staticFile, useCurrentFrame} from "remotion";
import {captionTracks, frameAt, validateClip, type InterviewProps, type Rect} from "./interviewClipLayout";

export const defaultInterview: InterviewProps = {
  durationSeconds: 78,
  cues: [{startMs: 0, endMs: 4000, zh: "第一位客户教会了我们什么？", en: "What did our first customer teach us?"}],
};

export function prepareInterview(props: InterviewProps) {
  // Editorial duration limits belong to the CLI and may be overridden there.
  const plan = validateClip(props, 0, Infinity);
  if (plan.layout.errors.length) {
    const issue = plan.layout.errors[0];
    throw new Error(`${issue.code}${issue.cue ? " cue " + issue.cue : ""}: ${issue.message}`);
  }
  return plan;
}

const band = (rect: Rect): React.CSSProperties => ({
  position: "absolute", ...rect, display: "flex", flexDirection: "column",
  justifyContent: "center", alignItems: "center", overflow: "hidden", whiteSpace: "pre",
});

const family = '"PingFang SC", "Noto Sans CJK SC", Arial, sans-serif';

// Cell counts are deterministic, but proportional fonts can have very wide
// capitals. Fit each already-wrapped line to its actual browser advance.
function Line({text, size, width, weight = 700}: {
  text: string; size: number; width: number; weight?: number;
}) {
  const factor = useMemo(() => {
    if (typeof document === "undefined") return 1;
    const ctx = document.createElement("canvas").getContext("2d");
    if (!ctx) return 1;
    ctx.font = `${weight} ${size}px ${family}`;
    return Math.min(1, width / Math.max(1, ctx.measureText(text).width));
  }, [text, size, weight, width]);
  return <div style={{fontSize: size, fontWeight: weight, lineHeight: 1.25, transform: `scaleX(${factor})`}}>{text}</div>;
}

export const InterviewClip: React.FC<InterviewProps> = (props) => {
  const frame = useCurrentFrame();
  const {layout, badge, hook, fps, durationInFrames} = useMemo(() => prepareInterview(props), [props]);
  const {rects: r, scale: s} = layout;
  const cue = props.cues.find(c => frame >= frameAt(c.startMs, fps) && frame < frameAt(c.endMs, fps));
  const mint = "#75ebc2";
  return (
    <AbsoluteFill style={{background: "radial-gradient(ellipse at 40% 32%, #1a353d, #091217 70%)", color: "#fafaf5", fontFamily: family}}>
      <div style={{...band(r.header), gap: 6 * s}}>
        {badge && <div style={{color: mint}}>
          <Line text={badge} size={30 * s} width={r.header.width} />
        </div>}
        {hook.map((line, i) => <Line key={i} text={line} size={56 * s} width={r.header.width} />)}
      </div>
      <div style={{...band(r.video), background: "#203c43", borderRadius: 24 * s}}>
        {props.videoSrc ? (
          <OffthreadVideo src={staticFile(props.videoSrc)} style={{width: "100%", height: "100%", objectFit: "cover"}} />
        ) : (
          <div style={{fontSize: 28 * s, color: mint, letterSpacing: 4 * s}}>INTERVIEW  /  PREVIEW</div>
        )}
        <div style={{position: "absolute", bottom: 0, left: 0, background: mint, height: 5 * s, width: (frame + 1) / durationInFrames * 100 + "%"}} />
      </div>
      <div style={{...band(r.subtitles), gap: 16 * s, background: "#061014b8", borderRadius: 24 * s}}>
        {cue && captionTracks(cue, props.primary ?? "zh", layout).map(({lang, lines, fontSize}, index) => (
          <div key={lang} lang={lang} style={{color: index ? "#bacfd3" : "#fff", textAlign: "center"}}>
            {lines.map((text, i) => <Line key={i} text={text} size={fontSize} weight={index ? 500 : 800} width={r.subtitles.width - 64 * s} />)}
          </div>
        ))}
      </div>
      {r.footer && props.footer && <div style={{...band(r.footer), color: "#99b7bb"}}>
        <Line text={props.footer} size={30 * s} width={r.footer.width} weight={500} />
      </div>}
    </AbsoluteFill>
  );
};
