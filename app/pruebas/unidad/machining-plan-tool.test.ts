import assert from 'node:assert/strict'
import test from 'node:test'
import { toolProfile } from '../../src/machining/plan-tool.ts'
import { duration, toolName } from '../../src/machining/plan-names.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import type { Tool, ToolKind } from '../../src/machining/types.ts'
import { TOOL_KINDS } from '../../src/machining/types.ts'

const tool = (kind: ToolKind, more: Partial<Tool> = {}): Tool => ({
  id: 'x', number: 1, kind, d_mm: 6, holder_d_mm: 0, flutes: 2, flute_length_mm: 20, stickout_mm: 30, shank_d_mm: 6, material: 'carbide', coating: 'none', tip_angle_deg: null, corner_radius_mm: 0, thread: null, ...more,
})
const near = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-9, `${a} ≠ ${b}`)

test('each tool with its own tip: the origin is what touches first', () => {
  for (const kind of TOOL_KINDS) {
    const { cutting, shank } = toolProfile(tool(kind, { tip_angle_deg: kind === 'drill' ? 118 : kind === 'chamfer' || kind === 'spot' ? 90 : null }))
    assert.deepEqual(cutting[0], [0, 0], kind)
    near(Math.max(...cutting.map(([r]) => r)), 3)
    near(cutting.at(-1)![1], 20)
    near(shank.at(-1)![1], 30)
    for (const p of [cutting, shank]) for (let i = 1; i < p.length; i++) assert.ok(p[i]![1] >= p[i - 1]![1] - 1e-9, `${kind}: goes back down`)
  }
})

test('flat, ball, cone and rounded corner', () => {
  assert.deepEqual(toolProfile(tool('flat')).cutting, [[0, 0], [3, 0], [3, 20]])
  const ball = toolProfile(tool('ball')).cutting
  for (const [r, z] of ball.slice(0, -1)) near(Math.hypot(r, z - 3), 3)
  assert.deepEqual(toolProfile(tool('spot', { tip_angle_deg: 90 })).cutting.map(([r, z]) => [r, Number(z.toFixed(6))]), [[0, 0], [3, 3], [3, 20]])
  const drill = toolProfile(tool('drill')).cutting // without its angle, that of a common drill
  near(drill[1]![1], 3 / Math.tan((59 * Math.PI) / 180))
  const bull = toolProfile(tool('flat', { corner_radius_mm: 1 })).cutting
  assert.deepEqual([bull[1], bull.at(-2)!.map((x) => Number(x.toFixed(6)))], [[2, 0], [3, 1]])
})

test('the holder begins where the tool sticks out to, as wide as it says or as an ER20 nut', () => {
  assert.deepEqual(toolProfile(tool('flat', { holder_d_mm: 20 })).holder, [[10, 30], [10, 60]])
  assert.equal(toolProfile(tool('flat')).holder[0]![0], 17)
  // How much it sticks out is not known: where the holder is, neither.
  assert.deepEqual(toolProfile(tool('flat', { stickout_mm: 0 })).holder, [])
})

test('without its lengths a tool is still drawn, and never inside out', () => {
  const { cutting, shank } = toolProfile(tool('flat', { flute_length_mm: 0, stickout_mm: 0, shank_d_mm: 0 }))
  assert.ok(cutting.at(-1)![1] > 0 && shank.at(-1)![1] > cutting.at(-1)![1])
  near(shank[0]![0], 3)
  assert.ok(toolProfile(tool('spot', { flute_length_mm: 1, tip_angle_deg: 60 })).cutting.at(-1)![1] >= 3 / Math.tan(Math.PI / 6) - 1e-9)
})

test('tools and times by their name, in each language', () => {
  assert.equal(toolName(tool('o_flute', { flutes: 1 })), 'Fresa de un labio Ø6')
  assert.equal(toolName(tool('flat', { d_mm: 3.175 })), 'Fresa plana Ø3,175, 2 labios')
  assert.equal(toolName(tool('tap', { thread: 'M3', d_mm: 3 })), 'Macho M3')
  assert.equal(toolName(tool('tap', { d_mm: 3 })), 'Macho Ø3')
  assert.equal(toolName(tool('drill', { d_mm: 2.5 })), 'Broca Ø2,5')
  assert.deepEqual([0, 0.004, 0.5, 1, 3.5, 59.999, 61.2].map((x) => duration(x)), ['0 s', '<1 s', '30 s', '1 min', '3 min 30 s', '1 h', '1 h 1 min'])
  ponerIdioma('en')
  try {
    assert.equal(toolName(tool('flat', { d_mm: 3.175 })), 'Flat end mill Ø3.175, 2 flutes')
    assert.equal(toolName(tool('tap', { thread: 'M3' })), 'M3 tap')
  } finally { ponerIdioma('es') }
})
