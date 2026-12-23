#!/usr/bin/env node
// Capturas y medidas de la app de verdad (Electron construido en dist/), dirigida con Playwright.
//
//   node pruebas/medidas/sesion.mjs --proyecto <carpeta> [--estado <carpeta>] [--servidor <programa>]
//        --salida <carpeta> [--nombre conjunto] [--tamanos 1366x768,1920x1080,2490x1300]
//        [--estados reposo,pieza,resultado,corte,despiece,anteriores] [--pieza <id>] [--corte z]
//        [--pantalla] [--medir] [--segundos-cpu 30]
//
// Sin --pantalla, la app va sin pantalla (Chromium «headless», WebGL por SwiftShader): vale para ver la
// composición, no para medir. Con --pantalla abre una ventana en DISPLAY=:1 con la gráfica de verdad.
// Las salidas (capturas y números) NO van al repo.

import { _electron } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const AQUI = path.dirname(fileURLToPath(import.meta.url))
const RAIZ = path.join(AQUI, '..', '..')
const SIN_PANTALLA = ['--ozone-platform=headless', '--ozone-override-screen-size=2560,1440', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']

function argumentos(argv) {
  const a = { tamanos: '1920x1080', estados: 'reposo', nombre: 'conjunto', segundosCpu: 30 }
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i]
    const v = argv[i + 1]
    if (k === '--pantalla') a.pantalla = true
    else if (k === '--medir') a.medir = true
    else if (k === '--segundos-cpu') { a.segundosCpu = Number(v); i++ }
    else if (k.startsWith('--')) { a[k.slice(2).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = v; i++ }
  }
  if (!a.proyecto || !a.salida) {
    process.stderr.write('faltan --proyecto y --salida\n')
    process.exit(2)
  }
  a.servidor ??= path.join(RAIZ, 'pruebas', 'servidor-pega.mjs')
  return a
}

const a = argumentos(process.argv.slice(2))
mkdirSync(a.salida, { recursive: true })
const ticksPorSegundo = Number(execFileSync('getconf', ['CLK_TCK']).toString().trim())

// ---------------------------------------------------------------- procesos (/proc)
function hijosDe(raiz) {
  const padres = new Map()
  for (const d of readdirSync('/proc')) {
    if (!/^\d+$/.test(d)) continue
    try {
      const st = readFileSync(`/proc/${d}/stat`, 'utf8')
      const ppid = Number(st.slice(st.lastIndexOf(')') + 2).split(' ')[1])
      padres.set(Number(d), ppid)
    } catch { /* ya no existe */ }
  }
  const todos = new Set([raiz])
  let crece = true
  while (crece) {
    crece = false
    for (const [pid, ppid] of padres) if (todos.has(ppid) && !todos.has(pid)) { todos.add(pid); crece = true }
  }
  return [...todos]
}

function nombreDe(pid) {
  // Chromium reescribe la línea de órdenes de sus procesos en un solo texto: se mira el texto entero.
  try {
    const cmd = readFileSync(`/proc/${pid}/cmdline`, 'utf8').split('\0').join(' ')
    if (cmd.includes('servidor-pega') && !cmd.includes('--type=') && /\bnode\b/.test(cmd.split(' ')[0] ?? '')) return 'servicio (servidor-pega, node)'
    if (/talos-ventana/.test(cmd.split(' ')[0] ?? '')) return 'servicio (talos-ventana)'
    const tipo = /--type=(\S+)/.exec(cmd)?.[1]
    if (tipo === 'renderer') return 'página (renderer)'
    if (tipo === 'gpu-process') return 'gráfica (gpu-process)'
    if (tipo === 'utility') return `utilidad (${/--utility-sub-type=(\S+)/.exec(cmd)?.[1] ?? '?'})`
    if (tipo === 'zygote') return 'zygote'
    if (tipo) return tipo
    if (/--gpu-preferences=/.test(cmd)) return 'gráfica (gpu-process)'
    if (/--standard-schemes=/.test(cmd) && /--shared-files=v8_context/.test(cmd)) return 'utilidad (red)'
    return 'principal de Electron (browser)'
  } catch { return '?' }
}

