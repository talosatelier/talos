// «Machining» of the app against the real Python program, and not against its double (`machining-pega.mjs`): a double written by hand keeps
// passing when the names of the two sides are no longer the same. With the Python of .venv, or with TALOS_REAL_PYTHON=<python>.
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after } from 'node:test'
import { fileURLToPath } from 'node:url'
import { Machining, type State } from '../../electron/machining.ts'
import { buscarTrabajadores } from '../../electron/programa-aparte.ts'
import { buscarProgramas } from '../../electron/programas.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { readWhatCan } from '../../src/machining/read.ts'
import { foreignLibraries } from '../foreign-libraries.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const repo = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
const own = process.env.TALOS_REAL_PYTHON
const where = own ? { programa: own, carpeta: join(repo, 'workers') } : buscarTrabajadores(buscarProgramas({ env: {}, home: '/no', empaquetada: false, recursos: '', repo }))
const skip = 'motivo' in where ? 'the .venv is missing (bash workers/probar.sh --setup-only)' : false
const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-machining-real-')))
after(() => rmSync(base, { recursive: true, force: true }))
// With other people's libraries in front of its own, which are not to be seen (D-389).
const foreign = 'motivo' in where ? {} : foreignLibraries(where.programa, join(base, 'foreign'), { inPath: 'numpy', atHome: 'manifold3d' })

function bench(name: string) {
  mkdirSync(join(base, name))
  const { proyecto } = crearProyecto(join(base, name), 'completo')
  const seen: State[] = []
  const x = { pick: null as string | null }
  const m = new Machining({
    donde: () => where, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', ...foreign }, plazoPreguntar: 60_000, proyecto: () => proyecto, previewFolder: join(base, name, 'previews'),
    // What the service says of the assembly, which is what its file says.
    parts: async (id) => new Map((JSON.parse(readFileSync(join(proyecto, `${id}.json`), 'utf8')) as { parts: { id: string; solid: string }[] }).parts.map((p) => [p.id, p.solid])),
    pickFile: async () => x.pick, show: () => undefined, print: async () => new Uint8Array(), avisar: (e) => seen.push(structuredClone(e)),
  })
  const finished = async () => {
    for (let i = 0; i < 2400 && m.ahora().estado !== null; i++) await new Promise((r) => setTimeout(r, 50))
    assert.equal(m.ahora().estado, null, 'it did not finish')
    return m.ahora()
  }
  return { m, x, seen, proyecto, finished }
}
const assembly = (id: string) => ({ source: 'assembly', assembly: 'banco', id, params: {}, thickness_mm: null })

test('the real program: what it can do, and a part of the library looked at, with its phases', { skip, timeout: 180_000 }, async () => {
  const { m, seen, finished } = bench('library')
  const can = await m.quePuede()
  assert.equal(can.why, null)
  assert.ok(can.machining!.library.some((p) => p.id === 'servo_bracket'))
  // Without the number of its rules the app would give the files of no plan.
  assert.equal(readWhatCan(can.machining).rules, can.machining!.rules)
  assert.ok((can.machining!.rules ?? 0) >= 1)
  assert.deepEqual(await m.do({ do: 'inspect', part: { source: 'library', id: 'servo_bracket', params: {}, thickness_mm: null } }), { ok: true })
  const end = await finished()
  assert.equal(end.hecho?.id, 'preview', JSON.stringify(end))
  assert.ok(seen.some((e) => e.estado?.fase === 'reading'), JSON.stringify(seen))
  assert.equal((await m.read({ id: 'preview', file: 'inspect.json' })).ok, true)
})

test('the real program: it finds the part of an assembly and says why it cannot be read, in the language of the window', { skip, timeout: 180_000 }, async () => {
  // The «STEP» of the made-up project is only its first and last lines: it gets as far as reading it.
  for (const [lang, why] of [['es', /STEP/], ['en', /^It cannot be read as a STEP file/]] as const) {
    ponerIdioma(lang)
    try {
      const { m, finished } = bench(`assembly-${lang}`)
      assert.deepEqual(await m.do({ do: 'inspect', part: assembly('tapa') }), { ok: true })
      const { fallo } = await finished()
      assert.equal(fallo?.codigo, 'part_unreadable', JSON.stringify(fallo))
      assert.match(fallo!.texto, why)
      if (lang === 'es') assert.match(fallo!.texto, /^No se puede leer/)
    } finally {
      ponerIdioma('es')
    }
  }
})

test('the real program: a file of the person is brought into the project', { skip, timeout: 180_000 }, async () => {
  const { m, x, proyecto, finished } = bench('import')
  x.pick = join(base, 'my plate.step')
  writeFileSync(x.pick, 'ISO-10303-21;\nEND-ISO-10303-21;\n')
  assert.deepEqual(await m.importFile(), { ok: true })
  const end = await finished()
  assert.equal(end.hecho?.id, 'my_plate.step', JSON.stringify(end))
  assert.ok(existsSync(join(proyecto, 'machining', 'imported', 'my_plate.step')))
})
