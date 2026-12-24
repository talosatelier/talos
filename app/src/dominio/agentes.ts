// Las reglas de los agentes, sin puente ni pantalla (contrato `ventana-agentes-v3`): en qué orden se aplican los
// eventos, qué líneas de conversación salen de ellos, cómo se enseña un permiso y qué forma tiene que tener lo que
// contesta el lanzador. Lo que no se entiende se deja fuera o se dice; nunca se rellena con algo supuesto (D-081).

import type { EstadoAgente, Evento, FotoDelHistorial, FotoGuardada, Perfil } from '../api/agentes.ts'
import { idioma, lista, numeroFijo, t, type ClaveSimple } from '../idioma/idioma.ts'

type Objeto = Record<string, unknown>
const objeto = (v: unknown): Objeto | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Objeto) : null)
const txt = (v: unknown): string => (typeof v === 'string' ? v : '')
const textoONull = (v: unknown): string | null => (typeof v === 'string' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const textos = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])

export const ESTADOS: readonly EstadoAgente[] = ['arrancando', 'trabajando', 'espera_permiso', 'espera_mensaje', 'terminado', 'parado', 'muerto']
export const esFinal = (e: EstadoAgente | null): boolean => e === 'terminado' || e === 'parado' || e === 'muerto'
export const trabaja = (e: EstadoAgente | null): boolean => e === 'arrancando' || e === 'trabajando' || e === 'espera_permiso'
const estadoDe = (v: unknown): EstadoAgente | null => (ESTADOS.includes(v as EstadoAgente) ? (v as EstadoAgente) : null)

export interface Pregunta {
  pregunta: string
  opciones: string[]
  varias: boolean
}

// ---------------------------------------------------------------- los eventos, uno a uno

function leerPreguntas(v: unknown): Pregunta[] {
  if (!Array.isArray(v)) return []
  return v.flatMap((x) => {
    const o = objeto(x)
    return o && typeof o.pregunta === 'string' && o.pregunta !== '' ? [{ pregunta: o.pregunta, opciones: textos(o.opciones), varias: o.varias === true }] : []
  })
}

const TIPOS_DE_FOTO = ['image/png', 'image/jpeg', 'image/webp'] as const
const tipoDeFoto = (v: unknown): FotoGuardada['tipo'] | null => TIPOS_DE_FOTO.find((x) => x === v) ?? null

/** Todas o ninguna: con una que no se entienda, su número ya no diría cuál es cada una. */
function leerAdjuntas(v: unknown): FotoGuardada[] {
  if (!Array.isArray(v)) return []
  const l = v.flatMap((x) => {
    const o = objeto(x)
    const tipo = tipoDeFoto(o?.tipo)
    return o && tipo && typeof o.ruta === 'string' ? [{ ruta: o.ruta, tipo, comentario: txt(o.comentario), huella: txt(o.huella) }] : []
  })
  return l.length === v.length ? l : []
}

/** Lo que contesta `foto.leer`; null si no se entiende. */
export function leerFotoDelHistorial(v: unknown): FotoDelHistorial | null {
  const o = objeto(v)
  if (o?.falta === 'no_esta' || o?.falta === 'cambiada') return { falta: o.falta }
  const tipo = tipoDeFoto(o?.tipo)
  return tipo && o!.datos instanceof Uint8Array ? { tipo, datos: o!.datos } : null
}

/**
 * Un evento del puente, comprobado. Sin agente, sesión o número no es un evento (null). Con ellos pero con un tipo o
 * unos campos que no se entienden, ocupa su número como un error dicho en llano: si no, dejaría un hueco para siempre.
 */
