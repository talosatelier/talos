// Permisos dentro del motor (AGENTES.md §2.3, MOTOR.md §4). Sin preguntar: leer dentro del proyecto y del estado, y las órdenes
// de TALOS por MCP. Preguntando: escribir o cambiar dentro del proyecto, y toda orden de terminal. Negado sin preguntar: leer o
// escribir fuera del proyecto y del estado, escribir en el estado, lo que otro programa ejecutaría después (`.git`, `.claude`…),
// y en «estricto» escribir y la terminal. Las rutas se miran por su ruta real: un enlace que salga fuera se niega igual.
// «Recordar» vale para esa herramienta y ese motor; no para una orden que nombra a `claude` o a la carpeta de estado, ni para
// una entrada que no se puede enseñar entera. Sin efectos salvo leer el disco para resolver rutas.

import { accessSync, constants as K, lstatSync, readdirSync, readFileSync, readlinkSync, realpathSync } from 'node:fs'
import { homedir } from 'node:os'
import { basename, dirname, isAbsolute, join, normalize, relative, resolve, sep } from 'node:path'

export interface Raices {
  /** Rutas reales. */
  proyecto: string
  estado: string | null
}

export const dentroDe = (real: string, raiz: string): boolean => real === raiz || real.startsWith(raiz.endsWith(sep) ? raiz : raiz + sep)

/**
 * La ruta real de algo que puede no existir todavía: la del trozo más largo que existe, y detrás lo que falta. null si la ruta
 * no vale (vacía, con NUL) o no se puede resolver.
 */
export function rutaReal(ruta: string, base: string): string | null {
  if (typeof ruta !== 'string' || ruta === '' || ruta.includes('\0')) return null
  const abs = isAbsolute(ruta) ? resolve(ruta) : resolve(base, ruta)
  const falta: string[] = []
  let p = abs
  for (;;) {
    try {
      const r = realpathSync(p)
      return falta.length === 0 ? r : join(r, ...falta.reverse())
    } catch (e) {
      const c = (e as NodeJS.ErrnoException).code
      if (c !== 'ENOENT' && c !== 'ENOTDIR') return null
      const padre = dirname(p)
      if (padre === p) return null
      falta.push(basename(p))
      p = padre
    }
  }
}

/**
 * La ruta de lo que de verdad está abierto en `fd`, no la que se pidió: entre mirar una ruta y abrirla, otra orden (otro agente
 * del mismo proyecto) puede cambiar una carpeta del camino por un enlace. null si no se sabe.
 */
export function rutaAbierta(fd: number): string | null {
  try {
    return readlinkSync(`/proc/self/fd/${fd}`)
  } catch {
    return null
  }
}

/**
 * Nombres que, en cualquier nivel del proyecto, otro programa lee después fuera del encierro y le hacen ejecutar algo: la carpeta
 * de git y lo que git lee junto a ella (`.gitmodules`; `.gitattributes`, que elige los filtros y diferenciadores de la
 * configuración de la persona, y `.lfsconfig`, que dice a dónde sube git-lfs), los repositorios de Mercurial, Jujutsu y Sapling
 * (su configuración pone hooks y extensiones que corren con un simple `status`), las carpetas que suelen ser `core.hooksPath`
 * (`.husky`, `.githooks`) y la lista de órdenes de los gestores de hooks (pre-commit, lefthook), los editores y agentes que
 * corren tareas, servidores o hooks al abrir la carpeta (`.vscode`, `.idea`, `.zed`, `.cursor`, `.claude`, `.mcp.json`,
 * `.gemini`, `.codex`, `.devcontainer`), direnv (`.envrc`) y lo que corre en el CI al subir (`.github`). D-232, D-249 y S1.
 */
export const NOMBRES_PROTEGIDOS: readonly string[] = [
  '.git', '.gitmodules', '.gitattributes', '.lfsconfig', '.hg', '.jj', '.sl', '.husky', '.githooks', '.pre-commit-config.yaml', '.lefthook',
  '.claude', '.mcp.json', '.vscode', '.idea', '.zed', '.cursor', '.gemini', '.codex', '.devcontainer', '.devcontainer.json', '.envrc', '.github',
]
const PROTEGIDOS = new Set(NOMBRES_PROTEGIDOS)
const LEFTHOOK = /^\.?lefthook(-local)?\.(ya?ml|json|jsonc|toml)$/

/**
 * Un nombre como lo vería un disco que no distingue mayúsculas ni algunas formas de escribir lo mismo: NFKC, mayúsculas a
 * minúsculas pasando por las mayúsculas (`ſ` → `s`), sin los caracteres invisibles que HFS+ no cuenta y sin los puntos y
 * espacios del final que NTFS quita (como hace git con `.git`). Se pliega de más a propósito: un falso «protegido» solo niega.
 */
export function plegar(nombre: string): string {
  return nombre.normalize('NFKC').toUpperCase().toLowerCase().replace(/\p{Default_Ignorable_Code_Point}/gu, '').replace(/[. ]+$/u, '')
}

/** ¿Este trozo de ruta (un nombre, sin «/») es de los protegidos? */
export function nombreProtegido(nombre: string): boolean {
  const n = plegar(nombre)
  return PROTEGIDOS.has(n) || LEFTHOOK.test(n) || n.startsWith(VUELTA)
}

/** La carpeta de trabajo de la vuelta de una orden (`copia.ts`), en la raíz del proyecto: ni se copia, ni se trae, ni se escribe. */
export const VUELTA = '.talos-vuelta-'

