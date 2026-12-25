// The connectors: the half that is soldered on the board and the one on the end of the cable, each family with its own shape. Drawn in the
// frame of the connector (`mouthOf`): its ways along X, the mouth at z = 0 and the plug coming out towards Z. No brand is written on them.

import * as THREE from 'three'
import type { Connector, Vec2, Vec3 } from '../types.ts'
import type { Pad } from './packages.ts'
import { circle, ink, inset, plate, rounded, type Ink, type Solid } from './solid.ts'
import { wayAt } from './places.ts'

const CREAM = ink('#efe6cb', 0.5)
const NATURAL = ink('#f3eee0', 0.46)
const YELLOW = ink('#f2b705', 0.36)
const YELLOW_DEEP = ink('#e3a600', 0.4)
const BLACK = ink('#17181b', 0.5)
const RUBBER = ink('#202226', 0.62)
const TIN = ink('#d3d6da', 0.3, 0.95)
const STEEL = ink('#cfd2d6', 0.25, 1)
const GOLD = ink('#e3bd62', 0.28, 1)
const BORE = ink('#2a2208', 0.7)
const GREEN = ink('#2f8055', 0.5)
const RING = ink('#ffffff', 0.45, 0, 1)
const SLEEVES: Record<'red' | 'blue' | 'yellow', Ink> = { red: ink('#c8323a', 0.4), blue: ink('#2c62b8', 0.4), yellow: ink('#d8b02a', 0.4) }

/** `margin`: what the housing is wider than its row of contacts. `deep`: lying down, how far back it goes. `thick`: standing up. `out`: how much of
 * the plug is seen. `high`: how thick the plug is. */
interface Housing { margin: number; deep: number; thick: number; out: number; high: number; pin: number }
const JST: Record<string, Housing> = {
  'JST-SH': { margin: 3, deep: 4.2, thick: 2.9, out: 1.3, high: 1.9, pin: 0.25 },
  'JST-GH': { margin: 5, deep: 4.6, thick: 4.2, out: 1.8, high: 3, pin: 0.3 },
  'JST-ZH': { margin: 4.4, deep: 5.8, thick: 3.6, out: 2, high: 2.9, pin: 0.4 },
  'JST-PH': { margin: 3.9, deep: 7.8, thick: 5, out: 2.6, high: 4.1, pin: 0.5 },
  'JST-EH': { margin: 5, deep: 7.4, thick: 3.9, out: 2.8, high: 3.4, pin: 0.6 },
  'JST-XH': { margin: 4.9, deep: 7.6, thick: 5.7, out: 3, high: 4.8, pin: 0.6 },
}
/** Of an XT: how thick its body is, how deep, and how thick its contacts are. Its width comes from its two ways. */
const XT: Record<string, { high: number; deep: number; pin: number; wall: number; out: number }> = {
  XT30: { high: 5.2, deep: 9.6, pin: 2, wall: 0.55, out: 4.6 },
  XT60: { high: 8.1, deep: 14, pin: 3.5, wall: 0.8, out: 7 },
  XT90: { high: 10.6, deep: 18, pin: 4.5, wall: 1, out: 8 },
}

const family = (k: Connector): string => k.family.replace(/-\d+x\d+$/, '')
const kind = (k: Connector): 'jst' | 'xt' | 'header' | 'pads' | 'screw' | 'usb' | 'none' => {
  const f = family(k)
  if (f in JST) return 'jst'
  if (f in XT) return 'xt'
  if (f.startsWith('header')) return 'header'
  if (f.startsWith('pads')) return 'pads'
  if (f === 'screw') return 'screw'
  return /^(usb|micro-usb|mini-usb)/.test(f) ? 'usb' : 'none'
}

/** The outline of an XT, with the two corners cut on the side of its last way. */
function xtOutline(k: Connector, more = 0): Vec2[] {
  const { high } = XT[family(k)]!
  const cut = high * 0.27
  return inset(plate(k.pitch_mm * 2 + 0.3, high, [0.25, cut, cut, 0.25]), -more)
}

/** A pad of a connector, in its own frame: `x` along it, and `z` towards where the plug comes out. */
interface Foot { x: number; z: number; w: number; h: number; round?: boolean }

/**
 * Draws the half on the board. `high`: from the board to the middle of its contacts, or to its mouth if it stands up. `lying`: the plug goes in
 * along the board, whose top is then towards Y (the caller turns it if it has to). `flip`: turned half a turn for that.
 */
