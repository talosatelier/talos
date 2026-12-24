// Pictures of the plan on screen, in both languages, light and dark, wide and narrow, and with a frame, to look at them. Only when asked
// for; they compare nothing:
//   TALOS_SCREENSHOTS=<folder> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-machining-plan
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { putMachiningBridge } from './puente-machining.ts'

const out = process.env.TALOS_SCREENSHOTS
const CASES = [
  ...(['es', 'en'] as const).flatMap((lang) => (['claro', 'oscuro'] as const).flatMap((theme) => [1440, 1100].map((width) => ({ lang, theme, width, height: 900, style: 'hoy' })))),
  ...['marco', 'piezas', 'mesa'].flatMap((style) => (['claro', 'oscuro'] as const).map((theme) => ({ lang: 'es' as const, theme, width: 1440, height: 900, style }))),
  { lang: 'es' as const, theme: 'claro' as const, width: 2400, height: 1300, style: 'hoy' },
  { lang: 'en' as const, theme: 'oscuro' as const, width: 1100, height: 640, style: 'marco' },
]
for (const { lang, theme, width, height, style } of CASES) {
  test.describe(`${lang} ${theme} ${width} ${style}`, () => {
    test.skip(!out, 'only when pictures are asked for (TALOS_SCREENSHOTS=<folder>)')
    test.use({ locale: lang === 'es' ? 'es-ES' : 'en-US', viewport: { width, height } })
    test('the plan', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      const server = await putMachiningBridge(page)
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      const hace = (x: string) => page.locator(`[data-hace="${x}"]`)
      const photo = async (what: string) => {
        await page.mouse.move(2, 600)
        await dormir(400)
        await page.screenshot({ path: `${out}/${what}_${lang}_${theme}_${width}x${height}${style === 'hoy' ? '' : `_${style}`}.png` })
      }
      const generated = async (made: string | null) => {
        await expect.poll(() => page.locator('[data-plan]').getAttribute('data-plan')).not.toBe(made)
        await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible()
      }
      try {
        await trasPrimeraImagen(page)
        await hace('machining').click()
        await page.locator('[data-value="library"]').click()
        await page.locator('[data-part="servo_bracket"]').click()
        await expect(page.locator('[data-part-shown]')).toBeVisible()
        await hace('machining-next').click()
        await hace('machining-next').click()
        await hace('machining-machine').first().check()
        await hace('machining-next').click()
        await hace('machining-next').click()
        await hace('machining-generate').click()
        await generated('')
        await photo('1_plan')
        await page.locator('[data-op="s1-rough-1"]').click()
        await hace('plan-recorrido').focus()
        for (let i = 0; i < 35; i++) await page.keyboard.press('ArrowRight')
        await page.locator('[data-campo="ap_mm"]').fill(lang === 'es' ? '4,5' : '4.5')
        await page.locator('[data-campo="ap_mm"]').press('Enter')
        await page.locator('[data-campo="fz_mm"]').fill(lang === 'es' ? '0,1' : '0.1')
        await photo('2_changed')
        await page.locator('[data-plan-point="8"]').scrollIntoViewIfNeeded()
        await photo('3_changed_below')
        await page.locator('[data-op="s1-contour_finish-1"]').click()
        await page.locator('[data-plan-detail] [data-plan-touch]').scrollIntoViewIfNeeded()
        await photo('3b_touch')
        await page.locator('[data-step="simulate"] button').click()
        await photo('4_simulate')
        await page.locator('[data-step="export"] button').click()
        await page.locator('[data-plan-safe]').first().check()
        await photo('5_export')
        await page.locator('[data-step="generate"] button').click()
        server.how = 'blocked'
        await page.locator('[data-machining-bar] [data-hace="machining-generate"]').click()
        await expect(page.locator('[data-machining-bar="pending"]')).toHaveCount(0)
        await page.locator('[data-step="simulate"] button').click()
        await page.locator('[data-plan-check="gouge"]').click()
        await photo('6_fault')
        await page.locator('[data-step="export"] button').click()
        await photo('7_no_files')
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  })
}