export function leerEvento(v: unknown): Evento | null {
  const o = objeto(v)
  if (!o || typeof o.agente !== 'string' || typeof o.sesion !== 'string' || o.sesion === '') return null
  if (typeof o.n !== 'number' || !Number.isSafeInteger(o.n) || o.n < 1) return null
  const base = { agente: o.agente, sesion: o.sesion, n: o.n, t: num(o.t) ?? 0 }
  const raro = (): Evento => ({ ...base, tipo: 'agente.error', codigo: 'no_se_entiende', texto: t('agentes.raro', { tipo: txt(o.tipo).slice(0, 60) || t('agentes.sinTipo') }) })
  switch (o.tipo) {
    case 'agente.inicio':
      return {
        ...base, tipo: 'agente.inicio', modelo: txt(o.modelo), herramientas: textos(o.herramientas), skills: textos(o.skills),
        mcp: Array.isArray(o.mcp) ? o.mcp.flatMap((m) => { const x = objeto(m); return x ? [{ nombre: txt(x.nombre), estado: txt(x.estado) }] : [] }) : [],
      }
    case 'persona.mensaje': {
      const adjuntas = leerAdjuntas(o.adjuntas)
      return { ...base, tipo: 'persona.mensaje', texto: txt(o.texto), fotos: num(o.fotos) ?? 0, ...(adjuntas.length > 0 ? { adjuntas } : {}) }
    }
    case 'agente.texto_parcial': return { ...base, tipo: 'agente.texto_parcial', texto: txt(o.texto) }
    case 'agente.texto': return { ...base, tipo: 'agente.texto', texto: txt(o.texto) }
    case 'agente.usa_herramienta': return { ...base, tipo: 'agente.usa_herramienta', id: txt(o.id), nombre: txt(o.nombre), entrada: txt(o.entrada) }
    case 'agente.resultado': return { ...base, tipo: 'agente.resultado', id: txt(o.id), error: o.error === true, contenido: txt(o.contenido), recortado: o.recortado === true }
    case 'permiso.pedido':
      if (txt(o.peticion) === '' || txt(o.herramienta) === '') return raro()
      return { ...base, tipo: 'permiso.pedido', peticion: txt(o.peticion), herramienta: txt(o.herramienta), entrada: txt(o.entrada), recortada: o.recortada === true }
    case 'permiso.retirado':
      if (txt(o.peticion) === '') return raro()
      return { ...base, tipo: 'permiso.retirado', peticion: txt(o.peticion), motivo: txt(o.motivo) }
    case 'pregunta.pedida':
      if (txt(o.peticion) === '') return raro()
      return { ...base, tipo: 'pregunta.pedida', peticion: txt(o.peticion), preguntas: leerPreguntas(o.preguntas) }
    case 'agente.fin_respuesta': {
      const k = objeto(o.tokens)
      return {
        ...base, tipo: 'agente.fin_respuesta', como: txt(o.como), coste_estimado_usd: num(o.coste_estimado_usd), negados: textos(o.negados),
        tokens: k ? { entrada: num(k.entrada) ?? 0, salida: num(k.salida) ?? 0, cache_leida: num(k.cache_leida) ?? 0, cache_creada: num(k.cache_creada) ?? 0 } : null,
      }
    }
    case 'agente.contexto': {
      const usado = num(o.usado)
      return usado === null ? raro() : { ...base, tipo: 'agente.contexto', usado, maximo: num(o.maximo) }
    }
    case 'agente.estado': {
      const estado = estadoDe(o.estado)
      return estado ? { ...base, tipo: 'agente.estado', estado, motivo: textoONull(o.motivo) } : raro()
    }
    case 'agente.error': return { ...base, tipo: 'agente.error', codigo: txt(o.codigo), texto: txt(o.texto) || t('agentes.falloSinMas') }
    case 'cuenta.limite':
      return { ...base, tipo: 'cuenta.limite', cuenta: txt(o.cuenta), utilizacion: num(o.utilizacion), se_reinicia: num(o.se_reinicia), ventana: textoONull(o.ventana), estado: textoONull(o.estado) }
    default: return raro()
  }
}

/**
 * El orden de una sesión (§5: 1, 2, 3… sin huecos). Entrega los eventos por su número: un repetido se tira, uno
 * adelantado espera a los que faltan. Si el historial tampoco los tiene, `saltarHueco` sigue y dice cuántos faltan.
 */
export class OrdenDeEventos<E extends { n: number }> {
  siguiente = 1
  private readonly espera = new Map<number, E>()

  meter(e: E): E[] {
    if (e.n < this.siguiente) return []
    if (e.n > this.siguiente) {
      if (!this.espera.has(e.n)) this.espera.set(e.n, e)
      return []
    }
    this.espera.delete(e.n)
    this.siguiente++
    return [e, ...this.seguidos()]
  }

  private seguidos(): E[] {
    const r: E[] = []
    for (let e = this.espera.get(this.siguiente); e; e = this.espera.get(this.siguiente)) {
      this.espera.delete(e.n)
      r.push(e)
      this.siguiente++
    }
    return r
  }

  /** Los que faltan para poder seguir (de `desde` a `hasta`, los dos incluidos), o null si no se espera ninguno. */
  get hueco(): { desde: number; hasta: number } | null {
    if (this.espera.size === 0) return null
    let min = Infinity
    for (const n of this.espera.keys()) if (n < min) min = n
    return { desde: this.siguiente, hasta: min - 1 }
  }

  saltarHueco(): { faltan: number; eventos: E[] } {
    const h = this.hueco
    if (!h) return { faltan: 0, eventos: [] }
    this.siguiente = h.hasta + 1
    return { faltan: h.hasta - h.desde + 1, eventos: this.seguidos() }
  }
}

// ---------------------------------------------------------------- la conversación de una sesión

