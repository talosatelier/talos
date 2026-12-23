// Capturas de los agentes en vivo para comparar con el boceto C («agente lanzado»). Solo cuando se piden:
//   TALOS_SCREENSHOTS=<carpeta> npx playwright test --config pruebas/navegador/playwright.config.ts capturas-agentes
import { test, trasPrimeraImagen } from './ayuda.ts'
import { emitir, permiso, ponerPuenteAgentes } from './puente-agentes.ts'
import { ESPACIO_FALSO, ponerPuenteFalso } from './puente-ajustes.ts'
import type { OpcionesPega } from '../puente-agentes-pega.ts'
import type { Page } from '@playwright/test'

const salida = process.env.TALOS_SCREENSHOTS
const USO = { limite: { utilizacion: 0.39, se_reinicia: 1, ventana: 'seven_day', estado: 'allowed' }, gasto_estimado_usd: 0.42, nota: '' }
const CHARLA = [
  { tipo: 'persona.mensaje', texto: 'Hazme un soporte para este servo: que se atornille a la base.', fotos: 0 },
  { tipo: 'agente.inicio', modelo: 'claude-opus-5-5', herramientas: [], mcp: [], skills: [] },
  { tipo: 'agente.usa_herramienta', id: 'a', nombre: 'Read', entrada: '{"file_path":"datasheets/servo_demo.json"}' },
  { tipo: 'agente.resultado', id: 'a', error: false, contenido: '{"ancho_mm": 22.8}', recortado: false },
  { tipo: 'agente.texto', texto: 'El servo mide 22,8 × 12,2 mm y lleva dos orejas con taladro de 2 mm.\n\nHago el soporte con pared de 2,4 mm, abierto por arriba para poder sacarlo sin desmontar la base.' },
  { tipo: 'agente.usa_herramienta', id: 'b', nombre: 'Write', entrada: '{"file_path":"cad/soporte.py","content":"…"}' },
  { tipo: 'agente.resultado', id: 'b', error: false, contenido: 'escrito', recortado: false },
  { tipo: 'agente.contexto', usado: 41000, maximo: 200000 },
  { tipo: 'agente.texto', texto: 'Antes de laminar regenero los STL desde cad/pata.py: te pido permiso a la izquierda.' },
]
const minuto = 60_000
const VIVOS = (): OpcionesPega => ({
  cuentaUso: USO,
  semilla: [
    { perfil: 'Escritor', estado: 'espera_mensaje', creada: Date.now() - 50 * minuto, coste: 0.18, modelo: 'haiku', sueltos: [{ tipo: 'agente.texto', texto: 'El informe está en informes/soporte.md.', t: Date.now() - 40 * minuto }] },
    { perfil: 'Probador de impresión', estado: 'trabajando', creada: Date.now() - 72_000, coste: 0.42, sueltos: CHARLA.map((e) => ({ ...e, t: Date.now() - 72_000 })) },
  ],
})
async function abrirCon(page: Page, abrir: (p: Page) => Promise<unknown>, tema: string, o: OpcionesPega, estilo = 'hoy') {
  await page.setViewportSize({ width: 1440, height: 900 })
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, ajustes: { ajustes: { tema, estilo, acento: 'indigo', letra: 'normal' }, aviso: null } })
  await ponerPuenteAgentes(page, o)
  await abrir(page)
  await trasPrimeraImagen(page)
  await page.waitForTimeout(600)
}

