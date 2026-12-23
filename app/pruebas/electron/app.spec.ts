// La app de verdad: Electron + servidor de pega, sin pantalla.
import { readFileSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { esperarDibujo, expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'

test('arranca el servicio, abre la página por talos://ventana y dibuja el conjunto', async ({ banco }) => {
  const { app, ventana, errores } = banco
  await esperarDibujo(ventana)
  expect(ventana.url()).toBe('talos://ventana/index.html')
  expect(await ventana.title()).toBe('TALOS')
  await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible()
  const px = await ventana.evaluate(() => (window as any).__talosPruebas.visor.contarPixelesNoFondo())
  expect(px.noFondo).toBeGreaterThan(1000)
  const bloqueadas = await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())
  expect(bloqueadas, 'nada intentó salir al arrancar').toEqual([])
  expect(errores).toEqual([])
})

test('la página solo ve {url, clave, version} y lo de los ajustes (sin rutas que mandar): ni Node, ni Electron, ni nada más', async ({ banco }) => {
  const { app, ventana } = banco
  await esperarDibujo(ventana)
  const visto = await ventana.evaluate(() => ({
    claves: Object.keys((window as any).talos).sort(),
    congelado: Object.isFrozen((window as any).talos),
    require: typeof (window as any).require,
    process: typeof (window as any).process,
    electron: typeof (window as any).electron,
    url: (window as any).talos.url,
  }))
  expect(visto).toEqual({ claves: ['abrirProyecto', 'abrirReciente', 'ajustes', 'alAviso', 'alCambiarSistema', 'alRecientes', 'cambiarEstado', 'clave', 'convertProject', 'espacio', 'guardarAjustes', 'nuevoProyecto', 'onConverting', 'pruebas', 'reintentar', 'stopConverting', 'url', 'version'], congelado: true, require: 'undefined', process: 'undefined', electron: 'undefined', url: expect.stringMatching(/^http:\/\/127\.0\.0\.1:\d+$/) })
  // `reintentar` solo manda un aviso a la app (sin respuesta ni datos); `pruebas` es un sí/no.
  expect(await ventana.evaluate(() => [typeof (window as any).talos.reintentar, (window as any).talos.pruebas])).toEqual(['function', true])
  const prefs = await app.evaluate(({ BrowserWindow, session }) => {
    const w = BrowserWindow.getAllWindows()[0]!
    // getLastWebPreferences no está en los tipos de electron 45, pero existe y devuelve lo que se dio a la ventana.
    const p = (w.webContents as unknown as { getLastWebPreferences(): Electron.WebPreferences }).getLastWebPreferences()
    return { contextIsolation: p.contextIsolation, sandbox: p.sandbox, nodeIntegration: p.nodeIntegration, webSecurity: p.webSecurity, corrector: session.defaultSession.isSpellCheckerEnabled() }
  })
  expect(prefs).toEqual({ contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true, corrector: false })
})

test('CSP: ni guiones en línea ni eval; ni ventanas nuevas ni navegar fuera', async ({ banco }) => {
  const { app, ventana, errores } = banco
  await esperarDibujo(ventana)
  // (Lo que se evalúa desde las herramientas de prueba puede usar eval; un temporizador con texto no: lo compila la página.)
  const r = await ventana.evaluate(async () => {
    const violaciones: string[] = []
    document.addEventListener('securitypolicyviolation', (e) => violaciones.push(`${e.effectiveDirective} ${e.blockedURI}`))
    const s = document.createElement('script')
    s.textContent = '(window).__enLinea = 1'
    document.body.append(s)
    ;(window.setTimeout as unknown as (c: string, t: number) => void)('window.__evaluado = 1', 0)
    await new Promise((listo) => setTimeout(listo, 300))
    const nueva = window.open('https://example.com/')
    return { enLinea: (window as any).__enLinea ?? null, evaluado: (window as any).__evaluado ?? null, nueva: nueva === null, violaciones: violaciones.sort() }
  })
  // La cabecera tal como la sirve el protocolo de la app (la página no puede pedirse a sí misma: connect-src).
  const cabecera = await app.evaluate(async ({ session }) => {
    const x = await session.defaultSession.fetch('talos://ventana/index.html')
    return x.headers.get('content-security-policy')
  })
  expect(r.enLinea).toBeNull()
  expect(r.evaluado).toBeNull()
  expect(r.nueva).toBe(true)
  // (Dos políticas a la vez, la cabecera y la meta: cada una avisa.)
  expect([...new Set(r.violaciones)].sort()).toEqual(['script-src eval', 'script-src-elem inline'])
  expect(cabecera).toMatch(/^default-src 'none'; script-src 'self'; style-src 'self'.*connect-src http:\/\/127\.0\.0\.1:\d+;/)
  expect(cabecera).not.toContain('unsafe')
  await ventana.evaluate(() => { window.location.href = 'https://example.com/' })
  await ventana.waitForTimeout(500)
  expect(ventana.url()).toBe('talos://ventana/index.html')
  expect(app.windows().length).toBe(1)
  // Lo que se ha hecho a propósito deja errores de CSP en la consola; ninguno más.
  expect(errores.filter((e) => !/Content Security Policy/.test(e))).toEqual([])
})

test('red: toda petición que no va al paquete o al servicio se corta en la sesión, aunque falle la CSP', async ({ banco }) => {
  const { app, ventana } = banco
  await esperarDibujo(ventana)
  // La CSP ya corta estas peticiones antes de salir; para probar la segunda barrera (la sesión de Electron) se
  // desactiva la CSP con el protocolo de depuración y se recarga.
  const cdp = await ventana.context().newCDPSession(ventana)
  await cdp.send('Page.setBypassCSP', { enabled: true })
  await ventana.reload()
  await esperarDibujo(ventana)
  const puerto = await ventana.evaluate(() => new URL((window as any).talos.url).port)
  const destinos = ['https://example.com/', 'http://192.0.2.1/x.png', `http://localhost:${puerto}/api/v1/health`, 'http://127.0.0.1:9/', 'https://fonts.googleapis.com/css2?family=Inter']
  const resultados = await ventana.evaluate(async (ds) => {
    const r: string[] = []
    for (const d of ds) {
      try {
        await fetch(d, { mode: 'no-cors' })
        r.push(`${d}: salió`)
      } catch {
        r.push(`${d}: cortada`)
      }
    }
    await new Promise<void>((listo) => {
      const img = new Image()
      img.onload = () => listo()
      img.onerror = () => listo()
      img.src = 'http://198.51.100.7/pixel.png'
    })
    return r
  }, destinos)
  expect(resultados).toEqual(destinos.map((d) => `${d}: cortada`))
  const bloqueadas: string[] = await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())
  for (const d of [...destinos, 'http://198.51.100.7/pixel.png']) expect(bloqueadas).toContain(d)
  // Y el servicio sigue respondiendo por su sitio.
  await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible()
})

