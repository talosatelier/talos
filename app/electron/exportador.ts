// Exporta un conjunto para los simuladores: arranca el programa aparte `python -m talos_trabajadores.exportar`, que deja
// `<proyecto>/exportado/<id>/`. La página solo manda el id del conjunto, el formato y si van las cargas; aquí se comprueban
// contra el proyecto abierto y contra lo que el programa dice que se puede, y la ruta la pone este proceso. Lanzarlo,
// seguirlo y pararlo es lo común de `programa-aparte.ts`. Sin Electron: se prueba con `node --test`.

import { readFile, realpath, stat } from 'node:fs/promises'
import { join, sep } from 'node:path'
import { no, objeto, opcion, ProgramaAparte, texto, type Contesta, type DatosPrograma, type EstadoPrograma, type Palabras, type Sitio } from './programa-aparte.ts'
import { t as tr } from '../src/idioma/idioma.ts'

const FORMATOS = ['mjcf', 'usd']
/** El nombre de una carpeta de `exportado/`: lo que puede salir de un id de conjunto (contrato §4.2), nunca una ruta. */
const CARPETA = /^[A-Za-z0-9_-]{1,255}$/
/** `exportado.json` crece con el robot (de decenas de KB a algo más de 1 MB); más no es suyo. */
const MAX_JSON = 4 * 1024 * 1024
/** De los avisos, y de lo que dice que no lleva. */
const MAX_LINEAS = 20
const MAX_LARGO = 600
/** Lo que se espera al disco del proyecto. */
const PLAZO_DISCO = 5000

export interface Peticion { conjunto: string; formato: string; cargas: boolean }
export interface Hecho extends Peticion {
  /** Dentro del proyecto: `exportado/<id>`. */
  carpeta: string
  /** Los de `exportado.json`, con tope; `mas`: cuántos quedan sin decir. */
  avisos: string[]
  mas: number
  /** Lo que dice que no lleva (`no_cubre`), igual. */
  noCubre: string[]
  masNoCubre: number
  /** Se ha podido leer `exportado.json`. */
  leido: boolean
  /** Dónde está la anterior, si la persona la había tocado y se ha apartado; '' si no se sabe con qué nombre. */
  apartada: string | null
}
export type EstadoExportador = EstadoPrograma<Peticion, Hecho>
export interface QuePuede { formatos: { formato: string; se_puede: boolean; motivo?: string }[]; motivo: string | null }

export interface DatosExportador extends DatosPrograma<Peticion, Hecho> {
  /** Si ese conjunto está en el proyecto abierto. */
  hayConjunto: (conjunto: string) => Promise<boolean>
  /** Enseña ese fichero en el programa de carpetas del sistema. */
  ensenar: (ruta: string) => void
}

const PALABRAS: Palabras = {
  sinModulo: () => tr('exportar.programa.sinModulo'),
  noContesta: () => tr('exportar.programa.noContesta'),
  peticionMala: () => tr('exportar.programa.peticionMala'),
  cambioProyecto: () => tr('resto.sim.cambioProyecto'),
  ocupado: () => tr('exportar.programa.ocupado'),
  sinProyecto: () => tr('resto.sim.sinProyecto'),
  paradoAntes: () => tr('resto.sim.paradoAntes'),
  noLee: () => tr('resto.sim.noLee'),
  sinPorque: () => tr('exportar.programa.sinPorque'),
  cortado: (codigo) => tr('exportar.programa.cortado', { codigo }),
  noSeEntiende: () => tr('exportar.programa.noSeEntiende'),
}

/** Lo que tarde el disco, hasta el plazo; null si no contesta o falla. */
async function delDisco<T>(p: Promise<T>): Promise<T | null> {
  let reloj: NodeJS.Timeout | undefined
  try {
    return await Promise.race([p, new Promise<null>((listo) => { reloj = setTimeout(() => listo(null), PLAZO_DISCO) })])
  } catch {
    return null
  } finally {
    clearTimeout(reloj)
  }
}

/** El `exportado.json` de esa carpeta, por su ruta de verdad. Falla si no está o si un enlace lo lleva fuera de `exportado/`. */
async function ficheroDe(proyecto: string, carpeta: string): Promise<string> {
  const raiz = await realpath(proyecto)
  const fichero = await realpath(join(raiz, carpeta, 'exportado.json'))
  if (!fichero.startsWith(join(raiz, 'exportado') + sep)) throw new Error('exportado/')
  return fichero
}

const textos = (x: unknown[]): string[] => x.flatMap((a) => texto(a, Infinity) ?? []).map((a) => (a.length > MAX_LARGO ? `${a.slice(0, MAX_LARGO)}…` : a))

async function leerExportado(proyecto: string, carpeta: string): Promise<{ avisos: string[]; noCubre: string[] }> {
  const fichero = await ficheroDe(proyecto, carpeta)
  const s = await stat(fichero)
  if (!s.isFile() || s.size > MAX_JSON) throw new Error('exportado.json')
  const x = objeto(JSON.parse(await readFile(fichero, 'utf8')))
  if (x?.formato !== 'talos-exportado/1' || !Array.isArray(x.avisos) || !Array.isArray(x.no_cubre)) throw new Error('exportado.json')
  return { avisos: textos(x.avisos), noCubre: textos(x.no_cubre) }
}

