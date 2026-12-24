// La página en un navegador de verdad (Chromium) contra el servidor de pega y un proyecto sintético.
import type { Page } from '@playwright/test'
import { cambiarSimula } from '../proyecto-sintetico.mjs'
import { abrirLista, esperarDibujo, expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'

type V = { x: number; y: number } | null

const lienzo = (page: Page) => page.locator('canvas.visor-lienzo')
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
const fila = (page: Page, orden: string, pieza = '') => columna(page).locator(`button[data-orden="${orden}"][data-pieza="${pieza}"]`).first()

async function punto(page: Page, id: string): Promise<V> {
  return page.evaluate((i) => (window as any).__talosPruebas.visor.puntoParaPulsar(i), id)
}

async function pulsarEnLienzo(page: Page, p: { x: number; y: number }): Promise<void> {
  const caja = (await lienzo(page).boundingBox())!
  await page.mouse.click(caja.x + p.x, caja.y + p.y)
}

async function elegidoEnVisor(page: Page): Promise<string | null> {
  return page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)
}

test('abre el conjunto: se ven las piezas, lo comprado y los tornillos; lo que no tiene malla dice por qué', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  const px = await page.evaluate(() => (window as any).__talosPruebas.visor.contarPixelesNoFondo())
  expect(px.noFondo / px.total).toBeGreaterThan(0.05)
  for (const id of ['base', 'tapa', 'motor']) expect(await punto(page, id), `se ve ${id}`).not.toBeNull()
  await abrirLista(page)
  const lista = page.getByLabel('Piezas del conjunto')
  await expect(lista.locator('[data-cuerpo="base"]')).toContainText('12 triángulos')
  await expect(lista.locator('[data-cuerpo="motor"]')).toBeVisible()
  await expect(lista.locator('[data-sin-malla="soporte"]')).toContainText('`measure`')
  await expect(page.locator('.visor-leyenda')).toContainText('servos y tornillos: forma simplificada de su ficha')
  await expect(page.locator('[data-triangulos]')).toHaveText('24 triángulos en las piezas')
  await expect(page.locator('[data-servicio="conectado"]')).toHaveText(/Servicio conectado/)
  // Lo que aún no existe está en su sitio, apagado y con «Coming soon»; lo de los agentes, sin su puente, dice qué falla.
  await expect(page.getByRole('tab', { name: 'Extenso' })).toBeDisabled()
  await expect(page.getByRole('tab', { name: 'Código' })).toBeDisabled()
  await expect(page.getByLabel('Escribir al agente')).toBeDisabled()
  await expect(page.locator('[data-apartado="agentes"]')).toContainText('la parte de TALOS que lanza a los agentes no ha arrancado')
})

const WITH: [string, (page: Page) => Promise<void>][] = [
  ['a part chosen', async (page) => {
    await pulsarEnLienzo(page, (await punto(page, 'base'))!)
    await expect.poll(() => elegidoEnVisor(page)).toBe('base')
  }],
  ['a section', async (page) => {
    await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
    await expect(page.getByRole('slider', { name: 'Posición del corte' })).toBeEnabled()
  }],
  ['a simulation open', async (page) => {
    await pulsarSimulacion(page, 'tapa_tal_cual')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.simulacionAbierta()?.id ?? null), { timeout: 30_000 }).toBe('tapa_tal_cual')
  }],
]
for (const [what, prepare] of WITH) test(`if the graphics process starts again, the viewer comes back the same, without touching anything: with ${what}`, async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await prepare(page)
  await page.mouse.move(2, 2)
  // One drawing and one reading of the whole canvas: drawn by software, one per point does not fit in the time of a test.
  const colors = () => page.evaluate(() => {
    ;(window as any).__talosPruebas.visor.colorEn(0, 0)
    const gl = (document.querySelector('canvas.visor-lienzo') as HTMLCanvasElement).getContext('webgl2')!
    const [w, h] = [gl.drawingBufferWidth, gl.drawingBufferHeight]
    const px = new Uint8Array(w * h * 4)
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px)
    const seen: number[][] = []
    for (let x = 1; x < 48; x++) for (let y = 1; y < 48; y++) {
      const i = (Math.floor((h * y) / 48) * w + Math.floor((w * x) / 48)) * 4
      seen.push([px[i]!, px[i + 1]!, px[i + 2]!])
    }
    return seen
  })
  const before = await colors()
  // Whether it draws by itself is asked before `colors`, which also draws.
  const drew = await page.evaluate(async () => {
    const canvas = document.querySelector('canvas.visor-lienzo') as HTMLCanvasElement
    const ext = canvas.getContext('webgl2')!.getExtension('WEBGL_lose_context')!
    const event = (name: string) => new Promise((r) => canvas.addEventListener(name, r, { once: true }))
    const gone = event('webglcontextlost')
    ext.loseContext()
    await gone
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
    let draws = 0
    const stop = (window as any).__talosPruebas.visor.alDibujar(() => { draws++ })
    const back = event('webglcontextrestored')
    ext.restoreContext()
    await back
    for (let i = 0; i < 300 && draws === 0; i++) await new Promise((r) => setTimeout(r, 100))
    stop()
    return draws > 0
  })
  expect(drew, 'it draws without anyone touching it').toBe(true)
  const after = await colors()
  const different = before.filter((c, i) => c.some((n, k) => Math.abs(n - after[i]![k]!) > 2)).length
  expect(before.filter((c) => c.join() !== before[0]!.join()).length, 'there is something to compare').toBeGreaterThan(20)
  expect(different, `of ${before.length} points`).toBe(0)
})

