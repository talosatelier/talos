// `talos-motor/1` (contracts/app/MOTOR.md §3): lo que el lanzador manda al motor y lo que el motor le contesta, una línea
// JSON por mensaje. Aquí solo la forma y su comprobación; sin efectos (las carpetas de programas del encierro se miran en el
// disco, sin cambiarlo). Lo que no cuadra se rechaza entero (`mensaje_no_valido`): el motor no adivina. Los campos que no conoce
// se ignoran (el lanzador puede ir por delante).

import { homedir } from 'node:os'
import { isAbsolute } from 'node:path'
import { MAX_CARPETAS_DE_PROGRAMAS, problemaDeCarpetaDelPath, problemaDeCarpetaDePrograma, type ProgramasDelEncierro } from './encierro.ts'

export const PROTOCOLO = 'talos-motor/1'

export type Protocolo = 'anthropic' | 'openai'
export interface Precio {
  entrada: number | null
  salida: number | null
  cache_leida: number | null
}
export interface ProveedorMotor {
  protocolo: Protocolo
  url: string
  modelo: string
  /** Ventana de contexto declarada en la lista, en tokens. */
  contexto: number
  imagenes: boolean
  precio_usd_mtok: Precio | null
  /** Cómo va la clave: `x-api-key` (Anthropic), `bearer` o `ambas` (both: vLLM and SGLang only read the second). Sin clave no se manda ninguna. */
  cabecera: 'x-api-key' | 'bearer' | 'ambas' | null
  /** A model server of the person's own, not a cloud provider: the launcher knows it by the account. Missing in the message, false. */
  own: boolean
  /** Nobody has said the window: `contexto` is what the launcher assumes. It stops at the same point, but does not say it as a fact. Missing in the message, false. */
  window_assumed?: boolean
}
export interface OrdenMotor {
  orden: string
  args: string[]
  env: Record<string, string>
}
export interface Empezar {
  tipo: 'empezar'
  sesion: string
  retomar: boolean
  proyecto: string
  estado: string | null
  datos: string
  proveedor: ProveedorMotor
  clave: string | null
  instrucciones: string
  herramientas_talos: OrdenMotor | null
  topes: { vueltas: number; gasto_usd: number }
  permisos: 'normal' | 'estricto'
  /** `programas`: las carpetas del Python de TALOS y de `talos`, en solo lectura y delante en el PATH (D-276); sin ellas, ninguna. */
  encierro: { programa: string; programas: ProgramasDelEncierro }
}
export interface FotoMensaje {
  ruta: string
  tipo: 'image/png' | 'image/jpeg' | 'image/webp'
  comentario: string
}
export type Entrada =
  | Empezar
  | { tipo: 'mensaje'; texto: string; fotos: FotoMensaje[] }
  | { tipo: 'permiso'; peticion: string; decision: 'si' | 'no'; motivo: string | null; recordar: boolean }
  | { tipo: 'parar' }
  | { tipo: 'salir' }

export interface Tokens {
  entrada: number
  salida: number
  cache_leida: number
  cache_creada: number
}
export type EstadoMotor = 'arrancando' | 'trabajando' | 'espera_permiso' | 'espera_mensaje' | 'terminado' | 'parado' | 'muerto'
/** Cómo acabó una respuesta (un mensaje de la persona hasta que el motor vuelve a esperar). */
export type ComoAcabo = 'fin' | 'parado' | 'tope_vueltas' | 'tope_gasto' | 'contexto' | 'salida_max' | 'error'
export type CosteDe = 'precio_de_la_lista' | 'proveedor' | 'desconocido'

/** Lo que el motor escribe (los nombres y campos de AGENTES.md §5, sin `agente.`, `agente`, `sesion`, `n` ni `t`). */
export type Salida =
  | { tipo: 'inicio'; protocolo: typeof PROTOCOLO; modelo: string; herramientas: string[]; mcp: { nombre: string; estado: string }[]; tope_gasto: boolean }
  | { tipo: 'texto_parcial'; texto: string }
  | { tipo: 'texto'; texto: string }
  | { tipo: 'usa_herramienta'; id: string; nombre: string; entrada: string }
  | { tipo: 'resultado'; id: string; error: boolean; contenido: string; recortado: boolean }
  | { tipo: 'permiso.pedido'; peticion: string; herramienta: string; entrada: string; recortada: boolean }
  | { tipo: 'permiso.retirado'; peticion: string; motivo: string }
  | { tipo: 'fin_respuesta'; como: ComoAcabo; coste_usd: number | null; coste_de: CosteDe; tokens: Tokens; negados: string[]; vueltas: number }
  | { tipo: 'contexto'; usado: number; maximo: number }
  | { tipo: 'estado'; estado: EstadoMotor; motivo: string | null }
  /** `unread`: how many messages it says it has not read, when it ends before `inicio` (D-272). The launcher does not say those again. */
  | { tipo: 'error'; codigo: string; texto: string; unread?: number }

