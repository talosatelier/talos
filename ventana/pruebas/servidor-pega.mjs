#!/usr/bin/env node
// Servidor de pega: cumple el contrato ventana-api-v1 (solo lectura) para probar la página sin el servidor de verdad.
//
//   node pruebas/servidor-pega.mjs --proyecto <carpeta> [--estado <carpeta>] [--origen <origen>]… [--puerto <n>]
//   node pruebas/servidor-pega.mjs --instantanea <carpeta> [--origen <origen>]… [--puerto <n>]
//
// Con --instantanea sirve las respuestas guardadas por `instantanea.mjs` (sin eventos de cambio, solo latidos).
// Solo para pruebas: TALOS_PEGA_CLAVE fija la clave (para simular que vuelve a arrancar con la misma).

import { randomBytes, timingSafeEqual } from 'node:crypto'
import { createReadStream, existsSync, promises as fs, statSync, watch } from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import * as lector from './contrato/lector.mjs'

const VERSION = '0.1.0-pega'
const AQUI = path.dirname(fileURLToPath(import.meta.url))

function argumentos(argv) {
  const a = { origenes: [], puerto: 0 }
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i]
    const v = argv[i + 1]
    if (k === '--proyecto') { a.proyecto = v; i++ }
    else if (k === '--estado') { a.estado = v; i++ }
    else if (k === '--origen') { a.origenes.push(v); i++ }
    else if (k === '--puerto') { a.puerto = Number(v); i++ }
    else if (k === '--instantanea') { a.instantanea = v; i++ }
    else { a.error = `unknown argument: ${k}` }
  }
  return a
}

function salirMal(texto) {
  process.stderr.write(`${texto}\n`)
  process.exit(2)
}

const a = argumentos(process.argv.slice(2))
if (a.error) salirMal(a.error)
if (!Number.isInteger(a.puerto) || a.puerto < 0 || a.puerto > 65535) salirMal('The port is not valid.')

let cfg = null
let foto = null
if (a.instantanea) {
  if (!existsSync(path.join(a.instantanea, 'salud.json'))) salirMal('The snapshot folder has no salud.json.')
  foto = a.instantanea
} else {
  if (!a.proyecto) salirMal('`--proyecto <folder>` is missing.')
  const dirOk = (d) => { try { return statSync(d).isDirectory() } catch { return false } }
  if (!dirOk(a.proyecto)) salirMal(`The project folder does not exist: ${a.proyecto}`)
  if (a.estado !== undefined && !dirOk(a.estado)) salirMal(`The state folder does not exist: ${a.estado}`)
  const p = path.resolve(a.proyecto)
  const e = a.estado ? path.resolve(a.estado) : null
  if (e && (e.startsWith(p + path.sep) || p.startsWith(e + path.sep) || e === p)) salirMal('The state folder cannot be inside the project, or the other way round.')
  cfg = { proyecto: p, estado: e, ordenes: lector.ordenesDeclaradas(path.resolve(AQUI, '../../contratos/ordenes')) }
}

const clave = process.env.TALOS_PEGA_CLAVE && /^[0-9a-f]{64}$/.test(process.env.TALOS_PEGA_CLAVE)
  ? process.env.TALOS_PEGA_CLAVE
  : randomBytes(32).toString('hex')
const mallas = new Map() // id → fichero, solo de los dados en §4.3
const datosDados = new Map() // id → fichero, solo de los dados en §9.3
const recibosDados = new Set()
const clientes = new Set()

