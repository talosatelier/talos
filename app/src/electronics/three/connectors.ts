// The connectors: the half that is soldered on the board and the one on the end of the cable, each family with its own shape. Drawn in the
// frame of the connector (`mouthOf`): its ways along X, the mouth at z = 0 and the plug coming out towards Z. No brand is written on them.
//
// Their measures are those of the drawings: the solids that come with the boards of the library (PH, ZH, GH, XT30 and XT90) and, where there is
// none, the footprints of KiCad (SH, EH, XH and XT60), which are drawn from the sheet of each maker. Not all of them: the screw terminals, the
// moulds of the USB plugs, how much is seen of each plug (`out`), the hood behind an XT60 and the groove of the plug of an XT follow no
// drawing, and the page says so (`approximate`).

import * as THREE from 'three'
import type { Connector, Part, Vec2, Vec3 } from '../types.ts'
import type { Pad } from './packages.ts'
import { own } from './colours.ts'
import { circle, ink, inset, rounded, soften, type Ink, type Solid } from './solid.ts'
import { wayAt } from './places.ts'

const CREAM = ink('#efe5c2', 0.5)
const NATURAL = ink('#f3eee0', 0.46)
const YELLOW = ink('#f7be10', 0.3)
const YELLOW_DEEP = ink('#f0b40a', 0.34)
/** The cups of the contacts of an XT, that come out behind its housing. */
const CUP = ink('#dcc58c', 0.42, 0.35)
const BLACK = ink('#17181b', 0.5)
const RUBBER = ink('#202226', 0.62)
const TIN = ink('#d3d6da', 0.3, 0.95)
const STEEL = ink('#cfd2d6', 0.25, 1)
const GOLD = ink('#e3bd62', 0.28, 1)
const BORE = ink('#2a2208', 0.7)
const GREEN = ink('#2f8055', 0.5)
const RING = ink('#ffffff', 0.45, 0, 1)
const SLEEVES: Record<'red' | 'blue' | 'yellow' | 'grey', Ink> = { grey: ink('#8d9096', 0.4), red: ink('#c8323a', 0.4), blue: ink('#2c62b8', 0.4), yellow: ink('#d8b02a', 0.4) }

/** Where a connector is soldered. `row`: from its mouth, or from its contacts if it stands up, to the row of their pads, of size `pad`; `hold`: to
 * the two that keep it down, `beside` the last contact and of size `tab`. Without them, its contacts go through the board. */
interface Pads { row: number; pad: Vec2; hold?: number; beside?: number; tab?: Vec2 }
/** `margin`: what the housing is wider than its row of contacts. `deep`: lying down, how far back it goes. `thick`: standing up, of which `front`
 * is from its contacts to the side its latch is on: up, for who looks into its mouth with way 1 on the left, and down if it is `turned`, which only
 * the EH is («Locking side» in p. 2 of its sheet, JST, 2023-12-15). `out`: how much of the plug is seen. `high`: how thick the plug is. `cheek`: how thick its
 * two ends are. `roof`: what its upper wall is like: whole with two windows, with one wide window in its mouth for the latch, or open in the
 * middle with a slot at each side. */
interface Housing { margin: number; deep: number; thick: number; front: number; out: number; high: number; pin: number; cheek: number; roof: 'windows' | 'latch' | 'open'; turned?: true; lies: Pads; stands: Pads }
const JST: Record<string, Housing> = {
  'JST-SH': { margin: 3, deep: 4.25, thick: 2.9, front: 1.45, out: 1.3, high: 1.9, pin: 0.25, cheek: 0.5, roof: 'latch', lies: { row: 4.575, pad: [0.6, 1.55], hold: 0.7, beside: 1.3, tab: [1.2, 1.8] }, stands: { row: 1.775, pad: [0.6, 1.55], hold: -0.75, beside: 1.3, tab: [1.2, 1.8] } },
  'JST-GH': { margin: 4.5, deep: 4.05, thick: 4.25, front: 2.1, out: 1.8, high: 3, pin: 0.2, cheek: 0.7, roof: 'latch', lies: { row: 4.3, pad: [0.6, 1.7], hold: 1.1, beside: 1.85, tab: [1, 2.7] }, stands: { row: 2.325, pad: [0.6, 1.7], hold: -1.025, beside: 1.85, tab: [1, 2.8] } },
  'JST-ZH': { margin: 4.5, deep: 6, thick: 3.7, front: 1.3, out: 2, high: 2.9, pin: 0.5, cheek: 1.25, roof: 'windows', lies: { row: 5.6, pad: [0.7, 2.5], hold: 1.95, beside: 1.95, tab: [1.1, 1.9] }, stands: { row: 2.4, pad: [0.7, 3.4], hold: 0.45, beside: 2.05, tab: [1.6, 2.4] } },
  'JST-PH': { margin: 5.9, deep: 7.6, thick: 5, front: 1.9, out: 2.6, high: 4.1, pin: 0.5, cheek: 1.65, roof: 'windows', lies: { row: 7.25, pad: [1, 3.5], hold: 1.5, beside: 2.35, tab: [1.5, 3.4] }, stands: { row: 2.85, pad: [1, 5.5], hold: 0.6, beside: 2.4, tab: [1.6, 3] } },
  'JST-EH': { margin: 5, deep: 8.2, thick: 3.8, front: 2.2, out: 2.8, high: 3.4, pin: 0.6, cheek: 0.7, roof: 'open', turned: true, lies: { row: 6.7, pad: [1.7, 1.95] }, stands: { row: 0, pad: [1.7, 1.95] } },
  'JST-XH': { margin: 4.9, deep: 11.5, thick: 5.75, front: 2.35, out: 3, high: 4.8, pin: 0.64, cheek: 0.8, roof: 'open', lies: { row: 9.2, pad: [1.7, 1.95] }, stands: { row: 0, pad: [1.7, 1.95] } },
}
/** Of an XT: how wide its housing is, how thick and how deep, how round its two upper edges are, and how thick its contacts are. `closed`: how much
 * of it, behind, is the hood its contacts turn down in; without one they are seen, and two ears hold it. */
