import { useEffect, useLayoutEffect, useRef, useSyncExternalStore, type ReactElement } from 'react'
import { Apagado } from '../componentes/Apagado.tsx'
import { Ficha, IconMachining, IconoRotulo, IconoVolver } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { phaseName } from './fields.tsx'
import { PlanView } from './PlanView.tsx'
import { Generate, PlanBar, ReadyBar } from './steps/Generate.tsx'
import { Borrowed, Machine } from './steps/Machine.tsx'
import { Part, type OpenAssembly } from './steps/Part.tsx'
import { Stock } from './steps/Stock.tsx'
import { Tools } from './steps/Tools.tsx'
import { inspected, missingFor, outdated, pending, say, STEPS, type Machining, type MachiningState, type Step } from './store.ts'

const nothing = () => () => undefined
export const useMachining = (store: Machining | null): MachiningState | null => useSyncExternalStore(store?.subscribe ?? nothing, () => store?.state ?? null)

/** Why a step cannot be entered, as «Ahora no se puede: …» needs it. */
function whyNot(step: Step, state: MachiningState): string | null {
  const missing = missingFor(step, state)
  if (missing === null) return null
  const chosen = missing === 'part' && state.draft.part !== null
  return t('sim.ahoraNo', { motivo: chosen && state.running?.do === 'inspect' ? t('machining.needs.looking') : chosen && state.running?.do === 'plan' ? t('machining.needs.waiting') : t(`machining.needs.${missing as 'part' | 'stock' | 'machine' | 'tools' | 'generate'}`) })
}

