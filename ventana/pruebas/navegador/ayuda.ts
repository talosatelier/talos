// Ayudas de las pruebas en navegador: proyecto sintético en una carpeta temporal, servidor de pega, servidor de la
// página construida, y una página con el puente `window.talos` puesto como lo pone el preload de la app.
// Cada prueba vigila los errores de consola y que ninguna petición salga de 127.0.0.1.

import { test as base, expect, type Page } from '@playwright/test'
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const AQUI = dirname(fileURLToPath(import.meta.url))
export const RAIZ = join(AQUI, '..', '..')
export const CLAVE_FIJA = 'ab'.repeat(32)

export interface Proceso {
  hijo: ChildProcess
  linea: Record<string, unknown>
  stderr: () => string
}

/** Lanza un proceso que escribe una línea JSON al estar listo y la devuelve. */
export function lanzar(cmd: string, args: string[], env: Record<string, string> = {}): Promise<Proceso> {
  return new Promise((listo, mal) => {
    const hijo = spawn(cmd, args, { stdio: ['pipe', 'pipe', 'pipe'], env: { ...process.env, ...env } })
    let err = ''
    hijo.stderr!.setEncoding('utf8')
    hijo.stderr!.on('data', (t: string) => { err += t })
    const reloj = setTimeout(() => { hijo.kill('SIGKILL'); mal(new Error(`${cmd} no arrancó: ${err}`)) }, 15_000)
    createInterface({ input: hijo.stdout! }).once('line', (l) => {
      clearTimeout(reloj)
      listo({ hijo, linea: JSON.parse(l) as Record<string, unknown>, stderr: () => err })
    })
    hijo.once('exit', (c) => { clearTimeout(reloj); mal(new Error(`${cmd} salió con ${c}: ${err}`)) })
  })
}

/**
 * Espera a que la página haya dibujado su primera imagen *y* a que la GPU por software haya hecho todo lo que tenía
 * encolado (N-10; causa medida con una traza de Chromium en PF, 5-12). Un segundo después de navegar, Chromium
 * destruye el compositor de la página anterior (`widget_base.cc`, `Shutdown`: tarea retrasada 1 s) y eso para el hilo
 * de la página hasta que SwiftShader vacía la cola de la GPU (`FinishGL` → ANGLE `ContextVk::finishImpl`): 7–16 s a
 * dos núcleos, con la primera imagen ya puesta. Dos `requestAnimationFrame` no esperan a eso: si la página dibujó en
 * menos de 1 s, pasan antes del congelado y el congelado cae después, dentro del plazo de lo que mida la prueba. Leer
 * un píxel del visor (dibuja y lee) sí espera a que la GPU acabe todo lo de antes: después, ese compositor ya no tiene
 * nada que esperar. Sin piezas que dibujar no hay primera imagen: basta con que haya dibujado algo.
 */
export async function trasPrimeraImagen(page: Page): Promise<void> {
  await page.waitForFunction(() => {
    const p = (window as any).__talosPruebas
    if (!p || (p.versionDibujada ?? 0) < 1) return false
    return p.primeraImagen !== null || (p.dibujable?.entrada.piezas.length ?? 0) === 0
  }, undefined, { timeout: 90_000 })
  await gpuAlDia(page)
}

/** Dibuja y lee un píxel del visor (vuelve cuando la GPU por software ha hecho todo lo encolado) y deja pintar. */
async function gpuAlDia(page: Page): Promise<void> {
  await page.evaluate(() => { (window as any).__talosPruebas.visor.colorEn(0, 0) })
  await page.evaluate(() => new Promise<void>((listo) => requestAnimationFrame(() => requestAnimationFrame(() => listo()))))
}

export function parar(p: Proceso | null | undefined): Promise<void> {
  if (!p || p.hijo.exitCode !== null || p.hijo.signalCode !== null) return Promise.resolve()
  return new Promise((r) => {
    p.hijo.once('exit', () => r())
    p.hijo.stdin?.end()
    setTimeout(() => p.hijo.kill('SIGKILL'), 3000).unref()
  })
}

export interface Opciones {
  variante?: 'completo' | 'vacio'
  sinEstado?: boolean
  /** Si es false, la página se abre sin el puente (como si no la abriera la app). */
  puente?: boolean
  hash?: string
  /** Si es false, el puente no dice `pruebas: true` (como la app sin TALOS_VENTANA_PRUEBAS). */
  pruebas?: boolean
}

export interface Abierto {
  proyecto: string
  estado: string
  pega: Proceso
  estatico: Proceso
  url: string
  puerto: number
  /** Mata el servidor de pega (sin avisar). */
  matarServicio: () => Promise<void>
  /** Lo vuelve a arrancar en el mismo puerto y con la misma clave. */
  relanzarServicio: () => Promise<void>
}

interface Fixtures {
  abrir: (page: Page, o?: Opciones) => Promise<Abierto>
  /** `permitidos`: errores de red que una prueba provoca a propósito (p. ej. matar el servicio). */
  vigilancia: { errores: string[]; fuera: string[]; permitidos: RegExp[] }
}

