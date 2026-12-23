// Las fotos que irán con el próximo mensaje, cada una con su comentario, fuera de React (como `datos.ts`). Se preparan aquí,
// en el equipo: se abren, se ponen derechas, se encogen si hace falta y se vuelven a guardar, con lo que no viaja nada de lo
// que la cámara apunta en el fichero (el lugar, entre otras cosas). Lo que no vale se dice por su nombre, sin perder las demás.
//
// Se guardan según se añaden (los bytes en IndexedDB, lo escrito en localStorage): un envío que falla, una recarga o cerrar la
// aplicación no las pierde. Solo se van al mandarlas o al quitarlas.

import type { Foto } from './api/agentes.ts'
import { comentarioLimpio, MAX_BYTES, MAX_FOTOS, medidasAlMandar, pesoEnMB, porQueNoVale, textoNoCabe, textoNoSeLee, textoRota, tipoPorBytes, type Medidas } from './dominio/fotos.ts'
import { t } from './idioma/idioma.ts'

export interface FotoPreparada {
  tipo: Foto['tipo']
  datos: Uint8Array<ArrayBuffer>
  /** Lo que mide y pesa al mandarla. */
  medidas: Medidas
  /** De dónde sale: lo que medía y pesaba el fichero. */
  original: Medidas & { bytes: number }
}

export interface FotoDelMensaje extends FotoPreparada {
  id: string
  nombre: string
  comentario: string
}

export interface EstadoFotos {
  fotos: readonly FotoDelMensaje[]
  /** Cuántas se están preparando (o recuperando): hasta que acaben no se envía. */
  preparando: number
  /** Lo que no ha podido entrar, y por qué. */
  avisos: readonly { k: number; nombre: string; texto: string }[]
}

/** Donde se guardan los bytes mientras el mensaje no sale. */
export interface Almacen {
  poner(id: string, b: Uint8Array): Promise<void>
  leer(id: string): Promise<Uint8Array | null>
  /** Se queda solo con estos. */
  dejarSolo(ids: readonly string[]): Promise<void>
}

type Apunte = Omit<FotoDelMensaje, 'datos'>

const CLAVE = 'talos-ventana-fotos'
export const apuntesDeFotos = {
  leer: (): string | null => { try { return localStorage.getItem(CLAVE) } catch { return null } },
  guardar: (s: string): void => { try { localStorage.setItem(CLAVE, s) } catch { /* sin almacenamiento: al recargar se pierden */ } },
}

