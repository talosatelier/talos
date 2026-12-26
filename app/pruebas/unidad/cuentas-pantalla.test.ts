// Ajustes → Cuentas, lo que no es React (src/cuentas/): qué se manda al lanzador con lo escrito, cómo se leen sus
// respuestas, que los textos de cada proveedor en inglés son los de `proveedores.json` y que el inglés no se deja nada en
// español, y que la clave no sale en ningún texto, registro ni fichero. Con el lanzador de verdad y un proveedor de pega en
// el equipo (ninguna clave de verdad ni llamada fuera), en los dos idiomas.

import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { Peticion, ProveedorDeLista, PuenteAgentes } from '../../src/api/agentes.ts'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import { listarParaPagina, RE_ID_MODELO as RE_ID_MODELO_LANZADOR, redDeVerdad } from '../../electron/lanzador/proveedores.ts'
import LISTA from '../../electron/lanzador/proveedores.json' with { type: 'json' }
import {
  contextoCorto, DIRECCION_DE_SERIE, formularioDe, leerComprobacion, leerCuentas, leerGuardada, leerLocales, leerProveedores, lineaDeModelo, localChoice, modelosParaElegir, paraMandar, pedir,
  RE_CLAVE, RE_ESPACIO, RE_ID_MODELO, seComprueba, sinClave, pideEspacio, irACuentas, alPedirCuentas, tomarDestino, avisarCambioDeCuentas, alCambiarCuentas,
} from '../../src/cuentas/cuentas.ts'
import { avisoDeProveedor, datosDeProveedor, nombreDeAcceso, nombreDeProveedor, notaDeAcceso, notaDeModelo } from '../../src/cuentas/textos.ts'
import { CUENTAS as ES_CUENTAS } from '../../src/idioma/es/cuentas.ts'
import { CUENTAS as EN_CUENTAS } from '../../src/idioma/en/cuentas.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'

const BUENA = 'sk-buena-0123456789abcdefXYZ'
const MALA = 'sk-mala-9876543210zyxwvuQRS'
const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}
const SIN_ALMACEN: Cifrador = { disponible: () => false, cifrar: () => Buffer.alloc(0), descifrar: () => '' }

type Json = typeof LISTA.proveedores[number] & { aviso?: string; accesos?: { id: string; nombre: string; nota?: string }[]; modelos: { id: string; nota?: string }[] }
const JSON_PROVEEDORES = LISTA.proveedores as unknown as Json[]
const lista = (): ProveedorDeLista[] => leerProveedores(listarParaPagina())!
const de = (id: string): ProveedorDeLista => lista().find((p) => p.id === id)!

function carpeta(t: TestContext): string {
  const d = mkdtempSync(join(tmpdir(), 'cuentas-pantalla-'))
  t.after(() => rmSync(d, { recursive: true, force: true }))
  return d
}
const todoElDisco = (d: string): string => readdirSync(d, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => readFileSync(join(e.parentPath, e.name)).toString('latin1')).join('\n')

/** Todo lo que se escribe por consola mientras corre `f`. */
async function loQueSeRegistra<T>(f: () => Promise<T>): Promise<{ r: T; registro: string }> {
  const trozos: string[] = []
  const guardados = { log: console.log, error: console.error, warn: console.warn, info: console.info, debug: console.debug }
  for (const k of Object.keys(guardados) as (keyof typeof guardados)[]) console[k] = (...a: unknown[]) => trozos.push(a.map(String).join(' '))
  try {
    return { r: await f(), registro: trozos.join('\n') }
  } finally {
    Object.assign(console, guardados)
  }
}

/**
 * Un proveedor de pega que hace de todos (la red de la prueba le manda cada dirección como `/<host>/<path>`): con la clave
 * buena, DeepSeek da saldo y Ollama está en marcha con dos modelos; con otra, 401 con la clave en el cuerpo, a propósito.
 */
