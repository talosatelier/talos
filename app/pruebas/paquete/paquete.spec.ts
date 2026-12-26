// El primer uso, sobre el paquete de verdad (el AppImage montado, o una copia desempaquetada cuando hay que romperla),
// sin pantalla y con el servicio que va dentro. Solo con TALOS_PACKAGE_EXECUTABLE (lo da `empaquetar.sh --test`).
import { _electron, type ElectronApplication } from '@playwright/test'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import {
  chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, realpathSync, rmSync, writeFileSync,
} from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import {
  BANDERAS_SIN_AISLAMIENTO, ordenPerfilAppImage, perfilApparmor, VARIABLES_SIN_AISLAMIENTO,
} from '../../electron/arranque.ts'
import { tEn } from '../../src/idioma/idioma.ts'
import { abrirEspacio, dialogoDevuelve, espacioDeLaPagina, esperarProyecto, hoja, lanzarSuelta, servicio } from '../electron/ayuda-espacio.ts'
import { EJECUTABLE, esperarDibujo, expect, GEMELO, lanzarApp, PEGA, RAIZ, SIN_PANTALLA, test, vivo } from '../electron/ayuda.ts'
import { anadirReciente, guardarRecientes } from '../../electron/proyectos.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
test.skip(!EJECUTABLE, 'sin TALOS_PACKAGE_EXECUTABLE (lo da `empaquetar.sh --test`)')

/** The one of the app; the service inside has to say the same (core/Cargo.toml). */
const VERSION = (JSON.parse(readFileSync(join(RAIZ, 'package.json'), 'utf8')) as { version: string }).version
const SHA = process.env.TALOS_PACKAGE_SERVICE_SHA ?? ''
const sha256 = (f: string) => createHash('sha256').update(readFileSync(f)).digest('hex')
const recursos = (app: ElectronApplication) => app.evaluate(() => process.resourcesPath)

/** La primera línea del aviso, en español: el idioma en que se lanza el paquete aquí (TALOS_APP_LANGUAGE). */
const TEXTO_SIN_AISLAMIENTO = tEn('es', 'principal.aisl.primera')

/** Lanza otro ejecutable del paquete (una copia rota, una ruta con eñes) como lanzarApp, con su carpeta de trabajo. */
async function lanzarEjecutable(ejecutable: string, args: string[], datos: string, cwd?: string) {
  const app = await _electron.launch({
    executablePath: ejecutable,
    args: [...SIN_PANTALLA, ...args],
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_TESTS: '1', TALOS_APP_LANGUAGE: 'es', TALOS_APP_DATA: datos } as Record<string, string>,
    chromiumSandbox: true,
    timeout: 60_000,
    ...(cwd ? { cwd } : {}),
  })
  const errores: string[] = []
  const ventana = await app.firstWindow()
  ventana.on('console', (m) => { if (m.type() === 'error') errores.push(m.text()) })
  return { app, ventana, errores }
}

/** Los procesos vivos cuyo ejecutable o línea de órdenes están bajo `dir` (leídos de /proc). */
function procesosBajo(dir: string): string[] {
  const r: string[] = []
  for (const d of readdirSync('/proc')) {
    if (!/^\d+$/.test(d) || Number(d) === process.pid) continue
    try {
      let exe = ''
      try {
        exe = readlinkSync(`/proc/${d}/exe`)
      } catch {
        // sin permiso (p. ej. un proceso aislado): se mira su línea de órdenes
      }
      const cmd = readFileSync(`/proc/${d}/cmdline`, 'utf8').split('\0').join(' ')
      if (exe.startsWith(dir) || cmd.includes(dir)) r.push(`${d} ${exe || cmd.slice(0, 120)}`)
    } catch {
      // ya salió
    }
  }
  return r
}

test('doble clic sin ajustes ni recientes: sale «No se ha abierto ningún proyecto» con el botón de abrir, sin aviso de que falta el servicio', async () => {
  const { app, ventana, errores } = await lanzarApp([])
  try {
    const pantalla = ventana.locator('[data-sin-servicio="sin_proyecto"]')
    await expect(pantalla).toContainText('No se ha abierto ningún proyecto.', { timeout: 60_000 })
    await expect(pantalla.locator('[data-hace="abrir-proyecto"]')).toBeVisible()
    await expect(ventana.locator('[data-sin-servicio="sin_programa"]')).toHaveCount(0)
    const todo = await ventana.locator('body').innerText()
    for (const no of ['No se encuentra el servicio', 'TALOS_APP_BIN', '--server', 'Falta el programa']) expect(todo, no).not.toContain(no)
    expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((w) => w.isVisible()))).toEqual([true])
    expect(await app.evaluate(({ app: a }) => a.isPackaged)).toBe(true)
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test('abrir un proyecto desde la pantalla vacía arranca el servicio que va dentro del paquete (por /proc/<pid>/exe) y dibuja el conjunto', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const { app, ventana, errores } = await lanzarApp([])
  try {
    const pantalla = ventana.locator('[data-sin-servicio="sin_proyecto"]')
    await expect(pantalla).toBeVisible({ timeout: 60_000 })
    await dialogoDevuelve(app, b.proyecto)
    await pantalla.locator('[data-hace="abrir-proyecto"]').click()
    await esperarProyecto(ventana, b.proyecto)
    const pid = (await servicio(app))!
    const r = await recursos(app)
    expect(readlinkSync(`/proc/${pid}/exe`)).toBe(join(r, 'talos-ventana'))
    // El AppImage se monta en /tmp/.mount_*: el servicio es el de dentro, no uno del disco.
    if (GEMELO!.endsWith('.AppImage')) expect(r).toMatch(/^\/tmp\/\.mount_[^/]+\/resources$/)
    if (SHA) expect(sha256(`/proc/${pid}/exe`)).toBe(SHA)
    await expect(ventana.locator('[data-versiones]')).toContainText(`servicio ${VERSION}`)
    expect(errores).toEqual([])
    // El servicio no lleva rutas del equipo donde se construyó (las de las crates de cargo, en sus mensajes de pánico).
    const binario = readFileSync(join(r, 'talos-ventana'))
    for (const ruta of [homedir(), '/.cargo/registry/']) expect(binario.indexOf(ruta), ruta).toBe(-1)
  } finally {
    await app.close()
  }
})

