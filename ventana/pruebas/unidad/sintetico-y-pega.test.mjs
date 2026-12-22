// El proyecto sintético tiene la forma real (validado contra los esquemas del repo) y el servidor de pega cumple el
// contrato: rutas, motivos, orden, cotejo y seguridad.
import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import http from 'node:http'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import Ajv2020 from 'ajv/dist/2020.js'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import * as lector from '../contrato/lector.mjs'

const AQUI = path.dirname(fileURLToPath(import.meta.url))
const CONTRATOS = path.resolve(AQUI, '../../../contratos')
const esquema = (n) => JSON.parse(readFileSync(path.join(CONTRATOS, n), 'utf8'))

const tmp = mkdtempSync(path.join(tmpdir(), 'talos-ventana-'))
test.after(() => rmSync(tmp, { recursive: true, force: true }))
const p = crearProyecto(path.join(tmp, 'a'), 'completo')
const cfg = { proyecto: p.proyecto, estado: p.estado, ordenes: lector.ordenesDeclaradas(path.join(CONTRATOS, 'ordenes')) }

test('los recibos, el conjunto y la ficha sintéticos cumplen los esquemas de contratos/', () => {
  const ajv = new Ajv2020({ strict: false, allErrors: true })
  const recibo = ajv.compile(esquema('recibo.schema.json'))
  for (const [k, f] of Object.entries(p.ficheros)) {
    const r = JSON.parse(readFileSync(path.join(p.proyecto, f), 'utf8'))
    // Los de `fueraDelEsquema` lo están a propósito (p. ej. sin `contexto.generado`) y tienen que fallar el esquema.
    if (p.fueraDelEsquema.includes(k)) assert.equal(recibo(r), false, `${k} debía estar fuera del esquema`)
    else assert.ok(recibo(r), `${k}: ${JSON.stringify(recibo.errors)}`)
  }
  const conjunto = ajv.compile(esquema('conjunto.schema.json'))
  assert.ok(conjunto(p.conjunto), JSON.stringify(conjunto.errors))
  const ficha = ajv.compile(esquema('ficha.schema.json'))
  const f = JSON.parse(readFileSync(path.join(p.proyecto, 'fichas/motor.json'), 'utf8'))
  assert.ok(ficha(f), JSON.stringify(ficha.errors))
})

test('el proyecto lista los conjuntos de la raíz y avisa del JSON roto y del nombre no válido', async () => {
  const r = await lector.proyecto(cfg)
  assert.deepEqual(r.conjuntos.map((c) => c.id), ['banco', 'sin_piezas'])
  assert.deepEqual(r.conjuntos[0], { ...r.conjuntos[0], piezas: 3, componentes: 1, juntas: 1, uniones: 4 })
  assert.deepEqual(r.avisos.map((a) => a.codigo).sort(), ['json_ilegible', 'nombre_no_valido'])
})

test('las piezas dicen de dónde sale su malla o por qué no la hay', async () => {
  const mallas = new Map()
  const c = await lector.conjunto(cfg, 'banco', mallas)
  const [base, tapa, soporte] = c.piezas
  assert.equal(base.malla.origen, 'solido_stl')
  assert.equal(base.malla.triangulos, 12)
  assert.equal(tapa.malla.origen, 'medir')
  assert.equal(tapa.malla.tolerancia_mm, 0.01)
  assert.equal(soporte.malla.disponible, false)
  assert.equal(soporte.malla.motivo, 'sin_medir')
  assert.equal(mallas.size, 2)
  assert.ok('ficha' in c.fichas['fichas/motor.json'])
})

test('sin estado, la pieza STEP no tiene malla y el motivo es sin_estado', async () => {
  const c = await lector.conjunto({ ...cfg, estado: null }, 'banco', new Map())
  assert.equal(c.piezas[1].malla.motivo, 'sin_estado')
  assert.equal(c.piezas[0].malla.disponible, true)
})