test.describe('capturas de los agentes', () => {
  test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
  for (const [ancho, alto] of [[1920, 1080], [1366, 768], [1100, 640]] as const) {
    test(`a ${ancho}×${alto}, con una orden larga y una pregunta`, async ({ page, abrir }) => {
      await abrirCon(page, abrir, 'claro', { ...VIVOS(), cuentas: [{ id: 'suscripcion', nombre: 'Tu sesión de Claude Code', tipo: 'suscripcion' }, { id: 'api_1', nombre: 'Clave de la empresa', tipo: 'clave_api' }] })
      await page.setViewportSize({ width: ancho, height: alto })
      await permiso(page, 1, 'Bash', { command: 'python3 cad/pata.py', description: 'Antes de laminar regenero los STL de las cuatro piezas desde su guion.' })
      await page.locator('[data-permiso]').waitFor()
      await page.waitForTimeout(500)
      await page.screenshot({ path: `${salida}/permiso_${ancho}x${alto}.png` })
      await permiso(page, 1, 'Bash', { command: `for f in a b c; do\n  python3 cad/$f.py --output out/$f.stl\ndone\n${'echo hecho\n'.repeat(8)}` })
      await page.evaluate(() => { const p = (window as any).__pegaAgentes; p.pregunta(p.agentes[1].sesion, [{ pregunta: '¿Qué tornillo usa la base?', opciones: ['M2 con tuerca', 'M3 a la rosca'], varias: false }]) })
      await page.getByLabel('A quién se le escribe').selectOption('')
      await page.getByLabel('Escribir al agente').fill('Hazme un soporte para este servo:\n- que se atornille a la base\n- abierto por arriba')
      await page.locator('[data-pregunta]').scrollIntoViewIfNeeded()
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/largo_${ancho}x${alto}.png` })
    })
  }
  for (const tema of ['claro', 'oscuro']) {
    test(`permiso, conversación y tope en ${tema}`, async ({ page, abrir }) => {
      await abrirCon(page, abrir, tema, VIVOS())
      await permiso(page, 1, 'Bash', { command: 'python3 cad/pata.py', description: 'Antes de laminar regenero los STL de las cuatro piezas desde su guion.' })
      await page.locator('[data-permiso]').waitFor()
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/permiso_${tema}.png` })
      await page.locator('[data-hace="abrir-conversacion"]').click()
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/conversacion_${tema}.png` })
      await page.locator('[data-hace="plegar-conversacion"]').click()
      await page.locator('[data-alternar="izquierda"]').click()
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/permiso_sin_columna_${tema}.png` })
    })
    test(`caja vacía y tope en ${tema}`, async ({ page, abrir }) => {
      await abrirCon(page, abrir, tema, { cuentaUso: USO })
      await page.screenshot({ path: `${salida}/caja_vacia_${tema}.png` })
      await page.getByLabel('Escribir al agente').fill('Hazme un soporte para este servo')
      await page.keyboard.press('Enter')
      await page.locator('[data-agente]').waitFor()
      await page.evaluate(() => { (window as any).__pegaAgentes.agentes[0].coste = 5.01 })
      await emitir(page, 0, { tipo: 'agente.texto', texto: 'La pared de 2,4 mm aguanta; me queda comprobar que se imprime.' })
      await emitir(page, 0, { tipo: 'agente.error', codigo: 'tope', texto: 'Ha llegado a su tope de gasto (5,01 de 5 USD estimados): se para. Para seguir, lanza otro agente.' })
      await emitir(page, 0, { tipo: 'agente.estado', estado: 'espera_mensaje', motivo: 'Parado por su tope. La sesión queda guardada.' })
      await page.evaluate(() => { (window as any).__pegaAgentes.agentes[0].estado = 'espera_mensaje' })
      await page.locator('[data-topado]').waitFor()
      await page.waitForTimeout(400)
      await page.screenshot({ path: `${salida}/tope_${tema}.png` })
    })
    test(`encargo nuevo, hooks, otro en marcha y sin sitio en ${tema}`, async ({ page, abrir }) => {
      const hooks = [{ id: 'usuario:hook:1', nombre: 'PreToolUse (Bash)', origen: 'usuario', linea: 'PreToolUse (Bash): ~/.claude/hooks/guarda.sh' }, { id: 'proyecto:hook:2', nombre: 'Stop', origen: 'proyecto', linea: 'Stop: .claude/hooks/avisa.sh' }]
      await abrirCon(page, abrir, tema, { cuentaUso: USO, hooks })
      const boton = (nombre: string) => page.getByRole('button', { name: nombre }).click()
      await boton('Encargo nuevo')
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/encargo_${tema}.png` })
      const lanzar = async (texto: string) => {
        await page.getByLabel('Escribir al agente').fill(texto)
        await page.keyboard.press('Enter')
        await page.waitForTimeout(400)
      }
      await lanzar('Una caja para el sensor de la puerta')
      await boton('Nuevo agente')
      await page.locator('[data-hace="ver-hooks"]').click()
      await page.locator('[data-hace="elegir-hook"]').first().check()
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/hooks_y_otro_${tema}.png` })
      await lanzar('Comprueba que se imprime')
      await boton('Nuevo agente')
      await page.waitForTimeout(300)
      await page.screenshot({ path: `${salida}/no_cabe_${tema}.png` })
    })
    for (const estilo of ['marco', 'piezas', 'mesa']) {
      test(`estilo ${estilo} en ${tema}`, async ({ page, abrir }) => {
        await abrirCon(page, abrir, tema, VIVOS(), estilo)
        await permiso(page, 1, 'Bash', { command: 'python3 cad/pata.py', description: 'Antes de laminar regenero los STL de las cuatro piezas desde su guion.' })
        await page.locator('[data-permiso]').waitFor()
        await page.waitForTimeout(300)
        await page.screenshot({ path: `${salida}/estilo_${estilo}_${tema}.png` })
      })
    }
  }
})