export function drawSocket(s: Solid, k: Connector, high: number, lying: boolean, flip: boolean): Foot[] {
  const ways = Array.from({ length: k.ways }, (_, i) => wayAt(k, i + 1)).map(([x, y]): Vec2 => (flip ? [-x, -y] : [x, y]))
  const row = Math.max(...ways.map(([x]) => x)) * 2
  switch (kind(k)) {
    case 'jst': return jstSocket(s, JST[family(k)]!, ways, row, high, lying)
    case 'xt': return xtSocket(s, k, ways, high, lying, flip)
    case 'header': return header(s, ways, high)
    case 'pads': {
      const d = k.ways === 1 ? 4.6 : Math.min(k.pitch_mm * 0.74, 1.9)
      return ways.map(([x, y]) => ({ x, z: y, w: d, h: d, round: true }))
    }
    case 'screw': return screws(s, k, ways, row, high, lying)
    case 'usb': return family(k) === 'usb-c' && lying ? usbC(s, high) : usbMouth(s, family(k))
    default: return []
  }
}

function jstSocket(s: Solid, h: Housing, ways: Vec2[], row: number, high: number, lying: boolean): Foot[] {
  const w = row / 2 + h.margin / 2
  const feet: Foot[] = []
  const wall = Math.min(0.7, h.margin * 0.16)
  if (lying) {
    const top = high * 0.96
    const back = -h.deep
    s.block([-w, -high, back], [w, top, back * 0.72], 0.12, CREAM)
    s.block([-w, -high, back * 0.8], [w, -high + wall, 0], 0.1, CREAM)
    s.block([-w, top - wall, back * 0.8], [w, top, 0], 0.1, CREAM)
    for (const x of [-1, 1]) {
      s.block([x * w, -high, back * 0.8], [x * (w - wall), top, 0], 0.1, CREAM)
      s.block([x * (w - 0.1), -high, back * 0.75], [x * (w + 0.7), -high + 0.35, back * 0.25], 0.05, TIN)
      feet.push({ x: x * (w + 0.1), z: back * 0.5, w: 1.6, h: h.deep * 0.62 })
    }
    for (const [x] of ways) {
      s.box([x, 0, back * 0.45], [h.pin, h.pin, h.deep * 0.62], 0.04, TIN)
      s.box([x, -high + 0.12, back - 0.35], [h.pin, 0.2, 1.3], 0.03, TIN)
      feet.push({ x, z: back - 0.5, w: h.pin + 0.3, h: 1.7 })
    }
    return feet
  }
  const t = h.thick / 2
  s.block([-w, -t, -high], [w, t, -high * 0.62], 0.12, CREAM)
  for (const x of [-1, 1]) s.block([x * w, -t, -high * 0.68], [x * (w - wall), t, 0], 0.1, CREAM)
  for (const y of [-1, 1]) s.block([-w, y * t, -high * 0.68], [w, y * (t - wall), 0], 0.1, CREAM)
  for (const [x] of ways) {
    s.box([x, 0, -high * 0.4], [h.pin, h.pin, high * 0.55], 0.04, TIN)
    s.box([x, t + 0.35, -high + 0.12], [h.pin, 1.1, 0.2], 0.03, TIN)
    feet.push({ x, z: t + 0.5, w: h.pin + 0.4, h: 1.7 })
  }
  for (const x of [-1, 1]) {
    s.block([x * (w - 0.1), -t * 0.5, -high], [x * (w + 0.7), t * 0.5, -high + 0.35], 0.05, TIN)
    feet.push({ x: x * (w + 0.1), z: 0, w: 1.6, h: h.thick * 0.7 })
  }
  return feet
}

