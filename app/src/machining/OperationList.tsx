import { useEffect, useRef, type KeyboardEvent, type ReactElement } from 'react'
import { IconoAviso, IconoRotulo } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { duration, toolName } from './plan-names.ts'
import { begins, changeInto, changeKey, fieldOf, neighbour, runs, stepMinutes, toolOf } from './plan-rules.ts'
import { say } from './store.ts'
import type { Operation, Overrides, Plan } from './types.ts'

/** The steps of the plan by setup, with the tool changes between them. The arrows go from one to the next. */
export function OperationList({ plan, op, overrides, choose }: { plan: Plan; op: Operation | null; overrides: Overrides; choose: (id: string) => void }): ReactElement {
  const list = useRef<HTMLDivElement>(null)
  // It may be chosen from elsewhere (a fault of the simulation): it is brought into sight.
  useEffect(() => { list.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' }) }, [op?.id])
  const key = (e: KeyboardEvent) => {
    const to = neighbour(plan, op?.id ?? null, e.key)
    if (to === null) return
    e.preventDefault()
    choose(to)
    list.current?.querySelector<HTMLElement>(`[data-op="${to}"]`)?.focus()
  }
  return (
    <div ref={list} className="plan-ops" role="group" aria-label={t('machining.plan.operations')} onKeyDown={key} data-plan-ops>
      {plan.operations.length === 0 && <p className="parrafo plan-ops__none" data-plan-empty>{t('machining.plan.empty')}</p>}
      {runs(plan).map(({ setup, operations }, k) => (
        <section key={k} className="seccion" data-plan-list-setup={setup.id}>
          <div className="seccion__cabecera">
            <span className="rotulo"><IconoRotulo />{t('machining.plan.setup', { n: setup.n })}<span className="rotulo__cuenta">{operations.length}</span></span>
          </div>
          <p className="parrafo">{say(setup.title)}</p>
          <div className="lista">
            {operations.map((o) => {
              const change = changeInto(plan, plan.operations.indexOf(o))
              const mine = o.id === op?.id
              const warned = o.notices.filter((x) => x.level !== 'info').length
              const faults = plan.simulation.checks.filter((c) => c.op === o.id && c.level === 'error').length
              const touched = Object.keys(o.editable).some((n) => fieldOf(plan, o, n, overrides).state !== 'calculated')
              return (
                <div key={o.id}>
                  {(change || begins(plan, o)) && (
                    <p className="plan-change" {...(change ? { 'data-plan-change': change.tool.id } : {})} {...(begins(plan, o) ? { 'data-plan-begins': o.setup } : {})}>
                      <span>{change ? t(changeKey(change), { n: change.tool.number }) : t('machining.plan.change.stays', { n: toolOf(plan, o).number })}{change && o.time.change > 0 && `, ${t('machining.plan.change.about', { time: duration(o.time.change) })}`}{begins(plan, o) && ` · ${t('machining.plan.change.zero')}`}</span>
                    </p>
                  )}
                  <button type="button" className="fila fila--doble" aria-current={mine} tabIndex={mine ? 0 : -1} onClick={() => choose(o.id)} data-op={o.id} data-hace="elegir-operacion">
                    <span className="fila__guia plan-ops__n">{o.n}</span>
                    <span className="fila__cuerpo">
                      <span className="fila__linea"><span className="fila__nombre">{say(o.title)}</span><span className="fila__meta">{o.manual ? t('machining.plan.byHand') : duration(stepMinutes(o))}</span></span>
                      <span className="fila__sub fila__sub--recortar">T{toolOf(plan, o).number} · {toolName(toolOf(plan, o))}</span>
                      {(warned > 0 || faults > 0 || touched) && (
                        <span className="plan-ops__marks">
                          {faults > 0 && <span className="insignia insignia--falla" data-plan-faults={faults}><IconoAviso />{t('machining.plan.faults', { n: faults })}</span>}
                          {warned > 0 && <span className="insignia insignia--mirar" data-plan-warned={warned}><IconoAviso />{t('machining.plan.warnings', { n: warned })}</span>}
                          {touched && <span className="insignia" data-plan-touched>{t('machining.plan.touched')}</span>}
                        </span>
                      )}
                    </span>
                  </button>
                </div>
              )
            })}
          </div>
        </section>
      ))}
    </div>
  )
}
