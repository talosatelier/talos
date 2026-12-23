import test, { mock } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { ErrorServicio, MallaCortada, SinServicio } from '../../src/api/cliente.ts'
import { Datos, esPasajero, esperaDeReintento, esperaParcial } from '../../src/datos.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import * as lector from '../contrato/lector.mjs'

// Respuestas reales del proyecto sintético, para las pruebas de caídas de abajo (se leen antes de declarar ninguna
// prueba: si no, el `after` que borra la carpeta podría correr antes de leerlas).
const AQUI = path.dirname(fileURLToPath(import.meta.url))
const tmp = mkdtempSync(path.join(tmpdir(), 'talos-reintentos-'))
test.after(() => rmSync(tmp, { recursive: true, force: true }))
const p = crearProyecto(path.join(tmp, 'a'), 'completo')
const cfg = { proyecto: p.proyecto, estado: p.estado, ordenes: lector.ordenesDeclaradas(path.resolve(AQUI, '../../../contracts/commands')) }
const ficherosMalla = new Map<string, string>()
const real = {
  salud: lector.salud(cfg, '9.9.9'),
  proyecto: await lector.proyecto(cfg),
  conjunto: await lector.conjunto(cfg, 'banco', ficherosMalla),
  recibos: await lector.recibosDe(cfg, 'banco', new Set()),
}
const mallas = new Map([...ficherosMalla].map(([id, f]) => [id, new Uint8Array(readFileSync(f)).buffer]))

test('una parte que falla por algo pasajero se vuelve a pedir a 1, 2, 4, 8 s y después cada 15 s', () => {
  assert.deepEqual([1, 2, 3, 4, 5, 6, 20].map(esperaParcial), [1000, 2000, 4000, 8000, 15_000, 15_000, 15_000])
})

test('sin servicio, la espera va de 2 a 30 s (aparte de la de las partes)', () => {
  assert.deepEqual([1, 2, 3, 4, 5, 6].map(esperaDeReintento), [2000, 4000, 8000, 16_000, 30_000, 30_000])
})

test('es pasajero (se reintenta solo) un 503 «ocupado», un 500, una respuesta a medias y una malla cortada', () => {
  assert.equal(esPasajero(new ErrorServicio(503, 'ocupado', 'ocupado')), true)
  assert.equal(esPasajero(new ErrorServicio(500, 'interno', 'x')), true)
  assert.equal(esPasajero(new ErrorServicio(200, 'respuesta_ilegible', 'x')), true)
  assert.equal(esPasajero(new MallaCortada('La malla llegó cortada.')), true)
})

test('no es pasajero un 404, un 401, un 400 ni perder la conexión (eso tiene su propio camino)', () => {
  assert.equal(esPasajero(new ErrorServicio(404, 'no_encontrado', 'x')), false)
  assert.equal(esPasajero(new ErrorServicio(401, 'clave', 'x')), false)
  assert.equal(esPasajero(new ErrorServicio(400, 'peticion', 'x')), false)
  assert.equal(esPasajero(new SinServicio('x')), false)
  assert.equal(esPasajero(new Error('x')), false)
})

// --- Caídas del servicio con `Datos` entero: un servicio de pega dentro de la prueba (respuestas reales del lector de
// referencia sobre el proyecto sintético, leídas arriba), `fetch` y el flujo de eventos a mano, y el reloj de mentira
// de node:test.

;(globalThis as { window?: unknown }).window = globalThis
const fetchDeVerdad = globalThis.fetch
const CONEXION = { url: 'http://127.0.0.1:9', clave: 'ab'.repeat(32), version: '9.9.9' }

const abortado = () => new DOMException('This operation was aborted', 'AbortError')
function cerrarCon(c: ReadableStreamDefaultController<Uint8Array>, e: unknown): void {
  try {
    c.error(e)
  } catch {
    // ya cerrado
  }
}

/** El servicio: contesta lo real, deja colgadas las peticiones de las rutas de `colgar`, o no está (`caido`: sin red). */
class Servicio {
  r = structuredClone(real)
  caido = false
  colgar = new Set<string>()
  colgadas: { ruta: string; fallar: (e: unknown) => void }[] = []
  pedidas: string[] = []
  private flujos: ReadableStreamDefaultController<Uint8Array>[] = []