test('pulsar cada pieza elige la buena: 20 de 20, desde varias vistas', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  await abrirLista(page)
  await page.getByRole('button', { name: /Tornillos/ }).click()
  const cuerpos = ['base', 'tapa', 'motor', 'tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4']
  const vistas = ['iso', 'frente', 'lado', 'planta', 'iso+120', 'iso+240']
  const hechas: string[] = []
  let bien = 0
  for (const v of vistas) {
    await page.evaluate((vista) => {
      const vis = (window as any).__talosPruebas.visor
      const [n, g] = vista.split('+')
      vis.vista(n)
      if (g) vis.girar(Number(g))
      vis.dibujarYa()
    }, v)
    for (const id of cuerpos) {
      if (hechas.length >= 20) break
      const p = await punto(page, id)
      if (!p) continue
      await pulsarEnLienzo(page, p)
      const visto = await elegidoEnVisor(page)
      const enColumna = await columna(page).locator('[data-elegido]').getAttribute('data-elegido')
      hechas.push(`${v}:${id}→${visto}/${enColumna}`)
      if (visto === id && enColumna === id) bien++
    }
  }
  expect(hechas.length, hechas.join(' ')).toBe(20)
  expect(bien, hechas.join(' ')).toBe(20)
})

test('pulsar fuera de las piezas o Esc suelta la elección; elegir desde la lista también vale', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  await abrirLista(page)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
  expect(await elegidoEnVisor(page)).toBe('tapa')
  await expect(page.locator('[data-titulo-elegido]')).toContainText('pieza impresa tapa')
  const caja = (await lienzo(page).boundingBox())!
  await page.mouse.click(caja.x + caja.width - 40, caja.y + 80)
  expect(await elegidoEnVisor(page)).toBeNull()
  await expect(columna(page).locator('[data-elegido]')).toHaveCount(0)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="motor"]').click()
  await expect(columna(page).locator('[data-elegido="motor"]')).toContainText('componente comprado')
  await page.keyboard.press('Escape')
  expect(await elegidoEnVisor(page)).toBeNull()
})

test('al elegir una pieza, la columna enseña sus pruebas y las del conjunto en las que entra', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  const p = await punto(page, 'tapa')
  await pulsarEnLienzo(page, p!)
  const cuerpo = columna(page).locator('[data-vista="pieza:tapa"]')
  await expect(cuerpo).toBeVisible()
  await expect(cuerpo).toContainText('Pruebas de esta pieza')
  await expect(cuerpo.locator('button[data-orden="measure"]')).toHaveCount(1)
  await expect(cuerpo).toContainText('Del conjunto, en las que entra')
  await expect(cuerpo.locator('button[data-orden="fits"]')).toHaveCount(1)
  await expect(cuerpo.locator('button[data-orden="simulate"]')).toHaveCount(1)
  // La tapa tiene un «se imprime» sin fecha (sin `contexto.generado`): sale con su veredicto, no como «falta».
  const imprime = cuerpo.locator('button[data-orden="prints"]')
  await expect(imprime).toHaveCount(1)
  await expect(imprime.locator('[data-veredicto]')).toHaveText('a mirar')
  await expect(cuerpo.locator('[data-falta="prints"]')).toHaveCount(0)
  await expect(cuerpo.locator('[data-falta]')).toHaveCount(0)
  await columna(page).getByRole('button', { name: 'conjunto', exact: true }).click()
  await expect(columna(page).locator('[data-vista="conjunto"]')).toBeVisible()
})

