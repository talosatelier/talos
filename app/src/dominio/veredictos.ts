// Las palabras que se leen en pantalla para cada resultado. Español llano, sin etiquetas internas:
// «prueba» y «resultado», nunca «recibo» ni nombres de bloque.
//
// Regla de verdad (encargo U2p-arreglos §B.4, endurecida en U2p-arreglos-2): «bien», y en verde, SOLO si el
// veredicto es `pasa`, `completo` es `true`, el resultado está al día y sus entradas lo confirman (hay al menos una y
// todas están al día), el cotejo con el original es `publicado`, la prueba es la de hoy (misma versión, y se sabe
// cuál es) y ningún otro resultado publicado y al día de la misma prueba dice otra cosa (N-7). Cualquier otro tipo o
// ausencia no es verde. Todo lo demás tiene su palabra y nunca es verde. Lo que vino antes de perder la conexión
// tampoco es verde.
//
// Las listas de palabras son Map: las claves (veredicto, orden, papel, cotejo) vienen de fuera y un objeto literal
// devolvería lo que hereda de Object.prototype con claves como `__proto__` o `constructor`.

import type { ReciboResumen } from '../api/tipos.ts'
import { idioma, t, tEn, type ClaveSimple, type Idioma } from '../idioma/idioma.ts'

export type Tono = 'bien' | 'mirar' | 'falla' | 'gris'

const PALABRAS = new Map<string, ClaveSimple>([
  ['passes', 'veredicto.bien'],
  ['to_review', 'veredicto.a_mirar'],
  ['fails', 'veredicto.falla'],
  ['not_evaluable', 'veredicto.no_evaluable'],
  ['rejected', 'veredicto.rechazado'],
])

/** La palabra de un veredicto tal cual (sin mirar si está al día). Uno que no está en la lista se dice tal cual. */
export function palabraDeVeredicto(v: string | null, i: Idioma = idioma()): string {
  if (v === null) return tEn(i, 'veredicto.sin')
  const k = PALABRAS.get(v)
  return k ? tEn(i, k) : tEn(i, 'veredicto.desconocido', { v })
}

const NOMBRES = new Map<string, ClaveSimple>([
  ['prints', 'prueba.se_imprime'],
  ['measure', 'prueba.medir'],
  ['fits', 'prueba.encaja'],
  ['simulate', 'prueba.simula'],
  ['holds', 'prueba.aguanta'],
])

/** Nombre llano de una prueba. Una prueba nueva que no está en la lista sale con su nombre sin guiones. */
export function nombreDePrueba(orden: string | null): string {
  if (orden === null) return t('prueba.sinNombre')
  const n = NOMBRES.get(orden)
  if (n) return t(n)
  const llano = orden.replace(/_/g, ' ').trim()
  return llano ? llano.charAt(0).toUpperCase() + llano.slice(1) : orden
}

const PAPELES = new Map<string, ClaveSimple>([
  ['assembly', 'papel.conjunto'], ['solid', 'papel.solido'], ['part', 'papel.pieza'], ['datasheet', 'papel.ficha'],
  ['print_receipt', 'papel.impresion'], ['measure_receipt', 'papel.medida'], ['loads', 'papel.cargas'],
  ['project', 'papel.proyecto'],
])

export function nombreDePapel(papel: string | null): string {
  if (papel === null) return t('comun.desconocido')
  const k = PAPELES.get(papel)
  return k ? t(k) : papel
}

// Frases de las marcas de una fila: funciones, para leerlas en el idioma de ahora al pintar.
export const textoCaducado = (): string => t('texto.caducado')
export const textoVersionAnterior = (): string => t('texto.versionAnterior')
export const textoIncompleta = (): string => t('texto.incompleta')
export const textoViejo = (): string => t('texto.viejo')
export const textoVersionDesconocida = (): string => t('texto.versionDesconocida')
export const textoContradicho = (): string => t('texto.contradicho')
export const textoCompletoDesconocido = (): string => t('texto.completoDesconocido')
export const textoNoCoinciden = (n: number): string => t('texto.noCoinciden', { n })

