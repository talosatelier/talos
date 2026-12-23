import test from 'node:test'
import assert from 'node:assert/strict'
import { canonico, mismoContenido } from '../contrato/canonico.mjs'

const b = (s) => new TextEncoder().encode(s)

test('el mismo contenido con otro orden de claves y otros espacios es igual', () => {
  assert.ok(mismoContenido(b('{"b": 1, "a": [1, 2]}\n'), b('{"a":[1,2],"b":1}')))
})

test('1, 1.0 y true son distintos; 1.5 y 1.50 son iguales (como en Python)', () => {
  assert.equal(mismoContenido(b('{"a":1}'), b('{"a":1.0}')), false)
  assert.equal(mismoContenido(b('{"a":1}'), b('{"a":true}')), false)
  assert.ok(mismoContenido(b('{"a":1.5}'), b('{"a":1.50}')))
  assert.ok(mismoContenido(b('{"a":1e2}'), b('{"a":100.0}')))
})

test('una clave repetida deja el fichero sin forma canónica', () => {
  assert.equal(canonico(b('{"a":1,"a":2}')), null)
  assert.equal(mismoContenido(b('{"a":1,"a":2}'), b('{"a":2}')), false)
})

test('lo que no es JSON no tiene forma canónica, pero dos ficheros idénticos siguen siendo iguales', () => {
  assert.equal(canonico(b('{"a":}')), null)
  assert.equal(canonico(b('{"a":1} x')), null)
  assert.equal(canonico(new Uint8Array([0xff, 0xfe])), null)
  assert.ok(mismoContenido(b('no json'), b('no json')))
})

test('cadenas con escapes y caracteres fuera del plano básico se comparan por su valor', () => {
  assert.ok(mismoContenido(b('{"t":"caf\\u00e9 \\ud83d\\ude00"}'), b('{"t":"café 😀"}')))
})

test('números enteros grandes no pierden precisión', () => {
  assert.equal(mismoContenido(b('{"n":12345678901234567890}'), b('{"n":12345678901234567891}')), false)
})
