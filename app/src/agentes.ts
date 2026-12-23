// Lo que la página sabe de los agentes, fuera de React (como `datos.ts`): se conecta al puente `window.talosAgentes`,
// aplica los eventos en orden y guarda agentes, conversaciones, permisos, gasto y cuentas. Las reglas puras están en
// `dominio/agentes.ts`; quien arranca y vigila agentes es el lanzador (proceso principal): aquí solo se pide.
//
// Reglas:
// - Los eventos se aplican por `sesion` y `n`. Si falta uno, se pide `sesion.historial`; si el historial tampoco lo
//   tiene (no se pudo guardar), se sigue y se dice cuántos faltan: un hueco no congela la conversación.
// - Un permiso pendiente sale solo de un evento en vivo o de `agentes.listar`, nunca del historial (uno viejo de un
//   agente muerto no se puede contestar), y no espera al orden: se enseña en cuanto llega.
// - El gasto es el que lleva el lanzador, que es con el que compara su tope (`agentes.listar`); no se suma aquí.
// - Nada se manda dos veces: mientras una petición está en vuelo, la misma no vuelve a salir.

import type { CodigoError, EstadoAgente, Evento, Foto, FotoDelHistorial, Peticion, PuenteAgentes } from './api/agentes.ts'
import {
  A_LA_VEZ, Conversacion, esFinal, habilidadDeTalos, hooksDelCatalogo, leerCuentas, leerEvento, leerFotoDelHistorial, leerHistorial, leerListado, leerUso, nombreLibre, OrdenDeEventos, perfilDeDiseno,
  leerTopes, preguntasDeEntrada, textoDeLleno, TOPES_DE_LA_CAJA, topesEscritos, trabaja, trasResponder, type Cuenta, type HookListado, type Linea, type Pregunta, type SesionListada, type TopesEscritos, type Uso, type VivoListado,
} from './dominio/agentes.ts'
import { FotosDelMensaje } from './fotos.ts'
import { t, type ClaveSimple } from './idioma/idioma.ts'
import { alCambiarCuentas } from './cuentas/cuentas.ts'

export interface Aviso {
  codigo: string
  titulo: string
  texto: string
}

export interface PendienteVista {
  peticion: string
  herramienta: string
  entrada: string
  /** No ha llegado entera: solo se puede decir que no. */
  recortada: boolean
  /** Las preguntas, si es una pregunta; null si es un permiso. `[]`: es una pregunta que no se ha podido leer. */
  preguntas: Pregunta[] | null
  contestando: boolean
  error: string | null
}

export interface AgenteVista {
  sesion: string
  /** El identificador con el que se le habla; null si solo está guardado. */
  agente: string | null
  nombre: string
  cuenta: string | null
  modelo: string | null
  estado: EstadoAgente | null
  motivo: string | null
  /** Vive para el lanzador (no ha acabado): se le puede escribir, parar o cerrar. */
  vivo: boolean
  /** Tiene su programa en marcha: cuenta para el tope de dos a la vez. */
  enMarcha: boolean
  /** Vivo, o lo ha estado desde que se abrió la página: va en la lista y no en «anteriores». */
  deAhora: boolean
  topado: string | null
  creada: number
  desde: number | null
  gasto: number | null
  tope: { gasto_usd: number; vueltas: number } | null
  contexto: { usado: number; maximo: number | null } | null
  pendientes: PendienteVista[]
  ultima: { texto: string; t: number } | null
  lineas: readonly Linea[]
  revs: readonly number[]
  escribiendo: string
  historial: 'sin_pedir' | 'cargando' | 'bien' | 'error'
  errorHistorial: string | null
  accion: 'parando' | 'cerrando' | 'retomando' | null
  aviso: Aviso | null
}

export interface CuentaVista extends Cuenta {
  uso: Uso | null
  /** ¿Tiene la sesión iniciada? null: no se sabe. */
  sesion: boolean | null
  plan: string | null
  /** Por qué no se puede usar (o no se sabe si se puede), dicho en llano. */
  problema: string | null
  /** Motor de TALOS: el modelo no tiene precio en la lista (no hay tope de gasto, solo de vueltas). null: no se sabe. */
  sinPrecio: boolean | null
  /** Motor de TALOS: lo que se dice del contexto del modelo cuando nadie lo sabe y se supone (D-260); null si se sabe. */
  contextoSupuesto: string | null
}

export interface HookVista extends HookListado {
  /** Irá con el próximo agente. */
  elegido: boolean
}

export interface EstadoAgentes {
  conexion: 'conectando' | 'lista' | 'error'
  problema: string | null
  agentes: AgenteVista[]
  cuentas: CuentaVista[]
  cuentasLeidas: boolean
  problemaCuentas: string | null
  cuentaElegida: string | null
  /** La sesión elegida: a quién se le escribe y qué conversación se lee. null: lo que se escriba lanza un agente. */
  elegida: string | null
  enviando: boolean
  avisoEnvio: Aviso | null
  /** Por qué no han salido las notas: se dice junto a ellas, no en la caja. */
  avisoNotas: Aviso | null
  /** Los topes del próximo agente, tal como están escritos en la caja (pueden estar a medias). */
  topes: TopesEscritos
  /** ¿Llevará el próximo agente la habilidad de TALOS? null: el catálogo no ha contestado. */
  habilidad: boolean | null
  /** Lo que se escriba es un encargo nuevo: al lanzarlo, el proyecto se prepara (habilidad y plantilla, sin pisar nada). */
  encargo: boolean
  hooks: HookVista[]
}

export interface Memoria {
  leer(): string | null
  guardar(s: string): void
}

const CLAVE = 'talos-ventana-agentes'
export const memoriaDeLaSesion: Memoria = {
  leer: () => { try { return sessionStorage.getItem(CLAVE) } catch { return null } },
  guardar: (s) => { try { sessionStorage.setItem(CLAVE, s) } catch { /* sin almacenamiento: al recargar se pierde */ } },
}

const CLAVE_BORRADOR = 'talos-ventana-borrador'
/** Lo escrito en la caja, para cuando la aplicación se cierra (o se cae) con el mensaje a medias: va con sus fotos. */
export const memoriaDelBorrador: Memoria = {
  leer: () => { try { return localStorage.getItem(CLAVE_BORRADOR) } catch { return null } },
  guardar: (s) => { try { localStorage.setItem(CLAVE_BORRADOR, s) } catch { /* sin almacenamiento: al cerrar se pierde */ } },
}

