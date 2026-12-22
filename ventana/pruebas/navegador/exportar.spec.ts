// «Exportar»: el botón de la barra de título y su panel, en cada estado, con el puente de pega
// (pruebas/puente-exportar-pega.ts). Lo que hace el programa de verdad con esto, en pruebas/electron/exportar.spec.ts.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase, type Respuestas } from './malo.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { pegaExportar, ponerPuenteExportar } from './puente-exportar.ts'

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
/** El proyecto con otro conjunto más, igual que el primero. */
const conDos = () => copia((r) => {
  r.proyecto.conjuntos.push({ ...r.proyecto.conjuntos[0], id: 'otro', nombre: 'El otro' })
  r.conjuntos.otro = { ...structuredClone(r.conjuntos.banco), id: 'otro' }
  r.recibos.otro = structuredClone(r.recibos.banco)
  if (r.simulaciones) r.simulaciones.otro = structuredClone(r.simulaciones.banco)
})
const boton = (page: Page) => page.locator('[data-hace="abrir-exportar"]')
const panel = (page: Page) => page.locator('[data-panel-exportar]')
const hace = (page: Page, que: string) => panel(page).locator(`[data-hace="${que}"]`)
const abrir = async (page: Page) => {
  await boton(page).click()
  await expect(panel(page)).toBeVisible()
}
const P = { conjunto: 'banco', formato: 'mjcf', cargas: true } as const
const HECHO = { ...P, carpeta: 'exportado/banco_mjcf', avisos: [], mas: 0, leido: true, apartada: null }
const SIN_USD = { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: false, motivo: 'Para exportar en USD hace falta usd-core (218 MB), que no viene con TALOS. Ponla en su Python con «/home/alguien/una/carpeta/muy/larga/.venv/bin/python -m pip install usd-core==26.5». El MJCF sale sin ella.' }], motivo: null }

/** Nada del panel se sale de él ni de la ventana, ni queda texto recortado sin poder leerse. */
async function cabe(page: Page, caso: string): Promise<void> {
  const m = await panel(page).evaluate((p) => {
    const c = p.getBoundingClientRect()
    const fuera = [...p.querySelectorAll('*')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.left < c.left - 1 || r.right > c.right + 1) }).map((e) => e.className)
    return { fuera, ancho: p.scrollWidth <= p.clientWidth, dentro: c.left >= 0 && c.top >= 0 && c.right <= innerWidth && c.bottom <= innerHeight, desborda: getComputedStyle(p).overflowY }
  })
  expect(m, caso).toEqual({ fuera: [], ancho: true, dentro: true, desborda: 'auto' })
}

test('el panel: a la izquierda de Ajustes, con los dos formatos por el programa que los abre, las cargas marcadas y nada en verde', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page)
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    const [e, j] = [(await boton(page).boundingBox())!, (await page.locator('[data-hace="abrir-ajustes"]').boundingBox())!]
    expect(e.x + e.width).toBeLessThanOrEqual(j.x)
    expect(j.x - e.x - e.width, 'justo al lado').toBeLessThan(12)
    expect(await pegaExportar(page, (p) => p.preguntas), 'no se pregunta hasta abrirlo').toBe(0)
    await expect(boton(page)).toHaveAttribute('aria-expanded', 'false')
    await abrir(page)
    await expect(boton(page)).toHaveAttribute('aria-expanded', 'true')
    await expect(page.getByRole('dialog', { name: 'Exportar' })).toBeVisible()
    await expect(panel(page).locator('.opcion')).toHaveText(['MuJoCoMJCF', 'Isaac Sim, Isaac Lab, NewtonUSD'])
    await expect(panel(page).getByRole('radio', { name: /MuJoCo/ })).toBeChecked()
    await expect(panel(page).getByRole('checkbox', { name: 'Con las cargas' })).toBeChecked()
    await cabe(page, 'recién abierto')
    await panel(page).getByRole('radio', { name: /Isaac/ }).check()
    await hace(page, 'cargas-exportar').uncheck()
    await hace(page, 'exportar').dblclick()
    expect(await pegaExportar(page, (p) => p.pedidas), 'doble clic: una').toEqual([{ conjunto: 'banco', formato: 'usd', cargas: false }])
    expect(await pegaExportar(page, (p) => p.canceladas), 'y el segundo clic no la para').toBe(0)
    await expect(hace(page, 'parar-exportar'), 'ni cae en lo que hay detrás del panel').toBeVisible()
    await expect(page.locator('[data-recibo-abierto]')).toHaveCount(0)
    // Lo elegido se queda al cerrarlo y abrirlo.
    await pegaExportar(page, (p) => p.poner({}))
    await boton(page).click()
    await expect(panel(page)).toHaveCount(0)
    await abrir(page)
    await expect(panel(page).getByRole('radio', { name: /Isaac/ })).toBeChecked()
    await expect(hace(page, 'cargas-exportar')).not.toBeChecked()
  } finally {
    await a.cerrar()
  }
})

