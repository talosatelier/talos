// Cuentas (§7). `suscripcion`: una carpeta de configuración de Claude Code con la sesión ya iniciada por la persona
// con el programa de Anthropic (la de siempre, por defecto); la aplicación no ve, no guarda y no pasa ninguna
// credencial ni token de sesión. `clave_api`: guardada cifrada con el almacén del sistema (Electron `safeStorage`) y
// pasada solo en el entorno de ese agente. `proveedor` (MOTOR.md §1): una cuenta de un proveedor de la lista fija
// (`proveedores.json`), con su clave cifrada igual, comprobada antes de guardarla; la usa el motor de TALOS. La suscripción
// no sirve para el motor y no se ofrece para lanzar. A la página nunca vuelve una clave.

import { randomBytes } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { isAbsolute, join } from 'node:path'
import type { CuentaDeLista } from '../../src/api/agentes.ts'
import type { Cuenta } from './perfil.ts'
import { checkAccount, comprobarCuenta, modelIdPattern, proveedor, redDeVerdad, resolver, type Cabecera, type Comprobado, type Opciones, type Precio, type Protocolo, type Red } from './proveedores.ts'
import { escribirEntero, leerEditable, textoDeRoto } from './procesos.ts'
import { t } from '../../src/idioma/idioma.ts'

/** El cifrado del sistema. Si no hay almacén seguro (`disponible()` falso), no se guarda ninguna clave. */
export interface Cifrador {
  disponible(): boolean
  cifrar(texto: string): Buffer
  descifrar(datos: Buffer): string
}

export type CuentaGuardada =
  | {
      id: string
      nombre: string
      tipo: 'suscripcion'
      /** Solo suscripción: otra carpeta de configuración (la pone la persona en `cuentas.json`, no la página). */
      carpeta?: string | null
    }
  /** La de antes de MOTOR.md: una clave de Anthropic. Se lee como `proveedor: anthropic` y no se reescribe. */
  | { id: string; nombre: string; tipo: 'clave_api' }
  /**
   * MOTOR.md §1: una cuenta de un proveedor de la lista fija. La URL no se guarda (sale de la lista), salvo la que da la persona en
   * `compatible` y en los del equipo. `comprobada`: el proveedor aceptó la clave al guardarla; false si no tiene llamada para eso.
   */
  | { id: string; nombre: string; tipo: 'proveedor'; proveedor: string; modelo: string; opciones?: Opciones; comprobada: boolean }

/** Una cuenta para la página: nada secreto. `para_lanzar` falso: la sesión de Claude Code no sirve para el motor de TALOS. */
export type CuentaParaPagina = CuentaDeLista

/** Lo que el motor necesita de una cuenta (MOTOR.md §3, `empezar.proveedor` y `clave`). */
export interface ParaElMotor {
  proveedor: { id: string; protocolo: Protocolo; url: string; modelo: string; contexto: number | null; imagenes: boolean | null; precio_usd_mtok: Precio; cabecera: Cabecera }
  clave: string | null
}

export interface EntradaCuenta { nombre: string; proveedor: string; modelo: string; clave?: string; opciones?: Opciones }

export interface Uso {
  limite: { utilizacion: number | null; se_reinicia: number | null; ventana: string | null; estado: string | null; visto: number } | null
  gasto_estimado_usd: number
}

const FORMATO = 'talos-cuentas/1'
/** En el idioma de ahora: se dice cuando se pide guardar. */
const sinAlmacen = (): string => t('cuentasLanzador.sinAlmacen')
/** En el idioma de ahora: por qué la suscripción no sirve para el motor. */
export const notaSuscripcion = (): string => t('cuentasLanzador.notaSuscripcion')
/** La suscripción de Claude Code: su nombre se lee en el idioma de ahora. */
export const POR_DEFECTO: CuentaGuardada = { id: 'suscripcion', get nombre() { return t('cuentasLanzador.suscripcion') }, tipo: 'suscripcion', carpeta: null }

export class Cuentas {
  private readonly dir: string
  private readonly cifrador: Cifrador | null
  private readonly usos = new Map<string, Uso>()
  readonly red: Red
  /** `red`: la de verdad, salvo en las pruebas (un servidor de pega en el equipo). */
  constructor(dir: string, cifrador: Cifrador | null, red: Red = redDeVerdad()) {
    this.dir = dir
    this.cifrador = cifrador
    this.red = red
  }

  private get ruta(): string {
    return join(this.dir, 'cuentas.json')
  }

