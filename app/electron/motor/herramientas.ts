// Las herramientas propias del motor (MOTOR.md §4): leer, listar, buscar, escribir, editar, terminal y ver_imagen. Ni red, ni
// otro agente, ni subagentes. Cada una vuelve a resolver su ruta justo antes de actuar (lo decidido al pedir permiso puede haber
// cambiado: una orden aprobada pudo poner un enlace) y escribe sin seguir enlaces: fichero nuevo al lado y renombrar encima.
// Con dos agentes en el mismo proyecto, la orden de uno puede cambiar una carpeta del camino por un enlace mientras el otro lee o
// escribe: lo que se lee se mira ya abierto (`/proc/self/fd`), y se escribe en una carpeta abierta trozo a trozo sin enlaces.
// La terminal y la búsqueda corren en el encierro (`encierro.ts`); la búsqueda, con el proyecto en solo lectura, y la terminal en
// una copia del proyecto de la que vuelve, al acabar, lo que se puede traer (`copia.ts`).

import { closeSync, constants, fstatSync, fsyncSync, lstatSync, mkdirSync, openSync, readdirSync, readSync, renameSync, unlinkSync, writeSync } from 'node:fs'
import { basename, dirname, join, relative, sep } from 'node:path'
import type { DefHerramienta } from './cliente-anthropic.ts'
import { MAX_IMAGEN, tipoDeImagen, type Imagen } from './conversacion.ts'
import { contar, mostrar, preparar, quitar, traer } from './copia.ts'
import { correrEncerrado, type Encierro } from './encierro.ts'
import { t as tr } from '../../src/idioma/idioma.ts'
import { dentroDe, ESCRIBEN, motivoProtegida, MOTIVOS, rutaAbierta, rutaReal, type Raices } from './permisos.ts'

export interface Hecho {
  error: boolean
  texto: string
  imagenes: Imagen[]
  /** Lo que la persona debe saber (lo que la terminal no ha traído al proyecto): el motor se lo dice aparte. */
  aviso?: string
}
const mal = (texto: string): Hecho => ({ error: true, texto, imagenes: [] })
const bien = (texto: string, imagenes: Imagen[] = []): Hecho => ({ error: false, texto, imagenes })

/** Lo más que se devuelve al modelo de un resultado. */
export const MAX_RESULTADO = 30_000
const MAX_LEER = 256 * 1024
const MAX_ESCRIBIR = 5 * 1024 * 1024
const PLAZO_TERMINAL_S = 120
const PLAZO_TERMINAL_MAX_S = 600

export const DEFINICIONES: Record<string, DefHerramienta> = {
  leer: {
    nombre: 'leer',
    descripcion: 'Reads a text file from the project (or from the TALOS state folder) and returns it with line numbers. Paths relative to the project.',
    esquema: { type: 'object', properties: { ruta: { type: 'string', description: 'File path' }, desde: { type: 'integer', minimum: 1, description: 'First line (from 1)' }, lineas: { type: 'integer', minimum: 1, maximum: 5000, description: 'How many lines (2000 if not given)' } }, required: ['ruta'], additionalProperties: false },
  },
  listar: {
    nombre: 'listar',
    descripcion: 'Lists what is in a folder of the project (or of the TALOS state): name, type and size.',
    esquema: { type: 'object', properties: { ruta: { type: 'string', description: 'Folder (the project if not given)' } }, additionalProperties: false },
  },
  buscar: {
    nombre: 'buscar',
    descripcion: 'Searches for a regular expression (grep -E) in the text files of a folder, or lists the files whose name matches a pattern (such as *.step).',
    esquema: { type: 'object', properties: { patron: { type: 'string', description: 'Extended regular expression; empty to only list by name' }, ruta: { type: 'string', description: 'Folder or file (the project if not given)' }, nombres: { type: 'string', description: 'File name pattern, such as *.py' } }, required: ['patron'], additionalProperties: false },
  },
  escribir: {
    nombre: 'escribir',
    descripcion: 'Writes a text file inside the project (creates it or replaces it whole). Asks the person for permission.',
    esquema: { type: 'object', properties: { ruta: { type: 'string' }, contenido: { type: 'string' } }, required: ['ruta', 'contenido'], additionalProperties: false },
  },
  editar: {
    nombre: 'editar',
    descripcion: 'Replaces an exact piece of a project file with another. `buscar` has to appear only once (or use `todas`). Asks the person for permission.',
    esquema: { type: 'object', properties: { ruta: { type: 'string' }, buscar: { type: 'string' }, poner: { type: 'string' }, todas: { type: 'boolean' } }, required: ['ruta', 'buscar', 'poner'], additionalProperties: false },
  },
  terminal: {
    nombre: 'terminal',
    descripcion: 'Runs a shell command (/bin/sh -c) in the project folder, sandboxed: no network, no home folder, with the state folder read-only. Asks the person for permission. The TALOS checks do not go here: use its tools (mcp__talos__…).',
    esquema: { type: 'object', properties: { orden: { type: 'string' }, plazo_s: { type: 'integer', minimum: 1, maximum: PLAZO_TERMINAL_MAX_S, description: `Seconds before it is cut off (${PLAZO_TERMINAL_S} if not given)` } }, required: ['orden'], additionalProperties: false },
  },
  ver_imagen: {
    nombre: 'ver_imagen',
    descripcion: 'Looks at an image of the project (PNG, JPEG, WebP or GIF, up to 5 MiB): a photo from the person, a render.',
    esquema: { type: 'object', properties: { ruta: { type: 'string' } }, required: ['ruta'], additionalProperties: false },
  },
}

