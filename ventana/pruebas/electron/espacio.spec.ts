// Ajustes y «abrir otro proyecto» con la app de verdad ante lo raro (revisión adversarial U10): la caída del servicio
// en medio de un cambio, una segunda app, el fichero cambiado por fuera, una carpeta de datos de solo lectura, el tema
// del sistema, un reciente que ya no existe, abrir sin proyecto, y que el cambio espere al servicio viejo y olvide la
// vista del proyecto de antes; y los recientes en la pantalla sin proyecto. Cada una con su carpeta de datos temporal
// (nunca la del usuario).
import { chmodSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { anadirReciente, cargarRecientes, guardarRecientes, type Reciente } from '../../electron/proyectos.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import type { ElectronApplication } from '@playwright/test'
import { esperarDibujo, expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'
import {
  abrirEspacio, comprobadoresDe, dialogoDevuelve, discoParado, espacioDeLaPagina, esperarMuerto, esperarProyecto, HAY_FUSE, hijos, hoja, lanzarSuelta, procesosCon,
  servicio, serviciosDe, tardaElPrincipal,
} from './ayuda-espacio.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const CAE = join(RAIZ, 'pruebas', 'electron', 'servidor-cae.mjs')
const QUISQUILLOSO = join(RAIZ, 'pruebas', 'electron', 'servidor-quisquilloso.mjs')
const LENTO = join(RAIZ, 'pruebas', 'electron', 'servidor-lento.mjs')
const fondoNativo = (app: any) => app.evaluate(({ BrowserWindow }: any) => BrowserWindow.getAllWindows()[0]!.getBackgroundColor().toLowerCase())

test('si el servicio se cae y se abre otro proyecto mientras espera para rearrancar, queda un solo servicio, del nuevo', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  // La espera del rearranque, larga: el proyecto nuevo ya ha arrancado cuando la espera acaba.
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', CAE], { TALOS_VENTANA_REARRANQUE_MS: '15000' })
  try {
    await esperarDibujo(ventana)
    await dialogoDevuelve(app, b.proyecto)
    writeFileSync(join(a.proyecto, 'CAER_AHORA'), '')
    await expect.poll(() => servicio(app), { intervals: [10], timeout: 10_000 }).toBe(null)
    rmSync(join(a.proyecto, 'CAER_AHORA'))
    expect(await app.evaluate(() => (globalThis as any).__talos.rearranquesEnEspera())).toBe(1)
    await ventana.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    await esperarProyecto(ventana, b.proyecto)
    // Hasta que la espera del rearranque haya acabado (y decidido que ya no toca).
    await expect.poll(() => app.evaluate(() => (globalThis as any).__talos.rearranquesEnEspera()), { timeout: 45_000 }).toBe(0)
    const vivos = await hijos(app)
    expect(vivos).toHaveLength(1)
    expect(vivos).toEqual([await servicio(app)])
    expect(serviciosDe(carpeta).map((s) => s.split(' ')[1])).toEqual([b.proyecto])
  } finally {
    await app.close()
  }
  expect(serviciosDe(carpeta)).toEqual([])
})

test('una segunda app con la misma carpeta de datos no abre ventana: la que hay abre su proyecto (comprobado) o lo dice', async ({ carpeta }) => {
  test.setTimeout(300_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const mala = join(carpeta, 'mala')
  mkdirSync(mala)
  const datos = join(carpeta, 'datos')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    await esperarDibujo(ventana)
    const pidA = (await servicio(app))!
    // 1) Sin proyecto: sale sin abrir nada; la primera sigue igual.
    const sinNada = await lanzarSuelta(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    expect(sinNada.codigo, sinNada.salida).toBe(0)
    await expect.poll(() => app.evaluate(() => (globalThis as any).__talos.otrasInstancias().length)).toBe(1)
    expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)).toBe(1)
    expect(await servicio(app)).toBe(pidA)
    // 2) Con una carpeta que no es un proyecto: no se cambia nada y la ventana lo dice.
    const conMala = await lanzarSuelta(['--proyecto', mala, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    expect(conMala.codigo, conMala.salida).toBe(0)
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText('no es un proyecto de TALOS', { timeout: 60_000 })
    expect(await servicio(app)).toBe(pidA)
    expect((await espacioDeLaPagina(ventana)).proyecto).toBe(a.proyecto)
    await ventana.keyboard.press('Escape')
    // 3) Con otro proyecto bueno: la primera lo abre (un solo servicio, el viejo muerto) y sigue con una sola ventana.
    const conB = await lanzarSuelta(['--proyecto', b.proyecto, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    expect(conB.codigo, conB.salida).toBe(0)
    await esperarProyecto(ventana, b.proyecto)
    await esperarMuerto(pidA)
    expect(await hijos(app)).toEqual([await servicio(app)])
    expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)).toBe(1)
    const e = await espacioDeLaPagina(ventana)
    expect([e.proyecto, e.estado, e.origenEstado]).toEqual([b.proyecto, b.estado, 'convencion'])
    expect(e.recientes.map((r: any) => r.proyecto)).toEqual([b.proyecto, a.proyecto])
  } finally {
    await app.close()
  }
})

test('una segunda app que pide una carpeta que no es un proyecto, o una carpeta de estado que no vale, lo dice sin recargar la ventana: la simulación o el resultado abiertos siguen, con la misma cámara', async ({ carpeta }) => {
  test.setTimeout(300_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const mala = join(carpeta, 'mala')
  mkdirSync(mala)
  mkdirSync(join(b.proyecto, 'sub'))
  const datos = join(carpeta, 'datos')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  // Lo que una recarga perdería: la página misma (su origen de tiempo), la simulación y el resultado abiertos, la cámara.
  const vista = () => ventana.evaluate(() => {
    const p = (window as any).__talosPruebas
    const c = p.visor.camaraActual()
    return {
      pagina: performance.timeOrigin,
      simulacion: p.visor.simulacionAbierta()?.id ?? null,
      resultado: document.querySelector('[data-recibo-abierto]')?.getAttribute('data-recibo-abierto') ?? null,
      camara: [...c.posicion, ...c.objetivo].map((x: number) => Math.round(x * 1000) / 1000).join(','),
    }
  })
  try {
    await esperarDibujo(ventana)
    const pidA = await servicio(app)
    for (const caso of ['simulación abierta; carpeta que no es un proyecto', 'resultado abierto; carpeta de estado que no vale'] as const) {
      if (caso.startsWith('simulación')) {
        const cab = ventana.locator('.lista-cuerpos__cabecera')
        if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
        await ventana.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
        await ventana.locator('[data-hace="desplegar-tipo"]').click()
        await ventana.locator('[data-hace="abrir-simulacion"][data-simulacion="tapa_tensiones"]').click()
        await expect.poll(() => vista().then((v) => v.simulacion)).toBe('tapa_tensiones')
        // La cámara, girada a mano.
        const lienzo = (await ventana.locator('.visor canvas').first().boundingBox())!
        await ventana.mouse.move(lienzo.x + lienzo.width * 0.6, lienzo.y + lienzo.height * 0.6)
        await ventana.mouse.down()
        await ventana.mouse.move(lienzo.x + lienzo.width * 0.45, lienzo.y + lienzo.height * 0.5, { steps: 8 })
        await ventana.mouse.up()
      } else {
        await ventana.locator('.panel--derecha button[data-orden="encaja"]').first().click()
        await expect(ventana.locator('[data-recibo-abierto]')).toBeVisible()
      }
      const antes = await vista()
      expect(antes.simulacion ?? antes.resultado, caso).not.toBe(null)
      const args = caso.startsWith('simulación') ? ['--proyecto', mala] : ['--proyecto', b.proyecto, '--estado', join(b.proyecto, 'sub')]
      const dice = caso.startsWith('simulación') ? 'no es un proyecto de TALOS' : 'La carpeta de estado no puede estar dentro del proyecto'
      const otra = await lanzarSuelta([...args, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
      expect(otra.codigo, otra.salida).toBe(0)
      // El aviso de siempre: la hoja se abre en «Espacio de trabajo» y lo dice, con «Sigues con el de antes».
      const aviso = hoja(ventana).locator('[data-espacio-aviso][data-aviso-de="principal"]')
      await expect(aviso, caso).toContainText(dice, { timeout: 60_000 })
      await expect(aviso, caso).toContainText('Sigues con el de antes.')
      expect(await vista(), caso).toEqual(antes)
      expect(await servicio(app)).toBe(pidA)
      await ventana.keyboard.press('Escape')
      await expect(hoja(ventana)).toHaveCount(0)
      expect(await vista(), `${caso}: tras cerrar la hoja`).toEqual(antes)
      // Lo deja como estaba para el caso siguiente.
      if (antes.simulacion) await ventana.keyboard.press('Escape')
    }
  } finally {
    await app.close()
  }
})

test('dos apps con carpetas de datos distintas no se estorban: cada una con su ventana y su servicio', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const uno = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  try {
    const dos = await lanzarApp(['--proyecto', b.proyecto, '--estado', b.estado, '--servidor', PEGA])
    try {
      await esperarDibujo(uno.ventana)
      await esperarDibujo(dos.ventana)
      expect((await espacioDeLaPagina(uno.ventana)).proyecto).toBe(a.proyecto)
      expect((await espacioDeLaPagina(dos.ventana)).proyecto).toBe(b.proyecto)
      expect(await hijos(uno.app)).toHaveLength(1)
      expect(await hijos(dos.app)).toHaveLength(1)
    } finally {
      await dos.app.close()
    }
  } finally {
    await uno.app.close()
  }
})

test('al arrancar se borran los temporales que dejó un cierre a mitad de guardar; lo demás de la carpeta de datos sigue', async ({ carpeta }) => {
  const a = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  mkdirSync(datos, { recursive: true })
  writeFileSync(join(datos, 'ajustes.json.4242.7.tmp'), '{"formato":"talos-ventana-aj')
  writeFileSync(join(datos, 'recientes.json.4242.8.tmp'), '')
  writeFileSync(join(datos, 'otra-cosa.json.1.2.tmp'), 'de otro')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    await esperarDibujo(ventana)
    const quedan = readdirSync(datos).filter((n) => n.endsWith('.tmp'))
    expect(quedan).toEqual(['otra-cosa.json.1.2.tmp'])
  } finally {
    await app.close()
  }
})

test('guardar un ajuste no pisa lo que se cambió por fuera en el fichero (solo cambia ese ajuste)', async ({ carpeta }) => {
  const a = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    await esperarDibujo(ventana)
    writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema: 'oscuro', acento: 'teja', letra: 'normal' }))
    await ventana.locator('[data-hace="abrir-ajustes"]').click()
    await hoja(ventana).locator('[data-hace="elegir-letra"][data-valor="grande"]').click()
    await expect.poll(() => JSON.parse(readFileSync(join(datos, 'ajustes.json'), 'utf8')).letra).toBe('grande')
    expect(JSON.parse(readFileSync(join(datos, 'ajustes.json'), 'utf8'))).toMatchObject({ tema: 'oscuro', acento: 'teja', letra: 'grande' })
  } finally {
    await app.close()
  }
})

