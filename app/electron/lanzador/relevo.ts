// Relevo de permisos: el servidor MCP por stdio que Claude Code arranca para `--permission-prompt-tool
// mcp__talos_permisos__pedir` (la vía documentada). No decide nada: cada petición de permiso se la pasa al lanzador
// por su socket Unix (con la ficha del agente) y devuelve lo que el lanzador conteste. Si el lanzador no está o se
// corta la conexión, contesta «no»: nunca aprueba solo. Si Claude Code cancela la petición
// (`notifications/cancelled`), corta la conexión y el lanzador la retira.
//
// Además vigila al lanzador (B2): tiene abierta con él una conexión que solo se cierra si el lanzador muere (o si
// nunca estuvo). Entonces dice «no» a lo pendiente y mata al agente: el grupo de procesos de Claude Code (el lanzador
// lo arranca como jefe de su grupo), con sus servidores MCP, lo que haya lanzado y este relevo. Un agente no trabaja
// sin su lanzador vivo.
//
// Y sin su lanzador despierto tampoco: por esa conexión el lanzador da señales cada segundo (latido). Si deja de darlas
// (la aplicación está congelada), nadie lee lo que el agente gasta: el relevo lo interrumpe, para que acabe y diga su
// gasto, y poco después mata lo que quede del grupo. Cuenta sus propios tics sin latido, no la hora: si el equipo se
// suspende, se paran los dos a la vez y al volver no ha pasado nada.
//
// Sin dependencias: solo módulos de Node. Corre con Node (`node relevo.ts`) o con el Electron de la app como Node
// (`ELECTRON_RUN_AS_NODE=1`, construido a `dist/electron/relevo.cjs`).

import { readFileSync, writeFileSync } from 'node:fs'
import { connect, type Socket } from 'node:net'

const SOCKET = process.env.TALOS_RELEVO_SOCKET ?? ''
const FICHA = process.env.TALOS_RELEVO_FICHA ?? ''
/** Dónde se deja dicho que se paró al agente por falta de latido (el lanzador lo lee al volver). */
const PARADA = process.env.TALOS_RELEVO_PARADA ?? ''
/** Cada cuánto da señales el lanzador, cuántos tics sin ninguna se aguantan y cuánto se espera tras interrumpir. */
const LATIDO_MS = Number(process.env.TALOS_RELEVO_LATIDO_MS) || 1000
const TICS_SIN_LATIDO = 5
const TICS_TRAS_INTERRUMPIR = 2
const MAX_LINEA = 64 * 1024 * 1024

/** Grupo de procesos de un pid (campo 5 de `/proc/<pid>/stat`), o null. */
function grupoDe(pid: number): number | null {
  try {
    const s = readFileSync(`/proc/${pid}/stat`, 'utf8')
    const g = Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[2])
    return Number.isSafeInteger(g) && g > 1 ? g : null
  } catch {
    return null
  }
}
/** Quien arrancó este relevo (Claude Code) y su grupo, vistos al arrancar. */
const PADRE = process.ppid
const GRUPO = grupoDe(PADRE)
let saliendo = false
/** Ya se ha interrumpido al agente por falta de latido: solo queda acabar con su grupo. */
let parando = false

const enviar = (o: unknown) => process.stdout.write(`${JSON.stringify(o)}\n`)
const texto = (r: unknown) => ({ content: [{ type: 'text', text: JSON.stringify(r) }] })
const no = (motivo: string) => ({ behavior: 'deny', message: motivo })

/** Lo que manda el lanzador, comprobado: solo «allow» (con o sin `updatedInput`) o «deny» con su motivo. */
function decision(v: unknown): Record<string, unknown> {
  const o = v as { behavior?: unknown; message?: unknown; updatedInput?: unknown } | null
  if (o?.behavior === 'allow') {
    return o.updatedInput !== null && typeof o.updatedInput === 'object' && !Array.isArray(o.updatedInput) ? { behavior: 'allow', updatedInput: o.updatedInput } : { behavior: 'allow' }
  }
  return no(typeof o?.message === 'string' && o.message !== '' ? o.message : 'No.')
}

const abiertas = new Map<string | number, Socket>()
const porContestar = new Map<string | number, (r: Record<string, unknown>) => void>()

/**
 * El lanzador no está: «no» a lo pendiente y fuera el agente. Solo se mata el grupo si es el de Claude Code (jefe de su
 * grupo, como lo arranca el lanzador) y este relevo está dentro (así el grupo existe y es el suyo); si no, solo a Claude
 * Code, y solo si sigue siendo quien arrancó este relevo.
 */
function matarAgente(): void {
  if (saliendo) return
  saliendo = true
  for (const c of [...porContestar.values()]) c(no('La aplicación no está: no se hace.'))
  try {
    if (GRUPO !== null && GRUPO === PADRE && grupoDe(process.pid) === GRUPO) process.kill(-GRUPO, 'SIGKILL')
    else if (process.ppid === PADRE && PADRE > 1) process.kill(PADRE, 'SIGKILL')
  } catch {
    // ya no estaban
  }
  process.exit(1)
}

/**
 * El lanzador no da señales: se interrumpe a Claude Code (acaba la respuesta, guarda su gasto y sale) y, al poco, fuera
 * el grupo entero. No se contesta a los permisos pendientes: con un «no», el agente seguiría con otra llamada.
 */
