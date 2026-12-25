// How what is in a design is called and written on the page: the functions, the figures with their origin, and what is assumed.

import { idioma, numero, t } from '../idioma/idioma.ts'
import { voltsLabel } from './lines.ts'
import { splitPin } from './read.ts'
import { pinAt, type Indexed } from './related.ts'
import type { Words } from './scheme.ts'
import type { Component, Figure, Function, Part, Pin, Selection, Text } from './types.ts'

export const say = (x: Text): string => x[idioma()]
export const functionName = (f: Function): string => t(`electronics.fn.${f}`)
export const words = (): Words => ({ say, fn: (f) => t(`electronics.short.${f}`) })

export const componentName = (x: Indexed, id: string): string => { const c = x.components.get(id); return c ? say(c.label) : id }
/** «Knee board · J2.1 CAN_H». */
export function pinName(x: Indexed, full: string): string {
  const { component, pin } = splitPin(full)
  const p = pinAt(x, full)
  return `${componentName(x, component)} · ${pin}${p && p.name !== pin.slice(pin.lastIndexOf('.') + 1) ? ` ${p.name}` : ''}`
}
export function selectionName(x: Indexed, s: Selection): string {
  if (s.kind === 'component') return componentName(x, s.id)
  if (s.kind === 'pin') return pinName(x, s.id)
  return s.kind === 'net' ? x.nets.get(s.id)?.name ?? s.id : s.id
}
/** For a layer: what is written on the labels, and the figure if that is another thing. */
export function voltageName(v: number | null, battery: ReadonlySet<number>): string {
  const label = voltsLabel(v, battery)
  return label === null ? t('electronics.layers.unknown') : label === 'VBAT' ? `VBAT · ${t('electronics.unit.v', { n: numero(v!) })}` : label
}

export const FIGURES = ['supply_min_v', 'supply_max_v', 'supply_abs_max_v', 'typical_a', 'max_a'] as const
export type FigureName = (typeof FIGURES)[number]
export const written = (name: FigureName, f: Figure): string => (f.value === null ? t('electronics.card.notKnown') : t(name.endsWith('_v') ? 'electronics.unit.v' : 'electronics.unit.a', { n: numero(f.value, 3) }))

export interface Assumed { part: Part; figures: FigureName[]; pins: boolean }
/** The parts of the design with something its author supposes: it is said on the page, always in sight. */
export function assumedIn(components: readonly Component[], parts: Readonly<Record<string, Part>>): Assumed[] {
  return [...new Set(components.map((c) => c.part))].map((id) => parts[id]!).map((part) => ({
    part, figures: FIGURES.filter((f) => part.electrical[f].origin === 'assumed'), pins: part.pins.some((p) => p.origin === 'assumed'),
  })).filter((a) => a.figures.length > 0 || a.pins)
}
export function assumedText(a: Assumed): string {
  const what = [...a.figures.map((f) => `${t(`electronics.figure.${f}`)}, ${written(f, a.part.electrical[f])}`), ...(a.pins ? [t('electronics.assumed.pins')] : [])]
  return t('electronics.assumed.part', { kind: t(`electronics.part.${a.part.kind}`), part: a.part.name, figures: what.join('; ') })
}
/** One after the other; those of which only the order of the pins is assumed, together. */
export function assumedTexts(all: readonly Assumed[]): string[] {
  const pins = all.filter((a) => a.figures.length === 0)
  if (pins.length < 2) return all.map(assumedText)
  return [...all.filter((a) => a.figures.length > 0).map(assumedText), t('electronics.assumed.onlyPins', { parts: pins.map((a) => t('electronics.quoted', { name: a.part.name })).join(', ') })]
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