test('segundo arranque con un reciente: la pantalla vacía no abre el último solo, lo enseña como en Ajustes y con un clic se abre', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const datos = join(carpeta, 'datos')
  const uno = await lanzarApp(['--project', a.proyecto, '--state', a.estado], { TALOS_APP_DATA: datos })
  try {
    await esperarDibujo(uno.ventana)
  } finally {
    await uno.app.close()
  }
  expect(JSON.parse(readFileSync(join(datos, 'recientes.json'), 'utf8')).recientes.map((r: any) => r.proyecto)).toEqual([a.proyecto])
  const dos = await lanzarApp([], { TALOS_APP_DATA: datos })
  try {
    const pantalla = dos.ventana.locator('[data-sin-servicio="sin_proyecto"]')
    await expect(pantalla).toContainText('No se ha abierto ningún proyecto.', { timeout: 60_000 })
    expect(await servicio(dos.app)).toBeNull()
    const [reciente] = (await espacioDeLaPagina(dos.ventana)).recientes
    expect(reciente.proyecto).toBe(a.proyecto)
    const fila = pantalla.locator(`[data-reciente-pantalla="${reciente.id}"]`)
    await expect(fila).toContainText(a.proyecto)
    await abrirEspacio(dos.ventana)
    await expect(hoja(dos.ventana).locator(`[data-hace="abrir-reciente"][data-reciente="${reciente.id}"]`)).toHaveCount(1)
    await dos.ventana.keyboard.press('Escape')
    await fila.getByRole('button').click()
    await esperarProyecto(dos.ventana, a.proyecto)
    await expect(dos.ventana.locator('[data-versiones]')).toContainText(`servicio ${VERSION}`)
  } finally {
    await dos.app.close()
  }
})

test('--project y --state funcionan igual que con `npx electron .`: dibuja con su carpeta de estado y el servicio de dentro', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const { app, ventana, errores } = await lanzarApp(['--project', a.proyecto, '--state', a.estado])
  try {
    await esperarDibujo(ventana)
    const e = await espacioDeLaPagina(ventana)
    expect([e.proyecto, e.estado, e.origenEstado]).toEqual([a.proyecto, a.estado, 'dado'])
    await expect(ventana.locator('[data-versiones]')).toContainText(`servicio ${VERSION}`)
    await expect(ventana.locator('[data-versiones]')).not.toContainText('pega')
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test('--server y TALOS_APP_BIN siguen mandando sobre el servicio de dentro', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  for (const [args, env] of [[['--server', PEGA], {}], [[], { TALOS_APP_BIN: PEGA }]] as const) {
    const { app, ventana } = await lanzarApp(['--project', a.proyecto, '--state', a.estado, ...args], env)
    try {
      await esperarDibujo(ventana)
      await expect(ventana.locator('[data-versiones]')).toContainText('pega')
      const pid = (await servicio(app))!
      expect(readFileSync(`/proc/${pid}/cmdline`, 'utf8')).toContain('servidor-pega.mjs')
    } finally {
      await app.close()
    }
  }
})

test('al cerrar la ventana no queda vivo ni el servicio ni ningún proceso de la app (ni el montaje del AppImage)', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  // Un TALOS que ya corría desde el mismo AppImage antes de la prueba (p. ej. abierto a mano en la pantalla) no es suyo.
  const ajenos = new Set(procesosBajo(GEMELO!))
  const { app, ventana } = await lanzarApp(['--project', a.proyecto, '--state', a.estado])
  await esperarDibujo(ventana)
  const raiz = dirname(await recursos(app))
  const pid = (await servicio(app))!
  const antes = procesosBajo(raiz)
  expect(antes.length, antes.join('\n')).toBeGreaterThan(2)
  const salida = new Promise<void>((listo) => app.process().once('exit', () => listo()))
  // Como quien cierra la ventana con la X (sin pedir a la app que salga).
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.close())
  await salida
  const t0 = Date.now()
  // Con el montaje: lo último del AppImage es un `fusermount -u` suyo, que sale cuando ya no queda ningún otro proceso.
  const montado = () => readFileSync('/proc/self/mounts', 'utf8').includes(raiz)
  while ((vivo(pid) || montado() || procesosBajo(raiz).length) && Date.now() - t0 < 10_000) await new Promise((r) => setTimeout(r, 200))
  expect(vivo(pid), `el servicio ${pid} sigue vivo`).toBe(false)
  expect(procesosBajo(raiz), `antes: ${antes.join(' | ')}`).toEqual([])
  if (raiz.startsWith('/tmp/.mount_')) {
    // Y el proceso del AppImage que sirve el montaje (su línea de órdenes es la ruta del AppImage).
    expect(readFileSync('/proc/self/mounts', 'utf8')).not.toContain(raiz)
    expect(procesosBajo(GEMELO!).filter((p) => !ajenos.has(p))).toEqual([])
  }
})

