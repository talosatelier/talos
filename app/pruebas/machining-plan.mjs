// A made-up plan with the shape of the contract (contracts/machining), for the tests: a servo plate of 80 × 60 × 12 mm with a pocket, a
// bearing bore and four M3 threads, in two setups, with its paths, its solids, its drawing and what the program says it can do. The
// numbers of cutting are only consistent with each other: they are not advice. Used by the stand-in program (machining-pega.mjs)
// and by the stand-in bridge of the browser tests (navegador/puente-machining.ts).
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'

const T = (en, es) => ({ en, es })
/** The fingerprint of a part as the program would find it now; `moved`: someone has added a hole to it. */
export const shaOf = ({ source, assembly = null, id, params = {}, thickness_mm = null }, moved = false) =>
  createHash('sha256').update(JSON.stringify([source, assembly, id, Object.entries(params).sort(), thickness_mm, moved])).digest('hex')
const round = (x, d = 4) => Number(x.toFixed(d))

// ------------------------------------------------------------------------------------------------ the part
const BOX = [80, 60, 12]
const POCKET = { x0: 18, y0: 13, x1: 62, y1: 47, floor: 6 }
const BORE = { x: 40, y: 30, d: 22 }
const M3 = [[8, 8], [72, 8], [8, 52], [72, 52]]
const inBore = (x, y) => Math.hypot(x - BORE.x, y - BORE.y) < BORE.d / 2
const inPocket = (x, y) => x > POCKET.x0 && x < POCKET.x1 && y > POCKET.y0 && y < POCKET.y1
const inM3 = (x, y) => M3.some(([a, b]) => Math.hypot(x - a, y - b) < 1.25)

/** Binary STL of a height map: `top(x, y)` is the height of each cell, null where there is nothing; the bottom is flat. */
function terrain(x0, y0, nx, ny, cell, bottom, top) {
  const h = (i, j) => (i < 0 || j < 0 || i >= nx || j >= ny ? null : top(x0 + (i + 0.5) * cell, y0 + (j + 0.5) * cell))
  const tris = []
  const quad = (a, b, c, d) => { tris.push([a, b, c], [a, c, d]) }
  for (let j = 0; j < ny; j++) {
    const [ya, yb] = [y0 + j * cell, y0 + (j + 1) * cell]
    for (let i = 0; i < nx;) {
      const z = h(i, j)
      let k = i + 1
      while (k < nx && h(k, j) === z) k++
      if (z !== null) {
        const [xa, xb] = [x0 + i * cell, x0 + k * cell]
        quad([xa, ya, z], [xb, ya, z], [xb, yb, z], [xa, yb, z])
        quad([xa, ya, bottom], [xa, yb, bottom], [xb, yb, bottom], [xb, ya, bottom])
      }
      i = k
    }
  }
  const wall = (lo, hi, f) => { if (hi !== null && (lo ?? bottom) < hi) f(lo ?? bottom, hi) }
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const z = h(i, j)
    if (z === null) continue
    const [xa, xb, ya, yb] = [x0 + i * cell, x0 + (i + 1) * cell, y0 + j * cell, y0 + (j + 1) * cell]
    wall(h(i - 1, j), z, (a, b) => quad([xa, yb, a], [xa, ya, a], [xa, ya, b], [xa, yb, b]))
    wall(h(i + 1, j), z, (a, b) => quad([xb, ya, a], [xb, yb, a], [xb, yb, b], [xb, ya, b]))
    wall(h(i, j - 1), z, (a, b) => quad([xa, ya, a], [xb, ya, a], [xb, ya, b], [xa, ya, b]))
    wall(h(i, j + 1), z, (a, b) => quad([xb, yb, a], [xa, yb, a], [xa, yb, b], [xb, yb, b]))
  }
  const b = Buffer.alloc(84 + tris.length * 50)
  b.writeUInt32LE(tris.length, 80)
  tris.forEach(([p, q, r], n) => {
    const u = q.map((v, i) => v - p[i])
    const w = r.map((v, i) => v - p[i])
    const c = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
    const l = Math.hypot(...c) || 1
    ;[...c.map((v) => v / l), ...p, ...q, ...r].forEach((v, i) => b.writeFloatLE(v, 84 + n * 50 + i * 4))
  })
  return b
}
const partTop = (x, y) => (inBore(x, y) || inM3(x, y) ? null : inPocket(x, y) ? 12 - POCKET.floor : 12)
export const partStl = () => terrain(0, 0, 80, 60, 1, 0, partTop)

