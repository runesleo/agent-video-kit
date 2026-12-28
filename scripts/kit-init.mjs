#!/usr/bin/env node
import {lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync} from 'node:fs'
import {join, relative, resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {parseArgs} from 'node:util'

const root = fileURLToPath(new URL('../', import.meta.url))
const templates = {
  explainer: '16:9 narrated explainer',
  shorts: '9:16 vertical short',
  'interview-clip': '9:16 interview with English and Chinese captions',
  chart: '16:9 animated bar chart',
}
const usage = `Usage: npm run init -- [--template <name>] [--dir <path>] [--force]
       npm run init -- --list
Defaults to explainer in out/<name>. --force replaces matching scaffold files.`

function slidesProject(template) {
  const portrait = template === 'shorts'
  const chart = template === 'chart'
  const title = 'One second of video'
  const slides = [
    {type: 'cover', title, subtitle: '24 fps vs 30 fps', voice_text: 'How many frames fit in one second?'},
    {
      ...(chart ? {
        type: 'chart', title: 'Frames in one second',
        chart: {kind: 'bar', unit: ' frames', decimals: 0, items: [
          {label: '24 fps', value: 24}, {label: '30 fps', value: 30, tone: 'accent'},
        ]},
      } : {type: 'text', textMode: 'hero', textReveal: 'typewriter', text: '24 → 30 frames'}),
      voice_text: 'At thirty frames per second, you get six more frames than at twenty-four.',
    },
    {type: 'text', text: 'Still one second', voice_text: 'The frame count changes. The running time stays the same.'},
  ]
  const script = {
    title, preset: portrait ? 'shorts' : 'mid',
    width: portrait ? 1080 : 1920, height: portrait ? 1920 : 1080, fps: 30, slides,
  }
  const scenes = [
    {
      id: 'S01', duration_hint_s: 3, information_purpose: 'Fix the time window at one second.',
      visual_metaphor: 'A playhead travels from zero to one second.',
      motion_grammar: ['timeline'], why_motion_beats_card: 'The sweep establishes the pace of the comparison.',
    },
    {
      id: 'S02', duration_hint_s: 6, information_purpose: 'Compare frame counts at two rates.',
      visual_metaphor: chart ? 'Two bars grow from zero to 24 and 30.' : 'A counter advances from 24 to 30.',
      motion_grammar: [chart ? 'chart' : 'count'], why_motion_beats_card: 'The extra six frames appear in sequence.',
    },
    {
      id: 'S03', duration_hint_s: 4, information_purpose: 'Separate frame rate from duration.',
      visual_metaphor: 'Both playheads reach the finish line together.',
      motion_grammar: ['converge'], why_motion_beats_card: 'The simultaneous stop shows equal elapsed time.',
    },
  ].map(scene => ({...scene, three_d: {used: false}}))
  const storyboard = {schema: 'motion-storyboard/v1', title, scenes}
  return {
    folder: 'workspace',
    files: {
      'script.json': JSON.stringify(script, null, 2) + '\n',
      'motion-storyboard.json': JSON.stringify(storyboard, null, 2) + '\n',
    },
    guide: `Edit the slides and voice_text in script.json. ${chart ? 'Replace chart.items and the unit together. ' : ''}Keep each slide aligned with one scene in motion-storyboard.json.
The storyboard describes planned motion. Review it before narration and rendering.
The pipeline writes audio and captions to workspace/. See docs/quickstart.md for the review steps.`,
  }
}

function interviewProject() {
  const example = new URL('../examples/founder-interview-clip-9x16/', import.meta.url)
  const read = name => readFileSync(new URL(name, example), 'utf8')
  return {
    folder: 'media',
    files: {
      'clip-config.json': read('clip-config.json'),
      'subtitles-bilingual.srt': read('subtitles-bilingual.srt'),
    },
    guide: `The 78-second sample works without footage. Put your trimmed clip in media/ and set videoSrc to its filename with media/ as the public directory.
Edit the speaker, hook, durationSeconds and cues in clip-config.json. Remotion reads the JSON cues. Keep times and both languages in subtitles-bilingual.srt in sync.
Install the validator once with npm ci --prefix remotion. See docs/INTERVIEW_CLIP_QUICKSTART.md for SRT import and preview.`,
  }
}

function writeProject(dir, {folder, files}, force) {
  const stat = path => lstatSync(path, {throwIfNoEntry: false})
  if (stat(dir)?.isDirectory() && !relative(root, realpathSync(dir))) {
    throw new Error('Choose a project folder other than the kit root.')
  }
  // Check the entire plan before creating any files, including dangling links.
  for (const path of [dir, join(dir, folder)]) {
    const entry = stat(path)
    if (entry && !entry.isDirectory()) throw new Error(`Expected a directory without a symlink at ${path}`)
  }
  for (const name of Object.keys(files)) {
    const path = join(dir, name)
    const entry = stat(path)
    if (!entry) continue
    if (!force) throw new Error(`${path} exists. Choose another --dir or use --force.`)
    if (!entry.isFile() || entry.nlink !== 1) throw new Error(`Refusing to replace a link or special file at ${path}`)
  }
  mkdirSync(join(dir, folder), {recursive: true})
  for (const [name, data] of Object.entries(files)) {
    writeFileSync(join(dir, name), data, {flag: force ? 'w' : 'wx'})
  }
}

function main() {
  const {values, tokens} = parseArgs({tokens: true, options: {
    template: {type: 'string'}, dir: {type: 'string'}, force: {type: 'boolean'},
    list: {type: 'boolean'}, help: {type: 'boolean', short: 'h'},
  }})
  if (values.help) return console.log(usage)
  if (tokens.length !== Object.keys(values).length) throw new Error('Repeated or unexpected option')
  if (values.list) {
    for (const [name, description] of Object.entries(templates)) console.log(`${name}  ${description}`)
    return
  }
  const template = values.template ?? 'explainer'
  if (!Object.hasOwn(templates, template)) throw new Error('Unknown template. Use --list to see available names.')
  const target = values.dir ?? join('out', template)
  if (!target.trim()) throw new Error('--dir needs a path')
  const dir = resolve(target)

  const interview = template === 'interview-clip'
  const project = interview ? interviewProject() : slidesProject(template)
  // Commands are relative to the kit, even when invoked from another directory.
  const quotedPath = name => "'" + relative(root, join(dir, name)).replace(/^-/, './-').replaceAll("'", "'\\''") + "'"
  const check = interview
    ? `node scripts/validate-interview-clip.mjs --config ${quotedPath('clip-config.json')} --srt ${quotedPath('subtitles-bilingual.srt')} --strict`
    : `npm run preflight -- ${quotedPath('.')}`
  project.files['README.md'] = `# ${templates[template]}

${project.guide}

Run this check from the agent-video-kit root.

\`\`\`sh
${check}
\`\`\`
`
  writeProject(dir, project, values.force)
  console.log(`Created ${template} in ${dir}\n${project.guide}\n\nCheck from the kit root\n${check}`)
}

try {
  main()
} catch (error) {
  console.error(error.message + '\n' + usage)
  process.exitCode = 1
}
