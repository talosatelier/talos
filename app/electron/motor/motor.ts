// El motor de TALOS (`talos-motor/1`, contracts/app/MOTOR.md §3 y §4; D-230): el bucle de un agente con cualquier modelo de
// la lista, sin Claude Code. Habla con el lanzador por stdin/stdout (una línea JSON por mensaje; stderr es registro), con el
// modelo por HTTP (API de mensajes de Anthropic o chat completions), ejecuta sus herramientas encerradas, pide permiso, lleva
// vueltas, gasto y contexto, y guarda la sesión en disco. No enseña nada, no lee `cuentas.json` y no elige carpeta, proveedor
// ni permisos: todo eso llega en `empezar`. La clave llega solo ahí, por stdin; nunca va a su entorno ni al de lo que lanza.
//
// Corre con Node (`node motor.ts`) o con el Electron de la app como Node (`ELECTRON_RUN_AS_NODE=1`, construido a
// `dist/electron/motor.cjs`). Códigos de salida: 0 tras `salir` (o al cerrarse su entrada), 3 si no puede arrancar.

import { randomUUID } from 'node:crypto'
import { existsSync, mkdirSync, realpathSync, statSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, resolve } from 'node:path'
import { entradaFiel, limpiarTexto, MAX } from '../lanzador/flujo.ts'
import { esFirmaDePensarInvalida, llamarAnthropic, origenAnthropic, type DefHerramienta, type LlamadaModelo } from './cliente-anthropic.ts'
import { llamarOpenAI } from './cliente-openai.ts'
import { estimarMensajes, leerImagen, mandaPensamiento, type Imagen, type Llamada, type Mensaje, type Parte, type ResultadoHerramienta } from './conversacion.ts'
import { basesHermanas, limpiarCopias } from './copia.ts'
import { probarConProgramas, type Encierro } from './encierro.ts'
import { CONTEXTO_LLENO, conPrecio, coste, countFigures, estimarTokens, outputThatFits, peorLlamada, salidaMaxima, sumarTokens, tokensCero, usado } from './gasto.ts'
import { DEFINICIONES, hacer, MAX_RESULTADO, problemaDeEntrada, type Entorno } from './herramientas.ts'
import { ErrorProveedor, esperaDeIntento, limitsSaid, LOADING_LIMIT_MS, REINTENTOS, type Respuesta } from './http.ts'
import { looseToolCall, showAfterThinking, type KnownThinking } from './loose-output.ts'
import { ClienteMcp } from './mcp.ts'
import { decidir, dentroDe, noSeRecuerda, PREFIJO_TALOS, rutaReal, type Raices } from './permisos.ts'
import { leerEntrada, PROTOCOLO, type ComoAcabo, type CosteDe, type Empezar, type EstadoMotor, type FotoMensaje, type Salida, type Tokens } from './protocolo.ts'
import { FORMATO_SESION, leerSesion, Sesion, type Linea } from './sesion.ts'
import { esIdioma, idioma, miles, ponerIdioma, t as tr } from '../../src/idioma/idioma.ts'

const emitir = (s: Salida) => process.stdout.write(`${JSON.stringify(s)}\n`)
const registrar = (t: string) => process.stderr.write(`${t}\n`)
const llano = (t: string, max: number) => limpiarTexto(t, max).texto
/** Refusals of one call that are answered by asking for a shorter answer: a limit of the answer, the window and a count that was missing are three. After them it is a failure. */
const REFUSALS = 4

/**
 * Lo que el motor ha escrito y el lanzador no ha leído todavía. Pasado esto, no se llama al modelo hasta que lo lea: si la
 * aplicación está congelada nadie ve lo que gasta (hace lo del latido del relevo con Claude Code). Escribir en la tubería no
 * para al motor: Node lo guarda en memoria (medido: 19 MB en 2 s sin que nadie leyera).
 */
export const MAX_SIN_LEER = 1024 * 1024

/** Espera a que el lanzador lea lo pendiente (o a que se pare). */
function esperarAlLanzador(senal: AbortSignal): Promise<void> {
  if (process.stdout.writableLength <= MAX_SIN_LEER) return Promise.resolve()
  registrar(`the launcher is not reading (${process.stdout.writableLength} bytes unread): the model is not called until it reads`)
  return new Promise((ok) => {
    const listo = () => {
      process.stdout.off('drain', listo)
      senal.removeEventListener('abort', listo)
      ok()
    }
    process.stdout.on('drain', listo)
    senal.addEventListener('abort', listo, { once: true })
  })
}

/** Waits `ms`, or until it is stopped. */
function pausa(ms: number, senal: AbortSignal): Promise<void> {
  if (senal.aborted) return Promise.resolve()
  return new Promise((ok) => {
    const listo = () => {
      clearTimeout(t)
      senal.removeEventListener('abort', listo)
      ok()
    }
    const t = setTimeout(listo, ms)
    senal.addEventListener('abort', listo, { once: true })
  })
}

class TopeAlcanzado extends Error {
  readonly como: ComoAcabo
  constructor(como: ComoAcabo, texto: string) {
    super(texto)
    this.como = como
  }
}

/** No se ha podido guardar una línea de la sesión: el agente para (seguir dejaría la conversación en disco con un hueco). */
class SinGuardar extends Error {}

interface Pendiente {
  resolver: (r: { decision: 'si' | 'no'; motivo: string | null; recordar: boolean } | null) => void
  recortada: boolean
}

