import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {join} from 'node:path'
import {compileFunction} from 'node:vm'
import test from 'node:test'
import * as core from '../scripts/lib/interview-clip.mjs'

const {parseSrt, parseConfig, layoutClip, margins, validateClip, visualWidth, wrapSubtitle, frameAt} = core
const example = 'examples/founder-interview-clip-9x16/'
const config = example + 'clip-config.json'
const srt = example + 'subtitles-bilingual.srt'
const fixture = parseConfig(readFileSync(config, 'utf8'))
const cue = {startMs: 0, endMs: 3000, zh: '你好。', en: 'Hello.'}
const codes = issues => issues.map(i => i.code)
const check = (cues, options = {}) => validateClip({durationSeconds: 78, cues, ...options}).layout

test('SRT handles BOM, CRLF, hours, cue settings and multiline tracks in either order', () => {
  const input = '\uFEFF1\r\n01:02:03,004 --> 01:02:07,500 line:80%\r\n你好\r\n世界。\r\nHello\r\nworld.\r\n\r\n2\r\n00:00:00.000 --> 00:00:03.000\r\nHello.\r\n你好。'
  const {errors, cues} = parseSrt(input)
  assert.deepEqual(errors, [])
  assert.deepEqual(cues, [{startMs: 3723004, endMs: 3727500, zh: '你好世界。', en: 'Hello world.'}, cue])
  assert.ok(codes(check(cues).errors).includes('CUE_ORDER'))
})

test('malformed SRT reports the block number without discarding later blocks', () => {
  for (const invalid of ['00:60:00,000', '00:00:60,000', '00:00:04,2', '-1', 'bad']) {
    const parsed = parseSrt(`1\n${invalid} --> 00:00:04,000\nOops\n错\n\n2\n00:00:00,000 --> 00:00:03,000\n你好。\nHello.`)
    assert.equal(parsed.errors[0].code, 'SRT_TIMESTAMP')
    assert.equal(parsed.errors[0].cue, 1)
    assert.deepEqual(parsed.cues, [cue])
  }
  for (const extra of [' 00:00:05,000', ' --> 00:00:05,000', '\nHello\n你好\n00:00:03,000 --> 00:00:05,000']) {
    assert.equal(parseSrt(`00:00:00,000 --> 00:00:03,000${extra}\nHello\n你好`).errors[0].code, 'SRT_TIMESTAMP')
  }
  assert.equal(parseSrt(' ').errors[0].code, 'NO_CUES')
  assert.equal(parseSrt('1\n00:00:00,000 --> 00:00:01,000').errors[0].code, 'EMPTY_CUE')
})

test('JSON retains order and rejects bad documents, cue shapes and missing tracks', () => {
  assert.throws(() => parseConfig('[]'))
  assert.throws(() => parseConfig('{'))
  assert.deepEqual(parseConfig('\uFEFF' + JSON.stringify({cues: [cue]})).cues, [cue])
  assert.equal(check([]).errors[0].code, 'NO_CUES')
  assert.deepEqual(codes(check([null, {...cue, en: '  '}]).errors), ['INVALID_CUE', 'EMPTY_CUE'])
  assert.equal(check([{...cue, startMs: '0'}]).errors[0].code, 'CUE_TIME')
})

test('cell counts distinguish punctuation, CJK, fullwidth digits, emoji clusters and combining accents', () => {
  assert.equal(visualWidth('ZH 42'), 5)
  assert.equal(visualWidth('测试，。９'), 10)
  assert.equal(visualWidth('👩🏽‍💻🇨🇳e\u0301'), 5)
})

test('Latin spacing survives mixed wraps and oversized URLs split only as needed', () => {
  assert.deepEqual(wrapSubtitle('Fix or block stops rendering', 12, 3).lines, ['Fix or block', 'stops', 'rendering'])
  assert.deepEqual(wrapSubtitle('试用 AI 2026', 7).lines, ['试用 AI', '2026'])
  const url = 'https://kit.example.com/12345'
  const wrapped = wrapSubtitle(url, 9, 4)
  assert.equal(wrapped.lines.join(''), url)
  assert.ok(wrapped.lines.every(line => visualWidth(line) <= 9))
  assert.equal(wrapped.overflow, false)
  assert.deepEqual(wrapSubtitle('a b c', 1), {lines: ['a','b'], overflow: true, truncated: true})
  assert.ok(check([{...cue, zh: '长'.repeat(50)}]).errors.some(e => e.code === 'SUBTITLE_OVERFLOW'))
})

test('closing punctuation travels with the previous character', () => {
  for (const mark of '，。！？、：；》」】）』〉…％”’〕〗〙〛］｝') {
    assert.deepEqual(wrapSubtitle('甲乙丙' + mark, 6).lines, ['甲乙', '丙' + mark])
  }
  assert.deepEqual(wrapSubtitle('甲乙…ABC', 6).lines, ['甲乙…', 'ABC'])
  assert.deepEqual(wrapSubtitle('ABCDEFG。', 4, 3).lines, ['ABCD', 'EF', 'G。'])
  assert.equal(wrapSubtitle('，，', 2).overflow, true)
  assert.equal(wrapSubtitle('你好！！', 6).overflow, false)
})

