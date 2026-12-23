// La copia de trabajo de cada orden de terminal (S1; corrige D-232 y D-249). La orden no escribe en el proyecto: corre en `bwrap`
// con una copia privada del proyecto montada en su misma ruta, y al acabar vuelve al proyecto solo lo que ella cambió en la copia
// y se puede traer. Así nada de lo que la persona haga mientras tanto se borra (solo se borra lo que la orden borró), y la orden
// no puede dejar en el proyecto nada que git, un editor u otro agente ejecuten después fuera del encierro.
//
// 1. `preparar`: se mira el proyecto entero sin seguir enlaces (la «instantánea»: tipo, inodo, tamaño, mtime y ctime de cada
//    cosa) y se copia a `<datos>/copias/<pid>-<arranque>-<azar>/p` (reflink si el disco lo tiene; mtime conservado: `make` ve
//    lo mismo). Lo protegido del primer nivel que existe (`.git`…) no se copia: el encierro monta el del proyecto en solo lectura.
//    Si el proyecto pasa de los topes, la orden corre con el proyecto en solo lectura y se dice (nunca sin terminal).
// 2. La orden corre con la copia en escritura (`encierro.ts`). Al acabar `bwrap`, dentro ya no queda nada vivo: la copia está
//    quieta y se recorre sin carreras.
// 3. `traer`: lo que cambió en la copia respecto a como se copió se aplica al proyecto con estas reglas:
//    - Ficheros normales, carpetas y enlaces que apuntan dentro del proyecto, sin pasar por otro enlace, a algo que se podría
//      traer (`.venv/lib64 → lib`, `node_modules/.bin/x`); nunca enlaces a fuera ni a lo protegido, fifos, sockets ni dispositivos.
//    - Nunca nada con un trozo del camino protegido en cualquier nivel (`permisos.ts`: `.git`, `.claude`, `.vscode`…), con un
//      nombre que no es UTF-8 limpio, un fichero llamado HEAD, nada dentro de una carpeta que tiene HEAD (en el proyecto o en la
//      copia: así no se completa ni se cambia un repositorio desnudo; `head/` carpeta no cuenta), nada detrás de un enlace
//      protegido del proyecto ni lo que nombra la configuración de git de los repositorios de encima del proyecto, del proyecto y
//      de los de dentro (`core.hooksPath`, `include.path`…, también con otras mayúsculas), y nada debajo de lo que no se pudo copiar.
//    - Si la persona (u otro agente) cambió ese camino en el proyecto mientras tanto (difiere de la instantánea), no se pisa: se
//      queda lo suyo y se dice. Una carpeta que la persona quitó no se vuelve a crear.
//    - Nunca se quita del proyecto un contenido que no haya llegado entero a otro sitio del proyecto: primero llega lo nuevo; si
//      algo con datos no llega (rechazo, conflicto, error, disco lleno, algo ilegible en la copia), no se cambia ni se borra nada
//      de lo que ya estaba, y se dice qué. Si todo llega, se cambia lo que ya estaba y se borra lo que la orden borró (si la
//      persona no lo ha tocado), apartando antes lo de antes; si algo de eso falla, se deshace. Se dice qué se ha borrado.
//    - Se escribe abriendo cada carpeta desde la raíz sin seguir enlaces (`/proc/self/fd/N/nombre` con O_NOFOLLOW: como openat),
//      en un temporal y luego con un enlace que no pisa nada; lo que se sustituye o se borra se aparta a la carpeta de trabajo de
//      la vuelta y se vuelve a mirar, para no pisar un guardado de la persona en ese instante. Al final, un `syncfs` y fuera lo
//      apartado. Permisos: rwx del fichero, nunca setuid/setgid ni escritura para otros.
// 4. Parada por la persona, no se trae nada (`herramientas.ts`). Si el motor muere a mitad de la vuelta, el diario de la copia dice
//    cómo dejar el proyecto como estaba: `limpiarCopias` lo hace al arrancar, guarda la copia y lo dice.

