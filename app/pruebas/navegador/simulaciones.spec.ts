// Simulaciones ya hechas (contrato §9) en la ventana: el apartado de la columna derecha, la pieza pintada con su campo
// en el visor (en su sitio, con la escala de la demostración y el tope), la deformada, el valor bajo el ratón, la
// imagen de las que solo traen imagen, y «volver» que deja el visor como estaba. Contra el servidor de pega con el
// proyecto sintético, y contra un servicio «a voluntad» (malo.ts) para las respuestas raras.
import type { Page } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { cambiarSimula } from '../proyecto-sintetico.mjs'
import { abrirLista, desplegarSimulaciones, esperarDibujo, expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase, type Respuestas } from './malo.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { colorDeEscala } from '../../src/dominio/simulacion.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
const apartado = (page: Page) => columna(page).locator('[data-apartado="simulaciones"]')
const fila = (page: Page, id: string) => apartado(page).locator(`button[data-simulacion="${id}"]`)
const visor = <T>(page: Page, f: string, ...args: unknown[]): Promise<T> =>
  page.evaluate(([f, args]) => (window as any).__talosPruebas.visor[f as string](...(args as unknown[])), [f, args] as const)
const abierta = (page: Page) => visor<{ id: string; campo: number; exageracion: number | null; verOriginal: boolean } | null>(page, 'simulacionAbierta')

/** Lo que tiene que volver a estar igual tras «volver»: cámara, imagen y cuerpos atenuados. */
async function foto(page: Page): Promise<{ camara: any; imagen: string; atenuados: string[] }> {
  return { camara: await visor(page, 'camaraActual'), imagen: await visor(page, 'huellaDeImagen'), atenuados: await visor(page, 'atenuados') }
}

/**
 * Espera a que la página esté quieta: servicio conectado y sin cargas nuevas en 1 s. Una carga nueva rehace el conjunto
 * y repone la cámara con OrbitControls (deriva en la última cifra): la «foto» de antes tiene que ser de después.
 */
async function quieta(page: Page): Promise<void> {
  await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
  const version = () => page.evaluate(() => (window as any).__talosPruebas.versionDibujada as number)
  let v = await version()
  for (;;) {
    await page.waitForTimeout(1000)
    const w = await version()
    if (w === v) return
    v = w
  }
}

async function abrirSim(page: Page, id: string): Promise<void> {
  await pulsarSimulacion(page, id)
  await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe(id)
}

/** Un vértice de la tapa que se ve, en la meseta de la tensión (x de −15 a −10 en la pieza: 1,9 MPa a su alrededor). */
async function verticeEnLaMeseta(page: Page): Promise<{ x: number; y: number; valor: number }> {
  const vs = await visor<{ local: number[]; valor: number; x: number; y: number }[]>(page, 'verticesVisiblesDeSim', 3000)
  // Dentro de una cara, no en una arista de la caja (en el borde, el ratón puede caer fuera de la pieza).
  const enArista = (p: number[]) => [Math.abs(p[0]!) === 20, Math.abs(p[1]!) === 15, p[2] === 0 || p[2] === 4].filter(Boolean).length > 1
  const v = vs.find((p) => p.local[0]! >= -15 && p.local[0]! <= -10 && !enArista(p.local))
  expect(v, 'algún vértice de la meseta a la vista').toBeTruthy()
  return v!
}

test('abrir una simulación pinta la pieza con su campo en su sitio, con la escala y su tope, y «volver» deja el visor como estaba', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await expect(apartado(page)).toBeVisible()
  await expect(apartado(page).locator('.rotulo')).toContainText('Simulaciones')
  // Una fila por tipo, las cinco y en su orden; la palabra «demostración» ya no va en la columna.
  await expect(apartado(page).locator('[data-linea] .fila__texto')).toHaveText(['Tensiones 1 de 1', 'Fluidos', 'Calor', 'Movimiento', 'Vibración'])
  await expect(apartado(page).locator('[data-tipo="elementos_finitos"] [data-hechas]')).toHaveText('1 de 1')
  await desplegarSimulaciones(page)
  await expect(fila(page, 'tapa_tensiones')).toContainText('tapa · Tensiones en la tapa (sintética)')
  await expect(fila(page, 'tapa_tensiones').locator('[data-fecha-sim]')).toHaveText('4-12-2026')
  await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('title', /La pieza no ha cambiado desde entonces/)
  await expect(fila(page, 'aire_demo')).toContainText('Fluidos')
  await expect(fila(page, 'aire_demo')).toHaveAttribute('title', /Aire alrededor de una caja.*No se sabe si ha cambiado algo/s)
  await expect(apartado(page)).not.toContainText('demostración')
  // La que no se pudo leer se dice en una línea corta, que se abre con su ruta.
  await expect(apartado(page).locator('[data-hace="ver-no-leidas"]')).toHaveText('1 no se pudo leer')
  await apartado(page).locator('[data-hace="ver-no-leidas"]').click()
  await expect(apartado(page).locator('[data-simulacion-ilegible]')).toContainText('simulaciones/rota/simulacion.json')

  await quieta(page)
  const antes = await foto(page)
  const centroTapa = await visor<number[]>(page, 'centroDe', 'tapa')
  await abrirSim(page, 'tapa_tensiones')
  await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('[data-titulo-simulacion]')).toContainText('Tensiones en la tapa (sintética)')
  // En su sitio: la tapa va girada 180° y subida 24 mm en el conjunto; la simulación está en el sistema de la pieza.
  const centroSim = await visor<number[]>(page, 'centroDeSimulacion')
  for (let i = 0; i < 3; i++) expect(Math.abs(centroSim[i]! - centroTapa[i]!), `centro, eje ${i}`).toBeLessThan(0.01)
  // Lo demás, atenuado; la tapa se sustituye por la simulación.
  expect((await visor<string[]>(page, 'atenuados')).sort()).toEqual(['base', 'motor', 'tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4'])
  // La escala: nombre, unidad, tope y máximo real.
  const escala = page.locator('[data-escala]')
  await expect(escala).toContainText('Tensión de von Mises')
  await expect(escala).toContainText('MPa')
  await expect(escala.locator('[data-escala-texto]')).toHaveText('tope 3,5 · máximo real 9,8 MPa')
  // El color de un vértice de valor conocido es el de la escala (de 0,1 al tope 3,5), sin luces que lo cambien.
  const v = await verticeEnLaMeseta(page)
  expect(v.valor).toBeCloseTo(1.9, 5)
  const visto = await visor<number[]>(page, 'colorEn', v.x, v.y)
  const esperado = colorDeEscala(1.9, 0.1, 3.5).map((c) => Math.round(c * 255))
  for (let i = 0; i < 3; i++) expect(Math.abs(visto[i]! - esperado[i]!), `canal ${i}: visto ${visto} esperado ${esperado}`).toBeLessThanOrEqual(3)
  // Bajo el ratón, el valor con su unidad.
  const caja = (await page.locator('canvas.visor-lienzo').boundingBox())!
  await page.mouse.move(caja.x + v.x, caja.y + v.y)
  await expect(page.locator('[data-valor-aqui]')).toContainText('1,9 MPa')

  // Vistas y corte siguen; las vistas miran a la pieza simulada.
  await page.getByRole('button', { name: 'Planta' }).click()
  const mira = (await visor<{ objetivo: number[] }>(page, 'camaraActual')).objetivo
  for (let i = 0; i < 3; i++) expect(Math.abs(mira[i]! - centroSim[i]!), `la vista mira a la simulación, eje ${i}`).toBeLessThan(1e-6)
  await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()
  await expect.poll(() => visor<number>(page, 'contarPixelesNoFondo').then((p: any) => p.noFondo)).toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' }).click()

  await page.locator('[data-hace="cerrar-simulacion"]').filter({ visible: true }).first().click()
  await expect.poll(() => abierta(page)).toBeNull()
  await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('[data-escala]')).toHaveCount(0)
  expect(await foto(page)).toEqual(antes)
})

test('el campo de desplazamiento: escala sin tope, deformada con ×N de serie (5 % de la pieza) y el contorno sin deformar', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  await page.locator('[data-hace="campo-de-simulacion"]', { hasText: 'Desplazamiento' }).click()
  await expect.poll(async () => (await abierta(page))?.campo).toBe(1)
  await expect(page.locator('[data-escala-texto]')).toHaveText(/^de 0 a 0,01 mm$/)
  const cajaAntes = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
  // Sin deformada, el deslizador está apagado y dice por qué.
  await expect(page.locator('[data-hace="exageracion"]')).toBeDisabled()
  await page.locator('[data-hace="deformada"]').click()
  await expect(page.locator('[data-hace="deformada"]')).toHaveAttribute('aria-pressed', 'true')
  // Lado mayor 40 mm, desplazamiento máximo 0,01 mm: 5 % → ×200.
  await expect(page.locator('[data-exageracion]')).toHaveText('×200')
  await expect.poll(async () => (await abierta(page))?.exageracion).toBe(200)
  const cajaDef = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
  const alto = (c: { min: number[]; max: number[] }) => c.max[2]! - c.min[2]!
  // La tapa está girada 180° (su +Z mira a −Z del conjunto): crece 2 mm (0,01 × 200) hacia abajo.
  expect(alto(cajaDef) - alto(cajaAntes)).toBeCloseTo(2, 1)
  const deslizador = page.locator('[data-hace="exageracion"]')
  await expect(deslizador).toBeEnabled()
  await deslizador.focus()
  await page.keyboard.press('End')
  await expect.poll(async () => (await abierta(page))?.exageracion).toBe(800)
  await expect(page.locator('[data-exageracion]')).toHaveText('×800')
  await page.locator('[data-hace="contorno-sin-deformar"]').click()
  await expect.poll(async () => (await abierta(page))?.verOriginal).toBe(true)
  await page.keyboard.press('Escape')
  await expect.poll(() => abierta(page)).toBeNull()
})

test('segundo clic en la fila y cambiar de conjunto cierran la simulación y dejan el visor como estaba', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await quieta(page)
  const antes = await foto(page)
  await abrirSim(page, 'tapa_tensiones')
  await visor(page, 'girar', 40)
  await pulsarSimulacion(page, 'tapa_tensiones')
  await expect.poll(() => abierta(page)).toBeNull()
  expect(await foto(page)).toEqual(antes)
  await abrirSim(page, 'tapa_tensiones')
  await page.getByLabel('Conjunto', { exact: true }).selectOption('sin_piezas')
  await expect.poll(() => abierta(page)).toBeNull()
  await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible({ timeout: 30_000 })
  // El apartado no se va: las cinco, apagadas y diciendo por qué.
  await expect(apartado(page).locator('[data-accion="no_se_puede"]')).toHaveCount(5)
})