  /** Las que tienen forma de cuenta: con un id y un nombre. */
  private conForma(): (Record<string, unknown> & { id: string; nombre: string })[] {
    const l = leerEditable(this.ruta, FORMATO, 'cuentas')
    if (l.estado !== 'ok') return []
    return l.lista.filter((c): c is Record<string, unknown> & { id: string; nombre: string } => {
      const o = c as { id?: unknown; nombre?: unknown } | null
      return typeof o?.id === 'string' && /^[a-z0-9][a-z0-9_-]{0,39}$/.test(o.id) && o.id !== POR_DEFECTO.id && typeof o.nombre === 'string'
    })
  }

  private guardadas(): CuentaGuardada[] {
    return this.conForma().filter((o): o is CuentaGuardada & Record<string, unknown> => {
      if (o.tipo === 'clave_api') return true
      if (o.tipo === 'proveedor') return this.porQueNoSirve(o) === null
      return o.tipo === 'suscripcion' && (o.carpeta === undefined || o.carpeta === null || (typeof o.carpeta === 'string' && isAbsolute(o.carpeta)))
    })
  }

  /** Una cuenta de proveedor se usa solo si esta versión la entiende entera y tiene su clave. null: sirve; si no, por qué no. */
  private porQueNoSirve(o: Record<string, unknown> & { id: string }): string | null {
    if (typeof o.proveedor === 'string' && !proveedor(o.proveedor)) return t('cuentas.fila.desconocido', { proveedor: o.proveedor })
    const noSeEntiende = t('cuentasLanzador.noSeEntiende')
    if (typeof o.proveedor !== 'string' || typeof o.modelo !== 'string' || !modelIdPattern(o.proveedor).test(o.modelo) || typeof o.comprobada !== 'boolean') return noSeEntiende
    if (o.opciones !== undefined && (o.opciones === null || typeof o.opciones !== 'object' || Array.isArray(o.opciones))) return noSeEntiende
    const op = o.opciones as Record<string, unknown> | undefined
    if (op && Object.values(op).some((v) => typeof v !== 'string')) return noSeEntiende
    const d = resolver(o.proveedor, existsSync(this.rutaClave(o.id)) ? 'clave-guardada' : undefined, op as Opciones | undefined)
    return !('error' in d) ? null : d.falta === 'clave' ? t('cuentasLanzador.sinSuClave') : noSeEntiende
  }

  /** Las de un proveedor que no se pueden usar: se enseñan con su motivo (`nota`) y se pueden borrar. */
  private noSirven(): CuentaParaPagina[] {
    return this.conForma().flatMap((o): CuentaParaPagina[] => {
      const nota = o.tipo === 'proveedor' ? this.porQueNoSirve(o) : null
      if (nota === null) return []
      return [{ id: o.id, nombre: o.nombre, tipo: 'proveedor', proveedor: typeof o.proveedor === 'string' ? o.proveedor : null, modelo: typeof o.modelo === 'string' ? o.modelo : null, para_lanzar: false, comprobada: null, nota }]
    })
  }

  /** Por qué no se puede usar esa cuenta, si está guardada y no se puede; si no, null. */
  motivo(id: string): string | null {
    return this.noSirven().find((c) => c.id === id)?.nota ?? null
  }

  /**
   * `cuentas.json` tal cual para escribir encima: lo que esta versión no entiende (otros tipos de cuenta, campos de
   * más) se conserva (I4). Si no se puede leer, no se escribe: se aparta una copia y se dice.
   */
  private paraEscribir(): { json: Record<string, unknown>; cuentas: unknown[] } | { error: string } {
    const l = leerEditable(this.ruta, FORMATO, 'cuentas')
    if (l.estado === 'roto') return { error: textoDeRoto(this.ruta) }
    return l.estado === 'ok' ? { json: l.json, cuentas: l.lista } : { json: {}, cuentas: [] }
  }

  /** Si `cuentas.json` no se puede leer, lo que se le dice a la persona (y se aparta una copia); si no, null. */
  problema(): string | null {
    return leerEditable(this.ruta, FORMATO, 'cuentas').estado === 'roto' ? textoDeRoto(this.ruta) : null
  }

  /**
   * Las cuentas, sin nada secreto. La de siempre va primero, pero no sirve para lanzar: el motor de TALOS no puede usar la
   * suscripción de Claude (MOTOR.md §1); quien quiera usarla conecta Claude Code a TALOS («Usar TALOS desde tu agente»).
   * Al final, las que no se pueden usar, con su motivo.
   */
  listar(): CuentaParaPagina[] {
    return [...[POR_DEFECTO, ...this.guardadas()].map((c): CuentaParaPagina => {
      if (c.tipo === 'suscripcion') return { id: c.id, nombre: c.nombre, tipo: c.tipo, proveedor: null, modelo: null, para_lanzar: false, comprobada: null, nota: notaSuscripcion() }
      if (c.tipo === 'clave_api') return { id: c.id, nombre: c.nombre, tipo: c.tipo, proveedor: 'anthropic', modelo: null, para_lanzar: true, comprobada: null }
      return { id: c.id, nombre: c.nombre, tipo: c.tipo, proveedor: c.proveedor, modelo: c.modelo, para_lanzar: true, comprobada: c.comprobada }
    }), ...this.noSirven()]
  }

