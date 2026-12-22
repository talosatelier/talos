// Un encargo nuevo deja en el proyecto la habilidad de TALOS y su plantilla, sin pisar nada (encargo U5d, punto 6). Con la
// habilidad de verdad del repo.
import assert from 'node:assert/strict'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import { prepararProyecto } from '../../electron/lanzador/preparar.ts'

const HABILIDAD = fileURLToPath(new URL('../../../habilidad', import.meta.url))
const ETAPAS = ['1-encargo.md', '2-forma.md', '3-piezas.md', '4-conjunto.md', '5-informe.md']

function montar(t: TestContext) {
  const raiz = mkdtempSync(join(tmpdir(), 'preparar-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const proyecto = join(raiz, 'proyecto')
  mkdirSync(proyecto)
  const leer = (...r: string[]) => readFileSync(join(proyecto, ...r), 'utf8')
  return { raiz, proyecto, leer }
}

test('en una carpeta vacía: la habilidad entera en .claude/skills/talos, PROYECTO.md y las cinco etapas, y nada a medias', (t) => {
  const { proyecto, leer } = montar(t)
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD), { puestos: ['.claude/skills/talos', 'etapas/', 'PROYECTO.md'], dejados: [] })
  assert.equal(leer('.claude', 'skills', 'talos', 'SKILL.md'), readFileSync(join(HABILIDAD, 'SKILL.md'), 'utf8'))
  assert.ok(existsSync(join(proyecto, '.claude', 'skills', 'talos', 'plantilla', 'PROYECTO.md')))
  assert.equal(leer('PROYECTO.md'), readFileSync(join(HABILIDAD, 'plantilla', 'PROYECTO.md'), 'utf8'))
  assert.deepEqual(readdirSync(join(proyecto, 'etapas')).sort(), ETAPAS)
  assert.deepEqual(readdirSync(proyecto).sort(), ['.claude', 'PROYECTO.md', 'etapas'])
  assert.deepEqual(readdirSync(join(proyecto, '.claude', 'skills')), ['talos'])
})

test('lo que ya existe no se pisa: ni el encargo, ni una etapa, ni la habilidad que ya tenga; se dice, y la segunda vez no cambia nada', (t) => {
  const { proyecto, leer } = montar(t)
  mkdirSync(join(proyecto, 'etapas'))
  mkdirSync(join(proyecto, '.claude', 'skills', 'talos'), { recursive: true })
  writeFileSync(join(proyecto, 'PROYECTO.md'), 'mío')
  writeFileSync(join(proyecto, 'etapas', '2-forma.md'), 'mi forma')
  writeFileSync(join(proyecto, '.claude', 'skills', 'talos', 'SKILL.md'), 'mi habilidad')
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD), {
    puestos: ETAPAS.filter((e) => e !== '2-forma.md').map((e) => `etapas/${e}`), dejados: ['.claude/skills/talos', 'etapas/2-forma.md', 'PROYECTO.md'],
  })
  assert.deepEqual([leer('PROYECTO.md'), leer('etapas', '2-forma.md'), leer('.claude', 'skills', 'talos', 'SKILL.md')], ['mío', 'mi forma', 'mi habilidad'])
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
  symlinkSync(join(fuera, 'PROYECTO.md'), join(proyecto, 'PROYECTO.md'))
  const s = prepararProyecto(proyecto, HABILIDAD)
  assert.ok('dejados' in s && s.dejados.includes('PROYECTO.md'))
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
  assert.equal(leer('.claude', 'skills', 'talos', 'etapas', '1-encargo.md'), readFileSync(join(HABILIDAD, 'etapas', '1-encargo.md'), 'utf8'))
  assert.ok(existsSync(join(proyecto, '.claude', 'skills', 'talos', 'plantilla', 'PROYECTO.md')))
  assert.deepEqual(readdirSync(proyecto).sort(), ['.claude', 'pieza.step'])
  // La segunda vez, la que ya hay se deja.
  assert.deepEqual(prepararProyecto(proyecto, HABILIDAD, { plantilla: false }), { puestos: [], dejados: ['.claude/skills/talos'] })
})
