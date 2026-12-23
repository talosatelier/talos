// Lo que la página sabe de «Exportar»: qué formatos se pueden, qué se está exportando y en qué acabó lo último. Habla con el
// proceso principal por `window.talosExportar` (contracts/ventana §9.10) y no manda rutas: solo el id del conjunto, el
// formato y si van las cargas. Lo que llega se comprueba antes de creerlo. Vive fuera de React.

import { entero, objeto, QUIETO_MS, texto } from './simulador.ts'
import { t } from './idioma/idioma.ts'

/** Los que la ventana sabe nombrar, en el orden en que se enseñan. */
export type Formato = 'mjcf' | 'usd'
const FORMATOS: readonly string[] = ['mjcf', 'usd'] satisfies Formato[]

export interface Pedido { conjunto: string; formato: Formato; cargas: boolean }
export interface EnMarcha extends Pedido { fase: string; hecho: number | null; total: number | null }
/** `codigo`: el del programa, si fue él quien falló. */
export interface FalloAlExportar extends Pedido { texto: string; codigo?: string }
export interface Hecho extends Pedido {
  /** Dentro del proyecto. */
  carpeta: string
  avisos: string[]
  /** Los avisos que no se han mandado, por ser demasiados. */
  mas: number
  /** Lo que lo exportado no lleva, con las palabras del programa, y lo que no se ha mandado. */
  noCubre: string[]
  masNoCubre: number
  /** Se ha podido leer lo que dice de ella. */
  leido: boolean
  /** Dónde está guardada la anterior, si la persona la había tocado; '' si no se sabe con qué nombre. */
  apartada: string | null
}
export interface EstadoExportar {
  /** null mientras no ha contestado. */
  formatos: { formato: Formato; sePuede: boolean; motivo: string | null }[] | null
  /** Por qué no se puede con ninguno, o null. */
  motivo: string | null
  enMarcha: EnMarcha | null
  fallo: FalloAlExportar | null
  hecho: Hecho | null
  /** Por qué no se ha podido enseñar la carpeta, o null. */
  noEnsenada: string | null
}

export interface PuenteExportar {
  quePuede: () => Promise<unknown>
  hacer: (p: Pedido) => Promise<unknown>
  cancelar: () => Promise<unknown>
  /** La carpeta de lo último exportado: no dice cuál. */
  ensenar: () => Promise<unknown>
  /** Da el estado de ahora al apuntarse y cada cambio: `{ estado, fallo, hecho? }`. */
  alCambiar: (f: (x: unknown) => void) => void
}

declare global {
  interface Window { talosExportar?: unknown }
}

export function puenteDeExportar(x: unknown): PuenteExportar | null {
  const o = objeto(x)
  return o && ['quePuede', 'hacer', 'cancelar', 'ensenar', 'alCambiar'].every((k) => typeof o[k] === 'function') ? (o as unknown as PuenteExportar) : null
}

function queEs(x: unknown): Pedido | null {
  const o = objeto(x)
  const conjunto = texto(o?.conjunto)
  return o && conjunto && typeof o.formato === 'string' && FORMATOS.includes(o.formato) && typeof o.cargas === 'boolean' ? { conjunto, formato: o.formato as Formato, cargas: o.cargas } : null
}

export function leerQuePuede(x: unknown): Pick<EstadoExportar, 'formatos' | 'motivo'> {
  const o = objeto(x)
  const formatos: NonNullable<EstadoExportar['formatos']> = []
  for (const f of FORMATOS) {
    const e = objeto((Array.isArray(o?.formatos) ? o.formatos : []).find((y: unknown) => objeto(y)?.formato === f))
    if (e) formatos.push({ formato: f as Formato, sePuede: e.se_puede === true, motivo: texto(e.motivo) })
  }
  return { formatos, motivo: texto(o?.motivo) ?? (formatos.length === 0 ? t('exportar.sinMotivo') : null) }
}

function leerEnMarcha(x: unknown): EnMarcha | null {
  const q = queEs(x)
  const o = objeto(x)
  return q && o ? { ...q, fase: texto(o.fase)?.slice(0, 40) ?? '', hecho: entero(o.hecho), total: entero(o.total) } : null
}

function leerFallo(x: unknown): FalloAlExportar | null {
  const q = queEs(x)
  const o = objeto(x)
  const codigo = texto(o?.codigo, 40)
  return q ? { ...q, texto: texto(o?.texto, 4000) ?? t('exportar.programa.sinPorque'), ...(codigo ? { codigo } : {}) } : null
}

const textos = (x: unknown): string[] => (Array.isArray(x) ? x : []).flatMap((a: unknown) => texto(a, 601) ?? [])

