import assert from 'node:assert/strict'
import test from 'node:test'
import { leerTipos, puenteDeSimulaciones, Simulador } from '../../src/simulador.ts'
import { crearPegaSim, type OpcionesPegaSim } from '../puente-simulaciones-pega.ts'

const un = () => new Promise((r) => setTimeout(r, 0))
async function banco(o: OpcionesPegaSim = {}) {
  const p = crearPegaSim(o)
  const x = { t: 0, acabadas: 0 }
  const s = new Simulador(p.puente, () => { x.acabadas++ }, () => x.t)
  s.iniciar()
  await un()
  x.t = 1000
  return { p, s, x }
}

test('sin puente, o con uno a medias, no hay generador', () => {
  for (const x of [undefined, null, {}, { generar: () => 1 }, 'x']) assert.equal(puenteDeSimulaciones(x), null)
  assert.ok(puenteDeSimulaciones(crearPegaSim().puente))
})

test('doble pulsación: pide una y no la para; y lo que iba a parar lo que acabó no pide otra', async () => {
  const { p, s, x } = await banco()
  void s.generar('calor', 'banco', [null])
  void s.generar('calor', 'banco', [null])
  await s.parar()
  assert.equal(p.pedidas.length, 1)
  assert.equal(p.canceladas, 0)
  x.t = 5000
  p.poner(null)
  assert.equal(x.acabadas, 1)
  await s.generar('calor', 'banco', [null])
  assert.equal(p.pedidas.length, 1)
  x.t = 6000
  await s.generar('calor', 'banco', [null])
  assert.equal(p.pedidas.length, 2)
  x.t = 7000
  await s.parar()
  assert.equal(p.canceladas, 1)
  assert.equal(s.estado.enMarcha, null)
})

test('si la aplicación dice que no o no contesta, se dice y no se queda «generando» para siempre', async () => {
  const no = await banco({ niega: { ok: false, codigo: 'peticion_mala', texto: 'Eso ya no está en el proyecto abierto.' } })
  await no.s.generar('calor', 'banco', ['tapa'])
  assert.equal(no.s.estado.enMarcha, null)
  assert.deepEqual(no.s.estado.fallos, [{ tipo: 'calor', conjunto: 'banco', pieza: 'tapa', texto: 'Eso ya no está en el proyecto abierto.' }])
  const rota = await banco()
  rota.p.puente.generar = () => Promise.reject(new Error('x'))
  await rota.s.generar('calor', 'banco', [null])
  assert.equal(rota.s.estado.enMarcha, null)
  assert.equal(rota.s.estado.fallos[0]?.texto, 'La aplicación no contesta.')
  // «Ocupado»: lo que de verdad está en marcha sigue en marcha.
  const ocupada = await banco({ niega: { ok: false, codigo: 'ocupado', texto: 'Se está generando otra.' } })
  const g = ocupada.s.generar('calor', 'banco', [null])
  ocupada.p.poner({ tipo: 'fluidos', conjunto: 'banco', pieza: null, fase: 'mallando', hecho: 1, total: 2 })
  await g
  assert.equal(ocupada.s.estado.enMarcha?.tipo, 'fluidos')
})

test('lo que llega mal no se cree: ni tipos, ni fases, ni cuentas', async () => {
  const { p, s } = await banco({ quePuede: 'sí' })
  assert.equal(s.estado.tipos?.size, 0)
  assert.match(s.estado.motivo!, /no contestó/)
  p.poner({ tipo: 'calor', conjunto: 'banco', pieza: null, fase: 'x'.repeat(500), hecho: -1, total: '5' })
  assert.deepEqual(s.estado.enMarcha, { tipo: 'calor', conjunto: 'banco', pieza: null, fase: 'x'.repeat(40), hecho: null, total: null })
  for (const malo of [{ tipo: 3 }, [], 'x', { tipo: 'calor', conjunto: 'banco' }]) {
    p.poner(malo)
    assert.equal(s.estado.enMarcha, null)
  }
  assert.equal(leerTipos({ tipos: [{ tipo: 'calor', se_puede: 1 }] }).tipos!.get('calor')!.sePuede, false)
  assert.equal(leerTipos({ tipos: [{ tipo: 'calor', se_puede: false, todavia: 'sí' }] }).tipos!.get('calor')!.todavia, false)
})

