// Cambiar la fuerza de una simulación ya hecha sin recalcular (F1): con elasticidad lineal, la fuerza × k da tensiones y
// desplazamientos × k. La «tal cual» sintética trae `presentacion.reescalar_carga = {lineal: true, min: 1, max: 50}`
// (como la copia de la garra de F1); la de la tapa sin presentación, no. Contra el servidor de pega y contra el servicio
// «a voluntad» (malo.ts) para las claves mal formadas.
import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { desplegarSimulaciones, expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'
import { abrirContraMalo, borrarCarpeta, respuestasBase, type Respuestas } from './malo.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
// `cifras` corre aquí, en el proceso de la prueba: con el mismo idioma que la página.
import '../idioma-es.ts'
import { cifras, colorDeEscala } from '../../src/dominio/simulacion.ts'

const hoja = (page: Page) => page.getByRole('dialog', { name: 'Ajustes' })
const elegir = (page: Page, que: string, valor: string) => hoja(page).locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
const raiz = (page: Page, a: string) => page.evaluate((x) => document.documentElement.getAttribute(x), a)

/* eslint-disable @typescript-eslint/no-explicit-any */
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
const visor = <T>(page: Page, f: string, ...args: unknown[]): Promise<T> =>
  page.evaluate(([f, args]) => (window as any).__talosPruebas.visor[f as string](...(args as unknown[])), [f, args] as const)
const abierta = (page: Page) => visor<{ id: string; campo: number; exageracion: number | null; verOriginal: boolean } | null>(page, 'simulacionAbierta')
async function abrirSim(page: Page, id: string): Promise<void> {
  await pulsarSimulacion(page, id)
  await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe(id)
}

const grupo = (page: Page) => page.locator('.visor-sim [data-fuerza]')
const deslizador = (page: Page) => page.locator('[data-hace="fuerza"]')
const casilla = (page: Page) => page.locator('[data-hace="fuerza-escrita"]')
const comoSeSimulo = (page: Page) => page.locator('[data-hace="fuerza-como-se-simulo"]')
const etiquetaCarga = (page: Page) => page.locator('[data-etiqueta-carga]')
const marcaTitulo = (page: Page) => page.locator('[data-marca-reescalado]')
const marcaEscala = (page: Page) => page.locator('[data-escala-reescalada]')
const VERDES = ['rgb(31, 138, 101)']

/** Lo que dicen los letreros que cambian con la fuerza. */
async function letreros(page: Page): Promise<Record<string, string | null>> {
  const t = async (sel: string) => ((await page.locator(sel).count()) ? (await page.locator(sel).first().innerText()).trim() : null)
  return {
    escala: await t('[data-escala-texto]'), nota: await t('.escala-sim__nota'), valor: await t('[data-valor-aqui]'), flecha: await t('[data-etiqueta-carga]'),
    titulo: await t('[data-titulo-en-visor]'), marcaTitulo: await t('[data-marca-reescalado]'), marcaEscala: await t('[data-escala-reescalada]'),
    original: await t('[data-cajon-simulacion] [data-del-calculo-original]'), marcas: await t('.escala-sim__marcas'),
  }
}

/** Lo que el visor ha movido cada vértice dividido por la exageración, frente al desplazamiento de los datos: k. */
const desplazamientoPorExageracion = (page: Page) => page.evaluate(() => {
  const s = (window as any).__talosPruebas.visor.sim
  const p = s.geo.getAttribute('position').array as Float32Array
  const p0 = s.e.armada.posiciones as Float32Array
  const d = s.e.armada.desplazamientos as Float32Array
  let movido = 0
  let dato = 0
  for (let i = 0; i < p.length; i += 3) {
    movido = Math.max(movido, Math.hypot(p[i]! - p0[i]!, p[i + 1]! - p0[i + 1]!, p[i + 2]! - p0[i + 2]!))
    dato = Math.max(dato, Math.hypot(d[i]!, d[i + 1]!, d[i + 2]!))
  }
  return movido / s.exageracion / dato
})

/** Un vértice de la tapa que se ve, en la meseta de la tensión (x de −15 a −10 en la pieza: 1,9 MPa a su alrededor). */
async function verticeEnLaMeseta(page: Page): Promise<{ x: number; y: number; valor: number }> {
  const vs = await visor<{ local: number[]; valor: number; x: number; y: number }[]>(page, 'verticesVisiblesDeSim', 3000)
  const enArista = (p: number[]) => [Math.abs(p[0]!) === 20, Math.abs(p[1]!) === 15, p[2] === 0 || p[2] === 4].filter(Boolean).length > 1
  const v = vs.find((p) => p.local[0]! >= -15 && p.local[0]! <= -10 && p.local[1] === -15 && !enArista(p.local))
  expect(v, 'algún vértice de la meseta a la vista').toBeTruthy()
  return v!
}

test('con la clave, la barra trae «Fuerza» junto a la deformada: deslizador de 1 a 50 N, casilla «10», «N» y «como se simuló» apagado; sin marcas de reescalado', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  await expect(grupo(page)).toBeVisible()
  await expect(grupo(page)).toHaveAttribute('role', 'group')
  await expect(grupo(page)).toHaveAttribute('aria-label', 'Fuerza')
  // Junto a la deformada: el grupo de la deformada es el de antes en la barra, sin otro entre los dos.
  const orden = await page.locator('.visor-sim > [role="group"]').evaluateAll((gs) => gs.map((g) => g.getAttribute('aria-label')))
  expect(orden.indexOf('Fuerza') - orden.indexOf('Deformada')).toBe(1)
  await expect(grupo(page).locator('.etiqueta-herr')).toHaveText('Fuerza')
  await expect(deslizador(page)).toHaveAttribute('min', '1')
  await expect(deslizador(page)).toHaveAttribute('max', '50')
  await expect(deslizador(page)).toHaveValue('10')
  await expect(deslizador(page)).toHaveAttribute('aria-valuetext', '10 N')
  await expect(casilla(page)).toHaveValue('10')
  await expect(casilla(page)).toHaveAttribute('inputmode', 'decimal')
  await expect(casilla(page)).toHaveAccessibleName('Fuerza, en N')
  await expect(grupo(page).locator('[data-fuerza-unidad]')).toHaveText('N')
  await expect(comoSeSimulo(page)).toHaveText('como se simuló')
  await expect(comoSeSimulo(page)).toBeDisabled()
  await expect(comoSeSimulo(page)).toHaveAttribute('title', /Ya está a la fuerza con que se simuló \(10 N\)/)
  // Lo que no cubre: dicho una vez, junto al control (globo al pasar o al entrar con el teclado), y leído con él.
  const globo = grupo(page).locator('[data-fuerza-no-cubre]')
  await expect(globo).toHaveText('Vale mientras el cálculo sea lineal. No cambia la dirección ni el sitio de la fuerza, ni los apoyos: para eso hace falta un cálculo nuevo.')
  await expect(globo).toBeHidden()
  const id = await globo.getAttribute('id')
  for (const c of [deslizador(page), casilla(page)]) expect((await c.getAttribute('aria-describedby'))?.split(' ')).toContain(id)
  await deslizador(page).hover()
  await expect(globo).toBeVisible()
  await page.mouse.move(2, 2)
  await expect(globo).toBeHidden()
  await casilla(page).focus()
  await expect(globo).toBeVisible()
  await casilla(page).blur()
  await expect(globo).toBeHidden()
  // No queda como texto en la pantalla.
  expect(await page.locator('.visor__lienzo').innerText()).not.toContain('Vale mientras')
  // A la fuerza con que se simuló no hay marca de reescalado ni línea de lo original.
  const l = await letreros(page)
  expect([l.marcaTitulo, l.marcaEscala, l.original]).toEqual([null, null, null])
  expect(l.flecha).toBe('10 N')
})

