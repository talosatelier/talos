// The moves of an operation as the viewer needs them: when each one happens, where the tool is at a given moment and which lines
// have already been run. Without a screen; it has to hold hundreds of thousands of moves.

import type { Vec3 } from './types.ts'

/** Rows of `kind` (0 rapid, 1 feed), `x`, `y`, `z` where it gets to (`readMoves`), with the minute at which it gets there. */
export interface Track { moves: Float32Array; at: Float64Array; total: number }
export interface Feeds { feed: number; plunge: number; rapid: number }

/** `times`: what the plan says that cutting and rapids take in all; the moves share it out by their length and feed. */
export function trackOf(moves: Float32Array, feeds: Feeds, times: { cut: number; rapid: number } | null): Track {
  const n = moves.length / 4
  const [feed, plunge, rapid] = [feeds.feed || 1000, feeds.plunge || feeds.feed || 1000, feeds.rapid || 3000]
  const at = new Float64Array(n)
  const sum = [0, 0]
  for (let i = 1; i < n; i++) {
    const o = i * 4
    const dz = moves[o + 3]! - moves[o - 1]!
    const flat = Math.hypot(moves[o + 1]! - moves[o - 3]!, moves[o + 2]! - moves[o - 2]!)
    const cuts = moves[o] === 1
    const t = Math.hypot(flat, dz) / (!cuts ? rapid : -dz > flat ? plunge : feed)
    at[i] = t
    sum[cuts ? 1 : 0]! += t
  }
  const scale = [times && times.rapid > 0 && sum[0]! > 0 ? times.rapid / sum[0]! : 1, times && times.cut > 0 && sum[1]! > 0 ? times.cut / sum[1]! : 1]
  for (let i = 1; i < n; i++) at[i] = at[i - 1]! + at[i]! * scale[moves[i * 4]!]!
  return { moves, at, total: at[n - 1] ?? 0 }
}

/** The last move already finished at that minute. */
export function rowAt({ at }: Track, minute: number): number {
  let [lo, hi] = [0, at.length - 1]
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (at[mid]! <= minute) lo = mid
    else hi = mid - 1
  }
  return lo
}

const place = (m: Float32Array, row: number): Vec3 => [m[row * 4 + 1]!, m[row * 4 + 2]!, m[row * 4 + 3]!]

export function pointAt(track: Track, minute: number): Vec3 {
  const i = rowAt(track, minute)
  const a = place(track.moves, i)
  if (minute < 0 || i + 1 >= track.at.length) return a
  const b = place(track.moves, i + 1)
  const f = (minute - track.at[i]!) / (track.at[i + 1]! - track.at[i]!)
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]
}

/** The minute at which it goes closest to a point. */
export function nearestTime({ moves, at }: Track, [px, py, pz]: Vec3): number {
  let [best, minute] = [Infinity, 0]
  for (let i = 1; i < at.length; i++) {
    const o = i * 4
    const [ax, ay, az] = [moves[o - 3]!, moves[o - 2]!, moves[o - 1]!]
    const [dx, dy, dz] = [moves[o + 1]! - ax, moves[o + 2]! - ay, moves[o + 3]! - az]
    const l = dx * dx + dy * dy + dz * dz
    const f = l === 0 ? 0 : Math.min(1, Math.max(0, ((px - ax) * dx + (py - ay) * dy + (pz - az) * dz) / l))
    const d = (ax + dx * f - px) ** 2 + (ay + dy * f - py) ** 2 + (az + dz * f - pz) ** 2
    if (d < best) [best, minute] = [d, at[i - 1]! + (at[i]! - at[i - 1]!) * f]
  }
  return minute
}

/** Pairs of points, and the move each pair is of; `rapidDistance` goes along the whole of them, so that the dashes do not start again at each one. */
export interface Lines { cut: Float32Array; cutRows: Uint32Array; rapid: Float32Array; rapidRows: Uint32Array; rapidDistance: Float32Array }

export function linesOf(moves: Float32Array): Lines {
  const n = moves.length / 4
  const goes = (o: number) => moves[o + 1] !== moves[o - 3] || moves[o + 2] !== moves[o - 2] || moves[o + 3] !== moves[o - 1]
  const count = [0, 0]
  for (let i = 1; i < n; i++) if (goes(i * 4)) count[moves[i * 4]!]!++
  const points = count.map((c) => new Float32Array(c * 6))
  const rows = count.map((c) => new Uint32Array(c))
  const rapidDistance = new Float32Array(count[0]! * 2)
  const put = [0, 0]
  let run = 0
  for (let i = 1; i < n; i++) {
    const o = i * 4
    if (!goes(o)) continue
    const kind = moves[o]!
    const k = put[kind]!++
    points[kind]!.set([moves[o - 3]!, moves[o - 2]!, moves[o - 1]!, moves[o + 1]!, moves[o + 2]!, moves[o + 3]!], k * 6)
    rows[kind]![k] = i
    if (kind === 0) {
      rapidDistance[k * 2] = run
      run += Math.hypot(moves[o + 1]! - moves[o - 3]!, moves[o + 2]! - moves[o - 2]!, moves[o + 3]! - moves[o - 1]!)
      rapidDistance[k * 2 + 1] = run
    }
  }
  return { cut: points[1]!, cutRows: rows[1]!, rapid: points[0]!, rapidRows: rows[0]!, rapidDistance }
}

/** How many lines are of moves up to `row`, it included. `rows` goes up. */
export function countUpTo(rows: Uint32Array, row: number): number {
  let [lo, hi] = [0, rows.length]
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (rows[mid]! <= row) lo = mid + 1
    else hi = mid
  }
  return lo
}
