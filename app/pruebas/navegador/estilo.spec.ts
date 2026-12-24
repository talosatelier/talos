// El estilo de la ventana (Ajustes → Apariencia) en Chromium contra el servidor de pega: el marco se tiñe con el
// ambiente y la intensidad, pero el visor y la columna de pruebas son papel neutro siempre; elegir un estilo con marco
// pone la intensidad a 100; con «hoy» lo del marco está apagado y dice por qué; qué queda a intensidad 0.
// Guardar entre arranques y la página servida con su estilo (sin parpadeo) van con la app en pruebas/electron/estilo.spec.ts.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { llamadas, ponerPuenteFalso } from './puente-ajustes.ts'
import { cambiarSimula } from '../proyecto-sintetico.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
// Las dos pruebas de textos que no caben corren también con la ventana en inglés (el navegador en inglés: así arranca
// la primera vez): el inglés tiene otras longitudes.
const IDIOMAS = [
  { idioma: 'es', locale: 'es-ES', ajustes: 'Ajustes', apagados: ['Dictar', 'Enviar', 'Dictar una nota'] },
  { idioma: 'en', locale: 'en-US', ajustes: 'Settings', apagados: ['Dictate', 'Send', 'Dictate a note'] },
] as const
let nombreHoja: string = IDIOMAS[0].ajustes
const hoja = (page: Page) => page.getByRole('dialog', { name: nombreHoja })
test.beforeEach(() => { nombreHoja = IDIOMAS[0].ajustes })
const raiz = (page: Page, a: string) => page.evaluate((x) => document.documentElement.getAttribute(x), a)
const elegir = (page: Page, que: string, valor: string) => hoja(page).locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
const fondoVisor = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.colorEn(3, 3) as [number, number, number])
const LENTO = { timeout: 90_000 }
/**
 * Lo que pinta cada zona, en «r,g,b» (los color-mix se leen como oklab: se pasan por un lienzo): el fondo que lee el
 * visor, el papel del visor y de la columna, el marco y el fondo del tema (--fondo).
 */
const pintado = (page: Page) => page.evaluate(() => {
  const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = '#000'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)].join(',') }
  const fondo = (s: string) => rgb(getComputedStyle(document.querySelector(s)!).backgroundColor)
  const raiz = getComputedStyle(document.documentElement)
  return {
    visorFondo: rgb(raiz.getPropertyValue('--visor-fondo').trim()),
    centro: fondo('.centro'),
    columna: fondo('.panel--derecha'),
    marco: fondo('.ventana'),
    fondo: rgb(raiz.getPropertyValue('--fondo').trim()),
  }
})
const cerca = (a: string, b: string) => a.split(',').every((x, i) => Math.abs(Number(x) - Number(b.split(',')[i])) <= 1)

async function abrirHoja(page: Page): Promise<void> {
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await expect(hoja(page)).toBeVisible()
}

test('el ambiente no tiñe el visor ni la columna de pruebas: papel neutro en los cuatro estilos, cuatro ambientes, claro y oscuro', async ({ page, abrir }) => {
  test.setTimeout(300_000)
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  for (const tema of ['claro', 'oscuro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    await elegir(page, 'elegir-estilo', 'hoy')
    const hoy = await pintado(page)
    for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      for (const ambiente of ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const) {
        await elegir(page, 'elegir-ambiente', ambiente)
        const p = await pintado(page)
        const caso = `${tema} · ${estilo} · ${ambiente}`
        // El fondo que lee el visor, el de hoy; el papel del visor y de la columna, el fondo del tema.
        expect({ visorFondo: p.visorFondo, centro: p.centro, columna: p.columna }, caso).toEqual({ visorFondo: hoy.visorFondo, centro: hoy.fondo, columna: hoy.fondo })
        // Y el marco sí lleva color (la prueba no es vacía).
        expect(p.marco, caso).not.toBe(hoy.fondo)
      }
    }
  }
  // El fondo del visor de verdad (lo que dibuja three.js), con el ambiente más frío en claro y el más cálido en oscuro.
  await elegir(page, 'elegir-tema', 'claro')
  await elegir(page, 'elegir-estilo', 'marco')
  await elegir(page, 'elegir-ambiente', 'glaciar')
  await expect.poll(async () => (await fondoVisor(page)).every((c) => c > 245), LENTO).toBe(true)
  const claro = await fondoVisor(page)
  expect(Math.max(...claro) - Math.min(...claro), String(claro)).toBeLessThanOrEqual(2)
  await elegir(page, 'elegir-tema', 'oscuro')
  await elegir(page, 'elegir-estilo', 'mesa')
  await elegir(page, 'elegir-ambiente', 'orquidea')
  await expect.poll(async () => (await fondoVisor(page)).every((c) => c < 20), LENTO).toBe(true)
  const oscuro = await fondoVisor(page)
  expect(Math.max(...oscuro) - Math.min(...oscuro), String(oscuro)).toBeLessThanOrEqual(2)
})

