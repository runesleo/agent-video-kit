/**
 * Pure SVG geometry helpers for the generic `chart` slide.
 * Kept free of Remotion/React so Node tests can assert path math without a renderer.
 */

export type ChartKind = "bar" | "line";

const CHART_TONES = ["accent", "invalid", "verified", "neutral"] as const;

export type ChartDatum = {
  label: string;
  value: number;
  tone?: (typeof CHART_TONES)[number];
  note?: string;
};

export type ChartPlotBox = {
  width: number;
  height: number;
  padLeft: number;
  padRight: number;
  padTop: number;
  padBottom: number;
};

export const DEFAULT_CHART_PLOT: ChartPlotBox = {
  width: 1600,
  height: 720,
  padLeft: 72,
  padRight: 48,
  padTop: 36,
  padBottom: 96,
};

export const chartToneColor = (
  tone: ChartDatum["tone"] = "neutral",
  palette: Record<(typeof CHART_TONES)[number], string>,
): string => {
  if (!CHART_TONES.includes(tone)) throw new Error("Unknown chart tone");
  return palette[tone];
};

/** Validate script.json at runtime, including tones unused by a line's stroke. */
export const validateChart = (
  items: ChartDatum[],
  kind: ChartKind,
  unit: string,
  decimals: number,
) => {
  if (!Array.isArray(items) || !items.length) {
    throw new Error("chart.items must be a nonempty array");
  }
  if (kind !== "bar" && kind !== "line") throw new Error("chart.kind must be bar or line");
  if (typeof unit !== "string") throw new Error("chart.unit must be a string");
  if (!Number.isInteger(decimals) || decimals < 0 || decimals > 100) {
    throw new Error("chart.decimals must be an integer from 0 to 100");
  }
  for (const [i, item] of items.entries()) {
    if (typeof item?.label !== "string" || !item.label.trim()) {
      throw new Error(`chart.items[${i}].label must be a nonempty string`);
    }
    if (!Number.isFinite(item.value)) {
      throw new Error(`chart.items[${i}].value must be finite`);
    }
    if (item.tone !== undefined && !CHART_TONES.includes(item.tone)) {
      throw new Error(`Unknown chart.items[${i}].tone`);
    }
  }
};

/** Largest magnitude for normalization, with a nonzero divisor for all-zero data. */
export const maxChartValue = (items: ChartDatum[]): number =>
  items.reduce((max, item) => Math.max(max, Math.abs(item.value)), 0) || 1;

/** Include zero and normalize before subtracting so opposite finite extremes fit. */
export const chartYScale = (items: ChartDatum[], plot: ChartPlotBox) => {
  const magnitude = maxChartValue(items);
  let min = 0;
  let max = 0;
  for (const { value } of items) {
    min = Math.min(min, value / magnitude);
    max = Math.max(max, value / magnitude);
  }
  const innerH = plot.height - plot.padTop - plot.padBottom;
  const span = max - min || 1;
  return (value: number) => plot.padTop + (1 - (value / magnitude - min) / span) * innerH;
};

export type BarLayout = {
  x: number;
  y: number;
  width: number;
  fullHeight: number;
  labelX: number;
  labelY: number;
};

/** Vertical bar slots inside an SVG plot box. */
export const layoutBars = (
  items: ChartDatum[],
  plot: ChartPlotBox = DEFAULT_CHART_PLOT,
  scaleY = chartYScale(items, plot),
): BarLayout[] => {
  const { width, height, padLeft, padRight, padBottom } = plot;
  const innerW = width - padLeft - padRight;
  const zeroY = scaleY(0);
  const n = Math.max(items.length, 1);
  const gap = Math.min(36, innerW / (n * 4));
  const barW = (innerW - gap * (n - 1)) / n;

  return items.map((item, i) => {
    const valueY = scaleY(item.value);
    const x = padLeft + i * (barW + gap);
    return {
      x,
      y: Math.min(zeroY, valueY),
      width: barW,
      fullHeight: Math.abs(valueY - zeroY),
      labelX: x + barW / 2,
      labelY: height - padBottom + 36,
    };
  });
};

/** Polyline points for a line chart (percent-complete grows the visible path). */
export const linePoints = (
  items: ChartDatum[],
  plot: ChartPlotBox = DEFAULT_CHART_PLOT,
  scaleY = chartYScale(items, plot),
): Array<{ x: number; y: number }> => {
  const { width, padLeft, padRight } = plot;
  const innerW = width - padLeft - padRight;
  const n = Math.max(items.length, 1);

  return items.map((item, i) => {
    const x = n === 1 ? padLeft + innerW / 2 : padLeft + (i / (n - 1)) * innerW;
    return { x, y: scaleY(item.value) };
  });
};

export const polylinePath = (points: Array<{ x: number; y: number }>): string => {
  if (points.length === 0) return "";
  return points
    .map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(2)} ${p.y.toFixed(2)}`)
    .join(" ");
};

/** Approximate polyline length for stroke-dasharray reveal animation. */
export const polylineLength = (points: Array<{ x: number; y: number }>): number => {
  let len = 0;
  for (let i = 1; i < points.length; i++) {
    const dx = points[i].x - points[i - 1].x;
    const dy = points[i].y - points[i - 1].y;
    len += Math.hypot(dx, dy);
  }
  return len;
};
