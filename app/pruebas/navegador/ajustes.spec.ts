// La hoja de ajustes en Chromium contra el servidor de pega: abrir y cerrar (botón, Ctrl ,, Esc, cruz), foco atrapado
// y devuelto, buscador, tema (también el visor) y «como el sistema» en vivo, acento, letra y el contraste medido.
// Lo que toca el disco o el servicio (guardar entre arranques, fichero roto, abrir otro proyecto) va con la app de
// verdad en pruebas/electron/ajustes.spec.ts.
import { writeFileSync } from 'node:fs'
import type { Page } from '@playwright/test'
import { abrirLista, expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ESPACIO_FALSO, llamadas, ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const hoja = (page: Page) => page.getByRole('dialog', { name: 'Ajustes' })
const raiz = (page: Page, a: string) => page.evaluate((x) => document.documentElement.getAttribute(x), a)
const fondoVisor = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.colorEn(3, 3) as [number, number, number])

// Leer un píxel del visor lo dibuja entero en SwiftShader: con la máquina cargada, el primero tras cambiar de tema ha
// tardado hasta ~24 s (medido); el color ya es el bueno desde el primero.
const LENTO = { timeout: 90_000 }

async function abrirHoja(page: Page): Promise<void> {
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await expect(hoja(page)).toBeVisible()
}

test('se abre con su botón y con Ctrl ,; se cierra con Esc y con la cruz; el foco no sale de la hoja y vuelve al cerrar', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  const boton = page.locator('[data-hace="abrir-ajustes"]')
  await boton.focus()
  await page.keyboard.press('Enter')
  await expect(hoja(page)).toBeVisible()
  await expect(page.getByRole('searchbox', { name: 'Buscar en los ajustes' })).toBeFocused()
  // Tab y Mayús Tab dan la vuelta dentro de la hoja.
  for (const tecla of ['Tab', 'Shift+Tab']) {
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press(tecla)
      expect(await page.evaluate(() => !!document.activeElement?.closest('[data-hoja-ajustes]')), `${tecla} ${i}`).toBe(true)
    }
  }
  await page.keyboard.press('Escape')
  await expect(hoja(page)).toHaveCount(0)
  await expect(boton).toBeFocused()
  // Atajo desde cualquier sitio y la cruz.
  await page.locator('body').click({ position: { x: 5, y: 300 } })
  await page.keyboard.press('Control+,')
  await expect(hoja(page)).toBeVisible()
  await page.locator('[data-hace="cerrar-ajustes"]').click()
  await expect(hoja(page)).toHaveCount(0)
  // El resto de la ventana no se puede usar mientras la hoja está abierta.
  await abrirHoja(page)
  expect(await page.evaluate(() => (document.querySelector('.ventana') as HTMLElement).inert)).toBe(true)
  await page.keyboard.press('Escape')
  expect(await page.evaluate(() => (document.querySelector('.ventana') as HTMLElement).inert)).toBe(false)
})

