// Lo que el lanzador guarda en la carpeta de datos de la aplicación: el historial de cada sesión (una línea por
// evento, numerada, para que la página recargada siga desde su número, §3) con su ficha, y los perfiles (§6).

import { appendFileSync, closeSync, fstatSync, mkdirSync, openSync, readdirSync, readFileSync, readSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import type { EstadoAgente, Evento, Perfil, Topes } from '../../src/api/agentes.ts'
import { escribirEntero, leerEditable, textoDeRoto } from './procesos.ts'
import { LIMITES, RE_UUID, validarPerfil } from './validar.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export interface FichaSesion {
  sesion: string
  proyecto: string
  agente: string
  cuenta: string
  perfil: Perfil
  modelo: string
  esfuerzo: string
  topes: Required<Topes>
  estado: EstadoAgente
  creada: number
  ultima: number
  /** Gasto estimado de la sesión: la suma de lo que ha ido subiendo `total_cost_usd` en cada respuesta. */
  coste: number
  /** El total que `claude` tiene guardado para la sesión: al retomar, su `total_cost_usd` sigue desde ahí (`medido.ts`, 2). */
  coste_claude: number
  /** ¿Existe ya la conversación para `claude`? Si se paró antes de empezarla, no se puede retomar: se empieza (5). */
  empezada?: boolean
  /** Vueltas (llamadas al modelo) de la sesión según el lanzador; falta en las fichas de antes del 9-12. */
  vueltas?: number
  /** Lo que sumó la respuesta más cara de la sesión (estima una llamada que no dijo su gasto); falta en las de antes. */
  mayor_respuesta?: number
  /**
   * El proceso de `claude` en marcha: el total con el que arrancó y si la cuenta está abierta (`respuestas` 1: puede estar
   * gastando algo que aún no ha dicho; se apunta antes de que pueda llamar a la API). Si la aplicación se cierra sin
   * verlo acabar, al volver una cuenta abierta se cierra con lo que quedaba de tope. null (o falta) sin proceso.
   */
  abierto?: { coste_claude: number; respuestas: number } | null
  /** La sesión es del motor de TALOS (su conversación está en `motor/<sesion>/` de los datos); falta en las de Claude Code. */
  motor?: 'talos'
  /** Motor: el modelo del último arranque no tiene precio en la lista; no se cuenta gasto en USD, solo vueltas. */
  sin_precio?: boolean
}

const esUsd = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 0

/**
 * Los números de una ficha, que está en un fichero que cualquiera puede tocar: lo que no se entiende nunca da presupuesto de
 * más. Un gasto o unas vueltas que no valen cuentan como el tope (no se sigue con la sesión); una base que no vale, como
 * 0 (la primera respuesta cuenta entera); un `abierto` que no se entiende, o que falta en una que quedó a mitad, como una
 * cuenta abierta. Sin topes que valgan no hay ficha.
 */
function conNumeros(f: FichaSesion): FichaSesion | null {
  const t = f.topes as Partial<Required<Topes>> | null | undefined
  if (!t || !esUsd(t.gasto_usd) || t.gasto_usd === 0 || t.gasto_usd > LIMITES.gastoMaxUsd || !Number.isInteger(t.vueltas) || t.vueltas! < 1 || t.vueltas! > LIMITES.vueltasMax) return null
  const coste = esUsd(f.coste) ? f.coste : t.gasto_usd
  // Lo que `claude` tiene guardado es parte de la cuenta: nunca más que ella (salvo el redondeo de sumar).
  const base = (v: unknown) => (esUsd(v) && v <= coste + 1e-6 ? v : 0)
  const ab = f.abierto as Partial<NonNullable<FichaSesion['abierto']>> | null | undefined
  return {
    ...f, coste, coste_claude: base(f.coste_claude),
    vueltas: f.vueltas === undefined ? 0 : Number.isInteger(f.vueltas) && f.vueltas >= 0 ? f.vueltas : t.vueltas!,
    mayor_respuesta: esUsd(f.mayor_respuesta) ? f.mayor_respuesta : 0,
    abierto: ab === null || (ab === undefined && !['trabajando', 'espera_permiso'].includes(f.estado)) ? null : { coste_claude: base(ab?.coste_claude), respuestas: ab?.respuestas === 0 ? 0 : 1 },
  }
}

