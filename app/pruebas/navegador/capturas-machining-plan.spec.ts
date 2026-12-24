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
    test('what is said before cutting, and a plan that is no longer given', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      const server = await putMachiningBridge(page)
      const says = (code: string, en: string, es: string, more: object = {}) => ({ code, level: 'warning', at: null, text: { en, es }, ...more })
      const keep = server.plans.set.bind(server.plans)
      server.plans.set = (id, made) => {
        const { plan } = made
        Object.assign(plan.second_opinion, { state: 'differs', text: { en: 'CAMotics leaves 3 750 mm³ more than TALOS: look at both before cutting.', es: 'A CAMotics le quedan 3750 mm³ más que a TALOS: mira los dos antes de cortar.' } })
        plan.notices.push(says('thin_grip', 'In setup 2 there is only a thin wall under the part.', 'En el montaje 2, debajo de la pieza solo hay una pared fina.'))
        for (const i of [2, 5]) plan.operations[i].notices.push(says('over_power', 'It asks for 53 W and about 42 W get there: the spindle may stop.', 'Pide 53 W y llegan unos 42 W: el husillo se puede parar.'))
        for (const o of plan.operations) o.notices.push(says('spindle_unknown', 'The power of your spindle is not known.', 'No se sabe la potencia de tu husillo.'))
        for (const i of [1, 2, 3, 4]) plan.simulation.checks.push(says('leftover', `0.${i} mm are left in a corner.`, `Quedan 0,${i} mm en un rincón.`, { op: 's1-rough-1', setup: 's1', value_mm: i / 10 }))
        made.files.set('plan.json', Buffer.from(JSON.stringify(plan)))
        return keep(id, made)
      }
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      const hace = (x: string) => page.locator(`[data-hace="${x}"]`)
      const step = (x: string) => page.locator(`[data-step="${x}"] button`)
      const photo = async (what: string) => {
        await page.mouse.move(2, 600)
        await dormir(400)
        await page.screenshot({ path: `${out}/${what}_${lang}_${theme}_${width}x${height}${style === 'hoy' ? '' : `_${style}`}.png` })
      }
      try {
        await trasPrimeraImagen(page)
        await hace('machining').click()
        await page.locator('[data-value="library"]').click()
        await page.locator('[data-part="servo_bracket"]').click()
        await expect(page.locator('[data-part-shown]')).toBeVisible()
        await hace('machining-next').click()
        await photo('f6_1_block')
        await page.locator('[data-value="own"]').click()
        await photo('f6_2_block_own')
        await hace('machining-next').click()
        await hace('machining-machine').first().check()
        await page.locator('.machining-field--helped').first().scrollIntoViewIfNeeded()
        await photo('f6_2b_power')
        await hace('machining-next').click()
        await hace('machining-next').click()
        await hace('machining-generate').click()
        await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible()
        await step('simulate').click()
        await page.locator('[data-plan-dry-run]').scrollIntoViewIfNeeded()
        await photo('f6_3_dry_run')
        await step('export').click()
        await photo('f6_4_look_first')
        await page.locator('[data-plan-before]').last().scrollIntoViewIfNeeded()
        await page.locator('[data-plan-before] [data-campo="measured"]').fill(lang === 'es' ? '13,2' : '13.2')
        await photo('f6_5_before_a_file')
        await step('simulate').click()
        server.left = 'changed'
        await step('export').click()
        await expect(page.locator('[data-plan-held="touched"]')).toBeVisible()
        await photo('f6_6_touched')
        server.plans.get('servo_bracket').plan.rules = 1
        server.plans.get('servo_bracket').files.set('plan.json', Buffer.from(JSON.stringify(server.plans.get('servo_bracket').plan)))
        server.plans.set('servo_bracket_1', structuredClone({ ...server.plans.get('servo_bracket') }))
        await step('simulate').click()
        await step('export').click()
        await hace('plan-ver-el-nuevo').click()
        await expect(page.locator('[data-machining-bar="outdated"]')).toBeVisible()
        await step('export').click()
        await expect(page.locator('[data-plan-held="rules"]')).toBeVisible()
        await photo('f6_7_other_rules')
        await step('part').click()
        await page.locator('[data-machining-plans]').scrollIntoViewIfNeeded()
        await photo('f6_8_list')
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  })
}
