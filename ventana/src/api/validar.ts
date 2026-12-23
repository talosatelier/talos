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
    salida.push({ codigo: texto(campo(a, 'codigo')) ?? 'aviso', ruta: texto(campo(a, 'ruta')), texto: texto(campo(a, 'texto')) ?? '' })
  }
  return salida
}

// ---------------------------------------------------------------- §4.1 salud

export function leerSalud(j: unknown): Salud {
  const o = raiz(j, 'salud')
  const p = campo(o, 'proyecto')
  const e = campo(o, 'estado')
  return {
    version: texto(campo(o, 'version')),
    proyecto: esObjeto(p) ? { nombre: texto(campo(p, 'nombre')), carpeta: texto(campo(p, 'carpeta')) } : { nombre: null, carpeta: null },
    estado: esObjeto(e) ? { carpeta: texto(campo(e, 'carpeta')) } : null,
  }
}

// ---------------------------------------------------------------- §4.2 proyecto

export function leerProyecto(j: unknown): Proyecto {
  const o = raiz(j, 'proyecto')
  const conjuntos: ConjuntoEnLista[] = []
  const raros: string[] = []
  lista(o, 'conjuntos', '').forEach((c, i) => {
    if (!esObjeto(c)) return void raros.push(`conjuntos[${i}] ${t('datos.que.objeto')}`)
    const id = texto(campo(c, 'id'))
    if (id === null || !ID_CONJUNTO.test(id)) return void raros.push(`conjuntos[${i}].id ${t('datos.que.identificador')}`)
    if (conjuntos.some((x) => x.id === id)) return void raros.push(`conjuntos[${i}].id ${t('datos.que.repetido', { id })}`)
    const nombre = texto(campo(c, 'nombre'))
    conjuntos.push({ id, nombre: nombre !== null && nombre.trim() !== '' ? nombre : null })
  })
  return { nombre: texto(campo(o, 'nombre')), carpeta: texto(campo(o, 'carpeta')), conjuntos, avisos: avisos(campo(o, 'avisos')), raros }
}

// ---------------------------------------------------------------- §4.3 conjunto

function colocacion(v: unknown): { colocacion: Colocacion | null; motivoColocacion: string | null } {
  const motivo = motivoColocacionNoValida(v)
  if (motivo) return { colocacion: null, motivoColocacion: motivo }
  const o = v as Obj
  const g = campo(o, 'giro')
  const giro = esObjeto(g) ? { eje: campo(g, 'eje') as Vec3, grados: campo(g, 'grados') as number } : null
  return { colocacion: { posicion_mm: campo(o, 'posicion_mm') as Vec3, giro }, motivoColocacion: null }
}

function idDe(o: Obj): string | null {
  const id = texto(campo(o, 'id'))
  return id !== null && id !== '' ? id : null
}

function leerConjuntoJson(v: unknown): ConjuntoLeido {
  const raros: string[] = []
  const listasRaras: string[] = []
  if (!esObjeto(v)) throw new RespuestaRara('conjunto', t('datos.que.objeto'))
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
  const piezas: PiezaDelConjunto[] = deLista('piezas').map((p, i) => {
    if (!esObjeto(p)) {
      raros.push(`piezas[${i}] ${t('datos.que.objeto')}`)
      return { id: null, solido: null, colocacion: null, motivoColocacion: t('datos.piezaNoObjeto') }
    }
    return { id: idDe(p), solido: texto(campo(p, 'solido')), ...colocacion(campo(p, 'colocacion')) }
  })
  const componentes: ComponenteDelConjunto[] = deLista('componentes').map((c, i) => {
    if (!esObjeto(c)) {
      raros.push(`componentes[${i}] ${t('datos.que.objeto')}`)
      return { id: null, ficha: null, colocacion: null, motivoColocacion: t('datos.componenteNoObjeto') }
    }
    return { id: idDe(c), ficha: texto(campo(c, 'ficha')), ...colocacion(campo(c, 'colocacion')) }
  })
  const uniones: UnionDelConjunto[] = deLista('uniones').map((u, i) => {
    if (!esObjeto(u)) {
      raros.push(`uniones[${i}] ${t('datos.que.objeto')}`)
      return { id: null, tipo: null, une: null, designacion: null, posicion_mm: null, eje: null }
    }
    const une = campo(u, 'une')
    const tor = campo(u, 'tornillo')
    return {
      id: idDe(u), tipo: texto(campo(u, 'tipo')),
      une: Array.isArray(une) && une.every((x) => typeof x === 'string') ? (une as string[]) : null,
      designacion: esObjeto(tor) ? texto(campo(tor, 'designacion')) : null,
      posicion_mm: campo(u, 'posicion_mm'), eje: campo(u, 'eje'),
    }
  })
  const cargas: CargaDelConjunto[] = deLista('cargas').map((c, i) => {
    if (!esObjeto(c)) {
      raros.push(`cargas[${i}] ${t('datos.que.objeto')}`)
      return { id: null, masa_g: null }
    }
    const masa = campo(c, 'masa_g')
    return { id: idDe(c), masa_g: typeof masa === 'number' && Number.isFinite(masa) && masa > 0 ? masa : null }
  })
  const g = campo(v, 'gravedad')
  let gravedad: Vec3 | null = null
  if (g !== undefined && g !== null) {
    if (esVec3(g) && Math.hypot(...g) > 0) gravedad = g
    else raros.push(`gravedad ${t('datos.que.gravedad')}`)
  }
  const nombre = texto(campo(v, 'nombre'))
  return { nombre: nombre !== null && nombre.trim() !== '' ? nombre : null, gravedad, piezas, componentes, uniones, cargas, montaje: campo(v, 'montaje'), raros, listasRaras }
}

