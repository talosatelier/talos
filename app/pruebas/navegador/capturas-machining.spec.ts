// Pictures of «Machining» at each step, in both languages, light and dark, wide and narrow, and with a frame, to look at them. Only when
// asked for; they compare nothing:
//   TALOS_SCREENSHOTS=<folder> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-machining.spec
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { onMachining, putMachiningBridge } from './puente-machining.ts'

const out = process.env.TALOS_SCREENSHOTS
const CASES = [
  ...(['es', 'en'] as const).flatMap((lang) => (['claro', 'oscuro'] as const).flatMap((theme) => [1440, 1100].map((width) => ({ lang, theme, width, style: 'hoy' })))),
  ...['marco', 'piezas', 'mesa'].flatMap((style) => (['claro', 'oscuro'] as const).map((theme) => ({ lang: 'es' as const, theme, width: 1440, style }))),
  { lang: 'es' as const, theme: 'claro' as const, width: 2400, style: 'hoy' },
]
for (const { lang, theme, width, style } of CASES) {
  test.describe(`${lang} ${theme} ${width} ${style}`, () => {
    test.skip(!out, 'only when pictures are asked for (TALOS_SCREENSHOTS=<folder>)')
    test.use({ locale: lang === 'es' ? 'es-ES' : 'en-US', viewport: { width, height: 900 } })
    test('«Machining» at each step', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      await putMachiningBridge(page, { picks: 'plate.dxf' })
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      const tail = `${lang}_${theme}_${width}${style === 'hoy' ? '' : `_${style}`}`
      const photo = async (what: string) => {
        await page.mouse.move(2, 600)
        await dormir(300)
        await page.screenshot({ path: `${out}/${what}_${tail}.png` })
      }
      const hace = (x: string) => page.locator(`[data-hace="${x}"]`)
      const next = async (step: string) => {
        await hace('machining-next').click()
        await expect(page.locator(`[data-machining="${step}"]`)).toBeVisible()
      }
      try {
        await trasPrimeraImagen(page)
        // On a tall or wide window they are already in sight.
        if (!(await page.locator('[data-cuerpo="tapa"]').isVisible())) await hace('desplegar-piezas').click()
        await page.locator('[data-cuerpo="tapa"]').click()
        await expect(hace('machine-this-part')).toBeVisible()
        await photo('00_window')
        await hace('machining').click()
        await photo('01_part_empty')
        await hace('machining-assembly-part').first().click()
        await expect(page.locator('[data-machining-ask]').first()).toBeVisible()
        await photo('01b_part_of_the_robot')
        await page.locator('[data-value="library"]').click()
        await photo('02_library')
        await page.locator('[data-part="servo_bracket"]').click()
        await expect(page.locator('[data-part-shown]')).toBeVisible()
        await photo('03_part')
        await next('stock')
        await page.locator('[data-value="own"]').click()
        await photo('04_stock')
        await next('machine')
        await photo('05_machine_empty')
        await hace('machining-machine').first().check()
        await photo('05_machine')
        await next('tools')
        await hace('machining-tool-edit').first().click()
        await photo('06_tools')
        await next('generate')
        await photo('07_generate')
        await onMachining(page, (s) => { s.options.waits = true })
        await dormir(500)
        await hace('machining-generate').click()
        await photo('08_running')
        await onMachining(page, (s) => { s.put({ fallo: { do: 'plan', part: s.asked.at(-1).part, texto: 'No hay ninguna broca de 2,5 mm en tu almacén: los cuatro agujeros se quedan sin hacer.', codigo: 'no_tool' } }) })
        await photo('09_failed')
        await dormir(500)
        await hace('machining-generate').click()
        await onMachining(page, (s) => s.finish())
        await expect(page.locator('[data-plan]')).toBeVisible()
        await photo('10_plan')
        await page.locator('[data-step="machine"] button').click()
        await hace('machining-machine-has').first().check()
        await page.locator('[data-step="simulate"] button').click()
        await photo('11_outdated')
        await page.locator('[data-step="part"] button').click()
        await page.locator('[data-value="imported"]').click()
        await hace('machining-import').click()
        await onMachining(page, (s) => s.finish())
        await expect(hace('machining-thickness')).toBeVisible()
        await photo('12_imported')
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  })
}
