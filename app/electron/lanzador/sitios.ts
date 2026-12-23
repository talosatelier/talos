// Lo que deja Claude Code al trabajar encerrado (`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`, que se queda: sin ella el agente podría
// gastar fuera de la cuenta) y cómo se quita sin tocar nada de nadie.
//
// Para tapar una ruta en la caja de una orden, esa ruta tiene que existir: donde falta, `claude` pone un fichero de 0 bytes o
// una carpeta vacía, en el proyecto, en su `.git`, en la carpeta personal y en la temporal. No los quita al salir, y no hay
// opción que lo evite (`medido.ts`, 11). Las listas son lo medido: un nombre que no esté en ellas no se toca nunca.
// Se quitan cuando no queda nadie en el sitio, no antes: sin ellos, o al borrarlos, una orden en marcha se queda sin tapa (12).
//
// Todo esto toca el disco del proyecto: corre en un proceso aparte (`aparte.ts`), no en el de la aplicación.

import { randomBytes } from 'node:crypto'
import {
  closeSync, constants, existsSync, fchmodSync, fchownSync, fstatSync, fsyncSync, lstatSync, openSync, readdirSync, readFileSync, realpathSync, renameSync, rmdirSync, statSync, unlinkSync,
  writeFileSync, type BigIntStats,
} from 'node:fs'
import { basename, dirname, join, relative, resolve } from 'node:path'
import { t as tr } from '../../src/idioma/idioma.ts'

/** `repo`: la carpeta del repositorio cuando no es el proyecto (una subcarpeta, un `worktree`). `arbol`: el `.git` propio de un `worktree`. */
export type Clase = 'proyecto' | 'repo' | 'git' | 'arbol' | 'casa' | 'temporal'
export interface Raiz { clase: Clase; dir: string }
export const clave = (r: Raiz): string => `${r.clase}:${r.dir}`

