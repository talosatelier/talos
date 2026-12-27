// The main process side of «Electronics» (electron/electronics.ts) with a stand-in program: what it launches, what it lets be read, and that
// it writes nothing in the project.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, symlinkSync, truncateSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test, { after } from 'node:test'
import { Electronics, type State } from '../../electron/electronics.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { readOpened } from '../../src/electronics/read.ts'
import { designOf, partOf } from '../electronics-design.mjs'

const STAND_IN = resolve(import.meta.dirname, '..', 'electronics-pega.mjs')
const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-electronics-')))
after(() => rmSync(base, { recursive: true, force: true }))
const alive = (pid: number) => { try { process.kill(pid, 0); return true } catch { return false } }
const until = async (f: () => boolean, what: string) => {
  for (let i = 0; i < 400; i++) {
    if (f()) return
    await new Promise((r) => setTimeout(r, 25))
  }
  assert.fail(`it did not come: ${what}`)
}

let n = 0
function bench(how: string, env: Record<string, string> = {}) {
  const folder = join(base, String(n++))
  const project = join(folder, 'project')
  mkdirSync(join(project, 'electronics'), { recursive: true })
  const log = join(folder, 'log')
  writeFileSync(log, '')
  const x = { project: project as string | null, later: 0 }
  const seen: State[] = []
  const previews = join(folder, 'data', 'electronics-preview')
  const e = new Electronics({
    donde: () => ({ programa: STAND_IN, carpeta: base }), env: { ...process.env, PEGA_ELECTRONICS: how, PEGA_REGISTRO: log, ...env }, proyecto: () => x.project, previewFolder: previews, avisar: (s) => seen.push(structuredClone(s)), plazoParar: 400, now: () => Date.now() + x.later,
  })
  const started = () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; order: string; args: string[] })
  const ended = () => until(() => e.ahora().estado === null, 'the end')
  const save = (id: string, design: unknown) => writeFileSync(join(project, 'electronics', `${id}.json`), typeof design === 'string' ? design : JSON.stringify(design))
  return { e, x, project, previews, seen, started, ended, save }
}
const EXAMPLE = { do: 'open', design: { source: 'example', id: 'leg' } } as const
const OWN = { do: 'open', design: { source: 'project', id: 'mine' } } as const
const code = (r: unknown) => (r as { codigo?: string }).codigo

test('what it can do; if it is not there, does not answer or is of another version, nothing and why', async () => {
  const good = await bench('good').e.quePuede()
  assert.deepEqual([good.why, good.electronics?.examples.map((x) => x.id)], [null, ['leg']])
  assert.deepEqual(await bench('no_module').e.quePuede(), { electronics: null, why: 'los programas de TALOS de este equipo son de antes de la electrónica y no saben abrir sus diseños. Ejecuta «talos setup» en una terminal para ponerlos al día y vuelve aquí.' })
  assert.match((await bench('other').e.quePuede()).why!, /\(version\)/)
  const mute = bench('mute')
  const e = new Electronics({ ...mute.e.d, plazoPreguntar: 2000 })
  assert.deepEqual(await e.quePuede(), { electronics: null, why: 'el programa que lee los diseños de electrónica no contesta.' })
  await until(() => !alive(mute.started()[0]!.pid), 'the one that does not answer, stopped')
})

