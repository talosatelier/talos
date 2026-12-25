import { useId, useState, type ReactElement, type ReactNode } from 'react'
import { Apagado } from '../componentes/Apagado.tsx'
import { Info } from '../componentes/Info.tsx'
import { idioma, t } from '../idioma/idioma.ts'
import { say } from './store.ts'
import type { Text } from './types.ts'
import { limitsShown, otherReading, readNumber } from './wizard.ts'

/** As it is written in a box: no thousands mark (it would be read back as a decimal one). */
const written = (x: number): string => (idioma() === 'es' ? String(x).replace('.', ',') : String(x))

/** Beside a figure that is not known, but supposed: the mark, and why when it is pressed or pointed at. */
export function Supposed({ what, why }: { what: string; why: Text | undefined }): ReactElement | null {
  return why ? <span className="machining-supposed" data-supposed><Info label={t('machining.supposed')} name={t('machining.supposed.of', { what })} rows={[{ label: t('machining.supposed.why'), text: say(why) }]} does="machining-supposed" /></span> : null
}

function Label({ id, label, hidden, supposed }: { id: string; label: string; hidden: boolean; supposed: Text | undefined }): ReactElement {
  const itself = <label htmlFor={id} className={hidden ? 'machining-reader-only' : 'machining-field__label'}>{label}</label>
  return supposed ? <span className="machining-field__head">{itself}<Supposed what={label} why={supposed} /></span> : itself
}

/**
 * A number with its unit. It counts on leaving the box or with Enter, not at each key: half a number is another number. One that does
 * not work is not taken, it says so and the one before stays. `optional`: it may be left empty (`onChange(null)`).
 */
export function NumberBox({ label, value, onChange, min, max, decimals = 0, unit, hace, optional = false, hidden = false, help, supposed }: {
  label: string; value: number | null; onChange: (x: number | null) => void; min: number; max: number; decimals?: number; unit?: string
  hace: string
  optional?: boolean
  /** The label is said by what is around it (a table). */
  hidden?: boolean
  /** What it is, in a line under it. */
  help?: string
  /** Not known, but supposed: why. */
  supposed?: Text | undefined
}): ReactElement {
  const id = useId()
  const [text, setText] = useState<string | null>(null)
  const [bad, setBad] = useState(false)
  /** «1.200» taken as 1.2 where 1200 would also do: the other one, to be told. */
  const [other, setOther] = useState<number | null>(null)
  const now = value === null ? '' : written(value)
  const limits = limitsShown(min, max, decimals)
  const take = () => {
    if (text === null) return
    setText(null)
    setOther(otherReading(text, decimals, min, max))
    if (text.trim() === '' && optional) {
      setBad(false)
      if (value !== null) onChange(null)
      return
    }
    const x = readNumber(text, decimals, min, max)
    setBad(x === null)
    if (x !== null && x !== value) onChange(x)
  }
  return (
    <div className={help ? 'machining-field machining-field--helped' : 'machining-field'}>
      <Label id={id} label={label} hidden={hidden} supposed={supposed} />
      <span className="machining-field__box">
        <input
          id={id} className="campo" type="text" inputMode="decimal" autoComplete="off" value={text ?? now} aria-invalid={bad || undefined} aria-describedby={[bad ? `${id}-bad` : '', help ? `${id}-help` : ''].filter(Boolean).join(' ') || undefined}
          onChange={(e) => { setText(e.target.value); setBad(false); setOther(null) }} onBlur={take} data-hace={hace}
          onKeyDown={(e) => {
            if (e.key === 'Enter') take()
            else if (e.key === 'Escape' && text !== null) {
              // What was there before; this Esc is not the one that leaves the section.
              e.stopPropagation()
              setText(null)
            }
          }}
        />
        {unit && <span className="machining-field__unit">{unit}</span>}
      </span>
      {help && <span id={`${id}-help`} className="machining-field__help">{help}</span>}
      {other !== null && !bad && <span id={`${id}-read`} className="machining-field__bad estado--mirar" role="status" data-read-as>{t('machining.number.readAs', { value: now, other: written(other) })}</span>}
      {bad && <span id={`${id}-bad`} className="machining-field__bad estado--mirar" role="alert">{t(decimals === 0 ? 'machining.number.badWhole' : 'machining.number.bad', { min: written(limits[0]), max: written(limits[1]), value: now === '' ? t('machining.number.empty') : now })}</span>}
    </div>
  )
}