test('el cajón de la fila dice supuestos, lo que no cubre, números con unidad y nota, comprobación y programas con su licencia', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  const cajon = apartado(page).locator('[data-cajon-simulacion="tapa_tensiones"]')
  await expect(cajon).toBeVisible()
  await expect(cajon.locator('[data-supuestos] li')).toHaveCount(3)
  await expect(cajon.locator('[data-no-cubre-simulacion] li')).toHaveCount(2)
  await expect(cajon.locator('[data-no-cubre-simulacion]')).toContainText('Una pieza impresa por capas no es maciza ni isótropa.')
  await expect(cajon.locator('[data-numero]').first()).toContainText('von Mises máximo')
  await expect(cajon.locator('[data-numero]').first()).toContainText('9,8 MPa')
  await expect(cajon.locator('[data-numero]').first()).toContainText('en el borde cargado; depende de la malla')
  await expect(cajon.locator('[data-comprobacion]')).toContainText('Voladizo contra su fórmula (sintético)')
  await expect(cajon.locator('[data-comprobacion]')).toContainText('0,26 %')
  await expect(cajon.locator('[data-programa]')).toHaveText(['gmsh 4.15.2 · GPL-2.0-or-later', 'scikit-fem 12.0.2 · BSD-3-Clause'])
  await expect(cajon).toContainText('no es una prueba')
})

test('una simulación solo con imagen se enseña en lugar del visor, con su título, lo que no cubre y «volver»', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await quieta(page)
  const antes = await foto(page)
  await pulsarSimulacion(page, 'aire_demo')
  const imagen = page.locator('[data-imagen-simulacion]')
  await expect(imagen).toBeVisible({ timeout: 30_000 })
  await expect(imagen).toContainText('Módulo de la velocidad (m/s), corte en z = 0')
  await expect(imagen).toContainText('Caja de ejemplo, no es el banco; sin validar.')
  const lienzo = imagen.locator('canvas[data-hace="imagen-de-simulacion"]')
  await expect(lienzo).toHaveAttribute('width', '240')
  // Lo dibujado es el PNG: a la izquierda azul, a la derecha rojo.
  const px = await lienzo.evaluate((c: HTMLCanvasElement) => {
    const g = c.getContext('2d')!
    return [Array.from(g.getImageData(0, 60, 1, 1).data), Array.from(g.getImageData(239, 60, 1, 1).data)]
  })
  expect(px[0]!.slice(0, 3)).toEqual([40, 60, 220])
  expect(px[1]!.slice(0, 3)).toEqual([240, 60, 30])
  // Las herramientas del visor no hacen nada mientras se ve la imagen: apagadas.
  await expect(page.getByRole('button', { name: 'Planta' })).toBeDisabled()
  await imagen.locator('[data-hace="cerrar-simulacion"]').click()
  await expect(imagen).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Planta' })).toBeEnabled()
  expect(await foto(page)).toEqual(antes)
})

// ------------------------------------------------------------------ contra un servicio «a voluntad»

let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

function copia(cambia: (r: Respuestas) => void = () => {}): Respuestas {
  const r = structuredClone({ ...base, mallas: {}, datos: {} }) as Respuestas
  r.mallas = base.mallas
  r.datos = { ...base.datos }
  cambia(r)
  return r
}
const tapaSim = (r: Respuestas) => r.simulaciones!.banco.simulaciones.find((s: any) => s.id === 'tapa_tensiones')

const VERDES = ['rgb(31, 138, 101)']
async function nadaVerde(page: Page): Promise<void> {
  const colores = await apartado(page).evaluate((raiz) => {
    const salida: string[] = []
    for (const e of [raiz, ...raiz.querySelectorAll('*')]) {
      const c = getComputedStyle(e)
      salida.push(c.color, c.backgroundColor, c.borderTopColor, c.borderLeftColor, c.fill, c.stroke)
    }
    return salida
  })
  // El verde de «bien» (--bien) y su fondo (--fondo-bien, 10 % sobre blanco).
  const fondoBien = 'rgb(233, 243, 240)'
  expect(colores.filter((c) => VERDES.includes(c) || c === fondoBien), 'colores de «bien» en el apartado de simulaciones').toEqual([])
}

test('una simulación nunca va en verde; «al_dia: false» dice «la pieza ha cambiado»', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => { tapaSim(r).al_dia = false }) })
  try {
    await trasPrimeraImagen(page)
    await expect(apartado(page).locator('[data-tipo="elementos_finitos"]'), 'plegado también se dice').toContainText('1 de antes')
    await desplegarSimulaciones(page)
    await expect(fila(page, 'tapa_tensiones').locator('[data-de-antes]')).toHaveText('de antes')
    await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('title', /La pieza ha cambiado desde entonces: lo de aquí es de la de antes/)
    await expect(fila(page, 'aire_demo').locator('[data-de-antes]')).toHaveCount(0)
    await nadaVerde(page)
    await abrirSim(page, 'tapa_tensiones')
    await nadaVerde(page)
  } finally {
    await a.cerrar()
  }
})

test('una respuesta rara de la lista se dice y no se pinta a medias; una entrada rara sale apagada con su campo', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => { tapaSim(r).malla.n_vertices = 'muchos' }) })
  try {
    await trasPrimeraImagen(page)
    await apartado(page).locator('[data-hace="ver-no-leidas"]').click()
    await expect(apartado(page).locator('[data-simulacion-rara]')).toContainText('malla')
    await expect(fila(page, 'tapa_tensiones')).toHaveCount(0)
    await expect(fila(page, 'aire_demo')).toBeVisible()
  } finally {
    await a.cerrar()
  }
  const p2 = await page.context().newPage()
  const b = await abrirContraMalo(p2, { r: copia((r) => { r.simulaciones!.banco.simulaciones = 'muchas' }) })
  try {
    await trasPrimeraImagen(p2)
    await expect(apartado(p2).locator('[data-hace="ver-no-leidas"]')).toHaveText('No se pudo leer la lista')
    await apartado(p2).locator('[data-hace="ver-no-leidas"]').click()
    await expect(apartado(p2).locator('[data-error-simulaciones]')).toContainText('«simulaciones»')
    await expect(apartado(p2).locator('button[data-simulacion]')).toHaveCount(0)
  } finally {
    await b.cerrar()
  }
})

test('un servidor sin simulaciones (404): el apartado sigue en su sitio, apagado y con su porqué, y no da error', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 404/)
  const a = await abrirContraMalo(page, { r: copia((r) => { delete r.simulaciones }) })
  try {
    await trasPrimeraImagen(page)
    await expect(columna(page).locator('button[data-orden]').first()).toBeVisible()
    await expect(apartado(page).locator('[data-accion="no_se_puede"]')).toHaveCount(5)
    await expect(apartado(page).locator('[role="tooltip"]').first()).toHaveText('Ahora no se puede: este servicio no da simulaciones.')
    await expect(page.locator('[data-problema]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('un índice de triángulo fuera de rango: «no se puede enseñar» con el motivo y el visor se queda como estaba', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, {
    r: copia((r) => {
      const id = tapaSim(r).malla.triangulos.id
      const b = Buffer.from(r.datos![id]!)
      b.writeUInt32LE(999_999, 4)
      r.datos![id] = b
    }),
  })
  try {
    await trasPrimeraImagen(page)
    await quieta(page)
  const antes = await foto(page)
    await pulsarSimulacion(page, 'tapa_tensiones')
    const error = apartado(page).locator('[data-simulacion-error]')
    await expect(error).toContainText('No se puede enseñar')
    await expect(error).toContainText('el índice 999999')
    expect(await abierta(page)).toBeNull()
    expect(await foto(page)).toEqual(antes)
  } finally {
    await a.cerrar()
  }
})

test('con la simulación abierta, abrir la lista de piezas y recargar los datos no la pierde ni la mueve', async ({ page, abrir }) => {
  const ab = await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  const centro = await visor<number[]>(page, 'centroDeSimulacion')
  const camara = await visor(page, 'camaraActual')
  await abrirLista(page)
  // Un cambio en el proyecto: la página vuelve a leerlo todo y el visor rehace el conjunto.
  const v0 = await page.evaluate(() => (window as any).__talosPruebas.versionDibujada as number)
  cambiarSimula(ab.proyecto, ab.estado, 'pasa', 'Se sostiene: el motor da 0,9 N·m.')
  await esperarDibujo(page, v0 + 1)
  expect((await abierta(page))?.id).toBe('tapa_tensiones')
  expect(await visor(page, 'centroDeSimulacion')).toEqual(centro)
  // La cámara, donde estaba (al rehacer el conjunto se repone con OrbitControls: deriva en la última cifra).
  const ahora = await visor<{ posicion: number[]; objetivo: number[] }>(page, 'camaraActual')
  const c0 = camara as { posicion: number[]; objetivo: number[] }
  for (let i = 0; i < 3; i++) {
    expect(ahora.posicion[i]).toBeCloseTo(c0.posicion[i]!, 9)
    expect(ahora.objetivo[i]).toBeCloseTo(c0.objetivo[i]!, 9)
  }
})

test('si la pieza no se dibuja (sin malla), la simulación va igual en su sitio, con la colocación del conjunto', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, {
    r: copia((r) => {
      const p = r.conjuntos.banco.piezas.find((x: any) => x.id === 'tapa')
      p.malla = { disponible: false, motivo: 'sin_medir', texto: 'Sin malla en esta prueba.' }
    }),
  })
  try {
    await trasPrimeraImagen(page)
    expect(await visor(page, 'centroDe', 'tapa')).toBeNull()
    await abrirSim(page, 'tapa_tensiones')
    // Caja de la simulación: x −20…20, y −15…15, z 0…4 en la pieza; girada 180° sobre X y subida 24 mm → z 20…24.
    const c = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
    const esperado = { min: [-20, -15, 20], max: [20, 15, 24] }
    for (let i = 0; i < 3; i++) {
      expect(c.min[i]).toBeCloseTo(esperado.min[i]!, 4)
      expect(c.max[i]).toBeCloseTo(esperado.max[i]!, 4)
    }
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ arreglos de la revisión adversarial de E1p

const aireSim = (r: Respuestas) => r.simulaciones!.banco.simulaciones.find((s: any) => s.id === 'aire_demo')
const versionDibujada = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.versionDibujada as number)
const ERROR_500 = { formato: 'talos-ventana-error/1', codigo: 'interno', texto: 'Fallo de prueba.' }

