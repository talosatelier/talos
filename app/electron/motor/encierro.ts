// El encierro de cada orden de terminal (MOTOR.md §4, D-130): `bwrap` con una copia del proyecto en escritura en su misma ruta
// (`copia.ts`: lo que la orden cambia vuelve al proyecto al acabar, filtrado), la carpeta de estado y el sistema en solo lectura, sin red (`--unshare-all` lleva `--unshare-net`), sin el entorno del motor (`--clearenv`: ni la
// clave ni `HOME` real) y sin la carpeta personal (no se monta: solo existe la ruta del proyecto). Lo protegido del primer nivel
// que existe (`.git`, `.claude`, `.vscode`…) no se copia: va el del proyecto, en solo lectura (git lee su repositorio). Muere
// con el motor (`--die-with-parent`) y en su propia sesión (`--new-session`: sin escribir en la terminal de nadie).
//
// Las carpetas de programas (D-276): las que da el lanzador para que la terminal tenga el Python de TALOS (con CadQuery) y la
// orden `talos`. Van en solo lectura y delante en el PATH; lo que no se monta nunca (la carpeta personal entera, /proc, el
// proyecto o lo que lo contiene…) lo dice `problemaDeCarpetaDePrograma`, y lo mira `empezar` antes de nada.

import { spawn } from 'node:child_process'
import { existsSync, lstatSync, readFileSync, readlinkSync, realpathSync, statSync } from 'node:fs'
import { isAbsolute, join, normalize } from 'node:path'
import { dentroDe, NOMBRES_PROTEGIDOS, rutaReal } from './permisos.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

/** Carpetas de programas en solo lectura y las que van delante en el PATH encerrado (rutas reales, ya comprobadas: D-276). */
export interface ProgramasDelEncierro {
  montar: string[]
  path: string[]
}

export interface Encierro {
  /** Ruta de `bwrap`. */
  programa: string
  /** Rutas reales. */
  proyecto: string
  estado: string | null
  programas?: ProgramasDelEncierro
  /** Donde van las copias de trabajo de la terminal (`copia.ts`): una carpeta del motor, fuera del proyecto. */
  copias?: string
}

/** Como mucho, las carpetas de programas de un encierro (hoy se usan dos o tres: el Python, su prefijo y la de `talos`). */
export const MAX_CARPETAS_DE_PROGRAMAS = 8

/**
 * Lo que del primer nivel del proyecto va en solo lectura si existe (y no se copia): lo que ejecutan después git, editores u otros
 * agentes. Un punto de montaje no se puede mover (con `.git/config` protegido y `.git` escribible, `mv .git .git2 && mkdir .git`
 * ponía otra configuración). Lo protegido de más abajo va en la copia: lo que la orden le cambie no vuelve (`copia.ts`).
 */
export const PROTEGIDAS_EN_EL_PROYECTO: readonly string[] = NOMBRES_PROTEGIDOS

const SISTEMA = ['/bin', '/sbin', '/lib', '/lib32', '/lib64', '/libx32']
export const PATH_ENCERRADO = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
/** Lo del sistema que el encierro ya tiene, en solo lectura y en la misma ruta: no hace falta montarlo otra vez. */
export const YA_DENTRO = ['/usr', '/etc', ...SISTEMA]

/** Lo que no se puede montar (ni contener) una carpeta de programas: las carpetas que abre el encierro y las de la persona. */
export interface Vetadas {
  proyecto: string
  estado: string | null
  /** La carpeta de la sesión del motor (puede no existir todavía). */
  datos: string
  home: string
}

/**
 * Por qué no se puede montar esta carpeta de programas en el encierro, o null si se puede (D-277). Se mira la ruta dada y su ruta
 * real (un enlace cuenta a donde lleva). Tiene que ser absoluta, sin «..» ni «/» al final, y una carpeta que existe. Nunca: lo
 * que es o contiene la carpeta personal, /home, /root, /tmp, /var/tmp, /run/user, /media o /mnt (así tampoco /); lo que está en
 * /proc, /sys, /dev, /run o en la configuración y las claves de la persona (`~/.config`, `~/.ssh`, `~/.gnupg`, el llavero); y lo
 * que es, está dentro o contiene el proyecto, la carpeta de estado o la de la sesión.
 */
