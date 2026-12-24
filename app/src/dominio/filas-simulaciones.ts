// El apartado «Simulaciones» de la columna derecha, en reglas: una fila por tipo (siempre las cinco del contrato de
// generar, en su orden) y, en cada una, qué se puede hacer con lo elegido: generar, regenerar, parar, reintentar, abrir
// lo hecho, o nada: porque aún no existe, o porque ahora no se puede (y por qué). Aquí no se pinta ni se pide nada.

import type { Simulacion, Simulaciones } from '../api/tipos.ts'
import { nombreDeTipo } from './simulacion.ts'
import { idioma, t, type ClaveSimple, type Idioma } from '../idioma/idioma.ts'

/** Los tipos del contrato `generar-simulacion-v1`, en el orden en que se enseñan. */
export const TIPOS_EN_ORDEN = ['finite_elements', 'fluids', 'heat', 'motion', 'vibration'] as const
/** Los que se calculan sobre una pieza suelta: con el conjunto elegido se ofrece cada pieza, no el conjunto entero. */
const DE_UNA_PIEZA = new Set<string>(['finite_elements'])

/** Una simulación que se pide: de qué tipo y de qué pieza (null: del conjunto entero). */
export interface Pedido { tipo: string; conjunto: string; pieza: string | null }
export interface EnMarcha extends Pedido { fase: string; hecho: number | null; total: number | null }
export interface FalloAlGenerar extends Pedido { texto: string }

/** Lo que se sabe del generador (src/simulador.ts). */
export interface EstadoSimulador {
  /** Qué tipos puede calcular; null mientras no ha contestado. */
  tipos: Map<string, { sePuede: boolean; /** Aún no existe en ningún equipo. */ todavia?: boolean; motivo: string | null }> | null
  /** Por qué no puede con ninguno (no está, no contesta), o null. */
  motivo: string | null
  enMarcha: EnMarcha | null
  /** Las que esperan a que acabe la de ahora. */
  cola: Pedido[]
  /** Las que no se pudieron hacer, hasta que se vuelvan a pedir. */
  fallos: FalloAlGenerar[]
}

/**
 * Sin generador (la página suelta), con su motivo en el idioma de ahora. El mismo objeto mientras no cambie el idioma:
 * `useSyncExternalStore` lo compara por referencia.
 */
const SIN_GENERADOR = new Map<Idioma, EstadoSimulador>()
export function sinGenerador(): EstadoSimulador {
  const i = idioma()
  let e = SIN_GENERADOR.get(i)
  if (!e) SIN_GENERADOR.set(i, e = { tipos: new Map(), motivo: t('sim.sinGenerador'), enMarcha: null, cola: [], fallos: [] })
  return e
}

export type Accion =
  | { que: 'generar' | 'regenerar'; /** Por qué ahora no se puede pulsar, o null. */ espera: string | null }
  | { que: 'reintentar'; motivo: string; espera: string | null }
  | { que: 'marcha'; fase: string; hecho: number | null; total: number | null; /** Cuántas van detrás. */ esperan: number }
  /** Espera su turno. */
  | { que: 'cola' }
  | { que: 'fecha'; generado: string | null; alDia: boolean | null }
  /** Hecha con la pieza de antes, y regenerarla no toca o no se puede. */
  | { que: 'de_antes'; motivo: string }
  /** Ahora no, y por qué. */
  | { que: 'no_se_puede'; motivo: string }
  /** Aún no existe en ningún equipo: «Coming soon». */
  | { que: 'luego' }
  /** Aún no se sabe (se está leyendo la lista o preguntando al generador). */
  | { que: 'mirando' }

export interface Linea { pieza: string | null; simulacion: Simulacion | null; accion: Accion }
/** Lo que se hace con un tipo entero, plegado: lo que falta, pieza a pieza. `piezas`, a cuáles toca. */
export type AccionDeGrupo =
  | { que: 'generar' | 'regenerar' | 'reintentar'; piezas: (string | null)[]; espera: string | null }
  | { que: 'linea'; linea: Linea }
  | { que: 'nada' }