// ------------------------------------------------------------------------------------------------ the paths, frame of each setup
const SAFE = 5
/** `[kind, x, y, z]`: 0 rapid, 1 feed; the first is where it starts. */
function face([sx, sy], z, step) {
  const m = [[0, -5, 0, SAFE], [1, -5, 0, z]]
  for (let y = 0, k = 0; y <= sy; y += step, k++) m.push([1, k % 2 ? sx + 5 : -5, y, z], [1, k % 2 ? -5 : sx + 5, y, z])
  return [...m, [0, m.at(-1)[1], m.at(-1)[2], SAFE]]
}
const loop = (x0, y0, x1, y1, z) => [[1, x0, y0, z], [1, x0, y1, z], [1, x1, y1, z], [1, x1, y0, z], [1, x0, y0, z]]
function levels(z0, z1, ap, one) {
  const m = []
  for (let z = z0 - ap; z > z1 - 1e-6; z -= ap) m.push(...one(Math.max(z, z1)))
  return m
}
function rough() {
  const outside = levels(-1, -7, 1, (z) => [[0, -5, -5, SAFE], [1, -5, -5, z], ...loop(-0.3, -0.3, 86.3, 66.3, z), [0, -0.3, -0.3, SAFE]])
  const pocket = levels(-1, -7, 1, (z) => {
    const m = [[0, 43, 33, SAFE], [1, 43, 33, z]]
    for (let r = 2; r <= 13.5; r += 2.3) m.push(...loop(43 - r - 5, 33 - r, 43 + r + 5, 33 + r, z))
    return [...m, [0, 43, 33, SAFE]]
  })
  return [[0, 0, 0, SAFE], ...outside, ...pocket]
}
const finish = () => [[0, 24, 19, SAFE], [1, 24, 19, -7], ...loop(22.5, 17.5, 63.5, 48.5, -7), [0, 22.5, 17.5, SAFE], [0, 1.5, 1.5, SAFE], [1, 1.5, 1.5, -7], ...loop(1.5, 1.5, 84.5, 64.5, -7), [0, 1.5, 1.5, SAFE]]
const drill = (z1, peck) => [[0, 0, 0, SAFE], ...M3.flatMap(([x, y]) => [[0, x + 3, y + 3, SAFE], [0, x + 3, y + 3, 0], ...levels(-1, z1, peck, (z) => [[1, x + 3, y + 3, z], [0, x + 3, y + 3, 0]]), [0, x + 3, y + 3, SAFE]])]
function bore() {
  const m = [[0, 43 + 9.5, 33, SAFE], [1, 43 + 9.5, 33, -7]]
  for (let a = 0; a <= 360 * 14; a += 10) m.push([1, 43 + 9.5 * Math.cos(a * Math.PI / 180), 33 + 9.5 * Math.sin(a * Math.PI / 180), Math.max(-13.5, -7 - a / 720)])
  return [...m, [0, 43, 33, SAFE]]
}
const toBytes = (moves) => {
  const b = Buffer.alloc(moves.length * 16)
  moves.forEach((r, i) => r.forEach((v, k) => b.writeFloatLE(v, i * 16 + k * 4)))
  return b
}
function minutes(moves, feed, rapid) {
  const t = [0, 0]
  for (let i = 1; i < moves.length; i++) t[moves[i][0]] += Math.hypot(...[1, 2, 3].map((k) => moves[i][k] - moves[i - 1][k])) / (moves[i][0] ? feed : rapid)
  return { cut: round(t[1], 3), rapid: round(t[0], 3) }
}