function pssKiB(pid) {
  try {
    const m = /^Pss:\s+(\d+) kB/m.exec(readFileSync(`/proc/${pid}/smaps_rollup`, 'utf8'))
    return m ? Number(m[1]) : 0
  } catch { return 0 }
}

function ticks(pid) {
  try {
    const st = readFileSync(`/proc/${pid}/stat`, 'utf8')
    const c = st.slice(st.lastIndexOf(')') + 2).split(' ')
    return Number(c[11]) + Number(c[12])
  } catch { return 0 }
}

// ---------------------------------------------------------------- la app
// Listo: la primera imagen con piezas, o la pantalla vacía que dice por qué (proyecto sin conjuntos, sin piezas…).
function listo() {
  const p = window.__talosPruebas
  const vacio = document.querySelector('[data-vacio]:not([data-vacio="cargando"])') !== null || document.querySelector('[data-sin-servicio]') !== null
  return vacio || (!!p && p.versionDibujada >= 1 && p.primeraImagen !== null)
}

async function lanzar(tamano) {
  const args = [RAIZ, '--proyecto', a.proyecto, '--servidor', a.servidor, '--tamano', tamano]
  if (a.estado) args.push('--estado', a.estado)
  // Modo pruebas: deja `window.__talosPruebas` para saber cuándo está dibujado y dónde pulsar.
  // En español, como las demás pruebas: los estados se buscan por su nombre en pantalla.
  const env = { ...process.env, TALOS_VENTANA_PRUEBAS: '1', TALOS_VENTANA_IDIOMA: 'es' }
  if (a.pantalla) env.DISPLAY = ':1'
  else { env.DISPLAY = ''; env.WAYLAND_DISPLAY = ''; args.push(...SIN_PANTALLA) }
  const t0 = Date.now()
  const app = await _electron.launch({ args, env, timeout: 60_000 })
  const v = await app.firstWindow()
  // El gestor de ventanas puede agrandar una ventana casi del tamaño de la pantalla: se vuelve a poner la pedida.
  const [ancho, alto] = tamano.split('x').map(Number)
  await app.evaluate(({ BrowserWindow }, [w, h]) => {
    const b = BrowserWindow.getAllWindows()[0]
    if (b.isMaximized()) b.unmaximize()
    b.setContentSize(w, h)
    // Fija el tamaño para que el gestor de ventanas no la vuelva a agrandar (solo en esta sesión de medidas).
    const [ow, oh] = b.getSize()
    b.setMinimumSize(ow, oh)
    b.setMaximumSize(ow, oh)
    b.setResizable(false)
  }, [ancho, alto])
  await v.waitForFunction(([w, h]) => window.innerWidth === w && window.innerHeight === h, [ancho, alto], { timeout: 10_000 })
    .catch(() => process.stderr.write(`aviso: la ventana no quedó en ${tamano}\n`))
  const errores = []
  v.on('console', (m) => { if (m.type() === 'error') errores.push(m.text()) })
  v.on('pageerror', (e) => errores.push(e.message))
  await v.waitForFunction(listo, undefined, { timeout: 120_000 })
  const primera = await v.evaluate(() => window.__talosPruebas.primeraImagen)
  return { app, v, t0, primera, errores }
}

async function quieto(v) {
  await v.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(undefined)))))
  await v.waitForTimeout(250)
}

async function reiniciar(v) {
  await v.evaluate(() => sessionStorage.clear())
  await v.reload()
  await v.waitForFunction(listo, undefined, { timeout: 120_000 })
  await quieto(v)
}

async function elegirPieza(v, id) {
  const p = await v.evaluate((i) => window.__talosPruebas.visor.puntoParaPulsar(i), id)
  if (p) {
    const caja = await v.locator('canvas.visor-lienzo').boundingBox()
    await v.mouse.click(caja.x + p.x, caja.y + p.y)
  } else {
    await v.locator(`[data-cuerpo="${id}"]`).first().click()
  }
  await quieto(v)
}