export function leerHecho(x: unknown): Hecho | null {
  const q = queEs(x)
  const o = objeto(x)
  const carpeta = texto(o?.carpeta)
  if (!q || !o || !carpeta) return null
  return {
    ...q, carpeta, avisos: textos(o.avisos), mas: entero(o.mas) ?? 0, noCubre: textos(o.noCubre), masNoCubre: entero(o.masNoCubre) ?? 0, leido: o.leido === true,
    apartada: typeof o.apartada === 'string' ? o.apartada.slice(0, 600) : null,
  }
}

export class Exportador {
  estado: EstadoExportar = { formatos: null, motivo: null, enMarcha: null, fallo: null, hecho: null, noEnsenada: null }
  private readonly oyentes = new Set<() => void>()
  private readonly puente: PuenteExportar
  private readonly ahora: () => number
  /** Cuándo empezó o acabó (lo que cambia de sitio los botones). */
  private cambio = -Infinity
  /** La aplicación ya sabe de la que está en marcha: un «nada en marcha» que llegue ahora es que ha acabado. */
  private confirmada = false
  /** Sube con cada una que se pide: la respuesta tardía a una de antes no toca la de ahora. */
  private turno = 0

  constructor(puente: PuenteExportar, ahora: () => number = () => performance.now()) {
    this.puente = puente
    this.ahora = ahora
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  private poner(x: Partial<EstadoExportar>): void {
    if ('enMarcha' in x && (x.enMarcha === null) !== (this.estado.enMarcha === null)) this.cambio = this.ahora()
    this.estado = { ...this.estado, ...x }
    for (const f of this.oyentes) f()
  }

  iniciar(): void {
    this.puente.alCambiar((x) => {
      const o = objeto(x)
      const enMarcha = leerEnMarcha(o?.estado)
      if (enMarcha) this.confirmada = true
      else if (this.estado.enMarcha && !this.confirmada) return
      const fallo = enMarcha ? null : leerFallo(o?.fallo)
      const hecho = enMarcha ? null : leerHecho(o?.hecho)
      // Que no hay nada en marcha, a secas, no quita lo que se está diciendo: por qué no se ha hecho lo que se pidió.
      if (!enMarcha && !fallo && !hecho && !this.estado.enMarcha) return
      this.poner({ enMarcha, fallo, hecho, noEnsenada: null })
    })
  }

  /** Al abrir el panel, y cada vez: lo que faltaba puede que ya esté. */
  async preguntar(): Promise<void> {
    try {
      this.poner(leerQuePuede(await this.puente.quePuede()))
    } catch {
      this.poner({ formatos: [], motivo: t('exportar.noContesta') })
    }
  }

  async hacer(p: Pedido): Promise<void> {
    if (this.estado.enMarcha || this.ahora() - this.cambio < QUIETO_MS) return
    const turno = ++this.turno
    this.confirmada = false
    // Ya, sin esperar a la aplicación: que una doble pulsación no pida dos.
    this.poner({ enMarcha: { ...p, fase: '', hecho: null, total: null }, fallo: null, hecho: null, noEnsenada: null })
    let r: Record<string, unknown> | null = null
    try {
      r = objeto(await this.puente.hacer(p))
    } catch {
      // sin respuesta: se dice abajo
    }
    if (turno !== this.turno || !this.estado.enMarcha) return
    if (r?.ok === true) this.confirmada = true
    // Confirmada sin haberla aceptado: hay otra en marcha que no es de esta página, y esa la cuenta la aplicación.
    else if (!this.confirmada) this.poner({ enMarcha: null, fallo: r?.codigo === 'parado' ? null : { ...p, texto: texto(r?.texto) ?? t('exportar.noContesta') } })
  }

  async parar(): Promise<void> {
    if (!this.estado.enMarcha || this.ahora() - this.cambio < QUIETO_MS) return
    const { turno } = this
    let r: Record<string, unknown> | null = null
    try {
      r = objeto(await this.puente.cancelar())
    } catch {
      // Si no contesta, sigue diciendo que está en marcha: es lo que se sabe.
    }
    // Aún se comprobaba el conjunto: no hay nada más que esperar. Si ya la hacía, cómo acaba lo cuenta la aplicación.
    if (r?.ok === true && turno === this.turno && this.estado.enMarcha && !this.confirmada) this.poner({ enMarcha: null })
  }

  async ensenar(): Promise<void> {
    let r: Record<string, unknown> | null = null
    try {
      r = objeto(await this.puente.ensenar())
    } catch {
      // sin respuesta: se dice abajo
    }
    this.poner({ noEnsenada: r?.ok === true ? null : (texto(r?.texto) ?? t('exportar.noContesta')) })
  }
}
