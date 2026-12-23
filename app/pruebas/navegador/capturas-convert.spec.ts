// Screenshots of the notice of a project from an earlier TALOS, in both languages and in light and dark, to look at its shape.
// Only when asked for; they compare nothing:
//   TALOS_SCREENSHOTS=<folder> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-convert
import type { Page } from '@playwright/test'
import { tEn } from '../../src/idioma/idioma.ts'
import { expect, test } from './ayuda.ts'
import { ESPACIO_FALSO, ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const out = process.env.TALOS_SCREENSHOTS
const PROJECT = '/home/quien/talos-trex/proyecto'
const say = (page: Page, yes: boolean) => page.evaluate((y) => (window as any).__converting(y), yes)
const end = (page: Page, answer: object) => page.evaluate((r) => { (window as any).__converting(false); (window as any).__converted(r) }, answer)

for (const lang of ['es', 'en'] as const) for (const theme of ['claro', 'oscuro'] as const) {
  test.describe(`${lang} ${theme}`, () => {
    test.skip(!out, 'only when screenshots are asked for (TALOS_SCREENSHOTS=<folder>)')
    test.use({ locale: lang === 'es' ? 'es-ES' : 'en-US', viewport: { width: 1280, height: 800 } })
    const settings = { ajustes: { tema: theme, estilo: 'hoy', acento: 'azul', letra: 'normal' }, aviso: null }
    const notice = tEn(lang, 'principal.carpeta.proyectoViejo', { ruta: PROJECT })
    const answer = { ok: false, texto: `${notice} ${tEn(lang, 'principal.esp.siguesAntes')}`, convert: '00000000000000ee' }
    const failed = { ok: false, texto: tEn(lang, 'convert.failed', { project: PROJECT, why: tEn(lang, 'convert.why.noSpace') }), convert: '00000000000000ee' }

    test('the sheet', async ({ page, abrir }) => {
      await ponerPuenteFalso(page, { ajustes: settings, espacio: ESPACIO_FALSO, respuesta: answer, converts: true })
      await abrir(page)
      const shot = async (name: string) => { await page.mouse.move(2, 2); await page.waitForTimeout(250); await page.screenshot({ path: `${out}/${name}_${lang}_${theme}.png` }) }
      await page.locator('[data-hace="abrir-ajustes"]').click()
      await page.locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
      await page.locator('[data-hace="abrir-proyecto"]').click()
      await expect(page.locator('[data-hace="convert-copy"]')).toBeVisible()
      await shot('1_sheet_notice')
      await page.locator('[data-hace="convert-copy"]').click()
      await say(page, true)
      await shot('2_sheet_converting')
      await end(page, failed)
      await shot('3_sheet_failed')
      await page.locator('[data-hace="abrir-reciente"]').click()
      await expect(page.locator('[data-hace="convert-copy"]')).toBeVisible()
      await shot('4_sheet_recent')
    })

    test('the screen without a project', async ({ page, abrir }) => {
      await ponerPuenteFalso(page, { ajustes: settings, espacio: { ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null }, respuesta: { ...answer, texto: notice }, converts: true })
      await abrir(page, { hash: '#sin-servicio=sin_proyecto' })
      const screen = page.locator('[data-sin-servicio="sin_proyecto"]')
      const shot = async (name: string) => { await page.mouse.move(2, 2); await page.waitForTimeout(250); await page.screenshot({ path: `${out}/${name}_${lang}_${theme}.png` }) }
      await screen.locator('[data-hace="abrir-proyecto"]').click()
      await expect(screen.locator('[data-hace="convert-copy"]')).toBeVisible()
      await shot('5_screen_open')
      await screen.locator('[data-hace="convert-copy"]').click()
      await say(page, true)
      await shot('6_screen_converting')
      await end(page, { ok: false, texto: null })
      await screen.locator('[data-reciente-pantalla]').nth(1).locator('[data-hace="abrir-reciente"]').click()
      await expect(screen.locator('[data-hace="convert-copy"]')).toHaveCount(2)
      await shot('7_screen_recent')
    })
  })
}
