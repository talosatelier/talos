// How what is in a design is called and written on the page. Its figures, with where they come from, are in facts.ts.

import { idioma, numero, t } from '../idioma/idioma.ts'
import { voltsLabel } from './lines.ts'
import { plain } from './quoted.ts'
import { splitPin } from './read.ts'
import { pinAt, type Indexed } from './related.ts'
import type { Words } from './scheme.ts'
import type { Function, Pin, Selection, Text } from './types.ts'

/** As it was written, for `Said`, which paints its code. */
export const written = (x: Text): string => x[idioma()]
/** For a name, or wherever only text goes. */
export const say = (x: Text): string => plain(written(x))
export const functionName = (f: Function): string => t(`electronics.fn.${f}`)
export const words = (): Words => ({ say, fn: (f) => t(`electronics.short.${f}`) })

export const componentName = (x: Indexed, id: string): string => { const c = x.components.get(id); return c ? say(c.label) : id }
/** «Knee board · J2.1 CAN_H». */
export function pinName(x: Indexed, full: string): string {
  const { component, pin } = splitPin(full)
  const p = pinAt(x, full)
  return `${componentName(x, component)} · ${pin}${p && p.name !== pin.slice(pin.lastIndexOf('.') + 1) ? ` ${p.name}` : ''}`
}
/** In a sentence. A wire, from one end to the other: what the file calls it says nothing to whoever has not written it. On a button, `Named`. */
export function selectionName(x: Indexed, s: Selection): string {
  if (s.kind === 'component') return componentName(x, s.id)
  if (s.kind === 'pin') return pinName(x, s.id)
  const w = s.kind === 'wire' ? x.wires.get(s.id) : undefined
  if (w) return `${pinName(x, w.from)} ${t('electronics.wire.to', { to: pinName(x, w.to) })}`
  return s.kind === 'net' ? x.nets.get(s.id)?.name ?? s.id : s.id
}
/** What is under the pointer in the 3D: of a connector on whose ways it is not known which one it is, its name. */
export const pointedName = (x: Indexed, s: Selection & { connector?: string }): string => (s.connector === undefined ? selectionName(x, s) : `${selectionName(x, s)} · ${s.connector}`)
/** For a layer: what is written on the labels, and the figure if that is another thing. */
export function voltageName(v: number | null, ofBattery: boolean): string {
  const label = voltsLabel(v, ofBattery)
  return label === null ? t('electronics.layers.unknown') : label === 'VBAT' ? `VBAT · ${t('electronics.unit.v', { n: numero(v!) })}` : label
}

/** What an alternate of a pin is for, by how makers name them: `TIM1_CH1`, `ADC2_IN3`, `LPUART1_TX`. What is not known is a digital pin. */
export function functionOf(alternate: string): Function {
  const a = alternate.toUpperCase()
  if (/^(ADC|DAC|COMP|OPAMP|AIN|A\d)/.test(a)) return 'analog'
  if (/^(LP)?US?ART|^(TXD|RXD|TX|RX)\d*$/.test(a)) return 'uart'
  if (/^I2C|^SDA|^SCL\d*$/.test(a)) return 'i2c'
  if (/^(Q|QUAD)?SPI|^I2S|^(MOSI|MISO|SCLK|SCK|CS|CE\d)/.test(a)) return 'spi'
  if (/^(FD)?CAN/.test(a)) return 'can'
  if (/^USB|^UCPD/.test(a)) return 'usb'
  if (/^(LP|HR)?TIM|^PWM/.test(a)) return 'pwm'
  if (/^(SYS|SWD|SWCLK|SWO|JT|NRST|BOOT|RESET|TRACE|RCC|RTC)/.test(a)) return 'control'
  return 'gpio'
}
export const alternatesOf = (p: Pin): { text: string; fn: Function }[] => p.alternates.map((text) => ({ text, fn: functionOf(text) }))
