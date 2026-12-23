// Lo que la página sabe del generador de simulaciones: qué tipos puede calcular, qué está generando y el último fallo.
// Habla con el proceso principal por `window.talosSimulaciones` (contrato generar-simulacion-v1) y no manda rutas: solo
// el tipo y los ids del conjunto y la pieza. Lo que llega se comprueba antes de creerlo. La aplicación hace una cada vez: si
// se piden varias, la cola está aquí. Vive fuera de React.

import { sinGenerador, type EnMarcha, type EstadoSimulador, type FalloAlGenerar, type Pedido } from './dominio/filas-simulaciones.ts'
import { t } from './idioma/idioma.ts'

export interface PuenteSimulaciones {
  quePuede: () => Promise<unknown>
  generar: (p: { tipo: string; conjunto: string; pieza: string | null }) => Promise<unknown>
  cancelar: () => Promise<unknown>
  /** Da el estado de ahora al apuntarse y cada cambio: `{ estado, fallo }`. */
  alCambiar: (f: (x: unknown) => void) => void
}

declare global {
  interface Window { talosSimulaciones?: unknown }
}

export const objeto = (x: unknown): Record<string, unknown> | null => (x !== null && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : null)
export const texto = (x: unknown, max = 600): string | null => (typeof x === 'string' && x.trim() !== '' ? x.slice(0, max) : null)
export const entero = (x: unknown): number | null => (typeof x === 'number' && Number.isSafeInteger(x) && x >= 0 ? x : null)

export function puenteDeSimulaciones(x: unknown): PuenteSimulaciones | null {
  const o = objeto(x)
  return o && ['quePuede', 'generar', 'cancelar', 'alCambiar'].every((k) => typeof o[k] === 'function') ? (o as unknown as PuenteSimulaciones) : null
}

function queEs(x: unknown): { tipo: string; conjunto: string; pieza: string | null } | null {
  const o = objeto(x)
  const tipo = texto(o?.tipo)
  const conjunto = texto(o?.conjunto)
  return o && tipo && conjunto && (o.pieza === null || typeof o.pieza === 'string') ? { tipo, conjunto, pieza: o.pieza } : null
}

export function leerEnMarcha(x: unknown): EnMarcha | null {
  const q = queEs(x)
  const o = objeto(x)
  return q && o ? { ...q, fase: texto(o.fase)?.slice(0, 40) ?? '', hecho: entero(o.hecho), total: entero(o.total) } : null
}

export function leerFallo(x: unknown): FalloAlGenerar | null {
  const q = queEs(x)
  return q ? { ...q, texto: texto(objeto(x)?.texto) ?? t('datos.sim.sinPorque') } : null
}

export function leerTipos(x: unknown): Pick<EstadoSimulador, 'tipos' | 'motivo'> {
  const o = objeto(x)
  const tipos: NonNullable<EstadoSimulador['tipos']> = new Map()
  if (Array.isArray(o?.tipos)) {
    for (const x of o.tipos) {
      const e = objeto(x)
      if (typeof e?.tipo === 'string') tipos.set(e.tipo, { sePuede: e.se_puede === true, todavia: e.todavia === true, motivo: texto(e.motivo) })
    }
  }
  return { tipos, motivo: texto(o?.motivo) ?? (tipos.size === 0 ? t('datos.sim.nadaQueSeEntienda') : null) }
}

/**
 * «Generar» y «Parar» salen en el mismo sitio: el segundo clic de un doble clic no puede parar lo que acaba de pedir el
 * primero, ni pedir otra el clic que iba a parar lo que justo acabó.
 */
export const QUIETO_MS = 400

const misma = (a: Pedido, b: Pedido): boolean => a.tipo === b.tipo && a.conjunto === b.conjunto && a.pieza === b.pieza

export class Simulador {
  estado: EstadoSimulador = { ...sinGenerador(), tipos: null, motivo: null }
  private readonly oyentes = new Set<() => void>()
  private readonly puente: PuenteSimulaciones
  private readonly alAcabar: () => void
  private readonly ahora: () => number
  /** Cuándo empezó la primera o acabó la última (lo que cambia de sitio los botones). */
  private cambio = -Infinity
  /** La aplicación ya sabe de la que está en marcha: un «nada en marcha» que llegue ahora es que ha acabado. */
  private confirmada = false
  /** Sube con cada una que se pide: la respuesta tardía a una de antes no toca la de ahora. */
  private turno = 0

