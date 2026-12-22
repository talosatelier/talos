// Genera simulaciones: arranca el programa aparte del contrato generar-simulacion-v1 (`python -m
// talos_trabajadores.generar`), una cada vez, lee por dónde va y lo para entero (con lo que él haya lanzado) al pedirlo, al
// cambiar de proyecto y al cerrar. La página solo manda el tipo y los ids; aquí se comprueban contra el proyecto abierto
// y la ruta la pone este proceso. Sin Electron en la parte que decide (`Generador`): se prueba con `node --test`.

import { spawn, type ChildProcess } from 'node:child_process'
import { createInterface } from 'node:readline'
import type { Programas } from './programas.ts'
import { t as tr } from '../src/idioma/idioma.ts'

const TIPOS = ['elementos_finitos', 'fluidos', 'calor', 'movimiento', 'vibracion']
const MODULO = ['-m', 'talos_trabajadores.generar']

export interface Peticion { tipo: string; conjunto: string; pieza: string | null }
export interface EstadoGenerador {
  estado: (Peticion & { fase: string; hecho: number | null; total: number | null }) | null
  fallo: (Peticion & { texto: string }) | null
}
export type Donde = { programa: string; carpeta: string } | { motivo: string }
export interface QuePuede { tipos: { tipo: string; se_puede: boolean; /** Aún no existe en ningún equipo (no es que aquí falte algo). */ todavia?: true; motivo?: string }[]; motivo: string | null }
export type Contesta = { ok: true } | { ok: false; codigo: string; texto: string }

/** El Python de TALOS y la carpeta de sus trabajadores (`programas.ts`), o cuál de los dos falta. */
export function buscarGenerador({ python, trabajadores }: Pick<Programas, 'python' | 'trabajadores'>): Donde {
  if (!python) return { motivo: tr('resto.sim.faltaPython') }
  if (!trabajadores) return { motivo: tr('resto.sim.faltanProgramas') }
  return { programa: python, carpeta: trabajadores }
}

const objeto = (x: unknown): Record<string, unknown> | null => (x !== null && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : null)
const texto = (x: unknown, max = 600): string | null => (typeof x === 'string' && x.trim() !== '' ? x.trim().slice(0, max) : null)
const cuenta = (x: unknown): number | null => (typeof x === 'number' && Number.isSafeInteger(x) && x >= 0 ? x : null)
function linea(l: string): Record<string, unknown> | null {
  try {
    return objeto(JSON.parse(l))
  } catch {
    return null
  }
}