test('B1: tras un fallo pasajero del conjunto, la simulación sigue abierta en la página y en el visor, y sus botones hacen algo', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 500/)
  let falla = false
  const a = await abrirContraMalo(page, {
    r: copia(),
    gancho: (u, _res, json) => {
      if (falla && u.pathname === '/api/v1/conjuntos/banco') {
        json(ERROR_500, 500)
        return true
      }
      return false
    },
  })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    const camara = await visor(page, 'camaraActual')
    /** Lo que dice la página y lo que pinta el visor salen de lo mismo: abierta en todo. */
    const enTodo = async (cuando: string) => {
      expect((await abierta(page))?.id ?? null, `${cuando}: el visor`).toBe('tapa_tensiones')
      await expect(page.locator('[data-titulo-simulacion]'), `${cuando}: la cabecera`).toContainText('Tensiones en la tapa (sintética)')
      await expect(page.locator('[data-escala]'), `${cuando}: la escala`).toBeVisible()
    }
    const v0 = await versionDibujada(page)
    falla = true
    a.malo.emitir(['banco.json'])
    await esperarDibujo(page, v0 + 1)
    await expect(page.locator('[data-problema]')).toContainText('Fallo de prueba')
    await enTodo('con el conjunto en 500')
    // «Deformada» hace algo también ahora: el visor se deforma.
    await page.locator('[data-hace="deformada"]').click()
    await expect.poll(async () => (await abierta(page))?.exageracion ?? null).toBe(200)
    await page.locator('[data-hace="deformada"]').click()
    await expect.poll(async () => (await abierta(page))?.exageracion ?? null).toBeNull()
    // Se recupera: el conjunto vuelve, la simulación sigue en su sitio con lo demás atenuado y la cámara donde estaba.
    const v1 = await versionDibujada(page)
    falla = false
    await page.waitForFunction((v) => {
      const p = (window as any).__talosPruebas
      return p.versionDibujada > v && p.visor.idsDeCuerpos().length > 0
    }, v1, { timeout: 90_000 })
    await enTodo('tras recuperarse')
    expect((await visor<string[]>(page, 'atenuados')).sort()).toEqual(['base', 'motor', 'tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4'])
    const ahora = await visor<{ posicion: number[]; objetivo: number[] }>(page, 'camaraActual')
    const c0 = camara as { posicion: number[]; objetivo: number[] }
    for (let i = 0; i < 3; i++) expect(ahora.posicion[i]).toBeCloseTo(c0.posicion[i]!, 6)
    await page.locator('[data-hace="deformada"]').click()
    await expect.poll(async () => (await abierta(page))?.exageracion ?? null).toBe(200)
    const v = await verticeEnLaMeseta(page)
    const caja = (await page.locator('canvas.visor-lienzo').boundingBox())!
    await page.mouse.move(caja.x + v.x, caja.y + v.y)
    await expect(page.locator('[data-valor-aqui]')).toContainText('MPa')
  } finally {
    await a.cerrar()
  }
})

test('I1: con una simulación abierta, sus supuestos y su «no cubre» siguen a mano al elegir pieza, abrir un resultado o fallar /recibos: el botón de la barra con sus cuentas siempre, y el texto, una vez abierto, abierto', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 500/)
  let falla = false
  const a = await abrirContraMalo(page, {
    r: copia(),
    gancho: (u, _res, json) => {
      if (falla && u.pathname === '/api/v1/recibos') {
        json(ERROR_500, 500)
        return true
      }
      return false
    },
  })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    // Al abrir, el texto no se ve; el botón de la barra dice cuánto hay y lo abre.
    const boton = page.locator('.visor-sim [data-hace="ver-supuestos"]')
    await expect(page.locator('[data-supuestos-en-visor]')).toBeHidden()
    await expect(boton).toHaveText('Supuestos 3 · No cubre 2')
    await boton.click()
    const aLaVista = async (cuando: string) => {
      await expect(boton, `${cuando}: el botón con sus cuentas`).toHaveText('Supuestos 3 · No cubre 2')
      await expect(boton).toHaveAttribute('aria-expanded', 'true')
      const sup = page.locator('[data-supuestos-en-visor]')
      const nc = page.locator('[data-no-cubre-en-visor]')
      await expect(sup, `${cuando}: supuestos en el visor`).toBeVisible()
      await expect(sup).toContainText('10 N hacia arriba en un borde (supuesto)')
      await expect(sup).toContainText('PLA macizo e isótropo, E = 3500 MPa (supuesto)')
      await expect(nc, `${cuando}: «no cubre» en el visor`).toBeVisible()
      await expect(nc).toContainText('Una pieza impresa por capas no es maciza ni isótropa.')
      await expect(nc).toContainText('La carga y la sujeción son supuestas.')
    }
    await aLaVista('al abrir')
    // Una pieza elegida en la lista del visor: la columna habla de ella y el apartado sigue con su cajón.
    await abrirLista(page)
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="base"]').click()
    await expect(columna(page).locator('[data-elegido="base"]')).toBeVisible()
    await expect(apartado(page).locator('[data-cajon-simulacion="tapa_tensiones"] [data-no-cubre-simulacion]')).toBeVisible()
    await expect(apartado(page).locator('[data-cajon-simulacion="tapa_tensiones"] [data-supuestos]')).toBeVisible()
    await aLaVista('con una pieza elegida')
    await columna(page).locator('[data-hace="volver-al-conjunto"]').click()
    // Un resultado abierto ocupa la columna: el visor sigue diciéndolos.
    await columna(page).locator('button[data-orden]').first().click()
    await expect(columna(page).locator('[data-recibo-abierto]')).toBeVisible()
    await aLaVista('con un resultado abierto')
    await columna(page).locator('[data-volver]').click()
    // /recibos falla: las pruebas lo dicen y las simulaciones siguen en su apartado.
    const v0 = await versionDibujada(page)
    falla = true
    a.malo.emitir(['recibos/banco/simula.json'])
    await esperarDibujo(page, v0 + 1)
    await expect(columna(page).locator('[data-error-recibos]')).toBeVisible()
    await expect(apartado(page)).toBeVisible()
    await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('aria-expanded', 'true')
    await expect(apartado(page).locator('[data-cajon-simulacion="tapa_tensiones"] [data-no-cubre-simulacion]')).toBeVisible()
    await aLaVista('con /recibos en 500')
    // Con la columna plegada, el visor sigue diciéndolos.
    await page.locator('[data-alternar="derecha"]').click()
    await aLaVista('con la columna plegada')
  } finally {
    await a.cerrar()
  }
})

test('I2: «la pieza ha cambiado» llega a la cabecera del visor y a la de la imagen, no «demostración»', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, {
    r: copia((r) => {
      tapaSim(r).al_dia = false
      const s = aireSim(r)
      s.pieza = 'tapa'
      s.al_dia = false
    }),
  })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    const cab = page.locator('.visor__cabecera')
    await expect(cab).toContainText('la pieza ha cambiado')
    await expect(cab).not.toContainText('demostración')
    await page.keyboard.press('Escape')
    await expect.poll(() => abierta(page)).toBeNull()
    await pulsarSimulacion(page, 'aire_demo')
    const img = page.locator('[data-imagen-simulacion] .imagen-sim__cabecera')
    await expect(img).toContainText('la pieza ha cambiado')
    await expect(img).not.toContainText('demostración')
  } finally {
    await a.cerrar()
  }
})

test('la insignia ámbar «la pieza ha cambiado» se lee a 4,5 sobre su fondo, en la columna y en la cabecera del visor: en claro y en oscuro, de serie y en los tres estilos con marco, cuatro ambientes, a 100, 50 y 0', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(300_000)
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'indigo', letra: 'normal' }, aviso: null } })
  const a = await abrirContraMalo(page, { r: copia((r) => { tapaSim(r).al_dia = false }) })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    const hoja = page.getByRole('dialog', { name: 'Ajustes' })
    const elegir = (que: string, valor: string) => hoja.locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
    const raiz = (x: string) => page.evaluate((x) => document.documentElement.getAttribute(x), x)
    // La letra de cada insignia contra el primer fondo opaco bajo ella (el suyo: es opaco).
    const medir = () => page.evaluate(() => {
      const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
      const pinta = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data] }
      const lum = (c: number[]) => { const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
      const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round(((x! + 0.05) / (y! + 0.05)) * 100) / 100 }
      const fondoDe = (e: Element) => {
        for (let p: Element | null = e; p; p = p.parentElement) { const c = pinta(getComputedStyle(p).backgroundColor); if (c[3] === 255) return c }
        return pinta(getComputedStyle(document.documentElement).getPropertyValue('--fondo').trim())
      }
      const r: Record<string, number | string> = {}
      for (const [donde, s] of [['columna', '[data-apartado="simulaciones"] button[data-simulacion="tapa_tensiones"] [data-de-antes]'], ['visor', '.visor__cabecera [data-marca-simulacion]']] as const) {
        const e = document.querySelector(s)
        if (!e || !e.classList.contains('insignia--mirar')) { r[donde] = `no es la insignia ámbar (${e?.className ?? 'no está'})`; continue }
        r[donde] = ratio(pinta(getComputedStyle(e).color), fondoDe(e))
      }
      // La misma insignia dice «caducado» en la columna de pruebas: se mide si se ve.
      const caducado = document.querySelector('.insignia--mirar[data-marca="caducado"]')
      if (caducado) r.caducado = ratio(pinta(getComputedStyle(caducado).color), fondoDe(caducado))
      return r
    })
    // Para la hoja «antes | después» (fuera del repo): la fila y la cabecera del visor, de serie y con marco.
    const capturar = async (nombre: string) => {
      if (!process.env.TALOS_CAPTURAS) return
      await page.mouse.move(2, 2)
      await fila(page, 'tapa_tensiones').screenshot({ path: `${process.env.TALOS_CAPTURAS}/ambar-${nombre}-fila.png` })
      await page.locator('.visor__cabecera').screenshot({ path: `${process.env.TALOS_CAPTURAS}/ambar-${nombre}-visor.png` })
    }
    await capturar('hoy-claro')
    await page.locator('[data-hace="abrir-ajustes"]').click()
    await expect(hoja).toBeVisible()
    const medidas: Record<string, unknown> = {}
    const flojos: string[] = []
    const apuntar = async (caso: string) => {
      const r = await medir()
      medidas[caso] = r
      for (const [donde, c] of Object.entries(r)) if (typeof c !== 'number' || c < 4.5) flojos.push(`${caso} · ${donde}: ${c}`)
    }
    for (const tema of ['claro', 'oscuro'] as const) {
      await elegir('elegir-tema', tema)
      await expect.poll(() => raiz('data-tema')).toBe(tema)
      await elegir('elegir-estilo', 'hoy')
      await expect.poll(() => raiz('data-estilo')).toBe('hoy')
      await apuntar(`${tema} · hoy`)
      for (const estilo of ['marco', 'piezas', 'mesa'] as const) {
        await elegir('elegir-estilo', estilo)
        await expect.poll(() => raiz('data-estilo')).toBe(estilo)
        for (const ambiente of ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const) {
          await elegir('elegir-ambiente', ambiente)
          for (const intensidad of ['100', '50', '0']) {
            await hoja.locator('[data-hace="elegir-intensidad"]').fill(intensidad)
            await expect.poll(() => raiz('data-intensidad')).toBe(intensidad)
            await apuntar(`${tema} · ${estilo} · ${ambiente} · ${intensidad}`)
          }
        }
      }
    }
    console.log(`insignia «la pieza ha cambiado»: ${JSON.stringify(medidas)}`)
    if (process.env.TALOS_CAPTURAS) {
      await elegir('elegir-tema', 'claro')
      await elegir('elegir-estilo', 'marco')
      await elegir('elegir-ambiente', 'indigo')
      await hoja.locator('[data-hace="elegir-intensidad"]').fill('100')
      await page.keyboard.press('Escape')
      await expect(hoja).toHaveCount(0)
      await capturar('marco-claro')
    }
    expect(flojos).toEqual([])
  } finally {
    await a.cerrar()
  }
})

