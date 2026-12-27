// Inventario de controles: ningún botón muerto. Cada control interactivo de la página (botones, pestañas, entradas,
// selectores, desplegables, el lienzo del visor y los atajos anunciados) es una de tres cosas:
//   1. hace algo: lleva `data-hace="<qué>"` y ese «qué» está en HACE, con una comprobación que se ejecuta aquí;
//   2. no se puede usar: está dentro de un `Apagado` (atenuado, sin cambio al pasar ni al pulsar, `disabled` o
//      `aria-disabled`, y al pasar por encima dice por qué; si aún no existe, «Coming soon» a la vista y qué hará);
//   3. no es un control: una fila de datos (`.fila` que no es un botón), sin puntero de mano ni cambio al pasar.
// Un control nuevo que no sea ninguna de las tres hace fallar la prueba con su nombre.
import type { Locator, Page } from '@playwright/test'
import { expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'
import { enumerar, type Visto } from './inventario.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase, type Respuestas } from './malo.ts'
import { ESPACIO_FALSO, llamadas, ponerPuenteFalso } from './puente-ajustes.ts'
import { ponerPuenteExportar } from './puente-exportar.ts'
import { putMachiningBridge } from './puente-machining.ts'
import { putElectronicsBridge } from './puente-electronics.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const panelExportar = (page: Page) => page.getByRole('dialog', { name: 'Exportar' })
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
/** Lo que cada «qué» de `data-hace` hace, comprobado con un ejemplo. Recibe el primero visible con ese `data-hace`. */
type Comprobacion = (page: Page, el: Locator) => Promise<void>
const pixeles = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.contarPixelesNoFondo().noFondo as number)
const camara = (page: Page) => page.evaluate(() => JSON.stringify((window as any).__talosPruebas.visor.camaraActual()))

