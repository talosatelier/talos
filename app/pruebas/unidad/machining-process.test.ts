import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test, { after } from 'node:test'
import { Machining, type State } from '../../electron/machining.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { aRequest, shaOf } from '../machining-plan.mjs'

const STAND_IN = resolve(import.meta.dirname, '..', 'machining-pega.mjs')
const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-machining-')))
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
  mkdirSync(project, { recursive: true })
  const log = join(folder, 'log')
  writeFileSync(log, '')
  const x = { parts: { cover: 'parts/cover.step' } as Record<string, string | null> | null | Error, project: project as string | null, pick: null as string | null, env: { ...process.env, PEGA_MACHINING: how, PEGA_REGISTRO: log, PEGA_TARDA: '40', ...env } as Record<string, string | undefined> }
  const seen: State[] = []
  const shown: string[] = []
  const printed: string[][] = []
  const previews = join(folder, 'data', 'machining-preview')
  const m = new Machining({
    donde: () => ({ programa: STAND_IN, carpeta: base }), env: x.env, proyecto: () => x.project, parts: async (c) => { if (x.parts instanceof Error) throw x.parts; return c === 'bank' && x.parts ? new Map(Object.entries(x.parts)) : null }, previewFolder: previews,
    pickFile: async () => x.pick, show: (p) => { shown.push(p) }, print: async (...p) => { printed.push(p); writeFileSync(p[1], 'pdf') }, avisar: (e) => seen.push(structuredClone(e)), plazoParar: how === 'saving' ? 10_000 : 400,
  })
  const started = () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; order: string; args: string[] })
  const ended = () => until(() => m.ahora().estado === null, 'the end')
  return { m, x, project, folder, previews, seen, shown, printed, started, ended }
}
const PLATE = aRequest().part
const PLAN = { do: 'plan', ...aRequest() }
const code = (r: unknown) => (r as { codigo?: string }).codigo
const json = (r: unknown) => JSON.parse(Buffer.from((r as { bytes: Uint8Array }).bytes).toString('utf8')) as Record<string, unknown>

test('what it can do; if it is not there, does not answer or is of another version, nothing and why', async () => {
  const good = await bench('good').m.quePuede()
  assert.equal(good.machining?.library.length, 9)
  assert.equal(good.why, null)
  assert.deepEqual(await bench('no_module').m.quePuede(), { machining: null, why: 'este TALOS aún no sabe mecanizar.' })
  assert.match((await bench('other').m.quePuede()).why!, /\(version\)/)
  const mute = bench('mute')
  const m = new Machining({ ...mute.m.d, plazoPreguntar: 200 })
  assert.deepEqual(await m.quePuede(), { machining: null, why: 'el programa que prepara el mecanizado no contesta.' })
  await until(() => !alive(mute.started()[0]!.pid), 'the one that does not answer, stopped')
})

test('looking at a part: it is left outside the project, it is read by name, and the one before is cleared', async () => {
  const { m, project, previews, seen, started, ended } = bench('good')
  assert.deepEqual(await m.do({ do: 'inspect', part: PLATE }), { ok: true })
  await ended()
  assert.deepEqual(m.ahora(), { estado: null, fallo: null, hecho: { do: 'inspect', part: PLATE, id: 'preview', setAside: null } })
  assert.ok(seen.some((s) => s.estado?.fase === 'features'))
  assert.equal(json(await m.read({ id: 'preview', file: 'inspect.json' })).format, 'talos-machining-inspect/1')
  const stl = await m.read({ id: 'preview', file: 'part.stl' })
  assert.ok(stl.ok && stl.bytes instanceof Uint8Array && stl.bytes.length > 1000)
  assert.deepEqual(readdirSync(project), [])
  const first = readdirSync(previews)
  assert.equal(first.length, 1)
  await m.do({ do: 'inspect', part: { ...PLATE, params: { thickness: 10 } } })
  await ended()
  assert.equal(readdirSync(previews).length, 1)
  assert.notDeepEqual(readdirSync(previews), first)
  const args = started().filter((s) => s.order === 'hacer').at(-1)!.args
  assert.deepEqual(args.slice(0, 3), ['--proyecto', project, '--request'])
  assert.deepEqual((JSON.parse(args[3]!) as { do: string; part: { params: unknown } }).part.params, { thickness: 10 })
  assert.equal(args[4], '--preview')
  await m.parar()
  assert.deepEqual(readdirSync(previews), [])
  assert.equal(code(await m.read({ id: 'preview', file: 'part.stl' })), 'no_esta')
})

