import { useId, useState, type ReactElement, type ReactNode } from 'react'
import { IconoCerrar, IconoCubo, IconoRotulo, IconSchematic } from '../componentes/iconos.tsx'
import { lista, numero, t } from '../idioma/idioma.ts'
import { terminated, voltsLabel, batteryNets } from './lines.ts'
import { citationOf, figuresOf, figuresOfPin, pinDoes, positionsOf, settingsOf, uncited, type Stated } from './facts.ts'
import { Named } from './Named.tsx'
import { alternatesOf, componentName, functionName, pinName, say, voltageName, written } from './names.ts'
import { splitPin } from './read.ts'
import { linkAt, partOf, pinAt, type Indexed } from './related.ts'
import { Said } from './Said.tsx'
import type { Electronics, ElectronicsState } from './store.ts'
import { FUNCTION_COLOURS } from './three/colours.ts'
import type { Figure, Function, Net, Origin, Part, Selection, Text } from './types.ts'

export const Swatch = ({ fn }: { fn: Function }): ReactElement => <span className="electronics-swatch" data-fn={fn} style={{ background: FUNCTION_COLOURS[fn] }} aria-hidden="true" />

/** Where a figure comes from, always beside it. What is assumed stands out. */
export function OriginMark({ origin }: { origin: Origin }): ReactElement {
  return <span className={`insignia ${origin === 'assumed' ? 'insignia--mirar' : 'insignia--contorno'}`} data-origin={origin} title={t(`electronics.origin.${origin}.long`)}>{t(`electronics.origin.${origin}`)}</span>
}

type Cites = Pick<Figure, 'origin' | 'source' | 'at'>
/**
 * The document a figure or a pin comes from, and whose it is: with words, and not only with a colour. `fold`: the document may be put away.
 * What is wrong with the citation never is.
 */
function Cited({ part, of, fold }: { part: Part; of: Cites; fold?: { id: string; open: boolean } }): ReactElement | null {
  const c = citationOf(part, of)
  if (c === null) return of.origin === 'source' ? <span className="electronics-note estado--mirar" data-cited="none">{t('electronics.cite.none')}</span> : null
  return (
    <>
      {c.whose === 'other' && <span className="insignia insignia--mirar" data-not-of-maker>{t('electronics.cite.other')}</span>}
      <span className="electronics-note" data-cited={of.source} id={fold?.id} hidden={fold && !fold.open}><Said text={c.text} /></span>
      {c.missing.length > 0 && <span className="electronics-note estado--mirar" data-citation-lacks={c.missing.join(' ')}>{t('electronics.cite.missing', { what: c.missing.map((k) => t(`electronics.cite.missing.${k}`)).join(', ') })}</span>}
    </>
  )
}

/** The documents of a text, behind a button. `about`: the id of the text, for whoever hears the button and does not see where it is. */
function CitedApart({ part, all, about }: { part: Part; all: readonly Cites[]; about: string }): ReactElement {
  const [open, setOpen] = useState(false)
  const id = useId()
  const folded = all.flatMap((of, i) => (citationOf(part, of) === null ? [] : [`${id}${i}`]))
  return (
    <>
      {folded.length > 0 && <button type="button" className="boton boton--texto boton--peq" aria-expanded={open} aria-controls={folded.join(' ')} aria-describedby={about} onClick={() => setOpen(!open)} data-hace="electronics-cite">{t('electronics.cite.where')}</button>}
      {all.map((of, i) => <Cited key={i} part={part} of={of} fold={{ id: `${id}${i}`, open }} />)}
    </>
  )
}

interface Shared { x: Indexed; store: Electronics }