test('la página puede recargarse a sí misma (botón «Recargar la ventana»), pero no irse a otro sitio', async ({ banco }) => {
  const { ventana } = banco
  await esperarDibujo(ventana)
  await ventana.evaluate(() => { (window as any).__marca = 1 })
  await ventana.evaluate(() => window.location.reload()).catch(() => undefined)
  await esperarDibujo(ventana)
  expect(await ventana.evaluate(() => (window as any).__marca ?? null), 'se ha recargado').toBeNull()
  await ventana.evaluate(() => { (window as any).__marca = 2 })
  await ventana.evaluate(() => { window.location.href = 'talos://ventana/otra.html' }).catch(() => undefined)
  await ventana.evaluate(() => { window.location.href = 'talos://ventana/index.html?x=1' }).catch(() => undefined)
  await new Promise((r) => setTimeout(r, 1500))
  expect(await ventana.evaluate(() => (window as any).__marca ?? null), 'no se ha ido').toBe(2)
  expect(ventana.url()).toBe('talos://ventana/index.html')
})

test('al cerrar la app, el servicio muere con ella', async ({ banco }) => {
  const { app, ventana } = banco
  await esperarDibujo(ventana)
  const pid: number = await app.evaluate(() => (globalThis as any).__talos.servidorPid())
  expect(vivo(pid)).toBe(true)
  await app.close()
  const t0 = Date.now()
  while (vivo(pid) && Date.now() - t0 < 5000) await new Promise((r) => setTimeout(r, 100))
  expect(vivo(pid), `el servicio ${pid} sigue vivo`).toBe(false)
})

test('si el servicio se cae, la app lo vuelve a arrancar y la página sigue (sin quedarse en blanco)', async ({ banco }) => {
  const { app, ventana } = banco
  await esperarDibujo(ventana)
  await ventana.locator('.lista-cuerpos__cabecera[aria-expanded="false"]').click()
  await ventana.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
  const pid: number = await app.evaluate(() => (globalThis as any).__talos.servidorPid())
  process.kill(pid, 'SIGKILL')
  await expect(ventana.locator('[data-servicio="caido"]')).toBeVisible({ timeout: 10_000 })
  await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 20_000 })
  const nuevo: number = await app.evaluate(() => (globalThis as any).__talos.servidorPid())
  expect(nuevo).not.toBe(pid)
  await esperarDibujo(ventana)
  // La pieza elegida y la vista vuelven tras recargar (se guardan en la sesión de la ventana).
  await expect(ventana.locator('[data-elegido="tapa"]')).toBeVisible()
})

