// Machining: launches the separate program `python -m talos_trabajadores.machining` (contracts/machining), which leaves
// `<project>/machining/<id>/`, and serves the page what is in it. The page names things (an id, a file of the contract) and never sends or
// receives paths of the computer: they are put here. Launching, following and stopping the program is what `programa-aparte.ts` does for
// all of them. The G-code is only shown, in its folder, once the safety list is confirmed. Without Electron: tested with `node --test`.

import { createHash } from 'node:crypto'
import { constants, createReadStream } from 'node:fs'
import { lstat, mkdir, mkdtemp, open, readdir, realpath, rename, rm, stat, writeFile } from 'node:fs/promises'
import { join, sep } from 'node:path'
import { no, objeto, opcion, ProgramaAparte, type Contesta, type DatosPrograma, type EstadoPrograma, type Palabras, type Sitio } from './programa-aparte.ts'
import { idioma, t as tr } from '../src/idioma/idioma.ts'
import { errorsOf, isPlanId, readLeft, readPart, readPlanIn, readRequest, readWhatCan, sizeLimit, summaryOf } from '../src/machining/read.ts'
import type { About, MachiningRequest, PartRef, Plan, PlanList, PlanSummary, WhatCan } from '../src/machining/types.ts'

/** The folder of the project where the plans are, and where the program leaves what is brought in from outside. */
const FOLDER = 'machining'
const IMPORTED = 'imported'
/** Name of the folder looked at when it is not a plan (contract). */
const PREVIEW = 'preview'
/** `{"sheet.es.pdf": sha256}`, beside them: the program sets the folder aside if one no longer matches. */
const PRINTED = 'printed.json'
/** The size and the sha256 of each file of the plan, as the program left it. */
const LEFT = 'machining.json'
const MAX_LEFT = 4 << 20
/** The request goes as one argument: the system takes up to 128 KB in one. */
const MAX_REQUEST = 100_000
const MAX_PLANS = 200
const MAX_SOLID = 512 * 1024 * 1024
/** How long the disk of the project is waited for. */
const DISK_MS = 20_000

export type Request = About
export interface Finished extends About { id: string; setAside: string | null }
export interface CanDo { machining: WhatCan | null; why: string | null }
export type State = EstadoPrograma<Request, Finished>
/** Undefined: it could not be asked. */
type Solids = (assembly: string) => Promise<Map<string, string | null> | null | undefined>
type Refused = Extract<Contesta, { ok: false }>
type Answer<T> = ({ ok: true } & T) | Refused

export interface MachiningData extends DatosPrograma<Request, Finished> {
  /** The parts of that assembly of the open project, each with its solid; null if there is no such assembly. */
  parts: (assembly: string) => Promise<Map<string, string | null> | null>
  /** Where the part being looked at is left: a folder of the app, outside the project. */
  previewFolder: string
  /** The person chooses a STEP or DXF file with the dialog of the system; null if they do not. */
  pickFile: () => Promise<string | null>
  /** Points at that file in the file manager. */
  show: (path: string) => void
  /** That page (a file) as a PDF. */
  print: (html: string) => Promise<Uint8Array>
}

const WORDS: Palabras = {
  sinModulo: () => tr('machining.program.noModule'),
  noContesta: () => tr('machining.program.noAnswer'),
  peticionMala: () => tr('machining.program.badRequest'),
  cambioProyecto: () => tr('resto.sim.cambioProyecto'),
  ocupado: () => tr('machining.program.busy'),
  sinProyecto: () => tr('resto.sim.sinProyecto'),
  paradoAntes: () => tr('resto.sim.paradoAntes'),
  noLee: () => tr('resto.sim.noLee'),
  sinPorque: () => tr('machining.program.noReason'),
  cortado: (codigo) => tr('machining.program.cut', { codigo }),
  noSeEntiende: () => tr('machining.program.notUnderstood'),
}

/** Whatever the disk takes, up to the limit; null if it does not answer or fails. */
async function within<T>(p: Promise<T>, ms = DISK_MS): Promise<T | null> {
  let clock: NodeJS.Timeout | undefined
  try {
    return await Promise.race([p, new Promise<null>((done) => { clock = setTimeout(() => done(null), ms) })])
  } catch {
    return null
  } finally {
    clearTimeout(clock)
  }
}