test('I3: la escala se coteja con los datos: lo declarado que no cuadra se dice y el «máximo real» es el de los datos', async ({ page, vigilancia }) => {
  void vigilancia
  for (const [declarado, texto, aviso, alto] of [
    [{ max: 1, tope_escala: null }, /^de 0,1 a 9,8 MPa$/, 'máximo: declarado 1; en los datos 9,8', 9.8],
    [{ max: 1, tope_escala: 0.8 }, /^tope 0,8 · máximo real 9,8 MPa$/, 'máximo: declarado 1; en los datos 9,8', 0.8],
    [{ min: 5, tope_escala: null }, /^de 0,1 a 9,8 MPa$/, 'mínimo: declarado 5; en los datos 0,1', 9.8],
  ] as const) {
    const p = await page.context().newPage()
    const a = await abrirContraMalo(p, { r: copia((r) => Object.assign(tapaSim(r).campos[0], declarado)) })
    try {
      await trasPrimeraImagen(p)
      await abrirSim(p, 'tapa_tensiones')
      await expect(p.locator('[data-escala-texto]')).toHaveText(texto)
      await expect(p.locator('[data-escala-aviso]')).toContainText(aviso)
      // Los colores salen de la escala que se ve (con lo medido), no de lo declarado.
      const v = await verticeEnLaMeseta(p)
      const visto = await visor<number[]>(p, 'colorEn', v.x, v.y)
      const esperado = colorDeEscala(v.valor, Math.fround(0.1), alto).map((c) => Math.round(c * 255))
      for (let i = 0; i < 3; i++) expect(Math.abs(visto[i]! - esperado[i]!), `canal ${i}: visto ${visto} esperado ${esperado}`).toBeLessThanOrEqual(3)
    } finally {
      await a.cerrar()
    }
  }
})

test('I4: la deformada de un desplazamiento en metros se pasa a milímetros; una velocidad no se ofrece como deformada y se dice por qué', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => { tapaSim(r).campos[1].unidad = 'm' }) })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    await page.locator('[data-hace="campo-de-simulacion"]', { hasText: 'Desplazamiento' }).click()
    await expect(page.locator('[data-escala-texto]')).toHaveText('de 0 a 0,01 m')
    const antes = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
    await page.locator('[data-hace="deformada"]').click()
    // 0,01 m = 10 mm de desplazamiento mayor en una pieza de 40 mm: 5 % es ×0,2, y la caja crece 2 mm.
    await expect(page.locator('[data-exageracion]')).toHaveText('×0,2')
    await expect.poll(async () => (await abierta(page))?.exageracion).toBe(0.2)
    const despues = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
    expect((despues.max[2]! - despues.min[2]!) - (antes.max[2]! - antes.min[2]!)).toBeCloseTo(2, 1)
  } finally {
    await a.cerrar()
  }
  const p2 = await page.context().newPage()
  const b = await abrirContraMalo(p2, { r: copia((r) => { Object.assign(tapaSim(r).campos[1], { unidad: 'm/s', nombre: 'Velocidad' }) }) })
  try {
    await trasPrimeraImagen(p2)
    await abrirSim(p2, 'tapa_tensiones')
    await expect(p2.locator('[data-hace="deformada"]')).toHaveCount(0)
    await expect(p2.locator('[data-sin-deformada]')).toContainText('«Velocidad»')
    await expect(p2.locator('[data-sin-deformada]')).toContainText('m/s')
  } finally {
    await b.cerrar()
  }
})

test('I5: si cambian el tope, la unidad o el título con los mismos ficheros, lo que se ve se pone al día', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    await expect(page.locator('[data-escala-texto]')).toHaveText('tope 3,5 · máximo real 9,8 MPa')
    const s = tapaSim(a.malo.esc.r)
    s.campos[0].tope_escala = 6
    s.campos[0].unidad = 'kPa'
    s.titulo = 'Tensiones en la tapa (corregida)'
    const v0 = await versionDibujada(page)
    a.malo.emitir(['simulaciones/tapa_tensiones/simulacion.json'])
    await esperarDibujo(page, v0 + 1)
    await expect(page.locator('[data-escala-texto]')).toHaveText('tope 6 · máximo real 9,8 kPa')
    await expect(page.locator('[data-titulo-simulacion]')).toContainText('Tensiones en la tapa (corregida)')
    await expect(page.locator('[data-hace="campo-de-simulacion"]').first()).toContainText('kPa')
    expect((await abierta(page))?.id).toBe('tapa_tensiones')
    const v = await verticeEnLaMeseta(page)
    const visto = await visor<number[]>(page, 'colorEn', v.x, v.y)
    const esperado = colorDeEscala(1.9, Math.fround(0.1), 6).map((c) => Math.round(c * 255))
    for (let i = 0; i < 3; i++) expect(Math.abs(visto[i]! - esperado[i]!), `canal ${i}: visto ${visto} esperado ${esperado}`).toBeLessThanOrEqual(3)
  } finally {
    await a.cerrar()
  }
})

test('I6 (m2): una simulación al día (al_dia true) tampoco va en verde, ni cerrada ni abierta', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await desplegarSimulaciones(page)
    await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('title', /La pieza no ha cambiado desde entonces/)
    await nadaVerde(page)
    await abrirSim(page, 'tapa_tensiones')
    await nadaVerde(page)
  } finally {
    await a.cerrar()
  }
})

test('I6 (m3): carrera: una imagen que tarda y después una malla: se ve la malla y nunca la imagen de la primera', async ({ page, vigilancia }) => {
  void vigilancia
  let lento: string | null = null
  let servidaLenta = false
  const a = await abrirContraMalo(page, {
    r: copia(),
    gancho: async (u) => {
      const m = /^\/api\/v1\/datos\/([0-9a-f]{64})$/.exec(u.pathname)
      if (m && m[1] === lento) {
        await dormir(3000)
        servidaLenta = true
      }
      return false
    },
  })
  try {
    await trasPrimeraImagen(page)
    lento = aireSim(a.malo.esc.r).imagenes[0].datos.id
    await pulsarSimulacion(page, 'aire_demo')
    await pulsarSimulacion(page, 'tapa_tensiones')
    await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tensiones')
    await expect.poll(() => servidaLenta, { timeout: 30_000 }).toBe(true)
    // Lo lento ya ha llegado (o se ha cortado): si se colara, se vería ya.
    await dormir(3000)
    expect((await abierta(page))?.id).toBe('tapa_tensiones')
    await expect(page.locator('[data-imagen-simulacion]')).toHaveCount(0)
    await expect(fila(page, 'tapa_tensiones')).toHaveAttribute('aria-expanded', 'true')
    await expect(fila(page, 'aire_demo')).toHaveAttribute('aria-expanded', 'false')
  } finally {
    await a.cerrar()
  }
})

test('I6 (m4): «sin deformar» enseña el contorno: la imagen cambia y hay más píxeles de dibujo', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  await page.locator('[data-hace="deformada"]').click()
  await page.locator('[data-hace="exageracion"]').focus()
  await page.keyboard.press('End')
  await expect.poll(async () => (await abierta(page))?.exageracion).toBe(800)
  const sin = await visor<{ noFondo: number }>(page, 'contarPixelesNoFondo')
  const huella = await visor<string>(page, 'huellaDeImagen')
  await page.locator('[data-hace="contorno-sin-deformar"]').click()
  await expect.poll(() => visor<string>(page, 'huellaDeImagen')).not.toBe(huella)
  expect((await visor<{ noFondo: number }>(page, 'contarPixelesNoFondo')).noFondo).toBeGreaterThan(sin.noFondo)
})

test('M1: con la imagen de una simulación, cada herramienta apagada dice por qué y no queda texto tapado', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'aire_demo')
  await expect(page.locator('[data-imagen-simulacion]')).toBeVisible({ timeout: 30_000 })
  const controles = await page.locator('.visor__pie button, .visor__pie input').all()
  expect(controles.length).toBeGreaterThan(5)
  for (const c of controles) {
    await expect(c).toBeDisabled()
    await expect(c).toHaveAttribute('title', /imagen de la simulación/)
  }
  await expect(page.locator('[data-vacio]')).toHaveCount(0)
})

test('M2: un 503 al bajar los datos se reintenta solo con espera creciente, y el botón lo pide ya', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 503/)
  let fallar = 1
  const a = await abrirContraMalo(page, {
    r: copia(),
    gancho: (u, _res, json) => {
      if (fallar > 0 && u.pathname.startsWith('/api/v1/datos/')) {
        fallar--
        json({ formato: 'talos-ventana-error/1', codigo: 'ocupado', texto: 'The server is handling too many connections: try again in a moment.' }, 503)
        return true
      }
      return false
    },
  })
  try {
    await trasPrimeraImagen(page)
    await pulsarSimulacion(page, 'tapa_tensiones')
    await expect(apartado(page).locator('[data-simulacion-error]')).toContainText('Se vuelve a pedir sola')
    await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tensiones')
    await expect(apartado(page).locator('[data-simulacion-error]')).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect.poll(() => abierta(page)).toBeNull()
    // Ahora falla hasta que la prueba diga: tras tres fallos la espera es de 4 s; el botón la adelanta.
    let siempre = true
    let pedidaBien = 0
    a.malo.esc.gancho = (u, _res, json) => {
      if (!u.pathname.startsWith('/api/v1/datos/')) return false
      if (siempre) {
        json({ formato: 'talos-ventana-error/1', codigo: 'interno', texto: 'Fallo de prueba.' }, 500)
        return true
      }
      if (!pedidaBien) pedidaBien = Date.now()
      return false
    }
    vigilancia.permitidos.push(/status of 500/)
    await pulsarSimulacion(page, 'tapa_tensiones')
    const error = apartado(page).locator('[data-simulacion-error]')
    await expect(error).toContainText('intento 4', { timeout: 30_000 })
    const toca = Number(await error.getAttribute('data-reintento-en'))
    siempre = false
    await apartado(page).locator('[data-hace="reintentar-simulacion"]').click()
    await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tensiones')
    expect(pedidaBien, 'la petición buena sale al pulsar, antes de la hora del reintento solo').toBeLessThan(toca)
  } finally {
    await a.cerrar()
  }
})

test('M3: la simulación de una pieza sin malla sigue a la pieza si el conjunto la mueve', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, {
    r: copia((r) => {
      const p = r.conjuntos.banco.piezas.find((x: any) => x.id === 'tapa')
      p.malla = { disponible: false, motivo: 'sin_medir', texto: 'Sin malla en esta prueba.' }
    }),
  })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tensiones')
    const c0 = await visor<number[]>(page, 'centroDeSimulacion')
    const p = a.malo.esc.r.conjuntos.banco.conjunto.piezas.find((x: any) => x.id === 'tapa')
    p.colocacion = { ...p.colocacion, posicion_mm: [p.colocacion.posicion_mm[0] + 30, p.colocacion.posicion_mm[1], p.colocacion.posicion_mm[2]] }
    const v0 = await versionDibujada(page)
    a.malo.emitir(['banco.json'])
    await esperarDibujo(page, v0 + 1)
    await expect.poll(async () => (await visor<number[]>(page, 'centroDeSimulacion'))[0]! - c0[0]!).toBeCloseTo(30, 4)
    const c1 = await visor<number[]>(page, 'centroDeSimulacion')
    expect(c1[1]).toBeCloseTo(c0[1]!, 4)
    expect(c1[2]).toBeCloseTo(c0[2]!, 4)
  } finally {
    await a.cerrar()
  }
})

