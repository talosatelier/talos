// The exporter and the generator of the app against the real Python programs, and not against their doubles (`exportador-pega.mjs`,
// `generador-pega.mjs`): a double written by hand keeps passing when the names of the two sides are no longer the same.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after } from 'node:test'
import { fileURLToPath } from 'node:url'
import { buscarTrabajadores } from '../../electron/programa-aparte.ts'
import { buscarProgramas } from '../../electron/programas.ts'
import { Exportador, type EstadoExportador } from '../../electron/exportador.ts'
import { Generador, type EstadoGenerador } from '../../electron/simulador.ts'
import { foreignLibraries } from '../foreign-libraries.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const repo = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
const where = buscarTrabajadores(buscarProgramas({ env: {}, home: '/no', empaquetada: false, recursos: '', repo }))
const skip = 'motivo' in where ? 'the .venv is missing (bash workers/probar.sh --setup-only)' : false
const base = mkdtempSync(join(tmpdir(), 'talos-real-'))
after(() => rmSync(base, { recursive: true, force: true }))

function project(name: string): string {
  mkdirSync(join(base, name))
  return crearProyecto(join(base, name), 'completo').proyecto
}
const finished = async (busy: () => boolean) => {
  for (let i = 0; i < 2400 && busy(); i++) await new Promise((r) => setTimeout(r, 50))
  assert.equal(busy(), false, 'it did not finish')
}
// With other people's libraries in front of its own, which are not to be seen (D-389).
const foreign = 'motivo' in where ? {} : foreignLibraries(where.programa, base, { inPath: 'numpy', atHome: 'numpy' })
const common = { env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', ...foreign }, plazoPreguntar: 60_000 }

test('the real exporter: which formats it can do, and a project it cannot export, with its phase, its code and its reason', { skip, timeout: 180_000 }, async () => {
  const proyecto = project('export')
  const seen: EstadoExportador[] = []
  const x = new Exportador({ ...common, donde: () => where, proyecto: () => proyecto, hayConjunto: async () => true, avisar: (e) => seen.push(structuredClone(e)), ensenar: () => undefined })
  const can = await x.quePuede()
  assert.deepEqual(can.formatos.map((f) => f.formato), ['mjcf', 'usd'])
  assert.equal(can.formatos[0]!.se_puede, true)
  // The parts of the made-up project are not solids.
  assert.deepEqual(await x.exportar({ conjunto: 'banco', formato: 'mjcf', cargas: false }), { ok: true })
  await finished(() => x.ahora().estado !== null)
  assert.ok(seen.some((e) => e.estado?.fase === 'reading' && e.estado.hecho === 0 && e.estado.total === 5), JSON.stringify(seen))
  const failure = x.ahora().fallo
  assert.match(failure?.codigo ?? '', /^[a-z_]+$/, JSON.stringify(failure))
  assert.notEqual(failure!.codigo, 'internal', failure!.texto)
})

test('the real generator: which types there are, and one it cannot calculate, with its reason', { skip, timeout: 180_000 }, async () => {
  const proyecto = project('generate')
  const seen: EstadoGenerador[] = []
  const g = new Generador({ ...common, donde: () => where, proyecto: () => proyecto, piezas: async () => ['tapa'], avisar: (e) => seen.push(structuredClone(e)) })
  const can = await g.quePuede()
  assert.deepEqual(can.tipos.map((t) => [t.tipo, t.todavia ?? false]), [['finite_elements', false], ['fluids', true], ['heat', true], ['motion', true], ['vibration', true]])
  assert.deepEqual(await g.generar({ tipo: 'fluids', conjunto: 'banco', pieza: 'tapa' }), { ok: true })
  await finished(() => g.ahora().estado !== null)
  // Its own reason, not «it stopped» or «it cannot be understood», which is what the app says when it finds none.
  assert.equal(g.ahora().fallo?.texto, can.tipos[1]!.motivo, JSON.stringify(g.ahora()))
})
