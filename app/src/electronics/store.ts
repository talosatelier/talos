// What the page knows of «Electronics»: the design that is open, what is chosen in it (one thing, the same in all the views) and how it is
// being looked at. Talks to the main process through `window.talosElectronics` (electron/electronics.ts) and never sends or receives paths of
// the computer. Lives outside React: leaving the page and coming back, or changing view, loses nothing.

import { t, idioma } from '../idioma/idioma.ts'
import type { About, DesignList, DesignRef, Done, ElectronicsBridge, Failure, Running, WhatCan } from './bridge.ts'
import { readList, readOpened, readState, readWhatCan, splitPin, Unreadable } from './read.ts'
import { exists, index, related, spokenOf, type Indexed } from './related.ts'
import { RULES } from './rules.ts'
import type { Related, View as From } from './three/viewer.ts'
import { whenTurnEnds, type AgentsAtWork } from './turns.ts'
import type { Function, Selection, Text } from './types.ts'

declare global {
  interface Window { talosElectronics?: unknown }
}

/** The four views. The last two are not made yet. */
export const VIEWS = ['wiring', 'schematic', 'thermal', 'firmware'] as const
export type View = (typeof VIEWS)[number]
export type ReadyView = 'wiring' | 'schematic'

/** The sections of the column on the right, each one behind its title. */
export const SECTIONS = ['layers', 'look', 'findings', 'dangers', 'never', 'boards', 'about'] as const
export type Section = (typeof SECTIONS)[number]

export const GHOST = { min: 0.05, max: 0.25, start: 0.12 } as const

export interface OpenDesign {
  ref: DesignRef
  /** Goes up with each one opened: whoever draws it knows that it is another one. */
  turn: number
  /** Of the design of the project it was opened from, with its parts. */
  sha256: string | null
  index: Indexed
}
/** A component of an assembly of the project, as the 3D has it. */
export interface Wanted { assembly: string; id: string }
/** Why what was asked for is not on screen. `absent`: the design is of its assembly and does not have it. `elsewhere`: it is not of it. */
export interface NotHere extends Wanted { why: 'absent' | 'elsewhere' }
export interface ElectronicsState {
  open: boolean
  /** What the rules say is shown. If not, the page has none of it, and says that nobody has checked the design. */
  rules: boolean
  view: ReadyView
  /** What the program can do; null until it answers. */
  can: WhatCan | null
  /** Why it cannot do anything, or null. */
  cannot: string | null
  running: Running | null
  failure: Failure | null
  /** The designs of the project; null until read, and if they cannot be read. */
  list: DesignList | null
  listTrouble: string | null
  /** The list was asked for after what is open was opened: only then can they be compared. */
  compared: boolean
  design: OpenDesign | null
  /** Being read, after the program has left it. */
  reading: boolean
  /** With a design open, the page of the designs is on screen to change it. */
  choosing: boolean
  selection: Selection | null
  /** The component it was come in from, if the design that is open has nothing to say of it. */
  notHere: NotHere | null
  /** What is lit: what goes with what is chosen, or all that one finding is about. */
  related: Related | null
  /** The finding whose places are lit, by its place in the list; with it, nothing is chosen. */
  finding: number | null
  /** The board the schematic shows with its neighbours and what is inside it; null, all of them. */
  focus: string | null
  /** What is open in the column: its sections, and the findings by their place in the list. */
  unfolded: { sections: ReadonlySet<Section>; findings: ReadonlySet<number> }
  /** What is not seen: functions and voltages (null: not known). */
  hidden: { functions: ReadonlySet<Function>; voltages: ReadonlySet<number | null> }
  mechanics: boolean
  ghost: number
  explode: number
  flow: boolean
  /** Each wire with the colour of its function, and not with that of its insulation. */
  byFunction: boolean
  /** From where the 3D was last asked to be seen. */
  from: { view: From; n: number }
  /** Goes up each time what is chosen has to be brought into view, and not only lit. */
  pointed: number
  /** How big the schematic is drawn: 1, as wide as its place. */
  zoom: number
}

/** The words of the program, in the language of the window. */
export const say = (x: Text): string => x[idioma()]
export const sameDesign = (a: DesignRef, b: DesignRef): boolean => a.source === b.source && a.id === b.id

