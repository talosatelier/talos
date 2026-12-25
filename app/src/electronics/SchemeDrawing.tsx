import { memo, type ReactElement } from 'react'
import { Chip, Contact, Roving } from './Drawing.tsx'
import type { PlacedRow } from './layout.ts'
import { MONO, SIZE, type Block, type Line, type Row, type Scheme, type Strand, VOLTS } from './scheme.ts'
import { FUNCTION_COLOURS } from './three/colours.ts'
import type { Related } from './three/viewer.ts'
import type { Function, Selection } from './types.ts'
import { t } from '../idioma/idioma.ts'

type Point = [number, number]
/** From one strand of a ribbon to the next, and how wide each one is. */
const STEP = 2.6
const THICK = 1.7
const CORNER = 5
const LABEL = { width: 35, height: 14, gap: 6 } as const

/** Without the points that change nothing. */
function clean(points: readonly Point[]): Point[] {
  const out: Point[] = []
  for (const p of points) {
    const [a, b] = [out.at(-2), out.at(-1)]
    if (b && Math.abs(b[0] - p[0]) < 0.01 && Math.abs(b[1] - p[1]) < 0.01) continue
    if (a && b && ((Math.abs(a[0] - b[0]) < 0.01 && Math.abs(b[0] - p[0]) < 0.01) || (Math.abs(a[1] - b[1]) < 0.01 && Math.abs(b[1] - p[1]) < 0.01))) out.pop()
    out.push(p)
  }
  return out
}
/** The line, `off` to its left, with its corners rounded. All its stretches are upright or level. */
export function strandPath(points: readonly Point[], off: number): string {
  const p = clean(points)
  if (p.length < 2) return ''
  const way = p.slice(1).map((q, i): Point => [Math.sign(Math.round((q[0] - p[i]![0]) * 100)), Math.sign(Math.round((q[1] - p[i]![1]) * 100))])
  const at = p.map(([x, y], i): Point => {
    const [a, b] = [way[i - 1], way[i]]
    const turns = a && b ? [a, b] : [a ?? b!]
    return turns.reduce<Point>((s, [dx, dy]) => [s[0] + dy * off, s[1] - dx * off], [x, y])
  })
  let d = `M${at[0]!.join(' ')}`
  for (let i = 1; i < at.length - 1; i++) {
    const [a, b, c] = [at[i - 1]!, at[i]!, at[i + 1]!]
    const r = Math.min(CORNER, Math.hypot(b[0] - a[0], b[1] - a[1]) / 2, Math.hypot(c[0] - b[0], c[1] - b[1]) / 2)
    const back = way[i - 1]!
    const on = way[i]!
    d += `L${b[0] - back[0] * r} ${b[1] - back[1] * r}Q${b[0]} ${b[1]} ${b[0] + on[0] * r} ${b[1] + on[1] * r}`
  }
  return `${d}L${at.at(-1)!.join(' ')}`
}

export interface Looks {
  selection: Selection | null
  related: Related | null
  /** What is hidden by the layers. */
  hides: (s: Strand) => boolean
  select: (s: Selection | null) => void
  /** What a chip does when it is pressed: it is not something that is chosen. */
  open?: (device: string) => void
}
const same = (a: Selection | null, b: Selection | null): boolean => a !== null && b !== null && a.kind === b.kind && a.id === b.id
const strandLit = (s: Strand, r: Related | null): boolean => r === null || (s.wire !== null ? r.wires.has(s.wire) : s.net !== null ? r.nets.has(s.net) : s.pins.every((p) => r.pins.has(p)))

/** The blocks and the lines of a schematic, already placed. `scale`: pixels of the screen for each one of the drawing. */
export const SchemeDrawing = memo(function SchemeDrawing({ scheme, looks, scale, label, naming }: {
  scheme: Scheme; looks: Looks; scale: number; label: string
  /** What a line is called for whoever cannot see it. */
  naming: (s: Strand) => string
}): ReactElement {
  const pad = 10
  const width = scheme.width + 2 * pad
  const height = scheme.height + 2 * pad
  const chosen = scheme.blocks.find((b) => same(b.target, looks.selection)) ?? scheme.blocks.find((b) => b.main) ?? scheme.blocks.find((b) => b.target)
  return (
    <Roving label={label} className="scheme">
      <svg className="drawing" width={width * scale} height={height * scale} viewBox={`${-pad} ${-pad} ${width} ${height}`} onClick={(e) => { if (e.target === e.currentTarget) looks.select(null) }}>
        {scheme.lines.map((l) => <Ribbon key={l.id} line={l} looks={looks} naming={naming} />)}
        {scheme.blocks.map((b) => <BlockDrawing key={b.id} block={b} looks={looks} entry={b === chosen} lines={scheme.lines} />)}
      </svg>
    </Roving>
  )
})