/** `k`: clave de la línea, única en su conversación y estable (para React). */
export type Linea = { k: number; t: number } & (
  /** `n`: el número de su evento, con el que se piden sus fotos (`foto.leer`). */
  | { clase: 'persona'; texto: string; fotos: number; n: number; adjuntas: readonly FotoGuardada[] }
  | { clase: 'agente'; texto: string; cortado: boolean }
  | { clase: 'herramienta'; id: string; nombre: string; entrada: string; resultado: { error: boolean; contenido: string; recortado: boolean } | null }
  | { clase: 'error'; codigo: string; texto: string }
  | { clase: 'nota'; texto: string }
)
type SinClave<T> = T extends unknown ? Omit<T, 'k'> : never

/** Las líneas se pintan por bloques de este tamaño; cada uno lleva su revisión (un evento repinta solo el suyo). */
export const POR_BLOQUE = 100
const MAX_ESCRIBIENDO = 200_000

export class Conversacion {
  readonly lineas: Linea[] = []
  /** La revisión de cada bloque de `POR_BLOQUE` líneas. */
  readonly revs: number[] = []
  /** Lo que el agente está escribiendo ahora (llega a trozos hasta que llega entero). */
  escribiendo = ''
  estado: EstadoAgente | null = null
  motivo: string | null = null
  modelo: string | null = null
  contexto: { usado: number; maximo: number | null } | null = null
  /** Lo que dijo el lanzador al pararlo por un tope; null si no está parado por eso. */
  topado: string | null = null
  /** Desde cuándo trabaja en la respuesta de ahora (hora del lanzador); null si no trabaja. */
  desde: number | null = null
  ultima: { texto: string; t: number } | null = null
  /** Las preguntas de cada petición, para cuando `agentes.listar` solo dice que hay una. */
  readonly preguntas = new Map<string, Pregunta[]>()
  private readonly pedidos = new Map<string, string>()
  private readonly porHerramienta = new Map<string, number>()
  private clave = 0
  private tParcial = 0

  private poner(l: SinClave<Linea>): void {
    this.lineas.push({ ...l, k: ++this.clave } as Linea)
    this.tocar(this.lineas.length - 1)
  }

  private tocar(i: number): void {
    const b = Math.floor(i / POR_BLOQUE)
    this.revs[b] = (this.revs[b] ?? 0) + 1
  }

  nota(texto: string, t: number): void {
    this.poner({ clase: 'nota', texto, t })
  }

  /** Lo que llevaba escrito cuando dejó de trabajar sin acabar la frase: se queda, marcado como cortado. */
  private cortar(): void {
    if (this.escribiendo === '') return
    this.poner({ clase: 'agente', texto: this.escribiendo, cortado: true, t: this.tParcial })
    this.ultima = { texto: this.escribiendo, t: this.tParcial }
    this.escribiendo = ''
  }

  aplicar(e: Evento): void {
    switch (e.tipo) {
      case 'agente.inicio':
        if (e.modelo) this.modelo = e.modelo
        return
      case 'persona.mensaje':
        this.topado = null
        this.desde ??= e.t
        this.poner({ clase: 'persona', texto: e.texto, fotos: e.fotos, n: e.n, adjuntas: e.adjuntas ?? [], t: e.t })
        return
      case 'agente.texto_parcial':
        if (this.escribiendo.length < MAX_ESCRIBIENDO) this.escribiendo += e.texto
        this.tParcial = e.t
        return
      case 'agente.texto':
        this.escribiendo = ''
        if (e.texto.trim() === '') return
        this.poner({ clase: 'agente', texto: e.texto, cortado: false, t: e.t })
        this.ultima = { texto: e.texto, t: e.t }
        return
      case 'agente.usa_herramienta':
        this.poner({ clase: 'herramienta', id: e.id, nombre: e.nombre, entrada: e.entrada, resultado: null, t: e.t })
        if (e.id) this.porHerramienta.set(e.id, this.lineas.length - 1)
        return
      case 'agente.resultado': {
        const resultado = { error: e.error, contenido: e.contenido, recortado: e.recortado }
        const i = this.porHerramienta.get(e.id)
        const l = i === undefined ? undefined : this.lineas[i]
        if (i !== undefined && l?.clase === 'herramienta') {
          this.lineas[i] = { ...l, resultado }
          this.tocar(i)
        } else this.poner({ clase: 'herramienta', id: e.id, nombre: '', entrada: '', resultado, t: e.t })
        return
      }
      case 'permiso.pedido':
        this.pedidos.set(e.peticion, t('agentes.permisoPara', { action: actionOf(e.herramienta) }))
        return
      case 'pregunta.pedida':
        this.preguntas.set(e.peticion, e.preguntas)
        this.pedidos.set(e.peticion, t('agentes.pregunta', { texto: e.preguntas.map((p) => p.pregunta).join(' · ') || t('agentes.sinTexto') }))
        return
      case 'permiso.retirado':
        this.nota(`${this.pedidos.get(e.peticion) ?? t('agentes.permiso')}. ${e.motivo || t('agentes.yaNoHaceFalta')}`, e.t)
        return
      case 'agente.fin_respuesta':
        this.cortar()
        if (e.negados.length > 0) this.nota(t('agentes.noSeLeDejo', { lista: [...new Set(e.negados.map(actionOf))].join(', ') }), e.t)
        return
      case 'agente.contexto':
        this.contexto = { usado: e.usado, maximo: e.maximo }
        return
      case 'agente.estado':
        this.estado = e.estado
        this.motivo = e.motivo
        if (!trabaja(e.estado)) {
          this.cortar()
          this.desde = null
        } else this.desde ??= e.estado === 'arrancando' ? null : e.t
        if (e.motivo) this.nota(e.motivo, e.t)
        return
      case 'agente.error':
        if (e.codigo === 'tope') this.topado = e.texto
        this.poner({ clase: 'error', codigo: e.codigo, texto: e.texto, t: e.t })
        return
      case 'cuenta.limite':
    }
  }
}