const HACE = new Map<string, Comprobacion>([
  ...(['notas', 'nota-nueva'] as const).map((que): [string, Comprobacion] => [que, async (page, e) => {
    await e.click()
    await expect(page.locator('[data-hace="escribir-nota"]')).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-nota]')).toHaveCount(0)
  }]),
  ['alternar-columna', async (page) => {
    await page.locator('[data-alternar="derecha"]').click()
    await expect(columna(page)).toHaveCount(0)
    await page.locator('[data-alternar="derecha"]').click()
    await expect(columna(page)).toBeVisible()
    await page.locator('[data-alternar="izquierda"]').click()
    await expect(page.getByRole('complementary', { name: 'Agentes y cuentas' })).toHaveCount(0)
    await page.locator('[data-alternar="izquierda"]').click()
    await expect(page.getByRole('complementary', { name: 'Agentes y cuentas' })).toBeVisible()
  }],
  ['elegir-conjunto', async (page, el) => {
    await el.selectOption('sin_piezas')
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible({ timeout: 30_000 })
    await el.selectOption('banco')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length), { timeout: 30_000 }).toBeGreaterThan(0)
  }],
  ['abrir-exportar', async (page, el) => {
    await el.click()
    await expect(panelExportar(page)).toBeVisible()
    await el.click()
    await expect(panelExportar(page)).toHaveCount(0)
  }],
  // What there is inside: machining.spec.ts, which has its own inventory.
  ['machining', async (page, el) => {
    await el.click()
    await expect(page.locator('[data-machining]')).toBeVisible()
    await page.locator('[data-hace="machining-leave"]').click()
    await expect(page.locator('[data-machining]')).toHaveCount(0)
    await trasPrimeraImagen(page)
    // The 3D comes back with its list of parts folded, and the rest of this test needs it as it was.
    await page.locator('.lista-cuerpos__cabecera').click()
  }],
  // Same: electronics.spec.ts has the inventory of what there is inside.
  ['electronics', async (page, el) => {
    await el.click()
    await expect(page.locator('[data-electronics]')).toBeVisible()
    await page.locator('[data-hace="electronics-leave"]').click()
    await expect(page.locator('[data-electronics]')).toHaveCount(0)
    await trasPrimeraImagen(page)
    await page.locator('.lista-cuerpos__cabecera').click()
  }],
  ['component-electronics', async (page, el) => {
    await el.click()
    await expect(page.locator('[data-electronics]')).toBeVisible()
    await page.keyboard.press('Escape')
    await trasPrimeraImagen(page)
    await page.keyboard.press('Escape')
    await page.locator('.lista-cuerpos__cabecera').click()
  }],
  ['machine-this-part', async (page, el) => {
    await el.click()
    await expect(page.locator('[data-machining-part="tapa"]')).toBeVisible()
    await page.keyboard.press('Escape')
    await trasPrimeraImagen(page)
    await page.keyboard.press('Escape')
    await page.locator('.lista-cuerpos__cabecera').click()
  }],
  // La pestaña del modo en que está la ventana (la única que hay hoy): está elegida y sigue elegida al pulsarla.
  ['modo-normal', async (_page, el) => {
    await expect(el).toHaveAttribute('aria-selected', 'true')
    await el.click()
    await expect(el).toHaveAttribute('aria-selected', 'true')
  }],
  ['vista-3d', async (_page, el) => {
    await expect(el).toHaveAttribute('aria-selected', 'true')
    await el.click()
    await expect(el).toHaveAttribute('aria-selected', 'true')
  }],
  ['visor', async (page, el) => {
    // Arrastrar gira la cámara.
    const antes = await camara(page)
    const c = (await el.boundingBox())!
    await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2)
    await page.mouse.down()
    await page.mouse.move(c.x + c.width / 2 + 120, c.y + c.height / 2 + 30, { steps: 6 })
    await page.mouse.up()
    await expect.poll(() => camara(page)).not.toBe(antes)
  }],
  ['desplegar-piezas', async (page, el) => {
    const abierta = (await el.getAttribute('aria-expanded')) === 'true'
    await el.click()
    await expect(el).toHaveAttribute('aria-expanded', String(!abierta))
    await el.click()
    await expect(el).toHaveAttribute('aria-expanded', String(abierta))
  }],
  ['desplegar-tornillos', async (page, el) => {
    const abierta = (await el.getAttribute('aria-expanded')) === 'true'
    await el.click()
    await expect(el).toHaveAttribute('aria-expanded', String(!abierta))
    await el.click()
  }],
  ['elegir-cuerpo', async (page, el) => {
    const id = await el.getAttribute('data-cuerpo')
    await el.click()
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe(id)
    await page.keyboard.press('Escape')
  }],
  ['vista', async (page) => {
    await page.getByRole('button', { name: 'Planta' }).click()
    const planta = await camara(page)
    await page.getByRole('button', { name: 'Frente' }).click()
    await expect.poll(() => camara(page)).not.toBe(planta)
  }],
  ['encuadrar', async (page, el) => {
    await page.evaluate(() => { const v = (window as any).__talosPruebas.visor; v.girar(50); v.dibujarYa() })
    const antes = await camara(page)
    await el.click()
    await expect.poll(() => camara(page)).not.toBe(antes)
  }],
  ['eje-de-corte', async (page, el) => {
    const px = await pixeles(page)
    await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
    await expect(page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' })).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => pixeles(page)).not.toBe(px)
    void el
  }],
  ['posicion-del-corte', async (page, el) => {
    if (await el.isDisabled()) {
      await expect(el).toHaveAttribute('title', /Elige antes un eje de corte/)
      await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
    }
    await expect(el).toBeEnabled()
    const px = await pixeles(page)
    await el.focus()
    await page.keyboard.press('Home')
    await expect.poll(() => pixeles(page)).not.toBe(px)
  }],
  ['invertir-corte', async (page, el) => {
    if (await el.isDisabled()) {
      await expect(el).toHaveAttribute('title', /Elige antes un eje de corte/)
      await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
    }
    const px = await pixeles(page)
    await el.click()
    await expect(el).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => pixeles(page)).not.toBe(px)
  }],
  ['despiece', async (page, el) => {
    const z0 = await page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa')[2])
    await el.focus()
    await page.keyboard.press('End')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa')[2])).not.toBe(z0)
    await page.keyboard.press('Home')
  }],
  ['abrir-resultado', async (page, el) => {
    await el.click()
    await expect(columna(page).locator('[data-recibo-abierto]')).toBeVisible()
    await columna(page).locator('[data-volver]').click()
  }],
  ['volver-a-la-lista', async (page, el) => {
    await el.click()
    await expect(columna(page).locator('[data-recibo-abierto]')).toHaveCount(0)
  }],
  ['desplegar-anteriores', async (page, el) => {
    const abierta = (await el.getAttribute('aria-expanded')) === 'true'
    await el.click()
    await expect(el).toHaveAttribute('aria-expanded', String(!abierta))
  }],
  ['volver-al-conjunto', async (page, el) => {
    await el.click()
    await expect(columna(page).locator('[data-vista="conjunto"]')).toBeVisible()
  }],
  ['plegar-datos', async (_page, el) => {
    const abierto = await el.evaluate((s) => (s.parentElement as HTMLDetailsElement).open)
    await el.click()
    await expect.poll(() => el.evaluate((s) => (s.parentElement as HTMLDetailsElement).open)).toBe(!abierto)
  }],
  // Simulaciones (§9): abrir la fila la pinta en el visor; volver, el campo, la deformada y el contorno la cambian.
  ['abrir-simulacion', async (page) => {
    await simulacionAbierta(page, 'tapa_tensiones')
    await page.keyboard.press('Escape')
    await expect.poll(() => simAbierta(page)).toBeNull()
  }],
  ['desplegar-tipo', async (page, el) => {
    const antes = await el.getAttribute('aria-expanded')
    await el.click()
    await expect(el).not.toHaveAttribute('aria-expanded', antes!)
    await el.click()
    await expect(el).toHaveAttribute('aria-expanded', antes!)
    void page
  }],
  ['ver-no-leidas', async (page, el) => {
    await el.click()
    await expect(page.locator('[data-simulacion-ilegible]')).toBeVisible()
    await el.click()
    await expect(page.locator('[data-simulacion-ilegible]')).toHaveCount(0)
  }],
  ['cerrar-simulacion', async (page) => {
    if (!(await simAbierta(page))) await simulacionAbierta(page, 'tapa_tensiones')
    await page.locator('[data-hace="cerrar-simulacion"]').filter({ visible: true }).first().click()
    await expect.poll(() => simAbierta(page)).toBeNull()
  }],
  ['campo-de-simulacion', async (page) => {
    await simulacionAbierta(page, 'tapa_tensiones')
    await page.locator('[data-hace="campo-de-simulacion"]', { hasText: 'Desplazamiento' }).click()
    await expect.poll(async () => (await simAbierta(page))?.campo).toBe(1)
    await expect(page.locator('[data-escala]')).toContainText('Desplazamiento')
    await page.keyboard.press('Escape')
  }],
  ['deformada', async (page) => {
    await simulacionAbierta(page, 'tapa_tensiones')
    await page.locator('[data-hace="deformada"]').click()
    await expect.poll(async () => (await simAbierta(page))?.exageracion).toBe(200)
    await page.keyboard.press('Escape')
  }],
  ['exageracion', async (page) => {
    await simulacionAbierta(page, 'tapa_tensiones')
    const el = page.locator('[data-hace="exageracion"]')
    await expect(el).toBeDisabled()
    await expect(el).toHaveAttribute('title', /Enciende antes la deformada/)
    await page.locator('[data-hace="deformada"]').click()
    await el.focus()
    await page.keyboard.press('End')
    await expect.poll(async () => (await simAbierta(page))?.exageracion).toBe(800)
    await page.keyboard.press('Escape')
  }],
  ['contorno-sin-deformar', async (page) => {
    await simulacionAbierta(page, 'tapa_tensiones')
    await page.locator('[data-hace="deformada"]').click()
    const el = page.locator('[data-hace="exageracion"]')
    await el.focus()
    await page.keyboard.press('End')
    await expect.poll(async () => (await simAbierta(page))?.exageracion).toBe(800)
    // Lo que se ve: el contorno añade dibujo (revisión E1p, mutante m4: la marca cambiaba y no se veía nada).
    const visor = (f: string) => page.evaluate((x) => (window as any).__talosPruebas.visor[x](), f)
    const sin = (await visor('contarPixelesNoFondo')).noFondo as number
    const huella = await visor('huellaDeImagen')
    await page.locator('[data-hace="contorno-sin-deformar"]').click()
    await expect.poll(async () => (await simAbierta(page))?.verOriginal).toBe(true)
    await expect.poll(() => visor('huellaDeImagen')).not.toBe(huella)
    expect((await visor('contarPixelesNoFondo')).noFondo).toBeGreaterThan(sin)
    await page.keyboard.press('Escape')
  }],
  // §9.8 (la «tal cual»): cada botón cambia lo que dice que cambia y la imagen.
  ['ver-en-el-conjunto', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const huella = await visorHace(page, 'huellaDeImagen')
    await page.locator('[data-hace="ver-en-el-conjunto"]').click()
    await expect.poll(async () => (await simAbierta(page))?.modo).toBe('conjunto')
    expect((await visorHace(page, 'cuerposVisibles')).length).toBeGreaterThan(0)
    await expect.poll(() => visorHace(page, 'huellaDeImagen')).not.toBe(huella)
    await page.locator('[data-hace="ver-en-el-conjunto"]').click()
    await expect.poll(async () => (await simAbierta(page))?.modo).toBe('sola')
    expect(await visorHace(page, 'cuerposVisibles')).toEqual([])
    await page.keyboard.press('Escape')
  }],
  ['color-exacto', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const huella = await visorHace(page, 'huellaDeImagen')
    await page.locator('[data-hace="color-exacto"]').click()
    await expect.poll(async () => (await simAbierta(page))?.luces).toBe(false)
    await expect.poll(() => visorHace(page, 'huellaDeImagen')).not.toBe(huella)
    await page.keyboard.press('Escape')
  }],
  ['aristas-de-la-malla', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const huella = await visorHace(page, 'huellaDeImagen')
    await page.locator('[data-hace="aristas-de-la-malla"]').click()
    await expect.poll(async () => (await simAbierta(page))?.aristas).toBe(false)
    await expect.poll(() => visorHace(page, 'huellaDeImagen')).not.toBe(huella)
    await page.keyboard.press('Escape')
  }],
  ['vista-de-la-simulacion', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const inicial = await visorHace(page, 'camaraActual')
    await page.evaluate(() => (window as any).__talosPruebas.visor.girar(40))
    await expect.poll(() => visorHace(page, 'camaraActual')).not.toEqual(inicial)
    await page.locator('[data-hace="vista-de-la-simulacion"]').click()
    const c = await visorHace(page, 'camaraActual')
    for (const i of [0, 1, 2]) expect(c.posicion[i]).toBeCloseTo(inicial.posicion[i], 3)
    await page.keyboard.press('Escape')
  }],
  // Los supuestos de la simulación, tras su botón de la barra: lo abre, y Esc lo cierra sin cerrar la simulación.
  ['ver-supuestos', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const b = page.locator('[data-hace="ver-supuestos"]')
    const supuestos = page.locator('[data-supuestos-en-visor]')
    await expect(b).toHaveAttribute('aria-expanded', 'false')
    await expect(supuestos).toBeHidden()
    await b.click()
    await expect(b).toHaveAttribute('aria-expanded', 'true')
    await expect(supuestos).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(supuestos).toBeHidden()
    expect((await simAbierta(page))?.id).toBe('tapa_tal_cual')
    await page.keyboard.press('Escape')
  }],
  // La fuerza (F1: la «tal cual» deja cambiarla de 1 a 50 N sin recalcular): el deslizador, la casilla y «como se
  // simuló» cambian el valor de la flecha (y con él lo demás: fuerza.spec.ts).
  ['fuerza', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    await page.locator('[data-hace="fuerza"]').focus()
    await page.keyboard.press('End')
    await expect(page.locator('[data-etiqueta-carga]')).toHaveText('50 N')
    await page.keyboard.press('Escape')
  }],
  ['fuerza-escrita', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const c = page.locator('[data-hace="fuerza-escrita"]')
    await c.fill('25')
    await c.press('Enter')
    await expect(page.locator('[data-etiqueta-carga]')).toHaveText('25 N')
    await page.keyboard.press('Escape')
  }],
  ['fuerza-como-se-simulo', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const b = page.locator('[data-hace="fuerza-como-se-simulo"]')
    await expect(b).toBeDisabled()
    await expect(b).toHaveAttribute('title', /Ya está a la fuerza con que se simuló/)
    await page.locator('[data-hace="fuerza-escrita"]').fill('25')
    await page.locator('[data-hace="fuerza-escrita"]').press('Enter')
    await expect(b).toBeEnabled()
    await b.click()
    await expect(page.locator('[data-etiqueta-carga]')).toHaveText('10 N')
    await page.keyboard.press('Escape')
  }],
  // El cajón de la columna (F1b): una línea se abre y se cierra, y «Ver todo» abre todas y las pliega.
  ['ver-linea-simulacion', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const b = page.locator('[data-numero] [data-hace="ver-linea-simulacion"]').first()
    const nota = page.locator('[data-numero] .linea-sim__detalle').first()
    await expect(nota).toBeHidden()
    await b.click()
    await expect(b).toHaveAttribute('aria-expanded', 'true')
    await expect(nota).toBeVisible()
    await b.click()
    await expect(nota).toBeHidden()
    await page.keyboard.press('Escape')
  }],
  ['ver-todo-simulacion', async (page) => {
    await simulacionAbierta(page, 'tapa_tal_cual')
    const b = page.locator('[data-hace="ver-todo-simulacion"]')
    await b.click()
    await expect(b).toHaveText('Plegar todo')
    await expect(page.locator('[data-hace="ver-linea-simulacion"][aria-expanded="false"]')).toHaveCount(0)
    await b.click()
    await expect(b).toHaveText('Ver todo')
    await expect(page.locator('[data-hace="ver-linea-simulacion"][aria-expanded="true"]')).toHaveCount(0)
    await page.keyboard.press('Escape')
  }],
  // La imagen de una simulación que solo trae imagen: se ve el PNG (no es un lienzo en blanco).
  ['imagen-de-simulacion', async (page) => {
    if (!(await page.locator('[data-imagen-simulacion]').count())) await pulsarSimulacion(page, 'aire_demo')
    const c = page.locator('canvas[data-hace="imagen-de-simulacion"]')
    await expect(c).toHaveAttribute('width', '240')
    expect(await c.evaluate((x: HTMLCanvasElement) => Array.from(x.getContext('2d')!.getImageData(0, 0, 1, 1).data))).toEqual([40, 60, 220, 255])
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-imagen-simulacion]')).toHaveCount(0)
  }],
])
const simAbierta = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.simulacionAbierta() as {
  id: string; campo: number; exageracion: number | null; verOriginal: boolean; modo: 'sola' | 'conjunto'; luces: boolean; aristas: boolean
} | null)
const visorHace = (page: Page, f: string) => page.evaluate((x) => (window as any).__talosPruebas.visor[x](), f)
/** Abre la simulación `id` desde su fila (si no está ya abierta) y espera a verla en el visor. */
async function simulacionAbierta(page: Page, id: string): Promise<void> {
  if ((await simAbierta(page))?.id !== id) await pulsarSimulacion(page, id)
  await expect.poll(async () => (await simAbierta(page))?.id ?? null, { timeout: 30_000 }).toBe(id)
}

