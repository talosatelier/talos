// The solids of the electronics, made of triangles by hand: everything that is painted alike goes in one mesh, with its colour, its
// roughness and its metalness at each vertex, so that a board with a hundred parts on it is drawn in one go. No WebGL here.

import * as THREE from 'three'
import type { Vec2, Vec3 } from '../types.ts'

/** How something looks: its colour (linear), how rough it is and how much of a metal. `tint`: how much it takes the colour of its wire. */
export interface Ink { c: Vec3; rough: number; metal: number; tint: number }

export function ink(colour: string, rough: number, metal = 0, tint = 0): Ink {
  const { r, g, b } = new THREE.Color(colour)
  return { c: [r, g, b], rough, metal, tint }
}

/** Two points of a sheet or of a profile count as a corner, and not as a curve, from this turn on. */
const CORNER = Math.cos(THREE.MathUtils.degToRad(32))

export class Solid {
  readonly position: number[] = []
  readonly normal: number[] = []
  readonly colour: number[] = []
  readonly finish: number[] = []
  readonly index: number[] = []
  /** What else each vertex says; only the cables use them. */
  readonly wire: number[] = []
  readonly along: number[] = []
  /** Whose each triangle is: the way of its connector that it was drawn for (`of`); 0, of none, or of several of them. */
  readonly ways: number[] = []
  private way = 0
  owner = 0
  /** How far along its wire is what is drawn, if it does not say it itself. */
  run = 0
  private at = new THREE.Matrix4()
  private readonly stack: THREE.Matrix4[] = []
  private readonly p = new THREE.Vector3()
  private readonly n = new THREE.Vector3()

  get vertices(): number { return this.position.length / 3 }
  get triangles(): number { return this.index.length / 3 }

  /** Paints again what has been drawn from a vertex on. */
  repaint(from: number, k: Ink): void {
    for (let v = from; v < this.vertices; v++) [k.c[0], k.c[1], k.c[2]].forEach((c, i) => { this.colour[v * 3 + i] = c })
    for (let v = from; v < this.vertices; v++) [k.rough, k.metal, k.tint].forEach((c, i) => { this.finish[v * 3 + i] = c })
  }

  /** Runs `draw` with what it draws taken to its place by a rigid motion. */
  placed(m: THREE.Matrix4, draw: () => void): void {
    this.stack.push(this.at)
    this.at = this.at.clone().multiply(m)
    draw()
    this.at = this.stack.pop()!
  }

  /** Runs `draw`: what it draws is of that way of its connector, and of no other. Who draws knows it; afterwards, by what is near, it can only be guessed. */
  of(way: number, draw: () => void): void {
    const had = this.way
    this.way = way
    draw()
    this.way = had
  }

  /** Runs `draw`; if it fails, what it had drawn is taken away and everything is as it was. Says if it went well. */
  attempt(draw: () => void): boolean {
    const lists = [this.position, this.normal, this.colour, this.finish, this.index, this.wire, this.along, this.ways]
    const [had, at, deep, owner, run, way] = [lists.map((l) => l.length), this.at, this.stack.length, this.owner, this.run, this.way]
    try {
      draw()
      return true
    } catch {
      lists.forEach((l, i) => { l.length = had[i]! })
      this.at = at
      this.stack.length = deep
      this.owner = owner
      this.run = run
      this.way = way
      return false
    }
  }

  moved(x: number, y: number, z: number, draw: () => void, turn = 0): void {
    this.placed(new THREE.Matrix4().makeRotationZ(turn).setPosition(x, y, z), draw)
  }

  vertex(x: number, y: number, z: number, nx: number, ny: number, nz: number, k: Ink, along = this.run): number {
    this.p.set(x, y, z).applyMatrix4(this.at)
    this.n.set(nx, ny, nz).transformDirection(this.at)
    this.position.push(this.p.x, this.p.y, this.p.z)
    this.normal.push(this.n.x, this.n.y, this.n.z)
    this.colour.push(...k.c)
    this.finish.push(k.rough, k.metal, k.tint)
    this.wire.push(this.owner)
    this.along.push(along)
    return this.vertices - 1
  }

