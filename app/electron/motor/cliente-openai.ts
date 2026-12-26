// Cliente de chat completions (OpenAI y compatibles: Mistral, Gemini, xAI, OpenRouter, Ollama, LM Studio…), con `fetch` y en
// streaming. Documentación: https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
// (citada en la investigación U8, 20-12-2026). Los argumentos de una herramienta llegan a trozos y **como texto JSON** que
// puede no ser válido («Validate the arguments in your code»): se comprueban al acabar. El uso solo llega si se pide
// `stream_options.include_usage`; si no llega, se estima por lo alto y se dice.

import { aOpenAI, type Llamada } from './conversacion.ts'
import type { LlamadaModelo } from './cliente-anthropic.ts'
import { estimarTokens } from './gasto.ts'
import { ErrorProveedor, enviar, idDeLlamada, leerArgumentos, leerSSE, textoDeError, type Parada, type Respuesta } from './http.ts'
import { splitLooseThinking, type KnownThinking } from './loose-output.ts'
import type { Tokens } from './protocolo.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export const urlChat = (base: string): string => `${base.replace(/\/+$/, '')}/chat/completions`

/** OpenAI pide `max_completion_tokens`; los compatibles entienden `max_tokens`. */
const campoSalida = (url: string): string => (new URL(url).hostname === 'api.openai.com' ? 'max_completion_tokens' : 'max_tokens')

export function cuerpoOpenAI(l: LlamadaModelo): Record<string, unknown> {
  const c: Record<string, unknown> = {
    model: l.proveedor.modelo,
    messages: aOpenAI(l.sistema, l.historial, l.paso),
    stream: true,
    stream_options: { include_usage: true },
    [campoSalida(l.proveedor.url)]: l.salidaMax,
  }
  if (l.herramientas.length > 0) c.tools = l.herramientas.map((h) => ({ type: 'function', function: { name: h.nombre, description: h.descripcion, parameters: h.esquema } }))
  return c
}

const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : 0)

function leerUso(u: unknown): { tokens: Tokens; coste: number | null } | null {
  if (u === null || typeof u !== 'object') return null
  const o = u as Record<string, unknown>
  const det = (o.prompt_tokens_details ?? {}) as Record<string, unknown>
  const cache = num(det.cached_tokens)
  const entrada = num(o.prompt_tokens)
  return {
    tokens: { entrada: Math.max(0, entrada - cache), salida: num(o.completion_tokens), cache_leida: cache, cache_creada: 0 },
    coste: typeof o.cost === 'number' && Number.isFinite(o.cost) && o.cost >= 0 ? o.cost : null,
  }
}

function parada(v: unknown): Parada {
  switch (v) {
    case 'stop': return 'fin'
    case 'tool_calls': case 'function_call': return 'herramientas'
    case 'length': return 'salida_max'
    default: return 'otra'
  }
}

interface Trozo {
  id: string | null
  nombre: string
  args: string
}

/** Lo que pensó aparte del texto: `reasoning` (Ollama) o `reasoning_content` (DeepSeek, vLLM), en un `delta` o en el `message`. */
const razonamiento = (o: Record<string, unknown>): string => (typeof o.reasoning === 'string' ? o.reasoning : typeof o.reasoning_content === 'string' ? o.reasoning_content : '')

function terminar(texto: string, trozos: Map<number, Trozo>, fin: unknown, uso: { tokens: Tokens; coste: number | null } | null, pensado: string, known: KnownThinking | null): Respuesta {
  const llamadas: Llamada[] = []
  let n = 0
  for (const [, t] of [...trozos.entries()].sort((a, b) => a[0] - b[0])) {
    const id = idDeLlamada(t.id, ++n)
    const a = leerArgumentos(t.args)
    if (t.nombre === '') llamadas.push({ id, nombre: '', entrada: null, malformada: 'the call does not say which tool' })
    else llamadas.push('entrada' in a ? { id, nombre: t.nombre, entrada: a.entrada } : { id, nombre: t.nombre, entrada: null, malformada: a.malformada })
  }
  const p = llamadas.length > 0 && parada(fin) !== 'salida_max' ? 'herramientas' : parada(fin)
  // Sin `usage`, lo pensado también cuenta en la salida: se ha escrito (y cobrado) aunque no se enseñe.
  const tokens = uso?.tokens ?? { entrada: 0, salida: estimarTokens(Buffer.byteLength(texto) + Buffer.byteLength(pensado) + [...trozos.values()].reduce((s, t) => s + t.args.length + t.nombre.length, 0)), cache_leida: 0, cache_creada: 0 }
  const base = { llamadas, tokens, sinUso: uso === null, parada: p, costeProveedor: uso?.coste ?? null }
  const split = splitLooseThinking(texto, parada(fin) === 'salida_max', pensado === '' ? known : 'apart')
  if (split && (split.answer !== '' || llamadas.length > 0)) return { ...base, texto: split.answer, pensado: split.thought.length, looseThinking: split }
  return { ...base, texto, pensado: pensado.length }
}

