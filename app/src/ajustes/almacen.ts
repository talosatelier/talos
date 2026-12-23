// Los ajustes en la página: se leen del puente al arrancar (antes de pintar), se ponen en <html> como atributos
// (las variables del tema cuelgan de ellos) y cada cambio se aplica al momento y se manda a guardar al proceso
// principal (solo lo que cambió: el proceso principal lo aplica sobre lo que hay en el disco). «Como el sistema» sigue
// al sistema en vivo; con la app lo decide una sola fuente, el proceso principal (`nativeTheme`), que es con lo que
// sirve la página y pinta el fondo de la ventana antes de que exista: la página lo recibe por el puente y no mira
// `prefers-color-scheme`, así las dos cosas nunca se contradicen. Sin el puente (la página abierta fuera de la app),
// `prefers-color-scheme`, y los ajustes valen mientras la página está abierta y la hoja lo dice.

import { atributosDeAjustes, DE_FABRICA, idiomaEfectivo, validarAjustes, type Ajustes } from './forma.ts'
import { esIdioma, idioma, idiomaDelSistema, ponerIdioma, t, type Idioma } from '../idioma/idioma.ts'

/** `convert`: it is a project from an earlier TALOS, and this id is what a converted copy of it is asked with. */
export type Respuesta = { ok: boolean; texto: string | null; convert?: string }

/** Lo que el preload de la app da para los ajustes y el espacio de trabajo (ver electron/preload.ts). */
export interface PuenteAjustes {
  ajustes?: { ajustes: unknown; aviso: unknown; sistemaOscuro?: unknown; sistemaIdioma?: unknown } | null
  guardarAjustes?: (a: Partial<Ajustes>) => Promise<Respuesta>
  alCambiarSistema?: (f: (oscuro: boolean) => void) => void
  espacio?: unknown
  /** Un aviso del espacio que llega después de cargar (otra instancia pidió algo que no se pudo abrir). */
  alAviso?: (f: (aviso: unknown) => void) => void
  /** Los recientes otra vez, cada vez que se sabe algo nuevo de si su carpeta sigue en el disco. */
  alRecientes?: (f: (recientes: unknown) => void) => void
  abrirProyecto?: () => Promise<Respuesta>
  /** Elige (o crea) la carpeta de un encargo nuevo: vale vacía. */
  nuevoProyecto?: () => Promise<Respuesta>
  cambiarEstado?: () => Promise<Respuesta>
  abrirReciente?: (id: string) => Promise<Respuesta>
  /** Converts a copy of the project from an earlier TALOS with that id (where, the system dialog asks) and opens it. */
  convertProject?: (id: string) => Promise<Respuesta>
  stopConverting?: () => Promise<unknown>
  /** Whether a copy is being converted: now, and each time it changes. */
  onConverting?: (f: (converting: unknown) => void) => void
}

export interface MediaOscura {
  matches: boolean
  addEventListener: (tipo: 'change', f: () => void) => void
}

export interface Raiz {
  setAttribute: (k: string, v: string) => void
}

export interface Aviso { n: number; texto: string; convert?: string }

export interface EstadoAjustes {
  ajustes: Ajustes
  /** Lo que no se entendió de lo guardado (fichero roto, de otra versión…). Se va al guardar unos buenos. */
  aviso: string | null
  /** El último guardado que falló, dicho en llano. */
  errorGuardar: string | null
  /** ¿Se guardan entre arranques? (solo con la app). */
  guardables: boolean
  sistemaOscuro: boolean
  /** El idioma del sistema (con la app, el que dice el proceso principal; sin ella, el del navegador). */
  sistemaIdioma: Idioma
  /** El último aviso del espacio de trabajo: el que trajo la página al cargar o uno que llegó después. */
  avisoEspacio: Aviso | null
  /** A copy of a project from an earlier TALOS is being converted. */
  converting: boolean
  /** Si la carpeta de cada reciente (por id) sigue en el disco, según lo último que dijo el proceso principal. */
  enDisco: Readonly<Record<string, Reciente['existe']>>
}

export class AlmacenAjustes {
  estado: EstadoAjustes
  private oyentes = new Set<() => void>()
  private guardando = Promise.resolve()
  private readonly puente: PuenteAjustes | null | undefined
  private readonly raiz: Raiz