const MAX_HISTORIAL_EVENTOS = 2000
const MAX_HISTORIAL_BYTES = 8 * 1024 * 1024
/** Tope del historial de una sesión (I3): al pasarlo, el agente se para y la sesión ya no sigue (se puede leer). */
export const MAX_SESION_BYTES = 256 * 1024 * 1024
/**
 * Al leer, una línea más larga se salta: no la ha escrito el lanzador, que se niega a apuntarla (sus eventos van
 * recortados; el mayor, la entrada de un permiso, no llega a 1 MiB). Así cada línea cabe en una lectura.
 */
const MAX_LINEA = MAX_HISTORIAL_BYTES
const TROZO = 1024 * 1024

const codigoDe = (e: unknown): unknown => (e as { code?: unknown } | null)?.code

/** El número de una línea del historial, o null si la línea está rota o no es un evento. */
function numeroDe(l: Buffer): number | null {
  try {
    const n = (JSON.parse(l.toString('utf8')) as { n?: unknown }).n
    return typeof n === 'number' && Number.isSafeInteger(n) ? n : null
  } catch {
    return null
  }
}

/** Las líneas de un fichero de la última a la primera, leídas por trozos desde el final (sin cargarlo entero). */
function* lineasDesdeElFinal(fd: number, tam: number, trozo: number): Generator<Buffer> {
  let fin = tam
  let resto = Buffer.alloc(0)
  while (fin > 0) {
    const ini = Math.max(0, fin - trozo)
    const b = Buffer.alloc(fin - ini)
    readSync(fd, b, 0, b.length, ini)
    fin = ini
    resto = resto.length > 0 ? Buffer.concat([b, resto]) : b
    let corte = resto.length
    for (let i = corte === 0 ? -1 : resto.lastIndexOf(0x0a, corte - 1); i >= 0; i = corte === 0 ? -1 : resto.lastIndexOf(0x0a, corte - 1)) {
      yield resto.subarray(i + 1, corte)
      corte = i
    }
    resto = resto.subarray(0, corte)
    if (resto.length > MAX_LINEA) resto = Buffer.alloc(0)
  }
  if (resto.length > 0) yield resto
}

/** Un evento que ya tiene número pero no se pudo apuntar (disco lleno, sin permiso…): se entrega igualmente. */
export class NoGuardado extends Error {
  readonly evento: Evento
  constructor(evento: Evento, causa: unknown) {
    super(`event ${evento.n} of ${evento.sesion} could not be saved`, { cause: causa })
    this.evento = evento
  }
}

export class Historial {
  private readonly dir: string
  private readonly ultimos = new Map<string, number>()
  /** Sesiones cuya última escritura falló: puede haber quedado media línea, así que la siguiente empieza en otra. */
  private readonly rotas = new Set<string>()
  /** Bytes del historial de cada sesión ya abierta (para el tope). */
  private readonly tamanos = new Map<string, number>()
  private readonly tope: number
  private readonly trozo: number
  constructor(dir: string, o: { topeBytes?: number; trozo?: number } = {}) {
    this.dir = dir
    this.tope = o.topeBytes ?? MAX_SESION_BYTES
    this.trozo = o.trozo ?? TROZO
    mkdirSync(dir, { recursive: true, mode: 0o700 })
  }

  private ruta(sesion: string, ext: 'jsonl' | 'json'): string {
    if (!RE_UUID.test(sesion)) throw new Error('invalid session')
    return join(this.dir, `${sesion}.${ext}`)
  }

  ficha(sesion: string): FichaSesion | null {
    try {
      const f = JSON.parse(readFileSync(this.ruta(sesion, 'json'), 'utf8')) as FichaSesion
      if (f.sesion !== sesion || !validarPerfil(f.perfil).ok) return null
      return conNumeros(f)
    } catch {
      return null
    }
  }

  guardarFicha(f: FichaSesion): void {
    escribirEntero(this.ruta(f.sesion, 'json'), `${JSON.stringify(f)}\n`)
  }

  /** Solo para una sesión que no llegó a arrancar. */
  borrar(sesion: string): void {
    rmSync(this.ruta(sesion, 'json'), { force: true })
    rmSync(this.ruta(sesion, 'jsonl'), { force: true })
    this.ultimos.delete(sesion)
    this.tamanos.delete(sesion)
  }

