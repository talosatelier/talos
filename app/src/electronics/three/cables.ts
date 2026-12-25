// The wires: a smooth tube along the path of each one, as thick as its insulation, with its plugs. They all go in one mesh: what changes
// (which are seen, which are lit, where their ends have moved to) is in a small table, a column for each wire and each plug.

import type { Connector, Design, Part, Vec2, Vec3, Wire } from '../types.ts'
import { own } from './colours.ts'
import { drawPlug, type End } from './connectors.ts'
import { frameOf, mouthOf, splitPin, wayAt, wayOf } from './places.ts'
import { ink, Solid } from './solid.ts'

const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const times = (k: number, a: Vec3): Vec3 => [k * a[0], k * a[1], k * a[2]]
const dot = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
const long = (a: Vec3): number => Math.hypot(...a)
const unit = (a: Vec3): Vec3 => times(1 / (long(a) || 1), a)

/** The line through the points, smooth, with a point at least every `step` where it bends and fewer where it goes straight. It goes through them all. */
export function smoothed(path: readonly Vec3[], step: number): Vec3[] {
  const clean = path.filter((p, i) => i === 0 || long(sub(p, path[i - 1]!)) > 1e-4)
  if (clean.length < 3) return [...clean]
  const out: Vec3[] = [clean[0]!]
  for (let i = 0; i < clean.length - 1; i++) {
    const [p1, p2] = [clean[i]!, clean[i + 1]!]
    const [p0, p3] = [clean[i - 1] ?? sub(times(2, p1), p2), clean[i + 2] ?? sub(times(2, p2), p1)]
    // Centripetal Catmull-Rom: no loops nor points, however uneven the points are.
    const [a, b, c] = [Math.sqrt(long(sub(p1, p0))) || 1e-3, Math.sqrt(long(sub(p2, p1))), Math.sqrt(long(sub(p3, p2))) || 1e-3]
    const slope = (q0: Vec3, q1: Vec3, q2: Vec3, s: number, t: number): Vec3 => sub(add(times(1 / s, sub(q1, q0)), times(1 / t, sub(q2, q1))), times(1 / (s + t), sub(q2, q0)))
    const [m1, m2] = [times(b, slope(p0, p1, p2, a, b)), times(b, slope(p1, p2, p3, b, c))]
    const bend = Math.acos(Math.max(-1, Math.min(1, dot(unit(m1), unit(m2)))))
    const n = Math.max(1, Math.min(Math.ceil(long(sub(p2, p1)) / step), Math.ceil(bend / 0.14)))
    for (let k = 1; k <= n; k++) {
      const t = k / n
      const [t2, t3] = [t * t, t * t * t]
      out.push([0, 1, 2].map((j) => (2 * t3 - 3 * t2 + 1) * p1[j]! + (t3 - 2 * t2 + t) * m1[j]! + (3 * t2 - 2 * t3) * p2[j]! + (t3 - t2) * m2[j]!) as Vec3)
    }
  }
  return out
}

export interface Frame { at: Vec3; along: Vec3; side: Vec3; up: Vec3; far: number }

