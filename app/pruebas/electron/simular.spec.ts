// Generar una simulación desde la ventana, de punta a punta con la app de verdad: pulsar, el programa aparte (uno de pega
// con el mismo contrato), la carpeta nueva en el proyecto y la fila con su fecha. Y que nada quede vivo al cerrar.
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const GENERADOR = join(RAIZ, 'pruebas', 'generador-pega.mjs')

async function abrir(carpeta: string, como: string, env: Record<string, string> = {}) {
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const registro = join(carpeta, 'registro')
  writeFileSync(registro, '')
  const x = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], { TALOS_PYTHON: GENERADOR, TALOS_WORKERS: carpeta, PEGA_GENERAR: como, PEGA_REGISTRO: registro, ...env })
  const apartado = x.ventana.locator('[data-apartado="simulaciones"]')
  await expect(apartado.locator('[data-hechas]')).toHaveText('1 de 3', { timeout: 30_000 })
  const pids = () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((a) => a.orden !== 'options').map((a) => (a.nieto ?? a.pid) as number)
  return { ...x, proyecto, apartado, pids }
}
const linea = (a: Awaited<ReturnType<typeof abrir>>['apartado'], pieza: string) => a.locator(`[data-linea="finite_elements"][data-pieza="${pieza}"]`)