test('a 20 N: el valor bajo el ratón es el doble, la escala dice el máximo real × 2 con el mismo tope, la flecha «20 N», la deformada se mueve el doble con la misma exageración; marcas ámbar a la vista; «como se simuló» deja la imagen como estaba', async ({ page, abrir }) => {
  const ab = await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const j = JSON.parse(readFileSync(join(ab.proyecto, 'simulaciones/tapa_tal_cual/simulacion.json'), 'utf8'))
  const [vm, de] = j.campos as { max: number; min: number; tope_escala?: number }[]
  // Sin aristas (negras, justo en los vértices), sin el contorno gris de la forma sin deformar (pasa por encima al
  // deformarse más) y en «color exacto»: el píxel de un vértice es el color de su valor.
  await page.locator('[data-hace="aristas-de-la-malla"]').click()
  await page.locator('[data-hace="contorno-sin-deformar"]').click()
  await page.locator('[data-hace="color-exacto"]').click()
  await expect.poll(async () => (await visor<any>(page, 'simulacionAbierta')).luces).toBe(false)
  expect((await abierta(page))!.verOriginal).toBe(false)
  const v = await verticeEnLaMeseta(page)
  const caja = (await page.locator('canvas.visor-lienzo').boundingBox())!
  await page.mouse.move(caja.x + v.x, caja.y + v.y)
  await expect(page.locator('[data-valor-aqui]')).toHaveText(`Aquí: ${cifras(v.valor)} MPa (vértice más cercano)`)
  const antes = await letreros(page)
  const huella = await visor<string>(page, 'huellaDeImagen')
  expect(await desplazamientoPorExageracion(page)).toBeCloseTo(1, 4)
  const colorAntes = await visor<number[]>(page, 'colorEn', v.x, v.y)
  const exAntes = (await abierta(page))!.exageracion

  // 20 N escrito en la casilla, con el ratón quieto sobre el vértice.
  await casilla(page).fill('20')
  await casilla(page).press('Enter')
  await expect(deslizador(page)).toHaveValue('20')
  await expect(casilla(page)).toHaveValue('20')
  await expect(etiquetaCarga(page)).toHaveText('20 N')
  await expect(page.locator('[data-valor-aqui]')).toHaveText(`Aquí: ${cifras(v.valor * 2)} MPa (vértice más cercano)`)
  await expect(page.locator('[data-escala-texto]')).toHaveText(`tope ${cifras(vm!.tope_escala!)} · máximo real ${cifras(vm!.max * 2)} MPa`)
  await expect(page.locator('[data-titulo-en-visor]')).toContainText(`(desplazamiento real máx. ${cifras(de!.max * 2)} mm)`)
  expect((await abierta(page))!.exageracion, 'la exageración no cambia').toBe(exAntes)
  expect(await desplazamientoPorExageracion(page), 'la deformada se mueve k veces más').toBeCloseTo(2, 4)
  // La escala de colores no se mueve: el vértice se pinta con el color de su valor × 2 en la escala de siempre.
  const esperado = colorDeEscala(v.valor * 2, Math.fround(vm!.min), vm!.tope_escala!).map((c) => Math.round(c * 255))
  const visto = await visor<number[]>(page, 'colorEn', v.x, v.y)
  expect(Math.max(...[0, 1, 2].map((i) => Math.abs(visto[i]! - esperado[i]!))), `visto ${visto}, esperado ${esperado}, antes ${colorAntes}`).toBeLessThanOrEqual(3)
  expect(visto).not.toEqual(colorAntes)
  expect((await letreros(page)).marcas, 'los números de la escala de colores no se mueven').toBe(antes.marcas)
  // Siempre a la vista, en ámbar (nunca verde): en el título y en la escala; y encima de los números de la columna.
  await expect(marcaTitulo(page)).toBeVisible()
  await expect(marcaTitulo(page)).toHaveText('reescalado desde 10 N · no es un cálculo nuevo')
  await expect(marcaTitulo(page)).toHaveClass(/insignia--mirar/)
  await expect(marcaEscala(page)).toBeVisible()
  await expect(marcaEscala(page)).toHaveText('reescalado de 10 N a 20 N')
  await expect(marcaEscala(page)).toHaveClass(/estado--mirar/)
  for (const m of [marcaTitulo(page), marcaEscala(page)]) {
    const c = await m.evaluate((e) => [getComputedStyle(e).color, getComputedStyle(e).backgroundColor])
    for (const x of c) expect(VERDES).not.toContain(x)
  }
  const original = page.locator('[data-cajon-simulacion] [data-del-calculo-original]')
  await expect(original).toHaveText('Reescalado a 20 N. Lo que sigue es del cálculo original, a 10 N.')
  expect(await original.evaluate((e) => {
    const n = e.closest('[data-cajon-simulacion]')!.querySelector('[data-numero]')
    return !!n && !!(e.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING)
  }), 'la línea va encima de los números').toBe(true)
  // Los números de quien simuló, tal cual.
  await expect(page.locator('[data-cajon-simulacion] [data-numero]').first()).toContainText('9,8 MPa')
  await expect(comoSeSimulo(page)).toBeEnabled()

  // «como se simuló»: todo como estaba, la imagen también.
  await comoSeSimulo(page).click()
  await expect(deslizador(page)).toHaveValue('10')
  await expect(casilla(page)).toHaveValue('10')
  await expect(comoSeSimulo(page)).toBeDisabled()
  // El ratón, otra vez en el vértice (para pulsar se fue al botón).
  await page.mouse.move(caja.x + v.x, caja.y + v.y)
  await expect.poll(() => letreros(page)).toEqual(antes)
  await expect.poll(() => visor<string>(page, 'huellaDeImagen')).toBe(huella)
  expect(await desplazamientoPorExageracion(page)).toBeCloseTo(1, 4)
})