function Ribbon({ line, looks, naming }: { line: Line; looks: Looks; naming: (s: Strand) => string }): ReactElement {
  const n = line.strands.length
  // Those chosen go last: on top of the rest.
  const order = line.strands.map((s, i) => ({ s, i })).filter(({ s }) => !looks.hides(s)).sort((a, b) => Number(same(a.s.target, looks.selection)) - Number(same(b.s.target, looks.selection)))
  return (
    <g className="scheme-line" data-line={line.id}>
      {order.map(({ s, i }) => {
        const d = strandPath(line.place.points, (i - (n - 1) / 2) * STEP)
        return (
          <g key={i} className="scheme-strand" data-dim={!strandLit(s, looks.related) || undefined} data-chosen={same(s.target, looks.selection) || undefined} data-fn={s.fn} data-hace="electronics-strand" data-target={`${s.target.kind}:${s.target.id}`}
            onClick={() => looks.select(same(s.target, looks.selection) ? null : s.target)}>
            <title>{naming(s)}</title>
            <path className="scheme-strand__grip" d={d} strokeWidth={n > 1 ? STEP : 11} />
            <path className="scheme-strand__line" d={d} stroke={FUNCTION_COLOURS[s.fn]} strokeWidth={same(s.target, looks.selection) ? THICK + 1.2 : THICK} />
          </g>
        )
      })}
    </g>
  )
}

function BlockDrawing({ block: b, looks, entry, lines }: { block: Block; looks: Looks; entry: boolean; lines: readonly Line[] }): ReactElement {
  const { x, y, width, height } = b.place
  const { related: r, selection } = looks
  const chosen = same(b.target, selection)
  const lit = r === null || (b.target?.kind === 'component' ? r.components.has(b.target.id) : b.rows.some((q) => q.pins.some((p) => r.pins.has(p))))
  const row = new Map(b.rows.map((q) => [`${q.side}:${q.key}`, q]))
  const { open } = looks
  const choose = b.target ? () => looks.select(chosen ? null : b.target) : open && !b.id.startsWith('~') ? () => open(b.id) : undefined
  if (b.symbol) {
    const middle = { x: x + width / 2, y: y + height / 2 }
    return (
      <g className="scheme-block" data-block={b.id} data-symbol={b.symbol} data-dim={!lit || undefined} data-chosen={chosen || undefined}>
        <g role="button" tabIndex={-1} data-entry={entry || undefined} aria-pressed={chosen} data-rove data-hace="electronics-block" aria-label={t('electronics.scheme.block', { name: b.title.join(' '), part: b.sub })} onClick={choose}>
          <title>{b.title.join(' ')}</title>
          {b.symbol === 'motor' ? <circle className="scheme-block__body" cx={middle.x} cy={middle.y} r={width / 2} /> : <rect className="scheme-block__body" x={x} y={y + 1} width={width} height={height - 2} rx={4} />}
          <text className="scheme-block__title" x={middle.x} y={middle.y} textAnchor="middle" dominantBaseline="central" fontSize={b.symbol === 'motor' ? SIZE.title : SIZE.chip}>{b.symbol === 'motor' ? 'M' : b.sub}</text>
        </g>
        {b.symbol === 'plug' && b.place.rows.map((p) => <Contact key={`${p.side}:${p.key}`} x={p.x} y={p.y} r={2.8} />)}
      </g>
    )
  }
  return (
    <g className="scheme-block" data-block={b.id} data-main={b.main || undefined} data-dim={!lit || undefined} data-chosen={chosen || undefined}>
      <g {...(choose ? { role: 'button', tabIndex: -1, 'data-entry': entry || undefined, 'aria-pressed': b.target ? chosen : undefined, 'data-rove': true, 'data-hace': b.target ? 'electronics-block' : 'electronics-chip', 'aria-label': t('electronics.scheme.block', { name: b.title.join(' '), part: b.sub }), onClick: choose } : {})}>
        <rect className="scheme-block__body" x={x} y={y} width={width} height={height} rx={6} />
        <text className="scheme-block__title" x={x + 11} y={y + 15} fontSize={SIZE.title}>
          {b.title.map((s, i) => <tspan key={i} x={x + 11} dy={i === 0 ? 0 : 14}>{s}</tspan>)}
        </text>
        <text className="scheme-block__sub" x={x + 11} y={y + 15 + b.title.length * 14 - 1} fontSize={SIZE.sub}>{b.sub}</text>
        {b.terminated !== false && <Resistor x={x + width - 50} y={y + 15 + b.title.length * 14 - 4} known={b.terminated !== null} />}
      </g>
      {b.place.rows.map((p) => { const q = row.get(`${p.side}:${p.key}`)!; return <RowDrawing key={`${p.side}:${p.key}`} row={q} at={p} looks={looks} hidden={hidden(q, lines, looks)} /> })}
    </g>
  )
}

