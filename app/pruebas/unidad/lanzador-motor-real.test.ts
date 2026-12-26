// La frontera lanzador ↔ motor con el motor DE VERDAD (`electron/motor/motor.ts`), no el de pega: el lanzador de verdad, las
// cuentas de verdad (`Cuentas` y `proveedores.json`) o el doble de las pruebas, un proveedor de pega en el equipo (hace de Ollama
// y de la API de mensajes), `talos-mcp` de pega, el vigía de verdad y el `bwrap` del equipo. Lo que el motor de pega aceptaba y el
// real no (revisión M2+M3, H1) se ve aquí. Sin red fuera del equipo ni claves de verdad.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type IncomingHttpHeaders } from 'node:http'
import type { AddressInfo } from 'node:net'
import { homedir, tmpdir } from 'node:os'
import { dirname, join, relative } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { Evento, Perfil, Respuesta } from '../../src/api/agentes.ts'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador, type Opciones } from '../../electron/lanzador/lanzador.ts'
import type { Orden } from '../../electron/lanzador/perfil.ts'
import { buscarProgramas, paraElEncierro } from '../../electron/programas.ts'
import { BWRAP, sinBwrap } from '../bwrap.ts'
import { cuentasDelMotorDoble, PROVEEDORES_DOBLE, type ProveedorDoble } from '../cuentas-motor-doble.ts'
import { anthropic } from '../motor-pega.ts'

const MOTOR: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/motor/motor.ts', import.meta.url))], env: { TALOS_ENGINE_BASE_WAIT_MS: '10' } }
const VIGIA: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/vigia.ts', import.meta.url))], env: {} }
const DISCO: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))], env: {} }
const TALOS: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../talos-mcp-pega.mjs', import.meta.url))], env: {} }
/** La habilidad de TALOS del repo, la de verdad (como va en el paquete). */
const HABILIDAD = fileURLToPath(new URL('../../../skill/SKILL.md', import.meta.url))
/** Un `talos-mcp` que arranca y no contesta nunca (el motor se queda esperándolo, antes de `inicio`); sale al cerrarle la entrada. */
const TALOS_MUDO: Orden = { orden: process.execPath, args: ['-e', 'process.stdin.resume(); process.stdin.on("end", () => process.exit(0))', '--'], env: {} }
const PERFIL: Perfil = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }
const CLAVE = 'sk-pega-SECRETA-0123456789abcdefghij'
const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}

interface Pedido { metodo: string; ruta: string; cabeceras: IncomingHttpHeaders; cuerpo: Record<string, any> | null }
interface Contesta { estado?: number; cuerpo?: string; trozos?: string[] }

/**
 * Un proveedor de pega en el equipo: GET `/api/tags` y `/api/ps` como Ollama (un modelo, `qwen-pega`, cargado con `cargado` de
 * contexto o sin cargar), GET `/v1/models` como la API de Anthropic, y cada POST se lleva lo siguiente del guion (si no queda, un «Hecho.» de la API de mensajes).
 */
