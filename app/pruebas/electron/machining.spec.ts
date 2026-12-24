// «Machining» from end to end with the real app: the bridge, the separate program (a stand-in with the same contract), its folder in
// the project, the file chosen with the dialog of the system, the PDF of the sheet and the folder of the G-code. Nothing opens on the
// screen: the dialog and `showItemInFolder` are replaced, and that is checked before pressing anything.
import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync, realpathSync, symlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { aRequest, leftOf } from '../machining-plan.mjs'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'
import { dialogoDevuelve, espacioDeLaPagina, esperarProyecto, hoja, lanzarSuelta, servicio } from './ayuda-espacio.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
async function open(folder: string, how: string, env: Record<string, string> = {}) {
  const { proyecto, estado } = crearProyecto(folder, 'completo')
  const log = join(folder, 'log')
  writeFileSync(log, '')
  const x = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: join(RAIZ, 'pruebas', 'machining-pega.mjs'), TALOS_WORKERS: folder, PEGA_MACHINING: how, PEGA_REGISTRO: log, DBUS_SESSION_BUS_ADDRESS: 'disabled:', ...env,
  })
  const step = join(folder, 'pata de fuera.step')
  writeFileSync(step, 'ISO-10303-21;')
  expect(await x.app.evaluate(({ shell, dialog }, step) => {
    const g = globalThis as any
    g.__shown = []
    const show = (r: string) => { g.__shown.push(r) }
    const pick = async () => ({ canceled: false, filePaths: [step] })
    shell.showItemInFolder = show
    shell.openPath = async () => { throw new Error('openPath') }
    dialog.showOpenDialog = pick as any
    return shell.showItemInFolder === show && dialog.showOpenDialog === (pick as any)
  }, step)).toBe(true)
  await expect(x.ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
  const started = () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; order: string; args: string[] })
  return { ...x, project: realpathSync(proyecto), started, shown: () => x.app.evaluate(() => (globalThis as any).__shown as string[]) }
}

/** Asks for something of the plan there is now in the disk, as the page does with the one it has read. */
const ask = (page: Page, what: 'ensenar' | 'pdf', id: string, more: object) => page.evaluate(async ({ what, id, more }) => {
  const m = (window as any).talosMachining
  const { sha256 } = await m.leer({ id, file: 'plan.json' })
  return m[what]({ id, sha256, ...more })
}, { what, id, more })

