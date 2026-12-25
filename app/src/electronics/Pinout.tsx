import { useMemo, type ReactElement } from 'react'
import { t } from '../idioma/idioma.ts'
import { Chip, Contact, Roving } from './Drawing.tsx'
import { componentName, functionName, say } from './names.ts'
import { banksOf, type Bank, type BankPin } from './pinout.ts'
import { partOf, type Indexed } from './related.ts'
import type { Looks } from './SchemeDrawing.tsx'
import { FUNCTION_COLOURS, FUNCTIONS } from './three/colours.ts'
import type { Function } from './types.ts'

/** Measured on the reference, in proportion: the chip, its four holes, the contacts and the labels. */
const CHIP = 122
const PITCH = 26
const TOP = 50
const LABEL = { width: 82, height: 19.5, gap: 2 } as const
const WIRE = 22
const HOLE = { r: 6.6, inset: 16.5 } as const
/** A letter of a label, in the font it is written with. */
const LETTER = 0.6
const FONT = 10
const cut = (s: string, most: number): string => (s.length > most ? `${s.slice(0, most - 1)}…` : s)

export interface ChosenChip { component: string; device: string | null }
/** What is taken by a bank, side by side: the labels it has, and the count of those that do not fit. */
const reachOf = (pins: readonly BankPin[]): number => (pins.length === 0 ? 8 : WIRE + (LABEL.width + LABEL.gap) * (1 + Math.max(0, ...pins.map((p) => p.also.length + (p.more > 0 ? 0.36 : 0)))))
const widthOf = (b: Bank): number => reachOf(b.left) + CHIP + reachOf(b.right)
const BETWEEN = 44
const LEAST = 0.78
/** Two banks side by side, as in the reference, if they can be read; if not, one under the other. */
function fit(banks: Bank[], room: number): number | null {
  const [a = 0, b = 0] = banks.map(widthOf).sort((p, q) => q - p)
  const s = room / (a + b + BETWEEN)
  return s >= LEAST ? Math.min(1, s) : null
}

/** The pins of a board, or of one of its chips, bank by bank. */
export function Pinout({ x, component, looks, chosen, choose, room, zoom }: {
  x: Indexed; component: string; looks: Looks
  /** The chip whose pins were asked for. */
  chosen: ChosenChip; choose: (c: ChosenChip) => void
  /** Pixels there are across. */
  room: number; zoom: number
}): ReactElement {
  const part = partOf(x, component)
  // The pin chosen somewhere else is of one of its chips: that chip is what is shown.
  const inChip = looks.selection?.kind === 'pin' && looks.selection.id.startsWith(`${component}:`) ? part.devices.find((d) => d.pins.some((p) => `${component}:${p.id}` === (looks.selection as { id: string }).id))?.id ?? null : null
  const id = chosen.component === component && chosen.device !== null ? chosen.device : inChip
  const device = part.devices.find((d) => d.id === id) ?? null
  const { banks, scale } = useMemo(() => {
    const all = banksOf(part, device)
    if (all.length < 2) return { banks: all, scale: Math.max(LEAST, Math.min(1, room / Math.max(1, ...all.map(widthOf)))) * zoom }
    const fewer = banksOf(part, device, 1)
    const [two, one] = [fit(all, room), fit(fewer, room)]
    return two !== null ? { banks: all, scale: two * zoom } : one !== null ? { banks: fewer, scale: one * zoom } : { banks: all, scale: Math.max(LEAST, Math.min(1, room / Math.max(...all.map(widthOf)))) * zoom }
  }, [part, device, room, zoom])
  const pins = banks.flatMap((b) => [...b.left, ...b.right])
  const functions = new Set(pins.flatMap((p) => [p.pin.function, ...p.also.map((a) => a.fn)]))
  const first = pins.find((p) => looks.selection?.kind === 'pin' && looks.selection.id === `${component}:${p.pin.id}`) ?? pins[0]
  const name = device ? `${componentName(x, component)} · ${device.name}` : componentName(x, component)
  return (
    <section className="pinout" aria-label={t('electronics.pinout')} data-pinout={device ? device.id : 'board'}>
      <header className="electronics-block__head">
        <h2 className="pinout__title">{t('electronics.pinout')} <span className="pinout__count">{t('electronics.pinout.pins', { n: pins.length })}</span></h2>
        <span className="recortar pinout__of">{name}</span>
      </header>
      {part.devices.length > 0 && (
        <div className="segmentado pinout__which" role="radiogroup" aria-label={t('electronics.pinout.which')}>
          {[null, ...part.devices.filter((d) => d.pins.length > 0)].map((d) => (
            <button key={d?.id ?? ''} type="button" role="radio" className={`segmentado__opcion${(d?.id ?? null) === (device?.id ?? null) ? ' es-activa' : ''}`} aria-checked={(d?.id ?? null) === (device?.id ?? null)} title={d?.kind} data-hace="electronics-pins-of" onClick={() => {
              // Choosing the board with a pin of its chip chosen: that pin would bring the chip back.
              if (d === null && inChip !== null) looks.select({ kind: 'component', id: component })
              choose({ component, device: d?.id ?? null })
            }}>{d ? d.name : t('electronics.pinout.boardItself')}</button>
          ))}
        </div>
      )}
      {banks.some((b) => !b.verified) && <p className="pinout__notice">{t('electronics.pinout.notVerified')}</p>}
      <Roving className="pinout__banks" label={t('electronics.pinout.drawing', { name })}>
        {banks.map((b) => <BankDrawing key={b.key} bank={b} chip={device?.name ?? part.name} component={component} x={x} looks={looks} scale={scale} first={first} />)}
      </Roving>
      <Legend functions={functions} />
    </section>
  )
}