test('«Abrir» de un reciente que ya no existe dice por qué junto a su botón, también con el buscador puesto', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  try {
    await esperarDibujo(ventana)
    await dialogoDevuelve(app, b.proyecto)
    await ventana.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    await esperarProyecto(ventana, b.proyecto)
    rmSync(join(carpeta, 'a'), { recursive: true, force: true })
    for (const busca of ['recientes', '']) {
      await ventana.keyboard.press('Control+,')
      if (busca) await hoja(ventana).getByRole('searchbox').fill(busca)
      else await abrirEspacio(ventana)
      const boton = hoja(ventana).locator('[data-hace="abrir-reciente"]')
      await expect(boton).toHaveCount(1)
      await boton.click()
      const aviso = hoja(ventana).locator('[data-espacio-aviso]')
      await expect(aviso).toBeVisible()
      await expect(aviso).toContainText('no existe')
      await expect(aviso).toBeInViewport()
      // Justo debajo de la fila de su botón.
      const cb = (await boton.boundingBox())!
      const ca = (await aviso.boundingBox())!
      expect(ca.y).toBeGreaterThan(cb.y)
      expect(ca.y - (cb.y + cb.height)).toBeLessThan(60)
      await ventana.keyboard.press('Escape')
      await expect(hoja(ventana)).toHaveCount(0)
    }
  } finally {
    await app.close()
  }
})