test('from the part to the plan: looked at, imported, generated, read back, printed and shown; the page cannot ask for anything else', async ({ carpeta }) => {
  const { app, ventana, project, started, shown, errores } = await open(carpeta, 'good')
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  try {
    await hace('machining').click()
    await ventana.locator('[data-hace="machining-assembly-part"]', { hasText: 'tapa' }).click()
    await expect(ventana.locator('[data-machining-part="tapa"] [data-part-size]')).toBeVisible({ timeout: 20_000 })
    await expect(ventana.locator('[data-part-shown]')).toBeVisible()
    await ventana.locator('[data-value="imported"]').click()
    await hace('machining-import').click()
    await expect(ventana.locator('[data-machining-part="pata de fuera.step"] [data-part-size]')).toBeVisible({ timeout: 20_000 })
    expect(existsSync(join(project, 'machining', 'imported', 'pata de fuera.step'))).toBe(true)
    await hace('machining-next').click()
    await hace('machining-material').first().check()
    await hace('machining-next').click()
    await hace('machining-machine').first().check()
    await ventana.locator('[data-step="generate"] button').click()
    await hace('machining-generate').click()
    const plan = ventana.locator('[data-plan]')
    await expect(plan).toBeVisible({ timeout: 20_000 })
    const id = readdirSync(join(project, 'machining')).find((x) => x !== 'imported')!
    const folder = join(project, 'machining', id)
    expect(started().filter((x) => x.order === 'make').every((x) => x.args[0] === '--project' && x.args[1] === project)).toBe(true)

    // A project from somebody else may bring a link where the PDF is half made.
    const own = join(carpeta, 'of the person')
    writeFileSync(own, 'mine')
    for (const x of ['sheet.es.pdf.partial', 'printed.json.partial']) symlinkSync(own, join(folder, x))
    const said = await ventana.evaluate(async ({ id, request }) => {
      const m = (window as any).talosMachining
      const { sha256 } = await m.leer({ id, file: 'plan.json' })
      const read = await m.leer({ id, file: 'paths/s1-face-1.f32' })
      const code = async (p: Promise<any>) => { const r = await p; return r.ok ? 'ok' : r.codigo }
      const pdf = await m.pdf({ id, sha256, lang: 'es' })
      return {
        keys: Object.keys(m).sort().join(), bytes: read.bytes instanceof Uint8Array && read.bytes.length, pdf,
        no: [
          await code(m.leer({ id, file: '../../banco.json' })), await code(m.leer({ id: '../..', file: 'plan.json' })), await code(m.leer({ id, file: 'gcode/01_s1_o-flute-6-1f.nc' })),
          await code(m.hacer({ ...request, do: 'plan', part: { source: 'assembly', assembly: 'banco', id: 'none' } })), await code(m.hacer({ do: 'inspect', part: { source: 'imported', id: '../banco.json' } })),
          await code(m.pdf({ id, sha256, lang: '../x' })), await code(m.ensenar({ id, sha256 })), await code(m.ensenar({ id, sha256, confirmed: 'yes' })), await code(m.ensenar({ id, confirmed: true })),
        ],
        plans: (await m.lista()).plans.map((p: any) => [p.id, p.design]),
      }
    }, { id, request: aRequest() })
    expect(said.keys).toBe('alCambiar,cancelar,ensenar,hacer,importar,leer,lista,pdf,quePuede')
    expect(said.bytes).toBeGreaterThan(0)
    expect(said.no).toEqual(['peticion_mala', 'no_esta', 'peticion_mala', 'peticion_mala', 'peticion_mala', 'peticion_mala', 'sin_confirmar', 'sin_confirmar', 'peticion_mala'])
    expect(said.plans).toEqual([[id, 'same']])
    expect(said.pdf).toEqual({ ok: true, file: `machining/${id}/sheet.es.pdf` })
    const pdf = readFileSync(join(folder, 'sheet.es.pdf'))
    expect(pdf.subarray(0, 5).toString()).toBe('%PDF-')
    expect(JSON.parse(readFileSync(join(folder, 'printed.json'), 'utf8'))).toEqual({ 'sheet.es.pdf': createHash('sha256').update(pdf).digest('hex') })
    expect(readdirSync(folder).filter((x) => x.endsWith('.partial'))).toEqual([])
    expect(readFileSync(own, 'utf8')).toBe('mine')
    await expect.poll(() => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length), 'the hidden window is gone').toBe(1)
    expect(await shown(), 'nothing is shown without the safety list').toEqual([])
    expect(await ask(ventana, 'ensenar', id, { confirmed: true })).toEqual({ ok: true })
    expect((await shown()).map((x) => x.replace(folder, ''))).toEqual([expect.stringMatching(/^\/gcode\/01_/)])
    // One line of the last file changed by hand: what was simulated is no longer what would be cut.
    const last = join(folder, 'gcode', readdirSync(join(folder, 'gcode')).filter((x) => x.endsWith('.nc')).sort().at(-1)!)
    writeFileSync(last, `${readFileSync(last, 'utf8')}G0 Z-40\n`)
    expect(await ask(ventana, 'ensenar', id, { confirmed: true })).toMatchObject({ ok: false, codigo: 'tocado' })
    expect(await shown()).toHaveLength(1)
    await ventana.locator('[data-step="export"] button').click()
    await expect(ventana.locator('[data-plan-held="touched"]')).toBeVisible()
    await expect(hace('plan-ensenar-ficheros')).toBeDisabled()
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('the list says when a plan is no longer of the part of the assembly: its file has changed, it is another file, or it is not there', async ({ carpeta }) => {
  const { app, ventana, project } = await open(carpeta, 'good')
  try {
    const design = () => ventana.evaluate(async () => (await (window as any).talosMachining.lista()).plans.map((p: any) => p.design).join())
    await ventana.evaluate(async (request) => {
      const m = (window as any).talosMachining
      const done = new Promise<void>((r) => m.alCambiar((x: any) => { if (x.hecho) r() }))
      await m.hacer({ do: 'plan', ...request })
      await done
    }, aRequest({ part: { source: 'assembly', assembly: 'banco', id: 'tapa', params: {}, thickness_mm: null } }))
    expect(await design()).toBe('same')
    const bank = join(project, 'banco.json')
    const text = readFileSync(bank, 'utf8')
    writeFileSync(bank, text.replaceAll('parts/tapa.step', 'parts/soporte.step'))
    await expect.poll(design).toBe('changed')
    writeFileSync(bank, text.replaceAll('"tapa"', '"lid"'))
    await expect.poll(design).toBe('gone')
    writeFileSync(bank, text)
    await expect.poll(design).toBe('same')
    writeFileSync(join(project, 'parts', 'tapa.step'), 'another one')
    expect(await design()).toBe('changed')
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('with a plan on screen, the part changed or the plan made again since: the files are not shown', async ({ carpeta }) => {
  const { app, ventana, project, shown } = await open(carpeta, 'good')
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  try {
    await hace('machining').click()
    await ventana.locator('[data-hace="machining-assembly-part"]', { hasText: 'tapa' }).click()
    await expect(ventana.locator('[data-machining-part="tapa"] [data-part-size]')).toBeVisible({ timeout: 20_000 })
    await hace('machining-next').click()
    await hace('machining-material').first().check()
    await hace('machining-next').click()
    await hace('machining-machine').first().check()
    await ventana.locator('[data-step="generate"] button').click()
    await hace('machining-generate').click()
    await expect(ventana.locator('[data-plan]')).toBeVisible({ timeout: 20_000 })
    await ventana.locator('[data-step="export"] button').click()
    for (const x of await ventana.locator('[data-plan-safe]').all()) await x.check()
    const show = hace('plan-ensenar-ficheros')
    await expect(show).toBeEnabled()
    // What the page read before does not count: it is looked at on pressing.
    const solid = join(project, 'parts', 'tapa.step')
    const before = readFileSync(solid)
    writeFileSync(solid, 'another one')
    await show.click()
    await expect(show).toBeDisabled()
    expect(await shown()).toEqual([])
    writeFileSync(solid, before)
    await ventana.locator('[data-step="simulate"] button').click()
    await ventana.locator('[data-step="export"] button').click()
    for (const x of await ventana.locator('[data-plan-safe]').all()) await x.check()
    await expect(show).toBeEnabled()
    const id = readdirSync(join(project, 'machining')).find((x) => x !== 'imported')!
    const file = join(project, 'machining', id, 'plan.json')
    const plan = JSON.parse(readFileSync(file, 'utf8'))
    plan.operations[1].ap_mm = 6
    writeFileSync(file, JSON.stringify(plan))
    await show.click()
    await expect(show).toBeDisabled()
    expect(await shown()).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('the sheet is printed without running anything of it or asking the network', async ({ carpeta }) => {
  const { app, ventana, project } = await open(carpeta, 'good')
  try {
    const id = await ventana.evaluate(async (request) => {
      const m = (window as any).talosMachining
      const done = new Promise<string>((r) => m.alCambiar((x: any) => { if (x.hecho) r(x.hecho.id) }))
      await m.hacer({ do: 'plan', ...request })
      return done
    }, aRequest())
    const asked: string[] = []
    const { createServer } = await import('node:http')
    const server = createServer((q, r) => { asked.push(q.url!); r.end() })
    await new Promise<void>((r) => server.listen(0, '127.0.0.1', r))
    const at = `http://127.0.0.1:${(server.address() as { port: number }).port}`
    writeFileSync(join(project, 'machining', id, 'sheet.en.html'), `<!doctype html><title>x</title><h1>Sheet</h1><img src="${at}/image"><link rel="stylesheet" href="${at}/css"><iframe src="file:///etc/hostname"></iframe><script>fetch("${at}/script")</script>`)
    // Changed by somebody else it is not printed; one that comes like that from the program is, and without running anything of it.
    expect(await ask(ventana, 'pdf', id, { lang: 'en' })).toMatchObject({ ok: false, codigo: 'tocado' })
    const folder = join(project, 'machining', id)
    const files = readdirSync(folder, { recursive: true, withFileTypes: true }).filter((f) => f.isFile()).map((f) => join(f.parentPath, f.name))
    writeFileSync(join(folder, 'machining.json'), leftOf(new Map(files.map((f) => [f.slice(folder.length + 1), readFileSync(f)]))))
    const r = await ask(ventana, 'pdf', id, { lang: 'en' })
    expect(r).toMatchObject({ ok: true })
    expect(asked).toEqual([])
    server.close()
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('with a plan under way the project is not changed, nor the state folder, whoever asks for it; once stopped, it is', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const { app, ventana, project, started } = await open(join(carpeta, 'a'), 'slow')
  const b = crearProyecto(join(carpeta, 'b'), 'completo')
  const data = await app.evaluate(({ app: a }) => a.getPath('userData'))
  const why = 'Hay un plan generándose: espera a que acabe o páralo antes de cambiar.'
  try {
    const service = await servicio(app)
    expect(await ventana.evaluate((request) => (window as any).talosMachining.hacer({ do: 'plan', ...request }), aRequest())).toEqual({ ok: true })
    await expect.poll(() => started().filter((x) => x.order === 'make').length).toBe(1)
    const { pid } = started().find((x) => x.order === 'make')!
    // From the menu, and the state folder too.
    await dialogoDevuelve(app, b.proyecto)
    expect(await ventana.evaluate(() => (window as any).talos.abrirProyecto())).toEqual({ ok: false, texto: why })
    await dialogoDevuelve(app, b.estado)
    expect(await ventana.evaluate(() => (window as any).talos.cambiarEstado())).toEqual({ ok: false, texto: why })
    // TALOS opened again with the other project: this window says it, and stays.
    const again = await lanzarSuelta(['--project', b.proyecto, '--server', PEGA], { TALOS_APP_DATA: data })
    expect(again.codigo, again.salida).toBe(0)
    await expect(hoja(ventana).locator('[data-espacio-aviso]')).toContainText(why, { timeout: 60_000 })
    expect([(await espacioDeLaPagina(ventana)).proyecto, await servicio(app), vivo(pid)]).toEqual([project, service, true])
    await ventana.evaluate(() => (window as any).talosMachining.cancelar())
    await expect.poll(() => vivo(pid), { timeout: 15_000 }).toBe(false)
    await dialogoDevuelve(app, b.proyecto)
    await ventana.evaluate(() => (window as any).talos.abrirProyecto()).catch(() => undefined)
    await esperarProyecto(ventana, b.proyecto)
  } finally {
    await app.close().catch(() => undefined)
  }
})

test('closing the app with one under way leaves nothing alive, nor the part that was being looked at', async ({ carpeta }) => {
  const { app, ventana, started } = await open(carpeta, 'deaf')
  const data = await app.evaluate(({ app: a }) => a.getPath('userData'))
  try {
    await ventana.locator('[data-hace="machining"]').click()
    await ventana.locator('[data-hace="machining-assembly-part"]').first().click()
    await expect(ventana.locator('[data-machining-phase]')).toHaveText('Buscando agujeros, cajeras y caras', { timeout: 20_000 })
  } finally {
    await app.close().catch(() => undefined)
  }
  for (const { pid } of started()) await expect.poll(() => vivo(pid), { timeout: 15_000 }).toBe(false)
  const previews = join(data, 'machining-preview')
  expect(existsSync(previews) ? readdirSync(previews) : []).toEqual([])
})
