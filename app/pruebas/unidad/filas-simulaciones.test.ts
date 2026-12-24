import assert from 'node:assert/strict'
import test from 'node:test'
import type { Simulacion, Simulaciones } from '../../src/api/tipos.ts'
import { filasDeSimulaciones, sinGenerador, textoDeFase, TIPOS_EN_ORDEN, type DatosDeFilas, type EstadoSimulador } from '../../src/dominio/filas-simulaciones.ts'

const sim = (id: string, tipo: string, pieza: string | null, al_dia: boolean | null, generado = '2026-12-04T22:26:00Z') =>
  ({ id, tipo, titulo: id, pieza, al_dia, generado }) as Simulacion
const lista = (...s: Simulacion[]): Simulaciones => ({ conjunto: 'banco', simulaciones: s, raras: [], avisos: [] })
const TODOS = new Map(TIPOS_EN_ORDEN.map((t) => [t, { sePuede: true, motivo: null }]))
const listo = (x: Partial<EstadoSimulador> = {}): EstadoSimulador => ({ tipos: TODOS, motivo: null, enMarcha: null, cola: [], fallos: [], ...x })
const filas = (x: Partial<DatosDeFilas>) => filasDeSimulaciones({ simulaciones: lista(), sinLista: null, parado: null, conjunto: 'banco', piezas: ['base', 'tapa'], elegida: null, abierta: null, simulador: listo(), ...x })
const que = (x: Partial<DatosDeFilas>, i = 0) => filas(x)[i]!.lineas.map((l) => [l.pieza, l.simulacion?.id ?? null, l.accion.que])

test('siempre las cinco del contrato y en su orden, también sin nada; las que no conocemos, detrás', () => {
  assert.deepEqual(filas({}).map((f) => f.nombre), ['Tensiones', 'Fluidos', 'Calor', 'Movimiento', 'Vibración'])
  assert.deepEqual(filas({ simulaciones: null, sinLista: 'Sin conexión.', conjunto: null, piezas: [], simulador: sinGenerador() }).map((f) => f.tipo), [...TIPOS_EN_ORDEN])
  assert.deepEqual(filas({ simulaciones: lista(sim('a', 'acustica', null, true)) }).map((f) => f.tipo), [...TIPOS_EN_ORDEN, 'acustica'])
})

test('de una pieza: sin hacer, generar; al día, la fecha; cambiada, regenerar; si no se puede, por qué; y si no existe, se dice aparte', () => {
  const p = { elegida: 'tapa' }
  assert.deepEqual(que(p), [['tapa', null, 'generar']])
  assert.deepEqual(que({ ...p, simulaciones: lista(sim('a', 'finite_elements', 'tapa', true)) }), [['tapa', 'a', 'fecha']])
  assert.deepEqual(que({ ...p, simulaciones: lista(sim('a', 'finite_elements', 'tapa', false)) }), [['tapa', 'a', 'regenerar']])
  // La de otra pieza no cuenta: la tapa sigue sin hacer.
  assert.deepEqual(que({ ...p, simulaciones: lista(sim('a', 'finite_elements', 'base', true)) }), [['tapa', null, 'generar']])
  const no = listo({ tipos: new Map([['finite_elements', { sePuede: false, motivo: 'Falta el mallador.' }]]) })
  assert.deepEqual(filas({ ...p, simulador: no })[0]!.lineas[0]!.accion, { que: 'no_se_puede', motivo: 'Falta el mallador.' })
  // Un tipo del que el generador no dice nada tampoco se ofrece, y no se promete: solo el que dice que aún no existe.
  assert.equal(filas({ ...p, simulador: no })[1]!.lineas[0]!.accion.que, 'no_se_puede')
  const aun = listo({ tipos: new Map([['fluids', { sePuede: false, todavia: true, motivo: 'TALOS aún no sabe hacerla.' }]]) })
  assert.deepEqual(filas({ ...p, simulador: aun })[1]!.lineas[0]!.accion, { que: 'luego' })
  // Cambiada y sin poder regenerarla: se dice que es de antes, no se ofrece un botón muerto.
  assert.equal(filas({ ...p, simulador: no, simulaciones: lista(sim('a', 'finite_elements', 'tapa', false)) })[0]!.lineas[0]!.accion.que, 'de_antes')
})

test('no saber si está al día no es estarlo ni pide regenerar: la fecha, y se dice', () => {
  const a = filas({ simulaciones: lista(sim('a', 'fluids', null, null)) })[1]!.lineas[0]!.accion
  assert.deepEqual(a, { que: 'fecha', generado: '2026-12-04T22:26:00Z', alDia: null })
})

