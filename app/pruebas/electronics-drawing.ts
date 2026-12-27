// What is trodden on in a drawing of a schematic: blocks on blocks, lines over blocks, lines along other lines. For the tests.
import type { PlacedBlock, PlacedEdge } from '../src/electronics/layout.ts'
import type { Scheme } from '../src/electronics/scheme.ts'

export interface Drawn { width: number; height: number; blocks: PlacedBlock[]; edges: PlacedEdge[] }

/** `near`: how close two lines side by side may be. */
export function wrongIn(p: Drawn, near = 9.9): string[] {
  const out: string[] = []
  for (const [i, a] of p.blocks.entries()) {
    if (a.x < -0.01 || a.y < -0.01 || a.x + a.width > p.width + 0.01 || a.y + a.height > p.height + 0.01) out.push(`${a.id} sticks out`)
    for (const b of p.blocks.slice(i + 1)) if (a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height) out.push(`${a.id} on ${b.id}`)
  }
  const segments = p.edges.flatMap((e) => e.points.slice(1).map((q, i) => ({ id: e.id, a: e.points[i]!, b: q })))
  for (const s of segments) {
    if (Math.abs(s.a[0] - s.b[0]) > 0.01 && Math.abs(s.a[1] - s.b[1]) > 0.01) out.push(`${s.id} goes askew`)
    const [x0, x1, y0, y1] = [Math.min(s.a[0], s.b[0]), Math.max(s.a[0], s.b[0]), Math.min(s.a[1], s.b[1]), Math.max(s.a[1], s.b[1])]
    if (x0 < -0.01 || y0 < -0.01 || x1 > p.width + 0.01 || y1 > p.height + 0.01) out.push(`${s.id} goes out of the paper`)
    for (const b of p.blocks) if (x0 < b.x + b.width - 0.01 && x1 > b.x + 0.01 && y0 < b.y + b.height - 0.01 && y1 > b.y + 0.01) out.push(`${s.id} over ${b.id}`)
  }
  for (const [i, s] of segments.entries()) {
    for (const r of segments.slice(i + 1)) {
      if (r.id === s.id) continue
      for (const [k, o] of [[0, 1], [1, 0]] as const) {
        const [s0, s1, r0, r1] = [Math.min(s.a[o], s.b[o]), Math.max(s.a[o], s.b[o]), Math.min(r.a[o], r.b[o]), Math.max(r.a[o], r.b[o])]
        if (Math.abs(s.a[k] - s.b[k]) < 0.01 && Math.abs(r.a[k] - r.b[k]) < 0.01 && Math.abs(s.a[k] - r.a[k]) < near && s1 > s0 && r1 > r0 && Math.min(s1, r1) - Math.max(s0, r0) > 0.01) out.push(`${s.id} along ${r.id}`)
      }
    }
  }
  return out
}

/** Several lines may come to one row (a pin with two wires, a line inside a board that goes to two chips): those share their end. */
export function troddenOn(s: Scheme): string[] {
  const rows = new Map(s.blocks.flatMap((b) => b.place.rows.map((r) => [`${r.x}/${r.y}`, r] as const)))
  const shared = new Set<string>()
  for (const [i, a] of s.lines.entries()) {
    for (const b of s.lines.slice(i + 1)) {
      const ends = (l: typeof a) => [l.place.points[0]!, l.place.points.at(-1)!].map(([x, y]) => `${x}/${y}`)
      if (ends(a).some((e) => ends(b).includes(e))) shared.add(`${a.id} along ${b.id}`)
    }
  }
  const out = wrongIn({ width: s.width, height: s.height, blocks: s.blocks.map((b) => b.place), edges: s.lines.map((l) => l.place) }).filter((w) => !shared.has(w))
  for (const l of s.lines) for (const [x, y] of [l.place.points[0]!, l.place.points.at(-1)!]) if (!rows.has(`${x}/${y}`)) out.push(`${l.id} ends at no row`)
  return out
}
