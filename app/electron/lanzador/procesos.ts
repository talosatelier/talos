// Procesos de los agentes (§3): hora de arranque de un pid (Linux, `/proc/<pid>/stat`), el registro de agentes en la
// carpeta de datos, el cierre por pasos y la limpieza de huérfanos al arrancar. Un pid solo vale junto a su hora de
// arranque: el sistema reutiliza los números y matar por pid a secas podría matar a otro proceso.

import { closeSync, constants, copyFileSync, fsyncSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, rmSync, writeSync } from 'node:fs'
import { basename, dirname } from 'node:path'
import type { Writable } from 'node:stream'
import { t as tr } from '../../src/idioma/idioma.ts'

/**
 * Hora de arranque del proceso (campo 22 de `/proc/<pid>/stat`, en tics desde que arrancó el equipo), o null si no
 * existe, ya terminó (zombi) o no se puede leer. El nombre del programa (campo 2) va entre paréntesis y puede llevar
 * espacios y paréntesis: se lee lo que hay tras el último «)».
 */
export function leerInicioProceso(pid: number): string | null {
  if (!Number.isSafeInteger(pid) || pid <= 0) return null
  let s: string
  try {
    s = readFileSync(`/proc/${pid}/stat`, 'utf8')
  } catch {
    return null
  }
  const i = s.lastIndexOf(')')
  if (i < 0) return null
  const campos = s.slice(i + 2).split(' ')
  // Tras «)»: estado (3), ppid (4)… inicio es el 22, o sea el índice 19 de aquí.
  if (campos[0] === 'Z' || campos[0] === 'X') return null
  const inicio = campos[19]
  return inicio !== undefined && /^\d+$/.test(inicio) ? inicio : null
}

/** ¿Vive el proceso (y no es un zombi)? */
export const vivo = (pid: number): boolean => leerInicioProceso(pid) !== null

/** Los descendientes vivos de un proceso, de los más cercanos a los más lejanos (por el ppid de `/proc/<pid>/stat`). */
export function descendientes(pid: number): number[] {
  const hijos = new Map<number, number[]>()
  let nombres: string[] = []
  try {
    nombres = readdirSync('/proc')
  } catch {
    return []
  }
  for (const n of nombres) {
    if (!/^\d+$/.test(n)) continue
    try {
      const s = readFileSync(`/proc/${n}/stat`, 'utf8')
      const ppid = Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[1])
      hijos.set(ppid, [...(hijos.get(ppid) ?? []), Number(n)])
    } catch {
      // ya no está
    }
  }
  const r: number[] = []
  for (let cola = [pid]; cola.length > 0;) {
    const h = hijos.get(cola.shift()!) ?? []
    r.push(...h)
    cola.push(...h)
  }
  return r.filter(vivo)
}

/** Los procesos vivos de un grupo (campo 5 de `/proc/<pid>/stat`). */
export function delGrupo(grupo: number): number[] {
  let nombres: string[] = []
  try {
    nombres = readdirSync('/proc')
  } catch {
    return []
  }
  return nombres.filter((n) => /^\d+$/.test(n)).map(Number).filter((p) => {
    try {
      const s = readFileSync(`/proc/${p}/stat`, 'utf8')
      return Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[2]) === grupo && vivo(p)
    } catch {
      return false
    }
  })
}

/** La línea de órdenes de un proceso (vacía si ya no está). */
export function lineaDeOrdenes(pid: number): string[] {
  try {
    return readFileSync(`/proc/${pid}/cmdline`, 'utf8').split('\0').slice(0, -1)
  } catch {
    return []
  }
}

export interface EntradaRegistro {
  agente: string
  sesion: string
  pid: number
  /** Hora de arranque del proceso, tal como la da `leerInicioProceso`. */
  inicio: string
  carpeta: string
  cuenta: string
  creado: number
}

/** Escribe un fichero entero o nada: temporal en la misma carpeta, a disco, y se renombra encima. */
export function escribirEntero(ruta: string, datos: string): void {
  mkdirSync(dirname(ruta), { recursive: true, mode: 0o700 })
  const tmp = `${ruta}.${process.pid}.parcial`
  const fd = openSync(tmp, 'w', 0o600)
  try {
    try {
      // Con el disco casi lleno, `writeSync` escribe menos de lo pedido sin dar error: se sigue hasta acabar o hasta que falle.
      const b = Buffer.from(datos)
      for (let hecho = 0; hecho < b.length;) hecho += writeSync(fd, b, hecho, b.length - hecho)
      fsyncSync(fd)
    } finally {
      closeSync(fd)
    }
    renameSync(tmp, ruta)
  } catch (e) {
    // Disco lleno o similar: el fichero de antes queda tal cual, y el temporal a medias no se deja.
    rmSync(tmp, { force: true })
    throw e
  }
  try {
    const d = openSync(dirname(ruta), 'r')
    try { fsyncSync(d) } finally { closeSync(d) }
  } catch {
    // Algunos sistemas de ficheros no dejan sincronizar una carpeta: el renombrado ya es atómico.
  }
}

