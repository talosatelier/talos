// Un encargo nuevo deja en el proyecto la habilidad de TALOS y su plantilla, sin pisar nada (encargo U5d, punto 6). Con la
// habilidad de verdad del repo.
import assert from 'node:assert/strict'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import { prepararProyecto } from '../../electron/lanzador/preparar.ts'

const HABILIDAD = fileURLToPath(new URL('../../../skill', import.meta.url))
const ETAPAS = ['1-brief.md', '2-shape.md', '3-parts.md', '4-assembly.md', '5-report.md']

function montar(t: TestContext) {
  const raiz = mkdtempSync(join(tmpdir(), 'preparar-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const proyecto = join(raiz, 'project')
  mkdirSync(proyecto)
  const leer = (...r: string[]) => readFileSync(join(proyecto, ...r), 'utf8')
  return { raiz, proyecto, leer }
}

test('en una carpeta vacía: la habilidad entera en .claude/skills/talos, PROJECT.md y las cinco etapas, y nada a medias', (t) => {
  const { proyecto, leer } = montar(t)
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD), { puestos: ['.claude/skills/talos', 'PROJECT.md', 'stages/'], dejados: [] })
  assert.equal(leer('.claude', 'skills', 'talos', 'SKILL.md'), readFileSync(join(HABILIDAD, 'SKILL.md'), 'utf8'))
  assert.ok(existsSync(join(proyecto, '.claude', 'skills', 'talos', 'template', 'PROJECT.md')))
  assert.equal(leer('PROJECT.md'), readFileSync(join(HABILIDAD, 'template', 'PROJECT.md'), 'utf8'))
  assert.deepEqual(readdirSync(join(proyecto, 'stages')).sort(), ETAPAS)
  assert.deepEqual(readdirSync(proyecto).sort(), ['.claude', 'PROJECT.md', 'stages'])
  assert.deepEqual(readdirSync(join(proyecto, '.claude', 'skills')), ['talos'])
})

test('lo que ya existe no se pisa: ni el encargo, ni una etapa, ni la habilidad que ya tenga; se dice, y la segunda vez no cambia nada', (t) => {
  const { proyecto, leer } = montar(t)
  mkdirSync(join(proyecto, 'stages'))
  mkdirSync(join(proyecto, '.claude', 'skills', 'talos'), { recursive: true })
  writeFileSync(join(proyecto, 'PROJECT.md'), 'mío')
  writeFileSync(join(proyecto, 'stages', '2-shape.md'), 'mi forma')
  writeFileSync(join(proyecto, '.claude', 'skills', 'talos', 'SKILL.md'), 'mi habilidad')
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD), {
    puestos: ETAPAS.filter((e) => e !== '2-shape.md').map((e) => `stages/${e}`), dejados: ['.claude/skills/talos', 'PROJECT.md', 'stages/2-shape.md'],
  })
  assert.deepEqual([leer('PROJECT.md'), leer('stages', '2-shape.md'), leer('.claude', 'skills', 'talos', 'SKILL.md')], ['mío', 'mi forma', 'mi habilidad'])
  assert.deepEqual(readdirSync(join(proyecto, '.claude', 'skills', 'talos')), ['SKILL.md'], 'la habilidad que hay se queda entera como está')
  const r = prepararProyecto(proyecto, HABILIDAD)
  assert.deepEqual('puestos' in r && r.puestos, [])
})

test('no escribe a través de un enlace: dice cuál, y fuera no aparece nada; un enlace en el sitio de un fichero cuenta como que ya está', (t) => {
  const { raiz, proyecto } = montar(t)
  const fuera = join(raiz, 'fuera')
  mkdirSync(fuera)
  symlinkSync(fuera, join(proyecto, '.claude'))
  const r = prepararProyecto(proyecto, HABILIDAD)
  assert.ok('error' in r && /«\.claude» no es una carpeta/.test(r.error), JSON.stringify(r))
  assert.deepEqual(readdirSync(fuera), [])
  rmSync(join(proyecto, '.claude'))
  symlinkSync(join(fuera, 'PROJECT.md'), join(proyecto, 'PROJECT.md'))
  const s = prepararProyecto(proyecto, HABILIDAD)
  assert.ok('dejados' in s && s.dejados.includes('PROJECT.md'))
  assert.deepEqual(readdirSync(fuera), [], 'un enlace roto no se sigue')
})

test('sin permiso para escribir, o sin la habilidad en la instalación: lo dice en llano', { skip: process.getuid?.() === 0 }, (t) => {
  const { raiz, proyecto } = montar(t)
  chmodSync(proyecto, 0o555)
  const r = prepararProyecto(proyecto, HABILIDAD)
  chmodSync(proyecto, 0o755)
  assert.ok('error' in r && /No se puede escribir/.test(r.error), JSON.stringify(r))
  assert.ok('error' in prepararProyecto(proyecto, join(raiz, 'no')))
  assert.deepEqual(readdirSync(proyecto), [])
})

test('H7: solo la habilidad (para el motor): en .claude/skills/talos con sus etapas y su plantilla, y la raíz del proyecto sin tocar', (t) => {
  const { proyecto, leer } = montar(t)
  writeFileSync(join(proyecto, 'pieza.step'), 'mía')
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD, { plantilla: false }), { puestos: ['.claude/skills/talos'], dejados: [] })
  assert.equal(leer('.claude', 'skills', 'talos', 'stages', '1-brief.md'), readFileSync(join(HABILIDAD, 'stages', '1-brief.md'), 'utf8'))
  assert.ok(existsSync(join(proyecto, '.claude', 'skills', 'talos', 'template', 'PROJECT.md')))
  assert.deepEqual(readdirSync(proyecto).sort(), ['.claude', 'pieza.step'])
  // La segunda vez, la que ya hay se deja.
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD, { plantilla: false }), { puestos: [], dejados: ['.claude/skills/talos'] })
})
