// La puerta de entrada: todo lo que llega del servicio se comprueba y se normaliza aquí, una vez, antes de que lo
// use ningún componente (contrato §7.1: «cada campo que usa se comprueba antes de usarlo»). Lo que no tiene la forma
// del contrato no pasa: o la respuesta entera es «rara» (`RespuestaRara`, con el campo que falla) o la entrada suelta
// se aparta con su campo (`raros`), y su sitio en la pantalla lo dice. Nada se indexa con claves que vienen de fuera
// en objetos literales: lo que se busca por clave va en un Map.

import { motivoColocacionNoValida, type Colocacion, type Vec3 } from '../dominio/colocacion.ts'
import type {
  ApoyoSimulacion, Aviso, CampoSimulacion, CargaAplicada, CargaDelConjunto, ComponenteDelConjunto, ConjuntoEnLista, ConjuntoLeido, ConjuntoServido, DatosRef,
  EntradaResumen, Falta, FichaServida, MallaDePieza, MallaSimulacion, PiezaDelConjunto, PiezaServida, PresentacionSimulacion, Proyecto,
  ReciboEntero, ReciboRaro, ReciboResumen, Recibos, Salud, Simulacion, SimulacionRara, Simulaciones, Sobre, Umbral, UnionDelConjunto,
} from './tipos.ts'
import { t } from '../idioma/idioma.ts'

/** Una respuesta del servicio que no tiene la forma del contrato. `campo` dice cuál falla. */
export class RespuestaRara extends Error {
  readonly campo: string
  constructor(campo: string, que = t('datos.que.forma')) {
    super(t('datos.rara', { campo, que }))
    this.campo = campo
  }
}

type Obj = Record<string, unknown>

const esObjeto = (x: unknown): x is Obj => typeof x === 'object' && x !== null && !Array.isArray(x)
const texto = (x: unknown): string | null => (typeof x === 'string' ? x : null)
const numero = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null)
const logico = (x: unknown): boolean | null => (typeof x === 'boolean' ? x : null)
const HEX64 = /^[0-9a-f]{64}$/
const ID_CONJUNTO = /^[A-Za-z0-9_-]+$/

/** Lee el campo propio `k` (nunca uno heredado de Object.prototype, como `__proto__` o `constructor`). */
function campo(o: Obj, k: string): unknown {
  return Object.hasOwn(o, k) ? o[k] : undefined
}

function esVec3(v: unknown): v is Vec3 {
  return Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && Number.isFinite(x))
}

function raiz(j: unknown, nombre: string): Obj {
  if (!esObjeto(j)) throw new RespuestaRara(nombre, t('datos.que.objetoJson'))
  return j
}

function lista(o: Obj, k: string, donde: string): unknown[] {
  const v = campo(o, k)
  if (!Array.isArray(v)) throw new RespuestaRara(`${donde}${k}`, t(v === undefined ? 'datos.que.falta' : 'datos.que.lista'))
  return v
}

function avisos(v: unknown): Aviso[] {
  if (!Array.isArray(v)) return []
  const salida: Aviso[] = []
  for (const a of v) {
    if (!esObjeto(a)) continue
    salida.push({ codigo: texto(campo(a, 'code')) ?? 'aviso', ruta: texto(campo(a, 'path')), texto: texto(campo(a, 'text')) ?? '' })
  }
  return salida
}

// ---------------------------------------------------------------- §4.1 salud

export function leerSalud(j: unknown): Salud {
  const o = raiz(j, 'salud')
  const p = campo(o, 'project')
  const e = campo(o, 'state')
  return {
    version: texto(campo(o, 'version')),
    proyecto: esObjeto(p) ? { nombre: texto(campo(p, 'name')), carpeta: texto(campo(p, 'folder')) } : { nombre: null, carpeta: null },
    estado: esObjeto(e) ? { carpeta: texto(campo(e, 'folder')) } : null,
  }
}

// ---------------------------------------------------------------- §4.2 proyecto

