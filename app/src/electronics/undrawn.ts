// What the page says of what its 3D does not draw, or does not draw as the design has it: a line for each reason, with what it is by its name.

import { t } from '../idioma/idioma.ts'
import { say, selectionName } from './names.ts'
import { splitPin } from './read.ts'
import type { Indexed } from './related.ts'
import type { Remark } from './three/remarks.ts'

/** Those that are named; the rest, counted. */
const NAMED = 3
/** What matters most, first. */
const ORDER = ['failed', 'unkeyed', 'untraced', 'unshaped', 'untwisted', 'thinned'] as const satisfies readonly Remark['why'][]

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

export function undrawnNotes(x: Indexed, remarks: readonly Remark[]): Note[] {
  return ORDER.flatMap((why) => {
    const names = [...new Set(remarks.filter((r) => r.why === why).map((r) => nameOf(x, r)))]
    if (names.length === 0) return []
    const said = names.slice(0, NAMED)
    if (names.length > NAMED) said.push(t('electronics.wiring.missing.more', { n: names.length - NAMED }))
    return [{ why, text: t(`electronics.wiring.${why}`, { n: names.length, names: said.join(', ') }), alert: why === 'failed' }]
  })
}
