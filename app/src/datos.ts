// Lo que la página sabe del servicio, fuera de React (vive mientras vive la página: un fallo al pintar no lo para).
// Carga, se pone al día con los eventos y reintenta si el servicio se cae o una carga falla. Toda cifra que se
// enseña sale de aquí, tal como la dio el servicio y comprobada por `api/validar.ts`.
//
// Reglas de carga:
// - Una carga a la vez; un aviso que llega con una en vuelo deja otra pendiente (no se pierde).
// - Cambiar de conjunto anula la carga en vuelo (AbortController + generación): gana lo último que eligió la persona.
// - Al conectar o reconectar el flujo de eventos se vuelve a pedir lo abierto (contrato §7.5).
// - Si una carga falla, lo que había se queda en pantalla marcado como viejo y se reintenta con espera creciente.
// - Si la carga sale pero una parte falla por algo pasajero (503 `ocupado`, un 500, una malla cortada), esa parte lo
//   dice en su sitio, lo demás se enseña y se vuelve a pedir solo con espera creciente (1, 2, 4, 8, 15 s…) (N-1, N-2).
// - El flujo de eventos se vuelve a abrir al acabar bien cualquier carga si estaba cerrado: ninguna carga puede
//   borrar su reintento (N-3). Mientras no está abierto, la barra no dice «conectado».

import { Cliente, ErrorServicio, esAbortado, MallaCortada, SinServicio, type Conexion } from './api/cliente.ts'
import type { ConjuntoServido, Proyecto, Recibos, Salud, Simulacion, Simulaciones } from './api/tipos.ts'
import { RespuestaRara } from './api/validar.ts'
import { armarSimulacion, ErrorSimulacion, leerApoyos, motivoImagenNoValida, type SimulacionArmada } from './dominio/simulacion.ts'
import { ErrorStl, leerStlBinario, type MallaLeida } from './dominio/stl.ts'
import { t } from './idioma/idioma.ts'

/** Lo bajado de una simulación al abrirla, ya comprobado: la malla con sus campos (o null) y los PNG tal cual. */
export interface SimulacionBajada {
  armada: SimulacionArmada | null
  imagenes: ArrayBuffer[]
}

export type Servicio = 'conectando' | 'conectado' | 'caido' | 'clave_rechazada'
/** El flujo de eventos (§4.7): sin él, un cambio en el proyecto no llega a la pantalla. */
export type Avisos = 'conectando' | 'abiertos' | 'caidos'

export interface EstadoDatos {
  servicio: Servicio
  avisos: Avisos
  /** Texto llano del último problema (o null). */
  problema: string | null
  /** El servicio responde, pero la última carga no se pudo hacer: el motivo está en `problema`. */
  falloCarga: boolean
  /** Intentos seguidos que han fallado (para la espera creciente). */
  reintentos: number
  /** Cuándo se vuelve a intentar solo (Date.now(), ms), o null si no hay nada programado. */
  reintentoEn: number | null
  /** Lo que hay es de antes de perder la conexión o de una carga que falló: puede no estar al día. */
  viejos: boolean
  salud: Salud | null
  proyecto: Proyecto | null
  /** El conjunto que eligió la persona (o el primero). Puede no estar cargado todavía. */
  conjuntoId: string | null
  /** El conjunto cargado: siempre el de `conjuntoId` o null (nunca el de otro). */
  conjunto: ConjuntoServido | null
  recibos: Recibos | null
  /** Las simulaciones del conjunto; null si el servicio no tiene la ruta (404: sin apartado) o no se pudieron leer. */
  simulaciones: Simulaciones | null
  /** Por qué no se pudo leer el conjunto abierto, sus pruebas o sus simulaciones (o null). */
  errorConjunto: string | null
  errorRecibos: string | null
  errorSimulaciones: string | null
  /** Mallas leídas, por id de malla. */
  mallas: Map<string, MallaLeida>
  /** Piezas (por índice en el conjunto) cuya malla no se pudo traer o leer, con el porqué. */
  erroresMalla: Map<number, string>
  cargando: boolean
  /** Sube cada vez que cambia lo cargado (para que el visor y las listas se rehagan). */
  version: number
  /** Milisegundos que tardó la última carga entera (proyecto, conjunto, pruebas y mallas). */
  msCarga: number | null
}

