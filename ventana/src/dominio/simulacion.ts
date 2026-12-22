// Simulaciones ya hechas (contrato §9): cómo se dice su tipo, cómo se pasa un valor a color (la misma escala que las
// imágenes de la demostración) y cómo se leen sus ficheros de datos antes de dibujar nada. Lo que no cuadra (tamaño,
// un índice de triángulo fuera de rango, un valor que no es finito) para todo con `ErrorSimulacion` y su motivo: una
// simulación se enseña entera o no se enseña.

import type { CampoSimulacion, CargaAplicada, Simulacion } from '../api/tipos.ts'
import { numeroLlano } from './veredictos.ts'
import { TURBO_SRGB } from './turbo.ts'
import { lista, miles, t, type ClaveSimple } from '../idioma/idioma.ts'

export class ErrorSimulacion extends Error {}

const TIPOS = new Map<string, ClaveSimple>([
  ['elementos_finitos', 'sim.tipo.elementos_finitos'],
  ['fluidos', 'sim.tipo.fluidos'],
  ['calor', 'sim.tipo.calor'],
  ['movimiento', 'sim.tipo.movimiento'],
  ['vibracion', 'sim.tipo.vibracion'],
])

/** Qué dirá cada una, en una frase, para las que TALOS aún no calcula (clave del diccionario). */
const QUE_DIRA = new Map<string, ClaveSimple>([
  ['fluidos', 'hara.sim.fluidos'],
  ['calor', 'hara.sim.calor'],
  ['movimiento', 'hara.sim.movimiento'],
  ['vibracion', 'hara.sim.vibracion'],
])
export const queDira = (tipo: string): ClaveSimple => QUE_DIRA.get(tipo) ?? 'hara.sim.otra'

/** «Tensiones», «Fluidos», «Calor»…; otro tipo, tal cual. */
export function nombreDeTipo(tipo: string): string {
  const k = TIPOS.get(tipo)
  return k ? t(k) : tipo
}

const COLORES = TURBO_SRGB.length / 3

/** El color de la tabla en que cae `v` con la escala de `min` a `alto`: ⌊t·256⌋, recortado a 0…255. */
export function indiceDeEscala(v: number, min: number, alto: number): number {
  let ancho = alto - min
  let t = ancho > 0 ? (v - min) / ancho : 0
  if (ancho === Infinity) {
    // Con extremos enormes (±1e308) la resta se sale a infinito: a medias.
    ancho = alto / 2 - min / 2
    t = (v / 2 - min / 2) / ancho
  }
  if (!(t > 0)) return 0
  return Math.min(COLORES - 1, Math.floor(t * COLORES))
}

/** El color sRGB (0 a 1) de `v` con la escala de `min` a `alto`. */
export function colorDeEscala(v: number, min: number, alto: number): [number, number, number] {
  const i = indiceDeEscala(v, min, alto) * 3
  return [TURBO_SRGB[i]!, TURBO_SRGB[i + 1]!, TURBO_SRGB[i + 2]!]
}

export interface Escala {
  min: number
  /** Donde acaba la escala de colores: el tope si quien simuló lo propone, si no el máximo. */
  alto: number
  tope: number | null
  max: number
}

export function escalaDeCampo(c: Pick<CampoSimulacion, 'min' | 'max' | 'tope_escala'>): Escala {
  return { min: c.min, alto: c.tope_escala ?? c.max, tope: c.tope_escala, max: c.max }
}

/** Mínimo y máximo de los valores que se pintan (el módulo con 3 componentes), medidos en los datos bajados. */
export interface Medido {
  min: number
  max: number
}

export interface EscalaCotejada extends Escala {
  /** Lo declarado que no cuadra con los datos, en llano («máximo: declarado 1; en los datos 9,8»). */
  avisos: string[]
}

/** ¿Es lo mismo, salvo el redondeo de guardar en float32? (tolerancia relativa a la mayor magnitud en juego). */
function cuadra(declarado: number, medido: number, magnitud: number): boolean {
  return Math.abs(declarado - medido) <= 2e-6 * Math.max(Math.abs(declarado), Math.abs(medido), magnitud)
}

/**
 * La escala de un campo cotejada con sus datos (contrato §9.8, corrige §9.2): `min` y `max` de quien simuló son lo que
 * declara; si no cuadran con lo medido, manda lo medido y se dice. El tope se respeta mientras deje escala.
 */