  obtener(id: string): CuentaGuardada | null {
    if (id === POR_DEFECTO.id) return POR_DEFECTO
    return this.guardadas().find((c) => c.id === id) ?? null
  }

  /** Lo que el lanzador pone en el entorno de un agente de esa cuenta. */
  paraLanzar(id: string): Cuenta | { error: 'no_existe' | 'sin_sesion'; texto: string } {
    const c = this.obtener(id)
    if (!c) return { error: 'no_existe', texto: this.problema() ?? t('lz.cuentaNoExiste') }
    if (c.tipo === 'suscripcion') return { tipo: 'suscripcion', carpeta: c.carpeta ?? null }
    if (c.tipo === 'proveedor') return { error: 'no_existe', texto: t('cuentasLanzador.delMotor', { nombre: c.nombre }) }
    const clave = this.leerClave(c.id)
    if (clave === null) return { error: 'sin_sesion', texto: t('cuentasLanzador.claveApiIlegible') }
    return { tipo: 'clave_api', clave }
  }

  /**
   * Lo que el motor necesita para hablar con el proveedor de esa cuenta (MOTOR.md §3). La clave de hoy (`clave_api`) es de
   * Anthropic, con el primer modelo de su lista. null si la cuenta no existe o es la suscripción; `error` con `codigo`
   * `sin_sesion` si falta su clave o no se puede leer, y `mensaje_no_valido` si la cuenta no casa con la lista.
   */
  paraElMotor(id: string): ParaElMotor | { error: string; codigo: 'sin_sesion' | 'mensaje_no_valido' } | null {
    const c = this.obtener(id)
    if (!c || c.tipo === 'suscripcion') return null
    const prov = c.tipo === 'clave_api' ? 'anthropic' : c.proveedor
    const conClave = existsSync(this.rutaClave(c.id))
    const clave = conClave ? this.leerClave(c.id) : null
    if (conClave && clave === null) return { error: t('cuentasLanzador.claveIlegible'), codigo: 'sin_sesion' }
    const d = resolver(prov, clave ?? undefined, c.tipo === 'proveedor' ? c.opciones : undefined)
    if ('error' in d) return { error: d.error, codigo: clave === null && d.falta === 'clave' ? 'sin_sesion' : 'mensaje_no_valido' }
    const modelo = c.tipo === 'proveedor' ? c.modelo : (d.proveedor.modelos[0]?.id ?? null)
    const m = d.proveedor.modelos.find((x) => x.id === modelo)
    return {
      proveedor: { id: prov, protocolo: d.protocolo, url: d.url, modelo: modelo ?? '', contexto: m?.contexto ?? null, imagenes: m?.imagenes ?? null, precio_usd_mtok: m?.precio_usd_mtok ?? { entrada: null, salida: null, cache_leida: null }, cabecera: d.cabecera },
      clave,
    }
  }

  /** `cuenta.comprobar`: no guarda nada. */
  comprobar(proveedor: string, clave: string | undefined, opciones: Opciones | undefined): Promise<Comprobado | { error: string }> {
    return comprobarCuenta(proveedor, clave, opciones, this.red)
  }

  /**
   * `cuenta.guardar` con proveedor (MOTOR.md §1, D-230): antes de guardar se comprueba la clave con la llamada barata del proveedor.
   * Se guarda si la acepta, o si ese proveedor no tiene llamada para comprobarla (y la cuenta queda marcada `comprobada: false`).
   * Si la rechaza, no contesta o contesta raro, no se guarda nada. La clave, cifrada aparte; sin almacén seguro, no se guarda.
   */
  async guardarCuenta(e: EntradaCuenta): Promise<{ cuenta: CuentaParaPagina; comprobacion: Comprobado } | { error: string; codigo: 'mensaje_no_valido' | 'sin_almacen' | 'no_vale' | 'interno'; comprobacion?: Comprobado }> {
    const d = resolver(e.proveedor, e.clave, e.opciones)
    if ('error' in d) return { error: d.error, codigo: 'mensaje_no_valido' }
    if (e.clave && !this.cifrador?.disponible()) return { error: sinAlmacen(), codigo: 'sin_almacen' }
    if (this.problema()) return { error: this.problema()!, codigo: 'interno' }
    const c = await checkAccount(e.proveedor, e.clave, e.opciones, this.red)
    if ('error' in c) return { error: c.error, codigo: 'mensaje_no_valido' }
    const { checked: r, opciones } = c
    if (r.vale === false) return { error: t('cuentasLanzador.noSeGuarda', { texto: r.texto }), codigo: 'no_vale', comprobacion: r }
    if (r.vale === null && r.motivo !== 'sin_llamada') return { error: t('cuentasLanzador.noSeGuardaSinComprobar', { texto: r.texto }), codigo: 'no_vale', comprobacion: r }
    const f = this.paraEscribir()
    if ('error' in f) return { error: f.error, codigo: 'interno' }
    const id = `cta_${randomBytes(4).toString('hex')}`
    const cuenta: CuentaGuardada = { id, nombre: e.nombre, tipo: 'proveedor', proveedor: e.proveedor, modelo: e.modelo, ...(Object.keys(opciones).length ? { opciones } : {}), comprobada: r.vale === true }
    this.anadir(f, cuenta, e.clave)
    return { cuenta: this.listar().find((c) => c.id === id)!, comprobacion: r }
  }