const ENTORNOS = ['.env', '.env.local', ...['development', 'test', 'production'].flatMap((x) => [`.env.${x}`, `.env.${x}.local`])]
/** Los ficheros de 0 bytes que pone al arrancar, antes de su primera línea. */
const FICHEROS: Record<Clase, readonly string[]> = {
  proyecto: ['bunfig.toml', 'package.json', '.npmrc', '.yarnrc', '.yarnrc.yml', '.gitmodules', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', ...ENTORNOS],
  repo: [],
  git: ['config.worktree', 'objects/info/alternates'],
  arbol: ['config.worktree'],
  casa: ['.bash_aliases', '.bash_profile', '.bashrc', '.bunfig.toml', '.gitconfig', '.netrc', '.npmrc', '.profile', '.yarnrc', '.yarnrc.yml', '.zshrc'],
  temporal: ['inline-comments-buffer.jsonl'],
}
const MARCA = '.claude-sandbox-noreplace'
/** Las carpetas vacías, de dentro afuera. */
const CARPETAS: Record<Clase, readonly string[]> = {
  proyecto: ['.claude/.cc-writes', '.claude/agents', '.claude/commands', '.claude', 'node_modules/.bin', 'node_modules'],
  repo: ['.claude/.cc-writes', '.claude'],
  git: [
    'NOTES_MERGE_WORKTREE', 'glab-cli', `lfs/tmp/${MARCA}`, 'lfs/tmp', `lfs/${MARCA}`, 'lfs', 'modules', `objects/info/${MARCA}`, `objects/info/commit-graphs/${MARCA}`,
    'objects/info/commit-graphs', 'remotes', 'worktrees', `info/${MARCA}`, 'info',
  ],
  arbol: ['NOTES_MERGE_WORKTREE', 'glab-cli'],
  casa: ['.config/anthropic', '.config/gh', '.config/git', '.config/glab-cli', '.config/pip', '.config', '.pip', 'bin'],
  temporal: [`cc-daemon-${process.getuid?.() ?? 0}`],
}
/** De esas, las que no pone al arrancar sino con la primera orden, y que nadie más llamaría así. */
const TARDIAS: ReadonlySet<string> = new Set(['.claude/.cc-writes', ...CARPETAS.temporal])
/**
 * Lo que además tapa mientras corre una orden. Lo pone y lo quita en cada una; si lo matan a mitad, se queda: ficheros de 0
 * bytes y solo lectura (0444), también con nombres de carpeta (`scripts`, `.ssh`). Un `.git/config.lock` no deja escribir la
 * configuración del repositorio.
 */
const DE_UNA_ORDEN: Record<Clase, readonly string[]> = {
  proyecto: ['.bash_profile', '.bashrc', '.gitconfig', '.github', '.idea', '.mcp.json', '.profile', '.ripgreprc', '.vscode', '.zprofile', '.zshrc', 'scripts'],
  repo: [],
  git: ['commondir', 'config.lock', 'config.worktree.lock'],
  arbol: ['config.lock', 'config.worktree.lock'],
  casa: ['.bash_login', '.bash_logout', '.mcp.json', '.ssh', '.zlogin', '.zlogout', '.zprofile', '.zshenv', 'actions-runner', 'runners'],
  temporal: [],
}
/**
 * Los dos que escribe con contenido, byte a byte (`medido.ts`, 11): se quitan solo si dicen exactamente esto y nadie los ha
 * tocado. `commondir` sale al arrancar, en el `.git` de verdad (el de un `worktree` es otro, y de él no se mira); `ignore`, con la
 * primera orden, cuando lo del arranque ya está apuntado.
 */
const CON_CONTENIDO: Record<Clase, Readonly<Record<string, { dice: string; alArrancar: boolean }>>> = {
  proyecto: {}, repo: {}, arbol: {}, temporal: {},
  git: { commondir: { dice: '.', alArrancar: true } },
  casa: { '.config/git/ignore': { dice: '**/.claude/.cc-writes/\n', alArrancar: false } },
}
export const llevaContenido = (c: Clase, n: string): boolean => n in CON_CONTENIDO[c]
const CABECERA = '# claude-code scrub-mode stubs'

const nombresDe = (c: Clase): string[] => {
  const raiz = c === 'repo' ? 'proyecto' : c
  return [...new Set([...FICHEROS[c], ...CARPETAS[c], ...DE_UNA_ORDEN[raiz], ...(c === 'repo' ? FICHEROS.proyecto : []), ...Object.keys(CON_CONTENIDO[c])])]
}

/** Lo que se ve de un nombre, sin seguir enlaces. Las horas, en nanosegundos (texto: no caben en un número de JSON). */
export interface Visto {
  tipo: 'fichero' | 'carpeta' | 'otro'
  /** Qué objeto del disco es (y, si es un fichero, que nadie lo ha tocado desde entonces). */
  huella: string
  vacio: boolean
  /** Uno de los dos con contenido, y lleva justo lo que escribe `claude`. */
  deClaude: boolean
  /** Un fichero recién hecho: nadie lo ha escrito, renombrado, enlazado ni cambiado de permisos desde que nació. */
  intacto: boolean
  soloLectura: boolean
  /** Cuándo nació, en ms (0 si el disco no lo dice). */
  nacio: number
}
export interface RaizVista extends Raiz {
  nombres: Record<string, Visto>
  /** Nombres que llevan por un enlace a algo que no existe: `claude` lo crearía al otro lado. */
  alOtroLado: string[]
  /** Los bloques de `claude` que tiene `info/exclude`, y si existe. null: no es un `.git`, o no es un fichero normal que se deje leer (un enlace, una tubería). */
  exclude: { hay: boolean; bloques: string[] } | null
}

const lst = (r: string): BigIntStats | null => {
  try {
    return lstatSync(r, { bigint: true })
  } catch {
    return null
  }
}

/**
 * Lo que dice un fichero normal, y cómo estaba al leerlo. null: no es eso, o no se deja leer. Nunca espera: abrir o leer una
 * tubería sin nadie al otro lado no acaba. `seguir`: vale un enlace a un fichero normal.
 */
function leerNormal(ruta: string, seguir = false): { datos: Buffer; s: BigIntStats } | null {
  let fd: number | null = null
  try {
    if (!(seguir ? statSync(ruta) : lstatSync(ruta)).isFile()) return null
    fd = openSync(ruta, constants.O_RDONLY | constants.O_NONBLOCK | (seguir ? 0 : constants.O_NOFOLLOW))
    const s = fstatSync(fd, { bigint: true })
    return s.isFile() ? { s, datos: readFileSync(fd) } : null
  } catch {
    return null
  } finally {
    if (fd !== null) closeSync(fd)
  }
}

/** ¿Pasa `rel` por algún enlace (sin contar el último tramo)? */
function pasaPorEnlace(dir: string, rel: string): boolean {
  for (let p = dirname(rel); p !== '.'; p = dirname(p)) if (lst(join(dir, p))?.isSymbolicLink()) return true
  return false
}

/** Entre que `claude` crea un fichero con contenido y acaba de escribirlo (medido: 0 ms, con el reloj del disco a saltos de 4). */
const ESCRIBIRLO_NS = 100_000_000n

function ver(clase: Clase, dir: string, rel: string): Visto | null {
  if (pasaPorEnlace(dir, rel)) return null
  const ruta = join(dir, rel)
  const s = lst(ruta)
  if (!s) return null
  const tipo = s.isFile() ? 'fichero' : s.isDirectory() ? 'carpeta' : 'otro'
  let vacio = tipo === 'fichero' && s.size === 0n
  if (tipo === 'carpeta') try { vacio = readdirSync(ruta).length === 0 } catch { vacio = false }
  const dice = CON_CONTENIDO[clase][rel]?.dice
  const deClaude = dice !== undefined && tipo === 'fichero' && s.size === BigInt(dice.length) && leerNormal(ruta)?.datos.toString('latin1') === dice
  const nace = s.birthtimeNs
  const objeto = `${s.dev}:${s.ino}:${s.birthtimeNs}`
  return {
    tipo, vacio, deClaude, huella: tipo === 'fichero' ? `${objeto}:${s.ctimeNs}` : objeto,
    intacto: nace > 0n && (deClaude ? s.mtimeNs - nace <= ESCRIBIRLO_NS && s.ctimeNs - nace <= ESCRIBIRLO_NS : nace === s.mtimeNs && s.mtimeNs === s.ctimeNs),
    soloLectura: (s.mode & 0o777n) === 0o444n, nacio: Number(s.birthtimeNs / 1_000_000n),
  }
}

const rutaExclude = (dir: string) => join(dir, 'info', 'exclude')
const LINEAS = FICHEROS.proyecto.map((n) => `/${n}`)

/** Los bloques que `claude` ha añadido a un `exclude`: [principio, fin). Cada línea, un nombre de su lista, siempre en el mismo orden. */
function bloquesDe(texto: string): [number, number][] {
  const r: [number, number][] = []
  for (let i = texto.indexOf(`\n${CABECERA}\n`); i >= 0; i = texto.indexOf(`\n${CABECERA}\n`, i + 1)) {
    let fin = i + CABECERA.length + 2
    for (let va = -1; ;) {
      const salto = texto.indexOf('\n', fin)
      const cual = salto < 0 ? -1 : LINEAS.indexOf(texto.slice(fin, salto))
      if (cual <= va) break
      va = cual
      fin = salto + 1
    }
    r.push([i, fin])
  }
  return r
}

/** El bloque que `claude` va a añadir: los nombres que faltan en el proyecto o están vacíos (medido, 11). Ninguno: cadena vacía. */
export function bloqueQuePondra(vistas: RaizVista[]): string {
  const p = vistas.find((v) => v.clase === 'proyecto')
  const pone = FICHEROS.proyecto.filter((n) => p && (!p.nombres[n] || p.nombres[n].vacio || p.alOtroLado.includes(n)))
  return pone.length === 0 ? '' : `\n${CABECERA}\n${pone.map((n) => `/${n}\n`).join('')}`
}

function verExclude(dir: string): RaizVista['exclude'] {
  if (lst(join(dir, 'info'))?.isSymbolicLink()) return null
  if (!lst(rutaExclude(dir))) return { hay: false, bloques: [] }
  const texto = leerNormal(rutaExclude(dir))?.datos.toString('latin1')
  return texto === undefined ? null : { hay: true, bloques: bloquesDe(texto).map(([i, fin]) => texto.slice(i, fin)) }
}

export function verRaiz(r: Raiz): RaizVista {
  const nombres: Record<string, Visto> = {}
  const alOtroLado: string[] = []
  for (const n of nombresDe(r.clase)) {
    const v = ver(r.clase, r.dir, n)
    if (v) nombres[n] = v
    // Un enlace (o un nombre detrás de uno) a algo que no está.
    if ((v?.tipo === 'otro' || (!v && pasaPorEnlace(r.dir, n))) && !existsSync(join(r.dir, n))) alOtroLado.push(n)
  }
  return { ...r, nombres, alOtroLado, exclude: r.clase === 'git' ? verExclude(r.dir) : null }
}

const real = (r: string): string | null => {
  try {
    return realpathSync(r)
  } catch {
    return null
  }
}
const primeraLinea = (r: string): string | null => leerNormal(r, true)?.datos.subarray(0, 8192).toString('utf8').split('\n')[0]!.trim() ?? null

/** El `.git` que vale para el proyecto (el suyo o el de arriba), como lo busca git. Un `.git` que es un enlace no se sigue. */
function gitDe(proyecto: string): Raiz[] {
  for (let d = proyecto; ; d = dirname(d)) {
    const g = join(d, '.git')
    const s = lst(g)
    if (s?.isSymbolicLink()) return []
    const repo = (dir: string): Raiz[] => (dir === proyecto ? [] : [{ clase: 'repo', dir }])
    if (s?.isDirectory()) return [{ clase: 'git', dir: g }, ...repo(d)]
    if (s?.isFile()) {
      const suyo = real(resolve(d, /^gitdir: (.+)$/.exec(primeraLinea(g) ?? '')?.[1] ?? '/no/hay'))
      if (!suyo) return []
      const comun = primeraLinea(join(suyo, 'commondir'))
      const dir = comun === null ? suyo : real(resolve(suyo, comun))
      if (!dir) return []
      return [...(dir === suyo ? [] : [{ clase: 'arbol' as const, dir: suyo }]), { clase: 'git', dir }, ...repo(d), ...(basename(dir) === '.git' && dirname(dir) !== d ? repo(dirname(dir)) : [])]
    }
    if (dirname(d) === d) return []
  }
}

/** Todos los sitios donde un agente de este proyecto puede dejar algo, como están ahora. null: el proyecto ya no está. */
export function mirarSitios(f: { proyecto: string | null; casa: string | null; temporal: string }): RaizVista[] | null {
  if (f.proyecto !== null) try { if (!statSync(f.proyecto).isDirectory()) return null } catch { return null }
  const casa = f.casa === null ? null : real(f.casa)
  const temporal = real(f.temporal)
  return [
    ...(f.proyecto === null ? [] : [{ clase: 'proyecto' as const, dir: f.proyecto }, ...gitDe(f.proyecto)]),
    ...(casa === null ? [] : [{ clase: 'casa' as const, dir: casa }]),
    ...(temporal === null ? [] : [{ clase: 'temporal' as const, dir: temporal }]),
  ].map(verRaiz)
}

/** Lo apuntado de un sitio antes de arrancar a nadie en él. */
export interface Sitio extends Raiz {
  /** Lo de la lista que ya estaba: no se toca, mida lo que mida. */
  habia: string[]
  alOtroLado: string[]
  exclude: RaizVista['exclude']
  /** Lo que puso `claude` al arrancar, por su huella: si ha cambiado, ya no es de nadie que se sepa. */
  nuestros: Record<string, string>
  /** Los bloques de `info/exclude` que son de un agente, tal como los escribió: lo que venga detrás es de la persona. */
  bloques: string[]
  /** De cada agente del que no se pudo apuntar lo que puso, entre qué horas lo puso. */
  aMedias: Plazo[]
}
/** Desde que se va a arrancar un agente hasta que dice su primera línea (ms): lo que pone al arrancar nace ahí. */
export type Plazo = [desde: number, hasta: number]

/** Lo que tarda `claude` en ponerlo todo, por arriba (medido: 50 ms), y lo que el reloj del disco puede ir por detrás. */
export const VENTANA_MS = 10_000
const MARGEN_MS = 50
export const nacioEn = (v: Visto, [desde, hasta]: Plazo): boolean => v.nacio >= desde - MARGEN_MS && v.nacio <= hasta

/**
 * Quita de un sitio lo que pusieron los agentes que ya se han ido. Solo lo que no estaba, de la lista, de 0 bytes (o carpeta
 * vacía, o uno de los dos con contenido y justo con el suyo) y sin tocar por nadie; lo demás se deja, y lo que deja duda se devuelve para decirlo.
 */
export function limpiarSitio(s: Sitio): string[] {
  const dudas: string[] = []
  const habia = new Set(s.habia)
  const duda = (n: string, porque: string) => dudas.push(`${join(s.dir, n)} (${porque})`)
  const enVentana = (v: Visto) => v.intacto && s.aMedias.some((p) => nacioEn(v, p))
  /** Si no se deja quitar (permisos, disco de solo lectura), se queda y se dice. */
  const quitar = (n: string, como: (r: string) => void): boolean => {
    try {
      como(join(s.dir, n))
      return true
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code !== 'ENOENT') duda(n, tr('resto.sitio.noQuita', { codigo: String((e as NodeJS.ErrnoException).code) }))
      return false
    }
  }
  for (const n of nombresDe(s.clase)) {
    if (habia.has(n)) continue
    const v = ver(s.clase, s.dir, n)
    if (v?.tipo !== 'fichero') continue
    const suyo = FICHEROS[s.clase].includes(n)
    // No estaba, es un hueco (0444) y nadie lo ha tocado: solo los hace la caja.
    const deUnaOrden = v.soloLectura && v.intacto
    const con = CON_CONTENIDO[s.clase][n]
    if (con && !(v.vacio && deUnaOrden)) {
      if (!v.deClaude) duda(n, tr('resto.sitio.noJusto'))
      else if (s.nuestros[n] === v.huella || (con.alArrancar ? enVentana(v) : v.intacto)) quitar(n, unlinkSync)
      else duda(n, tr('resto.sitio.tocado'))
    } else if (!v.vacio) continue
    else if (s.nuestros[n] === v.huella || deUnaOrden || (suyo && enVentana(v))) quitar(n, unlinkSync)
    else if (suyo) duda(n, tr('resto.sitio.vacioTocado'))
  }
  /** Las quitadas, con cuándo nacieron: una que nació a la vez que la que tenía dentro es de quien hizo esa. */
  const quitadas = new Map<string, number>()
  const conLaDeDentro = (n: string, v: Visto) => [...quitadas].some(([q, nacio]) => q.startsWith(`${n}/`) && Math.abs(nacio - v.nacio) <= 1000)
  for (const n of CARPETAS[s.clase]) {
    if (habia.has(n)) continue
    const v = ver(s.clase, s.dir, n)
    if (v?.tipo !== 'carpeta' || !v.vacio) continue
    if (s.nuestros[n] !== v.huella && !TARDIAS.has(n) && !enVentana(v) && !conLaDeDentro(n, v)) duda(n, tr('resto.sitio.vaciaQuien'))
    else if (quitar(n, rmdirSync)) quitadas.set(n, v.nacio)
  }
  for (const n of s.alOtroLado) if (existsSync(join(s.dir, n))) duda(n, tr('resto.sitio.enlace'))
  if (s.clase === 'git') quitar('info/exclude', () => limpiarExclude(s, dudas))
  return dudas
}