import { execFileSync } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import {
  chmodSync, closeSync, constants as K, copyFileSync, existsSync, fchmodSync, fstatSync, fsyncSync, futimesSync, linkSync, lstatSync, mkdirSync,
  mkdtempSync, openSync, readdirSync, readFileSync, readlinkSync, readSync, realpathSync, renameSync, rmdirSync, rmSync, symlinkSync, unlinkSync, utimesSync,
  writeFileSync, writeSync, type BigIntStats,
} from 'node:fs'
import { rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { miles, numero, t as tr, type ClaveSimple } from '../../src/idioma/idioma.ts'
import { PROTEGIDAS_EN_EL_PROYECTO } from './encierro.ts'
import { debajoPlegado, dentroDe, esHead, ilegiblePeligrosa, nombradoPorGit, nombreLimpio, nombreProtegido, plegar, rutaAbierta, TOPE_TROZOS, VUELTA } from './permisos.ts'

/** Como mucho, entradas del proyecto (y de la copia al acabar). Pasado, la orden corre en solo lectura o no se trae nada. */
export const TOPE_ENTRADAS = 200_000
/** Como mucho, bytes de ficheros que se copian (y que se traen al acabar). */
export const TOPE_BYTES = 2 * 1024 ** 3

type Tipo = 'f' | 'd' | 'l' | 'o'
interface Ficha {
  tipo: Tipo
  ino: bigint
  tam: bigint
  mtime: bigint
  ctime: bigint
  modo: number
}

const ficha = (s: BigIntStats): Ficha => ({
  tipo: s.isFile() ? 'f' : s.isDirectory() ? 'd' : s.isSymbolicLink() ? 'l' : 'o',
  ino: s.ino,
  tam: s.size,
  mtime: s.mtimeNs,
  ctime: s.ctimeNs,
  modo: Number(s.mode & 0o7777n),
})

// Las rutas van como bytes: la clave es la ruta relativa en latin1 (un carácter por byte, sin pérdida); '' es la raíz.
const B = (k: string): Buffer => Buffer.from(k, 'latin1')
const BARRA = Buffer.from('/')
const unir = (raiz: Buffer, k: string): Buffer => (k === '' ? raiz : Buffer.concat([raiz, BARRA, B(k)]))
const hijo = (k: string, n: Buffer): string => (k === '' ? n.toString('latin1') : `${k}/${n.toString('latin1')}`)
const padre = (k: string): string => (k.includes('/') ? k.slice(0, k.lastIndexOf('/')) : '')
const debajo = (k: string, de: string): boolean => de === '' || k === de || k.startsWith(`${de}/`)
const enFd = (fd: number, nombre: string): Buffer => Buffer.concat([Buffer.from(`/proc/self/fd/${fd}/`), B(nombre)])
const lstatB = (p: Buffer): BigIntStats | null => {
  try {
    return lstatSync(p, { bigint: true })
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ENOENT') return null
    throw e
  }
}

/** Cómo se enseña una ruta: UTF-8 si lo es; los bytes que no, y los de control, como \xNN (nunca un salto de línea de verdad). */
export function mostrar(k: string): string {
  const b = B(k)
  const t = b.toString('utf8')
  const limpio = Buffer.from(t, 'utf8').equals(b) ? t : [...b].map((x) => (x < 0x80 ? String.fromCharCode(x) : `\\x${x.toString(16).padStart(2, '0')}`)).join('')
  return limpio.replace(/[\u0000-\u001f\u007f\u2028\u2029]/gu, (c) => `\\x${c.charCodeAt(0).toString(16).padStart(2, '0')}`)
}

interface Recorrido {
  orden: [string, Ficha][]
  mapa: Map<string, Ficha>
  /** Carpetas que no se han podido leer: lo de debajo no se conoce. */
  opacas: string[]
  /** Entradas que no se han podido mirar (ruta demasiado larga, sin permiso de mirar): tampoco se conocen. */
  raras: string[]
  bytes: bigint
  pasado: boolean
}

/**
 * Recorre `raiz` sin seguir enlaces, con nombres en bytes. `saltar`: carpetas en las que no se entra. `arreglar` (solo en la copia,
 * que es del motor y está quieta): a una carpeta sin rwx para su dueño se le pone, para ver todo lo que dejó la orden.
 */
function recorrer(raiz: Buffer, o: { saltar?: (k: string) => boolean; arreglar?: boolean; tope: number; topeBytes?: bigint }): Recorrido {
  const r: Recorrido = { orden: [], mapa: new Map(), opacas: [], raras: [], bytes: 0n, pasado: false }
  if (o.arreglar) {
    try {
      const s = lstatSync(raiz)
      if ((s.mode & 0o700) !== 0o700) chmodSync(raiz, (s.mode & 0o7777) | 0o700)
    } catch {
      // se ve abajo
    }
  }
  const pila: string[] = ['']
  while (pila.length > 0) {
    const k = pila.pop()!
    let nombres: Buffer[]
    try {
      nombres = readdirSync(unir(raiz, k), { encoding: 'buffer' })
    } catch {
      r.opacas.push(k)
      continue
    }
    for (const n of nombres) {
      const kk = hijo(k, n)
      const p = unir(raiz, kk)
      let s: BigIntStats
      try {
        s = lstatSync(p, { bigint: true })
      } catch {
        r.raras.push(kk)
        continue
      }
      const f = ficha(s)
      if (o.arreglar && f.tipo === 'd' && (f.modo & 0o700) !== 0o700) {
        try {
          chmodSync(p, f.modo | 0o700)
        } catch {
          r.raras.push(kk)
          continue
        }
      }
      r.orden.push([kk, f])
      r.mapa.set(kk, f)
      if (f.tipo === 'f') r.bytes += f.tam
      if (r.orden.length > o.tope || (o.topeBytes !== undefined && r.bytes > o.topeBytes)) {
        r.pasado = true
        return r
      }
      if (f.tipo === 'd' && !o.saltar?.(kk)) pila.push(kk)
    }
  }
  return r
}

// ------------------------------------------------------------------------------------------------------------ preparar

const mib = (b: number): string => (b >= 1024 ** 3 ? `${(b / 1024 ** 3).toLocaleString('en-US')} GiB` : `${Math.round(b / 1024 ** 2).toLocaleString('en-US')} MiB`)
const cuanto = (t: Topes): string => `${t.entradas.toLocaleString('en-US')} entries or ${mib(t.bytes)}`

/** Lo que hace falta para traer lo de una orden. */
export interface Preparada {
  /** La carpeta de esta copia (con su diario); se quita con `quitar`. */
  dir: string
  /** La copia, que va en escritura en la ruta del proyecto. */
  copia: string
  proyecto: string
  r0: Recorrido
  c0: Map<string, Ficha>
  /** Lo protegido del primer nivel que no se ha copiado (va el del proyecto, en solo lectura). */
  montadas: Set<string>
  /** Ficheros que no se han podido copiar (la orden no los ve; no se pisan). */
  sinCopiar: string[]
  topes: Topes
}

export interface Topes {
  entradas: number
  bytes: number
}

/** Por qué no se copia. `cerrado`: tampoco se sabe qué ejecutaría git, así que escribir y editar tampoco cambian nada. */
export type NoSeCopia = { no: string; cerrado?: true }

let ARRANQUE: string | null = null
/** El instante en que arrancó un proceso (campo 22 de /proc/<pid>/stat): con el pid, distingue un proceso vivo de otro que reusa el número. */
function arranqueDe(pid: number): string | null {
  try {
    const t = readFileSync(`/proc/${pid}/stat`, 'latin1')
    return t.slice(t.lastIndexOf(')') + 2).split(' ')[19] ?? null
  } catch {
    return null
  }
}

const MARCA = '.talos-copia'
const NOMBRE_COPIA = /^(\d+)-(\d+)-[0-9a-f]{16}$/

let baseDePrueba: string | null = null
/** Donde van las copias si quien llama no lo dice (pruebas que montan el entorno a mano): una carpeta propia y nueva en /tmp. */
function baseCopias(dada: string | undefined): string {
  if (dada) return dada
  baseDePrueba ??= mkdtempSync(join(tmpdir(), 'talos-copias-'))
  return baseDePrueba
}

/**
 * Hace la instantánea y la copia. Si el proyecto pasa de los topes o no se puede copiar, `{ no }` con el motivo en llano (la
 * orden corre entonces con el proyecto en solo lectura).
 */
export function preparar(proyecto: string, base?: string, topes: Topes = { entradas: TOPE_ENTRADAS, bytes: TOPE_BYTES }): Preparada | NoSeCopia {
  try {
    return prepararYa(proyecto, base, topes)
  } catch (e) {
    return { no: `the copy could not be prepared (${porque(e)})` }
  }
}

function prepararYa(proyecto: string, base: string | undefined, topes: Topes): Preparada | NoSeCopia {
  const raiz = Buffer.from(proyecto)
  const b0 = resolve(baseCopias(base))
  const realProyecto = realpathSync(proyecto)
  // La copia nunca dentro del proyecto (se copiaría a sí misma; p. ej. con la carpeta personal como proyecto) ni al revés; se mira
  // antes de crear nada (para no dejar carpetas en el proyecto) y otra vez con la ruta real.
  const cruzadas = (b: string) => dentroDe(b, realProyecto) || dentroDe(realProyecto, b)
  const dentro = { no: 'the folder of the engine copies is inside the project' }
  if (cruzadas(b0)) return dentro
  mkdirSync(b0, { recursive: true, mode: 0o700 })
  const realBase = realpathSync(b0)
  if (cruzadas(realBase)) return dentro
  const montadas = new Set<string>()
  for (const n of PROTEGIDAS_EN_EL_PROYECTO) {
    const s = lstatB(unir(raiz, n))
    if (s && (s.isDirectory() || s.isFile())) montadas.add(n)
  }
  // Lo que dejó apartado una vuelta anterior (`.talos-vuelta-*`, en la raíz) no se copia: la orden no lo ve ni lo toca.
  const deVuelta = (k: string) => !k.includes('/') && plegar(B(k).toString('utf8')).startsWith(VUELTA)
  const r0 = recorrer(raiz, { saltar: (k) => montadas.has(k) || deVuelta(k), tope: topes.entradas, topeBytes: BigInt(topes.bytes) })
  if (r0.pasado) return { no: `the project is over what is copied for each command (${cuanto(topes)})` }
  // Una carpeta que no se deja leer y en la que la persona puede correr git (suya, o en la que se puede entrar) puede tener un
  // repositorio cuya configuración nombra cosas de fuera de ella (`core.hooksPath = ../../ganchos`): no se sabría qué no traer.
  const cerradas = r0.opacas.filter((k) => ilegiblePeligrosa(unir(raiz, k)))
  if (cerradas.length > 0) return { no: `there are folders that cannot be read (${cerradas.slice(0, 4).map(mostrar).join(', ')}${cerradas.length > 4 ? '…' : ''}): there is no way to know what git would run afterwards`, cerrado: true }
  // Un repositorio con un nombre que no es UTF-8: su configuración no se puede leer por su ruta (y puede nombrar cosas de fuera).
  const raro = r0.orden.find(([k, f]) => {
    const n = B(k.slice(k.lastIndexOf('/') + 1)).toString('utf8')
    return (plegar(n) === '.git' || (esHead(n) && f.tipo !== 'd')) && padre(k) !== '' && !nombreLimpio(B(padre(k)))
  })
  if (raro) return { no: `there is a repository with a name that is not UTF-8 (${mostrar(padre(raro[0]))}): there is no way to know what git would run afterwards`, cerrado: true }
  r0.orden = r0.orden.filter(([k]) => !deVuelta(k))
  let dir: string
  try {
    ARRANQUE ??= arranqueDe(process.pid) ?? '0'
    dir = join(realBase, `${process.pid}-${ARRANQUE}-${randomBytes(8).toString('hex')}`)
    mkdirSync(dir, { mode: 0o700 })
    writeFileSync(join(dir, MARCA), `${JSON.stringify({ proyecto })}\n`, { mode: 0o600 })
  } catch (e) {
    return { no: `the copy cannot be prepared (${porque(e)})` }
  }
  const copia = join(dir, 'p')
  const cRaiz = Buffer.from(copia)
  const c0 = new Map<string, Ficha>()
  const sinCopiar: string[] = []
  try {
    mkdirSync(cRaiz, { mode: 0o700 })
    for (const [k, f] of r0.orden) {
      const dst = unir(cRaiz, k)
      if (montadas.has(k)) {
        // El sitio donde el encierro monta lo del proyecto: vacío, y apuntado para que al acabar no parezca nuevo.
        if (f.tipo === 'd') mkdirSync(dst, { mode: 0o700 })
        else writeFileSync(dst, '', { mode: 0o600 })
        c0.set(k, ficha(lstatSync(dst, { bigint: true })))
        continue
      }
      try {
        if (f.tipo === 'd') mkdirSync(dst, { mode: 0o700 })
        else if (f.tipo === 'f') {
          copyFileSync(unir(raiz, k), dst, K.COPYFILE_EXCL | K.COPYFILE_FICLONE)
          const t = Number(f.mtime) / 1e9
          utimesSync(dst, t, t)
          c0.set(k, ficha(lstatSync(dst, { bigint: true })))
        } else if (f.tipo === 'l') {
          symlinkSync(readlinkSync(unir(raiz, k), { encoding: 'buffer' }), dst)
          c0.set(k, ficha(lstatSync(dst, { bigint: true })))
        }
        // fifos, sockets y dispositivos no se copian
      } catch (e) {
        const c = (e as NodeJS.ErrnoException).code
        if (c === 'ENOSPC' || c === 'EDQUOT') throw e
        sinCopiar.push(k)
      }
    }
    // Las carpetas, al final y de dentro afuera: su modo (una de solo lectura deja de serlo al acabar de llenarla) y su mtime.
    for (let i = r0.orden.length - 1; i >= 0; i--) {
      const [k, f] = r0.orden[i]!
      if (f.tipo !== 'd' || montadas.has(k)) continue
      const dst = unir(cRaiz, k)
      if (!existsSync(dst)) continue
      const t = Number(f.mtime) / 1e9
      utimesSync(dst, t, t)
      chmodSync(dst, f.modo & 0o777)
      c0.set(k, ficha(lstatSync(dst, { bigint: true })))
    }
    chmodSync(cRaiz, (lstatSync(raiz).mode & 0o777) | 0o700)
  } catch (e) {
    quitarYa(dir)
    return { no: `the project could not be copied (${porque(e)})` }
  }
  return { dir, copia, proyecto, r0, c0, montadas, sinCopiar, topes }
}

// ------------------------------------------------------------------------------------------------------------ traer

/** Lo que ha pasado al traer: para el agente (`texto`) y, si hay algo que la persona deba saber, para ella (`aviso`). */
export interface Vuelta {
  /** Ficheros nuevos o cambiados que han llegado al proyecto. */
  traidos: number
  /** Lo que se ha borrado en el proyecto (lo que la orden borró, o lo que había donde dejó algo de otro tipo). */
  borrados: string[]
  rechazados: Map<string, string[]>
  /** Lo que la persona (u otro agente) cambió en el proyecto mientras corría la orden: se queda lo suyo. */
  conflictos: string[]
  /** Lo que no se ha podido traer por el sistema (disco lleno, permisos…), con el porqué en llano. */
  errores: string[]
  noBorrados: string[]
  apartados: string[]
  pasado: string | null
  /** Qué no ha llegado, si algo con datos no ha llegado: entonces no se cambia ni se borra nada de lo que ya estaba. */
  sinQuitar: string | null
  /** Con `sinQuitar`: lo que ya estaba y la orden cambiaba, lo que borraba y lo que dejaba en su sitio (no se ha hecho). */
  sinCambiar: string[]
  sinBorrar: string[]
  sinTraer: string[]
  /** Con `sinQuitar`: lo que se había cambiado y no ha podido volver a como estaba (la persona lo cambió después; lo de antes, apartado). */
  noVueltos: string[]
  /** Lo mismo para la persona, en el idioma de la app (lo de arriba es para el modelo): rutas y porqués ya dichos. */
  persona: { pasado: string | null; sinQuitar: string | null; errores: string[]; conflictos: string[]; noBorrados: string[]; apartados: string[] }
}

/** Una ruta muy larga se enseña con su principio y su final. */
const corta = (x: string): string => (x.length <= 160 ? x : `${x.slice(0, 70)}…${x.slice(-70)}`)
const ver = (k: string): string => corta(mostrar(k))

const MOTIVO = {
  protegido: 'what git, editors or other agents would run afterwards outside the sandbox',
  encima: 'links or files in the place of a folder above what the git configuration names, nor the removal of that folder (it would change what git points to)',
  repositorio: 'a git HEAD, or anything inside a folder that has a HEAD (a repository)',
  enlace: 'links that point outside the project, through another link or to something protected (make a Python environment with `python3 -m venv --copies`, or outside the project)',
  especial: 'fifos, sockets or devices',
  nombre: 'names that are not clean UTF-8 (or with control characters)',
  camino: 'what is behind a link in the project',
  noCopiado: 'what is under something that could not be copied at the start',
  ilegible: 'what could not be read in the copy (e.g. paths longer than the system allows)',
} as const
/** Lo mismo, corto, para la persona (en su idioma). */
const PARA_PERSONA: Readonly<Record<keyof typeof MOTIVO, ClaveSimple>> = {
  protegido: 'motor.copia.que.protegido',
  encima: 'motor.copia.que.encima',
  repositorio: 'motor.copia.que.repositorio',
  enlace: 'motor.copia.que.enlace',
  especial: 'motor.copia.que.especial',
  nombre: 'motor.copia.que.nombre',
  camino: 'motor.copia.que.camino',
  noCopiado: 'motor.copia.que.noCopiado',
  ilegible: 'motor.copia.que.ilegible',
}
type Motivo = keyof typeof MOTIVO

/** Por qué ha fallado algo del sistema, en llano (sin el código en crudo). */
const PORQUE: Record<string, string> = {
  ENOSPC: 'there is no space left on the disk',
  EDQUOT: 'there is no disk quota left',
  EACCES: 'there is no permission to write there',
  EPERM: 'there is no permission to write there',
  EROFS: 'the disk is read-only',
  ENAMETOOLONG: 'the path is too long',
  EXDEV: 'it is on another disk mounted inside the project',
  EIO: 'disk read or write error',
  EMFILE: 'too many open files',
  ENFILE: 'too many open files',
  EMLINK: 'too many links or folders in that place',
  ENOENT: 'it disappeared while being brought back (another program moved or removed it)',
  EEXIST: 'something appeared in that place while it was being brought back',
  ENOTEMPTY: 'something appeared inside while it was being brought back',
  ENOTDIR: 'there is a file on the way where a folder should be',
  EBUSY: 'it is in use',
  PROYECTO_MOVIDO: 'the project has moved',
}
export const porque = (e: unknown): string => PORQUE[(e as NodeJS.ErrnoException | null)?.code ?? ''] ?? 'system error'
/** Lo mismo, para la persona (en su idioma). */
const PORQUE_PERSONA: Readonly<Record<string, ClaveSimple>> = {
  ENOSPC: 'motor.copia.porque.ENOSPC',
  EDQUOT: 'motor.copia.porque.EDQUOT',
  EACCES: 'motor.copia.porque.EACCES',
  EPERM: 'motor.copia.porque.EACCES',
  EROFS: 'motor.copia.porque.EROFS',
  ENAMETOOLONG: 'motor.copia.porque.ENAMETOOLONG',
  EXDEV: 'motor.copia.porque.EXDEV',
  EIO: 'motor.copia.porque.EIO',
  EMFILE: 'motor.copia.porque.EMFILE',
  ENFILE: 'motor.copia.porque.EMFILE',
  EMLINK: 'motor.copia.porque.EMLINK',
  ENOENT: 'motor.copia.porque.ENOENT',
  EEXIST: 'motor.copia.porque.EEXIST',
  ENOTEMPTY: 'motor.copia.porque.ENOTEMPTY',
  ENOTDIR: 'motor.copia.porque.ENOTDIR',
  EBUSY: 'motor.copia.porque.EBUSY',
  PROYECTO_MOVIDO: 'motor.copia.porque.movido',
}
export const porqueParaPersona = (e: unknown): string => tr(PORQUE_PERSONA[(e as NodeJS.ErrnoException | null)?.code ?? ''] ?? 'motor.copia.porque.otro')
/** Un tamaño en MiB o GiB, para la persona. */
const mibPersona = (b: number): string => (b >= 1024 ** 3 ? `${numero(b / 1024 ** 3, 1)} GiB` : `${miles(Math.round(b / 1024 ** 2))} MiB`)

type Estado = 'por-hacer' | 'hecho' | 'pendiente' | 'rechazado' | 'conflicto' | 'error'
interface Fallo {
  por: 'falta' | 'enlace' | 'no-carpeta'
  en: number
}

/** Las carpetas abiertas desde la raíz del proyecto, trozo a trozo y sin seguir enlaces; se reusan entre rutas seguidas. */
class Carpetas {
  private pila: { nombre: string; fd: number; ruta: string }[]
  readonly raiz: number
  constructor(proyecto: string) {
    const fd = openSync(proyecto, K.O_RDONLY | K.O_DIRECTORY)
    if (rutaAbierta(fd) !== proyecto) {
      closeSync(fd)
      throw Object.assign(new Error('the project has moved'), { code: 'PROYECTO_MOVIDO' })
    }
    this.raiz = fd
    this.pila = [{ nombre: '', fd, ruta: proyecto }]
  }

  /** El descriptor de la carpeta `partes`, o por qué no ('falta', 'enlace', 'no-carpeta') y en qué trozo (`en`, desde 0). */
  abrir(partes: string[]): number | Fallo {
    let i = 0
    while (i < this.pila.length - 1 && i < partes.length && this.pila[i + 1]!.nombre === partes[i]) i++
    while (this.pila.length - 1 > i) closeSync(this.pila.pop()!.fd)
    // Si la carpeta de arriba se ha movido entretanto (la persona), se vuelve a abrir desde la raíz.
    const arriba = this.pila.at(-1)!
    if (this.pila.length > 1 && rutaAbierta(arriba.fd) !== arriba.ruta) {
      while (this.pila.length > 1) closeSync(this.pila.pop()!.fd)
      i = 0
    }
    for (; i < partes.length; i++) {
      const de = this.pila.at(-1)!
      let fd: number
      try {
        fd = openSync(enFd(de.fd, partes[i]!), K.O_RDONLY | K.O_DIRECTORY | K.O_NOFOLLOW)
      } catch (e) {
        const c = (e as NodeJS.ErrnoException).code
        if (c === 'ENOENT') return { por: 'falta', en: i }
        const s = lstatB(enFd(de.fd, partes[i]!))
        return { por: s?.isSymbolicLink() ? 'enlace' : 'no-carpeta', en: i }
      }
      this.pila.push({ nombre: partes[i]!, fd, ruta: `${de.ruta}/${B(partes[i]!).toString('utf8')}` })
    }
    return this.pila.at(-1)!.fd
  }

  cerrar(): void {
    for (const c of this.pila) closeSync(c.fd)
    this.pila = []
  }
}

const mismo = (a: Ficha, s: BigIntStats): boolean => {
  const b = ficha(s)
  return a.tipo === b.tipo && a.ino === b.ino && a.tam === b.tam && a.mtime === b.mtime && a.ctime === b.ctime
}
/** Lo mismo salvo ctime: un renombrado (el apartado) cambia el ctime del inodo, no su contenido. */
const mismoContenido = (a: Ficha, s: BigIntStats): boolean => {
  const b = ficha(s)
  return a.tipo === b.tipo && a.ino === b.ino && a.tam === b.tam && a.mtime === b.mtime
}
const cambio = (a: Ficha, b: Ficha): boolean => a.tipo !== b.tipo || (a.tipo !== 'd' && (a.ino !== b.ino || a.tam !== b.tam || a.mtime !== b.mtime || a.ctime !== b.ctime || a.modo !== b.modo))

/**
 * La clave a la que lleva el destino de un enlace que está en la carpeta `dir` (clave), paso a paso como el núcleo: null si sale
 * del proyecto, si es el propio proyecto, o si por el camino pasa por un enlace o por algo que no es carpeta (`tipo`: lo que hay
 * en cada clave; un enlace por el que se pasa y que luego quita un `..` también cuenta: `l2/../../fuera` va adonde lleve `l2`).
 * Un `..` solo vale tras una carpeta que existe: tras algo que aún no está, el núcleo iría adonde lleve lo que se ponga ahí luego.
 */
function resolverEnlace(dir: string, destino: Buffer, proyecto: string, tipo: (k: string) => Tipo | undefined): string | null {
  const t = destino.toString('latin1')
  const pl = Buffer.from(proyecto).toString('latin1')
  let partes: string[]
  const r: string[] = []
  if (t.startsWith('/')) {
    if (!t.startsWith(`${pl}/`)) return null
    partes = t.slice(pl.length + 1).split('/')
  } else {
    partes = t.split('/')
    // La carpeta del enlace: carpetas de verdad (la copia se recorre sin seguir enlaces).
    if (dir !== '') r.push(...dir.split('/'))
  }
  const deDir = r.length
  for (let i = 0; i < partes.length; i++) {
    const x = partes[i]!
    if (x === '' || x === '.') continue
    if (x === '..') {
      if (r.length === 0) return null
      if (r.length > deDir && tipo(r.join('/')) !== 'd') return null
      r.pop()
      continue
    }
    r.push(x)
    const ti = tipo(r.join('/'))
    // Se pasa por él si queda algo detrás (también una barra final): un enlace o un fichero en medio del camino, no.
    if (i < partes.length - 1 && ti !== undefined && ti !== 'd') return null
  }
  return r.length === 0 ? null : r.join('/')
}

/** Un nombre en la carpeta de trabajo de la vuelta (`en` null) o, si la carpeta está en otro disco, en ella misma (`en`: su clave). */
interface Sitio {
  fd: number
  n: string
  en: string | null
}
/**
 * Pone `src` también en `dst` sin pisar nada: un enlace duro (falla con EEXIST si ya hay algo). En un disco sin enlaces duros
 * (exFAT, FAT) o donde el sistema no los deja, una copia que tampoco pisa (O_EXCL), con su modo y su mtime. El inodo de lo puesto
 * (`ino`: el de `src`, si ya se sabe).
 */
function ponerSinPisar(src: Buffer, dst: Buffer, ino?: bigint, copiado?: (s: BigIntStats) => void): bigint {
  try {
    linkSync(src, dst)
    return ino ?? lstatSync(src, { bigint: true }).ino
  } catch (e) {
    const c = (e as NodeJS.ErrnoException).code
    if (c !== 'EPERM' && c !== 'ENOTSUP' && c !== 'EOPNOTSUPP' && c !== 'ENOSYS' && c !== 'EMLINK') throw e
  }
  const s = lstatSync(src, { bigint: true })
  if (s.isSymbolicLink()) {
    symlinkSync(readlinkSync(src, { encoding: 'buffer' }), dst)
    return lstatSync(dst, { bigint: true }).ino
  }
  const de = openSync(src, K.O_RDONLY | K.O_NOFOLLOW)
  try {
    const a = openSync(dst, K.O_WRONLY | K.O_CREAT | K.O_EXCL | K.O_NOFOLLOW, 0o600)
    try {
      const b = Buffer.alloc(1024 * 1024)
      for (let n = readSync(de, b); n > 0; n = readSync(de, b)) for (let h = 0; h < n; ) h += writeSync(a, b, h, n - h)
      fchmodSync(a, Number(s.mode & 0o777n))
      futimesSync(a, Number(s.atimeNs) / 1e9, Number(s.mtimeNs) / 1e9)
      // Su tamaño y su mtime de verdad (el disco redondea la fecha), leídos del mismo descriptor: la huella de lo puesto.
      const f = fstatSync(a, { bigint: true })
      copiado?.(f)
      return f.ino
    } catch (e) {
      // A medias (disco lleno): fuera lo que se ha empezado a poner, que es nuestro (O_EXCL); lo de `src` sigue entero.
      if (lstatB(dst)?.ino === fstatSync(a, { bigint: true }).ino) quitarSiEsta(dst)
      throw e
    } finally {
      closeSync(a)
    }
  } finally {
    closeSync(de)
  }
}

/** Hasta qué tamaño un fichero puesto lleva en su huella un resumen del contenido (se lee entero para hacerlo). */
const TOPE_RESUMEN = 16n * 1024n * 1024n
/** Donde se lee para el resumen (uno solo: todo es síncrono). */
const LEER = Buffer.alloc(1024 * 1024)
/** Resumen del contenido de lo abierto en `fd` (sha-256, 128 bits): basta para ver una edición, no es una firma. */
function resumenFd(fd: number): string {
  const h = createHash('sha256')
  for (let n = readSync(fd, LEER, 0, LEER.length, null); n > 0; n = readSync(fd, LEER, 0, LEER.length, null)) h.update(LEER.subarray(0, n))
  return h.digest('hex').slice(0, 32)
}
/**
 * ¿Lo que hay en `ruta`, con el inodo, el tamaño y la fecha de lo puesto ya mirados, tiene el contenido `resumen`? No, si ya es otro
 * inodo o si ha cambiado mientras se leía (un guardado en el sitio que ya no entró en el resumen). Si está pero no se deja abrir (la
 * orden le quitó el permiso de lectura), no hay contenido que mirar y deciden el inodo, el tamaño y la fecha.
 */
function mismoResumen(ruta: Buffer, ino: bigint, resumen: string): boolean {
  let fd: number
  try {
    fd = openSync(ruta, K.O_RDONLY | K.O_NOFOLLOW | K.O_NONBLOCK)
  } catch (e) {
    // Solo «sin permiso» se decide por inodo, tamaño y fecha; con otro fallo (EIO, EMFILE…) no se sabe, y se queda lo que hay.
    return ['EACCES', 'EPERM'].includes((e as NodeJS.ErrnoException).code ?? '')
  }
  try {
    const antes = fstatSync(fd, { bigint: true })
    if (antes.ino !== ino) return false
    const r = resumenFd(fd)
    const s = fstatSync(fd, { bigint: true })
    return r === resumen && s.size === antes.size && s.mtimeNs === antes.mtimeNs && s.ctimeNs === antes.ctimeNs
  } catch {
    return false
  } finally {
    closeSync(fd)
  }
}

/**
 * Lo que puso la vuelta: inodo y, si es un fichero, tamaño, mtime y (hasta `TOPE_RESUMEN`) un resumen del contenido. Solo se
 * quita si sigue igual: un guardado de la persona con otro inodo cambia el inodo; uno en el sitio (VS Code, `>`, `>>`) cambia el
 * tamaño o el mtime y, si no (una letra en el mismo instante, en un disco de fechas de 1 o 2 s), el contenido. Una carpeta solo se
 * quita vacía; un enlace no se edita en el sitio.
 */
interface Huella {
  ino: bigint
  tam: bigint | null
  mtime: bigint | null
  resumen: string | null
}
/** ¿Lo que hay en `ruta` es lo que puso la vuelta? */
const esLaHuella = (ruta: Buffer, h: Huella): boolean => {
  const s = lstatB(ruta)
  if (s === null || s.ino !== h.ino) return false
  if (h.tam === null) return true
  if (s.size !== h.tam || s.mtimeNs !== h.mtime) return false
  return h.resumen === null || mismoResumen(ruta, h.ino, h.resumen)
}
const huellaEnDiario = (h: Huella) => ({
  ino: String(h.ino),
  ...(h.tam !== null ? { tam: String(h.tam), mtime: String(h.mtime) } : {}),
  ...(h.resumen !== null ? { resumen: h.resumen } : {}),
})

/** Lo que se ha apartado (lo que había) y dónde, y lo que se ha puesto en su sitio (su huella), para deshacerlo. */
interface Apartado {
  k: string
  f0: Ficha
  s: Sitio
  puesto?: Huella
  /** Ya no está apartado (ha vuelto a su sitio, o se ha quitado). */
  resuelto?: boolean
}
const hex = (k: string): string => B(k).toString('hex')
const deHex = (h: unknown): string => (typeof h === 'string' && /^([0-9a-f]{2})*$/.test(h) ? Buffer.from(h, 'hex').toString('latin1') : '')

/**
 * Aplica al proyecto lo que la orden cambió en la copia (reglas arriba). La copia está quieta (bwrap ya ha acabado y con él todo lo
 * de dentro). No lanza: lo que no se puede, se dice.
 *
 * Por fases, para no quitar nunca del proyecto un contenido que no haya llegado entero a otro sitio del proyecto:
 * 1. Lo nuevo: ficheros, carpetas y enlaces donde no había nada. No quita nada.
 * 2. Solo si todo lo que lleva datos ha llegado (ni rechazos, ni conflictos, ni errores, ni nada ilegible en la copia): lo que
 *    cambia lo que ya estaba. Lo de antes se aparta a la carpeta de trabajo de la vuelta (`.talos-vuelta-<azar>`, en la raíz).
 * 3. Los borrados (también apartando) y lo que va donde estaba lo borrado (de fichero a carpeta…).
 * Si algo de 2 o 3 no llega, se deshacen 2 y 3: lo apartado vuelve a su sitio. Si todo llega, `syncfs` (lo nuevo ya está en el
 * disco) y entonces fuera lo apartado. El diario de la copia dice cómo deshacerlo si el motor muere a mitad (`limpiarCopias`).
 */
export function traer(p: Preparada): Vuelta {
  const v: Vuelta = {
    traidos: 0, borrados: [], rechazados: new Map(), conflictos: [], errores: [], noBorrados: [], apartados: [], pasado: null, sinQuitar: null,
    sinCambiar: [], sinBorrar: [], sinTraer: [], noVueltos: [],
    persona: { pasado: null, sinQuitar: null, errores: [], conflictos: [], noBorrados: [], apartados: [] },
  }
  const cRaiz = Buffer.from(p.copia)
  const c1 = recorrer(cRaiz, { arreglar: true, tope: p.topes.entradas, saltar: (k) => p.montadas.has(k) })
  if (c1.pasado) {
    v.pasado = `the command left more than ${p.topes.entradas.toLocaleString('en-US')} entries in the copy of the project`
    v.persona.pasado = tr('motor.copia.pasadoEntradas', { n: miles(p.topes.entradas) })
    return v
  }
  const R0 = p.r0.mapa
  const C0 = p.c0
  const C1 = c1.mapa
  const rechazar = (k: string, m: Motivo) => {
    const l = v.rechazados.get(m) ?? []
    l.push(k)
    v.rechazados.set(m, l)
  }
  /** Lo que lleva datos y no ha llegado: con algo aquí no se cambia ni se borra nada de lo que ya estaba. */
  const bloqueo: string[] = []

  // Lo que no se toca nunca: destinos de enlaces protegidos del proyecto y lo que nombra la configuración de git de los
  // repositorios de encima del proyecto, del proyecto y de todos los de dentro.
  const proyectoL = Buffer.from(p.proyecto).toString('latin1')
  const clave = (abs: string | Buffer): string | null => {
    const l = Buffer.from(abs).toString('latin1')
    return l.startsWith(`${proyectoL}/`) ? l.slice(proyectoL.length + 1) : null
  }
  const vedadas = new Set<string>()
  const repos = new Set<string>()
  const conHeadR0 = new Set<string>()
  if (existsSync(join(p.proyecto, '.git')) || existsSync(join(p.proyecto, 'HEAD'))) repos.add('')
  for (const [k, f] of p.r0.orden) {
    const n = B(k.slice(k.lastIndexOf('/') + 1)).toString('utf8')
    if (f.tipo === 'l' && nombreProtegido(n)) {
      try {
        const k2 = clave(realpathSync(unir(Buffer.from(p.proyecto), k), { encoding: 'buffer' }))
        if (k2 !== null) vedadas.add(k2)
      } catch {
        // roto: no lleva a nada del proyecto
      }
    }
    if (plegar(n) === '.git') repos.add(padre(k))
    if (esHead(n) && f.tipo !== 'd') {
      conHeadR0.add(padre(k))
      repos.add(padre(k))
    }
  }
  const raices = [...repos].filter((r) => r === '' || nombreLimpio(B(r))).map((r) => (r === '' ? p.proyecto : `${p.proyecto}/${B(r).toString('utf8')}`))
  const git = nombradoPorGit(p.proyecto, raices)
  for (const x of git.rutas) {
    const k2 = clave(x)
    if (k2 !== null) vedadas.add(k2)
  }
  const vedadasU = [...vedadas].map((x) => B(x).toString('utf8'))
  const encimaU = git.encima.map((x) => clave(x)).filter((k2): k2 is string => k2 !== null).map((x) => B(x).toString('utf8'))
  const conHeadC1 = new Set<string>()
  for (const [k, f] of c1.orden) if (f.tipo !== 'd' && esHead(B(k.slice(k.lastIndexOf('/') + 1)).toString('utf8'))) conHeadC1.add(padre(k))
  const ancestros = (k: string): string[] => {
    const r = ['']
    for (let i = k.indexOf('/'); i >= 0; i = k.indexOf('/', i + 1)) r.push(k.slice(0, i))
    return r
  }
  const noCopiado = [...p.r0.opacas, ...p.r0.raras, ...p.sinCopiar]
  /**
   * ¿`k` es una carpeta de encima de algo que nombra la configuración de git (`herramientas` de `herramientas/ganchos`), o una
   * que va antes de un «..» en esa ruta (`gestor` de `gestor/../ganchos`), o de encima de esa? Ahí solo vale una carpeta que
   * sigue siendo carpeta: un enlace (o un fichero) en su sitio cambia a qué apunta git sin tocar lo nombrado (`ln -s otro
   * herramientas`, `rm -rf tools && ln -s otro tools`), y quitarla es el primer paso para eso.
   */
  const deEncimaDeVedada = (k: string): boolean => {
    const ku = B(k).toString('utf8')
    return vedadasU.some((x) => x !== ku && debajoPlegado(x, ku)) || encimaU.some((x) => debajoPlegado(x, ku))
  }
  /** Por qué una ruta no se toca nunca, mire lo que mire el proyecto ahora; null si se puede. */
  const regla = (k: string): Motivo | null => {
    const partes = k.split('/')
    if (partes.some((x) => !nombreLimpio(B(x)))) return 'nombre'
    if (partes.some((x) => nombreProtegido(B(x).toString('utf8')))) return 'protegido'
    // También el propio HEAD: su carpeta tiene HEAD en la copia.
    if (ancestros(k).some((a) => conHeadC1.has(a) || conHeadR0.has(a))) return 'repositorio'
    // Lo que nombra la configuración de git, también con otras mayúsculas (en un disco que no las distingue es lo mismo).
    const ku = B(k).toString('utf8')
    for (const x of vedadasU) if (debajoPlegado(ku, x)) return 'protegido'
    if (noCopiado.some((x) => debajo(k, x))) return 'noCopiado'
    return null
  }
  /**
   * Un enlace que deja la orden vuelve si apunta dentro del proyecto, sin pasar por otro enlace, a un sitio que se podría traer
   * (`.venv/lib64 → lib`, `node_modules/.bin/x → ../x/cli.js`); si apunta a otro enlace, ese también tiene que poder volver.
   */
  const enlaceTraible = (k: string, hondo = 0): boolean => {
    if (hondo > 8) return false
    let destino: Buffer
    try {
      destino = readlinkSync(unir(cRaiz, k), { encoding: 'buffer' })
    } catch {
      return false
    }
    if (destino.length === 0 || !nombreLimpio(destino)) return false
    // Lo que hay en cada trozo: en la copia, o en el proyecto si allí no es carpeta (si no se trae, se queda lo del proyecto).
    const a = resolverEnlace(padre(k), destino, p.proyecto, (x) => {
      const t0 = R0.get(x)?.tipo
      return t0 !== undefined && t0 !== 'd' ? t0 : C1.get(x)?.tipo
    })
    if (a === null || regla(a) !== null) return false
    // Ni a lo que nombra la configuración de git ni a una carpeta de encima de eso (escribir a través del enlace sería escribirlo).
    const au = B(a).toString('utf8')
    if (vedadasU.some((x) => debajoPlegado(x, au))) return false
    return C1.get(a)?.tipo !== 'l' || enlaceTraible(a, hondo + 1)
  }

  // El plan. «nuevos»: donde no había nada; «cambios»: lo que ya estaba (fichero o enlace) y la orden cambió; «tras»: donde
  // estaba algo de otro tipo que la orden quitó; «borrar» y «quitarDir»: lo que la orden quitó.
  const nuevos: string[] = []
  const cambios: string[] = []
  const tras: string[] = []
  const borrar: string[] = []
  const quitarDir: string[] = []
  const estado = new Map<string, Estado>()
  for (const [k, f1] of C1) {
    const f0 = C0.get(k)
    if (f0 && !cambio(f0, f1)) continue
    if (f1.tipo === 'o') {
      rechazar(k, 'especial')
      continue
    }
    const m = regla(k)
    if (m) {
      rechazar(k, m)
      if (f1.tipo === 'f') bloqueo.push(k)
      continue
    }
    if (f1.tipo !== 'd' && deEncimaDeVedada(k)) {
      rechazar(k, 'encima')
      if (f1.tipo === 'f') bloqueo.push(k)
      continue
    }
    if (f1.tipo === 'l' && !enlaceTraible(k)) {
      rechazar(k, 'enlace')
      continue
    }
    if (!f0) nuevos.push(k)
    else if (f0.tipo === f1.tipo) cambios.push(k)
    else tras.push(k)
    estado.set(k, 'por-hacer')
  }
  for (const [k, f0] of C0) {
    const f1 = C1.get(k)
    if (f1 && f1.tipo === f0.tipo) continue
    if (p.montadas.has(k)) continue
    if (f0.tipo === 'o') {
      rechazar(k, 'especial')
      continue
    }
    const m = regla(k) ?? (f0.tipo === 'd' && deEncimaDeVedada(k) ? 'encima' : null)
    if (m) {
      rechazar(k, m)
      continue
    }
    if (f0.tipo === 'd') quitarDir.push(k)
    else borrar.push(k)
  }
  // Lo que no se ha podido leer en la copia puede guardar lo que la orden movió (p. ej. a una ruta de más de 4096 bytes).
  for (const k of [...c1.opacas, ...c1.raras]) {
    rechazar(k, 'ilegible')
    bloqueo.push(k)
  }
  const porTam = (l: string[]) => l.reduce((t, k) => t + (C1.get(k)?.tipo === 'f' ? C1.get(k)!.tam : 0n), 0n)
  if (porTam([...nuevos, ...cambios, ...tras]) > BigInt(p.topes.bytes)) {
    v.pasado = `the command left more than ${mib(p.topes.bytes)} of new or changed files`
    v.persona.pasado = tr('motor.copia.pasadoTam', { tam: mibPersona(p.topes.bytes) })
    return v
  }
  nuevos.sort()
  cambios.sort()
  tras.sort()
  borrar.sort()
  quitarDir.sort().reverse()
  /** Con algo que no ha llegado: lo que no se ha hecho de lo que ya estaba, para decirlo. */
  const sinHacer = (motivo: string, motivoPersona: string) => {
    v.sinQuitar = motivo
    v.persona.sinQuitar = motivoPersona
    const no = new Set<Estado | undefined>(['conflicto', 'error', 'rechazado'])
    const noVuelto = new Set(v.noVueltos)
    v.sinCambiar.push(...cambios.filter((k) => !no.has(estado.get(k))).map(ver).filter((x) => !noVuelto.has(x)))
    v.sinBorrar.push(...[...borrar, ...[...quitarDir].reverse()].filter((k) => estado.get(k) !== 'rechazado').map(ver))
    const deTras = new Set(tras)
    v.sinTraer.push(...[...nuevos, ...tras].filter((k) => !no.has(estado.get(k)) && (estado.get(k) !== 'hecho' || deTras.has(k))).map(ver))
  }
  const noLlego = () => `not everything arrived (${lista(bloqueo.map(ver), 4)})`
  const noLlegoPersona = () => tr('motor.copia.noLlego', { lista: listaPersona(bloqueo.map(ver), 4) })
  if (nuevos.length + cambios.length + tras.length + borrar.length + quitarDir.length === 0) {
    if (bloqueo.length > 0) {
      v.sinQuitar = noLlego()
      v.persona.sinQuitar = noLlegoPersona()
    }
    return v
  }
  if (git.rutas.includes(p.proyecto)) {
    v.errores.push(`the git configuration names a path with more than ${TOPE_TROZOS} parts and there is no way to know what git would run afterwards; nothing was brought back`)
    v.persona.errores.push(tr('motor.copia.err.rutaLarga', { n: TOPE_TROZOS }))
    return v
  }

  let carpetas: Carpetas
  try {
    carpetas = new Carpetas(p.proyecto)
  } catch (e) {
    v.errores.push(`the project could not be opened (${(e as NodeJS.ErrnoException).code ? porque(e) : (e as Error).message}); nothing was brought back`)
    v.persona.errores.push(tr('motor.copia.err.abrir', { porque: (e as NodeJS.ErrnoException).code ? porqueParaPersona(e) : (e as Error).message }))
    return v
  }
  // La carpeta de trabajo: temporales y lo apartado, en la raíz del proyecto (mismo disco: enlazar y renombrar sin copiar). Va al
  // diario antes de crearla, como todo lo que se crea o se aparta en el proyecto.
  const trabajo = `${VUELTA}${randomBytes(8).toString('hex')}`
  let jfd: number
  try {
    jfd = openSync(join(p.dir, 'vuelta.diario'), 'a', 0o600)
  } catch (e) {
    carpetas.cerrar()
    v.errores.push(`bringing it back could not start (${porque(e)}); nothing was brought back`)
    v.persona.errores.push(tr('motor.copia.err.empezar', { porque: porqueParaPersona(e) }))
    return v
  }
  const anotar = (o: Record<string, unknown>) => {
    apuntar(jfd, o)
  }
  let enDisco = false
  let tfd = -1
  const abrirTrabajo = (): number => {
    if (tfd >= 0) return tfd
    mkdirSync(enFd(carpetas.raiz, trabajo), { mode: 0o700 })
    tfd = openSync(enFd(carpetas.raiz, trabajo), K.O_RDONLY | K.O_DIRECTORY | K.O_NOFOLLOW)
    return tfd
  }
  const devRaiz = fstatSync(carpetas.raiz, { bigint: true }).dev
  let cuenta = 0
  /** Un nombre nuevo para un temporal o un apartado de lo que está en la carpeta `fd` (clave `dk`). */
  /** Carpetas de otro disco donde se aparta en la propia carpeta: un descriptor propio de cada una (el de `carpetas` se cierra al moverse). */
  const otrosDiscos = new Map<string, number>()
  const sitio = (fd: number, dk: string, pre: string): Sitio => {
    const n = `${pre}${cuenta++}`
    if (fstatSync(fd, { bigint: true }).dev === devRaiz) return { fd: abrirTrabajo(), n, en: null }
    let mio = otrosDiscos.get(dk)
    if (mio === undefined) {
      mio = openSync(enFd(fd, '.'), K.O_RDONLY | K.O_DIRECTORY)
      otrosDiscos.set(dk, mio)
    }
    return { fd: mio, n: `${trabajo}-${n}`, en: dk }
  }
  /** Los ficheros que ha puesto la vuelta (claves), para llevarlos al disco antes de quitar lo de antes. */
  const escritos: string[] = []
  const dondeSitio = (s: Sitio): string => (s.en === null ? `${trabajo}/${s.n}` : mostrar(s.en === '' ? s.n : `${s.en}/${s.n}`))
  const apartados: Apartado[] = []
  /** Lo creado en la fase 3 (en orden), para deshacerlo. */
  const creados3: { k: string; tipo: Tipo; h: Huella }[] = []
  const quitadas = new Set<string>()
  let fase = 1

  const headReal = new Map<string, boolean>()
  /**
   * ¿Alguna carpeta del camino tiene HEAD en el proyecto? Se mira abriendo desde la raíz, como al escribir. Mueve las carpetas
   * abiertas: va antes de `carpetas.abrir` del sitio donde se actúa, nunca después.
   */
  const hayHeadReal = (partes: string[]): boolean => {
    for (let i = 0; i <= partes.length; i++) {
      const a = partes.slice(0, i).join('/')
      let h = headReal.get(a)
      if (h === undefined) {
        const fd = carpetas.abrir(partes.slice(0, i))
        if (typeof fd !== 'number') return false
        h = lstatB(enFd(fd, 'HEAD'))?.isDirectory() === false
        headReal.set(a, h)
      }
      if (h) return true
    }
    return false
  }
  /** `por`: el porqué para el modelo; `persona`: el mismo, para ella. */
  const conflicto = (k: string, por: string, persona: string): Estado => {
    v.conflictos.push(`${ver(k)} (${por})`)
    v.persona.conflictos.push(`${ver(k)} (${persona})`)
    return 'conflicto'
  }
  /**
   * Pone en `nombre` (de la carpeta `fd`, clave `dk`) lo que la orden dejó en `k`, donde no hay nada. Su inodo, o por qué no. Un
   * fichero se anuncia (`anunciar`, con el inodo que tendrá) antes de ponerlo: si el motor muere justo después, el diario ya sabe
   * que lo de ese sitio con ese inodo es de la vuelta.
   */
  const crearEn = (fd: number, dk: string, nombre: string, k: string, anunciar: (h: Huella) => void = () => {}, conResumen = false): Huella | Estado => {
    const f1 = C1.get(k)!
    if (f1.tipo === 'd') {
      try {
        mkdirSync(enFd(fd, nombre), { mode: 0o700 })
      } catch (e) {
        if ((e as NodeJS.ErrnoException).code !== 'EEXIST') throw e
        return conflicto(k, 'something appeared in that place while it was being brought back', tr('motor.copia.porque.EEXIST'))
      }
      const d = openSync(enFd(fd, nombre), K.O_RDONLY | K.O_DIRECTORY | K.O_NOFOLLOW)
      try {
        // Su dueño siempre puede entrar y escribir (una carpeta que nadie puede leer escondería lo de dentro); otros, no escribir.
        fchmodSync(d, ((f1.modo & 0o777) | 0o700) & 0o775)
        return { ino: fstatSync(d, { bigint: true }).ino, tam: null, mtime: null, resumen: null }
      } finally {
        closeSync(d)
      }
    }
    if (f1.tipo === 'l') {
      try {
        symlinkSync(readlinkSync(unir(cRaiz, k), { encoding: 'buffer' }), enFd(fd, nombre))
      } catch (e) {
        if ((e as NodeJS.ErrnoException).code === 'EEXIST') return conflicto(k, 'something appeared in that place while it was being brought back', tr('motor.copia.porque.EEXIST'))
        throw e
      }
      return { ino: lstatSync(enFd(fd, nombre), { bigint: true }).ino, tam: null, mtime: null, resumen: null }
    }
    // Fichero: a un temporal (con su rwx, sin setuid/setgid ni escritura para otros, y su mtime) y de ahí, con un enlace que no
    // pisa nada, a su sitio. El temporal se quita siempre; si el motor muere antes, lo quita el arranque (diario).
    const src = unir(cRaiz, k)
    const s = lstatSync(src, { bigint: true })
    if (!s.isFile() || s.ino !== f1.ino) throw new Error('the copy has changed')
    if ((Number(s.mode) & 0o400) === 0) chmodSync(src, Number(s.mode & 0o777n) | 0o400)
    const t = sitio(fd, dk, 't')
    if (t.en !== null) anotar({ temp: t.n, en: hex(t.en) })
    try {
      copyFileSync(src, enFd(t.fd, t.n), K.COPYFILE_EXCL | K.COPYFILE_FICLONE)
      const tf = openSync(enFd(t.fd, t.n), K.O_RDONLY | K.O_NOFOLLOW)
      let h: Huella
      try {
        fchmodSync(tf, f1.modo & 0o775)
        const m = Number(f1.mtime) / 1e9
        futimesSync(tf, m, m)
        const st = fstatSync(tf, { bigint: true })
        // El resumen, del temporal (lo que se va a poner), solo donde la huella se usa: lo que puede tener que quitarse.
        h = { ino: st.ino, tam: st.size, mtime: st.mtimeNs, resumen: conResumen && st.size <= TOPE_RESUMEN ? resumenFd(tf) : null }
      } finally {
        closeSync(tf)
      }
      anunciar(h)
      try {
        // Puesto por copia (disco sin enlaces duros): otro inodo, y la fecha que haya dejado el disco.
        const copia: { s?: BigIntStats } = {}
        const r = ponerSinPisar(enFd(t.fd, t.n), enFd(fd, nombre), h.ino, (s) => (copia.s = s))
        escritos.push(k)
        return copia.s ? { ino: copia.s.ino, tam: copia.s.size, mtime: copia.s.mtimeNs, resumen: h.resumen } : { ...h, ino: r }
      } catch (e) {
        if ((e as NodeJS.ErrnoException).code === 'EEXIST') return conflicto(k, 'something appeared in that place while it was being brought back', tr('motor.copia.porque.EEXIST'))
        throw e
      }
    } finally {
      quitarSiEsta(enFd(t.fd, t.n))
    }
  }
  /** Por qué no se llega a la carpeta de `k` (`f`: dónde falla el camino). */
  const sinCarpeta = (k: string, f: Fallo): Estado => {
    const a = k.split('/').slice(0, f.en + 1).join('/')
    // Una carpeta del camino que la orden crea (o cambia de fichero o enlace a carpeta) y que aún no está: se espera.
    const e = estado.get(a)
    if (e === 'pendiente' || e === 'por-hacer') return 'pendiente'
    if (f.por === 'enlace') {
      rechazar(k, 'camino')
      return 'rechazado'
    }
    if (e === 'rechazado' || e === 'conflicto' || e === 'error') return conflicto(k, `${mostrar(a)} was not brought back`, tr('motor.copia.por.carpetaNoTraida', { ruta: mostrar(a) }))
    if (f.por === 'falta') return conflicto(k, `the person removed or moved ${mostrar(a)} while the command was running`, tr('motor.copia.por.carpetaQuitada', { ruta: mostrar(a) }))
    return conflicto(k, `in the project, ${mostrar(a)} is not a folder`, tr('motor.copia.por.noEsCarpeta', { ruta: mostrar(a) }))
  }
  /** Fases 1 y 3: pone algo donde no había nada (o donde ya se ha quitado lo que había). */
  const hacerNuevo = (k: string): Estado => {
    const partes = k.split('/')
    const nombre = partes.pop()!
    if (hayHeadReal(partes)) {
      rechazar(k, 'repositorio')
      return 'rechazado'
    }
    const fd = carpetas.abrir(partes)
    if (typeof fd !== 'number') return sinCarpeta(k, fd)
    const f1 = C1.get(k)!
    const ahora = lstatB(enFd(fd, nombre))
    if (ahora) {
      if (f1.tipo === 'd' && ahora.isDirectory()) return 'hecho'
      // Lo que había y la orden quitó: se espera a la fase de los borrados.
      if (C0.has(k) && fase < 3) return 'pendiente'
      if (C0.has(k)) return conflicto(k, 'what was in that place could not be removed', tr('motor.copia.por.sinQuitar'))
      if (ahora.isSymbolicLink() && f1.tipo === 'd') {
        rechazar(k, 'camino')
        return 'rechazado'
      }
      return conflicto(k, 'there is already something in that place that was not there when the command started', tr('motor.copia.por.yaHay'))
    }
    if (R0.has(k) && !C0.has(k)) return conflicto(k, 'there was something in that place that was not copied', tr('motor.copia.por.noCopiado'))
    if (R0.has(k) && fase < 3) return conflicto(k, 'the person removed it while the command was running: it is not created again', tr('motor.copia.por.quitado'))
    let anunciado: bigint | null = null
    const r = crearEn(
      fd,
      partes.join('/'),
      nombre,
      k,
      (h) => {
        if (fase !== 3) return
        anotar({ creado: hex(k), ...huellaEnDiario(h) })
        anunciado = h.ino
      },
      fase === 3,
    )
    if (typeof r === 'string') return r
    if (fase === 3) {
      creados3.push({ k, tipo: f1.tipo, h: r })
      // Carpetas y enlaces (y un fichero puesto por copia, sin enlace duro): su inodo se sabe después.
      if (anunciado !== r.ino) anotar({ creado: hex(k), ...huellaEnDiario(r) })
    }
    if (f1.tipo === 'f') v.traidos++
    return 'hecho'
  }
  /** Devuelve un apartado a su sitio sin pisar nada; si no se puede, se queda (con otro nombre) y se dice. Nunca se borra. */
  const devolver = (fd: number, a: Apartado, nombre: string, hayNuevo = false): boolean => {
    try {
      ponerSinPisar(enFd(a.s.fd, a.s.n), enFd(fd, nombre))
      unlinkSync(enFd(a.s.fd, a.s.n))
    } catch {
      v.apartados.push(`${dondeSitio(a.s)} (was ${mostrar(a.k)}${hayNuevo ? '; there is something new from the person in its place' : ''})`)
      v.persona.apartados.push(tr(hayNuevo ? 'motor.copia.apartadoConNuevo' : 'motor.copia.apartado', { donde: dondeSitio(a.s), ruta: mostrar(a.k) }))
      a.resuelto = true
      return false
    }
    a.resuelto = true
    anotar({ hecho: a.s.n })
    return true
  }
  /** Aparta `nombre` (de la carpeta `fd`) y comprueba que es lo de la instantánea; si no, vuelve a su sitio y null. */
  const apartar = (fd: number, k: string, nombre: string, f0: Ficha): Apartado | null => {
    const s = sitio(fd, padre(k), 'a')
    anotar({ aparte: s.n, ...(s.en !== null ? { en: hex(s.en) } : {}), k: hex(k), ino: String(f0.ino), tam: String(f0.tam), mtime: String(f0.mtime) })
    if (!enDisco) {
      // El diario, al disco una vez antes de apartar lo primero (lo de antes de eso no quita nada del proyecto).
      fsyncSync(jfd)
      enDisco = true
    }
    try {
      renameSync(enFd(fd, nombre), enFd(s.fd, s.n))
    } catch (e) {
      // Ya no está: otro programa (otro agente) lo ha movido o quitado en este instante. No se ha apartado nada.
      if ((e as NodeJS.ErrnoException).code === 'ENOENT') return null
      throw e
    }
    const a: Apartado = { k, f0, s }
    const ahora = lstatB(enFd(s.fd, s.n))
    if (ahora === null || !mismoContenido(f0, ahora)) {
      // No era lo de la instantánea (la persona lo ha cambiado justo ahora): vuelve a su sitio.
      devolver(fd, a, nombre)
      return null
    }
    apartados.push(a)
    return a
  }
  /** Fase 2: cambia lo que ya estaba (fichero o enlace) por lo de la copia. */
  const hacerCambio = (k: string): Estado => {
    const partes = k.split('/')
    const nombre = partes.pop()!
    if (hayHeadReal(partes)) {
      rechazar(k, 'repositorio')
      return 'rechazado'
    }
    const fd = carpetas.abrir(partes)
    if (typeof fd !== 'number') return sinCarpeta(k, fd)
    const f0 = R0.get(k)
    const ahora = lstatB(enFd(fd, nombre))
    if (!f0 || f0.tipo !== C1.get(k)!.tipo) return conflicto(k, 'it was not like that at the start', tr('motor.copia.por.noEstaba'))
    if (ahora === null) return conflicto(k, 'the person removed or moved it while the command was running', tr('motor.copia.por.quitadoOMovido'))
    if (!mismo(f0, ahora)) return conflicto(k, 'the person changed it while the command was running', tr('motor.copia.por.cambiado'))
    const a = apartar(fd, k, nombre, f0)
    if (a === null) return conflicto(k, 'the person changed it while it was being brought back', tr('motor.copia.por.cambiadoAlTraer'))
    // Si ha aparecido algo en el sitio (un guardado de la persona justo ahora), se queda lo suyo y lo apartado se dice al deshacer.
    let anunciado: bigint | null = null
    const r = crearEn(
      fd,
      partes.join('/'),
      nombre,
      k,
      (h) => {
        anotar({ puesto: a.s.n, ...huellaEnDiario(h) })
        anunciado = h.ino
      },
      true,
    )
    if (typeof r === 'string') return r
    a.puesto = r
    if (anunciado !== r.ino) anotar({ puesto: a.s.n, ...huellaEnDiario(r) })
    if (C1.get(k)!.tipo === 'f') v.traidos++
    return 'hecho'
  }
  /** Fase 3: aparta lo que la orden borró (fichero o enlace). */
  const hacerBorrado = (k: string): Estado => {
    const partes = k.split('/')
    const nombre = partes.pop()!
    if (hayHeadReal(partes)) {
      rechazar(k, 'repositorio')
      return 'rechazado'
    }
    const fd = carpetas.abrir(partes)
    if (typeof fd !== 'number') {
      if (fd.por === 'falta') return 'hecho'
      rechazar(k, 'camino')
      return 'rechazado'
    }
    const ahora = lstatB(enFd(fd, nombre))
    if (ahora === null) return 'hecho'
    const f0 = R0.get(k)
    if (!f0 || f0.tipo === 'd' || f0.tipo === 'o' || !C0.has(k)) {
      v.noBorrados.push(`${ver(k)} (it was not like that at the start)`)
      v.persona.noBorrados.push(`${ver(k)} (${tr('motor.copia.por.noEstaba')})`)
      return 'rechazado'
    }
    if (!mismo(f0, ahora)) {
      v.noBorrados.push(`${ver(k)} (the person changed it while the command was running)`)
      v.persona.noBorrados.push(`${ver(k)} (${tr('motor.copia.por.cambiado')})`)
      return 'rechazado'
    }
    if (apartar(fd, k, nombre, f0) === null) {
      v.noBorrados.push(`${ver(k)} (the person changed it while it was being deleted)`)
      v.persona.noBorrados.push(`${ver(k)} (${tr('motor.copia.por.cambiadoAlBorrar')})`)
      return 'rechazado'
    }
    return 'hecho'
  }
  /** Fase 3: quita una carpeta que la orden quitó, si ha quedado vacía (no tiene datos: nada que apartar). */
  const hacerQuitarDir = (k: string): Estado => {
    const partes = k.split('/')
    const nombre = partes.pop()!
    const fd = carpetas.abrir(partes)
    if (typeof fd !== 'number') return 'hecho'
    const ahora = lstatB(enFd(fd, nombre))
    const f0 = R0.get(k)
    if (ahora === null || !ahora.isDirectory() || !f0 || f0.tipo !== 'd' || f0.ino !== ahora.ino) return 'hecho'
    anotar({ quitada: hex(k), modo: f0.modo })
    try {
      rmdirSync(enFd(fd, nombre))
    } catch {
      v.noBorrados.push(`${ver(k)}/ (there is still something inside)`)
      v.persona.noBorrados.push(`${ver(k)}/ (${tr('motor.copia.por.dentro')})`)
      return 'rechazado'
    }
    quitadas.add(k)
    return 'hecho'
  }
  const intentar = (k: string, f: () => Estado): Estado => {
    let e: Estado
    try {
      e = f()
    } catch (x) {
      v.errores.push(`${ver(k)} (${porque(x)})`)
      v.persona.errores.push(`${ver(k)} (${porqueParaPersona(x)})`)
      e = 'error'
    }
    estado.set(k, e)
    return e
  }
  /** ¿Lo que lleva datos ha llegado (o espera su turno)? Un enlace que no llega no lleva datos. */
  const llega = (k: string, e: Estado) => e === 'hecho' || e === 'pendiente' || C1.get(k)?.tipo === 'l'
  const pasoNuevos = (l: string[]): string[] => {
    const resto: string[] = []
    for (const k of l) {
      const e = intentar(k, () => hacerNuevo(k))
      if (e === 'pendiente') resto.push(k)
      else if (!llega(k, e)) bloqueo.push(k)
    }
    return resto
  }

  /** Quita de su sitio lo que puso la vuelta (inodo `ino`) sin pisar nada: se aparta, se mira y, si no era lo puesto, vuelve. */
  const retirar = (fd: number, dk: string, nombre: string, h: Huella) => {
    const k = dk === '' ? nombre : `${dk}/${nombre}`
    const q = sitio(fd, dk, 'q')
    anotar({ retirado: q.n, ...(q.en !== null ? { en: hex(q.en) } : {}), k: hex(k), ...huellaEnDiario(h) })
    renameSync(enFd(fd, nombre), enFd(q.fd, q.n))
    if (esLaHuella(enFd(q.fd, q.n), h)) {
      unlinkSync(enFd(q.fd, q.n))
      anotar({ hecho: q.n })
      return
    }
    // Era de la persona (lo guardó justo ahora): vuelve.
    try {
      ponerSinPisar(enFd(q.fd, q.n), enFd(fd, nombre))
      unlinkSync(enFd(q.fd, q.n))
      anotar({ hecho: q.n })
    } catch {
      v.apartados.push(`${dondeSitio(q)} (was ${mostrar(k)}, from the person)`)
      v.persona.apartados.push(tr('motor.copia.apartadoTuyo', { donde: dondeSitio(q), ruta: mostrar(k) }))
    }
  }
  let deshecho = false
  /** Deshace las fases 2 y 3: lo creado en la 3 fuera, las carpetas quitadas otra vez, lo apartado a su sitio. Cada paso, aparte. */
  const deshacer = () => {
    if (deshecho) return
    deshecho = true
    v.traidos -= creados3.filter((c) => c.tipo === 'f').length + apartados.filter((a) => a.puesto !== undefined && C1.get(a.k)?.tipo === 'f').length
    for (const c of [...creados3].reverse()) {
      try {
        const partes = c.k.split('/')
        const nombre = partes.pop()!
        const fd = carpetas.abrir(partes)
        if (typeof fd !== 'number') continue
        if (!esLaHuella(enFd(fd, nombre), c.h)) continue
        if (c.tipo === 'd') rmdirSync(enFd(fd, nombre))
        else unlinkSync(enFd(fd, nombre))
      } catch {
        // con algo de la persona dentro: se queda
      }
    }
    for (const k of [...quitadas].sort()) {
      try {
        const partes = k.split('/')
        const nombre = partes.pop()!
        const fd = carpetas.abrir(partes)
        if (typeof fd === 'number') mkdirSync(enFd(fd, nombre), { mode: R0.get(k)!.modo & 0o777 })
      } catch {
        // ya hay algo
      }
    }
    for (const a of [...apartados].reverse()) {
      if (a.resuelto) continue
      try {
        const partes = a.k.split('/')
        const nombre = partes.pop()!
        const fd = carpetas.abrir(partes)
        if (typeof fd !== 'number') throw new Error('no folder')
        if (a.puesto !== undefined && esLaHuella(enFd(fd, nombre), a.puesto)) retirar(fd, partes.join('/'), nombre, a.puesto)
        if (!devolver(fd, a, nombre, lstatB(enFd(fd, nombre)) !== null)) v.noVueltos.push(ver(a.k))
      } catch {
        a.resuelto = true
        v.apartados.push(`${dondeSitio(a.s)} (was ${mostrar(a.k)})`)
        v.persona.apartados.push(tr('motor.copia.apartado', { donde: dondeSitio(a.s), ruta: mostrar(a.k) }))
        v.noVueltos.push(ver(a.k))
      }
    }
    anotar({ deshecho: true })
  }
  let confirmado = false
  /** Todo ha llegado: al disco, y fuera lo apartado (si nadie lo ha tocado desde que se apartó). No lanza. */
  /**
   * Lo que ha puesto la vuelta, al disco antes de quitar lo de antes (un corte de luz después no deja ni lo uno ni lo otro). Con
   * pocos ficheros, cada uno y las carpetas de su camino (`fsync`); con muchos, los discos enteros (`sync -f`: un `fsync` por
   * fichero costaría más, y `sync -f` con pocos arrastra todo lo pendiente del disco, también la copia recién hecha).
   */
  const asegurar = () => {
    if (escritos.length <= 16) {
      try {
        const dirs = new Set<string>()
        for (const k of escritos) {
          const partes = k.split('/')
          const nombre = partes.pop()!
          for (let i = 0; i <= partes.length; i++) dirs.add(partes.slice(0, i).join('/'))
          const fd = carpetas.abrir(partes)
          if (typeof fd !== 'number') continue
          const f = openSync(enFd(fd, nombre), K.O_RDONLY | K.O_NOFOLLOW)
          try {
            fsyncSync(f)
          } finally {
            closeSync(f)
          }
        }
        for (const d of [...dirs].sort()) {
          const fd = carpetas.abrir(d === '' ? [] : d.split('/'))
          if (typeof fd === 'number') fsyncSync(fd)
        }
        return
      } catch {
        // lo que no se ha podido uno a uno, con los discos enteros
      }
    }
    try {
      const discos = [p.proyecto, ...[...otrosDiscos.values()].map((fd) => `/proc/${process.pid}/fd/${fd}`)]
      execFileSync('sync', ['-f', ...discos], { stdio: 'ignore', timeout: 120_000 })
    } catch {
      // sin `sync -f`: lo apartado se quita igual (un corte de luz en este instante es lo único que no cubre)
    }
  }
  const confirmar = () => {
    if (apartados.length > 0) asegurar()
    anotar({ confirmado: true })
    confirmado = true
    for (const a of apartados) {
      try {
        const s = lstatB(enFd(a.s.fd, a.s.n))
        if (s !== null && mismoContenido(a.f0, s)) unlinkSync(enFd(a.s.fd, a.s.n))
        else if (s !== null) {
          v.apartados.push(`${dondeSitio(a.s)} (was ${mostrar(a.k)}; it changed while being brought back)`)
          v.persona.apartados.push(tr('motor.copia.apartadoCambio', { donde: dondeSitio(a.s), ruta: mostrar(a.k) }))
        }
        anotar({ hecho: a.s.n })
      } catch {
        v.apartados.push(`${dondeSitio(a.s)} (was ${mostrar(a.k)})`)
        v.persona.apartados.push(tr('motor.copia.apartado', { donde: dondeSitio(a.s), ruta: mostrar(a.k) }))
      }
      a.resuelto = true
    }
  }

  try {
    anotar({ vuelta: trabajo, cambios: cambios.length, borrar: borrar.length + quitarDir.length, tras: tras.length })
    // 1. Lo nuevo.
    let pendientes = pasoNuevos(nuevos)
    if (bloqueo.length === 0) {
      // 2. Lo que cambia lo que ya estaba.
      fase = 2
      for (const k of cambios) {
        if (!llega(k, intentar(k, () => hacerCambio(k)))) {
          bloqueo.push(k)
          break
        }
      }
    }
    if (bloqueo.length === 0) {
      // 3. Los borrados, y lo que va donde estaba lo borrado.
      fase = 3
      for (const k of borrar) intentar(k, () => hacerBorrado(k))
      for (const k of quitarDir) intentar(k, () => hacerQuitarDir(k))
      pendientes = [...new Set([...tras, ...pendientes])].sort()
      for (let ronda = 0; ronda < 3 && pendientes.length > 0 && bloqueo.length === 0; ronda++) {
        const antes = pendientes.length
        pendientes = pasoNuevos(pendientes)
        if (pendientes.length === antes) break
      }
      for (const k of pendientes) {
        if (bloqueo.length > 0) break
        estado.set(k, conflicto(k, 'it could not be put there: what was in its place was not removed', tr('motor.copia.por.noPuesto')))
        bloqueo.push(k)
      }
    }
    if (bloqueo.length > 0) {
      deshacer()
      sinHacer(noLlego(), noLlegoPersona())
    } else {
      confirmar()
      for (const a of apartados) if (a.puesto === undefined) v.borrados.push(ver(a.k))
      for (const k of quitadas) v.borrados.push(`${ver(k)}/`)
    }
  } catch (x) {
    // Algo inesperado (el diario no se puede escribir…): se deshace lo que se pueda y se dice; lo que quede, el arranque (diario).
    v.errores.push(`bringing it back was cut short (${porque(x)})`)
    v.persona.errores.push(tr('motor.copia.err.cortada', { porque: porqueParaPersona(x) }))
    if (!confirmado) {
      try {
        deshacer()
      } catch {
        // lo dice el diario al arrancar
      }
      sinHacer(`bringing it back was cut short (${porque(x)})`, tr('motor.copia.err.cortada', { porque: porqueParaPersona(x) }))
    }
  } finally {
    // La carpeta de trabajo, fuera si ha quedado vacía (si no, lo de dentro ya está dicho en `apartados`).
    try {
      if (tfd >= 0) {
        closeSync(tfd)
        rmdirSync(enFd(carpetas.raiz, trabajo))
      }
      anotar({ fin: true })
    } catch {
      // con algo apartado dentro: se queda, y se ha dicho
      try {
        anotar({ fin: true })
      } catch {
        // sin diario: el arranque lo mira
      }
    }
    closeSync(jfd)
    for (const fd of otrosDiscos.values()) closeSync(fd)
    carpetas.cerrar()
  }
  return v
}

// ------------------------------------------------------------------------------------------------------------ texto

const lista = (l: string[], max = 12): string => {
  const u = [...new Set(l)]
  return u.length <= max ? u.join(', ') : `${u.slice(0, max).join(', ')} and ${u.length - max} more`
}
/** Lo mismo, para la persona (en su idioma). */
const listaPersona = (l: string[], max = 12): string => {
  const u = [...new Set(l)]
  return u.length <= max ? u.join(', ') : tr('motor.copia.yMas', { lista: u.slice(0, max).join(', '), n: u.length - max })
}

/** Las rutas protegidas, agrupadas por su primer trozo protegido (`sub/.git/…` una vez, no cada fichero de dentro). */
function agrupar(l: string[]): string[] {
  const g = new Map<string, number>()
  for (const k of l) {
    const ps = k.split('/')
    const i = ps.findIndex((x) => nombreProtegido(B(x).toString('utf8')))
    const c = i >= 0 && i < ps.length - 1 ? `${mostrar(ps.slice(0, i + 1).join('/'))}/…` : mostrar(k)
    g.set(c, (g.get(c) ?? 0) + 1)
  }
  return [...g].map(([c, n]) => (n > 1 ? `${c} (${n})` : c))
}

/** Lo que se le dice al agente detrás de la salida de la orden ('' si todo ha vuelto sin más), y la línea para la persona. */
export function contar(v: Vuelta): { texto: string; aviso: string | null } {
  const t: string[] = []
  const persona: string[] = []
  if (v.pasado) {
    t.push(`(TALOS: ${v.pasado}: nothing was brought into the project. Do it in parts, or in /tmp if it is temporary.)`)
    persona.push(tr('motor.copia.p.pasado', { porque: v.persona.pasado ?? v.pasado }))
  }
  for (const [m, l] of v.rechazados) {
    const vistas = (m === 'protegido' ? agrupar(l) : l.map(mostrar)).map(corta)
    t.push(`(TALOS did not bring into the project ${MOTIVO[m as Motivo]}: ${lista(vistas)})`)
    persona.push(tr('motor.copia.p.noTraido', { n: l.length, que: tr(PARA_PERSONA[m as Motivo]), lista: listaPersona(vistas, 3) }))
  }
  if (v.conflictos.length > 0) {
    t.push(`(This was not brought back because it changed in the project while the command was running; what is there stays: ${lista(v.conflictos)})`)
    persona.push(tr('motor.copia.p.conflictos', { n: v.conflictos.length, lista: listaPersona(v.persona.conflictos, 3) }))
  }
  if (v.errores.length > 0) {
    t.push(`(This could not be brought into the project: ${lista(v.errores)})`)
    persona.push(tr('motor.copia.p.errores', { n: v.errores.length, lista: listaPersona(v.persona.errores, 3) }))
  }
  if (v.sinQuitar) {
    const partes = [
      v.sinCambiar.length > 0 ? `not changed: ${lista(v.sinCambiar)}` : '',
      v.sinBorrar.length > 0 ? `not deleted: ${lista(v.sinBorrar)}` : '',
      v.sinTraer.length > 0 ? `not brought back: ${lista(v.sinTraer)}` : '',
    ].filter((x) => x !== '')
    if (v.noVueltos.length === 0) {
      t.push(`(TALOS: ${v.sinQuitar}: so as not to lose anything, nothing that was already in the project was changed or deleted${partes.length > 0 ? `; ${partes.join('; ')}` : ''}. What is new and did arrive stays.)`)
      persona.push(tr('motor.copia.p.sinQuitar', { porque: v.persona.sinQuitar ?? v.sinQuitar }))
    } else {
      // Algo ya puesto lo cambió la persona antes de deshacerlo: se queda lo suyo y lo de antes queda apartado (dicho abajo).
      t.push(`(TALOS: ${v.sinQuitar}: what was brought back was undone, except what was changed in the project meanwhile, which stays as it is: ${lista(v.noVueltos)}${partes.length > 0 ? `; ${partes.join('; ')}` : ''}. What is new and did arrive stays.)`)
      persona.push(tr('motor.copia.p.sinQuitarSalvo', { porque: v.persona.sinQuitar ?? v.sinQuitar, lista: listaPersona(v.noVueltos, 3) }))
    }
  }
  if (v.borrados.length > 0) t.push(`(Deleted in the project: ${lista(v.borrados)})`)
  if (v.noBorrados.length > 0) {
    t.push(`(Not deleted: ${lista(v.noBorrados)})`)
    persona.push(tr('motor.copia.p.noBorrados', { n: v.noBorrados.length, lista: listaPersona(v.persona.noBorrados, 3) }))
  }
  if (v.apartados.length > 0) {
    t.push(`(Set aside, so as not to lose anything: ${lista(v.apartados)})`)
    persona.push(tr('motor.copia.p.apartados', { lista: listaPersona(v.persona.apartados, 4) }))
  }
  const texto = t.join('\n')
  return { texto: texto.length > 4000 ? `${texto.slice(0, 4000)}…)` : texto, aviso: persona.length > 0 ? tr('motor.copia.p.aviso', { partes: persona.join('; ') }) : null }
}

// ------------------------------------------------------------------------------------------------------------ limpiar

/** Quita una carpeta de copia aunque la orden haya dejado carpetas sin permisos dentro (es del motor: se le pueden poner). */
function quitarYa(dir: string): void {
  try {
    rmSync(dir, { recursive: true, force: true })
    return
  } catch {
    // carpetas sin permiso dentro
  }
  recorrer(Buffer.from(dir), { arreglar: true, tope: Number.MAX_SAFE_INTEGER })
  try {
    rmSync(dir, { recursive: true, force: true })
  } catch {
    // Rutas más largas de lo que admite el sistema: el rm del sistema baja carpeta a carpeta, sin rutas enteras.
    execFileSync('rm', ['-rf', '--one-file-system', '--', dir], { stdio: 'ignore', timeout: 120_000 })
  }
}

/** Quita la copia de una orden ya traída, sin hacer esperar al agente. Nunca falla (una copia que se queda la quita el arranque). */
export function quitar(p: Preparada): Promise<void> {
  return rm(p.dir, { recursive: true, force: true }).catch(() => {
    try {
      quitarYa(p.dir)
    } catch {
      // se queda; la quita el siguiente arranque
    }
  })
}

function quitarSiEsta(p: Buffer): void {
  try {
    unlinkSync(p)
  } catch {
    // no está
  }
}

/** Marca de una copia que se guarda para la persona (la vuelta quedó a medias): el arranque ya no la quita. */
const GUARDADA = 'guardada'

/**
 * Al arrancar el motor: las copias que dejó un motor que murió a mitad (su pid ya no vive, o es otro proceso). Si murió mientras
 * traía, el proyecto se deja como estaba (diario: lo apartado vuelve, lo puesto se quita) y la copia se guarda para la persona,
 * con un aviso que dice dónde está; si no, se quita. Solo toca carpetas con el nombre y la marca de una copia. Lo que devuelve es
 * para decírselo a la persona.
 */
export function limpiarCopias(base: string): string[] {
  const avisos: string[] = []
  let nombres: string[]
  try {
    nombres = readdirSync(base)
  } catch {
    return avisos
  }
  for (const n of nombres) {
    const m = NOMBRE_COPIA.exec(n)
    const dir = join(base, n)
    if (!m) continue
    try {
      if (!lstatSync(dir).isDirectory() || !existsSync(join(dir, MARCA)) || existsSync(join(dir, GUARDADA))) continue
    } catch {
      continue
    }
    const pid = Number(m[1])
    if (arranqueDe(pid) === m[2]) continue
    let r: { avisos: string[]; guardar: boolean }
    try {
      r = recuperar(dir)
    } catch (e) {
      const por = (e as NodeJS.ErrnoException).code ? porqueParaPersona(e) : (e as Error).message
      r = { avisos: [tr('motor.copia.noMirado', { porque: por })], guardar: true }
    }
    avisos.push(...r.avisos)
    if (r.guardar) {
      try {
        writeFileSync(join(dir, GUARDADA), '', { mode: 0o600 })
      } catch {
        // se volverá a mirar en el siguiente arranque
      }
      avisos.push(tr('motor.copia.guardada', { ruta: join(dir, 'p') }))
      continue
    }
    try {
      quitarYa(dir)
    } catch {
      avisos.push(tr('motor.copia.noQuitada', { ruta: dir }))
    }
  }
  return avisos
}

/**
 * Una línea del diario, entera o con error: con el disco casi lleno `writeSync` escribe menos de lo pedido sin decirlo. Empieza
 * en línea nueva: detrás de una que se quedó a medias no se pega a ella (`recuperar` se salta las vacías y las que no se leen).
 */
export function apuntar(fd: number, o: Record<string, unknown>): void {
  const b = Buffer.from(`\n${JSON.stringify(o)}\n`)
  for (let hecho = 0; hecho < b.length; ) hecho += writeSync(fd, b, hecho, b.length - hecho)
}

/**
 * Lo que dice el diario de una copia, vuelta a vuelta. Acabada (`fin`): nada. Confirmada pero sin acabar: fuera lo apartado que
 * siga igual (lo nuevo ya estaba entero en el disco). A medias: se deshace (lo puesto fuera, las carpetas quitadas otra vez, lo
 * apartado a su sitio si está libre; si no, se queda y se dice), fuera los temporales, y la copia se guarda.
 */
function recuperar(dir: string): { avisos: string[]; guardar: boolean } {
  const avisos: string[] = []
  let texto: string
  try {
    texto = readFileSync(join(dir, 'vuelta.diario'), 'utf8')
  } catch {
    return { avisos, guardar: false }
  }
  const proyecto = (JSON.parse(readFileSync(join(dir, MARCA), 'utf8')) as { proyecto: string }).proyecto
  type L = Record<string, unknown>
  const vueltas: L[][] = []
  for (const l of texto.split('\n')) {
    let o: L
    try {
      o = JSON.parse(l) as L
    } catch {
      continue // vacía, o a medias: el motor murió escribiéndola, antes de hacer lo que dice
    }
    if (typeof o.vuelta === 'string') vueltas.push([o])
    else if (typeof o.de === 'string') vueltas.find((v) => v[0]!.vuelta === o.de)?.push(o) // de una recuperación anterior
    else vueltas.at(-1)?.push(o)
  }
  let guardar = false
  for (const vl of vueltas) {
    const trabajo = vl[0]!.vuelta as string
    if (!new RegExp(`^${VUELTA}[0-9a-f]{16}$`).test(trabajo) || vl.some((o) => o.fin)) continue
    const confirmada = vl.some((o) => o.confirmado)
    const deshecha = vl.some((o) => o.deshecho)
    const hechos = new Set(vl.filter((o) => typeof o.hecho === 'string').map((o) => o.hecho as string))
    const bueno = (n: unknown, pre: string): n is string => typeof n === 'string' && new RegExp(`^(${VUELTA}[0-9a-f]{16}-)?${pre}\\d+$`).test(n)
    // Tres cursores aparte (cada `abrir` cierra lo que el anterior abrió en el mismo): los sitios de las rutas, la carpeta de
    // trabajo y las carpetas de otro disco donde se apartó en la propia carpeta (`en`).
    const c = new Carpetas(proyecto)
    const c2 = new Carpetas(proyecto)
    let tw = -1
    try {
      tw = openSync(enFd(c.raiz, trabajo), K.O_RDONLY | K.O_DIRECTORY | K.O_NOFOLLOW)
    } catch {
      // no llegó a crearse
    }
    /** La carpeta donde está el nombre de esta línea: la de trabajo o, con `en`, esa carpeta del proyecto. */
    const carpetaDe = (o: L): number | null => {
      if (o.en === undefined) return tw >= 0 ? tw : null
      const en = deHex(o.en)
      const fd = c2.abrir(en === '' ? [] : en.split('/'))
      return typeof fd === 'number' ? fd : null
    }
    const donde = (o: L, n: string) => (o.en === undefined ? `${trabajo}/${n}` : mostrar(deHex(o.en) === '' ? n : `${deHex(o.en)}/${n}`))
    const enSuSitio = (k: string): { fd: number; nombre: string } | null => {
      const partes = k.split('/')
      const nombre = partes.pop()!
      const fd = c.abrir(partes)
      return typeof fd === 'number' ? { fd, nombre } : null
    }
    let vueltos = 0
    /** Lo que no ha podido volver a como estaba (se dice cada cosa): con algo así, el aviso no dice «como estaba». */
    const noVueltos = new Set<string>()
    const noVuelve = (k: string, aviso: string) => {
      noVueltos.add(k)
      avisos.push(tr('motor.copia.cortada', { que: aviso }))
    }
    const avisosAntes = avisos.length
    let r = 0
    // Lo que hace esta recuperación también va al diario antes de hacerlo: si muere a mitad, el arranque siguiente lo retoma.
    let jd = -1
    const anotarR = (o: L) => {
      if (jd < 0) jd = openSync(join(dir, 'vuelta.diario'), 'a', 0o600)
      apuntar(jd, { de: trabajo, ...o })
    }
    /** ¿Lo que hay en `ruta` es lo que puso la vuelta (inodo y, si es un fichero, tamaño, mtime y resumen del contenido)? */
    const esLoPuesto = (ruta: Buffer, o: L | undefined): boolean => {
      const s = lstatB(ruta)
      if (s === null || o === undefined || String(s.ino) !== o.ino) return false
      if (o.tam === undefined) return true
      if (String(s.size) !== o.tam || String(s.mtimeNs) !== o.mtime) return false
      return typeof o.resumen !== 'string' || mismoResumen(ruta, s.ino, o.resumen)
    }
    try {
      if (!confirmada && !deshecha) {
        // Lo puesto en la fase 3, fuera (de lo último a lo primero), si sigue siendo lo puesto; si la persona lo ha cambiado, se queda.
        for (const o of vl.filter((x) => typeof x.creado === 'string').reverse()) {
          const d = enSuSitio(deHex(o.creado))
          const s = d && lstatB(enFd(d.fd, d.nombre))
          if (!d || !s) continue
          if (!esLoPuesto(enFd(d.fd, d.nombre), o)) {
            // Lo ha cambiado la persona después (en el sitio o con otro inodo): se queda.
            noVuelve(deHex(o.creado), tr('motor.copia.cambiadoDespues', { ruta: mostrar(deHex(o.creado)) }))
            continue
          }
          try {
            if (s.isDirectory()) rmdirSync(enFd(d.fd, d.nombre))
            else unlinkSync(enFd(d.fd, d.nombre))
          } catch {
            // con algo dentro: se queda
          }
        }
        for (const o of vl.filter((x) => typeof x.quitada === 'string').sort((a, b) => (deHex(a.quitada) < deHex(b.quitada) ? -1 : 1))) {
          const d = enSuSitio(deHex(o.quitada))
          try {
            if (d) mkdirSync(enFd(d.fd, d.nombre), { mode: typeof o.modo === 'number' ? o.modo & 0o777 : 0o755 })
          } catch {
            // ya hay algo
          }
        }
      }
      // Lo retirado (al deshacer, o en una recuperación anterior que murió): si es lo que puso la vuelta, fuera; si no (un guardado
      // de la persona en ese instante), a su sitio, antes que lo apartado: lo de la persona es lo último.
      for (const o of vl.filter((x) => bueno(x.retirado, '[qr]') && !hechos.has(x.retirado as string))) {
        const n = o.retirado as string
        const w = carpetaDe(o)
        const s = w === null ? null : lstatB(enFd(w, n))
        if (w === null || !s) continue
        if (esLoPuesto(enFd(w, n), o)) {
          unlinkSync(enFd(w, n))
          continue
        }
        const k = deHex(o.k)
        const d = enSuSitio(k)
        try {
          if (!d) throw new Error('no folder')
          ponerSinPisar(enFd(carpetaDe(o)!, n), enFd(d.fd, d.nombre))
          unlinkSync(enFd(carpetaDe(o)!, n))
        } catch {
          noVuelve(k, tr('motor.copia.tuyoEn', { ruta: mostrar(k), donde: donde(o, n) }))
        }
      }
      const puestos = new Map(vl.filter((o) => typeof o.puesto === 'string').map((o) => [o.puesto as string, o]))
      // Lo apartado: confirmada la vuelta, fuera si sigue igual; si no, a su sitio (quitando antes lo puesto, si sigue igual).
      for (const o of vl.filter((x) => bueno(x.aparte, 'a') && !hechos.has(x.aparte as string)).reverse()) {
        const n = o.aparte as string
        const k = deHex(o.k)
        const w = carpetaDe(o)
        const ap = w === null ? null : lstatB(enFd(w, n))
        if (w === null || !ap) continue
        const antes = tr('motor.copia.antes', { ruta: mostrar(k), donde: donde(o, n) })
        if (confirmada) {
          if (String(ap.ino) === o.ino && String(ap.size) === o.tam && String(ap.mtimeNs) === o.mtime) unlinkSync(enFd(w, n))
          else avisos.push(tr('motor.copia.cortadaAlAcabar', { antes }))
          continue
        }
        const d = enSuSitio(k)
        if (!d) {
          noVuelve(k, antes)
          continue
        }
        let ahora = lstatB(enFd(d.fd, d.nombre))
        if (ahora && ahora.ino === ap.ino) {
          // Ya había vuelto (murió entre ponerlo en su sitio y quitar el apartado): es el mismo fichero.
          unlinkSync(enFd(carpetaDe(o)!, n))
          vueltos++
          continue
        }
        const puesto = puestos.get(n)
        if (ahora && esLoPuesto(enFd(d.fd, d.nombre), puesto)) {
          // Lo que puso la vuelta: se aparta (anotado, sin pisar nada) y, si de verdad era lo puesto, fuera; si no, vuelve.
          let q = `${trabajo}-r${r++}`
          while (lstatB(enFd(d.fd, q))) q = `${trabajo}-r${r++}` // no pisar lo que dejó otra recuperación
          anotarR({
            retirado: q,
            en: hex(padre(k)),
            k: o.k,
            ino: puesto!.ino,
            ...(puesto!.tam !== undefined ? { tam: puesto!.tam, mtime: puesto!.mtime } : {}),
            ...(typeof puesto!.resumen === 'string' ? { resumen: puesto!.resumen } : {}),
          })
          renameSync(enFd(d.fd, d.nombre), enFd(d.fd, q))
          if (esLoPuesto(enFd(d.fd, q), puesto)) unlinkSync(enFd(d.fd, q))
          else {
            try {
              ponerSinPisar(enFd(d.fd, q), enFd(d.fd, d.nombre))
              unlinkSync(enFd(d.fd, q))
            } catch {
              noVuelve(k, tr('motor.copia.tuyoEn', { ruta: mostrar(k), donde: mostrar(padre(k) === '' ? q : `${padre(k)}/${q}`) }))
            }
          }
          anotarR({ hecho: q })
          ahora = lstatB(enFd(d.fd, d.nombre))
        }
        if (ahora) {
          // En su sitio hay algo que no puso la vuelta, o que la persona ha cambiado después: se queda, y lo de antes también.
          const editado = puesto !== undefined && String(ahora.ino) === puesto.ino
          noVuelve(k, tr(editado ? 'motor.copia.cambiadoDespuesAntes' : 'motor.copia.puestoDespues', { ruta: mostrar(k), antes }))
          continue
        }
        const w2 = carpetaDe(o)!
        try {
          ponerSinPisar(enFd(w2, n), enFd(d.fd, d.nombre))
          unlinkSync(enFd(w2, n))
          vueltos++
        } catch {
          noVuelve(k, antes)
        }
      }
      // Los temporales: copias de lo de la copia, no son de la persona.
      for (const o of vl.filter((x) => bueno(x.temp, 't'))) {
        const w = carpetaDe(o)
        if (w !== null) quitarSiEsta(enFd(w, o.temp as string))
      }
      if (tw >= 0) {
        for (const n of readdirSync(enFd(tw, '.'))) if (/^t\d+$/.test(n)) quitarSiEsta(enFd(tw, n))
        closeSync(tw)
        tw = -1
        try {
          rmdirSync(enFd(c.raiz, trabajo))
        } catch {
          if (avisos.length === avisosAntes) avisos.push(tr('motor.copia.quedaApartado', { ruta: join(proyecto, trabajo) }))
        }
      }
    } finally {
      if (jd >= 0) closeSync(jd)
      if (tw >= 0) closeSync(tw)
      c.cerrar()
      c2.cerrar()
    }
    if (confirmada) avisos.push(tr('motor.copia.habiaLlegado'))
    else {
      guardar = true
      const vuelto = vueltos > 0 ? tr('motor.copia.vuelto', { n: vueltos }) : ''
      avisos.push(
        noVueltos.size === 0
          ? tr('motor.copia.comoEstaba', { vuelto: vuelto ? ` (${vuelto})` : '' })
          : tr('motor.copia.noComoEstaba', { n: noVueltos.size, vuelto: vuelto ? `; ${vuelto}` : '' }),
      )
    }
  }
  return { avisos, guardar }
}

/** Las carpetas de copias de las demás sesiones (hermanas de `datos` con `sesion.jsonl`): para limpiar también las que no se retoman. */
export function basesHermanas(datos: string): string[] {
  const arriba = dirname(datos)
  let nombres: string[]
  try {
    nombres = readdirSync(arriba)
  } catch {
    return []
  }
  return nombres.map((n) => join(arriba, n)).filter((d) => d !== datos && existsSync(join(d, 'sesion.jsonl'))).map((d) => join(d, 'copias'))
}
