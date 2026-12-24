import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, statSync, symlinkSync, utimesSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative, resolve } from 'node:path'
import test, { after } from 'node:test'
import { Machining, type State } from '../../electron/machining.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { aRequest, leftOf, RULES, shaOf } from '../machining-plan.mjs'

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

/* eslint-disable @typescript-eslint/no-explicit-any */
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
    pickFile: async () => x.pick, show: (p) => { shown.push(p) }, print: async (...p) => { printed.push(p); return Buffer.from('pdf') }, avisar: (e) => seen.push(structuredClone(e)), plazoParar: how === 'saving' ? 10_000 : 400,
  })
  const started = () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; order: string; args: string[] })
  const ended = () => until(() => m.ahora().estado === null, 'the end')
  const planFile = (id = 'servo_bracket') => join(project, 'machining', id, 'plan.json')
  /** The plan as the page has it on screen: its id and the fingerprint of its file. */
  const onScreen = (id = 'servo_bracket') => ({ id, sha256: createHash('sha256').update(readFileSync(planFile(id))).digest('hex') })
  const signs = (id = 'servo_bracket') => {
    const dir = join(project, 'machining', id)
    const files = readdirSync(dir, { recursive: true, withFileTypes: true }).filter((f) => f.isFile()).map((f) => join(f.parentPath, f.name))
    writeFileSync(join(dir, 'machining.json'), leftOf(new Map(files.map((f) => [relative(dir, f), readFileSync(f)]))))
  }
  /** The plan in the disk, with something changed: another process has made it again. */
  const rewrite = (change: (p: any) => void, id?: string) => {
    const p = JSON.parse(readFileSync(planFile(id), 'utf8'))
    change(p)
    writeFileSync(planFile(id), JSON.stringify(p))
    signs(id)
  }
  return { signs, planFile, onScreen, rewrite, m, x, project, folder, previews, seen, shown, printed, started, ended }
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
  const m = new Machining({ ...mute.m.d, plazoPreguntar: 2000 }) // time for it to start, on a busy computer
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
  const args = started().filter((s) => s.order === 'make').at(-1)!.args
  assert.deepEqual(args.slice(0, 3), ['--project', project, '--request'])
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
  assert.deepEqual(started().filter((s) => s.order === 'make'), [])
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

test('why it fails, in the language of the window; if it only comes in English, that one', async () => {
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
  assert.match(await said('es', { PEGA_ONLY_ENGLISH: '1' }), /^There is no 2\.5 mm drill/)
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
  assert.deepEqual(await b.m.list(), { plans: [], unreadable: 0, more: 0, imported: [] })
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
  // Its file is the same, but nobody says it is still that of the part: it may point to another one by now.
  assert.equal(await design(), 'unknown')
  b.signs('leg-step')
  const show = async () => b.m.show({ ...b.onScreen('leg-step'), confirmed: true })
  assert.deepEqual(await show(), { ok: false, codigo: 'otro_diseno', texto: 'El proyecto no contesta: no se puede comprobar que la pieza de este plan siga siendo la misma. Espera un momento y vuelve a mirar.' })
  assert.deepEqual(b.shown, [])
  b.x.parts = { cover: plan.part.solid }
  assert.deepEqual(await show(), { ok: true })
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
  b.m.d.print = async () => Buffer.from(text)
  const pdf = async (lang: string) => assert.equal(((await b.m.pdf({ ...b.onScreen(), lang })) as { ok: boolean }).ok, true)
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
  for (const confirmed of [undefined, false, 'true', 1]) assert.equal(code(await b.m.show({ ...b.onScreen(), confirmed })), 'sin_confirmar')
  assert.deepEqual(b.shown, [])
  assert.deepEqual(await b.m.show({ ...b.onScreen(), confirmed: true }), { ok: true })
  assert.deepEqual(b.shown, [join(b.project, 'machining', 'servo_bracket', 'gcode', '01_s1_o-flute-6-1f.nc')])
  rmSync(join(b.project, 'machining', 'servo_bracket', 'gcode'), { recursive: true })
  assert.equal(code(await b.m.show({ ...b.onScreen(), confirmed: true })), 'no_esta')
  const bad = bench('blocked')
  await bad.m.do(PLAN)
  await bad.ended()
  assert.equal(bad.m.ahora().hecho?.id, 'servo_bracket', 'a plan with errors is done: it is shown')
  assert.equal(code(await bad.m.show({ ...bad.onScreen(), confirmed: true })), 'bloqueado')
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
  assert.equal(code(await odd.m.show({ ...odd.onScreen(), confirmed: true })), 'bloqueado')
  assert.deepEqual(odd.shown, [])
})

