import type { ReactElement } from 'react'
import { miles, numero, t } from '../idioma/idioma.ts'
import { LevelMark } from './OperationDetail.tsx'
import { checksInOrder, dryRunLift } from './plan-rules.ts'
import { say, type MachiningState } from './store.ts'
import type { Check, Operation, Plan } from './types.ts'

/** What the simulation found, and what else can be done before cutting. Never in green: it does not prove what the machine will do. */
export function SimulateStep({ state, plan, op, fault, goTo }: {
  state: MachiningState; plan: Plan; op: Operation | null; fault: Check | null; goTo: (c: Check) => void
}): ReactElement {
  const { simulation, second_opinion: second } = plan
  const checks = checksInOrder(plan)
  const errors = checks.filter((c) => c.level === 'error').length
  const clean = simulation.ok && errors === 0
  // With nothing cut there is nothing it could have found: it is not told as if it had looked.
  const empty = clean && plan.operations.length === 0
  const setup = plan.setups.find((s) => s.id === op?.setup) ?? plan.setups[0]
  const camotics = state.can?.programs.camotics ?? null
  if (empty) {
    return (
      <aside className="plan-side" aria-label={t('machining.plan.sim.title')} data-plan-simulation="empty">
        <div className="plan-side__body"><h3 className="pieza-elegida__titulo">{t('machining.plan.sim.empty')}</h3></div>
      </aside>
    )
  }
  return (
    <aside className="plan-side" aria-label={t('machining.plan.sim.title')} data-plan-simulation={clean ? 'clean' : 'faults'}>
      <div className="plan-side__body">
        <h3 className="pieza-elegida__titulo">{clean ? t('machining.plan.sim.clean') : t('machining.plan.sim.faults', { n: Math.max(1, errors) })}</h3>
        <p className="plan-text texto-3">{t(clean ? 'machining.plan.sim.clean.text' : 'machining.plan.sim.faults.text')}</p>

        {checks.length > 0 && (
          <section className="plan-point">
            <h4 className="rotulo-gris">{t('machining.plan.sim.found')}<span className="rotulo-gris__cuenta">{checks.length}</span></h4>
            {checks.map((c, i) => {
              const o = plan.operations.find((x) => x.id === c.op)
              const s = plan.setups.find((x) => x.id === (c.setup ?? o?.setup))
              const where = o ? t('machining.plan.sim.inOp', { n: o.n, title: say(o.title) }) : s ? t('machining.plan.setup', { n: s.n }) : null
              const inside = (
                <>
                  <LevelMark level={c.level} />
                  <span className="hallazgo__texto">
                    {say(c.text)}
                    {where !== null && <span className="plan-check__where">{where}{c.at && ` · X${numero(c.at[0], 1)} Y${numero(c.at[1], 1)} Z${numero(c.at[2], 1)}`}</span>}
                  </span>
                </>
              )
              return where === null ? <div key={i} className="hallazgo" data-plan-check={c.code} data-level={c.level}>{inside}</div> : (
                <button key={i} type="button" className={`hallazgo plan-check${fault === c ? ' es-elegida' : ''}`} aria-pressed={fault === c} onClick={() => goTo(c)} data-plan-check={c.code} data-level={c.level} data-hace="ir-al-fallo">
                  {inside}<span className="hallazgo__ir">{t('machining.plan.sim.see')}</span>
                </button>
              )
            })}
          </section>
        )}

        <section className="plan-point">
          <h4 className="rotulo-gris">{t('machining.plan.sim.numbers')}</h4>
          <dl className="propiedades">
            {simulation.leftover_max_mm !== null && <><dt>{t('machining.plan.sim.leftover')}</dt><dd>{numero(simulation.leftover_max_mm, 3)} mm</dd></>}
            {simulation.gouge_max_mm !== null && <><dt>{t('machining.plan.sim.gouge')}</dt><dd>{numero(simulation.gouge_max_mm, 3)} mm</dd></>}
            <dt>{t('machining.plan.sim.resolution')}</dt><dd>{numero(simulation.resolution_mm, 3)} mm</dd>
          </dl>
        </section>

        <section className="plan-point" data-plan-second={second.state}>
          <h4 className="rotulo-gris">{t('machining.plan.sim.second')}</h4>
          {/* Not installed: said here once, with what to do; the words of the program are for whoever runs it by hand. */}
          {second.state !== 'not_installed' && <p className={`plan-text${second.state === 'differs' || second.state === 'failed' ? ' estado--mirar' : ''}`}>{say(second.text)}</p>}
          {second.volume_mm3 !== null && second.expected_mm3 !== null && (
            <p className="plan-text texto-3">{t('machining.plan.sim.volumes', { its: miles(Math.round(second.volume_mm3)), ours: miles(Math.round(second.expected_mm3)) })}</p>
          )}
          {second.state === 'not_installed' && (
            <p className="plan-text">{camotics?.available ? t('machining.plan.sim.nowInstalled') : <>{t('machining.plan.sim.install')} <span className="ruta">https://camotics.org</span></>}</p>
          )}
        </section>

        {setup && (
          <section className="plan-point" data-plan-dry-run={setup.id}>
            <h4 className="rotulo-gris">{t('machining.plan.sim.dryRun')}</h4>
            <p className="plan-text texto-3">{t('machining.plan.sim.dryRun.text')}</p>
            <ol className="lista-puntos plan-steps">
              <li>{t('machining.plan.sim.dryRun.1', { mm: dryRunLift(plan, setup.id), n: setup.n })}</li>
              <li>{t('machining.plan.sim.dryRun.2')}</li>
              <li>{t('machining.plan.sim.dryRun.3')}</li>
            </ol>
          </section>
        )}

        {plan.not_covered.length > 0 && (
          <section className="plan-point">
            <h4 className="rotulo-gris">{t('machining.plan.sim.notCovered')}<span className="rotulo-gris__cuenta">{plan.not_covered.length}</span></h4>
            <ul className="lista-puntos">{plan.not_covered.map((x, i) => <li key={i}>{say(x)}</li>)}</ul>
          </section>
        )}
      </div>
    </aside>
  )
}