test('abrirlo dos veces: la segunda no abre otra ventana, le pasa su proyecto a la primera y sale', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const datos = join(carpeta, 'datos')
  const { app, ventana } = await lanzarApp(['--project', a.proyecto, '--state', a.estado], { TALOS_APP_DATA: datos })
  try {
    await esperarDibujo(ventana)
    const segunda = await lanzarSuelta(['--project', b.proyecto], { TALOS_APP_DATA: datos })
    expect(segunda.codigo, segunda.salida).toBe(0)
    await expect.poll(() => app.evaluate(() => (globalThis as any).__talos.otrasInstancias().length)).toBe(1)
    await esperarProyecto(ventana, b.proyecto)
    expect(await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)).toBe(1)
  } finally {
    await app.close()
  }
})

test('sin aislamiento de Chromium no se abre: con --no-sandbox o ELECTRON_DISABLE_SANDBOX sale con 1 y lo dice, sin arrancar el servicio', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  for (const [args, env] of [[['--no-sandbox'], {}], [[], { ELECTRON_DISABLE_SANDBOX: '1' }]] as const) {
    const r = await lanzarSuelta(['--project', a.proyecto, ...args], { TALOS_APP_DATA: join(carpeta, 'datos'), ...env }, 60_000)
    expect(r.codigo, r.salida).toBe(1)
    expect(r.salida).toContain(TEXTO_SIN_AISLAMIENTO)
    expect(r.salida).not.toContain('listening on http://127.0.0.1')
  }
})

/** Un servicio de mentira que solo deja una marca al arrancar (por --server): si la marca existe, se arrancó el servicio. */
function servicioQueMarca(carpeta: string): { programa: string; marca: string } {
  const programa = join(carpeta, 'servicio-que-marca.sh')
  const marca = join(carpeta, 'el-servicio-arranco')
  writeFileSync(programa, `#!/bin/sh\ntouch '${marca}'\nexec sleep 30\n`, { mode: 0o755 })
  return { programa, marca }
}

/** Las banderas que llevan valor (un programa por el que lanzar los procesos hijos). */
const CON_VALOR = new Set(['renderer-cmd-prefix', 'gpu-launcher', 'utility-cmd-prefix', 'zygote-cmd-prefix', 'browser-subprocess-path'])
/**
 * Con estas Chromium se para solo antes de que corra nada de TALOS (al lanzar su zygote: «FATAL», sale con 1 o con una
 * señal): sin ventana ni servicio, pero el aviso no puede salir. Visto con Electron 45.6.1 en este equipo y en la máquina.
 */
const CHROMIUM_PARA_ANTES = new Set(['no-zygote', 'disable-namespace-sandbox', 'utility-cmd-prefix', 'zygote-cmd-prefix', 'browser-subprocess-path'])