test('the PDF: beside the sheet, in its language, one at a time; if it cannot be made, why', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  const [one, two] = await Promise.all([b.m.pdf({ ...b.onScreen(), lang: 'es' }), b.m.pdf({ ...b.onScreen(), lang: 'en' })])
  assert.deepEqual([one, code(two)], [{ ok: true, file: 'machining/servo_bracket/sheet.es.pdf' }, 'ocupado'])
  assert.deepEqual(b.printed, [[join(dir, 'sheet.es.html')]])
  for (const x of [null, b.onScreen(), { id: 'servo_bracket', lang: 'es' }, { ...b.onScreen(), lang: '../x' }, { ...b.onScreen(), id: 'preview', lang: 'es' }]) assert.equal(code(await b.m.pdf(x)), 'peticion_mala')
  assert.equal(code(await b.m.pdf({ ...b.onScreen(), id: 'none', lang: 'es' })), 'no_esta')
  const fails = async (e: Error) => {
    b.m.d.print = async () => { throw e }
    return b.m.pdf({ ...b.onScreen(), lang: 'es' })
  }
  const system = (code: string) => Object.assign(new Error(`${code}: failed, open '${dir}/sheet.es.pdf.partial'`), { code })
  assert.deepEqual(await fails(new Error('ERR_FAILED (-2) loading')), { ok: false, codigo: 'interno', texto: 'No se ha podido hacer el PDF.' })
  assert.deepEqual(await fails(system('ENOSPC')), { ok: false, codigo: 'interno', texto: 'No se ha podido guardar el PDF: no queda sitio en el disco.' })
})

test('a PDF that cannot be written says so in plain words, without the paths of the computer', { skip: process.getuid?.() === 0 }, async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  chmodSync(dir, 0o555)
  try {
    assert.deepEqual(await b.m.pdf({ ...b.onScreen(), lang: 'es' }), { ok: false, codigo: 'interno', texto: 'No se ha podido guardar el PDF: no hay permiso para escribir en la carpeta de este plan.' })
  } finally {
    chmodSync(dir, 0o755)
  }
})

test('the PDF and its fingerprint are never written through a link left where they are half made', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  const names = ['sheet.es.pdf', 'printed.json']
  for (const x of names) {
    writeFileSync(join(b.folder, x), 'of the person')
    symlinkSync(join(b.folder, x), join(dir, `${x}.partial`))
  }
  assert.equal(((await b.m.pdf({ ...b.onScreen(), lang: 'es' })) as { ok: boolean }).ok, true)
  assert.deepEqual(names.map((x) => readFileSync(join(b.folder, x), 'utf8')), ['of the person', 'of the person'])
  assert.equal(readFileSync(join(dir, 'sheet.es.pdf'), 'utf8'), 'pdf')
  assert.deepEqual(readdirSync(dir).filter((x) => x.includes('partial')), [])
})

