// Launching with a model server the person runs: the window, the images and the key header the engine gets, and Ollama loading the
// model at launch when its window is not known. The real launcher and accounts, the fake engine and a fake server on 127.0.0.1.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { Evento, Perfil, Respuesta } from '../../src/api/agentes.ts'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador, type Opciones } from '../../electron/lanzador/lanzador.ts'
import type { Orden } from '../../electron/lanzador/perfil.ts'

const file = (f: string): string => fileURLToPath(new URL(f, import.meta.url))
const node = (f: string): Orden => ({ orden: process.execPath, args: [file(f)], env: {} })
const PROFILE: Perfil = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }
const KEY = 'sk-local-0123456789abcdefXYZ'
const CIPHER: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}

interface Call { method: string; path: string; body: string; closed: boolean }
/** What the fake server says. Paths and shapes of Ollama v0.40.26 (`api/types.go`, `server/routes.go`), LM Studio 0.4.32 (`2_rest/list.md`), vLLM v0.36.0 (`serve/engine/protocol.py`) and llama.cpp v1.2.0 (`server-context.cpp`). */
interface Fake {
  /** Ollama: the window it has the model loaded with (null, not loaded), and the one it loads it with. */
  loaded: number | null
  loadsWith: number | null
  /** What `/api/generate` answers, and when. */
  generate: (res: ServerResponse, done: () => void) => void
  capabilities: string[]
  lmstudio: unknown
  models: unknown
  /** What `/v1/models` answers instead of the list: llama.cpp while it loads the model (`middleware_server_state`, `server-http.cpp`), or a failure. */
  refuses: { status: number; message: string } | null
}
const LOADING = { status: 503, message: 'Loading model' }

