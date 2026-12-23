// Casar las pruebas (§4.4 del contrato) con lo que se está mirando: el conjunto entero o una pieza.
// La página no decide qué recibo es de qué: eso lo dice el servidor en `sobre`. Aquí se agrupa por (prueba, sobre
// qué) y se elige qué resultado va en la fila, sin esconder ninguno (los demás van plegados, §7.9).
//
// Regla para elegir el principal de cada grupo (encargo U2p-arreglos §B):
// 1. Candidatos: los resultados al día. El principal es el más reciente que esté publicado (cotejo `publicado`).
//    Uno sin contrastar (`distinto`, `sin_trabajo`, `sin_estado`, desconocido) nunca va delante de uno publicado
//    y al día.
// 2. Si hay uno al día más nuevo sin contrastar, la fila lo dice.
// 3. Si no hay ninguno al día y publicado: el más reciente al día (con su aviso de cotejo, nunca en verde). Si no hay
//    ninguno al día: el más reciente caducado, como caducado.
// «Más reciente» por `generado` (ISO 8601 con zona); `generado` nulo o ilegible cuenta como el más antiguo; a igual
// fecha, el que va antes en el orden del servidor.
// 4. «Al día» es al día de verdad: el servicio lo dice y sus entradas lo confirman (`alDiaConfirmado`).
// 5. Si hay más de un resultado al día y publicado y no dicen lo mismo, el grupo lo apunta en `noCoinciden` (todos
//    ellos, sin mirar cuál es más nuevo) y ninguna fila del grupo va en verde (N-7).
// Lo que `faltan` (§8.4) dice de un grupo que ya tiene fila no se repite: la fila ya dice si está caducada o sin
// contrastar (N-8).

import type { Falta, ReciboResumen, Sobre } from '../api/tipos.ts'
import { alDiaConfirmado, estadoDeFila } from './veredictos.ts'

export interface Grupo {
  clave: string
  orden: string | null
  sobre: Sobre
  /** El que se enseña en la fila (regla de arriba). */
  principal: ReciboResumen
  /** Uno al día, más nuevo que el principal y sin contrastar con el original (o null). */
  masNuevoSinContrastar: ReciboResumen | null
  /** Todos los demás de la misma prueba sobre lo mismo, del más reciente al más antiguo. */
  mas: ReciboResumen[]
  /** Los publicados y al día del grupo, si son más de uno y no dicen lo mismo; si no, vacío. */
  noCoinciden: ReciboResumen[]
}

export function claveDeSobre(s: Sobre): string {
  return s.tipo === 'pieza' ? `pieza:${s.pieza}` : 'conjunto'
}

/** Milisegundos de `generado`, o −∞ si falta o no se sabe leer (cuenta como el más antiguo). */
export function instante(generado: string | null): number {
  if (generado === null || !/^\d{4}-\d{2}-\d{2}T/.test(generado)) return -Infinity
  const t = Date.parse(generado)
  return Number.isFinite(t) ? t : -Infinity
}

/** Del más reciente al más antiguo; a igual fecha, en el orden en que vinieron (orden estable). */
export function porFecha(lista: ReciboResumen[]): ReciboResumen[] {
  return lista.map((r, i) => ({ r, i, t: instante(r.generado) })).sort((a, b) => (b.t === a.t ? a.i - b.i : b.t > a.t ? 1 : -1)).map((x) => x.r)
}

export function elegirPrincipal(lista: ReciboResumen[]): { principal: ReciboResumen; masNuevoSinContrastar: ReciboResumen | null } {
  if (lista.length === 0) throw new Error('grupo vacío')
  const ordenados = porFecha(lista)
  const alDia = ordenados.filter(alDiaConfirmado)
  const publicado = alDia.find((r) => r.cotejo === 'publicado')
  if (publicado) {
    const t = instante(publicado.generado)
    const masNuevo = alDia.find((r) => r.cotejo !== 'publicado' && instante(r.generado) > t) ?? null
    return { principal: publicado, masNuevoSinContrastar: masNuevo }
  }
  if (alDia.length > 0) return { principal: alDia[0]!, masNuevoSinContrastar: null }
  // Ninguno al día de verdad: va delante el más reciente que el servicio da por al día (si lo hay, sale «sin
  // confirmar» con su nota), y si no, el más reciente caducado.
  return { principal: ordenados.find((r) => r.al_dia === true) ?? ordenados[0]!, masNuevoSinContrastar: null }
}

/** Los publicados y al día de un grupo si no dicen todos lo mismo (N-7); si coinciden o hay uno solo, vacío. */
export function queNoCoinciden(lista: ReciboResumen[]): ReciboResumen[] {
  const publicados = porFecha(lista).filter((r) => alDiaConfirmado(r) && r.cotejo === 'publicado')
  return new Set(publicados.map((r) => r.veredicto)).size > 1 ? publicados : []
}

