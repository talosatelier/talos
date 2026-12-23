// Simulaciones (contrato §9): mapa de colores, escala con tope, lectura de los ficheros de datos (tamaños, índices de
// triángulo, valores finitos), módulo de un campo de 3 componentes y deformada.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  aMilimetros, armarSimulacion, flechaDeCarga, textoDeCarga, cifras, colorDeEscala, deformar, ErrorSimulacion, escalaCotejada, escalaDeCampo, exageracionPorDefecto,
  indiceDeEscala, indicesDeColor, leerCampo, leerTriangulos, leerVertices, marcasDeEscala, moduloPorVertice, motivoImagenNoValida,
  nombreDeTipo, textoDeEscala,
} from '../../src/dominio/simulacion.ts'
import { TURBO_SRGB } from '../../src/dominio/turbo.ts'
import type { Simulacion } from '../../src/api/tipos.ts'
import { leerSimulaciones, RespuestaRara } from '../../src/api/validar.ts'

const f32 = (xs: number[]): ArrayBuffer => new Float32Array(xs).buffer
const u32 = (xs: number[]): ArrayBuffer => new Uint32Array(xs).buffer
const turbo = (i: number): [number, number, number] => [TURBO_SRGB[i * 3]!, TURBO_SRGB[i * 3 + 1]!, TURBO_SRGB[i * 3 + 2]!]

test('el tipo se dice en llano; uno que no se conoce, tal cual', () => {
  assert.equal(nombreDeTipo('elementos_finitos'), 'Tensiones')
  assert.equal(nombreDeTipo('fluidos'), 'Fluidos')
  assert.equal(nombreDeTipo('calor'), 'Calor')
  assert.equal(nombreDeTipo('vibraciones_raras'), 'vibraciones_raras')
  assert.equal(nombreDeTipo('__proto__'), '__proto__')
})

test('la tabla «turbo» tiene 256 colores y empieza y acaba como la de matplotlib', () => {
  assert.equal(TURBO_SRGB.length, 256 * 3)
  assert.deepEqual(turbo(0), [0.18995, 0.07176, 0.23217])
  assert.deepEqual(turbo(255), [0.4796, 0.01583, 0.01055])
})

test('un valor cae en el color ⌊t·256⌋ de la tabla, recortado a los extremos (como la tabla de 256 de VTK)', () => {
  assert.equal(indiceDeEscala(0, 0, 3.5), 0)
  assert.equal(indiceDeEscala(-1, 0, 3.5), 0)
  assert.equal(indiceDeEscala(3.5, 0, 3.5), 255)
  assert.equal(indiceDeEscala(9.8, 0, 3.5), 255)
  assert.equal(indiceDeEscala(1.75, 0, 3.5), 128)
  assert.equal(indiceDeEscala(1.7499, 0, 3.5), 127)
  assert.deepEqual(colorDeEscala(1.75, 0, 3.5), turbo(128))
  // Una escala sin anchura (campo constante) no divide entre cero: todo va al primer color.
  assert.equal(indiceDeEscala(2, 2, 2), 0)
  assert.equal(indiceDeEscala(Number.NaN, 0, 1), 0)
})

test('con tope, la escala llega al tope y no al máximo; sin tope, al máximo', () => {
  const con = escalaDeCampo({ min: 0.0098, max: 9.843, tope_escala: 3.5 })
  assert.deepEqual(con, { min: 0.0098, alto: 3.5, tope: 3.5, max: 9.843 })
  const sin = escalaDeCampo({ min: 0, max: 0.0105, tope_escala: null })
  assert.deepEqual(sin, { min: 0, alto: 0.0105, tope: null, max: 0.0105 })
  // 2 MPa con tope 3,5 no es el mismo color que con la escala hasta el máximo real.
  assert.notDeepEqual(colorDeEscala(2, con.min, con.alto), colorDeEscala(2, con.min, con.max))
})

test('la escala dice el tope y el máximo real con su unidad', () => {
  assert.equal(textoDeEscala(escalaDeCampo({ min: 0.0098, max: 9.843, tope_escala: 3.5 }), 'MPa'), 'tope 3,5 · máximo real 9,84 MPa')
  assert.equal(textoDeEscala(escalaDeCampo({ min: 0, max: 0.0105, tope_escala: null }), 'mm'), 'de 0 a 0,0105 mm')
})

test('las cifras salen con tres significativas y coma decimal', () => {
  assert.equal(cifras(9.843033790588379), '9,84')
  assert.equal(cifras(3.5), '3,5')
  assert.equal(cifras(0.00975936558097601), '0,00976')
  assert.equal(cifras(0), '0')
  assert.equal(cifras(14900), '14900')
  assert.equal(cifras(-0.012345), '-0,0123')
})

test('las marcas de la escala van del mínimo al alto, repartidas', () => {
  assert.deepEqual(marcasDeEscala(0, 3.5, 6), [0, 0.7, 1.4, 2.1, 2.8, 3.5].map((x) => x))
  assert.deepEqual(marcasDeEscala(2, 2, 6), [2])
})