// ------------------------------------------------------------------------------------------------ what it can do
const tool = (id, number, kind, d_mm, more = {}) => ({
  id, number, kind, d_mm, flutes: 2, flute_length_mm: 4 * d_mm, stickout_mm: 5 * d_mm + 5, shank_d_mm: d_mm < 6 ? 6 : d_mm, holder_d_mm: 0, material: 'carbide', coating: 'none', tip_angle_deg: null, corner_radius_mm: 0, thread: null, ...more,
})
export const TOOLS = [
  tool('o-flute-6-1f', 1, 'o_flute', 6, { flutes: 1, flute_length_mm: 22, stickout_mm: 28, coating: 'dlc' }),
  tool('flat-3-2f', 2, 'flat', 3, { flute_length_mm: 14, stickout_mm: 20 }),
  tool('spot-90', 3, 'spot', 6, { tip_angle_deg: 90 }),
  tool('drill-2-5', 4, 'drill', 2.5, { flute_length_mm: 25, stickout_mm: 30, shank_d_mm: 2.5, material: 'hss_e', tip_angle_deg: 118 }),
  tool('tap-m3', 5, 'tap', 3, { flutes: 3, flute_length_mm: 11, stickout_mm: 30, shank_d_mm: 3.5, material: 'hss_e', thread: 'M3' }),
]
export const ROUTER = {
  controller: 'grbl', kind: 'router', travel_mm: [400, 400, 90], rpm_min: 10000, rpm_max: 24000, feed_max_mm_min: 3000, plunge_max_mm_min: 1000, rapid_mm_min: 3000, spindle_w: 800,
  rigidity: 'low', atc: false, homing: false, probe: false, coolant: ['air', 'vacuum'], spinup_s: 5, rigid_tapping: false, name: 'Test router',
}
const MILL = {
  ...ROUTER, controller: 'linuxcnc', kind: 'mill', travel_mm: [500, 400, 400], rpm_min: 100, rpm_max: 10000, feed_max_mm_min: 8000, plunge_max_mm_min: 4000, rapid_mm_min: 15000, spindle_w: 5500,
  rigidity: 'high', atc: true, homing: true, probe: true, coolant: ['flood', 'mist'], rigid_tapping: true, name: 'Test mill',
}
const rect = (x0, y0, x1, y1) => `M ${x0} ${y0} L ${x1} ${y0} L ${x1} ${y1} L ${x0} ${y1} Z`
const circle = (x, y, r) => `M ${x - r} ${y} A ${r} ${r} 0 1 0 ${x + r} ${y} A ${r} ${r} 0 1 0 ${x - r} ${y} Z`
const thumb = (n) => ({
  size: [60, 45], texts: [],
  paths: [{ d: rect(5, 5, 55, 40), kind: 'visible' }, { d: circle(30, 22.5, 6 + (n % 5)), kind: 'visible' }, ...[[11, 11], [49, 11], [11, 34], [49, 34]].slice(0, 2 + (n % 3)).map(([x, y]) => ({ d: circle(x, y, 2), kind: 'visible' }))],
})
const param = (id, en, es, value, min, max, step) => ({ id, name: T(en, es), unit: 'mm', default: value, min, max, step })
const part = (n, id, en, es, subsystem, material, difficulty, needs, mins, more = {}) => ({
  id, name: T(en, es), subsystem, description: T(`A test ${en.toLowerCase()}.`, `Pieza de prueba: ${es.toLowerCase()}.`), material, difficulty, needs, minutes: mins, critical: [], thumb: thumb(n),
  params: [param('thickness', 'Thickness', 'Espesor', 12, 6, 20, 0.5)], ...more,
})
/** The number of the rules of now. */
export const RULES = 3
export const whatCan = (more = {}) => ({
  version: '0.1.0', rules: RULES,
  materials: [
    { id: 'al6061', name: T('Aluminium 6061', 'Aluminio 6061'), coolant: { preferred: ['mist', 'air'], allowed: ['flood', 'dry'], forbidden: [] }, hazards: [T('Hot, sharp chips: goggles, and never by hand.', 'Virutas calientes y cortantes: gafas, y nunca con la mano.')] },
    { id: 'pom', name: T('Acetal (POM)', 'Acetal (POM)'), coolant: { preferred: ['air'], allowed: ['dry'], forbidden: [] }, hazards: [] },
    { id: 'steel', name: T('Steel S235', 'Acero S235'), coolant: { preferred: ['flood'], allowed: ['mist'], forbidden: [] }, hazards: [] },
    { id: 'mdf', name: T('MDF', 'MDF'), coolant: { preferred: ['vacuum'], allowed: ['dry'], forbidden: ['flood', 'mist'] }, hazards: [T('Its dust burns and harms the lungs: extraction and a mask.', 'Su polvo arde y daña los pulmones: aspiración y mascarilla.')] },
    { id: 'cfrp', name: T('Carbon fibre plate', 'Placa de fibra de carbono'), coolant: { preferred: ['vacuum'], allowed: ['mist'], forbidden: ['air'] }, hazards: [T('Its dust conducts electricity: keep it away from the electronics.', 'Su polvo conduce la electricidad: lejos de la electrónica.')] },
  ],
  controllers: [
    { id: 'grbl', name: 'grbl 1.1', atc: false, canned_cycles: false }, { id: 'grblhal', name: 'grblHAL', atc: true, canned_cycles: true },
    { id: 'fluidnc', name: 'FluidNC', atc: false, canned_cycles: false }, { id: 'linuxcnc', name: 'LinuxCNC', atc: true, canned_cycles: true },
  ],
  machines: [{ id: 'router', name: 'Test router', machine: ROUTER, source: 'https://example.org/router', supposed: {} }, { id: 'mill', name: 'Test mill', machine: MILL, source: 'https://example.org/mill', supposed: {} }],
  tools: TOOLS, tools_supposed: {}, threads: ['M2', 'M2.5', 'M3', 'M4', 'M5'],
  library: [
    part(0, 'servo_bracket', 'Servo plate', 'Placa de servo', 'servo_mounts', 'al6061', 1, 'router3', 21.4, {
      params: [param('thickness', 'Thickness', 'Espesor', 12, 6, 20, 0.5), param('bore', 'Bearing bore', 'Alojamiento del rodamiento', 22, 10, 30, 0.1)],
      critical: [T('Bearing bore Ø22 H7', 'Alojamiento de rodamiento Ø22 H7'), T('Four M3 threads', 'Cuatro roscas M3')],
    }),
    part(1, 'femur_plate', 'Thigh plate', 'Placa de fémur', 'structure', 'al6061', 2, 'router3', 48),
    part(2, 'tibia_plate', 'Shin plate', 'Placa de tibia', 'structure', 'cfrp', 2, 'router3', 17),
    part(3, 'motor_mount', 'Brushless motor mount', 'Soporte de motor sin escobillas', 'motor_mounts', 'al6061', 2, 'mill3', 63),
    part(4, 'bearing_608', '608 bearing housing', 'Alojamiento de rodamiento 608', 'bearing_housings', 'pom', 1, 'router3', 12),
    part(5, 'chassis_plate', 'Chassis plate', 'Placa de chasis', 'plates', 'mdf', 1, 'router3', 9),
    part(6, 'spur_gear', 'Spur gear', 'Engranaje recto', 'gears', 'pom', 3, 'axis4', null),
    part(7, 'timing_pulley', 'Timing pulley', 'Polea dentada', 'pulleys', 'al6061', 3, 'axis4', null, { thumb: null }),
    part(8, 'knee_cover', 'Knee cover', 'Tapa de rodilla', 'covers', 'pom', 2, 'router3', 26),
  ],
  programs: {
    camotics: { available: false, version: null, why: T('CAMotics is not on this computer.', 'CAMotics no está en este equipo.') },
    freecad: { available: false, version: null, why: T('FreeCAD is not on this computer.', 'FreeCAD no está en este equipo.') },
  },
  ...more,
})

