// A stand-in for the machining bridge (talosMachining), driven by hand from the test. `makeMachiningBridge` uses nothing from outside itself:
// it is written into the page (navegador/puente-machining.ts) and used as it is with `node --test`. What it hands over (plans, files) comes
// from `machiningServer`, which stays in the process of the test.
import { createHash } from 'node:crypto'
import type { MachiningBridge } from '../src/machining/types.ts'
import { inspectOf, partStl, planOf, shaOf, whatCan } from './machining-plan.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface BridgeOptions {
  /** What `quePuede` answers. */
  can?: unknown
  /** `quePuede` does not answer until `answer()` is called. */
  slow?: boolean
  /** `hacer` answers this instead of starting. */
  refuses?: unknown
  /** `hacer` starts and does not finish: it goes on with `finish()`, or with what `put` says. */
  waits?: boolean
  /** What choosing a file gives: its name, or null if nothing is chosen. */
  picks?: string | null
  /** What `ensenar` and `pdf` answer. */
  shows?: unknown
  prints?: unknown
}
export interface StandIn {
  bridge: MachiningBridge
  options: BridgeOptions
  asked: any[]
  stopped: number
  shown: any[]
  printed: any[]
  answer(): void
  /** Sends this to the page, as it is. */
  put(x: { estado?: unknown; fallo?: unknown; hecho?: unknown }): void
  /** Ends what is running, well. */
  finish(): Promise<void>
}
/** `what`: 'can' | 'inspect' | 'plan' | 'read' (base64, or null) | 'sha256' (of a file) | 'list' | 'import'. */
export type Server = (what: string, x: any) => Promise<any>

export function machiningServer(how: 'clean' | 'blocked' | 'big' = 'clean'): Server & { how: 'clean' | 'blocked' | 'big'; plans: Map<string, any>; imported: string[]; design: 'same' | 'changed' | 'gone' | 'unknown'; left: 'same' | 'changed'; rules: number | null | undefined; moved: boolean } {
  let preview = new Map<string, Buffer>()
  const hash = (b: Buffer | undefined) => (b ? createHash('sha256').update(b).digest('hex') : null)
  const s = Object.assign(async (what: string, x: any): Promise<any> => {
    if (what === 'can') return { machining: whatCan(), why: null }
    if (what === 'inspect') {
      preview = new Map([['inspect.json', Buffer.from(JSON.stringify(inspectOf(x, { moved: s.moved })))], ['part.stl', partStl()]])
      return 'preview'
    }
    if (what === 'plan') {
      const { do: _, ...request } = x
      const sha256 = shaOf(x.part, s.moved)
      if (x.part.sha256 && x.part.sha256 !== sha256) return { fails: { codigo: 'part_changed', texto: 'La pieza ha cambiado desde que la miraste.' } }
      const made = planOf(request, s.how, { sha256, rules: s.rules })
      s.plans.set(made.plan.id, made)
      return made.plan.id
    }
    if (what === 'import') {
      s.imported.push(x)
      return x
    }
    if (what === 'read') return (x.id === 'preview' ? preview : s.plans.get(x.id)?.files)?.get(x.file)?.toString('base64') ?? null
    if (what === 'sha256') return hash(s.plans.get(x.id)?.files.get(x.file))
    return {
      unreadable: 0, more: 0, imported: s.imported,
      plans: [...s.plans].map(([id, { plan: p, files }]) => ({
        id, aside: id === p.id ? null : p.id, sha256: hash(files.get('plan.json')), made_at: p.made_at, rules: p.rules, name: p.part.name, part: p.part.ref, material: p.material.id, machine: p.request.machine.name ?? '', minutes: p.times.total, operations: p.operations.length,
        blocked: p.gcode.blocked.length > 0, design: s.design, files: s.left,
      })),
    }
  }, { how, plans: new Map<string, any>(), imported: [] as string[], design: 'same' as 'same' | 'changed' | 'gone' | 'unknown', left: 'same' as 'same' | 'changed', rules: undefined as number | null | undefined, moved: false })
  return s
}

export function makeMachiningBridge(server: Server, o: BridgeOptions = {}): StandIn {
  const listeners: ((x: unknown) => void)[] = []
  let now: { estado?: unknown; fallo?: unknown; hecho?: unknown } = { estado: null, fallo: null }
  let waiting: (() => void)[] = []
  let end: (() => Promise<void>) | null = null
  const begin = (about: object, phase: string, work: () => Promise<any>) => {
    end = async () => {
      const id = await work()
      if (end === null) return
      end = null
      if (id?.fails) s.put({ fallo: { ...about, ...id.fails } })
      else s.put({ hecho: { ...about, id, setAside: null } })
    }
    s.put({ estado: { ...about, fase: phase, hecho: 1, total: 8 } })
    if (!o.waits) void end()
  }
  const s: StandIn = {
    options: o, asked: [], stopped: 0, shown: [], printed: [],
    answer() {
      o.slow = false
      for (const f of waiting) f()
      waiting = []
    },
    put(x) {
      now = { estado: null, fallo: null, ...x }
      for (const g of listeners) g(now)
    },
    finish: async () => { await end?.() },
    bridge: {
      quePuede: async () => {
        if (o.slow) await new Promise<void>((r) => { waiting.push(r) })
        return o.can ?? server('can', null)
      },
      hacer: async (x: any) => {
        s.asked.push(x)
        if (o.refuses !== undefined) return o.refuses
        if (x.do === 'inspect') begin({ do: 'inspect', part: x.part }, 'features', () => server('inspect', x.part))
        else begin({ do: 'plan', part: x.part }, 'toolpaths', () => server('plan', x))
        return { ok: true }
      },
      cancelar: async () => {
        s.stopped++
        end = null
        s.put({})
        return { ok: true }
      },
      alCambiar: (f) => {
        listeners.push(f)
        f(now)
      },
      leer: async (x) => {
        const b = await server('read', x)
        return b === null ? { ok: false, codigo: 'no_esta', texto: 'No está.' } : { ok: true, bytes: Uint8Array.from(atob(b), (c) => c.charCodeAt(0)), ...(x.file === 'plan.json' ? { sha256: await server('sha256', x) } : {}) }
      },
      lista: () => server('list', null),
      importar: async () => {
        if (o.picks === undefined || o.picks === null) return { ok: false, codigo: 'cancelado', texto: '' }
        begin({ do: 'import', part: null }, 'reading', () => server('import', o.picks))
        return { ok: true }
      },
      ensenar: async (x) => {
        s.shown.push(x)
        return o.shows ?? (x.confirmed ? { ok: true } : { ok: false, codigo: 'sin_confirmar', texto: 'Falta la lista de seguridad.' })
      },
      pdf: async (x) => {
        s.printed.push(x)
        return o.prints ?? { ok: true, file: `machining/${x.id}/sheet.${x.lang}.pdf` }
      },
    },
  }
  return s
}
