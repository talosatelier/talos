// Una lectura del contrato ventana-api-v1 en Node, para el servidor de pega y la instantánea. Es independiente del
// servidor de verdad (Rust): sirve para probar la página sin él y para compararlo con él después.
// Solo lee. No interpreta `datos` de un recibo salvo `datos.malla` de `medir`, para localizar la malla (§4.3).

import { createHash } from 'node:crypto'
import { promises as fs, readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'
import { mismoContenido } from './canonico.mjs'

export const ORDEN_FIJO = ['prints', 'measure', 'fits', 'simulate', 'holds']
const RE_ID_CONJUNTO = /^[A-Za-z0-9_-]+$/
const RE_HEX64 = /^[0-9a-f]{64}$/

export class ErrorContrato extends Error {
  constructor(estado, codigo, texto) {
    super(texto)
    this.estado = estado
    this.codigo = codigo
  }
}

export function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex')
}

/** Las órdenes declaradas en `contracts/commands/*.json` del repo (nombre y versión de hoy). */
export function ordenesDeclaradas(carpetaContratos) {
  try {
    return readdirSync(carpetaContratos)
      .filter((f) => f.endsWith('.json'))
      .sort()
      .map((f) => JSON.parse(readFileSync(path.join(carpetaContratos, f), 'utf8')))
      .filter((d) => typeof d.name === 'string' && typeof d.version === 'string')
      .map((d) => ({ command: d.name, version: d.version }))
  } catch (e) {
    process.stderr.write(`warning: the declared commands in ${carpetaContratos} cannot be read: ${e}\n`)
    return []
  }
}

/** Una ruta escrita dentro de un fichero del proyecto es un dato sin confianza (§2). */
export async function rutaSegura(base, ruta) {
  if (typeof ruta !== 'string' || ruta === '' || ruta.includes('\\') || ruta.includes('\0')) return null
  if (path.isAbsolute(ruta) || /^[A-Za-z][A-Za-z0-9+.-]*:/.test(ruta) || ruta.startsWith('~')) return null
  if (ruta.split('/').some((p) => p === '..')) return null
  const completa = path.join(base, ruta)
  let real
  try {
    real = await fs.realpath(completa)
  } catch {
    // No existe: se acepta la ruta (así se puede decir «no existe»), pero solo si su carpeta cae dentro.
    try {
      const padre = await fs.realpath(path.dirname(completa))
      const baseReal = await fs.realpath(base)
      return padre === baseReal || padre.startsWith(baseReal + path.sep) ? completa : null
    } catch {
      return completa
    }
  }
  const baseReal = await fs.realpath(base)
  return real === baseReal || real.startsWith(baseReal + path.sep) ? real : null
}

async function huellaDe(base, ruta) {
  const f = await rutaSegura(base, ruta)
  if (!f) return { valida: false, exists: false, sha256: null, bytes: null }
  try {
    const st = await fs.stat(f)
    if (!st.isFile()) return { valida: true, exists: false, sha256: null, bytes: null, file: f }
    const b = await fs.readFile(f)
    return { valida: true, exists: true, sha256: sha256(b), bytes: b.byteLength, file: f }
  } catch {
    return { valida: true, exists: false, sha256: null, bytes: null, file: f }
  }
}

async function leerJson(f) {
  const b = await fs.readFile(f)
  return { bytes: b, json: JSON.parse(b.toString('utf8')) }
}

export function salud(cfg, version) {
  return {
    format: 'talos-app-health/1',
    version,
    project: { name: path.basename(cfg.proyecto), folder: cfg.proyecto },
    state: cfg.estado ? { folder: cfg.estado } : null,
    commands: cfg.ordenes,
  }
}