test('los índices de color de un campo usan la escala con tope', () => {
  const ind = indicesDeColor(new Float32Array([0, 1.75, 3.5, 9.8]), { min: 0, alto: 3.5, tope: 3.5, max: 9.8 })
  assert.deepEqual([...ind], [0, 128, 255, 255])
})

test('los vértices tienen que ser n×3 float32 finitos', () => {
  assert.deepEqual([...leerVertices(f32([0, 1, 2, 3, 4, 5]), 2)], [0, 1, 2, 3, 4, 5])
  assert.throws(() => leerVertices(f32([0, 1, 2, 3, 4]), 2), (e: unknown) => e instanceof ErrorSimulacion && /vértices/.test(e.message))
  assert.throws(() => leerVertices(f32([0, 1, Number.NaN]), 1), (e: unknown) => e instanceof ErrorSimulacion && /finito/.test(e.message))
  assert.throws(() => leerVertices(f32([0, 1, Number.POSITIVE_INFINITY]), 1), ErrorSimulacion)
})

test('un índice de triángulo fuera de rango (≥ n_vertices) no se dibuja: se dice', () => {
  assert.deepEqual([...leerTriangulos(u32([0, 1, 2]), 1, 3)], [0, 1, 2])
  assert.throws(() => leerTriangulos(u32([0, 1, 3]), 1, 3), (e: unknown) => e instanceof ErrorSimulacion && /3/.test(e.message) && /fuera/.test(e.message))
  assert.throws(() => leerTriangulos(u32([0, 1, 0xffffffff]), 1, 3), ErrorSimulacion)
  assert.throws(() => leerTriangulos(u32([0, 1]), 1, 3), (e: unknown) => e instanceof ErrorSimulacion && /triángulos/.test(e.message))
})

test('un campo tiene n×componentes valores finitos', () => {
  assert.deepEqual([...leerCampo(f32([1, 2]), 2, 1, 'von Mises')], [1, 2])
  assert.throws(() => leerCampo(f32([1, 2, 3]), 2, 1, 'von Mises'), (e: unknown) => e instanceof ErrorSimulacion && /von Mises/.test(e.message))
  assert.throws(() => leerCampo(f32([1, Number.NaN]), 2, 1, 'von Mises'), (e: unknown) => e instanceof ErrorSimulacion && /finito/.test(e.message))
})

test('un campo de 3 componentes se pinta por su módulo', () => {
  const m = moduloPorVertice(new Float32Array([3, 4, 0, 0, 0, 0, 1, 2, 2]), 3)
  assert.deepEqual([...m], [5, 0, 3])
  const uno = new Float32Array([7, 8])
  assert.equal(moduloPorVertice(uno, 1), uno)
})

test('la deformada suma N veces el desplazamiento a cada vértice', () => {
  const p = deformar(new Float32Array([0, 0, 0, 10, 0, 0]), new Float32Array([0, 0, 0.01, 0, 0.02, 0]), 100)
  assert.deepEqual([...p].map((x) => Math.round(x * 1e6) / 1e6), [0, 0, 1, 10, 2, 0])
})

test('la exageración de serie hace que el desplazamiento mayor sea ~5 % del tamaño de la pieza', () => {
  // Pieza de 30 mm de largo; desplazamiento máximo 0,0105 mm → 0,05·30/0,0105 ≈ 142,9 → 140 (dos cifras).
  const pos = new Float32Array([0, 0, 0, 30, 0, 0, 0, 6, 7])
  const u = new Float32Array([0, 0, 0, 0, 0, 0.0105, 0, 0, 0])
  assert.equal(exageracionPorDefecto(pos, u), 140)
  assert.equal(exageracionPorDefecto(pos, new Float32Array(9)), null)
})

const malla = (o: Partial<NonNullable<Simulacion['malla']>> = {}): NonNullable<Simulacion['malla']> => ({
  sistema: 'pieza', n_vertices: 3, n_triangulos: 1,
  vertices: { id: 'a'.repeat(64), bytes: 36 }, triangulos: { id: 'b'.repeat(64), bytes: 12 }, ...o,
})
const sim = (o: Partial<Simulacion> = {}): Simulacion => ({
  id: 's', tipo: 'elementos_finitos', titulo: 'T', pieza: 'p', generado: null, al_dia: true, programas: null,
  supuestos: ['x (supuesto)'], no_cubre: ['y'], comprobacion: null, numeros: null, malla: malla(),
  campos: [
    { id: 'vm', nombre: 'von Mises', unidad: 'MPa', componentes: 1, min: 0, max: 2, tope_escala: 1, datos: { id: 'c'.repeat(64), bytes: 12 } },
    { id: 'u', nombre: 'Desplazamiento', unidad: 'mm', componentes: 3, min: 0, max: 0.1, tope_escala: null, datos: { id: 'd'.repeat(64), bytes: 36 } },
  ],
  imagenes: [], presentacion: null, cargas: [], apoyos: [], ...o,
})

