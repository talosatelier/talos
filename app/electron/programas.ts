// De dónde salen los programas y ficheros de TALOS que usa la aplicación: un solo sitio. En desarrollo, del repo;
// empaquetada, de sus recursos (`resources/`, con los mismos nombres que en el repo: los pone el instalador). Empaquetada, las
// variables de entorno no mandan: lo que se instaló es lo que se lanza.
//
// Solo mira si están; no arranca nada.

import { accessSync, constants, existsSync, lstatSync, readFileSync, readlinkSync, realpathSync, statSync } from 'node:fs'
import { basename, delimiter, dirname, isAbsolute, join, resolve } from 'node:path'
import { problemaDeCarpetaDePrograma, YA_DENTRO, type ProgramasDelEncierro, type Vetadas } from './motor/encierro.ts'
import { dentroDe } from './motor/permisos.ts'
import { t as tr } from '../src/idioma/idioma.ts'

type Entorno = Readonly<Record<string, string | undefined>>

export interface Programas {
  /** La orden `talos` (terminal) y el servidor `talos-mcp` (herramientas del agente). null: no está. */
  talos: string | null
  talosMcp: string | null
  /** El `SKILL.md` de la habilidad de TALOS; al lado, `template/`. */
  habilidad: string | null
  /** El fichero de ejecutores. null en la app empaquetada: `talos-mcp` sabe cuál es el suyo. */
  ejecutores: string | null
  /** El Python de los trabajadores y su carpeta (el generador de simulaciones). */
  python: string | null
  trabajadores: string | null
  /** Carpetas que van delante en el PATH de los agentes y de `talos-mcp`: ahí están `talos` y, en desarrollo, su `python`. */
  path: string[]
}

export interface DeDonde {
  env: Entorno
  home: string
  empaquetada: boolean
  /** `process.resourcesPath`. */
  recursos: string
  /** La raíz del repo (solo cuenta sin empaquetar). */
  repo: string
}

const esFichero = (r: string): boolean => {
  try {
    return statSync(r).isFile()
  } catch {
    return false
  }
}
const ejecutable = (r: string): boolean => {
  try {
    accessSync(r, constants.X_OK)
    return esFichero(r)
  } catch {
    return false
  }
}

/** La carpeta de datos de TALOS: `$TALOS_DATA`, `$XDG_DATA_HOME/talos` o `~/.local/share/talos` (`talos-instalacion/src/datos.rs`). */
export function carpetaDeDatos(env: Entorno, home: string): string {
  return env.TALOS_DATA && isAbsolute(env.TALOS_DATA) ? env.TALOS_DATA
    : env.XDG_DATA_HOME && isAbsolute(env.XDG_DATA_HOME) ? join(env.XDG_DATA_HOME, 'talos') : join(home, '.local', 'share', 'talos')
}

/**
 * TALOS_DATA, for whoever starts `talos-mcp` or `talos` with a closed list of variables: without it they look in the usual folder and
 * do not find what `talos setup` left in this one. Only when it is the one that the app uses (`carpetaDeDatos`).
 */
export const dataFolderVariable = (env: Entorno): Record<string, string> =>
  env.TALOS_DATA && isAbsolute(env.TALOS_DATA) ? { TALOS_DATA: env.TALOS_DATA } : {}

/**
 * Lo que dejó «talos setup» en la carpeta de datos de TALOS (`$TALOS_DATA`, `$XDG_DATA_HOME/talos` o `~/.local/share/talos`):
 * las rutas, las de `core/talos-instalacion/src/datos.rs`. null si no se ha preparado.
 */
function loInstalado(env: Entorno, home: string): { python: string; trabajadores: string } | null {
  const datos = carpetaDeDatos(env, home)
  try {
    const i = JSON.parse(readFileSync(join(datos, 'installed.json'), 'utf8')) as { format?: unknown; package?: unknown; environment?: unknown }
    const simple = (x: unknown): x is string => typeof x === 'string' && /^[A-Za-z0-9]+$/.test(x)
    if (i.format !== 'talos-installed/1' || !simple(i.package) || !simple(i.environment)) return null
    const python = join(datos, 'python', i.environment, 'python', 'bin', 'python3.10')
    const trabajadores = join(datos, 'program', i.package, 'workers')
    return ejecutable(python) && existsSync(trabajadores) ? { python, trabajadores } : null
  } catch {
    return null
  }
}

