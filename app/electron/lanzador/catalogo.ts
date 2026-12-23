// El catálogo de §6: lo que un perfil puede marcar. Lo arma el lanzador leyendo (sin cargar nada) la habilidad de
// TALOS, y las skills, reglas, `CLAUDE.md` y hooks de la carpeta personal (`~/.claude/`) y del proyecto (`.claude/`).
// A la página solo van nombre, origen y una línea; las rutas y el contenido se quedan aquí.

import { createHash } from 'node:crypto'
import { closeSync, constants, fstatSync, openSync, readdirSync, readFileSync, readlinkSync, realpathSync } from 'node:fs'
import { join, sep } from 'node:path'
import { FUNCIONES } from './validar.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export type Origen = 'TALOS' | 'usuario' | 'proyecto'

export interface Elemento {
  id: string
  nombre: string
  origen: Origen
  linea: string
}

export interface SkillInterna extends Elemento {
  carpeta: string
  /** Dentro de qué carpetas tiene que quedar, enlaces resueltos, lo que se lea de ella (H6). */
  raices: string[]
}
export interface ReglaInterna extends Elemento {
  ruta: string
  raices: string[]
}
export interface HookInterno extends Elemento {
  evento: string
  matcher: string | null
  hook: Record<string, unknown>
}

export interface CatalogoInterno {
  skills: SkillInterna[]
  instrucciones_fijas: ReglaInterna[]
  hooks: HookInterno[]
  /** Lo que está pero no se ofrece porque gastaría sin que el tope lo pare: id → por qué (para decirlo si se pide). */
  rechazados: Map<string, string>
}

export interface CatalogoPagina {
  funciones: string[]
  instrucciones_fijas: Elemento[]
  skills: Elemento[]
  hooks: Elemento[]
  mcp: (Elemento & { siempre: boolean })[]
}

const MAX_FICHERO = 1024 * 1024
const MAX_ENTRADAS = 500

/** Lo que no se lee nunca, aunque un enlace lleve ahí: el proceso (su entorno) y los aparatos del sistema (H6). */
const PROHIBIDAS = ['/proc', '/sys', '/dev']
const dentro = (ruta: string, raiz: string) => ruta === raiz || ruta.startsWith(raiz.endsWith(sep) ? raiz : raiz + sep)

/**
 * Lee un fichero del catálogo (H6): su ruta real, con los enlaces resueltos, tiene que quedar dentro de cada una de `raices` (también
 * resueltas) y nunca en /proc, /sys o /dev; se abre esa ruta sin seguir un último enlace ni esperar a un FIFO, se comprueba que lo
 * abierto es eso mismo, y tiene que ser un fichero normal de hasta 1 MiB. null si no.
 */
