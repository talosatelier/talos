// La puerta de entrada (src/api/validar.ts): lo que llega del servicio se comprueba y se normaliza una vez. Casos de
// la sonda s04 de la revisión (H-1, H-2, H-12) y respuestas reales del proyecto sintético (forma del contrato).
import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { esRaro, leerConjunto, leerProyecto, leerRecibo, leerReciboResumen, leerRecibos, leerSalud, RespuestaRara } from '../../src/api/validar.ts'
import { motivoColocacionNoValida } from '../../src/dominio/colocacion.ts'
import { construirDibujable } from '../../src/visor/entrada.ts'
import { estadoDeFila } from '../../src/dominio/veredictos.ts'
import { leerStlBinario } from '../../src/dominio/stl.ts'
import { stlBinario, trianguloscaja } from '../herramientas/stl.mjs'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import * as lector from '../contrato/lector.mjs'

const AQUI = path.dirname(fileURLToPath(import.meta.url))
const CONTRATOS = path.resolve(AQUI, '../../../contratos')
const tmp = mkdtempSync(path.join(tmpdir(), 'talos-validar-'))
test.after(() => rmSync(tmp, { recursive: true, force: true }))
const p = crearProyecto(path.join(tmp, 'a'), 'completo')
const cfg = { proyecto: p.proyecto, estado: p.estado, ordenes: lector.ordenesDeclaradas(path.join(CONTRATOS, 'ordenes')) }
const copia = <T>(x: T): T => structuredClone(x)

const real = {
  salud: lector.salud(cfg, '9.9.9'),
  proyecto: await lector.proyecto(cfg),
  conjunto: await lector.conjunto(cfg, 'banco', new Map()),
  recibos: await lector.recibosDe(cfg, 'banco', new Set()),
}
const unRecibo = await lector.recibo(cfg, real.recibos.recibos[0].id)

test('las respuestas reales del proyecto sintético pasan enteras, sin nada «raro»', () => {
  const s = leerSalud(real.salud)
  assert.equal(s.version, '9.9.9')
  const pr = leerProyecto(real.proyecto)
  assert.deepEqual(pr.conjuntos.map((c) => c.id), ['banco', 'sin_piezas'])
  assert.deepEqual(pr.raros, [])
  const c = leerConjunto(real.conjunto)
  assert.deepEqual(c.raros, [])
  assert.deepEqual(c.conjunto.raros, [])
  assert.equal(c.conjunto.piezas.every((x) => x.colocacion !== null), true)
  assert.ok(c.fichas instanceof Map)
  const r = leerRecibos(real.recibos)
  assert.equal(r.raros.length, 0)
  assert.equal(r.recibos.length, real.recibos.recibos.length)
  const e = leerRecibo(unRecibo)
  assert.deepEqual(e.raros, [])
  assert.ok(e.umbrales === null || Array.isArray(e.umbrales))
})

test('H-2: generado, no_cubre, veredicto, orden, mensaje y completo nulos se quedan en null, sin romper', () => {
  const j = copia(real.recibos)
  Object.assign(j.recibos[0], { generado: null, no_cubre: null, veredicto: null, orden: null, mensaje: null, completo: null })
  const r = leerRecibos(j)
  assert.equal(r.raros.length, 0)
  const x = r.recibos[0]!
  assert.deepEqual([x.generado, x.no_cubre, x.veredicto, x.orden, x.mensaje, x.completo], [null, null, null, null, null, null])
})

test('H-2: valores de otro tipo se quedan en null o «desconocido» (nunca verde por accidente)', () => {
  const j = copia(real.recibos)
  Object.assign(j.recibos[0], { generado: 7, no_cubre: 'nada', veredicto: ['pasa'], cotejo: 1, completo: 'sí', segundos: 'mucho' })
  const x = leerRecibos(j).recibos[0]!
  assert.equal(x.generado, null)
  assert.equal(x.no_cubre, null)
  assert.equal(x.veredicto, null)
  assert.equal(x.cotejo, 'desconocido')
  assert.equal(x.completo, null)
  assert.equal(x.segundos, null)
})