/** `engine`: the configuration of the fake engine. `launcher`: options of the launcher that change. */
async function setUp(t: TestContext, o: Partial<Fake> = {}, { engine: conf = {}, launcher = {} }: { engine?: object; launcher?: Partial<Opciones> } = {}) {
  const root = mkdtempSync(join(tmpdir(), 'local-launch-'))
  const [project, state, home, data, temp] = ['project', 'state', 'home', 'data', 't'].map((d) => join(root, d)) as [string, string, string, string, string]
  for (const d of [project, state, home, data, temp, join(data, 'claves')]) mkdirSync(d, { recursive: true })
  const load = (res: ServerResponse, done: () => void) => { done(); res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({ model: 'nemotron:30b', created_at: '2026-12-25T10:00:00Z', response: '', done: true, done_reason: 'load' })) }
  const fake: Fake = { loaded: null, loadsWith: 65536, generate: load, capabilities: ['completion', 'tools', 'thinking'], lmstudio: { models: [] }, models: { data: [] }, refuses: null, ...o }
  const calls: Call[] = []
  const server = createServer((req, res) => {
    let body = ''
    req.setEncoding('utf8')
    req.on('data', (d: string) => { body += d })
    req.on('end', () => {
      const call: Call = { method: req.method ?? '', path: req.url ?? '', body, closed: false }
      calls.push(call)
      res.on('close', () => { call.closed = !res.writableFinished })
      const json = (x: unknown) => res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(x))
      if (call.path === '/api/tags') return json({ models: [{ name: 'nemotron:30b', model: 'nemotron:30b', size: 1, digest: 'x', details: {}, capabilities: fake.capabilities }, { name: 'nemotron:cloud', remote_host: 'https://ollama.com:443', details: {}, capabilities: fake.capabilities }] })
      if (call.path === '/api/ps') return json({ models: fake.loaded === null ? [] : [{ name: 'nemotron:30b', model: 'nemotron:30b', size: 1, size_vram: 1, context_length: fake.loaded }] })
      if (call.path === '/api/show') return json({ details: {}, model_info: { 'general.architecture': 'nemotron_h_moe', 'nemotron_h_moe.context_length': 1048576 }, capabilities: fake.capabilities })
      if (call.path === '/api/generate') return fake.generate(res, () => { fake.loaded = fake.loadsWith })
      if (call.path === '/api/v1/models') return json(fake.lmstudio)
      if (call.path === '/v1/models' && fake.refuses) return res.writeHead(fake.refuses.status, { 'content-type': 'application/json' }).end(JSON.stringify({ error: { message: fake.refuses.message, type: 'unavailable_error', code: fake.refuses.status } }))
      if (call.path === '/v1/models') return json(fake.models)
      return res.writeHead(404).end()
    })
  })
  await new Promise<void>((ok) => server.listen(0, '127.0.0.1', ok))
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  const account = (id: string, proveedor: string, modelo: string, more: object = {}) => ({ id, nombre: id, tipo: 'proveedor', proveedor, modelo, opciones: { url, ...more }, comprobada: true })
  writeFileSync(join(data, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [
    account('ollama', 'ollama', 'nemotron:30b'), account('cloud', 'ollama', 'nemotron:cloud'), account('lmstudio', 'lmstudio', 'nemotron'),
    account('compatible', 'compatible', '/m/nemotron.gguf', { protocolo: 'anthropic' }),
  ] }))
  writeFileSync(join(data, 'claves', 'compatible.bin'), CIPHER.cifrar(KEY))
  const log = join(root, 'engine.jsonl')
  writeFileSync(log, '')
  writeFileSync(join(root, 'engine.json'), JSON.stringify({ registro: log, ...conf }))
  const engine = node('../motor-pega.mjs')
  const lz = new Lanzador({
    datos: data, home, temporal: temp, aparte: node('../../electron/lanzador/aparte-proceso.ts'), claude: () => null, relevo: node('../../electron/lanzador/vigia.ts'), talosMcp: () => node('../talos-mcp-pega.mjs'), habilidadTalos: null,
    proyecto: () => ({ carpeta: project, estado: state }), talos: () => ({ env: { PATH: process.env.PATH ?? '' }, orden: false }), entorno: process.env, cifrador: CIPHER,
    plazos: { interrumpir: 1500, terminar: 500 }, juntarParcialesMs: 20, loadingPollMs: 50,
    motor: () => ({ ...engine, args: [...engine.args, '--pega-config', join(root, 'engine.json')] }), vigia: node('../../electron/lanzador/vigia.ts'), bwrap: () => '/usr/bin/bwrap-de-pega',
    ...launcher,
  })
  await lz.arrancar()
  const events: Evento[] = []
  lz.alEvento((e) => events.push(e))
  t.after(async () => {
    await lz.cerrarTodo()
    server.closeAllConnections()
    await new Promise<void>((ok) => server.close(() => ok()))
    rmSync(root, { recursive: true, force: true })
  })
  let n = 0
  const ask = async <T>(tipo: string, fields: object = {}): Promise<T> => {
    const r: Respuesta = await lz.pedir({ id: `p${++n}`, tipo, ...fields })
    assert.equal(r.ok, true, JSON.stringify(r))
    return (r as { dato: T }).dato
  }
  const until = async (what: () => boolean, name: string, ms = 10_000) => {
    const t0 = Date.now()
    while (!what()) {
      if (Date.now() - t0 > ms) throw new Error(`not in time: ${name}; ${events.map((e) => e.tipo + ('texto' in e ? `(${e.texto})` : '') + ('estado' in e ? `:${e.estado}` : '')).join(', ')}`)
      await new Promise((ok) => setTimeout(ok, 15))
    }
  }
  const seen = () => readFileSync(log, 'utf8').split('\n').filter((l) => l !== '').map((l) => JSON.parse(l) as Record<string, any>)
  const launch = (cuenta: string) => ask<{ agente: string; sesion: string }>('agente.lanzar', { cuenta, perfil: PROFILE, encargo: 'Hola' })
  /** What the engine got in `empezar`, once it has started. */
  const started = async () => { await until(() => seen().some((x) => x.que === 'arranca'), 'the engine starts'); return seen().filter((x) => x.que === 'arranca').at(-1)! }
  const warnings = () => events.flatMap((e) => (e.tipo === 'agente.error' && e.codigo === 'aviso' ? [e.texto] : []))
  const replied = (text = 'Recibido: Hola') => until(() => events.some((e) => e.tipo === 'agente.texto' && e.texto === text), text)
  const window = async (cuenta: string) => (await ask<{ contexto: Record<string, unknown> }>('cuenta.estado', { cuenta })).contexto
  return { lz, fake, calls, events, ask, until, seen, launch, started, warnings, replied, window, loads: () => calls.filter((c) => c.path === '/api/generate'), lists: () => calls.filter((c) => c.path === '/v1/models') }
}
const SUPPOSED = /supone 32\s768/

