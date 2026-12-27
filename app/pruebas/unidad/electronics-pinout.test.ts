// What a pinout draws and how things are called, with the parts of the made-up leg.
import assert from 'node:assert/strict'
import test from 'node:test'
import { assumedIn, assumedText, assumedTexts } from '../../src/electronics/facts.ts'
import { functionOf } from '../../src/electronics/names.ts'
import { banksOf } from '../../src/electronics/pinout.ts'
import type { Part, Pin } from '../../src/electronics/types.ts'
import { openedOf } from '../electronics-design.mjs'

const { design, parts } = openedOf()
const mcu = parts['moteus-c1']!.devices.find((d) => d.name.startsWith('STM32'))!

test('the banks of a board are those of its part, in their order; what is not verified is said', () => {
  const pi = Object.values(parts).find((p) => p.kind === 'sbc')!
  const banks = banksOf(pi, null)
  assert.deepEqual(banks.map((b) => [b.left.map((p) => p.pin.id), b.right.map((p) => p.pin.id), b.verified]), pi.banks.map((b) => [b.left, b.right, b.verified]))
})

test('a chip: all its pins once, in banks of two sides, and never said to be where they are', () => {
  const banks = banksOf(parts['moteus-c1']!, mcu)
  assert.deepEqual(banks.flatMap((b) => [...b.left, ...b.right].map((p) => p.pin.id)), mcu.pins.map((p) => p.id))
  assert.ok(banks.every((b, i) => !b.verified && b.n === i + 1 && b.left.length <= 14 && b.left.length - b.right.length <= 1 && b.left.length >= b.right.length))
})

test('of the alternates, first what the pin does here and then one of each kind; those left out are counted', () => {
  const pin = (alternates: string[], fn: Pin['function']): Pin => ({ ...mcu.pins[0]!, id: 'U1.PA7', name: 'PA7', function: fn, alternates })
  const one = (p: Pin, most?: number) => banksOf({ ...parts['moteus-c1'], devices: [] } as unknown as Part, { ...mcu, pins: [p] }, most)[0]!.left[0]!
  const all = ['PA7', 'ADC2_EXTI7', 'ADC2_IN4', 'COMP2_INP', 'TIM3_CH2', 'SPI1_MOSI', 'I2S1_SD']
  assert.deepEqual([one(pin(all, 'spi')).also.map((a) => a.text), one(pin(all, 'spi')).more], [['SPI1_MOSI', 'TIM3_CH2'], 4])
  assert.deepEqual(one(pin(all, 'analog')).also.map((a) => a.text), ['ADC2_IN4', 'SPI1_MOSI'])
  assert.deepEqual([one(pin(all, 'spi'), 1).also.length, one(pin(all, 'spi'), 1).more], [1, 5])
  assert.deepEqual([one(pin(['PA7'], 'gpio')).also, one(pin(['PA7'], 'gpio')).more], [[], 0], 'what it is called is not said twice')
})

test('what an alternate is for, by its name', () => {
  for (const [name, fn] of [['TIM1_CH1', 'pwm'], ['LPUART1_TX', 'uart'], ['FDCAN2_RX', 'can'], ['I2C1_SDA', 'i2c'], ['SPI3_SCK', 'spi'], ['ADC12_IN3', 'analog'], ['USB_DP', 'usb'], ['SYS_SWDIO', 'control'], ['Something new', 'gpio']] as const) assert.equal(functionOf(name), fn, name)
})

test('what is assumed in a design is said part by part, with its figures, and once for each part', () => {
  const said = assumedIn(design.components, parts)
  const motor = said.filter((a) => a.part.kind === 'motor')
  assert.equal(motor.length, 1)
  assert.match(assumedText(motor[0]!), /^motor «Brushless motor, 60 mm» \(3 cifras de sus pines; el orden de sus pines\)$/)
  for (const a of said) assert.ok(a.pins || a.figures.every((f) => ['assumed', 'not_read'].includes(f.figure.origin)))
  const sure = Object.fromEntries(Object.entries(parts).map(([k, p]) => [k, { ...p, pins: p.pins.map(({ figures_from: _, ...q }) => ({ ...q, origin: 'datasheet' as const })), devices: p.devices.map((d) => ({ ...d, pins: d.pins.map(({ figures_from: _, ...q }) => q) })), electrical: Object.fromEntries(Object.entries(p.electrical).map(([f, v]) => [f, v !== null && typeof v === 'object' && !Array.isArray(v) ? { ...v, origin: 'datasheet' } : v])) } as unknown as Part]))
  assert.deepEqual(assumedIn(design.components, sure), [])
  assert.equal(assumedTexts([{ ...motor[0]!, figures: [], pins: false, notRead: 3 }, { ...motor[0]!, figures: [], pins: false, notRead: 3 }]).length, 2, 'only those of which the order of the pins is all there is go together')
  const plug = (name: string) => ({ ...motor[0]!, part: { ...motor[0]!.part, name }, figures: [], pinFigures: 0 })
  assert.deepEqual(assumedTexts([plug('XT30'), motor[0]!, plug('GH')]), [assumedText(motor[0]!), 'el orden de los pines de «XT30», «GH»'])
})