test('armar una simulación: comprueba cada fichero con lo que dice la lista y da los campos listos para pintar', () => {
  const datos = new Map<string, ArrayBuffer>([
    ['a'.repeat(64), f32([0, 0, 0, 10, 0, 0, 0, 10, 0])],
    ['b'.repeat(64), u32([0, 1, 2])],
    ['c'.repeat(64), f32([0, 1, 2])],
    ['d'.repeat(64), f32([0, 0, 0, 0.1, 0, 0, 0, 0, 0.05])],
  ])
  const a = armarSimulacion(sim(), datos)
  assert.equal(a.indices.length, 3)
  assert.equal(a.campos.length, 2)
  assert.deepEqual([...a.campos[1]!.valores].map((x) => Math.round(x * 1e6) / 1e6), [0, 0.1, 0.05])
  assert.ok(a.desplazamientos)
  assert.equal(a.exageracion, Math.round((0.05 * 10) / 0.1))
})

test('armar una simulación: un fichero que no llegó o que no casa con su tamaño no se pinta a medias', () => {
  const datos = new Map<string, ArrayBuffer>([
    ['a'.repeat(64), f32([0, 0, 0, 10, 0, 0, 0, 10, 0])],
    ['b'.repeat(64), u32([0, 1, 5])],
    ['c'.repeat(64), f32([0, 1, 2])],
    ['d'.repeat(64), f32([0, 0, 0, 0, 0, 0, 0, 0, 0])],
  ])
  assert.throws(() => armarSimulacion(sim(), datos), (e: unknown) => e instanceof ErrorSimulacion && /fuera/.test(e.message))
  datos.set('b'.repeat(64), u32([0, 1, 2]))
  datos.delete('c'.repeat(64))
  assert.throws(() => armarSimulacion(sim(), datos), (e: unknown) => e instanceof ErrorSimulacion && /von Mises/.test(e.message))
  assert.throws(() => armarSimulacion(sim({ malla: null }), datos), ErrorSimulacion)
})

// ---------------------------------------------------------------- la lista (§9.3), por la puerta de validar.ts

const H = (c: string) => c.repeat(64)
/** Con la forma de la respuesta del servidor de verdad (campos que faltan en el fichero, `null`; listas vacías, `[]`). */
function respuesta(): Record<string, unknown> {
  return {
    avisos: [{ codigo: 'simulacion_ilegible', ruta: 'simulaciones/rota/simulacion.json', texto: 'No se puede leer como JSON.' }],
    conjunto: 'banco',
    formato: 'talos-ventana-simulaciones/1',
    simulaciones: [
      {
        id: 'tapa_tensiones', tipo: 'elementos_finitos', titulo: 'Tensiones en la tapa', pieza: 'tapa', generado: '2026-12-04T22:26:45+01:00', al_dia: true,
        programas: [{ nombre: 'gmsh', version: '4.15.2', licencia: 'GPL-2.0-or-later' }],
        supuestos: ['10 N hacia arriba (supuesto)'], no_cubre: ['La pieza impresa no es maciza.'],
        comprobacion: { texto: 'Voladizo contra su fórmula', error_pct: 0.2582499205282224 },
        numeros: [{ nombre: 'von Mises máximo', valor: 9.843, unidad: 'MPa', nota: 'en la punta' }, { nombre: 'Celdas', valor: 14900, unidad: '', nota: null }],
        malla: { sistema: 'pieza', unidad: 'mm', n_vertices: 4280, n_triangulos: 8556, vertices: { bytes: 51360, id: H('a') }, triangulos: { bytes: 102672, id: H('b') } },
        campos: [
          { id: 'von_mises', nombre: 'Tensión de von Mises', unidad: 'MPa', componentes: 1, min: 0.00975936558097601, max: 9.843033790588379, tope_escala: 3.5, datos: { bytes: 17120, id: H('c') } },
          { id: 'desplazamiento', nombre: 'Desplazamiento', unidad: 'mm', componentes: 3, min: 0.0, max: 0.010531879961490631, tope_escala: null, datos: { bytes: 51360, id: H('d') } },
        ],
        imagenes: [],
      },
      {
        id: 'aire', tipo: 'fluidos', titulo: 'Aire alrededor de una caja (ejemplo)', pieza: null, generado: null, al_dia: null,
        programas: null, supuestos: [], no_cubre: ['Caja de ejemplo.'], comprobacion: null, numeros: null,
        malla: null, campos: [], imagenes: [{ titulo: 'Velocidad', datos: { bytes: 75282, id: H('e') } }],
      },
    ],
  }
}
const sims = (j: Record<string, unknown>) => j.simulaciones as Record<string, unknown>[]

test('la lista de simulaciones con la forma del servidor pasa entera', () => {
  const r = leerSimulaciones(respuesta(), 'banco')
  assert.deepEqual(r.simulaciones.map((s) => s.id), ['tapa_tensiones', 'aire'])
  assert.deepEqual(r.raras, [])
  assert.equal(r.avisos.length, 1)
  const [a, b] = r.simulaciones
  assert.equal(a!.malla!.sistema, 'pieza')
  assert.equal(a!.campos[0]!.tope_escala, 3.5)
  assert.equal(a!.campos[1]!.componentes, 3)
  assert.deepEqual(a!.comprobacion, { texto: 'Voladizo contra su fórmula', error_pct: 0.2582499205282224 })
  assert.equal(a!.numeros![1]!.nota, null)
  assert.equal(b!.malla, null)
  assert.equal(b!.al_dia, null)
  assert.equal(b!.imagenes[0]!.titulo, 'Velocidad')
})

