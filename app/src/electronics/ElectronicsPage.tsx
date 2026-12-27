import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactElement } from 'react'
import { flushSync } from 'react-dom'
import { Luego } from '../componentes/Apagado.tsx'
import { Ficha, IconElectronics, IconoCerrar, IconoCodigo, IconoCubo, IconoAviso, IconoRotulo, IconoVolver, IconSchematic, IconThermal } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { assumedIn, assumedTexts, dangersOf } from './facts.ts'
import { mechanicsNote, type OpenAssembly } from './mechanics.ts'
import { say } from './names.ts'
import { IN_SIGHT, noticesOf } from './notices.ts'
import { takesFocus } from './roving.ts'
import { Said } from './Said.tsx'
import { SchematicView } from './SchematicView.tsx'
import { SidePanel } from './SidePanel.tsx'
import { Start } from './Start.tsx'
import { VIEWS, type Electronics, type ElectronicsState, type OpenDesign, type Section } from './store.ts'
import type { Check, Level } from './types.ts'
import { WiringView } from './WiringView.tsx'

const nothing = () => () => undefined
export const useElectronics = (store: Electronics | null): ElectronicsState | null => useSyncExternalStore(store?.subscribe ?? nothing, () => store?.state ?? null)

const ICONS = { wiring: IconoCubo, schematic: IconSchematic, thermal: IconThermal, firmware: IconoCodigo } as const

/** «Electronics», in the place of the viewer and the tests. What is open and chosen lives in the store: leaving and coming back loses nothing. */
export function ElectronicsPage({ store, state, assembly, loading }: {
  store: Electronics; state: ElectronicsState
  /** The assembly the app has open: what is seen through, if the design is of it. */
  assembly: OpenAssembly | null
  /** It is still being read. */
  loading: boolean
}): ReactElement {
  const { view, design, choosing } = state
  const all = useRef<HTMLElement>(null)
  const body = useRef<HTMLDivElement>(null)
  // On leaving, the keyboard goes back to where it came in (with the left column hidden, to what brings it back), unless whoever leaves
  // puts it somewhere else.
  useLayoutEffect(() => {
    const main = all.current
    return () => { if (main?.contains(document.activeElement)) (document.querySelector<HTMLElement>('[data-hace="electronics"]') ?? document.querySelector<HTMLElement>('[data-alternar="izquierda"]'))?.focus() }
  }, [])
  const showsStart = design === null || choosing
  const came = useRef(true)
  useEffect(() => {
    // A design takes a while to open: whoever has gone to write to the agent meanwhile goes on there.
    if (takesFocus<Element>({ first: came.current, active: document.activeElement, page: all.current!, nowhere: document.body })) body.current?.focus({ preventScroll: true })
    came.current = false
  }, [showsStart])
  // What had the keyboard may go (the card of what is no longer chosen): it stays on the page.
  const last = useRef<Element | null>(null)
  useLayoutEffect(() => {
    if (last.current?.isConnected === false && document.activeElement === document.body) body.current?.focus({ preventScroll: true })
  })
  const opened = design?.index.opened ?? null
  const note = opened === null ? null : mechanicsNote(opened.design.assembly, assembly, loading)
  const bodies = opened !== null && opened.design.assembly !== null && assembly?.id === opened.design.assembly ? assembly.bodies : null
  return (
    <main ref={all} className="centro electronics" aria-label={t('electronics.title')} data-electronics={showsStart ? 'start' : view} onFocus={(e) => { last.current = e.target }}>
      <header className="visor__cabecera electronics__head" data-sec="encargo">
        <button type="button" className="boton boton--fantasma boton--peq" onClick={() => store.leave()} data-hace="electronics-leave"><IconoVolver className="icono--peq" />{t('electronics.back')}</button>
        <span className="rotulo"><IconoRotulo /><Ficha Icono={IconElectronics} />{t('electronics.title')}</span>
        {design && !showsStart && (
          <>
            <span className="electronics__name recortar" title={say(design.index.opened.design.name)}>{say(design.index.opened.design.name)}</span>
            {design.ref.source === 'example' && <span className="insignia insignia--ejemplo">{t('electronics.example')}</span>}
            <button type="button" className="boton boton--fantasma boton--peq" onClick={() => store.choose(true)} data-hace="electronics-other">{t('electronics.other')}</button>
          </>
        )}
        {!showsStart && (
          <span className="pestanas" role="tablist" aria-label={t('electronics.views')}>
            {VIEWS.map((v) => {
              const Icon = ICONS[v]
              if (v === 'thermal' || v === 'firmware') {
                return (
                  <Luego key={v} hara={`electronics.later.${v}`} lado="izquierda">
                    {(id) => <button type="button" role="tab" className="pestana" aria-selected="false" disabled aria-disabled="true" aria-describedby={id} data-view={v}><Icon />{t(`electronics.view.${v}`)}</button>}
                  </Luego>
                )
              }
              return <button key={v} type="button" role="tab" className="pestana" aria-selected={v === view} onClick={() => store.show(v)} data-hace="electronics-view" data-view={v}><Icon />{t(`electronics.view.${v}`)}</button>
            })}
          </span>
        )}
      </header>
      <Bars store={store} state={state} note={view === 'wiring' ? note : null} />
      {design && !showsStart && <OnPaper store={store} state={state} design={design} />}
      <div ref={body} className="electronics__body" tabIndex={-1} role="group" aria-describedby={opened?.check === null && !showsStart ? 'electronics-nobody' : undefined} aria-label={showsStart ? t(state.rules ? 'electronics.start.title' : 'electronics.start.title.noRules') : t(`electronics.view.${view}`)}>
        {showsStart || design === null ? <Start store={store} state={state} /> : (
          <>
            <div className="electronics__stage">
              <WiringView store={store} state={state} design={design} bodies={bodies} shown={view === 'wiring'} />
              {view === 'schematic' && <SchematicView store={store} state={state} design={design} />}
            </div>
            <SidePanel store={store} state={state} />
          </>
        )}
      </div>
    </main>
  )
}

