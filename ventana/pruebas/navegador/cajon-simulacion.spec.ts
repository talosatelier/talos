// Lo que se lee de una simulación en la columna derecha (F1b): cada número, supuesto y límite en una línea, con las
// palabras de quien simuló, y entero al pulsarlo. Los textos son los de la garra del T-rex, largos como los de verdad,
// puestos en la «tal cual» sintética (que deja cambiar la fuerza).
import type { Page } from '@playwright/test'
import { expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'
import { abrirContraMalo, borrarCarpeta, respuestasBase, type Respuestas } from './malo.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const NUMEROS = [
  { nombre: 'von Mises máximo', valor: 9.843, unidad: 'MPa', nota: 'en (97.546; 0.157; 7) mm, a 0 mm de la carga: si está pegado al empotre o a la zona cargada, el valor depende de la malla y de cómo se reparte la carga supuesta (concentración local)' },
  { nombre: 'von Mises máximo lejos del empotre y de la carga', valor: 3.241, unidad: 'MPa', nota: 'en (95.685; 0.219; 5.096) mm; criterio: > 1 mm del empotre y > 1,5 mm de la zona cargada' },
  { nombre: 'Tetraedros', valor: 56603, unidad: '', nota: null },
]
/** Los de una pieza que no converge, como los escribe «Generar» (`_numeros`): los cuatro avisos y dos notas que no avisan. */
const CON_AVISOS = [
  { nombre: 'WARNING: the highest stress is next to a screw and it goes up with a finer mesh', valor: 48.21, unidad: 'MPa', nota: '×3.1 the maximum stress elsewhere. That number changes with the mesh, but the part does work there: do not settle for the one below' },
  { nombre: 'Maximum stress elsewhere', valor: 15.6, unidad: 'MPa', nota: 'more than 1.5 mm away from screws, loads and sharp corners; it does NOT converge' },
  { nombre: 'Peak next to screws and loads', valor: 61.2, unidad: 'MPa', nota: 'not reliable: they are taken as rigid and the stress there goes up with each mesh' },
  { nombre: 'Peak at sharp corners', valor: 48.21, unidad: 'MPa', nota: 'without a rounding there is no fixed number: it changes with the mesh (here, by 22%)' },
  { nombre: 'Worst section of “Holds”, solid', valor: 12.4, unidad: 'MPa', nota: 'by its formula; not compared here: it is right where the load enters' },
  { nombre: 'Applied torque (no arrow)', valor: 250, unidad: 'N·mm', nota: 'the tightening one' },
]
const AVISOS = ['cambia con la malla', 'NO converge', 'no es de fiar', 'cambia con la malla', null, null]
const SUPUESTOS = [
  'Fuerza: 10 N hacia +z ([0.0, 0.0, 10.0] N), repartida en 47 triángulos a menos de 1.0 mm de la punta (3.161 mm²); por qué: cifra redonda: el peso de un robot de ~1 kg sobre una sola garra, hacia arriba (el suelo empuja la punta) (supuesto)',
  // Cabe en la columna a 1600 y no a 1100.
  'Material: PLA, E de ficha (supuesto)',
  'Malla: tetraedro P2 (cuadrático), 56603 tetraedros de 0.5 mm (gmsh, remallado); valores por vértice: media nodal de la tensión de los tetraedros que tocan el vértice',
]
const NO_CUBRE = [
  'La pieza se calcula maciza e isótropa: una pieza impresa por capas no lo es (más débil entre capas, con perímetros y relleno).',
  'La sujeción es supuesta: empotre perfecto de la raíz; en el pie real la raíz entra con holgura y solo la frena el rozamiento (la retención no está hecha).',
  'Elasticidad lineal: sin contacto, sin pandeo, sin fatiga, sin fluencia del plástico, sin impacto ni temperatura.',
  'Golpes.',
]
const COMPROBACION = 'Two meshes, of 20,000 and 56,603 tetrahedra: the maximum stress changes by 9%. More than 5%: it does NOT converge, the numbers are not reliable.'

