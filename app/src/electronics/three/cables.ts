// The wires: a smooth tube along the path of each one, as thick as its insulation, with its plugs. They all go in one mesh: what changes
// (which are seen, which are lit, where their ends have moved to) is in a small table, a column for each wire and each plug.

import { Vector3 } from 'three'
import type { Connector, Design, Part, Vec2, Vec3, Wire } from '../types.ts'
import { own } from './colours.ts'
import { drawPlug, groundOf, seatOf, type End } from './connectors.ts'
import { frameOf, mouthOf, splitPin, wayAt, wayOf } from './places.ts'
import type { Remark } from './remarks.ts'
import { ink, Solid } from './solid.ts'

const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const times = (k: number, a: Vec3): Vec3 => [k * a[0], k * a[1], k * a[2]]
const dot = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
const long = (a: Vec3): number => Math.hypot(...a)
const unit = (a: Vec3): Vec3 => times(1 / (long(a) || 1), a)

/** The points of a path without those that are on top of the one before. Less than two: it has not been traced. */
export function traced(path: readonly Vec3[]): Vec3[] {
  const out: Vec3[] = []
  for (const p of path) if (out.length === 0 || long(sub(p, out.at(-1)!)) > 1e-4) out.push(p)
  return out
}

/**
 * The path of a wire from its `from` to its `to`: who writes a design may have begun it at either one. By where its two contacts are, as the rule
 * that looks at its ends does (`ends_at`, in `harness.py`); null, one that is not known.
 */
export function forward(path: readonly Vec3[], from: Vec3 | null, to: Vec3 | null): readonly Vec3[] {
  const [first, last] = [path[0], path.at(-1)]
  if (!first || !last) return path
  const off = (a: Vec3, b: Vec3): number => Math.max(from ? long(sub(a, from)) : 0, to ? long(sub(b, to)) : 0)
  return off(first, last) <= off(last, first) ? path : [...path].reverse()
}

/** The line through the points, smooth, with a point at least every `step` where it bends and fewer where it goes straight. It goes through them all. */
export function smoothed(path: readonly Vec3[], step: number): Vec3[] {
  const clean = traced(path)
  if (clean.length < 3) return clean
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
  // Two paths of thousands of points: each one is looked for near where the last one was, and not in the whole of the other wire.
  const reach = a.length * b.length > 1e6 ? 64 + 4 * Math.ceil(b.length / a.length) : b.length
  let here = -1
  for (const p of f) {
    let best = Infinity
    const [from, to] = here < 0 ? [0, b.length] : [Math.max(0, here - reach), Math.min(b.length, here + reach + 1)]
    for (let i = from; i < to; i++) {
      const off = long(sub(b[i]!, p.at))
      if (off < best) [best, here] = [off, i]
    }
    const near = b[here]!
    const d = sub(near, p.at)
    const angle = Math.atan2(dot(d, p.up), dot(d, p.side))
    if (last !== null) sum += Math.atan2(Math.sin(angle - last), Math.cos(angle - last))
    last = angle
  }
  return Math.abs(sum) / (2 * Math.PI)
}

/** How many points are drawn in each turn of a wire around the others. */
const PER_TURN = 26
const lengthOf = (l: readonly Vec3[]): number => l.reduce((sum, p, i) => sum + (i ? long(sub(p, l[i - 1]!)) : 0), 0)
/** How many points all the wires of a cable need to be drawn wound. */
export const pointsToWind = (paths: readonly (readonly Vec3[])[], pitch: number): number => paths.length * Math.max(...paths.map((p) => p.length), Math.ceil((Math.max(...paths.map(lengthOf)) / pitch) * PER_TURN))