test('si el nuevo no arranca y el de antes tampoco, la ventana lo dice tal cual (no «sigues con…») y no queda ningún servicio', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  writeFileSync(join(b.proyecto, 'NO_ARRANCA'), '')
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', QUISQUILLOSO])
  try {
    await esperarDibujo(ventana)
    // El de antes deja de poder arrancar (con su servicio vivo todavía).
    writeFileSync(join(a.proyecto, 'NO_ARRANCA'), '')
    await dialogoDevuelve(app, b.proyecto)
    await ventana.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    const pantalla = ventana.locator('[data-sin-servicio]')
    await expect(pantalla).toBeVisible({ timeout: 60_000 })
    await expect(pantalla.locator('[data-espacio-aviso]')).toContainText(`No se pudo abrir ${b.proyecto}`, { timeout: 60_000 })
    await expect(pantalla.locator('[data-espacio-aviso]')).toContainText('tampoco volvió a arrancar')
    await expect(pantalla).not.toContainText('Sigues con')
    expect(await hijos(app)).toEqual([])
  } finally {
    await app.close()
  }
})

test('si la carpeta de datos deja de poderse escribir: el error de guardar se dice en llano y el fondo de la ventana sigue al tema', async ({ carpeta }) => {
  const a = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  mkdirSync(datos)
  writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema: 'oscuro', acento: 'teja', letra: 'normal' }))
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  const registro: string[] = []
  app.process().stderr?.on('data', (b) => registro.push(String(b)))
  try {
    await esperarDibujo(ventana)
    expect(await fondoNativo(app)).toBe('#060607')
    // Con la app abierta, la carpeta pasa a solo lectura (Chromium no arranca con ella así desde el principio).
    chmodSync(datos, 0o555)
    await ventana.locator('[data-hace="abrir-ajustes"]').click()
    await hoja(ventana).locator('[data-hace="elegir-tema"][data-valor="claro"]').click()
    const error = hoja(ventana).locator('[data-ajustes-error]')
    await expect(error).toBeVisible()
    const texto = await error.innerText()
    expect(texto).toMatch(/permiso/)
    expect(texto).toMatch(/hasta cerrar/)
    for (const no of ['/', 'EACCES', '.tmp', 'permission denied', 'Error']) expect(texto, no).not.toContain(no)
    // La página pasó a claro: el fondo de la ventana nativa también, aunque no se guardara.
    expect(await ventana.evaluate(() => document.documentElement.dataset.tema)).toBe('claro')
    await expect.poll(() => fondoNativo(app)).toBe('#ffffff')
    // El detalle va al registro.
    await expect.poll(() => registro.join('')).toContain('EACCES')
  } finally {
    chmodSync(datos, 0o755)
    await app.close()
  }
})