/**
 * ¿`ruta` está en `raiz` o debajo, comparando trozo a trozo como lo haría un disco que no distingue mayúsculas (`plegar`)? Para
 * lo que nombra la configuración de git: en exFAT o un ext4 con casefold, `GANCHOS/pre-commit` es `ganchos/pre-commit`.
 */
export function debajoPlegado(ruta: string, raiz: string): boolean {
  const a = ruta.split('/').filter((x) => x !== '')
  const b = raiz.split('/').filter((x) => x !== '')
  if (a.length < b.length) return false
  for (let i = 0; i < b.length; i++) if (a[i] !== b[i] && plegar(a[i]!) !== plegar(b[i]!)) return false
  return true
}

/** ¿Este nombre es el HEAD de un repositorio? En un disco que no distingue mayúsculas, `head` también. */
export const esHead = (nombre: string): boolean => plegar(nombre) === 'head'

/**
 * ¿Estos bytes son un nombre que se puede traer y enseñar? UTF-8 válido (que haga el viaje de ida y vuelta) y sin caracteres de
 * control (un salto de línea en un nombre rompe guiones y podría colar una línea falsa en lo que se le dice al agente). Tampoco
 * U+FFFD: es lo que Node pone en el texto de una ruta cuyos bytes no son UTF-8, así que esa ruta ya no lleva al mismo sitio.
 */
export function nombreLimpio(b: Buffer | string): boolean {
  const t = typeof b === 'string' ? b : b.toString('utf8')
  if (typeof b === 'string' ? Buffer.from(t, 'utf8').toString('utf8') !== t : !Buffer.from(t, 'utf8').equals(b)) return false
  return !/[\u0000-\u001f\u007f\ufffd]/u.test(t)
}

/** ¿En esta carpeta hay un HEAD que no es carpeta? Es lo que git exige siempre para abrirla como repositorio (`is_git_directory`). */
export function tieneHead(carpeta: string | Buffer): boolean {
  try {
    return !lstatSync(Buffer.concat([Buffer.from(carpeta), Buffer.from('/HEAD')])).isDirectory()
  } catch {
    return false
  }
}

// ------------------------------------------------------------------------------------- lo que la configuración de git ejecuta

/** Los hooks que git sabe ejecutar (`githooks(5)`). */
const HOOKS = ['applypatch-msg', 'pre-applypatch', 'post-applypatch', 'pre-commit', 'pre-merge-commit', 'prepare-commit-msg', 'commit-msg',
  'post-commit', 'pre-rebase', 'post-checkout', 'post-merge', 'pre-push', 'pre-receive', 'update', 'proc-receive', 'post-receive',
  'post-update', 'reference-transaction', 'push-to-checkout', 'pre-auto-gc', 'post-rewrite', 'sendemail-validate', 'fsmonitor-watchman',
  'p4-changelist', 'p4-prepare-changelist', 'p4-post-changelist', 'p4-pre-submit', 'post-index-change']

/**
 * Claves cuyo valor entero es una ruta que git expande (`~/`, `~usuario/`) y puede llevar espacios: los hooks, la configuración
 * incluida, el fichero de atributos (elige filtros y diferenciadores) y las plantillas de `git init` (traen hooks).
 */
const CLAVES_RUTA = /^(core\.hookspath|include\.path|includeif\..*\.path|core\.attributesfile|init\.templatedir)$/
/** Las que además son configuración que git lee entera (se sigue dentro). */
const CLAVES_INCLUDE = /^(include\.path|includeif\..*\.path)$/
/**
 * Claves cuyo valor es una orden que git ejecuta (por `sh`, o tal cual): alias con «!», filtros, diferenciadores, editores,
 * ayudantes… Ahí un guion del proyecto puede ir sin «/» (`!sh desp.sh`, `sh limpia.sh`).
 */
const CLAVES_ORDEN =
  /^(alias\..*|core\.(fsmonitor|editor|pager|sshcommand|askpass)|sequence\.editor|interactive\.difffilter|gpg\.ssh\.defaultkeycommand|diff\.external|pager\..*|gpg\..*program|submodule\..*\.update|uploadpack\.packobjectshook|lfs\.customtransfer\..*\.(path|args)|.*\.(textconv|command|cmd|driver|clean|smudge|process|program|helper|args))$/
/** Programas cuyo primer argumento (tras las opciones) es un guion que leen y ejecutan; con `-c`, una orden. */
const INTERPRETES = /^(sh|bash|dash|zsh|ksh|mksh|fish|csh|tcsh|busybox|python[0-9.]*|pypy[0-9.]*|perl[0-9.]*|ruby[0-9.]*|node|nodejs|deno|bun|tsx|ts-node|php[0-9.]*|lua[0-9.]*|luajit|rscript|pwsh|powershell|awk|gawk|mawk|source|\.)$/
/** Su objetivo (`make test`) no es un guion, pero leen reglas de los ficheros y carpetas de estas opciones. */
const MAKE = /^g?make$/
/** Delante de `f`, `C` o `I` solo van letras sin valor propio: en `-of`, la «f» es el valor de `-o`. */
const MAKE_CORTA = /^-[bmBdehikLnpqrRsStvw]*[fCI](.*)$/s
const MAKE_LARGAS = ['file', 'makefile', 'directory', 'include-dir']
/** Programas que ejecutan la palabra siguiente (tras sus opciones) como otra orden. */
const ENVOLTORIOS = /^(env|exec|nohup|time|nice|command|xargs|stdbuf|setsid|ionice|chrt|flock|doas|sudo)$/
/** Lo que la shell sustituye y no se sabe a dónde lleva (`$X`, `$(…)`, `` `…` ``): cualquier carpeta. */
const DESCONOCIDO = '\u0001'
/**
 * Como mucho, trozos («/») detrás de algo desconocido en una palabra de la configuración: cada final suyo se busca en el disco desde
 * cada base. Pasado, no se sabe qué ejecutaría git: cuenta el proyecto entero.
 */