test('M4: una imagen enorme en píxeles (y pocos bytes): «No se puede enseñar» con su tamaño', async ({ page, vigilancia }) => {
  void vigilancia
  const png = Buffer.alloc(33)
  png.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52])
  png.writeUInt32BE(20000, 16)
  png.writeUInt32BE(20000, 20)
  png.set([8, 0, 0, 0, 0], 24)
  const id = (await import('node:crypto')).createHash('sha256').update(png).digest('hex')
  const a = await abrirContraMalo(page, {
    r: copia((r) => {
      aireSim(r).imagenes[0].datos = { id, bytes: png.byteLength }
      r.datos![id] = png
    }),
  })
  try {
    await trasPrimeraImagen(page)
    await pulsarSimulacion(page, 'aire_demo')
    const error = apartado(page).locator('[data-simulacion-error]')
    await expect(error).toContainText('No se puede enseñar')
    await expect(error).toContainText('20\u2009000 × 20\u2009000')
    await expect(page.locator('[data-imagen-simulacion]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('P3: al cerrar la imagen de una simulación se suelta su ImageBitmap', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'aire_demo')
  await expect(page.locator('[data-imagen-simulacion]')).toBeVisible({ timeout: 30_000 })
  const n = await page.evaluate(() => {
    const w = window as any
    w.__guardadas = [...(w.__talosPruebas.imagenesSim ?? [])]
    return w.__guardadas.length as number
  })
  expect(n).toBe(1)
  expect(await page.evaluate(() => (window as any).__guardadas[0].width)).toBe(240)
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-imagen-simulacion]')).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => (window as any).__guardadas.map((b: ImageBitmap) => b.width))).toEqual([0])
})

test('M6: el contorno sin deformar (alambre) se construye solo cuando se enseña', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  expect(await visor<boolean>(page, 'contornoConstruido')).toBe(false)
  await page.locator('[data-hace="deformada"]').click()
  await expect.poll(async () => (await abierta(page))?.exageracion).toBe(200)
  expect(await visor<boolean>(page, 'contornoConstruido')).toBe(false)
  await page.locator('[data-hace="contorno-sin-deformar"]').click()
  await expect.poll(() => visor<boolean>(page, 'contornoConstruido')).toBe(true)
})

// ------------------------------------------------------------------ §9.8: la simulación «tal cual»

type Abierta = { id: string; campo: number; exageracion: number | null; verOriginal: boolean; modo: 'sola' | 'conjunto'; luces: boolean; aristas: boolean }
const abiertaTalCual = (page: Page) => visor<Abierta | null>(page, 'simulacionAbierta')
/** Hacia dónde mira la cámara (de la cámara al objetivo, unitario) y su «arriba». */
async function mirada(page: Page): Promise<{ desde: number[]; arriba: number[] }> {
  const c = await visor<{ posicion: number[]; objetivo: number[] }>(page, 'camaraActual')
  const d = [0, 1, 2].map((i) => c.posicion[i]! - c.objetivo[i]!)
  const n = Math.hypot(...d)
  return { desde: d.map((x) => x / n), arriba: await visor<number[]>(page, 'arribaDeCamara') }
}
/** Píxeles de la flecha (magenta, con o sin luces): cuántos y su centro, en píxeles CSS del lienzo. */
const pixelesMagenta = (page: Page) => page.evaluate(() =>
  (window as any).__talosPruebas.visor.buscarPixeles((r: number, g: number, b: number) => g < 40 && r > 120 && b > 120) as { n: number; x: number; y: number })

test('§9.8 tal cual: al abrir se ve como la enseñó quien simuló: sola, con luces, desde −y, deformada ×300 con su contorno, flecha «10 N», apoyo y aristas', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  expect(await abiertaTalCual(page)).toEqual({ id: 'tapa_tal_cual', campo: 0, exageracion: 300, verOriginal: true, modo: 'sola', luces: true, aristas: true })
  await expect(page.locator('[data-exageracion]')).toHaveText('×300')
  await expect(page.locator('[data-hace="deformada"]')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('[data-hace="contorno-sin-deformar"]')).toHaveAttribute('aria-pressed', 'true')
  // Sola: ningún cuerpo del conjunto se dibuja, ni la lista de piezas.
  expect(await visor<string[]>(page, 'cuerposVisibles')).toEqual([])
  await expect(page.locator('.lista-cuerpos')).toHaveCount(0)
  // La vista de quien simuló: desde −y, con z arriba.
  const m = await mirada(page)
  for (const [i, v] of [0, -1, 0].entries()) expect(m.desde[i]).toBeCloseTo(v, 6)
  for (const [i, v] of [0, 0, 1].entries()) expect(m.arriba[i]).toBeCloseTo(v, 6)
  // El factor de la presentación: 300 × 0,01 mm hacia arriba en x = 20 → la caja pasa de 4 a 7 mm de alto.
  const caja = await visor<{ min: number[]; max: number[] }>(page, 'cajaDeSimulacion')
  expect(caja.max[2]! - caja.min[2]!).toBeCloseTo(7, 2)
  // Arriba, el título; abajo, supuestos, lo que no cubre y qué es cada dibujo.
  await expect(page.locator('[data-titulo-en-visor]')).toContainText('Tensiones en la tapa, como la enseñó quien simuló (sintética)')
  await expect(page.locator('[data-titulo-en-visor]')).toContainText('deformada ×300')
  await expect(page.locator('[data-supuestos-en-visor]')).toContainText('10 N hacia arriba en un borde (supuesto)')
  const leyenda = page.locator('[data-leyenda-sim]')
  await expect(leyenda).toContainText('flecha: fuerza, 10 N hacia arriba en el borde de x = 20 (supuesto)')
  await expect(leyenda).toContainText('negro: zona empotrada, borde x = −20 empotrado (supuesto)')
  await expect(leyenda).toContainText('gris: forma sin deformar')
  await expect(page.locator('[data-etiqueta-carga]')).toHaveText('10 N')
  await expect(page.locator('[data-sin-presentacion]')).toHaveCount(0)
  // La escala, como en la imagen: nombre, unidad, tope y máximo real.
  await expect(page.locator('[data-escala-texto]')).toHaveText('tope 3,5 · máximo real 9,8 MPa')
  // El apoyo se ve: puntos oscuros en el borde empotrado (x = −20), y la flecha: magenta.
  expect((await pixelesMagenta(page)).n).toBeGreaterThan(30)
  const oscuros = await page.evaluate(() => (window as any).__talosPruebas.visor.buscarPixeles((r: number, g: number, b: number) => r < 90 && g < 90 && b < 90))
  expect(oscuros.n).toBeGreaterThan(30)
})

test('§9.8 tal cual: la flecha está en su punto (mutante «flecha en otro punto»): lo magenta cae donde se proyecta la flecha', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  // Lado mayor de la tapa 40 mm → flecha de 12 mm que acaba a 12/9 mm del punto [20, 0, 0], hacia +z: su centro en
  // z = −(12/9 + 6). Se mira con la forma sin deformar (la flecha va en el punto de la malla sin deformar).
  for (const deformada of [true, false]) {
    if (!deformada) await page.locator('[data-hace="deformada"]').click()
    const medio = await visor<{ x: number; y: number }>(page, 'puntoEnPantalla', [20, 0, -(12 / 9 + 6)])
    const punto = await visor<{ x: number; y: number }>(page, 'puntoEnPantalla', [20, 0, 0])
    const p = await pixelesMagenta(page)
    expect(p.n).toBeGreaterThan(30)
    expect(Math.hypot(p.x - medio.x, p.y - medio.y), `centro de lo magenta ${p.x},${p.y}; flecha ${medio.x},${medio.y}`).toBeLessThan(4)
    // Por debajo del punto en la pantalla (z hacia arriba en la vista) y apuntando a él.
    expect(p.y).toBeGreaterThan(punto.y)
    const caja = await page.locator('[data-etiqueta-carga]').boundingBox()
    const lienzo = (await page.locator('canvas.visor-lienzo').boundingBox())!
    expect(Math.abs(caja!.y - lienzo.y - medio.y)).toBeLessThan(60)
  }
})