test('con la carpeta de datos de solo lectura, el error de guardar se ve entero sin desplazar a mano al cambiar la letra o el acento (abajo de la hoja), a 1366 × 768 y 1920 × 1080, con y sin marco', async ({ carpeta }) => {
  test.setTimeout(300_000)
  const a = crearProyecto(join(carpeta, 'p'), 'completo')
  const fuera: string[] = []
  for (const tamano of ['1366x768', '1920x1080']) {
    const datos = join(carpeta, `datos-${tamano}`)
    mkdirSync(datos)
    const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA, '--tamano', tamano], { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      await ventana.locator('[data-hace="abrir-ajustes"]').click()
      const error = hoja(ventana).locator('[data-ajustes-error]')
      for (const estilo of ['hoy', 'marco']) {
        for (const [que, valor, vuelta] of [['elegir-letra', 'grande', 'normal'], ['elegir-acento', 'teja', 'indigo']] as const) {
          // De partida, guardado bien (sin error de antes), con el estilo puesto y la hoja arriba del todo, como al abrirla.
          chmodSync(datos, 0o755)
          await hoja(ventana).locator(`[data-hace="elegir-estilo"][data-valor="${estilo}"]`).click()
          await hoja(ventana).locator(`[data-hace="${que}"][data-valor="${vuelta}"]`).click()
          await expect(error).toHaveCount(0)
          chmodSync(datos, 0o555)
          await hoja(ventana).locator('.hoja-cuerpo').evaluate((e) => { e.scrollTop = 0 })
          // Playwright desplaza hasta el control, como haría la mano; después, nada.
          await hoja(ventana).locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
          await expect(error).toHaveCount(1)
          await ventana.evaluate(() => new Promise<void>((listo) => requestAnimationFrame(() => requestAnimationFrame(() => listo()))))
          // Lo que se ve de él dentro del cuerpo de la hoja y de la ventana, y que nada lo tape (centro y esquinas).
          const visto = await error.evaluate((e) => {
            const b = e.getBoundingClientRect()
            const c = e.closest('.hoja-cuerpo')!.getBoundingClientRect()
            const l = Math.max(0, c.left), t = Math.max(0, c.top), r = Math.min(innerWidth, c.right), d = Math.min(innerHeight, c.bottom)
            const area = Math.max(0, Math.min(b.right, r) - Math.max(b.left, l)) * Math.max(0, Math.min(b.bottom, d) - Math.max(b.top, t))
            const puntos = [[(b.left + b.right) / 2, (b.top + b.bottom) / 2], [b.left + 2, b.top + 2], [b.right - 2, b.top + 2], [b.left + 2, b.bottom - 2], [b.right - 2, b.bottom - 2]]
            const tapado = puntos.filter(([x, y]) => { const q = document.elementFromPoint(x!, y!); return !q || !(q === e || e.contains(q)) }).length
            return { fraccion: Math.round((area / (b.width * b.height)) * 100) / 100, tapado }
          })
          if (visto.fraccion < 1 || visto.tapado > 0) fuera.push(`${tamano} · ${estilo} · ${valor}: se ve ${visto.fraccion}, ${visto.tapado} de 5 puntos tapados`)
        }
      }
    } finally {
      chmodSync(datos, 0o755)
      await app.close()
    }
  }
  expect(fuera).toEqual([])
})

test('con la carpeta de datos de solo lectura desde el principio la app arranca igual (sin cerrojo de una sola instancia)', async ({ carpeta }) => {
  const datos = join(carpeta, 'datos')
  mkdirSync(datos)
  chmodSync(datos, 0o555)
  try {
    // Sin proyecto (no arranca ningún servicio): a los 15 s sigue viva; con el cerrojo fallido habría salido sola.
    const r = await lanzarSuelta(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos }, 15_000)
    expect(r.codigo, r.salida).toBe(null)
    expect(r.salida).toContain('sin cerrojo de una sola instancia')
  } finally {
    chmodSync(datos, 0o755)
  }
})

test('«como el sistema» lo decide el sistema del proceso principal: página servida, fondo nativo y página siguen al sistema', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(carpeta, 'completo')
  const datos = join(carpeta, 'datos')
  mkdirSync(datos)
  writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema: 'sistema', acento: 'teja', letra: 'normal' }))
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  const servida = () => app.evaluate(async ({ session }) => (await session.defaultSession.fetch('talos://ventana/index.html')).text())
  try {
    await esperarDibujo(ventana)
    for (const [fuente, tema, fondo] of [['dark', 'oscuro', '#060607'], ['light', 'claro', '#ffffff'], ['dark', 'oscuro', '#060607']] as const) {
      await app.evaluate(({ nativeTheme }, f) => { nativeTheme.themeSource = f }, fuente)
      await expect.poll(() => ventana.evaluate(() => document.documentElement.dataset.tema), { message: fuente }).toBe(tema)
      await expect.poll(() => fondoNativo(app), { message: fuente }).toBe(fondo)
      expect(await servida()).toContain(`data-tema="${tema}" data-tema-elegido="sistema"`)
    }
    // Y al recargar, la página sale ya como el sistema (sin que la JS la corrija después).
    await ventana.reload()
    await esperarDibujo(ventana)
    expect(await ventana.evaluate(() => document.documentElement.dataset.tema)).toBe('oscuro')
  } finally {
    await app.close()
  }
})

