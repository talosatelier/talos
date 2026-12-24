// A project from an earlier TALOS in the real app: opening it tells, and «Convert a copy…» asks where with the system dialog,
// launches `talos convert` and opens the copy. The dialogs are replaced, and `talos` is a fake one (pruebas/convert-fake.mjs);
// the last test goes with the real one, if it is given.
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import type { ElectronApplication, Page } from '@playwright/test'
import { anadirReciente, cargarRecientes, guardarRecientes } from '../../electron/proyectos.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { EJECUTABLE, esperarDibujo, expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'
import { abrirEspacio, dialogoDevuelve, espacioDeLaPagina, esperarProyecto, hoja, lanzarSuelta, servicio } from './ayuda-espacio.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const FAKE = join(RAIZ, 'pruebas', 'convert-fake.mjs')
const does = (v: Page, what: string) => v.locator(`[data-hace="${what}"]`)

/** The save dialog of the system, replaced: it takes the name it is offered, another one, or cancels; and writes down what it was offered. */
async function saveDialog(app: ElectronApplication, answer: 'offered' | 'cancel' | { path: string }): Promise<() => Promise<string[]>> {
  await app.evaluate(({ dialog }, a) => {
    const g = globalThis as any
    g.__offered = []
    dialog.showSaveDialog = (async (_v: unknown, o: { defaultPath?: string }) => {
      g.__offered.push(o.defaultPath ?? null)
      return a === 'cancel' ? { canceled: true, filePath: '' } : { canceled: false, filePath: a === 'offered' ? o.defaultPath : a.path }
    }) as any
  }, answer)
  return () => app.evaluate(() => (globalThis as any).__offered as string[])
}

/** Every file of a folder with its fingerprint. */
function prints(folder: string): Record<string, string> {
  const all = readdirSync(folder, { recursive: true, withFileTypes: true }).filter((d) => d.isFile()).map((d) => join(d.parentPath, d.name))
  return Object.fromEntries(all.sort().map((f) => [relative(folder, f), createHash('sha256').update(readFileSync(f)).digest('hex')]))
}

/** The app with a project open, one from an earlier TALOS next to nothing of its own, and the fake `talos`. */
async function bench(folder: string, how: string, env: Record<string, string> = {}) {
  const open = crearProyecto(join(folder, 'open'), 'completo')
  const model = crearProyecto(join(folder, 'model'), 'completo').proyecto
  const earlier = join(folder, 'mine', 'robot de ñu')
  mkdirSync(join(earlier, 'etapas'), { recursive: true }) // old names
  writeFileSync(join(earlier, 'PROYECTO.md'), '# Robot\n') // old names
  writeFileSync(join(earlier, 'pata.json'), '{"formato": "talos-conjunto/1", "piezas": []}') // old names
  const data = join(folder, 'data')
  mkdirSync(data)
  guardarRecientes(data, anadirReciente([], earlier, null, '2026-12-20T10:00:00.000Z'))
  const log = join(folder, 'log')
  writeFileSync(log, '')
  const x = await lanzarApp(['--project', open.proyecto, '--state', open.estado, '--server', PEGA], {
    TALOS_APP_DATA: data, TALOS_BIN: FAKE, TALOS_PYTHON: process.execPath, TALOS_WORKERS: folder, FAKE_CONVERT: how, FAKE_LOG: log, FAKE_MODEL: model, ...env,
  })
  await esperarDibujo(x.ventana)
  return {
    ...x, open, earlier, data, copy: `${earlier}-convertido`,
    calls: () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; args: string[] }),
    /** What there is next to the earlier project, hidden things too. */
    beside: () => readdirSync(join(folder, 'mine')).sort(),
  }
}
type Bench = Awaited<ReturnType<typeof bench>>

/** Opens the earlier one from «Open another…» or from the recent ones, and gives the notice. */
async function notice(b: Bench, from: 'dialog' | 'recent' = 'dialog') {
  await abrirEspacio(b.ventana)
  if (from === 'dialog') {
    await dialogoDevuelve(b.app, b.earlier)
    await hoja(b.ventana).locator('[data-hace="abrir-proyecto"]').click()
  } else await hoja(b.ventana).locator('[data-hace="abrir-reciente"]').click()
  const n = hoja(b.ventana).locator('[data-espacio-aviso]')
  await expect(n).toContainText('versión anterior de TALOS')
  await expect(n).toContainText('el tuyo no se toca')
  await expect(n).toContainText('hay que repetirlos')
  return n
}