export function escalaCotejada(c: Pick<CampoSimulacion, 'min' | 'max' | 'tope_escala'>, medido: Medido): EscalaCotejada {
  const avisos: string[] = []
  const magnitud = Math.max(Math.abs(medido.min), Math.abs(medido.max))
  if (!cuadra(c.min, medido.min, magnitud)) avisos.push(t('sim.aviso.minimo', { declarado: cifras(c.min), medido: cifras(medido.min) }))
  if (!cuadra(c.max, medido.max, magnitud)) avisos.push(t('sim.aviso.maximo', { declarado: cifras(c.max), medido: cifras(medido.max) }))
  let tope = c.tope_escala
  if (tope !== null && !(tope > medido.min)) {
    avisos.push(t('sim.aviso.tope', { tope: cifras(tope), min: cifras(medido.min), max: cifras(medido.max) }))
    tope = null
  }
  return { min: medido.min, alto: tope ?? medido.max, tope, max: medido.max, avisos }
}

const SUPERINDICE = new Map([...'0123456789-'].map((c, i) => [c, '⁰¹²³⁴⁵⁶⁷⁸⁹⁻'[i]!]))

/**
 * Tres cifras significativas con la coma decimal del idioma y sin ceros de más; en llano de 10⁻¹² a 10¹⁵, y fuera de ahí
 * como «2,09 × 10²¹» (en inglés, «2.09 × 10²¹»; nunca «e» ni «NaN»).
 */
export function cifras(x: number, n = 3): string {
  if (!Number.isFinite(x)) return t('sim.noEsNumero')
  if (x === 0) return '0'
  const a = Math.abs(x)
  if (a < 1e-12 || a >= 1e15) {
    const [m, e] = x.toPrecision(n).split('e')
    const mantisa = numeroLlano(Number(m), n)
    return `${mantisa} × 10${[...String(Number(e))].map((c) => SUPERINDICE.get(c) ?? c).join('')}`
  }
  const dec = Math.max(0, n - 1 - Math.floor(Math.log10(a)))
  // Sin decimales, `numeroLlano` quitaría los ceros de las unidades (14900 → 149).
  if (dec === 0) return String(Math.round(x))
  return numeroLlano(x, Math.min(dec, 15))
}

/** Lo que se lee bajo la escala: «tope 3,5 · máximo real 9,84 MPa», o «de 0 a 0,0105 mm». */
export function textoDeEscala(e: Escala, unidad: string): string {
  const u = unidad ? ` ${unidad}` : ''
  return e.tope !== null ? t('sim.escala.tope', { tope: cifras(e.tope), max: cifras(e.max), u }) : t('sim.escala.rango', { min: cifras(e.min), max: cifras(e.max), u })
}

/** `n` marcas repartidas del mínimo al alto de la escala (una sola si no tiene anchura). */
export function marcasDeEscala(min: number, alto: number, n = 6): number[] {
  if (!(alto > min)) return [min]
  const ancho = alto - min
  if (Number.isFinite(ancho)) return Array.from({ length: n }, (_, i) => min + (ancho * i) / (n - 1))
  // Con extremos enormes (±1e308) la resta se sale a infinito: a medias.
  return Array.from({ length: n }, (_, i) => 2 * (min / 2 + (alto / 2 - min / 2) * (i / (n - 1))))
}

/** El color de la tabla de cada vértice; con la fuerza reescalada (F1), de cada valor × `k` con la misma escala. */
export function indicesDeColor(valores: Float32Array, e: Escala, k = 1): Uint8Array {
  const salida = new Uint8Array(valores.length)
  for (let i = 0; i < valores.length; i++) salida[i] = indiceDeEscala(valores[i]! * k, e.min, e.alto)
  return salida
}

function float32(buf: ArrayBuffer, n: number, que: string): Float32Array {
  if (buf.byteLength !== n * 4) {
    throw new ErrorSimulacion(t('sim.err.tamano', { que, bytes: buf.byteLength, deberia: n * 4 }))
  }
  const v = new DataView(buf)
  const salida = new Float32Array(n)
  for (let i = 0; i < n; i++) {
    const x = v.getFloat32(i * 4, true)
    if (!Number.isFinite(x)) throw new ErrorSimulacion(t('sim.err.noFinito', { que, i }))
    salida[i] = x
  }
  return salida
}

/** `n` vértices: n×3 float32 (little-endian), todos finitos. */
export function leerVertices(buf: ArrayBuffer, n: number): Float32Array {
  return float32(buf, n * 3, t('sim.err.vertices'))
}