test('`compatible`: the engine gets the window and the images the server declares, and the key in both headers', async (t) => {
  const m = await setUp(t, { models: { data: [{ id: '/m/nemotron.gguf', owned_by: 'llamacpp', architecture: { input_modalities: ['text', 'image'], output_modalities: ['text'] }, meta: { n_ctx: 131072, n_ctx_train: 1048576 } }] } })
  assert.deepEqual(await m.window('compatible'), { tokens: 131072, de: 'servidor', texto: null })
  await m.launch('compatible')
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes, proveedor.cabecera, proveedor.modelo, proveedor.own], [131072, true, 'ambas', '/m/nemotron.gguf', true])
  assert.equal('window_assumed' in proveedor, false)
  await m.replied()
  assert.ok(!m.warnings().some((x) => SUPPOSED.test(x)))
})

test('`compatible` that does not say its window: supposed and said, as before', async (t) => {
  const m = await setUp(t, { models: { data: [{ id: '/m/nemotron.gguf', owned_by: 'tensorrt_llm' }] } })
  assert.equal((await m.window('compatible')).de, 'supuesto')
  await m.launch('compatible')
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes, proveedor.window_assumed], [32768, false, true])
  await m.until(() => m.warnings().some((x) => SUPPOSED.test(x)), 'it says so')
})

test('LM Studio: not loaded, the window is supposed and said (never the maximum); loaded, the one it is loaded with, and its images', async (t) => {
  const model = (loaded: unknown[]) => ({ models: [{ type: 'llm', key: 'nemotron', loaded_instances: loaded, max_context_length: 262144, capabilities: { vision: true, trained_for_tool_use: true } }] })
  const m = await setUp(t, { lmstudio: model([]) })
  const before = await m.window('lmstudio')
  assert.deepEqual([before.tokens, before.de], [32768, 'supuesto'])
  await m.launch('lmstudio')
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes], [32768, true])
  await m.until(() => m.warnings().some((x) => SUPPOSED.test(x)), 'it says so')
  m.fake.lmstudio = model([{ id: 'nemotron', config: { context_length: 100000 } }])
  assert.deepEqual(await m.window('lmstudio'), { tokens: 100000, de: 'equipo', texto: null })
})

test('Ollama without knowing its window: launching loads the model and the engine gets the real one; less than recommended is said, with how to raise it', async (t) => {
  let release = (): void => undefined
  const m = await setUp(t, { loadsWith: 4096, capabilities: ['completion', 'tools', 'vision'], generate: (res, done) => { release = () => { done(); res.writeHead(200).end('{"done":true,"done_reason":"load"}') } } })
  // Looking at the account or at the list never loads anything.
  const before = await m.window('ollama')
  assert.equal(before.de, 'supuesto')
  assert.match(String(before.texto), /al lanzar/)
  await m.ask('modelos.locales', { proveedor: 'ollama' })
  assert.equal(m.loads().length, 0)
  // The launch answers before the model is loaded, and says what it is waiting for.
  const { agente } = await m.launch('ollama')
  await m.until(() => m.loads().length === 1, 'the load is asked for')
  assert.equal(m.loads()[0]!.method, 'POST')
  assert.deepEqual(JSON.parse(m.loads()[0]!.body), { model: 'nemotron:30b' })
  assert.ok(m.warnings().some((x) => /cargando el modelo/.test(x) && /parar/.test(x)), m.warnings().join('\n'))
  await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
  await new Promise((ok) => setTimeout(ok, 300))
  assert.equal(m.seen().length, 0, 'the engine gets nothing until the window is known')
  release()
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes, proveedor.window_assumed], [4096, true, undefined])
  await m.replied()
  assert.ok(m.warnings().some((x) => /4\s096/.test(x) && /64\s000/.test(x) && /OLLAMA_CONTEXT_LENGTH/.test(x)), m.warnings().join('\n'))
  assert.ok(!m.warnings().some((x) => SUPPOSED.test(x)))
  await m.until(() => m.seen().filter((x) => x.que === 'mensaje').length === 2, 'both messages')
  assert.deepEqual(m.seen().map((x) => x.que).filter((x) => x === 'arranca' || x === 'mensaje'), ['arranca', 'mensaje', 'mensaje'])
})