  fetch = (url: string | URL | Request, init?: RequestInit): Promise<Response> => {
    const u = new URL(String(url))
    this.pedidas.push(u.pathname)
    const señal = init?.signal
    return new Promise((ok, mal) => {
      if (señal?.aborted) return mal(abortado())
      señal?.addEventListener('abort', () => mal(abortado()))
      if (this.caido) return mal(new TypeError('fetch failed'))
      if (u.pathname === '/api/v1/events') {
        let ctl!: ReadableStreamDefaultController<Uint8Array>
        const cuerpo = new ReadableStream<Uint8Array>({ start: (c) => { ctl = c } })
        this.flujos.push(ctl)
        señal?.addEventListener('abort', () => cerrarCon(ctl, abortado()))
        return ok(new Response(cuerpo, { headers: { 'Content-Type': 'text/event-stream' } }))
      }
      if (this.colgar.has(u.pathname)) return void this.colgadas.push({ ruta: u.pathname, fallar: mal })
      ok(this.respuesta(u))
    })
  }

  private respuesta(u: URL): Response {
    const json = (o: unknown) => new Response(JSON.stringify(o), { headers: { 'Content-Type': 'application/json' } })
    if (u.pathname === '/api/v1/health') return json(this.r.salud)
    if (u.pathname === '/api/v1/project') return json(this.r.proyecto)
    if (u.pathname === '/api/v1/assemblies/banco') return json(this.r.conjunto)
    if (u.pathname === '/api/v1/receipts') return json(this.r.recibos)
    const m = /^\/api\/v1\/meshes\/(.+)$/.exec(u.pathname)
    const b = m ? mallas.get(m[1]!) : undefined
    if (b) return new Response(b)
    return new Response(JSON.stringify({ code: 'not_found', text: 'No existe.' }), { status: 404 })
  }

  /** Un cambio en el proyecto, por el flujo de eventos. */
  avisar(): void {
    const evento = new TextEncoder().encode('event: change\ndata: {"rutas":["receipts/x.json"]}\n\n')
    for (const c of this.flujos) {
      try {
        c.enqueue(evento)
      } catch {
        // flujo ya cerrado
      }
    }
  }

  /** Se corta el flujo de eventos (como al morir el servicio). */
  cortarFlujos(): void {
    for (const c of this.flujos) cerrarCon(c, new TypeError('terminated'))
    this.flujos = []
  }

  cuenta(ruta: string): number {
    return this.pedidas.filter((x) => x === ruta).length
  }
}

/** Deja correr todo lo que está en marcha (promesas, flujos) sin mover el reloj. */
async function vaciar(): Promise<void> {
  for (let i = 0; i < 50; i++) await new Promise((r) => setImmediate(r))
}

/** Mueve el reloj de mentira `ms`, de 10 en 10, dejando correr lo que despierta cada paso. */
async function avanzar(ms: number): Promise<void> {
  for (let t = 0; t < ms; t += 10) {
    mock.timers.tick(Math.min(10, ms - t))
    await vaciar()
  }
}

/** Abre la página de datos contra el servicio y espera a que esté conectada y al día. */
async function arrancar(s: Servicio): Promise<Datos> {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000_000 })
  globalThis.fetch = s.fetch as typeof fetch
  const d = new Datos(CONEXION, 'banco')
  d.iniciar()
  await avanzar(300)
  assert.equal(d.estado.servicio, 'conectado')
  assert.equal(d.estado.avisos, 'abiertos')
  assert.equal(d.estado.reintentos, 0)
  return d
}

function acabar(d: Datos): void {
  d.parar()
  mock.timers.reset()
  globalThis.fetch = fetchDeVerdad
}

/** Un aviso cuya recarga se queda en vuelo esperando las pruebas. */
async function cargaEnVuelo(s: Servicio): Promise<void> {
  s.colgar.add('/api/v1/receipts')
  s.avisar()
  await avanzar(200)
  assert.equal(s.colgadas.length, 1)
}

