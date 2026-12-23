// El apartado «Simulaciones», fijo en la columna derecha, y lo que se puede hacer en cada fila con el generador (de pega,
// pruebas/puente-simulaciones-pega.ts). Lo que hace el programa de verdad con esto, en pruebas/electron/simular.spec.ts.
import type { Locator, Page } from '@playwright/test'
import { desplegarSimulaciones, expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto, dosAgentes, ORDEN } from './como-el-boceto.ts'
import { contarVisibles } from './contar.ts'
import { abrirContraMalo, borrarCarpeta, respuestasBase, type Respuestas } from './malo.ts'
import { permiso, ponerPuenteAgentes } from './puente-agentes.ts'
import { pegaSim, ponerPuenteSimulaciones } from './puente-simulaciones.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

const copia = (cambia: (r: Respuestas) => void = () => undefined): Respuestas => {
  const r = structuredClone({ ...base, mallas: {}, datos: {} }) as Respuestas
  r.mallas = base.mallas
  r.datos = { ...base.datos }
  cambia(r)
  return r
}
const sims = (r: Respuestas) => r.simulaciones!.banco.simulaciones as any[]
const apartado = (page: Page) => page.locator('[data-apartado="simulaciones"]')
const linea = (page: Page, pieza: string) => apartado(page).locator(`[data-linea="elementos_finitos"][data-pieza="${pieza}"]`)
const elegir = async (page: Page, pieza: string) => {
  const cab = page.locator('.lista-cuerpos__cabecera')
  if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
  await page.getByLabel('Piezas del conjunto').locator(`[data-cuerpo="${pieza}"]`).click()
}
/** Lo que se lee al poner el ratón encima de verdad: el `title` de lo que hay debajo (un botón apagado no se entera). */
async function porque(page: Page, boton: Locator): Promise<string | null> {
  const c = (await boton.boundingBox())!
  return page.evaluate(([x, y]) => (document.elementFromPoint(x!, y!)?.closest('[title]') as HTMLElement | null)?.title ?? null, [c.x + c.width / 2, c.y + c.height / 2])
}
const NOMBRES = ['Tensiones', 'Fluidos', 'Calor', 'Movimiento', 'Vibración']

/** Está, entre las pruebas y las notas, con su cabecera a la vista entera y sin taparse con nadie. */
async function enSuSitio(page: Page, caso: string): Promise<void> {
  await expect(apartado(page), caso).toBeVisible()
  const c = await page.evaluate(() => {
    const caja = (s: string) => document.querySelector(s)!.getBoundingClientRect()
    const ap = document.querySelector('[data-apartado="simulaciones"]')!
    const cab = ap.querySelector('.seccion__cabecera')!.getBoundingClientRect()
    const notas = caja('[data-apartado="notas"]')
    const arriba = ap.previousElementSibling!.getBoundingClientRect()
    const debajo = document.elementFromPoint(cab.x + 30, cab.y + cab.height / 2)
    return { arriba: arriba.bottom, alto: arriba.height, cab: [cab.top, cab.bottom], ap: [caja('[data-apartado="simulaciones"]').top, caja('[data-apartado="simulaciones"]').bottom], notas: [notas.top, notas.bottom], pie: caja('.barra-estado').top, suya: ap.contains(debajo) }
  })
  expect(c.arriba, `${caso}: debajo de las pruebas`).toBeLessThanOrEqual(c.ap[0]! + 1)
  expect(c.alto, `${caso}: las pruebas tienen sitio`).toBeGreaterThan(100)
  expect(c.cab[0]! >= c.ap[0]! && c.cab[1]! <= c.ap[1]!, `${caso}: cabecera entera`).toBe(true)
  expect(c.suya, `${caso}: nada tapa la cabecera`).toBe(true)
  expect(c.ap[1]!, `${caso}: encima de las notas`).toBeLessThanOrEqual(c.notas[0]! + 1)
  expect(c.notas[1]!, `${caso}: las notas caben`).toBeLessThanOrEqual(c.pie + 1)
}