export function leerProyecto(j: unknown): Proyecto {
  const o = raiz(j, 'project')
  const conjuntos: ConjuntoEnLista[] = []
  const raros: string[] = []
  lista(o, 'assemblies', '').forEach((c, i) => {
    if (!esObjeto(c)) return void raros.push(`assemblies[${i}] ${t('datos.que.objeto')}`)
    const id = texto(campo(c, 'id'))
    if (id === null || !ID_CONJUNTO.test(id)) return void raros.push(`assemblies[${i}].id ${t('datos.que.identificador')}`)
    if (conjuntos.some((x) => x.id === id)) return void raros.push(`assemblies[${i}].id ${t('datos.que.repetido', { id })}`)
    const nombre = texto(campo(c, 'name'))
    conjuntos.push({ id, nombre: nombre !== null && nombre.trim() !== '' ? nombre : null })
  })
  return { nombre: texto(campo(o, 'name')), carpeta: texto(campo(o, 'folder')), conjuntos, avisos: avisos(campo(o, 'warnings')), raros }
}

// ---------------------------------------------------------------- §4.3 conjunto

function colocacion(v: unknown): { colocacion: Colocacion | null; motivoColocacion: string | null } {
  const motivo = motivoColocacionNoValida(v)
  if (motivo) return { colocacion: null, motivoColocacion: motivo }
  const o = v as Obj
  const g = campo(o, 'rotation')
  const giro = esObjeto(g) ? { axis: campo(g, 'axis') as Vec3, degrees: campo(g, 'degrees') as number } : null
  return { colocacion: { position_mm: campo(o, 'position_mm') as Vec3, rotation: giro }, motivoColocacion: null }
}

function idDe(o: Obj): string | null {
  const id = texto(campo(o, 'id'))
  return id !== null && id !== '' ? id : null
}

function leerConjuntoJson(v: unknown): ConjuntoLeido {
  const raros: string[] = []
  const listasRaras: string[] = []
  if (!esObjeto(v)) throw new RespuestaRara('assembly', t('datos.que.objeto'))
  const deLista = (k: string): unknown[] => {
    const x = campo(v, k)
    if (x === undefined || x === null) return []
    if (!Array.isArray(x)) {
      raros.push(`${k} ${t('datos.que.lista')}`)
      listasRaras.push(k)
      return []
    }
    return x
  }
  const piezas: PiezaDelConjunto[] = deLista('parts').map((p, i) => {
    if (!esObjeto(p)) {
      raros.push(`parts[${i}] ${t('datos.que.objeto')}`)
      return { id: null, solido: null, colocacion: null, motivoColocacion: t('datos.piezaNoObjeto') }
    }
    return { id: idDe(p), solido: texto(campo(p, 'solid')), ...colocacion(campo(p, 'placement')) }
  })
  const componentes: ComponenteDelConjunto[] = deLista('components').map((c, i) => {
    if (!esObjeto(c)) {
      raros.push(`components[${i}] ${t('datos.que.objeto')}`)
      return { id: null, ficha: null, colocacion: null, motivoColocacion: t('datos.componenteNoObjeto') }
    }
    return { id: idDe(c), ficha: texto(campo(c, 'datasheet')), ...colocacion(campo(c, 'placement')) }
  })
  const uniones: UnionDelConjunto[] = deLista('connections').map((u, i) => {
    if (!esObjeto(u)) {
      raros.push(`connections[${i}] ${t('datos.que.objeto')}`)
      return { id: null, tipo: null, une: null, designacion: null, posicion_mm: null, eje: null }
    }
    const une = campo(u, 'joins')
    const tor = campo(u, 'screw')
    return {
      id: idDe(u), tipo: texto(campo(u, 'type')),
      une: Array.isArray(une) && une.every((x) => typeof x === 'string') ? (une as string[]) : null,
      designacion: esObjeto(tor) ? texto(campo(tor, 'designation')) : null,
      posicion_mm: campo(u, 'position_mm'), eje: campo(u, 'axis'),
    }
  })
  const cargas: CargaDelConjunto[] = deLista('payloads').map((c, i) => {
    if (!esObjeto(c)) {
      raros.push(`payloads[${i}] ${t('datos.que.objeto')}`)
      return { id: null, masa_g: null }
    }
    const masa = campo(c, 'mass_g')
    return { id: idDe(c), masa_g: typeof masa === 'number' && Number.isFinite(masa) && masa > 0 ? masa : null }
  })
  const g = campo(v, 'gravity')
  let gravedad: Vec3 | null = null
  if (g !== undefined && g !== null) {
    if (esVec3(g) && Math.hypot(...g) > 0) gravedad = g
    else raros.push(`gravity ${t('datos.que.gravedad')}`)
  }
  const nombre = texto(campo(v, 'name'))
  return { nombre: nombre !== null && nombre.trim() !== '' ? nombre : null, gravedad, piezas, componentes, uniones, cargas, montaje: campo(v, 'assembly_steps'), raros, listasRaras }
}

