// How the lines of a design are said: the label of their voltage, and the runs of a bus with what is at each end. Pure functions.

import { pinAt, partOf, type Indexed } from './related.ts'
import { splitPin } from './read.ts'
import type { Component, Net, Wire } from './types.ts'

/** The voltages of the lines a battery feeds. What is at one of them is «VBAT», also after its fuse and its switch. */
export function batteryVolts(x: Indexed): ReadonlySet<number> {
  return new Set(x.opened.design.nets.flatMap((n) => (n.function === 'power' && n.voltage_v !== null
    && n.pins.some((p) => partOf(x, splitPin(p).component).kind === 'battery' && pinAt(x, p)?.type === 'power_out') ? [n.voltage_v] : [])))
}

/** `3V3`, `5V`, `12V`, `GND`, `VBAT`; null if it is not known. */
export function voltsLabel(volts: number | null, battery: ReadonlySet<number> = new Set()): string | null {
  if (volts === null) return null
  if (volts === 0) return 'GND'
  if (battery.has(volts)) return 'VBAT'
  const [whole, part] = String(Math.round(volts * 100) / 100).split('.') as [string, string?]
  return `${whole}V${part ?? ''}`
}

/** One of those on a CAN bus. */
export interface OnBus { component: Component; canId: number | null; terminated: boolean }
export interface CanBus {
  /** Its two lines, CAN_H and CAN_L. */
  nets: string[]
  /** In the order they are along the wire if it goes from one to the next; if it has branches, as the design has them. */
  along: OnBus[]
  /** It goes from one to the next without branches: only then has it two ends. */
  chain: boolean
}

export const terminated = (x: Indexed, c: Component): boolean => {
  const has = partOf(x, c.id).electrical.can_termination
  return has === 'fixed' || (has === 'selectable' && c.settings.can_termination === true)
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

/** The CAN buses: each pair of lines that share their components. */
export function canBuses(x: Indexed): CanBus[] {
  const { nets, wires } = x.opened.design
  const isHigh = (n: Net) => n.function === 'can' && n.pins.some((p) => pinAt(x, p)?.role === 'canh')
  return nets.filter(isHigh).map((high) => {
    const on = new Set(high.pins.map((p) => splitPin(p).component))
    const low = nets.find((n) => n.function === 'can' && n !== high && n.pins.some((p) => pinAt(x, p)?.role === 'canl' && on.has(splitPin(p).component)))
    const run = alongWires(wires.filter((w) => w.net === high.id), on)
    return {
      nets: [high.id, ...(low ? [low.id] : [])], chain: run !== null,
      along: (run ?? [...on]).map((id) => {
        const component = x.components.get(id)!
        const { can_id } = component.settings
        return { component, canId: typeof can_id === 'number' ? can_id : null, terminated: terminated(x, component) }
      }),
    }
  })
}