test('the files of a plan whose part is no longer the same, or is not there, are not shown', async () => {
  const b = bench('good')
  b.x.pick = join(b.folder, 'leg.step')
  writeFileSync(b.x.pick, 'one')
  await b.m.importFile()
  await b.ended()
  await b.m.do({ ...PLAN, part: { source: 'imported', id: 'leg.step' } })
  await b.ended()
  const show = () => b.m.show({ ...b.onScreen('leg-step'), confirmed: true })
  const solid = join(b.project, 'machining', 'imported', 'leg.step')
  writeFileSync(solid, 'another one')
  assert.deepEqual(await show(), { ok: false, codigo: 'otro_diseno', texto: 'El diseño ha cambiado desde que se hizo este plan: genera el plan otra vez.' })
  rmSync(solid)
  assert.deepEqual(await show(), { ok: false, codigo: 'otro_diseno', texto: 'La pieza de este plan ya no está en el proyecto: no se puede comprobar que los ficheros sean los suyos.' })
  assert.deepEqual(b.shown, [])
  writeFileSync(solid, 'one')
  assert.deepEqual(await show(), { ok: true })
})

test('the safety list ticked for one plan does not open another made since in its place, not even in the same second', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const seen = b.onScreen()
  assert.equal((await b.m.read({ id: seen.id, file: 'plan.json' }) as { sha256?: string }).sha256, seen.sha256, 'the page has it from what it read')
  b.rewrite((p) => { p.operations[1].ap_mm = 6 })
  const remade = { ok: false, codigo: 'rehecho', texto: 'Este plan se ha rehecho desde que lo abriste: ábrelo otra vez y míralo antes de seguir.' }
  assert.deepEqual(await b.m.show({ ...seen, confirmed: true }), remade)
  assert.deepEqual(await b.m.pdf({ ...seen, lang: 'es' }), remade)
  assert.deepEqual([b.shown, b.printed], [[], []])
  assert.equal(code(await b.m.show({ id: seen.id, confirmed: true })), 'peticion_mala', 'without saying which one, none')
  assert.deepEqual(await b.m.show({ ...b.onScreen(), confirmed: true }), { ok: true })
})

test('a plan made again while it is being checked is not shown either', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  b.rewrite((p) => { p.part = { ...p.part, ref: { source: 'assembly', assembly: 'bank', id: 'cover' }, solid: 'cover.step', sha256: createHash('sha256').update('one').digest('hex') } })
  writeFileSync(join(b.project, 'cover.step'), 'one')
  b.x.parts = { cover: 'cover.step' }
  assert.deepEqual(await b.m.show({ ...b.onScreen(), confirmed: true }), { ok: true })
  const { parts } = b.m.d
  b.m.d.parts = async (x) => { b.rewrite((p) => { p.operations[1].ap_mm = 6 }); return parts(x) }
  assert.equal(code(await b.m.show({ ...b.onScreen(), confirmed: true })), 'rehecho')
  assert.equal(b.shown.length, 1)
})

test('a sheet printed while its plan is being made again is not left in the folder of the new one', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  b.m.d.print = async () => {
    await b.m.do({ ...PLAN, overrides: { 's1-rough-1': { ap_mm: 2 } } })
    await b.ended()
    return Buffer.from('of the plan before')
  }
  assert.equal(code(await b.m.pdf({ ...b.onScreen(), lang: 'es' })), 'rehecho')
  assert.deepEqual(readdirSync(dir).filter((x) => /pdf|printed/.test(x)), [])
  // Made again just after it was written: it goes too.
  b.m.d.print = async () => Buffer.from('of the plan before')
  const inside = b.m as unknown as { still: (x: unknown) => Promise<boolean> }
  const still = inside.still.bind(b.m)
  let asked = 0
  inside.still = async (x) => {
    if (++asked === 2) b.rewrite((p) => { p.operations[1].ap_mm = 7 })
    return still(x)
  }
  assert.equal(code(await b.m.pdf({ ...b.onScreen(), lang: 'es' })), 'rehecho')
  assert.equal(asked, 2)
  assert.deepEqual(readdirSync(dir).filter((x) => /pdf|printed/.test(x)), [])
})