test('el globo de lo que no cubre sale al pasar el ratón o al entrar con el teclado, y no se queda a la vista tras pulsar «como se simuló» con el ratón', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const globo = grupo(page).locator('[data-fuerza-no-cubre]')
  await casilla(page).fill('20')
  await casilla(page).press('Enter')
  await expect(comoSeSimulo(page)).toBeEnabled()
  // Con el ratón: el foco pasa al deslizador (el botón se apaga), pero al irse el ratón el globo se va.
  await comoSeSimulo(page).click()
  await expect(deslizador(page)).toBeFocused()
  await page.mouse.move(2, 2)
  await expect(globo).toBeHidden()
  // Con el teclado, al entrar en el control, sí.
  await page.keyboard.press('Tab')
  await expect(casilla(page)).toBeFocused()
  await expect(globo).toBeVisible()
  await page.keyboard.press('Shift+Tab')
  await expect(deslizador(page)).toBeFocused()
  await expect(globo).toBeVisible()
})

test('la casilla con el teclado: coma decimal, fuera de rango y lo que no es número no se aceptan y se dice; Esc deshace lo escrito sin cerrar la simulación; las flechas mueven el deslizador', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const error = page.locator('[data-fuerza-error]')
  await casilla(page).fill('12,5')
  await casilla(page).press('Enter')
  await expect(etiquetaCarga(page)).toHaveText('12,5 N')
  await expect(casilla(page)).toHaveValue('12,5')
  await expect(deslizador(page)).toHaveAttribute('aria-valuetext', '12,5 N')
  await expect(error).toHaveCount(0)
  await expect(casilla(page)).toHaveAttribute('aria-invalid', 'false')
  for (const [escrito, dice] of [['60', '60 está fuera de rango: de 1 a 50 N.'], ['abc', '«abc» no es un número: escribe uno de 1 a 50 N.'], ['0,5', '0,5 está fuera de rango: de 1 a 50 N.']] as const) {
    await casilla(page).fill(escrito)
    await casilla(page).press('Enter')
    await expect(error).toHaveText(dice)
    await expect(error).toHaveAttribute('role', 'alert')
    await expect(casilla(page)).toHaveAttribute('aria-invalid', 'true')
    expect((await casilla(page).getAttribute('aria-describedby'))?.split(' ')).toContain(await error.getAttribute('id'))
    // No se acepta: la fuerza sigue en 12,5 y lo escrito se queda para corregirlo.
    await expect(etiquetaCarga(page)).toHaveText('12,5 N')
    await expect(casilla(page)).toHaveValue(escrito)
    await expect(casilla(page)).toBeFocused()
  }
  // Esc deshace lo escrito (y el aviso) sin cerrar la simulación; el segundo Esc la cierra, como siempre.
  await casilla(page).press('Escape')
  await expect(casilla(page)).toHaveValue('12,5')
  await expect(error).toHaveCount(0)
  expect((await abierta(page))?.id).toBe('tapa_tal_cual')
  // Escrito a medias y se sale de la casilla: lo bueno se acepta al salir.
  await casilla(page).fill('30')
  await deslizador(page).focus()
  await expect(etiquetaCarga(page)).toHaveText('30 N')
  // Las flechas mueven la fuerza (1/100 del rango, en su paso de 0,1): no se queda pegada.
  await page.keyboard.press('ArrowRight')
  await expect(etiquetaCarga(page)).toHaveText('30,5 N')
  await expect(casilla(page)).toHaveValue('30,5')
  await page.keyboard.press('Home')
  await expect(etiquetaCarga(page)).toHaveText('1 N')
  await page.keyboard.press('End')
  await expect(etiquetaCarga(page)).toHaveText('50 N')
  // «como se simuló» con el teclado; el foco no se pierde (vuelve al deslizador).
  await comoSeSimulo(page).focus()
  await page.keyboard.press('Enter')
  await expect(etiquetaCarga(page)).toHaveText('10 N')
  await expect(deslizador(page)).toBeFocused()
  await page.keyboard.press('Escape')
  await expect.poll(() => abierta(page)).toBeNull()
})