/**
 * Lo de la hoja de ajustes (con el puente de pega: lo que hace la app de verdad al otro lado, en
 * pruebas/electron/ajustes.spec.ts). Cada comprobación abre la hoja en su sección; las teclas de Atajos comprueban
 * que el atajo existe de verdad en la ventana.
 */
const hojaAjustes = (page: Page) => page.getByRole('dialog', { name: 'Ajustes' })
async function enSeccion(page: Page, s: string): Promise<void> {
  if ((await hojaAjustes(page).count()) === 0) await page.locator('[data-hace="abrir-ajustes"]').click()
  await hojaAjustes(page).locator(`[data-hace="seccion-ajustes"][data-seccion="${s}"]`).click()
}
async function cerrarHoja(page: Page): Promise<void> {
  if (await hojaAjustes(page).count()) await page.keyboard.press('Escape')
  await expect(hojaAjustes(page)).toHaveCount(0)
}
const enHoja = (seccion: string, que: string, f: (page: Page, el: Locator) => Promise<void>): [string, Comprobacion] =>
  [que, async (page) => {
    await enSeccion(page, seccion)
    await f(page, hojaAjustes(page).locator(`[data-hace="${que}"]`).filter({ visible: true }).first())
    await cerrarHoja(page)
  }]
const raiz = (page: Page, a: string) => page.evaluate((x) => document.documentElement.getAttribute(x), a)
const centroVisor = async (page: Page) => {
  const c = (await page.locator('[data-hace="visor"]').boundingBox())!
  return { x: c.x + c.width / 2, y: c.y + c.height / 2 }
}
const HACE_HOJA = new Map<string, Comprobacion>([
  ['abrir-ajustes', async (page, el) => {
    await el.click()
    await expect(hojaAjustes(page)).toBeVisible()
    await cerrarHoja(page)
  }],
  enHoja('apariencia', 'cerrar-ajustes', async (page, el) => {
    await el.click()
    await expect(hojaAjustes(page)).toHaveCount(0)
  }),
  enHoja('apariencia', 'buscar-ajustes', async (page, el) => {
    await el.fill('licencia')
    await expect(hojaAjustes(page).locator('[data-bloque]')).toHaveCount(1)
    await el.fill('')
  }),
  enHoja('apariencia', 'seccion-ajustes', async (page) => {
    const fila = hojaAjustes(page).locator('[data-hace="seccion-ajustes"][data-seccion="atajos"]')
    await fila.click()
    await expect(fila).toHaveAttribute('aria-current', 'page')
  }),
  // Idioma: en inglés la hoja se llama «Settings»; se vuelve al español antes de cerrarla.
  enHoja('apariencia', 'elegir-idioma', async (page) => {
    await hojaAjustes(page).locator('[data-hace="elegir-idioma"][data-valor="en"]').click()
    expect(await raiz(page, 'lang')).toBe('en')
    const settings = page.getByRole('dialog', { name: 'Settings' })
    await expect(settings.locator('[data-bloque="idioma"]')).toContainText('Language · Idioma')
    await settings.locator('[data-hace="elegir-idioma"][data-valor="es"]').click()
    expect(await raiz(page, 'lang')).toBe('es')
    await expect(hojaAjustes(page).locator('[data-bloque="idioma"]')).toContainText('Idioma · Language')
  }),
  enHoja('apariencia', 'elegir-tema', async (page) => {
    await hojaAjustes(page).locator('[data-hace="elegir-tema"][data-valor="oscuro"]').click()
    expect(await raiz(page, 'data-tema')).toBe('oscuro')
    await hojaAjustes(page).locator('[data-hace="elegir-tema"][data-valor="claro"]').click()
    expect(await raiz(page, 'data-tema')).toBe('claro')
  }),
  // Estilo de la ventana: con «hoy» (de serie) ambiente, intensidad y degradado están apagados y dicen por qué; se
  // comprueban con un estilo con marco y se vuelve a «hoy».
  enHoja('apariencia', 'elegir-estilo', async (page) => {
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="mesa"]').click()
    expect([await raiz(page, 'data-estilo'), await raiz(page, 'data-con-marco'), await raiz(page, 'data-intensidad')]).toEqual(['mesa', 'si', '100'])
    expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { estilo: 'mesa', intensidad: 100 }])
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="hoy"]').click()
    expect(await raiz(page, 'data-con-marco')).toBe('no')
  }),
  enHoja('apariencia', 'elegir-ambiente', async (page, el) => {
    await expect(el).toBeDisabled()
    await expect(hojaAjustes(page).locator(`#${await el.getAttribute('aria-describedby')}`)).toBeVisible()
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="marco"]').click()
    await hojaAjustes(page).locator('[data-hace="elegir-ambiente"][data-valor="glaciar"]').click()
    expect(await raiz(page, 'data-ambiente')).toBe('glaciar')
    expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { ambiente: 'glaciar' }])
    await hojaAjustes(page).locator('[data-hace="elegir-ambiente"][data-valor="indigo"]').click()
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="hoy"]').click()
  }),
  enHoja('apariencia', 'elegir-intensidad', async (page, el) => {
    await expect(el).toBeDisabled()
    await expect(hojaAjustes(page).locator(`#${await el.getAttribute('aria-describedby')}`)).toBeVisible()
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="piezas"]').click()
    await el.fill('40')
    expect(await raiz(page, 'data-intensidad')).toBe('40')
    await expect.poll(async () => (await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { intensidad: 40 }])
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="hoy"]').click()
  }),
  enHoja('apariencia', 'elegir-degradado', async (page, el) => {
    await expect(el).toBeDisabled()
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="marco"]').click()
    await hojaAjustes(page).locator('[data-hace="elegir-degradado"][data-valor="liso"]').click()
    expect(await raiz(page, 'data-degradado')).toBe('liso')
    await hojaAjustes(page).locator('[data-hace="elegir-degradado"][data-valor="degradado"]').click()
    expect(await raiz(page, 'data-degradado')).toBe('degradado')
    await hojaAjustes(page).locator('[data-hace="elegir-estilo"][data-valor="hoy"]').click()
  }),
  enHoja('apariencia', 'elegir-acento', async (page) => {
    await hojaAjustes(page).locator('[data-hace="elegir-acento"][data-valor="indigo"]').click()
    expect(await raiz(page, 'data-acento')).toBe('indigo')
    await hojaAjustes(page).locator('[data-hace="elegir-acento"][data-valor="azul"]').click()
  }),
  enHoja('apariencia', 'elegir-letra', async (page) => {
    await hojaAjustes(page).locator('[data-hace="elegir-letra"][data-valor="grande"]').click()
    expect(await raiz(page, 'data-letra')).toBe('grande')
    await hojaAjustes(page).locator('[data-hace="elegir-letra"][data-valor="normal"]').click()
  }),
  enHoja('apariencia', 'restablecer-ajustes', async (page, el) => {
    await hojaAjustes(page).locator('[data-hace="elegir-tema"][data-valor="oscuro"]').click()
    await el.click()
    expect(await raiz(page, 'data-tema')).toBe('claro')
  }),
  // Lo que contesta la aplicación se VE junto al botón que lo pidió (no basta con llamar al puente: I-4 de la revisión).
  enHoja('espacio', 'abrir-proyecto', async (page, el) => {
    await el.click()
    await expect(hojaAjustes(page).locator('[data-espacio-aviso][data-aviso-de="proyecto"]')).toBeVisible()
    expect((await llamadas(page)).at(-1)).toEqual(['abrirProyecto'])
  }),
  enHoja('espacio', 'cambiar-estado', async (page, el) => {
    await el.click()
    await expect(hojaAjustes(page).locator('[data-espacio-aviso][data-aviso-de="estado"]')).toBeVisible()
    expect((await llamadas(page)).at(-1)).toEqual(['cambiarEstado'])
  }),
  enHoja('espacio', 'abrir-reciente', async (page, el) => {
    const id = await el.getAttribute('data-reciente')
    await el.click()
    await expect(hojaAjustes(page).locator(`[data-espacio-aviso][data-aviso-de="reciente:${id}"]`)).toBeVisible()
    expect((await llamadas(page)).at(-1)).toEqual(['abrirReciente', id])
  }),
  // Atajos: la tecla de la tabla es de verdad.
  enHoja('atajos', 'atajo-ajustes', async (page) => {
    await cerrarHoja(page)
    await page.keyboard.press('Control+,')
    await expect(hojaAjustes(page)).toBeVisible()
  }),
  enHoja('atajos', 'atajo-nota-nueva', async (page) => {
    await cerrarHoja(page)
    await page.keyboard.press('Control+n')
    await expect(page.locator('[data-hace="escribir-nota"]')).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-nota]')).toHaveCount(0)
  }),
  enHoja('atajos', 'atajo-acabar-nota', async (page) => {
    await cerrarHoja(page)
    for (const tecla of ['Enter', 'Escape']) {
      await page.keyboard.press('Control+n')
      await page.keyboard.type('una nota')
      await page.keyboard.press(tecla)
      await expect(page.locator('[data-hace="escribir-nota"]')).toHaveCount(0)
      await expect(page.locator('[data-hace="editar-nota"]')).toHaveText(['una nota'])
      await page.locator('[data-hace="borrar-nota"]').click()
    }
  }),
  enHoja('atajos', 'atajo-cerrar-hoja', async (page) => {
    await page.keyboard.press('Escape')
    await expect(hojaAjustes(page)).toHaveCount(0)
  }),
  enHoja('atajos', 'atajo-cerrar-exportar', async (page, el) => {
    await expect(el).toHaveText('Esc')
    await cerrarHoja(page)
    await page.locator('[data-hace="abrir-exportar"]').click()
    await expect(panelExportar(page)).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(panelExportar(page)).toHaveCount(0)
  }),
  enHoja('atajos', 'atajo-close-machining', async (page, el) => {
    await expect(el).toHaveText('Esc')
    await cerrarHoja(page)
    await page.locator('[data-hace="machining"]').click()
    await expect(page.locator('[data-machining]')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-machining]')).toHaveCount(0)
    await trasPrimeraImagen(page)
    await page.locator('.lista-cuerpos__cabecera').click()
  }),
  enHoja('atajos', 'atajo-close-electronics', async (page, el) => {
    await expect(el).toHaveText('Esc')
    await cerrarHoja(page)
    await page.locator('[data-hace="electronics"]').click()
    await expect(page.locator('[data-electronics]')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-electronics]')).toHaveCount(0)
    await trasPrimeraImagen(page)
    await page.locator('.lista-cuerpos__cabecera').click()
  }),
  enHoja('atajos', 'atajo-cerrar-supuestos', async (page, el) => {
    await expect(el).toHaveText('Esc')
    await cerrarHoja(page)
    await simulacionAbierta(page, 'tapa_tensiones')
    const b = page.locator('[data-hace="ver-supuestos"]')
    await b.click()
    await expect(b).toHaveAttribute('aria-expanded', 'true')
    await page.keyboard.press('Escape')
    await expect(b).toHaveAttribute('aria-expanded', 'false')
    expect((await simAbierta(page))?.id).toBe('tapa_tensiones')
    await page.keyboard.press('Escape')
    await expect.poll(() => simAbierta(page)).toBe(null)
  }),
  enHoja('atajos', 'atajo-cerrar-simulacion', async (page) => {
    await cerrarHoja(page)
    await simulacionAbierta(page, 'tapa_tensiones')
    await expect(page.locator('[data-hace="ver-supuestos"]')).toHaveAttribute('aria-expanded', 'false')
    await page.keyboard.press('Escape')
    await expect.poll(() => simAbierta(page)).toBe(null)
  }),
  enHoja('atajos', 'atajo-cerrar-resultado', async (page) => {
    await cerrarHoja(page)
    await columna(page).locator('button[data-orden="fits"]').first().click()
    await expect(columna(page).locator('[data-recibo-abierto]')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(columna(page).locator('[data-recibo-abierto]')).toHaveCount(0)
  }),
  enHoja('atajos', 'atajo-soltar-pieza', async (page) => {
    await cerrarHoja(page)
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe('tapa')
    await page.keyboard.press('Escape')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe(null)
  }),
  enHoja('atajos', 'atajo-deslizador', async (page) => {
    await cerrarHoja(page)
    const z0 = await page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa')[2])
    await page.locator('[data-hace="despiece"]').focus()
    await page.keyboard.press('End')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.centroDe('tapa')[2])).not.toBe(z0)
    await page.keyboard.press('ArrowLeft')
    await page.keyboard.press('Home')
  }),
  enHoja('atajos', 'raton-girar', async (page) => {
    await cerrarHoja(page)
    const antes = await camara(page)
    const c = await centroVisor(page)
    await page.mouse.move(c.x, c.y)
    await page.mouse.down()
    await page.mouse.move(c.x + 100, c.y + 20, { steps: 6 })
    await page.mouse.up()
    await expect.poll(() => camara(page)).not.toBe(antes)
  }),
  enHoja('atajos', 'raton-acercar', async (page) => {
    await cerrarHoja(page)
    const antes = await camara(page)
    const c = await centroVisor(page)
    await page.mouse.move(c.x, c.y)
    await page.mouse.wheel(0, -300)
    await expect.poll(() => camara(page)).not.toBe(antes)
  }),
  enHoja('atajos', 'raton-desplazar', async (page) => {
    await cerrarHoja(page)
    const c = await centroVisor(page)
    for (const como of ['derecho', 'mayus'] as const) {
      const antes = await camara(page)
      await page.mouse.move(c.x, c.y)
      if (como === 'mayus') await page.keyboard.down('Shift')
      await page.mouse.down({ button: como === 'derecho' ? 'right' : 'left' })
      await page.mouse.move(c.x + 60, c.y + 40, { steps: 6 })
      await page.mouse.up({ button: como === 'derecho' ? 'right' : 'left' })
      if (como === 'mayus') await page.keyboard.up('Shift')
      await expect.poll(() => camara(page), como).not.toBe(antes)
    }
  }),
  enHoja('atajos', 'raton-elegir', async (page) => {
    await cerrarHoja(page)
    await page.evaluate(() => (window as any).__talosPruebas.visor.encuadrar?.())
    const c = await centroVisor(page)
    // Pulsar sin arrastrar en el centro del conjunto elige la pieza de debajo; en el fondo (una esquina), la suelta.
    await page.mouse.click(c.x, c.y)
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).not.toBe(null)
    const v = (await page.locator('[data-hace="visor"]').boundingBox())!
    await page.mouse.click(v.x + 8, v.y + v.height - 8)
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe(null)
  }),
])