test('una respuesta que no es la lista, o de otro conjunto, no se entiende entera', () => {
  assert.throws(() => leerSimulaciones([], 'banco'), RespuestaRara)
  assert.throws(() => leerSimulaciones({ ...respuesta(), simulaciones: {} }, 'banco'), (e: unknown) => e instanceof RespuestaRara && e.campo === 'simulaciones')
  assert.throws(() => leerSimulaciones({ ...respuesta(), conjunto: 'otro' }, 'banco'), (e: unknown) => e instanceof RespuestaRara && e.campo === 'conjunto')
})

test('una simulación de la lista que no cumple el contrato se aparta con el campo que falla; las demás salen', () => {
  const casos: [string, (s: Record<string, unknown>) => void][] = [
    ['id', (s) => { s.id = 'Con Mayúsculas' }],
    ['titulo', (s) => { s.titulo = 3 }],
    ['al_dia', (s) => { s.al_dia = 'sí' }],
    ['no_cubre', (s) => { s.no_cubre = [] }],
    ['supuestos', (s) => { s.supuestos = [1] }],
    ['malla.sistema', (s) => { (s.malla as Record<string, unknown>).sistema = 'mundo' }],
    ['malla.sistema', (s) => { s.pieza = null }],
    ['malla.unidad', (s) => { (s.malla as Record<string, unknown>).unidad = 'm' }],
    ['malla.n_vertices', (s) => { (s.malla as Record<string, unknown>).n_vertices = 0 }],
    ['malla.vertices', (s) => { (s.malla as Record<string, unknown>).vertices = { id: H('a'), bytes: 51361 } }],
    ['malla.triangulos', (s) => { (s.malla as Record<string, unknown>).triangulos = { id: 'x', bytes: 102672 } }],
    ['campos[0].datos', (s) => { ((s.campos as Record<string, unknown>[])[0]!).datos = { id: H('c'), bytes: 17124 } }],
    ['campos[0].componentes', (s) => { ((s.campos as Record<string, unknown>[])[0]!).componentes = 2 }],
    ['campos[0].tope_escala', (s) => { ((s.campos as Record<string, unknown>[])[0]!).tope_escala = 0 }],
    ['campos[0].max', (s) => { ((s.campos as Record<string, unknown>[])[0]!).max = -1 }],
    ['campos[1].id', (s) => { ((s.campos as Record<string, unknown>[])[1]!).id = 'von_mises' }],
    ['campos', (s) => { s.malla = null }],
    ['imagenes[0]', (s) => { s.imagenes = [{ titulo: 'x' }] }],
  ]
  for (const [campo, romper] of casos) {
    const j = respuesta()
    romper(sims(j)[0]!)
    const r = leerSimulaciones(j, 'banco')
    assert.deepEqual(r.simulaciones.map((s) => s.id), ['aire'], campo)
    assert.deepEqual(r.raras.map((x) => x.campo), [campo], campo)
    assert.equal(r.raras[0]!.id, campo === 'id' ? null : 'tapa_tensiones')
  }
  const j = respuesta()
  sims(j)[1]!.id = 'tapa_tensiones'
  assert.deepEqual(leerSimulaciones(j, 'banco').raras.map((x) => x.campo), ['id'])
})

test('lo «tal cual» de quien simuló (números, programas, comprobación) raro no rompe la fila: va null o con su tipo', () => {
  const j = respuesta()
  const s = sims(j)[0]!
  s.numeros = [{ nombre: 7, valor: '9,8', unidad: null }, 'no es un objeto']
  s.programas = [{ nombre: 'gmsh' }, 3]
  s.comprobacion = { texto: ['x'], error_pct: 'mucho' }
  const r = leerSimulaciones(j, 'banco').simulaciones[0]!
  assert.deepEqual(r.numeros, [{ nombre: null, valor: '9,8', unidad: null, nota: null }])
  assert.deepEqual(r.programas, [{ nombre: 'gmsh', version: null, licencia: null }])
  assert.deepEqual(r.comprobacion, { texto: null, error_pct: null })
})

test('una imagen tiene que ser un PNG de hasta 16 MiB', () => {
  const firma = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]
  assert.equal(motivoImagenNoValida(new Uint8Array([...firma, 0, 0, 0, 13]).buffer), null)
  assert.match(motivoImagenNoValida(new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 0, 0, 0]).buffer)!, /PNG/)
  assert.match(motivoImagenNoValida(new Uint8Array(3).buffer)!, /PNG/)
  const grande = new Uint8Array(16 * 1024 * 1024 + 1)
  grande.set(firma)
  assert.match(motivoImagenNoValida(grande.buffer)!, /16 MiB/)
})

