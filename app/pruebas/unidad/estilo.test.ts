// El estilo de la ventana (estilo, ambiente, intensidad, degradado o liso) en el fichero de ajustes y en <html>:
// un fichero de la versión anterior o con valores que no se conocen nunca impide arrancar, y elegir un estilo con
// marco pone la intensidad a 100.
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { atributosDeAjustes, cambioDeEstilo, DE_FABRICA, FORMATO_AJUSTES, leerAjustes, validarAjustes, validarCambio } from '../../src/ajustes/forma.ts'
import { cargarAjustes, conAtributos, guardarCambio } from '../../electron/ajustes.ts'

const viejo = { formato: FORMATO_AJUSTES, tema: 'oscuro', acento: 'teja', letra: 'grande' }

test('de serie: estilo de hoy, ambiente índigo, intensidad 100, degradado; acento índigo', () => {
  assert.deepEqual(DE_FABRICA, { tema: 'claro', acento: 'indigo', letra: 'normal', estilo: 'hoy', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema' })
})

test('un fichero de la versión anterior (sin estilo) se lee entero: lo suyo, y el estilo de serie sin aviso; lo que falta, al registro', () => {
  const r = leerAjustes(JSON.stringify(viejo))
  assert.deepEqual(r.ajustes, { ...DE_FABRICA, tema: 'oscuro', acento: 'teja', letra: 'grande' })
  assert.equal(r.aviso, null)
  assert.deepEqual(r.faltan, ['estilo', 'ambiente', 'intensidad', 'marco', 'idioma'])
  const dir = mkdtempSync(join(tmpdir(), 'talos-estilo-'))
  try {
    writeFileSync(join(dir, 'ajustes.json'), JSON.stringify(viejo))
    const c = cargarAjustes(dir)
    assert.equal(c.aviso, null)
    assert.match(c.registro ?? '', /does not have: window style, ambience, frame intensity, gradient or flat, language/)
    // Al guardar un cambio se escribe entero (con los campos nuevos) y lo de antes sigue.
    guardarCambio(dir, { estilo: 'mesa', intensidad: 100 }, c.ajustes)
    assert.deepEqual(JSON.parse(readFileSync(join(dir, 'ajustes.json'), 'utf8')),
      { formato: FORMATO_AJUSTES, tema: 'oscuro', acento: 'teja', letra: 'grande', estilo: 'mesa', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema' })
    assert.equal(cargarAjustes(dir).registro, null)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('un estilo, ambiente, intensidad o marco que no se conoce (de otra versión) va de serie y se dice; nunca lanza', () => {
  for (const [campo, valor, nombre] of [
    ['estilo', 'neon', 'estilo de la ventana'], ['estilo', 3, 'estilo de la ventana'], ['ambiente', 'rojo', 'ambiente'], ['ambiente', null, 'ambiente'],
    ['intensidad', 101, 'intensidad del marco'], ['intensidad', -1, 'intensidad del marco'], ['intensidad', 50.5, 'intensidad del marco'],
    ['intensidad', '80', 'intensidad del marco'], ['intensidad', Number.NaN, 'intensidad del marco'], ['marco', 'rayas', 'degradado o liso'],
  ] as const) {
    const r = leerAjustes(JSON.stringify({ ...viejo, estilo: 'marco', ambiente: 'glaciar', intensidad: 40, marco: 'liso', [campo]: valor }))
    const esperado = { ...DE_FABRICA, tema: 'oscuro', acento: 'teja', letra: 'grande', estilo: 'marco', ambiente: 'glaciar', intensidad: 40, marco: 'liso', [campo]: DE_FABRICA[campo] }
    assert.deepEqual(r.ajustes, esperado, `${campo}=${String(valor)}`)
    assert.match(r.aviso ?? '', new RegExp(nombre), `${campo}=${String(valor)}`)
  }
})

test('un campo que esta versión no conoce (de una versión nueva) se ignora sin aviso y se apunta en el registro', () => {
  const r = leerAjustes(JSON.stringify({ ...viejo, estilo: 'piezas', columna: 'pildora', zoom: 3 }))
  assert.equal(r.aviso, null)
  assert.equal(r.ajustes.estilo, 'piezas')
  assert.deepEqual(r.sobran, ['columna', 'zoom'])
  const dir = mkdtempSync(join(tmpdir(), 'talos-estilo-'))
  try {
    writeFileSync(join(dir, 'ajustes.json'), JSON.stringify({ ...viejo, estilo: 'piezas', ambiente: 'indigo', intensidad: 100, marco: 'degradado', columna: 'pildora' }))
    assert.match(cargarAjustes(dir).registro ?? '', /has unknown fields, which are ignored: columna/)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('lo que manda la página: un estilo, ambiente, intensidad (entera 0–100) o marco conocidos, y nada más', () => {
  assert.deepEqual(validarCambio({ estilo: 'mesa', intensidad: 100 }), { estilo: 'mesa', intensidad: 100 })
  assert.deepEqual(validarCambio({ intensidad: 0 }), { intensidad: 0 })
  assert.deepEqual(validarCambio({ ambiente: 'pizarra' }), { ambiente: 'pizarra' })
  assert.deepEqual(validarCambio({ marco: 'liso' }), { marco: 'liso' })
  for (const malo of [{ intensidad: 101 }, { intensidad: 1.5 }, { intensidad: '50' }, { estilo: 'neon' }, { ambiente: 'verde' }, { marco: 'rayas' }, { estilo: 'mesa', zoom: 2 }]) {
    assert.equal(validarCambio(malo), null, JSON.stringify(malo))
  }
  // Lo que da un proceso principal de la versión anterior (tres campos) vale: el estilo, de serie.
  assert.deepEqual(validarAjustes({ tema: 'oscuro', acento: 'azul', letra: 'normal' }), { ...DE_FABRICA, tema: 'oscuro', acento: 'azul' })
  assert.equal(validarAjustes({ tema: 'oscuro', estilo: 'neon' }), null)
})

test('elegir un estilo con marco pone la intensidad a 100; «hoy» no la toca', () => {
  for (const e of ['marco', 'piezas', 'mesa'] as const) assert.deepEqual(cambioDeEstilo(e), { estilo: e, intensidad: 100 })
  assert.deepEqual(cambioDeEstilo('hoy'), { estilo: 'hoy' })
})

test('atributos de <html> del estilo (también en la página servida, antes del primer pintado)', () => {
  const a = { ...DE_FABRICA, estilo: 'mesa', ambiente: 'orquidea', intensidad: 37, marco: 'liso' } as const
  assert.deepEqual(atributosDeAjustes(a, false), {
    lang: 'en', 'data-tema': 'claro', 'data-tema-elegido': 'claro', 'data-acento': 'indigo', 'data-letra': 'normal',
    'data-estilo': 'mesa', 'data-con-marco': 'si', 'data-ambiente': 'orquidea', 'data-intensidad': '37', 'data-degradado': 'liso',
  })
  assert.equal(atributosDeAjustes(DE_FABRICA, true)['data-con-marco'], 'no')
  const html = conAtributos('<!doctype html><html lang="es"><head></head></html>', atributosDeAjustes({ ...a, tema: 'sistema' }, true, 'es'))
  assert.match(html, /<html lang="es" data-tema="oscuro" [^>]*data-estilo="mesa" data-con-marco="si" data-ambiente="orquidea" data-intensidad="37" data-degradado="liso">/)
})