async function pega(t: TestContext, ollama = true) {
  const servidor: Server = createServer((req, res) => {
    const [, host = '', ...resto] = (req.url ?? '').split('/')
    const ruta = `/${resto.join('/')}`
    const clave = String(req.headers.authorization ?? '').replace(/^Bearer /, '')
    const json = (estado: number, cuerpo: unknown) => { res.writeHead(estado, { 'content-type': 'application/json' }); res.end(JSON.stringify(cuerpo)) }
    if (host.startsWith('localhost:11434')) {
      if (!ollama) { res.destroy(); return }
      if (ruta === '/api/version') return json(200, { version: '0.13.0' })
      if (ruta === '/api/tags') return json(200, { models: [{ name: 'qwen3:4b', size: 2_600_000_000, details: { parameter_size: '4.0B', quantization_level: 'Q4_K_M' } }, { name: 'gpt-oss:120b-cloud', remote_host: 'https://ollama.com:443', details: {} }] })
      if (ruta === '/api/ps') return json(200, { models: [] })
      if (ruta === '/api/show') return json(200, { model_info: { 'general.architecture': 'qwen3', 'qwen3.context_length': 40960 } })
      return json(404, {})
    }
    if (clave === BUENA && ruta.endsWith('/user/balance')) return json(200, { is_available: true, balance_infos: [{ currency: 'USD', total_balance: '12.50' }] })
    json(401, { error: { message: `Incorrect API key provided: ${clave}` } })
  })
  await new Promise<void>((ok) => servidor.listen(0, '127.0.0.1', ok))
  const puerto = (servidor.address() as AddressInfo).port
  t.after(() => new Promise<void>((ok) => { servidor.closeAllConnections(); servidor.close(() => ok()) }))
  return redDeVerdad((u) => new URL(`http://127.0.0.1:${puerto}/${u.host}${u.pathname}`))
}

/** El lanzador de verdad, con una carpeta de datos propia, como puente de la página (lo que hace el preload). */
async function lanzador(t: TestContext, cifrador: Cifrador = CIFRADOR, ollama = true) {
  const dir = carpeta(t)
  const red = await pega(t, ollama)
  const l = new Lanzador({
    datos: join(dir, 'datos'), home: dir, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
    aparte: { orden: process.execPath, args: [], env: {} }, talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: {}, cifrador, red,
  })
  t.after(() => l.cerrarTodo())
  const puente: PuenteAgentes = { pedir: (p: Peticion) => l.pedir(p), alEvento: () => () => {} } as unknown as PuenteAgentes
  return { puente, dir }
}

// ---------------------------------------------------------------- los textos de cada proveedor

test('en inglés, el nombre, los datos, el aviso, los accesos y las notas de cada proveedor son los de proveedores.json', (t) => {
  ponerIdioma('en')
  t.after(() => ponerIdioma('es'))
  for (const p of JSON_PROVEEDORES) {
    assert.equal(nombreDeProveedor(p), p.nombre, p.id)
    assert.equal(datosDeProveedor(p), p.datos, p.id)
    assert.equal(avisoDeProveedor(p), p.aviso ?? null, p.id)
    for (const a of p.accesos ?? []) {
      assert.equal(nombreDeAcceso(p, a), a.nombre, `${p.id}/${a.id}`)
      assert.equal(notaDeAcceso(p, a), a.nota ?? null, `${p.id}/${a.id}`)
    }
    for (const m of p.modelos) assert.equal(notaDeModelo(p, m), m.nota ?? null, `${p.id}/${m.id}`)
  }
})

test('el aviso de un proveedor vale para quien lo lea: no da por sabido cómo es su equipo', () => {
  for (const [k, v] of [...Object.entries(ES_CUENTAS), ...Object.entries(EN_CUENTAS)].filter(([k]) => /^proveedor\..*\.aviso$/.test(k))) {
    assert.doesNotMatch(String(v), /en este equipo|on this computer/, k)
  }
})

test('el diccionario no tiene textos de proveedores, accesos ni modelos que ya no están en la lista', () => {
  const ids = new Set(JSON_PROVEEDORES.flatMap((p) => [
    `proveedor.${p.id}.nombre`, `proveedor.${p.id}.datos`, `proveedor.${p.id}.tarjeta`, ...(p.aviso ? [`proveedor.${p.id}.aviso`] : []),
    ...(p.accesos ?? []).flatMap((a) => [`proveedor.${p.id}.acceso.${a.id}`, ...(a.nota ? [`proveedor.${p.id}.accesoNota.${a.id}`] : [])]),
    ...p.modelos.filter((m) => m.nota).map((m) => `proveedor.${p.id}.nota.${m.id}`),
  ]))
  const sobran = Object.keys(ES_CUENTAS).filter((k) => k.startsWith('proveedor.') && !ids.has(k))
  assert.deepEqual(sobran, [])
})

