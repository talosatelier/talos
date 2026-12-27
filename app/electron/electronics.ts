// Electronics: launches the separate program `python -m talos_trabajadores.electronics` (contracts/electronics), which reads a design, checks
// it and leaves in a folder of the app all that is needed to draw it. It writes nothing in the project. The page names things (an example, a
// design of `<project>/electronics/`, a file of the contract) and never sends or receives paths of the computer: they are put here. Launching,
// following and stopping the program is what `programa-aparte.ts` does for all of them. Without Electron: tested with `node --test`.

import { createHash } from 'node:crypto'
import { constants } from 'node:fs'
import { mkdir, mkdtemp, open, readdir, realpath, rm } from 'node:fs/promises'
import { join, sep } from 'node:path'
import { no, objeto, ProgramaAparte, setupCommand, type Contesta, type DatosPrograma, type EstadoPrograma, type Palabras, type Sitio } from './programa-aparte.ts'
import { idioma, t as tr } from '../src/idioma/idioma.ts'
import type { About, DesignEntry, DesignList, WhatCan } from '../src/electronics/bridge.ts'
import { isDesignId, nameIn, readDesignRef, readWhatCan, sizeLimit } from '../src/electronics/read.ts'

/** The folder of the project where its designs are, and in it that of the parts it brings. */
const FOLDER = 'electronics'
const PARTS = 'parts'
/** What the program answers when it has left the design in the folder it was given (contract). */
const PREVIEW = 'preview'
/** The most a design of the project may take (contract). */
const MAX_DESIGN = 16 << 20
/** And one of its parts (contract). */
const MAX_PART = 1 << 20
const MAX_DESIGNS = 200
/** How long a disk is waited for. */
const DISK_MS = 20_000

export type Request = About
export interface Finished extends About {
  /** Of the design of the project it was opened from and of the parts it brings, as they were just before; null in an example, or if it could not be read. */
  sha256: string | null
  /** Goes up each time one is opened: the same one opened again is another. */
  turn: number
}
export interface CanDo { electronics: WhatCan | null; why: string | null }
export type State = EstadoPrograma<Request, Finished>
type Refused = Extract<Contesta, { ok: false }>

export interface ElectronicsData extends DatosPrograma<Request, Finished> {
  /** Where the design that is open is left: a folder of the app, outside the project. */
  previewFolder: string
  /** The time, for the tests. */
  now?: () => number
}

const WORDS: Palabras = {
  sinModulo: () => tr('electronics.program.noModule', { command: setupCommand() }),
  noContesta: () => tr('electronics.program.noAnswer'),
  peticionMala: () => tr('electronics.program.badRequest'),
  cambioProyecto: () => tr('resto.sim.cambioProyecto'),
  ocupado: () => tr('electronics.program.busy'),
  sinProyecto: () => tr('resto.sim.sinProyecto'),
  paradoAntes: () => tr('resto.sim.paradoAntes'),
  noLee: () => tr('resto.sim.noLee'),
  sinPorque: () => tr('electronics.program.noReason'),
  cortado: (codigo) => tr('electronics.program.cut', { codigo }),
  noSeEntiende: () => tr('electronics.program.notUnderstood'),
}

/** Whatever the disk takes, up to the limit: past it, it fails with `ETIMEDOUT`. */
async function inTime<T>(p: Promise<T>): Promise<T> {
  let clock: NodeJS.Timeout | undefined
  try {
    return await Promise.race([p, new Promise<never>((_, fails) => { clock = setTimeout(() => fails(Object.assign(new Error('the disk does not answer'), { code: 'ETIMEDOUT' })), DISK_MS) })])
  } finally {
    clearTimeout(clock)
  }
}
/** The same; null if it does not answer or fails. */
const within = <T>(p: Promise<T>): Promise<T | null> => inTime(p).catch(() => null)
const codeOf = (e: unknown): string => (e as NodeJS.ErrnoException).code ?? '?'

/**
 * A normal file of that folder of at most `max` bytes, without following links or waiting for whoever writes in a pipe. With its mark: which
 * file it is, how big and when it was last written. If it is that of `known`, it is not read: no bytes.
 */
