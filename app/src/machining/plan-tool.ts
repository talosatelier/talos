import type { Tool } from './types.ts'

/** `[radius, height]` from the tip up. */
export type Profile = [number, number][]

/** What the simulation supposes when the diameter of the holder is not known (an ER20 nut), and how much of it is drawn. */
const HOLDER = { d: 34, height: 30 }

/** The outline of a tool, to turn it into a solid: what cuts, the shank and its holder, a plain cylinder. The tip is at the origin. */
export function toolProfile(t: Tool): { cutting: Profile; shank: Profile; holder: Profile } {
  const r = t.d_mm / 2
  const arc = (from: number, radius: number): Profile => Array.from({ length: 9 }, (_, i) => {
    const a = (i / 8) * (Math.PI / 2)
    return [from + radius * Math.sin(a), radius * (1 - Math.cos(a))]
  })
  const cone = (angle: number): Profile => [[0, 0], [r, r / Math.tan((Math.min(170, Math.max(10, angle)) * Math.PI) / 360)]]
  const corner = Math.min(t.corner_radius_mm, r)
  const tip: Profile = t.kind === 'ball' ? arc(0, r)
    : t.kind === 'drill' ? cone(t.tip_angle_deg ?? 118)
      : t.kind === 'spot' || t.kind === 'chamfer' ? cone(t.tip_angle_deg ?? 90)
        : corner > 0 ? [[0, 0], ...arc(r - corner, corner)] : [[0, 0], [r, 0]]
  const top = Math.max(t.flute_length_mm || 3 * t.d_mm, tip.at(-1)![1])
  const shank = (t.shank_d_mm || t.d_mm) / 2
  const held = (t.holder_d_mm || HOLDER.d) / 2
  const holder: Profile = t.stickout_mm > 0 ? [[held, t.stickout_mm], [held, t.stickout_mm + HOLDER.height]] : []
  return { holder, cutting: [...tip, [r, top]], shank: [[shank, top], [shank, Math.max(t.stickout_mm, top + t.d_mm)]] }
}