const ESTADOS = {
  reposo: async () => {},
  // Sin --pieza, la primera pieza dibujada del conjunto.
  pieza: async (v) => elegirPieza(v, a.pieza ?? (await v.evaluate(() => window.__talosPruebas.dibujable.entrada.piezas[0]?.id))),
  resultado: async (v) => {
    // El primer resultado de una prueba del conjunto (o el primero que haya).
    const delConjunto = v.locator('button[data-recibo][data-pieza=""]')
    await ((await delConjunto.count()) > 0 ? delConjunto : v.locator('button[data-recibo]')).first().click()
    await v.locator('[data-recibo-abierto]').waitFor()
  },
  corte: async (v) => {
    await v.getByRole('button', { name: `Cortar con un plano perpendicular a ${(a.corte ?? 'z').toUpperCase()}` }).click()
  },
  despiece: async (v) => {
    const s = v.getByRole('slider', { name: 'Despiece' })
    if (await s.isEnabled()) { await s.focus(); await v.keyboard.press('End') }
  },
  // Despliega la primera etiqueta «N resultados anteriores» de la columna (si hay).
  anteriores: async (v) => {
    const b = v.locator('.mas-resultados button').first()
    if ((await b.count()) > 0) await b.click()
    else process.stderr.write('aviso: no hay resultados anteriores que desplegar\n')
  },
}

// ---------------------------------------------------------------- medidas
async function medir(app, v, t0, primera) {
  const r = {}
  r.grafica = await v.evaluate(() => window.__talosPruebas.visor.infoGrafica())
  r.triangulos = await v.evaluate(() => window.__talosPruebas.visor.triangulos())
  r.arranque_hasta_primera_imagen_ms = primera - t0
  r.barra_de_estado = (await v.locator('.barra-estado').innerText()).replace(/\s+/g, ' ')
  r.carga = await v.evaluate(() => ({ ...globalThis.__talosCarga, poner_y_primer_dibujo_ms: window.__talosPruebas.msPonerYDibujar }))
  const tiempos = await v.evaluate(async () => {
    const vis = window.__talosPruebas.visor
    vis.vista('iso')
    const t = []
    let antes = null
    const fin = performance.now() + 10_000
    await new Promise((listo) => {
      const paso = (ahora) => {
        if (antes !== null) t.push(ahora - antes)
        antes = ahora
        vis.girar(0.6)
        vis.dibujarYa()
        if (ahora < fin) requestAnimationFrame(paso)
        else listo(undefined)
      }
      requestAnimationFrame(paso)
    })
    return t
  })
  const orden = [...tiempos].sort((x, y) => y - x)
  const media = tiempos.reduce((s, x) => s + x, 0) / tiempos.length
  const p99 = orden[Math.floor(orden.length * 0.01)]
  r.giro_10s = { cuadros: tiempos.length, fps_media: +(1000 / media).toFixed(1), fps_peor_1pc: +(1000 / p99).toFixed(1), ms_peor_cuadro: +orden[0].toFixed(1) }
  await v.evaluate(() => window.__talosPruebas.visor.vista('iso'))
  await quieto(v)
  const raiz = app.process().pid
  await v.waitForTimeout(3000)
  const pids = hijosDe(raiz)
  r.memoria_pss = { total_MiB: 0, por_proceso: [] }
  for (const p of pids) {
    const k = pssKiB(p)
    r.memoria_pss.total_MiB += k / 1024
    r.memoria_pss.por_proceso.push(`${p} ${nombreDe(p)}: ${(k / 1024).toFixed(1)} MiB`)
  }
  r.memoria_pss.total_MiB = +r.memoria_pss.total_MiB.toFixed(1)
  const antes = new Map(pids.map((p) => [p, ticks(p)]))
  const tA = Date.now()
  await v.waitForTimeout(a.segundosCpu * 1000)
  const s = (Date.now() - tA) / 1000
  let total = 0
  const por = []
  for (const p of hijosDe(raiz)) {
    const d = ticks(p) - (antes.get(p) ?? 0)
    total += d
    if (d > 0) por.push(`${p} ${nombreDe(p)}: ${((d / ticksPorSegundo / s) * 100).toFixed(2)} %`)
  }
  r.cpu_en_reposo = { segundos: +s.toFixed(1), por_ciento_de_un_nucleo: +((total / ticksPorSegundo / s) * 100).toFixed(2), por_proceso: por }
  return r
}

