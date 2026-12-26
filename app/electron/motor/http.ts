// Lo común a los dos clientes: la llamada HTTP (con `fetch`, sin SDK), los fallos del proveedor en tres clases (la clave no vale,
// se puede reintentar, no se puede) y la lectura de server-sent events. MOTOR.md §4: 401/403 → para; 429 y 5xx → hasta 3
// reintentos con espera; cortes de red → lo mismo. Si la llamada ya había empezado a contestar, pudo cobrarse: se marca
// `cobrado` para que el motor lo diga y lo apunte antes de repetir.

import type { Llamada } from './conversacion.ts'
import type { SplitText } from './loose-output.ts'
import { esLocal, type Tokens } from './protocolo.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export type Parada = 'fin' | 'herramientas' | 'salida_max' | 'contexto' | 'otra'

/** Lo que devuelve una llamada al modelo, ya en la forma del motor. */
export interface Respuesta {
  texto: string
  llamadas: Llamada[]
  /** Bloques de Anthropic tal cual (con el razonamiento firmado), para devolverlos en la vuelta siguiente. */
  crudo?: unknown[]
  /** De qué llamada sale (`origenAnthropic`), para saber si su razonamiento puede volver (D-280). */
  origen?: string
  tokens: Tokens
  /** El proveedor no dijo cuántos tokens: `tokens` es una estimación por lo alto. */
  sinUso: boolean
  parada: Parada
  /** Lo que dice el proveedor que costó, si lo dice (OpenRouter), en USD. */
  costeProveedor: number | null
  /** Caracteres de lo que pensó aparte del texto (`thinking`, `reasoning`, `reasoning_content`); no se enseña. */
  pensado: number
  /** The thinking came inside the text (a server with no reasoning parser) and has been taken out of `texto`, which is never left empty without calls. */
  looseThinking?: SplitText
}

export type ClaseDeFallo = 'clave' | 'reintentable' | 'peticion' | 'parado'

export class ErrorProveedor extends Error {
  readonly clase: ClaseDeFallo
  readonly estado: number | null
  /** Lo que pide esperar el proveedor (`retry-after`), en ms. */
  readonly esperaMs: number | null
  /** Ya había empezado a contestar: esa llamada pudo cobrarse. */
  readonly cobrado: boolean
  /** Lo que se sabía de sus tokens cuando se cortó. */
  readonly parcial: Tokens | null
  /** The server says it is still loading the model: waiting is enough. */
  readonly loading: boolean
  /** A server of the person's own did not even send the headers in the 300 s `fetch` waits: asked again only once. */
  readonly slow: boolean
  /** What a server of the person's own said when it refused the request itself, before answering anything: a 400, or the same inside a 200 (SGLang). */
  readonly refused: string | null
  constructor(clase: ClaseDeFallo, texto: string, o: { estado?: number | null; esperaMs?: number | null; cobrado?: boolean; parcial?: Tokens | null; loading?: boolean; slow?: boolean; refused?: string | null } = {}) {
    super(texto)
    this.clase = clase
    this.estado = o.estado ?? null
    this.esperaMs = o.esperaMs ?? null
    this.cobrado = o.cobrado ?? false
    this.parcial = o.parcial ?? null
    this.loading = o.loading ?? false
    this.slow = o.slow ?? false
    this.refused = o.refused ?? null
  }
}

