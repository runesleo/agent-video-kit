// Node 20 lacks native TypeScript loading. Compile the single import-free
// module in memory with the same compiler used by the Remotion project.
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'

const source = new URL('../../remotion/src/compositions/interviewClipLayout.ts', import.meta.url)
async function loadCore() {
  const ts = createRequire(source)('typescript')
  const {outputText} = ts.transpileModule(readFileSync(source, 'utf8'), {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  })
  return import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))
}
export const {validateClip, frameAt, visualWidth, wrapSubtitle, layoutClip, margins, captionTracks} = await loadCore()

function timestamp(value) {
  const match = /^(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(value)
  if (!match) return NaN
  const [, h, m, s, ms] = match.map(Number)
  return ((h * 60 + m) * 60 + s) * 1000 + ms
}

export function parseSrt(text) {
  const cues = [], errors = [], blockNumbers = []
  const body = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim()
  if (!body) return {cues, blockNumbers, errors: [{code: 'NO_CUES', message: 'Empty SRT file.'}]}
  body.split(/\n(?:[ \t]*\n)+/).forEach((block, i) => {
    const lines = block.split('\n').map(s => s.trim())
    if (/^\d+$/.test(lines[0])) lines.shift()
    const timing = /^(\S+?)\s*-->\s*(\S+)(?:\s+[A-Za-z]\w*:\S+)*$/.exec(lines.shift())
    const startMs = timestamp(timing?.[1]), endMs = timestamp(timing?.[2])
    if (![startMs, endMs].every(Number.isSafeInteger) || lines.some(line => line.includes('-->'))) {
      errors.push({cue: i + 1, code: 'SRT_TIMESTAMP', message: 'Use HH:MM:SS,mmm --> HH:MM:SS,mmm and separate cues with a blank line.'})
      return
    }
    const zh = [], en = []
    for (const line of lines) (/\p{Script=Han}/u.test(line) ? zh : en).push(line)
    if (!zh.length || !en.length)
      errors.push({cue: i + 1, code: 'EMPTY_CUE', message: 'Put Chinese and English on separate lines.'})
    blockNumbers.push(i + 1)
    cues.push({startMs, endMs, zh: zh.join(''), en: en.join(' ')})
  })
  return {cues, errors, blockNumbers}
}

export function parseConfig(text) {
  const value = JSON.parse(text.replace(/^\uFEFF/, ''))
  if (!value || typeof value !== 'object' || Array.isArray(value))
    throw new Error('Expected a JSON object with durationSeconds and optional cues.')
  return value
}
