// Formas simplificadas de lo que no es una pieza impresa: componentes comprados (las `formas` de su ficha, cajas y
// cilindros en el sistema del componente) y tornillos (un cilindro por su designación, «M2x6» = Ø2 × 6 de largo,
// desde el punto bajo la cabeza en la dirección `eje`). No se dibuja nada que no diga la ficha o la designación:
// los tornillos van sin cabeza porque el conjunto no da sus medidas.

import type { Vec3 } from './colocacion.ts'
import { t } from '../idioma/idioma.ts'

export interface Tornillo {
  diametro: number
  largo: number
}

/** «M2x6», «M2.5x8», «m3 x 10», «M2,5×8» → diámetro y largo en mm; otra cosa → null. */
export function leerDesignacion(designacion: unknown): Tornillo | null {
  if (typeof designacion !== 'string') return null
  const m = /^\s*[mM]\s*(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)\s*$/.exec(designacion)
  if (!m) return null
  const diametro = Number(m[1]!.replace(',', '.'))
  const largo = Number(m[2]!.replace(',', '.'))
  if (!(diametro > 0) || !(largo > 0)) return null
  return { diametro, largo }
}

export type Primitiva =
  | { tipo: 'caja'; parte: string; min: Vec3; max: Vec3 }
  | { tipo: 'cilindro'; parte: string; base: Vec3; eje: Vec3; radio: number; largo: number }

export interface FormasLeidas {
  primitivas: Primitiva[]
  /** Formas de la ficha que no se pueden dibujar, con el porqué. */
  descartadas: string[]
}

function vec3(v: unknown): v is Vec3 {
  return Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && Number.isFinite(x))
}

/** Las `formas` de una ficha, comprobadas. Lo que no cuadra se descarta y se dice. */
export function formasDeFicha(ficha: unknown): FormasLeidas {
  const primitivas: Primitiva[] = []
  const descartadas: string[] = []
  const formas = (ficha as { shapes?: unknown } | null)?.shapes
  if (!Array.isArray(formas) || formas.length === 0) {
    return { primitivas, descartadas: [t('formas.sinFormas')] }
  }
  formas.forEach((f: Record<string, unknown>, i: number) => {
    const parte = typeof f?.component_part === 'string' ? f.component_part : 'no part'
    if (f?.type === 'box' && vec3(f.min) && vec3(f.max) && f.min.every((x, k) => x < (f.max as Vec3)[k]!)) {
      primitivas.push({ tipo: 'caja', parte, min: f.min, max: f.max })
    } else if (
      f?.type === 'cylinder' && vec3(f.center) && vec3(f.axis) && Math.hypot(...f.axis) > 0 &&
      typeof f.radius === 'number' && f.radius > 0 && typeof f.length === 'number' && f.length > 0
    ) {
      const l = Math.hypot(...f.axis)
      primitivas.push({ tipo: 'cilindro', parte, base: f.center, eje: [f.axis[0] / l, f.axis[1] / l, f.axis[2] / l], radio: f.radius, largo: f.length })
    } else {
      descartadas.push(t('formas.formaMala', { i: i + 1, tipo: String(f?.type) }))
    }
  })
  return { primitivas, descartadas }
}

/** El cilindro de un tornillo en el sistema del conjunto, o null con el motivo. */
export function cilindroDeTornillo(union: {
  posicion_mm?: unknown
  eje?: unknown
  tornillo?: { designacion?: unknown }
}): { primitiva: Primitiva; tornillo: Tornillo } | { motivo: string } {
  const tornillo = leerDesignacion(union.tornillo?.designacion)
  if (!tornillo) return { motivo: t('formas.designacion', { designacion: String(union.tornillo?.designacion) }) }
  if (!vec3(union.posicion_mm) || !vec3(union.eje) || Math.hypot(...union.eje) === 0) {
    return { motivo: t('formas.sinPosicion') }
  }
  const l = Math.hypot(...union.eje)
  const eje: Vec3 = [union.eje[0] / l, union.eje[1] / l, union.eje[2] / l]
  return {
    tornillo,
    primitiva: { tipo: 'cilindro', parte: 'tornillo', base: union.posicion_mm, eje, radio: tornillo.diametro / 2, largo: tornillo.largo },
  }
}