// N-4: desde el JSON tal como llega, cambiando UN campo cada vez de un «pasa» que sí es verde. Cualquier otro tipo
// o ausencia lo saca de verde (o lo aparta como «respuesta que no se entiende»).
test('N-4: verde solo con completo true, al día de verdad, publicado y pasa; cada campo, de uno en uno', () => {
  const crudo = real.recibos.recibos.find((r: Record<string, unknown>) => {
    const x = leerReciboResumen(r, 0)
    return !esRaro(x) && estadoDeFila(x).tono === 'bien'
  })
  assert.ok(crudo, 'el proyecto sintético trae un «pasa» verde')
  const verde = (cambia: (r: Record<string, unknown>) => void): boolean => {
    const r = copia(crudo)
    cambia(r)
    const x = leerReciboResumen(r, 0)
    return !esRaro(x) && estadoDeFila(x).tono === 'bien'
  }
  assert.equal(verde(() => {}), true)
  const casos: [string, (r: Record<string, unknown>) => void][] = [
    ['completo "false"', (r) => { r.completo = 'false' }],
    ['completo "true"', (r) => { r.completo = 'true' }],
    ['completo 0', (r) => { r.completo = 0 }],
    ['completo 1', (r) => { r.completo = 1 }],
    ['completo null', (r) => { r.completo = null }],
    ['completo ausente', (r) => { delete r.completo }],
    ['completo false', (r) => { r.completo = false }],
    ['al_dia "true"', (r) => { r.al_dia = 'true' }],
    ['al_dia ausente', (r) => { delete r.al_dia }],
    ['al_dia false', (r) => { r.al_dia = false }],
    ['al_dia true con todas sus entradas caducadas', (r) => { for (const e of r.entradas as Record<string, unknown>[]) e.al_dia = false }],
    ['al_dia true con una entrada caducada', (r) => { (r.entradas as Record<string, unknown>[])[0]!.al_dia = false }],
    ['al_dia true sin entradas', (r) => { r.entradas = [] }],
    ['entradas ausentes', (r) => { delete r.entradas }],
    ['cotejo "Publicado"', (r) => { r.cotejo = 'Publicado' }],
    ['cotejo null', (r) => { r.cotejo = null }],
    ['cotejo ausente', (r) => { delete r.cotejo }],
    ['cotejo distinto', (r) => { r.cotejo = 'distinto' }],
    ['veredicto "PASA"', (r) => { r.veredicto = 'PASA' }],
    ['veredicto ["pasa"]', (r) => { r.veredicto = ['pasa'] }],
    ['veredicto null', (r) => { r.veredicto = null }],
    ['veredicto ausente', (r) => { delete r.veredicto }],
    ['versión de hoy distinta', (r) => { r.version_hoy = '99.0.0' }],
    ['versión de hoy desconocida', (r) => { r.version_hoy = null }],
    ['versión del resultado ausente', (r) => { delete r.version_orden }],
  ]
  for (const [nombre, cambia] of casos) assert.equal(verde(cambia), false, nombre)
})

test('las cargas del conjunto: cada una con su id y lo que pesa; lo que no se entiende no se inventa', () => {
  const j = copia(real.conjunto)
  assert.deepEqual(leerConjunto(j).conjunto.cargas, [], 'sin ellas, ninguna')
  j.conjunto.cargas = [{ id: 'pie', masa_g: 100, en: 'tapa', posicion_mm: [0, 0, 5] }, { id: 'pie', masa_g: 0.5 }, { id: 'mal', masa_g: '3' }, { masa_g: -1 }, 7]
  const c = leerConjunto(j).conjunto
  assert.deepEqual(c.cargas, [{ id: 'pie', masa_g: 100 }, { id: 'pie', masa_g: 0.5 }, { id: 'mal', masa_g: null }, { id: null, masa_g: null }, { id: null, masa_g: null }])
  assert.ok(c.raros.includes('cargas[4] no es un objeto'))
  j.conjunto.cargas = { pie: 100 }
  assert.deepEqual([leerConjunto(j).conjunto.cargas, leerConjunto(j).conjunto.raros], [[], ['cargas no es una lista']])
})

test('N-5: listas del conjunto que no son listas se dicen (no se cuentan como 0) y van a «raros»', () => {
  const j = copia(real.conjunto)
  j.conjunto.componentes = { motor: j.conjunto.componentes[0] }
  j.conjunto.uniones = 4
  j.conjunto.gravedad = ['0', '0', '-1']
  const c = leerConjunto(j)
  assert.deepEqual(c.conjunto.listasRaras, ['componentes', 'uniones'])
  assert.ok(c.conjunto.raros.includes('componentes no es una lista'))
  assert.ok(c.conjunto.raros.includes('uniones no es una lista'))
  assert.ok(c.conjunto.raros.some((x) => x.startsWith('gravedad')))
  assert.deepEqual(leerConjunto(real.conjunto).conjunto.listasRaras, [])
})