const NONE = { functions: new Set<Function>(), voltages: new Set<number | null>() } as const
const UNFOLDED: ElectronicsState['unfolded'] = { sections: new Set(['layers', 'look']), findings: new Set() }
const flip = <T>(all: ReadonlySet<T>, x: T): ReadonlySet<T> => { const next = new Set(all); if (!next.delete(x)) next.add(x); return next }
const quiet = (rules: boolean): ElectronicsState => ({
  open: false, rules, view: 'wiring', can: null, cannot: null, running: null, failure: null, list: null, listTrouble: null, compared: false, design: null, reading: false, choosing: false, selection: null, notHere: null, related: null, finding: null, focus: null,
  unfolded: UNFOLDED, hidden: NONE, mechanics: true, ghost: GHOST.start, explode: 0, flow: false, byFunction: false, from: { view: 'iso', n: 0 }, pointed: 0, zoom: 1,
})

/** The file of the design it was opened from is no longer that one. Null: it is not known. */
export function changed(s: ElectronicsState): boolean | null {
  const { design, list } = s
  if (!design) return null
  if (design.ref.source === 'example') return false
  if (list === null || design.sha256 === null || !s.compared) return null
  const now = list.designs.find((d) => d.id === design.ref.id)
  if (now) return now.sha256 === null ? null : now.sha256 !== design.sha256
  // It may be one of those that do not fit in the list.
  return list.more > 0 ? null : true
}
/** It has been looked at, and it cannot be known. */
export const unsure = (s: ElectronicsState): boolean => s.design !== null && s.compared && changed(s) === null

export class Electronics {
  state: ElectronicsState
  private readonly listeners = new Set<() => void>()
  private readonly bridge: ElectronicsBridge
  /** Goes up with each order: the late answer to an earlier one does not touch the one of now. */
  private turn = 0
  /** The list being read, and the one that was asked for meanwhile: however many times, one more is enough. */
  private listing: Promise<void> | null = null
  private relisting: Promise<void> | null = null
  /** Same as `turn`, for the design being read. */
  private opening = 0
  /** The app already knows of the one running: a «nothing running» arriving now means it has ended. */
  private confirmed = false
  private files = new Map<string, Promise<Uint8Array>>()
  /** What is to be chosen as soon as a design that has it is open: it was come in from its card in the assembly. */
  private wanted: Wanted | null = null
  /** «Open another» was asked for while one was opening: that one does not take the person away when it is done. */
  private elsewhere = false

  private readonly agents: AgentsAtWork | null
  /** Stops looking at who may be writing in the project. */
  private unwatch: (() => void) | null = null

  /** `agents`: those of the window, that may leave a design or change the one that is open. */
  constructor(bridge: ElectronicsBridge, agents: AgentsAtWork | null = null, rules = RULES) {
    this.state = quiet(rules)
    this.bridge = bridge
    this.agents = agents
  }

  subscribe = (f: () => void): (() => void) => {
    this.listeners.add(f)
    return () => this.listeners.delete(f)
  }

  private put(x: Partial<ElectronicsState>): void {
    this.state = { ...this.state, ...x }
    for (const f of this.listeners) f()
  }

  start(): void {
    this.bridge.alCambiar((x) => {
      const { running, failure, done } = readState(x)
      if (running) this.confirmed = true
      else if (this.state.running && !this.confirmed) return
      // Nothing running, and nothing else said, does not take away what is being said.
      if (!running && !failure && !done && !this.state.running) return
      this.put({ running, failure: running ? null : failure })
      if (!running && done) void this.read(done)
    })
  }

  // ---------------------------------------------------------------- in, out and around

  /** `component`: the one chosen in the assembly, to find it here if the design is of it and has it. Then the design is what is seen. */
  enter(component?: Wanted): void {
    this.put({ open: true, notHere: null, ...(component && this.state.design ? { choosing: false } : {}) })
    this.unwatch ??= this.watch()
    this.wanted = component ?? null
    this.findWanted()
    void this.ask()
    void this.readList()
  }

  leave(): void {
    this.unwatch?.()
    this.unwatch = null
    this.put({ open: false })
  }

  /** While the page is open: back in the window, or when an agent ends its turn, somebody may have written in the project. */
  private watch(): () => void {
    const again = () => void this.readList()
    const w = typeof window === 'undefined' ? null : window
    w?.addEventListener('focus', again)
    const unheard = this.agents && whenTurnEnds(this.agents, again)
    return () => {
      w?.removeEventListener('focus', again)
      unheard?.()
    }
  }

  /** The two things that may be missing: the program and the designs. */
  async lookAgain(): Promise<void> {
    await Promise.all([this.ask(), this.readList()])
  }

  /** What was said has been read. */
  dismiss(what: 'failure' | 'notHere'): void {
    if (what === 'notHere') this.wanted = null
    this.put({ [what]: null })
  }

  show(view: ReadyView): void {
    if (view !== this.state.view) this.put({ view })
  }

