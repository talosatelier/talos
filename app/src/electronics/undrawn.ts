// What the page says of what its 3D does not draw, or does not draw as the design has it: a line for each reason, with what it is by its name.

import { t } from '../idioma/idioma.ts'
import { say, selectionName } from './names.ts'
import { splitPin } from './read.ts'
import type { Indexed } from './related.ts'
import type { Remark } from './three/remarks.ts'
import type { Body, Drawing, WiringViewer } from './three/viewer.ts'
import type { Opened } from './types.ts'

/** Those that are named; the rest, counted. */
const NAMED = 3
/** What matters most, first. */
const ORDER = ['failed', 'unkeyed', 'unpaired', 'untraced', 'unshaped', 'untwisted', 'thinned'] as const satisfies readonly Remark['why'][]

export interface Note { why: Remark['why']; text: string; /** It is a trouble: it is read out at once. */ alert: boolean }

function nameOf(x: Indexed, r: Remark): string {
  const { design, parts, mechanics } = x.opened
  if (r.kind === 'cable') { const c = design.cables.find((k) => k.id === r.id); return c ? say(c.name) : r.id }
  if (r.kind === 'body') { const m = mechanics.find((k) => k.id === r.id); return m ? say(m.name) : r.id }
  if (r.kind !== 'connector') return selectionName(x, { kind: r.kind, id: r.id })
  // Of a connector, that of its part: it is so in all those of the design.
  const { component, pin } = splitPin(r.id)
  const part = parts[x.components.get(component)?.part ?? '']
  return `${part?.name ?? component} · ${pin}`
}

/** `any`: something is on screen. Without it there is no rest that is seen. */
export function undrawnNotes(x: Indexed, remarks: readonly Remark[], any = true): Note[] {
  return ORDER.flatMap((why) => {
    const its = remarks.filter((r) => r.why === why)
    if (its.length === 0) return []
    // How many things have each name. What is said of a part is said once, however many there are of it.
    const names = new Map<string, number>()
    for (const r of its) { const name = nameOf(x, r); names.set(name, r.kind === 'connector' && why !== 'failed' ? 1 : (names.get(name) ?? 0) + 1) }
    const count = (some: [string, number][]): number => some.reduce((sum, [, n]) => sum + n, 0)
    const [named, more] = [[...names].slice(0, NAMED), count([...names].slice(NAMED))]
    const said = [...named.map(([name, n]) => (n > 1 ? `${n} × ${name}` : name)), ...(more > 0 ? [t('electronics.wiring.missing.more', { n: more })] : [])]
    const text = t(`electronics.wiring.${why}`, { n: count([...names]), names: said.join(', ') })
    return [{ why, text: why === 'failed' ? withRest(text, any) : text, alert: why === 'failed' }]
  })
}

/** What is said of something that is missing, and that the rest is there, if there is any. */
export const withRest = (text: string, any: boolean): string => (any ? `${text} ${t('electronics.wiring.rest')}` : text)

/** All that came of drawing a design. `any`: something of it is on screen. */
export interface Drawn extends Drawing { any: boolean }

/**
 * Draws a design with its mechanics, or with those of the assembly that is open: `bodies`. Null if by then nobody waits for it any more (`wanted`).
 * The parts of the project are already in the app: those the program leaves are only of the examples.
 */
export async function drawAll(v: Pick<WiringViewer, 'open' | 'mechanics' | 'state'>, opened: Opened, bodies: Body[] | null, load: (file: string) => Promise<ArrayBuffer>, wanted: () => boolean): Promise<Drawn | null> {
  const r = await v.open(bodies ? { ...opened, mechanics: [] } : opened, load)
  if (!wanted()) return null
  const more = bodies ? await v.mechanics(bodies) : []
  if (!wanted()) return null
  const { solid, cables, mechanics } = v.state().triangles
  return { ...r, said: [...r.said, ...more], any: solid + cables + mechanics > 0 }
}