test('Ollama that loads it with enough: nothing about the window; already loaded, it is not loaded again', async (t) => {
  const m = await setUp(t, { loadsWith: 65536 })
  const { agente } = await m.launch('ollama')
  assert.equal((await m.started()).proveedor.contexto, 65536)
  await m.replied()
  assert.ok(!m.warnings().some((x) => /64\s000/.test(x) || SUPPOSED.test(x)), m.warnings().join('\n'))
  await m.ask('agente.cerrar', { agente })
  m.fake.loaded = 40960
  await m.launch('ollama')
  await m.until(() => m.seen().filter((x) => x.que === 'arranca').length === 2, 'the second one starts')
  assert.equal((await m.started()).proveedor.contexto, 40960)
  await m.until(() => m.warnings().some((x) => /40\s960/.test(x) && /64\s000/.test(x)), 'the known window is also said if it is small')
  assert.equal(m.loads().length, 1)
})

test('Ollama that does not manage to load it, or a cloud model: as before, supposed and said', async (t) => {
  const m = await setUp(t, { generate: (res) => res.writeHead(500, { 'content-type': 'application/json' }).end('{"error":"model requires more system memory"}') })
  await m.launch('ollama')
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.window_assumed], [32768, true])
  await m.replied()
  assert.ok(m.warnings().some((x) => SUPPOSED.test(x)))
  await m.launch('cloud')
  await m.until(() => m.seen().filter((x) => x.que === 'arranca').length === 2, 'the cloud one starts')
  assert.equal(m.loads().length, 1, 'what runs outside this computer is not loaded')
})

test('stopping while Ollama loads: at once, without starting the engine or spending; the next message loads it again', async (t) => {
  let answer = false
  const m = await setUp(t, { generate: (res, done) => { if (answer) { done(); res.writeHead(200).end('{"done":true}') } } })
  const { agente } = await m.launch('ollama')
  await m.until(() => m.loads().length === 1, 'the load is asked for')
  await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
  const t0 = Date.now()
  await m.ask('agente.parar', { agente })
  assert.ok(Date.now() - t0 < 3000, `${Date.now() - t0} ms`)
  await m.until(() => m.events.some((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && /^Parado/.test(e.motivo ?? '')), 'it says it is stopped')
  await m.until(() => m.loads()[0]!.closed, 'the request to Ollama is cut')
  await new Promise((ok) => setTimeout(ok, 200))
  assert.equal(m.seen().length, 0)
  assert.ok(m.warnings().some((x) => /Tus 2 mensajes no se han mandado.*Vuelve a escribirlos/.test(x)), m.warnings().join('\n'))
  assert.ok(!m.warnings().some((x) => SUPPOSED.test(x)), 'nothing about the window of an engine that has not started')
  assert.deepEqual(m.lz.pids(), [])
  assert.ok(!m.events.some((e) => e.tipo === 'agente.error' && (e.codigo === 'gasto' || e.codigo === 'murio')))
  answer = true
  await m.ask('agente.mensaje', { agente, texto: 'Sigue' })
  await m.replied('Recibido: Sigue')
  assert.equal(m.loads().length, 2)
  assert.equal(m.seen().filter((x) => x.que === 'mensaje').length, 1)
  assert.equal(m.warnings().filter((x) => /no se ha/.test(x)).length, 1, 'said once')
})

test('closing the app while Ollama loads: it does not wait for it', async (t) => {
  const m = await setUp(t, { generate: () => undefined })
  await m.launch('ollama')
  await m.until(() => m.loads().length === 1, 'the load is asked for')
  const t0 = Date.now()
  await m.lz.cerrarTodo()
  assert.ok(Date.now() - t0 < 5000, `${Date.now() - t0} ms`)
  await m.until(() => m.loads()[0]!.closed, 'the request to Ollama is cut')
  assert.equal(m.seen().length, 0)
})

const MODELS = { data: [{ id: '/m/nemotron.gguf', owned_by: 'llamacpp', architecture: { input_modalities: ['text', 'image'], output_modalities: ['text'] }, meta: { n_ctx: 131072, n_ctx_train: 1048576 } }] }

test('llama.cpp still loading the model at launch: it is waited for, and the engine starts with the real window and images; the account says no more than before', async (t) => {
  const m = await setUp(t, { refuses: LOADING, models: MODELS })
  const t0 = Date.now()
  const before = await m.window('compatible')
  assert.deepEqual([before.tokens, before.de], [32768, 'supuesto'])
  assert.match(String(before.texto), SUPPOSED, 'D-265: the same as for any other answer')
  assert.ok(Date.now() - t0 >= 2900, 'and the whole timeout')
  const { agente } = await m.launch('compatible')
  await m.until(() => m.warnings().some((x) => /cargando el modelo/.test(x) && /30 min/.test(x)), 'it says what it waits for')
  await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
  const asked = m.lists().length
  await m.until(() => m.lists().length >= asked + 3, 'it keeps asking')
  assert.equal(m.seen().length, 0, 'the engine gets nothing until the window is known')
  m.fake.refuses = null
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes], [131072, true])
  await m.until(() => m.seen().filter((x) => x.que === 'mensaje').length === 2, 'both messages')
  assert.ok(!m.warnings().some((x) => SUPPOSED.test(x)), m.warnings().join('\n'))
})

