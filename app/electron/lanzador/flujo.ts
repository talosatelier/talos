// Del flujo JSON de `claude -p --output-format stream-json` a los eventos de la página (§5). Lo que llega del agente
// puede intentar dar órdenes: aquí solo se sacan los campos conocidos y se pasan a texto llano recortado (§2.4); nada
// del flujo se copia tal cual a un objeto que vaya a la página. Sin efectos.

import { StringDecoder } from 'node:string_decoder'
import type { Evento } from '../../src/api/agentes.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

type SinBase<T> = T extends unknown ? Omit<T, 'agente' | 'sesion' | 'n' | 't'> : never
export type EventoSuelto = SinBase<Evento>

export const MAX = {
  texto: 100_000,
  parcial: 20_000,
  entrada: 4000,
  /**
   * Lo que se enseña de un permiso, en bytes: por encima solo se puede denegar. Una entrada la escribe el modelo en una
   * respuesta, que no pasa de 32 000 tokens (`medido.ts`): cabe a 8 bytes por token, el doble de lo que da un guion.
   */
  entradaPermiso: 256 * 1024,
  resultado: 4000,
  error: 600,
  lista: 300,
  nombre: 200,
}

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g
const SUELTO = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g

/** Texto llano: sin caracteres de control (salvo salto de línea y tabulador), sin mitades de carácter, recortado. */
export function limpiarTexto(s: string, max: number): { texto: string; recortado: boolean } {
  let t = s.replace(/\r\n?/g, '\n').replace(CONTROL, '').replace(SUELTO, '�')
  const recortado = t.length > max
  if (recortado) t = `${t.slice(0, max)}…`
  return { texto: t, recortado }
}

/** Lo que no se ve, o parece un espacio normal y no lo es: control, formato, sin asignar, medios caracteres, relleno. */
const INVISIBLE = /(?! )[\p{C}\p{Z}\p{Default_Ignorable_Code_Point}\u2800]/gu

/**
 * La entrada de un permiso, para que lo que lee la persona sea lo que se ejecuta: su JSON entero, sin borrar ni cambiar
 * nada; lo que no se ve, escrito con su código (`\u009b`). Leerlo como JSON da exactamente lo que se pidió (§2.3).
 */
export function entradaFiel(entrada: object): { texto: string; recortada: boolean } {
  const json = JSON.stringify(entrada)
  // Un carácter es un byte como poco: pasado el tope en caracteres ya no cabe, y no hace falta mirar el resto.
  const t = Buffer.from(json.slice(0, MAX.entradaPermiso + 1).replace(INVISIBLE, (c) => {
    let r = ''
    for (let i = 0; i < c.length; i++) r += `\\u${c.charCodeAt(i).toString(16).padStart(4, '0')}`
    return r
  }))
  if (t.length <= MAX.entradaPermiso) return { texto: t.toString(), recortada: false }
  return { texto: `${new StringDecoder('utf8').write(t.subarray(0, MAX.entradaPermiso))}…`, recortada: true }
}

const llano = (v: unknown, max: number): string => limpiarTexto(typeof v === 'string' ? v : '', max).texto
const numero = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const objeto = (v: unknown): Record<string, unknown> | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const listaDeTextos = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x) => typeof x === 'string').slice(0, MAX.lista).map((x) => llano(x, MAX.nombre)) : [])

/** Contenido de un resultado de herramienta (texto o bloques) como texto llano. */
function contenidoATexto(c: unknown): string {
  if (typeof c === 'string') return c
  if (Array.isArray(c)) {
    return c.map((b) => {
      const o = objeto(b)
      if (o?.type === 'text' && typeof o.text === 'string') return o.text
      if (o?.type === 'image') return '[imagen]'
      return `[${typeof o?.type === 'string' ? o.type.slice(0, 40) : 'bloque'}]`
    }).join('\n')
  }
  return c === undefined || c === null ? '' : JSON.stringify(c)
}

export interface Traduccion {
  eventos: EventoSuelto[]
  /** Acabó una respuesta (`result`). */
  fin: boolean
  /** El agente está haciendo algo (texto, herramienta): no está esperando un mensaje. */
  actividad: boolean
  /** Identificador de sesión que trae la línea, si trae. */
  sesion: string | null
  /** La línea es de una llamada al modelo del hilo principal (una vuelta): su identificador de mensaje. */
  llamada: string | null
  /**
   * Lo que dice de su cuenta de gasto (`medido.ts`, puntos 3 y 4): `despierta` (va a trabajar, aunque nadie le haya escrito),
   * `gasta` (hay una respuesta en marcha que dirá su gasto en el `result`) o `reposo` (nada en marcha ni en cola).
   */
  marcha: 'despierta' | 'gasta' | 'reposo' | null
  /** El `uuid` de un mensaje escrito que ya ha leído (no uno que tiene en cola, o que suelta sin leer al interrumpirlo). */
  leido: string | null
  /** Cuántas órdenes en segundo plano quedan vivas (al acabar una, sigue él solo). */
  tareas: number | null
  /** La línea es de un subagente: gasta sin que lo pare el presupuesto y sin decirlo en USD a tiempo. */
  subagente: boolean
}