test('abrir un resultado lo enseña entero y legible, con «lo que no cubre»', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  await fila(page, 'fits').click()
  // El resultado se abre en la columna derecha, en el sitio de la lista (como el boceto), no encima del modelo.
  const cajon = columna(page).getByRole('region', { name: /Encaja y se monta/ })
  await expect(cajon).toBeVisible()
  await expect(columna(page).locator('[data-vista="conjunto"]')).toHaveCount(0)
  await expect(cajon.locator('.insignia[data-veredicto="to_review"]')).toHaveText('a mirar')
  await expect(cajon.locator('[data-apartado="no_cubre"]')).toContainText('Lo que no cubre')
  await expect(cajon.locator('[data-no-cubre] li')).toHaveText(['tolerancias de impresión: se mide sobre el sólido nominal', 'cables: no se modelan'])
  await expect(cajon).toContainText('hecho con una versión anterior de la prueba')
  await expect(cajon.locator('[data-marca="cotejo"]')).toHaveText('sin contrastar con el original')
  await expect(cajon.locator('[data-arbol]')).toContainText('clearances')
  await expect(cajon.locator('[data-arbol] summary').first()).toContainText(/^data: /)
  await expect(cajon).toContainText('2 min 8 s')
  await page.keyboard.press('Escape')
  await expect(cajon).toHaveCount(0)
  await expect(columna(page).locator('[data-vista="conjunto"]')).toBeVisible()
  // «volver» también la cierra.
  await fila(page, 'fits').click()
  await columna(page).locator('[data-volver]').click()
  await expect(columna(page).locator('[data-recibo-abierto]')).toHaveCount(0)
})

test('un resultado caducado se lee como caducado', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  const f = fila(page, 'prints', 'base')
  await expect(f).toHaveAttribute('data-caducado', 'true')
  await expect(f.locator('[data-marca="caducado"]')).toHaveText('caducado')
  // Dijo «pasa», pero caducado no es «bien» ni verde (§B).
  await expect(f.locator('[data-veredicto]')).toHaveText('sin confirmar')
  await expect(f).toHaveAttribute('data-tono', 'gris')
  await f.click()
  const cajon = columna(page).locator('[data-recibo-abierto]')
  await expect(cajon.locator('[data-marca="caducado"]')).toContainText('caducado')
  await expect(cajon.locator('tr[data-entrada-al-dia="false"]')).toContainText('ha cambiado')
})

test('un cambio en el proyecto pone la pantalla al día sin perder la cámara ni la pieza elegida', async ({ page, abrir }) => {
  const a = await abrir(page)
  await esperarDibujo(page)
  await expect(fila(page, 'simulate').locator('[data-veredicto]')).toHaveText('falla')
  await abrirLista(page)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
  await page.evaluate(() => { const v = (window as any).__talosPruebas.visor; v.girar(37); v.dibujarYa() })
  const antes = await page.evaluate(() => (window as any).__talosPruebas.visor.camaraActual())
  const version = await page.evaluate(() => (window as any).__talosPruebas.versionDibujada)
  cambiarSimula(a.proyecto, a.estado, 'passes', 'Se sostiene: el motor da 0,9 N·m.')
  await esperarDibujo(page, version + 1)
  await expect(columna(page).locator('[data-vista="pieza:tapa"] button[data-orden="simulate"] [data-veredicto]')).toHaveText('bien')
  expect(await elegidoEnVisor(page)).toBe('tapa')
  const despues = await page.evaluate(() => (window as any).__talosPruebas.visor.camaraActual())
  expect(despues).toEqual(antes)
})

test('si el servicio se cae, la barra de estado lo dice, reintenta y vuelve sola', async ({ page, abrir, vigilancia }) => {
  // Al matar el servicio, Chromium escribe en la consola los fallos de red de los reintentos: aquí son esperados.
  vigilancia.permitidos.push(/net::ERR_CONNECTION_REFUSED/, /net::ERR_INCOMPLETE_CHUNKED_ENCODING/, /net::ERR_EMPTY_RESPONSE/, /net::ERR_CONNECTION_RESET/)
  const a = await abrir(page)
  await esperarDibujo(page)
  await abrirLista(page)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="base"]').click()
  await a.matarServicio()
  const estado = page.locator('[role="status"][data-servicio]')
  await expect(estado).toHaveAttribute('data-servicio', 'caido', { timeout: 10_000 })
  await expect(estado).toContainText('Sin conexión con el servicio')
  // Lo que había se sigue viendo mientras tanto, marcado como de antes de perder la conexión, y nada en verde.
  expect(await punto(page, 'tapa')).not.toBeNull()
  await expect(columna(page).locator('[data-viejos]')).toBeVisible()
  await expect(columna(page).locator('button[data-tono="bien"]')).toHaveCount(0)
  await expect(page.locator('[data-reintentar]')).toBeVisible()
  await a.relanzarServicio()
  await expect(estado).toHaveAttribute('data-servicio', 'conectado', { timeout: 15_000 })
  expect(await elegidoEnVisor(page)).toBe('base')
  await expect(columna(page).locator('[data-viejos]')).toHaveCount(0)
})