test('generar: la fila dice por dónde va y acaba con la fecha de la simulación nueva, que se abre en el visor', async ({ carpeta }) => {
  const { app, ventana, proyecto, apartado, errores } = await abrir(carpeta, 'bien')
  try {
    await apartado.locator('[data-tipo="finite_elements"]').click()
    await linea(apartado, 'base').getByRole('button', { name: 'Generar Tensiones de base' }).click()
    await expect(linea(apartado, 'base').locator('[data-fase]')).toHaveText('mallando 1/3')
    await expect(linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]')).toBeDisabled()
    await expect(linea(apartado, 'base').locator('[data-fecha-sim]')).toBeVisible({ timeout: 15_000 })
    expect(existsSync(join(proyecto, 'simulations', 'base_finite_elements', 'simulation.json'))).toBe(true)
    await expect(linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]')).toBeEnabled()
    await linea(apartado, 'base').locator('button[data-simulacion="base_finite_elements"]').click()
    await expect(ventana.locator('[data-escala]')).toBeVisible({ timeout: 15_000 })
    // La pieza cambia: deja de valer lo hecho y se regenera; mientras, se puede seguir viendo la de antes.
    const solido = JSON.parse(readFileSync(join(proyecto, 'banco.json'), 'utf8')).parts.find((p: { id: string }) => p.id === 'base').solid as string
    appendFileSync(join(proyecto, solido), '\n')
    const regenerar = linea(apartado, 'base').locator('[data-hace="regenerar-simulacion"]')
    await expect(regenerar).toHaveText('Regenerar', { timeout: 15_000 })
    await expect(ventana.locator('[data-marca-simulacion]')).toHaveText('la pieza ha cambiado')
    await regenerar.click()
    await expect(linea(apartado, 'base').locator('[data-fecha-sim]')).toBeVisible({ timeout: 15_000 })
    // Lo que no se puede calcular lo dice el programa, no la ventana.
    await expect(apartado.locator('[data-linea="heat"]')).toHaveAttribute('data-accion', 'luego')
    await expect(apartado.locator('[data-linea="heat"] [role="tooltip"]')).toHaveText('Coming soon. Cuánto se calienta, y dónde.')
    await expect(apartado.locator('[data-linea="vibration"] [role="tooltip"]')).toHaveText('Ahora no se puede: The vibration program is missing.')
    // Desde la página no se puede pedir otra cosa: ni rutas ni ids que no están.
    const malas = await ventana.evaluate(async () => {
      const p = (window as any).talosSimulaciones
      return [
        Object.keys(p).sort().join(),
        (await p.generar({ tipo: 'finite_elements', conjunto: '../otro', pieza: null })).codigo,
        (await p.generar({ tipo: 'finite_elements', conjunto: 'banco', pieza: '../../fuera' })).codigo,
        (await p.generar({ tipo: 'finite_elements', conjunto: 'banco', pieza: 'tapa', proyecto: 7, tipos: 1 })).ok,
      ]
    })
    expect(malas).toEqual(['alCambiar,cancelar,generar,quePuede', 'peticion_mala', 'peticion_mala', true])
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('regenerar después de cambiar una pieza pasa solo las pruebas que se han quedado viejas, y luego calcula', async ({ carpeta }) => {
  const talos = join(RAIZ, 'pruebas', 'talos-pega.mjs')
  const pasadas = join(carpeta, 'pasadas')
  // «Se imprime» y «Se sostiene» siguen en curso hasta que la prueba ha visto su fase: cada una dura menos de un segundo, y la
  // página puede estar ocupada redibujando el visor tras cada recibo nuevo, así que mirando de vez en cuando se puede saltar.
  const sigue = (orden: string) => join(carpeta, `sigue-${orden}`)
  const env = { TALOS_BIN: talos, PEGA_TALOS: JSON.stringify({ registro: pasadas, tarda: 3, espera: { prints: sigue('prints'), simulate: sigue('simulate') } }) }
  const { app, proyecto, apartado, errores } = await abrir(carpeta, 'bien', env)
  // Lo que dejó el agente: las pruebas de la base y del conjunto, pasadas con `talos`.
  const pasar = (orden: string, a: string, entradas: [string, string][]) => {
    const e = { ...process.env, TALOS_STATE: join(carpeta, 'state'), PEGA_TALOS: '{}' }
    const l = spawnSync(process.execPath, [talos, 'submit', '-'], { cwd: proyecto, env: e, input: JSON.stringify({ format: 'talos-request/1', command: orden, inputs: entradas.map(([papel, ruta]) => ({ role: papel, path: ruta })) }), encoding: 'utf8' })
    const recibo = spawnSync(process.execPath, [talos, 'status', JSON.parse(l.stdout).job_id], { cwd: proyecto, env: e, encoding: 'utf8' }).stdout
    mkdirSync(dirname(join(proyecto, a)), { recursive: true })
    writeFileSync(join(proyecto, a), recibo)
  }
  const solido = JSON.parse(readFileSync(join(proyecto, 'banco.json'), 'utf8')).parts.find((p: { id: string }) => p.id === 'base').solid as string
  writeFileSync(join(proyecto, 'laminador.3mf'), 'x')
  pasar('prints', 'receipts/mio/base.prints.json', [['part', solido], ['project', 'laminador.3mf']])
  pasar('measure', 'receipts/mio/base.measure.json', [['solid', solido], ['print_receipt', 'receipts/mio/base.prints.json']])
  pasar('simulate', 'receipts/mio/simulate.json', [['assembly', 'banco.json'], ['solid', solido], ['measure_receipt', 'receipts/mio/base.measure.json']])
  try {
    await apartado.locator('[data-tipo="finite_elements"]').click()
    await linea(apartado, 'base').locator('[data-hace="generar-simulacion"]').click()
    await expect(linea(apartado, 'base').locator('[data-fecha-sim]')).toBeVisible({ timeout: 15_000 })
    expect(existsSync(pasadas), 'todo estaba al día').toBe(false)
    appendFileSync(join(proyecto, solido), '\n')
    await linea(apartado, 'base').locator('[data-hace="regenerar-simulacion"]').click({ timeout: 15_000 })
    await expect(linea(apartado, 'base').locator('[data-fase]')).toHaveText('Se imprime · base 0/3')
    if (process.env.TALOS_SCREENSHOTS) await apartado.screenshot({ path: join(process.env.TALOS_SCREENSHOTS, 'previas.png') })
    writeFileSync(sigue('prints'), '')
    await expect(linea(apartado, 'base').locator('[data-fase]')).toHaveText('Se sostiene 2/3', { timeout: 15_000 })
    writeFileSync(sigue('simulate'), '')
    await expect(linea(apartado, 'base').locator('[data-fecha-sim]')).toBeVisible({ timeout: 15_000 })
    expect(readFileSync(pasadas, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l).orden)).toEqual(['prints', 'measure', 'simulate'])
    const hoy = createHash('sha256').update(readFileSync(join(proyecto, solido))).digest('hex')
    for (const r of ['base.prints', 'base.measure', 'simulate']) expect(readFileSync(join(proyecto, 'receipts', 'mio', `${r}.json`), 'utf8')).toContain(hoy)
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('parar no es un fallo, y una recarga no pierde por dónde va', async ({ carpeta }) => {
  const { app, ventana, apartado, pids } = await abrir(carpeta, 'lenta')
  try {
    await apartado.locator('[data-tipo="finite_elements"]').click()
    await linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]').click()
    await expect(linea(apartado, 'soporte').locator('[data-fase]')).toHaveText('mallando 1/3')
    await ventana.reload()
    await expect(apartado.locator('[data-tipo="finite_elements"]')).toBeVisible({ timeout: 30_000 })
    await expect(apartado.locator('[data-fase]'), 'plegado también se ve, y se puede parar').toHaveText('soporte · mallando 1/3')
    await apartado.getByRole('button', { name: 'Parar Tensiones de soporte' }).click()
    await expect(apartado.locator('[data-fase]')).toHaveCount(0)
    await expect(apartado.locator('[data-hace="reintentar-generar"]')).toHaveCount(0)
    expect(pids().length).toBe(2)
    for (const p of pids()) await expect.poll(() => vivo(p)).toBe(false)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('si falla, «Reintentar», con su motivo al pulsar la fila', async ({ carpeta }) => {
  const { app, apartado } = await abrir(carpeta, 'falla')
  try {
    await apartado.locator('[data-tipo="finite_elements"]').click()
    await linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]').click()
    await expect(linea(apartado, 'soporte').locator('[data-hace="reintentar-generar"]')).toHaveText('Reintentar')
    await linea(apartado, 'soporte').locator('[data-hace="ver-motivo-simulacion"]').click()
    await expect(apartado.locator('[data-motivo-simulacion]')).toHaveText('No se pudo generar: First run “Stands”.')
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('la fila plegada genera las que faltan, una detrás de otra', async ({ carpeta }) => {
  const { app, apartado, proyecto, pids } = await abrir(carpeta, 'bien')
  try {
    const fila = apartado.locator('.sim-linea:has([data-tipo="finite_elements"])')
    await fila.locator('[data-hace="generar-simulacion"]').click()
    await expect(fila.locator('[data-fase]')).toContainText(/^base · /)
    await expect(fila.locator('[data-fase]')).toContainText(/^soporte · /, { timeout: 15_000 })
    await expect(fila.locator('[data-hechas]')).toHaveText('3 de 3', { timeout: 15_000 })
    await expect(fila.locator('[data-fecha-sim]')).toBeVisible()
    for (const p of ['base', 'soporte']) expect(existsSync(join(proyecto, 'simulations', `${p}_finite_elements`, 'simulation.json'))).toBe(true)
    expect(pids().length).toBe(2)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('al abrir otro proyecto con una cola en marcha, ni sigue la de ahora ni arranca la siguiente en el nuevo', async ({ carpeta }) => {
  const { app, ventana, apartado, pids } = await abrir(carpeta, 'lenta')
  try {
    const otro = crearProyecto(join(carpeta, 'otro'), 'completo')
    const fila = apartado.locator('.sim-linea:has([data-tipo="finite_elements"])')
    await fila.locator('[data-hace="generar-simulacion"]').click()
    await expect(fila.locator('[data-fase]')).toHaveText('base · mallando 1/3')
    const vivos = pids()
    await app.evaluate(({ app: a }, proyecto) => { a.emit('second-instance', {}, [], '', { proyecto, estado: null }) }, otro.proyecto)
    for (const p of vivos) await expect.poll(() => vivo(p), { timeout: 15_000 }).toBe(false)
    await expect(ventana.locator('.barra-estado')).toContainText(otro.proyecto, { timeout: 30_000 })
    await expect(fila.locator('[data-hace="generar-simulacion"]')).toBeEnabled({ timeout: 30_000 })
    await ventana.waitForTimeout(1000)
    expect(pids(), 'nada nuevo arrancado').toEqual(vivos)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('al abrir otro proyecto se para lo que se esté generando del anterior', async ({ carpeta }) => {
  const { app, ventana, apartado, pids } = await abrir(carpeta, 'lenta')
  try {
    const otro = crearProyecto(join(carpeta, 'otro'), 'completo')
    await apartado.locator('[data-tipo="finite_elements"]').click()
    await linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]').click()
    await expect(linea(apartado, 'soporte').locator('[data-fase]')).toHaveText('mallando 1/3')
    const vivos = pids()
    await app.evaluate(({ app: a }, proyecto) => { a.emit('second-instance', {}, [], '', { proyecto, estado: null }) }, otro.proyecto)
    for (const p of vivos) await expect.poll(() => vivo(p), { timeout: 15_000 }).toBe(false)
    await expect(ventana.locator('.barra-estado')).toContainText(otro.proyecto, { timeout: 30_000 })
    await expect(apartado.locator('[data-fase]')).toHaveCount(0)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('al cerrar la app se para lo que se esté generando, aunque no haga caso', async ({ carpeta }) => {
  const { app, apartado, pids } = await abrir(carpeta, 'sorda')
  await apartado.locator('[data-tipo="finite_elements"]').click()
  await linea(apartado, 'soporte').locator('[data-hace="generar-simulacion"]').click()
  await expect(linea(apartado, 'soporte').locator('[data-fase]')).toHaveText('mallando 1/3')
  const vivos = pids()
  expect(vivos.filter(vivo).length).toBe(2)
  await app.close()
  for (const p of vivos) expect(vivo(p), `queda vivo ${p}`).toBe(false)
})
