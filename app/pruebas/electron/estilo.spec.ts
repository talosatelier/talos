// El estilo de la ventana con la app de verdad: se guarda, el siguiente arranque sale ya con él (página servida con
// sus atributos, sin parpadeo), y un fichero de ajustes de la versión anterior o con valores que esta no conoce cae en
// los de serie sin reventar. Cada prueba con su carpeta de datos temporal (nunca la del usuario).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { esperarDibujo, expect, lanzarApp, PEGA, test } from './ayuda.ts'
import { hoja, lanzarSuelta } from './ayuda-espacio.ts'

const leer = (datos: string) => JSON.parse(readFileSync(join(datos, 'ajustes.json'), 'utf8'))
const servida = (app: Awaited<ReturnType<typeof lanzarApp>>['app']) =>
  app.evaluate(async ({ session }) => (await session.defaultSession.fetch('talos://ventana/index.html')).text())

test('el estilo se guarda y el siguiente arranque sale ya con él: página servida con estilo, ambiente, intensidad y degradado', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  const args = ['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA]
  {
    const { app, ventana, errores } = await lanzarApp(args, { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      await ventana.locator('[data-hace="abrir-ajustes"]').click()
      await hoja(ventana).locator('[data-hace="elegir-estilo"][data-valor="marco"]').click()
      await hoja(ventana).locator('[data-hace="elegir-intensidad"]').fill('30')
      await expect.poll(() => leer(datos).intensidad).toBe(30)
      // Otro estilo con marco: la intensidad entra a 100.
      await hoja(ventana).locator('[data-hace="elegir-estilo"][data-valor="mesa"]').click()
      await hoja(ventana).locator('[data-hace="elegir-ambiente"][data-valor="orquidea"]').click()
      await hoja(ventana).locator('[data-hace="elegir-degradado"][data-valor="liso"]').click()
      await expect.poll(() => leer(datos)).toEqual({
        formato: 'talos-ventana-ajustes/1', tema: 'claro', acento: 'indigo', letra: 'normal', estilo: 'mesa', ambiente: 'orquidea', intensidad: 100, marco: 'liso', idioma: 'sistema',
      })
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  }
  const { app, ventana, errores } = await lanzarApp(args, { TALOS_VENTANA_DATOS: datos })
  try {
    // Antes de que corra nada de la página, el HTML servido ya trae el estilo.
    expect(await servida(app)).toMatch(/<html lang="es" data-tema="claro" [^>]*data-estilo="mesa" data-con-marco="si" data-ambiente="orquidea" data-intensidad="100" data-degradado="liso">/)
    await esperarDibujo(ventana)
    expect(await ventana.evaluate(() => document.documentElement.dataset.estilo)).toBe('mesa')
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

for (const [caso, contenido, esperado, aviso] of [
  ['de la versión anterior (sin estilo)', { tema: 'oscuro', acento: 'teja', letra: 'grande' },
    { tema: 'oscuro', acento: 'teja', estilo: 'hoy', intensidad: '100' }, null],
  ['con un estilo y una intensidad que esta versión no conoce, y un campo de más', { tema: 'oscuro', acento: 'teja', letra: 'grande', estilo: 'neon', ambiente: 'glaciar', intensidad: 400, marco: 'liso', columna: 'pildora' },
    { tema: 'oscuro', acento: 'teja', estilo: 'hoy', intensidad: '100' }, /estilo de la ventana, intensidad del marco/],
] as const) {
  test(`un fichero de ajustes ${caso} no impide arrancar: lo que se entiende se usa, lo demás de serie`, async ({ carpeta }) => {
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const datos = join(carpeta, 'datos')
    mkdirSync(datos, { recursive: true })
    writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', ...contenido }))
    const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible()
      const d = await ventana.evaluate(() => ({ ...document.documentElement.dataset }))
      expect({ tema: d.tema, acento: d.acento, estilo: d.estilo, intensidad: d.intensidad }).toEqual(esperado)
      if (aviso) {
        await expect(ventana.locator('[data-ajustes-aviso-barra]')).toBeVisible()
        await ventana.locator('[data-hace="abrir-ajustes"]').click()
        await expect(hoja(ventana).locator('[data-ajustes-aviso]')).toContainText(aviso)
      } else {
        await expect(ventana.locator('[data-ajustes-aviso-barra]')).toHaveCount(0)
      }
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  })
}

test('lo que no trae un fichero de ajustes viejo y lo que esta versión no conoce se apunta en el registro, con la ruta del fichero', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  mkdirSync(datos, { recursive: true })
  writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema: 'oscuro', acento: 'teja', letra: 'grande', columna: 'pildora' }))
  const r = await lanzarSuelta(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos }, 60_000, /\[talos\] the settings file[^\n]*\n/)
  expect(r.visto, r.salida).toBe(true)
  const linea = r.salida.split('\n').find((l) => l.startsWith('[talos] the settings file'))!
  expect(linea).toContain('does not have: window style, ambience, frame intensity, gradient or flat, language (the defaults are used)')
  expect(linea).toContain('has unknown fields, which are ignored: columna')
  expect(linea).toContain(join(datos, 'ajustes.json'))
  // Y el fichero no se toca solo por leerlo.
  expect(JSON.parse(readFileSync(join(datos, 'ajustes.json'), 'utf8')).columna).toBe('pildora')
})
