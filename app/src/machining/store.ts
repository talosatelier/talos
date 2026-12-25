// What the page knows of «Machining»: what the person has put in the wizard, what is running, and the plan on screen. Talks to the
// main process through `window.talosMachining` (electron/machining.ts) and never sends or receives paths of the computer.
// Lives outside React: a failure painting does not lose what was put.

import { t, idioma } from '../idioma/idioma.ts'
import { QUIETO_MS } from '../simulador.ts'
import {
  AUTO_STOCK, readCost, readHolding, readInspect, readList, readMachine, readPlanIn, readState, readToolChange, readTools, readWhatCan, Unreadable,
} from './read.ts'
import type {
  About, Annotation, Cost, Failure, Hole, Holding, Inspect, LibraryPart, Machine, MachiningBridge, MachiningRequest, Material, Mode, Overrides, PartRef, Plan, PlanList, Running, Stock, Text, Tool,
  ToolChange, WhatCan,
} from './types.ts'
import { carryOver, takesM6 } from './wizard.ts'

declare global {
  interface Window { talosMachining?: unknown }
}

export const STEPS = ['part', 'stock', 'machine', 'tools', 'generate', 'simulate', 'export'] as const
export type Step = (typeof STEPS)[number]

/** What the person has put. What a step asks for and is not there yet is null. */
export interface Draft {
  part: PartRef | null
  material: Material | null
  stock: Stock
  mode: Mode
  machine: Machine | null
  tools: Tool[]
  holding: Holding
  tool_change: ToolChange
  annotations: Record<string, Annotation>
  cost: Cost
}
export interface MachiningState {
  open: boolean
  step: Step
  draft: Draft
  /** What the program can do; null until it answers. */
  can: WhatCan | null
  /** Why it cannot do anything, or null. */
  cannot: string | null
  /** The part looked at. Only counts while it is the one of the draft: `inspected(state)`. */
  inspect: { part: PartRef; data: Inspect } | null
  running: Running | null
  failure: Failure | null
  /** `moved`: the part is not the one that was there. `lost`: of how many holes was something said that are no longer in their place. */
  news: { moved: boolean; lost: number } | null
  /** Of the project; null until read. */
  list: PlanList | null
  listTrouble: string | null
  /** The plan on screen (steps generate, simulate and export). */
  plan: Plan | null
  /** The `fingerprint` of the plan whose simulation has been opened: the step is not ticked for one that nobody has looked at. */
  looked: string | null
  /** Not null: it is one set aside, and this is the id of the one made in its place. */
  aside: string | null
  /** The sha256 of its `plan.json`: its files are asked for with it, so that no other plan made in its place is given. */
  fingerprint: string | null
  /** Made, and not put on screen: meanwhile another part was chosen or another plan opened. */
  ready: { id: string; name: Text; setAside: string | null } | null
  /** The machine, the tools or how it is held are those of the plan opened, not what the person has: that is kept as it was. */
  borrowed: boolean
  /** Being read: its id. */
  opening: string | null
  planTrouble: string | null
  /** Name the previous plan has now, because the person had changed something in it. */
  setAside: string | null
  /** The operation chosen on the list and in the viewer. */
  op: string | null
  /** What has been changed by hand, also what has not been generated yet. */
  overrides: Overrides
  /** What came of showing the folder, of the PDF or of choosing a file. */
  said: { what: 'show' | 'pdf' | 'import'; ok: boolean; text: string } | null
  makingPdf: boolean
}

export interface Shelf { read(): string | null; write(s: string): void }
const KEY = 'talos-ventana-machining'
const onThisComputer: Shelf = {
  read: () => { try { return localStorage.getItem(KEY) } catch { return null } },
  write: (s) => { try { localStorage.setItem(KEY, s) } catch { /* without storage it is asked again next time */ } },
}

const EMPTY: Draft = {
  part: null, material: null, stock: AUTO_STOCK, mode: 'final', machine: null, tools: [], holding: 'vise', tool_change: 'auto', annotations: {}, cost: {},
}

