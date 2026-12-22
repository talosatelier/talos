// Lectura de un STL binario (contrato §4.6: las mallas se sirven siempre en STL binario).
// Cabecera de 80 bytes, número de triángulos (uint32, little endian) y 50 bytes por triángulo:
// normal (3 float32), tres vértices (9 float32) y 2 bytes de atributo. Tamaño exacto: 84 + 50·n.
// La normal del fichero no se usa: se calcula de los vértices (muchos programas la dejan a cero).

import { t as tr } from '../idioma/idioma.ts'

export class ErrorStl extends Error {
  readonly codigo: 'stl_corto' | 'stl_no_binario' | 'stl_vacio' | 'stl_coordenada_no_finita' | 'stl_sin_superficie'
  constructor(codigo: ErrorStl['codigo'], texto: string) {
    super(texto)
    this.codigo = codigo
  }
}

export interface MallaLeida {
  triangulos: number
  /** 9 números por triángulo: los tres vértices seguidos. */
  posiciones: Float32Array
  /** 9 números por triángulo: la normal de la cara repetida en sus tres vértices. */
  normales: Float32Array
  /** La coordenada más lejos del origen, en valor absoluto (para saber si la pieza cabe en una escena razonable). */
  alcance: number
}

/** Cuántos triángulos dice la cabecera, o un error si el tamaño no es el de un STL binario. */
export function triangulosDeCabecera(datos: ArrayBuffer | ArrayBufferView): number {
  const vista = aVista(datos)
  if (vista.byteLength < 84) {
    throw new ErrorStl('stl_corto', tr('stl.corto', { bytes: vista.byteLength }))
  }
  const n = vista.getUint32(80, true)
  if (84 + 50 * n !== vista.byteLength) {
    throw new ErrorStl(
      'stl_no_binario',
      tr('stl.noBinario', { n, bytes: 84 + 50 * n, tiene: vista.byteLength }),
    )
  }
  return n
}

function aVista(datos: ArrayBuffer | ArrayBufferView): DataView {
  if (datos instanceof ArrayBuffer) return new DataView(datos)
  return new DataView(datos.buffer, datos.byteOffset, datos.byteLength)
}

export function leerStlBinario(datos: ArrayBuffer | ArrayBufferView): MallaLeida {
  const vista = aVista(datos)
  const n = triangulosDeCabecera(vista)
  // Un STL de 0 triángulos es un fichero bien formado pero sin nada que dibujar: no se da por una pieza buena.
  if (n === 0) throw new ErrorStl('stl_vacio', tr('stl.vacio'))
  const posiciones = new Float32Array(n * 9)
  const normales = new Float32Array(n * 9)
  let alcance = 0
  let conSuperficie = 0
  for (let t = 0; t < n; t++) {
    const base = 84 + t * 50 + 12
    const o = t * 9
    for (let k = 0; k < 9; k++) {
      const v = vista.getFloat32(base + k * 4, true)
      if (!Number.isFinite(v)) {
        throw new ErrorStl('stl_coordenada_no_finita', tr('stl.noFinito', { t }))
      }
      posiciones[o + k] = v
      const a = Math.abs(v)
      if (a > alcance) alcance = a
    }
    const ax = posiciones[o]!, ay = posiciones[o + 1]!, az = posiciones[o + 2]!
    const bx = posiciones[o + 3]!, by = posiciones[o + 4]!, bz = posiciones[o + 5]!
    const cx = posiciones[o + 6]!, cy = posiciones[o + 7]!, cz = posiciones[o + 8]!
    const ux = bx - ax, uy = by - ay, uz = bz - az
    const vx = cx - ax, vy = cy - ay, vz = cz - az
    let nx = uy * vz - uz * vy
    let ny = uz * vx - ux * vz
    let nz = ux * vy - uy * vx
    const l = Math.hypot(nx, ny, nz)
    if (l > 0) {
      conSuperficie++
      nx /= l
      ny /= l
      nz /= l
    } else {
      nx = 0
      ny = 0
      nz = 0
    }
    for (let k = 0; k < 3; k++) {
      normales[o + k * 3] = nx
      normales[o + k * 3 + 1] = ny
      normales[o + k * 3 + 2] = nz
    }
  }
  // Todos los triángulos de área cero: no hay nada que ver aunque el fichero esté bien formado (N-12).
  if (conSuperficie === 0) throw new ErrorStl('stl_sin_superficie', tr('stl.sinSuperficie', { n }))
  return { triangulos: n, posiciones, normales, alcance }
}