test('a plan without a safety list, or with an error said anywhere in it, gives no files', async () => {
  const error = { code: 'over_power', level: 'error', text: { en: 'The spindle cannot.', es: 'El husillo no puede.' }, at: null }
  const shown = async (change: (p: any) => void) => {
    const b = bench('good')
    await b.m.do(PLAN)
    await b.ended()
    b.rewrite(change)
    const [r, { plans, unreadable }] = [await b.m.show({ ...b.onScreen(), confirmed: true }), await b.m.list()]
    assert.deepEqual(b.shown, [])
    return [code(r), (r as { texto?: string }).texto, plans.map((x) => x.blocked), unreadable]
  }
  assert.deepEqual(await shown((p) => { p.safety = [] }), ['no_esta', 'No se encuentra el G-code de este plan.', [], 1])
  const why = 'Este plan no da ficheros. El husillo no puede.'
  assert.deepEqual(await shown((p) => { p.notices.push(error) }), ['bloqueado', why, [true], 0])
  assert.deepEqual(await shown((p) => { p.operations[3].notices.push(error) }), ['bloqueado', why, [true], 0])
})

test('a plan set aside is in the list with the name of its folder, and is opened, printed and shown like the others', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  renameSync(join(b.project, 'machining', 'servo_bracket'), join(b.project, 'machining', 'servo_bracket_1'))
  await b.m.do(PLAN)
  await b.ended()
  cpSync(join(b.project, 'machining', 'servo_bracket'), join(b.project, 'machining', 'other'), { recursive: true })
  const l = await b.m.list()
  assert.deepEqual(l.plans.map((p) => [p.id, p.aside]), [['servo_bracket', null], ['servo_bracket_1', 'servo_bracket']])
  assert.equal(l.unreadable, 1, 'a folder that says it is another plan is not one of them')
  assert.deepEqual(await b.m.show({ ...b.onScreen('servo_bracket_1'), confirmed: true }), { ok: true })
  assert.match(b.shown[0]!, /machining\/servo_bracket_1\/gcode\/01_/)
  assert.deepEqual(await b.m.pdf({ ...b.onScreen('servo_bracket_1'), lang: 'es' }), { ok: true, file: 'machining/servo_bracket_1/sheet.es.pdf' })
  assert.equal(code(await b.m.show({ ...b.onScreen('other'), confirmed: true })), 'no_esta')
})

test('with more plans than fit in the list, the last ones are kept and it says how many are left out', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const all = join(b.project, 'machining')
  const text = readFileSync(b.planFile(), 'utf8')
  rmSync(join(all, 'servo_bracket'), { recursive: true })
  // In the order of the names the first ones are the oldest.
  const total = 203
  for (let i = 0; i < total; i++) {
    const id = `p${String(i).padStart(3, '0')}`
    const when = new Date(Date.UTC(2026, 0, 1) + i * 60_000)
    mkdirSync(join(all, id))
    writeFileSync(join(all, id, 'plan.json'), text.replace('"id":"servo_bracket"', `"id":"${id}"`).replace(/"made_at":"[^"]*"/, `"made_at":"${when.toISOString()}"`))
    utimesSync(join(all, id, 'plan.json'), when, when)
  }
  const l = await b.m.list()
  assert.deepEqual([l.plans.length, l.more, l.unreadable, l.plans[0]!.id, l.plans.at(-1)!.id], [200, 3, 0, 'p202', 'p003'])
  assert.equal(l.plans[0]!.sha256, b.onScreen('p202').sha256)
})

test('a plan made with other rules gives neither its files nor its sheet, and the list says with which it was made', async () => {
  const text = 'Este plan lo hizo otra versión de TALOS, con otras reglas: genera el plan otra vez.'
  for (const rules of [RULES - 1, RULES + 1, null]) {
    const b = bench('good', { PEGA_RULES: String(rules) })
    await b.m.do(PLAN)
    await b.ended()
    assert.deepEqual(await b.m.show({ ...b.onScreen(), confirmed: true }), { ok: false, codigo: 'otras_reglas', texto: text }, String(rules))
    assert.deepEqual(await b.m.pdf({ ...b.onScreen(), lang: 'es' }), { ok: false, codigo: 'otras_reglas', texto: text })
    assert.deepEqual((await b.m.list()).plans.map((p) => p.rules), [rules])
    assert.deepEqual([b.shown, b.printed], [[], []])
  }
  // One from before there was a number.
  const old = bench('good')
  await old.m.do(PLAN)
  await old.ended()
  old.rewrite((p) => { delete p.rules })
  assert.equal(code(await old.m.show({ ...old.onScreen(), confirmed: true })), 'otras_reglas')
})

