// What is said of a part and of what it is set to: each figure with where it comes from, and what is assumed or nobody has looked at.

import { numero, t } from '../idioma/idioma.ts'
import { say } from './names.ts'
import type { Check, Component, Figure, Part, Pin, PinFigure, Source, Text } from './types.ts'

// ------------------------------------------------------------------------------------------------ where it comes from
/**
 * The document it comes from, its revision and where in it. `whose`: null, the part does not say if it is of its maker. `missing`: what a
 * citation has and this one does not, if the figure is what the document says.
 */
export interface Citation { text: string; whose: 'maker' | 'other' | null; missing: ('whose' | 'revision' | 'at')[] }
const sourceOf = (part: Part, id: string | undefined): Source | undefined => (id === undefined ? undefined : part.sources.find((s) => s.id === id))
/** Of a figure or a pin; null, it does not say which one. */
export function citationOf(part: Part, x: Pick<Figure, 'origin' | 'source' | 'at'>): Citation | null {
  const s = sourceOf(part, x.source)
  if (!s) return null
  const lacks = { whose: !s.kind, revision: !s.revision, at: !x.at }
  return { text: [s.title, s.revision, x.at].filter(Boolean).join(' · '), whose: s.kind ?? null, missing: x.origin === 'source' ? (['whose', 'revision', 'at'] as const).filter((k) => lacks[k]) : [] }
}

// ------------------------------------------------------------------------------------------------ the figures
const FIGURES = ['supply_min_v', 'supply_max_v', 'supply_abs_max_v', 'typical_a', 'max_a'] as const
const ROWS = { supply_min_v: 'electronics.card.supplyMin', supply_max_v: 'electronics.card.supplyMax', supply_abs_max_v: 'electronics.card.absolute', typical_a: 'electronics.card.typical', max_a: 'electronics.card.max' } as const satisfies Record<(typeof FIGURES)[number], string>

/** A figure of a part, with words. */
export interface Stated {
  key: string
  /** What its row is called, and what it is called in a sentence. */
  name: string
  short: string
  /** With its unit; null, it is not known. */
  value: string | null
  figure: Figure
}
function inUnit({ value }: Figure, unit: 'v' | 'a'): string | null {
  if (value === null) return null
  // What a board takes for itself may be a fraction of a milliampere: it is not «0 A».
  return unit === 'a' && value !== 0 && Math.abs(value) < 0.01 ? t('electronics.unit.ma', { n: numero(value * 1000, 3) }) : t(`electronics.unit.${unit}`, { n: numero(value, 3) })
}
/** All those of a part: the five every one has, what it lets through when it is hot, what charges it, that of a regulator, and those that several pins share. */
export function figuresOf(part: Part): Stated[] {
  const e = part.electrical
  const all: Stated[] = FIGURES.map((k) => ({ key: k, name: t(ROWS[k]), short: t(`electronics.figure.${k}`), value: inUnit(e[k], k.endsWith('_v') ? 'v' : 'a'), figure: e[k] }))
  for (const { temp_c, value, ...from } of e.max_a_at ?? []) {
    const [figure, temp] = [{ value, origin: from.source === undefined ? 'assumed' : 'source', ...from } satisfies Figure, numero(temp_c, 1)]
    all.push({ key: `max_a:${temp_c}`, name: t('electronics.card.maxAt', { temp }), short: t('electronics.figure.maxAt', { temp }), value: inUnit(figure, 'a'), figure })
  }
  if (e.max_charge_a) all.push({ key: 'max_charge_a', name: t('electronics.card.maxCharge'), short: t('electronics.figure.maxCharge'), value: inUnit(e.max_charge_a, 'a'), figure: e.max_charge_a })
  if (e.efficiency) all.push({ key: 'efficiency', name: t('electronics.card.efficiency'), short: t('electronics.figure.efficiency'), value: e.efficiency.value === null ? null : t('electronics.look.percent', { n: numero(e.efficiency.value * 100, 1) }), figure: e.efficiency })
  for (const l of part.shared_limits ?? []) {
    const shared = { name: say(l.name) }
    all.push({ key: l.id, name: t('electronics.card.shared', shared), short: t('electronics.figure.shared', shared), value: inUnit(l.max_a, 'a'), figure: l.max_a })
    if (l.raised) {
      const raised = { ...shared, setting: l.raised.setting }
      all.push({ key: `${l.id}:raised`, name: t('electronics.card.shared.raised', raised), short: t('electronics.figure.shared.raised', raised), value: inUnit(l.raised.max_a, 'a'), figure: l.raised.max_a })
    }
  }
  return all
}

