// La lista fija de proveedores (MOTOR.md §2) y lo que se hace con ella sin gastar: decir qué pide cada uno, comprobar una
// clave con la llamada más barata de cada proveedor (listar modelos o pedir saldo, nunca un mensaje) y ver qué modelos hay
// en Ollama o LM Studio. La URL sale siempre de la lista, nunca de la página; solo `compatible` (y el puerto de los del
// equipo) la da la persona, y se valida. Ninguna clave sale de aquí: ni en un texto devuelto ni en un registro.

import { setTimeout as pause } from 'node:timers/promises'
import { LOADING_LIMIT_MS, saysLoading } from '../motor/http.ts'
import type { CampoProveedor, ComprobacionCuenta, ModeloLocal, ModelosLocales, OpcionesCuenta, ProveedorDeLista, SaldoCuenta } from '../../src/api/agentes.ts'
import LISTA from './proveedores.json' with { type: 'json' }
import { idioma, miles, t } from '../../src/idioma/idioma.ts'
import { nombreDeProveedor } from '../../src/cuentas/textos.ts'

export type Protocolo = 'anthropic' | 'openai'
/** `ambas` (only `compatible` with the Anthropic API): the key in `x-api-key` and in `Authorization: Bearer`; vLLM and SGLang only read the second. */
export type Cabecera = 'anthropic' | 'bearer' | 'x-api-key' | 'ambas' | 'ninguna'
export type Lectura = 'modelos' | 'modelos_lmstudio' | 'saldo_deepseek' | 'saldo_kimi' | 'clave_openrouter' | 'version_ollama'
export type Campo = CampoProveedor

export interface Comprobacion { metodo: 'GET'; url: string; cabecera: Cabecera; lectura: Lectura; fuente: string }
export interface Precio { entrada: number | null; salida: number | null; cache_leida: number | null }
export interface ModeloDeLista { id: string; contexto: number | null; imagenes: boolean | null; precio_usd_mtok: Precio; nota?: string; fuente: string }
export interface Acceso { id: string; nombre: string; url: string; comprobar: Comprobacion | null; nota?: string; fuente: string }
export interface Proveedor {
  id: string
  nombre: string
  grupo: 'nube' | 'equipo' | 'otro'
  protocolo: Protocolo | null
  url: string | null
  cabecera: Cabecera
  accesos?: Acceso[]
  comprobar: Comprobacion | null
  modelos: ModeloDeLista[]
  campos: Campo[]
  datos: string
  aviso?: string
  fuente: string
  comprobado: boolean
}

/** Lo que la página puede mandar en `opciones` (validar.ts mira la forma; aquí, si casa con el proveedor). */
export type Opciones = OpcionesCuenta

const CAMPOS: readonly Campo[] = ['clave', 'clave_opcional', 'acceso', 'espacio', 'url', 'url_local', 'protocolo']
const LECTURAS: readonly Lectura[] = ['modelos', 'modelos_lmstudio', 'saldo_deepseek', 'saldo_kimi', 'clave_openrouter', 'version_ollama']
const CABECERAS: readonly Cabecera[] = ['anthropic', 'bearer', 'x-api-key', 'ninguna']
export const RE_ID_MODELO = /^[A-Za-z0-9~][A-Za-z0-9._:/@~+-]{0,127}$/
/**
 * In `compatible`, a name can also be a path of the computer of the person (llama.cpp with `-m`, vLLM with a folder): letters and
 * digits of any alphabet (with their combining marks: macOS writes «ñ» as two characters), spaces inside and brackets, up to 200. It
 * is only the name asked of that server: it is never opened as a file nor put in a command.
 */