test('en marcha: la fase en llano y «Parar»; con el panel cerrado lo dice el punto del botón, y pararla no es un fallo', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page)
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await abrir(page)
    await hace(page, 'exportar').click()
    const fase = panel(page).locator('[data-exportar-fase]')
    for (const [f, dice] of [['', 'Empezando'], ['leyendo', 'Leyendo el conjunto'], ['mallando', 'Sacando la forma de cada pieza'], ['escribiendo', 'Escribiendo el robot'], ['comprobando', 'Repasando lo escrito'], ['guardando', 'Guardando'], ['otra cosa', 'otra cosa']] as const) {
      await pegaExportar(page, (p, f) => p.poner({ estado: { conjunto: 'banco', formato: 'mjcf', cargas: true, fase: f, hecho: 2, total: 5 } }), f)
      await expect(fase).toHaveText(dice)
    }
    await expect(hace(page, 'exportar'), 'no se puede pedir otra').toHaveCount(0)
    expect(await panel(page).locator('.avance').evaluate((e) => (e.firstElementChild as HTMLElement).offsetWidth / (e as HTMLElement).offsetWidth)).toBeCloseTo(0.4, 1)
    await cabe(page, 'en marcha')
    await page.keyboard.press('Escape')
    await expect(panel(page)).toHaveCount(0)
    await expect(boton(page)).toHaveAccessibleName('Exportar: en marcha')
    await expect(page.locator('[data-exportar-punto="en_marcha"]')).toBeVisible()
    await abrir(page)
    await dormir(500) // «Parar» no atiende a un segundo clic de «Exportar» (400 ms)
    await hace(page, 'parar-exportar').click()
    expect(await pegaExportar(page, (p) => p.canceladas)).toBe(1)
    await expect(hace(page, 'exportar')).toBeVisible()
    await expect(panel(page).locator('[data-exportar="fallo"], [data-exportar="hecho"]')).toHaveCount(0)
    await expect(page.locator('[data-exportar-punto]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('hecho: dónde está, que no es una prueba, los avisos si los hay, la anterior si se apartó, y «Enseñar la carpeta»', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page, { hecho: HECHO })
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    const pruebas = await page.locator('.panel--derecha').innerText()
    await abrir(page)
    const h = panel(page).locator('[data-exportar="hecho"]')
    await expect(h).toContainText('Exportado')
    await expect(h.locator('[data-exportar-que]')).toHaveText(/ · MJCF$/)
    await expect(h).toContainText('Es para mirarlo y simularlo: no es una prueba.')
    await expect(h.locator('[data-exportar-carpeta]')).toHaveText('exportado/banco_mjcf')
    await expect(h.locator('[data-exportar-avisos], [data-exportar-apartada], [data-exportar-sin-leer], [data-exportar-no-ensenada]')).toHaveCount(0)
    await hace(page, 'ensenar-carpeta').click()
    expect(await pegaExportar(page, (p) => p.ensenadas)).toBe(1)
    await expect(hace(page, 'exportar'), 'se puede exportar otra vez').toBeVisible()
    // Es una demostración: ni verde, ni «pasa», ni nada nuevo en la columna de pruebas.
    const verdes = await panel(page).evaluate((p) => {
      const bien = [getComputedStyle(document.documentElement).getPropertyValue('--bien').trim()].map((c) => { const x = document.createElement('i'); x.style.color = c; document.body.append(x); const r = getComputedStyle(x).color; x.remove(); return r })[0]
      return [p, ...p.querySelectorAll('*')].filter((e) => { const s = getComputedStyle(e); return s.color === bien || s.backgroundColor === bien || s.stroke === bien }).length
    })
    expect(verdes).toBe(0)
    expect(await panel(page).innerText()).not.toMatch(/\bpasa\b|correct|válid/i)
    expect(await page.locator('.panel--derecha').innerText()).toBe(pruebas)

    await pegaExportar(page, (p, h) => p.poner({ hecho: { ...h, cargas: false, avisos: ['tibia: la malla va a 0.4 mm <b>y no</b> a 0.05.', 'MuJoCo avisa: algo.'], mas: 3, apartada: 'exportado/banco_mjcf_1' } }), HECHO)
    await expect(h.locator('[data-exportar-que]')).toHaveText(/ · MJCF · sin las cargas$/)
    await expect(h.locator('[data-exportar-avisos]')).toContainText('5 avisos')
    await expect(h.locator('[data-exportar-avisos] li')).toHaveText(['tibia: la malla va a 0.4 mm <b>y no</b> a 0.05.', 'MuJoCo avisa: algo.', 'y 3 más, en su carpeta'])
    await expect(h.locator('[data-exportar-apartada]')).toHaveText('La anterior tenía cambios tuyos: está guardada en exportado/banco_mjcf_1.')
    await cabe(page, 'con avisos')

    await pegaExportar(page, (p, h) => { p.opciones.ensena = { ok: false, codigo: 'no_esta', texto: 'Esa carpeta ya no está en el proyecto.' }; p.poner({ hecho: { ...h, leido: false, apartada: '' } }) }, HECHO)
    await expect(h.locator('[data-exportar-sin-leer]')).toHaveText('No se han podido leer sus avisos.')
    await expect(h.locator('[data-exportar-apartada]')).toHaveText('La anterior tenía cambios tuyos: está guardada al lado, con otro nombre.')
    await hace(page, 'ensenar-carpeta').click()
    await expect(h.getByRole('alert')).toHaveText('Esa carpeta ya no está en el proyecto.')
  } finally {
    await a.cerrar()
  }
})

