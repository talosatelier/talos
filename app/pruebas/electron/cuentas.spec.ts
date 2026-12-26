// Ajustes → Cuentas dentro de la app de verdad (Electron sin pantalla), con el almacén de claves del sistema de verdad
// (`safeStorage`): un llavero de GNOME propio de la prueba (dbus-daemon + gnome-keyring-daemon en carpetas temporales, sin
// activar servicios del sistema), nunca el de quien corre la prueba. El proveedor es un «Otro servidor compatible» de pega
// en 127.0.0.1 (en la app no hay forma de llevar a otro sitio las direcciones de la lista) y el motor, el de pega: ninguna
// clave de verdad, ninguna llamada fuera del equipo, nada que cueste dinero.
//
// - añadir (clave mala → no; buena → sí), queda elegida para los agentes nuevos; cerrar y reabrir: la cuenta sigue, su clave
//   está cifrada en disco y en claro no está en ningún fichero de la carpeta de datos ni en la salida de la app; un agente
//   lanzado desde la caja recibe la clave descifrada; borrar la quita del disco;
// - sin almacén (`--password-store=basic`, y sin llavero en el bus): qué se ve;
// - en inglés, y cambiando de idioma desde Ajustes.
//
// No usa `_electron.launch` de Playwright: su cargador añade `--password-store=basic` a la app, y con eso `safeStorage` nunca
// usa el llavero (las demás pruebas de Electron, y las de navegador con su cifrador de pega, no prueban el almacén de verdad).
// Sin `dbus-daemon` o `gnome-keyring-daemon` en el equipo, se saltan.
import { spawn, type ChildProcess } from 'node:child_process'
import { chmodSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { totalmem } from 'node:os'
import { delimiter, join } from 'node:path'
import { chromium, type Browser, type Page } from '@playwright/test'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, SIN_PANTALLA, test } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const BUENA = 'sk-pega-electron-buena-0123456789abcdef'
const MALA = 'sk-pega-electron-mala-fedcba9876543210'
const MOTOR_PEGA = join(RAIZ, 'pruebas', 'motor-pega.mjs')
const TALOS_PEGA = join(RAIZ, 'pruebas', 'talos-mcp-pega.mjs')
const CAPTURAS = process.env.TALOS_SCREENSHOTS_ACCOUNTS_ELECTRON || null
const ELECTRON = join(RAIZ, 'node_modules', 'electron', 'dist', 'electron')

const hay = (programa: string) => (process.env.PATH ?? '').split(delimiter).some((d) => d && existsSync(join(d, programa)))
const SIN_BUS = !hay('dbus-daemon') || !hay('dbus-send')
const SIN_LLAVERO = SIN_BUS || !hay('gnome-keyring-daemon')

const hoja = (v: Page) => v.locator('[data-hoja-ajustes]')
const cuentas = (v: Page) => hoja(v).locator('[data-cuentas]')

async function captura(v: Page, nombre: string): Promise<void> {
  if (CAPTURAS) await v.screenshot({ path: join(CAPTURAS, `${nombre}.png`) })
}

/** Un servidor compatible con chat completions: `/v1/models` con la clave buena da dos modelos; con otra, 401 con la clave dentro. */
async function servidorDePega(): Promise<{ servidor: Server; url: string; llegadas: string[] }> {
  const llegadas: string[] = []
  const servidor = createServer((req, res) => {
    llegadas.push(`${req.method} ${req.url}`)
    const clave = String(req.headers.authorization ?? '').replace(/^Bearer /, '')
    res.writeHead(clave === BUENA && req.url === '/v1/models' ? 200 : 401, { 'content-type': 'application/json' })
    res.end(JSON.stringify(clave === BUENA && req.url === '/v1/models' ? { data: [{ id: 'modelo-pega-1' }, { id: 'modelo-pega-2' }] } : { error: { message: `Incorrect API key provided: ${clave}` } }))
  })
  await new Promise<void>((ok) => servidor.listen(0, '127.0.0.1', ok))
  return { servidor, url: `http://127.0.0.1:${(servidor.address() as AddressInfo).port}/v1`, llegadas }
}