/** What is kept between sessions: what the person has (machine, tools, how it is held), not the part. Each thing on its own. */
function remembered(s: string | null): Partial<Draft> & { ownTools: boolean } {
  const out: Partial<Draft> & { ownTools: boolean } = { ownTools: false }
  let x: Record<string, unknown>
  try {
    x = (JSON.parse(s ?? '{}') ?? {}) as Record<string, unknown>
  } catch {
    return out
  }
  const take = (f: () => void) => { try { f() } catch { /* another version wrote it: it is asked again */ } }
  take(() => { if (x.machine) out.machine = readMachine(x.machine) })
  take(() => { if (x.tools) { out.tools = readTools(x.tools); out.ownTools = true } })
  take(() => { out.holding = readHolding(x.holding, 'holding') })
  take(() => { out.tool_change = readToolChange(x.tool_change, 'tool_change') })
  take(() => { out.cost = readCost(x.cost) })
  return out
}

/** The same whatever order the keys come in. */
const canonical = (x: unknown): string => JSON.stringify(x, (_k, v: unknown) => (v !== null && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) : v))
const same = (a: unknown, b: unknown): boolean => canonical(a) === canonical(b)

/** What the person has, whatever the part. */
type Own = Pick<Draft, 'machine' | 'tools' | 'holding' | 'tool_change' | 'cost'>
const ownOf = ({ machine, tools, holding, tool_change, cost }: Draft): Own => ({ machine, tools, holding, tool_change, cost })

/** The words of the program, in the language of the window. */
export const say = (x: Text): string => x[idioma()]

/** An imported DXF is a flat drawing: without its thickness there is no part yet. */
export const lacksThickness = (p: PartRef): boolean => p.source === 'imported' && /\.dxf$/i.test(p.id) && p.thickness_mm === null

/** What is known of the part of the draft, or null if it has not been looked at yet. */
export const inspected = (s: MachiningState): Inspect | null => (s.inspect && s.draft.part && same(s.inspect.part, s.draft.part) ? s.inspect.data : null)

/** The same part, perhaps with other measures. */
const samePart = (a: PartRef, b: PartRef): boolean => a.source === b.source && a.assembly === b.assembly && a.id === b.id

/** Without the fingerprint it was asked with: only which part it is. */
const bare = ({ sha256: _, ...part }: PartRef): PartRef => part

/** The part of the plan on screen has changed since. */
export function partMoved(s: MachiningState): boolean {
  const now = inspected(s)
  return s.plan !== null && now !== null && same(bare(s.plan.request.part), s.draft.part) && now.sha256 !== s.plan.part.sha256
}

/** What is asked for with what is put now, or null if something is missing. */
export function requestOf(d: Draft, overrides: Overrides): MachiningRequest | null {
  const { part, material, machine } = d
  return part && material && machine && d.tools.length > 0 ? { ...d, part, material, machine, overrides } : null
}

/** The plan on screen is no longer of what the wizard says (what is changed by hand in it, apart: `pending`). */
export function outdated(s: MachiningState): boolean {
  const now = requestOf(s.draft, {})
  return s.plan !== null && (rulesHold(s, s.plan.rules) === false || now === null || !same(now, { ...s.plan.request, part: bare(s.plan.request.part), overrides: {} }) || partMoved(s))
}
/** Something has been changed by hand in the plan and it has not been generated again. */
export const pending = (s: MachiningState): boolean => s.plan !== null && !same(s.overrides, s.plan.request.overrides)

/** Whether a plan of those rules is one of those the program makes now; null, not known: it has not said. */
export const rulesHold = (s: MachiningState, rules: number | null): boolean | null => (s.can === null ? null : rules !== null && rules === s.can.rules)