function BankDrawing({ bank, chip, component, x, looks, scale, first }: { bank: Bank; chip: string; component: string; x: Indexed; looks: Looks; scale: number; first: BankPin | undefined }): ReactElement {
  const rows = Math.max(bank.left.length, bank.right.length)
  const height = 2 * TOP + Math.max(0, rows - 1) * PITCH
  const from = reachOf(bank.left)
  const width = widthOf(bank)
  const name = chip.toUpperCase()
  // Written along the chip, as long as it has room for; on a short one, across.
  const along = rows > 3
  const size = Math.min(10, (along ? height - 2 * (HOLE.inset + HOLE.r + 8) : CHIP - 44) / (Math.max(1, name.length) * 0.78))
  const title = bank.verified && bank.name ? say(bank.name) : bank.name ? `${t('electronics.pinout.bank', { n: bank.n })} · ${say(bank.name)}` : t('electronics.pinout.bank', { n: bank.n })
  return (
    <figure className="pinout-bank" data-bank={bank.n}>
      <figcaption>{title}</figcaption>
      <svg className="drawing" width={width * scale} height={height * scale} viewBox={`0 0 ${width} ${height}`}>
        <rect className="pinout-chip" x={from} y={0.5} width={CHIP} height={height - 1} rx={8.5} />
        {[from + HOLE.inset, from + CHIP - HOLE.inset].flatMap((cx) => [HOLE.inset, height - HOLE.inset].map((cy) => <circle key={`${cx}/${cy}`} className="pinout-hole" cx={cx} cy={cy} r={HOLE.r} />))}
        <text className="pinout-chip__name" fontSize={size} textAnchor="middle" dominantBaseline="central" transform={`translate(${from + CHIP / 2} ${height / 2}) ${along ? ' rotate(-90)' : ''}`}>{name}</text>
        {(['left', 'right'] as const).flatMap((side) => bank[side].map((p, i) => (
          <PinDrawing key={p.pin.id} p={p} left={side === 'left'} edge={side === 'left' ? from : from + CHIP} y={TOP + i * PITCH} component={component} x={x} looks={looks} entry={p === first} />
        )))}
      </svg>
    </figure>
  )
}