export function Select<T extends string>({ label, value, options, onChange, hace, hidden = false, supposed }: {
  label: string; value: T; options: readonly (readonly [T, string])[]; onChange: (x: T) => void; hace: string; hidden?: boolean; supposed?: Text | undefined
}): ReactElement {
  const id = useId()
  return (
    <div className="machining-field">
      <Label id={id} label={label} hidden={hidden} supposed={supposed} />
      <select id={id} className="campo" value={value} onChange={(e) => onChange(e.target.value as T)} data-hace={hace}>
        {options.map(([x, name]) => <option key={x} value={x}>{name}</option>)}
      </select>
    </div>
  )
}

/** One of a few, all in sight. */
export function Segments<T extends string>({ label, value, options, onChange, hace }: {
  label: string; value: T; options: readonly (readonly [T, string])[]; onChange: (x: T) => void; hace: string
}): ReactElement {
  return (
    <span className="segmentado machining-segments" role="group" aria-label={label}>
      {options.map(([x, name]) => <button key={x} type="button" className="segmentado__opcion" aria-pressed={value === x} onClick={() => onChange(x)} data-hace={hace} data-value={x}>{name}</button>)}
    </span>
  )
}

/** One of a few, each with what it means. */
export function Radios<T extends string>({ label, value, options, onChange, hace }: {
  label: string; value: T | null; options: readonly { id: T; name: ReactNode; help?: ReactNode; end?: ReactNode; /** Why it cannot be chosen now, whole («Ahora no se puede: …»). */ off?: string | null }[]; onChange: (x: T) => void; hace: string
}): ReactElement {
  const group = useId()
  return (
    <div className="machining-radios" role="radiogroup" aria-label={label}>
      {options.map((o) => {
        const one = (off?: string) => (
          <label key={o.id} className={`opcion${off ? ' es-apagada' : ''}`} aria-disabled={off ? true : undefined}>
            <input type="radio" name={group} value={o.id} checked={value === o.id} disabled={!!off} aria-describedby={off} onChange={() => onChange(o.id)} data-hace={off ? undefined : hace} />
            <span className="opcion__texto"><span className="opcion__nombre">{o.name}</span>{o.help && <span className="opcion__ayuda">{o.help}</span>}</span>
            {o.end}
          </label>
        )
        return o.off ? <Apagado key={o.id} bloque texto={o.off}>{one}</Apagado> : one()
      })}
    </div>
  )
}

export function Check({ label, value, onChange, hace, supposed }: { label: string; value: boolean; onChange: (x: boolean) => void; hace: string; supposed?: Text | undefined }): ReactElement {
  const itself = (
    <label className="machining-check">
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} data-hace={hace} />
      <span>{label}</span>
    </label>
  )
  return supposed ? <span className="machining-field__head">{itself}<Supposed what={label} why={supposed} /></span> : itself
}

export function Group({ title, help, children, end }: { title: string; help?: ReactNode; children: ReactNode; end?: ReactNode }): ReactElement {
  const id = useId()
  return (
    <section className="machining-group" aria-labelledby={id}>
      <div className="machining-group__head"><h3 id={id}>{title}</h3>{end}</div>
      {help && <p className="machining-text texto-3">{help}</p>}
      {children}
    </section>
  )
}

/** A phase of the program as it is said; one this version does not know, as it comes. */
const PHASES = ['reading', 'features', 'planning', 'toolpaths', 'simulating', 'second_opinion', 'writing', 'saving'] as const
export const phaseName = (x: string): string => {
  const known = PHASES.find((p) => p === x)
  return known ? t(`machining.phase.${known}`) : x === '' ? t('machining.phase.start') : x
}

/** What is running: its phase in words, how far it is and «Stop». */
export function Progress({ title, phase, done, total, onStop }: { title: string; phase: string; done: number | null; total: number | null; onStop: () => void }): ReactElement {
  return (
    <div className="machining-progress" data-machining-running>
      <div className="machining-progress__line">
        <strong>{title}</strong>
        <span className="texto-3" role="status" data-machining-phase>{phase}</span>
        <button type="button" className="boton boton--contorno" onClick={onStop} data-hace="machining-stop">{t('machining.stop')}</button>
      </div>
      <div className="avance" aria-hidden="true"><span className="avance__lleno" style={{ width: `${total ? Math.min(100, ((done ?? 0) / total) * 100) : 0}%` }} /></div>
    </div>
  )
}

/** Why something did not come out, in the words of whoever could not do it. */
export function Trouble({ title, text, onRetry }: { title: string; text: string; onRetry?: () => void }): ReactElement {
  return (
    <div className="machining-trouble" role="alert" data-machining-trouble>
      <strong className="estado--mirar">{title}</strong>
      <p className="machining-text" data-machining-why>{text}</p>
      {onRetry && <button type="button" className="boton boton--contorno" onClick={onRetry} data-hace="machining-retry">{t('machining.retry')}</button>}
    </div>
  )
}