/** Qué se dice del cotejo con el original (la carpeta de estado). `publicado` no dice nada: es lo normal. */
export function textoDeCotejo(c: string): string | null {
  if (c === 'published') return null
  if (c === 'different') return t('cotejo.distinto')
  if (c === 'no_job' || c === 'no_state_folder') return t('cotejo.sinContrastar')
  return t('cotejo.desconocido', { c })
}

type Campos = Pick<ReciboResumen, 'veredicto' | 'al_dia' | 'completo' | 'cotejo' | 'entradas' | 'version_orden' | 'version_hoy'>

/** El servicio dice «al día» y sus entradas lo confirman: hay al menos una y todas están al día. */
export function alDiaConfirmado(r: Pick<ReciboResumen, 'al_dia' | 'entradas'>): boolean {
  return r.al_dia === true && r.entradas.length > 0 && r.entradas.every((e) => e.al_dia === true)
}

/** Lo que el grupo sabe de una fila: cuántos resultados publicados y al día de la misma prueba no coinciden (N-7). */
export interface ContextoDeFila {
  noCoinciden?: number
}

/** ¿Se puede decir «bien» (en verde)? Solo con todas las condiciones de arriba a la vez y con datos recién leídos. */
export function esBien(r: Campos, viejo = false, ctx: ContextoDeFila = {}): boolean {
  return r.veredicto === 'passes' && r.completo === true && alDiaConfirmado(r) && r.cotejo === 'published'
    && typeof r.version_hoy === 'string' && r.version_hoy === r.version_orden && (ctx.noCoinciden ?? 0) === 0 && !viejo
}

export interface EstadoDeFila {
  palabra: string
  tono: Tono
  /** Alguna entrada ha cambiado desde que se hizo: el resultado ya no habla de los ficheros de hoy. */
  caducado: boolean
  /** Hecho con otra versión de la prueba que la de hoy: el veredicto sigue, con su nota, y un «pasa» no es verde. */
  versionAnterior: boolean
  /** No se sabe cuál es la versión de hoy de la prueba (o con cuál se hizo): un «pasa» no es verde. */
  versionDesconocida: boolean
  /** El servicio dice «al día» pero sus entradas no lo confirman (alguna cambió, o no trae ninguna). */
  contradicho: boolean
  /** Cuántos resultados publicados y al día de la misma prueba no coinciden (0 si coinciden o no hay otros). */
  noCoinciden: number
  cotejo: string | null
  incompleta: boolean
  /** `completo` falta o no es true/false: no se sabe si se miró todo. */
  completoDesconocido: boolean
  viejo: boolean
  /** Cómo cuenta en el recuento de arriba: una marca fija (la palabra en español), no un texto; `palabraDeCategoria` la dice. */
  categoria: string
}

export function estadoDeFila(r: Campos, viejo = false, ctx: ContextoDeFila = {}): EstadoDeFila {
  const caducado = r.al_dia !== true
  const contradicho = r.al_dia === true && !alDiaConfirmado(r)
  let palabra: string
  let categoria: string
  let tono: Tono
  if (esBien(r, viejo, ctx)) {
    palabra = t('veredicto.bien')
    categoria = 'bien'
    tono = 'bien'
  } else if (r.veredicto === 'passes') {
    // Dijo «pasa», pero algo impide confirmarlo hoy (caducado, sin contrastar, incompleto, otra versión, resultados
    // que no coinciden o datos viejos).
    palabra = t('veredicto.sinConfirmar')
    categoria = CATEGORIA_SIN_CONFIRMAR
    tono = caducado ? 'gris' : 'mirar'
  } else {
    palabra = palabraDeVeredicto(r.veredicto)
    categoria = palabraDeVeredicto(r.veredicto, 'es')
    if (caducado) tono = 'gris'
    else if (r.veredicto === 'fails') tono = 'falla'
    else if (r.veredicto === 'to_review') tono = 'mirar'
    else tono = 'gris'
  }
  return {
    palabra, tono, caducado, contradicho,
    versionAnterior: typeof r.version_hoy === 'string' && r.version_hoy !== r.version_orden,
    versionDesconocida: typeof r.version_hoy !== 'string',
    noCoinciden: ctx.noCoinciden ?? 0,
    cotejo: textoDeCotejo(r.cotejo),
    incompleta: r.completo === false,
    completoDesconocido: r.completo !== true && r.completo !== false,
    viejo,
    categoria: caducado ? 'caducada' : categoria,
  }
}