  /** `alAcabar`: lo que se generaba ha acabado (bien, mal o parado); la lista del servicio puede haber cambiado. */
  constructor(puente: PuenteSimulaciones, alAcabar: () => void = () => undefined, ahora: () => number = () => performance.now()) {
    this.puente = puente
    this.ahora = ahora
    this.alAcabar = alAcabar
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  private poner(x: Partial<EstadoSimulador>): void {
    if ('enMarcha' in x && (x.enMarcha === null) !== (this.estado.enMarcha === null)) this.cambio = this.ahora()
    this.estado = { ...this.estado, ...x }
    for (const f of this.oyentes) f()
  }

  iniciar(): void {
    this.puente.alCambiar((x) => {
      const o = objeto(x)
      this.llega(leerEnMarcha(o?.estado), leerFallo(o?.fallo))
    })
    this.puente.quePuede().then(
      (x) => this.poner(leerTipos(x)),
      () => this.poner({ tipos: new Map(), motivo: t('datos.sim.noContesta') }),
    )
  }

  private llega(e: EnMarcha | null, fallo: FalloAlGenerar | null): void {
    const mia = this.estado.enMarcha
    if (e) {
      this.confirmada = true
      this.poner({ enMarcha: e })
    } else if (!mia) {
      if (fallo) this.poner({ fallos: this.conFallo(fallo) })
    } else if (this.confirmada || (fallo !== null && misma(fallo, mia))) this.acaba(fallo)
  }

  private conFallo(f: FalloAlGenerar): FalloAlGenerar[] {
    return [...this.estado.fallos.filter((x) => !misma(x, f)), f]
  }

  /** Ha acabado la de ahora: va la siguiente de la cola, si la hay, sin pasar por «nada en marcha». */
  private acaba(fallo: FalloAlGenerar | null): void {
    const fallos = fallo ? this.conFallo(fallo) : this.estado.fallos
    const [otra, ...cola] = this.estado.cola
    if (otra) void this.pedir(otra, cola, fallos)
    else this.poner({ enMarcha: null, fallos })
    this.alAcabar()
  }

  private async pedir(p: Pedido, cola: Pedido[], fallos: FalloAlGenerar[]): Promise<void> {
    const turno = ++this.turno
    this.confirmada = false
    // Ya, sin esperar a la aplicación: que una doble pulsación no pida dos.
    this.poner({ enMarcha: { ...p, fase: '', hecho: null, total: null }, cola, fallos: fallos.filter((f) => !misma(f, p)) })
    let r: Record<string, unknown> | null = null
    try {
      r = objeto(await this.puente.generar(p))
    } catch {
      // sin respuesta: se dice abajo
    }
    if (turno !== this.turno || !this.estado.enMarcha) return
    if (r?.ok === true) {
      this.confirmada = true
      return
    }
    const fallo = { ...p, texto: texto(r?.texto) ?? t('datos.sim.noContestaMay') }
    // Hay otra en marcha que no es de esta página: lo que esperaba se deja, y esa la cuenta la aplicación.
    if (r?.codigo === 'ocupado') this.poner({ cola: [], enMarcha: misma(this.estado.enMarcha, p) && !this.confirmada ? null : this.estado.enMarcha, fallos: this.conFallo(fallo) })
    else this.acaba(fallo)
  }

  /** Una o varias del mismo tipo, una detrás de otra: la aplicación solo hace una a la vez. */
  async generar(tipo: string, conjunto: string, piezas: readonly (string | null)[]): Promise<void> {
    if (this.estado.enMarcha || this.ahora() - this.cambio < QUIETO_MS) return
    const [primera, ...cola] = [...new Set(piezas)].map((pieza) => ({ tipo, conjunto, pieza }))
    if (primera) await this.pedir(primera, cola, this.estado.fallos)
  }

  /** Para la de ahora y olvida las que esperaban. */
  async parar(): Promise<void> {
    if (!this.estado.enMarcha || this.ahora() - this.cambio < QUIETO_MS) return
    // Antes de nada: que el aviso de que se ha parado no lance la siguiente.
    this.poner({ cola: [] })
    try {
      await this.puente.cancelar()
    } catch {
      // Si no contesta, la fila sigue diciendo que está en marcha: es lo que se sabe.
    }
  }
}