/** Un bus de sesión propio, sin servicios que se activen solos; con `llavero`, un gnome-keyring desbloqueado en él. */
async function busPropio(carpeta: string, llavero: boolean): Promise<{ env: Record<string, string>; cerrar: () => void }> {
  const dir = join(carpeta, 'bus')
  const run = join(dir, 'run')
  mkdirSync(run, { recursive: true, mode: 0o700 })
  const conf = join(dir, 'bus.conf')
  writeFileSync(conf, `<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=${dir}</listen><auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>\n`)
  const procesos: ChildProcess[] = []
  const bus = spawn('dbus-daemon', ['--config-file', conf, '--nofork', '--print-address=1'], { stdio: ['ignore', 'pipe', 'inherit'] })
  procesos.push(bus)
  const direccion = await new Promise<string>((ok, mal) => {
    let s = ''
    bus.stdout!.on('data', (d) => { s += String(d); if (s.includes('\n')) ok(s.split('\n')[0]!.trim()) })
    bus.on('exit', (c) => mal(new Error(`dbus-daemon salió con ${c}`)))
  })
  const env = { DBUS_SESSION_BUS_ADDRESS: direccion, XDG_RUNTIME_DIR: run, XDG_CURRENT_DESKTOP: 'GNOME' }
  if (llavero) {
    const home = join(dir, 'home')
    mkdirSync(home)
    const gk = spawn('gnome-keyring-daemon', ['--foreground', '--unlock', '--components=secrets'], {
      stdio: ['pipe', 'ignore', 'inherit'], env: { ...process.env, ...env, HOME: home, XDG_DATA_HOME: join(home, 'datos'), XDG_CONFIG_HOME: join(home, 'config') },
    })
    procesos.push(gk)
    gk.stdin!.end('prueba-del-llavero')
    // Hasta que su colección de siempre esté creada y abierta (Chromium mira el llavero una vez, al arrancar).
    const t0 = Date.now()
    for (;;) {
      const r = await new Promise<string>((ok) => {
        let s = ''
        const p = spawn('dbus-send', ['--session', '--print-reply', '--dest=org.freedesktop.secrets', '/org/freedesktop/secrets/aliases/default', 'org.freedesktop.DBus.Properties.Get', 'string:org.freedesktop.Secret.Collection', 'string:Locked'], { env: { ...process.env, ...env }, stdio: ['ignore', 'pipe', 'ignore'] })
        p.stdout!.on('data', (d) => { s += String(d) })
        p.on('exit', () => ok(s))
      })
      if (/boolean false/.test(r)) break
      if (Date.now() - t0 > 10_000) throw new Error('el llavero de la prueba no aparece en el bus')
      await new Promise((ok) => setTimeout(ok, 100))
    }
  }
  return { env, cerrar: () => { for (const p of procesos.reverse()) p.kill('SIGTERM') } }
}

interface Banco {
  carpeta: string
  datosApp: string
  datosAgentes: string
  registro: string
  vigilar: string[]
  env: Record<string, string>
  salida: string[]
}

/** Las carpetas de la app (datos, agentes, casa, temporal) y el motor de pega, que apunta fuera de ellas lo que recibe. */
function banco(carpeta: string, env: Record<string, string>): Banco {
  const home = join(carpeta, 'home')
  const temporal = join(carpeta, 't')
  const datosApp = join(carpeta, 'datos-app')
  const datosAgentes = join(carpeta, 'datos-agentes')
  const pega = join(carpeta, 'pega')
  for (const c of [home, temporal, datosApp, datosAgentes, pega]) mkdirSync(c, { recursive: true })
  const registro = join(pega, 'pega.jsonl')
  writeFileSync(registro, '')
  writeFileSync(join(pega, 'pega.json'), JSON.stringify({ registro }))
  const motor = join(pega, 'motor')
  writeFileSync(motor, `#!/bin/sh\nexec '${process.execPath}' '${MOTOR_PEGA}' --pega-config '${join(pega, 'pega.json')}' "$@"\n`)
  const talos = join(pega, 'talos-mcp')
  writeFileSync(talos, `#!/bin/sh\nexec '${process.execPath}' '${TALOS_PEGA}' "$@"\n`)
  const bwrap = join(pega, 'bwrap')
  writeFileSync(bwrap, '#!/bin/sh\nexit 0\n')
  for (const f of [motor, talos, bwrap]) chmodSync(f, 0o755)
  return {
    carpeta, datosApp, datosAgentes, registro, vigilar: [home, temporal, datosApp, datosAgentes], salida: [],
    env: { ...env, HOME: home, TMPDIR: temporal, TALOS_APP_DATA: datosApp, TALOS_AGENTS_DATA: datosAgentes, TALOS_ENGINE_BIN: motor, TALOS_MCP_BIN: talos, TALOS_BWRAP_BIN: bwrap },
  }
}