export type Held = 'other_part' | 'no_program' | 'rules' | 'remade' | 'touched' | 'changed' | 'gone' | 'unknown'
/**
 * Why nothing of the plan on screen is given now, though it has it: it is of another part (or of other measures) than what is put, of other
 * rules than those of now, it has been made again in its place, its files are not as they were left, or its solid has changed, is gone or
 * cannot be asked for. As far as the list last read knows; the app looks again.
 */
export function filesHeld(s: MachiningState): Held | null {
  if (s.plan === null) return null
  if (!same(bare(s.plan.request.part), s.draft.part)) return 'other_part'
  // While it is being asked nothing is said; once it is known that it does not answer, there is no way to know.
  const holds = rulesHold(s, s.plan.rules)
  if (holds === false) return 'rules'
  if (holds === null && s.cannot !== null) return 'no_program'
  const now = s.list?.plans.find((p) => p.id === s.plan!.id)
  if (!now) return null
  if (now.sha256 !== s.fingerprint) return 'remade'
  if (now.files !== 'same') return 'touched'
  return now.design === 'same' ? null : now.design
}

/** What is missing to enter a step, as the step that asks for it; null if it can be entered. */
export function missingFor(step: Step, s: MachiningState): Step | null {
  const i = STEPS.indexOf(step)
  // An open plan can be looked at even if its part is no longer there to be generated again.
  if (i > 3 && s.plan !== null) return null
  if (i > 0 && inspected(s) === null) return 'part'
  if (i > 1 && s.draft.material === null) return 'stock'
  if (i > 2 && s.draft.machine === null) return 'machine'
  if (i > 3 && s.draft.tools.length === 0) return 'tools'
  return i > 4 ? 'generate' : null
}

/** What was chosen for a machine that takes changes inside the file does not stay with one that does not. */
const changeable = (d: Draft): Draft => (d.tool_change === 'm6' && d.machine && !takesM6(d.machine.controller) ? { ...d, tool_change: 'auto' } : d)

/** The price of a kilo is of that material: with another one, it is not known. */
function repriced(now: Draft, before: Draft): Draft {
  if (now.material === before.material || before.material === null || now.cost !== before.cost) return now
  const { material_eur_kg: _, ...cost } = now.cost
  return { ...now, cost }
}

function parsed(bytes: unknown, name: string): unknown {
  try {
    return JSON.parse(new TextDecoder().decode(bytes as Uint8Array)) as unknown
  } catch {
    throw new Unreadable(name)
  }
}

const quiet = (): MachiningState => ({
  open: false, step: 'part', draft: EMPTY, can: null, cannot: null, inspect: null, running: null, failure: null, news: null, list: null, listTrouble: null, plan: null, looked: null, aside: null, fingerprint: null,
  ready: null, borrowed: false, opening: null, planTrouble: null, setAside: null, op: null, overrides: {}, said: null, makingPdf: false,
})

export class Machining {
  state: MachiningState = quiet()
  private readonly listeners = new Set<() => void>()
  private readonly bridge: MachiningBridge
  private readonly shelf: Shelf
  private readonly now: () => number
  /** When something started or ended (what moves the buttons). */
  private changed = -Infinity
  /** The app already knows of the one running: a «nothing running» arriving now means it has ended. */
  private confirmed = false
  /** Goes up with each order: the late answer to an earlier one does not touch the one of now. */
  private turn = 0
  /** Same, for the plan being opened. */
  private reading = 0
  /** Same, for the list. */
  private listing = 0
  /** A plan has been opened from the list since the last one was asked for: when that one ends, what is being looked at stays. */
  private lookedAway = false
  private files = new Map<string, Promise<Uint8Array>>()
  /** The part what has been said of the holes is about: their names are only good for it. */
  private basis: { part: PartRef; sha256: string; holes: readonly Hole[] } | null = null
  /** The person has a tool magazine of their own: the reference one is not put over it. */
  private ownTools = false
  /** How the person holds things: what a part of the library asks for goes to the wizard, not here. */
  private ownHolding: Holding = EMPTY.holding
  /** With `borrowed`: what was put before opening the plan, which comes back with another part. */
  private mine: Draft | null = null