async function medirEleccion(v, ids) {
  // Tiempo de respuesta al pulsar una pieza, dentro de la página: del evento del ratón a la columna cambiada y dibujada.
  const res = []
  for (let i = 0; i < 20; i++) {
    const id = ids[i % ids.length]
    const p = await v.evaluate((x) => window.__talosPruebas.visor.puntoParaPulsar(x), id)
    if (!p) continue
    await v.evaluate(() => window.__talosPruebas.visor.elegir(null))
    const ms = await v.evaluate(async ({ x, y, id }) => {
      const lienzo = document.querySelector('canvas.visor-lienzo')
      const r = lienzo.getBoundingClientRect()
      const ev = (tipo) => new PointerEvent(tipo, { bubbles: true, button: 0, clientX: r.left + x, clientY: r.top + y, pointerId: 1, pointerType: 'mouse' })
      const t0 = performance.now()
      lienzo.dispatchEvent(ev('pointerdown'))
      lienzo.dispatchEvent(ev('pointerup'))
      const tPick = performance.now() - t0
      await new Promise((listo) => {
        const mirar = () => (document.querySelector(`[data-elegido="${id}"]`) ? requestAnimationFrame(() => listo(undefined)) : requestAnimationFrame(mirar))
        mirar()
      })
      return { elegir_ms: tPick, hasta_pantalla_ms: performance.now() - t0, elegido: window.__talosPruebas.visor.idElegido }
    }, { ...p, id })
    res.push(ms)
    await v.evaluate(() => window.__talosPruebas.visor.elegir(null))
    await v.keyboard.press('Escape')
  }
  const media = (k) => +(res.reduce((s, x) => s + x[k], 0) / res.length).toFixed(1)
  const peor = (k) => +Math.max(...res.map((x) => x[k])).toFixed(1)
  return { pulsaciones: res.length, aciertos: res.filter((x, i) => x.elegido === ids[i % ids.length]).length, elegir_ms_media: media('elegir_ms'), elegir_ms_peor: peor('elegir_ms'), hasta_pantalla_ms_media: media('hasta_pantalla_ms'), hasta_pantalla_ms_peor: peor('hasta_pantalla_ms') }
}

// ---------------------------------------------------------------- sesión
const resultado = { nombre: a.nombre, pantalla: !!a.pantalla, servidor: a.servidor, tamanos: {} }
for (const tamano of a.tamanos.split(',')) {
  const { app, v, t0, primera, errores } = await lanzar(tamano)
  const r = { errores_consola: errores }
  try {
    for (const e of a.estados.split(',').filter(Boolean)) {
      if (!ESTADOS[e]) throw new Error(`estado desconocido: ${e}`)
      await reiniciar(v)
      await ESTADOS[e](v)
      await quieto(v)
      const [w, h] = await v.evaluate(() => [window.innerWidth, window.innerHeight])
      if (`${w}x${h}` !== tamano) process.stderr.write(`aviso: captura ${e} a ${w}x${h}, no ${tamano}\n`)
      const f = path.join(a.salida, `${a.nombre}_${e}_${tamano}.png`)
      await v.screenshot({ path: f })
      process.stdout.write(`captura ${f}\n`)
    }
    if (a.medir && tamano === (a.medirEn ?? '1920x1080')) {
      await reiniciar(v)
      r.medidas = await medir(app, v, t0, primera)
      if (a.elegir) r.eleccion = await medirEleccion(v, a.elegir.split(','))
    }
  } finally {
    r.errores_consola = errores
    await app.close()
  }
  resultado.tamanos[tamano] = r
}
const fj = path.join(a.salida, `${a.nombre}_${a.pantalla ? 'pantalla' : 'sin-pantalla'}.json`)
writeFileSync(fj, JSON.stringify(resultado, null, 1) + '\n')
process.stdout.write(JSON.stringify(resultado, null, 1) + '\n')