  tri(a: number, b: number, c: number): void {
    this.index.push(a, b, c)
    this.ways.push(this.way)
  }
  quad(a: number, b: number, c: number, d: number): void {
    this.tri(a, b, c)
    this.tri(a, c, d)
  }

  /** A flat face of points in order, seen from the side its normal points to. */
  face(points: readonly Vec3[], normal: Vec3, k: Ink): void {
    const first = points.map((p) => this.vertex(...p, ...normal, k))[0]!
    for (let i = 1; i < points.length - 1; i++) this.tri(first, first + i, first + i + 1)
  }

  /**
   * A box with its middle in `c`. Its edges are bevelled, and the light goes round them as on something moulded: the bevel shares its
   * vertices with the faces.
   */
  box(c: Vec3, size: Vec3, bevel: number, k: Ink): void {
    const h = size.map((s) => s / 2) as Vec3
    const b = Math.min(bevel, ...h.map((v) => v * 0.98))
    // For each corner, its three vertices: the one on the face across x, across y and across z.
    const ids: number[][] = []
    for (let i = 0; i < 8; i++) {
      const s: Vec3 = [i & 1 ? 1 : -1, i & 2 ? 1 : -1, i & 4 ? 1 : -1]
      ids.push([0, 1, 2].map((a) => {
        const p = [0, 1, 2].map((e) => c[e]! + s[e]! * (e === a ? h[e]! : h[e]! - b)) as Vec3
        const n: Vec3 = [0, 0, 0]
        n[a] = s[a]!
        return this.vertex(...p, ...n, k)
      }))
    }
    for (let a = 0; a < 3; a++) {
      const [u, v] = [(a + 1) % 3, (a + 2) % 3]
      const corner = (su: number, sv: number, sa: number) => ids[(su << u) | (sv << v) | (sa << a)]![a]!
      this.quad(corner(0, 0, 1), corner(1, 0, 1), corner(1, 1, 1), corner(0, 1, 1))
      this.quad(corner(0, 0, 0), corner(0, 1, 0), corner(1, 1, 0), corner(1, 0, 0))
    }
    if (b <= 0) return
    for (let a = 0; a < 3; a++) { // the four edges that go along `a`, between the faces of u and of v
      const [u, v] = [(a + 1) % 3, (a + 2) % 3]
      for (const [su, sv] of [[0, 0], [1, 0], [1, 1], [0, 1]] as const) {
        const [lo, hi] = [ids[(su << u) | (sv << v)]!, ids[(su << u) | (sv << v) | (1 << a)]!]
        if (su === sv) this.quad(lo[u]!, lo[v]!, hi[v]!, hi[u]!)
        else this.quad(lo[v]!, lo[u]!, hi[u]!, hi[v]!)
      }
    }
    for (let i = 0; i < 8; i++) {
      const [x, y, z] = ids[i] as [number, number, number]
      const odd = ((i & 1) + ((i >> 1) & 1) + ((i >> 2) & 1)) % 2
      if (odd) this.tri(x, y, z)
      else this.tri(x, z, y)
    }
  }

  /** A box from its corner to the opposite one. */
  block(a: Vec3, b: Vec3, bevel: number, k: Ink): void {
    this.box([0, 1, 2].map((i) => (a[i]! + b[i]!) / 2) as Vec3, [0, 1, 2].map((i) => Math.abs(b[i]! - a[i]!)) as Vec3, bevel, k)
  }

