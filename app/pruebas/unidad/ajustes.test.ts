import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { atributosDeAjustes, DE_FABRICA, FORMATO_AJUSTES, leerAjustes, temaEfectivo, textoDeAjustes, validarAjustes } from '../../src/ajustes/forma.ts'
import { cargarAjustes, conAtributos, fondoDeVentana, guardarCambio } from '../../electron/ajustes.ts'

const ESTILO = { estilo: 'hoy', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema' } as const
const bueno = { formato: FORMATO_AJUSTES, tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO }

test('ajustes: sin fichero salen los de fábrica sin aviso; uno bueno se lee tal cual', () => {
  assert.deepEqual(leerAjustes(null), { ajustes: DE_FABRICA, aviso: null, campos: [], faltan: [], sobran: [] })
  assert.deepEqual(leerAjustes(JSON.stringify(bueno)), {
    ajustes: { tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO }, aviso: null,
    campos: ['tema', 'acento', 'letra', 'estilo', 'ambiente', 'intensidad', 'marco', 'idioma'], faltan: [], sobran: [],
  })
  assert.deepEqual(DE_FABRICA, { tema: 'claro', acento: 'indigo', letra: 'normal', ...ESTILO })
})

test('ajustes: fichero roto o de otra versión se ignora entero y se dice; nunca lanza', () => {
  for (const [texto, dice] of [
    ['{"tema": "oscuro"', /no se entiende/],
    ['', /no se entiende/],
    ['\u0000ÿ\u0080', /no se entiende/],
    ['null', /no se entiende/],
    ['[1,2]', /no se entiende/],
    ['"oscuro"', /no se entiende/],
    [JSON.stringify({ ...bueno, formato: 'talos-ventana-ajustes/2' }), /otra versión.*talos-ventana-ajustes\/2/],
    [JSON.stringify({ tema: 'oscuro', acento: 'azul', letra: 'normal' }), /otra versión/],
  ] as const) {
    const r = leerAjustes(texto)
    assert.deepEqual(r.ajustes, DE_FABRICA, texto)
    assert.match(r.aviso ?? '', dice, texto)
    assert.match(r.aviso ?? '', /de fábrica/, texto)
  }
})

test('ajustes: un campo raro vuelve a su valor de fábrica y se nombra; los demás se quedan', () => {
  const r = leerAjustes(JSON.stringify({ ...bueno, acento: 'fucsia', letra: 13 }))
  assert.deepEqual(r.ajustes, { tema: 'oscuro', acento: 'indigo', letra: 'normal', ...ESTILO })
  assert.match(r.aviso ?? '', /acento/)
  assert.match(r.aviso ?? '', /letra/)
  assert.doesNotMatch(r.aviso ?? '', /tema/)
})

test('ajustes: lo que da el proceso principal se valida (solo campos conocidos y sus valores; lo que no trae, de serie)', () => {
  assert.deepEqual(validarAjustes({ tema: 'sistema', acento: 'indigo', letra: 'pequena' }), { tema: 'sistema', acento: 'indigo', letra: 'pequena', ...ESTILO })
  assert.deepEqual(validarAjustes({ tema: 'oscuro', acento: 'azul' }), { ...DE_FABRICA, tema: 'oscuro', acento: 'azul' })
  for (const malo of [null, 'oscuro', [], {}, { tema: 'negro', acento: 'azul', letra: 'normal' },
    { tema: 'oscuro', acento: 'azul', letra: 'normal', ruta: '/etc/passwd' }, { tema: 'oscuro', acento: 'toString', letra: 'normal' }]) {
    assert.equal(validarAjustes(malo), null, JSON.stringify(malo))
  }
  assert.deepEqual(JSON.parse(textoDeAjustes({ tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO })), bueno)
})

test('tema efectivo y atributos de la raíz: «como el sistema» sigue al sistema', () => {
  assert.equal(temaEfectivo('claro', true), 'claro')
  assert.equal(temaEfectivo('oscuro', false), 'oscuro')
  assert.equal(temaEfectivo('sistema', true), 'oscuro')
  assert.equal(temaEfectivo('sistema', false), 'claro')
  assert.deepEqual(atributosDeAjustes({ tema: 'sistema', acento: 'indigo', letra: 'grande', ...ESTILO }, true), {
    lang: 'en', 'data-tema': 'oscuro', 'data-tema-elegido': 'sistema', 'data-acento': 'indigo', 'data-letra': 'grande',
    'data-estilo': 'hoy', 'data-con-marco': 'no', 'data-ambiente': 'indigo', 'data-intensidad': '100', 'data-degradado': 'degradado',
  })
})

test('página servida: los atributos van en <html> antes del primer pintado (sin guion en línea)', () => {
  const html = '<!doctype html>\n<html lang="es">\n  <head></head><body></body></html>'
  const r = conAtributos(html, { 'data-tema': 'oscuro', 'data-acento': 'teja' })
  assert.match(r, /<html lang="es" data-tema="oscuro" data-acento="teja">/)
  // El idioma de los ajustes sustituye al de la etiqueta.
  assert.match(conAtributos(html, { lang: 'en', 'data-tema': 'claro' }), /<html lang="en" data-tema="claro">/)
  assert.doesNotMatch(r, /<script/)
  // Un valor con comillas no rompe la etiqueta (no pasa con los valores validados, pero no se fía).
  assert.match(conAtributos(html, { 'data-x': 'a"b<' }), /data-x="a&quot;b&lt;"/)
  // Sin la etiqueta esperada no se toca nada.
  assert.equal(conAtributos('<p>x</p>', { 'data-tema': 'oscuro' }), '<p>x</p>')
  assert.equal(fondoDeVentana({ ...DE_FABRICA, tema: 'oscuro' }, false), '#060607')
  assert.equal(fondoDeVentana({ ...DE_FABRICA, tema: 'sistema' }, false), '#ffffff')
})

test('fichero de ajustes en disco: se guarda de golpe (sin .tmp a medias) y uno roto no impide leer', () => {
  const dir = mkdtempSync(join(tmpdir(), 'talos-ajustes-'))
  try {
    assert.deepEqual(cargarAjustes(dir), { ajustes: DE_FABRICA, aviso: null, registro: null })
    guardarCambio(dir, { tema: 'oscuro', acento: 'teja', letra: 'grande' }, DE_FABRICA)
    assert.deepEqual(readdirSync(dir), ['ajustes.json'])
    assert.deepEqual(JSON.parse(readFileSync(join(dir, 'ajustes.json'), 'utf8')), bueno)
    assert.deepEqual(cargarAjustes(dir).ajustes, { tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO })
    writeFileSync(join(dir, 'ajustes.json'), '{roto')
    const r = cargarAjustes(dir)
    assert.deepEqual(r.ajustes, DE_FABRICA)
    assert.match(r.aviso ?? '', /no se entiende/)
    // Al guardar encima de uno roto, el roto se aparta (no se pierde lo que tuviera).
    guardarCambio(dir, { ...DE_FABRICA }, DE_FABRICA)
    assert.deepEqual(readdirSync(dir).sort(), ['ajustes.json', 'ajustes.json.anterior'])
    assert.equal(readFileSync(join(dir, 'ajustes.json.anterior'), 'utf8'), '{roto')
    // Una carpeta que no existe ni se puede crear: se dice al guardar, no se rompe al leer.
    assert.deepEqual(cargarAjustes(join(dir, 'no', 'existe')), { ajustes: DE_FABRICA, aviso: null, registro: null })
    writeFileSync(join(dir, 'fichero'), 'x')
    assert.throws(() => guardarCambio(join(dir, 'fichero', 'dentro'), { tema: 'oscuro' }, DE_FABRICA))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})