test('a plan: the order, its phases, and its files by their name in the contract', async () => {
  const { m, project, seen, started, ended } = bench('good')
  assert.deepEqual(await m.do(PLAN), { ok: true })
  await ended()
  assert.deepEqual(m.ahora().hecho, { do: 'plan', part: PLATE, id: 'servo_bracket', setAside: null })
  assert.deepEqual([...new Set(seen.map((s) => s.estado?.fase).filter(Boolean))].at(-1), 'saving')
  assert.ok(!JSON.stringify(seen).includes(project), 'the page receives no paths')
  assert.ok(!JSON.stringify(seen).includes('tools'), 'nor the whole request at each phase')
  assert.ok(!started().at(-1)!.args.includes('--preview'))
  assert.equal(json(await m.read({ id: 'servo_bracket', file: 'plan.json' })).id, 'servo_bracket')
  for (const file of ['part.stl', 'result-s1.stl', 'paths/s1-rough-1.f32']) assert.ok((await m.read({ id: 'servo_bracket', file })).ok, file)
})

test('what is not a file of the contract is not read: neither by name nor through a link', async () => {
  const { m, project, folder, ended } = bench('good')
  await m.do(PLAN)
  await ended()
  const dir = join(project, 'machining', 'servo_bracket')
  writeFileSync(join(folder, 'secret'), 'x')
  for (const x of [null, {}, { id: 'servo_bracket' }, { id: 'servo_bracket', file: 'gcode/01_s1_o-flute-6-1f.nc' }, { id: 'servo_bracket', file: '../../../secret' }, { id: 'servo_bracket', file: 'machining.json' }]) {
    assert.equal(code(await m.read(x)), 'peticion_mala', JSON.stringify(x))
  }
  for (const id of ['..', '.', '../machining/servo_bracket', 'imported/..', 'none', 'preview', '']) assert.equal(code(await m.read({ id, file: 'plan.json' })), 'no_esta', id)
  rmSync(join(dir, 'part.stl'))
  symlinkSync(join(folder, 'secret'), join(dir, 'part.stl'))
  assert.equal(code(await m.read({ id: 'servo_bracket', file: 'part.stl' })), 'no_esta')
  rmSync(join(dir, 'result-s1.stl'))
  execFileSync('mkfifo', [join(dir, 'result-s1.stl')])
  assert.equal(code(await m.read({ id: 'servo_bracket', file: 'result-s1.stl' })), 'no_esta', 'a pipe is not waited for')
  renameSync(dir, join(folder, 'elsewhere'))
  symlinkSync(join(folder, 'elsewhere'), dir)
  assert.equal(code(await m.read({ id: 'servo_bracket', file: 'plan.json' })), 'no_esta', 'nor a plan that is a link to another folder')
})

test('what is asked for is checked before launching anything', async () => {
  const { m, started } = bench('good')
  const assembly = (id: string, assembly = 'bank') => ({ do: 'inspect', part: { source: 'assembly', assembly, id } })
  for (const x of [null, {}, { do: 'other' }, { do: 'inspect' }, { do: 'plan', part: PLATE }, { ...PLAN, tools: [] }, { ...PLAN, material: 'gold' }, { do: 'inspect', part: { source: 'imported', id: '../a.step' } },
    { ...PLAN, machine: { ...PLAN.machine, name: 'x'.repeat(201) } }]) assert.equal(code(await m.do(x)), 'peticion_mala')
  assert.deepEqual(await m.do(assembly('leg')), { ok: false, codigo: 'peticion_mala', texto: 'Esa pieza ya no está en el proyecto.' })
  assert.equal(code(await m.do(assembly('cover', 'other'))), 'peticion_mala')
  assert.deepEqual(await m.do({ do: 'inspect', part: { source: 'library', id: 'none' } }), { ok: false, codigo: 'peticion_mala', texto: 'Esa pieza no está en el catálogo.' })
  assert.deepEqual(started().filter((s) => s.order === 'hacer'), [])
  assert.deepEqual(await m.do(assembly('cover')), { ok: true })
  assert.equal(code(await m.do(PLAN)), 'ocupado')
  await m.parar()
  assert.equal(code(await m.do(PLAN, 0)), 'sin_proyecto', 'a page of the project before does nothing in the new one')
})

