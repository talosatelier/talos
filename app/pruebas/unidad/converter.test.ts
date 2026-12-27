// Converting a copy of a project from an earlier TALOS: how the main process launches `talos convert`, what it understands of
// its answer and how it stops it. With a fake `talos` (pruebas/convert-fake.mjs).
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after, afterEach } from 'node:test'
import { fileURLToPath } from 'node:url'
import { Converter, freeName, leftToDo } from '../../electron/converter.ts'
import type { Programas } from '../../electron/programas.ts'

const FAKE = fileURLToPath(new URL('../convert-fake.mjs', import.meta.url))
const base = mkdtempSync(join(tmpdir(), 'talos-convert-'))
after(() => rmSync(base, { recursive: true, force: true }))
// A test that fails halfway leaves its fake `talos` waiting to be stopped, and the file would never end.
const launched: Converter[] = []
afterEach(() => Promise.all(launched.splice(0).map((c) => c.parar())))
const alive = (pid: number) => { try { process.kill(pid, 0); return true } catch { return false } }
const until = async (f: () => boolean, what: string) => {
  for (let i = 0; i < 400; i++) {
    if (f()) return
    await new Promise((r) => setTimeout(r, 25))
  }
  assert.fail(`it did not come: ${what}`)
}

/** What there is to say when nothing is left to do by hand. */
const NOTHING = { links: [], loads: [], gate: [], names: [], leftovers: [], look: [] }

let n = 0
function bench(how = 'ok', o: { programs?: Partial<Programas>; env?: Record<string, string>; grace?: number } = {}) {
  const folder = join(base, String(n++))
  const project = join(folder, 'my robot ñ')
  mkdirSync(project, { recursive: true })
  const log = join(folder, 'log')
  writeFileSync(log, '')
  const programs = { talos: FAKE, python: '/usr/bin/python3', trabajadores: folder, ejecutores: join(folder, 'executors.json'), path: [], ...o.programs } as Programas
  const said: boolean[] = []
  const c = new Converter({
    programs: () => programs, env: { ...process.env, FAKE_CONVERT: how, FAKE_LOG: log, ...o.env }, tell: (x) => { said.push(x) }, grace: o.grace ?? 3000,
  })
  launched.push(c)
  return {
    c, project, target: join(folder, 'new one'), said, programs,
    calls: () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; args: string[]; executors: string | null }),
    /** What is in the folder, hidden files too: nothing half made can be left. */
    left: () => readdirSync(folder).filter((x) => !['my robot ñ', 'log'].includes(x)),
  }
}

test('it launches `talos convert PROJECT NEW_FOLDER --json` once, with the executors file of the app, and says it is done', async () => {
  const b = bench()
  assert.deepEqual(await b.c.convert(b.project, b.target), { done: true, stopped: false, ...NOTHING })
  assert.deepEqual(b.calls().map(({ args, executors }) => ({ args, executors })), [{ args: ['convert', b.project, b.target, '--json'], executors: b.programs.ejecutores }])
  assert.deepEqual([b.said, b.left(), b.c.hayVivos()], [[true, false], ['new one'], false])
})

test('a second one while the first is in progress does not start another job', async () => {
  const b = bench('slow')
  const first = b.c.convert(b.project, b.target)
  await until(() => b.calls().length === 1, 'the first')
  const second = await b.c.convert(b.project, b.target)
  assert.equal(second.done, false)
  assert.match((second as { why: string }).why, /Ya se está/)
  await b.c.parar()
  await first
  assert.equal(b.calls().length, 1)
})

for (const [how, why] of [
  ['problems', /no entiende.*part_1\.json: unknown field «x1» · part_2\.json.* · part_3\.json.* · y 2 más\.$/],
  ['code:not_set_up', /talos setup/],
  ['code:not_whole', /algo cambió mientras se copiaba/],
  ['code:no_space', /no queda sitio/],
  ['code:folder_exists', /ya hay algo con ese nombre/],
  ['code:one_from_tomorrow', /^In English: one_from_tomorrow\.$/],
  ['garbage', /no se entiende/],
  ['silent', /salida 9/],
  ['endless', /no se entiende/],
] as const) {
  test(`${how}: it is not done, it says why, and nothing is left`, async () => {
    const b = bench(how)
    const r = await b.c.convert(b.project, b.target)
    assert.equal(r.done, false)
    assert.match((r as { why: string }).why, why)
    assert.deepEqual([b.left(), b.said.at(-1), b.c.hayVivos()], [[], false, false])
  })
}

test('names that are one on the disk of the copy are said, in the language of the app', async () => {
  const b = bench('code:same_name', { env: { FAKE_PROBLEM_PATHS: 'a/Knee.stl,a/knee.stl' } })
  const { why } = (await b.c.convert(b.project, b.target)) as { why: string }
  assert.match(why, /mayúsculas.*a\/Knee\.stl · a\/knee\.stl\. .*otro disco/)
})

test('with a single problem nothing is counted', async () => {
  const b = bench('problems', { env: { FAKE_PROBLEMS: '1' } })
  const { why } = (await b.c.convert(b.project, b.target)) as { why: string }
  assert.match(why, /part_1\.json: unknown field «x1»\.$/)
  assert.doesNotMatch(why, /más/)
})