test('los recibos salen en el orden del contrato, con caducado, cotejo y versión de hoy', async () => {
  const r = await lector.recibosDe(cfg, 'banco', new Set())
  const filas = r.recibos.map((x) => `${x.orden}:${x.sobre.tipo === 'pieza' ? x.sobre.pieza : 'conjunto'}:${x.al_dia ? 'al_dia' : 'caducado'}:${x.cotejo}`)
  assert.deepEqual(filas, [
    'se_imprime:base:caducado:publicado',
    'se_imprime:tapa:al_dia:publicado',
    'medir:tapa:al_dia:publicado',
    'medir:tapa:caducado:publicado',
    'encaja:conjunto:al_dia:sin_trabajo',
    'encaja:conjunto:caducado:publicado',
    'simula:conjunto:al_dia:publicado',
    'simula:conjunto:caducado:publicado',
    'aguanta:conjunto:al_dia:sin_trabajo',
    'aguanta:conjunto:al_dia:publicado',
  ])
  // El que no trae `contexto.generado` sale con generado null (como el servidor de verdad, contrato §7.1).
  assert.equal(r.recibos.find((x) => x.orden === 'se_imprime' && x.sobre.pieza === 'tapa').generado, null)
  const encaja = r.recibos.find((x) => x.orden === 'encaja')
  assert.equal(encaja.version_orden, '0.4.0')
  assert.equal(encaja.version_hoy, '0.5.0')
  assert.deepEqual(r.faltan.map((f) => `${f.orden}:${f.sobre.pieza ?? 'conjunto'}`), [
    'se_imprime:base', 'se_imprime:soporte', 'medir:base', 'medir:soporte',
  ])
})

// --- El servidor de pega por HTTP ---

function arrancar(args, env = {}) {
  return new Promise((resolve, reject) => {
    const hijo = spawn(process.execPath, [path.join(AQUI, '../servidor-pega.mjs'), ...args], { stdio: ['pipe', 'pipe', 'pipe'], env: { ...process.env, ...env } })
    let salida = ''
    hijo.stdout.on('data', (d) => {
      salida += d
      const i = salida.indexOf('\n')
      if (i !== -1) resolve({ hijo, ...JSON.parse(salida.slice(0, i)) })
    })
    hijo.on('exit', (c) => reject(new Error(`salió con ${c}`)))
  })
}

function pedir(url, { metodo = 'GET', cabeceras = {} } = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(url)
    const req = http.request({ host: u.hostname, port: u.port, path: u.pathname + u.search, method: metodo, headers: cabeceras }, (res) => {
      const trozos = []
      res.on('data', (d) => trozos.push(d))
      res.on('end', () => resolve({ estado: res.statusCode, cabeceras: res.headers, cuerpo: Buffer.concat(trozos) }))
    })
    req.on('error', reject)
    req.end()
  })
}

test('el servidor de pega cumple la seguridad del contrato (§2)', async () => {
  const s = await arrancar(['--proyecto', p.proyecto, '--estado', p.estado, '--origen', 'talos://ventana'])
  try {
    assert.match(s.clave, /^[0-9a-f]{64}$/)
    assert.match(s.url, /^http:\/\/127\.0\.0\.1:\d+$/)
    const k = { authorization: `Bearer ${s.clave}` }
    const cod = async (ruta, o) => {
      const r = await pedir(s.url + ruta, o)
      return r.estado === 204 ? 204 : `${r.estado} ${JSON.parse(r.cuerpo).codigo ?? 'ok'}`
    }
    assert.equal(await cod('/api/v1/salud', { cabeceras: { ...k, host: 'otra.cosa' } }), '403 host_no_permitido')
    assert.equal(await cod('/api/v1/salud', { cabeceras: { ...k, origin: 'https://malo.example' } }), '403 origen_no_permitido')
    assert.equal(await cod('/api/v1/salud', {}), '401 sin_clave')
    assert.equal(await cod(`/api/v1/salud?clave=${s.clave}`, {}), '401 sin_clave')
    assert.equal(await cod('/api/v1/salud', { cabeceras: { authorization: `Bearer ${'0'.repeat(64)}` } }), '401 sin_clave')
    assert.equal(await cod('/api/v1/salud', { metodo: 'POST', cabeceras: k }), '405 metodo_no_permitido')
    assert.equal(await cod('/api/v1/salud', { metodo: 'OPTIONS', cabeceras: { origin: 'talos://ventana' } }), 204)
    const ok = await pedir(s.url + '/api/v1/salud', { cabeceras: { ...k, origin: 'talos://ventana' } })
    assert.equal(ok.cabeceras['access-control-allow-origin'], 'talos://ventana')
    assert.equal(ok.cabeceras['cache-control'], 'no-store')
    // Una malla solo se sirve si se dio antes en un conjunto.
    const c = JSON.parse((await pedir(s.url + '/api/v1/proyecto', { cabeceras: k })).cuerpo)
    assert.equal(c.conjuntos.length, 2)
    const idBase = lector.sha256(readFileSync(path.join(p.proyecto, 'piezas/base.stl')))
    assert.equal(await cod(`/api/v1/mallas/${idBase}`, { cabeceras: k }), '404 no_existe')
    await pedir(s.url + '/api/v1/conjuntos/banco', { cabeceras: k })
    const m = await pedir(s.url + `/api/v1/mallas/${idBase}`, { cabeceras: k })
    assert.equal(m.estado, 200)
    assert.equal(m.cabeceras['content-type'], 'model/stl')
    assert.equal(m.cabeceras.etag, `"${idBase}"`)
    assert.equal(m.cuerpo.byteLength, 84 + 50 * 12)
    assert.equal(await cod('/api/v1/conjuntos/no_hay', { cabeceras: k }), '404 no_existe')
    assert.equal(await cod('/api/v1/recibos?conjunto=..%2Fx', { cabeceras: k }), '404 no_existe')
  } finally {
    s.hijo.kill('SIGTERM')
  }
})

