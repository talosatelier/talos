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
const CONTRATOS = path.resolve(AQUI, '../../../contracts')
const esquema = (n) => JSON.parse(readFileSync(path.join(CONTRATOS, n), 'utf8'))

const tmp = mkdtempSync(path.join(tmpdir(), 'talos-ventana-'))
test.after(() => rmSync(tmp, { recursive: true, force: true }))
const p = crearProyecto(path.join(tmp, 'a'), 'completo')
const cfg = { proyecto: p.proyecto, estado: p.estado, ordenes: lector.ordenesDeclaradas(path.join(CONTRATOS, 'commands')) }

test('los recibos, el conjunto y la ficha sintéticos cumplen los esquemas de contracts/', () => {
  const ajv = new Ajv2020({ strict: false, allErrors: true })
  const recibo = ajv.compile(esquema('receipt.schema.json'))
  for (const [k, f] of Object.entries(p.ficheros)) {
    const r = JSON.parse(readFileSync(path.join(p.proyecto, f), 'utf8'))
    // Los de `fueraDelEsquema` lo están a propósito (p. ej. sin `contexto.generado`) y tienen que fallar el esquema.
    if (p.fueraDelEsquema.includes(k)) assert.equal(recibo(r), false, `${k} debía estar fuera del esquema`)
    else assert.ok(recibo(r), `${k}: ${JSON.stringify(recibo.errors)}`)
  }
  const conjunto = ajv.compile(esquema('assembly.schema.json'))
  assert.ok(conjunto(p.conjunto), JSON.stringify(conjunto.errors))
  const ficha = ajv.compile(esquema('datasheet.schema.json'))
  const f = JSON.parse(readFileSync(path.join(p.proyecto, 'datasheets/motor.json'), 'utf8'))
  assert.ok(ficha(f), JSON.stringify(ficha.errors))
})

test('el proyecto lista los conjuntos de la raíz y avisa del JSON roto y del nombre no válido', async () => {
  const r = await lector.proyecto(cfg)
  assert.deepEqual(r.assemblies.map((c) => c.id), ['banco', 'sin_piezas'])
  assert.deepEqual(r.assemblies[0], { ...r.assemblies[0], parts: 3, components: 1, joints: 1, connections: 4 })
  assert.deepEqual(r.warnings.map((a) => a.code).sort(), ['invalid_name', 'unreadable_json'])
})

test('las piezas dicen de dónde sale su malla o por qué no la hay', async () => {
  const mallas = new Map()
  const c = await lector.conjunto(cfg, 'banco', mallas)
  const [base, tapa, soporte] = c.parts
  assert.equal(base.mesh.origin, 'stl_solid')
  assert.equal(base.mesh.triangles, 12)
  assert.equal(tapa.mesh.origin, 'measure')
  assert.equal(tapa.mesh.tolerance_mm, 0.01)
  assert.equal(soporte.mesh.available, false)
  assert.equal(soporte.mesh.reason, 'not_measured')
  assert.equal(mallas.size, 2)
  assert.ok('datasheet' in c.datasheets['datasheets/motor.json'])
})

test('sin estado, la pieza STEP no tiene malla y el motivo es no_state_folder', async () => {
  const c = await lector.conjunto({ ...cfg, estado: null }, 'banco', new Map())
  assert.equal(c.parts[1].mesh.reason, 'no_state_folder')
  assert.equal(c.parts[0].mesh.available, true)
})

