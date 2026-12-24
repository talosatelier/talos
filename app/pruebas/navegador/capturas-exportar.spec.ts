// Capturas de «Exportar» en cada estado, en los dos idiomas, en claro y en oscuro (y con marco), para mirar su forma. Solo
// cuando se piden; no comparan nada:
//   TALOS_SCREENSHOTS=<carpeta> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-exportar
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { pegaExportar, ponerPuenteExportar } from './puente-exportar.ts'

const salida = process.env.TALOS_SCREENSHOTS
const P = { conjunto: 'banco', formato: 'mjcf', cargas: true } as const
const HECHO = { ...P, carpeta: 'exported/banco_mjcf', avisos: [] as string[], mas: 0, noCubre: [] as string[], masNoCubre: 0, leido: true, apartada: null as string | null }
// Lo que contesta el programa de verdad sin usd-core y con el recibo viejo (en español: aún no sabe otro idioma).
const SIN_USD = { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: false, motivo: 'Para exportar en USD hace falta usd-core (218 MB), que no viene con TALOS. Ponla en su Python con «uv pip install --python /home/alguien/.local/share/talos/python/bin/python usd-core==26.5». El MJCF sale sin ella.' }], motivo: null }
const FALTA = 'Primero pasa «Se sostiene»: de ahí salen las masas y las juntas.'
const VIEJO = 'Ha cambiado parts/tapa.step: pasa otra vez «Se sostiene» antes.'
const NO_CUBRE = [
  'amortiguación: no lleva, porque del servo no hay ninguna medida. Sin ella el motor oscila alrededor de la consigna (en una rodilla tumbada, 0,84° de pico a pico, igual en MuJoCo que en Newton, medido el 22-12-2026). Quien simule tiene que poner la suya, con `damping` en cada `<joint>`, en una copia de esta carpeta',
  'la inercia del rotor y los engranajes de cada servo (`armature`), que va a cero: no hay ninguna medida, y en un servo con mucha reducción puede pesar más que el eslabón que mueve (sin medir)',
  'rozamiento, holgura y elasticidad de juntas, reductoras y piezas',
  'el choque de verdad de las piezas: MuJoCo usa la envolvente convexa de cada una, que rellena huecos y agujeros (`parts[].envolvente_entre_solido` dice cuánto)',
  'los pares de `excluded` no se empujan nunca, tampoco si al girar chocan de verdad (`when_turning` dice cuáles y cuánto)',
  'lo que se toca con varias juntas giradas a la vez, o entre dos ángulos del barrido (`when_turning.step_deg`)',
  'tornillos y cargas: se ven y no chocan',
  'una base que no esté fija (un robot que ande o caiga) y el suelo: no los lleva',
  'cables, y las `zones` libres de las fichas',
  'otros programas: este fichero solo se ha cargado con la versión de MuJoCo de `tools`. Medido el 22-12-2026: Newton 1.0.0 revienta en CPU al buscar choques (`model.collide()`) si dos mallas pueden chocar, e Isaac Sim 5.1 deja la base suelta, sujeta por una junta aparte. Eso y lo que hay que ajustar allí, en workers/README.md, «Export»',
]
const AVISOS = ['garra: la malla va a 0.2 mm y no a 0.05 mm, para que MuJoCo la lea', 'pata: la malla va a 0.1 mm y no a 0.05 mm, para que MuJoCo la lea']

const CASOS = [
  ...(['es', 'en'] as const).flatMap((idioma) => (['claro', 'oscuro'] as const).map((tema) => ({ idioma, tema, estilo: 'hoy' }))),
  ...(['claro', 'oscuro'] as const).flatMap((tema) => ['marco', 'mesa'].map((estilo) => ({ idioma: 'es' as const, tema, estilo }))),
]
for (const { idioma, tema, estilo } of CASOS) {
  test.describe(`${idioma} ${tema} ${estilo}`, () => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
    test.use({ locale: idioma === 'es' ? 'es-ES' : 'en-US', viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 })
    test('«Exportar» en cada estado', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema, estilo, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      await ponerPuenteExportar(page)
      const r = comoElBoceto(b.r)
      const pesos = (...cargas: [string, number][]) => { r.conjuntos.banco.assembly.payloads = cargas.map(([id, masa_g]) => ({ id, mass_g: masa_g, on: 'tapa', position_mm: [0, 0, 5] })) }
      pesos(['pie', 100])
      const a = await abrirContraMalo(page, { r })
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
        await con({ estado: { ...P, fase: 'meshing', hecho: 1, total: 5 } })
        await foto('03_en_marcha')
        await con({ hecho: { ...HECHO, noCubre: NO_CUBRE } })
        await foto('04_hecho')
        await panel.locator('[data-hace="ver-no-lleva"]').click()
        await foto('04b_hecho_lo_que_no_lleva')
        await panel.locator('[data-hace="ver-linea-simulacion"]').first().click()
        await foto('04c_hecho_lo_que_no_lleva_una_abierta')
        await panel.locator('[data-hace="ver-no-lleva"]').click()
        await con({ hecho: { ...HECHO, cargas: false, avisos: AVISOS, noCubre: NO_CUBRE, apartada: 'exported/banco_mjcf_1' } })
        await foto('05_hecho_con_avisos_y_la_anterior_guardada')
        await con({ fallo: { ...P, codigo: 'missing_loads', texto: FALTA } })
        await foto('06_fallo_falta_se_sostiene')
        await con({ fallo: { ...P, codigo: 'outdated_loads', texto: VIEJO } })
        await foto('06b_fallo_se_sostiene_viejo')
        if (estilo !== 'hoy') return
        await page.keyboard.press('Escape')
        await foto('07_boton_con_fallo')
        await con({ estado: { ...P, fase: 'meshing', hecho: 1, total: 5 } })
        await foto('08_boton_en_marcha')
        await con({})
        pesos(['pie', 100], ['mano_izquierda', 62.5], ['mano_derecha', 62.5], ['cabeza', 1500], ['cola', 40])
        a.malo.emitir()
        await page.locator('[data-hace="abrir-exportar"]').click()
        await expect(panel).toContainText('mano_derecha')
        await foto('02b_panel_con_cinco_pesos')
        delete r.conjuntos.banco.assembly.payloads
        a.malo.emitir()
        await expect(panel.getByRole('checkbox')).toHaveCount(0)
        await foto('02c_panel_sin_pesos')
        await page.keyboard.press('Escape')
        pesos(['pie', 100])
        a.malo.emitir()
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
        a.malo.esc.r = { ...comoElBoceto(b.r), proyecto: { ...b.r.proyecto, assemblies: [] } }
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