/** What a server says of itself when it refuses a request. `atLeast`: it did not count the whole input. */
export interface LimitsSaid {
  window: number | null
  input: number | null
  atLeast: boolean
  output: number | null
}
/** No server is run with a window or a limit of the answer below this: such a figure has been misread, and is not used. */
const LEAST_LIMIT = 256
/** The figures in the words of vLLM, SGLang and llama.cpp when it does not fit, and those of a limit of the answer. null: there are none, and nothing is guessed. */
export function limitsSaid(said: string): LimitsSaid | null {
  // «8,192» is one figure; «[1,8192]» and «[1,512]» are a range.
  const text = said.replace(/[`'"]/g, '').replace(/(?<!\[\d*)(\d),(?=\d{3}(?!\d))/g, '$1')
  const count = (re: RegExp): number | null => {
    const m = re.exec(text)
    return m ? Number(m.slice(1).find((x) => x !== undefined)) : null
  }
  const figure = (re: RegExp): number | null => {
    const n = count(re)
    return n !== null && n >= LEAST_LIMIT ? n : null
  }
  const window = figure(/context length (?:is|of) (\d+)|available context size \((\d+)|cannot be greater than max_\w+=(\d+)/i)
  // «at most 16384 completion tokens», «max_tokens must be less than or equal to 8192», «max_tokens: 32000 > 8192», «the valid range of max_tokens is [1, 8192]».
  const output = window !== null ? null : figure(/at most (\d+) (?:completion|output) tokens|max_\w*tokens\b[^.]{0,40}?(?:(?:less than or equal to|at most|<=|≤|\d >) ?|\[\d+, ?)(\d+)/i)
  if (window === null && output === null) return null
  const input = count(/(\d+) tokens from the input messages|(?:has|contains(?: at least)?) (\d+) input tokens|request \((\d+) tokens\)/i)
  return { window, input, atLeast: input !== null && /contains at least \d+ input tokens/i.test(text), output }
}

/** Reintentos tras el primer intento (MOTOR.md §4). */
export const REINTENTOS = 3
/** Lo más que se espera entre dos intentos aunque el proveedor pida más. */
export const ESPERA_MAX_MS = 60_000
/** Sin nada del proveedor en este tiempo (ni un `ping`), la llamada se da por cortada. */
export const PLAZO_INACTIVO_MS = Number(process.env.TALOS_ENGINE_IDLE_TIMEOUT_MS) || 300_000
/** De un error del proveedor se lee como mucho esto, y durante este tiempo: solo se enseñan unas letras. */
export const MAX_CUERPO_ERROR = 20_000
const PLAZO_ERROR_MS = 10_000
/** Base de la espera entre intentos: 1×, 2×, 4×. */
const ESPERA_BASE_MS = Number(process.env.TALOS_ENGINE_BASE_WAIT_MS) || 2000
/** How long a server that says it is loading the model is waited for: tens of GB from a slow disk take many minutes. */
export const LOADING_LIMIT_MS = Number(process.env.TALOS_ENGINE_LOADING_TIMEOUT_MS) || 30 * 60_000

export const esperaDeIntento = (intento: number, pedida: number | null): number =>
  Math.min(ESPERA_MAX_MS, pedida ?? ESPERA_BASE_MS * 2 ** (intento - 1))

/** `retry-after` en segundos o como fecha. */
export function leerRetryAfter(v: string | null): number | null {
  if (v === null || v.trim() === '') return null
  const s = Number(v)
  if (Number.isFinite(s) && s >= 0) return Math.round(s * 1000)
  const f = Date.parse(v)
  return Number.isFinite(f) ? Math.max(0, f - Date.now()) : null
}

const REINTENTABLES = new Set([408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529])

/**
 * Quita la clave, entera o en trozos de 12 caracteres o más, de un texto (un proveedor puede devolver parte de ella). Copia de
 * `sinClave` del lanzador (`lanzador/proveedores.ts`, D-269), con el mismo criterio: importarla traería al motor la lista de
 * proveedores y su comprobación al cargar (D-273). Una prueba compara las dos.
 */
export function sinClave(texto: string, clave: string | null | undefined): string {
  if (!clave || clave.length < 8) return texto
  let t = texto.split(clave).join('[clave]')
  for (let n = clave.length - 1; n >= 12; n--) {
    for (let i = 0; i + n <= clave.length; i++) {
      const trozo = clave.slice(i, i + n)
      if (t.includes(trozo)) t = t.split(trozo).join('[clave]')
    }
  }
  return t
}

/**
 * Texto llano y corto para un mensaje de error; si el proveedor repitiera la clave, entera o a trozos, no se enseña (H12).
 * `cortado`: el cuerpo no se leyó entero; si acaba en un principio de la clave, por corto que sea, se quita.
 */
export function textoDeError(cuerpo: string, clave: string | null, cortado = false): string {
  let t = cuerpo
  try {
    const o = JSON.parse(cuerpo) as { error?: { message?: unknown } | string; message?: unknown }
    const m = typeof o.error === 'string' ? o.error : typeof o.error?.message === 'string' ? o.error.message : typeof o.message === 'string' ? o.message : null
    if (m) t = m
  } catch {
    // no es JSON: va el texto
  }
  // eslint-disable-next-line no-control-regex
  t = t.replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g, '').replace(/\s+/g, ' ').trim()
  // Después de limpiar (un carácter de control en medio no la salva) y antes de recortar. La entera siempre (también una clave
  // corta); los trozos, con el criterio del lanzador.
  if (clave) t = sinClave(t.split(clave).join('[clave]'), clave)
  if (clave && cortado) {
    let n = Math.min(clave.length - 1, t.length)
    while (n > 0 && !t.endsWith(clave.slice(0, n))) n--
    t = t.slice(0, t.length - n)
  }
  return t.length > 300 ? `${t.slice(0, 300)}…` : t
}

/** llama.cpp while it reads the model from disk: 503 «Loading model» to everything (`middleware_server_state` in its `server-http.cpp`). */
export const saysLoading = (status: number, message: string): boolean => status === 503 && /^loading model\.?$/i.test(message)

export interface Peticion {
  url: string
  cabeceras: Record<string, string>
  cuerpo: unknown
  clave: string | null
  /** A server of the person's own (`ProveedorMotor.own`). */
  own?: boolean
  senal: AbortSignal
  /** Lo que se espera el cuerpo de un error (las pruebas lo acortan). */
  plazoErrorMs?: number
}

/**
 * El cuerpo de un error, con tope y plazo: con lo que haya llegado basta. Con lector propio, como `leerSSE`: el `abort` de
 * `fetch` puede no llegar a un cuerpo a medias si antes ha pasado el recolector de memoria.
 */
async function leerCuerpoDeError(r: Response, senal: AbortSignal, plazoMs: number): Promise<{ texto: string; cortado: boolean }> {
  if (!r.body) return { texto: '', cortado: false }
  const lector = r.body.getReader()
  const dec = new TextDecoder()
  let texto = ''
  let bytes = 0
  let cortado = false
  const cortar = () => {
    cortado = true
    void lector.cancel().catch(() => undefined)
  }
  senal.addEventListener('abort', cortar, { once: true })
  const reloj = setTimeout(cortar, plazoMs)
  try {
    while (!senal.aborted) {
      const { done, value } = await lector.read()
      if (done) break
      const cabe = value.subarray(0, MAX_CUERPO_ERROR - bytes)
      bytes += cabe.length
      texto += dec.decode(cabe, { stream: true })
      if (bytes >= MAX_CUERPO_ERROR) {
        cortar()
        break
      }
    }
  } catch {
    // Se cortó la conexión: con lo que haya llegado.
    cortado = true
  } finally {
    clearTimeout(reloj)
    senal.removeEventListener('abort', cortar)
  }
  return { texto, cortado }
}

/**
 * Manda la petición y devuelve la respuesta con 200. Lo demás, como `ErrorProveedor`. Sin redirecciones: una a otro sitio
 * se llevaría la clave. Con clave, por http solo a este equipo.
 */
export async function enviar(p: Peticion): Promise<Response> {
  const u = new URL(p.url)
  if (p.clave !== null && u.protocol === 'http:' && !esLocal(u)) throw new ErrorProveedor('peticion', tr('motor.http.sinCifrar'))
  const started = Date.now()
  let r: Response
  try {
    r = await fetch(p.url, { method: 'POST', headers: { 'content-type': 'application/json', 'user-agent': 'talos-motor/1', ...p.cabeceras }, body: JSON.stringify(p.cuerpo), signal: p.senal, redirect: 'error' })
  } catch (e) {
    if (p.senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
    const causa = (e as Error).cause instanceof Error ? ((e as Error).cause as Error).message : (e as Error).message
    if (((e as Error).cause as { code?: unknown } | undefined)?.code === 'UND_ERR_HEADERS_TIMEOUT' && p.own) {
      throw new ErrorProveedor('reintentable', tr('motor.http.slowStart', { min: Math.max(1, Math.round((Date.now() - started) / 60_000)) }), { slow: true })
    }
    if (/redirect/i.test(causa)) throw new ErrorProveedor('peticion', tr('motor.http.redirige'))
    throw new ErrorProveedor('reintentable', tr('motor.http.noLlega', { causa }))
  }
  if (r.ok) return r
  const cuerpo = await leerCuerpoDeError(r, p.senal, p.plazoErrorMs ?? PLAZO_ERROR_MS)
  if (p.senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
  const texto = textoDeError(cuerpo.texto, p.clave, cuerpo.cortado)
  if (r.status === 403 && p.clave === null) throw new ErrorProveedor('peticion', tr('motor.http.refused', { texto: texto ? `: ${texto}` : '' }), { estado: 403 })
  if (r.status === 401 || r.status === 403) throw new ErrorProveedor('clave', tr('motor.http.clave', { estado: r.status, texto: texto ? `: ${texto}` : '' }), { estado: r.status })
  if (REINTENTABLES.has(r.status)) throw new ErrorProveedor('reintentable', tr('motor.http.ahoraNo', { estado: r.status, texto: texto ? `: ${texto}` : '' }), { estado: r.status, esperaMs: leerRetryAfter(r.headers.get('retry-after')), loading: p.own === true && saysLoading(r.status, texto) })
  if (r.status === 404) throw new ErrorProveedor('peticion', tr('motor.http.404', { texto: texto ? `: ${texto}` : '' }), { estado: 404 })
  throw new ErrorProveedor('peticion', tr('motor.http.rechaza', { estado: r.status, texto: texto ? `: ${texto}` : '' }), { estado: r.status, refused: p.own && r.status === 400 ? texto || '400' : null })
}

export interface EventoSSE {
  evento: string
  datos: string
}

/**
 * Los server-sent events de un cuerpo, uno a uno. Si pasa `PLAZO_INACTIVO_MS` sin llegar nada, corta. `alCortar` decide qué
 * error se lanza (el cliente sabe si ya había empezado a cobrar).
 */
export async function* leerSSE(r: Response, senal: AbortSignal, alCortar: (por: string) => ErrorProveedor): AsyncGenerator<EventoSSE> {
  if (!r.body) throw alCortar(tr('motor.http.sinCuerpo'))
  const lector = r.body.getReader()
  const dec = new TextDecoder()
  let resto = ''
  let evento = ''
  let datos: string[] = []
  let inactivo: ReturnType<typeof setTimeout> | null = null
  let porInactivo = false
  const armar = () => {
    if (inactivo) clearTimeout(inactivo)
    inactivo = setTimeout(() => {
      porInactivo = true
      void lector.cancel().catch(() => undefined)
    }, PLAZO_INACTIVO_MS)
  }
  const alParar = () => void lector.cancel().catch(() => undefined)
  senal.addEventListener('abort', alParar, { once: true })
  try {
    armar()
    for (;;) {
      let trozo: Awaited<ReturnType<typeof lector.read>>
      try {
        trozo = await lector.read()
      } catch (e) {
        if (senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
        throw alCortar(tr('motor.http.cortada', { error: (e as Error).message }))
      }
      if (senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
      if (porInactivo) throw alCortar(tr('motor.http.inactivo', { s: Math.round(PLAZO_INACTIVO_MS / 1000) }))
      if (trozo.done) break
      armar()
      resto += dec.decode(trozo.value, { stream: true })
      for (;;) {
        const i = resto.search(/\r\n|\r|\n/)
        if (i < 0) break
        const salto = resto.startsWith('\r\n', i) ? 2 : 1
        const linea = resto.slice(0, i)
        resto = resto.slice(i + salto)
        if (linea === '') {
          if (datos.length > 0) yield { evento: evento || 'message', datos: datos.join('\n') }
          evento = ''
          datos = []
          continue
        }
        if (linea.startsWith(':')) continue
        const dp = linea.indexOf(':')
        const campo = dp < 0 ? linea : linea.slice(0, dp)
        let valor = dp < 0 ? '' : linea.slice(dp + 1)
        if (valor.startsWith(' ')) valor = valor.slice(1)
        if (campo === 'event') evento = valor
        else if (campo === 'data') datos.push(valor)
      }
      if (resto.length > 64 * 1024 * 1024) throw alCortar(tr('motor.http.lineaGrande'))
    }
    if (senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
    if (datos.length > 0) yield { evento: evento || 'message', datos: datos.join('\n') }
  } finally {
    if (inactivo) clearTimeout(inactivo)
    senal.removeEventListener('abort', alParar)
  }
}

/** Un objeto JSON de unos argumentos, o por qué no lo es. */
export function leerArgumentos(t: string): { entrada: Record<string, unknown> } | { malformada: string } {
  if (t.trim() === '') return { entrada: {} }
  let v: unknown
  try {
    v = JSON.parse(t)
  } catch (e) {
    return { malformada: `the arguments are not valid JSON (${(e as Error).message.slice(0, 120)})` }
  }
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return { malformada: 'the arguments are not a JSON object' }
  return { entrada: v as Record<string, unknown> }
}

/** Un identificador de llamada que aceptan las dos API (`^[a-zA-Z0-9_-]+$`). */
export function idDeLlamada(v: unknown, n: number): string {
  if (typeof v === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(v)) return v
  const limpio = typeof v === 'string' ? v.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40) : ''
  return `${limpio || 'llamada'}_${n}_${Math.random().toString(36).slice(2, 8)}`
}
