// La lista fija de proveedores, la comprobación de claves, los modelos del equipo y las cuentas de proveedor (MOTOR.md §1 y
// §2), contra un servidor HTTP de pega en el equipo: ninguna clave de verdad ni ninguna llamada fuera. El servidor devuelve la
// clave en sus respuestas a propósito, para ver que no vuelve en ningún texto, registro ni fichero.

import assert from 'node:assert/strict'
import fs, { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type IncomingMessage, type Server } from 'node:http'
import { syncBuiltinESMExports } from 'node:module'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { CuentaDeLista, ProveedorDeLista } from '../../src/api/agentes.ts'
import { Cuentas, type Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import { cargar, comprobarCuenta, listarParaPagina, modelosLocales, PROVEEDORES, redDeVerdad, resolver, sinClave, validarUrl, type Red } from '../../electron/lanzador/proveedores.ts'
import { validarPeticion } from '../../electron/lanzador/validar.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import LISTA from '../../electron/lanzador/proveedores.json' with { type: 'json' }

const BUENA = 'sk-buena-0123456789abcdefXYZ'
const MALA = 'sk-mala-9876543210zyxwvuQRS'
const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}
const SIN_ALMACEN: Cifrador = { disponible: () => false, cifrar: () => Buffer.alloc(0), descifrar: () => '' }

// ---------------------------------------------------------------- el servidor de pega

interface Pedido { host: string; ruta: string; cabeceras: IncomingMessage['headers']; metodo: string; cuerpo: string }
type Respuesta = { estado: number; cuerpo?: unknown; esperaMs?: number; cabeceras?: Record<string, string> }

/**
 * Un servidor que hace de todos los proveedores: la red de la prueba le manda cada dirección de la lista como
 * `/<host>/<path>`. Lo que contesta lo decide `responder` de cada prueba; por defecto, 401 con la clave en el cuerpo.
 */
async function pega(t: TestContext, responder: (p: Pedido) => Respuesta | undefined = () => undefined) {
  const pedidos: Pedido[] = []
  const servidor: Server = createServer((req, res) => {
    let cuerpo = ''
    req.setEncoding('utf8')
    req.on('data', (d: string) => { cuerpo += d })
    req.on('end', () => contestar(req, res, cuerpo))
  })
  const contestar = (req: IncomingMessage, res: import('node:http').ServerResponse, cuerpo: string) => {
    const [, host = '', ...resto] = (req.url ?? '').split('/')
    const p: Pedido = { host, ruta: `/${resto.join('/')}`, cabeceras: req.headers, metodo: req.method ?? '', cuerpo }
    pedidos.push(p)
    const clave = String(req.headers.authorization ?? '').replace(/^Bearer /, '') || String(req.headers['x-api-key'] ?? '')
    const r = responder(p) ?? { estado: 401, cuerpo: { error: { message: `Incorrect API key provided: ${clave}` } } }
    const enviar = () => {
      res.writeHead(r.estado, { 'content-type': 'application/json', ...r.cabeceras })
      res.end(typeof r.cuerpo === 'string' ? r.cuerpo : JSON.stringify(r.cuerpo ?? {}))
    }
    if (r.esperaMs) setTimeout(enviar, r.esperaMs).unref()
    else enviar()
  }
  await new Promise<void>((ok) => servidor.listen(0, '127.0.0.1', ok))
  const puerto = (servidor.address() as AddressInfo).port
  t.after(() => new Promise<void>((ok) => { servidor.closeAllConnections(); servidor.close(() => ok()) }))
  const red: Red = redDeVerdad((u) => new URL(`http://127.0.0.1:${puerto}/${u.host}${u.pathname}`))
  return { pedidos, red, puerto }
}

/** Lo que el proveedor contesta si la clave es la buena (y 401 con la clave en el cuerpo si no). */
const conClave = (bien: (p: Pedido) => Respuesta) => (p: Pedido): Respuesta | undefined => {
  const h = p.cabeceras
  const llega = String(h.authorization ?? '').replace(/^Bearer /, '') || String(h['x-api-key'] ?? '')
  return llega === BUENA ? bien(p) : undefined
}
const MODELOS = { data: [{ id: 'modelo-uno' }, { id: 'modelo-dos' }, { id: `con-la-${BUENA}` }, { id: 'con espacio' }] }

/** Todo lo que se escribe por consola o stderr mientras corre `f`. */
async function loQueSeRegistra<T>(f: () => Promise<T>): Promise<{ r: T; registro: string }> {
  const trozos: string[] = []
  const guardados = { log: console.log, error: console.error, warn: console.warn, info: console.info, debug: console.debug }
  const escribir = process.stderr.write.bind(process.stderr)
  for (const k of Object.keys(guardados) as (keyof typeof guardados)[]) console[k] = (...a: unknown[]) => trozos.push(a.map(String).join(' '))
  process.stderr.write = ((s: string | Uint8Array) => { trozos.push(String(s)); return true }) as typeof process.stderr.write
  try {
    return { r: await f(), registro: trozos.join('\n') }
  } finally {
    Object.assign(console, guardados)
    process.stderr.write = escribir
  }
}

function carpeta(t: TestContext): string {
  const d = mkdtempSync(join(tmpdir(), 'm2-cuentas-'))
  t.after(() => rmSync(d, { recursive: true, force: true }))
  return d
}

/** Todo lo que hay en la carpeta de datos, junto, para buscar la clave en claro. */
const todoElDisco = (d: string): string => readdirSync(d, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => readFileSync(join(e.parentPath, e.name)).toString('latin1')).join('\n')

// ---------------------------------------------------------------- la lista

test('la lista tiene los proveedores del contrato, probados solo Anthropic y Ollama (con una cuenta de verdad, 21-12), con fuente y sin precios inventados', () => {
  const ids = PROVEEDORES.map((p) => p.id)
  assert.deepEqual(ids.slice().sort(), ['anthropic', 'compatible', 'deepseek', 'gemini', 'kimi', 'lmstudio', 'minimax', 'mistral', 'ollama', 'openai', 'openrouter', 'qwen', 'xai', 'zai'])
  for (const p of PROVEEDORES) {
    assert.equal(p.comprobado, p.id === 'anthropic' || p.id === 'ollama', p.id)
    assert.ok(p.fuente.length > 0 && p.datos.length > 0, p.id)
    for (const m of p.modelos) assert.ok(m.fuente.startsWith('https://'), `${p.id}/${m.id} sin fuente`)
  }
  assert.equal(PROVEEDORES.find((p) => p.id === 'ollama')!.grupo, 'equipo')
  assert.equal(PROVEEDORES.find((p) => p.id === 'lmstudio')!.grupo, 'equipo')
  assert.equal(PROVEEDORES.find((p) => p.id === 'compatible')!.grupo, 'otro')
  // Precios solo de una página oficial leída: Anthropic (su página de precios, 21-12) y DeepSeek (la investigación); el resto, null.
  const conPrecio = PROVEEDORES.flatMap((p) => p.modelos.filter((m) => m.precio_usd_mtok.entrada !== null).map(() => p.id))
  assert.deepEqual([...new Set(conPrecio)], ['anthropic', 'deepseek'])
  // Sin motor: la app lanza siempre el de TALOS (corrección de Ale, 20-12).
  assert.ok(!JSON.stringify(LISTA).includes('"motores"'))
  assert.ok(!JSON.stringify(LISTA).includes('claude_code'))
})

test('la lista no deja pasar los accesos que prohíben usarse fuera de sus herramientas', () => {
  const qwen = PROVEEDORES.find((p) => p.id === 'qwen')!
  assert.ok(!qwen.accesos!.some((a) => a.url.includes('coding')), 'el Coding Plan de Alibaba no entra')
  const zai = PROVEEDORES.find((p) => p.id === 'zai')!
  assert.equal(zai.accesos, undefined)
  assert.match(zai.aviso!, /Coding Plan/)
})