test('la elección dura mientras la simulación está abierta: cerrarla y volverla a abrir, o pasar a otra y volver, la deja «como se simuló»', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  await casilla(page).fill('25')
  await casilla(page).press('Enter')
  await expect(etiquetaCarga(page)).toHaveText('25 N')
  // Otra cosa de la barra no la toca.
  await page.locator('[data-hace="aristas-de-la-malla"]').click()
  await expect(etiquetaCarga(page)).toHaveText('25 N')
  await page.locator('[data-hace="cerrar-simulacion"]').filter({ visible: true }).first().click()
  await expect.poll(() => abierta(page)).toBeNull()
  await abrirSim(page, 'tapa_tal_cual')
  await expect(etiquetaCarga(page)).toHaveText('10 N')
  await expect(casilla(page)).toHaveValue('10')
  await expect(marcaTitulo(page)).toHaveCount(0)
  await casilla(page).fill('25')
  await casilla(page).press('Enter')
  await expect(marcaTitulo(page)).toBeVisible()
  // Otra simulación (sin la clave): sin control y sin marcas; de vuelta, como se simuló.
  await abrirSim(page, 'tapa_tensiones')
  await expect(grupo(page)).toHaveCount(0)
  await expect(marcaTitulo(page)).toHaveCount(0)
  await expect(marcaEscala(page)).toHaveCount(0)
  await abrirSim(page, 'tapa_tal_cual')
  await expect(etiquetaCarga(page)).toHaveText('10 N')
  await expect(marcaTitulo(page)).toHaveCount(0)
})

