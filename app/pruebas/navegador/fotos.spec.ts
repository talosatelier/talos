// Las fotos del mensaje: entrar (elegir, soltar, pegar), comentar cada una, verlas en grande, mandarlas y volver a verlas.
// Lo que sale hacia el lanzador se mira byte a byte: cada comentario con su foto, sin girar y sin los datos del móvil.
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { Page } from '@playwright/test'
import { expect, test } from './ayuda.ts'
import { pega, ponerPuenteAgentes } from './puente-agentes.ts'
import type { OpcionesPega } from '../puente-agentes-pega.ts'
import { conExif, JPEG, png, WEBP } from '../fotos-de-prueba.ts'

type Fichero = { name: string; mimeType: string; buffer: Buffer }
const fichero = (name: string, b: Uint8Array, mimeType = 'image/jpeg'): Fichero => ({ name, mimeType, buffer: Buffer.from(b) })
const ROJA = fichero('roja.png', png(300, 200, [200, 30, 30]), 'image/png')
const VERDE = fichero('verde.png', png(200, 300, [30, 160, 60]), 'image/png')
const AZUL = fichero('azul.png', png(250, 250, [30, 60, 200]), 'image/png')

const caja = (page: Page) => page.getByLabel('Escribir al agente', { exact: true })
const ventana = (page: Page) => page.locator('[data-ventana-encima]')
const cartas = (page: Page) => page.locator('[data-foto]')
const textoDe = (page: Page, n: number) => page.getByLabel(`Texto de la foto ${n}`, { exact: true })
const elegir = (page: Page, f: Fichero[]) => page.locator('[data-elegir-fotos]').setInputFiles(f)
const enviar = (page: Page) => page.getByRole('button', { name: 'Enviar' }).click()

async function abrirCon(page: Page, abrir: (p: Page) => Promise<unknown>, o: OpcionesPega = {}): Promise<void> {
  await ponerPuenteAgentes(page, o)
  await abrir(page)
  await expect(caja(page)).toBeVisible({ timeout: 60_000 })
}
async function conFotos(page: Page, f: Fichero[]): Promise<void> {
  await page.getByRole('button', { name: 'Añadir fotos', exact: true }).first().click()
  await expect(ventana(page)).toBeVisible()
  await elegir(page, f)
  await expect(page.locator('[data-preparando-foto]')).toHaveCount(0)
}

interface Mandado { texto: string; preparar: boolean; fotos: { tipo: string; comentario: string; pesa: number; ancho: number; alto: number; esquinas: number[][]; exif: boolean }[] }
/** Lo que ha salido por el puente, con cada foto abierta: medidas y color de sus cuatro esquinas. */
const mandado = (page: Page, tipo: 'agente.lanzar' | 'agente.mensaje'): Promise<Mandado[]> => page.evaluate(async (t) => {
  const r = []
  for (const x of (window as any).__pegaAgentes.peticiones.filter((y: any) => y.tipo === t)) {
    const fotos = []
    for (const f of x.fotos ?? []) {
      const m = await createImageBitmap(new Blob([f.datos], { type: f.tipo }), { imageOrientation: 'none' })
      const c = new OffscreenCanvas(m.width, m.height)
      const g = c.getContext('2d')!
      g.drawImage(m, 0, 0)
      const punto = (a: number, b: number) => [...g.getImageData(Math.floor(m.width * a), Math.floor(m.height * b), 1, 1).data.slice(0, 3)]
      let latino = ''
      for (const b of f.datos.subarray(0, 4000)) latino += String.fromCharCode(b)
      fotos.push({ tipo: f.tipo, comentario: f.comentario, pesa: f.datos.length, ancho: m.width, alto: m.height, esquinas: [punto(0.2, 0.2), punto(0.8, 0.2), punto(0.2, 0.8), punto(0.8, 0.8)], exif: /Exif|eXIf/.test(latino) })
    }
    r.push({ texto: x.encargo ?? x.texto, preparar: x.preparar === true, fotos })
  }
  return r
}, tipo)
const parecido = (a: number[], b: number[]) => a.every((x, i) => Math.abs(x - b[i]!) < 30)
/** El color del centro de un lienzo. */
const centro = (page: Page, sel: string) => page.locator(sel).evaluate((c: HTMLCanvasElement) => [...c.getContext('2d')!.getImageData(c.width >> 1, c.height >> 1, 1, 1).data.slice(0, 3)])