for (const from of ['dialog', 'recent'] as const) {
  test(`from the ${from}: it offers a free name next to it, converts once, opens the copy, and the earlier one is as it was`, async ({ carpeta }) => {
    test.setTimeout(180_000)
    const b = await bench(carpeta, 'ok')
    try {
      const before = prints(b.earlier)
      mkdirSync(b.copy) // the first name is taken
      const offered = await saveDialog(b.app, 'offered')
      await notice(b, from)
      await does(b.ventana, 'convert-copy').dblclick()
      const copy = `${b.copy}-2`
      await esperarProyecto(b.ventana, copy)
      expect(await offered()).toEqual([copy])
      expect(b.calls().map((c) => c.args)).toEqual([['convert', b.earlier, copy, '--json']])
      expect(prints(b.earlier)).toEqual(before)
      expect(b.beside()).toEqual(['robot de ñu', 'robot de ñu-convertido', 'robot de ñu-convertido-2'])
      expect(cargarRecientes(b.data)[0]!.proyecto).toBe(copy)
      expect((await espacioDeLaPagina(b.ventana)).aviso).toBe(null)
    } finally {
      await b.app.close()
    }
  })
}

test('the dialog cancelled, a failure and a stop: nothing is opened, nothing is left, and it can be asked again', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const b = await bench(carpeta, 'slow')
  try {
    const pid = await servicio(b.app)
    const n = await notice(b)
    // Cancelled: nothing is launched and the notice stays.
    await saveDialog(b.app, 'cancel')
    await does(b.ventana, 'convert-copy').click()
    await expect(does(b.ventana, 'convert-copy')).toBeEnabled()
    await expect(n).toContainText('versión anterior de TALOS')
    expect(b.calls()).toEqual([])
    // A name that is taken: said in the words of the app, and what was there is not touched.
    mkdirSync(join(carpeta, 'taken'))
    await saveDialog(b.app, { path: join(carpeta, 'taken') })
    await does(b.ventana, 'convert-copy').click()
    await expect(n).toHaveText(new RegExp(`^No se ha convertido ${b.earlier}: ya hay algo con ese nombre, y no se toca\\. Elige otro\\. El tuyo sigue como estaba\\.`))
    expect(readdirSync(join(carpeta, 'taken'))).toEqual([])
    // Stopped halfway. Meanwhile nothing else is opened, and there is no second one, however it is asked.
    await saveDialog(b.app, 'offered')
    await does(b.ventana, 'convert-copy').click()
    await expect(b.ventana.locator('[data-converting]')).toContainText('Convirtiendo la copia…')
    await expect.poll(() => b.beside().length).toBe(2)
    const id = await b.ventana.evaluate((p) => (window as any).talos.abrirReciente((window as any).talos.espacio.recientes.find((r: any) => r.proyecto === p).id), b.earlier)
    expect(id).toEqual({ ok: false, texto: 'Ya se está convirtiendo una copia: espera a que acabe o párala.' })
    await does(b.ventana, 'stop-converting').click()
    await expect(b.ventana.locator('[data-converting]')).toHaveCount(0, { timeout: 15_000 })
    expect(b.beside()).toEqual(['robot de ñu'])
    expect(b.calls()).toHaveLength(2)
    for (const c of b.calls()) expect(vivo(c.pid)).toBe(false)
    expect([await servicio(b.app), (await espacioDeLaPagina(b.ventana)).proyecto]).toEqual([pid, b.open.proyecto])
  } finally {
    await b.app.close()
  }
})

test('closing the app halfway waits for it to tidy up: no half folder, nobody left alive', async ({ carpeta }) => {
  const b = await bench(carpeta, 'slow')
  await saveDialog(b.app, 'offered')
  await notice(b)
  await does(b.ventana, 'convert-copy').click()
  await expect.poll(() => b.beside().length).toBe(2)
  const { pid } = b.calls()[0]!
  expect(vivo(pid)).toBe(true)
  await b.app.close()
  expect([vivo(pid), b.beside()]).toEqual([false, ['robot de ñu']])
})

