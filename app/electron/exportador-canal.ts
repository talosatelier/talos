// El canal entre la página y el que exporta (electron/exportador.ts). Lo que es de cualquier programa aparte está en
// programa-aparte-canal.ts. La página no manda ni recibe rutas del equipo: «enseñar la carpeta» no lleva nada.

import { shell } from 'electron'
import { Exportador } from './exportador.ts'
import { piezasDe, registrarPrograma, type Ventana } from './programa-aparte-canal.ts'
import { buscarTrabajadores } from './programa-aparte.ts'
import type { Programas } from './programas.ts'

export function registrarExportador(o: Ventana & {
  programas: () => Programas
  proyecto: () => string | null
  servicio: () => { url: string; clave: string } | null
}): Exportador {
  return registrarPrograma('talos:exportar', o, (avisar) => new Exportador({
    donde: () => buscarTrabajadores(o.programas()),
    env: process.env,
    proyecto: o.proyecto,
    hayConjunto: async (conjunto) => (await piezasDe(o.servicio(), conjunto)) !== null,
    // Señala el fichero en su carpeta; no lo abre (`openPath` lanzaría lo que el sistema tenga para él).
    ensenar: (ruta) => shell.showItemInFolder(ruta),
    avisar,
  }), (g) => ({ hacer: (x, turno) => g.exportar(x, turno), ensenar: () => g.ensenar() }))
}