test('an example is opened: it is left outside the project, its files are read by name, and the one before is cleared', async () => {
  const { e, project, previews, seen, started, ended } = bench('good')
  assert.deepEqual(await e.do(EXAMPLE), { ok: true })
  await ended()
  assert.deepEqual(e.ahora(), { estado: null, fallo: null, hecho: { ...EXAMPLE, sha256: null, turn: 1 } })
  assert.deepEqual(seen.flatMap((s) => (s.estado?.fase ? [s.estado.fase] : [])), ['reading', 'mechanics', 'checking', 'saving'])
  const design = await e.read({ file: 'design.json' })
  assert.ok(design.ok)
  assert.equal(readOpened(JSON.parse(Buffer.from(design.bytes).toString('utf8'))).design.id, 'leg')
  for (const file of ['shell.stl', 'adafruit-4754-bno085.glb']) assert.equal((await e.read({ file })).ok, true, file)
  assert.deepEqual([readdirSync(project), readdirSync(join(project, 'electronics'))], [['electronics'], []])
  const first = readdirSync(previews)
  await e.do(EXAMPLE)
  await ended()
  await until(() => readdirSync(previews).length === 1, 'the one before, cleared')
  assert.notDeepEqual(readdirSync(previews), first)
  assert.equal(e.ahora().hecho?.turn, 2)
  // The program is told where the project is, and what to open, with no path of the page in between.
  const { args } = started().at(-1)!
  assert.deepEqual([args[args.indexOf('--project') + 1], JSON.parse(args[args.indexOf('--request') + 1]!)], [project, EXAMPLE])
})

test('a design of the project: it carries the fingerprint of its file, and the list says if it has changed', async () => {
  const { e, ended, save, project } = bench('good')
  save('mine', designOf({ id: 'mine' }))
  save('half', '{"format": "talos-electr')
  writeFileSync(join(project, 'electronics', 'Not a name.json'), '{}')
  const hash = () => createHash('sha256').update(readFileSync(join(project, 'electronics', 'mine.json'))).digest('hex')
  assert.deepEqual(await e.do(OWN), { ok: true })
  await ended()
  assert.deepEqual(e.ahora().hecho, { ...OWN, sha256: hash(), turn: 1 })
  const list = await e.list()
  assert.deepEqual(list.designs.map((d) => [d.id, d.name?.es ?? null]), [['half', null], ['mine', 'Una pierna']])
  assert.equal(list.designs[1]!.sha256, hash())
  const before = hash()
  save('mine', designOf({ id: 'mine', built: true }))
  assert.notEqual((await e.list()).designs[1]!.sha256, before)
})

test('the parts a project brings: they are not designs, and a design is another one when any that it names changes, comes or goes', async () => {
  const { e, ended, save, project } = bench('good')
  const design = designOf({ id: 'mine' })
  design.components[0]!.part = 'my-board'
  save('mine', design)
  save('other', designOf({ id: 'other' }))
  const parts = join(project, 'electronics', 'parts')
  const now = async () => Object.fromEntries((await e.list()).designs.map((d) => [d.id, d.sha256]))
  const without = await now()
  mkdirSync(parts)
  writeFileSync(join(parts, 'my-board.json'), JSON.stringify(partOf('moteus-c1')))
  writeFileSync(join(parts, 'spare.json'), '{}')
  const first = await now()
  assert.deepEqual(Object.keys(first), ['mine', 'other'], 'what is in the folder of the parts is not a design')
  assert.notEqual(first.mine, without.mine)
  assert.equal(first.other, without.other, 'one that does not name it is the same')
  await e.do(OWN)
  await ended()
  assert.equal(e.ahora().hecho!.sha256, first.mine, 'opened and listed, the same fingerprint')
  writeFileSync(join(parts, 'spare.json'), '{ }')
  assert.deepEqual(await now(), first)
  writeFileSync(join(parts, 'my-board.json'), `${JSON.stringify(partOf('moteus-c1'))} `)
  assert.notEqual((await now()).mine, first.mine)
  // A part that cannot be read does not hide its design, nor hang the list.
  rmSync(join(parts, 'my-board.json'))
  symlinkSync('/dev/zero', join(parts, 'my-board.json'))
  assert.match((await now()).mine!, /^[0-9a-f]{64}$/)
})

