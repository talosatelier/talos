// What lights up with what is chosen, and how a line is said. With the made-up leg of electronics-design.mjs.
import assert from 'node:assert/strict'
import test from 'node:test'
import { batteryVolts, canBuses, voltsLabel } from '../../src/electronics/lines.ts'
import { exists, index, related, spokenOf } from '../../src/electronics/related.ts'
import type { Selection } from '../../src/electronics/types.ts'
import { openedOf } from '../electronics-design.mjs'

const x = index(openedOf())
const lit = (kind: Selection['kind'], id: string, of = x) => {
  const r = related(of, { kind, id })!
  return { components: [...r.components].sort(), pins: [...r.pins].sort(), nets: [...r.nets].sort(), wires: [...r.wires].sort() }
}

test('a pin: its line, with all its wires, its pins and who is at them; and those it is joined to inside its board', () => {
  assert.deepEqual(lit('pin', 'imu:CONN3.3'), { components: ['computer', 'imu'], pins: ['computer:J8.3', 'imu:CONN3.3', 'imu:CONN4.3', 'imu:JP1.5', 'imu:U1.SDA'], nets: ['sda'], wires: ['imu_sda'] })
  assert.deepEqual(lit('net', 'sda'), { components: ['computer', 'imu'], pins: ['computer:J8.3', 'imu:CONN3.3'], nets: ['sda'], wires: ['imu_sda'] })
  const can = lit('pin', 'hip:CAN1.1')
  assert.deepEqual([can.components, can.wires], [['can', 'end', 'hip', 'knee'], ['bus_1_h', 'bus_2_h', 'bus_3_h']])
})

test('a pin with no line lights up no wire, only what it is joined to in its board; that of a chip goes out by the line it is on inside its board', () => {
  assert.deepEqual(lit('pin', 'computer:J8.40'), { components: ['computer'], pins: ['computer:J8.40', 'computer:U3.GPIO21'], nets: [], wires: [] })
  const u1 = x.opened.parts['moteus-c1']!.links.find((l) => l.pins.includes('CAN1.1'))!
  const chip = u1.pins.find((p) => !p.startsWith('CAN'))!
  const r = lit('pin', `knee:${chip}`)
  assert.ok(u1.pins.every((p) => r.pins.includes(`knee:${p}`)))
  assert.deepEqual([r.nets, r.wires], [['can_h'], ['bus_1_h', 'bus_2_h', 'bus_3_h']])
})

test('a wire: itself, its line and its two ends, and none of the others of the line', () => {
  assert.deepEqual(lit('wire', 'bus_2_h'), { components: ['hip', 'knee'], pins: ['hip:CAN_DBG1.1', 'knee:CAN1.1'], nets: ['can_h'], wires: ['bus_2_h'] })
})

test('a component: its lines, the wires that end in it and what is at the other end', () => {
  const r = lit('component', 'imu')
  assert.deepEqual([r.components, r.nets, r.wires], [['computer', 'imu'], ['gnd', 'scl', 'sda', 'v3'], ['imu_gnd', 'imu_scl', 'imu_sda', 'imu_v']])
  // The ground of everything else does not light up.
  assert.ok(!r.pins.includes('battery:XT60.2'))
  // Before it is wired, what is on its lines is all there is to say.
  const bare = lit('component', 'imu', index(openedOf({ wires: [], cables: [] })))
  assert.deepEqual([bare.components, bare.wires], [['computer', 'imu'], []])
})

test('nothing, or what is not in the design, lights nothing up', () => {
  assert.equal(related(x, null), null)
  for (const s of [{ kind: 'pin', id: 'imu:CONN9.1' }, { kind: 'component', id: 'arm' }, { kind: 'wire', id: 'sda' }, { kind: 'pin', id: 'arm:J1.1' }] as Selection[]) {
    assert.equal(exists(x, s), false)
    assert.equal(related(x, s), null)
  }
})

test('the voltages, as they are written on a label', () => {
  const battery = batteryVolts(x)
  assert.deepEqual([...battery], [22.2])
  assert.deepEqual([3.3, 5, 12, 1.8, 0, 22.2, null].map((v) => voltsLabel(v, battery)), ['3V3', '5V', '12V', '1V8', 'GND', 'VBAT', null])
  // Of another battery, or if it is not known that it is one, its figure.
  assert.equal(voltsLabel(22.2), '22V2')
})

test('a CAN bus, from one end to the other, with its 120 Ω; with branches it has no ends', () => {
  const [bus, ...more] = canBuses(x)
  assert.equal(more.length, 0)
  assert.deepEqual([bus!.nets, bus!.chain], [['can_h', 'can_l'], true])
  const along = bus!.along.map((n) => [n.component.id, n.canId, n.terminated])
  assert.deepEqual(along[0]![0] === 'can' ? along : along.reverse(), [['can', null, true], ['hip', 1, false], ['knee', 2, false], ['end', null, true]])
  const { wires } = openedOf().design
  const branch = wires.map((w) => (w.id === 'bus_3_h' ? { ...w, from: 'can:J1.1' } : w))
  const [star] = canBuses(index(openedOf({ wires: branch.concat({ ...wires.find((w) => w.id === 'bus_3_h')!, id: 'extra', from: 'can:J1.1', to: 'knee:CAN1.1' }) })))
  assert.equal(star!.chain, false)
  assert.equal(star!.along.length, 4)
})

test('what a finding speaks of: its wires with their ends, and of a board the board alone', () => {
  const r = spokenOf(x, [{ kind: 'wire', id: 'bus_1_h' }, { kind: 'component', id: 'power' }, { kind: 'component', id: 'not_there' }])
  assert.deepEqual([[...r.wires], [...r.components].sort(), [...r.pins].sort()], [['bus_1_h'], ['can', 'hip', 'power'], ['can:J1.1', 'hip:CAN1.1']])
})
