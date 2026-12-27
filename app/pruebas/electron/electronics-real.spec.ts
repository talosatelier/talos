// «Electronics» with the real program instead of the stand-in, and the example that comes with TALOS: from opening it to a pin of a chip.
// It only runs when it is given a Python:
// With TALOS_REAL_PROJECT=<folder>, the first design of that project too: its `electronics` folder is copied to the one of the test.
//   TALOS_REAL_PYTHON=<python> [TALOS_SCREENSHOTS=<folder>] npx playwright test --config pruebas/electron/playwright.config.ts electronics-real
import { appendFileSync, cpSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'

const python = process.env.TALOS_REAL_PYTHON
const out = process.env.TALOS_SCREENSHOTS
const from = process.env.TALOS_REAL_PROJECT

/* eslint-disable @typescript-eslint/no-explicit-any */
test('the example that comes with TALOS: opened by the real program, in 3D, its schematic and the pins of a chip', async ({ carpeta }) => {
  test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
  test.setTimeout(6 * 60_000)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const photo = async (what: string) => { if (out) await ventana.screenshot({ path: `${out}/real_${what}.png` }) }
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('electronics').click()
    await expect(hace('electronics-open-example')).toBeEnabled({ timeout: 60_000 })
    await photo('1_start')
    await hace('electronics-open-example').click()
    await expect(ventana.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 4 * 60_000 })
    await expect(ventana.locator('[data-wiring-failed]')).toHaveCount(0)
    const drawn = await ventana.evaluate(() => (window as any).__wiringViewer.state() as { components: number; wires: number })
    // All that the example has: if it changes, these change with it. The CAN cables carry no ground (D-443).
    expect([drawn.components, drawn.wires]).toEqual([33, 98])
    await expect(ventana.locator('.electronics-paper p').last().locator('.insignia--mirar')).toBeVisible()
    await photo('2_wiring')
    await ventana.locator('.electronics__head [data-view="schematic"]').click()
    await expect(ventana.locator('[data-bus]')).not.toHaveCount(0)
    await photo('3_schematic')
    await ventana.locator('[data-section="boards"] [data-hace="electronics-section"]').click()
    await ventana.locator('[data-component="knee_l"]').click()
    await expect(ventana.locator('[data-inside] [data-main]')).toBeVisible()
    await photo('4_board')
    await ventana.locator('.pinout__which [role="radio"]').nth(1).click()
    await ventana.locator('.pinout [data-pin]').first().click()
    await expect(ventana.locator('[data-card^="pin:knee_l:"]')).toBeVisible()
    await photo('5_pin')
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('a design of a project, with the parts it brings: opened by the real program, and opened again when one of them changes', async ({ carpeta }) => {
  test.skip(!python || !from, 'only with TALOS_REAL_PYTHON=<python> and TALOS_REAL_PROJECT=<folder>')
  test.setTimeout(6 * 60_000)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const own = join(proyecto, 'electronics')
  cpSync(join(from!, 'electronics'), own, { recursive: true })
  const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const photo = async (what: string) => { if (out) await ventana.screenshot({ path: `${out}/real_project_${what}.png` }) }
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('electronics').click()
    await expect(ventana.locator('[data-design]')).toHaveCount(readdirSync(own).filter((x) => x.endsWith('.json')).length)
    await ventana.locator('[data-design]').first().click()
    await expect(ventana.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 4 * 60_000 })
    await expect(ventana.locator('[data-wiring-failed]')).toHaveCount(0)
    await photo('1_wiring')
    await ventana.locator('.electronics__head [data-view="schematic"]').click()
    await expect(ventana.locator('[data-schematic=""] .electronics-block').first()).toBeVisible()
    await photo('2_schematic')
    const parts = join(own, 'parts')
    appendFileSync(join(parts, readdirSync(parts)[0]!), '\n')
    await hace('electronics-leave').click()
    await hace('electronics').click()
    await expect(hace('electronics-reopen')).toBeVisible()
    await photo('3_changed')
    await hace('electronics-reopen').click()
    await expect(hace('electronics-reopen')).toHaveCount(0, { timeout: 60_000 })
    await expect(ventana.locator('[data-schematic=""]')).toBeVisible()
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})