function mallaDePieza(m: unknown, donde: string): MallaDePieza {
  const rara = (c: string): MallaDePieza => ({ disponible: false, motivo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `${donde}.${c}` }) })
  if (!esObjeto(m)) return rara('mesh')
  const disponible = campo(m, 'available')
  if (disponible === true) {
    const id = texto(campo(m, 'id'))
    if (id === null || !HEX64.test(id)) return rara('mesh.id')
    const tri = campo(m, 'triangles')
    return { disponible: true, id, origen: texto(campo(m, 'origin')) ?? 'desconocido', triangulos: typeof tri === 'number' && Number.isInteger(tri) && tri >= 0 ? tri : null }
  }
  if (disponible === false) {
    const motivo = texto(campo(m, 'reason')) ?? 'sin_motivo'
    return { disponible: false, motivo, texto: texto(campo(m, 'text')) ?? t('datos.sinMalla', { motivo }) }
  }
  return rara('mesh.available')
}

export function leerConjunto(j: unknown): ConjuntoServido {
  const o = raiz(j, 'conjunto servido')
  const id = texto(campo(o, 'id'))
  if (id === null) throw new RespuestaRara('id', t('datos.que.textoFalta'))
  const conjunto = leerConjuntoJson(campo(o, 'assembly'))
  const raros: string[] = []
  const piezas: PiezaServida[] = lista(o, 'parts', '').map((p, i) => {
    if (!esObjeto(p)) {
      raros.push(`parts[${i}] ${t('datos.que.objeto')}`)
      return { id: null, indice: i, solido: { ruta: null, tipo: 'desconocido' }, malla: { disponible: false, motivo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `parts[${i}]` }) } }
    }
    const s = campo(p, 'solid')
    return {
      id: idDe(p), indice: i,
      solido: esObjeto(s) ? { ruta: texto(campo(s, 'path')), tipo: texto(campo(s, 'type')) ?? 'desconocido' } : { ruta: null, tipo: 'desconocido' },
      malla: mallaDePieza(campo(p, 'mesh'), `parts[${i}]`),
    }
  })
  const fichas = new Map<string, FichaServida>()
  const f = campo(o, 'datasheets')
  if (esObjeto(f)) {
    for (const [ruta, v] of Object.entries(f)) {
      if (!esObjeto(v)) {
        fichas.set(ruta, { error: { codigo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `datasheets.${ruta}` }) } })
        continue
      }
      const e = campo(v, 'error')
      if (esObjeto(e)) fichas.set(ruta, { error: { codigo: texto(campo(e, 'code')) ?? 'error', texto: texto(campo(e, 'text')) ?? t('datos.fichaNoLeida') } })
      else if (Object.hasOwn(v, 'datasheet')) fichas.set(ruta, { ficha: campo(v, 'datasheet') })
      else fichas.set(ruta, { error: { codigo: 'respuesta_rara', texto: t('datos.ilegibleFalta', { campo: `datasheets.${ruta}.datasheet` }) } })
    }
  } else if (f !== undefined) raros.push(`datasheets ${t('datos.que.objeto')}`)
  return { id, ruta: texto(campo(o, 'path')), conjunto, piezas, fichas, avisos: avisos(campo(o, 'warnings')), raros }
}