test('Esc con la hoja abierta solo cierra la hoja: la pieza elegida sigue elegida', async ({ page, abrir }) => {
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirLista(page)
  await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
  await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe('tapa')
  await page.keyboard.press('Control+,')
  await expect(hoja(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(hoja(page)).toHaveCount(0)
  expect(await page.evaluate(() => (window as any).__talosPruebas.visor.idElegido)).toBe('tapa')
})

test('secciones: solo las que funcionan hoy; el buscador filtra los ajustes de todas y dice cuando no hay ninguno', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO })
  await abrir(page)
  await abrirHoja(page)
  const secciones = await hoja(page).locator('[data-hace="seccion-ajustes"]').allInnerTexts()
  expect(secciones.map((s) => s.trim())).toEqual(['Apariencia', 'Espacio de trabajo', 'Usar TALOS desde tu agente', 'Cuentas', 'Atajos', 'Acerca de'])
  // Apariencia: idioma, tema, estilo de la ventana, ambiente, marco, estilo de la columna (todavía no), acento y letra.
  await expect(hoja(page).locator('[data-bloque]')).toHaveCount(8)
  const buscar = page.getByRole('searchbox', { name: 'Buscar en los ajustes' })
  await buscar.fill('acento')
  await expect(hoja(page).locator('[data-bloque]')).toHaveCount(1)
  await expect(hoja(page).locator('[data-bloque="acento"]')).toBeVisible()
  await buscar.fill('ESTADO')
  await expect(hoja(page).locator('[data-bloque="proyecto"]')).toBeVisible()
  await buscar.fill('licencia')
  await expect(hoja(page).locator('[data-bloque="licencias"]')).toBeVisible()
  await buscar.fill('codex')
  await expect(hoja(page).locator('[data-bloque="tu-agente"]')).toBeVisible()
  // Cuentas (sin la app, dice que aquí no se pueden ver; con ella, en cuentas.spec.ts).
  await buscar.fill('deepseek')
  await expect(hoja(page).locator('[data-cuentas-sin-lanzador]')).toBeVisible()
  await buscar.fill('atajos teclado')
  await expect(hoja(page).locator('[data-bloque="teclado"]')).toBeVisible()
  await buscar.fill('zzz nada')
  await expect(hoja(page).locator('[data-bloque]')).toHaveCount(0)
  await expect(hoja(page).locator('[data-sin-resultados]')).toContainText('Ningún ajuste')
  await buscar.fill('')
  // Apariencia: idioma, tema, estilo de la ventana, ambiente, marco, estilo de la columna (todavía no), acento y letra.
  await expect(hoja(page).locator('[data-bloque]')).toHaveCount(8)
  // Cada sección se elige en el menú y lo dice.
  for (const [s, bloque] of [['espacio', 'proyecto'], ['agente', 'tu-agente'], ['atajos', 'teclado'], ['acerca', 'versiones'], ['apariencia', 'tema']] as const) {
    const fila = hoja(page).locator(`[data-hace="seccion-ajustes"][data-seccion="${s}"]`)
    await fila.click()
    await expect(fila).toHaveAttribute('aria-current', 'page')
    await expect(hoja(page).locator(`[data-bloque="${bloque}"]`)).toBeVisible()
  }
})

test('tema: cambia al momento toda la ventana y el visor, los estados siguen distinguiéndose y se manda a guardar', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'azul', letra: 'normal' }, aviso: null } })
  await abrir(page)
  await trasPrimeraImagen(page)
  const fondoClaro = await fondoVisor(page)
  expect(fondoClaro.every((c) => c > 245), String(fondoClaro)).toBe(true)
  const ejesClaro = await page.evaluate(() => getComputedStyle(document.querySelector('.visor-ejes')!).color)
  await abrirHoja(page)
  const oscuro = hoja(page).locator('[data-hace="elegir-tema"][data-valor="oscuro"]')
  await oscuro.click()
  await expect(oscuro).toHaveAttribute('aria-pressed', 'true')
  expect(await raiz(page, 'data-tema')).toBe('oscuro')
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe('rgb(6, 6, 7)')
  // El visor: su fondo, sus ejes y su regla.
  await expect.poll(async () => (await fondoVisor(page)).every((c) => c < 20), LENTO).toBe(true)
  expect(await page.evaluate(() => getComputedStyle(document.querySelector('.visor-ejes')!).color)).not.toBe(ejesClaro)
  expect(await page.evaluate(() => getComputedStyle(document.querySelector('.visor-regla')!).color)).toBe('rgb(154, 155, 161)')
  // Los estados («bien», «a mirar», «falla», «sin confirmar» y apagado) siguen siendo colores distintos y no el fondo.
  const estados = await page.evaluate(() => {
    const c = (v: string) => {
      const e = document.createElement('span')
      e.style.color = `var(${v})`
      document.body.append(e)
      const x = getComputedStyle(e).color
      e.remove()
      return x
    }
    return ['--bien', '--mirar', '--falla', '--tinta-4', '--tinta-3', '--fondo'].map(c)
  })
  expect(new Set(estados).size, estados.join(' · ')).toBe(estados.length)
  // Solo lo cambiado: el proceso principal lo aplica sobre lo que hay en el disco.
  expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { tema: 'oscuro' }])
  // Y de vuelta.
  await hoja(page).locator('[data-hace="elegir-tema"][data-valor="claro"]').click()
  expect(await raiz(page, 'data-tema')).toBe('claro')
  await expect.poll(async () => (await fondoVisor(page)).every((c) => c > 245), LENTO).toBe(true)
})

