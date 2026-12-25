import assert from 'node:assert/strict'
import test from 'node:test'
import { countUpTo, linesOf, nearestTime, pointAt, rowAt, trackOf } from '../../src/machining/plan-path.ts'

const rows = (...r: number[][]) => new Float32Array(r.flat())
// Starts up, comes down, cuts 10 mm, goes up and comes back.
const MOVES = rows([0, 0, 0, 5], [1, 0, 0, -1], [1, 10, 0, -1], [0, 10, 0, 5], [0, 0, 0, 5])
const FEEDS = { feed: 100, plunge: 50, rapid: 1000 }
const near = (a: readonly number[], b: readonly number[], d = 1e-6) => assert.ok(a.length === b.length && a.every((x, i) => Math.abs(x - b[i]!) <= d), `${a} ≠ ${b}`)

test('the time of each move: at its feed, going down at the plunge feed, and rapids at theirs', () => {
  const t = trackOf(MOVES, FEEDS, null)
  near([...t.at], [0, 6 / 50, 6 / 50 + 10 / 100, 6 / 50 + 10 / 100 + 6 / 1000, 6 / 50 + 10 / 100 + 16 / 1000])
  assert.equal(t.total, t.at[4])
})

test('it takes in all what the plan says: the times of the page and of the program do not contradict each other', () => {
  const t = trackOf(MOVES, FEEDS, { cut: 2, rapid: 0.5 })
  near([t.total, t.at[2]!], [2.5, 2])
  near([trackOf(MOVES, FEEDS, { cut: 0, rapid: 0 }).total], [trackOf(MOVES, FEEDS, null).total], 0)
  assert.ok(Number.isFinite(trackOf(MOVES, { feed: 0, plunge: 0, rapid: 0 }, null).total), 'without feeds there is still a run')
})

test('where the tool is at each moment, also half way through a long move', () => {
  const t = trackOf(MOVES, FEEDS, { cut: 2.2, rapid: 1 })
  near(pointAt(t, 0), [0, 0, 5])
  near(pointAt(t, 1.2), [0, 0, -1])
  near(pointAt(t, 1.7), [5, 0, -1])
  near(pointAt(t, 99), [0, 0, 5])
  near(pointAt(t, -1), [0, 0, 5])
  assert.deepEqual([rowAt(t, 0), rowAt(t, 1.7), rowAt(t, 2.2), rowAt(t, 99)], [0, 1, 2, 4])
})

test('cuts and rapids apart, each knowing which move it is of', () => {
  const l = linesOf(MOVES)
  near([...l.cut], [0, 0, 5, 0, 0, -1, 0, 0, -1, 10, 0, -1])
  near([...l.rapid], [10, 0, -1, 10, 0, 5, 10, 0, 5, 0, 0, 5])
  assert.deepEqual([[...l.cutRows], [...l.rapidRows]], [[1, 2], [3, 4]])
  near([...l.rapidDistance], [0, 6, 6, 16])
  assert.deepEqual([0, 1, 2, 3, 9].map((r) => countUpTo(l.cutRows, r)), [0, 1, 2, 2, 2])
})

test('a move that goes nowhere is not drawn nor takes time', () => {
  const m = rows([0, 1, 1, 1], [1, 1, 1, 1], [1, 2, 1, 1])
  assert.equal(linesOf(m).cutRows.length, 1)
  near([trackOf(m, FEEDS, null).at[1]!], [0])
  assert.equal(linesOf(rows([0, 1, 1, 1])).cut.length, 0)
  assert.equal(trackOf(rows([0, 1, 1, 1]), FEEDS, { cut: 3, rapid: 1 }).total, 0)
})

test('the moment it goes closest to a point: that is where a fault is looked at', () => {
  const t = trackOf(MOVES, FEEDS, { cut: 2.2, rapid: 1 })
  near([nearestTime(t, [5, 0.1, -1])], [1.7], 1e-5)
  near([nearestTime(t, [-3, 0, -1])], [1.2], 1e-5)
})

test('two hundred thousand moves are ready in a moment', () => {
  const n = 200_000
  const m = new Float32Array((n + 1) * 4)
  for (let i = 0; i <= n; i++) m.set([i === 0 || i % 50 === 0 ? 0 : 1, 40 * Math.sin(i / 50), 30 * Math.cos(i / 41), -i / n], i * 4)
  const t0 = performance.now()
  const t = trackOf(m, FEEDS, { cut: 30, rapid: 2 })
  const l = linesOf(m)
  const ready = performance.now() - t0
  const t1 = performance.now()
  for (let i = 0; i < 10_000; i++) countUpTo(l.cutRows, rowAt(t, (i / 10_000) * t.total))
  const asked = performance.now() - t1
  assert.ok(ready < 1000, `${ready} ms`)
  assert.ok(asked < 500, `${asked} ms for 10 000 questions`)
})
