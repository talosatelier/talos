// How the lines of a design are said: the label of their voltage, and the runs of a bus with what is at each end. Pure functions.

import { pinAt, partOf, type Indexed } from './related.ts'
import { pinsOf, splitPin } from './read.ts'
import type { Component, Net, Pin, Wire } from './types.ts'

/** What is joined with what. */
function joiner(): { of: (x: string) => string; join: (a: string, b: string) => void } {
  const up = new Map<string, string>()
  const of = (x: string): string => {
    let y = x
    for (let above = up.get(y); above !== undefined; above = up.get(y)) {
      // Halfway up each time: long chains stay short.
      const over = up.get(above)
      if (over !== undefined) up.set(y, over)
      y = above
    }
    return y
  }
  return { of, join: (a, b) => { const [p, q] = [of(a), of(b)]; if (p !== q) up.set(p, q) } }
}

/**
 * The lines that are one past the parts they go through, as the program has them (`circuit.py`): the `links` of a part join the way in with
 * the way out. A diode and a contact that chooses do not: what they join is not always one. Gives, for each line, the one that stands for all of
 * them. `which`: the lines that are looked at.
 */
function wholeLines(x: Indexed, which: (n: Net) => boolean): (net: string) => string {
  const inside = joiner()
  for (const c of x.opened.design.components) {
    const part = partOf(x, c.id)
    const own = new Set(part.pins.map((p) => p.id))
    for (const l of part.links.filter((k) => !k.one_way && k.position === undefined)) {
      const [first, ...rest] = l.pins.filter((p) => own.has(p)).map((p) => `${c.id}:${p}`)
      for (const p of rest) inside.join(first!, p)
    }
  }
  const lines = joiner()
  const on = new Map<string, string>()
  for (const n of x.opened.design.nets.filter(which)) {
    for (const p of n.pins) {
      const rail = inside.of(p)
      const before = on.get(rail)
      if (before === undefined) on.set(rail, n.id)
      else lines.join(before, n.id)
    }
  }
  return lines.of
}

/**
 * The lines a battery feeds, also after its fuse and its switch: what is at one of them is «VBAT». Another one of the same voltage is not. Gone
 * through as the current goes: a diode, only from its first pin; a contact that chooses, by one of its positions and not back by another; and
 * never to a line that has another voltage, whatever joins them: it would hide it.
 */
export function batteryNets(x: Indexed): ReadonlySet<string> {
  const isPower = (n: Net) => n.function === 'power'
  const fed = new Set<string>()
  const next: { net: Net; chosen: ReadonlyMap<string, string> }[] = []
  const reach = (net: Net, chosen: ReadonlyMap<string, string>): void => { if (!fed.has(net.id)) { fed.add(net.id); next.push({ net, chosen }) } }
  for (const n of x.opened.design.nets.filter(isPower)) if (n.pins.some((p) => partOf(x, splitPin(p).component).kind === 'battery' && pinAt(x, p)?.type === 'power_out')) reach(n, new Map())
  for (let at = next.pop(); at !== undefined; at = next.pop()) {
    for (const full of at.net.pins) {
      const { component, pin } = splitPin(full)
      for (const l of partOf(x, component).links) {
        if (!l.pins.includes(pin) || (l.one_way && l.pins[0] !== pin)) continue
        const now = at.chosen.get(component)
        if (l.position !== undefined && now !== undefined && now !== l.position) continue
        const chosen = l.position === undefined ? at.chosen : new Map(at.chosen).set(component, l.position)
        for (const p of l.pins) for (const n of x.netsOfPin.get(`${component}:${p}`) ?? []) if (isPower(n) && n.voltage_v === at.net.voltage_v) reach(n, chosen)
      }
    }
  }
  return fed
}

/**
 * The pins that a line has and no wire of the design joins to the rest of it: they come out loose in the drawing, and the file says that they are
 * joined. Past what a part joins inside, and all its grounds; not past a contact. None of a design without wires, which is only a scheme.
 */
export function unwired(x: Indexed): string[] {
  const { nets, wires, components } = x.opened.design
  if (wires.length === 0) return []
  const all = joiner()
  for (const c of components) {
    const part = partOf(x, c.id)
    const grounds = part.pins.filter((p) => p.function === 'ground').map((p) => p.id)
    const opens = part.kind === 'switch' || part.kind === 'estop'
    for (const [first, ...rest] of [...(opens ? [] : part.links.filter((l) => !l.one_way && l.position === undefined).map((l) => l.pins)), grounds]) for (const p of rest) all.join(`${c.id}:${first}`, `${c.id}:${p}`)
  }
  for (const w of wires) all.join(w.from, w.to)
  return nets.flatMap((n) => {
    const lots = new Map<string, string[]>()
    for (const p of n.pins) lots.set(all.of(p), [...(lots.get(all.of(p)) ?? []), p])
    return [...lots.values()].sort((a, b) => b.length - a.length).slice(1).flat()
  })
}

/** `3V3`, `5V`, `12V`, `GND`, `VBAT`; null if it is not known. */
export function voltsLabel(volts: number | null, ofBattery = false): string | null {
  if (volts === null) return null
  if (volts === 0) return 'GND'
  if (ofBattery) return 'VBAT'
  const [whole, part] = String(Math.round(volts * 100) / 100).split('.') as [string, string?]
  return `${whole}V${part ?? ''}`
}