let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

const cajon = (page: Page) => page.locator('[data-cajon-simulacion="tapa_tal_cual"]')
const lineas = (page: Page) => cajon(page).locator('[data-clave-linea]')
const botones = (page: Page) => cajon(page).locator('[data-hace="ver-linea-simulacion"]')
const verTodo = (page: Page) => cajon(page).locator('[data-hace="ver-todo-simulacion"]')
const siempre = (page: Page) => cajon(page).locator('[data-siempre-a-la-vista]')
const boton = (page: Page, empieza: string) => cajon(page).getByRole('button', { name: empieza })

async function abrirGarra(page: Page, ancho = 1600, alto = 960, tipo = 'elementos_finitos', numeros: unknown[] = NUMEROS): Promise<{ cerrar: () => Promise<void> }> {
  await page.setViewportSize({ width: ancho, height: alto })
  const r = structuredClone({ ...base, mallas: {}, datos: {} }) as Respuestas
  r.mallas = base.mallas
  r.datos = { ...base.datos }
  const s = r.simulaciones!.banco.simulaciones.find((x: any) => x.id === 'tapa_tal_cual')
  Object.assign(s, { tipo, numeros, supuestos: SUPUESTOS, no_cubre: NO_CUBRE, comprobacion: { texto: COMPROBACION, error_pct: 9 } })
  const a = await abrirContraMalo(page, { r })
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'tapa_tal_cual')
  await expect(page.locator('[data-hace="fuerza-escrita"]')).toBeVisible({ timeout: 30_000 })
  return a
}
async function ponerFuerza(page: Page, f: string): Promise<void> {
  const c = page.locator('[data-hace="fuerza-escrita"]')
  await c.fill(f)
  await c.press('Enter')
  await expect(page.locator('[data-etiqueta-carga]')).toHaveText(`${f} N`)
}
/** Cuántos renglones ocupa cada línea. */
const renglones = (page: Page) => lineas(page).evaluateAll((ls) => ls.map((l) => Math.max(...[...l.querySelectorAll('[data-recortable] > span')].map((s) => new Set([...s.getClientRects()].map((r) => Math.round(r.top))).size))))
/** Si algo se ve de verdad dentro de la lista del apartado (no desplazado fuera ni bajo otra cosa). */
const aLaVista = (page: Page, sel: string) => page.locator(sel).evaluate((e) => {
  const c = e.getBoundingClientRect()
  return [c.top + 2, c.bottom - 2].every((y) => e.contains(document.elementFromPoint(c.left + c.width / 2, y)))
})

/** Lo que no llega a 4,5 de contraste dentro del cajón, o no está; y si lo de siempre no es opaco y del color de su panel. */
const flojosDe = (page: Page, sels: string[]): Promise<string[]> => cajon(page).evaluate((raiz, sels) => {
  const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  const pinta = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data] }
  const lum = (c: number[]) => { const g = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }; return 0.2126 * g(c[0]!) + 0.7152 * g(c[1]!) + 0.0722 * g(c[2]!) }
  const fondoDe = (e: Element) => {
    for (let p: Element | null = e; p; p = p.parentElement) { const c = pinta(getComputedStyle(p).backgroundColor); if (c[3] === 255) return c }
    return [255, 0, 255, 255]
  }
  const malos: string[] = []
  for (const s of sels) {
    const es = [...raiz.querySelectorAll(s)]
    if (es.length === 0) malos.push(`${s}: no está`)
    for (const e of es) {
      const [x, y] = [lum(pinta(getComputedStyle(e).color)), lum(fondoDe(e))].sort((p, q) => q - p)
      const r = (x! + 0.05) / (y! + 0.05)
      if (r < 4.5) malos.push(`${s}: ${r.toFixed(2)}`)
    }
  }
  // Lo de siempre, opaco y del color del panel en que está.
  const fijo = raiz.querySelector('[data-siempre-a-la-vista]')!
  const suyo = pinta(getComputedStyle(fijo).backgroundColor)
  if (suyo[3] !== 255 || suyo.join() !== fondoDe(raiz).join()) malos.push(`fondo de lo de siempre: ${suyo} sobre ${fondoDe(raiz)}`)
  return malos
}, sels)