/** Comprobación de la entrada contra el esquema (lo justo: obligatorios, tipos, sin campos de más). null si vale. */
export function problemaDeEntrada(esquema: Record<string, unknown>, e: Record<string, unknown>): string | null {
  const props = (esquema.properties ?? {}) as Record<string, { type?: string; minimum?: number; maximum?: number }>
  for (const k of (esquema.required ?? []) as string[]) if (e[k] === undefined) return `\`${k}\` is missing`
  for (const [k, v] of Object.entries(e)) {
    const p = props[k]
    if (!p) {
      if (esquema.additionalProperties === false) return `\`${k}\` is not a field of this tool`
      continue
    }
    if (p.type === 'string' && typeof v !== 'string') return `\`${k}\` has to be text`
    if (p.type === 'boolean' && typeof v !== 'boolean') return `\`${k}\` has to be true or false`
    if (p.type === 'integer') {
      if (typeof v !== 'number' || !Number.isSafeInteger(v)) return `\`${k}\` has to be a whole number`
      if (p.minimum !== undefined && v < p.minimum) return `\`${k}\` is less than ${p.minimum}`
      if (p.maximum !== undefined && v > p.maximum) return `\`${k}\` is greater than ${p.maximum}`
    }
  }
  return null
}

export interface Entorno {
  raices: Raices
  encierro: Encierro
  /** ¿El modelo ve imágenes? */
  imagenes: boolean
}

/** Por qué esta herramienta no puede tocar esa ruta real; null si puede. */
function noSePuede(real: string, nombre: string, ent: Entorno): string | null {
  const { proyecto, estado } = ent.raices
  const enEstado = estado !== null && dentroDe(real, estado)
  if (ESCRIBEN.has(nombre)) {
    if (enEstado) return MOTIVOS.estado
    if (!dentroDe(real, proyecto)) return MOTIVOS.fuera
    const no = motivoProtegida(real, proyecto)
    if (no !== null) return no
  } else if (!dentroDe(real, proyecto) && !enEstado) return MOTIVOS.fuera
  return null
}

/** Vuelve a resolver y mirar la ruta justo antes de actuar. */
function rutaParaActuar(ruta: unknown, nombre: string, ent: Entorno): { real: string } | { no: string } {
  const real = typeof ruta === 'string' ? rutaReal(ruta, ent.raices.proyecto) : rutaReal('.', ent.raices.proyecto)
  if (real === null) return { no: MOTIVOS.ruta }
  const no = noSePuede(real, nombre, ent)
  return no ? { no } : { real }
}

/** Una ruta dentro de la carpeta abierta en `fd` (como `openat`): no se vuelve a recorrer el camino. */
const enCarpeta = (fd: number, nombre: string): string => `/proc/self/fd/${fd}/${nombre}`

const vista = (real: string, ent: Entorno): string => {
  const r = relative(ent.raices.proyecto, real)
  return r === '' ? '.' : r.startsWith('..') ? real : r
}