async function proveedor(t: TestContext, o: { cargado?: number | null; servira?: number | null } = {}) {
  const pedidos: Pedido[] = []
  const guion: Contesta[] = []
  const srv = createServer((req, res) => {
    let b = ''
    req.setEncoding('utf8')
    req.on('data', (d: string) => { b += d })
    req.on('end', () => {
      let cuerpo: Record<string, any> | null = null
      try {
        cuerpo = b === '' ? null : JSON.parse(b)
      } catch {
        // se apunta sin cuerpo
      }
      pedidos.push({ metodo: req.method ?? '', ruta: req.url ?? '', cabeceras: req.headers, cuerpo })
      const json = (x: unknown) => res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(x))
      if (req.method === 'GET' && req.url === '/api/tags') return json({ models: [{ name: 'qwen-pega', size: 1, details: { parameter_size: '4B' } }] })
      if (req.method === 'GET' && req.url === '/api/ps') return json({ models: o.cargado ? [{ name: 'qwen-pega', context_length: o.cargado }] : [] })
      if (req.method === 'GET' && req.url === '/v1/models') return json({ data: [{ id: 'modelo-pega' }] })
      // `/api/show` de Ollama (D-275): con `servira`, el contexto con el que lo servirá; sin él, no lo conoce (404).
      if (req.method === 'POST' && req.url === '/api/show') {
        return o.servira ? json({ details: {}, model_info: { 'general.architecture': 'qwen3', 'qwen3.context_length': 40_960 }, serving_context_length: o.servira }) : res.writeHead(404).end()
      }
      if (req.method === 'GET') return res.writeHead(404).end()
      const r = guion.shift() ?? { trozos: anthropic({ texto: 'Hecho.', uso: { entrada: 100, salida: 10 } }) }
      if (r.cuerpo !== undefined) return res.writeHead(r.estado ?? 200, { 'content-type': 'application/json' }).end(r.cuerpo)
      res.writeHead(r.estado ?? 200, { 'content-type': 'text/event-stream' })
      for (const x of r.trozos ?? []) res.write(x)
      res.end()
    })
  })
  await new Promise<void>((ok) => srv.listen(0, '127.0.0.1', ok))
  t.after(() => new Promise<void>((ok) => { srv.closeAllConnections(); srv.close(() => ok()) }))
  return { url: `http://127.0.0.1:${(srv.address() as AddressInfo).port}`, pedidos, guion, mensajes: () => pedidos.filter((p) => p.metodo === 'POST' && p.ruta !== '/api/show') }
}

interface Ajustes {
  cargado?: number | null
  servira?: number | null
  /** El doble de las cuentas con esta lista (para un modelo con precio); sin él, las cuentas de verdad. */
  lista?: (url: string) => Record<string, ProveedorDoble>
  talos?: () => Orden
  bwrap?: string
  habilidad?: string | null
  mas?: Partial<Opciones>
}

let contador = 0
async function montar(t: TestContext, o: Ajustes = {}) {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'frontera-')))
  const [proyecto, estado, home, datos, temporal] = ['proyecto', 'estado', 'home', 'datos', 't'].map((d) => join(raiz, d)) as [string, string, string, string, string]
  for (const d of [proyecto, estado, home, datos, temporal, join(datos, 'claves')]) mkdirSync(d, { recursive: true })
  const pv = await proveedor(t, { cargado: o.cargado, servira: o.servira })
  writeFileSync(join(datos, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [
    { id: 'cta_ollama', nombre: 'Ollama de casa', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen-pega', opciones: { url: pv.url }, comprobada: true },
    { id: 'cta_compat', nombre: 'Un servidor del equipo', tipo: 'proveedor', proveedor: 'compatible', modelo: 'modelo-pega', opciones: { url: pv.url, protocolo: 'anthropic' }, comprobada: true },
    { id: 'cta_caro', nombre: 'Caro', tipo: 'proveedor', proveedor: 'caro', modelo: 'caro-1' },
    { id: 'cta_gratis', nombre: 'Gratis', tipo: 'proveedor', proveedor: 'gratis', modelo: 'gratis-1' },
    { id: 'cta_compat_clave', nombre: 'Un servidor con clave', tipo: 'proveedor', proveedor: 'compatible', modelo: 'modelo-pega', opciones: { url: pv.url, protocolo: 'anthropic' }, comprobada: true },
  ] }))
  writeFileSync(join(datos, 'claves', 'cta_caro.bin'), CIFRADOR.cifrar(CLAVE))
  writeFileSync(join(datos, 'claves', 'cta_compat_clave.bin'), CIFRADOR.cifrar(CLAVE))
  const lz = new Lanzador({
    datos, home, temporal, aparte: DISCO, claude: () => null, relevo: VIGIA, talosMcp: o.talos ?? (() => TALOS), habilidadTalos: o.habilidad ?? null,
    proyecto: () => ({ carpeta: proyecto, estado }), talos: () => ({ env: { PATH: process.env.PATH ?? '' }, orden: false }),
    // El latido, el de la app: con uno corto, un parón de medio segundo del equipo hace que el vigía pare al agente a mitad de
    // la prueba. Las de la aplicación congelada van en un proceso aparte, con el suyo.
    entorno: { ...process.env, ANTHROPIC_API_KEY: 'heredada-no-pasar' }, cifrador: CIFRADOR, plazos: { interrumpir: 1500, terminar: 500 }, juntarParcialesMs: 20,
    motor: () => MOTOR, vigia: VIGIA, bwrap: () => o.bwrap ?? BWRAP,
    ...(o.lista ? { cuentasMotor: cuentasDelMotorDoble(datos, CIFRADOR, o.lista(pv.url)) } : {}),
    ...o.mas,
  })
  await lz.arrancar()
  const eventos: Evento[] = []
  lz.alEvento((e) => eventos.push(e))
  t.after(async () => {
    await lz.cerrarTodo()
    rmSync(raiz, { recursive: true, force: true })
  })
  const pedir = (tipo: string, campos: Record<string, unknown> = {}) => lz.pedir({ id: `p${++contador}`, tipo, ...campos })
  const hasta = async (que: (e: Evento) => boolean, ms = 15_000): Promise<Evento> => {
    const t0 = Date.now()
    for (;;) {
      const e = eventos.find(que)
      if (e) return e
      if (Date.now() - t0 > ms) throw new Error(`no llega el evento; llegaron: ${eventos.map((x) => x.tipo + ('estado' in x ? `:${x.estado}` : '') + ('codigo' in x ? `:${x.codigo}` : '') + ('texto' in x && x.tipo === 'agente.error' ? `(${x.texto})` : '')).join(', ')}`)
      await new Promise((r) => setTimeout(r, 20))
    }
  }
  return { lz, raiz, proyecto, estado, datos, pv, eventos, pedir, hasta }
}

