// «Machining» with the real program instead of the stand-in: a part of the library, from choosing it to its files. It needs the Python with
// CadQuery and takes minutes, so it only runs when it is given one:
//   TALOS_REAL_PYTHON=<python> [TALOS_CAPTURAS=<folder>] npx playwright test --config pruebas/electron/playwright.config.ts machining-real
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { readPlan } from '../../src/machining/read.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'

const python = process.env.TALOS_REAL_PYTHON
const out = process.env.TALOS_CAPTURAS
const MINUTES = 60_000

for (const part of ['servo_bracket', 'bearing_608']) {
  test(`${part}: chosen, looked at, planned by the real program, shown whole and printed`, async ({ carpeta }) => {
    test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
    test.setTimeout(12 * MINUTES)
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], {
      TALOS_PYTHON: python!, TALOS_TRABAJADORES: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
    })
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
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      expect(await ventana.evaluate(async (id) => { const m = (window as any).talosMachining; const { sha256 } = await m.leer({ id, file: 'plan.json' }); return m.pdf({ id, sha256, lang: 'es' }) }, id)).toEqual({ ok: true, file: `machining/${id}/sheet.es.pdf` })
      expect(readFileSync(join(all, id, 'sheet.es.pdf')).length).toBeGreaterThan(5000)
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      expect((await ventana.evaluate(() => (window as any).talosMachining.lista())).plans.map((p: { id: string; design: string }) => p.id)).toEqual([id])
      expect(errores).toEqual([])
    } finally {
      await app.close().catch(() => undefined)
    }
  })
}