for (const [ancho, alto] of [[1440, 900], [1100, 640]] as const) {
  test(`si falla, el texto del programa entero, por largo que sea, y «Reintentar» repite lo mismo (${ancho}×${alto})`, async ({ page, vigilancia }) => {
    void vigilancia
    await page.setViewportSize({ width: ancho, height: alto })
    await ponerPuenteExportar(page)
    const a = await abrirContraMalo(page, { r: copia() })
    try {
      await trasPrimeraImagen(page)
      const largo = `Primero pasa «Se sostiene»: de ahí salen las masas <b>y</b> las juntas. ${'Ha cambiado piezas/una_pieza_con_un_nombre_larguisimo_sin_ningun_espacio_donde_cortar_la_linea_v0.12.step. '.repeat(24)}Hasta aquí.`
      await pegaExportar(page, (p, texto) => p.poner({ fallo: { conjunto: 'banco', formato: 'usd', cargas: false, texto } }), largo)
      await expect(boton(page)).toHaveAccessibleName('Exportar: la última no ha salido')
      await expect(page.locator('[data-exportar-punto="fallo"]')).toBeVisible()
      await abrir(page)
      await expect(panel(page).locator('[data-exportar-motivo]')).toHaveText(largo)
      await cabe(page, 'texto larguísimo')
      await hace(page, 'reintentar-exportar').scrollIntoViewIfNeeded()
      await expect(hace(page, 'reintentar-exportar')).toBeInViewport({ ratio: 1 })
      await hace(page, 'reintentar-exportar').click()
      expect(await pegaExportar(page, (p) => p.pedidas)).toEqual([{ conjunto: 'banco', formato: 'usd', cargas: false }])
      await expect(panel(page).locator('[data-exportar="fallo"]')).toHaveCount(0)
      await expect(hace(page, 'parar-exportar'), 'el foco sigue en el panel').toBeFocused()
    } finally {
      await a.cerrar()
    }
  })
}