/**
 * Lee como mucho `max` bytes de un fichero normal, sin seguir un enlace en el último paso. Lo abierto tiene que ser algo que
 * esta herramienta puede tocar (`nombre`): se mira ya abierto, no por la ruta.
 */
function leerFichero(real: string, max: number, nombre: string, ent: Entorno): { datos: Buffer; tamano: number } | { no: string } {
  let fd: number
  try {
    fd = openSync(real, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  } catch (e) {
    const c = (e as NodeJS.ErrnoException).code
    return { no: c === 'ENOENT' ? 'That file does not exist.' : c === 'ELOOP' ? 'It is a link: it is not followed.' : c === 'EISDIR' ? 'It is a folder: use listar.' : `It cannot be opened (${c}).` }
  }
  try {
    const abierta = rutaAbierta(fd)
    const no = abierta === null ? MOTIVOS.fuera : noSePuede(abierta, nombre, ent)
    if (no) return { no }
    const s = fstatSync(fd)
    if (s.isDirectory()) return { no: 'It is a folder: use listar.' }
    if (!s.isFile()) return { no: 'It is not a regular file.' }
    const n = Math.min(s.size, max)
    const b = Buffer.alloc(n)
    let leido = 0
    while (leido < n) {
      const k = readSync(fd, b, leido, n - leido, leido)
      if (k === 0) break
      leido += k
    }
    return { datos: b.subarray(0, leido), tamano: s.size }
  } finally {
    closeSync(fd)
  }
}

/**
 * La carpeta donde se escribe, abierta trozo a trozo desde el proyecto sin seguir ningún enlace (las que falten se crean): así
 * no se sale aunque otra orden cambie una carpeta del camino por un enlace. El descriptor, o por qué no.
 */
function abrirCarpeta(dirReal: string, ent: Entorno): number | string {
  const { proyecto } = ent.raices
  const partes = relative(proyecto, dirReal).split(sep).filter((p) => p !== '')
  if (partes.includes('..')) return MOTIVOS.fuera
  let fd: number
  try {
    fd = openSync(proyecto, constants.O_RDONLY | constants.O_DIRECTORY)
  } catch (e) {
    return `The project cannot be opened (${(e as NodeJS.ErrnoException).code}).`
  }
  if (rutaAbierta(fd) !== proyecto) {
    closeSync(fd)
    return MOTIVOS.fuera
  }
  for (const p of partes) {
    try {
      mkdirSync(enCarpeta(fd, p))
    } catch (e) {
      const c = (e as NodeJS.ErrnoException).code
      if (c !== 'EEXIST') {
        closeSync(fd)
        return `The folder cannot be created (${c}).`
      }
    }
    let siguiente: number
    try {
      siguiente = openSync(enCarpeta(fd, p), constants.O_RDONLY | constants.O_DIRECTORY | constants.O_NOFOLLOW)
    } catch (e) {
      const c = (e as NodeJS.ErrnoException).code
      closeSync(fd)
      return c === 'ELOOP' || c === 'ENOTDIR' ? 'A folder on the way is a link (or has been swapped for one): it is not followed.' : `The folder cannot be opened (${c}).`
    }
    closeSync(fd)
    fd = siguiente
  }
  return fd
}

/**
 * Escribe entero, sin seguir enlaces: fichero nuevo al lado (O_EXCL) y renombrar encima, los dos dentro de la carpeta ya abierta.
 * Crea las carpetas que falten. Dónde está de verdad esa carpeta se mira antes y después de renombrar.
 */
function escribirFichero(real: string, datos: string, ent: Entorno): string | null {
  const nombre = basename(real)
  const dir = abrirCarpeta(dirname(real), ent)
  if (typeof dir === 'string') return dir
  const donde = (): string | null => {
    const abierta = rutaAbierta(dir)
    return abierta === null ? MOTIVOS.fuera : noSePuede(join(abierta, nombre), 'escribir', ent)
  }
  try {
    const antes = donde()
    if (antes) return antes
    let modo = 0o644
    try {
      const s = lstatSync(enCarpeta(dir, nombre))
      if (s.isDirectory()) return 'There is a folder there.'
      if (s.isFile()) modo = s.mode & 0o777
    } catch {
      // nuevo
    }
    const tmp = enCarpeta(dir, `.${Math.random().toString(36).slice(2)}.talos-motor.parcial`)
    let fd: number | null = null
    try {
      fd = openSync(tmp, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | constants.O_NOFOLLOW, modo)
      const b = Buffer.from(datos)
      let hecho = 0
      while (hecho < b.length) hecho += writeSync(fd, b, hecho, b.length - hecho)
      fsyncSync(fd)
      closeSync(fd)
      fd = null
      renameSync(tmp, enCarpeta(dir, nombre))
    } catch (e) {
      if (fd !== null) closeSync(fd)
      try {
        unlinkSync(tmp)
      } catch {
        // no llegó a crearse
      }
      return `It cannot be written (${(e as NodeJS.ErrnoException).code ?? (e as Error).message}).`
    }
    // Si entretanto la carpeta ha acabado donde no se escribe, lo escrito no se deja allí.
    const despues = donde()
    if (despues) {
      try {
        unlinkSync(enCarpeta(dir, nombre))
      } catch {
        // ya no está
      }
      return despues
    }
    return null
  } finally {
    closeSync(dir)
  }
}

const recortar = (t: string, max = MAX_RESULTADO): string => (t.length > max ? `${t.slice(0, max)}\n…(cut short: ${t.length} characters)` : t)

function leer(e: Record<string, unknown>, ent: Entorno): Hecho {
  const r = rutaParaActuar(e.ruta, 'leer', ent)
  if ('no' in r) return mal(r.no)
  const f = leerFichero(r.real, MAX_LEER, 'leer', ent)
  if ('no' in f) return mal(f.no)
  if (tipoDeImagen(f.datos.subarray(0, 16))) return mal(`It is an image: use ver_imagen with “${vista(r.real, ent)}”.`)
  if (f.datos.subarray(0, 8192).includes(0)) return mal(`It is a binary file (${f.tamano} bytes): it is not read as text.`)
  const lineas = f.datos.toString('utf8').split('\n')
  const desde = typeof e.desde === 'number' ? e.desde : 1
  const cuantas = typeof e.lineas === 'number' ? e.lineas : 2000
  const trozo = lineas.slice(desde - 1, desde - 1 + cuantas)
  const ancho = String(desde + trozo.length).length
  let t = trozo.map((l, i) => `${String(desde + i).padStart(ancho)}\t${l.length > 2000 ? `${l.slice(0, 2000)}…` : l}`).join('\n')
  const quedan = lineas.length - (desde - 1 + trozo.length)
  if (f.tamano > f.datos.length) t += `\n…(the file goes on: it is ${f.tamano} bytes and ${f.datos.length} were read; use \`desde\`)`
  else if (quedan > 0) t += `\n…(lines left: ${quedan}; use \`desde\`)`
  return bien(recortar(t === '' ? '(empty)' : t))
}

function listar(e: Record<string, unknown>, ent: Entorno): Hecho {
  const r = rutaParaActuar(e.ruta, 'listar', ent)
  if ('no' in r) return mal(r.no)
  let fd: number
  try {
    fd = openSync(r.real, constants.O_RDONLY | constants.O_DIRECTORY | constants.O_NONBLOCK)
  } catch (x) {
    const c = (x as NodeJS.ErrnoException).code
    return mal(c === 'ENOTDIR' ? 'It is not a folder.' : `It cannot be listed (${c}).`)
  }
  let nombres: string[]
  let filas: string[]
  try {
    const abierta = rutaAbierta(fd)
    const no = abierta === null ? MOTIVOS.fuera : noSePuede(abierta, 'listar', ent)
    if (no) return mal(no)
    nombres = readdirSync(`/proc/self/fd/${fd}`).sort()
    filas = nombres.slice(0, 1000).map((n) => {
      try {
        const s = lstatSync(enCarpeta(fd, n))
        return s.isDirectory() ? `${n}/` : s.isSymbolicLink() ? `${n} (link)` : `${n}\t${s.size} B`
      } catch {
        return `${n} (?)`
      }
    })
  } catch (x) {
    return mal(`It cannot be listed (${(x as NodeJS.ErrnoException).code}).`)
  } finally {
    closeSync(fd)
  }
  if (nombres.length > 1000) filas.push(`…(and ${nombres.length - 1000} more)`)
  return bien(filas.length === 0 ? '(empty folder)' : filas.join('\n'))
}

async function buscar(e: Record<string, unknown>, ent: Entorno, senal: AbortSignal): Promise<Hecho> {
  const r = rutaParaActuar(e.ruta, 'buscar', ent)
  if ('no' in r) return mal(r.no)
  const patron = typeof e.patron === 'string' ? e.patron : ''
  const nombres = typeof e.nombres === 'string' && e.nombres !== '' ? e.nombres : null
  const orden = patron === ''
    ? ['find', r.real, '-name', '.git', '-prune', '-o', ...(nombres ? ['-name', nombres] : []), '-type', 'f', '-print']
    : ['grep', '-rInE', '--exclude-dir=.git', '--exclude-dir=node_modules', '-m', '50', ...(nombres ? [`--include=${nombres}`] : []), '-e', patron, '--', r.real]
  const c = await correrEncerrado(ent.encierro, orden, { plazoMs: 30_000, senal, soloLectura: true })
  if (c.parada) return mal('Stopped.')
  if (c.porPlazo) return mal('The search took more than 30 s: narrow it down (another folder, a name pattern).')
  if (patron !== '' && c.codigo === 1) return bien('(nothing)')
  if (c.codigo !== 0 && c.codigo !== 1) return mal(`The search failed: ${c.salida.trim().slice(0, 500)}`)
  const salida = c.salida.split(`${ent.raices.proyecto}/`).join('')
  return bien(recortar(salida.trim() === '' ? '(nothing)' : salida))
}

function escribir(e: Record<string, unknown>, ent: Entorno): Hecho {
  const r = rutaParaActuar(e.ruta, 'escribir', ent)
  if ('no' in r) return mal(r.no)
  const contenido = e.contenido as string
  if (Buffer.byteLength(contenido) > MAX_ESCRIBIR) return mal('The content is over 5 MiB.')
  const no = escribirFichero(r.real, contenido, ent)
  return no ? mal(no) : bien(`Written ${vista(r.real, ent)} (${Buffer.byteLength(contenido)} bytes).`)
}

function editar(e: Record<string, unknown>, ent: Entorno): Hecho {
  const r = rutaParaActuar(e.ruta, 'editar', ent)
  if ('no' in r) return mal(r.no)
  const f = leerFichero(r.real, MAX_ESCRIBIR + 1, 'editar', ent)
  if ('no' in f) return mal(f.no)
  if (f.tamano > MAX_ESCRIBIR) return mal('The file is over 5 MiB: it is not changed from here.')
  const antes = f.datos.toString('utf8')
  const buscarT = e.buscar as string
  const poner = e.poner as string
  if (buscarT === '') return mal('`buscar` is empty.')
  const veces = antes.split(buscarT).length - 1
  if (veces === 0) return mal('`buscar` does not appear in the file (it has to be exact, spaces included).')
  if (veces > 1 && e.todas !== true) return mal(`\`buscar\` appears ${veces} times: give more context so that it appears once, or use \`todas\`.`)
  const despues = e.todas === true ? antes.split(buscarT).join(poner) : antes.replace(buscarT, () => poner)
  const no = escribirFichero(r.real, despues, ent)
  const n = e.todas === true ? veces : 1
  return no ? mal(no) : bien(`Changed ${vista(r.real, ent)} (${n} ${n === 1 ? 'time' : 'times'}).`)
}

/**
 * La orden corre en una copia del proyecto (`copia.ts`) y al acabar (también si se corta por el plazo: lo hecho hasta ahí se
 * trae) vuelve lo que se puede traer; lo que no, se dice al agente detrás de la salida y a la persona en un aviso. Si la persona
 * la para, no se trae nada: parar es «no sigas», y lo que la orden hubiera dejado a medias (un borrado sin la copia que iba a
 * hacer después) no debe llegar al proyecto. Si el proyecto es demasiado grande para copiarlo, la orden corre en solo lectura.
 */
async function terminal(e: Record<string, unknown>, ent: Entorno, senal: AbortSignal): Promise<Hecho> {
  const plazo = typeof e.plazo_s === 'number' ? e.plazo_s : PLAZO_TERMINAL_S
  const orden = ['/bin/sh', '-c', e.orden as string]
  const p = preparar(ent.raices.proyecto, ent.encierro.copias)
  let nota = ''
  let aviso: string | undefined
  let conflictos = false
  let c
  if ('no' in p) {
    c = await correrEncerrado(ent.encierro, orden, { plazoMs: plazo * 1000, senal, soloLectura: true })
    nota = `(TALOS: ${p.no}: this command ran with the project read-only. ${p.cerrado ? 'escribir and editar do not change anything in this project either until the person fixes it.' : 'To change files, use escribir or editar.'})`
  } else {
    c = await correrEncerrado(ent.encierro, orden, { plazoMs: plazo * 1000, senal, copia: p.copia })
    let v
    try {
      v = c.parada || c.quedaVivo ? null : traer(p)
      if (c.parada) {
        void quitar(p)
        nota = '(TALOS: stopped by the person: nothing from this command was brought into the project.)'
      } else if (c.quedaVivo) {
        // Algo de dentro sigue vivo: lo de la copia aún puede cambiar, y traerlo sería traer cosas a medias.
        void quitar(p)
        nota = '(TALOS: something from this command is still running in the sandbox and could not be stopped: nothing was brought into the project.)'
        conflictos = true
      }
    } catch (x) {
      // No debería pasar (cada cambio va en su propio intento); si pasa, la copia se queda para no perder lo de la orden.
      v = null
      nota = `(TALOS could not finish bringing what this command did into the project (${(x as Error).message}); what the command did stays in ${p.copia} until the agent starts again.)`
      aviso = tr('motor.copia.noAcabo', { error: (x as Error).message, ruta: p.copia })
      conflictos = true
    }
    if (v) {
      void quitar(p)
      const dicho = contar(v)
      nota = dicho.texto
      aviso = dicho.aviso ?? undefined
      conflictos = v.conflictos.length > 0 || v.errores.length > 0 || v.pasado !== null || v.sinQuitar !== null
      if (p.sinCopiar.length > 0) nota = [nota, `(These could not be copied, and the command did not see them: ${p.sinCopiar.slice(0, 8).map(mostrar).join(', ')}${p.sinCopiar.length > 8 ? ` and ${p.sinCopiar.length - 8} more` : ''})`].filter((x) => x !== '').join('\n')
    }
  }
  const pie = c.parada ? '(stopped by the person)' : c.porPlazo ? `(cut off: it went over ${plazo} s)` : c.codigo === 0 ? '' : `(exited with ${c.codigo ?? c.senal})`
  const salida = recortar([c.salida.trimEnd(), pie].filter((x) => x !== '').join('\n'), MAX_RESULTADO - nota.length - 64)
  const t = [salida, nota].filter((x) => x !== '').join('\n')
  return { error: c.parada || c.porPlazo || c.codigo !== 0 || conflictos, texto: t === '' ? '(no output)' : t, imagenes: [], ...(aviso ? { aviso } : {}) }
}

function verImagen(e: Record<string, unknown>, ent: Entorno): Hecho {
  if (!ent.imagenes) return mal('This model does not see images.')
  const r = rutaParaActuar(e.ruta, 'ver_imagen', ent)
  if ('no' in r) return mal(r.no)
  const f = leerFichero(r.real, MAX_IMAGEN + 1, 'ver_imagen', ent)
  if ('no' in f) return mal(f.no)
  if (f.tamano > MAX_IMAGEN) return mal('The image is over 5 MiB.')
  const tipo = tipoDeImagen(f.datos)
  if (!tipo) return mal('It is not a PNG, JPEG, WebP or GIF image.')
  return bien(`Image ${vista(r.real, ent)} (${tipo}, ${Math.ceil(f.tamano / 1024)} KiB).`, [{ ruta: r.real, tipo }])
}

/** Hace la herramienta (ya decidido que se puede). */
export async function hacer(nombre: string, e: Record<string, unknown>, ent: Entorno, senal: AbortSignal): Promise<Hecho> {
  const def = DEFINICIONES[nombre]
  if (!def) return mal(MOTIVOS.desconocida)
  const problema = problemaDeEntrada(def.esquema, e)
  if (problema) return mal(`Invalid input: ${problema}.`)
  switch (nombre) {
    case 'leer': return leer(e, ent)
    case 'listar': return listar(e, ent)
    case 'buscar': return buscar(e, ent, senal)
    case 'escribir': return escribir(e, ent)
    case 'editar': return editar(e, ent)
    case 'terminal': return terminal(e, ent, senal)
    case 'ver_imagen': return verImagen(e, ent)
    default: return mal(MOTIVOS.desconocida)
  }
}