/** `nTri` triángulos: nTri×3 uint32 (little-endian), cada índice por debajo de `nVert`. */
export function leerTriangulos(buf: ArrayBuffer, nTri: number, nVert: number): Uint32Array {
  if (buf.byteLength !== nTri * 12) {
    throw new ErrorSimulacion(t('sim.err.tamano', { que: t('sim.err.triangulos'), bytes: buf.byteLength, deberia: nTri * 12 }))
  }
  const v = new DataView(buf)
  const salida = new Uint32Array(nTri * 3)
  for (let i = 0; i < nTri * 3; i++) {
    const k = v.getUint32(i * 4, true)
    if (k >= nVert) throw new ErrorSimulacion(t('sim.err.indice', { k, tri: Math.floor(i / 3), n: nVert }))
    salida[i] = k
  }
  return salida
}

/** Un campo: n×componentes float32 finitos. */
export function leerCampo(buf: ArrayBuffer, n: number, componentes: number, nombre: string): Float32Array {
  return float32(buf, n * componentes, t('sim.err.campo', { nombre }))
}

/** El valor que se pinta en cada vértice: el propio con 1 componente, el módulo con 3. */
export function moduloPorVertice(datos: Float32Array, componentes: number): Float32Array {
  if (componentes === 1) return datos
  const n = datos.length / componentes
  const salida = new Float32Array(n)
  for (let i = 0; i < n; i++) salida[i] = Math.hypot(datos[i * 3]!, datos[i * 3 + 1]!, datos[i * 3 + 2]!)
  return salida
}

/** Cada vértice más N veces su desplazamiento. */
export function deformar(posiciones: Float32Array, desplazamientos: Float32Array, n: number): Float32Array {
  const salida = new Float32Array(posiciones.length)
  for (let i = 0; i < posiciones.length; i++) salida[i] = posiciones[i]! + n * desplazamientos[i]!
  return salida
}

/** Dos cifras significativas (140, 5, 0,26), para que la exageración sea un número redondo. */
function redondo(x: number): number {
  const e = Math.floor(Math.log10(x)) - 1
  // Por debajo de 1 se divide entre una potencia exacta (50 · 0,0001 no da 0,005 justo en coma flotante).
  return e < 0 ? Math.round(x * 10 ** -e) / 10 ** -e : Math.round(x / 10 ** e) * 10 ** e
}

/**
 * Cuántas veces se exagera la deformada de serie: la que hace que el desplazamiento mayor sea ~5 % del lado mayor de
 * la caja de la pieza, con dos cifras. Null si nada se mueve.
 */
export function exageracionPorDefecto(posiciones: Float32Array, desplazamientos: Float32Array): number | null {
  const lo = [Infinity, Infinity, Infinity]
  const hi = [-Infinity, -Infinity, -Infinity]
  for (let i = 0; i < posiciones.length; i++) {
    const k = i % 3
    if (posiciones[i]! < lo[k]!) lo[k] = posiciones[i]!
    if (posiciones[i]! > hi[k]!) hi[k] = posiciones[i]!
  }
  const lado = Math.max(hi[0]! - lo[0]!, hi[1]! - lo[1]!, hi[2]! - lo[2]!)
  let umax = 0
  for (let i = 0; i < desplazamientos.length; i += 3) {
    umax = Math.max(umax, Math.hypot(desplazamientos[i]!, desplazamientos[i + 1]!, desplazamientos[i + 2]!))
  }
  if (!(umax > 0) || !(lado > 0)) return null
  return redondo((0.05 * lado) / umax)
}

const FIRMA_PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]
const TOPE_PNG = 16 * 1024 * 1024
/**
 * Lo más grande que esta ventana enseña: 16 384 píxeles de lado y 64 Mpx (256 MiB en RGBA, y otro tanto el lienzo).
 * Chromium deja en blanco, sin avisar, un lienzo de más de 16 384² píxeles (medido: 16 384 × 16 384 se ve y
 * 20 000 × 20 000 sale transparente; revisión E1p, M4); el tope de la ventana es más bajo, por la memoria.
 */
export const TOPE_LADO_IMAGEN = 16_384
export const TOPE_PIXELES_IMAGEN = 8192 * 8192
const IHDR = [0x49, 0x48, 0x44, 0x52]

