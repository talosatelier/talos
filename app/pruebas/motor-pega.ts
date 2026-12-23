// Proveedores de pega para las pruebas del motor, sin red: un servidor HTTP local que contesta como dice la documentación de
// la API de mensajes de Anthropic (server-sent events `message_start` … `message_stop`) y de chat completions (trozos `delta`,
// `usage` al final con `stream_options.include_usage`, `[DONE]`). Cada petición se lleva la siguiente respuesta del guion; se
// apuntan todas (cabeceras y cuerpo) para mirar qué mandó el motor. También sabe fallar: estado HTTP, cortar a mitad, ir lento.

import { createServer, type IncomingHttpHeaders, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'

export interface RespuestaPega {
  estado?: number
  cabeceras?: Record<string, string>
  /** Trozos que se escriben uno a uno (ya en formato SSE). */
  trozos?: string[]
  /** Cuerpo entero (para errores o respuestas sin streaming). */
  cuerpo?: string
  /** Tras escribir este número de trozos, se corta la conexión. */
  cortarTras?: number
  /** Espera entre trozos, en ms. */
  lento?: number
}
export interface PeticionVista {
  ruta: string
  cabeceras: IncomingHttpHeaders
  cuerpo: Record<string, unknown>
}

export interface Pega {
  url: string
  peticiones: PeticionVista[]
  /** Añade respuestas al guion. */
  meter: (...r: RespuestaPega[]) => void
  cerrar: () => Promise<void>
}

/** Corta la conexión cuando lo escrito ya ha salido (si no, se perdería con el corte). */
async function cortar(res: ServerResponse): Promise<void> {
  await new Promise<void>((ok) => res.write('', () => ok()))
  await new Promise((ok) => setTimeout(ok, 30))
  res.socket?.destroy()
}

export async function proveedorPega(guion: RespuestaPega[] = []): Promise<Pega> {
  const cola = [...guion]
  const peticiones: PeticionVista[] = []
  const abiertas = new Set<ServerResponse>()
  const srv = createServer((req, res) => {
    let b = ''
    req.setEncoding('utf8')
    req.on('data', (d: string) => { b += d })
    req.on('end', async () => {
      let cuerpo: Record<string, unknown> = {}
      try {
        cuerpo = JSON.parse(b) as Record<string, unknown>
      } catch {
        // se apunta vacío
      }
      peticiones.push({ ruta: req.url ?? '', cabeceras: req.headers, cuerpo })
      const r = cola.shift()
      if (!r) {
        res.writeHead(500, { 'content-type': 'application/json' }).end('{"error":{"message":"guion acabado"}}')
        return
      }
      abiertas.add(res)
      res.on('close', () => abiertas.delete(res))
      if (r.cuerpo !== undefined) {
        res.writeHead(r.estado ?? 200, { 'content-type': 'application/json', ...r.cabeceras }).end(r.cuerpo)
        return
      }
      res.writeHead(r.estado ?? 200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache', ...r.cabeceras })
      const trozos = r.trozos ?? []
      for (let i = 0; i < trozos.length; i++) {
        if (r.cortarTras !== undefined && i >= r.cortarTras) {
          await cortar(res)
          return
        }
        if (res.destroyed) return
        res.write(trozos[i])
        if (r.lento) await new Promise((ok) => setTimeout(ok, r.lento))
      }
      if (r.cortarTras !== undefined && r.cortarTras >= trozos.length) {
        await cortar(res)
        return
      }
      res.end()
    })
  })
  await new Promise<void>((ok) => srv.listen(0, '127.0.0.1', ok))
  const { port } = srv.address() as AddressInfo
  return {
    url: `http://127.0.0.1:${port}`,
    peticiones,
    meter: (...r) => cola.push(...r),
    cerrar: () => new Promise((ok) => {
      for (const r of abiertas) r.socket?.destroy()
      srv.close(() => ok())
    }),
  }
}

const sse = (evento: string, datos: unknown) => `event: ${evento}\ndata: ${JSON.stringify(datos)}\n\n`

export interface ContestaA {
  texto?: string
  /** Bloque de razonamiento (con firma) delante del texto. */
  pensamiento?: { texto: string; firma: string }
  herramientas?: { id: string; nombre: string; entrada?: unknown; json?: string }[]
  uso?: { entrada: number; salida: number; cache_leida?: number; cache_creada?: number }
  parada?: string
}

/** Una respuesta en streaming de la API de mensajes de Anthropic, con el texto y los argumentos partidos en trozos. */
export function anthropic(c: ContestaA): string[] {
  const u = c.uso ?? { entrada: 100, salida: 20 }
  const t: string[] = [sse('message_start', { type: 'message_start', message: { id: 'msg_pega', type: 'message', role: 'assistant', content: [], model: 'pega', stop_reason: null, stop_sequence: null, usage: { input_tokens: u.entrada, output_tokens: 1, cache_read_input_tokens: u.cache_leida ?? 0, cache_creation_input_tokens: u.cache_creada ?? 0 } } })]
  let i = 0
  if (c.pensamiento) {
    t.push(sse('content_block_start', { type: 'content_block_start', index: i, content_block: { type: 'thinking', thinking: '', signature: '' } }))
    t.push(sse('content_block_delta', { type: 'content_block_delta', index: i, delta: { type: 'thinking_delta', thinking: c.pensamiento.texto } }))
    t.push(sse('content_block_delta', { type: 'content_block_delta', index: i, delta: { type: 'signature_delta', signature: c.pensamiento.firma } }))
    t.push(sse('content_block_stop', { type: 'content_block_stop', index: i }))
    i++
  }
  if (c.texto !== undefined) {
    t.push(sse('content_block_start', { type: 'content_block_start', index: i, content_block: { type: 'text', text: '' } }))
    t.push(sse('ping', { type: 'ping' }))
    const mitad = Math.ceil(c.texto.length / 2)
    for (const trozo of [c.texto.slice(0, mitad), c.texto.slice(mitad)]) if (trozo !== '') t.push(sse('content_block_delta', { type: 'content_block_delta', index: i, delta: { type: 'text_delta', text: trozo } }))
    t.push(sse('content_block_stop', { type: 'content_block_stop', index: i }))
    i++
  }
  for (const h of c.herramientas ?? []) {
    t.push(sse('content_block_start', { type: 'content_block_start', index: i, content_block: { type: 'tool_use', id: h.id, name: h.nombre, input: {} } }))
    const json = h.json ?? JSON.stringify(h.entrada ?? {})
    t.push(sse('content_block_delta', { type: 'content_block_delta', index: i, delta: { type: 'input_json_delta', partial_json: '' } }))
    for (let k = 0; k < json.length; k += 7) t.push(sse('content_block_delta', { type: 'content_block_delta', index: i, delta: { type: 'input_json_delta', partial_json: json.slice(k, k + 7) } }))
    t.push(sse('content_block_stop', { type: 'content_block_stop', index: i }))
    i++
  }
  const parada = c.parada ?? ((c.herramientas?.length ?? 0) > 0 ? 'tool_use' : 'end_turn')
  t.push(sse('message_delta', { type: 'message_delta', delta: { stop_reason: parada, stop_sequence: null }, usage: { output_tokens: u.salida } }))
  t.push(sse('message_stop', { type: 'message_stop' }))
  return t
}

export interface ContestaO {
  texto?: string
  /** Lo pensado, aparte del texto: `delta.reasoning` (Ollama) o `delta.reasoning_content` (DeepSeek, vLLM). */
  razonamiento?: { texto: string; campo: 'reasoning' | 'reasoning_content' }
  llamadas?: { id?: string; nombre: string; args: string }[]
  uso?: { entrada: number; salida: number; cache?: number; coste?: number } | null
  fin?: string
}

/** Una respuesta en streaming de chat completions: trozos `delta` (las llamadas por índice y a trozos), `usage` y `[DONE]`. */
export function openai(c: ContestaO): string[] {
  const base = { id: 'chatcmpl-pega', object: 'chat.completion.chunk', created: 1, model: 'pega' }
  const d = (delta: unknown, fin: string | null = null) => `data: ${JSON.stringify({ ...base, choices: [{ index: 0, delta, finish_reason: fin }] })}\n\n`
  const t = [d({ role: 'assistant', content: '' })]
  if (c.razonamiento) {
    const r = c.razonamiento
    const mitad = Math.ceil(r.texto.length / 2)
    t.push(d({ content: '', [r.campo]: r.texto.slice(0, mitad) }), d({ content: '', [r.campo]: r.texto.slice(mitad) }))
  }
  if (c.texto) {
    const mitad = Math.ceil(c.texto.length / 2)
    t.push(d({ content: c.texto.slice(0, mitad) }), d({ content: c.texto.slice(mitad) }))
  }
  ;(c.llamadas ?? []).forEach((l, i) => {
    t.push(d({ tool_calls: [{ index: i, id: l.id ?? `call_${i}`, type: 'function', function: { name: l.nombre, arguments: '' } }] }))
    for (let k = 0; k < l.args.length; k += 5) t.push(d({ tool_calls: [{ index: i, function: { arguments: l.args.slice(k, k + 5) } }] }))
  })
  t.push(d({}, c.fin ?? ((c.llamadas?.length ?? 0) > 0 ? 'tool_calls' : 'stop')))
  if (c.uso !== null) {
    const u = c.uso ?? { entrada: 100, salida: 20 }
    t.push(`data: ${JSON.stringify({ ...base, choices: [], usage: { prompt_tokens: u.entrada, completion_tokens: u.salida, total_tokens: u.entrada + u.salida, prompt_tokens_details: { cached_tokens: u.cache ?? 0 }, ...(u.coste !== undefined ? { cost: u.coste } : {}) } })}\n\n`)
  }
  t.push('data: [DONE]\n\n')
  return t
}