test('una caída del servicio con una carga en vuelo cuenta un solo intento y reintenta a su hora', async () => {
  const s = new Servicio()
  const d = await arrancar(s)
  try {
    await cargaEnVuelo(s)
    // Se cae el servicio: se corta el flujo de eventos…
    s.caido = true
    s.cortarFlujos()
    await vaciar()
    const caida = Date.now()
    assert.equal(d.estado.servicio, 'caido')
    assert.equal(d.estado.reintentos, 1)
    assert.equal(d.estado.reintentoEn, caida + 2000)
    // …y un segundo después falla también la carga que estaba en vuelo: es la misma caída.
    await avanzar(1000)
    for (const c of s.colgadas) c.fallar(new TypeError('fetch failed'))
    await vaciar()
    assert.equal(d.estado.reintentos, 1, 'la misma caída no cuenta otro intento')
    assert.equal(d.estado.reintentoEn, caida + 2000, 'el reintento sigue a su hora')
    // A su hora (ni antes ni después) vuelve a preguntar; el servicio ha vuelto y se conecta.
    const salud = s.cuenta('/api/v1/health')
    await avanzar(990)
    assert.equal(s.cuenta('/api/v1/health'), salud, 'no reintenta antes de su hora')
    s.caido = false
    s.colgar.clear()
    await avanzar(20)
    assert.ok(s.cuenta('/api/v1/health') > salud, 'reintenta a su hora')
    await avanzar(300)
    assert.equal(d.estado.servicio, 'conectado')
    assert.equal(d.estado.reintentos, 0)
    assert.equal(d.estado.reintentoEn, null)
  } finally {
    acabar(d)
  }
})

test('si primero falla la carga en vuelo y después se corta el flujo, también es un solo intento', async () => {
  const s = new Servicio()
  const d = await arrancar(s)
  try {
    await cargaEnVuelo(s)
    s.caido = true
    for (const c of s.colgadas) c.fallar(new TypeError('fetch failed'))
    await vaciar()
    const caida = Date.now()
    assert.equal(d.estado.servicio, 'caido')
    s.cortarFlujos()
    await avanzar(500)
    assert.equal(d.estado.reintentos, 1)
    assert.equal(d.estado.reintentoEn, caida + 2000)
  } finally {
    acabar(d)
  }
})

test('dos caídas de verdad seguidas (el reintento también falla) suben la espera: 2, 4 y 8 s', async () => {
  const s = new Servicio()
  const d = await arrancar(s)
  try {
    await cargaEnVuelo(s)
    s.caido = true
    s.cortarFlujos()
    await vaciar()
    const t = Date.now()
    assert.deepEqual([d.estado.reintentos, d.estado.reintentoEn], [1, t + 2000])
    await avanzar(2000)
    assert.deepEqual([d.estado.reintentos, d.estado.reintentoEn], [2, t + 2000 + 4000])
    await avanzar(4000)
    assert.deepEqual([d.estado.reintentos, d.estado.reintentoEn], [3, t + 6000 + 8000])
  } finally {
    acabar(d)
  }
})

test('una carga que se quedó colgada antes de la caída no impide volver: al reconectar se carga y dice «conectado»', async () => {
  const s = new Servicio()
  const d = await arrancar(s)
  try {
    await cargaEnVuelo(s)
    s.caido = true
    s.cortarFlujos()
    await vaciar()
    assert.equal(d.estado.servicio, 'caido')
    // Vuelve el servicio; la petición colgada de antes no se contesta nunca.
    s.caido = false
    s.colgar.clear()
    await avanzar(2000 + 300)
    assert.equal(d.estado.servicio, 'conectado')
    assert.equal(d.estado.cargando, false)
    assert.equal(d.estado.reintentoEn, null)
  } finally {
    acabar(d)
  }
})

test('un aviso que llegó con una carga en vuelo no se pierde aunque el servicio se caiga en medio: al volver se ve lo último', async () => {
  const s = new Servicio()
  const d = await arrancar(s)
  try {
    await cargaEnVuelo(s)
    // Otro cambio mientras la carga está en vuelo: queda otra carga pendiente.
    s.r.recibos.receipts.find((x: { command: string }) => x.command === 'simulate').message = 'Cambio que llegó con una carga en vuelo.'
    s.avisar()
    await avanzar(200)
    s.caido = true
    s.cortarFlujos()
    await vaciar()
    for (const c of s.colgadas) c.fallar(new TypeError('fetch failed'))
    s.caido = false
    s.colgar.clear()
    await avanzar(5000)
    assert.equal(d.estado.servicio, 'conectado')
    const simula = d.estado.recibos?.recibos.find((x) => x.orden === 'simulate')
    assert.equal(simula?.mensaje, 'Cambio que llegó con una carga en vuelo.')
  } finally {
    acabar(d)
  }
})