/** Los conjuntos de la raíz del proyecto (§4.2). */
export async function proyecto(cfg) {
  let nombres
  try {
    nombres = await fs.readdir(cfg.proyecto, { withFileTypes: true })
  } catch {
    throw new ErrorContrato(500, 'unreadable_project', 'The project folder can no longer be read.')
  }
  const conjuntos = []
  const avisos = []
  for (const d of nombres.filter((x) => x.isFile() && x.name.endsWith('.json')).sort((a, b) => (a.name < b.name ? -1 : 1))) {
    const f = path.join(cfg.proyecto, d.name)
    let j
    try {
      j = (await leerJson(f)).json
    } catch {
      avisos.push({ code: 'unreadable_json', path: d.name, text: `“${d.name}” cannot be read as JSON.` })
      continue
    }
    if (j?.format !== 'talos-assembly/1') continue
    const id = d.name.slice(0, -5)
    if (!RE_ID_CONJUNTO.test(id)) {
      avisos.push({ code: 'invalid_name', path: d.name, text: `“${d.name}” is an assembly, but its name can only have letters without accents, digits, “-” and “_”.` })
      continue
    }
    const b = await fs.readFile(f)
    const n = (x) => (Array.isArray(x) ? x.length : 0)
    conjuntos.push({
      id, path: d.name, name: typeof j.name === 'string' ? j.name : id, sha256: sha256(b),
      parts: n(j.parts), components: n(j.components), joints: n(j.joints), connections: n(j.connections),
    })
  }
  conjuntos.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
  return { format: 'talos-app-project/1', name: path.basename(cfg.proyecto), folder: cfg.proyecto, assemblies: conjuntos, warnings: avisos }
}

async function leerConjuntoJson(cfg, id) {
  if (!RE_ID_CONJUNTO.test(id)) throw new ErrorContrato(404, 'not_found', 'That assembly does not exist.')
  const f = path.join(cfg.proyecto, `${id}.json`)
  let bytes, json
  try {
    ;({ bytes, json } = await leerJson(f))
  } catch {
    throw new ErrorContrato(404, 'not_found', 'That assembly does not exist or can no longer be read.')
  }
  if (json?.format !== 'talos-assembly/1') throw new ErrorContrato(404, 'not_found', 'That file is no longer an assembly.')
  return { path: `${id}.json`, bytes, json }
}

/** Todos los recibos del proyecto (`receipts/` con subcarpetas), leídos una vez. */
export async function todosLosRecibos(cfg) {
  const base = path.join(cfg.proyecto, 'receipts')
  const salida = []
  async function recorrer(dir) {
    let ds
    try {
      ds = await fs.readdir(dir, { withFileTypes: true })
    } catch {
      return
    }
    for (const d of ds.sort((a, b) => (a.name < b.name ? -1 : 1))) {
      const f = path.join(dir, d.name)
      if (d.isDirectory()) await recorrer(f)
      else if (d.isFile() && d.name.endsWith('.json')) {
        try {
          const { bytes, json } = await leerJson(f)
          if (json?.format !== 'talos-receipt/1' || !Array.isArray(json.inputs)) continue
          salida.push({ path: path.relative(cfg.proyecto, f).split(path.sep).join('/'), bytes, json, id: sha256(bytes) })
        } catch {
          process.stderr.write(`warning: ${f} cannot be read as a receipt; skipped\n`)
        }
      }
    }
  }
  await recorrer(base)
  return salida
}

async function cotejo(cfg, r) {
  if (!cfg.estado) return 'no_state_folder'
  const idt = r.json.job_id
  if (typeof idt !== 'string' || !RE_HEX64.test(idt)) return 'no_job'
  try {
    const pub = await fs.readFile(path.join(cfg.estado, 'jobs', idt, 'receipt.json'))
    return mismoContenido(pub, r.bytes) ? 'published' : 'different'
  } catch {
    return 'no_job'
  }
}