const XT: Record<string, { wide: number; high: number; deep: number; round: number; pin: number; wall: number; out: number; closed: number; lies: Required<Pads> }> = {
  XT30: { wide: 9.9, high: 5, deep: 9, round: 1, pin: 2, wall: 0.5, out: 4.8, closed: 0, lies: { row: 12.95, pad: [2.55, 2.55], hold: 2.95, beside: 3, tab: [1.5, 1.5] } },
  XT60: { wide: 15.5, high: 8.1, deep: 18.2, round: 0.9, pin: 3.5, wall: 0.8, out: 7, closed: 4.5, lies: { row: 16.35, pad: [4.1, 4.1], hold: 10.35, beside: 3.15, tab: [0.9, 2] } },
  XT90: { wide: 20.8, high: 10.3, deep: 27.1, round: 0.7, pin: 3.9, wall: 1, out: 8, closed: 6.4, lies: { row: 24.6, pad: [4.9, 4.9], hold: 15.2, beside: 4, tab: [1.3, 2.6] } },
}

const family = (k: Connector): string => k.family.replace(/-\d+x\d+$/, '')
const kind = (k: Connector): 'jst' | 'xt' | 'header' | 'pads' | 'screw' | 'usb' | 'none' => {
  const f = family(k)
  if (own(JST, f)) return 'jst'
  if (own(XT, f)) return 'xt'
  if (f.startsWith('header')) return 'header'
  if (f.startsWith('pads')) return 'pads'
  if (f === 'screw') return 'screw'
  return /^(usb|micro-usb|mini-usb)/.test(f) ? 'usb' : 'none'
}

/** The only way of a connector that its part says is ground, or null: there is none, or there are several. */
export function groundOf(part: Pick<Part, 'pins'>, k: Connector): number | null {
  const ways = Array.from({ length: k.ways }, (_, i) => i + 1).filter((way) => part.pins.some((p) => p.function === 'ground' && p.id === `${k.id}.${way}`))
  return ways.length === 1 ? ways[0]! : null
}

/** Why an XT is drawn without its polarity, or null: its ways are not two in a row, or which of the two is the ground is not said. */
export const unkeyed = (part: Pick<Part, 'pins'>, k: Connector): 'unkeyed' | 'unpaired' | null =>
  kind(k) !== 'xt' ? null : k.ways !== 2 || k.rows === 2 ? 'unpaired' : groundOf(part, k) === null ? 'unkeyed' : null

/** If the shape it is drawn with follows no drawing of its maker. */
export const approximate = (k: Connector): boolean => kind(k) === 'screw' || (kind(k) === 'usb' && family(k) !== 'usb-c') || family(k) === 'XT60'

/** If nobody draws its body: not the page, that only does it on a board and of the families it knows, nor its part, with a shape where it has to be, behind its mouth. */
export function unshaped(k: Connector, { board, shapes }: Pick<Part, 'board' | 'shapes'>): boolean {
  const [what, stands] = [kind(k), Math.abs(k.out[2]) >= 0.5]
  if (/^leads/.test(k.family) || what === 'pads') return false
  if (board !== null && what !== 'none' && !(what === 'usb' && (family(k) !== 'usb-c' || stands)) && !(what === 'screw' && stands)) return false
  const behind = [1, 2, 3].map((mm) => k.at.map((v, i) => v - k.out[i]! * mm))
  return !shapes.some((s) => {
    const half = s.kind === 'box' ? s.size_mm.map((v) => Math.abs(v) / 2) : s.axis.map((a) => (Math.abs(a) * s.length_mm + Math.sqrt(Math.max(0, 1 - a * a)) * s.d_mm) / 2)
    return behind.some((p) => Math.hypot(...[0, 1, 2].map((i) => Math.max(0, Math.abs(p[i]! - s.at[i]!) - half[i]!))) <= NEAR_MM)
  })
}
/** How far from a shape something may be and still be of it. */
const NEAR_MM = 0.25

/**
 * What goes into an XT, and the hole it goes into: with the two corners cut on the side of its ground, `minus`. That is the negative pole in
 * those of Amass (XT60-M, XT30UPB-F: their footprints in KiCad), whichever way it is numbered: with it, a plug only goes in one way. If it is
 * not known which one it is, no corner is cut: a polarity made up is worse than none. `less`: how much smaller than the housing.
 */
function xtOutline(k: Connector, less: number, minus: number | null): Vec2[] {
  const { wide, high } = XT[family(k)]!
  const [x, y, cut] = [wide / 2 - less, high / 2 - less, high * 0.21]
  const side = minus === null || k.ways !== 2 ? 0 : Math.sign(wayAt(k, minus)[0])
  if (side === 0) return soften([[-x, -y], [x, -y], [x, y], [-x, y]], high * 0.08)
  const right = soften([[-x, -y], [x - cut, -y], [x, -y + cut], [x, y - cut], [x - cut, y], [-x, y]], high * 0.08)
  return side > 0 ? right : right.map(([a, b]): Vec2 => [-a, b]).reverse()
}

