// Where the arrows go in the drawings of «Electronics», which one is the stop of Tab, and when the page takes the keyboard.
import assert from 'node:assert/strict'
import test from 'node:test'
import { words } from '../../src/electronics/names.ts'
import { index } from '../../src/electronics/related.ts'
import { nextStop, stopFor, takesFocus, WAYS, type Stop, type Way } from '../../src/electronics/roving.ts'
import { inside, neighbours, overview, type Scheme } from '../../src/electronics/scheme.ts'
import { openedOf } from '../electronics-design.mjs'

const x = index(openedOf())
/** What can be gone to in a schematic, where it is drawn: its boards, and the pins written in them. `opens`: the chips are buttons too. */
function stopsOf(s: Scheme, opens: boolean): (Stop & { name: string })[] {
  return s.blocks.flatMap((b) => {
    const { x: left, y: top, width, height } = b.place
    const head = b.target !== null || (opens && !b.id.startsWith('~')) ? [{ name: b.id, x: left + width / 2, y: top + height / 2, block: b.id, side: null }] : []
    const pins = new Map(b.rows.map((q) => [`${q.side}:${q.key}`, q.pins.length]))
    return [...head, ...(b.symbol ? [] : b.place.rows.filter((r) => pins.get(`${r.side}:${r.key}`) === 1).map((r) => ({ name: `${b.id}/${r.side}:${r.key}`, x: r.x, y: r.y, block: b.id, side: r.side })))]
  })
}
const go = (all: Stop[], from: number, way: Way): number => nextStop(all, from, way) ?? from

test('with the arrows one gets to every board and to every pin written in it, from the one the keyboard comes in by', () => {
  for (const [name, s, opens] of [['all', overview(x, words()), false], ['knee', neighbours(x, 'knee', words()), false], ['computer', neighbours(x, 'computer', words()), false], ['inside', inside(x, 'knee', words())!, true]] as const) {
    const all = stopsOf(s, opens)
    const seen = new Set([0])
    for (const i of seen) for (const way of WAYS) seen.add(go(all, i, way))
    assert.deepEqual(all.filter((_, i) => !seen.has(i)).map((a) => a.name), [], name)
    assert.ok(all.length > s.blocks.length || name === 'all', `${name}: there are pins to go to`)
  }
})

test('sideways one goes from board to board, without going into their pins; down, into its own', () => {
  const all = stopsOf(neighbours(x, 'knee', words()), false)
  const knee = all.findIndex((a) => a.name === 'knee')
  for (const way of ['left', 'right'] as const) {
    const to = all[go(all, knee, way)]!
    assert.notEqual(to.block, 'knee')
    assert.equal(to.side, null, to.name)
  }
  const first = go(all, knee, 'down')
  assert.equal(all[first]!.block, 'knee')
  assert.notEqual(all[first]!.side, null)
  assert.equal(go(all, first, 'up'), knee)
  const second = go(all, first, 'down')
  assert.deepEqual([all[second]!.block, all[second]!.side], ['knee', all[first]!.side])
  assert.ok(all[second]!.y > all[first]!.y)
  assert.equal(go(all, second, 'up'), first)
  // To its other side, and out of it by the one it is on.
  const left = all.findIndex((a) => a.block === 'knee' && a.side === 'left')
  if (left >= 0 && all.some((a) => a.block === 'knee' && a.side === 'right')) assert.deepEqual([all[go(all, left, 'right')]!.block, all[go(all, left, 'right')]!.side], ['knee', 'right'])
})

test('from the battery to the boards of the motors, to the right, without going twice through any', () => {
  const all = stopsOf(overview(x, words()), false)
  const seen = [all.findIndex((a) => a.name === 'battery')]
  const name = () => all[seen.at(-1)!]!.name
  for (let i = 0; i < 6 && !['hip', 'knee'].includes(name()); i++) seen.push(go(all, seen.at(-1)!, name() === 'end' ? 'up' : 'right'))
  assert.ok(['hip', 'knee'].includes(name()), seen.map((i) => all[i]!.name).join(' '))
  assert.equal(new Set(seen).size, seen.length)
})

test('where there are no boards, the nearest one that way: what is to one side costs more than what is ahead', () => {
  const pin = (x: number, y: number): Stop => ({ x, y, block: null, side: null })
  const all = [pin(0, 0), pin(0, 20), pin(100, 0), pin(60, 90)]
  assert.deepEqual([nextStop(all, 0, 'down'), nextStop(all, 0, 'right'), nextStop(all, 0, 'up'), nextStop(all, 0, 'left')], [1, 2, null, null])
})

test('one stop of Tab, whatever changes in the drawing', () => {
  const all = ['a', 'b', 'c']
  assert.equal(stopFor(all, { active: 'c', moved: { at: 'b', entry: 'a' }, entry: 'a' }), 'c', 'the one that has the keyboard')
  assert.equal(stopFor(all, { active: null, moved: { at: 'b', entry: 'a' }, entry: 'a' }), 'b', 'the last one it was at')
  assert.equal(stopFor(all, { active: null, moved: { at: 'b', entry: 'a' }, entry: 'c' }), 'c', 'something else is chosen')
  assert.equal(stopFor(all, { active: null, moved: { at: 'gone', entry: 'a' }, entry: 'a' }), 'a')
  assert.equal(stopFor(all, { active: 'elsewhere', moved: null, entry: null }), 'a')
  assert.equal(stopFor([], { active: null, moved: null, entry: null }), null)
})

test('a design that is ready does not take the keyboard from who is writing somewhere else', () => {
  const page = { contains: (n: unknown) => n === 'inside' }
  assert.equal(takesFocus({ first: true, active: 'box of the agent', page, nowhere: 'body' }), true, 'coming in')
  assert.equal(takesFocus({ first: false, active: 'box of the agent', page, nowhere: 'body' }), false)
  assert.equal(takesFocus({ first: false, active: 'inside', page, nowhere: 'body' }), true)
  assert.equal(takesFocus({ first: false, active: 'body', page, nowhere: 'body' }), true, 'what had it is gone')
  assert.equal(takesFocus({ first: false, active: null, page, nowhere: 'body' }), true)
})
