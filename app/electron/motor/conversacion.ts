// La conversación en una forma propia, que no es la de ningún proveedor, y su paso a la API de mensajes de Anthropic o a chat
// completions (OpenAI y compatibles). Así una sesión se retoma aunque cambie el protocolo. Las imágenes se guardan por su ruta
// y se leen al mandar (en la sesión no van los bytes); antes de leerlas se vuelve a mirar que sigan dentro del proyecto.

import { closeSync, fstatSync, openSync, readSync, realpathSync, constants } from 'node:fs'
import { countFigures, estimarTokens, TOKENS_POR_IMAGEN } from './gasto.ts'
import { rutaAbierta } from './permisos.ts'
import type { Protocolo } from './protocolo.ts'

export interface Imagen {
  /** Ruta absoluta. */
  ruta: string
  tipo: string
}
export type Parte = { texto: string } | { imagen: Imagen }
export interface Llamada {
  id: string
  nombre: string
  /** Los argumentos ya como objeto; null si el modelo no mandó un objeto JSON válido (`malformada` dice por qué). */
  entrada: Record<string, unknown> | null
  malformada?: string
}
export interface ResultadoHerramienta {
  id: string
  nombre: string
  error: boolean
  texto: string
  imagenes: Imagen[]
}
export type Mensaje =
  | { rol: 'persona'; partes: Parte[] }
  /**
   * `crudo`: los bloques tal como los dio la API de Anthropic (el razonamiento firmado hay que devolverlo entero). `origen`: de
   * qué llamada salió (`origenAnthropic`: dirección, modelo, instrucciones y herramientas); el razonamiento solo vuelve a una
   * llamada con el mismo origen (D-280). Las sesiones de antes no lo llevan: su razonamiento no vuelve. `looseThinking`: the
   * `thinking` block of `crudo` was made by TALOS from the text of a server that mixes them, with no signature.
   */
  | { rol: 'modelo'; texto: string; llamadas: Llamada[]; protocolo: Protocolo; crudo?: unknown[]; origen?: string; looseThinking?: true }
  /** Los resultados de las llamadas del mensaje anterior, y detrás lo que haya que añadir (notas de la persona, imágenes). */
  | { rol: 'herramientas'; resultados: ResultadoHerramienta[]; partes: Parte[] }

export const MAX_IMAGEN = 5 * 1024 * 1024