  constructor(bridge: MachiningBridge, shelf: Shelf = onThisComputer, now: () => number = () => performance.now()) {
    this.bridge = bridge
    this.shelf = shelf
    this.now = now
    const { ownTools, ...kept } = remembered(shelf.read())
    this.ownTools = ownTools
    this.ownHolding = kept.holding ?? EMPTY.holding
    this.state = { ...this.state, draft: changeable({ ...EMPTY, ...kept }) }
  }

  subscribe = (f: () => void): (() => void) => {
    this.listeners.add(f)
    return () => this.listeners.delete(f)
  }

  private put(x: Partial<MachiningState>): void {
    if ('running' in x && (x.running === null) !== (this.state.running === null)) this.changed = this.now()
    this.state = { ...this.state, ...x }
    for (const f of this.listeners) f()
  }

  start(): void {
    this.bridge.alCambiar((x) => {
      const { running, failure, done } = readState(x)
      if (running) this.confirmed = true
      else if (this.state.running && !this.confirmed) return
      // Nothing running, and nothing else said, does not take away what is being said: why what was asked was not done.
      if (!running && !failure && !done && !this.state.running) return
      const wasPlan = this.state.running?.do === 'plan'
      // There is no plan of a part that has changed since: it is looked at again, and the person sees it before going on.
      if (failure?.code === 'part_changed' && failure.part && same(bare(failure.part), this.state.draft.part)) {
        this.put({ running: null, failure: null, inspect: null, news: { moved: true, lost: 0 }, step: 'part' })
        this.look()
        return
      }
      this.put({ running, failure: running ? null : failure })
      if (running) return
      if (done) void this.ended(done, done.id, done.setAside)
      // Another part was chosen while that plan was being made: it is its turn.
      else if (wasPlan) this.look()
    })
  }

  // ---------------------------------------------------------------- in, out and around

  /** `part`: enters with that part of the assembly already chosen. */
  enter(part?: PartRef): void {
    this.put({ open: true, said: null })
    void this.ask()
    void this.readList()
    if (part && !same(part, this.state.draft.part)) {
      this.put({ step: 'part' })
      this.choosePart(part)
    }
  }

  /** What was put stays, and what is running goes on. */
  leave(): void {
    this.put({ open: false })
  }

  go(step: Step): void {
    if (missingFor(step, this.state) !== null) return
    this.put({ step, said: null, ...(step === 'simulate' ? { looked: this.state.fingerprint } : {}) })
    // The part or the plan may have changed since the list was read, and here the files are given.
    if (step === 'export') void this.readList()
  }

  /** Each time it is entered: what was missing may have been installed. */
  async ask(): Promise<void> {
    let can: WhatCan | null = null
    let cannot: string | null = null
    try {
      const r = (await this.bridge.quePuede()) as { machining?: unknown; why?: unknown } | null
      if (r?.machining) can = readWhatCan(r.machining)
      else cannot = typeof r?.why === 'string' && r.why !== '' ? r.why : t('machining.noAnswer')
    } catch (e) {
      cannot = e instanceof Unreadable ? t('machining.notUnderstood', { where: e.message }) : t('machining.noAnswer')
    }
    this.put({ can: can ?? this.state.can, cannot })
    if (can && !this.ownTools && this.state.draft.tools.length === 0) this.put({ draft: { ...this.state.draft, tools: can.tools } })
  }

  /** What was not known (the program or the project did not answer) may be known now. */
  async lookAgain(): Promise<void> {
    await Promise.all([this.ask(), this.readList()])
  }

  async readList(): Promise<void> {
    const listing = ++this.listing
    let read: Partial<MachiningState>
    try {
      read = { list: readList(await this.bridge.lista()), listTrouble: null }
    } catch {
      read = { listTrouble: t('machining.list.trouble') }
    }
    if (listing === this.listing) this.put(read)
  }

  // ---------------------------------------------------------------- what the person puts