  /** A profile `[r, z]`, from below to above and seen from the right, turned around Z. Its corners are kept, and its curves are smooth. */
  lathe(profile: readonly Vec2[], sides: number, k: Ink | ((stretch: number) => Ink)): void {
    const step = (2 * Math.PI) / sides
    const normals = profile.slice(1).map((q, i): Vec2 => {
      const [dr, dz] = [q[0] - profile[i]![0], q[1] - profile[i]![1]]
      const l = Math.hypot(dr, dz) || 1
      return [dz / l, -dr / l]
    })
    normals.forEach((n, i) => {
      const paint = typeof k === 'function' ? k(i) : k
      const end = (j: number, other: Vec2 | undefined): number[] => {
        const soft = other && n[0] * other[0] + n[1] * other[1] > CORNER ? unit2([n[0] + other[0], n[1] + other[1]]) : n
        const [r, z] = profile[j]!
        return Array.from({ length: sides + 1 }, (_, s) => {
          const [c, w] = [Math.cos(s * step), Math.sin(s * step)]
          return this.vertex(r * c, r * w, z, soft[0] * c, soft[0] * w, soft[1], paint)
        })
      }
      const [lo, hi] = [end(i, normals[i - 1]), end(i + 1, normals[i + 1])]
      for (let s = 0; s < sides; s++) {
        if (profile[i]![0] > 0) this.tri(lo[s]!, lo[s + 1]!, hi[s + 1]!)
        if (profile[i + 1]![0] > 0) this.tri(lo[s]!, hi[s + 1]!, hi[s]!)
      }
    })
  }

  /** A cylinder that stands on `z0`, with its edge rounded. */
  cylinder(r: number, z0: number, z1: number, bevel: number, sides: number, k: Ink): void {
    const b = Math.min(bevel, r * 0.9, (z1 - z0) * 0.49)
    this.lathe(b > 0 ? [[0, z0], [r - b, z0], [r, z0 + b], [r, z1 - b], [r - b, z1], [0, z1]] : [[0, z0], [r, z0], [r, z1], [0, z1]], sides, k)
  }

  /** An outline, counter-clockwise from above, between two heights. `bevel` rounds its upper edge; `holes` go through. */
  prism(outline: readonly Vec2[], z0: number, z1: number, bevel: number, k: Ink, holes: readonly (readonly Vec2[])[] = [], side: Ink = k): void {
    const top = bevel > 0 ? inset(outline, bevel) : outline
    this.lid(top, z1, true, k, holes)
    this.lid(outline, z0, false, k, holes)
    this.wall(outline, z0, z1 - bevel, side)
    if (bevel > 0) this.skirt(outline, z1 - bevel, top, z1, k)
    for (const h of holes) this.wall([...h].reverse(), z0, z1, side)
  }

  /** A flat with that outline, that looks up or down. */
  lid(ring: readonly Vec2[], z: number, up: boolean, k: Ink, holes: readonly (readonly Vec2[])[] = []): void {
    const points = (r: readonly Vec2[]): THREE.Vector2[] => r.map((p) => new THREE.Vector2(...p))
    const first = [...ring, ...holes.flat()].map(([x, y]) => this.vertex(x, y, z, 0, 0, up ? 1 : -1, k))[0]!
    for (const [a, b, c] of THREE.ShapeUtils.triangulateShape(points(ring), holes.map(points)) as [number, number, number][]) {
      const turned = cross2(at2(ring, holes, a), at2(ring, holes, b), at2(ring, holes, c)) > 0
      if (turned === up) this.tri(first + a, first + b, first + c)
      else this.tri(first + a, first + c, first + b)
    }
  }

  /** The wall that stands on an outline, counter-clockwise from above. */
  wall(outline: readonly Vec2[], z0: number, z1: number, k: Ink): void {
    this.skirt(outline, z0, outline, z1, k)
  }

