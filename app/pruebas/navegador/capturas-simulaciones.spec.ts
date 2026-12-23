// Capturas y cuenta de caracteres para ponerlas al lado del boceto C («agente lanzado» y «simulaciones»). Solo cuando se
// piden:
//   TALOS_CAPTURAS=<carpeta> [TALOS_BOCETO=<carpeta del boceto C>] npx playwright test --config pruebas/navegador/playwright.config.ts capturas-simulaciones
import { writeFileSync } from 'node:fs'
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes, ORDEN } from './como-el-boceto.ts'
import { contarVisibles } from './contar.ts'
import { abrirContraMalo, borrarCarpeta, respuestasBase } from './malo.ts'
import { permiso, ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { pegaSim, ponerPuenteSimulaciones } from './puente-simulaciones.ts'

const salida = process.env.TALOS_CAPTURAS
const boceto = process.env.TALOS_BOCETO
/** Lo que contesta hoy el generador de verdad: tensiones sí, lo demás todavía no. */
const SOLO_TENSIONES = { tipos: [{ tipo: 'elementos_finitos', se_puede: true }, ...['fluidos', 'calor', 'movimiento', 'vibracion'].map((tipo) => ({ tipo, se_puede: false, motivo: 'TALOS aún no sabe calcularlo.' }))] }
const COLUMNAS = ['.panel--izquierda', '.panel--derecha', '.muelle']

async function cuenta(page: Page, nombre: string): Promise<void> {
  const o: Record<string, unknown> = {}
  for (const c of COLUMNAS) o[c] = { seVe: (await contarVisibles(page, c)).n, entera: await contarVisibles(page, c, true) }
  writeFileSync(`${salida}/cuenta_${nombre}.json`, JSON.stringify(o, null, 1))
}

test.describe('como el boceto C', () => {
  test.skip(!salida, 'solo cuando se piden capturas (TALOS_CAPTURAS=<carpeta>)')
  test.use({ viewport: { width: 1440, height: 900 } })

  for (const tema of ['claro', 'oscuro']) {
    test(`agente lanzado y simulación abierta en ${tema}`, async ({ page, vigilancia }) => {
      void vigilancia
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema, estilo: 'hoy', acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteAgentes(page, dosAgentes())
      await ponerPuenteSimulaciones(page, { quePuede: SOLO_TENSIONES })
      const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
      try {
        await trasPrimeraImagen(page)
        await permiso(page, 1, 'Bash', ORDEN)
        await page.locator('[data-permiso]').waitFor()
        await page.waitForTimeout(600)
        await page.screenshot({ path: `${salida}/agente_${tema}.png` })
        await cuenta(page, `agente_${tema}`)
        // Las simulaciones: una abierta en el visor, otra generándose.
        const r = comoElBoceto(b.r)
        for (const s of r.simulaciones!.banco.simulaciones as { tipo: string; al_dia: boolean }[]) if (s.tipo === 'elementos_finitos') s.al_dia = false
        a.malo.esc.r = r
        a.malo.emitir()
        await pegaSim(page, (p) => { p.poner({ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'base', fase: 'mallando', hecho: 2, total: 5 }) })
        await page.locator('[data-tipo="elementos_finitos"]').click()
        await page.locator('[data-hace="regenerar-simulacion"]').first().waitFor()
        await page.locator('.panel--derecha').screenshot({ path: `${salida}/estados_${tema}.png` })
        await page.locator('button[data-simulacion="tapa_tal_cual"]').click()
        await page.locator('[data-titulo-en-visor]').waitFor()
        await page.waitForTimeout(800)
        await page.screenshot({ path: `${salida}/simulaciones_${tema}.png` })
        await cuenta(page, `simulaciones_${tema}`)
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  }

  // La fila plegada de «Tensiones» en cada estado, con el conjunto elegido.
  for (const tema of ['claro', 'oscuro']) {
    test(`la fila plegada, estado a estado, en ${tema}`, async ({ page, vigilancia }) => {
      void vigilancia
      const b = await respuestasBase()
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema, estilo: 'hoy', acento: 'indigo', letra: 'normal' }, aviso: null } })
      await ponerPuenteSimulaciones(page, { quePuede: SOLO_TENSIONES })
      const r = structuredClone({ ...b.r, mallas: {}, datos: {} }) as typeof b.r
      r.mallas = b.r.mallas
      r.datos = b.r.datos
      const lista = r.simulaciones!.banco.simulaciones as any[] // eslint-disable-line @typescript-eslint/no-explicit-any
      const base = structuredClone(lista.find((s) => s.id === 'tapa_tensiones'))
      const con = (...x: [string, boolean][]) => { r.simulaciones!.banco.simulaciones = x.map(([pieza, al_dia]) => ({ ...base, id: `${pieza}_ef`, pieza, al_dia })) }
      con(['tapa', true])
      const a = await abrirContraMalo(page, { r })
      try {
        await trasPrimeraImagen(page)
        const ap = page.locator('[data-apartado="simulaciones"]')
        const foto = async (nombre: string, espera: string) => {
          a.malo.emitir()
          await ap.locator(espera).first().waitFor()
          await page.mouse.move(2, 2)
          await page.waitForTimeout(400)
          await ap.screenshot({ path: `${salida}/plegada_${nombre}_${tema}.png` })
        }
        const marcha = (pieza: string, fallo: unknown = null) => pegaSim(page, (p, [z, f]) => { p.poner(z ? { tipo: 'elementos_finitos', conjunto: 'banco', pieza: z, fase: 'mallando', hecho: 2, total: 5 } : null, f) }, [pieza, fallo] as [string, unknown])
        await foto('1_generar', '[data-hace="generar-simulacion"]')
        con(['tapa', false])
        await foto('2_regenerar', '[data-hace="regenerar-simulacion"]')
        await ap.locator('[data-hace="regenerar-simulacion"]').click()
        await marcha('tapa')
        await foto('3_marcha', '[data-fase]')
        con(['tapa', true], ['soporte', true])
        await marcha('', { tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'base', texto: 'Primero pasa «Se sostiene».' })
        await foto('4_fallo', '[data-hace="reintentar-generar"]')
        con(['tapa', true], ['soporte', true], ['base', true])
        await foto('5_hechas', '.sim-linea[data-grupo] [data-fecha-sim]')
      } finally {
        await a.cerrar()
        borrarCarpeta(b.carpeta)
      }
    })
  }

  test('la cuenta del boceto', async ({ browser }) => {
    test.skip(!boceto, 'sin TALOS_BOCETO')
    const c = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const p = await c.newPage()
    for (const f of ['agente-lanzado', 'simulaciones']) {
      await p.goto(`file://${boceto}/${f}.html`)
      await p.waitForTimeout(500)
      await cuenta(p, `boceto_${f}`)
      await p.screenshot({ path: `${salida}/boceto_${f}.png` })
    }
    await c.close()
    expect(true).toBe(true)
  })
})
