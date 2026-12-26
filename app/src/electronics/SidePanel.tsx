import { useLayoutEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import { IconInfo, IconoAviso } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { Card, Swatch } from './Card.tsx'
import { dangersOf } from './facts.ts'
import { batteryNets } from './lines.ts'
import { functionName, say, selectionName, voltageName, written } from './names.ts'
import { cutAt } from './quoted.ts'
import { partOf } from './related.ts'
import { Said } from './Said.tsx'
import { GHOST, type Electronics, type ElectronicsState } from './store.ts'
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
  // What is chosen says who it is at the top. Not from the findings: one goes through them one by one, and they stay where they are.
  useLayoutEffect(() => {
    if (selection && !document.activeElement?.closest('#electronics-findings')) body.current?.scrollTo(0, 0)
  }, [selection])
  return (
    <aside className="panel panel--derecha electronics-panel" aria-label={t(check === null ? 'electronics.panel.noRules' : 'electronics.panel')}>
      <div ref={body} className="panel__cuerpo seleccionable">
        <Card store={store} state={state} />
        <Layers store={store} state={state} />
        {state.view === 'wiring' && <Look store={store} state={state} />}
        {check !== null && <Findings check={check} store={store} state={state} />}
        <section className="seccion" aria-label={t('electronics.boards')}>
          <div className="seccion__cabecera"><h2 className="rotulo-gris">{t('electronics.boards')} <span className="rotulo-gris__cuenta">{design.components.length}</span></h2></div>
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
        </section>
        <section className="seccion" aria-label={t('electronics.about')}>
          <div className="seccion__cabecera"><h2 className="rotulo-gris">{t('electronics.about')}</h2></div>
          <p className="parrafo" data-description><Said text={written(design.description)} /></p>
        </section>
      </div>
    </aside>
  )
}