/** A frame at each point of a line, carried along it without turning around it (double reflection): the tube does not wring. */
export function framesOf(line: readonly Vec3[]): Frame[] {
  const along = line.map((_, i) => unit(sub(line[Math.min(i + 1, line.length - 1)]!, line[Math.max(i - 1, 0)]!)))
  const first = along[0]!
  let side = unit(cross(first, Math.abs(first[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0]))
  let far = 0
  return line.map((at, i) => {
    if (i > 0) {
      const step = sub(at, line[i - 1]!)
      far += long(step)
      const c = dot(step, step) || 1
      const s = sub(side, times((2 / c) * dot(step, side), step))
      const t = sub(along[i - 1]!, times((2 / c) * dot(step, along[i - 1]!), step))
      const v = sub(along[i]!, t)
      const d = dot(v, v)
      side = d > 1e-12 ? sub(s, times((2 / d) * dot(v, s), v)) : s
      side = unit(sub(side, times(dot(side, along[i]!), along[i]!)))
    }
    return { at, along: along[i]!, side, up: cross(along[i]!, side), far }
  })
}

/** How far a wire goes straight out of its connector: its plug may be that long. */
export function straightRun(path: readonly Vec3[], out: Vec3, off: number): number {
  const [from, dir] = [path[0]!, unit(out)]
  let run = 0
  for (const p of path) {
    const d = sub(p, from)
    const ahead = dot(d, dir)
    if (ahead < run - 1e-6) break
    const aside = long(sub(d, times(ahead, dir)))
    if (aside > off) {
      // Within this stretch, up to where it goes too far aside.
      const before = Math.max(0, run)
      return before + (ahead - before) * Math.min(1, off / aside)
    }
    run = ahead
  }
  return run
}

/**
 * The turns that wires make around each other, in whole turns: the angle that goes from one to the next, followed along the first.
 * Who writes a design may have drawn them already.
 */
export function turnsOf(a: readonly Vec3[], b: readonly Vec3[]): number {
  const f = framesOf(a)
  let [sum, last] = [0, null as number | null]
  for (const p of f) {
    const near = b.reduce((m, q) => (long(sub(q, p.at)) < long(sub(m, p.at)) ? q : m))
    const d = sub(near, p.at)
    const angle = Math.atan2(dot(d, p.up), dot(d, p.side))
    if (last !== null) sum += Math.atan2(Math.sin(angle - last), Math.cos(angle - last))
    last = angle
  }
  return Math.abs(sum) / (2 * Math.PI)
}

/** The wires of a twisted cable, wound around the line that goes between them. Their ends stay where they were. */
export function twisted(paths: readonly (readonly Vec3[])[], d: number, pitch: number): Vec3[][] {
  const n = paths.length
  const lines = paths.map((p) => smoothed(p, 2))
  const reach = Math.max(...lines.map((l) => l.reduce((sum, p, i) => sum + (i ? long(sub(p, l[i - 1]!)) : 0), 0)))
  const count = Math.max(...lines.map((l) => l.length), Math.ceil((reach / pitch) * 26), 24)
  const even = lines.map((l) => resample(l, count))
  const middle = Array.from({ length: count }, (_, i) => times(1 / n, even.reduce<Vec3>((s, l) => add(s, l[i]!), [0, 0, 0])))
  const frames = framesOf(middle)
  const total = frames.at(-1)!.far
  const lead = Math.min(total * 0.3, Math.max(8, 6 * d))
  const r = (n === 1 ? 0 : d / 2 / Math.sin(Math.PI / n)) * 1.03
  // Each one leaves from the side it comes from and arrives on the side it goes to: the turns, and the sense they follow each other in, that
  // move them the least at the two ends. In between, whole turns.
  const place = (w: number, turn: number, sense: number): Vec2 => [r * Math.cos(turn + (sense * 2 * Math.PI * w) / n), r * Math.sin(turn + (sense * 2 * Math.PI * w) / n)]
  const seen = (i: number): Vec2[] => even.map((l) => [dot(sub(l[i]!, middle[i]!), frames[i]!.side), dot(sub(l[i]!, middle[i]!), frames[i]!.up)])
  const fit = (pins: Vec2[], sense: number): { turn: number; cost: number } => {
    const [c, k] = pins.reduce(([x, y], p, w) => { const q = place(w, 0, sense); return [x + p[0] * q[0] + p[1] * q[1], y + p[1] * q[0] - p[0] * q[1]] }, [0, 0])
    const turn = Math.atan2(k!, c!)
    return { turn, cost: pins.reduce((sum, p, w) => { const q = place(w, turn, sense); return sum + (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 }, 0) }
  }
  const [first, last] = [seen(0), seen(count - 1)]
  const best = [1, -1].map((sense) => ({ sense, a: fit(first, sense), b: fit(last, sense) })).reduce((x, y) => (y.a.cost + y.b.cost < x.a.cost + x.b.cost - 1e-9 ? y : x))
  const rest = best.b.turn - best.a.turn
  const turns = rest + 2 * Math.PI * Math.round((total - lead) / pitch - rest / (2 * Math.PI))
  const out = even.map((l, w) => l.map((p, i) => {
    const f = frames[i]!
    const near = Math.min(f.far, total - f.far) / lead
    const k = near >= 1 ? 1 : near * near * (3 - 2 * near)
    const [x, y] = place(w, best.a.turn + turns * Math.max(0, Math.min(1, (f.far - lead / 2) / (total - lead))), best.sense)
    const wound = add(f.at, add(times(x, f.side), times(y, f.up)))
    return add(times(1 - k, p), times(k, wound))
  }))
  // On the way from their pins to the bundle they may pass too near: they push each other away. Not at the very ends.
  for (let i = 1; i < count - 1; i++) {
    for (let again = 0; again < 4; again++) {
      for (let a = 0; a < n; a++) {
        for (let b = a + 1; b < n; b++) {
          const gap = sub(out[b]![i]!, out[a]![i]!)
          const lack = d * 1.02 - long(gap)
          if (lack <= 0) continue
          const push = times(lack / 2, long(gap) > 1e-6 ? unit(gap) : frames[i]!.side)
          out[a]![i] = sub(out[a]![i]!, push)
          out[b]![i] = add(out[b]![i]!, push)
        }
      }
    }
  }
  return out
}

function resample(line: readonly Vec3[], count: number): Vec3[] {
  const far = [0]
  for (let i = 1; i < line.length; i++) far.push(far[i - 1]! + long(sub(line[i]!, line[i - 1]!)))
  let i = 0
  return Array.from({ length: count }, (_, k) => {
    const want = (far.at(-1)! * k) / (count - 1)
    while (i < line.length - 2 && far[i + 1]! < want) i++
    const u = Math.max(0, Math.min(1, (want - far[i]!) / (far[i + 1]! - far[i]! || 1)))
    return add(times(1 - u, line[i]!), times(u, line[i + 1]!))
  })
}

const SHEATH = ink('#ffffff', 0.42, 0, 1)
const CUT = ink('#ffffff', 0.7, 0, 1)
const COPPER = ink('#d8a06a', 0.32, 1)
/** What is bare at the end of a wire that is soldered. */
const BARE_MM = 1.1

/** A tube. `bare`: how much of each end is without insulation. Answers its length. */
export function drawTube(s: Solid, line: readonly Vec3[], d: number, sides: number, bare: Vec2 = [0, 0]): number {
  const frames = framesOf(line)
  const total = frames.at(-1)!.far
  const ring = (f: Frame, r: number, k = SHEATH, normal?: Vec3): number => {
    const first = s.vertices
    for (let i = 0; i <= sides; i++) {
      const t = (2 * Math.PI * i) / sides
      const n = add(times(Math.cos(t), f.side), times(Math.sin(t), f.up))
      s.vertex(...add(f.at, times(r, n)), ...(normal ?? n), k, f.far)
    }
    return first
  }
  const join = (a: number, b: number): void => { for (let i = 0; i < sides; i++) s.quad(a + i, a + i + 1, b + i + 1, b + i) }
  // The insulation, from cut to cut; and what comes out of it.
  const cutAt = (far: number): Frame => {
    const i = Math.max(1, frames.findIndex((f) => f.far >= far))
    const [p, q] = [frames[i - 1]!, frames[i]!]
    const u = (far - p.far) / (q.far - p.far || 1)
    return { ...q, at: add(times(1 - u, p.at), times(u, q.at)), far }
  }
  const [a, b] = [Math.min(bare[0], total * 0.2), total - Math.min(bare[1], total * 0.2)]
  const body = [a > 0 ? cutAt(a) : frames[0]!, ...frames.filter((f) => f.far > a + 1e-3 && f.far < b - 1e-3), b < total ? cutAt(b) : frames.at(-1)!]
  let last = -1
  for (const f of body) {
    const now = ring(f, d / 2)
    if (last >= 0) join(last, now)
    last = now
  }
  for (const [f, sign] of [[body[0]!, -1], [body.at(-1)!, 1]] as const) {
    const n = times(sign, f.along)
    const [outer, inner] = [ring(f, d / 2, CUT, n), ring(f, 0, CUT, n)]
    if (sign > 0) join(outer, inner)
    else join(inner, outer)
  }
  if (a > 0) join(ring(frames[0]!, d * 0.34, COPPER), ring(body[0]!, d * 0.34, COPPER))
  if (b < total) join(ring(body.at(-1)!, d * 0.34, COPPER), ring(frames.at(-1)!, d * 0.34, COPPER))
  return total
}

/** One end of a cable on a connector. */
export interface Plug { component: string; connector: string; wires: string[] }
export interface CablesDrawn {
  solid: Solid
  /** The columns of the table: first the wires, in the order of the design, and then the plugs. */
  wires: { id: string; net: string; from: string; to: string; length: number }[]
  plugs: Plug[]
}

export function drawCables(design: Design, parts: Record<string, Part>): CablesDrawn {
  const solid = new Solid()
  const components = new Map(design.components.map((c) => [c.id, c]))
  const connectorOf = (id: string): { k: Connector; part: Part } | null => {
    const [component, pin] = splitPin(id)
    const part = own(parts, components.get(component)?.part ?? '')
    const way = wayOf(pin)
    const k = way && part?.connectors.find((x) => x.id === way[0])
    return k && part ? { k, part } : null
  }
  const paths = new Map(design.wires.map((w) => [w.id, w.path_mm]))
  for (const cable of design.cables.filter((c) => c.twisted)) {
    const mine = design.wires.filter((w) => w.cable === cable.id && w.path_mm.length >= 2)
    if (mine.length < 2 || !sameWay(mine)) continue
    const d = Math.max(...mine.map((w) => w.d_mm))
    if (turnsOf(mine[0]!.path_mm, mine[1]!.path_mm) >= 0.7) continue // they are wound already
    twisted(mine.map((w) => w.path_mm), d, 14 * d).forEach((p, i) => paths.set(mine[i]!.id, p))
  }
  const plugs = new Map<string, Plug & { ends: End[]; k: Connector; part: Part }>()
  const wires = design.wires.map((w, row) => {
    const path = paths.get(w.id)!
    const line = smoothed(path, Math.max(0.8, w.d_mm * 0.7))
    const ends = [w.from, w.to].map((id) => connectorOf(id)) as [ReturnType<typeof connectorOf>, ReturnType<typeof connectorOf>]
    solid.owner = row
    const soldered = (e: ReturnType<typeof connectorOf>): number => (e && /^pads/.test(e.k.family) ? BARE_MM + w.d_mm * 0.35 : 0)
    const length = line.length > 1 ? drawTube(solid, line, w.d_mm, w.d_mm >= 3 ? 20 : w.d_mm >= 1.6 ? 14 : 10, [soldered(ends[0]), soldered(ends[1])]) : 0
    ;[w.from, w.to].forEach((id, i) => {
      const e = ends[i]
      if (!e || line.length < 2) return
      const [component, pin] = splitPin(id)
      const [connector, way] = wayOf(pin)!
      const place = frameOf(components.get(component)!)
      const out = e.k.out
      const m = place.elements
      const world: Vec3 = [0, 1, 2].map((r) => m[r]! * out[0] + m[r + 4]! * out[1] + m[r + 8]! * out[2]) as Vec3
      const key = `${component}:${connector}`
      const plug = plugs.get(key) ?? { component, connector, wires: [], ends: [], k: e.k, part: e.part }
      plug.wires.push(w.id)
      if (!plug.ends.some((x) => x.way === way)) plug.ends.push({ way, d: w.d_mm, awg: w.awg, owner: row, straight: straightRun(i ? [...line].reverse() : line, world, Math.max(0.5, w.d_mm * 0.35)) })
      plugs.set(key, plug)
    })
    return { id: w.id, net: w.net, from: w.from, to: w.to, length }
  })
  ;[...plugs.values()].forEach((p, i) => {
    const board = p.part.board
    const standing = Math.abs(p.k.out[2]) > 0.5
    const high = board && standing ? (p.k.out[2] > 0 ? p.k.at[2] : -p.k.at[2] - board.thickness_mm) : null
    solid.placed(frameOf(components.get(p.component)!).multiply(mouthOf(p.k)), () => drawPlug(solid, p.k, p.ends, design.wires.length + i, high))
  })
  return { solid, wires, plugs: [...plugs.values()].map(({ component, connector, wires: w }) => ({ component, connector, wires: w })) }
}

/** The wires of a cable go from the same place to the same place, and start on the same side. */
function sameWay(wires: readonly Wire[]): boolean {
  const [from, to] = [splitPin(wires[0]!.from)[0], splitPin(wires[0]!.to)[0]]
  return wires.every((w) => splitPin(w.from)[0] === from && splitPin(w.to)[0] === to)
}

/** Where a pin of a connector is, in the frame of its part; null if it is not of one. */
export function pinPlace(part: Part, pin: string): { k: Connector; at: Vec3 } | null {
  const w = wayOf(pin)
  const k = w && part.connectors.find((x) => x.id === w[0])
  if (!w || !k) return null
  const e = mouthOf(k).elements
  const [x, y, z] = wayAt(k, w[1])
  return { k, at: [0, 1, 2].map((r) => e[r]! * x + e[r + 4]! * y + e[r + 8]! * z + e[r + 12]!) as Vec3 }
}
