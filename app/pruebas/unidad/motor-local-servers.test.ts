// Engine against the servers people run at home for Nemotron models (vLLM, SGLang, TensorRT-LLM, llama.cpp, Ollama), faked on
// 127.0.0.1: the key in both headers, thinking and tool calls that arrive as text because the server has no parser, a model
// still loading, a server that takes too long to start answering, and a 403 with no key. Each fixture says which file of which
// version of the server or chat template its shape comes from (read on 25-12-2026; none of those servers was run).
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { test } from 'node:test'
import { llamarAnthropic, type LlamadaModelo } from '../../electron/motor/cliente-anthropic.ts'
import { llamarOpenAI } from '../../electron/motor/cliente-openai.ts'
import { ErrorProveedor, limitsSaid } from '../../electron/motor/http.ts'
import { leerEntrada, type ProveedorMotor } from '../../electron/motor/protocolo.ts'
import { anthropic, openai, proveedorPega } from '../motor-pega.ts'

type Protocol = 'anthropic' | 'openai'
type Cleanup = { after: (f: () => Promise<void> | void) => void }

function call(url: string, protocol: Protocol, o: Partial<LlamadaModelo> = {}, provider: Partial<ProveedorMotor> = {}): LlamadaModelo & { shown: string[] } {
  const shown: string[] = []
  return {
    proveedor: { protocolo: protocol, url: protocol === 'openai' ? `${url}/v1` : url, modelo: 'nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16', contexto: 262_144, imagenes: false, precio_usd_mtok: null, cabecera: null, own: true, ...provider },
    clave: null, sistema: 'You are a test agent.', historial: [{ rol: 'persona', partes: [{ texto: 'hello' }] }],
    herramientas: [{ nombre: 'leer', descripcion: 'Reads', esquema: { type: 'object', properties: { ruta: { type: 'string' } } } }],
    salidaMax: 1000, paso: { imagenes: false, leer: () => ({ falta: 'no' }) }, senal: new AbortController().signal, alTexto: (t) => shown.push(t), shown, ...o,
  }
}
const send = (protocol: Protocol, l: LlamadaModelo) => (protocol === 'anthropic' ? llamarAnthropic(l) : llamarOpenAI(l))

async function fails(p: Promise<unknown>): Promise<ErrorProveedor> {
  try {
    await p
  } catch (e) {
    assert.ok(e instanceof ErrorProveedor, String(e))
    return e
  }
  assert.fail('it did not fail')
}

async function fake(t: Cleanup) {
  const p = await proveedorPega()
  t.after(() => p.cerrar())
  return p
}

test('key header «ambas»: the Messages client sends x-api-key and Authorization: Bearer (vLLM and SGLang only read the second)', async (t) => {
  // vLLM v0.36.0 entrypoints/serve/middleware/authenticate.py reads only `Authorization`; SGLang v1.0.1 srt/utils/auth.py, the same.
  const p = await fake(t)
  p.meter({ trozos: anthropic({ texto: 'ok' }) }, { trozos: anthropic({ texto: 'ok' }) }, { trozos: anthropic({ texto: 'ok' }) })
  await llamarAnthropic(call(p.url, 'anthropic', { clave: 'sk-local-0123456789' }, { cabecera: 'ambas' }))
  assert.equal(p.peticiones[0]!.cabeceras['x-api-key'], 'sk-local-0123456789')
  assert.equal(p.peticiones[0]!.cabeceras.authorization, 'Bearer sk-local-0123456789')
  // Without a key, neither.
  await llamarAnthropic(call(p.url, 'anthropic', {}, { cabecera: 'ambas' }))
  assert.equal(p.peticiones[1]!.cabeceras['x-api-key'], undefined)
  assert.equal(p.peticiones[1]!.cabeceras.authorization, undefined)
  // Anthropic itself stays with x-api-key alone.
  await llamarAnthropic(call(p.url, 'anthropic', { clave: 'sk-local-0123456789' }, { cabecera: 'x-api-key' }))
  assert.equal(p.peticiones[2]!.cabeceras.authorization, undefined)
})

const start = (cabecera: unknown, more: object = {}) => leerEntrada(JSON.stringify({
  tipo: 'empezar', sesion: 's1', retomar: false, proyecto: '/tmp/p', estado: null, datos: '/tmp/d',
  proveedor: { protocolo: 'anthropic', url: 'http://127.0.0.1:8000', modelo: 'm', contexto: 32_768, imagenes: false, precio_usd_mtok: null, cabecera, ...more },
  clave: 'sk-local-0123456789', instrucciones: '', herramientas_talos: null, topes: { vueltas: 1, gasto_usd: 0 }, permisos: 'normal', encierro: { programa: '/usr/bin/bwrap' },
}))

