// What the card and the band say of a part and of what it is set to: where each figure comes from, and what nobody uses or has looked at.
import assert from 'node:assert/strict'
import test from 'node:test'
import { assumedIn, assumedText, citationOf, figuresOf, figuresOfPin, pinDoes, settingsOf, type Stated } from '../../src/electronics/facts.ts'
import { readOpened } from '../../src/electronics/read.ts'
import type { Component, Part } from '../../src/electronics/types.ts'
import { openedOf, partOf } from '../electronics-design.mjs'
import { t } from '../../src/idioma/idioma.ts'

const SOURCES = [
  { id: 'sheet', title: 'Datasheet of the board', url: 'https://maker.example/sheet.pdf', read: '2026-12-25', revision: 'Rev. 7.0', kind: 'maker' as const },
  { id: 'shop', title: 'Page of a shop', url: 'https://shop.example/battery', read: '2026-12-25', kind: 'other' as const },
  { id: 'old', title: 'Drawing', url: 'https://maker.example/old', read: '2026-12-25' },
]
const board = (changes: Partial<Part> = {}, electrical: Partial<Part['electrical']> = {}): Part => {
  const p = partOf('moteus-c1') as Part
  return { ...p, sources: SOURCES, electrical: { ...p.electrical, ...electrical }, ...changes }
}
const component = (settings: Component['settings'], part = 'moteus-c1'): Component => ({ id: 'hip', part, label: { en: 'Hip', es: 'Cadera' }, position_mm: [0, 0, 0], rotation: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], body: null, settings })
const line = (s: Stated) => [s.name, s.value]

test('a figure says its document, its revision and where in it; if the document is not of the maker, in words', () => {
  const p = board()
  assert.deepEqual(citationOf(p, { origin: 'source', source: 'sheet', at: 'p. 12, table 4' }), { text: 'Datasheet of the board · Rev. 7.0 · p. 12, table 4', whose: 'maker', missing: [] })
  assert.deepEqual(citationOf(p, { origin: 'source', source: 'shop' }), { text: 'Page of a shop', whose: 'other', missing: ['revision', 'at'] })
  assert.deepEqual(citationOf(p, { origin: 'source', source: 'old' }), { text: 'Drawing', whose: null, missing: ['whose', 'revision', 'at'] })
  // What is assumed may say what it was worked out from.
  assert.deepEqual(citationOf(p, { origin: 'assumed', source: 'old', at: 'p. 3' }), { text: 'Drawing · p. 3', whose: null, missing: [] })
  assert.equal(citationOf(p, { origin: 'source' }), null)
  assert.equal(citationOf(p, { origin: 'source', source: 'gone' }), null)
})

test('the mark of a figure with a source does not say that it is of the maker', () => {
  assert.equal(t('electronics.origin.source'), 'con fuente')
  assert.doesNotMatch(t('electronics.origin.source.long'), /fabricante/)
})

test('the figures of a part: the five of all of them, that of a regulator and those that several pins share', () => {
  const max = (value: number) => ({ value, origin: 'source' as const, source: 'sheet' })
  const p = board({ shared_limits: [{ id: 'usb', name: { en: 'the four USB', es: 'los cuatro USB' }, pins: ['J1.1', 'J1.2'], max_a: max(0.6), raised: { setting: 'usb_max', max_a: max(1.6) } }] }, { efficiency: { value: 0.9, origin: 'assumed' } })
  assert.equal(figuresOf(board()).length, 5)
  assert.deepEqual(figuresOf(p).slice(5).map(line), [['Rendimiento', '90 %'], ['Corriente máxima entre los cuatro USB', '0,6 A'], ['Corriente máxima entre los cuatro USB, con «usb_max»', '1,6 A']])
  assert.deepEqual(figuresOf(board({}, { max_charge_a: { value: 2.6, origin: 'measured' } })).filter((f) => f.key === 'max_charge_a').map((f) => [f.name, f.value]), [['Corriente máxima de carga', '2,6 A']])
  assert.deepEqual(figuresOf(board({}, { typical_a: { value: 0.0002, origin: 'assumed' }, max_a: { value: 0, origin: 'assumed' } })).slice(3, 5).map(line), [['Corriente normal', '0,2 mA'], ['Corriente máxima', '0 A']], 'a very small one is not nothing')
  assert.equal(figuresOf(board({}, { max_a: { value: null, origin: 'not_published' } })).find((s) => s.key === 'max_a')!.value, null)
})

