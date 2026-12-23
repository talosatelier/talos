// Las notas: Ctrl N mirando el 3D, apilar, cambiar, ordenar, borrar, y mandarlas juntas sin parar al agente ni tocar la caja.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { pega, ponerPuenteAgentes } from './puente-agentes.ts'
import type { OpcionesPega } from '../puente-agentes-pega.ts'

const panel = (page: Page) => page.locator('[data-apartado="notas"]')
const notas = (page: Page) => page.locator('[data-nota]')
const campo = (page: Page) => page.locator('[data-hace="escribir-nota"]')
const caja = (page: Page) => page.getByLabel('Escribir al agente', { exact: true })

async function abrirCon(page: Page, abrir: (p: Page) => Promise<unknown>, o: OpcionesPega | null = {}): Promise<void> {
  if (o) await ponerPuenteAgentes(page, o)
  await abrir(page)
  await expect(page.locator('[data-hace="notas"]')).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('[data-cuenta]')).toBeVisible({ timeout: 60_000 })
}
const apuntar = async (page: Page, texto: string) => {
  await page.keyboard.press('Control+n')
  await expect(campo(page)).toBeFocused()
  await page.keyboard.type(texto)
  await page.keyboard.press('Enter')
  await expect(campo(page)).toHaveCount(0)
}
/** Elige en el 3D la primera pieza que se deje pulsar. */
async function elegirPieza(page: Page): Promise<string> {
  await trasPrimeraImagen(page)
  const r = await page.evaluate(() => {
    const v = (window as any).__talosPruebas.visor
    for (const c of v.idsDeCuerpos()) {
      const p = c.tipo === 'pieza' ? v.puntoParaPulsar(c.id) : null
      if (p) return { id: c.id as string, ...p }
    }
    throw new Error('ninguna pieza se deja pulsar')
  })
  const caja = (await page.locator('.visor canvas').first().boundingBox())!
  await page.mouse.click(caja.x + r.x, caja.y + r.y)
  await expect(page.locator('[data-elegido], .pieza-elegida').first()).toBeVisible()
  return r.id
}
const mandado = (page: Page) => pega(page, (p) => p.peticiones.filter((x) => x.tipo === 'agente.mensaje' || x.tipo === 'agente.lanzar').map((x) => ({ ...x })) as unknown as { tipo: string; agente?: string; texto?: string; encargo?: string; preparar?: boolean; fotos?: unknown }[])

test('tres notas mientras el agente trabaja: salen juntas en un mensaje, con lo que se miraba, sin pararlo y sin tocar la caja', async ({ page, abrir }) => {
  await abrirCon(page, abrir, { semilla: [{ perfil: 'Escritor', sueltos: [{ tipo: 'persona.mensaje', texto: 'Hola', fotos: 0 }, { tipo: 'agente.estado', estado: 'trabajando' }] }] })
  await expect(panel(page).locator('[data-sin-notas]')).toHaveText('Ninguna en cola. Apunta lo que veas en el 3D.')
  await caja(page).fill('a medio escribir')
  await apuntar(page, 'La primera')
  const pieza = await elegirPieza(page)
  await apuntar(page, 'La segunda')
  await page.keyboard.press('Control+n')
  await page.keyboard.type('La tercera')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.type('con dos líneas')
  await expect(notas(page)).toHaveCount(3)
  await expect(page.locator('[data-hace="notas"]')).toContainText('3')
  await expect(page.locator('[data-pie-notas]')).toHaveText('Le llegan sin pararlo.')
  await page.getByRole('button', { name: 'Enviar las 3 notas a Escritor' }).click()
  await expect(notas(page)).toHaveCount(0)
  const m = await mandado(page)
  expect(m).toHaveLength(1)
  expect(m[0]!.tipo).toBe('agente.mensaje')
  expect(m[0]!.texto).toMatch(/^3 notas que he ido apuntando mirando el 3D\. Si estás a medias con algo, acábalo antes\.\n\n1\. Mirando el conjunto «[^»]+»:\nLa primera\n\n2\. /)
  expect(m[0]!.texto).toContain(`Mirando la pieza «${pieza}», el conjunto`)
  expect(m[0]!.texto).toMatch(/La tercera\ncon dos líneas$/)
  expect(await pega(page, (p) => p.peticiones.filter((x) => x.tipo === 'agente.parar').length), 'no se para a nadie').toBe(0)
  await expect(caja(page), 'lo de la caja no se toca').toHaveValue('a medio escribir')
})