test('§9.8 tal cual: «color exacto» quita las luces (mutante «sin quitarlas»): el píxel de un vértice es el de la escala; con luces, no', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  // Sin deformada (el contorno) ni aristas (líneas negras justo en los vértices): se mira el color de la cara.
  await page.locator('[data-hace="aristas-de-la-malla"]').click()
  await page.locator('[data-hace="deformada"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.aristas).toBe(false)
  const esperado = colorDeEscala(1.9, Math.fround(0.1), 3.5).map((c) => Math.round(c * 255))
  const distancia = (a: number[]) => Math.max(...[0, 1, 2].map((i) => Math.abs(a[i]! - esperado[i]!)))
  const v = await verticeEnLaMeseta(page)
  const conLuces = await visor<number[]>(page, 'colorEn', v.x, v.y)
  expect(distancia(conLuces), `con luces ${conLuces}, escala ${esperado}`).toBeGreaterThan(15)
  await page.locator('[data-hace="color-exacto"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.luces).toBe(false)
  const exacto = await visor<number[]>(page, 'colorEn', v.x, v.y)
  expect(distancia(exacto), `color exacto ${exacto}, escala ${esperado}`).toBeLessThanOrEqual(3)
  // El valor bajo el ratón sale del dato, con y sin luces.
  const lienzo = (await page.locator('canvas.visor-lienzo').boundingBox())!
  await page.mouse.move(lienzo.x + v.x, lienzo.y + v.y)
  await expect(page.locator('[data-valor-aqui]')).toContainText('1,9 MPa')
  await page.locator('[data-hace="color-exacto"]').click()
  await page.mouse.move(lienzo.x + v.x + 1, lienzo.y + v.y)
  await expect(page.locator('[data-valor-aqui]')).toContainText('1,9 MPa')
})

test('§9.8 tal cual: «ver en el conjunto» la pone en su sitio con lo demás atenuado; «vista de la simulación» la vuelve a enseñar sola desde −y', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const sola = await visor<number[]>(page, 'centroDeSimulacion')
  await page.locator('[data-hace="ver-en-el-conjunto"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.modo).toBe('conjunto')
  expect((await visor<string[]>(page, 'atenuados')).sort()).toEqual(['base', 'motor', 'tornillo_1', 'tornillo_2', 'tornillo_3', 'tornillo_4'])
  expect((await visor<string[]>(page, 'cuerposVisibles')).length).toBeGreaterThan(0)
  // En su sitio: la tapa va subida 24 mm (y girada 180°) en el conjunto.
  const enSitio = await visor<number[]>(page, 'centroDeSimulacion')
  expect(enSitio[2]! - sola[2]!).toBeGreaterThan(15)
  await expect(page.locator('.lista-cuerpos')).toBeVisible()
  // La deformada, el campo y las luces siguen como estaban.
  expect(await abiertaTalCual(page)).toMatchObject({ exageracion: 300, luces: true, campo: 0 })
  await page.locator('[data-hace="vista-de-la-simulacion"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.modo).toBe('sola')
  const m = await mirada(page)
  for (const [i, v] of [0, -1, 0].entries()) expect(m.desde[i]).toBeCloseTo(v, 6)
  expect(await visor<string[]>(page, 'cuerposVisibles')).toEqual([])
})

test('§9.8 tal cual: se puede tocar con la pieza sola (girar, vistas, campo, factor, corte) y «volver» deja el visor exactamente como estaba', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await quieta(page)
  const antes = await foto(page)
  const arribaAntes = await visor<number[]>(page, 'arribaDeCamara')
  await abrirSim(page, 'tapa_tal_cual')
  const h0 = await visor<string>(page, 'huellaDeImagen')
  await visor(page, 'girar', 35)
  await expect.poll(() => visor<string>(page, 'huellaDeImagen')).not.toBe(h0)
  await page.getByRole('button', { name: 'Planta' }).click()
  const planta = await mirada(page)
  expect(planta.desde[2]).toBeCloseTo(1, 3)
  await page.locator('[data-hace="campo-de-simulacion"]', { hasText: 'Desplazamiento' }).click()
  await expect.poll(async () => (await abiertaTalCual(page))?.campo).toBe(1)
  await page.locator('[data-hace="exageracion"]').focus()
  await page.keyboard.press('Home')
  await expect.poll(async () => (await abiertaTalCual(page))?.exageracion).not.toBe(300)
  // Corte por X con la pieza sola: corta la pieza (su caja), no el conjunto que no se ve.
  const px = await visor<{ noFondo: number }>(page, 'contarPixelesNoFondo')
  await page.locator('[data-hace="eje-de-corte"]', { hasText: 'X' }).click()
  await expect.poll(async () => (await visor<{ noFondo: number }>(page, 'contarPixelesNoFondo')).noFondo).toBeLessThan(px.noFondo * 0.8)
  await page.locator('[data-hace="eje-de-corte"]', { hasText: 'X' }).click()
  await page.locator('[data-hace="color-exacto"]').click()
  await page.locator('[data-hace="ver-en-el-conjunto"]').click()
  await page.locator('[data-hace="cerrar-simulacion"]').click()
  await expect.poll(() => abierta(page)).toBeNull()
  expect(await foto(page)).toEqual(antes)
  expect(await visor<number[]>(page, 'arribaDeCamara')).toEqual(arribaAntes)
  await expect(page.locator('[data-etiqueta-carga]')).toHaveCount(0)
  await expect(page.locator('[data-titulo-en-visor]')).toHaveCount(0)
})

test('§9.8 sin presentación: se abre como hasta ahora (en el conjunto, sin luces) y dice «esta simulación no trae cómo enseñarla»', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tensiones')
  await expect(page.locator('[data-sin-presentacion]')).toContainText('esta simulación no trae cómo enseñarla')
  expect(await abiertaTalCual(page)).toMatchObject({ modo: 'conjunto', luces: false, aristas: false })
  await expect(page.locator('[data-hace="color-exacto"]')).toHaveCount(0)
  await expect(page.locator('[data-etiqueta-carga]')).toHaveCount(0)
})

// ------------------------------------------------------------------ segunda revisión de E1p

/**
 * Reescribe un fichero de una simulación en su sitio. No con un renombrado: el vigilante del servidor de pega
 * (`fs.watch` recursivo de Node 22 en Linux) deja de ver un fichero después de que se reemplace así (medido aquí).
 */
function reescribir(ruta: string, bytes: Buffer | string): void {
  writeFileSync(ruta, bytes)
}
/** Lo que dibuja el visor en los apoyos: por cada uno, los puntos (en el sistema de la malla). */
const puntosDibujados = (page: Page) => page.evaluate(() => ((window as any).__talosPruebas.visor.sim?.puntos ?? [])
  .filter((p: any) => p.visible && p.parent)
  .map((p: any) => Array.from(p.geometry.getAttribute('position').array as Float32Array)) as number[][])
/** Desde que se llama, cada 50 ms: si la simulación está abierta y si la flecha dice lo mismo que la leyenda. */
const empezarMuestras = (page: Page) => page.evaluate(() => {
  const w = window as any
  w.__muestras = []
  w.__reloj = setInterval(() => {
    const etiqueta = (document.querySelector('[data-etiqueta-carga]') as HTMLElement | null)?.textContent ?? null
    const leyenda = (document.querySelector('[data-leyenda-sim]') as HTMLElement | null)?.innerText ?? ''
    w.__muestras.push({ abierta: w.__talosPruebas.visor.simulacionAbierta()?.id ?? null, mezcla: etiqueta !== null && !leyenda.includes(`fuerza, ${etiqueta} `) })
  }, 50)
})
const pararMuestras = (page: Page) => page.evaluate(() => {
  const w = window as any
  clearInterval(w.__reloj)
  return w.__muestras as { abierta: string | null; mezcla: boolean }[]
})

test('H1: con la simulación abierta, apoyos, carga y presentación que cambian en disco llegan a la pantalla sin cerrarla', async ({ page, abrir }) => {
  const ab = await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const dir = join(ab.proyecto, 'simulaciones/tapa_tal_cual')
  // Lo que hace la persona antes: gira la pieza y apaga las aristas.
  await visor(page, 'girar', 40)
  await page.locator('[data-hace="aristas-de-la-malla"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.aristas).toBe(false)
  const camara = await visor(page, 'camaraActual')
  await empezarMuestras(page)

  // (a) El apoyo pasa a los 10 últimos vértices (en x = 20, ninguno de antes): se repintan los puntos; la cámara y los
  // botones de la persona se quedan.
  const vertices = new Float32Array(readFileSync(join(dir, 'vertices.f32')).buffer.slice(0))
  const n = vertices.length / 3
  const apoyo = Buffer.alloc(n)
  for (let i = n - 10; i < n; i++) apoyo[i] = 1
  const nuevos = Array.from(vertices.slice((n - 10) * 3))
  reescribir(join(dir, 'empotrado.u8'), apoyo)
  await expect.poll(() => puntosDibujados(page), { timeout: 30_000 }).toEqual([nuevos])
  expect(await visor(page, 'camaraActual')).toEqual(camara)
  expect(await abiertaTalCual(page)).toMatchObject({ aristas: false, exageracion: 300, luces: true, modo: 'sola' })

  // (b) La carga pasa a 20 N: la flecha dice lo mismo que la leyenda; la cámara y los botones se quedan.
  const j = JSON.parse(readFileSync(join(dir, 'simulacion.json'), 'utf8'))
  j.cargas[0].vector = [0, 0, 20]
  j.cargas[0].texto = '20 N hacia arriba en el borde de x = 20 (supuesto)'
  reescribir(join(dir, 'simulacion.json'), JSON.stringify(j, null, 1))
  await expect(page.locator('[data-leyenda-sim]')).toContainText('flecha: fuerza, 20 N hacia arriba en el borde de x = 20 (supuesto)', { timeout: 30_000 })
  await expect(page.locator('[data-etiqueta-carga]')).toHaveText('20 N')
  expect(await visor(page, 'camaraActual')).toEqual(camara)
  expect(await abiertaTalCual(page)).toMatchObject({ aristas: false, exageracion: 300 })

  // (c) La presentación cambia (factor 50, vista desde +x): manda la nueva, como al abrir (D-087).
  j.presentacion.deformada.factor = 50
  j.presentacion.vista = { desde: [1, 0, 0], arriba: [0, 0, 1] }
  reescribir(join(dir, 'simulacion.json'), JSON.stringify(j, null, 1))
  await expect.poll(async () => (await abiertaTalCual(page))?.exageracion, { timeout: 30_000 }).toBe(50)
  expect(await abiertaTalCual(page)).toEqual({ id: 'tapa_tal_cual', campo: 0, exageracion: 50, verOriginal: true, modo: 'sola', luces: true, aristas: true })
  await expect(page.locator('[data-exageracion]')).toHaveText('×50')
  await expect(page.locator('[data-hace="exageracion"]')).toHaveValue('50')
  await expect(page.locator('[data-titulo-en-visor]')).toContainText('deformada ×50')
  const m = await mirada(page)
  for (const [i, v] of [1, 0, 0].entries()) expect(m.desde[i], `la cámara mira desde +x, eje ${i}`).toBeCloseTo(v, 6)
  for (const [i, v] of [0, 0, 1].entries()) expect(m.arriba[i]).toBeCloseTo(v, 6)
  // Lo de antes de este cambio sigue: la carga de 20 N y el apoyo de 10 vértices.
  await expect(page.locator('[data-etiqueta-carga]')).toHaveText('20 N')
  expect(await puntosDibujados(page)).toEqual([nuevos])

  // En ningún momento se cerró, ni hubo dos muestras seguidas con la flecha diciendo otra cosa que la leyenda.
  const muestras = await pararMuestras(page)
  expect(muestras.length).toBeGreaterThan(20)
  expect(muestras.filter((x) => x.abierta !== 'tapa_tal_cual'), 'muestras con la simulación cerrada').toEqual([])
  expect(muestras.some((x, i) => x.mezcla && muestras[i + 1]?.mezcla), 'flecha de antes con leyenda de ahora').toBe(false)

  // (d) El campo de tensiones a la mitad se sigue repintando (como antes de este arreglo).
  const vm = readFileSync(join(dir, 'von_mises.f32'))
  reescribir(join(dir, 'von_mises.f32'), Buffer.from(new Float32Array(new Float32Array(vm.buffer.slice(vm.byteOffset, vm.byteOffset + vm.byteLength)).map((x) => x * 0.5)).buffer))
  await expect(page.locator('[data-escala-texto]')).toHaveText('tope 3,5 · máximo real 4,9 MPa', { timeout: 30_000 })
  await expect.poll(async () => (await abiertaTalCual(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tal_cual')
  expect((await verticeEnLaMeseta(page)).valor).toBeCloseTo(0.95, 5)
})

// H7: lo que vivía con los mutantes de la segunda revisión (B, C, E, G) y el apoyo comprobado por su fichero (A).

const talCual = (r: Respuestas) => r.simulaciones!.banco.simulaciones.find((s: any) => s.id === 'tapa_tal_cual')

/**
 * Lo que dibuja la simulación (cada vértice de la malla, de la flecha y de los puntos de los apoyos) que no se ve:
 * fuera del lienzo o con algo de la página encima (el valor de la carga, que va con la flecha, no tapa). Por cada
 * parte, [no se ven, total].
 */
const loQueNoSeVe = (page: Page) => page.evaluate(() => {
  const v = (window as any).__talosPruebas.visor
  const s = v.sim
  v.raiz.updateMatrixWorld(true)
  v.camara.updateMatrixWorld()
  const lienzo = v.lienzo as HTMLCanvasElement
  const rect = lienzo.getBoundingClientRect()
  const p = new v.camara.position.constructor()
  const cuenta: Record<string, [number, number]> = { malla: [0, 0], flecha: [0, 0], puntos: [0, 0] }
  const mirar = (parte: string, pos: any, m: any) => {
    for (let i = 0; i < pos.count; i++) {
      p.fromBufferAttribute(pos, i).applyMatrix4(m).project(v.camara)
      cuenta[parte]![1]++
      const dentro = Math.abs(p.x) <= 1 && Math.abs(p.y) <= 1
      const el = dentro ? document.elementFromPoint(rect.left + ((p.x + 1) / 2) * rect.width, rect.top + ((1 - p.y) / 2) * rect.height) : null
      if (el !== lienzo && !el?.closest('[data-etiqueta-carga]')) cuenta[parte]![0]++
    }
  }
  mirar('malla', s.geo.getAttribute('position'), s.malla.matrixWorld)
  s.flechas?.traverse((o: any) => { if (o.isMesh) mirar('flecha', o.geometry.getAttribute('position'), o.matrixWorld) })
  for (const q of s.puntos) mirar('puntos', q.geometry.getAttribute('position'), q.matrixWorld)
  return cuenta
})

test('H7 (B y C): la presentación manda el campo (el segundo, desplazamiento) y el «arriba» de su vista (x, no z)', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => {
    const p = talCual(r).presentacion
    p.campo = 'desplazamiento'
    // Lo que va a lo largo de la mirada (0,5 en y) no cuenta: arriba queda +x.
    p.vista = { desde: [0, -1, 0], arriba: [1, 0.5, 0] }
  }) })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tal_cual')
    expect(await abiertaTalCual(page)).toMatchObject({ id: 'tapa_tal_cual', campo: 1, modo: 'sola' })
    await expect(page.locator('[data-hace="campo-de-simulacion"]', { hasText: 'Desplazamiento' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('.escala-sim__nombre')).toHaveText('Desplazamiento')
    const m = await mirada(page)
    for (const [i, v] of [0, -1, 0].entries()) expect(m.desde[i], `desde, eje ${i}`).toBeCloseTo(v, 6)
    for (const [i, v] of [1, 0, 0].entries()) expect(m.arriba[i], `arriba, eje ${i}`).toBeCloseTo(v, 6)
    // En la pantalla: el extremo x = 20 de la tapa, arriba; el x = −20, abajo; los dos a la misma altura de columna.
    const mas = await visor<{ x: number; y: number }>(page, 'puntoEnPantalla', [20, 0, 2])
    const menos = await visor<{ x: number; y: number }>(page, 'puntoEnPantalla', [-20, 0, 2])
    expect(menos.y - mas.y).toBeGreaterThan(100)
    expect(Math.abs(menos.x - mas.x)).toBeLessThan(1)
  } finally {
    await a.cerrar()
  }
})

/**
 * Las luces de pyvista (el «light kit» de VTK 9.7.2, como en render.py), escritas aquí aparte de las del visor:
 * dirección en el sistema de la cámara, intensidad y color.
 */
const LUCES_DE_PYVISTA: [number[], number, number[]][] = [
  [[0, 0, 1], 0.25, [1, 1, 1]],
  [[0.11162, 0.76604, 0.63302], 0.75, [1, 0.97255, 0.90196]],
  [[-0.04494, -0.96593, 0.25489], 0.25, [0.9098, 0.93333, 1]],
  [[0.93969, 0, -0.34202], 0.21429, [1, 1, 1]],
  [[-0.93969, 0, -0.34202], 0.21429, [1, 1, 1]],
]

test('H7 (E): con luces, la cara que se mira de frente sale con el color de la escala por lo que le dan las luces de pyvista', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  // Sin aristas (negras, justo en los vértices) ni deformada (la cara y = −15 queda plana, de frente a la cámara).
  await page.locator('[data-hace="aristas-de-la-malla"]').click()
  await page.locator('[data-hace="deformada"]').click()
  await expect.poll(async () => (await abiertaTalCual(page))?.aristas).toBe(false)
  await expect.poll(async () => (await abiertaTalCual(page))?.exageracion).toBeNull()
  expect((await abiertaTalCual(page))?.luces).toBe(true)
  // La normal de esa cara es la dirección hacia la cámara (z en su sistema): a cada luz le toca su z.
  const k = [0, 1, 2].map((c) => LUCES_DE_PYVISTA.reduce((t, [d, i, col]) => t + i * col[c]! * Math.max(d[2]! / Math.hypot(...d), 0), 0))
  const esperado = colorDeEscala(1.9, Math.fround(0.1), 3.5).map((c, i) => Math.round(Math.min(c * k[i]!, 1) * 255))
  const vs = await visor<{ local: number[]; x: number; y: number }[]>(page, 'verticesVisiblesDeSim', 3000)
  const v = vs.find((p) => p.local[1] === -15 && p.local[2] === 2 && p.local[0]! >= -15 && p.local[0]! <= -10)
  expect(v, 'un vértice de la meseta en el medio de la cara de frente').toBeTruthy()
  const visto = await visor<number[]>(page, 'colorEn', v!.x, v!.y)
  expect(Math.max(...[0, 1, 2].map((i) => Math.abs(visto[i]! - esperado[i]!))), `visto ${visto}, esperado ${esperado}`).toBeLessThanOrEqual(3)
})