test('los recibos salen en el orden del contrato, con caducado, cotejo y versión de hoy', async () => {
  const r = await lector.recibosDe(cfg, 'banco', new Set())
  const filas = r.receipts.map((x) => `${x.command}:${x.target.type === 'part' ? x.target.part : 'assembly'}:${x.up_to_date ? 'up_to_date' : 'out_of_date'}:${x.cross_check}`)
  assert.deepEqual(filas, [
    'prints:base:out_of_date:published',
    'prints:tapa:up_to_date:published',
    'measure:tapa:up_to_date:published',
    'measure:tapa:out_of_date:published',
    'fits:assembly:up_to_date:no_job',
    'fits:assembly:out_of_date:published',
    'simulate:assembly:up_to_date:published',
    'simulate:assembly:out_of_date:published',
    'holds:assembly:up_to_date:no_job',
    'holds:assembly:up_to_date:published',
  ])
  // El que no trae `contexto.generado` sale con generado null (como el servidor de verdad, contrato §7.1).
  assert.equal(r.receipts.find((x) => x.command === 'prints' && x.target.part === 'tapa').generated_at, null)
  const encaja = r.receipts.find((x) => x.command === 'fits')
  assert.equal(encaja.command_version, '0.4.0')
  assert.equal(encaja.version_now, '0.5.2')
  assert.deepEqual(r.missing.map((f) => `${f.command}:${f.target.part ?? 'assembly'}`), [
    'prints:base', 'prints:soporte', 'measure:base', 'measure:soporte',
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
  const s = await arrancar(['--project', p.proyecto, '--state', p.estado, '--origin', 'talos://ventana'])
  try {
    assert.match(s.key, /^[0-9a-f]{64}$/)
    assert.match(s.url, /^http:\/\/127\.0\.0\.1:\d+$/)
    const k = { authorization: `Bearer ${s.key}` }
    const cod = async (ruta, o) => {
      const r = await pedir(s.url + ruta, o)
      return r.estado === 204 ? 204 : `${r.estado} ${JSON.parse(r.cuerpo).code ?? 'ok'}`
    }
    assert.equal(await cod('/api/v1/health', { cabeceras: { ...k, host: 'otra.cosa' } }), '403 host_not_allowed')
    assert.equal(await cod('/api/v1/health', { cabeceras: { ...k, origin: 'https://malo.example' } }), '403 origin_not_allowed')
    assert.equal(await cod('/api/v1/health', {}), '401 no_key')
    assert.equal(await cod(`/api/v1/health?key=${s.key}`, {}), '401 no_key')
    assert.equal(await cod('/api/v1/health', { cabeceras: { authorization: `Bearer ${'0'.repeat(64)}` } }), '401 no_key')
    assert.equal(await cod('/api/v1/health', { metodo: 'POST', cabeceras: k }), '405 method_not_allowed')
    assert.equal(await cod('/api/v1/health', { metodo: 'OPTIONS', cabeceras: { origin: 'talos://ventana' } }), 204)
    const ok = await pedir(s.url + '/api/v1/health', { cabeceras: { ...k, origin: 'talos://ventana' } })
    assert.equal(ok.cabeceras['access-control-allow-origin'], 'talos://ventana')
    assert.equal(ok.cabeceras['cache-control'], 'no-store')
    // Una malla solo se sirve si se dio antes en un conjunto.
    const c = JSON.parse((await pedir(s.url + '/api/v1/project', { cabeceras: k })).cuerpo)
    assert.equal(c.assemblies.length, 2)
    const idBase = lector.sha256(readFileSync(path.join(p.proyecto, 'parts/base.stl')))
    assert.equal(await cod(`/api/v1/meshes/${idBase}`, { cabeceras: k }), '404 not_found')
    await pedir(s.url + '/api/v1/assemblies/banco', { cabeceras: k })
    const m = await pedir(s.url + `/api/v1/meshes/${idBase}`, { cabeceras: k })
    assert.equal(m.estado, 200)
    assert.equal(m.cabeceras['content-type'], 'model/stl')
    assert.equal(m.cabeceras.etag, `"${idBase}"`)
    assert.equal(m.cuerpo.byteLength, 84 + 50 * 12)
    assert.equal(await cod('/api/v1/assemblies/no_hay', { cabeceras: k }), '404 not_found')
    assert.equal(await cod('/api/v1/receipts?assembly=..%2Fx', { cabeceras: k }), '404 not_found')
  } finally {
    s.hijo.kill('SIGTERM')
  }
})

test('las simulaciones (§9): la lista de «banco» trae las tres buenas, avisa de la rota y sus datos solo se dan tras la lista', async () => {
  const s = await arrancar(['--project', p.proyecto, '--state', p.estado])
  try {
    const k = { authorization: `Bearer ${s.key}` }
    const idVert = lector.sha256(readFileSync(path.join(p.proyecto, 'simulations/tapa_tensiones/vertices.f32')))
    assert.equal((await pedir(s.url + `/api/v1/data/${idVert}`, { cabeceras: k })).estado, 404)
    const r = await pedir(s.url + '/api/v1/simulations?assembly=banco', { cabeceras: k })
    assert.equal(r.estado, 200)
    const l = JSON.parse(r.cuerpo)
    assert.equal(l.format, 'talos-app-simulations/1')
    assert.deepEqual(l.simulations.map((x) => x.id), ['aire_demo', 'tapa_tal_cual', 'tapa_tensiones'])
    assert.deepEqual(l.warnings.map((a) => `${a.code}:${a.path}`), ['unreadable_simulation:simulations/rota/simulation.json'])
    const tapa = l.simulations[2]
    // La «tal cual» (§9.8): presentación y cargas tal cual; el apoyo, con la huella y los bytes de su fichero.
    const tc = l.simulations[1]
    assert.equal(tc.presentation.deformed.factor, 300)
    // Lo que el servidor no conoce de la presentación también pasa tal cual (F1: deja cambiar la fuerza).
    assert.deepEqual(tc.presentation.rescale_load, { linear: true, min: 1, max: 50 })
    assert.deepEqual(tc.loads.map((c) => [c.point, c.vector, c.unit]), [[[20, 0, 0], [0, 0, 10], 'N']])
    const emp = readFileSync(path.join(p.proyecto, 'simulations/tapa_tal_cual/fixed.u8'))
    assert.deepEqual(tc.support_points, [{ type: 'fixed', vertices: { id: lector.sha256(emp), bytes: tc.mesh.n_vertices }, text: 'borde x = −20 empotrado (supuesto)' }])
    assert.equal(tapa.presentation, undefined)
    assert.equal(tapa.up_to_date, true)
    assert.equal(tapa.mesh.vertices.id, idVert)
    assert.equal(tapa.mesh.vertices.bytes, tapa.mesh.n_vertices * 12)
    assert.equal(l.simulations[0].up_to_date, null)
    const d = await pedir(s.url + `/api/v1/data/${idVert}`, { cabeceras: k })
    assert.equal(d.estado, 200)
    assert.equal(lector.sha256(d.cuerpo), idVert)
    const png = await pedir(s.url + `/api/v1/data/${l.simulations[0].images[0].data.id}`, { cabeceras: k })
    assert.equal(png.cabeceras['content-type'], 'image/png')
    // El otro conjunto no tiene simulaciones (pero sí ve el aviso de la rota, que no dice de qué conjunto es).
    const otro = JSON.parse((await pedir(s.url + '/api/v1/simulations?assembly=sin_piezas', { cabeceras: k })).cuerpo)
    assert.deepEqual(otro.simulations, [])
    assert.equal(otro.warnings.length, 1)
    assert.equal((await pedir(s.url + '/api/v1/simulations?assembly=no_hay', { cabeceras: k })).estado, 404)
  } finally {
    s.hijo.kill('SIGTERM')
  }
})

test('el servidor de pega muere con 0 cuando se le cierra la entrada', async () => {
  const s = await arrancar(['--project', p.proyecto])
  const codigo = new Promise((r) => s.hijo.on('exit', (c) => r(c)))
  s.hijo.stdin.end()
  assert.equal(await codigo, 0)
})

test('el servidor de pega no arranca con una configuración inválida y sale con 2', async () => {
  for (const args of [['--project', path.join(tmp, 'no-existe')], ['--project', p.proyecto, '--state', path.join(p.proyecto, 'parts')]]) {
    await assert.rejects(arrancar(args), /salió con 2/)
  }
})