test('con cada bandera o variable que quita o rebaja el aislamiento no se abre: no arranca el servicio, sale con 1 y dice cuál', async ({ carpeta }) => {
  test.setTimeout(600_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const { programa, marca } = servicioQueMarca(carpeta)
  const casos = [
    ...BANDERAS_SIN_AISLAMIENTO.map((b) => ({ b, dicho: `--${b}`, args: [CON_VALOR.has(b) ? `--${b}=/usr/bin/env` : `--${b}`], env: {} })),
    ...VARIABLES_SIN_AISLAMIENTO.map((v) => ({ b: v, dicho: `la variable ${v}`, args: [], env: { [v]: '1' } })),
  ]
  for (const c of casos) {
    const r = await lanzarSuelta(['--project', a.proyecto, '--server', programa, ...c.args], { TALOS_APP_DATA: join(carpeta, 'datos'), ...c.env }, 60_000)
    expect(existsSync(marca), `${c.dicho}: arrancó el servicio`).toBe(false)
    expect(r.codigo, `${c.dicho}: ${r.salida.slice(-600)}`).not.toBe(0)
    // Sin código de salida: o la mató una señal (Chromium se para con SIGTRAP), o seguía viva a los 60 s.
    expect(r.codigo !== null || r.senal !== null, `${c.dicho}: sigue vivo a los 60 s`).toBe(true)
    if (CHROMIUM_PARA_ANTES.has(c.b)) continue
    expect(r.codigo, `${c.dicho}: ${r.salida.slice(-600)}`).toBe(1)
    expect(r.salida, c.dicho).toContain(TEXTO_SIN_AISLAMIENTO)
    // --no-sandbox solo, en el AppImage, es lo que pone su lanzador: sale el aviso del AppImage (la prueba de abajo).
    // (ELECTRON_DISABLE_SANDBOX hace que Electron se ponga también --no-sandbox: se dicen las dos.)
    if (c.b !== 'no-sandbox' || !EJECUTABLE!.endsWith('.AppImage')) expect(r.salida, c.dicho).toMatch(new RegExp(`Lo han lanzado con [^\\n]*${c.dicho.replace(/[-]/g, '\\-')}`))
  }
})

test('la comprobación en positivo para lo que no está en la lista: con una bandera que no está y deja el dibujo sin aislar, no se abre', async ({ carpeta }) => {
  // Las otras dos formas (la página sin seccomp, sin proceso de dibujo aparte) solo se dan con banderas de la lista: lo que
  // se decide con cada una lo prueba pruebas/unidad (`motivoSinAislamiento`).
  const bandera = '--no-unsandboxed-zygote'
  expect(BANDERAS_SIN_AISLAMIENTO as readonly string[]).not.toContain(bandera.slice(2))
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const { programa, marca } = servicioQueMarca(carpeta)
  const r = await lanzarSuelta(['--project', a.proyecto, '--server', programa, bandera], { TALOS_APP_DATA: join(carpeta, 'datos') }, 60_000)
  expect(r.codigo, r.salida.slice(-600)).toBe(1)
  expect(r.salida).toContain(TEXTO_SIN_AISLAMIENTO)
  expect(r.salida).toContain('El proceso de dibujo corre con NoNewPrivs 0')
  expect(r.salida).not.toContain('Lo han lanzado con')
  expect(existsSync(marca), 'arrancó el servicio').toBe(false)
})

test('ninguna variable de pruebas apaga la lista de banderas en el paquete', async ({ carpeta }) => {
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const { programa, marca } = servicioQueMarca(carpeta)
  // Con esta y la lista apagada se abría (la comprobación en positivo no la ve).
  const r = await lanzarSuelta(['--project', a.proyecto, '--server', programa, '--allow-sandbox-debugging'],
    { TALOS_APP_DATA: join(carpeta, 'datos'), TALOS_APP_TESTS: '1', TALOS_APP_TESTS_WITHOUT_LIST: '1' }, 20_000)
  expect(existsSync(marca), 'arrancó el servicio').toBe(false)
  expect(r.codigo, r.salida.slice(-600)).toBe(1)
  expect(r.salida).toContain('Lo han lanzado con --allow-sandbox-debugging')
})

test('en el proceso principal del paquete no se entra con el depurador de Node ni con NODE_OPTIONS: TALOS se abre como si no estuvieran', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const colado = join(carpeta, 'colado')
  const guion = join(carpeta, 'colar.cjs')
  writeFileSync(guion, `require('node:fs').writeFileSync(${JSON.stringify(colado)}, '')\n`)
  const DEPURADOR = /Debugger listening|Debugger attached/
  for (const [nombre, args, env] of [
    ['--inspect', ['--inspect=0'], {}],
    ['--inspect-brk', ['--inspect-brk=0'], {}],
    ['NODE_OPTIONS --inspect', [], { NODE_OPTIONS: '--inspect=0' }],
    ['NODE_OPTIONS --require', [], { NODE_OPTIONS: `--require=${guion}` }],
    ['SIGUSR1', [], {}],
  ] as const) {
    const dir = mkdtempSync(join(carpeta, 'caso-'))
    const { programa, marca } = servicioQueMarca(dir)
    const p = spawn(EJECUTABLE!, [...SIN_PANTALLA, '--project', a.proyecto, '--server', programa, ...args], {
      env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_LANGUAGE: 'es', TALOS_APP_DATA: join(dir, 'datos'), ...env } as Record<string, string>, stdio: ['ignore', 'pipe', 'pipe'],
    })
    let salida = ''
    for (const s of [p.stdout, p.stderr]) s.on('data', (b: Buffer) => { salida += String(b) })
    const salido = new Promise<void>((listo) => p.once('exit', () => listo()))
    try {
      // Se abre (llega a arrancar el servicio): no se queda esperando a un depurador.
      await expect.poll(() => existsSync(marca), { timeout: 30_000, message: `${nombre}: ${salida.slice(-400)}` }).toBe(true)
      if (nombre === 'SIGUSR1') {
        p.kill('SIGUSR1')
        await new Promise((r) => setTimeout(r, 1500))
      }
      expect(salida, nombre).not.toMatch(DEPURADOR)
      expect(existsSync(colado), `${nombre}: corrió el guion de NODE_OPTIONS`).toBe(false)
    } finally {
      p.kill('SIGTERM')
      const matar = setTimeout(() => p.kill('SIGKILL'), 15_000)
      await salido
      clearTimeout(matar)
    }
  }
})

test('sin pantalla (p. ej. por ssh, sin --ozone-platform=headless) el aviso sale igual en la salida de errores, en el idioma del sistema y sin carpeta de datos', async ({ carpeta }) => {
  const datos = join(carpeta, 'datos')
  for (const [args, LANG, idioma] of [[['--no-sandbox'], 'es_ES.UTF-8', 'es'], [['--disable-gpu-sandbox'], 'C.UTF-8', 'en']] as const) {
    const r = spawnSync(EJECUTABLE!, args, {
      env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_LANGUAGE: '', LANGUAGE: '', LC_ALL: '', LC_MESSAGES: '', LANG, TALOS_APP_DATA: datos }, encoding: 'utf8', timeout: 60_000,
    })
    expect(r.status, `${args}: ${r.stderr}`).toBe(1)
    expect(r.stderr, `${args}`).toContain(tEn(idioma, 'principal.aisl.primera'))
    expect(r.stderr, `${args}`).not.toContain(tEn(idioma === 'es' ? 'en' : 'es', 'principal.aisl.primera'))
    expect(r.stderr, `${args}`).not.toContain('Missing X server')
    expect(existsSync(datos), `${args}`).toBe(false)
  }
})