/** La malla de una pieza (§4.3), con el fichero que hay detrás si está disponible. */
async function mallaDePieza(cfg, pieza, solido, recibos, cotejos) {
  if (!solido.exists) {
    return { mesh: { available: false, reason: 'solid_not_found', text: 'The file with this part\'s solid does not exist.' } }
  }
  if (solido.type === 'stl') {
    const st = await fs.stat(solido.file)
    const fh = await fs.open(solido.file)
    const cab = Buffer.alloc(4)
    try {
      if (st.size >= 84) await fh.read(cab, 0, 4, 80)
    } finally {
      await fh.close()
    }
    const n = cab.readUInt32LE(0)
    if (st.size < 84 || 84 + 50 * n !== st.size) {
      return { mesh: { available: false, reason: 'stl_not_binary', text: 'The solid is an STL, but not a well-formed binary STL: it cannot be shown.' } }
    }
    return {
      file: solido.file,
      mesh: { available: true, id: solido.sha256, origin: 'stl_solid', frame: 'part', triangles: n, bytes: st.size, tolerance_mm: null, receipt: null },
    }
  }
  if (solido.type !== 'step') {
    return { mesh: { available: false, reason: 'unknown_type', text: 'The solid is neither STEP nor STL: there is no known way to show it.' } }
  }
  if (!cfg.estado) {
    return { mesh: { available: false, reason: 'no_state_folder', text: 'TALOS was opened without the state folder: without it there is no mesh to show for a STEP.' } }
  }
  const candidatos = recibos.filter((r) =>
    r.json.command === 'measure' &&
    cotejos.get(r) === 'published' &&
    r.json.inputs.some((e) => e.role === 'solid' && e.path === pieza.solid && e.sha256 === solido.sha256) &&
    r.json.data?.mesh?.generated === true,
  )
  if (candidatos.length === 0) {
    return { mesh: { available: false, reason: 'not_measured', text: 'This part has no up-to-date `measure` result yet: without it there is no mesh to show.' } }
  }
  candidatos.sort((a, b) => Date.parse(b.json.context?.generated_at ?? '') - Date.parse(a.json.context?.generated_at ?? ''))
  const r = candidatos[0]
  const m = r.json.data.mesh
  const carpeta = path.join(cfg.estado, 'jobs', r.json.job_id)
  const f = await rutaSegura(carpeta, m.path)
  let bytes
  try {
    if (!f) throw new Error('path')
    bytes = await fs.readFile(f)
  } catch {
    return { mesh: { available: false, reason: 'mesh_deleted', text: 'The mesh that `measure` made is no longer in the state folder.' } }
  }
  const h = sha256(bytes)
  if (h !== m.sha256) {
    return { mesh: { available: false, reason: 'mesh_changed', text: 'The mesh in the state folder is not the one the `measure` result names.' } }
  }
  const n = bytes.byteLength >= 84 ? bytes.readUInt32LE(80) : -1
  if (84 + 50 * n !== bytes.byteLength) {
    return { mesh: { available: false, reason: 'stl_not_binary', text: 'The mesh from `measure` is not a well-formed binary STL.' } }
  }
  return {
    file: f,
    mesh: {
      available: true, id: h, origin: 'measure', frame: 'part', triangles: n, bytes: bytes.byteLength,
      tolerance_mm: typeof m.tolerance_mm === 'number' ? m.tolerance_mm : null, receipt: r.id,
    },
  }
}

function tipoDeSolido(ruta) {
  // Por la extensión, sin distinguir mayúsculas (§4.3). «.stp» no está en el contrato: desconocido.
  const r = String(ruta).toLowerCase()
  if (r.endsWith('.step')) return 'step'
  if (r.endsWith('.stl')) return 'stl'
  return 'unknown'
}

/** El conjunto con sus piezas, mallas y fichas (§4.3). `mallas` (Map id → fichero) se rellena con lo servible. */
export async function conjunto(cfg, id, mallas) {
  const c = await leerConjuntoJson(cfg, id)
  const recibos = await todosLosRecibos(cfg)
  const cotejos = new Map()
  for (const r of recibos) if (r.json.command === 'measure') cotejos.set(r, await cotejo(cfg, r))
  const piezas = []
  for (const p of Array.isArray(c.json.parts) ? c.json.parts : []) {
    const h = await huellaDe(cfg.proyecto, p.solid)
    const solido = { path: p.solid, type: tipoDeSolido(p.solid), exists: h.exists, sha256: h.sha256, bytes: h.bytes }
    const { mesh: malla, file: fichero } = await mallaDePieza(cfg, p, { ...solido, file: h.file }, recibos, cotejos)
    if (malla.available && mallas) mallas.set(malla.id, fichero)
    piezas.push({ id: p.id, solid: solido, mesh: malla })
  }
  const fichas = {}
  for (const comp of Array.isArray(c.json.components) ? c.json.components : []) {
    if (typeof comp.datasheet !== 'string' || comp.datasheet in fichas) continue
    const f = await rutaSegura(cfg.proyecto, comp.datasheet)
    if (!f) {
      fichas[comp.datasheet] = { error: { code: 'invalid_path', text: 'The path of the datasheet is not valid: it has to be inside the project.' } }
      continue
    }
    let bytes
    try {
      bytes = await fs.readFile(f)
    } catch {
      fichas[comp.datasheet] = { error: { code: 'not_found', text: 'The datasheet does not exist.' } }
      continue
    }
    try {
      fichas[comp.datasheet] = { sha256: sha256(bytes), datasheet: JSON.parse(bytes.toString('utf8')) }
    } catch {
      fichas[comp.datasheet] = { error: { code: 'unreadable_json', text: 'The datasheet cannot be read as JSON.' } }
    }
  }
  return { format: 'talos-app-assembly/1', id, path: c.path, sha256: sha256(c.bytes), assembly: c.json, parts: piezas, datasheets: fichas, warnings: [] }
}

