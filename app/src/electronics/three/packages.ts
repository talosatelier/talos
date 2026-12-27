// What is soldered on a board, drawn from its package and its size: its body, its legs and the pads they stand on. Each one in its own frame:
// its middle in the origin, the board at z = 0, seen from the side it is on, and turned as in IPC-7351 (pin 1, upper left).

import { own } from './colours.ts'
import { Matrix4 } from 'three'
import type { Placed, Vec2, Vec3 } from '../types.ts'
import { ink, plate, rounded, type Ink, type Solid } from './solid.ts'
import { canWrite, textLength, textStrokes } from './strokes.ts'

/** The bare copper under a leg, gold plated. */
export interface Pad { x: number; y: number; w: number; h: number; round?: boolean; turn?: number }

const EPOXY = ink('#1c1d20', 0.5)
const LASER = ink('#77797e', 0.75)
const TIN = ink('#d3d6da', 0.3, 0.95)
const STEEL = ink('#c9ccd1', 0.28, 1)
const CAN = ink('#d6d8dc', 0.3, 1)
const GOLD = ink('#e3bd62', 0.28, 1)
const CERAMIC = ink('#e6e2d8', 0.6)
const RESISTIVE = ink('#17181b', 0.35)
const DIELECTRIC = ink('#a98a55', 0.5)
const FERRITE = ink('#6b6e74', 0.55, 0.25)
const COPPER = ink('#c4703c', 0.35, 1)
const BAND = ink('#cfd1d4', 0.6)
const BLACK = ink('#141518', 0.45)
const GREEN = ink('#2c5b3f', 0.55)
const LIGHTS: [RegExp, Ink][] = [[/green|verde/i, ink('#7fd695', 0.25)], [/red|roj/i, ink('#ee7a6c', 0.25)], [/blue|azul/i, ink('#83b4f2', 0.25)]]
/** One whose value says no colour, or says nothing. */
const PLAIN_LIGHT = ink('#f3ebc8', 0.25)

/** Takes +Y, where a strip goes, to the side `x` (-1 or 1) looks to; 0, backwards. */
const quarterTurn = (x: number): Matrix4 => new Matrix4().makeRotationZ(x === 0 ? Math.PI : (-x * Math.PI) / 2)

/** Those whose pin 1 is down on the left: their legs come out of their long sides, below and above. That of any other one, up on the left. */
const PIN_1_BELOW = new Set(['SMD-4'])
export const pinOneBelow = (name: string): boolean => PIN_1_BELOW.has(name.toUpperCase())

/** The marks of a chip: its value, if it fits, and the dot of pin 1, up on the left or `below`. */
function marks(s: Solid, w: number, h: number, z: number, value: string, dot: boolean | 'below' = true): void {
  const top = z + 0.012
  const text = value.trim().split(/\s/)[0] ?? ''
  const tall = Math.min(0.2 * h, (0.72 * w) / Math.max(1, textLength(text)))
  if (text && canWrite(text) && Math.min(w, h) >= 2.4 && tall >= 0.28) s.strokes(textStrokes(text, tall), tall * 0.13, top, LASER)
  const r = Math.min(0.05 * Math.min(w, h), 0.28)
  if (dot && Math.min(w, h) >= 1.2) s.moved(-w / 2 + 3 * r, (dot === 'below' ? -1 : 1) * (h / 2 - 3 * r), 0, () => s.lathe([[r, top], [0, top]], 12, LASER))
}

const mould = (s: Solid, w: number, h: number, z0: number, z1: number, k: Ink = EPOXY): void => s.block([-w / 2, -h / 2, z0], [w / 2, h / 2, z1], Math.min(0.12, (z1 - z0) * 0.18, Math.min(w, h) * 0.08), k)

interface Wings { /** How far it is from tip to tip. */ span: number; body: Vec2; count: number; pitch: number; lead: number; thick?: number }