function mallaDePieza(m: unknown, donde: string): MallaDePieza {
  const rara = (c: string): MallaDePieza => ({ disponible: false, motivo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `${donde}.${c}` }) })
  if (!esObjeto(m)) return rara('malla')
  const disponible = campo(m, 'disponible')
  if (disponible === true) {
    const id = texto(campo(m, 'id'))
    if (id === null || !HEX64.test(id)) return rara('malla.id')
    const tri = campo(m, 'triangulos')
    return { disponible: true, id, origen: texto(campo(m, 'origen')) ?? 'desconocido', triangulos: typeof tri === 'number' && Number.isInteger(tri) && tri >= 0 ? tri : null }
  }
  if (disponible === false) {
    const motivo = texto(campo(m, 'motivo')) ?? 'sin_motivo'
    return { disponible: false, motivo, texto: texto(campo(m, 'texto')) ?? t('datos.sinMalla', { motivo }) }
  }
  return rara('malla.disponible')
}

export function leerConjunto(j: unknown): ConjuntoServido {
  const o = raiz(j, 'conjunto servido')
  const id = texto(campo(o, 'id'))
  if (id === null) throw new RespuestaRara('id', t('datos.que.textoFalta'))
  const conjunto = leerConjuntoJson(campo(o, 'conjunto'))
  const raros: string[] = []
  const piezas: PiezaServida[] = lista(o, 'piezas', '').map((p, i) => {
    if (!esObjeto(p)) {
      raros.push(`piezas[${i}] ${t('datos.que.objeto')}`)
      return { id: null, indice: i, solido: { ruta: null, tipo: 'desconocido' }, malla: { disponible: false, motivo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `piezas[${i}]` }) } }
    }
    const s = campo(p, 'solido')
    return {
      id: idDe(p), indice: i,
      solido: esObjeto(s) ? { ruta: texto(campo(s, 'ruta')), tipo: texto(campo(s, 'tipo')) ?? 'desconocido' } : { ruta: null, tipo: 'desconocido' },
      malla: mallaDePieza(campo(p, 'malla'), `piezas[${i}]`),
    }
  })
  const fichas = new Map<string, FichaServida>()
  const f = campo(o, 'fichas')
  if (esObjeto(f)) {
    for (const [ruta, v] of Object.entries(f)) {
      if (!esObjeto(v)) {
        fichas.set(ruta, { error: { codigo: 'respuesta_rara', texto: t('datos.ilegible', { campo: `fichas.${ruta}` }) } })
        continue
      }
      const e = campo(v, 'error')
      if (esObjeto(e)) fichas.set(ruta, { error: { codigo: texto(campo(e, 'codigo')) ?? 'error', texto: texto(campo(e, 'texto')) ?? t('datos.fichaNoLeida') } })
      else if (Object.hasOwn(v, 'ficha')) fichas.set(ruta, { ficha: campo(v, 'ficha') })
      else fichas.set(ruta, { error: { codigo: 'respuesta_rara', texto: t('datos.ilegibleFalta', { campo: `fichas.${ruta}.ficha` }) } })
    }
  } else if (f !== undefined) raros.push(`fichas ${t('datos.que.objeto')}`)
  return { id, ruta: texto(campo(o, 'ruta')), conjunto, piezas, fichas, avisos: avisos(campo(o, 'avisos')), raros }
}