const OF_A_PIN = { level_v: ['electronics.card.level', 'v'], max_v: ['electronics.card.maxVolts', 'v'], abs_max_v: ['electronics.card.absolute', 'v'], max_a: ['electronics.card.maxAmps', 'a'], peak_a: ['electronics.card.peakAmps', 'a'] } as const satisfies Partial<Record<PinFigure, readonly [string, 'v' | 'a']>>
/**
 * What `level_v` is of this pin (contracts/electronics): what it gives if it is `power_out`, what it goes at if it takes it, and the high
 * level of a signal. Of the rest, such as a ground, a supply that gives or takes, or what is not a one or a zero, only its voltage.
 */
function levelName({ type, function: fn }: Pick<Pin, 'type' | 'function'>): 'electronics.card.level' | 'electronics.card.level.gives' | 'electronics.card.level.takes' | 'electronics.card.level.high' {
  if (fn === 'ground') return 'electronics.card.level'
  if (type === 'power_out') return 'electronics.card.level.gives'
  if (type === 'power_in' || (type === 'in' && fn === 'power')) return 'electronics.card.level.takes'
  return type === 'passive' || type === 'not_connected' || fn === 'power' || fn === 'analog' || fn === 'phase' ? 'electronics.card.level' : 'electronics.card.level.high'
}
/** How it behaves, in words. A ground may be written as one that takes a supply, and a supply that gives or takes, as `bidir`: said so, it would mislead. */
export function pinDoes({ type, function: fn }: Pick<Pin, 'type' | 'function'>): string {
  if (type !== 'not_connected' && fn === 'ground') return t('electronics.pinType.ground')
  return t(type === 'bidir' && fn === 'power' ? 'electronics.pinType.power_bidir' : `electronics.pinType.${type}`)
}

export interface StatedOfPin { key: PinFigure; name: string; value: string | null; from: Omit<Figure, 'value'> | null }
/** Those of a pin: the ones it has, and the ones of which it is said that nobody knows them. `from`: null, it comes from where the pin does. */
export function figuresOfPin(pin: Pin): StatedOfPin[] {
  return (Object.keys(OF_A_PIN) as (keyof typeof OF_A_PIN)[]).flatMap((key) => {
    const [value, from, [name, unit]] = [pin[key] ?? null, pin.figures_from?.[key] ?? null, OF_A_PIN[key]]
    // Only when it is said what breaks it, or that nobody publishes it, is it known that the other one is what it takes in use.
    const called = key === 'max_v' && (typeof pin.abs_max_v === 'number' || pin.figures_from?.abs_max_v?.origin === 'not_published') ? 'electronics.card.inUse' : key === 'level_v' ? levelName(pin) : name
    return value === null && from === null ? [] : [{ key, name: t(called), value: value === null ? null : t(`electronics.unit.${unit}`, { n: numero(value, 3) }), from }]
  })
}

/** The termination of its CAN bus the part has, if it says where that comes from: a thing of its document, and not of the design. */
function terminationOf({ electrical: { can_termination: has, can_termination_from: from } }: Part): Stated[] {
  if (!from) return []
  const name = t('electronics.card.termination')
  return [{ key: 'can_termination', name, short: t('electronics.figure.termination'), value: has === null ? null : t(`electronics.card.termination.${has}`), figure: { value: null, ...from } }]
}
/** Whether it cuts by itself, the same. */
function cutsOf({ electrical: { cuts_itself: cuts, cuts_itself_from: from } }: Part): Stated[] {
  if (!from) return []
  const name = t('electronics.card.cutsItself')
  return [{ key: 'cuts_itself', name, short: t('electronics.figure.cutsItself'), value: cuts === undefined ? null : t(cuts ? 'electronics.card.yes' : 'electronics.card.no'), figure: { value: null, ...from } }]
}
/** With which pins a contact joins this one, in each of its positions. Empty if its part says none. */
export const positionsOf = (part: Part, pin: string): string =>
  part.links.filter((l) => l.position !== undefined && l.pins.includes(pin)).map((l) => {
    const pins = l.pins.filter((p) => p !== pin).join(', ')
    return l.position === 'rest' ? t('electronics.card.position.rest', { pins }) : t('electronics.card.position.at', { position: l.position!, pins })
  }).join('; ')
/** The text of a part gives figures and does not say where they come from. A number in a name, as in «I2C», is not one. */
export const uncited = (part: Part): boolean => part.summary_from === undefined && /(^|[^\p{L}\p{N}])\p{N}/u.test(say(part.summary))

