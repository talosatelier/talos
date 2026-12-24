import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import {
  duracionLlana,
  estadoDeFila,
  fechaCorta,
  nombreDePapel,
  nombreDePrueba,
  numeroLlano,
  palabraDeVeredicto,
  textoDeCotejo,
  textoVersionAnterior,
} from '../../src/dominio/veredictos.ts'

test('cada veredicto del contrato tiene su palabra llana', () => {
  assert.equal(palabraDeVeredicto('passes'), 'bien')
  assert.equal(palabraDeVeredicto('to_review'), 'a mirar')
  assert.equal(palabraDeVeredicto('fails'), 'falla')
  assert.equal(palabraDeVeredicto('not_evaluable'), 'no se pudo evaluar')
  assert.equal(palabraDeVeredicto('rejected'), 'rechazada')
})

test('in English, the receipts and the app call the verdict `to_review` by the same name', () => {
  const declared = (command: string) => JSON.parse(readFileSync(new URL(`../../../contracts/commands/${command}.json`, import.meta.url), 'utf8'))
  ponerIdioma('en')
  try {
    const name = palabraDeVeredicto('to_review')
    assert.ok(declared('holds').description.includes(`“${name}” at best`), name)
    for (const [command, code] of [['fits', 'fits_with_items_to_review'], ['holds', 'holds_unverified'], ['prints', 'ready_with_items_to_review']] as const) {
      const { sentence: frase } = declared(command).codes.find((c: { code: string }) => c.code === code)
      assert.ok(frase.includes(name), `${command}: ${frase}`)
    }
  } finally {
    ponerIdioma('es')
  }
})

// Con la forma real: todo resultado trae sus entradas, y «al día» es que todas lo están.
const entradaAlDia = { papel: 'conjunto', ruta: 'banco.json', sha256_hoy: 'a'.repeat(64), al_dia: true }
const base = { veredicto: 'passes', al_dia: true, completo: true, version_orden: '1.0.0', version_hoy: '1.0.0', cotejo: 'published', entradas: [entradaAlDia] }

test('un veredicto desconocido se dice tal cual, sin hacerlo pasar por bueno', () => {
  assert.equal(palabraDeVeredicto('ok'), 'veredicto desconocido «ok»')
  assert.equal(estadoDeFila({ ...base, veredicto: 'ok' }).tono, 'gris')
  assert.equal(palabraDeVeredicto(null), 'sin veredicto')
})

test('H-2: claves que heredaría un objeto literal (__proto__, constructor…) no rompen ni se toman por palabras', () => {
  for (const k of ['__proto__', 'constructor', 'toString', 'hasOwnProperty', 'valueOf']) {
    assert.equal(palabraDeVeredicto(k), `veredicto desconocido «${k}»`)
    assert.equal(typeof nombreDePrueba(k), 'string')
    assert.equal(nombreDePapel(k), k)
    assert.equal(textoDeCotejo(k), `cotejo desconocido «${k}»`)
  }
  assert.equal(nombreDePrueba('__proto__'), 'Proto')
  assert.equal(nombreDePrueba(null), 'Prueba sin nombre')
})

test('un resultado con una entrada cambiada es caducado: ni verde ni «bien»', () => {
  const e = estadoDeFila({ ...base, al_dia: false, entradas: [{ ...entradaAlDia, al_dia: false }], version_orden: '0.2.0', version_hoy: '0.2.0' })
  assert.equal(e.caducado, true)
  assert.equal(e.versionAnterior, false)
  assert.equal(e.palabra, 'sin confirmar')
  assert.equal(e.tono, 'gris')
  assert.equal(e.categoria, 'caducada')
})

test('«bien» en verde solo con pasa, completo, al día y publicado; y nunca con datos de antes de perder la conexión', () => {
  assert.equal(estadoDeFila(base).tono, 'bien')
  assert.equal(estadoDeFila(base).palabra, 'bien')
  assert.equal(estadoDeFila({ ...base, completo: false }).tono, 'mirar')
  assert.equal(estadoDeFila({ ...base, completo: false }).incompleta, true)
  // N-4: sin `completo` (o de otro tipo) no se sabe si se miró todo: no es verde.
  assert.equal(estadoDeFila({ ...base, completo: null }).tono, 'mirar')
  assert.equal(estadoDeFila({ ...base, completo: null }).palabra, 'sin confirmar')
  for (const c of ['different', 'no_job', 'no_state_folder', 'desconocido']) {
    const e = estadoDeFila({ ...base, cotejo: c })
    assert.equal(e.tono, 'mirar', c)
    assert.equal(e.palabra, 'sin confirmar', c)
  }
  const viejo = estadoDeFila(base, true)
  assert.equal(viejo.tono, 'mirar')
  assert.equal(viejo.palabra, 'sin confirmar')
  assert.equal(viejo.viejo, true)
})

