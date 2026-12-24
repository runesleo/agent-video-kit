/**
 * ChartSlide — generic data chart rendered as animated SVG.
 *
 * Use when the deck needs a drop-in chart composition that draws real SVG
 * geometry (bars grow, line path reveals) rather than CSS/div stand-ins.
 *
 * script.json:
 *   {
 *     "type": "chart",
 *     "title": "Weekly retention",
 *     "subtitle": "Active users returning within 7 days",
 *     "chart": {
 *       "kind": "bar",
 *       "unit": "%",
 *       "decimals": 0,
 *       "items": [
 *         {"label": "W1", "value": 42},
 *         {"label": "W2", "value": 51, "tone": "accent"},
 *         {"label": "W3", "value": 47},
 *         {"label": "W4", "value": 58, "tone": "verified"}
 *       ]
 *     },
 *     "footnote": "Sample cohort · n=1,204"
 *   }
 *
 * `kind: "line"` uses the same `items` as ordered points and reveals an SVG path.
 * Supply at least one nonblank label and finite signed value. Decimal places
 * must be an integer from 0 to 100, the range supported by Number.toFixed.
 */
import React from "react";
import { AbsoluteFill, Easing, useCurrentFrame, useVideoConfig } from "remotion";
import { ChartFrame, DS } from "./chartBase";
import {
  ChartDatum,
  ChartKind,
  chartToneColor,
  chartYScale,
  DEFAULT_CHART_PLOT,
  layoutBars,
  linePoints,
  polylineLength,
  polylinePath,
  validateChart,
} from "./chartGeometry";

export type ChartItem = ChartDatum;

const NEUTRAL = "#3a4454";

const palette = {
  accent: DS.accent,
  invalid: DS.invalid,
  verified: DS.verified,
  neutral: NEUTRAL,
};

const easeGrow = Easing.out(Easing.cubic);

const useChartAnimation = (kind: ChartKind, count: number) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  // Sequence frames are zero-based. Hold the finished chart for the last 10%.
  const finish = Math.floor((durationInFrames - 1) * 0.9);
  const countFrames = Math.min(24, Math.ceil(finish * 0.6));
  const delay = (i: number) => kind === "line" ? 10 + i * 5 : 8 + i * 6;
  const delayScale = Math.min(1, (finish - countFrames) / delay(count - 1));
  const progress = (start: number) => {
    if (frame >= finish) return 1;
    return Math.max(0, Math.min(1, (frame - start * delayScale) / countFrames));
  };
  return { item: (i: number) => progress(delay(i)), path: progress(8) };
};

const SvgBar: React.FC<{
  item: ChartItem;
  layout: ReturnType<typeof layoutBars>[number];
  progress: number;
  unit: string;
  decimals: number;
}> = ({ item, layout, progress, unit, decimals }) => {
  const grow = easeGrow(progress);
  const counted = item.value * progress;
  const height = grow * layout.fullHeight;
  const y = item.value < 0 ? layout.y : layout.y + (layout.fullHeight - height);
  const color = chartToneColor(item.tone, palette);

  return (
    <g>
      <rect
        x={layout.x}
        y={y}
        width={layout.width}
        height={height}
        rx={10}
        ry={10}
        fill={color}
        opacity={0.92}
      />
      <text
        x={layout.x + layout.width / 2}
        y={y - 16}
        textAnchor="middle"
        fill={item.tone && item.tone !== "neutral" ? color : DS.muted}
        fontSize={28}
        fontWeight={800}
        fontFamily={DS.mono}
        opacity={grow}
      >
        {counted.toFixed(decimals)}
        {unit ? ` ${unit}` : ""}
      </text>
      <text
        x={layout.labelX}
        y={layout.labelY}
        textAnchor="middle"
        fill={DS.muted}
        fontSize={26}
        fontFamily={DS.sans}
        opacity={grow}
      >
        {item.label}
      </text>
    </g>
  );
};