// ---------------------------------------------------------------- §4.4 recibos de un conjunto

function sobre(v: unknown): Sobre | null {
  if (!esObjeto(v)) return null
  const tipo = campo(v, 'tipo')
  if (tipo === 'conjunto') return { tipo: 'conjunto' }
  if (tipo === 'pieza') {
    const p = texto(campo(v, 'pieza'))
    return p !== null && p !== '' ? { tipo: 'pieza', pieza: p } : null
  }
  return null
}

function entradas(v: unknown): EntradaResumen[] | null {
  if (!Array.isArray(v)) return null
  const salida: EntradaResumen[] = []
  for (const e of v) {
    if (!esObjeto(e)) return null
    const al = campo(e, 'al_dia')
    if (typeof al !== 'boolean') return null
    salida.push({ papel: texto(campo(e, 'papel')), ruta: texto(campo(e, 'ruta')), sha256_hoy: texto(campo(e, 'sha256_hoy')), al_dia: al })
  }
  return salida
}

function textos(v: unknown): string[] | null {
  return Array.isArray(v) && v.every((x) => typeof x === 'string') ? (v as string[]) : null
}

/** Una fila de §4.4: el resumen comprobado, o el campo que no se entiende. */
export function leerReciboResumen(r: unknown, i: number): ReciboResumen | ReciboRaro {
  if (!esObjeto(r)) return { indice: i, ruta: null, campo: `recibos[${i}]` }
  const ruta = texto(campo(r, 'ruta'))
  const raro = (c: string): ReciboRaro => ({ indice: i, ruta, campo: c })
  const id = texto(campo(r, 'id'))
  if (id === null || !HEX64.test(id)) return raro('id')
  if (ruta === null) return raro('ruta')
  const s = sobre(campo(r, 'sobre'))
  if (!s) return raro('sobre')
  const alDia = campo(r, 'al_dia')
  if (typeof alDia !== 'boolean') return raro('al_dia')
  const ents = entradas(campo(r, 'entradas'))
  if (!ents) return raro('entradas')
  const cot = texto(campo(r, 'cotejo'))
  return {
    id, ruta, sobre: s, al_dia: alDia, entradas: ents,
    cotejo: cot ?? 'desconocido',
    orden: texto(campo(r, 'orden')),
    version_orden: texto(campo(r, 'version_orden')),
    version_hoy: texto(campo(r, 'version_hoy')),
    veredicto: texto(campo(r, 'veredicto')),
    codigo: texto(campo(r, 'codigo')),
    mensaje: texto(campo(r, 'mensaje')),
    completo: logico(campo(r, 'completo')),
    generado: texto(campo(r, 'generado')),
    segundos: numero(campo(r, 'segundos')),
    no_cubre: textos(campo(r, 'no_cubre')),
  }
}

export const esRaro = (x: ReciboResumen | ReciboRaro): x is ReciboRaro => 'campo' in x

