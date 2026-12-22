// Lo que la ventana recuerda al recargarse (en la sesión, no en el disco): conjunto, lo elegido y la cámara.
// Se lee comprobando cada campo: lo guardado lo pudo escribir otra versión de la página.

import type { Vec3 } from './dominio/colocacion.ts'
import type { TipoCuerpo } from './visor/visor.ts'

export interface Elegido {
  id: string
  tipo: TipoCuerpo
}

export type Camara = { posicion: Vec3; objetivo: Vec3 }

export interface Guardado {
  conjuntoId: string | null
  elegido: Elegido | null
  camara: Camara | null
}

const CLAVE_GUARDADO = 'talos-ventana-vista'
const TIPOS = new Set<string>(['pieza', 'componente', 'tornillo'])

const esVec3 = (v: unknown): v is Vec3 =>
  Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && Number.isFinite(x))

export function leerGuardado(): Guardado {
  const vacio: Guardado = { conjuntoId: null, elegido: null, camara: null }
  try {
    const g = JSON.parse(sessionStorage.getItem(CLAVE_GUARDADO) ?? 'null') as Record<string, unknown> | null
    if (!g || typeof g !== 'object') return vacio
    const e = g.elegido as Record<string, unknown> | null
    const c = g.camara as Record<string, unknown> | null
    return {
      conjuntoId: typeof g.conjuntoId === 'string' ? g.conjuntoId : null,
      elegido: e && typeof e === 'object' && typeof e.id === 'string' && typeof e.tipo === 'string' && TIPOS.has(e.tipo) ? { id: e.id, tipo: e.tipo as TipoCuerpo } : null,
      camara: c && typeof c === 'object' && esVec3(c.posicion) && esVec3(c.objetivo) ? { posicion: c.posicion, objetivo: c.objetivo } : null,
    }
  } catch {
    return vacio
  }
}

export function guardar(g: Guardado): void {
  try {
    sessionStorage.setItem(CLAVE_GUARDADO, JSON.stringify(g))
  } catch {
    // sin almacenamiento: al recargar se pierde la vista, nada más
  }
}
