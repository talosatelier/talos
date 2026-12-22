import assert from 'node:assert/strict'
import { join } from 'node:path'
import { test } from 'node:test'
import {
  csp, ficheroDelPaquete, hashSinServicio, leerLineaArranque, leerOpciones, peticionPermitida, ultimoMensaje,
} from '../../electron/arranque.ts'

const CLAVE = 'c'.repeat(64)

test('opciones: con espacio, con = y el programa de la variable', () => {
  const o = leerOpciones(['.', '--proyecto', '/p', '--estado=/e', '--tamano', '1920x1080', '--inspect=0'], { TALOS_VENTANA_BIN: '/bin/tv' })
  assert.deepEqual(o, { proyecto: '/p', estado: '/e', servidor: '/bin/tv', tamano: { ancho: 1920, alto: 1080 } })
  assert.equal(leerOpciones(['--servidor', '/a', '--proyecto', '/p'], { TALOS_VENTANA_BIN: '/b' }).servidor, '/a')
  assert.deepEqual(leerOpciones(['--proyecto', '--estado', '/e'], {}), { proyecto: null, estado: '/e', servidor: null, tamano: null })
  assert.equal(leerOpciones(['--tamano', 'grande'], {}).tamano, null)
})

test('línea de arranque: válida y las que no', () => {
  const buena = { formato: 'talos-ventana-arranque/1', url: 'http://127.0.0.1:41234', clave: CLAVE, version: '0.1.0', pid: 77 }
  assert.deepEqual(leerLineaArranque(JSON.stringify(buena)), { url: buena.url, clave: CLAVE, version: '0.1.0', pid: 77, puerto: 41234 })
  for (const mala of [
    'no json',
    JSON.stringify({ ...buena, formato: 'otro/1' }),
    JSON.stringify({ ...buena, url: 'http://localhost:41234' }),
    JSON.stringify({ ...buena, url: 'http://127.0.0.1:0' }),
    JSON.stringify({ ...buena, url: 'http://127.0.0.1:99999' }),
    JSON.stringify({ ...buena, clave: 'C'.repeat(64) }),
    JSON.stringify({ ...buena, clave: 'c'.repeat(63) }),
    JSON.stringify({ ...buena, version: '' }),
    JSON.stringify({ ...buena, pid: 0 }),
    JSON.stringify({ ...buena, pid: 1.5 }),
    'null',
  ]) {
    assert.ok('error' in leerLineaArranque(mala), mala)
  }
})

test('red: solo el paquete y el servicio en su puerto', () => {
  assert.equal(peticionPermitida('talos://ventana/index.html', 4000), true)
  assert.equal(peticionPermitida('talos://otra/index.html', 4000), false)
  assert.equal(peticionPermitida('http://127.0.0.1:4000/api/v1/salud', 4000), true)
  assert.equal(peticionPermitida('http://127.0.0.1:4001/api/v1/salud', 4000), false)
  assert.equal(peticionPermitida('http://127.0.0.1:4000/', null), false)
  assert.equal(peticionPermitida('http://localhost:4000/', 4000), false)
  assert.equal(peticionPermitida('https://127.0.0.1:4000/', 4000), false)
  assert.equal(peticionPermitida('https://fonts.googleapis.com/css', 4000), false)
  assert.equal(peticionPermitida('file:///etc/passwd', 4000), false)
  assert.equal(peticionPermitida('ws://127.0.0.1:4000/', 4000), false)
  assert.equal(peticionPermitida('no es url', 4000), false)
})

test('ficheros del paquete: nada fuera de la carpeta de la página', () => {
  const base = '/app/dist/pagina'
  assert.equal(ficheroDelPaquete(base, '/'), join(base, 'index.html'))
  assert.equal(ficheroDelPaquete(base, '/assets/a.js'), join(base, 'assets/a.js'))
  assert.equal(ficheroDelPaquete(base, '/assets/%61.js'), join(base, 'assets/a.js'))
  for (const mala of ['/../main.cjs', '/assets/../../electron/main.cjs', '/%2e%2e/main.cjs', '/..%2fmain.cjs', '/a%5c..%5cb', '/%00', '/%E0%A4%A']) {
    const r = ficheroDelPaquete(base, mala)
    assert.ok(r === null || r.startsWith(base + '/'), `${mala} → ${r}`)
    if (mala.includes('..')) assert.equal(r === null || !r.includes('..'), true)
  }
  assert.equal(ficheroDelPaquete(base, '/../main.cjs'), join(base, 'main.cjs'))
  assert.equal(ficheroDelPaquete(base, '/%2e%2e/%2e%2e/etc/passwd'), join(base, 'etc/passwd'))
})

test('CSP sin unsafe-inline ni unsafe-eval, y solo el puerto del servicio', () => {
  const c = csp(4321)
  assert.ok(!c.includes('unsafe'))
  assert.match(c, /connect-src http:\/\/127\.0\.0\.1:4321(;|$)/)
  assert.match(c, /default-src 'none'/)
  assert.match(csp(null), /connect-src 'none'/)
})

test('lo que la página recibe cuando no hay servicio, y el mensaje del servidor en una línea', () => {
  const h = new URLSearchParams(hashSinServicio('no_arranca', 'La carpeta no existe: /x').slice(1))
  assert.equal(h.get('sin-servicio'), 'no_arranca')
  assert.equal(h.get('texto'), 'La carpeta no existe: /x')
  assert.equal(ultimoMensaje('\n\nuno\ndos\ntres\ncuatro\n'), 'dos tres cuatro')
  assert.equal(ultimoMensaje('  \n'), null)
  assert.equal(ultimoMensaje('x'.repeat(500), 10), '…xxxxxxxxxx')
})
