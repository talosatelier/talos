import { useEffect, useId, useRef, useState, type KeyboardEvent, type FocusEvent, type ReactElement } from 'react'
import { IconInfo } from './iconos.tsx'

export interface InfoRow { label: string; text: string }

/**
 * An (i) with what does not fit in one line (D-384). The text shows while the pointer is over it or the button has the
 * keyboard focus; a click leaves it open, so that an order in it can be selected and copied. Esc, another click or going
 * somewhere else closes it. The pointer resting on it does not bring it back over what is being written: any key pressed
 * elsewhere closes it until the pointer leaves. A screen reader reads it with the button (`aria-describedby` also reads hidden text).
 *
 * The text spans the width of the nearest positioned element: the caller decides which (here, the line it goes in).
 */
export function Info({ name, rows, label, does }: { name: string; rows: readonly InfoRow[]; /** Words next to the icon, when there is something to do. */ label?: string | undefined; does: string }): ReactElement {
  const id = useId()
  const root = useRef<HTMLSpanElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const [over, setOver] = useState(false)
  const [pinned, setPinned] = useState(false)
  /** Closed on purpose: it stays closed although the pointer or the focus are still there. */
  const [dismissed, setDismissed] = useState(false)
  const put = (open: boolean) => {
    setPinned(open)
    setDismissed(!open)
  }
  useEffect(() => {
    if (!over || dismissed) return
    const onKeyElsewhere = (e: globalThis.KeyboardEvent) => {
      if (root.current?.contains(document.activeElement) || ['Tab', 'Shift', 'Control', 'Alt', 'Meta'].includes(e.key)) return
      // One Esc closes one thing.
      if (e.key === 'Escape') e.stopPropagation()
      setPinned(false)
      setDismissed(true)
    }
    document.addEventListener('keydown', onKeyElsewhere, true)
    return () => document.removeEventListener('keydown', onKeyElsewhere, true)
  }, [over, dismissed])
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'Escape' || dismissed) return
    e.stopPropagation()
    put(false)
    button.current?.focus()
  }
  const onBlur = (e: FocusEvent) => {
    if (e.currentTarget.contains(e.relatedTarget)) return
    setPinned(false)
    // Asked now: `over` may still be the one from before the pointer left, if the click came right after.
    setDismissed(e.currentTarget.matches(':hover'))
  }
  const onEnter = () => {
    setOver(true)
    setDismissed(false)
  }
  const onLeave = () => {
    setOver(false)
    // With the focus still on the button, what Esc closed stays closed.
    if (!root.current?.contains(document.activeElement)) setDismissed(false)
  }
  return (
    <span ref={root} className={`info${pinned ? ' is-pinned' : ''}${dismissed ? ' is-dismissed' : ''}`} onKeyDown={onKey} onBlur={onBlur} onPointerEnter={onEnter} onPointerLeave={onLeave} data-info>
      <button ref={button} type="button" className="info__button" aria-label={label ? `${label}. ${name}` : name} aria-expanded={pinned} aria-controls={id} aria-describedby={id} onClick={() => put(!pinned)} data-hace={does}>
        <IconInfo />{label}
      </button>
      <span className="info__text flotante" role="tooltip" id={id} tabIndex={-1} data-info-text>
        {rows.map((r) => <span key={r.label} className="info__row"><b>{r.label}</b> <span>{r.text}</span></span>)}
      </span>
    </span>
  )
}
