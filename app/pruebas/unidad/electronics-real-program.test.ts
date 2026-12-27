// «Electronics» of the app against the real Python program, and not against its double (`electronics-pega.mjs`). With the Python of .venv, or
// with TALOS_REAL_PYTHON=<python>. The example that comes with TALOS, whole: it is read, and its schematics tread on nothing.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after } from 'node:test'
import { fileURLToPath } from 'node:url'
import { Electronics, type State } from '../../electron/electronics.ts'
import { buscarTrabajadores, OWN_LIBRARIES_ONLY, type Sitio } from '../../electron/programa-aparte.ts'
import { buscarProgramas } from '../../electron/programas.ts'
import { leerStlBinario } from '../../src/dominio/stl.ts'
import { readOpened } from '../../src/electronics/read.ts'
import { canBuses } from '../../src/electronics/lines.ts'
import { index, related } from '../../src/electronics/related.ts'
import { RULES } from '../../src/electronics/rules.ts'
import { inside, neighbours, overview } from '../../src/electronics/scheme.ts'
import { designOf, stretchesOf, twoBusesOf, twoPorts } from '../electronics-design.mjs'
import { foreignLibraries } from '../foreign-libraries.ts'
import { troddenOn } from '../electronics-drawing.ts'

const repo = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
const own = process.env.TALOS_REAL_PYTHON
const where = own ? { programa: own, carpeta: join(repo, 'workers') } : buscarTrabajadores(buscarProgramas({ env: {}, home: '/no', empaquetada: false, recursos: '', repo }))
const skip = 'motivo' in where ? 'the .venv is missing (bash workers/probar.sh --setup-only)' : false
const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-electronics-real-')))
after(() => rmSync(base, { recursive: true, force: true }))
const foreign = 'motivo' in where ? {} : foreignLibraries(where.programa, join(base, 'foreign'), { inPath: 'numpy', atHome: 'manifold3d' })

/** The program with its rules on, whatever its switch says (`WITH_RULES`): they are not in this version, and the page and they still have to see the same. */
class WithRules extends Electronics {
  protected override lanzar(d: Sitio, args: string[]) {
    const on = "import runpy, talos_trabajadores.electronics as e; e.WITH_RULES = True; runpy.run_module('talos_trabajadores.electronics', run_name='__main__')"
    return this.arrancar({ programa: d.programa, args: ['-c', on, ...args], env: { ...this.d.env, ...OWN_LIBRARIES_ONLY, PYTHONUNBUFFERED: '1' } }, d.carpeta)
  }
}