for (const [ancho, alto] of [[1440, 900], [1100, 640]] as const) {
  test(`Simulaciones no se va nunca: con muchas pruebas, desplazadas, con una abierta, con un resultado, sin simulaciones, sin conjunto y con el servicio caído (${ancho}×${alto})`, async ({ page, vigilancia }) => {
    vigilancia.permitidos.push(/status of 404/, /ERR_CONNECTION_REFUSED|Failed to load|ERR_/)
    test.setTimeout(120_000)
    await page.setViewportSize({ width: ancho, height: alto })
    const a = await abrirContraMalo(page, {
      r: copia((r) => {
        const l = r.recibos.banco.recibos as any[]
        for (let i = 0; i < 40; i++) l.push({ ...structuredClone(l[0]), id: i.toString(16).padStart(64, 'b'), orden: `prueba_${i}`, ruta: `recibos/x${i}.json` })
      }),
    })
    let cerrado = false
    try {
      await trasPrimeraImagen(page)
      await enSuSitio(page, 'con muchas pruebas')
      const cuerpo = page.locator('.panel--derecha > .panel__cuerpo')
      await cuerpo.evaluate((e) => { e.scrollTop = e.scrollHeight })
      expect(await cuerpo.evaluate((e) => e.scrollTop), 'las pruebas se desplazan').toBeGreaterThan(300)
      await enSuSitio(page, 'con las pruebas al final')
      await desplegarSimulaciones(page)
      await page.locator('button[data-simulacion="tapa_tensiones"]').click()
      await expect(page.locator('[data-cajon-simulacion]')).toBeAttached()
      const lista = apartado(page).locator('.apartado-fijo__lista')
      await lista.evaluate((e) => { e.scrollTop = e.scrollHeight })
      expect(await lista.evaluate((e) => e.scrollTop), 'lo abierto se desplaza por dentro').toBeGreaterThan(50)
      await enSuSitio(page, 'con una abierta y desplazada')
      await page.keyboard.press('Escape')
      await page.locator('.panel--derecha button[data-orden="encaja"]').first().click()
      await expect(page.locator('[data-recibo-abierto]')).toBeVisible()
      await enSuSitio(page, 'con un resultado abierto')
      await page.locator('[data-volver]').click()
      a.malo.esc.r = copia((r) => { r.simulaciones!.banco = { ...r.simulaciones!.banco, simulaciones: [], avisos: [] } })
      a.malo.emitir()
      await expect(apartado(page).locator('[data-accion="no_se_puede"]')).toHaveCount(5)
      await expect(apartado(page).locator('[data-linea] .fila__texto')).toHaveText(NOMBRES)
      await enSuSitio(page, 'sin ninguna hecha')
      a.malo.esc.r = copia((r) => { r.proyecto.conjuntos = [] })
      a.malo.emitir()
      await expect(apartado(page).locator('[role="tooltip"]').first()).toHaveText('Ahora no se puede: este proyecto no tiene ningún conjunto.')
      await enSuSitio(page, 'sin conjunto')
      cerrado = true
      await a.malo.cerrar()
      await expect(page.locator('[data-servicio="caido"]')).toBeVisible({ timeout: 30_000 })
      await enSuSitio(page, 'con el servicio caído')
    } finally {
      await (cerrado ? page.close() : a.cerrar())
    }
  })
}

test('sin proyecto o sin servicio, el apartado también está y dice por qué', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    for (const [codigo, dice] of [['sin_proyecto', 'Ahora no se puede: abre un proyecto primero.'], ['no_arranca', 'Ahora no se puede: no hay servicio que diga qué está hecho.']] as const) {
      await page.goto(`${page.url().split('#')[0]}#sin-servicio=${codigo}`)
      await expect(page.locator(`[data-sin-servicio="${codigo}"]`)).toBeVisible()
      await expect(apartado(page).locator('[data-linea] .fila__texto')).toHaveText(NOMBRES)
      await expect(apartado(page).locator('[role="tooltip"]').first()).toHaveText(dice)
      await enSuSitio(page, codigo)
    }
  } finally {
    await a.cerrar()
  }
})

