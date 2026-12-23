// La hoja de ajustes con el foco fuera de sus controles (tras pulsar un texto suyo) y lo que dice cada botón del
// espacio de trabajo: Esc y Tab siguen siendo de la hoja y nada de debajo se entera; el resultado de «Abrir» se ve junto
// al botón que lo pidió, con el buscador o sin él; un botón apagado dice por qué.
import type { Page } from '@playwright/test'
import { abrirLista, expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ESPACIO_FALSO, llamadas, ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const hoja = (page: Page) => page.getByRole('dialog', { name: 'Ajustes' })
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
const elegido = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)

test('Esc con la hoja abierta solo cierra la hoja aunque el foco esté en un texto suyo; el cajón y la pieza de debajo siguen', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirLista(page)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
  await expect.poll(() => elegido(page)).toBe('tapa')
  await columna(page).locator('button[data-orden="encaja"]').first().click()
  await expect(columna(page).locator('[data-recibo-abierto]')).toBeVisible()
  await page.keyboard.press('Control+,')
  await expect(hoja(page)).toBeVisible()
  // Pulsar un texto (no un control) deja el foco en <body>, fuera de la hoja.
  await hoja(page).locator('.bloque__texto').first().click()
  expect(await page.evaluate(() => document.activeElement === document.body)).toBe(true)
  // Tab vuelve a la hoja y no sale de ella.
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press('Tab')
    expect(await page.evaluate(() => !!document.activeElement?.closest('[data-hoja-ajustes]')), `Tab ${i}`).toBe(true)
  }
  await hoja(page).locator('.bloque__texto').first().click()
  await page.keyboard.press('Shift+Tab')
  expect(await page.evaluate(() => !!document.activeElement?.closest('[data-hoja-ajustes]'))).toBe(true)
  await hoja(page).locator('.bloque__texto').first().click()
  await page.keyboard.press('Escape')
  await expect(hoja(page)).toHaveCount(0)
  await expect(columna(page).locator('[data-recibo-abierto]')).toBeVisible()
  expect(await elegido(page)).toBe('tapa')
  // Y un segundo Esc, ya sin hoja, es el de la ventana: cierra el cajón.
  await page.keyboard.press('Escape')
  await expect(columna(page).locator('[data-recibo-abierto]')).toHaveCount(0)
  expect(await elegido(page)).toBe('tapa')
})

test('el resultado de «Abrir» de un reciente se ve junto a su botón, también con el buscador puesto', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, respuesta: { ok: false, texto: 'La carpeta del proyecto no existe: /home/quien/talos-trex/proyecto Sigues con el de antes.' } })
  await abrir(page)
  for (const busca of ['recientes', '']) {
    await page.locator('[data-hace="abrir-ajustes"]').click()
    if (busca) await hoja(page).getByRole('searchbox').fill(busca)
    else await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
    const boton = hoja(page).locator('[data-hace="abrir-reciente"]')
    await boton.click()
    const aviso = hoja(page).locator('[data-espacio-aviso]')
    await expect(aviso).toBeVisible()
    await expect(aviso).toContainText('no existe')
    await expect(aviso).toBeInViewport()
    const cb = (await boton.boundingBox())!
    const ca = (await aviso.boundingBox())!
    expect(ca.y, busca || 'sin buscador').toBeGreaterThan(cb.y)
    expect(ca.y - (cb.y + cb.height), busca || 'sin buscador').toBeLessThan(60)
    expect((await llamadas(page)).at(-1)).toEqual(['abrirReciente', 'fedcba9876543210'])
    await page.keyboard.press('Escape')
  }
  // «Abrir otro…» y «Cambiar…» también: cada uno, debajo de su fila.
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
  for (const que of ['abrir-proyecto', 'cambiar-estado']) {
    const boton = hoja(page).locator(`[data-hace="${que}"]`)
    await boton.click()
    const aviso = hoja(page).locator('[data-espacio-aviso]')
    await expect(aviso).toHaveCount(1)
    await expect(aviso).toBeVisible()
    const cb = (await boton.boundingBox())!
    const ca = (await aviso.boundingBox())!
    expect(ca.y, que).toBeGreaterThan(cb.y)
    expect(ca.y - (cb.y + cb.height), que).toBeLessThan(60)
  }
})

test('sin proyecto abierto, «Cambiar…» (carpeta de estado) está apagado y dice por qué', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: { ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null } })
  await abrir(page)
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
  const cambiar = hoja(page).locator('[data-hace="cambiar-estado"]')
  await expect(cambiar).toBeDisabled()
  const id = await cambiar.getAttribute('aria-describedby')
  expect(id).toBeTruthy()
  const porque = hoja(page).locator(`[id="${id}"]`)
  await expect(porque).toBeVisible()
  await expect(porque).toContainText('Abre un proyecto')
  // «Abrir otro…» sí se puede.
  await expect(hoja(page).locator('[data-hace="abrir-proyecto"]')).toBeEnabled()
})
