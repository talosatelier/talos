import { useLayoutEffect, useMemo, useRef, useState, type ReactElement, type ReactNode } from 'react'
import { IconInfo, IconoAviso, IconoDerecha } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { Card, Swatch } from './Card.tsx'
import { dangersOf } from './facts.ts'
import { batteryNets } from './lines.ts'
import { Named } from './Named.tsx'
import { functionName, say, voltageName, written } from './names.ts'
import { cutAt } from './quoted.ts'
import { partOf } from './related.ts'
import { Said } from './Said.tsx'
import { GHOST, type Electronics, type ElectronicsState, type Section as SectionName } from './store.ts'
import { FUNCTIONS } from './three/colours.ts'
import type { Check, Finding, Level, Selection } from './types.ts'

const LEVELS: Level[] = ['error', 'warning', 'info']
const TONE: Record<Level, string> = { error: 'falla', warning: 'mirar', info: 'contorno' }

/** The column on the right: the card of what is chosen, what is seen, what has been found and what nobody has looked at. */
export function SidePanel({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement {
  const x = state.design!.index
  const { check, design } = x.opened
  const { selection } = state
  const body = useRef<HTMLDivElement>(null)
  // What is chosen says who it is: the column goes to its top and, if the title of the card is still not seen whole, down to it and no more.
  // Not from the findings: one goes through them one by one, and they stay where they are.
  useLayoutEffect(() => {
    if (!selection || document.activeElement?.closest('#electronics-findings')) return
    body.current?.scrollTo(0, 0)
    body.current?.querySelector('[data-card] h2')?.scrollIntoView({ block: 'nearest' })
  }, [selection])
  // What had the keyboard has been put away: it goes to what brings it back.
  useLayoutEffect(() => {
    const away = document.activeElement?.closest('[data-folds][hidden]')
    if (away) document.querySelector<HTMLElement>(`[aria-controls="${away.id}"]`)?.focus({ preventScroll: true })
  }, [state.unfolded])
  // With their keys: from one view to another they change places, and nothing that was open in the card is lost.
  const card = <Card key="card" store={store} state={state} />
  const layers = <Layers key="layers" store={store} state={state} />
  return (
    <aside className="panel panel--derecha electronics-panel" aria-label={t(check === null ? 'electronics.panel.noRules' : 'electronics.panel')}>
      <div ref={body} className="panel__cuerpo seleccionable">
        {state.view === 'wiring' ? [layers, <Look key="look" store={store} state={state} />, card] : [card, layers]}
        {check !== null && <Findings check={check} store={store} state={state} />}
        <Section store={store} state={state} name="boards" title={t('electronics.boards')} count={design.components.length}>
          <div className="lista electronics-list">
            {design.components.map((c) => {
              const chosen = state.selection?.kind === 'component' && state.selection.id === c.id
              return (
                <button key={c.id} type="button" className="fila" aria-current={chosen || undefined} onClick={() => (chosen ? store.select(null) : store.point({ kind: 'component', id: c.id }))} data-hace="electronics-component" data-component={c.id}>
                  <span className="fila__guia" /><span className="fila__texto">{say(c.label)}</span><span className="fila__meta">{t(`electronics.part.${partOf(x, c.id).kind}`)}</span>
                </button>
              )
            })}
          </div>
        </Section>
        <Section store={store} state={state} name="about" title={t('electronics.about')}>
          <p className="parrafo" data-description><Said text={written(design.description)} /></p>
        </Section>
      </div>
    </aside>
  )
}

/** A section of the column behind its title. Put away it stays on the page, hidden: what was opened in it is as it was left. */
function Section({ store, state, name, title, count, mark, action, children }: {
  store: Electronics; state: ElectronicsState; name: SectionName; title: string; count?: number
  /** What is said in the title also with the section put away. */
  mark?: ReactNode
  /** What can be done with it, beside the title and in sight also when it is put away. */
  action?: ReactNode
  children: ReactNode
}): ReactElement {
  const open = state.unfolded.sections.has(name)
  const id = `electronics-${name}`
  return (
    <section className="seccion" id={id} aria-label={title} data-section={name}>
      <div className="seccion__cabecera">
        <h2 className="electronics-title">
          <button type="button" className="rotulo-gris rotulo-gris--boton" id={`${id}-title`} aria-expanded={open} aria-controls={`${id}-body`} onClick={() => store.fold(name)} data-hace="electronics-section">
            <IconoDerecha /><span>{title}{count !== undefined && <> <span className="rotulo-gris__cuenta">{count}</span></>}</span>{mark && <> {mark}</>}
          </button>
        </h2>
        {action}
      </div>
      <div id={`${id}-body`} hidden={!open} data-folds>{children}</div>
    </section>
  )
}

/** What has been found and what nobody has looked at, one beside the other: three sections. */
function Findings({ check, store, state }: { check: Check; store: Electronics; state: ElectronicsState }): ReactElement {
  const harm = dangersOf(check)
  const count = (level: Level) => check.findings.filter((f) => f.level === level).length
  const [errors, warnings] = [count('error'), count('warning')]
  const failed = check.checked.length === 0
  // In words in the title, which is all that is seen of them when they are put away.
  const mark = (failed || errors + warnings > 0) && (
    <>
      {(failed || errors > 0) && <span className="insignia insignia--falla"><IconoAviso />{failed ? t('electronics.findings.failed') : t('electronics.findings.error', { n: errors })}</span>}
      {!failed && warnings > 0 && <> <span className="insignia insignia--mirar"><IconoAviso />{t('electronics.findings.warning', { n: warnings })}</span></>}
    </>
  )
  return (
    <>
      <Section store={store} state={state} name="findings" title={t('electronics.findings')} count={check.findings.length} mark={mark}>
        {/* Whatever they find: nobody has tried these rules on a robot. */}
        <p className="electronics-testing" data-testing-text>{t('electronics.testing.text')}</p>
        {check.findings.length === 0 ? <p className="parrafo">{t(failed ? 'electronics.findings.failed' : 'electronics.findings.none')}</p> : (
          <>
            <h3 className="rotulo-gris" id="electronics-found">{t(failed ? 'electronics.findings.failed' : 'electronics.findings.found')}</h3>
            <ul className="electronics-findings" aria-labelledby="electronics-found">{check.findings.map((f, i) => ({ f, i })).sort((a, b) => LEVELS.indexOf(a.f.level) - LEVELS.indexOf(b.f.level)).map(({ f, i }) => <FindingRow key={`${state.design!.turn}:${i}`} f={f} i={i} store={store} state={state} />)}</ul>
          </>
        )}
      </Section>
      {/* Its own title: it is where somebody may get hurt, and it is not in the findings. */}
      {harm.length > 0 && (
        <Section store={store} state={state} name="dangers" title={t('electronics.notChecked.danger')} count={harm.length}>
          <ul className="lista-puntos electronics-dangers" aria-labelledby="electronics-dangers-title" data-dangers>{harm.map((text, i) => <li key={i}><Long text={written(text)} /></li>)}</ul>
        </Section>
      )}
      {/* Always there, with how many they are: «nothing found» is not «it works». */}
      <Section store={store} state={state} name="never" title={t('electronics.notChecked')} count={check.not_checked.length}>
        <ul className="lista-puntos" data-not-checked>{check.not_checked.map((n, i) => <li key={i}><Long text={written(n)} /></li>)}</ul>
        <p className="parrafo texto-mini">{failed ? t('electronics.notChecked.nothing') : t('electronics.notChecked.checked', { n: check.checked.length })}</p>
      </Section>
    </>
  )
}

const sameAs = (a: Selection, b: Selection | null): boolean => b !== null && a.kind === b.kind && a.id === b.id

/** What takes many words to say is cut in sight, and is all there when it is asked for. */
const LONG = 420
function Long({ text }: { text: string }): ReactElement {
  const [whole, setWhole] = useState(false)
  if (text.length <= LONG + 60) return <Said text={text} />
  return <><Said text={whole ? text : `${text.slice(0, cutAt(text, LONG)).trimEnd()}…`} /> <button type="button" className="boton boton--texto boton--peq" aria-expanded={whole} onClick={() => setWhole(!whole)} data-hace="electronics-whole-text">{t(whole ? 'electronics.findings.less' : 'electronics.findings.whole')}</button></>
}

/** The places a finding names one by one; the rest are lit with the button of all of them. */
const PLACES = 4
/** What is written of a finding in its line: more than fits in any width of the column, where the style cuts it. */
const LINE = 160
/** A rule this page knows nothing about is shown just the same: with its text, and by its level. */
function FindingRow({ f, i, store, state }: { f: Finding; i: number; store: Electronics; state: ElectronicsState }): ReactElement {
  const x = state.design!.index
  const [all, setAll] = useState(false)
  const lit = state.finding === i
  const open = state.unfolded.findings.has(i)
  const [body, text] = [`electronics-finding-${i}`, written(f.text)]
  const places = all || f.at.length <= PLACES + 1 ? f.at : f.at.slice(0, PLACES)
  return (
    <li className="electronics-finding" data-finding={f.code} data-level={f.level} data-lit={lit || undefined}>
      <button type="button" className="linea-sim electronics-finding__line" aria-expanded={open} aria-controls={body} onClick={() => store.foldFinding(i)} data-hace="electronics-finding">
        <span className="linea-sim__guia"><IconoDerecha className="icono--peq" /></span>
        <span className={`insignia insignia--${TONE[f.level]}`}>{f.level === 'info' ? <IconInfo /> : <IconoAviso />}{t(`electronics.findings.level.${f.level}`)}</span>
        {!open && <> <span className="linea-sim__texto"><Said text={text.length > LINE ? text.slice(0, cutAt(text, LINE)) : text} /></span></>}
      </button>
      <div id={body} hidden={!open} data-folds>
        <p className="electronics-finding__text"><Long text={text} /></p>
        {f.at.length > 0 && (
          <div className="electronics-finding__at" role="group" aria-label={t('electronics.findings.see')}>
            {f.at.length > 1 && <button type="button" className="boton boton--contorno boton--peq electronics-finding__all" aria-pressed={lit} onClick={() => store.light(i)} data-hace="electronics-light">{t('electronics.findings.light', { n: f.at.length })}</button>}
            {places.map((s) => <button key={`${s.kind}:${s.id}`} type="button" className="boton boton--contorno boton--peq" aria-pressed={sameAs(s, state.selection)} onClick={() => store.point(s)} data-hace="electronics-point"><Named x={x} of={s} /></button>)}
            {places.length < f.at.length && <button type="button" className="boton boton--texto boton--peq" onClick={() => setAll(true)} data-hace="electronics-all-places">{t('electronics.findings.rest', { n: f.at.length - places.length })}</button>}
          </div>
        )}
      </div>
    </li>
  )
}

function Layers({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement {
  const x = state.design!.index
  const { hidden } = state
  const { functions, voltages, battery } = useMemo(() => {
    const { nets, wires } = x.opened.design
    const count = <T,>(of: (net: string) => T) => { const n = new Map<T, number>(); for (const w of nets) n.set(of(w.id), 0); for (const w of wires) n.set(of(w.net), (n.get(of(w.net)) ?? 0) + 1); return n }
    const fn = count((id) => x.nets.get(id)!.function)
    const v = count((id) => x.nets.get(id)!.voltage_v)
    // «VBAT» only if all that has that voltage comes from a battery.
    const ofBattery = batteryNets(x)
    return { functions: FUNCTIONS.flatMap((f) => (fn.has(f) ? [[f, fn.get(f)!] as const] : [])), voltages: [...v].sort((a, b) => (a[0] ?? 1e9) - (b[0] ?? 1e9)), battery: new Set([...v.keys()].filter((volts) => nets.every((n) => n.voltage_v !== volts || ofBattery.has(n.id)))) }
  }, [x])
  const some = hidden.functions.size + hidden.voltages.size > 0
  const wires = (n: number) => <span className="electronics-layer__n" title={t('electronics.layers.wires', { n })}>{n}</span>
  return (
    <Section store={store} state={state} name="layers" title={t('electronics.layers')} action={some && <button type="button" className="boton boton--texto boton--peq seccion__accion" onClick={() => store.showAll()} data-hace="electronics-show-all">{t('electronics.layers.all')}</button>}>
      <div className="electronics-layers" role="group" aria-label={t('electronics.layers.functions')}>
        {functions.map(([f, n]) => <button key={f} type="button" className="electronics-layer" aria-pressed={!hidden.functions.has(f)} onClick={() => store.toggle({ fn: f })} data-hace="electronics-layer" data-layer={f}><Swatch fn={f} />{functionName(f)}{wires(n)}</button>)}
      </div>
      <div className="electronics-layers electronics-layers--volts" role="group" aria-label={t('electronics.layers.voltages')}>
        {voltages.map(([v, n]) => <button key={String(v)} type="button" className="electronics-layer mono" aria-pressed={!hidden.voltages.has(v)} onClick={() => store.toggle({ volts: v })} data-hace="electronics-volts" data-layer={String(v)}>{voltageName(v, battery.has(v))}{wires(n)}</button>)}
      </div>
    </Section>
  )
}

function Look({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement {
  const slider = (name: string, value: number, min: number, max: number, hace: string, change: (v: number) => void, off = false) => (
    <label className="electronics-slider">
      <span>{name}</span>
      <input type="range" className="deslizador" min={min} max={max} step={0.01} value={value} disabled={off} aria-valuetext={t('electronics.look.percent', { n: Math.round(value * 100) })} onChange={(e) => change(Number(e.target.value))} data-hace={hace} />
      <output>{t('electronics.look.percent', { n: Math.round(value * 100) })}</output>
    </label>
  )
  const check = (name: string, on: boolean, hace: string, change: (v: boolean) => void) => <label className="electronics-check"><input type="checkbox" checked={on} onChange={(e) => change(e.target.checked)} data-hace={hace} />{name}</label>
  return (
    <Section store={store} state={state} name="look" title={t('electronics.look')}>
      <div className="electronics-look">
        {check(t('electronics.look.mechanics'), state.mechanics, 'electronics-mechanics', (mechanics) => store.set({ mechanics }))}
        {slider(t('electronics.look.ghost'), state.ghost, GHOST.min, GHOST.max, 'electronics-ghost', (ghost) => store.set({ ghost }), !state.mechanics)}
        {slider(t('electronics.look.explode'), state.explode, 0, 1, 'electronics-explode', (explode) => store.set({ explode }))}
        {check(t('electronics.look.byFunction'), state.byFunction, 'electronics-by-function', (byFunction) => store.set({ byFunction }))}
        {check(t('electronics.look.flow'), state.flow, 'electronics-flow', (flow) => store.set({ flow }))}
      </div>
    </Section>
  )
}