test('un formato que no se puede: apagado y con su motivo a la vista; al abrir otra vez se vuelve a mirar', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page, { quePuede: SIN_USD, tarda: true })
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await abrir(page)
    await expect(panel(page)).toContainText('Mirando qué se puede…')
    await expect(hace(page, 'exportar')).toHaveCount(0)
    await pegaExportar(page, (p) => p.contesta())
    const usd = panel(page).locator('[data-todavia]')
    await expect(usd.getByRole('radio')).toBeDisabled()
    const motivo = usd.getByRole('tooltip')
    await expect(motivo, 'sin pasar el ratón').toBeVisible()
    await expect(motivo).toHaveText(`Ahora no se puede: para ${SIN_USD.formatos[1]!.motivo!.slice(5)}`)
    await cabe(page, 'con motivo largo')
    const c = (await usd.locator('.opcion').boundingBox())!
    await page.mouse.click(c.x + c.width / 2, c.y + c.height / 2)
    await expect(panel(page).getByRole('radio', { name: /MuJoCo/ })).toBeChecked()
    await hace(page, 'exportar').click()
    expect(await pegaExportar(page, (p) => p.pedidas)).toEqual([P])
    await pegaExportar(page, (p) => { p.opciones.quePuede = undefined; p.poner({}) })
    await page.keyboard.press('Escape')
    await abrir(page)
    await expect(panel(page).getByRole('radio', { name: /Isaac/ })).toBeEnabled()
    await expect(panel(page).locator('[data-todavia]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('un programa de antes: solo MuJoCo; uno que no contesta o ninguno que se pueda: por qué, y sin botón que no haga nada', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page, { quePuede: { formatos: [{ formato: 'mjcf', se_puede: true }], motivo: null } })
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await abrir(page)
    await expect(panel(page).locator('.opcion')).toHaveText(['MuJoCoMJCF'])
    await expect(hace(page, 'exportar')).toBeEnabled()
    await page.keyboard.press('Escape')
    await pegaExportar(page, (p) => { p.opciones.quePuede = { formatos: [], motivo: 'el programa que exporta no contesta.' } })
    await abrir(page)
    await expect(panel(page).locator('[data-exportar="no_se_puede"]')).toHaveText('Ahora no se puede: el programa que exporta no contesta.')
    await expect(panel(page).locator('button, input')).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(boton(page), 'sin nada que enfocar dentro, Esc también vuelve al botón').toBeFocused()
  } finally {
    await a.cerrar()
  }
})

test('sin conjunto, sin proyecto, sin servicio o fuera de la aplicación, el botón está apagado y dice por qué', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 404/, /ERR_CONNECTION_REFUSED|Failed to load|ERR_/)
  await ponerPuenteExportar(page)
  const a = await abrirContraMalo(page, { r: copia((r) => { r.proyecto.conjuntos = [] }) })
  const apagado = page.locator('.barra-titulo [data-todavia]', { has: page.getByRole('button', { name: 'Exportar', exact: true }) })
  const dice = async (texto: string) => {
    await expect(apagado.getByRole('tooltip', { includeHidden: true })).toHaveText(texto)
    await expect(apagado.getByRole('button')).toBeDisabled()
    await apagado.hover()
    await expect(apagado.getByRole('tooltip')).toBeVisible()
    await expect(apagado.getByRole('tooltip')).toBeInViewport({ ratio: 1 })
  }
  try {
    await dice('Ahora no se puede: este proyecto no tiene ningún conjunto.')
    a.malo.esc.r = copia()
    a.malo.emitir()
    await expect(boton(page)).toBeEnabled()
    for (const [codigo, texto] of [['sin_proyecto', 'Ahora no se puede: abre un proyecto primero.'], ['no_arranca', 'Ahora no se puede: sin conexión con el servicio.']] as const) {
      await page.goto(`${page.url().split('#')[0]}#sin-servicio=${codigo}`)
      await expect(page.locator(`[data-sin-servicio="${codigo}"]`)).toBeVisible()
      await dice(texto)
    }
  } finally {
    await a.cerrar()
  }
})