test('un encargo con tres fotos comentadas: cada comentario sale con su foto, y en la conversación se ven juntos', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  await page.locator('[data-hace="encargo-nuevo"]').click()
  await caja(page).fill('Hazme un soporte como este')
  await page.locator('[data-hace="abrir-fotos"]').first().click()
  await expect(ventana(page)).toBeVisible()
  await expect(page.locator('[data-rejilla-fotos]')).toContainText('o arrástralas aquí, o pégalas con Ctrl V')
  await elegir(page, [ROJA, VERDE, AZUL])
  await expect(cartas(page)).toHaveCount(3)
  await textoDe(page, 1).fill('Esta curva sí')
  await textoDe(page, 3).fill('El hueco, más ancho')
  await expect(page.locator('[data-pie-fotos]')).toContainText('3 fotos · 2 con texto · van con el encargo')
  // En grande: las flechas pasan de una a otra, y el texto se escribe también ahí.
  await cartas(page).nth(0).getByRole('button', { name: /Ver más grande/ }).click()
  await expect(page.locator('[data-ampliada="1"]')).toBeVisible()
  await expect.poll(() => centro(page, '.ampliada__imagen canvas')).toEqual([200, 30, 30])
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('[data-ampliada="2"]')).toBeVisible()
  await expect.poll(() => centro(page, '.ampliada__imagen canvas')).toEqual([30, 160, 60])
  await textoDe(page, 2).fill('De esta, nada')
  await page.keyboard.press('ArrowLeft')
  await expect(page.locator('[data-ampliada="2"]'), 'en el texto, la flecha mueve el cursor').toBeVisible()
  // Esc vuelve a todas, y otro cierra.
  await page.keyboard.press('Escape')
  await expect(cartas(page)).toHaveCount(3)
  await expect(textoDe(page, 2)).toHaveValue('De esta, nada')
  await page.keyboard.press('Escape')
  await expect(ventana(page)).toHaveCount(0)
  await expect(page.locator('[data-bandeja]')).toHaveText('3 fotos · todas con texto')
  await enviar(page)
  await expect(page.locator('[data-bandeja]')).toHaveCount(0)
  await expect(caja(page)).toHaveValue('')
  const [m] = await mandado(page, 'agente.lanzar')
  expect(m).toMatchObject({ texto: 'Hazme un soporte como este', preparar: true })
  expect(m!.fotos.map((f) => [f.comentario, f.esquinas[0]])).toEqual([['Esta curva sí', [200, 30, 30]], ['De esta, nada', [30, 160, 60]], ['El hueco, más ancho', [30, 60, 200]]])
  // En la conversación, cada una con lo suyo; al pulsarla, en grande.
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const mias = page.locator('[data-fotos-mandadas] li')
  await expect(mias).toHaveCount(3)
  await expect(mias.nth(2)).toContainText('El hueco, más ancho')
  await expect(page.locator('[data-foto-mandada="bien"]')).toHaveCount(3)
  expect(await centro(page, '[data-fotos-mandadas] li:nth-child(3) canvas')).toEqual([30, 60, 200])
  await mias.nth(1).getByRole('button').click()
  await expect(ventana(page)).toContainText('2 de 3 · ya se mandaron')
  await expect(ventana(page)).toContainText('De esta, nada')
  await expect(ventana(page).locator('textarea')).toHaveCount(0)
  await page.keyboard.press('ArrowRight')
  await expect(ventana(page)).toContainText('photos/2026-12-20-1433/foto-3.png')
  await page.keyboard.press('Escape')
  await expect(ventana(page)).toHaveCount(0)
  await expect(page.locator('[data-conversacion]'), 'Esc cierra solo la ventana de fotos').toBeVisible()
})