const ESPERA_MIN_MS = 2000
const ESPERA_MAX_MS = 30_000
/** Reintento de una parte que falló por algo pasajero (conjunto, pruebas, una malla) o del flujo de eventos. */
const ESPERA_PARCIAL_MIN_MS = 1000
const ESPERA_PARCIAL_MAX_MS = 15_000
/** Tras conectar el flujo, cuánto esperar para pedir lo abierto: el servidor toma su foto ~100 ms después (A6). */
const ESPERA_AL_CONECTAR_MS = 250
const ESPERA_TRAS_CAMBIO_MS = 120

export function esperaDeReintento(n: number): number {
  return Math.min(ESPERA_MAX_MS, ESPERA_MIN_MS * 2 ** Math.max(0, n - 1))
}

export function esperaParcial(n: number): number {
  return Math.min(ESPERA_PARCIAL_MAX_MS, ESPERA_PARCIAL_MIN_MS * 2 ** Math.max(0, n - 1))
}

/** ¿Se arregla solo volviendo a pedirlo? Un 5xx (503 `ocupado`, 500), una respuesta que llegó a medias o una malla cortada. */
export function esPasajero(e: unknown): boolean {
  if (e instanceof MallaCortada) return true
  return e instanceof ErrorServicio && (e.estado >= 500 || e.codigo === 'respuesta_ilegible')
}

function textoDe(e: unknown): string {
  if (e instanceof RespuestaRara || e instanceof ErrorServicio || e instanceof SinServicio) return e.message
  return t('datos.falloLeer')
}

export class Datos {
  readonly cliente: Cliente
  private e: EstadoDatos
  private oyentes = new Set<() => void>()
  private cargaEnCurso: Promise<void> | null = null
  private otraCarga = false
  /** Las mallas del conjunto anterior (por su id, que es su sha256): al volver a él, o si comparten piezas, no se bajan otra vez. */
  private mallasDelAnterior = new Map<string, MallaLeida>()
  private generacion = 0
  private abortador: AbortController | null = null
  private eventos: AbortController | null = null
  private reloj: number | null = null
  private relojCarga: number | null = null
  private relojEventos: number | null = null
  private intentosEventos = 0
  private tras404 = false
  private parado = false
  private readonly pruebas: boolean

  constructor(c: Conexion, conjuntoPreferido: string | null, pruebas = false) {
    this.cliente = new Cliente(c)
    this.pruebas = pruebas
    this.e = {
      servicio: 'conectando', avisos: 'conectando', problema: null, falloCarga: false, reintentos: 0, reintentoEn: null, viejos: false,
      salud: null, proyecto: null, conjuntoId: conjuntoPreferido, conjunto: null, recibos: null, simulaciones: null,
      errorConjunto: null, errorRecibos: null, errorSimulaciones: null, mallas: new Map(), erroresMalla: new Map(),
      cargando: false, version: 0, msCarga: null,
    }
  }