/** The housing that lies on a board, seen from its mouth: a block with its two upper edges round. Which way it goes is only seen in its hole. */
function xtHousing(k: Connector): Vec2[] {
  const { wide, high, round } = XT[family(k)]!
  const [x, y] = [wide / 2, high / 2]
  const arc = (from: number): Vec2[] => Array.from({ length: 6 }, (_, i): Vec2 => { const t = from + (Math.PI / 2) * (i / 5); return [Math.sign(Math.cos(from + 0.1)) * (x - round) + round * Math.cos(t), y - round + round * Math.sin(t)] })
  return [[-x, -y], [x, -y], ...arc(0), ...arc(Math.PI / 2)]
}

/** A housing: solid from `back` to `floor`, and from there to the mouth, at 0, only its walls. */
function shell(s: Solid, outline: Vec2[], hole: Vec2[], back: number, floor: number, k: Ink, inside: Ink = k): void {
  s.lid(outline, back, false, k)
  s.wall(outline, back, 0, k)
  s.lid(outline, 0, true, k, [hole])
  s.lid(hole, floor, true, inside)
  s.wall([...hole].reverse(), floor, 0, k)
}

/** A pad of a connector, in its own frame: `x` along it, and `z` towards where the plug comes out. `way`: the one of its contacts that it is of, if it is of one. */
interface Foot { x: number; z: number; w: number; h: number; round?: boolean; way?: number }

/**
 * Draws the half on the board. `high`: from the board to the middle of its contacts, or to its mouth if it stands up. `lying`: the plug goes in
 * along the board, whose top is then towards Y (the caller turns it if it has to). `flip`: turned half a turn for that. `minus`: the way that
 * is ground (`groundOf`). What is of one contact goes in the solid with its way (`Solid.of`), and what is of them all, with none.
 */
export function drawSocket(s: Solid, k: Connector, high: number, lying: boolean, flip: boolean, minus: number | null): Foot[] {
  const ways = Array.from({ length: k.ways }, (_, i) => wayAt(k, i + 1)).map(([x, y]): Vec2 => (flip ? [-x, -y] : [x, y]))
  const row = Math.max(...ways.map(([x]) => x)) * 2
  switch (kind(k)) {
    case 'jst': return jstSocket(s, JST[family(k)]!, ways, row, high, lying)
    case 'xt': return xtSocket(s, k, ways, high, lying, flip, minus)
    case 'header': return header(s, ways, high, lying)
    case 'pads': {
      const d = padOf(k)
      return ways.map(([x, y], i) => ({ x, z: y, w: d, h: d, round: true, way: i + 1 }))
    }
    case 'screw': return screws(s, k, ways, row, high, lying)
    case 'usb': return family(k) === 'usb-c' && lying ? usbC(s, high) : usbMouth(s, family(k))
    default: return []
  }
}

/** How wide the pad of a pin that goes through its board is, and a bare one, if its part does not say it. */
const PIN_PAD = 1.8
const padOf = (k: Connector): number => k.pad_mm ?? (k.ways === 1 ? 4.6 : Math.min(k.pitch_mm * 0.74, 1.9))
/** How wide the hole that is printed in a bare pad is; 0, none. */
export const holeOf = (k: Connector): number => (!bare(k) ? 0 : k.hole_mm ?? (k.ways > 1 && k.pitch_mm >= 2.5 ? 1 : 0))

/** Draws something as it is or turned half a turn around the axis its plug goes in along. */
const halfTurn = (s: Solid, turned: boolean, draw: () => void): void => (turned ? s.placed(new THREE.Matrix4().makeRotationZ(Math.PI), draw) : draw())
const rect = (x0: number, y0: number, x1: number, y1: number): Vec2[] => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
/** What is left open in the middle of an open upper wall, from its axis to each side. */
const gapOf = (h: Housing, w: number): number => Math.max(w * 0.2, w - h.margin * 0.6)
/** Half of the way a PH has for the ridge of its plug: 2.6 mm with three contacts and 3.6 with four. The others have none. */
const ridge = (h: Housing, xs: readonly number[]): number => (h.margin > 5 ? (xs.length - 0.4) / 2 : 0)

/** A contact of a connector that is drawn in one row: how far along it, and its way, or 0 if there are two in one place, that are drawn as one. */
interface Contact { x: number; way: number }
/** Those of a connector, from left to right. */
const lined = (ways: readonly Vec2[]): Contact[] =>
  ways.map(([x], i): Contact => ({ x, way: ways.some(([a], j) => j !== i && Math.abs(a - x) < 1e-6) ? 0 : i + 1 })).sort((a, b) => a.x - b.x)

/** The pads of a connector: those of its contacts, and the two that hold it. */
function soldered(p: Pads, contacts: readonly Contact[]): Foot[] {
  const round = p.tab === undefined
  const feet: Foot[] = contacts.map(({ x, way }) => ({ x, z: -p.row, w: p.pad[0], h: p.pad[1], round, way }))
  const last = Math.max(...contacts.map((c) => c.x))
  if (p.tab) for (const side of [-1, 1]) feet.push({ x: side * (last + p.beside!), z: -p.hold!, w: p.tab[0], h: p.tab[1] })
  return feet
}

/**
 * The housing of a JST, with its mouth at 0 and its upper side towards Y: from `low` to `top`, and `deep` back. `slit`: its upper wall is cut in
 * the middle from the mouth, as in the PH that stands up. The measures of each family are those of its table.
 */