function json(res, estado, cuerpo, cabeceras = {}) {
  const b = Buffer.from(JSON.stringify(cuerpo))
  res.writeHead(estado, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': b.byteLength, 'Cache-Control': 'no-store', ...cabeceras })
  res.end(b)
}

function error(res, estado, codigo, texto, cab) {
  json(res, estado, { formato: 'talos-ventana-error/1', codigo, texto }, cab)
}

function claveBuena(cabecera) {
  const m = /^Bearer ([0-9a-f]{64})$/.exec(cabecera ?? '')
  if (!m) return false
  return timingSafeEqual(Buffer.from(m[1]), Buffer.from(clave))
}

async function deFoto(rel) {
  try {
    return JSON.parse(await fs.readFile(path.join(foto, rel), 'utf8'))
  } catch {
    throw new lector.ErrorContrato(404, 'no_existe', 'It is not in the snapshot.')
  }
}

const servidor = http.createServer(async (req, res) => {
  const puerto = servidor.address().port
  const url = new URL(req.url, 'http://x')
  if (!url.pathname.startsWith('/api/')) return error(res, 404, 'no_existe', 'It does not exist.')
  const host = req.headers.host
  if (host !== `127.0.0.1:${puerto}` && host !== `localhost:${puerto}`) return error(res, 403, 'host_no_permitido', 'Request not allowed.')
  const origen = req.headers.origin
  const cors = {}
  if (origen !== undefined) {
    if (!a.origenes.includes(origen)) return error(res, 403, 'origen_no_permitido', 'Request not allowed.')
    cors['Access-Control-Allow-Origin'] = origen
    cors.Vary = 'Origin'
  }
  if (req.method === 'OPTIONS') {
    res.writeHead(204, { ...cors, 'Access-Control-Allow-Headers': 'authorization', 'Access-Control-Allow-Methods': 'GET', Vary: 'Origin' })
    return res.end()
  }
  if (!claveBuena(req.headers.authorization)) return error(res, 401, 'sin_clave', 'The key is missing or wrong.', cors)
  if (req.method !== 'GET') return error(res, 405, 'metodo_no_permitido', 'This version only reads.', cors)
  const p = url.pathname
  try {
    let m
    if (p === '/api/v1/salud') {
      return json(res, 200, foto ? await deFoto('salud.json') : lector.salud(cfg, VERSION), cors)
    }
    if (p === '/api/v1/proyecto') {
      return json(res, 200, foto ? await deFoto('proyecto.json') : await lector.proyecto(cfg), cors)
    }
    if ((m = /^\/api\/v1\/conjuntos\/([^/]+)$/.exec(p))) {
      const id = decodeURIComponent(m[1])
      if (foto) {
        if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new lector.ErrorContrato(404, 'no_existe', 'That assembly does not exist.')
        const c = await deFoto(`conjuntos/${id}.json`)
        for (const pz of c.piezas) if (pz.malla.disponible) mallas.set(pz.malla.id, path.join(foto, 'mallas', `${pz.malla.id}.stl`))
        return json(res, 200, c, cors)
      }
      return json(res, 200, await lector.conjunto(cfg, id, mallas), cors)
    }
    if (p === '/api/v1/recibos') {
      const id = url.searchParams.get('conjunto') ?? ''
      if (foto) {
        if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new lector.ErrorContrato(404, 'no_existe', 'That assembly does not exist.')
        const r = await deFoto(`recibos-de/${id}.json`)
        for (const x of r.recibos) recibosDados.add(x.id)
        return json(res, 200, r, cors)
      }
      return json(res, 200, await lector.recibosDe(cfg, id, recibosDados), cors)
    }
    if ((m = /^\/api\/v1\/recibos\/([0-9a-f]{64})$/.exec(p))) {
      if (!recibosDados.has(m[1])) throw new lector.ErrorContrato(404, 'no_existe', 'That result does not exist.')
      return json(res, 200, foto ? await deFoto(`recibos/${m[1]}.json`) : await lector.recibo(cfg, m[1]), cors)
    }
    if ((m = /^\/api\/v1\/mallas\/([0-9a-f]{64})$/.exec(p))) {
      const f = mallas.get(m[1])
      if (!f) throw new lector.ErrorContrato(404, 'no_existe', 'That mesh does not exist.')
      let st
      try {
        st = await fs.stat(f)
      } catch {
        throw new lector.ErrorContrato(404, 'no_existe', 'That mesh is no longer there.')
      }
      res.writeHead(200, {
        ...cors, 'Content-Type': 'model/stl', 'Content-Length': st.size, ETag: `"${m[1]}"`,
        'Cache-Control': 'private, max-age=31536000, immutable',
      })
      return createReadStream(f).pipe(res)
    }
    // §9. Con --instantanea no hay simulaciones guardadas: 404, como un servidor sin estas rutas (§9.5).
    if (p === '/api/v1/simulaciones') {
      if (foto) throw new lector.ErrorContrato(404, 'no_existe', 'It is not in the snapshot.')
      return json(res, 200, await lector.simulacionesDe(cfg, url.searchParams.get('conjunto') ?? '', datosDados), cors)
    }
    if ((m = /^\/api\/v1\/datos\/([0-9a-f]{64})$/.exec(p))) {
      const f = datosDados.get(m[1])
      if (!f) throw new lector.ErrorContrato(404, 'no_existe', 'That data does not exist.')
      let b
      try {
        b = await fs.readFile(f)
      } catch {
        throw new lector.ErrorContrato(404, 'no_existe', 'That data is no longer there.')
      }
      if (lector.sha256(b) !== m[1]) throw new lector.ErrorContrato(404, 'no_existe', 'That data has changed: ask for the list again.')
      res.writeHead(200, {
        ...cors, 'Content-Type': b.subarray(0, 4).toString('latin1') === '\x89PNG' ? 'image/png' : 'application/octet-stream',
        'Content-Length': b.byteLength, 'Cache-Control': 'private, max-age=31536000, immutable',
      })
      return res.end(b)
    }
    if (p === '/api/v1/eventos') {
      res.writeHead(200, { ...cors, 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' })
      res.write(': talos-ventana\n\n')
      clientes.add(res)
      req.on('close', () => clientes.delete(res))
      return
    }
    return error(res, 404, 'no_existe', 'It does not exist.', cors)
  } catch (e) {
    if (e instanceof lector.ErrorContrato) return error(res, e.estado, e.codigo, e.texto ?? e.message, cors)
    process.stderr.write(`internal: ${e?.stack ?? e}\n`)
    return error(res, 500, 'interno', 'Something failed inside the server.', cors)
  }
})

function emitir(evento, datos) {
  const t = `event: ${evento}\ndata: ${JSON.stringify(datos)}\n\n`
  for (const c of clientes) c.write(t)
}

setInterval(() => emitir('latido', {}), 15000).unref()

if (cfg) {
  // Cambios del proyecto: una ráfaga → un evento, 300 ms tras el último cambio y nunca más de 2 s tras el primero.
  let pendientes = new Set()
  let primero = 0
  let temporizador = null
  const soltar = () => {
    temporizador = null
    const rutas = [...pendientes].sort()
    pendientes = new Set()
    if (rutas.length) emitir('cambio', { rutas })
  }
  watch(cfg.proyecto, { recursive: true }, (_tipo, nombre) => {
    if (!nombre) return
    const rel = String(nombre).split(path.sep).join('/')
    if (rel.split('/').some((p) => p.startsWith('.') || p === '__pycache__')) return
    const ahora = Date.now()
    if (pendientes.size === 0) primero = ahora
    pendientes.add(rel)
    if (temporizador) clearTimeout(temporizador)
    const espera = Math.max(0, Math.min(300, primero + 2000 - ahora))
    temporizador = setTimeout(soltar, espera)
  })
    // Al preparar un proyecto hay carpetas que se ponen y se quitan enseguida: Node falla al ir a mirarlas, y sin oyente se cae.
    .on('error', (e) => { if (e.code !== 'ENOENT') throw e })
  // Lo mismo, pero sin pasar por ese oyente: al entrar en una carpeta nueva, Node (Linux) se pone a mirar cada fichero suyo, y si
  // la carpeta ya se ha ido (las temporales `.<id>.<pid>` del generador, que se renombran enseguida) lanza ENOENT o EACCES desde
  // dentro de su propio aviso. Sin esto el servidor se cae, la app lo rearranca y recarga la página, y la prueba pierde lo que
  // tenía abierto. Cualquier otro error sigue tirando el servidor, como antes.
  process.on('uncaughtException', (e) => {
    if (e?.syscall === 'watch' && (e.code === 'ENOENT' || e.code === 'EACCES')) return
    process.stderr.write(`${e?.stack ?? e}\n`)
    process.exit(1)
  })
}

servidor.on('error', (e) => salirMal(`Cannot listen: ${e.message}`))
servidor.listen(a.puerto, '127.0.0.1', () => {
  const puerto = servidor.address().port
  process.stdout.write(JSON.stringify({ formato: 'talos-ventana-arranque/1', url: `http://127.0.0.1:${puerto}`, clave, version: VERSION, pid: process.pid }) + '\n')
})

const acabar = () => {
  for (const c of clientes) c.destroy()
  servidor.close()
  process.exit(0)
}
process.stdin.on('end', acabar)
process.stdin.on('close', acabar)
process.stdin.resume()
process.on('SIGTERM', acabar)
process.on('SIGINT', acabar)
