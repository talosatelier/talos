// Makes the copy of a project from an earlier TALOS with the names of now: it launches `talos convert PROJECT NEW_FOLDER --json`
// and says how it ended. It is treated like the other separate programs (`programa-aparte.ts`): in its own group, one at a
// time, and stopped whole when asked to and when the app closes. The project is not touched by anybody: `talos` only reads
// it, and leaves the copy whole or not at all. Without Electron: it is tested with `node --test`.

import { spawn, type ChildProcess } from 'node:child_process'
import { basename, dirname, join } from 'node:path'
import { buscarTrabajadores, objeto, pararGrupo, texto } from './programa-aparte.ts'
import { conDelante, type Programas } from './programas.ts'
import type { EnDisco } from './proyectos.ts'
import { t, type ClaveSimple } from '../src/idioma/idioma.ts'

export type Converted =
  /**
   * `stopped`: it was asked to stop when it had already finished. `links`: what was a link, and is not in the copy. `loads`: the loads
   * files, which carry the fingerprint of a `simulate` that has to be run again.
   */
  | { done: true; stopped: boolean; links: string[]; loads: string[] }
  | { done: false; stopped: true }
  | { done: false; stopped: false; why: string }

const FORMAT = 'talos-convert/1'
/** More than this is not an answer of its own. */
const MAX_ANSWER = 8 * 1024 * 1024
/** Time to undo what it had half copied: killed, it would leave its hidden folder next to the copy. */
const GRACE = 8000
/** Of a list (what it does not understand, the links it leaves out), those that are named; the rest are counted. */
const MAX_NAMED = 3
const MAX_LENGTH = 300
const LAST_NAME = 9

/** What the page says for each code. Any other goes with the words of the program. */
const REASONS: Readonly<Record<string, ClaveSimple>> = {
  folder_exists: 'convert.why.folderExists', folder_inside: 'convert.why.folderInside', no_space: 'convert.why.noSpace', disk: 'convert.why.disk',
  not_set_up: 'convert.why.notSetUp', already_new: 'convert.why.alreadyNew', not_a_folder: 'convert.why.notAFolder', not_whole: 'convert.why.notWhole',
}

export interface ConverterData {
  programs: () => Programas
  env: Readonly<Record<string, string | undefined>>
  /** Whether there is one in progress, each time it changes. */
  tell: (converting: boolean) => void
  grace?: number
}

function readAnswer(output: string): Record<string, unknown> | null {
  for (const l of output.split('\n')) {
    try {
      const x = objeto(JSON.parse(l))
      if (x?.format === FORMAT) return x
    } catch {
      // not an answer
    }
  }
  return null
}

/** The first ones, and how many more there are. */
export function shortList(all: readonly string[]): string {
  const list = all.slice(0, MAX_NAMED).join(' · ')
  const n = all.length - MAX_NAMED
  return n > 0 ? t('convert.more', { list, n }) : list
}

function whyNot(x: Record<string, unknown>): string {
  const code = typeof x.code === 'string' ? x.code : ''
  if (Object.hasOwn(REASONS, code)) return t(REASONS[code]!)
  const problems = (Array.isArray(x.problems) ? x.problems : []).flatMap((p) => {
    const said = texto(objeto(p)?.text, MAX_LENGTH)
    const path = texto(objeto(p)?.path, MAX_LENGTH)
    return said === null ? [] : [path === null ? said : `${path}: ${said}`]
  })
  if (problems.length > 0) return t('convert.why.notUnderstood', { list: shortList(problems) })
  const said = texto(x.text) ?? t('convert.why.unknown')
  return /[.!?…]$/.test(said) ? said : `${said}.`
}

/** The path in the copy if the converter says it, and if not, the one in the project. */
const pathsWith = (all: unknown, ...codes: string[]): string[] => (Array.isArray(all) ? all : []).flatMap((y) => {
  const o = objeto(y)
  const path = texto(o?.new_path, MAX_LENGTH) ?? texto(o?.path, MAX_LENGTH)
  return path !== null && codes.includes(String(o?.code)) ? [path] : []
})

export class Converter {
  private readonly d: ConverterData
  private child: ChildProcess | null = null
  private stopping: Promise<void> | null = null