test('a la página le llega la lista sin direcciones ni cabeceras: la URL sale siempre de la lista', () => {
  const l: ProveedorDeLista[] = listarParaPagina()
  const texto = JSON.stringify(l)
  for (const k of ['"url":', '"comprobar":', '"cabecera":', 'api.deepseek.com/anthropic', 'maas.aliyuncs.com']) assert.ok(!texto.includes(k), k)
  const qwen = l.find((p) => p.id === 'qwen')!
  assert.deepEqual(qwen.campos, ['clave', 'acceso', 'espacio'])
  assert.equal(qwen.accesos.length, 6)
  assert.equal(qwen.se_comprueba, false)
  assert.equal(l.find((p) => p.id === 'deepseek')!.se_comprueba, true)
  assert.deepEqual(l.filter((p) => !p.sin_probar).map((p) => p.id), ['anthropic', 'ollama'])
  // Qué accesos llevan el espacio de trabajo dentro de su dirección: los de pago por uso de Qwen, no el Token Plan.
  assert.deepEqual(qwen.accesos.filter((a) => a.espacio).map((a) => a.id), ['singapur', 'pekin', 'virginia', 'francfort', 'tokio'])
  assert.ok(l.find((p) => p.id === 'minimax')!.accesos.every((a) => !a.espacio))
})

test('una lista mal formada no se carga', () => {
  const buena = structuredClone(LISTA) as { proveedores: Record<string, unknown>[] }
  assert.doesNotThrow(() => cargar(buena))
  const casos: ((l: { proveedores: Record<string, any>[] }) => void)[] = [
    (l) => l.proveedores.push(structuredClone(l.proveedores[0]!)),
    (l) => { l.proveedores[2]!.modelos[0].precio_usd_mtok.entrada = -1 },
    (l) => { l.proveedores[2]!.modelos[0].precio_usd_mtok.salida = 'barato' },
    (l) => { delete l.proveedores[0]!.fuente },
    (l) => { l.proveedores[0]!.campos = ['clave', 'telefono'] },
    (l) => { l.proveedores[2]!.comprobar.lectura = 'otra' },
    (l) => { l.proveedores[0]!.comprobado = 'no' },
  ]
  for (const c of casos) {
    const l = structuredClone(LISTA) as { proveedores: Record<string, any>[] }
    c(l)
    assert.throws(() => cargar(l))
  }
})

test('what is said of a malformed list names its fields as they are in the list', () => {
  const said = (c: (p: Record<string, any>[]) => void): string[] => {
    const l = structuredClone(LISTA) as { proveedores: Record<string, any>[] }
    c(l.proveedores)
    try {
      cargar(l)
    } catch (e) {
      return [...(e as Error).message.matchAll(/`(\w+)`/g)].map((m) => m[1]!)
    }
    return assert.fail('it was loaded')
  }
  const con = (id: string) => LISTA.proveedores.findIndex((p) => p.id === id)
  assert.deepEqual(said((p) => { delete p[0]!.nombre }), ['nombre', 'grupo'])
  assert.deepEqual(said((p) => { delete p[0]!.fuente }), ['fuente', 'datos'])
  assert.deepEqual(said((p) => { p[con('qwen')]!.campos = ['clave', 'acceso'] }), ['espacio'])
})

// ---------------------------------------------------------------- opciones y dirección

test('la dirección que da la persona: http o https, sin usuario, sin «?», y local solo en el equipo', () => {
  const casos: [string, { soloLocal: boolean; conClave: boolean }, boolean][] = [
    ['http://127.0.0.1:11434', { soloLocal: true, conClave: false }, true],
    ['http://localhost:1234', { soloLocal: true, conClave: true }, true],
    ['http://[::1]:8000', { soloLocal: true, conClave: false }, true],
    ['http://192.168.1.10:11434', { soloLocal: true, conClave: false }, false],
    ['http://127.0.0.1.nip.io:11434', { soloLocal: true, conClave: false }, false],
    ['http://usuario:secreto@127.0.0.1:1', { soloLocal: true, conClave: false }, false],
    ['ftp://127.0.0.1', { soloLocal: false, conClave: false }, false],
    ['https://mi.servidor/v1?k=1', { soloLocal: false, conClave: false }, false],
    ['https://mi.servidor/v1#x', { soloLocal: false, conClave: false }, false],
    ['http://mi.servidor/v1', { soloLocal: false, conClave: true }, false],
    // Por http, solo el equipo, con clave o sin ella (H5): si no, la página llega a toda la red de casa.
    ['http://mi.servidor/v1', { soloLocal: false, conClave: false }, false],
    ['http://127.0.0.1:8080/v1', { soloLocal: false, conClave: false }, true],
    ['https://mi.servidor/v1', { soloLocal: false, conClave: true }, true],
    ['no es una url', { soloLocal: false, conClave: false }, false],
  ]
  for (const [u, o, vale] of casos) assert.equal(!('error' in validarUrl(u, o)), vale, u)
})

test('las opciones tienen que casar con lo que pide cada proveedor', () => {
  const mal: [string, string | undefined, object | undefined][] = [
    ['deepseek', undefined, undefined],
    ['deepseek', BUENA, { url: 'https://otro.sitio' }],
    ['qwen', BUENA, { espacio: 'ws1' }],
    ['qwen', BUENA, { acceso: 'singapur' }],
    ['qwen', BUENA, { acceso: 'singapur', espacio: 'a.b' }],
    ['qwen', BUENA, { acceso: 'token_plan', espacio: 'ws1' }],
    ['qwen', BUENA, { acceso: 'coding_plan' }],
    ['minimax', BUENA, undefined],
    ['ollama', BUENA, undefined],
    ['ollama', undefined, { url: 'http://10.0.0.2:11434' }],
    ['compatible', undefined, { url: 'https://x.y/v1' }],
    ['compatible', undefined, { protocolo: 'openai' }],
    ['no_existe', BUENA, undefined],
  ]
  for (const [p, c, o] of mal) assert.ok('error' in resolver(p, c, o), `${p} ${JSON.stringify(o)}`)
  const q = resolver('qwen', BUENA, { acceso: 'francfort', espacio: 'ws-42' })
  assert.ok(!('error' in q))
  assert.equal(q.url, 'https://ws-42.eu-central-1.maas.aliyuncs.com/apps/anthropic')
  assert.deepEqual(q.opciones, { acceso: 'francfort', espacio: 'ws-42' })
  const o = resolver('ollama', undefined, { url: 'http://127.0.0.1:11500/' })
  assert.ok(!('error' in o))
  assert.equal(o.url, 'http://127.0.0.1:11500')
  assert.equal(o.comprobar!.url, 'http://127.0.0.1:11500/api/version')
  const lm = resolver('lmstudio', undefined, undefined)
  assert.ok(!('error' in lm) && lm.url === 'http://localhost:1234')
})

// ---------------------------------------------------------------- comprobar

test('cada proveedor se comprueba con su llamada barata, su cabecera y su lectura; la mala no vale', async (t) => {
  const { pedidos, red } = await pega(t, conClave((p) => {
    if (p.ruta === '/user/balance') return { estado: 200, cuerpo: { is_available: true, balance_infos: [{ currency: 'CNY', total_balance: '110.00' }] } }
    if (p.ruta === '/v1/users/me/balance') return { estado: 200, cuerpo: { code: 0, data: { available_balance: 49.5 }, status: true } }
    if (p.ruta === '/api/v1/key') return { estado: 200, cuerpo: { data: { usage: 1, limit_remaining: 7.25 } } }
    return { estado: 200, cuerpo: MODELOS }
  }))
  const casos: [string, object | undefined, string, string, 'bearer' | 'x-api-key' | 'anthropic'][] = [
    ['anthropic', undefined, 'api.anthropic.com', '/v1/models', 'anthropic'],
    ['openai', undefined, 'api.openai.com', '/v1/models', 'bearer'],
    ['deepseek', undefined, 'api.deepseek.com', '/user/balance', 'bearer'],
    ['openrouter', undefined, 'openrouter.ai', '/api/v1/key', 'bearer'],
    ['minimax', { acceso: 'internacional' }, 'api.minimax.io', '/anthropic/v1/models', 'x-api-key'],
    ['minimax', { acceso: 'eeuu' }, 'api-us.minimax.io', '/anthropic/v1/models', 'x-api-key'],
    ['kimi', undefined, 'api.moonshot.ai', '/v1/users/me/balance', 'bearer'],
    ['mistral', undefined, 'api.mistral.ai', '/v1/models', 'bearer'],
    ['gemini', undefined, 'generativelanguage.googleapis.com', '/v1beta/openai/models', 'bearer'],
    ['xai', undefined, 'api.grok.com', '/v1/models', 'bearer'],
  ]
  for (const [id, op, host, ruta, cabecera] of casos) {
    pedidos.length = 0
    const bien = await comprobarCuenta(id, BUENA, op, red)
    assert.ok(!('error' in bien))
    assert.equal(bien.vale, true, `${id}: ${bien.texto}`)
    assert.equal(pedidos.length, 1)
    assert.equal(pedidos[0]!.host, host, id)
    assert.equal(pedidos[0]!.ruta, ruta, id)
    const h = pedidos[0]!.cabeceras
    if (cabecera === 'bearer') assert.ok(h.authorization === `Bearer ${BUENA}` && h['x-api-key'] === undefined, id)
    else assert.ok(h['x-api-key'] === BUENA && h.authorization === undefined, id)
    assert.equal(h['anthropic-version'], cabecera === 'anthropic' ? '2023-06-01' : undefined, id)
    const mal = await comprobarCuenta(id, MALA, op, red)
    assert.ok(!('error' in mal))
    assert.equal(mal.vale, false, id)
    assert.match(mal.texto, /no vale \(401\)/)
    assert.ok(!JSON.stringify([bien, mal]).includes(BUENA) && !JSON.stringify(mal).includes(MALA), `${id}: la clave vuelve en la respuesta`)
  }
})

