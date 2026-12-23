// Un perfil (§6) convertido en el lanzamiento de `claude -p` en flujo JSON. Todo lo que el agente carga se pasa aquí
// explícito (§2.6): sin fuentes de ajustes (`--setting-sources ""`), solo los MCP de esta lista
// (`--strict-mcp-config`), los permisos que fija el lanzador y la herramienta de permisos del propio lanzador. Sin
// efectos: devuelve las banderas y los ficheros a escribir; quien lanza los escribe en la carpeta del agente.

import { join } from 'node:path'
import type { Esfuerzo, Perfil, Topes } from '../../src/api/agentes.ts'
import { leerDentro, type CatalogoInterno, type SkillInterna } from './catalogo.ts'
import { SALIDA_MAX_TOKENS } from './medido.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

/** El servidor MCP del lanzador que contesta los permisos (`--permission-prompt-tool`, vía documentada). */
export const SERVIDOR_PERMISOS = 'talos_permisos'
/** El nombre del servidor MCP de TALOS para Claude Code (sus órdenes salen como `mcp__talos__…`). */
export const SERVIDOR_TALOS = 'talos'
/** El fichero (en la carpeta del agente) donde su relevo deja dicho que lo paró porque la aplicación no daba señales. */
export const PARADA = 'parada.json'
export const HERRAMIENTA_PERMISOS = `mcp__${SERVIDOR_PERMISOS}__pedir`
/**
 * Plazo de la herramienta de permisos: el mayor que admite un temporizador de 32 bits (24,8 días). Con la
 * inactividad apagada (`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT=0`), una petición sin contestar espera; si un día vence, la
 * herramienta da error y la acción no se hace (paso 0: un plazo vencido no aprueba).
 */
export const PLAZO_PERMISOS_MS = 2_147_483_647

export interface Orden {
  orden: string
  args: string[]
  env: Record<string, string>
}

export interface Contexto {
  proyecto: string
  estado: string | null
  /** Carpeta propia del agente en los datos de la aplicación (ficheros del lanzamiento y su plugin). */
  carpeta: string
  sesion: { nueva: string } | { retomar: string }
  modelo: string
  esfuerzo: Esfuerzo
  topes: Required<Topes>
  relevo: Orden
  socket: string
  ficha: string
  talosMcp: Orden | null
  /** ¿Tiene la orden `talos` en su terminal? */
  orden?: boolean
  /** Motor: ¿tiene en su terminal (encerrada) el `python3` de TALOS, con CadQuery? Sin dato, no se dice nada (Claude Code). */
  python?: boolean
}

export interface Lanzamiento {
  argv: string[]
  /** Ruta → contenido: lo que hay que escribir antes de lanzar (todo dentro de `contexto.carpeta`). */
  ficheros: Map<string, string>
  plugin: { carpeta: string; skills: SkillInterna[] } | null
  avisos: string[]
}

const HERRAMIENTAS = {
  normal: ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash', 'NotebookEdit', 'Skill', 'AskUserQuestion'],
  estricto: ['Read', 'Glob', 'Grep', 'Skill', 'AskUserQuestion'],
}

/**
 * Lo que abre trabajo que gasta fuera del tope o que despierta solo al agente (`medido.ts`, 1 y 7). Con `--tools` ya no las
 * tiene; se niegan además por su nombre, por si una versión las trajera siempre.
 */
const NEGADAS = ['WebFetch', 'WebSearch', 'Agent', 'Task', 'Workflow', 'ScheduleWakeup', 'CronCreate', 'Monitor']

/** §2.3: lo negado siempre, lo que pregunta y lo que no. «Estricto» además no escribe ni usa la terminal. */
function ajustes(perfil: Perfil, estado: string | null, hooks: Record<string, unknown[]> | null): Record<string, unknown> {
  const deny = [
    ...NEGADAS,
    // Otro Claude Code lanzado desde la terminal gastaría con su cuenta y fuera de su tope.
    'Bash(claude)', 'Bash(claude *)',
    'Read(~/.claude/**)', 'Edit(~/.claude/**)', 'Read(~/.claude.json)', 'Edit(~/.claude.json)',
    'Edit(.claude/**)', 'Edit(.mcp.json)',
    // La carpeta de estado se lee (va en `--add-dir`) y no se escribe: ahí están los trabajos y los recibos (D-161). `//` es la
    // raíz del disco; lo que lleve signos de patrón lo para el lanzador al pedir el permiso.
    'Edit(~/.local/state/talos/**)', ...(estado ? [`Edit(/${estado}/**)`] : []),
  ]
  if (perfil.permisos === 'estricto') deny.push('Bash', 'Write', 'Edit', 'NotebookEdit')
  const a: Record<string, unknown> = {
    permissions: {
      allow: ['mcp__talos__*'],
      ask: ['Bash', 'Write', 'Edit', 'NotebookEdit'],
      deny,
      blockReadsOutsideWorkingDirectories: true,
      blockWritesOutsideWorkingDirectories: true,
      disableBypassPermissionsMode: 'disable',
    },
  }
  if (hooks) a.hooks = hooks
  return a
}

