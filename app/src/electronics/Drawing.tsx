import { useRef, type KeyboardEvent, type ReactElement, type ReactNode } from 'react'
import { FUNCTION_COLOURS, inkOn } from './three/colours.ts'
import type { Function } from './types.ts'

/** A label: what it says, on the colour of its function. */
export function Chip({ x, y, width, height, fn, text, size, radius = 3, dim = false }: { x: number; y: number; width: number; height: number; fn: Function; text: string; size: number; radius?: number; dim?: boolean }): ReactElement {
  return (
    <g className="drawing-chip" data-fn={fn} data-dim={dim || undefined}>
      <rect x={x} y={y} width={width} height={height} rx={radius} fill={FUNCTION_COLOURS[fn]} />
      <text x={x + width / 2} y={y + height / 2} fontSize={size} fill={inkOn(FUNCTION_COLOURS[fn])} textAnchor="middle" dominantBaseline="central">{text}</text>
    </g>
  )
}

/** A golden contact, as in the holes of a board. */
export const Contact = ({ x, y, r = 3.2 }: { x: number; y: number; r?: number }): ReactElement => <circle className="drawing-contact" cx={x} cy={y} r={r} />

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
/**
 * What is inside is one stop of the keyboard: the arrows go to the nearest thing that way, and Enter or the space bar choose it. What can be
 * chosen carries `data-rove` and `tabIndex` −1; the one the keyboard comes in by, 0.
 */
export function Roving({ label, className, children }: { label: string; className?: string; children: ReactNode }): ReactElement {
  const box = useRef<HTMLDivElement>(null)
  const onKey = (e: KeyboardEvent): void => {
    const now = (e.target as Element).closest<SVGElement>('[data-rove]')
    if (!now) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      now.dispatchEvent(new MouseEvent('click', { bubbles: true }))
      return
    }
    const way = ARROWS[e.key]
    if (!way || e.ctrlKey || e.metaKey || e.altKey) return
    e.preventDefault()
    const middle = (x: Element) => { const r = x.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] as const }
    const [x, y] = middle(now)
    let best: SVGElement | null = null
    let least = Infinity
    for (const one of box.current!.querySelectorAll<SVGElement>('[data-rove]')) {
      if (one === now) continue
      const [ox, oy] = middle(one)
      const along = (ox - x) * way[0] + (oy - y) * way[1]
      const aside = Math.abs((ox - x) * way[1]) + Math.abs((oy - y) * way[0])
      // Straight on goes first: what is to one side costs three times what is ahead.
      if (along > 1 && along + aside * 3 < least) {
        least = along + aside * 3
        best = one
      }
    }
    if (best) {
      now.setAttribute('tabindex', '-1')
      best.setAttribute('tabindex', '0')
      best.focus()
      best.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }
  return <div ref={box} className={className} role="group" aria-label={label} onKeyDown={onKey}>{children}</div>
}