test('H-3 del recuento: un falla al día es rojo, uno caducado es gris', () => {
  assert.equal(estadoDeFila({ ...base, veredicto: 'fails' }).tono, 'falla')
  assert.equal(estadoDeFila({ ...base, veredicto: 'fails', cotejo: 'no_job' }).tono, 'falla')
  assert.equal(estadoDeFila({ ...base, veredicto: 'fails', al_dia: false }).tono, 'gris')
  assert.equal(estadoDeFila({ ...base, veredicto: 'to_review' }).tono, 'mirar')
  assert.equal(estadoDeFila({ ...base, veredicto: 'to_review', al_dia: false }).tono, 'gris')
})

test('si solo cambió la versión de la prueba no es caducado: es versión anterior', () => {
  const e = estadoDeFila({ ...base, veredicto: 'to_review', version_orden: '0.4.0', version_hoy: '0.5.0' })
  assert.equal(e.caducado, false)
  assert.equal(e.versionAnterior, true)
  assert.equal(textoVersionAnterior(), 'hecho con una versión anterior de la prueba')
})

test('si no se sabe la versión de hoy no se dice que sea anterior (pero tampoco es verde: no se puede confirmar)', () => {
  const e = estadoDeFila({ ...base, version_orden: '0.4.0', version_hoy: null })
  assert.equal(e.versionAnterior, false)
  assert.equal(e.versionDesconocida, true)
  assert.equal(e.tono, 'mirar')
  assert.equal(e.palabra, 'sin confirmar')
})

test('«bien» de una versión anterior de la prueba no va en verde: «sin confirmar», con su nota', () => {
  const e = estadoDeFila({ ...base, version_orden: '0.4.0', version_hoy: '0.5.0' })
  assert.equal(e.versionAnterior, true)
  assert.equal(e.tono, 'mirar')
  assert.equal(e.palabra, 'sin confirmar')
  assert.equal(e.categoria, 'sin confirmar')
  // Un «falla» de una versión anterior sigue siendo un falla (no se suaviza).
  assert.equal(estadoDeFila({ ...base, veredicto: 'fails', version_orden: '0.4.0', version_hoy: '0.5.0' }).tono, 'falla')
  // Sin la versión con que se hizo, tampoco.
  assert.equal(estadoDeFila({ ...base, version_orden: null }).tono, 'mirar')
})

test('N-4: «al día» que sus entradas contradicen (o sin entradas) no es «bien»: «sin confirmar», y lo dice', () => {
  for (const entradas of [[], [{ ...entradaAlDia, al_dia: false }], [entradaAlDia, { ...entradaAlDia, ruta: 'otra.step', al_dia: false }]]) {
    const e = estadoDeFila({ ...base, entradas })
    assert.equal(e.tono, 'mirar', JSON.stringify(entradas))
    assert.equal(e.palabra, 'sin confirmar')
    assert.equal(e.contradicho, true)
    assert.equal(e.caducado, false)
  }
  assert.equal(estadoDeFila(base).contradicho, false)
})

test('N-7: si en el grupo hay resultados al día y publicados que no coinciden, la fila no es verde', () => {
  const e = estadoDeFila(base, false, { noCoinciden: 2 })
  assert.equal(e.tono, 'mirar')
  assert.equal(e.palabra, 'sin confirmar')
  assert.equal(e.noCoinciden, 2)
  assert.equal(estadoDeFila(base, false, { noCoinciden: 0 }).tono, 'bien')
})

test('el cotejo que no es publicado se dice; el publicado no añade nada', () => {
  assert.equal(textoDeCotejo('published'), null)
  assert.equal(textoDeCotejo('no_job'), 'sin contrastar con el original')
  assert.equal(textoDeCotejo('no_state_folder'), 'sin contrastar con el original')
  assert.equal(textoDeCotejo('different'), 'no coincide con el original')
  assert.equal(textoDeCotejo('raro'), 'cotejo desconocido «raro»')
})

test('las pruebas tienen nombre llano, y una nueva sale sin guiones', () => {
  assert.equal(nombreDePrueba('prints'), 'Se imprime')
  assert.equal(nombreDePrueba('measure'), 'Medidas y masa')
  assert.equal(nombreDePrueba('fits'), 'Encaja y se monta')
  assert.equal(nombreDePrueba('simulate'), 'Se sostiene')
  assert.equal(nombreDePrueba('holds'), 'Aguanta')
  assert.equal(nombreDePrueba('von_mises'), 'Von mises')
})

test('fechas, números y duraciones en llano', () => {
  assert.equal(fechaCorta('2026-12-01T21:08:47.838+01:00'), '1-12-2026 21:08')
  assert.equal(fechaCorta(null), 'sin fecha')
  assert.equal(fechaCorta('ayer'), 'ayer')
  assert.equal(numeroLlano(128.237), '128,237')
  assert.equal(numeroLlano(2.0), '2')
  assert.equal(numeroLlano(-0.0001), '0')
  assert.equal(duracionLlana(2.212), '2,2 s')
  assert.equal(duracionLlana(128.237), '2 min 8 s')
  // Nunca «60 s»: se redondea antes de partir en minutos.
  assert.equal(duracionLlana(59.97), '1 min 0 s')
  assert.equal(duracionLlana(59.94), '59,9 s')
  assert.equal(duracionLlana(119.6), '2 min 0 s')
  assert.equal(duracionLlana(3599.7), '60 min 0 s')
})