export const textoDeRechazada = (id: string, problema: string): string => tr('resto.perfil.rechazada', { id, problema })

function funcionEnTexto(f: Perfil['funcion']): string {
  return typeof f === 'string' ? f : f.propia
}

/** Lo que el agente tiene de TALOS en este proyecto. La habilidad dice cómo se trabaja; esto, dónde está cada cosa. */
const conTalos = (c: Pick<Contexto, 'proyecto' | 'estado' | 'orden' | 'python'>): string[] => [
  '## TALOS en este proyecto',
  `- Las pruebas se piden con las herramientas de \`talos\` (MCP), con \`carpeta_base\` = \`${c.proyecto}\`. Son las únicas que dejan recibos que cuentan.`,
  c.orden
    ? '- En la terminal está la orden `talos`, para mirar: `talos etapas .` dice qué etapa toca y `talos explicar`, qué órdenes hay.'
    : '- En la terminal no está la orden `talos`: la etapa que toca se ve en `recibos/`.',
  ...(c.python === undefined ? [] : [c.python
    ? '- En la terminal tienes `python3` con CadQuery: cada pieza se escribe con un script (en `cad/`) que guarda su STEP. Sin red ni los ficheros de la persona de fuera del proyecto: no se instala nada.'
    : '- En la terminal no está el Python de TALOS (con CadQuery): no puedes escribir piezas con un script. Díselo a la persona antes de buscar otro.']),
  '- La habilidad de TALOS, si el proyecto la lleva, está en `.claude/skills/talos/`; el encargo, en `PROYECTO.md`.',
  '- Las fotos que manda la persona se quedan en `encargo/fotos-…/` (las del encargo) y en `fotos/`, con lo que dijo de cada una en `comentarios.txt`: ábrelas cuando necesites volver a verlas.',
  ...(c.estado ? [`- La carpeta de estado, \`${c.estado}\`, se lee y no se escribe.`] : []),
  '- Puede haber otro agente trabajando en esta carpeta: antes de cambiar un fichero, vuelve a leerlo.',
]

/** Las instrucciones fijas del perfil, leídas del catálogo de ahora (un id viejo no se adivina: no se lanza). */
function leerFijas(perfil: Perfil, cat: CatalogoInterno): { r: CatalogoInterno['instrucciones_fijas'][number]; texto: string }[] | { error: string } {
  const fijas = []
  for (const id of perfil.instrucciones_fijas) {
    const r = cat.instrucciones_fijas.find((x) => x.id === id)
    if (!r) return { error: tr('resto.perfil.sinInstruccion', { id }) }
    // Con las mismas reglas que el catálogo, por si un enlace apareció después de leerlo (H6).
    const texto = leerDentro(r.ruta, r.raices)
    if (texto === null) return { error: tr('resto.perfil.noLeeInstruccion', { nombre: r.nombre }) }
    fijas.push({ r, texto })
  }
  return fijas
}

/** Las instrucciones que van detrás de las del programa: quién es, cómo actúa, TALOS en este proyecto y sus instrucciones fijas. */
function textoDeInstrucciones(perfil: Perfil, c: Pick<Contexto, 'proyecto' | 'estado' | 'orden' | 'python'> & { conTalos: boolean }, fijas: { r: { nombre: string; origen: string }; texto: string }[]): string[] {
  return [
    `# Agente de TALOS: ${perfil.nombre}`,
    `Función: ${funcionEnTexto(perfil.funcion)}`,
    '',
    '## Cómo actúa',
    perfil.como_actua.trim() === '' ? '(sin indicaciones)' : perfil.como_actua,
    ...(c.conTalos ? ['', ...conTalos(c)] : []),
    ...fijas.flatMap(({ r, texto }) => ['', `## Instrucción fija: ${r.nombre} (${r.origen})`, texto.trimEnd()]),
  ]
}

