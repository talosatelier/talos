// Lo común de los programas aparte que lanza la ventana y que contestan líneas JSON (`python -m talos_trabajadores.…`):
// uno cada vez, se lee por dónde va y se para entero (con lo que él haya lanzado) al pedirlo, al cambiar de proyecto y al
// cerrar. `options` contesta una línea; `hacer`, una por fase (`{fase, hecho, total}`) y al final `{hecho}` o
// `{fallo: {codigo, texto}}`. Qué se pide, cómo se comprueba y con qué palabras se dice lo pone cada uno
// (`simulador.ts`, `exportador.ts`). Sin Electron: se prueba con `node --test`.

import { spawn, type ChildProcess } from 'node:child_process'
import { ordenPreparar } from './lanzador/conexion-mcp.ts'
import type { Programas } from './programas.ts'
import { t as tr } from '../src/idioma/idioma.ts'

export type Sitio = { programa: string; carpeta: string }
export type Donde = Sitio | { motivo: string }
export type Contesta = { ok: true } | { ok: false; codigo: string; texto: string }
/** `hecho` (el de fuera): lo último que acabó bien, si ese programa lo cuenta. */
export interface EstadoPrograma<P, H = never> {
  estado: (P & { fase: string; hecho: number | null; total: number | null }) | null
  /** `codigo`: el que dio el programa, si ese programa lo cuenta. */
  fallo: (P & { texto: string; codigo?: string }) | null
  hecho?: H
}

/** What puts the programs of TALOS in from a terminal: with the AppImage there is no `talos` until it has been done. */
export const setupCommand = (): string => ordenPreparar(process.env.APPIMAGE)

/** El Python de TALOS y la carpeta de sus trabajadores (`programas.ts`), o cuál de los dos falta. */
export function buscarTrabajadores({ python, trabajadores }: Pick<Programas, 'python' | 'trabajadores'>): Donde {
  if (!python) return { motivo: tr('resto.sim.faltaPython', { command: setupCommand() }) }
  if (!trabajadores) return { motivo: tr('resto.sim.faltanProgramas', { command: setupCommand() }) }
  return { programa: python, carpeta: trabajadores }
}

export const objeto = (x: unknown): Record<string, unknown> | null => (x !== null && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : null)
export const texto = (x: unknown, max = 600): string | null => (typeof x === 'string' && x.trim() !== '' ? x.trim().slice(0, max) : null)
export const no = (codigo: string, t: string): Contesta => ({ ok: false, codigo, texto: t })
const cuenta = (x: unknown): number | null => (typeof x === 'number' && Number.isSafeInteger(x) && x >= 0 ? x : null)
function linea(l: string): Record<string, unknown> | null {
  try {
    return objeto(JSON.parse(l))
  } catch {
    return null
  }
}

/** Lo que se guarda de una línea sin acabar: más no es una respuesta suya. */
const MAX_LINEA = 1024 * 1024

/** Un argumento con su valor. Si empieza por guion va pegado: suelto, el programa lo tomaría por otra opción. */
export const opcion = (nombre: string, valor: string): string[] => (valor.startsWith('-') ? [`${nombre}=${valor}`] : [nombre, valor])

/** Para un programa y todo lo que cuelgue de él (va en su propio grupo): SIGTERM y, si no hace caso, SIGKILL. */
export function pararGrupo(h: ChildProcess, plazo: number): Promise<void> {
  const senal = (s: NodeJS.Signals) => {
    try {
      if (h.pid) process.kill(-h.pid, s)
    } catch {
      // ya no queda nadie en el grupo
    }
  }
  if (h.exitCode !== null || h.signalCode !== null || !h.pid) {
    senal('SIGKILL')
    return Promise.resolve()
  }
  return new Promise((listo) => {
    const matar = setTimeout(() => senal('SIGKILL'), plazo)
    h.once('exit', () => {
      clearTimeout(matar)
      // El programa salió; lo que él hubiera lanzado y siga vivo, fuera.
      senal('SIGKILL')
      listo()
    })
    senal('SIGTERM')
  })
}

/**
 * So that a program with the Python of TALOS sees its own libraries and no others (D-389). Python 3.10 puts before them those of
 * `PYTHONPATH`, which ROS sets, and those of ~/.local/lib/python3.10: another version of one of ours there makes the program fail. In
 * the environment, and not with `-s`, because it has to reach what that program launches too.
 */
export const OWN_LIBRARIES_ONLY = { PYTHONNOUSERSITE: '1', PYTHONPATH: undefined, PYTHONHOME: undefined } as const

