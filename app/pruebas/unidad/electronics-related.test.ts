// What lights up with what is chosen, and how a line is said. With the made-up leg of electronics-design.mjs.
import assert from 'node:assert/strict'
import test from 'node:test'
import { batteryNets, canBuses, terminated, unwired, voltsLabel, type CanBus } from '../../src/electronics/lines.ts'
import { exists, index, related, spokenOf } from '../../src/electronics/related.ts'
import type { Selection } from '../../src/electronics/types.ts'
import { designOf, openedOf, partOf, stretchesOf, twoBusesOf, twoPorts } from '../electronics-design.mjs'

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
  assert.deepEqual([3.3, 5, 12, 1.8, 0, null].map((v) => voltsLabel(v)), ['3V3', '5V', '12V', '1V8', 'GND', null])
  // Of a battery, or if it is not known that it is of one, its figure.
  assert.deepEqual([voltsLabel(22.2, true), voltsLabel(22.2)], ['VBAT', '22V2'])
})

test('VBAT is what comes from the battery through its fuse and its board, and not what has the same voltage', () => {
  assert.deepEqual([...batteryNets(x)].sort(), ['bat', 'motors'])
  const same = designOf()
  same.nets.find((n) => n.id === 'v5')!.voltage_v = 22.2
  assert.deepEqual([...batteryNets(index(openedOf(same)))].sort(), ['bat', 'motors'], 'a regulator that gives the same as the battery')
  // Two batteries: each its own.
  const [battery] = designOf().components
  const two = designOf()
  two.components.push({ ...battery!, id: 'second' })
  two.nets.push({ id: 'bat2', name: 'BAT2', function: 'power', voltage_v: 12, pins: ['second:XT60.1'] })
  assert.deepEqual([...batteryNets(index(openedOf(two)))].sort(), ['bat', 'bat2', 'motors'])
})

test('a pin that is on a line and that no wire gets to is said; not one that its part joins inside, nor all those of a scheme without wires', () => {
  assert.deepEqual(unwired(x), [])
  const wires = designOf().wires
  // Without its wire, the board that was fed by it; its ground still gets there.
  const cut = wires.find((w) => w.net === 'motors' && w.to.startsWith('knee:'))!
  assert.deepEqual(unwired(index(openedOf({ nets: designOf().nets, wires: wires.filter((w) => w !== cut) }))), [cut.to])
  assert.deepEqual(unwired(index(openedOf({ nets: designOf().nets, wires: [], cables: [] }))), [])
})

