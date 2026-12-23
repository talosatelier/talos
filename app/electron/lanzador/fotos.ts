// Las fotos de un mensaje, en la carpeta del proyecto (D-190): el agente las puede volver a mirar cuando ya no las tenga
// delante, y el que venga después también. Cada envío, en una carpeta nueva con su fecha, con sus comentarios al lado. No pisa
// nada y no escribe a través de un enlace: podría llevar fuera del proyecto. La carpeta aparece entera o no aparece.
//
// Toca el disco del proyecto: corre en el proceso aparte (`aparte-proceso.ts`).

import { createHash, randomBytes } from 'node:crypto'
import { closeSync, constants, fstatSync, lstatSync, mkdirSync, openSync, readFileSync, renameSync, rmdirSync, rmSync, unlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Foto, FotoGuardada } from '../../src/api/agentes.ts'
import { carpeta, hay, NoSePuede, textoDeFallo } from './preparar.ts'

/** Los bytes van en base64: el pedido es JSON. */
export interface FotoPedida { tipo: Foto['tipo']; datos: string; comentario: string }
/** `creadas`: las carpetas que no estaban (de fuera adentro), para poder deshacerlo sin tocar nada más. */
export type Guardadas = { fotos: FotoGuardada[]; creadas: string[] } | { error: string }
export type FotoLeida = { tipo: Foto['tipo']; datos: string } | { falta: 'no_esta' | 'cambiada' }

const EXTENSION: Record<Foto['tipo'], string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp' }
const COMENTARIOS = 'comments.txt'
/**
 * Lo único que se lee por aquí: lo que escribe `guardarFotos`. `encargo/fotos-…` and `fotos/…` are the names of the beta (v0.1.0-beta):
 * conversations saved then still name them. They are only read; nothing writes them any more.
 */
const RUTA = /^(?:brief\/photos-|photos\/|encargo\/fotos-|fotos\/)\d{4}-\d{2}-\d{2}-\d{4}(?:-\d{1,3})?\/foto-[1-8]\.(?:png|jpg|webp)$/

export const huellaDe = (b: Uint8Array): string => createHash('sha256').update(b).digest('hex')

/** La fecha y la hora de aquí (no la de Greenwich), para el nombre de la carpeta. */
export function cuandoEs(d: Date): string {
  const dos = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}-${dos(d.getHours())}${dos(d.getMinutes())}`
}

/** `encargo`: son las del encargo nuevo y van con él (`brief/`, que cubre su vale); si no, en `photos/`. */
export function guardarFotos(proyecto: string, fotos: FotoPedida[], encargo: boolean, cuando: string): Guardadas {
  const creadas: string[] = []
  const raiz = encargo ? 'brief' : 'photos'
  try {
    const faltaba = !hay(join(proyecto, raiz))
    const dentro = carpeta(proyecto, [raiz])
    if (faltaba) creadas.push(raiz)
    const temporal = join(dentro, `.talos-${randomBytes(6).toString('hex')}`)
    const guardadas: Omit<FotoGuardada, 'ruta'>[] = []
    const nombres: string[] = []
    try {
      mkdirSync(temporal)
      const notas: string[] = []
      for (const [i, f] of fotos.entries()) {
        const datos = Buffer.from(f.datos, 'base64')
        const nombre = `foto-${i + 1}.${EXTENSION[f.tipo]}`
        writeFileSync(join(temporal, nombre), datos, { flag: 'wx' })
        nombres.push(nombre)
        notas.push(`${nombre}\n${f.comentario.trim() === '' ? '(no comment)' : f.comentario}\n`)
        guardadas.push({ tipo: f.tipo, comentario: f.comentario, huella: huellaDe(datos) })
      }
      writeFileSync(join(temporal, COMENTARIOS), notas.join('\n'), { flag: 'wx' })
      const base = encargo ? `photos-${cuando}` : cuando
      let nombre = base
      for (let n = 2; hay(join(dentro, nombre)); n++) nombre = `${base}-${n}`
      renameSync(temporal, join(dentro, nombre))
      const ruta = `${raiz}/${nombre}`
      creadas.push(ruta)
      return { fotos: guardadas.map((g, i) => ({ ruta: `${ruta}/${nombres[i]!}`, ...g })), creadas }
    } finally {
      rmSync(temporal, { recursive: true, force: true })
    }
  } catch (e) {
    quitarFotos(proyecto, creadas, [])
    return { error: e instanceof NoSePuede ? e.message : textoDeFallo(e, proyecto) }
  }
}

/** Deshace un guardado que no llegó a mandarse: solo los ficheros que puso, y sus carpetas si se quedan vacías. */
export function quitarFotos(proyecto: string, creadas: string[], rutas: string[]): void {
  const envio = creadas.at(-1)
  for (const r of [...rutas, ...(envio && rutas.length > 0 ? [`${envio}/${COMENTARIOS}`] : [])]) {
    try { unlinkSync(join(proyecto, r)) } catch { /* ya no está */ }
  }
  for (const c of [...creadas].reverse()) {
    try { rmdirSync(join(proyecto, c)) } catch { /* ha entrado algo más: se queda */ }
  }
}

/** La foto que se guardó, si sigue ahí y es la misma. Nunca a través de un enlace. */
export function leerFoto(proyecto: string, f: FotoGuardada, maximo: number): FotoLeida {
  if (!RUTA.test(f.ruta)) return { falta: 'no_esta' }
  const partes = f.ruta.split('/')
  try {
    for (let i = 1; i < partes.length; i++) if (!lstatSync(join(proyecto, ...partes.slice(0, i))).isDirectory()) return { falta: 'no_esta' }
    const fd = openSync(join(proyecto, f.ruta), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
    try {
      const s = fstatSync(fd)
      if (!s.isFile()) return { falta: 'no_esta' }
      if (s.size > maximo) return { falta: 'cambiada' }
      const datos = readFileSync(fd)
      return huellaDe(datos) === f.huella ? { tipo: f.tipo, datos: datos.toString('base64') } : { falta: 'cambiada' }
    } finally {
      closeSync(fd)
    }
  } catch {
    return { falta: 'no_esta' }
  }
}