function bench(name: string, rules = false) {
  const project = join(base, name)
  mkdirSync(join(project, 'electronics'), { recursive: true })
  const seen: State[] = []
  const e = new (rules ? WithRules : Electronics)({ donde: () => where, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', ...foreign }, plazoPreguntar: 60_000, proyecto: () => project, previewFolder: join(base, `${name}-previews`), avisar: (s) => seen.push(structuredClone(s)) })
  const open = async (design: { source: string; id: string }) => {
    assert.deepEqual(await e.do({ do: 'open', design }), { ok: true })
    for (let i = 0; i < 2400 && e.ahora().estado !== null; i++) await new Promise((r) => setTimeout(r, 50))
    assert.equal(e.ahora().estado, null, 'it did not finish')
    return e.ahora()
  }
  const read = async () => {
    const r = await e.read({ file: 'design.json' })
    assert.ok(r.ok)
    return readOpened(JSON.parse(Buffer.from(r.bytes).toString('utf8')))
  }
  return { e, project, seen, open, read }
}
const words = { say: (x: { es: string }) => x.es, fn: (f: string) => f.slice(0, 5).toUpperCase() }

test('the real program: its example is read whole, with its files, and every schematic of it treads on nothing', { skip, timeout: 240_000 }, async () => {
  const { e, seen, open, read } = bench('example')
  const can = await e.quePuede()
  assert.equal(can.why, null)
  assert.ok(can.electronics!.examples.length > 0)
  for (const { id } of can.electronics!.examples) {
    const end = await open({ source: 'example', id })
    assert.deepEqual([end.fallo, end.hecho?.design], [null, { source: 'example', id }], JSON.stringify(end))
    const opened = await read()
    // No rule has looked at it, and the program says so.
    assert.deepEqual([seen.some((s) => s.estado?.fase === 'checking'), opened.check.rules > 0, opened.check.not_checked.length > 0], [RULES, RULES, RULES])
    for (const m of opened.mechanics) {
      const r = await e.read({ file: m.file })
      assert.ok(r.ok && leerStlBinario(r.bytes).triangulos > 0, m.file)
    }
    for (const file of Object.values(opened.models)) assert.equal((await e.read({ file })).ok, true, file)
    const x = index(opened)
    const all = overview(x, words)
    assert.deepEqual(troddenOn(all), [])
    assert.equal(all.blocks.length, opened.design.components.length)
    // Every wire between two components is in the drawing, once.
    assert.deepEqual(all.lines.flatMap((l) => l.strands.map((s) => s.wire)).sort(), opened.design.wires.map((w) => w.id).sort())
    for (const c of opened.design.components) {
      assert.deepEqual(troddenOn(neighbours(x, c.id, words)), [], c.id)
      const within = inside(x, c.id, words)
      if (within) assert.deepEqual(troddenOn(within), [], `inside ${c.id}`)
    }
    for (const w of opened.design.wires) assert.ok(related(x, { kind: 'wire', id: w.id })!.components.size >= 2)
    // Its buses go from end to end, with their 120 Ω there.
    for (const bus of canBuses(x)) assert.deepEqual([bus.chain, bus.along[0]!.terminated, bus.along.at(-1)!.terminated], [true, true, true])
  }
})

test('the real program: a design of the project, and one with something wrong in it, said in place', { skip, timeout: 240_000 }, async () => {
  const { project, open, read } = bench('own', true)
  const save = (id: string, x: unknown) => writeFileSync(join(project, 'electronics', `${id}.json`), JSON.stringify(x))
  save('leg', designOf())
  const end = await open({ source: 'project', id: 'leg' })
  assert.equal(end.fallo, null, JSON.stringify(end.fallo))
  const { check } = await read()
  assert.ok(check.rules > 0 && check.checked.length > 0, 'the rules have looked at it')
  assert.deepEqual(check.findings.filter((f) => f.level === 'error'), [])
  save('bad', { ...designOf({ id: 'bad' }), wires: [{ ...designOf().wires[0], awg: 'thick' }] })
  const wrong = await open({ source: 'project', id: 'bad' })
  assert.equal(wrong.fallo?.codigo, 'design_unreadable')
  assert.match(wrong.fallo!.texto, /wires\[0\]\.awg/)
})

test('the real program and the page see the same CAN buses: one written stretch by stretch, and two on a board with two ports', { skip, timeout: 240_000 }, async () => {
  const { project, open, read } = bench('buses', true)
  mkdirSync(join(project, 'electronics', 'parts'))
  writeFileSync(join(project, 'electronics', 'parts', 'two-ports.json'), JSON.stringify(twoPorts()))
  const look = async (id: string, design: unknown) => {
    writeFileSync(join(project, 'electronics', `${id}.json`), JSON.stringify(design))
    const end = await open({ source: 'project', id })
    assert.equal(end.fallo, null, JSON.stringify(end.fallo))
    const opened = await read()
    // What the program says of each bus that does not have its two terminations: its lines, and which ones are on.
    const said = opened.check.findings.filter((f) => f.code === 'can_termination').map((f) => ({ nets: f.at.filter((s) => s.kind === 'net').map((s) => s.id).sort(), on: f.at.filter((s) => s.kind === 'component').map((s) => s.id).sort() }))
    const x = index(opened)
    const drawn = canBuses(x).map((b) => ({ nets: b.nets.filter((n) => x.nets.get(n)!.pins.some((p) => /(CAN1|CAN_DBG1|J1|J3|P1)\.1$/.test(p))).sort(), on: b.along.filter((n) => n.terminated).map((n) => n.component.id).sort() }))
    return { said, drawn }
  }
  const one = await look('stretches', stretchesOf({ id: 'stretches' }))
  assert.deepEqual([one.said, one.drawn], [[], [{ nets: ['can_h1', 'can_h2', 'can_h3'], on: ['can', 'end'] }]])
  const two = await look('two', twoBusesOf({ id: 'two' }))
  assert.deepEqual(two.drawn.map((b) => b.on), [['can'], ['can', 'end']])
  assert.deepEqual(two.said, two.drawn.filter((b) => b.on.length !== 2))
})
