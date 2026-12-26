import type { ReactElement, ReactNode } from 'react'
import { IconoCerrar, IconoCubo, IconoRotulo, IconSchematic } from '../componentes/iconos.tsx'
import { lista, numero, t } from '../idioma/idioma.ts'
import { terminated, voltsLabel, batteryNets } from './lines.ts'
import { citationOf, figuresOf, figuresOfPin, settingsOf, uncited, type Stated } from './facts.ts'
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

/** The document a figure or a pin comes from, and whose it is: with words, and not only with a colour. */
function Cited({ part, of }: { part: Part; of: Pick<Figure, 'origin' | 'source' | 'at'> }): ReactElement | null {
  const c = citationOf(part, of)
  if (c === null) return of.origin === 'source' ? <span className="electronics-note estado--mirar" data-cited="none">{t('electronics.cite.none')}</span> : null
  return (
    <>
      {c.whose === 'other' && <span className="insignia insignia--mirar" data-not-of-maker>{t('electronics.cite.other')}</span>}
      <span className="electronics-note" data-cited={of.source}><Said text={c.text} /></span>
      {c.missing.length > 0 && <span className="electronics-note estado--mirar" data-citation-lacks={c.missing.join(' ')}>{t('electronics.cite.missing', { what: c.missing.map((k) => t(`electronics.cite.missing.${k}`)).join(', ') })}</span>}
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
      {s.kind === 'component' ? <OfComponent x={x} store={store} id={s.id} /> : s.kind === 'pin' ? <OfPin x={x} store={store} id={s.id} /> : s.kind === 'net' ? <OfNet x={x} store={store} id={s.id} /> : <OfWire x={x} store={store} id={s.id} />}
      <button type="button" className="boton boton--contorno boton--peq electronics-card__see" onClick={() => { store.point(s); store.show(other) }} data-hace="electronics-see-in">{view === 'wiring' ? <IconSchematic /> : <IconoCubo />}{t(`electronics.card.${other}`)}</button>
    </section>
  )
}

const Title = ({ children }: { children: ReactNode }): ReactElement => <h2 className="pieza-elegida__titulo">{children}</h2>
const Rows = ({ children }: { children: ReactNode }): ReactElement => <dl className="propiedades">{children}</dl>
const Of = ({ name, children }: { name: string; children: ReactNode }): ReactElement => <><dt>{name}</dt><dd>{children}</dd></>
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
/** Its value, where it comes from and, if it says why, why. */
function FigureRow({ part, stated: { name, value, figure } }: { part: Part; stated: Stated }): ReactElement {
  return (
    <Of name={name}>
      {value !== null && <span className="electronics-figure">{value}</span>} <OriginMark origin={figure.origin} /> <Cited part={part} of={figure} />
      <Condition text={figure.condition} />
      <Note text={figure.note} />
    </Of>
  )
}
/** The voltage of a line is what the design says: nobody has measured it, and it may be wrong. */
function VoltsRow({ x, net }: { x: Indexed; net: Net }): ReactElement {
  return <Of name={t('electronics.card.volts')}>{net.voltage_v === null ? t('electronics.card.notKnown') : <>{voltageName(net.voltage_v, batteryNets(x).has(net.id))}<span className="electronics-note">{t('electronics.card.volts.design')}</span></>}</Of>
}

