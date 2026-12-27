// Pictures of «Electronics», in both languages, light and dark, wide and narrow, to look at them. Only when asked for; they compare nothing:
//   TALOS_SCREENSHOTS=<folder> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-electronics.spec
// With TALOS_ELECTRONICS_PREVIEW=<folder>, what the real program left there instead of the made-up leg; its board to look at, TALOS_ELECTRONICS_BOARD.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { putElectronicsBridge } from './puente-electronics.ts'
import type { Opened } from '../../src/electronics/types.ts'

const out = process.env.TALOS_SCREENSHOTS
const preview = process.env.TALOS_ELECTRONICS_PREVIEW
const board = process.env.TALOS_ELECTRONICS_BOARD ?? 'knee'
const only = process.env.TALOS_ELECTRONICS_ONLY
const CASES = (['es', 'en'] as const).flatMap((lang) => (['claro', 'oscuro'] as const).flatMap((theme) => [[1600, 1000], [1280, 800]].map(([width, height]) => ({ lang, theme, width: width!, height: height! }))))
for (const { lang, theme, width, height } of CASES) {
  const tail = `${lang}_${theme}_${width}`
  test.describe(tail, () => {
    test.skip(!out || (only !== undefined && !only.split(',').includes(tail)), 'only when pictures are asked for (TALOS_SCREENSHOTS=<folder>)')
    test.use({ locale: lang === 'es' ? 'es-ES' : 'en-US', viewport: { width, height } })
    test('«Electronics», view by view', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      page.setDefaultTimeout(30_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: 'hoy', acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      const example = preview ? JSON.parse(readFileSync(join(preview, 'design.json'), 'utf8')) as Opened : undefined
      const server = await putElectronicsBridge(page, {}, example)
      if (preview) server.leaves = () => new Map(readdirSync(preview).map((f) => [f, readFileSync(join(preview, f))]))
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      const photo = async (what: string) => {
        await page.mouse.move(2, height - 200)
        await dormir(300)
        await page.screenshot({ path: `${out}/${what}_${tail}.png` })
      }
      const hace = (x: string) => page.locator(`[data-hace="${x}"]`)
      const title = (section: string) => page.locator(`[data-section="${section}"] [data-hace="electronics-section"]`)
      const scroll = (to: string) => page.locator(to).first().evaluate((el) => el.scrollIntoView({ block: 'start' }))
      try {
        await trasPrimeraImagen(page)
        await hace('electronics').click()
        await expect(hace('electronics-open-example')).toBeVisible()
        await photo('01_start')
        await hace('electronics-open-example').click()
        await expect(page.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 90_000 })
        await photo('02_wiring')
        // The column alone: what is seen of it on opening, and with a pin chosen.
        const column = page.locator('.electronics-panel')
        await column.screenshot({ path: `${out}/02c_column_closed_${tail}.png` })
        await hace('electronics-assumed').click()
        await photo('02b_band_open')
        await hace('electronics-assumed').click()
        await page.locator('[data-view="schematic"]').click()
        await expect(page.locator('[data-schematic]')).toBeVisible()
        await photo('03_schematic_all')
        await page.locator('.schematic').evaluate((el) => el.scrollTo(0, el.scrollHeight))
        await photo('03b_schematic_all_end')
        await page.locator(`[data-block="${board}"] [data-rove]`).first().click()
        await expect(page.locator(`[data-schematic="${board}"]`)).toBeVisible()
        await photo('04_schematic_board')
        // Its card with all of it open: the window is made as tall as it takes.
        const card = page.locator('[data-card]')
        if (await hace('electronics-conditions').count() > 0) await hace('electronics-conditions').click()
        for (const b of await card.locator('[data-hace="electronics-cite"]').all()) await b.click()
        await page.setViewportSize({ width, height: 2600 })
        await photo('04b_card_open')
        await page.setViewportSize({ width, height })
        await scroll('[data-inside]')
        await photo('05_inside')
        await scroll('.pinout')
        await photo('06_pinout')
        await page.locator('.pinout__which [role="radio"]').nth(1).click()
        await scroll('.pinout')
        await photo('07_pinout_chip')
        await page.locator('[data-pin]').nth(3).click()
        await photo('08_pin')
        // One that takes its supply, if the board has it.
        const takes = page.locator('[data-pin="U3.VBAT"]')
        if (await takes.count() > 0) {
          await takes.first().click()
          await photo('08b_pin_that_takes')
        }
        await page.locator('[data-view="wiring"]').first().click()
        await dormir(400)
        await photo('09_wiring_pin')
        await column.screenshot({ path: `${out}/02d_column_pin_${tail}.png` })
        // A build without the rules (src/electronics/rules.ts) has nothing of theirs to go to.
        if (await hace('electronics-to-dangers').count() > 0) {
          await hace('electronics-to-dangers').click()
          await photo('09b_dangers')
        }
        if (await hace('electronics-to-findings').count() > 0) await hace('electronics-to-findings').click()
        await photo('10_findings')
        // The whole column with all of it open, in a window as tall as it takes.
        for (const section of ['findings', 'dangers', 'never', 'boards', 'about']) if (await title(section).count() > 0 && await title(section).getAttribute('aria-expanded') === 'false') await title(section).click()
        for (const b of await hace('electronics-finding').all()) await b.click()
        await page.setViewportSize({ width, height: 5400 })
        await page.locator('.electronics-panel .panel__cuerpo').evaluate((el) => el.scrollTo(0, 0))
        await photo('10b_column')
        await page.setViewportSize({ width, height })
        // The finding that speaks of most things, with all of them lit.
        const light = hace('electronics-light')
        const many = await light.evaluateAll((all) => all.map((x) => Number(/\d+/.exec(x.textContent ?? '')?.[0] ?? 0)))
        if (many.length > 0) {
          await light.nth(many.indexOf(Math.max(...many))).click()
          await dormir(400)
          await photo('11_lit')
        }
        // A wire, wherever it is named: on the button of a finding, in the list of its line, in its card and under the pointer.
        const point = page.locator('[data-hace="electronics-point"]:has(.electronics-wire)').first()
        if (await point.count() > 0) {
          await point.click()
          await photo('12_wire_of_a_finding')
        }
        await page.locator(`[data-component="${board}"]`).click()
        for (const to of ['net', 'wire']) {
          await card.locator(`[data-hace="electronics-go"][data-to^="${to}:"]`).last().click()
          if (to === 'net') await card.locator('[data-to^="wire:"]').first().evaluate((el) => el.scrollIntoView({ block: 'center' }))
          await photo(`13_${to}`)
        }
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  })
}