/** Its label goes with its lines: if the layers hide them all, it is not there. */
function hidden(q: Row, lines: readonly Line[], looks: Looks): boolean {
  const its = lines.filter((l) => l.strands.some((s) => s.pins.some((p) => q.pins.includes(p)))).flatMap((l) => l.strands.filter((s) => s.pins.some((p) => q.pins.includes(p))))
  return its.length > 0 && its.every(looks.hides)
}

/** 120 Ω between the two lines of a bus. `known`: if not, nobody says whether they are on. */
function Resistor({ x, y, known }: { x: number; y: number; known: boolean }): ReactElement {
  return (
    <g className="scheme-resistor" data-unsaid={!known || undefined}>
      {!known && <title>{t('electronics.scheme.termination.unsaid')}</title>}
      <path d={`M${x} ${y}h2l1.5 -3 3 6 3 -6 3 6 1.5 -3h2`} />
      <text x={x + 19} y={y} dominantBaseline="central" fontSize={7.5}>{known ? '120 Ω' : '120 Ω?'}</text>
    </g>
  )
}

function RowDrawing({ row: q, at, looks, hidden: gone }: { row: Row; at: PlacedRow; looks: Looks; hidden: boolean }): ReactElement {
  const left = at.side === 'left'
  const r = looks.related
  const dim = r !== null && !q.pins.some((p) => r.pins.has(p))
  const only = q.pins.length === 1 ? q.pins[0]! : null
  const target: Selection | null = only === null ? null : { kind: 'pin', id: only }
  const strong = q.strong.length * SIZE.row * MONO
  const tx = left ? at.x + 9 : at.x - 9
  const n = Math.min(q.pins.length, 4)
  return (
    <g className="scheme-row" data-dim={dim || undefined} data-chosen={same(target, looks.selection) || undefined} data-row={q.key} {...(target ? {
      role: 'button', tabIndex: -1, 'aria-pressed': same(target, looks.selection), 'aria-label': [`${q.strong} ${q.text}`.trim(), q.chip?.text, q.chip?.volts].filter(Boolean).join(', '),
      'data-rove-row': at.side, 'data-hace': 'electronics-row', onClick: () => looks.select(same(target, looks.selection) ? null : target),
    } : {})}>
      {target && <rect className="scheme-row__grip" x={left ? at.x : at.x - strong - 40} y={at.y - 9} width={strong + 40} height={18} />}
      <text x={tx} y={at.y} fontSize={SIZE.row} dominantBaseline="central" textAnchor={left ? 'start' : 'end'}>
        {q.strong !== '' && <tspan className="scheme-row__strong">{q.strong}</tspan>}
        {q.text !== '' && <tspan className="scheme-row__text">{q.strong === '' ? q.text : ` ${q.text}`}</tspan>}
      </text>
      {Array.from({ length: n }, (_, i) => <Contact key={i} x={at.x} y={at.y + (i - (n - 1) / 2) * (n > 1 ? STEP : 0)} r={n > 1 ? 1.6 : 2.8} />)}
      {q.chip && !gone && <Chip x={left ? at.x - LABEL.gap - LABEL.width : at.x + LABEL.gap} y={at.y - LABEL.height / 2} width={LABEL.width} height={LABEL.height} fn={q.chip.fn} text={q.chip.text} size={SIZE.chip} />}
      {q.chip?.volts !== undefined && !gone && <Volts x={left ? at.x - LABEL.gap - LABEL.width - VOLTS.gap - VOLTS.width : at.x + LABEL.gap + LABEL.width + VOLTS.gap} y={at.y - LABEL.height / 2} fn={q.chip.fn} text={q.chip.volts} />}
    </g>
  )
}

/** The level a line works at: in outline, so that it is not taken for the label of a supply, which is full. */
function Volts({ x, y, fn, text }: { x: number; y: number; fn: Function; text: string }): ReactElement {
  return (
    <g className="drawing-volts">
      <rect x={x + 0.5} y={y + 0.5} width={VOLTS.width - 1} height={LABEL.height - 1} rx={2.5} stroke={FUNCTION_COLOURS[fn]} />
      <text x={x + VOLTS.width / 2} y={y + LABEL.height / 2} fontSize={SIZE.chip} textAnchor="middle" dominantBaseline="central">{text}</text>
    </g>
  )
}
