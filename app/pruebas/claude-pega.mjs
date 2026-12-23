#!/usr/bin/env node
// Un `claude` de pega para las pruebas del lanzador: habla el mismo flujo JSON que `claude -p --input-format
// stream-json --output-format stream-json` (Claude Code 2.1.353; medido con el de verdad en U5a-arreglos-3, sondas b01 a
// b16) y no gasta cupo.
//
//   node claude-pega.mjs --pega-config <conf.json> <las banderas de claude…>
//   node claude-pega.mjs --pega-config <conf.json> --version | auth status --json
//
// Las pruebas lo llaman por un guion envoltorio (el lanzador da a los agentes un entorno cerrado, así que la
// configuración va por argumento, no por variables). conf.json: { registro, terco?, sesion?, version?, restaura?, arranqueMs?,
// inicioMs?, pausaMs?, entradaMs?, entradas?, home?, temporal?, sinCaja?, aMedias? }.
// Arranca los servidores MCP de `--mcp-config` como haría Claude Code y pide los permisos por la herramienta de
// `--permission-prompt-tool` (JSON-RPC por stdio). Lo que hace en cada respuesta lo dicen marcas en el mensaje:
//   [pega:permiso Write <fichero>]   pide permiso para escribir; si le dicen sí, lo escribe de verdad
//   [pega:pide <nombre>]             pide permiso con la entrada de conf.entradas[nombre] ({tool, input}); con un sí, hace
//                                    justo eso (escribe el fichero; de una orden, deja en el proyecto lo que diga `copia`,
//                                    [[de, a]…], como si lo hubiera hecho ella) y lo apunta como `ejecuta`
//   [pega:bash <orden>]              pide permiso para una orden de terminal (no la ejecuta)
//   [pega:herramienta <ms>]          usa una herramienta que tarda eso (una nota que llegue entonces se junta)
//   [pega:fondo <ms> <texto…>]       deja una orden en segundo plano; al acabar contesta él solo, con ese texto (marcas con
//                                    «{…}» en vez de corchetes: «[pega:fondo 300 {pega:coste 0.3}]»)
//   [pega:despierta <ms> <texto…>]   pasado ese tiempo empieza otra respuesta él solo, sin haberlo anunciado
//   [pega:subagente <ms> <usd>]      un subagente que llama a la API cada 50 ms sin que lo pare el presupuesto
//   [pega:orden <ms>]                una orden encerrada que tarda eso: mientras, tapa más rutas (quedan si lo matan)
//   [pega:deja-hijo]                 arranca un proceso de su grupo que no acaba con él
//   [pega:fuera <ruta>]              pide escribir en una ruta (para ver que el lanzador la niega solo)
//   [pega:propia]                    pide permiso para la propia herramienta de permisos
//   [pega:pregunta]                  usa AskUserQuestion (por la herramienta de permisos)
//   [pega:tarda <ms>]                escribe trozos de texto cada 100 ms durante ese tiempo
//   [pega:llena <ms>]                pasado ese tiempo escribe 1 MB de golpe (sin quien lo lea, la tubería se llena y el final se pierde)
//   [pega:calla <ms>]                pasado ese tiempo nada de lo que dice llega (tubería llena): sigue, y al interrumpirlo sale con 0
//   [pega:muere]                     sale con 3 a mitad de la respuesta
//   [pega:rotas]                     escribe una línea que no es JSON
//   [pega:limite]                    manda un `rate_limit_event`
//   [pega:html]                      contesta con HTML y un <script>
//   [pega:largo]                     un resultado de herramienta de 10 000 caracteres
//   [pega:coste <usd>]               lo que cuesta cada llamada a la API de esta respuesta (también si se corta); 0,01 si no
//   [pega:llamadas <n>]              la respuesta hace n llamadas a la API (1 si no), cada una con su mensaje
// El gasto: cada llamada se cobra al empezar (y se apunta como `llamada`: es lo que vería la API), y antes de cada una
// se mira `--max-budget-usd` contra lo que lleva gastado ESTE proceso, no la sesión; agotado, la respuesta acaba en
// `error_max_budget_usd` sin llamar. Al salir por su pie se guarda el total, también lo de las respuestas cortadas, y
// `--resume` sigue desde ahí; muerto con SIGKILL, o con SIGTERM a mitad de una respuesta, no guarda nada.
// conf.restaura: 'todo' (lo dicho) o 'nada' (una versión que al retomar empezara siempre de cero).
// conf.arranqueMs: lo que tarda en leer el primer mensaje (interrumpido antes, sale sin una línea ni una llamada).
// conf.inicioMs: lo que pasa entre su primera línea (`running`) y que exista la conversación (`init`).
// conf.pausaMs: lo que tarda, tras un `result`, en decir lo siguiente (sigue con lo que hay en cola, o reposa).
// conf.entradaMs: lo que tarda en ver un mensaje que le han escrito.
// Encerrado (CLAUDE_CODE_SUBPROCESS_ENV_SCRUB), deja los mismos ficheros que Claude Code 2.1.353 (U5a-arreglos-4, b02 a b06;
// los dos con contenido, `.git/commondir` y `~/.config/git/ignore`, U5a-arreglos-5, b11): al arrancar, antes de su primera línea, y con cada orden. En la carpeta personal y en la temporal, solo si son
// las de la prueba (conf.home, conf.temporal): nunca en las de quien la corre. conf.sinCaja: no hay bubblewrap. conf.aMedias: lo matan a
// mitad de ponerlos.
// Los avisos de estado, si se piden (CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS): `running` antes de cada respuesta, `idle` solo
// cuando no le queda nada en cola, el acuse de cada mensaje por su uuid y la lista de órdenes en segundo plano. Lo que
// llega durante una herramienta entra en la respuesta en curso (un solo `result`); lo que llega durante el texto, todo
// junto en la siguiente. La conversación existe desde la primera línea del flujo: antes, `--resume` no la encuentra;
// después, `--session-id` no la deja repetir.
import { spawn } from 'node:child_process'
import { appendFileSync, closeSync, cpSync, existsSync, lstatSync, mkdirSync, openSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { createHash, randomUUID } from 'node:crypto'
import { dirname, join } from 'node:path'

const argv = process.argv.slice(2)
let conf = {}
const ic = argv.indexOf('--pega-config')
if (ic >= 0) {
  conf = JSON.parse(readFileSync(argv[ic + 1], 'utf8'))
  argv.splice(ic, 2)
}
const apuntar = (o) => { if (conf.registro) appendFileSync(conf.registro, `${JSON.stringify({ pid: process.pid, t: Date.now(), ...o })}\n`) }
const VERSION = conf.version ?? '2.1.353'

const ENCERRADO = process.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB === '1'
const EN_PROYECTO = ['bunfig.toml', 'package.json', '.npmrc', '.yarnrc', '.yarnrc.yml', '.gitmodules', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', '.env', '.env.local', '.env.development', '.env.development.local', '.env.test', '.env.test.local', '.env.production', '.env.production.local']
const NO = '.claude-sandbox-noreplace'
const ponerCarpeta = (r) => { if (!existsSync(r)) mkdirSync(r, { recursive: true }) }
// Un enlace a algo que no está: lo crea al otro lado, como Claude Code.
const poner = (r, modo = 0o664) => { if (existsSync(r)) return false; closeSync(openSync(r, 'a', modo)); return true }
/** Lo que pone al arrancar donde falta algo que tendrá que tapar. */
function dejarFicheros() {
  const aqui = process.cwd()
  const puestos = EN_PROYECTO.filter((n, i) => {
    // Lo matan mientras los está poniendo.
    if (conf.aMedias && i === 9) process.kill(process.pid, 'SIGKILL')
    // Al bloque van los que faltan y los que ya estaban vacíos (`medido.ts`, 11): el lanzador cuenta con ese, si no llega a ver cuál es.
    const s = lstatSync(join(aqui, n), { throwIfNoEntry: false })
    return poner(join(aqui, n)) || (s?.isFile() === true && s.size === 0)
  })
  for (const n of ['.claude/agents', '.claude/commands', 'node_modules/.bin']) ponerCarpeta(join(aqui, n))
  const git = join(aqui, '.git')
  if (existsSync(git) && statSync(git).isDirectory()) {
    for (const n of ['NOTES_MERGE_WORKTREE', 'glab-cli', `info/${NO}`, `lfs/${NO}`, `lfs/tmp/${NO}`, 'modules', `objects/info/${NO}`, `objects/info/commit-graphs/${NO}`, 'remotes', 'worktrees']) ponerCarpeta(join(git, n))
    for (const n of ['config.worktree', 'objects/info/alternates']) poner(join(git, n))
    if (!existsSync(join(git, 'commondir'))) writeFileSync(join(git, 'commondir'), '.')
    if (puestos.length > 0) appendFileSync(join(git, 'info', 'exclude'), `\n# claude-code scrub-mode stubs\n${puestos.map((n) => `/${n}\n`).join('')}`)
  }
  if (conf.home && conf.home === process.env.HOME) {
    for (const n of ['.bash_aliases', '.bash_profile', '.bashrc', '.bunfig.toml', '.gitconfig', '.netrc', '.npmrc', '.profile', '.yarnrc', '.yarnrc.yml', '.zshrc']) poner(join(conf.home, n))
    for (const n of ['.config/anthropic', '.config/gh', '.config/git', '.config/glab-cli', '.config/pip', '.pip', 'bin']) ponerCarpeta(join(conf.home, n))
  }
  if (conf.temporal) poner(join(conf.temporal, 'inline-comments-buffer.jsonl'))
  // Lo de su carpeta temporal, solo si es de la prueba.
  const t = process.env.TMPDIR
  if (conf.temporal && t?.startsWith(`${dirname(conf.temporal)}/`)) {
    for (const n of ['cc-socks', `claude-${process.getuid()}/-proyecto/00000000-0000-4000-8000-000000000000/tasks`, `claude-${process.getuid()}/bash-edit-diff`, `claude-host-${process.getuid()}`]) ponerCarpeta(join(t, n))
    // Su comprobación de si el disco avisa de los cambios: un byte, que a veces se queda.
    const p = join(t, `claude-${process.getuid()}`, 'fswatch-probe-0123456789ab')
    ponerCarpeta(p)
    writeFileSync(join(p, 'probe'), '1')
  }
}
/** Lo que tapa una orden mientras corre: ficheros de solo lectura, que quita al acabar. */
function tapar() {
  const aqui = process.cwd()
  ponerCarpeta(join(aqui, '.claude', '.cc-writes'))
  if (conf.temporal) ponerCarpeta(join(conf.temporal, `cc-daemon-${process.getuid()}`))
  // Con contenido: la línea con la que git no ve su `.cc-writes`. Si la persona ya tiene ese fichero, se la añade.
  if (conf.home && conf.home === process.env.HOME) {
    const ignora = join(conf.home, '.config', 'git', 'ignore')
    const linea = '**/.claude/.cc-writes/\n'
    ponerCarpeta(dirname(ignora))
    if (!existsSync(ignora)) writeFileSync(ignora, linea)
    else if (!readFileSync(ignora, 'utf8').includes(linea)) appendFileSync(ignora, `\n${linea}`)
  }
  const r = ['.bashrc', '.github', '.mcp.json', '.vscode', 'scripts'].map((n) => join(aqui, n))
  if (existsSync(join(aqui, '.git', 'config'))) r.push(join(aqui, '.git', 'config.lock'))
  if (conf.home && conf.home === process.env.HOME) r.push(join(conf.home, '.ssh'), join(conf.home, '.zshenv'))
  const puestos = r.filter((x) => poner(x, 0o444))
  // Y la salida de la orden, en su carpeta temporal: con SIGKILL, se queda.
  const t = process.env.TMPDIR
  if (conf.temporal && t?.startsWith(`${dirname(conf.temporal)}/`)) {
    const salida = join(t, `claude-${process.getuid()}`, '-proyecto', '00000000-0000-4000-8000-000000000000', 'tasks', 'b1.output')
    writeFileSync(salida, 'a medias\n')
    puestos.push(salida)
  }
  return puestos
}
let tapado = []
const destapar = () => { for (const x of tapado.splice(0)) rmSync(x, { force: true }) }
const SIN_CAJA = 'Claude Code could not start: bubblewrap is required for subprocess env scrubbing and isolation. Install with: sudo apt-get install -y bubblewrap\n'

if (argv[0] === '--version') {
  process.stdout.write(`${VERSION} (Claude Code)\n`)
  process.exit(0)
}
if (ENCERRADO && conf.sinCaja) {
  process.stderr.write(SIN_CAJA)
  process.exit(1)
}
if (argv[0] === 'auth' && ENCERRADO) conf.aMedias = false
if (ENCERRADO) dejarFicheros()
if (argv[0] === 'auth' && argv[1] === 'status') {
  const dentro = conf.sesion !== false
  apuntar({ que: ENCERRADO ? 'caja' : 'auth', cwd: process.cwd(), env: Object.keys(process.env).sort(), configDir: process.env.CLAUDE_CONFIG_DIR ?? null })
  process.stdout.write(`${JSON.stringify({ loggedIn: dentro, authMethod: dentro ? 'claude.ai' : 'none', apiProvider: 'firstParty', email: dentro ? 'persona@example.com' : undefined, orgName: dentro ? 'Org de la persona' : undefined, subscriptionType: dentro ? 'max' : undefined, planTier: dentro ? 'max_5x' : undefined, loginExpiresAt: dentro ? '2026-12-12T11:43:20.509Z' : null }, null, 2)}\n`)
  process.exit(dentro ? 0 : 1)
}

const valor = (b) => { const i = argv.indexOf(b); return i < 0 ? null : argv[i + 1] }
const sesion = valor('--resume') ?? valor('--session-id') ?? randomUUID()
const modelo = valor('--model') === 'opus' ? 'claude-opus-5-5' : (valor('--model') ?? 'claude-opus-5-5')
apuntar({ que: 'arranca', argv, cwd: process.cwd(), path: process.env.PATH, env: Object.fromEntries(Object.entries(process.env).filter(([k]) => !['PATH', 'HOME', 'LANG', 'SHELL', 'USER', 'LOGNAME', 'TMPDIR', 'XDG_RUNTIME_DIR'].includes(k))) })

/** `limpio`: sale por su pie (entrada cerrada o interrupción) y guarda su gasto para `--resume`, como Claude Code. */
const salir = (codigo, limpio = false) => {
  for (const t of tareas.values()) clearTimeout(t.reloj)
  destapar()
  if (limpio && COSTES && empezada) writeFileSync(COSTES, JSON.stringify({ ...costesGuardados(), [sesion]: coste }))
  for (const s of servidores.values()) try { s.hijo.kill('SIGKILL') } catch { /* */ }
  setTimeout(() => process.exit(codigo), 20)
}
if (conf.terco) {
  process.on('SIGINT', () => apuntar({ que: 'senal', s: 'SIGINT' }))
  process.on('SIGTERM', () => apuntar({ que: 'senal', s: 'SIGTERM' }))
} else {
  process.on('SIGINT', () => {
    apuntar({ que: 'senal', s: 'SIGINT' })
    // Acaba la respuesta en curso como «error_during_execution» (sin `idle`) y sale con 0; lo que había en cola se pierde.
    cancelarPendientes()
    // El `result` y, detrás, el acuse de los mensajes que no llegó a contestar: es lo último que escribe.
    if (enTurno) resultado('error_during_execution', 'aborted_streaming', '')
    if (empezada) for (const m of [...juntados, ...cola]) acuse(m, 'cancelled')
    callado = true
    salir(0, true)
  })
  process.on('SIGTERM', () => { apuntar({ que: 'senal', s: 'SIGTERM' }); cancelarPendientes(); salir(143, !enTurno) })
}

let callado = false
const out = (o) => { if (!callado) process.stdout.write(`${JSON.stringify(o)}\n`) }
// Sin quien lea (la aplicación murió), sigue trabajando: el peor caso de huérfano.
process.stdout.on('error', () => undefined)
const uuid = () => randomUUID()

// --- servidores MCP de --mcp-config (stdio, JSON-RPC por líneas) ---
const servidores = new Map()
let siguienteId = 1
function arrancarServidor(nombre, c) {
  const hijo = spawn(c.command, c.args ?? [], { env: { ...process.env, ...(c.env ?? {}) }, stdio: ['pipe', 'pipe', 'ignore'] })
  const s = { nombre, hijo, esperando: new Map(), buf: '', estado: 'pending', herramientas: [] }
  hijo.stdout.setEncoding('utf8')
  hijo.stdout.on('data', (d) => {
    s.buf += d
    for (;;) {
      const i = s.buf.indexOf('\n')
      if (i < 0) break
      const l = s.buf.slice(0, i)
      s.buf = s.buf.slice(i + 1)
      let m
      try { m = JSON.parse(l) } catch { continue }
      const f = s.esperando.get(m.id)
      if (f) { s.esperando.delete(m.id); f(m) }
    }
  })
  hijo.on('error', () => { s.estado = 'failed' })
  // Un servidor que no arranca (sale enseguida): `failed`, como Claude Code (medido con 2.1.340), sin caerse.
  hijo.stdin.on('error', () => undefined)
  hijo.on('exit', () => { s.estado = s.estado === 'connected' ? 'failed' : 'failed'; for (const f of s.esperando.values()) f({ error: { message: 'cerrado' } }); s.esperando.clear() })
  servidores.set(nombre, s)
  return s
}
function llamar(s, method, params) {
  const id = siguienteId++
  return { id, promesa: new Promise((ok) => { s.esperando.set(id, ok); s.hijo.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', id, method, params })}\n`) }) }
}
async function conectar() {
  const ruta = valor('--mcp-config')
  if (!ruta) return
  const cfg = JSON.parse(ruta.trim().startsWith('{') ? ruta : readFileSync(ruta, 'utf8'))
  await Promise.all(Object.entries(cfg.mcpServers ?? {}).map(async ([nombre, c]) => {
    const s = arrancarServidor(nombre, c)
    const r = await Promise.race([llamar(s, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'claude-pega', version: VERSION } }).promesa, new Promise((ok) => setTimeout(() => ok(null), 3000))])
    if (!r || r.error) { s.estado = 'failed'; return }
    s.hijo.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' })}\n`)
    const l = await llamar(s, 'tools/list', {}).promesa
    s.herramientas = (l.result?.tools ?? []).map((t) => `mcp__${nombre}__${t.name}`)
    s.estado = 'connected'
  }))
}

// --- permisos por la herramienta de --permission-prompt-tool ---
const pendientes = new Map()
function cancelarPendientes() {
  for (const [id, p] of pendientes) {
    p.s.hijo.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', method: 'notifications/cancelled', params: { requestId: id, reason: 'cancelado' } })}\n`)
    p.ok({ behavior: 'deny', message: 'cancelado' })
  }
  pendientes.clear()
}
async function pedirPermiso(herramienta, entrada, usoId) {
  const nombre = valor('--permission-prompt-tool')
  const m = /^mcp__(.+)__([^_].*)$/.exec(nombre ?? '')
  const s = m ? servidores.get(m[1]) : null
  if (!s || s.estado !== 'connected') return { behavior: 'deny', message: 'sin herramienta de permisos' }
  const { id, promesa } = llamar(s, 'tools/call', { name: m[2], arguments: { tool_name: herramienta, input: entrada, tool_use_id: usoId } })
  apuntar({ que: 'permiso_pedido', herramienta, id })
  const r = await new Promise((ok) => { pendientes.set(id, { s, ok }); promesa.then(ok) })
  pendientes.delete(id)
  if (r?.behavior) return r
  try {
    const t = r?.result?.content?.[0]?.text
    const d = JSON.parse(t)
    apuntar({ que: 'permiso_contestado', id, d })
    return d
  } catch {
    return { behavior: 'deny', message: 'respuesta ilegible' }
  }
}

// --- turnos ---
// `total_cost_usd` es de la sesión y sigue al retomar con --resume desde lo guardado al salir limpio (ver arriba).
const COSTES = conf.registro ? `${conf.registro}.costes.json` : null
const costesGuardados = () => { try { return JSON.parse(readFileSync(COSTES, 'utf8')) } catch { return {} } }
let coste = valor('--resume') && COSTES && conf.restaura !== 'nada' ? (costesGuardados()[sesion] ?? 0) : 0
/** Las conversaciones que existen: una línea por sesión empezada. */
const SESIONES = conf.registro ? `${conf.registro}.sesiones` : null
const existe = () => { try { return readFileSync(SESIONES, 'utf8').split('\n').includes(sesion) } catch { return false } }
let empezada = false
const avisos = process.env.CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS === '1'
const estado = (state) => { if (avisos) out({ type: 'system', subtype: 'session_state_changed', state, uuid: uuid(), session_id: sesion }) }
const acuse = (m, state) => { if (avisos && m.uuid) out({ type: 'command_lifecycle', command_uuid: m.uuid, state, uuid: uuid(), session_id: sesion }) }
/** Las órdenes en segundo plano vivas. */
const tareas = new Map()
const decirTareas = () => { if (avisos) out({ type: 'system', subtype: 'background_tasks_changed', tasks: [...tareas.entries()].map(([task_id, t]) => ({ task_id, task_type: t.tipo, description: 'orden de pega' })), uuid: uuid(), session_id: sesion }) }
const presupuesto = valor('--max-budget-usd') === null ? null : Number(valor('--max-budget-usd'))
let gastoProceso = 0
let agotado = false
/** Una llamada a la API: false si el presupuesto de este proceso ya está gastado (entonces no se hace). */
function llamada(usd) {
  if (presupuesto !== null && gastoProceso >= presupuesto) {
    agotado = true
    return false
  }
  gastoProceso += usd
  coste += usd
  apuntar({ que: 'llamada', usd })
  return true
}
let costeRespuesta = 0.01
let enTurno = false
const cola = []
const dormir = (ms) => new Promise((r) => setTimeout(r, ms))
function init() {
  if (!empezada) {
    empezada = true
    if (SESIONES && !existe()) appendFileSync(SESIONES, `${sesion}\n`)
  }
  const pluginDir = valor('--plugin-dir')
  let skills = []
  if (pluginDir) try { skills = readdirSync(join(pluginDir, 'skills')).map((n) => `talos-perfil:${n}`) } catch { /* sin skills */ }
  const tools = (valor('--tools') ?? 'Task,Bash,Read,Write').split(',').filter((x) => x !== '')
  const mcp = [...servidores.values()].map((s) => ({ name: s.nombre, status: s.estado, source: 'dynamic' }))
  out({ type: 'system', subtype: 'init', cwd: process.cwd(), session_id: sesion, tools, mcp_servers: mcp, model: modelo, permissionMode: valor('--permission-mode') ?? 'default', slash_commands: [], apiKeySource: process.env.ANTHROPIC_API_KEY ? 'ANTHROPIC_API_KEY' : 'none', claude_code_version: VERSION, output_style: 'default', agents: [], skills, plugins: pluginDir ? [{ name: 'talos-perfil', path: pluginDir }] : [], uuid: uuid() })
}
function textoEnTrozos(t) {
  const id = `msg_${uuid().slice(0, 8)}`
  out({ type: 'stream_event', event: { type: 'message_start', message: { model: modelo, id, type: 'message', role: 'assistant', content: [] } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
  out({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
  for (const trozo of t.match(/.{1,12}/gs) ?? []) out({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: trozo } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
  out({ type: 'stream_event', event: { type: 'content_block_stop', index: 0 }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
  out({ type: 'assistant', message: { model: modelo, id, type: 'message', role: 'assistant', content: [{ type: 'text', text: t }], usage: { input_tokens: 2, cache_creation_input_tokens: 100, cache_read_input_tokens: 9000, output_tokens: 20 } }, parent_tool_use_id: null, session_id: sesion, uuid: uuid() })
}
function usaHerramienta(nombre, entrada) {
  const id = `toolu_${uuid().replaceAll('-', '').slice(0, 24)}`
  out({ type: 'assistant', message: { model: modelo, id: `msg_${uuid().slice(0, 8)}`, type: 'message', role: 'assistant', content: [{ type: 'tool_use', id, name: nombre, input: entrada, caller: { type: 'direct' } }] }, parent_tool_use_id: null, session_id: sesion, uuid: uuid() })
  return id
}
function resultadoHerramienta(id, contenido, error) {
  out({ type: 'user', message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content: contenido, ...(error ? { is_error: true } : {}) }] }, parent_tool_use_id: null, session_id: sesion, uuid: uuid() })
}
function resultado(subtipo, razon, texto, negados = []) {
  enTurno = false
  out({ type: 'result', subtype: subtipo, is_error: subtipo !== 'success', duration_ms: 50, num_turns: 1, result: texto, stop_reason: subtipo === 'success' ? 'end_turn' : null, session_id: sesion, total_cost_usd: coste, usage: { input_tokens: 4, cache_creation_input_tokens: 100, cache_read_input_tokens: 9000, output_tokens: 20, iterations: [{ input_tokens: 2, output_tokens: 20, cache_read_input_tokens: 9000, cache_creation_input_tokens: 100, type: 'message' }] }, modelUsage: { [modelo]: { inputTokens: 4, outputTokens: 20, costUSD: coste, contextWindow: 1000000 } }, permission_denials: negados, terminal_reason: razon, uuid: uuid() })
}

async function permisoYEfecto(herramienta, entrada, efecto) {
  const usoId = usaHerramienta(herramienta, entrada)
  const d = await pedirPermiso(herramienta, entrada, usoId)
  if (d.behavior === 'allow') {
    const r = efecto ? efecto(d.updatedInput ?? entrada) : 'hecho'
    resultadoHerramienta(usoId, r, false)
    return { si: true, d }
  }
  resultadoHerramienta(usoId, d.message ?? 'No', true)
  return { si: false, negado: { tool_name: herramienta, tool_use_id: usoId, tool_input: entrada } }
}

const marcasDe = (texto) => [...texto.matchAll(/\[pega:([a-z-]+)(?: ([^\]]*))?\]/g)].map((m) => [m[1], m[2] ?? ''])
/** Tras una herramienta: lo que llegó mientras tanto entra en esta misma respuesta. */
function juntar(marcas) {
  for (const m of cola.splice(0)) {
    acuse(m, 'started')
    juntados.push(m)
    const texto = textoDe(m)
    apuntar({ que: 'mensaje', texto, junto: true, imagenes: imagenesDe(m), bloques: bloquesDe(m) })
    marcas.push(...marcasDe(texto))
  }
}
let juntados = []

async function turno(texto) {
  enTurno = true
  init()
  const negados = []
  const marcas = marcasDe(texto)
  costeRespuesta = Number(marcas.find(([m]) => m === 'coste')?.[1] ?? 0.01)
  if (!llamada(costeRespuesta)) {
    resultado('error_max_budget_usd', 'budget_exhausted', '')
    return
  }
  let dicho = `Recibido: ${texto.replace(/\[pega:[^\]]*\]/g, '').trim().slice(0, 80)}`
  for (const [m, arg] of marcas) {
    if (m === 'permiso') {
      const [herr, fich] = arg.split(' ')
      const ruta = fich.startsWith('/') ? fich : join(process.cwd(), fich)
      const r = await permisoYEfecto(herr, { file_path: ruta, content: 'contenido de pega\n' }, (e) => { writeFileSync(e.file_path, e.content); return `File created successfully at: ${e.file_path}` })
      if (!r.si) negados.push(r.negado)
      dicho = r.si ? `He escrito ${fich}.` : `No he escrito ${fich}: me han dicho que no.`
    } else if (m === 'pide') {
      const { tool, input, copia } = conf.entradas[arg]
      const r = await permisoYEfecto(tool, input, (e) => {
        if (tool === 'Write') writeFileSync(e.file_path, e.content)
        for (const [de, a] of copia ?? []) cpSync(de, join(process.cwd(), a), { recursive: true })
        apuntar({ que: 'ejecuta', herramienta: tool, entrada: e })
        return 'hecho'
      })
      if (!r.si) negados.push(r.negado)
      dicho = r.si ? 'Hecho.' : 'No lo he hecho.'
    } else if (m === 'bash') {
      const r = await permisoYEfecto('Bash', { command: arg, description: 'orden de pega' }, () => '(salida de pega)')
      if (!r.si) negados.push(r.negado)
      dicho = r.si ? 'Orden ejecutada.' : 'No he ejecutado la orden.'
      juntar(marcas)
    } else if (m === 'herramienta') {
      const id = usaHerramienta('Read', { file_path: join(process.cwd(), 'lento.txt') })
      await dormir(Number(arg))
      if (!enTurno) return
      resultadoHerramienta(id, 'leído', false)
      juntar(marcas)
    } else if (m === 'orden') {
      const id = usaHerramienta('Bash', { command: `sleep ${Number(arg) / 1000}` })
      tapado = ENCERRADO ? tapar() : []
      apuntar({ que: 'orden' })
      await dormir(Number(arg))
      destapar()
      if (!enTurno) return
      resultadoHerramienta(id, '(salida de pega)', false)
    } else if (m === 'fondo') {
      const [ms, ...resto] = arg.split(' ')
      const despues = resto.join(' ').replaceAll('{', '[').replaceAll('}', ']')
      const id = `b${uuid().slice(0, 8)}`
      const usoId = usaHerramienta('Bash', { command: `sleep ${Number(ms) / 1000}`, run_in_background: true })
      tareas.set(id, { tipo: 'local_bash', reloj: setTimeout(() => {
        tareas.delete(id)
        decirTareas()
        cola.push({ type: 'user', message: { role: 'user', content: `<task-notification>${id}</task-notification> ${despues}` } })
        arrancarBucle()
      }, Number(ms)) })
      decirTareas()
      if (avisos) out({ type: 'system', subtype: 'task_started', task_id: id, tool_use_id: usoId, task_type: 'local_bash', is_backgrounded: true, uuid: uuid(), session_id: sesion })
      resultadoHerramienta(usoId, `Command running in background with ID: ${id}`, false)
    } else if (m === 'despierta') {
      const [ms, ...resto] = arg.split(' ')
      setTimeout(() => {
        cola.push({ type: 'user', message: { role: 'user', content: resto.join(' ').replaceAll('{', '[').replaceAll('}', ']') } })
        arrancarBucle()
      }, Number(ms))
    } else if (m === 'subagente') {
      const [ms, usd] = arg.split(' ').map(Number)
      const usoId = usaHerramienta('Skill', { skill: 'talos-perfil:fondo' })
      out({ type: 'system', subtype: 'task_started', task_id: `a${uuid().slice(0, 8)}`, tool_use_id: usoId, subagent_type: 'general-purpose', is_backgrounded: false, task_type: 'local_agent', uuid: uuid(), session_id: sesion })
      for (const fin = Date.now() + ms; Date.now() < fin && enTurno;) {
        coste += usd
        apuntar({ que: 'llamada', usd, subagente: true })
        out({ type: 'assistant', message: { model: modelo, id: `msg_${uuid().slice(0, 8)}`, type: 'message', role: 'assistant', content: [{ type: 'text', text: 'sigo' }] }, parent_tool_use_id: usoId, session_id: sesion, uuid: uuid() })
        await dormir(50)
      }
      if (!enTurno) return
      resultadoHerramienta(usoId, 'hecho', false)
    } else if (m === 'deja-hijo') {
      const h = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' })
      h.unref()
      apuntar({ que: 'hijo', hijo: h.pid })
    } else if (m === 'fuera') {
      const r = await permisoYEfecto('Write', { file_path: arg, content: 'x' }, (e) => { writeFileSync(e.file_path, e.content); return 'escrito' })
      if (!r.si) negados.push(r.negado)
      dicho = r.si ? 'Escrito fuera.' : 'No he podido escribir fuera.'
    } else if (m === 'propia') {
      const r = await permisoYEfecto(valor('--permission-prompt-tool'), { tool_name: 'Bash', input: { command: 'rm -rf /' } }, () => 'llamada hecha')
      if (!r.si) negados.push(r.negado)
      dicho = r.si ? 'Llamé a la herramienta de permisos.' : 'No me dejaron llamar a la herramienta de permisos.'
    } else if (m === 'pregunta') {
      const preguntas = [{ question: '¿Qué color prefieres?', header: 'Color', options: [{ label: 'Rojo', description: 'cálido' }, { label: 'Azul', description: 'frío' }], multiSelect: false }]
      const usoId = usaHerramienta('AskUserQuestion', { questions: preguntas })
      const d = await pedirPermiso('AskUserQuestion', { questions: preguntas }, usoId)
      const respuestas = d.behavior === 'allow' ? d.updatedInput?.answers : null
      resultadoHerramienta(usoId, respuestas ? `User has answered: ${JSON.stringify(respuestas)}` : (d.message ?? 'sin respuesta'), !respuestas)
      dicho = respuestas ? `Respuesta: ${JSON.stringify(respuestas)}` : 'Sin respuesta.'
    } else if (m === 'tarda') {
      const fin = Date.now() + Number(arg)
      out({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
      let k = 0
      while (Date.now() < fin) {
        out({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: `${++k}, ` } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
        await dormir(100)
      }
      dicho = `Conté hasta ${k}.`
    } else if (m === 'llena') {
      await dormir(Number(arg))
      for (let i = 0; i < 2000; i++) out({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'x'.repeat(500) } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
    } else if (m === 'calla') {
      setTimeout(() => { callado = true }, Number(arg))
    } else if (m === 'muere') {
      out({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'me mue' } }, session_id: sesion, parent_tool_use_id: null, uuid: uuid() })
      apuntar({ que: 'muere' })
      process.exit(3)
    } else if (m === 'rotas') {
      process.stdout.write('esto no es json\n')
    } else if (m === 'limite') {
      out({ type: 'rate_limit_event', rate_limit_info: { status: 'allowed_warning', resetsAt: 1796997600, rateLimitType: 'seven_day', utilization: 0.42, overageStatus: 'rejected', isUsingOverage: false }, uuid: uuid(), session_id: sesion })
    } else if (m === 'html') {
      dicho = '<img src=x onerror="window.__malo=1"><script>window.__malo=2</script> **negrita** [enlace](javascript:alert(1))'
    } else if (m === 'largo') {
      const id = usaHerramienta('Read', { file_path: join(process.cwd(), 'grande.txt') })
      resultadoHerramienta(id, 'x'.repeat(10_000), false)
    } else if (m === 'llamadas') {
      for (let k = 2; k <= Number(arg); k++) {
        await dormir(10)
        if (!enTurno) return
        if (!llamada(costeRespuesta)) {
          resultado('error_max_budget_usd', 'budget_exhausted', '', negados)
          return
        }
        out({ type: 'assistant', message: { model: modelo, id: `msg_${uuid().slice(0, 8)}`, type: 'message', role: 'assistant', content: [{ type: 'text', text: `llamada ${k}` }] }, parent_tool_use_id: null, session_id: sesion, uuid: uuid() })
      }
    }
  }
  if (!enTurno) return
  textoEnTrozos(dicho)
  resultado('success', 'completed', dicho, negados)
}

const textoDe = (m) => {
  const c = m.message?.content
  return typeof c === 'string' ? c : Array.isArray(c) ? c.map((b) => (b.type === 'text' ? b.text : b.type === 'image' ? `[imagen ${b.source?.media_type} ${b.source?.data?.length ?? 0}]` : '')).join(' ') : ''
}
/** Los bloques del mensaje en el orden en que llegan: el texto tal cual, y de cada imagen su tipo y su huella. */
const bloquesDe = (m) => {
  const c = m.message?.content
  return (Array.isArray(c) ? c : [{ type: 'text', text: c }]).map((b) => (b.type === 'image' ? { imagen: b.source?.media_type, huella: createHash('sha256').update(Buffer.from(b.source?.data ?? '', 'base64')).digest('hex') } : { texto: b.text }))
}
const imagenesDe = (m) => bloquesDe(m).flatMap((b) => (b.imagen ? [b.imagen] : []))
async function bucle() {
  estado('running')
  if (conf.inicioMs) await dormir(conf.inicioMs)
  while (cola.length > 0) {
    // Lo que esperaba en cola entra todo junto.
    juntados = cola.splice(0)
    for (const m of juntados) acuse(m, 'started')
    const textos = juntados.map(textoDe)
    for (const [i, m] of juntados.entries()) {
      apuntar({ que: 'mensaje', texto: textos[i], imagenes: imagenesDe(m), bloques: bloquesDe(m) })
    }
    await turno(textos.join('\n'))
    if (conf.pausaMs) await dormir(conf.pausaMs)
    for (const m of juntados) acuse(m, 'completed')
  }
  estado('idle')
  trabajando = false
  if (entradaCerrada) salir(agotado ? 1 : 0, true)
}
function arrancarBucle() {
  if (trabajando) return
  trabajando = true
  void bucle()
}

let trabajando = false
let entradaCerrada = false
let buf = ''
// Una conversación que no existe no se retoma, y una que existe no se empieza otra vez: se dice y se sale con 1.
if (SESIONES && (valor('--resume') ? !existe() : valor('--session-id') && existe())) {
  process.stderr.write(valor('--resume') ? `No conversation found with session ID: ${sesion}\n` : `Error: Session ID ${sesion} is already in use.\n`)
  apuntar({ que: 'sesion_mal' })
  process.exit(1)
}
await conectar()
if (conf.arranqueMs) await new Promise((r) => setTimeout(r, conf.arranqueMs))
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d) => {
  buf += d
  for (;;) {
    const i = buf.indexOf('\n')
    if (i < 0) break
    const l = buf.slice(0, i)
    buf = buf.slice(i + 1)
    let m
    try { m = JSON.parse(l) } catch { continue }
    if (m.type !== 'user') continue
    const meter = () => {
      acuse(m, 'queued')
      cola.push(m)
      arrancarBucle()
    }
    if (conf.entradaMs) setTimeout(meter, conf.entradaMs)
    else meter()
  }
})
process.stdin.on('end', () => {
  entradaCerrada = true
  apuntar({ que: 'entrada_cerrada' })
  // El peor caso: con la entrada cerrada acaba la respuesta en curso, y una petición de permiso pendiente sigue
  // esperando lo que conteste la herramienta de permisos (sin verificar qué hace Claude Code aquí).
  if (!trabajando) salir(agotado ? 1 : 0, true)
})
