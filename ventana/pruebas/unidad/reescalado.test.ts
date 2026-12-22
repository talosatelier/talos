// Cambiar la fuerza de una simulación ya hecha (F1), sin pantalla: qué simulación se deja reescalar (la clave
// `presentacion.reescalar_carga`, pasada tal cual por la puerta de la lista) y por qué no; k = F′/F; el paso del
// deslizador; lo que se escribe en la casilla; y los textos que lo dicen. Fixture: la garra de E0 con la forma de la
// lista del servicio de verdad (registros de F1: `lista_con_clave.json`), con los textos largos recortados.
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  avisoDeReescalado, escalaReescalada, factorDeCarga, fuerzaDelDeslizador, fuerzaEscrita, leerReescalado, lineaDelCalculoOriginal, marcaDeReescalado,
  pasoDeFuerza, reescaladoEnLaEscala, textoDeFuerza, textoDeRango, textoNoCubreReescalado, type Reescalable,
} from '../../src/dominio/reescalado.ts'
import { escalaDeCampo, indicesDeColor, indiceDeEscala, textoDeCarga, textoDeEscala } from '../../src/dominio/simulacion.ts'
import { leerSimulaciones } from '../../src/api/validar.ts'
import type { Simulacion } from '../../src/api/tipos.ts'

type J = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
const H = (c: string) => c.repeat(64)

/** La lista de «pie_garras» como la sirve talos-ventana con la clave añadida (números de verdad; textos recortados). */
function lista(): J {
  return {
    avisos: [], conjunto: 'pie_garras', formato: 'talos-ventana-simulaciones/1',
    simulaciones: [{
      id: 'garra_central_tensiones', tipo: 'elementos_finitos', titulo: 'Tensiones en la garra central', pieza: 'garra_central',
      generado: '2026-12-04T22:26:45+01:00', al_dia: true,
      programas: [{ nombre: 'gmsh', version: '4.15.2', licencia: 'GPL-2.0-or-later' }],
      supuestos: ['Fuerza: 10 N hacia +z ([0.0, 0.0, 10.0] N) (supuesto)'],
      no_cubre: ['Elasticidad lineal: sin contacto, sin pandeo.'],
      comprobacion: { texto: 'Voladizo contra su fórmula', error_pct: 0.2582499205282224 },
      numeros: [{ nombre: 'von Mises máximo', valor: 9.843, unidad: 'MPa', nota: 'en la punta' }],
      malla: { sistema: 'pieza', unidad: 'mm', n_vertices: 4280, n_triangulos: 8556, vertices: { bytes: 51360, id: H('a') }, triangulos: { bytes: 102672, id: H('b') } },
      campos: [
        { id: 'von_mises', nombre: 'Tensión de von Mises', unidad: 'MPa', componentes: 1, min: 0.00975936558097601, max: 9.843033790588379, tope_escala: 3.5, datos: { bytes: 17120, id: H('c') } },
        { id: 'desplazamiento', nombre: 'Desplazamiento', unidad: 'mm', componentes: 3, min: 0.0, max: 0.010531879961490631, tope_escala: null, datos: { bytes: 51360, id: H('d') } },
      ],
      imagenes: [],
      presentacion: {
        campo: 'von_mises', deformada: { campo: 'desplazamiento', factor: 140, contorno_sin_deformar: true },
        vista: { desde: [0, -1, 0], arriba: [0, 0, 1] }, aristas: false, luces: true,
        reescalar_carga: { lineal: true, min: 1, max: 50 },
      },
      cargas: [{ tipo: 'fuerza', punto: [97.84372810764768, 0.04453102779550892, 6.089838833561421], vector: [0.0, 0.0, 10.0], unidad: 'N', texto: '10 N hacia arriba en la punta (supuesto)' }],
      apoyos: [{ tipo: 'empotrado', texto: 'raíz empotrada (supuesto)', vertices: { bytes: 4280, id: H('e') } }],
    }],
  }
}
const sim = (j: J) => j.simulaciones[0] as J
/** La simulación tras la puerta de la lista (validar.ts), como la usa la página. */
function porLaPuerta(j: J): Simulacion {
  const r = leerSimulaciones(j, 'pie_garras')
  assert.deepEqual(r.raras, [])
  return r.simulaciones[0]!
}
const GARRA: Reescalable = { fuerza: 10, unidad: 'N', min: 1, max: 50 }

