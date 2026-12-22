// Ficheros pequeños de la carpeta de datos de la app (ajustes, recientes): leerlos sin colgarse con lo que no es un
// fichero normal, escribirlos de golpe y barrer los temporales que deja un cierre a mitad de escribir. Sin Electron.

import { closeSync, constants, fstatSync, fsyncSync, lstatSync, mkdtempSync, openSync, readdirSync, readSync, renameSync, rmSync, writeSync } from 'node:fs'
import { dirname, join } from 'node:path'

export type Leido =
  | { tipo: 'no_hay' }
  | { tipo: 'texto'; texto: string }
  /** Hay algo con ese nombre que no es un fichero normal (enlace, tubería, carpeta…): no se lee. */
  | { tipo: 'raro' }
  /** Más grande que el máximo: no se lee. */
  | { tipo: 'grande' }
  /** No se pudo leer (permisos, disco…). */
  | { tipo: 'error'; codigo: string }

const codigo = (e: unknown) => String((e as NodeJS.ErrnoException)?.code ?? 'desconocido')

/**
 * Lee un fichero normal de como mucho `max` bytes. Lo que no es un fichero normal no se abre (`lstat` antes) y, por si
 * cambia entre medias, se abre sin seguir enlaces ni esperar a nadie y se vuelve a mirar qué es antes de leer.
 */
export function leerFicheroNormal(f: string, max: number): Leido {
  let st
  try {
    st = lstatSync(f)
  } catch (e) {
    const c = codigo(e)
    return c === 'ENOENT' || c === 'ENOTDIR' ? { tipo: 'no_hay' } : { tipo: 'error', codigo: c }
  }
  if (!st.isFile()) return { tipo: 'raro' }
  if (st.size > max) return { tipo: 'grande' }
  let fd: number
  try {
    fd = openSync(f, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  } catch (e) {
    const c = codigo(e)
    if (c === 'ENOENT') return { tipo: 'no_hay' }
    return c === 'ELOOP' ? { tipo: 'raro' } : { tipo: 'error', codigo: c }
  }
  try {
    const st2 = fstatSync(fd)
    if (!st2.isFile()) return { tipo: 'raro' }
    if (st2.size > max) return { tipo: 'grande' }
    const b = Buffer.alloc(max + 1)
    let n = 0
    for (;;) {
      const r = readSync(fd, b, n, b.length - n, null)
      if (r === 0) break
      n += r
      if (n > max) return { tipo: 'grande' }
    }
    return { tipo: 'texto', texto: b.subarray(0, n).toString('utf8') }
  } catch (e) {
    return { tipo: 'error', codigo: codigo(e) }
  } finally {
    closeSync(fd)
  }
}

let contador = 0

/** El nombre del temporal de `f` para este proceso: `<f>.<pid>.<n>.tmp` (lo que barre `barrerTemporales`). */
const temporal = (f: string) => `${f}.${process.pid}.${++contador}.tmp`

/**
 * Escribe `f` de golpe: un temporal nuevo en la misma carpeta, llevado al disco (`fsync`), y renombrado encima; después
 * se lleva al disco la carpeta (para que el renombre sobreviva a un corte de luz). Si algo falla, `f` queda como estaba
 * y el temporal se borra. `antesDeRenombrar` corre con el temporal ya escrito (para apartar el que había);
 * `alEscribir`, solo en pruebas (simular un disco lleno). Lanza el error del sistema (quien llama lo dice en llano).
 */
export function escribirDeGolpe(f: string, texto: string, o: { antesDeRenombrar?: () => void; alEscribir?: () => void } = {}): void {
  const tmp = temporal(f)
  let fd: number | null = null
  try {
    fd = openSync(tmp, 'wx', 0o600)
    o.alEscribir?.()
    const b = Buffer.from(texto, 'utf8')
    let n = 0
    while (n < b.length) n += writeSync(fd, b, n, b.length - n)
    fsyncSync(fd)
    closeSync(fd)
    fd = null
    o.antesDeRenombrar?.()
    renameSync(tmp, f)
  } catch (e) {
    if (fd !== null) {
      try {
        closeSync(fd)
      } catch {
        // ya cerrado
      }
    }
    rmSync(tmp, { force: true })
    throw e
  }
  try {
    const d = openSync(dirname(f), 'r')
    try {
      fsyncSync(d)
    } finally {
      closeSync(d)
    }
  } catch {
    // Algunos sistemas de ficheros no dejan llevar al disco una carpeta: el fichero ya está escrito y renombrado.
  }
}

/**
 * Borra los temporales de escritura de esos ficheros que quedaron a medias (la app se cerró o se mató mientras
 * escribía). Solo se llama al arrancar la instancia única de la app, cuando nadie más escribe en la carpeta.
 * Devuelve los que borró.
 */
export function barrerTemporales(dir: string, ficheros: readonly string[]): string[] {
  let nombres: string[]
  try {
    nombres = readdirSync(dir)
  } catch {
    return []
  }
  const borrados: string[] = []
  for (const n of nombres) {
    const m = /^(.+)\.\d+\.\d+\.tmp$/.exec(n)
    if (!m || !ficheros.includes(m[1]!)) continue
    try {
      if (!lstatSync(join(dir, n)).isFile()) continue
      rmSync(join(dir, n), { force: true })
      borrados.push(n)
    } catch {
      // se lo llevó otro o no se puede: se deja
    }
  }
  return borrados
}

const AVISO = /^talos-aviso-(\d+)-/

/**
 * La carpeta de datos temporal del aviso de «sin aislamiento», en `dir` (`/tmp`): `talos-aviso-<pid>-…`. Antes borra las
 * que dejaron otros avisos que no llegaron a cerrarse bien (los mataron, o Chromium se paró solo): de este usuario y con
 * su proceso ya muerto.
 */
export function carpetaDeAviso(dir: string): string {
  for (const n of readdirSync(dir)) {
    const pid = Number(AVISO.exec(n)?.[1])
    if (!pid) continue
    try {
      const s = lstatSync(join(dir, n))
      if (s.isDirectory() && s.uid === process.getuid?.() && !sigueVivo(pid)) rmSync(join(dir, n), { recursive: true, force: true })
    } catch {
      // se la llevó otro o no se puede: se deja
    }
  }
  return mkdtempSync(join(dir, `talos-aviso-${process.pid}-`))
}

function sigueVivo(pid: number): boolean {
  try {
    process.kill(pid, 0)
    return true
  } catch (e) {
    return codigo(e) !== 'ESRCH'
  }
}