const CATEGORIA_SIN_CONFIRMAR = 'sin confirmar'

/** Las categorías del recuento, en su orden, con la clave de su palabra. */
export const CATEGORIAS: ReadonlyMap<string, ClaveSimple> = new Map<string, ClaveSimple>([
  ['bien', 'veredicto.bien'], [CATEGORIA_SIN_CONFIRMAR, 'veredicto.sinConfirmar'], ['a mirar', 'veredicto.a_mirar'],
  ['falla', 'veredicto.falla'], ['no se pudo evaluar', 'veredicto.no_evaluable'], ['rechazada', 'veredicto.rechazado'],
])

/** La palabra de una categoría del recuento en el idioma de ahora (una desconocida, «sin veredicto» incluido, se traduce también). */
export function palabraDeCategoria(c: string): string {
  const k = CATEGORIAS.get(c)
  if (k) return t(k)
  if (c === tEn('es', 'veredicto.sin')) return t('veredicto.sin')
  const m = /^veredicto desconocido «(.*)»$/s.exec(c)
  return m ? t('veredicto.desconocido', { v: m[1]! }) : c
}

/** El día como se escribe en cada idioma: «1-12-2026» en español; «2026-12-01» en inglés (sin dudas de orden). */
function dia(a: string, m: string, d: string): string {
  return idioma() === 'es' ? `${Number(d)}-${Number(m)}-${a}` : `${a}-${m}-${d}`
}

/** «1-12-2026 21:08»: la fecha de un resultado sin segundos ni zona; «sin fecha» si no la trae. */
export function fechaCorta(iso: string | null): string {
  if (iso === null) return t('fecha.sin')
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso)
  if (!m) return iso
  return `${dia(m[1]!, m[2]!, m[3]!)} ${m[4]}:${m[5]}`
}

/** El día de una fecha («1-12-2026»), o null si no se sabe leer. */
export function diaCorto(iso: string | null): string | null {
  if (iso === null) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})T/.exec(iso)
  return m ? dia(m[1]!, m[2]!, m[3]!) : null
}

/**
 * El mensaje de una prueba en una frase corta, para su fila: hasta el primer punto, punto y coma o dos puntos que deje
 * algo que se entienda. Si se corta, se ve («…»); entero está al pasar el ratón y al abrir el resultado.
 */
export function mensajeCorto(mensaje: string): string {
  const m = /^(.{22,}?)[.;:]\s+\S/s.exec(mensaje)
  return m ? `${m[1]}…` : mensaje.replace(/\.$/, '')
}

/** Números sin ceros sobrantes, con la coma decimal del idioma: 128,237 s; 2,2 s (en inglés, 128.237 s; 2.2 s). */
export function numeroLlano(x: number, decimales = 3): string {
  if (!Number.isFinite(x)) return String(x)
  const llano = x.toFixed(decimales).replace(/\.?0+$/, '').replace(/^-0$/, '0')
  return idioma() === 'es' ? llano.replace('.', ',') : llano
}

export function duracionLlana(segundos: number | null): string {
  if (segundos === null || !Number.isFinite(segundos)) return '—'
  if (Math.round(segundos * 10) < 600) return t('duracion.segundos', { s: numeroLlano(segundos, 1) })
  const total = Math.round(segundos)
  return t('duracion.minutos', { min: Math.floor(total / 60), s: total % 60 })
}
