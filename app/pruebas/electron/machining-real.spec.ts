// «Machining» with the real program instead of the stand-in: a part of the library, from choosing it to its files. It needs the Python with
// CadQuery and takes minutes, so it only runs when it is given one. And a part from a file that changes meanwhile:
//   TALOS_REAL_PYTHON=<python> [TALOS_CAPTURAS=<folder>] npx playwright test --config pruebas/electron/playwright.config.ts machining-real
import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, realpathSync } from 'node:fs'
import { join } from 'node:path'
import type { ElectronApplication } from '@playwright/test'
import { readPlan } from '../../src/machining/read.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'

const python = process.env.TALOS_REAL_PYTHON
const out = process.env.TALOS_CAPTURAS
const MINUTES = 60_000

/* eslint-disable @typescript-eslint/no-explicit-any */
/** Nothing opens on the screen: the folder is only written down, and the dialog of the system gives that file. */
const withoutScreen = async (app: ElectronApplication, file: string) => {
  expect(await app.evaluate(({ shell, dialog }, file) => {
    const g = globalThis as any
    g.__shown = []
    const show = (x: string) => { g.__shown.push(x) }
    const pick = async () => ({ canceled: false, filePaths: [file] })
    shell.showItemInFolder = show
    shell.openPath = async () => { throw new Error('openPath') }
    dialog.showOpenDialog = pick as any
    return shell.showItemInFolder === show && dialog.showOpenDialog === (pick as any)
  }, file)).toBe(true)
}
const shown = (app: ElectronApplication) => app.evaluate(() => (globalThis as any).__shown as string[])

// The femur cannot be held in flat jaws: it comes with tabs already chosen.
for (const [part, holding] of [['servo_bracket', 'vise'], ['bearing_608', 'vise'], ['femur', 'tabs']] as const) {
  test(`${part}: chosen, looked at, planned by the real program, shown whole and printed`, async ({ carpeta }) => {
    test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
    test.setTimeout(12 * MINUTES)
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], {
      TALOS_PYTHON: python!, TALOS_TRABAJADORES: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
    })
    await withoutScreen(app, '')
    const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
    const step = (x: string) => ventana.locator(`[data-step="${x}"] button`)
    const photo = async (what: string) => { if (out) await ventana.screenshot({ path: `${out}/real_${part}_${what}.png` }) }
    try {
      await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
      await hace('machining').click()
      await ventana.locator('[data-value="library"]').click()
      await expect(ventana.locator('[data-part]')).not.toHaveCount(0, { timeout: 30_000 })
      await photo('1_library')
      await ventana.locator(`[data-part="${part}"]`).click()
      await expect(ventana.locator(`[data-machining-part="${part}"] [data-part-size]`)).toBeVisible({ timeout: 2 * MINUTES })
      await expect(ventana.locator('[data-part-shown]')).toBeVisible({ timeout: 30_000 })
      await photo('2_part')
      await hace('machining-drawing-big').click()
      await photo('2b_drawing')
      await hace('machining-next').click()
      await photo('3_stock')
      await hace('machining-next').click()
      await hace('machining-machine').first().check()
      await photo('4_machine')
      await step('tools').click()
      await photo('5_tools')
      await step('generate').click()
      await hace('machining-generate').click()
      await expect(ventana.locator('[data-plan], [data-machining-trouble]').first()).toBeVisible({ timeout: 9 * MINUTES })
      await photo('6_plan')
      await expect(ventana.locator('[data-plan]')).toBeVisible()
      const all = join(proyecto, 'machining')
      const id = readdirSync(all).find((x) => existsSync(join(all, x, 'plan.json')))!
      const plan = readPlan(JSON.parse(readFileSync(join(all, id, 'plan.json'), 'utf8')))
      await step('simulate').click()
      await expect(ventana.locator('[data-machining="simulate"]')).toBeVisible()
      await photo('7_simulate')
      await step('export').click()
      await expect(ventana.locator('[data-machining="export"]')).toBeVisible()
      await photo('8_export')
      expect(plan.operations.length).toBeGreaterThan(3)
      expect([plan.request.holding, plan.simulation.ok, plan.gcode.blocked]).toEqual([holding, true, []])
      // The files: only with the whole list ticked, and then their folder.
      await expect(hace('plan-ensenar-ficheros')).toBeDisabled()
      for (const x of await ventana.locator('[data-plan-safe]').all()) await x.check()
      await hace('plan-ensenar-ficheros').click()
      await expect.poll(() => shown(app)).toHaveLength(1)
      expect((await shown(app))[0]!.startsWith(join(realpathSync(all), id))).toBe(true)
      expect(await ventana.evaluate(async (id) => { const m = (window as any).talosMachining; const { sha256 } = await m.leer({ id, file: 'plan.json' }); return m.pdf({ id, sha256, lang: 'es' }) }, id)).toEqual({ ok: true, file: `machining/${id}/sheet.es.pdf` })
      expect(readFileSync(join(all, id, 'sheet.es.pdf')).length).toBeGreaterThan(5000)
      expect((await ventana.evaluate(() => (window as any).talosMachining.lista())).plans.map((p: { id: string; design: string }) => p.id)).toEqual([id])
      expect(errores).toEqual([])
    } finally {
      await app.close().catch(() => undefined)
    }
  })
}

