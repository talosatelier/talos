// What TALOS reads from a model server the person runs (`compatible`, Ollama, LM Studio), against fake servers on 127.0.0.1 that
// answer with the shape the code of each server gives (file and version in each fixture). No real server, no real key.
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createServer, type IncomingHttpHeaders } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import type { ProveedorDeLista } from '../../src/api/agentes.ts'
import { leerEntrada } from '../../electron/motor/protocolo.ts'
import { cabeceraParaMotor, cuentasDelMotor } from '../../electron/lanzador/cuenta-motor.ts'
import { Cuentas, type Cifrador } from '../../electron/lanzador/cuentas.ts'
import { askCompatible, checkAccount, comprobarCuenta, listarParaPagina, modelIdPattern, modelosLocales, redDeVerdad, resolver, validarUrl, waitForCompatible } from '../../electron/lanzador/proveedores.ts'
import { validarPeticion } from '../../electron/lanzador/validar.ts'
import { filaDeLocal, formularioDe, leerLocales, modelIdPattern as modelIdPatternOfPage, modelosParaElegir, paraMandar } from '../../src/cuentas/cuentas.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'

const KEY = 'sk-local-0123456789abcdefXYZ'
const CIPHER: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}

interface Asked { method: string; path: string; headers: IncomingHttpHeaders; body: string }
interface Answer { status: number; body?: unknown }

async function server(t: TestContext, answer: (p: Asked) => Answer) {
  const asked: Asked[] = []
  const s = createServer((req, res) => {
    let body = ''
    req.setEncoding('utf8')
    req.on('data', (d: string) => { body += d })
    req.on('end', () => {
      const p = { method: req.method ?? '', path: req.url ?? '', headers: req.headers, body }
      asked.push(p)
      const r = answer(p)
      res.writeHead(r.status, { 'content-type': 'application/json' }).end(JSON.stringify(r.body ?? {}))
    })
  })
  await new Promise<void>((ok) => s.listen(0, '127.0.0.1', ok))
  t.after(() => new Promise<void>((ok) => { s.closeAllConnections(); s.close(() => ok()) }))
  return { url: `http://127.0.0.1:${(s.address() as AddressInfo).port}`, asked }
}
const RED = redDeVerdad()

/** vLLM v0.36.0: `ModelCard` in `vllm/entrypoints/serve/engine/protocol.py`, filled in `vllm/entrypoints/openai/models/serving.py`. */
const VLLM = { object: 'list', data: [{ id: 'nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16', object: 'model', created: 1766650000, owned_by: 'vllm', root: 'nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16', parent: null, max_model_len: 262144, permission: [{ id: 'modelperm-1', object: 'model_permission' }] },
  { id: 'my-lora', object: 'model', created: 1766650000, owned_by: 'vllm', root: '/loras/my-lora', parent: 'nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16', max_model_len: null, permission: [] }] }
/** SGLang v1.0.1: `ModelCard` in `python/sglang/srt/entrypoints/openai/protocol.py`, filled in `http_server.py` (`available_models`). */
const SGLANG = { object: 'list', data: [{ id: 'nvidia/NVIDIA-Nemotron-3-Super-120B-A12B-BF16', object: 'model', created: 1766650000, owned_by: 'sglang', root: 'nvidia/NVIDIA-Nemotron-3-Super-120B-A12B-BF16', parent: null, max_model_len: 131072 }] }
/** TensorRT-LLM v1.3.0: `ModelCard` in `tensorrt_llm/serve/openai_protocol.py`: no window. */
const TRTLLM = { object: 'list', data: [{ id: 'nemotron', object: 'model', created: 1766650000, owned_by: 'tensorrt_llm' }] }
/** llama.cpp v1.2.0: `get_res_model_info` in `tools/server/server-context.cpp` (`meta.n_ctx` is the window of each slot; `n_ctx_train`, the training one). */
const llamacpp = (id: string, meta: Record<string, unknown>, input = ['text']) => ({ id, aliases: [], tags: [], object: 'model', architecture: { input_modalities: input, output_modalities: ['text'] }, created: 1766650000, owned_by: 'llamacpp',
  meta: { vocab_type: 2, n_vocab: 131072, n_embd: 2688, n_params: 31577937344, size: 24653000000, ftype: 'Q4_K - Medium', ...meta } })