// ---------------------------------------------------------------- §4.4 recibos de un conjunto

function sobre(v: unknown): Sobre | null {
  if (!esObjeto(v)) return null
  const tipo = campo(v, 'type')
  if (tipo === 'assembly') return { tipo: 'conjunto' }
  if (tipo === 'part') {
    const p = texto(campo(v, 'part'))
    return p !== null && p !== '' ? { tipo: 'pieza', pieza: p } : null
  }
  return null
}

function entradas(v: unknown): EntradaResumen[] | null {
  if (!Array.isArray(v)) return null
  const salida: EntradaResumen[] = []
  for (const e of v) {
    if (!esObjeto(e)) return null
    const al = campo(e, 'up_to_date')
    if (typeof al !== 'boolean') return null
    salida.push({ papel: texto(campo(e, 'role')), ruta: texto(campo(e, 'path')), sha256_hoy: texto(campo(e, 'sha256_now')), al_dia: al })
  }
  return salida
}

function textos(v: unknown): string[] | null {
  return Array.isArray(v) && v.every((x) => typeof x === 'string') ? (v as string[]) : null
}

/** Una fila de §4.4: el resumen comprobado, o el campo que no se entiende. */
export function leerReciboResumen(r: unknown, i: number): ReciboResumen | ReciboRaro {
  if (!esObjeto(r)) return { indice: i, ruta: null, campo: `receipts[${i}]` }
  const ruta = texto(campo(r, 'path'))
  const raro = (c: string): ReciboRaro => ({ indice: i, ruta, campo: c })
  const id = texto(campo(r, 'id'))
  if (id === null || !HEX64.test(id)) return raro('id')
  if (ruta === null) return raro('path')
  const s = sobre(campo(r, 'target'))
  if (!s) return raro('target')
  const alDia = campo(r, 'up_to_date')
  if (typeof alDia !== 'boolean') return raro('up_to_date')
  const ents = entradas(campo(r, 'inputs'))
  if (!ents) return raro('inputs')
  const cot = texto(campo(r, 'cross_check'))
  return {
    id, ruta, sobre: s, al_dia: alDia, entradas: ents,
    cotejo: cot ?? 'desconocido',
    orden: texto(campo(r, 'command')),
    version_orden: texto(campo(r, 'command_version')),
    version_hoy: texto(campo(r, 'version_now')),
    veredicto: texto(campo(r, 'verdict')),
    codigo: texto(campo(r, 'code')),
    mensaje: texto(campo(r, 'message')),
    completo: logico(campo(r, 'complete')),
    generado: texto(campo(r, 'generated_at')),
    segundos: numero(campo(r, 'seconds')),
    no_cubre: textos(campo(r, 'does_not_cover')),
  }
}

export const esRaro = (x: ReciboResumen | ReciboRaro): x is ReciboRaro => 'campo' in x

export function leerRecibos(j: unknown): Recibos {
  const o = raiz(j, 'receipts')
  const recibos: ReciboResumen[] = []
  const raros: ReciboRaro[] = []
  lista(o, 'receipts', '').forEach((r, i) => {
    const x = leerReciboResumen(r, i)
    if (esRaro(x)) raros.push(x)
    else recibos.push(x)
  })
  const faltan: Falta[] = []
  const fl = campo(o, 'missing')
  if (Array.isArray(fl)) {
    for (const f of fl) {
      if (!esObjeto(f)) continue
      const orden = texto(campo(f, 'command'))
      const s = sobre(campo(f, 'target'))
      if (orden !== null && s) faltan.push({ orden, sobre: s })
    }
  }
  return { recibos, raros, faltan }
}

// ---------------------------------------------------------------- §9.3 simulaciones de un conjunto

const ID_SIMULACION = /^[a-z0-9_-]{1,64}$/
const TOPE_MALLA = 4_000_000
const esEntero = (x: unknown, min: number, max: number): x is number => typeof x === 'number' && Number.isInteger(x) && x >= min && x <= max