  set(x: Partial<Omit<Draft, 'part'>>): void {
    const draft = changeable(repriced({ ...this.state.draft, ...x }, this.state.draft))
    const kept = ['machine', 'tools', 'holding', 'tool_change', 'cost'].some((k) => k in x) || draft.cost !== this.state.draft.cost
    this.put({ draft })
    if (this.mine === null) {
      if (x.tools) this.ownTools = true
      if (x.holding) this.ownHolding = x.holding
      if (kept) this.keep(draft)
      return
    }
    // What is changed with the machine or the tools of a plan does not take the place of the person's own, unless there were none.
    const first = { ...(x.machine && this.mine.machine === null ? { machine: x.machine } : {}), ...(x.tools && !this.ownTools ? { tools: x.tools } : {}) }
    if (Object.keys(first).length === 0) return
    if (first.tools) this.ownTools = true
    this.mine = changeable({ ...this.mine, ...first })
    this.keep(this.mine)
  }

  private keep(d: Draft): void {
    const { tools, ...own } = ownOf(d)
    this.shelf.write(JSON.stringify({ ...own, holding: this.ownHolding, ...(this.ownTools ? { tools } : {}) }))
  }

  private inLibrary(part: PartRef): LibraryPart | undefined {
    return part.source === 'library' ? this.state.can?.library.find((p) => p.id === part.id) : undefined
  }

  /** The wizard with what the person has instead of what the plan opened brought. */
  private withMine(): Draft {
    const { draft, can } = this.state
    if (this.mine === null) return draft
    const tools = this.ownTools ? this.mine.tools : (can?.tools ?? this.mine.tools)
    return changeable(repriced({ ...draft, ...ownOf(this.mine), tools }, this.mine))
  }

  /** With the machine and the tools of a plan: back to the person's own. The plan is then of something else. */
  useMine(): void {
    const draft = this.withMine()
    this.mine = null
    this.put({ draft, borrowed: false })
  }

  /** The magazine TALOS brings, and no longer one of the person's own: a newer TALOS may bring another. */
  referenceTools(): void {
    if (!this.state.can) return
    const draft = { ...this.state.draft, tools: this.state.can.tools }
    this.put({ draft })
    if (this.mine !== null) return
    this.ownTools = false
    this.keep(draft)
  }

  /** What was said of the holes and the block of the other part does not count for this one; with the same part and other measures, it does. */
  choosePart(part: PartRef): void {
    const before = this.state.draft.part
    const another = before === null || !samePart(before, part)
    const library = this.inLibrary(part)
    const draft = another ? this.withMine() : this.state.draft
    if (another) {
      this.basis = null
      this.mine = null
      // A plan still being opened does not come over the part just chosen.
      this.reading++
    }
    this.put({
      news: null,
      draft: repriced({ ...draft, part, ...(another ? { annotations: {}, stock: AUTO_STOCK, material: library?.material ?? draft.material, holding: library?.holding ?? this.ownHolding } : {}) }, draft),
      ...(another ? { plan: null, aside: null, fingerprint: null, borrowed: false, opening: null, op: null, overrides: {}, setAside: null, planTrouble: null } : {}),
    })
    this.look()
  }

  /** At the part of the draft, if there is anything to look at yet. */
  private look(): void {
    const { part } = this.state.draft
    if (part && !lacksThickness(part)) void this.inspect()
  }

  // ---------------------------------------------------------------- what is asked of the program

  /** Looks at the part of the draft. If it was looking at another one, that one is dropped. */
  async inspect(): Promise<void> {
    const { part } = this.state.draft
    if (!part || inspected(this.state)) return
    const { running } = this.state
    if (running?.do === 'inspect') {
      if (running.part && same(running.part, part)) return
      const turn = ++this.turn
      await this.bridge.cancelar().catch(() => undefined)
      // Another part was chosen while the first one was being stopped: that one goes on with it.
      if (turn !== this.turn) return
      this.put({ running: null })
    }
    await this.order({ do: 'inspect', part }, { do: 'inspect', part })
  }