test('what is set and nobody knows is shown with its key as it is, and it is said that TALOS does not use it', () => {
  const part = board()
  const said = (settings: Component['settings'], p = part) => settingsOf(p, component(settings)).map((s) => [s.name, s.value, s.unused])
  assert.deepEqual(said({ can_id: 3, i2c_address: 74, max_phase_a: 12.5 }), [['Identificador CAN', '3', false], ['Dirección I2C', '0x4a', false], ['Corriente máxima de cada fase (A)', '12,5', false]])
  assert.deepEqual(said({ speed_mode: 'fast', maxA: 3, boost: true }), [['speed_mode', 'fast', true], ['maxA', '3', true], ['boost', 'encendido', true]])
  // Its termination has a row of its own; on a part that has none to put on, it is one of those nobody uses.
  assert.equal(part.electrical.can_termination, 'none')
  assert.deepEqual(said({ can_termination: true }), [['can_termination', 'encendido', true]])
  assert.deepEqual(said({ can_termination: true }, board({}, { can_termination: 'selectable' })), [])
})

test('the switch of the part itself: open, closed or nobody says; what raises a limit is used', () => {
  const p = board({ own_switches: [{ id: 'SW1', pins: ['J1.1', 'J1.2'] }], shared_limits: [{ id: 'usb', name: { en: 'USB', es: 'USB' }, pins: ['J1.1'], max_a: { value: 1, origin: 'assumed' }, raised: { setting: 'usb_max', max_a: { value: 2, origin: 'assumed' } } }] })
  const said = (settings: Component['settings']) => settingsOf(p, component(settings)).map((s) => [s.name, s.value, s.unused])
  assert.deepEqual(said({ SW1: false }), [['Interruptor propio «SW1»', 'abierto', false]])
  assert.deepEqual(said({ SW1: true, usb_max: true }), [['Interruptor propio «SW1»', 'cerrado', false], ['usb_max', 'encendido', false]])
  assert.deepEqual(said({}), [['Interruptor propio «SW1»', 'el diseño no lo dice', false]])
})

test('the band counts what nobody has read, what is not of the maker and the pins of a chip that are assumed', () => {
  const only = (p: Part) => assumedIn([component({})], { 'moteus-c1': p })
  const sure = (value: number | null) => ({ value, origin: 'source' as const, source: 'sheet' })
  const clean = { supply_min_v: sure(10), supply_max_v: sure(51), supply_abs_max_v: sure(54), typical_a: sure(1), max_a: sure(14) }
  const pins = (all: Part['pins'], origin: 'source' | 'assumed') => all.map(({ figures_from: _, ...q }) => ({ ...q, origin, source: 'sheet' }))
  const base = board({}, clean)
  const certain = { ...base, pins: pins(base.pins, 'source'), devices: base.devices.map((d) => ({ ...d, pins: pins(d.pins, 'source') })) }
  assert.deepEqual(only(certain), [])
  const name = certain.name
  const of = (electrical: Partial<Part['electrical']>) => assumedText(only({ ...certain, electrical: { ...certain.electrical, ...electrical } })[0]!)
  assert.ok(of({ supply_abs_max_v: { value: null, origin: 'not_read' } }).endsWith(`«${name}» (voltaje que lo estropea, sin leer)`))
  assert.ok(of({ max_a: { value: 130, origin: 'source', source: 'shop' } }).endsWith(`«${name}» (corriente máxima, 130 A, y no es del fabricante)`))
  assert.ok(of({ max_a: { value: 20, origin: 'assumed' } }).endsWith(`«${name}» (corriente máxima, 20 A)`))
  assert.equal(only({ ...certain, electrical: { ...certain.electrical, max_a: { value: null, origin: 'not_published' } } }).length, 0)
  assert.equal(only({ ...certain, devices: certain.devices.map((d) => ({ ...d, pins: pins(d.pins, 'assumed') })) })[0]!.pins, true)
  // Its pins, by the same measure as its figures.
  const [one, two, ...rest] = certain.pins
  const said = (all: Part['pins']) => only({ ...certain, pins: all }).map(assumedText)
  assert.ok(said([{ ...one!, origin: 'not_read' }, ...certain.pins.slice(1)])[0]!.endsWith(`«${name}» (1 pin sin leer)`))
  assert.ok(said([{ ...one!, source: 'shop' }, { ...two!, source: 'shop' }, ...rest])[0]!.endsWith(`«${name}» (2 pines de una fuente que no es del fabricante)`))
  assert.deepEqual(said([{ ...one!, origin: 'not_published' }, ...certain.pins.slice(1)]), [])
})

