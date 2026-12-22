// Exportar para los simuladores desde la ventana, de punta a punta con la app de verdad: el panel, el programa aparte (uno de
// pega con el mismo contrato), la carpeta nueva del proyecto y enseñarla. Y que nada quede vivo al cambiar de proyecto ni al
// cerrar. Al final, lo mismo con el programa de verdad, si está el Python de TALOS (`trabajadores/probar.sh --solo-montar`).
// Nada se abre en la pantalla: `showItemInFolder` se cambia por uno que apunta la ruta, y se comprueba antes de pulsar.
import { spawnSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import type { ElectronApplication, Page } from '@playwright/test'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { EJECUTABLE, expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const EXPORTADOR = join(RAIZ, 'pruebas', 'exportador-pega.mjs')

async function sinPantalla(app: ElectronApplication): Promise<() => Promise<string[]>> {
  const puesto = await app.evaluate(({ shell }) => {
    const g = globalThis as any
    g.__ensenadas = []
    const apuntar = (r: string) => { g.__ensenadas.push(r) }
    shell.showItemInFolder = apuntar
    shell.openPath = async () => { throw new Error('openPath') }
    return shell.showItemInFolder === apuntar
  })
  expect(puesto).toBe(true)
  return () => app.evaluate(() => (globalThis as any).__ensenadas as string[])
}

async function abrir(carpeta: string, como: string, env: Record<string, string> = {}) {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const registro = join(carpeta, 'registro')
  writeFileSync(registro, '')
  const x = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], {
    TALOS_PYTHON: EXPORTADOR, TALOS_TRABAJADORES: carpeta, PEGA_EXPORTAR: como, PEGA_REGISTRO: registro, DBUS_SESSION_BUS_ADDRESS: 'disabled:', ...env,
  })
  const ensenadas = await sinPantalla(x.app)
  await expect(x.ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
  const apuntado = () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; nieto?: number; orden?: string; args?: string[] })
  const pids = () => apuntado().filter((a) => a.orden !== 'que-se-puede').map((a) => a.nieto ?? a.pid)
  return { ...x, proyecto, ensenadas, apuntado, pids }
}
const panel = (v: Page) => v.locator('[data-panel-exportar]')
const hace = (v: Page, que: string) => panel(v).locator(`[data-hace="${que}"]`)
const abrirPanel = async (v: Page) => {
  await v.locator('[data-hace="abrir-exportar"]').click()
  await expect(hace(v, 'exportar').or(hace(v, 'parar-exportar'))).toBeVisible({ timeout: 15_000 })
}