function OfComponent({ x, store, id }: Shared & { id: string }): ReactElement {
  const c = x.components.get(id)!
  const p = partOf(x, id)
  const e = p.electrical
  const from = e.can_termination_from
  const nets = x.opened.design.nets.filter((n) => n.pins.some((q) => splitPin(q).component === id))
  const battery = batteryNets(x)
  const on = terminated(x, c)
  return (
    <>
      <Title>{say(c.label)}</Title>
      <p className="parrafo electronics-card__what"><Said text={written(p.summary)} /></p>
      {p.summary_from?.map((f, i) => <p key={i} className="parrafo texto-mini"><Cited part={p} of={{ origin: 'source', ...f }} /></p>)}
      {uncited(p) && <p className="parrafo texto-mini estado--mirar" data-uncited>{t('electronics.cite.summary')}</p>}
      {p.conditions && (
        <ul className="lista-puntos" data-conditions aria-label={t('electronics.card.conditions')}>
          {p.conditions.map((c, i) => <li key={i}><Said text={written(c.text)} /> {c.source === undefined ? <OriginMark origin="assumed" /> : <Cited part={p} of={{ ...c, origin: 'source' }} />}</li>)}
        </ul>
      )}
      <Rows>
        <Of name={t('electronics.card.part')}>{p.name}<span className="electronics-note">{t(`electronics.part.${p.kind}`)} · {p.maker}</span></Of>
        {settingsOf(p, c).map((s) => <Of key={s.key} name={s.name}>{s.value}{s.unused && <span className="electronics-note estado--mirar" data-unused={s.key}>{t('electronics.card.setting.unused')}</span>}</Of>)}
        {(e.can_termination !== null || from || on !== false) && (
          <Of name={t('electronics.card.termination')}>
            {e.can_termination === null ? !from && t('electronics.card.termination.noPart') : t(e.can_termination === 'none' ? 'electronics.card.termination.none' : e.can_termination === 'fixed' ? 'electronics.card.termination.fixed' : on === null ? 'electronics.card.termination.unsaid' : on ? 'electronics.card.termination.on' : 'electronics.card.termination.off')}
            {from ? <> <OriginMark origin={from.origin} /> <Cited part={p} of={from} /><Condition text={from.condition} /><Note text={from.note} /></> : e.can_termination !== null && <span className="electronics-note estado--mirar" data-cited="none">{t('electronics.cite.none')}</span>}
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
        <Of name={t('electronics.card.type')}>{t(`electronics.pinType.${p.type}`)}</Of>
        {p.role !== null && <Of name={t('electronics.card.role')}><span className="mono">{p.role.toUpperCase()}</span></Of>}
        {figuresOfPin(p).map(({ key, name, value, from }) => (
          <Of key={key} name={name}>
            {value}{from ? <> <OriginMark origin={from.origin} /> <Cited part={part} of={from} /><Condition text={from.condition} /><Note text={from.note} /></> : doubt}
          </Of>
        ))}
        {p.condition && <Of name={t('electronics.card.condition')}><Condition text={p.condition} /></Of>}
        {link && link.pins.length > 1 && <Of name={t('electronics.card.inside')}><span className="mono">{link.id}</span></Of>}
        <Of name={t('electronics.card.origin')}><OriginMark origin={p.origin} /> <Cited part={part} of={p} /></Of>
        {also.length > 0 && <Of name={t('electronics.card.alternates')}><span className="electronics-alternates">{also.map((a) => <span key={a.text} className="mono"><Swatch fn={a.fn} /> {a.text}</span>)}</span>{others && <> <OriginMark origin={others.origin} /> <Cited part={part} of={others} /><Condition text={others.condition} /></>}</Of>}
        {nets.length === 0 && <Of name={t('electronics.card.onLine')}>{t('electronics.card.onNothing')}</Of>}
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
      {wires.length > 0 && <><Sub>{t('electronics.card.wires')} <span className="rotulo-gris__cuenta">{wires.length}</span></Sub><div className="lista electronics-list">{wires.map((w) => <Go key={w.id} store={store} to={{ kind: 'wire', id: w.id }} meta={`${componentName(x, splitPin(w.from).component)} → ${componentName(x, splitPin(w.to).component)}`}>{w.id}</Go>)}</div></>}
    </>
  )
}

function OfWire({ x, store, id }: Shared & { id: string }): ReactElement {
  const w = x.wires.get(id)!
  const n = x.nets.get(w.net)!
  const cable = w.cable === null ? null : x.cables.get(w.cable) ?? null
  const worked = x.opened.check.wires[id]
  const d = numero(w.d_mm)
  return (
    <>
      <Title>{id}</Title>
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
