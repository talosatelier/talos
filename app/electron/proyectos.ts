// «Abrir otro proyecto»: qué carpeta vale como proyecto o como estado, la carpeta de estado por convención y la lista
// de recientes que guarda el proceso principal. Se prueba sin Electron.
//
// La página nunca manda una ruta: la ruta sale del diálogo del sistema o de esta lista, y la página solo puede nombrar
// una entrada por su `id` (que se calcula aquí, no se cree del fichero).

import { spawn, type ChildProcess } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, existsSync, mkdirSync, openSync, readdirSync, readSync, realpathSync, statSync } from 'node:fs'
import { dirname, isAbsolute, join, relative, sep } from 'node:path'
import { escribirDeGolpe, leerFicheroNormal } from './fichero.ts'
import { t } from '../src/idioma/idioma.ts'

/** De qué carpeta se habla en los textos. */
type QueCarpeta = 'proyecto' | 'encargo' | 'estado'
const CARPETA = { proyecto: 'principal.carpeta.proyecto', encargo: 'principal.carpeta.encargo', estado: 'principal.carpeta.estado' } as const

export const FORMATO_RECIENTES = 'talos-ventana-recientes/1'
export const MAX_RECIENTES = 8
export const FICHERO_RECIENTES = 'recientes.json'
const MAX_BYTES_RECIENTES = 256 * 1024
/** Lo que se lee de cada .json de la raíz para ver si es un conjunto (el campo `formato` va al principio). */
const LEER_BYTES = 256 * 1024

/** `earlier`: it is a project from an earlier TALOS, and this is its real folder: a copy of it can be converted. */
export type Comprobado = { ok: true; carpeta: string } | { ok: false; texto: string; earlier?: string }

function carpetaDeVerdad(ruta: string, que: QueCarpeta): Comprobado {
  const carpeta = t(CARPETA[que])
  if (typeof ruta !== 'string' || ruta === '' || !isAbsolute(ruta)) return { ok: false, texto: t('principal.carpeta.noAbsoluta', { carpeta }) }
  let real: string
  try {
    real = realpathSync(ruta)
  } catch {
    return { ok: false, texto: t('principal.carpeta.noExiste', { carpeta, ruta }) }
  }
  try {
    if (!statSync(real).isDirectory()) return { ok: false, texto: t('principal.carpeta.noEsCarpeta', { ruta }) }
  } catch {
    return { ok: false, texto: t('principal.carpeta.noSeLee', { carpeta, ruta }) }
  }
  return { ok: true, carpeta: real }
}

/** ¿Es un conjunto de TALOS? Se mira solo el principio del fichero: `"format": "talos-assembly/1"`. */
function esConjunto(f: string): boolean {
  let fd: number | null = null
  try {
    fd = openSync(f, 'r')
    const b = Buffer.alloc(LEER_BYTES)
    const n = readSync(fd, b, 0, LEER_BYTES, 0)
    const texto = b.subarray(0, n).toString('utf8')
    if (n < LEER_BYTES) {
      const j = JSON.parse(texto) as { format?: unknown } | null
      return !!j && typeof j === 'object' && j.format === 'talos-assembly/1'
    }
    return /"format"\s*:\s*"talos-assembly\/1"/.test(texto)
  } catch {
    return false
  } finally {
    if (fd !== null) closeSync(fd)
  }
}

/**
 * Una carpeta vale como proyecto si existe y tiene en su raíz algún `.json` con formato `talos-assembly/1`, o la hoja que
 * pone «Encargo nuevo» (`PROJECT.md` con `stages/`): a un diseño empezado todavía le falta su conjunto.
 */
export function comprobarProyecto(ruta: string): Comprobado {
  const c = carpetaDeVerdad(ruta, 'proyecto')
  if (!c.ok) return c
  let nombres: string[]
  if (empezadoConEncargo(c.carpeta)) return c
  try {
    nombres = readdirSync(c.carpeta, { withFileTypes: true }).filter((d) => d.isFile() && d.name.endsWith('.json')).map((d) => d.name).sort()
  } catch {
    return { ok: false, texto: t('principal.carpeta.noSeLee', { carpeta: t('principal.carpeta.proyecto'), ruta }) }
  }
  if (!nombres.some((n) => esConjunto(join(c.carpeta, n)))) {
    if (esDeAntes(c.carpeta, nombres)) return { ok: false, texto: t('principal.carpeta.proyectoViejo', { ruta }), earlier: c.carpeta }
    return { ok: false, texto: t('principal.carpeta.noEsProyecto', { ruta }) }
  }
  return c
}

/** Was it made before the files of TALOS had their names in English? It is a project, but it has to be converted. */
function esDeAntes(carpeta: string, nombres: string[]): boolean {
  if (existsSync(join(carpeta, 'PROYECTO.md')) && existsSync(join(carpeta, 'etapas'))) return true // old names
  return nombres.some((n) => {
    const l = leerFicheroNormal(join(carpeta, n), LEER_BYTES)
    return l.tipo === 'texto' && /"formato"\s*:\s*"talos-conjunto\/1"/.test(l.texto) // old names
  })
}

