import { useEffect, useId, useRef, useState, type ReactElement, type ReactNode } from 'react'
import { claseDeTono, IconoAviso, IconoDerecha } from '../componentes/iconos.tsx'
import { lista, miles, numero, t, type ClaveSimple } from '../idioma/idioma.ts'
import { duration, toolName, valueName } from './plan-names.ts'
import { axisNumber, begins, changeInto, changeKey, dryZ, FAR_MM, fieldOf, judge, limitsBehind, numberOf, stepMinutes, toneOf, toolOf, touchOff, zToWrite, type Judged } from './plan-rules.ts'
import { pending, say, type Machining, type MachiningState } from './store.ts'
import type { Level, Notice, Operation, Plan, Text } from './types.ts'
import { limitsShown, readNumber } from './wizard.ts'

/** Always there, in this order; the others, only if the step has them or lets them be changed. */
const VALUES = ['rpm', 'feed_mm_min', 'plunge_mm_min', 'vc_m_min', 'fz_mm', 'ap_mm', 'ae_mm'] as const
const SOMETIMES = ['peck_mm', 'ramp_deg', 'leave_side_mm', 'leave_floor_mm', 'chamfer_mm'] as const

const withUnit = (name: string, x: number, decimals = valueName(name).decimals): string => {
  const { unit } = valueName(name)
  return `${numero(x, decimals)}${unit === '°' ? '°' : unit === '' ? '' : ` ${unit}`}`
}
/** What there is of all that, as one sentence. */
const together = (parts: (string | null)[]): string => {
  const s = parts.filter((x) => x !== null).join(' · ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}
const span = (name: string, [lo, hi]: readonly [number, number]): string => (lo === hi ? withUnit(name, hi) : t('machining.plan.span', { lo: numero(lo, valueName(name).decimals), hi: withUnit(name, hi) }))
/** The limits of the machine, with their figure. What the spindle gives depends on how fast it turns: it is the one the step worked out. */
const because = (plan: Plan, op: Operation, limits: Exclude<Operation['limited_by'][number], 'override'>[]): string => {
  const m = plan.request.machine
  const figure = { rpm_max: m.rpm_max, rpm_min: m.rpm_min, feed_max: m.feed_max_mm_min, plunge_max: m.plunge_max_mm_min }
  const gives = op.formulas.findLast((f) => f.name === 'Pmax')?.value
  return lista(limits.map((x) => (x !== 'power' ? t(`machining.plan.limit.${x}`, { x: miles(figure[x]) }) : gives === undefined ? t('machining.plan.limit.power') : t('machining.plan.limit.power.at', { x: miles(Math.round(gives)) }))))
}

/** The step chosen, whole: what for, with what, how fast and why, and what has to be done around it. */
export function OperationDetail({ store, state, plan, op }: { store: Machining; state: MachiningState; plan: Plan; op: Operation }): ReactElement {
  const tool = toolOf(plan, op)
  const setup = plan.setups.find((s) => s.id === op.setup)!
  const change = changeInto(plan, plan.operations.indexOf(op))
  const opens = begins(plan, op)
  const limits = op.limited_by.filter((x) => x !== 'override')
  const names = [...VALUES, ...SOMETIMES.filter((n) => (numberOf(op, n) ?? 0) !== 0)]
  const all = [...names, ...Object.keys(op.editable).filter((n) => !(names as string[]).includes(n))].filter((n) => !op.manual || Object.hasOwn(op.editable, n))
  const tolerance = (plus: number | null, minus: number | null) => (plus === null && minus === null ? '' : ` +${numero(plus ?? 0, 3)} / −${numero(minus ?? 0, 3)}`)
  return (
    <aside className="plan-side" aria-label={t('machining.plan.detail')} data-plan-detail={op.id}>
      <div className="plan-side__body">
        <h3 className="pieza-elegida__titulo">{op.n}. {say(op.title)}</h3>

        <Point n={1} name="machining.plan.p.goal">
          <p className="plan-text">{say(op.goal)}</p>
          <p className="plan-text texto-3">{t('machining.plan.whyHere')} {say(op.why_here)}</p>
        </Point>

        <Point n={2} name="machining.plan.p.tool">
          <p className="plan-text">T{tool.number} · {toolName(tool)}</p>
          <p className="plan-text texto-3">
            {together([t(`machining.tool.material.${tool.material}`), tool.coating === 'none' ? null : t('machining.plan.coating', { name: tool.coating.toUpperCase() }),
              tool.flute_length_mm > 0 ? t('machining.plan.fluteLength', { mm: numero(tool.flute_length_mm) }) : null, !op.manual && tool.stickout_mm > 0 ? t('machining.plan.stickout', { mm: numero(tool.stickout_mm) }) : null])}
          </p>
        </Point>

        <Point n={3} name="machining.plan.p.cut">
          {op.manual && <p className="plan-text">{t('machining.plan.cut.byHand')}</p>}
          {all.length > 0 && (
            <table className="tabla plan-values">
              <thead><tr><th>{t('machining.plan.cut.value')}</th><th className="num">{t('machining.plan.cut.now')}</th><th className="num">{t('machining.plan.cut.published')}</th></tr></thead>
              <tbody>{all.map((n) => <Value key={n} name={n} store={store} state={state} plan={plan} op={op} />)}</tbody>
            </table>
          )}
          {!op.manual && (
            <>
              <p className="plan-text texto-3">
                {together([op.strategy === 'none' ? null : t(`machining.plan.strategy.${op.strategy}`), op.entry === 'none' ? null : t(`machining.plan.entry.${op.entry}`),
                  op.power_w === null ? null : t('machining.plan.power', { w: numero(op.power_w, 0) }),
                  op.tabs === null ? null : t('machining.plan.tabs', { n: op.tabs.count, w: numero(op.tabs.width_mm), h: numero(op.tabs.height_mm) })])}
              </p>
              {limits.length > 0 && <p className="plan-text" data-plan-limited>{t('machining.plan.limited', { by: because(plan, op, limits) })}</p>}
              {op.formulas.length > 0 && (
                <details className="desplegable" data-plan-formulas>
                  <summary><IconoDerecha className="icono--peq" />{t('machining.plan.formulas')}</summary>
                  <ul className="plan-formulas">
                    {op.formulas.map((f, i) => <li key={i}><span className="mono">{f.name} = {f.formula}</span><span className="mono">= {f.with} = <b>{numero(f.value, 4)} {f.unit}</b></span></li>)}
                  </ul>
                </details>
              )}
              {op.sources.length > 0 && (
                <p className="plan-text texto-3" data-plan-sources>
                  {t('machining.plan.sources')} {op.sources.map((id, i) => {
                    const s = Object.hasOwn(plan.sources, id) ? plan.sources[id] : undefined
                    return <span key={id}>{i > 0 && ' · '}{s ? <>{s.title} <span className="ruta">{s.url}</span></> : id}</span>
                  })}
                </p>
              )}
              <p className="plan-text texto-3">{t('machining.plan.startingValues')}</p>
            </>
          )}
        </Point>

        <Point n={4} name="machining.plan.p.coolant">
          <p className="plan-text">{t(op.manual ? 'machining.plan.coolant.byHand' : `machining.plan.coolant.${op.coolant}`)}{op.coolant_codes.length > 0 && <> · <span className="mono">{op.coolant_codes.join(' ')}</span></>}</p>
          {op.coolant_why && <p className="plan-text texto-3">{say(op.coolant_why)}</p>}
        </Point>

        <Point n={5} name="machining.plan.p.change">
          <p className="plan-text">{change !== null ? t(changeKey(change), { n: change.tool.number }) : t(opens ? 'machining.plan.change.staysNew' : 'machining.plan.change.none', { n: tool.number })}{change !== null && op.time.change > 0 && `, ${t('machining.plan.change.about', { time: duration(op.time.change) })}`}</p>
          <Steps texts={op.change_steps} />
          <TouchOff key={plan.made_at} plan={plan} op={op} />
        </Point>

        <Point n={6} name="machining.plan.p.hold">
          <p className="plan-text">{t('machining.plan.hold', { how: t(`machining.holding.${setup.holding}`), wcs: setup.wcs })}{setup.grip_mm > 0 && ` ${t('machining.plan.grip', { mm: numero(setup.grip_mm) })}`}</p>
          {setup.reference && <p className="plan-text">{say(setup.reference)}</p>}
          <Steps texts={setup.clamping} />
          <p className="plan-text texto-3">{t(opens ? 'machining.plan.zero' : 'machining.plan.zero.before')}</p>
          <Steps texts={setup.zero} />
        </Point>

        <Point n={7} name="machining.plan.p.quality">
          {op.quality.length === 0 ? <p className="plan-text texto-3">{t('machining.plan.quality.none')}</p> : (
            <ul className="lista-puntos">
              {op.quality.map((q, i) => <li key={i}>{say(q.what)}{q.nominal_mm !== null && <>: <b>{numero(q.nominal_mm, 3)}{tolerance(q.plus_mm, q.minus_mm)} mm</b></>}<span className="texto-3"> · {say(q.with)}</span></li>)}
            </ul>
          )}
        </Point>

        <Point n={8} name="machining.plan.p.time">
          <p className="plan-text" data-plan-op-time>
            {op.manual ? t('machining.plan.byHand') : t('machining.plan.time.step', { total: duration(stepMinutes(op)), cut: duration(op.time.cut), rapid: duration(op.time.rapid) })}
          </p>
          <Notices notices={op.notices} />
        </Point>
      </div>
      <Changes store={store} state={state} plan={plan} />
    </aside>
  )
}

function Point({ n, name, children }: { n: number; name: ClaveSimple; children: ReactNode }): ReactElement {
  const id = useId()
  return (
    <section className="plan-point" aria-labelledby={id} data-plan-point={n}>
      <h4 id={id} className="rotulo-gris"><span className="plan-point__n">{n}</span>{t(name)}</h4>
      {children}
    </section>
  )
}

const Steps = ({ texts }: { texts: Text[] }): ReactElement | null => (texts.length === 0 ? null : <ol className="lista-puntos plan-steps">{texts.map((x, i) => <li key={i}>{say(x)}</li>)}</ol>)

/** What only informs carries no warning sign. */
export const LevelMark = ({ level }: { level: Level }): ReactElement => (
  <span className={`plan-level${level === 'info' ? '' : ` ${claseDeTono(level === 'error' ? 'falla' : 'mirar')}`}`}>{level === 'info' ? <span className="punto" /> : <IconoAviso className="icono--peq" />}</span>
)

/**
 * Where Z is touched off with the new tool, and the number to write there, big and to be copied. A 0 in its place cuts into the part: it
 * is said, and if there is nowhere to touch, that too. `lift`: how much higher the file is run first, in the air, with the number for that.
 */
export function TouchOff({ plan, op, lift }: { plan: Plan; op: Operation; lift?: number }): ReactElement | null {
  const id = useId()
  const [copied, setCopied] = useState<boolean | null>(null)
  /** What the block measures, as it is typed: after turning it over, its raw face is as high as the block really is. */
  const [typed, setTyped] = useState('')
  const number = useRef<HTMLElement>(null)
  const at = touchOff(plan, op)
  const tool = toolOf(plan, op).number
  if (at === null) return null
  if (at === 'nowhere') return <p className="plan-text plan-touch estado--mirar" data-plan-touch="nowhere"><IconoAviso className="icono--peq" /> {t('machining.plan.touch.nowhere', { n: tool })}</p>
  const measured = readNumber(typed, 3)
  const write = zToWrite(at, measured)
  const z = typeof write === 'number' ? axisNumber(write) : null
  // The page has no leave for the clipboard (main.ts denies them all): what is selected is copied, and so it is seen what.
  const copy = () => {
    const selection = window.getSelection()
    if (!number.current || !selection) return setCopied(false)
    selection.selectAllChildren(number.current)
    setCopied(document.execCommand('copy'))
  }
  return (
    <div className="plan-touch" data-plan-touch={z ?? 'measure'}>
      <p className="plan-text">{t('machining.plan.touch.where', { n: tool })} <span className="mono">X{axisNumber(at.x)} Y{axisNumber(at.y)}</span>{at.flat_mm > 0 && ` ${t('machining.plan.touch.flat', { mm: numero(at.flat_mm, 1) })}`}. {t('machining.plan.touch.write')}</p>
      {at.measure_mm !== null && (
        <>
          <p className="plan-text"><b data-plan-formula>{t('machining.plan.touch.formula', { mm: numero(at.measure_mm - at.z_mm, 3) })}</b></p>
          <p className="plan-text plan-touch__measure">
            <label htmlFor={`${id}-m`}>{t('machining.plan.touch.measure')}</label>
            <span className="plan-field">
              <input
                id={`${id}-m`} className="campo" inputMode="decimal" autoComplete="off" spellCheck={false} value={typed} data-campo="measured" aria-describedby={`${id}-z`} aria-invalid={write === 'far' || undefined}
                onChange={(e) => {
                  setTyped(e.target.value)
                  setCopied(null)
                }}
                onKeyDown={(e) => {
                  if (e.key !== 'Escape' || typed === '') return
                  e.stopPropagation()
                  setTyped('')
                }}
              />
              <span className="plan-field__unit">mm</span>
            </span>
          </p>
        </>
      )}
      <div id={`${id}-z`} role={at.measure_mm === null ? undefined : 'status'}>
        {z !== null ? (
          <p className="plan-touch__z">
            <span className="mono">Z <b ref={number}>{z}</b></span>
            <button type="button" className="boton boton--contorno boton--peq" onClick={copy} aria-label={t('machining.plan.touch.copy', { z })} data-hace="plan-copiar-z">{t(copied ? 'tuAgente.copiado' : 'tuAgente.copiar')}</button>
          </p>
        ) : write === 'far' ? <p className="plan-text estado--falla" data-plan-far><IconoAviso className="icono--peq" /> {t('machining.plan.touch.far', { far: numero(FAR_MM), mm: numero(at.measure_mm ?? 0, 3), step: t('machining.step.stock') })}</p>
          : <p className={`plan-text ${typed.trim() === '' ? 'texto-3' : 'estado--falla'}`}>{t(typed.trim() === '' ? 'machining.plan.touch.noMeasure' : 'machining.plan.notANumber')}</p>}
      </div>
      {lift !== undefined && typeof write === 'number' && <p className="plan-text" data-plan-dry={axisNumber(dryZ(write, lift))}>{t('machining.plan.touch.dry')} <span className="mono">Z {axisNumber(dryZ(write, lift))}</span>{t('machining.plan.touch.dry.then', { mm: lift, z: z! })}</p>}
      {copied === false && <p className="plan-text estado--falla" role="alert">{t('tuAgente.noCopiado')}</p>}
      {at.measure_mm === null && at.z_mm < 0 && <p className="plan-text estado--mirar">{t('machining.plan.touch.notZero', { mm: numero(-at.z_mm, 3) })}</p>}
    </div>
  )
}

export function Notices({ notices }: { notices: Notice[] }): ReactElement | null {
  if (notices.length === 0) return null
  return (
    <ul className="plan-notices">
      {notices.map((x, i) => (
        <li key={i} className="hallazgo" data-plan-notice={x.level}>
          <LevelMark level={x.level} />
          <span className="hallazgo__texto">{say(x.text)}</span>
        </li>
      ))}
    </ul>
  )
}

/** What is said of a value: nothing if it is within what is published. */
function saysOf(plan: Plan, op: Operation, name: string, judged: Judged, mine: boolean): string | null {
  const { verdict, outside } = judged
  const limits = op.editable[name]
  if (verdict === 'ok') return null
  if (verdict === 'impossible') {
    if (!limits) return null
    const [lo, hi] = limitsShown(limits.min, limits.max, valueName(name).decimals)
    return t('machining.plan.impossible', { lo: numero(lo, 6), hi: withUnit(name, hi, 6) })
  }
  const why = mine ? [] : limitsBehind(op, outside)
  const out = outside.map((x) => t(toneOf(judged, mine) === 'quiet' ? 'machining.plan.below' : 'machining.plan.outside', { name: valueName(x.name).name, value: withUnit(x.name, x.value), range: span(x.name, x.range), why: why.length === 0 ? '' : t('machining.plan.why', { by: because(plan, op, why) }) })).join(' ')
  return verdict === 'danger' ? `${t('machining.plan.danger')}${out === '' ? '' : ` ${out}`}` : out
}

function Value({ name, store, state, plan, op }: { name: string; store: Machining; state: MachiningState; plan: Plan; op: Operation }): ReactElement {
  const id = useId()
  const limits = Object.hasOwn(op.editable, name) ? op.editable[name] : undefined
  const field = fieldOf(plan, op, name, state.overrides)
  const { name: label, unit, decimals } = valueName(name)
  /** What is being typed, until it is taken (Enter or leaving) or undone (Escape). */
  const [typed, setTyped] = useState<string | null>(null)
  const others = state.overrides[op.id] ?? {}
  const said = typed === null ? field.value : readNumber(typed, decimals)
  const wrong = typed !== null && typed.trim() !== '' && said === null
  const judged: Judged | null = !limits || said === null ? null : judge(op, name, said, others)
  const mine = typed === null ? field.state === 'mine' || field.state === 'changed' : said !== field.calculated
  const text = wrong ? t(decimals === 0 && readNumber(typed, 3) !== null ? 'machining.plan.notWhole' : 'machining.plan.notANumber') : judged && saysOf(plan, op, name, judged, mine)
  const verdict = wrong ? 'impossible' : (judged?.verdict ?? 'ok')
  const tone = wrong ? 'fault' : judged && toneOf(judged, mine)
  const past = (name === 'leave_side_mm' || name === 'leave_floor_mm') && said !== null && said < 0 && verdict !== 'impossible' ? said : null
  const take = () => {
    if (typed === null) return
    // Left as it was, or impossible: what there was stays.
    if (said !== null && judged?.verdict !== 'impossible' && said !== field.value) store.setOverride(op.id, name, said === field.calculated ? null : said)
    setTyped(null)
  }
  // Its place may be below what is seen: a warning nobody sees warns of nothing.
  const says = useRef<HTMLTableRowElement>(null)
  useEffect(() => { if (typed !== null && text) says.current?.scrollIntoView({ block: 'nearest' }) }, [typed, text])
  const range = Object.hasOwn(op.ranges, name) ? op.ranges[name] : undefined
  return (
    <>
      <tr data-plan-value={name} data-state={field.state}>
        <td><label htmlFor={limits && `${id}-field`}>{label}</label></td>
        <td className="num">
          {!limits ? withUnit(name, field.value ?? 0) : (
            <span className="plan-field">
              <input
                id={`${id}-field`} className="campo" inputMode="decimal" autoComplete="off" spellCheck={false} disabled={state.running?.do === 'plan'}
                value={typed ?? (field.value === null ? '' : numero(field.value, decimals))} placeholder={field.state === 'back' ? t('machining.plan.calculated') : undefined}
                aria-invalid={verdict === 'impossible' || undefined} aria-describedby={text ? `${id}-says` : undefined} data-campo={name}
                onChange={(e) => setTyped(e.target.value)} onBlur={take}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') take()
                  else if (e.key === 'Escape' && typed !== null) {
                    // It undoes what is being typed; it does not close the section.
                    e.stopPropagation()
                    setTyped(null)
                  }
                }}
              />
              <span className="plan-field__unit">{unit}</span>
            </span>
          )}
        </td>
        <td className="num sec">{range ? span(name, range) : '—'}</td>
      </tr>
      {(text || past !== null || field.state !== 'calculated') && (
        <tr ref={says} className="plan-values__says">
          <td colSpan={3}>
            {text && <p id={`${id}-says`} className={tone === 'quiet' ? 'texto-3' : tone === 'warn' ? 'estado--mirar' : 'estado--falla'} role="status" data-plan-says={verdict} data-tone={tone}>{(verdict === 'danger' || verdict === 'impossible') && <IconoAviso className="icono--peq" />}{text}</p>}
            {past !== null && <p className="texto-3" data-plan-past>{t(mine ? 'machining.plan.past' : 'machining.plan.past.calculated', { mm: numero(-past, 3) })}</p>}
            {field.state !== 'calculated' && (
              <p className="texto-3" data-plan-state={field.state}>
                {t(`machining.plan.state.${field.state}`)}{field.state !== 'back' && field.calculated !== null && <span data-plan-calculated>{t('machining.plan.calculatedIs', { value: withUnit(name, field.calculated) })}</span>}
                {field.state !== 'back' && <button type="button" className="boton boton--texto" onClick={() => { setTyped(null); store.setOverride(op.id, name, null) }} data-hace="plan-volver-al-calculado">{t('machining.plan.backToCalculated')}</button>}
              </p>
            )}
          </td>
        </tr>
      )}
    </>
  )
}

/** The changes of the whole plan that are still to be generated, always in sight. The bar over the plan has the button that generates it. */
function Changes({ store, state, plan }: { store: Machining; state: MachiningState; plan: Plan }): ReactElement | null {
  if (!pending(state) || state.running?.do === 'plan') return null
  const changed = plan.operations.flatMap((o) => Object.keys(o.editable).filter((n) => ['changed', 'back'].includes(fieldOf(plan, o, n, state.overrides).state)).map((n) => t('machining.plan.sim.inOp', { n: o.n, title: valueName(n).name })))
  return (
    <div className="plan-changes" data-plan-changes={changed.length}>
      <p className="plan-text">{t('machining.plan.changes', { n: changed.length })} <span className="texto-3">{changed.join(' · ')}</span></p>
      <button type="button" className="boton boton--contorno" onClick={() => store.clearOverrides()} data-hace="plan-todo-calculado">{t('machining.plan.allCalculated')}</button>
    </div>
  )
}