/**
 * Por qué unos bytes no se enseñan como imagen de una simulación (§9.2: PNG de hasta 16 MiB que quepa en el lienzo), o
 * null. El tamaño en píxeles se lee de la cabecera, antes de descodificar nada.
 */
export function motivoImagenNoValida(buf: ArrayBuffer): string | null {
  const b = new Uint8Array(buf, 0, Math.min(buf.byteLength, 24))
  if (b.length < FIRMA_PNG.length || FIRMA_PNG.some((x, i) => b[i] !== x)) return t('sim.err.noPng')
  if (buf.byteLength > TOPE_PNG) return t('sim.err.grande')
  // Si la cabecera no está, lo dirá quien lo descodifique («no se puede leer como PNG»).
  if (b.length === 24 && IHDR.every((x, i) => b[12 + i] === x)) {
    const v = new DataView(buf)
    const ancho = v.getUint32(16)
    const alto = v.getUint32(20)
    if (ancho === 0 || alto === 0 || ancho > TOPE_LADO_IMAGEN || alto > TOPE_LADO_IMAGEN || ancho * alto > TOPE_PIXELES_IMAGEN) {
      return t('sim.err.imagenGrande', { ancho: miles(ancho), alto: miles(alto), lado: miles(TOPE_LADO_IMAGEN), total: miles(TOPE_PIXELES_IMAGEN) })
    }
  }
  return null
}

/** Cuántos milímetros es una unidad de longitud de §9.8 (`mm`, `m`, `um`/`µm`), o null si no es una de ellas. */
export function aMilimetros(unidad: string): number | null {
  if (unidad === 'mm') return 1
  if (unidad === 'm') return 1000
  if (unidad === 'um' || unidad === 'µm') return 0.001
  return null
}

export interface CampoArmado {
  campo: CampoSimulacion
  /** Tal como llegó: n×componentes. */
  datos: Float32Array
  /** Lo que se pinta: uno por vértice (el módulo si tiene 3 componentes). */
  valores: Float32Array
  /** Mínimo y máximo de `valores`, medidos (la escala se coteja con ellos). */
  medido: Medido
}

export interface SimulacionArmada {
  posiciones: Float32Array
  indices: Uint32Array
  campos: CampoArmado[]
  /**
   * El desplazamiento de la deformada en milímetros (los de la malla): del primer campo de 3 componentes con unidad de
   * longitud; null si no hay.
   */
  desplazamientos: Float32Array | null
  exageracion: number | null
  /** Por qué no se ofrece la deformada cuando hay un campo de 3 componentes que no es una longitud, o null. */
  motivoSinDeformada: string | null
  /** Los apoyos de §9.8: por cada uno, 1 en los vértices que marca y 0 en los demás. */
  apoyos: Uint8Array[]
}

/**
 * Lee y comprueba los ficheros de una simulación con malla (`datos`: lo bajado de §9.4, por huella). Todo o nada:
 * cualquier fichero que falte o no cuadre lanza `ErrorSimulacion` con el motivo.
 */
export function armarSimulacion(s: Simulacion, datos: Map<string, ArrayBuffer>): SimulacionArmada {
  const m = s.malla
  if (!m) throw new ErrorSimulacion(t('sim.err.sinMalla'))
  const de = (id: string, que: string): ArrayBuffer => {
    const b = datos.get(id)
    if (!b) throw new ErrorSimulacion(t('sim.err.noLlego', { que }))
    return b
  }
  const posiciones = leerVertices(de(m.vertices.id, t('sim.err.vertices')), m.n_vertices)
  const indices = leerTriangulos(de(m.triangulos.id, t('sim.err.triangulos')), m.n_triangulos, m.n_vertices)
  const campos = s.campos.map((c) => {
    const d = leerCampo(de(c.datos.id, t('sim.err.campo', { nombre: c.nombre })), m.n_vertices, c.componentes, c.nombre)
    const valores = moduloPorVertice(d, c.componentes)
    let min = Infinity
    let max = -Infinity
    for (const v of valores) {
      if (v < min) min = v
      if (v > max) max = v
    }
    return { campo: c, datos: d, valores, medido: { min, max } }
  })
  // §9.8 (corrige §9.6): la deformada sale de un desplazamiento, un campo de 3 componentes con unidad de longitud, que
  // se pasa a los milímetros de la malla. Uno de 3 componentes en otra unidad (una velocidad) no deforma nada.
  // Con presentación (§9.8), la de su deformada (la puerta ya comprobó que es una longitud de 3 componentes).
  const tres = campos.filter((c) => c.campo.componentes === 3)
  const pedido = s.presentacion?.deformada?.campo
  const desp = (pedido !== undefined ? tres.find((c) => c.campo.id === pedido) : undefined) ?? tres.find((c) => aMilimetros(c.campo.unidad) !== null)
  let desplazamientos: Float32Array | null = null
  if (desp) {
    const k = aMilimetros(desp.campo.unidad)!
    desplazamientos = k === 1 ? desp.datos : desp.datos.map((x) => x * k)
  }
  const motivoSinDeformada = !desp && tres.length > 0
    ? t('sim.err.deformada', { campos: lista(tres.map((c) => t('sim.err.campoEn', { nombre: c.campo.nombre, unidad: c.campo.unidad }))) })
    : null
  const apoyos = leerApoyos(s, datos)
  return {
    posiciones, indices, campos, desplazamientos, motivoSinDeformada, apoyos,
    exageracion: desplazamientos ? exageracionPorDefecto(posiciones, desplazamientos) : null,
  }
}

