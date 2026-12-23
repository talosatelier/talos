import assert from 'node:assert/strict'
import test from 'node:test'
import { Exportador, leerHecho, leerQuePuede, puenteDeExportar, type EstadoExportar, type Pedido } from '../../src/exportador.ts'
import { crearPegaExportar, type OpcionesPegaExportar } from '../puente-exportar-pega.ts'

const un = () => new Promise((r) => setTimeout(r, 0))
async function banco(o: OpcionesPegaExportar = {}) {
  const p = crearPegaExportar(o)
  const x = { t: 0 }
  const s = new Exportador(p.puente, () => x.t)
  s.iniciar()
  await un()
  x.t = 1000
  return { p, s, x }
}
const P: Pedido = { conjunto: 'banco', formato: 'mjcf', cargas: true }
const HECHO = { ...P, carpeta: 'exportado/banco_mjcf', avisos: [], mas: 0, noCubre: ['El rozamiento.'], masNoCubre: 0, leido: true, apartada: null }

test('sin puente, o con uno a medias, no se exporta', () => {
  for (const x of [undefined, null, {}, { hacer: () => 1 }, 'x']) assert.equal(puenteDeExportar(x), null)
  assert.ok(puenteDeExportar(crearPegaExportar().puente))
})

test('no pregunta qué se puede hasta que hace falta, y lo que sabía se queda mientras vuelve a preguntar', async () => {
  const { p, s } = await banco({ quePuede: { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: false, motivo: 'Falta usd-core.' }] } })
  const formatos = (): EstadoExportar['formatos'] => s.estado.formatos
  assert.deepEqual([p.preguntas, formatos()], [0, null])
  await s.preguntar()
  assert.deepEqual(s.estado.formatos, [{ formato: 'mjcf', sePuede: true, motivo: null }, { formato: 'usd', sePuede: false, motivo: 'Falta usd-core.' }])
  p.opciones.quePuede = { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: true }] }
  const q = s.preguntar()
  assert.equal(formatos()?.length, 2)
  await q
  assert.equal(formatos()![1]!.sePuede, true)
  p.puente.quePuede = () => Promise.reject(new Error('x'))
  await s.preguntar()
  assert.deepEqual([s.estado.formatos, s.estado.motivo], [[], 'La aplicación no contesta.'])
})

test('doble pulsación: pide una y no la para; y lo que iba a parar lo que acabó no pide otra', async () => {
  const { p, s, x } = await banco()
  void s.hacer(P)
  void s.hacer(P)
  await s.parar()
  assert.deepEqual([p.pedidas, p.canceladas], [[P], 0])
  x.t = 5000
  p.poner({ hecho: HECHO })
  assert.deepEqual([s.estado.enMarcha, s.estado.hecho], [null, HECHO])
  await s.hacer(P)
  assert.equal(p.pedidas.length, 1)
  x.t = 6000
  await s.hacer(P)
  assert.equal(p.pedidas.length, 2)
  assert.equal(s.estado.hecho, null, 'lo de antes ya no vale')
  x.t = 7000
  await s.parar()
  assert.deepEqual([p.canceladas, s.estado.enMarcha, s.estado.fallo, s.estado.hecho], [1, null, null, null])
})

test('un «nada en marcha» de antes de empezar no cuenta como que ha acabado', async () => {
  const { p, s } = await banco()
  let contesta: (x: unknown) => void = () => undefined
  p.puente.hacer = (y) => { p.pedidas.push(y); return new Promise((r) => { contesta = r }) }
  void s.hacer(P)
  p.poner({ fallo: { ...P, texto: 'La de antes.' } })
  assert.equal(s.estado.enMarcha?.conjunto, 'banco')
  assert.equal(s.estado.fallo, null)
  contesta({ ok: true })
  await un()
  p.poner({ hecho: HECHO })
  assert.deepEqual([s.estado.enMarcha, s.estado.hecho], [null, HECHO])
})