function jstHousing(s: Solid, h: Housing, w: number, low: number, top: number, deep: number, xs: readonly number[], slit: number): void {
  const tall = top - low
  const wall = Math.min(0.7, tall * 0.16)
  const at = (k: number): number => low + tall * k
  if (h.roof === 'latch') {
    const holes = [rect(-w + wall * 1.3, low + wall, w - wall * 1.3, at(0.48)), rect(-w * 0.68, at(0.57), w * 0.68, at(0.88))]
    s.prism(rounded(w * 2, tall, 0.12, 2).map(([x, y]): Vec2 => [x, y + (low + top) / 2]), -deep * 0.72, 0, 0, CREAM, holes)
    s.block([-w, low, -deep], [w, at(0.54), -deep * 0.7], 0.08, CREAM)
    return
  }
  const [rear, slot] = [-deep * 0.79, Math.min(1.9, deep * 0.25)]
  s.block([-w, low, rear], [w, low + wall, 0], 0, CREAM)
  const under = h.roof === 'open' ? top : top - wall * 0.69
  s.block([-w, low, rear], [w, under, rear + wall * 1.6], 0, CREAM)
  for (const x of [-1, 1]) {
    const side = (y0: number, y1: number, z0: number, z1: number): void => s.block([x * (w - Math.min(0.7, h.cheek * 0.55)), y0, z0], [x * w, y1, z1], 0, CREAM)
    side(low, under, rear, -slot)
    side(low, at(0.47), -slot, -0.15)
    side(at(0.62), under, -slot, 0)
    s.block([x * (w - h.cheek * 0.6), low, -deep], [x * w, at(0.5), rear + 0.05], 0, CREAM)
  }
  if (h.roof === 'open') {
    const gap = gapOf(h, w)
    s.block([-w, top - wall, rear], [w, top, -deep * 0.5], 0, CREAM)
    for (const x of [-1, 1]) { // the flap, and the slot between it and the side
      s.block([x * gap, top - wall, -deep * 0.51], [x * Math.max(gap + 0.2, w - wall - 0.65), top, 0], 0, CREAM)
      s.block([x * gap, top - wall, -deep * 0.13], [x * w, top, 0], 0, CREAM)
    }
    // The ribs of its back, between contact and contact.
    xs.slice(1).forEach((x, i) => { const m = (x + xs[i]!) / 2; s.block([m - 0.2, low, rear - 0.28], [m + 0.2, at(0.86), rear + 0.05], 0, CREAM) })
    return
  }
  // Its upper wall, whole but for two windows near its ends; and inside, what fills them and leaves only the way of the plug.
  const [inner, outer] = [w - tall * 0.48, w - tall * 0.31]
  const [from, to] = [deep * 0.27, deep * 0.55]
  const key = ridge(h, xs)
  const back = -rear
  const cut: Vec2[] = slit > 0 ? [[slit, 0], [slit, deep * 0.52], [-slit, deep * 0.52], [-slit, 0]] : []
  s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2), () => s.prism([[w, 0], [w, back], [-w, back], [-w, 0], ...[...cut].reverse()], top - wall * 0.7, top, 0, CREAM, [rect(inner, from, outer, to), rect(-outer, from, -inner, to)]))
  for (const x of [-1, 1]) {
    s.block([x * (w - h.cheek), low, rear], [x * (w - h.cheek * 0.5), under, -0.02], 0, CREAM)
    if (key > 0 && key < w - h.cheek) s.block([x * key, top - wall * 1.6, rear], [x * (w - h.cheek + 0.05), top - wall * 0.6, -0.02], 0, CREAM)
  }
}

/** How high the housing of one that lies goes over its contacts, that are at `high` from the board. */
const roofOf = (h: Housing, high: number): number => (h.roof === 'latch' ? 4.25 * (h.margin / 4.5) - high : high * 0.98)

function jstSocket(s: Solid, h: Housing, ways: Vec2[], row: number, high: number, lying: boolean): Foot[] {
  const w = row / 2 + h.margin / 2
  const contacts = lined(ways)
  const xs = contacts.map((c) => c.x)
  if (lying) {
    const feet = soldered(h.lies, contacts)
    jstHousing(s, h, w, -high, roofOf(h, high), h.deep, xs, 0)
    for (const f of feet.slice(xs.length)) s.block([f.x - Math.sign(f.x) * 0.3, -high, f.z - h.lies.tab![1] * 0.36], [Math.sign(f.x) * (w + 0.02), -high + 0.3, f.z + h.lies.tab![1] * 0.36], 0.04, TIN)
    const back = -h.deep * (h.roof === 'latch' ? 1 : 0.79)
    for (const { x, way } of contacts) {
      s.of(way, () => {
        s.box([x, 0, -h.deep * 0.45], [h.pin, h.pin, h.deep * 0.62], 0.04, TIN)
        if (!h.lies.tab) return // they go down through the board
        s.block([x - h.pin / 2, -high + 0.05, back - 0.25], [x + h.pin / 2, -high * 0.3, back + 0.02], 0.03, TIN)
        s.block([x - h.pin / 2, -high + 0.02, -h.lies.row - h.lies.pad[1] * 0.38], [x + h.pin / 2, -high + 0.24, back], 0.03, TIN)
      })
    }
    return feet
  }
  const [near, far] = [h.front - h.thick, h.front]
  halfTurn(s, h.turned === true, () => jstHousing(s, h, w, near, far, high / 0.79, xs, ridge(h, xs))) // what there is behind its back is, standing up, under the board
  const feet = soldered(h.stands, contacts)
  for (const { x, way } of contacts) {
    s.of(way, () => {
      s.box([x, 0, -high * 0.45], [h.pin, h.pin, high * 0.5], 0.04, TIN)
      if (h.stands.tab) s.block([x - h.pin / 2, -h.stands.row - h.stands.pad[1] * 0.3, -high + 0.02], [x + h.pin / 2, near + 0.1, -high + 0.24], 0.03, TIN)
    })
  }
  for (const f of feet.slice(xs.length)) s.block([f.x - Math.sign(f.x) * 0.3, f.z - h.stands.tab![1] * 0.36, -high], [Math.sign(f.x) * (w + 0.02), f.z + h.stands.tab![1] * 0.36, -high + 0.3], 0.04, TIN)
  return feet
}