  /**
   * El último número usado en la sesión (0 si no hay fichero). Se lee una vez, desde el final y por trozos: un
   * historial de cualquier tamaño (I3). Si el fichero está pero no se puede leer, lanza: con 0 la numeración volvería
   * a empezar.
   */
  private ultimo(sesion: string): number {
    const enMemoria = this.ultimos.get(sesion)
    if (enMemoria !== undefined) return enMemoria
    let fd: number
    try {
      fd = openSync(this.ruta(sesion, 'jsonl'), 'r')
    } catch (e) {
      if (codigoDe(e) !== 'ENOENT') throw e
      this.ultimos.set(sesion, 0)
      this.tamanos.set(sesion, 0)
      return 0
    }
    let n = 0
    try {
      const tam = fstatSync(fd).size
      this.tamanos.set(sesion, tam)
      // Acaba a media línea (la aplicación murió escribiendo): la siguiente no se puede pegar a ella.
      const ultimoByte = Buffer.alloc(1)
      if (tam > 0 && readSync(fd, ultimoByte, 0, 1, tam - 1) === 1 && ultimoByte[0] !== 0x0a) this.rotas.add(sesion)
      for (const l of lineasDesdeElFinal(fd, tam, this.trozo)) {
        const v = numeroDe(l)
        if (v !== null) {
          n = v
          break
        }
        // línea rota (corte a mitad): se mira la anterior
      }
    } finally {
      closeSync(fd)
    }
    this.ultimos.set(sesion, n)
    return n
  }

  /** ¿Ha llegado el historial de la sesión a su tope? Lanza si no se puede leer (como `ultimo`). */
  lleno(sesion: string): boolean {
    this.ultimo(sesion)
    return (this.tamanos.get(sesion) ?? 0) >= this.tope
  }

  /** El tope de cada historial, en MiB (para decirlo). */
  get topeMiB(): number {
    return Math.round(this.tope / (1024 * 1024))
  }

  /**
   * Apunta un evento con el siguiente número de su sesión y lo devuelve entero. Si no se puede apuntar, lanza
   * `NoGuardado` con el evento ya numerado: el número se gasta igual, así que nunca se repite.
   */
  anadir<E extends Omit<Evento, 'n'>>(ev: E): E & { n: number } {
    const ruta = this.ruta(ev.sesion, 'jsonl')
    const n = this.ultimo(ev.sesion) + 1
    const completo = { ...ev, n }
    this.ultimos.set(ev.sesion, n)
    try {
      const linea = `${this.rotas.has(ev.sesion) ? '\n' : ''}${JSON.stringify(completo)}\n`
      const bytes = Buffer.byteLength(linea)
      if (bytes > MAX_LINEA) throw new Error(`the event is ${bytes} bytes: it would be skipped when read`)
      appendFileSync(ruta, linea, { mode: 0o600 })
      this.rotas.delete(ev.sesion)
      this.tamanos.set(ev.sesion, (this.tamanos.get(ev.sesion) ?? 0) + bytes)
    } catch (e) {
      this.rotas.add(ev.sesion)
      throw new NoGuardado(completo as unknown as Evento, e)
    }
    return completo
  }

  /**
   * Eventos con número ≥ `desde`, en orden; como mucho unos 2000 u 8 MiB por vez (`mas` dice si quedan). Se lee por
   * trozos, sin cargar el fichero entero (I3); si el fichero está pero no se puede leer, lanza (no es «vacío»).
   */
  leer(sesion: string, desde: number): { eventos: Evento[]; siguiente: number; mas: boolean } | null {
    let fd: number
    try {
      fd = openSync(this.ruta(sesion, 'jsonl'), 'r')
    } catch (e) {
      if (codigoDe(e) !== 'ENOENT') throw e
      return this.ficha(sesion) ? { eventos: [], siguiente: Math.max(desde, 1), mas: false } : null
    }
    const eventos: Evento[] = []
    let bytes = 0
    let mas = false
    /** Mira una línea; false si ya no caben más. */
    const mirar = (l: Buffer): boolean => {
      if (l.length === 0) return true
      // El número va al final de cada línea: las de antes de `desde` se saltan sin leerlas enteras.
      const cola = /"n":(\d+)\}$/.exec(l.subarray(Math.max(0, l.length - 32)).toString('latin1'))
      if (cola && Number(cola[1]) < desde) return true
      let e: Evento
      try {
        e = JSON.parse(l.toString('utf8')) as Evento
      } catch {
        return true
      }
      if (typeof e.n !== 'number' || e.n < desde) return true
      if (eventos.length >= MAX_HISTORIAL_EVENTOS || bytes + l.length > MAX_HISTORIAL_BYTES) {
        mas = true
        return false
      }
      eventos.push(e)
      bytes += l.length
      return true
    }
    try {
      const b = Buffer.alloc(this.trozo)
      let resto = Buffer.alloc(0)
      let saltando = false
      let pos = 0
      fuera: for (;;) {
        const leidos = readSync(fd, b, 0, b.length, pos)
        if (leidos === 0) break
        pos += leidos
        const datos = resto.length > 0 ? Buffer.concat([resto, b.subarray(0, leidos)]) : b.subarray(0, leidos)
        let ini = 0
        for (let i = datos.indexOf(0x0a); i >= 0; i = datos.indexOf(0x0a, ini)) {
          const l = datos.subarray(ini, i)
          ini = i + 1
          if (saltando) saltando = false
          else if (!mirar(l)) break fuera
        }
        resto = Buffer.from(datos.subarray(ini))
        if (resto.length > MAX_LINEA) {
          resto = Buffer.alloc(0)
          saltando = true
        }
      }
      if (!mas && !saltando) mirar(resto)
    } finally {
      closeSync(fd)
    }
    const siguiente = eventos.length > 0 ? eventos.at(-1)!.n + 1 : Math.max(desde, 1)
    return { eventos, siguiente, mas }
  }

  /** Las sesiones guardadas de un proyecto, la más reciente primero. */
  listar(proyecto: string): FichaSesion[] {
    let nombres: string[]
    try {
      nombres = readdirSync(this.dir).filter((n) => n.endsWith('.json'))
    } catch {
      return []
    }
    const r: FichaSesion[] = []
    for (const n of nombres) {
      const s = n.slice(0, -5)
      if (!RE_UUID.test(s)) continue
      const f = this.ficha(s)
      if (f && f.proyecto === proyecto) r.push(f)
    }
    return r.sort((a, b) => b.ultima - a.ultima).slice(0, 200)
  }
}