/** Los trabajos en segundo plano que llaman al modelo por su cuenta (una orden de terminal, `local_bash`, no). */
const esSubagente = (tipo: unknown): boolean => typeof tipo === 'string' && /agent|workflow|teammate|remote/.test(tipo)

/** Traduce una línea del flujo. Una línea que no es JSON se dice (`linea_rota`) y no rompe nada. */
export function traducir(linea: string, cuenta: string): Traduccion {
  const r: Traduccion = { eventos: [], fin: false, actividad: false, sesion: null, llamada: null, marcha: null, leido: null, tareas: null, subagente: false }
  let v: unknown
  try {
    v = JSON.parse(linea)
  } catch {
    r.eventos.push({ tipo: 'agente.error', codigo: 'linea_rota', texto: tr('resto.flujo.lineaRota', { linea: llano(linea, 200) }) })
    return r
  }
  const m = objeto(v)
  if (!m) {
    r.eventos.push({ tipo: 'agente.error', codigo: 'linea_rota', texto: tr('resto.flujo.noMensaje') })
    return r
  }
  if (typeof m.session_id === 'string' && /^[0-9a-f-]{36}$/.test(m.session_id)) r.sesion = m.session_id
  const principal = m.parent_tool_use_id === null || m.parent_tool_use_id === undefined
  if (!principal && (m.type === 'assistant' || m.type === 'user' || m.type === 'stream_event')) r.subagente = true
  switch (m.type) {
    case 'command_lifecycle':
      if (typeof m.command_uuid === 'string' && (m.state === 'started' || m.state === 'completed')) r.leido = m.command_uuid
      return r
    case 'system': {
      if (m.subtype === 'session_state_changed') r.marcha = m.state === 'idle' ? 'reposo' : 'despierta'
      else if (m.subtype === 'background_tasks_changed') {
        const tareas = Array.isArray(m.tasks) ? m.tasks.map(objeto) : []
        r.tareas = tareas.length
        r.subagente = tareas.some((t) => esSubagente(t?.task_type))
      } else if (m.subtype === 'task_started') r.subagente = esSubagente(m.task_type)
      else if (m.subtype === 'status' && m.status === 'requesting') r.marcha = 'gasta'
      else if (m.subtype === 'init') {
        r.marcha = 'gasta'
        const mcp = Array.isArray(m.mcp_servers)
          ? m.mcp_servers.slice(0, MAX.lista).map((s) => {
              const o = objeto(s)
              return { nombre: llano(o?.name, MAX.nombre), estado: llano(o?.status, MAX.nombre) }
            })
          : []
        r.eventos.push({ tipo: 'agente.inicio', modelo: llano(m.model, MAX.nombre), herramientas: listaDeTextos(m.tools), mcp, skills: listaDeTextos(m.skills) })
      } else if (m.subtype === 'api_retry') {
        r.eventos.push({ tipo: 'agente.error', codigo: 'reintento', texto: tr('resto.flujo.reintento', { n: numero(m.attempt) ?? '?', de: numero(m.max_retries) ?? '?', error: llano(m.error, 100) }) })
      }
      return r
    }
    case 'stream_event': {
      const ev = objeto(m.event)
      const d = objeto(ev?.delta)
      const id = objeto(ev?.message)?.id
      if (ev?.type === 'message_start') r.marcha = 'gasta'
      if (ev?.type === 'message_start' && principal && typeof id === 'string') r.llamada = id.slice(0, MAX.nombre)
      if (ev?.type === 'content_block_delta' && d?.type === 'text_delta' && typeof d.text === 'string') {
        r.eventos.push({ tipo: 'agente.texto_parcial', texto: llano(d.text, MAX.parcial) })
        r.actividad = true
      }
      return r
    }
    case 'assistant': {
      const msg = objeto(m.message)
      if (!msg || !Array.isArray(msg.content)) return r
      if (principal && typeof msg.id === 'string') r.llamada = msg.id.slice(0, MAX.nombre)
      for (const b of msg.content) {
        const o = objeto(b)
        if (o?.type === 'text' && typeof o.text === 'string') {
          r.eventos.push({ tipo: 'agente.texto', texto: llano(o.text, MAX.texto) })
        } else if (o?.type === 'tool_use') {
          let entrada: string
          try {
            entrada = JSON.stringify(o.input ?? null) ?? ''
          } catch {
            entrada = ''
          }
          r.eventos.push({ tipo: 'agente.usa_herramienta', id: llano(o.id, MAX.nombre), nombre: llano(o.name, MAX.nombre), entrada: limpiarTexto(entrada, MAX.entrada).texto })
        }
      }
      r.actividad = true
      return r
    }
    case 'user': {
      const msg = objeto(m.message)
      if (!msg || !Array.isArray(msg.content)) return r
      for (const b of msg.content) {
        const o = objeto(b)
        if (o?.type !== 'tool_result') continue
        const c = limpiarTexto(contenidoATexto(o.content), MAX.resultado)
        r.eventos.push({ tipo: 'agente.resultado', id: llano(o.tool_use_id, MAX.nombre), error: o.is_error === true, contenido: c.texto, recortado: c.recortado })
      }
      r.actividad = r.eventos.length > 0
      return r
    }
    case 'result': {
      const u = objeto(m.usage)
      const tokens = u
        ? { entrada: numero(u.input_tokens) ?? 0, salida: numero(u.output_tokens) ?? 0, cache_leida: numero(u.cache_read_input_tokens) ?? 0, cache_creada: numero(u.cache_creation_input_tokens) ?? 0 }
        : null
      const negados = Array.isArray(m.permission_denials) ? m.permission_denials.slice(0, MAX.lista).map((d) => llano(objeto(d)?.tool_name, MAX.nombre)) : []
      const como = llano(typeof m.terminal_reason === 'string' ? m.terminal_reason : m.subtype, MAX.nombre) || 'desconocido'
      r.eventos.push({ tipo: 'agente.fin_respuesta', como, coste_estimado_usd: numero(m.total_cost_usd), tokens, negados })
      // Contexto usado: lo que entró en la última llamada al modelo; el máximo, el del modelo principal.
      const iter = Array.isArray(u?.iterations) ? objeto(u!.iterations.at(-1)) : null
      if (iter) {
        const usado = (numero(iter.input_tokens) ?? 0) + (numero(iter.cache_read_input_tokens) ?? 0) + (numero(iter.cache_creation_input_tokens) ?? 0) + (numero(iter.output_tokens) ?? 0)
        const usos = objeto(m.modelUsage)
        const primero = usos ? objeto(Object.values(usos)[0]) : null
        r.eventos.push({ tipo: 'agente.contexto', usado, maximo: numero(primero?.contextWindow) })
      }
      r.fin = true
      return r
    }
    case 'rate_limit_event': {
      const i = objeto(m.rate_limit_info)
      const reinicio = numero(i?.resetsAt)
      r.eventos.push({
        tipo: 'cuenta.limite', cuenta, utilizacion: numero(i?.utilization), se_reinicia: reinicio === null ? null : reinicio * 1000,
        ventana: typeof i?.rateLimitType === 'string' ? llano(i.rateLimitType, 60) : null, estado: typeof i?.status === 'string' ? llano(i.status, 60) : null,
      })
      return r
    }
    default:
      return r
  }
}

