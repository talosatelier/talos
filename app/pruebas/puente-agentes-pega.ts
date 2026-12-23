// Un lanzador de pega para la página: cumple el contrato `ventana-agentes-v3` (§4 y §5) con la forma de las respuestas
// del lanzador de verdad (leída en la rama `u5a-lanzador`), y puede portarse mal a voluntad. No arranca nada ni sale a
// ningún sitio. `crearPega` no usa nada de fuera de sí misma: se serializa para ponerla dentro de la página
// (pruebas/navegador/puente-agentes.ts) y se usa tal cual con `node --test`.
import type { EstadoAgente, Evento, Peticion, PuenteAgentes, Respuesta } from '../src/api/agentes.ts'

export type Suelto = { tipo: string; [k: string]: unknown }
export interface AgentePega {
  agente: string
  sesion: string
  estado: EstadoAgente
  cuenta: string
  perfil: string
  modelo: string
  coste: number
  creada: number
  vivo: boolean
  /** Tiene su programa en marcha (de serie, igual que `vivo`; parado, no): es lo que cuenta para el tope de dos. */
  proceso?: boolean
  eventos: Evento[]
  /** Los bytes de las fotos mandadas, por su ruta (`foto.leer`). */
  fotos?: Record<string, Uint8Array>
  pendientes: { peticion: string; herramienta: string; pregunta: boolean; entrada: string; recortada?: boolean }[]
}
/** Cómo contesta mal a un tipo de petición: con un error del contrato, nunca, rompiéndose, o con cualquier cosa. */
export type Maldad = { error: { codigo: string; texto: string } } | { nunca: true } | { rompe: true } | { contesta: unknown }

export interface OpcionesPega {
  cuentas?: { id: string; nombre: string; tipo: string }[]
  cuentaEstado?: unknown
  cuentaUso?: unknown
  habilidad?: boolean
  hooks?: { id: string; nombre: string; origen: string; linea: string }[]
  maldades?: Record<string, Maldad>
  /** Hora con la que se fechan los eventos (de serie, la de ahora). */
  ahora?: number
  /** Agentes que ya estaban. */
  semilla?: (Partial<AgentePega> & { sueltos?: Suelto[] })[]
}

export interface Pega {
  puente: PuenteAgentes
  peticiones: Peticion[]
  agentes: AgentePega[]
  maldades: Record<string, Maldad>
  /** Las respuestas de un tipo esperan hasta `soltar(tipo)`. */
  retener(tipo: string): void
  soltar(tipo: string): void
  /** Un evento del agente: con su número, guardado en el historial y entregado. */
  emitir(sesion: string, e: Suelto, o?: { guardar?: boolean; entregar?: boolean }): Evento
  /** Entrega a la página lo que sea, tal cual. */
  entregar(x: unknown): void
  permiso(sesion: string, herramienta: string, entrada: unknown): string
  pregunta(sesion: string, preguntas: { pregunta: string; opciones: string[]; varias: boolean }[]): string
  retirar(peticion: string, motivo: string): void
  estado(sesion: string, estado: EstadoAgente, motivo?: string | null): void
}