  private skirt(low: readonly Vec2[], z0: number, high: readonly Vec2[], z1: number, k: Ink): void {
    const n = low.length
    const out = low.map((p, i): Vec2 => {
      const q = low[(i + 1) % n]!
      return unit2([q[1] - p[1], p[0] - q[0]])
    })
    const tilt = low === high ? 0 : 0.7
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n
      const end = (at: number, other: Vec2): [number, number] => {
        const mine = out[i]!
        const [x, y] = mine[0] * other[0] + mine[1] * other[1] > CORNER ? unit2([mine[0] + other[0], mine[1] + other[1]]) : mine
        return [this.vertex(...low[at]!, z0, x, y, 0, k), this.vertex(...high[at]!, z1, x, y, tilt, k)]
      }
      const [[a, d], [b, c]] = [end(i, out[(i + n - 1) % n]!), end(j, out[j]!)]
      this.quad(a, b, c, d)
    }
  }

  /** A strip of sheet, `width` along X and `thick`, that follows a line in the plane YZ: a lead of a chip. */
  strip(line: readonly Vec2[], width: number, thick: number, k: Ink): void {
    const n = line.length
    const dirs = line.slice(1).map((q, i) => unit2([q[0] - line[i]![0], q[1] - line[i]![1]]))
    const [left, right]: [Vec2[], Vec2[]] = [[], []]
    line.forEach((p, i) => {
      const [a, b] = [dirs[Math.max(0, i - 1)]!, dirs[Math.min(n - 2, i)]!]
      const m = unit2([a[0] + b[0], a[1] + b[1]])
      const far = thick / 2 / Math.max(0.3, m[0] * a[0] + m[1] * a[1])
      left.push([p[0] - m[1] * far, p[1] + m[0] * far])
      right.push([p[0] + m[1] * far, p[1] - m[0] * far])
    })
    const w = width / 2
    for (const [side, sign] of [[left, 1], [right, -1]] as const) {
      for (let i = 0; i < n - 1; i++) {
        const [p, q, d] = [side[i]!, side[i + 1]!, dirs[i]!]
        const normal: Vec3 = [0, -d[1] * sign, d[0] * sign]
        const points: Vec3[] = [[-w, ...p], [w, ...p], [w, ...q], [-w, ...q]]
        this.face(sign > 0 ? points : points.reverse(), normal, k)
      }
    }
    for (const x of [-w, w]) {
      for (let i = 0; i < n - 1; i++) {
        const points: Vec3[] = [[x, ...right[i]!], [x, ...right[i + 1]!], [x, ...left[i + 1]!], [x, ...left[i]!]]
        this.face(x > 0 ? points : points.reverse(), [Math.sign(x), 0, 0], k)
      }
    }
    for (const [i, d] of [[0, dirs[0]!], [n - 1, dirs[n - 2]!]] as const) {
      const s = i === 0 ? -1 : 1
      const points: Vec3[] = [[-w, ...right[i]!], [w, ...right[i]!], [w, ...left[i]!], [-w, ...left[i]!]]
      this.face(s < 0 ? points : points.reverse(), [0, d[0] * s, d[1] * s], k)
    }
  }

  /** Lines of ink on a flat face at height `z`: text, marks. */
  strokes(lines: readonly (readonly Vec2[])[], width: number, z: number, k: Ink): void {
    const w = width / 2
    for (const line of lines) {
      for (let i = 1; i < line.length; i++) {
        const [p, q] = [line[i - 1]!, line[i]!]
        const [dx, dy] = unit2([q[0] - p[0], q[1] - p[1]])
        const [ax, ay, bx, by] = [p[0] - dx * w, p[1] - dy * w, q[0] + dx * w, q[1] + dy * w]
        this.face([[ax + dy * w, ay - dx * w, z], [bx + dy * w, by - dx * w, z], [bx - dy * w, by + dx * w, z], [ax - dy * w, ay + dx * w, z]], [0, 0, 1], k)
      }
    }
  }

  geometry(cables = false): THREE.BufferGeometry {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.position, 3))
    g.setAttribute('normal', new THREE.Float32BufferAttribute(this.normal, 3))
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.colour, 3))
    g.setAttribute('finish', new THREE.Float32BufferAttribute(this.finish, 3))
    if (cables) {
      g.setAttribute('wire', new THREE.Float32BufferAttribute(this.wire, 1))
      g.setAttribute('along', new THREE.Float32BufferAttribute(this.along, 1))
    }
    g.setIndex(this.index)
    return g
  }
}

export function unit2(v: Vec2): Vec2 {
  const l = Math.hypot(...v) || 1
  return [v[0] / l, v[1] / l]
}