test('key header «ambas»: `empezar` accepts it, and still rejects an unknown one', () => {
  for (const c of ['x-api-key', 'bearer', 'ambas', null]) {
    const r = start(c)
    assert.ok(r.ok && r.m.tipo === 'empezar' && r.m.proveedor.cabecera === c, JSON.stringify(r))
  }
  const bad = start('both')
  assert.ok(!bad.ok && /proveedor\.cabecera/.test(bad.error))
})

test('`own`: whether it is a server of the person is what the launcher says, never guessed from the address or the key; missing, it is not', () => {
  const own = (more: object) => {
    const r = start('ambas', more)
    return r.ok && r.m.tipo === 'empezar' ? r.m.proveedor.own : r
  }
  assert.equal(own({ own: true, url: 'https://nemotron.casa.example' }), true)
  assert.equal(own({ own: false }), false)
  assert.equal(own({}), false, 'a launcher that does not say it: not even on this machine')
  const bad = start('ambas', { own: 'yes' })
  assert.ok(!bad.ok && /proveedor\.own/.test(bad.error))
})

// What a Nemotron writes: Ollama v0.40.26 model/parsers/nemotron3nano_test.go («thinking then content», «leading open think tag is
// ignored», «thinking with only whitespace after close tag», «empty thinking block»). The chat template opens `<think>` in the
// request, so it is usually missing (NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16 chat_template.jinja, `add_generation_prompt`).
const LOOSE_THINKING: [string, string, string][] = [
  ['Let me think about this...</think>\nHere is my answer.', 'Let me think about this...', 'Here is my answer.'],
  ['<think>\nLet me think about this...</think>\nHere is my answer.', 'Let me think about this...', 'Here is my answer.'],
  ['My thoughts...</think>   \n\t\n   Content here.', 'My thoughts...', 'Content here.'],
  ['The person asks what `</think>` does.\n</think>¡Hecho! `</think>` closes the thinking.', 'The person asks what `</think>` does.', '¡Hecho! `</think>` closes the thinking.'],
  ['</think>\nHere is my answer.', '', 'Here is my answer.'],
  // Bolt E2B and E4B use Gemma 4's marks: vLLM v0.36.0 parser/gemma4.py and examples/tool_chat_template_gemma4.jinja.
  ['<|channel>thought\nLet me see.\n<channel|>Here is my answer.', 'thought\nLet me see.', 'Here is my answer.'],
]

test('thinking that arrives inside the text (server with no reasoning parser): it is counted as thought, not given as the answer; both protocols, with and without streaming', async (t) => {
  const p = await fake(t)
  const json = { 'content-type': 'application/json' }
  for (const [text, thought, answer] of LOOSE_THINKING) {
    p.meter(
      { trozos: openai({ texto: text }) },
      { estado: 200, cabeceras: json, cuerpo: JSON.stringify({ choices: [{ message: { role: 'assistant', content: text, reasoning_content: null, tool_calls: null }, finish_reason: 'stop' }], usage: { prompt_tokens: 5, completion_tokens: 9 } }) },
      { trozos: anthropic({ texto: text }) },
      { estado: 200, cabeceras: json, cuerpo: JSON.stringify({ type: 'message', role: 'assistant', content: [{ type: 'text', text }], stop_reason: 'end_turn', usage: { input_tokens: 5, output_tokens: 9 } }) },
    )
    for (const [protocol, streaming] of [['openai', true], ['openai', false], ['anthropic', true], ['anthropic', false]] as const) {
      const l = call(p.url, protocol)
      const r = await send(protocol, l)
      const which = `${protocol}, streaming ${streaming}: ${JSON.stringify(text)}`
      assert.equal(r.texto, answer, which)
      assert.equal(r.pensado, thought.length, which)
      assert.deepEqual(r.looseThinking, { thought, answer, mark: text.includes('<channel|>') ? '<channel|>' : '</think>', opened: /^\s*<(?:think|\|channel)>/.test(text) }, which)
      if (!streaming) assert.equal(l.shown.join(''), answer, which)
      // Through Messages the thinking is kept as a `thinking` block, to go back with its calls; never as text.
      if (protocol === 'anthropic') assert.deepEqual(r.crudo, [...(thought ? [{ type: 'thinking', thinking: thought, signature: '' }] : []), { type: 'text', text: answer }], which)
    }
  }
})