for (const { idioma, locale, ajustes } of IDIOMAS) test.describe(`en ${idioma}`, () => {
  test.use({ locale })
  test('el estilo de la ventana no cambia la forma de lo que ya había: las herramientas del visor (vistas, corte, despiece) caben en una línea, de serie y en los cuatro estilos', async ({ page, abrir }) => {
  nombreHoja = ajustes
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  expect(await page.evaluate(() => document.documentElement.lang)).toBe(idioma)
  // Cada grupo de herramientas del pie del visor: su fila (por su centro: los grupos no miden lo mismo de alto); los
  // deslizadores del corte y del despiece, su ancho.
  const pie = () => page.evaluate(() => {
    const grupos = [...document.querySelectorAll('.visor__pie .grupo-herr')].map((g) => { const r = g.getBoundingClientRect(); return Math.round(r.top + r.height / 2) })
    const deslizadores = [...document.querySelectorAll('.visor__pie input[type="range"]')].map((d) => Math.round(d.getBoundingClientRect().width))
    return { filas: new Set(grupos).size, grupos: grupos.length, deslizadores }
  })
  const deSerie = await pie()
  expect(deSerie.grupos, 'el pie tiene sus tres grupos').toBe(3)
  expect(deSerie.filas, `de serie: ${JSON.stringify(deSerie)}`).toBe(1)
  await abrirHoja(page)
  for (const estilo of ['marco', 'piezas', 'mesa', 'hoy'] as const) {
    await elegir(page, 'elegir-estilo', estilo)
    await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
    expect(await pie(), estilo).toEqual(deSerie)
  }
  })
})

test('elegir un estilo con marco pone la intensidad a 100; el deslizador se ve al moverlo y se guarda al soltarlo; con «hoy» lo del marco está apagado y dice por qué', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  // De serie: «hoy», sin marco; ambiente, intensidad y degradado apagados, con su porqué a la vista.
  expect([await raiz(page, 'data-estilo'), await raiz(page, 'data-con-marco')]).toEqual(['hoy', 'no'])
  for (const sel of ['[data-hace="elegir-ambiente"]', '[data-hace="elegir-intensidad"]', '[data-hace="elegir-degradado"]']) {
    const c = hoja(page).locator(sel).first()
    await expect(c).toBeDisabled()
    const por = await c.getAttribute('aria-describedby')
    await expect(hoja(page).locator(`#${por}`)).toContainText('Con el estilo «Hoy» no hay marco')
  }
  await elegir(page, 'elegir-estilo', 'marco')
  expect([await raiz(page, 'data-estilo'), await raiz(page, 'data-con-marco'), await raiz(page, 'data-intensidad')]).toEqual(['marco', 'si', '100'])
  expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { estilo: 'marco', intensidad: 100 }])
  // Mientras se mueve se ve y no se guarda; al soltar, se guarda una vez.
  const deslizador = hoja(page).locator('[data-hace="elegir-intensidad"]')
  const antes = (await llamadas(page)).length
  await deslizador.evaluate((e) => {
    const i = e as HTMLInputElement
    const poner = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
    for (const v of ['80', '60', '35']) {
      poner.call(i, v)
      i.dispatchEvent(new Event('input', { bubbles: true }))
    }
  })
  expect(await raiz(page, 'data-intensidad')).toBe('35')
  expect((await llamadas(page)).length).toBe(antes)
  await deslizador.dispatchEvent('change')
  await expect.poll(async () => (await llamadas(page)).slice(antes)).toEqual([['guardarAjustes', { intensidad: 35 }]])
  await expect(hoja(page).locator('[data-bloque="marco"] .insignia')).toHaveText('35 · degradado')
  // Otro estilo con marco: vuelve a 100.
  await elegir(page, 'elegir-estilo', 'mesa')
  expect(await raiz(page, 'data-intensidad')).toBe('100')
  expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { estilo: 'mesa', intensidad: 100 }])
  // «Hoy» no toca la intensidad.
  await deslizador.fill('20')
  await elegir(page, 'elegir-estilo', 'hoy')
  expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { estilo: 'hoy' }])
  expect(await raiz(page, 'data-intensidad')).toBe('20')
})

