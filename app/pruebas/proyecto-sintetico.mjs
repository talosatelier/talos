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
const deHoy = (orden) => JSON.parse(readFileSync(new URL(`../../contracts/ordenes/${orden}.json`, import.meta.url), 'utf8')).version

function escribir(f, bytes) {
  mkdirSync(path.dirname(f), { recursive: true })
  writeFileSync(f, bytes)
  return bytes
}

/**
 * Un recibo con la forma de `contracts/recibo.schema.json` y de los recibos reales de la pata (umbrales con valor de
 * texto y unidad vacía, `segundos_en_cola` en el contexto). Con `generado: undefined` falta `contexto.generado`: fuera
 * del esquema a propósito, como un recibo escrito a mano (el servidor de verdad lo sirve con `generado: null`).
 */
export function reciboSintetico({ orden, version, veredicto, codigo, mensaje, entradas, datos, noCubre, idTrabajo, generado, segundos, umbrales, enCola }) {
  return {
    formato: 'talos-recibo/1',
    orden,
    version_orden: version,
    id_trabajo: idTrabajo,
    veredicto,
    codigo,
    mensaje,
    ...(veredicto === 'no_evaluable' || veredicto === 'rechazado' ? { que_si_funcionaria: 'Darle las entradas que faltan.' } : {}),
    completo: true,
    entradas,
    herramientas: [{ nombre: 'talos_trabajadores', version: '0.1.0' }, { nombre: 'prueba_sintetica', version: '1' }],
    umbrales: umbrales ?? {
      tolerancia_prueba_mm: { valor: 0.01, unidad: 'mm', origen: 'decision_herramienta', detalle_origen: 'umbral sintético de la prueba' },
    },
    alcance: { medido_sobre: 'las mallas sintéticas de la prueba', no_cubre: noCubre },
    contexto: {
      ...(generado === undefined ? {} : { generado }), segundos, ...(enCola === undefined ? {} : { segundos_en_cola: enCola }),
      carpeta_base: '/sintetico/proyecto', ruta_detalle: `/sintetico/estado/trabajos/${idTrabajo}`,
    },
    datos,
  }
}

const idT = (n) => sha(enc(`trabajo sintético ${n}`))