test('«como el sistema» sigue al sistema mientras la ventana está abierta', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  await page.emulateMedia({ colorScheme: 'light' })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  await hoja(page).locator('[data-hace="elegir-tema"][data-valor="sistema"]').click()
  expect(await raiz(page, 'data-tema')).toBe('claro')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect.poll(() => raiz(page, 'data-tema')).toBe('oscuro')
  await expect.poll(async () => (await fondoVisor(page)).every((c) => c < 20), LENTO).toBe(true)
  await page.emulateMedia({ colorScheme: 'light' })
  await expect.poll(() => raiz(page, 'data-tema')).toBe('claro')
  expect(await raiz(page, 'data-tema-elegido')).toBe('sistema')
})

test('acento y letra: cambian toda la ventana; «Restablecer» vuelve a lo de fábrica', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'azul', letra: 'normal' }, aviso: null } })
  await abrir(page)
  await trasPrimeraImagen(page)
  await abrirHoja(page)
  const acento = () => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--acento').trim())
  const raizPx = () => page.evaluate(() => getComputedStyle(document.documentElement).fontSize)
  expect(await acento()).toBe('#0053fd')
  await hoja(page).locator('[data-hace="elegir-acento"][data-valor="teja"]').click()
  expect(await acento()).toBe('#c4501b')
  expect(await raiz(page, 'data-acento')).toBe('teja')
  expect(await raizPx()).toBe('16px')
  await hoja(page).locator('[data-hace="elegir-letra"][data-valor="grande"]').click()
  expect(Number.parseFloat(await raizPx())).toBeCloseTo(16 * 15 / 13, 1)
  await hoja(page).locator('[data-hace="elegir-letra"][data-valor="pequena"]').click()
  expect(Number.parseFloat(await raizPx())).toBeCloseTo(16 * 12 / 13, 1)
  await hoja(page).locator('[data-hace="elegir-tema"][data-valor="oscuro"]').click()
  await hoja(page).locator('[data-hace="restablecer-ajustes"]').click()
  // De serie, el acento es el índigo.
  expect(await acento()).toBe('#4b4fd6')
  expect(await raizPx()).toBe('16px')
  expect(await raiz(page, 'data-tema')).toBe('claro')
  expect((await llamadas(page)).at(-1)).toEqual(['guardarAjustes', { tema: 'claro', acento: 'indigo', letra: 'normal', estilo: 'hoy', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema' }])
})

test('un fichero de ajustes que no se entendía se dice (en la hoja y en la barra de estado), y la ventana sigue', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', acento: 'azul', letra: 'normal' }, aviso: 'El fichero de ajustes no se entiende: se usan los de fábrica.' } })
  await abrir(page)
  await trasPrimeraImagen(page)
  await expect(page.locator('[data-ajustes-aviso-barra]')).toContainText('ajustes')
  await abrirHoja(page)
  await expect(hoja(page).locator('[data-ajustes-aviso]')).toContainText('no se entiende')
})