/** Its legs on the two sides, or on the four, bent as a gull's wing. Down the left one and up the right one. `skip`: those it has not. */
function gull(s: Solid, w: Wings, height: number, value: string, sides: 2 | 4 = 2, skip: (side: number, i: number) => boolean = () => false): Pad[] {
  const [bx, by] = w.body
  const thick = w.thick ?? Math.min(0.2, height * 0.12)
  const low = Math.min(0.1, height * 0.08)
  mould(s, bx, by, low, height)
  marks(s, bx, by, height, value)
  const middle = low + (height - low) * 0.48
  const pads: Pad[] = []
  const out = (w.span - bx) / 2
  for (let side = 0; side < sides; side++) {
    // Side 0 looks to the left, 1 down, 2 to the right and 3 up; `strip` follows +Y.
    const quarter = sides === 4 ? side : side * 2
    const angle = Math.PI / 2 + (quarter * Math.PI) / 2
    const edge = (quarter % 2 === 0 ? bx : by) / 2
    for (let i = 0; i < w.count; i++) {
      if (skip(quarter, i)) continue
      const x = ((w.count - 1) / 2 - i) * w.pitch
      const [c, n] = [Math.cos(angle), Math.sin(angle)]
      s.moved(0, 0, 0, () => s.moved(x, 0, 0, () => s.strip([[edge - 0.05, middle], [edge + out * 0.3, middle], [edge + out * 0.55, thick / 2 + 0.02], [edge + out, thick / 2 + 0.02]], w.lead, thick, TIN)), angle)
      const y = edge + out * 0.75
      const long = out * 0.5 + 0.55
      pads.push({ x: x * c - y * n, y: x * n + y * c, w: Math.abs(c) > 0.5 ? w.lead + 0.12 : long, h: Math.abs(c) > 0.5 ? long : w.lead + 0.12 })
    }
  }
  return pads
}

/** Two ends of metal and what is between them. */
function chip(s: Solid, [l, w, h]: Vec3, body: Ink, over: Ink | null, end = TIN, share = 0.21): Pad[] {
  const t = Math.max(0.12, l * share)
  const b = Math.min(0.06, h * 0.14)
  for (const x of [-1, 1]) s.box([x * (l / 2 - t / 2), 0, h / 2], [t, w, h], b, end)
  s.box([0, 0, h * 0.47], [l - 2 * t + 0.02, w * 0.97, h * 0.9], 0, body)
  if (over) s.box([0, 0, h * 0.93], [l - 2 * t + 0.02, w * 0.93, h * 0.12], 0, over)
  return ends(l, w, t)
}

const ends = (l: number, w: number, t: number): Pad[] => [-1, 1].map((x) => ({ x: x * (l / 2 - t / 2 + 0.08), y: 0, w: t + 0.36, h: w + 0.14 }))

/** A flat one without legs: its contacts are seen as a line of metal at the foot. `sides` 2 or 4. */
function flat(s: Solid, [w, h, high]: Vec3, count: number, sides: 2 | 4, pitch: number, value: string): Pad[] {
  mould(s, w, h, 0.02, high)
  marks(s, w, h, high, value)
  const lead = pitch * 0.5
  const pads: Pad[] = [{ x: 0, y: 0, w: w * 0.66, h: h * 0.66 }]
  for (let side = 0; side < sides; side++) {
    const quarter = sides === 4 ? side : side * 2
    const [x, y] = [[-1, 0], [0, -1], [1, 0], [0, 1]][quarter]! as Vec2
    for (let i = 0; i < count; i++) {
      const u = (i - (count - 1) / 2) * pitch
      const c: Vec2 = [x ? (x * w) / 2 : u, y ? (y * h) / 2 : u]
      s.box([c[0] - x * 0.1, c[1] - y * 0.1, Math.min(0.1, high * 0.2)], [x ? 0.24 : lead, y ? 0.24 : lead, Math.min(0.2, high * 0.4)], 0, TIN)
      pads.push({ x: c[0] + x * 0.1, y: c[1] + y * 0.1, w: x ? 0.75 : lead, h: y ? 0.75 : lead })
    }
  }
  return pads
}

/** A power transistor without legs: four contacts on the left, and on the right the tab its heat goes through. */
function power(s: Solid, [w, h, high]: Vec3, value: string): Pad[] {
  const pads: Pad[] = [{ x: w * 0.16, y: 0, w: w * 0.72, h: h * 0.86 }]
  mould(s, w * 0.93, h, 0.03, high)
  marks(s, w * 0.93, h, high, value)
  for (let i = 0; i < 4; i++) {
    const y = (1.5 - i) * h * 0.21
    s.box([-w * 0.47, y, 0.11], [w * 0.14, h * 0.12, 0.2], 0.02, TIN)
    s.box([w * 0.47, y, 0.11], [w * 0.14, h * 0.12, 0.2], 0.02, TIN)
    pads.push({ x: -w * 0.5, y, w: w * 0.2, h: h * 0.14 }, { x: w * 0.5, y, w: w * 0.2, h: h * 0.14 })
  }
  return pads
}

