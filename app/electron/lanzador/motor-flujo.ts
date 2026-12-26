// Lo que el lanzador y el motor de TALOS se dicen (`talos-motor/1`, `contracts/app/MOTOR.md` §3): una línea JSON por
// mensaje, por stdin y stdout. Aquí, sin efectos: qué se le escribe al motor y cómo se lee lo que escribe. Lo que llega del
// motor lo ha escrito un modelo y puede intentar dar órdenes: como en `flujo.ts`, solo se sacan los campos conocidos, a texto
// llano y recortado; nada se copia tal cual a un objeto que vaya a la página.
//
// Los nombres de los eventos son los de `AGENTES.md` §5 sin `agente`, `sesion` ni `n` (los pone el lanzador). Se aceptan con o
// sin el prefijo `agente.` (`inicio` y `agente.inicio`): el contrato los escribe sin él y la página con él.

import type { EstadoAgente } from '../../src/api/agentes.ts'
import { limpiarTexto, MAX, type EventoSuelto } from './flujo.ts'
import type { ComoAcabo } from '../motor/protocolo.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

/** Versión del protocolo que habla este lanzador. Va en `empezar`; un motor que no la entienda debe decirlo con `error`. */
export const PROTOCOLO_MOTOR = 'talos-motor/1'

/** De dónde sale el gasto de una respuesta (§3). Con `desconocido`, el tope de gasto no vale: solo el de vueltas. */
export type CosteDe = 'precio_de_la_lista' | 'proveedor' | 'desconocido'

export interface PrecioMtok { entrada: number | null; salida: number | null; cache_leida: number | null }

/** Lo que el motor necesita del proveedor para hablar con el modelo (§3, `empezar.proveedor`). Sin la clave: va aparte. */
export interface ProveedorDelMotor {
  protocolo: 'anthropic' | 'openai'
  url: string
  modelo: string
  contexto: number | null
  imagenes: boolean
  precio_usd_mtok: PrecioMtok | null
  /** Cómo va la clave: `Authorization: Bearer`, `x-api-key` o las dos (`ambas`); null sin clave (un modelo del equipo). */
  cabecera: 'bearer' | 'x-api-key' | 'ambas' | null
  /** A model server of the person's own, wherever it is (`OWN_SERVERS`). The engine does not guess it. */
  own: boolean
}

/** ¿Se puede poner precio a lo que gasta este modelo? Sin precio de entrada y de salida, no (§2: un precio desconocido es null). */
export const tienePrecio = (p: ProveedorDelMotor): boolean => p.precio_usd_mtok !== null && p.precio_usd_mtok.entrada !== null && p.precio_usd_mtok.salida !== null

export interface Empezar {
  sesion: string
  retomar: boolean
  proyecto: string
  estado: string | null
  /** La carpeta de su sesión (`sesion.jsonl` dentro): sobrevive a parar, retomar y reiniciar la aplicación. */
  datos: string
  /** El motor exige el contexto (entero, 1024 o más): si la lista no lo trae, lo pone el lanzador (D-260). */
  proveedor: Omit<ProveedorDelMotor, 'contexto'> & { contexto: number; window_assumed?: true }
  clave: string | null
  instrucciones: string
  herramientas_talos: { orden: string; args: string[]; env: Record<string, string> }
  /** `gasto_usd`, siempre un número (el tope de la caja): sin precio, el motor no lo puede vigilar y lo dice (D-260). */
  topes: { vueltas: number; gasto_usd: number }
  permisos: 'normal' | 'estricto'
  /** `programas`: las carpetas del Python de TALOS y de `talos`, en solo lectura y delante en el PATH encerrado (D-276). */
  encierro: { programa: string; programas?: { montar: string[]; path: string[] } }
}

/** Una foto ya guardada en el proyecto por el lanzador (D-190): `ruta` absoluta, dentro del proyecto. */
export interface FotoParaMotor { ruta: string; tipo: string; comentario: string }

const linea = (o: Record<string, unknown>): string => `${JSON.stringify(o)}\n`
/** La clave va solo aquí, por stdin (§3): nunca en argumentos ni en el entorno. */
export const lineaEmpezar = (e: Empezar): string => linea({ tipo: 'empezar', protocolo: PROTOCOLO_MOTOR, ...e })
export const lineaMensaje = (texto: string, fotos: FotoParaMotor[]): string => linea({ tipo: 'mensaje', texto, fotos })
export const lineaPermiso = (peticion: string, si: boolean, motivo: string | undefined, recordar: boolean): string =>
  linea({ tipo: 'permiso', peticion, decision: si ? 'si' : 'no', ...(motivo !== undefined ? { motivo } : {}), recordar })
export const LINEA_PARAR = linea({ tipo: 'parar' })
export const LINEA_SALIR = linea({ tipo: 'salir' })