test('sin proyecto, la pantalla ofrece abrir uno; con el diálogo se abre y arranca', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana } = await lanzarApp(['--servidor', PEGA])
  try {
    const pantalla = ventana.locator('[data-sin-servicio="sin_proyecto"]')
    await expect(pantalla).toBeVisible({ timeout: 60_000 })
    await dialogoDevuelve(app, b.proyecto)
    await pantalla.locator('[data-hace="abrir-proyecto"]').click()
    await esperarProyecto(ventana, b.proyecto)
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 60_000 })
  } finally {
    await app.close()
  }
})

test('sin proyecto, una segunda app con una carpeta que no es un proyecto lo dice en la pantalla, sin recargarla', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const mala = join(carpeta, 'mala')
  mkdirSync(mala)
  const datos = join(carpeta, 'datos')
  const { app, ventana } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    const pantalla = ventana.locator('[data-sin-servicio="sin_proyecto"]')
    await expect(pantalla).toBeVisible({ timeout: 60_000 })
    const pagina = await ventana.evaluate(() => performance.timeOrigin)
    const otra = await lanzarSuelta(['--proyecto', mala, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    expect(otra.codigo, otra.salida).toBe(0)
    await expect(pantalla.locator('[data-espacio-aviso][data-aviso-de="principal"]')).toContainText('no es un proyecto de TALOS', { timeout: 60_000 })
    expect(await ventana.evaluate(() => performance.timeOrigin)).toBe(pagina)
  } finally {
    await app.close()
  }
})

/**
 * `n` proyectos sintéticos (con eñes y espacios en la ruta) apuntados como recientes en `datos` con el mismo código que
 * usa la app (el último, el primero de la lista). Devuelve las carpetas de proyecto en el orden de la lista.
 */
function conRecientes(carpeta: string, datos: string, n: number): string[] {
  let lista: Reciente[] = []
  for (let i = 0; i < n; i++) {
    const p = crearProyecto(join(carpeta, `diseño ${i + 1}`), 'completo')
    lista = anadirReciente(lista, p.proyecto, i % 2 === 0 ? p.estado : null, new Date(Date.UTC(2026, 11, 1, 10, i)).toISOString())
  }
  guardarRecientes(datos, lista)
  return lista.map((r) => r.proyecto)
}

const recientesDeLaPantalla = (v: any) => v.locator('[data-sin-servicio="sin_proyecto"] [data-reciente-pantalla]')

test('sin proyecto y con recientes, la pantalla vacía los enseña como Ajustes (los mismos, en su orden) y uno se abre con el ratón', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const datos = join(carpeta, 'datos')
  const proyectos = conRecientes(carpeta, datos, 3)
  const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    await expect(ventana.locator('[data-sin-servicio="sin_proyecto"]')).toBeVisible({ timeout: 60_000 })
    const filas = recientesDeLaPantalla(ventana)
    await expect(filas).toHaveCount(3)
    const enPantalla = await filas.evaluateAll((xs: Element[]) => xs.map((x) => x.getAttribute('data-reciente-pantalla')))
    const deLaApp = (await espacioDeLaPagina(ventana)).recientes.map((r: any) => r.id)
    expect(enPantalla).toEqual(deLaApp)
    for (const [i, p] of proyectos.entries()) await expect(filas.nth(i)).toContainText(p)
    await abrirEspacio(ventana)
    const enAjustes = await hoja(ventana).locator('[data-hace="abrir-reciente"]').evaluateAll((xs: Element[]) => xs.map((x) => x.getAttribute('data-reciente')))
    expect(enAjustes).toEqual(deLaApp)
    await ventana.keyboard.press('Escape')
    await filas.nth(1).getByRole('button').click()
    await esperarProyecto(ventana, proyectos[1]!)
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 60_000 })
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test('los recientes de la pantalla vacía se abren con el teclado (Tab hasta uno y Intro)', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const datos = join(carpeta, 'datos')
  const proyectos = conRecientes(carpeta, datos, 2)
  const { app, ventana } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    const filas = recientesDeLaPantalla(ventana)
    await expect(filas).toHaveCount(2, { timeout: 60_000 })
    const boton = filas.nth(1).getByRole('button')
    for (let i = 0; i < 40 && !(await boton.evaluate((b: Element) => b === document.activeElement)); i++) await ventana.keyboard.press('Tab')
    await expect(boton).toBeFocused()
    await ventana.keyboard.press('Enter')
    await esperarProyecto(ventana, proyectos[1]!)
  } finally {
    await app.close()
  }
})