test('qué queda a intensidad 0: marco y piezas, el fondo de la ventana de hoy; mesa, grafito en claro; el papel, igual', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  for (const [tema, fondo, mesa] of [['claro', '255,255,255', '46,46,46'], ['oscuro', '6,6,7', '6,6,7']] as const) {
    await elegir(page, 'elegir-tema', tema)
    for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      await hoja(page).locator('[data-hace="elegir-intensidad"]').fill('0')
      const p = await pintado(page)
      expect(cerca(p.marco, estilo === 'mesa' ? mesa : fondo), `${tema} · ${estilo}: marco ${p.marco}`).toBe(true)
      expect(p.columna, `${tema} · ${estilo}`).toBe(fondo)
      // La cuadrícula de la mesa se apaga a 0.
      if (estilo === 'mesa') expect(await page.evaluate(() => getComputedStyle(document.querySelector('.ventana')!, '::after').opacity)).toBe('0')
    }
  }
})

test('el rótulo «Simulaciones» lleva la ficha de color de su vecino «De cada pieza» (con marco, la ficha; en piezas y mesa, el icono teñido; mismo tamaño, sitio, colores e icono) en los tres estilos con marco, claro y oscuro; con «Hoy», igual que su vecino y sin ficha', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'indigo', letra: 'normal' }, aviso: null } })
  await abrir(page)
  await trasPrimeraImagen(page)
  const columna = page.getByRole('complementary', { name: 'Pruebas y notas' })
  await expect(columna.locator('[data-apartado="simulaciones"] .rotulo')).toContainText('Simulaciones')
  await expect(columna.locator('.seccion[data-sec="piezas"]:not([data-apartado]) .rotulo')).toContainText('De cada pieza')
  // Lo que se ve de un rótulo: su ficha y su icono (null si no se ven), con su caja respecto al rótulo, sus colores y su
  // dibujo; la letra del rótulo y su cuenta.
  const rotulos = () => page.evaluate(() => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data].join(',') }
    const ver = (s: string) => {
      const r = document.querySelector(s)!
      const cr = r.getBoundingClientRect()
      const caja = (e: Element | null) => {
        if (!e || getComputedStyle(e).display === 'none') return null
        const ce = e.getBoundingClientRect()
        const c = getComputedStyle(e)
        return {
          ancho: ce.width, alto: ce.height, desdeIzquierda: Math.round((ce.left - cr.left) * 100) / 100,
          centroVertical: Math.round((ce.top + ce.height / 2 - (cr.top + cr.height / 2)) * 100) / 100,
          radio: c.borderRadius, fondo: rgb(c.backgroundColor), color: rgb(c.color), sombra: c.boxShadow,
          dibujo: (e.tagName === 'svg' ? e : e.querySelector('svg'))?.innerHTML ?? null,
        }
      }
      const cuenta = r.querySelector('.rotulo__cuenta')!
      return {
        ficha: caja(r.querySelector('.ficha')), icono: caja(r.querySelector('.rotulo__icono')), letra: rgb(getComputedStyle(r).color),
        cuenta: { fondo: rgb(getComputedStyle(cuenta).backgroundColor), color: rgb(getComputedStyle(cuenta).color) },
      }
    }
    return { sim: ver('[data-apartado="simulaciones"] .rotulo'), vecino: ver('.panel--derecha .seccion[data-sec="piezas"]:not([data-apartado]) .rotulo') }
  })
  await abrirHoja(page)
  const vistos: Record<string, unknown> = {}
  for (const tema of ['claro', 'oscuro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    await expect.poll(() => raiz(page, 'data-tema')).toBe(tema)
    for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
      const r = await rotulos()
      vistos[`${tema} · ${estilo}`] = r
      const caso = `${tema} · ${estilo}`
      // La prueba no es vacía: el vecino lleva su color de sección donde lo pone cada estilo.
      if (estilo === 'hoy') expect(r.vecino.ficha, `${caso}: sin ficha`).toBeNull()
      if (estilo === 'marco') expect(r.vecino.ficha?.fondo ?? '0,0,0,0', `${caso}: la ficha del vecino tiene fondo`).not.toBe('0,0,0,0')
      if (estilo === 'piezas' || estilo === 'mesa') expect(r.vecino.icono, `${caso}: el vecino tiene icono`).not.toBeNull()
      // Para la hoja «antes | después» (fuera del repo): las dos cabeceras, con la hoja de ajustes cerrada.
      if (process.env.TALOS_SCREENSHOTS) {
        await page.keyboard.press('Escape')
        await expect(hoja(page)).toHaveCount(0)
        await page.mouse.move(2, 2)
        await columna.locator('.seccion[data-sec="piezas"]:not([data-apartado]) > .seccion__cabecera').screenshot({ path: `${process.env.TALOS_SCREENSHOTS}/ficha-${tema}-${estilo}-vecino.png` })
        await columna.locator('[data-apartado="simulaciones"] > .seccion__cabecera').screenshot({ path: `${process.env.TALOS_SCREENSHOTS}/ficha-${tema}-${estilo}-sim.png` })
        await abrirHoja(page)
      }
      expect.soft(r.sim, `${caso}: el rótulo «Simulaciones» se ve como su vecino`).toEqual(r.vecino)
    }
  }
  console.log(`rótulos de la columna: ${JSON.stringify(vistos)}`)
})