test('every preset scales its safe area and fits four separated bands at both resolutions', () => {
  for (const platform of ['x', 'generic', 'tiktok', 'reels', 'shorts']) {
    for (const width of [720, 1080]) {
      const height = width * 16 / 9
      const {errors, warnings, rects, safe} = layoutClip({width, height, platform, footer: 'Source'})
      assert.deepEqual([...errors, ...warnings], [])
      const {left, top, right, bottom: insetBottom} = margins[platform]
      const scale = width / 1080
      assert.deepEqual(safe, {left: left * scale, top: top * scale,
        width: width - left * scale - right * scale, height: height - top * scale - insetBottom * scale})
      assert.equal(rects.video.height, rects.video.width * 9 / 16)
      let bottom = safe.top
      for (const rect of Object.values(rects)) {
        assert.ok(rect.top >= bottom)
        bottom = rect.top + rect.height
      }
      assert.ok(bottom <= height - margins[platform].bottom * (width / 1080))
    }
  }
  assert.equal(layoutClip().rects.footer, undefined)
})

test('custom insets, touching edges, minimum spacing and invalid rectangles', () => {
  const layout = layoutClip({margins: {right: 200, left: 80}})
  assert.equal(layout.safe.width, 800)
  assert.equal(layoutClip({margins: {top: 0}}).warnings[0].code, 'CHROME')
  const {video} = layoutClip().rects
  const atGap = gap => layoutClip({bands: {subtitles: {top: video.top + video.height + gap}}}).errors
  assert.deepEqual(atGap(16), [])
  assert.equal(atGap(0)[0].code, 'BAND_PADDING')
  assert.equal(atGap(-1)[0].code, 'BAND_OVERLAP')
  for (const [props, code] of [
    [{width: 1920}, 'CANVAS_ASPECT'], [{margins: {top: -1}}, 'MARGINS'],
    [{margins: {bottom: 1100}}, 'OUT_OF_BOUNDS'], [{platform: 'constructor'}, 'PLATFORM'],
    [{bands: {video: {height: 400}}}, 'VIDEO_ASPECT'],
    [{bands: {header: {left: 59}}}, 'OUT_OF_BOUNDS'],
    [{bands: {subtitles: {height: 0}}}, 'INVALID_RECT'],
  ]) assert.ok(codes(layoutClip(props).errors).includes(code), code)
})

test('timeline catches negative, inverted, unordered, nested, overlapping and out-of-clip cues', () => {
  for (const startMs of [-1, 3000, 4000]) assert.equal(check([{...cue, startMs}]).errors[0].code, 'CUE_TIME')
  const {errors} = check([cue, {...cue, startMs: 2000, endMs: 2500}, {...cue, startMs: 1000, endMs: 79000}])
  for (const code of ['CUE_ORDER', 'CUE_OVERLAP', 'FRAME_OVERLAP', 'CUE_OUTSIDE']) assert.ok(codes(errors).includes(code))
})

test('half-open frame ranges use nearest frame at both rates', () => {
  for (const fps of [30, 60]) {
    assert.equal(frameAt(50, fps), fps === 30 ? 2 : 3)
    assert.equal(check([{...cue, endMs: 1}], {fps}).errors[0].code, 'ZERO_FRAMES')
    assert.deepEqual(check([{...cue, endMs: 1017}, {...cue, startMs: 1017}], {fps}).errors, [])
  }
  assert.equal(check([cue], {fps: 0}).errors[0].code, 'FRAME_RATE')
})

test('duration window is inclusive, with separate reading speed, gap and duration warnings', () => {
  for (const durationSeconds of [60, 120]) assert.deepEqual(check([cue], {durationSeconds}).errors, [])
  for (const durationSeconds of [59, 121]) assert.equal(check([cue], {durationSeconds}).errors[0].code, 'CLIP_DURATION')
  assert.deepEqual(check([{...cue, startMs: 56_000, endMs: 58_000,
    zh: '字'.repeat(14), en: 'one two three four five six seven'}],
    {durationSeconds: 60.0001}).warnings.map(w => [w.code, w.cue]), [['GAP', 1]])
  const {warnings} = check([{...cue, endMs: 500, zh: '快点读完。', en: 'Too fast.'},
    {...cue, startMs: 550, endMs: 9000}, {...cue, startMs: 13000, endMs: 15000}])
  for (const code of ['ZH_SPEED', 'EN_SPEED', 'GAP', 'FLICKER', 'CUE_DURATION']) assert.ok(codes(warnings).includes(code))
})