test('VBAT is not said of another supply that a contact that chooses or a diode joins with the battery', () => {
  // The fuse of the leg, turned into each of the two: its first pin goes to the board; the battery and the 5 V come by the others.
  const part = x.opened.parts[x.components.get('fuse')!.part]!
  const [one, other] = part.links[0]!.pins as [string, string]
  const third = 'OUT.9'
  const with_ = (links: object[], v5: number | null) => {
    const own = { ...part, pins: [...part.pins, { ...part.pins[0]!, id: third }], links: links.map((l, i) => ({ id: `l${i}`, function: 'power', level_v: null, ...l })) }
    const d = designOf()
    const its = d.nets.find((n) => n.id === 'v5')!
    its.voltage_v = v5
    its.pins.push(`fuse:${third}`)
    return [...batteryNets(index({ ...openedOf(d), parts: { ...openedOf(d).parts, [part.id]: own } } as never))].sort()
  }
  const chooses = [{ pins: [other, one], position: 'battery' }, { pins: [other, third], position: 'usb' }]
  const diodes = [{ pins: [one, other], one_way: true }, { pins: [third, other], one_way: true }]
  const backwards = [{ pins: [other, one], one_way: true }]
  for (const volts of [5, 22.2]) {
    assert.deepEqual(with_(chooses, volts), ['bat', 'motors'], `a contact, ${volts} V`)
    assert.deepEqual(with_(diodes, volts), ['bat', 'motors'], `two diodes, ${volts} V`)
  }
  assert.deepEqual(with_(backwards, 5), ['bat'], 'against a diode nothing comes')
  assert.deepEqual(with_([{ pins: [one, other, third] }], 5), ['bat', 'motors'], 'whatever joins them, another voltage is not hidden')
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

const shown = (all: CanBus[]) => all.map((b) => {
  const along = b.along.map((n) => `${n.component.id}${n.terminated ? '(120)' : ''}`)
  const turned = along[0]!.startsWith('can') ? b.stretches : b.stretches.toReversed()
  return { nets: b.nets, chain: b.chain, along: along[0]!.startsWith('can') ? along : along.reverse(), stretches: turned.map((s) => [s.high, s.low]) }
})

test('two buses on a board with two ports: each one with the CAN_L of its own connector', () => {
  assert.deepEqual(shown(canBuses(index(openedOf(twoBusesOf(), {}, { 'two-ports': twoPorts() })))), [
    { nets: ['can_h', 'can_l'], chain: true, along: ['can(120)', 'hip'], stretches: [['can_h', 'can_l']] },
    { nets: ['can2_h', 'can2_l'], chain: true, along: ['can(120)', 'knee', 'end(120)'], stretches: [['can2_h', 'can2_l'], ['can2_h', 'can2_l']] },
  ])
})

test('one bus written with a line for each stretch is one bus, and each stretch knows its two lines', () => {
  assert.deepEqual(shown(canBuses(index(openedOf(stretchesOf())))), [{
    nets: ['can_h1', 'can_h2', 'can_h3', 'can_l1', 'can_l2', 'can_l3'], chain: true, along: ['can(120)', 'hip', 'knee', 'end(120)'], stretches: [['can_h1', 'can_l1'], ['can_h2', 'can_l2'], ['can_h3', 'can_l3']],
  }])
})

test('two CAN in one connector: the first CAN_H with the first CAN_L, and the second with the second', () => {
  const p = twoPorts()
  const moved = new Map([['J3.1', 'J1.4'], ['J3.2', 'J1.5'], ['J3.3', 'J1.6']])
  const one = { ...p, connectors: p.connectors.filter((c) => c.id !== 'J3').map((c) => (c.id === 'J1' ? { ...c, ways: 6 } : c)), pins: p.pins.map((q) => ({ ...q, id: moved.get(q.id) ?? q.id })), banks: [] }
  const d = twoBusesOf()
  const swap = (at: string) => `can:${moved.get(at.replace('can:', '')) ?? at.replace('can:', '')}`
  for (const n of d.nets) n.pins = n.pins.map((q) => (q.startsWith('can:') ? swap(q) : q))
  for (const w of d.wires) if (w.from.startsWith('can:')) w.from = swap(w.from)
  assert.deepEqual(canBuses(index(openedOf(d, {}, { 'two-ports': one }))).map((b) => b.nets), [['can_h', 'can_l'], ['can2_h', 'can2_l']])
})

test('CAN_H comes in by one connector and CAN_L goes out by another: the board joins them inside, and it is one bus', () => {
  const d = designOf()
  const keep = new Set(['bus_1_h', 'bus_1_l'])
  d.wires = d.wires.filter((w) => !w.id.startsWith('bus_') || keep.has(w.id))
  for (const w of d.wires) if (w.id === 'bus_1_l') Object.assign(w, { from: 'hip:CAN_DBG1.2', to: 'knee:CAN1.2' })
  for (const n of d.nets) if (n.function === 'can') n.pins = [...new Set(d.wires.filter((w) => w.net === n.id).flatMap((w) => [w.from, w.to]))]
  assert.deepEqual(d.nets.filter((n) => n.function === 'can').map((n) => n.pins), [['can:J1.1', 'hip:CAN1.1'], ['hip:CAN_DBG1.2', 'knee:CAN1.2']])
  assert.deepEqual(canBuses(index(openedOf(d))).map((b) => b.nets), [['can_h', 'can_l']])
})

test('a termination that the design does not say is neither on nor off', () => {
  const of = (settings: Record<string, number | boolean | string>, has: 'selectable' | 'fixed' | 'none' | null = 'selectable') => {
    const d = designOf()
    d.components.find((c) => c.id === 'can')!.settings = settings
    const p = partOf('mjcanfd-usb-1x')
    const y = index(openedOf(d, {}, { [p.id]: { ...p, electrical: { ...p.electrical, can_termination: has } } }))
    return [terminated(y, y.components.get('can')!), canBuses(y)[0]!.along.find((n) => n.component.id === 'can')!.terminated]
  }
  assert.deepEqual([of({ can_termination: true }), of({ can_termination: false }), of({})], [[true, true], [false, false], [null, null]])
  assert.deepEqual([of({}, 'fixed'), of({}, 'none'), of({}, null)], [[true, true], [false, false], [null, null]])
  // What is on no CAN bus has nothing to say of it.
  assert.equal(terminated(x, x.components.get('battery')!), false)
})

test('what a finding speaks of: its wires with their ends, and of a board the board alone', () => {
  const r = spokenOf(x, [{ kind: 'wire', id: 'bus_1_h' }, { kind: 'component', id: 'power' }, { kind: 'component', id: 'not_there' }])
  assert.deepEqual([[...r.wires], [...r.components].sort(), [...r.pins].sort()], [['bus_1_h'], ['can', 'hip', 'power'], ['can:J1.1', 'hip:CAN1.1']])
})