test('llama.cpp with a failure while it loads (R2-4): it is still waited for, and the engine starts with the real window and images', async (t) => {
  const m = await setUp(t, { refuses: LOADING, models: MODELS })
  await m.launch('compatible')
  for (const refuses of [{ status: 502, message: 'Bad Gateway' }, { status: 503, message: 'no slot available' }]) {
    m.fake.refuses = refuses
    const asked = m.lists().length
    await m.until(() => m.lists().length >= asked + 3, 'it keeps asking')
  }
  assert.equal(m.seen().length, 0)
  m.fake.refuses = null
  const { proveedor } = await m.started()
  assert.deepEqual([proveedor.contexto, proveedor.imagenes, proveedor.window_assumed], [131072, true, undefined])
  await m.replied()
  assert.ok(!m.warnings().some((x) => SUPPOSED.test(x)), m.warnings().join('\n'))
})

test('a server that stops taking the key while it loads the model: it is not waited for any more, and it is said', async (t) => {
  const m = await setUp(t, { refuses: LOADING, models: MODELS })
  await m.launch('compatible')
  await m.until(() => m.lists().length >= 3, 'it keeps asking')
  m.fake.refuses = { status: 401, message: 'Invalid API Key' }
  assert.equal((await m.started()).proveedor.window_assumed, true)
  await m.until(() => m.warnings().some((x) => SUPPOSED.test(x)), 'it says so')
  assert.equal(m.warnings().filter((x) => /no acepta la clave/.test(x)).length, 1, m.warnings().join('\n'))
})

test('llama.cpp that keeps failing after loading: supposed and said, as for any that does not say its window', async (t) => {
  const m = await setUp(t, { refuses: LOADING, models: MODELS }, { launcher: { loadingFailMs: 200 } })
  await m.launch('compatible')
  await m.until(() => m.lists().length >= 3, 'it keeps asking')
  m.fake.refuses = { status: 500, message: 'out of memory' }
  assert.equal((await m.started()).proveedor.contexto, 32768)
  await m.until(() => m.warnings().some((x) => SUPPOSED.test(x)), 'it says so')
})

test('stopping while llama.cpp loads: at once, it is not asked any more, and the message that was not sent is said', async (t) => {
  const m = await setUp(t, { refuses: LOADING, models: MODELS })
  const { agente } = await m.launch('compatible')
  await m.until(() => m.lists().length >= 3, 'it keeps asking')
  const t0 = Date.now()
  await m.ask('agente.parar', { agente })
  await m.until(() => m.warnings().some((x) => /Tu mensaje no se ha mandado.*Vuelve a escribirlo/.test(x)), 'it says so')
  assert.ok(Date.now() - t0 < 3000, `${Date.now() - t0} ms`)
  const asked = m.lists().length
  m.fake.refuses = null
  await new Promise((ok) => setTimeout(ok, 400))
  assert.equal(m.lists().length, asked)
  assert.equal(m.seen().length, 0)
  assert.deepEqual(m.lz.pids(), [])
})