test('las simulaciones del proyecto sintético pasan enteras por la puerta, con su aviso', async () => {
  const { mkdtempSync, rmSync } = await import('node:fs')
  const { tmpdir } = await import('node:os')
  const path = await import('node:path')
  const { crearProyecto } = await import('../proyecto-sintetico.mjs')
  const lector = await import('../contrato/lector.mjs')
  const tmp = mkdtempSync(path.join(tmpdir(), 'talos-sim-'))
  try {
    const p = crearProyecto(tmp, 'completo')
    const r = leerSimulaciones(await lector.simulacionesDe({ proyecto: p.proyecto, estado: p.estado, ordenes: [] }, 'banco', null), 'banco')
    assert.deepEqual(r.raras, [])
    assert.deepEqual(r.simulaciones.map((s) => `${s.id}:${s.tipo}:${s.pieza}:${s.al_dia}`), [
      'aire_demo:fluidos:null:null', 'tapa_tal_cual:elementos_finitos:tapa:true', 'tapa_tensiones:elementos_finitos:tapa:true',
    ])
    assert.deepEqual(r.avisos.map((a) => a.codigo), ['simulacion_ilegible'])
    assert.equal(r.simulaciones[2]!.presentacion, null)
    assert.equal(r.simulaciones[1]!.presentacion!.deformada!.factor, 300)
    assert.equal(r.simulaciones[1]!.apoyos[0]!.vertices.bytes, r.simulaciones[1]!.malla!.n_vertices)
    const t = r.simulaciones[2]!
    assert.equal(t.campos[0]!.tope_escala, 3.5)
    assert.ok(Math.abs(t.campos[0]!.min - 0.1) < 1e-6 && Math.abs(t.campos[0]!.max - 9.8) < 1e-6)
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
})

// ---------------------------------------------------------------- arreglos de la revisión adversarial de E1p

test('una malla de más de 4 000 000 vértices o triángulos no se acepta (tope de §9.2), aunque sus ficheros casen', () => {
  const casos: [string, (m: Record<string, unknown>, s: Record<string, unknown>) => void][] = [
    ['malla.n_vertices', (m, s) => {
      m.n_vertices = 4_000_001
      m.vertices = { id: H('a'), bytes: 4_000_001 * 12 }
      const campos = s.campos as Record<string, unknown>[]
      campos[0]!.datos = { id: H('c'), bytes: 4_000_001 * 4 }
      campos[1]!.datos = { id: H('d'), bytes: 4_000_001 * 12 }
    }],
    ['malla.n_triangulos', (m) => {
      m.n_triangulos = 4_000_001
      m.triangulos = { id: H('b'), bytes: 4_000_001 * 12 }
    }],
  ]
  for (const [campo, romper] of casos) {
    const j = respuesta()
    const s = sims(j)[0]!
    romper(s.malla as Record<string, unknown>, s)
    const r = leerSimulaciones(j, 'banco')
    assert.deepEqual(r.raras.map((x) => x.campo), [campo], campo)
    assert.deepEqual(r.simulaciones.map((x) => x.id), ['aire'], campo)
  }
  // 4 000 000 justos sí.
  const j = respuesta()
  const m = sims(j)[0]!.malla as Record<string, unknown>
  m.n_triangulos = 4_000_000
  m.triangulos = { id: H('b'), bytes: 4_000_000 * 12 }
  assert.deepEqual(leerSimulaciones(j, 'banco').raras, [])
})

test('la escala se coteja con los datos: lo declarado que no cuadra se dice y manda lo medido (el «máximo real» es el de los datos)', () => {
  const sinTope = escalaCotejada({ min: 0.1, max: 1, tope_escala: null }, { min: 0.1, max: 9.8 })
  assert.equal(sinTope.max, 9.8)
  assert.equal(sinTope.alto, 9.8)
  assert.equal(textoDeEscala(sinTope, 'MPa'), 'de 0,1 a 9,8 MPa')
  assert.deepEqual(sinTope.avisos, ['máximo: declarado 1; en los datos 9,8'])
  const conTope = escalaCotejada({ min: 0.1, max: 1, tope_escala: 0.8 }, { min: 0.1, max: 9.8 })
  assert.equal(textoDeEscala(conTope, 'MPa'), 'tope 0,8 · máximo real 9,8 MPa')
  assert.equal(conTope.alto, 0.8)
  const minimo = escalaCotejada({ min: 5, max: 9.8, tope_escala: null }, { min: 0.1, max: 9.8 })
  assert.equal(minimo.min, 0.1)
  assert.deepEqual(minimo.avisos, ['mínimo: declarado 5; en los datos 0,1'])
  // Lo que solo difiere por guardarse en float32 cuadra y no se dice.
  const garra = escalaCotejada(
    { min: 0.00975936558097601, max: 9.843033790588379, tope_escala: 3.5 },
    { min: Math.fround(0.00975936558097601), max: Math.fround(9.843033790588379) },
  )
  assert.deepEqual(garra.avisos, [])
  assert.equal(textoDeEscala(garra, 'MPa'), 'tope 3,5 · máximo real 9,84 MPa')
  // Un tope que queda por debajo de todos los datos no deja escala: se dice y la escala llega al máximo.
  const bajo = escalaCotejada({ min: 0, max: 3, tope_escala: 0.5 }, { min: 2, max: 3 })
  assert.equal(bajo.tope, null)
  assert.equal(bajo.alto, 3)
  assert.equal(bajo.avisos.length, 2)
  assert.match(bajo.avisos.join(' | '), /tope: declarado 0,5; por debajo de los datos/)
})

test('la deformada solo sale de un campo de 3 componentes con unidad de longitud, pasado a los milímetros de la malla', () => {
  assert.equal(aMilimetros('mm'), 1)
  assert.equal(aMilimetros('m'), 1000)
  assert.equal(aMilimetros('um'), 0.001)
  assert.equal(aMilimetros('µm'), 0.001)
  for (const u of ['m/s', 'MPa', '', 'MM', 'mm ', 'cm']) assert.equal(aMilimetros(u), null, u)
  const datos = () => new Map<string, ArrayBuffer>([
    ['a'.repeat(64), f32([0, 0, 0, 10, 0, 0, 0, 10, 0])],
    ['b'.repeat(64), u32([0, 1, 2])],
    ['c'.repeat(64), f32([0, 1, 2])],
    ['d'.repeat(64), f32([0, 0, 0, 0.1, 0, 0, 0, 0, 0.05])],
  ])
  const base = sim()
  const enMetros = armarSimulacion(sim({ campos: [base.campos[0]!, { ...base.campos[1]!, unidad: 'm' }] }), datos())
  assert.deepEqual([...enMetros.desplazamientos!].map((x) => Math.round(x * 1e6) / 1e6), [0, 0, 0, 100, 0, 0, 0, 0, 50])
  // Lado mayor 10 mm; el desplazamiento mayor, 0,1 m = 100 mm → 5 % es ×0,005.
  assert.equal(enMetros.exageracion, 0.005)
  assert.equal(enMetros.motivoSinDeformada, null)
  const enMicras = armarSimulacion(sim({ campos: [base.campos[0]!, { ...base.campos[1]!, unidad: 'um' }] }), datos())
  assert.ok(Math.abs(enMicras.desplazamientos![3]! - 0.0001) < 1e-9)
  const velocidad = armarSimulacion(sim({ campos: [base.campos[0]!, { ...base.campos[1]!, unidad: 'm/s', nombre: 'Velocidad' }] }), datos())
  assert.equal(velocidad.desplazamientos, null)
  assert.equal(velocidad.exageracion, null)
  assert.match(velocidad.motivoSinDeformada!, /«Velocidad»/)
  assert.match(velocidad.motivoSinDeformada!, /m\/s/)
  // Cada campo trae lo medido en sus datos (para cotejar la escala).
  const a = armarSimulacion(sim(), datos())
  assert.deepEqual(a.campos[0]!.medido, { min: 0, max: 2 })
})

/** Los primeros bytes de un PNG con su cabecera IHDR de `ancho`×`alto` (lo justo para leer su tamaño). */
function cabeceraPng(ancho: number, alto: number): ArrayBuffer {
  const b = new Uint8Array(33)
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52])
  const v = new DataView(b.buffer)
  v.setUint32(16, ancho)
  v.setUint32(20, alto)
  b.set([8, 2, 0, 0, 0], 24)
  return b.buffer
}

