// Ajustes y «Abrir otro proyecto» con la app de verdad (Electron, sin pantalla) y el servidor de pega:
// - el tema se guarda en la carpeta de datos y el siguiente arranque sale ya con él (página servida con su tema y fondo
//   de la ventana), sin parpadeo;
// - un fichero de ajustes roto o de otra versión no impide arrancar: se dice y se usan los de fábrica;
// - abrir otro proyecto (diálogo del sistema sustituido en la prueba) y un reciente: el servicio viejo muere, queda uno;
// - carpeta que no es un proyecto: se dice y sigue el mismo servicio, sin recargar;
// - el nuevo no arranca: se vuelve al de antes y se dice;
// - la página no puede mandar una ruta.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { esperarDibujo, expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'
import { abrirEspacio, dialogoDevuelve, espacioDeLaPagina, esperarMuerto, esperarProyecto, hijos, hoja, servicio } from './ayuda-espacio.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const QUISQUILLOSO = join(RAIZ, 'pruebas', 'electron', 'servidor-quisquilloso.mjs')

test('el tema se guarda y el siguiente arranque sale ya con él: página servida con su tema y fondo de la ventana', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  const args = ['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA]
  {
    const { app, ventana } = await lanzarApp(args, { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      expect(await ventana.evaluate(() => document.documentElement.dataset.tema)).toBe('claro')
      await ventana.locator('[data-hace="abrir-ajustes"]').click()
      for (const [que, valor] of [['elegir-tema', 'oscuro'], ['elegir-acento', 'teja'], ['elegir-letra', 'grande']]) {
        await hoja(ventana).locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
      }
      await expect.poll(() => existsSync(join(datos, 'ajustes.json')) && JSON.parse(readFileSync(join(datos, 'ajustes.json'), 'utf8')))
        .toEqual({ formato: 'talos-ventana-ajustes/1', tema: 'oscuro', acento: 'teja', letra: 'grande', estilo: 'hoy', ambiente: 'indigo', intensidad: 100, marco: 'degradado', idioma: 'sistema' })
      expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.getBackgroundColor())).toBe('#060607')
    } finally {
      await app.close()
    }
  }
  const { app, ventana, errores } = await lanzarApp(args, { TALOS_VENTANA_DATOS: datos })
  try {
    // Antes de que corra nada de la página: la ventana ya es oscura y el HTML servido ya trae el tema.
    expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.getBackgroundColor())).toBe('#060607')
    const html = await app.evaluate(async ({ session }) => (await session.defaultSession.fetch('talos://ventana/index.html')).text())
    expect(html).toMatch(/<html lang="es" data-tema="oscuro" data-tema-elegido="oscuro" data-acento="teja" data-letra="grande" data-estilo="hoy" data-con-marco="no" data-ambiente="indigo" data-intensidad="100" data-degradado="degradado">/)
    await esperarDibujo(ventana)
    expect(await ventana.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe('rgb(6, 6, 7)')
    expect(await ventana.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--acento').trim())).toBe('#c4501b')
    // El visor también: su fondo es el del tema oscuro.
    const px = await ventana.evaluate(() => (window as any).__talosPruebas.visor.colorEn(3, 3) as number[])
    expect(px.every((c) => c < 20), String(px)).toBe(true)
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

for (const [caso, contenido, dice] of [
  ['roto', '{"formato": "talos-ventana-ajustes/1", "tema": ', 'no se entiende'],
  ['de otra versión', JSON.stringify({ formato: 'talos-ventana-ajustes/7', tema: 'oscuro', acento: 'teja', letra: 'grande' }), 'otra versión'],
] as const) {
  test(`un fichero de ajustes ${caso} no impide arrancar: se dice, se usan los de fábrica y al guardar se aparta`, async ({ carpeta }) => {
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const datos = join(carpeta, 'datos')
    mkdirSync(datos, { recursive: true })
    writeFileSync(join(datos, 'ajustes.json'), contenido)
    const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible()
      expect(await ventana.evaluate(() => document.documentElement.dataset.tema)).toBe('claro')
      await expect(ventana.locator('[data-ajustes-aviso-barra]')).toBeVisible()
      await ventana.locator('[data-hace="abrir-ajustes"]').click()
      await expect(hoja(ventana).locator('[data-ajustes-aviso]')).toContainText(dice)
      await hoja(ventana).locator('[data-hace="elegir-tema"][data-valor="oscuro"]').click()
      await expect.poll(() => readFileSync(join(datos, 'ajustes.json'), 'utf8')).toContain('"oscuro"')
      expect(readFileSync(join(datos, 'ajustes.json.anterior'), 'utf8')).toBe(contenido)
      await expect(ventana.locator('[data-ajustes-aviso-barra]')).toHaveCount(0)
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  })
}

test('abrir otro proyecto con el diálogo y volver por los recientes: el servicio viejo muere y solo queda uno', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  // Al irse la página vieja, Chromium apunta como error el flujo de eventos cortado a medias (lo mismo pasa al
  // recargar): se admite solo ese, del flujo de eventos y como mucho uno por cambio. Cualquier otro error, falla.
  const errores: string[] = []
  ventana.on('console', (m) => {
    if (m.type() !== 'error') return
    const cortado = m.text() === 'Failed to load resource: net::ERR_INCOMPLETE_CHUNKED_ENCODING' && /^http:\/\/127\.0\.0\.1:\d+\/api\/v1\/eventos$/.test(m.location().url)
    errores.push(cortado ? 'flujo de eventos cortado al irse la página' : `${m.text()} (${m.location().url})`)
  })
  try {
    await esperarDibujo(ventana)
    const pidA = (await servicio(app))!
    expect(await hijos(app)).toEqual([pidA])
    await dialogoDevuelve(app, b.proyecto)
    await abrirEspacio(ventana)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    await esperarProyecto(ventana, b.proyecto)
    await esperarMuerto(pidA)
    const pidB = (await servicio(app))!
    expect(pidB).not.toBe(pidA)
    expect(await hijos(app)).toEqual([pidB])
    // Sin elegir estado, el de la convención (la carpeta «estado» junto al proyecto), y la hoja lo dice.
    const e = await espacioDeLaPagina(ventana)
    expect([e.proyecto, e.estado, e.origenEstado]).toEqual([b.proyecto, b.estado, 'convencion'])
    await abrirEspacio(ventana)
    await expect(hoja(ventana).locator('[data-carpeta-estado]')).toHaveText(b.estado)
    await expect(hoja(ventana)).toContainText('por convención')
    // Los recientes: el abierto arriba; el de antes, con su botón (sin ruta: por su id).
    expect(e.recientes.map((r: any) => r.proyecto)).toEqual([b.proyecto, a.proyecto])
    await hoja(ventana).locator('[data-hace="abrir-reciente"]').click()
    await esperarProyecto(ventana, a.proyecto)
    await esperarMuerto(pidB)
    const pidA2 = (await servicio(app))!
    expect(await hijos(app)).toEqual([pidA2])
    const e2 = await espacioDeLaPagina(ventana)
    expect([e2.proyecto, e2.estado, e2.origenEstado]).toEqual([a.proyecto, a.estado, 'reciente'])
    expect(await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())).toEqual([])
    expect(errores.filter((e) => e !== 'flujo de eventos cortado al irse la página')).toEqual([])
    expect(errores.length).toBeLessThanOrEqual(2)
  } finally {
    const pid = await servicio(app).catch(() => null)
    await app.close()
    if (pid !== null) await esperarMuerto(pid)
  }
})