test.describe('sin servicio: la ventana lo dice, nunca en blanco', () => {
  test('sin --project', async () => {
    const { app, ventana, errores } = await lanzarApp(['--server', PEGA])
    await expect(ventana.locator('[data-sin-servicio="sin_proyecto"]')).toContainText('No se ha abierto ningún proyecto.')
    await expect(ventana.locator('[data-servicio]')).toContainText('Sin servicio')
    expect(errores).toEqual([])
    await app.close()
  })

  test('el programa del servicio no existe', async ({ carpeta }) => {
    const { app, ventana } = await lanzarApp(['--project', carpeta, '--server', '/no/existe/talos-ventana'])
    await expect(ventana.locator('[data-sin-servicio="sin_programa"]')).toContainText('No se encuentra el servicio')
    await expect(ventana.locator('[data-sin-servicio] .dice')).toContainText('/no/existe/talos-ventana')
    await app.close()
  })

  test('el servicio no arranca: se ve lo que dijo', async ({ carpeta }) => {
    const { app, ventana } = await lanzarApp(['--project', `${carpeta}/no-existe`, '--server', PEGA])
    await expect(ventana.locator('[data-sin-servicio="no_arranca"]')).toContainText('no ha arrancado')
    await expect(ventana.locator('[data-sin-servicio] .dice')).toContainText('The project folder does not exist')
    await app.close()
  })
})

test.describe('servicio lento (H-5, H-15)', () => {
  const LENTO = join(RAIZ, 'pruebas', 'electron', 'servidor-lento.mjs')
  const lanzamientos = (reg: string) => readFileSync(reg, 'utf8').split('\n').filter((l) => l.includes(' lanzado ')).length

  test('la ventana sale enseguida diciendo «arrancando el servicio…» y después dibuja', async ({ carpeta }) => {
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const reg = join(carpeta, 'registro.txt')
    writeFileSync(reg, '')
    const t0 = Date.now()
    const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', LENTO], { LENTO_MS: '6000', LENTO_REGISTRO: reg })
    try {
      await expect(ventana.locator('[data-arrancando]')).toContainText('Arrancando el servicio')
      // La ventana se enseña en `ready-to-show` (electron/main.ts), que llega después de que la página pinte: el texto
      // ya está en el DOM 17–50 ms antes de que `isVisible()` dé true (medido en PF: 18 de 20 vueltas a dos núcleos con
      // carga; visible siempre antes de 2,6 s). Se espera a que se vea sin pasar del momento en que el servicio podría
      // estar listo (LENTO_MS contado desde antes de lanzar), y se comprueba que de verdad aún no lo estaba.
      await expect.poll(() => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.isVisible() ?? false), {
        message: 'la ventana ya se ve mientras arranca', timeout: Math.max(1, 6000 - (Date.now() - t0)), intervals: [20],
      }).toBe(true)
      expect(Date.now() - t0, 'sale antes de que el servicio esté listo').toBeLessThan(6000)
      expect(readFileSync(reg, 'utf8'), 'el servicio lento aún no ha arrancado el de pega').not.toContain(' pega hijo=')
      await esperarDibujo(ventana)
      expect(lanzamientos(reg)).toBe(1)
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  })

  test('si vence el plazo se dice y se ofrece reintentar; matarlo por plazo no es una caída (sin bucle de relanzar)', async ({ carpeta }) => {
    const { proyecto, estado } = crearProyecto(carpeta, 'completo')
    const reg = join(carpeta, 'registro.txt')
    writeFileSync(reg, '')
    const { app, ventana } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', LENTO], {
      LENTO_MS: '8000', LENTO_SOLO_PRIMERO: '1', LENTO_REGISTRO: reg, TALOS_APP_WAIT_MS: '2500',
    })
    try {
      await expect(ventana.locator('[data-sin-servicio="no_arranca"]')).toContainText('no ha arrancado', { timeout: 15_000 })
      await expect(ventana.locator('[data-sin-servicio] .dice')).toContainText('No dijo que estaba listo en 2.5 s')
      // Pasan de sobra el plazo y la espera de relanzar: no se ha vuelto a lanzar solo.
      await new Promise((r) => setTimeout(r, 6000))
      expect(lanzamientos(reg), readFileSync(reg, 'utf8')).toBe(1)
      expect(await app.evaluate(() => (globalThis as any).__talos.servidorPid())).toBeNull()
      // El botón lo vuelve a arrancar (esta vez sale rápido) y la página se abre.
      await ventana.locator('[data-reintentar-arranque]').click()
      await esperarDibujo(ventana)
      expect(lanzamientos(reg)).toBe(2)
    } finally {
      await app.close()
    }
  })
})