class Motor {
  private cfg: Empezar | null = null
  private raices: Raices = { proyecto: '', estado: null }
  private encierro: Encierro | null = null
  /** Carpetas de programas que `bwrap` no ha dejado montar (D-278): el agente lo sabe por sus instrucciones. */
  private sinProgramas: string[] = []
  private mcp: ClienteMcp | null = null
  private sesion: Sesion | null = null
  private historial: Mensaje[] = []
  private herramientas: DefHerramienta[] = []
  private sistema = ''
  private estado: EstadoMotor = 'arrancando'
  private terminado: { codigo: string; texto: string } | null = null
  private parador: AbortController | null = null
  private trabajo: Promise<void> | null = null
  private readonly recordadas = new Set<string>()
  private readonly pendientes = new Map<string, Pendiente>()
  private cola: { texto: string; fotos: FotoMensaje[] }[] = []
  private gastado = 0
  private vueltas = 0
  /** Tokens que ocupaba la conversación en la última llamada (lo que devolvió el proveedor), y hasta qué mensaje cubre. */
  private ultimoUsado = 0
  private cubreHasta = 0
  /** El razonamiento firmado de los mensajes anteriores a esta posición ya no vuelve al modelo (tras un 400 de firma: D-280). */
  private pensarDesde = 0
  /** How this server gives the thinking, once it is known: apart, or inside the text (and from then on not shown live). */
  private thinking: KnownThinking | null = null
  /** Answers in a row with the thinking inside the text, and whether it has been said. */
  private looseInARow = 0
  private looseSaid = false
  /** This server has refused the thinking blocks TALOS makes, which carry no signature: they are not sent again. */
  private withoutLoose = false
  /** The window that is counted on: the one `empezar` brings, or a smaller one if the server says so when it refuses a request. */
  private window = 0
  /** The longest answer this server takes, once it has said it. */
  private answerLimit = Infinity
  /** What the conversation took when it started: the instructions of TALOS, its tools and the first message. */
  private start = 0
  private empezando = false
  /** El arranque en curso (`empezar`): «salir» lo espera para no dejar a medias un `talos-mcp` recién lanzado. */
  private arranque: Promise<void> | null = null
  /** Llegó «parar» mientras arrancaba: lo que esperaba se tiró. */
  private paradoAlArrancar = false
  private saliendo = false

  private cambiarEstado(e: EstadoMotor, motivo: string | null = null): void {
    if (this.estado === e && motivo === null) return
    this.estado = e
    emitir({ tipo: 'estado', estado: e, motivo })
  }

  // ------------------------------------------------------------------------------------------------------------ entrada

