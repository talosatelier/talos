// Las fotos del mensaje, sin pantalla: qué ficheros valen, por qué no los demás (dicho en llano) y a qué tamaño se mandan.
// Los topes son los del contrato (`ventana-agentes-v3`, §2.5); el largo, el de Claude Code: más grande la encoge él (2.1.353, medido).

import type { Foto } from '../api/agentes.ts'
import { t, tamano } from '../idioma/idioma.ts'

export const MAX_FOTOS = 8
export const MAX_COMENTARIO = 2000
/** Lo que pesa como mucho cada una al mandarla: holgado bajo los 5 MiB del contrato. */
export const MAX_BYTES = 2 * 1024 * 1024
export const LARGO_MAX = 2000
/** Por encima, ni se abre: un fichero de 100 MB, o una imagen que desplegada no cabe en memoria. */
const MAX_FICHERO = 100 * 1024 * 1024
const MAX_PIXELES = 120_000_000

export interface Medidas { ancho: number; alto: number }

const texto = (b: Uint8Array, de: number, n: number) => String.fromCharCode(...b.subarray(de, de + n))
const u16 = (b: Uint8Array, i: number) => (b[i]! << 8) | b[i + 1]!
const u32 = (b: Uint8Array, i: number) => u16(b, i) * 65536 + u16(b, i + 2)

/** PNG, JPEG o WebP por sus primeros bytes; lo demás, null. */
export function tipoPorBytes(b: Uint8Array): Foto['tipo'] | null {
  if (b.length >= 8 && u32(b, 0) === 0x89504e47 && u32(b, 4) === 0x0d0a1a0a) return 'image/png'
  if (b.length >= 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg'
  if (b.length >= 12 && texto(b, 0, 4) === 'RIFF' && texto(b, 8, 4) === 'WEBP') return 'image/webp'
  return null
}

/** Las medidas que dice su cabecera, sin abrirla; null si no se encuentran. */
export function medidasDe(b: Uint8Array): Medidas | null {
  const tipo = tipoPorBytes(b)
  if (tipo === 'image/png') return b.length >= 24 ? { ancho: u32(b, 16), alto: u32(b, 20) } : null
  if (tipo === 'image/webp') {
    if (b.length < 30) return null
    const clase = texto(b, 12, 4)
    if (clase === 'VP8X') return { ancho: 1 + (b[24]! | (b[25]! << 8) | (b[26]! << 16)), alto: 1 + (b[27]! | (b[28]! << 8) | (b[29]! << 16)) }
    if (clase === 'VP8 ') return { ancho: (b[26]! | (b[27]! << 8)) & 0x3fff, alto: (b[28]! | (b[29]! << 8)) & 0x3fff }
    if (clase === 'VP8L') return { ancho: 1 + (b[21]! | ((b[22]! & 0x3f) << 8)), alto: 1 + ((b[22]! >> 6) | (b[23]! << 2) | ((b[24]! & 0x0f) << 10)) }
    return null
  }
  if (tipo !== 'image/jpeg') return null
  for (let i = 2; i + 9 < b.length;) {
    if (b[i] !== 0xff) return null
    const marca = b[i + 1]!
    if (marca === 0xff) { i++; continue }
    if (marca >= 0xd0 && marca <= 0xd9) { i += 2; continue }
    // SOF0…SOF15, menos las tablas (C4, C8, CC): ahí van el alto y el ancho.
    if (marca >= 0xc0 && marca <= 0xcf && marca !== 0xc4 && marca !== 0xc8 && marca !== 0xcc) return { alto: u16(b, i + 5), ancho: u16(b, i + 7) }
    i += 2 + u16(b, i + 2)
  }
  return null
}

/** Lo que es un fichero que no vale, si se reconoce. */
function queEs(b: Uint8Array): string | null {
  const marca = b.length >= 12 && texto(b, 4, 4) === 'ftyp' ? texto(b, 8, 4) : ''
  if (/^(heic|heix|hevc|heim|heis|mif1|msf1)$/.test(marca)) return t('fotos.que.heic')
  if (marca === 'avif' || marca === 'avis') return t('fotos.que.avif')
  if (marca !== '') return t('fotos.que.video')
  if (texto(b, 0, 3) === 'GIF') return t('fotos.que.gif')
  if (texto(b, 0, 2) === 'BM') return t('fotos.que.bmp')
  if (texto(b, 0, 4) === '%PDF') return t('fotos.que.pdf')
  if (/^\s*(<\?xml[^>]*>\s*)?(<!--[^]*?-->\s*)?(<!DOCTYPE svg[^>]*>\s*)?<svg[\s>]/.test(texto(b, 0, 400))) return t('fotos.que.svg')
  return null
}

/** Por qué no vale este fichero, en una frase que sigue a su nombre; null si en principio vale (queda abrirla). */
export function porQueNoVale(b: Uint8Array): string | null {
  if (b.length === 0) return t('fotos.vacio')
  if (b.length > MAX_FICHERO) return t('fotos.pesa', { peso: pesoEnMB(b.length), max: pesoEnMB(MAX_FICHERO) })
  if (tipoPorBytes(b) === null) return t('fotos.soloValen', { que: queEs(b) ?? t('fotos.que.otro') })
  const m = medidasDe(b)
  if (m && m.ancho * m.alto > MAX_PIXELES) return t('fotos.mide', { ancho: m.ancho, alto: m.alto })
  return null
}

export const textoRota = (): string => t('fotos.rota')
export const textoNoCabe = (): string => t('fotos.noCabe', { n: MAX_FOTOS })
export const textoNoSeLee = (): string => t('fotos.noSeLee')

/** Lo que mide al mandarla: entera si cabe; si no, encogida sin deformarla. */
export function medidasAlMandar(m: Medidas): Medidas & { reducida: boolean } {
  const f = Math.min(1, LARGO_MAX / Math.max(m.ancho, m.alto))
  return { ancho: Math.max(1, Math.round(m.ancho * f)), alto: Math.max(1, Math.round(m.alto * f)), reducida: f < 1 }
}

/** «850 kB», «7,4 MB» (en inglés, «7.4 MB»): el tamaño con el formato del idioma. */
export const pesoEnMB = (bytes: number): string => tamano(bytes)

/** Lo que se puede decir de una foto: sin caracteres de control (que el lanzador no admite) y sin pasar del tope. */
// eslint-disable-next-line no-control-regex
export const comentarioLimpio = (s: string): string => s.replace(/\r\n?/g, '\n').replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '').slice(0, MAX_COMENTARIO)

/** «3 fotos · 2 con texto». */
export function cuentaDeFotos(comentarios: readonly string[]): string {
  const n = comentarios.length
  const con = comentarios.filter((c) => c.trim() !== '').length
  return `${t('fotos.cuenta', { n })} · ${con === 0 ? t('fotos.cuenta.sinTexto') : con === n ? (n === 1 ? t('fotos.cuenta.conTexto') : t('fotos.cuenta.todas')) : t('fotos.cuenta.algunas', { n: con })}`
}