export function leerDentro(ruta: string, raices: string[]): string | null {
  let fd: number | null = null
  try {
    const real = realpathSync(ruta)
    if (PROHIBIDAS.some((p) => dentro(real, p))) return null
    if (!raices.every((r) => dentro(real, realpathSync(r)))) return null
    fd = openSync(real, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
    if (readlinkSync(`/proc/self/fd/${fd}`) !== real) return null
    const st = fstatSync(fd)
    if (!st.isFile() || st.size > MAX_FICHERO) return null
    return readFileSync(fd, 'utf8')
  } catch {
    return null
  } finally {
    if (fd !== null) closeSync(fd)
  }
}
const leer = leerDentro

function carpetas(ruta: string): string[] {
  try {
    return readdirSync(ruta).filter((n) => !n.startsWith('.')).sort().slice(0, MAX_ENTRADAS)
  } catch {
    return []
  }
}

const unaLinea = (s: string) => s.replace(/\s+/g, ' ').trim().slice(0, 200)

const subagente = (): string => tr('resto.skill.subagente')

/**
 * Por qué una skill no se puede dar a un agente, o null si se puede (`medido.ts`, 7): su cabecera abre un subagente
 * (`context` que no sea `inline`) o trae `hooks`. Claude Code lee la cabecera con un lector de YAML que admite muchas formas de
 * escribir lo mismo (comillas, sangrías, `{…}`, `<<`, escapes), y con otro más suelto si el primero falla; en vez de imitarlos,
 * aquí solo pasan cabeceras escritas a la llana: `clave: valor` desde la primera columna, y debajo lo que cuelgue de ella. Lo
 * demás se rechaza y se dice. La cabecera se mira hasta el primer `---` solo en su línea, o entera si no lo hay.
 */
export function problemaDeSkill(texto: string): string | null {
  const lineas = texto.replace(/^\uFEFF/, '').trimStart().split(/\r?\n/)
  if (!lineas[0]!.startsWith('---')) return null
  const rara = (l: string) => tr('resto.skill.rara', { linea: unaLinea(l).slice(0, 60) })
  if (lineas[0]!.trimEnd() !== '---') return rara(lineas[0]!)
  let hayClave = false
  for (const l of lineas.slice(1)) {
    if (l.trimEnd() === '---') return null
    if (l.trim() === '' || l.startsWith('#')) continue
    // Otros saltos de línea (retorno suelto, NEL, separadores de Unicode): aquí sería una línea y para un lector de YAML, dos.
    if (/[\r\u0085\u2028\u2029]/.test(l)) return rara(l)
    if (/^\s*(-\s+)?["']?hooks["']?\s*:/i.test(l)) return tr('resto.skill.hooks', { porque: subagente() })
    const contexto = /^\s*(?:-\s+)?["']?context["']?\s*:(.*)$/i.exec(l)
    if (contexto && !(l.startsWith('context:') && contexto[1]!.trim() === 'inline')) return tr('resto.skill.abre', { linea: unaLinea(l).slice(0, 60), porque: subagente() })
    if (/^\p{L}[\p{L}\p{N}_.-]*:(\s|$)/u.test(l)) hayClave = true
    else if (!hayClave || !/^(\s|- )/.test(l)) return rara(l)
  }
  return tr('resto.skill.noAcaba')
}

/** Por qué un hook no se puede ofrecer, o null: solo los que corren una orden o llaman a una dirección (`medido.ts`, 1 y 3). */
function problemaDeHook(h: Record<string, unknown>): string | null {
  if (h.type !== 'command' && h.type !== 'http') return tr('resto.hook.tipo', { tipo: unaLinea(String(h.type)).slice(0, 40), porque: subagente() })
  if (h.asyncRewake !== undefined && h.asyncRewake !== false) return tr('resto.hook.despierta')
  return null
}

/** `name` y `description` de la cabecera YAML de un SKILL.md (solo claves de una línea; lo demás no hace falta). */
function cabecera(texto: string): { name: string | null; description: string | null } {
  const m = /^---\r?\n([\s\S]*?)\r?\n---/.exec(texto)
  const r = { name: null as string | null, description: null as string | null }
  if (!m) return r
  for (const l of m[1]!.split(/\r?\n/)) {
    const k = /^(name|description):\s*(.*)$/.exec(l)
    if (k) r[k[1] as 'name' | 'description'] = k[2]!.replace(/^["']|["']$/g, '').trim()
  }
  return r
}

/** Primera línea con algo: el título sin «#», o el primer texto. */
function primeraLinea(texto: string): string {
  const cuerpo = texto.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '')
  for (const l of cuerpo.split(/\r?\n/)) {
    const t = l.replace(/^#+\s*/, '').trim()
    if (t !== '') return unaLinea(t)
  }
  return ''
}

/** `limite`: la carpeta de la que no puede salir nada (el proyecto); además, cada skill no sale de su carpeta. */
function skillsDe(carpeta: string, origen: Origen, rechazados: Map<string, string>, limite: string[]): SkillInterna[] {
  const r: SkillInterna[] = []
  for (const n of carpetas(carpeta)) {
    const dir = join(carpeta, n)
    const raices = [...limite, dir]
    const texto = leer(join(dir, 'SKILL.md'), raices)
    if (texto === null) continue
    const problema = problemaDeSkill(texto)
    if (problema) {
      rechazados.set(`${origen}:${n}`, problema)
      continue
    }
    const c = cabecera(texto)
    r.push({ id: `${origen}:${n}`, nombre: n, origen, linea: unaLinea(c.description ?? primeraLinea(texto)), carpeta: dir, raices })
  }
  return r
}

function reglasDe(raiz: string, origen: Origen, limite: string[]): ReglaInterna[] {
  const r: ReglaInterna[] = []
  const claude = leer(join(raiz, 'CLAUDE.md'), limite)
  if (claude !== null) r.push({ id: `${origen}:CLAUDE.md`, nombre: 'CLAUDE.md', origen, linea: primeraLinea(claude), ruta: join(raiz, 'CLAUDE.md'), raices: limite })
  const reglas = join(raiz, 'rules')
  for (const n of carpetas(reglas)) {
    if (!n.endsWith('.md')) continue
    const texto = leer(join(reglas, n), limite)
    if (texto === null) continue
    r.push({ id: `${origen}:regla:${n}`, nombre: n, origen, linea: primeraLinea(texto), ruta: join(reglas, n), raices: limite })
  }
  return r
}

function hooksDe(ajustes: string, origen: Origen, rechazados: Map<string, string>, limite: string[]): HookInterno[] {
  const texto = leer(ajustes, limite)
  if (texto === null) return []
  let j: unknown
  try {
    j = JSON.parse(texto)
  } catch {
    return []
  }
  const hooks = (j as { hooks?: unknown })?.hooks
  if (!hooks || typeof hooks !== 'object' || Array.isArray(hooks)) return []
  const r: HookInterno[] = []
  for (const [evento, grupos] of Object.entries(hooks as Record<string, unknown>)) {
    if (!Array.isArray(grupos)) continue
    for (const g of grupos) {
      const matcher = typeof g?.matcher === 'string' && g.matcher !== '' ? (g.matcher as string) : null
      if (!Array.isArray(g?.hooks)) continue
      for (const h of g.hooks as unknown[]) {
        if (!h || typeof h !== 'object' || Array.isArray(h)) continue
        const hook = h as Record<string, unknown>
        const huella = createHash('sha256').update(JSON.stringify([origen, evento, matcher, hook])).digest('hex').slice(0, 12)
        const problema = problemaDeHook(hook)
        if (problema) {
          rechazados.set(`${origen}:hook:${huella}`, problema)
          continue
        }
        const que = typeof hook.command === 'string' ? hook.command : typeof hook.url === 'string' ? hook.url : String(hook.type ?? '')
        r.push({ id: `${origen}:hook:${huella}`, nombre: `${evento}${matcher ? ` (${matcher})` : ''}`, origen, linea: unaLinea(`${evento}${matcher ? ` (${matcher})` : ''}: ${que}`), evento, matcher, hook })
        if (r.length >= MAX_ENTRADAS) return r
      }
    }
  }
  return r
}

/** Lee el catálogo ahora (cada vez: si la persona añade una skill, aparece sin reiniciar). */
export function leerCatalogo(f: { home: string; proyecto: string | null; habilidadTalos: string | null }): CatalogoInterno {
  const skills: SkillInterna[] = []
  const rechazados = new Map<string, string>()
  if (f.habilidadTalos) {
    const texto = leer(f.habilidadTalos, [])
    const problema = texto === null ? null : problemaDeSkill(texto)
    if (problema) rechazados.set('talos:talos', problema)
    else if (texto !== null) {
      const c = cabecera(texto)
      skills.push({ id: 'talos:talos', nombre: c.name ?? 'talos', origen: 'TALOS', linea: unaLinea(c.description ?? primeraLinea(texto)), carpeta: join(f.habilidadTalos, '..'), raices: [] })
    }
  }
  // Lo de la persona es suyo (sus enlaces valen, salvo a /proc, /sys o /dev); lo del proyecto no sale del proyecto (H6).
  const usuario = join(f.home, '.claude')
  skills.push(...skillsDe(join(usuario, 'skills'), 'usuario', rechazados, []))
  const instrucciones = reglasDe(usuario, 'usuario', [])
  const hooks = hooksDe(join(usuario, 'settings.json'), 'usuario', rechazados, [])
  if (f.proyecto) {
    const p = join(f.proyecto, '.claude')
    const limite = [f.proyecto]
    skills.push(...skillsDe(join(p, 'skills'), 'proyecto', rechazados, limite))
    instrucciones.push(...reglasDe(f.proyecto, 'proyecto', limite).filter((x) => x.id === 'proyecto:CLAUDE.md'))
    instrucciones.push(...reglasDe(p, 'proyecto', limite).filter((x) => x.id !== 'proyecto:CLAUDE.md'))
    hooks.push(...hooksDe(join(p, 'settings.json'), 'proyecto', rechazados, limite))
  }
  return { skills, instrucciones_fijas: instrucciones, hooks, rechazados }
}

const publico = ({ id, nombre, origen, linea }: Elemento): Elemento => ({ id, nombre, origen, linea })

export function catalogoParaPagina(c: CatalogoInterno): CatalogoPagina {
  return {
    funciones: [...FUNCIONES],
    instrucciones_fijas: c.instrucciones_fijas.map(publico),
    skills: c.skills.map(publico),
    hooks: c.hooks.map(publico),
    mcp: [{ id: 'talos', nombre: 'talos', origen: 'TALOS', linea: 'Las órdenes de TALOS (se_imprime, medir, encaja, simula, aguanta) sobre el proyecto abierto.', siempre: true }],
  }
}
