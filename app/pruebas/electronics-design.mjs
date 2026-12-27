// A made-up design for the tests of «Electronics»: one leg with two motors, with parts of the real library (workers/…/electronics/library) and
// a check written by hand. The page and the stand-in program take it from here.
import { existsSync, readFileSync } from 'node:fs'

const LIBRARY = new URL('../../workers/talos_trabajadores/electronics/library/', import.meta.url)
export const partOf = (id) => JSON.parse(readFileSync(new URL(`${id}.json`, LIBRARY), 'utf8'))
/** The model of a part, if it has one. */
export const modelOf = (id) => { const at = new URL(`models/${id}.glb`, LIBRARY); return existsSync(at) ? readFileSync(at) : null }
const both = (en, es) => ({ en, es })
const FLAT = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]

const COMPONENTS = [
  ['battery', 'tattu-funfly-6s-1300', both('Battery', 'Batería'), [0, 0, 0], {}],
  ['fuse', 'fuse-ato-30a', both('Main fuse', 'Fusible principal'), [0, 60, 20], {}],
  ['power', 'mjpower-ss', both('Power board', 'Placa de potencia'), [0, 0, 60], {}],
  ['regulator', 'pololu-4091-d36v50f5', both('5 V regulator', 'Regulador de 5 V'), [40, -40, 60], {}],
  ['computer', 'raspberry-pi-5', both('Computer', 'Ordenador'), [0, 0, 100], {}],
  ['imu', 'adafruit-4754-bno085', both('Inertial sensor', 'Sensor inercial'), [0, 50, 100], { i2c_address: 74 }],
  ['can', 'mjcanfd-usb-1x', both('CAN adapter', 'Adaptador CAN'), [40, 40, 90], { can_termination: true }],
  ['hip', 'moteus-c1', both('Hip board', 'Placa de la cadera'), [0, 0, -60], { can_id: 1 }],
  ['knee', 'moteus-c1', both('Knee board', 'Placa de la rodilla'), [0, 0, -160], { can_id: 2 }],
  ['hip_motor', 'bldc-60', both('Hip motor', 'Motor de la cadera'), [0, 30, -60], {}],
  ['knee_motor', 'bldc-60', both('Knee motor', 'Motor de la rodilla'), [0, 30, -160], {}],
  ['end', 'can-terminator-ph3', both('End of the bus', 'Final del bus'), [0, 0, -220], {}],
]
const NETS = [['bat', 'power', 22.2], ['motors', 'power', 22.2], ['v5', 'power', 5], ['v3', 'power', 3.3], ['gnd', 'ground', 0], ['sda', 'i2c', 3.3], ['scl', 'i2c', 3.3], ['usb_v', 'power', 5], ['usb_m', 'usb', null], ['usb_p', 'usb', null],
  ['can_h', 'can', null], ['can_l', 'can', null], ['hip_a', 'phase', null], ['hip_b', 'phase', null], ['hip_c', 'phase', null], ['knee_a', 'phase', null], ['knee_b', 'phase', null], ['knee_c', 'phase', null]]
const CABLES = [['battery', both('Battery cable', 'Cable de la batería'), 'power', false], ['five', both('5 V cable', 'Cable de 5 V'), 'power', false], ['imu', both('Sensor cable', 'Cable del sensor'), 'i2c', false], ['usb', both('USB cable', 'Cable USB'), 'usb', false],
  ['bus_1', both('CAN, computer to hip', 'CAN, del ordenador a la cadera'), 'can', true], ['bus_2', both('CAN, hip to knee', 'CAN, de la cadera a la rodilla'), 'can', true], ['bus_3', both('CAN, knee to end', 'CAN, de la rodilla al final'), 'can', true],
  ['hip_power', both('Power of the hip', 'Alimentación de la cadera'), 'power', false], ['knee_power', both('Power of the knee', 'Alimentación de la rodilla'), 'power', false], ['hip_phases', both('Phases of the hip', 'Fases de la cadera'), 'phase', false], ['knee_phases', both('Phases of the knee', 'Fases de la rodilla'), 'phase', false]]