test('what the program does not manage is said with its words, in the language of the window', async () => {
  for (const [how, what] of [['fails', /^El diseño no se puede leer: wires\[3\]\.awg\.$/], ['garbage', /cortado antes de acabar/], ['quiet', /cortado antes de acabar \(0\)/], ['odd', /no se entiende lo que ha contestado/]] as const) {
    const { e, ended } = bench(how)
    await e.do(EXAMPLE)
    await ended()
    assert.match(e.ahora().fallo!.texto, what, how)
    assert.deepEqual([e.ahora().hecho, (await e.read({ file: 'design.json' })).ok], [undefined, false], how)
  }
  ponerIdioma('en')
  try {
    const { e, ended } = bench('good')
    await e.do({ do: 'open', design: { source: 'project', id: 'none' } })
    await ended()
    assert.deepEqual([e.ahora().fallo!.texto, e.ahora().fallo!.codigo], ['There is no design “none”.', 'no_design'])
  } finally {
    ponerIdioma('es')
  }
})

test('one that fails takes nothing away from the one that is open', async () => {
  const { e, ended } = bench('good')
  await e.do(EXAMPLE)
  await ended()
  await e.do({ do: 'open', design: { source: 'project', id: 'none' } })
  await ended()
  assert.ok(e.ahora().fallo)
  assert.equal((await e.read({ file: 'design.json' })).ok, true)
})

test('what is not a design, or a file of the contract, is not asked for', async () => {
  const { e, started, ended } = bench('good')
  for (const x of [null, {}, { do: 'make' }, { do: 'open' }, { do: 'open', design: { source: 'example', id: '../x' } }, { do: 'open', design: { source: 'disk', id: 'leg' } }, { do: 'open', design: { source: 'project', id: '' } }]) assert.equal(code(await e.do(x)), 'peticion_mala', JSON.stringify(x))
  assert.deepEqual(started(), [])
  await e.do(EXAMPLE)
  await ended()
  for (const file of ['../log', 'other.json', '/etc/passwd', 'a/b.stl', '.stl', 'x.stl/..', 7, undefined]) assert.equal(code(await e.read({ file })), 'peticion_mala', String(file))
  assert.equal(code(await e.read({ file: 'gone.stl' })), 'no_esta')
})

test('it does not read through links, from pipes, nor more than the most', async () => {
  const { e, ended, previews, project } = bench('good')
  await e.do(EXAMPLE)
  await ended()
  const folder = join(previews, readdirSync(previews)[0]!)
  writeFileSync(join(project, 'secret'), 'x')
  symlinkSync(join(project, 'secret'), join(folder, 'link.stl'))
  execFileSync('mkfifo', [join(folder, 'pipe.stl')])
  writeFileSync(join(folder, 'big.glb'), '')
  truncateSync(join(folder, 'big.glb'), (32 << 20) + 1)
  for (const file of ['link.stl', 'pipe.stl', 'big.glb']) assert.equal(code(await e.read({ file })), 'no_esta', file)
  assert.ok(statSync(join(folder, 'big.glb')).size > 32 << 20)
})

const NOTHING = { designs: [], misnamed: [], more: 0, project: true, trouble: null }

test('a folder of designs that is a link out of the project is not followed, and it is said', async () => {
  const { e, project } = bench('good')
  const outside = join(project, '..', 'outside')
  mkdirSync(outside)
  writeFileSync(join(outside, 'mine.json'), JSON.stringify(designOf()))
  rmSync(join(project, 'electronics'), { recursive: true })
  symlinkSync(outside, join(project, 'electronics'))
  assert.deepEqual(await e.list(), { ...NOTHING, trouble: '«electronics» no es una carpeta de dentro de este proyecto: no se lee nada de ella.' })
})