const RE_ID_MODELO_COMPATIBLE = /^(?!.*\p{Default_Ignorable_Code_Point})[\p{L}\p{N}~/.\\([](?:[\p{L}\p{M}\p{N}._:/@~+()[\]\\ -]{0,198}[\p{L}\p{M}\p{N}._:/@~+()[\]\\-])?$/u
export const modelIdPattern = (id: string): RegExp => (id === 'compatible' ? RE_ID_MODELO_COMPATIBLE : RE_ID_MODELO)
/** Identificador del espacio de trabajo de Alibaba: va dentro del nombre del servidor, así que es una etiqueta de DNS. */
const RE_ESPACIO = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/
const LOCALES = new Set(['127.0.0.1', 'localhost', '[::1]'])
/** Plazo de `cuenta.comprobar` (§1) y de cada llamada a un servidor del equipo. */
export const PLAZO_COMPROBAR_MS = 10_000
export const PLAZO_LOCAL_MS = 3_000
/** Lo más que se lee de una respuesta: una lista de modelos larga cabe de sobra. */
const MAX_CUERPO = 1024 * 1024
const MAX_MODELOS = 300
/** A cuántos modelos de Ollama sin cargar se les pregunta con cuánto contexto los servirá (una llamada por modelo). */
const MAX_SHOW = 20
/** What Ollama is given to load a model. A bit less than the 300 s `fetch` waits for the headers, which come once it is loaded. */
const OLLAMA_LOAD_TIMEOUT_MS = 290_000
/** Less than this left of the timeout does not give for another call. */
const MIN_LEFT_MS = 50

// ---------------------------------------------------------------- la lista

function comprobacion(c: unknown, donde: string): Comprobacion | null {
  if (c === null) return null
  const o = c as Partial<Comprobacion>
  if (o?.metodo !== 'GET' || typeof o.url !== 'string' || !CABECERAS.includes(o.cabecera as Cabecera) || !LECTURAS.includes(o.lectura as Lectura) || typeof o.fuente !== 'string') {
    throw new Error(`proveedores.json: malformed check in ${donde}`)
  }
  new URL(o.url)
  return o as Comprobacion
}

/** Lee y comprueba `proveedores.json`. Una lista mal formada es un fallo del programa: no arranca con ella. */
export function cargar(json: unknown): Proveedor[] {
  const l = json as { formato?: unknown; proveedores?: unknown }
  if (l?.formato !== 'talos-proveedores/1' || !Array.isArray(l.proveedores)) throw new Error('proveedores.json: unknown format')
  const vistos = new Set<string>()
  return l.proveedores.map((x: unknown) => {
    const p = x as Proveedor
    if (typeof p?.id !== 'string' || !/^[a-z][a-z0-9_]{1,30}$/.test(p.id) || vistos.has(p.id)) throw new Error('proveedores.json: repeated or malformed id')
    vistos.add(p.id)
    if (typeof p.nombre !== 'string' || !['nube', 'equipo', 'otro'].includes(p.grupo)) throw new Error(`proveedores.json: ${p.id} without \`nombre\` or \`grupo\``)
    if (p.protocolo !== null && p.protocolo !== 'anthropic' && p.protocolo !== 'openai') throw new Error(`proveedores.json: ${p.id} protocolo`)
    if (!CABECERAS.includes(p.cabecera)) throw new Error(`proveedores.json: ${p.id} cabecera`)
    if (!Array.isArray(p.campos) || p.campos.some((c) => !CAMPOS.includes(c))) throw new Error(`proveedores.json: ${p.id} campos`)
    if (p.comprobado !== false && p.comprobado !== true) throw new Error(`proveedores.json: ${p.id} comprobado`)
    if (typeof p.fuente !== 'string' || typeof p.datos !== 'string') throw new Error(`proveedores.json: ${p.id} without \`fuente\` or \`datos\``)
    comprobacion(p.comprobar, p.id)
    if (p.url !== null) new URL(p.url)
    if (p.accesos !== undefined) {
      if (!Array.isArray(p.accesos) || p.accesos.length === 0 || !p.campos.includes('acceso')) throw new Error(`proveedores.json: ${p.id} accesos`)
      for (const a of p.accesos) {
        if (typeof a.id !== 'string' || typeof a.nombre !== 'string' || typeof a.url !== 'string' || typeof a.fuente !== 'string') throw new Error(`proveedores.json: ${p.id} malformed access`)
        comprobacion(a.comprobar, `${p.id}/${a.id}`)
        if (a.url.includes('{espacio}') && !p.campos.includes('espacio')) throw new Error(`proveedores.json: ${p.id} asks for \`espacio\` without the field`)
      }
    } else if (p.url === null && p.id !== 'compatible') throw new Error(`proveedores.json: ${p.id} without \`url\` or \`accesos\``)
    if (!Array.isArray(p.modelos)) throw new Error(`proveedores.json: ${p.id} modelos`)
    for (const m of p.modelos) {
      if (typeof m.id !== 'string' || !RE_ID_MODELO.test(m.id) || typeof m.fuente !== 'string') throw new Error(`proveedores.json: ${p.id} malformed model`)
      const pr = m.precio_usd_mtok
      for (const k of ['entrada', 'salida', 'cache_leida'] as const) {
        if (pr?.[k] !== null && !(typeof pr?.[k] === 'number' && pr[k]! >= 0)) throw new Error(`proveedores.json: ${p.id}/${m.id} precio`)
      }
      if (m.contexto !== null && !(Number.isInteger(m.contexto) && m.contexto > 0)) throw new Error(`proveedores.json: ${p.id}/${m.id} contexto`)
    }
    return p
  })
}

export const PROVEEDORES: readonly Proveedor[] = cargar(LISTA)

export function proveedor(id: string): Proveedor | null {
  return PROVEEDORES.find((p) => p.id === id) ?? null
}

/** `proveedores.listar`: la lista sin nada que la página no necesite. Ninguna URL de la lista se le da para usarla. */
export function listarParaPagina(lista: readonly Proveedor[] = PROVEEDORES): ProveedorDeLista[] {
  return lista.map((p) => ({
    id: p.id,
    nombre: p.nombre,
    grupo: p.grupo,
    protocolo: p.protocolo,
    campos: p.campos,
    accesos: (p.accesos ?? []).map((a) => ({ id: a.id, nombre: a.nombre, ...(a.nota ? { nota: a.nota } : {}), se_comprueba: a.comprobar !== null, espacio: a.url.includes('{espacio}') })),
    modelos: p.modelos.map((m) => ({ id: m.id, contexto: m.contexto, imagenes: m.imagenes, precio_usd_mtok: m.precio_usd_mtok, ...(m.nota ? { nota: m.nota } : {}) })),
    datos: p.datos,
    ...(p.aviso ? { aviso: p.aviso } : {}),
    se_comprueba: p.accesos ? p.accesos.some((a) => a.comprobar !== null) : p.comprobar !== null || p.id === 'compatible',
    sin_probar: !p.comprobado,
    fuente: p.fuente,
  }))
}

// ---------------------------------------------------------------- opciones y dirección

/** `falta: 'clave'`: el proveedor pide una clave y no la hay (se decide por esto, no por el texto, que va en el idioma de ahora). */
export type ErrorOpciones = { error: string; falta?: 'clave' }

/**
 * La dirección que da la persona (`compatible`, o otro puerto de Ollama o LM Studio): http o https, sin usuario ni contraseña,
 * sin `?` ni `#`. `soloLocal`: 127.0.0.1, localhost o ::1. Con clave y fuera del equipo, solo https (si no, la clave viaja sin cifrar).
 */
export function validarUrl(texto: string, o: { soloLocal: boolean; conClave: boolean }): URL | ErrorOpciones {
  let u: URL
  try {
    u = new URL(texto)
  } catch {
    return { error: t('proveedores.url.noEsUrl') }
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return { error: t('proveedores.url.protocolo') }
  if (u.username || u.password) return { error: t('proveedores.url.usuario') }
  if (u.search || u.hash || texto.includes('?') || texto.includes('#')) return { error: t('proveedores.url.signos') }
  const local = LOCALES.has(u.hostname)
  // The rule, and the way out for a server on another computer of theirs.
  const rule = (text: string): ErrorOpciones => ({ error: `${text} ${t('proveedores.url.otroEquipo')}` })
  if (o.soloLocal && !local) return rule(t('proveedores.url.soloLocal'))
  // Por http, solo este equipo, con clave o sin ella: si no, la página llegaría a toda la red de casa (H5).
  if (u.protocol === 'http:' && !local) return rule(o.conClave ? t('proveedores.url.httpConClave') : t('proveedores.url.httpFuera'))
  return u
}

/** Lo que sale de un proveedor y sus opciones: a dónde se habla, cómo, y con qué se comprueba. */
export interface Destino {
  proveedor: Proveedor
  protocolo: Protocolo
  url: string
  cabecera: Cabecera
  comprobar: Comprobacion | null
  /** Las opciones que se guardan (solo las que usa ese proveedor). */
  opciones: Opciones
  /** La dirección la ha dado la página, no es la de la lista: lo que no contesta como se espera no se detalla (H5). */
  deLaPagina: boolean
  /** `compatible` with the OpenAI API and an address without /v1: the same one with it, if what was given does not answer as expected. */
  withV1: { url: string; comprobar: Comprobacion } | null
}

const sinBarra = (s: string) => s.replace(/\/+$/, '')
/** Una cifra de contexto en el idioma de ahora; en español, con espacio fino que no parte la línea («64 000»). */
export const cifra = (n: number): string => miles(n, idioma(), '\u202f')

/** Comprueba que las opciones y la clave casan con lo que pide el proveedor, y da su destino. No toca la red. */
export function resolver(id: string, clave: string | undefined, op: Opciones | undefined): Destino | ErrorOpciones {
  const p = proveedor(id)
  if (!p) return { error: t('proveedores.noEsta') }
  const o = op ?? {}
  const pide = new Set(p.campos)
  const permitidas = new Set<string>([...(pide.has('acceso') ? ['acceso'] : []), ...(pide.has('espacio') ? ['espacio'] : []), ...(pide.has('url') || pide.has('url_local') ? ['url'] : []), ...(pide.has('protocolo') ? ['protocolo'] : [])])
  const nombre = nombreDeProveedor(p)
  for (const k of Object.keys(o)) if (!permitidas.has(k)) return { error: t('proveedores.noLleva', { proveedor: nombre, campo: k }) }
  if (pide.has('clave') && !clave) return { error: t('proveedores.pideClave', { proveedor: nombre }), falta: 'clave' }
  if (!pide.has('clave') && !pide.has('clave_opcional') && clave) return { error: t('proveedores.noLlevaClave', { proveedor: nombre }) }
  const guardar: Opciones = {}
  let url = p.url
  let comprobar = p.comprobar
  let protocolo = p.protocolo
  let deLaPagina = false
  let withV1: Destino['withV1'] = null
  let cabecera = p.cabecera
  if (p.accesos) {
    const a = p.accesos.find((x) => x.id === o.acceso)
    if (!a) return { error: t('proveedores.eligeAcceso', { proveedor: nombre }) }
    guardar.acceso = a.id
    url = a.url
    comprobar = a.comprobar
    if (a.url.includes('{espacio}')) {
      if (!o.espacio || !RE_ESPACIO.test(o.espacio)) return { error: t('proveedores.faltaEspacio') }
      guardar.espacio = o.espacio
      url = a.url.replace('{espacio}', o.espacio)
    } else if (o.espacio !== undefined) return { error: t('proveedores.sobraEspacio') }
  }
  if (pide.has('url_local') && o.url !== undefined) {
    const u = validarUrl(o.url, { soloLocal: true, conClave: !!clave })
    if ('error' in u) return u
    const base = sinBarra(u.href)
    guardar.url = base
    if (comprobar) comprobar = { ...comprobar, url: base + new URL(comprobar.url).pathname }
    deLaPagina = base !== url
    url = base
  }
  if (pide.has('url')) {
    if (o.url === undefined) return { error: t('proveedores.faltaDireccion') }
    const u = validarUrl(o.url, { soloLocal: false, conClave: !!clave })
    if ('error' in u) return u
    if (o.protocolo !== 'anthropic' && o.protocolo !== 'openai') return { error: t('proveedores.eligeApi') }
    url = sinBarra(u.href)
    // The Anthropic API puts its own /v1 (the engine too): with it or without it, it is the same address.
    if (o.protocolo === 'anthropic') url = sinBarra(url.replace(/\/v1$/, ''))
    deLaPagina = true
    protocolo = o.protocolo
    guardar.url = url
    guardar.protocolo = o.protocolo
    // Sin verificar por servidor: la ruta de la lista de modelos de cada API (§4.3 de la investigación).
    // Se lanza con la misma cabecera con la que se comprueba (H8): la de la API que habla, no la de la lista.
    cabecera = clave ? (o.protocolo === 'anthropic' ? 'ambas' : 'bearer') : 'ninguna'
    comprobar = { metodo: 'GET', url: o.protocolo === 'anthropic' ? `${url}/v1/models` : `${url}/models`, cabecera, lectura: 'modelos', fuente: 'not checked' }
    if (o.protocolo === 'openai' && !url.endsWith('/v1')) withV1 = { url: `${url}/v1`, comprobar: { ...comprobar, url: `${url}/v1/models` } }
  }
  if (!url || !protocolo) return { error: t('proveedores.sinDireccion', { proveedor: nombre }) }
  return { proveedor: p, protocolo, url, cabecera, comprobar, opciones: guardar, deLaPagina, withV1 }
}

// ---------------------------------------------------------------- la red

export type Contestacion = { estado: number; cuerpo: string } | { fallo: 'plazo' | 'conexion' | 'grande' | 'otro' }
/** Una petición GET con plazo. Las pruebas la cambian por un servidor de pega en el equipo. */
/** GET; con `cuerpo`, POST con ese JSON (solo `/api/show` y `/api/generate` de Ollama, que no tienen GET). `signal` la corta antes del plazo. */
export type Red = (url: string, cabeceras: Record<string, string>, plazoMs: number, cuerpo?: string, signal?: AbortSignal) => Promise<Contestacion>

/**
 * La red de verdad: `fetch` sin seguir redirecciones (una redirección podría llevar la clave a otro sitio), con plazo y leyendo
 * como mucho 1 MiB. `redirigir` solo lo usan las pruebas, para mandar las direcciones de la lista a un servidor de pega.
 */
export function redDeVerdad(redirigir?: (u: URL) => URL): Red {
  return async (url, cabeceras, plazoMs, cuerpo, signal) => {
    const destino = redirigir ? redirigir(new URL(url)).href : url
    const corte = signal ? AbortSignal.any([signal, AbortSignal.timeout(plazoMs)]) : AbortSignal.timeout(plazoMs)
    try {
      const metodo = cuerpo === undefined ? { method: 'GET', headers: cabeceras } : { method: 'POST', headers: { ...cabeceras, 'content-type': 'application/json' }, body: cuerpo }
      const r = await fetch(destino, { ...metodo, redirect: 'manual', signal: corte })
      const trozos: Uint8Array[] = []
      let total = 0
      if (r.body) {
        const lector = r.body.getReader()
        for (;;) {
          const { done, value } = await lector.read()
          if (done) break
          total += value.byteLength
          if (total > MAX_CUERPO) {
            await lector.cancel().catch(() => {})
            return { fallo: 'grande' }
          }
          trozos.push(value)
        }
      }
      return { estado: r.status, cuerpo: Buffer.concat(trozos).toString('utf8') }
    } catch (e) {
      if (corte.aborted) return { fallo: 'plazo' }
      const codigo = (e as { cause?: { code?: unknown } })?.cause?.code
      if (typeof codigo === 'string' && /^(ECONNREFUSED|ENOTFOUND|EAI_AGAIN|ECONNRESET|EHOSTUNREACH|ENETUNREACH|ETIMEDOUT|UND_ERR_SOCKET|UND_ERR_CONNECT_TIMEOUT)$/.test(codigo)) return { fallo: 'conexion' }
      return { fallo: 'otro' }
    }
  }
}

function cabecerasDe(c: Cabecera, clave: string | undefined): Record<string, string> {
  const h: Record<string, string> = { accept: 'application/json' }
  if (!clave || c === 'ninguna') return h
  if (c === 'bearer' || c === 'ambas') h.authorization = `Bearer ${clave}`
  if (c === 'x-api-key' || c === 'ambas') h['x-api-key'] = clave
  if (c === 'anthropic') {
    h['x-api-key'] = clave
    h['anthropic-version'] = '2023-06-01'
  }
  return h
}

/** Quita la clave de un texto, por si acaso: ningún texto que vuelve la lleva, ni entera ni en trozos largos. */
export function sinClave(texto: string, clave: string | undefined): string {
  if (!clave || clave.length < 8) return texto
  let t = texto.split(clave).join('[clave]')
  // Trozos de 12 caracteres o más (un proveedor podría devolver parte de ella).
  for (let n = clave.length - 1; n >= 12; n--) {
    for (let i = 0; i + n <= clave.length; i++) {
      const trozo = clave.slice(i, i + n)
      if (t.includes(trozo)) t = t.split(trozo).join('[clave]')
    }
  }
  return t
}

// ---------------------------------------------------------------- comprobar una cuenta

export type Saldo = SaldoCuenta
export type Comprobado = ComprobacionCuenta

const json = (s: string): unknown => {
  try {
    return JSON.parse(s)
  } catch {
    return undefined
  }
}
const num = (v: unknown): number | null => {
  const n = typeof v === 'string' && v.trim() !== '' ? Number(v) : v
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

/** Los que llevan la clave dentro no se dan ni se cuentan. */
function idsDeModelos(lista: unknown, campo: string, clave: string | undefined, pattern = RE_ID_MODELO): string[] | null {
  if (!Array.isArray(lista)) return null
  const ids = new Set<string>()
  for (const m of lista) {
    // Quitar la clave cuesta: con decenas de miles de modelos, mirarlos todos paraba la aplicación (K8-6).
    if (ids.size === MAX_MODELOS) break
    const id = (m as Record<string, unknown> | null)?.[campo]
    if (typeof id === 'string' && !ids.has(id) && pattern.test(id) && sinClave(id, clave) === id) ids.add(id)
  }
  return [...ids]
}

/** Lo que dice la respuesta buena de cada llamada. null: no tiene la forma que dice su documentación. */
function leer(lectura: Lectura, cuerpo: string, nombre: string, clave: string | undefined, pattern: RegExp): Omit<Comprobado, 'vale'> | null {
  const j = json(cuerpo) as Record<string, unknown> | undefined
  if (!j || typeof j !== 'object') return null
  const d = j.data as Record<string, unknown> | undefined
  switch (lectura) {
    case 'modelos': {
      const modelos = idsDeModelos(j.data, 'id', clave, pattern)
      if (!modelos) return null
      return { texto: t('proveedores.ofreceModelos', { proveedor: nombre, n: modelos.length }), modelos }
    }
    case 'modelos_lmstudio': {
      const modelos = idsDeModelos(j.models, 'key', clave)
      if (!modelos) return null
      return { texto: t('proveedores.lmstudioContesta', { n: modelos.length }), modelos }
    }
    case 'saldo_deepseek': {
      if (typeof j.is_available !== 'boolean' || !Array.isArray(j.balance_infos)) return null
      const saldo = j.balance_infos.flatMap((b: Record<string, unknown>) => {
        const c = num(b?.total_balance)
        return typeof b?.currency === 'string' && c !== null ? [{ moneda: b.currency.slice(0, 8), cantidad: c, que: 'saldo' as const }] : []
      })
      return { texto: j.is_available ? t('proveedores.deepseekSaldo') : t('proveedores.deepseekSinSaldo'), saldo, ...(j.is_available ? {} : { sin_saldo: true as const }) }
    }
    case 'saldo_kimi': {
      const c = num(d?.available_balance)
      if (c === null) return null
      return { texto: c > 0 ? t('proveedores.kimiSaldo') : t('proveedores.kimiSinSaldo'), saldo: [{ moneda: 'USD', cantidad: c, que: 'saldo' }], ...(c > 0 ? {} : { sin_saldo: true as const }) }
    }
    case 'clave_openrouter': {
      if (!d || typeof d !== 'object') return null
      const resto = num(d.limit_remaining)
      return {
        texto: resto === null ? t('proveedores.openrouterSinLimite') : t('proveedores.openrouterLimite', { resto }),
        ...(resto === null ? {} : { saldo: [{ moneda: 'USD', cantidad: resto, que: 'limite_de_la_clave' as const }], ...(resto > 0 ? {} : { sin_saldo: true as const }) }),
      }
    }
    case 'version_ollama': {
      if (typeof j.version !== 'string') return null
      return { texto: t('proveedores.ollamaEnMarcha', { version: j.version.slice(0, 20) }) }
    }
  }
}

/** Las llamadas a una dirección que ha dado la página que pueden ir a la vez (H5): con la espera al plazo, escanear no sale a cuenta. */
const A_LA_VEZ = 2
let enCurso = 0
const turnos: (() => void)[] = []
async function aSuTurno<T>(f: () => Promise<T>): Promise<T> {
  if (enCurso >= A_LA_VEZ) await new Promise<void>((ok) => turnos.push(ok))
  else enCurso++
  try {
    return await f()
  } finally {
    // El hueco pasa al siguiente sin quedar libre entre medias.
    const siguiente = turnos.shift()
    if (siguiente) siguiente()
    else enCurso--
  }
}
const esperarHasta = (t: number) => new Promise<void>((ok) => setTimeout(ok, Math.max(0, t - Date.now())))

/**
 * Lo único que se dice de una dirección que ha dado la página y no contesta como se espera (H5): ni el código, ni si hay algo
 * escuchando, ni cuánto ha tardado (se espera al plazo entero). Así la página no puede usarlo para ver qué hay en la red de casa.
 */
function sinContestarComoSeEspera(d: Destino): string {
  const host = new URL(d.url).host
  if (d.proveedor.id === 'ollama') return t('proveedores.raroOllama', { host })
  if (d.proveedor.id === 'lmstudio') return t('proveedores.raroLmstudio', { host })
  return t('proveedores.raroOtro', { host })
}

/** `cuenta.comprobar`: la llamada barata del proveedor, con plazo. No guarda nada y la clave no vuelve en ningún texto. */
export async function comprobarCuenta(id: string, clave: string | undefined, op: Opciones | undefined, red: Red, plazoMs = PLAZO_COMPROBAR_MS): Promise<Comprobado | ErrorOpciones> {
  const r = await checkAccount(id, clave, op, red, plazoMs)
  return 'error' in r ? r : r.checked
}

/** The same, with the options to be saved: the address is the one that really answered (with /v1 or without it). */
export async function checkAccount(id: string, clave: string | undefined, op: Opciones | undefined, red: Red, plazoMs = PLAZO_COMPROBAR_MS): Promise<{ checked: Comprobado; opciones: Opciones } | ErrorOpciones> {
  const d = resolver(id, clave, op)
  if ('error' in d) return d
  let opciones = d.opciones
  const r = !d.deLaPagina ? await comprobarDestino(d, clave, red, plazoMs) : await aSuTurno(async (): Promise<Comprobado> => {
    const t0 = Date.now()
    const c = await comprobarDestino(d, clave, red, plazoMs)
    if (c.vale === true || (c.vale === null && c.motivo === 'sin_llamada')) return c
    // One after the other and within the same timeout: from outside, it is still a single check (D-265).
    const left = t0 + plazoMs - Date.now()
    if (d.withV1 && left >= MIN_LEFT_MS) {
      const second = await comprobarDestino({ ...d, ...d.withV1 }, clave, red, left)
      if (second.vale === true) {
        opciones = { ...opciones, url: d.withV1.url }
        return second
      }
    }
    await esperarHasta(t0 + plazoMs)
    return { vale: null, motivo: 'no_contesta', texto: sinContestarComoSeEspera(d) }
  })
  return { checked: { ...r, texto: sinClave(r.texto, clave) }, opciones }
}

async function comprobarDestino(d: Destino, clave: string | undefined, red: Red, plazoMs: number): Promise<Comprobado> {
  const p = d.proveedor
  const c = d.comprobar
  const nombre = nombreDeProveedor(p)
  if (!c) {
    return { vale: null, motivo: 'sin_llamada', texto: t('proveedores.sinLlamada', { proveedor: nombre }) }
  }
  const local = p.grupo === 'equipo' || LOCALES.has(new URL(c.url).hostname)
  const r = await red(c.url, cabecerasDe(c.cabecera, clave), plazoMs)
  if ('fallo' in r) {
    if (r.fallo === 'plazo') return { vale: null, motivo: 'no_contesta', texto: t('proveedores.plazo', { proveedor: nombre, s: Math.round(plazoMs / 1000) }) }
    if (r.fallo === 'grande') return { vale: null, motivo: 'raro', texto: t('proveedores.grande', { proveedor: nombre }) }
    if (p.id === 'ollama') return { vale: null, motivo: 'no_contesta', texto: t('proveedores.ollamaApagado', { host: new URL(c.url).host }) }
    if (p.id === 'lmstudio') return { vale: null, motivo: 'no_contesta', texto: t('proveedores.lmstudioApagado', { host: new URL(c.url).host }) }
    if (local) return { vale: null, motivo: 'no_contesta', texto: t('proveedores.nadaContesta', { host: new URL(c.url).host }) }
    return { vale: null, motivo: 'no_contesta', texto: t('proveedores.sinRed', { host: new URL(c.url).host }) }
  }
  const e = r.estado
  if (e === 401 || e === 403) {
    if (p.id === 'lmstudio' && !clave) return { vale: false, texto: t('proveedores.lmstudioPideClave') }
    return { vale: false, texto: t(p.accesos ? 'proveedores.noValeAcceso' : 'proveedores.noVale', { proveedor: nombre, codigo: e }) }
  }
  if (e >= 300 && e < 400) return { vale: null, motivo: 'raro', texto: t('proveedores.redirige', { proveedor: nombre, codigo: e }) }
  if (e === 404) return { vale: null, motivo: 'raro', texto: t(p.accesos ? 'proveedores.noRutaAcceso' : 'proveedores.noRuta', { host: new URL(c.url).host }) }
  if (e === 429) return { vale: null, motivo: 'no_contesta', texto: t('proveedores.muchas', { proveedor: nombre }) }
  if (e >= 500) return { vale: null, motivo: 'no_contesta', texto: t('proveedores.fallaSuLado', { proveedor: nombre, codigo: e }) }
  if (e < 200 || e >= 300) return { vale: null, motivo: 'raro', texto: t('proveedores.contestaRaro', { proveedor: nombre, codigo: e }) }
  const l = leer(c.lectura, r.cuerpo, nombre, clave, modelIdPattern(p.id))
  if (!l) return { vale: null, motivo: 'raro', texto: t('proveedores.formaRara', { proveedor: nombre }) }
  return { vale: true, ...l }
}

// ---------------------------------------------------------------- what a `compatible` server says of a model

/** A window that can be given to the engine (`leerEntrada`: an integer of 1024 or more), or null. */
const servedWindow = (v: unknown): number | null => (typeof v === 'number' && Number.isSafeInteger(v) && v >= 1024 ? v : null)

/**
 * `contexto`: the window it serves the model with. `imagenes`: whether it sees images. null: the server does not say. `loading`: it is
 * still loading the model (llama.cpp); only for launching, the page is not told (D-265).
 */
export interface ServedModel { contexto: number | null; imagenes: boolean | null; loading?: true }

/**
 * What the model list of a `compatible` server (the call it is checked with) says of one of its models: `max_model_len` (vLLM,
 * SGLang) or `meta.n_ctx` and `architecture.input_modalities` (llama.cpp). `meta.n_ctx_train`, and `context_length` of llama.cpp with
 * several models, are the maximum of its training: they are not used. What does not answer as expected takes the whole timeout (D-265).
 */
export async function askCompatible(model: string, clave: string | undefined, op: Opciones, red: Red, plazoMs = PLAZO_LOCAL_MS): Promise<ServedModel | ErrorOpciones> {
  const d = resolver('compatible', clave, op)
  if ('error' in d) return d
  return aSuTurno(async () => {
    const t0 = Date.now()
    const { listed, served } = await readCompatible(d, model, clave, red, plazoMs)
    if (listed === null) await esperarHasta(t0 + plazoMs)
    return served
  })
}

/** `listed`: whether the model is in the list; null if what came is not a list. `refused`: a 401 or a 403. */
async function readCompatible(d: Destino, model: string, clave: string | undefined, red: Red, plazoMs: number, signal?: AbortSignal): Promise<{ listed: boolean | null; refused?: true; served: ServedModel }> {
  const r = await red(d.comprobar!.url, cabecerasDe(d.cabecera, clave), plazoMs, undefined, signal)
  if ('fallo' in r) return { listed: null, served: { contexto: null, imagenes: null } }
  const body = json(r.cuerpo) as { data?: unknown; error?: { message?: unknown } | null } | null | undefined
  if (r.estado === 401 || r.estado === 403) return { listed: null, refused: true, served: { contexto: null, imagenes: null } }
  if (r.estado !== 200 || !Array.isArray(body?.data)) return { listed: null, served: { contexto: null, imagenes: null, ...(saysLoading(r.estado, String(body?.error?.message)) ? { loading: true as const } : {}) } }
  const m = body.data.find((x) => (x as Record<string, unknown> | null)?.id === model) as { max_model_len?: unknown; meta?: { n_ctx?: unknown } | null; architecture?: { input_modalities?: unknown } | null } | undefined
  const inputs = m?.architecture?.input_modalities
  return { listed: m !== undefined, served: { contexto: servedWindow(m?.max_model_len) ?? servedWindow(m?.meta?.n_ctx), imagenes: Array.isArray(inputs) ? inputs.includes('image') : null } }
}

/**
 * The same, of a server that has said it is loading the model: it is asked every few seconds until it lists it. A failure in between
 * does not end the wait, only `failMs` in a row without a good answer, or a refused key. null: it is still loading after what the
 * engine would wait, or `signal` has cut it. Only when launching an agent.
 */
export async function waitForCompatible(model: string, clave: string | undefined, op: Opciones, red: Red, signal: AbortSignal, everyMs = 5000, limitMs = LOADING_LIMIT_MS, failMs = 60_000): Promise<(ServedModel & { refused?: true }) | null> {
  const d = resolver('compatible', clave, op)
  if ('error' in d) return null
  const until = Date.now() + limitMs
  let failing: number | null = null
  while (Date.now() < until) {
    await pause(everyMs, undefined, { signal }).catch(() => undefined)
    if (signal.aborted) return null
    const { listed, refused, served } = await aSuTurno(() => readCompatible(d, model, clave, red, PLAZO_LOCAL_MS, signal))
    if (signal.aborted) return null
    if (listed) return served
    if (refused) return { ...served, refused }
    if (served.loading) failing = null
    else if (Date.now() - (failing ??= Date.now()) >= failMs) return served
  }
  return null
}

// ---------------------------------------------------------------- modelos del equipo

export type Locales = ModelosLocales

/** Lo que pide cada programa para trabajar como agente (su guía para Claude Code; §5.1 de la investigación). */
export const MINIMO = { ollama: 64_000, lmstudio: 25_000 }

const txt = (v: unknown, max = 60): string | null => (typeof v === 'string' && v !== '' ? v.slice(0, max) : null)

/** What Ollama has loaded (`/api/ps`), with the window it runs each one with. */
async function loadedInOllama(base: string, h: Record<string, string>, red: Red, plazoMs: number): Promise<Map<string, number>> {
  const ps = await red(`${base}/api/ps`, h, plazoMs)
  const cargados = new Map<string, number>()
  if (!('fallo' in ps) && ps.estado === 200) {
    const l = (json(ps.cuerpo) as { models?: unknown } | undefined)?.models
    if (Array.isArray(l)) for (const m of l) {
      const n = txt((m as Record<string, unknown>)?.name, 200)
      const c = num((m as Record<string, unknown>)?.context_length)
      if (n && c !== null) cargados.set(n, c)
    }
  }
  return cargados
}

/**
 * Asks Ollama to load the model (`POST /api/generate` with only its name: «If an empty prompt is provided, the model will be loaded
 * into memory», `docs/api.md` of v0.40.26) and gives the window it has been loaded with; null if it does not load or does not say.
 * No options go in it, and `/v1/messages` does not set `num_ctx` either (`anthropic/anthropic.go`): both ask for the same window.
 */
export async function loadInOllama(base: string, model: string, red: Red, signal: AbortSignal, plazoMs = OLLAMA_LOAD_TIMEOUT_MS): Promise<number | null> {
  const h = cabecerasDe('ninguna', undefined)
  const r = await red(`${base}/api/generate`, h, plazoMs, JSON.stringify({ model }), signal)
  if ('fallo' in r || r.estado !== 200 || signal.aborted) return null
  return servedWindow((await loadedInOllama(base, h, red, PLAZO_LOCAL_MS)).get(model))
}

/** The `capabilities` of Ollama (`types/model/capability.go`); null if that version does not give them. */
const capabilitiesOf = (v: unknown): unknown[] | null => (Array.isArray(v) && v.length > 0 ? v : null)
/** The warnings of a model, together: first, that it does not use tools, which an agent needs. */
const together = (...warnings: (string | null)[]): string | null => warnings.filter((x) => x !== null).join(' ') || null

/** `modelos.locales`: qué hay instalado en Ollama o LM Studio, por su API local. Sin descargar nada. */
export async function modelosLocales(id: string, clave: string | undefined, op: Opciones | undefined, red: Red, plazoMs = PLAZO_LOCAL_MS): Promise<Locales | ErrorOpciones> {
  if (id !== 'ollama' && id !== 'lmstudio') return { error: t('proveedores.soloLocales') }
  const d = resolver(id, clave, op)
  if ('error' in d) return d
  if (!d.deLaPagina) return leerLocales(id, d, clave, red, plazoMs, () => {})
  // Con una dirección de la página, lo que no es su lista de modelos se dice igual y tarda igual (H5).
  return aSuTurno(async () => {
    const t0 = Date.now()
    let mal = false
    const l = await leerLocales(id, d, clave, red, plazoMs, () => { mal = true })
    if (!mal) return l
    await esperarHasta(t0 + plazoMs)
    return { en_marcha: false, modelos: [], texto: sinContestarComoSeEspera(d) }
  })
}

async function leerLocales(id: 'ollama' | 'lmstudio', d: Destino, clave: string | undefined, red: Red, plazoMs: number, mal: () => void): Promise<Locales> {
  const base = d.url
  const h = cabecerasDe(d.cabecera, clave)
  const nombre = nombreDeProveedor(d.proveedor)
  const apagado = (): Locales => (mal(), { en_marcha: false, modelos: [], texto: t(id === 'ollama' ? 'proveedores.ollamaApagadoMirar' : 'proveedores.lmstudioApagadoMirar', { host: new URL(base).host }) })
  const raro = (texto: string): Locales => (mal(), { en_marcha: true, modelos: [], texto: sinClave(texto, clave) })
  if (id === 'ollama') {
    const tags = await red(`${base}/api/tags`, h, plazoMs)
    if ('fallo' in tags) return apagado()
    if (tags.estado !== 200) return raro(t('proveedores.listaDa', { proveedor: nombre, codigo: tags.estado }))
    const lista = (json(tags.cuerpo) as { models?: unknown } | undefined)?.models
    if (!Array.isArray(lista)) return raro(t('proveedores.listaForma', { proveedor: nombre }))
    const cargados = await loadedInOllama(base, h, red, plazoMs)
    const esRemoto = (m: Record<string, unknown>, nombreM: string) => (typeof m.remote_host === 'string' && m.remote_host !== '') || /[:-]cloud$/.test(nombreM)
    const nombres = lista.flatMap((x) => {
      const m = (x ?? {}) as Record<string, unknown>
      return typeof m.name === 'string' && RE_ID_MODELO.test(m.name) ? [{ m, nombre: m.name }] : []
    }).slice(0, MAX_MODELOS)
    // Los del equipo sin cargar: con cuánto los servirá, si una configuración lo fija (`serving_context_length`; 0 = no se
    // sabe), y el máximo de su arquitectura (`model_info.<arq>.context_length`). Lo que falle, se queda sin saber (D-275).
    // Also a loaded one whose list does not give its `capabilities` (whether it sees images, whether it uses tools).
    const servira = new Map<string, { servira: number | null; maximo: number | null; capabilities: unknown[] | null }>()
    await Promise.all(nombres.filter(({ m, nombre: n }) => !esRemoto(m, n) && (!cargados.has(n) || capabilitiesOf(m.capabilities) === null)).slice(0, MAX_SHOW).map(async ({ nombre: n }) => {
      const r = await red(`${base}/api/show`, h, plazoMs, JSON.stringify({ model: n }))
      if ('fallo' in r || r.estado !== 200) return
      const o = json(r.cuerpo) as { serving_context_length?: unknown; model_info?: Record<string, unknown>; capabilities?: unknown } | undefined
      const info = o?.model_info && typeof o.model_info === 'object' ? o.model_info : {}
      const arq = txt(info['general.architecture'], 100)
      const maximo = arq ? num(info[`${arq}.context_length`]) : null
      const s = num(o?.serving_context_length)
      const ok = (v: number | null) => (v !== null && Number.isSafeInteger(v) && v >= 1024 ? v : null)
      const v = ok(s)
      servira.set(n, { servira: v !== null && ok(maximo) !== null ? Math.min(v, maximo!) : v, maximo: ok(maximo), capabilities: capabilitiesOf(o?.capabilities) })
    }))
    const modelos = nombres.map(({ m, nombre: nombreM }): ModeloLocal => {
      const det = (m.details ?? {}) as Record<string, unknown>
      const remoto = esRemoto(m, nombreM)
      const cargado = cargados.get(nombreM) ?? null
      const sv = servira.get(nombreM)
      const contexto = cargado === null ? (sv?.servira ?? null) : null
      const can = capabilitiesOf(m.capabilities) ?? sv?.capabilities ?? null
      let aviso: string | null = null
      if (remoto) aviso = t('proveedores.ollamaNube')
      else if (cargado !== null && cargado < MINIMO.ollama) aviso = t('proveedores.ollamaCargadoPoco', { n: cifra(cargado), minimo: cifra(MINIMO.ollama) })
      else if (cargado === null && contexto !== null) aviso = contexto < MINIMO.ollama ? t('proveedores.ollamaServiraPoco', { n: cifra(contexto), minimo: cifra(MINIMO.ollama) }) : null
      else if (cargado === null) aviso = sv?.maximo ? t('proveedores.ollamaAlCargarMaximo', { maximo: cifra(sv.maximo), minimo: cifra(MINIMO.ollama) }) : t('proveedores.ollamaAlCargar', { minimo: cifra(MINIMO.ollama) })
      return { id: nombreM, en_equipo: !remoto, contexto, contexto_cargado: cargado, contexto_maximo: sv?.maximo ?? null, imagenes: can ? can.includes('vision') : null, tamano_bytes: num(m.size), parametros: txt(det.parameter_size), cuantizacion: txt(det.quantization_level), aviso: together(can && !can.includes('tools') ? t('proveedores.ollamaSinHerramientas') : null, aviso) }
    })
    return { en_marcha: true, modelos, texto: modelos.length ? t('proveedores.ollamaTiene', { n: modelos.length }) : t('proveedores.ollamaNinguno') }
  }
  const r = await red(`${base}/api/v1/models`, h, plazoMs)
  if ('fallo' in r) return apagado()
  if (r.estado === 401 || r.estado === 403) return (mal(), { en_marcha: true, modelos: [], texto: clave ? t('proveedores.lmstudioClaveNoVale') : t('proveedores.lmstudioPideClaveMirar') })
  if (r.estado !== 200) return raro(t('proveedores.listaDa', { proveedor: nombre, codigo: r.estado }))
  const lista = (json(r.cuerpo) as { models?: unknown } | undefined)?.models
  if (!Array.isArray(lista)) return raro(t('proveedores.listaForma', { proveedor: nombre }))
  const modelos = lista.flatMap((x): ModeloLocal[] => {
    const m = x as Record<string, unknown>
    const key = typeof m?.key === 'string' ? m.key : null
    if (!key || !RE_ID_MODELO.test(key) || m.type === 'embedding') return []
    const inst = Array.isArray(m.loaded_instances) ? (m.loaded_instances[0] as Record<string, unknown> | undefined) : undefined
    const cargado = num((inst?.config as Record<string, unknown> | undefined)?.context_length)
    const q = m.quantization as Record<string, unknown> | string | undefined
    // The maximum is not the window: not loaded, it is not known with which one LM Studio will load it.
    const maximo = num(m.max_context_length)
    const can = (m.capabilities ?? {}) as { vision?: unknown; trained_for_tool_use?: unknown }
    let aviso: string | null = null
    if (cargado !== null && cargado < MINIMO.lmstudio) aviso = t('proveedores.lmstudioCargadoPoco', { n: cifra(cargado), minimo: cifra(MINIMO.lmstudio) })
    else if (maximo !== null && maximo < MINIMO.lmstudio) aviso = t('proveedores.lmstudioMaximoPoco', { maximo: cifra(maximo), minimo: cifra(MINIMO.lmstudio) })
    return [{ id: key, en_equipo: true, contexto: null, contexto_cargado: cargado, contexto_maximo: maximo, imagenes: typeof can.vision === 'boolean' ? can.vision : null, tamano_bytes: num(m.size_bytes), parametros: txt(m.params_string), cuantizacion: typeof q === 'string' ? txt(q) : txt(q?.name), aviso: together(can.trained_for_tool_use === false ? t('proveedores.lmstudioSinHerramientas') : null, aviso) }]
  }).slice(0, MAX_MODELOS)
  return { en_marcha: true, modelos, texto: modelos.length ? t('proveedores.lmstudioTiene', { n: modelos.length }) : t('proveedores.lmstudioNinguno') }
}