export function crearProyecto(carpeta, variante = 'completo') {
  const proyecto = path.join(carpeta, 'proyecto')
  const estado = path.join(carpeta, 'estado')
  mkdirSync(proyecto, { recursive: true })
  mkdirSync(path.join(estado, 'trabajos'), { recursive: true })
  if (variante === 'vacio') {
    escribir(path.join(proyecto, 'LEEME.txt'), enc('Proyecto sin conjuntos.\n'))
    return { proyecto, estado }
  }

  // Piezas
  const baseStl = escribir(path.join(proyecto, 'piezas/base.stl'), stlBinario(trianguloscaja([-30, -20, 0], [30, 20, 6])))
  const tapaStep = escribir(path.join(proyecto, 'piezas/tapa.step'), enc('ISO-10303-21;\n/* STEP sintético: su malla la da «medir» */\nEND-ISO-10303-21;\n'))
  const soporteStep = escribir(path.join(proyecto, 'piezas/soporte.step'), enc('ISO-10303-21;\n/* STEP sintético sin medir */\nEND-ISO-10303-21;\n'))
  const tapaMalla = stlBinario(trianguloscaja([-20, -15, 0], [20, 15, 4]))

  // Ficha del componente
  const ficha = {
    formato: 'talos-ficha/1',
    nombre: 'Motor sintético M-1',
    fabricante: 'Prueba',
    tipo: 'pasivo',
    fuentes: [{ id: 'plano', titulo: 'Plano sintético de la prueba', url: 'https://example.invalid/plano', leida: '2026-12-04' }],
    masa_g: { valor: 18, estado: 'supuesto', nota: 'dato sintético de la prueba' },
    caja_mm: { x: { valor: 20, estado: 'fuente', fuente: 'plano' }, y: { valor: 20, estado: 'fuente', fuente: 'plano' }, z: { valor: 13, estado: 'fuente', fuente: 'plano' } },
    formas: [
      { tipo: 'caja', parte: 'cuerpo', min: [-10, -10, 0], max: [10, 10, 10], estado: 'fuente', fuente: 'plano' },
      { tipo: 'cilindro', parte: 'salida', centro: [0, 0, 10], eje: [0, 0, 1], radio: 4, largo: 3, estado: 'fuente', fuente: 'plano' },
    ],
    fijaciones: [],
  }
  const fichaBytes = escribir(path.join(proyecto, 'fichas/motor.json'), enc(JSON.stringify(ficha, null, 1) + '\n'))

  // Conjunto
  const conjunto = {
    formato: 'talos-conjunto/1',
    nombre: 'Banco de pruebas',
    nota: 'Conjunto sintético de las pruebas de la ventana.',
    base: 'base',
    piezas: [
      { id: 'base', solido: 'piezas/base.stl', colocacion: { posicion_mm: [0, 0, 0] } },
      { id: 'tapa', solido: 'piezas/tapa.step', colocacion: { posicion_mm: [0, 0, 24], giro: { eje: [1, 0, 0], grados: 180 } } },
      { id: 'soporte', solido: 'piezas/soporte.step', colocacion: { posicion_mm: [40, 0, 0] } },
    ],
    componentes: [{ id: 'motor', ficha: 'fichas/motor.json', colocacion: { posicion_mm: [-12, 0, 6], giro: { eje: [0, 0, 1], grados: 90 } } }],
    uniones: [[-15, -10], [15, -10], [15, 10], [-15, 10]].map(([x, y], i) => ({
      id: `tornillo_${i + 1}`, tipo: 'tornillo', une: ['tapa', 'base'],
      tornillo: { designacion: 'M3x10', cabeza: 'alomada', rosca_en: 'plastico' },
      posicion_mm: [x, y, 24], eje: [0, 0, -1],
    })),
    juntas: [{ id: 'bisagra', tipo: 'giro', padre: 'base', hijo: 'tapa', eje: { punto_mm: [0, -20, 20], direccion: [1, 0, 0] }, limites_grados: [-10, 10] }],
    montaje: [
      { paso: 'motor_dentro', mueve: ['motor'], direccion: [0, 0, -1], recorrido_mm: 20 },
      { paso: 'tapa_encima', mueve: ['tapa'], direccion: [0, 0, -1], recorrido_mm: 30 },
      { paso: 'tornillos', mueve: ['tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4'], direccion: [0, 0, -1], recorrido_mm: 12 },
    ],
  }
  const conjuntoBytes = escribir(path.join(proyecto, 'banco.json'), enc(JSON.stringify(conjunto, null, 1) + '\n'))
  escribir(path.join(proyecto, 'sin_piezas.json'), enc(JSON.stringify({ formato: 'talos-conjunto/1', nombre: 'Conjunto sin piezas', piezas: [] }) + '\n'))
  escribir(path.join(proyecto, 'roto.json'), enc('{"formato": "talos-conjunto/1", "piezas": [\n'))
  escribir(path.join(proyecto, 'mal nombre.json'), enc(JSON.stringify({ formato: 'talos-conjunto/1', nombre: 'nombre con espacio', piezas: [] }) + '\n'))
  escribir(path.join(proyecto, 'cargas_banco.json'), enc(JSON.stringify({ formato: 'talos-cargas/1', casos: [] }) + '\n'))

  const ent = (papel, ruta, bytes) => ({ papel, ruta, sha256: sha(bytes), bytes: bytes.byteLength })
  const recibos = {}

  // 1. medir de la tapa: al día, publicado (con las claves en otro orden), con su malla en el estado.
  const t1 = idT(1)
  escribir(path.join(estado, 'trabajos', t1, 'salida/malla/tapa.stl'), tapaMalla)
  recibos.medirTapa = reciboSintetico({
    orden: 'medir', version: deHoy('medir'), veredicto: 'pasa', codigo: 'medido',
    mensaje: 'Medido: 4800 mm³, 6,05 g, centro de masas en (0; 0; 2) mm.',
    entradas: [ent('solido', 'piezas/tapa.step', tapaStep)],
    datos: {
      volumen_mm3: 4800, centro_mm: [0, 0, 2], caja_mm: { min: [-20, -15, 0], max: [20, 15, 4] },
      malla: { cerrada: true, generada: true, ruta: 'salida/malla/tapa.stl', sha256: sha(tapaMalla), tolerancia_mm: 0.01, triangulos: 12 },
    },
    noCubre: ['la pieza impresa: todo se mide sobre la malla sintética', 'el reparto real de la masa'],
    idTrabajo: t1, generado: '2026-12-03T10:00:00.000+01:00', segundos: 2.212,
  })
  // 2. se_imprime de la base: caducado (la base ha cambiado desde entonces).
  const t2 = idT(2)
  recibos.imprimeBase = reciboSintetico({
    orden: 'se_imprime', version: deHoy('se_imprime'), veredicto: 'pasa', codigo: 'listo',
    mensaje: 'Se imprime sin soportes en 12 min.',
    entradas: [{ papel: 'pieza', ruta: 'piezas/base.stl', sha256: sha(enc('una base anterior')), bytes: 1234 }],
    datos: { impresion: { minutos: 12, gramos: 9.5 } },
    noCubre: ['la impresora real'],
    idTrabajo: t2, generado: '2026-12-01T09:00:00.000+01:00', segundos: 31.5,
  })
  // 3. encaja del conjunto: versión anterior de la prueba y sin trabajo en el estado (sin contrastar).
  const t3 = idT(3)
  recibos.encaja = reciboSintetico({
    orden: 'encaja', version: '0.4.0', veredicto: 'a_mirar', codigo: 'encaja_con_a_mirar',
    mensaje: 'Encaja con 2 cosas a mirar: la holgura más justa es 0,42 mm.',
    entradas: [
      ent('conjunto', 'banco.json', conjuntoBytes), ent('ficha', 'fichas/motor.json', fichaBytes),
      ent('solido', 'piezas/base.stl', baseStl), ent('solido', 'piezas/tapa.step', tapaStep), ent('solido', 'piezas/soporte.step', soporteStep),
    ],
    datos: {
      holguras: [{ nombre: 'tapa_base', minimo_mm: 0.5, medido_mm: 0.42, veredicto: 'a_mirar' }],
      choques: [],
      montaje: { pasos: 3, sin_choque: 3 },
    },
    noCubre: ['tolerancias de impresión: se mide sobre el sólido nominal', 'cables: no se modelan'],
    idTrabajo: t3, generado: '2026-12-03T11:00:00.000+01:00', segundos: 128.237,
  })
  // 4. simula del conjunto: falla, al día y publicado.
  const t4 = idT(4)
  recibos.simula = reciboSintetico({
    orden: 'simula', version: deHoy('simula'), veredicto: 'falla', codigo: 'no_sostiene',
    mensaje: 'No se sostiene: la bisagra pide 0,8 N·m y el motor da 0,5 N·m.',
    entradas: [ent('conjunto', 'banco.json', conjuntoBytes), ent('solido', 'piezas/base.stl', baseStl), ent('solido', 'piezas/tapa.step', tapaStep)],
    datos: { juntas: [{ id: 'bisagra', par_nm: 0.8, par_disponible_nm: 0.5 }] },
    noCubre: ['rozamiento de la bisagra'],
    idTrabajo: t4, generado: '2026-12-03T12:00:00.000+01:00', segundos: 4.5,
  })
  // 5. un medir viejo de la tapa en otra carpeta (caducado): no se esconde, va plegado.
  const t5 = idT(5)
  recibos.medirTapaViejo = reciboSintetico({
    orden: 'medir', version: '0.1.0', veredicto: 'pasa', codigo: 'medido',
    mensaje: 'Medido: 4700 mm³.',
    entradas: [{ papel: 'solido', ruta: 'piezas/tapa.step', sha256: sha(enc('una tapa anterior')), bytes: 99 }],
    datos: { volumen_mm3: 4700, malla: { cerrada: true, generada: false } },
    noCubre: ['la pieza impresa'],
    idTrabajo: t5, generado: '2026-11-30T10:00:00.000+01:00', segundos: 1.9,
  })

  // 6 y 7. Dos «aguanta» del conjunto al día con distinto cotejo: el más nuevo dice «pasa» y no está publicado
  // (sin trabajo en el estado); el anterior dice «falla» y sí lo está. Va delante el publicado (encargo §B).
  const umbralesReales = {
    admisible_oblicuo: { valor: 'Tsai-Hill', unidad: '', origen: 'propuesta', detalle_origen: 'criterio sintético con valor de texto, como en la pata' },
    agrupa_mm: { valor: 4.0, unidad: 'mm', origen: 'decision_herramienta', detalle_origen: 'umbral sintético' },
  }
  const entAguanta = [ent('conjunto', 'banco.json', conjuntoBytes), ent('solido', 'piezas/base.stl', baseStl), ent('solido', 'piezas/tapa.step', tapaStep)]
  const t6 = idT(6)
  recibos.aguantaFalla = reciboSintetico({
    orden: 'aguanta', version: '0.2.1', veredicto: 'falla', codigo: 'rompe',
    mensaje: 'Rompe: la base aguanta 0,7 veces la carga del caso «caida».',
    entradas: entAguanta, datos: { casos: [{ id: 'caida', coeficiente: 0.7 }] },
    noCubre: ['las propiedades del material impreso'], umbrales: umbralesReales, enCola: 0.017,
    idTrabajo: t6, generado: '2026-12-03T13:00:00.000+01:00', segundos: 20.4,
  })
  const t7 = idT(7)
  recibos.aguantaNuevo = reciboSintetico({
    orden: 'aguanta', version: '0.2.1', veredicto: 'pasa', codigo: 'aguanta',
    mensaje: 'Aguanta: coeficiente mínimo 1,3.',
    entradas: entAguanta, datos: { casos: [{ id: 'caida', coeficiente: 1.3 }] },
    noCubre: ['las propiedades del material impreso'], umbrales: umbralesReales, enCola: 0.02,
    idTrabajo: t7, generado: '2026-12-03T14:00:00.000+01:00', segundos: 19.8,
  })
  // 8. se_imprime de la tapa sin `contexto.generado` (fuera del esquema a propósito): «sin fecha», el más antiguo.
  const t8 = idT(8)
  recibos.imprimeTapaSinFecha = reciboSintetico({
    orden: 'se_imprime', version: '0.6.0', veredicto: 'a_mirar', codigo: 'voladizo',
    mensaje: 'Se imprime con un voladizo a mirar.',
    entradas: [ent('pieza', 'piezas/tapa.step', tapaStep)], datos: { impresion: { minutos: 9 } },
    noCubre: ['la impresora real'], idTrabajo: t8, generado: undefined, segundos: 12,
  })
  // 9 y 10. Resultados de otras épocas en historial/: un encaja y un simula anteriores (caducados), plegados.
  const t9 = idT(9)
  recibos.encajaHistorial = reciboSintetico({
    orden: 'encaja', version: '0.3.0', veredicto: 'falla', codigo: 'choca',
    mensaje: 'Choca la tapa con el motor.',
    entradas: [{ papel: 'conjunto', ruta: 'banco.json', sha256: sha(enc('un banco anterior')), bytes: 800 }],
    datos: { choques: [{ entre: ['tapa', 'motor'] }] }, noCubre: ['cables: no se modelan'],
    idTrabajo: t9, generado: '2026-11-28T10:00:00.000+01:00', segundos: 90,
  })
  const t10 = idT(10)
  recibos.simulaHistorial = reciboSintetico({
    orden: 'simula', version: '0.2.0', veredicto: 'pasa', codigo: 'sostiene',
    mensaje: 'Se sostiene (con el banco anterior).',
    entradas: [{ papel: 'conjunto', ruta: 'banco.json', sha256: sha(enc('un banco anterior')), bytes: 800 }],
    datos: {}, noCubre: ['rozamiento de la bisagra'],
    idTrabajo: t10, generado: '2026-11-29T10:00:00.000+01:00', segundos: 3,
  })

  const ficheros = {
    medirTapa: 'recibos/banco/tapa.medir.json',
    imprimeBase: 'recibos/banco/base.se_imprime.json',
    encaja: 'recibos/banco/encaja.json',
    simula: 'recibos/banco/simula.json',
    medirTapaViejo: 'recibos/historial/tapa.medir.json',
    aguantaFalla: 'recibos/banco/aguanta.json',
    aguantaNuevo: 'recibos/banco/aguanta.nuevo.json',
    imprimeTapaSinFecha: 'recibos/banco/tapa.se_imprime.json',
    encajaHistorial: 'recibos/historial/banco/encaja.json',
    simulaHistorial: 'recibos/historial/banco/simula.json',
  }
  /** Los que no tienen trabajo publicado en el estado (salen «sin contrastar con el original»). */
  const sinPublicar = new Set(['encaja', 'aguantaNuevo'])
  const ordenado = (o) => (Array.isArray(o) ? o.map(ordenado) : o && typeof o === 'object'
    ? Object.fromEntries(Object.keys(o).sort().map((k) => [k, ordenado(o[k])])) : o)
  for (const [k, r] of Object.entries(recibos)) {
    escribir(path.join(proyecto, ficheros[k]), enc(JSON.stringify(ordenado(r), null, 1) + '\n'))
    // Publicado en el estado (con otro orden de claves y sin espacios), salvo los de `sinPublicar` (sin trabajo).
    if (!sinPublicar.has(k)) escribir(path.join(estado, 'trabajos', r.id_trabajo, 'recibo.json'), enc(JSON.stringify(r)))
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
 * - `rota`: un `simulacion.json` que no es JSON (sale como aviso en la lista).
 */
function escribirSimulaciones(proyecto, tapaStep) {
  const dir = path.join(proyecto, 'simulaciones')
  const { vertices, triangulos } = cajaEnRejilla([-20, -15, 0], [20, 15, 4], 2.5)
  const tension = vertices.map(([x]) => Math.fround(tensionSintetica(x)))
  const despl = vertices.flatMap(([x]) => desplazamientoSintetico(x))
  const modulo = vertices.map(([x]) => Math.fround(Math.hypot(...desplazamientoSintetico(x).map(Math.fround))))
  const t = path.join(dir, 'tapa_tensiones')
  escribir(path.join(t, 'vertices.f32'), f32(vertices.flat()))
  escribir(path.join(t, 'triangulos.u32'), u32(triangulos.flat()))
  escribir(path.join(t, 'von_mises.f32'), f32(tension))
  escribir(path.join(t, 'desplazamiento_xyz.f32'), f32(despl))
  const tapa = {
    formato: 'talos-simulacion/1', id: 'tapa_tensiones', tipo: 'elementos_finitos', titulo: 'Tensiones en la tapa (sintética)',
    conjunto: 'banco', pieza: 'tapa', pieza_sha256: sha(tapaStep), generado: '2026-12-04T22:26:45+01:00',
    programas: [{ nombre: 'gmsh', version: '4.15.2', licencia: 'GPL-2.0-or-later' }, { nombre: 'scikit-fem', version: '12.0.2', licencia: 'BSD-3-Clause' }],
    supuestos: ['10 N hacia arriba en un borde (supuesto)', 'el otro borde, empotrado (supuesto)', 'PLA macizo e isótropo, E = 3500 MPa (supuesto)'],
    no_cubre: ['Una pieza impresa por capas no es maciza ni isótropa.', 'La carga y la sujeción son supuestas.'],
    comprobacion: { texto: 'Voladizo contra su fórmula (sintético)', error_pct: 0.2582499205282224 },
    numeros: [
      { nombre: 'von Mises máximo', valor: 9.8, unidad: 'MPa', nota: 'en el borde cargado; depende de la malla' },
      { nombre: 'Desplazamiento máximo', valor: 0.01, unidad: 'mm', nota: 'en x = 20 mm' },
      { nombre: 'Margen orientativo', valor: 5.1, unidad: '', nota: 'frente a 50 MPa de ficha (supuesto)' },
    ],
    malla: { sistema: 'pieza', unidad: 'mm', n_vertices: vertices.length, n_triangulos: triangulos.length, vertices: 'vertices.f32', triangulos: 'triangulos.u32' },
    campos: [
      { id: 'von_mises', nombre: 'Tensión de von Mises', unidad: 'MPa', componentes: 1, fichero: 'von_mises.f32', min: Math.min(...tension), max: Math.max(...tension), tope_escala: 3.5 },
      { id: 'desplazamiento', nombre: 'Desplazamiento', unidad: 'mm', componentes: 3, fichero: 'desplazamiento_xyz.f32', min: Math.min(...modulo), max: Math.max(...modulo) },
    ],
  }
  escribir(path.join(t, 'simulacion.json'), enc(JSON.stringify(tapa, null, 1) + '\n'))
  const tc = path.join(dir, 'tapa_tal_cual')
  for (const f of ['vertices.f32', 'triangulos.u32', 'von_mises.f32', 'desplazamiento_xyz.f32']) escribir(path.join(tc, f), readFileSync(path.join(t, f)))
  escribir(path.join(tc, 'empotrado.u8'), Uint8Array.from(vertices, ([x]) => (x === -20 ? 1 : 0)))
  escribir(path.join(tc, 'simulacion.json'), enc(JSON.stringify({
    ...tapa, id: 'tapa_tal_cual', titulo: 'Tensiones en la tapa, como la enseñó quien simuló (sintética)',
    presentacion: {
      campo: 'von_mises', deformada: { campo: 'desplazamiento', factor: 300, contorno_sin_deformar: true },
      vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: true, luces: true,
      reescalar_carga: { lineal: true, min: 1, max: 50 },
    },
    cargas: [{ tipo: 'fuerza', punto: [20, 0, 0], vector: [0, 0, 10], unidad: 'N', texto: '10 N hacia arriba en el borde de x = 20 (supuesto)' }],
    apoyos: [{ tipo: 'empotrado', vertices: 'empotrado.u8', texto: 'borde x = −20 empotrado (supuesto)' }],
  }, null, 1) + '\n'))
  const a = path.join(dir, 'aire_demo')
  escribir(path.join(a, 'velocidad.png'), pngDegradado(240, 120))
  escribir(path.join(a, 'simulacion.json'), enc(JSON.stringify({
    formato: 'talos-simulacion/1', id: 'aire_demo', tipo: 'fluidos', titulo: 'Aire alrededor de una caja (ejemplo sintético)', conjunto: 'banco',
    generado: '2026-12-04T22:24:18+01:00', programas: [{ nombre: 'OpenFOAM', version: 'v2412', licencia: 'GPL-3.0-only' }],
    supuestos: ['Velocidad de entrada 0,03 m/s (supuesto)'], no_cubre: ['Caja de ejemplo, no es el banco; sin validar.'],
    comprobacion: { texto: 'Solo que el programa corre.' }, numeros: [{ nombre: 'Celdas', valor: 14900, unidad: '', nota: 'log.checkMesh' }],
    imagenes: [{ fichero: 'velocidad.png', titulo: 'Módulo de la velocidad (m/s), corte en z = 0' }],
  }, null, 1) + '\n'))
  escribir(path.join(dir, 'rota', 'simulacion.json'), enc('{"formato": "talos-simulacion/1", "id": "rota",\n'))
}

/** Cambia el veredicto de `simula` en el proyecto (para probar que la pantalla se pone al día sola). */
export function cambiarSimula(proyecto, estado, veredicto, mensaje) {
  const f = path.join(proyecto, 'recibos/banco/simula.json')
  const r = JSON.parse(readFileSync(f, 'utf8'))
  r.veredicto = veredicto
  r.codigo = veredicto === 'pasa' ? 'sostiene' : 'no_sostiene'
  r.mensaje = mensaje
  writeFileSync(f, JSON.stringify(r, null, 1) + '\n')
  writeFileSync(path.join(estado, 'trabajos', r.id_trabajo, 'recibo.json'), JSON.stringify(r))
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
