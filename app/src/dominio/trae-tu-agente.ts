// «Usar TALOS desde tu agente» (MOTOR.md §5, D-247): la orden de `talos-mcp` para el proyecto abierto y, para cada programa, el
// bloque que hay que copiar en su configuración. Cada formato sale de la documentación de ese programa (la `fuente` de cada bloque,
// leída el 20-12-2026); lo que no dice su documentación no se pone.
//
// Sin React ni puente: entra lo que contesta la aplicación (`talos.conexion`) y sale texto (en el idioma de ahora).

import { t, type ClaveSimple as Clave } from '../idioma/idioma.ts'

/** Cómo se arranca `talos-mcp` para el proyecto abierto: lo da la aplicación (electron/lanzador/conexion-mcp.ts). */
export interface Conexion {
  orden: string
  args: string[]
  env: Record<string, string>
  proyecto: string
}

export type Formato = 'orden' | 'json' | 'toml' | 'yaml'

export interface Bloque {
  /** Para `data-programa` y las pruebas. */
  id: 'claude-code' | 'claude-desktop' | 'codex' | 'hermes' | 'cursor' | 'generico'
  programa: string
  /** Qué hacer con el texto, en una frase. */
  donde: string
  formato: Formato
  texto: string
  /** La página de su documentación de la que sale el formato. */
  fuente: string
  /** Lo que hay que saber de ese programa (dónde vale, cómo se recarga). */
  nota?: string
}

/** El nombre del servidor en todas las configuraciones (sus herramientas salen con él delante). */
export const NOMBRE_SERVIDOR = 'talos'

/** Lo que el apartado dice siempre: lo que estas configuraciones NO hacen (claves del diccionario). */
export const NO_CUBRE: readonly Clave[] = ['tuAgente.noCubre.encierro', 'tuAgente.noCubre.gasto', 'tuAgente.noCubre.conversacion', 'tuAgente.noCubre.proyecto']

/** La configuración no deja nada que no sea texto llano de una línea en una ruta o una variable. */
const RE_RARO = /[\u0000-\u001f\u007f]/

/** Lo que contesta la aplicación, comprobado campo a campo; null si algo no vale. */
export function leerConexion(x: unknown): Conexion | null {
  if (!x || typeof x !== 'object') return null
  const o = x as Record<string, unknown>
  const texto = (v: unknown): v is string => typeof v === 'string' && v.length > 0 && v.length <= 4096 && !RE_RARO.test(v)
  if (!texto(o.orden) || !o.orden.startsWith('/') || !texto(o.proyecto) || !o.proyecto.startsWith('/')) return null
  if (!Array.isArray(o.args) || o.args.length > 32 || !o.args.every(texto)) return null
  if (!o.env || typeof o.env !== 'object' || Array.isArray(o.env)) return null
  const env = Object.entries(o.env as Record<string, unknown>)
  if (env.length > 16 || !env.every(([k, v]) => /^[A-Z_][A-Z0-9_]{0,63}$/.test(k) && texto(v))) return null
  return { orden: o.orden, args: [...(o.args as string[])], env: Object.fromEntries(env) as Record<string, string>, proyecto: o.proyecto }
}

/** Una palabra para `sh`: entre comillas simples si hace falta (una comilla simple dentro, `'\''`). */
export function paraTerminal(s: string): string {
  return /^[A-Za-z0-9_./=:@%+,-]+$/.test(s) ? s : `'${s.replace(/'/g, `'\\''`)}'`
}

/** Una cadena de TOML básica (entre comillas dobles), con sus escapes. */
function tomlTexto(s: string): string {
  return `"${s.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`
}

/**
 * Una cadena (o lista de cadenas) de YAML entre comillas dobles: su forma JSON, con `\uXXXX` en lo que YAML no admite tal cual
 * (C1, NEL, los separadores de línea de Unicode y el BOM): si no, un lector de YAML lo cambia por un espacio o no carga el fichero (H10).
 */
