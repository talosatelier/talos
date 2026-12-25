import type { ReactElement } from 'react'
import { t } from '../idioma/idioma.ts'
import { Contact, Roving } from './Drawing.tsx'
import type { CanBus } from './lines.ts'
import { say } from './names.ts'
import type { Looks } from './SchemeDrawing.tsx'
import { sansWidth, wrap } from './scheme.ts'
import { FUNCTION_COLOURS } from './three/colours.ts'

const NODE = { width: 112, height: 58, gap: 22 } as const
const HIGH = 90
const LOW = 114
const END = 70

/** A CAN bus from one end to the other: its two lines, who hangs from them in the order of the wire, and the 120 Ω of each end. */
export function BusDrawing({ bus, looks, scale, focus }: { bus: CanBus; looks: Looks; scale: number; focus: string | null }): ReactElement {
  const step = NODE.width + NODE.gap
  const width = 2 * END + bus.along.length * step - NODE.gap
  const middle = (i: number) => END + i * step + NODE.width / 2
  const colour = FUNCTION_COLOURS.can
  const { related: r, selection } = looks
  const lit = (net: string) => r === null || r.nets.has(net)
  const name = bus.along.map((n) => (n.terminated === false ? say(n.component.label) : t(n.terminated ? 'electronics.scheme.bus.terminated' : 'electronics.scheme.bus.unsaid', { name: say(n.component.label) }))).join(' → ')
  const ends = [bus.along[0], bus.along.length > 1 ? bus.along.at(-1) : undefined]
  /** One of its two lines, a piece for each stretch with a name of its own: from the contact of a board to that of another. */
  const line = (which: 'high' | 'low', y: number, joint: number, text: string) => bus.stretches.map((s, i) => ({ net: s[which], i })).filter(({ net, i }) => net !== null && net !== bus.stretches[i - 1]?.[which]).map(({ net, i }) => {
    const next = bus.stretches.findIndex((s, j) => j > i && s[which] !== net)
    const d = `M${i === 0 ? END - 26 : middle(i) + joint} ${y}H${next < 0 ? width - END + 26 : middle(next) + joint}`
    const chosen = selection?.kind === 'net' && selection.id === net
    return (
      <g key={i} className="scheme-strand" data-dim={!lit(net!) || undefined} data-chosen={chosen || undefined} data-fn="can" data-hace="electronics-bus-line" data-net={net} role="button" tabIndex={-1} aria-pressed={chosen} aria-label={`${text} · ${net}`} data-rove onClick={() => looks.select(chosen ? null : { kind: 'net', id: net! })}>
        <title>{net}</title>
        <path className="scheme-strand__grip" d={d} strokeWidth={14} />
        <path className="scheme-strand__line" d={d} stroke={colour} strokeWidth={2.2} />
        <text className="bus-line" x={middle(i) + NODE.width / 2 + NODE.gap / 2} y={y - 6} textAnchor="middle" fontSize={8}>{text}</text>
      </g>
    )
  })
  return (
    <Roving className="scheme" label={t('electronics.scheme.bus.label', { along: name })}>
      <svg className="drawing" width={width * scale} height={134 * scale} viewBox={`0 0 ${width} 134`}>
        {line('high', HIGH, -9, 'H')}
        {line('low', LOW, 9, 'L')}
        {bus.chain && ends.map((n, i) => n !== undefined && n.terminated !== false && (
          <g key={i} className="bus-end" data-end={n.component.id} data-unsaid={n.terminated === null || undefined}>
            {n.terminated === null && <title>{t('electronics.scheme.termination.unsaid')}</title>}
            <path d={`M${i === 0 ? END - 26 : width - END + 26} ${HIGH}v3.5l-4 2 8 3.2 -8 3.2 8 3.2 -8 3.2 4 2V${LOW}`} />
            <text x={i === 0 ? END - 36 : width - END + 36} y={(HIGH + LOW) / 2} textAnchor={i === 0 ? 'end' : 'start'} dominantBaseline="central" fontSize={9}>{n.terminated ? '120 Ω' : '120 Ω?'}</text>
          </g>
        ))}
        {bus.along.map((n, i) => {
          const c = n.component
          const chosen = selection?.kind === 'component' && selection.id === c.id
          const title = wrap(say(c.label), (NODE.width - 10) / 10.5, 3, sansWidth)
          const x = middle(i)
          return (
            <g key={c.id} className="scheme-block" data-bus-node={c.id} data-main={c.id === focus || undefined} data-chosen={chosen || undefined} data-dim={(r !== null && !r.components.has(c.id)) || undefined}>
              <path className="bus-stub" d={`M${x - 9} ${NODE.height}V${HIGH}M${x + 9} ${NODE.height}V${LOW}`} stroke={colour} />
              <circle className="bus-joint" cx={x - 9} cy={HIGH} r={2.4} fill={colour} />
              <circle className="bus-joint" cx={x + 9} cy={LOW} r={2.4} fill={colour} />
              <g role="button" tabIndex={-1} data-entry={i === 0 || undefined} aria-pressed={chosen} data-rove data-hace="electronics-bus-node" aria-label={say(c.label)} onClick={() => looks.select(chosen ? null : { kind: 'component', id: c.id })}>
                <rect className="scheme-block__body" x={x - NODE.width / 2} y={1} width={NODE.width} height={NODE.height - 1} rx={6} />
                <text className="scheme-block__title" x={x} textAnchor="middle" y={[24, 18, 13][title.length - 1]} fontSize={10.5}>{title.map((s, j) => <tspan key={j} x={x} dy={j === 0 ? 0 : 12}>{s}</tspan>)}</text>
                {n.canId !== null && <text className="scheme-block__sub" x={x} y={51} textAnchor="middle" fontSize={8.5}>ID {n.canId}</text>}
              </g>
              <Contact x={x - 9} y={NODE.height} r={2.4} />
              <Contact x={x + 9} y={NODE.height} r={2.4} />
            </g>
          )
        })}
      </svg>
    </Roving>
  )
}