test('a server that does not say what it spent (no `usage`): the thinking taken out of the text counts in the output, as it was written', async (t) => {
  const thought = 'I think about the base. '.repeat(100).trimEnd()
  for (const protocol of ['openai', 'anthropic'] as const) {
    const p = await proveedorPega()
    t.after(() => p.cerrar())
    const text = `${thought}</think>\nHola.`
    p.meter({ trozos: protocol === 'openai' ? openai({ texto: text, uso: null }) : anthropic({ texto: text }).map((x) => x.replace(/"usage":\{[^}]*\}/, '"usage":null')) })
    const r = await send(protocol, call(p.url, protocol))
    assert.equal(r.texto, 'Hola.', protocol)
    assert.equal(r.sinUso, true, protocol)
    assert.ok(r.tokens.salida >= thought.length / 4, `${protocol}: ${r.tokens.salida} tokens`)
  }
})

test('thinking inside the text, with real calls behind (tool parser on, reasoning parser off): no text is left and the calls stay', async (t) => {
  const p = await fake(t)
  p.meter(
    { trozos: openai({ texto: 'I should read it...</think>\n', llamadas: [{ id: 'call_1', nombre: 'leer', args: '{"ruta":"a.txt"}' }] }) },
    { trozos: anthropic({ texto: 'I should read it...</think>\n', herramientas: [{ id: 'toolu_1', nombre: 'leer', entrada: { ruta: 'a.txt' } }] }) },
  )
  for (const protocol of ['openai', 'anthropic'] as const) {
    const r = await send(protocol, call(p.url, protocol))
    assert.equal(r.texto, '', protocol)
    assert.deepEqual(r.looseThinking, { thought: 'I should read it...', answer: '', mark: '</think>', opened: false }, protocol)
    assert.equal(r.llamadas.length, 1, protocol)
    assert.equal(r.parada, 'herramientas', protocol)
  }
})

test('thinking inside the text cut by the output limit, or with nothing behind: the text stays as it came, never an empty answer', async (t) => {
  const p = await fake(t)
  for (const [text, cut] of [['<think>\nLet me think and think', true], ['Let me think and think', true], ['<think>\nLet me think.</think>\n', false]] as const) {
    p.meter({ trozos: openai({ texto: text, ...(cut ? { fin: 'length' } : {}) }) }, { trozos: anthropic({ texto: text, ...(cut ? { parada: 'max_tokens' } : {}) }) })
    for (const protocol of ['openai', 'anthropic'] as const) {
      const r = await send(protocol, call(p.url, protocol))
      assert.equal(r.texto, text, protocol)
      assert.equal(r.looseThinking, undefined, protocol)
      if (protocol === 'anthropic') assert.deepEqual(r.crudo, [{ type: 'text', text }])
    }
  }
})

test('text that talks about the thinking marks, or a server that already separates the thinking: nothing is taken out', async (t) => {
  const p = await fake(t)
  const texts = [
    'The template closes the thinking with </think> and then answers.',
    'Nemotron writes `</think>`\nbefore the answer.',
    'Example:\n```\nI think...\n</think>\nAnswer\n```\nThat is all.',
    'It goes between <think> and </think>.',
    'The marks are:\n- <think>…</think>: what it thinks\n- the rest: the answer',
    '<think> is the opening mark; it has no closing here.',
    'It says "</think>".',
  ]
  for (const texto of texts) {
    p.meter({ trozos: openai({ texto }) }, { trozos: anthropic({ texto }) })
    for (const protocol of ['openai', 'anthropic'] as const) {
      const r = await send(protocol, call(p.url, protocol))
      assert.equal(r.texto, texto)
      assert.equal(r.pensado, 0)
      assert.equal(r.looseThinking, undefined)
    }
  }
  const texto = 'The model wrote:\nhmm\n</think>\nand then the answer.'
  p.meter({ trozos: openai({ razonamiento: { texto: 'I think', campo: 'reasoning' }, texto }) }, { trozos: anthropic({ pensamiento: { texto: 'I think', firma: '' }, texto }) })
  for (const protocol of ['openai', 'anthropic'] as const) assert.equal((await send(protocol, call(p.url, protocol))).texto, texto)
})