/** llama.cpp v1.2.0 with several models: `get_router_models` in `tools/server/server-models.cpp`; not loaded, only `context_length`, which is `n_ctx_train`. */
const ROUTER_UNLOADED = { id: 'ggml-org/Nemotron-GGUF:Q4_K_M', aliases: [], tags: [], object: 'model', owned_by: 'llamacpp', created: 1766650000, status: { value: 'unloaded', args: [] }, architecture: { input_modalities: ['text'], output_modalities: ['text'] }, source: 'cache', can_remove: true, context_length: 1048576 }

// ---------------------------------------------------------------- 1. the key

/** Who can come in: vLLM v0.36.0 (`vllm/entrypoints/serve/middleware/authenticate.py`) and SGLang v1.0.1 (`python/sglang/srt/utils/auth.py`) only read `Authorization: Bearer`. */
const onlyBearer = (list: unknown) => (p: Asked): Answer => (p.headers.authorization !== `Bearer ${KEY}` ? { status: 401, body: { error: 'Unauthorized' } } : p.path === '/v1/models' ? { status: 200, body: list } : { status: 404, body: { detail: 'Not Found' } })

test('a server that only reads Bearer accepts the key with the Anthropic API: both headers go, when checking and to the engine', async (t) => {
  const s = await server(t, onlyBearer(VLLM))
  const r = await comprobarCuenta('compatible', KEY, { url: s.url, protocolo: 'anthropic' }, RED, 1000)
  assert.ok(!('error' in r))
  assert.equal(r.vale, true, r.texto)
  assert.equal(s.asked[0]!.headers['x-api-key'], KEY)
  assert.equal(s.asked[0]!.headers.authorization, `Bearer ${KEY}`)
  const d = resolver('compatible', KEY, { url: s.url, protocolo: 'anthropic' })
  assert.ok(!('error' in d))
  assert.equal(cabeceraParaMotor(d.cabecera, KEY), 'ambas')
  // With the OpenAI API, only Bearer; without a key, neither.
  const o = resolver('compatible', KEY, { url: s.url, protocolo: 'openai' })
  assert.ok(!('error' in o) && cabeceraParaMotor(o.cabecera, KEY) === 'bearer')
  const n = resolver('compatible', undefined, { url: s.url, protocolo: 'anthropic' })
  assert.ok(!('error' in n) && cabeceraParaMotor(n.cabecera, null) === null)
  await comprobarCuenta('compatible', undefined, { url: s.url, protocolo: 'anthropic' }, RED, 200)
  assert.equal(s.asked.at(-1)!.headers['x-api-key'], undefined)
  assert.equal(s.asked.at(-1)!.headers.authorization, undefined)
})

// ---------------------------------------------------------------- 2. the real window