test('una fila sin lo esencial (id, ruta, sobre, al_dia, entradas) se aparta con el campo que falla, y las demás siguen', () => {
  const j = copia(real.recibos)
  const total = j.recibos.length
  j.recibos[0].id = 'no-es-una-huella'
  delete j.recibos[1].sobre
  j.recibos[2].al_dia = 'sí'
  j.recibos.push(null, 'texto', { id: 'f'.repeat(64) })
  const r = leerRecibos(j)
  assert.deepEqual(r.raros.map((x) => x.campo), ['id', 'sobre', 'al_dia', `recibos[${total}]`, `recibos[${total + 1}]`, 'ruta'])
  assert.equal(r.recibos.length, total - 3)
  assert.ok(esRaro(leerReciboResumen(42, 0)))
})

test('una respuesta sin la lista principal es «rara» y dice qué campo falla', () => {
  assert.throws(() => leerRecibos({ formato: 'x' }), (e: unknown) => e instanceof RespuestaRara && e.campo === 'recibos')
  assert.throws(() => leerProyecto([]), (e: unknown) => e instanceof RespuestaRara && e.campo === 'proyecto')
  assert.throws(() => leerConjunto({ id: 'banco', conjunto: {}, piezas: 'no' }), (e: unknown) => e instanceof RespuestaRara && e.campo === 'piezas')
  assert.throws(() => leerRecibo({ id: 'f'.repeat(64) }), (e: unknown) => e instanceof RespuestaRara && e.campo === 'recibo')
})

test('H-2: proyecto sin avisos; H-12: conjunto con nombre null se queda en null (la página enseña el id)', () => {
  const j = copia(real.proyecto)
  delete j.avisos
  j.conjuntos[0].nombre = null
  j.conjuntos.push({ id: '../fuera' }, { id: '__proto__', nombre: 'x' }, { id: 'banco' })
  const pr = leerProyecto(j)
  assert.deepEqual(pr.avisos, [])
  assert.equal(pr.conjuntos[0]!.nombre, null)
  assert.deepEqual(pr.conjuntos.map((c) => c.id), ['banco', 'sin_piezas', '__proto__'])
  assert.equal(pr.raros.length, 2)
})

test('H-2: recibo entero sin umbrales, con umbrales raros o sin herramientas no rompe', () => {
  const j = copia(unRecibo)
  delete j.recibo.umbrales
  delete j.recibo.herramientas
  const e = leerRecibo(j)
  assert.equal(e.umbrales, null)
  assert.equal(e.herramientas, null)
  const k = copia(unRecibo)
  k.recibo.umbrales = { a: 3, b: { valor: [1, 2], unidad: 'mm', origen: 'regla', detalle_origen: 'x' } }
  const f = leerRecibo(k)
  assert.deepEqual(f.umbrales!.map((u) => u.clave), ['a', 'b'])
  assert.deepEqual(f.raros, ['umbrales.a'])
})

test('H-1: colocaciones con eje cero, giro sin grados, grados en texto o NaN no se dibujan; el resto sí', () => {
  const malos: [unknown, RegExp][] = [
    [{ posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 0], grados: 90 } }, /eje del giro es nulo/],
    [{ posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 1] } }, /faltan los «grados»/],
    [{ posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 1], grados: '90' } }, /no son un número/],
    [{ posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 1], grados: null } }, /no son un número/],
    [{ posicion_mm: [0, 0, 'a'] }, /posicion_mm/],
    [{ posicion_mm: [0, 0, 0], giro: { eje: [0, 1], grados: 3 } }, /eje del giro no es/],
    [null, /no es un objeto/],
  ]
  for (const [c, re] of malos) assert.match(motivoColocacionNoValida(c) ?? '(válida)', re, JSON.stringify(c))
  assert.equal(motivoColocacionNoValida({ posicion_mm: [1, 2, 3], giro: { eje: [0, 0, 2], grados: -45 } }), null)
  assert.equal(motivoColocacionNoValida({ posicion_mm: [1, 2, 3] }), null)

  const j = copia(real.conjunto)
  const base = j.conjunto.piezas.find((x: { id: string }) => x.id === 'base')
  base.colocacion = { posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 1] } }
  j.conjunto.componentes[0].colocacion.giro.grados = '90'
  delete j.conjunto.uniones[0].une
  const c = leerConjunto(j)
  assert.equal(c.conjunto.piezas.find((x) => x.id === 'base')!.colocacion, null)
  const d = construirDibujable(c, new Map(), new Map())
  // Sin mallas leídas, base y tapa salen «sin dibujar» por la malla; el comprado, por su colocación.
  const motivos = new Map(d.sinDibujo.map((s) => [s.nombre, s.motivo]))
  assert.match(motivos.get(j.conjunto.componentes[0].id)!, /Colocación no válida/)
  // La unión sin `une` se dibuja igual (une: «no dice qué une»), y los demás tornillos también.
  assert.equal(d.entrada.tornillos.length, 4)
  assert.match(d.lista.find((x) => x.id === j.conjunto.uniones[0].id)!.detalle, /no dice qué une/)
})