const dato = <T>(r: Respuesta): T => {
  assert.equal(r.ok, true, JSON.stringify(r))
  return (r as { dato: T }).dato
}
const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms))
const estadoDe = (ag: string, estado: string) => (e: Evento) => e.agente === ag && e.tipo === 'agente.estado' && e.estado === estado
/** Una lista del doble servida por el proveedor de pega: un modelo con precio (y clave) y otro sin precio ni contexto. */
const CON_PRECIO = (url: string): Record<string, ProveedorDoble> => ({
  ...PROVEEDORES_DOBLE,
  caro: { nombre: 'Caro', protocolo: 'anthropic', url, cabecera: 'x-api-key', pide_clave: true, solo_equipo: false, modelo_de_serie: 'caro-1', modelos: [{ id: 'caro-1', contexto: 200_000, imagenes: false, precio_usd_mtok: { entrada: 1, salida: 2, cache_leida: 0.1 } }] },
  gratis: { nombre: 'Gratis', protocolo: 'anthropic', url, cabecera: 'bearer', pide_clave: false, solo_equipo: false, modelo_de_serie: 'gratis-1', modelos: [] },
})

test('H1: con una cuenta de Ollama el motor de verdad arranca: el contexto es el que tiene cargado Ollama y el modelo contesta', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { cargado: 40_960 })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_ollama', perfil: PERFIL, encargo: 'Hola' }))
  const inicio = await m.hasta((e) => e.tipo === 'agente.inicio')
  assert.ok(inicio.tipo === 'agente.inicio' && inicio.modelo === 'qwen-pega')
  await m.hasta((e) => e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  const ctx = await m.hasta((e) => e.tipo === 'agente.contexto')
  assert.ok(ctx.tipo === 'agente.contexto' && ctx.maximo === 40_960, JSON.stringify(ctx))
  assert.equal(m.pv.mensajes()[0]!.ruta, '/v1/messages')
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'mensaje_no_valido'), 'el motor no ha rechazado el arranque')
})

test('H1: sin contexto en la lista ni en el equipo se supone 32 768, la caja lo dice como «supuesto» y el motor arranca igual', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const caja = dato<{ contexto?: { tokens: number; de: string; texto: string | null } }>(await m.pedir('cuenta.estado', { cuenta: 'cta_compat' }))
  assert.equal(caja.contexto?.tokens, 32_768)
  assert.equal(caja.contexto?.de, 'supuesto')
  assert.match(caja.contexto?.texto ?? '', /supuesto/)
  const ollama = dato<{ contexto?: { de: string } }>(await m.pedir('cuenta.estado', { cuenta: 'cta_ollama' }))
  assert.equal(ollama.contexto?.de, 'supuesto', 'Ollama no tiene el modelo cargado: no se sabe')
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta((e) => e.tipo === 'agente.inicio')
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /32 768/.test(e.texto) && /supuesto/.test(e.texto))
  const ctx = await m.hasta((e) => e.tipo === 'agente.contexto')
  assert.ok(ctx.tipo === 'agente.contexto' && ctx.maximo === 32_768)
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
})

