// De dónde saca la página su servicio: el preload de la app expone solo {url, clave, version} (y, si la app se lanzó
// para pruebas, `pruebas: true`), más `reintentar()` para pedir a la app que vuelva a arrancar el servicio.
// Mientras el servicio arranca, la app abre la página con `#arrancando`; si no arrancó, con
// `#sin-servicio=<código>&texto=<texto llano>`.

import type { Conexion } from './api/cliente.ts'
import { t, type ClaveSimple } from './idioma/idioma.ts'

export interface Puente {
  url: string | null
  clave: string | null
  version: string | null
  /** Solo cuando la app se lanza para pruebas (TALOS_VENTANA_PRUEBAS=1): deja inspeccionar el visor. */
  pruebas?: boolean
  /** Pide a la app que vuelva a arrancar el servicio (cuando no arrancó o se paró). */
  reintentar?: () => void
}

declare global {
  interface Window {
    talos?: Puente
  }
}

export type Arranque =
  | { tipo: 'ok'; conexion: Conexion }
  | { tipo: 'arrancando' }
  | { tipo: 'sin_servicio'; codigo: string; titulo: string; texto: string | null }

const TITULOS = new Map<string, ClaveSimple>([
  ['sin_proyecto', 'conexion.sinProyecto'],
  ['sin_programa', 'conexion.sinPrograma'],
  ['no_arranca', 'conexion.noArranca'],
  ['se_cayo', 'conexion.seCayo'],
  ['sin_puente', 'conexion.sinPuente'],
])

/** El título de la pantalla sin servicio, en el idioma de ahora (se lee al pintar: cambia con el idioma). */
export const tituloSinServicio = (codigo: string): string => t(TITULOS.get(codigo) ?? 'conexion.noArranca')

export function leerArranque(hash: string, puente: Window['talos']): Arranque {
  const h = new URLSearchParams(hash.replace(/^#/, ''))
  if (h.has('arrancando')) return { tipo: 'arrancando' }
  const codigo = h.get('sin-servicio')
  if (codigo) {
    return { tipo: 'sin_servicio', codigo, titulo: tituloSinServicio(codigo), texto: h.get('texto') }
  }
  if (!puente) {
    return { tipo: 'sin_servicio', codigo: 'sin_puente', titulo: tituloSinServicio('sin_puente'), texto: t('conexion.sinPuente.texto') }
  }
  const { url, clave, version } = puente
  if (typeof url !== 'string' || !/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(url) || typeof clave !== 'string' || !/^[0-9a-f]{64}$/.test(clave)) {
    return { tipo: 'sin_servicio', codigo: 'no_arranca', titulo: tituloSinServicio('no_arranca'), texto: null }
  }
  return { tipo: 'ok', conexion: { url, clave, version: typeof version === 'string' ? version : '' } }
}

/** ¿Se lanzó para pruebas? Solo entonces existen `window.__talosPruebas` y las medidas de carga. */
export function modoPruebas(puente: Window['talos']): boolean {
  return puente?.pruebas === true
}