test('las simulaciones (§9): la lista de «banco» trae las tres buenas, avisa de la rota y sus datos solo se dan tras la lista', async () => {
  const s = await arrancar(['--proyecto', p.proyecto, '--estado', p.estado])
  try {
    const k = { authorization: `Bearer ${s.clave}` }
    const idVert = lector.sha256(readFileSync(path.join(p.proyecto, 'simulaciones/tapa_tensiones/vertices.f32')))
    assert.equal((await pedir(s.url + `/api/v1/datos/${idVert}`, { cabeceras: k })).estado, 404)
    const r = await pedir(s.url + '/api/v1/simulaciones?conjunto=banco', { cabeceras: k })
    assert.equal(r.estado, 200)
    const l = JSON.parse(r.cuerpo)
    assert.equal(l.formato, 'talos-ventana-simulaciones/1')
    assert.deepEqual(l.simulaciones.map((x) => x.id), ['aire_demo', 'tapa_tal_cual', 'tapa_tensiones'])
    assert.deepEqual(l.avisos.map((a) => `${a.codigo}:${a.ruta}`), ['simulacion_ilegible:simulaciones/rota/simulacion.json'])
    const tapa = l.simulaciones[2]
    // La «tal cual» (§9.8): presentación y cargas tal cual; el apoyo, con la huella y los bytes de su fichero.
    const tc = l.simulaciones[1]
    assert.equal(tc.presentacion.deformada.factor, 300)
    // Lo que el servidor no conoce de la presentación también pasa tal cual (F1: deja cambiar la fuerza).
    assert.deepEqual(tc.presentacion.reescalar_carga, { lineal: true, min: 1, max: 50 })
    assert.deepEqual(tc.cargas.map((c) => [c.punto, c.vector, c.unidad]), [[[20, 0, 0], [0, 0, 10], 'N']])
    const emp = readFileSync(path.join(p.proyecto, 'simulaciones/tapa_tal_cual/empotrado.u8'))
    assert.deepEqual(tc.apoyos, [{ tipo: 'empotrado', vertices: { id: lector.sha256(emp), bytes: tc.malla.n_vertices }, texto: 'borde x = −20 empotrado (supuesto)' }])
    assert.equal(tapa.presentacion, undefined)
    assert.equal(tapa.al_dia, true)
    assert.equal(tapa.malla.vertices.id, idVert)
    assert.equal(tapa.malla.vertices.bytes, tapa.malla.n_vertices * 12)
    assert.equal(l.simulaciones[0].al_dia, null)
    const d = await pedir(s.url + `/api/v1/datos/${idVert}`, { cabeceras: k })
    assert.equal(d.estado, 200)
    assert.equal(lector.sha256(d.cuerpo), idVert)
    const png = await pedir(s.url + `/api/v1/datos/${l.simulaciones[0].imagenes[0].datos.id}`, { cabeceras: k })
    assert.equal(png.cabeceras['content-type'], 'image/png')
    // El otro conjunto no tiene simulaciones (pero sí ve el aviso de la rota, que no dice de qué conjunto es).
    const otro = JSON.parse((await pedir(s.url + '/api/v1/simulaciones?conjunto=sin_piezas', { cabeceras: k })).cuerpo)
    assert.deepEqual(otro.simulaciones, [])
    assert.equal(otro.avisos.length, 1)
    assert.equal((await pedir(s.url + '/api/v1/simulaciones?conjunto=no_hay', { cabeceras: k })).estado, 404)
  } finally {
    s.hijo.kill('SIGTERM')
  }
})

test('el servidor de pega muere con 0 cuando se le cierra la entrada', async () => {
  const s = await arrancar(['--proyecto', p.proyecto])
  const codigo = new Promise((r) => s.hijo.on('exit', (c) => r(c)))
  s.hijo.stdin.end()
  assert.equal(await codigo, 0)
})

test('el servidor de pega no arranca con una configuración inválida y sale con 2', async () => {
  for (const args of [['--proyecto', path.join(tmp, 'no-existe')], ['--proyecto', p.proyecto, '--estado', path.join(p.proyecto, 'piezas')]]) {
    await assert.rejects(arrancar(args), /salió con 2/)
  }
})