test('a cloud provider that writes its thinking inside the text stays exactly as it was', async (t) => {
  const text = '<think>\nLet me think...</think>\nHere is my answer.'
  const real = globalThis.fetch
  t.after(() => { globalThis.fetch = real })
  for (const protocol of ['openai', 'anthropic'] as const) {
    globalThis.fetch = () => Promise.resolve(new Response((protocol === 'openai' ? openai({ texto: text }) : anthropic({ texto: text })).join(''), { headers: { 'content-type': 'text/event-stream' } }))
    const r = await send(protocol, call('https://api.example.com', protocol, { clave: 'sk-cloud-0123456789' }, { own: false }))
    assert.equal(r.texto, text, protocol)
    assert.equal(r.pensado, 0, protocol)
    assert.equal(r.looseThinking, undefined, protocol)
  }
})

test('503 «Loading model» (llama.cpp) is marked as loading; any other 503, no', async (t) => {
  // llama.cpp v1.2.0 tools/server/server-http.cpp, `middleware_server_state`.
  const p = await fake(t)
  p.meter(
    { estado: 503, cuerpo: '{"error":{"code":503,"message":"Loading model","type":"unavailable_error"}}' },
    { estado: 503, cuerpo: '{"type":"error","error":{"type":"overloaded_error","message":"Overloaded while loading model weights elsewhere"}}' },
    { estado: 500, cuerpo: '{"error":{"message":"Loading model"}}' },
  )
  const e1 = await fails(llamarOpenAI(call(p.url, 'openai')))
  assert.equal(e1.loading, true)
  assert.equal(e1.clase, 'reintentable')
  for (let i = 0; i < 2; i++) {
    const e = await fails(llamarOpenAI(call(p.url, 'openai')))
    assert.equal(e.loading, false)
    assert.equal(e.clase, 'reintentable')
  }
  // The same words from a cloud provider are a failure like any other.
  p.meter({ estado: 503, cuerpo: '{"error":{"code":503,"message":"Loading model","type":"unavailable_error"}}' })
  const cloud = await fails(llamarOpenAI(call(p.url, 'openai', {}, { own: false })))
  assert.deepEqual([cloud.loading, cloud.clase], [false, 'reintentable'])
})

test('403 with no key (Ollama behind a proxy): it says the server refuses this address, not that the key is wrong, and the agent is not ended; with a key, as before', async (t) => {
  // Ollama v0.40.26 server/routes.go, `allowedHostsMiddleware`: 403 with no body when `Host` is not one of its own names.
  const p = await fake(t)
  p.meter({ estado: 403, cuerpo: '' }, { estado: 403, cuerpo: '' }, { estado: 401, cuerpo: '' })
  const e1 = await fails(llamarAnthropic(call(p.url, 'anthropic')))
  assert.equal(e1.clase, 'peticion')
  assert.equal(e1.estado, 403)
  assert.match(e1.message, /rechaza la conexión desde esta dirección \(403\)/)
  assert.doesNotMatch(e1.message, /clave/)
  const e2 = await fails(llamarAnthropic(call(p.url, 'anthropic', { clave: 'sk-local-0123456789' })))
  assert.equal(e2.clase, 'clave')
  assert.match(e2.message, /no acepta la clave \(403\)/)
  assert.equal((await fails(llamarAnthropic(call(p.url, 'anthropic')))).clase, 'clave', '401 with no key: the server asks for one')
})

test('a server that does not even send the headers (undici cuts at 300 s): it is said with its cause, and told apart to ask again only once; in the cloud, as before', async (t) => {
  // The real error of Node's `fetch`, with the same dispatcher and a shorter limit.
  const silent = createServer((q) => void q.resume())
  await new Promise<void>((ok) => silent.listen(0, '127.0.0.1', ok))
  const key = Symbol.for('undici.globalDispatcher.1')
  const g = globalThis as unknown as Record<symbol, { constructor: new (o: { headersTimeout: number }) => { constructor: never } }>
  await fetch('data:,x')
  const before = g[key]!
  g[key] = new before.constructor({ headersTimeout: 200 })
  t.after(() => {
    g[key] = before
    silent.closeAllConnections()
    silent.close()
  })
  const e = await fails(llamarOpenAI(call(`http://127.0.0.1:${(silent.address() as AddressInfo).port}`, 'openai')))
  assert.deepEqual([e.clase, e.slow], ['reintentable', true])
  assert.equal(e.cobrado, false)
  assert.match(e.message, /lleva 1 min sin empezar a contestar/)
  assert.match(e.message, /el modelo va muy lento en él o no cabe en su gráfica/)
  assert.doesNotMatch(e.message, /este equipo/, 'the server may be in another house')
  // In the cloud that text would be false: it stays retryable, with the usual text.
  const real = globalThis.fetch
  t.after(() => { globalThis.fetch = real })
  globalThis.fetch = () => Promise.reject(new TypeError('fetch failed', { cause: Object.assign(new Error('Headers Timeout Error'), { code: 'UND_ERR_HEADERS_TIMEOUT' }) }))
  const e2 = await fails(llamarOpenAI(call('https://api.example.com', 'openai', { clave: 'sk-cloud-0123456789' }, { own: false })))
  assert.deepEqual([e2.clase, e2.slow], ['reintentable', false])
  assert.match(e2.message, /No se llega al proveedor \(Headers Timeout Error\)/)
})