test('al abrirla, cada número, supuesto y límite es una línea; el texto es el de quien simuló, entero en la página; lo que cabe no se pulsa; la comprobación va entera', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirGarra(page)
  try {
    await expect(lineas(page)).toHaveCount(10)
    expect(await renglones(page)).toEqual(Array(10).fill(1))
    // Los números, con su nombre y su valor en la línea; su nota, no.
    const n = cajon(page).locator('[data-numero]')
    await expect(n.first().locator('.linea-sim')).toHaveText('von Mises máximo9,843 MPa')
    for (const v of await n.locator('.linea-sim__valor').all()) expect(await v.evaluate((e) => e.scrollWidth <= e.clientWidth), 'el valor no se recorta').toBe(true)
    for (const p of await n.locator('p').all()) await expect(p).toBeHidden()
    // Nada perdido ni cambiado: el texto de cada línea es el que mandó el servicio.
    expect(await cajon(page).locator('[data-supuestos] li').allTextContents()).toEqual(SUPUESTOS)
    expect(await cajon(page).locator('[data-no-cubre-simulacion] li').allTextContents()).toEqual(NO_CUBRE)
    expect(await n.locator('p').allTextContents()).toEqual(NUMEROS.filter((x) => x.nota).map((x) => x.nota))
    // Se pulsa lo que tiene más que enseñar, y nada más.
    await expect(botones(page)).toHaveCount(2 + 2 + 3)
    for (const t of ['Tetraedros', 'Material: PLA, E de ficha (supuesto)', 'Golpes.']) await expect(lineas(page).filter({ hasText: t }).first().locator('button')).toHaveCount(0)
    await expect(cajon(page).locator('[data-comprobacion]')).toContainText(COMPROBACION)
    await expect(cajon(page).locator('[data-comprobacion]')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('se abre y se cierra con el ratón, con Intro y con espacio, y lo dice a un lector de pantalla; «Ver todo» abre lo que falte y pasa a «Plegar todo»', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirGarra(page)
  try {
    const num = boton(page, 'von Mises máximo 9,843 MPa')
    const nota = cajon(page).locator(`[id="${await num.getAttribute('aria-controls')}"]`)
    await expect(num).toHaveAttribute('aria-expanded', 'false')
    await num.click()
    await expect(num).toHaveAttribute('aria-expanded', 'true')
    await expect(nota).toBeVisible()
    await expect(nota).toHaveText(NUMEROS[0]!.nota!)
    await num.click()
    await expect(nota).toBeHidden()
    // Un supuesto se llama como su texto entero, plegado o no.
    const sup = cajon(page).getByRole('button', { name: SUPUESTOS[0], exact: true })
    await sup.focus()
    await page.keyboard.press('Enter')
    await expect(sup).toHaveAttribute('aria-expanded', 'true')
    expect((await renglones(page))[3]).toBeGreaterThan(2)
    await expect(sup).toBeFocused()
    await page.keyboard.press('Space')
    await expect(sup).toHaveAttribute('aria-expanded', 'false')
    expect((await renglones(page))[3]).toBe(1)
    // Con una ya abierta, «Ver todo» abre las demás; y al revés.
    await sup.press('Enter')
    await expect(verTodo(page)).toHaveText('Ver todo')
    await verTodo(page).press('Enter')
    await expect(verTodo(page)).toHaveText('Plegar todo')
    await expect(cajon(page).locator('[aria-expanded="false"]')).toHaveCount(0)
    for (const p of await cajon(page).locator('[data-numero] p').all()) await expect(p).toBeVisible()
    for (const t of await cajon(page).locator('[data-recortable]').all()) expect(await t.evaluate((e) => e.scrollWidth <= e.clientWidth), 'abierto, nada recortado').toBe(true)
    // Cerrando una vuelve a haber algo que ver; abriéndola a mano, ya no.
    await sup.click()
    await expect(verTodo(page)).toHaveText('Ver todo')
    await sup.click()
    await expect(verTodo(page)).toHaveText('Plegar todo')
    await verTodo(page).click()
    await expect(cajon(page).locator('[aria-expanded="true"]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

for (const [ancho, alto] of [[1600, 960], [1100, 640]] as const) {
  test(`sin pulsar nada, y al desplazar el cajón, se ve que es una demostración, que está reescalada y cuántos supuestos y límites hay; lo abierto se queda al cambiar la fuerza (${ancho}×${alto})`, async ({ page, vigilancia }) => {
    void vigilancia
    const a = await abrirGarra(page, ancho, alto)
    try {
      const SIEMPRE = '[data-siempre-a-la-vista]'
      expect(await aLaVista(page, SIEMPRE), 'recién abierta').toBe(true)
      await expect(siempre(page)).toContainText('Demostración: no es una prueba.')
      await expect(siempre(page).locator('[data-cuentas-simulacion]')).toHaveText('Supuestos 3 · No cubre 4')
      await expect(siempre(page).locator('[data-del-calculo-original]')).toHaveCount(0)
      const num = boton(page, 'von Mises máximo 9,843 MPa')
      await num.click()
      const abiertas = () => cajon(page).locator('[data-abierta="true"]').evaluateAll((ls) => ls.map((l) => (l as HTMLElement).dataset.claveLinea))
      expect(await abiertas()).toEqual(['numero-0'])
      await boton(page, 'La sujeción es supuesta').click()
      for (const f of ['20', '35', '10']) {
        await ponerFuerza(page, f)
        expect(await abiertas(), `a ${f} N`).toEqual(['numero-0', 'no-cubre-1'])
        await expect(siempre(page).locator('[data-del-calculo-original]')).toHaveText(f === '10' ? [] : [`Reescalado a ${f} N. Lo que sigue es del cálculo original, a 10 N.`])
        // Los números siguen siendo los de quien simuló.
        await expect(num).toBeAttached()
      }
      await ponerFuerza(page, '20')
      await verTodo(page).click()
      const lista = page.locator('.apartado-fijo__lista')
      const recorrido = await lista.evaluate((e) => e.scrollHeight - e.clientHeight)
      expect(recorrido).toBeGreaterThan(300)
      for (const parte of [0.25, 0.5, 0.9]) {
        await lista.evaluate((e, y) => { e.scrollTop = y }, recorrido * parte)
        expect(await aLaVista(page, SIEMPRE), `desplazado al ${parte * 100} %`).toBe(true)
      }
      // Volviendo hacia arriba con el teclado, la línea a la que se llega no queda debajo de lo de siempre.
      await page.locator('[data-clave-linea="supuesto-2"] button').focus()
      for (const clave of ['supuesto-1', 'supuesto-0', 'numero-1', 'numero-0']) {
        if ((await page.locator(`[data-clave-linea="${clave}"] button`).count()) === 0) continue
        await page.keyboard.press('Shift+Tab')
        expect(await page.locator(`[data-clave-linea="${clave}"] button`).evaluate((e) => e === document.activeElement && e.getBoundingClientRect().top >= document.querySelector('[data-siempre-a-la-vista]')!.getBoundingClientRect().bottom - 0.5), clave).toBe(true)
      }
      // Se olvida al cerrarla.
      await page.keyboard.press('Escape')
      await expect(cajon(page)).toHaveCount(0)
      await pulsarSimulacion(page, 'tapa_tal_cual')
      expect(await abiertas()).toEqual([])
    } finally {
      await a.cerrar()
    }
  })
}

test('al abrir una de las de abajo en una ventana baja, su fila sube: lo de siempre y sus números quedan a la vista', async ({ page, vigilancia }) => {
  void vigilancia
  // La última de las cinco filas.
  const a = await abrirGarra(page, 1100, 640, 'vibracion')
  try {
    const [lista, fila] = await page.evaluate(() => ['.apartado-fijo__lista', 'button[data-simulacion="tapa_tal_cual"]'].map((s) => document.querySelector(s)!.getBoundingClientRect().top))
    expect(Math.abs(fila! - lista!)).toBeLessThan(6)
    expect(await aLaVista(page, '[data-siempre-a-la-vista]')).toBe(true)
    for (const i of [0, 1, 2]) expect(await aLaVista(page, `[data-clave-linea="numero-${i}"]`), `número ${i}`).toBe(true)
  } finally {
    await a.cerrar()
  }
})

test('con la fuerza cambiada, la marca «demostración» del visor se ve entera: se recorta el título', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirGarra(page)
  try {
    await ponerFuerza(page, '20')
    await expect(page.locator('[data-marca-reescalado]')).toBeVisible()
    const [marca, caja] = await page.evaluate(() => ['[data-titulo-simulacion] [data-marca-simulacion]', '.visor__titulo'].map((s) => document.querySelector(s)!.getBoundingClientRect().right))
    expect(marca).toBeLessThanOrEqual(caja!)
  } finally {
    await a.cerrar()
  }
})

test('al cambiar el ancho de la ventana o el tamaño de la letra se vuelve a mirar qué cabe; en los cuatro estilos, en claro y en oscuro, se lee a 4,5 y lo de siempre tapa lo que pasa por debajo', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(240_000)
  await ponerPuenteFalso(page, { ajustes: null })
  const a = await abrirGarra(page)
  try {
    const recortadoSinBoton = () => lineas(page).evaluateAll((ls) => ls.filter((l) => !l.querySelector('button') && [...l.querySelectorAll('[data-recortable]')].some((e) => e.scrollWidth > e.clientWidth)).length)
    const hoja = page.getByRole('dialog', { name: 'Ajustes' })
    const elegir = (que: string, valor: string) => hoja.locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
    const material = lineas(page).filter({ hasText: 'Material: PLA' }).locator('button')
    await expect(material).toHaveCount(0)
    await page.setViewportSize({ width: 1100, height: 640 })
    await expect(material).toHaveCount(1)
    expect(await recortadoSinBoton()).toBe(0)
    await page.setViewportSize({ width: 1600, height: 960 })
    await expect(material).toHaveCount(0)
    await page.locator('[data-hace="abrir-ajustes"]').click()
    await elegir('elegir-letra', 'grande')
    await expect.poll(recortadoSinBoton).toBe(0)
    await elegir('elegir-letra', 'normal')
    await page.keyboard.press('Escape')
    await ponerFuerza(page, '20')
    await boton(page, 'von Mises máximo 9,843 MPa').click()
    const flojos: string[] = []
    await page.locator('[data-hace="abrir-ajustes"]').click()
    for (const tema of ['claro', 'oscuro']) {
      await elegir('elegir-tema', tema)
      for (const estilo of ['hoy', 'marco', 'piezas', 'mesa']) {
        await elegir('elegir-estilo', estilo)
        await page.evaluate(() => Promise.all(document.getAnimations().filter((x) => x instanceof CSSTransition).map((x) => x.finished.catch(() => undefined))))
        for (const f of await flojosDe(page, ['.linea-sim__texto', '.linea-sim__valor', '.linea-sim__detalle', '[data-cuentas-simulacion]', '[data-hace="ver-todo-simulacion"]', '[data-siempre-a-la-vista] .texto-3', '[data-del-calculo-original]'])) flojos.push(`${tema} · ${estilo} · ${f}`)
      }
    }
    expect(flojos).toEqual([])
  } finally {
    await a.cerrar()
  }
})

for (const [ancho, alto] of [[1600, 960], [1100, 640]] as const) {
  test(`si la nota de un número dice que no vale, eso se ve sin pulsar, en ámbar y debajo; «WARNING:» no se recorta; las demás notas siguen plegadas (${ancho}×${alto}, claro y oscuro)`, async ({ page, vigilancia }) => {
    void vigilancia
    test.setTimeout(240_000)
    await ponerPuenteFalso(page, { ajustes: null })
    const a = await abrirGarra(page, ancho, alto, 'elementos_finitos', CON_AVISOS)
    try {
      const n = cajon(page).locator('[data-numero]')
      const hoja = page.getByRole('dialog', { name: 'Ajustes' })
      for (const tema of ['claro', 'oscuro']) {
        await page.locator('[data-hace="abrir-ajustes"]').click()
        await hoja.locator(`[data-hace="elegir-tema"][data-valor="${tema}"]`).click()
        await page.keyboard.press('Escape')
        await expect(hoja).toHaveCount(0)
        await page.evaluate(() => Promise.all(document.getAnimations().filter((x) => x instanceof CSSTransition).map((x) => x.finished.catch(() => undefined))))
        await expect(n).toHaveCount(AVISOS.length)
        for (const [i, dice] of AVISOS.entries()) {
          const fila = n.nth(i)
          const aviso = fila.locator('[data-aviso-numero]')
          await expect(fila.locator('.linea-sim__detalle'), `${tema}: la nota ${i}, plegada`).toBeHidden()
          if (dice === null) { await expect(aviso).toHaveCount(0); continue }
          await aviso.evaluate((e) => e.scrollIntoView({ block: 'nearest' }))
          await expect(aviso).toHaveText(dice)
          expect(await aLaVista(page, `[data-clave-linea="numero-${i}"] [data-aviso-numero]`), `${tema}: el aviso ${i} se ve`).toBe(true)
          const m = await aviso.evaluate((e) => {
            const c = document.createElement('canvas').getContext('2d')!
            c.fillStyle = getComputedStyle(e).color
            c.fillRect(0, 0, 1, 1)
            return { color: [...c.getImageData(0, 0, 1, 1).data], renglones: e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight), debajo: e.getBoundingClientRect().top >= e.closest('li')!.querySelector('.linea-sim')!.getBoundingClientRect().bottom - 0.5 }
          })
          expect(m.color[0]! > m.color[1]! && m.color[1]! > m.color[2]! && m.color[0]! - m.color[2]! > 60, `${tema}: ámbar, ${m.color}`).toBe(true)
          expect(m.renglones, 'corta: un renglón').toBeLessThan(1.6)
          expect(m.debajo).toBe(true)
          // Un lector de pantalla lo dice al llegar al número, sin abrirlo.
          await expect(fila.locator('button')).toHaveAccessibleDescription(dice)
        }
        expect(await flojosDe(page, ['[data-aviso-numero]'])).toEqual([])
        // El nombre que avisa se lee entero; el de los demás sigue en una línea.
        const ojo = n.first().locator('.linea-sim__texto')
        await expect(ojo).toHaveText(CON_AVISOS[0]!.nombre)
        expect(await ojo.evaluate((e) => { const r = document.createRange(); r.selectNodeContents(e); const c = e.getBoundingClientRect(); return [...r.getClientRects()].every((x) => x.right <= c.right + 0.5 && x.bottom <= c.bottom + 2) && e.scrollWidth <= e.clientWidth && getComputedStyle(e).whiteSpace === 'normal' }), `${tema}: «WARNING:» entero`).toBe(true)
        expect((await renglones(page)).every((r) => r === 1)).toBe(true)
      }
      // La nota entera, al pulsarla; el aviso no se quita.
      const b = n.nth(2).locator('button')
      await b.click()
      await expect(n.nth(2).locator('.linea-sim__detalle')).toHaveText(CON_AVISOS[2]!.nota)
      await expect(n.nth(2).locator('[data-aviso-numero]')).toBeVisible()
    } finally {
      await a.cerrar()
    }
  })
}