test('a folder of designs, or of parts, that is a link to another one of the project is that one', async () => {
  const { e, project, ended } = bench('good')
  const design = designOf({ id: 'mine' })
  design.components[0]!.part = 'my-board'
  mkdirSync(join(project, 'docs', 'boards'), { recursive: true })
  writeFileSync(join(project, 'docs', 'mine.json'), JSON.stringify(design))
  writeFileSync(join(project, 'docs', 'boards', 'my-board.json'), JSON.stringify(partOf('moteus-c1')))
  rmSync(join(project, 'electronics'), { recursive: true })
  symlinkSync(join(project, 'docs'), join(project, 'electronics'))
  symlinkSync(join(project, 'docs', 'boards'), join(project, 'docs', 'parts'))
  const list = await e.list()
  assert.deepEqual([list.trouble, list.designs.map((d) => d.id)], [null, ['mine']])
  await e.do(OWN)
  await ended()
  assert.deepEqual([e.ahora().fallo, e.ahora().hecho?.sha256], [null, list.designs[0]!.sha256])
  writeFileSync(join(project, 'docs', 'boards', 'my-board.json'), `${JSON.stringify(partOf('moteus-c1'))} `)
  assert.notEqual((await e.list()).designs[0]!.sha256, list.designs[0]!.sha256, 'a part that changes there is seen')
})

test('«there are no designs» is only said when the folder is not there; if it cannot be read, why', async () => {
  const { e, project, save } = bench('good')
  save('mine', designOf({ id: 'mine' }))
  const folder = join(project, 'electronics')
  if (process.getuid?.() !== 0) {
    chmodSync(folder, 0)
    try {
      assert.deepEqual(await e.list(), { ...NOTHING, trouble: 'TALOS no tiene permiso para leer la carpeta «electronics» del proyecto.' })
    } finally {
      chmodSync(folder, 0o755)
    }
  }
  rmSync(folder, { recursive: true })
  assert.deepEqual(await e.list(), NOTHING)
  writeFileSync(folder, 'not a folder')
  assert.match((await e.list()).trouble!, /no es una carpeta/)
  rmSync(project, { recursive: true })
  assert.match((await e.list()).trouble!, /ENOENT/, 'it is the project that is not there')
})

test('a file with a name a design cannot have is on the list, apart: it is not opened, but it is not hidden', async () => {
  const { e, project, save } = bench('good')
  save('mine', designOf({ id: 'mine' }))
  for (const f of ['Biped.json', 'my robot.json', 'leg.JSON', 'notes.txt']) writeFileSync(join(project, 'electronics', f), '{}')
  const list = await e.list()
  assert.deepEqual([list.designs.map((d) => d.id), list.misnamed, list.more], [['mine'], ['Biped.json', 'leg.JSON', 'my robot.json'], 0])
})

test('without a project it is said that there is none; an example is opened all the same, and a design of a project is not', async () => {
  const { e, x, ended, previews, started } = bench('good')
  x.project = null
  assert.deepEqual(await e.list(), { ...NOTHING, project: false })
  assert.equal(code(await e.do(OWN)), 'sin_proyecto')
  assert.deepEqual(await e.do(EXAMPLE), { ok: true })
  await ended()
  assert.deepEqual([e.ahora().fallo, e.ahora().hecho?.design.id, (await e.read({ file: 'design.json' })).ok], [null, 'leg', true])
  const { args } = started().at(-1)!
  assert.equal(args[args.indexOf('--project') + 1], previews)
  assert.equal(readdirSync(previews).length, 1)
})

test('what is not opened leaves nothing behind', async () => {
  const { e, ended, previews } = bench('good')
  await e.do(EXAMPLE)
  await ended()
  const open = readdirSync(previews)
  for (let i = 0; i < 3; i++) {
    await e.do({ do: 'open', design: { source: 'project', id: 'none' } })
    await ended()
    assert.ok(e.ahora().fallo)
  }
  await until(() => readdirSync(previews).length === 1, 'those of the ones that failed, cleared')
  assert.deepEqual(readdirSync(previews), open)
  const slow = bench('slow')
  await slow.e.do(EXAMPLE)
  await until(() => slow.started().length === 1, 'the program')
  await slow.e.cancelar()
  await until(() => existsSync(slow.previews) && readdirSync(slow.previews).length === 0, 'that of the one that was stopped, cleared')
})