test('fuera de la aplicación (sin su puente), también apagado', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('.barra-titulo [data-todavia]', { has: page.getByRole('button', { name: 'Exportar', exact: true }) }).locator('.todavia__globo')).toHaveText('Ahora no se puede: se exporta desde la aplicación.')
  } finally {
    await a.cerrar()
  }
})

test('teclado: se abre, se elige, se exporta y se cierra sin ratón; Esc es solo del panel y el foco vuelve al botón', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page)
  const a = await abrirContraMalo(page, { r: copia() })
  const elegida = () => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido ?? null)
  try {
    await trasPrimeraImagen(page)
    const cab = page.locator('.lista-cuerpos__cabecera')
    if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    expect(await elegida()).toBe('tapa')
    await boton(page).focus()
    await page.keyboard.press('Enter')
    await expect(panel(page)).toBeFocused() // mientras mira qué se puede
    await expect(hace(page, 'exportar')).toBeVisible()
    await page.keyboard.press('Tab')
    await expect(panel(page).getByRole('radio', { name: /MuJoCo/ })).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(panel(page).getByRole('radio', { name: /Isaac/ })).toBeChecked()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Space')
    await expect(hace(page, 'cargas-exportar')).not.toBeChecked()
    await page.keyboard.press('Tab')
    await expect(hace(page, 'exportar')).toBeFocused()
    expect(await hace(page, 'exportar').evaluate((e) => getComputedStyle(e).outlineStyle), 'el foco se ve').toBe('solid')
    await page.keyboard.press('Enter')
    expect(await pegaExportar(page, (p) => p.pedidas)).toEqual([{ conjunto: 'banco', formato: 'usd', cargas: false }])
    await expect(hace(page, 'parar-exportar')).toBeFocused()
    await pegaExportar(page, (p, h) => p.poner({ hecho: h }), HECHO)
    await expect(hace(page, 'exportar'), 'el foco no salta').toBeFocused()
    await page.keyboard.press('Tab')
    await expect(hace(page, 'ensenar-carpeta')).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(panel(page)).toHaveCount(0)
    await expect(boton(page)).toBeFocused()
    expect(await elegida(), 'ese Esc no suelta la pieza').toBe('tapa')
    // Con algo abierto ya, el foco va a lo primero del panel; al salir con el tabulador por cualquiera de los dos lados, al botón.
    for (const [teclas, veces] of [['Shift+Tab', 1], ['Tab', 4]] as const) {
      await page.keyboard.press('Enter')
      await expect(panel(page).getByRole('radio', { name: /Isaac/ })).toBeFocused()
      for (let i = 0; i < veces; i++) await page.keyboard.press(teclas)
      await expect(panel(page)).toHaveCount(0)
      await expect(boton(page)).toBeFocused()
    }
    // También sin el foco dentro.
    await page.keyboard.press('Enter')
    await expect(panel(page)).toBeVisible()
    await page.evaluate(() => (document.activeElement as HTMLElement).blur())
    await page.keyboard.press('Escape')
    await expect(panel(page)).toHaveCount(0)
    expect(await elegida()).toBe('tapa')
  } finally {
    await a.cerrar()
  }
})

test('se cierra al pulsar fuera y al abrir los ajustes; lo que esté en marcha sigue', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page, { estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } })
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    await trasPrimeraImagen(page)
    await abrir(page)
    await page.locator('[data-visor], canvas').first().click({ position: { x: 300, y: 300 } })
    await expect(panel(page)).toHaveCount(0)
    await abrir(page)
    await page.keyboard.press('Control+,')
    await expect(page.getByRole('dialog', { name: 'Ajustes' })).toBeVisible()
    await expect(panel(page)).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Ajustes' })).toHaveCount(0)
    await expect(page.locator('[data-exportar-punto="en_marcha"]')).toBeVisible()
    expect(await pegaExportar(page, (p) => p.canceladas)).toBe(0)
  } finally {
    await a.cerrar()
  }
})

