import test from 'node:test'
import assert from 'node:assert/strict'
import type { Falta, ReciboResumen } from '../../src/api/tipos.ts'
import { agrupar, anteriores, elegirPrincipal, entraLaPieza, instante, pruebasDelConjunto, pruebasDeUnaPieza, recuento } from '../../src/dominio/pruebas.ts'
import { estadoDeFila } from '../../src/dominio/veredictos.ts'

let n = 0
function recibo(p: Partial<ReciboResumen> & Pick<ReciboResumen, 'orden' | 'sobre'>): ReciboResumen {
  n++
  return {
    id: String(n).padStart(64, '0'),
    ruta: `recibos/r${n}.json`,
    version_orden: '0.1.0',
    version_hoy: '0.1.0',
    veredicto: 'pasa',
    codigo: 'c',
    mensaje: 'm',
    completo: true,
    generado: '2026-12-01T10:00:00+01:00',
    segundos: 1,
    // Forma real: todo resultado trae sus entradas, y el «al día» del resultado es el de todas ellas.
    entradas: [{ papel: 'conjunto', ruta: 'banco.json', sha256_hoy: 'h', al_dia: p.al_dia ?? true }],
    al_dia: true,
    cotejo: 'publicado',
    no_cubre: [],
    ...p,
  }
}

const solidoBloque = { papel: 'solido', ruta: 'piezas/bloque.stl', sha256_hoy: 'x', al_dia: true }
const solidoTapa = { papel: 'solido', ruta: 'piezas/tapa.step', sha256_hoy: 'y', al_dia: true }

const encajaConLasDos = recibo({ orden: 'encaja', sobre: { tipo: 'conjunto' }, entradas: [solidoBloque, solidoTapa] })
const simulaSoloTapa = recibo({ orden: 'simula', sobre: { tipo: 'conjunto' }, entradas: [solidoTapa] })
const medirBloqueViejo = recibo({ orden: 'medir', sobre: { tipo: 'pieza', pieza: 'bloque' }, al_dia: false, generado: '2026-12-02T10:00:00+01:00' })
const medirBloque = recibo({ orden: 'medir', sobre: { tipo: 'pieza', pieza: 'bloque' } })
const imprimeTapa = recibo({ orden: 'se_imprime', sobre: { tipo: 'pieza', pieza: 'tapa' }, entradas: [{ ...solidoTapa, papel: 'pieza' }] })
const lista = [imprimeTapa, medirBloqueViejo, medirBloque, encajaConLasDos, simulaSoloTapa]
const faltan: Falta[] = [
  { orden: 'aguanta', sobre: { tipo: 'conjunto' } },
  { orden: 'se_imprime', sobre: { tipo: 'pieza', pieza: 'bloque' } },
  { orden: 'medir', sobre: { tipo: 'pieza', pieza: 'tapa' } },
]

test('agrupa por prueba y por sobre qué, y pone delante el que está al día aunque haya uno más nuevo caducado', () => {
  const g = agrupar(lista)
  const medir = g.find((x) => x.orden === 'medir')!
  assert.equal(medir.principal, medirBloque)
  assert.deepEqual(medir.mas, [medirBloqueViejo])
  assert.equal(g.length, 4)
})

test('si ninguno está al día, va delante el caducado más reciente, y no se esconde ninguno', () => {
  const a = recibo({ orden: 'medir', sobre: { tipo: 'pieza', pieza: 'p' }, al_dia: false, generado: '2026-11-30T10:00:00+01:00' })
  const b = recibo({ orden: 'medir', sobre: { tipo: 'pieza', pieza: 'p' }, al_dia: false, generado: '2026-12-01T10:00:00+01:00' })
  const [g] = agrupar([a, b])
  assert.equal(g!.principal, b)
  assert.deepEqual(g!.mas, [a])
  assert.equal(estadoDeFila(g!.principal).tono, 'gris')
})

test('H-4: un «pasa» más nuevo sin contrastar no va delante de un «falla» publicado y al día', () => {
  const viejoFalla = recibo({ orden: 'simula', sobre: { tipo: 'conjunto' }, veredicto: 'falla', cotejo: 'publicado', generado: '2026-12-01T10:00:00+01:00' })
  const nuevoPasa = recibo({ orden: 'simula', sobre: { tipo: 'conjunto' }, veredicto: 'pasa', cotejo: 'sin_trabajo', generado: '2026-12-02T10:00:00+01:00' })
  const [g] = agrupar([nuevoPasa, viejoFalla])
  assert.equal(g!.principal, viejoFalla)
  assert.equal(g!.masNuevoSinContrastar, nuevoPasa)
  const e = estadoDeFila(g!.principal)
  assert.equal(e.palabra, 'falla')
  assert.equal(e.tono, 'falla')
  assert.equal(recuento([g!]).get('falla'), 1)
  assert.equal(recuento([g!]).get('bien'), undefined)
})