test('each figure of a pin says where it comes from, if it is not where the pin does; a peak is called a peak', () => {
  const { figures_from: _, abs_max_v: __, peak_a: ___, ...plain } = board().pins[0]!
  const pin: Part['pins'][number] = { ...plain, level_v: null, max_v: 51, max_a: null }
  const from = { max_a: { origin: 'not_published' as const, note: 'Only the peak' }, peak_a: { origin: 'source' as const, source: 'sheet', at: 'p. 3' } }
  assert.deepEqual(figuresOfPin(pin), [{ key: 'max_v', name: 'Aguanta hasta', value: '51 V', from: null }])
  assert.deepEqual(figuresOfPin({ ...pin, peak_a: 20, figures_from: from }), [
    { key: 'max_v', name: 'Aguanta hasta', value: '51 V', from: null }, { key: 'max_a', name: 'Corriente máxima', value: null, from: from.max_a },
    { key: 'peak_a', name: 'Corriente de pico, un momento', value: '20 A', from: from.peak_a },
  ])
})

test('the voltage of a pin is called by what the contract says it is of that pin: only the one that gives it, gives it', () => {
  const { figures_from: _, abs_max_v: __, peak_a: ___, ...plain } = board().pins[0]!
  type Pin = Part['pins'][number]
  const name = (type: Pin['type'], fn: Pin['function'], level_v = 3.3) => figuresOfPin({ ...plain, max_v: null, max_a: null, type, function: fn, level_v }).map((f) => f.name).join()
  assert.equal(name('power_out', 'power'), 'Voltaje que da')
  assert.deepEqual([name('power_in', 'power'), name('power_in', 'power', -12), name('in', 'power')], Array(3).fill('Voltaje al que va'))
  // One that does the two, one of which nobody says it, a ground and what is not a one or a zero.
  assert.deepEqual([name('bidir', 'power'), name('passive', 'power'), name('passive', 'usb'), name('power_in', 'ground', 0), name('passive', 'ground', 0), name('out', 'analog'), name('bidir', 'analog'), name('out', 'phase')], Array(8).fill('Su voltaje'))
  // Of a signal, it is that of its 1.
  assert.deepEqual([name('out', 'uart'), name('in', 'spi'), name('bidir', 'gpio'), name('open_drain', 'i2c')], Array(4).fill('Voltaje de su nivel alto'))
})

test('what a pin does is said by its type, and by what it is when its type alone would mislead', () => {
  type Pin = Part['pins'][number]
  const does = (type: Pin['type'], fn: Pin['function']) => pinDoes({ type, function: fn })
  assert.deepEqual([does('power_in', 'power'), does('power_out', 'power'), does('bidir', 'gpio'), does('passive', 'phase')], ['recibe alimentación', 'da alimentación', 'entrada y salida', 'pasivo'])
  assert.deepEqual([does('power_in', 'ground'), does('passive', 'ground')], Array(2).fill('por ella vuelve la corriente'), 'a ground is no supply that it takes')
  assert.equal(does('bidir', 'power'), 'da o recibe alimentación')
  assert.equal(does('not_connected', 'ground'), 'sin conectar por dentro')
})

test('what a pin takes in use is not what breaks it: with both, each one has its name', () => {
  const { figures_from: _, abs_max_v: __, peak_a: ___, ...plain } = board().pins[0]!
  const pin: Part['pins'][number] = { ...plain, level_v: null, max_v: 50.4, max_a: null }
  const from = { origin: 'source' as const, source: 'sheet', at: 'p. 3' }
  assert.deepEqual(figuresOfPin({ ...pin, abs_max_v: 51, figures_from: { abs_max_v: from } }), [
    { key: 'max_v', name: 'En uso, hasta', value: '50,4 V', from: null }, { key: 'abs_max_v', name: 'Se estropea por encima de', value: '51 V', from },
  ])
  // Without it, or if nobody says it, it is not known which of the two its `max_v` is: it keeps the name it had.
  assert.deepEqual(figuresOfPin({ ...pin, abs_max_v: null }).map((f) => f.name), ['Aguanta hasta'])
  // Nobody publishes what breaks it, and that is written: then the other one is known to be of its use. Not so if nobody has read it.
  const why = 'The sheet of the chip gives two figures'
  assert.deepEqual(figuresOfPin({ ...pin, abs_max_v: null, figures_from: { abs_max_v: { origin: 'not_published', note: why } } }).map((f) => [f.name, f.value]), [['En uso, hasta', '50,4 V'], ['Se estropea por encima de', null]])
  assert.equal(figuresOfPin({ ...pin, abs_max_v: null, figures_from: { abs_max_v: { origin: 'not_read', note: why } } })[0]!.name, 'Aguanta hasta')
})