test('la letra de los avisos llega a 4,5: con marco, en claro, ámbar y rojo sobre el marco (barra de abajo) y sobre el papel (hoja, lista de piezas), en los cuatro ambientes a 100 y a 50; de serie («Hoy»), ámbar, rojo y verde sobre su fondo (barra, hoja, lista de piezas, resultado), en claro y en oscuro', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  // Un fichero de ajustes que no se entendía (aviso en ámbar en la barra y en la hoja) y guardar que falla (error en rojo
  // en la hoja; el aviso no se quita porque nada se guarda). El sintético trae una pieza sin dibujar (ámbar en la lista).
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'indigo', letra: 'normal' }, aviso: 'El fichero de ajustes no se entiende: se usan los de fábrica.' }, guardarFalla: 'No se pudieron guardar los ajustes.' })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  const medir = (conMarco = true) => page.evaluate((conMarco) => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = '#000'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)] }
    const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
    const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
    const raiz = getComputedStyle(document.documentElement)
    const color = (s: string) => rgb(getComputedStyle(document.querySelector(s)!).color)
    // El marco tras la barra de abajo: sus tres paradas (el degradado pasa por todas); el papel de la hoja: su fondo.
    const marco = ['--marco-1', '--marco-2', '--marco-3'].map((k) => rgb(raiz.getPropertyValue(k).trim()))
    // El fondo de verdad bajo un elemento: el primero opaco subiendo por sus contenedores.
    const fondoDe = (s: string) => {
      for (let e: Element | null = document.querySelector(s); e; e = e.parentElement) {
        const c = getComputedStyle(e).backgroundColor
        lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1)
        if (lienzo.getImageData(0, 0, 1, 1).data[3] === 255) return rgb(c)
      }
      return rgb(raiz.getPropertyValue('--fondo').trim())
    }
    // Sin marco, la barra de abajo va sobre su propio fondo.
    const barra = '[data-ajustes-aviso-barra]'
    return {
      barra: conMarco ? Math.min(...marco.map((m) => ratio(color(barra), m))) : ratio(color(barra), fondoDe(barra)),
      hojaAviso: ratio(color('[data-ajustes-aviso]'), fondoDe('[data-ajustes-aviso]')),
      hojaError: ratio(color('[data-ajustes-error]'), fondoDe('[data-ajustes-error]')),
      lista: ratio(color('[data-sin-dibujar-cuenta]'), fondoDe('[data-sin-dibujar-cuenta]')),
    }
  }, conMarco)
  // La letra de estado de la tabla de entradas del resultado abierto: «igual» en verde, «ha cambiado» en ámbar.
  const medirEntrada = (alDia: boolean) => page.evaluate((alDia) => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = '#000'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)] }
    const opaco = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return lienzo.getImageData(0, 0, 1, 1).data[3] === 255 }
    const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
    const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
    const celda = document.querySelector(`[data-recibo-abierto] tr[data-entrada-al-dia="${alDia}"] td.${alDia ? 'estado--bien' : 'estado--mirar'}`)!
    let fondo = getComputedStyle(document.documentElement).getPropertyValue('--fondo').trim()
    for (let e: Element | null = celda; e; e = e.parentElement) if (opaco(getComputedStyle(e).backgroundColor)) { fondo = getComputedStyle(e).backgroundColor; break }
    return ratio(rgb(getComputedStyle(celda).color), rgb(fondo))
  }, alDia)
  const flojos: string[] = []
  for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
    await elegir(page, 'elegir-estilo', estilo)
    await expect(hoja(page).locator('[data-ajustes-error]')).toBeVisible()
    for (const ambiente of ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const) {
      await elegir(page, 'elegir-ambiente', ambiente)
      for (const intensidad of ['100', '50']) {
        await hoja(page).locator('[data-hace="elegir-intensidad"]').fill(intensidad)
        const r = await medir()
        for (const [donde, c] of Object.entries(r)) if (c < 4.5) flojos.push(`${estilo} · ${ambiente} · ${intensidad} · ${donde}: ${c}`)
      }
    }
  }
  // De serie: sin marco, en claro y en oscuro; después, el resultado abierto (con la hoja cerrada), en claro.
  const deSerie: Record<string, number> = {}
  await elegir(page, 'elegir-estilo', 'hoy')
  await expect.poll(() => raiz(page, 'data-con-marco')).toBe('no')
  for (const tema of ['claro', 'oscuro', 'claro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    await expect.poll(() => raiz(page, 'data-tema')).toBe(tema)
    for (const [donde, c] of Object.entries(await medir(false))) deSerie[`${tema} · ${donde}`] = c
  }
  // Solo la letra: el icono ámbar de la columna sigue con el de siempre.
  expect(await page.evaluate(() => getComputedStyle(document.querySelector('.panel--derecha .fila__guia.estado--mirar')!).color)).toBe('rgb(176, 113, 18)')
  await page.keyboard.press('Escape')
  await expect(hoja(page)).toHaveCount(0)
  const columna = page.getByRole('complementary', { name: 'Pruebas y notas' })
  for (const [orden, pieza, alDia] of [['fits', '', true], ['prints', 'base', false]] as const) {
    await columna.locator(`button[data-orden="${orden}"][data-pieza="${pieza}"]`).first().click()
    await expect(columna.locator(`[data-recibo-abierto] tr[data-entrada-al-dia="${alDia}"]`).first()).toBeVisible()
    deSerie[`claro · resultado ${alDia ? '«igual»' : '«ha cambiado»'}`] = await medirEntrada(alDia)
    await columna.locator('[data-volver]').click()
  }
  console.log(`letra de estado de serie: ${JSON.stringify(deSerie)}`)
  for (const [donde, c] of Object.entries(deSerie)) if (c < 4.5) flojos.push(`hoy · ${donde}: ${c}`)
  expect(flojos).toEqual([])
})

