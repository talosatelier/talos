// La sesión en disco (MOTOR.md §4): cada mensaje del modelo, de las herramientas y de la persona, una línea en
// `datos/sesion.jsonl`. Cada línea se escribe con el fichero entero en `sesion.jsonl.parcial` y se renombra encima: si el motor
// cae a mitad, queda la versión anterior entera. `retomar` la lee y rehace la conversación; las llamadas que se quedaron sin
// resultado (cayó a mitad de una herramienta) se cierran con un error que lo dice, y ese cierre se escribe al retomar.

import { closeSync, fsyncSync, mkdirSync, openSync, readFileSync, renameSync, writeSync } from 'node:fs'
import { join } from 'node:path'
import type { Mensaje } from './conversacion.ts'
import type { Tokens } from './protocolo.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export const FORMATO_SESION = 'talos-motor-sesion/1'
export const FICHERO_SESION = 'sesion.jsonl'

export type Linea =
  | { t: number; tipo: 'cabecera'; formato: typeof FORMATO_SESION; sesion: string; modelo: string; protocolo: string }
  | { t: number; tipo: 'mensaje'; m: Mensaje }
  /** `loose_thinking`: what the server left inside the text and has been taken out of the answer. Kept here, it never goes back to the model from here. */
  | { t: number; tipo: 'llamada'; tokens: Tokens; coste_usd: number | null; sin_uso: boolean; loose_thinking?: string }
  | { t: number; tipo: 'fin'; como: string }

export class Sesion {
  private contenido = ''
  readonly ruta: string

  constructor(datos: string) {
    mkdirSync(datos, { recursive: true, mode: 0o700 })
    this.ruta = join(datos, FICHERO_SESION)
  }

  /** Lo que ya había (al retomar), para seguir escribiendo detrás. */
  seguirDe(contenido: string): void {
    this.contenido = contenido.endsWith('\n') || contenido === '' ? contenido : `${contenido}\n`
  }

  apuntar(l: Linea): void {
    const nuevo = `${this.contenido}${JSON.stringify(l)}\n`
    const tmp = `${this.ruta}.parcial`
    const fd = openSync(tmp, 'w', 0o600)
    try {
      const b = Buffer.from(nuevo)
      let hecho = 0
      while (hecho < b.length) hecho += writeSync(fd, b, hecho, b.length - hecho)
      fsyncSync(fd)
    } finally {
      closeSync(fd)
    }
    renameSync(tmp, this.ruta)
    this.contenido = nuevo
  }
}

const objeto = (v: unknown): Record<string, unknown> | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)

/** ¿Tiene la forma de un mensaje? Lo justo para no romper al rehacer la conversación. */
function mensajeValido(v: unknown): v is Mensaje {
  const m = objeto(v)
  if (!m) return false
  const partes = (p: unknown) => Array.isArray(p) && p.every((x) => typeof objeto(x)?.texto === 'string' || typeof objeto(objeto(x)?.imagen)?.ruta === 'string')
  if (m.rol === 'persona') return partes(m.partes)
  if (m.rol === 'modelo') return typeof m.texto === 'string' && (m.protocolo === 'anthropic' || m.protocolo === 'openai') && Array.isArray(m.llamadas) && m.llamadas.every((l) => typeof objeto(l)?.id === 'string' && typeof objeto(l)?.nombre === 'string')
  if (m.rol === 'herramientas') return Array.isArray(m.resultados) && m.resultados.every((r) => typeof objeto(r)?.id === 'string' && typeof objeto(r)?.texto === 'string' && Array.isArray(objeto(r)?.imagenes)) && partes(m.partes)
  return false
}