test('con 8 recientes y uno cuya carpeta ya no está: se ven los 8, ese dice que ya no está y no se puede abrir, y los demás sí', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const datos = join(carpeta, 'datos')
  const proyectos = conRecientes(carpeta, datos, 8)
  rmSync(join(proyectos[3]!, '..'), { recursive: true, force: true })
  const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
  try {
    const filas = recientesDeLaPantalla(ventana)
    await expect(filas).toHaveCount(8, { timeout: 60_000 })
    const falta = filas.nth(3)
    await expect(falta).toHaveAttribute('data-falta', '')
    await expect(falta).toContainText('ya no está')
    await expect(falta).toContainText(proyectos[3]!)
    await expect(falta.getByRole('button')).toHaveCount(0)
    await expect(ventana.locator('[data-sin-servicio="sin_proyecto"] [data-falta]')).toHaveCount(1)
    // Todo cabe y se puede llegar a cada uno (la pantalla no se rompe con 8).
    await filas.nth(7).scrollIntoViewIfNeeded()
    await expect(filas.nth(7)).toBeInViewport()
    await filas.nth(7).getByRole('button').click()
    await esperarProyecto(ventana, proyectos[7]!)
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test.describe('un disco que no contesta (FUSE de verdad, pruebas/herramientas/disco-parado.py)', () => {
  test.skip(!HAY_FUSE, 'sin FUSE para usuarios en este equipo')
  let disco: { soltar: () => Promise<void> } | null = null
  test.afterEach(async () => {
    await disco?.soltar()
    disco = null
  })
  /** Lo peor que tarda en contestar el proceso principal, mirado cada 200 ms mientras `hasta` no acaba. */
  async function peorMientras(app: ElectronApplication, hasta: Promise<unknown>): Promise<number> {
    let peor = 0
    let acabado = false
    const fin = hasta.finally(() => { acabado = true })
    fin.catch(() => undefined)
    while (!acabado) {
      peor = Math.max(peor, await tardaElPrincipal(app))
      await new Promise((r) => setTimeout(r, 200))
    }
    await fin
    return peor
  }

  test('en los recientes no para la ventana: dice «no se sabe si sigue en el disco» (nunca «ya no está») y al pulsarlo lo dice sin colgarse', async ({ carpeta }) => {
    test.setTimeout(180_000)
    const datos = join(carpeta, 'datos')
    const proyectos = conRecientes(carpeta, datos, 2)
    const parado = join(carpeta, 'disco parado')
    disco = await discoParado(parado, 'nada')
    guardarRecientes(datos, anadirReciente(cargarRecientes(datos), parado, null, '2026-12-19T10:00:00.000Z'))
    const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    try {
      const filas = recientesDeLaPantalla(ventana)
      await expect(filas).toHaveCount(3, { timeout: 60_000 })
      const colgado = filas.nth(0)
      await expect(colgado).toHaveAttribute('data-no-contesta', '', { timeout: 15_000 })
      await expect(colgado).toContainText('no se sabe si sigue en el disco')
      await expect(colgado).not.toContainText('ya no está')
      await expect(colgado).not.toHaveAttribute('data-falta', '')
      await expect(ventana.locator('[data-sin-servicio="sin_proyecto"] [data-falta], [data-sin-servicio="sin_proyecto"] [data-no-contesta]')).toHaveCount(1)
      // Pulsarlo: lo dice junto a él, sin colgar la app (los otros se siguen abriendo).
      await colgado.getByRole('button').click()
      const peor = await peorMientras(app, expect(colgado.locator('[data-espacio-aviso]')).toContainText('no contesta', { timeout: 15_000 }))
      expect(peor, 'lo peor que tardó en contestar el proceso principal (ms)').toBeLessThan(1500)
      await filas.nth(1).getByRole('button').click()
      await esperarProyecto(ventana, proyectos[0]!)
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
    // Ninguno de los que miraban sobrevive a la app.
    await expect.poll(() => procesosCon(parado), { timeout: 10_000 }).toEqual([])
  })

  test('un reciente cuya carpeta parece estar (`test -d` dice que sí) pero no se deja leer: al abrirlo la app sigue viva, dice «no contesta» y se puede abrir otro', async ({ carpeta }) => {
    test.setTimeout(180_000)
    const datos = join(carpeta, 'datos')
    const proyectos = conRecientes(carpeta, datos, 1)
    const parado = join(carpeta, 'disco parado')
    disco = await discoParado(parado, 'raiz')
    guardarRecientes(datos, anadirReciente(cargarRecientes(datos), parado, null, '2026-12-19T10:00:00.000Z'))
    const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    try {
      const filas = recientesDeLaPantalla(ventana)
      await expect(filas).toHaveCount(2, { timeout: 60_000 })
      await new Promise((r) => setTimeout(r, 1000)) // lo que se sepa del disco ya ha llegado
      await expect(filas.nth(0), '`test -d` contesta: no lleva marca').not.toHaveAttribute('data-no-contesta', '')
      await filas.nth(0).getByRole('button').click()
      const aviso = filas.nth(0).locator('[data-espacio-aviso]')
      const peor = await peorMientras(app, expect(aviso).toContainText(`El disco de la carpeta del proyecto no contesta (no se sabe si sigue ahí): ${parado}`, { timeout: 15_000 }))
      expect(peor, 'lo peor que tardó en contestar el proceso principal (ms)').toBeLessThan(1500)
      // El que miraba se mata al vencer el plazo, con el disco aún parado.
      const principal = await app.evaluate(() => process.pid)
      await expect.poll(() => comprobadoresDe(principal), { timeout: 5000 }).toEqual([])
      await filas.nth(1).getByRole('button').click()
      await esperarProyecto(ventana, proyectos[0]!)
      expect(errores).toEqual([])
    } finally {
      await disco.soltar()
      await app.close()
    }
  })

  test('«Abrir otro…» con una carpeta de un disco parado, y quien la mira sin poder morir (estado D): la app sigue viva, lo dice, sigue con el de antes y se cierra', async ({ carpeta }) => {
    test.setTimeout(180_000)
    const a = crearProyecto(join(carpeta, 'a'), 'completo')
    const parado = join(carpeta, 'disco parado')
    disco = await discoParado(parado, 'raiz', true)
    const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
    let cerrada = false
    let colgados: number[] = []
    try {
      await esperarDibujo(ventana)
      await dialogoDevuelve(app, parado)
      await abrirEspacio(ventana)
      const pid = await servicio(app)
      await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
      const dice = expect(hoja(ventana)).toContainText(`El disco de la carpeta del proyecto no contesta (no se sabe si sigue ahí): ${parado} Sigues con el de antes.`, { timeout: 15_000 })
      expect(await peorMientras(app, dice), 'lo peor que tardó en contestar el proceso principal (ms)').toBeLessThan(1500)
      expect(await servicio(app)).toBe(pid)
      // El que mira sigue ahí (no se puede matar): pedirlo otra vez contesta ya, sin lanzar otro.
      const principal = await app.evaluate(() => process.pid)
      colgados = comprobadoresDe(principal)
      expect(colgados).toHaveLength(1)
      expect(readFileSync(`/proc/${colgados[0]}/stat`, 'utf8')).toMatch(/\) D /)
      const t0 = Date.now()
      const r = await ventana.evaluate(() => (window as any).talos.abrirProyecto())
      expect(r.texto).toContain('no contesta')
      expect(Date.now() - t0).toBeLessThan(2000)
      expect(comprobadoresDe(principal)).toEqual(colgados)
      // Y la app se cierra igual.
      const t1 = Date.now()
      await Promise.race([app.close(), new Promise((_, no) => setTimeout(() => no(new Error('la app no se cierra en 15 s')), 15_000))])
      cerrada = true
      expect(Date.now() - t1).toBeLessThan(15_000)
    } finally {
      await disco.soltar()
      if (!cerrada) await app.close()
    }
    // Al irse el disco, el que miraba también sale.
    await expect.poll(() => colgados.filter(vivo), { timeout: 10_000 }).toEqual([])
  })

  test('con el proyecto abierto en un disco que no contesta, «Abrir otro…» abre el diálogo sin decirle que empiece en ese disco (lo miraría desde el proceso principal)', async ({ carpeta }) => {
    test.setTimeout(120_000)
    const parado = join(carpeta, 'disco parado')
    disco = await discoParado(parado, 'nada')
    const { app, ventana } = await lanzarApp(['--proyecto', join(parado, 'proyecto'), '--servidor', PEGA], { TALOS_VENTANA_ESPERA_MS: '1500' })
    try {
      await expect(ventana.locator('[data-sin-servicio="no_arranca"]')).toBeVisible({ timeout: 30_000 })
      await app.evaluate(({ dialog }) => {
        dialog.showOpenDialog = (async (_v: unknown, o: unknown) => {
          ;(globalThis as any).__opciones = o
          return { canceled: true, filePaths: [] }
        }) as any
      })
      await ventana.locator('[data-hace="abrir-proyecto"]').first().click()
      await expect.poll(() => app.evaluate(() => (globalThis as any).__opciones?.title ?? null), { timeout: 10_000 }).toBe('Abrir otro proyecto de TALOS')
      expect(await app.evaluate(() => (globalThis as any).__opciones.defaultPath ?? null)).toBeNull()
    } finally {
      await disco.soltar()
      await app.close()
    }
  })

  test('otra instancia con un proyecto en un disco parado no mata a la primera: la segunda sale enseguida y la primera lo dice y sigue con lo suyo', async ({ carpeta }) => {
    test.setTimeout(180_000)
    const a = crearProyecto(join(carpeta, 'a'), 'completo')
    const datos = join(carpeta, 'datos')
    const parado = join(carpeta, 'disco parado')
    disco = await discoParado(parado, 'raiz')
    const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    const principal = await app.evaluate(() => process.pid)
    try {
      await esperarDibujo(ventana)
      const pid = (await servicio(app))!
      const t0 = Date.now()
      // Con el principal colgado, la segunda espera 20 s (el plazo de ProcessSingleton de Chromium) y mata a la primera.
      const segunda = await lanzarSuelta(['--proyecto', parado], { TALOS_VENTANA_DATOS: datos }, 40_000)
      const tardo = Date.now() - t0
      console.log(`[talos] la segunda instancia salió con ${segunda.codigo} a los ${tardo} ms; la primera ${vivo(principal) ? 'sigue viva' : 'HA MUERTO'}`)
      expect(vivo(principal), `la primera (${principal}) ha muerto`).toBe(true)
      expect(segunda.codigo, segunda.salida).toBe(0)
      expect(tardo).toBeLessThan(10_000)
      await expect.poll(() => ventana.evaluate(() => document.body.innerText), { timeout: 15_000 }).toContain(`El disco de la carpeta del proyecto no contesta (no se sabe si sigue ahí): ${parado}`)
      expect(await servicio(app)).toBe(pid)
      expect((await espacioDeLaPagina(ventana)).proyecto).toBe(a.proyecto)
    } finally {
      await disco.soltar()
      if (vivo(principal)) await app.close()
    }
  })
})

for (const [caso, preparar] of [
  ['sin fichero de ajustes ni de recientes (primer uso)', (_d: string) => undefined],
  ['con el fichero de recientes roto', (d: string) => { mkdirSync(d, { recursive: true }); writeFileSync(join(d, 'recientes.json'), '{"formato":"talos-ventana-recientes/1","recientes":[{') }],
  ['con el fichero de ajustes roto y sin recientes', (d: string) => { mkdirSync(d, { recursive: true }); writeFileSync(join(d, 'ajustes.json'), 'no es json') }],
] as const) {
  test(`${caso}: la pantalla vacía es la de siempre, sin lista de recientes`, async ({ carpeta }) => {
    const datos = join(carpeta, 'datos')
    preparar(datos)
    const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA], { TALOS_VENTANA_DATOS: datos })
    try {
      const pantalla = ventana.locator('[data-sin-servicio="sin_proyecto"]')
      await expect(pantalla).toContainText('No se ha abierto ningún proyecto.', { timeout: 60_000 })
      await expect(pantalla.locator('[data-hace="abrir-proyecto"]')).toBeVisible()
      await expect(pantalla.locator('[data-recientes-pantalla]')).toHaveCount(0)
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  })
}

test('capturas de los recientes en la pantalla vacía, en los 4 estilos en claro y en oscuro (solo con TALOS_CAPTURAS)', async ({ carpeta }) => {
  test.skip(!process.env.TALOS_CAPTURAS, 'sin TALOS_CAPTURAS=<carpeta>')
  test.setTimeout(600_000)
  const datos = join(carpeta, 'datos')
  conRecientes(carpeta, datos, 4)
  rmSync(join(carpeta, 'diseño 2'), { recursive: true, force: true })
  for (const estilo of ['hoy', 'marco', 'piezas', 'mesa']) {
    for (const tema of ['claro', 'oscuro']) {
      writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema, estilo }))
      const { app, ventana, errores } = await lanzarApp(['--servidor', PEGA, '--tamano', '1600x960'], { TALOS_VENTANA_DATOS: datos })
      try {
        await expect(recientesDeLaPantalla(ventana)).toHaveCount(4, { timeout: 60_000 })
        await ventana.screenshot({ path: join(process.env.TALOS_CAPTURAS!, `recientes_${estilo}_${tema}.png`) })
        expect(errores).toEqual([])
      } finally {
        await app.close()
      }
    }
  }
})

