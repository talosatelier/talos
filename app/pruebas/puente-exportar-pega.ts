// Un puente de exportar de pega para la página (talosExportar), llevado a mano desde la prueba. No exporta nada.
// `crearPegaExportar` no usa nada de fuera de sí misma: se serializa para ponerla dentro de la página
// (pruebas/navegador/puente-exportar.ts) y se usa tal cual con `node --test`.
import type { PuenteExportar } from '../src/exportador.ts'

export interface OpcionesPegaExportar {
  /** Lo que contesta `quePuede`; de serie, con los dos formatos. */
  quePuede?: unknown
  /** `quePuede` no contesta hasta que se llama a `contesta()`. */
  tarda?: boolean
  /** `hacer` contesta esto en vez de empezar. */
  niega?: unknown
  /** `ensenar` contesta esto. */
  ensena?: unknown
  estado?: unknown
  fallo?: unknown
  hecho?: unknown
}
export interface PegaExportar {
  puente: PuenteExportar
  opciones: OpcionesPegaExportar
  pedidas: { conjunto: string; formato: string; cargas: boolean }[]
  preguntas: number
  canceladas: number
  ensenadas: number
  contesta(): void
  /** Manda a la página esto, tal cual. */
  poner(x: { estado?: unknown; fallo?: unknown; hecho?: unknown }): void
}

export function crearPegaExportar(o: OpcionesPegaExportar = {}): PegaExportar {
  const oyentes: ((x: unknown) => void)[] = []
  let ahora: { estado?: unknown; fallo?: unknown; hecho?: unknown } = { estado: o.estado ?? null, fallo: o.fallo ?? null, hecho: o.hecho }
  let esperan: (() => void)[] = []
  const p: PegaExportar = {
    opciones: o,
    pedidas: [],
    preguntas: 0,
    canceladas: 0,
    ensenadas: 0,
    contesta() {
      o.tarda = false
      for (const f of esperan) f()
      esperan = []
    },
    poner(x) {
      ahora = { estado: null, fallo: null, ...x }
      for (const g of oyentes) g(ahora)
    },
    puente: {
      quePuede: async () => {
        p.preguntas++
        if (o.tarda) await new Promise<void>((r) => { esperan.push(r) })
        return o.quePuede ?? { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: true }], motivo: null }
      },
      hacer: (x) => {
        p.pedidas.push(x)
        if (o.niega !== undefined) return Promise.resolve(o.niega)
        p.poner({ estado: { ...x, fase: 'leyendo', hecho: 0, total: 5 } })
        return Promise.resolve({ ok: true })
      },
      cancelar: () => {
        p.canceladas++
        p.poner({})
        return Promise.resolve({ ok: true })
      },
      ensenar: () => {
        p.ensenadas++
        return Promise.resolve(o.ensena ?? { ok: true })
      },
      alCambiar: (f) => {
        oyentes.push(f)
        f(ahora)
      },
    },
  }
  return p
}