function xtSocket(s: Solid, k: Connector, ways: Vec2[], high: number, lying: boolean, flip: boolean, minus: number | null): Foot[] {
  const x = XT[family(k)]!
  const turned = (o: Vec2[]): Vec2[] => (flip ? o.map(([a, b]): Vec2 => [-a, -b]) : o)
  const hole = turned(xtOutline(k, x.wall, minus))
  if (!lying) { // the one with holes, standing up on its foot
    const [bore, foot] = [x.pin * 0.72, -high + Math.min(3.4, high * 0.4)]
    s.prism(turned(xtOutline(k, -0.1, minus)), -high, foot, 0.12, YELLOW)
    s.prism(hole, foot - 0.05, 0, 0.12, YELLOW, ways.map(([a, b]) => circle(a, b, bore, 20)), YELLOW)
    ways.forEach(([a, b], i) => s.of(i + 1, () => s.moved(a, b, 0, () => s.lathe([[bore * 0.98, -0.25], [bore * 0.72, -0.3], [bore * 0.72, -high * 0.36]], 20, GOLD))))
    return ways.map(([a, b], i) => ({ x: a, z: b, w: x.pin * 1.9, h: x.pin * 1.9, round: true, way: i + 1 }))
  }
  // Lying down: its shell, with the two pins in it, and what holds it to the board.
  const up = x.high / 2 - high
  const contacts = lined(ways)
  const feet = soldered(x.lies, contacts)
  const rear = -(x.deep - x.closed)
  s.moved(0, up, 0, () => {
    shell(s, xtHousing(k), hole, rear, -Math.min(x.deep * 0.68, 15), YELLOW, BORE)
    if (x.closed) hood(s, xtHousing(k), rear, x.closed, x.high, YELLOW)
  })
  for (const f of feet) f.round = f.w === f.h
  const wide = x.wide / 2
  for (const c of contacts) s.of(c.way, () => s.moved(c.x, 0, 0, () => s.cylinder(x.pin / 2, -Math.min(x.deep * 0.7, 15.2), -x.deep * 0.1, 0.3, 20, GOLD)))
  if (x.closed) {
    for (const f of feet.slice(ways.length)) s.block([Math.sign(f.x) * (wide - x.wall + 0.05), -high, f.z - 0.5], [Math.sign(f.x) * (wide + 0.03), x.high - high - 1, f.z + 0.5], 0.05, TIN)
    return feet
  }
  for (const c of contacts) {
    // The barrel of each contact, that comes out behind, and its leg, bent down into the board.
    const [r, leg] = [x.pin * 0.625, x.pin / 2]
    s.of(c.way, () => {
      s.placed(new THREE.Matrix4().makeRotationX(Math.PI).setPosition(c.x, 0, -x.deep + 0.05), () => s.lathe([[r, 0], [r, 1.9], [r - 0.12, 2.05], [leg, 2.05], [leg, x.lies.row - x.deep]], 24, CUP))
      s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(c.x, 0, -x.lies.row), () => s.lathe([[leg, -high], [leg, 0], [leg * 0.92, leg * 0.38], [leg * 0.71, leg * 0.71], [leg * 0.38, leg * 0.92], [0, leg]], 24, CUP))
    })
  }
  for (const f of feet.slice(ways.length)) { // its two ears, each with its pin
    const side = Math.sign(f.x)
    const [from, to] = [wide - 0.1, x.wide * 0.672]
    const ear: Vec2[] = soften([[side * from, -1.25], [side * to, -1.25], [side * to, 1.25], [side * from, 1.25]], 0.85, 4).map(([a, b]): Vec2 => [a, b])
    s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(0, -high, f.z), () => {
      s.prism(side > 0 ? ear : [...ear].reverse(), 0, x.high * 0.7, 0.12, YELLOW)
      s.moved(f.x, 0, x.high * 0.7, () => s.cylinder(0.45, -0.2, 0.012, 0, 16, TIN))
    })
  }
  return feet
}

/** What closes an XT behind: its housing going on, round above and at its two ends. */
function hood(s: Solid, outline: Vec2[], from: number, long: number, high: number, k: Ink): void {
  const steps = 10
  const wide = Math.max(...outline.map(([x]) => x))
  const ring = (u: number): Vec3[] => {
    const less = 1 - Math.sqrt(Math.max(0, 1 - u * u * 0.92))
    return outline.map(([x, y]): Vec3 => [x * (1 - (less * 3.5 * 1.4) / wide / 1.02), y > 0 ? y - less * high * 0.56 : y, from - long * u])
  }
  for (let i = 0; i < steps; i++) {
    const [a, b] = [ring(i / steps), ring((i + 1) / steps)]
    a.forEach((p, j) => {
      const n = (j + 1) % a.length
      const [q, r, t] = [a[n]!, b[n]!, b[j]!]
      const normal = new THREE.Vector3().subVectors(new THREE.Vector3(...t), new THREE.Vector3(...p)).cross(new THREE.Vector3().subVectors(new THREE.Vector3(...q), new THREE.Vector3(...p))).normalize()
      s.face([p, t, r, q], normal.toArray() as Vec3, k)
    })
  }
  s.lid(ring(1).map(([x, y]): Vec2 => [x, y]), from - long, false, k)
}