async function readMarked(folder: string, file: string, max: number, known?: string): Promise<{ mark: string; written: number; bytes: Buffer | null }> {
  const path = await realpath(join(folder, file))
  if (!path.startsWith(folder + sep)) throw new Error(file)
  const f = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const s = await f.stat({ bigint: true })
    if (!s.isFile() || s.size > max) throw new Error(file)
    const mark = [s.dev, s.ino, s.size, s.mtimeNs, s.ctimeNs].join(':')
    const written = Number(s.mtimeNs > s.ctimeNs ? s.mtimeNs : s.ctimeNs) / 1e6
    if (mark === known) return { mark, written, bytes: null }
    const b = await f.readFile()
    if (b.length > max) throw new Error(file)
    return { mark, written, bytes: b }
  } finally {
    await f.close()
  }
}
const readNormal = async (folder: string, file: string, max: number): Promise<Buffer> => (await readMarked(folder, file, max)).bytes!

const hashOf = (b: Uint8Array | string): string => createHash('sha256').update(b).digest('hex')

/** Some editors put a mark in front of a text: the program goes past it. */
const jsonOf = (b: Buffer): unknown => JSON.parse(b.toString('utf8').replace(/^\uFEFF/, ''))

/** It is there and it is not a folder of the project. */
class Outside extends Error {}
/** A folder of the project, where it really is: a link takes it to another one of the project, and to nowhere else. As the program does. */
async function folderOf(project: string, ...name: string[]): Promise<string> {
  const folder = await realpath(join(project, ...name))
  if (!folder.startsWith(project + sep)) throw new Outside(name.join(sep))
  return folder
}

/** What is looked at of a design or of a part: its fingerprint, its name and the parts it names. */
interface Facts { hash: string; name: DesignEntry['name']; parts: string[] }
function factsOf(b: Buffer): Facts {
  const facts: Facts = { hash: hashOf(b), name: null, parts: [] }
  try {
    const x = jsonOf(b)
    const all = objeto(x)?.components
    if (Array.isArray(all)) facts.parts = [...new Set(all.map((c) => objeto(c)?.part).filter((p) => typeof p === 'string'))].sort()
    facts.name = nameIn(x)
  } catch { /* half written, or not a design: its row says that it cannot be read, and the program, what is wrong in it */ }
  return facts
}

/** A disk may write down the time by twos of a second: what was written less than this ago could change again with the same mark. */
const SETTLED_MS = 3000
/** What was read of each file, so as not to read it again while it is the same one: the list is asked for each time the window comes back. */
class Remembered {
  private known = new Map<string, Facts & { mark: string }>()
  private seen = new Set<string>()
  private readonly now: () => number
  constructor(now: () => number = Date.now) {
    this.now = now
  }

  async of(folder: string, file: string, max: number): Promise<Facts> {
    const path = join(folder, file)
    const before = this.known.get(path)
    const { mark, written, bytes } = await readMarked(folder, file, max, before?.mark)
    this.seen.add(path)
    if (bytes === null) return before!
    const facts = factsOf(bytes)
    if (this.now() - written > SETTLED_MS) this.known.set(path, { ...facts, mark })
    else this.known.delete(path)
    return facts
  }

  /** What has not been looked at since the last time is no longer there, or is of another project. */
  forget(): void {
    for (const path of this.known.keys()) if (!this.seen.has(path)) this.known.delete(path)
    this.seen = new Set()
  }
}

interface Parts { folder: string; ids: ReadonlySet<string> }
/** The parts written beside the designs, by their id; null if they cannot be read. */
async function partsIn(project: string): Promise<Parts | null> {
  try {
    const folder = await inTime(folderOf(project, FOLDER, PARTS))
    return { folder, ids: new Set((await inTime(readdir(folder))).flatMap((x) => (x.endsWith('.json') && isDesignId(x.slice(0, -5)) ? [x.slice(0, -5)] : []))) }
  } catch (e) {
    return codeOf(e) === 'ENOENT' ? { folder: '', ids: new Set() } : null
  }
}

