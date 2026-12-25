// What is drawn in the schematics, with the made-up leg of electronics-design.mjs: who goes where, what each label says, and that nothing is
// trodden on.
import assert from 'node:assert/strict'
import test from 'node:test'
import { index } from '../../src/electronics/related.ts'
import { inside, neighbours, overview, wrap, type Scheme } from '../../src/electronics/scheme.ts'
import { designOf, openedOf, partOf } from '../electronics-design.mjs'
import { troddenOn } from '../electronics-drawing.ts'

const x = index(openedOf())
const words = { say: (s: { es: string }) => s.es, fn: (f: string) => f.toUpperCase().slice(0, 5) }
const at = (s: Scheme, id: string) => s.blocks.find((b) => b.id === id)!
const chips = (s: Scheme) => new Set(s.blocks.flatMap((b) => b.rows.flatMap((r) => (r.chip ? [r.chip.text] : []))))

test('all the boards: the energy to the left, the computer in the middle, the boards of the motors to the right; each wire once', () => {
  const s = overview(x, words)
  assert.deepEqual(troddenOn(s), [])
  const columns = ['battery', 'power', 'computer', 'hip', 'hip_motor'].map((id) => at(s, id).place.x)
  assert.deepEqual(columns, [...columns].sort((a, b) => a - b))
  assert.equal(at(s, 'fuse').place.column, at(s, 'battery').place.column)
  assert.equal(at(s, 'end').place.column, at(s, 'knee').place.column, 'what closes the bus, by the boards it hangs from')
  // A motor is beside its board, as its symbol, with no label; it can still be chosen.
  assert.deepEqual(s.blocks.filter((b) => b.symbol === 'motor').map((b) => [b.id, b.target?.id, b.rows.length]), [['hip_motor', 'hip_motor', 1], ['knee_motor', 'knee_motor', 1]])
  assert.ok(neighbours(x, 'knee', words).blocks.every((b) => b.symbol === null))
  assert.deepEqual(s.lines.flatMap((l) => l.strands.map((w) => w.wire)).sort(), x.opened.design.wires.map((w) => w.id).sort())
  for (const v of ['VBAT', '5V', 'CAN', 'I2C', 'USB']) assert.ok(chips(s).has(v), `${v}: ${[...chips(s)].join(' ')}`)
  assert.deepEqual(s.blocks.filter((b) => b.terminated).map((b) => b.id).sort(), ['can', 'end'])
  assert.ok(at(s, 'hip').sub.endsWith('ID 1'))
})

test('a chain of servos goes in its order, whatever order they were written in; a plug half way along a cable, a small piece between the two it joins', () => {
  const base = openedOf()
  const end = partOf('can-terminator-ph3')
  const [family] = end.connectors
  const plug = { ...end, id: 'inline', name: 'XT30', connectors: ['A', 'B'].map((id) => ({ ...family!, id, family: 'XT30', ways: 2 })), pins: ['A.1', 'A.2', 'B.1', 'B.2'].map((id) => ({ ...end.pins[0]!, id, name: id })), links: [], banks: [] }
  const [like] = base.design.components
  const component = (id: string, part: string) => ({ ...like!, id, part, label: { en: id, es: id }, settings: {} })
  const wire = (id: string, net: string, from: string, to: string) => ({ ...base.design.wires[0]!, id, net, from, to, cable: null })
  const wires = [
    wire('w1', 'bat', 'battery:XT60.1', 'plug:A.1'), wire('w2', 'bat', 'plug:B.1', 'board:J4.1'), wire('s1', 'data', 'board:J8.3', 'first:TTL-A.3'),
    wire('s2', 'data', 'first:TTL-B.3', 'second:TTL-A.3'), wire('s3', 'data', 'second:TTL-B.3', 'third:TTL-A.3'), wire('s4', 'data', 'third:TTL-B.3', 'fourth:TTL-A.3'),
  ]
  const net = (id: string, fn: 'power' | 'servo') => ({ id, name: id, function: fn, voltage_v: null, pins: [...new Set(wires.filter((w) => w.net === id).flatMap((w) => [w.from, w.to]))] })
  const own = index({
    ...base, parts: { ...base.parts, inline: plug, 'openrb-150': partOf('openrb-150'), 'xl330-m288-t': partOf('xl330-m288-t') },
    design: { ...base.design, components: [component('third', 'xl330-m288-t'), component('first', 'xl330-m288-t'), component('fourth', 'xl330-m288-t'), component('battery', like!.part), component('second', 'xl330-m288-t'), component('plug', 'inline'), component('board', 'openrb-150')], nets: [net('bat', 'power'), net('data', 'servo')], cables: [], wires },
  })
  const s = overview(own, words)
  assert.deepEqual(troddenOn(s), [])
  const chain = ['first', 'second', 'third', 'fourth'].map((id) => at(s, id).place)
  assert.equal(new Set(chain.map((b) => b.column)).size, 1)
  assert.deepEqual(chain.map((b) => b.y), chain.map((b) => b.y).sort((a, b) => a - b))
  assert.deepEqual([at(s, 'plug').symbol, at(s, 'plug').sub], ['plug', 'XT30'])
  assert.ok(at(s, 'battery').place.x < at(s, 'plug').place.x && at(s, 'plug').place.x < at(s, 'board').place.x)
  assert.equal(at(s, 'first').sub, 'XL330-M288-T', 'the model, and not the maker and half of the model')
})

