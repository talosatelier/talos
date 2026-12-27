// The lettering of a board: strokes of one width with round ends, as those that board programs print. Drawn here, on a grid of 4 × 6 with
// the origin at the lower left, so that it needs no font and reads the same on any computer.

import type { Vec2 } from '../types.ts'

/** Each stroke, its points one after the other: a digit for x and one for y. `.` starts another stroke. */
const GLYPHS: Record<string, string> = {
  A: '002640.1333', B: '00063645443303.3342413000', C: '4536160501103041', D: '00062644422000', E: '46060040.0333', F: '460600.0333', G: '45361605011030414323', H: '0006.4046.0343',
  I: '2026', J: '3631201001', K: '0006.460340', L: '060040', M: '0006234640', N: '00064046', O: '103041453616050110', P: '00063645443303', Q: '103041453616050110.2240', R: '00063645443303.3340',
  S: '453616050413334241301001', T: '0646.2620', U: '060110304146', V: '062046', W: '0610233046', X: '0046.0640', Y: '062346.2320', Z: '06460040',
  0: '103041453616050110.1234', 1: '052620.1030', 2: '05163645440040', 3: '05163645443323.334241301001', 4: '30360242', 5: '460603334241301001', 6: '3616050110304142331302', 7: '064610', 8: '163645443313040516.1302011030414233', 9: '10304145361605041343',
  '+': '0343.2125', '-': '0343', _: '0040', '.': '2021', '/': '0046', ':': '2122.2425', '(': '36242230', ')': '16242210', '=': '0242.0444', '%': '0046.0506.4041', '#': '1016.3036.0242.0444', '·': '2324', '>': '054301', '<': '450341', '*': '2125.0442.0244', "'": '2624', ',': '2110', '&': '40041526353401103042', '?': '05163645442322.2021', '!': '2622.2021', '~': '03143243',
  '°': '1526352415', '±': '0444.2226.0040', '@': '34241312223234.324245361605011040', '[': '36161030', ']': '16363010', '|': '2620', ';': '2425.2210', '"': '1614.3634',
}
const WIDE = 4
const HIGH = 6
const GAP = 1.7
/** Narrow ones take only what they need. */
const NARROW: Record<string, [number, number]> = { I: [2, 2], 1: [1, 3], '.': [2, 2], ':': [2, 2], '·': [2, 2], "'": [2, 2], ',': [1, 2], '(': [2, 3], ')': [1, 2], '!': [2, 2], '°': [1, 3], '[': [1, 3], ']': [1, 3], '|': [2, 2], ';': [1, 2], '"': [1, 3] }

const plain = (text: string): string => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[µμ]/g, 'u').replace(/[ΩΩ]/g, 'R').replace(/[‐‑–—−]/g, '-').toUpperCase()
const reach = (c: string): [number, number] => (c === ' ' ? [0, 1.5] : NARROW[c] ?? [0, c >= 'ᄀ' ? HIGH : WIDE])
/** If all of it has a drawing here. What has not is written on a board with the letters of the computer, and is not written on a chip. */
export const canWrite = (text: string): boolean => [...plain(text)].every((c) => c === ' ' || GLYPHS[c] !== undefined)

/** How long a text is, for a height of 1. */
export function textLength(text: string): number {
  const all = [...plain(text)]
  return (all.reduce((s, c) => s + reach(c)[1] - reach(c)[0], 0) + GAP * Math.max(0, all.length - 1)) / HIGH
}

/** The strokes of a text of that height with its middle in the origin. A character without a drawing is a small box. */
export function textStrokes(text: string, height: number): Vec2[][] {
  const k = height / HIGH
  let x = (-textLength(text) * height) / 2
  const out: Vec2[][] = []
  for (const c of plain(text)) {
    const [lo, hi] = reach(c)
    const glyph = c === ' ' ? '' : GLYPHS[c] ?? '0040460600'
    for (const stroke of glyph.split('.')) {
      if (stroke === '') continue
      const line: Vec2[] = []
      for (let i = 0; i + 1 < stroke.length; i += 2) line.push([x + (Number(stroke[i]) - lo) * k, (Number(stroke[i + 1]) - HIGH / 2) * k])
      out.push(line)
    }
    x += (hi - lo + GAP) * k
  }
  return out
}