/** Una entrada de la lista que no cumple el contrato: lleva el campo que falla. */
class SimulacionNoValida extends Error {
  readonly campo: string
  constructor(campo: string) {
    super(campo)
    this.campo = campo
  }
}

function datosRef(v: unknown, campoDe: string, bytes: number | null): DatosRef {
  if (!esObjeto(v)) throw new SimulacionNoValida(campoDe)
  const id = texto(campo(v, 'id'))
  const b = campo(v, 'bytes')
  if (id === null || !HEX64.test(id) || !esEntero(b, 0, Number.MAX_SAFE_INTEGER) || (bytes !== null && b !== bytes)) throw new SimulacionNoValida(campoDe)
  return { id, bytes: b }
}

function mallaSimulacion(v: unknown, pieza: string | null): MallaSimulacion | null {
  if (v === null) return null
  if (!esObjeto(v)) throw new SimulacionNoValida('mesh')
  const sistema = campo(v, 'frame')
  // «pieza» sin pieza no se puede colocar.
  if ((sistema !== 'part' && sistema !== 'assembly') || (sistema === 'part' && pieza === null)) throw new SimulacionNoValida('mesh.frame')
  if (campo(v, 'unit') !== 'mm') throw new SimulacionNoValida('mesh.unit')
  const nv = campo(v, 'n_vertices')
  const nt = campo(v, 'n_triangles')
  if (!esEntero(nv, 1, TOPE_MALLA)) throw new SimulacionNoValida('mesh.n_vertices')
  if (!esEntero(nt, 1, TOPE_MALLA)) throw new SimulacionNoValida('mesh.n_triangles')
  return {
    sistema, n_vertices: nv, n_triangulos: nt,
    vertices: datosRef(campo(v, 'vertices'), 'mesh.vertices', nv * 12),
    triangulos: datosRef(campo(v, 'triangles'), 'mesh.triangles', nt * 12),
  }
}

function camposSimulacion(v: unknown, m: MallaSimulacion | null): CampoSimulacion[] {
  if (!Array.isArray(v)) throw new SimulacionNoValida('fields')
  if (v.length > 0 && m === null) throw new SimulacionNoValida('fields')
  const ids = new Set<string>()
  return v.map((c, i) => {
    const donde = `fields[${i}]`
    if (!esObjeto(c)) throw new SimulacionNoValida(donde)
    const id = texto(campo(c, 'id'))
    if (id === null || id === '' || ids.has(id)) throw new SimulacionNoValida(`${donde}.id`)
    ids.add(id)
    const nombre = texto(campo(c, 'name'))
    if (nombre === null) throw new SimulacionNoValida(`${donde}.name`)
    const unidad = texto(campo(c, 'unit'))
    if (unidad === null) throw new SimulacionNoValida(`${donde}.unit`)
    const componentes = campo(c, 'components')
    if (componentes !== 1 && componentes !== 3) throw new SimulacionNoValida(`${donde}.components`)
    const min = numero(campo(c, 'min'))
    if (min === null) throw new SimulacionNoValida(`${donde}.min`)
    const max = numero(campo(c, 'max'))
    if (max === null || max < min) throw new SimulacionNoValida(`${donde}.max`)
    const te = campo(c, 'scale_cap')
    const tope = te === null || te === undefined ? null : numero(te)
    // Un tope que no deja escala (por debajo del mínimo, o que no es un número) no se puede pintar.
    if ((te !== null && te !== undefined && tope === null) || (tope !== null && !(tope > min))) throw new SimulacionNoValida(`${donde}.scale_cap`)
    return { id, nombre, unidad, componentes, min, max, tope_escala: tope, datos: datosRef(campo(c, 'data'), `${donde}.data`, m!.n_vertices * componentes * 4) }
  })
}