// id, line, from, to, cable, gauge
const WIRES = [
  ['bat_plus', 'bat', 'battery:XT60.1', 'fuse:IN.1', 'battery', 12], ['bat_out', 'motors', 'fuse:OUT.1', 'power:P7.1', null, 12], ['bat_minus', 'gnd', 'battery:XT60.2', 'power:P7.2', 'battery', 12],
  ['reg_plus', 'motors', 'power:P1.1', 'regulator:J1.4', null, 20], ['reg_minus', 'gnd', 'power:P1.2', 'regulator:J1.3', null, 20], ['five_plus', 'v5', 'regulator:J1.1', 'computer:USBC.1', 'five', 20], ['five_minus', 'gnd', 'regulator:J1.2', 'computer:USBC.4', 'five', 20],
  ['imu_gnd', 'gnd', 'computer:J8.9', 'imu:CONN3.1', 'imu', 28], ['imu_v', 'v3', 'computer:J8.1', 'imu:CONN3.2', 'imu', 28], ['imu_sda', 'sda', 'computer:J8.3', 'imu:CONN3.3', 'imu', 28], ['imu_scl', 'scl', 'computer:J8.5', 'imu:CONN3.4', 'imu', 28],
  ['usb_v', 'usb_v', 'computer:USB1.1', 'can:J2.1', 'usb', 28], ['usb_m', 'usb_m', 'computer:USB1.2', 'can:J2.2', 'usb', 28], ['usb_p', 'usb_p', 'computer:USB1.3', 'can:J2.3', 'usb', 28], ['usb_g', 'gnd', 'computer:USB1.4', 'can:J2.4', 'usb', 28],
  ['bus_1_h', 'can_h', 'can:J1.1', 'hip:CAN1.1', 'bus_1', 24], ['bus_1_l', 'can_l', 'can:J1.2', 'hip:CAN1.2', 'bus_1', 24], ['bus_1_g', 'gnd', 'can:J1.3', 'hip:CAN1.3', 'bus_1', 24],
  ['bus_2_h', 'can_h', 'hip:CAN_DBG1.1', 'knee:CAN1.1', 'bus_2', 24], ['bus_2_l', 'can_l', 'hip:CAN_DBG1.2', 'knee:CAN1.2', 'bus_2', 24],
  ['bus_3_h', 'can_h', 'knee:CAN_DBG1.1', 'end:P1.1', 'bus_3', 24], ['bus_3_l', 'can_l', 'knee:CAN_DBG1.2', 'end:P1.2', 'bus_3', 24],
  ['hip_v', 'motors', 'power:P2.1', 'hip:J1.1', 'hip_power', 18], ['hip_g', 'gnd', 'power:P2.2', 'hip:J1.2', 'hip_power', 18], ['knee_v', 'motors', 'power:P3.1', 'knee:J1.1', 'knee_power', 18], ['knee_g', 'gnd', 'power:P3.2', 'knee:J1.2', 'knee_power', 18],
  ...['hip', 'knee'].flatMap((j) => [['a', 'PH.3', 'X1.1'], ['b', 'PH.2', 'X2.1'], ['c', 'PH.1', 'X3.1']].map(([p, motor, board]) => [`${j}_ph_${p}`, `${j}_${p}`, `${j}_motor:${motor}`, `${j}:${board}`, `${j}_phases`, 18])),
]
const COLOURS = { ground: '#24272c', power: '#e5383b' }

/** Where a way of a connector is (contracts/electronics/README.md, «Frames and places»), without rotation. */
function place(component, pin) {
  const [, part, , at] = COMPONENTS.find((c) => c[0] === component)
  const dot = pin.lastIndexOf('.')
  const c = partOf(part).connectors.find((x) => x.id === pin.slice(0, dot))
  const i = Number(pin.slice(dot + 1))
  const step = c.rows === 2 ? Math.floor((i - 1) / 2) - (c.ways / 2 - 1) / 2 : i - (c.ways + 1) / 2
  return at.map((v, k) => v + c.at[k] + c.along[k] * step * c.pitch_mm)
}
const lengthOf = (path) => path.slice(1).reduce((s, p, i) => s + Math.hypot(...p.map((v, k) => v - path[i][k])), 0)