test('one board with those it is joined to: its lines, wire by wire, by the side they come from', () => {
  const s = neighbours(x, 'computer', words)
  assert.deepEqual(troddenOn(s), [])
  assert.deepEqual(s.blocks.map((b) => b.id).sort(), ['can', 'computer', 'imu', 'regulator'])
  assert.ok(at(s, 'regulator').place.x < at(s, 'computer').place.x && at(s, 'computer').place.x < at(s, 'can').place.x)
  assert.equal(s.lines.length, 10)
  const names = at(s, 'computer').rows.map((r) => [r.strong, r.text, r.chip!.text])
  assert.ok(names.some((r) => r.join() === '3V3,J8.1,3V3') && names.some((r) => r.join() === 'GPIO2,J8.3,I2C'), JSON.stringify(names))
  // With nothing wired yet, what there is on each line.
  const bare = neighbours(index(openedOf({ wires: [], cables: [] })), 'imu', words)
  assert.ok(bare.blocks.length > 1 && bare.lines.every((l) => l.strands[0]!.target.kind === 'net'))
  assert.deepEqual(troddenOn(bare), [])
})

test('inside a motor board: the microcontroller in the middle, its SPI said to be SPI and at 3V3, and the supplies as labels', () => {
  const s = inside(x, 'knee', words)!
  assert.deepEqual(troddenOn(s), [])
  const part = x.opened.parts['moteus-c1']!
  const [mcu] = s.blocks.filter((b) => b.main)
  assert.match(mcu!.title.join(' '), /STM32/)
  const spi = part.links.filter((l) => l.function === 'spi')
  assert.ok(spi.length >= 4)
  for (const l of spi) {
    const line = s.lines.find((y) => y.id.startsWith(`${l.id}/`))
    assert.ok(line, l.id)
    // «3V3» alone, as in the labels of the supplies, is read as «this pin goes to the 3V3».
    for (const b of s.blocks) for (const r of b.rows.filter((q) => q.key === l.id)) assert.deepEqual(r.chip, { text: 'SPI', fn: 'spi', volts: '3V3' }, `${b.id} ${l.id}`)
    assert.ok(mcu!.rows.some((r) => r.key === l.id), l.id)
    // Chosen, it is a pin of its chip: that is what lights the line up in the other views.
    assert.match(line.strands[0]!.target.id, /^knee:/)
  }
  assert.ok(s.blocks.some((b) => b.rows.some((r) => r.key.startsWith('=') && r.chip!.fn === 'ground')))
  assert.ok(s.lines.every((l) => l.strands[0]!.fn !== 'ground' && l.strands[0]!.fn !== 'power'))
  // A voltage as the text of a label is only for what is a supply.
  for (const b of s.blocks) for (const r of b.rows) if (r.chip && /^(VBAT|GND|\d+V\d*)$/.test(r.chip.text)) assert.ok(['power', 'ground'].includes(r.chip.fn), `${b.id} ${r.strong}: ${r.chip.text} on ${r.chip.fn}`)
  assert.equal(inside(x, 'hip_motor', words), null)
})

test('the same design always gives the same drawing; an empty one, an empty one', () => {
  assert.deepEqual(overview(index(openedOf()), words), overview(x, words))
  const empty = overview(index(openedOf({ components: [], nets: [], cables: [], wires: [] })), words)
  assert.deepEqual([empty.blocks, empty.lines], [[], []])
})

test('a termination that is not said is not drawn as on, nor left out as if it were off', () => {
  const d = designOf()
  d.components.find((c) => c.id === 'can')!.settings = {}
  const own = index(openedOf(d))
  for (const s of [overview(own, words), neighbours(own, 'hip', words)]) assert.deepEqual([at(s, 'can').terminated, at(s, 'hip').terminated], [null, false])
})

test('a regulator that gives what the battery gives: its label is its figure, and not VBAT', () => {
  const d = designOf()
  d.nets.find((n) => n.id === 'v5')!.voltage_v = 22.2
  const s = neighbours(index(openedOf(d)), 'regulator', words)
  const labels = new Map(at(s, 'regulator').rows.map((r) => [r.pins[0]!, r.chip!.text]))
  assert.deepEqual([labels.get('regulator:J1.4'), labels.get('regulator:J1.1')], ['VBAT', '22V2'])
})

test('a long name goes in two lines, and what does not fit is said to be cut', () => {
  assert.deepEqual(wrap('Hip board', 20), ['Hip board'])
  assert.deepEqual(wrap('Placa del giro de la cadera izquierda', 20), ['Placa del giro de la', 'cadera izquierda'])
  assert.deepEqual(wrap('Unpronounceablenessism', 10), ['Unpronoun…'])
  assert.deepEqual(wrap('Placa de la rodilla izquierda', 12, 3), ['Placa de la', 'rodilla', 'izquierda'])
})