/** El tipo de una imagen por sus primeros bytes (PNG, JPEG, WebP, GIF); null si no es ninguna. */
export function tipoDeImagen(b: Buffer): string | null {
  if (b.length >= 8 && b.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return 'image/png'
  if (b.length >= 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg'
  if (b.length >= 12 && b.subarray(0, 4).toString('latin1') === 'RIFF' && b.subarray(8, 12).toString('latin1') === 'WEBP') return 'image/webp'
  if (b.length >= 6 && /^GIF8[79]a$/.test(b.subarray(0, 6).toString('latin1'))) return 'image/gif'
  return null
}

export type ImagenLeida = { tipo: string; base64: string } | { falta: string }

/**
 * Lee una imagen para mandarla: dentro de lo permitido (`dentro`, sobre la ruta real), sin seguir un enlace en el último
 * paso, de hasta 5 MiB y de un tipo que se reconoce por sus bytes. Lo que no, dice por qué en texto.
 */
export function leerImagen(ruta: string, dentro: (real: string) => boolean): ImagenLeida {
  let real: string
  try {
    real = realpathSync(ruta)
  } catch {
    return { falta: `the image ${ruta} is no longer there` }
  }
  if (!dentro(real)) return { falta: `the image ${ruta} is outside the project: it is not sent` }
  let fd: number
  try {
    fd = openSync(real, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  } catch {
    return { falta: `the image ${ruta} cannot be opened` }
  }
  try {
    // Lo abierto puede no ser lo que se miró (otra orden cambió una carpeta del camino por un enlace): se mira lo abierto.
    const abierta = rutaAbierta(fd)
    if (abierta === null || !dentro(abierta)) return { falta: `the image ${ruta} is outside the project: it is not sent` }
    const s = fstatSync(fd)
    if (!s.isFile()) return { falta: `${ruta} is not a file` }
    if (s.size > MAX_IMAGEN) return { falta: `the image ${ruta} is over 5 MiB` }
    const b = Buffer.alloc(s.size)
    let leido = 0
    while (leido < s.size) {
      const n = readSync(fd, b, leido, s.size - leido, leido)
      if (n === 0) break
      leido += n
    }
    const tipo = tipoDeImagen(b.subarray(0, leido))
    if (!tipo) return { falta: `${ruta} is not a PNG, JPEG, WebP or GIF image` }
    return { tipo, base64: b.subarray(0, leido).toString('base64') }
  } finally {
    closeSync(fd)
  }
}

export interface Paso {
  /** ¿El modelo ve imágenes? Si no, cada imagen va como una línea de texto. */
  imagenes: boolean
  leer: (ruta: string) => ImagenLeida
}

const textoDeImagenQueFalta = (i: Imagen, por: string) => `(image ${i.ruta}: ${por})`

// ---------------------------------------------------------------------------------------------------------------- Anthropic

type BloqueA = Record<string, unknown>

function partesAnthropic(partes: Parte[], p: Paso): BloqueA[] {
  const r: BloqueA[] = []
  for (const x of partes) {
    if ('texto' in x) {
      if (x.texto !== '') r.push({ type: 'text', text: x.texto })
      continue
    }
    if (!p.imagenes) {
      r.push({ type: 'text', text: textoDeImagenQueFalta(x.imagen, 'this model does not see images; if you need it, ask for a description') })
      continue
    }
    const l = p.leer(x.imagen.ruta)
    if ('falta' in l) r.push({ type: 'text', text: `(${l.falta})` })
    else r.push({ type: 'image', source: { type: 'base64', media_type: l.tipo, data: l.base64 } })
  }
  return r
}

/** Un bloque `tool_use` necesita un objeto como entrada; si el modelo no lo dio, va vacío (y su resultado dice el error). */
const usoAnthropic = (l: Llamada): BloqueA => ({ type: 'tool_use', id: l.id, name: l.nombre, input: l.entrada ?? {} })

const esPensamiento = (b: unknown): boolean => {
  const t = (b as { type?: unknown } | null)?.type
  return t === 'thinking' || t === 'redacted_thinking'
}

/**
 * Qué razonamiento firmado vuelve (D-280). Cada bloque va atado a lo que tenía delante al producirse (instrucciones,
 * herramientas, mensajes), al modelo y al proveedor; si algo cambia, la API de Anthropic contesta 400 («bound to a different
 * conversation»). Por eso vuelve solo el de los mensajes hechos con el mismo origen que esta llamada y desde `pensarDesde`
 * (los anteriores, fuera: la API deja quitar los más antiguos, no uno de en medio). En un bucle de herramientas con la misma
 * llamada el mensaje del modelo va entero, como pide la API.
 */
export interface Pensar {
  origen?: string
  pensarDesde?: number
  /** The thinking blocks TALOS made (`Mensaje.looseThinking`) do not go back. */
  withoutLoose?: boolean
}

const vuelvePensamiento = (m: Extract<Mensaje, { rol: 'modelo' }>, i: number, o: Pensar): boolean =>
  o.origen !== undefined && m.origen === o.origen && i >= (o.pensarDesde ?? 0) && !(o.withoutLoose && m.looseThinking)

/** ¿Lleva la llamada algún bloque de razonamiento del historial? (Si no, repetirla sin ellos no cambia nada.) `loose`: only those TALOS made. */
export function mandaPensamiento(historial: Mensaje[], o: Pensar, loose = false): boolean {
  return historial.some((m, i) => m.rol === 'modelo' && m.protocolo === 'anthropic' && Array.isArray(m.crudo) && m.crudo.some(esPensamiento) && (m.looseThinking === true || !loose) && vuelvePensamiento(m, i, o))
}

function modeloAnthropic(m: Extract<Mensaje, { rol: 'modelo' }>, i: number, o: Pensar): BloqueA[] {
  // El crudo, solo si es de esta misma llamada (mismo proveedor y modelo); el de otro proveedor con el protocolo de Anthropic
  // (Ollama, con sus firmas) se rehace con el texto y las llamadas.
  if (m.protocolo === 'anthropic' && Array.isArray(m.crudo) && m.crudo.length > 0 && o.origen !== undefined && m.origen === o.origen) {
    const bloques = (vuelvePensamiento(m, i, o) ? m.crudo : m.crudo.filter((b) => !esPensamiento(b))) as BloqueA[]
    if (bloques.length > 0) return bloques
  }
  const r: BloqueA[] = []
  if (m.texto !== '') r.push({ type: 'text', text: m.texto })
  for (const l of m.llamadas) r.push(usoAnthropic(l))
  if (r.length === 0) r.push({ type: 'text', text: '…' })
  return r
}

/** Los mensajes en la forma de Anthropic: los de la persona seguidos se juntan, y los `tool_result` van siempre primero. */
export function aAnthropic(historial: Mensaje[], p: Paso, o: Pensar = {}): { role: 'user' | 'assistant'; content: BloqueA[] }[] {
  const r: { role: 'user' | 'assistant'; content: BloqueA[] }[] = []
  const persona = (content: BloqueA[]) => {
    const ultimo = r.at(-1)
    if (ultimo?.role === 'user') ultimo.content.push(...content)
    else r.push({ role: 'user', content })
  }
  for (const [i, m] of historial.entries()) {
    if (m.rol === 'persona') persona(partesAnthropic(m.partes, p))
    else if (m.rol === 'modelo') r.push({ role: 'assistant', content: modeloAnthropic(m, i, o) })
    else {
      const bloques: BloqueA[] = m.resultados.map((x) => {
        const content = [...(x.texto !== '' || x.imagenes.length === 0 ? [{ type: 'text', text: x.texto === '' ? '(no output)' : x.texto }] : []), ...partesAnthropic(x.imagenes.map((imagen) => ({ imagen })), p)]
        return { type: 'tool_result', tool_use_id: x.id, content, ...(x.error ? { is_error: true } : {}) }
      })
      persona([...bloques, ...partesAnthropic(m.partes, p)])
    }
  }
  for (const m of r) if (m.content.length === 0) m.content.push({ type: 'text', text: '…' })
  return r
}

// ------------------------------------------------------------------------------------------------------------------ OpenAI

type MensajeO = Record<string, unknown>

function partesOpenAI(partes: Parte[], p: Paso): string | Record<string, unknown>[] {
  const r: Record<string, unknown>[] = []
  for (const x of partes) {
    if ('texto' in x) {
      if (x.texto !== '') r.push({ type: 'text', text: x.texto })
      continue
    }
    if (!p.imagenes) {
      r.push({ type: 'text', text: textoDeImagenQueFalta(x.imagen, 'this model does not see images; if you need it, ask for a description') })
      continue
    }
    const l = p.leer(x.imagen.ruta)
    if ('falta' in l) r.push({ type: 'text', text: `(${l.falta})` })
    else r.push({ type: 'image_url', image_url: { url: `data:${l.tipo};base64,${l.base64}` } })
  }
  // Solo texto: como cadena, que la entienden también los servidores compatibles más sencillos.
  if (r.every((x) => x.type === 'text')) return r.map((x) => x.text as string).join('\n\n')
  return r
}

/** Los mensajes en la forma de chat completions. Las imágenes de un resultado van detrás, en un mensaje de la persona. */
export function aOpenAI(sistema: string, historial: Mensaje[], p: Paso): MensajeO[] {
  const r: MensajeO[] = [{ role: 'system', content: sistema }]
  for (const m of historial) {
    if (m.rol === 'persona') r.push({ role: 'user', content: partesOpenAI(m.partes, p) })
    else if (m.rol === 'modelo') {
      const o: MensajeO = { role: 'assistant', content: m.texto === '' ? null : m.texto }
      if (m.llamadas.length > 0) {
        o.tool_calls = m.llamadas.map((l) => ({ id: l.id, type: 'function', function: { name: l.nombre, arguments: l.entrada === null ? '{}' : JSON.stringify(l.entrada) } }))
      } else if (o.content === null) o.content = '…'
      r.push(o)
    } else {
      for (const x of m.resultados) r.push({ role: 'tool', tool_call_id: x.id, content: x.texto === '' ? '(no output)' : x.texto })
      const extra: Parte[] = []
      for (const x of m.resultados) {
        if (x.imagenes.length === 0) continue
        extra.push({ texto: `Images of result ${x.id} (${x.nombre}):` }, ...x.imagenes.map((imagen) => ({ imagen })))
      }
      extra.push(...m.partes)
      if (extra.length > 0) r.push({ role: 'user', content: partesOpenAI(extra, p) })
    }
  }
  return r
}

// --------------------------------------------------------------------------------------------------------------- Estimación

/** Tokens que añaden unos mensajes, por lo alto (texto por bytes; cada imagen, un tanto fijo). Para los topes, no para cobrar. `own`: on a server of the person's own, each figure is a token. */
export function estimarMensajes(ms: Mensaje[], own = false): number {
  let bytes = 0
  let figures = 0
  let imagenes = 0
  const add = (text: string) => {
    bytes += Buffer.byteLength(text)
    if (own) figures += countFigures(text)
  }
  const partes = (ps: Parte[]) => {
    for (const x of ps) {
      if ('texto' in x) add(x.texto)
      else imagenes++
    }
  }
  for (const m of ms) {
    bytes += 16
    if (m.rol === 'persona') partes(m.partes)
    else if (m.rol === 'modelo') {
      add(m.texto)
      for (const l of m.llamadas) {
        add(JSON.stringify(l.entrada ?? {}))
        bytes += l.nombre.length + l.id.length + 32
      }
    } else {
      for (const x of m.resultados) {
        add(x.texto)
        bytes += x.id.length + 32
        imagenes += x.imagenes.length
      }
      partes(m.partes)
    }
  }
  return estimarTokens(bytes, figures) + imagenes * TOKENS_POR_IMAGEN
}
