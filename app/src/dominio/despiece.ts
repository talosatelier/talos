// Despiece: deshacer el montaje declarado en `conjunto.montaje[]` (qué se mueve, hacia dónde, cuánto) en orden
// inverso. Cada paso lleva sus cuerpos en línea recta: `direccion` es hacia dónde se mueven al montar, así que al
// desmontar van al revés, `recorrido_mm` como mucho. El deslizador t ∈ [0, 1] reparte el tiempo a partes iguales
// entre los pasos: el último paso del montaje es el primero que se deshace.
// No se inventa nada: un cuerpo que no está en ningún paso no se mueve.

import type { Vec3 } from './colocacion.ts'
import { t } from '../idioma/idioma.ts'

export interface PasoMontaje {
  paso: string
  mueve: string[]
  direccion: Vec3
  recorrido_mm: number
}

export class ErrorDespiece extends Error {
  readonly codigo: string
  constructor(codigo: string, texto: string) {
    super(texto)
    this.codigo = codigo
  }
}

/** Por qué no se puede despiezar este montaje (o null si se puede). */
export function motivoSinDespiece(montaje: unknown): string | null {
  if (montaje === undefined || montaje === null) return t('despiece.sinMontaje')
  if (!Array.isArray(montaje) || montaje.length === 0) return t('despiece.sinPasos')
  for (const p of montaje as PasoMontaje[]) {
    const d = p?.direccion
    const ok =
      Array.isArray(p?.mueve) && p.mueve.every((x) => typeof x === 'string') &&
      Array.isArray(d) && d.length === 3 && d.every((x) => typeof x === 'number' && Number.isFinite(x)) &&
      Math.hypot(d[0], d[1], d[2]) > 0 &&
      typeof p.recorrido_mm === 'number' && Number.isFinite(p.recorrido_mm) && p.recorrido_mm > 0
    if (!ok) return t('despiece.pasoMalo', { paso: String(p?.paso) })
  }
  return null
}

/** Cuánto se ha deshecho cada paso (0 montado, 1 sacado del todo) con el deslizador en t. */
export function avanceDePasos(numPasos: number, t: number): number[] {
  const tt = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0))
  const avance: number[] = []
  for (let k = 0; k < numPasos; k++) {
    const j = numPasos - 1 - k // el último paso del montaje se deshace primero
    const s = (tt - j / numPasos) * numPasos
    avance.push(Math.min(1, Math.max(0, s)))
  }
  return avance
}

/** Desplazamiento de cada cuerpo o unión (por su id) con el deslizador en t. */
export function desplazamientos(montaje: PasoMontaje[], t: number): Map<string, Vec3> {
  const motivo = motivoSinDespiece(montaje)
  if (motivo) throw new ErrorDespiece('sin_montaje', motivo)
  const avance = avanceDePasos(montaje.length, t)
  const salida = new Map<string, Vec3>()
  montaje.forEach((p, k) => {
    const s = avance[k]!
    if (s === 0) return
    const [dx, dy, dz] = p.direccion
    const l = Math.hypot(dx, dy, dz)
    const f = (-p.recorrido_mm * s) / l
    for (const id of p.mueve) {
      const prev = salida.get(id) ?? [0, 0, 0]
      salida.set(id, [prev[0] + dx * f, prev[1] + dy * f, prev[2] + dz * f])
    }
  })
  return salida
}
