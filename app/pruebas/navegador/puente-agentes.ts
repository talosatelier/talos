// Pone en la página un `window.talosAgentes` de pega (pruebas/puente-agentes-pega.ts) antes de que cargue, y deja sus
// mandos en `window.__pegaAgentes`. No arranca ningún agente ni llama a nada.
import type { Page } from '@playwright/test'
import { crearPega, type OpcionesPega, type Pega, type Suelto } from '../puente-agentes-pega.ts'

export async function ponerPuenteAgentes(page: Page, o: OpcionesPega = {}): Promise<void> {
  await page.addInitScript(`(() => {
    const pega = (${crearPega.toString()})(${JSON.stringify(o)})
    window.__pegaAgentes = pega
    Object.defineProperty(window, 'talosAgentes', { value: Object.freeze(pega.puente), writable: false })
  })()`)
}

/** Ejecuta algo con los mandos de la pega, dentro de la página. */
export function pega<T, A = undefined>(page: Page, f: (p: Pega, a: A) => T, a?: A): Promise<T> {
  return page.evaluate(`((${f.toString()})(window.__pegaAgentes, ${JSON.stringify(a) ?? 'undefined'}))`) as Promise<T>
}
export const peticiones = (page: Page, tipo: string) => pega(page, (p, t) => p.peticiones.filter((x) => x.tipo === t) as unknown as Record<string, unknown>[], tipo)
export const emitir = (page: Page, i: number, e: Suelto) => pega(page, (p, [i, e]) => { p.emitir(p.agentes[i]!.sesion, e) }, [i, e] as const)
export const estado = (page: Page, i: number, x: string, motivo: string | null = null) => pega(page, (p, [i, x, m]) => { p.estado(p.agentes[i]!.sesion, x as never, m) }, [i, x, motivo] as const)
export const permiso = (page: Page, i: number, herramienta: string, entrada: unknown) => pega(page, (p, [i, h, e]) => p.permiso(p.agentes[i]!.sesion, h, e), [i, herramienta, entrada] as const)
