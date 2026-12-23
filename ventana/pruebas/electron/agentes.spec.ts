// El lanzador de agentes dentro de la app de verdad (Electron sin pantalla), con el motor de TALOS de pega (`talos-motor/1`,
// D-243): el puente que ve la página, un permiso contestado desde la página, que al cerrar la app no queda ningún agente, y que
// si la app muere de golpe tampoco (el vigía, que corre con el Electron de la app como Node, lo para).
import { chmodSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { foto } from '../foto.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { dialogoDevuelve, esperarProyecto, espacioDeLaPagina, hoja, lanzarSuelta } from './ayuda-espacio.ts'
import { expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'

const MOTOR_PEGA = join(RAIZ, 'pruebas', 'motor-pega.mjs')
const TALOS_PEGA = join(RAIZ, 'pruebas', 'talos-mcp-pega.mjs')
const PERFIL = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }

/** El motor de pega; `arranqueTarda` (s): tarda en leer su entrada, como un motor que arranca despacio. */
function motorDePega(carpeta: string, conf: Record<string, unknown> = {}, arranqueTarda = 0): { bin: string; registro: string } {
  const registro = join(carpeta, 'pega.jsonl')
  writeFileSync(registro, '')
  const c = join(carpeta, 'pega.json')
  writeFileSync(c, JSON.stringify({ registro, ...conf, ...(arranqueTarda > 0 ? { arranqueMs: arranqueTarda * 1000 } : {}) }))
  const bin = join(carpeta, 'motor')
  writeFileSync(bin, `#!/bin/sh\nexec '${process.execPath}' '${MOTOR_PEGA}' --pega-config '${c}' "$@"\n`)
  chmodSync(bin, 0o755)
  return { bin, registro }
}

/** La cuenta de las pruebas: un modelo del equipo, sin clave ni precio (nadie la llama). Dentro de lo que corre en la página
 * (`evaluate`) va escrita tal cual: allí esta constante no existe. */
const CUENTA = 'cta_local'
function ponerCuenta(datos: string): void {
  mkdirSync(datos, { recursive: true })
  writeFileSync(join(datos, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [{ id: CUENTA, nombre: 'Ollama de casa', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen-pega', comprobada: true }] }))
}

/** Sin TALOS no se lanza (§6): un `talos-mcp` de pega. */
function talosDePega(carpeta: string): string {
  const bin = join(carpeta, 'talos-mcp')
  writeFileSync(bin, `#!/bin/sh\nexec '${process.execPath}' '${TALOS_PEGA}' "$@"\n`)
  chmodSync(bin, 0o755)
  return bin
}

async function abrir(carpeta: string, conf: Record<string, unknown> = {}, arranqueTarda = 0) {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  // Una carpeta personal y una temporal de la prueba: nunca las de quien la corre.
  const home = join(carpeta, 'home')
  const temporal = join(carpeta, 't')
  for (const c of [home, temporal]) mkdirSync(c)
  const { bin, registro } = motorDePega(carpeta, conf, arranqueTarda)
  const talos = talosDePega(carpeta)
  const datos = join(carpeta, 'datos-agentes')
  ponerCuenta(datos)
  // El motor de pega no encierra nada: `bwrap` solo tiene que estar.
  const bwrap = join(carpeta, 'bwrap')
  writeFileSync(bwrap, '#!/bin/sh\nexit 0\n')
  chmodSync(bwrap, 0o755)
  const lanzarLaApp = async () => {
    const r = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { HOME: home, TMPDIR: temporal, TALOS_MOTOR_BIN: bin, TALOS_BWRAP_BIN: bwrap, TALOS_MCP_BIN: talos, TALOS_AGENTES_DATOS: datos })
    await r.ventana.waitForFunction(() => typeof (window as any).talosAgentes === 'object', undefined, { timeout: 30_000 })
    // La página junta los eventos que le llegan por el puente.
    await r.ventana.evaluate(() => {
      ;(window as any).__eventos = []
      ;(window as any).talosAgentes.alEvento((e: unknown) => (window as any).__eventos.push(e))
    })
    return r
  }
  const antes = foto({ proyecto })
  const r = await lanzarLaApp()
  /** Lo que hay de más en el proyecto, y lo que queda de un agente en la carpeta personal y en la temporal. */
  const deMas = () => [
    ...[...foto({ proyecto }).keys()].filter((k) => !antes.has(k)),
    ...[...foto({ home }).entries()].filter(([, v]) => v.includes(' 0 B ')).map(([k]) => k),
    ...[temporal, join(datos, 't')].flatMap((c) => (existsSync(c) ? readdirSync(c) : [])).filter((n) => /^talos-[0-9a-f]{12}$/.test(n)),
  ]
  return { ...r, proyecto, datos, registro, deMas, reabrir: lanzarLaApp }
}

/** El pid y todos sus descendientes vivos. */
function arbolDe(pid: number): number[] {
  const hijos = new Map<number, number[]>()
  for (const n of readdirSync('/proc')) {
    if (!/^\d+$/.test(n)) continue
    try {
      const s = readFileSync(`/proc/${n}/stat`, 'utf8')
      const ppid = Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[1])
      hijos.set(ppid, [...(hijos.get(ppid) ?? []), Number(n)])
    } catch {
      // ya no está
    }
  }
  const r = [pid]
  for (let i = 0; i < r.length; i++) r.push(...(hijos.get(r[i]!) ?? []))
  return r.filter(vivo)
}

const eventos = (v: import('@playwright/test').Page) => v.evaluate(() => (window as any).__eventos as { tipo: string; [k: string]: unknown }[])
async function hasta(v: import('@playwright/test').Page, tipo: string, ms = 15_000) {
  await v.waitForFunction((t) => ((window as any).__eventos as { tipo: string }[]).some((e) => e.tipo === t), tipo, { timeout: ms })
  return (await eventos(v)).find((e) => e.tipo === tipo)!
}

test('§2.1 el puente: la página ve solo pedir y alEvento, congelados; sin Node; un campo de más → mensaje_no_valido', async ({ carpeta }) => {
  const { app, ventana, errores } = await abrir(carpeta)
  try {
    const visto = await ventana.evaluate(() => ({
      claves: Object.keys((window as any).talosAgentes).sort(),
      congelado: Object.isFrozen((window as any).talosAgentes),
      require: typeof (window as any).require,
      process: typeof (window as any).process,
      ipc: typeof (window as any).ipcRenderer,
    }))
    expect(visto).toEqual({ claves: ['alEvento', 'pedir'], congelado: true, require: 'undefined', process: 'undefined', ipc: 'undefined' })
    const r = await ventana.evaluate(() => (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil: 'x', encargo: 'x', carpeta: '/' }))
    expect(r).toMatchObject({ id: '1', ok: false, error: { codigo: 'mensaje_no_valido' } })
    expect(await ventana.evaluate(() => { try { (window as any).talosAgentes.alEvento('no') ; return 'sin error' } catch (e) { return String(e) } })).toContain('expects a function')
    const c = await ventana.evaluate(() => (window as any).talosAgentes.pedir({ id: '2', tipo: 'cuentas.listar' }))
    // La sesión de Claude Code no se ofrece para lanzar (D-243): solo las cuentas del motor, con lo que dice M2 de cada una (D-241).
    expect(c).toEqual({ id: '2', ok: true, dato: [{ id: CUENTA, nombre: 'Ollama de casa', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen-pega', para_lanzar: true, comprobada: true }] })
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test('§2.3/§2.4 un agente en la app: eventos en vivo como datos, permiso contestado desde la página, HTML que no se ejecuta', async ({ carpeta }) => {
  const { app, ventana, proyecto } = await abrir(carpeta)
  try {
    const r = await ventana.evaluate((perfil) => (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil, encargo: '[pega:permiso desde-la-app.txt] [pega:html]' }), PERFIL)
    expect(r).toMatchObject({ ok: true })
    const p = await hasta(ventana, 'permiso.pedido')
    expect(p.herramienta).toBe('escribir')
    expect(existsSync(join(proyecto, 'desde-la-app.txt'))).toBe(false)
    const contestado = await ventana.evaluate((peticion) => (window as any).talosAgentes.pedir({ id: '2', tipo: 'permiso.responder', peticion, decision: 'si' }), p.peticion)
    expect(contestado).toEqual({ id: '2', ok: true, dato: null })
    await hasta(ventana, 'agente.fin_respuesta')
    expect(readFileSync(join(proyecto, 'desde-la-app.txt'), 'utf8')).toBe('contenido de pega\n')
    const ev = await eventos(ventana)
    expect(ev.map((e) => e.n)).toEqual(ev.map((_, i) => i + 1))
    expect(await ventana.evaluate(() => (window as any).__malo ?? null)).toBeNull()
    // El texto del agente llega como texto: con HTML dentro, sin haberse interpretado en ningún sitio.
    const html = ev.find((e) => e.tipo === 'agente.texto' && String(e.texto).includes('<script>'))
    expect(html).toBeTruthy()
  } finally {
    await app.close()
  }
})

test('§3 al cerrar la app con un agente trabajando que no hace caso de nada: salir → SIGTERM → SIGKILL y no queda vivo', async ({ carpeta }) => {
  const { app, ventana, datos, registro, deMas } = await abrir(carpeta, { terco: true })
  let pids: number[] = []
  let cerrada = false
  try {
    await ventana.evaluate((perfil) => (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil, encargo: 'Cuenta [pega:tarda 60000]' }), PERFIL)
    await hasta(ventana, 'agente.texto_parcial')
    pids = await app.evaluate(() => (globalThis as any).__talosAgentes.pids())
    expect(pids.length).toBe(1)
    expect(vivo(pids[0]!)).toBe(true)
    const t0 = Date.now()
    await app.close()
    cerrada = true
    expect(Date.now() - t0, 'esperó a que el agente terco saliera').toBeGreaterThan(4500)
    expect(vivo(pids[0]!), `el agente ${pids[0]} sigue vivo`).toBe(false)
    const senales = readFileSync(registro, 'utf8').split('\n').filter((l) => l.includes('"senal"')).map((l) => JSON.parse(l).s)
    // Con el motor, el primer paso es pedirle `salir` por su entrada (no SIGINT).
    expect(senales).toEqual(['SIGTERM'])
    expect(readFileSync(registro, 'utf8')).toContain('"que":"salir"')
    expect(JSON.parse(readFileSync(join(datos, 'registro.json'), 'utf8')).agentes).toEqual([])
    expect(deMas(), 'no queda nada del agente').toEqual([])
  } finally {
    for (const p of pids) if (vivo(p)) process.kill(p, 'SIGKILL')
    if (!cerrada) await app.close()
  }
})

test('§3 B2 si la app muere (SIGKILL) con un agente pidiendo permiso: en ≤ 3 s no queda ningún proceso del agente, y al reabrir sale como muerto', async ({ carpeta }) => {
  const { app, ventana, proyecto, deMas, reabrir } = await abrir(carpeta)
  let arbol: number[] = []
  let otra: Awaited<ReturnType<typeof reabrir>> | null = null
  try {
    // Sin nadie que conteste, el motor de pega seguiría esperando el permiso y después 20 s trabajando.
    await ventana.evaluate((perfil) => (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil, encargo: '[pega:permiso huerfano.txt] [pega:tarda 20000]' }), PERFIL)
    await hasta(ventana, 'permiso.pedido')
    const [pid] = await app.evaluate(() => (globalThis as any).__talosAgentes.pids() as number[])
    arbol = arbolDe(pid!)
    expect(arbol.length, 'el motor y su talos-mcp').toBeGreaterThanOrEqual(2)
    process.kill(app.process().pid!, 'SIGKILL')
    const t0 = Date.now()
    while (arbol.some(vivo) && Date.now() - t0 < 3000) await new Promise((r) => setTimeout(r, 25))
    expect(arbol.filter(vivo), 'procesos del agente vivos 3 s después').toEqual([])
    expect(existsSync(join(proyecto, 'huerfano.txt'))).toBe(false)
    otra = await reabrir()
    const l = await otra.ventana.evaluate(() => (window as any).talosAgentes.pedir({ id: '2', tipo: 'agentes.listar' }))
    expect(l.dato.sesiones.map((s: { estado: string }) => s.estado)).toEqual(['muerto'])
    await expect.poll(deMas, { message: 'K1: al reabrir se quita' }).toEqual([])
  } finally {
    for (const p of arbol) if (vivo(p)) process.kill(p, 'SIGKILL')
    if (otra) await otra.app.close()
  }
})

test('con un agente trabajando no se cambia de proyecto (seguiría gastando sin verse) y se dice por qué; al pararlo, sí', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const { app, ventana, proyecto } = await abrir(carpeta)
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const otra = async () => {
    const datosApp = await app.evaluate(({ app: a }) => a.getPath('userData'))
    const r = await lanzarSuelta(['--proyecto', b.proyecto, '--estado', b.estado, '--servidor', PEGA], { TALOS_VENTANA_DATOS: datosApp })
    expect(r.codigo, r.salida).toBe(0)
  }
  try {
    const r = await ventana.evaluate((perfil) => (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil, encargo: 'Cuenta [pega:tarda 120000]' }), PERFIL)
    await hasta(ventana, 'agente.texto_parcial')
    await otra()
    await expect(hoja(ventana).locator('[data-espacio-aviso][data-aviso-de="principal"]')).toContainText('Hay un agente trabajando en este proyecto', { timeout: 60_000 })
    expect((await espacioDeLaPagina(ventana)).proyecto).toBe(proyecto)
    await ventana.evaluate((agente) => (window as any).talosAgentes.pedir({ id: '2', tipo: 'agente.parar', agente }), r.dato.agente)
    await expect.poll(() => ventana.evaluate(async () => (await (window as any).talosAgentes.pedir({ id: '3', tipo: 'agentes.listar' })).dato.trabajando)).toBe(0)
    await otra()
    await esperarProyecto(ventana, b.proyecto)
  } finally {
    await app.close()
  }
})

/** Cambia de proyecto por «Abrir otro…», con el diálogo del sistema sustituido; contesta lo que ve la página (null si se fue). */
async function abrirOtro(app: import('@playwright/test').ElectronApplication, v: import('@playwright/test').Page, proyecto: string) {
  await dialogoDevuelve(app, proyecto)
  return v.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => null)
}
const pidsDe = (app: import('@playwright/test').ElectronApplication) => app.evaluate(() => (globalThis as any).__talosAgentes.pids() as number[])

/**
 * Los procesos de agentes que hay son los que enseña la página, durante 3 s seguidos; si a los 30 s no, hay uno que nadie
 * ve. Con el equipo cargado la página aún se está recargando tras el cambio y no contesta: se le vuelve a preguntar. Un
 * agente escondido no se arregla esperando: el de pega trabaja 60 s.
 */
async function cuadranLosAgentes(app: import('@playwright/test').ElectronApplication, v: import('@playwright/test').Page, que: string) {
  const t0 = Date.now()
  let desde: number | null = null
  let visto = ''
  while (Date.now() - t0 < 30_000) {
    const procesos = (await pidsDe(app)).length
    const p = await v.evaluate(async () => ({ abierto: (window as any).talos.espacio.proyecto, vivos: (await (window as any).talosAgentes.pedir({ id: '2', tipo: 'agentes.listar' })).dato.vivos.length as number })).catch(() => null)
    visto = p ? `${procesos} procesos y ${p.vivos} a la vista; abierto ${p.abierto}` : `${procesos} procesos y la página no contesta`
    if (p?.vivos !== procesos) desde = null
    else if (Date.now() - (desde ??= Date.now()) >= 3000) return
    await new Promise((r) => setTimeout(r, 250))
  }
  throw new Error(`${que}: a los 30 s hay ${visto}`)
}

test('lanzar un agente y cambiar de proyecto a la vez: no queda ninguno trabajando en el de antes sin verse', async ({ carpeta }) => {
  test.setTimeout(240_000)
  for (const tarda of [0, 0.2, 0.6]) {
    const c = join(carpeta, `t${tarda}`)
    mkdirSync(c)
    const { app, ventana, proyecto } = await abrir(c, {}, tarda)
    const b = crearProyecto(join(c, 'b'), 'completo')
    try {
      // Recién abierta, la página aún se recarga una vez: lo que se le pida ahí se pierde.
      await esperarProyecto(ventana, proyecto)
      await ventana.evaluate((perfil) => { void (window as any).talosAgentes.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil, encargo: 'Cuenta [pega:tarda 60000]' }) }, PERFIL)
      await abrirOtro(app, ventana, b.proyecto)
      await new Promise((r) => setTimeout(r, tarda * 1000 + 2500))
      await cuadranLosAgentes(app, ventana, `el motor tarda ${tarda} s en arrancar`)
    } finally {
      await app.close()
    }
  }
})

test('al cambiar de proyecto, los agentes en reposo del de antes se cierran (no ocupan plaza ni despiertan sin verse) y su sesión se retoma al volver', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const { app, ventana, proyecto } = await abrir(carpeta)
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const pedir = (m: Record<string, unknown>) => ventana.evaluate((x) => (window as any).talosAgentes.pedir(x), m)
  try {
    const r = await pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'cta_local', perfil: PERFIL, encargo: 'Hola' })
    await hasta(ventana, 'agente.fin_respuesta')
    await expect.poll(async () => (await pedir({ id: '2', tipo: 'agentes.listar' })).dato.trabajando).toBe(0)
    expect(await pidsDe(app)).toHaveLength(1)
    await abrirOtro(app, ventana, b.proyecto)
    await esperarProyecto(ventana, b.proyecto)
    expect(await pidsDe(app)).toHaveLength(0)
    await abrirOtro(app, ventana, proyecto)
    await esperarProyecto(ventana, proyecto)
    const l = (await pedir({ id: '3', tipo: 'agentes.listar' })).dato
    expect(l.sesiones.map((s: { sesion: string; estado: string }) => [s.sesion, s.estado])).toEqual([[r.dato.sesion, 'parado']])
    expect(await pedir({ id: '4', tipo: 'agente.retomar', sesion: r.dato.sesion, cuenta: 'cta_local' })).toMatchObject({ ok: true })
  } finally {
    await app.close()
  }
})