test('espacio de trabajo: enseña proyecto y estado, «Abrir otro…» y los recientes llaman al puente sin ninguna ruta', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO, respuesta: { ok: false, texto: '/tmp/x no es un proyecto de TALOS. Sigues con el de antes.' } })
  await abrir(page)
  await abrirHoja(page)
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
  await expect(hoja(page).locator('[data-carpeta-proyecto]')).toHaveText(ESPACIO_FALSO.proyecto)
  await expect(hoja(page).locator('[data-carpeta-estado]')).toHaveText(ESPACIO_FALSO.estado)
  await hoja(page).locator('[data-hace="abrir-proyecto"]').click()
  await expect(hoja(page).locator('[data-espacio-aviso]')).toContainText('no es un proyecto de TALOS')
  // El abierto sale marcado; el otro, con su botón.
  await expect(hoja(page).locator('[data-hace="abrir-reciente"]')).toHaveCount(1)
  await hoja(page).locator('[data-hace="abrir-reciente"]').click()
  await hoja(page).locator('[data-hace="cambiar-estado"]').click()
  expect(await llamadas(page)).toEqual([['abrirProyecto'], ['abrirReciente', 'fedcba9876543210'], ['cambiarEstado']])
})

test('sin proyecto, la pantalla vacía enseña los recientes del puente en su orden: abren por su id (ratón e Intro), el que no abre lo dice en su fila y el que falta no se puede pulsar', async ({ page, abrir }) => {
  const espacio = {
    ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null,
    recientes: [
      ...ESPACIO_FALSO.recientes,
      { id: '00000000000000aa', proyecto: '/home/quien/borrado/proyecto', estado: null, abierto: '2026-12-03T10:00:00Z', existe: false },
    ],
  }
  await ponerPuenteFalso(page, { espacio, respuesta: { ok: false, texto: 'La carpeta del proyecto no existe: /home/quien/talos-trex/proyecto' } })
  await abrir(page, { hash: '#sin-servicio=sin_proyecto' })
  const pantalla = page.locator('[data-sin-servicio="sin_proyecto"]')
  const filas = pantalla.locator('[data-reciente-pantalla]')
  await expect(filas).toHaveCount(3)
  expect(await filas.evaluateAll((xs) => xs.map((x) => x.getAttribute('data-reciente-pantalla')))).toEqual(espacio.recientes.map((r) => r.id))
  await expect(filas.nth(0)).toContainText('talos-d3/proyecto')
  await expect(filas.nth(0)).toContainText('/home/quien/talos-d3/proyecto')
  await filas.nth(1).getByRole('button').click()
  const aviso = filas.nth(1).locator('[data-espacio-aviso]')
  await expect(aviso).toContainText('no existe')
  await expect(filas.nth(0).locator('[data-espacio-aviso]')).toHaveCount(0)
  await filas.nth(0).getByRole('button').focus()
  await page.keyboard.press('Enter')
  await expect.poll(() => llamadas(page)).toEqual([['abrirReciente', 'fedcba9876543210'], ['abrirReciente', '0123456789abcdef']])
  // El que falta: se ve con su ruta y que no está, sin botón, sin mano ni cambio al pasar.
  const falta = filas.nth(2)
  await expect(falta).toHaveAttribute('data-falta', '')
  await expect(falta).toContainText('ya no está en el disco')
  await expect(falta).toContainText('/home/quien/borrado/proyecto')
  await expect(falta.locator('button, [tabindex]')).toHaveCount(0)
  const fila = falta.locator('.fila')
  const antes = await fila.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join())
  await fila.hover()
  expect(await fila.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join())).toBe(antes)
  expect(antes.startsWith('pointer')).toBe(false)
})