test('lo que dice cada comprobación: modelos limpios, saldo de DeepSeek y Kimi, límite de la clave de OpenRouter', async (t) => {
  let limite: number | null = null
  let deepseek: object = { is_available: true, balance_infos: [{ currency: 'CNY', total_balance: '110.00' }, { currency: 'USD', total_balance: 'raro' }] }
  const { red } = await pega(t, conClave((p) => {
    if (p.ruta === '/user/balance') return { estado: 200, cuerpo: deepseek }
    if (p.ruta === '/v1/users/me/balance') return { estado: 200, cuerpo: { data: { available_balance: 0 } } }
    if (p.ruta === '/api/v1/key') return { estado: 200, cuerpo: { data: { usage: 1, limit_remaining: limite } } }
    return { estado: 200, cuerpo: MODELOS }
  }))
  const m = await comprobarCuenta('openai', BUENA, undefined, red)
  assert.ok(!('error' in m))
  // El que lleva la clave dentro y el que no tiene forma de identificador no vuelven.
  assert.deepEqual(m.modelos, ['modelo-uno', 'modelo-dos'])
  assert.match(m.texto, /ofrece 2 modelos/, 'cuenta los que se ven')
  const d = await comprobarCuenta('deepseek', BUENA, undefined, red)
  assert.ok(!('error' in d))
  assert.deepEqual(d.saldo, [{ moneda: 'CNY', cantidad: 110, que: 'saldo' }])
  assert.equal(d.sin_saldo, undefined)
  deepseek = { is_available: false, balance_infos: [] }
  const d2 = await comprobarCuenta('deepseek', BUENA, undefined, red)
  assert.ok(!('error' in d2) && d2.vale === true)
  assert.match(d2.texto, /no hay saldo/)
  assert.equal(d2.sin_saldo, true)
  const k = await comprobarCuenta('kimi', BUENA, undefined, red)
  assert.ok(!('error' in k) && k.vale === true)
  assert.match(k.texto, /a cero/)
  assert.equal(k.sin_saldo, true)
  const o = await comprobarCuenta('openrouter', BUENA, undefined, red)
  assert.ok(!('error' in o) && o.vale === true && o.saldo === undefined && o.sin_saldo === undefined)
  limite = 0
  const o2 = await comprobarCuenta('openrouter', BUENA, undefined, red)
  assert.ok(!('error' in o2) && o2.vale === true && o2.sin_saldo === true)
})

test('lo que no se puede saber se dice, y no cuenta como que la clave vale', async (t) => {
  let r: Respuesta = { estado: 200, cuerpo: 'esto no es json' }
  let hits = 0
  const { red, pedidos } = await pega(t, (p) => {
    if (p.host === 'redirigido') { hits++; return { estado: 200, cuerpo: MODELOS } }
    return r
  })
  const casos: [Respuesta, string, RegExp][] = [
    [{ estado: 200, cuerpo: 'esto no es json' }, 'raro', /no con la forma/],
    [{ estado: 200, cuerpo: { otra: 'cosa' } }, 'raro', /no con la forma/],
    [{ estado: 302, cabeceras: { location: 'http://redirigido/v1/models' } }, 'raro', /no se sigue/],
    [{ estado: 404 }, 'raro', /404/],
    [{ estado: 429 }, 'no_contesta', /429/],
    [{ estado: 503 }, 'no_contesta', /503/],
    [{ estado: 200, cuerpo: 'x'.repeat(1024 * 1024 + 10) }, 'raro', /demasiado grande/],
    [{ estado: 200, cuerpo: MODELOS, esperaMs: 1500 }, 'no_contesta', /no ha contestado en/],
  ]
  for (const [resp, motivo, texto] of casos) {
    r = resp
    const c = await comprobarCuenta('openai', BUENA, undefined, red, 300)
    assert.ok(!('error' in c))
    assert.equal(c.vale, null, JSON.stringify(resp).slice(0, 80))
    assert.equal(c.motivo, motivo)
    assert.match(c.texto, texto)
  }
  assert.equal(hits, 0, 'una redirección no se sigue (podría llevar la clave a otro sitio)')
  // Sin llamada que compruebe sin gastar: no se llama a nada.
  pedidos.length = 0
  for (const [id, op] of [['zai', undefined], ['qwen', { acceso: 'singapur', espacio: 'ws1' }], ['qwen', { acceso: 'token_plan' }]] as const) {
    const z = await comprobarCuenta(id, BUENA, op, red)
    assert.ok(!('error' in z))
    assert.equal(z.vale, null)
    assert.equal(z.motivo, 'sin_llamada')
  }
  assert.equal(pedidos.length, 0)
})

test('sin red o con el programa del equipo apagado, se dice qué hacer', async () => {
  // Un puerto del equipo donde no escucha nadie: conexión rechazada de verdad.
  const cerrado = await new Promise<number>((ok) => { const s = createServer(); s.listen(0, '127.0.0.1', () => { const p = (s.address() as AddressInfo).port; s.close(() => ok(p)) }) })
  const red = redDeVerdad()
  const o = await comprobarCuenta('ollama', undefined, { url: `http://127.0.0.1:${cerrado}` }, red, 300)
  assert.ok(!('error' in o))
  assert.equal(o.vale, null)
  assert.equal(o.motivo, 'no_contesta')
  assert.match(o.texto, /Ollama no está en marcha.*ollama serve/)
  const lm = await comprobarCuenta('lmstudio', undefined, { url: `http://localhost:${cerrado}` }, red, 300)
  assert.ok(!('error' in lm))
  assert.match(lm.texto, /LM Studio no contesta.*servidor local/)
  const nube = await comprobarCuenta('deepseek', BUENA, undefined, redDeVerdad(() => new URL(`http://127.0.0.1:${cerrado}/user/balance`)))
  assert.ok(!('error' in nube))
  assert.match(nube.texto, /No se llega a api\.deepseek\.com/)
  const ml = await modelosLocales('ollama', undefined, { url: `http://127.0.0.1:${cerrado}` }, red, 300)
  assert.ok(!('error' in ml))
  assert.equal(ml.en_marcha, false)
  assert.match(ml.texto, /Ollama no está en marcha/)
})

test('compatible: se comprueba pidiendo la lista de modelos de su API; la clave no se manda por http fuera del equipo', async (t) => {
  const { red, pedidos, puerto } = await pega(t, conClave(() => ({ estado: 200, cuerpo: MODELOS })))
  const a = await comprobarCuenta('compatible', BUENA, { url: 'https://mi.servidor/base/', protocolo: 'anthropic' }, red)
  assert.ok(!('error' in a) && a.vale === true)
  assert.equal(pedidos.at(-1)!.ruta, '/base/v1/models')
  assert.equal(pedidos.at(-1)!.cabeceras['x-api-key'], BUENA)
  const o = await comprobarCuenta('compatible', BUENA, { url: 'https://mi.servidor/v1', protocolo: 'openai' }, red)
  assert.ok(!('error' in o) && o.vale === true)
  assert.equal(pedidos.at(-1)!.ruta, '/v1/models')
  assert.ok('error' in (await comprobarCuenta('compatible', BUENA, { url: 'http://mi.servidor/v1', protocolo: 'openai' }, red)))
  // En el equipo, por http, sí (llama.cpp, vLLM): sin redirigir, al servidor de pega de verdad.
  const local = await comprobarCuenta('compatible', undefined, { url: `http://127.0.0.1:${puerto}/local/v1`, protocolo: 'openai' }, redDeVerdad(), 300)
  assert.ok(!('error' in local))
  // Sin clave, el de pega contesta 401; con una dirección de la página no se dice qué código (H5): no se puede guardar.
  assert.equal(local.vale, null)
})

