// Los ajustes de la ventana (tema, acento, letra y el estilo: marco, ambiente, intensidad, degradado o liso): su forma,
// el fichero que los guarda y lo que se pone en la raíz de la página. Sin DOM ni Node: lo usan la página y el proceso
// principal. Un fichero roto o de otra versión nunca impide arrancar: se ignora, se dice y se usan los de serie.
// Un fichero de una versión anterior de la ventana (sin los campos del estilo) vale: lo que no trae, de serie.
// El idioma: «sistema» (de serie: el del sistema, `es*` → español, otro → inglés) o uno elegido.

import { idioma, idiomaDelSistema, t, tEn, type Idioma } from '../idioma/idioma.ts'

export const FORMATO_AJUSTES = 'talos-ventana-ajustes/1'

export const TEMAS = ['claro', 'oscuro', 'sistema'] as const
export const ACENTOS = ['azul', 'indigo', 'teja'] as const
export const LETRAS = ['pequena', 'normal', 'grande'] as const
/** Estilo de la ventana: hoy (sin marco), marco de color (E1), color en las piezas (E2), mesa de dibujo (E3). */
export const ESTILOS = ['hoy', 'marco', 'piezas', 'mesa'] as const
/** Ambiente (los colores del marco), para los estilos con marco. Ninguno rojo, ámbar ni verde (son de los estados). */
export const AMBIENTES = ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const
export const MARCOS = ['degradado', 'liso'] as const
/** El idioma de la ventana: el del sistema (de serie) o uno elegido en la hoja. */
export const IDIOMAS_ELEGIBLES = ['sistema', 'en', 'es'] as const

export type Tema = (typeof TEMAS)[number]
export type Acento = (typeof ACENTOS)[number]
export type Letra = (typeof LETRAS)[number]
export type Estilo = (typeof ESTILOS)[number]
export type Ambiente = (typeof AMBIENTES)[number]
export type Marco = (typeof MARCOS)[number]
export type IdiomaElegido = (typeof IDIOMAS_ELEGIBLES)[number]

export interface Ajustes {
  tema: Tema
  acento: Acento
  letra: Letra
  estilo: Estilo
  ambiente: Ambiente
  /** Cuánto color lleva el marco, de 0 (sin color) a 100 (como el boceto). Entero. */
  intensidad: number
  /** Degradado de tres tonos o liso (solo el primero). */
  marco: Marco
  idioma: IdiomaElegido
}

export const DE_FABRICA: Ajustes = Object.freeze({
  tema: 'claro', acento: 'indigo', letra: 'normal', estilo: 'hoy', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema',
})

const ENUMS = { tema: TEMAS, acento: ACENTOS, letra: LETRAS, estilo: ESTILOS, ambiente: AMBIENTES, marco: MARCOS, idioma: IDIOMAS_ELEGIBLES } as const
export type Campo = keyof Ajustes
const LISTA_CAMPOS: Campo[] = ['tema', 'acento', 'letra', 'estilo', 'ambiente', 'intensidad', 'marco', 'idioma']
/** Cómo se nombra cada campo en los avisos (en el idioma de ahora). */
const nombreDe = (c: Campo, i: Idioma = idioma()): string => tEn(i, `forma.campo.${c}` as const)

/** ¿Vale `v` para el campo `c`? */
function vale(c: Campo, v: unknown): boolean {
  if (c === 'intensidad') return typeof v === 'number' && Number.isInteger(v) && v >= 0 && v <= 100
  return typeof v === 'string' && (ENUMS[c] as readonly string[]).includes(v)
}
const esObjeto = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x)
const propio = (o: Record<string, unknown>, k: string) => Object.prototype.hasOwnProperty.call(o, k)

/**
 * Lo que dice el fichero de ajustes (su texto, o null si no hay fichero). `campos`: los que traía con un valor que se
 * entiende; `faltan`: los que no traía (un fichero de una versión anterior: van de serie sin aviso, solo al registro).
 * Un valor que no se entiende va de serie y se dice (`aviso`). Un BOM al principio (lo ponen algunos editores) no cuenta.
 */
export interface Leidos {
  ajustes: Ajustes
  aviso: string | null
  campos: Campo[]
  faltan: Campo[]
  /** Claves que esta versión no conoce (de una versión nueva): se ignoran sin aviso; van al registro. */
  sobran: string[]
}