test('an engine that does not say it has started once the model is loaded is stopped, as when nothing was loaded', async (t) => {
  const m = await setUp(t, {}, { engine: { arranqueMs: 60_000 }, launcher: { plazoInicioMotorMs: 600 } })
  await m.launch('ollama')
  await m.until(() => m.events.some((e) => e.tipo === 'agente.error' && e.codigo === 'sin_motor'), 'it says so')
  await m.until(() => m.lz.pids().length === 0, 'it is stopped')
})

test('stopped once the model is loaded and before the engine starts (R2-5): the messages have not been sent, and it is said', async (t) => {
  const m = await setUp(t, {}, { engine: { arranqueMs: 60_000 } })
  const { agente } = await m.launch('ollama')
  await m.until(() => m.loads().length === 1, 'the load is asked for')
  await new Promise((ok) => setTimeout(ok, 500))
  await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
  await m.ask('agente.parar', { agente })
  await m.until(() => m.warnings().some((x) => /no se han mandado/.test(x)), 'it says so')
  const said = m.warnings().filter((x) => /no se ha/.test(x))
  assert.equal(said.length, 1)
  assert.match(said[0]!, /^Tus 2 mensajes no se han mandado/)
  assert.doesNotMatch(said[0]!, /cargando/, 'it had finished loading')
})

test('stopped before the engine starts, with the window already known (R3-5): nothing was waiting for a model, and what was written is said just the same', async (t) => {
  const m = await setUp(t, { loaded: 65536 }, { engine: { arranqueMs: 60_000 } })
  const { agente } = await m.launch('ollama')
  await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
  await m.ask('agente.parar', { agente })
  await m.until(() => m.warnings().some((x) => /no se ha/.test(x)), 'it says so')
  assert.deepEqual(m.warnings().filter((x) => /no se ha/.test(x)).map((x) => /^Tus 2 mensajes no se han mandado/.test(x)), [true])
  assert.equal(m.loads().length, 0)
  assert.equal(m.seen().length, 0, 'the engine read nothing')
})

test('the engine says it has started when it is already being stopped: what was still held here has not been sent; what it already had, it is not known, and both are said', async (t) => {
  for (const [fake, words] of [[{}, /^Tus 2 mensajes no se han mandado/], [{ loaded: 65536 }, /^No se sabe si el agente llegó a leer tus 2 mensajes/]] as const) {
    const m = await setUp(t, fake, { engine: { arranqueMs: 60_000 } })
    const { agente } = await m.launch('ollama')
    await m.ask('agente.mensaje', { agente, texto: 'Y otra cosa' })
    // `inicio` was in the pipe, unread because the main process was busy: the launcher reads it right after killing the engine.
    const lz = m.lz as unknown as { pararProceso: (a: { proceso: object }, why: string) => Promise<void>; alLineaMotor: (a: object, child: object, line: string) => void }
    const stop = lz.pararProceso.bind(lz)
    lz.pararProceso = (a, why) => {
      const stopped = stop(a, why)
      lz.alLineaMotor(a, a.proceso, JSON.stringify({ tipo: 'inicio', modelo: 'nemotron:30b', herramientas: [], mcp: [] }))
      return stopped
    }
    await m.ask('agente.parar', { agente })
    const said = () => m.warnings().filter((x) => /no se ha|No se sabe si/.test(x))
    await m.until(() => said().length > 0, 'it says so')
    assert.equal(said().length, 1, said().join('\n'))
    assert.match(said()[0]!, words)
  }
})

test('stopped once the engine has started: the message was sent, and nothing says it was not', async (t) => {
  const m = await setUp(t, { loaded: 65536 })
  const { agente } = await m.launch('ollama')
  await m.replied()
  await m.ask('agente.mensaje', { agente, texto: '[pega:tarda 5000]' })
  await m.ask('agente.parar', { agente })
  await m.ask('agente.cerrar', { agente })
  await m.until(() => m.lz.pids().length === 0, 'it is stopped')
  assert.ok(!m.warnings().some((x) => /no se ha/.test(x)), m.warnings().join('\n'))
})
