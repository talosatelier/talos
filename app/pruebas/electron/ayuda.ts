// Lanza la app construida (dist/electron/main.cjs) con Playwright, sin pantalla, contra el servidor de pega.
import { _electron, expect, test as base, type ElectronApplication, type Page } from '@playwright/test'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const AQUI = dirname(fileURLToPath(import.meta.url))
export const RAIZ = join(AQUI, '..', '..')
export const PEGA = join(RAIZ, 'pruebas', 'servidor-pega.mjs')
export const SIN_PANTALLA = ['--ozone-platform=headless', '--ozone-override-screen-size=2560,1440', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']
/**
 * Con TALOS_PAQUETE_EJECUTABLE=<AppImage o ejecutable del paquete> estas mismas pruebas van contra la app empaquetada
 * (pruebas/paquete/, `empaquetar.sh --probar`). Entonces se pide a Playwright que no quite el aislamiento de Chromium
 * (en Linux pone --no-sandbox salvo con `chromiumSandbox`): la app empaquetada no se abre sin él.
 */
export const EJECUTABLE = process.env.TALOS_PAQUETE_EJECUTABLE || null
/**
 * Lo que lanza Playwright: entra en el proceso principal por `--inspect`, que en el paquete está apagado. Va sobre el gemelo
 * de paquete/gemelo-de-pruebas.mjs (el mismo paquete con ese fusible encendido y nada más); lo demás, sobre el de verdad.
 */
export const GEMELO = process.env.TALOS_PAQUETE_GEMELO || EJECUTABLE

export interface App {
  app: ElectronApplication
  ventana: Page
  proyecto: string
  estado: string
  errores: string[]
}

export async function lanzarApp(args: string[], env: Record<string, string> = {}): Promise<{ app: ElectronApplication; ventana: Page; errores: string[] }> {
  // Ajustes y recientes en una carpeta de datos propia de la prueba (nunca la de quien usa el equipo), salvo que la
  // prueba dé la suya en TALOS_VENTANA_DATOS; la propia se borra al cerrar la app.
  const datos = env.TALOS_VENTANA_DATOS ? null : mkdtempSync(join(tmpdir(), 'talos-ventana-datos-'))
  const app = await _electron.launch({
    ...(GEMELO ? { executablePath: GEMELO, chromiumSandbox: true } : {}),
    args: [...(EJECUTABLE ? [] : [RAIZ]), ...SIN_PANTALLA, ...args],
    // Para pruebas (deja `globalThis.__talos` y `window.__talosPruebas`), salvo que la prueba diga otra cosa.
    // En español (las pruebas leen sus textos), salvo que la prueba pida otro idioma.
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_VENTANA_PRUEBAS: '1', TALOS_VENTANA_IDIOMA: 'es', ...(datos ? { TALOS_VENTANA_DATOS: datos } : {}), ...env } as Record<string, string>,
    timeout: 30_000,
  })
  if (datos) app.on('close', () => rmSync(datos, { recursive: true, force: true }))
  const errores: string[] = []
  const ventana = await app.firstWindow()
  ventana.on('console', (m) => { if (m.type() === 'error') errores.push(m.text()) })
  ventana.on('pageerror', (e) => errores.push(`pageerror: ${e.message}`))
  return { app, ventana, errores }
}

export const test = base.extend<{ banco: App; carpeta: string }>({
  carpeta: async ({}, usar) => {
    const c = mkdtempSync(join(tmpdir(), 'talos-ventana-electron-'))
    await usar(c)
    rmSync(c, { recursive: true, force: true })
  },
  banco: async ({ carpeta }, usar) => {
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA])
    await usar({ app, ventana, proyecto, estado, errores })
    await app.close().catch(() => undefined)
  },
})

export { expect }

export function vivo(pid: number): boolean {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

export async function esperarDibujo(ventana: Page): Promise<void> {
  await ventana.waitForFunction(() => {
    const p = (window as unknown as { __talosPruebas?: { versionDibujada: number; primeraImagen: number | null } }).__talosPruebas
    return !!p && p.versionDibujada >= 1 && p.primeraImagen !== null
  }, undefined, { timeout: 30_000 })
}