  /** Each time it is entered: what was missing may have been installed. */
  async ask(): Promise<void> {
    let can: WhatCan | null = null
    let cannot: string | null = null
    try {
      const r = (await this.bridge.quePuede()) as { electronics?: unknown; why?: unknown } | null
      if (r?.electronics) can = readWhatCan(r.electronics)
      else cannot = typeof r?.why === 'string' && r.why !== '' ? r.why : t('electronics.noAnswer')
    } catch (e) {
      cannot = this.unread(e)
    }
    this.put({ can: can ?? this.state.can, cannot })
  }

  /** One at a time. Done when one that began after asking for it has been read. */
  readList(): Promise<void> {
    if (this.listing) return (this.relisting ??= this.listing.then(() => { this.relisting = null; return this.readList() }))
    this.listing = this.readListNow().finally(() => { this.listing = null })
    return this.listing
  }

  private async readListNow(): Promise<void> {
    let read: Partial<ElectronicsState>
    try {
      const list = readList(await this.bridge.lista())
      // What it was before is of no use: nobody knows whether it still is.
      read = list.trouble === null ? { list, listTrouble: null } : { list: null, listTrouble: list.trouble }
    } catch {
      read = { list: null, listTrouble: t('electronics.list.trouble') }
    }
    // Of before what was asked for later: it is shown, but what is open may be newer.
    this.put({ ...read, compared: this.relisting === null })
  }

  choose(choosing: boolean): void {
    this.elsewhere = choosing && this.state.running !== null
    this.put({ choosing })
    if (choosing) void this.readList()
  }

  // ---------------------------------------------------------------- opening a design

  async openDesign(design: DesignRef): Promise<void> {
    if (this.state.running) return
    const turn = ++this.turn
    this.confirmed = false
    this.elsewhere = false
    const about: About = { do: 'open', design }
    // At once, without waiting for the app: a double click does not ask for two.
    this.put({ running: { ...about, phase: '' }, failure: null })
    const r = await this.answer(this.bridge.hacer(about))
    if (turn !== this.turn || !this.state.running) return
    if (r.ok) this.confirmed = true
    // Confirmed without having been accepted: another one is running that is not of this page, and the app tells of it.
    else if (!this.confirmed) this.put({ running: null, failure: r.code === 'parado' ? null : { ...about, text: r.text, code: null } })
  }

  async stop(): Promise<void> {
    if (!this.state.running) return
    const { turn } = this
    const r = await this.answer(this.bridge.cancelar())
    if (r.ok && turn === this.turn && this.state.running && !this.confirmed) this.put({ running: null })
  }

  private async read({ design: ref, sha256, turn }: Done): Promise<void> {
    if (this.state.design?.turn === turn && sameDesign(this.state.design.ref, ref)) return
    const opening = ++this.opening
    this.files = new Map()
    this.put({ reading: true })
    let found: Indexed
    try {
      found = index(readOpened(JSON.parse(new TextDecoder().decode(await this.file('design.json'))) as unknown, this.state.rules), this.state.rules)
      this.files.delete('design.json')
    } catch (e) {
      if (opening === this.opening) this.put({ reading: false, failure: { do: 'open', design: ref, text: e instanceof SyntaxError ? t('electronics.program.notUnderstood') : this.unread(e), code: null } })
      return
    }
    if (opening !== this.opening) return
    const before = this.state.design
    // The same one, made again: what was chosen and what was hidden stay, as far as they are still there.
    const again = before !== null && sameDesign(before.ref, ref)
    const selection = again && this.state.selection && exists(found, this.state.selection) ? this.state.selection : null
    this.put({
      reading: false, choosing: this.elsewhere, failure: null, notHere: null, compared: false, design: { ref, turn, sha256, index: found }, selection, related: related(found, selection), finding: null,
      focus: again && this.state.focus !== null && found.components.has(this.state.focus) ? this.state.focus : null,
      // The findings are open by their place in the list, where there may now be another one.
      unfolded: again ? { ...this.state.unfolded, findings: UNFOLDED.findings } : UNFOLDED, ...(again ? {} : { hidden: NONE, explode: 0, zoom: 1 }),
    })
    this.findWanted()
    void this.readList()
  }

  /** A file of the design that is open, by its name in the contract. Read once; fails with an `Error` ready to show. */
  file(name: string): Promise<Uint8Array> {
    let p = this.files.get(name)
    if (!p) {
      const { files } = this
      p = this.answer(this.bridge.leer({ file: name })).then((r) => {
        if (r.ok && r.bytes instanceof Uint8Array) return r.bytes
        files.delete(name)
        throw new Error(r.text)
      })
      files.set(name, p)
    }
    return p
  }