export interface Lanzable { programa: string; args: string[]; env: Record<string, string | undefined> }

export interface DatosPrograma<P, H = never> {
  donde: () => Donde
  env: Record<string, string | undefined>
  /** La carpeta del proyecto abierto, o null. */
  proyecto: () => string | null
  avisar: (e: EstadoPrograma<P, H>) => void
  plazoParar?: number
  plazoPreguntar?: number
}

/** Cómo dice cada programa lo que le puede pasar a cualquiera. */
export interface Palabras {
  /** Este TALOS no trae ese módulo. */
  sinModulo: () => string
  noContesta: () => string
  peticionMala: () => string
  cambioProyecto: () => string
  ocupado: () => string
  sinProyecto: () => string
  paradoAntes: () => string
  noLee: () => string
  /** Dice que ha fallado, pero no por qué. */
  sinPorque: () => string
  cortado: (codigo: string) => string
  noSeEntiende: () => string
}

/** `P`: lo que se le pide. `Q`: lo que contesta a `options`. `H`: lo que se cuenta de lo último hecho. */
export abstract class ProgramaAparte<P extends object, Q, D extends DatosPrograma<P, H>, H = never> {
  readonly d: D
  protected e: EstadoPrograma<P, H> = { estado: null, fallo: null }
  private readonly vivos = new Set<ChildProcess>()
  private hijo: ChildProcess | null = null
  private parando: Promise<void> | null = null
  /** Sube al parar y al empezar: lo que quedara de una vuelta anterior ya no toca nada. */
  protected vuelta = 0
  private sabido: Promise<Q> | null = null
  /** Lo último que se arrancó para hacer lo pedido, hasta que está dicho cómo ha acabado. */
  private siguiendo: Promise<void> | null = null
  /**
   * Sube cada vez que se deja un proyecto. Cada página lleva el de cuando cargó: a una que aún no se ha ido (con su cola a
   * medias) no se le hace en el proyecto nuevo algo que pidió para el de antes, aunque los ids casen.
   */
  turno = 0

  protected abstract readonly modulo: string
  protected abstract readonly palabras: Palabras
  /** Con qué código se niega si falta el programa. */
  protected abstract readonly codigoSinPrograma: string
  /** Lo que va al registro delante de lo que escriba en su salida de errores. */
  protected abstract readonly registro: { alPreguntar: string; alHacer: string }
  /** Hasta dónde se lee el texto de un fallo suyo. */
  protected readonly largoFallo: number = 600
  /** Si la página distingue sus fallos por el código. */
  protected readonly conCodigo: boolean = false
  /** Lo que se le espera al pararlo, hasta SIGKILL. */
  protected readonly esperaAlParar: number = 2000
  /** Lo que acabe bien después de pedirle que pare está hecho, y se cuenta: cuando ya guarda, no se para. */
  protected readonly acabaAunqueSePare: boolean = false

  constructor(d: D) {
    this.d = d
  }

  /** Lo que se entiende de lo que contestó a `options`, o null si nada. */
  protected abstract leerQuePuede(lineas: Record<string, unknown>[]): Q | null
  /** No puede con nada, y por qué. */
  protected abstract conNada(motivo: string): Q
  /** Lo contestado vale ya para siempre; si no, la siguiente vez se vuelve a preguntar. */
  protected abstract vale(q: Q): boolean
  /** Por qué no se puede hacer esto en el proyecto abierto, o null. Si falla, es que no se ha podido leer. */
  protected abstract impide(p: P): Promise<string | null>
  /** The folder this is asked for in: that of the open project. Null: there is none, and it cannot be done without it. */
  protected folderFor(_p: P): string | null {
    return this.d.proyecto()
  }
  /** Lanza lo suyo (`lanzar`) y lo sigue (`correr`). */
  protected abstract hacer(p: P, proyecto: string, donde: Sitio, mia: number): void

  ahora(): EstadoPrograma<P, H> {
    return this.e
  }

  private get plazoParar(): number {
    return this.d.plazoParar ?? this.esperaAlParar
  }

  protected poner(e: EstadoPrograma<P, H>): void {
    this.e = e
    this.d.avisar(e)
  }

  protected lanzar(d: Sitio, args: string[]): ChildProcess {
    return this.arrancar({ programa: d.programa, args: ['-m', this.modulo, ...args], env: { ...this.d.env, ...OWN_LIBRARIES_ONLY, PYTHONUNBUFFERED: '1' } }, d.carpeta)
  }