export const TOPE_TROZOS = 128
/** ¿Esta palabra tiene forma de ruta o de fichero (`desp.sh`, `./x`, `~/x`, `$(…)/x`)? */
const pareceRuta = (t: string): boolean => /[/~\u0001]/.test(t) || t.startsWith('.') || /\.[\w-]+$/.test(t)
/**
 * Las palabras de `orden` como las partiría `sh`, cada una con si es la que se ejecuta: comillas, «\», `VAR=x` delante y lo
 * que la shell sustituye (`$HOME` por `casa`; lo demás, DESCONOCIDO). Para decidir qué ficheros del proyecto nombra.
 */
export function palabrasDeOrden(orden: string, casa: string): { p: string; primera: boolean }[] {
  const r: { p: string; primera: boolean }[] = []
  let w = ''
  let hay = false
  let primera = true
  const fin = () => {
    if (hay) {
      const asignacion = primera && /^[A-Za-z_][A-Za-z0-9_]*=/.test(w)
      r.push({ p: w, primera: primera && !asignacion })
      if (!asignacion) primera = false
    }
    w = ''
    hay = false
  }
  /** En `i` hay «$» o «`»: lo que la shell pone en su sitio y dónde sigue. */
  const sustituir = (i: number): [string, number] => {
    if (orden[i] === '`') {
      const j = orden.indexOf('`', i + 1)
      return [DESCONOCIDO, j < 0 ? orden.length : j + 1]
    }
    const c = orden[i + 1]
    if (c === '(') {
      let hondo = 0
      let j = i + 1
      for (; j < orden.length; j++) {
        if (orden[j] === '(') hondo++
        else if (orden[j] === ')' && --hondo === 0) break
      }
      return [DESCONOCIDO, j + 1]
    }
    if (c === '{') {
      const j = orden.indexOf('}', i + 2)
      return [orden.slice(i + 2, j < 0 ? orden.length : j) === 'HOME' ? casa : DESCONOCIDO, j < 0 ? orden.length : j + 1]
    }
    const m = /^[A-Za-z_][A-Za-z0-9_]*/.exec(orden.slice(i + 1))
    if (m) return [m[0] === 'HOME' ? casa : DESCONOCIDO, i + 1 + m[0].length]
    if (c !== undefined && /[0-9@*#?$!-]/.test(c)) return [DESCONOCIDO, i + 2]
    return ['$', i + 1]
  }
  for (let i = 0; i < orden.length; ) {
    const c = orden[i]!
    if (/[;&|()\n]/.test(c)) {
      fin()
      primera = true
      i++
    } else if (/[\s<>]/.test(c)) {
      fin()
      i++
    } else if (c === '\\') {
      hay = true
      w += orden[i + 1] ?? ''
      i += 2
    } else if (c === "'") {
      hay = true
      const j = orden.indexOf("'", i + 1)
      w += orden.slice(i + 1, j < 0 ? orden.length : j)
      i = j < 0 ? orden.length : j + 1
    } else if (c === '"') {
      hay = true
      let j = i + 1
      while (j < orden.length && orden[j] !== '"') {
        if (orden[j] === '\\' && j + 1 < orden.length && '$`"\\\n'.includes(orden[j + 1]!)) {
          w += orden[j + 1]
          j += 2
        } else if (orden[j] === '$' || orden[j] === '`') {
          const [s, k] = sustituir(j)
          w += s
          j = k
        } else w += orden[j++]
      }
      i = j + 1
    } else if (c === '$' || c === '`') {
      hay = true
      const [s, k] = sustituir(i)
      w += s
      i = k
    } else {
      hay = true
      w += c
      i++
    }
  }
  fin()
  return r
}

/**
 * A dónde lleva `ruta` (absoluta) para el núcleo: trozo a trozo, siguiendo cada enlace (también uno roto: lo que falta puede
 * aparecer), así que en `x/..` el «..» sube desde a donde lleva `x`. Desde lo primero que no existe, el resto tal cual.
 */
export function rutaFisica(ruta: string, hondo = 0): string {
  const partes = ruta.split('/').filter((x) => x !== '' && x !== '.')
  let r = '/'
  for (let i = 0; i < partes.length; i++) {
    const p = partes[i]!
    if (p === '..') {
      r = dirname(r)
      continue
    }
    const sig = r === '/' ? `/${p}` : `${r}/${p}`
    let enlace: string | null = null
    try {
      if (lstatSync(sig).isSymbolicLink()) enlace = readlinkSync(sig)
    } catch {
      return normalize([sig, ...partes.slice(i + 1)].join('/')).replace(/(.)\/+$/, '$1')
    }
    if (enlace !== null && hondo < 40) return rutaFisica([isAbsolute(enlace) ? enlace : `${r}/${enlace}`, ...partes.slice(i + 1)].join('/'), hondo + 1)
    r = sig
  }
  return r
}

/** La carpeta de `usuario` como la ve git (`getpwnam`), leída de `/etc/passwd`; null si no está ahí (LDAP…). */
function casaDe(usuario: string): string | null {
  try {
    for (const l of readFileSync('/etc/passwd', 'utf8').split('\n')) {
      const c = l.split(':')
      if (c[0] === usuario && c.length >= 7 && isAbsolute(c[5]!)) return c[5]!
    }
  } catch {
    // sin /etc/passwd
  }
  return null
}

/** Lee un fichero de configuración de git como texto, sin ejecutar git: pares (clave en minúsculas salvo la subsección, valor). */
export function leerConfigGit(texto: string): { clave: string; valor: string }[] {
  const r: { clave: string; valor: string }[] = []
  let seccion = ''
  // Como git: «\» al final de la línea une la siguiente solo dentro de un valor (fuera de comillas y de comentarios no cuenta en
  // una línea de comentario ni en una cabecera).
  const lineas = texto.split(/\r?\n/)
  for (let n = 0; n < lineas.length; n++) {
    let l = lineas[n]!.trim()
    if (l === '' || l.startsWith('#') || l.startsWith(';')) continue
    const s = /^\[\s*([^\]\s"]+)(?:\s+"((?:[^"\\]|\\.)*)")?\s*\](.*)$/.exec(l)
    if (s) {
      const [, nombre, sub] = s
      seccion = sub !== undefined ? `${nombre!.toLowerCase()}.${sub.replace(/\\(.)/g, '$1')}` : nombre!.toLowerCase()
      l = s[3]!.trim()
      if (l === '' || l.startsWith('#') || l.startsWith(';')) continue
    }
    const kv = /^([A-Za-z][A-Za-z0-9-]*)\s*(?:=\s*(.*))?$/.exec(l)
    if (!kv || seccion === '') continue
    let valor = ''
    let entre = false
    let v = kv[2] ?? ''
    for (let i = 0; i < v.length; i++) {
      const c = v[i]!
      if (c === '\\' && i + 1 === v.length && n + 1 < lineas.length) {
        // Sigue en la línea de abajo (tal cual, sin quitarle los espacios del principio).
        v += lineas[++n]!.replace(/\s+$/, '')
      } else if (c === '\\' && i + 1 < v.length) {
        const x = v[++i]!
        valor += x === 'n' ? '\n' : x === 't' ? '\t' : x === 'b' ? '' : x
      } else if (c === '"') entre = !entre
      else if (!entre && (c === '#' || c === ';')) break
      else valor += c
    }
    r.push({ clave: `${seccion}.${kv[1]!.toLowerCase()}`, valor: valor.trim() })
  }
  return r
}

/** La carpeta del repositorio de `raiz` (`.git` carpeta, fichero `gitdir:` o enlace; o la propia raíz si es un repositorio desnudo). */
function carpetaGit(raiz: string): string | null {
  const g = join(raiz, '.git')
  try {
    const s = lstatSync(g)
    if (s.isDirectory()) return g
    if (s.isSymbolicLink()) return realpathSync(g)
    if (s.isFile() && s.size < 4096) {
      const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(g, 'utf8'))
      if (m) return resolve(raiz, m[1]!)
    }
  } catch {
    // sin .git
  }
  return tieneHead(raiz) ? raiz : null
}

/** Lo que nombra la configuración de git: rutas reales que no se escriben, y carpetas de encima que no se cambian. */
export interface NombradoPorGit {
  /** Lo que git ejecutaría o leería como configuración (y lo de debajo). El propio proyecto, si no se puede saber (`TOPE_TROZOS`). */
  rutas: string[]
  /**
   * Carpetas que van antes de un «..» en una ruta de la configuración (`gestor` de `gestor/../ganchos`): el núcleo las sigue, así
   * que un enlace o un fichero en su sitio, o quitarlas, cambia a dónde apunta git.
   */
  encima: string[]
}

/**
 * Las rutas del proyecto que la configuración de git de este repositorio (y la de la persona: `~/.gitconfig`,
 * `~/.config/git/config`, `/etc/gitconfig`, con sus `include`) nombra y que git ejecutaría o leería como configuración: el
 * `core.hooksPath` (husky: `.husky`), un `include.path` a un fichero del repositorio, o un guion del proyecto en un `alias`,
 * `core.fsmonitor`, `filter.*`, `diff.*.textconv`… En las rutas, `~/` y `~usuario/` como git. En las órdenes, las palabras como
 * las parte `sh` (comillas, `$HOME`): cuenta la que tiene forma de ruta o de fichero (`desp.sh`, `./x`), y el guion que se pasa
 * a un intérprete (`sh desp`); y además, sin mirar comillas ni `$(…)`, cada trozo con «/» o que empieza por «.» (`bash -lc
 * 'tools/x.sh'`). Lo que va detrás de algo que la shell sustituye (`$(…)/x.sh`) puede estar en cualquier carpeta, y cuenta cada
 * final suyo desde cada base. No cierra todo lo que una orden de shell puede llegar a ejecutar. Se resuelve contra la raíz del
 * repositorio, la carpeta del fichero de configuración y el proyecto, por la ruta escrita y por la que sigue el núcleo; sale lo que
 * cae dentro del proyecto (el proyecto entero solo si algo pasa de `TOPE_TROZOS`; la raíz del repositorio, nunca). De más es solo
 * negar de más.
 */
/**
 * Lo que se reusa entre los repositorios de una misma mirada (la configuración de la persona se lee en cada uno): lo que nombra
 * cada fichero de configuración, y a dónde lleva cada ruta.
 */
export interface Memoria {
  candidatos: Map<string, Candidatos | null>
  resuelta: Map<string, { xs: string[]; encima: string[] }>
}
interface Candidatos {
  /** Rutas tal cual las nombra el fichero (sin `~` ni nada desconocido), a resolver desde cada base; `hooks`: es `core.hooksPath`. */
  rutas: { c: string; hooks: boolean }[]
  /** Ficheros que incluye (rutas ya absolutas). */
  incluye: string[]
  /** Nombra algo que pasa de `TOPE_TROZOS`. */
  pasado: boolean
}
export const memoriaNueva = (): Memoria => ({ candidatos: new Map(), resuelta: new Map() })

export function rutasQueGitEjecuta(raiz: string, proyecto: string, casa: string = homedir(), m: Memoria = memoriaNueva()): NombradoPorGit {
  const gitdir = carpetaGit(raiz)
  const ficheros: string[] = []
  if (gitdir) {
    ficheros.push(join(gitdir, 'config'), join(gitdir, 'config.worktree'))
    try {
      const comun = readFileSync(join(gitdir, 'commondir'), 'utf8').trim()
      if (comun !== '') ficheros.push(join(resolve(gitdir, comun), 'config'))
    } catch {
      // sin commondir
    }
  }
  const xdg = process.env.XDG_CONFIG_HOME && isAbsolute(process.env.XDG_CONFIG_HOME) ? process.env.XDG_CONFIG_HOME : join(casa, '.config')
  ficheros.push(join(xdg, 'git', 'config'), join(casa, '.gitconfig'), '/etc/gitconfig')
  const fuera = new Set<string>()
  const encima = new Set<string>()
  const vistos = new Set<string>()
  /** A dónde lleva `cruda` (absoluta, tal cual): escrita, real y la que sigue el núcleo; y las carpetas antes de cada «..». */
  const resolver = (cruda: string) => {
    let r = m.resuelta.get(cruda)
    if (r === undefined) {
      const abs = normalize(cruda).replace(/(.)\/+$/, '$1')
      const enc = new Set<string>()
      const partes = cruda.split('/')
      for (let i = 1; i < partes.length; i++) {
        if (partes[i] !== '..') continue
        const antes = partes.slice(0, i).join('/') || '/'
        enc.add(normalize(antes).replace(/(.)\/+$/, '$1'))
        enc.add(rutaFisica(antes))
      }
      m.resuelta.set(cruda, (r = { xs: [...new Set([abs, rutaReal(abs, '/') ?? abs, rutaFisica(cruda)])], encima: [...enc] }))
    }
    return r
  }
  /** Una ruta sin nada desconocido, desde cada base. */
  const ponerRuta = (c: string, bases: string[], hooks: boolean) => {
    for (const b of isAbsolute(c) ? [''] : bases) {
      const r = resolver(isAbsolute(c) ? c : `${b}/${c}`)
      for (const x of r.xs) {
        if (dentroDe(x, proyecto) && x !== proyecto && x !== raiz) fuera.add(x)
        // `core.hooksPath` que es el proyecto entero (o la raíz de un repositorio de dentro): sus ficheros de hook.
        else if (hooks && (x === proyecto || (x === raiz && dentroDe(raiz, proyecto)))) for (const h of HOOKS) fuera.add(join(x, h))
      }
      for (const y of r.encima) if (dentroDe(y, proyecto) && y !== proyecto) encima.add(y)
    }
  }
  const leer = (fichero: string, hondo: number) => {
    if (hondo > 5 || vistos.has(fichero)) return
    vistos.add(fichero)
    let cs = m.candidatos.get(fichero)
    if (cs === undefined) m.candidatos.set(fichero, (cs = candidatosDe(fichero, casa)))
    if (cs === null) return
    // Un fichero de configuración que está dentro del proyecto es, él mismo, algo que git lee.
    ponerRuta(fichero, [], false)
    if (cs.pasado) {
      fuera.add(proyecto) // ya cubre lo demás que nombre
      return
    }
    const bases = [raiz, dirname(fichero), proyecto]
    for (const { c, hooks } of cs.rutas) ponerRuta(c, bases, hooks)
    for (const f of cs.incluye) leer(f, hondo + 1)
  }
  for (const f of ficheros) leer(f, 0)
  return { rutas: [...fuera], encima: [...encima] }
}

/** Lo que nombra un fichero de configuración de git (`rutasQueGitEjecuta`), sin resolver contra ninguna base; null si no se lee. */
function candidatosDe(fichero: string, casa: string): Candidatos | null {
  let texto: string
  try {
    const s = lstatSync(fichero)
    if (!s.isFile() && !s.isSymbolicLink()) return null
    texto = readFileSync(fichero, 'utf8').slice(0, 1024 * 1024)
  } catch {
    return null
  }
  const r: Candidatos = { rutas: [], incluye: [], pasado: false }
  const casas = new Map<string, string | null>()
  const casaDeU = (u: string) => {
    if (u === '') return casa
    if (!casas.has(u)) casas.set(u, casaDe(u))
    return casas.get(u)!
  }
  const ponerRuta = (c: string, hooks: boolean) => r.rutas.push({ c, hooks })
  const meter = (candidato: string, hooks = false) => {
    let c = candidato
    if (c === '' || c.includes('\0')) return
    const tilde = /^~([^/]*)/.exec(c)
    if (tilde) {
      const casaT = casaDeU(tilde[1]!)
      if (casaT !== null) c = casaT + c.slice(tilde[0].length)
      else {
        // Un usuario que no está en /etc/passwd (LDAP…): lo normal, junto a la carpeta personal; y cada final, por si acaso.
        ponerRuta(join(dirname(casa), tilde[1]!) + c.slice(tilde[0].length), hooks)
        c = DESCONOCIDO + c.slice(tilde[0].length)
      }
    }
    if (!c.includes(DESCONOCIDO)) return ponerRuta(c, hooks)
    // Lo que va detrás de lo que la shell sustituye puede estar en cualquier carpeta: cada final suyo, desde cada base.
    const partes = c.split('/')
    let u = partes.length - 1
    while (u >= 0 && !partes[u]!.includes(DESCONOCIDO)) u--
    const resto = partes.slice(u + 1).filter((x) => x !== '' && x !== '.')
    if (resto.length > TOPE_TROZOS) {
      r.pasado = true
      return
    }
    for (let i = 0; i < resto.length; i++) if (resto[i] !== '..') ponerRuta(resto.slice(i).join('/'), hooks)
  }
  /** Carpetas relativas del PATH (`.`, vacía): ahí la shell busca también la orden sin «/». */
  const pathRelativo = (process.env.PATH ?? '').split(':').filter((d) => !isAbsolute(d)).map((d) => (d === '' ? '.' : d))
  /** ¿La orden lee algo con «<»? (`make < reglas -f -`: ahí lo que parece un objetivo puede ser lo que lee.) */
  let entra = false
  /** Lo que nombra una orden de la configuración (`hondo`: dentro de un `sh -c "…"`). */
  const orden = (valor: string, hondo = 0) => {
    const ps = palabrasDeOrden(valor.replace(/^\s*!+/, ''), casa)
    if (hondo === 0) entra = valor.includes('<')
    for (let i = 0; i < ps.length; i++) {
      const { p, primera } = ps[i]!
      for (const t of [p, ...p.split(/[=:]/).slice(1)]) if (pareceRuta(t)) meter(t)
      if (!primera) continue
      for (const d of pathRelativo) meter(`${d}/${p}`)
      // Lo que ejecuta: el guion de un intérprete (`sh desp`, `python -m x`, `sh -c "…"`), o la orden de un envoltorio (`env sh x`).
      let j = i + 1
      const nombre = basename(p).toLowerCase()
      if (ENVOLTORIOS.test(nombre)) {
        while (j < ps.length && (ps[j]!.p.startsWith('-') || /^[A-Za-z_][A-Za-z0-9_]*=/.test(ps[j]!.p))) j++
        if (j < ps.length && hondo < 4) orden(ps.slice(j).map((x) => `'${x.p.replaceAll("'", "'\\''")}'`).join(' '), hondo + 1)
        continue
      }
      if (MAKE.test(nombre)) {
        for (; j < ps.length && !ps[j]!.primera; j++) {
          const a = ps[j]!.p
          const larga = /^--([a-z-]+)(?:=(.*))?$/s.exec(a)
          // Las largas valen también abreviadas (`--dir=x`).
          const v = larga ? (MAKE_LARGAS.some((x) => x.startsWith(larga[1]!)) ? (larga[2] ?? '') : null) : (MAKE_CORTA.exec(a)?.[1] ?? null)
          if (v !== null && (v !== '' || j + 1 < ps.length)) meter(v !== '' ? v : ps[++j]!.p)
          else if (v === null && entra && !a.startsWith('-')) meter(a)
        }
        continue
      }
      if (!INTERPRETES.test(nombre)) continue
      for (; j < ps.length && !ps[j]!.primera; j++) {
        const a = ps[j]!.p
        if (a === '-c' && j + 1 < ps.length) {
          if (hondo < 4) orden(ps[j + 1]!.p, hondo + 1)
          break
        }
        if ((a === '-m' || a === '-f') && j + 1 < ps.length) {
          meter(ps[j + 1]!.p)
          meter(`${ps[j + 1]!.p.replaceAll('.', '/')}.py`)
          break
        }
        if (a.startsWith('-') || a === 'run') continue
        meter(a)
        break
      }
    }
  }
  /** Además, cada trozo con «/» o que empieza por «.» aunque vaya dentro de comillas, de `$(…)`, de `…` o de un `bash -lc '…'`. */
  const trozos = (valor: string) => {
    for (const x of valor.split(/[\s"'`=;&|()<>]+/)) {
      const t = x.replace(/^!+/, '')
      if (t.includes('/') || t.startsWith('.')) meter(t)
      // «~nombre/» entre comillas, o de un usuario que no existe, es una carpeta del proyecto que se llama así.
      if (t.startsWith('~')) ponerRuta(t, false)
    }
  }
  const dir = dirname(fichero)
  for (const { clave, valor } of leerConfigGit(texto)) {
    if (!CLAVES_RUTA.test(clave)) trozos(valor)
    if (CLAVES_RUTA.test(clave)) {
      meter(valor, clave === 'core.hookspath')
      if (CLAVES_INCLUDE.test(clave)) {
        const t = /^~([^/]*)/.exec(valor)
        const casaT = t ? casaDeU(t[1]!) : null
        r.incluye.push(t && casaT !== null ? casaT + valor.slice(t[0].length) : isAbsolute(valor) ? valor : join(dir, valor))
      }
    } else if (CLAVES_ORDEN.test(clave)) orden(valor)
    else for (const { p } of palabrasDeOrden(valor, casa)) for (const t of [p, ...p.split(/[=:]/).slice(1)]) if (pareceRuta(t)) meter(t)
  }
  return r
}

/**
 * Los repositorios que contienen al proyecto, de dentro afuera hasta la raíz del disco: git busca el suyo subiendo, y un
 * `git commit` de la persona en cualquiera de ellos lee su configuración (un monorepo con `core.hooksPath = proj/ganchos`).
 */
export function reposDeEncima(proyecto: string): string[] {
  const r: string[] = []
  for (let d = dirname(proyecto); ; d = dirname(d)) {
    if (carpetaGit(d) !== null) r.push(d)
    if (d === dirname(d)) break
  }
  return r
}

/**
 * Una carpeta del proyecto que no se deja leer: ¿puede haber dentro un repositorio en el que la persona corra git? Sí si es suya
 * (se puede dar permiso) o si se puede entrar en ella (git entra sin listar: `chmod 311`). Una de otro usuario en la que no se
 * puede entrar (el volumen de una base de datos de docker, de root) no: git no llega ahí con este usuario.
 */
export function ilegiblePeligrosa(ruta: string | Buffer): boolean {
  let s
  try {
    s = lstatSync(ruta)
  } catch {
    return false // ya no está
  }
  if (!s.isDirectory()) return false
  if (s.uid === process.getuid?.()) return true
  try {
    accessSync(ruta, K.X_OK)
    return true
  } catch {
    return false
  }
}

/** Tope de entradas al buscar los repositorios de dentro del proyecto: más, y no se escribe (cada escribir/editar lo recorre). */
export const TOPE_REPOS = 1_000_000

/**
 * Las raíces de los repositorios del proyecto (el proyecto incluido): carpetas con `.git` o con un HEAD que no es carpeta. No se
 * entra en los `.git` ni se siguen enlaces; los nombres van en bytes. Si no se puede ver todo (más de `TOPE_REPOS` entradas, una
 * carpeta que no se deja leer, un repositorio con un nombre que no es UTF-8 y cuya configuración no se puede leer por su ruta),
 * `{ no }` con el porqué: entonces no se sabe qué ejecutaría git y quien llama niega todo.
 */
export function reposDelProyecto(proyecto: string, tope = TOPE_REPOS): string[] | { no: string } {
  const r: string[] = []
  // Rutas en texto mientras los nombres sean UTF-8 (lo rápido); por debajo de un nombre que no lo es, en bytes.
  const pila: (string | Buffer)[] = [proyecto]
  const ver = (d: string | Buffer) => (typeof d === 'string' ? d : d.toString('utf8')).slice(proyecto.length + 1) || '.'
  const bytes = (x: string | Buffer) => (typeof x === 'string' ? Buffer.from(x) : x)
  let n = 0
  while (pila.length > 0) {
    const d = pila.pop()!
    let hijos: { name: string | Buffer; isDirectory(): boolean }[]
    try {
      hijos = typeof d === 'string' ? readdirSync(d, { withFileTypes: true }) : readdirSync(d, { withFileTypes: true, encoding: 'buffer' })
      // Un nombre que no es UTF-8 sale con U+FFFD: esa carpeta, otra vez en bytes (con el nombre de verdad se puede bajar).
      if (typeof d === 'string' && hijos.some((h) => (h.name as string).includes('\ufffd'))) hijos = readdirSync(d, { withFileTypes: true, encoding: 'buffer' })
    } catch (e) {
      const c = (e as NodeJS.ErrnoException).code
      if (c === 'ENOENT' || c === 'ENOTDIR' || !ilegiblePeligrosa(d)) continue // quitada mientras se mira, o de otro y cerrada
      return { no: `has a folder that cannot be read (${ver(d)})` }
    }
    let repo = false
    for (const h of hijos) {
      if (++n > tope) return { no: `has more than ${tope.toLocaleString('en-US')} entries` }
      const nombre = typeof h.name === 'string' ? h.name : h.name.toString('utf8')
      if (plegar(nombre) === '.git' || (esHead(nombre) && !h.isDirectory())) repo = true
      else if (h.isDirectory()) {
        const sano = typeof d === 'string' && (typeof h.name === 'string' || Buffer.from(nombre).equals(h.name))
        pila.push(sano ? `${d}/${nombre}` : Buffer.concat([bytes(d), Buffer.from('/'), bytes(h.name)]))
      }
    }
    if (repo) {
      if (typeof d !== 'string') return { no: `has a repository with a name that is not UTF-8 (${ver(d)})` }
      r.push(d)
    }
  }
  return r
}

/** Lo que nombra la configuración de git de los repositorios de encima, del proyecto y de todos los de dentro (rutas reales). */
export function nombradoPorGit(proyecto: string, repos: readonly string[], casa: string = homedir()): NombradoPorGit {
  const rutas = new Set<string>()
  const encima = new Set<string>()
  const m = memoriaNueva()
  for (const raiz of [...reposDeEncima(proyecto), ...repos]) {
    const n = rutasQueGitEjecuta(raiz, proyecto, casa, m)
    for (const x of n.rutas) rutas.add(x)
    for (const x of n.encima) encima.add(x)
  }
  return { rutas: [...rutas], encima: [...encima] }
}

/** Solo las rutas de `nombradoPorGit`: lo que no se escribe con las herramientas (escribir no puede poner enlaces). */
export const vedadasDeGit = (proyecto: string, repos: readonly string[], casa: string = homedir()): string[] => nombradoPorGit(proyecto, repos, casa).rutas

/**
 * Lo que dentro del proyecto no se escribe con las herramientas: lo que ejecutan después git, editores u otros agentes. Un
 * trozo del camino protegido en cualquier nivel (`sub/.vscode/tasks.json`, `a/.GIT/config`); un nombre que no hace el viaje de
 * ida y vuelta o con caracteres de control; un fichero llamado HEAD, o cualquier cosa dentro de una carpeta que tiene HEAD
 * (así nadie completa ni cambia un repositorio desnudo; una carpeta `head/` no cuenta: git exige que HEAD no sea carpeta); lo
 * que hay detrás de un nombre protegido del primer nivel que es un enlace dentro del proyecto; y lo que nombra la configuración
 * de git de los repositorios de encima del proyecto, del proyecto y de los de dentro (`core.hooksPath`, `include.path`…).
 */
export function protegida(real: string, proyecto: string): boolean {
  return motivoProtegida(real, proyecto) !== null
}

/** Por qué `real` no se escribe con las herramientas (`protegida`), o null. */
export function motivoProtegida(real: string, proyecto: string): string | null {
  const partes = relative(proyecto, real).split(sep).filter((p) => p !== '')
  if (partes.some((p) => nombreProtegido(p) || !nombreLimpio(p))) return MOTIVOS.protegida
  if (partes.length > 0 && esHead(partes.at(-1)!)) return MOTIVOS.protegida
  let d = proyecto
  for (let i = 0; i < partes.length; i++) {
    if (i > 0) d = join(d, partes[i - 1]!)
    if (tieneHead(d)) return MOTIVOS.protegida
  }
  // Un nombre protegido que es un enlace a otra carpeta del proyecto (`.git` → `datos-git`): se protege a donde apunta, como en
  // el encierro.
  for (const n of NOMBRES_PROTEGIDOS) {
    const p = join(proyecto, n)
    let destino: string
    try {
      if (!lstatSync(p).isSymbolicLink()) continue
      destino = realpathSync(p)
    } catch {
      continue
    }
    if (destino !== proyecto && dentroDe(destino, proyecto) && dentroDe(real, destino)) return MOTIVOS.protegida
  }
  // Lo que nombra la configuración de git de cualquier repositorio que lo vea: los de encima del proyecto, el del proyecto y todos
  // los de dentro (un `vendor/lib` con `core.hooksPath = ../../ganchos` ejecuta lo de `ganchos/`). Si no se pueden ver todos los
  // de dentro, no se sabe qué ejecutaría git: no se escribe nada (lo más seguro), y se dice por qué.
  const repos = reposDelProyecto(proyecto)
  if (!Array.isArray(repos)) return MOTIVOS.sinRecorrer(repos.no)
  const rel = relative(proyecto, real)
  const vedadas = vedadasDeGit(proyecto, repos)
  if (vedadas.includes(proyecto)) return MOTIVOS.rutaLarga
  for (const x of vedadas) if (dentroDe(real, x) || debajoPlegado(rel, relative(proyecto, x))) return MOTIVOS.protegida
  return null
}

export const LEEN = new Set(['leer', 'listar', 'buscar', 'ver_imagen'])
export const ESCRIBEN = new Set(['escribir', 'editar'])
export const TERMINAL = 'terminal'
export const PREFIJO_TALOS = 'mcp__talos__'

export type Decision = { como: 'si' } | { como: 'preguntar' } | { como: 'no'; motivo: string }

export const MOTIVOS = {
  fuera: 'Outside the project folder: not allowed.',
  estado: 'The TALOS state folder is read, not written: only the TALOS commands change it.',
  protegida: 'Other programs (git, editors, agents) run that afterwards: it is not changed from here.',
  estricto: 'This agent is read-only (strict permissions): it does not write or use the terminal.',
  desconocida: 'There is no tool with that name.',
  ruta: 'The path is missing, or it is not valid.',
  rutaLarga: `The git configuration names, behind something the shell fills in, a path with more than ${TOPE_TROZOS} parts: there is no way to know what git would run afterwards, so escribir and editar do not change anything here. For the agent to write, the person has to shorten that path in their git configuration.`,
  sinRecorrer: (porque: string) =>
    `This project ${porque}: there is no way to know what git would run afterwards, so escribir and editar do not change anything here. For the agent to write, the person has to fix it (permissions of that folder, or taking out of the project what does not belong there).`,
}

/** La ruta de la que habla una herramienta de ficheros (la de buscar es opcional: el proyecto). */
function rutaDe(nombre: string, entrada: Record<string, unknown>): string | null {
  const r = entrada.ruta
  if (r === undefined && (nombre === 'buscar' || nombre === 'listar')) return '.'
  return typeof r === 'string' ? r : null
}

export interface Contexto {
  raices: Raices
  estricto: boolean
  /** Las herramientas que existen en este motor (las de TALOS con su prefijo). */
  existen: Set<string>
}

/** Qué se hace con una llamada, antes de lo recordado. */
export function decidir(nombre: string, entrada: Record<string, unknown>, c: Contexto): Decision {
  if (!c.existen.has(nombre)) return { como: 'no', motivo: MOTIVOS.desconocida }
  if (nombre.startsWith(PREFIJO_TALOS)) return { como: 'si' }
  if (nombre === TERMINAL) return c.estricto ? { como: 'no', motivo: MOTIVOS.estricto } : { como: 'preguntar' }
  const r = rutaDe(nombre, entrada)
  const real = r === null ? null : rutaReal(r, c.raices.proyecto)
  if (real === null) return { como: 'no', motivo: MOTIVOS.ruta }
  const enProyecto = dentroDe(real, c.raices.proyecto)
  const enEstado = c.raices.estado !== null && dentroDe(real, c.raices.estado)
  if (LEEN.has(nombre)) return enProyecto || enEstado ? { como: 'si' } : { como: 'no', motivo: MOTIVOS.fuera }
  if (ESCRIBEN.has(nombre)) {
    if (c.estricto) return { como: 'no', motivo: MOTIVOS.estricto }
    if (enEstado) return { como: 'no', motivo: MOTIVOS.estado }
    if (!enProyecto) return { como: 'no', motivo: MOTIVOS.fuera }
    const no = motivoProtegida(real, c.raices.proyecto)
    if (no !== null) return { como: 'no', motivo: no }
    return { como: 'preguntar' }
  }
  return { como: 'no', motivo: MOTIVOS.desconocida }
}

/** ¿La orden nombra a `claude` o a la carpeta de estado? Es para que la persona lo vea, no una defensa (eso es el encierro). */
export function noSeRecuerda(nombre: string, entrada: Record<string, unknown>, estado: string | null): boolean {
  if (nombre !== TERMINAL || typeof entrada.orden !== 'string') return false
  const o = entrada.orden
  return /\bclaude\b/i.test(o) || /TALOS_ESTADO|\.local\/state/.test(o) || (estado !== null && o.includes(estado))
}