/** A diode: two legs folded under it, and the band of its cathode, on the left. */
function diode(s: Solid, [l, w, h]: Vec3, kind: 'folded' | 'straight', band = true): Pad[] {
  const lead = w * (kind === 'folded' ? 0.6 : 0.42)
  const body = kind === 'folded' ? l : l * 0.72
  mould(s, body * 0.94, w, h * 0.06, h)
  if (band) s.box([-body * 0.3, 0, h + 0.002], [body * 0.13, w * 0.86, 0.02], 0, BAND)
  for (const x of [-1, 1]) {
    s.placed(quarterTurn(x), () => kind === 'folded'
      ? s.strip([[body * 0.44, h * 0.52], [l / 2 + 0.08, h * 0.52], [l / 2 + 0.08, 0.09], [l * 0.3, 0.09]], lead, 0.16, TIN)
      : s.strip([[body * 0.45, h * 0.45], [body * 0.53, h * 0.45], [body * 0.58, 0.08], [l / 2, 0.08]], lead, 0.12, TIN))
  }
  return ends(l, lead, l * 0.2)
}

/**
 * A capacitor of aluminium: its black foot, with the two corners of the plus side cut, the groove of its can, and the mark of the minus side on
 * top. Pin 1 is the plus, on the left, as in KiCad (CP_Elec_6.3x5.8) and in the photo of the Pololu D36V50F5.
 */
function aluminium(s: Solid, [l, w, h]: Vec3): Pad[] {
  const r = Math.min(l, w) / 2
  const foot = Math.max(0.5, h * 0.13)
  s.prism(plate(l, w, [l * 0.18, 0, 0, l * 0.18]), 0, foot, 0.08, BLACK)
  const c = r * 0.95
  const lip = h * 0.05
  s.lathe([
    [c * 0.93, foot], [c, foot + lip], [c, foot + lip * 2.4], [c * 0.93, foot + lip * 3.2], [c * 0.93, foot + lip * 3.8], [c, foot + lip * 4.6],
    [c, h - c * 0.13], [c * 0.985, h - c * 0.07], [c * 0.94, h - c * 0.02], [c * 0.87, h], [c * 0.84, h - 0.03], [0, h - 0.03],
  ], 48, CAN)
  // The mark of the minus side, printed near the edge of its top.
  s.block([c * 0.42, -c * 0.24, h - 0.04], [c * 0.8, c * 0.24, h - 0.012], 0, BLACK)
  for (const x of [-1, 1]) s.box([x * (l / 2 + 0.12), 0, 0.12], [l * 0.16, l * 0.13, 0.2], 0.03, TIN)
  return [-1, 1].map((x) => ({ x: x * l * 0.42, y: 0, w: l * 0.42, h: l * 0.2 }))
}

/** A coil: the ferrite above and below, and its winding between them. */
function coil(s: Solid, [l, w, h]: Vec3): Pad[] {
  const cut = Math.min(l, w) * 0.24
  s.prism(plate(l, w, cut), h * 0.04, h * 0.3, 0.06, BLACK)
  s.lathe([[Math.min(l, w) * 0.4, h * 0.3], [Math.min(l, w) * 0.4, h * 0.68]], 28, COPPER)
  s.prism(plate(l * 0.97, w * 0.97, cut), h * 0.68, h, 0.1, FERRITE)
  for (const x of [-1, 1]) s.box([x * l * 0.42, 0, 0.08], [l * 0.18, w * 0.5, 0.14], 0.02, TIN)
  return [-1, 1].map((x) => ({ x: x * l * 0.42, y: 0, w: l * 0.36, h: w * 0.62 }))
}