test('al cambiar de conjunto a medias sigue la del otro y dice de cuál es; al recargar a medias, se sabe por dónde va', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteExportar(page, { estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } })
  const a = await abrirContraMalo(page, { r: conDos() })
  try {
    await trasPrimeraImagen(page)
    // Recién cargada, con una que ya estaba en marcha.
    await expect(page.locator('[data-exportar-punto="en_marcha"]')).toBeVisible()
    const nombre = await page.locator('[data-hace="elegir-conjunto"] option:checked').innerText()
    await page.locator('[data-hace="elegir-conjunto"]').selectOption('otro')
    await abrir(page)
    await expect(panel(page).locator('[data-exportar-que]')).toHaveText(`${nombre} · MJCF`)
    await expect(panel(page).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
    await pegaExportar(page, (p, h) => p.poner({ hecho: h }), HECHO)
    await expect(panel(page).locator('[data-exportar="hecho"] [data-exportar-que]')).toHaveText(`${nombre} · MJCF`)
    await expect(panel(page).locator('.flotante__cabecera')).toContainText('El otro')
    await dormir(500)
    await hace(page, 'exportar').click()
    expect(await pegaExportar(page, (p) => p.pedidas)).toEqual([{ ...P, conjunto: 'otro' }])
    // La que falla es la de antes: «Reintentar» repite esa, no la que se mira.
    await pegaExportar(page, (p) => p.poner({ fallo: { conjunto: 'banco', formato: 'mjcf', cargas: true, texto: 'No.' } }))
    await dormir(500)
    await hace(page, 'reintentar-exportar').click()
    expect((await pegaExportar(page, (p) => p.pedidas)).at(-1)).toEqual(P)
  } finally {
    await a.cerrar()
  }
})

test('nombres y avisos larguísimos caben, sin barra de lado', async ({ page, vigilancia }) => {
  void vigilancia
  await page.setViewportSize({ width: 1100, height: 640 })
  const largo = 'x'.repeat(300)
  await ponerPuenteExportar(page, { hecho: { ...HECHO, carpeta: `exportado/${'y'.repeat(200)}`, apartada: `exportado/${'z'.repeat(200)}`, avisos: Array.from({ length: 20 }, () => largo), mas: 400 } })
  const a = await abrirContraMalo(page, { r: copia((r) => { r.proyecto.conjuntos[0].nombre = largo }) })
  try {
    await trasPrimeraImagen(page)
    await abrir(page)
    await cabe(page, 'todo largo')
    await hace(page, 'ensenar-carpeta').scrollIntoViewIfNeeded()
    await expect(hace(page, 'ensenar-carpeta')).toBeInViewport({ ratio: 1 })
  } finally {
    await a.cerrar()
  }
})

test.describe('en inglés', () => {
  test.use({ locale: 'en-US' })
  test('cada estado se lee en inglés', async ({ page, vigilancia }) => {
    void vigilancia
    await ponerPuenteExportar(page)
    const a = await abrirContraMalo(page, { r: copia((r) => { r.proyecto.conjuntos[0].nombre = 'bench' }) })
    const espanol = /[¿¡«»ñáéíóú]|\b(de|la|las|el|que|no se|está)\b/i
    try {
      await trasPrimeraImagen(page)
      await expect(boton(page)).toHaveAccessibleName('Export')
      await abrir(page)
      await expect(panel(page)).toHaveText('ExportbenchTo open it inMuJoCoMJCFIsaac Sim, Isaac Lab, NewtonUSDWith the loadsExport')
      const estados = [
        { estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } },
        { hecho: { ...HECHO, cargas: false, avisos: ['x'], mas: 2, apartada: 'exportado/banco_mjcf_1' } },
        { hecho: { ...HECHO, leido: false, apartada: '' } },
        { fallo: { ...P, texto: 'x' } },
      ]
      const dicen = ["Getting each part's shape", 'The previous one had changes of yours: it is kept in exportado/banco_mjcf_1.', "Its warnings couldn't be read.", "It wasn't exported"]
      for (const [i, x] of estados.entries()) {
        await pegaExportar(page, (p, x) => p.poner(x), x)
        await expect(panel(page)).toContainText(dicen[i]!)
        expect(await panel(page).innerText()).not.toMatch(espanol)
        await cabe(page, dicen[i]!)
      }
    } finally {
      await a.cerrar()
    }
  })
})