export const LIMITES = {
  /** 200 KiB de texto por mensaje, contando los comentarios (AGENTES §2.5). */
  textoMensaje: 200 * 1024,
  fotos: 8,
  comentario: 2000,
  instrucciones: 1024 * 1024,
  clave: 4096,
  vueltas: 10_000,
  gasto: 10_000,
}

type Objeto = Record<string, unknown>
const objeto = (v: unknown): Objeto | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Objeto) : null)
const texto = (v: unknown, max: number): v is string => typeof v === 'string' && v.length <= max
const ruta = (v: unknown): v is string => texto(v, 4096) && v !== '' && isAbsolute(v) && !v.includes('\0')
const numeroONulo = (v: unknown): v is number | null => v === null || (typeof v === 'number' && Number.isFinite(v) && v >= 0)

class NoVale extends Error {}
function exigir(c: boolean, que: string): asserts c {
  if (!c) throw new NoVale(que)
}

/** Una URL de proveedor: http o https, sin usuario ni contraseña. */
export function urlValida(u: string): URL | null {
  try {
    const x = new URL(u)
    if (x.protocol !== 'https:' && x.protocol !== 'http:') return null
    if (x.username !== '' || x.password !== '') return null
    return x
  } catch {
    return null
  }
}
const LOCALES = new Set(['127.0.0.1', 'localhost', '[::1]', '::1'])
export const esLocal = (u: URL): boolean => LOCALES.has(u.hostname)

function leerProveedor(v: unknown): ProveedorMotor {
  const p = objeto(v)
  exigir(p !== null, 'proveedor')
  exigir(p.protocolo === 'anthropic' || p.protocolo === 'openai', 'proveedor.protocolo')
  exigir(texto(p.url, 2048) && urlValida(p.url) !== null, 'proveedor.url')
  // Up to 200 characters; one out of the basic plane counts as two here.
  exigir(texto(p.modelo, 400) && p.modelo !== '', 'proveedor.modelo')
  exigir(typeof p.contexto === 'number' && Number.isSafeInteger(p.contexto) && p.contexto >= 1024, 'proveedor.contexto')
  exigir(typeof p.imagenes === 'boolean', 'proveedor.imagenes')
  let precio: Precio | null = null
  if (p.precio_usd_mtok !== null && p.precio_usd_mtok !== undefined) {
    const q = objeto(p.precio_usd_mtok)
    exigir(q !== null && numeroONulo(q.entrada) && numeroONulo(q.salida) && numeroONulo(q.cache_leida ?? null), 'proveedor.precio_usd_mtok')
    precio = { entrada: q.entrada as number | null, salida: q.salida as number | null, cache_leida: (q.cache_leida ?? null) as number | null }
  }
  const cab = p.cabecera ?? null
  exigir(cab === null || cab === 'x-api-key' || cab === 'bearer' || cab === 'ambas', 'proveedor.cabecera')
  exigir(p.own === undefined || typeof p.own === 'boolean', 'proveedor.own')
  exigir(p.window_assumed === undefined || typeof p.window_assumed === 'boolean', 'proveedor.window_assumed')
  return { protocolo: p.protocolo, url: p.url, modelo: p.modelo, contexto: p.contexto, imagenes: p.imagenes, precio_usd_mtok: precio, cabecera: cab, own: p.own === true, window_assumed: p.window_assumed === true }
}

function leerOrden(v: unknown): OrdenMotor | null {
  if (v === null || v === undefined) return null
  const o = objeto(v)
  exigir(o !== null && ruta(o.orden), 'herramientas_talos.orden')
  exigir(Array.isArray(o.args) && o.args.length <= 100 && o.args.every((a) => texto(a, 4096) && !a.includes('\0')), 'herramientas_talos.args')
  const env = objeto(o.env ?? {})
  exigir(env !== null && Object.entries(env).every(([k, x]) => /^[A-Za-z_][A-Za-z0-9_]{0,100}$/.test(k) && texto(x, 8192) && !x.includes('\0')), 'herramientas_talos.env')
  return { orden: o.orden, args: o.args as string[], env: env as Record<string, string> }
}

/** Las carpetas de programas del encierro (D-276, D-277): sin el campo, ninguna; con él, `montar` y `path`, cada una comprobada. */
function leerProgramas(v: unknown, vetadas: Parameters<typeof problemaDeCarpetaDePrograma>[1]): ProgramasDelEncierro {
  if (v === undefined || v === null) return { montar: [], path: [] }
  const p = objeto(v)
  exigir(p !== null, 'encierro.programas')
  exigir(Array.isArray(p.montar) && p.montar.length <= MAX_CARPETAS_DE_PROGRAMAS && p.montar.every((x) => ruta(x)), 'encierro.programas.montar')
  exigir(Array.isArray(p.path) && p.path.length <= MAX_CARPETAS_DE_PROGRAMAS && p.path.every((x) => ruta(x)), 'encierro.programas.path')
  const montar = p.montar as string[]
  const path = p.path as string[]
  montar.forEach((d, i) => {
    const no = problemaDeCarpetaDePrograma(d, vetadas)
    exigir(no === null, `encierro.programas.montar[${i}]: ${no}`)
  })
  path.forEach((d, i) => {
    const no = problemaDeCarpetaDelPath(d, montar, vetadas.proyecto)
    exigir(no === null, `encierro.programas.path[${i}]: ${no}`)
  })
  return { montar: [...montar], path: [...path] }
}