test('N-11: un servicio que no hace caso de SIGTERM ni de que se le cierre la entrada no queda vivo: ni al vencer el plazo, ni al cerrar la app', async ({ carpeta }) => {
  const LENTO = join(RAIZ, 'pruebas', 'electron', 'servidor-lento.mjs')
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const reg = join(carpeta, 'registro.txt')
  writeFileSync(reg, '')
  const pids = () => readFileSync(reg, 'utf8').split('\n').filter((l) => l.includes(' lanzado ')).map((l) => Number(/pid=(\d+)/.exec(l)![1]))
  const { app, ventana } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', LENTO], {
    LENTO_MS: '8000', LENTO_SOLO_PRIMERO: '1', LENTO_TERCO: '1', LENTO_REGISTRO: reg, TALOS_APP_WAIT_MS: '2500',
  })
  let cerrada = false
  try {
    // Vence el plazo: el primero recibe SIGTERM, no hace caso y a los 2 s le llega SIGKILL.
    await expect(ventana.locator('[data-sin-servicio="no_arranca"]')).toBeVisible({ timeout: 30_000 })
    const [primero] = pids()
    const t0 = Date.now()
    while (vivo(primero!) && Date.now() - t0 < 10_000) await new Promise((r) => setTimeout(r, 100))
    expect(vivo(primero!), `el servicio ${primero} que no arrancó a tiempo sigue vivo`).toBe(false)
    // El segundo arranca bien; al cerrar la app tampoco hace caso, y tampoco queda vivo.
    await ventana.locator('[data-reintentar-arranque]').click()
    await esperarDibujo(ventana)
    const todos = pids()
    expect(todos.length).toBe(2)
    await app.close()
    cerrada = true
    const t1 = Date.now()
    while (todos.some(vivo) && Date.now() - t1 < 10_000) await new Promise((r) => setTimeout(r, 100))
    expect(todos.filter(vivo), readFileSync(reg, 'utf8')).toEqual([])
    // Y el servidor de pega que lanzó el segundo (sale cuando se le cierra la entrada, al morir su padre).
    const nietos = readFileSync(reg, 'utf8').split('\n').filter((l) => l.includes(' pega hijo=')).map((l) => Number(/hijo=(\d+)/.exec(l)![1]))
    expect(nietos.length).toBe(1)
    const t2 = Date.now()
    while (nietos.some(vivo) && Date.now() - t2 < 5000) await new Promise((r) => setTimeout(r, 100))
    expect(nietos.filter(vivo)).toEqual([])
    expect(readFileSync(reg, 'utf8')).toContain('SIGTERM (no hago caso)')
  } finally {
    // Si la prueba falla con un servicio huérfano, se mata antes de cerrar (si no, guarda la tubería de Playwright y
    // el cierre no acaba nunca).
    const todos = readFileSync(reg, 'utf8').split('\n').map((l) => /(?:hijo|pid)=(\d+)/.exec(l)?.[1]).filter((x): x is string => !!x).map(Number)
    for (const p of new Set(todos)) if (vivo(p)) process.kill(p, 'SIGKILL')
    if (!cerrada) await app.close()
  }
})

test('sin TALOS_APP_TESTS no hay nada para inspeccionar: ni globalThis.__talos ni window.__talosPruebas', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const { app, ventana } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], { TALOS_APP_TESTS: '' })
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await expect(ventana.locator('canvas.visor-lienzo')).toBeVisible()
    expect(await app.evaluate(() => typeof (globalThis as any).__talos)).toBe('undefined')
    expect(await ventana.evaluate(() => typeof (window as any).__talosPruebas)).toBe('undefined')
    expect(await ventana.evaluate(() => (window as any).talos.pruebas)).toBe(false)
    // Sin el modo de pruebas el lanzador usa `userData/agentes`: nunca la carpeta de la persona (I9).
    const datos = await app.evaluate(({ app: a }) => a.getPath('userData'))
    expect(datos.startsWith(join(homedir(), '.config'))).toBe(false)
    expect(datos).toContain('talos-ventana-datos-')
  } finally {
    await app.close()
  }
})