/** What is to be known now, one line each. The first ones are in sight and the rest are asked for: in a low window they left no room for the drawing. */
function Bars({ store, state, note }: { store: Electronics; state: ElectronicsState; note: string | null }): ReactElement | null {
  const [whole, setWhole] = useState(false)
  const all = noticesOf(state, note)
  const rest = all.length - IN_SIGHT
  const acts = {
    stop: () => void store.stop(), again: () => void store.lookAgain(), reopen: () => { if (state.design) void store.openDesign(state.design.ref) },
  }
  const HACE = { stop: 'electronics-stop', again: 'electronics-ask-again', reopen: 'electronics-reopen' } as const
  const NAMES = { stop: 'electronics.stop', again: 'electronics.askAgain', reopen: 'electronics.reopen' } as const
  return (
    <>
      {(whole ? all : all.slice(0, IN_SIGHT)).map(({ mark, text, alert, act, close }) => (
        <div key={mark} className="electronics-bar" role={alert ? 'alert' : 'status'} data-bar={mark}>
          <span><Said text={text} /></span>
          {act && <button type="button" className="boton boton--contorno boton--peq" onClick={acts[act]} data-hace={HACE[act]}>{t(NAMES[act])}</button>}
          {close && <button type="button" className="boton-icono" title={t('electronics.dismiss')} aria-label={t('electronics.dismiss')} onClick={() => store.dismiss(close)} data-hace="electronics-dismiss"><IconoCerrar /></button>}
        </div>
      ))}
      {rest > 0 && <div className="electronics-more"><button type="button" className="boton boton--fantasma boton--peq" aria-expanded={whole} onClick={() => setWhole(!whole)} data-hace="electronics-notices">{whole ? t('electronics.notices.less') : t('electronics.notices.more', { n: rest })}</button></div>}
    </>
  )
}

/**
 * Always in sight, whatever is chosen: nobody has built it, in how much of it something is assumed, and what has been found in it; without
 * the rules (rules.ts), first of all, that nobody has checked it.
 */