/** A power transistor lying on its tab: two legs on one end of its long side, and the tab on the other. */
function tabbed(s: Solid, [a, b, h]: Vec3): Pad[] {
  // Told by its size: that of the whole thing if it is long; if not, only that of its body.
  const whole = Math.max(a, b) / Math.min(a, b) > 1.3
  const alongX = whole ? a > b : a < b
  const [wide, long] = whole ? [Math.min(a, b), Math.max(a, b)] : [Math.max(a, b), Math.min(a, b) * 1.55]
  const body = whole ? long * 0.6 : Math.min(a, b)
  const pads: Pad[] = []
  const front = whole ? long / 2 - long * 0.13 : long / 2 - body * 0.2
  s.moved(0, 0, 0, () => {
    // Along +Y the tab, and towards -Y the legs.
    s.block([-wide / 2, front - body * 0.9, 0.02], [wide / 2, long / 2, h * 0.28], 0.06, TIN)
    s.block([-wide / 2, front - body, 0.1], [wide / 2, front, h], h * 0.07, EPOXY)
    for (const x of [-1, 0, 1]) {
      const root = front - body
      const lead = wide * 0.09
      const line: Vec2[] = x === 0
        ? [[-root - 0.05, h * 0.55], [-root + long * 0.05, h * 0.55]]
        : [[-root - 0.05, h * 0.55], [-root + long * 0.07, h * 0.55], [-root + long * 0.12, 0.2], [long / 2, 0.2]]
      s.moved(x * wide * 0.255, 0, 0, () => s.placed(quarterTurn(0), () => s.strip(line, lead, 0.36 * (h / 4.5), TIN)))
      if (x) pads.push({ x: x * wide * 0.255, y: -long / 2 + long * 0.08, w: wide * 0.15, h: long * 0.22 })
    }
    pads.push({ x: 0, y: long * 0.2, w: wide * 1.06, h: long * 0.62 })
  }, alongX ? -Math.PI / 2 : 0)
  return alongX ? pads.map((p) => ({ x: p.y, y: -p.x, w: p.h, h: p.w })) : pads
}

function light(s: Solid, [l, w, h]: Vec3, value: string): Pad[] {
  const glow = LIGHTS.find(([say]) => say.test(value))?.[1] ?? PLAIN_LIGHT
  const t = l * 0.2
  s.box([0, 0, h * 0.18], [l * 0.98, w, h * 0.36], 0, CERAMIC)
  for (const x of [-1, 1]) s.box([x * (l / 2 - t / 2), 0, h * 0.2], [t, w * 1.01, h * 0.42], 0.03, GOLD)
  s.box([0, 0, h * 0.66], [l * 0.64, w * 0.96, h * 0.68], h * 0.14, glow)
  return ends(l, w, t)
}

const two = (count: number): number => Math.ceil(count / 2)

