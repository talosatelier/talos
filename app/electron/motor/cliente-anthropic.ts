// Cliente de la API de mensajes de Anthropic (y de los compatibles: DeepSeek, Z.ai, MiniMax, Qwen, Kimi, OpenRouter, Ollama,
// LM Studio…), con `fetch` y en streaming. Documentación: https://platform.claude.com/docs/en/build-with-claude/streaming ,
// …/agents-and-tools/tool-use/handle-tool-calls y …/api/migration-2026-10-21 (leídas el 20-12-2026).
// El `usage` de `message_delta` es acumulado; los argumentos de una herramienta llegan a trozos (`input_json_delta`) y se leen
// al cerrar el bloque; el razonamiento (`thinking`, con su firma) se guarda entero para devolverlo.

import { createHash } from 'node:crypto'
import { aAnthropic, type Llamada, type Mensaje, type Paso } from './conversacion.ts'
import { ErrorProveedor, enviar, idDeLlamada, leerArgumentos, leerSSE, textoDeError, type Parada, type Respuesta } from './http.ts'
import { estimarTokens } from './gasto.ts'
import { splitLooseThinking, type KnownThinking } from './loose-output.ts'
import type { ProveedorMotor, Tokens } from './protocolo.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export interface DefHerramienta {
  nombre: string
  descripcion: string
  esquema: Record<string, unknown>
}

export interface LlamadaModelo {
  proveedor: ProveedorMotor
  clave: string | null
  sistema: string
  historial: Mensaje[]
  herramientas: DefHerramienta[]
  salidaMax: number
  paso: Paso
  senal: AbortSignal
  alTexto: (delta: string) => void
  /** El razonamiento de los mensajes anteriores a esta posición del historial no vuelve (tras un 400 de firma: D-280). */
  pensarDesde?: number
  /** How this server gives the thinking, if it has already shown it in this session (only looked at with `proveedor.own`). */
  thinking?: KnownThinking | null
  /** The thinking blocks TALOS made from the text, which carry no signature, do not go back (after a 400 with them in). */
  withoutLoose?: boolean
}

const definiciones = (hs: DefHerramienta[]) => hs.map((h) => ({ name: h.nombre, description: h.descripcion, input_schema: h.esquema }))

/**
 * De qué llamada sale un mensaje del modelo, para saber si su razonamiento firmado puede volver (D-280): la dirección, el
 * modelo, las instrucciones y las herramientas tal como se mandan. Sin la clave. Documentación (leída el 21-12-2026):
 * https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks y …/preserved-thinking .
 */
export function origenAnthropic(l: Pick<LlamadaModelo, 'proveedor' | 'sistema' | 'herramientas'>): string {
  const h = createHash('sha256').update(JSON.stringify([l.proveedor.url.replace(/\/+$/, ''), l.proveedor.modelo, l.sistema, definiciones(l.herramientas)]))
  return `a1:${h.digest('hex').slice(0, 32)}`
}

/**
 * El 400 de la API de Anthropic por un bloque de razonamiento cuya firma no vale: atado a otra conversación (lo que tenía
 * delante cambió) o hecho por otro. La documentación pide reconocerlo por el texto («bound to a different conversation»);
 * también el corto, «Invalid `signature` in `thinking` block».
 */
export function esFirmaDePensarInvalida(e: ErrorProveedor): boolean {
  return e.estado === 400 && (/bound to a different conversation/i.test(e.message) || /invalid `?signature`? in `?(redacted_)?thinking`? block/i.test(e.message))
}

/** La versión de la API: la actual con Anthropic; la que documentan los compatibles con los demás. */
export function versionAnthropic(url: string): string {
  return new URL(url).hostname === 'api.anthropic.com' ? '2026-10-21' : '2023-06-01'
}
const conCache = (url: string) => new URL(url).hostname === 'api.anthropic.com'

export function urlMensajes(base: string): string {
  const b = base.replace(/\/+$/, '')
  return b.endsWith('/v1') ? `${b}/messages` : `${b}/v1/messages`
}

