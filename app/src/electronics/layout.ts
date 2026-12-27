// Places the blocks of a schematic and the lines between them. Pure: the same drawing always gives the same places.
//
// How it is known that nothing is trodden on. The blocks go in columns, and between two columns there is a channel. All that is horizontal
// (the row of a pin, or the lane by which a line crosses a column between two blocks) goes on the rows of a grid, one thing on each row of a
// column. All that is vertical goes in a channel, each line on its own track wherever it would touch another one. Two lines that come into a
// channel at the same height, one from each side, are kept apart by their tracks: that of the left turns first. If they cannot all be, the odd
// columns go half a row lower, and then no two are at the same height. Beside the blocks, each channel keeps a margin with no tracks, for the
// labels.

export const ROW = 20
/** What it counts that two lines go one over the other: more than all the crossings there may be. */
const OVER = 10_000
/** What is kept beside the blocks where there are no labels. */
const BARE = 14
/** From one track of a channel to the next: a ribbon is up to 10 wide. */
const TRACK = 15
export type Side = 'left' | 'right'

export interface BlockIn {
  id: string
  /** From left to right. Those with nothing are taken out. */
  column: number
  width: number
  /** Rows its name takes, before those of its pins. */
  head: number
  /** Its pins, by side. They are put in the order that crosses the least. */
  left: string[]
  right: string[]
}
export interface EdgeIn {
  id: string
  /** The two rows it joins: that of a block further to the left goes first. */
  from: { block: string; row: string }
  to: { block: string; row: string }
}
export interface LayoutOptions {
  /** What is kept beside the blocks for the labels, on each side of a channel that has any line. */
  margin: number
  /** Beside those with no labels on that side (`<column>:<side>`), less. */
  bare?: ReadonlySet<string>
  /** Beside those whose labels are longer (`<column>:<side>`), this much more. */
  more?: ReadonlyMap<string, number>
  /** Rows between two blocks with nothing in between. */
  gap: number
}
export interface PlacedRow { key: string; side: Side; x: number; y: number }
export interface PlacedBlock { id: string; column: number; x: number; y: number; width: number; height: number; rows: PlacedRow[] }
export interface PlacedEdge { id: string; points: [number, number][] }
export interface Placed { width: number; height: number; blocks: PlacedBlock[]; edges: PlacedEdge[] }

/** By which side a line goes out of a block to get to another one. In the same column, by the outside; if not, straight to it. */
export const sideTowards = (column: number, other: number, last: number): Side => (other > column || (other === column && column === last && last > 0) ? 'right' : 'left')

interface Block extends BlockIn { at: number; size: number; row: Map<string, { side: Side; i: number }> }
interface Edge { id: string; a: Block; aRow: string; b: Block; bRow: string; lanes: { column: number; gap: number; y: number }[] }

const median = (xs: number[]): number => {
  const s = [...xs].sort((a, b) => a - b)
  return s.length === 0 ? 0 : (s[(s.length - 1) >> 1]! + s[s.length >> 1]!) / 2
}
/** Stable, and by text when they are the same: never by the order something was walked in. */
const by = <T>(xs: T[], f: (x: T) => number): T[] => xs.map((x, i) => [f(x), i, x] as const).sort((p, q) => p[0] - q[0] || p[1] - q[1]).map((p) => p[2])

export function layout(blocks: readonly BlockIn[], edges: readonly EdgeIn[], o: LayoutOptions): Placed {
  if (blocks.length === 0) return { width: 0, height: 0, blocks: [], edges: [] }
  return attempt(blocks, edges, o, 0) ?? attempt(blocks, edges, o, 0.5)!
}