test('con marco, la sección elegida del menú de la hoja se lee sobre su pastilla: letra a 4,5 e icono a 3, en los tres estilos y cuatro ambientes, claro y oscuro, a 100, 50 y 0', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'indigo', letra: 'normal' }, aviso: null } })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  // Lo que se ve de verdad: la pastilla (translúcida) encima del marco del menú, en cada una de sus tres paradas; el
  // icono, encima además de su ficha (también translúcida en algunos estilos).
  const medir = () => page.evaluate(() => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const encima = (capas: string[]) => {
      lienzo.clearRect(0, 0, 1, 1)
      for (const c of capas) { lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1) }
      return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)]
    }
    const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
    const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
    const raiz = getComputedStyle(document.documentElement)
    const fila = document.querySelector('.hoja-menu__fila.es-elegida')!
    const icono = fila.querySelector('.icono')!
    const pastilla = getComputedStyle(fila).backgroundColor
    const ficha = getComputedStyle(icono).backgroundColor
    const marco = ['--marco-1', '--marco-2', '--marco-3'].map((k) => raiz.getPropertyValue(k).trim())
    return {
      letra: Math.min(...marco.map((m) => ratio(encima([getComputedStyle(fila).color]), encima([m, pastilla])))),
      icono: Math.min(...marco.map((m) => ratio(encima([getComputedStyle(icono).color]), encima([m, pastilla, ficha])))),
    }
  })
  const flojos: string[] = []
  for (const tema of ['claro', 'oscuro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      for (const ambiente of ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const) {
        await elegir(page, 'elegir-ambiente', ambiente)
        for (const intensidad of ['100', '50', '0']) {
          await hoja(page).locator('[data-hace="elegir-intensidad"]').fill(intensidad)
          await expect.poll(() => raiz(page, 'data-intensidad')).toBe(intensidad)
          const r = await medir()
          if (r.letra < 4.5) flojos.push(`${tema} · ${estilo} · ${ambiente} · ${intensidad} · letra: ${r.letra}`)
          if (r.icono < 3) flojos.push(`${tema} · ${estilo} · ${ambiente} · ${intensidad} · icono: ${r.icono}`)
        }
      }
    }
  }
  expect(flojos).toEqual([])
})

