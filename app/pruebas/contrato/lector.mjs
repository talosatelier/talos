// Una lectura del contrato ventana-api-v1 en Node, para el servidor de pega y la instantánea. Es independiente del
// servidor de verdad (Rust): sirve para probar la página sin él y para compararlo con él después.
// Solo lee. No interpreta `datos` de un recibo salvo `datos.malla` de `medir`, para localizar la malla (§4.3).

import { createHash } from 'node:crypto'
import { promises as fs, readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'
import { mismoContenido } from './canonico.mjs'

export const ORDEN_FIJO = ['se_imprime', 'medir', 'encaja', 'simula', 'aguanta']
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

/** Las órdenes declaradas en `contracts/ordenes/*.json` del repo (nombre y versión de hoy). */
export function ordenesDeclaradas(carpetaContratos) {
  try {
    return readdirSync(carpetaContratos)
      .filter((f) => f.endsWith('.json'))
      .sort()
      .map((f) => JSON.parse(readFileSync(path.join(carpetaContratos, f), 'utf8')))
      .filter((d) => typeof d.nombre === 'string' && typeof d.version === 'string')
      .map((d) => ({ orden: d.nombre, version: d.version }))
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
  if (!f) return { valida: false, existe: false, sha256: null, bytes: null }
  try {
    const st = await fs.stat(f)
    if (!st.isFile()) return { valida: true, existe: false, sha256: null, bytes: null, fichero: f }
    const b = await fs.readFile(f)
    return { valida: true, existe: true, sha256: sha256(b), bytes: b.byteLength, fichero: f }
  } catch {
    return { valida: true, existe: false, sha256: null, bytes: null, fichero: f }
  }
}

async function leerJson(f) {
  const b = await fs.readFile(f)
  return { bytes: b, json: JSON.parse(b.toString('utf8')) }
}

export function salud(cfg, version) {
  return {
    formato: 'talos-ventana-salud/1',
    version,
    proyecto: { nombre: path.basename(cfg.proyecto), carpeta: cfg.proyecto },
    estado: cfg.estado ? { carpeta: cfg.estado } : null,
    ordenes: cfg.ordenes,
  }
}

/** Los conjuntos de la raíz del proyecto (§4.2). */
export async function proyecto(cfg) {
  let nombres
  try {
    nombres = await fs.readdir(cfg.proyecto, { withFileTypes: true })
  } catch {
    throw new ErrorContrato(500, 'proyecto_ilegible', 'The project folder can no longer be read.')
  }
  const conjuntos = []
  const avisos = []
  for (const d of nombres.filter((x) => x.isFile() && x.name.endsWith('.json')).sort((a, b) => (a.name < b.name ? -1 : 1))) {
    const f = path.join(cfg.proyecto, d.name)
    let j
    try {
      j = (await leerJson(f)).json
    } catch {
      avisos.push({ codigo: 'json_ilegible', ruta: d.name, texto: `“${d.name}” cannot be read as JSON.` })
      continue
    }
    if (j?.formato !== 'talos-conjunto/1') continue
    const id = d.name.slice(0, -5)
    if (!RE_ID_CONJUNTO.test(id)) {
      avisos.push({ codigo: 'nombre_no_valido', ruta: d.name, texto: `“${d.name}” is an assembly, but its name can only have letters without accents, digits, “-” and “_”.` })
      continue
    }
    const b = await fs.readFile(f)
    const n = (x) => (Array.isArray(x) ? x.length : 0)
    conjuntos.push({
      id, ruta: d.name, nombre: typeof j.nombre === 'string' ? j.nombre : id, sha256: sha256(b),
      piezas: n(j.piezas), componentes: n(j.componentes), juntas: n(j.juntas), uniones: n(j.uniones),
    })
  }
  conjuntos.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
  return { formato: 'talos-ventana-proyecto/1', nombre: path.basename(cfg.proyecto), carpeta: cfg.proyecto, conjuntos, avisos }
}

async function leerConjuntoJson(cfg, id) {
  if (!RE_ID_CONJUNTO.test(id)) throw new ErrorContrato(404, 'no_existe', 'That assembly does not exist.')
  const f = path.join(cfg.proyecto, `${id}.json`)
  let bytes, json
  try {
    ;({ bytes, json } = await leerJson(f))
  } catch {
    throw new ErrorContrato(404, 'no_existe', 'That assembly does not exist or can no longer be read.')
  }
  if (json?.formato !== 'talos-conjunto/1') throw new ErrorContrato(404, 'no_existe', 'That file is no longer an assembly.')
  return { ruta: `${id}.json`, bytes, json }
}

/** Todos los recibos del proyecto (`recibos/` con subcarpetas), leídos una vez. */
export async function todosLosRecibos(cfg) {
  const base = path.join(cfg.proyecto, 'recibos')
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
          if (json?.formato !== 'talos-recibo/1' || !Array.isArray(json.entradas)) continue
          salida.push({ ruta: path.relative(cfg.proyecto, f).split(path.sep).join('/'), bytes, json, id: sha256(bytes) })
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
  if (!cfg.estado) return 'sin_estado'
  const idt = r.json.id_trabajo
  if (typeof idt !== 'string' || !RE_HEX64.test(idt)) return 'sin_trabajo'
  try {
    const pub = await fs.readFile(path.join(cfg.estado, 'trabajos', idt, 'recibo.json'))
    return mismoContenido(pub, r.bytes) ? 'publicado' : 'distinto'
  } catch {
    return 'sin_trabajo'
  }
}

/** La malla de una pieza (§4.3), con el fichero que hay detrás si está disponible. */
async function mallaDePieza(cfg, pieza, solido, recibos, cotejos) {
  if (!solido.existe) {
    return { malla: { disponible: false, motivo: 'solido_no_existe', texto: 'The file with this part\'s solid does not exist.' } }
  }
  if (solido.tipo === 'stl') {
    const st = await fs.stat(solido.fichero)
    const fh = await fs.open(solido.fichero)
    const cab = Buffer.alloc(4)
    try {
      if (st.size >= 84) await fh.read(cab, 0, 4, 80)
    } finally {
      await fh.close()
    }
    const n = cab.readUInt32LE(0)
    if (st.size < 84 || 84 + 50 * n !== st.size) {
      return { malla: { disponible: false, motivo: 'stl_no_binario', texto: 'The solid is an STL, but not a well-formed binary STL: it cannot be shown.' } }
    }
    return {
      fichero: solido.fichero,
      malla: { disponible: true, id: solido.sha256, origen: 'solido_stl', sistema: 'pieza', triangulos: n, bytes: st.size, tolerancia_mm: null, recibo: null },
    }
  }
  if (solido.tipo !== 'step') {
    return { malla: { disponible: false, motivo: 'tipo_desconocido', texto: 'The solid is neither STEP nor STL: there is no known way to show it.' } }
  }
  if (!cfg.estado) {
    return { malla: { disponible: false, motivo: 'sin_estado', texto: 'TALOS was opened without the state folder: without it there is no mesh to show for a STEP.' } }
  }
  const candidatos = recibos.filter((r) =>
    r.json.orden === 'medir' &&
    cotejos.get(r) === 'publicado' &&
    r.json.entradas.some((e) => e.papel === 'solido' && e.ruta === pieza.solido && e.sha256 === solido.sha256) &&
    r.json.datos?.malla?.generada === true,
  )
  if (candidatos.length === 0) {
    return { malla: { disponible: false, motivo: 'sin_medir', texto: 'This part has no up-to-date `medir` result yet: without it there is no mesh to show.' } }
  }
  candidatos.sort((a, b) => Date.parse(b.json.contexto?.generado ?? '') - Date.parse(a.json.contexto?.generado ?? ''))
  const r = candidatos[0]
  const m = r.json.datos.malla
  const carpeta = path.join(cfg.estado, 'trabajos', r.json.id_trabajo)
  const f = await rutaSegura(carpeta, m.ruta)
  let bytes
  try {
    if (!f) throw new Error('ruta')
    bytes = await fs.readFile(f)
  } catch {
    return { malla: { disponible: false, motivo: 'malla_borrada', texto: 'The mesh that `medir` made is no longer in the state folder.' } }
  }
  const h = sha256(bytes)
  if (h !== m.sha256) {
    return { malla: { disponible: false, motivo: 'malla_distinta', texto: 'The mesh in the state folder is not the one the `medir` result names.' } }
  }
  const n = bytes.byteLength >= 84 ? bytes.readUInt32LE(80) : -1
  if (84 + 50 * n !== bytes.byteLength) {
    return { malla: { disponible: false, motivo: 'stl_no_binario', texto: 'The mesh from `medir` is not a well-formed binary STL.' } }
  }
  return {
    fichero: f,
    malla: {
      disponible: true, id: h, origen: 'medir', sistema: 'pieza', triangulos: n, bytes: bytes.byteLength,
      tolerancia_mm: typeof m.tolerancia_mm === 'number' ? m.tolerancia_mm : null, recibo: r.id,
    },
  }
}

function tipoDeSolido(ruta) {
  // Por la extensión, sin distinguir mayúsculas (§4.3). «.stp» no está en el contrato: desconocido.
  const r = String(ruta).toLowerCase()
  if (r.endsWith('.step')) return 'step'
  if (r.endsWith('.stl')) return 'stl'
  return 'desconocido'
}

/** El conjunto con sus piezas, mallas y fichas (§4.3). `mallas` (Map id → fichero) se rellena con lo servible. */
export async function conjunto(cfg, id, mallas) {
  const c = await leerConjuntoJson(cfg, id)
  const recibos = await todosLosRecibos(cfg)
  const cotejos = new Map()
  for (const r of recibos) if (r.json.orden === 'medir') cotejos.set(r, await cotejo(cfg, r))
  const piezas = []
  for (const p of Array.isArray(c.json.piezas) ? c.json.piezas : []) {
    const h = await huellaDe(cfg.proyecto, p.solido)
    const solido = { ruta: p.solido, tipo: tipoDeSolido(p.solido), existe: h.existe, sha256: h.sha256, bytes: h.bytes }
    const { malla, fichero } = await mallaDePieza(cfg, p, { ...solido, fichero: h.fichero }, recibos, cotejos)
    if (malla.disponible && mallas) mallas.set(malla.id, fichero)
    piezas.push({ id: p.id, solido, malla })
  }
  const fichas = {}
  for (const comp of Array.isArray(c.json.componentes) ? c.json.componentes : []) {
    if (typeof comp.ficha !== 'string' || comp.ficha in fichas) continue
    const f = await rutaSegura(cfg.proyecto, comp.ficha)
    if (!f) {
      fichas[comp.ficha] = { error: { codigo: 'ruta_no_valida', texto: 'The path of the datasheet is not valid: it has to be inside the project.' } }
      continue
    }
    let bytes
    try {
      bytes = await fs.readFile(f)
    } catch {
      fichas[comp.ficha] = { error: { codigo: 'no_existe', texto: 'The datasheet does not exist.' } }
      continue
    }
    try {
      fichas[comp.ficha] = { sha256: sha256(bytes), ficha: JSON.parse(bytes.toString('utf8')) }
    } catch {
      fichas[comp.ficha] = { error: { codigo: 'json_ilegible', texto: 'The datasheet cannot be read as JSON.' } }
    }
  }
  return { formato: 'talos-ventana-conjunto/1', id, ruta: c.ruta, sha256: sha256(c.bytes), conjunto: c.json, piezas, fichas, avisos: [] }
}

function rangoDeOrden(o) {
  const i = ORDEN_FIJO.indexOf(o)
  return i === -1 ? ORDEN_FIJO.length : i
}

function comparar(piezasOrden) {
  return (a, b) => {
    const ra = rangoDeOrden(a.orden), rb = rangoDeOrden(b.orden)
    if (ra !== rb) return ra - rb
    if (ra === ORDEN_FIJO.length && a.orden !== b.orden) return a.orden < b.orden ? -1 : 1
    const sa = a.sobre.tipo === 'conjunto' ? -1 : piezasOrden.indexOf(a.sobre.pieza)
    const sb = b.sobre.tipo === 'conjunto' ? -1 : piezasOrden.indexOf(b.sobre.pieza)
    if (sa !== sb) return sa - sb
    return (Date.parse(b.generado ?? '') || 0) - (Date.parse(a.generado ?? '') || 0)
  }
}

/** Los recibos de un conjunto y lo que falta de su cadena (§4.4). `dados` (Set) guarda los id servidos. */
export async function recibosDe(cfg, id, dados) {
  const c = await leerConjuntoJson(cfg, id)
  const piezas = Array.isArray(c.json.piezas) ? c.json.piezas : []
  const piezasOrden = piezas.map((p) => p.id)
  const recibos = await todosLosRecibos(cfg)
  const versiones = new Map(cfg.ordenes.map((o) => [o.orden, o.version]))
  const huellas = new Map()
  const hoy = async (ruta) => {
    if (!huellas.has(ruta)) huellas.set(ruta, (await huellaDe(cfg.proyecto, ruta)).sha256)
    return huellas.get(ruta)
  }
  const filas = []
  for (const r of recibos) {
    const ents = r.json.entradas
    let sobres = []
    if (ents.some((e) => e.papel === 'conjunto')) {
      if (ents.some((e) => e.papel === 'conjunto' && e.ruta === c.ruta)) sobres = [{ tipo: 'conjunto' }]
    } else {
      for (const p of piezas) {
        if (ents.some((e) => (e.papel === 'solido' || e.papel === 'pieza') && e.ruta === p.solido)) sobres.push({ tipo: 'pieza', pieza: p.id })
      }
    }
    if (sobres.length === 0) continue
    const entradas = []
    for (const e of ents) {
      const h = await hoy(e.ruta)
      entradas.push({ papel: e.papel, ruta: e.ruta, sha256_recibo: e.sha256, sha256_hoy: h, al_dia: h !== null && h === e.sha256 })
    }
    const ctx = r.json.contexto ?? {}
    const comun = {
      // Lo que es «del fichero, tal cual» va null si falta (contrato §7.1), como hace el servidor de verdad.
      id: r.id, ruta: r.ruta, orden: r.json.orden ?? null, version_orden: r.json.version_orden ?? null,
      version_hoy: versiones.get(r.json.orden) ?? null, veredicto: r.json.veredicto ?? null, codigo: r.json.codigo ?? null,
      mensaje: r.json.mensaje ?? null, completo: r.json.completo ?? null, generado: ctx.generado ?? null, segundos: ctx.segundos ?? null,
      id_trabajo: r.json.id_trabajo ?? null,
    }
    const cot = await cotejo(cfg, r)
    for (const s of sobres) {
      filas.push({ ...comun, sobre: s, entradas, al_dia: entradas.every((e) => e.al_dia), cotejo: cot, no_cubre: r.json.alcance?.no_cubre ?? null })
    }
    if (dados) dados.add(r.id)
  }
  filas.sort(comparar(piezasOrden))
  const cadena = []
  for (const o of ['se_imprime', 'medir']) for (const p of piezas) cadena.push({ orden: o, sobre: { tipo: 'pieza', pieza: p.id } })
  for (const o of ['encaja', 'simula', 'aguanta']) cadena.push({ orden: o, sobre: { tipo: 'conjunto' } })
  const faltan = cadena.filter((f) => !filas.some((r) =>
    r.al_dia && r.orden === f.orden && r.sobre.tipo === f.sobre.tipo && (f.sobre.tipo === 'conjunto' || r.sobre.pieza === f.sobre.pieza)))
  faltan.sort(comparar(piezasOrden))
  return { formato: 'talos-ventana-recibos/1', conjunto: id, recibos: filas, faltan }
}

/** Un recibo entero por su huella (§4.5). Si el fichero cambió, ya no existe con ese id. */
export async function recibo(cfg, id) {
  if (!RE_HEX64.test(id)) throw new ErrorContrato(404, 'no_existe', 'That result does not exist.')
  const recibos = await todosLosRecibos(cfg)
  const r = recibos.find((x) => x.id === id)
  if (!r) throw new ErrorContrato(404, 'no_existe', 'That result no longer exists or has changed: ask for the list again.')
  let alDia = true
  for (const e of r.json.entradas) {
    const h = (await huellaDe(cfg.proyecto, e.ruta)).sha256
    if (h === null || h !== e.sha256) alDia = false
  }
  return { formato: 'talos-ventana-recibo/1', id: r.id, ruta: r.ruta, al_dia: alDia, cotejo: await cotejo(cfg, r), recibo: r.json }
}

// ---------------------------------------------------------------- §9 simulaciones (lectura de referencia, más corta)
// Lo que comprueba (DUDAS-servidor E, README §9.7): forma de `simulacion.json`, ficheros dentro de su carpeta con el
// tamaño exacto, pieza que existe en el conjunto y su huella de hoy (`al_dia`). Como el servidor de verdad, NO mira
// los índices de los triángulos. No guarda los bytes «tal cual» de los números (los vuelve a escribir JSON).

const RE_ID_SIMULACION = /^[a-z0-9_-]{1,64}$/
const FIRMA_PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])

