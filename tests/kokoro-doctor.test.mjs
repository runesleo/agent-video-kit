import test from 'node:test'
import assert from 'node:assert/strict'
import { evaluateDoctor } from '../scripts/video-explainer.mjs'

const base = {
  platform: 'linux',
  node: { ok: true }, python: { ok: true }, ffmpeg: { ok: true }, ffprobe: { ok: true },
  remotion: { ok: true }, outputWritable: { ok: true },
}

test('doctor accepts the optional Kokoro backend when kokoro_onnx is importable', () => {
  const report = evaluateDoctor({ ...base, ttsBackend: 'kokoro', kokoro: { ok: true, modelsPresent: true } })
  assert.equal(report.ok, true)
  assert.equal(report.ttsMode, 'kokoro')
})

test('doctor warns when Kokoro models are not cached yet', () => {
  const report = evaluateDoctor({ ...base, ttsBackend: 'kokoro', kokoro: { ok: true, modelsPresent: false } })
  assert.equal(report.ok, true)
  assert.match(report.warnings.join('\n'), /first run downloads/)
})

test('doctor tells the user how to install Kokoro when it is missing', () => {
  const report = evaluateDoctor({ ...base, ttsBackend: 'kokoro', kokoro: { ok: false, modelsPresent: false } })
  assert.equal(report.ok, false)
  assert.match(report.actions.join('\n'), /requirements-kokoro\.txt/)
})

test('doctor still defaults to CosyVoice and does not pick Kokoro automatically', () => {
  const report = evaluateDoctor({ ...base, cosyVoice: { ok: false }, dashscope: { ok: false }, kokoro: { ok: true, modelsPresent: true } })
  assert.equal(report.ok, false)
  assert.notEqual(report.ttsMode, 'kokoro')
})