test('H8: compatible da al motor la cabecera con la que se comprueba, la de la API que habla', () => {
  const casos: [string | undefined, 'anthropic' | 'openai', string][] = [[BUENA, 'anthropic', 'ambas'], [BUENA, 'openai', 'bearer'], [undefined, 'anthropic', 'ninguna'], [undefined, 'openai', 'ninguna']]
  for (const [clave, protocolo, cabecera] of casos) {
    const d = resolver('compatible', clave, { url: 'https://mi.servidor/v1', protocolo })
    assert.ok(!('error' in d))
    assert.equal(d.cabecera, cabecera, `${protocolo} ${clave ? 'con' : 'sin'} clave`)
    assert.equal(d.comprobar!.cabecera, cabecera)
  }
})

const puertoCerrado = () => new Promise<number>((ok) => { const s = createServer(); s.listen(0, '127.0.0.1', () => { const p = (s.address() as AddressInfo).port; s.close(() => ok(p)) }) })

test('H5: con una dirección que da la página, http solo al equipo; y lo que no contesta como se espera da el mismo texto, sin código, y tarda lo mismo', async (t) => {
  for (const u of ['http://192.168.1.1:8080/v1', 'http://169.254.169.254', 'http://10.0.0.5:2375', 'http://0.0.0.0:6379', 'http://[fd00::1]:9000', 'http://router.lan']) {
    assert.ok('error' in resolver('compatible', undefined, { url: u, protocolo: 'openai' }), u)
  }
  const respuestas: Record<string, Respuesta> = {
    a: { estado: 404 }, b: { estado: 401 }, c: { estado: 503 }, d: { estado: 302, cabeceras: { location: 'https://otro/' } },
    e: { estado: 200, cuerpo: MODELOS, esperaMs: 3000 }, f: { estado: 200, cuerpo: 'no es json' }, g: { estado: 418 },
  }
  const { red } = await pega(t, (p) => respuestas[p.host.split('.')[0]!])
  const PLAZO = 400
  const textos = new Set<string>()
  for (const h of Object.keys(respuestas)) {
    const t0 = Date.now()
    const r = await comprobarCuenta('compatible', BUENA, { url: `https://${h}.lan/v1`, protocolo: 'openai' }, red, PLAZO)
    const ms = Date.now() - t0
    assert.ok(!('error' in r))
    assert.equal(r.vale, null, h)
    assert.ok(ms >= PLAZO - 25, `${h}: ${ms} ms`)
    assert.doesNotMatch(r.texto, /\b\d{3}\b/, h)
    textos.add(`${r.motivo} ${r.texto.replaceAll(`${h}.lan`, 'HOST')}`)
  }
  assert.equal(textos.size, 1, [...textos].join(' | '))
  // Un puerto del equipo: cerrado o con algo que no es Ollama (404), lo mismo y en lo mismo.
  const cerrado = await puertoCerrado()
  const otro = createServer((_q, res) => res.writeHead(404).end())
  await new Promise<void>((ok) => otro.listen(0, '127.0.0.1', ok))
  t.after(() => new Promise<void>((ok) => { otro.closeAllConnections(); otro.close(() => ok()) }))
  const abierto = (otro.address() as AddressInfo).port
  for (const id of ['ollama', 'lmstudio'] as const) {
    const vistos = new Set<string>()
    const locales = new Set<string>()
    for (const puerto of [cerrado, abierto]) {
      const url = `http://127.0.0.1:${puerto}`
      const t0 = Date.now()
      const c = await comprobarCuenta(id, undefined, { url }, redDeVerdad(), PLAZO)
      assert.ok(Date.now() - t0 >= PLAZO - 25)
      assert.ok(!('error' in c))
      vistos.add(`${c.vale} ${c.motivo} ${c.texto.replaceAll(`127.0.0.1:${puerto}`, 'HOST')}`)
      const t1 = Date.now()
      const m = await modelosLocales(id, undefined, { url }, redDeVerdad(), PLAZO)
      assert.ok(Date.now() - t1 >= PLAZO - 25)
      assert.ok(!('error' in m))
      locales.add(`${m.en_marcha} ${m.modelos.length} ${m.texto.replaceAll(`127.0.0.1:${puerto}`, 'HOST')}`)
    }
    assert.equal(vistos.size, 1, [...vistos].join(' | '))
    assert.equal(locales.size, 1, [...locales].join(' | '))
  }
  // Con la dirección de la lista (la de siempre), el texto sigue diciendo qué pasa.
  const lista = await comprobarCuenta('deepseek', MALA, undefined, red, PLAZO)
  assert.ok(!('error' in lista) && lista.vale === false)
})

test('H5: las comprobaciones con una dirección de la página van de dos en dos', async () => {
  const cerrado = await puertoCerrado()
  const t0 = Date.now()
  await Promise.all([1, 2, 3, 4].map(() => comprobarCuenta('compatible', undefined, { url: `http://127.0.0.1:${cerrado}/v1`, protocolo: 'openai' }, redDeVerdad(), 300)))
  assert.ok(Date.now() - t0 >= 575, `${Date.now() - t0} ms`)
})

test('sinClave quita la clave entera y sus trozos largos', () => {
  assert.equal(sinClave(`a ${BUENA} b`, BUENA), 'a [clave] b')
  assert.ok(!sinClave(`prefijo ${BUENA.slice(0, 15)}***`, BUENA).includes(BUENA.slice(0, 15)))
  assert.equal(sinClave('nada que ver', BUENA), 'nada que ver')
})

// ---------------------------------------------------------------- modelos del equipo

test('Ollama: lo instalado, los «cloud» no son del equipo y el contexto cargado con su aviso', async (t) => {
  const { red } = await pega(t, (p) => {
    if (p.ruta === '/api/tags') return { estado: 200, cuerpo: { models: [
      { name: 'qwen3.5:4b', size: 3300000000, details: { parameter_size: '4B', quantization_level: 'Q4_K_M' } },
      { name: 'gemma4:12b', size: 7700000000, details: { parameter_size: '12B', quantization_level: 'Q4_K_M' } },
      { name: 'gpt-oss:20b-cloud', remote_model: 'gpt-oss:20b', remote_host: 'https://ollama.com:443', details: {} },
      { name: 'glm-5.3-flash:cloud', details: {} },
      { name: 'raro con espacios', details: {} },
    ] } }
    if (p.ruta === '/api/ps') return { estado: 200, cuerpo: { models: [{ name: 'qwen3.5:4b', context_length: 4096, size_vram: 1 }] } }
    return { estado: 404 }
  })
  const r = await modelosLocales('ollama', undefined, undefined, red)
  assert.ok(!('error' in r))
  assert.equal(r.en_marcha, true)
  assert.deepEqual(r.modelos.map((m) => [m.id, m.en_equipo]), [['qwen3.5:4b', true], ['gemma4:12b', true], ['gpt-oss:20b-cloud', false], ['glm-5.3-flash:cloud', false]])
  const q = r.modelos[0]!
  assert.equal(q.contexto_cargado, 4096)
  assert.equal(q.parametros, '4B')
  assert.match(q.aviso!, /4 096.*64 000/)
  assert.match(r.modelos[1]!.aviso!, /se sabe al cargarlo/)
  assert.match(r.modelos[2]!.aviso!, /No es de tu equipo/)
})

/**
 * `/api/show` de Ollama 0.40.25 con `hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M` (21-12-2026, `curl -s http://127.0.0.1:11434/api/show -d
 * '{"model":"…"}'`), sin la licencia, la plantilla, el Modelfile ni las listas del tokenizador.
 */