test('si se cae la columna de pruebas o algo de las simulaciones, lo demás sigue', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/failure caused by the test/)
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await page.evaluate(() => { (window as any).__talosRomper = 'la columna de pruebas' })
    a.malo.emitir()
    await expect(page.locator('[data-zona-caida="la columna de pruebas"]')).toBeVisible()
    await enSuSitio(page, 'con las pruebas caídas')
  } finally {
    await a.cerrar()
  }
})

test('con una pieza elegida: «Generar» si no está hecha; la fase y «Parar»; si falla, «Reintentar» y el motivo al pulsar', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco = { ...r.simulaciones!.banco, simulaciones: [] } }) })
  try {
    await trasPrimeraImagen(page)
    await elegir(page, 'base')
    const t = linea(page, 'base')
    await expect(apartado(page).locator('[data-hace="generar-simulacion"]')).toHaveText(Array(5).fill('Generar'))
    // Doble pulsación: se pide una vez.
    await t.locator('[data-hace="generar-simulacion"]').dblclick()
    expect(await pegaSim(page, (p) => p.pedidas)).toEqual([{ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'base' }])
    await expect(t.locator('[data-fase]'), 'el segundo clic cae en «Parar», que sale en el mismo sitio: no para').toHaveText('preparando')
    expect(await pegaSim(page, (p) => p.canceladas)).toBe(0)
    await pegaSim(page, (p) => { p.poner({ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'base', fase: 'mallando', hecho: 2, total: 5 }) })
    await expect(t.locator('[data-fase]')).toHaveText('mallando 2/5')
    // Mientras, las demás esperan y dicen por qué; no se esconden.
    const calor = apartado(page).locator('[data-linea="calor"] [data-hace="generar-simulacion"]')
    await expect(calor).toBeDisabled()
    expect(await porque(page, calor)).toBe('Espera a que acabe la de ahora, o párala.')
    // Con otra pieza elegida se sigue viendo y se puede parar.
    await page.keyboard.press('Escape')
    await elegir(page, 'tapa')
    await expect(apartado(page).locator('[data-fase]')).toHaveText('base · mallando 2/5')
    await page.waitForTimeout(500) // «Parar» no atiende a un segundo clic de «Generar» (400 ms)
    await apartado(page).getByRole('button', { name: 'Parar Tensiones de base' }).click()
    expect(await pegaSim(page, (p) => p.canceladas)).toBe(1)
    await expect(apartado(page).locator('[data-fase]')).toHaveCount(0)
    await pegaSim(page, (p) => { p.poner(null, { tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'tapa', texto: 'Primero pasa «Se sostiene» <b>ya</b>.' }) })
    const s = linea(page, 'tapa')
    await expect(s.locator('[data-hace="reintentar-generar"]')).toHaveText('Reintentar')
    await expect(page.locator('[data-motivo-simulacion]')).toHaveCount(0)
    await s.locator('[data-hace="ver-motivo-simulacion"]').click()
    await expect(page.locator('[data-motivo-simulacion]')).toHaveText('No se pudo generar: Primero pasa «Se sostiene» <b>ya</b>.')
    await page.waitForTimeout(500)
    await s.locator('[data-hace="reintentar-generar"]').click()
    expect((await pegaSim(page, (p) => p.pedidas)).at(-1)).toEqual({ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'tapa' })
  } finally {
    await a.cerrar()
  }
})