  /**
   * La cuenta y su clave cifrada, las dos o ninguna: si algo falla (disco lleno), no queda la clave sin su cuenta. Si la aplicación
   * muere justo en medio, queda cifrada en el disco, y ahí se deja: al arrancar no se borra ninguna, porque la que parece suelta
   * puede ser de un `cuentas.json` que la persona ha apartado para arreglarlo (K8-1).
   */
  private anadir(f: { json: Record<string, unknown>; cuentas: unknown[] }, cuenta: CuentaGuardada, clave: string | undefined): void {
    try {
      if (clave) {
        mkdirSync(join(this.dir, 'claves'), { recursive: true, mode: 0o700 })
        writeFileSync(this.rutaClave(cuenta.id), this.cifrador!.cifrar(clave), { mode: 0o600 })
      }
      escribirEntero(this.ruta, `${JSON.stringify({ ...f.json, formato: FORMATO, cuentas: [...f.cuentas, cuenta] }, null, 1)}\n`)
    } catch (x) {
      rmSync(this.rutaClave(cuenta.id), { force: true })
      throw x
    }
  }

  /** ¿Se puede borrar desde la página? Todas menos la suscripción. */
  sePuedeBorrar(id: string): boolean {
    const c = this.obtener(id)
    return c ? c.tipo !== 'suscripcion' : this.motivo(id) !== null
  }

  private rutaClave(id: string): string {
    return join(this.dir, 'claves', `${id}.bin`)
  }

  private leerClave(id: string): string | null {
    if (!this.cifrador?.disponible()) return null
    try {
      return this.cifrador.descifrar(readFileSync(this.rutaClave(id)))
    } catch {
      return null
    }
  }

  /** Guarda una clave de API cifrada. Sin almacén seguro del sistema, no se guarda (ni en claro ni con clave fija). */
  guardarClave(nombre: string, clave: string): { id: string } | { error: string } {
    if (!this.cifrador?.disponible()) return { error: sinAlmacen() }
    const f = this.paraEscribir()
    if ('error' in f) return f
    const id = `api_${randomBytes(4).toString('hex')}`
    this.anadir(f, { id, nombre, tipo: 'clave_api' }, clave)
    return { id }
  }

  borrar(id: string): boolean | { error: string } {
    const f = this.paraEscribir()
    if ('error' in f) return f
    if (!this.sePuedeBorrar(id)) return false
    // Primero la clave: si no se puede quitar, la cuenta sigue en la lista y se dice; nunca una clave que ya no se ve.
    try {
      rmSync(this.rutaClave(id), { force: true })
    } catch (e) {
      console.error('launcher: the encrypted key of an account is not removed', e)
      return { error: t('cuentasLanzador.claveNoQuitada') }
    }
    const quedan = f.cuentas.filter((c) => (c as { id?: unknown } | null)?.id !== id)
    escribirEntero(this.ruta, `${JSON.stringify({ ...f.json, formato: FORMATO, cuentas: quedan }, null, 1)}\n`)
    return true
  }

  apuntarLimite(id: string, l: Omit<NonNullable<Uso['limite']>, 'visto'>, ahora: number): void {
    const u = this.uso(id)
    this.usos.set(id, { ...u, limite: { ...l, visto: ahora } })
  }

  apuntarGasto(id: string, usd: number): void {
    if (!(usd > 0)) return
    const u = this.uso(id)
    this.usos.set(id, { ...u, gasto_estimado_usd: u.gasto_estimado_usd + usd })
  }

  /** Lo último que dijo el flujo de esa cuenta (`cuenta.limite`) y lo gastado (estimado) desde que arrancó la app. */
  uso(id: string): Uso {
    return this.usos.get(id) ?? { limite: null, gasto_estimado_usd: 0 }
  }
}