/** El cuerpo de la petición. Con Anthropic, marcas de caché en el sistema y en el último bloque (las herramientas van delante). */
export function cuerpoAnthropic(l: LlamadaModelo): Record<string, unknown> {
  const mensajes = aAnthropic(l.historial, l.paso, { origen: origenAnthropic(l), pensarDesde: l.pensarDesde ?? 0, withoutLoose: l.withoutLoose })
  const cache = conCache(l.proveedor.url)
  if (cache) {
    const ultimo = mensajes.at(-1)?.content.at(-1)
    if (ultimo) ultimo.cache_control = { type: 'ephemeral' }
  }
  const c: Record<string, unknown> = {
    model: l.proveedor.modelo,
    max_tokens: l.salidaMax,
    stream: true,
    system: cache ? [{ type: 'text', text: l.sistema, cache_control: { type: 'ephemeral' } }] : l.sistema,
    messages: mensajes,
  }
  if (l.herramientas.length > 0) c.tools = definiciones(l.herramientas)
  return c
}

function cabeceras(p: ProveedorMotor, clave: string | null): Record<string, string> {
  const h: Record<string, string> = { 'anthropic-version': versionAnthropic(p.url), accept: 'text/event-stream' }
  if (clave !== null) {
    const como = p.cabecera ?? 'x-api-key'
    if (como !== 'x-api-key') h.authorization = `Bearer ${clave}`
    if (como !== 'bearer') h['x-api-key'] = clave
  }
  return h
}

const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : 0)
function leerUso(u: unknown, t: Tokens): void {
  if (u === null || typeof u !== 'object') return
  const o = u as Record<string, unknown>
  if (o.input_tokens !== undefined) t.entrada = num(o.input_tokens)
  if (o.output_tokens !== undefined) t.salida = num(o.output_tokens)
  if (o.cache_read_input_tokens !== undefined) t.cache_leida = num(o.cache_read_input_tokens)
  if (o.cache_creation_input_tokens !== undefined) t.cache_creada = num(o.cache_creation_input_tokens)
}

function parada(v: unknown): Parada {
  switch (v) {
    case 'end_turn': case 'stop_sequence': return 'fin'
    case 'tool_use': return 'herramientas'
    case 'max_tokens': return 'salida_max'
    case 'model_context_window_exceeded': return 'contexto'
    default: return 'otra'
  }
}

interface Bloque {
  tipo: string
  texto: string
  json: string
  id?: string
  nombre?: string
  firma?: string
  datos?: string
}

/** Lo que se ha leído hasta ahora: los bloques y si ya había empezado (y por tanto cobrado). */
function terminar(bloques: Map<number, Bloque>, tokens: Tokens, stop: unknown, sinUso: boolean, known: KnownThinking | null): Respuesta {
  const orden = [...bloques.entries()].sort((a, b) => a[0] - b[0]).map((x) => x[1])
  const crudo: unknown[] = []
  const llamadas: Llamada[] = []
  let texto = ''
  let n = 0
  let pensado = 0
  let looseThinking: Respuesta['looseThinking']
  const how = orden.some((b) => b.tipo === 'thinking' && b.texto !== '') ? 'apart' : known
  for (const b of orden) {
    if (b.tipo === 'text') {
      if (b.texto === '') continue
      const split = texto === '' && !looseThinking ? splitLooseThinking(b.texto, parada(stop) === 'salida_max', how) : null
      if (split && (split.answer !== '' || orden.some((x) => x.tipo === 'tool_use' || (x !== b && x.tipo === 'text' && x.texto !== '')))) {
        // As a `thinking` block it goes back with its calls, where the chat template expects it.
        looseThinking = split
        pensado += split.thought.length
        if (split.thought !== '') crudo.push({ type: 'thinking', thinking: split.thought, signature: '' })
        if (split.answer === '') continue
        b.texto = split.answer
      }
      texto += (texto === '' ? '' : '\n\n') + b.texto
      crudo.push({ type: 'text', text: b.texto })
    } else if (b.tipo === 'tool_use') {
      const id = idDeLlamada(b.id, ++n)
      const a = leerArgumentos(b.json)
      const l: Llamada = 'entrada' in a ? { id, nombre: b.nombre ?? '', entrada: a.entrada } : { id, nombre: b.nombre ?? '', entrada: null, malformada: a.malformada }
      llamadas.push(l)
      crudo.push({ type: 'tool_use', id, name: l.nombre, input: l.entrada ?? {} })
    } else if (b.tipo === 'thinking') {
      pensado += b.texto.length
      crudo.push({ type: 'thinking', thinking: b.texto, signature: b.firma ?? '' })
    } else if (b.tipo === 'redacted_thinking') {
      crudo.push({ type: 'redacted_thinking', data: b.datos ?? '' })
    }
  }
  const p = llamadas.length > 0 && parada(stop) !== 'salida_max' ? 'herramientas' : parada(stop)
  return { texto, llamadas, crudo, tokens, sinUso, parada: p, costeProveedor: null, pensado, ...(looseThinking ? { looseThinking } : {}) }
}

