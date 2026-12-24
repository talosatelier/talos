// Proyecto sintético para las pruebas de la página: lo genera la prueba, nada sale de un proyecto real.
//
// crearProyecto(carpeta, variante) → { proyecto, estado, ... }
//   'completo'  : conjunto «banco» con dos piezas con malla (una STL, otra STEP con malla de «medir»), una sin malla,
//                 un componente con ficha, cuatro tornillos, una junta, montaje y cinco resultados (uno caducado,
//                 uno sin contrastar con el original, uno de versión anterior); conjunto «sin_piezas»; un JSON roto;
//                 un conjunto con nombre no válido; unas cargas (no son conjunto); tres simulaciones de «banco»
//                 (elementos finitos sobre la tapa, la misma «tal cual» (§9.8), fluidos solo con imagen y una rota).
//   'vacio'     : un proyecto sin ningún conjunto.

import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { stlBinario, trianguloscaja } from './herramientas/stl.mjs'
import { cajaEnRejilla, desplazamientoSintetico, f32, pngDegradado, tensionSintetica, u32 } from './herramientas/simulacion.mjs'

const sha = (b) => createHash('sha256').update(b).digest('hex')
const enc = (t) => Buffer.from(t, 'utf8')

/** La versión de hoy de una orden, la de su contrato: un resultado «al día» lleva esta, y no una escrita a mano que se queda vieja. */
const deHoy = (orden) => JSON.parse(readFileSync(new URL(`../../contracts/commands/${orden}.json`, import.meta.url), 'utf8')).version

function escribir(f, bytes) {
  mkdirSync(path.dirname(f), { recursive: true })
  writeFileSync(f, bytes)
  return bytes
}

/**
 * Un recibo con la forma de `contracts/receipt.schema.json` y de los recibos reales de la pata (umbrales con valor de
 * texto y unidad vacía, `seconds_queued` en el contexto). Con `generado: undefined` falta `contexto.generado`: fuera
 * del esquema a propósito, como un recibo escrito a mano (el servidor de verdad lo sirve con `generado: null`).
 */
export function reciboSintetico({ command: orden, version, verdict: veredicto, code: codigo, message: mensaje, inputs: entradas, data: datos, noCubre, idTrabajo, generated_at: generado, seconds: segundos, thresholds: umbrales, enCola }) {
  return {
    format: 'talos-receipt/1',
    command: orden,
    command_version: version,
    job_id: idTrabajo,
    verdict: veredicto,
    code: codigo,
    message: mensaje,
    ...(veredicto === 'not_evaluable' || veredicto === 'rejected' ? { what_would_work: 'Darle las entradas que faltan.' } : {}),
    complete: true,
    inputs: entradas,
    tools: [{ name: 'talos_trabajadores', version: '0.1.0' }, { name: 'prueba_sintetica', version: '1' }],
    thresholds: umbrales ?? {
      tolerancia_prueba_mm: { value: 0.01, unit: 'mm', origin: 'tool_decision', origin_detail: 'umbral sintético de la prueba' },
    },
    scope: { measured_on: 'las mallas sintéticas de la prueba', does_not_cover: noCubre },
    context: {
      ...(generado === undefined ? {} : { generated_at: generado }), seconds: segundos, ...(enCola === undefined ? {} : { seconds_queued: enCola }),
      base_folder: '/sintetico/proyecto', detail_path: `/sintetico/estado/jobs/${idTrabajo}`,
    },
    data: datos,
  }
}

const idT = (n) => sha(enc(`trabajo sintético ${n}`))

