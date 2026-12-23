// El motor de TALOS (`talos-motor/1`, contracts/ventana/MOTOR.md §3 y §4; D-230): el bucle de un agente con cualquier modelo de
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
import { CONTEXTO_LLENO, conPrecio, coste, estimarTokens, peorLlamada, salidaMaxima, sumarTokens, tokensCero, usado } from './gasto.ts'
import { DEFINICIONES, hacer, MAX_RESULTADO, problemaDeEntrada, type Entorno } from './herramientas.ts'
import { ErrorProveedor, esperaDeIntento, REINTENTOS, type Respuesta } from './http.ts'
import { ClienteMcp } from './mcp.ts'
import { decidir, dentroDe, noSeRecuerda, PREFIJO_TALOS, rutaReal, type Raices } from './permisos.ts'
import { leerEntrada, PROTOCOLO, type ComoAcabo, type CosteDe, type Empezar, type EstadoMotor, type FotoMensaje, type Salida, type Tokens } from './protocolo.ts'
import { FORMATO_SESION, leerSesion, Sesion, type Linea } from './sesion.ts'
import { esIdioma, ponerIdioma, t as tr } from '../../src/idioma/idioma.ts'

const emitir = (s: Salida) => process.stdout.write(`${JSON.stringify(s)}\n`)
const registrar = (t: string) => process.stderr.write(`${t}\n`)
const llano = (t: string, max: number) => limpiarTexto(t, max).texto

/**
 * Lo que el motor ha escrito y el lanzador no ha leído todavía. Pasado esto, no se llama al modelo hasta que lo lea: si la
 * aplicación está congelada nadie ve lo que gasta (hace lo del latido del relevo con Claude Code). Escribir en la tubería no
 * para al motor: Node lo guarda en memoria (medido: 19 MB en 2 s sin que nadie leyera).
 */
export const MAX_SIN_LEER = 1024 * 1024