// N-7 (casos F, G, H y J de la sonda s20): dos resultados publicados y al día que no dicen lo mismo.
test('N-7: un «falla» publicado y al día no queda tapado por un «pasa» publicado más nuevo: la fila no es verde y lo dice', () => {
  const s = { orden: 'simula', sobre: { tipo: 'conjunto' } } as const
  const falla10 = recibo({ ...s, veredicto: 'falla', generado: '2026-12-01T10:00:00+01:00' })
  const pasa11 = recibo({ ...s, veredicto: 'pasa', generado: '2026-12-01T11:00:00+01:00' })
  const falla12SinContrastar = recibo({ ...s, veredicto: 'falla', cotejo: 'sin_trabajo', generado: '2026-12-01T12:00:00+01:00' })
  for (const orden of [[falla10, pasa11, falla12SinContrastar], [falla12SinContrastar, pasa11, falla10]]) {
    const [g] = agrupar(orden)
    assert.deepEqual(new Set(g!.noCoinciden), new Set([falla10, pasa11]))
    const e = estadoDeFila(g!.principal, false, { noCoinciden: g!.noCoinciden.length })
    assert.notEqual(e.tono, 'bien')
    assert.equal(recuento([g!]).get('bien'), undefined)
  }
})

test('N-7: con la misma fecha, o sin fecha, da igual el orden del servidor: nunca verde si no coinciden', () => {
  const s = { orden: 'aguanta', sobre: { tipo: 'conjunto' } } as const
  for (const generado of ['2026-12-01T10:00:00+01:00', null]) {
    const a = recibo({ ...s, veredicto: 'falla', generado })
    const b = recibo({ ...s, veredicto: 'pasa', generado })
    for (const lista2 of [[a, b], [b, a]]) {
      const [g] = agrupar(lista2)
      assert.equal(g!.noCoinciden.length, 2, String(generado))
      assert.notEqual(estadoDeFila(g!.principal, false, { noCoinciden: g!.noCoinciden.length }).tono, 'bien')
      assert.equal(recuento([g!]).get('bien'), undefined)
    }
  }
  // J: un «falla» publicado sin fecha (cuenta como el más antiguo) y un «pasa» publicado con fecha.
  const j1 = recibo({ ...s, veredicto: 'falla', generado: null })
  const j2 = recibo({ ...s, veredicto: 'pasa', generado: '2026-12-02T10:00:00+01:00' })
  const [g] = agrupar([j1, j2])
  assert.equal(g!.principal, j2)
  assert.equal(g!.noCoinciden.length, 2)
  assert.equal(recuento([g!]).get('bien'), undefined)
})

test('N-7: si todos los publicados y al día del grupo pasan, sí es verde (y uno caducado o sin contrastar no cuenta)', () => {
  const s = { orden: 'encaja', sobre: { tipo: 'conjunto' } } as const
  const a = recibo({ ...s, generado: '2026-12-01T10:00:00+01:00' })
  const b = recibo({ ...s, generado: '2026-12-01T11:00:00+01:00' })
  const caducadoFalla = recibo({ ...s, veredicto: 'falla', al_dia: false, generado: '2026-12-01T09:00:00+01:00' })
  const [g] = agrupar([a, b, caducadoFalla])
  assert.deepEqual(g!.noCoinciden, [])
  assert.equal(recuento([g!]).get('bien'), 1)
})

test('N-8: lo que falta no repite un grupo que ya tiene fila, ni sale dos veces', () => {
  const tapaCaducado = recibo({ orden: 'se_imprime', sobre: { tipo: 'pieza', pieza: 'tapa' }, al_dia: false })
  const f: Falta[] = [
    { orden: 'se_imprime', sobre: { tipo: 'pieza', pieza: 'tapa' } },
    { orden: 'aguanta', sobre: { tipo: 'conjunto' } },
    { orden: 'aguanta', sobre: { tipo: 'conjunto' } },
    { orden: 'medir', sobre: { tipo: 'pieza', pieza: 'tapa' } },
  ]
  const p = pruebasDelConjunto([tapaCaducado], f)
  assert.deepEqual(p.faltanConjunto.map((x) => x.orden), ['aguanta'])
  assert.deepEqual(p.faltanPiezas.map((x) => x.orden), ['medir'])
  const q = pruebasDeUnaPieza([tapaCaducado], f, 'tapa', 'piezas/tapa.step')
  assert.deepEqual(q.faltanPieza.map((x) => x.orden), ['medir'])
  assert.deepEqual(q.faltanConjunto.map((x) => x.orden), ['aguanta'])
})

