// A stand-in for the electronics bridge (talosElectronics), driven by hand from the test. `makeElectronicsBridge` uses nothing from outside
// itself: it is written into the page (navegador/puente-electronics.ts) and used as it is with `node --test`. What it hands over (designs,
// files) comes from `electronicsServer`, which stays in the process of the test.
import type { ElectronicsBridge } from '../src/electronics/bridge.ts'
import type { Opened } from '../src/electronics/types.ts'
import { filesOf, openedOf, whatCan } from './electronics-design.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface BridgeOptions {
  /** What `quePuede` answers. */
  can?: unknown
  /** `hacer` answers this instead of starting. */
  refuses?: unknown
  /** `hacer` starts and does not finish: it goes on with `finish()`, or with what `put` says. */
  waits?: boolean
}
export interface StandIn {
  bridge: ElectronicsBridge
  options: BridgeOptions
  asked: any[]
  stopped: number
  /** Sends this to the page, as it is. */
  put(x: { estado?: unknown; fallo?: unknown; hecho?: unknown }): void
  /** Ends what is running, well. */
  finish(): Promise<void>
}
/** `what`: 'can' | 'open' | 'read' (base64, or null) | 'list'. */
export type Server = (what: string, x: any) => Promise<any>
export type ElectronicsServer = Server & {
  /** The designs of the project: id → what its file says. */
  designs: Map<string, { opened: Opened; sha256: string }>
  /** What the examples open as. */
  example: Opened
  files: Map<string, Buffer>
  /** What opening one leaves in the preview folder. */
  leaves: (opened: Opened) => Map<string, Buffer>
}

export function electronicsServer(example: Opened = openedOf()): ElectronicsServer {
  const s: ElectronicsServer = Object.assign(async (what: string, x: any): Promise<any> => {
    if (what === 'can') {
      const can = whatCan()
      const { id, name, description } = s.example.design
      return { electronics: { ...can, examples: [{ id, name, description }] }, why: null }
    }
    if (what === 'open') {
      const own = x.source === 'project' ? s.designs.get(x.id) : undefined
      if (x.source === 'project' && !own) return { fails: { codigo: 'no_design', texto: `No hay ningún diseño «${x.id}».` } }
      s.files = s.leaves(own?.opened ?? s.example)
      return { sha256: own?.sha256 ?? null }
    }
    if (what === 'read') return s.files.get(x)?.toString('base64') ?? null
    return { designs: [...s.designs].map(([id, { opened, sha256 }]) => ({ id, name: opened.design.name, sha256 })), misnamed: [], more: 0, project: true, trouble: null }
  }, { designs: new Map<string, { opened: Opened; sha256: string }>(), example, files: new Map<string, Buffer>(), leaves: (o: Opened) => filesOf(o) })
  return s
}

export function makeElectronicsBridge(server: Server, o: BridgeOptions = {}): StandIn {
  const listeners: ((x: unknown) => void)[] = []
  let now: { estado?: unknown; fallo?: unknown; hecho?: unknown } = { estado: null, fallo: null }
  let turn = 0
  let end: (() => Promise<void>) | null = null
  const no = (codigo: string, texto: string) => ({ ok: false as const, codigo, texto })
  const standIn: StandIn = {
    options: o, asked: [], stopped: 0,
    put: (x) => { now = x; for (const f of listeners) f(x) },
    finish: async () => { const f = end; end = null; await f?.() },
    bridge: {
      quePuede: async () => o.can ?? server('can', null),
      hacer: async (p: any) => {
        standIn.asked.push(p)
        if (o.refuses) return o.refuses
        const about = { do: p.do, design: p.design }
        standIn.put({ estado: { ...about, fase: 'reading' }, fallo: null })
        end = async () => {
          const r = await server('open', p.design)
          standIn.put(r.fails ? { estado: null, fallo: { ...about, ...r.fails } } : { estado: null, fallo: null, hecho: { ...about, sha256: r.sha256, turn: ++turn } })
        }
        if (!o.waits) setTimeout(() => void standIn.finish(), 10)
        return { ok: true }
      },
      cancelar: async () => { standIn.stopped++; end = null; standIn.put({ estado: null, fallo: null }); return { ok: true } },
      alCambiar: (f: (x: unknown) => void) => { listeners.push(f); f(now) },
      leer: async ({ file }: { file: string }) => {
        const b = (await server('read', file)) as string | null
        return b === null ? no('no_esta', `No se puede leer ${file}.`) : { ok: true, bytes: Uint8Array.from(atob(b), (c) => c.charCodeAt(0)) }
      },
      lista: () => server('list', null),
    } as unknown as ElectronicsBridge,
  }
  return standIn
}