/** Pins of a square section. Lying down (PinHeader_1x03_P2.54mm_Horizontal of KiCad), 6 mm of them, their plastic and the elbow, one row behind the other. */
function header(s: Solid, ways: Vec2[], high: number, lying: boolean): Foot[] {
  if (lying) {
    const rows = [...new Set(ways.map(([, y]) => y))].sort((a, b) => a - b)
    return ways.map(([x, y], i) => {
      const back = -10.04 - 2.54 * rows.indexOf(y)
      s.of(i + 1, () => {
        s.box([x, y, -7.27], [2.52, 2.52, 2.54], 0.28, BLACK)
        s.block([x - 0.32, y - 0.32, back - 0.32], [x + 0.32, y + 0.32, 0], 0.14, GOLD)
        s.block([x - 0.32, -high, back - 0.32], [x + 0.32, y, back + 0.32], 0.1, GOLD)
      })
      return { x, z: back, w: PIN_PAD, h: PIN_PAD, round: true, way: i + 1 }
    })
  }
  const foot = Math.min(2.5, high * 0.4)
  return ways.map(([x, y], i) => {
    s.of(i + 1, () => {
      s.box([x, y, -high + foot / 2], [2.52, 2.52, foot], 0.28, BLACK)
      s.box([x, y, -high / 2 + 0.3], [0.64, 0.64, high + 0.6 - 0.02], 0.14, GOLD)
    })
    return { x, z: y, w: PIN_PAD, h: PIN_PAD, round: true, way: i + 1 }
  })
}

function screws(s: Solid, k: Connector, ways: Vec2[], row: number, high: number, lying: boolean): Foot[] {
  if (!lying) return ways.map(([x, y], i) => ({ x, z: y, w: 3, h: 3, round: true, way: i + 1 }))
  const p = k.pitch_mm || 3.5
  const [w, tall, deep] = [row / 2 + p / 2 + 0.3, high * 2 + p * 0.7, p * 1.9]
  s.block([-w, -high, -deep], [w, tall - high, -0.3], 0.3, GREEN)
  return lined(ways).map(({ x, way }) => {
    s.of(way, () => {
      s.box([x, 0, -0.3], [p * 0.66, p * 0.72, 0.1], 0, BORE)
      s.box([x, 0, -0.9], [p * 0.5, p * 0.12, 1.3], 0.05, TIN)
      s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(x, tall - high, -deep * 0.52), () => {
        s.cylinder(p * 0.36, -0.1, 0.05, 0.03, 24, STEEL)
        s.box([0, 0, 0.055], [p * 0.6, p * 0.09, 0.02], 0, BORE)
      })
    })
    return { x, z: -deep * 0.5, w: 2.4, h: 2.4, round: true, way }
  })
}

/** The body of the other USB is in the shapes of its board: here, only its opening. */
function usbMouth(s: Solid, name: string): Foot[] {
  const [w, h, tongue]: Vec3 = name === 'usb-a' ? [12.5, 5.1, 1.9] : [7, 2, 0.6]
  s.prism(rounded(w, h, name === 'usb-a' ? 0.3 : 0.8), 0, 0.03, 0, BORE)
  s.box([0, tongue * 0.45, 0.04], [w * 0.88, tongue, 0.05], 0, BLACK)
  return []
}

function usbC(s: Solid, high: number): Foot[] {
  const outline = rounded(8.94, 3.16, 1.5, 7)
  s.moved(0, 1.58 - high, 0, () => {
    shell(s, outline, inset(outline, 0.3), -7.3, -5.6, STEEL, BLACK)
    s.box([0, 0, -3.2], [6.7, 0.7, 5], 0.08, BLACK)
    for (const y of [-1, 1]) for (let i = 0; i < 8; i++) s.box([(i - 3.5) * 0.72, y * 0.36, -2.8], [0.26, 0.04, 3.4], 0, GOLD)
  })
  const feet: Foot[] = []
  for (const x of [-1, 1]) {
    for (const z of [-6.2, -2.1]) {
      s.block([x * 4.3, -high, z - 0.5], [x * 4.85, -high + 1.2, z + 0.5], 0.05, STEEL)
      feet.push({ x: x * 4.45, z, w: 1.1, h: 2, round: false })
    }
  }
  for (let i = 0; i < 12; i++) feet.push({ x: (i - 5.5) * 0.5, z: -7.9, w: 0.3, h: 1.2 })
  return feet
}

/** One end of a cable: which ways of the connector have a wire, how thick it is, its row in the table of the cables, how far it goes
 * straight, and how far along its wire this end is: with that, what is of the wire moves with this end of it when all is taken apart. */
export interface End { way: number; d: number; awg: number | null; owner: number; straight: number; run?: number }

/**
 * Draws what there is on the end of a cable. `owner`: its row in the table of the cables; the ring of a dupont and the solder of a pad are of
 * their own wire. `high`: from the board to the mouth of a connector that stands up, or null. `minus`: the way that is ground (`groundOf`).
 * `loose`: its part has no board, so that only its ways say how it is turned. `lift`: how far from the face of its board it is, if it lies on it.
 * What is of one way only goes in the solid with it (`Solid.of`): a housing for all of them, with none.
 */
