// Un generador de simulaciones de pega para la página: cumple el puente de `generar-simulacion-v1` (talosSimulaciones) y
// se lleva a mano desde la prueba. No calcula nada. `crearPegaSim` no usa nada de fuera de sí misma: se serializa para
// ponerla dentro de la página (pruebas/navegador/puente-simulaciones.ts) y se usa tal cual con `node --test`.
import type { PuenteSimulaciones } from '../src/simulador.ts'

export interface OpcionesPegaSim {
  /** Lo que contesta `quePuede`; de serie, que puede con todo. */
  quePuede?: unknown
  /** `generar` contesta esto en vez de empezar. */
  niega?: unknown
  enMarcha?: unknown
  fallo?: unknown
}
export interface PegaSim {
  puente: PuenteSimulaciones
  pedidas: { tipo: string; conjunto: string; pieza: string | null }[]
  canceladas: number
  /** Manda a la página este estado y este fallo, tal cual. */
  poner(estado: unknown, fallo?: unknown): void
}

export function crearPegaSim(o: OpcionesPegaSim = {}): PegaSim {
  const oyentes: ((x: unknown) => void)[] = []
  let estado: unknown = o.enMarcha ?? null
  let fallo: unknown = o.fallo ?? null
  const p: PegaSim = {
    pedidas: [],
    canceladas: 0,
    poner(e, f = null) {
      estado = e
      fallo = f
      for (const g of oyentes) g({ estado, fallo })
    },
    puente: {
      quePuede: () => Promise.resolve(o.quePuede ?? { tipos: ['elementos_finitos', 'fluidos', 'calor', 'movimiento', 'vibracion'].map((tipo) => ({ tipo, se_puede: true })) }),
      generar: (x) => {
        p.pedidas.push(x)
        if (o.niega !== undefined) return Promise.resolve(o.niega)
        p.poner({ ...x, fase: 'preparando', hecho: null, total: null })
        return Promise.resolve({ ok: true })
      },
      cancelar: () => {
        p.canceladas++
        p.poner(null)
        return Promise.resolve({ ok: true })
      },
      alCambiar: (f) => {
        oyentes.push(f)
        f({ estado, fallo })
      },
    },
  }
  return p
}
