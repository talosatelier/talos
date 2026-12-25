import { useLayoutEffect, useRef, type KeyboardEvent, type ReactElement, type ReactNode } from 'react'
import { nextStop, stopFor, type Stop, type Way } from './roving.ts'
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

const ARROWS: Record<string, Way> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' }
/** What the arrows go to: `data-rove`, and the pins written in a board, `data-rove-row`, with their side. */
const STOPS = '[data-rove], [data-rove-row]'
function placeOf(el: Element): Stop {
  const r = el.getBoundingClientRect()
  return { x: r.x + r.width / 2, y: r.y + r.height / 2, block: el.closest('[data-block]')?.getAttribute('data-block') ?? null, side: el.getAttribute('data-rove-row') as Stop['side'] }
}
/**
 * What is inside is one stop of the keyboard: the arrows go from one thing to another (roving.ts), and Enter or the space bar choose it. What
 * can be chosen carries `tabIndex` −1 always, and the one the keyboard comes in by, `data-entry`: the stop is put here, and React does not
 * touch it.
 */
export function Roving({ label, className, children }: { label: string; className?: string; children: ReactNode }): ReactElement {
  const box = useRef<HTMLDivElement>(null)
  const moved = useRef<{ at: Element; entry: Element | null } | null>(null)
  const all = () => [...box.current!.querySelectorAll<SVGElement>(STOPS)]
  const entry = () => box.current!.querySelector<SVGElement>('[data-entry]')
  useLayoutEffect(() => {
    const stops = all()
    const one = stopFor<Element>(stops, { active: document.activeElement, moved: moved.current, entry: entry() })
    for (const el of stops) el.setAttribute('tabindex', el === one ? '0' : '-1')
  })
  const onKey = (e: KeyboardEvent): void => {
    const now = (e.target as Element).closest<SVGElement>(STOPS)
    if (!now) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      now.dispatchEvent(new MouseEvent('click', { bubbles: true }))
      return
    }
    const way = ARROWS[e.key]
    if (!way || e.ctrlKey || e.metaKey || e.altKey) return
    e.preventDefault()
    const stops = all()
    const next = nextStop(stops.map(placeOf), stops.indexOf(now), way)
    if (next === null) return
    const best = stops[next]!
    moved.current = { at: best, entry: entry() }
    for (const el of stops) el.setAttribute('tabindex', el === best ? '0' : '-1')
    best.focus()
    best.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
  return <div ref={box} className={className} role="group" aria-label={label} onKeyDown={onKey}>{children}</div>
}