function empezadoConEncargo(carpeta: string): boolean {
  try {
    return statSync(join(carpeta, 'PROJECT.md')).isFile() && statSync(join(carpeta, 'stages')).isDirectory()
  } catch {
    return false
  }
}

/** ¿No tiene nada a la vista? (Lo oculto no cuenta: un `.git` recién hecho, lo que deja el sistema.) */
export function estaVacia(carpeta: string): boolean {
  try {
    return readdirSync(carpeta).every((n) => n.startsWith('.'))
  } catch {
    return false
  }
}

/**
 * Una carpeta para un encargo nuevo: cualquiera que exista, vacía o no. Menos la personal, o una que la tenga dentro: el
 * agente escribe en la carpeta del proyecto, y ahí estaría todo lo de la persona.
 */
export function comprobarNuevo(ruta: string, home: string): Comprobado {
  const c = carpetaDeVerdad(ruta, 'encargo')
  if (!c.ok) return c
  let casa = home
  try {
    casa = realpathSync(home)
  } catch {
    // sin carpeta personal en el disco: se compara con la ruta
  }
  if (dentro(casa, c.carpeta)) return { ok: false, texto: t('principal.carpeta.personal', { ruta }) }
  return c
}

/** La carpeta de estado de serie de TALOS, creada si falta. */
export function estadoDeSerieListo(serie: string, proyecto: string): Comprobado {
  try {
    mkdirSync(join(serie, 'jobs'), { recursive: true, mode: 0o700 })
  } catch {
    return { ok: false, texto: t('principal.carpeta.noCreaEstado', { ruta: serie }) }
  }
  return comprobarEstado(serie, proyecto)
}

/**
 * ¿Está `a` dentro de `b` (o es la misma)? Por partes de la ruta, como `Path::starts_with` del servidor
 * (`arranque.rs`): una carpeta que se llama `..algo` o `...` dentro de `b` está dentro.
 */
const dentro = (a: string, b: string) => {
  const r = relative(b, a)
  return r === '' || (r !== '..' && !r.startsWith(`..${sep}`) && !isAbsolute(r))
}

/** Una carpeta vale como estado si existe, tiene `jobs/` y no está dentro del proyecto (ni al revés). */
export function comprobarEstado(estado: string, proyecto: string): Comprobado {
  const c = carpetaDeVerdad(estado, 'estado')
  if (!c.ok) return c
  let p = proyecto
  try {
    p = realpathSync(proyecto)
  } catch {
    // el proyecto ya se comprobó aparte
  }
  if (dentro(c.carpeta, p) || dentro(p, c.carpeta)) return { ok: false, texto: t('principal.carpeta.dentro') }
  try {
    if (!statSync(join(c.carpeta, 'jobs')).isDirectory()) throw new Error()
  } catch {
    return { ok: false, texto: t('principal.carpeta.noEsEstado', { ruta: estado }) }
  }
  return c
}

/** La carpeta `estado` junto al proyecto (`<parent>/state`), si vale; si no, ninguna. */
export function estadoPorConvencion(proyecto: string): string | null {
  const r = comprobarEstado(join(dirname(proyecto), 'state'), proyecto)
  return r.ok ? r.carpeta : null
}

export interface Reciente {
  id: string
  proyecto: string
  estado: string | null
  /** Cuándo se abrió por última vez (ISO). */
  abierto: string
}

export function idDeReciente(proyecto: string, estado: string | null): string {
  return createHash('sha256').update(`${proyecto}\0${estado ?? ''}`).digest('hex').slice(0, 16)
}

/** Pone el proyecto el primero (quitando el que hubiera del mismo proyecto) y deja como mucho MAX_RECIENTES. */
export function anadirReciente(lista: readonly Reciente[], proyecto: string, estado: string | null, ahora: string): Reciente[] {
  const nuevo: Reciente = { id: idDeReciente(proyecto, estado), proyecto, estado, abierto: ahora }
  return [nuevo, ...lista.filter((r) => r.proyecto !== proyecto)].slice(0, MAX_RECIENTES)
}

/** La entrada con ese id, o null. Solo un id de la lista abre algo: una ruta u otra cosa, nada. */
export function buscarReciente(lista: readonly Reciente[], id: unknown): Reciente | null {
  if (typeof id !== 'string' || !/^[0-9a-f]{16}$/.test(id)) return null
  return lista.find((r) => r.id === id) ?? null
}

/** ¿Sigue la carpeta en el disco? `'no_contesta'`: el disco no respondió a tiempo (no se sabe). */
export type EnDisco = boolean | 'no_contesta'

/** Los procesos de `mirarCarpeta` que no han salido: se matan al salir la app (uno colgado no la sobrevive). */
const mirandoVivos = new Set<ChildProcess>()
let matarAlSalir = false