function OnPaper({ store, state, design }: { store: Electronics; state: ElectronicsState; design: OpenDesign }): ReactElement {
  const { opened } = design.index
  const { built, components } = opened.design
  const assumed = useMemo(() => assumedIn(components, opened.parts), [components, opened])
  const [which, setWhich] = useState(false)
  const id = useId()
  return (
    <div className="electronics-paper" data-built={built} data-view={state.view}>
      {opened.check === null && <p className="electronics-paper__first electronics-paper__nobody" id="electronics-nobody" data-nobody><b className="insignia insignia--falla"><IconoAviso />{t('electronics.nobody')}</b> {t('electronics.nobody.text')}</p>}
      {opened.check !== null && <Testing check={opened.check} store={store} />}
      <p>
        {built ? t('electronics.built') : <><b className="insignia insignia--mirar">{t('electronics.unbuilt')}</b> {t('electronics.unbuilt.text')}</>}
        {assumed.length > 0 && <> <span id={`${id}n`}>{t('electronics.assumed.count', { n: assumed.length })}</span> <button type="button" className="boton boton--texto boton--peq" aria-expanded={which} aria-controls={id} aria-describedby={`${id}n`} onClick={() => setWhich(!which)} data-hace="electronics-assumed">{which ? t('electronics.assumed.hide') : t('electronics.assumed.which', { n: assumed.length })}</button></>}
      </p>
      {opened.check !== null && <Found check={opened.check} store={store} />}
      {assumed.length > 0 && <ul id={id} hidden={!which} aria-label={t('electronics.assumed')} data-assumed>{assumedTexts(assumed).map((what) => <li key={what}>{what}</li>)}</ul>}
    </div>
  )
}

/** To a section of the column: open, with its title at the top and the keyboard on it. */
function lead(store: Electronics, section: Section): void {
  // Painted before going there: put away, there is nothing under its title to go down by.
  flushSync(() => store.unfold(section))
  const title = document.getElementById(`electronics-${section}-title`)
  title?.scrollIntoView({ block: 'start' })
  title?.focus({ preventScroll: true })
}

/**
 * First of all, as without the rules: that they are in testing, and how many things that may hurt somebody nobody looks at. The list is in
 * the column, and in a low window it was under its edge, with nothing in sight that said that it was there.
 */
function Testing({ check, store }: { check: Check; store: Electronics }): ReactElement {
  const n = dangersOf(check).length
  const id = useId()
  return (
    <p className="electronics-paper__first" data-testing>
      <b className="insignia insignia--mirar"><IconoAviso />{t('electronics.testing')}</b> {n === 0 ? t('electronics.testing.short') : (
        <><span id={id}>{t('electronics.dangers', { n })}</span> <button type="button" className="boton boton--contorno boton--peq" aria-controls="electronics-dangers" aria-describedby={id} onClick={() => lead(store, 'dangers')} data-hace="electronics-to-dangers">{t('electronics.dangers.see', { n })}</button></>
      )}
    </p>
  )
}

/** How much has been found, what has not been checked, and what the app does not look at. The last is the same of every design: in one figure with the other, the two said nothing. */
function Found({ check: { findings, not_checked: never, checked }, store }: { check: Check; store: Electronics }): ReactElement {
  const count = (level: Level) => findings.filter((f) => f.level === level).length
  const [errors, warnings, unchecked] = [count('error'), count('warning'), count('info')]
  const failed = checked.length === 0 // the rules fell: one error, or none, would be read as all that is wrong
  const counts = failed ? t('electronics.findings.failed') : [
    // With nothing found it is not left blank, nor does it say that all is right.
    findings.length === 0 && t('electronics.findings.nothing'), errors > 0 && t('electronics.findings.error', { n: errors }), warnings > 0 && t('electronics.findings.warning', { n: warnings }),
    unchecked > 0 && t('electronics.notChecked.count', { n: unchecked }), never.length > 0 && t(unchecked > 0 ? 'electronics.notChecked.never' : 'electronics.notChecked.never.alone', { n: never.length }),
  ].filter(Boolean).join(' · ')
  return (
    <button type="button" className={`boton boton--contorno boton--peq${failed || errors > 0 ? ' estado--falla' : ''}`} aria-controls="electronics-findings" onClick={() => lead(store, 'findings')} data-hace="electronics-to-findings">{counts}</button>
  )
}