test('si la aplicación dice que no o no contesta, se dice y no se queda exportando; pararla antes de empezar no es un fallo', async () => {
  const no = await banco({ niega: { ok: false, codigo: 'peticion_mala', texto: 'Eso ya no está en el proyecto abierto.' } })
  await no.s.hacer(P)
  assert.deepEqual([no.s.estado.enMarcha, no.s.estado.fallo], [null, { ...P, texto: 'Eso ya no está en el proyecto abierto.' }])
  const rota = await banco()
  rota.p.puente.hacer = () => Promise.reject(new Error('x'))
  await rota.s.hacer(P)
  assert.deepEqual([rota.s.estado.enMarcha, rota.s.estado.fallo?.texto], [null, 'La aplicación no contesta.'])
  const parada = await banco({ niega: { ok: false, codigo: 'parado', texto: 'Se ha parado antes de empezar.' } })
  await parada.s.hacer(P)
  assert.deepEqual([parada.s.estado.enMarcha, parada.s.estado.fallo], [null, null])
  // «Ocupado»: lo que de verdad está en marcha sigue en marcha.
  const ocupada = await banco({ niega: { ok: false, codigo: 'ocupado', texto: 'Se está exportando otro.' } })
  const g = ocupada.s.hacer(P)
  ocupada.p.poner({ estado: { ...P, conjunto: 'otro', fase: 'mallando', hecho: 1, total: 5 } })
  await g
  assert.deepEqual([ocupada.s.estado.enMarcha?.conjunto, ocupada.s.estado.fallo], ['otro', null])
})

test('el motivo de un «no» se queda aunque después llegue que no hay nada en marcha; a una página recién cargada que creía que sí, la suelta', async () => {
  const { p, s } = await banco({ niega: { ok: false, codigo: 'sin_servicio', texto: 'No se ha podido leer el proyecto.' } })
  await s.hacer(P)
  p.poner({})
  assert.deepEqual([s.estado.enMarcha, s.estado.fallo?.texto], [null, 'No se ha podido leer el proyecto.'])
  const recargada = await banco({ estado: { ...P, fase: '', hecho: null, total: null } })
  assert.ok(recargada.s.estado.enMarcha)
  recargada.p.poner({})
  assert.equal(recargada.s.estado.enMarcha, null)
})

test('parar mientras se comprueba el conjunto se ve en el acto; si la aplicación no contesta que sí, sigue en marcha', async () => {
  const { p, s, x } = await banco()
  const contestan: ((r: unknown) => void)[] = []
  p.puente.hacer = (y) => { p.pedidas.push(y); return new Promise((r) => { contestan.push(r) }) }
  void s.hacer(P)
  for (const no of [() => Promise.reject(new Error('x')), () => Promise.resolve({ ok: false }), () => Promise.resolve(undefined)]) {
    x.t += 1000
    p.puente.cancelar = no
    await s.parar()
    assert.equal(s.estado.enMarcha?.conjunto, 'banco')
  }
  p.puente.cancelar = () => Promise.resolve({ ok: true })
  await s.parar()
  assert.deepEqual([s.estado.enMarcha, s.estado.fallo], [null, null])
  // Lo que conteste ya no toca la siguiente.
  x.t += 1000
  void s.hacer(P)
  contestan[0]!({ ok: false, codigo: 'parado', texto: 'Se ha parado antes de empezar.' })
  await un()
  p.poner({})
  assert.equal(s.estado.enMarcha?.conjunto, 'banco')
  contestan[1]!({ ok: true })
  await un()
  p.poner({ hecho: HECHO })
  assert.deepEqual(s.estado.hecho, HECHO)
})