test('lo que no vale se dice por su nombre y con su porqué, y no se lleva por delante las demás ni el texto', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  await caja(page).fill('Como esta')
  await conFotos(page, [ROJA])
  await textoDe(page, 1).fill('No la pierdas')
  const heic = Buffer.concat([Buffer.from([0, 0, 0, 24]), Buffer.from('ftypheic'), Buffer.alloc(40)])
  await elegir(page, [
    fichero('IMG_1.HEIC', heic, 'image/heic'), fichero('baile.gif', Buffer.from('GIF89a123456'), 'image/gif'), fichero('rota.jpg', JPEG.subarray(0, 300)), fichero('vacia.jpg', Buffer.alloc(0)),
    fichero('tapa.step', Buffer.from('ISO-10303-21;'), 'application/step'), fichero('mentira.png', Buffer.from('<svg xmlns="x"></svg>'), 'image/png'),
    fichero('enorme.png', png(4, 4, [1, 2, 3], { dice: [30_000, 30_000] }), 'image/png'), VERDE,
  ])
  await expect(page.locator('[data-preparando-foto]')).toHaveCount(0)
  const avisos = page.locator('[data-avisos-fotos] p')
  await expect(avisos).toHaveText([
    /^IMG_1\.HEIC es una foto HEIC \(la de los iPhone\)\. Solo valen JPEG, PNG y WebP/, /^baile\.gif es un GIF\. Solo valen/, /^rota\.jpg está rota o a medias: no se puede abrir\.$/, /^vacia\.jpg está vacío\.$/,
    /^tapa\.step no es una foto\. Solo valen/, /^mentira\.png es un dibujo SVG\. Solo valen/, /^enorme\.png mide 30000 × 30000 píxeles: es demasiado grande/,
  ])
  await expect(cartas(page)).toHaveCount(2)
  await expect(textoDe(page, 1)).toHaveValue('No la pierdas')
  // Hasta ocho: la novena se queda fuera, y se dice cuál.
  await elegir(page, Array.from({ length: 7 }, (_, i) => fichero(`otra-${i + 3}.png`, png(20, 20, [i, i, i]), 'image/png')))
  await expect(page.locator('[data-preparando-foto]')).toHaveCount(0)
  await expect(cartas(page)).toHaveCount(8)
  await expect(avisos).toHaveText([/^otra-9\.png no cabe: el mensaje ya lleva 8 fotos/])
  await expect(page.locator('[data-hace="anadir-fotos"]')).toBeDisabled()
  await page.locator('[data-hace="quitar-aviso-fotos"]').click()
  await expect(page.locator('[data-avisos-fotos]')).toHaveCount(0)
  // Quitar una: las demás siguen con lo suyo.
  await cartas(page).nth(1).getByRole('button', { name: 'Quitar la foto 2' }).click()
  await expect(cartas(page)).toHaveCount(7)
  await expect(cartas(page).nth(1)).toContainText('otra-3.png')
  await page.locator('[data-hace="listo-fotos"]').click()
  await expect(caja(page)).toHaveValue('Como esta')
  await enviar(page)
  await expect(page.locator('[data-bandeja]')).toHaveCount(0)
  const [m] = await mandado(page, 'agente.lanzar')
  expect(m!.fotos.map((f) => f.comentario)).toEqual(['No la pierdas', '', '', '', '', '', ''])
})

test('una foto de móvil: sale derecha, reducida (y se dice) y sin el lugar en el que se hizo', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  // Una de 12 megapíxeles y más de 5 MiB, con su cabecera de móvil: el sensor va tumbado y hay que girarla.
  const grande = conExif(new Uint8Array(Buffer.from(await page.evaluate(async () => {
    const c = new OffscreenCanvas(4032, 3024)
    const x = c.getContext('2d')!
    for (const [i, f] of ['rgb(220,30,30)', 'rgb(30,170,60)', 'rgb(40,60,220)', 'rgb(240,210,40)'].entries()) {
      x.fillStyle = f
      x.fillRect((i % 2) * 2016, i > 1 ? 1512 : 0, 2016, 1512)
    }
    const d = x.getImageData(0, 0, 4032, 3024)
    let s = 1
    for (let i = 0; i < d.data.length; i++) if (i % 4 !== 3) { s = (s * 48271) % 2147483647; d.data[i] = d.data[i]! + (s % 25) - 12 }
    x.putImageData(d, 0, 0)
    const b = new Uint8Array(await (await c.convertToBlob({ type: 'image/jpeg', quality: 0.97 })).arrayBuffer())
    let t = ''
    for (let i = 0; i < b.length; i += 8192) t += String.fromCharCode(...b.subarray(i, i + 8192))
    return btoa(t)
  }), 'base64')), 6)
  expect(grande.length).toBeGreaterThan(5 * 1024 * 1024)
  await conFotos(page, [fichero('IMG_2031.jpg', grande), fichero('pequena.jpg', conExif(JPEG, 6)), fichero('dibujo.webp', WEBP, 'image/webp')])
  await expect(page.locator('[data-avisos-fotos]')).toHaveCount(0)
  await expect(cartas(page).nth(0).locator('[data-reducida]')).toHaveText('reducida')
  await expect(cartas(page).nth(1).locator('[data-reducida]')).toHaveCount(0)
  await cartas(page).nth(0).getByRole('button', { name: /Ver más grande/ }).click()
  await expect(page.locator('[data-de-donde-sale]')).toHaveText(/^3024 × 4032, [\d,]+ MB\. Va reducida a 1500 × 2000 \([\d,]+ [kM]B\)\. Sin los datos de la cámara ni del lugar\.$/)
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await enviar(page)
  await expect(page.locator('[data-bandeja]')).toHaveCount(0)
  const [m] = await mandado(page, 'agente.lanzar')
  expect(m!.fotos.map((f) => [f.tipo, f.ancho, f.alto])).toEqual([['image/jpeg', 1500, 2000], ['image/jpeg', 32, 48], ['image/png', 48, 32]])
  for (const f of m!.fotos) expect(f.exif, 'la cabecera del móvil no viaja').toBe(false)
  expect(m!.fotos[0]!.pesa).toBeLessThan(2 * 1024 * 1024)
  const girada = [[40, 60, 220], [220, 30, 30], [240, 210, 40], [30, 170, 60]]
  for (const k of [0, 1]) for (const [i, c] of girada.entries()) expect(parecido(m!.fotos[k]!.esquinas[i]!, c), `foto ${k + 1}, esquina ${i + 1}: ${m!.fotos[k]!.esquinas[i]}`).toBe(true)
})