/** Los que solo salen en estados de fallo; sus pruebas (H-3, N-1, límites por zona, arranque) los pulsan y miran el efecto. */
const HACE_EN_OTRAS_PRUEBAS = new Set([
  'reintentar', 'rehacer-zona', 'rearrancar-servicio', 'recargar-ventana', 'ver-mas-anteriores',
  // Solo tras un fallo pasajero al bajar una simulación: lo pulsa «M2» de simulaciones.spec.ts.
  'reintentar-simulacion',
  // Solo con una nota escrita: los pulsa notas.spec.ts.
  'escribir-nota', 'editar-nota', 'subir-nota', 'bajar-nota', 'borrar-nota', 'recuperar-nota',
  // Solo con el generador de simulaciones: los pulsa generar.spec.ts.
  'generar-simulacion', 'regenerar-simulacion', 'reintentar-generar', 'ver-motivo-simulacion', 'parar-simulacion',
  // Los del panel de «Exportar»: los pulsa exportar.spec.ts.
  'formato-exportar', 'cargas-exportar', 'exportar', 'parar-exportar', 'reintentar-exportar', 'ensenar-carpeta', 'ver-no-lleva',
  // Only in the notice of a project from an earlier TALOS: convert.spec.ts presses them.
  'convert-copy', 'stop-converting',
])

