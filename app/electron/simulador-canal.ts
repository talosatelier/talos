// El canal entre la página y el generador de simulaciones (electron/simulador.ts). Lo que es de cualquier programa aparte
// está en programa-aparte-canal.ts.

import { join } from 'node:path'
import type { Pedido } from './cadena.ts'
import { piezasDe, registrarPrograma, type Ventana } from './programa-aparte-canal.ts'
import { conDelante, type Programas } from './programas.ts'
import { buscarGenerador, Generador } from './simulador.ts'
import { idioma } from '../src/idioma/idioma.ts'

export function registrarSimulador(o: Ventana & {
  programas: () => Programas
  proyecto: () => string | null
  /** La carpeta de estado de TALOS: donde están los trabajos con los que se hizo cada recibo. */
  estado: () => string
  servicio: () => { url: string; clave: string } | null
}): Generador {
  return registrarPrograma('talos:simulaciones', o, (avisar) => new Generador({
    donde: () => buscarGenerador(o.programas()),
    env: process.env,
    proyecto: o.proyecto,
    piezas: (conjunto) => piezasDe(o.servicio(), conjunto),
    previas: (p, proyecto) => {
      const { talos, ejecutores, path } = o.programas()
      // Solo las tensiones salen de pruebas anteriores. Sin la orden `talos` no se repite nada: el generador dice qué falta.
      if (p.tipo !== 'elementos_finitos' || talos === null) return null
      const pedido: Pedido = { proyecto, conjunto: p.conjunto, estado: o.estado(), talos, ejecutores }
      return {
        programa: process.execPath, args: [join(__dirname, 'cadena.cjs'), JSON.stringify(pedido)],
        env: { ...process.env, ELECTRON_RUN_AS_NODE: '1', PATH: conDelante(path, process.env.PATH), TALOS_ESTADO: pedido.estado, TALOS_VENTANA_IDIOMA: idioma() },
      }
    },
    avisar,
  }), (g) => ({ generar: (x, turno) => g.generar(x, turno) }))
}