test('the window of a `compatible` server is the one it says it serves; the training one is never taken for it', async (t) => {
  const cases: [string, unknown, string, number | null][] = [
    ['vLLM', VLLM, 'nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16', 262144],
    ['vLLM, an adapter', VLLM, 'my-lora', null],
    ['SGLang', SGLANG, 'nvidia/NVIDIA-Nemotron-3-Super-120B-A12B-BF16', 131072],
    ['TensorRT-LLM', TRTLLM, 'nemotron', null],
    ['llama.cpp', { object: 'list', data: [llamacpp('/m/x.gguf', { n_ctx: 65536, n_ctx_train: 1048576 })] }, '/m/x.gguf', 65536],
    ['llama.cpp of before, only the training one', { object: 'list', data: [llamacpp('/m/x.gguf', { n_ctx_train: 1048576 })] }, '/m/x.gguf', null],
    ['llama.cpp with several, not loaded', { object: 'list', data: [ROUTER_UNLOADED] }, ROUTER_UNLOADED.id, null],
    ['too small', { data: [{ id: 'a', max_model_len: 512 }] }, 'a', null],
    ['not an integer', { data: [{ id: 'a', max_model_len: 4096.5 }] }, 'a', null],
    ['text', { data: [{ id: 'a', max_model_len: '262144' }] }, 'a', null],
    ['another model', SGLANG, 'other', null],
  ]
  for (const [name, list, model, window] of cases) {
    const s = await server(t, (p) => (p.path === '/v1/models' ? { status: 200, body: list } : { status: 404 }))
    for (const op of [{ url: s.url, protocolo: 'anthropic' as const }, { url: `${s.url}/v1`, protocolo: 'openai' as const }]) {
      const t0 = Date.now()
      const r = await askCompatible(model, undefined, op, RED, 5000)
      assert.ok(!('error' in r))
      assert.equal(r.contexto, window, `${name}, ${op.protocolo}`)
      assert.ok(Date.now() - t0 < 4000, `${name}: a server that answers as expected does not wait for the whole timeout`)
    }
  }
})

test('asking the window goes with the key of the account, and what does not answer as expected says nothing and takes the whole timeout', async (t) => {
  const s = await server(t, onlyBearer(VLLM))
  const good = await askCompatible(VLLM.data[0]!.id, KEY, { url: s.url, protocolo: 'anthropic' }, RED, 2000)
  assert.ok(!('error' in good) && good.contexto === 262144)
  for (const key of [undefined, 'sk-another-0123456789']) {
    const t0 = Date.now()
    assert.deepEqual(await askCompatible(VLLM.data[0]!.id, key, { url: s.url, protocolo: 'anthropic' }, RED, 300), { contexto: null, imagenes: null })
    assert.ok(Date.now() - t0 >= 275, `${Date.now() - t0} ms`)
  }
})

test('D-265: the window is asked of two servers at a time at most, however many accounts are looked at', async () => {
  let live = 0
  let most = 0
  const slow: typeof RED = async () => {
    most = Math.max(most, ++live)
    await new Promise((ok) => setTimeout(ok, 60))
    live--
    return { estado: 200, cuerpo: JSON.stringify(VLLM) }
  }
  await Promise.all(Array.from({ length: 6 }, (_, i) => askCompatible('x', undefined, { url: `http://127.0.0.1:${9000 + i}`, protocolo: 'openai' }, slow, 1000)))
  assert.equal(most, 2)
})

