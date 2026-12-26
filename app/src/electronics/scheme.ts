// What is drawn in the schematic: the blocks with their rows and the lines between them, placed by layout.ts. Three drawings: all the
// boards, one with its neighbours, and what is inside one. Pure functions; the words come already in the language of the window.

import { layout, sideTowards, type BlockIn, type EdgeIn, type PlacedBlock, type PlacedEdge, type Side } from './layout.ts'
import { batteryNets, terminated, voltsLabel } from './lines.ts'
import { splitPin } from './read.ts'
import { deviceOf, partOf, pinAt, type Indexed } from './related.ts'
import type { Component, Function, Link, Net, Part, Selection, Text, Wire } from './types.ts'

/** Each line of a ribbon: what it is chosen as, and what lights it up. */
export interface Strand { fn: Function; target: Selection; net: string | null; wire: string | null; pins: string[] }
export interface Row {
  key: string
  side: Side
  /** The connector (or nothing), and its pins. */
  strong: string
  text: string
  pins: string[]
  /** The label at its end: of a supply, its voltage; of the rest, what the line does. `volts`: the level it works at, in a second one beside it. */
  chip: { text: string; fn: Function; volts?: string } | null
}
export type Symbol = 'motor' | 'plug'
export interface Block {
  id: string
  title: string[]
  sub: string
  target: Selection | null
  /** It is the one the drawing is about. */
  main: boolean
  /** It has the 120 Ω of the end of a CAN bus, and they are on; null, nobody says it. */
  terminated: boolean | null
  /** Drawn as it is in a schematic, and not as a board: a motor, a circle beside whoever drives it; a plug half way along a cable, a small piece of it. */
  symbol: Symbol | null
  rows: Row[]
  place: PlacedBlock
}
export interface Line { id: string; strands: Strand[]; place: PlacedEdge }
export interface Scheme { width: number; height: number; blocks: Block[]; lines: Line[] }