/** What has been found and what nobody has looked at, one beside the other. */
function Findings({ check, store, state }: { check: Check; store: Electronics; state: ElectronicsState }): ReactElement {
  const harm = dangersOf(check)
  return (
    <section className="seccion" id="electronics-findings" tabIndex={-1} aria-label={t('electronics.findings')}>
      <div className="seccion__cabecera"><h2 className="rotulo-gris">{t('electronics.findings')} <span className="rotulo-gris__cuenta">{check.findings.length}</span></h2></div>
      {/* Whatever they find: nobody has tried these rules on a robot. */}
      <p className="electronics-testing" data-testing-text>{t('electronics.testing.text')}</p>
      {/* Beside what is found, with nothing to unfold: it is where somebody may get hurt, and it is not in the findings. */}
      {harm.length > 0 && (
        <>
          <h3 className="rotulo-gris" id="electronics-dangers" tabIndex={-1}>{t('electronics.notChecked.danger')}</h3>
          <ul className="lista-puntos electronics-dangers" aria-labelledby="electronics-dangers" data-dangers>{harm.map((text, i) => <li key={i}><Long text={written(text)} /></li>)}</ul>
        </>
      )}
      {check.findings.length === 0 ? <p className="parrafo">{t(check.checked.length === 0 ? 'electronics.findings.failed' : 'electronics.findings.none')}</p> : (
        <>
          {/* Its own title: without it, the first one read as one more of those above. */}
          <h3 className="rotulo-gris" id="electronics-found" tabIndex={-1}>{t(check.checked.length === 0 ? 'electronics.findings.failed' : 'electronics.findings.found')}</h3>
          <ul className="electronics-findings" aria-labelledby="electronics-found">{check.findings.map((f, i) => ({ f, i })).sort((a, b) => LEVELS.indexOf(a.f.level) - LEVELS.indexOf(b.f.level)).map(({ f, i }) => <FindingRow key={i} f={f} i={i} store={store} state={state} />)}</ul>
        </>
      )}
      {/* Always in sight: «nothing found» is not «it works». */}
      <h3 className="rotulo-gris">{t('electronics.notChecked')} <span className="rotulo-gris__cuenta">{check.not_checked.length}</span></h3>
      <ul className="lista-puntos" data-not-checked>{check.not_checked.map((n, i) => <li key={i}><Long text={written(n)} /></li>)}</ul>
      <p className="parrafo texto-mini">{check.checked.length === 0 ? t('electronics.notChecked.nothing') : t('electronics.notChecked.checked', { n: check.checked.length })}</p>
    </section>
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
/** A rule this page knows nothing about is shown just the same: with its text, and by its level. */
function FindingRow({ f, i, store, state }: { f: Finding; i: number; store: Electronics; state: ElectronicsState }): ReactElement {
  const x = state.design!.index
  const [all, setAll] = useState(false)
  const lit = state.finding === i
  const places = all || f.at.length <= PLACES + 1 ? f.at : f.at.slice(0, PLACES)
  return (
    <li className="electronics-finding" data-finding={f.code} data-level={f.level} data-lit={lit || undefined}>
      <span className={`insignia insignia--${TONE[f.level]}`}>{f.level === 'info' ? <IconInfo /> : <IconoAviso />}{t(`electronics.findings.level.${f.level}`)}</span>
      <p className="electronics-finding__text"><Long text={written(f.text)} /></p>
      {f.at.length > 0 && (
        <div className="electronics-finding__at" role="group" aria-label={t('electronics.findings.see')}>
          {f.at.length > 1 && <button type="button" className="boton boton--contorno boton--peq electronics-finding__all" aria-pressed={lit} onClick={() => store.light(i)} data-hace="electronics-light">{t('electronics.findings.light', { n: f.at.length })}</button>}
          {places.map((s) => <button key={`${s.kind}:${s.id}`} type="button" className="boton boton--contorno boton--peq" aria-pressed={sameAs(s, state.selection)} onClick={() => store.point(s)} data-hace="electronics-point">{selectionName(x, s)}</button>)}
          {places.length < f.at.length && <button type="button" className="boton boton--texto boton--peq" onClick={() => setAll(true)} data-hace="electronics-all-places">{t('electronics.findings.rest', { n: f.at.length - places.length })}</button>}
        </div>
      )}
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
    <section className="seccion" aria-label={t('electronics.layers')}>
      <div className="seccion__cabecera">
        <h2 className="rotulo-gris">{t('electronics.layers')}</h2>
        {some && <button type="button" className="boton boton--texto boton--peq seccion__accion" onClick={() => store.showAll()} data-hace="electronics-show-all">{t('electronics.layers.all')}</button>}
      </div>
      <div className="electronics-layers" role="group" aria-label={t('electronics.layers.functions')}>
        {functions.map(([f, n]) => <button key={f} type="button" className="electronics-layer" aria-pressed={!hidden.functions.has(f)} onClick={() => store.toggle({ fn: f })} data-hace="electronics-layer" data-layer={f}><Swatch fn={f} />{functionName(f)}{wires(n)}</button>)}
      </div>
      <div className="electronics-layers electronics-layers--volts" role="group" aria-label={t('electronics.layers.voltages')}>
        {voltages.map(([v, n]) => <button key={String(v)} type="button" className="electronics-layer mono" aria-pressed={!hidden.voltages.has(v)} onClick={() => store.toggle({ volts: v })} data-hace="electronics-volts" data-layer={String(v)}>{voltageName(v, battery.has(v))}{wires(n)}</button>)}
      </div>
    </section>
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
    <section className="seccion" aria-label={t('electronics.look')}>
      <div className="seccion__cabecera"><h2 className="rotulo-gris">{t('electronics.look')}</h2></div>
      <div className="electronics-look">
        {check(t('electronics.look.mechanics'), state.mechanics, 'electronics-mechanics', (mechanics) => store.set({ mechanics }))}
        {slider(t('electronics.look.ghost'), state.ghost, GHOST.min, GHOST.max, 'electronics-ghost', (ghost) => store.set({ ghost }), !state.mechanics)}
        {slider(t('electronics.look.explode'), state.explode, 0, 1, 'electronics-explode', (explode) => store.set({ explode }))}
        {check(t('electronics.look.byFunction'), state.byFunction, 'electronics-by-function', (byFunction) => store.set({ byFunction }))}
        {check(t('electronics.look.flow'), state.flow, 'electronics-flow', (flow) => store.set({ flow }))}
      </div>
    </section>
  )
}