test('waiting for a server that loads the model: until it lists it, the limit, or it is cut; a failure in between does not end the wait (R2-4), and a refused key does', async (t) => {
  const op = { url: 'http://127.0.0.1:9000', protocolo: 'openai' as const }
  const loading = { estado: 503, cuerpo: '{"error":{"message":"Loading model","type":"unavailable_error","code":503}}' }
  const wait = async (answers: Awaited<ReturnType<typeof RED>>[], signal = new AbortController().signal, limit = 2000) => {
    let asked = 0
    const r = await waitForCompatible('/m/x.gguf', KEY, op, async (_u, h) => { assert.equal(h.Authorization ?? h.authorization, `Bearer ${KEY}`); return answers[Math.min(asked++, answers.length - 1)]! }, signal, 10, limit)
    return { r, asked }
  }
  const list = { estado: 200, cuerpo: JSON.stringify({ data: [llamacpp('/m/x.gguf', { n_ctx: 65536 }, ['text', 'image'])] }) }
  const bad = [{ fallo: 'plazo' as const }, { fallo: 'conexion' as const }, { estado: 502, cuerpo: '<html>' }, { estado: 503, cuerpo: '{"error":{"message":"no slot available"}}' }, { estado: 200, cuerpo: '{"data":[]}' }]
  assert.deepEqual(await wait([loading, ...bad, loading, list]), { r: { contexto: 65536, imagenes: true }, asked: 8 })
  for (const estado of [401, 403]) assert.deepEqual(await wait([loading, { estado, cuerpo: '' }, list]), { r: { contexto: null, imagenes: null, refused: true }, asked: 2 })
  assert.equal((await wait([loading], undefined, 100)).r, null)
  const cut = new AbortController()
  cut.abort()
  assert.deepEqual(await wait([list], cut.signal), { r: null, asked: 0 })
  // 60 s in a row with no good answer: what it says of the model is not known. Each answer takes 25 s here.
  let clock = 0
  t.mock.method(Date, 'now', () => clock)
  const slowly = async (answers: Awaited<ReturnType<typeof RED>>[]) => {
    let asked = 0
    const r = await waitForCompatible('/m/x.gguf', KEY, op, async () => { clock += 25_000; return answers[Math.min(asked++, answers.length - 1)]! }, new AbortController().signal, 1)
    return { r, asked }
  }
  assert.deepEqual(await slowly([loading, bad[2]!, bad[1]!, bad[0]!, loading, bad[3]!, bad[4]!, bad[2]!, list]), { r: { contexto: 65536, imagenes: true }, asked: 9 })
  assert.deepEqual(await slowly([loading, bad[2]!]), { r: { contexto: null, imagenes: null }, asked: 5 })
})

test('D-265: waiting for servers that load a model also asks two at a time at most', async () => {
  let live = 0
  let most = 0
  const slow: typeof RED = async () => {
    most = Math.max(most, ++live)
    await new Promise((ok) => setTimeout(ok, 60))
    live--
    return { estado: 200, cuerpo: JSON.stringify(VLLM) }
  }
  const r = await Promise.all(Array.from({ length: 6 }, (_, i) => waitForCompatible(VLLM.data[0]!.id, undefined, { url: `http://127.0.0.1:${9000 + i}`, protocolo: 'openai' }, slow, new AbortController().signal, 1)))
  assert.equal(most, 2)
  assert.deepEqual(r.map((x) => x?.contexto), Array(6).fill(262144))
})

// ---------------------------------------------------------------- 3. names that are a path

const PATH_NAMES = ['/home/ana/models/Nemotron-3-Nano-30B-Q4_K_M.gguf', '../models/Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf', './nemotron', `/home/ana/.cache/huggingface/hub/models--nvidia--Nemotron/snapshots/${'a1'.repeat(20)}/${'x'.repeat(60)}.gguf`]
const compatiblePage = (): ProveedorDeLista => listarParaPagina().find((p) => p.id === 'compatible')!

test('a model name that is a path (llama.cpp with -m, vLLM with a folder) is listed, chosen, typed and saved, only in `compatible`', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'local-servers-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const s = await server(t, (p) => (p.path === '/v1/models' ? { status: 200, body: { object: 'list', data: PATH_NAMES.map((n) => llamacpp(n, { n_ctx: 8192, n_ctx_train: 131072 })) } } : { status: 404 }))
  const op = { url: `${s.url}/v1`, protocolo: 'openai' as const }
  const r = await comprobarCuenta('compatible', undefined, op, RED, 1000)
  assert.ok(!('error' in r) && r.vale === true)
  assert.deepEqual(r.modelos, PATH_NAMES)
  const p = compatiblePage()
  assert.deepEqual(modelosParaElegir(p, r.modelos!).map((m) => m.id), PATH_NAMES)
  const accounts = new Cuentas(dir, CIPHER, RED)
  for (const modelo of PATH_NAMES) {
    const f = { ...formularioDe(p), url: op.url, modelo }
    assert.ok(paraMandar(p, f, true).ok, modelo)
    assert.equal(validarPeticion({ id: '1', tipo: 'cuenta.guardar', nombre: 'Mine', proveedor: 'compatible', modelo, opciones: op }).ok, true, modelo)
    // The names of the other providers stay as they were.
    for (const other of ['ollama', 'openrouter']) assert.equal(validarPeticion({ id: '1', tipo: 'cuenta.guardar', nombre: 'Mine', proveedor: other, modelo }).ok, false, `${other} ${modelo}`)
    const g = await accounts.guardarCuenta({ nombre: 'Mine', proveedor: 'compatible', modelo, opciones: op })
    assert.ok(!('error' in g), JSON.stringify(g))
    assert.equal(g.cuenta.para_lanzar, true)
    const e = cuentasDelMotor(accounts).paraMotor(g.cuenta.id)
    assert.ok(!('error' in e) && e.proveedor.modelo === modelo, 'it reaches the engine as it is')
  }
})

