import { useLayoutEffect, useMemo, useRef, useState, type ReactElement, type ReactNode } from 'react'
import { useIdioma } from '../idioma/react.ts'
import { t } from '../idioma/idioma.ts'
import { IconoVolver } from '../componentes/iconos.tsx'
import { BusDrawing } from './BusDrawing.tsx'
import { canBuses, unwired } from './lines.ts'
import { componentName, pinName, words } from './names.ts'
import { Pinout, type ChosenChip } from './Pinout.tsx'
import { SchemeDrawing, type Looks } from './SchemeDrawing.tsx'
import { splitPin } from './read.ts'
import { inside, neighbours, overview, type Scheme, type Strand } from './scheme.ts'
import type { Electronics, ElectronicsState, OpenDesign } from './store.ts'

/** The letters are not made smaller than this, nor bigger: what does not fit is scrolled. */
const LEAST = 0.78
const MOST = 1

/** «Schematic & pinout»: how the boards are joined, what is inside the one chosen, and its pins. */
export function SchematicView({ store, state, design }: { store: Electronics; state: ElectronicsState; design: OpenDesign }): ReactElement {
  const lang = useIdioma()
  const x = design.index
  const { focus, selection, related, hidden, zoom } = state
  const box = useRef<HTMLDivElement>(null)
  const pins = useRef<HTMLElement>(null)
  const [room, setRoom] = useState(0)
  const [chip, setChip] = useState<ChosenChip>({ component: '', device: null })
  useLayoutEffect(() => {
    const el = box.current!
    const measure = () => setRoom(el.clientWidth - 32)
    measure()
    const o = new ResizeObserver(measure)
    o.observe(el)
    return () => o.disconnect()
  }, [])
  // Another board: what it says is at the top.
  useLayoutEffect(() => { box.current?.scrollTo(0, 0) }, [focus, design])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const scheme = useMemo(() => (focus === null ? overview(x, words()) : neighbours(x, focus, words())), [x, focus, lang])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const within = useMemo(() => (focus === null ? null : inside(x, focus, words())), [x, focus, lang])
  const buses = useMemo(() => canBuses(x).filter((b) => focus === null || b.along.some((n) => n.component.id === focus)), [x, focus])
  // With the rules, it is they who say it.
  const loose = useMemo(() => (x.opened.check === null ? unwired(x).filter((p) => focus === null || splitPin(p).component === focus) : []), [x, focus])
  const looks = useMemo((): Looks => ({
    selection, related, select: (s) => store.select(s),
    hides: (s) => hidden.functions.has(s.fn) || (s.net !== null && hidden.voltages.has(x.nets.get(s.net)!.voltage_v)),
  }), [store, x, selection, related, hidden])
  // With the board itself chosen, all that is inside is what is chosen.
  const looksInside = useMemo((): Looks => ({
    ...looks, ...(selection?.kind === 'component' && selection.id === focus ? { related: null } : {}),
    open: (device) => { if (focus !== null) { setChip({ component: focus, device }); pins.current?.scrollIntoView({ block: 'start' }) } },
  }), [looks, selection, focus])
  const scaleFor = (width: number): number => Math.min(MOST, Math.max(LEAST, room / Math.max(1, width))) * zoom
  const naming = (s: Strand): string => t('electronics.scheme.line', { name: s.net ?? s.target.id, from: pinName(x, s.pins[0]!), to: pinName(x, s.pins.at(-1)!) })
  const drawing = (s: Scheme, l: Looks, name: string) => <SchemeDrawing scheme={s} looks={l} scale={scaleFor(s.width + 20)} label={t('electronics.scheme.drawing', { name })} naming={naming} />
  const name = focus === null ? null : componentName(x, focus)
  // Wider than its place: how big it would have to be to be seen whole.
  const fits = room / (scheme.width + 20)
  const whole = room > 0 && scaleFor(scheme.width + 20) > fits * 1.02 ? (fits / scaleFor(scheme.width + 20)) * zoom : null
  return (
    <div ref={box} className="schematic" data-schematic={focus ?? ''}>
      <section className="electronics-block" aria-label={t('electronics.scheme.all')}>
        <header className="electronics-block__head">
          {name !== null && <button type="button" className="boton boton--fantasma boton--peq" onClick={() => store.look(null)} data-hace="electronics-all-boards"><IconoVolver className="icono--peq" />{t('electronics.scheme.allBoards')}</button>}
          <h2>{name === null ? t('electronics.scheme.all') : t('electronics.scheme.one', { name })}</h2>
          <Zoom store={store} zoom={zoom} whole={whole} />
        </header>
        {loose.length > 0 && <p className="electronics-block__text" role="status" data-unwired>{t('electronics.scheme.unwired', { names: [...loose.slice(0, 4).map((p) => pinName(x, p)), ...(loose.length > 4 ? [t('electronics.wiring.missing.more', { n: loose.length - 4 })] : [])].join(', ') })}</p>}
        {scheme.blocks.length === 0 ? <Empty>{t('electronics.scheme.empty')}</Empty> : <>{drawing(scheme, looks, name ?? t('electronics.scheme.allBoards'))}{focus !== null && scheme.lines.length === 0 && <Empty>{t('electronics.scheme.none')}</Empty>}</>}
      </section>
      {name !== null && (
        <section className="electronics-block" aria-label={t('electronics.scheme.inside', { name })} data-inside>
          <header className="electronics-block__head"><h2>{t('electronics.scheme.inside', { name })}</h2></header>
          {within ? <><p className="electronics-block__text">{t('electronics.scheme.inside.text')}</p>{drawing(within, looksInside, name)}</> : <Empty>{t('electronics.scheme.inside.none', { name })}</Empty>}
        </section>
      )}
      {buses.map((b, i) => (
        <section key={b.nets.join()} className="electronics-block" data-bus={b.nets[0]} aria-label={buses.length > 1 ? t('electronics.scheme.bus.name', { n: i + 1 }) : t('electronics.scheme.bus')}>
          <header className="electronics-block__head"><h2>{buses.length > 1 ? t('electronics.scheme.bus.name', { n: i + 1 }) : t('electronics.scheme.bus')}</h2></header>
          {!b.chain && <p className="electronics-block__text">{t('electronics.scheme.bus.branches')}</p>}
          <BusDrawing bus={b} looks={looks} scale={scaleFor(140 + b.along.length * 134)} focus={focus} />
        </section>
      ))}
      <section ref={pins} className="electronics-block">
        {focus === null ? <Empty>{t('electronics.pinout.choose')}</Empty> : <Pinout x={x} component={focus} looks={looks} chosen={chip} choose={setChip} room={room} zoom={zoom} />}
      </section>
    </div>
  )
}