test('pantalla vacía: mientras no se sabe si la carpeta sigue en el disco, sin marca; lo que llega después se ve («no se sabe si sigue en el disco» se puede pulsar; «ya no está», no)', async ({ page, abrir }) => {
  const r = (id: string, nombre: string) => ({ id, proyecto: `/home/quien/${nombre}/proyecto`, estado: null, abierto: '2026-12-05T10:00:00Z', existe: null })
  const recientes = [r('0123456789abcdef', 'red-caida'), r('fedcba9876543210', 'borrado'), r('00000000000000aa', 'normal')]
  await ponerPuenteFalso(page, { espacio: { ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null, recientes }, recientesDespues: true })
  await abrir(page, { hash: '#sin-servicio=sin_proyecto' })
  const filas = page.locator('[data-sin-servicio="sin_proyecto"] [data-reciente-pantalla]')
  await expect(filas).toHaveCount(3)
  await expect(page.locator('[data-reciente-pantalla] .estado--mirar')).toHaveCount(0)
  await expect(filas.getByRole('button')).toHaveCount(3)
  await page.evaluate((l) => (window as unknown as { __mandarRecientes: (x: unknown) => void }).__mandarRecientes(l),
    [{ ...recientes[0]!, existe: 'no_contesta' }, { ...recientes[1]!, existe: false }, { ...recientes[2]!, existe: true }])
  await expect(filas.nth(0)).toHaveAttribute('data-no-contesta', '')
  await expect(filas.nth(0)).toContainText('no se sabe si sigue en el disco')
  await expect(filas.nth(0)).not.toContainText('ya no está')
  await expect(filas.nth(0).getByRole('button')).toHaveCount(1)
  await expect(filas.nth(1)).toHaveAttribute('data-falta', '')
  await expect(filas.nth(1)).toContainText('ya no está en el disco')
  await expect(filas.nth(1).getByRole('button')).toHaveCount(0)
  await expect(filas.nth(2).locator('.estado--mirar')).toHaveCount(0)
  // El disco vuelve: la marca se va.
  await page.evaluate((l) => (window as unknown as { __mandarRecientes: (x: unknown) => void }).__mandarRecientes(l), [{ ...recientes[0]!, existe: true }])
  await expect(filas.nth(0).locator('.estado--mirar')).toHaveCount(0)
})

test('los recientes de la pantalla vacía se leen en los 4 estilos, en claro y en oscuro: «ya no está», «no se sabe», nombres y rutas con contraste AA (capturas en TALOS_SCREENSHOTS si se pide)', async ({ page, abrir }) => {
  test.setTimeout(240_000)
  const espacio = {
    ...ESPACIO_FALSO, proyecto: null, estado: null, origenEstado: null,
    recientes: [
      ESPACIO_FALSO.recientes[0]!,
      { ...ESPACIO_FALSO.recientes[1]!, existe: 'no_contesta' },
      { id: '00000000000000aa', proyecto: '/home/quien/borrado/proyecto', estado: null, abierto: '2026-12-03T10:00:00Z', existe: false },
    ],
  }
  await ponerPuenteFalso(page, { espacio })
  await page.setViewportSize({ width: 1600, height: 960 })
  await abrir(page, { hash: '#sin-servicio=sin_proyecto' })
  const filas = page.locator('[data-sin-servicio="sin_proyecto"] [data-reciente-pantalla]')
  await expect(filas).toHaveCount(3)
  const bajos: string[] = []
  for (const estilo of ['hoy', 'marco', 'piezas', 'mesa']) {
    for (const tema of ['claro', 'oscuro']) {
      await page.keyboard.press('Control+,')
      await hoja(page).locator(`[data-hace="elegir-estilo"][data-valor="${estilo}"]`).click()
      await hoja(page).locator(`[data-hace="elegir-tema"][data-valor="${tema}"]`).click()
      await page.keyboard.press('Escape')
      await expect(hoja(page)).toHaveCount(0)
      expect([await raiz(page, 'data-estilo'), await raiz(page, 'data-tema')]).toEqual([estilo, tema])
      for (const [que, sel] of [['«ya no está»', '[data-falta] .estado--mirar'], ['«no se sabe»', '[data-no-contesta] .estado--mirar'], ['ruta', '[data-reciente-pantalla] .fila__sub'], ['nombre', '[data-reciente-pantalla] .fila__nombre']] as const) {
        const cs = await contrasteDe(page, `[data-sin-servicio="sin_proyecto"] ${sel}`)
        expect(cs.length, `${estilo} ${tema} ${que}`).toBeGreaterThan(0)
        for (const c of cs) if (c < 4.5) bajos.push(`${estilo} ${tema} ${que}: ${c}`)
      }
      if (process.env.TALOS_SCREENSHOTS) await page.screenshot({ path: `${process.env.TALOS_SCREENSHOTS}/recientes_${estilo}_${tema}.png` })
    }
  }
  expect(bajos).toEqual([])
})