/**
 * Un fichero de datos que la persona puede editar a mano (`cuentas.json`, `perfiles.json`; I4), tal cual está: para
 * escribir encima conservando lo que esta versión no entiende, o para no escribir si no se puede leer.
 */
export type Editable = { estado: 'no_hay' } | { estado: 'roto' } | { estado: 'ok'; json: Record<string, unknown>; lista: unknown[] }

export function leerEditable(ruta: string, formato: string, clave: string): Editable {
  let texto: string
  try {
    texto = readFileSync(ruta, 'utf8')
  } catch (e) {
    return (e as { code?: unknown }).code === 'ENOENT' ? { estado: 'no_hay' } : { estado: 'roto' }
  }
  try {
    const j = JSON.parse(texto) as unknown
    if (j === null || typeof j !== 'object' || Array.isArray(j)) return { estado: 'roto' }
    const o = j as Record<string, unknown>
    const lista = o[clave]
    if (o.formato !== formato || !Array.isArray(lista)) return { estado: 'roto' }
    return { estado: 'ok', json: o, lista }
  } catch {
    return { estado: 'roto' }
  }
}

/**
 * Aparta una copia de un fichero que no se entiende (`<nombre>.roto-<fecha>`, junto a él) y devuelve su nombre; si
 * ya hay una copia igual, esa.
 */
export function apartarCopia(ruta: string): string | null {
  let datos: Buffer
  try {
    datos = readFileSync(ruta)
  } catch {
    return null
  }
  const nombre = basename(ruta)
  try {
    for (const n of readdirSync(dirname(ruta))) {
      if (n.startsWith(`${nombre}.roto-`) && readFileSync(`${dirname(ruta)}/${n}`).equals(datos)) return n
    }
    const copia = `${nombre}.roto-${new Date().toISOString().replace(/[:.]/g, '-')}`
    copyFileSync(ruta, `${dirname(ruta)}/${copia}`, constants.COPYFILE_EXCL)
    return copia
  } catch (e) {
    console.error('launcher: a copy could not be set aside of', ruta, e)
    return null
  }
}

/** Lo que se le dice a la persona de un fichero suyo que no se entiende (y no se pisa). */
export function textoDeRoto(ruta: string): string {
  const copia = apartarCopia(ruta)
  return tr('resto.roto', { fichero: basename(ruta), copia: copia ? tr('resto.roto.copia', { copia }) : '' })
}

const FORMATO = 'talos-agentes-registro/1'

/** Los agentes con proceso vivo, apuntados en disco antes de usar su proceso. */
export class Registro {
  readonly ruta: string
  constructor(ruta: string) {
    this.ruta = ruta
  }

  /** `roto`: el fichero existe y no se entiende (entonces no se toma por vacío: no se sabe qué hay vivo). */
  leer(): { entradas: EntradaRegistro[]; roto: boolean } {
    let s: string
    try {
      s = readFileSync(this.ruta, 'utf8')
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code === 'ENOENT') return { entradas: [], roto: false }
      return { entradas: [], roto: true }
    }
    try {
      const j = JSON.parse(s) as { formato?: unknown; agentes?: unknown }
      if (j.formato !== FORMATO || !Array.isArray(j.agentes)) return { entradas: [], roto: true }
      const entradas = j.agentes.filter((e): e is EntradaRegistro => {
        const o = e as Partial<EntradaRegistro>
        return typeof o?.agente === 'string' && typeof o.sesion === 'string' && Number.isSafeInteger(o.pid) && typeof o.inicio === 'string' && typeof o.carpeta === 'string' && typeof o.cuenta === 'string'
      })
      return { entradas, roto: entradas.length !== j.agentes.length }
    } catch {
      return { entradas: [], roto: true }
    }
  }

  private escribir(entradas: EntradaRegistro[]): void {
    escribirEntero(this.ruta, `${JSON.stringify({ formato: FORMATO, agentes: entradas }, null, 1)}\n`)
  }

  poner(e: EntradaRegistro): void {
    const { entradas } = this.leer()
    this.escribir([...entradas.filter((x) => x.agente !== e.agente), e])
  }

  quitar(agente: string): void {
    const { entradas, roto } = this.leer()
    if (roto) return
    this.escribir(entradas.filter((x) => x.agente !== agente))
  }

  vaciar(): void {
    this.escribir([])
  }
}