test('la clave pasa tal cual por la puerta de la lista y la garra se deja reescalar de 1 a 50 N desde 10 N', () => {
  const s = porLaPuerta(lista())
  assert.deepEqual(s.presentacion!.reescalar_carga, { lineal: true, min: 1, max: 50 })
  assert.deepEqual(leerReescalado(s), { reescalable: GARRA, motivo: null })
  // Lo demás de la presentación, como siempre.
  assert.equal(s.presentacion!.deformada!.factor, 140)
})

test('sin la clave (o con null) no hay reescalado ni motivo: todo como hoy, y la presentación sale sin ella', () => {
  const j = lista()
  delete sim(j).presentacion.reescalar_carga
  const s = porLaPuerta(j)
  assert.equal('reescalar_carga' in s.presentacion!, false)
  assert.deepEqual(leerReescalado(s), { reescalable: null, motivo: null })
  sim(j).presentacion.reescalar_carga = null
  assert.deepEqual(leerReescalado(porLaPuerta(j)), { reescalable: null, motivo: null })
  // Sin presentación tampoco.
  const k = lista()
  delete sim(k).presentacion
  assert.deepEqual(leerReescalado(porLaPuerta(k)), { reescalable: null, motivo: null })
})

test('una clave mal formada no aparta la simulación: sale entera, sin reescalado y con el motivo en llano', () => {
  const casos: [string, (s: J) => void, RegExp][] = [
    ['min > max', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 60, max: 50 } }, /«min» \(60\) no es menor que «max» \(50\)/],
    ['min = max', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 10, max: 10 } }, /no es menor que «max»/],
    ['negativos', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: -50, max: -1 } }, /«min» tiene que ser mayor que 0/],
    ['min 0', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 0, max: 50 } }, /«min» tiene que ser mayor que 0/],
    ['lineal: false', (s) => { s.presentacion.reescalar_carga = { lineal: false, min: 1, max: 50 } }, /«lineal» no es true/],
    ['sin lineal', (s) => { s.presentacion.reescalar_carga = { min: 1, max: 50 } }, /«lineal» no es true/],
    ['texto', (s) => { s.presentacion.reescalar_carga = 'de 1 a 50 N' }, /«reescalar_carga» no es un objeto/],
    ['lista', (s) => { s.presentacion.reescalar_carga = [1, 50] }, /«reescalar_carga» no es un objeto/],
    ['min en texto', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: '1', max: 50 } }, /«min» no es un número/],
    ['1e999', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 1, max: Infinity } }, /«max» no es un número finito/],
    ['NaN', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: Number.NaN, max: 50 } }, /«min» no es un número finito/],
    ['falta max', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 1 } }, /falta «max»/],
    ['dos cargas', (s) => { s.cargas = [s.cargas[0], { ...s.cargas[0], punto: [90, 0, 6] }] }, /tiene 2 cargas: solo se reescala con una/],
    ['ninguna carga', (s) => { s.cargas = [] }, /no tiene ninguna carga/],
    ['fuerza simulada fuera', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 20, max: 50 } }, /la fuerza simulada \(10 N\) no está entre «min» y «max» \(de 20 a 50 N\)/],
    ['k de más de un millón', (s) => { s.presentacion.reescalar_carga = { lineal: true, min: 1, max: 1e8 } }, /más de un millón/],
  ]
  for (const [nombre, romper, motivo] of casos) {
    const j = lista()
    romper(sim(j))
    const s = porLaPuerta(j)
    assert.equal(s.id, 'garra_central_tensiones', nombre)
    const r = leerReescalado(s)
    assert.equal(r.reescalable, null, nombre)
    assert.match(r.motivo ?? '', motivo, `${nombre}: ${r.motivo}`)
  }
})

