// Qué se dibuja de un conjunto servido: piezas con malla, componentes con las formas de su ficha y tornillos.
// Lo que no se puede dibujar va a la lista «Sin dibujar» con su motivo (sin malla, malla vacía, colocación no
// válida, identificador repetido…); nada se inventa y lo demás del conjunto se dibuja igual.

import type { ConjuntoServido } from '../api/tipos.ts'
import type { Vec3 } from '../dominio/colocacion.ts'
import { cilindroDeTornillo, formasDeFicha, type Primitiva } from '../dominio/formas.ts'
import type { MallaLeida } from '../dominio/stl.ts'
import type { EntradaVisor, TipoCuerpo } from './visor.ts'
import { lista as enLista, miles, t } from '../idioma/idioma.ts'

export interface ElementoLista {
  id: string
  tipo: TipoCuerpo
  nombre: string
  /** Lo primero que se lee a la derecha de la fila («12 triángulos», «M3x10»). */
  meta: string
  detalle: string
}

export interface SinDibujo {
  /** Para la lista: el id, o «pieza 4» si no tiene. */
  nombre: string
  tipo: TipoCuerpo
  motivo: string
}

export interface Dibujable {
  entrada: EntradaVisor
  lista: ElementoLista[]
  sinDibujo: SinDibujo[]
  /** Avisos de formas de ficha descartadas, por componente. */
  notas: string[]
}


/**
 * Más allá de 100 m del origen del conjunto un cuerpo no es de un diseño de TALOS: o el dato está mal, o al
 * encuadrarlo todo lo demás quedaría en menos de un píxel (y con números enormes, la imagen se queda en blanco). Se
 * lista como «fuera de escala» y lo demás se dibuja (N-6).
 */
export const LIMITE_ESCENA_MM = 100_000
const fueraDeEscala = (): string => t('entrada.fueraDeEscala')
const maxAbs = (v: readonly number[]): number => v.reduce((m, x) => Math.max(m, Math.abs(x)), 0)
/** Hasta dónde llega un cuerpo en el conjunto: su traslado más √3 veces su coordenada más lejana (el giro no estira). */
const alcanceColocado = (posicion: Vec3, alcancePropio: number): number => maxAbs(posicion) + Math.sqrt(3) * alcancePropio
const fuera = (alcance: number): boolean => !(alcance <= LIMITE_ESCENA_MM)

function alcanceDePrimitiva(p: Primitiva): number {
  if (p.tipo === 'caja') return Math.max(maxAbs(p.min), maxAbs(p.max))
  return maxAbs(p.base) + p.largo + p.radio
}