test('if it fails, the words of the program whole and their code; if what it says is not understood, that', async () => {
  const fails = bench('fails')
  await fails.m.do(PLAN)
  await fails.ended()
  assert.deepEqual(fails.m.ahora().fallo, { do: 'plan', part: PLATE, codigo: 'no_tool', texto: 'No hay ninguna broca de 2,5 mm en tu almacén: los cuatro agujeros se quedan sin hacer.' })
  for (const [how, text] of [['garbage', /\(7\)/], ['quiet', /\(0\)/], ['odd', /no se entiende/]] as const) {
    const b = bench(how)
    await b.m.do(PLAN)
    await b.ended()
    assert.match(b.m.ahora().fallo!.texto, text, how)
  }
})

test('why it fails, in the language of the window; if it only comes in Spanish, that one', async () => {
  const said = async (lang: 'en' | 'es', env = {}) => {
    ponerIdioma(lang)
    try {
      const b = bench('fails', env)
      await b.m.do(PLAN)
      await b.ended()
      return b.m.ahora().fallo!.texto
    } finally {
      ponerIdioma('es')
    }
  }
  assert.match(await said('en'), /^There is no 2\.5 mm drill/)
  assert.match(await said('es'), /^No hay ninguna broca/)
  assert.match(await said('en', { PEGA_ONLY_SPANISH: '1' }), /^No hay ninguna broca/)
})

test('stop: nothing of it is left alive, even if it does not heed; and one that is already saving ends', async () => {
  for (const how of ['slow', 'deaf']) {
    const b = bench(how)
    await b.m.do(PLAN)
    await until(() => b.m.ahora().estado?.fase === 'features', 'under way')
    await b.m.cancelar()
    assert.deepEqual(b.m.ahora(), { estado: null, fallo: null })
    assert.ok(!alive(b.started().at(-1)!.pid), how)
  }
  const b = bench('saving')
  await b.m.do(PLAN)
  await until(() => b.m.ahora().estado?.fase === 'saving', 'saving')
  await new Promise((r) => setTimeout(r, 100))
  await b.m.cancelar()
  assert.equal(b.m.ahora().hecho?.id, 'servo_bracket')
})

test('stopping it before it is launched leaves nothing launched', async () => {
  const b = bench('good')
  await b.m.do({ do: 'inspect', part: PLATE })
  await b.m.cancelar()
  await new Promise((r) => setTimeout(r, 200))
  assert.deepEqual(b.m.ahora(), { estado: null, fallo: null })
  assert.ok(!b.m.hayVivos())
})

test('the name the previous plan has now is told inside the project; an odd one is not repeated', async () => {
  for (const [aside, told] of [['servo_bracket_1', 'machining/servo_bracket_1'], ['../x', '']] as const) {
    const b = bench('good', { PEGA_ASIDE: aside })
    await b.m.do(PLAN)
    await b.ended()
    assert.equal(b.m.ahora().hecho?.setAside, told)
  }
})

test('bringing a file in: the person chooses it, the page only knows its name', async () => {
  const b = bench('good')
  assert.equal(code(await b.m.importFile()), 'cancelado')
  assert.deepEqual(b.started(), [])
  b.x.pick = join(b.folder, '-leg.step')
  writeFileSync(b.x.pick, 'ISO-10303-21;')
  assert.deepEqual(await b.m.importFile(), { ok: true })
  await b.ended()
  assert.deepEqual(b.m.ahora().hecho, { do: 'import', part: null, id: '-leg.step', setAside: null })
  assert.ok(existsSync(join(b.project, 'machining', 'imported', '-leg.step')))
  assert.ok(!JSON.stringify(b.seen).includes(b.folder))
})