test('una imagen demasiado grande en píxeles no se enseña: se dice cuánto mide y hasta cuánto llega la ventana', () => {
  assert.equal(motivoImagenNoValida(cabeceraPng(1600, 900)), null)
  assert.equal(motivoImagenNoValida(cabeceraPng(16384, 4096)), null)
  const grande = motivoImagenNoValida(cabeceraPng(20000, 20000))
  assert.match(grande!, /20\u2009000 × 20\u2009000/)
  assert.match(motivoImagenNoValida(cabeceraPng(16385, 10))!, /16\u2009385 × 10/)
  assert.match(motivoImagenNoValida(cabeceraPng(0, 0))!, /0 × 0/)
})

test('los números de la escala no salen nunca con punto, «e», «NaN» ni «Infinity»: en llano o con «× 10ⁿ»', () => {
  for (let k = -20; k <= 22; k += 0.25) {
    for (const s of [1, -1]) {
      const x = s * 10 ** k * 2.0893
      const t = cifras(x)
      assert.doesNotMatch(t, /[.e]|NaN|Infinity/, `${x} → ${t}`)
    }
  }
  assert.equal(cifras(-2.089296130858194e21), '-2,09 × 10²¹')
  assert.equal(cifras(1.234e-20), '1,23 × 10⁻²⁰')
  assert.equal(cifras(1.5e-15), '1,5 × 10⁻¹⁵')
  assert.equal(cifras(3e15), '3 × 10¹⁵')
  assert.equal(cifras(0.00976), '0,00976')
  assert.equal(cifras(14900), '14900')
  assert.equal(cifras(Number.NaN), 'no es un número')
  for (const m of marcasDeEscala(-1e308, 1e308, 6)) assert.ok(Number.isFinite(m), String(m))
  assert.equal(indiceDeEscala(1e308, -1e308, 1e308), 255)
  assert.equal(indiceDeEscala(0, -1e308, 1e308), 128)
})

// ---------------------------------------------------------------- §9.8: la simulación «tal cual» (presentación, cargas, apoyos)

