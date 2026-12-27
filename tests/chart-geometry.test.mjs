import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { compileFunction } from 'node:vm'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')

const charts = join(root, 'remotion/src/compositions/charts')
const require = createRequire(join(charts, 'ChartSlide.tsx'))
const ts = require('typescript')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')

// Compile the actual chart components, substituting just the Remotion clock.
function loadChartModule(fileName, imports = {}) {
  const source = readFileSync(join(charts, fileName), 'utf8')
  const { outputText } = ts.transpileModule(source, {
    fileName,
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
    },
  })
  const exports = {}
  compileFunction(outputText, ['exports', 'require'], { filename: fileName })(
    exports, (id) => imports[id] ?? require(id),
  )
  return exports
}

const mod = loadChartModule('chartGeometry.ts')
let frame, durationInFrames
const remotion = {
  ...require('remotion'),
  useCurrentFrame: () => frame,
  useVideoConfig: () => ({ fps: 30, durationInFrames }),
}
const { ChartSlide } = loadChartModule('ChartSlide.tsx', {
  remotion,
  './chartBase': loadChartModule('chartBase.tsx', { remotion }),
  './chartGeometry': mod,
})

function renderChart(props, duration = 45, at = duration - 1) {
  frame = at
  durationInFrames = duration
  return renderToStaticMarkup(React.createElement(ChartSlide, { title: 'Test', ...props }))
}

test('chart geometry helpers layout bars and draw polylines', () => {
  const {
    layoutBars,
    linePoints,
    polylinePath,
    polylineLength,
    maxChartValue,
    chartToneColor,
    DEFAULT_CHART_PLOT,
  } = mod

  assert.equal(maxChartValue([]), 1)
  assert.equal(maxChartValue([{ label: 'a', value: 0 }]), 1)
  assert.equal(maxChartValue([{ label: 'a', value: 12 }, { label: 'b', value: 4 }]), 12)

  const items = [
    { label: 'A', value: 50 },
    { label: 'B', value: 100 },
  ]
  const bars = layoutBars(items, DEFAULT_CHART_PLOT)
  assert.equal(bars.length, 2)
  assert.ok(bars[1].fullHeight > bars[0].fullHeight)
  assert.ok(bars[0].x >= DEFAULT_CHART_PLOT.padLeft)
  assert.ok(
    bars[1].x + bars[1].width <=
      DEFAULT_CHART_PLOT.width - DEFAULT_CHART_PLOT.padRight + 0.01,
  )

  const points = linePoints([
    { label: 'Q1', value: 10 },
    { label: 'Q2', value: 20 },
    { label: 'Q3', value: 15 },
  ])
  assert.equal(points.length, 3)
  const d = polylinePath(points)
  assert.match(d, /^M /)
  assert.match(d, / L /)
  assert.ok(polylineLength(points) > 0)

  const palette = {
    accent: '#a',
    invalid: '#i',
    verified: '#v',
    neutral: '#n',
  }
  assert.equal(chartToneColor('accent', palette), '#a')
  assert.equal(chartToneColor('invalid', palette), '#i')
  assert.equal(chartToneColor('verified', palette), '#v')
  assert.equal(chartToneColor('neutral', palette), '#n')
  assert.equal(chartToneColor(undefined, palette), '#n')
})

test('check_gate counts type=chart as a chart slide', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'chart-gate-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  await writeFile(join(dir, 'PREPRODUCTION-GATE.md'), [
    '| # | 画面 | type |',
    '|---|------|------|',
    '| 1 | 动画图表 | `chart` |',
    '',
  ].join('\n'))
  await writeFile(join(dir, 'script.json'), JSON.stringify({
    slides: [
      {
        type: 'chart',
        title: 'Retention',
        chart: {
          kind: 'bar',
          items: [
            { label: 'W1', value: 40 },
            { label: 'W2', value: 55, tone: 'accent' },
          ],
        },
      },
    ],
  }))

  const gate = join(root, 'scripts/check_gate.py')
  const result = spawnSync('python3', [gate, dir], { encoding: 'utf8' })
  assert.equal(result.status, 0, result.stderr || result.stdout)
  assert.match(result.stdout, /图表 1/)
  assert.match(result.stdout, /✅ chart/)
})

const data = (...values) => values.map((value, i) => ({ label: 'Q' + (i + 1), value }))