export function buscarProgramas({ env, home, empaquetada, recursos, repo }: DeDonde): Programas {
  if (empaquetada) {
    const instalado = loInstalado(env, home)
    const en = (...p: string[]) => (recursos === '' ? null : join(recursos, ...p))
    const si = (r: string | null) => (r !== null && existsSync(r) ? r : null)
    const talos = si(en('talos'))
    return {
      talos, talosMcp: si(en('talos-mcp')), habilidad: si(en('skill', 'SKILL.md')), ejecutores: null,
      // El Python no va en el paquete: lo pone «talos setup», con su copia de los trabajadores.
      python: instalado?.python ?? null, trabajadores: instalado?.trabajadores ?? null, path: talos ? [dirname(talos)] : [],
    }
  }
  /** Una variable puesta manda, aunque lo que nombre no esté: entonces, ninguno (no se coge otro sin decirlo). */
  const de = (variable: string, vale: (r: string) => boolean, candidatos: string[]): string | null => {
    const dada = env[variable]
    return (dada === undefined ? candidatos : [dada]).find((r) => isAbsolute(r) && vale(r)) ?? null
  }
  const compilado = (nombre: string) => ['release', 'debug'].map((p) => join(repo, 'core', 'target', p, nombre))
  const talosMcp = de('TALOS_MCP_BIN', existsSync, compilado('talos-mcp'))
  // `talos` es el que se compiló con ese `talos-mcp`: los dos hablan con la misma carpeta de estado.
  const talos = de('TALOS_BIN', ejecutable, [...(talosMcp ? [join(dirname(talosMcp), 'talos')] : []), ...compilado('talos')])
  const python = de('TALOS_PYTHON', ejecutable, [join(repo, '.venv', 'bin', 'python')])
  const trabajadores = de('TALOS_WORKERS', existsSync, [join(repo, 'workers')])
  return {
    talos, talosMcp, habilidad: de('TALOS_SKILL', esFichero, [join(repo, 'skill', 'SKILL.md')]),
    ejecutores: de('TALOS_EXECUTORS', esFichero, [join(repo, 'workers', 'ejecutores.ejemplo.json')]), python, trabajadores,
    path: [...(talos ? [dirname(talos)] : []), ...(python ? [dirname(python)] : [])],
  }
}

/** Un programa ejecutable del PATH, o null. */
export const enElPath = (nombre: string, PATH: string | undefined): string | null =>
  (PATH ?? '').split(delimiter).filter((d) => isAbsolute(d)).map((d) => join(d, nombre)).find(ejecutable) ?? null

/** El PATH con esas carpetas delante. */
export const conDelante = (path: readonly string[], PATH: string | undefined): string => [...path, ...(PATH ? [PATH] : [])].join(delimiter)

/**
 * La carpeta de estado cuando el proyecto se abre sin ninguna: la misma que usan `talos` y `talos-mcp`
 * (`core/talos-nucleo/src/rutas.rs`): `$TALOS_STATE`, `$XDG_STATE_HOME/talos` o `~/.local/state/talos`.
 */
export function estadoDeSerie(env: Entorno, home: string): string {
  if (env.TALOS_STATE && isAbsolute(env.TALOS_STATE)) return resolve(env.TALOS_STATE)
  if (env.XDG_STATE_HOME && isAbsolute(env.XDG_STATE_HOME)) return join(env.XDG_STATE_HOME, 'talos')
  return join(home, '.local', 'state', 'talos')
}

/** Lo que el motor monta en su encierro para la terminal del agente, y qué queda dentro. */
export interface ParaElEncierro extends ProgramasDelEncierro {
  /** ¿Están dentro el `python3` de TALOS (con CadQuery) y la orden `talos`? */
  python: boolean
  talos: boolean
  /** Por qué no está el Python de TALOS (para decírselo a la persona); null si está. */
  sinPython: string | null
}

const real = (r: string): string | null => {
  try {
    return realpathSync(r)
  } catch {
    return null
  }
}

/** Los saltos de enlace desde `r` hasta el fichero de verdad (r incluido), cada uno como ruta absoluta sin resolver. */
function saltos(r: string): string[] {
  const v: string[] = []
  let p = r
  for (let i = 0; i < 40; i++) {
    v.push(p)
    try {
      if (!lstatSync(p).isSymbolicLink()) return v
      const a = readlinkSync(p)
      p = isAbsolute(a) ? a : resolve(dirname(p), a)
    } catch {
      return v
    }
  }
  return v
}