  constructor(d: ConverterData) {
    this.d = d
  }

  convert(project: string, target: string): Promise<Converted> {
    const no = (why: string): Converted => ({ done: false, stopped: false, why })
    if (this.child) return Promise.resolve(no(t('convert.busy')))
    const { talos, ejecutores, path, ...rest } = this.d.programs()
    if (talos === null) return Promise.resolve(no(t('convert.why.noTalos')))
    const where = buscarTrabajadores(rest)
    if ('motivo' in where) return Promise.resolve(no(t('convert.why.missing', { reason: where.motivo })))
    return new Promise((ready) => {
      const env = { ...this.d.env, PATH: conDelante(path, this.d.env.PATH), ...(ejecutores ? { TALOS_EXECUTORS: ejecutores } : {}) }
      let h: ReturnType<typeof start>
      let output = ''
      let tooLong = false
      let errors = ''
      // Not from the folder of the project: nothing of it is executed.
      const start = () => spawn(talos, ['convert', project, target, '--json'], { cwd: '/', env: env as NodeJS.ProcessEnv, stdio: ['ignore', 'pipe', 'pipe'], detached: true, windowsHide: true })
      try {
        h = start()
        h.stdout.setEncoding('utf8').on('data', (s: string) => {
          if (tooLong) return
          output += s
          if (output.length <= MAX_ANSWER) return
          tooLong = true
          output = ''
          void pararGrupo(h, this.d.grace ?? GRACE)
        })
        h.stderr.setEncoding('utf8').on('data', (s: string) => { errors = (errors + s).slice(-4000) })
      } catch (e) {
        // The system may refuse on the spot (no memory, no descriptors).
        return ready(no(t('convert.why.cut', { code: (e as NodeJS.ErrnoException).code ?? '?' })))
      }
      this.child = h
      this.d.tell(true)
      let said = false
      const finish = (code: number | string | null) => {
        if (said) return
        said = true
        const stopped = this.stopping !== null
        this.child = null
        this.d.tell(false)
        const x = tooLong ? null : readAnswer(output)
        // What the person has to do something about: the copy may need the links, and `holds` rejects loads with the old fingerprint.
        if (code === 0 && x?.done === true) {
          return ready({ done: true, stopped, links: pathsWith(x.left_out, 'link', 'not_a_file'), loads: pathsWith(x.warnings, 'loads') })
        }
        if (stopped) return ready({ done: false, stopped })
        if (errors) console.warn(`[talos] when converting: ${errors.trim()}`)
        ready(no(x && x.done !== true ? whyNot(x) : code === 0 || tooLong ? t('convert.why.garbled') : t('convert.why.cut', { code: code ?? '?' })))
      }
      // Whatever it leaves alive when it ends, out: it would hold its output and this would never end.
      h.once('exit', () => void pararGrupo(h, 0))
      h.once('error', (e) => finish((e as NodeJS.ErrnoException).code ?? null))
      h.once('close', (code, signal) => finish(code ?? signal))
    })
  }

  hayVivos(): boolean {
    return this.child !== null
  }

  /** Stops the one in progress; it is fulfilled when nothing of it is left alive. */
  parar(): Promise<void> {
    const h = this.child
    if (!h) return Promise.resolve()
    this.stopping ??= pararGrupo(h, this.d.grace ?? GRACE)
      .then(() => (this.child === h ? new Promise<void>((ready) => h.once('close', () => ready())) : undefined))
      .finally(() => { this.stopping = null })
    return this.stopping
  }

  /** Last resort, when the process ends: nothing is left alive. */
  matar(): void {
    if (this.child) void pararGrupo(this.child, 0)
  }
}

/** The name proposed for the copy: next to the project, with a suffix, and one that is not taken as far as the disk says. */
export async function freeName(project: string, onDisk: (path: string) => Promise<EnDisco>): Promise<string> {
  const name = join(dirname(project), t('convert.suggested', { name: basename(project) }))
  for (let n = 1; n < LAST_NAME; n++) {
    const path = n === 1 ? name : `${name}-${n}`
    if ((await onDisk(path)) !== true) return path
  }
  return `${name}-${LAST_NAME}`
}