function xtSocket(s: Solid, k: Connector, ways: Vec2[], high: number, lying: boolean, flip: boolean): Foot[] {
  const x = XT[family(k)]!
  const turned = (o: Vec2[]): Vec2[] => (flip ? o.map(([a, b]): Vec2 => [-a, -b]) : o)
  const outline = turned(xtOutline(k))
  if (!lying) { // the one with holes, standing up
    const bore = x.pin * 0.72
    s.prism(outline, -high, -high * 0.36, 0.12, YELLOW)
    s.prism(inset(outline, x.wall), -high * 0.36, 0, 0.12, YELLOW, ways.map(([a, b]) => circle(a, b, bore, 20)), YELLOW)
    for (const [a, b] of ways) s.moved(a, b, 0, () => s.lathe([[bore * 0.98, -0.25], [bore * 0.72, -0.3], [bore * 0.72, -high * 0.36]], 20, GOLD))
    return ways.map(([a, b]) => ({ x: a, z: b, w: x.pin * 1.9, h: x.pin * 1.9, round: true }))
  }
  // Lying down: its shell, with the two pins in it, and the lugs that hold it to the board.
  const up = x.high / 2 - high
  const feet: Foot[] = []
  s.moved(0, up, 0, () => {
    s.prism(outline, -x.deep, -x.deep * 0.68, 0.15, YELLOW)
    s.prism(outline, -x.deep * 0.7, 0, 0, YELLOW, [inset(outline, x.wall)], YELLOW)
    s.prism(inset(outline, x.wall), -x.deep * 0.7, -x.deep * 0.68, 0, BORE)
  })
  const wide = Math.max(...outline.map(([a]) => a))
  for (const [a] of ways) {
    s.moved(a, 0, 0, () => s.cylinder(x.pin / 2, -x.deep * 0.7, -x.deep * 0.1, 0.3, 20, GOLD))
    s.box([a, -high + 0.35, -x.deep - 0.9], [x.pin * 0.75, 0.7, 2.1], 0.1, GOLD)
    feet.push({ x: a, z: -x.deep - 1.1, w: x.pin * 1.7, h: x.pin * 1.9 })
  }
  for (const side of [-1, 1]) {
    const lug = x.high * 0.24
    s.block([side * (wide - 0.1), -high, -x.deep * 0.62], [side * (wide + lug * 1.7), -high + x.high * 0.55, -x.deep * 0.28], 0.15, YELLOW)
    s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(side * (wide + lug * 0.85), -high + x.high * 0.55, -x.deep * 0.45), () => s.cylinder(lug * 0.42, -0.2, 0.12, 0.05, 16, TIN))
    feet.push({ x: side * (wide + lug * 0.85), z: -x.deep * 0.45, w: lug * 2.2, h: lug * 2.2, round: true })
  }
  return feet
}

function header(s: Solid, ways: Vec2[], high: number): Foot[] {
  const foot = Math.min(2.5, high * 0.4)
  for (const [x, y] of ways) {
    s.box([x, y, -high + foot / 2], [2.52, 2.52, foot], 0.28, BLACK)
    s.box([x, y, -high / 2 + 0.3], [0.64, 0.64, high + 0.6 - 0.02], 0.14, GOLD)
  }
  return ways.map(([x, y]) => ({ x, z: y, w: 1.8, h: 1.8, round: true }))
}