test('the page cannot ask for another folder: only for the id of a notice', async ({ carpeta }) => {
  const b = await bench(carpeta, 'ok')
  try {
    const offered = await saveDialog(b.app, 'offered')
    const ask = (x: unknown) => b.ventana.evaluate((y) => (window as any).talos.convertProject(y), x)
    const unknown = { ok: false, texto: 'No se sabe qué proyecto hay que convertir: vuelve a abrirlo.' }
    // The recent one is there, but nobody has tried to open it: it has no notice yet.
    for (const x of [b.earlier, '', 'x'.repeat(16), { project: b.earlier }, cargarRecientes(b.data).find((r) => r.proyecto === b.earlier)!.id]) expect(await ask(x)).toEqual(unknown)
    expect([await offered(), b.calls()]).toEqual([[], []])
  } finally {
    await b.app.close()
  }
})

test('another instance asks for an earlier one: the notice comes with its button, and what is left to do by hand is told', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const b = await bench(carpeta, 'ok', { FAKE_LINKS: 'cad/lib a b c', FAKE_LOADS: 'loads.json' })
  try {
    await saveDialog(b.app, 'offered')
    await lanzarSuelta(['--project', b.earlier, '--server', PEGA], { TALOS_APP_DATA: b.data })
    await expect(hoja(b.ventana).locator('[data-espacio-aviso]')).toContainText('versión anterior de TALOS', { timeout: 60_000 })
    await does(b.ventana, 'convert-copy').click()
    await esperarProyecto(b.ventana, b.copy)
    await expect(hoja(b.ventana).locator('[data-espacio-aviso]')).toHaveText(`La copia está hecha, en ${b.copy}, menos 4 enlaces, que no se copian: cad/lib · a · b · y 1 más. Si le hacen falta, ponlos tú. Antes de volver a pasar \`holds\`, repite \`simulate\` y copia su huella nueva en loads.json.`)
  } finally {
    await b.app.close()
  }
})

// With the real `talos convert`: TALOS_REAL_TALOS=<talos> TALOS_EARLIER_PROJECT=<folder of a project from before the English
// names, with the mesh of some part>, with TALOS_PYTHON, TALOS_WORKERS and TALOS_EXECUTORS as in development.
// TALOS_REAL_SERVER=<talos-ventana>: opened with the real service instead of the fake one.
test('with the real program: the copy opens, the earlier one is as it was, and over a name that is taken it refuses', async ({ carpeta }) => {
  const talos = process.env.TALOS_REAL_TALOS
  const earlier = process.env.TALOS_EARLIER_PROJECT
  test.skip(!talos || !earlier || EJECUTABLE !== null, 'only when the real one is given (TALOS_REAL_TALOS, TALOS_EARLIER_PROJECT)')
  test.setTimeout(300_000)
  const before = prints(earlier!)
  const copy = join(carpeta, 'the copy')
  const open = crearProyecto(join(carpeta, 'open'), 'completo')
  const { app, ventana } = await lanzarApp(['--project', open.proyecto, '--state', open.estado, '--server', process.env.TALOS_REAL_SERVER || PEGA], { TALOS_BIN: talos! })
  try {
    await esperarDibujo(ventana)
    await dialogoDevuelve(app, earlier!)
    await saveDialog(app, { path: copy })
    await abrirEspacio(ventana)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    await does(ventana, 'convert-copy').click()
    await esperarProyecto(ventana, copy)
    expect(prints(earlier!)).toEqual(before)
    expect(readdirSync(copy).length).toBeGreaterThan(0)
    // Again, over the copy: it refuses, in the words of the app.
    await abrirEspacio(ventana)
    await hoja(ventana).locator('[data-hace="abrir-proyecto"]').click()
    await does(ventana, 'convert-copy').click()
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText('ya hay algo con ese nombre')
  } finally {
    await app.close()
  }
  expect(readdirSync(carpeta).sort()).toEqual(['open', 'the copy'])
  expect(existsSync(copy)).toBe(true)
})