export const test = base.extend<Fixtures>({
  vigilancia: async ({ page }, usar) => {
    const v = { errores: [] as string[], fuera: [] as string[], permitidos: [] as RegExp[] }
    page.on('console', (m) => { if (m.type() === 'error') v.errores.push(m.text()) })
    page.on('pageerror', (e) => v.errores.push(`pageerror: ${e.message}`))
    page.on('request', (r) => {
      const u = r.url()
      if (!/^http:\/\/127\.0\.0\.1:\d+\//.test(u) && !u.startsWith('data:')) v.fuera.push(u)
    })
    await usar(v)
    const errores = v.errores.filter((e) => !v.permitidos.some((p) => p.test(e)))
    expect(v.fuera, 'peticiones fuera de 127.0.0.1').toEqual([])
    expect(errores, 'errores en la consola').toEqual([])
  },
  abrir: async ({ vigilancia }, usar) => {
    void vigilancia
    const procesos: Proceso[] = []
    const carpetas: string[] = []
    const paginas: Page[] = []
    await usar(async (page, o = {}) => {
      paginas.push(page)
      const tmp = mkdtempSync(join(tmpdir(), 'talos-ventana-prueba-'))
      carpetas.push(tmp)
      const { proyecto, estado } = crearProyecto(tmp, o.variante ?? 'completo')
      const estatico = await lanzar(process.execPath, [join(RAIZ, 'pruebas/herramientas/servidor-estatico.mjs')])
      procesos.push(estatico)
      const url = String(estatico.linea.url)
      const args = ['--proyecto', proyecto, '--origen', url]
      if (!o.sinEstado) args.push('--estado', estado)
      let pega = await lanzar(process.execPath, [join(RAIZ, 'pruebas/servidor-pega.mjs'), ...args], { TALOS_PEGA_CLAVE: CLAVE_FIJA })
      procesos.push(pega)
      const puerto = Number(/:(\d+)$/.exec(String(pega.linea.url))![1])
      if (o.puente !== false) {
        await page.addInitScript((c) => {
          Object.defineProperty(window, 'talos', { value: Object.freeze({ ...c, ...((window as any).__talosPuenteExtra?.() ?? {}) }), writable: false })
        }, { url: String(pega.linea.url), clave: String(pega.linea.clave), version: String(pega.linea.version), pruebas: o.pruebas !== false })
      }
      await page.goto(`${url}/index.html${o.hash ?? ''}`)
      const abierto: Abierto = {
        proyecto, estado, pega, estatico, url, puerto,
        matarServicio: async () => {
          const h = abierto.pega.hijo
          await new Promise<void>((r) => { h.once('exit', () => r()); h.kill('SIGKILL') })
        },
        relanzarServicio: async () => {
          pega = await lanzar(process.execPath, [join(RAIZ, 'pruebas/servidor-pega.mjs'), ...args, '--puerto', String(puerto)], { TALOS_PEGA_CLAVE: CLAVE_FIJA })
          procesos.push(pega)
          abierto.pega = pega
        },
      }
      return abierto
    })
    // Primero se cierra la página: si no, al parar el servicio cortaría su flujo de eventos a medias.
    for (const p of paginas) await p.close()
    for (const p of procesos) await parar(p)
    for (const c of carpetas) rmSync(c, { recursive: true, force: true })
  },
})

export { expect }

/** Espera a que el visor haya dibujado la carga número `version` (o cualquiera si no se da). */
export async function esperarDibujo(page: Page, version = 1): Promise<void> {
  await page.waitForFunction((v) => {
    const p = (window as unknown as { __talosPruebas?: { versionDibujada: number } }).__talosPruebas
    return !!p && p.versionDibujada >= v
  }, version, { timeout: 90_000 })
  // Y que la GPU por software haya acabado lo encolado y la página vuelva a pintar (N-10: ver `trasPrimeraImagen`).
  await gpuAlDia(page)
}

/** Abre la lista de piezas del visor si está plegada (empieza plegada en pantallas de menos de 2200 px). */
export async function abrirLista(page: Page): Promise<void> {
  const cab = page.locator('.lista-cuerpos__cabecera')
  if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
}

/** Pulsa la fila de una simulación, desplegando antes su tipo si está plegado (con varias piezas, una fila por tipo). */
export async function pulsarSimulacion(page: Page, id: string): Promise<void> {
  const fila = page.locator(`button[data-simulacion="${id}"]`)
  await desplegarSimulaciones(page)
  await fila.click()
}

/** Despliega los tipos que tengan varias líneas, para ver todas las simulaciones. */
export async function desplegarSimulaciones(page: Page): Promise<void> {
  await page.locator('[data-apartado="simulaciones"] button[data-simulacion], [data-apartado="simulaciones"] [data-hechas]').first().waitFor()
  for (const g of await page.locator('[data-hace="desplegar-tipo"][aria-expanded="false"]').all()) await g.click()
}