  get estado(): EstadoDatos {
    return this.e
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  private poner(cambios: Partial<EstadoDatos>): void {
    this.e = { ...this.e, ...cambios }
    for (const f of this.oyentes) f()
  }

  iniciar(): void {
    void this.cargar()
    this.escuchar()
  }

  parar(): void {
    this.parado = true
    this.eventos?.abort()
    this.abortador?.abort()
    this.quitarReloj()
    if (this.relojCarga !== null) clearTimeout(this.relojCarga)
    if (this.relojEventos !== null) clearTimeout(this.relojEventos)
  }

  /** La persona elige otro conjunto: se vacía lo del anterior y se anula su carga si estaba en vuelo. */
  elegirConjunto(id: string): void {
    if (id === this.e.conjuntoId) return
    this.generacion++
    this.abortador?.abort()
    this.cargaEnCurso = null
    this.otraCarga = false
    this.tras404 = false
    if (this.e.mallas.size > 0) this.mallasDelAnterior = this.e.mallas
    this.poner({
      conjuntoId: id, conjunto: null, recibos: null, simulaciones: null, errorConjunto: null, errorRecibos: null, errorSimulaciones: null,
      mallas: new Map(), erroresMalla: new Map(), viejos: false, version: this.e.version + 1,
    })
    void this.cargar()
  }

  /**
   * Baja los ficheros de una simulación al abrirla (no antes) y los comprueba enteros: malla, campos e imágenes. Si
   * algo no cuadra lanza `ErrorSimulacion` con el motivo (o el error del servicio): nada se pinta a medias.
   */
  async bajarSimulacion(s: Simulacion, señal: AbortSignal): Promise<SimulacionBajada> {
    const ids = [...(s.malla ? [s.malla.vertices.id, s.malla.triangulos.id] : []), ...s.campos.map((c) => c.datos.id), ...s.apoyos.map((a) => a.vertices.id)]
    const bajados = await Promise.all(ids.map((id) => this.cliente.datos(id, señal)))
    const porId = new Map(ids.map((id, i) => [id, bajados[i]!]))
    const armada = s.malla ? armarSimulacion(s, porId) : null
    const imagenes = await Promise.all(s.imagenes.map(async (im) => {
      const b = await this.cliente.datos(im.datos.id, señal)
      const motivo = motivoImagenNoValida(b)
      if (motivo) throw new ErrorSimulacion(t('datos.imagen', { titulo: im.titulo, motivo }))
      return b
    }))
    return { armada, imagenes }
  }

  /** Baja y comprueba solo los apoyos de una simulación (§9.8), los mismos que trae `bajarSimulacion`. */
  async bajarApoyos(s: Simulacion, señal: AbortSignal): Promise<Uint8Array[]> {
    const ids = s.apoyos.map((a) => a.vertices.id)
    const bajados = await Promise.all(ids.map((id) => this.cliente.datos(id, señal)))
    return leerApoyos(s, new Map(ids.map((id, i) => [id, bajados[i]!])))
  }

  /** Para el botón «reintentar»: lo que hubiera programado se hace ya. */
  reintentarYa(): void {
    this.quitarReloj()
    if (this.e.servicio === 'caido') void this.reintentar()
    else {
      void this.cargar()
      if (!this.eventos) this.escuchar()
    }
  }

  /** Vuelve a pedir todo lo que hay abierto. Si ya hay una carga en curso, se hace otra al acabar. */
  cargar(): Promise<void> {
    if (this.parado) return Promise.resolve()
    if (this.cargaEnCurso) {
      this.otraCarga = true
      return this.cargaEnCurso
    }
    const gen = this.generacion
    const control = new AbortController()
    this.abortador = control
    const esta: Promise<void> = this.cargarUnaVez(gen, control.signal)
      .catch((e) => {
        if (gen !== this.generacion || esAbortado(e)) return
        this.alFallar(e)
      })
      .finally(() => {
        if (this.cargaEnCurso !== esta) return
        this.cargaEnCurso = null
        if (this.otraCarga && !this.parado) {
          this.otraCarga = false
          void this.cargar()
        }
      })
    this.cargaEnCurso = esta
    return esta
  }

  private async cargarUnaVez(gen: number, señal: AbortSignal): Promise<void> {
    const t0 = performance.now()
    this.poner({ cargando: true })
    const [salud, proyecto] = await Promise.all([this.cliente.salud(señal), this.cliente.proyecto(señal)])
    if (gen !== this.generacion) return
    const ids = proyecto.conjuntos.map((c) => c.id)
    const pedido = this.e.conjuntoId
    const conjuntoId = pedido !== null && ids.includes(pedido) ? pedido : (ids[0] ?? null)
    let conjunto: ConjuntoServido | null = null
    let recibos: Recibos | null = null
    let simulaciones: Simulaciones | null = null
    let errorConjunto: string | null = null
    let errorRecibos: string | null = null
    let errorSimulaciones: string | null = null
    /** Alguna parte falló por algo pasajero: se vuelve a pedir sola con espera creciente. */
    let pasajero = false
    if (conjuntoId) {
      const [c, r, s] = await Promise.allSettled([
        this.cliente.conjunto(conjuntoId, señal), this.cliente.recibos(conjuntoId, señal), this.cliente.simulaciones(conjuntoId, señal),
      ])
      if (gen !== this.generacion) return
      for (const x of [c, r, s]) {
        if (x.status === 'rejected' && (x.reason instanceof SinServicio || esAbortado(x.reason) || (x.reason instanceof ErrorServicio && x.reason.estado === 401))) throw x.reason
      }
      if (c.status === 'fulfilled') {
        conjunto = c.value
        this.tras404 = false
      } else {
        errorConjunto = textoDe(c.reason)
        if (esPasajero(c.reason)) pasajero = true
        // El conjunto desapareció entre una petición y otra: se vuelve a pedir la lista (una vez).
        if (c.reason instanceof ErrorServicio && c.reason.codigo === 'not_found' && !this.tras404) {
          this.tras404 = true
          this.otraCarga = true
        }
      }
      if (r.status === 'fulfilled') recibos = r.value
      else {
        errorRecibos = textoDe(r.reason)
        if (esPasajero(r.reason)) pasajero = true
      }
      if (s.status === 'fulfilled') simulaciones = s.value
      // 404: un servicio sin la ruta de simulaciones (§9.5) o un conjunto que ya no está: sin apartado y sin error.
      else if (!(s.reason instanceof ErrorServicio && s.reason.estado === 404)) {
        errorSimulaciones = textoDe(s.reason)
        if (esPasajero(s.reason)) pasajero = true
      }
    }
    const mallas = new Map<string, MallaLeida>()
    const erroresMalla = new Map<number, string>()
    const tiempos: { id: string; bytes: number; bajada_ms: number; lectura_ms: number }[] = []
    if (conjunto) {
      const previas = this.e.conjunto?.id === conjunto.id ? this.e.mallas : new Map<string, MallaLeida>()
      await Promise.all(conjunto.piezas.map(async (p) => {
        if (!p.malla.disponible) return
        const id = p.malla.id
        const ya = previas.get(id) ?? mallas.get(id) ?? this.mallasDelAnterior.get(id)
        if (ya) {
          mallas.set(id, ya)
          return
        }
        try {
          const t1 = performance.now()
          const bytes = await this.cliente.malla(id, señal)
          const t2 = performance.now()
          mallas.set(id, leerStlBinario(bytes))
          tiempos.push({ id, bytes: bytes.byteLength, bajada_ms: Math.round(t2 - t1), lectura_ms: Math.round(performance.now() - t2) })
        } catch (e) {
          if (e instanceof ErrorStl) erroresMalla.set(p.indice, t('datos.mallaIlegible', { error: e.message }))
          else if (e instanceof MallaCortada) {
            // §8.3: el servicio sigue; es esta malla la que no llegó entera. La pieza lo dice y se vuelve a pedir.
            erroresMalla.set(p.indice, t('datos.noCargada', { error: e.message }))
            pasajero = true
          } else if (e instanceof ErrorServicio && e.estado !== 401) {
            erroresMalla.set(p.indice, t('datos.sinMallaServicio', { error: e.message, otraVez: esPasajero(e) ? t('datos.otraVez') : '' }))
            if (esPasajero(e)) pasajero = true
          } else throw e
        }
      }))
      if (gen !== this.generacion) return
    }
    const problema = errorConjunto ?? errorRecibos ?? errorSimulaciones
      ?? (pasajero && erroresMalla.size > 0 ? t('datos.mallasFallan', { n: erroresMalla.size, primero: [...erroresMalla.values()][0]! }) : null)
    const reintentos = pasajero ? this.e.reintentos + 1 : 0
    const espera = esperaParcial(reintentos)
    this.poner({
      servicio: 'conectado', problema, falloCarga: false,
      reintentos, reintentoEn: pasajero ? Date.now() + espera : null, viejos: false, salud, proyecto, conjuntoId, conjunto, recibos,
      simulaciones, errorConjunto, errorRecibos, errorSimulaciones, mallas, erroresMalla, cargando: false, version: this.e.version + 1,
      msCarga: performance.now() - t0,
    })
    if (pasajero) this.programar(() => void this.cargar(), espera)
    else this.quitarReloj()
    // El reintento que dejó una caída (salud, carga y eventos) se acaba de quitar o ya no hace falta: si el flujo de
    // eventos no está abierto, se abre aquí (si no, nadie lo volvería a abrir: N-3).
    if (!this.eventos) this.escuchar()
    if (this.pruebas) {
      // Para las medidas: dónde se fue el tiempo de esta carga (las mallas se bajan a la vez, sus tiempos se solapan).
      ;(globalThis as { __talosCarga?: unknown }).__talosCarga = { total_ms: Math.round(performance.now() - t0), mallas: tiempos }
    }
  }

  private alFallar(e: unknown): void {
    if (this.parado) return
    if (e instanceof ErrorServicio && e.estado === 401) {
      this.quitarReloj()
      this.poner({ servicio: 'clave_rechazada', cargando: false, problema: t('datos.claveRechazada'), reintentoEn: null })
      return
    }
    if (e instanceof SinServicio) {
      this.caido(e.message)
      return
    }
    if (!(e instanceof ErrorServicio || e instanceof RespuestaRara)) console.warn('[talos] loading:', e)
    // El servicio responde, pero no se pudo leer lo pedido: se dice, lo que había se marca como viejo y se reintenta.
    const n = this.e.reintentos + 1
    const espera = esperaDeReintento(n)
    this.poner({
      cargando: false, falloCarga: true, problema: textoDe(e), reintentos: n, reintentoEn: Date.now() + espera,
      viejos: this.e.proyecto !== null || this.e.conjunto !== null || this.e.recibos !== null,
      // Ha respondido (con un error o con algo que no se entiende): el servicio está, lo que falla es la carga.
      servicio: 'conectado',
    })
    this.programar(() => void this.cargar(), espera)
  }

  private caido(texto: string): void {
    if (this.parado) return
    this.eventos?.abort()
    this.eventos = null
    // Una caída es un intento, la avise quien la avise. La carga en vuelo era de la conexión que se ha caído: se anula
    // (si no, al fallar después contaría otro intento y alargaría la espera; y si se quedara colgada, al volver no
    // podría empezar ninguna carga). Al volver se pide todo lo abierto.
    this.generacion++
    this.abortador?.abort()
    this.cargaEnCurso = null
    // Ya hay un reintento programado: una recarga pendiente (por un aviso o por conectar) fallaría igual y contaría
    // otro intento, así que se anula.
    if (this.relojCarga !== null) clearTimeout(this.relojCarga)
    this.relojCarga = null
    this.otraCarga = false
    const n = this.e.reintentos + 1
    const espera = esperaDeReintento(n)
    this.poner({
      servicio: 'caido', avisos: 'caidos', cargando: false, problema: texto, reintentos: n, reintentoEn: Date.now() + espera,
      viejos: this.e.proyecto !== null || this.e.conjunto !== null || this.e.recibos !== null,
    })
    this.programar(() => void this.reintentar(), espera)
  }

  private programar(f: () => void, ms: number): void {
    this.quitarReloj()
    this.reloj = window.setTimeout(() => {
      this.reloj = null
      f()
    }, ms)
  }

  private quitarReloj(): void {
    if (this.reloj !== null) clearTimeout(this.reloj)
    this.reloj = null
  }

  private async reintentar(): Promise<void> {
    if (this.parado) return
    try {
      await this.cliente.salud()
    } catch (e) {
      if (e instanceof ErrorServicio && e.estado === 401) {
        this.alFallar(e)
        return
      }
      this.caido(e instanceof SinServicio ? e.message : textoDe(e))
      return
    }
    void this.cargar()
    this.escuchar()
  }

  private programarCarga(ms: number): void {
    if (this.relojCarga !== null) clearTimeout(this.relojCarga)
    this.relojCarga = window.setTimeout(() => {
      this.relojCarga = null
      void this.cargar()
    }, ms)
  }

  private escuchar(): void {
    if (this.parado || this.eventos) return
    if (this.relojEventos !== null) clearTimeout(this.relojEventos)
    this.relojEventos = null
    const control = new AbortController()
    this.eventos = control
    if (this.e.avisos !== 'conectando') this.poner({ avisos: 'conectando' })
    this.cliente
      .eventos(
        // Conectado (o reconectado): lo que cambió mientras no se escuchaba no llegará como aviso (§7.5).
        () => {
          this.intentosEventos = 0
          if (this.eventos === control) this.poner({ avisos: 'abiertos' })
          this.programarCarga(ESPERA_AL_CONECTAR_MS)
        },
        // Un cambio en el proyecto: se vuelve a pedir lo abierto (la cámara y la pieza elegida se quedan).
        () => this.programarCarga(ESPERA_TRAS_CAMBIO_MS),
        control.signal,
      )
      .then(() => {
        if (this.eventos !== control) return
        this.eventos = null
        this.poner({ avisos: 'caidos' })
        if (!control.signal.aborted) this.caido(t('datos.cerro'))
      })
      .catch((e) => {
        if (this.eventos !== control) return
        this.eventos = null
        if (control.signal.aborted) return
        this.poner({ avisos: 'caidos' })
        if (e instanceof ErrorServicio && e.estado === 401) this.alFallar(e)
        else if (e instanceof ErrorServicio) {
          // El servicio responde pero no da eventos (503 `ocupado`: los oyentes tienen su tope): se sigue sin ellos,
          // la barra lo dice y se vuelve a probar con espera creciente.
          this.intentosEventos++
          if (this.relojEventos !== null) clearTimeout(this.relojEventos)
          this.relojEventos = window.setTimeout(() => {
            this.relojEventos = null
            this.escuchar()
          }, esperaParcial(this.intentosEventos))
        } else this.caido(t('datos.perdida'))
      })
  }
}