function leerSimulacion(s: unknown, i: number, vistas: Set<string>): Simulacion {
  if (!esObjeto(s)) throw new SimulacionNoValida(`simulations[${i}]`)
  const id = texto(campo(s, 'id'))
  if (id === null || !ID_SIMULACION.test(id) || vistas.has(id)) throw new SimulacionNoValida('id')
  vistas.add(id)
  const tipo = texto(campo(s, 'type'))
  if (tipo === null) throw new SimulacionNoValida('type')
  const titulo = texto(campo(s, 'title'))
  if (titulo === null) throw new SimulacionNoValida('title')
  const pz = campo(s, 'part')
  if (pz !== null && (typeof pz !== 'string' || pz === '')) throw new SimulacionNoValida('part')
  const alDia = campo(s, 'up_to_date')
  if (alDia !== null && typeof alDia !== 'boolean') throw new SimulacionNoValida('up_to_date')
  const supuestos = textos(campo(s, 'assumptions'))
  if (supuestos === null) throw new SimulacionNoValida('assumptions')
  // §9.1: su «no cubre» se enseña siempre; una simulación sin él no se enseña.
  const noCubre = textos(campo(s, 'does_not_cover'))
  if (noCubre === null || noCubre.length === 0) throw new SimulacionNoValida('does_not_cover')
  const malla = mallaSimulacion(campo(s, 'mesh'), pz)
  const campos = camposSimulacion(campo(s, 'fields'), malla)
  const im = campo(s, 'images')
  if (!Array.isArray(im)) throw new SimulacionNoValida('images')
  const imagenes = im.map((x, k) => {
    const titulo = esObjeto(x) ? texto(campo(x, 'title')) : null
    if (!esObjeto(x) || titulo === null) throw new SimulacionNoValida(`images[${k}]`)
    if (!esObjeto(campo(x, 'data'))) throw new SimulacionNoValida(`images[${k}]`)
    return { titulo, datos: datosRef(campo(x, 'data'), `images[${k}].data`, null) }
  })
  const presentacion = presentacionSimulacion(campo(s, 'presentation'), campos)
  const cargas = cargasSimulacion(campo(s, 'loads'), malla)
  const apoyos = apoyosSimulacion(campo(s, 'support_points'), malla)
  // Lo de quien simuló, tal cual: lo que no es del tipo esperado va null y la fila se enseña igual (§7.1).
  const prog = campo(s, 'programs')
  const nums = campo(s, 'numbers')
  const comp = campo(s, 'check')
  return {
    id, tipo, titulo, pieza: pz, generado: texto(campo(s, 'generated_at')), al_dia: alDia, supuestos, no_cubre: noCubre, malla, campos, imagenes,
    programas: Array.isArray(prog)
      ? prog.filter(esObjeto).map((p) => ({ nombre: texto(campo(p, 'name')), version: texto(campo(p, 'version')), licencia: texto(campo(p, 'license')) }))
      : null,
    numeros: Array.isArray(nums)
      ? nums.filter(esObjeto).map((n) => ({ nombre: texto(campo(n, 'name')), valor: campo(n, 'value') ?? null, unidad: texto(campo(n, 'unit')), nota: texto(campo(n, 'note')) }))
      : null,
    comprobacion: esObjeto(comp) ? { texto: texto(campo(comp, 'text')), error_pct: numero(campo(comp, 'error_pct')) } : null,
    presentacion, cargas, apoyos,
  }
}

// §9.8 (la simulación «tal cual»): opcionales; si están y no cumplen sus reglas, la simulación entera es rara (nunca
// media presentación). Lo que falta dentro de la presentación va de serie: sin deformada, sin aristas, con luces.
const TOPE_CARGAS = 64
const TOPE_APOYOS = 16
const TOPE_TEXTO_SIM = 200
const UNIDADES_DE_LONGITUD = new Set(['mm', 'm', 'um', '\u00b5m'])