test('con el conjunto elegido, las tensiones van pieza a pieza; los demás tipos, del conjunto', () => {
  assert.deepEqual(que({}), [['base', null, 'generar'], ['tapa', null, 'generar']])
  assert.deepEqual(que({}, 1), [[null, null, 'generar']])
  // Dos simulaciones de la misma pieza: las dos, y la pieza que falta se puede generar.
  const dos = lista(sim('a', 'finite_elements', 'tapa', true), sim('b', 'finite_elements', 'tapa', true))
  assert.deepEqual(que({ simulaciones: dos }), [['base', null, 'generar'], ['tapa', 'a', 'fecha'], ['tapa', 'b', 'fecha']])
  // Sin generador, solo lo que hay: nada de una lista de «no se puede» por pieza.
  assert.deepEqual(que({ simulaciones: dos, simulador: sinGenerador() }), [['tapa', 'a', 'fecha'], ['tapa', 'b', 'fecha']])
  assert.deepEqual(que({ simulador: sinGenerador() }), [[null, null, 'no_se_puede']])
  // Una de una pieza que ya no está en el conjunto no se pierde, y no se ofrece regenerar lo que no está.
  assert.deepEqual(que({ simulaciones: lista(sim('v', 'finite_elements', 'quitada', false)), piezas: ['base'] }), [['base', null, 'generar'], ['quitada', 'v', 'de_antes']])
  // Una del conjunto entero de un tipo de pieza, igual.
  assert.deepEqual(que({ simulaciones: lista(sim('v', 'finite_elements', null, null)), piezas: ['base'] }), [['base', null, 'generar'], [null, 'v', 'fecha']])
})

test('la que se ve en el visor no se pierde al elegir otra pieza', () => {
  const s = lista(sim('a', 'finite_elements', 'tapa', true))
  assert.deepEqual(que({ elegida: 'base', simulaciones: s }), [['base', null, 'generar']])
  assert.deepEqual(que({ elegida: 'base', abierta: 'a', simulaciones: s }), [['base', null, 'generar'], ['tapa', 'a', 'fecha']])
})

test('si ya hay otra al día de lo mismo, la vieja no pide regenerarse', () => {
  const s = lista(sim('vieja', 'finite_elements', 'tapa', false), sim('nueva', 'finite_elements', 'tapa', true))
  assert.deepEqual(que({ elegida: 'tapa', simulaciones: s }), [['tapa', 'vieja', 'de_antes'], ['tapa', 'nueva', 'fecha']])
})

test('generando: su fila dice la fase y las demás esperan; otra pieza del mismo tipo también se ve para poder pararla', () => {
  const enMarcha = { tipo: 'finite_elements', conjunto: 'banco', pieza: 'tapa', fase: 'meshing', hecho: 2, total: 5 }
  const f = filas({ elegida: 'tapa', simulador: listo({ enMarcha }) })
  assert.deepEqual(f[0]!.lineas[0]!.accion, { que: 'marcha', fase: 'meshing', hecho: 2, total: 5, esperan: 0 })
  assert.deepEqual(f[1]!.lineas[0]!.accion, { que: 'generar', espera: 'Espera a que acabe la de ahora, o párala.' })
  const otra = filas({ elegida: 'base', simulador: listo({ enMarcha }) })[0]!
  assert.deepEqual(otra.lineas.map((l) => [l.pieza, l.accion.que]), [['base', 'generar'], ['tapa', 'marcha']])
  // La de otro conjunto no se pinta como si fuera de este, pero ocupa.
  const ajena = filas({ elegida: 'tapa', conjunto: 'otro', simulador: listo({ enMarcha }) })[0]!
  assert.deepEqual(ajena.lineas.map((l) => l.accion.que), ['generar'])
  assert.equal((ajena.lineas[0]!.accion as { espera: string | null }).espera, 'Espera a que acabe la de ahora («banco»), o párala.')
})

test('si falló, reintentar con su motivo; solo en lo que falló', () => {
  const fallo = { tipo: 'finite_elements', conjunto: 'banco', pieza: 'tapa', texto: 'First run “Stands”.' }
  const f = filas({ simulador: listo({ fallos: [fallo] }) })[0]!
  assert.deepEqual(f.lineas.map((l) => l.accion.que), ['generar', 'reintentar'])
  assert.deepEqual(f.lineas[1]!.accion, { que: 'reintentar', motivo: 'First run “Stands”.', espera: null })
})