/** Agrupa por (prueba, sobre qué) conservando el orden del servidor entre grupos. */
export function agrupar(recibos: ReciboResumen[]): Grupo[] {
  const porClave = new Map<string, ReciboResumen[]>()
  for (const r of recibos) {
    const k = `${r.orden ?? '\u0000sin orden'}|${claveDeSobre(r.sobre)}`
    const l = porClave.get(k)
    if (l) l.push(r)
    else porClave.set(k, [r])
  }
  const grupos: Grupo[] = []
  for (const [clave, lista] of porClave) {
    const { principal, masNuevoSinContrastar } = elegirPrincipal(lista)
    grupos.push({
      clave, orden: principal.orden, sobre: principal.sobre, principal, masNuevoSinContrastar,
      mas: porFecha(lista.filter((r) => r !== principal)), noCoinciden: queNoCoinciden(lista),
    })
  }
  return grupos
}

/** Los resultados plegados de una sección (§7.9): todos los que no son principales, del más reciente al más antiguo. */
export function anteriores(grupos: Grupo[]): ReciboResumen[] {
  return porFecha(grupos.flatMap((g) => g.mas))
}

export interface PruebasDelConjunto {
  conjunto: Grupo[]
  piezas: Grupo[]
  faltanConjunto: Falta[]
  faltanPiezas: Falta[]
}

/** Lo de `faltan` que no tiene ya una fila (ningún resultado de esa prueba sobre lo mismo), sin repetir (N-8). */
export function faltanSinFila(faltan: Falta[], recibos: ReciboResumen[]): Falta[] {
  const vistos = new Set(recibos.map((r) => `${r.orden ?? ''}|${claveDeSobre(r.sobre)}`))
  const salida: Falta[] = []
  for (const f of faltan) {
    const k = `${f.orden}|${claveDeSobre(f.sobre)}`
    if (vistos.has(k)) continue
    vistos.add(k)
    salida.push(f)
  }
  return salida
}

export function pruebasDelConjunto(recibos: ReciboResumen[], faltan: Falta[]): PruebasDelConjunto {
  const grupos = agrupar(recibos)
  const f = faltanSinFila(faltan, recibos)
  return {
    conjunto: grupos.filter((g) => g.sobre.tipo === 'conjunto'),
    piezas: grupos.filter((g) => g.sobre.tipo === 'pieza'),
    faltanConjunto: f.filter((x) => x.sobre.tipo === 'conjunto'),
    faltanPiezas: f.filter((x) => x.sobre.tipo === 'pieza'),
  }
}

export interface PruebasDeUnaPieza {
  /** Las que son de esta pieza (`sobre.pieza`). */
  dePieza: Grupo[]
  /** Las del conjunto en las que entra: tienen entre sus entradas el sólido de la pieza. */
  delConjunto: Grupo[]
  /** Las del conjunto que no la nombran en sus entradas (se dicen aparte, no se mezclan). */
  conjuntoSinElla: Grupo[]
  faltanPieza: Falta[]
  faltanConjunto: Falta[]
}

const PAPELES_DE_SOLIDO = new Set(['solido', 'pieza'])

/** ¿Este resultado del conjunto usó el sólido de la pieza como entrada? */
export function entraLaPieza(r: ReciboResumen, rutaSolido: string): boolean {
  return r.entradas.some((e) => e.papel !== null && PAPELES_DE_SOLIDO.has(e.papel) && e.ruta === rutaSolido)
}

export function pruebasDeUnaPieza(recibos: ReciboResumen[], faltan: Falta[], pieza: string, rutaSolido: string): PruebasDeUnaPieza {
  const deLaPieza = recibos.filter((r) => r.sobre.tipo === 'pieza' && r.sobre.pieza === pieza)
  const delConjunto = recibos.filter((r) => r.sobre.tipo === 'conjunto')
  const conElla = delConjunto.filter((r) => entraLaPieza(r, rutaSolido))
  const sinElla = delConjunto.filter((r) => !entraLaPieza(r, rutaSolido))
  const f = faltanSinFila(faltan, recibos)
  return {
    dePieza: agrupar(deLaPieza),
    delConjunto: agrupar(conElla),
    conjuntoSinElla: agrupar(sinElla),
    faltanPieza: f.filter((x) => x.sobre.tipo === 'pieza' && x.sobre.pieza === pieza),
    faltanConjunto: f.filter((x) => x.sobre.tipo === 'conjunto'),
  }
}

/**
 * Recuento de las filas principales para la cabecera, con la misma regla que la fila: «bien» solo lo que se enseña
 * en verde; un «falla» al día que es principal cuenta como falla; lo caducado cuenta aparte. Un Map por categoría.
 */
export function recuento(grupos: Grupo[], viejo = false): Map<string, number> {
  const r = new Map<string, number>()
  for (const g of grupos) {
    const c = estadoDeFila(g.principal, viejo, { noCoinciden: g.noCoinciden.length }).categoria
    r.set(c, (r.get(c) ?? 0) + 1)
  }
  return r
}