function rangoDeOrden(o) {
  const i = ORDEN_FIJO.indexOf(o)
  return i === -1 ? ORDEN_FIJO.length : i
}

function comparar(piezasOrden) {
  return (a, b) => {
    const ra = rangoDeOrden(a.command), rb = rangoDeOrden(b.command)
    if (ra !== rb) return ra - rb
    if (ra === ORDEN_FIJO.length && a.command !== b.command) return a.command < b.command ? -1 : 1
    const sa = a.target.type === 'assembly' ? -1 : piezasOrden.indexOf(a.target.part)
    const sb = b.target.type === 'assembly' ? -1 : piezasOrden.indexOf(b.target.part)
    if (sa !== sb) return sa - sb
    return (Date.parse(b.generated_at ?? '') || 0) - (Date.parse(a.generated_at ?? '') || 0)
  }
}

/** Los recibos de un conjunto y lo que falta de su cadena (§4.4). `dados` (Set) guarda los id servidos. */
export async function recibosDe(cfg, id, dados) {
  const c = await leerConjuntoJson(cfg, id)
  const piezas = Array.isArray(c.json.parts) ? c.json.parts : []
  const piezasOrden = piezas.map((p) => p.id)
  const recibos = await todosLosRecibos(cfg)
  const versiones = new Map(cfg.ordenes.map((o) => [o.command, o.version]))
  const huellas = new Map()
  const hoy = async (ruta) => {
    if (!huellas.has(ruta)) huellas.set(ruta, (await huellaDe(cfg.proyecto, ruta)).sha256)
    return huellas.get(ruta)
  }
  const filas = []
  for (const r of recibos) {
    const ents = r.json.inputs
    let sobres = []
    if (ents.some((e) => e.role === 'assembly')) {
      if (ents.some((e) => e.role === 'assembly' && e.path === c.path)) sobres = [{ type: 'assembly' }]
    } else {
      for (const p of piezas) {
        if (ents.some((e) => (e.role === 'solid' || e.role === 'part') && e.path === p.solid)) sobres.push({ type: 'part', part: p.id })
      }
    }
    if (sobres.length === 0) continue
    const entradas = []
    for (const e of ents) {
      const h = await hoy(e.path)
      entradas.push({ role: e.role, path: e.path, sha256_in_receipt: e.sha256, sha256_now: h, up_to_date: h !== null && h === e.sha256 })
    }
    const ctx = r.json.context ?? {}
    const comun = {
      // Lo que es «del fichero, tal cual» va null si falta (contrato §7.1), como hace el servidor de verdad.
      id: r.id, path: r.path, command: r.json.command ?? null, command_version: r.json.command_version ?? null,
      version_now: versiones.get(r.json.command) ?? null, verdict: r.json.verdict ?? null, code: r.json.code ?? null,
      message: r.json.message ?? null, complete: r.json.complete ?? null, generated_at: ctx.generated_at ?? null, seconds: ctx.seconds ?? null,
      job_id: r.json.job_id ?? null,
    }
    const cot = await cotejo(cfg, r)
    for (const s of sobres) {
      filas.push({ ...comun, target: s, inputs: entradas, up_to_date: entradas.every((e) => e.up_to_date), cross_check: cot, does_not_cover: r.json.scope?.does_not_cover ?? null })
    }
    if (dados) dados.add(r.id)
  }
  filas.sort(comparar(piezasOrden))
  const cadena = []
  for (const o of ['prints', 'measure']) for (const p of piezas) cadena.push({ command: o, target: { type: 'part', part: p.id } })
  for (const o of ['fits', 'simulate', 'holds']) cadena.push({ command: o, target: { type: 'assembly' } })
  const faltan = cadena.filter((f) => !filas.some((r) =>
    r.up_to_date && r.command === f.command && r.target.type === f.target.type && (f.target.type === 'assembly' || r.target.part === f.target.part)))
  faltan.sort(comparar(piezasOrden))
  return { format: 'talos-app-receipts/1', assembly: id, receipts: filas, missing: faltan }
}