test('si la pieza ha cambiado, «Regenerar» en ámbar, y la de antes se puede abrir aparte; hecha y al día, su fecha y sin botón', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco.simulaciones = sims(r).filter((s) => s.id !== 'tapa_tal_cual') }) })
  try {
    await trasPrimeraImagen(page)
    await elegir(page, 'tapa')
    const t = linea(page, 'tapa')
    await expect(t.locator('[data-fecha-sim]')).toHaveText('4-12-2026')
    await expect(t.getByRole('button')).toHaveCount(1)
    sims(a.malo.esc.r).find((s) => s.id === 'tapa_tensiones').al_dia = false
    a.malo.emitir()
    const b = t.locator('[data-hace="regenerar-simulacion"]')
    await expect(b).toHaveText('Regenerar')
    await expect(b).toHaveClass(/boton--mirar/)
    // Dos controles distintos, también con el teclado: abrir no regenera y regenerar no abre.
    await t.locator('button[data-simulacion="tapa_tensiones"]').focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('[data-titulo-simulacion]')).toBeVisible({ timeout: 30_000 })
    await expect(page.locator('.visor__cabecera [data-marca-simulacion]')).toHaveText('la pieza ha cambiado')
    expect(await pegaSim(page, (p) => p.pedidas)).toEqual([])
    await page.keyboard.press('Tab')
    await expect(b).toBeFocused()
    await page.keyboard.press('Space')
    await page.keyboard.press('Space')
    expect(await pegaSim(page, (p) => p.canceladas)).toBe(0)
    expect(await pegaSim(page, (p) => p.pedidas)).toEqual([{ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'tapa' }])
    await expect(page.locator('[data-titulo-simulacion]'), 'la de antes sigue a la vista mientras').toBeVisible()
    // Al acabar, se vuelve a leer el proyecto sin esperar al aviso del servicio.
    sims(a.malo.esc.r).find((s) => s.id === 'tapa_tensiones').al_dia = true
    await pegaSim(page, (p) => { p.poner(null) })
    await expect(t.locator('[data-fecha-sim]')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('con el conjunto elegido, Tensiones se despliega por piezas; los demás se piden del conjunto entero', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    const g = apartado(page).locator('[data-tipo="elementos_finitos"]')
    await expect(g.locator('[data-hechas]')).toHaveText('1 de 3')
    await g.click()
    await expect(apartado(page).locator('[data-linea="elementos_finitos"][data-accion]')).toHaveCount(4)
    await linea(page, 'soporte').locator('[data-hace="generar-simulacion"]').click()
    expect(await pegaSim(page, (p) => p.pedidas.at(-1))).toEqual({ tipo: 'elementos_finitos', conjunto: 'banco', pieza: 'soporte' })
    // Plegado sigue diciendo por dónde va y cómo pararlo.
    await g.click()
    await expect(apartado(page).locator('[data-fase]')).toHaveText('soporte · preparando')
    await page.waitForTimeout(500)
    await apartado(page).locator('[data-hace="parar-simulacion"]').click()
    await page.waitForTimeout(500)
    await apartado(page).locator('[data-linea="vibracion"] [data-hace="generar-simulacion"]').click()
    expect(await pegaSim(page, (p) => p.pedidas.at(-1))).toEqual({ tipo: 'vibracion', conjunto: 'banco', pieza: null })
  } finally {
    await a.cerrar()
  }
})

const grupo = (page: Page) => apartado(page).locator('.sim-linea:has([data-tipo="elementos_finitos"])')
const pedir = (page: Page) => pegaSim(page, (p) => p.pedidas.map((x) => x.pieza))
const va = (page: Page, pieza: string, hecho: number) => pegaSim(page, (p, [z, n]) => { p.poner({ tipo: 'elementos_finitos', conjunto: 'banco', pieza: z, fase: 'mallando', hecho: n, total: 5 }) }, [pieza, hecho] as [string, number])
const acaba = (page: Page) => pegaSim(page, (p) => { p.poner(null) })
const hecha = (pieza: string, al_dia: boolean) => ({ ...structuredClone(sims(base).find((s) => s.id === 'tapa_tensiones')), id: `${pieza}_x`, pieza, al_dia })

test('lo que se ha desplegado sigue desplegado aunque una lectura de la lista falle', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/500/, /Failed to load/)
  await ponerPuenteSimulaciones(page)
  let falla = false
  const a = await abrirContraMalo(page, { r: copia(), gancho: (u, _res, json) => {
    if (!falla || u.pathname !== '/api/v1/simulaciones') return false
    json({ formato: 'talos-ventana-error/1', codigo: 'interno', texto: 'A medio escribir.' }, 500)
    return true
  } })
  try {
    await trasPrimeraImagen(page)
    const g = apartado(page).locator('[data-tipo="elementos_finitos"]')
    await g.click()
    await expect(linea(page, 'soporte')).toBeVisible()
    falla = true
    a.malo.emitir()
    await expect(g, 'sin lista no hay grupo').toHaveCount(0)
    falla = false
    a.malo.emitir()
    await expect(g).toHaveAttribute('aria-expanded', 'true', { timeout: 15_000 })
  } finally {
    await a.cerrar()
  }
})