// ---------------------------------------------------------------- sin la clave, o mal formada (servicio «a voluntad»)

let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

const talCual = (r: Respuestas) => r.simulaciones!.banco.simulaciones.find((s: any) => s.id === 'tapa_tal_cual')
function copia(cambia: (r: Respuestas) => void): Respuestas {
  const r = structuredClone({ ...base, mallas: {}, datos: {} }) as Respuestas
  r.mallas = base.mallas
  r.datos = { ...base.datos }
  cambia(r)
  return r
}

/** Sin la clave, o mal formada: el motivo que se espera en la consola (null: sin la clave, nada). */
const VARIANTES: [string, (r: Respuestas) => void, RegExp | null][] = [
  ['sin la clave', (r) => { delete talCual(r).presentacion.reescalar_carga }, null],
  ['min > max', (r) => { talCual(r).presentacion.reescalar_carga = { lineal: true, min: 60, max: 50 } }, /«min» \(60\) no es menor que «max» \(50\)/],
  ['negativos', (r) => { talCual(r).presentacion.reescalar_carga = { lineal: true, min: -50, max: -1 } }, /«min» tiene que ser mayor que 0/],
  ['lineal: false', (r) => { talCual(r).presentacion.reescalar_carga = { lineal: false, min: 1, max: 50 } }, /«lineal» no es true/],
  ['texto', (r) => { talCual(r).presentacion.reescalar_carga = 'de 1 a 50 N' }, /«reescalar_carga» no es un objeto/],
  ['1e999', (r) => {
    // Tal cual por la red: JSON.parse lo lee como Infinity.
    const t = JSON.stringify(r.simulaciones!.banco)
    expect(t.split('"reescalar_carga":{"lineal":true,"min":1,"max":50}').length).toBe(2)
    r.simulaciones!.banco = t.replace('"reescalar_carga":{"lineal":true,"min":1,"max":50}', '"reescalar_carga":{"lineal":true,"min":1,"max":1e999}')
  }, /«max» no es un número finito/],
  ['falta max', (r) => { talCual(r).presentacion.reescalar_carga = { lineal: true, min: 1 } }, /falta «max»/],
  ['dos cargas', (r) => { const s = talCual(r); s.cargas = [s.cargas[0], { ...s.cargas[0], punto: [10, 0, 0] }] }, /tiene 2 cargas: solo se reescala con una/],
]

