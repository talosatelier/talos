// What «Electronics» sees through of the assembly that is open, with the sieve of its 3D, and what it says of what it does not draw.
import assert from 'node:assert/strict'
import test from 'node:test'
import type { ConjuntoServido } from '../../src/api/tipos.ts'
import type { MallaLeida } from '../../src/dominio/stl.ts'
import { keepBodies, mechanicsNote, openAssembly } from '../../src/electronics/mechanics.ts'
import { construirDibujable } from '../../src/visor/entrada.ts'

const AT = { position_mm: [1, 2, 3], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }
const mesh = (alcance = 10) => ({ triangulos: 12, alcance }) as unknown as MallaLeida
/** One that can be drawn, and one for each reason not to. */
function robot() {
  const parts = [
    { id: 'shell', at: AT, mesh: mesh() }, { id: 'crooked', at: null, mesh: mesh() }, { id: 'shell', at: AT, mesh: mesh() },
    { id: 'far', at: { ...AT, position_mm: [1e9, 0, 0] }, mesh: mesh() }, { id: 'lost', at: AT, mesh: null }, { id: null, at: AT, mesh: mesh() },
  ]
  const conjunto = {
    id: 'robot', fichas: new Map(), piezas: parts.map((p, indice) => ({ id: p.id, indice, malla: { disponible: true, id: `m${indice}`, triangulos: 12, origen: 'measure' } })),
    conjunto: { gravedad: null, componentes: [], uniones: [], piezas: parts.map((p) => ({ id: p.id, solido: null, colocacion: p.at, motivoColocacion: p.at ? null : 'su matriz no gira' })) },
  } as unknown as ConjuntoServido
  return { conjuntoId: 'robot', errorConjunto: null, conjunto, mallas: new Map(parts.flatMap((p, i) => (p.mesh ? [[`m${i}`, p.mesh] as const] : []))), erroresMalla: new Map([[4, 'La malla está a medias.']]) }
}

test('the parts seen through are those the 3D of the assembly draws, where it draws them; the others, with its reason', () => {
  const d = robot()
  const a = openAssembly(d)!
  const main = construirDibujable(d.conjunto, d.mallas, d.erroresMalla)
  assert.deepEqual([a.id, a.bodies], ['robot', [{ id: 'shell', mesh: d.mallas.get('m0'), placement: AT }]])
  assert.deepEqual(a.missing.map((m) => [m.nombre, m.motivo]), main.sinDibujo.map((m) => [m.nombre, m.motivo]))
  assert.equal(a.missing.length, 5)
  assert.equal(openAssembly({ ...d, conjuntoId: null, conjunto: null }), null)
})

test('what is not drawn of the assembly is said in one line, with how many and why; while it loads, nothing', () => {
  const a = openAssembly(robot())!
  const note = mechanicsNote('robot', a, false)!
  assert.match(note, /^5 piezas de «robot» no se ven aquí: crooked: .*su matriz no gira/)
  assert.match(note, /y 2 más/)
  assert.equal(mechanicsNote('robot', a, true), null)
  assert.match(mechanicsNote('robot', { ...a, missing: a.missing.slice(0, 1) }, false)!, /^Una pieza de «robot» no se ve aquí: crooked: /)
  assert.equal(mechanicsNote('robot', { ...a, missing: [] }, false), null)
})

test('a design of an assembly that is not the open one says so; one of none has nothing to say', () => {
  const a = openAssembly(robot())!
  assert.equal(mechanicsNote('arm', a, false), 'Este diseño es del conjunto «arm», que no está abierto: aquí no se ven sus piezas.')
  assert.equal(mechanicsNote('arm', null, false), mechanicsNote('arm', a, false))
  assert.equal(mechanicsNote('arm', null, true), null)
  assert.equal(mechanicsNote(null, a, false), null)
})

test('an assembly that is open and cannot be read is not said to be closed', () => {
  const broken = openAssembly({ ...robot(), conjunto: null, errorConjunto: 'Le falta una llave.' })!
  assert.deepEqual([broken.id, broken.bodies], ['robot', []])
  assert.equal(mechanicsNote('robot', broken, false), 'El conjunto «robot» está abierto, pero no se ha podido leer, y aquí no se ven sus piezas: Le falta una llave.')
  assert.equal(mechanicsNote('robot', { ...broken, unread: '' }, false), 'El conjunto «robot» está abierto, pero no se ha podido leer, y aquí no se ven sus piezas.')
  assert.equal(mechanicsNote('robot', broken, true), null)
  assert.match(mechanicsNote('arm', broken, false)!, /no está abierto/)
})

test('the project is read again: the parts seen through are the very same if none has changed, and others if one has, or its place', () => {
  const d = robot()
  const again = (x = d) => openAssembly({ ...x, conjunto: structuredClone({ ...x.conjunto, fichas: undefined }) as unknown as ConjuntoServido, mallas: new Map(x.mallas) })!.bodies
  const before = openAssembly(d)!.bodies
  assert.notEqual(again(), before)
  assert.equal(keepBodies(before, again()), before)
  const other = again({ ...d, mallas: new Map([...d.mallas, ['m0', mesh()]]) })
  assert.equal(keepBodies(before, other), other)
  const moved = again().map((b) => ({ ...b, placement: { ...b.placement!, position_mm: [1, 2, 4] as [number, number, number] } }))
  assert.equal(keepBodies(before, moved), moved)
  assert.equal(keepBodies(before, null), null)
  assert.equal(keepBodies(null, before), before)
  assert.deepEqual(keepBodies(before, []), [])
})