export function problemaDeCarpetaDePrograma(ruta: string, v: Vetadas): string | null {
  if (!isAbsolute(ruta) || ruta.includes('\0') || normalize(ruta) !== ruta || (ruta !== '/' && ruta.endsWith('/'))) return tr('resto.encierro.rutaSucia')
  let real: string
  try {
    real = realpathSync(ruta)
    if (!statSync(real).isDirectory()) return tr('resto.encierro.noCarpeta')
  } catch {
    return tr('resto.encierro.noExiste')
  }
  const reales = (p: string) => [...new Set([p, rutaReal(p, '/') ?? p])]
  const casa = reales(v.home)
  const noContener = [...casa, '/home', '/root', '/tmp', '/var/tmp', '/run/user', '/media', '/mnt']
  const noDentro = ['/proc', '/sys', '/dev', '/run', '/var/run', ...casa.flatMap((c) => ['.config', '.ssh', '.gnupg', join('.local', 'share', 'keyrings')].map((d) => join(c, d)))]
  const abiertas = [v.proyecto, ...(v.estado ? [v.estado] : []), v.datos].flatMap(reales)
  for (const x of new Set([ruta, real])) {
    if (noContener.some((n) => dentroDe(n, x))) return tr('resto.encierro.contiene')
    if (noDentro.some((n) => dentroDe(x, n))) return tr('resto.encierro.dentro')
    if (abiertas.some((a) => dentroDe(x, a) || dentroDe(a, x))) return tr('resto.encierro.abiertas')
  }
  return null
}

/** Por qué esta carpeta no puede ir delante en el PATH encerrado, o null: tiene que estar en una de `montar`, en el sistema o en el proyecto. */
export function problemaDeCarpetaDelPath(ruta: string, montar: readonly string[], proyecto: string): string | null {
  if (!isAbsolute(ruta) || ruta.includes('\0') || normalize(ruta) !== ruta || (ruta !== '/' && ruta.endsWith('/'))) return tr('resto.encierro.rutaSucia')
  const real = rutaReal(ruta, '/')
  if (real === null) return tr('resto.encierro.noResuelve')
  const dentro = [...montar.flatMap((m) => [m, rutaReal(m, '/') ?? m]), ...YA_DENTRO, proyecto, rutaReal(proyecto, '/') ?? proyecto]
  return dentro.some((d) => dentroDe(ruta, d) && dentroDe(real, rutaReal(d, '/') ?? d)) ? null : tr('resto.encierro.noMontada')
}

/**
 * Los argumentos de `bwrap` hasta `--` (lo que va detrás es la orden). `soloLectura`: el proyecto tampoco se escribe. `copia`: la
 * carpeta que va en escritura en la ruta del proyecto (la terminal siempre la da: el proyecto no se monta en escritura).
 */
export function argumentosBwrap(e: Encierro, o: { soloLectura?: boolean; copia?: string } = {}): string[] {
  const programas = e.programas ?? { montar: [], path: [] }
  const a = [
    '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
    '--clearenv', '--setenv', 'PATH', [...programas.path, PATH_ENCERRADO].join(':'), '--setenv', 'HOME', '/tmp', '--setenv', 'TMPDIR', '/tmp',
    '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'TERM', 'dumb', '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
    '--ro-bind', '/usr', '/usr',
  ]
  for (const s of SISTEMA) {
    let st
    try {
      st = lstatSync(s)
    } catch {
      continue
    }
    if (st.isSymbolicLink()) a.push('--symlink', readlinkSync(s), s)
    else if (st.isDirectory()) a.push('--ro-bind', s, s)
  }
  a.push('--ro-bind', '/etc', '/etc', '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp')
  if (o.soloLectura) a.push('--ro-bind', e.proyecto, e.proyecto)
  else a.push('--bind', o.copia ?? e.proyecto, e.proyecto)
  if (!o.soloLectura) {
    // `.git` es la carpeta del repositorio o, en un worktree, el fichero que dice dónde está: ninguno de los dos se cambia.
    for (const rel of PROTEGIDAS_EN_EL_PROYECTO) {
      const p = join(e.proyecto, rel)
      let st
      try {
        st = lstatSync(p)
      } catch {
        continue
      }
      // Un enlace: si apunta fuera, eso no se monta y dentro queda roto; si apunta dentro del proyecto, se protege a donde apunta.
      if (st.isSymbolicLink()) {
        let real: string
        try {
          real = realpathSync(p)
        } catch {
          continue
        }
        if (real.startsWith(`${e.proyecto}/`)) a.push('--ro-bind', real, real)
        continue
      }
      a.push('--ro-bind', p, p)
    }
  }
  // `talos etapas .` contrasta los recibos con la carpeta de estado, como la ventana; una orden que escribiría en ella falla (solo lectura).
  if (e.estado && existsSync(e.estado)) a.push('--ro-bind', e.estado, e.estado, '--setenv', 'TALOS_ESTADO', e.estado)
  // Detrás de `--tmpfs /tmp`: una carpeta de programas bajo /tmp (un AppImage montado) no queda tapada.
  for (const d of programas.montar) a.push('--ro-bind', d, d)
  a.push('--chdir', e.proyecto)
  return a
}