test('generado nulo o ilegible cuenta como el más antiguo', () => {
  assert.equal(instante(null), -Infinity)
  assert.equal(instante('ayer'), -Infinity)
  assert.equal(instante('2026-13-45T99:99:99Z'), -Infinity)
  const sinFecha = recibo({ orden: 'medir', sobre: { tipo: 'conjunto' }, generado: null })
  const conFecha = recibo({ orden: 'medir', sobre: { tipo: 'conjunto' }, generado: '2020-01-01T00:00:00Z' })
  assert.equal(elegirPrincipal([sinFecha, conFecha]).principal, conFecha)
})

test('los anteriores de una sección van juntos, del más reciente al más antiguo', () => {
  const r = (pieza: string, dia: number) => recibo({ orden: 'medir', sobre: { tipo: 'pieza', pieza }, al_dia: dia === 9, generado: `2026-11-0${dia}T10:00:00Z` })
  const todos = [r('a', 9), r('a', 1), r('a', 3), r('b', 9), r('b', 2)]
  const grupos = agrupar(todos)
  assert.equal(grupos.length, 2)
  assert.deepEqual(anteriores(grupos).map((x) => x.generado!.slice(0, 10)), ['2026-11-03', '2026-11-02', '2026-11-01'])
})

test('el conjunto enseña sus pruebas y las de cada pieza por separado, con lo que falta', () => {
  const p = pruebasDelConjunto(lista, faltan)
  assert.deepEqual(p.conjunto.map((g) => g.orden), ['encaja', 'simula'])
  assert.deepEqual(p.piezas.map((g) => g.orden), ['se_imprime', 'medir'])
  assert.deepEqual(p.faltanConjunto.map((f) => f.orden), ['aguanta'])
  assert.equal(p.faltanPiezas.length, 2)
})

test('una pieza enseña las suyas y las del conjunto en las que entra su sólido', () => {
  const p = pruebasDeUnaPieza(lista, faltan, 'bloque', 'piezas/bloque.stl')
  assert.deepEqual(p.dePieza.map((g) => g.orden), ['medir'])
  assert.deepEqual(p.delConjunto.map((g) => g.principal), [encajaConLasDos])
  assert.deepEqual(p.conjuntoSinElla.map((g) => g.principal), [simulaSoloTapa])
  assert.deepEqual(p.faltanPieza.map((f) => f.orden), ['se_imprime'])
  assert.deepEqual(p.faltanConjunto.map((f) => f.orden), ['aguanta'])
})

test('la otra pieza no hereda pruebas que no son suyas', () => {
  const p = pruebasDeUnaPieza(lista, faltan, 'tapa', 'piezas/tapa.step')
  assert.deepEqual(p.dePieza.map((g) => g.orden), ['se_imprime'])
  assert.deepEqual(p.delConjunto.map((g) => g.orden), ['encaja', 'simula'])
  assert.deepEqual(p.faltanPieza.map((f) => f.orden), ['medir'])
})

test('una entrada con el mismo nombre pero otro papel no cuenta como el sólido de la pieza', () => {
  const r = recibo({ orden: 'encaja', sobre: { tipo: 'conjunto' }, entradas: [{ ...solidoBloque, papel: 'ficha' }] })
  assert.equal(entraLaPieza(r, 'piezas/bloque.stl'), false)
  assert.equal(entraLaPieza(encajaConLasDos, 'piezas/bloque.stl'), true)
})

// ------------------------------------------------------------------ tabla: todas las parejas de resultados
// Para cada combinación de dos resultados de la misma prueba sobre lo mismo (veredicto × al día × cotejo × orden de
// fechas × orden en que llegan) se comprueba la regla del encargo §B con un oráculo escrito aparte (por niveles).

const VEREDICTOS = ['pasa', 'falla', 'a_mirar', 'no_evaluable'] as const
const COTEJOS = ['publicado', 'distinto', 'sin_trabajo', 'sin_estado'] as const
const FECHAS = ['2026-12-01T10:00:00+01:00', '2026-12-02T10:00:00+01:00', null] as const