export function crearProyecto(carpeta, variante = 'completo') {
  const proyecto = path.join(carpeta, 'proyecto')
  const estado = path.join(carpeta, 'state')
  mkdirSync(proyecto, { recursive: true })
  mkdirSync(path.join(estado, 'jobs'), { recursive: true })
  if (variante === 'vacio') {
    escribir(path.join(proyecto, 'README.txt'), enc('Proyecto sin conjuntos.\n'))
    return { proyecto, estado }
  }

  // Piezas
  const baseStl = escribir(path.join(proyecto, 'parts/base.stl'), stlBinario(trianguloscaja([-30, -20, 0], [30, 20, 6])))
  const tapaStep = escribir(path.join(proyecto, 'parts/tapa.step'), enc('ISO-10303-21;\n/* STEP sintético: su malla la da «measure» */\nEND-ISO-10303-21;\n'))
  const soporteStep = escribir(path.join(proyecto, 'parts/soporte.step'), enc('ISO-10303-21;\n/* STEP sintético sin medir */\nEND-ISO-10303-21;\n'))
  const tapaMalla = stlBinario(trianguloscaja([-20, -15, 0], [20, 15, 4]))

  // Ficha del componente
  const ficha = {
    format: 'talos-datasheet/1',
    name: 'Motor sintético M-1',
    manufacturer: 'Prueba',
    type: 'passive',
    sources: [{ id: 'plano', title: 'Plano sintético de la prueba', url: 'https://example.invalid/plano', read_on: '2026-12-04' }],
    mass_g: { value: 18, status: 'assumed', note: 'dato sintético de la prueba' },
    box_mm: { x: { value: 20, status: 'source', source: 'plano' }, y: { value: 20, status: 'source', source: 'plano' }, z: { value: 13, status: 'source', source: 'plano' } },
    shapes: [
      { type: 'box', component_part: 'body', min: [-10, -10, 0], max: [10, 10, 10], status: 'source', source: 'plano' },
      { type: 'cylinder', component_part: 'output', center: [0, 0, 10], axis: [0, 0, 1], radius: 4, length: 3, status: 'source', source: 'plano' },
    ],
    mounting_holes: [],
  }
  const fichaBytes = escribir(path.join(proyecto, 'datasheets/motor.json'), enc(JSON.stringify(ficha, null, 1) + '\n'))

  // Conjunto
  const conjunto = {
    format: 'talos-assembly/1',
    name: 'Banco de pruebas',
    note: 'Conjunto sintético de las pruebas de la ventana.',
    base: 'base',
    parts: [
      { id: 'base', solid: 'parts/base.stl', placement: { position_mm: [0, 0, 0] } },
      { id: 'tapa', solid: 'parts/tapa.step', placement: { position_mm: [0, 0, 24], rotation: { axis: [1, 0, 0], degrees: 180 } } },
      { id: 'soporte', solid: 'parts/soporte.step', placement: { position_mm: [40, 0, 0] } },
    ],
    components: [{ id: 'motor', datasheet: 'datasheets/motor.json', placement: { position_mm: [-12, 0, 6], rotation: { axis: [0, 0, 1], degrees: 90 } } }],
    connections: [[-15, -10], [15, -10], [15, 10], [-15, 10]].map(([x, y], i) => ({
      id: `tornillo_${i + 1}`, type: 'screw', joins: ['tapa', 'base'],
      screw: { designation: 'M3x10', head: 'button_head', threads_into: 'plastic' },
      position_mm: [x, y, 24], axis: [0, 0, -1],
    })),
    joints: [{ id: 'bisagra', type: 'revolute', parent: 'base', child: 'tapa', axis: { point_mm: [0, -20, 20], direction: [1, 0, 0] }, limits_deg: [-10, 10] }],
    assembly_steps: [
      { step: 'motor_dentro', moves: ['motor'], direction: [0, 0, -1], travel_mm: 20 },
      { step: 'tapa_encima', moves: ['tapa'], direction: [0, 0, -1], travel_mm: 30 },
      { step: 'tornillos', moves: ['tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4'], direction: [0, 0, -1], travel_mm: 12 },
    ],
  }
  const conjuntoBytes = escribir(path.join(proyecto, 'banco.json'), enc(JSON.stringify(conjunto, null, 1) + '\n'))
  escribir(path.join(proyecto, 'sin_piezas.json'), enc(JSON.stringify({ format: 'talos-assembly/1', name: 'Conjunto sin piezas', parts: [] }) + '\n'))
  escribir(path.join(proyecto, 'roto.json'), enc('{"format": "talos-assembly/1", "parts": [\n'))
  escribir(path.join(proyecto, 'mal nombre.json'), enc(JSON.stringify({ format: 'talos-assembly/1', name: 'nombre con espacio', parts: [] }) + '\n'))
  escribir(path.join(proyecto, 'loads_banco.json'), enc(JSON.stringify({ format: 'talos-loads/1', cases: [] }) + '\n'))

  const ent = (papel, ruta, bytes) => ({ role: papel, path: ruta, sha256: sha(bytes), bytes: bytes.byteLength })
  const recibos = {}

  // 1. medir de la tapa: al día, publicado (con las claves en otro orden), con su malla en el estado.
  const t1 = idT(1)
  escribir(path.join(estado, 'jobs', t1, 'output/mesh/tapa.stl'), tapaMalla)
  recibos.medirTapa = reciboSintetico({
    command: 'measure', version: deHoy('measure'), verdict: 'passes', code: 'measured',
    message: 'Medido: 4800 mm³, 6,05 g, centro de masas en (0; 0; 2) mm.',
    inputs: [ent('solid', 'parts/tapa.step', tapaStep)],
    data: {
      volume_mm3: 4800, center_mm: [0, 0, 2], box_mm: { min: [-20, -15, 0], max: [20, 15, 4] },
      mesh: { closed: true, generated: true, path: 'output/mesh/tapa.stl', sha256: sha(tapaMalla), tolerance_mm: 0.01, triangles: 12 },
    },
    noCubre: ['la pieza impresa: todo se mide sobre la malla sintética', 'el reparto real de la masa'],
    idTrabajo: t1, generated_at: '2026-12-03T10:00:00.000+01:00', seconds: 2.212,
  })
  // 2. se_imprime de la base: caducado (la base ha cambiado desde entonces).
  const t2 = idT(2)
  recibos.imprimeBase = reciboSintetico({
    command: 'prints', version: deHoy('prints'), verdict: 'passes', code: 'ready',
    message: 'Se imprime sin soportes en 12 min.',
    inputs: [{ role: 'part', path: 'parts/base.stl', sha256: sha(enc('una base anterior')), bytes: 1234 }],
    data: { print_receipt: { minutos: 12, grams: 9.5 } },
    noCubre: ['la impresora real'],
    idTrabajo: t2, generated_at: '2026-12-01T09:00:00.000+01:00', seconds: 31.5,
  })
  // 3. encaja del conjunto: versión anterior de la prueba y sin trabajo en el estado (sin contrastar).
  const t3 = idT(3)
  recibos.fits = reciboSintetico({
    command: 'fits', version: '0.4.0', verdict: 'to_review', code: 'fits_with_items_to_review',
    message: 'Encaja con 2 cosas a mirar: la holgura más justa es 0,42 mm.',
    inputs: [
      ent('assembly', 'banco.json', conjuntoBytes), ent('datasheet', 'datasheets/motor.json', fichaBytes),
      ent('solid', 'parts/base.stl', baseStl), ent('solid', 'parts/tapa.step', tapaStep), ent('solid', 'parts/soporte.step', soporteStep),
    ],
    data: {
      clearances: [{ name: 'tapa_base', min_mm: 0.5, medido_mm: 0.42, verdict: 'to_review' }],
      collisions: [],
      assembly_steps: { pasos: 3, sin_choque: 3 },
    },
    noCubre: ['tolerancias de impresión: se mide sobre el sólido nominal', 'cables: no se modelan'],
    idTrabajo: t3, generated_at: '2026-12-03T11:00:00.000+01:00', seconds: 128.237,
  })
  // 4. simula del conjunto: falla, al día y publicado.
  const t4 = idT(4)
  recibos.simulate = reciboSintetico({
    command: 'simulate', version: deHoy('simulate'), verdict: 'fails', code: 'not_enough_torque',
    message: 'No se sostiene: la bisagra pide 0,8 N·m y el motor da 0,5 N·m.',
    inputs: [ent('assembly', 'banco.json', conjuntoBytes), ent('solid', 'parts/base.stl', baseStl), ent('solid', 'parts/tapa.step', tapaStep)],
    data: { joints: [{ id: 'bisagra', torque_nm: 0.8, par_disponible_nm: 0.5 }] },
    noCubre: ['rozamiento de la bisagra'],
    idTrabajo: t4, generated_at: '2026-12-03T12:00:00.000+01:00', seconds: 4.5,
  })
  // 5. un medir viejo de la tapa en otra carpeta (caducado): no se esconde, va plegado.
  const t5 = idT(5)
  recibos.medirTapaViejo = reciboSintetico({
    command: 'measure', version: '0.1.0', verdict: 'passes', code: 'measured',
    message: 'Medido: 4700 mm³.',
    inputs: [{ role: 'solid', path: 'parts/tapa.step', sha256: sha(enc('una tapa anterior')), bytes: 99 }],
    data: { volume_mm3: 4700, mesh: { closed: true, generated: false } },
    noCubre: ['la pieza impresa'],
    idTrabajo: t5, generated_at: '2026-11-30T10:00:00.000+01:00', seconds: 1.9,
  })

  // 6 y 7. Dos «aguanta» del conjunto al día con distinto cotejo: el más nuevo dice «pasa» y no está publicado
  // (sin trabajo en el estado); el anterior dice «falla» y sí lo está. Va delante el publicado (encargo §B).
  const umbralesReales = {
    oblique_allowable: { value: 'Tsai-Hill', unit: '', origin: 'proposal', origin_detail: 'criterio sintético con valor de texto, como en la pata' },
    group_within_mm: { value: 4.0, unit: 'mm', origin: 'tool_decision', origin_detail: 'umbral sintético' },
  }
  const entAguanta = [ent('assembly', 'banco.json', conjuntoBytes), ent('solid', 'parts/base.stl', baseStl), ent('solid', 'parts/tapa.step', tapaStep)]
  const t6 = idT(6)
  recibos.aguantaFalla = reciboSintetico({
    command: 'holds', version: '0.2.1', verdict: 'fails', code: 'rompe',
    message: 'Rompe: la base aguanta 0,7 veces la carga del caso «caida».',
    inputs: entAguanta, data: { cases: [{ id: 'caida', safety_factor: 0.7 }] },
    noCubre: ['las propiedades del material impreso'], thresholds: umbralesReales, enCola: 0.017,
    idTrabajo: t6, generated_at: '2026-12-03T13:00:00.000+01:00', seconds: 20.4,
  })
  const t7 = idT(7)
  recibos.aguantaNuevo = reciboSintetico({
    command: 'holds', version: '0.2.1', verdict: 'passes', code: 'holds',
    message: 'Aguanta: coeficiente mínimo 1,3.',
    inputs: entAguanta, data: { cases: [{ id: 'caida', safety_factor: 1.3 }] },
    noCubre: ['las propiedades del material impreso'], thresholds: umbralesReales, enCola: 0.02,
    idTrabajo: t7, generated_at: '2026-12-03T14:00:00.000+01:00', seconds: 19.8,
  })
  // 8. se_imprime de la tapa sin `contexto.generado` (fuera del esquema a propósito): «sin fecha», el más antiguo.
  const t8 = idT(8)
  recibos.imprimeTapaSinFecha = reciboSintetico({
    command: 'prints', version: deHoy('prints'), verdict: 'to_review', code: 'voladizo',
    message: 'Se imprime con un voladizo a mirar.',
    inputs: [ent('part', 'parts/tapa.step', tapaStep)], data: { print_receipt: { minutos: 9 } },
    noCubre: ['la impresora real'], idTrabajo: t8, generated_at: undefined, seconds: 12,
  })
  // 9 y 10. Resultados de otras épocas en historial/: un encaja y un simula anteriores (caducados), plegados.
  const t9 = idT(9)
  recibos.encajaHistorial = reciboSintetico({
    command: 'fits', version: '0.3.0', verdict: 'fails', code: 'collides',
    message: 'Choca la tapa con el motor.',
    inputs: [{ role: 'assembly', path: 'banco.json', sha256: sha(enc('un banco anterior')), bytes: 800 }],
    data: { collisions: [{ between: ['tapa', 'motor'] }] }, noCubre: ['cables: no se modelan'],
    idTrabajo: t9, generated_at: '2026-11-28T10:00:00.000+01:00', seconds: 90,
  })
  const t10 = idT(10)
  recibos.simulaHistorial = reciboSintetico({
    command: 'simulate', version: '0.2.0', verdict: 'passes', code: 'enough_torque',
    message: 'Se sostiene (con el banco anterior).',
    inputs: [{ role: 'assembly', path: 'banco.json', sha256: sha(enc('un banco anterior')), bytes: 800 }],
    data: {}, noCubre: ['rozamiento de la bisagra'],
    idTrabajo: t10, generated_at: '2026-11-29T10:00:00.000+01:00', seconds: 3,
  })

  const ficheros = {
    medirTapa: 'receipts/banco/tapa.measure.json',
    imprimeBase: 'receipts/banco/base.prints.json',
    fits: 'receipts/banco/fits.json',
    simulate: 'receipts/banco/simulate.json',
    medirTapaViejo: 'receipts/historial/tapa.measure.json',
    aguantaFalla: 'receipts/banco/holds.json',
    aguantaNuevo: 'receipts/banco/holds.nuevo.json',
    imprimeTapaSinFecha: 'receipts/banco/tapa.prints.json',
    encajaHistorial: 'receipts/historial/banco/fits.json',
    simulaHistorial: 'receipts/historial/banco/simulate.json',
  }
  /** Los que no tienen trabajo publicado en el estado (salen «sin contrastar con el original»). */
  const sinPublicar = new Set(['fits', 'aguantaNuevo'])
  const ordenado = (o) => (Array.isArray(o) ? o.map(ordenado) : o && typeof o === 'object'
    ? Object.fromEntries(Object.keys(o).sort().map((k) => [k, ordenado(o[k])])) : o)
  for (const [k, r] of Object.entries(recibos)) {
    escribir(path.join(proyecto, ficheros[k]), enc(JSON.stringify(ordenado(r), null, 1) + '\n'))
    // Publicado en el estado (con otro orden de claves y sin espacios), salvo los de `sinPublicar` (sin trabajo).
    if (!sinPublicar.has(k)) escribir(path.join(estado, 'jobs', r.job_id, 'receipt.json'), enc(JSON.stringify(r)))
  }
  escribirSimulaciones(proyecto, tapaStep)
  return { proyecto, estado, conjunto, recibos, ficheros, fueraDelEsquema: ['imprimeTapaSinFecha'] }
}