export function drawPlug(s: Solid, k: Connector, ends: readonly End[], owner: number, high: number | null, minus: number | null, loose = false, lift = Math.abs(k.at[2])): void {
  if (ends.length === 0) return
  const straight = Math.min(...ends.map((e) => e.straight))
  const far = (wanted: number): number => Math.max(0.6, Math.min(wanted, straight))
  const f = family(k)
  s.owner = owner
  const ofWire = (e: End, draw: () => void): void => {
    [s.owner, s.run] = [e.owner, e.run ?? 0]
    s.of(e.way, draw)
    ;[s.owner, s.run] = [owner, 0]
  }
  switch (kind(k)) {
    case 'jst': {
      const h = JST[f]!
      const w = ((k.ways - 1) * k.pitch_mm + h.margin) / 2
      const wall = Math.min(0.7, h.thick * 0.16)
      // From the board to its middle, if it lies on it; and which side is away from the board.
      const over = lift > 0.8 && lift < 5 ? lift : h.thick / 2
      const [low, top, deep] = high === null && !loose ? [-over, over * 0.96, h.deep] : [h.front - h.thick, h.front, high ?? h.deep]
      const away = k.out[0] * k.along[1] - k.out[1] * k.along[0]
      const out = far(h.out)
      const body = (): void => {
        const latch = h.roof === 'latch'
        const [inside, outside] = [w - h.cheek - 0.08, w - h.cheek * 0.62] // between the cheeks, and out of its mouth
        const roof = latch ? low + (top - low) * 0.46 : top - wall * (h.roof === 'windows' ? 1.75 : 1) - 0.1
        s.block([-inside, low + wall + 0.08, -deep * 0.62], [inside, roof, out], 0.1, NATURAL)
        const key = latch ? w * 0.5 : h.roof === 'windows' ? (h.margin > 5 ? (k.ways - 0.4) / 2 - 0.12 : 0) : gapOf(h, w) - 0.12
        if (key > 0) s.block([-key, roof - 0.1, -deep * (latch ? 0.6 : 0.46)], [key, top - (latch ? (top - low) * 0.16 : h.roof === 'windows' ? wall * 0.75 : 0.05), out * 0.8], 0.08, NATURAL) // its latch, or what goes in the gap
        s.block([-outside, low + wall * 0.5, Math.min(0.15, out * 0.2)], [outside, Math.max(roof, top - wall * 1.4), out * 0.62], 0.1, NATURAL) // the rim that the fingers pull
      }
      halfTurn(s, high === null && !loose ? (k.at[2] < 0 ? -away : away) < 0 : h.turned === true, body)
      return
    }
    case 'xt': {
      const x = XT[f]!
      const out = far(x.out)
      // On a board, lying, the plug goes into the shell; on one that stands up, it is the shell that goes over, down to its foot.
      const over = high === null ? 0 : 0.55
      const [body, tail, waist] = [xtOutline(k, high === null ? x.wall + 0.08 : -over, minus), xtOutline(k, 0.12 - over, minus), xtOutline(k, 0.42 - over, minus)]
      s.prism(body, high === null ? -x.deep * 0.6 : -Math.max(0.5, high - Math.min(3.4, high * 0.4) - 0.1), out * 0.12, 0, YELLOW)
      // What the fingers take: a rim, a groove and the part that the wires come out of.
      s.prism(tail, out * 0.1, out * 0.34, out * 0.03, YELLOW)
      s.prism(waist, out * 0.33, out * 0.42, 0, YELLOW_DEEP)
      s.prism(tail, out * 0.41, out, out * 0.05, YELLOW)
      return
    }
    case 'header': {
      const base = high === null ? 6 : high - Math.min(2.5, high * 0.4)
      for (const e of ends) {
        const [x, y] = wayAt(k, e.way)
        const top = Math.max(0.6, Math.min(14 - base, e.straight))
        s.of(e.way, () => s.block([x - 1.24, y - 1.24, -base + 0.05], [x + 1.24, y + 1.24, top - 0.55], 0.16, BLACK))
        // The end of its housing, in the colour of its wire.
        ofWire(e, () => s.block([x - 1.27, y - 1.27, top - 0.95], [x + 1.27, y + 1.27, top], 0.2, RING))
      }
      return
    }
    case 'usb': {
      const [tip, mould, long]: [Vec3, Vec3, number] = f === 'usb-a' ? [[12, 4.5, 0.2], [15.4, 7.6, 1.6], 17] : f === 'usb-c' ? [[8.2, 2.35, 1.1], [11.6, 5.8, 2.2], 13] : [[6.8, 1.8, 0.4], [10.4, 6, 1.6], 12]
      const out = far(long)
      s.prism(rounded(...tip), -5.5, 0.4, 0, STEEL)
      s.prism(rounded(...mould), 0.2, Math.max(0.9, out), 0.35, RUBBER)
      return
    }
    case 'pads': {
      for (const e of ends) {
        const r = e.d / 2
        // The tin that has run up the wire.
        ofWire(e, () => s.moved(...wayAt(k, e.way), () => s.lathe([[r * 1.55, 0], [r * 1.35, r * 0.25], [r * 0.98, r * 0.75], [r * 0.8, r * 1.35], [r * 0.72, r * 1.5]], 18, TIN)))
      }
      return
    }
    case 'screw': {
      for (const e of ends) {
        const r = e.d / 2
        const long = far(6.5)
        // Its colour says the gauge it is for: of a wire whose gauge nobody has said, it says nothing.
        const colour = e.awg === null ? 'grey' : e.awg <= 12 ? 'yellow' : e.awg <= 16 ? 'blue' : 'red'
        ofWire(e, () => s.moved(...wayAt(k, e.way), () => {
          s.lathe([[r * 1.2, -0.4], [r * 1.2, 0.5], [r * 1.65, 0.7], [r * 1.65, long * 0.75], [r * 1.35, long], [r * 1.02, long]], 20, (i) => (i < 2 ? TIN : SLEEVES[colour]))
        }))
      }
      return
    }
    default:
  }
}