test('el estilo no pinta la tabla de entradas de un resultado: «igual» y «ha cambiado» salen con el color de «Hoy» en los tres estilos con marco, claro y oscuro, en un resultado que pasa, uno a mirar, uno caducado y uno rechazado; el icono del que pasa sigue en verde', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  await ponerPuenteFalso(page, { ajustes: null })
  const a = await abrir(page)
  await trasPrimeraImagen(page)
  const columna = page.getByRole('complementary', { name: 'Pruebas y notas' })
  // «Se sostiene» del conjunto pasa a «rechazada» (sus entradas siguen al día: salen «igual»).
  cambiarSimula(a.proyecto, a.estado, 'rejected', 'Rechazada: le faltan entradas.')
  await expect(columna.locator('button[data-orden="simulate"][data-pieza=""]').first()).toContainText('rechazada')
  // Cada celda de la columna «Hoy» de la tabla de entradas, con su palabra; y el icono de la cabecera del resultado.
  const celdas = () => page.evaluate(() => ({
    hoy: [...document.querySelectorAll('[data-recibo-abierto] .tabla tbody tr td:last-child')].map((td) => `${td.textContent} ${getComputedStyle(td).color}`),
    icono: getComputedStyle(document.querySelector('[data-recibo-abierto] .fila__guia')!).color,
  }))
  const casos: [string, string, string][] = [['measure', 'tapa', 'passes'], ['fits', '', 'to_review'], ['prints', 'base', 'passes'], ['simulate', '', 'rejected']]
  const distintos: string[] = []
  for (const [orden, pieza, veredicto] of casos) {
    await columna.locator(`button[data-orden="${orden}"][data-pieza="${pieza}"]`).first().click()
    await expect(columna.locator(`[data-recibo-abierto] .insignia[data-veredicto="${veredicto}"]`)).toBeVisible()
    await abrirHoja(page)
    for (const tema of ['claro', 'oscuro'] as const) {
      await elegir(page, 'elegir-tema', tema)
      await elegir(page, 'elegir-estilo', 'hoy')
      await expect.poll(() => raiz(page, 'data-con-marco')).toBe('no')
      const hoy = await celdas()
      expect(hoy.hoy.length, `${orden} ${pieza}: la tabla tiene filas`).toBeGreaterThan(0)
      for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
        await elegir(page, 'elegir-estilo', estilo)
        await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
        const c = await celdas()
        if (JSON.stringify(c.hoy) !== JSON.stringify(hoy.hoy)) distintos.push(`${orden} ${pieza} · ${tema} · ${estilo}: ${JSON.stringify(c.hoy)} (con «Hoy» ${JSON.stringify(hoy.hoy)})`)
        // El que pasa: su icono sigue en el verde de «bien» del tema, como con «Hoy».
        if (orden === 'measure') expect([hoy.icono, c.icono], `${tema} · ${estilo}: icono de «bien»`).toEqual(Array(2).fill(tema === 'claro' ? 'rgb(31, 138, 101)' : 'rgb(76, 199, 154)'))
      }
    }
    await page.keyboard.press('Escape')
    await expect(hoja(page)).toHaveCount(0)
    await columna.locator('[data-volver]').click()
  }
  expect(distintos).toEqual([])
})