/**
 * Quita de `info/exclude` los bloques que `claude` ha añadido desde entonces, y nada más: lo demás queda igual, byte a byte. El
 * original no se toca hasta que el nuevo está entero y se le pone encima; si entretanto ha cambiado, se vuelve a empezar.
 */
function limpiarExclude(s: Sitio, dudas: string[]): void {
  const ruta = rutaExclude(s.dir)
  const duda = (porque: string) => void dudas.push(`${ruta} (${porque})`)
  for (let vez = 0; vez < 5; vez++) {
    const ahora = verExclude(s.dir)
    if (s.exclude === null || ahora === null) {
      const alOtroLado = leerNormal(ruta, true)?.datos.toString('latin1')
      if (alOtroLado !== undefined ? bloquesDe(alOtroLado).length > 0 : s.exclude !== null) duda(tr('resto.sitio.raro'))
      return
    }
    const sobran = ahora.bloques.length - s.exclude.bloques.length
    if (sobran <= 0) return
    const leido = leerNormal(ruta)
    if (!leido) continue
    const texto = leido.datos.toString('latin1')
    const suyos = [...s.bloques].sort((a, b) => b.length - a.length)
    let queda = texto
    let deNadie = false
    for (const [i, fin] of bloquesDe(texto).slice(-sobran).reverse()) {
      // Justo lo que escribió un agente; si sigue con más nombres de la lista, esos los ha puesto la persona.
      const cual = suyos.findIndex((b) => texto.slice(i, fin).startsWith(b))
      if (cual < 0) deNadie = true
      else {
        const detras = queda.slice(i + suyos.splice(cual, 1)[0]!.length)
        // La última línea de la persona no tenía salto, y ha escrito otra detrás: que no se junten.
        queda = queda.slice(0, i) + (i > 0 && texto[i - 1] !== '\n' && detras !== '' && !detras.startsWith('\n') ? '\n' : '') + detras
      }
    }
    if (queda !== texto) {
      if (leido.s.nlink > 1n) return duda(tr('resto.sitio.duro'))
      if (!cambiar(ruta, leido.s, !s.exclude.hay && queda === '' ? null : queda)) continue
    }
    if (deNadie) duda(tr('resto.sitio.cambiadas'))
    return
  }
  duda(tr('resto.sitio.cambia'))
}

