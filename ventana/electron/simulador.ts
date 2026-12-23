// Genera simulaciones: arranca el programa aparte del contrato generar-simulacion-v1 (`python -m
// talos_trabajadores.generar`), una cada vez, lee por dónde va y lo para entero (con lo que él haya lanzado) al pedirlo, al
// cambiar de proyecto y al cerrar. La página solo manda el tipo y los ids; aquí se comprueban contra el proyecto abierto
// y la ruta la pone este proceso. Lanzarlo, seguirlo y pararlo es lo común de `programa-aparte.ts`. Sin Electron en la
// parte que decide (`Generador`): se prueba con `node --test`.

import { objeto, opcion, ProgramaAparte, texto, type Contesta, type DatosPrograma, type EstadoPrograma, type Lanzable, type Palabras, type Sitio } from './programa-aparte.ts'
import { t as tr } from '../src/idioma/idioma.ts'

export { buscarTrabajadores as buscarGenerador } from './programa-aparte.ts'

const TIPOS = ['elementos_finitos', 'fluidos', 'calor', 'movimiento', 'vibracion']

export interface Peticion { tipo: string; conjunto: string; pieza: string | null }
export type EstadoGenerador = EstadoPrograma<Peticion>
export interface QuePuede { tipos: { tipo: string; se_puede: boolean; /** Aún no existe en ningún equipo (no es que aquí falte algo). */ todavia?: true; motivo?: string }[]; motivo: string | null }
export interface DatosGenerador extends DatosPrograma<Peticion> {
  /** Los ids de las piezas de ese conjunto del proyecto abierto, o null si no hay tal conjunto. */
  piezas: (conjunto: string) => Promise<string[] | null>
  /**
   * El programa que pone al día las pruebas de las que sale esa simulación (`cadena-proceso.ts`), o null si no toca. Habla
   * como el generador y corre antes que él.
   */
  previas?: (p: Peticion, proyecto: string) => Lanzable | null
}

const PALABRAS: Palabras = {
  sinModulo: () => tr('resto.sim.sinGenerador'),
  noContesta: () => tr('resto.sim.noContesta'),
  peticionMala: () => tr('resto.sim.peticionMala'),
  cambioProyecto: () => tr('resto.sim.cambioProyecto'),
  ocupado: () => tr('resto.sim.ocupado'),
  sinProyecto: () => tr('resto.sim.sinProyecto'),
  paradoAntes: () => tr('resto.sim.paradoAntes'),
  noLee: () => tr('resto.sim.noLee'),
  sinPorque: () => tr('resto.sim.noCalcula'),
  cortado: (codigo) => tr('resto.sim.cortado', { codigo }),
  noSeEntiende: () => tr('resto.sim.noSeEntiende'),
}

export class Generador extends ProgramaAparte<Peticion, QuePuede, DatosGenerador> {
  protected readonly modulo = 'talos_trabajadores.generar'
  protected readonly palabras = PALABRAS
  protected readonly codigoSinPrograma = 'sin_generador'
  protected readonly registro = { alPreguntar: '[talos] el generador de simulaciones', alHacer: '[talos] al generar una simulación' }

  protected leerQuePuede(lineas: Record<string, unknown>[]): QuePuede | null {
    const tipos: QuePuede['tipos'] = []
    for (const t of (lineas.find((x) => Array.isArray(x.tipos))?.tipos as unknown[] | undefined) ?? []) {
      const o = objeto(t)
      const tipo = texto(o?.tipo, 60)
      const motivo = texto(o?.motivo)
      if (o && tipo) tipos.push({ tipo, se_puede: o.se_puede === true, ...(o.todavia === true ? { todavia: true as const } : {}), ...(motivo ? { motivo } : {}) })
    }
    return tipos.length > 0 ? { tipos, motivo: null } : null
  }

  protected conNada(motivo: string): QuePuede {
    return { tipos: [], motivo }
  }

  protected vale(q: QuePuede): boolean {
    return q.tipos.length > 0
  }

  generar(x: unknown, turno: unknown = this.turno): Promise<Contesta> {
    const o = objeto(x)
    const bien = o && typeof o.tipo === 'string' && TIPOS.includes(o.tipo) && typeof o.conjunto === 'string' && (o.pieza === null || typeof o.pieza === 'string')
    return this.empezar(bien ? { tipo: o.tipo as string, conjunto: o.conjunto as string, pieza: o.pieza as string | null } : null, turno)
  }

  protected async impide(p: Peticion): Promise<string | null> {
    const piezas = await this.d.piezas(p.conjunto)
    return piezas === null || (p.pieza !== null && !piezas.includes(p.pieza)) ? tr('resto.sim.yaNoEsta') : null
  }

  protected hacer(p: Peticion, proyecto: string, donde: Sitio, mia: number): void {
    const hacer = () => this.correr(
      this.lanzar(donde, ['hacer', '--tipo', p.tipo, '--proyecto', proyecto, ...opcion('--conjunto', p.conjunto), ...(p.pieza === null ? [] : opcion('--pieza', p.pieza))]), p, mia,
    )
    const previas = this.d.previas?.(p, proyecto)
    if (previas) this.correr(this.arrancar(previas, proyecto), p, mia, hacer)
    else hacer()
  }
}