/** Contraste WCAG del texto de cada elemento que casa con `sel` sobre el primer fondo con color de debajo (colores del navegador). */
async function contrasteDe(page: Page, sel: string): Promise<number[]> {
  return page.evaluate((sel) => {
    const lienzo = document.createElement('canvas')
    lienzo.width = lienzo.height = 1
    const ctx = lienzo.getContext('2d', { willReadFrequently: true })!
    const bytes = (c: string, sobre: string) => {
      ctx.clearRect(0, 0, 1, 1)
      ctx.fillStyle = sobre
      ctx.fillRect(0, 0, 1, 1)
      ctx.fillStyle = c
      ctx.fillRect(0, 0, 1, 1)
      return [...ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)]
    }
    const fondo = (e: Element | null): string => {
      for (let x = e; x; x = x.parentElement) {
        const b = getComputedStyle(x).backgroundColor
        if (b && b !== 'transparent' && !/^rgba\(.*,\s*0\)$/.test(b)) return b
      }
      return '#fff'
    }
    const lum = (c: number[]) => {
      const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
      return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!)
    }
    return [...document.querySelectorAll(sel)].map((e) => {
      const debajo = bytes(fondo(e), '#fff')
      const texto = bytes(getComputedStyle(e).color, `rgb(${debajo.join(',')})`)
      const [a, b] = [lum(texto), lum(debajo)]
      return Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100
    })
  }, sel)
}

test('sin la app, la hoja lo dice: los ajustes no se guardan y no se puede abrir otro proyecto', async ({ page, abrir }) => {
  await abrir(page)
  await abrirHoja(page)
  await expect(hoja(page).locator('[data-sin-guardar]')).toBeVisible()
  await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
  await expect(hoja(page).locator('[data-hace="abrir-proyecto"]')).toHaveCount(0)
  await expect(hoja(page).locator('[data-sin-app]')).toBeVisible()
})

/** Contraste WCAG de dos colores ya calculados por el navegador (pasados por un lienzo para leer sus bytes). */
async function contraste(page: Page, pares: [string, string, string][]): Promise<{ par: string; uso: string; c: number }[]> {
  return page.evaluate((pares) => {
    const lienzo = document.createElement('canvas')
    lienzo.width = lienzo.height = 1
    const ctx = lienzo.getContext('2d', { willReadFrequently: true })!
    const rgb = (v: string): number[] => {
      const e = document.createElement('span')
      e.style.color = `var(${v})`
      document.body.append(e)
      const c = getComputedStyle(e).color
      e.remove()
      ctx.clearRect(0, 0, 1, 1)
      ctx.fillStyle = '#fff'
      ctx.fillRect(0, 0, 1, 1)
      ctx.fillStyle = c
      ctx.fillRect(0, 0, 1, 1)
      return [...ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)]
    }
    const lum = (c: number[]) => {
      const f = (x: number) => { const s = x / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
      return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!)
    }
    return pares.map(([a, b, uso]) => {
      const la = lum(rgb(a))
      const lb = lum(rgb(b))
      return { par: `${a} sobre ${b}`, uso, c: Math.round(((Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05)) * 100) / 100 }
    })
  }, pares)
}