/** Lo que tiene que cumplir un control apagado: lo dice, no reacciona al ratón y no cambia nada al pulsarlo. */
async function comprobarApagado(page: Page, envoltorio: Locator): Promise<string> {
  const control = envoltorio.locator(':scope > :first-child')
  const globo = envoltorio.locator(':scope > .todavia__globo')
  await expect(globo).toHaveText(/^(Coming soon\. |Ahora no se puede: ).+\.$/)
  // «Coming soon», tal cual, sin pasar el ratón y sin atenuar; y solo en lo que aún no existe.
  const luego = envoltorio.locator(':scope > .luego')
  const texto = (await globo.textContent()) ?? ''
  if (texto.startsWith('Coming soon')) {
    await expect(luego).toHaveText('Coming soon')
    await expect(luego).toBeVisible()
    expect(await luego.evaluate((e) => Number(getComputedStyle(e).opacity))).toBe(1)
  } else await expect(luego).toHaveCount(0)
  const desc = await control.getAttribute('aria-describedby')
  expect(desc && (await globo.getAttribute('id')) === desc, `${texto}: aria-describedby`).toBe(true)
  const apagado = await control.evaluate((e) => (e as HTMLButtonElement).disabled === true || e.getAttribute('aria-disabled') === 'true')
  expect(apagado, `${texto}: disabled o aria-disabled`).toBe(true)
  const estilo = () => control.evaluate((e) => {
    const c = getComputedStyle(e)
    return { opacidad: Number(c.opacity), cursor: c.cursor, fondo: c.backgroundColor, color: c.color, raya: c.textDecorationLine, sombra: c.boxShadow }
  })
  await page.mouse.move(5, 5)
  const antes = await estilo()
  expect(antes.opacidad, `${texto}: atenuado`).toBeLessThanOrEqual(0.6)
  expect(antes.cursor, `${texto}: sin puntero de mano`).not.toBe('pointer')
  await expect(globo).toBeHidden()
  const caja = (await control.boundingBox())!
  await page.mouse.move(caja.x + caja.width / 2, caja.y + caja.height / 2)
  await expect(globo, `${texto}: al pasar por encima se lee`).toBeVisible()
  expect(await estilo(), `${texto}: sin cambio al pasar`).toEqual(antes)
  // Pulsar no cambia nada de la ventana (ni el DOM ni el foco).
  const dom = () => page.evaluate(() => document.querySelector('.ventana')!.outerHTML)
  const domAntes = await dom()
  await page.mouse.click(caja.x + caja.width / 2, caja.y + caja.height / 2)
  await dormir(150)
  expect(await dom(), `${texto}: pulsar no cambia nada`).toBe(domAntes)
  expect(await estilo(), `${texto}: sin cambio al pulsar`).toEqual(antes)
  await page.mouse.move(5, 5)
  return texto
}