export class Exportador extends ProgramaAparte<Peticion, QuePuede, DatosExportador, Hecho> {
  protected readonly modulo = 'talos_trabajadores.exportar'
  protected readonly palabras = PALABRAS
  protected readonly codigoSinPrograma = 'sin_programa'
  protected readonly registro = { alPreguntar: '[talos] the exporter', alHacer: '[talos] when exporting' }
  // Lo que dice el que exporta se enseña entero.
  protected override readonly largoFallo = 4000
  protected override readonly conCodigo = true
  // No atiende a la señal mientras carga sus bibliotecas; con menos, se le mata sin que recoja lo que tenía a medias.
  protected override readonly esperaAlParar = 5000
  protected override readonly acabaAunqueSePare = true
  private ultimo: QuePuede | null = null
  /** De antes de `que-se-puede`: solo MJCF, y no conoce `--formato`. */
  private deAntes = false

  protected leerQuePuede(lineas: Record<string, unknown>[]): QuePuede | null {
    this.deAntes = lineas.some((x) => objeto(x.fallo)?.codigo === 'peticion_mala')
    if (this.deAntes) return { formatos: [{ formato: 'mjcf', se_puede: true }], motivo: null }
    const formatos: QuePuede['formatos'] = []
    for (const f of (lineas.find((x) => Array.isArray(x.formatos))?.formatos as unknown[] | undefined) ?? []) {
      const o = objeto(f)
      const motivo = texto(o?.motivo)
      if (typeof o?.formato === 'string' && FORMATOS.includes(o.formato)) formatos.push({ formato: o.formato, se_puede: o.se_puede === true, ...(motivo ? { motivo } : {}) })
    }
    return formatos.length > 0 ? { formatos, motivo: null } : null
  }

  protected conNada(motivo: string): QuePuede {
    return { formatos: [], motivo }
  }

  /** Si algo no se puede, la siguiente vuelve a preguntar: puede que ya se haya puesto lo que faltaba. */
  protected vale(q: QuePuede): boolean {
    this.ultimo = q
    return q.formatos.length === FORMATOS.length && q.formatos.every((f) => f.se_puede)
  }

  exportar(x: unknown, turno: unknown = this.turno): Promise<Contesta> {
    const o = objeto(x)
    const bien = o && typeof o.conjunto === 'string' && typeof o.formato === 'string' && FORMATOS.includes(o.formato) && typeof o.cargas === 'boolean'
    return this.empezar(bien ? { conjunto: o.conjunto as string, formato: o.formato as string, cargas: o.cargas as boolean } : null, turno)
  }

  protected async impide(p: Peticion): Promise<string | null> {
    if (!(await this.d.hayConjunto(p.conjunto))) return tr('resto.sim.yaNoEsta')
    const q = this.ultimo ?? (await this.quePuede())
    const f = q.formatos.find((y) => y.formato === p.formato)
    return f?.se_puede ? null : (f?.motivo ?? q.motivo ?? tr('exportar.programa.eseNo'))
  }

  protected hacer(p: Peticion, proyecto: string, donde: Sitio, mia: number): void {
    const args = ['hacer', '--proyecto', proyecto, ...opcion('--conjunto', p.conjunto), ...(this.deAntes ? [] : ['--formato', p.formato]), ...(p.cargas ? [] : ['--sin-cargas'])]
    this.correr(this.lanzar(donde, args), p, mia, (dicho) => this.terminar(p, proyecto, mia, dicho))
  }

  private async terminar(p: Peticion, proyecto: string, mia: number, dicho: Record<string, unknown>): Promise<void> {
    if (typeof dicho.id !== 'string' || !CARPETA.test(dicho.id)) {
      this.vuelta++
      return this.poner({ estado: null, fallo: { ...p, texto: this.palabras.noSeEntiende() } })
    }
    const carpeta = `exportado/${dicho.id}`
    const x = await delDisco(leerExportado(proyecto, carpeta))
    if (this.vuelta !== mia) return
    this.vuelta++
    const { apartada } = dicho
    this.poner({
      estado: null, fallo: null, hecho: {
        ...p, carpeta, avisos: (x?.avisos ?? []).slice(0, MAX_LINEAS), mas: Math.max(0, (x?.avisos.length ?? 0) - MAX_LINEAS),
        noCubre: (x?.noCubre ?? []).slice(0, MAX_LINEAS), masNoCubre: Math.max(0, (x?.noCubre.length ?? 0) - MAX_LINEAS), leido: x !== null,
        apartada: apartada === undefined || apartada === null ? null : typeof apartada === 'string' && CARPETA.test(apartada) ? `exportado/${apartada}` : '',
      },
    })
  }

  /** Enseña la carpeta de lo último exportado. La página no dice cuál: la ruta sale de lo que contestó el programa. */
  async ensenar(): Promise<Contesta> {
    const h = this.e.hecho
    const proyecto = this.d.proyecto()
    const fichero = h && proyecto ? await delDisco(ficheroDe(proyecto, h.carpeta)) : null
    if (!fichero || this.e.hecho !== h) return no('no_esta', tr('exportar.programa.noEsta'))
    this.d.ensenar(fichero)
    return { ok: true }
  }
}
