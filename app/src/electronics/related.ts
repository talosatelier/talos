// What goes with what in a design: from what is chosen, which components, pins, lines and wires light up in the four views. Pure functions.

import { splitPin, pinsOf } from './read.ts'
import type { Related } from './three/viewer.ts'
import { RULES } from './rules.ts'
import type { Check, Component, Device, Link, Net, Opened, Part, Pin, Selection, Shown, Wire } from './types.ts'

/** A design with its things by their name. Made once for each one opened. */
export interface Indexed {
  opened: Shown
  /** The length, the bend and the resistance of each wire: figures of its drawing, and nothing that a rule says. */
  worked: Check['wires']
  components: ReadonlyMap<string, Component>
  nets: ReadonlyMap<string, Net>
  wires: ReadonlyMap<string, Wire>
  cables: ReadonlyMap<string, Opened['design']['cables'][number]>
  /** `component:pin` → its lines: one, unless the design is wrong (`pin_in_two_nets`). */
  netsOfPin: ReadonlyMap<string, readonly Net[]>
  /** Component → its wires. */
  wiresOf: ReadonlyMap<string, readonly Wire[]>
  /** Part → its pins by their id, also those of its chips. */
  pins: ReadonlyMap<string, ReadonlyMap<string, Pin>>
}

/** `rules`: whether what they say is shown. If not, or if none of them has looked, it stays out here, and nothing of the page gets to have it. */
export function index(opened: Opened, rules = RULES): Indexed {
  const { design: d, parts } = opened
  const netsOfPin = new Map<string, Net[]>()
  const wiresOf = new Map<string, Wire[]>(d.components.map((c) => [c.id, []]))
  for (const n of d.nets) for (const p of n.pins) netsOfPin.set(p, [...(netsOfPin.get(p) ?? []), n])
  for (const w of d.wires) for (const c of new Set([splitPin(w.from).component, splitPin(w.to).component])) wiresOf.get(c)!.push(w)
  return {
    opened: rules && opened.check.rules > 0 ? opened : { ...opened, check: null }, worked: opened.check.wires, netsOfPin, wiresOf,
    components: new Map(d.components.map((c) => [c.id, c])), nets: new Map(d.nets.map((n) => [n.id, n])), wires: new Map(d.wires.map((w) => [w.id, w])), cables: new Map(d.cables.map((c) => [c.id, c])),
    pins: new Map(Object.values(parts).map((p) => [p.id, new Map(pinsOf(p).map((x) => [x.id, x]))])),
  }
}

export const partOf = (x: Indexed, component: string): Part => x.opened.parts[x.components.get(component)!.part]!
export function pinAt(x: Indexed, full: string): Pin | null {
  const { component, pin } = splitPin(full)
  const c = x.components.get(component)
  return (c && x.pins.get(c.part)?.get(pin)) ?? null
}
/** The line inside its board a pin is in, if it is in one. */
export function linkAt(x: Indexed, full: string): Link | null {
  const { component, pin } = splitPin(full)
  return x.components.has(component) ? partOf(x, component).links.find((l) => l.pins.includes(pin)) ?? null : null
}
export const deviceOf = (p: Part, pin: string): Device | null => p.devices.find((d) => d.pins.some((x) => x.id === pin)) ?? null

/** Whether what was chosen is in this design: after opening another one, or the same one changed. */
export function exists(x: Indexed, s: Selection): boolean {
  if (s.kind === 'component') return x.components.has(s.id)
  if (s.kind === 'pin') return pinAt(x, s.id) !== null
  return (s.kind === 'net' ? x.nets : x.wires).has(s.id)
}

/**
 * A pin: its line, with all its wires and pins; that of a chip, the line inside the board and the one it goes out on. A line: all of it. A
 * wire: itself, its line and its two ends. A component: its lines, the wires that end in it and what is at the other end of each.
 */
export function related(x: Indexed, s: Selection | null): Related | null {
  if (!s || !exists(x, s)) return null
  const pins = new Set<string>()
  const nets = new Set<string>()
  const wires = new Set<string>()
  const components = new Set<string>()
  const whole = (n: Net) => {
    nets.add(n.id)
    for (const p of n.pins) pins.add(p)
    for (const w of x.opened.design.wires) if (w.net === n.id) wires.add(w.id)
  }
  if (s.kind === 'net') whole(x.nets.get(s.id)!)
  else if (s.kind === 'wire') {
    const w = x.wires.get(s.id)!
    wires.add(w.id)
    nets.add(w.net)
    pins.add(w.from).add(w.to)
  } else if (s.kind === 'pin') {
    const { component } = splitPin(s.id)
    pins.add(s.id)
    const inside = linkAt(x, s.id)?.pins.map((p) => `${component}:${p}`) ?? []
    for (const p of inside) pins.add(p)
    const own = x.netsOfPin.get(s.id) ?? []
    // That of a chip is on no wire: its line goes out by the pins of the connectors it is joined to.
    for (const n of own.length > 0 ? own : inside.flatMap((p) => x.netsOfPin.get(p) ?? [])) whole(n)
  } else {
    components.add(s.id)
    const wired = new Set<string>()
    for (const w of x.wiresOf.get(s.id)!) {
      wires.add(w.id)
      wired.add(w.net)
      pins.add(w.from).add(w.to)
    }
    for (const n of x.opened.design.nets) {
      const its = n.pins.filter((p) => splitPin(p).component === s.id)
      if (its.length === 0) continue
      nets.add(n.id)
      for (const p of its) pins.add(p)
      // Not wired yet: what is on the line is all there is. The ground joins everything, and says nothing.
      if (!wired.has(n.id) && n.function !== 'ground') for (const p of n.pins) pins.add(p)
    }
  }
  for (const p of pins) components.add(splitPin(p).component)
  return { components, pins, nets, wires }
}
/** What a finding speaks of, all at once. Of a board, only the board: with its wires and those at their other end, ten of them would be half the robot. */
export function spokenOf(x: Indexed, all: readonly Selection[]): Related {
  const out = { components: new Set<string>(), pins: new Set<string>(), nets: new Set<string>(), wires: new Set<string>() }
  for (const s of all) {
    if (s.kind === 'component') {
      if (exists(x, s)) out.components.add(s.id)
      continue
    }
    const r = related(x, s)
    for (const k of ['components', 'pins', 'nets', 'wires'] as const) for (const one of r?.[k] ?? []) out[k].add(one)
  }
  return out
}
