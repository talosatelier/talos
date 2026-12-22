// Simulaciones sintéticas para las pruebas (contrato §9; nada sale de un proyecto real): la superficie de una caja en
// rejilla con un campo escalar y uno de desplazamiento, y un PNG hecho aquí (sin dependencias).

import { crc32, deflateSync } from 'node:zlib'

/**
 * La superficie de la caja de `min` a `max` en rejilla de `paso` mm, con las caras hacia fuera. Los vértices de cada
 * cara son suyos (las aristas se repiten, como en una malla de superficie por caras).
 */
export function cajaEnRejilla(min, max, paso) {
  const vertices = []
  const triangulos = []
  // Cada cara: eje fijo, valor, y los dos ejes que recorre (en el orden que deja la normal hacia fuera).
  const caras = [
    [2, min[2], 1, 0], [2, max[2], 0, 1],
    [1, min[1], 0, 2], [1, max[1], 2, 0],
    [0, min[0], 2, 1], [0, max[0], 1, 2],
  ]
  for (const [fijo, valor, a, b] of caras) {
    const na = Math.round((max[a] - min[a]) / paso)
    const nb = Math.round((max[b] - min[b]) / paso)
    const base = vertices.length
    for (let j = 0; j <= nb; j++) {
      for (let i = 0; i <= na; i++) {
        const p = [0, 0, 0]
        p[fijo] = valor
        p[a] = min[a] + ((max[a] - min[a]) * i) / na
        p[b] = min[b] + ((max[b] - min[b]) * j) / nb
        vertices.push(p)
      }
    }
    for (let j = 0; j < nb; j++) {
      for (let i = 0; i < na; i++) {
        const k = base + j * (na + 1) + i
        triangulos.push([k, k + 1, k + na + 2], [k, k + na + 2, k + na + 1])
      }
    }
  }
  return { vertices, triangulos }
}

/**
 * Tensión sintética a lo largo de X (de −20 a 20 mm): 0,1 en x = −20, 1,9 de x = −17,5 a −7,5 (meseta: el color en
 * x = −12,5 no depende de sus vecinos) y sube hasta 9,8 en x = 20. Tope de la escala: 3,5.
 */
export function tensionSintetica(x) {
  if (x <= -17.5) return 0.1 + ((x + 20) / 2.5) * 1.8
  if (x <= -7.5) return 1.9
  return 1.9 + ((x + 7.5) / 27.5) * 7.9
}

/** Desplazamiento sintético: hacia +Z de la pieza, creciendo con el cuadrado de la distancia a x = −20 (0,01 mm en x = 20). */
export function desplazamientoSintetico(x) {
  return [0, 0, 0.01 * ((x + 20) / 40) ** 2]
}

export const f32 = (xs) => Buffer.from(new Float32Array(xs).buffer)
export const u32 = (xs) => Buffer.from(new Uint32Array(xs).buffer)

/** Un PNG RGB de `ancho`×`alto` con un degradado (azul → rojo de izquierda a derecha). */
export function pngDegradado(ancho, alto) {
  const fila = 1 + ancho * 3
  const crudo = Buffer.alloc(fila * alto)
  for (let y = 0; y < alto; y++) {
    crudo[y * fila] = 0
    for (let x = 0; x < ancho; x++) {
      const t = x / (ancho - 1)
      crudo.set([Math.round(40 + 200 * t), Math.round(60 + 120 * (1 - Math.abs(2 * t - 1))), Math.round(220 - 190 * t)], y * fila + 1 + x * 3)
    }
  }
  const trozo = (tipo, datos) => {
    const largo = Buffer.alloc(4)
    largo.writeUInt32BE(datos.length)
    const td = Buffer.concat([Buffer.from(tipo, 'ascii'), datos])
    const crc = Buffer.alloc(4)
    crc.writeUInt32BE(crc32(td))
    return Buffer.concat([largo, td, crc])
  }
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(ancho, 0)
  ihdr.writeUInt32BE(alto, 4)
  ihdr.set([8, 2, 0, 0, 0], 8)
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    trozo('IHDR', ihdr), trozo('IDAT', deflateSync(crudo)), trozo('IEND', Buffer.alloc(0)),
  ])
}