test('al cambiar de proyecto el nuevo servicio no arranca hasta que el viejo ha salido (aunque tarde en salir)', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  // Un servicio que no hace caso ni de cerrarle la entrada ni de SIGTERM: solo sale con SIGKILL, a los 2 s.
  const { app, ventana } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', LENTO], { LENTO_MS: '0', LENTO_TERCO: '1' })
  try {
    await esperarDibujo(ventana)
    const pidA = (await servicio(app))!
    await dialogoDevuelve(app, b.proyecto)
    await ventana.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    await esperarProyecto(ventana, b.proyecto)
    await esperarMuerto(pidA)
    expect(await app.evaluate(() => (globalThis as any).__talos.maxALaVez())).toBe(1)
  } finally {
    await app.close()
  }
})

test('al abrir otro proyecto no se cuela la vista del de antes: la pieza elegida en A no sale elegida en B', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana: v } = await lanzarApp(['--proyecto', a.proyecto, '--estado', a.estado, '--servidor', PEGA])
  const elegido = () => v.evaluate(() => (window as any).__talosPruebas?.visor?.idElegido ?? null)
  try {
    await esperarDibujo(v)
    const cab = v.locator('.lista-cuerpos__cabecera')
    if ((await cab.getAttribute('aria-expanded')) === 'false') await cab.click()
    await v.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    await expect.poll(elegido).toBe('tapa')
    await expect.poll(() => v.evaluate(() => sessionStorage.getItem('talos-ventana-vista') ?? '')).toContain('tapa')
    await dialogoDevuelve(app, b.proyecto)
    await v.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    await esperarProyecto(v, b.proyecto)
    expect(await elegido()).toBe(null)
    expect(await v.evaluate(() => sessionStorage.getItem('talos-ventana-vista') ?? '')).not.toContain('tapa')
    await expect(v.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"][aria-pressed="true"]')).toHaveCount(0)
  } finally {
    await app.close()
  }
})