const SHOW_QWEN3_4B = {"details": {"parent_model": "", "format": "gguf", "family": "qwen3", "families": ["qwen3"], "parameter_size": "4.02B", "quantization_level": "Q4_K_M"}, "capabilities": ["completion", "tools", "thinking"], "modified_at": "2026-12-20T22:07:57.509948048+01:00", "serving_context_length": 40960, "parameters": "min_p                          0\nrepeat_penalty                 1\ntop_k                          20\ntemperature                    0.6\npresence_penalty               1.5\ntop_p                          0.95\nnum_predict                    32768\nnum_ctx                        40960\nstop                           \"<|im_start|>\"\nstop                           \"<|im_end|>\"", "model_info": {"general.architecture": "qwen3", "general.basename": "Qwen3", "general.file_type": 15, "general.finetune": "Instruct-awq", "general.parameter_count": 4022468096, "general.quantization_version": 2, "general.size_label": "4B", "general.type": "model", "qwen3.attention.head_count": 32, "qwen3.attention.head_count_kv": 8, "qwen3.attention.key_length": 128, "qwen3.attention.layer_norm_rms_epsilon": 1e-06, "qwen3.attention.value_length": 128, "qwen3.block_count": 36, "qwen3.context_length": 40960, "qwen3.embedding_length": 2560, "qwen3.feed_forward_length": 9728, "qwen3.rope.freq_base": 1000000, "tokenizer.ggml.add_bos_token": false, "tokenizer.ggml.bos_token_id": 151643, "tokenizer.ggml.eos_token_id": 151645, "tokenizer.ggml.model": "gpt2", "tokenizer.ggml.padding_token_id": 151643, "tokenizer.ggml.pre": "qwen2"}}

test('Ollama: un modelo sin cargar lleva el contexto con el que lo servirá (`serving_context_length` de /api/show); sin él, se queda sin saber y dice su máximo', async (t) => {
  const { red, pedidos } = await pega(t, (p) => {
    if (p.ruta === '/api/tags') return { estado: 200, cuerpo: { models: [
      { name: 'hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M', size: 2500000000, details: { parameter_size: '4.02B', quantization_level: 'Q4_K_M' } },
      { name: 'gemma4:12b', size: 7700000000, details: {} },
      { name: 'qwen3.5:4b', details: {} },
      { name: 'gpt-oss:20b-cloud', remote_host: 'https://ollama.com:443', details: {} },
    ] } }
    if (p.ruta === '/api/ps') return { estado: 200, cuerpo: { models: [{ name: 'qwen3.5:4b', context_length: 65536 }] } }
    if (p.ruta === '/api/show' && p.metodo === 'POST') {
      const pide = (JSON.parse(p.cuerpo) as { model?: string }).model
      if (pide === 'hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M') return { estado: 200, cuerpo: SHOW_QWEN3_4B }
      // Sin configuración que lo fije, Ollama no sabe con cuánto lo servirá (0 o sin el campo): solo el máximo de la arquitectura.
      if (pide === 'gemma4:12b') return { estado: 200, cuerpo: { details: {}, model_info: { 'general.architecture': 'gemma4', 'gemma4.context_length': 131072 }, serving_context_length: 0 } }
      return { estado: 404, cuerpo: { error: `model '${pide}' not found` } }
    }
    return { estado: 404 }
  })
  const r = await modelosLocales('ollama', undefined, undefined, red)
  assert.ok(!('error' in r))
  const [qwen, gemma, cargado, nube] = r.modelos
  assert.deepEqual([qwen!.contexto, qwen!.contexto_cargado], [40960, null])
  assert.equal(qwen!.aviso, `Sin cargar: Ollama lo servirá con 40 960 de contexto; pide al menos 64 000 para trabajar como agente.`)
  assert.deepEqual([gemma!.contexto, gemma!.contexto_cargado], [null, null])
  assert.match(gemma!.aviso!, /admite hasta 131 072.*se sabe al cargarlo/)
  assert.deepEqual([cargado!.contexto, cargado!.contexto_cargado, cargado!.aviso], [null, 65536, null])
  assert.equal(nube!.contexto, null)
  // Se pregunta por los del equipo, con POST y el nombre del modelo; the loaded one too, because here `/api/tags` does not give its
  // `capabilities` (whether it sees images, whether it uses tools). Never by one from the cloud.
  const shows = pedidos.filter((p) => p.ruta === '/api/show')
  assert.deepEqual(shows.map((p) => [p.metodo, JSON.parse(p.cuerpo).model]).sort(), [['POST', 'gemma4:12b'], ['POST', 'hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M'], ['POST', 'qwen3.5:4b']])
})

test('Ollama sin modelos y LM Studio con su contexto máximo, el cargado, y sin los de incrustaciones', async (t) => {
  let pideClave = false
  const { red } = await pega(t, (p) => {
    if (p.ruta === '/api/tags') return { estado: 200, cuerpo: { models: [] } }
    if (p.ruta === '/api/v1/models') {
      if (pideClave && p.cabeceras.authorization !== `Bearer ${BUENA}`) return { estado: 401, cuerpo: {} }
      return { estado: 200, cuerpo: { models: [
        { type: 'llm', key: 'google/gemma-4-26b-a4b', display_name: 'Gemma', size_bytes: 17990911801, params_string: '26B-A4B', quantization: { name: 'Q4_K_M', bits_per_weight: 4 }, loaded_instances: [{ id: 'x', config: { context_length: 4096 } }], max_context_length: 262144 },
        { type: 'llm', key: 'openai/gpt-oss-20b', loaded_instances: [], max_context_length: 131072 },
        { type: 'embedding', key: 'nomic-embed', loaded_instances: [] },
      ] } }
    }
    return { estado: 404 }
  })
  const o = await modelosLocales('ollama', undefined, undefined, red)
  assert.ok(!('error' in o))
  assert.match(o.texto, /no tiene ningún modelo.*ollama pull/)
  const l = await modelosLocales('lmstudio', undefined, undefined, red)
  assert.ok(!('error' in l))
  assert.deepEqual(l.modelos.map((m) => [m.id, m.contexto, m.contexto_cargado, m.contexto_maximo, m.cuantizacion]), [['google/gemma-4-26b-a4b', null, 4096, 262144, 'Q4_K_M'], ['openai/gpt-oss-20b', null, null, 131072, null]])
  assert.match(l.modelos[0]!.aviso!, /4 096.*25 000/)
  assert.equal(l.modelos[1]!.aviso, null)
  pideClave = true
  const sin = await modelosLocales('lmstudio', undefined, undefined, red)
  assert.ok(!('error' in sin))
  assert.match(sin.texto, /pide clave/)
  const con = await modelosLocales('lmstudio', BUENA, undefined, red)
  assert.ok(!('error' in con) && con.modelos.length === 2)
  assert.ok('error' in (await modelosLocales('deepseek', BUENA, undefined, red)))
})

// ---------------------------------------------------------------- cuentas

test('guardar una cuenta: se comprueba antes, la clave va cifrada aparte y no está en claro en ningún fichero ni registro', async (t) => {
  const { red, pedidos } = await pega(t, conClave(() => ({ estado: 200, cuerpo: { is_available: true, balance_infos: [] } })))
  const dir = carpeta(t)
  const c = new Cuentas(dir, CIFRADOR, red)
  const { r, registro } = await loQueSeRegistra(() => c.guardarCuenta({ nombre: 'DeepSeek de casa', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA }))
  assert.ok(!('error' in r), JSON.stringify(r))
  assert.equal(pedidos.length, 1, 'se comprueba una vez antes de guardar')
  assert.match(r.cuenta.id, /^cta_[0-9a-f]{8}$/)
  assert.deepEqual({ ...r.cuenta, id: 'x' }, { id: 'x', nombre: 'DeepSeek de casa', tipo: 'proveedor', proveedor: 'deepseek', modelo: 'deepseek-flash', para_lanzar: true, comprobada: true })
  const j = JSON.parse(readFileSync(join(dir, 'cuentas.json'), 'utf8'))
  assert.deepEqual(j.cuentas, [{ id: r.cuenta.id, nombre: 'DeepSeek de casa', tipo: 'proveedor', proveedor: 'deepseek', modelo: 'deepseek-flash', comprobada: true }])
  assert.ok(existsSync(join(dir, 'claves', `${r.cuenta.id}.bin`)))
  assert.ok(!todoElDisco(dir).includes(BUENA), 'la clave está en claro en el disco')
  assert.ok(!registro.includes(BUENA) && !JSON.stringify(r).includes(BUENA), 'la clave sale en un registro o en la respuesta')
  // Para el motor: la URL de la lista y la clave descifrada.
  const m = c.paraElMotor(r.cuenta.id)
  assert.ok(m && !('error' in m))
  assert.deepEqual(m.proveedor, { id: 'deepseek', protocolo: 'anthropic', url: 'https://api.deepseek.com/anthropic', modelo: 'deepseek-flash', contexto: 1000000, imagenes: true, precio_usd_mtok: { entrada: 0.3, salida: 1.2, cache_leida: 0.006 }, cabecera: 'bearer' })
  assert.equal(m.clave, BUENA)
  // El lanzador de hoy (Claude Code) no la lanza: es del motor.
  const l = c.paraLanzar(r.cuenta.id)
  assert.ok('error' in l)
  assert.match(l.texto, /motor de TALOS/)
  // Borrar quita también su clave.
  assert.equal(c.sePuedeBorrar(r.cuenta.id), true)
  assert.equal(c.borrar(r.cuenta.id), true)
  assert.ok(!existsSync(join(dir, 'claves', `${r.cuenta.id}.bin`)))
  assert.deepEqual(c.listar().map((x) => x.id), ['suscripcion'])
})