  protected arrancar(x: Lanzable, carpeta: string): ChildProcess {
    const h = spawn(x.programa, x.args, {
      cwd: carpeta, env: x.env as NodeJS.ProcessEnv, stdio: ['ignore', 'pipe', 'pipe'], detached: true, windowsHide: true,
    })
    this.vivos.add(h)
    h.once('exit', () => this.vivos.delete(h))
    h.once('error', () => this.vivos.delete(h))
    return h
  }

  /** Lo que valga ya no se vuelve a preguntar; si no contestó, la siguiente sí. */
  quePuede(): Promise<Q> {
    this.sabido ??= this.preguntar().catch((e: unknown) => {
      console.warn(`${this.registro.alPreguntar}: ${String(e)}`)
      return this.conNada(this.palabras.noContesta())
    }).then((r) => {
      if (!this.vale(r)) this.sabido = null
      return r
    })
    return this.sabido
  }

  private preguntar(): Promise<Q> {
    const donde = this.d.donde()
    if ('motivo' in donde) return Promise.resolve(this.conNada(donde.motivo))
    return new Promise((listo) => {
      let salida = ''
      let errores = ''
      const h = this.lanzar(donde, ['options'])
      const reloj = setTimeout(() => {
        listo(this.conNada(this.palabras.noContesta()))
        void pararGrupo(h, this.plazoParar)
      }, this.d.plazoPreguntar ?? 60_000)
      h.stdout!.setEncoding('utf8').on('data', (t: string) => { if (salida.length < 200_000) salida += t })
      h.stderr!.setEncoding('utf8').on('data', (t: string) => { errores = (errores + t).slice(-4000) })
      const acabar = () => {
        clearTimeout(reloj)
        const q = this.leerQuePuede(salida.split('\n').map(linea).filter((x) => x !== null))
        if (q === null && errores) console.warn(`${this.registro.alPreguntar}: ${errores.trim()}`)
        listo(q ?? this.conNada(/No module named '?talos_trabajadores/.test(errores) ? this.palabras.sinModulo() : this.palabras.noContesta()))
      }
      h.once('error', acabar)
      h.once('close', acabar)
    })
  }

  /** Lo que pide la página, ya leído (null: no se entiende): se comprueba contra el proyecto abierto y se hace. */
  protected async empezar(p: P | null, turno: unknown): Promise<Contesta> {
    if (!p) return no('peticion_mala', this.palabras.peticionMala())
    if (turno !== this.turno) return no('sin_proyecto', this.palabras.cambioProyecto())
    if (this.e.estado) return no('ocupado', this.palabras.ocupado())
    const proyecto = this.folderFor(p)
    if (!proyecto) return no('sin_proyecto', this.palabras.sinProyecto())
    const donde = this.d.donde()
    if ('motivo' in donde) return no(this.codigoSinPrograma, donde.motivo)
    // Desde ya: otra petición que llegue mientras se comprueba esta encuentra ocupado.
    const mia = ++this.vuelta
    this.siguiendo = null
    this.e = { estado: { ...p, fase: '', hecho: null, total: null }, fallo: null }
    let impide: string | null = null
    let leido = true
    try {
      impide = await this.impide(p)
    } catch {
      leido = false
    }
    if (this.vuelta !== mia) return no('parado', this.palabras.paradoAntes())
    // Se avisa: una página que se haya cargado mientras se comprobaba ya ha leído que está en marcha.
    const quitar = (r: Contesta): Contesta => {
      this.poner({ estado: null, fallo: null })
      return r
    }
    if (this.folderFor(p) !== proyecto) return quitar(no('sin_proyecto', this.palabras.cambioProyecto()))
    if (!leido) return quitar(no('sin_servicio', this.palabras.noLee()))
    if (impide !== null) return quitar(no('peticion_mala', impide))
    try {
      this.hacer(p, proyecto, donde, mia)
    } catch (e) {
      return quitar(no(this.codigoSinPrograma, this.noArranca(e)))
    }
    return { ok: true }
  }

  /** Arrancar un programa puede fallar en el acto (sin memoria, sin su carpeta). */
  private noArranca(e: unknown): string {
    console.warn(`${this.registro.alHacer}: ${String(e)}`)
    return this.palabras.cortado((e as NodeJS.ErrnoException).code ?? '?')
  }

  /** What a failure of the program says to the person. */
  protected porque(failure: Record<string, unknown>): unknown {
    return failure.text
  }

  /** Sigue a un programa hasta que sale. `despues`: lo que va detrás si ha ido bien (sin él, se ha acabado); recibe lo que dijo. */
  protected correr(h: ChildProcess, p: P, mia: number, despues?: (dicho: Record<string, unknown>) => void | Promise<void>): void {
    this.hijo = h
    this.poner(this.e)
    let hecho: Record<string, unknown> | null = null
    let fallo: { texto: string; codigo?: string } | null = null
    let errores = ''
    h.stderr!.setEncoding('utf8').on('data', (t: string) => { errores = (errores + t).slice(-4000) })
    const leer = (l: string) => {
      const x = this.vuelta === mia ? linea(l) : null
      if (!x) return
      if (objeto(x.done)) hecho = objeto(x.done)
      else if (objeto(x.failure)) {
        const { code: codigo } = objeto(x.failure)!
        fallo = { texto: texto(this.porque(objeto(x.failure)!), this.largoFallo) ?? this.palabras.sinPorque(), ...(this.conCodigo && typeof codigo === 'string' && /^[a-z_]{1,40}$/.test(codigo) ? { codigo } : {}) }
      } else if (typeof x.phase === 'string') this.poner({ estado: { ...p, fase: x.phase.slice(0, 40), hecho: cuenta(x.done), total: cuenta(x.total) }, fallo: null })
    }
    let resto = ''
    let pasado = false
    h.stdout!.setEncoding('utf8').on('data', (t: string) => {
      if (pasado) return
      const lineas = (resto + t).split('\n')
      resto = lineas.pop()!
      lineas.forEach(leer)
      if (resto.length <= MAX_LINEA) return
      pasado = true
      resto = ''
      void pararGrupo(h, this.plazoParar)
    }).on('end', () => leer(resto))
    const acabar = (codigo: number | string | null): void | Promise<void> => {
      if (this.vuelta !== mia) return
      this.hijo = null
      let bien = codigo === 0 && !pasado ? hecho : null
      if (bien && despues) {
        try {
          return despues(bien)
        } catch (e) {
          bien = null
          fallo = { texto: this.noArranca(e) }
        }
      }
      this.vuelta++
      // Se le ha pedido que pare, y ha parado.
      if (this.parando) return this.poner({ estado: null, fallo: null })
      if (pasado) fallo = { texto: this.palabras.noSeEntiende() }
      if (!bien && errores) console.warn(`${this.registro.alHacer}: ${errores.trim()}`)
      this.poner({ estado: null, fallo: bien ? null : { ...p, ...(fallo ?? { texto: this.palabras.cortado(codigo === null ? '?' : String(codigo)) }) } })
    }
    // Si deja algo suyo vivo al salir, fuera: si no, tendría cogida la salida y esto no acabaría nunca.
    h.once('exit', () => void pararGrupo(h, 0))
    this.siguiendo = new Promise((listo) => {
      h.once('error', (e) => listo(acabar((e as NodeJS.ErrnoException).code ?? null)))
      h.once('close', (codigo, senal) => listo(acabar(codigo ?? senal)))
    })
  }

  /** Para lo que se esté haciendo; se resuelve cuando no queda nada suyo vivo. */
  cancelar(): Promise<void> {
    if (this.parando) return this.parando
    if (!this.e.estado) return Promise.resolve()
    const h = this.hijo
    const siguiendo = this.acabaAunqueSePare ? this.siguiendo : null
    if (!siguiendo) this.vuelta++
    this.hijo = null
    this.parando = (h ? pararGrupo(h, this.plazoParar) : Promise.resolve()).then(async () => {
      // Ya no queda nadie: lo que diga cómo ha acabado llega enseguida, y si no llega, «Parar» acaba igual.
      if (siguiendo) await Promise.race([siguiendo, new Promise((listo) => setTimeout(listo, this.plazoParar).unref())])
      this.parando = null
      if (!this.e.estado) return
      this.vuelta++
      this.poner({ estado: null, fallo: null })
    })
    return this.parando
  }

  /** Al cambiar de proyecto o cerrar: lo mismo y, además, se olvida lo último y se deja de preguntar. */
  async parar(): Promise<void> {
    this.turno++
    this.vuelta++
    this.siguiendo = null
    await this.cancelar()
    await Promise.all([...this.vivos].map((h) => pararGrupo(h, this.plazoParar)))
    if (this.e.fallo || this.e.hecho) this.poner({ estado: null, fallo: null })
  }

  hayVivos(): boolean {
    return this.vivos.size > 0
  }

  /** Último recurso, al salir el proceso: nada queda vivo. */
  matar(): void {
    for (const h of this.vivos) void pararGrupo(h, 0)
  }
}
