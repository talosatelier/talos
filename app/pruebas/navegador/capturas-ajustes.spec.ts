// Capturas de la hoja de ajustes (cada sección, en claro y en oscuro, a 1920 × 1080 y 1440 × 900) para mirarlas y
// ponerlas junto al boceto. Solo con TALOS_SCREENSHOTS=<carpeta>; no comparan nada.
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ESPACIO_FALSO, ponerPuenteFalso } from './puente-ajustes.ts'

const salida = process.env.TALOS_SCREENSHOTS ?? ''

for (const [ancho, alto] of [[1920, 1080], [1440, 900]] as const) {
  test(`capturas de los ajustes a ${ancho}×${alto}`, async ({ page, abrir }) => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
    test.setTimeout(240_000)
    await page.setViewportSize({ width: ancho, height: alto })
    await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'azul', letra: 'normal' }, aviso: null }, espacio: ESPACIO_FALSO })
    await abrir(page)
    await trasPrimeraImagen(page)
    await page.locator('[data-hace="abrir-ajustes"]').click()
    const hoja = page.getByRole('dialog', { name: 'Ajustes' })
    for (const tema of ['claro', 'oscuro'] as const) {
      await hoja.locator('[data-hace="seccion-ajustes"][data-seccion="apariencia"]').click()
      await hoja.locator(`[data-hace="elegir-tema"][data-valor="${tema}"]`).click()
      for (const s of ['apariencia', 'espacio', 'atajos', 'acerca'] as const) {
        await hoja.locator(`[data-hace="seccion-ajustes"][data-seccion="${s}"]`).click()
        await page.mouse.move(2, 2)
        await page.waitForTimeout(250)
        await page.screenshot({ path: `${salida}/ajustes_${s}_${tema}_${ancho}x${alto}.png` })
      }
      await hoja.getByRole('searchbox', { name: 'Buscar en los ajustes' }).fill('zzz')
      await page.screenshot({ path: `${salida}/ajustes_sin-resultados_${tema}_${ancho}x${alto}.png` })
      await hoja.getByRole('searchbox', { name: 'Buscar en los ajustes' }).fill('')
    }
    await page.keyboard.press('Escape')
    await expect(hoja).toHaveCount(0)
  })
}