/** The real path of that file of a folder. Fails if it is not there or if a link takes it out. */
async function inside(folder: string, file: string): Promise<string> {
  const path = await realpath(join(folder, file))
  if (!path.startsWith(folder + sep)) throw new Error(file)
  return path
}

/** A normal file of at most `max` bytes, without following links or waiting for whoever writes in a pipe. */
async function readNormal(path: string, max: number): Promise<Buffer> {
  const f = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK)
  try {
    const s = await f.stat()
    if (!s.isFile() || s.size > max) throw new Error('file')
    const b = await f.readFile()
    if (b.length > max) throw new Error('file')
    return b
  } finally {
    await f.close()
  }
}

const hashOf = (b: Uint8Array): string => createHash('sha256').update(b).digest('hex')

async function sha256Of(path: string): Promise<string> {
  const h = createHash('sha256')
  for await (const piece of createReadStream(path)) h.update(piece as Buffer)
  return h.digest('hex')
}

/** The fingerprints of the PDF made here: one that does not match has something of the person, and is never written over or deleted. */
async function printedIn(folder: string): Promise<Record<string, string>> {
  try {
    const x = objeto(JSON.parse((await readNormal(join(folder, PRINTED), 10_000)).toString('utf8')))
    return Object.fromEntries(Object.entries(x ?? {}).filter((y): y is [string, string] => /^sheet\.(en|es)\.pdf$/.test(y[0]) && typeof y[1] === 'string'))
  } catch {
    return {}
  }
}

/** Leaves the PDF there was with another name if it is not known to be as it was made. */
async function keepNotes(folder: string, pdf: string, made: string | undefined): Promise<void> {
  const path = join(folder, pdf)
  const now = await lstat(path).catch(() => null)
  if (!now || (now.isFile() && made !== undefined && (await sha256Of(path)) === made)) return
  const taken = new Set(await readdir(folder))
  let n = 1
  while (taken.has(pdf.replace(/pdf$/, `${n}.pdf`))) n++
  await rename(path, join(folder, pdf.replace(/pdf$/, `${n}.pdf`)))
}

/** Whole or not at all. The folder may come from somebody else: a link left where the half goes is taken away, never followed. */
async function writeWhole(path: string, data: string | Uint8Array): Promise<void> {
  const half = `${path}.partial`
  try {
    await rm(half, { force: true })
    await writeFile(half, data, { flag: 'wx' })
    await rename(half, path)
  } finally {
    await rm(half, { force: true })
  }
}

/** Why it could not be printed or saved, in plain words: the rest goes to the log. */
function whyNoPdf(e: unknown): string {
  const { code } = e as NodeJS.ErrnoException
  if (code === 'EACCES' || code === 'EPERM' || code === 'EROFS') return tr('machining.program.pdfNotAllowed')
  return code === 'ENOSPC' || code === 'EDQUOT' ? tr('machining.program.pdfNoSpace') : tr('machining.program.noPdf')
}

/** A plan as it was read: its folder and the fingerprint of its `plan.json`, which say it is still the same one. */
interface Found { plan: Plan; aside: string | null; folder: string; sha256: string }

export class Machining extends ProgramaAparte<Request, CanDo, MachiningData, Finished> {
  protected readonly modulo = 'talos_trabajadores.machining'
  protected readonly palabras = WORDS
  protected readonly codigoSinPrograma = 'sin_programa'
  protected readonly registro = { alPreguntar: '[talos] machining', alHacer: '[talos] machining' }
  protected override readonly largoFallo = 4000
  protected override readonly conCodigo = true
  // It does not heed the signal while it loads its libraries; with less, it is killed without clearing what it had half done.
  protected override readonly esperaAlParar = 5000
  protected override readonly acabaAunqueSePare = true
  private last: WhatCan | null = null
  /** What is launched for each order; what travels to the page is only what it is and of which part. */
  private readonly launch = new WeakMap<Request, { request: MachiningRequest } | { file: string }>()
  /** Where the last part looked at is. */
  private preview: string | null = null
  private readonly hashes = new Map<string, { size: number; mtime: number; sha256: string }>()
  private printing = false

  /** What would be lost by changing project now. Looking at a part or bringing one in takes little, and is done again. */
  atWork(): 'plan' | 'pdf' | null {
    return this.printing ? 'pdf' : this.ahora().estado?.do === 'plan' ? 'plan' : null
  }