export function prepararLanzamiento(perfil: Perfil, cat: CatalogoInterno, c: Contexto): Lanzamiento | { error: string } {
  const avisos: string[] = []
  // Lo elegido tiene que estar en el catálogo de ahora; si no, no se lanza (un id viejo no se adivina).
  const fijas = leerFijas(perfil, cat)
  if ('error' in fijas) return fijas
  const skills: SkillInterna[] = []
  for (const id of perfil.skills) {
    const s = cat.skills.find((x) => x.id === id)
    if (!s) return { error: cat.rechazados.has(id) ? textoDeRechazada(id, cat.rechazados.get(id)!) : tr('resto.perfil.sinSkill', { id }) }
    skills.push(s)
  }
  let hooks: Record<string, unknown[]> | null = null
  for (const id of perfil.hooks) {
    const h = cat.hooks.find((x) => x.id === id)
    if (!h) return { error: cat.rechazados.has(id) ? tr('resto.perfil.hookNo', { id, problema: String(cat.rechazados.get(id)) }) : tr('resto.perfil.sinHook', { id }) }
    hooks ??= {}
    ;(hooks[h.evento] ??= []).push({ ...(h.matcher ? { matcher: h.matcher } : {}), hooks: [h.hook] })
  }

  const ficheros = new Map<string, string>()
  const instrucciones = [...textoDeInstrucciones(perfil, { ...c, conTalos: c.talosMcp !== null }, fijas), ''].join('\n')
  const rutaInstr = join(c.carpeta, 'instrucciones.md')
  ficheros.set(rutaInstr, instrucciones)

  const servidores: Record<string, unknown> = {}
  if (c.talosMcp) {
    servidores[SERVIDOR_TALOS] = { type: 'stdio', command: c.talosMcp.orden, args: [...c.talosMcp.args, '--raiz', c.proyecto], env: c.talosMcp.env }
  } else {
    avisos.push(tr('resto.perfil.sinMcp'))
  }
  servidores[SERVIDOR_PERMISOS] = {
    type: 'stdio', command: c.relevo.orden, args: c.relevo.args,
    env: { ...c.relevo.env, TALOS_RELEVO_SOCKET: c.socket, TALOS_RELEVO_FICHA: c.ficha, TALOS_RELEVO_PARADA: join(c.carpeta, PARADA) },
    timeout: PLAZO_PERMISOS_MS,
  }
  const rutaMcp = join(c.carpeta, 'mcp.json')
  ficheros.set(rutaMcp, `${JSON.stringify({ mcpServers: servidores }, null, 1)}\n`)
  const rutaAjustes = join(c.carpeta, 'ajustes.json')
  ficheros.set(rutaAjustes, `${JSON.stringify(ajustes(perfil, c.estado, hooks), null, 1)}\n`)

  const argv = [
    '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--include-partial-messages',
    '--model', c.modelo, '--effort', c.esfuerzo,
    '--setting-sources', '', '--strict-mcp-config', '--mcp-config', rutaMcp, '--settings', rutaAjustes,
    '--permission-mode', 'default', '--permission-prompt-tool', HERRAMIENTA_PERMISOS,
    '--tools', HERRAMIENTAS[perfil.permisos].join(','), '--disallowedTools', NEGADAS.join(','),
    '--append-system-prompt-file', rutaInstr,
    '--max-turns', String(c.topes.vueltas), '--max-budget-usd', String(c.topes.gasto_usd),
  ]
  let plugin: Lanzamiento['plugin'] = null
  if (skills.length > 0) {
    const carpeta = join(c.carpeta, 'plugin')
    plugin = { carpeta, skills }
    ficheros.set(join(carpeta, '.claude-plugin', 'plugin.json'), `${JSON.stringify({ name: 'talos-perfil', version: '0.0.0', description: `Skills del perfil «${perfil.nombre}»` }, null, 1)}\n`)
    argv.push('--plugin-dir', carpeta)
  }
  if (c.estado && c.estado !== c.proyecto && !c.estado.startsWith(`${c.proyecto}/`)) argv.push('--add-dir', c.estado)
  if ('nueva' in c.sesion) argv.push('--session-id', c.sesion.nueva)
  else argv.push('--resume', c.sesion.retomar)
  return { argv, ficheros, plugin, avisos }
}

/** Lo que se lee de cada skill del perfil para dárselo al motor como instrucciones: no más de esto por skill, ni en total. */
const MAX_SKILL_MOTOR = 256 * 1024
const MAX_INSTRUCCIONES_MOTOR = 1024 * 1024

/**
 * Las instrucciones del motor de TALOS (MOTOR.md §3, `empezar.instrucciones`): las mismas que Claude Code recibe detrás de las
 * suyas y, como el motor no carga skills, el `SKILL.md` de cada skill del perfil entero (la habilidad de TALOS entre ellas). Los
 * hooks son de Claude Code: con el motor no corren, y se dice.
 */
