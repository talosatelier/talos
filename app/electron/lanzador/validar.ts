// La puerta del lanzador (§2.1, §2.5, §4): cada mensaje de la página se comprueba entero antes de tocar nada. Un
// campo que no está en la lista de su tipo, un tipo de valor que no es el suyo o un identificador mal formado →
// `mensaje_no_valido`; un tamaño o un número por encima de su tope → `tope`. No hay campo para la carpeta, el
// ejecutable, el entorno, los servidores MCP fuera del catálogo, los hooks sueltos ni el modo de permisos: lo fija
// el lanzador. Sin efectos: solo mira el valor que le dan.
// What the person can cause by typing or attaching goes through the dictionary; the rest is a fault of the page, in English.

import type { Esfuerzo, Foto, Funcion, NivelPermisos, OpcionesCuenta, Perfil, Peticion, Topes } from '../../src/api/agentes.ts'
import { modelIdPattern } from './proveedores.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export const LIMITES = {
  /** §2.5: texto de un mensaje o encargo (bytes en UTF-8). Entra entero en una llamada, que no se puede partir al tope. */
  textoBytes: 200 * 1024,
  fotos: 8,
  fotoBytes: 5 * 1024 * 1024,
  /** Lo que se puede decir de una foto (caracteres). */
  comentario: 2000,
  vueltasMax: 200,
  gastoMaxUsd: 50,
  comoActua: 20_000,
  /** Elementos del catálogo que un perfil puede marcar de cada clase. */
  elegidos: 50,
  motivo: 2000,
  respuestaPregunta: 4000,
  claveApi: 400,
  /** Cada opción de una cuenta (la URL de `compatible` es la más larga). */
  opcion: 300,
}

export const FUNCIONES: readonly Funcion[] = ['diseñar', 'revisar', 'probar', 'planificar', 'investigar']
export const ESFUERZOS: readonly Esfuerzo[] = ['low', 'medium', 'high', 'xhigh', 'max']
const NIVELES: readonly NivelPermisos[] = ['normal', 'estricto']
/** El único servidor MCP del catálogo (§6, encargo U5a punto 5). */
export const MCP_CATALOGO = ['talos'] as const

export const RE_AGENTE = /^ag_[0-9a-f]{16}$/
export const RE_UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const RE_ID_PETICION = /^[A-Za-z0-9_.:-]{1,64}$/
const RE_CUENTA = /^[a-z0-9][a-z0-9_-]{0,39}$/
const RE_MODELO = /^[a-z][a-z0-9.-]{0,63}$/
const RE_PROVEEDOR = /^[a-z][a-z0-9_]{1,30}$/
/** Una clave de cualquier proveedor: ASCII visible, sin espacios (va en una cabecera HTTP: nada de saltos de línea). */
const RE_CLAVE = /^[\x21-\x7e]{8,400}$/
/** Nombre de perfil: letras, cifras, espacio y `_ - . ( )`. Sin barras ni puntos solos (va en un fichero JSON, no en rutas). */
const RE_NOMBRE_PERFIL = /^[\p{L}\p{N}][\p{L}\p{N} _.()-]{0,59}$/u
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/

export type Resultado<T> = { ok: true; peticion: T } | { ok: false; codigo: 'mensaje_no_valido' | 'tope'; texto: string }
type Fallo = { ok: false; codigo: 'mensaje_no_valido' | 'tope'; texto: string }

const malo = (texto: string): Fallo => ({ ok: false, codigo: 'mensaje_no_valido', texto })
const tope = (texto: string): Fallo => ({ ok: false, codigo: 'tope', texto })

/** Objeto llano con exactamente estas claves (las opcionales pueden faltar). Nada heredado ni prototipos raros. */
function objeto(v: unknown, obligatorias: readonly string[], opcionales: readonly string[] = []): Record<string, unknown> | string {
  if (v === null || typeof v !== 'object' || Array.isArray(v) || v instanceof Uint8Array) return 'it is not an object'
  const proto = Object.getPrototypeOf(v)
  if (proto !== Object.prototype && proto !== null) return 'it is not a plain object'
  const o = v as Record<string, unknown>
  const claves = Object.keys(o)
  for (const k of claves) {
    if (!obligatorias.includes(k) && !opcionales.includes(k)) return `unknown field: ${k.slice(0, 40)}`
  }
  for (const k of obligatorias) if (!Object.hasOwn(o, k) || o[k] === undefined) return `the field ${k} is missing`
  return o
}