  private async answer(p: Promise<unknown>): Promise<{ ok: boolean; code: string; text: string; bytes?: unknown }> {
    try {
      const r = (await p) as Record<string, unknown> | null
      return { ok: r?.ok === true, code: typeof r?.codigo === 'string' ? r.codigo : '', text: typeof r?.texto === 'string' && r.texto !== '' ? r.texto.slice(0, 4000) : t('electronics.noAnswer'), bytes: r?.bytes }
    } catch {
      return { ok: false, code: '', text: t('electronics.noAnswer') }
    }
  }

  private unread(e: unknown): string {
    return e instanceof Unreadable ? t('electronics.notUnderstood', { where: e.message }) : e instanceof Error && e.message !== '' ? e.message : t('electronics.noAnswer')
  }

  // ---------------------------------------------------------------- what is chosen

  /** The same in all the views. A component, or the pin of one that is not in sight, takes the schematic to its board. */
  select(selection: Selection | null): void {
    const { design, focus } = this.state
    if (!design || (selection && !exists(design.index, selection))) return
    // With something else chosen, what was come in for is no longer waited for.
    if (selection) this.wanted = null
    const lit = related(design.index, selection)
    let board = focus
    if (selection?.kind === 'component') board = selection.id
    else if (selection?.kind === 'pin' && (focus === null || !lit!.components.has(focus))) board = splitPin(selection.id).component
    this.put({ selection, related: lit, finding: null, focus: board, ...(selection ? { notHere: null } : {}) })
  }

  /** All that a finding is about, lit at once: one of a hundred wires is one thing that is wrong. Again, and it is put out. */
  light(finding: number): void {
    const { design, finding: now, pointed } = this.state
    const f = design?.index.opened.check?.findings[finding]
    if (!design || !f || f.at.length === 0) return
    if (now === finding) this.put({ finding: null, related: null })
    else this.put({ finding, selection: null, related: spokenOf(design.index, f.at), focus: null, pointed: pointed + 1 })
  }

  /** Chosen from a list or a finding: it may be out of sight, so it is brought into view. */
  point(selection: Selection): void {
    this.select(selection)
    this.put({ pointed: this.state.pointed + 1 })
  }

  /** `null`: all the boards. What is chosen stays. */
  look(focus: string | null): void {
    if (focus === null || this.state.design?.index.components.has(focus)) this.put({ focus })
  }

  private findWanted(): void {
    const { wanted, state: { design } } = this
    if (wanted === null || !design) return
    const its = design.index.opened.design.assembly === wanted.assembly
    if (its && design.index.components.has(wanted.id)) return this.select({ kind: 'component', id: wanted.id })
    // Two robots may have a «battery»: the card of another one does not answer for this one.
    this.select(null)
    this.put({ notHere: { ...wanted, why: its ? 'absent' : 'elsewhere' } })
  }

  // ---------------------------------------------------------------- how it is looked at

  toggle(what: { fn: Function } | { volts: number | null }): void {
    const { functions, voltages } = this.state.hidden
    this.put({ hidden: 'fn' in what ? { functions: flip(functions, what.fn), voltages } : { functions, voltages: flip(voltages, what.volts) } })
  }

  /** Opens a section of the column, or puts it away: that one and no other. */
  fold(section: Section): void {
    this.put({ unfolded: { ...this.state.unfolded, sections: flip(this.state.unfolded.sections, section) } })
  }

  /** Something leads to it: if it is already open, it stays so. */
  unfold(section: Section): void {
    if (!this.state.unfolded.sections.has(section)) this.fold(section)
  }

  foldFinding(finding: number): void {
    this.put({ unfolded: { ...this.state.unfolded, findings: flip(this.state.unfolded.findings, finding) } })
  }

  showAll(): void {
    this.put({ hidden: NONE })
  }

  set(x: Partial<Pick<ElectronicsState, 'mechanics' | 'ghost' | 'explode' | 'flow' | 'byFunction' | 'zoom'>>): void {
    const within = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v))
    this.put({
      ...x, ...(x.ghost === undefined ? {} : { ghost: within(x.ghost, GHOST.min, GHOST.max) }), ...(x.explode === undefined ? {} : { explode: within(x.explode, 0, 1) }), ...(x.zoom === undefined ? {} : { zoom: within(x.zoom, 0.4, 3) }),
    })
  }

  seeFrom(view: From): void {
    this.put({ from: { view, n: this.state.from.n + 1 } })
  }
}