/** Un `unshare` que falla, delante en el PATH: lo que ve el AppRun de electron-builder en Ubuntu 24.04 de serie. */
function unshareQueFalla(carpeta: string): string {
  const bin = join(carpeta, 'bin')
  mkdirSync(bin, { recursive: true })
  writeFileSync(join(bin, 'unshare'), '#!/bin/sh\necho "unshare: write failed /proc/self/uid_map: Operation not permitted" >&2\nexit 1\n', { mode: 0o755 })
  return `${bin}:${process.env.PATH}`
}

test('cuando el lanzador del AppImage ve que `unshare -Ur true` falla (como en Ubuntu 24.04), pone --no-sandbox y la app sale con 1 y da las dos salidas con su orden', async ({ carpeta }) => {
  test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'solo para el AppImage')
  // Simula solo la sonda del AppRun (en una máquina 24.04.5 de serie falla igual: «write failed /proc/self/uid_map»);
  // que AppArmor no deje usar el aislamiento y que el perfil lo arregle se prueba en la máquina virtual
  // (paquete/probar-en-ubuntu.sh, a mano), no aquí.
  const a = crearProyecto(join(carpeta, 'a'), 'completo')
  const datos = join(carpeta, 'datos')
  const r = await lanzarSuelta(['--project', a.proyecto], { TALOS_APP_DATA: datos, PATH: unshareQueFalla(carpeta) }, 60_000)
  expect(r.codigo, r.salida).toBe(1)
  expect(r.salida).toContain(TEXTO_SIN_AISLAMIENTO)
  expect(r.salida).toContain('Este equipo no deja a TALOS usar el aislamiento de Chromium')
  // Las salidas que da dependen de este equipo, como en la app: el .deb si hay apt; el perfil solo si lo que restringe
  // es AppArmor (en Ubuntu 24.04 de serie, sí: se ve en la máquina con paquete/probar-en-ubuntu.sh).
  const restringe = existsSync('/proc/sys/kernel/apparmor_restrict_unprivileged_userns')
    && readFileSync('/proc/sys/kernel/apparmor_restrict_unprivileged_userns', 'utf8').trim() === '1'
  const parser = existsSync('/usr/sbin/apparmor_parser') || existsSync('/sbin/apparmor_parser')
  expect(r.salida.includes(`sudo apt install ./TALOS-${VERSION}-amd64.deb`), 'orden del .deb').toBe(existsSync('/usr/bin/apt'))
  expect(r.salida.includes(ordenPerfilAppImage(realpathSync(EJECUTABLE!))!), 'orden del perfil').toBe(restringe && parser)
  expect(r.salida.includes('AppArmor no se lo deja'), 'culpa a AppArmor').toBe(restringe)
  expect(r.salida).not.toContain('listening on http://127.0.0.1')
})

test('--apparmor-profile escribe en la salida solo el perfil para la ruta del AppImage y sale con 0, sin ventana ni carpeta de datos (también con el lanzador poniendo --no-sandbox)', async ({ carpeta }) => {
  test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'solo para el AppImage')
  const esperado = perfilApparmor(realpathSync(EJECUTABLE!))
  if ('error' in esperado) throw new Error(esperado.error)
  for (const [nombre, PATH] of [['de serie', process.env.PATH!], ['con unshare que falla', unshareQueFalla(carpeta)]] as const) {
    const datos = join(carpeta, `datos-${nombre}`)
    const r = spawnSync(EJECUTABLE!, ['--apparmor-profile'], {
      env: { ...process.env, PATH, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_DATA: datos }, encoding: 'utf8', timeout: 60_000,
    })
    expect(r.status, `${nombre}: ${r.stderr}`).toBe(0)
    expect(r.stdout, nombre).toBe(esperado.texto)
    expect(existsSync(datos), nombre).toBe(false)
  }
})

test('--apparmor-profile con la tubería o la salida cerradas sale con 1 y una línea, sin «JavaScript error» ni ventana de error', async ({ carpeta }) => {
  test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'solo para el AppImage')
  const datos = join(carpeta, 'datos')
  // `| true` acaba antes de que el AppImage escriba (EPIPE); `>&-` cierra la salida (EBADF).
  for (const [nombre, guion] of [
    ['tubería cerrada', '"$0" --apparmor-profile | true; exit "${PIPESTATUS[0]}"'],
    ['salida cerrada', 'exec "$0" --apparmor-profile >&-'],
  ] as const) {
    const r = spawnSync('bash', ['-c', guion, EJECUTABLE!], {
      env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_DATA: datos }, encoding: 'utf8', timeout: 60_000,
    })
    expect(r.status, `${nombre}: ${r.stderr}`).toBe(1)
    expect(r.stderr, nombre).toContain('[talos] The profile could not be written')
    expect(r.stderr, nombre).not.toMatch(/JavaScript error|Uncaught|at writeSync/)
    expect(existsSync(datos), nombre).toBe(false)
  }
})

/**
 * Un disco que no contesta, de verdad: el propio AppImage montado con --appimage-mount (FUSE) y su servidor parado con
 * SIGSTOP (lo mismo que un disco de red caído: quien hace `stat` dentro se queda esperando). `soltar` lo deja como estaba.
 */