/** Espera a que el lanzador lea lo pendiente (o a que se pare). */
function esperarAlLanzador(senal: AbortSignal): Promise<void> {
  if (process.stdout.writableLength <= MAX_SIN_LEER) return Promise.resolve()
  registrar(`el lanzador no lee (${process.stdout.writableLength} bytes sin leer): no se llama al modelo hasta que lea`)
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
      if (!statSync(proyecto).isDirectory()) throw new Error('no es carpeta')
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
      if (this.mcp.estado !== 'conectado') emitir({ tipo: 'error', codigo: 'sin_talos', texto: tr('motor.sinOrdenes', { motivo: String(this.mcp.motivo) }) })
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
      '## Dónde trabajas (motor de TALOS)',
      `- La carpeta del proyecto es \`${this.raices.proyecto}\`: las rutas relativas van desde ahí. Fuera de ella no se lee ni se escribe.`,
      ...(this.raices.estado ? [`- La carpeta de estado de TALOS, \`${this.raices.estado}\`, se lee y no se escribe.`] : []),
      '- Escribir, cambiar ficheros y cada orden de terminal piden permiso a la persona; si dice que no, no insistas con lo mismo: pregunta qué prefiere.',
      '- La terminal está encerrada: sin red (no se instala nada), sin la carpeta personal, y lo que escribas fuera del proyecto se pierde.',
      ...(this.sinProgramas.length > 0 ? ['- En esta sesión no se han podido montar en la terminal algunas carpetas de programas de TALOS: si `python3` no tiene CadQuery o no está `talos`, díselo a la persona en vez de buscarlos.'] : []),
      ...(this.mcp?.estado === 'conectado' ? ['- Las pruebas de TALOS se piden con las herramientas `mcp__talos__…` (son las únicas que dejan recibos que cuentan).'] : []),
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
        partes.push({ texto: `(foto ${i + 1}: está fuera del proyecto y no se manda)` })
        return
      }
      partes.push({ texto: `Foto ${i + 1} (${f.ruta})${f.comentario.trim() !== '' ? `. La persona dice de ella: «${f.comentario}»` : ''}` })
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
    const fijo = this.cubreHasta === 0 && this.ultimoUsado === 0 ? estimarTokens(Buffer.byteLength(this.sistema) + Buffer.byteLength(JSON.stringify(this.herramientas))) : 0
    return this.ultimoUsado + fijo + estimarMensajes(this.historial.slice(this.cubreHasta))
  }

  private comprobarTopes(): number {
    const c = this.cfg!
    const entrada = this.entradaEstimada()
    if (entrada >= CONTEXTO_LLENO * c.proveedor.contexto) throw new TopeAlcanzado('contexto', tr('motor.contexto85'))
    const peor = peorLlamada(entrada, salidaMaxima(c.proveedor.contexto), c.proveedor.precio_usd_mtok)
    if (peor !== null && this.gastado + peor > c.topes.gasto_usd) {
      throw new TopeAlcanzado('tope_gasto', tr('motor.topeGasto', { gastado: this.gastado.toFixed(4), peor: peor.toFixed(4), tope: c.topes.gasto_usd }))
    }
    return entrada
  }

  private async llamarModelo(senal: AbortSignal, entrada: number, apuntarCobrado: (t: Tokens, c: number | null) => void): Promise<Respuesta> {
    const c = this.cfg!
    const llamada: LlamadaModelo = {
      proveedor: c.proveedor, clave: c.clave, sistema: this.sistema, historial: this.historial, herramientas: this.herramientas,
      salidaMax: salidaMaxima(c.proveedor.contexto), senal, pensarDesde: this.pensarDesde,
      paso: { imagenes: c.proveedor.imagenes, leer: (r) => leerImagen(r, this.dentroParaImagen) },
      alTexto: (d) => emitir({ tipo: 'texto_parcial', texto: llano(d, MAX.parcial) }),
    }
    const llamar = c.proveedor.protocolo === 'anthropic' ? llamarAnthropic : llamarOpenAI
    let sinPensarProbado = false
    for (let intento = 0; ; intento++) {
      try {
        return await llamar(llamada)
      } catch (e) {
        if (!(e instanceof ErrorProveedor)) throw e
        // Lo que ya había empezado a contestar se cobra: cuenta en el gasto (parada, cortada o con error a mitad).
        if (e.cobrado) {
          const t = e.parcial ?? { ...tokensCero(), entrada }
          if (t.entrada === 0) t.entrada = entrada
          const cc = coste(t, c.proveedor.precio_usd_mtok)
          apuntarCobrado(t, cc)
          if (e.clase !== 'parado') emitir({ tipo: 'error', codigo: 'cobrado_sin_respuesta', texto: tr('motor.cobrado', { cuanto: cc !== null ? tr('motor.cobrado.cuanto', { usd: cc.toFixed(4) }) : '' }) })
        }
        // Red de seguridad (D-280): un 400 por la firma de un razonamiento del historial (atado a otra conversación o hecho por
        // otro). Se repite una vez sin ningún razonamiento de los mensajes que ya había; un 400 no se cobra ni cuenta como
        // reintento. Si vuelve a fallar, el error de siempre.
        if (c.proveedor.protocolo === 'anthropic' && !sinPensarProbado && esFirmaDePensarInvalida(e) && mandaPensamiento(this.historial, origenAnthropic(llamada), this.pensarDesde)) {
          sinPensarProbado = true
          this.pensarDesde = this.historial.length
          llamada.pensarDesde = this.pensarDesde
          registrar(`400 de firma de razonamiento: se repite una vez sin el razonamiento de los ${this.pensarDesde} mensajes de antes (${e.message})`)
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.razonamiento') })
          intento--
          continue
        }
        if (e.clase !== 'reintentable') throw e
        if (intento >= REINTENTOS) throw e
        const espera = esperaDeIntento(intento + 1, e.esperaMs)
        emitir({ tipo: 'error', codigo: 'reintento', texto: tr('motor.reintento', { error: e.message, intento: intento + 1, de: REINTENTOS, s: Math.ceil(espera / 1000) }) })
        await new Promise<void>((ok) => {
          const t = setTimeout(ok, espera)
          senal.addEventListener('abort', () => { clearTimeout(t); ok() }, { once: true })
        })
        if (senal.aborted) throw new ErrorProveedor('parado', 'Parado.')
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
    const contar = (t: Tokens, cc: number | null, deProveedor: boolean, sinUso: boolean) => {
      tokens = sumarTokens(tokens, t)
      if (cc === null) desconocido = true
      else {
        costeTurno += cc
        this.gastado += cc
      }
      if (!deProveedor) todasDelProveedor = false
      llamadas++
      this.guardar({ t: Date.now(), tipo: 'llamada', tokens: t, coste_usd: cc, sin_uso: sinUso })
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
        const entrada = this.comprobarTopes()
        this.vueltas++
        const r = await this.llamarModelo(ac.signal, entrada, (t, cc) => contar(t, cc, false, true))
        if (r.sinUso) {
          r.tokens.entrada = entrada
          emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.sinUso') })
        }
        const cc = r.costeProveedor ?? coste(r.tokens, c.proveedor.precio_usd_mtok)
        contar(r.tokens, cc, r.costeProveedor !== null, r.sinUso)
        this.ultimoUsado = usado(r.tokens)
        emitir({ tipo: 'contexto', usado: this.ultimoUsado, maximo: c.proveedor.contexto })
        const lleno = this.ultimoUsado >= CONTEXTO_LLENO * c.proveedor.contexto || r.parada === 'contexto'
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
        const m: Mensaje = { rol: 'modelo', texto: r.texto, llamadas: r.llamadas, protocolo: c.proveedor.protocolo, ...(r.crudo ? { crudo: r.crudo } : {}), ...(r.origen ? { origen: r.origen } : {}) }
        this.apuntarMensaje(m)
        this.cubreHasta = this.historial.length
        if (r.texto !== '') emitir({ tipo: 'texto', texto: llano(r.texto, MAX.texto) })
        for (const l of r.llamadas) emitir({ tipo: 'usa_herramienta', id: llano(l.id, MAX.nombre), nombre: llano(l.nombre, MAX.nombre), entrada: llano(l.entrada === null ? (l.malformada ?? '') : JSON.stringify(l.entrada), MAX.entrada) })
        if (r.llamadas.length === 0) {
          como = lleno ? 'contexto' : r.parada === 'salida_max' ? 'salida_max' : 'fin'
          break
        }
        const resultados: ResultadoHerramienta[] = []
        for (const l of r.llamadas) {
          let h: ResultadoHerramienta
          if (lleno) h = { id: l.id, nombre: l.nombre, error: true, texto: 'No se ha hecho: el contexto está casi lleno y el agente para.', imagenes: [] }
          else if (ac.signal.aborted) h = { id: l.id, nombre: l.nombre, error: true, texto: 'No se ha hecho: la persona ha parado al agente.', imagenes: [] }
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
        registrar(`error interno: ${(e as Error).stack ?? e}`)
        emitir({ tipo: 'error', codigo: 'interno', texto: tr('motor.error', { error: (e as Error).message }) })
      }
    }
    if (como === 'contexto') {
      this.terminado = { codigo: 'contexto', texto: tr('motor.contextoLleno') }
      emitir({ tipo: 'error', codigo: 'contexto', texto: this.terminado.texto })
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
    const r = (error: boolean, texto: string, imagenes: Imagen[] = []): ResultadoHerramienta => ({ id: l.id, nombre: l.nombre, error, texto: texto.length > MAX_RESULTADO ? `${texto.slice(0, MAX_RESULTADO)}\n…(recortado)` : texto, imagenes })
    if (l.entrada === null) return r(true, `No se ha hecho: ${l.malformada ?? 'entrada no válida'}. Vuelve a llamarla con un objeto JSON válido.`)
    const e = l.entrada
    const existen = new Set(this.herramientas.map((h) => h.nombre))
    const d = decidir(l.nombre, e, { raices: this.raices, estricto: c.permisos === 'estricto', existen })
    if (d.como === 'no') {
      negados.push(llano(l.nombre, MAX.nombre))
      return r(true, `No se deja: ${d.motivo}`)
    }
    if (d.como === 'preguntar') {
      const def = DEFINICIONES[l.nombre]
      const problema = def ? problemaDeEntrada(def.esquema, e) : null
      if (problema) return r(true, `Entrada no válida: ${problema}.`)
      const recortada = entradaFiel(e).recortada
      const sinPreguntar = this.recordadas.has(l.nombre) && !noSeRecuerda(l.nombre, e, this.raices.estado) && !recortada
      if (!sinPreguntar) {
        const resp = await this.pedirPermiso(l.nombre, e, senal)
        if (!senal.aborted) this.cambiarEstado('trabajando')
        if (resp === null) return r(true, 'No se ha hecho: la persona ha parado al agente.')
        if (resp.decision === 'no') {
          negados.push(llano(l.nombre, MAX.nombre))
          return r(true, `La persona ha dicho que no${resp.motivo ? `: ${resp.motivo}` : '.'}`)
        }
        if (resp.recordar && !recortada && !noSeRecuerda(l.nombre, e, this.raices.estado)) this.recordadas.add(l.nombre)
      }
    }
    if (l.nombre.startsWith(PREFIJO_TALOS)) {
      if (!this.mcp || this.mcp.estado !== 'conectado') return r(true, `Las órdenes de TALOS no están (${this.mcp?.motivo ?? 'sin talos-mcp'}).`)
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
      return r(x.error, x.texto === '' && imagenes.length === 0 ? '(sin salida)' : x.texto, c.proveedor.imagenes ? imagenes : [])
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
      emitir({ tipo: 'error', codigo: 'aviso', texto: tr('motor.noLeido', { n }) })
    }
    if (this.trabajo) await Promise.race([this.trabajo, new Promise((ok) => setTimeout(ok, 5000))])
    await this.mcp?.cerrar()
    // Cerrado `talos-mcp`, el arranque acaba enseguida y sin decir `inicio`.
    if (this.arranque) await Promise.race([this.arranque, new Promise((ok) => setTimeout(ok, 5000))])
    process.stdout.write('', () => process.exit(codigo))
  }
}

// Los textos que ve la persona, en el idioma de la app (se lo pasa el lanzador).
const idiomaDado = process.env.TALOS_VENTANA_IDIOMA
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
  registrar(`error sin capturar: ${e.stack ?? e}`)
  emitir({ tipo: 'error', codigo: 'interno', texto: tr('motor.error', { error: e.message }) })
  process.exit(1)
})
