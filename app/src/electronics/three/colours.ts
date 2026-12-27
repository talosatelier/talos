// What each function of a line is coloured with, the same in the four views of «Electronics»: the wires, the labels of the pinout and the
// lines of the schematic. Measured on the reference picture of the pinout; it has no RS485, servo nor phase, and gives GPIO and PWM the
// same green: those four are ours.

import type { Function } from '../types.ts'

export const FUNCTION_COLOURS: Record<Function, string> = {
  power: '#e33b30',
  ground: '#232b36',
  gpio: '#7ac747',
  analog: '#3e892c',
  pwm: '#a9e07f',
  i2c: '#3598c4',
  spi: '#c5378a',
  uart: '#6e53b0',
  usb: '#eb891f',
  can: '#595db8',
  rs485: '#1fa597',
  servo: '#d9b32a',
  phase: '#a9683f',
  control: '#e8a0a6',
}

/** The functions, in the order of the legend. */
export const FUNCTIONS = Object.keys(FUNCTION_COLOURS) as Function[]

const channel = (v: number): number => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)

/** How light a colour `#rrggbb` is (WCAG relative luminance, 0 to 1). */
export function luminance(colour: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => channel(Number.parseInt(colour.slice(i, i + 2), 16) / 255)) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** The ink that is read best on a label of that colour: dark or white. */
export const inkOn = (colour: string): '#14171c' | '#ffffff' => {
  const l = luminance(colour)
  return (l + 0.05) / (luminance('#14171c') + 0.05) >= 1.05 / (l + 0.05) ? '#14171c' : '#ffffff'
}

/** What a table says of a name, or nothing: a name comes from a file, and «constructor» or «toString» are in every object without being in it. */
export const own = <T>(table: Readonly<Record<string, T>>, name: string): T | undefined => (Object.hasOwn(table, name) ? table[name] : undefined)

/** The colour of a function; one that is not known is painted as a plain signal. */
export const colourOf = (f: string): string => own<string>(FUNCTION_COLOURS, f) ?? FUNCTION_COLOURS.gpio