test('H7 (G): lo que dibuja la simulación al abrirla cae en el hueco entre el título y las herramientas, centrado en él', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  await page.mouse.move(2, 2)
  const lienzo = (await page.locator('canvas.visor-lienzo').boundingBox())!
  const titulo = (await page.locator('[data-titulo-en-visor]').boundingBox())!
  const abajo = (await page.locator('.sim-abajo').boundingBox())!
  const hueco = { arriba: titulo.y + titulo.height - lienzo.y, abajo: abajo.y - lienzo.y }
  // Hueco de verdad: el título arriba y las herramientas abajo dejan un sitio más bajo que el lienzo y no centrado. Con
  // los supuestos cerrados (A2), lo de abajo mide ~24 px más que lo de arriba: el centro del hueco queda a ~12 px del
  // del lienzo, lejos de los 1,5 px de tolerancia de abajo.
  expect(hueco.arriba).toBeGreaterThan(20)
  expect(lienzo.height - hueco.abajo - hueco.arriba).toBeGreaterThan(20)
  const cuenta = await loQueNoSeVe(page)
  expect(cuenta.malla[1]).toBe(622)
  expect(cuenta.flecha[1]).toBeGreaterThan(0)
  expect(cuenta.puntos[1]).toBeGreaterThan(0)
  expect(cuenta, 'vértices que no se ven, de cada parte').toEqual({ malla: [0, cuenta.malla[1]], flecha: [0, cuenta.flecha[1]], puntos: [0, cuenta.puntos[1]] })
  // El centro de lo que se mira (el objetivo de la cámara) cae en el centro del hueco.
  const centro = await page.evaluate(() => {
    const v = (window as any).__talosPruebas.visor
    v.camara.updateMatrixWorld()
    const p = v.controles.target.clone().project(v.camara)
    return (1 - p.y) / 2 * v.lienzo.getBoundingClientRect().height
  })
  expect(Math.abs(centro - (hueco.arriba + hueco.abajo) / 2), `centro ${centro}, hueco ${hueco.arriba}–${hueco.abajo}`).toBeLessThan(1.5)
})

test('H7 (A): los puntos negros de un apoyo están en los vértices que marca su fichero, y solo en esos', async ({ page, abrir }) => {
  const ab = await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const dir = join(ab.proyecto, 'simulaciones/tapa_tal_cual')
  const vertices = new Float32Array(readFileSync(join(dir, 'vertices.f32')).buffer.slice(0))
  const marca = readFileSync(join(dir, 'empotrado.u8'))
  expect(marca.length).toBe(vertices.length / 3)
  const marcados: number[] = []
  for (let i = 0; i < marca.length; i++) if (marca[i]) marcados.push(...vertices.slice(i * 3, i * 3 + 3))
  // El borde x = −20 empotrado: una cara entera, y ni uno fuera de ella.
  expect(marcados.length).toBeGreaterThan(30)
  expect(marcados.filter((_, i) => i % 3 === 0).every((x) => x === -20)).toBe(true)
  expect(await puntosDibujados(page)).toEqual([marcados])
  const tam = await page.evaluate(() => (window as any).__talosPruebas.visor.sim.puntos.map((p: any) => [p.material.color.getHex(), p.material.size, p.visible]))
  expect(tam).toEqual([[0, 4, true]])
})

test('H5: con factor 1 en la presentación, el deslizador de la deformada está en 1 y, tras moverlo, se puede volver a 1', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia((r) => { talCual(r).presentacion.deformada.factor = 1 }) })
  try {
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tal_cual')
    expect(await abiertaTalCual(page)).toMatchObject({ id: 'tapa_tal_cual', exageracion: 1 })
    const deslizador = page.locator('[data-hace="exageracion"]')
    await expect(deslizador).toHaveValue('1')
    await expect(page.locator('[data-exageracion]')).toHaveText('×1')
    await deslizador.focus()
    await page.keyboard.press('End')
    await expect.poll(async () => (await abiertaTalCual(page))?.exageracion).toBeGreaterThan(100)
    await page.keyboard.press('Home')
    await expect.poll(async () => (await abiertaTalCual(page))?.exageracion).toBe(1)
    await expect(deslizador).toHaveValue('1')
    await expect(page.locator('[data-exageracion]')).toHaveText('×1')
  } finally {
    await a.cerrar()
  }
})

test('H6: con la pieza sola en 1600×960, tras cada vista y «Encuadrar todo», pieza, flecha y puntos caen en el hueco libre', async ({ page, abrir }) => {
  await page.setViewportSize({ width: 1600, height: 960 })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  await page.mouse.move(2, 2)
  const todoSeVe = async (cuando: string) => {
    const c = await loQueNoSeVe(page)
    expect(c.flecha[1] > 0 && c.puntos[1] > 0, cuando).toBe(true)
    expect(c, `${cuando}: vértices que no se ven, de cada parte`).toEqual({ malla: [0, 622], flecha: [0, c.flecha[1]], puntos: [0, c.puntos[1]] })
  }
  await todoSeVe('al abrir')
  for (const b of ['Frente', 'Lado', 'Planta', 'Isométrica']) {
    await page.getByRole('button', { name: b, exact: true }).click()
    await todoSeVe(b)
  }
  await page.locator('[data-hace="encuadrar"]').click()
  await todoSeVe('Encuadrar todo')
  // Girada a mano y «Encuadrar todo»: desde donde se mira, también en el hueco.
  await visor(page, 'girar', 50)
  await page.locator('[data-hace="encuadrar"]').click()
  await todoSeVe('girada y Encuadrar todo')
})