const texto = (v: unknown, max: number, vacio = false): v is string =>
  typeof v === 'string' && (vacio || v.length > 0) && v.length <= max && !CONTROL.test(v)

const bytesUtf8 = (s: string) => Buffer.byteLength(s, 'utf8')

/** PNG, JPEG o WebP por sus primeros bytes; cualquier otra cosa, null. */
export function tipoDeFoto(b: Uint8Array): Foto['tipo'] | null {
  if (b.length >= 8 && b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47 && b[4] === 0x0d && b[5] === 0x0a && b[6] === 0x1a && b[7] === 0x0a) return 'image/png'
  if (b.length >= 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg'
  if (b.length >= 12 && b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46 && b[8] === 0x57 && b[9] === 0x45 && b[10] === 0x42 && b[11] === 0x50) return 'image/webp'
  return null
}

function fotos(v: unknown): Foto[] | Fallo {
  if (v === undefined) return []
  if (!Array.isArray(v)) return malo('`fotos` is not a list')
  if (v.length > LIMITES.fotos) return tope(tr('lz.validar.fotos', { n: LIMITES.fotos }))
  const r: Foto[] = []
  for (const f of v) {
    const o = objeto(f, ['tipo', 'datos'], ['comentario'])
    if (typeof o === 'string') return malo(`photo: ${o}`)
    if (!(o.datos instanceof Uint8Array)) return malo('photo: `datos` is not bytes')
    if (o.datos.byteLength > LIMITES.fotoBytes) return tope(tr('lz.validar.fotoGrande', { n: LIMITES.fotoBytes / 1024 / 1024 }))
    if (o.tipo !== 'image/png' && o.tipo !== 'image/jpeg' && o.tipo !== 'image/webp') return malo('photo: only PNG, JPEG or WebP')
    const visto = tipoDeFoto(o.datos)
    if (visto !== o.tipo) return malo('photo: its first bytes are not those of an image of that type')
    if (o.comentario !== undefined && !texto(o.comentario, LIMITES.comentario, true)) {
      return typeof o.comentario === 'string' && o.comentario.length > LIMITES.comentario ? tope(tr('lz.validar.comentario', { n: LIMITES.comentario })) : malo('photo: invalid comment')
    }
    r.push({ tipo: visto, datos: o.datos, comentario: (o.comentario as string | undefined) ?? '' })
  }
  return r
}

/** El texto y los comentarios entran en la misma llamada: el tope de tamaño es de todo junto (§2.5). */
function cabeConSusComentarios(t: string, fs: Foto[]): Fallo | null {
  const bytes = fs.reduce((s, f) => s + bytesUtf8(f.comentario ?? ''), bytesUtf8(t))
  return bytes > LIMITES.textoBytes ? tope(tr('lz.validar.todoJunto', { n: LIMITES.textoBytes / 1024 })) : null
}

/**
 * ¿La primera palabra es una orden de Claude Code (`/clear`, `/new`, `/talos-perfil:medir`)? Una orden no es un mensaje: no
 * llega al agente y puede poner su gasto a 0 (`medido.ts`, 6). Una ruta (`/home/x`) lleva otra barra y pasa.
 */
export const esOrden = (s: string): boolean => /^\s*\/[^\s/]+(\s|$)/.test(s)

function textoDeMensaje(v: unknown, campo: 'task' | 'message'): string | Fallo {
  if (typeof v !== 'string') return malo(`the ${campo} is not text`)
  if (bytesUtf8(v) > LIMITES.textoBytes) return tope(tr(campo === 'task' ? 'lz.validar.encargoLargo' : 'lz.validar.mensajeLargo', { n: LIMITES.textoBytes / 1024 }))
  if (v.includes('\u0000')) return malo(`the ${campo} has a null character`)
  if (esOrden(v)) return malo(tr(campo === 'task' ? 'lz.validar.encargoOrden' : 'lz.validar.mensajeOrden', { orden: v.trim().split(/\s/)[0]!.slice(0, 40) }))
  return v
}

function lista(v: unknown, campo: string): string[] | Fallo {
  if (!Array.isArray(v)) return malo(`\`${campo}\` is not a list`)
  if (v.length > LIMITES.elegidos) return malo(`\`${campo}\`: at most ${LIMITES.elegidos}`)
  for (const x of v) if (!texto(x, 200)) return malo(`\`${campo}\`: each item is an identifier from the catalogue`)
  if (new Set(v).size !== v.length) return malo(`\`${campo}\`: repeated items`)
  return v as string[]
}

export function validarPerfil(v: unknown): { ok: true; perfil: Perfil } | Fallo {
  const o = objeto(v, ['nombre', 'funcion', 'como_actua', 'instrucciones_fijas', 'skills', 'hooks', 'mcp', 'permisos'], ['modelo', 'esfuerzo'])
  if (typeof o === 'string') return malo(`profile: ${o}`)
  if (typeof o.nombre !== 'string' || !RE_NOMBRE_PERFIL.test(o.nombre) || o.nombre.trim() !== o.nombre) return malo('profile: invalid name')
  let funcion: Perfil['funcion']
  if (typeof o.funcion === 'string') {
    if (!FUNCIONES.includes(o.funcion as Funcion)) return malo('profile: role that is not on the list (use {propia: text})')
    funcion = o.funcion as Funcion
  } else {
    const f = objeto(o.funcion, ['propia'])
    if (typeof f === 'string' || !texto(f.propia, 200) || f.propia.trim() === '') return malo('profile: invalid custom role')
    funcion = { propia: f.propia }
  }
  if (typeof o.como_actua !== 'string' || o.como_actua.length > LIMITES.comoActua || o.como_actua.includes('\u0000')) return malo('profile: invalid “how it acts”')
  const fijas = lista(o.instrucciones_fijas, 'instrucciones_fijas')
  if (!Array.isArray(fijas)) return fijas
  const skills = lista(o.skills, 'skills')
  if (!Array.isArray(skills)) return skills
  const hooks = lista(o.hooks, 'hooks')
  if (!Array.isArray(hooks)) return hooks
  const mcp = lista(o.mcp, 'mcp')
  if (!Array.isArray(mcp)) return mcp
  for (const m of mcp) if (!(MCP_CATALOGO as readonly string[]).includes(m)) return malo(`profile: MCP server outside the catalogue: ${m.slice(0, 40)}`)
  if (!NIVELES.includes(o.permisos as NivelPermisos)) return malo('profile: `permisos` is only `normal` or `estricto`')
  const perfil: Perfil = { nombre: o.nombre, funcion, como_actua: o.como_actua, instrucciones_fijas: fijas, skills, hooks, mcp, permisos: o.permisos as NivelPermisos }
  if (o.modelo !== undefined) {
    if (typeof o.modelo !== 'string' || !RE_MODELO.test(o.modelo)) return malo('profile: invalid model')
    perfil.modelo = o.modelo
  }
  if (o.esfuerzo !== undefined) {
    if (!ESFUERZOS.includes(o.esfuerzo as Esfuerzo)) return malo('profile: invalid effort')
    perfil.esfuerzo = o.esfuerzo as Esfuerzo
  }
  return { ok: true, perfil }
}

function topes(v: unknown): Topes | Fallo {
  if (v === undefined) return {}
  const o = objeto(v, [], ['vueltas', 'gasto_usd'])
  if (typeof o === 'string') return malo(`limits: ${o}`)
  const t: Topes = {}
  if (o.vueltas !== undefined) {
    if (typeof o.vueltas !== 'number' || !Number.isInteger(o.vueltas) || o.vueltas < 1) return malo('limits: `vueltas` is a whole number ≥ 1')
    if (o.vueltas > LIMITES.vueltasMax) return tope(`At most ${LIMITES.vueltasMax} turns.`)
    t.vueltas = o.vueltas
  }
  if (o.gasto_usd !== undefined) {
    if (typeof o.gasto_usd !== 'number' || !Number.isFinite(o.gasto_usd) || o.gasto_usd <= 0) return malo('limits: `gasto_usd` is a number > 0')
    if (o.gasto_usd > LIMITES.gastoMaxUsd) return tope(`At most ${LIMITES.gastoMaxUsd} USD (estimated) per agent.`)
    t.gasto_usd = o.gasto_usd
  }
  return t
}

/** La forma de `opciones` de una cuenta; si casan con el proveedor lo mira `proveedores.ts`. */
function opcionesCuenta(v: unknown): OpcionesCuenta | Fallo {
  const o = objeto(v, [], ['acceso', 'espacio', 'url', 'protocolo'])
  if (typeof o === 'string') return malo(`options: ${o}`)
  const r: OpcionesCuenta = {}
  for (const k of ['acceso', 'espacio', 'url'] as const) {
    if (o[k] === undefined) continue
    if (!texto(o[k], LIMITES.opcion) || /\s/.test(o[k] as string)) return malo(`options: invalid \`${k}\``)
    r[k] = o[k] as string
  }
  if (o.protocolo !== undefined) {
    if (o.protocolo !== 'anthropic' && o.protocolo !== 'openai') return malo('options: `protocolo` is `anthropic` or `openai`')
    r.protocolo = o.protocolo
  }
  return r
}

/** `proveedor`, `clave?` y `opciones?`, comunes a comprobar, guardar y mirar modelos locales. */
function proveedorYClave(o: Record<string, unknown>): { proveedor: string; clave?: string; opciones?: OpcionesCuenta } | Fallo {
  if (typeof o.proveedor !== 'string' || !RE_PROVEEDOR.test(o.proveedor)) return malo('invalid provider')
  const r: { proveedor: string; clave?: string; opciones?: OpcionesCuenta } = { proveedor: o.proveedor }
  if (o.clave !== undefined) {
    if (typeof o.clave !== 'string' || !RE_CLAVE.test(o.clave)) return malo(tr('lz.validar.clave'))
    r.clave = o.clave
  }
  if (o.opciones !== undefined) {
    const op = opcionesCuenta(o.opciones)
    if (esFallo(op)) return op
    r.opciones = op
  }
  return r
}

const esFallo = (x: unknown): x is Fallo => typeof x === 'object' && x !== null && (x as { ok?: unknown }).ok === false

/** Comprueba un mensaje de la página. Devuelve la petición limpia (solo sus campos) o el código del error. */
export function validarPeticion(v: unknown): Resultado<Peticion> {
  if (v === null || typeof v !== 'object' || Array.isArray(v)) return malo('the message is not an object')
  const base = v as Record<string, unknown>
  if (typeof base.id !== 'string' || !RE_ID_PETICION.test(base.id)) return malo('invalid request id')
  const id = base.id
  const tipo = base.tipo
  const forma = (obl: string[], opc: string[] = []) => objeto(v, ['id', 'tipo', ...obl], opc)
  switch (tipo) {
    case 'agentes.listar':
    case 'catalogo.listar':
    case 'cuentas.listar':
    case 'proveedores.listar':
    case 'equipo.memoria':
    case 'perfiles.listar': {
      const o = forma([])
      if (typeof o === 'string') return malo(o)
      return { ok: true, peticion: { id, tipo } }
    }
    case 'agente.lanzar': {
      const o = forma(['cuenta', 'perfil', 'encargo'], ['fotos', 'modelo', 'esfuerzo', 'topes', 'preparar'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.cuenta !== 'string' || !RE_CUENTA.test(o.cuenta)) return malo('invalid account')
      let perfil: string | Perfil
      if (typeof o.perfil === 'string') {
        if (!RE_NOMBRE_PERFIL.test(o.perfil)) return malo('invalid profile name')
        perfil = o.perfil
      } else {
        const p = validarPerfil(o.perfil)
        if (!p.ok) return p
        perfil = p.perfil
      }
      const encargo = textoDeMensaje(o.encargo, 'task')
      if (esFallo(encargo)) return encargo
      const fs = fotos(o.fotos)
      if (esFallo(fs)) return fs
      if (encargo.trim() === '' && fs.length === 0) return malo('the task is empty')
      const noCabe = cabeConSusComentarios(encargo, fs)
      if (noCabe) return noCabe
      const p: Extract<Peticion, { tipo: 'agente.lanzar' }> = { id, tipo, cuenta: o.cuenta, perfil, encargo, fotos: fs }
      if (o.modelo !== undefined) {
        if (typeof o.modelo !== 'string' || !RE_MODELO.test(o.modelo)) return malo('invalid model')
        p.modelo = o.modelo
      }
      if (o.esfuerzo !== undefined) {
        if (!ESFUERZOS.includes(o.esfuerzo as Esfuerzo)) return malo('invalid effort')
        p.esfuerzo = o.esfuerzo as Esfuerzo
      }
      const t = topes(o.topes)
      if (esFallo(t)) return t
      p.topes = t
      if (o.preparar !== undefined) {
        if (typeof o.preparar !== 'boolean') return malo('`preparar` is true/false')
        p.preparar = o.preparar
      }
      return { ok: true, peticion: p }
    }
    case 'agente.mensaje': {
      const o = forma(['agente', 'texto'], ['fotos'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.agente !== 'string' || !RE_AGENTE.test(o.agente)) return malo('invalid agent')
      const t = textoDeMensaje(o.texto, 'message')
      if (esFallo(t)) return t
      const fs = fotos(o.fotos)
      if (esFallo(fs)) return fs
      if (t.trim() === '' && fs.length === 0) return malo('the message is empty')
      const noCabe = cabeConSusComentarios(t, fs)
      if (noCabe) return noCabe
      return { ok: true, peticion: { id, tipo, agente: o.agente, texto: t, fotos: fs } }
    }
    case 'agente.parar':
    case 'agente.cerrar': {
      const o = forma(['agente'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.agente !== 'string' || !RE_AGENTE.test(o.agente)) return malo('invalid agent')
      return { ok: true, peticion: { id, tipo, agente: o.agente } }
    }
    case 'agente.retomar': {
      const o = forma(['sesion', 'cuenta'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.sesion !== 'string' || !RE_UUID.test(o.sesion)) return malo('invalid session')
      if (typeof o.cuenta !== 'string' || !RE_CUENTA.test(o.cuenta)) return malo('invalid account')
      return { ok: true, peticion: { id, tipo, sesion: o.sesion, cuenta: o.cuenta } }
    }
    case 'sesion.historial': {
      const o = forma(['sesion', 'desde'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.sesion !== 'string' || !RE_UUID.test(o.sesion)) return malo('invalid session')
      if (typeof o.desde !== 'number' || !Number.isSafeInteger(o.desde) || o.desde < 0) return malo('`desde` is a whole number ≥ 0')
      return { ok: true, peticion: { id, tipo, sesion: o.sesion, desde: o.desde } }
    }
    case 'foto.leer': {
      const o = forma(['sesion', 'n', 'foto'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.sesion !== 'string' || !RE_UUID.test(o.sesion)) return malo('invalid session')
      if (typeof o.n !== 'number' || !Number.isSafeInteger(o.n) || o.n < 1) return malo('`n` is a whole number ≥ 1')
      if (typeof o.foto !== 'number' || !Number.isInteger(o.foto) || o.foto < 1 || o.foto > LIMITES.fotos) return malo(`\`foto\` is a whole number from 1 to ${LIMITES.fotos}`)
      return { ok: true, peticion: { id, tipo, sesion: o.sesion, n: o.n, foto: o.foto } }
    }
    case 'permiso.responder': {
      const o = forma(['peticion', 'decision'], ['motivo', 'recordar_en_sesion'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.peticion !== 'string' || !RE_UUID.test(o.peticion)) return malo('invalid permission request')
      if (o.decision !== 'si' && o.decision !== 'no') return malo('`decision` is `si` or `no`')
      const p: Extract<Peticion, { tipo: 'permiso.responder' }> = { id, tipo, peticion: o.peticion, decision: o.decision }
      if (o.motivo !== undefined) {
        if (!texto(o.motivo, LIMITES.motivo, true)) return malo('invalid reason')
        p.motivo = o.motivo
      }
      if (o.recordar_en_sesion !== undefined) {
        if (typeof o.recordar_en_sesion !== 'boolean') return malo('`recordar_en_sesion` is true/false')
        p.recordar_en_sesion = o.recordar_en_sesion
      }
      return { ok: true, peticion: p }
    }
    case 'pregunta.responder': {
      const o = forma(['peticion', 'respuesta'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.peticion !== 'string' || !RE_UUID.test(o.peticion)) return malo('invalid request')
      const r = objeto(o.respuesta, [], Object.keys((o.respuesta ?? {}) as object))
      if (typeof r === 'string') return malo(`answer: ${r}`)
      const claves = Object.keys(r)
      if (claves.length === 0 || claves.length > 20) return malo('answer: from 1 to 20 questions')
      const limpia: Record<string, string> = Object.create(null)
      for (const k of claves) {
        if (!texto(k, LIMITES.respuestaPregunta) || !texto(r[k], LIMITES.respuestaPregunta)) return malo('answer: each question with its text')
        limpia[k] = r[k] as string
      }
      return { ok: true, peticion: { id, tipo, peticion: o.peticion, respuesta: limpia } }
    }
    case 'cuenta.estado':
    case 'cuenta.uso':
    case 'cuenta.borrar': {
      const o = forma(['cuenta'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.cuenta !== 'string' || !RE_CUENTA.test(o.cuenta)) return malo('invalid account')
      return { ok: true, peticion: { id, tipo, cuenta: o.cuenta } }
    }
    case 'cuenta.comprobar': {
      const o = forma(['proveedor'], ['clave', 'opciones'])
      if (typeof o === 'string') return malo(o)
      const r = proveedorYClave(o)
      if (esFallo(r)) return r
      return { ok: true, peticion: { id, tipo, ...r } }
    }
    case 'modelos.locales': {
      const o = forma(['proveedor'], ['clave', 'opciones'])
      if (typeof o === 'string') return malo(o)
      if (o.proveedor !== 'ollama' && o.proveedor !== 'lmstudio') return malo('modelos.locales: only `ollama` or `lmstudio`')
      const r = proveedorYClave(o)
      if (esFallo(r)) return r
      return { ok: true, peticion: { id, tipo, ...r, proveedor: o.proveedor } }
    }
    case 'cuenta.guardar': {
      if (Object.hasOwn(base, 'proveedor')) {
        const o = forma(['nombre', 'proveedor', 'modelo'], ['clave', 'opciones'])
        if (typeof o === 'string') return malo(o)
        if (!texto(o.nombre, 60) || o.nombre.trim() === '') return malo('invalid account name')
        const r = proveedorYClave(o)
        if (esFallo(r)) return r
        if (typeof o.modelo !== 'string' || !modelIdPattern(r.proveedor).test(o.modelo)) return malo('invalid model')
        return { ok: true, peticion: { id, tipo, nombre: o.nombre, modelo: o.modelo, ...r } }
      }
      const o = forma(['nombre', 'clave_api'])
      if (typeof o === 'string') return malo(o)
      if (!texto(o.nombre, 60) || o.nombre.trim() === '') return malo('invalid account name')
      if (typeof o.clave_api !== 'string' || !/^[A-Za-z0-9_-]{20,400}$/.test(o.clave_api)) return malo(tr('lz.validar.claveApi'))
      return { ok: true, peticion: { id, tipo, nombre: o.nombre, clave_api: o.clave_api } }
    }
    case 'perfil.guardar': {
      const o = forma(['perfil'])
      if (typeof o === 'string') return malo(o)
      const p = validarPerfil(o.perfil)
      if (!p.ok) return p
      return { ok: true, peticion: { id, tipo, perfil: p.perfil } }
    }
    case 'perfil.borrar': {
      const o = forma(['nombre'])
      if (typeof o === 'string') return malo(o)
      if (typeof o.nombre !== 'string' || !RE_NOMBRE_PERFIL.test(o.nombre)) return malo('invalid profile name')
      return { ok: true, peticion: { id, tipo, nombre: o.nombre } }
    }
    default:
      return malo('unknown message type')
  }
}