test('parar cuando la aplicación ya la hacía: no se da por parada hasta que lo dice, y puede acabar en hecho', async () => {
  const { p, s, x } = await banco()
  await s.hacer(P)
  x.t = 3000
  p.puente.cancelar = () => Promise.resolve({ ok: true })
  await s.parar()
  assert.ok(s.estado.enMarcha)
  p.poner({ hecho: { ...HECHO, apartada: 'exportado/banco_mjcf_1' } })
  assert.deepEqual([s.estado.enMarcha, s.estado.hecho?.apartada], [null, 'exportado/banco_mjcf_1'])
})

test('al recargar a medias, la página nueva sabe lo que hay: en marcha, hecho o fallido', async () => {
  assert.deepEqual((await banco({ estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } })).s.estado.enMarcha, { ...P, fase: 'mallando', hecho: 1, total: 5 })
  assert.deepEqual((await banco({ hecho: HECHO })).s.estado.hecho, HECHO)
  assert.deepEqual((await banco({ fallo: { ...P, texto: 'No.' } })).s.estado.fallo, { ...P, texto: 'No.' })
  assert.deepEqual((await banco({ fallo: { ...P, codigo: 'faltan_cargas', texto: 'No.' } })).s.estado.fallo, { ...P, codigo: 'faltan_cargas', texto: 'No.' })
  assert.deepEqual((await banco({ fallo: { ...P, codigo: 3, texto: 'No.' } })).s.estado.fallo, { ...P, texto: 'No.' })
})

test('lo que llega mal no se cree: ni formatos, ni fases, ni cuentas, ni avisos', async () => {
  const { p, s } = await banco({ quePuede: 'sí' })
  await s.preguntar()
  assert.deepEqual([s.estado.formatos, s.estado.motivo], [[], 'no se sabe por qué.'])
  p.poner({ estado: { ...P, fase: 'x'.repeat(500), hecho: -1, total: '5' } })
  assert.deepEqual(s.estado.enMarcha, { ...P, fase: 'x'.repeat(40), hecho: null, total: null })
  for (const malo of [{ conjunto: 3 }, [], 'x', { conjunto: 'banco', formato: 'mjcf' }]) {
    p.poner({ estado: malo, fallo: malo, hecho: malo })
    assert.deepEqual([s.estado.enMarcha, s.estado.fallo, s.estado.hecho], [null, null, null])
  }
  assert.deepEqual(leerQuePuede({ formatos: [{ formato: 'mjcf', se_puede: 1 }, { formato: 'otro', se_puede: true }, null] }).formatos, [{ formato: 'mjcf', sePuede: false, motivo: null }])
  assert.equal(leerHecho({ ...HECHO, carpeta: 3 }), null)
  assert.deepEqual(leerHecho({ ...HECHO, avisos: ['a', 3, ' '], mas: 'x', noCubre: ['b', null], masNoCubre: -1, leido: 1, apartada: 7 }), { ...HECHO, avisos: ['a'], noCubre: ['b'], leido: false })
  assert.deepEqual(leerHecho({ ...HECHO, avisos: undefined, noCubre: 'x' }), { ...HECHO, noCubre: [] })
  assert.equal(leerHecho({ ...HECHO, apartada: '' })?.apartada, '')
})

test('enseñar la carpeta: si no se puede, se dice; y se deja de decir al exportar otra vez', async () => {
  const { p, s, x } = await banco({ hecho: HECHO, ensena: { ok: false, codigo: 'no_esta', texto: 'No se puede enseñar esa carpeta.' } })
  await s.ensenar()
  assert.equal(s.estado.noEnsenada, 'No se puede enseñar esa carpeta.')
  p.opciones.ensena = { ok: true }
  await s.ensenar()
  assert.equal(s.estado.noEnsenada, null)
  p.puente.ensenar = () => Promise.reject(new Error('x'))
  await s.ensenar()
  assert.equal(s.estado.noEnsenada, 'La aplicación no contesta.')
  x.t = 9000
  await s.hacer(P)
  assert.equal(s.estado.noEnsenada, null)
})