function pararPorSilencio(): void {
  if (saliendo || parando) return
  parando = true
  try {
    if (PARADA !== '') writeFileSync(PARADA, `${JSON.stringify({ t: Date.now() })}\n`, { mode: 0o600 })
  } catch {
    // sin el aviso, se para igual
  }
  try {
    if (process.ppid === PADRE && PADRE > 1) process.kill(PADRE, 'SIGINT')
  } catch {
    // ya no estaba
  }
  setTimeout(matarAgente, TICS_TRAS_INTERRUMPIR * LATIDO_MS)
}

/** La conexión de vigilancia: se queda abierta mientras viva el lanzador, y por ella llega su latido. */
function vigilar(): void {
  if (SOCKET === '' || FICHA === '') {
    matarAgente()
    return
  }
  const s = connect(SOCKET)
  s.on('connect', () => s.write(`${JSON.stringify({ ficha: FICHA, vigilar: true })}\n`))
  let tics = 0
  s.on('data', () => { tics = 0 })
  setInterval(() => { if (++tics > TICS_SIN_LATIDO) pararPorSilencio() }, LATIDO_MS)
  s.on('error', () => matarAgente())
  s.on('close', () => matarAgente())
}

function pedir(id: string | number, args: unknown): void {
  let contestado = false
  const contestar = (r: Record<string, unknown>) => {
    if (contestado) return
    contestado = true
    abiertas.delete(id)
    porContestar.delete(id)
    enviar({ jsonrpc: '2.0', id, result: texto(r) })
  }
  porContestar.set(id, contestar)
  if (SOCKET === '' || FICHA === '') {
    contestar(no('El lanzador de TALOS no está: no se hace.'))
    return
  }
  const s = connect(SOCKET)
  abiertas.set(id, s)
  let buf = ''
  s.setEncoding('utf8')
  s.on('connect', () => s.write(`${JSON.stringify({ ficha: FICHA, args })}\n`))
  s.on('data', (d: string) => {
    buf += d
    const i = buf.indexOf('\n')
    if (i < 0) {
      if (buf.length > MAX_LINEA) s.destroy()
      return
    }
    let r: unknown
    try {
      r = (JSON.parse(buf.slice(0, i)) as { resultado?: unknown }).resultado
    } catch {
      r = null
    }
    contestar(decision(r))
    s.end()
  })
  // Se cortó sin contestar (la aplicación se cerró, o se canceló): no.
  s.on('error', () => contestar(no('La aplicación no ha contestado: no se hace.')))
  s.on('close', () => contestar(no('La aplicación no ha contestado: no se hace.')))
}

let buf = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d: string) => {
  buf += d
  for (;;) {
    const i = buf.indexOf('\n')
    if (i < 0) break
    const l = buf.slice(0, i)
    buf = buf.slice(i + 1)
    atender(l)
  }
  if (buf.length > MAX_LINEA) buf = ''
})
/** Claude Code cierra sus servidores al salir. Si se le está parando por silencio, aquí se espera para acabar con su grupo. */
function alCerrarse(): void {
  if (parando) {
    setInterval(() => { if (process.ppid !== PADRE) matarAgente() }, 50)
    return
  }
  saliendo = true
  for (const s of abiertas.values()) s.destroy()
  process.exit(0)
}
process.stdin.on('end', () => {
  // ¿Ha cerrado él, o ha muerto de golpe? Muerto, nadie más que este relevo está seguro de quedar para acabar con su grupo.
  if (parando) alCerrarse()
  else setTimeout(() => { if (process.ppid !== PADRE) matarAgente(); else alCerrarse() }, 50)
})
process.on('SIGTERM', alCerrarse)
process.on('SIGINT', alCerrarse)
vigilar()

function atender(l: string): void {
  let m: { id?: string | number; method?: unknown; params?: Record<string, unknown> }
  try {
    m = JSON.parse(l)
  } catch {
    return
  }
  if (m.method === 'notifications/cancelled') {
    const id = (m.params as { requestId?: string | number } | undefined)?.requestId
    if (id !== undefined) {
      const s = abiertas.get(id)
      abiertas.delete(id)
      s?.destroy()
    }
    return
  }
  if (m.id === undefined || m.id === null) return
  const id = m.id
  switch (m.method) {
    case 'initialize': {
      const v = (m.params as { protocolVersion?: unknown } | undefined)?.protocolVersion
      enviar({ jsonrpc: '2.0', id, result: { protocolVersion: typeof v === 'string' ? v : '2024-11-05', capabilities: { tools: {} }, serverInfo: { name: 'talos_permisos', version: '1.0.0' } } })
      return
    }
    case 'ping':
      enviar({ jsonrpc: '2.0', id, result: {} })
      return
    case 'tools/list':
      enviar({
        jsonrpc: '2.0', id,
        result: {
          tools: [{
            name: 'pedir',
            description: 'Uso interno de la aplicación TALOS: pregunta a la persona si deja usar una herramienta. No la llames tú.',
            inputSchema: { type: 'object', properties: { tool_name: { type: 'string' }, input: { type: 'object' }, tool_use_id: { type: 'string' } }, required: ['tool_name', 'input'], additionalProperties: true },
          }],
        },
      })
      return
    case 'tools/call': {
      const p = m.params ?? {}
      if (p.name !== 'pedir') {
        enviar({ jsonrpc: '2.0', id, error: { code: -32602, message: 'herramienta desconocida' } })
        return
      }
      pedir(id, p.arguments ?? null)
      return
    }
    default:
      enviar({ jsonrpc: '2.0', id, error: { code: -32601, message: 'método desconocido' } })
  }
}