/** Un recibo entero por su huella (§4.5). Si el fichero cambió, ya no existe con ese id. */
export async function recibo(cfg, id) {
  if (!RE_HEX64.test(id)) throw new ErrorContrato(404, 'not_found', 'That result does not exist.')
  const recibos = await todosLosRecibos(cfg)
  const r = recibos.find((x) => x.id === id)
  if (!r) throw new ErrorContrato(404, 'not_found', 'That result no longer exists or has changed: ask for the list again.')
  let alDia = true
  for (const e of r.json.inputs) {
    const h = (await huellaDe(cfg.proyecto, e.path)).sha256
    if (h === null || h !== e.sha256) alDia = false
  }
  return { format: 'talos-app-receipt/1', id: r.id, path: r.path, up_to_date: alDia, cross_check: await cotejo(cfg, r), receipt: r.json }
}

// ---------------------------------------------------------------- §9 simulaciones (lectura de referencia, más corta)
// Lo que comprueba (DUDAS-servidor E, README §9.7): forma de `simulation.json`, ficheros dentro de su carpeta con el
// tamaño exacto, pieza que existe en el conjunto y su huella de hoy (`up_to_date`). Como el servidor de verdad, NO mira
// los índices de los triángulos. No guarda los bytes «tal cual» de los números (los vuelve a escribir JSON).

const RE_ID_SIMULACION = /^[a-z0-9_-]{1,64}$/
const FIRMA_PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])

/** Las simulaciones de un conjunto (§9.3). `datos` (Map huella → fichero) se rellena con lo servible por §9.4. */
export async function simulacionesDe(cfg, id, datos) {
  const c = await leerConjuntoJson(cfg, id)
  const piezas = new Map((Array.isArray(c.json.parts) ? c.json.parts : []).map((p) => [p.id, p]))
  const base = path.join(cfg.proyecto, 'simulations')
  let carpetas = []
  try {
    carpetas = (await fs.readdir(base, { withFileTypes: true })).filter((d) => d.isDirectory()).map((d) => d.name).sort()
  } catch {
    // Sin carpeta `simulations/`: lista vacía, sin aviso.
  }
  const simulaciones = []
  const avisos = []
  for (const nombre of carpetas) {
    const ruta = `simulations/${nombre}/simulation.json`
    const ilegible = (texto) => avisos.push({ code: 'unreadable_simulation', path: ruta, text: texto })
    const dir = path.join(base, nombre)
    let j
    try {
      j = (await leerJson(path.join(dir, 'simulation.json'))).json
    } catch {
      ilegible('`simulation.json` cannot be read as JSON: it is not shown.')
      continue
    }
    if (!RE_ID_SIMULACION.test(nombre) || j?.format !== 'talos-simulation/1' || typeof j.assembly !== 'string') {
      ilegible('It is not a TALOS simulation that can be read: it is not shown.')
      continue
    }
    if (j.assembly !== id) continue
    const motivo = await motivoSimulacion(cfg, dir, nombre, j, piezas)
    if (typeof motivo === 'string') {
      ilegible(motivo)
      continue
    }
    for (const [h, f] of motivo.ficheros) datos?.set(h, f)
    simulaciones.push(motivo.salida)
  }
  return { format: 'talos-app-simulations/1', assembly: id, simulations: simulaciones, warnings: avisos }
}

