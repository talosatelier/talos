// Un puente de pega para la hoja de ajustes en Chromium (sin la app): lo que el preload da para los ajustes y el
// espacio de trabajo, con cada llamada apuntada en `window.__llamadasPuente`. Se añade al puente de siempre (el que
// ponen `abrir` y `abrirContraMalo`) porque se registra antes que él. Lo de verdad (fichero, diálogo, cambiar de
// servicio) se prueba con la app en pruebas/electron/ajustes.spec.ts.
import type { Page } from '@playwright/test'

export interface PuenteFalso {
  ajustes?: { ajustes: unknown; aviso: string | null } | null
  espacio?: unknown
  /** Lo que contesta «Abrir otro…», «Cambiar…» o un reciente (de serie: cancelado). */
  respuesta?: { ok: boolean; texto: string | null; convert?: string }
  /** The app converts copies: `window.__converting(yes)` says whether there is one in progress and `window.__converted(answer)` ends it. */
  converts?: boolean
  /** Si se da, guardar los ajustes falla con este texto (de serie: se guarda). */
  guardarFalla?: string
  /** Da `alRecientes`: la prueba manda los recientes de después con `window.__mandarRecientes(lista)`. */
  recientesDespues?: boolean
}

export const ESPACIO_FALSO = {
  proyecto: '/home/quien/talos-d3/proyecto', estado: '/home/quien/talos-d3/estado', origenEstado: 'dado',
  recientes: [
    { id: '0123456789abcdef', proyecto: '/home/quien/talos-d3/proyecto', estado: '/home/quien/talos-d3/estado', abierto: '2026-12-05T10:00:00Z', existe: true },
    { id: 'fedcba9876543210', proyecto: '/home/quien/talos-trex/proyecto', estado: '/home/quien/talos-trex/estado', abierto: '2026-12-04T10:00:00Z', existe: true },
  ],
  aviso: null,
}

export async function ponerPuenteFalso(page: Page, o: PuenteFalso = {}): Promise<void> {
  await page.addInitScript((o) => {
    const llamadas: unknown[][] = []
    const w = window as unknown as Record<string, unknown>
    w.__llamadasPuente = llamadas
    const r = o.respuesta ?? { ok: false, texto: null }
    w.__talosPuenteExtra = () => ({
      ajustes: o.ajustes ?? null,
      guardarAjustes: async (a: unknown) => { llamadas.push(['guardarAjustes', a]); return o.guardarFalla ? { ok: false, texto: o.guardarFalla } : { ok: true, texto: null } },
      espacio: o.espacio ?? null,
      abrirProyecto: async (...args: unknown[]) => { llamadas.push(['abrirProyecto', ...args]); return r },
      nuevoProyecto: async (...args: unknown[]) => { llamadas.push(['nuevoProyecto', ...args]); return r },
      cambiarEstado: async (...args: unknown[]) => { llamadas.push(['cambiarEstado', ...args]); return r },
      abrirReciente: async (id: unknown) => { llamadas.push(['abrirReciente', id]); return r },
      ...(o.converts ? {
        convertProject: (id: unknown) => { llamadas.push(['convertProject', id]); return new Promise((ready) => { w.__converted = ready }) },
        stopConverting: async () => { llamadas.push(['stopConverting']) },
        onConverting: (f: unknown) => { w.__converting = f },
      } : {}),
      ...(o.recientesDespues ? { alRecientes: (f: unknown) => { w.__mandarRecientes = f } } : {}),
    })
  }, o)
}

export const llamadas = (page: Page) => page.evaluate(() => (window as unknown as { __llamadasPuente: unknown[][] }).__llamadasPuente)