  protected leerQuePuede(lines: Record<string, unknown>[]): CanDo | null {
    const x = lines.find((l) => objeto(l.machining))
    try {
      return x ? { machining: readWhatCan(x.machining), why: null } : null
    } catch (e) {
      return { machining: null, why: tr('machining.notUnderstood', { where: (e as Error).message }) }
    }
  }

  protected conNada(why: string): CanDo {
    return { machining: null, why }
  }

  /** While a program of the optional ones is missing it is asked again: it may have been installed. */
  protected vale(q: CanDo): boolean {
    this.last = q.machining
    return q.machining !== null && Object.values(q.machining.programs).every((p) => p.available)
  }

  /** In the language of the window if it comes in both; if not, as it comes. */
  protected override porque(failure: Record<string, unknown>): unknown {
    const own = objeto(failure.texts)?.[idioma()]
    return typeof own === 'string' && own.trim() !== '' ? own : failure.text
  }

  do(x: unknown, turn: unknown = this.turno): Promise<Contesta> {
    return this.empezar(this.understand(x), turn)
  }

  private understand(x: unknown): Request | null {
    const o = objeto(x)
    try {
      if (o?.do === 'inspect') return { do: 'inspect', part: readPart(o.part) }
      if (o?.do !== 'plan') return null
      const request = readRequest(o)
      if (JSON.stringify(request).length > MAX_REQUEST) return null
      const mine: Request = { do: 'plan', part: request.part }
      this.launch.set(mine, { request })
      return mine
    } catch {
      return null
    }
  }

  async importFile(turn: unknown = this.turno): Promise<Contesta> {
    if (this.e.estado) return no('ocupado', this.palabras.ocupado())
    const file = await this.d.pickFile()
    if (file === null) return no('cancelado', tr('machining.program.nothingChosen'))
    const mine: Request = { do: 'import', part: null }
    this.launch.set(mine, { file })
    return this.empezar(mine, turn)
  }

  protected async impide(p: Request): Promise<string | null> {
    if (p.part?.source === 'assembly') return (await this.d.parts(p.part.assembly!))?.has(p.part.id) ? null : tr('machining.program.partGone')
    if (p.part?.source !== 'library') return null
    const can = this.last ?? (await this.quePuede()).machining
    return can === null || can.library.some((x) => x.id === p.part!.id) ? null : tr('machining.program.notInLibrary')
  }

  protected hacer(p: Request, project: string, where: Sitio, mine: number): void {
    // The folder of the preview is made on the way: it is waited for as if it were part of the program.
    void this.args(p, project).then(({ args, preview }) => {
      if (this.vuelta !== mine) return
      this.correr(this.lanzar(where, args), p, mine, (said) => this.finish(p, mine, preview, said))
    }).catch((e: unknown) => {
      if (this.vuelta !== mine) return
      this.vuelta++
      console.warn(`${this.registro.alHacer}: ${String(e)}`)
      this.poner({ estado: null, fallo: { ...p, texto: this.palabras.cortado((e as NodeJS.ErrnoException).code ?? '?') } })
    })
  }

  private async args(p: Request, project: string): Promise<{ args: string[]; preview: string | null }> {
    const more = this.launch.get(p)
    if (more && 'file' in more) return { args: ['import', '--project', project, ...opcion('--file', more.file)], preview: null }
    if (more) return { args: ['make', '--project', project, '--request', JSON.stringify({ do: 'plan', ...more.request })], preview: null }
    // A new folder each time: whoever is reading the one before does not find half of each.
    await mkdir(this.d.previewFolder, { recursive: true })
    const folder = await mkdtemp(join(this.d.previewFolder, 'part-'))
    return { args: ['make', '--project', project, '--request', JSON.stringify({ do: 'inspect', part: p.part }), '--preview', folder], preview: folder }
  }

  private async finish(p: Request, mine: number, preview: string | null, said: Record<string, unknown>): Promise<void> {
    const id = said.id
    const good = p.do === 'inspect' ? id === PREVIEW : p.do === 'plan' ? isPlanId(id) && id !== PREVIEW : typeof id === 'string' && isFileName(id)
    if (good && preview) {
      this.preview = preview
      await this.clearPreviews(preview)
    }
    if (this.vuelta !== mine) return
    this.vuelta++
    if (!good) return this.poner({ estado: null, fallo: { ...p, texto: this.palabras.noSeEntiende() } })
    const aside = said.set_aside
    this.poner({ estado: null, fallo: null, hecho: { ...p, id: id as string, setAside: aside === undefined || aside === null ? null : isPlanId(aside) ? `${FOLDER}/${aside}` : '' } })
  }