const FORMATO_PERFILES = 'talos-perfiles/1'
const MAX_PERFILES = 200

export class Perfiles {
  private readonly ruta: string
  constructor(ruta: string) {
    this.ruta = ruta
  }

  listar(): Perfil[] {
    const l = leerEditable(this.ruta, FORMATO_PERFILES, 'perfiles')
    if (l.estado !== 'ok') return []
    return l.lista.flatMap((p) => {
      const v = validarPerfil(p)
      return v.ok ? [v.perfil] : []
    })
  }

  obtener(nombre: string): Perfil | null {
    return this.listar().find((p) => p.nombre === nombre) ?? null
  }

  /**
   * `perfiles.json` tal cual para escribir encima: lo que esta versión no entiende (una función nueva, campos de más)
   * se conserva (I4). Si no se puede leer, no se escribe: se aparta una copia y se dice.
   */
  private paraEscribir(): { json: Record<string, unknown>; perfiles: unknown[] } | { error: string; codigo: 'interno' } {
    const l = leerEditable(this.ruta, FORMATO_PERFILES, 'perfiles')
    if (l.estado === 'roto') return { error: textoDeRoto(this.ruta), codigo: 'interno' }
    return l.estado === 'ok' ? { json: l.json, perfiles: l.lista } : { json: {}, perfiles: [] }
  }

  guardar(p: Perfil): boolean | { error: string; codigo: 'interno' | 'mensaje_no_valido' } {
    const f = this.paraEscribir()
    if ('error' in f) return f
    const nombreDe = (x: unknown) => (x as { nombre?: unknown } | null)?.nombre
    if (f.perfiles.some((x) => nombreDe(x) === p.nombre && !validarPerfil(x).ok)) {
      return { error: tr('resto.perfilRaro', { nombre: p.nombre }), codigo: 'mensaje_no_valido' }
    }
    const resto = f.perfiles.filter((x) => nombreDe(x) !== p.nombre)
    if (resto.length >= MAX_PERFILES) return false
    escribirEntero(this.ruta, `${JSON.stringify({ ...f.json, formato: FORMATO_PERFILES, perfiles: [...resto, p] }, null, 1)}\n`)
    return true
  }

  borrar(nombre: string): boolean | { error: string; codigo: 'interno' } {
    const f = this.paraEscribir()
    if ('error' in f) return f
    // Solo se borra lo que esta versión entiende (lo que la persona ve en la lista).
    const quedan = f.perfiles.filter((x) => !((x as { nombre?: unknown } | null)?.nombre === nombre && validarPerfil(x).ok))
    if (quedan.length === f.perfiles.length) return false
    escribirEntero(this.ruta, `${JSON.stringify({ ...f.json, formato: FORMATO_PERFILES, perfiles: quedan }, null, 1)}\n`)
    return true
  }
}