test('a window in which the instructions of TALOS do not fit: the agent ends without calling the model, with its reason and how to raise it, and is not told to start one that would read PROJECT.md', { skip: sinBwrap }, async (t) => {
  // The instructions and tools of this fixture take less than the real ones (about 7 000 tokens).
  const m = await montar(t, { cargado: 2048 })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_ollama', perfil: PERFIL, encargo: 'Hola' }))
  const end = await m.hasta(estadoDe(agente, 'terminado'))
  assert.ok(end.tipo === 'agente.estado')
  assert.match(end.motivo ?? '', /las instrucciones de TALOS y tu mensaje no caben/)
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'small_window' && /OLLAMA_CONTEXT_LENGTH=64000/.test(e.texto)))
  assert.doesNotMatch(JSON.stringify(m.eventos), /PROJECT\.md/)
  assert.equal(m.pv.mensajes().length, 0)
})

test('Ollama sin el modelo cargado: el contexto es con el que Ollama dice que lo servirá (/api/show), no el supuesto de 32 768', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { servira: 40_960 })
  const caja = dato<{ contexto?: { tokens: number; de: string; texto: string | null } }>(await m.pedir('cuenta.estado', { cuenta: 'cta_ollama' }))
  assert.deepEqual([caja.contexto?.tokens, caja.contexto?.de], [40_960, 'equipo'])
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_ollama', perfil: PERFIL, encargo: 'Hola' }))
  const ctx = await m.hasta((e) => e.tipo === 'agente.contexto')
  assert.ok(ctx.tipo === 'agente.contexto' && ctx.maximo === 40_960, JSON.stringify(ctx))
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && /32 768/.test(e.texto)))
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
})

test('H1: sin precio el tope de gasto va igual como número, el de la caja; con precio, lo que queda', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { lista: CON_PRECIO })
  const a = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_gratis', perfil: PERFIL, encargo: 'Uno', topes: { gasto_usd: 3, vueltas: 7 } }))
  await m.hasta((e) => e.agente === a.agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'mensaje_no_valido'))
  await m.hasta(estadoDe(a.agente, 'espera_mensaje'))
  const b = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Dos', topes: { gasto_usd: 2, vueltas: 7 } }))
  const fin = await m.hasta((e) => e.agente === b.agente && e.tipo === 'agente.fin_respuesta')
  assert.ok(fin.tipo === 'agente.fin_respuesta' && fin.coste_de === 'precio_de_la_lista' && Math.abs(fin.coste_estimado_usd! - (100 * 1 + 10 * 2) / 1e6) < 1e-12, JSON.stringify(fin))
  assert.equal(m.pv.mensajes().length, 2)
  assert.equal(m.pv.mensajes()[1]!.cabeceras['x-api-key'], CLAVE)
})

test('H1: si el motor no dice «inicio» a tiempo, se dice en llano, se para y no se queda trabajando', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { talos: () => TALOS_MUDO, mas: { plazoInicioMotorMs: 1500 } as Partial<Opciones> })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Hola' }))
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'sin_motor', 10_000)
  assert.ok(e.tipo === 'agente.error' && /no ha arrancado/.test(e.texto), JSON.stringify(e))
  await m.hasta(estadoDe(agente, 'muerto'), 10_000)
  assert.deepEqual(m.lz.pids(), [])
  const l = dato<{ vivos: unknown[] }>(await m.pedir('agentes.listar'))
  assert.deepEqual(l.vivos, [])
  await dormir(50)
})