function screws(s: Solid, k: Connector, ways: Vec2[], row: number, high: number, lying: boolean): Foot[] {
  if (!lying) return ways.map(([x, y]) => ({ x, z: y, w: 3, h: 3, round: true }))
  const p = k.pitch_mm || 3.5
  const [w, tall, deep] = [row / 2 + p / 2 + 0.3, high * 2 + p * 0.7, p * 1.9]
  s.block([-w, -high, -deep], [w, tall - high, -0.3], 0.3, GREEN)
  for (const [x] of ways) {
    s.box([x, 0, -0.3], [p * 0.66, p * 0.72, 0.1], 0, BORE)
    s.box([x, 0, -0.9], [p * 0.5, p * 0.12, 1.3], 0.05, TIN)
    s.placed(new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(x, tall - high, -deep * 0.52), () => {
      s.cylinder(p * 0.36, -0.1, 0.05, 0.03, 24, STEEL)
      s.box([0, 0, 0.055], [p * 0.6, p * 0.09, 0.02], 0, BORE)
    })
  }
  return ways.map(([x]) => ({ x, z: -deep * 0.5, w: 2.4, h: 2.4, round: true }))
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
    s.prism(outline, -7.3, 0, 0, STEEL, [inset(outline, 0.3)])
    s.prism(inset(outline, 0.25), -7.3, -5.6, 0, BLACK)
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

/** One end of a cable: which ways of the connector have a wire, how thick it is, its row in the table of the cables and how far it goes straight. */
export interface End { way: number; d: number; awg: number | null; owner: number; straight: number }

/**
 * Draws what there is on the end of a cable. `owner`: its row in the table of the cables; the ring of a dupont and the solder of a pad are of
 * their own wire. `high`: from the board to the mouth of a connector that stands up, or null.
 */
export function drawPlug(s: Solid, k: Connector, ends: readonly End[], owner: number, high: number | null): void {
  if (ends.length === 0) return
  const straight = Math.min(...ends.map((e) => e.straight))
  const far = (wanted: number): number => Math.max(0.6, Math.min(wanted, straight))
  const f = family(k)
  s.owner = owner
  switch (kind(k)) {
    case 'jst': {
      const h = JST[f]!
      const lying = high === null
      const row = (k.ways - 1) * k.pitch_mm
      const [w, t, out] = [row + h.margin - 1.6, Math.min(h.high, (lying ? 9 : h.thick) - 1.2), far(h.out)]
      s.block([-w / 2, -t / 2, -h.deep * 0.55], [w / 2, t / 2, out], 0.14, NATURAL)
      s.block([-w / 2 - 0.3, -t / 2 - 0.02, out * 0.15], [w / 2 + 0.3, t / 2 + 0.15, out * 0.62], 0.1, NATURAL) // the rim that the fingers pull
      return
    }
    case 'xt': {
      const x = XT[f]!
      const out = far(x.out)
      // On a board, lying, the plug goes into the shell; on one that stands up, and on the end of a cable, it is the shell that goes over.
      const [body, tail] = high === null ? [xtOutline(k, -x.wall - 0.08), xtOutline(k, -x.wall * 0.4)] : [xtOutline(k, 0.55), xtOutline(k, 0.1)]
      s.prism(body, -x.deep * (high === null ? 0.6 : 0.5), out * 0.55, 0.1, YELLOW)
      s.prism(tail, out * 0.3, out, 0.25, YELLOW_DEEP)
      return
    }
    case 'header': {
      const base = high === null ? 6 : high - Math.min(2.5, high * 0.4)
      for (const e of ends) {
        const [x, y] = wayAt(k, e.way)
        const top = Math.max(0.6, Math.min(14 - base, e.straight))
        s.owner = owner
        s.block([x - 1.24, y - 1.24, -base + 0.05], [x + 1.24, y + 1.24, top - 0.55], 0.16, BLACK)
        s.owner = e.owner // the end of its housing, in the colour of its wire
        s.block([x - 1.27, y - 1.27, top - 0.95], [x + 1.27, y + 1.27, top], 0.2, RING)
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
        s.owner = e.owner
        // The tin that has run up the wire.
        s.moved(...wayAt(k, e.way), () => s.lathe([[r * 1.55, 0], [r * 1.35, r * 0.25], [r * 0.98, r * 0.75], [r * 0.8, r * 1.35], [r * 0.72, r * 1.5]], 18, TIN))
      }
      return
    }
    case 'screw': {
      for (const e of ends) {
        const r = e.d / 2
        const long = far(6.5)
        const colour = e.awg !== null && e.awg <= 12 ? 'yellow' : e.awg !== null && e.awg <= 16 ? 'blue' : 'red'
        s.owner = e.owner
        s.moved(...wayAt(k, e.way), () => {
          s.lathe([[r * 1.2, -0.4], [r * 1.2, 0.5], [r * 1.65, 0.7], [r * 1.65, long * 0.75], [r * 1.35, long], [r * 1.02, long]], 20, (i) => (i < 2 ? TIN : SLEEVES[colour]))
        })
      }
      return
    }
    default:
  }
}

/** The pads of a connector on the face of its board: `m` takes its frame there. */
export function padsOf(feet: readonly Foot[], m: THREE.Matrix4, lying: boolean): Pad[] {
  const along = new THREE.Vector3(1, 0, 0).transformDirection(m)
  const turn = Math.atan2(along.y, along.x)
  return feet.map((f) => {
    const p = new THREE.Vector3(f.x, lying ? 0 : f.z, lying ? f.z : 0).applyMatrix4(m)
    return { x: p.x, y: p.y, w: f.w, h: f.h, round: f.round, turn }
  })
}

/** Where a way is taken hold of, to point at it: a box around its contact, in the frame of the connector. */
export function gripOf(k: Connector, way: number): { at: Vec3; size: Vec3 } {
  const [x, y] = wayAt(k, way)
  const wide = k.pitch_mm > 0 ? k.pitch_mm * 0.94 : 4
  const thick = kind(k) === 'xt' ? XT[family(k)]!.high : k.rows === 2 ? wide : Math.max(2.4, Math.min(wide * 1.6, 5))
  return { at: [x, y, 0.2], size: [wide, thick, kind(k) === 'pads' ? 1.4 : 5] }
}