test('no se guarda: clave rechazada, proveedor sin contestar, o equipo sin almacén seguro', async (t) => {
  let caido = false
  const { red } = await pega(t, conClave(() => (caido ? { estado: 503 } : { estado: 200, cuerpo: MODELOS })))
  const dir = carpeta(t)
  const c = new Cuentas(dir, CIFRADOR, red)
  const mala = await c.guardarCuenta({ nombre: 'Mala', proveedor: 'openai', modelo: 'modelo-uno', clave: MALA })
  assert.ok('error' in mala)
  assert.equal(mala.codigo, 'no_vale')
  assert.ok(!mala.error.includes(MALA))
  caido = true
  const sinContestar = await c.guardarCuenta({ nombre: 'Caída', proveedor: 'openai', modelo: 'modelo-uno', clave: BUENA })
  assert.ok('error' in sinContestar && sinContestar.codigo === 'no_vale')
  assert.match(sinContestar.error, /No se guarda sin comprobar/)
  assert.ok(!existsSync(join(dir, 'cuentas.json')) && !existsSync(join(dir, 'claves')))
  const sinAlmacen = new Cuentas(dir, SIN_ALMACEN, red)
  const s = await sinAlmacen.guardarCuenta({ nombre: 'X', proveedor: 'openai', modelo: 'modelo-uno', clave: BUENA })
  assert.ok('error' in s && s.codigo === 'sin_almacen')
  assert.match(s.error, /almacén seguro/)
  const opMal = await c.guardarCuenta({ nombre: 'X', proveedor: 'qwen', modelo: 'qwen3.7-max', clave: BUENA, opciones: { acceso: 'singapur' } })
  assert.ok('error' in opMal && opMal.codigo === 'mensaje_no_valido')
  assert.ok(!existsSync(join(dir, 'cuentas.json')))
})

test('sin llamada para comprobar, se guarda marcada «sin comprobar»; y un modelo del equipo, sin clave y sin almacén', async (t) => {
  const { red } = await pega(t, (p) => (p.ruta === '/api/version' ? { estado: 200, cuerpo: { version: '0.20.3' } } : undefined))
  const dir = carpeta(t)
  const c = new Cuentas(dir, CIFRADOR, red)
  const q = await c.guardarCuenta({ nombre: 'Qwen', proveedor: 'qwen', modelo: 'qwen3.7-max', clave: BUENA, opciones: { acceso: 'tokio', espacio: 'ws9' } })
  assert.ok(!('error' in q))
  assert.equal(q.cuenta.comprobada, false)
  assert.equal(q.comprobacion.motivo, 'sin_llamada')
  const m = c.paraElMotor(q.cuenta.id)
  assert.ok(m && !('error' in m))
  assert.equal(m.proveedor.url, 'https://ws9.ap-northeast-1.maas.aliyuncs.com/apps/anthropic')
  const local = new Cuentas(dir, SIN_ALMACEN, red)
  const o = await local.guardarCuenta({ nombre: 'Ollama', proveedor: 'ollama', modelo: 'qwen3.5:4b' })
  assert.ok(!('error' in o), JSON.stringify(o))
  assert.equal(o.cuenta.comprobada, true)
  const mo = local.paraElMotor(o.cuenta.id)
  assert.ok(mo && !('error' in mo))
  assert.deepEqual([mo.proveedor.url, mo.clave, mo.proveedor.cabecera], ['http://localhost:11434', null, 'ninguna'])
  assert.deepEqual(local.listar().map((x) => [x.tipo, x.proveedor, x.para_lanzar]), [['suscripcion', null, false], ['proveedor', 'qwen', true], ['proveedor', 'ollama', true]])
})

test('cuentas.json de antes: la clave de API se lee como Anthropic, la suscripción no se ofrece para lanzar, y lo que no se entiende se conserva', async (t) => {
  const { red } = await pega(t, conClave(() => ({ estado: 200, cuerpo: MODELOS })))
  const dir = carpeta(t)
  const vieja = { id: 'api_0011aabb', nombre: 'La de antes', tipo: 'clave_api' }
  const rara = { id: 'cta_99999999', nombre: 'De una versión nueva', tipo: 'proveedor', proveedor: 'uno_que_aun_no_existe', modelo: 'm', comprobada: true }
  const otroTipo = { id: 'otro', nombre: 'Otra cosa', tipo: 'equipo_remoto', campo_nuevo: 1 }
  const sinComprobada = { id: 'cta_88888888', nombre: 'A medias', tipo: 'proveedor', proveedor: 'ollama', modelo: 'x' }
  writeFileSync(join(dir, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', algo_mas: true, cuentas: [vieja, rara, otroTipo, sinComprobada] }))
  const c = new Cuentas(dir, CIFRADOR, red)
  const l: CuentaDeLista[] = c.listar()
  assert.deepEqual(l.map((x) => [x.id, x.tipo, x.proveedor, x.para_lanzar]), [
    ['suscripcion', 'suscripcion', null, false], ['api_0011aabb', 'clave_api', 'anthropic', true],
    ['cta_99999999', 'proveedor', 'uno_que_aun_no_existe', false], ['cta_88888888', 'proveedor', 'ollama', false],
  ])
  assert.match(l[0]!.nota!, /Usar TALOS desde tu agente/)
  const g = await c.guardarCuenta({ nombre: 'Nueva', proveedor: 'openai', modelo: 'modelo-uno', clave: BUENA })
  assert.ok(!('error' in g))
  const j = JSON.parse(readFileSync(join(dir, 'cuentas.json'), 'utf8'))
  assert.equal(j.algo_mas, true)
  assert.deepEqual(j.cuentas.slice(0, 4), [vieja, rara, otroTipo, sinComprobada])
  assert.equal(c.sePuedeBorrar('suscripcion'), false)
  assert.equal(c.sePuedeBorrar('otro'), false, 'otro tipo de cuenta ni se enseña ni se borra desde la página')
})

test('H8: ninguna clave cifrada se queda sin su cuenta: si falla al guardar o si no se puede quitar al borrar', async (t) => {
  const { red } = await pega(t, conClave(() => ({ estado: 200, cuerpo: { is_available: true, balance_infos: [] } })))
  const raiz = carpeta(t)
  const dir = join(raiz, 'datos')
  mkdirSync(dir)
  const claves = join(dir, 'claves')
  const c = new Cuentas(dir, CIFRADOR, red)
  const guardar = (nombre: string) => c.guardarCuenta({ nombre, proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })
  const g = await guardar('Uno')
  assert.ok(!('error' in g))
  const id = g.cuenta.id
  // El disco se llena al escribir la clave: queda un trozo en el fichero y la escritura falla.
  const deVerdad = fs.writeFileSync
  const lleno = ((ruta: string, datos: Buffer, o: object) => {
    if (!String(ruta).endsWith('.bin')) return deVerdad(ruta, datos, o)
    deVerdad(ruta, datos.subarray(0, 4), o)
    throw Object.assign(new Error('ENOSPC: no space left on device, write'), { code: 'ENOSPC' })
  }) as typeof fs.writeFileSync
  for (const f of [() => guardar('Dos'), async () => c.guardarClave('Tres', BUENA)]) {
    fs.writeFileSync = lleno
    syncBuiltinESMExports()
    try {
      await assert.rejects(f, /ENOSPC/)
    } finally {
      fs.writeFileSync = deVerdad
      syncBuiltinESMExports()
    }
    assert.deepEqual(readdirSync(claves), [`${id}.bin`])
  }
  // Borrar sin poder quitar la clave: se dice y la cuenta sigue en la lista, no se queda la clave escondida.
  if (process.getuid?.() !== 0) {
    chmodSync(claves, 0o500)
    const r = c.borrar(id)
    chmodSync(claves, 0o700)
    assert.ok(typeof r === 'object', JSON.stringify(r))
    assert.match(r.error, /no se ha podido quitar su clave/)
    assert.ok(c.listar().some((x) => x.id === id && x.para_lanzar))
  }
})

test('K8-1: arrancar no borra ninguna clave: apartar un cuentas.json roto, añadir otra cuenta y reponer el de antes las deja todas', async (t) => {
  const { red } = await pega(t, conClave(() => ({ estado: 200, cuerpo: { is_available: true, balance_infos: [] } })))
  const raiz = carpeta(t)
  const dir = join(raiz, 'datos')
  mkdirSync(dir)
  const ruta = join(dir, 'cuentas.json')
  const c = new Cuentas(dir, CIFRADOR, red)
  const guardar = async (nombre: string) => {
    const g = await c.guardarCuenta({ nombre, proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })
    assert.ok(!('error' in g))
    return g.cuenta.id
  }
  const arrancar = async () => {
    const lz = new Lanzador({
      datos: dir, home: raiz, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
      aparte: { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))], env: {} },
      talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: {}, motor: () => null, cifrador: CIFRADOR, red,
    })
    await lz.arrancar()
    await lz.cerrarTodo()
  }
  const antes = [await guardar('Una'), await guardar('Dos')]
  const entero = readFileSync(ruta, 'utf8')
  writeFileSync(ruta, entero.slice(0, 50))
  await arrancar()
  // Lo que aconseja la aplicación: apartarlo. Y la persona sigue con otra cuenta.
  rmSync(ruta)
  await arrancar()
  const tercera = await guardar('Tres')
  await arrancar()
  assert.deepEqual(readdirSync(join(dir, 'claves')).sort(), [...antes, tercera].map((id) => `${id}.bin`).sort())
  writeFileSync(ruta, entero)
  await arrancar()
  for (const id of antes) assert.ok(c.listar().some((x) => x.id === id && x.para_lanzar), `la cuenta ${id} vuelve sin su clave`)
})