test('what a server says when it refuses a request: only the figures it gives are read, each for what it is', () => {
  const none = { window: null, input: null, atLeast: false, output: null }
  const says: [string, { window?: number; input?: number; atLeast?: boolean; output?: number } | null][] = [
    ['max_tokens is too large: 32000. This model supports at most 16384 completion tokens, whereas you provided 32000.', { output: 16384 }],
    ['`max_tokens` must be less than or equal to `8192`, the maximum value for `max_tokens` is less than the `context_window` for this model', { output: 8192 }],
    ['max_tokens: 32000 > 8192, which is the maximum allowed number of output tokens for claude-3-5-sonnet', { output: 8192 }],
    ['Invalid max_tokens value, the valid range of max_tokens is [1, 8192]', { output: 8192 }],
    ['max_tokens must be > 0 and <= 4096', { output: 4096 }],
    // vLLM 0.11 to 0.17 (serving_engine.py) and 0.36 (renderers/params.py).
    ["'max_tokens' or 'max_completion_tokens' is too large: 32000. This model's maximum context length is 16384 tokens and your request has 8000 input tokens (32000 > 16384 - 8000).", { window: 16384, input: 8000 }],
    ["This model's maximum context length is 16384 tokens. However, your request has 20000 input tokens. Please reduce the length of the input messages.", { window: 16384, input: 20000 }],
    ["This model's maximum context length is 16384 tokens. However, your prompt contains at least 8193 input tokens, which exceeds this limit even without any output tokens. Please reduce the length of the input prompt.", { window: 16384, input: 8193, atLeast: true }],
    ['max_tokens=32000 cannot be greater than max_model_len=16384. Please request fewer output tokens.', { window: 16384 }],
    // SGLang (tokenizer_manager.py): v1.0.1 and the one after.
    ["Requested token count exceeds the model's maximum context length of 16384 tokens. You requested a total of 40000 tokens: 8000 tokens from the input messages and 32000 tokens for the completion.", { window: 16384, input: 8000 }],
    ["Requested token count exceeds the model's maximum context length. This model's maximum context length is 16384 tokens on this server. You requested a total of 40000 tokens: 8000 tokens from the input messages and 32000 tokens for the completion.", { window: 16384, input: 8000 }],
    ["Requested token count exceeds the model's maximum context length. This server is running with a context length of 16384 tokens.", { window: 16384 }],
    // llama.cpp (server-context.cpp).
    ['request (40000 tokens) exceeds the available context size (32768 tokens), try increasing it', { window: 32768, input: 40000 }],
    // With separators of thousands, and a range written without a space.
    ['`max_tokens` must be less than or equal to `8,192`', { output: 8192 }],
    ["This model's maximum context length is 131,072 tokens. However, your request has 1,050,000 input tokens.", { window: 131_072, input: 1_050_000 }],
    ['Invalid max_tokens value, the valid range of max_tokens is [1,8192]', { output: 8192 }],
    ['Invalid max_tokens value, the valid range of max_tokens is [1,512]', { output: 512 }],
    // A figure no server would be run with is a misread one: nothing is taken from it.
    ['max_tokens must be less than or equal to 8', null],
    ["This model's maximum context length is 131 tokens.", null],
    // Something else, or no figure.
    ['max_tokens must be at least 1, got 0', null],
    ['At most 1 image(s) may be provided in one prompt.', null],
    ["Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.", null],
    ['Cannot use chat template functions because tokenizer.chat_template is not set', null],
    ['DeepSeekR1ReasoningParser reasoning parser could not locate think start/end tokens in the tokenizer!', null],
    ['unexpected tokens remaining in message header: ["to=functions.write"]', null],
    ['Too many tokens requested.', null],
  ]
  for (const [said, limits] of says) assert.deepEqual(limitsSaid(said), limits && { ...none, ...limits }, said)
})