/** Cuánto mide la pieza simulada en pantalla (px CSS): la caja de sus vértices proyectados. */
const tamanoEnPantalla = (page: Page) => page.evaluate(() => {
  const v = (window as any).__talosPruebas.visor
  const s = v.sim
  v.raiz.updateMatrixWorld(true)
  v.camara.updateMatrixWorld()
  const r = (v.lienzo as HTMLCanvasElement).getBoundingClientRect()
  const p = new v.camara.position.constructor()
  const pos = s.geo.getAttribute('position')
  let [x0, x1, y0, y1] = [Infinity, -Infinity, Infinity, -Infinity]
  for (let i = 0; i < pos.count; i++) {
    p.fromBufferAttribute(pos, i).applyMatrix4(s.malla.matrixWorld).project(v.camara)
    const x = ((p.x + 1) / 2) * r.width
    const y = ((1 - p.y) / 2) * r.height
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y)
  }
  return { ancho: Math.round(x1 - x0), alto: Math.round(y1 - y0) }
})

/** Lo que dice el bloque de la «tal cual» en el visor, renglón a renglón: lo mismo que decía siempre (25fbc61). */
const BLOQUE_TAL_CUAL = [
  'En el dibujo: negro: zona empotrada, borde x = −20 empotrado (supuesto) · flecha: fuerza, 10 N hacia arriba en el borde de x = 20 (supuesto) · gris: forma sin deformar',
  'Supuestos: 10 N hacia arriba en un borde (supuesto) · el otro borde, empotrado (supuesto) · PLA macizo e isótropo, E = 3500 MPa (supuesto)',
  'No cubre: Una pieza impresa por capas no es maciza ni isótropa. · La carga y la sujeción son supuestas.',
]
const bloqueDelVisor = (page: Page) => page.locator('.sim-abajo .banda-sim')
const renglones = (page: Page) => bloqueDelVisor(page).evaluate((e) => (e as HTMLElement).innerText.split('\n').map((x) => x.trim()).filter(Boolean))
const libreDelVisor = (page: Page) => page.evaluate(() => { const v = (window as any).__talosPruebas.visor; return v.lienzo.clientHeight - v.marco.arriba - v.marco.abajo as number })

for (const [ancho, alto] of [[1600, 960], [1100, 640]] as const) {
  test(`${ancho}×${alto}: al abrir una simulación, de sus supuestos solo se ve el botón de la barra con sus cuentas; se abren y se cierran con ratón, Intro, espacio y Esc (sin cerrar la simulación), dicen lo mismo que siempre y la pieza no queda bajo un letrero, cerrados ni abiertos, tras cada vista y «Encuadrar todo»`, async ({ page, abrir }) => {
    await page.setViewportSize({ width: ancho, height: alto })
    await abrir(page)
    await trasPrimeraImagen(page)
    await abrirSim(page, 'tapa_tal_cual')
    await page.mouse.move(2, 2)
    const bloque = bloqueDelVisor(page)
    const boton = page.locator('[data-hace="ver-supuestos"]')
    // Al entrar: del bloque no se ve nada; el botón, en la barra de la simulación, dice cuánto hay detrás.
    await expect(bloque).toBeHidden()
    for (const sel of ['[data-leyenda-sim]', '[data-supuestos-en-visor]', '[data-no-cubre-en-visor]']) await expect(page.locator(sel)).toBeHidden()
    await expect(page.locator('.visor-sim [data-hace="ver-supuestos"]')).toBeVisible()
    await expect(boton).toHaveText('Supuestos 3 · No cubre 2')
    await expect(boton).toHaveAttribute('aria-expanded', 'false')
    expect(await boton.getAttribute('aria-controls')).toBe(await bloque.getAttribute('id'))
    // La marca de demostración, sin pulsar nada.
    await expect(page.locator('[data-titulo-simulacion] [data-marca-simulacion]')).toHaveText('demostración')
    const libreCerrado = await libreDelVisor(page)
    const ladoCerrado = Math.max(...Object.values(await tamanoEnPantalla(page)))

    const medidas: Record<string, unknown> = {}
    const nadaTapado = async (cuando: string) => {
      await page.mouse.move(2, 2)
      const c = await loQueNoSeVe(page)
      medidas[cuando] = { ...(await tamanoEnPantalla(page)), noSeVe: c }
      expect(c.malla[0], `${cuando}: vértices de la pieza bajo un letrero`).toBe(0)
      expect(c.flecha[0], `${cuando}: vértices de la flecha bajo un letrero`).toBe(0)
      expect(c.puntos[0], `${cuando}: puntos del apoyo bajo un letrero`).toBe(0)
    }
    const recorrido = async (como: string) => {
      for (const b of ['Frente', 'Lado', 'Planta', 'Isométrica']) {
        await page.getByRole('button', { name: b, exact: true }).click()
        await nadaTapado(`${como}, ${b}`)
      }
      await page.locator('[data-hace="encuadrar"]').click()
      await nadaTapado(`${como}, Encuadrar todo`)
    }
    await nadaTapado('cerrados, al abrir')
    // Con el ratón, recién abierta la simulación: se abren, dicen lo mismo que siempre y el hueco de la pieza se
    // encoge (la cámara encuadra en él): cerrados, la pieza se encuadra más grande que abiertos.
    await boton.click()
    await expect(boton).toHaveAttribute('aria-expanded', 'true')
    await expect(bloque).toBeVisible()
    expect(await renglones(page)).toEqual(BLOQUE_TAL_CUAL)
    await expect.poll(() => libreDelVisor(page)).toBeLessThan(libreCerrado)
    await nadaTapado('abiertos, al pulsar')
    expect(Math.max(...Object.values(await tamanoEnPantalla(page))), 'lado mayor abiertos frente a cerrados').toBeLessThan(ladoCerrado)
    await boton.click()
    await expect.poll(() => libreDelVisor(page)).toBe(libreCerrado)
    await recorrido('cerrados')
    // Tras «Encuadrar todo» con ellos cerrados, se abren: la pieza no queda debajo.
    await boton.click()
    await expect(bloque).toBeVisible()
    await nadaTapado('abiertos tras Encuadrar todo con ellos cerrados')
    await recorrido('abiertos')
    // Tras «Encuadrar todo» con ellos abiertos, se cierran y se vuelven a abrir: la pieza, tampoco debajo.
    await boton.click()
    await expect(bloque).toBeHidden()
    await expect.poll(() => libreDelVisor(page)).toBe(libreCerrado)
    await boton.click()
    await expect(bloque).toBeVisible()
    await nadaTapado('abiertos de nuevo tras Encuadrar todo')
    console.log(`${ancho}×${alto}, supuestos con botón: ${JSON.stringify(medidas)}`)

    // Con el teclado: espacio cierra, Intro abre; el foco se queda en el botón.
    await boton.focus()
    await page.keyboard.press('Space')
    await expect(boton).toHaveAttribute('aria-expanded', 'false')
    await expect(bloque).toBeHidden()
    await page.keyboard.press('Enter')
    await expect(boton).toHaveAttribute('aria-expanded', 'true')
    await expect(boton).toBeFocused()
    // Esc cierra el bloque y no la simulación; con el bloque cerrado, Esc cierra la simulación, como siempre.
    await page.keyboard.press('Escape')
    await expect(boton).toHaveAttribute('aria-expanded', 'false')
    await expect(bloque).toBeHidden()
    expect((await abierta(page))?.id).toBe('tapa_tal_cual')
    await page.keyboard.press('Escape')
    await expect.poll(() => abierta(page)).toBeNull()
  })
}

test('lo que se abre o se cierra a mano se recuerda: cambiar de simulación, o cerrarla y volverla a abrir, no lo reabre ni lo cierra', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirSim(page, 'tapa_tal_cual')
  const boton = page.locator('[data-hace="ver-supuestos"]')
  await expect(boton).toHaveAttribute('aria-expanded', 'false')
  await boton.click()
  await expect(bloqueDelVisor(page)).toBeVisible()
  // Otra simulación (la de la tapa, en su sitio): sigue abierto, con lo de ella.
  await abrirSim(page, 'tapa_tensiones')
  await expect(boton).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('[data-supuestos-en-visor]')).toBeVisible()
  await expect(page.locator('[data-leyenda-sim]')).toHaveCount(0)
  await boton.click()
  await expect(bloqueDelVisor(page)).toBeHidden()
  // De vuelta a la «tal cual»: sigue cerrado.
  await abrirSim(page, 'tapa_tal_cual')
  await expect(boton).toHaveAttribute('aria-expanded', 'false')
  await expect(bloqueDelVisor(page)).toBeHidden()
  // Abierto, se cierra la simulación con «volver al conjunto» y se vuelve a abrir: sigue abierto.
  await boton.click()
  await page.locator('[data-hace="cerrar-simulacion"]').click()
  await expect.poll(() => abierta(page)).toBeNull()
  await abrirSim(page, 'tapa_tal_cual')
  await expect(boton).toHaveAttribute('aria-expanded', 'true')
  await expect(bloqueDelVisor(page)).toBeVisible()
})

test('sin supuestos declarados, el botón lo dice («sin supuestos declarados · No cubre 2») y abierto dice lo de siempre («no declara supuestos.»)', async ({ page, abrir }) => {
  const ab = await abrir(page)
  await trasPrimeraImagen(page)
  const ruta = join(ab.proyecto, 'simulaciones/tapa_tal_cual/simulacion.json')
  const j = JSON.parse(readFileSync(ruta, 'utf8'))
  j.supuestos = []
  reescribir(ruta, JSON.stringify(j, null, 1))
  await abrirSim(page, 'tapa_tal_cual')
  const boton = page.locator('[data-hace="ver-supuestos"]')
  await expect(boton).toHaveText('sin supuestos declarados · No cubre 2', { timeout: 30_000 })
  await boton.click()
  await expect(page.locator('[data-supuestos-en-visor]')).toHaveText('Supuestos: no declara supuestos.')
})

test('el valor bajo el ratón se anuncia una sola vez, en la escala (donde sale el valor), con la frase corta; la barra ya no lo repite', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  for (const id of ['tapa_tal_cual', 'tapa_tensiones']) {
    await abrirSim(page, id)
    await page.mouse.move(2, 2)
    const lienzo = page.locator('.visor__lienzo')
    const dicho = await lienzo.evaluate((e) => ((e as HTMLElement).innerText.match(/rat[oó]n/gi) ?? []).length)
    expect(dicho, `${id}: veces que el visor habla del ratón`).toBe(1)
    await expect(page.locator('[data-valor-aqui]')).toHaveText('El valor sale al pasar el ratón.')
    await expect(page.locator('.visor-sim')).not.toContainText('ratón')
  }
})

test('una simulación que solo trae imagen enseña su bloque de supuestos como siempre, sin botón', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'aire_demo')
  const imagen = page.locator('[data-imagen-simulacion]')
  await expect(imagen).toBeVisible({ timeout: 30_000 })
  await expect(imagen.locator('.banda-sim [data-supuestos-en-visor]')).toBeVisible()
  await expect(imagen.locator('.banda-sim [data-supuestos-en-visor]')).toHaveText('Supuestos: Velocidad de entrada 0,03 m/s (supuesto)')
  await expect(imagen.locator('.banda-sim [data-no-cubre-en-visor]')).toBeVisible()
  await expect(page.locator('[data-hace="ver-supuestos"]')).toHaveCount(0)
})