/** El estado dicho en palabras (§3). Uno que esta versión no conoce no se adivina. */
export function estadoEnPalabras(e: EstadoAgente | null, o: { topado: boolean; pregunta: boolean; motivo: string | null; vivo?: boolean }): string {
  // Guardada como en marcha, pero el lanzador ya no la lleva: no se sabe cómo acabó, sí que no está.
  if (o.vivo === false && !esFinal(e)) return t('agentes.estado.noEnMarcha')
  switch (e) {
    case 'arrancando': return t('agentes.estado.arrancando')
    case 'trabajando': return t('agentes.estado.trabajando')
    case 'espera_permiso': return t(o.pregunta ? 'agentes.estado.pregunta' : 'agentes.estado.permiso')
    case 'espera_mensaje': return t(o.topado ? 'agentes.estado.topado' : esMotivoDeParada(o.motivo) ? 'agentes.estado.paradoEspera' : 'agentes.estado.espera')
    case 'terminado': return t('agentes.estado.cerrado')
    case 'parado': return t('agentes.estado.parado')
    case 'muerto': return t('agentes.estado.muerto')
    default: return t('agentes.estado.noSe')
  }
}

/**
 * El motivo que pone el lanzador al parar a mano («Parado: …» / «Stopped: …»). El historial guarda el texto en el
 * idioma que tenía la aplicación entonces: se reconocen los dos.
 */
const esMotivoDeParada = (m: string | null): boolean => m !== null && /^(?:Parado|Stopped)\b/.test(m)

// ---------------------------------------------------------------- permisos: qué quiere hacer, entero y a la vista

/** Los que no se ven, los que cambian el sentido de la lectura y los de control (menos salto de línea y tabulador). */
// eslint-disable-next-line no-control-regex
const ESCONDIDOS = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00a0\u00ad\u034f\u061c\u115f\u1160\u1680\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u2800\u3000\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb]|[\u{e0000}-\u{e0fff}]/gu

/** El texto con lo escondido puesto a la vista («⟨U+202E⟩»): lo que se aprueba es lo que se lee. */
export function aLaVista(s: string): string {
  return s.replace(ESCONDIDOS, (c) => `⟨U+${c.codePointAt(0)!.toString(16).toUpperCase().padStart(4, '0')}⟩`)
}

export interface PermisoDescrito {
  titulo: string
  terminal: boolean
  /** Llega a internet: la terminal de Claude Code (AGENTES.md §2.3). La del motor de TALOS va encerrada, sin red (MOTOR.md §4). */
  red: boolean
  /** Lo que el agente dice de ella, con sus palabras. */
  dice: string | null
  /** Todo lo que lleva la petición, sin dejar nada fuera; `clave` null es la orden misma. */
  partes: { clave: string | null; valor: string }[]
  /** Ha llegado entera: el lanzador no la da por recortada y se lee como un objeto JSON. */
  completa: boolean
  /** Se puede decir que sí. Lo que no ha llegado entero, o un fichero que no se sabe cuál es, no. */
  aprobable: boolean
  /** No cabe en la tarjeta: se recorta a la vista y hay que abrirla. */
  larga: boolean
  /** Qué aprueba «Sí, en esta sesión» (§2.3: la herramienta entera, no solo esta petición). */
  enSesion: string
}