export function crearPega(o: OpcionesPega = {}): Pega {
  const oyentes = new Set<(e: Evento) => void>()
  const peticiones: Peticion[] = []
  const agentes: AgentePega[] = []
  const maldades: Record<string, Maldad> = { ...(o.maldades ?? {}) }
  const retenidas = new Map<string, (() => void)[]>()
  let cuenta = 0
  const hex = (n: number, largo: number) => n.toString(16).padStart(largo, '0')
  const uuid = () => `00000000-0000-4000-8000-${hex(++cuenta, 12)}`
  const de = (sesion: string) => agentes.find((a) => a.sesion === sesion)!
  // El tope del lanzador de verdad (`MAX.entradaPermiso`, 256 KiB).
  const TOPE_ENTRADA = 256 * 1024

  const emitir: Pega['emitir'] = (sesion, e, op = {}) => {
    const a = de(sesion)
    const ultimo = (a as { n?: number }).n ?? a.eventos.at(-1)?.n ?? 0
    const ev = { t: o.ahora ?? Date.now(), ...e, agente: a.agente, sesion, n: ultimo + 1 } as unknown as Evento
    ;(a as { n?: number }).n = ev.n
    if (op.guardar !== false) a.eventos.push(ev)
    if (op.entregar !== false) for (const f of oyentes) f(structuredClone(ev))
    return ev
  }
  const estado: Pega['estado'] = (sesion, e, motivo = null) => {
    const a = de(sesion)
    a.estado = e
    if (e === 'terminado' || e === 'parado' || e === 'muerto') a.vivo = false
    if (e === 'trabajando') a.proceso = true
    emitir(sesion, { tipo: 'agente.estado', estado: e, motivo })
  }
  const pedirAlgo = (sesion: string, herramienta: string, entrada: string, recortada: boolean, pregunta: boolean, ev: Suelto) => {
    const a = de(sesion)
    const peticion = uuid()
    a.pendientes.push({ peticion, herramienta, pregunta, entrada, recortada })
    emitir(sesion, { ...ev, peticion })
    if (a.estado !== 'espera_permiso') estado(sesion, 'espera_permiso')
    return peticion
  }
  const permiso: Pega['permiso'] = (sesion, herramienta, entrada) => {
    const entero = typeof entrada === 'string' ? entrada : JSON.stringify(entrada)
    const recortada = entero.length > TOPE_ENTRADA
    const texto = recortada ? `${entero.slice(0, TOPE_ENTRADA)}…` : entero
    return pedirAlgo(sesion, herramienta, texto, recortada, false, { tipo: 'permiso.pedido', herramienta, entrada: texto, recortada })
  }
  const pregunta: Pega['pregunta'] = (sesion, preguntas) => {
    const entrada = JSON.stringify({ questions: preguntas.map((p) => ({ question: p.pregunta, options: p.opciones.map((label) => ({ label })), multiSelect: p.varias })) })
    return pedirAlgo(sesion, 'AskUserQuestion', entrada, false, true, { tipo: 'pregunta.pedida', preguntas })
  }
  const retirar: Pega['retirar'] = (peticion, motivo) => {
    const a = agentes.find((x) => x.pendientes.some((p) => p.peticion === peticion))!
    a.pendientes = a.pendientes.filter((p) => p.peticion !== peticion)
    emitir(a.sesion, { tipo: 'permiso.retirado', peticion, motivo })
    if (a.pendientes.length === 0 && a.estado === 'espera_permiso') estado(a.sesion, 'trabajando')
  }
  const nuevo = (x: Partial<AgentePega>): AgentePega => {
    const a: AgentePega = {
      agente: `ag_${hex(++cuenta, 16)}`, sesion: uuid(), estado: 'trabajando', cuenta: 'suscripcion', perfil: 'Diseñador', modelo: 'opus', coste: 0, creada: (o.ahora ?? Date.now()) + cuenta,
      vivo: true, eventos: [], pendientes: [], ...x,
    }
    agentes.push(a)
    return a
  }
  for (const { sueltos, ...x } of o.semilla ?? []) {
    const a = nuevo(x)
    for (const e of sueltos ?? []) emitir(a.sesion, e, { entregar: false })
  }

  // Los campos que admite cada mensaje (§4): uno de más o de menos, y el de verdad contesta `mensaje_no_valido`.
  const CAMPOS: Record<string, [string[], string[]]> = {
    'agente.lanzar': [['cuenta', 'perfil', 'encargo'], ['fotos', 'modelo', 'esfuerzo', 'topes', 'preparar']], 'agente.mensaje': [['agente', 'texto'], ['fotos']],
    'agente.parar': [['agente'], []], 'agente.cerrar': [['agente'], []], 'agente.retomar': [['sesion', 'cuenta'], []], 'agentes.listar': [[], []],
    'sesion.historial': [['sesion', 'desde'], []], 'foto.leer': [['sesion', 'n', 'foto'], []], 'permiso.responder': [['peticion', 'decision'], ['motivo', 'recordar_en_sesion']], 'pregunta.responder': [['peticion', 'respuesta'], []],
    'cuentas.listar': [[], []], 'cuenta.estado': [['cuenta'], []], 'cuenta.uso': [['cuenta'], []], 'catalogo.listar': [[], []],
  }
  class Fallo extends Error {
    codigo: string
    constructor(codigo: string, texto: string) {
      super(texto)
      this.codigo = codigo
    }
  }
  const vivo = (id: string) => {
    const a = agentes.find((x) => x.agente === id && x.vivo)
    if (!a) throw new Fallo('no_existe', 'No hay ningún agente con ese identificador (si se paró al cerrar, retómalo).')
    return a
  }
  /** Lo que la persona mandó, con cada foto y su comentario, como lo cuenta el lanzador. */
  const dijo = (a: AgentePega, texto: string, fotos: { tipo: string; datos: Uint8Array; comentario?: string }[] = []) => {
    if (texto.trim() === '' && fotos.length === 0) throw new Fallo('mensaje_no_valido', 'el mensaje está vacío')
    if (fotos.length > 8) throw new Fallo('tope', 'Como mucho 8 fotos por mensaje.')
    const de = `fotos/2026-12-20-1433${a.fotos ? `-${Object.keys(a.fotos).length}` : ''}`
    const adjuntas = fotos.map((f, i) => {
      if (!(f.datos instanceof Uint8Array)) throw new Fallo('mensaje_no_valido', 'foto: los datos no son bytes')
      if (f.datos.length > 5 * 1024 * 1024) throw new Fallo('tope', 'Cada foto, como mucho 5 MiB.')
      const ruta = `${de}/foto-${i + 1}.${f.tipo === 'image/png' ? 'png' : f.tipo === 'image/webp' ? 'webp' : 'jpg'}`
      ;(a.fotos ??= {})[ruta] = f.datos
      return { ruta, tipo: f.tipo, comentario: f.comentario ?? '', huella: '0'.repeat(64) }
    })
    emitir(a.sesion, { tipo: 'persona.mensaje', texto, fotos: fotos.length, ...(fotos.length > 0 ? { adjuntas } : {}) })
  }
  const atender = (p: Peticion): unknown => {
    switch (p.tipo) {
      case 'agente.lanzar': {
        const ya = agentes.filter((a) => a.vivo && a.proceso !== false)
        if (ya.length >= 2) throw new Fallo('tope', `Ya hay dos agentes en marcha (${ya.map((a) => `«${a.perfil}»`).join(' y ')}), que es lo más que admite un proyecto.`)
        const perfil = typeof p.perfil === 'string' ? p.perfil : p.perfil.nombre
        const a = nuevo({ cuenta: p.cuenta, perfil, estado: 'arrancando' })
        emitir(a.sesion, { tipo: 'agente.estado', estado: 'arrancando', motivo: null })
        dijo(a, p.encargo, p.fotos)
        estado(a.sesion, 'trabajando')
        return { agente: a.agente, sesion: a.sesion }
      }
      case 'agente.mensaje': {
        const a = vivo(p.agente)
        dijo(a, p.texto, p.fotos)
        if (a.estado !== 'trabajando') estado(a.sesion, 'trabajando')
        return null
      }
      case 'agente.parar': {
        const a = vivo(p.agente)
        for (const x of [...a.pendientes]) retirar(x.peticion, 'El agente ha terminado.')
        a.proceso = false
        estado(a.sesion, 'espera_mensaje', 'Parado: la sesión sigue; escribe para continuar.')
        return null
      }
      case 'agente.cerrar':
        estado(vivo(p.agente).sesion, 'terminado', 'Cerrado.')
        return null
      case 'agente.retomar': {
        const a = agentes.find((x) => x.sesion === p.sesion)
        if (!a) throw new Fallo('no_existe', 'No hay ninguna sesión con ese identificador en este proyecto.')
        a.agente = `ag_${hex(++cuenta, 16)}`
        a.vivo = true
        a.proceso = true
        estado(a.sesion, 'espera_mensaje', 'Retomada: escribe para seguir.')
        return { agente: a.agente, sesion: a.sesion }
      }
      case 'agentes.listar':
        return {
          vivos: agentes.filter((a) => a.vivo).map((a) => ({ agente: a.agente, sesion: a.sesion, estado: a.estado, cuenta: a.cuenta, perfil: a.perfil, modelo: a.modelo, proceso: a.proceso ?? true, pendientes: a.pendientes })),
          sesiones: agentes.map((a) => ({ sesion: a.sesion, estado: a.estado, perfil: a.perfil, cuenta: a.cuenta, creada: a.creada, ultima: a.creada, coste_estimado_usd: a.coste })),
          trabajando: agentes.filter((a) => a.vivo && a.estado === 'trabajando').length,
        }
      case 'sesion.historial': {
        const a = agentes.find((x) => x.sesion === p.sesion)
        if (!a) throw new Fallo('no_existe', 'No hay ninguna sesión con ese identificador en este proyecto.')
        const todos = a.eventos.filter((e) => e.n >= p.desde)
        const eventos = todos.slice(0, 2000)
        return { eventos, siguiente: (eventos.at(-1)?.n ?? p.desde - 1) + 1, mas: todos.length > eventos.length }
      }
      case 'foto.leer': {
        const a = agentes.find((x) => x.sesion === p.sesion)
        const e = a?.eventos.find((x) => x.n === p.n)
        const f = e?.tipo === 'persona.mensaje' ? e.adjuntas?.[p.foto - 1] : undefined
        if (!f) throw new Fallo('no_existe', 'Esa foto no está en el historial de este proyecto.')
        const datos = a!.fotos?.[f.ruta]
        return datos ? { tipo: f.tipo, datos } : { falta: 'no_esta' }
      }
      case 'permiso.responder':
      case 'pregunta.responder': {
        if (!agentes.some((a) => a.pendientes.some((x) => x.peticion === p.peticion))) throw new Fallo('no_existe', 'Esa petición ya no está pendiente.')
        retirar(p.peticion, p.tipo === 'pregunta.responder' ? 'Contestada.' : p.decision === 'no' ? 'Contestado: no.' : p.recordar_en_sesion ? 'Contestado: sí (y recordado en esta sesión para esta herramienta).' : 'Contestado: sí.')
        return null
      }
      case 'cuentas.listar': return o.cuentas ?? [{ id: 'suscripcion', nombre: 'Tu sesión de Claude Code', tipo: 'suscripcion' }]
      case 'cuenta.estado': return o.cuentaEstado ?? { tipo: 'suscripcion', sesion: true, metodo: 'claude.ai', plan: 'max', nivel: null, caduca: null }
      case 'cuenta.uso': return o.cuentaUso ?? { limite: null, gasto_estimado_usd: 0, nota: 'El gasto es una estimación del programa, no la factura.' }
      case 'catalogo.listar':
        return { funciones: ['diseñar'], instrucciones_fijas: [], hooks: o.hooks ?? [], mcp: [], skills: o.habilidad === false ? [] : [{ id: 'talos:talos', nombre: 'talos', origen: 'TALOS', linea: 'Diseñar con recibos.' }] }
      default: throw new Fallo('mensaje_no_valido', 'tipo de mensaje desconocido')
    }
  }

  const puente: PuenteAgentes = {
    async pedir(p) {
      peticiones.push(structuredClone(p))
      const m = maldades[p.tipo]
      const cola = retenidas.get(p.tipo)
      if (cola) await new Promise<void>((r) => cola.push(r))
      else await Promise.resolve()
      if (m && 'nunca' in m) return new Promise<Respuesta>(() => undefined)
      if (m && 'rompe' in m) throw new Error('el puente se ha roto')
      if (m && 'contesta' in m) return m.contesta as Respuesta
      if (m && 'error' in m) return { id: p.id, ok: false, error: m.error as never }
      const campos = CAMPOS[p.tipo]
      const llaves = Object.keys(p).filter((k) => k !== 'id' && k !== 'tipo')
      if (!campos || llaves.some((k) => !campos[0].includes(k) && !campos[1].includes(k)) || campos[0].some((k) => !llaves.includes(k))) {
        return { id: p.id, ok: false, error: { codigo: 'mensaje_no_valido', texto: `campos que no son los de ${p.tipo}: ${llaves.join(', ')}` } }
      }
      try {
        return { id: p.id, ok: true, dato: structuredClone(atender(p)) }
      } catch (e) {
        if (e instanceof Fallo) return { id: p.id, ok: false, error: { codigo: e.codigo as never, texto: e.message } }
        throw e
      }
    },
    alEvento(f) {
      oyentes.add(f)
      return () => oyentes.delete(f)
    },
  }
  return {
    puente, peticiones, agentes, maldades, emitir, permiso, pregunta, retirar, estado,
    entregar: (x) => { for (const f of oyentes) f(x as Evento) },
    retener: (t) => { retenidas.set(t, retenidas.get(t) ?? []) },
    soltar: (t) => {
      const l = retenidas.get(t) ?? []
      retenidas.delete(t)
      for (const f of l) f()
    },
  }
}