test('the links it leaves out are told, and only them: the rest was said before starting', async () => {
  const b = bench('ok', { env: { FAKE_LINKS: 'cad/lib model.step' } })
  assert.deepEqual(await b.c.convert(b.project, b.target), { done: true, stopped: false, ...NOTHING, links: ['cad/lib', 'model.step'] })
})

test('the loads files that need `simulate` again are told; a file copied without looking inside is not', async () => {
  const b = bench('ok', { env: { FAKE_LOADS: 'loads.json legs/standing.json' } })
  assert.deepEqual(await b.c.convert(b.project, b.target), { done: true, stopped: false, ...NOTHING, loads: ['loads.json', 'legs/standing.json'] })
})

test('what was accepted in the G-code and the warnings are told too, each in its sentence, as the terminal does', async () => {
  const b = bench('ok', { env: {
    FAKE_GATE: 'accepted.json', FAKE_LOADS: 'loads.json', FAKE_LINKS: 'cad/lib',
    FAKE_WARNINGS: 'names_old:cad/make.py names_old:make.sh report:REPORT.md missing:parts/a.step missing:parts/a.step one_from_tomorrow:x.json leftover:/w/.talos-convert-1-a',
  } })
  const r = await b.c.convert(b.project, b.target)
  assert.deepEqual(r, {
    done: true, stopped: false, links: ['cad/lib'], loads: ['loads.json'], gate: ['accepted.json'], names: ['cad/make.py', 'make.sh'],
    leftovers: ['/w/.talos-convert-1-a'], look: ['REPORT.md', 'parts/a.step', 'x.json'],
  })
  const said = leftToDo(r as Extract<typeof r, { done: true }>, '/w/copy')
  for (const words of [
    /^La copia está hecha, en \/w\/copy, menos un enlace/, /repite `simulate` y copia su huella nueva en loads\.json\./, /G-code[^.]*accepted\.json[^.]*`prints`/,
    /nombres de antes: cad\/make\.py · make\.sh\./, /REPORT\.md · parts\/a\.step · x\.json\. [^.]*`talos convert [^`]* --check` dice/, /\/w\/\.talos-convert-1-a/,
  ]) assert.match(said, words)
})

test('with nothing left to do by hand, not a word', () => {
  assert.equal(leftToDo(NOTHING, '/w/copy'), '')
})

test('without `talos`, or without its Python, nothing is launched and it says what is missing', async () => {
  for (const [programs, why] of [[{ talos: null }, /talos/], [{ python: null }, /Python.*«talos setup» en una terminal[^«]*$/]] as const) {
    const b = bench('ok', { programs })
    const r = await b.c.convert(b.project, b.target)
    assert.equal(r.done, false)
    assert.match((r as { why: string }).why, why)
    assert.deepEqual([b.calls(), b.left()], [[], []])
  }
})

test('a `talos` that does not start is said, and the next one can start', async () => {
  const b = bench()
  b.programs.talos = join(base, 'not-there', 'talos')
  const r = await b.c.convert(b.project, b.target)
  assert.match((r as { why: string }).why, /ENOENT/)
  b.programs.talos = FAKE
  assert.equal((await b.c.convert(b.project, b.target)).done, true)
})

test('stopped halfway: it tidies up, nothing is left alive or half made, and it is not a failure', async () => {
  const b = bench('slow')
  const r = b.c.convert(b.project, b.target)
  await until(() => b.calls().length === 1 && b.left().length === 1, 'that it starts')
  await b.c.parar()
  assert.deepEqual(await r, { done: false, stopped: true })
  assert.deepEqual([b.left(), alive(b.calls()[0]!.pid), b.c.hayVivos()], [[], false, false])
})

test('one that ignores being stopped is killed after the grace, and the folder with its final name never appears', async () => {
  const b = bench('stubborn', { grace: 300 })
  const r = b.c.convert(b.project, b.target)
  await until(() => b.calls().length === 1 && b.left().length === 1, 'that it starts')
  await b.c.parar()
  assert.deepEqual(await r, { done: false, stopped: true })
  assert.deepEqual([existsSync(b.target), alive(b.calls()[0]!.pid)], [false, false])
})

test('one that had just finished when it was stopped is done, and it says it was stopped', async () => {
  const b = bench('late')
  const r = b.c.convert(b.project, b.target)
  await until(() => b.calls().length === 1 && b.left().length === 1, 'that it starts')
  await b.c.parar()
  assert.deepEqual(await r, { done: true, stopped: true, ...NOTHING })
  assert.equal(existsSync(b.target), true)
})

test('the name it proposes is next to the project and free: the first that is not on the disk', async () => {
  const taken = new Set(['/a/robot-convertido', '/a/robot-convertido-2'])
  assert.equal(await freeName('/a/robot', async (r) => taken.has(r)), '/a/robot-convertido-3')
  assert.equal(await freeName('/b/robot', async (r) => taken.has(r)), '/b/robot-convertido')
  // A disk that does not answer does not hold it: the converter refuses a folder that is there.
  assert.equal(await freeName('/a/robot', async () => 'no_contesta'), '/a/robot-convertido')
  assert.equal(await freeName('/a/robot', async () => true), '/a/robot-convertido-9')
})