test('corte y despiece: el corte quita lo de encima del plano y el despiece separa siguiendo el montaje', async ({ page, abrir }) => {
  await abrir(page)
  await esperarDibujo(page)
  await page.evaluate(() => { const v = (window as any).__talosPruebas.visor; v.vista('frente'); v.dibujarYa() })
  const pTapa = (await punto(page, 'tapa'))!
  expect(pTapa).not.toBeNull()
  const color = (p: { x: number; y: number }) => page.evaluate((q) => (window as any).__talosPruebas.visor.colorEn(q.x, q.y), p)
  const elige = (p: { x: number; y: number }) => page.evaluate((q) => (window as any).__talosPruebas.visor.cuerpoEn(q.x, q.y)?.id ?? null, p)
  const blanco = (c: number[]) => c.every((x) => x >= 245)
  expect(blanco(await color(pTapa)), 'antes del corte, en ese píxel se ve la tapa').toBe(false)
  expect(await elige(pTapa)).toBe('tapa')
  await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
  await expect(page.getByRole('slider', { name: 'Posición del corte' })).toBeEnabled()
  // Lo que se VE (los píxeles de la imagen) y lo que se elige: la tapa, por encima del plano a media altura, ya no.
  const tras = await color(pTapa)
  expect(blanco(tras), `tras el corte ese píxel es fondo: ${tras}`).toBe(true)
  expect(await elige(pTapa), 'pulsar donde estaba la tapa ya no la elige').toBeNull()
  expect(await punto(page, 'tapa'), 'la tapa queda por encima del corte a media altura').toBeNull()
  const pBase = (await punto(page, 'base'))!
  expect(pBase).not.toBeNull()
  expect(blanco(await color(pBase))).toBe(false)
  expect(await elige(pBase)).toBe('base')
  await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
  const z0 = await page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa'))
  const despiece = page.getByRole('slider', { name: 'Despiece' })
  await despiece.focus()
  await page.keyboard.press('End')
  const z1 = await page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa'))
  expect(z1[2] - z0[2]).toBeCloseTo(30, 5)
  expect(z1[0]).toBeCloseTo(z0[0], 5)
  // Con el despiece al máximo, la cámara se reencuadra: todo lo separado queda dentro de la imagen.
  expect(await page.evaluate(() => { const v = (window as any).__talosPruebas.visor; return v.cabeEnLaVista(v.cajaActual()) })).toBe(true)
})

test.describe('primer uso', () => {
  test('sin proyecto: lo dice y cómo abrir uno', async ({ page, abrir }) => {
    await abrir(page, { puente: false, hash: '#sin-servicio=sin_proyecto' })
    await expect(page.locator('[data-sin-servicio="sin_proyecto"]')).toContainText('No se ha abierto ningún proyecto.')
    await expect(page.locator('[data-servicio]')).toContainText('Sin servicio')
  })

  test('sin el puente de la app: lo dice en vez de quedarse en blanco', async ({ page, abrir }) => {
    await abrir(page, { puente: false })
    await expect(page.locator('[data-sin-servicio="sin_puente"]')).toContainText('no se ha abierto desde la aplicación')
  })

  test('proyecto vacío: dice que no hay conjuntos y qué es uno', async ({ page, abrir }) => {
    await abrir(page, { variante: 'vacio' })
    await expect(page.locator('[data-vacio="proyecto_sin_conjuntos"]')).toContainText('no tiene ningún conjunto')
    await expect(columna(page)).toContainText('Sin conjunto abierto')
  })

  test('conjunto sin piezas: lo dice, y las herramientas del visor quedan apagadas', async ({ page, abrir }) => {
    await abrir(page)
    await esperarDibujo(page)
    const version = await page.evaluate(() => (window as any).__talosPruebas.versionDibujada)
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('sin_piezas')
    await esperarDibujo(page, version + 1)
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toContainText('no tiene piezas')
    await expect(page.getByRole('button', { name: 'Frente' })).toBeDisabled()
    await expect(page.getByRole('slider', { name: 'Despiece' })).toBeDisabled()
  })

  test('sin carpeta de estado: lo dice, y las mallas de «measure» salen como «sin malla» con su motivo', async ({ page, abrir }) => {
    await abrir(page, { sinEstado: true })
    await esperarDibujo(page)
    await expect(page.locator('[data-sin-estado]')).toContainText('sin carpeta de estado')
    await abrirLista(page)
    await expect(page.getByLabel('Piezas del conjunto').locator('[data-sin-malla="tapa"]')).toBeVisible()
    await expect(fila(page, 'simulate').locator('.fila__nota')).toContainText('sin contrastar con el original')
  })
})
