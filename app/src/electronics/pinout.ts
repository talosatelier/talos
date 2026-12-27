// What is drawn in a pinout: the banks of a board or of one of its chips, two rows of pins with what each one is and can be. Pure functions.

import { alternatesOf } from './names.ts'
import type { Device, Function, Part, Pin, Text } from './types.ts'

export interface BankPin { pin: Pin; also: { text: string; fn: Function }[]; more: number }
export interface Bank {
  key: string
  /** Its name, if the board gives it one; the chips are split in banks without a name. */
  name: Text | null
  /** The order of its pins is that of the real connector. */
  verified: boolean
  n: number
  left: BankPin[]
  right: BankPin[]
}
/** The most rows a bank of a chip has. */
const ROWS = 14
/** What says the most of a pin, before: that of what it does here, and then one of each other kind. */
const KINDS: readonly Function[] = ['uart', 'i2c', 'spi', 'can', 'usb', 'pwm', 'analog', 'control', 'gpio']
/** Of the alternates of a chip, what is of its insides and not of the pin. */
const INNER = /EXTI|EVENTOUT|^TRACE|^SYS_|^RCC_|^RTC_|^CRS_/

/** `most`: the alternates that are drawn. The rest are counted, and are in the card. */
function bankPin(pin: Pin, most: number): BankPin {
  // What it is called already says one of them.
  const all = alternatesOf(pin).filter((a) => a.text !== pin.name)
  const seen = new Set<Function>()
  const rank = all.map((a) => {
    if (INNER.test(a.text)) return 100
    const again = seen.has(a.fn)
    seen.add(a.fn)
    return (again ? 50 : 0) + (a.fn === pin.function ? 0 : 1 + KINDS.indexOf(a.fn))
  })
  const also = all.map((a, i) => ({ a, i })).sort((p, q) => rank[p.i]! - rank[q.i]! || p.i - q.i).map((x) => x.a)
  return { pin, also: also.slice(0, most), more: Math.max(0, also.length - most) }
}

export function banksOf(part: Part, device: Device | null, most = 2): Bank[] {
  if (device) {
    const out: Bank[] = []
    for (let i = 0; i < device.pins.length; i += 2 * ROWS) {
      const its = device.pins.slice(i, i + 2 * ROWS).map((p) => bankPin(p, most))
      // The last one, shared out: not a long row on one side and nothing on the other.
      const half = Math.ceil(its.length / 2)
      out.push({ key: `${device.id}/${i}`, name: null, verified: false, n: out.length + 1, left: its.slice(0, half), right: its.slice(half) })
    }
    return out
  }
  const pins = new Map(part.pins.map((p) => [p.id, p]))
  const side = (ids: string[]) => ids.flatMap((id) => { const p = pins.get(id); return p ? [bankPin(p, most)] : [] })
  return part.banks.map((b, i) => ({ key: `${part.id}/${i}`, name: b.name, verified: b.verified, n: i + 1, left: side(b.left), right: side(b.right) }))
}