interface Abierta { ventana: Page; errores: string[]; cerrar: () => Promise<void> }

/**
 * La app SIN el cargador de Playwright para Electron: ese cargador añade `--password-store=basic` a toda app que lanza
 * (playwright-core, server/electron/loader.js), y con él `safeStorage` nunca usa el llavero. Se lanza el Electron del
 * repo con `--remote-debugging-port=0` y la página se maneja por CDP. `--no-sandbox`, como hace Playwright en Linux con
 * la app sin empaquetar (las demás pruebas igual).
 */
async function abrir(b: Banco, idioma: 'es' | 'en' = 'es', args: string[] = []): Promise<Abierta> {
  const { proyecto, estado } = existsSync(join(b.carpeta, 'proyecto')) ? { proyecto: join(b.carpeta, 'proyecto'), estado: join(b.carpeta, 'state') } : crearProyecto(b.carpeta, 'completo')
  const p = spawn(ELECTRON, [RAIZ, ...SIN_PANTALLA, '--no-sandbox', '--remote-debugging-port=0', ...args, '--project', proyecto, '--state', estado, '--server', PEGA], {
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_APP_TESTS: '1', ...b.env, TALOS_APP_LANGUAGE: idioma },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  p.stdout!.on('data', (d) => b.salida.push(String(d)))
  const ws = await new Promise<string>((ok, mal) => {
    let s = ''
    p.stderr!.on('data', (d) => {
      b.salida.push(String(d))
      s += String(d)
      const m = /DevTools listening on (ws:\/\/\S+)/.exec(s)
      if (m) ok(m[1]!)
    })
    p.on('exit', (c) => mal(new Error(`la app salió con ${c} antes de abrir: ${s.slice(-2000)}`)))
  })
  const navegador: Browser = await chromium.connectOverCDP(ws)
  let ventana: Page | undefined
  const t0 = Date.now()
  while (!ventana) {
    ventana = navegador.contexts().flatMap((c) => c.pages()).find((x) => x.url().startsWith('talos://'))
    if (!ventana) {
      if (Date.now() - t0 > 30_000) throw new Error('no aparece la ventana de la app')
      await new Promise((ok) => setTimeout(ok, 100))
    }
  }
  const errores: string[] = []
  ventana.on('console', (m) => { b.salida.push(m.text()); if (m.type() === 'error') errores.push(m.text()) })
  ventana.on('pageerror', (e) => errores.push(`pageerror: ${e.message}`))
  await expect(ventana.locator('[data-hace="anadir-cuenta"]')).toBeEnabled({ timeout: 30_000 })
  const salio = new Promise<void>((ok) => { if (p.exitCode !== null) ok(); else p.on('exit', () => ok()) })
  return {
    ventana, errores,
    cerrar: async () => {
      await ventana!.evaluate(() => window.close()).catch(() => undefined)
      const plazo = setTimeout(() => p.kill('SIGTERM'), 15_000)
      await salio
      clearTimeout(plazo)
      await navegador.close().catch(() => undefined)
    },
  }
}

/** Ficheros (bajo las carpetas vigiladas) y líneas de salida donde está `clave`, en latin1 o en UTF-16. */
function dondeEsta(b: Banco, clave: string): string[] {
  const r: string[] = []
  const formas = [Buffer.from(clave, 'latin1'), Buffer.from(clave, 'utf16le')]
  for (const c of b.vigilar) {
    for (const e of readdirSync(c, { recursive: true, withFileTypes: true })) {
      if (!e.isFile()) continue
      const ruta = join(e.parentPath, e.name)
      let datos: Buffer
      try { datos = readFileSync(ruta) } catch { continue }
      if (formas.some((f) => datos.includes(f))) r.push(ruta)
    }
  }
  return [...r, ...b.salida.filter((l) => l.includes(clave)).map((l) => `salida: ${l.slice(0, 120)}`)]
}

const cuentasJson = (b: Banco) => (existsSync(join(b.datosAgentes, 'cuentas.json')) ? JSON.parse(readFileSync(join(b.datosAgentes, 'cuentas.json'), 'utf8')).cuentas as { id: string; nombre: string; proveedor: string; modelo: string; opciones?: Record<string, string> }[] : [])

/** «+» → Otro servidor compatible → dirección, API, clave mala (no vale), buena (vale), modelo; sin guardar. */
async function rellenar(v: Page, url: string, nombre: string, T: { noVale: RegExp; idioma: string }): Promise<void> {
  await v.locator('[data-hace="anadir-cuenta"]').click()
  await expect(cuentas(v)).toHaveAttribute('data-vista', 'elegir')
  await cuentas(v).locator('[data-valor="compatible"]').click()
  await expect(cuentas(v)).toHaveAttribute('data-proveedor', 'compatible')
  await cuentas(v).locator('[data-campo="nombre"]').fill(nombre)
  await cuentas(v).locator('[data-campo="url"]').fill(url)
  await cuentas(v).locator('[data-hace="cuentas-api"][data-valor="openai"]').click()
  const clave = cuentas(v).locator('[data-campo="clave"]')
  await expect(clave).toHaveAttribute('type', 'password')
  await clave.fill(MALA)
  await cuentas(v).locator('[data-hace="cuentas-comprobar"]').click()
  // Dirección dada por la persona (H5): un 401 no se detalla, se dice que no contesta como se espera.
  await expect(cuentas(v).locator('[data-resultado]')).toHaveAttribute('data-resultado', 'no-se-sabe', { timeout: 20_000 })
  await expect(cuentas(v).locator('[data-resultado]')).toContainText(T.noVale)
  await captura(v, `electron_${T.idioma}_clave_mala`)
  await expect(cuentas(v).locator('[data-hace="cuentas-guardar"]')).toBeDisabled()
  await clave.fill(BUENA)
  await cuentas(v).locator('[data-hace="cuentas-comprobar"]').click()
  await expect(cuentas(v).locator('[data-resultado="vale"]')).toBeVisible({ timeout: 20_000 })
  await cuentas(v).locator('[data-campo="modelo"]').selectOption('modelo-pega-1')
}

test('(es) con el llavero de verdad: se guarda cifrada, sigue al reabrir, un agente nuevo la usa con su clave, y al borrarla se va del disco', async ({ carpeta }) => {
  test.skip(SIN_LLAVERO, 'sin dbus-daemon o gnome-keyring-daemon')
  test.setTimeout(240_000)
  const llavero = await busPropio(carpeta, true)
  const { servidor, url } = await servidorDePega()
  const b = banco(carpeta, llavero.env)
  try {
    let id: string
    {
      const { ventana, errores, cerrar } = await abrir(b)
      try {
        await rellenar(ventana, url, 'Servidor de pega', { noVale: /no contesta como se espera/, idioma: 'es' })
        await captura(ventana, 'electron_es_comprobada')
        await cuentas(ventana).locator('[data-hace="cuentas-guardar"]').click()
        await expect(cuentas(ventana)).toHaveAttribute('data-vista', 'lista')
        await expect(cuentas(ventana).locator('[data-cuenta-guardada]')).toContainText('Guardada «Servidor de pega». Los agentes nuevos trabajan con ella.')
        const guardadas = cuentasJson(b)
        expect(guardadas).toEqual([expect.objectContaining({ nombre: 'Servidor de pega', proveedor: 'compatible', modelo: 'modelo-pega-1', opciones: { url, protocolo: 'openai' } })])
        id = guardadas[0]!.id
        // Elegida para los agentes nuevos: la barra dice quién paga (con una sola cuenta no hay selector, va su nombre).
        await expect(ventana.locator('[data-quien-paga]')).toContainText('Servidor de pega')
        await captura(ventana, 'electron_es_guardada')
        // En disco, cifrada con el llavero (Chromium: «v11» delante) y sin la clave en claro en ningún sitio.
        const bin = readFileSync(join(b.datosAgentes, 'claves', `${id}.bin`))
        expect(bin.subarray(0, 3).toString('latin1')).toBe('v11')
        expect(dondeEsta(b, BUENA), 'la clave en claro').toEqual([])
        expect(dondeEsta(b, MALA), 'la clave mala en claro').toEqual([])
        expect(errores).toEqual([])
      } finally {
        await cerrar()
      }
    }
    {
      const { ventana, cerrar } = await abrir(b)
      try {
        // Sigue, y la caja la tiene (al reabrir, la primera que sirve para lanzar).
        await ventana.locator('[data-hace="abrir-ajustes"]').click()
        await hoja(ventana).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
        const t0 = Date.now()
        await expect(cuentas(ventana).locator('[data-cuenta]').filter({ hasText: 'Servidor de pega' })).toHaveCount(1, { timeout: 30_000 })
        console.log(`[medida] la fila sale ${Date.now() - t0} ms después de abrir Cuentas al reabrir`)
        await captura(ventana, 'electron_es_reabierta')
        await ventana.keyboard.press('Escape')
        await expect(ventana.locator('[data-quien-paga]')).toContainText('Servidor de pega')
        // Un agente nuevo desde la caja: el motor (de pega) recibe la clave descifrada y la dirección de la cuenta.
        await ventana.locator('[data-hace="escribir-al-agente"]').fill('Hola')
        await ventana.locator('[data-hace="enviar"]').click()
        await expect.poll(() => readFileSync(b.registro, 'utf8').includes('"que":"arranca"'), { timeout: 30_000 }).toBe(true)
        const arranca = readFileSync(b.registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)).find((l) => l.que === 'arranca')
        expect(arranca.clave).toBe(BUENA)
        expect(arranca.proveedor).toMatchObject({ protocolo: 'openai', url, modelo: 'modelo-pega-1' })
        expect(JSON.stringify(arranca.env ?? {}).includes(BUENA), 'la clave en el entorno del motor').toBe(false)
        expect(JSON.stringify(arranca.argv ?? []).includes(BUENA), 'la clave en los argumentos del motor').toBe(false)
        await captura(ventana, 'electron_es_agente')
        // Borrar con el agente aún vivo (en reposo): no se borra, y se dice en la fila.
        await ventana.locator('[data-hace="abrir-ajustes"]').click()
        await hoja(ventana).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
        const fila = cuentas(ventana).locator('[data-cuenta]').filter({ hasText: 'Servidor de pega' })
        await fila.locator('[data-hace="cuentas-borrar"]').click()
        await fila.locator('[data-hace="cuentas-borrar-si"]').click()
        await expect(cuentas(ventana)).toContainText('Hay agentes abiertos con esa cuenta: ciérralos con «Cerrar»')
        await captura(ventana, 'electron_es_borrar_con_agente_vivo')
        expect(cuentasJson(b)).toHaveLength(1)
        // Cerrado el agente (su proceso sale), sí: se va de la lista, de cuentas.json y su clave del disco.
        const vivos = await ventana.evaluate(async () => (await (window as any).talosAgentes.pedir({ id: 'v', tipo: 'agentes.listar' })).dato.vivos as { agente: string }[])
        for (const a of vivos) await ventana.evaluate((agente) => (window as any).talosAgentes.pedir({ id: 'p', tipo: 'agente.cerrar', agente }), a.agente)
        await expect.poll(async () => (await ventana.evaluate(async () => (await (window as any).talosAgentes.pedir({ id: 'v2', tipo: 'agentes.listar' })).dato.vivos.filter((x: { proceso: boolean }) => x.proceso).length)), { timeout: 30_000 }).toBe(0)
        await fila.locator('[data-hace="cuentas-borrar"]').click()
        await fila.locator('[data-hace="cuentas-borrar-si"]').click()
        await expect(fila).toHaveCount(0)
        await captura(ventana, 'electron_es_borrada')
        expect(cuentasJson(b)).toEqual([])
        expect(existsSync(join(b.datosAgentes, 'claves', `${id}.bin`))).toBe(false)
      } finally {
        await cerrar()
      }
    }
    expect(dondeEsta(b, BUENA), 'la clave en claro, al final').toEqual([])
  } finally {
    servidor.closeAllConnections()
    servidor.close()
    llavero.cerrar()
  }
})

