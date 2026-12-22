// Deja un proyecto listo para un encargo: la habilidad de TALOS en `.claude/skills/talos/` y su plantilla (`PROYECTO.md` y
// `etapas/`) en la raíz. No pisa nada: lo que ya está se queda como está, y se dice. No escribe a través de un enlace: podría
// llevar fuera del proyecto. Cada cosa aparece entera o no aparece (se escribe al lado y se pone en su sitio de golpe).
//
// Toca el disco del proyecto: corre en el proceso aparte (`aparte-proceso.ts`).

import { randomBytes } from 'node:crypto'
import { constants, copyFileSync, cpSync, linkSync, lstatSync, mkdirSync, readdirSync, renameSync, rmSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { t as tr } from '../../src/idioma/idioma.ts'

export type Preparado = { puestos: string[]; dejados: string[] } | { error: string }

const HABILIDAD = ['.claude', 'skills', 'talos']

export const hay = (r: string): boolean => {
  try {
    lstatSync(r)
    return true
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ENOENT') return false
    throw e
  }
}

export class NoSePuede extends Error {}

/** Por qué no se ha podido escribir, en llano. */
export function textoDeFallo(e: unknown, proyecto: string): string {
  const codigo = (e as NodeJS.ErrnoException).code
  return codigo === 'EACCES' || codigo === 'EPERM' || codigo === 'EROFS' ? tr('resto.prep.permisos', { ruta: proyecto })
    : codigo === 'ENOSPC' || codigo === 'EDQUOT' ? tr('resto.prep.sinSitio', { ruta: proyecto })
      : tr('resto.prep.fallo', { ruta: proyecto, codigo: codigo ?? (e as Error).message })
}

/** La carpeta `partes` dentro de `raiz`, creada si falta. Ninguna de ellas puede ser un enlace. */
export function carpeta(raiz: string, partes: string[]): string {
  let r = raiz
  for (const [i, p] of partes.entries()) {
    r = join(r, p)
    if (!hay(r)) mkdirSync(r)
    else if (!lstatSync(r).isDirectory()) throw new NoSePuede(tr('resto.prep.noCarpeta', { ruta: partes.slice(0, i + 1).join('/') }))
  }
  return r
}

/** Copia un fichero sin pisar: entero, o nada. Devuelve si lo ha puesto. */
function poner(de: string, a: string): boolean {
  if (hay(a)) return false
  const temporal = `${a}.${randomBytes(6).toString('hex')}.parcial`
  try {
    copyFileSync(de, temporal, constants.COPYFILE_EXCL)
    try {
      // Falla si entretanto ha aparecido otro con ese nombre.
      linkSync(temporal, a)
    } catch (e) {
      const codigo = (e as NodeJS.ErrnoException).code
      if (codigo === 'EEXIST') return false
      // Un disco sin enlaces duros (una memoria USB): la copia normal, que tampoco pisa.
      copyFileSync(temporal, a, constants.COPYFILE_EXCL)
    }
    return true
  } finally {
    rmSync(temporal, { force: true })
  }
}

/**
 * `habilidad`: la carpeta con `SKILL.md` y `plantilla/`, tal como va en el repo y en el paquete. `plantilla: false`: solo la
 * habilidad, para que el motor pueda leer sus etapas (H7); la plantilla la copia el agente cuando la habilidad se lo dice.
 */
export function prepararProyecto(proyecto: string, habilidad: string, o: { plantilla?: boolean } = {}): Preparado {
  const puestos: string[] = []
  const dejados: string[] = []
  const apuntar = (nombre: string, puesto: boolean) => (puesto ? puestos : dejados).push(nombre)
  try {
    if (!statSync(join(habilidad, 'SKILL.md')).isFile() || !statSync(join(habilidad, 'plantilla', 'PROYECTO.md')).isFile()) throw new Error()
  } catch {
    return { error: tr('resto.prep.sinHabilidad', { ruta: habilidad }) }
  }
  try {
    const nombre = HABILIDAD.join('/')
    const skills = carpeta(proyecto, HABILIDAD.slice(0, -1))
    const destino = join(skills, HABILIDAD.at(-1)!)
    // Si ya hay una (aunque sea otra versión, o de la persona), entera como está: a medias de dos sería peor.
    if (hay(destino)) apuntar(nombre, false)
    else {
      const temporal = join(skills, `.talos-${randomBytes(6).toString('hex')}`)
      try {
        cpSync(habilidad, temporal, { recursive: true, dereference: true })
        renameSync(temporal, destino)
      } finally {
        rmSync(temporal, { recursive: true, force: true })
      }
      apuntar(nombre, true)
    }
    const plantilla = join(habilidad, 'plantilla')
    const copiar = (partes: string[]) => {
      for (const d of readdirSync(join(plantilla, ...partes), { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
        const aqui = [...partes, d.name]
        if (d.isDirectory()) {
          const estaba = hay(join(proyecto, ...aqui))
          carpeta(proyecto, aqui)
          const antes = [puestos.length, dejados.length]
          copiar(aqui)
          // Una carpeta nueva se dice una vez, no fichero a fichero.
          if (!estaba) {
            puestos.length = antes[0]!
            dejados.length = antes[1]!
            apuntar(`${aqui.join('/')}/`, true)
          }
        } else apuntar(aqui.join('/'), poner(join(plantilla, ...aqui), join(proyecto, ...aqui)))
      }
    }
    if (o.plantilla !== false) copiar([])
    return { puestos, dejados }
  } catch (e) {
    if (e instanceof NoSePuede) return { error: e.message }
    return { error: textoDeFallo(e, proyecto) }
  }
}
