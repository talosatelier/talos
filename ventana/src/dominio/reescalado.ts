// Cambiar la fuerza de una simulación ya hecha sin recalcular (F1). Con elasticidad lineal, la misma fuerza × k (misma
// dirección, mismo sitio, mismos apoyos) da tensiones y desplazamientos × k. Quien simuló lo permite con
// `presentacion.reescalar_carga = {lineal: true, min, max}` (en la unidad de la carga); la ventana no lo supone. Aquí:
// si se puede y, si no, por qué (en llano); k; el paso del deslizador; lo que se escribe en la casilla; y los textos.

import type { Simulacion } from '../api/tipos.ts'
import { cifras, type Escala } from './simulacion.ts'
import { idioma, t } from '../idioma/idioma.ts'

/** Una simulación que se deja reescalar: la fuerza con que se simuló (su módulo) y el rango, en su unidad. */
export interface Reescalable {
  fuerza: number
  unidad: string
  min: number
  max: number
}

/** `motivo`: por qué no se deja (null si no lo pide: sin la clave, todo como siempre). */
export type LecturaReescalado = { reescalable: Reescalable; motivo: null } | { reescalable: null; motivo: string | null }

/** Lo más que se multiplica o se divide la carga: más allá, la deformada se sale de lo que se puede dibujar. */
const K_MAXIMO = 1e6

const no = (motivo: string): LecturaReescalado => ({ reescalable: null, motivo })

/** ¿Deja la simulación cambiar su fuerza? Nunca lanza: lo mal formado da su motivo. */
export function leerReescalado(s: Pick<Simulacion, 'presentacion' | 'cargas'>): LecturaReescalado {
  const r = s.presentacion?.reescalar_carga
  if (r === undefined || r === null) return { reescalable: null, motivo: null }
  if (typeof r !== 'object' || Array.isArray(r)) return no(t('sim.reesc.noObjeto'))
  const o = r as Record<string, unknown>
  if (o.lineal !== true) return no(t('sim.reesc.noLineal'))
  for (const k of ['min', 'max'] as const) {
    if (!Object.hasOwn(o, k)) return no(t('sim.reesc.falta', { k }))
    if (typeof o[k] !== 'number') return no(t('sim.reesc.noNumero', { k }))
    if (!Number.isFinite(o[k])) return no(t('sim.reesc.noFinito', { k }))
  }
  const min = o.min as number
  const max = o.max as number
  if (!(min > 0)) return no(t('sim.reesc.minCero', { min: cifras(min) }))
  if (!(min < max)) return no(t('sim.reesc.minMax', { min: cifras(min), max: cifras(max) }))
  if (s.cargas.length === 0) return no(t('sim.reesc.sinCarga'))
  if (s.cargas.length > 1) return no(t('sim.reesc.variasCargas', { n: s.cargas.length }))
  const c = s.cargas[0]!
  if (c.tipo !== 'fuerza') return no(t('sim.reesc.noFuerza', { tipo: String(c.tipo) }))
  const fuerza = Math.hypot(...c.vector)
  const rango = { fuerza, unidad: c.unidad, min, max }
  if (!(fuerza >= min && fuerza <= max)) {
    return no(t('sim.reesc.fuera', { fuerza: textoDeFuerza(fuerza, c.unidad), rango: textoDeRango(rango) }))
  }
  if (max / fuerza > K_MAXIMO || fuerza / min > K_MAXIMO) return no(t('sim.reesc.millon', { rango: textoDeRango(rango) }))
  return { reescalable: rango, motivo: null }
}

/** k = F′/F; exactamente 1 a la fuerza con que se simuló. */
export function factorDeCarga(fuerza: number, r: Reescalable): number {
  return fuerza === r.fuerza ? 1 : fuerza / r.fuerza
}

/** La potencia de 10 por debajo de la centésima parte del rango (de 1 a 50: 0,1). */
export function pasoDeFuerza(r: Pick<Reescalable, 'min' | 'max'>): number {
  return 10 ** Math.floor(Math.log10((r.max - r.min) / 100))
}