const LARGA_CARACTERES = 320
const LARGA_LINEAS = 7
const ESCRIBEN = new Map<string, { titulo: ClaveSimple; ruta: string; enSesion: ClaveSimple }>([
  ['Write', { titulo: 'agentes.quiere.escribir', ruta: 'file_path', enSesion: 'agentes.sesion.escribir' }],
  ['Edit', { titulo: 'agentes.quiere.cambiar', ruta: 'file_path', enSesion: 'agentes.sesion.cambiar' }],
  ['NotebookEdit', { titulo: 'agentes.quiere.cuaderno', ruta: 'notebook_path', enSesion: 'agentes.sesion.cuaderno' }],
  // Las del motor de TALOS (D-233): mismos títulos, sus campos.
  ['escribir', { titulo: 'agentes.quiere.escribir', ruta: 'ruta', enSesion: 'agentes.sesion.escribir' }],
  ['editar', { titulo: 'agentes.quiere.cambiar', ruta: 'ruta', enSesion: 'agentes.sesion.cambiar' }],
])
/** La orden de terminal: `command` en Claude Code, `orden` en el motor de TALOS. */
const ORDEN_DE_TERMINAL = new Map([['Bash', 'command'], ['terminal', 'orden']])
const NOMBRE_DE_CAMPO = new Map<string, ClaveSimple>([['file_path', 'agentes.campo.fichero'], ['notebook_path', 'agentes.campo.fichero'], ['content', 'agentes.campo.contenido'], ['old_string', 'agentes.campo.quita'], ['new_string', 'agentes.campo.pone'], ['buscar', 'agentes.campo.quita'], ['poner', 'agentes.campo.pone'], ['todas', 'agentes.campo.todas'], ['plazo_s', 'agentes.campo.plazo']])

const nombreDeCampo = (k: string): string => {
  const c = NOMBRE_DE_CAMPO.get(k)
  return c ? t(c) : k
}

const enTexto = (v: unknown): string => (typeof v === 'string' ? v : (JSON.stringify(v) ?? String(v)))
function comoObjeto(entrada: string): Objeto | null {
  try {
    return objeto(JSON.parse(entrada))
  } catch {
    return null
  }
}

/** `recortada`: lo dice el lanzador (pasa de su tope y falta el final). Entonces solo se puede decir que no (§2.3). */
export function describirPermiso(herramienta: string, entrada: string, recortada: boolean): PermisoDescrito {
  const campoOrden = ORDEN_DE_TERMINAL.get(herramienta)
  const terminal = campoOrden !== undefined
  const escribe = ESCRIBEN.get(herramienta)
  const titulo = terminal ? t('agentes.quiere.terminal') : escribe ? t(escribe.titulo) : t('agentes.quiere.usar', { action: actionOf(herramienta) })
  const enSesion = terminal ? t('agentes.sesion.terminal') : escribe ? t(escribe.enSesion) : t('agentes.sesion.usar', { action: actionOf(herramienta) })
  const o = recortada ? null : comoObjeto(entrada)
  const partes: PermisoDescrito['partes'] = []
  let dice: string | null = null
  let aprobable = true
  if (o) {
    const claves = Object.keys(o)
    if (terminal) {
      if (typeof o[campoOrden!] === 'string') partes.push({ clave: null, valor: o[campoOrden!] as string })
      else aprobable = false
      if (typeof o.description === 'string') dice = o.description
    }
    if (escribe) {
      if (typeof o[escribe.ruta] === 'string') partes.push({ clave: t('agentes.campo.fichero'), valor: o[escribe.ruta] as string })
      else aprobable = false
    }
    for (const k of claves) {
      if (terminal && ((k === campoOrden && typeof o[k] === 'string') || (k === 'description' && dice !== null))) continue
      if (escribe && k === escribe.ruta && typeof o[k] === 'string') continue
      partes.push({ clave: nombreDeCampo(k), valor: enTexto(o[k]) })
    }
    if (partes.length === 0) partes.push({ clave: null, valor: entrada })
  } else {
    // Ni la ruta de un fichero se saca de un recorte: lo que falta puede decir otra cosa.
    aprobable = false
    partes.push({ clave: null, valor: entrada })
  }
  const vistas = partes.map((p) => ({ clave: p.clave === null ? null : aLaVista(p.clave), valor: aLaVista(p.valor) }))
  const caracteres = vistas.reduce((s, p) => s + p.valor.length, 0)
  const lineas = vistas.reduce((s, p) => s + p.valor.split('\n').length, 0)
  return {
    titulo, terminal, red: herramienta === 'Bash', dice: dice === null || dice.trim() === '' ? null : aLaVista(dice), partes: vistas, completa: o !== null, aprobable,
    larga: caracteres > LARGA_CARACTERES || lineas > LARGA_LINEAS, enSesion,
  }
}

