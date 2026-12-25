import { useEffect, useLayoutEffect, useMemo, useRef, useSyncExternalStore, type ReactElement } from 'react'
import { Luego } from '../componentes/Apagado.tsx'
import { Ficha, IconElectronics, IconoCodigo, IconoCubo, IconoRotulo, IconoVolver, IconSchematic, IconThermal } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import type { DesignRef } from './bridge.ts'
import { assumedIn, assumedText, say } from './names.ts'
import { SchematicView } from './SchematicView.tsx'
import { SidePanel } from './SidePanel.tsx'
import { Start } from './Start.tsx'
import { changed, sameDesign, VIEWS, type Electronics, type ElectronicsState, type OpenDesign } from './store.ts'
import type { Body } from './three/viewer.ts'
import { WiringView } from './WiringView.tsx'

const nothing = () => () => undefined
export const useElectronics = (store: Electronics | null): ElectronicsState | null => useSyncExternalStore(store?.subscribe ?? nothing, () => store?.state ?? null)

/** The assembly the app has open, with its meshes: what is seen through, if the design is of it. */
export interface OpenAssembly { id: string; bodies: Body[] }

const ICONS = { wiring: IconoCubo, schematic: IconSchematic, thermal: IconThermal, firmware: IconoCodigo } as const
const PHASES = ['reading', 'mechanics', 'checking', 'saving'] as const
const phaseName = (phase: string): string => t(`electronics.phase.${PHASES.find((p) => p === phase) ?? 'start'}`)

/** «Electronics», in the place of the viewer and the tests. What is open and chosen lives in the store: leaving and coming back loses nothing. */
export function ElectronicsPage({ store, state, assembly }: { store: Electronics; state: ElectronicsState; assembly: OpenAssembly | null }): ReactElement {
  const { view, design, choosing, cannot } = state
  const all = useRef<HTMLElement>(null)
  const body = useRef<HTMLDivElement>(null)
  // On leaving, the keyboard goes back to where it came in (with the left column hidden, to what brings it back), unless whoever leaves
  // puts it somewhere else.
  useLayoutEffect(() => {
    const main = all.current
    return () => { if (main?.contains(document.activeElement)) (document.querySelector<HTMLElement>('[data-hace="electronics"]') ?? document.querySelector<HTMLElement>('[data-alternar="izquierda"]'))?.focus() }
  }, [])
  const showsStart = design === null || choosing
  useEffect(() => { body.current?.focus({ preventScroll: true }) }, [showsStart])
  // What had the keyboard may go (the card of what is no longer chosen): it stays on the page.
  const last = useRef<Element | null>(null)
  useLayoutEffect(() => {
    if (last.current?.isConnected === false && document.activeElement === document.body) body.current?.focus({ preventScroll: true })
  })
  const opened = design?.index.opened ?? null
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
      {cannot !== null && <Bar alert text={t('electronics.cannot', { why: cannot })} button={t('electronics.askAgain')} hace="electronics-ask-again" onClick={() => void store.ask()} />}
      <Running store={store} state={state} />
      {design && !showsStart && <><Changed store={store} state={state} design={design} /><OnPaper state={state} design={design} /></>}
      <div ref={body} className="electronics__body" tabIndex={-1} role="group" aria-label={showsStart ? t('electronics.start.title') : t(`electronics.view.${view}`)}>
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

function Bar({ text, button, hace, onClick, alert = false }: { text: string; button?: string; hace?: string; onClick?: () => void; alert?: boolean }): ReactElement {
  return (
    <div className="electronics-bar" role={alert ? 'alert' : 'status'}>
      <span>{text}</span>
      {button && <button type="button" className="boton boton--contorno boton--peq" onClick={onClick} data-hace={hace}>{button}</button>}
    </div>
  )
}

function Running({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement | null {
  const nameOf = (d: DesignRef): string => {
    const known = d.source === 'example' ? state.can?.examples.find((e) => e.id === d.id)?.name : state.list?.designs.find((e) => e.id === d.id)?.name
    return known ? say(known) : d.id
  }
  if (state.running) return <Bar text={t('electronics.opening', { name: nameOf(state.running.design), phase: phaseName(state.running.phase) })} button={t('electronics.stop')} hace="electronics-stop" onClick={() => void store.stop()} />
  if (state.failure) return <Bar alert text={t('electronics.failed', { name: nameOf(state.failure.design), why: state.failure.text })} />
  return null
}

/** The file it was opened from is another one now. */
function Changed({ store, state, design }: { store: Electronics; state: ElectronicsState; design: OpenDesign }): ReactElement | null {
  if (changed(state) !== true || state.running) return null
  if (!state.list?.designs.some((d) => sameDesign({ source: 'project', id: d.id }, design.ref))) return <Bar text={t('electronics.gone')} />
  return <Bar text={t('electronics.changed')} button={t('electronics.reopen')} hace="electronics-reopen" onClick={() => void store.openDesign(design.ref)} />
}

/** Always in sight, whatever is chosen: nobody has built it, what is assumed in it, and how much nobody has looked at. */
function OnPaper({ state, design }: { state: ElectronicsState; design: OpenDesign }): ReactElement {
  const { opened } = design.index
  const { built, components } = opened.design
  const assumed = useMemo(() => assumedIn(components, opened.parts), [components, opened])
  const { findings, not_checked: unchecked } = opened.check
  const count = (level: string) => findings.filter((f) => f.level === level).length
  const counts = [
    ...(count('error') > 0 ? [t('electronics.findings.error', { n: count('error') })] : []), ...(count('warning') > 0 ? [t('electronics.findings.warning', { n: count('warning') })] : []),
    t('electronics.notChecked.count', { n: count('info') + unchecked.length }),
  ].join(' · ')
  const go = () => {
    const el = document.getElementById('electronics-findings')
    el?.scrollIntoView({ block: 'start' })
    el?.focus({ preventScroll: true })
  }
  return (
    <div className="electronics-paper" data-built={built} data-view={state.view}>
      <p>
        {built ? t('electronics.built') : <><b className="insignia insignia--mirar">{t('electronics.unbuilt')}</b> {t('electronics.unbuilt.text')}</>}
        {assumed.length > 0 && <> <span data-assumed>{t('electronics.assumed', { what: assumed.map(assumedText).join(' · ') })}</span></>}
      </p>
      <button type="button" className={`boton boton--contorno boton--peq${count('error') > 0 ? ' estado--falla' : ''}`} onClick={go} data-hace="electronics-to-findings">{counts}</button>
    </div>
  )
}
