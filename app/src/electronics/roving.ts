// The keyboard in the drawings: where each arrow goes, which one is the stop of Tab, and when the page takes the keyboard for itself.

export const WAYS = ['left', 'right', 'up', 'down'] as const
export type Way = (typeof WAYS)[number]
const TO: Record<Way, readonly [number, number]> = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }

/** Something one can go to. `block`: the board it is in, in a schematic; `side`: that of its pin, or null for the board itself. */
export interface Stop { x: number; y: number; block: string | null; side: 'left' | 'right' | null }

/** The nearest one that way. Straight on goes first: what is to one side costs three times what is ahead. */
function nearest(all: readonly Stop[], from: Stop, way: Way, may: (s: Stop) => boolean): number | null {
  const [dx, dy] = TO[way]
  let best: number | null = null
  let least = Infinity
  all.forEach((s, i) => {
    if (s === from || !may(s)) return
    const along = (s.x - from.x) * dx + (s.y - from.y) * dy
    const cost = along + 3 * (Math.abs((s.x - from.x) * dy) + Math.abs((s.y - from.y) * dx))
    if (along > 1 && cost < least) {
      least = cost
      best = i
    }
  })
  return best
}

/**
 * Where an arrow goes from `now`; null, nowhere. From board to board; down from a board, its pins, one after the other, and across to those
 * of its other side. A board that cannot be chosen is gone into by its pins.
 */
export function nextStop(all: readonly Stop[], now: number, way: Way): number | null {
  const from = all[now]!
  if (from.block === null) return nearest(all, from, way, () => true)
  const heads = new Set(all.filter((s) => s.side === null).map((s) => s.block))
  const another = (s: Stop) => s.block !== from.block && (s.side === null || !heads.has(s.block))
  const its = all.map((s, i) => ({ s, i })).filter(({ s }) => s.block === from.block && s.side !== null).sort((a, b) => a.s.y - b.s.y || a.s.x - b.s.x)
  if (from.side === null) return way === 'down' && its.length > 0 ? its[0]!.i : nearest(all, from, way, another)
  if (way === 'up' || way === 'down') {
    const column = its.filter(({ s }) => s.side === from.side)
    const next = column[column.findIndex(({ i }) => i === now) + (way === 'up' ? -1 : 1)]
    if (next) return next.i
    const head = way === 'up' ? all.findIndex((s) => s.block === from.block && s.side === null) : -1
    return head >= 0 ? head : nearest(all, from, way, another)
  }
  const across = way === from.side ? [] : its.filter(({ s }) => s.side === way).sort((a, b) => Math.abs(a.s.y - from.y) - Math.abs(b.s.y - from.y))
  return across[0]?.i ?? nearest(all, from, way, another)
}

/**
 * The only one Tab stops at: the one that has the keyboard; the last one the arrows went to, if what one comes in by is still the same; what
 * one comes in by; the first.
 */
export function stopFor<T>(all: readonly T[], { active, moved, entry }: { active: T | null; moved: { at: T; entry: T | null } | null; entry: T | null }): T | null {
  if (active !== null && all.includes(active)) return active
  if (moved !== null && moved.entry === entry && all.includes(moved.at)) return moved.at
  return entry ?? all[0] ?? null
}

/** Whether what has just been put on the page takes the keyboard: on coming in, yes; later, not from somebody who is out of the page. */
export function takesFocus<T>({ first, active, page, nowhere }: { first: boolean; active: T | null; page: { contains: (x: T) => boolean }; nowhere: T }): boolean {
  return first || active === null || active === nowhere || page.contains(active)
}