test('K8-6: un servidor con decenas de miles de modelos no para la aplicación: se miran hasta tener 300 que valgan', async (t) => {
  const larga = `sk-${'a1b2c3d4'.repeat(20)}`
  const data = [{ id: 'con espacio' }, { id: 'm-0' }, { id: 'm-0' }, ...Array.from({ length: 60_000 }, (_, i) => ({ id: `m-${i}` }))]
  const { red } = await pega(t, () => ({ estado: 200, cuerpo: { data } }))
  const t0 = performance.now()
  const r = await comprobarCuenta('openai', larga, {}, red)
  const ms = performance.now() - t0
  assert.ok('vale' in r && r.vale === true, JSON.stringify(r).slice(0, 200))
  assert.deepEqual(r.modelos, Array.from({ length: 300 }, (_, i) => `m-${i}`))
  assert.ok(ms < 1500, `ha tardado ${Math.round(ms)} ms`)
})

/** Un lanzador con el motor, como la aplicación, sobre `datos`. */
function conMotor(t: TestContext, raiz: string, red: Red): (m: object) => ReturnType<Lanzador['pedir']> {
  const lz = new Lanzador({
    datos: join(raiz, 'datos'), home: raiz, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
    aparte: { orden: process.execPath, args: [], env: {} }, talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: {}, motor: () => null, cifrador: CIFRADOR, red,
  })
  t.after(() => lz.cerrarTodo())
  return (m) => lz.pedir({ id: 'p1', ...m })
}

test('H3: cuentas.json roto o ilegible: pedir la lista lo dice (no «ninguna»), en los dos idiomas, sin tocar el fichero', async (t) => {
  const { red } = await pega(t, conClave(() => ({ estado: 200, cuerpo: { is_available: true, balance_infos: [] } })))
  const raiz = carpeta(t)
  t.after(() => ponerIdioma('es'))
  const pedir = conMotor(t, raiz, red)
  const vacia = await pedir({ tipo: 'cuentas.listar' })
  assert.deepEqual(vacia.ok && vacia.dato, [], 'sin fichero, ninguna')
  assert.ok((await pedir({ tipo: 'cuenta.guardar', nombre: 'Uno', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })).ok)
  const ruta = join(raiz, 'datos', 'cuentas.json')
  const entero = readFileSync(ruta, 'utf8')
  const cortado = entero.slice(0, entero.length >> 1)
  writeFileSync(ruta, cortado)
  for (const [i, dice] of [['es', /cuentas\.json tiene un error/], ['en', /cuentas\.json has an error/]] as const) {
    ponerIdioma(i)
    const r = await pedir({ tipo: 'cuentas.listar' })
    assert.ok(!r.ok, JSON.stringify(r))
    assert.match(r.error.texto, dice)
  }
  assert.equal(readFileSync(ruta, 'utf8'), cortado)
  if (process.getuid?.() !== 0) {
    writeFileSync(ruta, entero)
    chmodSync(ruta, 0)
    assert.equal((await pedir({ tipo: 'cuentas.listar' })).ok, false, 'sin permiso de lectura')
    chmodSync(ruta, 0o600)
  }
  writeFileSync(ruta, entero)
  const bien = await pedir({ tipo: 'cuentas.listar' })
  assert.equal(bien.ok && (bien.dato as unknown[]).length, 1)
})

test('H4: una cuenta sin su clave, o de un proveedor que ya no está, se lista con su motivo, no se puede lanzar y se borra con su clave', async (t) => {
  const { red } = await pega(t, conClave(() => ({ estado: 200, cuerpo: { is_available: true, balance_infos: [] } })))
  const raiz = carpeta(t)
  const pedir = conMotor(t, raiz, red)
  const guardar = async (nombre: string) => {
    const r = await pedir({ tipo: 'cuenta.guardar', nombre, proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })
    assert.ok(r.ok, JSON.stringify(r))
    return (r.dato as { cuenta: { id: string } }).cuenta.id
  }
  const [sinClave, retirada, buena] = [await guardar('Sin clave'), await guardar('Retirada'), await guardar('Buena')]
  const ruta = join(raiz, 'datos', 'cuentas.json')
  const bin = (id: string) => join(raiz, 'datos', 'claves', `${id}.bin`)
  rmSync(bin(sinClave))
  const j = JSON.parse(readFileSync(ruta, 'utf8')) as { cuentas: { id: string; proveedor: string }[] }
  j.cuentas.find((c) => c.id === retirada)!.proveedor = 'retirado'
  writeFileSync(ruta, JSON.stringify(j))
  const listar = async () => {
    const r = await pedir({ tipo: 'cuentas.listar' })
    assert.ok(r.ok)
    return r.dato as CuentaDeLista[]
  }
  const l = await listar()
  assert.deepEqual(l.map((c) => [c.id, c.para_lanzar]).sort(), [[sinClave, false], [retirada, false], [buena, true]].sort())
  assert.match(l.find((c) => c.id === sinClave)!.nota!, /no está su clave/)
  assert.match(l.find((c) => c.id === retirada)!.nota!, /no conoce el proveedor «retirado»/)
  assert.equal(l.find((c) => c.id === buena)!.nota, undefined)
  // Al mirarla para lanzar, dice lo mismo: no «esa cuenta no existe».
  for (const id of [sinClave, retirada]) {
    const e = await pedir({ tipo: 'cuenta.estado', cuenta: id })
    assert.ok(e.ok, JSON.stringify(e))
  }
  assert.ok(existsSync(bin(retirada)))
  for (const id of [sinClave, retirada]) {
    const r = await pedir({ tipo: 'cuenta.borrar', cuenta: id })
    assert.ok(r.ok, JSON.stringify(r))
    assert.ok(!existsSync(bin(id)), 'la clave cifrada se quita')
  }
  assert.deepEqual((await listar()).map((c) => c.id), [buena])
  assert.ok(existsSync(bin(buena)))
})