/** The wires of a twisted cable, wound around the line that goes between them. Their ends stay where they were. */
export function twisted(paths: readonly (readonly Vec3[])[], d: number, pitch: number): Vec3[][] {
  const n = paths.length
  const lines = paths.map((p) => smoothed(p, 2))
  const reach = Math.max(...lines.map(lengthOf))
  const count = Math.max(...lines.map((l) => l.length), Math.ceil((reach / pitch) * PER_TURN), 24)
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

/** One end of a cable on a connector. `from`, `until`: its triangles. */
export interface Plug { component: string; connector: string; wires: string[]; from: number; until: number }
export interface CablesDrawn {
  solid: Solid
  /** What is not drawn as the design says it. */
  said: Remark[]
  /** The columns of the table: first the wires, in the order of the design, and then the plugs. `path`: as it is in the design, from its `from` to its `to`. */
  wires: { id: string; net: string; from: string; to: string; length: number; path: readonly Vec3[] }[]
  plugs: Plug[]
}

/**
 * How many points are drawn at most, in the twisted cables and in the other wires. Each one is a ring of 10 to 20 sides: at the limit it is about
 * a second of work and 200 MB, and the biped of the examples, with its 98 wires, has 6,200 points. A diameter written in metres asked for
 * hundreds of thousands, and took all the memory of the page.
 */
export const MOST = { wound: 30_000, lines: 60_000 }

/** How many points each path may have so that all of them together are not over `most`: the short ones stay whole. */
export function shareOf(counts: readonly number[], most: number): number {
  let [left, still] = [most, counts.length]
  for (const n of [...counts].sort((a, b) => a - b)) {
    if (n * still > left) return Math.max(2, Math.floor(left / still))
    left -= n
    still--
  }
  return Infinity
}
const thinned = (line: Vec3[], most: number): Vec3[] => (line.length <= most ? line : Array.from({ length: most }, (_, i) => line[Math.round((i * (line.length - 1)) / (most - 1))]!))

export function drawCables(design: Design, parts: Record<string, Part>): CablesDrawn {
  const solid = new Solid()
  const said: Remark[] = []
  const components = new Map(design.components.map((c) => [c.id, c]))
  const connectorOf = (id: string): { k: Connector; part: Part } | null => {
    const [component, pin] = splitPin(id)
    const part = own(parts, components.get(component)?.part ?? '')
    const way = wayOf(pin)
    const k = way && part?.connectors.find((x) => x.id === way[0])
    return k && part ? { k, part } : null
  }
  /** Where the contact of a pin is in the assembly; null if it is not of a connector. */
  const contactOf = (id: string): Vec3 | null => {
    const [component, pin] = splitPin(id)
    const c = components.get(component)
    const part = c && own(parts, c.part)
    const place = part && pinPlace(part, pin)
    return place ? new Vector3(...place.at).applyMatrix4(frameOf(c)).toArray() : null
  }
  const paths = new Map(design.wires.map((w) => [w.id, forward(w.path_mm, contactOf(w.from), contactOf(w.to))]))
  const lines = new Map(design.wires.map((w) => [w.id, traced(paths.get(w.id)!)]))
  for (const [id, line] of lines) if (line.length < 2) said.push({ why: 'untraced', kind: 'wire', id })
  const wound = new Set<string>()
  let room = MOST.wound
  for (const cable of design.cables.filter((c) => c.twisted)) {
    const mine = design.wires.filter((w) => w.cable === cable.id && lines.get(w.id)!.length >= 2)
    if (mine.length < 2) continue
    const [{ together, back }, pitch] = [ways(mine, lines), 14 * Math.max(...mine.map((w) => w.d_mm))]
    const turned = (line: Vec3[], i: number): Vec3[] => (back[i] ? [...line].reverse() : line)
    const its = mine.map((w, i) => turned(lines.get(w.id)!, i))
    const need = pointsToWind(its, pitch)
    if (need <= MOST.wound && turnsOf(its[0]!, its[1]!) >= 0.7) continue // they are wound already
    if (!together || need > room) {
      said.push({ why: 'untwisted', kind: 'cable', id: cable.id })
      continue
    }
    try {
      twisted(its, pitch / 14, pitch).forEach((p, i) => { lines.set(mine[i]!.id, turned(p, i)); wound.add(mine[i]!.id) })
      room -= need
    } catch {
      said.push({ why: 'untwisted', kind: 'cable', id: cable.id })
    }
  }
  // Those that are not wound share what there is; one of those would be another thing with less points. Before and after they are smoothed.
  const plain = design.wires.filter((w) => !wound.has(w.id))
  const cut = new Set<string>()
  const share = (): void => {
    const most = shareOf(plain.map((w) => lines.get(w.id)!.length), MOST.lines)
    for (const w of plain) {
      const line = lines.get(w.id)!
      if (line.length > most) { lines.set(w.id, thinned(line, most)); cut.add(w.id) }
    }
  }
  share()
  for (const w of design.wires) lines.set(w.id, smoothed(lines.get(w.id)!, Math.max(0.8, w.d_mm * 0.7)))
  share()
  for (const id of cut) said.push({ why: 'thinned', kind: 'wire', id })
  const plugs = new Map<string, Plug & { ends: End[]; k: Connector; part: Part }>()
  const wires = design.wires.map((w, row) => {
    const line = lines.get(w.id)!
    const ends = [w.from, w.to].map((id) => connectorOf(id)) as [ReturnType<typeof connectorOf>, ReturnType<typeof connectorOf>]
    solid.owner = row
    const soldered = (e: ReturnType<typeof connectorOf>): number => (e && /^pads/.test(e.k.family) ? BARE_MM + w.d_mm * 0.35 : 0)
    let length = 0
    if (line.length > 1 && !solid.attempt(() => { length = drawTube(solid, line, w.d_mm, w.d_mm >= 3 ? 20 : w.d_mm >= 1.6 ? 14 : 10, [soldered(ends[0]), soldered(ends[1])]) })) said.push({ why: 'failed', kind: 'wire', id: w.id })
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
      const plug = plugs.get(key) ?? { component, connector, wires: [], from: 0, until: 0, ends: [], k: e.k, part: e.part }
      plug.wires.push(w.id)
      if (!plug.ends.some((x) => x.way === way)) plug.ends.push({ way, d: w.d_mm, awg: w.awg, owner: row, straight: straightRun(i ? [...line].reverse() : line, world, Math.max(0.5, w.d_mm * 0.35)), run: i ? length : 0 })
      plugs.set(key, plug)
    })
    return { id: w.id, net: w.net, from: w.from, to: w.to, length, path: paths.get(w.id)! }
  })
  ;[...plugs.values()].forEach((p, i) => {
    const board = p.part.board
    const seat = board && seatOf(p.k, board)
    const high = seat && !seat.lies ? seat.high : null
    const place = frameOf(components.get(p.component)!).multiply(mouthOf(p.k))
    p.from = solid.triangles
    if (!solid.attempt(() => solid.placed(place, () => drawPlug(solid, p.k, p.ends, design.wires.length + i, high, groundOf(p.part, p.k), !board, seat?.high)))) said.push({ why: 'failed', kind: 'connector', id: `${p.component}:${p.connector}` })
    p.until = solid.triangles
  })
  return { solid, said, wires, plugs: [...plugs.values()].map(({ ends: _, k: __, part: ___, ...p }) => p) }
}

/**
 * How the wires of a cable go, against the first one. `back`: those that are written the other way round, from its last end to its first; by the
 * components they are on or, if they go from one to itself, by which ends are the nearer ones. `together`: all of them go from the same component to the same one.
 */
function ways(wires: readonly Wire[], lines: ReadonlyMap<string, Vec3[]>): { together: boolean; back: boolean[] } {
  const [ends, line] = [wires.map((w) => [splitPin(w.from)[0], splitPin(w.to)[0]] as const), wires.map((w) => lines.get(w.id)!)]
  const [from, to] = ends[0]!
  const apart = (a: Vec3[], b: Vec3[]): number => long(sub(a[0]!, b[0]!)) + long(sub(a.at(-1)!, b.at(-1)!))
  const nearer = (l: Vec3[]): boolean => apart(line[0]!, [...l].reverse()) < apart(line[0]!, l)
  return {
    together: ends.every(([a, b]) => (a === from && b === to) || (a === to && b === from)),
    back: ends.map(([a, b], i) => (from !== to && a === from && b === to ? false : from !== to && a === to && b === from ? true : nearer(line[i]!))),
  }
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