test('un envío que falla deja el texto, las fotos y sus comentarios; siguen tras recargar la ventana y al volver a abrirla, y al salir se van', async ({ page, abrir, context }) => {
  const mal = { maldades: { 'agente.lanzar': { error: { codigo: 'interno', texto: 'No se pueden guardar las fotos en el proyecto: No queda sitio en el disco de /x. No se ha mandado nada.' } } } }
  await abrirCon(page, abrir, mal)
  await caja(page).fill('Con fotos')
  await conFotos(page, [ROJA, AZUL])
  await textoDe(page, 2).fill('La azul')
  await page.locator('[data-hace="cerrar-fotos"]').click()
  await enviar(page)
  await expect(page.locator('[data-aviso-envio]')).toContainText('No queda sitio en el disco')
  await expect(caja(page)).toHaveValue('Con fotos')
  await expect(page.locator('[data-bandeja]')).toHaveText('2 fotos · 1 con texto')
  await page.reload()
  await expect(caja(page)).toHaveValue('Con fotos')
  await expect(page.locator('[data-bandeja]')).toHaveText('2 fotos · 1 con texto')
  // Otra pestaña sin memoria de la sesión: la aplicación cerrada y vuelta a abrir.
  const otra = await context.newPage()
  await ponerPuenteAgentes(otra)
  await otra.goto(page.url())
  await expect(caja(otra)).toHaveValue('Con fotos')
  await expect(otra.locator('[data-bandeja]')).toHaveText('2 fotos · 1 con texto')
  await enviar(otra)
  await expect(otra.locator('[data-bandeja]')).toHaveCount(0)
  const [m] = await mandado(otra, 'agente.lanzar')
  expect(m!.fotos.map((f) => [f.comentario, f.esquinas[0]])).toEqual([['', [200, 30, 30]], ['La azul', [30, 60, 200]]])
  await otra.reload()
  await expect(caja(otra)).toHaveValue('')
  await expect(otra.locator('[data-bandeja]')).toHaveCount(0)
  await expect.poll(() => otra.evaluate(() => new Promise((ok) => {
    const r = indexedDB.open('talos-ventana-fotos', 1)
    r.onsuccess = () => { const q = r.result.transaction('fotos').objectStore('fotos').count(); q.onsuccess = () => ok(q.result) }
  })), 'no queda ninguna guardada').toBe(0)
  await otra.close()
})