/** Lo que queda pendiente quitando lo ya contestado o retirado (un aviso repetido o tardío no lo resucita). */
export function trasResponder<P extends { peticion: string }>(retiradas: ReadonlySet<string>, pendientes: P[]): P[] {
  return pendientes.filter((p) => !retiradas.has(p.peticion))
}

/** Las preguntas de una petición sacadas de su entrada (lo que da `agentes.listar`); null si llegó recortada. */
export function preguntasDeEntrada(entrada: string): Pregunta[] | null {
  const o = comoObjeto(entrada)
  if (!o || !Array.isArray(o.questions)) return null
  const r = o.questions.flatMap((q) => {
    const x = objeto(q)
    if (!x || typeof x.question !== 'string' || x.question === '') return []
    return [{ pregunta: x.question, opciones: Array.isArray(x.options) ? x.options.flatMap((y) => { const l = objeto(y)?.label; return typeof l === 'string' ? [l] : [] }) : [], varias: x.multiSelect === true }]
  })
  return r.length > 0 ? r : null
}

// ---------------------------------------------------------------- lo que contesta el lanzador (`dato: unknown`)

export interface PendienteListado {
  peticion: string
  herramienta: string
  pregunta: boolean
  entrada: string
  recortada: boolean
}
export interface VivoListado {
  agente: string
  sesion: string
  estado: EstadoAgente | null
  cuenta: string
  perfil: string
  modelo: string | null
  /** Tiene su programa en marcha: cuenta para el tope de dos a la vez (uno parado que espera un mensaje, no). */
  proceso: boolean
  pendientes: PendienteListado[]
}
export interface SesionListada {
  sesion: string
  estado: EstadoAgente | null
  perfil: string
  cuenta: string
  creada: number | null
  ultima: number | null
  gasto: number | null
}

export function leerListado(dato: unknown): { vivos: VivoListado[]; sesiones: SesionListada[] } | null {
  const o = objeto(dato)
  if (!o || !Array.isArray(o.vivos) || !Array.isArray(o.sesiones)) return null
  const vivos = o.vivos.flatMap((v): VivoListado[] => {
    const x = objeto(v)
    if (!x || typeof x.agente !== 'string' || typeof x.sesion !== 'string') return []
    const pendientes = (Array.isArray(x.pendientes) ? x.pendientes : []).flatMap((p): PendienteListado[] => {
      const y = objeto(p)
      if (!y || typeof y.peticion !== 'string' || y.peticion === '' || typeof y.herramienta !== 'string') return []
      return [{ peticion: y.peticion, herramienta: y.herramienta, pregunta: y.pregunta === true, entrada: txt(y.entrada), recortada: y.recortada === true }]
    })
    return [{ agente: x.agente, sesion: x.sesion, estado: estadoDe(x.estado), cuenta: txt(x.cuenta), perfil: txt(x.perfil), modelo: textoONull(x.modelo), proceso: x.proceso === true, pendientes }]
  })
  const sesiones = o.sesiones.flatMap((v): SesionListada[] => {
    const x = objeto(v)
    if (!x || typeof x.sesion !== 'string') return []
    return [{ sesion: x.sesion, estado: estadoDe(x.estado), perfil: txt(x.perfil), cuenta: txt(x.cuenta), creada: num(x.creada), ultima: num(x.ultima), gasto: num(x.coste_estimado_usd) }]
  })
  return { vivos, sesiones }
}

export function leerHistorial(dato: unknown): { eventos: unknown[]; mas: boolean } | null {
  const o = objeto(dato)
  return o && Array.isArray(o.eventos) ? { eventos: o.eventos, mas: o.mas === true } : null
}

export interface Cuenta {
  id: string
  nombre: string
  tipo: 'suscripcion' | 'clave_api' | null
  /** Está guardada, pero no se puede usar (sin su clave, de un proveedor que ya no está…). */
  noSirve?: true
}

export function leerCuentas(dato: unknown): Cuenta[] | null {
  if (!Array.isArray(dato)) return null
  return dato.flatMap((v) => {
    const x = objeto(v)
    if (!x || typeof x.id !== 'string' || x.id === '') return []
    return [{ id: x.id, nombre: txt(x.nombre) || x.id, tipo: x.tipo === 'suscripcion' || x.tipo === 'clave_api' ? x.tipo : null, ...(x.tipo === 'proveedor' && x.para_lanzar === false ? { noSirve: true as const } : {}) }]
  })
}

export interface Uso {
  utilizacion: number | null
  seReinicia: number | null
  ventana: string | null
}

export function leerUso(dato: unknown): Uso | null {
  const l = objeto(objeto(dato)?.limite)
  return l ? { utilizacion: num(l.utilizacion), seReinicia: num(l.se_reinicia), ventana: textoONull(l.ventana) } : null
}

