// Al abrir otro proyecto la ventana se recarga; lo que recuerda de la vista (conjunto, pieza, cámara, en guardado.ts)
// era del proyecto de antes y no vale para el nuevo: se olvida.

import { leerEspacio, type PuenteAjustes } from './almacen.ts'

const CLAVE_PROYECTO = 'talos-ventana-proyecto'
const CLAVE_VISTA = 'talos-ventana-vista'

export function olvidarVistaDeOtroProyecto(puente: PuenteAjustes | null | undefined): void {
  const proyecto = leerEspacio(puente?.espacio)?.proyecto
  if (!proyecto) return
  try {
    if (sessionStorage.getItem(CLAVE_PROYECTO) !== proyecto) {
      if (sessionStorage.getItem(CLAVE_PROYECTO) !== null) sessionStorage.removeItem(CLAVE_VISTA)
      sessionStorage.setItem(CLAVE_PROYECTO, proyecto)
    }
  } catch {
    // sin almacenamiento de sesión: no hay vista que olvidar
  }
}
