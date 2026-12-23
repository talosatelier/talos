// Mallas sintéticas en STL binario para las pruebas (nada sale de un proyecto real).

/** STL binario de una lista de triángulos [[x,y,z],[x,y,z],[x,y,z]]. La normal del fichero va a cero. */
export function stlBinario(triangulos, cabecera = 'TALOS prueba sintetica') {
  const n = triangulos.length
  const buf = new ArrayBuffer(84 + 50 * n)
  const v = new DataView(buf)
  const enc = new TextEncoder().encode(cabecera.slice(0, 80))
  new Uint8Array(buf, 0, enc.length).set(enc)
  v.setUint32(80, n, true)
  triangulos.forEach((t, i) => {
    const b = 84 + i * 50
    for (let k = 0; k < 3; k++) v.setFloat32(b + k * 4, 0, true)
    t.forEach((p, j) => p.forEach((x, k) => v.setFloat32(b + 12 + (j * 3 + k) * 4, x, true)))
    v.setUint16(b + 48, 0, true)
  })
  return new Uint8Array(buf)
}

/** Los 12 triángulos de una caja de `min` a `max`, con las caras hacia fuera. */
export function trianguloscaja(min, max) {
  const [x0, y0, z0] = min
  const [x1, y1, z1] = max
  const p = [
    [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
  ]
  const caras = [
    [0, 3, 2, 1], // abajo (−Z)
    [4, 5, 6, 7], // arriba (+Z)
    [0, 1, 5, 4], // −Y
    [2, 3, 7, 6], // +Y
    [1, 2, 6, 5], // +X
    [3, 0, 4, 7], // −X
  ]
  const t = []
  for (const [a, b, c, d] of caras) {
    t.push([p[a], p[b], p[c]], [p[a], p[c], p[d]])
  }
  return t
}

/** Un cilindro cerrado de radio `r`, de z = 0 a z = `alto`, con `lados` lados, desplazado a `centro`. */
export function trianguloscilindro(r, alto, lados = 32, centro = [0, 0, 0]) {
  const [cx, cy, cz] = centro
  const t = []
  for (let i = 0; i < lados; i++) {
    const a0 = (i / lados) * Math.PI * 2
    const a1 = ((i + 1) / lados) * Math.PI * 2
    const p0 = [cx + r * Math.cos(a0), cy + r * Math.sin(a0)]
    const p1 = [cx + r * Math.cos(a1), cy + r * Math.sin(a1)]
    const abajo0 = [p0[0], p0[1], cz]
    const abajo1 = [p1[0], p1[1], cz]
    const arriba0 = [p0[0], p0[1], cz + alto]
    const arriba1 = [p1[0], p1[1], cz + alto]
    t.push([abajo0, abajo1, arriba1], [abajo0, arriba1, arriba0])
    t.push([[cx, cy, cz + alto], arriba0, arriba1])
    t.push([[cx, cy, cz], abajo1, abajo0])
  }
  return t
}