for (const { idioma, locale, ajustes, apagados } of IDIOMAS) test.describe(`en ${idioma}`, () => {
  test.use({ locale })
  test('lo que dicen al pasar los controles apagados del visor y de la columna (escribir, fotos, «Dictar», «Enviar», «Código», notas) se ve entero, y «Coming soon» sin pasar, en los cuatro estilos, claro y oscuro, a 1100 × 640 y a 1600 × 960', async ({ page, abrir }) => {
  test.setTimeout(300_000)
  nombreHoja = ajustes
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  expect(await page.evaluate(() => document.documentElement.lang)).toBe(idioma)
  // Lo que se ve del globo: su caja recortada por la ventana y por cada contenedor que recorta lo que se sale.
  const verGlobo = (i: number) => page.evaluate((i) => {
    const t = [...document.querySelectorAll('.ventana :is(.centro, .panel--derecha) .todavia')][i]!
    const globo = t.querySelector(':scope > .todavia__globo')!
    const seVe = (e: Element) => {
      const b = e.getBoundingClientRect()
      const v = { l: 0, t: 0, r: innerWidth, b: innerHeight }
      for (let q = e.parentElement; q; q = q.parentElement) {
        const s = getComputedStyle(q)
        if (s.overflowX === 'visible' && s.overflowY === 'visible') continue
        const c = q.getBoundingClientRect()
        v.l = Math.max(v.l, c.left); v.t = Math.max(v.t, c.top); v.r = Math.min(v.r, c.right); v.b = Math.min(v.b, c.bottom)
      }
      const ancho = Math.max(0, Math.min(b.right, v.r) - Math.max(b.left, v.l))
      const alto = Math.max(0, Math.min(b.bottom, v.b) - Math.max(b.top, v.t))
      return Math.round(((ancho * alto) / (b.width * b.height)) * 100) / 100
    }
    const luego = t.querySelector(':scope > .luego')
    const control = t.querySelector('[aria-describedby]')!
    return {
      quien: control.getAttribute('aria-label') ?? (control as HTMLElement).innerText,
      visible: getComputedStyle(globo).visibility,
      fraccion: seVe(globo),
      luego: luego ? seVe(luego) : null,
    }
  }, i)
  const cortados: string[] = []
  for (const [ancho, alto] of [[1100, 640], [1600, 960]] as const) {
    await page.setViewportSize({ width: ancho, height: alto })
    for (const tema of ['claro', 'oscuro'] as const) {
      for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
        await abrirHoja(page)
        await elegir(page, 'elegir-tema', tema)
        await elegir(page, 'elegir-estilo', estilo)
        await page.keyboard.press('Escape')
        await expect(hoja(page)).toHaveCount(0)
        const envoltorios = page.locator('.ventana :is(.centro, .panel--derecha) .todavia')
        const n = await envoltorios.count()
        const vistos: string[] = []
        for (let i = 0; i < n; i++) {
          const caja = (await envoltorios.nth(i).boundingBox())!
          await page.mouse.move(caja.x + caja.width / 2, caja.y + caja.height / 2)
          const g = await verGlobo(i)
          if (g.luego !== null && g.luego < 1) cortados.push(`${ancho}×${alto} · ${tema} · ${estilo} · ${g.quien}: «Coming soon» se ve ${g.luego}`)
          vistos.push(g.quien)
          if (g.visible !== 'visible' || g.fraccion < 1) cortados.push(`${ancho}×${alto} · ${tema} · ${estilo} · ${g.quien}: ${g.visible}, se ve ${g.fraccion}`)
        }
        await page.mouse.move(5, 5)
        // Los que nombra la revisión están (la prueba no es vacía).
        for (const q of apagados) expect(vistos, `${ancho}×${alto} · ${estilo}`).toContain(q)
      }
    }
  }
  expect(cortados).toEqual([])
  })
})