/**
 * Simulaciones del conjunto «banco» (§9), con la forma de las que escribe la demostración de elementos finitos:
 * - `tapa_tensiones`: elementos finitos sobre la tapa (colocada girada 180° y subida 24 mm en el conjunto), superficie
 *   en rejilla de 2,5 mm en el sistema de la pieza, tensión (con tope 3,5) y desplazamiento de 3 componentes;
 * - `tapa_tal_cual`: la misma, con cómo la enseñó quien simuló (§9.8): presentación (von Mises, deformada ×300 con
 *   el contorno, vista desde −y con z arriba, aristas y luces, y que deja cambiar la fuerza de 1 a 50 N sin recalcular,
 *   como la copia de la garra de F1), una fuerza de 10 N hacia arriba en el borde de abajo de x = 20 y el borde
 *   x = −20 empotrado;
 * - `aire_demo`: fluidos, sin pieza, solo una imagen PNG;
 * - `rota`: un `simulation.json` que no es JSON (sale como aviso en la lista).
 */
function escribirSimulaciones(proyecto, tapaStep) {
  const dir = path.join(proyecto, 'simulations')
  const { vertices, triangulos } = cajaEnRejilla([-20, -15, 0], [20, 15, 4], 2.5)
  const tension = vertices.map(([x]) => Math.fround(tensionSintetica(x)))
  const despl = vertices.flatMap(([x]) => desplazamientoSintetico(x))
  const modulo = vertices.map(([x]) => Math.fround(Math.hypot(...desplazamientoSintetico(x).map(Math.fround))))
  const t = path.join(dir, 'tapa_tensiones')
  escribir(path.join(t, 'vertices.f32'), f32(vertices.flat()))
  escribir(path.join(t, 'triangles.u32'), u32(triangulos.flat()))
  escribir(path.join(t, 'von_mises.f32'), f32(tension))
  escribir(path.join(t, 'displacement_xyz.f32'), f32(despl))
  const tapa = {
    format: 'talos-simulation/1', id: 'tapa_tensiones', type: 'finite_elements', title: 'Tensiones en la tapa (sintética)',
    assembly: 'banco', part: 'tapa', part_sha256: sha(tapaStep), generated_at: '2026-12-04T22:26:45+01:00',
    programs: [{ name: 'gmsh', version: '4.15.2', license: 'GPL-2.0-or-later' }, { name: 'scikit-fem', version: '12.0.2', license: 'BSD-3-Clause' }],
    assumptions: ['10 N hacia arriba en un borde (supuesto)', 'el otro borde, empotrado (supuesto)', 'PLA macizo e isótropo, E = 3500 MPa (supuesto)'],
    does_not_cover: ['Una pieza impresa por capas no es maciza ni isótropa.', 'La carga y la sujeción son supuestas.'],
    check: { text: 'Voladizo contra su fórmula (sintético)', error_pct: 0.2582499205282224 },
    numbers: [
      { name: 'von Mises máximo', value: 9.8, unit: 'MPa', note: 'en el borde cargado; depende de la malla' },
      { name: 'Desplazamiento máximo', value: 0.01, unit: 'mm', note: 'en x = 20 mm' },
      { name: 'Margen orientativo', value: 5.1, unit: '', note: 'frente a 50 MPa de ficha (supuesto)' },
    ],
    mesh: { frame: 'part', unit: 'mm', n_vertices: vertices.length, n_triangles: triangulos.length, vertices: 'vertices.f32', triangles: 'triangles.u32' },
    fields: [
      { id: 'von_mises', name: 'Tensión de von Mises', unit: 'MPa', components: 1, file: 'von_mises.f32', min: Math.min(...tension), max: Math.max(...tension), scale_cap: 3.5 },
      { id: 'displacement', name: 'Desplazamiento', unit: 'mm', components: 3, file: 'displacement_xyz.f32', min: Math.min(...modulo), max: Math.max(...modulo) },
    ],
  }
  escribir(path.join(t, 'simulation.json'), enc(JSON.stringify(tapa, null, 1) + '\n'))
  const tc = path.join(dir, 'tapa_tal_cual')
  for (const f of ['vertices.f32', 'triangles.u32', 'von_mises.f32', 'displacement_xyz.f32']) escribir(path.join(tc, f), readFileSync(path.join(t, f)))
  escribir(path.join(tc, 'fixed.u8'), Uint8Array.from(vertices, ([x]) => (x === -20 ? 1 : 0)))
  escribir(path.join(tc, 'simulation.json'), enc(JSON.stringify({
    ...tapa, id: 'tapa_tal_cual', title: 'Tensiones en la tapa, como la enseñó quien simuló (sintética)',
    presentation: {
      field: 'von_mises', deformed: { field: 'displacement', factor: 300, undeformed_outline: true },
      view: { from: [0, -1, 0], up: [0, 0, 1] }, edges: true, lights: true,
      rescale_load: { linear: true, min: 1, max: 50 },
    },
    loads: [{ type: 'force', point: [20, 0, 0], vector: [0, 0, 10], unit: 'N', text: '10 N hacia arriba en el borde de x = 20 (supuesto)' }],
    support_points: [{ type: 'fixed', vertices: 'fixed.u8', text: 'borde x = −20 empotrado (supuesto)' }],
  }, null, 1) + '\n'))
  const a = path.join(dir, 'aire_demo')
  escribir(path.join(a, 'velocidad.png'), pngDegradado(240, 120))
  escribir(path.join(a, 'simulation.json'), enc(JSON.stringify({
    format: 'talos-simulation/1', id: 'aire_demo', type: 'fluids', title: 'Aire alrededor de una caja (ejemplo sintético)', assembly: 'banco',
    generated_at: '2026-12-04T22:24:18+01:00', programs: [{ name: 'OpenFOAM', version: 'v2412', license: 'GPL-3.0-only' }],
    assumptions: ['Velocidad de entrada 0,03 m/s (supuesto)'], does_not_cover: ['Caja de ejemplo, no es el banco; sin validar.'],
    check: { text: 'Solo que el programa corre.' }, numbers: [{ name: 'Celdas', value: 14900, unit: '', note: 'log.checkMesh' }],
    images: [{ file: 'velocidad.png', title: 'Módulo de la velocidad (m/s), corte en z = 0' }],
  }, null, 1) + '\n'))
  escribir(path.join(dir, 'rota', 'simulation.json'), enc('{"format": "talos-simulation/1", "id": "rota",\n'))
}

/** Cambia el veredicto de `simula` en el proyecto (para probar que la pantalla se pone al día sola). */
export function cambiarSimula(proyecto, estado, veredicto, mensaje) {
  const f = path.join(proyecto, 'receipts/banco/simulate.json')
  const r = JSON.parse(readFileSync(f, 'utf8'))
  r.verdict = veredicto
  r.code = veredicto === 'passes' ? 'enough_torque' : 'not_enough_torque'
  r.message = mensaje
  writeFileSync(f, JSON.stringify(r, null, 1) + '\n')
  writeFileSync(path.join(estado, 'jobs', r.job_id, 'receipt.json'), JSON.stringify(r))
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const destino = process.argv[2]
  if (!destino) {
    process.stderr.write('uso: node pruebas/proyecto-sintetico.mjs <carpeta> [completo|vacio]\n')
    process.exit(2)
  }
  const r = crearProyecto(path.resolve(destino), process.argv[3] ?? 'completo')
  process.stdout.write(JSON.stringify({ proyecto: r.proyecto, estado: r.estado }) + '\n')
}
