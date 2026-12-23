import type { ReactElement } from 'react'
import { t } from '../../idioma/idioma.ts'
import { phaseName, Progress, Trouble } from '../fields.tsx'
import { inspected, missingFor, outdated, partMoved, pending, say, type Machining, type MachiningState } from '../store.ts'
import { undecided } from '../wizard.ts'
import { toolsInShort } from './Tools.tsx'

/** Before there is a plan: what will be asked for, and the button. */
export function Generate({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const { draft, can } = state
  const data = inspected(state)
  const material = can?.materials.find((m) => m.id === draft.material)
  const size = draft.stock.size_mm
  const unsaid = data ? undecided(data.features.holes, draft.annotations).length : 0
  const rows: [string, string][] = [
    [t('machining.step.part'), data ? say(data.name) : (draft.part?.id ?? '')],
    [t('machining.material'), `${material ? say(material.name) : (draft.material ?? '')} · ${t(`machining.mode.${draft.mode}`)}`],
    [t('machining.stock'), draft.stock.auto || !size ? t('machining.generate.block.auto') : `${size.join(' × ')} mm`],
    [t('machining.step.machine'), draft.machine ? [draft.machine.name, can?.controllers.find((c) => c.id === draft.machine!.controller)?.name ?? draft.machine.controller].filter((x) => x !== '').join(' · ') : ''],
    [t('machining.holding'), t(`machining.holding.${draft.holding}`)],
    [t('machining.change'), t(`machining.change.${draft.tool_change}`)],
    [t('machining.generate.tools', { n: draft.tools.length }), toolsInShort(draft.tools)],
  ]
  return (
    <div className="machining-generate">
      <h2>{t('machining.generate.summary')}</h2>
      <dl className="propiedades">{rows.map(([k, v]) => <div key={k} className="machining-generate__row"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {unsaid > 0 && <p className="machining-text estado--mirar" data-machining-unsaid>{t('machining.generate.holesUnsaid', { n: unsaid })}</p>}
      <Running store={store} state={state} />
      {state.running?.do !== 'plan' && <div><GenerateButton store={store} state={state} /></div>}
    </div>
  )
}

function GenerateButton({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const ready = missingFor('generate', { ...state, plan: null }) === null && state.running === null
  return <button type="button" className="boton" disabled={!ready} onClick={() => void store.generate()} data-hace="machining-generate">{t(state.plan ? 'machining.generate.again' : 'machining.generate')}</button>
}

function Running({ store, state }: { store: Machining; state: MachiningState }): ReactElement | null {
  const { running, failure } = state
  if (running?.do === 'plan') return <Progress title={t('machining.generate.running')} phase={phaseName(running.phase)} done={running.done} total={running.total} onStop={() => void store.stop()} />
  if (failure?.do === 'plan') return <Trouble title={t('machining.generate.failed')} text={failure.text} />
  return null
}

/** Over a plan, in its three steps: if it is no longer of what is put, and how to do it again. */
export function PlanBar({ store, state }: { store: Machining; state: MachiningState }): ReactElement | null {
  const old = outdated(state)
  const mine = pending(state)
  const { setAside } = state
  if (!old && !mine && setAside === null && state.running?.do !== 'plan' && state.failure?.do !== 'plan') return null
  return (
    <div className="machining-bar" data-machining-bar={old ? 'outdated' : mine ? 'pending' : ''}>
      {setAside !== null && <p className="machining-text">{setAside === '' ? t('machining.generate.setAside.unnamed') : t('machining.generate.setAside', { folder: setAside })}</p>}
      <Running store={store} state={state} />
      {(old || mine) && state.running?.do !== 'plan' && (
        <div className="machining-bar__line">
          <span>{partMoved(state) ? t('machining.generate.moved') : old ? t('machining.generate.outdated') : t('machining.generate.pending')}{state.news !== null && state.news.lost > 0 && ` ${t('machining.part.lost', { n: state.news.lost })}`}{old && Object.keys(state.overrides).length > 0 && ` ${t('machining.generate.dropsChanges')}`}</span>
          <GenerateButton store={store} state={state} />
        </div>
      )}
    </div>
  )
}