async function montajeFuse(appimage: string): Promise<{ carpeta: string; parar: () => void; reanudar: () => void; soltar: () => Promise<void> }> {
  const m = spawn(appimage, ['--appimage-mount'], { stdio: ['ignore', 'pipe', 'ignore'] })
  const carpeta = await new Promise<string>((resolver, fallar) => {
    let dicho = ''
    m.stdout!.on('data', (b: Buffer) => {
      dicho += b.toString()
      if (dicho.includes('\n')) resolver(dicho.split('\n')[0]!)
    })
    m.on('exit', () => fallar(new Error(`--appimage-mount salió sin montar: ${dicho}`)))
  })
  // El servidor FUSE es otro proceso (se separa del que monta): el que tiene /dev/fuse abierto con la misma orden.
  const servidor = readdirSync('/proc').filter((d) => /^\d+$/.test(d) && Number(d) !== m.pid).find((d) => {
    try {
      return readFileSync(`/proc/${d}/cmdline`, 'utf8') === `${appimage}\0--appimage-mount\0`
        && readdirSync(`/proc/${d}/fd`).some((f) => { try { return readlinkSync(`/proc/${d}/fd/${f}`) === '/dev/fuse' } catch { return false } })
    } catch {
      return false
    }
  })
  if (!servidor) {
    m.kill()
    throw new Error('no se encontró el servidor FUSE del montaje')
  }
  let parado = false
  const reanudar = () => {
    if (parado) process.kill(Number(servidor), 'SIGCONT')
    parado = false
  }
  return {
    carpeta,
    reanudar,
    parar: () => {
      process.kill(Number(servidor), 'SIGSTOP')
      parado = true
      // De verdad no contesta: un stat dentro (de algo que no se ha mirado antes: lo visto queda en la caché del núcleo)
      // no acaba en 2 s.
      const r = spawnSync('timeout', ['-s', 'KILL', '2', 'stat', join(carpeta, `nunca-visto-${Date.now()}`)])
      expect(r.status, 'stat dentro del montaje parado').not.toBe(0)
    },
    soltar: async () => {
      reanudar()
      m.kill('SIGTERM')
      await new Promise((r) => (m.exitCode !== null ? r(null) : m.once('exit', r)))
    },
  }
}

/** Lo que deja una prueba con un montaje parado: se suelta también si la prueba se corta por tiempo. */
let soltarMontaje: (() => Promise<void>) | null = null
test.afterEach(async () => {
  await soltarMontaje?.()
  soltarMontaje = null
})

test('un reciente en un disco que no contesta (FUSE parado) no retrasa la apertura: la ventana sale en el mismo tiempo que sin él, y no dice «ya no está»', async ({ carpeta }) => {
  test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'el disco que no contesta se hace montando el AppImage')
  test.setTimeout(240_000)
  const disco = await montajeFuse(realpathSync(EJECUTABLE!))
  soltarMontaje = disco.soltar
  const tiempos: Record<string, number> = {}
  // Una app que se cuelga en el disco no deja ni lanzarla (Playwright no termina de conectar): a los 45 s el disco
  // vuelve, para que se vea cuánto tardó en vez de cortarse la prueba.
  let rescate: NodeJS.Timeout | undefined
  try {
    // Una carpeta distinta en cada caso: la del primero queda en la caché del núcleo y contestaría sin preguntar al disco.
    for (const [caso, dentro] of [['sin parar', 'resources'], ['parado', 'locales']] as const) {
      if (caso === 'parado') {
        disco.parar()
        rescate = setTimeout(() => disco.reanudar(), 45_000)
      }
      const datos = join(carpeta, `datos ${caso}`)
      guardarRecientes(datos, anadirReciente([], join(disco.carpeta, dentro), null, '2026-12-09T10:00:00.000Z'))
      const t0 = Date.now()
      const { app, ventana } = await lanzarApp([], { TALOS_APP_DATA: datos })
      try {
        const fila = ventana.locator('[data-sin-servicio="sin_proyecto"] [data-reciente-pantalla]')
        await expect(fila).toHaveCount(1, { timeout: 60_000 })
        tiempos[caso] = Date.now() - t0
        if (caso === 'parado') {
          await expect(fila).toHaveAttribute('data-no-contesta', '', { timeout: 15_000 })
          await expect(fila).toContainText('no se sabe si sigue en el disco')
        } else {
          await expect(fila.locator('.estado--mirar')).toHaveCount(0)
        }
        await expect(fila).not.toContainText('ya no está')
      } finally {
        // Antes de cerrar, el disco vuelve: una app colgada en él (la de antes de este arreglo) no se podría cerrar.
        disco.reanudar()
        await app.close()
      }
    }
  } finally {
    clearTimeout(rescate)
    await disco.soltar()
    soltarMontaje = null
  }
  console.log(`[talos] ventana con su reciente: ${tiempos['sin parar']} ms sin parar el disco, ${tiempos.parado} ms con el disco parado`)
  test.info().annotations.push({ type: 'tiempos', description: JSON.stringify(tiempos) })
  expect(tiempos.parado!).toBeLessThan(tiempos['sin parar']! * 2 + 2000)
})

/** El .deb hermano del AppImage que se prueba (los dos salen juntos de empaquetar.sh). */
const DEB = EJECUTABLE?.replace(/-x86_64\.AppImage$/, '-amd64.deb') ?? ''

