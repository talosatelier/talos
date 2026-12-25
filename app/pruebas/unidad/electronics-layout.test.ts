// The places of a schematic: nothing on top of anything, whatever the design, and always the same.
import assert from 'node:assert/strict'
import test from 'node:test'
import { layout, ROW, sideTowards, type BlockIn, type EdgeIn } from '../../src/electronics/layout.ts'
import { wrongIn } from '../electronics-drawing.ts'

/** Numbers by chance that are always the same. */
function dice(seed: number): (n: number) => number {
  let s = seed
  return (n) => {
    s = (Math.imul(s ^ (s >>> 15), 0x2c1b3c6d) + 0x9e3779b9) | 0
    return Math.abs(s ^ (s >>> 13)) % n
  }
}
function byChance(seed: number): { blocks: BlockIn[]; edges: EdgeIn[] } {
  const d = dice(seed)
  const columns = 1 + d(5)
  const blocks: BlockIn[] = Array.from({ length: 1 + d(18) }, (_, i) => ({ id: `b${i}`, column: d(columns), width: 100 + d(9) * 10, head: 2 + d(2), left: [], right: [] }))
  const last = new Set(blocks.map((b) => b.column)).size - 1
  const order = [...new Set(blocks.map((b) => b.column))].sort((a, b) => a - b)
  const edges: EdgeIn[] = []
  for (let i = 0; i < d(40); i++) {
    const [a, b] = [blocks[d(blocks.length)]!, blocks[d(blocks.length)]!]
    const [ca, cb] = [order.indexOf(a.column), order.indexOf(b.column)]
    a[sideTowards(ca, cb, last)].push(`${i}a`)
    b[sideTowards(cb, ca, last)].push(`${i}b`)
    edges.push({ id: `e${i}`, from: { block: a.id, row: `${i}a` }, to: { block: b.id, row: `${i}b` } })
  }
  return { blocks, edges }
}
test('nothing is trodden on, in 600 drawings made by chance; each line starts and ends at its rows', () => {
  for (let seed = 1; seed <= 600; seed++) {
    const { blocks, edges } = byChance(seed)
    const p = layout(blocks, edges, { margin: 40, gap: 1 })
    assert.deepEqual(wrongIn(p), [], `drawing ${seed}`)
    const rows = new Map(p.blocks.flatMap((b) => b.rows.map((r) => [`${b.id}/${r.key}`, r] as const)))
    for (const [i, e] of p.edges.entries()) {
      const { from, to } = edges[i]!
      const [a, b] = [rows.get(`${from.block}/${from.row}`)!, rows.get(`${to.block}/${to.row}`)!]
      assert.deepEqual([e.points[0], e.points.at(-1)], [[a.x, a.y], [b.x, b.y]], `drawing ${seed}, line ${e.id}`)
    }
  }
})

test('the same design always gives the same drawing', () => {
  for (const seed of [3, 77, 401]) {
    const { blocks, edges } = byChance(seed)
    assert.deepEqual(layout(blocks, edges, { margin: 40, gap: 1 }), layout(structuredClone(blocks), structuredClone(edges), { margin: 40, gap: 1 }))
  }
})

test('two blocks joined by a line are at the same height, and the line goes straight; with nothing, nothing', () => {
  const p = layout(
    [{ id: 'a', column: 0, width: 100, head: 2, left: [], right: ['1'] }, { id: 'b', column: 3, width: 100, head: 4, left: ['2'], right: [] }],
    [{ id: 'e', from: { block: 'a', row: '1' }, to: { block: 'b', row: '2' } }], { margin: 40, gap: 1 },
  )
  assert.equal(new Set(p.edges[0]!.points.map((q) => q[1])).size, 1)
  assert.equal(p.blocks[0]!.y - p.blocks[1]!.y, 2 * ROW)
  assert.deepEqual(layout([], [], { margin: 40, gap: 1 }), { width: 0, height: 0, blocks: [], edges: [] })
})

test('where the labels have a second part, that side of that column keeps more room, and the others the same', () => {
  const blocks = [{ id: 'a', column: 0, width: 60, head: 1, left: [], right: ['1'] }, { id: 'b', column: 1, width: 60, head: 1, left: ['2'], right: ['3'] }, { id: 'c', column: 2, width: 60, head: 1, left: ['4'], right: [] }]
  const edges = [{ id: 'e', from: { block: 'a', row: '1' }, to: { block: 'b', row: '2' } }, { id: 'f', from: { block: 'b', row: '3' }, to: { block: 'c', row: '4' } }]
  const o = { margin: 40, gap: 1, bare: new Set(['0:left', '2:right']) }
  const [p, q] = [layout(blocks, edges, o), layout(blocks, edges, { ...o, more: new Map([['1:right', 28]]) })]
  const x = (of: typeof p) => of.blocks.map((b) => b.x)
  assert.deepEqual([x(q)[0], x(q)[1], x(q)[2]], [x(p)[0], x(p)[1], x(p)[2]! + 28])
  assert.equal(q.width, p.width + 28)
})

test('the margin beside the blocks, where the labels go, has no line but the one of its row', () => {
  for (let seed = 1; seed <= 200; seed++) {
    const { blocks, edges } = byChance(seed)
    const p = layout(blocks, edges, { margin: 40, gap: 1 })
    for (const b of p.blocks) {
      for (const r of b.rows) {
        const [x0, x1] = r.side === 'left' ? [r.x - 34, r.x] : [r.x, r.x + 34]
        for (const e of p.edges) {
          for (const [i, q] of e.points.slice(1).entries()) {
            const a = e.points[i]!
            if (a[0] !== q[0] || a[1] === q[1]) continue
            assert.ok(!(a[0] > x0 && a[0] < x1 && Math.min(a[1], q[1]) < r.y + 8 && Math.max(a[1], q[1]) > r.y - 8), `drawing ${seed}: ${e.id} through the label of ${b.id}/${r.key}`)
          }
        }
      }
    }
  }
})

test('a design of 500 components and 2000 wires is placed in seconds', () => {
  const d = dice(9)
  const blocks: BlockIn[] = Array.from({ length: 500 }, (_, i) => ({ id: `b${i}`, column: i % 5, width: 150, head: 2, left: [], right: [] }))
  const edges: EdgeIn[] = Array.from({ length: 2000 }, (_, i) => {
    const [a, b] = [blocks[d(500)]!, blocks[d(500)]!]
    a[sideTowards(a.column, b.column, 4)].push(`${i}a`)
    b[sideTowards(b.column, a.column, 4)].push(`${i}b`)
    return { id: `e${i}`, from: { block: a.id, row: `${i}a` }, to: { block: b.id, row: `${i}b` } }
  })
  const t0 = performance.now()
  const p = layout(blocks, edges, { margin: 40, gap: 1 })
  assert.equal(p.edges.length, 2000)
  assert.ok(performance.now() - t0 < 30_000, `${performance.now() - t0} ms`)
})