async function motivoSimulacion(cfg, dir, nombre, j, piezas) {
  const textos = (x) => Array.isArray(x) && x.every((t) => typeof t === 'string')
  if (j.id !== nombre) return 'Its `id` is not the name of its folder: it is not shown.'
  if (typeof j.type !== 'string' || typeof j.title !== 'string') return '`type` and `title` have to be texts: it is not shown.'
  if (!textos(j.assumptions) || !textos(j.does_not_cover) || j.does_not_cover.length === 0) return '`assumptions` and `does_not_cover` (with at least one) have to be lists of texts: it is not shown.'
  const conPieza = 'part' in j || 'part_sha256' in j
  if (conPieza && (typeof j.part !== 'string' || typeof j.part_sha256 !== 'string' || !RE_HEX64.test(j.part_sha256))) {
    return '`part` and `part_sha256` go together or not at all: it is not shown.'
  }
  if (conPieza && !piezas.has(j.part)) return `The part “${j.part}” is not in the assembly: it is not shown.`
  const ficheros = new Map()
  const fichero = async (n, bytes) => {
    if (typeof n !== 'string' || n === '' || n.includes('/') || n.includes('\\') || n.includes('..')) return null
    const f = await rutaSegura(dir, n)
    if (!f) return null
    let b
    try {
      b = await fs.readFile(f)
    } catch {
      return null
    }
    if (bytes !== null && b.byteLength !== bytes) return null
    const h = sha256(b)
    ficheros.set(h, f)
    return { id: h, bytes: b.byteLength, b }
  }
  let malla = null
  const campos = []
  if (j.mesh !== undefined && j.mesh !== null) {
    const m = j.mesh
    const n = (x) => Number.isInteger(x) && x >= 1 && x <= 4_000_000
    if (m.frame !== 'part' && m.frame !== 'assembly') return '`mesh.frame` has to be `part` or `assembly`: it is not shown.'
    if (m.frame === 'part' && !conPieza) return '`mesh.frame` is `part`, but the simulation does not say which part: it is not shown.'
    if (m.unit !== 'mm') return '`mesh.unit` has to be `mm`: it is not shown.'
    if (!n(m.n_vertices) || !n(m.n_triangles)) return '`n_vertices` and `n_triangles` have to be whole numbers from 1 to 4,000,000: it is not shown.'
    const v = await fichero(m.vertices, m.n_vertices * 12)
    const t = await fichero(m.triangles, m.n_triangles * 12)
    if (!v || !t) return 'The files of the mesh are missing or are not the size their numbers say: it is not shown.'
    malla = { frame: m.frame, unit: 'mm', n_vertices: m.n_vertices, n_triangles: m.n_triangles, vertices: { id: v.id, bytes: v.bytes }, triangles: { id: t.id, bytes: t.bytes } }
    for (const c of Array.isArray(j.fields) ? j.fields : []) {
      if (typeof c?.id !== 'string' || typeof c.name !== 'string' || typeof c.unit !== 'string' || ![1, 3].includes(c.components) ||
        typeof c.min !== 'number' || typeof c.max !== 'number') return 'A field does not have the form of §9.2: it is not shown.'
      const d = await fichero(c.file, m.n_vertices * c.components * 4)
      if (!d) return `The file of the field “${c.id}” is missing or is not the size its numbers say: it is not shown.`
      campos.push({ id: c.id, name: c.name, unit: c.unit, components: c.components, min: c.min, max: c.max, scale_cap: c.scale_cap ?? null, data: { id: d.id, bytes: d.bytes } })
    }
  } else if (Array.isArray(j.fields) && j.fields.length > 0) return '`fields` needs `mesh`: it is not shown.'
  const imagenes = []
  for (const im of Array.isArray(j.images) ? j.images : []) {
    if (typeof im?.title !== 'string') return 'An image has no `title`: it is not shown.'
    const d = await fichero(im.file, null)
    if (!d || d.bytes > 16 * 1024 * 1024 || !d.b.subarray(0, 8).equals(FIRMA_PNG)) return `The image “${im.title}” is missing or is not a PNG of up to 16 MiB: it is not shown.`
    imagenes.push({ title: im.title, data: { id: d.id, bytes: d.bytes } })
  }
  // §9.8 (la simulación «tal cual»): opcionales; si están, con sus reglas o la simulación no se enseña. `presentacion`
  // y `cargas` salen tal cual; `apoyos[].vertices`, como los demás ficheros (huella y bytes).
  const tal = {}
  if (j.presentation !== undefined && j.presentation !== null) {
    const motivo = motivoPresentacion(j.presentation, campos)
    if (motivo) return motivo
    tal.presentation = j.presentation
  }
  if (j.loads !== undefined && j.loads !== null) {
    const motivo = motivoCargas(j.loads, malla)
    if (motivo) return motivo
    tal.loads = j.loads
  }
  if (j.support_points !== undefined && j.support_points !== null) {
    if (!Array.isArray(j.support_points) || j.support_points.length > 16 || (j.support_points.length > 0 && !malla)) return '`support_points` has to be a list of up to 16, with a mesh: it is not shown.'
    tal.support_points = []
    for (const a of j.support_points) {
      if (typeof a?.type !== 'string' || a.type === '' || !textoCorto(a.text)) return 'A support does not have the form of §9.8: it is not shown.'
      const d = await fichero(a.vertices, malla.n_vertices)
      if (!d || d.b.some((x) => x > 1)) return `The file of the support “${a.text}” is missing, is not \`n_vertices\` bytes long or is not only 0 and 1: it is not shown.`
      tal.support_points.push({ type: a.type, vertices: { id: d.id, bytes: d.bytes }, text: a.text })
    }
  }
  let alDia = null
  if (conPieza) alDia = (await huellaDe(cfg.proyecto, piezas.get(j.part).solid)).sha256 === j.part_sha256
  return {
    ficheros,
    salida: {
      id: j.id, type: j.type, title: j.title, part: conPieza ? j.part : null, generated_at: j.generated_at ?? null, up_to_date: alDia,
      programs: j.programs ?? null, assumptions: j.assumptions, does_not_cover: j.does_not_cover, check: j.check ?? null,
      numbers: j.numbers ?? null, mesh: malla, fields: campos, images: imagenes, ...tal,
    },
  }
}

