// Capturas de «Exportar» en cada estado, en los dos idiomas, en claro y en oscuro (y con marco), para mirar su forma. Solo
// cuando se piden; no comparan nada:
//   TALOS_CAPTURAS=<carpeta> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-exportar
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { pegaExportar, ponerPuenteExportar } from './puente-exportar.ts'

const salida = process.env.TALOS_CAPTURAS
const P = { conjunto: 'banco', formato: 'mjcf', cargas: true } as const
const HECHO = { ...P, carpeta: 'exportado/banco_mjcf', avisos: [] as string[], mas: 0, leido: true, apartada: null as string | null }
// Lo que contesta el programa de verdad sin usd-core y con el recibo viejo (en español: aún no sabe otro idioma).
const SIN_USD = { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: false, motivo: 'Para exportar en USD hace falta usd-core (218 MB), que no viene con TALOS. Ponla en su Python con «uv pip install --python /home/alguien/.local/share/talos/python/bin/python usd-core==26.5». El MJCF sale sin ella.' }], motivo: null }
const VIEJO = 'Ha cambiado piezas/tapa.step: pasa otra vez «Se sostiene» antes.'
const AVISOS = ['garra: la malla va a 0.2 mm y no a 0.05 mm, para que MuJoCo la lea', 'pata: la malla va a 0.1 mm y no a 0.05 mm, para que MuJoCo la lea']

const CASOS = [
  ...(['es', 'en'] as const).flatMap((idioma) => (['claro', 'oscuro'] as const).map((tema) => ({ idioma, tema, estilo: 'hoy' }))),
  ...(['claro', 'oscuro'] as const).flatMap((tema) => ['marco', 'mesa'].map((estilo) => ({ idioma: 'es' as const, tema, estilo }))),
]
for (const { idioma, tema, estilo } of CASOS) {
  test.describe(`${idioma} ${tema} ${estilo}`, () => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_CAPTURAS=<carpeta>)')
    test.use({ locale: idioma === 'es' ? 'es-ES' : 'en-US', viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 })
    test('«Exportar» en cada estado', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema, estilo, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      await ponerPuenteExportar(page)
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      const panel = page.locator('[data-panel-exportar]')
      const cola = `${idioma}_${tema}${estilo === 'hoy' ? '' : `_${estilo}`}`
      /** La esquina de arriba a la derecha: el botón, el panel y lo que hay alrededor. */
      const foto = async (que: string) => {
        await page.mouse.move(2, 400)
        await dormir(250)
        await page.screenshot({ path: `${salida}/${que}_${cola}.png`, clip: { x: 1440 - 560, y: 0, width: 560, height: await alto(page) } })
      }
      const con = (x: Parameters<Parameters<typeof pegaExportar>[1]>[0] extends { poner(y: infer Y): void } ? Y : never) => pegaExportar(page, (p, y) => p.poner(y), x)
      try {
        await trasPrimeraImagen(page)
        await foto('01_boton')
        await page.locator('[data-hace="abrir-exportar"]').click()
        await expect(panel.locator('[data-hace="exportar"]')).toBeVisible()
        await foto('02_panel')
        if (estilo === 'hoy') await page.screenshot({ path: `${salida}/02_panel_ventana_entera_${cola}.png` })
        await con({ estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } })
        await foto('03_en_marcha')
        await con({ hecho: HECHO })
        await foto('04_hecho')
        await con({ hecho: { ...HECHO, cargas: false, avisos: AVISOS, apartada: 'exportado/banco_mjcf_1' } })
        await foto('05_hecho_con_avisos_y_la_anterior_guardada')
        await con({ fallo: { ...P, texto: VIEJO } })
        await foto('06_fallo')
        if (estilo !== 'hoy') return
        await page.keyboard.press('Escape')
        await foto('07_boton_con_fallo')
        await con({ estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } })
        await foto('08_boton_en_marcha')
        await con({})
        await pegaExportar(page, (p, q) => { p.opciones.quePuede = q }, SIN_USD)
        await page.locator('[data-hace="abrir-exportar"]').click()
        await expect(panel.locator('[data-todavia]')).toBeVisible()
        await foto('09_sin_usd')
        // El foco del teclado, en el botón de exportar.
        await page.keyboard.press('Tab')
        await page.keyboard.press('Tab')
        await foto('10_foco')
        await page.keyboard.press('Escape')
        await pegaExportar(page, (p) => { p.opciones.quePuede = { formatos: [], motivo: document.documentElement.lang === 'en' ? "the export program isn't responding." : 'el programa que exporta no contesta.' } })
        await page.locator('[data-hace="abrir-exportar"]').click()
        await expect(panel.locator('[data-exportar="no_se_puede"]')).toBeVisible()
        await foto('11_no_se_puede')
        await page.keyboard.press('Escape')
        a.malo.esc.r = { ...comoElBoceto(b.r), proyecto: { ...b.r.proyecto, conjuntos: [] } }
        a.malo.emitir()
        const apagado = page.locator('.barra-titulo .todavia', { has: page.locator('button.boton-icono') })
        await expect(apagado).toBeVisible()
        const c = (await apagado.boundingBox())!
        await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2)
        await dormir(250)
        await page.screenshot({ path: `${salida}/12_sin_conjunto_${cola}.png`, clip: { x: 1440 - 560, y: 0, width: 560, height: 160 } })
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  })
}

const alto = (page: Page): Promise<number> => page.evaluate(() => Math.max(160, Math.ceil((document.querySelector('[data-panel-exportar]')?.getBoundingClientRect().bottom ?? 0) + 24)))
