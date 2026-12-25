// «Machining» with the real program instead of the stand-in: a part of the library, from choosing it to its files. It needs the Python with
// CadQuery and takes minutes, so it only runs when it is given one. And a part from a file that changes meanwhile:
//   TALOS_REAL_PYTHON=<python> [TALOS_SCREENSHOTS=<folder>] npx playwright test --config pruebas/electron/playwright.config.ts machining-real
import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { ElectronApplication } from '@playwright/test'
import { readPlan } from '../../src/machining/read.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'

const python = process.env.TALOS_REAL_PYTHON
const out = process.env.TALOS_SCREENSHOTS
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

// The femur cannot be held in flat jaws: it comes with tabs already chosen. The first machine has not enough power for the drill of the
// housing of the bearing, and gives no files of it.
for (const [part, holding, machine] of [['servo_bracket', 'vise', /LongMill MK2/], ['bearing_608', 'vise', /AltMill/], ['femur', 'tabs', /LongMill MK2/]] as const) {
  test(`${part}: chosen, looked at, planned by the real program, shown whole and printed`, async ({ carpeta }) => {
    test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
    test.setTimeout(12 * MINUTES)
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
      TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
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
      await ventana.getByRole('radio', { name: machine }).check()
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
  const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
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

test('a part of an assembly, from a real STEP: whatever changes under it, the files are only given while it is still the one that was planned', async ({ carpeta }) => {
  test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
  test.setTimeout(12 * MINUTES)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const lid = join(proyecto, 'parts', 'tapa.step')
  /** Two plates that are not the same one, each in a real STEP. */
  const [small, large] = [6, 10].map((d) => {
    const path = join(carpeta, `${d}.step`)
    execFileSync(python!, ['-c', `import cadquery as cq; cq.exporters.export(cq.Workplane().box(50, 30, 8).faces('>Z').workplane().hole(${d}), ${JSON.stringify(path)})`])
    return readFileSync(path)
  }) as [Buffer, Buffer]
  writeFileSync(lid, small)
  writeFileSync(join(proyecto, 'parts', 'soporte.step'), large)
  const { app, ventana } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  await withoutScreen(app, '')
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const step = (x: string) => ventana.locator(`[data-step="${x}"] button`)
  const held = (x: string) => ventana.locator(`[data-plan-held="${x}"]`)
  /** Out of «Export» and in again: it is looked at again. */
  const again = async () => { await step('simulate').click(); await step('export').click() }
  const press = async () => {
    for (const x of await ventana.locator('[data-plan-safe]').all()) await x.check()
    await hace('plan-ensenar-ficheros').click()
  }
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('machining').click()
    await ventana.locator('[data-hace="machining-assembly-part"]', { hasText: 'tapa' }).click()
    const size = ventana.locator('[data-machining-part="tapa"] [data-part-size]')
    await expect(size).toBeVisible({ timeout: 2 * MINUTES })
    await step('stock').click()
    await hace('machining-material').first().check()
    await step('machine').click()
    await ventana.getByRole('radio', { name: /AltMill/ }).check()

    // It changes after having been looked at.
    writeFileSync(lid, large)
    await step('generate').click()
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-part-news]')).toBeVisible({ timeout: 2 * MINUTES })
    await expect(size).toBeVisible({ timeout: 2 * MINUTES })
    await step('generate').click()
    await ventana.waitForTimeout(500)
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-plan]')).toBeVisible({ timeout: 9 * MINUTES })

    await step('export').click()
    await press()
    await expect.poll(() => shown(app)).toHaveLength(1)
    // With «Export» open: the button is still on, and what stops it is the app.
    writeFileSync(lid, small)
    await press()
    await expect(held('changed')).toBeVisible({ timeout: 30_000 })
    writeFileSync(lid, large)
    await again()
    await expect(ventana.locator('[data-plan-held]')).toHaveCount(0)

    // The assembly gives that part another STEP; its own is still there, untouched. Then it has no such part, and then it cannot be read.
    const bank = join(proyecto, 'banco.json')
    const text = readFileSync(bank, 'utf8')
    for (const [as, why] of [[text.replaceAll('parts/tapa.step', 'parts/base.stl'), 'changed'], [text.replaceAll('"tapa"', '"lid"'), 'gone'], ['{ broken', null]] as const) {
      writeFileSync(bank, as)
      await again()
      await expect(why === null ? ventana.locator('[data-plan-held]') : held(why)).toBeVisible({ timeout: 30_000 })
      await expect(hace('plan-ensenar-ficheros')).toBeDisabled()
    }
    writeFileSync(bank, text)
    await again()
    await expect(ventana.locator('[data-plan-held]')).toHaveCount(0, { timeout: 30_000 })
    await press()
    await expect.poll(() => shown(app)).toHaveLength(2)

    // The service of the project dies at that very moment.
    for (const x of await ventana.locator('[data-plan-safe]').all()) await x.check()
    await app.evaluate(() => { process.kill((globalThis as any).__talos.servidorPid(), 'SIGKILL') })
    const id = readdirSync(join(proyecto, 'machining')).find((x) => existsSync(join(proyecto, 'machining', x, 'plan.json')))!
    expect(await ventana.evaluate(async (id) => { const m = (window as any).talosMachining; const { sha256 } = await m.leer({ id, file: 'plan.json' }); return (await m.ensenar({ id, sha256, confirmed: true })).codigo }, id)).toBe('otro_diseno')
    expect(await shown(app)).toHaveLength(2)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('a round part in the vise, as the app comes: no files, and one press cuts it from a sheet, with files; the next session is in the vise again', async ({ carpeta }) => {
  test.skip(!python, 'only with TALOS_REAL_PYTHON=<python>')
  test.setTimeout(12 * MINUTES)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const file = join(carpeta, 'spacer.step')
  execFileSync(python!, ['-c', `import cadquery as cq; cq.exporters.export(cq.Workplane().circle(12.5).circle(4).extrude(12), ${JSON.stringify(file)})`])
  const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: python!, TALOS_WORKERS: join(RAIZ, '..', 'workers'), DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  await withoutScreen(app, file)
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const step = (x: string) => ventana.locator(`[data-step="${x}"] button`)
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('machining').click()
    await ventana.locator('[data-value="imported"]').click()
    await hace('machining-import').click()
    await expect(ventana.locator('[data-machining-part="spacer.step"] [data-part-size]')).toBeVisible({ timeout: 2 * MINUTES })
    await step('stock').click()
    await ventana.getByRole('radio', { name: /POM/ }).check()
    await step('machine').click()
    await ventana.getByRole('radio', { name: /3018/ }).check()
    await step('generate').click()
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-plan]')).toBeVisible({ timeout: 9 * MINUTES })
    await step('export').click()
    await expect(ventana.locator('[data-plan-no-files="blocked"]')).toBeVisible()
    await expect(ventana.locator('[data-plan-danger="round_outline"]')).toBeVisible()
    if (out) await ventana.screenshot({ path: `${out}/real_round_1.png` })
    await ventana.waitForTimeout(500)      // it takes no notice of a click right after something ended
    await hace('plan-cut-from-sheet').click()
    await expect(ventana.locator('[data-plan-file]').first()).toBeVisible({ timeout: 9 * MINUTES })
    await expect(ventana.locator('[data-plan-no-files], [data-plan-danger]')).toHaveCount(0)
    if (out) await ventana.screenshot({ path: `${out}/real_round_2.png` })
    const plan = readPlan(JSON.parse(readFileSync(join(proyecto, 'machining', 'spacer-pom', 'plan.json'), 'utf8')))
    expect([plan.request.holding, plan.simulation.ok, plan.gcode.blocked]).toEqual(['tabs', true, []])
    // The plan of before is not left beside it: nobody had touched it.
    expect(readdirSync(join(proyecto, 'machining')).sort()).toEqual(['imported', 'spacer-pom'])
    expect(await ventana.evaluate(() => (JSON.parse(localStorage.getItem('talos-ventana-machining')!) as { holding: string }).holding)).toBe('vise')
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})