const cross2 = (a: Vec2, b: Vec2, c: Vec2): number => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

function at2(ring: readonly Vec2[], holes: readonly (readonly Vec2[])[], i: number): Vec2 {
  let k = i
  for (const r of [ring, ...holes]) {
    if (k < r.length) return r[k]!
    k -= r.length
  }
  throw new RangeError('triangle outside its outline')
}

/** Twice the area of an outline, positive if it goes counter-clockwise. */
export const turnOf = (outline: readonly Vec2[]): number => outline.reduce((s, p, i) => {
  const q = outline[(i + 1) % outline.length]!
  return s + p[0] * q[1] - q[0] * p[1]
}, 0)

/** The same outline counter-clockwise, without points on top of each other. */
export function wound(outline: readonly Vec2[]): Vec2[] {
  const clean = outline.filter((p, i) => Math.hypot(p[0] - outline[(i + 1) % outline.length]![0], p[1] - outline[(i + 1) % outline.length]![1]) > 1e-6)
  return turnOf(clean) < 0 ? clean.reverse() : clean
}

/** Each point of an outline, counter-clockwise, taken inwards. */
export function inset(outline: readonly Vec2[], by: number): Vec2[] {
  const n = outline.length
  return outline.map((p, i) => {
    const [a, b] = [outline[(i + n - 1) % n]!, outline[(i + 1) % n]!]
    const [d, e] = [unit2([p[0] - a[0], p[1] - a[1]]), unit2([b[0] - p[0], b[1] - p[1]])]
    const m = unit2([-d[1] - e[1], d[0] + e[0]])
    const far = by / Math.max(0.35, m[0] * -d[1] + m[1] * d[0])
    return [p[0] + m[0] * far, p[1] + m[1] * far]
  })
}

export const circle = (x: number, y: number, r: number, sides: number): Vec2[] =>
  Array.from({ length: sides }, (_, i) => [x + r * Math.cos((2 * Math.PI * i) / sides), y + r * Math.sin((2 * Math.PI * i) / sides)])

/** A rectangle with its corners cut: `cuts` says how much at each one, counter-clockwise from the lower left. */
export function plate(w: number, h: number, cuts: number | [number, number, number, number]): Vec2[] {
  const [a, b, c, d] = typeof cuts === 'number' ? [cuts, cuts, cuts, cuts] : cuts
  const [x, y] = [w / 2, h / 2]
  return wound([[-x + a, -y], [x - b, -y], [x, -y + b], [x, y - c], [x - c, y], [-x + d, y], [-x, y - d], [-x, -y + a]])
}

/** A rectangle with round corners. */
export function rounded(w: number, h: number, r: number, steps = 5): Vec2[] {
  const q = Math.min(r, w / 2, h / 2)
  return wound([[1, 1], [-1, 1], [-1, -1], [1, -1]].flatMap(([sx, sy], k) => Array.from({ length: steps + 1 }, (_, i): Vec2 => {
    const t = (Math.PI / 2) * (k + i / steps)
    return [sx! * (w / 2 - q) + q * Math.cos(t), sy! * (h / 2 - q) + q * Math.sin(t)]
  })))
}

/** An outline with its corners turned into small arcs, that go in `by` from each corner. */
export function soften(outline: readonly Vec2[], by: number, steps = 3): Vec2[] {
  const n = outline.length
  return outline.flatMap((p, i) => {
    const [a, b] = [outline[(i + n - 1) % n]!, outline[(i + 1) % n]!]
    const near = (q: Vec2): Vec2 => { const l = Math.hypot(q[0] - p[0], q[1] - p[1]); const k = Math.min(by, l * 0.45) / l; return [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k] }
    const [from, to] = [near(a), near(b)]
    return Array.from({ length: steps + 1 }, (_, j): Vec2 => { const t = j / steps; return [0, 1].map((e) => (1 - t) ** 2 * from[e]! + 2 * t * (1 - t) * p[e]! + t * t * to[e]!) as Vec2 })
  })
}