/** Una respuesta sin streaming (algún servidor compatible no lo hace): mismo resultado. */
function deMensajeEntero(o: Record<string, unknown>, known: KnownThinking | null): Respuesta {
  const tokens: Tokens = { entrada: 0, salida: 0, cache_leida: 0, cache_creada: 0 }
  leerUso(o.usage, tokens)
  const bloques = new Map<number, Bloque>()
  const content = Array.isArray(o.content) ? o.content : []
  content.forEach((x, i) => {
    const b = (x ?? {}) as Record<string, unknown>
    const tipo = typeof b.type === 'string' ? b.type : ''
    bloques.set(i, {
      tipo, texto: typeof b.text === 'string' ? b.text : typeof b.thinking === 'string' ? b.thinking : '',
      json: tipo === 'tool_use' ? JSON.stringify(b.input ?? {}) : '', id: b.id as string | undefined, nombre: typeof b.name === 'string' ? b.name : '',
      firma: typeof b.signature === 'string' ? b.signature : undefined, datos: typeof b.data === 'string' ? b.data : undefined,
    })
  })
  return terminar(bloques, tokens, o.stop_reason, o.usage === undefined, known)
}

export async function llamarAnthropic(l: LlamadaModelo): Promise<Respuesta> {
  const known = l.proveedor.own ? (l.thinking ?? null) : 'apart'
  const r = await enviar({ url: urlMensajes(l.proveedor.url), cabeceras: cabeceras(l.proveedor, l.clave), cuerpo: cuerpoAnthropic(l), clave: l.clave, own: l.proveedor.own, senal: l.senal })
  const tipo = r.headers.get('content-type') ?? ''
  if (!tipo.includes('text/event-stream')) {
    let o: unknown
    try {
      o = await r.json()
    } catch {
      throw new ErrorProveedor('reintentable', tr('motor.cli.noSeEntiende'), { cobrado: true })
    }
    if (o === null || typeof o !== 'object') throw new ErrorProveedor('reintentable', tr('motor.cli.noSeEntiende'), { cobrado: true })
    const x = deMensajeEntero(o as Record<string, unknown>, known)
    if (x.texto !== '') l.alTexto(x.texto)
    return { ...x, origen: origenAnthropic(l) }
  }
  const tokens: Tokens = { entrada: 0, salida: 0, cache_leida: 0, cache_creada: 0 }
  const bloques = new Map<number, Bloque>()
  let empezado = false
  let conUso = false
  let stop: unknown = null
  let acabado = false
  // Lo que ya se sabe que ha costado: la entrada del message_start y, de salida, lo dicho o lo escrito hasta ahora (por lo alto).
  const hastaAhora = (): Tokens => ({ ...tokens, salida: Math.max(tokens.salida, estimarTokens([...bloques.values()].reduce((s, b) => s + Buffer.byteLength(b.texto) + b.json.length, 0))) })
  const cortado = (por: string) => new ErrorProveedor('reintentable', tr('motor.cli.respuesta', { por }), { cobrado: empezado, parcial: empezado ? hastaAhora() : null })
  try {
    await leer()
  } catch (e) {
    // Parado a mitad: no se repite, pero lo que ya había empezado se cobra y cuenta.
    if (e instanceof ErrorProveedor && e.clase === 'parado' && empezado) throw new ErrorProveedor('parado', 'Stopped.', { cobrado: true, parcial: hastaAhora() })
    throw e
  }
  if (!acabado) throw cortado(tr('motor.cli.cortada'))
  const x = terminar(bloques, tokens, stop, !conUso, known)
  if (!conUso) x.tokens.salida = estimarTokens(Buffer.byteLength(x.texto) + (x.looseThinking ? x.pensado : 0) + x.llamadas.reduce((s, c) => s + JSON.stringify(c.entrada ?? {}).length, 0))
  return { ...x, origen: origenAnthropic(l) }

  async function leer(): Promise<void> {
    for await (const ev of leerSSE(r, l.senal, cortado)) {
      let d: Record<string, unknown>
      try {
        d = JSON.parse(ev.datos) as Record<string, unknown>
      } catch {
        continue
      }
      const tipoEv = typeof d.type === 'string' ? d.type : ev.evento
      switch (tipoEv) {
        case 'message_start': {
          empezado = true
          const m = (d.message ?? {}) as Record<string, unknown>
          if (m.usage) conUso = true
          leerUso(m.usage, tokens)
          break
        }
        case 'content_block_start': {
          empezado = true
          const i = num(d.index)
          const b = (d.content_block ?? {}) as Record<string, unknown>
          const tipoB = typeof b.type === 'string' ? b.type : ''
          bloques.set(i, {
            tipo: tipoB, texto: typeof b.text === 'string' ? b.text : '', json: '',
            id: typeof b.id === 'string' ? b.id : undefined, nombre: typeof b.name === 'string' ? b.name : undefined, datos: typeof b.data === 'string' ? b.data : undefined,
          })
          if (tipoB === 'text' && typeof b.text === 'string' && b.text !== '') l.alTexto(b.text)
          break
        }
        case 'content_block_delta': {
          const b = bloques.get(num(d.index))
          const delta = (d.delta ?? {}) as Record<string, unknown>
          if (!b) break
          if (delta.type === 'text_delta' && typeof delta.text === 'string') {
            b.texto += delta.text
            l.alTexto(delta.text)
          } else if (delta.type === 'input_json_delta' && typeof delta.partial_json === 'string') b.json += delta.partial_json
          else if (delta.type === 'thinking_delta' && typeof delta.thinking === 'string') b.texto += delta.thinking
          else if (delta.type === 'signature_delta' && typeof delta.signature === 'string') b.firma = delta.signature
          break
        }
        case 'message_delta': {
          const delta = (d.delta ?? {}) as Record<string, unknown>
          if (delta.stop_reason !== undefined) stop = delta.stop_reason
          if (d.usage) conUso = true
          leerUso(d.usage, tokens)
          break
        }
        case 'message_stop':
          acabado = true
          break
        case 'error': {
          const e = (d.error ?? {}) as Record<string, unknown>
          // Lo que dice el proveedor, sin la clave ni trozos de ella (H12).
          const t = typeof e.message === 'string' ? textoDeError(e.message, l.clave) : 'error'
          const clase = e.type === 'overloaded_error' || e.type === 'api_error' || e.type === 'rate_limit_error' ? 'reintentable' : 'peticion'
          throw new ErrorProveedor(clase, tr('motor.cli.haCortado', { error: t }), { cobrado: empezado, parcial: empezado ? { ...tokens } : null, refused: l.proveedor.own && bloques.size === 0 && e.type === 'invalid_request_error' ? t : null })
        }
        default:
          break
      }
      if (acabado) break
    }
  }
}
