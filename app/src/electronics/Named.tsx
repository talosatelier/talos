import type { ReactElement } from 'react'
import { t } from '../idioma/idioma.ts'
import { componentName, pinName, pointedName } from './names.ts'
import { splitPin } from './read.ts'
import type { Indexed } from './related.ts'
import type { Selection } from './types.ts'

/**
 * Something of the design by its name, on a button or a label. A wire goes from one end to the other, an end to a line, and what the file
 * calls it stays apart and small, for whoever looks for it there. `boards`: the ends without their pins, where these are said beside it.
 */
export function Named({ x, of, boards = false }: { x: Indexed; of: Selection & { connector?: string }; boards?: boolean }): ReactElement {
  const w = of.kind === 'wire' ? x.wires.get(of.id) : undefined
  if (!w) return <>{pointedName(x, of)}</>
  const end = (pin: string): string => (boards ? componentName(x, splitPin(pin).component) : pinName(x, pin))
  return <span className="electronics-wire"><span>{end(w.from)}</span> <span>{t('electronics.wire.to', { to: end(w.to) })}</span> <span className="electronics-wire__id mono">{w.id}</span></span>
}
