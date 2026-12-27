// «Electronics» from end to end with the real app: the bridge, the separate program (a stand-in with the same contract), the designs of the
// project and the folder of the preview. What the page looks like is in pruebas/navegador/electronics.spec.ts.
import { mkdirSync, readdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { designOf, partOf } from '../electronics-design.mjs'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { expect, lanzarApp, PEGA, RAIZ, test } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
test('a design of the project and the example: opened, seen in every view, opened again when it changes; the page cannot ask for anything else', async ({ carpeta }) => {
  test.setTimeout(360_000)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const log = join(carpeta, 'log')
  writeFileSync(log, '')
  const own = join(proyecto, 'electronics')
  mkdirSync(own)
  const put = (name: string) => writeFileSync(join(own, 'mine.json'), JSON.stringify(designOf({ id: 'mine', name: { en: name, es: name } })))
  put('Leg one')
  // A part the project brings: it is not a design, and the design is another one when it changes.
  const part = join(own, 'parts', 'moteus-c1.json')
  mkdirSync(join(own, 'parts'))
  writeFileSync(part, JSON.stringify({ ...partOf('moteus-c1'), maker: 'mine' }))
  const { app, ventana, errores } = await lanzarApp(['--project', proyecto, '--state', estado, '--server', PEGA], {
    TALOS_PYTHON: join(RAIZ, 'pruebas', 'electronics-pega.mjs'), TALOS_WORKERS: carpeta, PEGA_REGISTRO: log, DBUS_SESSION_BUS_ADDRESS: 'disabled:',
  })
  // Coming in draws the 3D again, and by software on a busy computer the page has been seen not to answer for over 30 s.
  ventana.setDefaultTimeout(90_000)
  const hace = (x: string) => ventana.locator(`[data-hace="${x}"]`)
  const started = () => readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { order: string; args: string[] })
  try {
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    await hace('electronics').click()
    await expect(ventana.locator('[data-design="mine"]')).toBeVisible()
    await expect(ventana.locator('[data-design]')).toHaveCount(1)
    await ventana.locator('[data-design="mine"]').click()
    await expect(ventana.locator('.electronics__name')).toHaveText('Leg one')
    await expect(ventana.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 60_000 })
    await expect(ventana.locator('.electronics-paper p').last().locator('.insignia--mirar')).toBeVisible()
    await ventana.locator('.electronics__head [data-view="schematic"]').click()
    await ventana.locator('[data-section="boards"] [data-hace="electronics-section"]').click()
    await ventana.locator('[data-component="knee"]').click()
    await expect(ventana.locator('[data-schematic="knee"]')).toBeVisible()
    await expect(ventana.locator('[data-inside] [data-main]')).toBeVisible()
    expect(started().filter((x) => x.order === 'make')).toHaveLength(1)
    const args = started().find((x) => x.order === 'make')!.args
    expect(args.slice(0, 2)).toEqual(['--project', realpathSync(proyecto)])

    // Nothing but a design, by its name, and the files of the one that is open.
    const said = await ventana.evaluate(async () => {
      const e = (window as any).talosElectronics
      const code = async (p: Promise<any>) => { const r = await p; return r.ok ? 'ok' : r.codigo }
      const read = await e.leer({ file: 'design.json' })
      return {
        keys: Object.keys(e).sort().join(), bytes: read.bytes instanceof Uint8Array && read.bytes.length > 1000,
        no: [
          await code(e.leer({ file: '../../banco.json' })), await code(e.leer({ file: '/etc/hostname' })), await code(e.leer({})),
          await code(e.hacer({ do: 'open', design: { source: 'project', id: '../banco' } })), await code(e.hacer({ do: 'open', design: { source: 'disk', id: 'mine' } })), await code(e.hacer({ do: 'delete', design: { source: 'project', id: 'mine' } })),
        ],
      }
    })
    expect(said).toEqual({ keys: 'alCambiar,cancelar,hacer,leer,lista,quePuede', bytes: true, no: Array(6).fill('peticion_mala') })

    // Its file changes: it is said, and opened again with what was chosen.
    put('Leg two')
    await hace('electronics-leave').click()
    await hace('electronics').click()
    await expect(hace('electronics-reopen')).toBeVisible()
    await hace('electronics-reopen').click()
    await expect(ventana.locator('.electronics__name')).toHaveText('Leg two')
    await expect(ventana.locator('[data-schematic="knee"]')).toBeVisible()
    writeFileSync(part, JSON.stringify({ ...partOf('moteus-c1'), maker: 'mine, again' }))
    await hace('electronics-leave').click()
    await hace('electronics').click()
    await expect(hace('electronics-reopen')).toBeVisible()
    await hace('electronics-reopen').click()
    await expect(hace('electronics-reopen')).toHaveCount(0)
    await expect(hace('electronics-stop')).toHaveCount(0)
    // And the example, which leaves nothing in the project.
    await hace('electronics-other').click()
    await hace('electronics-open-example').click()
    await expect(ventana.locator('.electronics__head .insignia--ejemplo')).toBeVisible()
    expect(readdirSync(own).sort()).toEqual(['mine.json', 'parts'])
    expect(errores).toEqual([])
  } finally {
    await app.close().catch(() => undefined)
  }
})