test('if the program does not say with which rules it plans now, no plan gives its files', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  // Opened again, and Python is no longer there.
  const later = new Machining({ ...b.m.d, env: { ...b.x.env, PEGA_MACHINING: 'no_module' } })
  assert.deepEqual(await later.show({ ...b.onScreen(), confirmed: true }), { ok: false, codigo: 'sin_programa', texto: 'El programa que prepara el mecanizado no contesta: no se puede comprobar que este plan siga valiendo.' })
  assert.deepEqual(b.shown, [])
})

test('G-code that is not as TALOS left it is not shown, nor is its sheet printed: what was simulated is something else', async () => {
  const text = 'Estos ficheros no son como los dejó TALOS: la simulación no vale para ellos. Genera el plan otra vez.'
  const cases: Record<string, (dir: string, all: string[]) => void> = {
    'other moves': (dir, all) => writeFileSync(join(dir, all[0]!), 'G0 Z-40\nG0 X200 Y200\n'),
    // With the size and the time it had.
    'one letter': (dir, all) => {
      const path = join(dir, all[0]!)
      const was = statSync(path)
      writeFileSync(path, readFileSync(path, 'utf8').replace('M5', 'M3'))
      utimesSync(path, was.atime, was.mtime)
    },
    empty: (dir, all) => writeFileSync(join(dir, all[1]!), ''),
    'the last one, gone': (dir, all) => rmSync(join(dir, all.at(-1)!)),
    'a folder in its place': (dir, all) => {
      rmSync(join(dir, all[1]!))
      mkdirSync(join(dir, all[1]!))
    },
    'a link out': (dir, all) => {
      const out = join(dir, '..', '..', 'copy.nc')
      cpSync(join(dir, all[1]!), out)
      rmSync(join(dir, all[1]!))
      symlinkSync(out, join(dir, all[1]!))
    },
    'without its fingerprints': (dir) => rmSync(join(dir, 'machining.json')),
    'fingerprints by halves': (dir) => writeFileSync(join(dir, 'machining.json'), '{"format":"talos-machining-files/1","files":['),
    'a plan of other fingerprints': (dir) => writeFileSync(join(dir, 'plan.json'), readFileSync(join(dir, 'plan.json'), 'utf8').replace('"ap_mm":1,', '"ap_mm":2,')),
  }
  for (const [name, change] of Object.entries(cases)) {
    const b = bench('good')
    await b.m.do(PLAN)
    await b.ended()
    const files = async () => (await b.m.list()).plans.map((p) => p.files)
    assert.deepEqual(await files(), ['same'], name)
    const dir = join(b.project, 'machining', 'servo_bracket')
    change(dir, (JSON.parse(readFileSync(b.planFile(), 'utf8')) as { gcode: { files: { file: string }[] } }).gcode.files.map((f) => f.file))
    assert.deepEqual(await b.m.show({ ...b.onScreen(), confirmed: true }), { ok: false, codigo: 'tocado', texto: text }, name)
    assert.deepEqual(await b.m.pdf({ ...b.onScreen(), lang: 'es' }), { ok: false, codigo: 'tocado', texto: text }, name)
    if (name !== 'one letter') assert.deepEqual(await files(), ['changed'], name)
    assert.deepEqual([b.shown, b.printed], [[], []])
  }
})

