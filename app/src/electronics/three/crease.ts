// A mesh of loose triangles (STL) made ready to be seen through: its vertices joined, its curves smooth and its edges found. With flat
// triangles, a round piece of glass would look like a cut stone.

export interface Creased {
  position: Float32Array
  normal: Float32Array
  index: Uint32Array
  /** The two ends of each edge, one after the other. */
  edges: Float32Array
}

const GRID = 1 / 2e-3 // mm: closer than this they are the same point

/** `soft`: up to this turn between two faces the light goes round; from `sharp` on, there is an edge. In degrees. */
export function creased(positions: Float32Array, soft = 38, sharp = 30): Creased {
  const corners = positions.length / 3
  const faces = corners / 3
  const id = new Uint32Array(corners)
  // The points, by where they are.
  let size = 1024
  while (size < corners * 1.5) size *= 2
  const slots = new Int32Array(size).fill(-1)
  const at = new Int32Array(corners * 3)
  let points = 0
  for (let c = 0; c < corners; c++) {
    const [x, y, z] = [Math.round(positions[c * 3]! * GRID), Math.round(positions[c * 3 + 1]! * GRID), Math.round(positions[c * 3 + 2]! * GRID)]
    let h = (Math.imul(x, 73856093) ^ Math.imul(y, 19349663) ^ Math.imul(z, 83492791)) & (size - 1)
    for (;;) {
      const p = slots[h]!
      if (p < 0) {
        slots[h] = points
        at.set([x, y, z], points * 3)
        id[c] = points++
        break
      }
      if (at[p * 3] === x && at[p * 3 + 1] === y && at[p * 3 + 2] === z) {
        id[c] = p
        break
      }
      h = (h + 1) & (size - 1)
    }
  }
  // Which way each face looks, and how big it is.
  const [area, look] = [new Float32Array(faces * 3), new Float32Array(faces * 3)]
  for (let f = 0; f < faces; f++) {
    const o = f * 9
    const [ax, ay, az] = [positions[o + 3]! - positions[o]!, positions[o + 4]! - positions[o + 1]!, positions[o + 5]! - positions[o + 2]!]
    const [bx, by, bz] = [positions[o + 6]! - positions[o]!, positions[o + 7]! - positions[o + 1]!, positions[o + 8]! - positions[o + 2]!]
    const [x, y, z] = [ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx]
    const l = Math.sqrt(x * x + y * y + z * z) || 1
    area[f * 3] = x; area[f * 3 + 1] = y; area[f * 3 + 2] = z
    look[f * 3] = x / l; look[f * 3 + 1] = y / l; look[f * 3 + 2] = z / l
  }
  // The faces around each point.
  const start = new Uint32Array(points + 1)
  for (let c = 0; c < corners; c++) start[id[c]! + 1]!++
  for (let p = 0; p < points; p++) start[p + 1]! += start[p]!
  const [fill, round] = [start.slice(0, points), new Uint32Array(corners)]
  for (let c = 0; c < corners; c++) round[fill[id[c]!]!++] = (c / 3) | 0

  const near = Math.cos((soft * Math.PI) / 180)
  const [position, normal, index] = [new Float32Array(corners * 3), new Float32Array(corners * 3), new Uint32Array(corners)]
  const [head, next] = [new Int32Array(points).fill(-1), new Int32Array(corners)]
  let made = 0
  for (let c = 0; c < corners; c++) {
    const [f, p] = [(c / 3) | 0, id[c]!]
    const [nx, ny, nz] = [look[f * 3]!, look[f * 3 + 1]!, look[f * 3 + 2]!]
    let [x, y, z] = [0, 0, 0]
    for (let i = start[p]!; i < start[p + 1]!; i++) {
      const g = round[i]! * 3
      if (look[g]! * nx + look[g + 1]! * ny + look[g + 2]! * nz < near) continue
      x += area[g]!; y += area[g + 1]!; z += area[g + 2]!
    }
    const l = Math.sqrt(x * x + y * y + z * z)
    if (l > 0) { x /= l; y /= l; z /= l } else { x = nx; y = ny; z = nz }
    let v = head[p]!
    while (v >= 0 && normal[v * 3]! * x + normal[v * 3 + 1]! * y + normal[v * 3 + 2]! * z < 0.9998) v = next[v]!
    if (v < 0) {
      v = made++
      for (let k = 0; k < 3; k++) position[v * 3 + k] = positions[c * 3 + k]!
      normal[v * 3] = x; normal[v * 3 + 1] = y; normal[v * 3 + 2] = z
      next[v] = head[p]!
      head[p] = v
    }
    index[c] = v
  }
  return { position: position.slice(0, made * 3), normal: normal.slice(0, made * 3), index, edges: edgesOf(positions, id, look, Math.cos((sharp * Math.PI) / 180)) }
}

/** The sides that only one face has, and those between two faces that turn more than that. */
function edgesOf(positions: Float32Array, id: Uint32Array, look: Float32Array, bend: number): Float32Array {
  const corners = id.length
  let size = 1024
  while (size < corners * 1.5) size *= 2
  const slot = new Int32Array(size).fill(-1) // the corner a side was first seen from
  const done = new Uint8Array(corners)
  const out: number[] = []
  const put = (c: number): void => {
    const d = c % 3 === 2 ? c - 2 : c + 1
    for (const k of [c * 3, d * 3]) out.push(positions[k]!, positions[k + 1]!, positions[k + 2]!)
  }
  for (let c = 0; c < corners; c++) {
    const [p, q] = [id[c]!, id[c % 3 === 2 ? c - 2 : c + 1]!]
    if (p === q) continue
    const [lo, hi] = p < q ? [p, q] : [q, p]
    let h = (Math.imul(lo, 73856093) ^ Math.imul(hi, 83492791)) & (size - 1)
    for (;;) {
      const o = slot[h]!
      if (o < 0) {
        slot[h] = c
        break
      }
      const [a, b] = [id[o]!, id[o % 3 === 2 ? o - 2 : o + 1]!]
      if ((a === lo && b === hi) || (a === hi && b === lo)) {
        if (!done[o]) {
          done[o] = 1
          const [f, g] = [((c / 3) | 0) * 3, ((o / 3) | 0) * 3]
          if (look[f]! * look[g]! + look[f + 1]! * look[g + 1]! + look[f + 2]! * look[g + 2]! < bend) put(o)
        }
        break
      }
      h = (h + 1) & (size - 1)
    }
  }
  for (let h = 0; h < size; h++) if (slot[h]! >= 0 && !done[slot[h]!]) put(slot[h]!)
  return Float32Array.from(out)
}