for (const [caso, conLlavero, args] of [['--password-store=basic', true, ['--password-store=basic']], ['sin llavero en el bus', false, []]] as const) {
  for (const idioma of ['es', 'en'] as const) {
    test(`(${idioma}) sin almacén seguro (${caso}): se dice al guardar, y no queda nada en disco`, async ({ carpeta }) => {
      test.skip(conLlavero ? SIN_LLAVERO : SIN_BUS, 'sin dbus-daemon o gnome-keyring-daemon')
      const bus = await busPropio(carpeta, conLlavero)
      const { servidor, url } = await servidorDePega()
      const b = banco(carpeta, bus.env)
      try {
        const { ventana, cerrar } = await abrir(b, idioma, [...args])
        try {
          await rellenar(ventana, url, 'Sin almacén', { noVale: idioma === 'es' ? /no contesta como se espera/ : /does not answer as expected/, idioma: `${idioma}_${conLlavero ? 'basic' : 'sin_llavero'}` })
          await cuentas(ventana).locator('[data-hace="cuentas-guardar"]').click()
          await expect(cuentas(ventana).locator('[data-resultado="sin-almacen"]')).toContainText(idioma === 'es' ? 'Este equipo no tiene un almacén seguro de claves: la clave no se guarda.' : 'This computer has no secure key store: the key is not saved.')
          await expect(cuentas(ventana).locator('[data-hace="cuentas-guardar"]')).toBeDisabled()
          await captura(ventana, `electron_${idioma}_sin_almacen_${conLlavero ? 'basic' : 'sin_llavero'}`)
          expect(cuentasJson(b)).toEqual([])
          expect(existsSync(join(b.datosAgentes, 'claves'))).toBe(false)
          expect(dondeEsta(b, BUENA)).toEqual([])
        } finally {
          await cerrar()
        }
      } finally {
        servidor.closeAllConnections()
        servidor.close()
        bus.cerrar()
      }
    })
  }
}