  atender(linea: string): void {
    const r = leerEntrada(linea)
    if (!r.ok) {
      emitir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: tr('resto.motor.mensajeMalo', { error: r.error }) })
      return
    }
    const m = r.m
    if (m.tipo === 'salir') {
      void this.salir(0)
      return
    }
    if (m.tipo === 'empezar') {
      if (this.cfg || this.empezando) {
        emitir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: tr('resto.motor.yaEmpezo') })
        return
      }
      this.empezando = true
      this.arranque = this.empezar(m).catch((e) => this.morir(tr('motor.noArranca', { error: (e as Error).message })))
      return
    }
    if (!this.cfg) {
      // Lo que llega mientras arranca espera a que acabe de arrancar (el encargo suele venir justo detrás de «empezar»); «parar»
      // tira lo que esperaba, para que no se haga al acabar de arrancar.
      if (this.empezando && m.tipo === 'mensaje') this.cola.push({ texto: m.texto, fotos: m.fotos })
      else if (this.empezando && m.tipo === 'parar') {
        this.cola = []
        this.paradoAlArrancar = true
      } else emitir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: tr('resto.motor.primeroEmpezar') })
      return
    }
    switch (m.tipo) {
      case 'mensaje': {
        if (this.terminado) {
          emitir({ tipo: 'error', codigo: this.terminado.codigo, texto: this.terminado.texto })
          return
        }
        this.cola.push({ texto: m.texto, fotos: m.fotos })
        if (!this.trabajo) this.responder()
        return
      }
      case 'permiso': {
        const p = this.pendientes.get(m.peticion)
        if (!p) {
          emitir({ tipo: 'error', codigo: 'no_existe', texto: tr('resto.motor.sinPeticion') })
          return
        }
        if (p.recortada && m.decision === 'si') {
          emitir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: tr('resto.motor.peticionCortada') })
          return
        }
        this.pendientes.delete(m.peticion)
        p.resolver({ decision: m.decision, motivo: m.motivo, recordar: m.recordar })
        return
      }
      case 'parar':
        this.parador?.abort()
        return
    }
  }

  // ------------------------------------------------------------------------------------------------------------ arranque

  private async empezar(c: Empezar): Promise<void> {
    let proyecto: string
    try {
      proyecto = realpathSync(c.proyecto)
      if (!statSync(proyecto).isDirectory()) throw new Error('not a folder')
    } catch {
      this.morir(tr('motor.sinProyecto'), 'proyecto')
      return
    }
    const estado = c.estado === null ? null : rutaReal(c.estado, '/')
    this.raices = { proyecto, estado }
    // Las carpetas de programas ya están comprobadas (`leerEntrada`); van por su ruta real, como el proyecto.
    const real = (r: string) => rutaReal(r, '/') ?? r
    const programas = { montar: c.encierro.programas.montar.map(real), path: c.encierro.programas.path.map(real) }
    const probado = await probarConProgramas({ programa: c.encierro.programa, proyecto, estado, programas })
    // «salir» antes de `inicio`: no se acaba de arrancar ni se empieza nada (H2, D-272).
    if (this.saliendo) return
    if ('fallo' in probado) {
      this.morir(tr('motor.sinEncierro', { fallo: probado.fallo }), 'sin_encierro')
      return
    }
    this.encierro = probado.encierro
    this.sinProgramas = probado.quitadas
    if (probado.quitadas.length > 0) {
      const una = probado.quitadas.length === 1
      emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.sinCarpetas', { n: probado.quitadas.length, lista: probado.quitadas.join(', ') }) })
    }
    try {
      mkdirSync(c.datos, { recursive: true, mode: 0o700 })
      // Por su ruta real, como el proyecto: las imágenes de talos-mcp se guardan ahí y se miran contra ella al mandarlas.
      c = { ...c, datos: realpathSync(c.datos) }
    } catch {
      this.morir(tr('motor.sinCarpetaSesion'), 'datos')
      return
    }
    // Las copias de trabajo de la terminal van en la carpeta de la sesión; las que dejó un motor muerto a mitad se quitan ya,
    // también las de otras sesiones que no se retoman. Si murió trayendo una orden, el proyecto vuelve a como estaba (diario), la
    // copia se guarda y se dice dónde.
    this.encierro = { ...this.encierro, copias: join(c.datos, 'copias') }
    for (const base of [join(c.datos, 'copias'), ...basesHermanas(c.datos)]) {
      for (const t of limpiarCopias(base)) {
        registrar(t)
        emitir({ tipo: 'error', codigo: 'aviso', texto: t })
      }
    }
    this.sesion = new Sesion(c.datos)
    if (c.retomar) {
      const l = leerSesion(c.datos, c.sesion)
      if ('error' in l) {
        this.morir(l.error, 'sin_sesion')
        return
      }
      this.sesion.seguirDe(l.contenido)
      this.historial = l.mensajes
      // Lo que ocupa la conversación sale de lo que dijo el proveedor la última vez; solo lo de detrás se estima.
      if (l.ultimoUso) {
        this.ultimoUsado = usado(l.ultimoUso.tokens)
        this.cubreHasta = l.ultimoUso.cubreHasta
      }
      // Lo que cayó a mitad se cierra por escrito: solo en memoria, al retomar otra vez quedaría en medio y sin resultado.
      if (l.cierre) this.apuntarMensaje(l.cierre)
      if (l.raras > 0) emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.lineasRaras', { n: l.raras }) })
    } else {
      if (existsSync(this.sesion.ruta)) {
        this.morir(tr('motor.yaHaySesion'), 'mensaje_no_valido')
        return
      }
      this.sesion.apuntar({ t: Date.now(), tipo: 'cabecera', formato: FORMATO_SESION, sesion: c.sesion, modelo: c.proveedor.modelo, protocolo: c.proveedor.protocolo })
    }
    const mcp: { nombre: string; estado: string }[] = []
    if (c.herramientas_talos) {
      this.mcp = new ClienteMcp(c.herramientas_talos, proyecto, registrar)
      await this.mcp.arrancar(30_000)
      if (this.saliendo) return
      mcp.push({ nombre: 'talos', estado: this.mcp.estado })
      if (this.mcp.estado !== 'conectado') emitir({ tipo: 'error', codigo: 'sin_talos', texto: tr('motor.sinOrdenes', { motivo: this.mcp.motivoPersona }) })
    } else emitir({ tipo: 'error', codigo: 'sin_talos', texto: tr('motor.sinTalosMcp') })
    const propias = Object.values(DEFINICIONES).filter((d) => {
      if (c.permisos === 'estricto' && (d.nombre === 'escribir' || d.nombre === 'editar' || d.nombre === 'terminal')) return false
      if (!c.proveedor.imagenes && d.nombre === 'ver_imagen') return false
      return true
    })
    const deTalos: DefHerramienta[] = (this.mcp?.estado === 'conectado' ? this.mcp.herramientas : []).map((h) => ({ nombre: `${PREFIJO_TALOS}${h.name}`, descripcion: h.description, esquema: h.inputSchema }))
    this.herramientas = [...propias, ...deTalos]
    this.sistema = this.textoDelSistema(c)
    this.cfg = c
    this.window = c.proveedor.contexto
    const tope = conPrecio(c.proveedor.precio_usd_mtok)
    emitir({ tipo: 'inicio', protocolo: PROTOCOLO, modelo: c.proveedor.modelo, herramientas: this.herramientas.map((h) => h.nombre), mcp, tope_gasto: tope })
    if (!tope) emitir({ tipo: 'error', codigo: 'sin_precio', texto: tr('motor.sinPrecio') })
    this.cambiarEstado('espera_mensaje', this.paradoAlArrancar ? 'parado' : null)
    // Lo que llegó mientras arrancaba.
    if (this.cola.length > 0 && !this.trabajo) this.responder()
  }

  private textoDelSistema(c: Empezar): string {
    return [
      c.instrucciones.trimEnd(),
      '',
      '## Where you work (TALOS engine)',
      `- The project folder is \`${this.raices.proyecto}\`: relative paths start there. Nothing is read or written outside it.`,
      ...(this.raices.estado ? [`- The TALOS state folder, \`${this.raices.estado}\`, is read and not written.`] : []),
      '- Writing, changing files and every terminal command ask the person for permission; if they say no, do not insist on the same thing: ask what they prefer.',
      '- The terminal is sandboxed: no network (nothing gets installed), no home folder, and what you write outside the project is lost.',
      ...(this.sinProgramas.length > 0 ? ['- In this session some TALOS program folders could not be mounted in the terminal: if `python3` does not have CadQuery or `talos` is not there, tell the person instead of looking for them.'] : []),
      ...(this.mcp?.estado === 'conectado' ? ['- The TALOS checks are requested with the `mcp__talos__…` tools (they are the only ones that leave receipts that count).'] : []),
    ].join('\n')
  }

  /** No puede arrancar o algo ha ido muy mal: lo dice y sale con 3. */
  private morir(texto: string, codigo = 'interno'): void {
    emitir({ tipo: 'error', codigo, texto })
    this.cambiarEstado('muerto', texto)
    void this.salir(3)
  }

  // ------------------------------------------------------------------------------------------------------------ respuesta

  private dentroParaImagen = (real: string): boolean => {
    const { proyecto, estado } = this.raices
    return dentroDe(real, proyecto) || (estado !== null && dentroDe(real, estado)) || (this.cfg !== null && dentroDe(real, join(this.cfg.datos, 'imagenes')))
  }

  /** Lo que mandó la persona, como mensaje: el texto y cada foto con su comentario pegado. */
  private mensajeDePersona(texto: string, fotos: FotoMensaje[]): Mensaje {
    const partes: Parte[] = texto.trim() === '' ? [] : [{ texto }]
    fotos.forEach((f, i) => {
      const abs = isAbsolute(f.ruta) ? resolve(f.ruta) : resolve(this.raices.proyecto, f.ruta)
      const real = rutaReal(abs, '/')
      if (real === null || !dentroDe(real, this.raices.proyecto)) {
        partes.push({ texto: `(photo ${i + 1}: it is outside the project and is not sent)` })
        return
      }
      partes.push({ texto: `Photo ${i + 1} (${f.ruta})${f.comentario.trim() !== '' ? `. The person says about it: “${f.comentario}”` : ''}` })
      partes.push({ imagen: { ruta: real, tipo: f.tipo } })
    })
    return { rol: 'persona', partes }
  }

  /** Una línea a la sesión; si el disco falla, `SinGuardar` con lo que pasa en llano. */
  private guardar(l: Linea): void {
    try {
      this.sesion!.apuntar(l)
    } catch (e) {
      const c = (e as NodeJS.ErrnoException).code ?? (e as Error).message
      throw new SinGuardar(tr('motor.sinGuardar', { causa: String(c) }))
    }
  }

  /** Primero en disco y después en memoria: si no se puede guardar, en memoria queda lo mismo que en el disco. */
  private apuntarMensaje(m: Mensaje): void {
    this.guardar({ t: Date.now(), tipo: 'mensaje', m })
    this.historial.push(m)
  }

  private meterCola(): void {
    const c = this.cola
    this.cola = []
    for (const x of c) this.apuntarMensaje(this.mensajeDePersona(x.texto, x.fotos))
  }

  /** Tokens que llevará la próxima llamada, por lo alto: lo que dijo el proveedor la última vez y lo nuevo estimado. */
  private entradaEstimada(): number {
    const { own } = this.cfg!.proveedor
    const fixed = this.cubreHasta === 0 && this.ultimoUsado === 0 ? this.sistema + JSON.stringify(this.herramientas) : ''
    return this.ultimoUsado + estimarTokens(Buffer.byteLength(fixed), own ? countFigures(fixed) : 0) + estimarMensajes(this.historial.slice(this.cubreHasta), own)
  }

  private shown = (n: number): string => miles(n, idioma(), '\u202f')

  /** The conversation has not started: there is nothing in it but what the person has written. */
  private notStarted(): boolean {
    return this.ultimoUsado === 0 && this.historial.every((m) => m.rol === 'persona')
  }

  /** The window does not hold the instructions of TALOS and the first message: another agent would do the same. */
  private smallWindow(): string {
    const c = this.cfg!
    const n = this.shown
    const reply = this.historial.findIndex((m) => m.rol !== 'persona')
    const message = estimarMensajes(this.historial.slice(0, reply < 0 ? undefined : reply), c.proveedor.own)
    const sizes = { window: n(this.window), talos: n(Math.max(0, this.start - message)), message: n(message) }
    if (c.proveedor.window_assumed && this.window === c.proveedor.contexto) return tr('motor.assumedWindow', sizes)
    return tr('motor.smallWindow', { ...sizes, what: tr(c.proveedor.own ? 'motor.smallWindow.own' : 'motor.smallWindow.other') })
  }

  /** What the next call will take, and the output to ask for in it. */
  private comprobarTopes(): { entrada: number; salida: number } {
    const c = this.cfg!
    const entrada = this.entradaEstimada()
    // In the cloud, a window nobody has said may well be larger: the answer is not made shorter because of it.
    const guessed = c.proveedor.window_assumed && !c.proveedor.own
    const salida = Math.min(this.answerLimit, guessed ? salidaMaxima(this.window) : outputThatFits(this.window, entrada))
    if (this.notStarted()) this.start = entrada
    if (entrada >= CONTEXTO_LLENO * this.window) throw new TopeAlcanzado('contexto', tr('motor.contexto85'))
    const peor = peorLlamada(entrada, salida, c.proveedor.precio_usd_mtok)
    if (peor !== null && this.gastado + peor > c.topes.gasto_usd) {
      throw new TopeAlcanzado('tope_gasto', tr('motor.topeGasto', { gastado: this.gastado.toFixed(4), peor: peor.toFixed(4), tope: c.topes.gasto_usd }))
    }
    return { entrada, salida }
  }

  /**
   * A server of the person's own has refused the request: the figures it gives are the ones used from now on. Returns the output to ask
   * for again, or null if it gives none, or asking again would be the same.
   */
  private afterRefusal(said: string, asked: number): number | null {
    const limits = limitsSaid(said)
    if (limits === null) return null
    if (limits.input !== null) {
      if (this.notStarted()) this.start = limits.input
      this.ultimoUsado = limits.input
      this.cubreHasta = this.historial.length
    }
    if (limits.window !== null && limits.window < this.window) {
      emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.windowSaid', { window: this.shown(limits.window), before: this.shown(this.window), said }) })
      this.window = limits.window
    }
    if (limits.output !== null && limits.output < asked) {
      this.answerLimit = limits.output
      emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.shorterAnswer', { asked: this.shown(asked), said, n: this.shown(limits.output) }) })
    }
    const { salida } = this.comprobarTopes()
    if (salida < asked && !limits.atLeast) return salida
    // It does not fit, and how much it takes is not said: a short answer brings the count.
    return limits.window !== null && asked > 1024 ? 1024 : null
  }

  private async llamarModelo(senal: AbortSignal, { entrada, salida }: { entrada: number; salida: number }, apuntarCobrado: (t: Tokens, c: number | null) => void): Promise<Respuesta & { limited: boolean }> {
    const c = this.cfg!
    const llamada: LlamadaModelo = {
      proveedor: c.proveedor, clave: c.clave, sistema: this.sistema, historial: this.historial, herramientas: this.herramientas,
      salidaMax: salida, senal, pensarDesde: this.pensarDesde, thinking: this.thinking, withoutLoose: this.withoutLoose,
      paso: { imagenes: c.proveedor.imagenes, leer: (r) => leerImagen(r, this.dentroParaImagen) },
      alTexto: () => {},
    }
    const show = (d: string) => emitir({ tipo: 'texto_parcial', texto: llano(d, MAX.parcial) })
    const llamar = c.proveedor.protocolo === 'anthropic' ? llamarAnthropic : llamarOpenAI
    let sinPensarProbado = false
    let loadingSince: number | null = null
    let slowBefore = false
    let refusals = 0
    for (let intento = 0; ; intento++) {
      const held = this.thinking !== null && this.thinking !== 'apart' ? showAfterThinking(show, this.thinking) : null
      llamada.alTexto = held ? held.add : show
      try {
        return { ...(await llamar(llamada)), limited: llamada.salidaMax === this.answerLimit }
      } catch (e) {
        // Cut or stopped before the closing mark: what was being held is shown, like that of any other server.
        held?.release()
        if (!(e instanceof ErrorProveedor)) throw e
        // Lo que ya había empezado a contestar se cobra: cuenta en el gasto (parada, cortada o con error a mitad).
        if (e.cobrado) {
          const t = e.parcial ?? { ...tokensCero(), entrada }
          if (t.entrada === 0) t.entrada = entrada
          const cc = coste(t, c.proveedor.precio_usd_mtok)
          apuntarCobrado(t, cc)
          if (e.clase !== 'parado') emitir({ tipo: 'error', codigo: 'cobrado_sin_respuesta', texto: tr('motor.cobrado', { cuanto: cc !== null ? tr('motor.cobrado.cuanto', { usd: cc.toFixed(4) }) : '' }) })
        }
        const shorter = e.refused === null || refusals >= REFUSALS ? null : this.afterRefusal(e.refused, llamada.salidaMax)
        if (shorter !== null) {
          refusals++
          llamada.salidaMax = shorter
          registrar(`400 because it does not fit: repeated with ${shorter} output tokens (${e.message})`)
          intento--
          continue
        }
        const sent = { origen: origenAnthropic(llamada), pensarDesde: this.pensarDesde, withoutLoose: this.withoutLoose }
        if (c.proveedor.protocolo === 'anthropic' && e.estado === 400 && mandaPensamiento(this.historial, sent, true)) {
          this.withoutLoose = true
          llamada.withoutLoose = true
          registrar(`400 with thinking blocks that have no signature: repeated once without them (${e.message})`)
          intento--
          continue
        }
        // Red de seguridad (D-280): un 400 por la firma de un razonamiento del historial (atado a otra conversación o hecho por
        // otro). Se repite una vez sin ningún razonamiento de los mensajes que ya había; un 400 no se cobra ni cuenta como
        // reintento. Si vuelve a fallar, el error de siempre.
        if (c.proveedor.protocolo === 'anthropic' && !sinPensarProbado && esFirmaDePensarInvalida(e) && mandaPensamiento(this.historial, sent)) {
          sinPensarProbado = true
          this.pensarDesde = this.historial.length
          llamada.pensarDesde = this.pensarDesde
          registrar(`400 about the reasoning signature: repeated once without the reasoning of the ${this.pensarDesde} earlier messages (${e.message})`)
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.razonamiento') })
          intento--
          continue
        }
        if (e.clase !== 'reintentable') throw e
        if (e.loading) {
          // The server is there and says it is loading the model: neither a failure nor a retry, it is waited for.
          const limit = { min: Math.ceil(LOADING_LIMIT_MS / 60_000) }
          if (loadingSince === null) {
            loadingSince = Date.now()
            emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.loading', limit) })
          } else if (Date.now() - loadingSince >= LOADING_LIMIT_MS) throw new ErrorProveedor('peticion', tr('motor.stillLoading', limit))
          await pausa(esperaDeIntento(2, null), senal)
          if (senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
          intento--
          continue
        }
        if (e.slow && slowBefore) throw new ErrorProveedor('peticion', `${e.message} ${tr('motor.http.slowStop')}`)
        if (intento >= REINTENTOS) throw e
        const espera = esperaDeIntento(intento + 1, e.esperaMs)
        emitir({ tipo: 'error', codigo: 'reintento', texto: tr('motor.reintento', { error: e.message, ...(e.slow ? { intento: 1, de: 1 } : { intento: intento + 1, de: REINTENTOS }), s: Math.ceil(espera / 1000) }) })
        slowBefore ||= e.slow
        await pausa(espera, senal)
        if (senal.aborted) throw new ErrorProveedor('parado', 'Stopped.')
        // Lo cobrado a medias cuenta: antes de repetir se vuelve a mirar el tope.
        this.comprobarTopes()
      }
    }
  }

  private responder(): void {
    const ac = new AbortController()
    this.parador = ac
    this.trabajo = this.turno(ac).finally(() => {
      this.trabajo = null
      this.parador = null
      if (this.cola.length > 0 && !this.terminado && !this.saliendo) this.responder()
    })
  }

  private async turno(ac: AbortController): Promise<void> {
    const c = this.cfg!
    this.cambiarEstado('trabajando')
    let como: ComoAcabo = 'fin'
    let tokens = tokensCero()
    let costeTurno = 0
    let desconocido = false
    let todasDelProveedor = true
    let llamadas = 0
    const negados: string[] = []
    let cutSaid = false
    const contar = (t: Tokens, cc: number | null, deProveedor: boolean, sinUso: boolean, loose?: string) => {
      tokens = sumarTokens(tokens, t)
      if (cc === null) desconocido = true
      else {
        costeTurno += cc
        this.gastado += cc
      }
      if (!deProveedor) todasDelProveedor = false
      llamadas++
      this.guardar({ t: Date.now(), tipo: 'llamada', tokens: t, coste_usd: cc, sin_uso: sinUso, ...(loose ? { loose_thinking: loose } : {}) })
    }
    try {
      for (;;) {
        this.meterCola()
        if (ac.signal.aborted) {
          como = 'parado'
          break
        }
        if (this.vueltas >= c.topes.vueltas) throw new TopeAlcanzado('tope_vueltas', tr('motor.topeVueltas', { n: c.topes.vueltas }))
        await esperarAlLanzador(ac.signal)
        if (ac.signal.aborted) {
          como = 'parado'
          break
        }
        const first = this.notStarted()
        const toAsk = this.comprobarTopes()
        this.vueltas++
        const r = await this.llamarModelo(ac.signal, toAsk, (t, cc) => contar(t, cc, false, true))
        if (r.sinUso) {
          r.tokens.entrada = this.entradaEstimada()
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.sinUso') })
        }
        const cc = r.costeProveedor ?? coste(r.tokens, c.proveedor.precio_usd_mtok)
        contar(r.tokens, cc, r.costeProveedor !== null, r.sinUso, r.looseThinking?.thought)
        this.ultimoUsado = usado(r.tokens)
        if (first) this.start = this.ultimoUsado - r.tokens.salida
        emitir({ tipo: 'contexto', usado: this.ultimoUsado, maximo: this.window })
        const lleno = this.ultimoUsado >= CONTEXTO_LLENO * this.window || r.parada === 'contexto'
        if (r.parada === 'salida_max' && r.limited && !cutSaid) {
          cutSaid = true
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.cutShort', { n: this.shown(this.answerLimit) }) })
        }
        this.looseInARow = r.looseThinking ? this.looseInARow + 1 : 0
        if (r.looseThinking) {
          if (!this.looseSaid) emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.looseThinking') })
          this.looseSaid = true
          // Once could be a mark the answer talks about.
          if (r.looseThinking.opened || this.looseInARow > 1) this.thinking = r.looseThinking.mark
          // Clears from the screen the thinking shown live: without an answer no other text would take its place.
          if (r.texto === '') emitir({ tipo: 'texto', texto: '' })
        } else if (r.pensado > 0) this.thinking = 'apart'
        if (r.llamadas.length === 0 && r.texto.trim() === '') {
          // Nada que enseñar (Qwen en Ollama: solo piensa). No se guarda un mensaje del modelo vacío: al retomar, con este
          // proveedor u otro, iría como «…» o como un razonamiento suelto. Se dice en llano; lo cobrado ya está contado (D-274).
          this.cubreHasta = this.historial.length
          const n = r.sinUso ? tr('motor.unos', { n: r.tokens.salida }) : `${r.tokens.salida}`
          const porque = tr(r.pensado > 0 ? 'motor.haPensado' : 'motor.haEscrito', { n })
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.nada', { porque }) })
          como = lleno ? 'contexto' : r.parada === 'salida_max' ? 'salida_max' : 'fin'
          break
        }
        const m: Mensaje = { rol: 'modelo', texto: r.texto, llamadas: r.llamadas, protocolo: c.proveedor.protocolo, ...(r.crudo ? { crudo: r.crudo } : {}), ...(r.origen ? { origen: r.origen } : {}), ...(r.crudo && r.looseThinking ? { looseThinking: true as const } : {}) }
        this.apuntarMensaje(m)
        this.cubreHasta = this.historial.length
        if (r.texto !== '') emitir({ tipo: 'texto', texto: llano(r.texto, MAX.texto) })
        for (const l of r.llamadas) emitir({ tipo: 'usa_herramienta', id: llano(l.id, MAX.nombre), nombre: llano(l.nombre, MAX.nombre), entrada: llano(l.entrada === null ? (l.malformada ?? '') : JSON.stringify(l.entrada), MAX.entrada) })
        if (r.llamadas.length === 0) {
          const asked = c.proveedor.own ? looseToolCall(r.texto, this.herramientas.map((h) => h.nombre), r.parada === 'salida_max') : null
          if (asked !== null) emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.looseCall', { tool: asked }) })
          como = lleno ? 'contexto' : r.parada === 'salida_max' ? 'salida_max' : 'fin'
          break
        }
        const resultados: ResultadoHerramienta[] = []
        for (const l of r.llamadas) {
          let h: ResultadoHerramienta
          if (lleno) h = { id: l.id, nombre: l.nombre, error: true, texto: 'Not done: the context is almost full and the agent is stopping.', imagenes: [] }
          else if (ac.signal.aborted) h = { id: l.id, nombre: l.nombre, error: true, texto: 'Not done: the person stopped the agent.', imagenes: [] }
          else h = await this.hacerLlamada(l, ac.signal, negados)
          resultados.push(h)
          const v = limpiarTexto(h.texto, MAX.resultado)
          emitir({ tipo: 'resultado', id: llano(h.id, MAX.nombre), error: h.error, contenido: v.texto, recortado: v.recortado })
        }
        this.apuntarMensaje({ rol: 'herramientas', resultados, partes: [] })
        if (lleno) {
          como = 'contexto'
          break
        }
        if (ac.signal.aborted) {
          como = 'parado'
          break
        }
      }
    } catch (e) {
      if (e instanceof TopeAlcanzado) {
        como = e.como
        if (e.como !== 'contexto') emitir({ tipo: 'error', codigo: 'tope', texto: e.message })
      } else if (e instanceof ErrorProveedor) {
        if (e.clase === 'parado') como = 'parado'
        else {
          como = 'error'
          emitir({ tipo: 'error', codigo: e.clase === 'clave' ? 'clave' : 'proveedor', texto: e.message })
          if (e.clase === 'clave') this.terminado = { codigo: 'clave', texto: tr('motor.claveNoVale') }
        }
      } else if (e instanceof SinGuardar) {
        // Con un hueco en disco no se sigue escribiendo detrás ni se llama al modelo: al retomar, la sesión se rehace entera.
        como = 'error'
        this.terminado = { codigo: 'sesion', texto: e.message }
        emitir({ tipo: 'error', codigo: 'sesion', texto: e.message })
      } else {
        como = 'error'
        registrar(`internal error: ${(e as Error).stack ?? e}`)
        emitir({ tipo: 'error', codigo: 'interno', texto: tr('motor.error', { error: (e as Error).message }) })
      }
    }
    if (como === 'contexto') {
      const small = this.start >= CONTEXTO_LLENO * this.window
      this.terminado = small ? { codigo: 'small_window', texto: this.smallWindow() } : { codigo: 'contexto', texto: tr('motor.contextoLleno') }
      emitir({ tipo: 'error', codigo: this.terminado.codigo, texto: this.terminado.texto })
    }
    const conocido = conPrecio(c.proveedor.precio_usd_mtok)
    const costeDe: CosteDe = desconocido || (llamadas === 0 && !conocido) ? 'desconocido' : llamadas > 0 && todasDelProveedor ? 'proveedor' : 'precio_de_la_lista'
    emitir({ tipo: 'fin_respuesta', como, coste_usd: costeDe === 'desconocido' ? null : costeTurno, coste_de: costeDe, tokens, negados, vueltas: llamadas })
    if (this.terminado?.codigo !== 'sesion') {
      try {
        this.sesion!.apuntar({ t: Date.now(), tipo: 'fin', como })
      } catch (e) {
        emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.noGuardaSesion', { error: (e as Error).message }) })
      }
    }
    if (this.terminado) this.cambiarEstado('terminado', this.terminado.codigo)
    else this.cambiarEstado('espera_mensaje', como === 'parado' ? 'parado' : null)
  }

  /** Pregunta a la persona y espera (sin plazo: nada se aprueba solo). null si se para entretanto. */
  private pedirPermiso(nombre: string, entrada: Record<string, unknown>, senal: AbortSignal): Promise<{ decision: 'si' | 'no'; motivo: string | null; recordar: boolean } | null> {
    const peticion = randomUUID()
    const { texto, recortada } = entradaFiel(entrada)
    return new Promise((ok) => {
      const alParar = () => {
        if (!this.pendientes.delete(peticion)) return
        emitir({ tipo: 'permiso.retirado', peticion, motivo: tr('motor.parado') })
        ok(null)
      }
      this.pendientes.set(peticion, {
        recortada,
        resolver: (r) => {
          senal.removeEventListener('abort', alParar)
          ok(r)
        },
      })
      senal.addEventListener('abort', alParar, { once: true })
      emitir({ tipo: 'permiso.pedido', peticion, herramienta: llano(nombre, MAX.nombre), entrada: texto, recortada })
      this.cambiarEstado('espera_permiso')
    })
  }

  private async hacerLlamada(l: Llamada, senal: AbortSignal, negados: string[]): Promise<ResultadoHerramienta> {
    const c = this.cfg!
    const r = (error: boolean, texto: string, imagenes: Imagen[] = []): ResultadoHerramienta => ({ id: l.id, nombre: l.nombre, error, texto: texto.length > MAX_RESULTADO ? `${texto.slice(0, MAX_RESULTADO)}\n…(cut short)` : texto, imagenes })
    if (l.entrada === null) return r(true, `Not done: ${l.malformada ?? 'invalid input'}. Call it again with a valid JSON object.`)
    const e = l.entrada
    const existen = new Set(this.herramientas.map((h) => h.nombre))
    const d = decidir(l.nombre, e, { raices: this.raices, estricto: c.permisos === 'estricto', existen })
    if (d.como === 'no') {
      negados.push(llano(l.nombre, MAX.nombre))
      return r(true, `Not allowed: ${d.motivo}`)
    }
    if (d.como === 'preguntar') {
      const def = DEFINICIONES[l.nombre]
      const problema = def ? problemaDeEntrada(def.esquema, e) : null
      if (problema) return r(true, `Invalid input: ${problema}.`)
      const recortada = entradaFiel(e).recortada
      const sinPreguntar = this.recordadas.has(l.nombre) && !noSeRecuerda(l.nombre, e, this.raices.estado) && !recortada
      if (!sinPreguntar) {
        const resp = await this.pedirPermiso(l.nombre, e, senal)
        if (!senal.aborted) this.cambiarEstado('trabajando')
        if (resp === null) return r(true, 'Not done: the person stopped the agent.')
        if (resp.decision === 'no') {
          negados.push(llano(l.nombre, MAX.nombre))
          return r(true, `The person said no${resp.motivo ? `: ${resp.motivo}` : '.'}`)
        }
        if (resp.recordar && !recortada && !noSeRecuerda(l.nombre, e, this.raices.estado)) this.recordadas.add(l.nombre)
      }
    }
    if (l.nombre.startsWith(PREFIJO_TALOS)) {
      if (!this.mcp || this.mcp.estado !== 'conectado') return r(true, `The TALOS commands are not available (${this.mcp?.motivo ?? 'no talos-mcp'}).`)
      const x = await this.mcp.llamar(l.nombre.slice(PREFIJO_TALOS.length), e, senal)
      const imagenes: Imagen[] = []
      x.imagenes.slice(0, 8).forEach((im, i) => {
        const ext = im.tipo === 'image/png' ? 'png' : im.tipo === 'image/jpeg' ? 'jpg' : im.tipo === 'image/webp' ? 'webp' : null
        if (!ext) return
        const dir = join(c.datos, 'imagenes')
        mkdirSync(dir, { recursive: true, mode: 0o700 })
        const ruta = join(dir, `${l.id}-${i}.${ext}`)
        writeFileSync(ruta, Buffer.from(im.base64, 'base64'), { mode: 0o600 })
        imagenes.push({ ruta, tipo: im.tipo })
      })
      return r(x.error, x.texto === '' && imagenes.length === 0 ? '(no output)' : x.texto, c.proveedor.imagenes ? imagenes : [])
    }
    const h = await hacer(l.nombre, e, this.entorno(), senal)
    if (h.aviso) {
      registrar(h.aviso)
      emitir({ tipo: 'error', codigo: 'aviso', texto: h.aviso })
    }
    return r(h.error, h.texto, h.imagenes)
  }

  private entorno(): Entorno {
    return { raices: this.raices, encierro: this.encierro!, imagenes: this.cfg!.proveedor.imagenes }
  }

  // ------------------------------------------------------------------------------------------------------------ salida

  async salir(codigo: number): Promise<void> {
    if (this.saliendo) return
    this.saliendo = true
    this.parador?.abort()
    // Antes de `inicio` no se ha leído nada de lo que esperaba: no se hace, y se dice (como el «aviso» de AGENTES.md §5; D-272).
    if (!this.cfg && this.cola.length > 0) {
      const n = this.cola.length
      this.cola = []
      emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.noLeido', { n }), unread: n })
    }
    if (this.trabajo) await Promise.race([this.trabajo, new Promise((ok) => setTimeout(ok, 5000))])
    await this.mcp?.cerrar()
    // Cerrado `talos-mcp`, el arranque acaba enseguida y sin decir `inicio`.
    if (this.arranque) await Promise.race([this.arranque, new Promise((ok) => setTimeout(ok, 5000))])
    process.stdout.write('', () => process.exit(codigo))
  }
}

// Los textos que ve la persona, en el idioma de la app (se lo pasa el lanzador).
const idiomaDado = process.env.TALOS_APP_LANGUAGE
if (esIdioma(idiomaDado)) ponerIdioma(idiomaDado)
const motor = new Motor()
let resto = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d: string) => {
  resto += d
  for (let i = resto.indexOf('\n'); i >= 0; i = resto.indexOf('\n')) {
    const l = resto.slice(0, i).replace(/\r$/, '')
    resto = resto.slice(i + 1)
    if (l.trim() !== '') motor.atender(l)
  }
  // Una línea sin fin de más de 16 MiB no se guarda: no se deja llenar la memoria.
  if (resto.length > 16 * 1024 * 1024) {
    resto = ''
    emitir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: tr('resto.motor.lineaLarga') })
  }
})
process.stdin.on('end', () => void motor.salir(0))
process.on('SIGTERM', () => void motor.salir(0))
process.on('SIGINT', () => motor.atender('{"tipo":"parar"}'))
process.on('uncaughtException', (e) => {
  registrar(`uncaught error: ${e.stack ?? e}`)
  emitir({ tipo: 'error', codigo: 'interno', texto: tr('motor.error', { error: e.message }) })
  process.exit(1)
})
