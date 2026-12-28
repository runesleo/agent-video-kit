import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {linkSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, symlinkSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {fileURLToPath} from 'node:url'

const cli = fileURLToPath(new URL('../scripts/kit-init.mjs', import.meta.url))
const read = path => readFileSync(path, 'utf8')

function fixture(t) {
  const cwd = mkdtempSync(join(tmpdir(), 'kit-init-'))
  t.after(() => rmSync(cwd, {recursive: true, force: true}))
  return {cwd, init: (...args) => run(process.execPath, [cli, ...args], cwd)}
}

function run(command, args, cwd) {
  const result = spawnSync(command, args, {cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe']})
  assert.ifError(result.error)
  assert.equal(result.signal, null)
  return result
}

function success(result) {
  assert.equal(result.status, 0, result.stdout + result.stderr)
  return result.stdout
}

test('list describes all templates without creating a project', t => {
  const {cwd, init} = fixture(t)
  const names = success(init('--list')).trim().split('\n').map(line => line.split(' ')[0])
  assert.deepEqual(names, ['explainer', 'shorts', 'interview-clip', 'chart'])
  assert.deepEqual(readdirSync(cwd), [])
})

test('invalid inputs fail before writing', t => {
  const {cwd, init} = fixture(t)
  for (const args of [['--template', 'constructor'], ['--template', 'demo'], ['--dir'],
    ['--dir', '  '], ['--dir', 'a', '--dir', 'b'], ['--unknown'], ['extra']]) {
    assert.equal(init(...args).status, 1, args.join(' '))
  }
  assert.deepEqual(readdirSync(cwd), [])
})

for (const template of ['explainer', 'shorts', 'chart']) {
  test(`${template} creates a matching script and motion storyboard`, t => {
    const {cwd, init} = fixture(t)
    const dir = join(cwd, 'out', template)
    success(template === 'explainer' ? init() : init('--template', template))
    assert.ok(statSync(join(dir, 'workspace')).isDirectory())
    assert.match(read(join(dir, 'README.md')), /npm run preflight/)
    const script = JSON.parse(read(join(dir, 'script.json')))
    const board = JSON.parse(read(join(dir, 'motion-storyboard.json')))
    assert.deepEqual([script.width, script.height], template === 'shorts' ? [1080, 1920] : [1920, 1080])
    assert.ok(script.slides.every(slide => slide.voice_text.trim()))
    assert.equal(board.scenes.length, script.slides.length)
    if (template === 'chart') {
      const chart = script.slides.find(slide => slide.type === 'chart').chart
      assert.equal(chart.kind, 'bar')
      assert.ok(chart.items.length >= 2 && chart.items.every(item => Number.isFinite(item.value)))
    }
    const report = JSON.parse(success(run('python3', ['scripts/preflight_check.py', dir, '--json'])))
    assert.deepEqual(report.warnings, [])
    assert.equal(report.summary.storyboard_scenes, script.slides.length)
    success(run('python3', ['scripts/check_storyboard.py', dir]))
  })
}

test('interview config and bilingual SRT pass strict validation from a nested path', t => {
  const {cwd, init} = fixture(t)
  const path = "cuts/Leo's interview"
  success(init('--template', 'interview-clip', '--dir', path))
  const dir = join(cwd, path)
  assert.ok(statSync(join(dir, 'media')).isDirectory())
  assert.match(read(join(dir, 'README.md')), /--strict/)
  success(run(process.execPath, ['scripts/validate-interview-clip.mjs',
    '--config', join(dir, 'clip-config.json'), '--srt', join(dir, 'subtitles-bilingual.srt'), '--strict']))
})

test('a late collision leaves no partial project and force preserves unrelated files', t => {
  const {cwd, init} = fixture(t)
  const dir = join(cwd, 'draft')
  mkdirSync(dir)
  const guide = join(dir, 'README.md')
  writeFileSync(guide, 'my notes')
  assert.equal(init('--dir', dir).status, 1)
  assert.deepEqual(readdirSync(dir), ['README.md'])
  assert.equal(read(guide), 'my notes')
  success(init('--dir', dir, '--force'))
  const script = join(dir, 'script.json')
  const audio = join(dir, 'workspace', '00.wav')
  writeFileSync(script, 'edited')
  writeFileSync(audio, 'keep')
  assert.equal(init('--dir', dir).status, 1)
  assert.equal(read(script), 'edited')
  success(init('--dir', dir, '--force'))
  assert.ok(JSON.parse(read(script)).slides.length)
  assert.equal(read(audio), 'keep')
})

test('force refuses links and non-file collisions before replacing any file', t => {
  const {cwd, init} = fixture(t)
  const original = join(cwd, 'original')
  writeFileSync(original, 'keep')
  for (const create of [path => symlinkSync(original, path), path => linkSync(original, path), path => mkdirSync(path)]) {
    const dir = mkdtempSync(join(cwd, 'project-'))
    create(join(dir, 'README.md'))
    assert.equal(init('--dir', dir, '--force').status, 1)
    assert.deepEqual(readdirSync(dir), ['README.md'])
    assert.equal(read(original), 'keep')
  }
})