test('en inglés, los textos de la pantalla y de los proveedores no se dejan nada en español', () => {
  const marcas = /[«»¿¡ñÑáéíóúÁÉÍÓÚ]|\b(?:clave|cuenta|equipo|modelo|proveedor|sin verificar)\b/
  for (const [k, v] of Object.entries(EN_CUENTAS)) {
    for (const s of typeof v === 'string' ? [v] : Object.values(v as unknown as Record<string, string>)) assert.ok(!marcas.test(s.replace(/\{[a-z]+\}/gi, '')), `${k}: ${s}`)
  }
  ponerIdioma('en')
  try {
    assert.equal(datosDeProveedor(de('deepseek')), 'Stored in China. Whether it trains on API data: not verified.')
    assert.equal(nombreDeAcceso(de('qwen'), { id: 'francfort', nombre: 'x' }), 'Pay-as-you-go — Frankfurt')
    // Un proveedor que el diccionario no conoce (lista más nueva que la ventana) se dice con el texto de la lista.
    assert.equal(nombreDeProveedor({ id: 'nuevo', nombre: 'Nuevo' }), 'Nuevo')
  } finally {
    ponerIdioma('es')
  }
})

test('las direcciones de serie y las formas que mira la página son las del lanzador', () => {
  for (const id of ['ollama', 'lmstudio']) assert.equal(DIRECCION_DE_SERIE[id], JSON_PROVEEDORES.find((p) => p.id === id)!.url, id)
  const fuente = (f: string, nombre: string) => readFileSync(fileURLToPath(new URL(`../../electron/lanzador/${f}`, import.meta.url)), 'utf8').match(new RegExp(`const ${nombre} = (/.+/[a-z]*)\\n`))![1]
  assert.equal(String(RE_CLAVE), fuente('validar.ts', 'RE_CLAVE'))
  assert.equal(String(RE_ESPACIO), fuente('proveedores.ts', 'RE_ESPACIO'))
  assert.equal(String(RE_ID_MODELO), String(RE_ID_MODELO_LANZADOR))
})

// ---------------------------------------------------------------- qué se manda

test('DeepSeek: la clave se manda sin espacios alrededor; corta, con espacios dentro o vacía, se dice en su campo y no se manda', () => {
  const p = de('deepseek')
  const f = { ...formularioDe(p), clave: `  ${BUENA}\n` }
  assert.deepEqual(paraMandar(p, f, false), { ok: true, nombre: 'DeepSeek', modelo: 'deepseek-flash', clave: BUENA })
  for (const mala of ['', 'corta', 'con espacio dentro 123']) {
    const r = paraMandar(p, { ...f, clave: mala }, false)
    assert.equal(r.ok, false, mala)
    assert.ok(!r.ok && r.mal.clave, mala)
  }
  assert.ok(seComprueba(p, f))
})

test('Qwen: el espacio de trabajo solo lo piden los accesos de pago por uso, y sin él no se manda', () => {
  const p = de('qwen')
  const f = { ...formularioDe(p), clave: BUENA, acceso: 'singapur' }
  assert.ok(pideEspacio(p, f))
  const sin = paraMandar(p, f, false)
  assert.ok(!sin.ok && sin.mal.espacio)
  assert.deepEqual(paraMandar(p, { ...f, espacio: 'ws-123abc' }, false), { ok: true, nombre: f.nombre, modelo: f.modelo, clave: BUENA, opciones: { acceso: 'singapur', espacio: 'ws-123abc' } })
  const plan = { ...f, acceso: 'token_plan', espacio: 'no-se-manda' }
  assert.ok(!pideEspacio(p, plan))
  assert.deepEqual(paraMandar(p, plan, false), { ok: true, nombre: f.nombre, modelo: f.modelo, clave: BUENA, opciones: { acceso: 'token_plan' } })
  assert.ok(!seComprueba(p, plan), 'Qwen no tiene llamada para comprobar la clave')
})

test('Ollama: sin clave; la dirección de serie no se manda y otra sí; LM Studio solo manda la clave si se escribe', () => {
  const o = de('ollama')
  assert.deepEqual(paraMandar(o, formularioDe(o), false), { ok: true, nombre: 'Ollama', modelo: '' })
  assert.deepEqual(paraMandar(o, { ...formularioDe(o), url: 'http://127.0.0.1:11500' }, false), { ok: true, nombre: 'Ollama', modelo: '', opciones: { url: 'http://127.0.0.1:11500' } })
  const l = de('lmstudio')
  assert.deepEqual(paraMandar(l, formularioDe(l), false), { ok: true, nombre: 'LM Studio', modelo: '' })
  assert.deepEqual(paraMandar(l, { ...formularioDe(l), clave: BUENA }, false), { ok: true, nombre: 'LM Studio', modelo: '', clave: BUENA })
})