  /** With the hands-on changes only if the plan is still of what the wizard says: a speed set for another tool or machine is dangerous. */
  async generate(): Promise<void> {
    if (this.now() - this.changed < QUIETO_MS) return
    const request = requestOf(this.state.draft, outdated(this.state) ? {} : this.state.overrides)
    if (!request) return
    const seen = inspected(this.state)?.sha256 ?? (this.basis && same(this.basis.part, request.part) ? this.basis.sha256 : undefined)
    await this.order({ do: 'plan', part: request.part }, { do: 'plan', ...request, part: seen === undefined ? request.part : { ...request.part, sha256: seen } })
  }

  /** The same again, cut from a sheet with tabs. As when a part of the library asks for it, that is of this part: it is not kept as how the person holds things. */
  async cutFromSheet(): Promise<void> {
    if (this.state.running || this.now() - this.changed < QUIETO_MS) return
    this.put({ draft: { ...this.state.draft, holding: 'tabs' } })
    await this.generate()
  }

  private async order(about: About, request: unknown): Promise<void> {
    if (this.state.running) return
    const turn = ++this.turn
    this.confirmed = false
    if (about.do === 'plan') this.lookedAway = false
    // At once, without waiting for the app: a double click does not ask for two.
    this.put({ running: { ...about, phase: '', done: null, total: null }, failure: null, said: null, ...(about.do === 'plan' ? { ready: null } : {}) })
    const r = await this.answer(this.bridge.hacer(request))
    if (turn !== this.turn || !this.state.running) return
    if (r.ok) this.confirmed = true
    // Confirmed without having been accepted: another one is running that is not of this page, and the app tells of it.
    else if (!this.confirmed) this.put({ running: null, failure: r.code === 'parado' ? null : { ...about, text: r.text, code: null } })
  }

  async stop(): Promise<void> {
    if (!this.state.running || this.now() - this.changed < QUIETO_MS) return
    const { turn } = this
    const r = await this.answer(this.bridge.cancelar())
    // It was still being checked: there is nothing else to wait for. If it was already being done, the app tells how it ends.
    if (r.ok && turn === this.turn && this.state.running && !this.confirmed) this.put({ running: null })
  }

  private async answer(p: Promise<unknown>): Promise<{ ok: boolean; code: string; text: string; bytes?: unknown; sha256?: unknown; file?: unknown }> {
    try {
      const r = (await p) as Record<string, unknown> | null
      return {
        ok: r?.ok === true, code: typeof r?.codigo === 'string' ? r.codigo : '', text: typeof r?.texto === 'string' && r.texto !== '' ? r.texto.slice(0, 4000) : t('machining.noAnswer'),
        bytes: r?.bytes, sha256: r?.sha256, file: r?.file,
      }
    } catch {
      return { ok: false, code: '', text: t('machining.noAnswer') }
    }
  }

  private async ended(about: About, id: string, setAside: string | null): Promise<void> {
    if (about.do === 'import') {
      this.choosePart({ source: 'imported', assembly: null, id, params: {}, thickness_mm: null })
      await this.readList()
    } else if (about.do === 'inspect') {
      if (!about.part) return
      const { part } = about
      try {
        const data = readInspect(await this.json('preview', 'inspect.json'))
        this.files.delete('preview/part.stl')
        this.put({ inspect: { part, data }, ...this.settled(part, data) })
      } catch (e) {
        this.put({ failure: { ...about, text: this.unread(e), code: null } })
      }
    } else {
      const stays = this.awaited(about.part)
      if (stays) this.put({ setAside, news: null })
      await Promise.all([stays ? this.openPlan(id, false) : null, this.readList()])
      // Also if it was while it was being read.
      if (!this.awaited(about.part)) {
        const part = about.part?.id ?? id
        this.put({ ready: { id, name: this.state.list?.plans.find((p) => p.id === id)?.name ?? { en: part, es: part }, setAside } })
      }
      this.look()
    }
  }