test('la fila plegada enseña la acción: «Generar» hace las que faltan una detrás de otra, dice por cuál va y acaba en la fecha', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    const g = grupo(page)
    await expect(g.locator('[data-hechas]')).toHaveText('1 de 3')
    const b = g.locator('[data-hace="generar-simulacion"]')
    await expect(b).toHaveText('Generar')
    await expect(b).toHaveAccessibleName('Generar Tensiones, las que faltan: base, soporte')
    await b.dblclick()
    // Pulsar la acción no despliega: son dos controles.
    await expect(g.locator('[data-tipo]')).toHaveAttribute('aria-expanded', 'false')
    expect(await pedir(page)).toEqual(['base'])
    await va(page, 'base', 2)
    await expect(g.locator('[data-fase]')).toHaveText('base · mallando 2/5')
    expect(await g.locator('[data-fase]').evaluate((e) => [e, ...e.children].some((x) => x.scrollWidth > x.clientWidth + 1 && getComputedStyle(x).display !== 'inline')), 'se lee entera').toBe(false)
    await expect(g.locator('[data-hace="parar-simulacion"]')).toHaveAccessibleName('Parar Tensiones de base y la que espera')
    // Desplegada, la que espera lo dice; las de otros tipos dicen por qué no se pueden pulsar.
    await g.locator('[data-tipo]').click()
    await expect(linea(page, 'soporte').locator('[data-en-cola]')).toHaveText('en cola')
    await expect(linea(page, 'base').locator('[data-fase]')).toHaveText('mallando 2/5')
    await g.locator('[data-tipo]').click()
    expect(await porque(page, apartado(page).locator('[data-linea="vibracion"] button[data-hace]'))).toBe('Espera a que acabe la de ahora, o párala.')
    sims(a.malo.esc.r).push(hecha('base', true))
    await acaba(page)
    await expect(g.locator('[data-fase]')).toHaveText('soporte · preparando')
    expect(await pedir(page)).toEqual(['base', 'soporte'])
    sims(a.malo.esc.r).push(hecha('soporte', true))
    await acaba(page)
    await expect(g.locator('[data-hechas]')).toHaveText('3 de 3')
    await expect(g.locator('[data-fecha-sim]')).toHaveText('4-12-2026')
    await expect(g.getByRole('button')).toHaveCount(1)
    expect(await pedir(page)).toEqual(['base', 'soporte'])
  } finally {
    await a.cerrar()
  }
})

test('plegada y con alguna caducada, «Regenerar» en ámbar rehace solo las caducadas; parar a mitad vacía la cola', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco.simulaciones = [hecha('tapa', false), hecha('base', false)] }) })
  try {
    await trasPrimeraImagen(page)
    const g = grupo(page)
    const b = g.locator('[data-hace="regenerar-simulacion"]')
    await expect(b).toHaveText('Regenerar')
    await expect(b).toHaveClass(/boton--mirar/)
    await expect(g.locator('[data-hechas]')).toHaveText('2 de 3')
    await b.click()
    await expect(g.locator('[data-fase]')).toHaveText('base · preparando')
    await page.waitForTimeout(500)
    await g.locator('[data-hace="parar-simulacion"]').click()
    await expect(g.locator('[data-fase]')).toHaveCount(0)
    await page.waitForTimeout(500)
    expect(await pedir(page), 'la segunda no arranca').toEqual(['base'])
    expect(await pegaSim(page, (p) => p.canceladas)).toBe(1)
    await expect(b).toBeVisible()
    await b.click()
    await acaba(page)
    await expect(g.locator('[data-fase]')).toHaveText('tapa · preparando')
    await acaba(page)
    await expect(g.locator('[data-fase]')).toHaveCount(0)
    expect(await pedir(page), 'soporte, que nunca se hizo, no').toEqual(['base', 'base', 'tapa'])
  } finally {
    await a.cerrar()
  }
})

