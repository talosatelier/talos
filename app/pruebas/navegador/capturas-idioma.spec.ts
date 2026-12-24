// Capturas de las pantallas principales en inglés y en español, en claro y en oscuro, para mirar el texto de cada idioma
// (que cabe, que no queda nada en el otro). Solo cuando se piden; no comparan nada:
//   TALOS_SCREENSHOTS=<carpeta> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-idioma
import type { Page } from '@playwright/test'
import { test, trasPrimeraImagen } from './ayuda.ts'
import { permiso, ponerPuenteAgentes } from './puente-agentes.ts'
import { ESPACIO_FALSO, ponerPuenteFalso } from './puente-ajustes.ts'
import type { OpcionesPega } from '../puente-agentes-pega.ts'

const salida = process.env.TALOS_SCREENSHOTS
const minuto = 60_000
// Lo que escriben la persona y el agente va tal cual (es suyo): aquí, en el idioma de la captura.
const CHARLA = {
  es: { persona: 'Hazme un soporte para este servo: que se atornille a la base.', agente: 'El servo mide 22,8 × 12,2 mm. Hago el soporte con pared de 2,4 mm.' },
  en: { persona: 'Make me a bracket for this servo: it should screw onto the base.', agente: 'The servo is 22.8 × 12.2 mm. I am making the bracket with a 2.4 mm wall.' },
} as const
const vivos = (idioma: 'es' | 'en'): OpcionesPega => ({
  cuentaUso: { limite: { utilizacion: 0.39, se_reinicia: 1, ventana: 'seven_day', estado: 'allowed' }, gasto_estimado_usd: 0.42, nota: '' },
  semilla: [
    { perfil: 'Escritor', estado: 'espera_mensaje', creada: Date.now() - 50 * minuto, coste: 0.18, modelo: 'haiku', sueltos: [{ tipo: 'agente.texto', texto: CHARLA[idioma].agente, t: Date.now() - 40 * minuto }] },
    {
      perfil: 'Probador', estado: 'trabajando', creada: Date.now() - 72_000, coste: 0.42, sueltos: [
        { tipo: 'persona.mensaje', texto: CHARLA[idioma].persona, fotos: 0, t: Date.now() - 72_000 },
        { tipo: 'agente.inicio', modelo: 'claude-opus-5-5', herramientas: [], mcp: [], skills: [], t: Date.now() - 71_000 },
        { tipo: 'agente.usa_herramienta', id: 'a', nombre: 'Read', entrada: '{"file_path":"datasheets/servo_demo.json"}', t: Date.now() - 70_000 },
        { tipo: 'agente.resultado', id: 'a', error: false, contenido: '{"ancho_mm": 22.8}', recortado: false, t: Date.now() - 69_000 },
        { tipo: 'agente.texto', texto: CHARLA[idioma].agente, t: Date.now() - 60_000 },
        { tipo: 'agente.contexto', usado: 41000, maximo: 200000, t: Date.now() - 60_000 },
      ],
    },
  ],
})

for (const { idioma, locale } of [{ idioma: 'en', locale: 'en-US' }, { idioma: 'es', locale: 'es-ES' }] as const) {
  test.describe(`capturas en ${idioma}`, () => {
    test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
    test.use({ locale })
    for (const tema of ['claro', 'oscuro'] as const) {
      test(`pantallas principales en ${idioma}, ${tema}`, async ({ page, abrir }) => {
        test.setTimeout(240_000)
        const foto = (que: string) => page.screenshot({ path: `${salida}/${que}_${idioma}_${tema}.png` })
        await page.setViewportSize({ width: 1440, height: 900 })
        await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, ajustes: { ajustes: { tema, estilo: 'hoy', acento: 'indigo', letra: 'normal' }, aviso: null } })
        await ponerPuenteAgentes(page, vivos(idioma))
        await abrir(page)
        await trasPrimeraImagen(page)
        await page.waitForTimeout(600)
        await foto('principal')
        await permiso(page, 1, 'terminal', { orden: 'python3 cad/pata.py' })
        await page.locator('[data-permiso]').waitFor()
        await page.waitForTimeout(300)
        await foto('permiso')
        await page.locator('[data-hace="abrir-conversacion"]').click()
        await page.waitForTimeout(300)
        await foto('conversacion')
        await page.locator('[data-hace="plegar-conversacion"]').click()
        await pasarPorEncima(page)
        await foto('coming-soon')
        await page.locator('[data-hace="abrir-ajustes"]').click()
        const hoja = page.locator('[data-hoja-ajustes]')
        for (const s of ['apariencia', 'espacio', 'atajos', 'acerca'] as const) {
          await hoja.locator(`[data-hace="seccion-ajustes"][data-seccion="${s}"]`).click()
          await page.mouse.move(2, 2)
          await page.waitForTimeout(250)
          await foto(`ajustes-${s}`)
        }
      })
    }
  })
}

/** Deja el ratón sobre el primer control apagado de la columna, para que se vea su globo y «Coming soon». */
async function pasarPorEncima(page: Page): Promise<void> {
  const t = page.locator('.ventana .panel--derecha .todavia').first()
  if ((await t.count()) === 0) return
  const caja = (await t.boundingBox())!
  await page.mouse.move(caja.x + caja.width / 2, caja.y + caja.height / 2)
  await page.waitForTimeout(300)
}