test('the list: each plan, the last one first, and if its solid is no longer the one it was made from', async () => {
  const b = bench('good')
  assert.deepEqual(await b.m.list(), { plans: [], unreadable: 0, imported: [] })
  b.x.pick = join(b.folder, 'leg.step')
  writeFileSync(b.x.pick, 'one')
  await b.m.importFile()
  await b.ended()
  await b.m.do(PLAN)
  await b.ended()
  await b.m.do({ ...PLAN, part: { source: 'imported', id: 'leg.step' } })
  await b.ended()
  const designs = async () => (await b.m.list()).plans.map((p) => [p.id, p.design])
  assert.deepEqual(await designs(), [['leg-step', 'same'], ['servo_bracket', 'same']])
  const solid = join(b.project, 'machining', 'imported', 'leg.step')
  writeFileSync(solid, 'another one')
  assert.deepEqual(await designs(), [['leg-step', 'changed'], ['servo_bracket', 'same']])
  rmSync(solid)
  assert.deepEqual(await designs(), [['leg-step', 'gone'], ['servo_bracket', 'same']])
  writeFileSync(join(b.project, 'machining', 'leg-step', 'plan.json'), '{"half')
  mkdirSync(join(b.project, 'machining', 'empty'))
  const l = await b.m.list()
  assert.deepEqual([l.plans.map((p) => p.id), l.unreadable, l.imported], [['servo_bracket'], 2, []])
})

test('a plan of a part of an assembly that now points to another solid is of another part', async () => {
  const b = bench('good')
  const part = { source: 'assembly', assembly: 'bank', id: 'cover' }
  b.x.pick = join(b.folder, 'leg.step')
  writeFileSync(b.x.pick, 'one')
  await b.m.importFile()
  await b.ended()
  await b.m.do({ ...PLAN, part: { source: 'imported', id: 'leg.step' } })
  await b.ended()
  // As if it were of the assembly, with the solid it had then.
  const file = join(b.project, 'machining', 'leg-step', 'plan.json')
  const plan = JSON.parse(readFileSync(file, 'utf8')) as { part: { ref: unknown; solid: string } }
  writeFileSync(file, JSON.stringify({ ...plan, part: { ...plan.part, ref: part } }))
  const design = async () => (await b.m.list()).plans[0]!.design
  b.x.parts = { cover: plan.part.solid }
  assert.equal(await design(), 'same')
  b.x.parts = { cover: 'parts/cover_v2.step' }
  assert.equal(await design(), 'changed')
  b.x.parts = { base: plan.part.solid }
  assert.equal(await design(), 'gone')
  b.x.parts = null
  assert.equal(await design(), 'gone')
  b.x.parts = new Error('no service')
  assert.equal(await design(), 'same', 'if it cannot be asked, what the file says')
})

test('the part has changed since it was looked at: its code gets to the page', async () => {
  const b = bench('good')
  await b.m.do({ ...PLAN, part: { ...PLATE, sha256: 'a'.repeat(64) } })
  await b.ended()
  assert.equal(b.m.ahora().fallo?.codigo, 'part_changed')
  await b.m.do({ ...PLAN, part: { ...PLATE, sha256: shaOf(PLATE) } })
  await b.ended()
  assert.equal(b.m.ahora().hecho?.id, 'servo_bracket')
  assert.equal(code(await b.m.do({ ...PLAN, part: { ...PLATE, sha256: 'x' } })), 'peticion_mala')
})

test('the PDF leaves its fingerprint, and one with the person\'s notes is not written over', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  const sha = (x: string) => createHash('sha256').update(x).digest('hex')
  const printed = () => JSON.parse(readFileSync(join(dir, 'printed.json'), 'utf8')) as unknown
  let text = 'one'
  b.m.d.print = async (_, pdf) => { writeFileSync(pdf, text) }
  const pdf = async (lang: string) => assert.equal(((await b.m.pdf({ id: 'servo_bracket', lang })) as { ok: boolean }).ok, true)
  await pdf('es')
  text = 'two'
  await pdf('en')
  assert.deepEqual(printed(), { 'sheet.es.pdf': sha('one'), 'sheet.en.pdf': sha('two') })
  await pdf('es')
  assert.deepEqual(printed(), { 'sheet.es.pdf': sha('two'), 'sheet.en.pdf': sha('two') })
  const pdfs = () => readdirSync(dir).filter((x) => x.endsWith('.pdf')).sort()
  assert.deepEqual(pdfs(), ['sheet.en.pdf', 'sheet.es.pdf'], 'its own one is written over')
  writeFileSync(join(dir, 'sheet.es.pdf'), 'two, with notes')
  await pdf('es')
  assert.deepEqual(pdfs(), ['sheet.en.pdf', 'sheet.es.1.pdf', 'sheet.es.pdf'])
  assert.equal(readFileSync(join(dir, 'sheet.es.1.pdf'), 'utf8'), 'two, with notes')
  // An odd one does not stop it, and nothing half done is left.
  writeFileSync(join(dir, 'printed.json'), '[1')
  await pdf('en')
  assert.deepEqual(printed(), { 'sheet.en.pdf': sha('two') })
  assert.deepEqual(pdfs(), ['sheet.en.1.pdf', 'sheet.en.pdf', 'sheet.es.1.pdf', 'sheet.es.pdf'], 'not known to be its own: kept')
  assert.deepEqual(readdirSync(dir).filter((x) => x.includes('partial')), [])
})