export async function llamarOpenAI(l: LlamadaModelo): Promise<Respuesta> {
  const known = l.proveedor.own ? (l.thinking ?? null) : 'apart'
  const cab: Record<string, string> = { accept: 'text/event-stream' }
  if (l.clave !== null) cab.authorization = `Bearer ${l.clave}`
  const r = await enviar({ url: urlChat(l.proveedor.url), cabeceras: cab, cuerpo: cuerpoOpenAI(l), clave: l.clave, own: l.proveedor.own, senal: l.senal })
  const tipo = r.headers.get('content-type') ?? ''
  if (!tipo.includes('text/event-stream')) {
    let o: Record<string, unknown>
    try {
      o = (await r.json()) as Record<string, unknown>
    } catch {
      throw new ErrorProveedor('reintentable', tr('motor.cli.noSeEntiende'), { cobrado: true })
    }
    const ch = (Array.isArray(o?.choices) ? o.choices[0] : null) as Record<string, unknown> | null
    const msg = (ch?.message ?? {}) as Record<string, unknown>
    const texto = typeof msg.content === 'string' ? msg.content : ''
    const trozos = new Map<number, Trozo>()
    ;(Array.isArray(msg.tool_calls) ? msg.tool_calls : []).forEach((c: unknown, i: number) => {
      const x = (c ?? {}) as Record<string, unknown>
      const f = (x.function ?? {}) as Record<string, unknown>
      trozos.set(i, { id: typeof x.id === 'string' ? x.id : null, nombre: typeof f.name === 'string' ? f.name : '', args: typeof f.arguments === 'string' ? f.arguments : '' })
    })
    const x = terminar(texto, trozos, ch?.finish_reason, leerUso(o.usage), razonamiento(msg), known)
    if (x.texto !== '') l.alTexto(x.texto)
    return x
  }
  let texto = ''
  let pensado = ''
  const trozos = new Map<number, Trozo>()
  let fin: unknown = null
  let uso: { tokens: Tokens; coste: number | null } | null = null
  let empezado = false
  let hecho = false
  // Sin `usage` hasta el final: de lo cortado se sabe la salida escrita (por lo alto); la entrada la pone el motor con su estimación.
  const hastaAhora = (): Tokens => ({ entrada: 0, salida: estimarTokens(Buffer.byteLength(texto) + Buffer.byteLength(pensado) + [...trozos.values()].reduce((s, t) => s + t.args.length + t.nombre.length, 0)), cache_leida: 0, cache_creada: 0 })
  const cortado = (por: string) => new ErrorProveedor('reintentable', tr('motor.cli.respuesta', { por }), { cobrado: empezado, parcial: empezado ? hastaAhora() : null })
  try {
    await leer()
  } catch (e) {
    if (e instanceof ErrorProveedor && e.clase === 'parado' && empezado) throw new ErrorProveedor('parado', 'Stopped.', { cobrado: true, parcial: hastaAhora() })
    throw e
  }
  // Sin `[DONE]` pero con el motivo de fin, la respuesta está entera (algún compatible no lo manda).
  if (!hecho && fin === null) throw cortado(tr('motor.cli.cortada'))
  return terminar(texto, trozos, fin, uso, pensado, known)

  async function leer(): Promise<void> {
    for await (const ev of leerSSE(r, l.senal, cortado)) {
      if (ev.datos.trim() === '[DONE]') {
        hecho = true
        break
      }
      let d: Record<string, unknown>
      try {
        d = JSON.parse(ev.datos) as Record<string, unknown>
      } catch {
        continue
      }
      if (d.error) {
        const e = (typeof d.error === 'object' ? d.error : { message: String(d.error) }) as Record<string, unknown>
        // Lo que dice el proveedor, sin la clave ni trozos de ella (H12).
        const error = textoDeError(String(e.message ?? 'error'), l.clave)
        throw new ErrorProveedor('reintentable', tr('motor.cli.haCortado', { error }), { cobrado: empezado, refused: l.proveedor.own && !empezado && e.code === 400 ? error : null })
      }
      empezado = true
      const u = leerUso(d.usage)
      if (u) uso = u
      const ch = (Array.isArray(d.choices) ? d.choices[0] : null) as Record<string, unknown> | null
      if (!ch) continue
      if (ch.finish_reason !== null && ch.finish_reason !== undefined) fin = ch.finish_reason
      const delta = (ch.delta ?? {}) as Record<string, unknown>
      pensado += razonamiento(delta)
      if (typeof delta.content === 'string' && delta.content !== '') {
        texto += delta.content
        l.alTexto(delta.content)
      }
      if (Array.isArray(delta.tool_calls)) {
        for (const c of delta.tool_calls) {
          const x = (c ?? {}) as Record<string, unknown>
          const i = typeof x.index === 'number' ? x.index : trozos.size
          const t = trozos.get(i) ?? { id: null, nombre: '', args: '' }
          if (typeof x.id === 'string' && x.id !== '') t.id = x.id
          const f = (x.function ?? {}) as Record<string, unknown>
          if (typeof f.name === 'string') t.nombre = t.nombre === '' || t.nombre === f.name ? f.name : t.nombre + f.name
          if (typeof f.arguments === 'string') t.args += f.arguments
          trozos.set(i, t)
        }
      }
    }
  }
}