test('H2: parar antes de «inicio» no apunta gasto: el motor no ha llamado a nadie', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { lista: CON_PRECIO, talos: () => TALOS_MUDO })
  const { agente, sesion } = dato<{ agente: string; sesion: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd: 5, vueltas: 40 } }))
  await dormir(1000)
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta((e) => estadoDe(agente, 'espera_mensaje')(e) && e.tipo === 'agente.estado' && /^Parado/.test(e.motivo ?? ''), 15_000)
  assert.equal(m.pv.mensajes().length, 0, 'no ha llegado ninguna llamada al proveedor')
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto'), 'no se apunta lo que no se gastó')
  assert.equal(dato<{ gasto_estimado_usd: number }>(await m.pedir('cuenta.uso', { cuenta: 'cta_caro' })).gasto_estimado_usd, 0)
  const s = dato<{ sesiones: { sesion: string; coste_estimado_usd: number }[] }>(await m.pedir('agentes.listar')).sesiones.find((x) => x.sesion === sesion)!
  assert.equal(s.coste_estimado_usd, 0)
})

test('H2: un bwrap que no arranca no apunta gasto, y se dice en llano qué falta', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { lista: CON_PRECIO, bwrap: '/bin/false' })
  const { agente, sesion } = dato<{ agente: string; sesion: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd: 5, vueltas: 40 } }))
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'sin_motor')
  assert.ok(e.tipo === 'agente.error' && /bubblewrap/.test(e.texto) && /apt-get download apparmor-profiles.*bwrap-userns-restrict/.test(e.texto) && !/apt(-get)? install/.test(e.texto), JSON.stringify(e))
  await m.hasta(estadoDe(agente, 'muerto'))
  assert.ok(!m.eventos.some((x) => x.tipo === 'agente.error' && (x.codigo === 'gasto' || x.codigo === 'sin_encierro')), JSON.stringify(m.eventos.filter((x) => x.tipo === 'agente.error')))
  assert.equal(dato<{ gasto_estimado_usd: number }>(await m.pedir('cuenta.uso', { cuenta: 'cta_caro' })).gasto_estimado_usd, 0)
  const s = dato<{ sesiones: { sesion: string; coste_estimado_usd: number }[] }>(await m.pedir('agentes.listar')).sesiones.find((x) => x.sesion === sesion)!
  assert.equal(s.coste_estimado_usd, 0, 'la sesión no queda en su tope')
})

test('an engine that ends by itself before `inicio` says what it did not read, and the launcher does not say it again', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { cargado: 40_960, bwrap: '/bin/false' })
  dato(await m.pedir('agente.lanzar', { cuenta: 'cta_ollama', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
  const said = m.eventos.filter((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /No se ha leído|no se ha/.test(e.texto))
  assert.equal(said.length, 1, JSON.stringify(said))
})

test('H3: un motor parado después de guardar su sesión y antes de «inicio» se retoma con ella', { skip: sinBwrap }, async (t) => {
  let talos = TALOS_MUDO
  const m = await montar(t, { talos: () => talos, mas: { plazoInicioMotorMs: 2500 } as Partial<Opciones> })
  const { agente, sesion } = dato<{ agente: string; sesion: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta(estadoDe(agente, 'muerto'), 10_000)
  // El motor ya había escrito la cabecera de su sesión (antes de esperar a TALOS): retomar tiene que decírselo.
  assert.ok(existsSync(join(m.datos, 'motor', sesion, 'sesion.jsonl')))
  talos = TALOS
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'cta_compat' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Sigue' }))
  await m.hasta((e) => e.agente === r.agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'mensaje_no_valido'), JSON.stringify(m.eventos.filter((e) => e.tipo === 'agente.error')))
})

test('H3: si la sesión del motor ya no está en el disco, se empieza de nuevo en vez de pedirle una que no tiene', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const { agente, sesion } = dato<{ agente: string; sesion: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  dato(await m.pedir('agente.cerrar', { agente }))
  await m.hasta(estadoDe(agente, 'terminado'))
  rmSync(join(m.datos, 'motor', sesion, 'sesion.jsonl'))
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'cta_compat' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Sigue' }))
  await m.hasta((e) => e.agente === r.agente && e.tipo === 'agente.inicio')
  await m.hasta((e) => e.agente === r.agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'sin_sesion'))
  assert.ok(m.eventos.some((e) => e.agente === r.agente && e.tipo === 'agente.error' && e.codigo === 'aviso' && /empieza de nuevo/.test(e.texto)), 'se dice que la conversación no está')
})

test('H4: con la clave mala el motor acaba («terminado»): el agente acaba en la página, dicho en llano, y no se queda trabajando', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { lista: CON_PRECIO })
  m.pv.guion.push({ estado: 401, cuerpo: JSON.stringify({ type: 'error', error: { type: 'authentication_error', message: 'invalid x-api-key' } }) })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd: 5, vueltas: 40 } }))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.error' && e.codigo === 'clave')
  const fin = await m.hasta((e) => e.agente === agente && e.tipo === 'agente.estado' && e.estado === 'terminado', 10_000)
  assert.ok(fin.tipo === 'agente.estado' && /clave/.test(fin.motivo ?? ''), JSON.stringify(fin))
  assert.deepEqual(dato<{ vivos: unknown[] }>(await m.pedir('agentes.listar')).vivos, [])
  assert.deepEqual(m.lz.pids(), [])
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto'), 'lo gastado lo dijo el motor: no se apunta el resto del tope')
})