const objeto = (v: unknown): Record<string, unknown> | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const llano = (v: unknown, max: number): string => limpiarTexto(typeof v === 'string' ? v : '', max).texto
const numero = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const noNegativo = (v: unknown): number | null => {
  const n = numero(v)
  return n !== null && n >= 0 ? n : null
}
/** El JSON de una entrada como texto: el motor la puede dar ya en texto o como objeto. */
const comoTexto = (v: unknown): string => {
  if (typeof v === 'string') return v
  try {
    return JSON.stringify(v ?? null) ?? ''
  } catch {
    return ''
  }
}

/** Un permiso que pide el motor: su identificador (el del motor) y la entrada tal cual la dio, para que el lanzador la mire. */
export interface PermisoDelMotor { peticion: string; herramienta: string; entrada: string; recortada: boolean }

export interface FinDelMotor {
  /** Con las palabras del motor (`ComoAcabo`); lo que no es una de ellas, `desconocido`. */
  como: ComoAcabo | 'desconocido'
  /** La respuesta se cortó a medias (solo `parado`, H11): tras parar, lo que dijo del gasto vale. */
  interrumpida: boolean
  /** USD de esta respuesta (todas sus llamadas); null si no se sabe. */
  coste: number | null
  coste_de: CosteDe
  tokens: { entrada: number; salida: number; cache_leida: number; cache_creada: number } | null
  /** Llamadas al modelo de esta respuesta, si el motor las dice (propuesta en DUDAS de M3); null si no. */
  vueltas: number | null
}

export interface TraduccionMotor {
  /** Lo que va a la página tal cual (el lanzador le pone agente, sesión y número). */
  eventos: EventoSuelto[]
  fin: FinDelMotor | null
  /** Lo que el motor dice que está haciendo; los estados finales los pone el lanzador, no el motor. */
  estado: { estado: Extract<EstadoAgente, 'trabajando' | 'espera_mensaje' | 'espera_permiso'>; motivo: string | null } | null
  permiso: PermisoDelMotor | null
  /** Un permiso mal formado con un identificador que vale: se le contesta que no sin preguntar a nadie. */
  permisoMalo: string | null
  retirado: string | null
  /** El motor ya no puede seguir (`estado: terminado`: la clave no vale, el contexto está lleno), con su motivo (H4). */
  terminado: { motivo: string } | null
  /** La línea dice lo que ocupa el contexto tras una llamada al modelo: cuenta como una vuelta. */
  llamada: boolean
  /** Está haciendo algo (texto, herramienta, resultado): no espera un mensaje. */
  actividad: boolean
  /** How many messages the engine itself says it has not read, on ending before `inicio`. */
  unread: number
}

const ESTADOS_DEL_MOTOR = new Set(['trabajando', 'espera_mensaje', 'espera_permiso'])
const COSTES = new Set<CosteDe>(['precio_de_la_lista', 'proveedor', 'desconocido'])
const COMOS = new Set<ComoAcabo>(['fin', 'parado', 'tope_vueltas', 'tope_gasto', 'contexto', 'salida_max', 'error'])
/** Un identificador que da el motor (de herramienta o de petición): corto y sin nada raro. */
const RE_ID = /^[A-Za-z0-9_.:-]{1,128}$/
/** El código de un error del motor, para el historial: letras, cifras y guiones bajos. */
const codigoDe = (v: unknown): string => (typeof v === 'string' && /^[a-z0-9_]{1,40}$/.test(v) ? v : 'motor')