/** Those of the library that go by their name. Another one is found by its family, below. */
const NAMED: Record<string, (s: Solid, size: Vec3, value: string) => Pad[]> = {
  'SOT-89': (s, [x, y, h]) => {
    mould(s, x, y, 0.05, h)
    for (const i of [-1, 0, 1]) s.box([-x / 2 - 0.45, i * 1.5, 0.21], [1.1, i ? 0.44 : 0.52, 0.38], 0.03, TIN)
    s.box([x / 2 + 0.35, 0, 0.21], [0.9, 1.7, 0.38], 0.04, TIN)
    return [...[-1, 0, 1].map((i) => ({ x: -x / 2 - 0.55, y: i * 1.5, w: 1.4, h: 0.8 })), { x: x / 2 - 0.1, y: 0, w: 2.6, h: 1.9 }]
  },
  'SOD-123': (s, size) => diode(s, size, 'straight'),
  'SOD-523': (s, size) => diode(s, size, 'straight'),
  SMA: (s, size) => diode(s, size, 'folded'),
  SMB: (s, size) => diode(s, size, 'folded'),
  SMC: (s, size) => diode(s, size, 'folded'),
  'TO-277A': (s, [x, y, h]) => {
    // Its long side, across: two contacts at one end, and at the other its tab.
    const turned = x > y
    const [wide, long] = turned ? [y, x] : [x, y]
    s.moved(0, 0, 0, () => {
      mould(s, wide * 0.9, long * 0.86, 0.03, h)
      for (const i of [-1, 1]) s.box([i * wide * 0.23, -long * 0.45, 0.12], [wide * 0.24, long * 0.12, 0.22], 0.03, TIN)
      s.box([0, long * 0.45, 0.12], [wide * 0.8, long * 0.12, 0.22], 0.03, TIN)
    }, turned ? -Math.PI / 2 : 0)
    const pads: Pad[] = [{ x: 0, y: long * 0.14, w: wide * 0.98, h: long * 0.74 }, ...[-1, 1].map((i) => ({ x: i * wide * 0.23, y: -long * 0.43, w: wide * 0.32, h: long * 0.2 }))]
    return turned ? pads.map((p) => ({ x: p.y, y: -p.x, w: p.h, h: p.w })) : pads
  },
  D2PAK: (s, size) => tabbed(s, size),
  DPAK: (s, size) => tabbed(s, size),
  'POWERPAK-1212': power,
  'POWERPAK-SO-8': power,
  BGA: (s, [x, y, h], value) => {
    s.block([-x * 0.47, -y * 0.47, 0], [x * 0.47, y * 0.47, 0.25], 0, BLACK) // its balls, in the shade
    if (h >= 2) { // with its lid of metal over the chip
      s.block([-x / 2, -y / 2, 0.25], [x / 2, y / 2, h * 0.34], 0.03, GREEN)
      s.prism(rounded(x * 0.9, y * 0.9, 1), h * 0.34, h * 0.62, 0.12, STEEL)
      s.prism(rounded(x * 0.72, y * 0.72, 1), h * 0.62, h, 0.12, STEEL)
      if (canWrite(value)) s.strokes(textStrokes(value, Math.min(1.6, (0.55 * x) / textLength(value))), 0.13, h + 0.012, LASER)
    } else {
      s.block([-x / 2, -y / 2, 0.22], [x / 2, y / 2, h * 0.45], 0.02, GREEN)
      s.box([0, 0, h * 0.72], [x * 0.99, y * 0.99, h * 0.56], 0.06, EPOXY)
      marks(s, x, y, h, value)
    }
    return []
  },
  'LGA-28': (s, size, value) => flat(s, size, 10, 2, size[1] / 10, value),
  MODULE: (s, [x, y, h]) => { // under its shield
    s.block([-x / 2, -y / 2, 0], [x / 2, y / 2, h * 0.3], 0.02, GREEN)
    s.prism(rounded(x * 0.95, y * 0.95, 0.5), h * 0.3, h, 0.14, STEEL)
    return []
  },
  INDUCTOR: (s, [x, y, h]) => { // moulded in one piece
    s.box([0, 0, h / 2 + 0.05], [x, y, h - 0.1], Math.min(0.5, h * 0.1), ink('#54575d', 0.72, 0.1))
    for (const i of [-1, 1]) s.placed(quarterTurn(i), () => s.strip([[x / 2 + 0.06, h * 0.4], [x / 2 + 0.06, 0.1], [x * 0.3, 0.1]], y * 0.28, 0.2, TIN))
    return [-1, 1].map((i) => ({ x: i * x * 0.42, y: 0, w: x * 0.34, h: y * 0.36 }))
  },
  L4018: (s, size) => coil(s, size),
  'CAP-CAN': (s, size) => aluminium(s, size),
  'CAP-TANT': (s, size) => { // with a band on its plus side, that is pin 1, on the left (CP_EIA-3528-21 of KiCad)
    const pads = diode(s, size, 'folded', false)
    s.box([0, 0, size[2] * 0.53], [size[0] * 0.945, size[1] * 1.005, size[2] * 0.95], 0.1, ink('#e0a23a', 0.55))
    s.box([-size[0] * 0.33, 0, size[2] + 0.02], [size[0] * 0.13, size[1] * 0.9, 0.02], 0, ink('#8a4b1f', 0.6))
    return pads
  },
  CRYSTAL: (s, [x, y, h]) => {
    s.block([-x / 2, -y / 2, 0], [x / 2, y / 2, h * 0.55], 0.02, ink('#4d4a45', 0.6))
    s.prism(rounded(x * 0.9, y * 0.86, 0.25), h * 0.55, h, 0.06, STEEL)
    return ends(x, y * 0.8, x * 0.24)
  },
  'FUSE-1812': (s, size) => chip(s, size, GREEN, null),
  'SLIDE-SWITCH': (s, [x, y, h]) => { // as the solid of the G-107-0513: its slot, its lever at one end of it, and its three legs, that are not in a row
    const deck = h * 0.646
    s.block([-x / 2, -y / 2, 0.02], [x / 2, y / 2, deck * 0.86], 0.15, BLACK)
    s.block([-x / 2 - 0.05, -y / 2 - 0.05, deck * 0.8], [x / 2 + 0.05, y / 2 + 0.05, deck], 0.12, STEEL)
    s.block([-x * 0.24, -y * 0.245, deck], [x * 0.24, y * 0.245, deck + 0.03], 0, BLACK)
    s.block([-x * 0.24, -y * 0.24, deck], [x * 0.065, y * 0.24, h], 0.15, ink('#e9e7e1', 0.5))
    return [-1, 0, 1].map((i) => ({ x: i * 5.08, y: i ? -1.9 : 1.9, w: 2.4, h: 2.4, round: true }))
  },
  BUTTON: (s, [x, y, h]) => {
    s.block([-x / 2, -y / 2, 0.05], [x / 2, y / 2, h * 0.6], 0.1, BLACK)
    s.block([-x / 2 - 0.03, -y / 2 - 0.03, h * 0.55], [x / 2 + 0.03, y / 2 + 0.03, h * 0.68], 0.1, STEEL)
    s.cylinder(Math.min(x, y) * 0.27, h * 0.68, h, 0.12, 28, BLACK)
    for (const [i, j] of [[-1, -1], [1, -1], [1, 1], [-1, 1]] as const) s.box([i * (x / 2 + 0.3), j * y * 0.33, 0.08], [0.8, 0.6, 0.14], 0.02, TIN)
    return ([[-1, -1], [1, -1], [1, 1], [-1, 1]] as const).map(([i, j]) => ({ x: i * (x / 2 + 0.35), y: j * y * 0.33, w: 1.1, h: 0.9 }))
  },
  'SMD-4': (s, [x, y, h]) => { // a relay of light: its four legs come out of its long sides, along Y
    const pads = [-1, 1].flatMap((i) => [-1, 1].map((j) => ({ x: i * 0.65, y: j * (y / 2 + 0.67), w: 1, h: 0.8 })))
    mould(s, x, y, 0.08, h)
    marks(s, x, y, h, '', 'below') // pin 1 is the first of `pads`, as in the footprint of the TLP3317
    for (const i of [-1, 1]) for (const turn of [0, Math.PI]) s.moved(0, 0, 0, () => s.moved(i * 0.65, 0, 0, () => s.strip([[y / 2 - 0.05, h * 0.45], [y / 2 + 0.28, h * 0.45], [y / 2 + 0.5, 0.1], [y / 2 + 1, 0.1]], 0.4, 0.15, TIN)), turn)
    return pads
  },
}