test('a name with letters of any alphabet, spaces inside or brackets is also taken in `compatible`: listed, typed, saved and accepted by the engine', async (t) => {
  // llama.cpp names the model by the path of its file, and the folder is the one the person has.
  const names = ['/home/ana/Mis modelos/Nemotron (copia) [Q4].gguf', '/srv/diseño/modelo.gguf'.normalize('NFD'), 'D:\\Mis modelos\\nemotrón.gguf', '/home/ana/模型/ネモトロン.gguf', 'मॉडल-३', '𠮷'.repeat(200)]
  const s = await server(t, () => ({ status: 200, body: { object: 'list', data: names.map((n) => llamacpp(n, { n_ctx: 8192 })) } }))
  const op = { url: `${s.url}/v1`, protocolo: 'openai' as const }
  const r = await comprobarCuenta('compatible', undefined, op, RED, 1000)
  assert.ok(!('error' in r))
  assert.deepEqual(r.modelos, names)
  const p = compatiblePage()
  for (const modelo of names) {
    const typed = paraMandar(p, { ...formularioDe(p), url: op.url, modelo }, true)
    assert.ok(typed.ok && typed.modelo === modelo, modelo)
    assert.equal(validarPeticion({ id: '1', tipo: 'cuenta.guardar', nombre: 'Mine', proveedor: 'compatible', modelo, opciones: op }).ok, true, modelo)
    assert.equal(validarPeticion({ id: '1', tipo: 'cuenta.guardar', nombre: 'Mine', proveedor: 'ollama', modelo }).ok, false, modelo)
    const e = leerEntrada(JSON.stringify({
      tipo: 'empezar', sesion: 's1', retomar: false, proyecto: '/tmp/p', estado: null, datos: '/tmp/d', clave: null, instrucciones: '', herramientas_talos: null, topes: { vueltas: 1, gasto_usd: 0 }, permisos: 'normal', encierro: { programa: '/usr/bin/bwrap' },
      proveedor: { protocolo: 'openai', url: op.url, modelo, contexto: 8192, imagenes: false, precio_usd_mtok: null, cabecera: null, own: true },
    }))
    assert.ok(e.ok && e.m.tipo === 'empezar' && e.m.proveedor.modelo === modelo, JSON.stringify(e))
  }
  const bad = paraMandar(p, { ...formularioDe(p), url: op.url, modelo: 'a;b' }, true)
  assert.match((!bad.ok && bad.mal.modelo) || '', /espacios por dentro.*\( \) \[ \]/)
})

test('the page and the launcher take the same names; one that could pass for an option, or has control, text direction or invisible characters, never', () => {
  for (const id of ['compatible', 'ollama', 'lmstudio', 'openai']) assert.equal(String(modelIdPattern(id)), String(modelIdPatternOfPage(id)), id)
  for (const bad of ['', '-m', '--help', ' a', 'a ', '/a\nb', '/a\tb', '/a\u0000b', '/a\u0085b', '/a\u202eb', '/a\u2066b', '/a\u200fb', '/a\u200bb', '/a\u115fb', '\u3164', '/a\u00a0b', '/a;rm', '$(x)', '/a`b`', '/a"b', '/a<b>', `/${'x'.repeat(200)}`, '𠮷'.repeat(201)]) assert.equal(modelIdPattern('compatible').test(bad), false, JSON.stringify(bad))
})