test('una carga que no es una fuerza no se reescala (la puerta de la lista ya aparta la simulación entera)', () => {
  const j = lista()
  sim(j).cargas[0].tipo = 'par'
  assert.deepEqual(leerSimulaciones(j, 'pie_garras').raras.map((x) => x.campo), ['cargas[0].tipo'])
  // Si llegara (otra puerta), el motivo.
  const s = porLaPuerta(lista())
  const otra = { ...s, cargas: [{ ...s.cargas[0]!, tipo: 'par' as 'fuerza' }] }
  assert.deepEqual(leerReescalado(otra), { reescalable: null, motivo: 'la carga es «par», no una fuerza' })
})

test('k = F′/F, exactamente 1 a la fuerza con que se simuló', () => {
  assert.equal(factorDeCarga(10, GARRA), 1)
  assert.equal(factorDeCarga(20, GARRA), 2)
  assert.equal(factorDeCarga(25, GARRA), 2.5)
  assert.equal(factorDeCarga(1, GARRA), 0.1)
  // Con una fuerza simulada que no es redonda (módulo de [3, 4, 0] y algo), también 1 justo.
  const r = { ...GARRA, fuerza: Math.hypot(3.3, 4.4, 0) }
  assert.equal(factorDeCarga(r.fuerza, r), 1)
})

test('el deslizador va de décima en décima de 1 a 50 N (paso: la potencia de 10 por debajo de 1/100 del rango) y no se queda pegado en 10', () => {
  assert.equal(pasoDeFuerza(GARRA), 0.1)
  assert.equal(pasoDeFuerza({ ...GARRA, min: 100, max: 5000 }), 10)
  assert.equal(pasoDeFuerza({ ...GARRA, min: 0.01, max: 0.5 }), 0.001)
  assert.equal(fuerzaDelDeslizador(20.04, GARRA), 20)
  assert.equal(fuerzaDelDeslizador(23.66, GARRA), 23.7)
  // Una flecha del teclado con paso «any» mueve 1/100 del rango (0,49): de 10 sale de 10, y vuelve.
  assert.equal(fuerzaDelDeslizador(10 + 0.49, GARRA), 10.5)
  assert.equal(fuerzaDelDeslizador(10.5 - 0.49, GARRA), 10)
  assert.equal(fuerzaDelDeslizador(0.3, GARRA), 1)
  assert.equal(fuerzaDelDeslizador(51, GARRA), 50)
  // Sin ruido de coma flotante (0,1·3 = 0,30000000000000004).
  assert.equal(String(fuerzaDelDeslizador(1.3, { ...GARRA })), '1.3')
  // Lo que se enseña como la fuerza simulada es la fuerza simulada: k = 1.
  const r = { ...GARRA, fuerza: 10.0004 }
  assert.equal(fuerzaDelDeslizador(10, r), 10.0004)
})