/** The pads of a connector on the face of its board: `m` takes its frame there. */
export function padsOf(feet: readonly Foot[], m: THREE.Matrix4, lying: boolean): (Pad & { way?: number })[] {
  const along = new THREE.Vector3(1, 0, 0).transformDirection(m)
  const turn = Math.atan2(along.y, along.x)
  return feet.map((f) => {
    const p = new THREE.Vector3(f.x, lying ? 0 : f.z, lying ? f.z : 0).applyMatrix4(m)
    return { x: p.x, y: p.y, w: f.w, h: f.h, round: f.round, turn, way: f.way }
  })
}

type Thick = Pick<NonNullable<Part['board']>, 'thickness_mm'>
/** Which face of its board a connector is on: the one it looks out of or, if it lies, the one it is over. A bare pad is on the face itself: that of the nearer one. */
export function sideOf(k: Connector, { thickness_mm: t }: Thick): 'top' | 'bottom' {
  return (Math.abs(k.out[2]) > 0.5 ? k.out[2] < 0 : k.at[2] < (bare(k) ? -t / 2 : -t)) ? 'bottom' : 'top'
}

/** How far the mouth of a connector is from the face of its board, or its contacts, if it lies on it (`lies`). */
export const seatOf = (k: Connector, board: Thick): { high: number; lies: boolean } =>
  ({ high: sideOf(k, board) === 'bottom' ? -k.at[2] - board.thickness_mm : k.at[2], lies: Math.abs(k.out[2]) <= 0.5 })

/** The walls of a housing are seen by their outer face, that is just where its box ends: with no more, by rounding, half of its points were out of it. And
 * where it stands on its board, that much less: the face of the board is not of it. */
const SKIN = 0.02

/** Of one that lies: over 0 if Y of its frame (`mouthOf`) goes away from its board, and under 0 if it goes into it. */
const risesOf = (k: Connector, board: Thick | null): number => (k.out[0] * k.along[1] - k.out[1] * k.along[0]) * (board && sideOf(k, board) === 'bottom' ? -1 : 1)

/**
 * What of a connector is of one of its ways, to point at it: a box around its contact, in the frame of the connector, from a little out of the
 * mouth to where the contact ends. No bigger than what is drawn of it, or than its sheet says if its board is a solid: what is beside it is of another.
 */
export function gripOf(k: Connector, way: number, board: Thick | null = null): { at: Vec3; size: Vec3 } {
  const [x, y] = wayAt(k, way)
  const [what, f, seat] = [kind(k), family(k), board && seatOf(k, board)]
  const wide = k.pitch_mm > 0 ? k.pitch_mm : 4
  const box = (low: number, top: number, deep: number, out = 0.9, w = wide): { at: Vec3; size: Vec3 } => ({ at: [x, y + (low + top) / 2, (out - deep) / 2], size: [w, top - low, out + deep] })
  const stands = seat !== null && !seat.lies
  switch (what) {
    case 'jst': {
      const h = JST[f]!
      if (seat?.lies) {
        const [foot, roof] = [SKIN - seat.high, Math.max(seat.high, roofOf(h, seat.high)) + SKIN]
        return risesOf(k, board!) > 0 ? box(foot, roof, h.deep + SKIN) : box(-roof, -foot, h.deep + SKIN)
      }
      const [low, top] = h.turned ? [-h.front, h.thick - h.front] : [h.front - h.thick, h.front]
      return box(low - SKIN, top + SKIN, stands ? seat.high - SKIN : h.deep)
    }
    case 'xt': { const half = XT[f]!.high / 2 - 0.05; return box(-half, half, stands ? seat.high - SKIN : XT[f]!.deep) }
    // Standing, down to its solder, on the other side of its board; and a bare pad, that is on both. That of a wire that leaves along its board is on one.
    case 'header': {
      if (stands) return box(-wide / 2, wide / 2, seat.high + board!.thickness_mm + 0.05)
      // Lying, up to its elbow. That of the row far from the board is behind that of the other one, and its leg goes down at the height of the pins of that one: no box takes it in.
      return box(-wide / 2, wide / 2, 10.4 + (y * risesOf(k, board) > 0 ? 2.54 : 0))
    }
    case 'pads': { const half = padOf(k) / 2; return seat?.lies ? box(-0.3, 0.3, half, half, 2 * half) : box(-half, half, seat ? seat.high + board!.thickness_mm + 0.05 : 0.5, 0.9, 2 * half) }
    default: { const half = k.rows === 2 ? wide / 2 : Math.max(1.2, Math.min(wide * 0.8, 2.5)); return box(-half, half, 2.3, what === 'none' ? 2.7 : 0.9) }
  }
}

/** How far from its contact, to any side, a bare pad goes, that is round. No limit for the others, that have their box. */
export const roundOf = (k: Connector): number => (kind(k) === 'pads' ? padOf(k) / 2 : Infinity)

/** If its contacts are pads and no more: they have no body, and are on the face of their board. */
export const bare = (k: Connector): boolean => kind(k) === 'pads'
/** If its contacts are seen on both faces of its board: the pins that go through it, and the pads that are holes. */
export const through = (k: Connector): boolean => bare(k) || kind(k) === 'header'

/** If the data say where each contact of a connector is. Not of a USB: the contract counts it as four ways, and its contacts are others, in another order. */
export const spread = (k: Connector): boolean => kind(k) !== 'usb'