type Family = (s: Solid, size: Vec3, value: string, count: number) => Pad[]
/** By how a name starts, with its number of legs at the end. */
const FAMILIES: [RegExp, Family][] = [
  // The shunt of a power board is a strip of metal with two ends of brass, and not a chip.
  [/^R(2512|2010|3920)$/, (s, [l, w, h]) => {
    s.box([0, 0, h * 0.72], [l * 0.52, w * 0.9, h * 0.44], 0.05, ink('#8d9096', 0.45, 0.85))
    for (const x of [-1, 1]) s.box([x * l * 0.37, 0, h * 0.47], [l * 0.26, w, h * 0.9], 0.08, ink('#ead189', 0.34, 0.5))
    return ends(l, w, l * 0.26)
  }],
  [/^R\d{4}$/, (s, size, value) => {
    const pads = chip(s, size, CERAMIC, RESISTIVE)
    const text = value.trim().split(/\s/)[0] ?? ''
    const tall = Math.min(size[1] * 0.42, (size[0] * 0.5) / Math.max(0.6, textLength(text)))
    if (canWrite(text) && size[1] >= 1.2 && text.length <= 5 && tall >= 0.25) s.strokes(textStrokes(text, tall), tall * 0.14, size[2] * 0.99 + 0.01, BAND)
    return pads
  }],
  [/^C\d{4}$/, (s, size) => chip(s, size, DIELECTRIC, null)],
  [/^L\d{4}$/, (s, size) => chip(s, size, FERRITE, null)],
  [/^LED\d{4}$/, light],
  [/^SOT-23/, (s, [x, y, h], value, n) => {
    // Some say its length first: the legs come out of its long sides.
    const turned = x > y * 1.25
    const [w, l] = turned ? [y, x] : [x, y]
    const body = w > 2.2 ? w * 0.58 : w
    const wings: Wings = { span: w > 2.2 ? w : 2.8, body: [body, l], count: 3, pitch: 0.95, lead: 0.4, thick: 0.15 }
    let pads: Pad[] = []
    s.moved(0, 0, 0, () => { pads = gull(s, wings, h, value, 2, (side, i) => (n === 3 ? (side === 0 ? i === 1 : i !== 1) : n === 5 && side === 2 && i === 1)) }, turned ? -Math.PI / 2 : 0)
    return turned ? pads.map((p) => ({ ...p, x: p.y, y: -p.x, w: p.h, h: p.w })) : pads
  }],
  [/^SOT-(353|363)$/, (s, [x, y, h], value, n) => gull(s, { span: Math.max(x, 2.1), body: [Math.min(x, 1.3), y], count: 3, pitch: 0.65, lead: 0.24, thick: 0.13 }, h, value, 2, (side, i) => n === 353 && side === 2 && i === 1)],
  [/^(SOIC|SOP|SO)-\d+$/, (s, [x, y, h], value, n) => gull(s, { span: x < 5 ? x + 2.1 : x, body: [x < 5 ? x : x * 0.65, y], count: two(n), pitch: 1.27, lead: 0.42 }, h, value)],
  [/^(MSOP|VSSOP)-\d+$/, (s, [x, y, h], value, n) => gull(s, { span: x < 4 ? x + 1.9 : x, body: [x < 4 ? x : x * 0.61, y], count: two(n), pitch: n > 8 ? 0.5 : 0.65, lead: 0.22, thick: 0.15 }, h, value)],
  [/^(TSSOP|SSOP)-\d+$/, (s, [x, y, h], value, n) => gull(s, { span: x < 5 ? x + 2 : x, body: [x < 5 ? x : x * 0.69, y], count: two(n), pitch: 0.65, lead: 0.24, thick: 0.15 }, h, value)],
  [/^([LTV]?QFP)-\d+$/, (s, [x, y, h], value, n) => {
    // Told by its body, 7, 10, 12, 14… or from tip to tip, 2 mm more.
    const whole = Math.abs(x - 2 - Math.round(x - 2)) < 0.02 && [9, 12, 16, 22].includes(Math.round(x))
    const body = whole ? x - 2 : x
    const pitch = Math.max(0.4, Math.min(0.8, Math.floor((body - 1.4) / (n / 4 - 1) / 0.05 + 1e-6) * 0.05))
    return gull(s, { span: body + 2, body: [body, whole ? y - 2 : y], count: n / 4, pitch: [0.8, 0.65, 0.5, 0.4].find((p) => p <= pitch + 1e-6) ?? 0.4, lead: 0.22, thick: 0.13 }, h, value, 4)
  }],
  [/^TSON-8$/, power],
  [/^([VWU]?DFN|[VWX]?SON)-\d+$/, (s, size, value, n) => flat(s, size, two(n), 2, Math.min(0.65, (size[1] * 0.92) / two(n)), value)],
  [/^(\w*QFN|\w*QFPN|MLF|LFCSP)-\d+$/, (s, size, value, n) => flat(s, size, Math.max(1, Math.floor(n / 4)), 4, Math.min(0.65, (Math.min(size[0], size[1]) * 0.86) / Math.max(1, Math.floor(n / 4) - 1)), value)],
]