export interface Corrida {
  codigo: number | null
  senal: string | null
  salida: string
  recortada: boolean
  porPlazo: boolean
  parada: boolean
  /** Algo de dentro no ha muerto ni con SIGKILL (proceso colgado en el núcleo): lo de la copia aún puede cambiar. */
  quedaVivo?: true
  /** El pid (de fuera) del proceso 1 del encierro, si bwrap lo ha dicho: ya ha acabado, y con él todo lo de dentro. */
  dentro?: number
  /** The sandbox program could not even be started: the system's error (what the person reads goes through the dictionary). */
  sinLanzar?: string
}

/** El estado (campo 3) y el arranque (campo 22) de un proceso, o null si ya no está. */
function estadoDe(pid: number): { estado: string; arranque: string } | null {
  try {
    const s = readFileSync(`/proc/${pid}/stat`, 'utf8')
    const f = s.slice(s.lastIndexOf(')') + 2).split(' ')
    return { estado: f[0]!, arranque: f[19]! }
  } catch {
    return null
  }
}

/**
 * Espera a que acabe el proceso 1 del encierro (`pid`, con su arranque): el núcleo mata al resto del espacio de procesos antes de
 * que el 1 acabe de salir, y el bwrap de fuera sale antes (en cuanto el 1 le pasa el código), así que sin esto algo de fondo de la
 * orden puede escribir unos µs más en la copia mientras ya se trae (K3-7). Si al segundo sigue, SIGKILL; a los 5 s, se rinde.
 */
async function esperarFin(pid: number, arranque: string): Promise<boolean> {
  const vivo = () => {
    const e = estadoDe(pid)
    return e !== null && e.arranque === arranque && e.estado !== 'Z' && e.estado !== 'X'
  }
  for (let i = 0; vivo(); i++) {
    if (i === 1000) {
      try {
        process.kill(pid, 'SIGKILL')
      } catch {
        // ya no está
      }
    }
    if (i === 5000) return false
    await new Promise((ok) => setTimeout(ok, 1))
  }
  return true
}

const CABEZA = 20_000
const COLA = 8_000

/**
 * Corre `orden` (ya partida) dentro del encierro. Sin entrada (`/dev/null`); salida y errores juntos, por orden de llegada,
 * con los primeros 20 000 caracteres y los últimos 8000 (cabe en lo que se devuelve al modelo). Pasado el plazo, o si se para, se mata a `bwrap` y con él a todo lo
 * de dentro (el espacio de procesos muere con su primer proceso).
 */
