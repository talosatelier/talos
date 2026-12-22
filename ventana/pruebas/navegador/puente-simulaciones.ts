// Pone en la página un `window.talosSimulaciones` de pega (pruebas/puente-simulaciones-pega.ts) antes de que cargue, y deja
// sus mandos en `window.__pegaSim`.
import type { Page } from '@playwright/test'
import { crearPegaSim, type OpcionesPegaSim, type PegaSim } from '../puente-simulaciones-pega.ts'

export async function ponerPuenteSimulaciones(page: Page, o: OpcionesPegaSim = {}): Promise<void> {
  await page.addInitScript(`(() => {
    const pega = (${crearPegaSim.toString()})(${JSON.stringify(o)})
    window.__pegaSim = pega
    Object.defineProperty(window, 'talosSimulaciones', { value: Object.freeze(pega.puente), writable: false })
  })()`)
}

/** Ejecuta algo con los mandos de la pega, dentro de la página. */
export function pegaSim<T, A = undefined>(page: Page, f: (p: PegaSim, a: A) => T, a?: A): Promise<T> {
  return page.evaluate(`((${f.toString()})(window.__pegaSim, ${JSON.stringify(a) ?? 'undefined'}))`) as Promise<T>
}
