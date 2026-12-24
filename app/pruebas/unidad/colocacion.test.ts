import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  colocarDireccion,
  colocarPunto,
  ErrorColocacion,
  matrizColocacion,
  type Colocacion,
  type Vec3,
} from '../../src/dominio/colocacion.ts'

function cerca(a: Vec3, b: Vec3, tol = 1e-9): void {
  for (let i = 0; i < 3; i++) {
    assert.ok(Math.abs(a[i]! - b[i]!) <= tol, `componente ${i}: ${a[i]} frente a ${b[i]} (${JSON.stringify(a)} ≠ ${JSON.stringify(b)})`)
  }
}

test('sin giro, la colocación solo traslada', () => {
  cerca(colocarPunto({ position_mm: [10, -5, 2.5] }, [1, 2, 3]), [11, -3, 5.5])
})

test('girar 90° en Z lleva +X a +Y (mano derecha) y después traslada', () => {
  const c: Colocacion = { position_mm: [1, 2, 3], rotation: { axis: [0, 0, 1], degrees: 90 } }
  cerca(colocarPunto(c, [1, 0, 0]), [1, 3, 3])
  cerca(colocarPunto(c, [0, 1, 0]), [0, 2, 3])
})

test('girar −90° en X lleva +Y a −Z y +Z a +Y', () => {
  const c: Colocacion = { position_mm: [0, 0, 0], rotation: { axis: [1, 0, 0], degrees: -90 } }
  cerca(colocarPunto(c, [0, 1, 0]), [0, 0, -1])
  cerca(colocarPunto(c, [0, 0, 1]), [0, 1, 0])
})

test('el giro es primero y alrededor del origen del cuerpo, no del conjunto', () => {
  // Si se trasladara primero y luego se girara, (1,0,0) con traslado (10,0,0) y 180° en Z daría (−11,0,0).
  const c: Colocacion = { position_mm: [10, 0, 0], rotation: { axis: [0, 0, 1], degrees: 180 } }
  cerca(colocarPunto(c, [1, 0, 0]), [9, 0, 0])
})

test('un eje sin normalizar da lo mismo que normalizado', () => {
  const a = colocarPunto({ position_mm: [0, 0, 0], rotation: { axis: [0, 0, -2], degrees: -270 } }, [3, 4, 5])
  const b = colocarPunto({ position_mm: [0, 0, 0], rotation: { axis: [0, 0, 1], degrees: 270 } }, [3, 4, 5])
  cerca(a, b)
})

test('un eje nulo se rechaza con su código', () => {
  assert.throws(
    () => colocarPunto({ position_mm: [0, 0, 0], rotation: { axis: [0, 0, 0], degrees: 10 } }, [1, 1, 1]),
    (e: unknown) => e instanceof ErrorColocacion && e.codigo === 'eje_nulo',
  )
})

test('una posición que no es un vector de tres números se rechaza', () => {
  assert.throws(
    () => colocarPunto({ position_mm: [0, 0] } as unknown as Colocacion, [1, 1, 1]),
    (e: unknown) => e instanceof ErrorColocacion && e.codigo === 'colocacion_no_valida',
  )
})

test('las direcciones giran pero no se trasladan', () => {
  const c: Colocacion = { position_mm: [5, 5, 5], rotation: { axis: [0, 0, 1], degrees: 90 } }
  cerca(colocarDireccion(c, [1, 0, 0]), [0, 1, 0])
})

test('la matriz por columnas para three.js coloca igual que colocarPunto', () => {
  const c: Colocacion = { position_mm: [0.25, 0.5, -0.75], rotation: { axis: [2, -3, 6], degrees: 137.5 } }
  const m = matrizColocacion(c)
  const p: Vec3 = [3.5, -2.25, 8]
  const q: Vec3 = [
    m[0]! * p[0] + m[4]! * p[1] + m[8]! * p[2] + m[12]!,
    m[1]! * p[0] + m[5]! * p[1] + m[9]! * p[2] + m[13]!,
    m[2]! * p[0] + m[6]! * p[1] + m[10]! * p[2] + m[14]!,
  ]
  cerca(q, colocarPunto(c, p))
})

test('coloca igual que transformacion de ficha.py (OCP) en todos los casos guardados', () => {
  const datos = JSON.parse(
    readFileSync(new URL('./datos/colocaciones_ficha.json', import.meta.url), 'utf8'),
  ) as { cases: { placement: Colocacion; points: Vec3[]; colocados: Vec3[] }[] }
  assert.ok(datos.cases.length >= 8)
  let comparados = 0
  for (const caso of datos.cases) {
    caso.points.forEach((p, i) => {
      cerca(colocarPunto(caso.placement, p), caso.colocados[i]!, 1e-9)
      comparados++
    })
  }
  assert.equal(comparados, datos.cases.length * 6)
})