test('otro servidor: pide dirección y API; al guardar, nombre y modelo con la forma que acepta el lanzador', () => {
  const p = de('compatible')
  const f = formularioDe(p)
  const sin = paraMandar(p, f, false)
  assert.ok(!sin.ok && sin.mal.url)
  const bien = { ...f, url: 'https://llm.ejemplo.org', protocolo: 'anthropic' as const }
  assert.deepEqual(paraMandar(p, bien, false), { ok: true, nombre: f.nombre, modelo: '', opciones: { url: 'https://llm.ejemplo.org', protocolo: 'anthropic' } })
  const g = paraMandar(p, { ...bien, nombre: ' ', modelo: 'con;otra cosa' }, true)
  assert.ok(!g.ok && g.mal.nombre && g.mal.modelo)
  assert.ok(paraMandar(p, { ...bien, nombre: 'Mi servidor', modelo: 'qwen3-coder:30b' }, true).ok)
  assert.ok(!paraMandar(p, { ...bien, nombre: 'x'.repeat(61), modelo: 'm' }, true).ok)
})

// ---------------------------------------------------------------- cómo se lee y cómo se dice

test('lo que contesta el lanzador se lee con cuidado: lo mal formado no pasa', () => {
  assert.equal(leerProveedores({}), null)
  assert.equal(leerProveedores([{ id: 'x' }])!.length, 0)
  assert.equal(lista().length, JSON_PROVEEDORES.length)
  assert.equal(leerCuentas('no'), null)
  assert.deepEqual(leerCuentas([{ id: 'a', nombre: 'A', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen3:4b', para_lanzar: true, comprobada: null }, { id: 'b' }]),
    [{ id: 'a', nombre: 'A', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen3:4b', para_lanzar: true, comprobada: null }])
  assert.equal(leerComprobacion({ vale: 'si', texto: 'x' }), null)
  assert.deepEqual(leerComprobacion({ vale: null, motivo: 'sin_llamada', texto: 't', otra: 1 }), { vale: null, motivo: 'sin_llamada', texto: 't' })
  assert.equal(leerLocales({ en_marcha: true, texto: 'x' }), null)
  assert.equal(leerGuardada({ cuenta: { id: 'x' } }), null)
})

test('contexto, precio y modelos para elegir', () => {
  assert.equal(contextoCorto(1_000_000), '1 M')
  assert.equal(contextoCorto(128_000), '128k')
  assert.equal(contextoCorto(4096), '4096')
  const ds = de('deepseek')
  assert.match(lineaDeModelo(ds.modelos[0]!), /^deepseek-flash · 1 M de contexto · .+USD/)
  // Sin modelos en la lista: los que dio «Comprobar», sin los que no tienen forma de modelo.
  assert.deepEqual(modelosParaElegir(de('compatible'), ['bueno-1', 'con;otra cosa', `con-la-${BUENA}`]).map((m) => m.id), ['bueno-1', `con-la-${BUENA}`])
})

test('«Add with Ollama» for a model that is not downloaded: it stays asked for and is said to be missing; no other is chosen in its place', () => {
  const here = [{ id: 'qwen:cloud', en_equipo: false }, { id: 'qwen3:4b', en_equipo: true }]
  const bolt = 'nemotron-3.5-bolt:e2b'
  assert.deepEqual(localChoice(bolt, bolt, here), { model: bolt, missing: true })
  assert.deepEqual(localChoice(bolt, bolt, []), { model: bolt, missing: true })
  // Downloaded and looked at again.
  assert.deepEqual(localChoice(bolt, bolt, [...here, { id: bolt, en_equipo: true }]), { model: bolt, missing: false })
  // The person picks another one.
  assert.deepEqual(localChoice('qwen3:4b', bolt, here), { model: 'qwen3:4b', missing: false })
  // With none asked for, as always: the first one on this computer.
  assert.deepEqual(localChoice('', undefined, here), { model: 'qwen3:4b', missing: false })
  assert.deepEqual(localChoice('gone', undefined, here.slice(0, 1)), { model: 'qwen:cloud', missing: false })
  assert.deepEqual(localChoice('gone', undefined, []), { model: '', missing: false })
})

test('the search of Settings finds the accounts by what people run at home, in both languages', () => {
  for (const words of [ES_CUENTAS['cuentas.palabras'], EN_CUENTAS['cuentas.palabras']]) for (const w of ['nvidia', 'nemotron', 'vllm', 'llama.cpp']) assert.ok(words.includes(w), `${w}: ${words}`)
})

test('sinClave quita la clave de un texto aunque salga varias veces', () => {
  assert.equal(sinClave(`a ${BUENA} b ${BUENA}`, ` ${BUENA} `), 'a ••• b •••')
  assert.equal(sinClave('nada', ''), 'nada')
})

test('ir a Cuentas desde la columna: el destino se toma una vez; un cambio de cuentas avisa con la nueva', () => {
  let veces = 0
  const dejar = alPedirCuentas(() => veces++)
  irACuentas('modelos')
  assert.equal(veces, 1)
  assert.equal(tomarDestino(), 'modelos')
  assert.equal(tomarDestino(), null)
  dejar()
  irACuentas('elegir')
  assert.equal(veces, 1)
  tomarDestino()
  const vistas: (string | null)[] = []
  const dejar2 = alCambiarCuentas((n) => vistas.push(n))
  avisarCambioDeCuentas('cu_1')
  avisarCambioDeCuentas(null)
  dejar2()
  avisarCambioDeCuentas('cu_2')
  assert.deepEqual(vistas, ['cu_1', null])
})

// ---------------------------------------------------------------- con el lanzador de verdad

test('pedir no lanza ni apunta el mensaje: si el puente falla con la clave en el error, ni el texto ni el registro la llevan', async () => {
  const puente = { pedir: () => { throw new Error(`fallo con ${BUENA}`) }, alEvento: () => () => {} } as unknown as PuenteAgentes
  const { r, registro } = await loQueSeRegistra(() => pedir(puente, { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: BUENA }, leerComprobacion))
  assert.equal(r.ok, false)
  assert.ok(!JSON.stringify(r).includes(BUENA))
  assert.ok(!registro.includes(BUENA))
  const lento = { pedir: () => new Promise(() => {}), alEvento: () => () => {} } as unknown as PuenteAgentes
  const r2 = await pedir(lento, { tipo: 'proveedores.listar' }, leerProveedores, 50)
  assert.deepEqual(r2.ok ? null : r2.codigo, 'no_contesta')
})

test('lo que se hizo pero se contestó fuera de plazo se sabe igual (una vez); un fallo que llega tarde, no', async () => {
  const cuenta = { id: 'cta_1', nombre: 'Lenta', tipo: 'proveedor', proveedor: 'deepseek', modelo: 'm', para_lanzar: true, comprobada: true }
  const que = { ok: true, dato: { cuenta, comprobacion: null } } as Record<string, unknown>
  const tardon = { pedir: () => new Promise((ok) => setTimeout(() => ok(que), 60)), alEvento: () => () => {} } as unknown as PuenteAgentes
  const tarde: string[] = []
  const guardar = (plazo: number) => pedir(tardon, { tipo: 'cuenta.guardar', nombre: 'Lenta', proveedor: 'deepseek', modelo: 'm', clave: BUENA }, leerGuardada, plazo, (g) => tarde.push(g.cuenta.id))
  const r = await guardar(10)
  assert.equal(r.ok ? null : r.codigo, 'no_contesta')
  assert.deepEqual(tarde, [])
  await new Promise((ok) => setTimeout(ok, 120))
  assert.deepEqual(tarde, ['cta_1'])
  // A tiempo: lo dice la respuesta, no el aviso de tarde.
  assert.equal((await guardar(5000)).ok, true)
  Object.assign(que, { ok: false, error: { codigo: 'clave_no_vale', texto: 'no vale' } })
  await guardar(10)
  await new Promise((ok) => setTimeout(ok, 120))
  assert.deepEqual(tarde, ['cta_1'])
})

for (const idioma of ['es', 'en'] as const) {
  test(`(${idioma}) comprobar y guardar con el lanzador: la clave mala no se guarda, la buena sí, y la clave no sale en ningún texto, registro ni fichero`, async (t) => {
    ponerIdioma(idioma)
    t.after(() => ponerIdioma('es'))
    const { puente, dir } = await lanzador(t)
    const p = de('deepseek')
    const { r: todo, registro } = await loQueSeRegistra(async () => {
      const mala = paraMandar(p, { ...formularioDe(p), clave: MALA }, true)
      assert.ok(mala.ok)
      const c1 = await pedir(puente, { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: mala.clave! }, leerComprobacion)
      const g1 = await pedir(puente, { tipo: 'cuenta.guardar', nombre: mala.nombre, proveedor: 'deepseek', modelo: mala.modelo, clave: mala.clave! }, leerGuardada)
      const buena = paraMandar(p, { ...formularioDe(p), clave: BUENA }, true)
      assert.ok(buena.ok)
      const c2 = await pedir(puente, { tipo: 'cuenta.comprobar', proveedor: 'deepseek', clave: buena.clave! }, leerComprobacion)
      const g2 = await pedir(puente, { tipo: 'cuenta.guardar', nombre: buena.nombre, proveedor: 'deepseek', modelo: buena.modelo, clave: buena.clave! }, leerGuardada)
      const l = await pedir(puente, { tipo: 'cuentas.listar' }, leerCuentas)
      return { c1, g1, c2, g2, l }
    })
    const { c1, g1, c2, g2, l } = todo
    assert.ok(c1.ok && c1.dato.vale === false)
    assert.match(c1.dato.texto, idioma === 'es' ? /DeepSeek dice que la clave no vale \(401\)/ : /DeepSeek says the key is not valid \(401\)/)
    assert.ok(!g1.ok && g1.codigo === 'clave_no_vale')
    assert.match(g1.texto, idioma === 'es' ? /^No se guarda: / : /^Not saved: /)
    assert.ok(c2.ok && c2.dato.vale === true)
    assert.match(c2.dato.texto, idioma === 'es' ? /hay saldo/ : /there is balance/)
    assert.ok(g2.ok && g2.dato.cuenta.proveedor === 'deepseek' && g2.dato.cuenta.comprobada === true)
    assert.ok(l.ok && l.dato.some((c) => c.id === g2.dato.cuenta.id))
    for (const k of [BUENA, MALA]) {
      assert.ok(!JSON.stringify(todo).includes(k), `${k} en lo que contesta`)
      assert.ok(!registro.includes(k), `${k} en el registro`)
      assert.ok(!todoElDisco(dir).includes(k), `${k} en el disco`)
    }
    // Y se borra.
    const b = await pedir(puente, { tipo: 'cuenta.borrar', cuenta: g2.dato.cuenta.id }, () => true)
    assert.ok(b.ok)
    const l2 = await pedir(puente, { tipo: 'cuentas.listar' }, leerCuentas)
    assert.ok(l2.ok && !l2.dato.some((c) => c.id === g2.dato.cuenta.id))
  })
}

test('sin almacén seguro de claves, guardar dice por qué (código sin_almacen) y no deja nada en el disco', async (t) => {
  const { puente, dir } = await lanzador(t, SIN_ALMACEN)
  const g = await pedir(puente, { tipo: 'cuenta.guardar', nombre: 'DeepSeek', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA }, leerGuardada)
  assert.ok(!g.ok && g.codigo === 'sin_almacen')
  assert.match(g.texto, /almacén seguro de claves/)
  assert.ok(!todoElDisco(dir).includes(BUENA))
})

test('Ollama en marcha: modelos del equipo con contexto y aviso; apagado, se dice cómo arrancarlo (en inglés también)', async (t) => {
  const { puente } = await lanzador(t)
  const l = await pedir(puente, { tipo: 'modelos.locales', proveedor: 'ollama' }, leerLocales)
  assert.ok(l.ok && l.dato.en_marcha)
  assert.deepEqual(l.dato.modelos.map((m) => [m.id, m.en_equipo]), [['qwen3:4b', true], ['gpt-oss:120b-cloud', false]])
  const apagado = await lanzador(t, CIFRADOR, false)
  ponerIdioma('en')
  t.after(() => ponerIdioma('es'))
  const a = await pedir(apagado.puente, { tipo: 'modelos.locales', proveedor: 'ollama' }, leerLocales)
  assert.ok(a.ok && !a.dato.en_marcha)
  assert.match(a.dato.texto, /^Ollama is not running at localhost:11434\. Open it \(or type `ollama serve` in a terminal\)/)
})
