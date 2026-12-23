// Cliente MCP por stdio (JSON-RPC 2.0, un mensaje por línea) para `talos-mcp`: el motor lo arranca fuera del encierro, como
// hacía Claude Code, con la carpeta del proyecto como raíz (`--raiz`). Sus herramientas llegan al modelo como
// `mcp__talos__<nombre>` (la página ya las reconoce así). Si se cae, sus llamadas dan error y se dice.

import { spawn, type ChildProcess } from 'node:child_process'
import type { OrdenMotor } from './protocolo.ts'
import { t as tr, tEn } from '../../src/idioma/idioma.ts'

export interface HerramientaMcp {
  name: string
  description: string
  inputSchema: Record<string, unknown>
}
export interface ResultadoMcp {
  error: boolean
  texto: string
  imagenes: { tipo: string; base64: string }[]
}
export type EstadoMcp = 'arrancando' | 'conectado' | 'fallido' | 'caido'

const VERSION_MCP = '2025-06-18'
/** talos-mcp contestó con un error sin decir cuál. */
const SIN_DETALLE = 'talos-mcp error'
const MAX_LINEA = 64 * 1024 * 1024
/**
 * Plazo de cada orden de TALOS: sus herramientas esperan como mucho 30 s (D-025). Pasado, la llamada acaba con error aunque
 * `talos-mcp` siga vivo: colgado, o con una respuesta que no se entiende, el turno no se queda trabajando para siempre.
 */
export const PLAZO_LLAMADA_MS = 120_000

/** Variables del sistema que pasan a `talos-mcp` (las demás del motor, no; la clave nunca está en su entorno). */
const PASAN = new Set(['PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LANGUAGE', 'TZ', 'TMPDIR', 'XDG_RUNTIME_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME'])
export function entornoMcp(base: Readonly<Record<string, string | undefined>>, extra: Record<string, string>): Record<string, string> {
  const e: Record<string, string> = {}
  for (const [k, v] of Object.entries(base)) if (v !== undefined && (PASAN.has(k) || /^LC_[A-Z]+$/.test(k))) e[k] = v
  return { ...e, ...extra }
}

export class ClienteMcp {
  estado: EstadoMcp = 'arrancando'
  herramientas: HerramientaMcp[] = []
  /** Por qué falló o se cayó: lo que lee el modelo (en inglés) y lo que lee la persona (en su idioma). */
  motivo = ''
  motivoPersona = ''
  private h: ChildProcess | null = null
  private sigId = 1
  private readonly esperando = new Map<number, { ok: (r: unknown) => void; mal: (e: Error) => void }>()
  private resto = ''
  private readonly orden: OrdenMotor
  private readonly raiz: string
  private readonly registro: (t: string) => void

  constructor(orden: OrdenMotor, raiz: string, registro: (t: string) => void) {
    this.orden = orden
    this.raiz = raiz
    this.registro = registro
  }

  private enviar(m: Record<string, unknown>): void {
    this.h?.stdin?.write(`${JSON.stringify({ jsonrpc: '2.0', ...m })}\n`)
  }

  private pedir(method: string, params: unknown, senal?: AbortSignal, plazoMs?: number): Promise<unknown> {
    if (this.estado === 'caido' || this.estado === 'fallido' || !this.h) return Promise.reject(new Error(`talos-mcp is not available (${this.motivo || this.estado})`))
    const id = this.sigId++
    return new Promise((ok, mal) => {
      let reloj: ReturnType<typeof setTimeout> | undefined
      const dejar = (motivo: string, e: Error) => {
        this.esperando.delete(id)
        clearTimeout(reloj)
        senal?.removeEventListener('abort', alParar)
        this.enviar({ method: 'notifications/cancelled', params: { requestId: id, reason: motivo } })
        mal(e)
      }
      const alParar = () => dejar('parado', new Error('Stopped.'))
      if (senal?.aborted) {
        mal(new Error('Stopped.'))
        return
      }
      senal?.addEventListener('abort', alParar, { once: true })
      if (plazoMs !== undefined) {
        reloj = setTimeout(() => dejar('plazo', new Error(`talos-mcp did not reply in ${Math.round(plazoMs / 1000)} s (or its reply cannot be understood): it is not known whether that TALOS command was done. Check the state before repeating it.`)), plazoMs)
      }
      this.esperando.set(id, {
        ok: (r) => { clearTimeout(reloj); senal?.removeEventListener('abort', alParar); ok(r) },
        mal: (e) => { clearTimeout(reloj); senal?.removeEventListener('abort', alParar); mal(e) },
      })
      this.enviar({ id, method, params })
    })
  }

  private atender(l: string): void {
    let m: { id?: unknown; result?: unknown; error?: { message?: unknown }; method?: unknown }
    try {
      m = JSON.parse(l)
    } catch {
      return
    }
    if (typeof m.id === 'number' && (m.result !== undefined || m.error !== undefined)) {
      const e = this.esperando.get(m.id)
      if (!e) return
      this.esperando.delete(m.id)
      if (m.error) e.mal(new Error(typeof m.error.message === 'string' ? m.error.message.slice(0, 500) : SIN_DETALLE))
      else e.ok(m.result)
      return
    }
    // Una petición del servidor (ping, roots…): se contesta lo mínimo, no se le da nada.
    if (m.id !== undefined && typeof m.method === 'string') {
      if (m.method === 'ping') this.enviar({ id: m.id, result: {} })
      else this.enviar({ id: m.id, error: { code: -32601, message: 'not available' } })
    }
  }

