import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { avanceDePasos, desplazamientos, ErrorDespiece, motivoSinDespiece, type PasoMontaje } from '../../src/dominio/despiece.ts'
import { cilindroDeTornillo, formasDeFicha, leerDesignacion } from '../../src/dominio/formas.ts'
import { Cliente } from '../../src/api/cliente.ts'
import { LectorSse } from '../../src/api/sse.ts'

const montaje: PasoMontaje[] = [
  { step: 'motor_dentro', moves: ['motor'], direction: [1, 0, 0], travel_mm: 40 },
  { step: 'tapa_encima', moves: ['tapa'], direction: [0, 0, -2], travel_mm: 10 },
  { step: 'tornillos', moves: ['t1', 't2'], direction: [0, 0, -1], travel_mm: 15 },
]

function cerca(a: number[] | undefined, b: number[]): void {
  assert.ok(a, 'falta el desplazamiento')
  a.forEach((x, i) => assert.ok(Math.abs(x - b[i]!) < 1e-9, `${JSON.stringify(a)} ≠ ${JSON.stringify(b)}`))
}

test('con el deslizador a 0 no se mueve nada', () => {
  assert.equal(desplazamientos(montaje, 0).size, 0)
})

test('a 1 cada paso ha deshecho su recorrido entero, al revés de como se monta', () => {
  const d = desplazamientos(montaje, 1)
  cerca(d.get('motor'), [-40, 0, 0])
  cerca(d.get('tapa'), [0, 0, 10])
  cerca(d.get('t1'), [0, 0, 15])
  cerca(d.get('t2'), [0, 0, 15])
})

test('el último paso del montaje es el primero que se deshace', () => {
  assert.deepEqual(avanceDePasos(3, 1 / 3), [0, 0, 1])
  const d = desplazamientos(montaje, 0.5)
  assert.equal(d.has('motor'), false)
  cerca(d.get('t1'), [0, 0, 15])
  cerca(d.get('tapa'), [0, 0, 5])
})

test('la dirección se normaliza: el recorrido son milímetros, no múltiplos del vector', () => {
  cerca(desplazamientos(montaje, 1).get('tapa'), [0, 0, 10])
})

test('un cuerpo que no está en ningún paso no se mueve', () => {
  assert.equal(desplazamientos(montaje, 1).has('base'), false)
})

test('sin montaje no hay despiece y se dice por qué', () => {
  assert.match(motivoSinDespiece(undefined)!, /no declara cómo se monta/)
  assert.match(motivoSinDespiece([])!, /ningún paso/)
  assert.match(motivoSinDespiece([{ step: 'x', moves: ['a'], direction: [0, 0, 0], travel_mm: 3 }])!, /«x»/)
  assert.throws(() => desplazamientos([], 0.5), (e: unknown) => e instanceof ErrorDespiece)
  assert.equal(motivoSinDespiece(montaje), null)
})

test('un paso con recorrido cero, negativo, infinito o con ids que no son texto no se despieza (M5 de la revisión)', () => {
  for (const recorrido_mm of [0, -5, Infinity, Number.NaN]) {
    assert.match(motivoSinDespiece([{ step: 'malo', moves: ['a'], direction: [0, 0, 1], travel_mm: recorrido_mm }]) ?? '(se despieza)', /«malo»/, String(recorrido_mm))
  }
  assert.match(motivoSinDespiece([{ step: 'ids', moves: [3], direction: [0, 0, 1], travel_mm: 2 }]) ?? '(se despieza)', /«ids»/)
  assert.throws(() => desplazamientos([{ step: 'malo', moves: ['a'], direction: [0, 0, 1], travel_mm: -5 }], 1), ErrorDespiece)
})

test('un deslizador fuera de rango o no numérico se queda en sus extremos', () => {
  assert.deepEqual(avanceDePasos(2, -3), [0, 0])
  assert.deepEqual(avanceDePasos(2, 7), [1, 1])
  assert.deepEqual(avanceDePasos(2, NaN), [0, 0])
})