/**
 * Los apoyos de §9.8 (`datos`: lo bajado, por huella): por cada uno, 1 en los vértices que marca y 0 en los demás.
 * También sueltos, cuando solo cambia su fichero con la simulación abierta. Lanza `ErrorSimulacion` si no cuadran.
 */
export function leerApoyos(s: Simulacion, datos: Map<string, ArrayBuffer>): Uint8Array[] {
  const m = s.malla
  if (!m) throw new ErrorSimulacion(t('sim.err.sinMalla'))
  return s.apoyos.map((a, i) => {
    const bytes = datos.get(a.vertices.id)
    if (!bytes) throw new ErrorSimulacion(t('sim.err.apoyoNoLlego', { i: i + 1, texto: a.texto }))
    const b = new Uint8Array(bytes)
    if (b.length !== m.n_vertices) throw new ErrorSimulacion(t('sim.err.apoyoTamano', { i: i + 1, bytes: b.length, n: m.n_vertices }))
    if (b.some((x) => x > 1)) throw new ErrorSimulacion(t('sim.err.apoyoValores', { i: i + 1 }))
    return b
  })
}

/** El lado mayor de la caja de unos vértices (n×3). */
export function ladoMayor(posiciones: Float32Array): number {
  const lo = [Infinity, Infinity, Infinity]
  const hi = [-Infinity, -Infinity, -Infinity]
  for (let i = 0; i < posiciones.length; i++) {
    const k = i % 3
    if (posiciones[i]! < lo[k]!) lo[k] = posiciones[i]!
    if (posiciones[i]! > hi[k]!) hi[k] = posiciones[i]!
  }
  return Math.max(hi[0]! - lo[0]!, hi[1]! - lo[1]!, hi[2]! - lo[2]!, 0)
}

export interface Flecha {
  /** Donde empieza (lejos del punto) y donde acaba la punta, en el sistema de la malla. */
  cola: [number, number, number]
  punta: [number, number, number]
  direccion: [number, number, number]
  largo: number
}

/**
 * La flecha de una carga (§9.8: «el largo lo pone la ventana»), como la de las imágenes de E0 (render.py:
 * `pv.Arrow(start = punta − 5·f̂, direction = f̂, scale = 4,5)` en una garra de 14,87 mm de lado mayor): largo 0,3 del
 * lado mayor, y la punta a 1/9 de su largo antes del punto, apuntando hacia él en el sentido de la fuerza.
 */
export function flechaDeCarga(punto: [number, number, number], vector: [number, number, number], lado: number): Flecha {
  const n = Math.hypot(...vector)
  const d = vector.map((x) => x / n) as [number, number, number]
  const largo = 0.3 * lado
  const hueco = largo / 9
  return {
    direccion: d, largo,
    punta: [0, 1, 2].map((i) => punto[i]! - d[i]! * hueco) as [number, number, number],
    cola: [0, 1, 2].map((i) => punto[i]! - d[i]! * (hueco + largo)) as [number, number, number],
  }
}

/** El valor que se lee junto a la flecha: el módulo de la fuerza con su unidad («10 N»); reescalada (F1), × `k`. */
export function textoDeCarga(c: CargaAplicada, k = 1): string {
  return `${cifras(Math.hypot(...c.vector) * k)}${c.unidad ? ` ${c.unidad}` : ''}`
}