  /** Those of parts looked at before, and those of a TALOS that was closed all of a sudden. */
  private async clearPreviews(keep: string | null): Promise<void> {
    const all = await within(readdir(this.d.previewFolder)) ?? []
    for (const x of all) {
      const folder = join(this.d.previewFolder, x)
      if (x.startsWith('part-') && folder !== keep) await within(rm(folder, { recursive: true, force: true }))
    }
  }

  /** On changing project or closing: the part looked at was of the other one. */
  override async parar(): Promise<void> {
    await super.parar()
    this.preview = null
    this.hashes.clear()
    await this.clearPreviews(null)
  }

  private async folderOf(id: string): Promise<string> {
    if (id === PREVIEW && this.preview) return realpath(this.preview)
    const project = this.d.proyecto()
    if (!project || !isPlanId(id) || id === PREVIEW) throw new Error(id)
    const all = join(await realpath(project), FOLDER)
    // One level down and no more: a link in its place does not take the page anywhere else.
    if ((await realpath(join(all, id))) !== join(all, id)) throw new Error(id)
    return join(all, id)
  }

  /** A file of a plan or of the part looked at, by its name in the contract. */
  async read(x: unknown): Promise<Answer<{ bytes: Uint8Array; sha256?: string }>> {
    const o = objeto(x)
    const max = sizeLimit(o?.file)
    if (!o || max === null || typeof o.id !== 'string') return no('peticion_mala', this.palabras.peticionMala()) as Refused
    const { id, file } = o as { id: string; file: string }
    const b = await within((async () => readNormal(await inside(await this.folderOf(id), file), max))())
    return b ? { ok: true, bytes: new Uint8Array(b), ...(file === 'plan.json' ? { sha256: hashOf(b) } : {}) } : (no('no_esta', tr('machining.program.fileGone', { file })) as Refused)
  }

  private async plan(id: string): Promise<Found> {
    const folder = await this.folderOf(id)
    const b = await readNormal(await inside(folder, 'plan.json'), sizeLimit('plan.json')!)
    return { ...readPlanIn(id, JSON.parse(b.toString('utf8'))), folder, sha256: hashOf(b) }
  }

  /** The plan read is still the one in the disk: another TALOS or an agent may make it again in between. */
  private async still({ plan, folder, sha256 }: Found): Promise<boolean> {
    const now = await within(this.plan(plan.id))
    return now !== null && now.folder === folder && now.sha256 === sha256
  }

  /** The plans of the open project, the last one first, and whether the solid of each is still the one it was made from. */
  async list(): Promise<PlanList> {
    const out: PlanList = { plans: [], unreadable: 0, more: 0, imported: [] }
    const project = this.d.proyecto()
    if (!project) return out
    const names = (folder: string) => within(readdir(join(project, FOLDER, folder), { withFileTypes: true })).then((x) => x ?? [])
    const folders = (await names('.')).filter((x) => x.isDirectory() && isPlanId(x.name) && x.name !== IMPORTED && x.name !== PREVIEW)
    // If they do not all fit, the last ones written. A folder without a plan goes first: it is said, never left out.
    if (folders.length > MAX_PLANS) {
      const when = new Map(await Promise.all(folders.map(async ({ name }) => [name, (await within(lstat(join(project, FOLDER, name, 'plan.json'))))?.mtimeMs ?? Number.MAX_VALUE] as const)))
      folders.sort((a, b) => when.get(b.name)! - when.get(a.name)!)
      out.more = folders.splice(MAX_PLANS).length
    }
    const solids = this.asking()
    for (const { name } of folders) {
      const x = await within(this.plan(name))
      // A folder without its plan, or with one that is not understood, is said and not hidden.
      if (!x) out.unreadable++
      else out.plans.push({ ...summaryOf(x.plan), aside: x.aside, sha256: x.sha256, design: await this.design(project, x.plan, solids), files: (await this.asLeft(x)) === true ? 'same' : 'changed' })
    }
    out.plans.sort((a, b) => (Date.parse(b.made_at) || 0) - (Date.parse(a.made_at) || 0))
    out.imported = (await names(IMPORTED)).filter((x) => x.isFile() && isFileName(x.name)).map((x) => x.name).sort()
    return out
  }