/** Lo usado de una cuenta, en %. El lanzador da una fracción (0,39); otra cosa no se sabe qué es. */
export function porcentajeDeUso(u: number | null): number | null {
  return u !== null && u >= 0 && u <= 2 ? Math.round(u * 100) : null
}

/** El identificador de la habilidad de TALOS en `catalogo.listar`, o null si no la ofrece. */
export function habilidadDeTalos(dato: unknown): string | null {
  const s = objeto(dato)?.skills
  if (!Array.isArray(s)) return null
  for (const x of s) {
    const o = objeto(x)
    if (o && o.origen === 'TALOS' && typeof o.id === 'string') return o.id
  }
  return null
}

export interface HookListado { id: string; nombre: string; origen: 'usuario' | 'proyecto'; linea: string }

/** Los hooks que se pueden elegir: los de la configuración de Claude Code de la persona y los del proyecto. */
export function hooksDelCatalogo(dato: unknown): HookListado[] {
  const l = objeto(dato)?.hooks
  if (!Array.isArray(l)) return []
  return l.flatMap((v): HookListado[] => {
    const x = objeto(v)
    if (!x || typeof x.id !== 'string' || x.id === '' || (x.origen !== 'usuario' && x.origen !== 'proyecto')) return []
    return [{ id: x.id, nombre: txt(x.nombre), origen: x.origen, linea: txt(x.linea) || txt(x.nombre) || x.id }]
  })
}

/**
 * Cómo sale el botón de hooks al pie de la caja (D-295). Con hooks en el catálogo, se eligen. Si el catálogo ya ha
 * contestado y no trae ninguno (el motor de TALOS no los corre, D-248), apagado y con «Coming soon». Sin respuesta del
 * catálogo, nada: no se sabe aún.
 */
export function comoSalenLosHooks(catalogoLeido: boolean, hooks: readonly unknown[]): 'elegir' | 'luego' | 'nada' {
  if (hooks.length > 0) return 'elegir'
  return catalogoLeido ? 'luego' : 'nada'
}

/**
 * The first sentence of a problem, for the line under the box: what is wrong, without the reason or the fix, which are
 * read whole behind the (i). It is cut at the first full stop or colon with a space after it.
 */
export function shortProblem(text: string): string {
  return /^(.+?)[.:](?:\s|$)/s.exec(text.trim())?.[1] ?? text.trim()
}

// ---------------------------------------------------------------- lanzar

/** Los agentes que caben a la vez en un proyecto (D-160). Lo hace cumplir el lanzador; aquí se dice antes de escribir. */
export const A_LA_VEZ = 2

/** Por qué no cabe otro agente y qué se puede hacer. */
export function textoDeLleno(nombres: readonly string[]): string {
  return t('agentes.lleno', { nombres: lista(nombres.map((n) => t('agentes.entre', { x: n }))) })
}

/** Los topes con los que se abre la caja la primera vez (los de serie del lanzador) y los máximos que acepta (AGENTES.md §4). */
export const TOPES_DE_LA_CAJA = { gasto_usd: 5, vueltas: 40 } as const
export const TOPES_MAXIMOS = { gasto_usd: 50, vueltas: 200 } as const

export interface TopesEscritos { gasto_usd: string; vueltas: string }

/** Lo escrito en los dos campos del tope, o qué tiene de malo. Nada se redondea ni se recorta por detrás. */
export function leerTopes(x: TopesEscritos): { topes: { gasto_usd: number; vueltas: number } } | { malo: 'gasto_usd' | 'vueltas'; texto: string } {
  const gasto = /^\d{1,6}([.,]\d{1,2})?$/.test(x.gasto_usd.trim()) ? Number(x.gasto_usd.trim().replace(',', '.')) : NaN
  if (!(gasto > 0 && gasto <= TOPES_MAXIMOS.gasto_usd)) return { malo: 'gasto_usd', texto: t('agentes.topeGasto', { min: numeroFijo(0.01, 2), max: TOPES_MAXIMOS.gasto_usd }) }
  const vueltas = /^\d{1,6}$/.test(x.vueltas.trim()) ? Number(x.vueltas.trim()) : NaN
  if (!(vueltas >= 1 && vueltas <= TOPES_MAXIMOS.vueltas)) return { malo: 'vueltas', texto: t('agentes.topeVueltas', { max: TOPES_MAXIMOS.vueltas }) }
  return { topes: { gasto_usd: gasto, vueltas } }
}

