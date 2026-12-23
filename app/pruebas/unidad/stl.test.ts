import test from 'node:test'
import assert from 'node:assert/strict'
import { ErrorStl, leerStlBinario, triangulosDeCabecera } from '../../src/dominio/stl.ts'
import { stlBinario, trianguloscaja, trianguloscilindro } from '../herramientas/stl.mjs'

test('lee una caja de 12 triángulos con sus vértices tal cual', () => {
  const bytes = stlBinario(trianguloscaja([0, 0, 0], [10, 20, 5]))
  assert.equal(bytes.byteLength, 84 + 50 * 12)
  const m = leerStlBinario(bytes)
  assert.equal(m.triangulos, 12)
  assert.equal(m.posiciones.length, 12 * 9)
  const xs = [], ys = [], zs = []
  for (let i = 0; i < m.posiciones.length; i += 3) { xs.push(m.posiciones[i]!); ys.push(m.posiciones[i + 1]!); zs.push(m.posiciones[i + 2]!) }
  assert.deepEqual([Math.min(...xs), Math.min(...ys), Math.min(...zs), Math.max(...xs), Math.max(...ys), Math.max(...zs)], [0, 0, 0, 10, 20, 5])
  // El lector ya no calcula una caja que nadie usa (M8 de la revisión): se quitó el campo.
  assert.equal('caja' in m, false)
})

test('calcula las normales de los vértices, hacia fuera, aunque el fichero las traiga a cero', () => {
  const m = leerStlBinario(stlBinario(trianguloscaja([0, 0, 0], [1, 1, 1])))
  // Primer triángulo: la cara de abajo → (0, 0, −1).
  assert.deepEqual(Array.from(m.normales.slice(0, 3)), [0, 0, -1])
  // Tercer triángulo: la cara de arriba → (0, 0, 1).
  assert.deepEqual(Array.from(m.normales.slice(18, 21)), [0, 0, 1])
  for (let i = 0; i < m.normales.length; i += 3) {
    const l = Math.hypot(m.normales[i]!, m.normales[i + 1]!, m.normales[i + 2]!)
    assert.ok(Math.abs(l - 1) < 1e-6)
  }
})

test('un triángulo degenerado entre otros buenos da normal nula en vez de NaN', () => {
  const m = leerStlBinario(stlBinario([[[0, 0, 0], [1, 1, 1], [2, 2, 2]], ...trianguloscaja([0, 0, 0], [1, 1, 1])]))
  assert.equal(m.triangulos, 13)
  assert.deepEqual(Array.from(m.normales.slice(0, 3)), [0, 0, 0])
})

test('N-12: una malla con todos sus triángulos de área cero no se da por buena: «malla sin superficie»', () => {
  for (const t of [
    [[[1, 1, 1], [1, 1, 1], [1, 1, 1]]],
    [[[0, 0, 0], [0, 0, 0], [0, 0, 0]], [[0, 0, 0], [1, 1, 1], [2, 2, 2]]],
  ] as Parameters<typeof stlBinario>[0][]) {
    assert.throws(() => leerStlBinario(stlBinario(t)), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_sin_superficie' && /área cero/.test(e.message), JSON.stringify(t))
  }
})

test('N-6: la malla dice su coordenada más lejana del origen (para no colocar piezas fuera de escala)', () => {
  assert.equal(leerStlBinario(stlBinario(trianguloscaja([-3, 0, 0], [10, 20, 5]))).alcance, 20)
  assert.equal(leerStlBinario(stlBinario(trianguloscaja([-3e30, 0, 0], [1, 1, 1]))).alcance, Math.fround(3e30))
})

test('un STL sin triángulos no se da por bueno: «malla vacía» (H-14)', () => {
  assert.throws(() => leerStlBinario(stlBinario([])), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_vacio' && /vacía/.test(e.message))
})

test('lee desde un ArrayBuffer y desde una vista desplazada', () => {
  const bytes = stlBinario(trianguloscilindro(3, 4, 16))
  const grande = new Uint8Array(bytes.byteLength + 7)
  grande.set(bytes, 7)
  const a = leerStlBinario(bytes.buffer)
  const b = leerStlBinario(new Uint8Array(grande.buffer, 7, bytes.byteLength))
  assert.equal(a.triangulos, 16 * 4)
  assert.deepEqual(Array.from(a.posiciones), Array.from(b.posiciones))
})

test('una cabecera que empieza por «solid» no impide leer un binario bien formado', () => {
  const bytes = stlBinario(trianguloscaja([0, 0, 0], [1, 1, 1]), 'solid cubo exportado como binario')
  assert.equal(leerStlBinario(bytes).triangulos, 12)
})

test('un STL en texto se rechaza como no binario', () => {
  const texto = new TextEncoder().encode(
    'solid cubo\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid cubo\n'.repeat(3),
  )
  assert.throws(() => leerStlBinario(texto), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_no_binario')
})

test('menos de 84 bytes se rechaza como corto', () => {
  assert.throws(() => triangulosDeCabecera(new Uint8Array(83)), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_corto')
})

test('un byte de más o de menos se rechaza: el tamaño tiene que ser 84 + 50·n', () => {
  const bytes = stlBinario(trianguloscaja([0, 0, 0], [1, 1, 1]))
  const mas = new Uint8Array(bytes.byteLength + 1)
  mas.set(bytes)
  assert.throws(() => leerStlBinario(mas), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_no_binario')
  assert.throws(() => leerStlBinario(bytes.slice(0, bytes.byteLength - 1)), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_no_binario')
})

test('una coordenada NaN o infinita se rechaza con su código', () => {
  for (const malo of [NaN, Infinity, -Infinity]) {
    const bytes = stlBinario(trianguloscaja([0, 0, 0], [1, 1, 1]))
    new DataView(bytes.buffer).setFloat32(84 + 50 * 5 + 12 + 4 * 4, malo, true)
    assert.throws(() => leerStlBinario(bytes), (e: unknown) => e instanceof ErrorStl && e.codigo === 'stl_coordenada_no_finita')
  }
})

test('bytes al azar (0x00, 0x7F, 0x80, 0xFF y mezclas) solo dan un ErrorStl o una malla, nunca otro fallo', () => {
  const rellenos = [0x00, 0x7f, 0x80, 0xff]
  let semilla = 12345
  const azar = (): number => {
    semilla = (semilla * 1103515245 + 12345) & 0x7fffffff
    return semilla
  }
  for (let i = 0; i < 400; i++) {
    const n = azar() % 6
    const largo = i % 3 === 0 ? 84 + 50 * n : azar() % 600
    const b = new Uint8Array(largo)
    for (let k = 0; k < largo; k++) b[k] = i % 5 === 4 ? azar() & 0xff : rellenos[(i + k) % 4]!
    if (largo >= 84 && i % 3 === 0) new DataView(b.buffer).setUint32(80, n, true)
    try {
      const m = leerStlBinario(b)
      assert.equal(m.posiciones.length, m.triangulos * 9)
      for (const v of m.posiciones) assert.ok(Number.isFinite(v))
    } catch (e) {
      assert.ok(e instanceof ErrorStl, `fallo inesperado con ${largo} bytes: ${String(e)}`)
    }
  }
})