test('only one at a time; stopping it leaves nothing running nor half made; on changing project, what was open goes', async () => {
  const { e, started, ended, previews, x } = bench('slow')
  assert.deepEqual(await e.do(EXAMPLE), { ok: true })
  assert.equal(code(await e.do(EXAMPLE)), 'ocupado')
  await until(() => started().length === 1, 'the program')
  await e.cancelar()
  await ended()
  assert.equal(e.ahora().hecho, undefined)
  await until(() => !alive(started()[0]!.pid), 'the program, stopped')
  const other = bench('good')
  await other.e.do(EXAMPLE)
  await other.ended()
  await other.e.parar()
  assert.equal(code(await other.e.read({ file: 'design.json' })), 'no_esta')
  assert.deepEqual(readdirSync(other.previews), [])
  x.project = null
  assert.deepEqual(await e.list(), { ...NOTHING, project: false })
  void previews
})

test('a file with the mark some editors put in front is read by the program, and by the list', async () => {
  const { e, project } = bench('good')
  const design = designOf({ id: 'mine', name: { en: 'Marked', es: 'Marcado' } })
  design.components[0]!.part = 'my-board'
  mkdirSync(join(project, 'electronics', 'parts'))
  const part = join(project, 'electronics', 'parts', 'my-board.json')
  writeFileSync(part, '{}')
  writeFileSync(join(project, 'electronics', 'mine.json'), `\uFEFF${JSON.stringify(design)}`)
  const [one] = (await e.list()).designs
  assert.equal(one!.name?.en, 'Marked')
  writeFileSync(part, '{ }')
  assert.notEqual((await e.list()).designs[0]!.sha256, one!.sha256, 'and the parts it names are seen')
})

test('the parts cannot be read: whether the design has changed is not known, and it is not said that it has', { skip: process.getuid?.() === 0 }, async () => {
  const { e, project, save } = bench('good')
  const design = designOf({ id: 'mine' })
  design.components[0]!.part = 'my-board'
  save('mine', design)
  const parts = join(project, 'electronics', 'parts')
  mkdirSync(parts)
  const part = join(parts, 'my-board.json')
  writeFileSync(part, '{}')
  const now = async () => (await e.list()).designs[0]!
  const before = await now()
  assert.match(before.sha256!, /^[0-9a-f]{64}$/)
  for (const what of [parts, part]) {
    chmodSync(what, 0)
    try {
      assert.deepEqual(await now(), { ...before, sha256: null })
    } finally {
      chmodSync(what, what === parts ? 0o755 : 0o644)
    }
    assert.deepEqual(await now(), before)
  }
  // Without the folder there is nothing to read: it is another design.
  rmSync(parts, { recursive: true })
  assert.match((await now()).sha256!, /^[0-9a-f]{64}$/)
  assert.notEqual((await now()).sha256, before.sha256)
})

test('a design that has not changed is not read again; one that has just been written is, even with the same size', async () => {
  const { e, x, save } = bench('good')
  const big = designOf({ id: 'mine', name: { en: 'x', es: 'x' }, description: { en: 'x'.repeat(1 << 20), es: 'x' } })
  save('mine', big)
  const first = await e.list()
  save('mine', { ...big, name: { ...big.name, es: 'y' } })
  const second = await e.list()
  assert.equal(second.designs[0]!.name?.es, 'y')
  assert.notEqual(second.designs[0]!.sha256, first.designs[0]!.sha256)
  if (process.platform !== 'linux') return
  const taken = () => Number(/^rchar: (\d+)/m.exec(readFileSync('/proc/self/io', 'utf8'))![1])
  // Just written: with a clock that goes by twos of a second it could change again and look the same, so it is read.
  const soon = taken()
  await e.list()
  assert.ok(taken() - soon > 1 << 20)
  // Some time later.
  x.later = 60_000
  await e.list()
  const before = taken()
  assert.deepEqual(await e.list(), second)
  assert.ok(taken() - before < 1 << 19, `${taken() - before} bytes`)
})