function leerEmpezar(m: Objeto): Empezar {
  exigir(texto(m.sesion, 100) && /^[A-Za-z0-9_-]+$/.test(m.sesion), 'sesion')
  exigir(typeof m.retomar === 'boolean', 'retomar')
  exigir(ruta(m.proyecto), 'proyecto')
  exigir(m.estado === null || ruta(m.estado), 'estado')
  exigir(ruta(m.datos), 'datos')
  const proveedor = leerProveedor(m.proveedor)
  exigir(m.clave === null || (texto(m.clave, LIMITES.clave) && m.clave !== '' && !/[\0\r\n]/.test(m.clave)), 'clave')
  exigir(texto(m.instrucciones, LIMITES.instrucciones), 'instrucciones')
  const herramientas = leerOrden(m.herramientas_talos)
  const t = objeto(m.topes)
  exigir(t !== null && typeof t.vueltas === 'number' && Number.isSafeInteger(t.vueltas) && t.vueltas >= 1 && t.vueltas <= LIMITES.vueltas, 'topes.vueltas')
  exigir(typeof t.gasto_usd === 'number' && Number.isFinite(t.gasto_usd) && t.gasto_usd >= 0 && t.gasto_usd <= LIMITES.gasto, 'topes.gasto_usd')
  exigir(m.permisos === 'normal' || m.permisos === 'estricto', 'permisos')
  const e = objeto(m.encierro)
  exigir(e !== null && ruta(e.programa), 'encierro.programa')
  const programas = leerProgramas(e.programas, { proyecto: m.proyecto, estado: m.estado as string | null, datos: m.datos, home: homedir() })
  return {
    tipo: 'empezar', sesion: m.sesion, retomar: m.retomar, proyecto: m.proyecto, estado: m.estado as string | null, datos: m.datos, proveedor,
    clave: m.clave as string | null, instrucciones: m.instrucciones, herramientas_talos: herramientas,
    topes: { vueltas: t.vueltas, gasto_usd: t.gasto_usd }, permisos: m.permisos, encierro: { programa: e.programa, programas },
  }
}

const TIPOS_FOTO = new Set(['image/png', 'image/jpeg', 'image/webp'])

/** Una línea del lanzador, comprobada. `error`: qué campo no vale (sin repetir lo que traía: podría llevar la clave). */
export function leerEntrada(linea: string): { ok: true; m: Entrada } | { ok: false; error: string } {
  let v: unknown
  try {
    v = JSON.parse(linea)
  } catch {
    return { ok: false, error: 'it is not JSON' }
  }
  const m = objeto(v)
  if (!m) return { ok: false, error: 'it is not an object' }
  try {
    switch (m.tipo) {
      case 'empezar': return { ok: true, m: leerEmpezar(m) }
      case 'mensaje': {
        exigir(typeof m.texto === 'string', 'texto')
        const fotos = m.fotos ?? []
        exigir(Array.isArray(fotos) && fotos.length <= LIMITES.fotos, 'fotos')
        const leidas: FotoMensaje[] = fotos.map((f) => {
          const o = objeto(f)
          exigir(o !== null && texto(o.ruta, 4096) && o.ruta !== '' && !o.ruta.includes('\0'), 'fotos.ruta')
          exigir(typeof o.tipo === 'string' && TIPOS_FOTO.has(o.tipo), 'fotos.tipo')
          const comentario = o.comentario ?? ''
          exigir(texto(comentario, LIMITES.comentario), 'fotos.comentario')
          return { ruta: o.ruta, tipo: o.tipo as FotoMensaje['tipo'], comentario }
        })
        const total = Buffer.byteLength(m.texto) + leidas.reduce((s, f) => s + Buffer.byteLength(f.comentario), 0)
        exigir(total <= LIMITES.textoMensaje, 'texto (over 200 KiB)')
        exigir(m.texto.trim() !== '' || leidas.length > 0, 'texto (empty)')
        return { ok: true, m: { tipo: 'mensaje', texto: m.texto, fotos: leidas } }
      }
      case 'permiso': {
        exigir(texto(m.peticion, 100) && m.peticion !== '', 'peticion')
        exigir(m.decision === 'si' || m.decision === 'no', 'decision')
        exigir(m.motivo === undefined || m.motivo === null || texto(m.motivo, 2000), 'motivo')
        exigir(m.recordar === undefined || typeof m.recordar === 'boolean', 'recordar')
        return { ok: true, m: { tipo: 'permiso', peticion: m.peticion, decision: m.decision, motivo: (m.motivo as string | undefined) ?? null, recordar: m.recordar === true } }
      }
      case 'parar': return { ok: true, m: { tipo: 'parar' } }
      case 'salir': return { ok: true, m: { tipo: 'salir' } }
      default: return { ok: false, error: 'unknown tipo' }
    }
  } catch (e) {
    if (e instanceof NoVale) return { ok: false, error: e.message }
    throw e
  }
}