const textoCorto = (x) => typeof x === 'string' && x.length <= 200
const tresFinitos = (v) => Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && Number.isFinite(x))
const esNulo = (v) => v.every((x) => x === 0)
const LONGITUDES = new Set(['mm', 'm', 'um', '\u00b5m'])

/** §9.8: por qué una `presentacion` no vale, o null. */
function motivoPresentacion(p, campos) {
  const no = (que) => `\`presentacion${que ? `.${que}` : ''}\` does not follow §9.8: it is not shown.`
  if (typeof p !== 'object' || Array.isArray(p)) return no('')
  if (!campos.some((c) => c.id === p.field)) return no('field')
  const v = p.view
  if (typeof v !== 'object' || v === null || !tresFinitos(v.from) || esNulo(v.from)) return no('view.from')
  if (!tresFinitos(v.up) || esNulo(v.up)) return no('view.up')
  const [a, b] = [v.from, v.up]
  const cruz = Math.hypot(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
  if (cruz <= 1e-9 * Math.hypot(...a) * Math.hypot(...b)) return no('view.up')
  if (p.deformed !== undefined && p.deformed !== null) {
    const d = p.deformed
    const c = campos.find((x) => x.id === d?.field)
    if (!c || c.components !== 3 || !LONGITUDES.has(c.unit)) return no('deformed.field')
    if (typeof d.factor !== 'number' || !Number.isFinite(d.factor) || !(d.factor > 0) || d.factor > 1e6) return no('deformed.factor')
    if (d.undeformed_outline !== undefined && typeof d.undeformed_outline !== 'boolean') return no('deformed.undeformed_outline')
  }
  for (const k of ['edges', 'lights']) if (p[k] !== undefined && typeof p[k] !== 'boolean') return no(k)
  return null
}

/** §9.8: por qué unas `cargas` no valen, o null. */
function motivoCargas(cs, malla) {
  if (!Array.isArray(cs) || cs.length > 64 || (cs.length > 0 && !malla)) return '`loads` has to be a list of up to 64, with a mesh: it is not shown.'
  for (const c of cs) {
    if (c?.type !== 'force' || !tresFinitos(c.point) || !tresFinitos(c.vector) || esNulo(c.vector) || typeof c.unit !== 'string' || !textoCorto(c.text)) {
      return 'A load does not have the form of §9.8: it is not shown.'
    }
  }
  return null
}