test('(en) en inglés con el llavero: añadir y guardar; luego, desde Ajustes, a español, y la pantalla cambia', async ({ carpeta }) => {
  test.skip(SIN_LLAVERO, 'sin dbus-daemon o gnome-keyring-daemon')
  test.setTimeout(180_000)
  const llavero = await busPropio(carpeta, true)
  const { servidor, url } = await servidorDePega()
  const b = banco(carpeta, llavero.env)
  try {
    const { ventana, errores, cerrar } = await abrir(b, 'en')
    try {
      await ventana.locator('[data-hace="anadir-cuenta"]').click()
      await expect(cuentas(ventana)).toContainText('What will the engine work with?')
      await captura(ventana, 'electron_en_elegir')
      await ventana.keyboard.press('Escape')
      await expect(hoja(ventana)).toHaveCount(0)
      await rellenar(ventana, url, 'Fake server', { noVale: /does not answer as expected/, idioma: 'en' })
      await expect(cuentas(ventana).locator('[data-hace="cuentas-guardar"]')).toHaveText('Save account')
      await cuentas(ventana).locator('[data-hace="cuentas-guardar"]').click()
      await expect(cuentas(ventana).locator('[data-cuenta-guardada]')).toContainText('Saved “Fake server”.')
      const id = cuentasJson(b)[0]!.id
      expect(id).toMatch(/^cta_/)
      await expect(ventana.locator('[data-quien-paga]')).toContainText('Fake server')
      await captura(ventana, 'electron_en_lista')
      // A español desde el selector de idioma de Ajustes.
      await hoja(ventana).locator('[data-hace="seccion-ajustes"][data-seccion="apariencia"]').click()
      await hoja(ventana).locator('[data-hace="elegir-idioma"][data-valor="es"]').click()
      await hoja(ventana).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
      await expect(cuentas(ventana)).toContainText('Tus cuentas')
      await expect(cuentas(ventana).locator('[data-hace="cuentas-anadir"]')).toContainText('Añadir cuenta')
      await expect(cuentas(ventana).locator('[data-cuenta]').filter({ hasText: 'Fake server' })).toHaveCount(1)
      await captura(ventana, 'electron_en_a_es')
      expect(dondeEsta(b, BUENA)).toEqual([])
      expect(errores).toEqual([])
    } finally {
      await cerrar()
    }
  } finally {
    servidor.closeAllConnections()
    servidor.close()
    llavero.cerrar()
  }
})