/**
 * Pone en `ruta` otro contenido (null: la quita), con sus permisos y su dueño, si sigue como se leyó (`era`); si no, false y nada cambia.
 * El nuevo se escribe al lado con un nombre que no puede tener nadie (`O_EXCL`: ni un fichero ni un enlace), y si algo falla, se retira.
 */
function cambiar(ruta: string, era: BigIntStats, contenido: string | null): boolean {
  const sigue = () => {
    const s = lst(ruta)
    return s !== null && s.dev === era.dev && s.ino === era.ino && s.size === era.size && s.mtimeNs === era.mtimeNs && s.ctimeNs === era.ctimeNs
  }
  if (contenido === null) {
    if (!sigue()) return false
    unlinkSync(ruta)
    return true
  }
  const tmp = `${ruta}.talos-${randomBytes(8).toString('hex')}`
  const fd = openSync(tmp, 'wx', 0o600)
  let puesto = false
  try {
    try {
      writeFileSync(fd, contenido, 'latin1')
      const s = fstatSync(fd, { bigint: true })
      if (s.uid !== era.uid || s.gid !== era.gid) fchownSync(fd, Number(era.uid), Number(era.gid))
      fchmodSync(fd, Number(era.mode & 0o7777n))
      fsyncSync(fd)
    } finally {
      closeSync(fd)
    }
    if (!sigue()) return false
    renameSync(tmp, ruta)
    puesto = true
    return true
  } finally {
    if (!puesto) unlinkSync(tmp)
  }
}