/** Lo que se ve es lo que se usa: si se enseña igual que la fuerza simulada, es ella (k = 1). */
function laSimuladaSiSeVeIgual(f: number, r: Reescalable): number {
  return cifras(f) === cifras(r.fuerza) ? r.fuerza : f
}

/** La fuerza que da el deslizador en `v`: en su paso, dentro del rango. */
export function fuerzaDelDeslizador(v: number, r: Reescalable): number {
  const paso = pasoDeFuerza(r)
  const decimales = Math.max(0, -Math.floor(Math.log10(paso)))
  const f = Math.min(r.max, Math.max(r.min, Number((Math.round(v / paso) * paso).toFixed(decimales))))
  return laSimuladaSiSeVeIgual(f, r)
}

const NUMERO = /^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/

/** Lo escrito en la casilla: un número con coma o punto (y si acaso la unidad), dentro del rango; si no, por qué. */
export function fuerzaEscrita(texto: string, r: Reescalable): { fuerza: number; error: null } | { fuerza: null; error: string } {
  let escrito = texto.trim()
  if (r.unidad && escrito.endsWith(r.unidad)) escrito = escrito.slice(0, -r.unidad.length).trim()
  if (texto.trim() === '') return { fuerza: null, error: t('sim.reesc.escribe', { rango: textoDeRango(r) }) }
  if (!NUMERO.test(escrito)) return { fuerza: null, error: t('sim.reesc.noEsNumero', { texto: texto.trim(), rango: textoDeRango(r) }) }
  const v = Number(escrito.replace(',', '.'))
  if (!(v >= r.min && v <= r.max)) return { fuerza: null, error: t('sim.reesc.fueraRango', { valor: idioma() === 'es' ? escrito.replace('.', ',') : escrito.replace(',', '.'), rango: textoDeRango(r) }) }
  // Tres cifras, como todo lo que se enseña.
  const f = Math.min(r.max, Math.max(r.min, Number(v.toPrecision(3))))
  return { fuerza: laSimuladaSiSeVeIgual(f, r), error: null }
}

/** «25 N». */
export function textoDeFuerza(f: number, unidad: string): string {
  return `${cifras(f)}${unidad ? ` ${unidad}` : ''}`
}

/** «de 1 a 50 N». */
export function textoDeRango(r: Pick<Reescalable, 'min' | 'max' | 'unidad'>): string {
  return t('sim.reesc.rango', { min: cifras(r.min), max: textoDeFuerza(r.max, r.unidad) })
}

/** La marca del título con la fuerza cambiada: «reescalado desde 10 N · no es un cálculo nuevo». */
export function marcaDeReescalado(r: Reescalable): string {
  return t('sim.reesc.marca', { fuerza: textoDeFuerza(r.fuerza, r.unidad) })
}

/** La marca de la escala: «reescalado de 10 N a 25 N». */
export function reescaladoEnLaEscala(r: Reescalable, fuerza: number): string {
  return t('sim.reesc.enEscala', { desde: textoDeFuerza(r.fuerza, r.unidad), a: textoDeFuerza(fuerza, r.unidad) })
}

/** Encima de los números y los supuestos de quien simuló, que no se tocan. */
export function lineaDelCalculoOriginal(r: Reescalable): string {
  return t('sim.reesc.original', { fuerza: textoDeFuerza(r.fuerza, r.unidad) })
}

/** Lo mismo en la columna, donde no se ve la marca del visor: «Reescalado a 25 N. Lo que sigue es del cálculo original, a 10 N.» */
export function avisoDeReescalado(r: Reescalable, fuerza: number): string {
  return t('sim.reesc.aviso', { fuerza: textoDeFuerza(fuerza, r.unidad), original: lineaDelCalculoOriginal(r) })
}

/** Lo que el reescalado no cubre (una vez, junto al control). */
export const textoNoCubreReescalado = (): string => t('sim.reesc.noCubre')

/** Lo que dicen los textos de la escala (mínimo y máximo reales) con la fuerza × k; la escala de colores no se mueve. */
export function escalaReescalada<E extends Escala>(e: E, k: number): E {
  return k === 1 ? e : { ...e, min: e.min * k, max: e.max * k }
}