export function leerRecibos(j: unknown): Recibos {
  const o = raiz(j, 'recibos')
  const recibos: ReciboResumen[] = []
  const raros: ReciboRaro[] = []
  lista(o, 'recibos', '').forEach((r, i) => {
    const x = leerReciboResumen(r, i)
    if (esRaro(x)) raros.push(x)
    else recibos.push(x)
  })
  const faltan: Falta[] = []
  const fl = campo(o, 'faltan')
  if (Array.isArray(fl)) {
    for (const f of fl) {
      if (!esObjeto(f)) continue
      const orden = texto(campo(f, 'orden'))
      const s = sobre(campo(f, 'sobre'))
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
  if (!esObjeto(v)) throw new SimulacionNoValida('malla')
  const sistema = campo(v, 'sistema')
  // «pieza» sin pieza no se puede colocar.
  if ((sistema !== 'pieza' && sistema !== 'conjunto') || (sistema === 'pieza' && pieza === null)) throw new SimulacionNoValida('malla.sistema')
  if (campo(v, 'unidad') !== 'mm') throw new SimulacionNoValida('malla.unidad')
  const nv = campo(v, 'n_vertices')
  const nt = campo(v, 'n_triangulos')
  if (!esEntero(nv, 1, TOPE_MALLA)) throw new SimulacionNoValida('malla.n_vertices')
  if (!esEntero(nt, 1, TOPE_MALLA)) throw new SimulacionNoValida('malla.n_triangulos')
  return {
    sistema, n_vertices: nv, n_triangulos: nt,
    vertices: datosRef(campo(v, 'vertices'), 'malla.vertices', nv * 12),
    triangulos: datosRef(campo(v, 'triangulos'), 'malla.triangulos', nt * 12),
  }
}

function camposSimulacion(v: unknown, m: MallaSimulacion | null): CampoSimulacion[] {
  if (!Array.isArray(v)) throw new SimulacionNoValida('campos')
  if (v.length > 0 && m === null) throw new SimulacionNoValida('campos')
  const ids = new Set<string>()
  return v.map((c, i) => {
    const donde = `campos[${i}]`
    if (!esObjeto(c)) throw new SimulacionNoValida(donde)
    const id = texto(campo(c, 'id'))
    if (id === null || id === '' || ids.has(id)) throw new SimulacionNoValida(`${donde}.id`)
    ids.add(id)
    const nombre = texto(campo(c, 'nombre'))
    if (nombre === null) throw new SimulacionNoValida(`${donde}.nombre`)
    const unidad = texto(campo(c, 'unidad'))
    if (unidad === null) throw new SimulacionNoValida(`${donde}.unidad`)
    const componentes = campo(c, 'componentes')
    if (componentes !== 1 && componentes !== 3) throw new SimulacionNoValida(`${donde}.componentes`)
    const min = numero(campo(c, 'min'))
    if (min === null) throw new SimulacionNoValida(`${donde}.min`)
    const max = numero(campo(c, 'max'))
    if (max === null || max < min) throw new SimulacionNoValida(`${donde}.max`)
    const te = campo(c, 'tope_escala')
    const tope = te === null || te === undefined ? null : numero(te)
    // Un tope que no deja escala (por debajo del mínimo, o que no es un número) no se puede pintar.
    if ((te !== null && te !== undefined && tope === null) || (tope !== null && !(tope > min))) throw new SimulacionNoValida(`${donde}.tope_escala`)
    return { id, nombre, unidad, componentes, min, max, tope_escala: tope, datos: datosRef(campo(c, 'datos'), `${donde}.datos`, m!.n_vertices * componentes * 4) }
  })
}

function leerSimulacion(s: unknown, i: number, vistas: Set<string>): Simulacion {
  if (!esObjeto(s)) throw new SimulacionNoValida(`simulaciones[${i}]`)
  const id = texto(campo(s, 'id'))
  if (id === null || !ID_SIMULACION.test(id) || vistas.has(id)) throw new SimulacionNoValida('id')
  vistas.add(id)
  const tipo = texto(campo(s, 'tipo'))
  if (tipo === null) throw new SimulacionNoValida('tipo')
  const titulo = texto(campo(s, 'titulo'))
  if (titulo === null) throw new SimulacionNoValida('titulo')
  const pz = campo(s, 'pieza')
  if (pz !== null && (typeof pz !== 'string' || pz === '')) throw new SimulacionNoValida('pieza')
  const alDia = campo(s, 'al_dia')
  if (alDia !== null && typeof alDia !== 'boolean') throw new SimulacionNoValida('al_dia')
  const supuestos = textos(campo(s, 'supuestos'))
  if (supuestos === null) throw new SimulacionNoValida('supuestos')
  // §9.1: su «no cubre» se enseña siempre; una simulación sin él no se enseña.
  const noCubre = textos(campo(s, 'no_cubre'))
  if (noCubre === null || noCubre.length === 0) throw new SimulacionNoValida('no_cubre')
  const malla = mallaSimulacion(campo(s, 'malla'), pz)
  const campos = camposSimulacion(campo(s, 'campos'), malla)
  const im = campo(s, 'imagenes')
  if (!Array.isArray(im)) throw new SimulacionNoValida('imagenes')
  const imagenes = im.map((x, k) => {
    const titulo = esObjeto(x) ? texto(campo(x, 'titulo')) : null
    if (!esObjeto(x) || titulo === null) throw new SimulacionNoValida(`imagenes[${k}]`)
    if (!esObjeto(campo(x, 'datos'))) throw new SimulacionNoValida(`imagenes[${k}]`)
    return { titulo, datos: datosRef(campo(x, 'datos'), `imagenes[${k}].datos`, null) }
  })
  const presentacion = presentacionSimulacion(campo(s, 'presentacion'), campos)
  const cargas = cargasSimulacion(campo(s, 'cargas'), malla)
  const apoyos = apoyosSimulacion(campo(s, 'apoyos'), malla)
  // Lo de quien simuló, tal cual: lo que no es del tipo esperado va null y la fila se enseña igual (§7.1).
  const prog = campo(s, 'programas')
  const nums = campo(s, 'numeros')
  const comp = campo(s, 'comprobacion')
  return {
    id, tipo, titulo, pieza: pz, generado: texto(campo(s, 'generado')), al_dia: alDia, supuestos, no_cubre: noCubre, malla, campos, imagenes,
    programas: Array.isArray(prog)
      ? prog.filter(esObjeto).map((p) => ({ nombre: texto(campo(p, 'nombre')), version: texto(campo(p, 'version')), licencia: texto(campo(p, 'licencia')) }))
      : null,
    numeros: Array.isArray(nums)
      ? nums.filter(esObjeto).map((n) => ({ nombre: texto(campo(n, 'nombre')), valor: campo(n, 'valor') ?? null, unidad: texto(campo(n, 'unidad')), nota: texto(campo(n, 'nota')) }))
      : null,
    comprobacion: esObjeto(comp) ? { texto: texto(campo(comp, 'texto')), error_pct: numero(campo(comp, 'error_pct')) } : null,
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
  if (!esObjeto(v)) throw new SimulacionNoValida('presentacion')
  const c = texto(campo(v, 'campo'))
  if (c === null || !campos.some((x) => x.id === c)) throw new SimulacionNoValida('presentacion.campo')
  const vista = campo(v, 'vista')
  if (!esObjeto(vista)) throw new SimulacionNoValida('presentacion.vista')
  const desde = tres(campo(vista, 'desde'))
  if (desde === null || nulo(desde)) throw new SimulacionNoValida('presentacion.vista.desde')
  const arriba = tres(campo(vista, 'arriba'))
  if (arriba === null || nulo(arriba) || paralelos(desde, arriba)) throw new SimulacionNoValida('presentacion.vista.arriba')
  let deformada: PresentacionSimulacion['deformada'] = null
  const d = campo(v, 'deformada')
  if (d !== undefined && d !== null) {
    if (!esObjeto(d)) throw new SimulacionNoValida('presentacion.deformada')
    const dc = texto(campo(d, 'campo'))
    const cd = campos.find((x) => x.id === dc)
    // La deformada sale de un desplazamiento: 3 componentes y unidad de longitud (§9.8).
    if (!cd || cd.componentes !== 3 || !UNIDADES_DE_LONGITUD.has(cd.unidad)) throw new SimulacionNoValida('presentacion.deformada.campo')
    const factor = campo(d, 'factor')
    if (typeof factor !== 'number' || !Number.isFinite(factor) || !(factor > 0) || factor > 1e6) throw new SimulacionNoValida('presentacion.deformada.factor')
    deformada = { campo: cd.id, factor, contorno_sin_deformar: opcionalBooleano(d, 'contorno_sin_deformar', false, 'presentacion.deformada') }
  }
  // Si deja cambiar la fuerza (F1): tal cual, sin mirarla aquí; mal formada no aparta la simulación (se lee al usarla).
  const reescalar = campo(v, 'reescalar_carga')
  return {
    campo: c, deformada, vista: { desde, arriba },
    aristas: opcionalBooleano(v, 'aristas', false, 'presentacion'),
    luces: opcionalBooleano(v, 'luces', true, 'presentacion'),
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
  if (!Array.isArray(v) || v.length > TOPE_CARGAS || (v.length > 0 && malla === null)) throw new SimulacionNoValida('cargas')
  return v.map((x, i) => {
    const donde = `cargas[${i}]`
    if (!esObjeto(x)) throw new SimulacionNoValida(donde)
    if (campo(x, 'tipo') !== 'fuerza') throw new SimulacionNoValida(`${donde}.tipo`)
    const punto = tres(campo(x, 'punto'))
    if (punto === null) throw new SimulacionNoValida(`${donde}.punto`)
    const vector = tres(campo(x, 'vector'))
    if (vector === null || nulo(vector)) throw new SimulacionNoValida(`${donde}.vector`)
    const unidad = texto(campo(x, 'unidad'))
    if (unidad === null) throw new SimulacionNoValida(`${donde}.unidad`)
    return { tipo: 'fuerza' as const, punto, vector, unidad, texto: textoCorto(campo(x, 'texto'), `${donde}.texto`) }
  })
}

function apoyosSimulacion(v: unknown, malla: MallaSimulacion | null): ApoyoSimulacion[] {
  if (v === undefined || v === null) return []
  if (!Array.isArray(v) || v.length > TOPE_APOYOS || (v.length > 0 && malla === null)) throw new SimulacionNoValida('apoyos')
  return v.map((x, i) => {
    const donde = `apoyos[${i}]`
    if (!esObjeto(x)) throw new SimulacionNoValida(donde)
    const tipo = texto(campo(x, 'tipo'))
    if (tipo === null || tipo === '') throw new SimulacionNoValida(`${donde}.tipo`)
    return { tipo, vertices: datosRef(campo(x, 'vertices'), `${donde}.vertices`, malla!.n_vertices), texto: textoCorto(campo(x, 'texto'), `${donde}.texto`) }
  })
}

/** §9.3. `pedido`: el conjunto que se pidió (una lista de otro conjunto no se entiende). */
export function leerSimulaciones(j: unknown, pedido: string): Simulaciones {
  const o = raiz(j, 'simulaciones')
  const conjunto = texto(campo(o, 'conjunto'))
  if (conjunto !== pedido) throw new RespuestaRara('conjunto', t('datos.que.noPedido', { pedido }))
  const simulaciones: Simulacion[] = []
  const raras: SimulacionRara[] = []
  const vistas = new Set<string>()
  lista(o, 'simulaciones', '').forEach((s, i) => {
    try {
      simulaciones.push(leerSimulacion(s, i, vistas))
    } catch (e) {
      if (!(e instanceof SimulacionNoValida)) throw e
      const id = esObjeto(s) ? texto(campo(s, 'id')) : null
      raras.push({ indice: i, id: e.campo === 'id' || id === null || !ID_SIMULACION.test(id) ? null : id, campo: e.campo })
    }
  })
  return { conjunto, simulaciones, raras, avisos: avisos(campo(o, 'avisos')) }
}

// ---------------------------------------------------------------- §4.5 recibo entero

export function leerRecibo(j: unknown): ReciboEntero {
  const o = raiz(j, 'recibo servido')
  const id = texto(campo(o, 'id'))
  if (id === null || !HEX64.test(id)) throw new RespuestaRara('id', t('datos.que.huella'))
  const r = campo(o, 'recibo')
  if (!esObjeto(r)) throw new RespuestaRara('recibo', t('datos.que.objetoFalta'))
  const raros: string[] = []
  let umbrales: Umbral[] | null = null
  const u = campo(r, 'umbrales')
  if (esObjeto(u)) {
    umbrales = Object.entries(u).map(([clave, x]) => {
      if (!esObjeto(x)) {
        raros.push(`umbrales.${clave}`)
        return { clave, valor: x, unidad: null, origen: null, detalle: null }
      }
      return { clave, valor: campo(x, 'valor'), unidad: texto(campo(x, 'unidad')), origen: texto(campo(x, 'origen')), detalle: texto(campo(x, 'detalle_origen')) }
    })
  } else if (u !== undefined) raros.push('umbrales')
  let herramientas: { nombre: string; version: string }[] | null = null
  const h = campo(r, 'herramientas')
  if (Array.isArray(h)) {
    herramientas = h.filter(esObjeto).map((x) => ({ nombre: texto(campo(x, 'nombre')) ?? t('comun.desconocido'), version: texto(campo(x, 'version')) ?? t('comun.desconocido') }))
  } else if (h !== undefined) raros.push('herramientas')
  const a = campo(r, 'alcance')
  if (a !== undefined && !esObjeto(a)) raros.push('alcance')
  return {
    id,
    al_dia: logico(campo(o, 'al_dia')),
    cotejo: texto(campo(o, 'cotejo')),
    que_si_funcionaria: texto(campo(r, 'que_si_funcionaria')),
    medido_sobre: esObjeto(a) ? texto(campo(a, 'medido_sobre')) : null,
    umbrales, herramientas, datos: campo(r, 'datos'), raros,
  }
}