test('«Coming soon» se lee en todos sus sitios: letra a 4,5 sobre lo que tiene debajo, en los cuatro estilos y ambientes, claro y oscuro, a 100, 50 y 0', async ({ page, abrir }) => {
  test.setTimeout(300_000)
  await ponerPuenteFalso(page, { ajustes: null })
  await ponerPuenteAgentes(page, {})
  await abrir(page)
  await expect(page.locator('[data-cuenta]')).toBeVisible(LENTO)
  await abrirHoja(page)
  /** La letra de cada etiqueta contra todo lo que hay detrás, hasta lo primero opaco; si llega al marco, en sus tres paradas. */
  const medir = () => page.evaluate(() => {
    const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const pintar = (capas: string[]) => {
      lienzo.clearRect(0, 0, 1, 1)
      for (const c of capas) { lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1) }
      return [...lienzo.getImageData(0, 0, 1, 1).data]
    }
    const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
    const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
    const raiz = getComputedStyle(document.documentElement)
    return [...document.querySelectorAll('.ventana .luego')].map((l) => {
      const capas: string[] = []
      let e: Element | null = l
      for (; e && !e.matches('.ventana'); e = e.parentElement) {
        const c = getComputedStyle(e).backgroundColor
        capas.unshift(c)
        if (pintar([c])[3] === 255) break
      }
      const debajo = e?.matches('.ventana') !== true ? [[]] : document.documentElement.getAttribute('data-con-marco') === 'si'
        ? ['--marco-1', '--marco-2', '--marco-3'].map((k) => [raiz.getPropertyValue(k).trim()]) : [[raiz.getPropertyValue('--fondo').trim()]]
      const de = l.parentElement!.querySelector('[aria-describedby]')!
      return [de.getAttribute('aria-label') ?? de.textContent!.trim(), Math.min(...debajo.map((d) => ratio(pintar([getComputedStyle(l).color]), pintar([...d, ...capas]))))] as [string, number]
    })
  })
  const flojos: string[] = []
  for (const tema of ['claro', 'oscuro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      for (const ambiente of estilo === 'hoy' ? [null] : ['indigo', 'glaciar', 'orquidea', 'pizarra']) {
        if (ambiente) await elegir(page, 'elegir-ambiente', ambiente)
        for (const intensidad of ambiente ? ['100', '50', '0'] : [null]) {
          if (intensidad) await hoja(page).locator('[data-hace="elegir-intensidad"]').fill(intensidad)
          const r = await medir()
          expect(r.map(([quien]) => quien)).toEqual(expect.arrayContaining(['Extenso', 'Código', 'Dictar', 'Dictar una nota']))
          for (const [quien, c] of r) if (c < 4.5) flojos.push(`${tema} · ${estilo} · ${ambiente} · ${intensidad} · ${quien}: ${c}`)
        }
      }
    }
  }
  expect(flojos).toEqual([])
})

test('volver a pulsar el estilo con marco que ya está elegido no cambia nada: la intensidad sigue la elegida y no se guarda nada', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  const deslizador = hoja(page).locator('[data-hace="elegir-intensidad"]')
  for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
    await elegir(page, 'elegir-estilo', estilo)
    await deslizador.fill('37')
    await deslizador.dispatchEvent('change')
    await expect.poll(async () => (await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { intensidad: 37 }])
    const antes = (await llamadas(page)).length
    await elegir(page, 'elegir-estilo', estilo)
    await page.waitForTimeout(300)
    expect([await raiz(page, 'data-estilo'), await raiz(page, 'data-intensidad')], estilo).toEqual([estilo, '37'])
    await expect(hoja(page).locator('[data-bloque="marco"] .insignia'), estilo).toHaveText('37 · degradado')
    expect((await llamadas(page)).slice(antes), `${estilo}: no se guarda nada`).toEqual([])
  }
})