/** Con el separador decimal del idioma; `leerTopes` acepta los dos. */
export const topesEscritos = (x: { gasto_usd: number; vueltas: number }): TopesEscritos => ({ gasto_usd: idioma() === 'es' ? String(x.gasto_usd).replace('.', ',') : String(x.gasto_usd), vueltas: String(x.vueltas) })

export function perfilDeDiseno(nombre: string, habilidad: string | null, hooks: string[] = []): Perfil {
  return { nombre, funcion: 'diseñar', como_actua: '', instrucciones_fijas: [], skills: habilidad ? [habilidad] : [], hooks, mcp: ['talos'], permisos: 'normal' }
}

export function nombreLibre(base: string, usados: readonly string[]): string {
  if (!usados.includes(base)) return base
  let i = 2
  while (usados.includes(`${base} ${i}`)) i++
  return `${base} ${i}`
}

// ---------------------------------------------------------------- palabras

/** Dinero con dos decimales, con el separador del idioma. Algo que no llega a un céntimo no es «0,00». */
export function usd(x: number): string {
  if (x > 0 && x < 0.01) return t('agentes.menosDe', { x: numeroFijo(0.01, 2) })
  return numeroFijo(x, 2)
}

export function duracion(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  if (s < 60) return `${s} s`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m} min ${s % 60} s` : `${Math.floor(m / 60)} h ${m % 60} min`
}

/** «45 s», «12 min», «1 h 5 min»: sin segundos a partir del minuto. */
export function duracionBreve(ms: number): string {
  const m = Math.floor(ms / 60_000)
  return m >= 1 && m < 60 ? `${m} min` : duracion(ms)
}

export function hace(ms: number): string {
  const m = Math.floor(ms / 60_000)
  if (m < 1) return t('agentes.ahora')
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  return h < 48 ? `${h} h` : `${Math.floor(h / 24)} d`
}

const VERBOS = new Map<string, ClaveSimple>([['Bash', 'agentes.verbo.terminal'], ['Read', 'agentes.verbo.lee'], ['Write', 'agentes.verbo.escribe'], ['Edit', 'agentes.verbo.cambia'], ['NotebookEdit', 'agentes.verbo.cambia'], ['Glob', 'agentes.verbo.busca'], ['Grep', 'agentes.verbo.busca'], ['Skill', 'agentes.verbo.habilidad'], ['AskUserQuestion', 'agentes.verbo.pregunta'],
  // Las del motor de TALOS (D-233).
  ['terminal', 'agentes.verbo.terminal'], ['leer', 'agentes.verbo.lee'], ['listar', 'agentes.verbo.mira'], ['buscar', 'agentes.verbo.busca'], ['escribir', 'agentes.verbo.escribe'], ['editar', 'agentes.verbo.cambia'], ['ver_imagen', 'agentes.verbo.mira']])
/** What each tool does, as an action («write a file»): its own name is internal, and it is not said to the person. */
const ACTIONS = new Map<string, ClaveSimple>([
  ['Bash', 'agents.action.terminal'], ['Read', 'agents.action.read'], ['Write', 'agents.action.write'], ['Edit', 'agents.action.change'], ['NotebookEdit', 'agents.action.notebook'], ['Glob', 'agents.action.search'], ['Grep', 'agents.action.search'],
  // Those of the TALOS engine (D-233).
  ['terminal', 'agents.action.terminal'], ['leer', 'agents.action.read'], ['listar', 'agents.action.list'], ['buscar', 'agents.action.search'], ['escribir', 'agents.action.write'], ['editar', 'agents.action.change'], ['ver_imagen', 'agents.action.image']])
/** One that is not known, or of another program, is said by its name. */
export function actionOf(tool: string): string {
  const key = ACTIONS.get(tool)
  return key ? t(key) : t('agents.action.use', { tool: aLaVista(tool) })
}
const LO_QUE_IMPORTA = ['command', 'orden', 'file_path', 'notebook_path', 'ruta', 'pattern', 'patron', 'skill', 'part', 'assembly', 'path']

/** Una herramienta en una línea: qué hace y con qué. */
export function lineaDeHerramienta(nombre: string, entrada: string): { verbo: string; que: string } {
  const talos = /^mcp__talos__(.+)$/.exec(nombre)
  const clave = VERBOS.get(nombre)
  const verbo = talos ? `TALOS · ${talos[1]}` : clave ? t(clave) : (nombre || t('agentes.herramientaNoSe'))
  const o = comoObjeto(entrada)
  let que = entrada
  if (o) {
    const k = LO_QUE_IMPORTA.find((x) => typeof o[x] === 'string') ?? Object.keys(o).find((x) => typeof o[x] === 'string')
    que = k ? (o[k] as string) : ''
  }
  return { verbo, que: aLaVista(que.slice(0, 300)).replace(/\s+/g, ' ').trim() }
}