export interface FilaDeTipo { tipo: string; nombre: string; lineas: Linea[]; grupo: AccionDeGrupo }

export interface DatosDeFilas {
  simulaciones: Simulaciones | null
  /** Por qué no hay lista (sin servicio, sin proyecto, no se pudo leer); null si la hay o se está leyendo. */
  sinLista: string | null
  /** Por qué no se lanza nada ahora aunque haya lista (se perdió la conexión), o null. */
  parado: string | null
  conjunto: string | null
  piezas: string[]
  /** La pieza elegida; null: el conjunto. */
  elegida: string | null
  /** La que se ve en el visor: su línea sale aunque sea de otra pieza. */
  abierta: string | null
  simulador: EstadoSimulador
}

const ocupado = (e: EnMarcha, conjunto: string | null) => e.conjunto === conjunto ? t('sim.ocupado') : t('sim.ocupadoOtro', { conjunto: e.conjunto })

export function filasDeSimulaciones(d: DatosDeFilas): FilaDeTipo[] {
  const lista = d.simulaciones?.simulaciones ?? []
  const otros = [...new Set(lista.map((s) => s.tipo))].filter((t) => !(TIPOS_EN_ORDEN as readonly string[]).includes(t))
  return [...TIPOS_EN_ORDEN, ...otros].map((tipo) => {
    const lineas = lineasDe(tipo, d)
    return { tipo, nombre: nombreDeTipo(tipo), lineas, grupo: accionDeGrupo(lineas) }
  })
}

/**
 * La acción de la fila plegada: la que está en marcha; si no, rehacer las caducadas (y solo esas), hacer las que nunca se
 * hicieron o volver a probar las que fallaron, en ese orden. Con todas hechas, la última (su fecha).
 */
function accionDeGrupo(lineas: Linea[]): AccionDeGrupo {
  const marcha = lineas.find((l) => l.accion.que === 'marcha')
  if (marcha) return { que: 'linea', linea: marcha }
  for (const que of ['regenerar', 'generar', 'reintentar'] as const) {
    const suyas = lineas.filter((l) => l.accion.que === que)
    if (suyas.length > 0) return { que, piezas: [...new Set(suyas.map((l) => l.pieza))], espera: (suyas[0]!.accion as { espera: string | null }).espera }
  }
  if (lineas.some((l) => l.accion.que !== 'fecha')) return { que: 'nada' }
  const ultima = [...lineas].sort((a, b) => Date.parse(b.simulacion?.generado ?? '') - Date.parse(a.simulacion?.generado ?? '') || 0)[0]!
  return { que: 'linea', linea: ultima }
}