test('real composition switches both tracks at the frame boundary and supports English first', () => {
  const file = join(process.cwd(), 'remotion/src/compositions/InterviewClip.tsx')
  const require = createRequire(file)
  const ts = require('typescript')
  const React = require('react')
  const {renderToStaticMarkup} = require('react-dom/server')
  const {outputText} = ts.transpileModule(readFileSync(file, 'utf8'), {fileName: file, compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true,
  }})
  let frame = 119
  const imports = {remotion: {AbsoluteFill: 'main', useCurrentFrame: () => frame}, './interviewClipLayout': core}
  const exports = {}
  compileFunction(outputText, ['exports', 'require'])(exports, id => imports[id] ?? require(id))
  const render = () => renderToStaticMarkup(React.createElement(exports.InterviewClip, {...fixture, primary: 'en'}))
  const html = render()
  assert.match(html, /bakery/)
  assert.ok(html.indexOf('lang="en"') < html.indexOf('lang="zh"'))
  frame++
  assert.doesNotMatch(render(), /bakery/)
  assert.match(render(), /凌晨/)
})

function cli(...args) {
  const result = spawnSync(process.execPath, ['scripts/validate-interview-clip.mjs', ...args], {encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe']})
  assert.equal(result.signal, null)
  return result
}

test('CLI help and strict fixture, including frame-rate and platform overrides', () => {
  const help = cli('--help')
  assert.equal(help.status, 0)
  assert.match(help.stdout, /--config/)
  const result = cli('--config', config, '--srt', srt, '--strict', '--json', '--fps', '60', '--platform', 'x')
  assert.equal(result.status, 0, result.stderr + result.stdout)
  const report = JSON.parse(result.stdout)
  assert.equal(report.ok, true)
  assert.deepEqual(report.summary, {fps: 60, durationInFrames: 4680, cueCount: 20, platform: 'x'})
  assert.deepEqual([report.errors, report.warnings], [[], []])
  assert.equal(report.rects.header.top >= report.safe.top, true)
})

test('CLI diagnostics include file, option, config, SRT and strict warning failures', t => {
  const dir = mkdtempSync(join(process.cwd(), 'interview-test-'))
  t.after(() => rmSync(dir, {recursive: true, force: true}))
  const bad = join(dir, 'bad.json'), subs = join(dir, 'broken.srt')
  writeFileSync(bad, JSON.stringify({durationSeconds: 78, cues: [cue]}))
  writeFileSync(subs, '1\n00:00:72,100 --> 00:00:03,000\nHello\n你好')
  assert.equal(cli('--config', bad).status, 0)
  for (const [args, expected, code] of [
    [['--config', bad, '--strict'], 1, 'GAP'],
    [['--config', bad, '--srt', srt], 1, 'SRT_MISMATCH'],
    [['--config', bad, '--srt', subs], 1, 'SRT_TIMESTAMP'],
    [['--config', config, '--max-duration', '70'], 1, 'CLIP_DURATION'],
    [['--config', config, '--platform', 'oops'], 1, 'PLATFORM'],
    [['--config', config, '--fps', 'NaN'], 2, 'INPUT'],
    [['--config', config, '--min-duration', '130'], 2, 'INPUT'],
    [['--config', config, '--fps', '0'], 2, 'INPUT'],
    [['--config', config, '--config', config], 2, 'INPUT'],
    [['--bogus'], 2, 'INPUT'], [['--config'], 2, 'INPUT'],
    [['--config', join(dir, 'missing')], 2, 'FILE_NOT_FOUND'],
  ]) {
    const result = cli('--json', ...args)
    assert.equal(result.status, expected, result.stdout + result.stderr)
    const report = JSON.parse(result.stdout)
    assert.equal(report.ok, false)
    assert.ok(codes([...report.errors, ...report.warnings]).includes(code), code)
  }
})

test('CLI can use SRT alone for cues and preserves block numbers after a bad timestamp', t => {
  const dir = mkdtempSync(join(process.cwd(), 'interview-test-'))
  t.after(() => rmSync(dir, {recursive: true, force: true}))
  const props = join(dir, 'props.json'), broken = join(dir, 'broken.srt')
  writeFileSync(props, JSON.stringify({durationSeconds: 78}))
  const good = cli('--config', props, '--srt', srt, '--strict', '--json')
  assert.equal(good.status, 0, good.stdout + good.stderr)
  assert.equal(JSON.parse(good.stdout).summary.cueCount, fixture.cues.length)
  writeFileSync(broken, 'bad timestamp\nHello\n你好\n\n00:00:00,000 --> 00:00:00,001\nHello\n你好')
  const result = cli('--config', props, '--srt', broken, '--json')
  assert.equal(result.status, 1)
  const {errors, warnings} = JSON.parse(result.stdout)
  assert.deepEqual(errors.map(e => [e.code, e.cue]), [['SRT_TIMESTAMP', 1], ['ZERO_FRAMES', 2]])
  assert.equal(warnings.find(w => w.code === 'CUE_DURATION').cue, 2)
})