  /** Each assembly is asked for once. */
  private asking(): Solids {
    const asked = new Map<string, Promise<Map<string, string | null> | null | undefined>>()
    return (assembly) => {
      const known = asked.get(assembly) ?? this.d.parts(assembly).catch(() => undefined)
      asked.set(assembly, known)
      return known
    }
  }

  /** 'unknown': the disk does not answer, or its file is the same but the project does not say whether it is still the one of that part. */
  private async design(project: string, plan: Plan, solids: Solids): Promise<PlanSummary['design']> {
    const { solid, sha256, ref } = plan.part
    if (solid === null) return 'same'
    let asked = true
    if (ref.source === 'assembly') {
      const parts = await solids(ref.assembly!)
      if (parts === null || (parts && !parts.has(ref.id))) return 'gone'
      if (parts && parts.get(ref.id) !== solid) return 'changed'
      asked = parts !== undefined
    }
    const now = await within((async () => {
      const path = await inside(await realpath(project), solid)
      const s = await stat(path)
      if (!s.isFile() || s.size > MAX_SOLID) throw new Error(solid)
      return this.hashAt(path, s)
    })().catch(() => 'gone' as const))
    // Null: the disk does not answer, which is not the same as its not being there.
    return now === null ? 'unknown' : now === 'gone' ? 'gone' : now !== sha256 ? 'changed' : asked ? 'same' : 'unknown'
  }

  /** The list is read often: a file with the size and the time it had is taken for the same. */
  private async hashAt(path: string, s: { size: number; mtimeMs: number }): Promise<string> {
    const known = this.hashes.get(path)
    if (known && known.size === s.size && known.mtime === s.mtimeMs) return known.sha256
    const hash = await sha256Of(path)
    this.hashes.set(path, { size: s.size, mtime: s.mtimeMs, sha256: hash })
    return hash
  }

  /**
   * Whether `plan.json`, the G-code and `more` are as the program left them: what was simulated is that and nothing else. `fresh`: all is
   * read again, for the one time it matters. Null: the disk does not answer.
   */
  private asLeft({ plan, folder, sha256 }: Found, more: string[] = [], fresh = false): Promise<boolean | null> {
    return within((async () => {
      try {
        const left = readLeft(JSON.parse((await readNormal(await inside(folder, LEFT), MAX_LEFT)).toString('utf8')))
        if (left.get('plan.json')?.sha256 !== sha256) return false
        for (const file of [...plan.gcode.files.map((f) => f.file), ...more]) {
          const was = left.get(file)
          const path = await inside(folder, file)
          const s = await lstat(path)
          if (!was || !s.isFile() || s.size !== was.bytes || (await (fresh ? sha256Of(path) : this.hashAt(path, s))) !== was.sha256) return false
        }
        return true
      } catch {
        return false
      }
    })())
  }

  private async notAsLeft(found: Found, more: string[]): Promise<Refused | null> {
    const intact = await this.asLeft(found, more, true)
    if (intact === true) return null
    const [code, why] = intact === null ? ['no_esta', tr('machining.program.fileGone', { file: LEFT })]
      : (await this.still(found)) ? ['tocado', tr('machining.program.touched')] : ['rehecho', tr('machining.program.remade')]
    return no(code!, why!) as Refused
  }

  /**
   * Why nothing of that plan is given, neither its files nor its sheet: it was made with other rules, it is not as it was left, or its part
   * is not known to be the same one. The page says it too; this is where it is decided.
   */
  private async refusal(project: string, found: Found, more: string[]): Promise<Refused | null> {
    const refuse = (code: string, why: string) => no(code, why) as Refused
    const can = this.last ?? (await this.quePuede()).machining
    if (can === null) return refuse('sin_programa', tr('machining.program.rulesUnknown'))
    if (found.plan.rules === null || found.plan.rules !== can.rules) return refuse('otras_reglas', tr('machining.program.otherRules'))
    // The project may take its time to answer: the files are looked at after it, just before giving them.
    const design = await this.design(project, found.plan, this.asking())
    const touched = await this.notAsLeft(found, more)
    if (touched) return touched
    if (design === 'same') return null
    return refuse('otro_diseno', tr(({ changed: 'machining.program.designChanged', gone: 'machining.program.designGone', unknown: 'machining.program.designUnknown' } as const)[design]))
  }