// ------------------------------------------------------------------------------------------------ the part, looked at
const hole = (id, position, d_mm, depth_mm, more) => ({ id, position, axis: [0, 0, 1], d_mm, depth_mm, through: true, bottom: 'open', stack: null, thread: null, fit: null, suggests: null, note: null, ...more })
const view = (up, floors, more = {}) => ({ up, floors, hidden_mm2: 0, freeform_mm2: 0, min_corner_radius_mm: null, min_gap_mm: null, chamfers: [], ...more })
const features = (declared, moved = false) => ({
  box_min: [0, 0, 0], box_max: BOX, volume_mm3: 46250.5, area_mm2: 15230.2, min_wall_mm: 3.2, warnings: [],
  holes: [
    // The new one goes first, and the others no longer have the name they had.
    ...(moved ? [[40, 8], ...M3] : M3).map(([x, y], i) => hole(`h${i + 1}`, [x, y, 12], 2.5, 12, declared ? { thread: 'M3' } : { suggests: 'M3' })),
    hole(moved ? 'h6' : 'h5', [BORE.x, BORE.y, 6], BORE.d, 6, declared ? { fit: 'H7' } : {}),
  ],
  views: [
    view([0, 0, 1], [{ z: 12, area_mm2: 3284 }, { z: 6, area_mm2: 1116 }], { min_corner_radius_mm: 3, min_gap_mm: 22 }), view([0, 0, -1], [{ z: 0, area_mm2: 4400 }]),
    view([1, 0, 0], [{ z: 80, area_mm2: 720 }]), view([-1, 0, 0], [{ z: 0, area_mm2: 720 }]), view([0, 1, 0], [{ z: 60, area_mm2: 960 }]), view([0, -1, 0], [{ z: 0, area_mm2: 960 }]),
  ],
})
const at = ([x, y]) => [20 + x, 80 - y]
const label = (x, y, text, more = {}) => ({ x, y, text: T(text, text), anchor: 'middle', size: 3.5, angle: 0, ...more })
export const drawing = () => ({
  size: [180, 110],
  paths: [
    { d: rect(20, 20, 100, 80), kind: 'visible' }, { d: rect(38, 33, 82, 67), kind: 'visible' }, { d: circle(60, 50, 11), kind: 'visible' },
    ...M3.map((p) => ({ d: circle(...at(p), 1.25), kind: 'visible' })),
    { d: 'M 60 35 L 60 65 M 45 50 L 75 50', kind: 'centre' }, { d: 'M 20 82 L 20 92 M 100 82 L 100 92 M 20 90 L 100 90', kind: 'dimension' }, { d: 'M 18 20 L 8 20 M 18 80 L 8 80 M 10 20 L 10 80', kind: 'dimension' },
    { d: rect(120, 20, 132, 80), kind: 'visible' }, { d: 'M 126 33 L 126 67 M 126 33 L 120 33 M 126 67 L 120 67', kind: 'hidden' }, { d: 'M 120 82 L 120 92 M 132 82 L 132 92 M 120 90 L 132 90', kind: 'dimension' },
  ],
  texts: [label(60, 89, '80'), label(9, 50, '60', { angle: -90 }), label(126, 89, '12'), label(60, 30, 'Ø22'), { ...label(150, 50, ''), text: T('Side view', 'Vista lateral'), anchor: 'start' }],
})
export const inspectOf = (part, { sha256, moved = false } = {}) => {
  const mine = part.source === 'library' && part.id !== 'servo_bracket' ? whatCan().library.find((p) => p.id === part.id) : null
  return {
    format: 'talos-machining-inspect/1', sha256: sha256 ?? shaOf(part, moved), features: features(part.source === 'library', moved), mass_g: { al6061: 124.9, pom: 65.7, steel: 363.1, mdf: 34.7, cfrp: 72.6 }, drawing: drawing(),
    name: part.source === 'library' ? (mine?.name ?? T('Servo plate', 'Placa de servo')) : T(part.id, part.id),
    holes: moved ? { ...Object.fromEntries([[40, 8], ...M3].map((p, i) => [`h${i + 1}`, at(p)])), h6: [60, 50] } : { ...Object.fromEntries(M3.map((p, i) => [`h${i + 1}`, at(p)])), h5: [60, 50] },
  }
}

// ------------------------------------------------------------------------------------------------ the plan
const notice = (code, level, en, es, where = null) => ({ code, level, text: T(en, es), at: where })
const SOURCES = { test: { title: 'Made up for the tests', url: 'https://example.org/cutting' } }