test('cambiar, ordenar, borrar y deshacer; siguen ahí tras recargar y al volver a abrir', async ({ page, abrir, context }) => {
  await abrirCon(page, abrir)
  for (const t of ['uno', 'dos', 'tres']) await apuntar(page, t)
  await notas(page).nth(2).getByRole('button', { name: 'Subir la nota 3' }).click()
  await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['uno', 'tres', 'dos'])
  await page.locator('[data-hace="editar-nota"]').nth(1).click()
  await expect(campo(page)).toBeFocused()
  await page.keyboard.type(' y medio')
  await page.keyboard.press('Escape')
  await notas(page).nth(0).getByRole('button', { name: 'Borrar la nota 1' }).click()
  await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['tres y medio', 'dos'])
  await page.locator('[data-hace="recuperar-nota"]').click()
  await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['uno', 'tres y medio', 'dos'])
  // A medias de escribir otra, la ventana se recarga: está lo escrito hasta ahí.
  await page.keyboard.press('Control+n')
  await page.keyboard.type('a medi')
  await page.reload()
  await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['uno', 'tres y medio', 'dos', 'a medi'], { timeout: 60_000 })
  const otra = await context.newPage()
  await otra.goto(page.url())
  await expect(otra.locator('[data-hace="editar-nota"]')).toHaveText(['uno', 'tres y medio', 'dos', 'a medi'], { timeout: 60_000 })
  // Sin el puente de los agentes se siguen guardando, y se dice por qué no salen.
  await expect(otra.locator('[data-pie-notas]')).toContainText('no se pueden enviar: la parte de TALOS que lanza a los agentes no ha arrancado')
  await otra.close()
})

test('un envío que falla deja las notas y dice por qué junto a ellas; sin agente elegido lanzan uno', async ({ page, abrir }) => {
  await abrirCon(page, abrir, { maldades: { 'agente.lanzar': { error: { codigo: 'interno', texto: 'No hay sitio en el disco.' } } } })
  await apuntar(page, 'no me pierdas')
  await page.getByRole('button', { name: 'Enviar la nota a un agente nuevo' }).click()
  await expect(page.locator('[data-aviso-notas]')).toContainText('No hay sitio en el disco. Las notas siguen aquí.')
  await expect(page.locator('[data-aviso-envio]'), 'no en la caja, que no ha mandado nada').toHaveCount(0)
  await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['no me pierdas'])
  await pega(page, (p) => { delete p.maldades['agente.lanzar'] })
  await page.getByRole('button', { name: 'Enviar la nota a un agente nuevo' }).click()
  await expect(notas(page)).toHaveCount(0)
  expect((await mandado(page)).at(-1)).toMatchObject({ tipo: 'agente.lanzar' })
  expect((await mandado(page)).at(-1)!.encargo).toContain('no me pierdas')
})

test('Ctrl N: enseña la columna si está escondida, no roba nada con los ajustes o las fotos encima, y Esc en la nota no suelta la pieza', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  await page.locator('[data-alternar="derecha"]').click()
  await expect(panel(page)).toHaveCount(0)
  await page.keyboard.press('Control+n')
  await expect(campo(page)).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(notas(page), 'la vacía no se queda').toHaveCount(0)
  await page.getByRole('button', { name: 'Añadir fotos', exact: true }).first().click()
  await expect(page.locator('[data-ventana-encima]')).toBeVisible()
  await page.keyboard.press('Control+n')
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-ventana-encima]')).toHaveCount(0)
  await expect(notas(page)).toHaveCount(0)
  const pieza = await elegirPieza(page)
  await page.locator('[data-hace="notas"]').click()
  await expect(page.locator('[data-mirando]')).toHaveText(pieza)
  await page.keyboard.type('algo')
  await page.keyboard.press('Escape')
  await page.locator('[data-hace="notas"]').click()
  await expect(page.locator('[data-mirando]').nth(1), 'la pieza sigue elegida').toHaveText(pieza)
})