/** Las simulaciones de un conjunto (§9.3). `datos` (Map huella → fichero) se rellena con lo servible por §9.4. */
export async function simulacionesDe(cfg, id, datos) {
  const c = await leerConjuntoJson(cfg, id)
  const piezas = new Map((Array.isArray(c.json.piezas) ? c.json.piezas : []).map((p) => [p.id, p]))
  const base = path.join(cfg.proyecto, 'simulaciones')
  let carpetas = []
  try {
    carpetas = (await fs.readdir(base, { withFileTypes: true })).filter((d) => d.isDirectory()).map((d) => d.name).sort()
  } catch {
    // Sin carpeta `simulaciones/`: lista vacía, sin aviso.
  }
  const simulaciones = []
  const avisos = []
  for (const nombre of carpetas) {
    const ruta = `simulaciones/${nombre}/simulacion.json`
    const ilegible = (texto) => avisos.push({ codigo: 'simulacion_ilegible', ruta, texto })
    const dir = path.join(base, nombre)
    let j
    try {
      j = (await leerJson(path.join(dir, 'simulacion.json'))).json
    } catch {
      ilegible('`simulacion.json` cannot be read as JSON: it is not shown.')
      continue
    }
    if (!RE_ID_SIMULACION.test(nombre) || j?.formato !== 'talos-simulacion/1' || typeof j.conjunto !== 'string') {
      ilegible('It is not a TALOS simulation that can be read: it is not shown.')
      continue
    }
    if (j.conjunto !== id) continue
    const motivo = await motivoSimulacion(cfg, dir, nombre, j, piezas)
    if (typeof motivo === 'string') {
      ilegible(motivo)
      continue
    }
    for (const [h, f] of motivo.ficheros) datos?.set(h, f)
    simulaciones.push(motivo.salida)
  }
  return { formato: 'talos-ventana-simulaciones/1', conjunto: id, simulaciones, avisos }
}