function operation(n, x, tools, machine) {
  const t = tools.find((y) => y.id === x.tool) ?? tools[0]
  const over = x.overrides ?? {}
  const rpm = over.rpm ?? x.rpm ?? 0
  const fz = over.fz_mm ?? x.fz ?? 0
  const feed = over.feed_mm_min ?? round(rpm * fz * t.flutes, 1)
  const vc = round(Math.PI * t.d_mm * rpm / 1000, 1)
  const time = x.moves ? minutes(x.moves, feed || 1, machine.rapid_mm_min) : { cut: 0, rapid: 0 }
  const change = x.change === 'none' ? 0 : 2
  return {
    id: x.id, n, setup: x.id.slice(0, 2), kind: x.kind, title: x.title, goal: x.goal, why_here: x.why, tool: t.id, z_top: x.z[0], z_bottom: x.z[1], holes: x.holes ?? [], levels: x.levels ?? [],
    rpm, feed_mm_min: feed, plunge_mm_min: round(feed / 3, 1), vc_m_min: vc, fz_mm: fz, ap_mm: over.ap_mm ?? x.ap ?? 0, ae_mm: x.ae ?? 0, strategy: x.moves && x.ae ? 'climb' : 'none', entry: x.entry ?? 'none',
    ramp_deg: x.entry === 'helix' ? 2 : 0, peck_mm: x.peck ?? 0, leave_side_mm: x.leave ?? 0, leave_floor_mm: x.leave ?? 0, tabs: null, chamfer_mm: 0,
    limited_by: Object.keys(over).length > 0 ? ['override'] : (x.limited ?? []), ranges: x.manual ? {} : { vc_m_min: [150, 400], fz_mm: [0.02, 0.08] },
    formulas: x.manual ? [] : [
      { name: 'n', formula: '1000·Vc/(π·D)', with: `1000·${vc}/(π·${t.d_mm})`, value: rpm, unit: 'rpm' },
      { name: 'Vf', formula: 'n·z·fz', with: `${rpm}·${t.flutes}·${fz}`, value: feed, unit: 'mm/min' },
    ],
    sources: x.manual ? [] : ['test'], power_w: x.manual ? null : 120, coolant: x.manual ? 'dry' : 'air', coolant_codes: [], coolant_why: x.manual ? null : T('Air clears the chips so that they are not cut again.', 'El aire saca la viruta para no volver a cortarla.'),
    change: x.change, notices: x.notices ?? [], manual: x.manual === true,
    change_steps: x.change === 'manual' ? [T('The spindle stops and goes up.', 'El husillo para y sube.'), T(`Fit T${t.number} and tighten the collet.`, `Pon T${t.number} y aprieta la pinza.`), T('Touch off Z again where the plan says.', 'Vuelve a tocar Z donde dice el plan.')] : [],
    // Once the top has been faced, the block is 1 mm lower: that is what has to be written there.
    touch: x.touch ?? null,
    quality: x.quality ?? [],
    editable: x.manual ? {} : {
      rpm: { min: machine.rpm_min, max: machine.rpm_max, danger_above: Math.max(x.rpm ?? 0, round(machine.rpm_max * 0.95, 0)), danger_below: null, step: 100, calculated: x.rpm ?? 0 },
      fz_mm: { min: 0.005, max: 0.2, danger_above: 0.12, danger_below: 0.01, step: 0.005, calculated: x.fz ?? 0 },
      ...(x.ap ? { ap_mm: { min: 0.1, max: 6, danger_above: Math.max(3, x.ap), danger_below: null, step: 0.1, calculated: x.ap } } : {}),
    },
    time: { ...time, change, total: round(time.cut + time.rapid + change, 3) }, files: [], path: x.moves ? `paths/${x.id}.f32` : null,
  }
}

const withDefaults = (r) => ({
  stock: { auto: true, size_mm: null, allowance_side_mm: 3, allowance_top_mm: 1 }, holding: 'vise', mode: 'final', tool_change: 'auto', annotations: {}, overrides: {}, cost: {}, ...r,
})
/** A whole request, as the page sends it (without `do`). */
export const aRequest = (more = {}) => withDefaults({
  part: { source: 'library', assembly: null, id: 'servo_bracket', params: { thickness: 12, bore: 22 }, thickness_mm: null }, material: 'al6061', machine: ROUTER, tools: TOOLS, ...more,
})
export const planId = (request) => `${request.part.source === 'assembly' ? `${request.part.assembly}-` : ''}${request.part.id}`.toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^[_-]+/, '').slice(0, 64)

/**
 * The plan and all the files of its folder: `{plan, files: Map<name, Buffer>}`. `how`: `clean` (the usual), `blocked` (the simulation finds
 * two errors, there is no G-code) or `big` (a finishing pass of 300 000 moves).
 */