const TEXTO: [string, string, string][] = [
  ...['--tinta', '--tinta-2', '--tinta-3', '--acento-texto', '--bien', '--mirar', '--falla'].flatMap((t) =>
    ['--fondo', '--fondo-bloque', '--fondo-tarjeta'].map((f) => [t, f, 'texto'] as [string, string, string])),
  ['--tinta-4', '--fondo', 'texto secundario (metadatos, marcadores de campo)'],
  ['--tinta-insignia', '--fondo-insignia', 'insignia'],
  ['--bien', '--fondo-bien', 'insignia «pasa»'],
  ['--mirar', '--fondo-mirar', 'insignia «a mirar»'],
  ['--falla', '--fondo-falla', 'insignia «falla»'],
  ['--acento-texto', '--acento-relleno', 'insignia de acento'],
  ['--tinta', '--acento-relleno', 'fila elegida del menú'],
  ['--sobre-acento', '--acento', 'botón'],
  ['--fondo', '--tinta', 'marca de elegido, botón oscuro'],
  ['--tinta', '--fondo-suave', 'botón secundario'],
  ['--tinta-3', '--visor-fondo', 'regla y leyenda del visor'],
  ['--visor-ejes', '--visor-fondo', 'ejes del visor'],
]
const CONTROLES: [string, string, string][] = [
  ['--raya-campo', '--fondo', 'borde de un campo'],
  ['--raya-tarjeta', '--fondo-bloque', 'borde de una tarjeta'],
  ['--acento', '--fondo', 'acento (foco, botón)'],
  ['--tinta-3', '--fondo', 'icono de un botón'],
]

test('contraste AA medido en claro y en oscuro, con los tres acentos (tabla en TALOS_SCREENSHOTS si se pide)', async ({ page, abrir }) => {
  test.setTimeout(180_000)
  await abrir(page)
  await abrirHoja(page)
  const tabla: string[] = ['| Tema | Acento | Par | Uso | Contraste | AA |', '|---|---|---|---|---|---|']
  const fallanOscuro: string[] = []
  const fallanGrises: string[] = []
  for (const tema of ['claro', 'oscuro'] as const) {
    await hoja(page).locator(`[data-hace="elegir-tema"][data-valor="${tema}"]`).click()
    for (const acento of ['azul', 'indigo', 'teja'] as const) {
      await hoja(page).locator(`[data-hace="elegir-acento"][data-valor="${acento}"]`).click()
      for (const r of await contraste(page, TEXTO)) {
        const ok = r.c >= 4.5
        tabla.push(`| ${tema} | ${acento} | ${r.par} | ${r.uso} | ${r.c.toFixed(2)} | ${ok ? 'sí' : 'no (≥ 4,5)'} |`)
        if (tema === 'oscuro' && !ok) fallanOscuro.push(`${acento}: ${r.par} ${r.c}`)
        if (/^--tinta-[34] /.test(r.par) && !ok) fallanGrises.push(`${tema} ${acento}: ${r.par} ${r.c}`)
      }
      for (const r of await contraste(page, CONTROLES)) {
        tabla.push(`| ${tema} | ${acento} | ${r.par} | ${r.uso} | ${r.c.toFixed(2)} | ${r.c >= 3 ? 'sí' : 'no (≥ 3)'} |`)
      }
    }
  }
  if (process.env.TALOS_SCREENSHOTS) writeFileSync(`${process.env.TALOS_SCREENSHOTS}/contraste.md`, `${tabla.join('\n')}\n`)
  // El tema oscuro es nuevo: todo su texto cumple AA (4,5) con los tres acentos.
  expect(fallanOscuro).toEqual([])
  // Los grises (terciario y metadatos) llegan a AA también en claro (#5f6572 desde U10-2; antes #737a88 y #a3aab6).
  expect(fallanGrises).toEqual([])
})