/** Tres números finitos, o null. */
function tres(v: unknown): [number, number, number] | null {
  if (!Array.isArray(v) || v.length !== 3 || !v.every((x) => typeof x === 'number' && Number.isFinite(x))) return null
  return [v[0], v[1], v[2]]
}
const nulo = (v: [number, number, number]) => v[0] === 0 && v[1] === 0 && v[2] === 0
function paralelos(a: [number, number, number], b: [number, number, number]): boolean {
  const c = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
  return Math.hypot(...c) <= 1e-9 * Math.hypot(...a) * Math.hypot(...b)
}
function opcionalBooleano(o: Record<string, unknown>, clave: string, serie: boolean, donde: string): boolean {
  const v = campo(o, clave)
  if (v === undefined || v === null) return serie
  if (typeof v !== 'boolean') throw new SimulacionNoValida(`${donde}.${clave}`)
  return v
}

function presentacionSimulacion(v: unknown, campos: CampoSimulacion[]): PresentacionSimulacion | null {
  if (v === undefined || v === null) return null
  if (!esObjeto(v)) throw new SimulacionNoValida('presentation')
  const c = texto(campo(v, 'field'))
  if (c === null || !campos.some((x) => x.id === c)) throw new SimulacionNoValida('presentation.field')
  const vista = campo(v, 'view')
  if (!esObjeto(vista)) throw new SimulacionNoValida('presentation.view')
  const desde = tres(campo(vista, 'from'))
  if (desde === null || nulo(desde)) throw new SimulacionNoValida('presentation.view.from')
  const arriba = tres(campo(vista, 'up'))
  if (arriba === null || nulo(arriba) || paralelos(desde, arriba)) throw new SimulacionNoValida('presentation.view.up')
  let deformada: PresentacionSimulacion['deformada'] = null
  const d = campo(v, 'deformed')
  if (d !== undefined && d !== null) {
    if (!esObjeto(d)) throw new SimulacionNoValida('presentation.deformed')
    const dc = texto(campo(d, 'field'))
    const cd = campos.find((x) => x.id === dc)
    // La deformada sale de un desplazamiento: 3 componentes y unidad de longitud (§9.8).
    if (!cd || cd.componentes !== 3 || !UNIDADES_DE_LONGITUD.has(cd.unidad)) throw new SimulacionNoValida('presentation.deformed.field')
    const factor = campo(d, 'factor')
    if (typeof factor !== 'number' || !Number.isFinite(factor) || !(factor > 0) || factor > 1e6) throw new SimulacionNoValida('presentation.deformed.factor')
    deformada = { campo: cd.id, factor, contorno_sin_deformar: opcionalBooleano(d, 'undeformed_outline', false, 'presentation.deformed') }
  }
  // Si deja cambiar la fuerza (F1): tal cual, sin mirarla aquí; mal formada no aparta la simulación (se lee al usarla).
  const reescalar = campo(v, 'rescale_load')
  return {
    campo: c, deformada, vista: { desde, arriba },
    aristas: opcionalBooleano(v, 'edges', false, 'presentation'),
    luces: opcionalBooleano(v, 'lights', true, 'presentation'),
    ...(reescalar !== undefined && reescalar !== null ? { reescalar_carga: reescalar } : {}),
  }
}

function textoCorto(v: unknown, donde: string): string {
  const s = texto(v)
  if (s === null || s.length > TOPE_TEXTO_SIM) throw new SimulacionNoValida(donde)
  return s
}

function cargasSimulacion(v: unknown, malla: MallaSimulacion | null): CargaAplicada[] {
  if (v === undefined || v === null) return []
  if (!Array.isArray(v) || v.length > TOPE_CARGAS || (v.length > 0 && malla === null)) throw new SimulacionNoValida('loads')
  return v.map((x, i) => {
    const donde = `loads[${i}]`
    if (!esObjeto(x)) throw new SimulacionNoValida(donde)
    if (campo(x, 'type') !== 'force') throw new SimulacionNoValida(`${donde}.type`)
    const punto = tres(campo(x, 'point'))
    if (punto === null) throw new SimulacionNoValida(`${donde}.point`)
    const vector = tres(campo(x, 'vector'))
    if (vector === null || nulo(vector)) throw new SimulacionNoValida(`${donde}.vector`)
    const unidad = texto(campo(x, 'unit'))
    if (unidad === null) throw new SimulacionNoValida(`${donde}.unit`)
    return { tipo: 'fuerza' as const, punto, vector, unidad, texto: textoCorto(campo(x, 'text'), `${donde}.text`) }
  })
}