test('en la cola, si una falla se sigue con la otra; la fallida se dice plegada y queda con «Reintentar»', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco.simulaciones = [] }) })
  try {
    await trasPrimeraImagen(page)
    const g = grupo(page)
    await g.locator('[data-hace="generar-simulacion"]').click()
    const orden: string[] = []
    for (const falla of [true, false, false]) {
      const pieza = (await pedir(page)).at(-1)!
      orden.push(pieza)
      if (falla) await pegaSim(page, (p, z) => { p.poner(null, { tipo: 'elementos_finitos', conjunto: 'banco', pieza: z, texto: 'Primero pasa «Se sostiene».' }) }, pieza)
      else {
        sims(a.malo.esc.r).push(hecha(pieza, true))
        await acaba(page)
      }
    }
    expect([...orden].sort()).toEqual(['base', 'soporte', 'tapa'])
    const r = g.locator('[data-hace="reintentar-generar"]')
    await expect(r).toHaveText('Reintentar')
    await expect(r).toHaveAccessibleName(`Reintentar Tensiones, las que fallaron: ${orden[0]}`)
    // Si además hay otra caducada, manda «Regenerar», y la fallida no se calla.
    sims(a.malo.esc.r)[0].al_dia = false
    a.malo.emitir()
    await expect(g.locator('[data-hace="regenerar-simulacion"]')).toBeVisible()
    await expect(g.locator('[data-fallidas]')).toHaveText('1 falló')
    await g.locator('[data-tipo]').click()
    await linea(page, orden[0]!).locator('[data-hace="ver-motivo-simulacion"]').click()
    await expect(page.locator('[data-motivo-simulacion]')).toContainText('Primero pasa «Se sostiene».')
    await page.waitForTimeout(500)
    await linea(page, orden[0]!).locator('[data-hace="reintentar-generar"]').click()
    expect((await pedir(page)).slice(3)).toEqual([orden[0]])
  } finally {
    await a.cerrar()
  }
})

test('elegir otra pieza con la cola en marcha: la cola sigue con lo suyo y se puede parar', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco.simulaciones = [] }) })
  try {
    await trasPrimeraImagen(page)
    await grupo(page).locator('[data-hace="generar-simulacion"]').click()
    const [primera] = await pedir(page)
    await elegir(page, 'tapa')
    await expect(apartado(page).locator('[data-fase]')).toHaveText(primera === 'tapa' ? 'preparando' : `${primera} · preparando`)
    await acaba(page)
    await expect.poll(() => pedir(page).then((x) => x.length)).toBe(2)
    const segunda = (await pedir(page))[1]!
    expect(segunda).not.toBe(primera)
    await expect(apartado(page).locator('[data-fase]')).toContainText('preparando')
    await page.keyboard.press('Escape')
    await expect(grupo(page).locator('[data-fase]')).toHaveText(`${segunda} · preparando`)
    await page.waitForTimeout(500)
    await grupo(page).locator('[data-hace="parar-simulacion"]').click()
    await expect(apartado(page).locator('[data-fase]')).toHaveCount(0)
    expect(await pedir(page)).toHaveLength(2)
  } finally {
    await a.cerrar()
  }
})