  /** The plan just made of that part is the one the person is waiting for. */
  private awaited(part: PartRef | null): boolean {
    const now = this.state.draft.part
    return !this.lookedAway && (part === null || now === null || samePart(part, now))
  }

  /** Opens the plan that ended while something else was being looked at. */
  async openReady(): Promise<void> {
    const { ready } = this.state
    if (ready && await this.openPlan(ready.id)) this.put({ setAside: ready.setAside })
  }

  dismissReady(): void {
    this.put({ ready: null })
  }

  /** What was said of the holes, on those of the part that has just been looked at. */
  private settled(part: PartRef, { sha256, features: { holes } }: Inspect): Partial<MachiningState> {
    const { draft, news } = this.state
    if (!same(part, draft.part)) return {}
    const before = this.basis
    this.basis = { part, sha256, holes }
    if (!before || before.sha256 === sha256) return {}
    const { said, lost } = carryOver(draft.annotations, before.holes, holes)
    const moved = news?.moved === true || same(before.part, part)
    return { draft: { ...draft, annotations: said }, news: moved || lost > 0 ? { moved, lost } : null }
  }

  // ---------------------------------------------------------------- the plan

  /** Opens a plan of the project: the wizard is left with what it was asked with. False: it was not put on screen. */
  async openPlan(id: string, fromList = true): Promise<boolean> {
    const reading = ++this.reading
    if (fromList) this.lookedAway = true
    this.put({ opening: id, planTrouble: null, ...(fromList ? { setAside: null } : {}) })
    let plan: Plan
    let aside: string | null
    let fingerprint: string
    try {
      const r = await this.answer(this.bridge.leer({ id, file: 'plan.json' }))
      if (!r.ok) throw new Error(r.text)
      if (typeof r.sha256 !== 'string') throw new Unreadable('sha256')
      fingerprint = r.sha256
      ;({ plan, aside } = readPlanIn(id, parsed(r.bytes, 'plan.json')))
    } catch (e) {
      if (reading === this.reading) this.put({ opening: null, planTrouble: this.unread(e) })
      return false
    }
    if (reading !== this.reading) return false
    this.files = new Map([...this.files].filter(([k]) => k.startsWith('preview/')))
    const { overrides, part, ...asked } = plan.request
    const { inspect, draft, list, ready } = this.state
    const adopts = fromList || draft.part === null
    if (adopts) {
      this.basis = { part: bare(part), sha256: plan.part.sha256, holes: plan.features.holes }
      // Held as the part asks for, or as the person does, it is no less theirs.
      const suggested = this.inLibrary(part)?.holding ?? this.ownHolding
      const mine = { ...(this.mine ?? draft), holding: asked.holding === this.ownHolding ? this.ownHolding : suggested }
      this.mine = same(ownOf(mine), ownOf({ ...draft, ...asked })) ? null : mine
    }
    const stays = this.state.plan?.id === plan.id && plan.operations.some((o) => o.id === this.state.op)
    this.put({
      plan, aside, fingerprint, opening: null, ready: ready?.id === id ? null : ready, borrowed: this.mine !== null, overrides, op: stays ? this.state.op : (plan.operations[0]?.id ?? null),
      // The list may be from before: what is known now of this plan is what has just been read.
      list: list && { ...list, plans: list.plans.map((p) => (p.id === id ? { ...p, sha256: fingerprint } : p)) },
      // What was put meanwhile, while it was being generated, is not taken away: it is said that the plan is of something else.
      // The part is looked at again unless what is known of it is of the same one: the names of its holes are those of the plan.
      ...(adopts ? { draft: { ...asked, part: bare(part) }, step: 'generate' as const, news: null, inspect: inspect?.data.sha256 === plan.part.sha256 ? inspect : null } : {}),
    })
    if (fromList) this.look()
    return true
  }

  selectOp(op: string | null): void {
    if (op !== this.state.op) this.put({ op })
  }