/** `lower`: how much lower the odd columns go, in rows. Null: with that, two lines would go one over the other. */
function attempt(blocks: readonly BlockIn[], edges: readonly EdgeIn[], { margin, gap, bare, more }: LayoutOptions, lower: number): Placed | null {
  const used = [...new Set(blocks.map((b) => b.column))].sort((a, b) => a - b)
  const columns: Block[][] = used.map(() => [])
  const known = new Map<string, Block>()
  for (const b of blocks) {
    const x: Block = { ...b, column: used.indexOf(b.column), left: [...b.left], right: [...b.right], at: 0, size: b.head + Math.max(b.left.length, b.right.length, 0), row: new Map() }
    columns[x.column]!.push(x)
    known.set(b.id, x)
  }
  const number = (b: Block) => {
    b.row.clear()
    for (const side of ['left', 'right'] as const) b[side].forEach((k, i) => b.row.set(`${side}:${k}`, { side, i }))
  }
  for (const b of known.values()) number(b)
  const last = columns.length - 1
  const lines: Edge[] = edges.map(({ id, from, to }) => {
    const [a, b] = [known.get(from.block)!, known.get(to.block)!]
    return a.column <= b.column ? { id, a, aRow: from.row, b, bRow: to.row, lanes: [] } : { id, a: b, aRow: to.row, b: a, bRow: from.row, lanes: [] }
  })
  const sideOf = (b: Block, other: Block): Side => sideTowards(b.column, other.column, last)
  const shift = (column: number): number => (column % 2 === 1 ? lower : 0)
  /** The height of a row, in rows. */
  const heightOf = (b: Block, other: Block, key: string): number => b.at + b.head + b.row.get(`${sideOf(b, other)}:${key}`)!.i + 0.5 + shift(b.column)
  const ends = (e: Edge): [number, number] => [heightOf(e.a, e.b, e.aRow), heightOf(e.b, e.a, e.bRow)]
  const of = new Map<Block, Edge[]>([...known.values()].map((b) => [b, []]))
  for (const e of lines) {
    of.get(e.a)!.push(e)
    if (e.b !== e.a) of.get(e.b)!.push(e)
  }

  /** How many rows there have to be over each block of a column, and under the last one: what is asked for, or its lanes with one free at each side. */
  const room = (lanes: Map<string, number>, column: number, i: number): number => {
    const n = lanes.get(`${column}/${i}`) ?? 0
    return n > 0 ? n + 1 : i === 0 || i === columns[column]!.length ? 0 : gap
  }
  /** Each column in its order, each block as near as it can be to what it is joined to. */
  const settle = (column: Block[], c: number, lanes: Map<string, number>, wanted: (b: Block) => number | null) => {
    // Joined in groups that touch: a group goes to the middle of what its blocks want.
    const groups: { blocks: Block[]; want: number[]; at: number; size: number }[] = []
    column.forEach((b, i) => {
      const before = i === 0 ? 0 : room(lanes, c, i)
      const w = wanted(b)
      let g = { blocks: [b], want: w === null ? [] : [w], at: w ?? (groups.at(-1) ? groups.at(-1)!.at + groups.at(-1)!.size + before : 0), size: b.size }
      let space = before
      for (;;) {
        const p = groups.at(-1)
        if (!p || p.at + p.size + space <= g.at) break
        groups.pop()
        const want = [...p.want, ...g.want.map((y) => y - p.size - space)]
        g = { blocks: [...p.blocks, ...g.blocks], want, at: want.length > 0 ? Math.round(median(want)) : p.at, size: p.size + space + g.size }
        space = p.blocks[0] === column[0] ? 0 : room(lanes, c, column.indexOf(p.blocks[0]!))
      }
      groups.push(g)
    })
    // What is joined to no other column has no height of its own: it goes against what comes after it, and not where the paper begins.
    const free = groups.findIndex((g) => g.want.length > 0)
    for (let i = free - 1; i >= 0; i--) groups[i]!.at = groups[i + 1]!.at - room(lanes, c, column.indexOf(groups[i + 1]!.blocks[0]!)) - groups[i]!.size
    for (const g of groups) {
      let y = g.at
      for (const b of g.blocks) {
        if (b !== g.blocks[0]) y += room(lanes, c, column.indexOf(b))
        b.at = y
        y += b.size
      }
    }
  }
  const wants = (b: Block): number | null => {
    const ys = of.get(b)!.filter((e) => e.a !== e.b && e.a.column !== e.b.column).map((e) => {
      const [ya, yb] = ends(e)
      return e.a === b ? yb - (ya - b.at) : ya - (yb - b.at)
    })
    return ys.length > 0 ? Math.round(median(ys)) : null
  }
  /** The rows of each side, by the height of what they go to. */
  const sortRows = () => {
    for (const b of known.values()) {
      const goes = new Map<string, number[]>()
      for (const e of of.get(b)!) {
        const [ya, yb] = ends(e)
        if (e.a === b) goes.set(`${sideOf(b, e.b)}:${e.aRow}`, [...(goes.get(`${sideOf(b, e.b)}:${e.aRow}`) ?? []), yb])
        if (e.b === b) goes.set(`${sideOf(b, e.a)}:${e.bRow}`, [...(goes.get(`${sideOf(b, e.a)}:${e.bRow}`) ?? []), ya])
      }
      for (const side of ['left', 'right'] as const) b[side] = by(b[side], (k) => { const ys = goes.get(`${side}:${k}`); return ys ? median(ys) : 1e9 })
      number(b)
    }
  }
  /** Those of one column weigh more: what goes in a chain stays in its order. */
  const length = (): number => lines.reduce((s, e) => { const [a, b] = ends(e); return s + Math.abs(a - b) * (e.a.column === e.b.column ? 3 : 1) }, 0)

  const none = new Map<string, number>()
  columns.forEach((column, c) => settle(column, c, none, () => null))
  const arrange = (lanes: Map<string, number>) => {
    for (let round = 0; round < 4; round++) {
      for (const c of round % 2 === 0 ? columns.keys() : [...columns.keys()].reverse()) settle(columns[c]!, c, lanes, wants)
      sortRows()
    }
  }
  arrange(none)
  // Two blocks one over the other change places if what comes out is shorter. Only in drawings it does not take long in.
  if (known.size <= 80 && lines.length <= 400) {
    for (let better = true, round = 0; better && round < 6; round++) {
      better = false
      for (const [c, column] of columns.entries()) {
        for (let i = 0; i + 1 < column.length; i++) {
          const before = length()
          const kept = column.map((b) => b.at)
          const swap = () => { [column[i], column[i + 1]] = [column[i + 1]!, column[i]!] }
          swap()
          settle(column, c, none, wants)
          if (length() < before - 1) better = true
          else {
            swap()
            column.forEach((b, j) => { b.at = kept[j]! })
          }
        }
      }
      if (better) arrange(none)
    }
  }

  // ---------------------------------------------------------------- by which gaps each line crosses the columns in between
  const counts = new Map<string, number>()
  for (const e of lines) {
    if (e.b.column - e.a.column < 2) continue
    const [from, to] = ends(e)
    // The shortest way: for each gap of each column, how far it is to get to it from the gaps of the one before.
    let ways: { y: number; cost: number; path: number[] }[] = [{ y: from, cost: 0, path: [] }]
    for (let c = e.a.column + 1; c < e.b.column; c++) {
      const column = columns[c]!
      ways = Array.from({ length: column.length + 1 }, (_, g) => {
        const over = column[g - 1]
        const under = column[g]
        const taken = counts.get(`${c}/${g}`) ?? 0
        const y = over && under ? (over.at + over.size + under.at) / 2 : over ? over.at + over.size + 1 + taken : under!.at - 1 - taken
        const best = ways.reduce((p, w) => (w.cost + Math.abs(w.y - y) < p.cost + Math.abs(p.y - y) ? w : p))
        return { y, cost: best.cost + Math.abs(best.y - y), path: [...best.path, g] }
      })
    }
    const best = ways.reduce((p, w) => (w.cost + Math.abs(w.y - to) < p.cost + Math.abs(p.y - to) ? w : p))
    best.path.forEach((g, i) => {
      const column = e.a.column + 1 + i
      e.lanes.push({ column, gap: g, y: 0 })
      counts.set(`${column}/${g}`, (counts.get(`${column}/${g}`) ?? 0) + 1)
    })
  }
  // With the gaps as wide as their lanes, everything is settled again in the same order.
  if (counts.size > 0) for (let round = 0; round < 3; round++) for (const [c, column] of columns.entries()) settle(column, c, counts, wants)
  for (const [c, column] of columns.entries()) {
    for (let g = 0; g <= column.length; g++) {
      const through = lines.filter((e) => e.lanes.some((l) => l.column === c && l.gap === g))
      const over = column[g - 1]
      const first = over ? over.at + over.size : column[0]!.at - through.length - 1
      by(through, (e) => { const [a, b] = ends(e); return a + b }).forEach((e, i) => { e.lanes.find((l) => l.column === c)!.y = first + i + 0.5 + shift(c) })
    }
  }

  // ---------------------------------------------------------------- the tracks of each channel
  interface Run { edge: Edge; order: number; low: number; high: number; at: [Side, number][]; track: number }
  const channels: Run[][] = Array.from({ length: columns.length + 1 }, () => [])
  for (const e of lines) {
    const [ya, yb] = ends(e)
    if (e.a.column === e.b.column) {
      // Both ends come from the column, which is at one side of the channel.
      const right = sideOf(e.a, e.b) === 'right'
      const from: Side = right ? 'left' : 'right'
      channels[e.a.column + (right ? 1 : 0)]!.push({ edge: e, order: 0, low: Math.min(ya, yb), high: Math.max(ya, yb), at: [[from, ya], [from, yb]], track: 0 })
      continue
    }
    const heights = [ya, ...e.lanes.map((l) => l.y), yb]
    heights.slice(1).forEach((y, i) => channels[e.a.column + 1 + i]!.push({ edge: e, order: i, low: Math.min(heights[i]!, y), high: Math.max(heights[i]!, y), at: [['left', heights[i]!], ['right', y]], track: 0 }))
  }
  /** On the same track they would touch: a whole row is left between the two. */
  const touch = (p: Run, q: Run): boolean => p.low < q.high + 0.9 && q.low < p.high + 0.9
  /** How many times what comes in to one goes through the vertical of the other. */
  const crossings = (p: Run, q: Run): number => {
    const through = (r: Run, s: Run) => r.at.filter(([side, y]) => y > s.low && y < s.high && (side === 'left' ? s.track < r.track : s.track > r.track)).length
    return through(p, q) + through(q, p) + (over(p, q) || over(q, p) ? OVER : 0)
  }
  /** At the same height, one from each side, and the one of the left goes further than where the other turns. */
  const over = (l: Run, r: Run): boolean => l.track >= r.track && l.at.some(([s1, y1]) => s1 === 'left' && r.at.some(([s2, y2]) => s2 === 'right' && Math.abs(y1 - y2) < 0.1))
  let clash = false
  const tracks = channels.map((runs) => {
    for (const r of by(runs, (x) => x.high - x.low)) {
      const mine = new Set(runs.filter((q) => q !== r && q.track > 0 && touch(r, q)).map((q) => q.track))
      let t = 1
      while (mine.has(t)) t++
      r.track = t
    }
    if (runs.length > 1 && runs.length <= 250) {
      const most = Math.max(...runs.map((r) => r.track)) + 1
      const cost = (r: Run) => runs.reduce((s, q) => s + (q === r ? 0 : crossings(r, q)), 0)
      for (let better = true, round = 0; better && round < 12; round++) {
        better = false
        for (const r of runs) {
          for (let t = 1; t <= most; t++) {
            if (t === r.track) continue
            const was = r.track
            const others = runs.filter((q) => q !== r && q.track === t && touch(r, q))
            // To a free track, or changing places with the only one there, if that one fits where this one was.
            const other = others.length === 1 ? others[0]! : null
            if (others.length > 1 || (other && runs.some((q) => q !== r && q !== other && q.track === was && touch(other, q)))) continue
            const before = cost(r) + (other ? cost(other) : 0)
            r.track = t
            if (other) other.track = was
            if (cost(r) + (other ? cost(other) : 0) < before) better = true
            else {
              r.track = was
              if (other) other.track = t
            }
          }
        }
      }
    }
    if (runs.some((p, i) => runs.some((q, j) => i !== j && over(p, q)))) clash = true
    // The tracks nobody is on any more are not left as holes.
    const kept = [...new Set(runs.map((r) => r.track))].sort((a, b) => a - b)
    for (const r of runs) r.track = kept.indexOf(r.track)
    return kept.length
  })

  if (clash && lower === 0) return null

  // ---------------------------------------------------------------- where each thing is, in pixels
  const widths = columns.map((column) => Math.max(...column.map((b) => b.width)))
  const xOf: number[] = []
  const channelAt: number[] = []
  /** To the right of the blocks of a column, or to its left. */
  const beside = (column: number, side: Side): number => (bare?.has(`${used[column]}:${side}`) ? BARE : margin + (more?.get(`${used[column]}:${side}`) ?? 0))
  let x = 0
  for (let c = 0; c <= columns.length; c++) {
    channelAt.push(x)
    const [before, after] = [c > 0 ? beside(c - 1, 'right') : 0, c < columns.length ? beside(c, 'left') : 0]
    const outside = c === 0 || c === columns.length
    // Outside there is something at one side only.
    // Outside and with no line, only the labels there are.
    const alone = outside ? (bare && before + after !== BARE ? before + after : 0) : Math.max(before, after)
    x += tracks[c] === 0 ? alone : (tracks[c]! - 1) * TRACK + before + after + (outside ? TRACK / 2 : 0)
    if (c < columns.length) {
      xOf.push(x)
      x += widths[c]!
    }
  }
  const trackX = (c: number, track: number): number => channelAt[c]! + (c === 0 ? TRACK / 2 : beside(c - 1, 'right')) + track * TRACK
  const heights = [...known.values()].flatMap((b) => [b.at + shift(b.column), b.at + b.size + shift(b.column)]).concat(lines.flatMap((e) => e.lanes.flatMap((l) => [l.y - 0.5, l.y + 0.5])))
  const top = Math.min(...heights)
  const yOf = (row: number): number => (row - top) * ROW
  const placed: PlacedBlock[] = blocks.map(({ id }) => {
    const b = known.get(id)!
    // In a column of several widths, the narrow ones go against the middle of it.
    const bx = xOf[b.column]! + (widths[b.column]! - b.width) / 2
    return {
      id, column: b.column, x: bx, y: yOf(b.at + shift(b.column)), width: b.width, height: b.size * ROW,
      rows: [...b.row].map(([k, { side, i }]) => ({ key: k.slice(side.length + 1), side, x: side === 'left' ? bx : bx + b.width, y: yOf(b.at + b.head + i + 0.5 + shift(b.column)) })),
    }
  })
  const run = new Map<Edge, Run[]>(lines.map((e) => [e, []]))
  channels.forEach((runs, c) => { for (const r of runs) run.get(r.edge)![r.order] = Object.assign(r, { x: trackX(c, r.track) }) })
  const paths: PlacedEdge[] = lines.map((e, i) => {
    const edgeX = (b: Block, other: Block) => xOf[b.column]! + widths[b.column]! / 2 + (sideOf(b, other) === 'right' ? 1 : -1) * (b.width / 2)
    const [ya, yb] = ends(e)
    const points: [number, number][] = [[edgeX(e.a, e.b), yOf(ya)]]
    const hs = [ya, ...e.lanes.map((l) => l.y), yb]
    run.get(e)!.forEach((r, j) => { points.push([(r as Run & { x: number }).x, yOf(hs[j]!)], [(r as Run & { x: number }).x, yOf(hs[j + 1]!)]) })
    points.push([edgeX(e.b, e.a), yOf(yb)])
    // As it was asked for: from its first row to its second.
    if (edges[i]!.from.block !== e.a.id || edges[i]!.from.row !== e.aRow) points.reverse()
    return { id: e.id, points }
  })
  return { width: x, height: yOf(Math.max(...heights)), blocks: placed, edges: paths }
}