export function correrEncerrado(e: Encierro, orden: string[], o: { plazoMs: number; senal?: AbortSignal; soloLectura?: boolean; copia?: string }): Promise<Corrida> {
  return new Promise((ok) => {
    let h: ReturnType<typeof spawn>
    try {
      // fd 3: bwrap dice ahí el pid del proceso 1 del encierro (para esperar a que acabe todo lo de dentro).
      h = spawn(e.programa, [...argumentosBwrap(e, { soloLectura: o.soloLectura, copia: o.copia }), '--info-fd', '3', '--', ...orden], { stdio: ['ignore', 'pipe', 'pipe', 'pipe'], env: {} })
    } catch (err) {
      // E2BIG y parecidos salen aquí, no en «error»: sin esto el turno acabaría en «Error del motor».
      ok({ codigo: null, senal: null, salida: `The sandbox could not be started: ${(err as Error).message}`, recortada: false, porPlazo: false, parada: false, sinLanzar: (err as Error).message })
      return
    }
    let cabeza = ''
    let cola = ''
    let recortada = false
    let porPlazo = false
    let parada = false
    const meter = (d: Buffer) => {
      const t = d.toString('utf8')
      if (cabeza.length < CABEZA) {
        const cabe = CABEZA - cabeza.length
        cabeza += t.slice(0, cabe)
        if (t.length > cabe) cola = t.slice(cabe)
      } else cola += t
      if (cola.length > COLA) {
        recortada = true
        cola = cola.slice(-COLA)
      }
    }
    h.stdout!.on('data', meter)
    h.stderr!.on('data', meter)
    let estado = ''
    let dentro: { pid: number; arranque: string } | null = null
    ;(h.stdio[3] as NodeJS.ReadableStream | null)?.on('data', (d: Buffer) => {
      estado += d.toString('utf8')
      const m = /"child-pid":\s*(\d+)/.exec(estado)
      if (m && dentro === null) {
        // El arranque, ya (si acaba y otro proceso coge el número, no se le confunde), y solo si es un bwrap: nunca se espera ni
        // se mata a otra cosa.
        const pid = Number(m[1])
        const e = estadoDe(pid)
        let nombre = ''
        try {
          nombre = readFileSync(`/proc/${pid}/comm`, 'utf8').trim()
        } catch {
          // ya no está
        }
        dentro = { pid, arranque: e !== null && nombre === 'bwrap' ? e.arranque : '' }
      }
    })
    const plazo = setTimeout(() => {
      porPlazo = true
      h.kill('SIGKILL')
    }, o.plazoMs)
    const alParar = () => {
      parada = true
      h.kill('SIGKILL')
    }
    o.senal?.addEventListener('abort', alParar, { once: true })
    h.on('error', (err) => {
      clearTimeout(plazo)
      o.senal?.removeEventListener('abort', alParar)
      ok({ codigo: null, senal: null, salida: `The sandbox could not be started: ${err.message}`, recortada: false, porPlazo: false, parada, sinLanzar: err.message })
    })
    h.on('close', (codigo, senal) => {
      clearTimeout(plazo)
      o.senal?.removeEventListener('abort', alParar)
      const salida = recortada || cola !== '' ? `${cabeza}${recortada ? '\n…(cut short)…\n' : ''}${cola}` : cabeza
      const d = dentro as { pid: number; arranque: string } | null
      void (d === null || d.arranque === '' ? Promise.resolve(true) : esperarFin(d.pid, d.arranque)).then((fin) =>
        ok({ codigo, senal, salida, recortada, porPlazo, parada, ...(fin ? {} : { quedaVivo: true as const }), ...(d ? { dentro: d.pid } : {}) }),
      )
    })
  })
}

/** ¿Funciona el encierro aquí? null si sí; si no, por qué (sin él, el motor no arranca). */
export async function probarEncierro(e: Encierro): Promise<string | null> {
  if (!existsSync(e.programa)) return tr('resto.encierro.noEsta', { programa: e.programa })
  const r = await correrEncerrado(e, ['/bin/sh', '-c', 'exit 0'], { plazoMs: 10_000, soloLectura: true })
  if (r.codigo === 0) return null
  return r.porPlazo ? tr('resto.noContesta', { s: 10 }) : tr('resto.saleCon', { codigo: String(r.codigo ?? r.senal), salida: (r.sinLanzar === undefined ? r.salida : tr('resto.encierro.noLanza', { error: r.sinLanzar })).trim().slice(0, 300) })
}

/**
 * Prueba el encierro con sus carpetas de programas (D-278). Si con ellas no arranca y sin ellas sí, se queda con las que arrancan
 * una a una (y con las del PATH que siguen dentro) y dice cuáles quita: así el agente trabaja aunque una no se deje montar (un
 * AppImage montado con FUSE, sin comprobar). Si tampoco arranca sin ellas, `fallo`: el encierro no funciona.
 */
export async function probarConProgramas(e: Encierro): Promise<{ fallo: string } | { encierro: Encierro; quitadas: string[] }> {
  const todo = await probarEncierro(e)
  if (todo === null) return { encierro: e, quitadas: [] }
  const montar = e.programas?.montar ?? []
  if (montar.length === 0) return { fallo: todo }
  const sin: Encierro = { ...e, programas: { montar: [], path: [] } }
  const sinEllas = await probarEncierro(sin)
  if (sinEllas !== null) return { fallo: sinEllas }
  const quedan: string[] = []
  for (const d of montar) if ((await probarEncierro({ ...sin, programas: { montar: [d], path: [] } })) === null) quedan.push(d)
  const path = (e.programas?.path ?? []).filter((p) => problemaDeCarpetaDelPath(p, quedan, e.proyecto) === null)
  const juntas: Encierro = { ...e, programas: { montar: quedan, path } }
  if (quedan.length > 0 && (await probarEncierro(juntas)) === null) return { encierro: juntas, quitadas: montar.filter((d) => !quedan.includes(d)) }
  return { encierro: sin, quitadas: montar }
}