// ---------------------------------------------------------------- 4. /v1 one too many or missing

test('the address works with and without /v1 in the two APIs, and what answered is what is saved and what the engine gets', async (t) => {
  const s = await server(t, (p) => (p.path === '/v1/models' ? { status: 200, body: SGLANG } : { status: 404, body: { detail: 'Not Found' } }))
  const dir = mkdtempSync(join(tmpdir(), 'local-servers-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const accounts = new Cuentas(dir, CIPHER, RED)
  const cases: ['anthropic' | 'openai', string, string][] = [['anthropic', '', ''], ['anthropic', '/v1', ''], ['anthropic', '/v1/', ''], ['openai', '/v1', '/v1'], ['openai', '', '/v1'], ['openai', '/', '/v1']]
  for (const [protocolo, typed, used] of cases) {
    s.asked.length = 0
    const g = await accounts.guardarCuenta({ nombre: 'Mine', proveedor: 'compatible', modelo: SGLANG.data[0]!.id, opciones: { url: s.url + typed, protocolo } })
    assert.ok(!('error' in g), `${protocolo} ${typed}: ${JSON.stringify(g)}`)
    const saved = (JSON.parse(readFileSync(join(dir, 'cuentas.json'), 'utf8')) as { cuentas: { id: string; opciones: { url: string } }[] }).cuentas.find((c) => c.id === g.cuenta.id)!
    assert.equal(saved.opciones.url, s.url + used, `${protocolo} ${typed}`)
    const e = cuentasDelMotor(accounts).paraMotor(g.cuenta.id)
    assert.ok(!('error' in e) && e.proveedor.url === s.url + used)
    assert.ok(s.asked.every((p) => p.path === '/v1/models' || p.path === '/models'), s.asked.map((p) => p.path).join(' '))
  }
})

test('a server that answers without /v1 with the OpenAI API stays without it', async (t) => {
  const s = await server(t, (p) => (p.path === '/openai/models' ? { status: 200, body: { data: [{ id: 'a' }] } } : { status: 404 }))
  const dir = mkdtempSync(join(tmpdir(), 'local-servers-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const g = await new Cuentas(dir, CIPHER, RED).guardarCuenta({ nombre: 'Mine', proveedor: 'compatible', modelo: 'a', opciones: { url: `${s.url}/openai`, protocolo: 'openai' } })
  assert.ok(!('error' in g))
  assert.deepEqual(s.asked.map((p) => p.path), ['/openai/models'])
  assert.match(readFileSync(join(dir, 'cuentas.json'), 'utf8'), /\/openai"/)
})

test('D-265 with the second address: the same text and one timeout for everything, never two, and one call after the other', async (t) => {
  const seen = new Set<string>()
  let live = 0
  let most = 0
  for (const status of [404, 401, 503]) {
    const s = await server(t, () => ({ status }))
    const red: typeof RED = async (...a) => {
      most = Math.max(most, ++live)
      try {
        return await RED(...a)
      } finally {
        live--
      }
    }
    const t0 = Date.now()
    const r = await comprobarCuenta('compatible', KEY, { url: s.url, protocolo: 'openai' }, red, 500)
    const ms = Date.now() - t0
    assert.ok(!('error' in r))
    assert.ok(ms >= 475 && ms < 950, `${status}: ${ms} ms`)
    assert.deepEqual(s.asked.map((p) => p.path), ['/models', '/v1/models'])
    seen.add(`${r.vale} ${r.motivo} ${r.texto.replaceAll(new URL(s.url).host, 'HOST')}`)
  }
  assert.equal(seen.size, 1, [...seen].join(' | '))
  assert.equal(most, 1)
  // The second one gets what is left, not another whole timeout: a first one that takes its time and a mute second one.
  const given: number[] = []
  const t1 = Date.now()
  await checkAccount('compatible', undefined, { url: 'http://127.0.0.1:9', protocolo: 'openai' }, async (_u, _h, ms) => {
    given.push(ms)
    await new Promise((ok) => setTimeout(ok, given.length === 1 ? 300 : ms))
    return given.length === 1 ? { estado: 404, cuerpo: '' } : { fallo: 'plazo' }
  }, 1000)
  assert.equal(given.length, 2)
  assert.ok(given[1]! <= 750, `${given[1]} ms`)
  assert.ok(Date.now() - t1 < 1300, `${Date.now() - t1} ms`)
  // One that takes too long uses up the timeout: there is no second one.
  const paths: string[] = []
  const t0 = Date.now()
  await comprobarCuenta('compatible', undefined, { url: 'http://127.0.0.1:9', protocolo: 'openai' }, async (u, _h, ms) => { paths.push(u); await new Promise((ok) => setTimeout(ok, ms)); return { fallo: 'plazo' } }, 300)
  assert.ok(Date.now() - t0 < 600)
  assert.equal(paths.length, 1)
})

// ---------------------------------------------------------------- 5 and 7. Ollama and LM Studio: maximum, images, tools

/** LM Studio 0.4.32: `GET /api/v1/models`, from its documentation (`1_developer/2_rest/list.md`, commit 8c7159b). */
const LMSTUDIO = { models: [
  { type: 'llm', publisher: 'google', key: 'google/gemma-4-26b-a4b', display_name: 'Gemma 4 26B A4B', architecture: 'gemma4', quantization: { name: 'Q4_K_M', bits_per_weight: 4 }, size_bytes: 17990911801, params_string: '26B-A4B',
    loaded_instances: [{ id: 'google/gemma-4-26b-a4b', config: { context_length: 32000, eval_batch_size: 512, parallel: 4, flash_attention: true, num_experts: 8, offload_kv_cache_to_gpu: true } }], max_context_length: 262144, format: 'gguf',
    capabilities: { vision: true, trained_for_tool_use: true, reasoning: { allowed_options: ['off', 'on'], default: 'on' } }, description: null },
  { type: 'llm', publisher: 'deepseek', key: 'deepseek-r1', display_name: 'DeepSeek R1', architecture: 'deepseek', quantization: { name: 'Q4_K_M', bits_per_weight: 4 }, size_bytes: 40492610355, params_string: '671B', loaded_instances: [], max_context_length: 131072, format: 'gguf',
    capabilities: { vision: false, trained_for_tool_use: false, reasoning: { allowed_options: ['on'], default: 'on' } }, description: null },
  { type: 'llm', key: 'of-before', loaded_instances: [], max_context_length: 131072 },
] }

test('LM Studio not loaded: the maximum is told as the maximum, never as the window it will be served with', async (t) => {
  const s = await server(t, (p) => (p.path === '/api/v1/models' ? { status: 200, body: LMSTUDIO } : { status: 404 }))
  const r = await modelosLocales('lmstudio', undefined, { url: s.url }, RED)
  assert.ok(!('error' in r))
  assert.deepEqual(r.modelos.map((m) => [m.contexto, m.contexto_cargado, m.contexto_maximo]), [[null, 32000, 262144], [null, null, 131072], [null, null, 131072]])
  const page = leerLocales(r)!
  assert.match(filaDeLocal(page.modelos[0]!).contexto, /^32\s000 \(cargado\)$/)
  assert.match(filaDeLocal(page.modelos[1]!).contexto, /^máx\. 131\s072, sin cargar$/)
  ponerIdioma('en')
  t.after(() => ponerIdioma('es'))
  assert.match(filaDeLocal(page.modelos[1]!).contexto, /^max\. 131,072, not loaded$/)
})

test('images and tools are what the server declares; without it, not known; without tools, the list says so', async (t) => {
  const lm = await server(t, (p) => (p.path === '/api/v1/models' ? { status: 200, body: LMSTUDIO } : { status: 404 }))
  const l = await modelosLocales('lmstudio', undefined, { url: lm.url }, RED)
  assert.ok(!('error' in l))
  assert.deepEqual(l.modelos.map((m) => m.imagenes), [true, false, null])
  assert.deepEqual(l.modelos.map((m) => /herramientas/.test(m.aviso ?? '')), [false, true, false])
  // Ollama v0.40.26: `capabilities` in `/api/tags` (`ListModelResponse`) and `/api/show` (`ShowResponse`), `api/types.go`; the
  // names, `types/model/capability.go`. With `omitempty`: a version that does not give them, no field.
  const o = await server(t, (p) => {
    if (p.path === '/api/tags') return { status: 200, body: { models: [
      { name: 'nemotron-3.5-bolt:74b', size: 1, details: {}, capabilities: ['completion', 'tools', 'thinking', 'vision'] },
      { name: 'loaded:4b', size: 1, details: {} },
      { name: 'old:7b', size: 1, details: {} },
      { name: 'unknown:7b', size: 1, details: {} },
    ] } }
    if (p.path === '/api/ps') return { status: 200, body: { models: [{ name: 'loaded:4b', context_length: 65536 }] } }
    const model = p.path === '/api/show' ? (JSON.parse(p.body) as { model: string }).model : ''
    if (model === 'loaded:4b') return { status: 200, body: { details: {}, model_info: {}, capabilities: ['completion', 'tools', 'vision'] } }
    if (model === 'old:7b') return { status: 200, body: { details: {}, model_info: {}, capabilities: ['completion'], serving_context_length: 65536 } }
    return { status: 200, body: { details: {}, model_info: {}, serving_context_length: 65536 } }
  })
  const r = await modelosLocales('ollama', undefined, { url: o.url }, RED)
  assert.ok(!('error' in r))
  assert.deepEqual(r.modelos.map((m) => m.imagenes), [true, true, false, null])
  assert.deepEqual(r.modelos.map((m) => /no usa herramientas/.test(m.aviso ?? '')), [false, false, true, false])
  assert.deepEqual(leerLocales(r)!.modelos.map((m) => m.imagenes), [true, true, false, null])
})

test('llama.cpp: whether the model sees images is in `architecture.input_modalities`; vLLM does not say', async (t) => {
  const s = await server(t, () => ({ status: 200, body: { data: [llamacpp('sees', { n_ctx: 8192 }, ['text', 'image']), llamacpp('blind', { n_ctx: 8192 }), VLLM.data[0]] } }))
  const images = async (m: string) => {
    const r = await askCompatible(m, undefined, { url: s.url, protocolo: 'anthropic' }, RED, 2000)
    assert.ok(!('error' in r))
    return r.imagenes
  }
  assert.equal(await images('sees'), true)
  assert.equal(await images('blind'), false)
  assert.equal(await images(VLLM.data[0]!.id), null)
})

// ---------------------------------------------------------------- 8. a server on another computer

test('http to another computer is still not allowed, and the text says the way out, in both languages', (t) => {
  t.after(() => ponerIdioma('es'))
  for (const [lang, rule, way] of [['es', /https|solo puede estar/, /túnel ssh.*localhost/], ['en', /https|can only be/, /ssh tunnel.*localhost/]] as const) {
    ponerIdioma(lang)
    for (const o of [{ soloLocal: false, conClave: false }, { soloLocal: false, conClave: true }, { soloLocal: true, conClave: false }]) {
      const r = validarUrl('http://192.168.1.50:8000/v1', o)
      assert.ok('error' in r)
      assert.match(r.error, rule)
      assert.match(r.error, way, `${lang} ${JSON.stringify(o)}`)
    }
  }
})