for (const [nombre, romper, motivo] of VARIANTES) {
  test(`clave ${nombre}: sin control, sin marcas, sin excepción${motivo ? ' y el motivo en la consola' : ' ni nada en la consola'}; lo demás de la simulación, como siempre`, async ({ page, vigilancia }) => {
    void vigilancia
    const avisos: string[] = []
    page.on('console', (m) => { if (m.text().includes('[talos]')) avisos.push(`${m.type()}: ${m.text()}`) })
    const a = await abrirContraMalo(page, { r: copia(romper) })
    try {
      await trasPrimeraImagen(page)
      await abrirSim(page, 'tapa_tal_cual')
      await expect(page.locator('.visor-sim [data-hace="ver-supuestos"]')).toBeVisible()
      await expect(page.locator('[data-hace^="fuerza"]')).toHaveCount(0)
      await expect(grupo(page)).toHaveCount(0)
      await expect(marcaTitulo(page)).toHaveCount(0)
      await expect(marcaEscala(page)).toHaveCount(0)
      await expect(page.locator('[data-del-calculo-original]')).toHaveCount(0)
      await expect(etiquetaCarga(page).first()).toHaveText('10 N')
      const sobreFuerza = () => avisos.filter((x) => x.includes('does not allow changing the force'))
      if (motivo) {
        await expect.poll(sobreFuerza).toHaveLength(1)
        expect(sobreFuerza()[0]).toMatch(/^warning: \[talos\] the simulation “tapa_tal_cual” does not allow changing the force: /)
        expect(sobreFuerza()[0]).toMatch(motivo)
      } else {
        await page.waitForTimeout(500)
        expect(sobreFuerza()).toEqual([])
      }
    } finally {
      await a.cerrar()
    }
  })
}