function yamlTexto(v: string | string[]): string {
  return JSON.stringify(v).replace(/[\u0080-\u009f\u2028\u2029\ufeff]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`)
}

/** La entrada `mcpServers.talos` que usan Claude Code, Claude Desktop y Grok Build. */
function jsonMcp(c: Conexion, extra: Record<string, unknown> = {}): string {
  const servidor = { ...extra, command: c.orden, args: c.args, ...(Object.keys(c.env).length > 0 ? { env: c.env } : {}) }
  return JSON.stringify({ mcpServers: { [NOMBRE_SERVIDOR]: servidor } }, null, 2)
}

/** Los bloques para copiar, en el orden en que se enseñan. */
export function bloquesParaTuAgente(c: Conexion): Bloque[] {
  const orden = [c.orden, ...c.args].map(paraTerminal).join(' ')
  const envTerminal = Object.entries(c.env).map(([k, v]) => `--env ${paraTerminal(`${k}=${v}`)}`)
  const yamlEnv = Object.entries(c.env).map(([k, v]) => `      ${k}: ${yamlTexto(v)}`)
  const tomlEnv = Object.entries(c.env).map(([k, v]) => `${k} = ${tomlTexto(v)}`)
  return [
    {
      id: 'claude-code', programa: 'Claude Code', formato: 'orden',
      donde: t('tuAgente.claudeCode.donde'),
      // `--env` justo antes del nombre se lee como otro par: va otra opción entre medias (lo dice su documentación).
      texto: ['claude mcp add', ...envTerminal, '--transport stdio', NOMBRE_SERVIDOR, '--', orden].join(' '),
      fuente: 'https://code.claude.com/docs/en/mcp',
      nota: t('tuAgente.claudeCode.nota'),
    },
    {
      id: 'claude-desktop', programa: 'Claude Desktop', formato: 'json',
      donde: t('tuAgente.claudeDesktop.donde'),
      texto: jsonMcp(c),
      fuente: 'https://modelcontextprotocol.io/docs/develop/connect-local-servers',
      nota: t('tuAgente.claudeDesktop.nota'),
    },
    {
      id: 'codex', programa: 'Codex', formato: 'toml',
      donde: t('tuAgente.codex.donde', { orden: `codex mcp add ${NOMBRE_SERVIDOR}${envTerminal.map((e) => ` ${e}`).join('')} -- ${orden}` }),
      texto: [`[mcp_servers.${NOMBRE_SERVIDOR}]`, `command = ${tomlTexto(c.orden)}`, `args = [${c.args.map(tomlTexto).join(', ')}]`, ...(tomlEnv.length > 0 ? ['', `[mcp_servers.${NOMBRE_SERVIDOR}.env]`, ...tomlEnv] : [])].join('\n'),
      fuente: 'https://learn.chatgpt.com/docs/extend/mcp?surface=cli',
      nota: t('tuAgente.codex.nota'),
    },
    {
      id: 'hermes', programa: 'Hermes Agent', formato: 'yaml',
      donde: t('tuAgente.hermes.donde'),
      texto: ['mcp_servers:', `  ${NOMBRE_SERVIDOR}:`, `    command: ${yamlTexto(c.orden)}`, `    args: ${yamlTexto(c.args)}`, ...(yamlEnv.length > 0 ? ['    env:', ...yamlEnv] : [])].join('\n'),
      fuente: 'https://hermesagent.com/docs/user-guide/features/mcp',
      nota: t('tuAgente.hermes.nota'),
    },
    {
      // Cursor se llama Grok Build desde el 30-11-2026 y sigue leyendo `.cursor/mcp.json`: el id y la ruta se quedan.
      id: 'cursor', programa: 'Grok Build', formato: 'json',
      donde: t('tuAgente.cursor.donde'),
      texto: jsonMcp(c, { type: 'stdio' }),
      fuente: 'https://docs.grok.com/build/agents-window/mcp',
      nota: t('tuAgente.cursor.nota'),
    },
    {
      id: 'generico', programa: t('tuAgente.generico.programa'), formato: 'orden',
      donde: t(Object.keys(c.env).length > 0 ? 'tuAgente.generico.dondeEnv' : 'tuAgente.generico.donde', { nombre: NOMBRE_SERVIDOR }),
      texto: [...Object.entries(c.env).map(([k, v]) => `${k}=${paraTerminal(v)}`), orden].join(' '),
      fuente: 'https://modelcontextprotocol.io/docs/develop/connect-local-servers',
    },
  ]
}