/** Of a design and of those parts of the project it names: any of them changes, and it is another one. Null: they cannot be read, and it is not known. */
async function fingerprint(design: Facts, parts: Parts | null, files: Remembered): Promise<string | null> {
  if (parts === null) return null
  const each = await Promise.all(design.parts.filter((p) => parts.ids.has(p)).map(async (p) => {
    try {
      return `${p} ${(await inTime(files.of(parts.folder, `${p}.json`, MAX_PART))).hash}`
    } catch (e) {
      // It is not a file, it is too big, it goes out of the project or it has just gone: the program does not take it either.
      return ['?', 'ENOENT', 'ELOOP'].includes(codeOf(e)) ? `${p} unread` : null
    }
  }))
  if (each.includes(null)) return null
  return each.length === 0 ? design.hash : hashOf([design.hash, ...each].join('\n'))
}

export class Electronics extends ProgramaAparte<Request, CanDo, ElectronicsData, Finished> {
  protected readonly modulo = 'talos_trabajadores.electronics'
  protected readonly palabras = WORDS
  protected readonly codigoSinPrograma = 'sin_programa'
  protected readonly registro = { alPreguntar: '[talos] electronics', alHacer: '[talos] electronics' }
  protected override readonly largoFallo = 4000
  protected override readonly conCodigo = true
  // It does not heed the signal while it loads its libraries; with less, it is killed without clearing what it had half done.
  protected override readonly esperaAlParar = 5000
  /** Where the design that is open is. */
  private preview: string | null = null
  private opened = 0
  /** That of the one being opened: it is only kept if it ends well. */
  private making: string | null = null
  private files: Remembered | null = null

  protected leerQuePuede(lines: Record<string, unknown>[]): CanDo | null {
    const x = lines.find((l) => objeto(l.electronics))
    try {
      return x ? { electronics: readWhatCan(x.electronics), why: null } : null
    } catch (e) {
      return { electronics: null, why: tr('electronics.notUnderstood', { where: (e as Error).message }) }
    }
  }

  protected conNada(why: string): CanDo {
    return { electronics: null, why }
  }

  protected vale(q: CanDo): boolean {
    return q.electronics !== null
  }

  /** In the language of the window if it comes in both; if not, as it comes. */
  protected override porque(failure: Record<string, unknown>): unknown {
    const own = objeto(failure.texts)?.[idioma()]
    return typeof own === 'string' && own.trim() !== '' ? own : failure.text
  }

  do(x: unknown, turn: unknown = this.turno): Promise<Contesta> {
    let request: Request | null = null
    try {
      const o = objeto(x)
      if (o?.do === 'open') request = { do: 'open', design: readDesignRef(o.design) }
    } catch { /* it is not a design: said below */ }
    return this.empezar(request, turn)
  }

  /** The program is the one that says that a design is not there, or what is wrong in it. */
  protected impide(): Promise<string | null> {
    return Promise.resolve(null)
  }

  /** An example is of no project: without one, the program is given the folder of the previews, which it does not look at. */
  protected override folderFor(p: Request): string | null {
    return super.folderFor(p) ?? (p.design.source === 'example' ? this.d.previewFolder : null)
  }

  protected override poner(e: State): void {
    // It has failed or it has been stopped: what it left half made goes with it.
    if (e.estado === null && this.making !== null) {
      if (this.making !== this.preview) void within(rm(this.making, { recursive: true, force: true }))
      this.making = null
    }
    super.poner(e)
  }

  protected hacer(p: Request, project: string, where: Sitio, mine: number): void {
    // Its folder is made on the way: it is waited for as if it were part of the program.
    void this.prepare(p, project).then(({ folder, sha256 }) => {
      if (this.vuelta !== mine) return void within(rm(folder, { recursive: true, force: true }))
      this.making = folder
      const args = ['make', '--project', project, '--request', JSON.stringify({ do: 'open', design: p.design }), '--preview', folder]
      this.correr(this.lanzar(where, args), p, mine, (said) => this.finish(p, mine, folder, sha256, said))
    }).catch((e: unknown) => {
      if (this.vuelta !== mine) return
      this.vuelta++
      console.warn(`${this.registro.alHacer}: ${String(e)}`)
      this.poner({ estado: null, fallo: { ...p, texto: this.palabras.cortado((e as NodeJS.ErrnoException).code ?? '?') } })
    })
  }

  private async prepare(p: Request, project: string): Promise<{ folder: string; sha256: string | null }> {
    // Read before the program does: if somebody writes it in between, it is said that it has changed, and never the other way round.
    const sha256 = p.design.source === 'project' ? await within(this.fingerprintOf(project, p.design.id)) : null
    // A new folder each time: whoever is reading the one before does not find half of each.
    await mkdir(this.d.previewFolder, { recursive: true })
    return { folder: await mkdtemp(join(this.d.previewFolder, 'design-')), sha256 }
  }