/**
 * Lo que el motor monta en su encierro (solo lectura) para que la terminal del agente tenga el Python de TALOS y la orden `talos`
 * (D-276, D-279): la carpeta de `talos`; la carpeta raíz del entorno de Python (la del venv, o la `python/` del de «talos
 * preparar», que es autónomo), no solo su `bin/`; y, si es un venv cuyo intérprete está fuera del sistema, también el prefijo de
 * ese intérprete. Rutas reales; `path`, sus `bin/` (primero la de `talos`). Lo que ya está dentro (el sistema, el proyecto) no se
 * monta otra vez, y lo que el motor no montaría (`problemaDeCarpetaDePrograma`), tampoco: ese programa no está.
 *
 * Un venv cuyo intérprete llega por una carpeta que es un enlace (el `home` de los venv de uv desde 0.8) no se puede poner:
 * dentro, el enlace no existiría y `python3` sería, sin decirlo, el del sistema. Se dice por qué en `sinPython`.
 */
export function paraElEncierro(p: { python: string | null; talos: string | null }, v: Vetadas): ParaElEncierro {
  const montar: string[] = []
  const path: string[] = []
  const proyecto = real(v.proyecto) ?? v.proyecto
  /** ¿Se ve dentro? Lo de fuera del sistema y del proyecto se apunta en `en` para montar si se puede; si no, por qué. */
  const poner = (d: string, en: string[]): string | null => {
    const r = real(d)
    if (r === null) return tr('resto.prog.noExiste', { ruta: d })
    if (YA_DENTRO.some((s) => dentroDe(r, s)) || dentroDe(r, proyecto) || [...montar, ...en].some((m) => dentroDe(r, m))) return null
    const no = problemaDeCarpetaDePrograma(r, v)
    if (no !== null) return tr('resto.prog.noMonta', { ruta: r, motivo: no })
    en.push(r)
    return null
  }
  /**
   * ¿La carpeta de esta ruta existe dentro igual que fuera? En el sistema, sí (dentro es el mismo); si no, tiene que estar montada
   * (o en el proyecto) y no pasar por un enlace: dentro, el enlace no existiría.
   */
  const seVe = (r: string, montadas: string[]): string | null => {
    const d = dirname(r)
    if (YA_DENTRO.some((s) => dentroDe(d, s))) return null
    const rd = real(d)
    if (rd !== d) return tr('resto.prog.enlace', { ruta: d, destino: rd ?? '?' })
    return [proyecto, ...montadas].some((m) => dentroDe(d, m)) ? null : tr('resto.prog.noSeMonta', { ruta: d })
  }

  let talos = false
  if (p.talos) {
    const d = real(dirname(p.talos))
    const t = real(p.talos)
    if (d !== null && t !== null && dentroDe(t, d) && poner(d, montar) === null) {
      talos = true
      path.push(d)
    }
  }

  let sinPython: string | null = null
  if (!p.python) sinPython = tr('resto.prog.noSeEncuentra')
  else {
    const bin = real(dirname(p.python))
    const interprete = real(p.python)
    if (bin === null || interprete === null) sinPython = tr('resto.prog.noSeEncuentraRuta', { ruta: p.python })
    else {
      // La carpeta raíz del entorno y, si es un venv cuyo intérprete está fuera del sistema, el prefijo de ese intérprete.
      const suyas: string[] = []
      sinPython = poner(dirname(bin), suyas) ?? poner(dirname(dirname(interprete)), suyas)
      // Un venv: su `bin/python` es un enlace al intérprete de verdad, y Python busca su biblioteca desde el `home` de `pyvenv.cfg`:
      // cada salto y ese `home` tienen que existir dentro por los mismos caminos.
      const cfg = join(dirname(bin), 'pyvenv.cfg')
      const home = existsSync(cfg) ? (/^\s*home\s*=\s*(.+?)\s*$/m.exec(readFileSync(cfg, 'utf8'))?.[1] ?? null) : null
      const nombres = [basename(p.python), 'python3'].map((n) => join(bin, n)).filter((x) => existsSync(x))
      for (const x of [...nombres.flatMap((n) => saltos(n).slice(1)), ...(home ? [join(home, 'python')] : [])]) sinPython ??= seVe(x, [...montar, ...suyas])
      if (sinPython === null) {
        montar.push(...suyas)
        path.push(bin)
      }
    }
  }
  return {
    montar, path: [...new Set(path)], python: sinPython === null, talos,
    sinPython: sinPython === null ? null : tr('resto.prog.sinPython', { motivo: sinPython }),
  }
}