/** La garra de E0 tal como la pasa el servidor (forma de §9.8; números de la salida de FEM, fuera del repo; ver INFORME-ARREGLOS). */
function talCual(s: Record<string, unknown>): void {
  s.presentacion = {
    campo: 'von_mises', deformada: { campo: 'desplazamiento', factor: 140, contorno_sin_deformar: true },
    vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: false, luces: true,
  }
  s.cargas = [{ tipo: 'fuerza', punto: [97.84372810764768, 0.04453102779550892, 6.089838833561421], vector: [0, 0, 10], unidad: 'N', texto: '10 N hacia arriba en la punta (supuesto)' }]
  s.apoyos = [{ tipo: 'empotrado', vertices: { id: H('f'), bytes: 4280 }, texto: 'raíz empotrada (supuesto)' }]
}

test('§9.8: presentación, cargas y apoyos con la forma del contrato pasan tal cual; sin ellos, null y listas vacías', () => {
  const j = respuesta()
  talCual(sims(j)[0]!)
  const r = leerSimulaciones(j, 'banco')
  assert.deepEqual(r.raras, [])
  const [a, b] = r.simulaciones
  assert.deepEqual(a!.presentacion, {
    campo: 'von_mises', deformada: { campo: 'desplazamiento', factor: 140, contorno_sin_deformar: true },
    vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: false, luces: true,
  })
  assert.deepEqual(a!.cargas, [{ tipo: 'fuerza', punto: [97.84372810764768, 0.04453102779550892, 6.089838833561421], vector: [0, 0, 10], unidad: 'N', texto: '10 N hacia arriba en la punta (supuesto)' }])
  assert.deepEqual(a!.apoyos, [{ tipo: 'empotrado', vertices: { id: H('f'), bytes: 4280 }, texto: 'raíz empotrada (supuesto)' }])
  assert.equal(b!.presentacion, null)
  assert.deepEqual(b!.cargas, [])
  assert.deepEqual(b!.apoyos, [])
  // Lo opcional de la presentación, de serie: sin deformada, sin aristas, con luces; sin «contorno», sin contorno.
  const k = respuesta()
  const s = sims(k)[0]!
  talCual(s)
  s.presentacion = { campo: 'von_mises', vista: { desde: [0, -1, 0], arriba: [0, 0, 1] } }
  assert.deepEqual(leerSimulaciones(k, 'banco').simulaciones[0]!.presentacion, {
    campo: 'von_mises', deformada: null, vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: false, luces: true,
  })
  s.presentacion = { campo: 'von_mises', vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, deformada: { campo: 'desplazamiento', factor: 1e6 } }
  assert.deepEqual(leerSimulaciones(k, 'banco').simulaciones[0]!.presentacion!.deformada, { campo: 'desplazamiento', factor: 1e6, contorno_sin_deformar: false })
})

test('§9.8: una presentación, carga o apoyo que no cumple sus reglas aparta la simulación entera con su campo (nunca media presentación)', () => {
  type S = Record<string, unknown>
  const pr = (s: S) => s.presentacion as S
  const casos: [string, (s: S) => void][] = [
    ['presentacion', (s) => { s.presentacion = 3 }],
    ['presentacion.campo', (s) => { pr(s).campo = 'no_existe' }],
    ['presentacion.vista', (s) => { delete pr(s).vista }],
    ['presentacion.vista.desde', (s) => { (pr(s).vista as S).desde = [0, 0, 0] }],
    ['presentacion.vista.desde', (s) => { (pr(s).vista as S).desde = ['0', -1, 0] }],
    ['presentacion.vista.arriba', (s) => { (pr(s).vista as S).arriba = [0, 0] }],
    ['presentacion.vista.arriba', (s) => { (pr(s).vista as S).arriba = [0, -2, 0] }],
    ['presentacion.deformada.campo', (s) => { (pr(s).deformada as S).campo = 'von_mises' }],
    ['presentacion.deformada.campo', (s) => { ((s.campos as S[])[1]!).unidad = 'm/s' }],
    ['presentacion.deformada.factor', (s) => { (pr(s).deformada as S).factor = 0 }],
    ['presentacion.deformada.factor', (s) => { (pr(s).deformada as S).factor = 1e6 + 1 }],
    ['presentacion.deformada.factor', (s) => { (pr(s).deformada as S).factor = '140' }],
    ['presentacion.deformada.contorno_sin_deformar', (s) => { (pr(s).deformada as S).contorno_sin_deformar = 'sí' }],
    ['presentacion.aristas', (s) => { pr(s).aristas = 1 }],
    ['presentacion.luces', (s) => { pr(s).luces = 'no' }],
    ['cargas', (s) => { s.cargas = {} }],
    ['cargas', (s) => { s.cargas = Array.from({ length: 65 }, () => (s.cargas as S[])[0]) }],
    ['cargas[0].tipo', (s) => { (s.cargas as S[])[0]!.tipo = 'par' }],
    ['cargas[0].punto', (s) => { (s.cargas as S[])[0]!.punto = [1, 2] }],
    ['cargas[0].vector', (s) => { (s.cargas as S[])[0]!.vector = [0, 0, 0] }],
    ['cargas[0].unidad', (s) => { (s.cargas as S[])[0]!.unidad = 10 }],
    ['cargas[0].texto', (s) => { (s.cargas as S[])[0]!.texto = 'x'.repeat(201) }],
    ['apoyos', (s) => { s.apoyos = Array.from({ length: 17 }, () => (s.apoyos as S[])[0]) }],
    ['apoyos[0].tipo', (s) => { (s.apoyos as S[])[0]!.tipo = 7 }],
    ['apoyos[0].vertices', (s) => { (s.apoyos as S[])[0]!.vertices = { id: H('f'), bytes: 4281 } }],
    ['apoyos[0].texto', (s) => { (s.apoyos as S[])[0]!.texto = 'x'.repeat(201) }],
  ]
  for (const [campo, romper] of casos) {
    const j = respuesta()
    const s = sims(j)[0]!
    talCual(s)
    romper(s)
    const r = leerSimulaciones(j, 'banco')
    assert.deepEqual(r.raras.map((x) => x.campo), [campo], campo)
    assert.deepEqual(r.simulaciones.map((x) => x.id), ['aire'], campo)
  }
  // 64 cargas y 16 apoyos justos, sí; 200 caracteres, sí.
  const j = respuesta()
  const s = sims(j)[0]!
  talCual(s)
  s.cargas = Array.from({ length: 64 }, () => ({ ...(s.cargas as S[])[0], texto: 'x'.repeat(200) }))
  s.apoyos = Array.from({ length: 16 }, () => (s.apoyos as S[])[0])
  assert.deepEqual(leerSimulaciones(j, 'banco').raras, [])
  // Cargas o apoyos sin malla no se pueden poner en ningún sitio.
  const k = respuesta()
  const aire = sims(k)[1]!
  aire.cargas = [{ tipo: 'fuerza', punto: [0, 0, 0], vector: [0, 0, 1], unidad: 'N', texto: 'x' }]
  assert.deepEqual(leerSimulaciones(k, 'banco').raras.map((x) => x.campo), ['cargas'])
})