/** Widths of the letters, for a letter of 1: those of JetBrains Mono are all the same; those of the names are a little over what is measured. */
export const MONO = 0.6
export const SIZE = { row: 10, title: 12, sub: 9.5, chip: 8.5 } as const
const SANS: [RegExp, number][] = [[/[MWmw@%]/u, 0.9], [/\p{Lu}/u, 0.72], [/[0-9+_=]/u, 0.64], [/[iljtfr.,:;'| ()\-/]/u, 0.38]]
export const sansWidth = (s: string): number => [...s].reduce((n, c) => n + (SANS.find(([of]) => of.test(c))?.[1] ?? 0.58), 0)
const MARGIN = 46
/** What the second label takes, with the gap before it. */
export const VOLTS = { width: 26, gap: 2 } as const
const SYMBOL: Record<Symbol, number> = { motor: 30, plug: 38 }
const cut = (s: string, most: number, wide: (s: string) => number = (x) => x.length): string => {
  if (wide(s) <= most) return s
  let n = s.length - 1
  while (n > 1 && wide(`${s.slice(0, n)}…`) > most) n--
  return `${s.slice(0, n)}…`
}

/** In at most that many lines (two), each of that many letters, or as wide as that. */
export function wrap(s: string, most: number, lines = 2, wide: (s: string) => number = (x) => x.length): string[] {
  if (wide(s) <= most || lines <= 1) return [cut(s, most, wide)]
  const words = s.split(' ')
  let first = words.shift()!
  while (words.length > 0 && wide(`${first} ${words[0]!}`) <= most) first += ` ${words.shift()!}`
  return words.length === 0 ? [cut(first, most, wide)] : [cut(first, most, wide), ...wrap(words.join(' '), most, lines - 1, wide)]
}

/** `fn`: the few letters of a function that go in a label. */
export interface Words { say: (x: Text) => string; fn: (f: Function) => string }
interface Draft { id: string; column: number; name: string; sub: string; target: Selection | null; main: boolean; terminated: boolean | null; symbol?: Symbol | null; rows: Row[] }

/** Puts names, widths and places to the blocks of any of the three. */
function draw(drafts: Draft[], edges: (EdgeIn & { strands: Strand[] })[], widest: number): Scheme {
  const blocks = new Map<string, { draft: Draft; title: string[]; block: BlockIn }>()
  for (const d of drafts) {
    const long = (r: Row) => (r.strong.length + r.text.length + (r.strong && r.text ? 1 : 0)) * SIZE.row * MONO
    const most = (side: Side) => Math.max(0, ...d.rows.filter((r) => r.side === side).map(long))
    const both = most('left') + most('right') + (most('left') > 0 && most('right') > 0 ? 18 : 0) + 24
    const width = d.symbol ? SYMBOL[d.symbol] : Math.ceil(Math.min(260, Math.max(100, both, Math.min(widest, sansWidth(d.name) * SIZE.title + 24), d.sub.length * SIZE.sub * MONO + 24 + (d.terminated === false ? 0 : 50))))
    const title = d.symbol ? [d.name] : wrap(d.name, (width - 22) / SIZE.title, 2, sansWidth)
    blocks.set(d.id, {
      draft: d, title,
      block: { id: d.id, column: d.column, width, head: d.symbol ? 0 : title.length > 1 ? 3 : 2, left: d.rows.filter((r) => r.side === 'left').map((r) => r.key), right: d.rows.filter((r) => r.side === 'right').map((r) => r.key) },
    })
  }
  // Where there are no labels, no room is kept for them.
  const labelled = new Set(drafts.flatMap((d) => d.rows.flatMap((r) => (r.chip ? [`${d.column}:${r.side}`] : []))))
  const bare = new Set(drafts.flatMap((d) => (['left', 'right'] as const).map((s) => `${d.column}:${s}`)).filter((k) => !labelled.has(k)))
  const more = new Map(drafts.flatMap((d) => d.rows.flatMap((r) => (r.chip?.volts === undefined ? [] : [[`${d.column}:${r.side}`, VOLTS.width + VOLTS.gap] as const]))))
  const p = layout([...blocks.values()].map((b) => b.block), edges, { margin: MARGIN, gap: 1, bare, more })
  const at = new Map(p.blocks.map((b) => [b.id, b]))
  const lines = new Map(p.edges.map((e) => [e.id, e]))
  return {
    width: p.width, height: p.height,
    blocks: [...blocks.values()].map(({ draft: { name: _, column: __, ...d }, title }) => ({ ...d, symbol: d.symbol ?? null, title, place: at.get(d.id)! })),
    lines: edges.map((e) => ({ id: e.id, strands: e.strands, place: lines.get(e.id)! })),
  }
}

// ------------------------------------------------------------------------------------------------ between boards

/** The energy to the left, the computers in the middle and the boards of the motors to the right. */
const COLUMN: Record<Part['kind'], number> = {
  battery: 0, charger: 0, fuse: 0, switch: 0, estop: 0, distribution: 1, regulator: 1, sbc: 2, mcu_board: 2, imu: 2, can_transceiver: 2, encoder: 2, foc_driver: 3, servo_bus: 3, motor: 4, connector: 2,
}

/** A wire, or what stands for it in a line that has not been wired yet: each pin to the next one of its line. */
interface Hop { id: string; net: Net; from: string; to: string; wire: Wire | null }
export function hops(x: Indexed): Hop[] {
  const { wires, nets } = x.opened.design
  const wired = new Set(wires.map((w) => w.net))
  return [
    ...wires.map((w) => ({ id: w.id, net: x.nets.get(w.net)!, from: w.from, to: w.to, wire: w })),
    ...nets.filter((n) => !wired.has(n.id)).flatMap((n) => n.pins.slice(1).map((p, i) => ({ id: `${n.id}/${i}`, net: n, from: n.pins[i]!, to: p, wire: null }))),
  ]
}
const strandOf = (h: Hop): Strand => ({ fn: h.net.function, net: h.net.id, wire: h.wire?.id ?? null, pins: [h.from, h.to], target: h.wire ? { kind: 'wire', id: h.wire.id } : { kind: 'net', id: h.net.id } })

/** Its label: that of the line that is not the ground, if there is one. */
function chipOf(nets: readonly Net[], battery: ReadonlySet<string>, words: Words): Row['chip'] {
  const n = nets.find((y) => y.function !== 'ground' && y.function !== 'power') ?? nets.find((y) => y.function !== 'ground') ?? nets[0]
  if (!n) return null
  const volts = n.function === 'power' || n.function === 'ground' || n.function === 'i2c' || n.function === 'spi' || n.function === 'uart' ? voltsLabel(n.voltage_v, battery.has(n.id)) : null
  // Of a bus, what it is says more than its voltage; it has room for one of the two.
  const text = n.function === 'power' || n.function === 'ground' ? volts ?? words.fn(n.function) : words.fn(n.function)
  return { text: cut(text, 6), fn: n.function }
}

const nameOf = (x: Indexed, c: Component, words: Words) => {
  const name = words.say(c.label)
  const p = partOf(x, c.id)
  // Of a plug, its family: that is what it goes in by.
  const sub = p.kind === 'connector' && p.connectors[0] ? p.connectors[0].family : subOf(p, c)
  return { name, sub: sub === name ? '' : sub }
}
/** A name that does not fit loses its first words, which are those of the maker: what tells one model from another comes last. */
const short = (name: string, most: number): string => {
  let s = name
  while (s.length > most && /^\p{L}+ /u.test(s)) s = s.slice(s.indexOf(' ') + 1)
  return cut(s, most)
}
function subOf(p: Part, c: Component): string {
  const { can_id, i2c_address, servo_id } = c.settings
  const has = typeof can_id === 'number' ? ` · ID ${can_id}` : typeof servo_id === 'number' ? ` · ID ${servo_id}` : typeof i2c_address === 'number' ? ` · 0x${i2c_address.toString(16)}` : ''
  return `${short(p.name, 21)}${has}`
}

/** All the boards: a ribbon for each cable between two of them, with each of its wires. */
export function overview(x: Indexed, words: Words): Scheme {
  const { components } = x.opened.design
  const battery = batteryNets(x)
  const joined = hops(x).filter((h) => splitPin(h.from).component !== splitPin(h.to).component)
  const near = new Map<string, Set<string>>(components.map((c) => [c.id, new Set()]))
  for (const h of joined) {
    const [a, b] = [splitPin(h.from).component, splitPin(h.to).component]
    near.get(a)!.add(b)
    near.get(b)!.add(a)
  }
  const kindOf = (id: string) => partOf(x, id).kind
  /** A motor that only hangs from its board, and a plug between others: they have no more to say than who they are. */
  const symbols = new Map<string, Symbol>(components.flatMap((c): [string, Symbol][] => {
    const k = kindOf(c.id)
    const n = near.get(c.id)!.size
    return k === 'motor' && n === 1 ? [[c.id, 'motor']] : k === 'connector' && n > 1 ? [[c.id, 'plug']] : []
  }))
  // A connector goes by those it joins: half way between them, or in their column. What only closes the end of a line, beside whoever it hangs from.
  const columnOf = (c: Component): number => {
    if (kindOf(c.id) !== 'connector') return COLUMN[kindOf(c.id)]
    const its = [...near.get(c.id)!].filter((o) => kindOf(o) !== 'connector').map((o) => Math.min(COLUMN[kindOf(o)], 3))
    return its.length === 0 ? 2 : (Math.min(...its) + Math.max(...its)) / 2
  }
  const columns = new Map(components.map((c) => [c.id, columnOf(c)]))
  const last = [...new Set(columns.values())].sort((a, b) => a - b).at(-1) ?? 0
  const several = new Set(columns.values()).size > 1
  const ribbons = new Map<string, Hop[]>()
  for (const h of joined) {
    const [a, b] = [splitPin(h.from).component, splitPin(h.to).component].sort()
    const base = `${a}|${b}|${h.wire?.cable ?? (h.wire ? 'wires' : h.net.function)}`
    // Four go in a row; the rest, in the next one.
    let n = 0
    while ((ribbons.get(`${base}|${n}`)?.length ?? 0) >= 4) n++
    ribbons.set(`${base}|${n}`, [...(ribbons.get(`${base}|${n}`) ?? []), h])
  }
  const rows = new Map<string, Row[]>(components.map((c) => [c.id, []]))
  const edges = [...ribbons].map(([key, all]) => {
    const from = splitPin(all[0]!.from).component
    const to = splitPin(all[0]!.to).component
    const chip = chipOf(all.map((h) => h.net), battery, words)
    const end = (me: string, other: string) => {
      const pins = all.map((h) => (splitPin(h.from).component === me ? h.from : h.to))
      const own = pins.map((p) => splitPin(p).pin)
      const connectors = [...new Set(own.map((p) => p.slice(0, p.lastIndexOf('.'))))]
      const names = pins.map((p) => pinAt(x, p)!.name)
      // Here, the connector: its pins, one by one, are in the drawing of each board. Unless they fit.
      const text = names.join(' ')
      const mine = symbols.has(me)
      rows.get(me)!.push({
        key, side: several ? sideTowards(columns.get(me)!, columns.get(other)!, last) : 'left', pins, chip: mine || symbols.get(other) === 'motor' ? null : chip,
        strong: mine || connectors.length !== 1 ? '' : cut(connectors[0]!, 8), text: mine ? '' : connectors.length === 1 ? (text.length <= 8 ? text : '') : cut(text, 14),
      })
    }
    end(from, to)
    end(to, from)
    return { id: key, strands: all.map(strandOf), from: { block: from, row: key }, to: { block: to, row: key } }
  })
  // Those that go one after the other in their column, as in a chain of servos, together and in the order of the chain: from one of its ends.
  const order: Component[] = []
  const beside = (id: string) => [...near.get(id)!].filter((o) => columns.get(o) === columns.get(id))
  const walk = (c: Component): void => {
    if (order.includes(c)) return
    order.push(c)
    for (const o of components) if (near.get(c.id)!.has(o.id) && columns.get(o.id) === columns.get(c.id)) walk(o)
  }
  for (const c of components) if (beside(c.id).length < 2 && near.get(c.id)!.size > beside(c.id).length) walk(c)
  components.forEach(walk)
  return draw(order.map((c) => ({
    id: c.id, column: columns.get(c.id)!, ...nameOf(x, c, words), ...(symbols.get(c.id) === 'plug' ? { sub: cut(partOf(x, c.id).connectors[0]?.family.replace(/^.*-/, '') ?? '', 5) } : {}),
    target: { kind: 'component', id: c.id }, main: false, terminated: terminated(x, c), symbol: symbols.get(c.id) ?? null, rows: rows.get(c.id)!,
  })), edges, 146)
}

/** One board and those it is joined to, wire by wire. */
export function neighbours(x: Indexed, id: string, words: Words): Scheme {
  const { components } = x.opened.design
  const battery = batteryNets(x)
  const mine = hops(x).filter((h) => (splitPin(h.from).component === id) !== (splitPin(h.to).component === id))
  const order = components.findIndex((c) => c.id === id)
  const at = COLUMN[partOf(x, id).kind]
  const others = components.filter((c) => mine.some((h) => splitPin(h.from).component === c.id || splitPin(h.to).component === c.id) && c.id !== id)
  /** What feeds it, or comes before in the design, to the left. */
  const side = new Map(others.map((c) => {
    const its = COLUMN[partOf(x, c.id).kind]
    return [c.id, (its === at ? components.indexOf(c) < order : its < at) ? 'left' as const : 'right' as const]
  }))
  const rows = new Map<string, Row[]>([[id, []], ...others.map((c): [string, Row[]] => [c.id, []])])
  const edges = mine.map((h) => {
    const [own, far] = splitPin(h.from).component === id ? [h.from, h.to] : [h.to, h.from]
    const other = splitPin(far).component
    const s = side.get(other)!
    const chip = chipOf([h.net], battery, words)
    const row = (pin: string, where: Side): Row => ({ key: pin, side: where, pins: [pin], chip, strong: cut(pinAt(x, pin)!.name, 12), text: cut(splitPin(pin).pin, 12) })
    const add = (who: string, r: Row) => { if (!rows.get(who)!.some((q) => q.key === r.key && q.side === r.side)) rows.get(who)!.push(r) }
    add(id, row(own, s))
    // Two wires on one pin of the neighbour are one row; it only has this side.
    add(other, row(far, s === 'left' ? 'right' : 'left'))
    const [mainEnd, farEnd] = [{ block: id, row: own }, { block: other, row: far }]
    return { id: h.id, strands: [strandOf(h)], from: splitPin(h.from).component === id ? mainEnd : farEnd, to: splitPin(h.from).component === id ? farEnd : mainEnd }
  })
  const draft = (c: Component, column: number): Draft => ({
    id: c.id, column, ...nameOf(x, c, words), target: { kind: 'component', id: c.id }, main: c.id === id, terminated: terminated(x, c), rows: rows.get(c.id)!,
  })
  return draw([...others.filter((c) => side.get(c.id) === 'left').map((c) => draft(c, 0)), draft(x.components.get(id)!, 1), ...others.filter((c) => side.get(c.id) === 'right').map((c) => draft(c, 2))], edges, 168)
}

// ------------------------------------------------------------------------------------------------ inside a board

const isRail = (l: Link): boolean => l.function === 'power' || l.function === 'ground'

/** The chips of a board and its connectors, with the lines between them. The supplies are not drawn as lines: each pin has their label. Null: it is not known what is inside. */
export function inside(x: Indexed, id: string, words: Words): Scheme | null {
  const p = partOf(x, id)
  if (p.devices.length === 0) return null
  const signals = p.links.filter((l) => !isRail(l))
  const home = (pin: string): string => deviceOf(p, pin)?.id ?? `~${pin.slice(0, pin.lastIndexOf('.'))}`
  const names = new Map([...p.pins, ...p.devices.flatMap((d) => d.pins)].map((q) => [q.id, q.name]))
  const on = (block: string) => signals.filter((l) => l.pins.some((q) => home(q) === block))
  // The one with the most lines is in the middle: the microcontroller.
  const hub = p.devices.reduce((m, d) => (on(d.id).length > on(m.id).length ? d : m))
  const column = new Map<string, number>(p.devices.map((d) => [d.id, d === hub ? 2 : ['can_transceiver', 'regulator', 'hot_swap'].includes(d.kind) ? 1 : 3]))
  const connectors = p.connectors.map((c) => ({ id: `~${c.id}`, c })).filter((c) => p.links.some((l) => l.pins.some((q) => home(q) === c.id)))
  for (const { id: c } of connectors) {
    // Beside the chip it has the most lines with, on the outside; with the middle one, to its left.
    const near = p.devices.map((d) => ({ d, n: on(c).filter((l) => l.pins.some((q) => home(q) === d.id)).length })).reduce((m, y) => (y.n > m.n ? y : m))
    const its = near.n === 0 ? 1 : column.get(near.d.id)!
    column.set(c, its === 3 ? 4 : its === 2 ? 1 : 0)
  }
  const last = [...new Set(column.values())].sort((a, b) => a - b).at(-1)!
  const rows = new Map<string, Row[]>([...column.keys()].map((k) => [k, []]))
  const edges: (EdgeIn & { strands: Strand[] })[] = []
  const add = (l: Link, block: string, side: Side) => {
    const pins = l.pins.filter((q) => home(q) === block)
    const volts = ['spi', 'i2c', 'uart'].includes(l.function) ? voltsLabel(l.level_v) : null
    if (rows.get(block)!.some((r) => r.key === l.id && r.side === side)) return
    rows.get(block)!.push({
      key: l.id, side, pins: pins.map((q) => `${id}:${q}`), strong: cut(pins.map((q) => names.get(q)!).join(' '), 16), text: '',
      // Of a bus between chips, also the voltage it works at. Never that alone: it would be read as a supply.
      chip: { text: cut(words.fn(l.function), 6), fn: l.function, ...(volts === null ? {} : { volts }) },
    })
  }
  for (const l of signals) {
    const homes = [...new Set(l.pins.map(home))]
    if (homes.length < 2) continue
    // From the middle one to each of the others; if it is not there, from the first chip.
    const centre = homes.includes(hub.id) ? hub.id : homes.find((h) => !h.startsWith('~')) ?? homes[0]!
    for (const other of homes) {
      if (other === centre) continue
      const [a, b] = [column.get(centre)!, column.get(other)!]
      add(l, centre, sideTowards(a, b, last))
      add(l, other, sideTowards(b, a, last))
      edges.push({
        id: `${l.id}/${other}`, from: { block: centre, row: l.id }, to: { block: other, row: l.id },
        strands: [{ fn: l.function, net: null, wire: null, pins: l.pins.map((q) => `${id}:${q}`), target: { kind: 'pin', id: `${id}:${l.pins.find((q) => home(q) === centre)!}` } }],
      })
    }
  }
  const battery = batteryNets(x)
  for (const l of p.links.filter(isRail)) {
    // The voltage of a supply that is not made inside is the one that comes in by its pins.
    const lines = l.pins.flatMap((q) => x.netsOfPin.get(`${id}:${q}`)?.[0] ?? [])
    const comes = l.level_v ?? lines.find((n) => n.voltage_v !== null)?.voltage_v ?? null
    const ofBattery = lines.some((n) => battery.has(n.id))
    for (const block of new Set(l.pins.map(home))) {
      const pins = l.pins.filter((q) => home(q) === block)
      const its = pins.map((q) => names.get(q)!)
      const c = column.get(block)!
      rows.get(block)!.push({
        key: `=${l.id}`, side: c >= 3 ? 'right' : 'left', pins: pins.map((q) => `${id}:${q}`), strong: cut(its.length > 2 ? `${its[0]!} ×${its.length}` : its.join(' '), 16), text: '',
        chip: { text: cut(voltsLabel(comes, ofBattery) ?? l.id.toUpperCase(), 6), fn: l.function },
      })
    }
  }
  return draw([
    ...p.devices.map((d): Draft => ({ id: d.id, column: column.get(d.id)!, name: d.name, sub: d.id, target: null, main: d === hub, terminated: false, rows: rows.get(d.id)! })),
    ...connectors.map(({ id: b, c }): Draft => ({ id: b, column: column.get(b)!, name: c.id, sub: c.family, target: null, main: false, terminated: false, rows: rows.get(b)! })),
  ].filter((d) => d.rows.length > 0), edges, 168)
}