export interface Plazos {
  /** Desde la interrupción (entrada cerrada y SIGINT) hasta SIGTERM. El contrato pide 3 s. */
  interrumpir: number
  /** Desde SIGTERM hasta SIGKILL. El contrato pide 2 s. */
  terminar: number
}
export const PLAZOS: Plazos = { interrumpir: 3000, terminar: 2000 }

function senal(pid: number, s: NodeJS.Signals, grupo = false): void {
  try {
    process.kill(grupo ? -pid : pid, s)
  } catch {
    // ya no está (o no es jefe de grupo)
  }
}

/** Espera a que deje de seguir; true si vence el plazo. Con el reloj que se para al suspender el equipo, no con la hora. */
async function esperar(sigue: () => boolean, ms: number): Promise<boolean> {
  const t0 = performance.now()
  while (sigue()) {
    if (performance.now() - t0 >= ms) return true
    await new Promise((r) => setTimeout(r, 25))
  }
  return false
}

/**
 * Para un agente por pasos (§3): se cierra su entrada y se le interrumpe (SIGINT, que acaba la respuesta en curso);
 * si a los `interrumpir` ms sigue, SIGTERM; si a los `terminar` ms sigue, SIGKILL a él y a su grupo (sus servidores
 * MCP y lo que lanzó). «Sigue» quiere decir: el pid existe con la misma hora de arranque. Devuelve el paso que bastó.
 * `primero: 'salir'` (el motor de TALOS): quien llama ya le ha pedido salir por su entrada; no se le manda SIGINT, solo se le espera.
 */
export async function pararPorPasos(p: { pid: number; inicio: string; entrada?: Writable | null }, plazos: Plazos = PLAZOS, primero: 'sigint' | 'salir' = 'sigint'): Promise<'interrumpir' | 'sigterm' | 'sigkill' | 'ya_no_estaba'> {
  const sigue = () => leerInicioProceso(p.pid) === p.inicio
  if (!sigue()) return 'ya_no_estaba'
  try {
    p.entrada?.end()
  } catch {
    // ya cerrada
  }
  if (primero === 'sigint') senal(p.pid, 'SIGINT')
  if (!(await esperar(sigue, plazos.interrumpir))) return 'interrumpir'
  senal(p.pid, 'SIGTERM')
  if (!(await esperar(sigue, plazos.terminar))) return 'sigterm'
  if (sigue()) {
    senal(p.pid, 'SIGKILL', true)
    senal(p.pid, 'SIGKILL')
  }
  await esperar(sigue, 1000)
  return 'sigkill'
}

/**
 * Lo que quede del grupo de un agente que ya ha salido (órdenes, servidores MCP): medio segundo para acabar solo, SIGTERM
 * y, al segundo, SIGKILL. El número del grupo no se reutiliza mientras le quede alguien; si su jefe vuelve a existir, ya es de otro y no se toca.
 */
export async function acabarGrupo(grupo: number): Promise<void> {
  const quedan = () => !vivo(grupo) && delGrupo(grupo).length > 0
  if (!(await esperar(quedan, 500))) return
  senal(grupo, 'SIGTERM', true)
  if (await esperar(quedan, 1000)) senal(grupo, 'SIGKILL', true)
}

/** Espera (2 s como mucho) a que de un proceso al que se acaba de matar no quede nada, ni de su grupo. */
export async function esperarMuerto(pid: number): Promise<void> {
  await esperar(() => vivo(pid) || delGrupo(pid).length > 0, 2000)
}

/** Último recurso (la aplicación sale sin pasar por el cierre): SIGKILL ya, sin esperar, a cada grupo apuntado vivo. */
export function matarYa(p: { pid: number; inicio: string }): void {
  if (leerInicioProceso(p.pid) !== p.inicio) return
  senal(p.pid, 'SIGKILL', true)
  senal(p.pid, 'SIGKILL')
}

/**
 * Al arrancar la aplicación (§3): lo apuntado en el registro quedó de una vez anterior. Los que siguen vivos con su
 * misma hora de arranque se paran por pasos; los demás ya no están (o su número es ahora de otro proceso, al que no
 * se toca). Todos salen como muertos y el registro queda vacío. Con el registro ilegible no se mata nada.
 */
export async function limpiarHuerfanos(r: Registro, plazos: Plazos = PLAZOS): Promise<{ matados: EntradaRegistro[]; muertos: EntradaRegistro[]; roto: boolean }> {
  const { entradas, roto } = r.leer()
  if (roto) return { matados: [], muertos: [], roto: true }
  const vivos = entradas.filter((e) => leerInicioProceso(e.pid) === e.inicio)
  await Promise.all(vivos.map((e) => pararPorPasos({ pid: e.pid, inicio: e.inicio }, plazos)))
  // Con el registro ya vacío no se escribe nada (al arrancar la app, nada de disco sin necesidad).
  if (entradas.length > 0) r.vaciar()
  return { matados: vivos, muertos: entradas, roto: false }
}