test('§9.8: armar trae la máscara de cada apoyo (0 o 1 por vértice) y la deformada del campo que dice la presentación', () => {
  const datos = new Map<string, ArrayBuffer>([
    ['a'.repeat(64), f32([0, 0, 0, 10, 0, 0, 0, 10, 0])],
    ['b'.repeat(64), u32([0, 1, 2])],
    ['c'.repeat(64), f32([0, 1, 2])],
    ['d'.repeat(64), f32([0, 0, 0, 0.1, 0, 0, 0, 0, 0.05])],
    ['e'.repeat(64), new Uint8Array([1, 0, 1]).buffer],
    ['f'.repeat(64), f32([0, 0, 0, 0, 0, 0.2, 0, 0, 0])],
  ])
  const base = sim()
  const s = sim({
    apoyos: [{ tipo: 'empotrado', vertices: { id: 'e'.repeat(64), bytes: 3 }, texto: 'x' }],
    campos: [...base.campos, { id: 'u2', nombre: 'Otro desplazamiento', unidad: 'mm', componentes: 3, min: 0, max: 0.2, tope_escala: null, datos: { id: 'f'.repeat(64), bytes: 36 } }],
    presentacion: { campo: 'vm', deformada: { campo: 'u2', factor: 3, contorno_sin_deformar: true }, vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: false, luces: true },
  })
  const a = armarSimulacion(s, datos)
  assert.deepEqual([...a.apoyos[0]!], [1, 0, 1])
  assert.deepEqual([...a.desplazamientos!].map((x) => Math.round(x * 1e6) / 1e6), [0, 0, 0, 0, 0, 0.2, 0, 0, 0])
  datos.set('e'.repeat(64), new Uint8Array([1, 2, 0]).buffer)
  assert.throws(() => armarSimulacion(s, datos), (e: unknown) => e instanceof ErrorSimulacion && /0 o 1/.test(e.message))
  datos.delete('e'.repeat(64))
  assert.throws(() => armarSimulacion(s, datos), (e: unknown) => e instanceof ErrorSimulacion && /apoyo/.test(e.message))
})

test('§9.8: la flecha de una carga: largo 0,3 del lado mayor (4,5 mm en la garra de E0), acaba a 1/9 de su largo antes del punto', () => {
  // La garra de E0: lado mayor 14,87 mm; render.py pinta pv.Arrow(start = punta − 5·f̂, scale = 4,5).
  const f = flechaDeCarga([97.84, 0.04, 6.09], [0, 0, 10], 14.870316)
  assert.ok(Math.abs(f.largo - 4.461) < 0.001, String(f.largo))
  assert.deepEqual(f.direccion, [0, 0, 1])
  assert.ok(Math.abs(f.punta[2] - (6.09 - f.largo / 9)) < 1e-9)
  assert.ok(Math.abs(f.cola[2] - (6.09 - f.largo / 9 - f.largo)) < 1e-9)
  assert.equal(f.punta[0], 97.84)
  assert.equal(textoDeCarga({ tipo: 'fuerza', punto: [0, 0, 0], vector: [0, 0, 10], unidad: 'N', texto: '' }), '10 N')
  assert.equal(textoDeCarga({ tipo: 'fuerza', punto: [0, 0, 0], vector: [3, 4, 0], unidad: 'N', texto: '' }), '5 N')
  assert.equal(textoDeCarga({ tipo: 'fuerza', punto: [0, 0, 0], vector: [0, 0.25, 0], unidad: '', texto: '' }), '0,25')
})