function apoyosSimulacion(v: unknown, malla: MallaSimulacion | null): ApoyoSimulacion[] {
  if (v === undefined || v === null) return []
  if (!Array.isArray(v) || v.length > TOPE_APOYOS || (v.length > 0 && malla === null)) throw new SimulacionNoValida('support_points')
  return v.map((x, i) => {
    const donde = `support_points[${i}]`
    if (!esObjeto(x)) throw new SimulacionNoValida(donde)
    const tipo = texto(campo(x, 'type'))
    if (tipo === null || tipo === '') throw new SimulacionNoValida(`${donde}.type`)
    return { tipo, vertices: datosRef(campo(x, 'vertices'), `${donde}.vertices`, malla!.n_vertices), texto: textoCorto(campo(x, 'text'), `${donde}.text`) }
  })
}

/** §9.3. `pedido`: el conjunto que se pidió (una lista de otro conjunto no se entiende). */
export function leerSimulaciones(j: unknown, pedido: string): Simulaciones {
  const o = raiz(j, 'simulations')
  const conjunto = texto(campo(o, 'assembly'))
  if (conjunto !== pedido) throw new RespuestaRara('assembly', t('datos.que.noPedido', { pedido }))
  const simulaciones: Simulacion[] = []
  const raras: SimulacionRara[] = []
  const vistas = new Set<string>()
  lista(o, 'simulations', '').forEach((s, i) => {
    try {
      simulaciones.push(leerSimulacion(s, i, vistas))
    } catch (e) {
      if (!(e instanceof SimulacionNoValida)) throw e
      const id = esObjeto(s) ? texto(campo(s, 'id')) : null
      raras.push({ indice: i, id: e.campo === 'id' || id === null || !ID_SIMULACION.test(id) ? null : id, campo: e.campo })
    }
  })
  return { conjunto, simulaciones, raras, avisos: avisos(campo(o, 'warnings')) }
}

// ---------------------------------------------------------------- §4.5 recibo entero

export function leerRecibo(j: unknown): ReciboEntero {
  const o = raiz(j, 'recibo servido')
  const id = texto(campo(o, 'id'))
  if (id === null || !HEX64.test(id)) throw new RespuestaRara('id', t('datos.que.huella'))
  const r = campo(o, 'receipt')
  if (!esObjeto(r)) throw new RespuestaRara('receipt', t('datos.que.objetoFalta'))
  const raros: string[] = []
  let umbrales: Umbral[] | null = null
  const u = campo(r, 'thresholds')
  if (esObjeto(u)) {
    umbrales = Object.entries(u).map(([clave, x]) => {
      if (!esObjeto(x)) {
        raros.push(`thresholds.${clave}`)
        return { clave, valor: x, unidad: null, origen: null, detalle: null }
      }
      return { clave, valor: campo(x, 'value'), unidad: texto(campo(x, 'unit')), origen: texto(campo(x, 'origin')), detalle: texto(campo(x, 'origin_detail')) }
    })
  } else if (u !== undefined) raros.push('thresholds')
  let herramientas: { nombre: string; version: string }[] | null = null
  const h = campo(r, 'tools')
  if (Array.isArray(h)) {
    herramientas = h.filter(esObjeto).map((x) => ({ nombre: texto(campo(x, 'name')) ?? t('comun.desconocido'), version: texto(campo(x, 'version')) ?? t('comun.desconocido') }))
  } else if (h !== undefined) raros.push('tools')
  const a = campo(r, 'scope')
  if (a !== undefined && !esObjeto(a)) raros.push('scope')
  return {
    id,
    al_dia: logico(campo(o, 'up_to_date')),
    cotejo: texto(campo(o, 'cross_check')),
    que_si_funcionaria: texto(campo(r, 'what_would_work')),
    medido_sobre: esObjeto(a) ? texto(campo(a, 'measured_on')) : null,
    umbrales, herramientas, datos: campo(r, 'data'), raros,
  }
}