test('`equipo.memoria` in the real app: the graphics card that `nvidia-smi` of the PATH says and the main memory; a field from the page is refused', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const bin = join(carpeta, 'bin')
  mkdirSync(bin)
  writeFileSync(join(bin, 'nvidia-smi'), "#!/bin/sh\necho 'NVIDIA Test Card, 8192'\n")
  chmodSync(join(bin, 'nvidia-smi'), 0o755)
  const { app, ventana } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], { PATH: `${bin}${delimiter}${process.env.PATH ?? ''}` })
  try {
    const ask = (more: object) => ventana.evaluate((m) => window.talosAgentes!.pedir({ id: 'm', tipo: 'equipo.memoria', ...m }), more)
    const r = await ask({})
    expect(r).toMatchObject({ id: 'm', ok: true, dato: { ram_bytes: totalmem() } })
    // Of an AMD card on the computer of the test, there may be one more.
    expect((r as { dato: { graficas: unknown[] } }).dato.graficas[0]).toEqual({ nombre: 'NVIDIA Test Card', memoria_bytes: 8192 * 1024 * 1024 })
    expect(await ask({ programa: '/bin/sh' })).toMatchObject({ ok: false, error: { codigo: 'mensaje_no_valido' } })
  } finally {
    await app.close()
  }
})