test('a part from a file that changes: looked at again before planning, and the plan of the old one gives no files', async ({ carpeta }) => {
  test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
  test.setTimeout(12 * MINUTES)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const file = join(carpeta, 'plate.step')
  /** A plate with a hole of that diameter, in a real STEP. */
  const plate = (d: number, where: string) => execFileSync(python!, ['-c', `import cadquery as cq; cq.exporters.export(cq.Workplane().box(50, 30, 8).faces('>Z').workplane().hole(${d}), ${JSON.stringify(where)})`])
  plate(6, file)
  const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], {
    TALOS_PYTHON: python!, TALOS_TRABAJADORES: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  await withoutScreen(app, file)
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const step = (x: string) => ventana.locator(`[data-step="${x}"] button`)
  const size = ventana.locator('[data-machining-part="plate.step"] [data-part-size]')
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('machining').click()
    await ventana.locator('[data-value="imported"]').click()
    await hace('machining-import').click()
    await expect(size).toBeVisible({ timeout: 2 * MINUTES })
    const before = await size.textContent()
    await step('stock').click()
    await hace('machining-material').first().check()
    await step('machine').click()
    await hace('machining-machine').first().check()

    // It changes after having been looked at: there is no plan of what the person has not seen.
    const own = join(proyecto, 'machining', 'imported', 'plate.step')
    plate(10, own)
    await step('generate').click()
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-part-news]')).toBeVisible({ timeout: 2 * MINUTES })
    await expect(size).toBeVisible({ timeout: 2 * MINUTES })
    expect(await size.textContent()).not.toBe(before)
    expect(readdirSync(join(proyecto, 'machining'))).toEqual(['imported'])
    if (out) await ventana.screenshot({ path: `${out}/real_changed_1.png` })

    // Seen, it is planned. Changed once more, the files of that plan are not given.
    await step('generate').click()
    await ventana.waitForTimeout(500)      // «Generate» takes no notice of a click right after something ended
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-plan]')).toBeVisible({ timeout: 9 * MINUTES })
    plate(8, own)
    await step('export').click()
    for (const x of await ventana.locator('[data-plan-safe]').all()) if (await x.isEnabled()) await x.check()
    if (await hace('plan-ensenar-ficheros').isEnabled()) await hace('plan-ensenar-ficheros').click()
    await expect(ventana.locator('[data-plan-held="changed"], [data-machining-trouble]').first()).toBeVisible({ timeout: 30_000 })
    if (out) await ventana.screenshot({ path: `${out}/real_changed_2.png` })
    expect(await shown(app)).toEqual([])
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})