test('signed bars and line points share a zero baseline and stay inside the plot', () => {
  for (const values of [[-1, 1], [-3, -1], [0, 0], [-Number.MAX_VALUE, Number.MAX_VALUE]]) {
    const items = data(...values, 0)
    const points = mod.linePoints(items)
    const zero = points.at(-1).y
    const bars = mod.layoutBars(items)
    for (const [i, bar] of bars.entries()) {
      assert.ok(bar.fullHeight >= 0)
      assert.ok(bar.y >= 36 && bar.y + bar.fullHeight <= 624)
      assert.ok(points[i].y >= 36 && points[i].y <= 624)
      assert.equal(bar.y, Math.min(zero, points[i].y))
      assert.equal(bar.fullHeight, Math.abs(zero - points[i].y))
    }
  }
  const items = data(-1, 1)
  assert.deepEqual(mod.linePoints(items).map(p => p.y), [624, 36])
  const svg = renderChart({ items })
  assert.match(svg, /<line [^>]*y1="330"[^>]*y2="330"/)
  assert.match(svg, /<rect [^>]*y="330"[^>]*height="294"/)
  assert.match(svg, /<rect [^>]*y="36"[^>]*height="294"/)
  const growing = renderChart({ items }, 45, 18)
  const negative = growing.match(/<rect [^>]*y="330"[^>]*height="([^"]+)"/)
  assert.ok(negative && Number(negative[1]) > 0 && Number(negative[1]) < 294)
})

const invalidCharts = [
  {}, { items: [] }, { items: 'bad' }, { items: [null] },
  { items: data(1, null) }, { items: data(true) }, { items: data('5') },
  { items: [{ label: ' ', value: 1 }] },
  { items: [{ label: 'Q', value: 1, tone: 'url(#paint)' }] },
  { kind: 'line', items: [{ label: 'Q', value: 1, tone: 'accent' }, { label: 'R', value: 2, tone: 'bad' }] },
  { items: data(1), kind: 'pie' }, { items: data(1), unit: {} },
  ...[-1, 101, 1.5, '2'].map(decimals => ({ items: data(1), decimals })),
]

test('chart renderer rejects invalid data, precision and paint before drawing', () => {
  for (const chart of [...invalidCharts, { items: data(NaN) }, { items: data(Infinity) }]) {
    assert.throws(() => renderChart(chart), /chart\.(items|decimals|kind|unit)/)
  }
  assert.throws(() => mod.chartToneColor('url(#paint)', {}), /tone/)
})

for (const kind of ['bar', 'line']) {
  test(kind + ' finishes the SVG and every label within the slide', () => {
    const items = data(-42, 51.25, 47, 58)
    const props = { kind, items, decimals: 2, unit: '%' }
    for (const duration of [45, 12, 1, 90]) {
      const svg = renderChart(props, duration)
      const labels = [...svg.matchAll(/<text [^>]*>([^<]+ %)<\/text>/g)].map(m => m[1])
      assert.deepEqual(labels, ['-42.00 %', '51.25 %', '47.00 %', '58.00 %'])
      if (kind === 'line') assert.match(svg, /stroke-dashoffset="0"/)
    }
    assert.doesNotMatch(renderChart(props, 45, 12), /58\.00 %/)
    assert.match(renderChart({ ...props, items: data(...Array(15).fill(1), 99) }), /99\.00 %/)
  })
}

test('invalid charts cannot satisfy checklist or percentage gates', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'chart-gate-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const gate = join(root, 'scripts/check_gate.py')
  const check = (...flags) => spawnSync('python3', [gate, dir, ...flags], { encoding: 'utf8' })
  await writeFile(join(dir, 'script.json'), JSON.stringify({
    slides: [{ type: 'chart', chart: { items: data(0) } }, { type: 'chart' }],
  }))
  const noGate = check()
  assert.equal(noGate.status, 2)
  assert.match(noGate.stdout, /图表 1 \(50%\)/)
  assert.match(noGate.stderr, /第 2 镜：chart\.items/)

  for (const rule of ['| 1 | Chart | `chart` |', '100% 真实数据可视化']) {
    await writeFile(join(dir, 'PREPRODUCTION-GATE.md'), rule)
    for (const chart of [undefined, ...invalidCharts, { items: data('overflow') }]) {
      const script = JSON.stringify({ slides: [{ type: 'chart', chart }] })
      await writeFile(join(dir, 'script.json'), script.replace('"overflow"', '1e999'))
      const result = check()
      assert.equal(result.status, 2, script + result.stderr)
      assert.match(result.stdout, /图表 0 \(0%\)/)
      if (rule.startsWith('|')) assert.match(result.stdout, /❌ chart/)
      else assert.match(result.stderr, /100%/)
    }
    assert.equal(check('--warn').status, 0)
    await writeFile(join(dir, 'script.json'), JSON.stringify({
      slides: [{ type: 'chart', chart: { kind: 'line', items: data(-1, 1), decimals: 0 } }],
    }))
    assert.equal(check().status, 0)
  }
})