export function designOf(changes = {}) {
  const wires = WIRES.map(([id, net, from, to, cable, awg]) => {
    const [a, b] = [from, to].map((e) => { const [c, p] = e.split(':'); return place(c, p) })
    const middle = a.map((v, k) => (v + b[k]) / 2 + (k === 0 ? 12 : 0))
    return { id, net, from, to, cable, awg, colour: COLOURS[NETS.find((n) => n[0] === net)[1]] ?? null, d_mm: awg < 20 ? 2.3 : 1, path_mm: [a, middle, b] }
  })
  return {
    format: 'talos-electronics/1', id: 'leg', name: both('One leg', 'Una pierna'), description: both('Two motors and a computer, made up for the tests.', 'Dos motores y un ordenador, inventados para las pruebas.'), built: false, assembly: null,
    components: COMPONENTS.map(([id, part, label, position_mm, settings]) => ({ id, part, label, position_mm, rotation: FLAT, body: null, settings })),
    nets: NETS.map(([id, fn, voltage_v]) => ({ id, name: id.toUpperCase(), function: fn, voltage_v, pins: [...new Set(wires.filter((w) => w.net === id).flatMap((w) => [w.from, w.to]))] })),
    cables: CABLES.map(([id, name, fn, twisted]) => ({ id, name, function: fn, twisted })), wires, ...changes,
  }
}
export const FINDINGS = [
  { code: 'too_much_current', level: 'warning', text: both('The wire «bat_plus» may carry 27.8 A, and a cautious table gives 25 A to 12 AWG.', 'El hilo «bat_plus» puede llevar 27,8 A, y una tabla prudente le da 25 A al AWG 12.'), at: [{ kind: 'wire', id: 'bat_plus' }] },
  // A rule this version of the page knows nothing about: it is shown just the same.
  { code: 'a_rule_of_tomorrow', level: 'error', text: both('Something only a later TALOS knows how to look at.', 'Algo que solo sabe mirar un TALOS posterior.'), at: [{ kind: 'pin', id: 'knee:CAN1.1' }, { kind: 'component', id: 'end' }] },
  { code: 'not_checkable', level: 'info', text: both('How much the motors ask for is not known.', 'No se sabe cuánto piden los motores.'), at: [{ kind: 'component', id: 'hip_motor' }, { kind: 'component', id: 'knee_motor' }] },
]
/** `design.json` of the preview folder. `changes`: to the design; `check`: to its check. */
/** `own`: the parts the project brings, by their id. */
export function openedOf(changes = {}, check = {}, own = {}) {
  const design = designOf(changes)
  const parts = Object.fromEntries([...new Set(design.components.map((c) => c.part))].sort().map((id) => [id, own[id] ?? partOf(id)]))
  return {
    format: 'talos-electronics-opened/1', design, parts,
    check: {
      format: 'talos-electronics-check/1', rules: 2, findings: FINDINGS, checked: ['no_common_ground', 'too_much_current', 'not_checkable', 'a_rule_of_tomorrow'],
      not_checked: [{ ...both('How hot the wires get.', 'Cuánto se calientan los hilos.'), danger: both('The heat: a wire may burn.', 'El calor: un hilo puede quemar.') }, both('Whether the wires go through the parts.', 'Si los hilos atraviesan las piezas.')],
      wires: Object.fromEntries(design.wires.map((w) => [w.id, { length_mm: Math.round(lengthOf(w.path_mm) * 10) / 10, min_radius_mm: 21.4, resistance_ohm: w.awg === null ? null : 0.0021 }])), ...check,
    },
    mechanics: [{ id: 'shell', name: both('Shell', 'Carcasa'), file: 'shell.stl' }], models: Object.fromEntries(Object.values(parts).filter((p) => p.model !== null).map((p) => [p.id, `${p.id}.glb`])),
  }
}
/** The same leg, with its CAN bus written as one line for each stretch (contracts/electronics/README.md, «A chain»). */
export function stretchesOf(changes = {}) {
  const d = designOf(changes)
  const wires = d.wires.map((w) => { const m = /^bus_(\d)_([hl])$/.exec(w.id); return m ? { ...w, net: `can_${m[2]}${m[1]}` } : w })
  const nets = ['1', '2', '3'].flatMap((n) => ['h', 'l'].map((k) => ({
    id: `can_${k}${n}`, name: `CAN_${k.toUpperCase()}${n}`, function: 'can', voltage_v: null, pins: wires.filter((w) => w.net === `can_${k}${n}`).flatMap((w) => [w.from, w.to]),
  })))
  return { ...d, wires, nets: [...d.nets.filter((n) => !/^can_[hl]$/.test(n.id)), ...nets] }
}
/** An adapter with two CAN ports, J1 and J3, that are not joined inside it: a part of a project. */
export function twoPorts() {
  const p = partOf('mjcanfd-usb-1x')
  const second = (id) => id.replace(/^J1\./, 'J3.')
  const its = p.pins.filter((q) => q.id.startsWith('J1.'))
  return {
    ...p, id: 'two-ports', name: 'Two ports', model: null, connectors: [...p.connectors, { ...p.connectors.find((c) => c.id === 'J1'), id: 'J3', at: [13.85, 8, 2.75] }],
    pins: [...p.pins, ...its.map((q) => ({ ...q, id: second(q.id) }))], banks: [...p.banks, { name: both('CAN 2', 'CAN 2'), left: its.map((q) => second(q.id)), right: [], verified: true }],
  }
}
/** The same leg with that adapter: the hip on the first port, the knee and the end of the bus on the second one. */
export function twoBusesOf(changes = {}) {
  const d = designOf(changes)
  const moved = { bus_2_h: ['can2_h', 'can:J3.1'], bus_2_l: ['can2_l', 'can:J3.2'], bus_3_h: ['can2_h'], bus_3_l: ['can2_l'] }
  const wires = d.wires.map((w) => (moved[w.id] ? { ...w, net: moved[w.id][0], from: moved[w.id][1] ?? w.from } : w))
  const nets = [...d.nets, ...['H', 'L'].map((k) => ({ id: `can2_${k.toLowerCase()}`, name: `CAN2_${k}`, function: 'can', voltage_v: null, pins: [] }))]
    .map((n) => ({ ...n, pins: [...new Set(wires.filter((w) => w.net === n.id).flatMap((w) => [w.from, w.to]))] }))
  return { ...d, components: d.components.map((c) => (c.id === 'can' ? { ...c, part: 'two-ports' } : c)), nets, wires }
}
export const whatCan = (rules = 2) => ({
  version: '0.1.0', rules, examples: [{ id: 'leg', name: both('One leg', 'Una pierna'), description: both('Two motors and a computer, made up for the tests.', 'Dos motores y un ordenador, inventados para las pruebas.') }],
  parts: ['moteus-c1', 'raspberry-pi-5'].map(partOf).map(({ id, name, maker, kind }) => ({ id, name, maker, kind })),
})
/** A box of 40 × 40 × 200, in binary. */
export function shellStl() {
  const [x, y, z] = [[-20, 20], [-20, 20], [-200, 0]]
  const p = (i) => [x[i & 1], y[(i >> 1) & 1], z[(i >> 2) & 1]]
  const faces = [[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]]
  const b = Buffer.alloc(84 + faces.length * 50)
  b.writeUInt32LE(faces.length, 80)
  faces.forEach((f, i) => f.forEach((v, j) => p(v).forEach((c, k) => b.writeFloatLE(c, 84 + i * 50 + 12 + j * 12 + k * 4))))
  return b
}
/** All that the program leaves in the preview folder. */
export const filesOf = (opened = openedOf()) => new Map([
  ['design.json', Buffer.from(JSON.stringify(opened))], ...opened.mechanics.map((m) => [m.file, shellStl()]), ...Object.entries(opened.models).map(([part, file]) => [file, modelOf(part)]),
])