/** Those that have a drawing of their own; any other one, by its family or as a block. */
export const PACKAGES = Object.keys(NAMED)

const MOST_LEGS = 1000

/** Draws a package and says the pads it stands on. One that is not known is a block of its size. */
export function drawPackage(s: Solid, p: Pick<Placed, 'package' | 'size_mm' | 'value'>): Pad[] {
  const name = p.package.toUpperCase()
  const named = own(NAMED, name)
  if (named) return named(s, p.size_mm, p.value)
  const count = Number(/(\d+)$/.exec(name)?.[1] ?? 0)
  // A name is any text: one that asked for a million legs would be drawn for minutes. The biggest there are have some 300.
  const family = count <= MOST_LEGS || /^(R|C|L|LED)\d{4}$/.test(name) ? FAMILIES.find(([say]) => say.test(name))?.[1] : undefined
  if (family) return family(s, p.size_mm, p.value, count)
  const [x, y, h] = p.size_mm
  mould(s, x, y, 0, h)
  marks(s, x, y, h, p.value, false)
  return []
}

/** What a package covers of the board, legs included: nothing is written there. */
export function footprint(p: Pick<Placed, 'size_mm'>, pads: readonly Pad[]): [number, number, number, number] {
  const [x, y] = [p.size_mm[0] / 2, p.size_mm[1] / 2]
  return [
    Math.min(-x, ...pads.map((q) => q.x - q.w / 2)), Math.min(-y, ...pads.map((q) => q.y - q.h / 2)),
    Math.max(x, ...pads.map((q) => q.x + q.w / 2)), Math.max(y, ...pads.map((q) => q.y + q.h / 2)),
  ]
}
