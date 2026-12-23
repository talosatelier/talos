// The notice of a project from an earlier TALOS: its button converts a copy, in the sheet (open another, a recent one, the
// notice of the app itself) and on the screen without a project. With a fake bridge; the real thing (dialog, program, opening
// the copy) is tested with the app in pruebas/electron/convert.spec.ts.
import type { Page } from '@playwright/test'
import { expect, test } from './ayuda.ts'
import { ESPACIO_FALSO, llamadas, ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const ID = '00000000000000ee'
const EARLIER = { ok: false, texto: '/home/quien/robot es un proyecto de una versión anterior de TALOS. Sigues con el de antes.', convert: ID }
const FAILED = { ok: false, texto: 'No se ha convertido /home/quien/robot: no queda sitio en el disco. El tuyo sigue como estaba.', convert: ID }
const sheet = (page: Page) => page.locator('[data-hoja-ajustes]')
const does = (page: Page, what: string) => page.locator(`[data-hace="${what}"]`)
const say = (page: Page, yes: boolean) => page.evaluate((y) => (window as any).__converting(y), yes)
const end = (page: Page, answer: object) => page.evaluate((r) => { (window as any).__converting(false); (window as any).__converted(r) }, answer)
const calls = async (page: Page, name: string) => (await llamadas(page)).filter(([x]) => x === name)
async function openSheet(page: Page): Promise<void> {
  await does(page, 'abrir-ajustes').click()
  await sheet(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
}

for (const [place, opens] of [['proyecto', 'abrir-proyecto'], ['reciente:fedcba9876543210', 'abrir-reciente']] as const) {
  test(`in the sheet, from «${opens}»: it sends only the id, once, tells that it is converting, and lets it be stopped`, async ({ page, abrir }) => {
    await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, respuesta: EARLIER, converts: true })
    await abrir(page)
    await openSheet(page)
    await sheet(page).locator(`[data-hace="${opens}"]`).click()
    const notice = sheet(page).locator(`[data-espacio-aviso][data-aviso-de="${place}"]`)
    await expect(notice).toContainText('versión anterior')
    const button = notice.locator('[data-hace="convert-copy"]')
    await expect(button).toHaveText('Convertir una copia…')
    await button.dblclick()
    await expect(button).toBeDisabled()
    expect(await calls(page, 'convertProject')).toEqual([['convertProject', ID]])
    // The dialog is open: nothing is being converted yet, and it does not say so.
    await expect(page.locator('[data-converting]')).toHaveCount(0)
    await say(page, true)
    const now = sheet(page).locator('[data-converting]')
    await expect(now).toContainText('Convirtiendo la copia…')
    await expect(sheet(page).getByText('Abriendo…')).toHaveCount(0)
    await expect(does(page, 'abrir-proyecto')).toBeDisabled()
    await now.locator('[data-hace="stop-converting"]').click()
    await expect(now.locator('[data-hace="stop-converting"]')).toBeDisabled()
    expect(await calls(page, 'stopConverting')).toHaveLength(1)
    // Stopped (or the dialog cancelled): there is nothing to say, and it can be asked again.
    await end(page, { ok: false, texto: null })
    await expect(now).toHaveCount(0)
    await expect(button).toBeEnabled()
    // This time it fails: it says why in the same place, and it can be tried again.
    await button.click()
    await say(page, true)
    await end(page, FAILED)
    await expect(notice).toContainText('no queda sitio en el disco')
    await expect(notice).not.toContainText('versión anterior')
    await expect(button).toBeEnabled()
  })
}

test('on the screen without a project, the same with «Open a project…» and with a recent one', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: { ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null }, respuesta: EARLIER, converts: true })
  await abrir(page, { hash: '#sin-servicio=sin_proyecto' })
  const screen = page.locator('[data-sin-servicio="sin_proyecto"]')
  await screen.locator('[data-hace="abrir-proyecto"]').click()
  await expect(screen.locator('[data-hace="convert-copy"]')).toHaveCount(1)
  const row = screen.locator('[data-reciente-pantalla]').nth(1)
  await row.locator('[data-hace="abrir-reciente"]').click()
  await expect(row.locator('[data-hace="convert-copy"]')).toBeVisible()
  await row.locator('[data-hace="convert-copy"]').click()
  await say(page, true)
  await expect(screen.locator('[data-converting]')).toHaveCount(1)
  for (const b of await screen.locator('[data-hace="abrir-reciente"], [data-hace="abrir-proyecto"], [data-hace="convert-copy"]').all()) await expect(b).toBeDisabled()
  await end(page, FAILED)
  await expect(row.locator('[data-espacio-aviso]')).toContainText('no queda sitio en el disco')
  expect(await calls(page, 'convertProject')).toEqual([['convertProject', ID]])
})

test('with the sheet closed meanwhile, the status bar tells it, and if it fails the sheet opens to say so', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, respuesta: EARLIER, converts: true })
  await abrir(page)
  await openSheet(page)
  await does(page, 'abrir-proyecto').click()
  await does(page, 'convert-copy').click()
  await say(page, true)
  await page.keyboard.press('Escape')
  await expect(sheet(page)).toHaveCount(0)
  await expect(page.locator('[data-converting-bar]')).toContainText('convirtiendo una copia')
  // Opened again: it is still told, and it can still be stopped.
  await openSheet(page)
  await expect(sheet(page).locator('[data-hace="stop-converting"]')).toBeEnabled()
  await page.keyboard.press('Escape')
  await end(page, FAILED)
  await expect(sheet(page).locator('[data-espacio-aviso]')).toContainText('no queda sitio en el disco')
  await expect(sheet(page).locator('[data-hace="convert-copy"]')).toBeEnabled()
  await expect(page.locator('[data-converting-bar]')).toHaveCount(0)
})

test('the notice the app brings by itself (another instance asked for it) has the button too; one without an id, or a page without the app, has not', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: { ...ESPACIO_FALSO, aviso: { n: 1, texto: EARLIER.texto, convert: ID } }, respuesta: { ok: false, texto: '/tmp/x no es un proyecto de TALOS.' }, converts: true })
  await abrir(page)
  const notice = sheet(page).locator('[data-espacio-aviso]')
  await expect(notice).toHaveAttribute('data-aviso-de', 'principal')
  await notice.locator('[data-hace="convert-copy"]').click()
  await end(page, FAILED)
  await expect(notice).toContainText('no queda sitio en el disco')
  await does(page, 'abrir-proyecto').click()
  await expect(notice).toContainText('no es un proyecto de TALOS')
  await expect(does(page, 'convert-copy')).toHaveCount(0)
})