test('H8: un servidor «compatible» de la API de Anthropic se lanza con las mismas cabeceras con las que se comprobó (x-api-key y Bearer: vLLM y SGLang solo leen la segunda)', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const c = dato<{ vale: boolean | null }>(await m.pedir('cuenta.comprobar', { proveedor: 'compatible', clave: CLAVE, opciones: { url: m.pv.url, protocolo: 'anthropic' } }))
  const comprobado = m.pv.pedidos.find((p) => p.metodo === 'GET' && p.ruta === '/v1/models')
  assert.ok(comprobado, JSON.stringify(c))
  assert.equal(comprobado.cabeceras['x-api-key'], CLAVE)
  assert.equal(comprobado.cabeceras.authorization, `Bearer ${CLAVE}`)
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat_clave', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  const llamada = m.pv.mensajes()[0]!
  assert.equal(llamada.cabeceras['x-api-key'], CLAVE, 'la misma que al comprobar')
  assert.equal(llamada.cabeceras.authorization, `Bearer ${CLAVE}`)
})

test('H7: con la habilidad de TALOS el motor puede leer sus etapas: se pone en el proyecto y las instrucciones dicen dónde', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { habilidad: HABILIDAD })
  const etapa = '.claude/skills/talos/stages/1-brief.md'
  m.pv.guion.push({ trozos: anthropic({ herramientas: [{ id: 'h1', nombre: 'leer', entrada: { ruta: etapa } }], uso: { entrada: 100, salida: 10 } }) })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: { ...PERFIL, skills: ['talos:talos'] }, encargo: 'Empieza' }))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  const [primera, segunda] = m.pv.mensajes()
  assert.ok(primera && segunda, 'dos llamadas: la que pide leer y la que sigue con lo leído')
  // Las instrucciones dicen la carpeta del proyecto, la que el motor puede leer, y no la de la instalación.
  const sistema = JSON.stringify(primera.cuerpo?.system)
  assert.ok(sistema.includes(join(m.proyecto, '.claude', 'skills', 'talos')), sistema.slice(0, 300))
  assert.ok(!sistema.includes(join(HABILIDAD, '..')), 'no la carpeta de la instalación')
  const resultado = JSON.stringify(segunda.cuerpo?.messages)
  assert.ok(resultado.includes('what the person asks for and the files they give'), resultado.slice(-600))
  assert.ok(!/outside the project|does not exist|cannot be/.test(resultado.slice(-800)), resultado.slice(-800))
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /habilidad de TALOS/.test(e.texto)), 'se dice que se ha puesto')
})

/** Todo lo que hay escrito en una carpeta, junto (para buscar lo que no debe estar). */
const todoLoEscrito = (dir: string): string => {
  let t = ''
  for (const e of readdirSync(dir, { withFileTypes: true, recursive: true })) {
    if (!e.isFile()) continue
    try { t += readFileSync(join(e.parentPath, e.name), 'utf8') } catch { /* */ }
  }
  return t
}

