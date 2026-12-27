// The texts of the program write between backticks what is to be typed as it is: `servo.max_voltage`. Here they are found; Said.tsx paints them.

/** A pair, with no space next to it inside, as they are written: so one that is alone does not take the first of the next pair. */
const PAIR = /`(?!\s)([^`\n]*[^`\s])`/g

export interface Piece { text: string; code: boolean }
/** A text in pieces, without the backticks of those that are code. One without its pair stays. */
export function piecesOf(text: string): Piece[] {
  const all: Piece[] = []
  let from = 0
  for (const m of text.matchAll(PAIR)) {
    if (m.index > from) all.push({ text: text.slice(from, m.index), code: false })
    all.push({ text: m[1]!, code: true })
    from = m.index + m[0].length
  }
  if (from < text.length) all.push({ text: text.slice(from), code: false })
  return all
}
/** Where only text goes: a name, a `title`, an `aria-label`. */
export const plain = (text: string): string => text.replace(PAIR, '$1')
/** Where to cut a text so that it has up to `most` letters and no code in halves. If it begins with that code, after it. */
export function cutAt(text: string, most: number): number {
  for (const m of text.matchAll(PAIR)) {
    const end = m.index + m[0].length
    if (m.index < most && most < end) return m.index || end
  }
  return most
}

/** What goes first of a long text: its whole sentences, as many as fit in `most` letters. If not even one fits, what fits of it. */
export function firstOf(text: string, most: number): string {
  if (text.length <= most) return text
  const ends = [...text.matchAll(/[.!?](?=\s+\p{Lu})/gu)].map((m) => m.index + 1).filter((end) => end <= most && cutAt(text, end) === end)
  return ends.length > 0 ? text.slice(0, ends.at(-1)) : `${text.slice(0, cutAt(text, most)).replace(/\s+\S*$/, '').trimEnd()}…`
}