  /** `idiomasNavegador`: los de `navigator.languages`, para cuando la app no dice el del sistema (página suelta). */
  constructor(puente: PuenteAjustes | null | undefined, raiz: Raiz, media: MediaOscura | null, idiomasNavegador: readonly string[] = []) {
    this.puente = puente
    this.raiz = raiz
    const dados = puente?.ajustes
    const validos = dados ? validarAjustes(dados.ajustes) : null
    // Sin nada que diga el del sistema (ni la app ni el navegador), se queda el de ahora.
    const sistemaIdioma = esIdioma(dados?.sistemaIdioma) ? dados.sistemaIdioma : idiomasNavegador.length > 0 ? idiomaDelSistema(idiomasNavegador) : idioma()
    // El idioma, antes del primer texto (el aviso de aquí abajo ya sale en el que toca).
    ponerIdioma(idiomaEfectivo((validos ?? DE_FABRICA).idioma, sistemaIdioma))
    let aviso = dados && typeof dados.aviso === 'string' ? dados.aviso : null
    if (dados && !validos) aviso = t('almacen.noSeEntienden')
    // Con la app, el sistema lo dice el proceso principal; sin ella, el navegador.
    const delPrincipal = typeof dados?.sistemaOscuro === 'boolean' && typeof puente?.alCambiarSistema === 'function'
    this.estado = {
      ajustes: validos ?? { ...DE_FABRICA }, aviso, errorGuardar: null,
      guardables: typeof puente?.guardarAjustes === 'function',
      sistemaOscuro: delPrincipal ? (dados!.sistemaOscuro as boolean) : (media?.matches ?? false),
      sistemaIdioma,
      avisoEspacio: leerEspacio(puente?.espacio)?.aviso ?? null,
      converting: false,
      enDisco: enDiscoPorId(leerEspacio(puente?.espacio)?.recientes ?? []),
    }
    if (typeof puente?.alAviso === 'function') {
      puente.alAviso((x) => {
        const av = leerEspacio({ aviso: x })?.aviso
        if (av) this.cambiarEstado({ avisoEspacio: av })
      })
    }
    if (typeof puente?.alRecientes === 'function') {
      puente.alRecientes((x) => this.cambiarEstado({ enDisco: enDiscoPorId(leerEspacio({ recientes: x })?.recientes ?? []) }))
    }
    if (typeof puente?.onConverting === 'function') puente.onConverting((x) => this.cambiarEstado({ converting: x === true }))
    if (delPrincipal) puente!.alCambiarSistema!((oscuro) => this.cambiarEstado({ sistemaOscuro: oscuro === true }))
    else {
      media?.addEventListener('change', () => {
        this.cambiarEstado({ sistemaOscuro: media.matches })
      })
    }
    this.aplicar()
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  leer = (): EstadoAjustes => this.estado

  /** Cambia uno o varios ajustes: se ve al momento y se manda a guardar detrás (solo lo cambiado). */
  poner(cambio: Partial<Ajustes>): void {
    const a = { ...this.estado.ajustes, ...cambio }
    this.cambiarEstado({ ajustes: a })
    this.guardar(cambio)
  }

  /** Se ve al momento pero no se guarda (el deslizador mientras se mueve; al soltarlo, `poner`). */
  previsualizar(cambio: Partial<Ajustes>): void {
    this.cambiarEstado({ ajustes: { ...this.estado.ajustes, ...cambio } })
  }

  /** What the app answered, for when whoever asked is no longer there to say it (the sheet was closed): as a notice of its own. */
  notify(r: Respuesta): void {
    if (r.ok || typeof r.texto !== 'string') return
    // Below zero: those of the main process count up from one.
    const n = Math.min(0, this.estado.avisoEspacio?.n ?? 0, -Date.now()) - 1
    this.cambiarEstado({ avisoEspacio: { n, texto: r.texto, ...(r.convert ? { convert: r.convert } : {}) } })
  }

  restablecer(): void {
    this.poner({ ...DE_FABRICA })
  }

  private guardar(a: Partial<Ajustes>): void {
    const g = this.puente?.guardarAjustes
    if (typeof g !== 'function') return
    // En orden: el último cambio es el último que se escribe.
    this.guardando = this.guardando.then(async () => {
      try {
        const r = await g(a)
        if (r && r.ok) this.cambiarEstado({ errorGuardar: null, aviso: null })
        else this.cambiarEstado({ errorGuardar: (r && typeof r.texto === 'string' ? r.texto : null) ?? t('almacen.noGuardados') })
      } catch (e) {
        // En llano; el detalle, a la consola.
        console.warn('[talos] saving the settings:', e instanceof Error ? e.message : String(e))
        this.cambiarEstado({ errorGuardar: t('almacen.noContesto') })
      }
    })
  }

  private cambiarEstado(c: Partial<EstadoAjustes>): void {
    this.estado = { ...this.estado, ...c }
    this.aplicar()
    for (const f of this.oyentes) f()
  }

  /** El idioma que se ve: el elegido o, con «como el sistema», el del sistema. */
  idioma(): Idioma {
    return idiomaEfectivo(this.estado.ajustes.idioma, this.estado.sistemaIdioma)
  }

  private aplicar(): void {
    for (const [k, v] of Object.entries(atributosDeAjustes(this.estado.ajustes, this.estado.sistemaOscuro, this.estado.sistemaIdioma))) this.raiz.setAttribute(k, v)
    // Después de los atributos: quien se repinta al cambiar el idioma ya ve el `lang` nuevo.
    ponerIdioma(this.idioma())
  }
}

export type OrigenEstado = 'dado' | 'convencion' | 'serie' | 'elegido' | 'reciente' | null

export interface Reciente {
  id: string
  proyecto: string
  estado: string | null
  abierto: string
  /**
   * ¿Sigue la carpeta del proyecto en el disco? Lo mira el proceso principal, aparte y con plazo: null mientras no se sabe
   * (sin marca), `'no_contesta'` si el disco no respondió a tiempo (no se sabe; nunca «ya no está»).
   */
  existe: boolean | 'no_contesta' | null
}

export interface Espacio {
  proyecto: string | null
  estado: string | null
  origenEstado: OrigenEstado
  recientes: Reciente[]
  aviso: Aviso | null
}

const ORIGENES = new Set(['dado', 'convencion', 'serie', 'elegido', 'reciente'])
const leerExiste = (x: unknown): Reciente['existe'] => (x === true || x === false || x === 'no_contesta' ? x : null)
const enDiscoPorId = (l: readonly Reciente[]) => Object.fromEntries(l.map((r) => [r.id, r.existe]))
const texto = (x: unknown): string | null => (typeof x === 'string' ? x : null)

/** El espacio de trabajo que da el proceso principal, comprobado campo a campo (lo raro se queda fuera). */
export function leerEspacio(x: unknown): Espacio | null {
  if (!x || typeof x !== 'object') return null
  const o = x as Record<string, unknown>
  const recientes = Array.isArray(o.recientes)
    ? o.recientes.filter((r): r is Reciente => {
      const e = r as Record<string, unknown> | null
      return !!e && typeof e === 'object' && typeof e.id === 'string' && typeof e.proyecto === 'string' && (e.estado === null || typeof e.estado === 'string') && typeof e.abierto === 'string'
    }).map((r) => ({ id: r.id, proyecto: r.proyecto, estado: r.estado, abierto: r.abierto, existe: leerExiste((r as { existe?: unknown }).existe) }))
    : []
  const av = o.aviso as Record<string, unknown> | null
  return {
    proyecto: texto(o.proyecto),
    estado: texto(o.estado),
    origenEstado: typeof o.origenEstado === 'string' && ORIGENES.has(o.origenEstado) ? (o.origenEstado as OrigenEstado) : null,
    recientes,
    aviso: av && typeof av === 'object' && typeof av.n === 'number' && typeof av.texto === 'string' ? { n: av.n, texto: av.texto, ...(typeof av.convert === 'string' ? { convert: av.convert } : {}) } : null,
  }
}

let unico: AlmacenAjustes | null = null

/** Se llama una vez en main.tsx, antes de pintar: lee los ajustes del puente y los pone en <html>. */
export function iniciarAjustes(puente: PuenteAjustes | null | undefined, raiz: Raiz, media: MediaOscura | null, idiomasNavegador: readonly string[] = []): AlmacenAjustes {
  unico = new AlmacenAjustes(puente, raiz, media, idiomasNavegador)
  return unico
}

/** El almacén de la ventana (el de `iniciarAjustes`, o uno de fábrica si no se inició). */
export function almacenAjustes(): AlmacenAjustes {
  unico ??= new AlmacenAjustes(null, { setAttribute: () => undefined }, null)
  return unico
}