const Empty = ({ children }: { children: ReactNode }): ReactElement => <p className="electronics-block__text">{children}</p>

/** `whole`: the zoom it is seen whole with, if it is not. */
function Zoom({ store, zoom, whole }: { store: Electronics; zoom: number; whole: number | null }): ReactElement {
  return (
    <span className="electronics-zoom">
      {whole !== null && <button type="button" className="boton boton--contorno boton--peq" onClick={() => store.set({ zoom: whole })} data-hace="electronics-whole">{t('electronics.scheme.whole')}</button>}
      <button type="button" className="boton-icono" aria-label={t('electronics.scheme.further')} title={t('electronics.scheme.further')} onClick={() => store.set({ zoom: zoom / 1.2 })} data-hace="electronics-further">−</button>
      <button type="button" className="boton boton--fantasma boton--peq" title={t('electronics.scheme.fit')} aria-label={t('electronics.scheme.fit')} onClick={() => store.set({ zoom: 1 })} data-hace="electronics-fit">{t('electronics.look.percent', { n: Math.round(zoom * 100) })}</button>
      <button type="button" className="boton-icono" aria-label={t('electronics.scheme.closer')} title={t('electronics.scheme.closer')} onClick={() => store.set({ zoom: zoom * 1.2 })} data-hace="electronics-closer">+</button>
    </span>
  )
}