function lineasDe(tipo: string, d: DatosDeFilas): Linea[] {
  if (!d.simulaciones) {
    return [{ pieza: d.elegida, simulacion: null, accion: d.sinLista === null ? { que: 'mirando' } : { que: 'no_se_puede', motivo: d.sinLista } }]
  }
  const { tipos, enMarcha, cola } = d.simulador
  const fallos = d.simulador.fallos.filter((f) => f.tipo === tipo && f.conjunto === d.conjunto)
  const puede = tipos?.get(tipo) ?? null
  const sePuede = puede?.sePuede === true
  const motivo = puede?.motivo ?? d.simulador.motivo ?? t('sim.noSabe')
  const espera = d.parado ?? (enMarcha ? ocupado(enMarcha, d.conjunto) : null)
  const es = (x: { tipo: string; conjunto: string; pieza: string | null } | null, pieza: string | null) => x !== null && x.tipo === tipo && x.conjunto === d.conjunto && x.pieza === pieza
  const hechas = d.simulaciones.simulaciones.filter((s) => s.tipo === tipo && (d.elegida === null || s.pieza === d.elegida || s.id === d.abierta))

  const accionSin = (pieza: string | null): Accion => {
    if (es(enMarcha, pieza)) return { que: 'marcha', fase: enMarcha!.fase, hecho: enMarcha!.hecho, total: enMarcha!.total, esperan: cola.length }
    if (cola.some((p) => es(p, pieza))) return { que: 'cola' }
    const fallo = fallos.find((f) => f.pieza === pieza)
    if (fallo) return { que: 'reintentar', motivo: fallo.texto, espera }
    if (sePuede) return { que: 'generar', espera }
    return tipos === null ? { que: 'mirando' } : puede?.todavia ? { que: 'luego' } : { que: 'no_se_puede', motivo }
  }
  const accionCon = (s: Simulacion, primera: boolean): Accion => {
    if (primera && (es(enMarcha, s.pieza) || cola.some((p) => es(p, s.pieza)) || (s.al_dia !== true && fallos.some((f) => f.pieza === s.pieza)))) return accionSin(s.pieza)
    if (s.al_dia !== false) return { que: 'fecha', generado: s.generado, alDia: s.al_dia }
    if (hechas.some((o) => o.pieza === s.pieza && o.al_dia === true)) return { que: 'de_antes', motivo: t('sim.deAntes.otra') }
    if (s.pieza !== null && !d.piezas.includes(s.pieza)) return { que: 'de_antes', motivo: t('sim.deAntes.sinPieza') }
    if (!sePuede) return { que: 'de_antes', motivo: tipos === null ? t('sim.deAntes.mirando') : t('sim.deAntes.todavia', { motivo }) }
    return { que: 'regenerar', espera }
  }

  // Sobre qué se ofrece: la pieza elegida; con el conjunto, cada pieza (tensiones) o el conjunto entero (lo demás).
  let sobre: (string | null)[] = d.elegida !== null ? [d.elegida] : DE_UNA_PIEZA.has(tipo) && d.piezas.length > 0 ? d.piezas : [null]
  // Lo que se genera o falló de otra pieza del mismo tipo también se ve (si no, no habría cómo pararlo).
  for (const x of [enMarcha, ...cola, ...fallos]) if (x && x.tipo === tipo && x.conjunto === d.conjunto && !sobre.includes(x.pieza) && (x === enMarcha || d.elegida === null)) sobre = [...sobre, x.pieza]
  const lineas: Linea[] = []
  const vistas = new Set<Simulacion>()
  for (const pieza of sobre) {
    const suyas = hechas.filter((s) => s.pieza === pieza)
    suyas.forEach((s, i) => {
      vistas.add(s)
      lineas.push({ pieza, simulacion: s, accion: accionCon(s, i === 0) })
    })
    if (suyas.length === 0) lineas.push({ pieza, simulacion: null, accion: accionSin(pieza) })
  }
  for (const s of hechas) if (!vistas.has(s)) lineas.push({ pieza: s.pieza, simulacion: s, accion: accionCon(s, hechas.find((o) => o.pieza === s.pieza) === s) })
  // Lo que aún no se puede no se repite por pieza: si hay algo, solo lo que hay; si no, una línea.
  const utiles = lineas.filter((l) => !['luego', 'no_se_puede', 'mirando'].includes(l.accion.que))
  return utiles.length > 0 ? utiles : [{ ...lineas[0]!, pieza: d.elegida }]
}

// The phases of the generator (`generar/hijo.py`). Any other one, as those of the checks before it, comes in the language of the app.
const PHASES = new Map<string, ClaveSimple>([
  ['', 'sim.empezando'], ['reading', 'sim.fase.leyendo'], ['meshing', 'sim.fase.mallando'], ['solving', 'sim.fase.calculando'],
  ['meshing finer', 'sim.fase.mallandoFino'], ['solving finer', 'sim.fase.calculandoFino'], ['saving', 'sim.fase.guardando'],
])

/** «mallando 2/5»: en qué va, con cuánto lleva si lo dice. */
export function textoDeFase(fase: string, hecho: number | null, total: number | null): string {
  const clave = PHASES.get(fase)
  return `${clave ? t(clave) : fase}${hecho !== null && total !== null ? ` ${hecho}/${total}` : ''}`
}