export function instruccionesDelMotor(perfil: Perfil, cat: CatalogoInterno, c: Pick<Contexto, 'proyecto' | 'estado' | 'orden' | 'python'>): { texto: string; avisos: string[] } | { error: string } {
  const fijas = leerFijas(perfil, cat)
  if ('error' in fijas) return fijas
  const partes = textoDeInstrucciones(perfil, { ...c, conTalos: true }, fijas)
  for (const id of perfil.skills) {
    const s = cat.skills.find((x) => x.id === id)
    if (!s) return { error: cat.rechazados.has(id) ? textoDeRechazada(id, cat.rechazados.get(id)!) : tr('resto.perfil.sinSkill', { id }) }
    const texto = leerDentro(join(s.carpeta, 'SKILL.md'), s.raices)
    if (texto === null) return { error: tr('resto.perfil.noLeeSkill', { nombre: s.nombre }) }
    if (Buffer.byteLength(texto) > MAX_SKILL_MOTOR) return { error: tr('resto.perfil.skillGrande', { nombre: s.nombre }) }
    partes.push('', `## Skill: ${s.nombre} (${s.origen})`, `Sus ficheros están en \`${s.carpeta}\`.`, '', texto.trimEnd())
  }
  const texto = [...partes, ''].join('\n')
  if (Buffer.byteLength(texto) > MAX_INSTRUCCIONES_MOTOR) return { error: tr('resto.perfil.muyGrande') }
  const avisos = perfil.hooks.length > 0 ? [tr('resto.perfil.sinHooks')] : []
  return { texto, avisos }
}

export type Cuenta = { tipo: 'suscripcion'; carpeta: string | null } | { tipo: 'clave_api'; clave: string }

const PASAN = new Set(['PATH', 'HOME', 'USER', 'LOGNAME', 'SHELL', 'LANG', 'LANGUAGE', 'TZ', 'TMPDIR', 'XDG_RUNTIME_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME'])

/**
 * El entorno del agente (§2.2, §7): lista cerrada de variables del sistema (nada de `CLAUDE*`/`ANTHROPIC*` de quien
 * arranca la aplicación, ni `LD_PRELOAD`, ni `NODE_OPTIONS`), sin memoria automática, sin plazo de inactividad para
 * las herramientas MCP (la de permisos espera), y lo de su cuenta: la carpeta de configuración o la clave de API, solo
 * en el entorno de este agente. `temporal`: su carpeta temporal, propia, que se quita cuando acaba. `talos`: lo que necesita la
 * orden `talos` (PATH, TALOS_ESTADO, TALOS_EJECUTORES).
 */
/**
 * El entorno del motor de TALOS: la misma lista cerrada del sistema, su carpeta temporal y lo que diga su orden (Electron como
 * Node). Nada de la cuenta: la clave va solo en `empezar`, por su entrada (MOTOR.md §3).
 */
export function entornoDelMotor(base: Readonly<Record<string, string | undefined>>, temporal: string | undefined, orden: Readonly<Record<string, string>>): Record<string, string> {
  const e: Record<string, string> = {}
  for (const [k, v] of Object.entries(base)) {
    if (v === undefined) continue
    if (PASAN.has(k) || /^LC_[A-Z]+$/.test(k)) e[k] = v
  }
  if (temporal !== undefined) e.TMPDIR = temporal
  return { ...e, ...orden }
}

export function entornoDelAgente(base: Readonly<Record<string, string | undefined>>, cuenta: Cuenta, temporal?: string, talos: Readonly<Record<string, string>> = {}): Record<string, string> {
  const e: Record<string, string> = {}
  for (const [k, v] of Object.entries(base)) {
    if (v === undefined) continue
    if (PASAN.has(k) || /^LC_[A-Z]+$/.test(k)) e[k] = v
  }
  Object.assign(e, talos)
  if (temporal !== undefined) e.TMPDIR = temporal
  e.CLAUDE_CODE_DISABLE_AUTO_MEMORY = '1'
  e.CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT = '0'
  // Para la cuenta de gasto (`medido.ts`, 3 y 8): que diga cuándo trabaja y cuándo no, y que una respuesta no pueda costar lo
  // que quiera.
  e.CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS = '1'
  e.CLAUDE_CODE_MAX_OUTPUT_TOKENS = String(SALIDA_MAX_TOKENS)
  // Lo que lanza el agente (órdenes de terminal, servidores MCP) no hereda la clave de su cuenta (9).
  e.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB = '1'
  // Sin las skills que trae Claude Code: solo las del perfil. Las que aun así quedan salen en `agente.inicio`.
  e.CLAUDE_CODE_DISABLE_BUNDLED_SKILLS = '1'
  if (cuenta.tipo === 'suscripcion' && cuenta.carpeta) e.CLAUDE_CONFIG_DIR = cuenta.carpeta
  if (cuenta.tipo === 'clave_api') e.ANTHROPIC_API_KEY = cuenta.clave
  return e
}