/** Traduce una línea del motor. Una línea que no es JSON se dice (`linea_rota`) y no rompe nada. */
export function traducirMotor(l: string): TraduccionMotor {
  const r: TraduccionMotor = { eventos: [], fin: null, estado: null, permiso: null, permisoMalo: null, retirado: null, terminado: null, llamada: false, actividad: false, unread: 0 }
  let v: unknown
  try {
    v = JSON.parse(l)
  } catch {
    r.eventos.push({ tipo: 'agente.error', codigo: 'linea_rota', texto: tr('motor.flujo.lineaRota', { linea: llano(l, 200) }) })
    return r
  }
  const m = objeto(v)
  const tipo = typeof m?.tipo === 'string' ? m.tipo.replace(/^agente\./, '') : null
  if (!m || tipo === null) {
    r.eventos.push({ tipo: 'agente.error', codigo: 'linea_rota', texto: tr('motor.flujo.noMensaje') })
    return r
  }
  switch (tipo) {
    case 'inicio': {
      const mcp = Array.isArray(m.mcp)
        ? m.mcp.slice(0, MAX.lista).map((s) => {
            const o = objeto(s)
            return { nombre: llano(o?.nombre ?? o?.name, MAX.nombre), estado: llano(o?.estado ?? o?.status, MAX.nombre) }
          })
        : []
      const herramientas = Array.isArray(m.herramientas) ? m.herramientas.filter((x) => typeof x === 'string').slice(0, MAX.lista).map((x) => llano(x, MAX.nombre)) : []
      r.eventos.push({ tipo: 'agente.inicio', modelo: llano(m.modelo, MAX.nombre), herramientas, mcp, skills: [] })
      return r
    }
    case 'texto_parcial':
      if (typeof m.texto === 'string' && m.texto !== '') {
        r.eventos.push({ tipo: 'agente.texto_parcial', texto: llano(m.texto, MAX.parcial) })
        r.actividad = true
      }
      return r
    case 'texto':
      if (typeof m.texto === 'string') {
        r.eventos.push({ tipo: 'agente.texto', texto: llano(m.texto, MAX.texto) })
        r.actividad = true
      }
      return r
    case 'usa_herramienta':
      r.eventos.push({ tipo: 'agente.usa_herramienta', id: llano(m.id, MAX.nombre), nombre: llano(m.nombre, MAX.nombre), entrada: limpiarTexto(comoTexto(m.entrada), MAX.entrada).texto })
      r.actividad = true
      return r
    case 'resultado': {
      const c = limpiarTexto(comoTexto(m.contenido), MAX.resultado)
      r.eventos.push({ tipo: 'agente.resultado', id: llano(m.id, MAX.nombre), error: m.error === true, contenido: c.texto, recortado: c.recortado || m.recortado === true })
      r.actividad = true
      return r
    }
    case 'permiso.pedido': {
      if (typeof m.peticion !== 'string' || !RE_ID.test(m.peticion) || typeof m.herramienta !== 'string' || m.herramienta === '' || m.herramienta.length > MAX.nombre) {
        r.eventos.push({ tipo: 'agente.error', codigo: 'linea_rota', texto: tr('motor.flujo.permisoMalo') })
        // Sin un identificador que valga no se le puede contestar: el motor se queda esperando hasta que se le pare.
        if (typeof m.peticion === 'string' && RE_ID.test(m.peticion)) r.permisoMalo = m.peticion
        return r
      }
      r.permiso = { peticion: m.peticion, herramienta: m.herramienta, entrada: comoTexto(m.entrada), recortada: m.recortada === true }
      return r
    }
    case 'permiso.retirado':
      if (typeof m.peticion === 'string' && RE_ID.test(m.peticion)) r.retirado = m.peticion
      return r
    case 'fin_respuesta': {
      const coste = noNegativo(m.coste_usd)
      const de = typeof m.coste_de === 'string' && COSTES.has(m.coste_de as CosteDe) ? (m.coste_de as CosteDe) : 'desconocido'
      const t = objeto(m.tokens)
      const vueltas = numero(m.vueltas)
      const como = typeof m.como === 'string' && COMOS.has(m.como as ComoAcabo) ? (m.como as ComoAcabo) : 'desconocido'
      r.fin = {
        como,
        interrumpida: como === 'parado',
        // Un gasto sin decir de dónde sale, o uno que dice que no se sabe, no vale.
        coste: de === 'desconocido' ? null : coste,
        coste_de: coste === null ? 'desconocido' : de,
        tokens: t ? { entrada: noNegativo(t.entrada) ?? 0, salida: noNegativo(t.salida) ?? 0, cache_leida: noNegativo(t.cache_leida) ?? 0, cache_creada: noNegativo(t.cache_creada) ?? 0 } : null,
        vueltas: vueltas !== null && Number.isInteger(vueltas) && vueltas >= 0 && vueltas <= 10_000 ? vueltas : null,
      }
      return r
    }
    case 'contexto': {
      const usado = noNegativo(m.usado)
      if (usado !== null) r.eventos.push({ tipo: 'agente.contexto', usado, maximo: noNegativo(m.maximo) })
      r.llamada = true
      return r
    }
    case 'estado':
      if (m.estado === 'terminado') r.terminado = { motivo: codigoDe(m.motivo) }
      else if (typeof m.estado === 'string' && ESTADOS_DEL_MOTOR.has(m.estado)) {
        r.estado = { estado: m.estado as 'trabajando' | 'espera_mensaje' | 'espera_permiso', motivo: typeof m.motivo === 'string' && m.motivo !== '' ? llano(m.motivo, MAX.error) : null }
      }
      return r
    case 'error':
      r.eventos.push({ tipo: 'agente.error', codigo: codigoDe(m.codigo), texto: llano(m.texto, MAX.error) || tr('motor.flujo.sinDecir') })
      if (typeof m.unread === 'number' && Number.isSafeInteger(m.unread) && m.unread > 0) r.unread = m.unread
      return r
    default:
      return r
  }
}
