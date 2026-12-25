// The channel between the page and the electronics program (electron/electronics.ts). What is common to any separate program is in
// programa-aparte-canal.ts. The page sends no paths: a design is named by its id, and a file by its name in the contract.

import { Electronics } from './electronics.ts'
import { registrarPrograma, type Ventana } from './programa-aparte-canal.ts'
import { buscarTrabajadores } from './programa-aparte.ts'
import type { Programas } from './programas.ts'

export function registerElectronics(o: Ventana & { programas: () => Programas; proyecto: () => string | null; previewFolder: string }): Electronics {
  return registrarPrograma('talos:electronics', o, (avisar) => new Electronics({
    donde: () => buscarTrabajadores(o.programas()), env: process.env, proyecto: o.proyecto, previewFolder: o.previewFolder, avisar,
  }), (e) => ({ hacer: (x, turn) => e.do(x, turn), leer: (x) => e.read(x), lista: () => e.list() }))
}