// ------------------------------------------------------------------------------------------------ what is assumed
export interface Assumed {
  part: Part
  figures: Stated[]
  /** Some of its pins are assumed. */
  pins: boolean
  /** How many of its pins nobody has read, and how many are of a source that is not of the maker. */
  notRead: number
  notOfMaker: number
  /** How many figures of its pins, with a document of their own, are assumed or not of the maker. */
  pinFigures: number
}
const notOfMaker = (part: Part, f: Pick<Figure, 'origin' | 'source'>): boolean => f.origin === 'source' && sourceOf(part, f.source)?.kind === 'other'
/** The parts of the design with something its author supposes, nobody has read or its maker does not say: it is said always in sight. */
export function assumedIn(components: readonly Component[], parts: Readonly<Record<string, Part>>): Assumed[] {
  return [...new Set(components.map((c) => c.part))].map((id) => parts[id]!).map((part) => ({ part, all: [...part.pins, ...part.devices.flatMap((d) => d.pins)] })).map(({ part, all }) => ({
    part, figures: [...figuresOf(part), ...terminationOf(part), ...cutsOf(part)].filter(({ figure: f }) => f.origin === 'assumed' || f.origin === 'not_read' || notOfMaker(part, f)),
    pins: all.some((p) => p.origin === 'assumed'), notRead: all.filter((p) => p.origin === 'not_read').length, notOfMaker: all.filter((p) => notOfMaker(part, p)).length,
    pinFigures: all.flatMap((p) => Object.values(p.figures_from ?? {})).filter((f) => f.origin === 'assumed' || notOfMaker(part, f)).length,
  })).filter((a) => a.figures.length > 0 || a.pinFigures > 0 || a.pins || a.notRead > 0 || a.notOfMaker > 0)
}
function assumedFigure(part: Part, { short, value, figure }: Stated): string {
  if (figure.origin === 'not_read') return t('electronics.assumed.notRead', { figure: short })
  const said = `${short}, ${value ?? t('electronics.card.notKnown')}`
  return notOfMaker(part, figure) ? t('electronics.assumed.notOfMaker', { figure: said }) : said
}
export function assumedText(a: Assumed): string {
  const what = [...a.figures.map((f) => assumedFigure(a.part, f)), 
    ...(a.pinFigures > 0 ? [t('electronics.assumed.pinFigures', { n: a.pinFigures })] : []), ...(a.pins ? [t('electronics.assumed.pins')] : []), ...(a.notRead > 0 ? [t('electronics.assumed.pins.notRead', { n: a.notRead })] : []),
    ...(a.notOfMaker > 0 ? [t('electronics.assumed.pins.notOfMaker', { n: a.notOfMaker })] : []),
  ]
  return t('electronics.assumed.part', { kind: t(`electronics.part.${a.part.kind}`), part: a.part.name, figures: what.join('; ') })
}
/** One after the other; those of which only the order of the pins is assumed, together. */
export function assumedTexts(all: readonly Assumed[]): string[] {
  const onlyOrder = (a: Assumed) => a.figures.length === 0 && a.pinFigures === 0 && a.notRead === 0 && a.notOfMaker === 0
  const pins = all.filter(onlyOrder)
  if (pins.length < 2) return all.map(assumedText)
  return [...all.filter((a) => !onlyOrder(a)).map(assumedText), t('electronics.assumed.onlyPins', { parts: pins.map((a) => t('electronics.quoted', { name: a.part.name })).join(', ') })]
}

// ------------------------------------------------------------------------------------------------ what it is set to
const SETTINGS = ['can_id', 'servo_id', 'i2c_address', 'baud', 'max_power_w', 'max_a', 'max_phase_a'] as const
export interface Setting {
  key: string
  name: string
  value: string
  /** TALOS does nothing with it: it may be a slip of whoever wrote it. */
  unused: boolean
}
const settingText = (v: number | boolean | string): string => (typeof v === 'number' ? numero(v, 6) : typeof v === 'boolean' ? t(v ? 'electronics.card.setting.on' : 'electronics.card.setting.off') : v)
/** What one of the design is set to. Its termination has a row of its own, if its part lets it be put on. */
export function settingsOf(part: Part, { settings }: Component): Setting[] {
  const has = (k: string) => Object.hasOwn(settings, k)
  const known: Setting[] = SETTINGS.filter(has).map((key) => {
    const v = settings[key]!
    return { key, name: t(`electronics.card.setting.${key}`), value: key === 'i2c_address' && typeof v === 'number' ? `0x${v.toString(16)}` : settingText(v), unused: false }
  })
  const switches: Setting[] = (part.own_switches ?? []).map(({ id }) => {
    const v = has(id) ? settings[id] : undefined
    return { key: id, name: t('electronics.card.setting.ownSwitch', { id }), value: t(v === true ? 'electronics.card.setting.closed' : v === false ? 'electronics.card.setting.open' : 'electronics.card.termination.unsaid'), unused: false }
  })
  const raises = new Set((part.shared_limits ?? []).flatMap((l) => (l.raised ? [l.raised.setting] : [])))
  const said = new Set<string>([...SETTINGS, ...switches.map((s) => s.key), ...(part.electrical.can_termination === 'selectable' ? ['can_termination'] : [])])
  return [...known, ...switches, ...Object.keys(settings).filter((k) => !said.has(k)).map((key) => ({ key, name: key, value: settingText(settings[key]!), unused: !raises.has(key) }))]
}

/** Of what nobody looks at, what may burn, break or not stop: the harm of each, in one line. */
export const dangersOf = (check: Check): Text[] => check.not_checked.flatMap((n) => n.danger ?? [])