const LinePoint: React.FC<{
  item: ChartItem;
  point: { x: number; y: number };
  progress: number;
  color: string;
  unit: string;
  decimals: number;
}> = ({ item, point, progress, color, unit, decimals }) => {
  const counted = item.value * progress;
  return (
    <g opacity={easeGrow(progress)}>
      <circle cx={point.x} cy={point.y} r={10} fill={color} />
      <text
        x={point.x}
        y={point.y - 22}
        textAnchor="middle"
        fill={DS.text}
        paintOrder="stroke"
        stroke={DS.canvas}
        strokeWidth={6}
        fontSize={26}
        fontWeight={700}
        fontFamily={DS.mono}
      >
        {counted.toFixed(decimals)}
        {unit ? ` ${unit}` : ""}
      </text>
      <text
        x={point.x}
        y={DEFAULT_CHART_PLOT.height - DEFAULT_CHART_PLOT.padBottom + 36}
        textAnchor="middle"
        fill={DS.muted}
        fontSize={26}
        fontFamily={DS.sans}
      >
        {item.label}
      </text>
    </g>
  );
};

const SvgLineChart: React.FC<{
  items: ChartItem[];
  points: ReturnType<typeof linePoints>;
  animation: ReturnType<typeof useChartAnimation>;
  unit: string;
  decimals: number;
}> = ({ items, points, animation, unit, decimals }) => {
  const d = polylinePath(points);
  const totalLen = Math.max(polylineLength(points), 1);
  const dashOffset = (1 - easeGrow(animation.path)) * totalLen;
  const color = chartToneColor(
    items.find((item) => item.tone && item.tone !== "neutral")?.tone ?? "accent",
    palette,
  );

  return (
    <g>
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={6}
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray={totalLen}
        strokeDashoffset={dashOffset}
      />
      {points.map((point, i) => (
        <LinePoint
          key={`${items[i].label}-${i}`}
          item={items[i]}
          point={point}
          progress={animation.item(i)}
          color={color}
          unit={unit}
          decimals={decimals}
        />
      ))}
    </g>
  );
};

export const ChartSlide: React.FC<{
  title: string;
  subtitle?: string;
  footnote?: string;
  slideNumber?: number;
  totalSlides?: number;
  bare?: boolean;
  kind?: ChartKind;
  items: ChartItem[];
  unit?: string;
  decimals?: number;
}> = ({
  title,
  subtitle,
  footnote,
  slideNumber,
  totalSlides,
  bare,
  kind = "bar",
  items,
  unit = "",
  decimals = 1,
}) => {
  validateChart(items, kind, unit, decimals);
  const plot = DEFAULT_CHART_PLOT;
  const scaleY = chartYScale(items, plot);
  const animation = useChartAnimation(kind, items.length);

  return (
    <AbsoluteFill>
      <ChartFrame
        title={title}
        subtitle={subtitle}
        footnote={footnote}
        slideNumber={slideNumber}
        totalSlides={totalSlides}
        bare={bare}
      >
        <svg
          viewBox={`0 0 ${plot.width} ${plot.height}`}
          width="100%"
          height="100%"
          role="img"
          aria-label={title}
          style={{ overflow: "visible" }}
        >
          {/* baseline */}
          <line
            x1={plot.padLeft}
            y1={scaleY(0)}
            x2={plot.width - plot.padRight}
            y2={scaleY(0)}
            stroke={DS.panel}
            strokeWidth={3}
          />
          {kind === "line" ? (
            <SvgLineChart
              items={items}
              points={linePoints(items, plot, scaleY)}
              animation={animation}
              unit={unit}
              decimals={decimals}
            />
          ) : (
            layoutBars(items, plot, scaleY).map((layout, i) => (
              <SvgBar
                key={`${items[i].label}-${i}`}
                item={items[i]}
                layout={layout}
                progress={animation.item(i)}
                unit={unit}
                decimals={decimals}
              />
            ))
          )}
        </svg>
      </ChartFrame>
    </AbsoluteFill>
  );
};