test('el postrm del .deb es paquete/deb/postrm.tpl con el nombre del ejecutable puesto (el que prueba pruebas/unidad)', async ({ carpeta }) => {
  test.skip(!existsSync(DEB), `sin ${DEB}`)
  execFileSync('dpkg-deb', ['-e', DEB, join(carpeta, 'control')])
  const tpl = readFileSync(join(RAIZ, 'paquete', 'deb', 'postrm.tpl'), 'utf8')
  expect(readFileSync(join(carpeta, 'control', 'postrm'), 'utf8')).toBe(tpl.replaceAll('${executable}', 'talos').replaceAll('${sanitizedProductName}', 'TALOS'))
})

test('el .deb depende justo de lo que enlazan sus ejecutables (NEEDED), con los nombres de 24.04 y de 22.04, y de lo que piden los trabajadores', async ({ carpeta }) => {
  test.skip(!existsSync(DEB), `sin ${DEB}`)
  const dir = join(carpeta, 'deb')
  execFileSync('dpkg-deb', ['-x', DEB, dir])
  const raiz = join(dir, 'opt', 'TALOS')
  const dentro = new Set(readdirSync(raiz).filter((f) => /\.so(\.|$)/.test(f)))
  const needed = new Set<string>()
  for (const f of ['talos', 'chrome-sandbox', 'chrome_crashpad_handler', ...['talos-ventana', 'talos', 'talos-mcp'].map((p) => join('resources', p)), ...dentro]) {
    for (const m of execFileSync('readelf', ['-d', join(raiz, f)], { encoding: 'utf8' }).matchAll(/\(NEEDED\)\s+Shared library: \[([^\]]+)\]/g)) {
      if (!dentro.has(m[1]!)) needed.add(m[1]!)
    }
  }
  // La tabla de paquete/configuracion.mjs (un .mjs sin tipos: se lee con node).
  const [tabla, trabajadores] = JSON.parse(execFileSync('node', ['-e', "import('./paquete/configuracion.mjs').then((m) => console.log(JSON.stringify([m.DEPENDENCIAS_DEB, m.DEPENDENCIAS_TRABAJADORES])))"], { cwd: RAIZ, encoding: 'utf8' })) as [Record<string, string>, string[]]
  expect([...needed].sort(), 'NEEDED del paquete = la tabla').toEqual(Object.keys(tabla).sort())
  const depends = execFileSync('dpkg-deb', ['-f', DEB, 'Depends'], { encoding: 'utf8' }).trim().split(/,\s*/)
  expect(depends.sort()).toEqual([...new Set([...Object.values(tabla), ...trabajadores])].sort())
  for (const t64 of ['libasound2t64 | libasound2', 'libgtk-3-0t64 | libgtk-3-0']) expect(depends).toContain(t64)
  expect(depends).toContain('libgbm1')
})

test('una palabra suelta es una orden de la terminal: contesta el talos de dentro, sin ventana ni pantalla, y sale con su código', async ({ carpeta }) => {
  const env = { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', HOME: carpeta, XDG_CONFIG_HOME: '', XDG_DATA_HOME: '', TALOS_DATA: '' }
  const correr = (...args: string[]) => spawnSync(EJECUTABLE!, args, { encoding: 'utf8', timeout: 60_000, env })
  const r = correr('doctor', '--json')
  expect(r.status, r.stderr).toBe(1)
  const v = JSON.parse(r.stdout) as { format: string; version: string; items: { id: string; condition: string }[] }
  expect([v.format, v.version, v.items.find((c) => c.id === 'setup')?.condition]).toEqual(['talos-doctor/1', VERSION, 'missing'])
  const p = correr('setup')
  expect(p.status, p.stdout).toBe(2)
  expect(p.stderr).toContain('--yes')
  // Las órdenes de siempre también pasan: sin preparar, contestan qué falta con su código.
  const e = correr('explain', 'measure')
  expect([e.status, e.stdout.includes('talos setup')], e.stdout).toEqual([3, true])
  // Nada escrito: ni lo de «preparar» ni los ajustes de la ventana.
  expect(existsSync(join(carpeta, '.local')) || existsSync(join(carpeta, '.config', 'TALOS'))).toBe(false)
})

test('la autocomprobación no da por bueno un paquete cuyo servicio no es el recién compilado: sale con 1 y dice qué huella no casa', async ({ carpeta }) => {
  test.skip(!existsSync(DEB), `sin ${DEB}`)
  test.setTimeout(300_000)
  const r = spawnSync('node', [join(RAIZ, 'paquete', 'autocomprobacion.mjs'), '--appimage', EJECUTABLE!, '--deb', DEB, '--sha', '0'.repeat(64), '--version', VERSION, '--service-version', VERSION], {
    cwd: RAIZ, encoding: 'utf8', timeout: 280_000,
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', XDG_CONFIG_HOME: join(carpeta, 'config'), TMPDIR: carpeta },
  })
  expect(r.status, `${r.stdout}${r.stderr}`).toBe(1)
  for (const f of ['AppImage: sha256 of the service inside', '.deb: sha256 of the service inside', 'AppImage: sha256 of the running service', '.deb: sha256 of the running service']) {
    expect(r.stdout, f).toContain(`MISMATCH: ${f}`)
  }
  // Lo demás sí casa: solo falla por las huellas.
  expect(r.stdout.split('\n').filter((l) => l.includes('MISMATCH'))).toHaveLength(4)
})

test('el aislamiento de Chromium está activo en el paquete: la página corre con seccomp y sin poder ganar privilegios', async () => {
  const { app, ventana } = await lanzarApp([])
  try {
    await expect(ventana.locator('[data-sin-servicio="sin_proyecto"]')).toBeVisible({ timeout: 60_000 })
    const pid = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.webContents.getOSProcessId())
    const estado = readFileSync(`/proc/${pid}/status`, 'utf8')
    // Seccomp 2 = filtro seccomp-bpf (el aislamiento de la página); NoNewPrivs 1.
    expect(/^Seccomp:\s*(\d)/m.exec(estado)?.[1], estado).toBe('2')
    expect(/^NoNewPrivs:\s*(\d)/m.exec(estado)?.[1]).toBe('1')
    expect(readFileSync(`/proc/${pid}/cmdline`, 'utf8')).not.toContain('--no-sandbox')
  } finally {
    await app.close()
  }
})

