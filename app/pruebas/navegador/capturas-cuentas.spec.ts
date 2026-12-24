// Capturas de Ajustes → Cuentas (cada pantalla, en claro y en oscuro, en inglés y en español, a 1440 × 900 como el boceto)
// para mirarlas y ponerlas junto al boceto. Solo con TALOS_SCREENSHOTS=<carpeta>; no comparan nada. Lanzador de verdad y
// proveedores de pega (puente-cuentas.ts): ninguna clave de verdad.
import type { Page } from '@playwright/test'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { BUENA, lanzadorDePrueba, MALA, ponerPuenteConCuentas, SIN_ALMACEN, type ConCuentas } from './puente-cuentas.ts'

const salida = process.env.TALOS_SCREENSHOTS ?? ''
const hoja = (page: Page) => page.locator('[data-hoja-ajustes]')
const cuentas = (page: Page) => hoja(page).locator('[data-cuentas]')

async function preparar(page: Page, abrir: (p: Page) => Promise<unknown>, c: ConCuentas, idioma: 'es' | 'en'): Promise<void> {
  ponerIdioma(idioma)
  await page.setViewportSize({ width: 1440, height: 900 })
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'azul', letra: 'normal', idioma }, aviso: null } })
  await ponerPuenteConCuentas(page, c)
  await abrir(page)
  await trasPrimeraImagen(page)
}

async function tema(page: Page, t: 'claro' | 'oscuro'): Promise<void> {
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="apariencia"]').click()
  await hoja(page).locator(`[data-hace="elegir-tema"][data-valor="${t}"]`).click()
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
  await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
}

async function foto(page: Page, nombre: string): Promise<void> {
  await page.mouse.move(2, 2)
  await page.waitForTimeout(300)
  await page.screenshot({ path: `${salida}/${nombre}_1440x900.png` })
}

const elegir = async (page: Page, id: string) => {
  await cuentas(page).locator('[data-hace="cuentas-anadir"]').click()
  await cuentas(page).locator(`[data-valor="${id}"]`).click()
}
const volver = (page: Page) => cuentas(page).locator('[data-hace="cuentas-cancelar"]').click()

for (const idioma of ['es', 'en'] as const) {
  test(`capturas de Cuentas (${idioma})`, async ({ page, abrir }) => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
    test.setTimeout(400_000)
    const c = await lanzadorDePrueba()
    try {
      ponerIdioma(idioma)
      // Dos cuentas ya guardadas, como en el boceto: una de la nube comprobada y una del equipo.
      expect((await c.lanzador.pedir({ id: 's1', tipo: 'cuenta.guardar', nombre: 'DeepSeek', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })).ok).toBe(true)
      expect((await c.lanzador.pedir({ id: 's2', tipo: 'cuenta.guardar', nombre: 'Ollama', proveedor: 'ollama', modelo: 'qwen3:4b' })).ok).toBe(true)
      await preparar(page, abrir, c, idioma)
      // La columna: «+» y «Modelos del equipo» ya no son «Coming soon»; las dos cuentas, con la elegida.
      await expect(page.locator('[data-apartado="cuentas"]')).toContainText('DeepSeek')
      await page.locator('[data-apartado="cuentas"]').screenshot({ path: `${salida}/cuentas_columna_claro_${idioma}.png` })
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'elegir')
      await cuentas(page).locator('[data-hace="cuentas-volver"]').click()
      for (const t of ['claro', 'oscuro'] as const) {
        await tema(page, t)
        const n = (v: string) => `cuentas_${v}_${t}_${idioma}`
        await expect(cuentas(page).locator('[data-equipo="ollama"] [data-modelo-local]').first()).toBeVisible()
        await foto(page, n('lista'))
        const fila = cuentas(page).locator('[data-cuenta]').filter({ hasText: 'DeepSeek' })
        await fila.locator('[data-hace="cuentas-borrar"]').click()
        await foto(page, n('borrar'))
        await fila.locator('[data-hace="cuentas-borrar-no"]').click()
        await cuentas(page).locator('[data-bloque="cuentas-equipo"]').scrollIntoViewIfNeeded()
        await foto(page, n('equipo'))

        await cuentas(page).locator('[data-hace="cuentas-anadir"]').click()
        await expect(cuentas(page).locator('[data-valor="ollama"] .insignia--bien').first()).toBeVisible()
        await foto(page, n('elegir'))
        await cuentas(page).locator('[data-valor="deepseek"]').click()
        await cuentas(page).locator('[data-campo="clave"]').fill(MALA)
        await cuentas(page).locator('[data-hace="cuentas-comprobar"]').click()
        await expect(cuentas(page).locator('[data-resultado="no-vale"]')).toBeVisible()
        await foto(page, n('deepseek-mala'))
        await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
        await cuentas(page).locator('[data-hace="cuentas-comprobar"]').click()
        await expect(cuentas(page).locator('[data-resultado="vale"]')).toBeVisible()
        await foto(page, n('deepseek'))
        await volver(page)

        await elegir(page, 'qwen')
        await foto(page, n('qwen'))
        await volver(page)
        await elegir(page, 'ollama')
        await expect(cuentas(page).locator('[data-resultado="local-en-marcha"]')).toBeVisible()
        await foto(page, n('ollama'))
        await volver(page)
        await elegir(page, 'compatible')
        await foto(page, n('compatible'))
        await volver(page)
      }
    } finally {
      await c.cerrar()
    }
  })

  test(`capturas de Cuentas con Ollama apagado y sin almacén (${idioma})`, async ({ page, abrir }) => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
    test.setTimeout(300_000)
    const c = await lanzadorDePrueba({ cifrador: SIN_ALMACEN, ollama: false })
    try {
      await preparar(page, abrir, c, idioma)
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await cuentas(page).locator('[data-hace="cuentas-volver"]').click()
      for (const t of ['claro', 'oscuro'] as const) {
        await tema(page, t)
        const n = (v: string) => `cuentas_${v}_${t}_${idioma}`
        await foto(page, n('lista-vacia'))
        await elegir(page, 'ollama')
        await expect(cuentas(page).locator('[data-resultado="local-apagado"]')).toBeVisible()
        await foto(page, n('ollama-apagado'))
        await volver(page)
        await elegir(page, 'deepseek')
        await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
        await cuentas(page).locator('[data-hace="cuentas-comprobar"]').click()
        await expect(cuentas(page).locator('[data-resultado="vale"]')).toBeVisible()
        await cuentas(page).locator('[data-hace="cuentas-guardar"]').click()
        await expect(cuentas(page).locator('[data-resultado="sin-almacen"]')).toBeVisible()
        await foto(page, n('sin-almacen'))
        await volver(page)
      }
    } finally {
      await c.cerrar()
    }
  })
}