/**
 * Mira si `ruta` es una carpeta, en otro proceso (`test -d`) y con plazo. Un disco que no contesta (de red caído, un
 * montaje FUSE parado) deja colgado a quien lo mire: no puede ser el proceso principal (no abriría la ventana) ni sus
 * hilos de fondo (con varios colgados no leería ni la página). Pasado el plazo, `'no_contesta'` (nunca «no está») y el
 * proceso se mata; si ni así sale, se queda colgado él solo. `alSalir`: cuando ese proceso ha salido de verdad.
 */
export function mirarCarpeta(ruta: string, plazoMs: number, alSalir: () => void = () => undefined): Promise<EnDisco> {
  return new Promise((resolver) => {
    let plazo: NodeJS.Timeout | undefined
    let dicho = false
    let salido = false
    const decir = (r: EnDisco) => {
      if (dicho) return
      dicho = true
      clearTimeout(plazo)
      resolver(r)
    }
    let hijo: ChildProcess | undefined
    const salir = () => {
      if (salido) return
      salido = true
      if (hijo) mirandoVivos.delete(hijo)
      alSalir()
    }
    try {
      hijo = spawn('test', ['-d', ruta], { stdio: 'ignore' })
    } catch {
      decir('no_contesta')
      salir()
      return
    }
    mirandoVivos.add(hijo)
    if (!matarAlSalir) {
      matarAlSalir = true
      process.once('exit', () => {
        for (const h of mirandoVivos) h.kill('SIGKILL')
      })
    }
    plazo = setTimeout(() => {
      decir('no_contesta')
      hijo.kill('SIGKILL')
    }, plazoMs)
    hijo.on('error', () => {
      decir('no_contesta')
      salir()
    })
    hijo.on('exit', (codigo) => {
      // 1: no es una carpeta (borrada, un fichero, sin permiso para llegar): no está.
      decir(codigo === 0 ? true : codigo === 1 ? false : 'no_contesta')
      salir()
    })
  })
}

const esReciente = (x: unknown): x is Reciente => {
  if (!x || typeof x !== 'object') return false
  const r = x as Record<string, unknown>
  return typeof r.proyecto === 'string' && isAbsolute(r.proyecto) && (r.estado === null || (typeof r.estado === 'string' && isAbsolute(r.estado)))
    && typeof r.abierto === 'string' && typeof r.id === 'string' && r.id === idDeReciente(r.proyecto, r.estado as string | null)
}

/** Lo que dice el fichero de recientes; si está roto o es de otra versión, ninguno (no es nada que no se recupere solo). */
export function leerRecientes(texto: string | null): Reciente[] {
  if (texto === null) return []
  try {
    const j = JSON.parse(sinBom(texto)) as { formato?: unknown; recientes?: unknown }
    if (!j || j.formato !== FORMATO_RECIENTES || !Array.isArray(j.recientes)) return []
    return j.recientes.filter(esReciente).map((r) => ({ id: r.id, proyecto: r.proyecto, estado: r.estado, abierto: r.abierto })).slice(0, MAX_RECIENTES)
  } catch {
    return []
  }
}

/** Un BOM al principio (lo ponen algunos editores) no cuenta. */
const sinBom = (t: string) => (t.charCodeAt(0) === 0xfeff ? t.slice(1) : t)

/** Los recientes del disco, o null si no hay fichero o no se entiende (lo que no es un fichero normal no se lee). */
function recientesDelDisco(dir: string): Reciente[] | null {
  const l = leerFicheroNormal(join(dir, FICHERO_RECIENTES), MAX_BYTES_RECIENTES)
  if (l.tipo !== 'texto') return null
  try {
    const j = JSON.parse(sinBom(l.texto)) as { formato?: unknown } | null
    if (!j || j.formato !== FORMATO_RECIENTES) return null
  } catch {
    return null
  }
  return leerRecientes(l.texto)
}

export function cargarRecientes(dir: string): Reciente[] {
  return recientesDelDisco(dir) ?? []
}

export function guardarRecientes(dir: string, lista: readonly Reciente[]): void {
  mkdirSync(dir, { recursive: true })
  escribirDeGolpe(join(dir, FICHERO_RECIENTES), `${JSON.stringify({ formato: FORMATO_RECIENTES, recientes: lista }, null, 2)}\n`)
}

/**
 * Pone el proyecto el primero de los recientes y los guarda. Se añade a lo que diga el disco (si se entiende; si no, a
 * los de `memoria`), por si otro proceso lo cambió desde que se leyó. Devuelve la lista nueva; lanza si no se puede
 * escribir (la lista nueva queda en `error.lista`).
 */
export function apuntarReciente(dir: string, memoria: readonly Reciente[], proyecto: string, estado: string | null, ahora: string): Reciente[] {
  const lista = anadirReciente(recientesDelDisco(dir) ?? memoria, proyecto, estado, ahora)
  try {
    guardarRecientes(dir, lista)
  } catch (e) {
    throw Object.assign(e as Error, { lista })
  }
  return lista
}
