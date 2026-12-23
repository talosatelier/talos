// Colocación de un cuerpo en el conjunto (contrato ventana-api-v1 §4.3; assembly.schema.json `colocacion`):
// primero el giro alrededor del origen del cuerpo (eje + grados, mano derecha), después el traslado `position_mm`.
// Es la misma convención que `transformacion` de workers/talos_trabajadores/comun/ficha.py.

import { t } from '../idioma/idioma.ts'

export type Vec3 = [number, number, number]

export interface Colocacion {
  position_mm: Vec3
  rotation?: { axis: Vec3; degrees: number } | null
}

/** Matriz 3×3 por filas. */
export type Mat3 = [number, number, number, number, number, number, number, number, number]

export class ErrorColocacion extends Error {
  readonly codigo: string
  constructor(codigo: string, texto: string) {
    super(texto)
    this.codigo = codigo
  }
}

function esVec3(v: unknown): v is Vec3 {
  return Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && Number.isFinite(x))
}

/** El giro de una colocación como matriz 3×3 (fórmula de Rodrigues). Sin giro, la identidad. */
export function matrizDeGiro(giro: Colocacion['rotation']): Mat3 {
  if (giro === undefined || giro === null) return [1, 0, 0, 0, 1, 0, 0, 0, 1]
  if (!esVec3(giro.axis) || typeof giro.degrees !== 'number' || !Number.isFinite(giro.degrees)) {
    throw new ErrorColocacion('colocacion_no_valida', t('colocacion.giroMalo'))
  }
  const [ex, ey, ez] = giro.axis
  const n = Math.hypot(ex, ey, ez)
  if (n === 0) throw new ErrorColocacion('eje_nulo', t('colocacion.ejeNulo'))
  const x = ex / n
  const y = ey / n
  const z = ez / n
  const a = (giro.degrees * Math.PI) / 180
  const c = Math.cos(a)
  const s = Math.sin(a)
  const u = 1 - c
  return [
    u * x * x + c, u * x * y - s * z, u * x * z + s * y,
    u * x * y + s * z, u * y * y + c, u * y * z - s * x,
    u * x * z - s * y, u * y * z + s * x, u * z * z + c,
  ]
}

/**
 * Por qué una colocación no se puede usar (o null si se puede): la posición tiene que ser [x, y, z] finitos y el giro,
 * si lo hay, un eje [x, y, z] finito y no nulo y unos grados que sean un número finito. Es lo mismo que exige
 * `transformacion` de ficha.py; aquí se comprueba antes de dibujar para no romper el visor con un dato de fuera.
 */
const motivoEjeNulo = (): string => t('colocacion.ejeNuloCorto')

export function motivoColocacionNoValida(c: unknown): string | null {
  if (typeof c !== 'object' || c === null || Array.isArray(c)) return t('colocacion.noObjeto')
  const o = c as { position_mm?: unknown; rotation?: unknown }
  if (!esVec3(o.position_mm)) return t('colocacion.posicion')
  const g = o.rotation
  if (g === undefined || g === null) return null
  if (typeof g !== 'object' || Array.isArray(g)) return t('colocacion.giroNoObjeto')
  const { axis: eje, degrees: grados } = g as { axis?: unknown; degrees?: unknown }
  if (!esVec3(eje)) return t('colocacion.ejeMalo')
  if (Math.hypot(eje[0], eje[1], eje[2]) === 0) return motivoEjeNulo()
  if (grados === undefined) return t('colocacion.faltanGrados')
  if (typeof grados !== 'number' || !Number.isFinite(grados)) return t('colocacion.gradosMalos')
  // Números finitos pero extremos (grados de 1e308, un eje de módulo infinito) dan un giro con NaN o que no gira:
  // se mira la matriz que sale (N-6).
  if (!Number.isFinite(Math.hypot(eje[0], eje[1], eje[2])) || !matrizDeGiro({ axis: eje, degrees: grados }).every(Number.isFinite)) {
    return t('colocacion.incalculable')
  }
  return null
}

export function comprobarColocacion(c: unknown): asserts c is Colocacion {
  const motivo = motivoColocacionNoValida(c)
  if (motivo) throw new ErrorColocacion(motivo === motivoEjeNulo() ? 'eje_nulo' : 'colocacion_no_valida', t('colocacion.noValida', { motivo }))
}

/** Dónde cae el punto `p` (sistema del cuerpo) en el sistema del conjunto. */
export function colocarPunto(c: Colocacion, p: Vec3): Vec3 {
  comprobarColocacion(c)
  const m = matrizDeGiro(c.rotation)
  const [tx, ty, tz] = c.position_mm
  return [
    m[0] * p[0] + m[1] * p[1] + m[2] * p[2] + tx,
    m[3] * p[0] + m[4] * p[1] + m[5] * p[2] + ty,
    m[6] * p[0] + m[7] * p[1] + m[8] * p[2] + tz,
  ]
}

/** Una dirección (sin traslado) del sistema del cuerpo llevada al del conjunto. */
export function colocarDireccion(c: Colocacion, d: Vec3): Vec3 {
  comprobarColocacion(c)
  const m = matrizDeGiro(c.rotation)
  return [
    m[0] * d[0] + m[1] * d[1] + m[2] * d[2],
    m[3] * d[0] + m[4] * d[1] + m[5] * d[2],
    m[6] * d[0] + m[7] * d[1] + m[8] * d[2],
  ]
}

/** La colocación como matriz 4×4 en el orden por columnas que usa three.js (`Matrix4.fromArray`). */
export function matrizColocacion(c: Colocacion): number[] {
  comprobarColocacion(c)
  const m = matrizDeGiro(c.rotation)
  const [tx, ty, tz] = c.position_mm
  return [m[0], m[3], m[6], 0, m[1], m[4], m[7], 0, m[2], m[5], m[8], 0, tx, ty, tz, 1]
}