test('la designación de un tornillo da diámetro y largo', () => {
  assert.deepEqual(leerDesignacion('M2x6'), { diametro: 2, largo: 6 })
  assert.deepEqual(leerDesignacion('M2.5x8'), { diametro: 2.5, largo: 8 })
  assert.deepEqual(leerDesignacion('m3 x 10'), { diametro: 3, largo: 10 })
  assert.deepEqual(leerDesignacion('M2,5×8'), { diametro: 2.5, largo: 8 })
  assert.equal(leerDesignacion('DIN 912'), null)
  assert.equal(leerDesignacion('M0x6'), null)
  assert.equal(leerDesignacion(undefined), null)
})

test('el cilindro del tornillo sale del punto bajo la cabeza hacia la punta', () => {
  const r = cilindroDeTornillo({ posicion_mm: [1, 2, 3], eje: [0, 0, -5], tornillo: { designacion: 'M2x6' } })
  assert.ok('primitiva' in r)
  assert.deepEqual(r.primitiva, { tipo: 'cilindro', parte: 'tornillo', base: [1, 2, 3], eje: [0, 0, -1], radio: 1, largo: 6 })
  const malo = cilindroDeTornillo({ posicion_mm: [1, 2, 3], eje: [0, 0, 1], tornillo: { designacion: 'tornillo' } })
  assert.ok('motivo' in malo)
})

test('las formas de una ficha se leen y lo que no cuadra se dice', () => {
  const f = formasDeFicha({
    shapes: [
      { type: 'box', component_part: 'body', min: [-10, -24.5, -19.5], max: [10, 9.5, 3.5] },
      { type: 'cylinder', component_part: 'output', center: [0, 0, 3.5], axis: [0, 0, 2], radius: 8, length: 3 },
      { type: 'box', component_part: 'body', min: [0, 0, 0], max: [0, 1, 1] },
    ],
  })
  assert.equal(f.primitivas.length, 2)
  assert.deepEqual(f.primitivas[1], { tipo: 'cilindro', parte: 'output', base: [0, 0, 3.5], eje: [0, 0, 1], radio: 8, largo: 3 })
  assert.equal(f.descartadas.length, 1)
  assert.match(formasDeFicha({}).descartadas[0]!, /no trae formas/)
})

test('el lector de eventos junta líneas data, respeta event y sigue entre trozos', () => {
  const l = new LectorSse()
  assert.deepEqual(l.meter('event: change\ndata: {"paths":'), [])
  assert.deepEqual(l.meter('["a.json"]}\n\n'), [{ evento: 'change', datos: '{"paths":["a.json"]}' }])
  assert.deepEqual(l.meter(': comentario\r\nevent: latido\r\ndata: {}\r\n\r\n'), [{ evento: 'latido', datos: '{}' }])
  assert.deepEqual(l.meter('data: uno\ndata: dos\n\n'), [{ evento: 'message', datos: 'uno\ndos' }])
})

test('un CRLF partido entre dos trozos no crea una línea en blanco de más', () => {
  const l = new LectorSse()
  assert.deepEqual(l.meter('event: change\r'), [])
  assert.deepEqual(l.meter('\ndata: {}\r'), [])
  assert.deepEqual(l.meter('\n\r\n'), [{ evento: 'change', datos: '{}' }])
})

test('un evento sin datos no se emite', () => {
  const l = new LectorSse()
  assert.deepEqual(l.meter('event: change\n\n'), [])
})

test('the event of a change, as the contract of the service writes it, gives the client its paths', async () => {
  const contract = readFileSync(new URL('../../../contracts/app/README.md', import.meta.url), 'utf8')
  const data = /^- `event: change` · `(data: \{.*?\})`/m.exec(contract)?.[1]
  assert.ok(data, 'the contract no longer writes the event like that')
  const real = globalThis.fetch
  globalThis.fetch = async () => new Response(`event: change\n${data}\n\n`)
  try {
    const seen: string[][] = []
    await new Cliente({ url: 'http://127.0.0.1:1', clave: 'k', version: '1' }).eventos(() => undefined, (paths) => seen.push(paths), new AbortController().signal)
    assert.deepEqual(seen, [['parts/muslo.step', 'receipts/pata_colgando/fits.json']])
  } finally {
    globalThis.fetch = real
  }
})