/** El oráculo: nivel (al día y publicado > al día > caducado), luego fecha, luego el que llegó antes. */
function oraculo(a: ReciboResumen, b: ReciboResumen, primeroA: boolean): ReciboResumen {
  const t = (r: ReciboResumen) => (r.generado === null ? -1 : Date.parse(r.generado))
  const nivel = (r: ReciboResumen) => (r.al_dia && r.cotejo === 'publicado' ? 2 : r.al_dia ? 1 : 0)
  if (nivel(a) !== nivel(b)) return nivel(a) > nivel(b) ? a : b
  if (t(a) !== t(b)) return t(a) > t(b) ? a : b
  return primeroA ? a : b
}

test('tabla de parejas: el principal, el verde, el aviso de «más nuevo sin contrastar» y el recuento', () => {
  let casos = 0
  for (const va of VEREDICTOS) for (const vb of VEREDICTOS)
    for (const da of [true, false]) for (const db of [true, false])
      for (const ca of COTEJOS) for (const cb of COTEJOS)
        for (const fa of FECHAS) for (const fb of FECHAS) for (const primeroA of [true, false]) {
          if (fa === fb && fa !== null) continue
          const a = recibo({ orden: 'simula', sobre: { tipo: 'conjunto' }, veredicto: va, al_dia: da, cotejo: ca, generado: fa })
          const b = recibo({ orden: 'simula', sobre: { tipo: 'conjunto' }, veredicto: vb, al_dia: db, cotejo: cb, generado: fb })
          const [g, ...resto] = agrupar(primeroA ? [a, b] : [b, a])
          assert.equal(resto.length, 0)
          const quien = JSON.stringify({ va, da, ca, fa, vb, db, cb, fb, primeroA })
          const esperado = oraculo(a, b, primeroA)
          const otro = esperado === a ? b : a
          assert.equal(g!.principal, esperado, `principal ${quien}`)
          assert.deepEqual(g!.mas, [otro], `los demás ${quien}`)
          // Nunca uno sin contrastar delante de uno publicado y al día.
          if (otro.al_dia && otro.cotejo === 'publicado') assert.ok(g!.principal.al_dia && g!.principal.cotejo === 'publicado', `sin contrastar delante ${quien}`)
          // «Hay un resultado más nuevo sin contrastar»: solo si el principal está publicado y al día y el otro es al día, sin publicar y más nuevo.
          const ms = (r: ReciboResumen) => (r.generado === null ? -Infinity : Date.parse(r.generado))
          const masNuevo = esperado.al_dia && esperado.cotejo === 'publicado' && otro.al_dia && otro.cotejo !== 'publicado' && ms(otro) > ms(esperado)
          assert.equal(g!.masNuevoSinContrastar, masNuevo ? otro : null, `más nuevo ${quien}`)
          // Verde solo con las cuatro condiciones, y si el otro también es publicado y al día, que diga lo mismo (N-7).
          const e = estadoDeFila(g!.principal, false, { noCoinciden: g!.noCoinciden.length })
          const ambosPublicados = a.al_dia && a.cotejo === 'publicado' && b.al_dia && b.cotejo === 'publicado'
          assert.equal(g!.noCoinciden.length, ambosPublicados && a.veredicto !== b.veredicto ? 2 : 0, `no coinciden ${quien}`)
          const verde = esperado.veredicto === 'pasa' && esperado.al_dia && esperado.cotejo === 'publicado' && esperado.completo === true && g!.noCoinciden.length === 0
          assert.equal(e.tono === 'bien', verde, `verde ${quien}`)
          assert.equal(e.palabra === 'bien', verde, `palabra ${quien}`)
          // Lo caducado es gris; un falla al día es rojo; un a mirar al día, ámbar.
          if (!esperado.al_dia) assert.equal(e.tono, 'gris', `caducado ${quien}`)
          else if (esperado.veredicto === 'falla') assert.equal(e.tono, 'falla', `falla ${quien}`)
          else if (esperado.veredicto === 'a_mirar') assert.equal(e.tono, 'mirar', `a mirar ${quien}`)
          // El recuento cuenta el principal con la misma regla que la fila.
          const r = recuento([g!])
          assert.equal([...r.values()].reduce((s, x) => s + x, 0), 1)
          const cat = !esperado.al_dia ? 'caducada' : verde ? 'bien' : esperado.veredicto === 'pasa' ? 'sin confirmar' : e.palabra
          assert.equal(r.get(cat), 1, `recuento ${quien}: ${JSON.stringify([...r])}`)
          casos++
        }
  assert.ok(casos > 3000, `solo ${casos} casos`)
})