  /**
   * Points at the first file that is run, of the very plan the page has on screen (`sha256`, of its `plan.json`). Without the safety list
   * confirmed, with an error in the plan or with anything `refusal` finds, nothing is shown.
   */
  async show(x: unknown): Promise<Contesta> {
    const o = objeto(x)
    if (typeof o?.id !== 'string') return no('peticion_mala', this.palabras.peticionMala())
    if (o.confirmed !== true) return no('sin_confirmar', tr('machining.program.notConfirmed'))
    if (typeof o.sha256 !== 'string') return no('peticion_mala', this.palabras.peticionMala())
    const project = this.d.proyecto()
    const found = await within(this.plan(o.id))
    if (!project || !found) return no('no_esta', tr('machining.program.noGcode'))
    if (found.sha256 !== o.sha256) return no('rehecho', tr('machining.program.remade'))
    const { plan, folder } = found
    // No single field is trusted, as on the page: one error anywhere is enough.
    if (!plan.simulation.ok || plan.simulation.checks.some((c) => c.level === 'error')) return no('bloqueado', tr('machining.program.blocked'))
    const why = [...errorsOf(plan), ...plan.gcode.blocked][0]
    if (why) return no('bloqueado', tr('machining.program.notSafe', { why: why[idioma()] }))
    const first = plan.gcode.files.find((f) => f.kind === 'run')
    const path = first?.file.startsWith('gcode/') ? await within(inside(folder, first.file)) : null
    if (path === null) return no('no_esta', tr('machining.program.noGcode'))
    const refused = await this.refusal(project, found, [])
    if (refused) return refused
    // Looking at all that takes a while: the last thing before showing it is that it is still that plan.
    if (!(await this.still(found))) return no('rehecho', tr('machining.program.remade'))
    this.d.show(path)
    return { ok: true }
  }

  /** The process sheet of the plan on screen as a PDF, beside it. `file`: where, inside the project. */
  async pdf(x: unknown): Promise<Answer<{ file: string }>> {
    const refuse = (code: string, why: string) => no(code, why) as Refused
    const o = objeto(x)
    if (typeof o?.id !== 'string' || o.id === PREVIEW || typeof o.sha256 !== 'string' || (o.lang !== 'en' && o.lang !== 'es')) return refuse('peticion_mala', this.palabras.peticionMala())
    if (this.printing) return refuse('ocupado', tr('machining.program.printing'))
    this.printing = true
    try {
      const { id, sha256, lang } = o
      const remade = () => refuse('rehecho', tr('machining.program.remade'))
      const found = await within(this.plan(id))
      if (found && found.sha256 !== sha256) return remade()
      const html = found && await within(inside(found.folder, `sheet.${lang}.html`))
      if (!html) return refuse('no_esta', tr('machining.program.fileGone', { file: `sheet.${lang}.html` }))
      const project = this.d.proyecto()
      if (!project) return refuse('sin_proyecto', this.palabras.sinProyecto())
      const refused = await this.refusal(project, found, [`sheet.${lang}.html`])
      if (refused) return refused
      const { folder } = found
      const name = `sheet.${lang}.pdf`
      const path = join(folder, name)
      const b = await this.d.print(html)
      // Printing takes seconds: the sheet of a plan is not left in the folder of the one made in its place.
      if (!(await this.still(found))) return remade()
      // Nor is a sheet that somebody changed while it was being printed.
      const touched = await this.notAsLeft(found, [`sheet.${lang}.html`])
      if (touched) return touched
      const printed = await printedIn(folder)
      await keepNotes(folder, name, printed[name])
      await writeWhole(path, b)
      if (!(await this.still(found))) {
        if ((await sha256Of(path).catch(() => null)) === hashOf(b)) await rm(path, { force: true })
        return remade()
      }
      // The PDF is there. Without its fingerprint it counts as the person's, which only keeps it.
      await writeWhole(join(folder, PRINTED), JSON.stringify({ ...printed, [name]: hashOf(b) })).catch((e: unknown) => console.warn(`${this.registro.alHacer}: ${String(e)}`))
      return { ok: true, file: `${FOLDER}/${id}/${name}` }
    } catch (e) {
      console.warn(`${this.registro.alHacer}: ${String(e)}`)
      return refuse('interno', whyNoPdf(e))
    } finally {
      this.printing = false
    }
  }
}

const isFileName = (x: string): boolean => {
  try {
    readPart({ source: 'imported', id: x } satisfies Partial<PartRef>)
    return true
  } catch {
    return false
  }
}