test('H12: un trozo de la clave en un error del proveedor no llega a la página ni al historial', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { lista: CON_PRECIO })
  const trozo = CLAVE.slice(0, 16)
  m.pv.guion.push({ estado: 400, cuerpo: JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message: `Bad request for key ${trozo}**** (account ${CLAVE.slice(-14)})` } }) })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd: 5, vueltas: 40 } }))
  const e = await m.hasta((x) => x.agente === agente && x.tipo === 'agente.error' && x.codigo === 'proveedor')
  assert.ok(e.tipo === 'agente.error' && /400/.test(e.texto) && /\[clave\]/.test(e.texto), JSON.stringify(e))
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  const pagina = JSON.stringify(m.eventos)
  assert.ok(!pagina.includes(trozo) && !pagina.includes(CLAVE.slice(-14)), 'ni en la página')
  const escrito = todoLoEscrito(m.datos)
  assert.ok(!escrito.includes(trozo) && !escrito.includes(CLAVE.slice(-14)), 'ni en el disco')
})

test('H12: si el motor cae diciendo por su salida de errores un trozo de la clave, tampoco llega a la página', { skip: sinBwrap }, async (t) => {
  // Un motor que lee `empezar` y cae enseñando parte de la clave (como un volcado de la petición).
  const cae = 'process.stdin.once("data", (d) => { const c = JSON.parse(String(d).split("\\n")[0]).clave; process.stderr.write("Error: peticion con " + c.slice(0, 16) + "***\\n"); process.exit(1) })'
  const m = await montar(t, { lista: CON_PRECIO, mas: { motor: () => ({ orden: process.execPath, args: ['-e', cae], env: {} }) } })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_caro', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd: 5, vueltas: 40 } }))
  const e = await m.hasta((x) => x.agente === agente && x.tipo === 'agente.error' && x.codigo === 'murio')
  assert.ok(e.tipo === 'agente.error' && /\[clave\]/.test(e.texto), JSON.stringify(e))
  assert.ok(!JSON.stringify(m.eventos).includes(CLAVE.slice(0, 16)))
  assert.ok(!todoLoEscrito(m.datos).includes(CLAVE.slice(0, 16)))
})

/** La raíz de este repo (o worktree). */
const REPO = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
/**
 * El Python de TALOS con CadQuery para la prueba: `TALOS_PYTHON`, el `.venv` de este repo o, en un worktree, el del repo
 * principal (al lado de su `.git` común). null si no hay ninguno que importe CadQuery.
 */
function pythonDeTalos(): string | null {
  const candidatos = [process.env.TALOS_PYTHON, join(REPO, '.venv', 'bin', 'python')]
  try {
    const comun = execFileSync('git', ['-C', REPO, 'rev-parse', '--path-format=absolute', '--git-common-dir'], { encoding: 'utf8' }).trim()
    candidatos.push(join(dirname(comun), '.venv', 'bin', 'python'))
  } catch {
    // sin git: los otros
  }
  for (const c of candidatos) {
    if (!c || !existsSync(c)) continue
    try {
      execFileSync(c, ['-c', 'import cadquery'], { stdio: 'ignore', timeout: 60_000 })
      return c
    } catch {
      // el siguiente
    }
  }
  return null
}