test('la casilla acepta coma o punto (y la unidad), redondea a lo que se enseña y dice por qué no acepta lo demás', () => {
  assert.deepEqual(fuerzaEscrita('25', GARRA), { fuerza: 25, error: null })
  assert.deepEqual(fuerzaEscrita(' 12,5 ', GARRA), { fuerza: 12.5, error: null })
  assert.deepEqual(fuerzaEscrita('12.5', GARRA), { fuerza: 12.5, error: null })
  assert.deepEqual(fuerzaEscrita('25 N', GARRA), { fuerza: 25, error: null })
  assert.deepEqual(fuerzaEscrita('50', GARRA), { fuerza: 50, error: null })
  assert.deepEqual(fuerzaEscrita('1', GARRA), { fuerza: 1, error: null })
  // Tres cifras, como todo lo que se enseña: lo que se ve es lo que se usa.
  assert.deepEqual(fuerzaEscrita('25,37', GARRA), { fuerza: 25.4, error: null })
  assert.deepEqual(fuerzaEscrita('10,001', GARRA), { fuerza: 10, error: null })
  assert.deepEqual(fuerzaEscrita('51', GARRA), { fuerza: null, error: '51 está fuera de rango: de 1 a 50 N.' })
  assert.deepEqual(fuerzaEscrita('0,5', GARRA), { fuerza: null, error: '0,5 está fuera de rango: de 1 a 50 N.' })
  assert.deepEqual(fuerzaEscrita('-5', GARRA), { fuerza: null, error: '-5 está fuera de rango: de 1 a 50 N.' })
  assert.deepEqual(fuerzaEscrita('50,01', GARRA), { fuerza: null, error: '50,01 está fuera de rango: de 1 a 50 N.' })
  for (const t of ['abc', '1e3', '0x10', '2,5,1', '25 kN', 'Infinity', '٢٥']) {
    assert.deepEqual(fuerzaEscrita(t, GARRA), { fuerza: null, error: `«${t}» no es un número: escribe uno de 1 a 50 N.` }, t)
  }
  assert.deepEqual(fuerzaEscrita('  ', GARRA), { fuerza: null, error: 'Escribe un número de 1 a 50 N.' })
})

test('los textos: la fuerza, el rango, la marca del título, la de la escala, la línea de lo original y lo que no cubre', () => {
  assert.equal(textoDeFuerza(25, 'N'), '25 N')
  assert.equal(textoDeFuerza(12.5, 'N'), '12,5 N')
  assert.equal(textoDeFuerza(0.25, ''), '0,25')
  assert.equal(textoDeRango(GARRA), 'de 1 a 50 N')
  assert.equal(marcaDeReescalado(GARRA), 'reescalado desde 10 N · no es un cálculo nuevo')
  assert.equal(reescaladoEnLaEscala(GARRA, 25), 'reescalado de 10 N a 25 N')
  assert.equal(lineaDelCalculoOriginal(GARRA), 'Lo que sigue es del cálculo original, a 10 N.')
  assert.equal(avisoDeReescalado(GARRA, 12.5), 'Reescalado a 12,5 N. Lo que sigue es del cálculo original, a 10 N.')
  assert.equal(textoNoCubreReescalado(), 'Vale mientras el cálculo sea lineal. No cambia la dirección ni el sitio de la fuerza, ni los apoyos: para eso hace falta un cálculo nuevo.')
})

test('a 20 N la garra: máximo real 19,7 MPa con el mismo tope, colores de cada valor × 2 con la misma escala, rótulo «20 N»', () => {
  const s = porLaPuerta(lista())
  const k = factorDeCarga(20, GARRA)
  const e = escalaDeCampo(s.campos[0]!)
  assert.equal(textoDeEscala(escalaReescalada(e, k), 'MPa'), 'tope 3,5 · máximo real 19,7 MPa')
  assert.equal(textoDeEscala(escalaReescalada(escalaDeCampo(s.campos[1]!), k), 'mm'), 'de 0 a 0,0211 mm')
  // La escala de colores no se mueve: el tope y el alto siguen donde estaban.
  assert.deepEqual([escalaReescalada(e, k).alto, escalaReescalada(e, k).tope], [3.5, 3.5])
  const v = new Float32Array([0.5, 1.2, 2, 9.8])
  assert.deepEqual([...indicesDeColor(v, e, k)], [...v].map((x) => indiceDeEscala(x * 2, e.min, e.alto)))
  assert.deepEqual([...indicesDeColor(v, e, 1)], [...indicesDeColor(v, e)])
  assert.equal(textoDeCarga(s.cargas[0]!, k), '20 N')
  assert.equal(textoDeCarga(s.cargas[0]!, factorDeCarga(25, GARRA)), '25 N')
  assert.equal(textoDeCarga(s.cargas[0]!), '10 N')
  // A k = 1, la escala que se enseña es la misma.
  assert.deepEqual(escalaReescalada(e, 1), e)
})
