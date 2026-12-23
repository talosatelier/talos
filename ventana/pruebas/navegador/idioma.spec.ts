// El idioma de la ventana en Chromium: la primera vez, el del navegador (es* → español; otro → inglés); el selector de
// Ajustes → Apariencia lo cambia al momento, sin recargar, y lo manda a guardar; `lang` de <html> va con él.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { llamadas, ponerPuenteFalso } from './puente-ajustes.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'

const lang = (page: Page) => page.evaluate(() => document.documentElement.lang)
const hoja = (page: Page) => page.locator('[data-hoja-ajustes]')

test.describe('con el navegador en inglés', () => {
  test.use({ locale: 'en-US' })

  test('la primera vez sale en inglés; el selector pasa a español y vuelve, sin recargar, y se guarda', async ({ page, abrir }) => {
    await ponerPuenteFalso(page)
    await abrir(page)
    await trasPrimeraImagen(page)
    expect(await lang(page)).toBe('en')
    // Una marca en la página: si se recargara, se perdería.
    await page.evaluate(() => { (window as unknown as { __sinRecargar: boolean }).__sinRecargar = true })
    await page.locator('[data-hace="abrir-ajustes"]').click()
    const bloque = hoja(page).locator('[data-bloque="idioma"]')
    await expect(bloque).toContainText('Language · Idioma')
    await expect(bloque.locator('[data-hace="elegir-idioma"][data-valor="en"]')).toHaveAttribute('aria-pressed', 'true')
    await expect(bloque).toContainText('Following the system for now (English)')

    await bloque.locator('[data-hace="elegir-idioma"][data-valor="es"]').click()
    await expect(bloque).toContainText('Idioma · Language')
    expect(await lang(page)).toBe('es')
    await expect(bloque.locator('[data-hace="elegir-idioma"][data-valor="es"]')).toHaveAttribute('aria-pressed', 'true')
    expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { idioma: 'es' }])

    await bloque.locator('[data-hace="elegir-idioma"][data-valor="en"]').click()
    await expect(bloque).toContainText('Language · Idioma')
    expect(await lang(page)).toBe('en')
    expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { idioma: 'en' }])
    expect(await page.evaluate(() => (window as unknown as { __sinRecargar?: boolean }).__sinRecargar)).toBe(true)
  })

  test('cada panel habla en inglés: barra, visor, columna de pruebas, caja de agentes, barra de abajo y ajustes', async ({ page, abrir }) => {
    await ponerPuenteFalso(page)
    await ponerPuenteAgentes(page, { semilla: [{ perfil: 'Escritor', estado: 'espera_mensaje', creada: Date.now() - 600_000, coste: 0.18, sueltos: [] }] })
    await abrir(page)
    await trasPrimeraImagen(page)
    expect(await lang(page)).toBe('en')
    // Barra de arriba
    await expect(page.getByRole('button', { name: 'Settings' })).toBeVisible()
    await expect(page.getByRole('tablist', { name: 'Mode' })).toContainText('Extended')
    // Visor
    for (const b of ['Front', 'Side', 'Top', 'Isometric', 'Cut with a plane perpendicular to Z']) await expect(page.getByRole('button', { name: b, exact: true })).toBeVisible()
    await expect(page.getByRole('slider', { name: 'Explode' })).toBeVisible()
    await expect(page.locator('.centro')).toContainText('Parts')
    // Columna de pruebas
    const columna = page.getByRole('complementary', { name: 'Checks and notes' })
    for (const x of ['Assembly checks', 'Per part', 'Fits and assembles', 'Stands', 'Holds', 'Prints', 'Size and mass', 'Simulations', 'Notes']) await expect(columna).toContainText(x)
    await expect(columna).toContainText(/\d+ pass · \d+ to review · \d+ fail/)
    // Caja de agentes
    const agentes = page.getByRole('complementary', { name: 'Agents and accounts' })
    await expect(agentes.getByRole('button', { name: 'New agent' })).toBeVisible()
    await expect(agentes).toContainText('waiting for you')
    await expect(agentes.locator('[data-gasto]')).toContainText('≈$0.18')
    // Cuentas: el «+» y «Modelos del equipo» ya no son «Coming soon», abren Ajustes → Cuentas.
    await expect(agentes.getByRole('button', { name: 'Add an account' })).toBeVisible()
    await expect(agentes.getByRole('button', { name: 'Models on this computer' })).toBeVisible()
    // Barra de abajo: los miles con coma
    await expect(page.locator('body')).toContainText('Service connected')
    await expect(page.locator('body')).toContainText(/read in \d{1,3}(,\d{3})* ms|read in \d+ ms/)
    // Ajustes
    await page.getByRole('button', { name: 'Settings' }).click()
    const ajustes = page.getByRole('dialog', { name: 'Settings' })
    await expect(ajustes.getByRole('searchbox', { name: 'Search settings' })).toHaveAttribute('placeholder', 'Search settings…')
    await expect(ajustes).toContainText('Language · Idioma')
  })

  test('un idioma guardado manda sobre el del navegador', async ({ page, abrir }) => {
    await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', idioma: 'es' }, aviso: null } })
    await abrir(page)
    await trasPrimeraImagen(page)
    expect(await lang(page)).toBe('es')
  })
})

test('con el navegador en español, la primera vez sale en español', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  expect(await lang(page)).toBe('es')
})
