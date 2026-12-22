// Los idiomas de la ventana: inglés y español. Sin DOM ni Node: lo usan la página y el proceso principal, cada uno con su
// idioma de ahora (`ponerIdioma`). Un diccionario por idioma, con claves; el español es el de referencia y el inglés
// tiene que tener las mismas claves (si falta una, `npm run tipos` falla) y los mismos huecos (lo mira una prueba).
//
//   t('agentes.cuantos', { n: 3 })   → «3 agentes» / «3 agents»
//
// Huecos: `{nombre}` en el texto, con el valor tal cual (`String`). Los números con decimales, miles o tamaños se
// formatean antes con `numero`, `miles` o `tamano` (cada idioma escribe la coma y el punto a su manera); un número
// entero que va solo (un recuento, un puerto, un año) no se toca. Plurales: el texto es `{ one, other }` y la forma la
// elige `n` con las reglas de plural del idioma.

import { EN } from './en/index.ts'
import { ES } from './es/index.ts'
import type { HuecosDe, Plural, Texto } from './tipos.ts'

export type { Plural, Texto } from './tipos.ts'

export const IDIOMAS = ['en', 'es'] as const
export type Idioma = (typeof IDIOMAS)[number]

/** Cada idioma, dicho en sí mismo (así lo encuentra quien no entiende el otro). */
export const NOMBRE_DE_IDIOMA: Readonly<Record<Idioma, string>> = { en: 'English', es: 'Español' }

/** La etiqueta BCP 47 que se da a `Intl` y a `<html lang>`. */
const ETIQUETA: Readonly<Record<Idioma, string>> = { en: 'en', es: 'es' }

export type Diccionario = typeof ES
export type Clave = keyof Diccionario
/** Lo que pide cada clave: nada si no tiene huecos; si los tiene, un valor por hueco (falta uno → error de tipos). */
export type Valores<K extends Clave> = { readonly [H in HuecosDe<Diccionario[K]>]: string | number }
type Argumentos<K extends Clave> = [HuecosDe<Diccionario[K]>] extends [never] ? [] : [valores: Valores<K>]
/** Las claves sin huecos: las que se pueden guardar en una tabla y leer con `t(clave)` sin valores. */
export type ClaveSimple = { [K in Clave]: [HuecosDe<Diccionario[K]>] extends [never] ? K : never }[Clave]

const DICCIONARIOS: Readonly<Record<Idioma, Readonly<Record<string, Texto>>>> = { en: EN, es: ES }

let actual: Idioma = 'en'
const oyentes = new Set<() => void>()

export const esIdioma = (x: unknown): x is Idioma => typeof x === 'string' && (IDIOMAS as readonly string[]).includes(x)

/** El idioma de ahora. */
export function idioma(): Idioma {
  return actual
}

/** Cambia el idioma de este proceso; quien se apuntó con `suscribirIdioma` se entera (la página vuelve a pintarse). */
export function ponerIdioma(i: Idioma): void {
  if (!esIdioma(i) || i === actual) return
  actual = i
  for (const f of oyentes) f()
}

export function suscribirIdioma(f: () => void): () => void {
  oyentes.add(f)
  return () => {
    oyentes.delete(f)
  }
}

/**
 * El idioma que toca según el sistema: el primero de la lista que dé (`navigator.languages`, las variables `LANG`…).
 * Español si empieza por «es» (es, es-ES, es_MX.UTF-8…); cualquier otro, o ninguno, inglés.
 */
export function idiomaDelSistema(lista: readonly (string | null | undefined)[] | string | null | undefined): Idioma {
  const primero = (typeof lista === 'string' ? [lista] : (lista ?? [])).find((x) => typeof x === 'string' && x.trim() !== '' && x !== 'C' && x !== 'POSIX')
  return typeof primero === 'string' && /^es(?:$|[-_.@])/i.test(primero.trim()) ? 'es' : 'en'
}

export const etiquetaDeIdioma = (i: Idioma = actual): string => ETIQUETA[i]

const reglas = new Map<Idioma, Intl.PluralRules>()
function formaDe(i: Idioma, n: number): 'one' | 'other' {
  let r = reglas.get(i)
  if (!r) {
    r = new Intl.PluralRules(ETIQUETA[i])
    reglas.set(i, r)
  }
  return r.select(n) === 'one' ? 'one' : 'other'
}

function rellenar(s: string, valores: Readonly<Record<string, string | number>> | undefined): string {
  if (!valores) return s
  return s.replace(/\{(\w+)\}/g, (hueco, h: string) => (Object.prototype.hasOwnProperty.call(valores, h) ? String(valores[h]) : hueco))
}

/** El texto de `clave` en el idioma `i`, con sus huecos rellenos. */
export function tEn<K extends Clave>(i: Idioma, clave: K, ...v: Argumentos<K>): string {
  const valores = v[0] as Readonly<Record<string, string | number>> | undefined
  const texto: Texto | undefined = DICCIONARIOS[i][clave] ?? DICCIONARIOS.es[clave]
  if (texto === undefined) return String(clave)
  if (typeof texto === 'string') return rellenar(texto, valores)
  const n = Number(valores?.n)
  return rellenar((texto as Plural)[formaDe(i, Number.isFinite(n) ? n : 0)], valores)
}

/** El texto de `clave` en el idioma de ahora. */
export function t<K extends Clave>(clave: K, ...v: Argumentos<K>): string {
  return tEn(actual, clave, ...v)
}

/** Un número con como mucho `decimales` decimales y sin separar los miles: «0,4» / «0.4». */
export function numero(x: number, decimales = 2, i: Idioma = actual): string {
  return new Intl.NumberFormat(ETIQUETA[i], { maximumFractionDigits: decimales, useGrouping: false }).format(x).replace(/^-0$/, '0')
}

/** Un número con decimales fijos: «0,40» / «0.40». */
export function numeroFijo(x: number, decimales: number, i: Idioma = actual): string {
  return new Intl.NumberFormat(ETIQUETA[i], { minimumFractionDigits: decimales, maximumFractionDigits: decimales, useGrouping: false }).format(x).replace(/^-0([.,]0+)?$/, (m) => m.slice(1))
}

/**
 * Un entero con los miles separados: en español con espacio fino («12 345», como el resto de la ventana; `separador`
 * cambia ese espacio), en inglés con coma («12,345»).
 */
export function miles(n: number, i: Idioma = actual, separador = ' '): string {
  return i === 'es' ? n.toLocaleString('es-ES', { useGrouping: true }).replace(/[.   ]/g, separador) : n.toLocaleString('en-US')
}

/** Tamaño de un fichero: «850 kB», «1,2 MB» / «1.2 MB» (en múltiplos de 1000, como lo cuenta el sistema). */
export function tamano(bytes: number, i: Idioma = actual): string {
  const mb = bytes / 1_000_000
  return mb < 0.1 ? `${Math.max(1, Math.round(bytes / 1000))} kB` : `${numero(mb, 1, i)} MB`
}

/** La hora de un instante, con segundos: «14:05:03» / «2:05:03 PM». */
export function hora(instante: number | string | Date, i: Idioma = actual): string {
  return new Date(instante).toLocaleTimeString(i === 'es' ? 'es-ES' : 'en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** Una lista dicha como en cada idioma: «a, b y c» / «a, b and c». */
export function lista(partes: readonly string[], i: Idioma = actual): string {
  return new Intl.ListFormat(ETIQUETA[i], { style: 'long', type: 'conjunction' }).format(partes)
}
