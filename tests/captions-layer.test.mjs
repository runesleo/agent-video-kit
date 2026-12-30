import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import test from 'node:test'
import {compileFunction} from 'node:vm'
import * as layout from '../scripts/lib/interview-clip.mjs'

const file = new URL('../remotion/src/compositions/CaptionsLayer.tsx', import.meta.url)
const require = createRequire(file)
const ts = require('typescript')
const React = require('react')
const {renderToStaticMarkup} = require('react-dom/server')
const {outputText} = ts.transpileModule(readFileSync(file, 'utf8'), {
  fileName: file.pathname, compilerOptions: {module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true},
})

function render(captions, frame, props = {}) {
  const imports = {
    './interviewClipLayout': layout,
    remotion: {...require('remotion'), useCurrentFrame: () => frame,
      useVideoConfig: () => ({width: 1080, fps: 30})},
  }
  const exports = {}
  compileFunction(outputText, ['exports', 'require'])(exports, id => imports[id] ?? require(id))
  return renderToStaticMarkup(React.createElement(exports.CaptionsLayer, {captions, ...props}))
}

test('a one-frame cue is visible and replaced exactly at the next frame', () => {
  const cues = [{from: 5, to: 6, text: 'First'}, {from: 6, to: 10, text: 'Next'}]
  assert.equal(render(cues, 4), '')
  assert.match(render(cues, 5), /opacity:1[^>]*>.*First/)
  assert.doesNotMatch(render(cues, 6), /First/)
  assert.match(render(cues, 6), /Next/)
  assert.equal(render(cues, 10), '')
})

test('center placement retains the entrance transform', () => {
  const html = render([{from: 0, to: 30, text: 'Center'}], 3, {position: 'center'})
  assert.match(html, /translateY\(-50%\) scale\(/)
})

test('mixed captions keep spaces and joined emoji through wrapping', () => {
  const text = 'Hello 👩🏽‍💻 world again'
  const html = render([{from: 0, to: 60, text}], 30, {maxCharsPerLine: 8})
  const lines = [...html.matchAll(/>([^<>]+)<\/div>/g)].map(m => m[1])
  assert.equal(lines.join(' '), text)
  assert.ok(lines.length <= 3)
})