const CLAVE_TOPES = 'talos-ventana-topes'
/** El último tope con el que se lanzó un agente: dura más que la ventana abierta. */
export const memoriaDeTopes: Memoria = {
  leer: () => { try { return localStorage.getItem(CLAVE_TOPES) } catch { return null } },
  guardar: (s) => { try { localStorage.setItem(CLAVE_TOPES, s) } catch { /* sin almacenamiento: la próxima vez, los de serie */ } },
}

/** Los hooks elegidos la última vez. Su id lleva la huella de lo que hacen: uno cambiado hay que volver a elegirlo. */
function hooksGuardados(m: Memoria): string[] {
  try {
    const g = JSON.parse(m.leer() ?? 'null') as { hooks?: unknown } | null
    return Array.isArray(g?.hooks) ? g.hooks.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

/** Los guardados, si siguen valiendo; si no, los de serie. */
function topesGuardados(m: Memoria): TopesEscritos {
  try {
    const g = JSON.parse(m.leer() ?? 'null') as { gasto_usd?: unknown; vueltas?: unknown } | null
    if (typeof g?.gasto_usd === 'number' && typeof g.vueltas === 'number') {
      const escritos = topesEscritos({ gasto_usd: g.gasto_usd, vueltas: g.vueltas })
      if ('topes' in leerTopes(escritos)) return escritos
    }
  } catch {
    // lo guardó otra versión: los de serie
  }
  return topesEscritos(TOPES_DE_LA_CAJA)
}

const TITULOS: Record<CodigoError, ClaveSimple> = {
  mensaje_no_valido: 'agentes.err.mensaje_no_valido',
  no_existe: 'agentes.err.no_existe',
  tope: 'agentes.err.tope',
  sin_sesion: 'agentes.err.sin_sesion',
  sin_claude: 'agentes.err.sin_claude',
  sin_motor: 'agentes.err.sin_motor',
  sin_talos: 'agentes.err.sin_talos',
  ocupado: 'agentes.err.ocupado',
  interno: 'agentes.err.interno',
  clave_no_vale: 'agentes.err.clave_no_vale',
  sin_almacen: 'agentes.err.sin_almacen',
}

/** Lo que se dice sin ninguna cuenta: el motor de TALOS trabaja con la de un proveedor o con un modelo del equipo. */
export const sinCuentas = (): string => t('agentes.sinCuentas')

/** Errores por algo que falta en el equipo: los mismos que adelanta `cuenta.estado`. */
const DEL_EQUIPO = new Set(['sin_claude', 'sin_motor', 'sin_sesion', 'sin_talos'])

/** Cuánto se espera una respuesta: lanzar y escribir pueden tener que arrancar el programa. */
const PLAZO_MS = { largo: 90_000, corto: 30_000 }
const AVISAR_CADA_MS = 50
const MAX_SUELTOS = 5000

type SinId<T> = T extends unknown ? Omit<T, 'id'> : never
type Contestado = { ok: true; dato: unknown } | { ok: false; aviso: Aviso }

interface Pendiente extends PendienteVista {
  /** En qué momento se supo de ella (para no borrarla con un listado anterior). */
  visto: number
}

interface Sesion {
  sesion: string
  agente: string | null
  nombre: string
  cuenta: string | null
  modelo: string | null
  creada: number
  gasto: number | null
  deAhora: boolean
  /** Último estado sabido, en vivo o del listado (la conversación puede ir detrás si falta algún evento). */
  estado: EstadoAgente | null
  motivo: string | null
  enMarcha: boolean
  vistoEstado: number
  orden: OrdenDeEventos<Evento>
  c: Conversacion
  pendientes: Pendiente[]
  historial: AgenteVista['historial']
  errorHistorial: string | null
  pidiendo: boolean
  accion: AgenteVista['accion']
  aviso: Aviso | null
  vista: AgenteVista | null
}

const espera = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

export class Agentes {
  private readonly puente: PuenteAgentes
  private readonly memoria: Memoria
  private readonly memoriaTopes: Memoria
  private readonly memoriaBorrador: Memoria
  /** Las fotos que irán con el próximo mensaje. */
  readonly fotos: FotosDelMensaje
  private readonly sesiones = new Map<string, Sesion>()
  /** Eventos de sesiones que aún no se sabe de quién son (llegan antes que la respuesta de `agente.lanzar`). */
  private readonly sueltos = new Map<string, { eventos: Evento[]; desde: number }>()
  /** Sesiones que el lanzador no da para este proyecto (agentes de otro que siguen en marcha): lo suyo no se enseña. */
  private readonly ajenas = new Set<string>()
  private readonly retiradas = new Set<string>()
  private readonly topes = new Map<string, { gasto_usd: number; vueltas: number }>()
  private readonly oyentes = new Set<() => void>()
  private e: EstadoAgentes
  private habilidadId: string | null = null
  private readonly hooksElegidos: Set<string>
  private borradorGuardado = ''
  private leyendoFotos: Promise<unknown> = Promise.resolve()
  /** Lo que se está enviando son las notas, no lo de la caja. */
  private sonNotas = false
  private contador = 0
  /** Sube con cada cosa que llega: dice si un listado pedido antes ya es viejo. */
  private reloj = 0
  private avisoPuesto: ReturnType<typeof setTimeout> | null = null
  private ultimoAviso = 0
  private listando: Promise<void> | null = null
  private otroListado = false
  private relojListado: ReturnType<typeof setTimeout> | null = null
  private fallosListado = 0
  private dejar: (() => void) | null = null
  private dejarCuentas: (() => void) | null = null
  private parado = false
  /** Ya se ha elegido con quién se habla: la persona, o al llegar el primer listado bueno. */
  private decidida = false
  private readonly plazos = new Set<ReturnType<typeof setTimeout>>()

  constructor(puente: PuenteAgentes, memoria: Memoria = memoriaDeLaSesion, memoriaTopes: Memoria = memoriaDeTopes, memoriaBorrador: Memoria = memoriaDelBorrador, fotos: FotosDelMensaje = new FotosDelMensaje()) {
    this.puente = puente
    this.memoria = memoria
    this.memoriaTopes = memoriaTopes
    this.memoriaBorrador = memoriaBorrador
    this.fotos = fotos
    this.hooksElegidos = new Set(hooksGuardados(memoriaTopes))
    this.e = {
      conexion: 'conectando', problema: null, agentes: [], cuentas: [], cuentasLeidas: false, problemaCuentas: null, cuentaElegida: null, elegida: null, enviando: false, avisoEnvio: null, avisoNotas: null, topes: topesGuardados(memoriaTopes), habilidad: null, encargo: false, hooks: [],
    }
    this.recordar()
  }

  // ---------------------------------------------------------------- estado y suscripción

  get estado(): EstadoAgentes {
    return this.e
  }

  /** Lo que la persona tenía a medio escribir (sobrevive a una recarga de la página). */
  get borrador(): string {
    return this.borradorGuardado
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  private poner(cambios: Partial<EstadoAgentes>): void {
    this.e = { ...this.e, ...cambios }
    this.avisar()
  }

  /** Junta los avisos: con miles de eventos seguidos la pantalla se repinta unas veinte veces por segundo. */
  private avisar(): void {
    if (this.avisoPuesto !== null || this.parado) return
    const falta = Math.max(0, this.ultimoAviso + AVISAR_CADA_MS - Date.now())
    this.avisoPuesto = setTimeout(() => this.avisarYa(), falta)
  }

  private avisarYa(): void {
    if (this.avisoPuesto !== null) clearTimeout(this.avisoPuesto)
    this.avisoPuesto = null
    this.ultimoAviso = Date.now()
    this.e = { ...this.e, agentes: [...this.sesiones.values()].sort((a, b) => b.creada - a.creada).map((s) => this.vistaDe(s)) }
    for (const f of this.oyentes) f()
  }

  private sucia(s: Sesion): void {
    s.vista = null
    this.avisar()
  }

  private vistaDe(s: Sesion): AgenteVista {
    s.vista ??= {
      sesion: s.sesion, agente: s.agente, nombre: s.nombre, cuenta: s.cuenta, modelo: s.c.modelo ?? s.modelo, estado: s.estado, motivo: s.motivo,
      vivo: s.agente !== null && !esFinal(s.estado), enMarcha: s.agente !== null && s.enMarcha && !esFinal(s.estado), deAhora: s.deAhora, topado: s.c.topado, creada: s.creada, desde: trabaja(s.estado) ? s.c.desde : null,
      gasto: s.gasto, tope: this.topes.get(s.sesion) ?? null, contexto: s.c.contexto,
      pendientes: s.pendientes.map(({ visto: _visto, ...p }) => p), ultima: s.c.ultima, lineas: s.c.lineas, revs: [...s.c.revs], escribiendo: s.c.escribiendo,
      historial: s.historial, errorHistorial: s.errorHistorial, accion: s.accion, aviso: s.aviso,
    }
    return s.vista
  }

  // ---------------------------------------------------------------- memoria de la ventana

  private recordar(): void {
    try {
      // Recién abierta la aplicación no hay memoria de la sesión: lo que quedó a medias, del borrador.
      const g = (JSON.parse(this.memoria.leer() ?? 'null') ?? JSON.parse(this.memoriaBorrador.leer() ?? 'null')) as Record<string, unknown> | null
      if (!g || typeof g !== 'object') return
      if (typeof g.borrador === 'string') this.borradorGuardado = g.borrador
      if (g.enviando === true && (this.borradorGuardado !== '' || this.fotos.hay)) {
        this.e.avisoEnvio = { codigo: 'recargada', titulo: t('agentes.recargada'), texto: t('agentes.recargada.texto') }
      }
      if (g.enviandoNotas === true) {
        this.e.avisoNotas = { codigo: 'recargada', titulo: t('agentes.recargadaNotas'), texto: t('agentes.recargadaNotas.texto') }
      }
      this.e.elegida = typeof g.elegida === 'string' ? g.elegida : null
      // Un encargo empezado sigue siéndolo al abrir su carpeta (la ventana se recarga): no se cambia por un agente en marcha.
      if (g.encargo === true && this.e.elegida === null) {
        this.e.encargo = true
        this.decidida = true
      }
      this.e.cuentaElegida = typeof g.cuenta === 'string' ? g.cuenta : null
      for (const [k, v] of Object.entries((g.topes ?? {}) as Record<string, { gasto_usd?: unknown; vueltas?: unknown }>)) {
        if (typeof v?.gasto_usd === 'number' && typeof v.vueltas === 'number') this.topes.set(k, { gasto_usd: v.gasto_usd, vueltas: v.vueltas })
      }
    } catch {
      // lo guardó otra versión: se empieza de cero
    }
  }

  private guardar(): void {
    const aMedias = { borrador: this.borradorGuardado, enviando: this.e.enviando && !this.sonNotas, enviandoNotas: this.e.enviando && this.sonNotas }
    this.memoriaBorrador.guardar(JSON.stringify(aMedias))
    this.memoria.guardar(JSON.stringify({ ...aMedias, elegida: this.e.elegida, encargo: this.e.encargo, cuenta: this.e.cuentaElegida, topes: Object.fromEntries(this.topes) }))
  }

  apuntarBorrador(texto: string): void {
    this.borradorGuardado = texto
    this.guardar()
  }

  // ---------------------------------------------------------------- el puente

  iniciar(): void {
    try {
      this.dejar = this.puente.alEvento((x) => this.alEvento(x))
    } catch {
      this.poner({ conexion: 'error', problema: t('agentes.noEscucha') })
      return
    }
    void this.listar()
    void this.leerCuentas()
    void this.leerCatalogo()
    // Ajustes → Cuentas guardó o borró una: se vuelve a leer la lista, y la nueva queda elegida para los agentes nuevos.
    this.dejarCuentas = alCambiarCuentas((nueva) => void this.releerCuentas(nueva))
    // Quien ve «sin sesión iniciada» se va a la terminal y vuelve: al volver se mira otra vez.
    if (typeof window !== 'undefined') window.addEventListener('focus', this.alVolver)
  }

  private alVolver = (): void => {
    void this.volverAMirar()
  }

  /** Mira otra vez lo que faltaba para trabajar (la sesión, un programa, una cuenta) y qué hooks hay. */
  async volverAMirar(): Promise<void> {
    // Sin ninguna cuenta, a lo mejor se ha añadido una mientras tanto.
    if (this.e.cuentasLeidas && this.e.cuentas.length === 0) void this.leerCuentas()
    await Promise.all([...this.e.cuentas.filter((c) => c.problema !== null).map((c) => this.comprobarCuenta(c.id)), this.leerCatalogo()])
  }

  private async leerCatalogo(): Promise<void> {
    const r = await this.pedir({ tipo: 'catalogo.listar' })
    if (!r.ok) return
    this.habilidadId = habilidadDeTalos(r.dato)
    this.poner({ habilidad: this.habilidadId !== null, hooks: hooksDelCatalogo(r.dato).map((h) => ({ ...h, elegido: this.hooksElegidos.has(h.id) })) })
  }

  parar(): void {
    this.parado = true
    this.dejar?.()
    this.dejarCuentas?.()
    if (typeof window !== 'undefined') window.removeEventListener('focus', this.alVolver)
    if (this.avisoPuesto !== null) clearTimeout(this.avisoPuesto)
    if (this.relojListado !== null) clearTimeout(this.relojListado)
    for (const plazo of this.plazos) clearTimeout(plazo)
  }

  /** Manda una petición y comprueba la forma de la respuesta. Nunca lanza: un fallo vuelve dicho en llano. */
  private pedir(p: SinId<Peticion>, plazo = PLAZO_MS.corto): Promise<Contestado> {
    const id = `p${++this.contador}`
    const mal = (codigo: string, titulo: string, texto: string): Contestado => ({ ok: false, aviso: { codigo, titulo, texto } })
    return new Promise((listo) => {
      const tope = setTimeout(() => listo(mal('sin_respuesta', t('agentes.noContesta'), t('agentes.lleva', { s: Math.round(plazo / 1000) }))), plazo)
      this.plazos.add(tope)
      const acabar = (r: Contestado) => {
        clearTimeout(tope)
        this.plazos.delete(tope)
        listo(r)
      }
      let promesa: Promise<unknown>
      try {
        promesa = Promise.resolve(this.puente.pedir({ ...p, id } as Peticion))
      } catch (e) {
        promesa = Promise.reject(e)
      }
      promesa.then((x) => {
        const r = x as { id?: unknown; ok?: unknown; dato?: unknown; error?: { codigo?: unknown; texto?: unknown } } | null
        if (r === null || typeof r !== 'object' || (r.id !== id && r.id !== null) || typeof r.ok !== 'boolean') acabar(mal('no_se_entiende', t('agentes.noSeEntiende'), t('agentes.noSeSabeSi')))
        else if (r.ok) acabar({ ok: true, dato: r.dato })
        else {
          const codigo = typeof r.error?.codigo === 'string' ? r.error.codigo : 'interno'
          acabar(mal(codigo, t(Object.hasOwn(TITULOS, codigo) ? TITULOS[codigo as CodigoError] : TITULOS.interno), typeof r.error?.texto === 'string' ? r.error.texto : t('agentes.sinPorque')))
        }
      }, () => acabar(mal('sin_respuesta', t('agentes.noContesta'), t('agentes.noLlego'))))
    })
  }

  // ---------------------------------------------------------------- eventos

  private alEvento(x: unknown): void {
    const e = leerEvento(x)
    if (!e || this.parado) return
    this.reloj++
    if (e.tipo === 'cuenta.limite') this.ponerUso(e.cuenta, { utilizacion: e.utilizacion, seReinicia: e.se_reinicia, ventana: e.ventana })
    const s = this.sesiones.get(e.sesion)
    if (!s) {
      if (this.ajenas.has(e.sesion)) return
      const l = this.sueltos.get(e.sesion) ?? { eventos: [], desde: this.reloj }
      if (l.eventos.length < MAX_SUELTOS) l.eventos.push(e)
      this.sueltos.set(e.sesion, l)
      if (!this.e.enviando) this.refrescar()
      return
    }
    this.enVivo(s, e)
  }

  private enVivo(s: Sesion, e: Evento): void {
    // Un evento repetido o atrasado no cambia con quién se habla ni cómo está.
    const nuevo = e.n >= s.orden.siguiente
    if (nuevo) s.agente = e.agente
    if (e.tipo === 'permiso.pedido') this.anadirPendiente(s, { peticion: e.peticion, herramienta: e.herramienta, entrada: e.entrada, recortada: e.recortada, preguntas: null })
    else if (e.tipo === 'pregunta.pedida') this.anadirPendiente(s, { peticion: e.peticion, herramienta: 'AskUserQuestion', entrada: '', recortada: false, preguntas: e.preguntas })
    else if (e.tipo === 'permiso.retirado') this.retirar(e.peticion)
    else if (e.tipo === 'agente.estado' && nuevo) {
      s.estado = e.estado
      s.motivo = e.motivo
      s.vistoEstado = this.reloj
      // Parado no se sabe aún si su programa ha salido: lo dice el listado que se pide abajo.
      if (trabaja(e.estado)) s.enMarcha = true
      if (esFinal(e.estado)) for (const p of [...s.pendientes]) this.retirar(p.peticion)
      else s.deAhora = true
      // Pide permiso y aquí no se sabe de ninguno: se ha perdido su evento, y el listado lo da.
      if (!trabaja(e.estado) || (e.estado === 'espera_permiso' && s.pendientes.length === 0)) this.refrescar()
    } else if (e.tipo === 'agente.fin_respuesta' || (e.tipo === 'agente.error' && (e.codigo === 'gasto' || e.codigo === 'tope'))) this.refrescar()
    this.aplicar(s, s.orden.meter(e))
    if (s.orden.hueco) void this.pedirHistorial(s)
    this.sucia(s)
  }

  private aplicar(s: Sesion, eventos: Evento[]): void {
    for (const e of eventos) s.c.aplicar(e)
  }

  private anadirPendiente(s: Sesion, p: Pick<PendienteVista, 'peticion' | 'herramienta' | 'entrada' | 'recortada' | 'preguntas'>): void {
    if (this.retiradas.has(p.peticion) || s.pendientes.some((x) => x.peticion === p.peticion)) return
    s.pendientes.push({ ...p, contestando: false, error: null, visto: this.reloj })
  }

  private retirar(peticion: string): void {
    this.retiradas.add(peticion)
    for (const s of this.sesiones.values()) {
      if (!s.pendientes.some((p) => p.peticion === peticion)) continue
      s.pendientes = trasResponder(this.retiradas, s.pendientes)
      this.sucia(s)
    }
  }

  // ---------------------------------------------------------------- historial

  private async pedirHistorial(s: Sesion): Promise<void> {
    if (s.pidiendo) return
    s.pidiendo = true
    if (s.historial !== 'bien') s.historial = 'cargando'
    s.errorHistorial = null
    this.sucia(s)
    let fallos = 0
    let mirado = false
    while (!this.parado) {
      const desde = s.orden.siguiente
      const r = await this.pedir({ tipo: 'sesion.historial', sesion: s.sesion, desde })
      const h = r.ok ? leerHistorial(r.dato) : null
      if (!h) {
        fallos++
        if (fallos < 3 && !(!r.ok && r.aviso.codigo === 'no_existe')) {
          await espera(400 * 2 ** fallos)
          continue
        }
        s.errorHistorial = r.ok ? t('agentes.noSeEntiende') : r.aviso.texto
        s.historial = 'error'
        // Sin historial, lo que llega en vivo se enseña igual, diciendo lo que falta.
        this.saltar(s, t('agentes.historialNoLeido'))
        break
      }
      for (const x of h.eventos) {
        const e = leerEvento(x)
        if (e && e.sesion === s.sesion) this.aplicar(s, s.orden.meter(e))
      }
      this.sucia(s)
      if (h.mas && s.orden.siguiente > desde) continue
      if (s.orden.hueco && !mirado) {
        // Puede estar llegando: se mira una vez más antes de darlo por perdido.
        mirado = true
        await espera(300)
        if (s.orden.hueco) continue
      }
      this.saltar(s, t('agentes.noGuardados'))
      if (h.mas && s.orden.siguiente > desde) {
        mirado = false
        continue
      }
      s.historial = 'bien'
      break
    }
    s.pidiendo = false
    // El estado, del último evento en vivo o del listado; si no se sabe por ninguno, el del historial.
    // (Uno en marcha no: si lo estuviera, lo diría el listado.)
    if (s.estado === null && esFinal(s.c.estado)) s.estado = s.c.estado
    for (const p of s.pendientes) if (p.preguntas?.length === 0) p.preguntas = s.c.preguntas.get(p.peticion) ?? []
    this.sucia(s)
  }

  private saltar(s: Sesion, porque: string): void {
    while (s.orden.hueco) {
      const { faltan, eventos } = s.orden.saltarHueco()
      s.c.nota(t('agentes.faltan', { n: faltan, porque }), eventos[0]?.t ?? Date.now())
      this.aplicar(s, eventos)
    }
  }

  // ---------------------------------------------------------------- la lista de agentes

  /** Pide el listado en un momento (junta varias causas seguidas en una sola petición). */
  private refrescar(ms = 120): void {
    if (this.relojListado !== null || this.parado) return
    this.relojListado = setTimeout(() => {
      this.relojListado = null
      void this.listar()
    }, ms)
  }

  private listar(): Promise<void> {
    if (this.listando) {
      this.otroListado = true
      return this.listando
    }
    this.listando = this.listarUna().finally(() => {
      this.listando = null
      if (this.otroListado) {
        this.otroListado = false
        this.refrescar()
      }
    })
    return this.listando
  }

  private async listarUna(): Promise<void> {
    const alPedir = this.reloj
    const r = await this.pedir({ tipo: 'agentes.listar' })
    const l = r.ok ? leerListado(r.dato) : null
    if (!l) {
      this.fallosListado++
      this.poner({ conexion: 'error', problema: r.ok ? t('agentes.noSeEntiendeLista') : r.aviso.texto })
      this.refrescar(Math.min(30_000, 2000 * 2 ** (this.fallosListado - 1)))
      return
    }
    this.fallosListado = 0
    const vivos = new Map(l.vivos.map((v) => [v.sesion, v]))
    for (const g of l.sesiones) this.ponerGuardada(g, vivos.has(g.sesion), alPedir)
    for (const v of l.vivos) this.ponerViva(v, alPedir)
    for (const [sesion, x] of this.sueltos) {
      if (this.e.enviando) break
      // Pedido después de su primer evento y no está: es de otro proyecto. Si no, se vuelve a preguntar.
      if (x.desde <= alPedir) {
        this.ajenas.add(sesion)
        this.sueltos.delete(sesion)
      } else this.refrescar()
    }
    let elegida = this.e.elegida
    if (elegida !== null && !this.sesiones.has(elegida)) elegida = null
    // Al abrir la ventana con un agente en marcha se sigue con él: escribir no lanza otro sin querer.
    if (!this.decidida && elegida === null) elegida = [...this.sesiones.values()].filter((s) => vivos.has(s.sesion)).sort((a, b) => b.creada - a.creada)[0]?.sesion ?? null
    this.decidida = true
    this.poner({ conexion: 'lista', problema: null, elegida })
    if (elegida !== null) this.leerSiHaceFalta(elegida)
  }

  private nueva(sesion: string, creada: number): Sesion {
    const s: Sesion = {
      sesion, agente: null, nombre: t('agentes.nombre'), cuenta: null, modelo: null, creada, gasto: null, deAhora: false, estado: null, motivo: null, enMarcha: false, vistoEstado: 0,
      orden: new OrdenDeEventos(), c: new Conversacion(), pendientes: [], historial: 'sin_pedir', errorHistorial: null, pidiendo: false, accion: null, aviso: null, vista: null,
    }
    this.sesiones.set(sesion, s)
    return s
  }

  /** Lo que llegó antes de saber de quién era. */
  private soltar(s: Sesion): void {
    const l = this.sueltos.get(s.sesion)
    if (!l) return
    this.sueltos.delete(s.sesion)
    for (const e of l.eventos) this.enVivo(s, e)
  }

  private ponerGuardada(g: SesionListada, viva: boolean, alPedir: number): void {
    const s = this.sesiones.get(g.sesion) ?? this.nueva(g.sesion, g.creada ?? 0)
    if (g.perfil) s.nombre = g.perfil
    s.cuenta = g.cuenta || s.cuenta
    if (g.creada !== null) s.creada = g.creada
    s.gasto = g.gasto
    if (!viva && s.vistoEstado <= alPedir) {
      // Ya no vive. Si la guardó con un estado de agente en marcha, no se sabe cómo acabó.
      s.estado = esFinal(g.estado) ? g.estado : esFinal(s.estado) ? s.estado : null
      s.agente = null
      for (const p of s.pendientes.filter((p) => p.visto <= alPedir)) this.retirar(p.peticion)
    }
    this.soltar(s)
    this.sucia(s)
  }

  private ponerViva(v: VivoListado, alPedir: number): void {
    const s = this.sesiones.get(v.sesion) ?? this.nueva(v.sesion, Date.now())
    s.deAhora = true
    if (v.perfil) s.nombre = v.perfil
    s.cuenta = v.cuenta || s.cuenta
    s.modelo = v.modelo ?? s.modelo
    if (s.vistoEstado <= alPedir) {
      s.agente = v.agente
      s.estado = v.estado
      s.enMarcha = v.proceso
    }
    const dichos = new Set(v.pendientes.map((p) => p.peticion))
    for (const p of v.pendientes) {
      this.anadirPendiente(s, { peticion: p.peticion, herramienta: p.herramienta, entrada: p.entrada, recortada: p.recortada, preguntas: p.pregunta ? (s.c.preguntas.get(p.peticion) ?? preguntasDeEntrada(p.entrada) ?? []) : null })
    }
    for (const p of s.pendientes.filter((p) => p.visto <= alPedir && !dichos.has(p.peticion))) this.retirar(p.peticion)
    this.soltar(s)
    if (s.historial === 'sin_pedir') void this.pedirHistorial(s)
    this.sucia(s)
  }

  // ---------------------------------------------------------------- cuentas

  private async leerCuentas(intento = 1): Promise<void> {
    const r = await this.pedir({ tipo: 'cuentas.listar' })
    const l = r.ok ? leerCuentas(r.dato) : null
    if (!l) {
      this.poner({ cuentasLeidas: false, problemaCuentas: r.ok ? t('agentes.noSeEntiende') : r.aviso.texto })
      await espera(Math.min(30_000, 1000 * 2 ** intento))
      if (!this.parado) void this.leerCuentas(intento + 1)
      return
    }
    const elegida = l.some((c) => c.id === this.e.cuentaElegida) ? this.e.cuentaElegida : ((l.find((c) => !c.noSirve) ?? l[0])?.id ?? null)
    this.poner({ cuentasLeidas: true, problemaCuentas: null, cuentaElegida: elegida, cuentas: l.map((c) => ({ ...c, uso: null, sesion: null, plan: null, problema: null, sinPrecio: null, contextoSupuesto: null })) })
    for (const c of l) {
      void this.pedir({ tipo: 'cuenta.uso', cuenta: c.id }).then((u) => {
        const uso = u.ok ? leerUso(u.dato) : null
        if (uso && !this.e.cuentas.find((x) => x.id === c.id)?.uso) this.ponerUso(c.id, uso)
      })
      void this.comprobarCuenta(c.id)
    }
  }

  /** Si la cuenta tiene la sesión iniciada (lo mira el programa instalado, sin gastar): se dice antes de escribir. */
  private async comprobarCuenta(id: string): Promise<void> {
    const r = await this.pedir({ tipo: 'cuenta.estado', cuenta: id })
    const d = (r.ok && r.dato !== null && typeof r.dato === 'object' ? r.dato : {}) as { sesion?: unknown; plan?: unknown; como_iniciar?: unknown; falta?: { texto?: unknown } | null; gasto?: { de?: unknown } | null; contexto?: { texto?: unknown } | null }
    const falta = typeof d.falta?.texto === 'string' ? d.falta.texto : null
    const sesion = typeof d.sesion === 'boolean' ? d.sesion : null
    const problema = !r.ok ? (r.aviso.codigo === 'sin_claude' || r.aviso.codigo === 'sin_motor' ? r.aviso.texto : `${r.aviso.titulo} ${r.aviso.texto}`) : sesion === false ? t('agentes.sinSesion', { como: typeof d.como_iniciar === 'string' ? d.como_iniciar : '' }).trim() : falta
    // De dónde sale el gasto (motor de TALOS, MOTOR.md §1): sin precio no hay tope de gasto y la caja lo dice.
    const de = d.gasto?.de
    const sinPrecio = de === 'desconocido' ? true : de === 'precio_de_la_lista' || de === 'proveedor' ? false : null
    const antes = this.e.cuentas.find((c) => c.id === id)?.problema ?? null
    const contextoSupuesto = typeof d.contexto?.texto === 'string' ? d.contexto.texto : null
    this.ponerCuenta(id, { sesion, plan: typeof d.plan === 'string' ? d.plan : null, problema, sinPrecio, contextoSupuesto })
    // Lo que dijo el último envío deja de decirse cuando lo que falta pasa a ser otra cosa, o nada. Si no ha cambiado, se queda.
    const v = this.e.avisoEnvio
    if (v && problema !== antes && DEL_EQUIPO.has(v.codigo) && this.e.cuentaElegida === id && !problema?.includes(v.texto)) this.quitarAviso()
  }

  private ponerCuenta(id: string, cambios: Partial<CuentaVista>): void {
    this.poner({ cuentas: this.e.cuentas.map((c) => (c.id === id ? { ...c, ...cambios } : c)) })
  }

  private ponerUso(id: string, uso: Uso): void {
    // Un aviso sin cifra no borra la que ya se sabe.
    if (uso.utilizacion === null && this.e.cuentas.find((c) => c.id === id)?.uso?.utilizacion != null) return
    this.ponerCuenta(id, { uso })
  }

  /** Otra vez la lista de cuentas (se añadió o se borró una); `nueva`, si está, pasa a ser la elegida. */
  async releerCuentas(nueva: string | null = null): Promise<void> {
    await this.leerCuentas()
    if (nueva !== null) this.elegirCuenta(nueva)
  }

  elegirCuenta(id: string): void {
    if (!this.e.cuentas.some((c) => c.id === id)) return
    this.poner({ cuentaElegida: id })
    this.guardar()
    this.avisarYa()
  }

  // ---------------------------------------------------------------- lo que pide la persona

  /** A quién se le escribe y qué conversación se lee (null: un agente nuevo). */
  elegir(sesion: string | null): void {
    if (sesion !== null && !this.sesiones.has(sesion)) return
    this.decidida = true
    this.poner({ elegida: sesion, avisoEnvio: null, encargo: false })
    this.guardar()
    if (sesion === null) void this.leerCatalogo()
    if (sesion !== null) this.leerSiHaceFalta(sesion)
    this.avisarYa()
  }

  /** Lo que se escriba ahora es un encargo nuevo: lo lleva un agente nuevo y el proyecto se prepara al lanzarlo. */
  nuevoEncargo(): void {
    this.elegir(null)
    this.poner({ encargo: true })
    this.guardar()
    this.avisarYa()
  }

  elegirHook(id: string, si: boolean): void {
    if (!this.e.hooks.some((h) => h.id === id)) return
    if (si) this.hooksElegidos.add(id)
    else this.hooksElegidos.delete(id)
    this.poner({ hooks: this.e.hooks.map((h) => (h.id === id ? { ...h, elegido: si } : h)) })
    this.avisarYa()
  }

  private leerSiHaceFalta(sesion: string): void {
    const s = this.sesiones.get(sesion)
    if (s?.historial === 'sin_pedir') void this.pedirHistorial(s)
    else if (s?.historial === 'error') void this.releerHistorial(sesion)
  }

  /** Vuelve a leerlo desde el principio (con lo que faltó ya saltado, seguir desde donde iba no lo traería). */
  async releerHistorial(sesion: string): Promise<void> {
    const s = this.sesiones.get(sesion)
    if (!s || s.pidiendo) return
    s.pidiendo = true
    const r = await this.pedir({ tipo: 'sesion.historial', sesion, desde: 1 })
    s.pidiendo = false
    if (r.ok) {
      s.orden = new OrdenDeEventos()
      s.c = new Conversacion()
      await this.pedirHistorial(s)
    } else {
      s.errorHistorial = r.aviso.texto
      this.sucia(s)
    }
  }

  ponerTope(cual: keyof TopesEscritos, escrito: string): void {
    this.poner({ topes: { ...this.e.topes, [cual]: escrito } })
    this.avisarYa()
  }

  quitarAviso(): void {
    this.poner({ avisoEnvio: null })
    this.avisarYa()
  }

  quitarAvisoNotas(): void {
    this.poner({ avisoNotas: null })
    this.avisarYa()
  }

  /** Las notas, en un mensaje al que se esté escribiendo (o a uno nuevo). Lo que hay en la caja, con sus fotos, no se toca. */
  enviarNotas(texto: string): Promise<boolean> {
    return this.mandar(texto, [], true)
  }

  /**
   * Envía lo escrito, con sus fotos: al agente elegido o, sin ninguno, lanza uno de función «diseñar». Devuelve si salió bien;
   * si no, el texto, las fotos y sus comentarios se quedan donde estaban y `avisoEnvio` dice por qué. Con un envío en vuelo
   * no hace nada.
   */
  async enviar(texto: string): Promise<boolean> {
    if (this.fotos.estado.preparando > 0) return false
    const { ids, fotos } = this.fotos.paraMandar()
    const bien = await this.mandar(texto, fotos)
    if (!bien) return false
    this.borradorGuardado = ''
    this.guardar()
    this.fotos.quitar(ids)
    return true
  }

  private async mandar(texto: string, fotos: Foto[], sonNotas = false): Promise<boolean> {
    if (this.e.enviando || (texto.trim() === '' && fotos.length === 0)) return false
    this.sonNotas = sonNotas
    const aviso = (x: Aviso | null) => (sonNotas ? { avisoNotas: x } : { avisoEnvio: x })
    this.poner({ enviando: true, ...aviso(null) })
    this.guardar()
    this.avisarYa()
    const no = (codigo: string, titulo: string, texto: string): boolean => {
      this.poner({ enviando: false, ...aviso({ codigo, titulo, texto }) })
      this.guardar()
      this.avisarYa()
      return false
    }
    if (this.e.conexion !== 'lista') {
      // Sin saber qué agentes hay no se manda nada: podría lanzar otro teniendo uno en marcha.
      const antes = this.e.elegida
      await this.listar()
      if ((this.e as EstadoAgentes).conexion !== 'lista') return no('sin_lista', t('agentes.sinLista'), t('agentes.sinLista.texto'))
      if (this.e.elegida !== antes) return no('otro_destino', t('agentes.otroDestino'), t('agentes.otroDestino.texto'))
    }
    const s = this.e.elegida === null ? null : this.sesiones.get(this.e.elegida)
    if (s && (s.agente === null || esFinal(s.estado))) return no('no_existe', t('agentes.yaNoEsta', { nombre: s.nombre }), t('agentes.yaNoEsta.texto'))
    const cuenta = this.e.cuentaElegida
    const { problemaCuentas } = this.e
    // Con `cuentas.json` roto no se sabe si hay cuentas: «añade una» llevaría a apartarlo y perder de vista las de antes (K8-3).
    if (!s && cuenta === null && problemaCuentas !== null) return no('sin_sesion', t('agentes.cuentasNoSe'), problemaCuentas)
    if (!s && cuenta === null) return no('sin_sesion', t('agentes.sinCuenta'), sinCuentas())
    const enMarcha = [...this.sesiones.values()].map((x) => this.vistaDe(x)).filter((v) => v.enMarcha)
    if (!s && enMarcha.length >= A_LA_VEZ) {
      this.refrescar()
      return no('tope', t('agentes.noCabe'), textoDeLleno(enMarcha.map((v) => v.nombre)))
    }
    const leidos = leerTopes(this.e.topes)
    if (!s && 'malo' in leidos) return no('tope_malo', t('agentes.topeMalo'), leidos.texto)
    const conFotos = fotos.length > 0 ? { fotos } : {}
    const r = s || 'malo' in leidos ? await this.pedir({ tipo: 'agente.mensaje', agente: s!.agente!, texto, ...conFotos }, PLAZO_MS.largo) : await this.lanzar(texto, conFotos, cuenta!, leidos.topes)
    this.poner({ enviando: false, ...aviso(r.ok ? null : r.aviso) })
    this.guardar()
    this.avisarYa()
    if (this.sueltos.size > 0) this.refrescar()
    return r.ok
  }

  private async lanzar(encargo: string, conFotos: { fotos?: Foto[] }, cuenta: string, topes: { gasto_usd: number; vueltas: number }): Promise<Contestado> {
    const nombre = nombreLibre(t('agentes.disenador'), [...this.sesiones.values()].map((s) => s.nombre))
    if (this.e.habilidad === null) await this.leerCatalogo()
    const hooks = this.e.hooks.filter((h) => h.elegido).map((h) => h.id)
    const r = await this.pedir({ tipo: 'agente.lanzar', cuenta, perfil: perfilDeDiseno(nombre, this.habilidadId, hooks), encargo, ...conFotos, topes, ...(this.e.encargo ? { preparar: true } : {}) }, PLAZO_MS.largo)
    // Que haya arrancado, o que falte la sesión o el programa, cambia lo que se decía de la cuenta.
    if (r.ok || r.aviso.codigo === 'sin_sesion' || r.aviso.codigo === 'sin_claude' || r.aviso.codigo === 'sin_motor') void this.comprobarCuenta(cuenta)
    if (!r.ok) {
      // Puede ser un hook que ha cambiado desde que se leyó la lista.
      if (r.aviso.codigo === 'no_existe') void this.leerCatalogo()
      return r
    }
    const d = (r.dato !== null && typeof r.dato === 'object' ? r.dato : {}) as { agente?: unknown; sesion?: unknown }
    if (typeof d.agente !== 'string' || typeof d.sesion !== 'string') {
      this.refrescar()
      return { ok: false, aviso: { codigo: 'no_se_entiende', titulo: t('agentes.noSeEntiende'), texto: t('agentes.quizaLanzado') } }
    }
    this.topes.set(d.sesion, topes)
    this.memoriaTopes.guardar(JSON.stringify({ ...topes, hooks: [...this.hooksElegidos] }))
    const s = this.sesiones.get(d.sesion) ?? this.nueva(d.sesion, Date.now())
    s.nombre = nombre
    s.cuenta = cuenta
    s.agente = d.agente
    s.deAhora = true
    s.estado ??= 'arrancando'
    s.enMarcha = true
    s.historial = 'bien'
    this.poner({ elegida: d.sesion, encargo: false })
    this.guardar()
    this.soltar(s)
    if (this.ajenas.delete(d.sesion)) void this.pedirHistorial(s)
    this.refrescar()
    this.sucia(s)
    return r
  }

  /** Una foto de lo ya mandado: ella, o por qué no se puede enseñar. De una en una: cada lectura es un proceso aparte. */
  leerFoto(sesion: string, n: number, foto: number): Promise<FotoDelHistorial | { error: string }> {
    const una = this.leyendoFotos.then(async () => {
      const r = await this.pedir({ tipo: 'foto.leer', sesion, n, foto })
      return r.ok ? (leerFotoDelHistorial(r.dato) ?? { error: t('agentes.noSeEntiende') }) : { error: r.aviso.texto }
    })
    this.leyendoFotos = una
    return una
  }

  private async accion(sesion: string, accion: NonNullable<AgenteVista['accion']>, p: (s: Sesion) => SinId<Peticion> | null): Promise<void> {
    const s = this.sesiones.get(sesion)
    if (!s || s.accion !== null) return
    const peticion = p(s)
    if (!peticion) return
    s.accion = accion
    s.aviso = null
    this.sucia(s)
    this.avisarYa()
    const r = await this.pedir(peticion)
    s.accion = null
    if (!r.ok) s.aviso = r.aviso
    else if (accion === 'retomando') {
      const a = (r.dato as { agente?: unknown } | null)?.agente
      if (typeof a === 'string') {
        s.agente = a
        s.deAhora = true
        s.enMarcha = true
        if (esFinal(s.estado) || s.estado === null) s.estado = 'espera_mensaje'
        s.vistoEstado = ++this.reloj
      }
    }
    this.refrescar()
    this.sucia(s)
    this.avisarYa()
  }

  pararAgente(sesion: string): Promise<void> {
    return this.accion(sesion, 'parando', (s) => (s.agente === null ? null : { tipo: 'agente.parar', agente: s.agente }))
  }

  cerrarAgente(sesion: string): Promise<void> {
    return this.accion(sesion, 'cerrando', (s) => (s.agente === null ? null : { tipo: 'agente.cerrar', agente: s.agente }))
  }

  async retomarAgente(sesion: string): Promise<void> {
    await this.accion(sesion, 'retomando', (s) => {
      const cuenta = s.cuenta ?? this.e.cuentaElegida
      return cuenta === null ? null : { tipo: 'agente.retomar', sesion: s.sesion, cuenta }
    })
    const s = this.sesiones.get(sesion)
    if (s && s.aviso === null && s.agente !== null) this.elegir(sesion)
  }

  private async contestar(peticion: string, p: SinId<Peticion>): Promise<void> {
    const s = [...this.sesiones.values()].find((x) => x.pendientes.some((y) => y.peticion === peticion))
    const pendiente = s?.pendientes.find((y) => y.peticion === peticion)
    if (!s || !pendiente || pendiente.contestando) return
    pendiente.contestando = true
    pendiente.error = null
    this.sucia(s)
    this.avisarYa()
    const r = await this.pedir(p)
    if (r.ok) this.retirar(peticion)
    else {
      pendiente.contestando = false
      pendiente.error = `${r.aviso.titulo} ${r.aviso.texto}`
      // Puede que ya no la espere nadie: lo dice el listado.
      this.refrescar()
    }
    this.sucia(s)
    this.avisarYa()
  }

  /** Contesta un permiso. «Recordar» vale para la herramienta entera en esta sesión (§2.3). */
  responderPermiso(peticion: string, decision: 'si' | 'no', o: { motivo?: string; recordar?: boolean } = {}): Promise<void> {
    const motivo = o.motivo?.trim()
    return this.contestar(peticion, {
      tipo: 'permiso.responder', peticion, decision, ...(decision === 'no' && motivo ? { motivo } : {}), ...(decision === 'si' && o.recordar ? { recordar_en_sesion: true } : {}),
    })
  }

  responderPregunta(peticion: string, respuesta: Record<string, string>): Promise<void> {
    return this.contestar(peticion, { tipo: 'pregunta.responder', peticion, respuesta })
  }
}

/** El puente, si la aplicación lo da y tiene forma de puente; si no, null (todo sigue apagado). */
export function puenteDeAgentes(x: unknown): PuenteAgentes | null {
  const p = x as Partial<PuenteAgentes> | null | undefined
  return p && typeof p === 'object' && typeof p.pedir === 'function' && typeof p.alEvento === 'function' ? (p as PuenteAgentes) : null
}