test('the sheet of a plan is not printed if it is not the one TALOS left, or if the part has changed since', async () => {
  const b = bench('good')
  b.x.pick = join(b.folder, 'leg.step')
  writeFileSync(b.x.pick, 'one')
  await b.m.importFile()
  await b.ended()
  await b.m.do({ ...PLAN, part: { source: 'imported', id: 'leg.step' } })
  await b.ended()
  const pdf = () => b.m.pdf({ ...b.onScreen('leg-step'), lang: 'es' })
  const solid = join(b.project, 'machining', 'imported', 'leg.step')
  writeFileSync(solid, 'another one')
  assert.equal(code(await pdf()), 'otro_diseno')
  writeFileSync(solid, 'one')
  const sheet = join(b.project, 'machining', 'leg-step', 'sheet.es.html')
  const was = readFileSync(sheet)
  writeFileSync(sheet, '<p>12 mm deep</p>')
  assert.equal(code(await pdf()), 'tocado')
  assert.deepEqual(b.printed, [])
  writeFileSync(sheet, was)
  assert.equal(((await pdf()) as { ok: boolean }).ok, true)
  // One with errors has no G-code, and its sheet is still good to look at.
  const bad = bench('blocked')
  await bad.m.do(PLAN)
  await bad.ended()
  assert.equal(((await bad.m.pdf({ ...bad.onScreen(), lang: 'es' })) as { ok: boolean }).ok, true)
})

test('a file changed between being looked at and being given: while the project answers, or while the sheet is printed', async () => {
  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const dir = join(b.project, 'machining', 'servo_bracket')
  b.rewrite((p) => { p.part = { ...p.part, ref: { source: 'assembly', assembly: 'bank', id: 'cover' }, solid: 'cover.step', sha256: createHash('sha256').update('one').digest('hex') } })
  writeFileSync(join(b.project, 'cover.step'), 'one')
  b.x.parts = { cover: 'cover.step' }
  const show = () => b.m.show({ ...b.onScreen(), confirmed: true })
  assert.deepEqual(await show(), { ok: true })
  const { parts, print } = b.m.d
  const first = join(dir, (JSON.parse(readFileSync(b.planFile(), 'utf8')) as { gcode: { files: { file: string }[] } }).gcode.files[0]!.file)
  const was = readFileSync(first)
  b.m.d.parts = async (x) => { writeFileSync(first, 'G0 Z-40\n'); return parts(x) }
  assert.equal(code(await show()), 'tocado')
  assert.equal(b.shown.length, 1)
  b.m.d.parts = parts
  writeFileSync(first, was)

  const sheet = join(dir, 'sheet.es.html')
  b.m.d.print = async (...x) => { writeFileSync(sheet, '<p>12 mm deep</p>'); return print(...x) }
  assert.equal(code(await b.m.pdf({ ...b.onScreen(), lang: 'es' })), 'tocado')
  assert.deepEqual(readdirSync(dir).filter((x) => /pdf|printed/.test(x)), [])
})

test('while a plan is being made, or its sheet printed, it says so: changing project then would lose it', async () => {
  const slow = bench('slow')
  assert.equal(slow.m.atWork(), null)
  await slow.m.do({ do: 'inspect', part: PLATE })
  assert.equal(slow.m.atWork(), null, 'looking at a part is done again')
  await slow.m.parar()
  await slow.m.do(PLAN)
  assert.equal(slow.m.atWork(), 'plan')
  await slow.m.parar()
  assert.equal(slow.m.atWork(), null)

  const b = bench('good')
  await b.m.do(PLAN)
  await b.ended()
  const during: unknown[] = []
  b.m.d.print = async () => { during.push(b.m.atWork()); throw new Error('no paper') }
  assert.equal(code(await b.m.pdf({ ...b.onScreen(), lang: 'es' })), 'interno')
  assert.deepEqual([during, b.m.atWork()], [['pdf'], null])
})

test('without a project nothing is asked for or read', async () => {
  const b = bench('good')
  b.x.project = null
  assert.equal(code(await b.m.do(PLAN)), 'sin_proyecto')
  assert.equal(code(await b.m.read({ id: 'servo_bracket', file: 'plan.json' })), 'no_esta')
  assert.deepEqual(await b.m.list(), { plans: [], unreadable: 0, more: 0, imported: [] })
})