function PinDrawing({ p, left, edge, y, component, x, looks, entry }: { p: BankPin; left: boolean; edge: number; y: number; component: string; x: Indexed; looks: Looks; entry: boolean }): ReactElement {
  const { pin } = p
  const full = `${component}:${pin.id}`
  const chosen = looks.selection?.kind === 'pin' && looks.selection.id === full
  const r = looks.related
  // With its own board chosen, all of it is what is chosen.
  const lit = r === null || r.pins.has(full) || (looks.selection?.kind === 'component' && looks.selection.id === component)
  const net = x.netsOfPin.get(full)?.[0] ?? null
  const way = left ? -1 : 1
  const at = (k: number) => (left ? edge - WIRE - LABEL.width - k * (LABEL.width + LABEL.gap) : edge + WIRE + k * (LABEL.width + LABEL.gap))
  const label = { width: LABEL.width, height: LABEL.height, y: y - LABEL.height / 2 }
  const fit = (text: string) => ({ text: cut(text, 13), size: Math.min(FONT, (LABEL.width - 6) / (Math.min(text.length, 13) * LETTER)) })
  const also = p.also.map((a) => a.text).concat(p.more > 0 ? [t('electronics.pinout.more', { n: p.more })] : [])
  return (
    <g className="pinout-pin" data-pin={pin.id} data-net={net?.id} data-dim={!lit || undefined} data-chosen={chosen || undefined} role="button" tabIndex={-1} data-entry={entry || undefined} aria-pressed={chosen} data-rove data-hace="electronics-pin"
      aria-label={t('electronics.pinout.pin', { name: pin.name, fn: functionName(pin.function), pin: pin.id, more: `${also.length > 0 ? t('electronics.pinout.pin.also', { alternates: also.join(', ') }) : ''}${net ? `; ${t('electronics.pinout.used')}` : ''}` })}
      onClick={() => looks.select(chosen ? null : { kind: 'pin', id: full })}>
      <path className="pinout-pin__wire" d={`M${edge - way * 10} ${y}H${edge + way * WIRE}`} style={net ? { stroke: FUNCTION_COLOURS[net.function], strokeWidth: 2.6 } : undefined} data-fn={net?.function} />
      <Contact x={edge - way * 10.5} y={y} r={4} />
      <Chip x={at(0)} {...label} fn={pin.function} {...fit(pin.name)} radius={4} />
      {p.also.map((a, i) => <Chip key={a.text} x={at(i + 1)} {...label} fn={a.fn} {...fit(a.text)} radius={4} />)}
      {p.more > 0 && <text className="pinout-pin__more" x={left ? at(p.also.length) - 5 : at(p.also.length + 1) + 3} y={y} fontSize={9.5} textAnchor={left ? 'end' : 'start'} dominantBaseline="central">{t('electronics.pinout.more', { n: p.more })}</text>}
      {chosen && <rect className="pinout-pin__ring" x={at(0) - 2.5} y={label.y - 2.5} width={LABEL.width + 5} height={LABEL.height + 5} rx={6} />}
    </g>
  )
}

/** The colours of what is on screen, as in the reference: little squares under a thin line. */
export function Legend({ functions }: { functions: ReadonlySet<Function> }): ReactElement {
  return (
    <ul className="pinout-legend" aria-label={t('electronics.pinout.legend')}>
      {FUNCTIONS.filter((f) => functions.has(f)).map((f) => <li key={f}><span className="electronics-swatch" data-fn={f} style={{ background: FUNCTION_COLOURS[f] }} />{functionName(f)}</li>)}
      <li><svg width="22" height="10" aria-hidden="true"><path d="M1 5H21" stroke="currentColor" strokeWidth="2.6" /></svg>{t('electronics.pinout.legend.used')}</li>
    </ul>
  )
}