test('what a fuse lets through when it is hot goes under its rating; without a document, it is assumed', () => {
  const p = board({}, { max_a: { value: 30, origin: 'source', source: 'sheet' }, max_a_at: [{ temp_c: 20, value: 27, source: 'sheet', at: 'p. 3' }, { temp_c: 65, value: 23 }] })
  const rows = figuresOf(p).slice(4)
  assert.deepEqual(rows.map(line), [['Corriente máxima', '30 A'], ['Corriente máxima, con 20 °C alrededor', '27 A'], ['Corriente máxima, con 65 °C alrededor', '23 A']])
  assert.deepEqual(rows.slice(1).map((r) => r.figure), [{ value: 27, origin: 'source', source: 'sheet', at: 'p. 3' }, { value: 23, origin: 'assumed' }])
  assert.equal(new Set(rows.map((r) => r.key)).size, 3)
  assert.ok(assumedText(assumedIn([component({})], { 'moteus-c1': p })[0]!).includes('corriente máxima a 65 °C, 23 A'))
})

test('the band counts the figures of the pins that are assumed, though the pin itself is of the maker', () => {
  const sure = { value: 1, origin: 'source' as const, source: 'sheet' }
  const p = board({ pins: board().pins.slice(0, 2).map((q, i) => ({ ...q, origin: 'source' as const, source: 'sheet', figures_from: { max_v: { origin: i ? 'assumed' as const : 'source' as const, source: 'sheet', note: 'By eye' } } })), devices: [] },
    { supply_min_v: sure, supply_max_v: sure, supply_abs_max_v: sure, typical_a: sure, max_a: sure, can_termination_from: { origin: 'source', source: 'sheet' } })
  assert.deepEqual(assumedIn([component({})], { 'moteus-c1': p }).map((a) => [a.pinFigures, a.pins]), [[1, false]])
  assert.ok(assumedText(assumedIn([component({})], { 'moteus-c1': p })[0]!).endsWith('(1 cifra de sus pines)'))
})

test('what the contract says of a source is read; without it, nothing changes', () => {
  const o = openedOf() as unknown as { parts: Record<string, Part> }
  const p = o.parts['moteus-c1']!
  const at = 'p. 4, table 2'
  o.parts['moteus-c1'] = {
    ...p, sources: SOURCES, pins: p.pins.map((q) => ({ ...q, source: 'sheet', at, peak_a: 20, abs_max_v: 1000, condition: { en: 'Only so', es: 'Solo así' }, figures_from: { abs_max_v: { origin: 'source' as const, source: 'sheet', at }, peak_a: { origin: 'source' as const, source: 'sheet', at, condition: { en: 'Only so', es: 'Solo así' } } } })), links: p.links.map((l) => ({ ...l, one_way: true })), own_switches: [{ id: 'SW1', pins: ['J1.1', 'J1.2'] }],
    shared_limits: [{ id: 'usb', name: { en: 'USB', es: 'USB' }, pins: ['J1.1'], max_a: { value: 1, origin: 'source', source: 'sheet', at } }],
    electrical: { ...p.electrical, max_a: { value: 14, origin: 'source', source: 'sheet', at, condition: { en: 'At 20 °C', es: 'A 20 °C' } }, max_a_at: [{ temp_c: 20, value: 12, source: 'sheet', at }, { temp_c: 65, value: 10 }], linear: false, efficiency: { value: 0.9, origin: 'assumed' }, can_termination_from: { origin: 'source', source: 'sheet', at } },
    summary_from: [{ source: 'sheet', at }, { source: 'shop' }], conditions: [{ text: { en: 'Only so', es: 'Solo así' }, source: 'sheet', at }, { text: { en: 'And so', es: 'Y así' } }],
  }
  const read = readOpened(o).parts['moteus-c1']!
  const want = o.parts['moteus-c1']
  assert.deepEqual([read.sources, read.pins, read.links, read.own_switches, read.shared_limits, read.electrical, read.summary_from, read.conditions], [want.sources, want.pins, want.links, want.own_switches, want.shared_limits, want.electrical, want.summary_from, want.conditions])
  assert.equal('own_switches' in readOpened(openedOf()).parts['moteus-c1']!, false)
})
