// What is seen through of the assembly the app has open: the parts its own 3D draws, by the same sieve (src/visor/entrada.ts), and those it
// does not, with its reason.

import type { EstadoDatos } from '../datos.ts'
import { t } from '../idioma/idioma.ts'
import { construirDibujable, type SinDibujo } from '../visor/entrada.ts'
import type { Body } from './three/viewer.ts'

export interface OpenAssembly { id: string; bodies: Body[]; missing: SinDibujo[] }

export function openAssembly(d: Pick<EstadoDatos, 'conjuntoId' | 'conjunto' | 'mallas' | 'erroresMalla'>): OpenAssembly | null {
  if (!d.conjunto || d.conjuntoId === null) return null
  const { entrada, sinDibujo } = construirDibujable(d.conjunto, d.mallas, d.erroresMalla)
  return {
    id: d.conjuntoId, bodies: entrada.piezas.map((p) => ({ id: p.id, mesh: p.malla, placement: p.colocacion })),
    missing: sinDibujo.filter((x) => x.tipo === 'pieza'),
  }
}

/** Those named with their reason; the rest, counted. */
const NAMED = 3
/** What is missing from the parts seen through, in one line; null, nothing. `of`: the assembly the design is of. `loading`: it is not known yet. */
export function mechanicsNote(of: string | null, open: OpenAssembly | null, loading: boolean): string | null {
  if (of === null || loading) return null
  if (open?.id !== of) return t('electronics.wiring.notOpen', { assembly: of })
  const { missing } = open
  if (missing.length === 0) return null
  const why = missing.slice(0, NAMED).map((m) => `${m.nombre}: ${m.motivo.replace(/\.$/, '')}`)
  if (missing.length > NAMED) why.push(t('electronics.wiring.missing.more', { n: missing.length - NAMED }))
  return t('electronics.wiring.missing', { n: missing.length, assembly: of, why: why.join(' · ') })
}