export function planOf(asked, how = 'clean', { solid = null, sha256 = shaOf(asked.part), madeAt = '2026-12-23T18:30:00Z', rules = RULES } = {}) {
  const request = withDefaults(asked)
  const { machine, tools } = request
  const usual = new Set(TOOLS.map((t) => t.id))
  const pick = (id) => (tools.some((t) => t.id === id) ? id : (tools.find((t) => !usual.has(t.id)) ?? tools[0]).id)
  const holes = (z0, z1) => M3.map(([x, y], i) => ({ id: `h${i + 1}`, x: x + 3, y: y + 3, z_top: z0, z_bottom: z1, d_mm: 2.5, through: true }))
  const change = machine.atc ? 'atc' : 'manual'
  const steps = [
    { id: 's1-face-1', kind: 'face', tool: 'o-flute-6-1f', z: [0, -1], rpm: 18000, fz: 0.05, ap: 0.5, ae: 4.2, moves: face([86, 66], -1, 4.2), title: T('Face the top', 'Planear la cara de arriba'),
      goal: T('Leaves the top flat and at its height: everything else is measured from it.', 'Deja la cara de arriba plana y a su altura: todo lo demás se mide desde ella.'), why: T('First, because it is the reference of Z.', 'Lo primero, porque es la referencia de Z.') },
    { id: 's1-rough-1', kind: 'rough', tool: 'o-flute-6-1f', z: [-1, -7], rpm: 18000, fz: 0.05, ap: 1, ae: 2.3, entry: 'helix', leave: 0.2, levels: [-7], moves: rough(), title: T('Rough the outline and the pocket', 'Desbastar el contorno y la caja'),
      goal: T('Takes away most of the material and leaves 0.2 mm for the finish.', 'Quita casi todo el material y deja 0,2 mm para el acabado.'), why: T('Before finishing, so that the part is no longer under strain.', 'Antes del acabado, para que la pieza ya no esté forzada.'),
      notices: [notice('low_rigidity', 'warning', 'With a light router, start with half the depth.', 'Con una fresadora ligera, empieza con la mitad de bajada.')] },
    { id: 's1-contour_finish-1', kind: 'contour_finish', tool: 'flat-3-2f', z: [-1, -7], rpm: 24000, fz: 0.02, ap: 6, ae: 0.2, limited: ['rpm_max'], levels: [-7], moves: finish(), title: T('Finish the walls', 'Acabar las paredes'),
      goal: T('Leaves the walls at their size.', 'Deja las paredes a su medida.'), why: T('After roughing, with a tool that has cut nothing else.', 'Después del desbaste, con una fresa que no ha cortado otra cosa.'),
      quality: [{ what: T('Width of the pocket', 'Ancho de la caja'), nominal_mm: 44, plus_mm: 0.1, minus_mm: 0, with: T('Caliper', 'Pie de rey') }] },
    { id: 's1-spot-1', kind: 'spot', tool: 'spot-90', z: [-1, -2.2], rpm: 12000, fz: 0.02, holes: holes(-1, -2.2), moves: drill(-2.2, 1.2), title: T('Mark the four holes', 'Marcar los cuatro agujeros'),
      goal: T('So that the drill does not wander.', 'Para que la broca no se desvíe.'), why: T('Just before drilling.', 'Justo antes de taladrar.') },
    { id: 's1-drill-1', kind: 'drill', tool: 'drill-2-5', z: [-1, -14], rpm: 10000, fz: 0.03, limited: ['rpm_min'], peck: 2.5, holes: holes(-1, -14), moves: drill(-14, 2.5), title: T('Drill 4 × Ø2.5', 'Taladrar 4 × Ø2,5'),
      goal: T('The hole that the M3 thread needs.', 'El agujero que pide la rosca M3.'), why: T('With the holes already marked.', 'Con los agujeros ya marcados.') },
    { id: 's1-bore-1', kind: 'bore', tool: 'flat-3-2f', z: [-7, -13.5], rpm: 24000, fz: 0.02, ap: 0.5, ae: 3, entry: 'helix', moves: bore(), title: T('Bore Ø22 H7 for the bearing', 'Alojamiento Ø22 H7 del rodamiento'),
      goal: T('The seat of the bearing, at its size.', 'El asiento del rodamiento, a su medida.'), why: T('In the same setup as the holes, so that they stay in line.', 'En el mismo montaje que los agujeros, para que queden alineados.'),
      quality: [{ what: T('Bore for the bearing', 'Alojamiento del rodamiento'), nominal_mm: 22, plus_mm: 0.021, minus_mm: 0, with: T('Bore gauge, or the bearing itself', 'Alesómetro, o el propio rodamiento') }] },
    { id: 's1-tap-1', kind: 'tap', tool: 'tap-m3', z: [-1, -13], holes: holes(-1, -13), manual: true, title: T('Tap 4 × M3 by hand', 'Roscar 4 × M3 a mano'),
      goal: T('The threads of the servo.', 'Las roscas del servo.'), why: T('By hand: this machine cannot follow the thread.', 'A mano: esta máquina no puede seguir la rosca.') },
    { id: 's2-face-1', kind: 'face', tool: 'o-flute-6-1f', z: [0, -1], rpm: 18000, fz: 0.05, ap: 0.5, ae: 4.2, moves: face([86, 66], -1, 4.2), title: T('Face the bottom', 'Planear la cara de abajo'),
      goal: T('Takes the 1 mm that is left and gives the thickness.', 'Quita el milímetro que sobra y da el espesor.'), why: T('Turned over, held by what is already finished.', 'Con la pieza dada la vuelta, sujeta por lo ya acabado.') },
  ]
  if (how === 'big') {
    const m = [[0, 0, 0, SAFE]]
    for (let i = 0; i < 300_000; i++) m.push([1, 43 + 20 * Math.sin(i / 50), 33 + 14 * Math.cos(i / 41), -1 - 6 * (i / 300_000)])
    steps[2].moves = [...m, [0, 43, 33, SAFE]]
  }
  // Where each new tool is touched off: on the raw block and, once it has been faced, 1 mm lower, on the rim of the pocket. In `big` the
  // finishing tool has nowhere left. Turned over, the raw face on top is as high as the block really is.
  const RAW = { x: 43, y: 33, z_mm: 0, flat_mm: 66 }
  const TURNED = { ...RAW, measure_mm: 13 }
  const FACED = { x: 12, y: 33, z_mm: -1, flat_mm: 18 }
  const touch = (s, changed) => (!changed || s.manual || (how === 'big' && s.id === 's1-contour_finish-1') ? null : s.id === 's2-face-1' ? TURNED : s.kind === 'face' ? RAW : FACED)
  let before = null
  const paths = new Map()
  const operations = steps.map((s, i) => {
    const id = pick(s.tool)
    const o = operation(i + 1, { ...s, tool: id, change: id === before ? 'none' : change, touch: touch(s, id !== before), overrides: request.overrides[s.id] }, tools, machine)
    before = id
    if (s.moves) paths.set(o.path, toBytes(s.moves))
    return o
  })
  const blocked = how === 'blocked'
  const ext = machine.controller === 'linuxcnc' ? 'ngc' : 'nc'
  const gcode = []
  const files = new Map([['part.stl', partStl()], ...paths])
  if (!blocked) {
    for (const o of operations.filter((x) => !x.manual)) {
      const last = gcode.at(-1)
      if (last && last.setup === o.setup && last.tool === o.tool) {
        last.operations.push(o.id)
        last.minutes = round(last.minutes + o.time.total, 3)
      } else gcode.push({ file: `gcode/${String(gcode.length + 1).padStart(2, '0')}_${o.setup}_${o.tool}.${ext}`, kind: 'run', setup: o.setup, tool: o.tool, operations: [o.id], lines: 0, minutes: o.time.total })
    }
    const alone = operations.filter((x) => !x.manual).map((o) => ({ file: `gcode/by_operation/${o.id}.${ext}`, kind: 'operation', setup: o.setup, tool: o.tool, operations: [o.id], lines: 0, minutes: o.time.total }))
    for (const g of [...gcode, ...alone]) {
      const text = `(made up for the tests: do not run)\nG21 G90 G17\n${g.operations.map((x) => `(${x})`).join('\n')}\nM5\nM30\n`
      g.lines = text.split('\n').length - 1
      files.set(g.file, Buffer.from(text))
      for (const o of operations) if (g.operations.includes(o.id)) o.files.push(g.file)
    }
    gcode.push(...alone)
  }
  files.set('result-s1.stl', terrain(0, 0, 86, 66, 1, -14, (x, y) => {
    const [a, b] = [x - 3, y - 3]
    if (a < 0 || b < 0 || a > 80 || b > 60) return -7
    return inBore(a, b) || inM3(a, b) ? null : inPocket(a, b) ? -7 : -1
  }))
  files.set('result-s2.stl', terrain(3, 3, 80, 60, 1, -13, (x, y) => (inBore(x - 3, y - 3) || inM3(x - 3, y - 3) ? null : -1)))
  const sum = (k) => round(operations.reduce((a, o) => a + o.time[k], 0), 3)
  const jaws = (top) => [[-10, -20, -30, 96, 0, top], [-10, 66, -30, 96, 86, top]]
  const setup = (id, n, title, up, matrix, sz) => ({
    id, n, title, up, matrix, stock_mm: [86, 66, sz], wcs: 'G54', holding: request.holding, grip_mm: 5, keepout: jaws(-9), pins: [], reference: T('The long side against the fixed jaw.', 'El lado largo contra la mordaza fija.'),
    clamping: [T('Clean the jaws and the block.', 'Limpia las mordazas y el bloque.'), T('Hold 5 mm at the bottom, on parallels, and tighten.', 'Coge 5 mm de abajo, sobre paralelas, y aprieta.')],
    zero: [T('X and Y: touch the front left corner of the block.', 'X e Y: toca la esquina delantera izquierda del bloque.'), T('Z: a sheet of paper on the top face.', 'Z: un papel sobre la cara de arriba.')],
  })
  const names = whatCan()
  const plan = {
    format: 'talos-machining-plan/1', id: planId(request), made_at: madeAt, version: '0.1.0', rules,
    part: { ref: request.part, name: inspectOf(request.part).name, solid, sha256, box_mm: BOX, volume_mm3: 46250.5, mass_g: 124.9 },
    request, material: { id: request.material, name: names.materials.find((m) => m.id === request.material)?.name ?? T(request.material, request.material), hazards: names.materials.find((m) => m.id === request.material)?.hazards ?? [] },
    tools, features: features(true),
    setups: [
      setup('s1', 1, T('Top side', 'Cara de arriba'), [0, 0, 1], [[1, 0, 0, 3], [0, 1, 0, 3], [0, 0, 1, -13], [0, 0, 0, 1]], 14),
      setup('s2', 2, T('Turned over', 'Dada la vuelta'), [0, 0, -1], [[1, 0, 0, 3], [0, -1, 0, 63], [0, 0, -1, -1], [0, 0, 0, 1]], 13),
    ],
    operations,
    simulation: {
      ok: !blocked, resolution_mm: 0.2, leftover_max_mm: 0.08, gouge_max_mm: blocked ? 0.6 : 0.01, results: [{ setup: 's1', file: 'result-s1.stl' }, { setup: 's2', file: 'result-s2.stl' }],
      checks: [
        ...(blocked ? [
          { code: 'gouge', level: 'error', text: T('It cuts 0.6 mm into the wall of the pocket.', 'Se come 0,6 mm de la pared de la caja.'), op: 's1-contour_finish-1', setup: 's1', at: [22.5, 33, -7], value_mm: 0.6 },
          { code: 'fixture_hit', level: 'error', text: T('The tool touches the front jaw.', 'La herramienta toca la mordaza de delante.'), op: 's1-rough-1', setup: 's1', at: [40, -0.3, -7], value_mm: 1.2 },
        ] : []),
        { code: 'leftover', level: 'warning', text: T('0.08 mm are left in the corners of the pocket.', 'Quedan 0,08 mm en las esquinas de la caja.'), op: 's1-contour_finish-1', setup: 's1', at: [22.5, 17.5, -7], value_mm: 0.08 },
      ],
    },
    second_opinion: { program: 'camotics', state: 'not_installed', text: T('CAMotics is not on this computer: there is no second opinion.', 'CAMotics no está en este equipo: no hay segunda opinión.'), volume_mm3: null, expected_mm3: null },
    gcode: { blocked: blocked ? [T('The simulation found 2 errors.', 'La simulación ha encontrado 2 errores.')] : [], mode: 'split', files: gcode },
    times: { cut: sum('cut'), rapid: sum('rapid'), change: sum('change'), total: sum('total') },
    cost: request.cost.machine_eur_h ? { total_eur: round(request.cost.machine_eur_h * sum('total') / 60, 2), lines: [{ what: T('Machine time', 'Tiempo de máquina'), eur: round(request.cost.machine_eur_h * sum('total') / 60, 2) }] } : null,
    safety: [
      { id: 'estop', text: T('The emergency stop is within reach.', 'La parada de emergencia está a mano.') }, { id: 'held', text: T('The part is well held: pulling it by hand does not move it.', 'La pieza está bien sujeta: tirando con la mano no se mueve.') },
      { id: 'zero', text: T('The work zero is where the plan says.', 'El cero de pieza está donde dice el plan.') }, { id: 'goggles', text: T('Goggles on, no gloves or loose sleeves.', 'Gafas puestas, sin guantes ni mangas sueltas.') },
    ],
    notices: [notice('starting_values', 'info', 'Starting values: adjust them on your machine.', 'Valores para empezar: ajústalos en tu máquina.')],
    not_covered: [T('The bending of the tool and of the machine.', 'Lo que se doblan la herramienta y la máquina.'), T('The wear of the tools.', 'El desgaste de las herramientas.')], sources: SOURCES,
  }
  for (const [lang, title] of [['en', 'Process sheet'], ['es', 'Hoja de proceso']]) {
    files.set(`sheet.${lang}.html`, Buffer.from(`<!doctype html><html lang="${lang}"><meta charset="utf-8"><title>${title}</title><h1>${title}: ${plan.part.name[lang]}</h1><ol>${operations.map((o) => `<li>${o.title[lang]}</li>`).join('')}</ol></html>`))
  }
  files.set('tools.csv', Buffer.from(`T,id,kind,d_mm\n${tools.map((t) => [t.number, t.id, t.kind, t.d_mm].join(',')).join('\n')}\n`))
  files.set('plan.json', Buffer.from(JSON.stringify(plan)))
  files.set('machining.json', leftOf(files))
  return { plan, files }
}
/** `machining.json` as the program writes it: every other file of the plan, with its size and its fingerprint. */
export const leftOf = (files) => Buffer.from(JSON.stringify({
  format: 'talos-machining-files/1',
  files: [...files].filter(([file]) => file !== 'machining.json').map(([file, b]) => ({ file, bytes: b.length, sha256: createHash('sha256').update(b).digest('hex') })),
}))

/**
 * A plan of the real program, as it left it: a spacer of Ø25 × 12 mm with a bore of 8, in acetal, on a 3018 and held in the vise, which has no
 * hold of it. Only its `plan.json`; the id, the rules and the fingerprint of the part are those the stand-in gives.
 */
export function realSpacer() {
  const plan = JSON.parse(readFileSync(new URL('./machining-spacer-in-a-vise.json', import.meta.url), 'utf8'))
  Object.assign(plan, { id: planId(plan.request), rules: RULES })
  plan.part.sha256 = shaOf(plan.request.part)
  return { plan, files: new Map([['plan.json', Buffer.from(JSON.stringify(plan))]]) }
}