let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

test('inventario: cada control de la página hace algo comprobable o está apagado y dice «Coming soon» y qué hará, o por qué no se puede', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(600_000)
  const r = structuredClone({ ...base, mallas: {} }) as Respuestas
  r.mallas = base.mallas
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, respuesta: { ok: false, texto: 'No es un proyecto de TALOS. Sigues con el de antes.' } })
  await ponerPuenteExportar(page)
  await putMachiningBridge(page)
  await putElectronicsBridge(page)
  const a = await abrirContraMalo(page, { r })
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    // Se recorren los estados que enseñan controles distintos: reposo con todo desplegado, pieza elegida y resultado
    // abierto con sus datos.
    const vistos = new Map<string, Visto>()
    const juntar = async () => { for (const v of await enumerar(page)) vistos.set(`${v.clave}|${v.hace ?? ''}|${v.todavia}`, v) }
    await page.locator('.lista-cuerpos__cabecera').click()
    await page.getByRole('button', { name: /Tornillos/ }).click()
    for (const b of await columna(page).locator('[data-hace="desplegar-anteriores"]').all()) await b.click()
    await juntar()
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    await juntar()
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="motor"]').click()
    await juntar()
    await page.keyboard.press('Escape')
    await columna(page).locator('button[data-orden="fits"]').first().click()
    await expect(columna(page).locator('[data-arbol]')).toBeVisible()
    await juntar()
    await columna(page).locator('[data-volver]').click()
    // Una simulación abierta en el visor (con la deformada encendida) y una que solo trae imagen.
    await simulacionAbierta(page, 'tapa_tensiones')
    await page.locator('[data-hace="deformada"]').click()
    await juntar()
    await page.keyboard.press('Escape')
    // Y la «tal cual» (§9.8): la pieza sola, con sus botones de cómo se ve.
    await simulacionAbierta(page, 'tapa_tal_cual')
    await juntar()
    await page.keyboard.press('Escape')
    await pulsarSimulacion(page, 'aire_demo')
    await expect(page.locator('[data-imagen-simulacion]')).toBeVisible({ timeout: 30_000 })
    await juntar()
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-imagen-simulacion]')).toHaveCount(0)
    await page.locator('[data-hace="abrir-exportar"]').click()
    await expect(page.locator('[data-hace="exportar"]')).toBeVisible()
    await juntar()
    await page.keyboard.press('Escape')
    for (const s of ['apariencia', 'espacio', 'atajos', 'acerca']) {
      await enSeccion(page, s)
      await juntar()
    }
    await cerrarHoja(page)

    const muertos = [...vistos.values()].filter((v) => !v.hace && !v.todavia && !v.fila)
    expect(muertos.map((v) => v.clave), 'controles que ni hacen algo ni están apagados con su texto').toEqual([])
    const sinComprobar = [...new Set([...vistos.values()].map((v) => v.hace).filter((h): h is string => !!h && !HACE.has(h) && !HACE_HOJA.has(h) && !HACE_EN_OTRAS_PRUEBAS.has(h)))]
    expect(sinComprobar, '«data-hace» sin comprobación en esta prueba').toEqual([])

    // Las filas de datos (lo que falta, lo que no se entiende) no invitan a pulsar: ni mano ni cambio al pasar.
    for (const f of await page.locator('.fila:not(button):not([role="button"])').all()) {
      if (!(await f.isVisible()) || (await f.evaluate((e) => !!e.closest('[data-todavia]')))) continue
      const antes = await f.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join())
      expect(antes.startsWith('pointer'), 'fila de datos con puntero de mano').toBe(false)
      const caja = (await f.boundingBox())!
      await page.mouse.move(caja.x + 4, caja.y + 4)
      expect(await f.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join()), 'fila de datos que cambia al pasar').toBe(antes)
    }

    // Lo apagado: todos, uno a uno (como mínimo los que vio el dueño).
    const textos: string[] = []
    for (const e of await page.locator('[data-todavia]').all()) {
      if (await e.isVisible()) textos.push(await comprobarApagado(page, e))
    }
    for (const nombre of ['Extenso', 'Código']) await expect(page.getByRole('tab', { name: nombre })).toBeDisabled()
    for (const etiqueta of ['Añadir fotos', 'Escribir al agente', 'Dictar', 'Enviar', 'Añadir una cuenta', 'Dictar una nota']) {
      await expect(page.getByLabel(etiqueta, { exact: true })).toBeDisabled()
    }
    for (const fila of ['Nuevo agente', 'Encargo nuevo', 'Fotos del mensaje']) {
      await expect(page.locator('[data-todavia] .fila', { hasText: fila })).toHaveAttribute('aria-disabled', 'true')
    }
    expect(textos.length, textos.join('\n')).toBeGreaterThanOrEqual(11)

    // Lo que hace algo: se comprueba cada «qué», con el primero visible de cada uno.
    const hechos: string[] = []
    for (const [que, comprobar] of HACE) {
      const el = page.locator(`[data-hace="${que}"]`).filter({ visible: true }).first()
      if ((await el.count()) === 0) {
        // Algunos solo salen en un estado: el resultado abierto (volver, datos) o una pieza elegida.
        if (que === 'volver-a-la-lista' || que === 'plegar-datos') await columna(page).locator('button[data-orden="fits"]').first().click()
        else if (que === 'component-electronics') await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="motor"]').click()
        else if (que === 'volver-al-conjunto' || que === 'machine-this-part') await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
        else if (que === 'imagen-de-simulacion') {
          await pulsarSimulacion(page, 'aire_demo')
          await expect(page.locator('[data-imagen-simulacion]')).toBeVisible({ timeout: 30_000 })
        } else if (['cerrar-simulacion', 'campo-de-simulacion', 'deformada', 'exageracion', 'contorno-sin-deformar'].includes(que)) {
          await simulacionAbierta(page, 'tapa_tensiones')
        } else if (['ver-en-el-conjunto', 'color-exacto', 'aristas-de-la-malla', 'vista-de-la-simulacion', 'ver-supuestos', 'fuerza', 'fuerza-escrita', 'fuerza-como-se-simulo', 'ver-linea-simulacion', 'ver-todo-simulacion'].includes(que)) {
          await simulacionAbierta(page, 'tapa_tal_cual')
        }
      }
      const x = page.locator(`[data-hace="${que}"]`).filter({ visible: true }).first()
      await expect(x, `no se ve ningún «${que}»`).toHaveCount(1)
      await comprobar(page, x)
      if (await columna(page).locator('[data-volver]').count()) await columna(page).locator('[data-volver]').click()
      hechos.push(que)
    }
    expect(hechos.length).toBe(HACE.size)
    // Y lo de la hoja de ajustes, cada uno abriendo la hoja en su sección.
    for (const [que, comprobar] of HACE_HOJA) {
      await comprobar(page, page.locator(`[data-hace="${que}"]`).filter({ visible: true }).first())
      hechos.push(que)
    }
    expect(hechos.length).toBe(HACE.size + HACE_HOJA.size)
  } finally {
    await a.cerrar()
  }
})