/** Para un programa y todo lo que cuelgue de él (va en su propio grupo): SIGTERM y, si no hace caso, SIGKILL. */
function pararGrupo(h: ChildProcess, plazo: number): Promise<void> {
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

export interface Previas { programa: string; args: string[]; env: Record<string, string | undefined> }

export interface DatosGenerador {
  donde: () => Donde
  env: Record<string, string | undefined>
  /** La carpeta del proyecto abierto, o null. */
  proyecto: () => string | null
  /** Los ids de las piezas de ese conjunto del proyecto abierto, o null si no hay tal conjunto. */
  piezas: (conjunto: string) => Promise<string[] | null>
  avisar: (e: EstadoGenerador) => void
  /**
   * El programa que pone al día las pruebas de las que sale esa simulación (`cadena-proceso.ts`), o null si no toca. Habla
   * como el generador y corre antes que él.
   */
  previas?: (p: Peticion, proyecto: string) => Previas | null
  plazoParar?: number
  plazoPreguntar?: number
}

export class Generador {
  readonly d: DatosGenerador
  private e: EstadoGenerador = { estado: null, fallo: null }
  private readonly vivos = new Set<ChildProcess>()
  private hijo: ChildProcess | null = null
  private parando: Promise<void> | null = null
  /** Sube al parar y al empezar: lo que quedara de una vuelta anterior ya no toca nada. */
  private vuelta = 0
  private sabido: Promise<QuePuede> | null = null
  /**
   * Sube cada vez que se deja un proyecto. Cada página lleva el de cuando cargó: a una que aún no se ha ido (con su cola a
   * medias) no se le genera en el proyecto nuevo algo que pidió para el de antes, aunque los ids casen.
   */
  turno = 0

  constructor(d: DatosGenerador) {
    this.d = d
  }

  ahora(): EstadoGenerador {
    return this.e
  }

  private poner(e: EstadoGenerador): void {
    this.e = e
    this.d.avisar(e)
  }

  private lanzar(d: Exclude<Donde, { motivo: string }>, args: string[]): ChildProcess {
    return this.arrancar({ programa: d.programa, args: [...MODULO, ...args], env: { ...this.d.env, PYTHONUNBUFFERED: '1' } }, d.carpeta)
  }

  private arrancar(x: Previas, carpeta: string): ChildProcess {
    const h = spawn(x.programa, x.args, {
      cwd: carpeta, env: x.env as NodeJS.ProcessEnv, stdio: ['ignore', 'pipe', 'pipe'], detached: true, windowsHide: true,
    })
    this.vivos.add(h)
    h.once('exit', () => this.vivos.delete(h))
    h.once('error', () => this.vivos.delete(h))
    return h
  }

  /** Se pregunta una vez; si no contestó, la siguiente vuelve a preguntar. */
  quePuede(): Promise<QuePuede> {
    this.sabido ??= this.preguntar().then((r) => {
      if (r.tipos.length === 0) this.sabido = null
      return r
    })
    return this.sabido
  }

  private preguntar(): Promise<QuePuede> {
    const donde = this.d.donde()
    if ('motivo' in donde) return Promise.resolve({ tipos: [], motivo: donde.motivo })
    return new Promise((listo) => {
      let salida = ''
      let errores = ''
      const h = this.lanzar(donde, ['que-se-puede'])
      const reloj = setTimeout(() => {
        listo({ tipos: [], motivo: tr('resto.sim.noContesta') })
        void pararGrupo(h, this.d.plazoParar ?? 2000)
      }, this.d.plazoPreguntar ?? 60_000)
      h.stdout!.setEncoding('utf8').on('data', (t: string) => { if (salida.length < 200_000) salida += t })
      h.stderr!.setEncoding('utf8').on('data', (t: string) => { errores = (errores + t).slice(-4000) })
      const acabar = () => {
        clearTimeout(reloj)
        const tipos: QuePuede['tipos'] = []
        const dicho = salida.split('\n').map(linea).find((x) => Array.isArray(x?.tipos))
        for (const t of (dicho?.tipos as unknown[] | undefined) ?? []) {
          const o = objeto(t)
          const tipo = texto(o?.tipo, 60)
          const motivo = texto(o?.motivo)
          if (o && tipo) tipos.push({ tipo, se_puede: o.se_puede === true, ...(o.todavia === true ? { todavia: true as const } : {}), ...(motivo ? { motivo } : {}) })
        }
        if (tipos.length === 0 && errores) console.warn(`[talos] el generador de simulaciones: ${errores.trim()}`)
        listo({
          tipos, motivo: tipos.length > 0 ? null
            : /No module named '?talos_trabajadores/.test(errores) ? tr('resto.sim.sinGenerador') : tr('resto.sim.noContesta'),
        })
      }
      h.once('error', acabar)
      h.once('close', acabar)
    })
  }

  async generar(x: unknown, turno: unknown = this.turno): Promise<Contesta> {
    const no = (codigo: string, t: string): Contesta => ({ ok: false, codigo, texto: t })
    const o = objeto(x)
    if (!o || typeof o.tipo !== 'string' || !TIPOS.includes(o.tipo) || typeof o.conjunto !== 'string' || !(o.pieza === null || typeof o.pieza === 'string')) {
      return no('peticion_mala', tr('resto.sim.peticionMala'))
    }
    if (turno !== this.turno) return no('sin_proyecto', tr('resto.sim.cambioProyecto'))
    if (this.e.estado) return no('ocupado', tr('resto.sim.ocupado'))
    const proyecto = this.d.proyecto()
    if (!proyecto) return no('sin_proyecto', tr('resto.sim.sinProyecto'))
    const donde = this.d.donde()
    if ('motivo' in donde) return no('sin_generador', donde.motivo)
    const p: Peticion = { tipo: o.tipo, conjunto: o.conjunto, pieza: o.pieza }
    // Desde ya: otra petición que llegue mientras se comprueba esta encuentra ocupado.
    const mia = ++this.vuelta
    this.e = { estado: { ...p, fase: '', hecho: null, total: null }, fallo: null }
    let piezas: string[] | null = null
    let leido = true
    try {
      piezas = await this.d.piezas(p.conjunto)
    } catch {
      leido = false
    }
    if (this.vuelta !== mia) return no('parado', tr('resto.sim.paradoAntes'))
    const quitar = (r: Contesta): Contesta => {
      this.e = { estado: null, fallo: null }
      return r
    }
    if (this.d.proyecto() !== proyecto) return quitar(no('sin_proyecto', tr('resto.sim.cambioProyecto')))
    if (!leido) return quitar(no('sin_servicio', tr('resto.sim.noLee')))
    if (piezas === null || (p.pieza !== null && !piezas.includes(p.pieza))) return quitar(no('peticion_mala', tr('resto.sim.yaNoEsta')))
    const hacer = () => this.correr(
      this.lanzar(donde, ['hacer', '--tipo', p.tipo, '--proyecto', proyecto, '--conjunto', p.conjunto, ...(p.pieza === null ? [] : ['--pieza', p.pieza])]), p, mia,
    )
    const previas = this.d.previas?.(p, proyecto)
    if (previas) this.correr(this.arrancar(previas, proyecto), p, mia, hacer)
    else hacer()
    return { ok: true }
  }

  /** Sigue a un programa hasta que sale. `despues`: lo que va detrás si ha ido bien (sin él, se ha acabado). */
  private correr(h: ChildProcess, p: Peticion, mia: number, despues?: () => void): void {
    this.hijo = h
    this.poner(this.e)
    let hecho = false
    let fallo: string | null = null
    let errores = ''
    h.stderr!.setEncoding('utf8').on('data', (t: string) => { errores = (errores + t).slice(-4000) })
    createInterface({ input: h.stdout! }).on('line', (l) => {
      const x = this.vuelta === mia ? linea(l) : null
      if (!x) return
      if (objeto(x.hecho)) hecho = true
      else if (objeto(x.fallo)) fallo = texto(objeto(x.fallo)!.texto) ?? tr('resto.sim.noCalcula')
      else if (typeof x.fase === 'string') this.poner({ estado: { ...p, fase: x.fase.slice(0, 40), hecho: cuenta(x.hecho), total: cuenta(x.total) }, fallo: null })
    })
    const acabar = (codigo: number | string | null) => {
      if (this.vuelta !== mia) return
      this.hijo = null
      const bien = hecho && codigo === 0
      if (bien && despues) return despues()
      this.vuelta++
      if (!bien && errores) console.warn(`[talos] al generar una simulación: ${errores.trim()}`)
      this.poner({ estado: null, fallo: bien ? null : { ...p, texto: fallo ?? tr('resto.sim.cortado', { codigo: codigo === null ? '?' : String(codigo) }) } })
    }
    // Si deja algo suyo vivo al salir, fuera: si no, tendría cogida la salida y esto no acabaría nunca.
    h.once('exit', () => void pararGrupo(h, 0))
    h.once('error', (e) => acabar((e as NodeJS.ErrnoException).code ?? null))
    h.once('close', (codigo, senal) => acabar(codigo ?? senal))
  }

  /** Para lo que se esté generando; se resuelve cuando no queda nada suyo vivo. */
  cancelar(): Promise<void> {
    if (this.parando) return this.parando
    if (!this.e.estado) return Promise.resolve()
    const h = this.hijo
    this.vuelta++
    this.hijo = null
    this.parando = (h ? pararGrupo(h, this.d.plazoParar ?? 2000) : Promise.resolve()).then(() => {
      this.parando = null
      this.poner({ estado: null, fallo: null })
    })
    return this.parando
  }

  /** Al cambiar de proyecto o cerrar: lo mismo y, además, se olvida el último fallo y se deja de preguntar. */
  async parar(): Promise<void> {
    this.turno++
    await this.cancelar()
    await Promise.all([...this.vivos].map((h) => pararGrupo(h, this.d.plazoParar ?? 2000)))
    if (this.e.fallo) this.poner({ estado: null, fallo: null })
  }

  hayVivos(): boolean {
    return this.vivos.size > 0
  }

  /** Último recurso, al salir el proceso: nada queda vivo. */
  matar(): void {
    for (const h of this.vivos) void pararGrupo(h, 0)
  }
}