test('D-276: con el motor de verdad y bwrap, la terminal del agente tiene python3 con CadQuery y talos (etapas), y sigue sin ver la carpeta personal', { skip: sinBwrap, timeout: 180_000 }, async (t) => {
  const py = pythonDeTalos()
  if (!py) return t.skip('no hay un Python de TALOS con CadQuery (.venv)')
  const progs = buscarProgramas({ env: { TALOS_PYTHON: py }, home: homedir(), empaquetada: false, recursos: '', repo: REPO })
  if (!progs.talos) return t.skip('falta compilar talos (core/target)')
  const m = await montar(t, { mas: { programasEncierro: () => ({ python: progs.python, talos: progs.talos }) } })
  const casa = homedir()
  // El repo donde está el `.venv`: se monta solo el `.venv`, y lo de al lado no se ve.
  const alLado = join(dirname(dirname(dirname(py))), 'DECISIONS.md')
  const orden = [
    'command -v python3; command -v talos',
    'python3 -c "import cadquery, sys; print(\'CQ\', cadquery.__version__, sys.prefix)"',
    'talos stages . | head -c 300; echo',
    `echo INICIO-CASA; if [ -e ${casa} ]; then ls -A ${casa} 2>&1; else echo no-home; fi; echo FIN-CASA`,
    `(head -c 60 ${alLado}) 2>/dev/null || echo al-lado-no`,
    `(touch ${dirname(dirname(py))}/escrito) 2>/dev/null || echo venv-no-se-escribe`,
  ].join('; ')
  m.pv.guion.push({ trozos: anthropic({ herramientas: [{ id: 'h1', nombre: 'terminal', entrada: { orden, plazo_s: 120 } }], uso: { entrada: 100, salida: 10 } }) })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Prueba la terminal' }))
  const p = await m.hasta((e) => e.agente === agente && e.tipo === 'permiso.pedido')
  assert.ok(p.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'si' }))
  const r = await m.hasta((e) => e.agente === agente && e.tipo === 'agente.resultado', 150_000)
  assert.ok(r.tipo === 'agente.resultado')
  const salida = r.contenido
  const venv = dirname(dirname(py))
  assert.ok(salida.includes(`${venv}/bin/python3`), `python3 no es el del .venv:\n${salida}`)
  assert.ok(salida.includes(`${dirname(progs.talos)}/talos`) || salida.includes(`${realpathSync(dirname(progs.talos))}/talos`), `talos no está:\n${salida}`)
  assert.match(salida, /CQ \d+\.\d+/, `CadQuery no se importa:\n${salida}`)
  assert.ok(salida.includes(`CQ`) && salida.includes(venv), 'sys.prefix es el del .venv')
  assert.match(salida, /"talos-stages\/1"/, `talos stages no contesta:\n${salida}`)
  assert.ok(salida.includes('venv-no-se-escribe'), 'el .venv va en solo lectura')
  assert.equal(existsSync(join(venv, 'escrito')), false)
  if (existsSync(alLado)) {
    assert.ok(salida.includes('al-lado-no'), `se lee lo de al lado del .venv:\n${salida}`)
    assert.ok(!salida.includes(readFileSync(alLado, 'utf8').slice(0, 20)))
  }
  // De la carpeta personal solo se ve el camino hasta lo montado (carpetas vacías que pone bwrap), nada más.
  const enc = paraElEncierro({ python: progs.python, talos: progs.talos }, { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: casa })
  const camino = new Set([...enc.montar, m.proyecto].filter((d) => d.startsWith(`${casa}/`)).map((d) => relative(casa, d).split('/')[0]!))
  const vista = salida.slice(salida.indexOf('INICIO-CASA') + 'INICIO-CASA'.length, salida.indexOf('FIN-CASA')).split('\n').map((l) => l.trim()).filter((l) => l !== '')
  // With nothing mounted under it (the repo and its `.venv` are elsewhere), the home folder is not even there.
  if (camino.size === 0) assert.deepEqual(vista, ['no-home'], salida)
  else for (const x of vista) assert.ok(camino.has(x), `en la carpeta personal se ve «${x}»:\n${salida}`)
  assert.ok(readdirSync(casa).length > vista.length, 'la carpeta personal de verdad tiene más que eso')
  // Lo sabe por sus instrucciones.
  const sistema = JSON.stringify(m.pv.mensajes()[0]!.cuerpo?.system)
  assert.match(sistema, /you have .python3. with CadQuery/)
  assert.match(sistema, /has the .talos. command, for looking/)
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
})

test('D-279: sin el Python de TALOS el agente arranca igual, la persona recibe un aviso y las instrucciones lo dicen', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, { mas: { programasEncierro: () => ({ python: null, talos: null }) } })
  const { agente } = dato<{ agente: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_compat', perfil: PERFIL, encargo: 'Hola' }))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.error' && e.codigo === 'aviso' && /Python de TALOS/.test(e.texto) && /talos setup/.test(e.texto))
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto' && e.texto === 'Hecho.')
  const sistema = JSON.stringify(m.pv.mensajes()[0]!.cuerpo?.system)
  assert.match(sistema, /does not have the TALOS Python/)
  // What reaches the provider: in which language to answer (the instructions are in English and the person may not write in it).
  assert.match(sistema, /Reply to the person in the language they write in\. The project files that TALOS reads keep the form the TALOS skill asks for\./)
  assert.match(sistema, /does not have the .talos. command/)
})
