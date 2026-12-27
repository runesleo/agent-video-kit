#!/usr/bin/env node
import {readFileSync} from 'node:fs'
import {parseArgs} from 'node:util'
import {parseConfig, parseSrt, validateClip} from './lib/interview-clip.mjs'

const help = `Usage: node scripts/validate-interview-clip.mjs --config <path> [--srt <path>]
  --platform x|shorts|reels|tiktok|generic   Override safe-zone preset
  --fps <n>                                 Override frames per second
  --min-duration <sec> --max-duration <sec> Duration window (default 60–120)
  --strict                                  Fail on warnings too
  --json                                    Print machine-readable diagnostics
  --help                                    Show usage
Supply config.cues or an SRT. When both are supplied they must match.`

function run() {
  const string = {type: 'string'}, boolean = {type: 'boolean'}
  const {values, tokens} = parseArgs({tokens: true, options: {
    config: string, srt: string, platform: string, fps: string,
    'min-duration': string, 'max-duration': string, strict: boolean, json: boolean, help: boolean,
  }})
  if (values.help) return console.log(help)
  if (tokens.length !== Object.keys(values).length) throw new Error('Repeated option')
  if (!values.config) throw new Error('--config <path> is required')
  function number(key, fallback) {
    if (values[key] === undefined) return fallback
    const n = Number(values[key])
    if (!Number.isFinite(n) || n <= 0) throw new Error('--' + key + ' requires a positive number')
    return n
  }
  const min = number('min-duration', 60), max = number('max-duration', 120)
  if (min > max) throw new Error('--min-duration exceeds --max-duration')
  const config = parseConfig(readFileSync(values.config, 'utf8'))
  if (values.platform !== undefined) config.platform = values.platform
  config.fps = number('fps', config.fps)
  const errors = []
  let blockNumbers
  if (values.srt !== undefined) {
    const parsed = parseSrt(readFileSync(values.srt, 'utf8'))
    errors.push(...parsed.errors)
    if (config.cues === undefined) {
      config.cues = parsed.cues
      blockNumbers = parsed.blockNumbers
    } else if (Array.isArray(config.cues) && !errors.length) {
      const index = parsed.cues.findIndex((cue, i) =>
        Object.keys(cue).some(key => cue[key] !== config.cues[i]?.[key]))
      if (index !== -1 || parsed.cues.length !== config.cues.length)
        errors.push({code: 'SRT_MISMATCH', cue: (index === -1 ? parsed.cues.length : index) + 1,
          message: 'Synchronize SRT timing and both tracks with config.cues.'})
    }
  }
  const {layout, fps, durationInFrames} = validateClip(config, min, max)
  // The SRT parser skips malformed blocks. Keep subsequent diagnostics
  // aligned with the original file, including warnings from the layout.
  if (blockNumbers) {
    for (const issue of [...layout.errors, ...layout.warnings]) {
      if (issue.cue) issue.cue = blockNumbers[issue.cue - 1]
    }
  }
  errors.push(...layout.errors)
  const {warnings, safe, rects} = layout
  const ok = !errors.length && !(values.strict && warnings.length)
  const summary = {fps, durationInFrames, cueCount: config.cues?.length ?? 0, platform: config.platform ?? 'generic'}
  if (values.json) console.log(JSON.stringify({ok, summary, safe, rects, errors, warnings}))
  else {
    for (const issue of [...errors, ...warnings])
      console.error(`${issue.code}${issue.cue ? ' (cue ' + issue.cue + ')' : ''}: ${issue.message}`)
    console.log(`${ok ? 'PASS' : 'FAIL'} · ${summary.cueCount} cues · ${durationInFrames} frames at ${fps} fps · ${errors.length} errors, ${warnings.length} warnings`)
  }
  process.exitCode = ok ? 0 : 1
}

try {
  run()
} catch (error) {
  const issue = {code: error.code === 'ENOENT' ? 'FILE_NOT_FOUND' : 'INPUT', message: error.message}
  if (process.argv.includes('--json')) console.log(JSON.stringify({ok: false, errors: [issue], warnings: []}))
  else console.error(issue.message + '\n' + help)
  process.exitCode = 2
}