/** One of those on a CAN bus. `terminated`: null, nobody says it. */
export interface OnBus { component: Component; canId: number | null; terminated: boolean | null }
/** The two lines between one and the next; null, there is none. */
export interface Stretch { high: string | null; low: string | null }
export interface CanBus {
  /** Its lines: those of CAN_H and then those of CAN_L. One of each, or one of each for every stretch. */
  nets: string[]
  /** In the order they are along the wire if it goes from one to the next; if it has branches, as the design has them. */
  along: OnBus[]
  /** What is between each one of `along` and the next one; if there is only one, its lines. */
  stretches: Stretch[]
  /** It goes from one to the next without branches: only then has it two ends. */
  chain: boolean
}

const isCan = (p: Pin): boolean => p.role === 'canh' || p.role === 'canl'
/** Whether it closes a CAN bus with its 120 Ω. Null: it is on one, and neither its part nor the design says it. */
export function terminated(x: Indexed, c: Component): boolean | null {
  const part = partOf(x, c.id)
  const has = part.electrical.can_termination
  if (has === 'fixed') return true
  if (has === 'none' || (has === null && !part.pins.some(isCan))) return false
  const { can_termination: on } = c.settings
  return has === 'selectable' && typeof on === 'boolean' ? on : null
}

/** The components of a line from one end to the other, following its wires; null if they do not make a single run. */
function alongWires(wires: readonly Wire[], components: ReadonlySet<string>): string[] | null {
  const next = new Map<string, string[]>([...components].map((c) => [c, []]))
  for (const w of wires) {
    const [a, b] = [splitPin(w.from).component, splitPin(w.to).component]
    if (a === b) continue
    next.get(a)?.push(b)
    next.get(b)?.push(a)
  }
  const ends = [...next].filter(([, to]) => to.length === 1).map(([c]) => c)
  if (ends.length !== 2 || [...next.values()].some((to) => to.length > 2)) return null
  const run = [ends[0]!]
  while (run.length < next.size) {
    const onward = next.get(run.at(-1)!)!.find((c) => c !== run.at(-2))
    if (onward === undefined || run.includes(onward)) return null
    run.push(onward)
  }
  return run
}

/** The pins of CAN_L that go with one of CAN_H: those of its connector or, if it has none there, those of a chip or another connector its line goes by. */
function lowOf(x: Indexed, high: string): string[] {
  const { component, pin } = splitPin(high)
  const part = partOf(x, component)
  const all = pinsOf(part).filter(isCan)
  const home = (p: string) => p.slice(0, p.lastIndexOf('.'))
  const railOf = (p: string) => part.links.find((l) => l.pins.includes(p))?.pins ?? [p]
  const rail = railOf(pin)
  for (const h of new Set([pin, ...rail].map(home))) {
    const here = (role: string) => all.filter((p) => p.role === role && home(p.id) === h).map((p) => p.id)
    const lows = here('canl')
    // Two buses in one connector: the first with the first.
    const low = lows.length > 1 ? lows[here('canh').findIndex((p) => rail.includes(p))] : lows[0]
    if (low !== undefined) return railOf(low).map((p) => `${component}:${p}`)
  }
  // Each one in a place of its own: if it only has one CAN_L, that one.
  const lows = all.filter((p) => p.role === 'canl').map((p) => p.id)
  return lows.length > 0 && lows.every((p) => railOf(lows[0]!).includes(p)) ? railOf(lows[0]!).map((p) => `${component}:${p}`) : []
}

/** The CAN buses: the lines of CAN_H that are one, with those of CAN_L that go with them. */
export function canBuses(x: Indexed): CanBus[] {
  const { nets, wires } = x.opened.design
  const isSignal = (n: Net) => n.function !== 'power' && n.function !== 'ground'
  const of = wholeLines(x, isSignal)
  const whole = new Map<string, Net[]>()
  for (const n of nets.filter(isSignal)) whole.set(of(n.id), [...(whole.get(of(n.id)) ?? []), n])
  return [...whole].flatMap(([id, highs]): CanBus[] => {
    const pins = highs.flatMap((n) => n.pins).filter((p) => pinAt(x, p)?.role === 'canh')
    if (pins.length === 0) return []
    // With one board joined the wrong way, the others say which one it is.
    const votes = new Map<string, number>()
    for (const p of pins) {
      const line = lowOf(x, p).flatMap((q) => x.netsOfPin.get(q) ?? []).filter(isSignal).map((n) => of(n.id)).find((l) => l !== id)
      if (line !== undefined) votes.set(line, (votes.get(line) ?? 0) + 1)
    }
    const [low] = [...votes].sort((a, b) => b[1] - a[1])
    const lows = low ? whole.get(low[0])! : []
    const on = new Set(highs.flatMap((n) => n.pins).map((p) => splitPin(p).component))
    const wired = (its: readonly Net[]) => wires.filter((w) => its.some((n) => n.id === w.net))
    const run = alongWires(wired(highs), on)
    const along = run ?? [...on]
    const reaches = (n: Net, c: string) => n.pins.some((p) => splitPin(p).component === c)
    const between = (its: readonly Net[], a: string, b: string): string | null => {
      const w = wired(its).find((y) => { const [p, q] = [splitPin(y.from).component, splitPin(y.to).component]; return (p === a && q === b) || (p === b && q === a) })
      return w?.net ?? (its.find((n) => reaches(n, a) && reaches(n, b)) ?? its.find((n) => reaches(n, b)) ?? its[0])?.id ?? null
    }
    return [{
      nets: [...highs, ...lows].map((n) => n.id), chain: run !== null,
      along: along.map((c) => {
        const component = x.components.get(c)!
        const { can_id } = component.settings
        return { component, canId: typeof can_id === 'number' ? can_id : null, terminated: terminated(x, component) }
      }),
      stretches: (along.length > 1 ? along.slice(1) : along).map((c, i) => ({ high: between(highs, along[i]!, c), low: between(lows, along[i]!, c) })),
    }]
  })
}