test('lo que no se puede calcular dice «no se puede» con el motivo del programa (y «Coming soon» solo lo que aún no existe), entero a la vista al pasar; un puente que contesta mal no rompe nada', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteSimulaciones(page, { quePuede: { tipos: [{ tipo: 'elementos_finitos', se_puede: 'si', motivo: 7 }, null, { tipo: 'calor', se_puede: false, motivo: 'Falta la temperatura de trabajo en el proyecto.' }, { tipo: 'vibracion', se_puede: false, todavia: true, motivo: 'x' }] }, enMarcha: { tipo: 3 }, fallo: 'nada' })
  const a = await abrirContraMalo(page, { r: copia((r) => { r.simulaciones!.banco = { ...r.simulaciones!.banco, simulaciones: [], avisos: [] } }) })
  try {
    await trasPrimeraImagen(page)
    await expect(apartado(page).locator('[data-accion="no_se_puede"]')).toHaveCount(4)
    await expect(apartado(page).locator('[data-hace="generar-simulacion"]')).toHaveCount(0)
    for (const f of await apartado(page).locator('[data-accion="no_se_puede"], [data-accion="luego"]').all()) {
      await f.hover()
      const globo = f.locator('[role="tooltip"]')
      await expect(globo).toBeVisible()
      // No lo recorta el borde de la lista, que se desplaza por dentro.
      const corto = await globo.evaluate((e) => {
        const g = e.getBoundingClientRect()
        const l = e.closest('.apartado-fijo__lista')!.getBoundingClientRect()
        return [g.top - l.top, l.bottom - g.bottom, g.left - l.left, l.right - g.right].filter((x) => x < -1)
      })
      expect(corto, (await globo.innerText())).toEqual([])
    }
    await expect(apartado(page).locator('[data-linea="calor"] [role="tooltip"]')).toHaveText('Ahora no se puede: Falta la temperatura de trabajo en el proyecto.')
    await expect(apartado(page).locator('[data-linea="calor"]')).toContainText('no se puede')
    await expect(apartado(page).locator('[data-linea="vibracion"] .luego')).toHaveText('Coming soon')
    await expect(apartado(page).locator('[data-linea="vibracion"] [role="tooltip"]')).toHaveText('Coming soon. Con qué ritmo vibra, y por dónde.')
  } finally {
    await a.cerrar()
  }
})

test('se pierde la conexión: lo hecho se sigue viendo y no se lanza nada sobre lo que puede no estar al día', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/ERR_|Failed to load/)
  await ponerPuenteSimulaciones(page)
  const a = await abrirContraMalo(page, { r: copia() })
  await trasPrimeraImagen(page)
  await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
  await a.malo.cerrar()
  await expect(page.locator('[data-servicio="caido"]')).toBeVisible({ timeout: 30_000 })
  await expect(apartado(page).locator('button[data-simulacion="aire_demo"]')).toBeVisible()
  await expect(apartado(page).locator('[data-linea="calor"] [data-hace="generar-simulacion"]')).toBeDisabled()
  await page.close()
})

test.describe('tan poco texto como en el boceto C', () => {
  test.use({ viewport: { width: 1440, height: 900 } })
  // Medido en el boceto con la misma regla (contar.ts), 1440×900, pantalla «agente lanzado»: dos agentes, uno pidiendo permiso,
  // y ocho pruebas. La columna derecha del boceto no tenía Simulaciones en esa pantalla; aquí sí, y cuenta.
  const BOCETO = { '.panel--izquierda': 367, '.panel--derecha': 642 }
  test('con los mismos agentes y pruebas, cada columna enseña como mucho un 10 % más', async ({ page, vigilancia }) => {
    void vigilancia
    await ponerPuenteAgentes(page, dosAgentes())
    await ponerPuenteSimulaciones(page)
    const a = await abrirContraMalo(page, { r: comoElBoceto(base) })
    try {
      await trasPrimeraImagen(page)
      await permiso(page, 1, 'terminal', { orden: ORDEN.command })
      await expect(page.locator('[data-permiso]')).toBeVisible()
      for (const [columna, n] of Object.entries(BOCETO)) {
        const c = await contarVisibles(page, columna)
        expect(c.n, `${columna}: ${c.texto}`).toBeLessThanOrEqual(Math.floor(n * 1.1))
        expect(c.n, 'la cuenta no está vacía').toBeGreaterThan(200)
      }
      // Menos texto no es callar: lo que importa sigue a la vista.
      await expect(page.locator('[data-aviso-red]')).toHaveText('Sin internet; de tus ficheros solo puede ver y cambiar los del proyecto.')
      await expect(page.locator('.panel--izquierda')).toContainText('te pide permiso')
      await expect(page.locator('[data-gasto]').first()).toBeVisible()
      await expect(page.locator('.panel--derecha [data-marca="version-anterior"]')).toHaveCount(4)
      await expect(page.locator('[data-leyenda-antes]')).toHaveText('hecho con una versión anterior de la prueba')
      await expect(page.locator('.panel--derecha button[data-orden="encaja"] .fila__sub')).toHaveAttribute('title', /sin medir en el componente/)
    } finally {
      await a.cerrar()
    }
  })
})