test('se lee en los cuatro estilos, en claro y en oscuro: la letra del panel llega a 4,5 de contraste, y el botón y su punto a 3', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(300_000)
  const flojos: string[] = []
  await page.addInitScript(() => {
    const [estilo, tema] = (new URL(location.href).searchParams.get('caso') ?? 'hoy-claro').split('-')
    ;(window as any).__talosPuenteExtra = () => ({ ajustes: { ajustes: { tema, estilo, acento: 'indigo', letra: 'normal' }, aviso: null } })
  })
  const hecho = { ...HECHO, avisos: ['Un aviso.'], mas: 1, leido: false, apartada: 'exportado/banco_mjcf_1' }
  await ponerPuenteExportar(page, { quePuede: SIN_USD, ensena: { ok: false, texto: 'Esa carpeta ya no está en el proyecto.' } })
  const a = await abrirContraMalo(page, { r: copia() })
  try {
    const url = page.url()
    for (const estilo of ['hoy', 'marco', 'piezas', 'mesa']) for (const tema of ['claro', 'oscuro']) {
      await page.goto(`${url}?caso=${estilo}-${tema}`)
      await trasPrimeraImagen(page)
      expect(await page.evaluate(() => [document.documentElement.dataset.estilo, document.documentElement.dataset.tema])).toEqual([estilo, tema])
      const bajos = async (raiz: string, minimo: number) => page.evaluate(([raiz, minimo]) => {
        const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
        const sobre = (capas: string[]) => { lienzo.fillStyle = '#fff'; lienzo.fillRect(0, 0, 1, 1); for (const c of capas) { lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1) } return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)] as number[] }
        const lum = (c: number[]) => { const f = (x: number) => { const t = x / 255; return t <= 0.04045 ? t / 12.92 : ((t + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!) }
        const malos: string[] = []
        const r = document.querySelector(raiz as string)!
        for (const e of [r, ...r.querySelectorAll('*')]) {
          const suyo = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent!.trim() !== '') || e.tagName === 'svg' || e.classList.contains('punto')
          // Lo apagado va atenuado a propósito; su motivo, no.
          if (!suyo || e.closest('[aria-disabled="true"]')) continue
          const punto = e.classList.contains('punto')
          const fondos: string[] = []
          for (let x: Element | null = punto ? e.parentElement : e; x; x = x.parentElement) fondos.unshift(getComputedStyle(x).backgroundColor)
          const [l, f] = [lum(sobre([...fondos, getComputedStyle(e)[punto ? 'backgroundColor' : 'color']])), lum(sobre(fondos))]
          const c = (Math.max(l, f) + 0.05) / (Math.min(l, f) + 0.05)
          if (c < (minimo as number)) malos.push(`${e.tagName}.${e.getAttribute('class') ?? ''} «${(e.textContent ?? '').slice(0, 30)}»: ${c.toFixed(2)}`)
        }
        return malos
      }, [raiz, minimo] as const)
      for (const [punto, x] of Object.entries({ en_marcha: { estado: { ...P, fase: 'mallando', hecho: 1, total: 5 } }, fallo: { fallo: { ...P, texto: 'x' } }, '': { hecho } })) {
        await pegaExportar(page, (p, y) => p.poner(y), x)
        await expect(page.locator('[data-exportar-punto]')).toHaveCount(punto ? 1 : 0)
        if (punto) await expect(page.locator(`[data-exportar-punto="${punto}"]`)).toBeVisible()
        flojos.push(...(await bajos('[data-hace="abrir-exportar"]', 3)).map((x) => `${estilo} ${tema} cerrado · ${x}`))
      }
      await abrir(page)
      flojos.push(...(await bajos('[data-hace="abrir-exportar"]', 3)).map((x) => `${estilo} ${tema} abierto · ${x}`))
      await hace(page, 'ensenar-carpeta').click()
      await expect(panel(page).getByRole('alert')).toBeVisible()
      flojos.push(...(await bajos('[data-panel-exportar]', 4.5)).map((x) => `${estilo} ${tema} · ${x}`))
    }
    expect(flojos).toEqual([])
  } finally {
    await a.cerrar()
  }
})