/**
 * Corta lo que llega por stdout en líneas. Una línea de más de `max` caracteres no se guarda entera (no se deja que
 * el agente llene la memoria): sale como `DEMASIADO_LARGA` cuando por fin acaba.
 */
export class CortadorDeLineas {
  static readonly DEMASIADO_LARGA = '\u0000demasiado-larga'
  private resto = ''
  private larga = false
  private readonly max: number
  constructor(max = 16 * 1024 * 1024) {
    this.max = max
  }

  meter(trozo: string): string[] {
    const salida: string[] = []
    let t = trozo
    for (;;) {
      const i = t.indexOf('\n')
      if (i < 0) break
      const parte = t.slice(0, i)
      t = t.slice(i + 1)
      if (this.larga || this.resto.length + parte.length > this.max) salida.push(CortadorDeLineas.DEMASIADO_LARGA)
      else {
        const l = (this.resto + parte).replace(/\r$/, '')
        if (l !== '') salida.push(l)
      }
      this.resto = ''
      this.larga = false
    }
    if (!this.larga) {
      if (this.resto.length + t.length > this.max) {
        this.larga = true
        this.resto = ''
      } else this.resto += t
    }
    return salida
  }

  /** Lo que quedaba sin salto de línea al cerrarse la salida. */
  fin(): string[] {
    const l = this.larga ? CortadorDeLineas.DEMASIADO_LARGA : this.resto.replace(/\r$/, '')
    this.resto = ''
    this.larga = false
    return l === '' ? [] : [l]
  }
}