async function motivoSimulacion(cfg, dir, nombre, j, piezas) {
  const textos = (x) => Array.isArray(x) && x.every((t) => typeof t === 'string')
  if (j.id !== nombre) return 'Its `id` is not the name of its folder: it is not shown.'
  if (typeof j.tipo !== 'string' || typeof j.titulo !== 'string') return '`tipo` and `titulo` have to be texts: it is not shown.'
  if (!textos(j.supuestos) || !textos(j.no_cubre) || j.no_cubre.length === 0) return '`supuestos` and `no_cubre` (with at least one) have to be lists of texts: it is not shown.'
  const conPieza = 'pieza' in j || 'pieza_sha256' in j
  if (conPieza && (typeof j.pieza !== 'string' || typeof j.pieza_sha256 !== 'string' || !RE_HEX64.test(j.pieza_sha256))) {
    return '`pieza` and `pieza_sha256` go together or not at all: it is not shown.'
  }
  if (conPieza && !piezas.has(j.pieza)) return `The part “${j.pieza}” is not in the assembly: it is not shown.`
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
  if (j.malla !== undefined && j.malla !== null) {
    const m = j.malla
    const n = (x) => Number.isInteger(x) && x >= 1 && x <= 4_000_000
    if (m.sistema !== 'pieza' && m.sistema !== 'conjunto') return '`malla.sistema` has to be `pieza` or `conjunto`: it is not shown.'
    if (m.sistema === 'pieza' && !conPieza) return '`malla.sistema` is `pieza`, but the simulation does not say which part: it is not shown.'
    if (m.unidad !== 'mm') return '`malla.unidad` has to be `mm`: it is not shown.'
    if (!n(m.n_vertices) || !n(m.n_triangulos)) return '`n_vertices` and `n_triangulos` have to be whole numbers from 1 to 4,000,000: it is not shown.'
    const v = await fichero(m.vertices, m.n_vertices * 12)
    const t = await fichero(m.triangulos, m.n_triangulos * 12)
    if (!v || !t) return 'The files of the mesh are missing or are not the size their numbers say: it is not shown.'
    malla = { sistema: m.sistema, unidad: 'mm', n_vertices: m.n_vertices, n_triangulos: m.n_triangulos, vertices: { id: v.id, bytes: v.bytes }, triangulos: { id: t.id, bytes: t.bytes } }
    for (const c of Array.isArray(j.campos) ? j.campos : []) {
      if (typeof c?.id !== 'string' || typeof c.nombre !== 'string' || typeof c.unidad !== 'string' || ![1, 3].includes(c.componentes) ||
        typeof c.min !== 'number' || typeof c.max !== 'number') return 'A field does not have the form of §9.2: it is not shown.'
      const d = await fichero(c.fichero, m.n_vertices * c.componentes * 4)
      if (!d) return `The file of the field “${c.id}” is missing or is not the size its numbers say: it is not shown.`
      campos.push({ id: c.id, nombre: c.nombre, unidad: c.unidad, componentes: c.componentes, min: c.min, max: c.max, tope_escala: c.tope_escala ?? null, datos: { id: d.id, bytes: d.bytes } })
    }
  } else if (Array.isArray(j.campos) && j.campos.length > 0) return '`campos` needs `malla`: it is not shown.'
  const imagenes = []
  for (const im of Array.isArray(j.imagenes) ? j.imagenes : []) {
    if (typeof im?.titulo !== 'string') return 'An image has no `titulo`: it is not shown.'
    const d = await fichero(im.fichero, null)
    if (!d || d.bytes > 16 * 1024 * 1024 || !d.b.subarray(0, 8).equals(FIRMA_PNG)) return `The image “${im.titulo}” is missing or is not a PNG of up to 16 MiB: it is not shown.`
    imagenes.push({ titulo: im.titulo, datos: { id: d.id, bytes: d.bytes } })
  }
  // §9.8 (la simulación «tal cual»): opcionales; si están, con sus reglas o la simulación no se enseña. `presentacion`
  // y `cargas` salen tal cual; `apoyos[].vertices`, como los demás ficheros (huella y bytes).
  const tal = {}
  if (j.presentacion !== undefined && j.presentacion !== null) {
    const motivo = motivoPresentacion(j.presentacion, campos)
    if (motivo) return motivo
    tal.presentacion = j.presentacion
  }
  if (j.cargas !== undefined && j.cargas !== null) {
    const motivo = motivoCargas(j.cargas, malla)
    if (motivo) return motivo
    tal.cargas = j.cargas
  }
  if (j.apoyos !== undefined && j.apoyos !== null) {
    if (!Array.isArray(j.apoyos) || j.apoyos.length > 16 || (j.apoyos.length > 0 && !malla)) return '`apoyos` has to be a list of up to 16, with a mesh: it is not shown.'
    tal.apoyos = []
    for (const a of j.apoyos) {
      if (typeof a?.tipo !== 'string' || a.tipo === '' || !textoCorto(a.texto)) return 'A support does not have the form of §9.8: it is not shown.'
      const d = await fichero(a.vertices, malla.n_vertices)
      if (!d || d.b.some((x) => x > 1)) return `The file of the support “${a.texto}” is missing, is not \`n_vertices\` bytes long or is not only 0 and 1: it is not shown.`
      tal.apoyos.push({ tipo: a.tipo, vertices: { id: d.id, bytes: d.bytes }, texto: a.texto })
    }
  }
  let alDia = null
  if (conPieza) alDia = (await huellaDe(cfg.proyecto, piezas.get(j.pieza).solido)).sha256 === j.pieza_sha256
  return {
    ficheros,
    salida: {
      id: j.id, tipo: j.tipo, titulo: j.titulo, pieza: conPieza ? j.pieza : null, generado: j.generado ?? null, al_dia: alDia,
      programas: j.programas ?? null, supuestos: j.supuestos, no_cubre: j.no_cubre, comprobacion: j.comprobacion ?? null,
      numeros: j.numeros ?? null, malla, campos, imagenes, ...tal,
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
  if (!campos.some((c) => c.id === p.campo)) return no('campo')
  const v = p.vista
  if (typeof v !== 'object' || v === null || !tresFinitos(v.desde) || esNulo(v.desde)) return no('vista.desde')
  if (!tresFinitos(v.arriba) || esNulo(v.arriba)) return no('vista.arriba')
  const [a, b] = [v.desde, v.arriba]
  const cruz = Math.hypot(a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
  if (cruz <= 1e-9 * Math.hypot(...a) * Math.hypot(...b)) return no('vista.arriba')
  if (p.deformada !== undefined && p.deformada !== null) {
    const d = p.deformada
    const c = campos.find((x) => x.id === d?.campo)
    if (!c || c.componentes !== 3 || !LONGITUDES.has(c.unidad)) return no('deformada.campo')
    if (typeof d.factor !== 'number' || !Number.isFinite(d.factor) || !(d.factor > 0) || d.factor > 1e6) return no('deformada.factor')
    if (d.contorno_sin_deformar !== undefined && typeof d.contorno_sin_deformar !== 'boolean') return no('deformada.contorno_sin_deformar')
  }
  for (const k of ['aristas', 'luces']) if (p[k] !== undefined && typeof p[k] !== 'boolean') return no(k)
  return null
}

/** §9.8: por qué unas `cargas` no valen, o null. */
function motivoCargas(cs, malla) {
  if (!Array.isArray(cs) || cs.length > 64 || (cs.length > 0 && !malla)) return '`cargas` has to be a list of up to 64, with a mesh: it is not shown.'
  for (const c of cs) {
    if (c?.tipo !== 'fuerza' || !tresFinitos(c.punto) || !tresFinitos(c.vector) || esNulo(c.vector) || typeof c.unidad !== 'string' || !textoCorto(c.texto)) {
      return 'A load does not have the form of §9.8: it is not shown.'
    }
  }
  return null
}