const ANDAMIO = [
  /^cc-socks$/, /^cc-daemon-\d+$/, /^claude-host-\d+$/, /^claude-empty-[^/]+$/, /^claude-\d+$/, /^claude-\d+\/(bash-edit-diff|plugin-tool-staging|fswatch-probe-[0-9a-f]+)$/,
  /^claude-\d+\/-[^/]*$/, /^claude-\d+\/-[^/]*\/[0-9a-f-]{36}$/, /^claude-\d+\/-[^/]*\/[0-9a-f-]{36}\/(started|tasks|scratchpad)$/,
]
const SUS_FICHEROS = [/^inline-comments-buffer\.jsonl$/, /^claude-\d+\/-[^/]*\/[0-9a-f-]{36}\/tasks\/[^/]+\.output$/]
const SUS_SOCKETS = /^(cc-socks\/)?[^/]+\.sock$/
/** Lo que escribe `claude` para sí con un byte: no se borra, pero no hay nada que decir. */
const SU_PRUEBA = /^claude-\d+\/fswatch-probe-[0-9a-f]+\/probe$/

/** `f`, o `null` si lo que mira o quita ya no está: se ha ido solo mientras se limpiaba, que es lo que se quería. */
function siSigue<T>(f: () => T): T | null {
  try { return f() } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ENOENT') return null
    throw e
  }
}

