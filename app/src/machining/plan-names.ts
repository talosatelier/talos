import { etiquetaDeIdioma, numero, t, type ClaveSimple } from '../idioma/idioma.ts'
import type { Tool } from './types.ts'

/** «Fresa plana Ø3, 2 labios», «Macho M3»: a tool has no name of its own in the contract. */
export function toolName(x: Tool): string {
  const d = `Ø${numero(x.d_mm, 3)}`
  if (x.kind === 'tap') return t('machining.plan.tool.tap', { d: x.thread ?? d })
  if (x.kind === 'flat' || x.kind === 'ball' || x.kind === 'face_mill') return t(`machining.plan.tool.${x.kind}`, { d, n: x.flutes })
  return t(`machining.plan.tool.${x.kind}`, { d })
}

/** Minutes, as they are said: «30 s», «3 min 30 s», «1 h 5 min». */
export function duration(minutes: number): string {
  const s = Math.round(minutes * 60)
  if (s === 0) return minutes > 0 ? '<1 s' : '0 s'
  const [h, m, rest] = [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60]
  const say = (parts: [number, string][]) => parts.filter(([n]) => n > 0).map(([n, unit]) => `${n} ${unit}`).join(' ')
  return h > 0 ? say([[h, 'h'], [m, 'min']]) : say([[m, 'min'], [rest, 's']])
}

/** When a plan was made, as it is said here: «24 dic 2026, 11:05». Empty if it is not a date. */
export function when(at: string): string {
  const x = Date.parse(at)
  return Number.isNaN(x) ? '' : new Intl.DateTimeFormat(etiquetaDeIdioma(), { dateStyle: 'medium', timeStyle: 'short' }).format(x)
}

const VALUES: Readonly<Record<string, readonly [ClaveSimple, string, number]>> = {
  rpm: ['machining.plan.value.rpm', 'rpm', 0], feed_mm_min: ['machining.plan.value.feed', 'mm/min', 0], plunge_mm_min: ['machining.plan.value.plunge', 'mm/min', 0],
  vc_m_min: ['machining.plan.value.vc', 'm/min', 1], fz_mm: ['machining.plan.value.fz', 'mm', 4], ap_mm: ['machining.plan.value.ap', 'mm', 2], ae_mm: ['machining.plan.value.ae', 'mm', 2],
  peck_mm: ['machining.plan.value.peck', 'mm', 2], ramp_deg: ['machining.plan.value.ramp', '°', 1], leave_side_mm: ['machining.plan.value.leaveSide', 'mm', 3],
  leave_floor_mm: ['machining.plan.value.leaveFloor', 'mm', 3], chamfer_mm: ['machining.plan.value.chamfer', 'mm', 2],
}
/** A name of the contract (`fz_mm`) as it is said, its unit and its decimals. One this version does not know, as it comes. */
export function valueName(name: string): { name: string; unit: string; decimals: number } {
  const v = Object.hasOwn(VALUES, name) ? VALUES[name] : undefined
  return v ? { name: t(v[0]), unit: v[1], decimals: v[2] } : { name, unit: '', decimals: 4 }
}