  /** `value` null: back to the calculated one. Only what the step says can be edited, and within what is possible. */
  setOverride(op: string, name: string, value: number | null): void {
    const o = this.state.plan?.operations.find((x) => x.id === op)
    const e = o && Object.hasOwn(o.editable, name) ? o.editable[name] : undefined
    if (!e || (value !== null && !(value >= e.min && value <= e.max))) return
    const { [name]: _, ...rest } = this.state.overrides[op] ?? {}
    const mine = value === null ? rest : { ...rest, [name]: value }
    const { [op]: __, ...others } = this.state.overrides
    this.put({ overrides: Object.keys(mine).length > 0 ? { ...others, [op]: mine } : others })
  }

  clearOverrides(): void {
    this.put({ overrides: {} })
  }

  /** A file of the plan on screen, by its name in the contract. Read once per plan; fails with an `Error` ready to show. */
  file(name: string): Promise<Uint8Array> {
    return this.state.plan ? this.bytes(this.state.plan.id, name) : Promise.reject(new Error(t('machining.noPlan')))
  }

  /** `part.stl` of the part looked at. */
  previewFile(name: 'part.stl'): Promise<Uint8Array> {
    return this.bytes('preview', name)
  }

  private bytes(id: string, name: string): Promise<Uint8Array> {
    const key = `${id}/${name}`
    let p = this.files.get(key)
    if (!p) {
      p = this.answer(this.bridge.leer({ id, file: name })).then((r) => {
        if (r.ok && r.bytes instanceof Uint8Array) return r.bytes
        this.files.delete(key)
        throw new Error(r.text)
      })
      this.files.set(key, p)
    }
    return p
  }

  private async json(id: string, name: string): Promise<unknown> {
    this.files.delete(`${id}/${name}`)
    const b = await this.bytes(id, name)
    this.files.delete(`${id}/${name}`)
    return parsed(b, name)
  }

  private unread(e: unknown): string {
    return e instanceof Unreadable ? t('machining.notUnderstood', { where: e.message }) : e instanceof Error ? e.message : String(e)
  }

  // ---------------------------------------------------------------- through the system

  async importFile(): Promise<void> {
    if (this.state.running) return
    const r = await this.answer(this.bridge.importar())
    if (!r.ok && r.code !== 'cancelado') this.put({ said: { what: 'import', ok: false, text: r.text } })
  }

  /** `confirmed`: the whole safety list is ticked. Without it the app does not show the G-code. */
  async showFiles(confirmed: boolean): Promise<void> {
    const { plan, fingerprint } = this.state
    if (!plan || fingerprint === null) return
    // The app knows what is in the project, not what is put here.
    if (filesHeld(this.state) === 'other_part') return this.put({ said: { what: 'show', ok: false, text: t('machining.program.otherPart') } })
    const r = await this.answer(this.bridge.ensenar({ id: plan.id, sha256: fingerprint, confirmed }))
    // Another plan was opened meanwhile: what is said is not of that one.
    if (!this.isOn(plan.id, fingerprint)) return
    this.put({ said: r.ok ? null : { what: 'show', ok: false, text: r.text } })
    if (!r.ok) void this.readList()
  }

  private isOn(id: string, fingerprint: string): boolean {
    return this.state.plan?.id === id && this.state.fingerprint === fingerprint
  }

  /** Leaves the process sheet as a PDF beside the plan, in the language of the window. */
  async makePdf(): Promise<void> {
    const { plan, fingerprint, makingPdf } = this.state
    if (!plan || fingerprint === null || makingPdf) return
    this.put({ makingPdf: true, said: null })
    const r = await this.answer(this.bridge.pdf({ id: plan.id, sha256: fingerprint, lang: idioma() }))
    if (!this.isOn(plan.id, fingerprint)) return this.put({ makingPdf: false })
    this.put({ makingPdf: false, said: { what: 'pdf', ok: r.ok, text: r.ok && typeof r.file === 'string' ? r.file : r.text } })
    if (!r.ok) void this.readList()
  }
}
