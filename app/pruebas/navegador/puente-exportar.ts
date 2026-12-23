// Pone en la página un `window.talosExportar` de pega (pruebas/puente-exportar-pega.ts) antes de que cargue, y deja sus
// mandos en `window.__pegaExportar`.
import type { Page } from '@playwright/test'
import { crearPegaExportar, type OpcionesPegaExportar, type PegaExportar } from '../puente-exportar-pega.ts'

export async function ponerPuenteExportar(page: Page, o: OpcionesPegaExportar = {}): Promise<void> {
  await page.addInitScript(`(() => {
    const pega = (${crearPegaExportar.toString()})(${JSON.stringify(o)})
    window.__pegaExportar = pega
    Object.defineProperty(window, 'talosExportar', { value: Object.freeze(pega.puente), writable: false })
  })()`)
}

/** Ejecuta algo con los mandos de la pega, dentro de la página. */
export function pegaExportar<T, A = undefined>(page: Page, f: (p: PegaExportar, a: A) => T, a?: A): Promise<T> {
  return page.evaluate(`((${f.toString()})(window.__pegaExportar, ${JSON.stringify(a) ?? 'undefined'}))`) as Promise<T>
}