export function leerAjustes(texto: string | null): Leidos {
  if (texto === null) return { ajustes: { ...DE_FABRICA }, aviso: null, campos: [], faltan: [], sobran: [] }
  let j: unknown
  try {
    j = JSON.parse(texto.charCodeAt(0) === 0xfeff ? texto.slice(1) : texto)
  } catch {
    j = undefined
  }
  if (!esObjeto(j)) {
    return { ajustes: { ...DE_FABRICA }, aviso: t('forma.noSeEntiende'), campos: [], faltan: [], sobran: [] }
  }
  if (j.formato !== FORMATO_AJUSTES) {
    const cual = typeof j.formato === 'string' ? ` (${j.formato.slice(0, 60)})` : ''
    return { ajustes: { ...DE_FABRICA }, aviso: t('forma.otraVersion', { cual }), campos: [], faltan: [], sobran: [] }
  }
  const ajustes: Record<string, unknown> = { ...DE_FABRICA }
  const raros: string[] = []
  const campos: Campo[] = []
  const faltan: Campo[] = []
  for (const c of LISTA_CAMPOS) {
    if (!propio(j, c)) {
      faltan.push(c)
      continue
    }
    if (vale(c, j[c])) {
      ajustes[c] = j[c]
      campos.push(c)
    } else raros.push(nombreDe(c))
  }
  const sobran = Object.keys(j).filter((k) => k !== 'formato' && !(LISTA_CAMPOS as string[]).includes(k)).map((k) => k.slice(0, 40))
  const aviso = raros.length ? t('forma.camposRaros', { campos: raros.join(', ') }) : null
  return { ajustes: ajustes as unknown as Ajustes, aviso, campos, faltan, sobran }
}

/** Para el registro: qué campos no traía el fichero (va de serie) y cuáles no se conocen; null si nada. */
export function notaDeLeidos(r: Pick<Leidos, 'faltan' | 'sobran'>): string | null {
  const partes: string[] = []
  if (r.faltan.length) partes.push(`does not have: ${r.faltan.map((c) => nombreDe(c, 'en')).join(', ')} (the defaults are used)`)
  if (r.sobran.length) partes.push(`has unknown fields, which are ignored: ${r.sobran.join(', ')}`)
  return partes.length ? `the settings file ${partes.join('; ')}` : null
}

/**
 * Los ajustes que da el proceso principal a la página al cargar: los campos que traiga con un valor conocido y nada
 * más (lo que no traiga, de serie: un proceso principal de una versión anterior); si algo no se entiende, null.
 */
export function validarAjustes(x: unknown): Ajustes | null {
  if (!esObjeto(x)) return null
  const claves = Object.keys(x)
  if (claves.length === 0) return null
  const c = validarCambio(x)
  return c ? { ...DE_FABRICA, ...c } : null
}

/** Lo que manda la página para guardar: uno o varios campos con un valor conocido y nada más; si no, null. */
export function validarCambio(x: unknown): Partial<Ajustes> | null {
  if (!esObjeto(x)) return null
  const claves = Object.keys(x)
  if (claves.length === 0 || claves.some((k) => !(LISTA_CAMPOS as string[]).includes(k))) return null
  const r: Record<string, unknown> = {}
  for (const k of claves as Campo[]) {
    if (!vale(k, x[k])) return null
    r[k] = x[k]
  }
  return r as Partial<Ajustes>
}

export function textoDeAjustes(a: Ajustes): string {
  const o: Record<string, unknown> = { formato: FORMATO_AJUSTES }
  for (const c of LISTA_CAMPOS) o[c] = a[c]
  return `${JSON.stringify(o, null, 2)}\n`
}

export function temaEfectivo(tema: Tema, sistemaOscuro: boolean): 'claro' | 'oscuro' {
  return tema === 'sistema' ? (sistemaOscuro ? 'oscuro' : 'claro') : tema
}

/** El idioma que se ve: el elegido, o con «sistema» el del sistema. */
export function idiomaEfectivo(i: IdiomaElegido, sistema: Idioma): Idioma {
  return i === 'sistema' ? sistema : i
}

export { idiomaDelSistema }

/**
 * Los atributos de `<html>` que encienden tema, acento, letra y estilo (las variables cuelgan de ellos), y su `lang` (lo
 * leen los lectores de pantalla).
 */
export function atributosDeAjustes(a: Ajustes, sistemaOscuro: boolean, sistemaIdioma: Idioma = 'en'): Record<string, string> {
  return {
    lang: idiomaEfectivo(a.idioma, sistemaIdioma),
    'data-tema': temaEfectivo(a.tema, sistemaOscuro), 'data-tema-elegido': a.tema, 'data-acento': a.acento, 'data-letra': a.letra,
    'data-estilo': a.estilo, 'data-con-marco': a.estilo === 'hoy' ? 'no' : 'si', 'data-ambiente': a.ambiente, 'data-intensidad': String(a.intensidad), 'data-degradado': a.marco,
  }
}

/** Elegir un estilo: con marco, la intensidad entra a 100 (como el boceto); «hoy» no la toca. */
export function cambioDeEstilo(e: Estilo): Partial<Ajustes> {
  return e === 'hoy' ? { estilo: e } : { estilo: e, intensidad: 100 }
}