test('una clave de API de antes sin su clave en el disco: el motor la pide (sin_sesion) en los dos idiomas, sin mirar el texto', (t) => {
  const dir = carpeta(t)
  writeFileSync(join(dir, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [{ id: 'api_0011aabb', nombre: 'La de antes', tipo: 'clave_api' }] }))
  const c = new Cuentas(dir, CIFRADOR, async () => { throw new Error('sin red') })
  t.after(() => ponerIdioma('es'))
  for (const i of ['es', 'en'] as const) {
    ponerIdioma(i)
    const m = c.paraElMotor('api_0011aabb')
    assert.ok(m && 'error' in m, JSON.stringify(m))
    assert.equal(m.codigo, 'sin_sesion', `${i}: ${m.error}`)
  }
})

// ---------------------------------------------------------------- la puerta y el lanzador

test('la puerta: forma de los mensajes nuevos, y la de antes de cuenta.guardar sigue valiendo', () => {
  const v = (m: object) => validarPeticion({ id: 'a', ...m })
  assert.ok(v({ tipo: 'proveedores.listar' }).ok)
  assert.ok(!v({ tipo: 'proveedores.listar', x: 1 }).ok)
  assert.ok(v({ tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: BUENA }).ok)
  assert.ok(v({ tipo: 'cuenta.comprobar', proveedor: 'zai', clave: 'abc123.defGHI456' }).ok, 'las claves de Z.ai llevan punto')
  assert.ok(v({ tipo: 'cuenta.comprobar', proveedor: 'qwen', clave: BUENA, opciones: { acceso: 'singapur', espacio: 'ws1' } }).ok)
  const malos: object[] = [
    { tipo: 'cuenta.comprobar' },
    { tipo: 'cuenta.comprobar', proveedor: 'DeepSeek' },
    { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: `${BUENA}\r\nX-Otra: 1` },
    { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: 'corta' },
    { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: 'con espacio dentro' },
    { tipo: 'cuenta.comprobar', proveedor: 'deepseek', url: 'https://otro' },
    { tipo: 'cuenta.comprobar', proveedor: 'compatible', opciones: { url: 'https://x', protocolo: 'grpc' } },
    { tipo: 'cuenta.comprobar', proveedor: 'compatible', opciones: { url: 'https://x', cabeceras: {} } },
    { tipo: 'cuenta.comprobar', proveedor: 'compatible', opciones: { url: 'https://x y' } },
    { tipo: 'modelos.locales', proveedor: 'deepseek' },
    { tipo: 'cuenta.guardar', nombre: 'x', proveedor: 'deepseek', clave: BUENA },
    { tipo: 'cuenta.guardar', nombre: 'x', proveedor: 'deepseek', modelo: 'mal modelo', clave: BUENA },
    { tipo: 'cuenta.guardar', nombre: 'x', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA, motor: 'claude_code' },
    { tipo: 'cuenta.guardar', nombre: 'x', proveedor: 'deepseek', modelo: 'deepseek-flash', clave_api: BUENA },
  ]
  for (const m of malos) {
    const r = v(m)
    assert.ok(!r.ok && r.codigo === 'mensaje_no_valido', JSON.stringify(m))
  }
  assert.ok(v({ tipo: 'modelos.locales', proveedor: 'ollama' }).ok)
  assert.ok(v({ tipo: 'modelos.locales', proveedor: 'lmstudio', opciones: { url: 'http://localhost:1235' } }).ok)
  assert.ok(v({ tipo: 'cuenta.guardar', nombre: 'Local', proveedor: 'ollama', modelo: 'qwen3.5:4b' }).ok)
  assert.ok(v({ tipo: 'cuenta.guardar', nombre: 'OR', proveedor: 'openrouter', modelo: '~anthropic/claude-sonnet-latest', clave: BUENA }).ok)
  assert.ok(v({ tipo: 'cuenta.guardar', nombre: 'Antes', clave_api: 'clave-de-pega-0123456789' }).ok)
})

test('por el lanzador: listar, comprobar, guardar, listar cuentas, borrar y modelos del equipo, sin que la clave vuelva', async (t) => {
  const { red } = await pega(t, (p) => {
    if (p.ruta === '/api/tags') return { estado: 200, cuerpo: { models: [{ name: 'qwen3.5:4b', details: {} }] } }
    if (p.ruta === '/api/ps') return { estado: 200, cuerpo: { models: [] } }
    return conClave(() => ({ estado: 200, cuerpo: { data: { available_balance: 3 } } }))(p)
  })
  const raiz = carpeta(t)
  const lz = new Lanzador({
    datos: join(raiz, 'datos'), home: raiz, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
    aparte: { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))], env: {} },
    talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: {}, cifrador: CIFRADOR, red,
  })
  t.after(() => lz.cerrarTodo())
  const pedir = (m: object) => lz.pedir({ id: 'p1', ...m })
  const { r: respuestas, registro } = await loQueSeRegistra(async () => {
    const lista = await pedir({ tipo: 'proveedores.listar' })
    const bien = await pedir({ tipo: 'cuenta.comprobar', proveedor: 'kimi', clave: BUENA })
    const mal = await pedir({ tipo: 'cuenta.comprobar', proveedor: 'kimi', clave: MALA })
    const noGuarda = await pedir({ tipo: 'cuenta.guardar', nombre: 'Kimi', proveedor: 'kimi', modelo: 'kimi-k3', clave: MALA })
    const guarda = await pedir({ tipo: 'cuenta.guardar', nombre: 'Kimi', proveedor: 'kimi', modelo: 'kimi-k3', clave: BUENA })
    const cuentas = await pedir({ tipo: 'cuentas.listar' })
    const opMal = await pedir({ tipo: 'cuenta.comprobar', proveedor: 'minimax', clave: BUENA })
    const locales = await pedir({ tipo: 'modelos.locales', proveedor: 'ollama' })
    return { lista, bien, mal, noGuarda, guarda, cuentas, opMal, locales }
  })
  const { lista, bien, mal, noGuarda, guarda, cuentas, opMal, locales } = respuestas
  assert.ok(lista.ok && (lista.dato as unknown[]).length === 14)
  assert.ok(bien.ok && (bien.dato as { vale: boolean }).vale === true)
  assert.ok(mal.ok && (mal.dato as { vale: boolean }).vale === false)
  assert.ok(!noGuarda.ok && noGuarda.error.codigo === 'clave_no_vale')
  assert.ok(guarda.ok)
  if (!guarda.ok || !cuentas.ok) return
  const id = (guarda.dato as { cuenta: { id: string } }).cuenta.id
  assert.deepEqual((cuentas.dato as CuentaDeLista[]).map((c) => [c.id, c.para_lanzar]), [['suscripcion', false], [id, true]])
  assert.ok(!opMal.ok && opMal.error.codigo === 'mensaje_no_valido')
  assert.ok(locales.ok && (locales.dato as { modelos: unknown[] }).modelos.length === 1)
  assert.ok(!JSON.stringify(respuestas).includes(BUENA) && !JSON.stringify(respuestas).includes(MALA), 'la clave vuelve a la página')
  assert.ok(!registro.includes(BUENA) && !registro.includes(MALA), 'la clave sale en el registro')
  assert.ok(!todoElDisco(join(raiz, 'datos')).includes(BUENA))
  // La cuenta de un proveedor se borra igual que la de clave; la suscripción, no.
  assert.ok((await pedir({ tipo: 'cuenta.borrar', cuenta: id })).ok)
  const r = await pedir({ tipo: 'cuenta.borrar', cuenta: 'suscripcion' })
  assert.ok(!r.ok && r.error.codigo === 'no_existe')
  // Sin almacén seguro: código propio, nada escrito.
  const sin = new Lanzador({
    datos: join(raiz, 'datos2'), home: raiz, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
    aparte: { orden: process.execPath, args: [], env: {} }, talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: {}, cifrador: SIN_ALMACEN, red,
  })
  t.after(() => sin.cerrarTodo())
  const s = await sin.pedir({ id: 'p2', tipo: 'cuenta.guardar', nombre: 'Kimi', proveedor: 'kimi', modelo: 'kimi-k3', clave: BUENA })
  assert.ok(!s.ok && s.error.codigo === 'sin_almacen')
})