const PIEZAS = ['base', 'tapa', 'soporte']
const pedidas = (p: ReturnType<typeof crearPegaSim>) => p.pedidas.map((x) => x.pieza)
const falla = (pieza: string) => ({ tipo: 'elementos_finitos', conjunto: 'banco', pieza, texto: `No sale ${pieza}.` })

test('cola: una detrás de otra, sin repetir, y solo la última deja libre', async () => {
  const { p, s, x } = await banco()
  await s.generar('elementos_finitos', 'banco', ['base', 'tapa', 'base'])
  assert.deepEqual(pedidas(p), ['base'])
  assert.deepEqual(s.estado.cola.map((c) => c.pieza), ['tapa'])
  // Mientras hay cola no se cuela otra, ni se ve un instante «nada en marcha».
  const vistos: (string | null)[] = []
  s.suscribir(() => vistos.push(s.estado.enMarcha?.pieza ?? null))
  x.t = 2000
  await s.generar('calor', 'banco', [null])
  p.poner(null)
  await un()
  assert.deepEqual(pedidas(p), ['base', 'tapa'])
  assert.ok(!vistos.includes(null))
  assert.deepEqual(s.estado.cola, [])
  p.poner(null)
  await un()
  assert.equal(s.estado.enMarcha, null)
  assert.deepEqual(pedidas(p), ['base', 'tapa'])
  assert.equal(x.acabadas, 2)
})

test('cola: parar a mitad corta la de ahora y olvida las que esperaban, también nada más empezar la segunda', async () => {
  for (const acabadas of [0, 1]) {
    const { p, s, x } = await banco()
    await s.generar('elementos_finitos', 'banco', PIEZAS)
    x.t = 2000
    if (acabadas) { p.poner(null); await un() }
    await s.parar()
    await un()
    assert.equal(p.canceladas, 1)
    assert.equal(p.pedidas.length, acabadas + 1)
    assert.equal(s.estado.enMarcha, null)
    assert.deepEqual(s.estado.cola, [])
    assert.deepEqual(s.estado.fallos, [], 'parar no es un fallo')
  }
})

test('cola: si una falla se sigue con la siguiente y la fallida se recuerda hasta volver a pedirla', async () => {
  const { p, s, x } = await banco()
  await s.generar('elementos_finitos', 'banco', PIEZAS)
  p.poner(null, falla('base'))
  await un()
  assert.equal(s.estado.enMarcha?.pieza, 'tapa')
  // La segunda la niega la aplicación (ya no está): también sigue.
  const generar = p.puente.generar
  p.poner(null, falla('tapa'))
  await un()
  assert.equal(s.estado.enMarcha?.pieza, 'soporte')
  p.poner(null)
  await un()
  assert.deepEqual(s.estado.fallos.map((f) => f.texto), ['No sale base.', 'No sale tapa.'])
  x.t = 9000
  await s.generar('elementos_finitos', 'banco', ['tapa'])
  assert.deepEqual(s.estado.fallos.map((f) => f.pieza), ['base'])
  p.poner(null)
  await un()
  // Negadas una tras otra: ninguna se queda «generando» y cada una dice lo suyo.
  p.puente.generar = (y) => (y.pieza === 'soporte' ? generar(y) : Promise.resolve({ ok: false, codigo: 'peticion_mala', texto: `Ya no está ${y.pieza}.` }))
  x.t = 20_000
  await s.generar('elementos_finitos', 'banco', PIEZAS)
  await un()
  assert.equal(s.estado.enMarcha?.pieza, 'soporte')
  assert.deepEqual(s.estado.fallos.map((f) => f.texto), ['Ya no está base.', 'Ya no está tapa.'])
})

test('cola: un aviso de «nada en marcha» de antes de empezar no cuenta como que ha acabado; uno con su fallo, sí', async () => {
  const { p, s } = await banco()
  let contesta: (x: unknown) => void = () => undefined
  p.puente.generar = (y) => { p.pedidas.push(y); return new Promise((r) => { contesta = r }) }
  void s.generar('elementos_finitos', 'banco', ['base', 'tapa'])
  p.poner(null)
  assert.deepEqual(pedidas(p), ['base'])
  p.poner(null, falla('base'))
  assert.deepEqual(pedidas(p), ['base', 'tapa'])
  // Acabó tan deprisa que su estado en marcha no llegó a verse: la respuesta basta para creer el final.
  contesta({ ok: true })
  await un()
  p.poner(null)
  assert.equal(s.estado.enMarcha, null)
})
