// Cliente del servidor local de TALOS (contrato ventana-api-v1). La clave va siempre en la cabecera, nunca en la
// dirección. Solo GET. Cada respuesta pasa por `validar.ts` antes de salir de aquí: quien llama recibe datos ya
// comprobados o una `RespuestaRara` con el campo que no se entiende.

import type { ConjuntoServido, Proyecto, ReciboEntero, Recibos, Salud, Simulaciones } from './tipos.ts'
import { leerConjunto, leerProyecto, leerRecibo, leerRecibos, leerSalud, leerSimulaciones } from './validar.ts'
import { LectorSse } from './sse.ts'
import { t } from '../idioma/idioma.ts'

export interface Conexion {
  url: string
  clave: string
  version: string
}

/** El servicio no responde (caído, apagado, red cortada). */
export class SinServicio extends Error {}

/**
 * Una malla empezó a llegar y se cortó antes de acabar (§8.3: así corta el servidor una malla cuyos bytes no son los
 * de su huella). Es un fallo de esa pieza, no del servicio: la página lo dice en la pieza y la vuelve a pedir.
 */
export class MallaCortada extends Error {}

/** El servicio responde con un error del contrato. */
export class ErrorServicio extends Error {
  readonly estado: number
  readonly codigo: string
  constructor(estado: number, codigo: string, texto: string) {
    super(texto)
    this.estado = estado
    this.codigo = codigo
  }
}

export const esAbortado = (e: unknown): boolean => e instanceof Error && e.name === 'AbortError'

export class Cliente {
  private readonly c: Conexion
  constructor(c: Conexion) {
    this.c = c
  }

  private async pedir(ruta: string, señal?: AbortSignal): Promise<Response> {
    let r: Response
    try {
      r = await fetch(this.c.url + ruta, { headers: { Authorization: `Bearer ${this.c.clave}` }, cache: 'no-store', signal: señal })
    } catch (e) {
      if (esAbortado(e)) throw e
      throw new SinServicio(t('datos.sinConexion'))
    }
    if (!r.ok) {
      let codigo = 'interno'
      let texto = t('datos.respondio', { estado: r.status })
      try {
        const j = (await r.json()) as unknown
        if (j && typeof j === 'object' && !Array.isArray(j)) {
          const o = j as Record<string, unknown>
          if (typeof o.codigo === 'string') codigo = o.codigo
          if (typeof o.texto === 'string') texto = o.texto
        }
      } catch (e) {
        if (esAbortado(e)) throw e
        // sin cuerpo JSON: se queda el texto de serie
      }
      throw new ErrorServicio(r.status, codigo, texto)
    }
    return r
  }

  private async json<T>(ruta: string, leer: (j: unknown) => T, señal?: AbortSignal): Promise<T> {
    const r = await this.pedir(ruta, señal)
    let j: unknown
    try {
      j = await r.json()
    } catch (e) {
      if (esAbortado(e)) throw e
      throw new ErrorServicio(r.status, 'respuesta_ilegible', t('datos.noJson'))
    }
    return leer(j)
  }

  salud(señal?: AbortSignal): Promise<Salud> {
    return this.json('/api/v1/salud', leerSalud, señal)
  }
  proyecto(señal?: AbortSignal): Promise<Proyecto> {
    return this.json('/api/v1/proyecto', leerProyecto, señal)
  }
  conjunto(id: string, señal?: AbortSignal): Promise<ConjuntoServido> {
    return this.json(`/api/v1/conjuntos/${encodeURIComponent(id)}`, leerConjunto, señal)
  }
  recibos(conjunto: string, señal?: AbortSignal): Promise<Recibos> {
    return this.json(`/api/v1/recibos?conjunto=${encodeURIComponent(conjunto)}`, leerRecibos, señal)
  }
  recibo(id: string, señal?: AbortSignal): Promise<ReciboEntero> {
    return this.json(`/api/v1/recibos/${encodeURIComponent(id)}`, leerRecibo, señal)
  }
  async malla(id: string, señal?: AbortSignal): Promise<ArrayBuffer> {
    const r = await this.pedir(`/api/v1/mallas/${encodeURIComponent(id)}`, señal)
    try {
      return await r.arrayBuffer()
    } catch (e) {
      if (esAbortado(e)) throw e
      throw new MallaCortada(t('datos.mallaCortada'))
    }
  }
  /** §9.3. Un servicio sin esta ruta (o un conjunto que ya no existe) da 404 `no_existe`. */
  simulaciones(conjunto: string, señal?: AbortSignal): Promise<Simulaciones> {
    return this.json(`/api/v1/simulaciones?conjunto=${encodeURIComponent(conjunto)}`, (j) => leerSimulaciones(j, conjunto), señal)
  }
  /** §9.4: los bytes de un fichero de datos de una simulación (se cortan si no son los de su huella, como las mallas). */
  async datos(id: string, señal?: AbortSignal): Promise<ArrayBuffer> {
    const r = await this.pedir(`/api/v1/datos/${encodeURIComponent(id)}`, señal)
    try {
      return await r.arrayBuffer()
    } catch (e) {
      if (esAbortado(e)) throw e
      throw new MallaCortada(t('datos.simCortada'))
    }
  }

  /**
   * Escucha los eventos (§4.7) hasta que se corte o se aborte. `alConectar` se llama en cuanto el flujo está abierto
   * (§7.5: al conectar o reconectar hay que volver a pedir lo abierto); `alCambio` recibe las rutas cambiadas.
   * Devuelve cuando el flujo se cierra; lanza SinServicio si no se pudo abrir.
   */
  async eventos(alConectar: () => void, alCambio: (rutas: string[]) => void, señal: AbortSignal): Promise<void> {
    const r = await this.pedir('/api/v1/eventos', señal)
    if (!r.body) throw new SinServicio(t('datos.sinFlujo'))
    const lector = r.body.pipeThrough(new TextDecoderStream()).getReader()
    const sse = new LectorSse()
    alConectar()
    try {
      for (;;) {
        const { value, done } = await lector.read()
        if (done) return
        for (const e of sse.meter(value)) {
          if (e.evento !== 'cambio') continue
          try {
            const d = JSON.parse(e.datos) as { rutas?: unknown }
            alCambio(Array.isArray(d?.rutas) ? d.rutas.filter((x): x is string => typeof x === 'string') : [])
          } catch {
            alCambio([])
          }
        }
      }
    } catch (e) {
      if (esAbortado(e)) return
      throw new SinServicio(t('datos.flujoCortado'))
    } finally {
      lector.releaseLock()
    }
  }
}