  private get remembered(): Remembered {
    return (this.files ??= new Remembered(this.d.now))
  }

  private async fingerprintOf(project: string, id: string): Promise<string | null> {
    const root = await realpath(project)
    return fingerprint(await this.remembered.of(await folderOf(root, FOLDER), `${id}.json`, MAX_DESIGN), await partsIn(root), this.remembered)
  }

  private finish(p: Request, mine: number, folder: string, sha256: string | null, said: Record<string, unknown>): void {
    if (this.vuelta !== mine) return
    this.vuelta++
    const good = said.id === PREVIEW
    if (good) this.preview = folder
    void this.clearPreviews(this.preview)
    this.poner(good ? { estado: null, fallo: null, hecho: { ...p, sha256, turn: ++this.opened } } : { estado: null, fallo: { ...p, texto: this.palabras.noSeEntiende() } })
  }

  /** Those of designs opened before, and those of a TALOS that was closed all of a sudden. */
  private async clearPreviews(keep: string | null): Promise<void> {
    const all = await within(readdir(this.d.previewFolder)) ?? []
    for (const x of all) {
      const folder = join(this.d.previewFolder, x)
      if (x.startsWith('design-') && folder !== keep) await within(rm(folder, { recursive: true, force: true }))
    }
  }

  /** On changing project or closing: the design that was open was of the other one. */
  override async parar(): Promise<void> {
    await super.parar()
    this.preview = null
    await this.clearPreviews(null)
  }

  /** A file of the design that is open, by its name in the contract. */
  async read(x: unknown): Promise<{ ok: true; bytes: Uint8Array } | Refused> {
    const file = objeto(x)?.file
    const max = sizeLimit(file)
    if (typeof file !== 'string' || max === null) return no('peticion_mala', this.palabras.peticionMala()) as Refused
    const b = this.preview && await within(realpath(this.preview).then((folder) => readNormal(folder, file, max)))
    return b ? { ok: true, bytes: new Uint8Array(b) } : (no('no_esta', tr('electronics.program.fileGone', { file })) as Refused)
  }

  /**
   * The designs of the open project, by their name. One that cannot be read is said, never left out; nor is a file whose name a design cannot
   * have. That there are none is only said if their folder is not there or has none; otherwise, why it is not known. What is in the folder of
   * its parts is not a design.
   */
  async list(): Promise<DesignList> {
    const project = this.d.proyecto()
    const nothing: DesignList = { designs: [], misnamed: [], more: 0, project: project !== null, trouble: null }
    if (project === null) return nothing
    let root: string
    let folder: string
    let files: string[]
    try {
      root = await inTime(realpath(project))
    } catch (e) {
      return { ...nothing, trouble: tr('electronics.list.failed', { why: codeOf(e) }) }
    }
    try {
      folder = await inTime(folderOf(root, FOLDER))
      files = (await inTime(readdir(folder))).filter((x) => /\.json$/i.test(x)).sort()
    } catch (e) {
      const why = codeOf(e)
      if (why === 'ENOENT') return nothing
      return { ...nothing, trouble: e instanceof Outside || why === 'ENOTDIR' ? tr('electronics.list.outside') : why === 'EACCES' || why === 'EPERM' ? tr('electronics.list.permission') : tr('electronics.list.failed', { why }) }
    }
    const named = (x: string) => x.endsWith('.json') && isDesignId(x.slice(0, -5))
    const names = files.filter(named).map((x) => x.slice(0, -5))
    const misnamed = files.filter((x) => !named(x))
    const more = names.splice(MAX_DESIGNS).length + misnamed.splice(MAX_DESIGNS).length
    const designs: DesignEntry[] = []
    const parts = await partsIn(root)
    for (const id of names) {
      const facts = await within(this.remembered.of(folder, `${id}.json`, MAX_DESIGN))
      designs.push({ id, name: facts?.name ?? null, sha256: facts && await within(fingerprint(facts, parts, this.remembered)) })
    }
    this.remembered.forget()
    return { ...nothing, designs, misnamed, more }
  }
}