  private caer(motivo: string, persona = motivo): void {
    if (this.estado === 'caido' || this.estado === 'fallido') return
    this.estado = this.estado === 'arrancando' ? 'fallido' : 'caido'
    this.motivo = motivo
    this.motivoPersona = persona
    for (const e of this.esperando.values()) e.mal(new Error(`talos-mcp has crashed (${motivo})`))
    this.esperando.clear()
  }

  private noArranca(e: Error): void {
    this.caer(tEn('en', 'resto.mcp.noArranca', { error: e.message }), tr('resto.mcp.noArranca', { error: e.message }))
  }

  /** Arranca, saluda y lista sus herramientas. No lanza: si falla, `estado` = `fallido` y `motivo` dice por qué. */
  async arrancar(plazoMs: number): Promise<void> {
    const args = [...this.orden.args, '--raiz', this.raiz]
    try {
      this.h = spawn(this.orden.orden, args, { stdio: ['pipe', 'pipe', 'pipe'], env: entornoMcp(process.env, this.orden.env), cwd: this.raiz })
    } catch (e) {
      this.noArranca(e as Error)
      return
    }
    const h = this.h
    h.stdout!.setEncoding('utf8').on('data', (d: string) => {
      this.resto += d
      for (let i = this.resto.indexOf('\n'); i >= 0; i = this.resto.indexOf('\n')) {
        const l = this.resto.slice(0, i)
        this.resto = this.resto.slice(i + 1)
        if (l.trim() !== '') this.atender(l)
      }
      if (this.resto.length > MAX_LINEA) this.resto = ''
    })
    h.stderr!.setEncoding('utf8').on('data', (d: string) => this.registro(`[talos-mcp] ${d.trimEnd().slice(0, 2000)}`))
    h.stdin!.on('error', () => undefined)
    h.on('error', (e) => this.noArranca(e))
    h.on('exit', (c, s) => this.caer(tEn('en', 'resto.mcp.salio', { codigo: String(c ?? s) }), tr('resto.mcp.salio', { codigo: String(c ?? s) })))
    const plazo = new AbortController()
    const t = setTimeout(() => plazo.abort(), plazoMs)
    try {
      await this.pedir('initialize', { protocolVersion: VERSION_MCP, capabilities: {}, clientInfo: { name: 'talos-motor', version: '1.0.0' } }, plazo.signal)
      this.enviar({ method: 'notifications/initialized' })
      const lista: HerramientaMcp[] = []
      let cursor: string | undefined
      for (let i = 0; i < 20; i++) {
        const r = (await this.pedir('tools/list', cursor ? { cursor } : {}, plazo.signal)) as { tools?: unknown[]; nextCursor?: unknown }
        for (const x of Array.isArray(r?.tools) ? r.tools : []) {
          const o = (x ?? {}) as Record<string, unknown>
          if (typeof o.name !== 'string' || !/^[A-Za-z0-9_-]{1,52}$/.test(o.name)) continue
          const esquema = o.inputSchema !== null && typeof o.inputSchema === 'object' ? (o.inputSchema as Record<string, unknown>) : { type: 'object' }
          lista.push({ name: o.name, description: typeof o.description === 'string' ? o.description.slice(0, 8000) : '', inputSchema: esquema.type === 'object' ? esquema : { type: 'object' } })
        }
        if (typeof r?.nextCursor !== 'string' || r.nextCursor === '') break
        cursor = r.nextCursor
      }
      this.herramientas = lista
      if (this.estado === 'arrancando') this.estado = 'conectado'
    } catch (e) {
      const s = Math.round(plazoMs / 1000)
      const dicho = (e as Error).message
      if (plazo.signal.aborted) this.caer(tEn('en', 'resto.noContesta', { s }), tr('resto.noContesta', { s }))
      else this.caer(dicho, dicho === SIN_DETALLE ? tr('resto.mcp.sinDetalle') : dicho)
      this.h?.kill('SIGKILL')
    } finally {
      clearTimeout(t)
    }
  }

  async llamar(nombre: string, args: Record<string, unknown>, senal: AbortSignal, plazoMs = PLAZO_LLAMADA_MS): Promise<ResultadoMcp> {
    let r: unknown
    try {
      r = await this.pedir('tools/call', { name: nombre, arguments: args }, senal, plazoMs)
    } catch (e) {
      return { error: true, texto: (e as Error).message, imagenes: [] }
    }
    const o = (r ?? {}) as { content?: unknown; isError?: unknown; structuredContent?: unknown }
    const textos: string[] = []
    const imagenes: ResultadoMcp['imagenes'] = []
    for (const b of Array.isArray(o.content) ? o.content : []) {
      const x = (b ?? {}) as Record<string, unknown>
      if (x.type === 'text' && typeof x.text === 'string') textos.push(x.text)
      else if (x.type === 'image' && typeof x.data === 'string' && typeof x.mimeType === 'string') imagenes.push({ tipo: x.mimeType, base64: x.data })
      else if (x.type === 'resource' || x.type === 'resource_link') textos.push(JSON.stringify(x).slice(0, 4000))
    }
    if (textos.length === 0 && o.structuredContent !== undefined) textos.push(JSON.stringify(o.structuredContent))
    return { error: o.isError === true, texto: textos.join('\n'), imagenes }
  }

  /** Cierra su entrada (sale solo) y, si no, lo mata al poco. */
  cerrar(): Promise<void> {
    const h = this.h
    if (!h || h.exitCode !== null || h.signalCode !== null) return Promise.resolve()
    return new Promise((ok) => {
      const t = setTimeout(() => { h.kill('SIGKILL'); ok() }, 2000)
      h.once('exit', () => { clearTimeout(t); ok() })
      h.stdin?.end()
    })
  }
}