/** «Machining»: the wizard, in the place of the viewer and the tests. What is put lives in the store: leaving and coming back loses nothing. */
export function MachiningPage({ store, state, assembly }: { store: Machining; state: MachiningState; assembly: OpenAssembly | null }): ReactElement {
  const { step, plan, running, cannot } = state
  const body = useRef<HTMLDivElement>(null)
  const all = useRef<HTMLElement>(null)
  // On leaving, the keyboard goes back to where it came in (with the left column hidden, to what brings it back), unless whoever leaves
  // puts it somewhere else.
  useLayoutEffect(() => {
    const main = all.current
    return () => { if (main?.contains(document.activeElement)) (document.querySelector<HTMLElement>('[data-hace="machining"]') ?? document.querySelector<HTMLElement>('[data-alternar="izquierda"]'))?.focus() }
  }, [])
  // On entering and at each step, the keyboard and the reader start at the beginning of it.
  useEffect(() => {
    body.current?.focus({ preventScroll: true })
    body.current?.scrollTo(0, 0)
  }, [step])
  // What had the keyboard may go (the button that generates, the bar of the changes): it stays in the step, it is not sent to the top of the window.
  const last = useRef<Element | null>(null)
  useLayoutEffect(() => {
    if (last.current?.isConnected === false && document.activeElement === document.body) body.current?.focus({ preventScroll: true })
  })
  const showsPlan = plan !== null && (step === 'generate' || step === 'simulate' || step === 'export')
  const data = inspected(state)
  const name = showsPlan ? say(plan.part.name) : data ? say(data.name) : (state.draft.part?.id ?? null)
  const i = STEPS.indexOf(step)
  const before = STEPS[i - 1]
  const after = STEPS[i + 1]
  const no = after ? whyNot(after, state) : null
  return (
    <main ref={all} className="centro machining" aria-label={t('machining.title')} data-machining={step} onFocus={(e) => { last.current = e.target }}>
      <header className="machining__head" data-sec="encargo">
        <button type="button" className="boton boton--fantasma boton--peq" onClick={() => store.leave()} data-hace="machining-leave"><IconoVolver className="icono--peq" />{t('machining.back')}</button>
        <span className="rotulo"><IconoRotulo /><Ficha Icono={IconMachining} />{t('machining.title')}</span>
        {name !== null && <span className="machining__name recortar" title={name}>{name}</span>}
        {running?.do === 'plan' && step !== 'generate' && !showsPlan && (
          <span className="machining__background" role="status">
            {t('machining.inBackground', { phase: phaseName(running.phase) })}{' '}
            <button type="button" className="boton boton--texto" onClick={() => store.go('generate')} data-hace="machining-see-running">{t('machining.seeIt')}</button>
          </span>
        )}
      </header>
      <Steps store={store} state={state} />
      {cannot !== null && (
        <div className="machining-bar" role="alert" data-machining-cannot>
          <div className="machining-bar__line"><span>{t('machining.cannot', { why: cannot })}</span><button type="button" className="boton boton--contorno" onClick={() => void store.ask()} data-hace="machining-ask-again">{t('machining.askAgain')}</button></div>
        </div>
      )}
      <ReadyBar store={store} state={state} />
      {showsPlan && <PlanBar store={store} state={state} />}
      <div ref={body} className={`machining__body${showsPlan ? ' machining__body--plan' : ''}`} tabIndex={-1} role="group" aria-label={t(`machining.step.${step}`)}>
        {step === 'part' && <Part store={store} state={state} assembly={assembly} />}
        {step === 'stock' && <Stock store={store} state={state} />}
        {(step === 'machine' || step === 'tools') && <Borrowed store={store} state={state} />}
        {step === 'machine' && <Machine store={store} state={state} />}
        {step === 'tools' && <Tools store={store} state={state} />}
        {step === 'generate' && plan === null && <Generate store={store} state={state} />}
        {/* The same place in the three steps: its viewer is not made again. */}
        {showsPlan && <PlanView store={store} state={state} plan={plan} step={step} />}
      </div>
      <footer className="machining__foot">
        {before && <button type="button" className="boton boton--contorno" onClick={() => store.go(before)} data-hace="machining-previous">{t('machining.previous')}</button>}
        {after && (
          <span className="machining__next">
            {no === null ? <button type="button" className={`boton${step === 'generate' && plan === null ? ' boton--contorno' : ''}`} onClick={() => store.go(after)} data-hace="machining-next">{t('machining.next', { step: t(`machining.step.${after}`) })}</button> : (
              <Apagado texto={no} lado="arriba-izquierda">
                {(id) => <button type="button" className="boton" disabled aria-disabled="true" aria-describedby={id}>{t('machining.next', { step: t(`machining.step.${after}`) })}</button>}
              </Apagado>
            )}
          </span>
        )}
      </footer>
    </main>
  )
}

function Steps({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const at = STEPS.indexOf(state.step)
  /** What it asks for is there: up to «Holding and tools», as soon as the next one can be entered. */
  const done = (s: Step, i: number): boolean => (i < 4 ? missingFor(STEPS[i + 1]!, { ...state, plan: null }) === null && (i < at || state.plan !== null)
    : (s === 'generate' || (s === 'simulate' && i !== at && state.looked === state.fingerprint)) && state.plan !== null && !outdated(state) && !pending(state))
  return (
    <nav className="machining-steps" aria-label={t('machining.steps')}>
      <ol>
        {STEPS.map((s, i) => {
          const no = whyNot(s, state)
          const ready = done(s, i)
          const inside = (
            <>
              <span className="machining-steps__n" aria-hidden="true">{ready ? '✓' : i + 1}</span>
              <span className="machining-steps__name">{t(`machining.step.${s}`)}</span>
              {ready && <span className="machining-reader-only">({t('machining.step.done')})</span>}
            </>
          )
          return (
            <li key={s} data-step={s} data-done={ready || undefined}>
              {no === null || s === state.step
                ? <button type="button" className="machining-steps__step" aria-current={s === state.step ? 'step' : undefined} onClick={() => store.go(s)} data-hace="machining-step">{inside}</button>
                : <Apagado texto={no} lado={i > 3 ? 'izquierda' : 'abajo'}>{(id) => <button type="button" className="machining-steps__step" disabled aria-disabled="true" aria-describedby={id}>{inside}</button>}</Apagado>}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