test('clave con una carga que no es una fuerza: la puerta de la lista ya aparta la simulación entera (se dice en la columna); sin control y sin excepción', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => { talCual(r).cargas[0].tipo = 'presion' }) })
  try {
    await trasPrimeraImagen(page)
    await desplegarSimulaciones(page)
    await columna(page).locator('[data-hace="ver-no-leidas"]').click()
    await expect(columna(page).locator('[data-simulacion-rara="cargas[0].tipo"]')).toContainText('«tapa_tal_cual»')
    await expect(columna(page).locator('button[data-simulacion="tapa_tal_cual"]')).toHaveCount(0)
    await expect(page.locator('[data-hace^="fuerza"]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

// ---------------------------------------------------------------- aspecto

test('el control de la fuerza se ve como sus vecinos de la barra en los cuatro estilos, en claro y en oscuro (las mismas reglas, no copias), y lo ámbar del reescalado se lee a 4,5', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  // Con la fuerza cambiada: «como se simuló» encendido, como su vecino «vista de la simulación».
  await casilla(page).fill('20')
  await casilla(page).press('Enter')
  await expect(comoSeSimulo(page)).toBeEnabled()
  const PROPIEDADES = ['color', 'background-color', 'font-family', 'font-size', 'font-weight', 'line-height', 'padding-top', 'padding-right',
    'padding-bottom', 'padding-left', 'border-top-width', 'border-top-style', 'border-top-color', 'border-radius', 'height', 'width', 'box-shadow', 'opacity', 'cursor']
  const aspecto = (sel: string, ps = PROPIEDADES) => page.locator(sel).first().evaluate((e, ps) => {
    const c = getComputedStyle(e)
    return Object.fromEntries(ps.map((p) => [p, c.getPropertyValue(p)]))
  }, ps)
  const clases = (sel: string) => page.locator(sel).first().evaluate((e) => [...e.classList])
  const PARES: [string, string, string[]?][] = [
    // Más corto (para caber a 1100 × 640 en la fila de su separador): todo igual menos el ancho.
    ['[data-hace="fuerza"]', '[data-hace="exageracion"]', PROPIEDADES.filter((p) => p !== 'width')],
    ['[data-hace="fuerza-como-se-simulo"]', '[data-hace="vista-de-la-simulacion"]', PROPIEDADES.filter((p) => p !== 'width')],
    ['[data-fuerza] .etiqueta-herr', '.visor-sim [aria-label="Campo"] .etiqueta-herr', PROPIEDADES.filter((p) => p !== 'width')],
    ['[data-fuerza-unidad]', '[data-exageracion]', PROPIEDADES.filter((p) => p !== 'width')],
  ]
  for (const [mio, vecino] of PARES) expect(await clases(mio), mio).toEqual(expect.arrayContaining(await clases(vecino)))
  // La casilla: del alto, el fondo y el marco del segmentado de al lado.
  const CASILLA = ['background-color', 'box-shadow', 'border-radius', 'height']
  /** La letra de cada cosa ámbar contra el primer fondo opaco bajo ella (como la de «la pieza ha cambiado»). */
  const AMBAR = ['[data-marca-reescalado]', '[data-escala-reescalada]', '[data-cajon-simulacion] [data-del-calculo-original]', '.banda-sim [data-del-calculo-original]', '[data-fuerza-error]']
  const contraste = () => page.evaluate((sels) => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const pinta = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data] }
    const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
    const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
    const fondoDe = (e: Element) => {
      for (let p: Element | null = e; p; p = p.parentElement) { const c = pinta(getComputedStyle(p).backgroundColor); if (c[3] === 255) return c }
      return pinta(getComputedStyle(document.documentElement).getPropertyValue('--fondo').trim())
    }
    return Object.fromEntries(sels.map((s) => { const e = document.querySelector(s); return [s, e ? ratio(pinta(getComputedStyle(e).color), fondoDe(e)) : 'no está'] }))
  }, AMBAR)
  const flojos: string[] = []
  const recorrer = async (mirar: (caso: string) => Promise<void>) => {
    await page.locator('[data-hace="abrir-ajustes"]').click()
    await expect(hoja(page)).toBeVisible()
    await page.mouse.move(2, 2)
    for (const tema of ['claro', 'oscuro'] as const) {
      await elegir(page, 'elegir-tema', tema)
      await expect.poll(() => raiz(page, 'data-tema')).toBe(tema)
      for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
        await elegir(page, 'elegir-estilo', estilo)
        await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
        await page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a instanceof CSSTransition).map((a) => a.finished.catch(() => undefined))))
        await mirar(`${tema} · ${estilo}`)
      }
    }
    await page.keyboard.press('Escape')
    await expect(hoja(page)).toHaveCount(0)
  }
  await recorrer(async (caso) => {
    for (const [mio, vecino, ps] of PARES) expect(await aspecto(mio, ps), `${caso} · ${mio}`).toEqual(await aspecto(vecino, ps))
    expect(await aspecto('[data-hace="fuerza-escrita"]', CASILLA), `${caso} · casilla`).toEqual(await aspecto('.visor-sim [aria-label="Deformada"] .segmentado', CASILLA))
    // Y la letra de la casilla, la de las opciones del segmentado.
    expect(await aspecto('[data-hace="fuerza-escrita"]', ['font-size', 'font-family']), `${caso} · letra de la casilla`)
      .toEqual(await aspecto('.visor-sim [data-hace="deformada"]', ['font-size', 'font-family']))
  })
  // Lo ámbar, todo a la vista (los supuestos abiertos, con su línea de lo original, y un aviso de la casilla), se lee
  // a 4,5 sobre su fondo.
  await page.locator('[data-hace="ver-supuestos"]').click()
  await casilla(page).fill('abc')
  await casilla(page).press('Enter')
  await expect(page.locator('[data-fuerza-error]')).toBeVisible()
  const colorDe = (s: string) => page.locator(s).first().evaluate((e) => getComputedStyle(e).color)
  await recorrer(async (caso) => {
    for (const [s, c] of Object.entries(await contraste())) if (typeof c !== 'number' || c < 4.5) flojos.push(`${caso} · ${s}: ${c}`)
    // Y en el ámbar de la marca de la escala (no en el gris de su vecino).
    const ambar = await colorDe('[data-escala-reescalada]')
    for (const s of AMBAR.slice(2)) if ((await colorDe(s)) !== ambar) flojos.push(`${caso} · ${s}: ${await colorDe(s)}, no el ámbar ${ambar}`)
  })
  expect(flojos).toEqual([])
})