/** The card of what is chosen: the same whichever view it was chosen in. */
export function Card({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement {
  const { selection: s, view } = state
  const x = state.design!.index
  if (!s) return <section className="seccion electronics-card" aria-label={t('electronics.card')}><p className="parrafo">{t('electronics.card.none')}</p></section>
  const other = view === 'wiring' ? 'schematic' : 'wiring'
  return (
    <section className="seccion electronics-card" aria-label={t('electronics.card')} data-card={`${s.kind}:${s.id}`}>
      <div className="seccion__cabecera">
        <span className="rotulo"><IconoRotulo />{t(`electronics.kind.${s.kind}`)}</span>
        <button type="button" className="boton-icono seccion__accion" aria-label={t('electronics.card.clear')} title={t('electronics.card.clear')} onClick={() => store.select(null)} data-hace="electronics-clear"><IconoCerrar /></button>
      </div>
      {s.kind === 'component' ? <OfComponent key={s.id} x={x} store={store} id={s.id} /> : s.kind === 'pin' ? <OfPin x={x} store={store} id={s.id} /> : s.kind === 'net' ? <OfNet x={x} store={store} id={s.id} /> : <OfWire x={x} store={store} id={s.id} />}
      <button type="button" className="boton boton--contorno boton--peq electronics-card__see" onClick={() => { store.point(s); store.show(other) }} data-hace="electronics-see-in">{view === 'wiring' ? <IconSchematic /> : <IconoCubo />}{t(`electronics.card.${other}`)}</button>
    </section>
  )
}

const Title = ({ children }: { children: ReactNode }): ReactElement => <h2 className="pieza-elegida__titulo">{children}</h2>
const Rows = ({ children }: { children: ReactNode }): ReactElement => <dl className="propiedades">{children}</dl>
/** `under`: what takes many words, such as its citation, goes under the two at the whole width. In the column of the value it took a line for every two of them. */
const Of = ({ name, children, under }: { name: string; children?: ReactNode; under?: ReactNode }): ReactElement => <><dt>{name}</dt>{children && <dd>{children}</dd>}{under && <dd className="electronics-under">{under}</dd>}</>
const Sub = ({ children }: { children: ReactNode }): ReactElement => <h3 className="rotulo-gris">{children}</h3>

/** Something of the design that can be gone to from here. */
function Go({ store, to, fn, children, meta }: { store: Electronics; to: Selection; fn?: Function; children: ReactNode; meta?: ReactNode }): ReactElement {
  return (
    <button type="button" className="fila electronics-go" onClick={() => store.point(to)} data-hace="electronics-go" data-to={`${to.kind}:${to.id}`}>
      <span className="fila__guia">{fn && <Swatch fn={fn} />}</span>
      <span className="fila__texto">{children}</span>
      {meta && <span className="fila__meta">{meta}</span>}
    </button>
  )
}
/** What has to be so for a figure to hold: it is not a detail, and it is not left out. */
const Condition = ({ text }: { text: Text | undefined }): ReactElement | null => (text ? <span className="electronics-note estado--mirar" data-condition><Said text={written(text)} /></span> : null)
/** How it was arrived at. The notes of the library are only in English (contracts/electronics). */
const Note = ({ text }: { text: string | undefined }): ReactElement | null => (text ? <span className="electronics-note" lang="en"><Said text={text} /></span> : null)
/** What goes under a figure: its document, what has to be so for it to hold and, if it says why, why. Null, nothing. */
const underOf = (part: Part, f: Omit<Figure, 'value'>): ReactNode =>
  (citationOf(part, f) === null && f.origin !== 'source' && !f.condition && !f.note ? null : <><Cited part={part} of={f} /><Condition text={f.condition} /><Note text={f.note} /></>)
const FigureRow = ({ part, stated: { name, value, figure } }: { part: Part; stated: Stated }): ReactElement =>
  <Of name={name} under={underOf(part, figure)}>{value !== null && <span className="electronics-figure">{value}</span>} <OriginMark origin={figure.origin} /></Of>

/** What its maker, or whoever wrote the part, warns of: the file has what matters most first. */
const FIRST = 3
function Conditions({ part, all }: { part: Part; all: NonNullable<Part['conditions']> }): ReactElement {
  const [whole, setWhole] = useState(false)
  const id = useId()
  const rest = all.slice(FIRST)
  const doubt = rest.filter((c) => { const cite = citationOf(part, { ...c, origin: 'source' }); return cite === null || cite.whose !== 'maker' || cite.missing.length > 0 }).length
  return (
    <>
      <ul id={id} className="lista-puntos" data-conditions aria-label={t('electronics.card.conditions')}>
        {all.map((c, i) => (
          <li key={i} hidden={i >= FIRST && !whole}>
            <span id={`${id}${i}`}><Said text={written(c.text)} /></span> {c.source === undefined ? <OriginMark origin="assumed" /> : <CitedApart part={part} all={[{ ...c, origin: 'source' }]} about={`${id}${i}`} />}
          </li>
        ))}
      </ul>
      {rest.length > 0 && (
        <button type="button" className="boton boton--contorno boton--peq" aria-expanded={whole} aria-controls={id} onClick={() => setWhole(!whole)} data-hace="electronics-conditions">
          {whole ? t('electronics.card.conditions.less', { n: FIRST }) : doubt > 0 ? t('electronics.card.conditions.doubt', { n: rest.length, doubt }) : t('electronics.card.conditions.more', { n: rest.length })}
        </button>
      )}
    </>
  )
}
/** The voltage of a line is what the design says: nobody has measured it, and it may be wrong. */
function VoltsRow({ x, net }: { x: Indexed; net: Net }): ReactElement {
  return <Of name={t('electronics.card.volts')}>{net.voltage_v === null ? t('electronics.card.notKnown') : <>{voltageName(net.voltage_v, batteryNets(x).has(net.id))}<span className="electronics-note">{t('electronics.card.volts.design')}</span></>}</Of>
}

/** What a short circuit takes its current from: of these, that nobody says whether they cut by themselves is worth saying. */
const GIVES: ReadonlySet<Part['kind']> = new Set(['battery', 'charger'])

function OfComponent({ x, store, id }: Shared & { id: string }): ReactElement {
  const c = x.components.get(id)!
  const p = partOf(x, id)
  const e = p.electrical
  const from = e.can_termination_from
  const nets = x.opened.design.nets.filter((n) => n.pins.some((q) => splitPin(q).component === id))
  const battery = batteryNets(x)
  const on = terminated(x, c)
  const summary = useId()
  return (
    <>
      <Title>{say(c.label)}</Title>
      <p className="parrafo electronics-card__what" id={summary}><Said text={written(p.summary)} /></p>
      {p.summary_from && <p className="parrafo texto-mini"><CitedApart part={p} all={p.summary_from.map((f) => ({ origin: 'source', ...f }))} about={summary} /></p>}
      {uncited(p) && <p className="parrafo texto-mini estado--mirar" data-uncited>{t('electronics.cite.summary')}</p>}
      {p.conditions && <Conditions part={p} all={p.conditions} />}
      <Rows>
        <Of name={t('electronics.card.part')} under={<span className="electronics-note">{t(`electronics.part.${p.kind}`)} · {p.maker}</span>}>{p.name}</Of>
        {settingsOf(p, c).map((s) => <Of key={s.key} name={s.name} under={s.unused && x.opened.check !== null && <span className="electronics-note estado--mirar" data-unused={s.key}>{t('electronics.card.setting.unused')}</span>}>{s.value}</Of>)}
        {(e.can_termination !== null || from || on !== false) && (
          <Of name={t('electronics.card.termination')} under={from ? underOf(p, from) : e.can_termination !== null && <span className="electronics-note estado--mirar" data-cited="none">{t('electronics.cite.none')}</span>}>
            {e.can_termination === null ? !from && t('electronics.card.termination.noPart') : t(e.can_termination === 'none' ? 'electronics.card.termination.none' : e.can_termination === 'fixed' ? 'electronics.card.termination.fixed' : on === null ? 'electronics.card.termination.unsaid' : on ? 'electronics.card.termination.on' : 'electronics.card.termination.off')}
            {from && <> <OriginMark origin={from.origin} /></>}
          </Of>
        )}
        {(e.cuts_itself !== undefined || e.cuts_itself_from || GIVES.has(p.kind)) && (
          <Of name={t('electronics.card.cutsItself')} under={e.cuts_itself_from ? underOf(p, e.cuts_itself_from) : e.cuts_itself !== undefined && <span className="electronics-note estado--mirar" data-cited="none">{t('electronics.cite.none')}</span>}>
            {e.cuts_itself === undefined ? !e.cuts_itself_from && t('electronics.card.termination.noPart') : t(e.cuts_itself ? 'electronics.card.yes' : 'electronics.card.no')}
            {e.cuts_itself_from && <> <OriginMark origin={e.cuts_itself_from.origin} /></>}
          </Of>
        )}
        {figuresOf(p).map((f) => <FigureRow key={f.key} part={p} stated={f} />)}
      </Rows>
      {nets.length > 0 && <><Sub>{t('electronics.card.lines')}</Sub><div className="lista electronics-list">{nets.map((n) => <Go key={n.id} store={store} to={{ kind: 'net', id: n.id }} fn={n.function} meta={voltsLabel(n.voltage_v, battery.has(n.id))}>{n.name}</Go>)}</div></>}
      <Sub>{t('electronics.card.drawn')}</Sub>
      <p className="parrafo texto-mini">
        <Said text={[t('electronics.card.drawn.by', { by: p.drawn.by }), p.drawn.from !== null && t('electronics.card.drawn.from', { from: p.drawn.from }), p.drawn.licence !== null && t('electronics.card.drawn.licence', { licence: p.drawn.licence }), p.drawn.note && written(p.drawn.note)].filter(Boolean).join(' ')} />
      </p>
      {p.sources.length > 0 && <><Sub>{t('electronics.card.sources')}</Sub><ul className="electronics-sources">{p.sources.map((s) => <li key={s.id}><Said text={s.title} /><span className="electronics-note">{[s.revision, t(`electronics.cite.${s.kind ?? 'unsaid'}`), s.url, t('electronics.card.read', { date: s.read })].filter(Boolean).join(' · ')}</span></li>)}</ul></>}
    </>
  )
}

function OfPin({ x, store, id }: Shared & { id: string }): ReactElement {
  const p = pinAt(x, id)!
  const { component, pin } = splitPin(id)
  const nets = x.netsOfPin.get(id) ?? []
  const link = linkAt(x, id)
  const also = alternatesOf(p)
  const part = partOf(x, component)
  const others = p.figures_from?.alternates
  // A figure of a pin that does not come from a source is not left alone: its mark goes beside it, and not only in the row of the pin.
  const doubt = p.origin === 'source' || p.origin === 'measured' ? null : <> <OriginMark origin={p.origin} /></>
  return (
    <>
      <Title>{p.name}</Title>
      <Rows>
        <Of name={t('electronics.kind.pin')}><span className="mono">{pin}</span></Of>
        <Of name={t('electronics.card.function')}><Swatch fn={p.function} /> {functionName(p.function)}</Of>
        <Of name={t('electronics.card.type')}>{pinDoes(p)}</Of>
        {p.role !== null && <Of name={t('electronics.card.role')}><span className="mono">{p.role.toUpperCase()}</span></Of>}
        {figuresOfPin(p).map(({ key, name, value, from }) => (
          <Of key={key} name={name} under={from && underOf(part, from)}>{value}{from ? <> <OriginMark origin={from.origin} /></> : doubt}</Of>
        ))}
        {p.condition && <Of name={t('electronics.card.condition')} under={<Condition text={p.condition} />} />}
        {link && link.pins.length > 1 && <Of name={t('electronics.card.inside')}><span className="mono">{link.id}</span></Of>}
        {positionsOf(part, pin) !== '' && <Of name={t('electronics.card.positions')}>{positionsOf(part, pin)}</Of>}
        <Of name={t('electronics.card.origin')} under={underOf(part, { origin: p.origin, source: p.source, at: p.at })}><OriginMark origin={p.origin} /></Of>
        {also.length > 0 && <Of name={t('electronics.card.alternates')} under={<><span className="electronics-alternates">{also.map((a) => <span key={a.text} className="mono"><Swatch fn={a.fn} /> {a.text}</span>)}</span>{others && <><OriginMark origin={others.origin} /> {underOf(part, others)}</>}</>} />}
        {nets.length === 0 && <Of name={t('electronics.card.onLine.design')}>{t('electronics.card.onNothing')}</Of>}
      </Rows>
      <div className="lista electronics-list">
        {nets.map((n) => <Go key={n.id} store={store} to={{ kind: 'net', id: n.id }} fn={n.function} meta={t('electronics.card.onLine')}>{n.name}</Go>)}
        <Go store={store} to={{ kind: 'component', id: component }} meta={t('electronics.card.board')}>{componentName(x, component)}</Go>
      </div>
    </>
  )
}

function OfNet({ x, store, id }: Shared & { id: string }): ReactElement {
  const n = x.nets.get(id)!
  const wires = x.opened.design.wires.filter((w) => w.net === id)
  return (
    <>
      <Title>{n.name}</Title>
      <Rows>
        <Of name={t('electronics.card.function')}><Swatch fn={n.function} /> {functionName(n.function)}</Of>
        <VoltsRow x={x} net={n} />
      </Rows>
      <Sub>{t('electronics.card.pins')} <span className="rotulo-gris__cuenta">{n.pins.length}</span></Sub>
      <div className="lista electronics-list">{n.pins.map((p) => <Go key={p} store={store} to={{ kind: 'pin', id: p }} fn={pinAt(x, p)?.function}>{pinName(x, p)}</Go>)}</div>
      {wires.length > 0 && <><Sub>{t('electronics.card.wires')} <span className="rotulo-gris__cuenta">{wires.length}</span></Sub><div className="lista electronics-list">{wires.map((w) => <Go key={w.id} store={store} to={{ kind: 'wire', id: w.id }}><Named x={x} of={{ kind: 'wire', id: w.id }} /></Go>)}</div></>}
    </>
  )
}

function OfWire({ x, store, id }: Shared & { id: string }): ReactElement {
  const w = x.wires.get(id)!
  const n = x.nets.get(w.net)!
  const cable = w.cable === null ? null : x.cables.get(w.cable) ?? null
  const worked = x.worked[id]
  const d = numero(w.d_mm)
  return (
    <>
      <Title><Named x={x} of={{ kind: 'wire', id }} boards /></Title>
      <div className="lista electronics-list">
        <Go store={store} to={{ kind: 'pin', id: w.from }} fn={pinAt(x, w.from)?.function} meta={t('electronics.card.from')}>{pinName(x, w.from)}</Go>
        <Go store={store} to={{ kind: 'pin', id: w.to }} fn={pinAt(x, w.to)?.function} meta={t('electronics.card.to')}>{pinName(x, w.to)}</Go>
        <Go store={store} to={{ kind: 'net', id: n.id }} fn={n.function} meta={t('electronics.card.onLine')}>{n.name}</Go>
      </div>
      <Rows>
        <VoltsRow x={x} net={n} />
        <Of name={t('electronics.card.gauge')}>{w.awg === null ? t('electronics.card.gauge.none', { d }) : t('electronics.card.gauge.awg', { awg: w.awg, d })}</Of>
        <Of name={t('electronics.card.cable')}>{cable === null ? t('electronics.card.alone') : cable.twisted ? t('electronics.card.twisted', { name: say(cable.name) }) : say(cable.name)}</Of>
        {worked && <>
          <Of name={t('electronics.card.length')}>{t('electronics.unit.mm', { n: numero(worked.length_mm, 0) })}</Of>
          <Of name={t('electronics.card.radius')}>{worked.min_radius_mm === null ? t('electronics.card.radius.none') : t('electronics.unit.mm', { n: numero(worked.min_radius_mm, 1) })}</Of>
          <Of name={t('electronics.card.resistance')}>{worked.resistance_ohm === null ? t('electronics.card.notKnown') : t('electronics.unit.ohm', { n: numero(worked.resistance_ohm * 1000, 2) })}</Of>
        </>}
      </Rows>
      {worked && <p className="parrafo texto-mini">{lista([t('electronics.card.length'), t('electronics.card.radius'), t('electronics.card.resistance')])}: {t('electronics.card.worked')}.</p>}
    </>
  )
}