test('una carpeta que no es un proyecto se dice y sigue el mismo servicio, sin recargar; cancelar no hace nada', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const mala = join(carpeta, 'mala')
  mkdirSync(mala)
  writeFileSync(join(mala, 'algo.json'), '{"formato": "otra-cosa/1"}')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  try {
    await esperarDibujo(ventana)
    const pid = await servicio(app)
    await ventana.evaluate(() => { (window as any).__sinRecargar = true })
    await abrirEspacio(ventana)
    await dialogoDevuelve(app, mala)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText('Sigues con el de antes')
    await dialogoDevuelve(app, null)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    await expect.poll(() => app.evaluate(() => (globalThis as any).__dialogos)).toBe(2)
    // Una carpeta de estado que no vale tampoco cambia nada.
    await dialogoDevuelve(app, mala)
    await hoja(ventana).locator('[data-hace="cambiar-estado"]').click()
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText('Sigue la de antes')
    expect(await ventana.evaluate(() => (window as any).__sinRecargar)).toBe(true)
    expect(await servicio(app)).toBe(pid)
    expect(await hijos(app)).toEqual([pid])
    expect((await espacioDeLaPagina(ventana)).proyecto).toBe(a.proyecto)
  } finally {
    await app.close()
  }
})

test('si el proyecto nuevo no arranca se vuelve al de antes, se dice y no queda ningún servicio de más', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  writeFileSync(join(b.proyecto, 'NO_ARRANCA'), '')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', QUISQUILLOSO])
  try {
    await esperarDibujo(ventana)
    const pidA = (await servicio(app))!
    await dialogoDevuelve(app, b.proyecto)
    await abrirEspacio(ventana)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    // La ventana se recarga con el de antes y abre sola los ajustes con lo que pasó.
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText(`No se pudo abrir ${b.proyecto}`, { timeout: 60_000 })
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText(`Sigues con ${a.proyecto}`)
    await esperarProyecto(ventana, a.proyecto)
    expect((await espacioDeLaPagina(ventana)).proyecto).toBe(a.proyecto)
    await esperarMuerto(pidA)
    const pid = (await servicio(app))!
    expect(await hijos(app)).toEqual([pid])
    // El aviso se enseña una vez: recargar no vuelve a abrir la hoja.
    await ventana.reload()
    await esperarDibujo(ventana)
    await expect(hoja(ventana)).toHaveCount(0)
  } finally {
    await app.close()
  }
})

test('la página no puede mandar una ruta: ni a «Abrir otro…» ni a los recientes', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  try {
    await esperarDibujo(ventana)
    const pid = await servicio(app)
    await dialogoDevuelve(app, null)
    // Una ruta buena (otro proyecto de verdad) mandada por la página no se usa.
    const r = await ventana.evaluate(async (p) => {
      const t = (window as any).talos
      return [await t.abrirReciente(p), await t.abrirReciente({ proyecto: p }), await t.abrirProyecto(p), await t.cambiarEstado(p)]
    }, b.proyecto)
    expect(r[0]).toEqual({ ok: false, texto: 'Ese proyecto no está en la lista de recientes.' })
    expect(r[1]).toEqual({ ok: false, texto: 'Ese proyecto no está en la lista de recientes.' })
    expect(r[2]).toEqual({ ok: false, texto: null })
    expect(r[3]).toEqual({ ok: false, texto: null })
    expect(await app.evaluate(() => (globalThis as any).__dialogos)).toBe(2)
    expect(await servicio(app)).toBe(pid)
    expect((await espacioDeLaPagina(ventana)).proyecto).toBe(a.proyecto)
    // Ajustes que no son de la lista no se guardan.
    expect(await ventana.evaluate(() => (window as any).talos.guardarAjustes({ tema: '../../x', acento: 'azul', letra: 'normal' })))
      .toEqual({ ok: false, texto: 'Esos ajustes no se entienden: no se guardan.' })
  } finally {
    await app.close()
  }
})