/** Quita la carpeta si está vacía; `false` si tiene algo, también si ha llegado justo ahora. */
function quitarVacia(d: string): boolean {
  if (siSigue(() => readdirSync(d))?.length) return false
  try { siSigue(() => rmdirSync(d)) } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ENOTEMPTY') return false
    throw e
  }
  return true
}

/**
 * La carpeta temporal de un agente que se ha ido: fuera lo de `claude` (vacío) y ella. Si queda algo con contenido (lo que dejó el
 * agente, la salida de una orden a medias), no se borra: se queda donde está y se dice.
 */
export function limpiarTemporal(dir: string): string[] {
  if (!/^talos-[0-9a-f]{12}$/.test(basename(dir)) || !lst(dir)?.isDirectory()) return []
  const quedan: string[] = []
  const recorrer = (d: string) => {
    for (const e of siSigue(() => readdirSync(d, { withFileTypes: true })) ?? []) {
      const ruta = join(d, e.name)
      const rel = relative(dir, ruta)
      if (e.isDirectory()) {
        if (ANDAMIO.some((x) => x.test(rel))) {
          const antes = quedan.length
          recorrer(ruta)
          if (!quitarVacia(ruta) && quedan.length === antes) quedan.push(rel) // ha llegado algo mientras se limpiaba
        } else quedan.push(rel)
      } else if (e.isSocket() ? SUS_SOCKETS.test(rel) : e.isFile() && SUS_FICHEROS.some((x) => x.test(rel)) && (lst(ruta)?.size ?? 0n) === 0n) siSigue(() => unlinkSync(ruta))
      else quedan.push(rel)
    }
  }
  recorrer(dir)
  if (quitarVacia(dir)) return []
  return quedan.some((x) => !SU_PRUEBA.test(x)) ? [tr('resto.sitio.temporal', { ruta: dir })] : []
}