export function construirDibujable(c: ConjuntoServido, mallas: Map<string, MallaLeida>, erroresMalla: Map<number, string>): Dibujable {
  const entrada: EntradaVisor = { clave: c.id, gravedad: c.conjunto.gravedad, piezas: [], componentes: [], tornillos: [] }
  const lista: ElementoLista[] = []
  const sinDibujo: SinDibujo[] = []
  const notas: string[] = []
  const usados = new Set<string>()
  /** Un id que se puede usar como cuerpo del visor (de texto y sin repetir), o el motivo de no dibujarlo. */
  const reservar = (id: string | null): string | null => {
    if (id === null) return t('entrada.sinId')
    if (usados.has(id)) return t('entrada.idRepetido', { id })
    usados.add(id)
    return null
  }

  c.piezas.forEach((p, i) => {
    const nombre = p.id ?? t('entrada.pieza', { i: i + 1 })
    const no = (motivo: string) => sinDibujo.push({ nombre, tipo: 'pieza', motivo })
    // La pieza del fichero del conjunto que le corresponde: misma posición (el servidor sigue su orden) y mismo id.
    const enFichero = c.conjunto.piezas[p.indice]
    const decl = enFichero && enFichero.id === p.id ? enFichero : c.conjunto.piezas.find((x) => x.id !== null && x.id === p.id)
    const malla = p.malla
    if (!malla.disponible) return void no(malla.texto)
    const error = erroresMalla.get(p.indice)
    if (error) return void no(error)
    const m = mallas.get(malla.id)
    if (!m) return void no(t('entrada.mallaNoLlego'))
    if (!decl) return void no(t('entrada.noLaDeclara'))
    if (!decl.colocacion) return void no(t('colocacion.noValida', { motivo: decl.motivoColocacion ?? t('colocacion.noSeSabe') }))
    if (fuera(alcanceColocado(decl.colocacion.posicion_mm, m.alcance))) return void no(fueraDeEscala())
    const motivoId = reservar(p.id)
    if (motivoId) return void no(motivoId)
    entrada.piezas.push({ id: p.id!, malla: m, colocacion: decl.colocacion })
    const origen = malla.origen === 'medir' ? t('entrada.origen.medir') : malla.origen === 'solido_stl' ? t('entrada.origen.stl') : t('entrada.origen.otro', { origen: malla.origen })
    lista.push({ id: p.id!, tipo: 'pieza', nombre: p.id!, meta: t('entrada.triangulos', { n: miles(m.triangulos) }), detalle: `${t('entrada.triangulos', { n: miles(m.triangulos) })} · ${origen}` })
  })

  c.conjunto.componentes.forEach((comp, i) => {
    const nombre = comp.id ?? t('entrada.comprado', { i: i + 1 })
    const no = (motivo: string) => sinDibujo.push({ nombre, tipo: 'componente', motivo })
    const fs = comp.ficha !== null ? c.fichas.get(comp.ficha) : undefined
    if (!fs) return void no(comp.ficha === null ? t('entrada.sinFicha') : t('entrada.fichaNoLlego'))
    if ('error' in fs) return void no(t('entrada.ficha', { texto: fs.error.texto }))
    if (!comp.colocacion) return void no(t('colocacion.noValida', { motivo: comp.motivoColocacion ?? t('colocacion.noSeSabe') }))
    const f = formasDeFicha(fs.ficha)
    if (f.primitivas.length === 0) return void no(f.descartadas.join(' '))
    if (fuera(alcanceColocado(comp.colocacion.posicion_mm, Math.max(...f.primitivas.map(alcanceDePrimitiva))))) return void no(fueraDeEscala())
    const motivoId = reservar(comp.id)
    if (motivoId) return void no(motivoId)
    for (const d of f.descartadas) notas.push(`${comp.id}: ${d}`)
    entrada.componentes.push({ id: comp.id!, colocacion: comp.colocacion, primitivas: f.primitivas })
    const ficha = fs.ficha as { nombre?: unknown } | null
    const nombreFicha = ficha && typeof ficha === 'object' && typeof ficha.nombre === 'string' ? ficha.nombre : comp.ficha!
    lista.push({ id: comp.id!, tipo: 'componente', nombre: comp.id!, meta: '', detalle: nombreFicha })
  })

  c.conjunto.uniones.forEach((u, i) => {
    const nombre = u.id ?? t('entrada.union', { i: i + 1 })
    const no = (motivo: string) => sinDibujo.push({ nombre, tipo: 'tornillo', motivo })
    if (u.tipo !== 'tornillo') return void no(t('entrada.tipoUnion', { tipo: u.tipo ?? t('entrada.sinTipo') }))
    const r = cilindroDeTornillo({ posicion_mm: u.posicion_mm, eje: u.eje, tornillo: { designacion: u.designacion } })
    if ('motivo' in r) return void no(t('entrada.tornilloCon', { motivo: r.motivo }))
    if (fuera(alcanceDePrimitiva(r.primitiva))) return void no(fueraDeEscala())
    const motivoId = reservar(u.id)
    if (motivoId) return void no(motivoId)
    entrada.tornillos.push({ id: u.id!, primitiva: r.primitiva })
    const une = u.une ? enLista(u.une) : t('entrada.noDiceQueUne')
    lista.push({ id: u.id!, tipo: 'tornillo', nombre: u.id!, meta: u.designacion ?? '', detalle: t('entrada.une', { designacion: u.designacion ?? '', une }) })
  })
  return { entrada, lista, sinDibujo, notas }
}