test('sin la lista no se sabe qué está hecho: no se ofrece generar, se dice por qué; mientras se lee, se espera', () => {
  for (const f of filas({ simulaciones: null, sinLista: 'Sin conexión con el servicio.' })) {
    assert.deepEqual(f.lineas.map((l) => l.accion), [{ que: 'no_se_puede', motivo: 'Sin conexión con el servicio.' }])
  }
  for (const f of filas({ simulaciones: null })) assert.deepEqual(f.lineas.map((l) => l.accion.que), ['mirando'])
  // Se perdió la conexión: lo que había se sigue viendo, pero no se lanza nada sobre lo que puede no estar al día.
  const f = filas({ elegida: 'tapa', parado: 'Sin conexión.', simulaciones: lista(sim('a', 'finite_elements', 'tapa', false)) })
  assert.deepEqual(f[0]!.lineas[0]!.accion, { que: 'regenerar', espera: 'Sin conexión.' })
})

test('la fase se dice corta, con cuánto lleva si lo dice', () => {
  assert.equal(textoDeFase('meshing', 2, 5), 'mallando 2/5')
  assert.equal(textoDeFase('solving finer', null, null), 'calculando más fino')
  assert.equal(textoDeFase('Se sostiene', 0, 1), 'Se sostiene 0/1')
  assert.equal(textoDeFase('', null, null), 'empezando')
})

test('la fila plegada: regenerar solo las caducadas; si no hay, generar las que faltan; si no, reintentar; todas hechas, la última fecha', () => {
  const piezas = ['base', 'tapa', 'soporte']
  const g = (x: Partial<DatosDeFilas>) => filas({ piezas, ...x })[0]!.grupo
  const tipo = 'finite_elements'
  const tapa = sim('t', tipo, 'tapa', false)
  assert.deepEqual(g({}), { que: 'generar', piezas, espera: null })
  assert.deepEqual(g({ simulaciones: lista(tapa) }), { que: 'regenerar', piezas: ['tapa'], espera: null })
  assert.deepEqual(g({ simulaciones: lista(tapa, { ...tapa, id: 't2' }) }), { que: 'regenerar', piezas: ['tapa'], espera: null })
  assert.deepEqual(g({ simulaciones: lista({ ...tapa, al_dia: true }) }), { que: 'generar', piezas: ['base', 'soporte'], espera: null })
  const fallos = [{ tipo, conjunto: 'banco', pieza: 'base', texto: 'x' }]
  const dos = lista(sim('t', tipo, 'tapa', true, '2026-12-04T10:00:00Z'), sim('s', tipo, 'soporte', true, '2026-12-05T10:00:00Z'))
  assert.deepEqual(g({ simulador: listo({ fallos }) }), { que: 'generar', piezas: ['tapa', 'soporte'], espera: null })
  assert.deepEqual(g({ simulaciones: dos, simulador: listo({ fallos }) }), { que: 'reintentar', piezas: ['base'], espera: null })
  const fecha = g({ simulaciones: dos, piezas: ['tapa', 'soporte'] })
  assert.equal(fecha.que === 'linea' && fecha.linea.simulacion?.id, 's')
  // Sin generador y con una de antes: no hay nada que pulsar (la cuenta lo dice), ni una fecha que la tape.
  assert.deepEqual(g({ simulaciones: lista(tapa, sim('s', tipo, 'soporte', true)), simulador: sinGenerador() }), { que: 'nada' })
})

test('con cola: la de ahora dice cuántas esperan, las que esperan lo dicen y las demás no se pueden pulsar', () => {
  const p = (pieza: string) => ({ tipo: 'finite_elements', conjunto: 'banco', pieza })
  const simulador = listo({ enMarcha: { ...p('tapa'), fase: '', hecho: null, total: null }, cola: [p('base')], fallos: [{ ...p('soporte'), texto: 'x' }] })
  const f = filas({ piezas: ['base', 'tapa', 'soporte'], simulador })
  assert.deepEqual(f[0]!.lineas.map((l) => l.accion.que), ['cola', 'marcha', 'reintentar'])
  assert.equal(f[0]!.grupo.que === 'linea' && f[0]!.grupo.linea.pieza, 'tapa')
  assert.equal(f[0]!.lineas[1]!.accion.que === 'marcha' && f[0]!.lineas[1]!.accion.esperan, 1)
  // Con otra pieza elegida, la que está en marcha se ve; en otro conjunto, no se pinta ninguna como suya.
  assert.deepEqual(filas({ elegida: 'base', simulador })[0]!.lineas.map((l) => l.accion.que), ['cola', 'marcha'])
  assert.deepEqual(filas({ conjunto: 'otro', simulador })[0]!.lineas.map((l) => l.accion.que), ['generar', 'generar'])
})