test('captura: los controles apagados a 1920×1080 y lo que dicen al pasar por encima', async ({ page, vigilancia }) => {
  void vigilancia
  const salida = process.env.TALOS_SCREENSHOTS
  test.skip(!salida, 'solo cuando se piden capturas (TALOS_SCREENSHOTS=<carpeta>)')
  const r = structuredClone({ ...base, mallas: {} }) as Respuestas
  r.mallas = base.mallas
  const a = await abrirContraMalo(page, { r })
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await dormir(500)
    await page.screenshot({ path: `${salida}/controles_reposo_1920x1080.png` })
    for (const [nombre, loc] of [
      ['extenso', page.getByRole('tab', { name: 'Extenso' })],
      ['nuevo_agente', page.locator('.fila', { hasText: 'Nuevo agente' })],
      ['escribir', page.getByLabel('Escribir al agente')],
      ['codigo', page.getByRole('tab', { name: 'Código' })],
    ] as const) {
      const c = (await loc.boundingBox())!
      await page.mouse.move(c.x + c.width / 2, c.y + c.height / 2)
      await dormir(200)
      await page.screenshot({ path: `${salida}/controles_todavia_${nombre}_1920x1080.png` })
    }
  } finally {
    await a.cerrar()
  }
})

test('atajos: toda tecla que la ventana atiende está en «Atajos» de la hoja, con la fila de lo que hace (pieza elegida, resultado abierto, simulación abierta, simulación con sus supuestos abiertos, panel de exportar abierto, hoja abierta)', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(300_000)
  const r = structuredClone({ ...base, mallas: {} }) as Respuestas
  r.mallas = base.mallas
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO })
  await ponerPuenteExportar(page)
  await putMachiningBridge(page)
  await putElectronicsBridge(page)
  const a = await abrirContraMalo(page, { r })
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    // La lista tal como la enseña la hoja (sale de una sola fuente, src/ajustes/atajos.ts).
    await enSeccion(page, 'atajos')
    const lista = new Map((await hojaAjustes(page).locator('[data-hace^="atajo-"]').evaluateAll((es) => es.map((e) => [e.getAttribute('data-hace')!, (e as HTMLElement).innerText] as [string, string]))))
    await cerrarHoja(page)
    // Lo que una tecla puede cambiar en la ventana.
    const huella = () => page.evaluate(() => {
      const v = (window as any).__talosPruebas.visor
      const c = v.camaraActual()
      return {
        hoja: document.querySelector('[role="dialog"][aria-label="Ajustes"]') !== null,
        exportar: document.querySelector('[data-panel-exportar]') !== null,
        simulacion: v.simulacionAbierta()?.id ?? null,
        supuestos: document.querySelector('[data-hace="ver-supuestos"]')?.getAttribute('aria-expanded') === 'true',
        resultado: document.querySelector('[data-recibo-abierto]')?.getAttribute('data-recibo-abierto') ?? null,
        elegido: v.idElegido ?? null,
        notas: document.querySelectorAll('[data-nota]').length,
        camara: [...c.posicion, ...c.objetivo].map((x: number) => Math.round(x * 100) / 100).join(','),
      }
    })
    type Huella = Awaited<ReturnType<typeof huella>>
    // Cada estado desde cero: sin hoja, sin simulación, sin resultado, sin pieza; luego lo suyo.
    const ESTADOS: [string, () => Promise<void>][] = [
      ['nada abierto', async () => undefined],
      ['pieza elegida', async () => {
        const cab = page.locator('.lista-cuerpos__cabecera')
        if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
        await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
      }],
      ['resultado abierto', async () => { await columna(page).locator('button[data-orden="fits"]').first().click() }],
      ['simulación abierta', async () => {
        await simulacionAbierta(page, 'tapa_tensiones')
        await expect(page.locator('[data-hace="ver-supuestos"]')).toHaveAttribute('aria-expanded', 'false')
      }],
      ['simulación con sus supuestos abiertos', async () => {
        await simulacionAbierta(page, 'tapa_tensiones')
        const b = page.locator('[data-hace="ver-supuestos"]')
        if ((await b.getAttribute('aria-expanded')) !== 'true') await b.click()
        await expect(b).toHaveAttribute('aria-expanded', 'true')
      }],
      ['panel de exportar abierto', async () => { await page.locator('[data-hace="abrir-exportar"]').click(); await expect(page.locator('[data-hace="exportar"]')).toBeVisible() }],
      ['hoja abierta', async () => { await page.locator('[data-hace="abrir-ajustes"]').click(); await expect(hojaAjustes(page)).toBeVisible() }],
    ]
    const aCero = async () => {
      for (let i = 0; i < 5; i++) {
        const h = await huella()
        if (!h.hoja && !h.exportar && !h.simulacion && !h.resultado && !h.elegido && !h.notas) return
        await page.keyboard.press('Escape')
        await dormir(100)
      }
      throw new Error(`no se vuelve a cero: ${JSON.stringify(await huella())}`)
    }
    const TECLAS = [
      'Escape', 'Enter', ' ', 'Delete', 'Backspace', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown',
      ...'abcdefghijklmnopqrstuvwxyz0123456789+-.'.split(''),
      'Control+,', 'Control+n', 'Control+o', 'Control+f', 'Control+k', 'Control+e', 'Control+a', 'Control+z',
    ]
    const NOMBRE: Record<string, string> = { Escape: 'Esc', 'Control+,': 'Ctrl ,', 'Control+n': 'Ctrl N' }
    // Qué fila dice cada cambio. Un cambio que no está aquí es un atajo sin fila.
    const FILA = (antes: Huella, despues: Huella): string[] | null => {
      const filas: string[] = []
      if (!antes.hoja && despues.hoja) filas.push('atajo-ajustes')
      if (!antes.notas && despues.notas) filas.push('atajo-nota-nueva')
      if (antes.hoja && !despues.hoja) filas.push('atajo-cerrar-hoja')
      // Al abrir los ajustes o una nota se cierra también, pero eso es de su atajo.
      if (antes.exportar && !despues.exportar && !despues.hoja && !despues.notas) filas.push('atajo-cerrar-exportar')
      if (antes.supuestos && !despues.supuestos && despues.simulacion) filas.push('atajo-cerrar-supuestos')
      if (antes.simulacion && !despues.simulacion) filas.push('atajo-cerrar-simulacion')
      if (antes.resultado && !despues.resultado) filas.push('atajo-cerrar-resultado')
      if (antes.elegido && !despues.elegido) filas.push('atajo-soltar-pieza')
      const otra = (antes.simulacion !== despues.simulacion && despues.simulacion) || (!antes.supuestos && despues.supuestos) || (antes.resultado !== despues.resultado && despues.resultado)
        || (antes.elegido !== despues.elegido && despues.elegido) || (filas.length === 0 && antes.camara !== despues.camara)
      return otra ? null : filas
    }
    const sinFila: string[] = []
    const atendidas: string[] = []
    for (const [estado, poner] of ESTADOS) {
      await aCero()
      await poner()
      let antes = await huella()
      for (const tecla of TECLAS) {
        // Desde ningún control (la tecla va a la ventana, no a un control con sus propias teclas).
        await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur?.())
        await page.keyboard.press(tecla)
        await page.evaluate(() => new Promise<void>((listo) => requestAnimationFrame(() => requestAnimationFrame(() => listo()))))
        const despues = await huella()
        if (JSON.stringify(despues) === JSON.stringify(antes)) continue
        const filas = FILA(antes, despues)
        atendidas.push(`${estado} · ${tecla}`)
        if (filas === null) sinFila.push(`${estado} · ${tecla}: ${JSON.stringify(antes)} → ${JSON.stringify(despues)}`)
        else for (const f of filas) if (lista.get(f) !== (NOMBRE[tecla] ?? tecla)) sinFila.push(`${estado} · ${tecla}: falta la fila «${f}» con «${NOMBRE[tecla] ?? tecla}» (en la lista: ${lista.get(f) ?? 'nada'})`)
        await aCero()
        await poner()
        antes = await huella()
      }
    }
    console.log(`teclas que la ventana atiende: ${atendidas.join(' | ')}`)
    // Lo que se sabe que atiende (la prueba no es vacía).
    for (const t of ['pieza elegida · Escape', 'resultado abierto · Escape', 'simulación abierta · Escape', 'simulación con sus supuestos abiertos · Escape', 'panel de exportar abierto · Escape', 'hoja abierta · Escape', 'nada abierto · Control+,', 'nada abierto · Control+n']) expect(atendidas).toContain(t)
    expect(sinFila).toEqual([])
  } finally {
    await a.cerrar()
  }
})
