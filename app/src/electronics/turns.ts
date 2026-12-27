// When an agent ends its turn: it may have left a design, or changed the one that is open.

import { trabaja } from '../dominio/agentes.ts'
import type { EstadoAgente } from '../api/agentes.ts'

/** What is looked at of the agents of the window (src/agentes.ts). */
export interface AgentsAtWork {
  readonly estado: { readonly agentes: readonly { sesion: string; estado: EstadoAgente | null }[] }
  suscribir: (f: () => void) => () => void
}

/** Calls `then` each time one that was at work is not any more. Gives how to stop listening. */
export function whenTurnEnds(agents: AgentsAtWork, then: () => void): () => void {
  const now = () => new Set(agents.estado.agentes.filter((a) => trabaja(a.estado)).map((a) => a.sesion))
  let before = now()
  return agents.suscribir(() => {
    const at = now()
    const ended = [...before].some((x) => !at.has(x))
    before = at
    if (ended) then()
  })
}
