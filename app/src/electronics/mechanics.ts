// What is seen through of the assembly the app has open: the parts its own 3D draws, by the same sieve (src/visor/entrada.ts), and those it
// does not, with its reason.

import type { EstadoDatos } from '../datos.ts'
import { t } from '../idioma/idioma.ts'
import { construirDibujable, type SinDibujo } from '../visor/entrada.ts'
import type { Body } from './three/viewer.ts'

export interface OpenAssembly {
  id: string
  bodies: Body[]
  missing: SinDibujo[]
  /** It is the one that is open, and it could not be read: why, or nothing if it is not known. */
  unread: string | null
}

export function openAssembly(d: Pick<EstadoDatos, 'conjuntoId' | 'conjunto' | 'errorConjunto' | 'mallas' | 'erroresMalla'>): OpenAssembly | null {
  if (d.conjuntoId === null) return null
  if (!d.conjunto) return { id: d.conjuntoId, bodies: [], missing: [], unread: d.errorConjunto ?? '' }
  const { entrada, sinDibujo } = construirDibujable(d.conjunto, d.mallas, d.erroresMalla)
  return {
    id: d.conjuntoId, bodies: entrada.piezas.map((p) => ({ id: p.id, mesh: p.malla, placement: p.colocacion })),
    missing: sinDibujo.filter((x) => x.tipo === 'pieza'), unread: null,
  }
}

const samePlace = (a: Body['placement'], b: Body['placement']): boolean => a === b || JSON.stringify(a) === JSON.stringify(b)
/**
 * The parts as they were if they are the same, in their places: each change of the project reads the assembly again, and the 3D draws all of
 * it from nothing when it is given others. A mesh that has not changed is the same one (src/datos.ts keeps it by its sha256).
 */
export function keepBodies(before: Body[] | null, now: Body[] | null): Body[] | null {
  if (before === null || now === null || before.length !== now.length) return now
  return now.every((b, i) => b.id === before[i]!.id && b.mesh === before[i]!.mesh && samePlace(b.placement, before[i]!.placement)) ? before : now
}

/** Those named with their reason; the rest, counted. */
const NAMED = 3
/** What is missing from the parts seen through, in one line; null, nothing. `of`: the assembly the design is of. `loading`: it is not known yet. */
export function mechanicsNote(of: string | null, open: OpenAssembly | null, loading: boolean): string | null {
  if (of === null || loading) return null
  if (open?.id !== of) return t('electronics.wiring.notOpen', { assembly: of })
  if (open.unread !== null) return open.unread === '' ? t('electronics.wiring.unread', { assembly: of }) : t('electronics.wiring.unread.why', { assembly: of, why: open.unread })
  const { missing } = open
  if (missing.length === 0) return null
  const why = missing.slice(0, NAMED).map((m) => `${m.nombre}: ${m.motivo.replace(/\.$/, '')}`)
  if (missing.length > NAMED) why.push(t('electronics.wiring.missing.more', { n: missing.length - NAMED }))
  return t('electronics.wiring.missing', { n: missing.length, assembly: of, why: why.join(' · ') })
}