test('soltar y pegar: entran en cualquier sitio de la ventana; pegar texto con su dibujo sigue pegando el texto', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  const datos = { roja: [...ROJA.buffer], azul: [...AZUL.buffer] }
  const suelta = (tipo: string, sel: string) => page.evaluate(([t, s, b]) => {
    const d = new DataTransfer()
    d.items.add(new File([new Uint8Array(b)], 'soltada.png', { type: 'image/png' }))
    const e = new DragEvent(t, { bubbles: true, cancelable: true, dataTransfer: d })
    document.querySelector(s)!.dispatchEvent(e)
    return e.defaultPrevented
  }, [tipo, sel, datos.roja] as const)
  expect(await suelta('dragover', '.visor')).toBe(true)
  await expect(page.locator('[data-suelta-fotos]')).toBeVisible()
  expect(await suelta('drop', '.visor')).toBe(true)
  await expect(page.locator('[data-suelta-fotos]')).toHaveCount(0)
  await expect(cartas(page)).toHaveCount(1)
  await expect(cartas(page).nth(0)).toContainText('soltada.png')
  await suelta('drop', '[data-ventana-encima]')
  await expect(cartas(page)).toHaveCount(2)
  await page.keyboard.press('Escape')
  const pega2 = (texto: string | null) => page.evaluate(([t, b]) => {
    const d = new DataTransfer()
    if (t !== null) d.setData('text/plain', t)
    d.items.add(new File([new Uint8Array(b)], 'image.png', { type: 'image/png' }))
    const e = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: d })
    document.querySelector('[data-hace="escribir-al-agente"]')!.dispatchEvent(e)
    return e.defaultPrevented
  }, [texto, datos.azul] as const)
  expect(await pega2('una celda')).toBe(false)
  await expect(ventana(page)).toHaveCount(0)
  expect(await pega2(null)).toBe(true)
  await expect(cartas(page)).toHaveCount(3)
  await expect(cartas(page).nth(2)).toContainText('imagen pegada')
})

test('solo fotos, sin texto, también se manda; mientras se preparan no se envía, y a un agente en marcha le llegan en un mensaje', async ({ page, abrir }) => {
  await abrirCon(page, abrir, { semilla: [{ perfil: 'Escritor', sueltos: [{ tipo: 'persona.mensaje', texto: 'Hola', fotos: 2 }] }] })
  await conFotos(page, [ROJA])
  await expect(page.locator('[data-pie-fotos]')).toContainText('va con el próximo mensaje a Escritor')
  await page.keyboard.press('Escape')
  await enviar(page)
  await expect(page.locator('[data-bandeja]')).toHaveCount(0)
  expect((await mandado(page, 'agente.mensaje')).map((m) => [m.texto, m.fotos.length])).toEqual([['', 1]])
  // Lo de antes de guardar las fotos, que solo traía la cuenta, se dice como siempre.
  await page.locator('[data-hace="abrir-conversacion"]').click()
  await expect(page.locator('.mensaje--mio').first()).toContainText('con 2 fotos')
  await page.keyboard.press('Escape')
  await page.evaluate(() => {
    const antes = window.createImageBitmap
    ;(window as any).createImageBitmap = async (...a: [any]) => { await new Promise((r) => { (window as any).__sigue = r }); return antes(...a) }
  })
  await page.getByRole('button', { name: 'Añadir fotos', exact: true }).first().click()
  await elegir(page, [AZUL])
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-bandeja]')).toHaveText('preparando 1…')
  await expect(page.getByRole('button', { name: 'Enviar' })).toBeDisabled()
  await caja(page).fill('con esta')
  await caja(page).press('Enter')
  expect(await pega(page, (p) => p.peticiones.filter((x) => x.tipo === 'agente.mensaje').length)).toBe(1)
  await page.evaluate(() => (window as any).__sigue())
  await expect(page.getByRole('button', { name: 'Enviar' })).toBeEnabled()
})

test('al reabrir: la foto que ya no está (o no es la misma) se dice, con su comentario; no se enseña otra', async ({ page, abrir }) => {
  const adjuntas = [1, 2].map((i) => ({ ruta: `photos/2026-12-20-0900/foto-${i}.png`, tipo: 'image/png', comentario: `comentario ${i}`, huella: 'a'.repeat(64) }))
  await abrirCon(page, abrir, { semilla: [{ sueltos: [{ tipo: 'persona.mensaje', texto: 'Mira', fotos: 2, adjuntas }] }] })
  await page.locator('[data-hace="abrir-conversacion"]').click()
  await expect(page.locator('[data-foto-mandada="falta"]')).toHaveCount(2)
  await expect(page.locator('[data-fotos-mandadas] li').nth(1)).toContainText('comentario 2')
  await page.locator('[data-hace="ver-foto-mandada"]').first().click()
  await expect(page.locator('.ampliada__imagen')).toHaveText('Ya no está en su sitio: la han movido o borrado.')
  await expect(ventana(page)).toContainText('comentario 1')
})