test('N-6: una colocación con números extremos (matriz no finita o fuera de escala) se lista como tal y lo demás se dibuja', () => {
  // Grados finitos pero tan grandes que el giro sale NaN: la puerta no puede dejarlos pasar.
  assert.match(motivoColocacionNoValida({ posicion_mm: [0, 0, 0], giro: { eje: [0, 0, 1], grados: 1e308 } }) ?? '(válida)', /giro no se puede calcular/)
  assert.match(motivoColocacionNoValida({ posicion_mm: [0, 0, 0], giro: { eje: [Number.MAX_VALUE, Number.MAX_VALUE, 0], grados: 30 } }) ?? '(válida)', /giro no se puede calcular/)
  for (const pos of [[1e7, 0, 0], [1e39, 0, 0], [0, -1e308, 0]]) {
    const j = copia(real.conjunto)
    j.conjunto.piezas.find((x: { id: string }) => x.id === 'tapa').colocacion = { posicion_mm: pos }
    j.conjunto.componentes[0].colocacion = { posicion_mm: pos }
    j.conjunto.uniones[0].posicion_mm = pos
    const c = leerConjunto(j)
    const mallas = new Map(c.piezas.filter((p) => p.malla.disponible).map((p) => [(p.malla as { id: string }).id, leerStlBinario(stlBinario(trianguloscaja([0, 0, 0], [10, 10, 10])))]))
    const d = construirDibujable(c, mallas, new Map())
    const motivos = new Map(d.sinDibujo.map((s) => [s.nombre, s.motivo]))
    assert.match(motivos.get('tapa') ?? '(dibujada)', /fuera de escala/, JSON.stringify(pos))
    assert.match(motivos.get(j.conjunto.componentes[0].id) ?? '(dibujado)', /fuera de escala/, JSON.stringify(pos))
    assert.match(motivos.get(j.conjunto.uniones[0].id) ?? '(dibujado)', /fuera de escala/, JSON.stringify(pos))
    assert.ok(d.entrada.piezas.some((p) => p.id === 'base'), 'la base se sigue dibujando')
    assert.equal(d.entrada.tornillos.length, 3)
  }
  // Una malla cuyas coordenadas ya están fuera de escala, aunque su colocación sea buena.
  const c = leerConjunto(real.conjunto)
  const lejos = leerStlBinario(stlBinario(trianguloscaja([0, 0, 0], [5e6, 1, 1])))
  const d = construirDibujable(c, new Map(c.piezas.filter((p) => p.malla.disponible).map((p) => [(p.malla as { id: string }).id, lejos])), new Map())
  assert.ok(d.sinDibujo.some((s) => s.tipo === 'pieza' && /fuera de escala/.test(s.motivo)))
})

test('ids repetidos, nulos o de otro tipo no se dibujan dos veces ni rompen el visor', () => {
  const j = copia(real.conjunto)
  j.conjunto.uniones[1].id = j.conjunto.uniones[0].id
  j.conjunto.componentes[0].id = 7
  const c = leerConjunto(j)
  const d = construirDibujable(c, new Map(), new Map())
  const ids = [...d.entrada.componentes.map((x) => x.id), ...d.entrada.tornillos.map((x) => x.id)]
  assert.equal(new Set(ids).size, ids.length)
  assert.ok(d.sinDibujo.some((s) => /repetido/.test(s.motivo)))
  assert.ok(d.sinDibujo.some((s) => /identificador/.test(s.motivo) && s.tipo === 'componente'))
})

test('malla con id que no es una huella o sin «disponible» se dice como respuesta que no se entiende', () => {
  const j = copia(real.conjunto)
  j.piezas[0].malla = { disponible: true, id: '../../etc/passwd' }
  j.piezas[1].malla = { motivo: 'x' }
  const c = leerConjunto(j)
  assert.equal(c.piezas[0]!.malla.disponible, false)
  assert.match((c.piezas[0]!.malla as { texto: string }).texto, /malla\.id/)
  assert.match((c.piezas[1]!.malla as { texto: string }).texto, /malla\.disponible/)
})

test('fichas: un Map (claves de fuera como __proto__ no se mezclan con el prototipo)', () => {
  const j = copia(real.conjunto)
  j.fichas = JSON.parse('{"__proto__": {"ficha": {"nombre": "x"}}, "constructor": 3}')
  const c = leerConjunto(j)
  assert.equal(c.fichas.size, 2)
  assert.ok('ficha' in c.fichas.get('__proto__')!)
  assert.ok('error' in c.fichas.get('constructor')!)
})