test('exportar: se elige, dice por dónde va, deja su carpeta en el proyecto y la enseña; la página no puede pedir otra cosa', async ({ carpeta }) => {
  const { app, ventana, proyecto, ensenadas, apuntado, errores } = await abrir(carpeta, 'avisos', { PEGA_APARTADA: '"banco_usd_1"' })
  try {
    const pruebas = await ventana.locator('.panel--derecha').innerText()
    await abrirPanel(ventana)
    await panel(ventana).getByRole('radio', { name: /Isaac/ }).check()
    await hace(ventana, 'cargas-exportar').uncheck()
    await hace(ventana, 'exportar').dblclick()
    await expect(panel(ventana).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
    const hecho = panel(ventana).locator('[data-exportar="hecho"]')
    await expect(hecho.locator('[data-exportar-carpeta]')).toHaveText('exportado/banco_usd', { timeout: 15_000 })
    await expect(hecho.locator('[data-exportar-avisos] li').first()).toHaveText('tibia: la malla va a 0.4 mm y no a 0.05.')
    await expect(hecho.locator('[data-exportar-apartada]')).toContainText('exportado/banco_usd_1')
    expect(existsSync(join(proyecto, 'exportado', 'banco_usd', 'robot.usdc'))).toBe(true)
    expect(apuntado().filter((a) => a.orden === 'hacer').map((a) => a.args)).toEqual([['--proyecto', realpathSync(proyecto), '--conjunto', 'banco', '--formato', 'usd', '--sin-cargas']])
    await hace(ventana, 'ensenar-carpeta').click()
    const fichero = join(realpathSync(proyecto), 'exportado', 'banco_usd', 'exportado.json')
    await expect.poll(ensenadas).toEqual([fichero])
    // Exportar no es una prueba: la columna de la derecha no cambia.
    expect(await ventana.locator('.panel--derecha').innerText()).toBe(pruebas)
    const malas = await ventana.evaluate(async () => {
      const p = (window as any).talosExportar
      const bien = { conjunto: 'banco', formato: 'mjcf', cargas: true }
      return [
        Object.keys(p).sort().join(),
        (await p.hacer({ ...bien, conjunto: '../otro' })).codigo,
        (await p.hacer({ ...bien, conjunto: '/etc' })).codigo,
        (await p.hacer({ ...bien, formato: '--proyecto' })).codigo,
        (await p.hacer({ ...bien, cargas: '--sin-cargas' })).codigo,
        (await p.ensenar('/etc/passwd')).ok,
        (await p.hacer({ ...bien, proyecto: '/otro', args: ['--x'] })).ok,
      ]
    })
    expect(malas).toEqual(['alCambiar,cancelar,ensenar,hacer,quePuede', 'peticion_mala', 'peticion_mala', 'peticion_mala', 'peticion_mala', false, true])
    expect(await ensenadas(), 'lo que diga la página no se enseña').toEqual([fichero])
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('parar no es un fallo; recargar a medias no pierde por dónde va, y con el panel cerrado sigue', async ({ carpeta }) => {
  const { app, ventana, pids } = await abrir(carpeta, 'lenta')
  try {
    await abrirPanel(ventana)
    await hace(ventana, 'exportar').click()
    await expect(panel(ventana).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
    await ventana.reload()
    await expect(ventana.locator('[data-exportar-punto="en_marcha"]')).toBeVisible({ timeout: 30_000 })
    await abrirPanel(ventana)
    await expect(panel(ventana).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
    await ventana.waitForTimeout(500) // «Parar» no atiende a un segundo clic (400 ms)
    await hace(ventana, 'parar-exportar').click()
    await expect(hace(ventana, 'exportar')).toBeVisible({ timeout: 15_000 })
    await expect(panel(ventana).locator('[data-exportar="fallo"], [data-exportar="hecho"]')).toHaveCount(0)
    expect(pids().length).toBe(2)
    for (const p of pids()) await expect.poll(() => vivo(p)).toBe(false)
  } finally {
    await app.close().catch(() => undefined)
  }
})

for (const [como, idioma, dice] of [['falla', 'es', /^Primero pasa «Se sostiene»: .+ Fin\.$/], ['basura', 'es', /^Se ha cortado sin decir por qué \(salida 7\)\.$/], ['basura', 'en', /^It stopped without saying why \(exit 7\)\.$/]] as const) {
  test(`si el programa ${como === 'falla' ? 'dice que no' : 'muere sin contestar'}, se dice y se puede reintentar (${idioma})`, async ({ carpeta }) => {
    const { app, ventana } = await abrir(carpeta, como, { TALOS_VENTANA_IDIOMA: idioma })
    try {
      await abrirPanel(ventana)
      await hace(ventana, 'exportar').click()
      const motivo = panel(ventana).locator('[data-exportar-motivo]')
      await expect(motivo).toHaveText(dice, { timeout: 15_000 })
      await ventana.waitForTimeout(500)
      await hace(ventana, 'reintentar-exportar').click()
      await expect(motivo).toHaveCount(0)
      await expect(motivo).toHaveText(dice, { timeout: 15_000 })
    } finally {
      await app.close().catch(() => undefined)
    }
  })
}

test('lo exportado que acaba fuera del proyecto no se enseña', async ({ carpeta }) => {
  const { app, ventana, ensenadas } = await abrir(carpeta, 'fuera')
  try {
    await abrirPanel(ventana)
    await hace(ventana, 'exportar').click()
    await hace(ventana, 'ensenar-carpeta').click({ timeout: 15_000 })
    await expect(panel(ventana).locator('[data-exportar-no-ensenada]')).toHaveText('Esa carpeta ya no está en el proyecto.')
    expect(await ensenadas()).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('al abrir otro proyecto se para lo que se esté exportando del anterior, y lo ya hecho en él se olvida', async ({ carpeta }) => {
  for (const como of ['lenta', 'bien']) {
    const { app, ventana, pids } = await abrir(join(carpeta, como), como)
    try {
      const otro = crearProyecto(join(carpeta, `${como}-otro`), 'completo')
      await abrirPanel(ventana)
      await hace(ventana, 'exportar').click()
      if (como === 'lenta') await expect(panel(ventana).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
      else await expect(hace(ventana, 'ensenar-carpeta')).toBeVisible({ timeout: 15_000 })
      const vivos = pids()
      await app.evaluate(({ app: a }, proyecto) => { a.emit('second-instance', {}, [], '', { proyecto, estado: null }) }, otro.proyecto)
      for (const p of vivos) await expect.poll(() => vivo(p), { timeout: 15_000 }).toBe(false)
      await expect(ventana.locator('.barra-estado')).toContainText(otro.proyecto, { timeout: 30_000 })
      await abrirPanel(ventana)
      await expect(panel(ventana).locator('[data-exportar="fallo"], [data-exportar="hecho"], [data-exportar="en_marcha"]')).toHaveCount(0)
      expect(pids(), 'nada nuevo arrancado').toEqual(vivos)
      expect(existsSync(join(otro.proyecto, 'exportado'))).toBe(false)
    } finally {
      await app.close().catch(() => undefined)
    }
  }
})

test('al cerrar la app se para lo que se esté exportando, aunque no haga caso', async ({ carpeta }) => {
  const { app, ventana, pids } = await abrir(carpeta, 'sorda')
  await abrirPanel(ventana)
  await hace(ventana, 'exportar').click()
  await expect(panel(ventana).locator('[data-exportar-fase]')).toHaveText('Sacando la forma de cada pieza')
  const vivos = pids()
  expect(vivos.filter(vivo).length).toBe(2)
  await app.close()
  for (const p of vivos) expect(vivo(p), `queda vivo ${p}`).toBe(false)
})

// El programa de verdad con la rodilla del proyecto de ejemplo (instalacion/ejemplo). Con TALOS_REAL_PROYECTO=<carpeta> se
// usa una copia de ese proyecto; sin él se monta aquí, con «Se sostiene» corrida de verdad. TALOS_REAL_SERVIDOR=<talos-ventana>
// cambia el servicio de pega por el de verdad.
const REPO = resolve(RAIZ, '..')
const python = process.env.TALOS_PYTHON || join(REPO, '.venv', 'bin', 'python')
const trabajadores = process.env.TALOS_TRABAJADORES || join(REPO, 'trabajadores')
const MONTAR = `
import pathlib, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + '/pruebas']
from generar._comun import proyecto
for ruta, datos in proyecto().items():
    f = pathlib.Path(sys.argv[2]) / ruta
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(datos)
`

test('con el programa de verdad: la rodilla del ejemplo queda en su carpeta, y si falta «Se sostiene» lo dice', async ({ carpeta }) => {
  test.skip(!existsSync(python) || EJECUTABLE !== null, 'sin el Python de TALOS (trabajadores/probar.sh --solo-montar)')
  test.setTimeout(600_000)
  const proyecto = join(carpeta, 'rodilla')
  if (process.env.TALOS_REAL_PROYECTO) cpSync(process.env.TALOS_REAL_PROYECTO, proyecto, { recursive: true, filter: (r) => !r.includes('/exportado') })
  else {
    const m = spawnSync(python, ['-c', MONTAR, trabajadores, proyecto], { encoding: 'utf8', timeout: 300_000 })
    expect(m.status, m.stderr).toBe(0)
  }
  mkdirSync(join(carpeta, 'estado', 'trabajos'), { recursive: true })
  const { app, ventana, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', join(carpeta, 'estado'), '--servidor', process.env.TALOS_REAL_SERVIDOR || PEGA], { TALOS_PYTHON: python, TALOS_TRABAJADORES: trabajadores, DBUS_SESSION_BUS_ADDRESS: 'disabled:' })
  try {
    const ensenadas = await sinPantalla(app)
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 60_000 })
    const conjunto = await ventana.locator('[data-hace="elegir-conjunto"]').inputValue()
    await ventana.locator('[data-hace="abrir-exportar"]').click()
    await expect(hace(ventana, 'exportar')).toBeVisible({ timeout: 60_000 })
    const formatos = await panel(ventana).locator('input[type="radio"]:enabled').evaluateAll((es) => es.map((e) => (e as HTMLInputElement).value))
    expect(formatos).toContain('mjcf')
    console.log(`formatos que se pueden aquí: ${formatos.join(', ')}; ${await panel(ventana).locator('.todavia__globo').allInnerTexts()}`)
    const hecho = panel(ventana).locator('[data-exportar="hecho"]')
    for (const f of formatos) {
      await panel(ventana).locator(`input[value="${f}"]`).check()
      await ventana.waitForTimeout(500)
      await hace(ventana, 'exportar').click()
      await expect(hecho.locator('[data-exportar-carpeta]')).toHaveText(`exportado/${conjunto}_${f}`, { timeout: 240_000 })
      await expect(hecho.locator('[data-exportar-sin-leer]')).toHaveCount(0)
      const dejado = join(proyecto, 'exportado', `${conjunto}_${f}`)
      expect(existsSync(join(dejado, f === 'usd' ? 'robot.usdc' : 'robot.xml'))).toBe(true)
      expect(JSON.parse(readFileSync(join(dejado, 'exportado.json'), 'utf8')).cargas.dentro).toBe(true)
      await hace(ventana, 'ensenar-carpeta').click()
      await expect.poll(async () => (await ensenadas()).at(-1)).toBe(join(realpathSync(dejado), 'exportado.json'))
      if (process.env.TALOS_CAPTURAS) await ventana.screenshot({ path: join(process.env.TALOS_CAPTURAS, `de_verdad_${f}.png`) })
    }
    // Sin las cargas, y luego con una pieza cambiada: el recibo de «Se sostiene» ya no vale y lo dice el programa.
    await panel(ventana).locator('input[value="mjcf"]').check()
    await hace(ventana, 'cargas-exportar').uncheck()
    await ventana.waitForTimeout(500)
    await hace(ventana, 'exportar').click()
    await expect(hecho.locator('[data-exportar-que]')).toHaveText(/sin las cargas$/, { timeout: 240_000 })
    expect(JSON.parse(readFileSync(join(proyecto, 'exportado', `${conjunto}_mjcf`, 'exportado.json'), 'utf8')).cargas.dentro).toBe(false)
    writeFileSync(join(proyecto, 'piezas', 'muslo.step'), Buffer.concat([readFileSync(join(proyecto, 'piezas', 'muslo.step')), Buffer.from('\n')]))
    await ventana.waitForTimeout(1500)
    if (!(await panel(ventana).isVisible())) await ventana.locator('[data-hace="abrir-exportar"]').click()
    await hace(ventana, 'exportar').click()
    await expect(panel(ventana).locator('[data-exportar-motivo]')).toContainText('«Se sostiene»', { timeout: 120_000 })
    console.log(`con una pieza cambiada: ${await panel(ventana).locator('[data-exportar-motivo]').innerText()}`)
    if (process.env.TALOS_CAPTURAS) await ventana.screenshot({ path: join(process.env.TALOS_CAPTURAS, 'de_verdad_fallo.png') })
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})