export interface Leida {
  contenido: string
  mensajes: Mensaje[]
  gasto: number
  vueltas: number
  /** Líneas que no se han entendido (se dejan en el fichero y se dice cuántas). */
  raras: number
  /**
   * El cierre de las llamadas del último mensaje del modelo, si se quedaron sin resultado (no va en `mensajes`): quien retoma lo
   * escribe en la sesión, para que en la siguiente apertura siga justo detrás de su llamada.
   */
  cierre: Mensaje | null
  /**
   * Lo que dijo el proveedor que ocupaba la conversación en la última llamada que trajo un mensaje del modelo, y hasta qué
   * mensaje cubre (sin incluirlo): al retomar se parte de ahí y solo se estima lo de detrás.
   */
  ultimoUso: { tokens: Tokens; cubreHasta: number } | null
}

const cuenta = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 0
function tokensQueValen(v: unknown): Tokens | null {
  const t = objeto(v)
  if (!t || !cuenta(t.entrada) || !cuenta(t.salida) || !cuenta(t.cache_leida) || !cuenta(t.cache_creada)) return null
  return { entrada: t.entrada, salida: t.salida, cache_leida: t.cache_leida, cache_creada: t.cache_creada }
}

const cortadas = (llamadas: { id: string; nombre: string }[]): Mensaje => ({
  rol: 'herramientas', partes: [],
  resultados: llamadas.map((l) => ({ id: l.id, nombre: l.nombre, error: true, texto: 'The session was cut off before this tool finished: it is not known whether it was done. Check the state before repeating it.', imagenes: [] })),
})

/** Lee la sesión para retomarla. Error (texto) si no está o es de otra sesión. */
export function leerSesion(datos: string, sesion: string): Leida | { error: string } {
  let contenido: string
  try {
    contenido = readFileSync(join(datos, FICHERO_SESION), 'utf8')
  } catch {
    return { error: tr('motor.sesion.noHay') }
  }
  const mensajes: Mensaje[] = []
  let gasto = 0
  let vueltas = 0
  let raras = 0
  let cabecera = false
  // Los tokens de una línea `llamada` valen para el mensaje del modelo que va justo detrás (lo cobrado a medias no lleva).
  let previa: Tokens | null = null
  let uso: { tokens: Tokens; modelo: Mensaje } | null = null
  for (const l of contenido.split('\n')) {
    if (l.trim() === '') continue
    let o: Record<string, unknown> | null
    try {
      o = objeto(JSON.parse(l))
    } catch {
      o = null
    }
    if (!o) {
      raras++
      previa = null
      continue
    }
    const tokensDeAntes = previa
    previa = null
    if (o.tipo === 'cabecera') {
      if (o.formato !== FORMATO_SESION || o.sesion !== sesion) return { error: tr('motor.sesion.otra') }
      cabecera = true
    } else if (o.tipo === 'mensaje' && mensajeValido(o.m)) {
      mensajes.push(o.m)
      if (tokensDeAntes && o.m.rol === 'modelo') uso = { tokens: tokensDeAntes, modelo: o.m }
    } else if (o.tipo === 'llamada') {
      vueltas++
      if (typeof o.coste_usd === 'number') gasto += o.coste_usd
      previa = tokensQueValen(o.tokens)
    } else if (o.tipo !== 'fin') raras++
  }
  if (!cabecera) return { error: tr('motor.sesion.sinCabecera') }
  // Llamadas sin resultado detrás: se cayó a mitad (o una sesión de antes quedó así). Se cierran para que la conversación siga
  // siendo válida; las de en medio, aquí cada vez; las del final, quien retoma las escribe.
  let cierre: Mensaje | null = null
  for (let i = 0; i < mensajes.length; i++) {
    const m = mensajes[i]!
    if (m.rol !== 'modelo' || m.llamadas.length === 0 || mensajes[i + 1]?.rol === 'herramientas') continue
    if (i === mensajes.length - 1) cierre = cortadas(m.llamadas)
    else mensajes.splice(i + 1, 0, cortadas(m.llamadas))
  }
  const ultimoUso = uso ? { tokens: uso.tokens, cubreHasta: mensajes.indexOf(uso.modelo) + 1 } : null
  return { contenido, mensajes, gasto, vueltas, raras, cierre, ultimoUso }
}