test('the G-code folder: only with the safety list confirmed and a simulation without errors', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  for (const confirmed of [undefined, false, 'true', 1]) assert.equal(code(await b.m.show({ id: 'servo_bracket', confirmed })), 'sin_confirmar')
  assert.deepEqual(b.shown, [])
  assert.deepEqual(await b.m.show({ id: 'servo_bracket', confirmed: true }), { ok: true })
  assert.deepEqual(b.shown, [join(b.project, 'machining', 'servo_bracket', 'gcode', '01_s1_o-flute-6-1f.nc')])
  rmSync(join(b.project, 'machining', 'servo_bracket', 'gcode'), { recursive: true })
  assert.equal(code(await b.m.show({ id: 'servo_bracket', confirmed: true })), 'no_esta')
  const bad = bench('blocked')
  await bad.m.do(PLAN)
  await bad.ended()
  assert.equal(bad.m.ahora().hecho?.id, 'servo_bracket', 'a plan with errors is done: it is shown')
  assert.equal(code(await bad.m.show({ id: 'servo_bracket', confirmed: true })), 'bloqueado')
  assert.deepEqual(bad.shown, [])
  // A plan that says it is fine with an error in its list is not taken at its word.
  const odd = bench('good')
  await odd.m.do(PLAN)
  await odd.ended()
  const file = join(odd.project, 'machining', 'servo_bracket', 'plan.json')
  const plan = JSON.parse(readFileSync(file, 'utf8')) as { simulation: { ok: boolean; checks: unknown[] }; gcode: { blocked: unknown[] } }
  plan.simulation.checks.push({ code: 'gouge', level: 'error', text: { en: 'x', es: 'x' }, op: null, setup: null, at: null, value_mm: 0.6 })
  writeFileSync(file, JSON.stringify(plan))
  assert.deepEqual([plan.simulation.ok, plan.gcode.blocked], [true, []])
  assert.equal(code(await odd.m.show({ id: 'servo_bracket', confirmed: true })), 'bloqueado')
  assert.deepEqual(odd.shown, [])
})

test('the PDF: beside the sheet, in its language, one at a time; if it cannot be made, why', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  const [one, two] = await Promise.all([b.m.pdf({ id: 'servo_bracket', lang: 'es' }), b.m.pdf({ id: 'servo_bracket', lang: 'en' })])
  assert.deepEqual([one, code(two)], [{ ok: true, file: 'machining/servo_bracket/sheet.es.pdf' }, 'ocupado'])
  assert.deepEqual(b.printed, [[join(dir, 'sheet.es.html'), join(dir, 'sheet.es.pdf')]])
  for (const x of [null, { id: 'servo_bracket' }, { id: 'servo_bracket', lang: '../x' }, { id: 'preview', lang: 'es' }]) assert.equal(code(await b.m.pdf(x)), 'peticion_mala')
  assert.equal(code(await b.m.pdf({ id: 'none', lang: 'es' })), 'no_esta')
  b.m.d.print = async () => { throw new Error('no space left') }
  assert.deepEqual(await b.m.pdf({ id: 'servo_bracket', lang: 'es' }), { ok: false, codigo: 'interno', texto: 'No se ha podido hacer el PDF (no space left).' })
})

test('without a project nothing is asked for or read', async () => {
  const b = bench('good')
  b.x.project = null
  assert.equal(code(await b.m.do(PLAN)), 'sin_proyecto')
  assert.equal(code(await b.m.read({ id: 'servo_bracket', file: 'plan.json' })), 'no_esta')
  assert.deepEqual(await b.m.list(), { plans: [], unreadable: 0, imported: [] })
})
