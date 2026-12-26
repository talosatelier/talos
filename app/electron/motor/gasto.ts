// Gasto y contexto (MOTOR.md §4). El gasto sale de los tokens que devuelve el proveedor y del precio de la lista; antes de cada
// llamada se mira lo peor que puede costar (entrada estimada + salida máxima). Sin precio de entrada o de salida el tope de gasto
// no vale y se dice. El contexto se cuenta con lo que devuelve el proveedor; al 85 % de la ventana declarada se para. Sin efectos.

import type { Precio, Tokens } from './protocolo.ts'

/** Tope de salida por respuesta, el mismo que con Claude Code (`lanzador/medido.ts`). */
export const SALIDA_MAX_TOKENS = 32_000
/** Fracción de la ventana a la que el motor para y lo dice. */
export const CONTEXTO_LLENO = 0.85
/**
 * Una escritura en la caché de Anthropic cuesta 1,25 veces la entrada (caché de 5 minutos, su página de precios). La lista no
 * trae ese precio: se usa este factor sobre el de entrada.
 */
export const FACTOR_CACHE_CREADA = 1.25
/** Lo que se cuenta por imagen al estimar (por lo alto: una imagen de 1568 px de lado son unos 1600 tokens en Anthropic). */
export const TOKENS_POR_IMAGEN = 2000

export const tokensCero = (): Tokens => ({ entrada: 0, salida: 0, cache_leida: 0, cache_creada: 0 })
export const sumarTokens = (a: Tokens, b: Tokens): Tokens => ({
  entrada: a.entrada + b.entrada, salida: a.salida + b.salida, cache_leida: a.cache_leida + b.cache_leida, cache_creada: a.cache_creada + b.cache_creada,
})

/** ¿Se puede vigilar un tope de gasto con este precio? Hace falta el de entrada y el de salida. */
export const conPrecio = (p: Precio | null): p is Precio & { entrada: number; salida: number } => p !== null && p.entrada !== null && p.salida !== null

/** Lo que cuestan unos tokens con el precio de la lista (USD), o null si falta el precio. */
export function coste(t: Tokens, p: Precio | null): number | null {
  if (!conPrecio(p)) return null
  const leida = p.cache_leida ?? p.entrada
  return (t.entrada * p.entrada + t.cache_leida * leida + t.cache_creada * p.entrada * FACTOR_CACHE_CREADA + t.salida * p.salida) / 1e6
}

/** Lo que una llamada ocupa de la ventana: lo que entró más lo que salió (lo próximo que se mande lo lleva todo). */
export const usado = (t: Tokens): number => t.entrada + t.cache_leida + t.cache_creada + t.salida

/**
 * Tokens de un texto, por lo alto: un token por cada 2 bytes de UTF-8 (el texto en español va por 4, el código y el JSON por 3;
 * el chino, por 1 carácter = 3 bytes). Sirve para mirar el tope antes de llamar, no para cobrar.
 * `figures`: how many of those bytes are figures; many models take a token for each one (a STEP file, G-code).
 */
export const estimarTokens = (bytes: number, figures = 0): number => Math.ceil((bytes + figures) / 2)
export function countFigures(text: string): number {
  let n = 0
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i)
    if (c >= 48 && c <= 57) n++
  }
  return n
}

/** Lo peor que puede costar la próxima llamada: toda la entrada estimada al precio de entrada (sin caché) y la salida máxima. */
export function peorLlamada(entradaEstimada: number, salidaMax: number, p: Precio | null): number | null {
  if (!conPrecio(p)) return null
  const masCara = Math.max(p.entrada, p.entrada * FACTOR_CACHE_CREADA)
  return (entradaEstimada * masCara + salidaMax * p.salida) / 1e6
}

/** La salida máxima por respuesta para una ventana: 32 000, o un cuarto de la ventana si es pequeña (un modelo del equipo). */
export const salidaMaxima = (contexto: number): number => Math.max(1024, Math.min(SALIDA_MAX_TOKENS, Math.floor(contexto / 4)))
/** What the estimate falls short of in a short message: the marks the chat template puts around each one. */
const TEMPLATE_MARKS = 256
/** The output to ask for: the largest one, or what is left of the window if it would not fit (SGLang and others answer 400 if input plus output goes over it). */
export const outputThatFits = (window: number, input: number): number => Math.max(1024, Math.min(salidaMaxima(window), window - input - TEMPLATE_MARKS))