test('when it starts it asks for nothing outside this computer, not even the dictionary of the spellchecker', async ({ carpeta }) => {
  // Chromium's own log: what it asks for by itself does not go through the session, where the app cuts the rest.
  const log = join(carpeta, 'net.json')
  const { app, ventana } = await lanzarApp([`--log-net-log=${log}`])
  try {
    await expect(ventana.locator('[data-sin-servicio="sin_proyecto"]')).toBeVisible({ timeout: 60_000 })
  } finally {
    await app.close()
  }
  const said = readFileSync(log, 'utf8')
  expect(said).toContain('"logEventTypes"')
  const outside = (said.match(/https?:\/\/[^"\\\s]+/g) ?? []).filter((u) => !/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])([:/]|$)/.test(u))
  expect([...new Set(outside)]).toEqual([])
})

test('el AppImage en una ruta con espacios y eñes, lanzado desde otra carpeta de trabajo, arranca su servicio y dibuja', async ({ carpeta }) => {
  test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'solo para el AppImage')
  test.setTimeout(180_000)
  const dir = join(carpeta, 'Diseños de año', 'con espacios y ñ')
  mkdirSync(dir, { recursive: true })
  const copia = join(dir, 'TALOS año ñ.AppImage')
  copyFileSync(GEMELO!, copia)
  chmodSync(copia, 0o755)
  const otra = join(carpeta, 'otra carpeta de trabajo')
  mkdirSync(otra)
  const a = crearProyecto(join(carpeta, 'proyecto con ñ'), 'completo')
  const { app, ventana, errores } = await lanzarEjecutable(copia, ['--project', a.proyecto, '--state', a.estado], join(carpeta, 'datos'), otra)
  try {
    await esperarDibujo(ventana)
    const pid = (await servicio(app))!
    expect(readlinkSync(`/proc/${pid}/exe`)).toBe(join(await recursos(app), 'talos-ventana'))
    expect(readlinkSync(`/proc/${app.process().pid}/cwd`)).toBe(otra)
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test.describe('con el servicio de dentro roto (en una copia desempaquetada): la ventana lo dice en llano, nunca en blanco', () => {
  let raiz = ''
  let base = ''
  test.beforeAll(() => {
    test.skip(!EJECUTABLE!.endsWith('.AppImage'), 'solo para el AppImage')
    base = mkdtempSync(join(tmpdir(), 'talos-paquete-roto-'))
    execFileSync(GEMELO!, ['--appimage-extract'], { cwd: base, stdio: 'ignore' })
    raiz = join(base, 'squashfs-root')
  })
  test.afterAll(() => {
    if (base) rmSync(base, { recursive: true, force: true })
  })

  test('sin permiso de ejecución: «no se puede ejecutar» con la ruta y que se vuelva a instalar', async ({ carpeta }) => {
    const prog = join(raiz, 'resources', 'talos-ventana')
    chmodSync(prog, 0o644)
    const a = crearProyecto(join(carpeta, 'a'), 'completo')
    const { app, ventana, errores } = await lanzarEjecutable(join(raiz, 'AppRun'), ['--project', a.proyecto], join(carpeta, 'datos'))
    try {
      const aviso = ventana.locator('[data-sin-servicio="no_arranca"]')
      await expect(aviso).toContainText('El servicio de TALOS no ha arrancado.', { timeout: 60_000 })
      await expect(aviso.locator('.dice')).toContainText('no se puede ejecutar: no tiene permiso de ejecución')
      await expect(aviso.locator('.dice')).toContainText(prog)
      await expect(aviso.locator('.dice')).not.toContainText('spawn')
      expect(errores).toEqual([])
    } finally {
      await app.close()
      chmodSync(prog, 0o755)
    }
  })

  test('sin el programa: «No se encuentra el servicio de TALOS» y «Falta el programa del servicio que va dentro de TALOS»', async ({ carpeta }) => {
    const prog = join(raiz, 'resources', 'talos-ventana')
    rmSync(prog)
    const a = crearProyecto(join(carpeta, 'a'), 'completo')
    const { app, ventana, errores } = await lanzarEjecutable(join(raiz, 'AppRun'), ['--project', a.proyecto], join(carpeta, 'datos'))
    try {
      const aviso = ventana.locator('[data-sin-servicio="sin_programa"]')
      await expect(aviso).toContainText('No se encuentra el servicio de TALOS.', { timeout: 60_000 })
      await expect(aviso.locator('.dice')).toContainText(`Falta el programa del servicio que va dentro de TALOS (${prog})`)
      await expect(aviso.locator('[data-hace="abrir-proyecto"]')).toBeVisible()
      expect(errores).toEqual([])
    } finally {
      await app.close()
    }
  })
})