/** Una base pequeña del navegador. Se abre al usarla; si no se puede, cada operación falla y quien llama lo dice. */
export const almacenDelNavegador: Almacen = (() => {
  let base: Promise<IDBDatabase> | null = null
  const abrir = () => (base ??= new Promise<IDBDatabase>((ok, mal) => {
    const r = indexedDB.open(CLAVE, 1)
    r.onupgradeneeded = () => { r.result.createObjectStore('fotos') }
    r.onsuccess = () => ok(r.result)
    r.onerror = () => { base = null; mal(r.error ?? new Error('it does not open')) }
  }))
  const hacer = async <T>(modo: IDBTransactionMode, f: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> => {
    const t = (await abrir()).transaction('fotos', modo)
    return new Promise<T>((ok, mal) => {
      const r = f(t.objectStore('fotos'))
      t.oncomplete = () => ok(r.result)
      t.onerror = t.onabort = () => mal(t.error ?? new Error('it is not saved'))
    })
  }
  return {
    poner: async (id, b) => { await hacer('readwrite', (s) => s.put(b, id)) },
    leer: async (id) => {
      const b: unknown = await hacer('readonly', (s) => s.get(id))
      return b instanceof Uint8Array ? b : null
    },
    dejarSolo: async (ids) => {
      for (const k of await hacer('readonly', (s) => s.getAllKeys())) if (!ids.includes(String(k))) await hacer('readwrite', (s) => s.delete(k))
    },
  }
})()

function lienzo({ ancho, alto }: Medidas): { c: HTMLCanvasElement; x: CanvasRenderingContext2D } {
  const c = document.createElement('canvas')
  c.width = ancho
  c.height = alto
  const x = c.getContext('2d')
  if (!x) throw new Error('no canvas')
  return { c, x }
}
const codificar = (c: HTMLCanvasElement, tipo: string, calidad?: number) =>
  new Promise<Blob>((ok, mal) => c.toBlob((b) => (b ? ok(b) : mal(new Error('it is not encoded'))), tipo, calidad))

/** La foto lista para mandar, o por qué no vale. */
export async function preparar(fichero: Blob): Promise<FotoPreparada | { error: string }> {
  let b: Uint8Array<ArrayBuffer>
  try {
    b = new Uint8Array(await fichero.arrayBuffer())
  } catch {
    return { error: textoNoSeLee() }
  }
  const no = porQueNoVale(b)
  if (no !== null) return { error: no }
  let mapa: ImageBitmap
  try {
    // Derecha, como la enseñaría el móvil: la vuelta que dice su cabecera se aplica aquí, porque la cabecera no viaja.
    mapa = await createImageBitmap(new Blob([b], { type: tipoPorBytes(b)! }), { imageOrientation: 'from-image' })
  } catch {
    return { error: textoRota() }
  }
  try {
    const original = { ancho: mapa.width, alto: mapa.height, bytes: b.length }
    let medidas: Medidas = medidasAlMandar(original)
    const dibujar = (fondo: boolean) => {
      const { c, x } = lienzo(medidas)
      if (fondo) {
        x.fillStyle = '#fff'
        x.fillRect(0, 0, c.width, c.height)
      }
      x.imageSmoothingQuality = 'high'
      x.drawImage(mapa, 0, 0, c.width, c.height)
      return c
    }
    let salida: Blob | null = null
    // Una captura o un plano en PNG sigue en PNG (sin manchas en las líneas) si no pesa de más.
    if (tipoPorBytes(b) !== 'image/jpeg') salida = await codificar(dibujar(false), 'image/png')
    for (let calidad = 0.9; salida === null || salida.size > MAX_BYTES; calidad -= 0.15) {
      if (calidad < 0.5) {
        medidas = { ancho: Math.max(1, Math.round(medidas.ancho * 0.75)), alto: Math.max(1, Math.round(medidas.alto * 0.75)) }
        calidad = 0.9
      }
      salida = await codificar(dibujar(true), 'image/jpeg', calidad)
    }
    const datos = new Uint8Array(await salida.arrayBuffer())
    return { tipo: tipoPorBytes(datos)!, datos, medidas: { ancho: medidas.ancho, alto: medidas.alto }, original }
  } catch {
    return { error: t('fotos.noPreparada') }
  } finally {
    mapa.close()
  }
}

export class FotosDelMensaje {
  private e: EstadoFotos = { fotos: [], preparando: 0, avisos: [] }
  private readonly oyentes = new Set<() => void>()
  private readonly apuntes: typeof apuntesDeFotos
  private readonly almacen: Almacen
  private readonly preparar: typeof preparar
  private cola: Promise<void> = Promise.resolve()
  private contador = 0
  /** Las que se están recuperando: lo escrito de ellas sigue apuntado hasta saber si están. */
  private porVolver: Apunte[] = []

  constructor(o: { apuntes?: typeof apuntesDeFotos; almacen?: Almacen; preparar?: typeof preparar } = {}) {
    this.apuntes = o.apuntes ?? apuntesDeFotos
    this.almacen = o.almacen ?? almacenDelNavegador
    this.preparar = o.preparar ?? preparar
    this.porVolver = this.leerApuntes()
    if (this.porVolver.length > 0) {
      this.e = { ...this.e, preparando: this.porVolver.length }
      this.cola = this.recuperar()
    } else void this.almacen.dejarSolo([]).catch(() => undefined)
  }

  get estado(): EstadoFotos {
    return this.e
  }

  /** ¿Hay algo que mandar, aunque aún se esté recuperando? */
  get hay(): boolean {
    return this.e.fotos.length + this.e.preparando > 0
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  private poner(cambios: Partial<EstadoFotos>): void {
    this.e = { ...this.e, ...cambios }
    for (const f of this.oyentes) f()
  }

  private leerApuntes(): Apunte[] {
    try {
      const l: unknown = JSON.parse(this.apuntes.leer() ?? '[]')
      return Array.isArray(l) ? (l as Apunte[]).filter((x) => typeof x?.id === 'string' && typeof x.nombre === 'string' && typeof x.comentario === 'string' && x.medidas?.ancho > 0 && x.original?.bytes > 0).slice(0, MAX_FOTOS) : []
    } catch {
      return []
    }
  }

  private guardar(): void {
    this.apuntes.guardar(JSON.stringify([...this.porVolver, ...this.e.fotos.map(({ datos: _datos, ...x }) => x)]))
  }

  private async recuperar(): Promise<void> {
    for (const x of [...this.porVolver]) {
      const b = await this.almacen.leer(x.id).catch(() => null)
      this.porVolver.shift()
      if (b && tipoPorBytes(b) === x.tipo) this.poner({ fotos: [...this.e.fotos, { ...x, datos: new Uint8Array(b) }], preparando: this.e.preparando - 1 })
      else {
        this.avisar(x.nombre, `${t('fotos.noRecuperada')}${x.comentario.trim() === '' ? '' : t('fotos.suTexto', { texto: x.comentario })}`)
        this.poner({ preparando: this.e.preparando - 1 })
      }
      this.guardar()
    }
    await this.almacen.dejarSolo(this.e.fotos.map((f) => f.id)).catch(() => undefined)
  }

  private avisar(nombre: string, texto: string): void {
    this.poner({ avisos: [...this.e.avisos, { k: ++this.contador, nombre, texto }] })
  }

  quitarAvisos(): void {
    this.poner({ avisos: [] })
  }

  /** De una en una (una foto de móvil abierta ocupa decenas de megas): la que no vale se dice y se sigue con las demás. */
  anadir(ficheros: readonly { nombre: string; fichero: Blob }[]): Promise<void> {
    if (ficheros.length === 0) return this.cola
    this.poner({ preparando: this.e.preparando + ficheros.length, avisos: [] })
    this.cola = this.cola.then(async () => {
      for (const { nombre, fichero } of ficheros) {
        if (this.e.fotos.length >= MAX_FOTOS) this.avisar(nombre, textoNoCabe())
        else {
          const r = await this.preparar(fichero)
          if ('error' in r) this.avisar(nombre, r.error)
          else {
            const id = crypto.randomUUID()
            // Sin sitio para guardarla, va igual con el mensaje: solo se perdería al recargar, y se dice.
            await this.almacen.poner(id, r.datos).catch(() => this.avisar(nombre, t('fotos.noGuardada')))
            this.poner({ fotos: [...this.e.fotos, { ...r, id, nombre, comentario: '' }] })
            this.guardar()
          }
        }
        this.poner({ preparando: this.e.preparando - 1 })
      }
    })
    return this.cola
  }

  comentar(id: string, texto: string): void {
    this.poner({ fotos: this.e.fotos.map((f) => (f.id === id ? { ...f, comentario: comentarioLimpio(texto) } : f)) })
    this.guardar()
  }

  /** Quita las que se digan (la persona, o porque ya se han mandado). */
  quitar(ids: readonly string[]): void {
    this.poner({ fotos: this.e.fotos.filter((f) => !ids.includes(f.id)) })
    this.guardar()
    this.cola = this.cola.then(() => this.almacen.dejarSolo([...this.porVolver, ...this.e.fotos].map((f) => f.id)).catch(() => undefined))
  }

  /** Lo que va en el mensaje. */
  paraMandar(): { ids: string[]; fotos: Foto[] } {
    return { ids: this.e.fotos.map((f) => f.id), fotos: this.e.fotos.map((f) => ({ tipo: f.tipo, datos: f.datos, comentario: f.comentario })) }
  }
}

/** Qué se ha hecho con ella al prepararla, en una línea. */
export function deDondeSale(f: FotoPreparada): string {
  const { original: o, medidas: m } = f
  const mide = t('fotos.medidas', { ancho: o.ancho, alto: o.alto, peso: pesoEnMB(o.bytes) })
  return o.ancho === m.ancho && o.alto === m.alto ? `${mide}.` : t('fotos.reducidaA', { mide, ancho: m.ancho, alto: m.alto, peso: pesoEnMB(f.datos.length) })
}
