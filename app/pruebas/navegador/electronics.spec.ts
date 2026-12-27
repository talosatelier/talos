// «Electronics» in the browser: getting in and out, one selection for its views, the schematic and the pinout, and what it says that nobody
// has checked, with a stand-in for its bridge (pruebas/puente-electronics-pega.ts). What the app does underneath is in
// pruebas/unidad/electronics-*.test.ts (there, with what the rules say and without it; here, as the app is built: RULES) and pruebas/electron/electronics.spec.ts; the 3D, in the tests of src/electronics/three.
import type { Page } from '@playwright/test'
import { RULES } from '../../src/electronics/rules.ts'
import { openedOf } from '../electronics-design.mjs'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { enumerar } from './inventario.ts'
import { abrirContraMalo, borrarCarpeta, respuestasBase, type Respuestas } from './malo.ts'
import { estado as agentIs, ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { onElectronics, putElectronicsBridge } from './puente-electronics.ts'

let base: Respuestas
let folder = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  folder = b.carpeta
})
test.afterAll(() => borrarCarpeta(folder))

/* eslint-disable @typescript-eslint/no-explicit-any */
const open = (page: Page) => abrirContraMalo(page, { r: Object.assign(structuredClone({ ...base, mallas: {}, datos: {} }), { mallas: base.mallas, datos: base.datos }) as Respuestas })
const hace = (page: Page, x: string) => page.locator(`[data-hace="${x}"]`)
const page_ = (page: Page) => page.locator('main.electronics')
const card = (page: Page) => page.locator('[data-card]')
const tab = (page: Page, v: string) => page.locator(`.electronics__head [data-view="${v}"]`)
const block = (page: Page, id: string) => page.locator(`.schematic .electronics-block:first-child [data-block="${id}"]`)
const lit = (page: Page) => page.evaluate(() => (window as any).__wiringViewer.state().lit as { components: number; wires: number; pins: number })

const title = (page: Page, section: string) => page.locator(`[data-section="${section}"] [data-hace="electronics-section"]`)
/** As a person would: what is put away is opened by its title. */
async function unfold(page: Page, section: string): Promise<void> {
  if (await title(page, section).getAttribute('aria-expanded') === 'false') await title(page, section).click()
  await expect(title(page, section)).toHaveAttribute('aria-expanded', 'true')
}
async function unfoldFinding(page: Page, code: string): Promise<void> {
  await unfold(page, 'findings')
  const line = page.locator(`[data-finding="${code}"] [data-hace="electronics-finding"]`)
  if (await line.getAttribute('aria-expanded') === 'false') await line.click()
  await expect(line).toHaveAttribute('aria-expanded', 'true')
}
/** A board, from the list of them. */
async function choose(page: Page, id: string): Promise<void> {
  await unfold(page, 'boards')
  await page.locator(`[data-component="${id}"]`).click()
}
/** How far down the column is. */
const down = (page: Page) => page.locator('.electronics-panel .panel__cuerpo').evaluate((el) => el.scrollTop)

/** The wire «bat_plus», chosen from the panel: from what is found about it or, without the rules, by its battery and its line. */
async function toWire(page: Page): Promise<void> {
  if (RULES) {
    await unfoldFinding(page, 'too_much_current')
    return page.locator('[data-finding="too_much_current"] [data-hace="electronics-point"]').click()
  }
  await choose(page, 'battery')
  for (const to of ['net:bat', 'wire:bat_plus']) await card(page).locator(`[data-to="${to}"]`).first().click()
}

async function enter(page: Page): Promise<void> {
  await trasPrimeraImagen(page)
  await hace(page, 'electronics').click()
  await expect(page_(page)).toBeVisible()
}
async function openExample(page: Page, view: 'wiring' | 'schematic' = 'schematic'): Promise<void> {
  await enter(page)
  await hace(page, 'electronics-open-example').click()
  await expect(page.locator('[data-wiring="ready"]')).toBeAttached({ timeout: 60_000 })
  await tab(page, view).click()
}

test('the first time: what it is for, the example said to be one, how to have one’s own; and the keyboard starts there', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await expect(page_(page)).toHaveAttribute('data-electronics', 'start')
    await expect(page.locator('.panel--derecha')).toHaveCount(0)
    await expect(page.locator('.zona-der [data-todavia]', { has: page.getByLabel('Ocultar la columna derecha') }).locator('.todavia__globo')).toHaveText('Ahora no se puede: «Electrónica» ocupa también esa columna.')
    await expect(hace(page, 'electronics')).toHaveAttribute('aria-current', 'true')
    await expect(page.locator('[data-no-designs]')).toHaveText('Este proyecto aún no tiene ningún diseño de electrónica.')
    await expect(page.locator('[data-example="leg"] .insignia')).toHaveText('ejemplo')
    await expect(page.locator('.electronics-start__sample')).toContainText('talos-electronics/1')
    await expect(page.locator('.electronics__body')).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(hace(page, 'electronics-open-example')).toBeFocused()
    expect(await onElectronics(page, (s) => s.asked), 'nothing is opened on its own').toEqual([])
  } finally {
    await a.cerrar()
  }
})

/** What has been found and what nobody looks at, from the band: each button opens its section and leads to its title. */
async function toFindings(page: Page): Promise<void> {
  const whole = page.viewportSize()!
  await page.setViewportSize({ width: 1280, height: 420 })
  const [dangers, found] = [title(page, 'dangers'), title(page, 'findings')]
  for (const [button, its, first] of [['electronics-to-dangers', dangers, page.locator('[data-dangers] li').first()], ['electronics-to-findings', found, page.locator('[data-testing-text]')]] as const) {
    await expect(its).toHaveAttribute('aria-expanded', 'false')
    await expect(first).toBeHidden()
    // Once more with it open: it does not close it.
    for (const _ of [1, 2]) {
      await hace(page, button).click()
      await expect(its).toHaveAttribute('aria-expanded', 'true')
      await expect(its).toBeInViewport({ ratio: 1 })
      await expect(its).toBeFocused()
      await expect(first).toBeInViewport()
      await page.locator('.electronics-panel .panel__cuerpo').evaluate((el) => el.scrollTo(0, 0))
    }
  }
  await page.setViewportSize(whole)
  await hace(page, 'electronics-to-findings').click()
  await expect(found).toHaveText('Avisos 3 1 error 1 aviso')
  await expect(found).toHaveAccessibleName('Avisos 3 1 error 1 aviso')
  await expect(found.locator('.insignia--falla')).toHaveText('1 error')
  expect(await found.locator('.icono').evaluateAll((all) => all.map((e) => getComputedStyle(e).transform === 'none')), 'the point turns, and the marks do not').toEqual([false, true, true])
  await expect(page.locator('#electronics-findings h3')).toHaveText('Lo que encuentran las reglas')
  await unfold(page, 'never')
  await expect(title(page, 'never')).toHaveText('Lo que la app no mira en ningún diseño 2')
  await expect(page.locator('[data-not-checked] li')).toHaveText(['Cuánto se calientan los hilos.', 'Si los hilos atraviesan las piezas.'])
  await expect(page.locator('[data-not-checked]')).toBeInViewport()
  await expect(dangers).toHaveText('No lo mira nadie, y puede quemar, romper o no parar 1')
  await expect(page.locator('[data-dangers] li')).toHaveText(['El calor: un hilo puede quemar.'])
  // A rule of a later TALOS: with its text, and first, because it is an error.
  const tomorrow = page.locator('[data-finding="a_rule_of_tomorrow"]')
  await expect(page.locator('[data-finding]').first()).toHaveAttribute('data-finding', 'a_rule_of_tomorrow')
  await expect(tomorrow.locator('[data-hace="electronics-finding"]')).toContainText('Algo que solo sabe mirar un TALOS posterior.')
  await expect(tomorrow.locator('.electronics-finding__text')).toBeHidden()
  await unfoldFinding(page, 'a_rule_of_tomorrow')
  await expect(tomorrow.locator('.electronics-finding__text')).toBeVisible()
  await expect(tomorrow.locator('.electronics-finding__text')).toHaveText('Algo que solo sabe mirar un TALOS posterior.')
  await expect(tomorrow.locator('.insignia')).toHaveText('Error')
}

test('with a design open it is said in sight that nobody has built it, what is assumed and what nobody has checked', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    const paper = page.locator('.electronics-paper')
    for (const view of ['wiring', 'schematic']) {
      await tab(page, view).click()
      await expect(paper).toContainText('Nadie lo ha construido')
      if (!RULES) {
        await expect(paper.locator('p').first()).toContainText('Este diseño no lo ha comprobado nadie')
        await expect(paper.locator('p').first()).toBeInViewport({ ratio: 1 })
      }
      else {
        await expect(paper.locator('p').first()).toHaveText('Reglas en pruebas Hay 1 cosa que puede quemar, romper o no parar, y que nadie mira. Verla')
        await expect(paper.locator('p').first()).toBeInViewport({ ratio: 1 })
      }
      await expect(paper.locator('p').last()).toContainText('6 modelos de pieza llevan datos supuestos o sin confirmar')
      // Which ones, one button away.
      await expect(paper.locator('[data-assumed]')).toBeHidden()
      await expect(hace(page, 'electronics-assumed')).toHaveAttribute('aria-expanded', 'false')
      await hace(page, 'electronics-assumed').click()
      await expect(hace(page, 'electronics-assumed')).toHaveAttribute('aria-expanded', 'true')
      await expect(paper.locator('[data-assumed] li').last()).toBeInViewport()
      await expect(paper.locator('[data-assumed]')).toContainText('motor «Brushless motor, 60 mm» (3 cifras de sus pines; el orden de sus pines)')
      await expect(paper.locator('[data-assumed]')).toContainText('ordenador de placa única «Raspberry Pi 5» (voltaje mínimo, 4,75 V; voltaje máximo, 5,25 V; el orden de sus pines)')
      if (RULES) await expect(hace(page, 'electronics-to-findings')).toHaveText('1 error · 1 aviso · 1 cosa sin comprobar · 2 que la app no mira')
      await hace(page, 'electronics-assumed').click()
      await expect(paper.locator('[data-assumed]')).toBeHidden()
    }
    await expect(page.locator('.electronics__head .insignia--ejemplo')).toHaveText('ejemplo')
    if (RULES) await toFindings(page)
    else await expect(page.locator('#electronics-findings, [data-finding], [data-hace="electronics-to-findings"]')).toHaveCount(0)
    // What is assumed carries its mark in the card.
    await choose(page, 'battery')
    await expect(card(page).locator('dd', { hasText: '130 A' }).locator('[data-origin="assumed"]')).toHaveText('supuesto')
    await expect(card(page).locator('li', { hasText: 'Cuál de los dos contactos es el positivo' }).locator('[data-origin="assumed"]')).toHaveText('supuesto')
    // Of the motor nobody publishes anything: none of its figures passes for one, and its text says what it is.
    await choose(page, 'hip_motor')
    await expect(card(page).locator('[data-origin="not_published"]').first()).toHaveText('no publicado')
    await expect(card(page).locator('[data-origin="source"]')).toHaveCount(0)
    await expect(card(page)).toContainText('No es un motor a la venta')
  } finally {
    await a.cerrar()
  }
})

test('one selection for all the views; leaving and coming back loses nothing; Esc goes back to the 3D', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page)
    await expect(tab(page, 'schematic')).toHaveAttribute('aria-selected', 'true')
    await block(page, 'knee').locator('[data-rove]').click()
    await expect(page.locator('[data-schematic="knee"]')).toBeVisible()
    await expect(card(page)).toHaveAttribute('data-card', 'component:knee')
    await page.locator('[data-pin="CAN1.1"]').click()
    await expect(card(page)).toHaveAttribute('data-card', 'pin:knee:CAN1.1')
    await expect(card(page).locator('h2')).toHaveText('CAN_H')
    // Its line is what is lit in the schematic, on the bus and in 3D.
    await expect(page.locator('[data-bus="can_h"] .scheme-strand').first()).not.toHaveAttribute('data-dim')
    await expect(page.locator('[data-bus="can_h"] .scheme-strand').nth(1)).toHaveAttribute('data-dim', 'true')
    expect((await lit(page)).wires).toBe(3)
    await tab(page, 'wiring').click()
    await expect(page.locator('.wiring .visor-lienzo')).toBeVisible()
    await expect(card(page)).toHaveAttribute('data-card', 'pin:knee:CAN1.1')
    await page.keyboard.press('Escape')
    await expect(page_(page)).toHaveCount(0)
    await expect(hace(page, 'electronics'), 'the keyboard is back where it came in').toBeFocused()
    await trasPrimeraImagen(page)
    await hace(page, 'electronics').click()
    await expect(page_(page)).toHaveAttribute('data-electronics', 'wiring')
    await expect(card(page)).toHaveAttribute('data-card', 'pin:knee:CAN1.1')
    await expect(page.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 60_000 })
    await expect.poll(async () => (await lit(page)).wires).toBe(3)
    expect((await onElectronics(page, (s) => s.asked)).length, 'the design is not opened again').toBe(1)
  } finally {
    await a.cerrar()
  }
})

test('in 3D: what is clicked is chosen, and its card says from where to where a wire goes', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    await choose(page, 'computer')
    await expect(card(page)).toHaveAttribute('data-card', 'component:computer')
    await expect(card(page).locator('h2'), 'it was chosen at the bottom of the panel, and its card is above').toBeInViewport({ ratio: 1 })
    const at = await page.evaluate(() => (window as any).__wiringViewer.whereIs('computer') as { x: number; y: number })
    await hace(page, 'electronics-clear').click()
    await expect(card(page)).toHaveCount(0)
    await page.locator('[data-wiring] canvas').click({ position: at })
    await expect(card(page)).toHaveAttribute('data-card', /^(component:computer|pin:computer:)/)
    await toWire(page)
    await expect(card(page)).toHaveAttribute('data-card', 'wire:bat_plus')
    for (const x of ['Batería · XT60.1 +', 'Fusible principal · IN.1 IN', 'VBAT · 22,2 V', 'AWG 12', 'Cable de la batería', 'calculado, no medido']) await expect(card(page)).toContainText(x)
    // The end of the wire, from its card.
    await card(page).locator('[data-to="pin:fuse:IN.1"]').click()
    await expect(card(page)).toHaveAttribute('data-card', 'pin:fuse:IN.1')
  } finally {
    await a.cerrar()
  }
})

test('in 3D: a wire without a path is said by its name, the rest is seen, and a ring on a pin is clicked where it is', async ({ page, vigilancia }) => {
  void vigilancia
  const half = openedOf()
  half.design.wires.find((w) => w.id === 'bat_plus')!.path_mm = [[0, 0, 0], [0, 0, 0]]
  await putElectronicsBridge(page, {}, half)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    await expect(page.locator('[data-wiring-said="untraced"]')).toHaveText(/^Un hilo está sin trazar y no se ve: Batería · XT60\.1 \S+ a Fusible principal · IN\.1 \S+ \(bat_plus\)\.$/)
    await expect(page.locator('[data-wiring-failed]')).toHaveCount(0)
    await expect(page.locator('[data-wiring-approximate]')).toBeVisible()
    expect(await page.evaluate(() => (window as any).__wiringViewer.state().triangles.cables)).toBeGreaterThan(1000)
    // Framed, its ring is in the middle of the canvas, over whatever is before it.
    await toWire(page)
    await card(page).locator('[data-to="pin:fuse:IN.1"]').click()
    await hace(page, 'electronics-frame').click()
    const ring = () => page.evaluate(() => (window as any).__wiringViewer.whereIs('fuse:IN.1') as { x: number; y: number })
    const at = await ring()
    await page.locator('[data-wiring] canvas').click({ position: at })
    await expect(card(page)).toHaveAttribute('data-card', 'pin:fuse:IN.1')
  } finally {
    await a.cerrar()
  }
})

test('in 3D: what it says of a wire without a path is said in the language that is chosen, also with the design open', async ({ page, vigilancia }) => {
  void vigilancia
  const half = openedOf()
  half.design.wires.find((w) => w.id === 'bat_plus')!.path_mm = [[0, 0, 0], [0, 0, 0]]
  await ponerPuenteFalso(page)
  await putElectronicsBridge(page, {}, half)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    const said = page.locator('[data-wiring-said="untraced"]')
    await expect(said).toContainText('Un hilo está sin trazar y no se ve')
    await hace(page, 'abrir-ajustes').click()
    await page.locator('[data-hace="elegir-idioma"][data-valor="en"]').click()
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(said).toContainText(/^One wire /)
    await expect(said).not.toContainText('hilo')
  } finally {
    await a.cerrar()
  }
})

test('in 3D: a wire that is chosen is seen through what is before it, in dashes, and where nothing is it is not painted twice', async ({ page, vigilancia }) => {
  void vigilancia
  test.setTimeout(120_000)
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    /** Looking at the wire from there, the points of the canvas that change with what is seen through, and in how many dashes; and in its middle, how many are red and how many change. */
    const through = (id: string, from: [number, number, number]) => page.evaluate(([id, from]) => {
      const v = (window as any).__wiringViewer
      v.layers({ functions: null, voltages: null, mechanics: false })
      const w = v.opened.design.wires.find((x: any) => x.id === id)
      v.select({ kind: 'wire', id }, { components: new Set([w.from, w.to].map((p: string) => p.split(':')[0])), pins: new Set(), nets: new Set(), wires: new Set([id]) })
      v.camera.position.copy(v.controls.target)
      for (const k of [0, 1, 2]) v.camera.position.setComponent(k, v.camera.position.getComponent(k) + from[k]!)
      v.goTo({ kind: 'wire', id })
      const px = (on: boolean): Uint8Array => {
        v.behind.visible = v.behind.visible && on
        v.drawNow()
        const gl = v.renderer.getContext()
        const out = new Uint8Array(gl.drawingBufferWidth * gl.drawingBufferHeight * 4)
        gl.readPixels(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight, gl.RGBA, gl.UNSIGNED_BYTE, out)
        return out
      }
      const [on, off] = [px(true), px(false)]
      const [wide, high] = [v.renderer.getContext().drawingBufferWidth, v.renderer.getContext().drawingBufferHeight]
      const found = { all: 0, dashes: 0, red: 0, middle: 0 }
      const changed = new Uint8Array(on.length / 4)
      for (let i = 0; i < on.length; i += 4) {
        const near = Math.max(Math.abs((i / 4) % wide - wide / 2), Math.abs(Math.floor(i / 4 / wide) - high / 2)) < 30
        const changes = Math.abs(on[i]! - off[i]!) + Math.abs(on[i + 1]! - off[i + 1]!) + Math.abs(on[i + 2]! - off[i + 2]!) > 24
        if (changes) { found.all++; changed[i / 4] = 1 }
        if (near && changes) found.middle++
        if (near && off[i]! > 150 && off[i + 1]! < 90) found.red++
      }
      // Each piece that changes, apart from the others; one of a few points is an edge.
      for (let i = 0; i < changed.length; i++) {
        if (!changed[i]) continue
        let size = 0
        const next = [i]
        changed[i] = 0
        while (next.length > 0) {
          const at = next.pop()!
          size++
          for (const to of [at - 1, at + 1, at - wide, at + wide]) if (changed[to]) { changed[to] = 0; next.push(to) }
        }
        if (size >= 12) found.dashes++
      }
      return found
    }, [id, from] as const)
    // From behind its motor.
    const hidden = await through('hip_ph_a', [0, 300, 0])
    expect(hidden.all).toBeGreaterThan(250)
    expect(hidden.dashes, 'in one piece it looks stuck on the motor').toBeGreaterThanOrEqual(4)
    // This one goes into its plug, which hides its end; its middle has nothing before it.
    const open = await through('bat_out', [300, 0, 40])
    expect(open.red).toBeGreaterThan(200)
    expect(open.middle).toBe(0)
  } finally {
    await a.cerrar()
  }
})

test('in 3D: if the graphics card lets go of it, it says so in its place, and says nothing more once it is back', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    const lost = page.locator('[data-wiring-lost]')
    await expect(lost).toHaveCount(0)
    await page.evaluate(() => {
      const gl = document.querySelector<HTMLCanvasElement>('[data-wiring] canvas')!.getContext('webgl2')!
      ;(window as any).__card = gl.getExtension('WEBGL_lose_context')
      ;(window as any).__card.loseContext()
    })
    await expect(lost).toContainText('El 3D se ha apagado')
    await expect(lost).toBeInViewport({ ratio: 1 })
    const frames = () => page.evaluate(() => (window as any).__wiringViewer.frames as number)
    const had = await frames()
    await page.evaluate(() => (window as any).__card.restoreContext())
    await expect(lost).toHaveCount(0)
    await expect.poll(frames).toBeGreaterThan(had)
  } finally {
    await a.cerrar()
  }
})

test('the layers: what is hidden is in none of the views, and it is brought back in one go', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page)
    const strands = (fn: string) => page.locator(`.scheme-strand[data-fn="${fn}"]`)
    await expect(strands('phase')).toHaveCount(6)
    const before = (await page.evaluate(() => (window as any).__wiringViewer.state().seen)) as number
    await page.locator('[data-hace="electronics-layer"][data-layer="phase"]').click()
    await expect(page.locator('[data-layer="phase"]')).toHaveAttribute('aria-pressed', 'false')
    await expect(strands('phase')).toHaveCount(0)
    await expect.poll(() => page.evaluate(() => (window as any).__wiringViewer.state().seen)).toBe(before - 6)
    await page.locator('[data-hace="electronics-volts"][data-layer="22.2"]').click()
    await expect(page.locator('.scheme-strand[data-target="wire:bat_plus"]')).toHaveCount(0)
    await hace(page, 'electronics-show-all').click()
    await expect(strands('phase')).toHaveCount(6)
    await expect(hace(page, 'electronics-show-all')).toHaveCount(0)
    await tab(page, 'wiring').click()
    await expect(hace(page, 'electronics-ghost')).toHaveAttribute('min', '0.05')
    await expect(hace(page, 'electronics-ghost')).toHaveAttribute('max', '0.25')
    await hace(page, 'electronics-explode').fill('0.5')
    await expect.poll(() => page.evaluate(() => (window as any).__wiringViewer.state().apart)).toBeCloseTo(0.5)
  } finally {
    await a.cerrar()
  }
})

test('inside a motor board: its microcontroller and its driver with their SPI at 3V3; and the pins of the chip, said to be logical', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page)
    await choose(page, 'knee')
    const inside = page.locator('[data-inside]')
    await expect(inside.locator('[data-main] .scheme-block__title')).toContainText('STM32')
    for (const x of ['DRV_CS', 'DRV_SCK', 'DRV_MOSI', 'DRV_MISO']) {
      await expect(inside.locator(`[data-line^="${x}/"]`), x).toHaveCount(1)
      await expect(inside.locator(`[data-main] [data-row="${x}"] .drawing-chip`)).toHaveText('SPI')
      await expect(inside.locator(`[data-main] [data-row="${x}"] .drawing-volts`)).toHaveText('3V3')
    }
    // The 120 Ω are where the bus ends, and nowhere else.
    await expect(page.locator('[data-bus] .bus-end')).toHaveCount(2)
    expect((await page.locator('[data-bus] .bus-end').evaluateAll((es) => es.map((e) => e.getAttribute('data-end')))).sort()).toEqual(['can', 'end'])
    await expect(page.locator('[data-bus]')).toContainText('120 Ω')
    await expect(page.locator('.pinout__notice'), 'the order of its connectors is the real one').toHaveCount(0)
    await page.getByRole('radio', { name: /STM32/ }).click()
    await expect(page.locator('.pinout__notice')).toHaveText('Pines lógicos · su sitio real no está comprobado')
    await expect(page.locator('.pinout-bank figcaption').first()).toHaveText('Banco lógico 1')
    await expect(page.locator('.pinout-hole')).toHaveCount(4 * (await page.locator('.pinout-bank').count()))
    // Out of the chip, a pin of its SPI lights up what is at the other end of it inside the board.
    const line = inside.locator('[data-line^="DRV_SCK/"] .scheme-strand__line')
    await line.evaluate((el) => el.scrollIntoView({ block: 'center' }))
    // On the line itself: its box is as tall as what it goes up, and there are others in it.
    const on = await line.evaluate((el) => { const p = (el as SVGPathElement).getPointAtLength(3).matrixTransform((el as SVGPathElement).getScreenCTM()!); return { x: p.x, y: p.y } })
    await page.mouse.click(on.x, on.y)
    await expect(card(page)).toHaveAttribute('data-card', /^pin:knee:U3\./)
    await expect(inside.locator('[data-line^="DRV_SCK/"] .scheme-strand')).toHaveAttribute('data-chosen', 'true')
    await expect(inside.locator('[data-line^="DRV_CS/"] .scheme-strand')).toHaveAttribute('data-dim', 'true')
    await hace(page, 'electronics-all-boards').click()
    await expect(page.locator('[data-schematic=""]')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('one finding of many wires: pressed, all of them are lit in every view; a very long one is cut in sight, and is all there when asked', async ({ page, vigilancia }) => {
  test.skip(!RULES, 'this build shows nothing of the rules')
  void vigilancia
  const wires = openedOf().design.wires.filter((w) => /^(hip|knee)_[abc]$/.test(w.net) || w.net === 'can_h').map((w) => ({ kind: 'wire' as const, id: w.id }))
  expect(wires.length).toBeGreaterThan(6)
  const long = 'Un hilo que se dobla demasiado. '.repeat(400)
  await putElectronicsBridge(page, {}, openedOf({}, { findings: [
    { code: 'bend_too_tight', level: 'warning', text: { en: 'Many wires', es: 'Muchos hilos se doblan demasiado.' }, at: wires },
    { code: 'not_checkable', level: 'info', text: { en: long, es: long }, at: [] },
  ] }))
  const a = await open(page)
  try {
    await openExample(page)
    await block(page, 'knee').locator('[data-rove]').click()
    await unfoldFinding(page, 'bend_too_tight')
    await unfoldFinding(page, 'not_checkable')
    const row = page.locator('[data-finding="bend_too_tight"]')
    await expect(row.locator('[data-hace="electronics-point"]')).toHaveCount(4)
    await row.locator('[data-hace="electronics-light"]').click()
    await expect(row.locator('[data-hace="electronics-light"]')).toHaveAttribute('aria-pressed', 'true')
    await expect(card(page), 'nothing is chosen: it is many things').toHaveCount(0)
    await expect(page.locator('[data-schematic=""]'), 'they are of several boards').toBeVisible()
    const lit = page.locator('.schematic .electronics-block:first-child .scheme-strand:not([data-dim])')
    await expect(lit).toHaveCount(wires.length)
    await expect.poll(() => page.evaluate(() => (window as any).__wiringViewer.state().lit.wires)).toBe(wires.length)
    await row.locator('[data-hace="electronics-all-places"]').click()
    await expect(row.locator('[data-hace="electronics-point"]')).toHaveCount(wires.length)
    // One of them is chosen: only that one. And the finding is no longer what is lit.
    await row.locator('[data-hace="electronics-point"]').last().click()
    await expect(lit).toHaveCount(1)
    await expect(row.locator('[data-hace="electronics-light"]')).toHaveAttribute('aria-pressed', 'false')
    const said = page.locator('[data-finding="not_checkable"] .electronics-finding__text')
    expect((await said.innerText()).length).toBeLessThan(500)
    await said.locator('[data-hace="electronics-whole-text"]').click()
    expect((await said.innerText()).length).toBeGreaterThan(3900)
  } finally {
    await a.cerrar()
  }
})

test('the column: on opening a design only the layers and how it looks are open, first in 3D also with something chosen; what is opened stays so', async ({ page, vigilancia }) => {
  void vigilancia
  await page.setViewportSize({ width: 1280, height: 800 })
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    const names = () => page.locator('.electronics-panel section').evaluateAll((all) => all.map((e) => e.getAttribute('data-section') ?? 'card'))
    const opened = () => page.locator('.electronics-panel [data-hace="electronics-section"][aria-expanded="true"]').evaluateAll((all) => all.map((e) => e.closest('section')!.getAttribute('data-section')))
    const rest = RULES ? ['findings', 'dangers', 'never', 'boards', 'about'] : ['boards', 'about']
    expect(await names()).toEqual(['layers', 'look', 'card', ...rest])
    expect(await opened()).toEqual(['layers', 'look'])
    for (const name of ['layers', 'look', ...rest]) await expect(title(page, name), `${name}: its title, without going down`).toBeInViewport({ ratio: 1 })
    await expect(hace(page, 'electronics-flow')).toBeInViewport({ ratio: 1 })
    if (RULES) {
      for (const [mark, says] of [['falla', '1 error'], ['mirar', '1 aviso']]) {
        const its = title(page, 'findings').locator(`.insignia--${mark}`)
        await expect(its).toHaveText(says!)
        await expect(its).toBeInViewport({ ratio: 1 })
      }
      expect(await title(page, 'findings').evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    }
    // One is opened, and no other; with the keyboard, which stays on its title.
    await title(page, 'about').focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('[data-description]')).toBeVisible()
    expect(await opened()).toEqual(['layers', 'look', 'about'])
    await expect(title(page, 'about')).toBeFocused()
    expect(await title(page, 'about').evaluate((el) => [el.matches(':focus-visible'), getComputedStyle(el).outlineStyle])).toEqual([true, 'solid'])
    await page.keyboard.press('Space')
    await expect(page.locator('[data-description]')).toBeHidden()
    await expect(title(page, 'about')).toBeFocused()
    // Put away with the keyboard inside: it goes to the title.
    await unfold(page, 'boards')
    await page.locator('[data-component="imu"]').focus()
    await title(page, 'boards').evaluate((el) => (el as HTMLElement).click())
    await expect(title(page, 'boards')).toBeFocused()
    // «Show all» goes on being there with the layers put away.
    await page.locator('[data-layer="phase"]').click()
    await title(page, 'layers').click()
    await expect(page.locator('[data-layer="phase"]')).toBeHidden()
    await hace(page, 'electronics-show-all').click()
    await expect(hace(page, 'electronics-show-all')).toHaveCount(0)
    await expect(title(page, 'layers')).toHaveAttribute('aria-expanded', 'false')
    // Another view, and out and in again.
    await unfold(page, 'boards')
    await tab(page, 'schematic').click()
    expect(await names()).toEqual(['card', 'layers', ...rest])
    expect(await opened()).toEqual(['boards'])
    await page.keyboard.press('Escape')
    await trasPrimeraImagen(page)
    await hace(page, 'electronics').click()
    expect(await opened()).toEqual(['boards'])
    await tab(page, 'wiring').click()
    expect(await opened()).toEqual(['look', 'boards'])
  } finally {
    await a.cerrar()
  }
})

test('what is chosen shows its card under the layers in 3D: the column stays at its top if its title is seen there, and goes down to it, and no more, if not', async ({ page, vigilancia }) => {
  void vigilancia
  await page.setViewportSize({ width: 1280, height: 800 })
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    const order = () => page.locator('.electronics-panel section').evaluateAll((all) => all.slice(0, 3).map((e) => [e.getAttribute('data-section') ?? 'card', e.getBoundingClientRect().top] as const))
    const name = card(page).locator('h2')
    await choose(page, 'knee')
    await expect(name).toBeInViewport({ ratio: 1 })
    expect(await down(page), 'seen from the top').toBe(0)
    const three = await order()
    expect(three.map(([x]) => x)).toEqual(['layers', 'look', 'card'])
    expect([...three].sort((x, y) => x[1] - y[1])).toEqual(three)
    // A low window: down to where the title is whole, and no more.
    await page.setViewportSize({ width: 1280, height: 480 })
    await choose(page, 'imu')
    await expect(name).toHaveText('Sensor inercial')
    await expect(name).toBeInViewport({ ratio: 1 })
    expect(await down(page)).toBeGreaterThan(0)
    const left = await name.evaluate((el) => el.closest('.panel__cuerpo')!.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom)
    expect(Math.abs(left)).toBeLessThan(2)
    // In the schematic the card is the first.
    await tab(page, 'schematic').click()
    await choose(page, 'knee')
    expect(await down(page)).toBe(0)
    expect((await order())[0]![0]).toBe('card')
    if (!RULES) return
    // From a finding, the column does not move.
    await tab(page, 'wiring').click()
    await unfoldFinding(page, 'a_rule_of_tomorrow')
    const point = page.locator('[data-finding="a_rule_of_tomorrow"] [data-hace="electronics-point"]').first()
    await point.scrollIntoViewIfNeeded()
    const top = () => point.evaluate((el) => el.getBoundingClientRect().top)
    const before = await top()
    await point.click()
    await expect(card(page)).toHaveAttribute('data-card', 'pin:knee:CAN1.1')
    expect(Math.abs(await top() - before)).toBeLessThan(2)
  } finally {
    await a.cerrar()
  }
})

test('at 1366 × 768, the title of the card of a pin chosen in the 3D is seen whole, without going down by hand', async ({ page, vigilancia }) => {
  void vigilancia
  await page.setViewportSize({ width: 1366, height: 768 })
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page, 'wiring')
    await choose(page, 'fuse')
    await hace(page, 'electronics-frame').click()
    const at = await page.evaluate(() => (window as any).__wiringViewer.whereIs('fuse:IN.1') as { x: number; y: number })
    await page.locator('[data-wiring] canvas').click({ position: at })
    await expect(card(page)).toHaveAttribute('data-card', /^pin:fuse:/)
    await expect(card(page).locator('h2')).toBeInViewport({ ratio: 1 })
  } finally {
    await a.cerrar()
  }
})

test('a finding of hundreds of places and two thousand letters: one line, and open it does not go out of the column; when the design is opened again, it is closed', async ({ page, vigilancia }) => {
  test.skip(!RULES, 'this build shows nothing of the rules')
  void vigilancia
  await page.setViewportSize({ width: 1280, height: 800 })
  const o = openedOf()
  const at = [
    ...o.design.wires.map((w) => ({ kind: 'wire' as const, id: w.id })), ...o.design.nets.map((n) => ({ kind: 'net' as const, id: n.id })), ...o.design.components.map((c) => ({ kind: 'component' as const, id: c.id })),
    ...o.design.components.flatMap((c) => o.parts[c.part]!.pins.map((p) => ({ kind: 'pin' as const, id: `${c.id}:${p.id}` }))),
  ]
  expect(at.length).toBeGreaterThan(200)
  const long = 'Nadie ha mirado esto: `servo.max_voltage` y lo que cuelga de ahí. '.repeat(31)
  expect(long.length).toBeGreaterThan(2000)
  const mine = (sha: string) => ({ opened: openedOf({ id: 'mine' }, { findings: [{ code: 'not_looked_at', level: 'warning', text: { en: long, es: long }, at }] }), sha256: sha.repeat(64) })
  const server = await putElectronicsBridge(page)
  server.designs.set('mine', mine('a'))
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-design="mine"]').click()
    await expect(page.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 60_000 })
    await unfold(page, 'findings')
    const row = page.locator('[data-finding="not_looked_at"]')
    const line = row.locator('[data-hace="electronics-finding"]')
    const over = () => page.locator('.electronics-panel .panel__cuerpo').evaluate((el) => el.scrollWidth - el.clientWidth)
    expect((await line.boundingBox())!.height).toBeLessThan(30)
    await expect(line).toHaveText(/^Aviso Nadie ha mirado esto: servo\.max_voltage y /)
    await expect(line).toHaveAccessibleName(/^Aviso Nadie ha mirado esto: servo\.max_voltage y /)
    // Cut by the style, with its dots.
    expect(await line.locator('.linea-sim__texto').evaluate((el) => [getComputedStyle(el).textOverflow, el.scrollWidth > el.clientWidth])).toEqual(['ellipsis', true])
    expect(await over()).toBeLessThanOrEqual(0)
    await line.focus()
    await page.keyboard.press('Enter')
    await expect(line).toHaveAttribute('aria-expanded', 'true')
    await expect(line).toHaveText('Aviso')
    await row.locator('[data-hace="electronics-whole-text"]').click()
    await row.locator('[data-hace="electronics-all-places"]').click()
    await expect(row.locator('[data-hace="electronics-point"]')).toHaveCount(at.length)
    expect(await over()).toBeLessThanOrEqual(0)
    // The design changes and is opened again while the keyboard is in it.
    server.designs.set('mine', mine('b'))
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(hace(page, 'electronics-reopen')).toBeVisible()
    await row.locator('[data-hace="electronics-light"]').focus()
    await hace(page, 'electronics-reopen').evaluate((el) => (el as HTMLElement).click())
    await expect(line).toHaveAttribute('aria-expanded', 'false', { timeout: 60_000 })
    await expect(title(page, 'findings')).toHaveAttribute('aria-expanded', 'true')
    await expect(page.locator('.electronics__body')).toBeFocused()
    // It may be another one: what was opened inside is closed too.
    await line.click()
    await expect(row.locator('[data-hace="electronics-point"]')).toHaveCount(4)
    await expect(row.locator('[data-hace="electronics-whole-text"]')).toHaveAttribute('aria-expanded', 'false')
  } finally {
    await a.cerrar()
  }
})

test('a schematic wider than its place says so, and is seen whole with one button', async ({ page, vigilancia }) => {
  void vigilancia
  await page.setViewportSize({ width: 1060, height: 700 })
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page)
    const paper = page.locator('.schematic')
    const over = () => paper.evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(await over()).toBeGreaterThan(20)
    await hace(page, 'electronics-whole').click()
    await expect.poll(over).toBeLessThanOrEqual(0)
    await expect(hace(page, 'electronics-whole')).toHaveCount(0)
    await hace(page, 'electronics-fit').click()
    await expect(hace(page, 'electronics-whole')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('with the keyboard alone: the arrows go from one board to another, Enter chooses, and one gets to a pin', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page)
  const a = await open(page)
  try {
    await openExample(page)
    const now = () => page.evaluate(() => document.activeElement?.closest('[data-block]')?.getAttribute('data-block') ?? document.activeElement?.getAttribute('data-pin') ?? null)
    await block(page, 'battery').locator('[data-rove]').focus()
    const seen = [await now()]
    // To the right until the column of the motor boards; and up, if one comes in by what closes their bus.
    for (let i = 0; i < 6 && !['hip', 'knee'].includes(seen.at(-1)!); i++) {
      await page.keyboard.press(seen.at(-1) === 'end' ? 'ArrowUp' : 'ArrowRight')
      seen.push(await now())
    }
    expect(new Set(seen).size, seen.join(' ')).toBe(seen.length)
    expect(['hip', 'knee']).toContain(seen.at(-1))
    await page.keyboard.press('Enter')
    await expect(page.locator(`[data-schematic="${seen.at(-1)}"]`)).toBeVisible()
    await expect(card(page)).toHaveAttribute('data-card', `component:${seen.at(-1)}`)
    // One stop of Tab for each drawing: the pins of a computer are not forty.
    await expect(page.locator('.pinout [data-rove][tabindex="0"]')).toHaveCount(1)
    await page.locator('.pinout [data-rove][tabindex="0"]').focus()
    const first = await now()
    await page.keyboard.press('ArrowDown')
    const second = await now()
    expect(second).not.toBe(first)
    await page.keyboard.press('Space')
    await expect(card(page)).toHaveAttribute('data-card', `pin:${seen.at(-1)}:${second}`)
  } finally {
    await a.cerrar()
  }
})

test('from the card of a component of the assembly: it goes in with it, and it is chosen if the design has it', async ({ page, vigilancia }) => {
  void vigilancia
  const renamed = openedOf({ assembly: 'banco' })
  for (const c of renamed.design.components) if (c.id === 'imu') c.id = 'motor'
  const swap = (p: string) => p.replace(/^imu:/, 'motor:')
  for (const n of renamed.design.nets) n.pins = n.pins.map(swap)
  for (const w of renamed.design.wires) Object.assign(w, { from: swap(w.from), to: swap(w.to) })
  await putElectronicsBridge(page, {}, renamed)
  const a = await open(page)
  try {
    await trasPrimeraImagen(page)
    if (!(await page.locator('[data-cuerpo="motor"]').isVisible())) await page.locator('.lista-cuerpos__cabecera').click()
    await page.locator('[data-cuerpo="motor"]').click()
    await hace(page, 'component-electronics').click()
    await hace(page, 'electronics-open-example').click()
    await expect(card(page)).toHaveAttribute('data-card', 'component:motor')
  } finally {
    await a.cerrar()
  }
})

test('the project changes and the assembly does not: its 3D is not drawn again; when a part of it moves, it is, once', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page, {}, openedOf({ assembly: 'banco' }))
  const a = await open(page)
  const drawn = () => page.evaluate(() => (window as any).__drawn as number)
  const reads = () => a.malo.cuenta['/api/v1/project'] ?? 0
  try {
    await openExample(page, 'wiring')
    await expect.poll(() => page.evaluate(() => (window as any).__wiringViewer.state().triangles.mechanics as number)).toBeGreaterThan(0)
    await page.evaluate(() => {
      const w = window as any
      const first = w.__wiringViewer.open.bind(w.__wiringViewer)
      w.__drawn = 0
      w.__wiringViewer.open = (...x: unknown[]) => { w.__drawn++; return first(...x) }
    })
    for (let i = 0; i < 2; i++) {
      const before = reads()
      a.malo.emitir()
      await expect.poll(reads).toBeGreaterThan(before)
      // The answer has to get to the page, and nothing on it says that it did: the change below would be counted with it.
      await page.waitForTimeout(700)
    }
    expect(await drawn()).toBe(0)
    a.malo.esc.r.conjuntos.banco.assembly.parts.find((p: any) => p.id === 'base').placement = { position_mm: [0, 0, 5] }
    a.malo.emitir(['banco.json'])
    await expect.poll(drawn).toBe(1)
    await expect(page.locator('[data-wiring="ready"]')).toBeAttached({ timeout: 60_000 })
  } finally {
    await a.cerrar()
  }
})

test('the designs of the project: one that changes says so and is opened again; one that cannot be read says why', async ({ page, vigilancia }) => {
  void vigilancia
  const server = await putElectronicsBridge(page)
  server.designs.set('mine', { opened: openedOf({ id: 'mine', name: { en: 'Mine', es: 'El mío' } }), sha256: 'a'.repeat(64) })
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-design="mine"]').click()
    await expect(page.locator('.electronics__name')).toHaveText('El mío')
    await expect(page.locator('.electronics__head .insignia--ejemplo')).toHaveCount(0)
    server.designs.set('mine', { opened: openedOf({ id: 'mine', name: { en: 'Mine, two', es: 'El mío, dos' } }), sha256: 'b'.repeat(64) })
    await page.keyboard.press('Escape')
    await trasPrimeraImagen(page)
    await hace(page, 'electronics').click()
    await expect(page.locator('.electronics-bar')).toContainText('Este diseño, o una de sus piezas, ha cambiado desde que lo abriste.')
    await hace(page, 'electronics-reopen').click()
    await expect(page.locator('.electronics__name')).toHaveText('El mío, dos')
    await expect(page.locator('.electronics-bar')).toHaveCount(0)
    // One that is no longer there: it is said, and what was open stays.
    await hace(page, 'electronics-other').click()
    await onElectronics(page, (s) => { s.options.refuses = undefined })
    server.designs.delete('mine')
    await page.locator('[data-design="mine"]').click()
    await expect(page.locator('.electronics-bar[role="alert"]')).toContainText('No hay ningún diseño «mine».')
    await hace(page, 'electronics-back-to-design').click()
    await expect(page.locator('.electronics__name')).toHaveText('El mío, dos')
  } finally {
    await a.cerrar()
  }
})

test('without leaving the page: the design changes, and it is said when the window comes back and when an agent ends its turn', async ({ page, vigilancia }) => {
  void vigilancia
  const server = await putElectronicsBridge(page)
  const is = (sha: string, name = 'El mío') => server.designs.set('mine', { opened: openedOf({ id: 'mine', name: { en: 'Mine', es: name } }), sha256: sha.repeat(64) })
  is('a')
  await ponerPuenteAgentes(page, { semilla: [{ perfil: 'Escritor', sueltos: [{ tipo: 'persona.mensaje', texto: 'Hola', fotos: 0 }, { tipo: 'agente.estado', estado: 'trabajando' }] }] })
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-design="mine"]').click()
    await expect(page.locator('.electronics__name')).toHaveText('El mío')
    const bar = page.locator('[data-bar="changed"]')
    is('b', 'El mío, cambiado')
    await expect(bar).toHaveCount(0)
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(bar).toBeVisible()
    await hace(page, 'electronics-reopen').click()
    // The one that has changed is the one that is open now: its file changed while it was being opened, it would be opened as it is then.
    await expect(page.locator('.electronics__name')).toHaveText('El mío, cambiado', { timeout: 60_000 })
    await expect(bar).toHaveCount(0)
    await expect(page.locator('[data-wiring="ready"]')).toBeAttached({ timeout: 60_000 })
    is('c')
    await agentIs(page, 0, 'espera_mensaje')
    await expect(bar).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

for (const width of [1280, 1600]) {
  test(`the card of a motor board, ${width} wide: three warnings and then its figures; the rest and the citations open and close with the keyboard, and no value is broken in many lines`, async ({ page, vigilancia }) => {
    void vigilancia
    await page.setViewportSize({ width, height: 900 })
    await putElectronicsBridge(page)
    const a = await open(page)
    try {
      await openExample(page)
      await choose(page, 'knee')
      const [items, more] = [card(page).locator('[data-conditions] > li'), hace(page, 'electronics-conditions')]
      await expect(items).toHaveCount(8)
      await expect(items.nth(2)).toBeVisible()
      await expect(items.nth(3)).toBeHidden()
      await expect(more).toHaveText('Ver los otros 5')
      const first = items.first()
      await expect(first.locator('[data-cited]')).toBeHidden()
      await first.locator('[data-hace="electronics-cite"]').focus()
      await page.keyboard.press('Enter')
      await expect(first.locator('[data-cited]')).toBeVisible()
      await expect(first.locator('[data-hace="electronics-cite"]')).toHaveAttribute('aria-expanded', 'true')
      await expect(items.nth(1).locator('[data-cited]'), 'each one opens its own').toBeHidden()
      await page.keyboard.press('Space')
      await expect(first.locator('[data-cited]')).toBeHidden()
      await more.focus()
      await page.keyboard.press('Enter')
      await expect(items.last()).toBeVisible()
      await expect(more).toBeFocused()
      // What is written between backticks is code, and nobody sees them.
      await expect(items.locator('code')).toHaveText('servo.max_voltage')
      expect(await card(page).innerText()).not.toContain('`')
      await page.keyboard.press('Enter')
      await expect(items.nth(3)).toBeHidden()
      // The name and the value of a figure, side by side and in two lines at most; its citation, under the two at the whole width.
      const rows = await card(page).locator('dl').evaluate((dl) => {
        const line = parseFloat(getComputedStyle(dl).lineHeight)
        const inner = (e: Element) => { const s = getComputedStyle(e); return e.getBoundingClientRect().height - parseFloat(s.paddingTop) - parseFloat(s.paddingBottom) }
        return [...dl.querySelectorAll('dt')].map((dt) => {
          const [dd, under] = [dt.nextElementSibling!, dt.nextElementSibling!.nextElementSibling]
          const has = under?.classList.contains('electronics-under') ? under : null
          return {
            name: dt.textContent, side: Math.abs(dd.getBoundingClientRect().top - dt.getBoundingClientRect().top) < 2 && dd.getBoundingClientRect().left > dt.getBoundingClientRect().left,
            lines: Math.max(inner(dt), inner(dd)) / line, under: has ? [has.getBoundingClientRect().width / dl.getBoundingClientRect().width, has.getBoundingClientRect().top - dt.getBoundingClientRect().bottom] : null,
          }
        })
      })
      expect(rows.length).toBeGreaterThan(6)
      for (const r of rows) {
        expect(r.side, `${r.name}: its value beside it`).toBe(true)
        expect(r.lines, `${r.name}: lines`).toBeLessThan(2.5)
        if (r.under) { expect(r.under[0], `${r.name}: the whole width`).toBeGreaterThan(0.98); expect(r.under[1], `${r.name}: under it`).toBeGreaterThanOrEqual(-1) }
      }
      expect(await card(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
      // Another board begins folded: what was opened was of this one.
      await more.click()
      await choose(page, 'computer')
      await expect(more).toHaveAttribute('aria-expanded', 'false')
    } finally {
      await a.cerrar()
    }
  })
}

test('a figure from a shop says in its row, with words, that it is not of the maker, and what its citation lacks', async ({ page, vigilancia }) => {
  void vigilancia
  const shop = openedOf()
  const battery = shop.parts['tattu-funfly-6s-1300']!
  battery.sources = [{ id: 'shop', title: 'Page of a shop', url: 'https://shop.example/', read: '2026-12-25', kind: 'other' }]
  battery.electrical.max_a = { value: 130, origin: 'source', source: 'shop' }
  await putElectronicsBridge(page, {}, shop)
  const a = await open(page)
  try {
    await openExample(page)
    await choose(page, 'battery')
    await expect(card(page).locator('[data-not-of-maker]')).toBeVisible()
    await expect(card(page).locator('[data-not-of-maker]')).toHaveText('no es del fabricante')
    await expect(card(page).locator('[data-citation-lacks="revision at"]')).toHaveText('falta: revisión, página')
    await expect(page.locator('[data-assumed]')).toContainText('corriente máxima, 130 A, y no es del fabricante')
    // Nothing goes out of the panel.
    expect(await card(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
  } finally {
    await a.cerrar()
  }
})

test('while it opens: its phase in words and «Stop»; if the program cannot be used it says why, and it is asked again', async ({ page, vigilancia }) => {
  void vigilancia
  await putElectronicsBridge(page, { waits: true })
  const a = await open(page)
  try {
    await enter(page)
    await hace(page, 'electronics-open-example').click()
    await expect(page.locator('.electronics-bar')).toContainText('Abriendo «Una pierna»: Leyendo el diseño')
    await expect(hace(page, 'electronics-open-example')).toBeDisabled()
    await onElectronics(page, (s) => s.put({ estado: { do: 'open', design: { source: 'example', id: 'leg' }, fase: 'checking' } }))
    await expect(page.locator('.electronics-bar')).toContainText(RULES ? 'Repasando las conexiones' : 'Preparando el dibujo')
    await hace(page, 'electronics-stop').click()
    await expect(page.locator('.electronics-bar')).toHaveCount(0)
    expect(await onElectronics(page, (s) => s.stopped)).toBe(1)
    await page.keyboard.press('Escape')
    await onElectronics(page, (s) => { s.options.can = { electronics: null, why: 'los programas de TALOS de este equipo son de antes de la electrónica y no saben abrir sus diseños. Ejecuta «talos setup» en una terminal para ponerlos al día y vuelve aquí.' } })
    await trasPrimeraImagen(page)
    await hace(page, 'electronics').click()
    await expect(page.locator('.electronics-bar[role="alert"]')).toContainText('Ahora no se puede abrir ningún diseño: los programas de TALOS de este equipo son de antes de la electrónica y no saben abrir sus diseños. Ejecuta «talos setup»')
    await onElectronics(page, (s) => { delete s.options.can })
    await hace(page, 'electronics-ask-again').click()
    await expect(page.locator('.electronics-bar')).toHaveCount(0)
    await expect(hace(page, 'electronics-open-example')).toBeEnabled()
  } finally {
    await a.cerrar()
  }
})

test('without its bridge it is off, and says why; and it and «Machining» are never both in the same place', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await open(page)
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('[data-todavia]', { hasText: 'Electrónica' }).locator('.todavia__globo')).toHaveText('Ahora no se puede: la aplicación no da «Electrónica».')
    await expect(hace(page, 'electronics')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

for (const [lang, names, says] of [
  ['es', ['Motor de apertura de cadera izquierda', 'Driver de apertura de cadera izquierda'], ['Motor de apertura de cadera izquierda · PH.3 A', 'a Driver de apertura de cadera izquierda · X1.1 A', 'hip_ph_a']],
  ['en', ['Left hip abduction and rotation motor', 'Left hip abduction and rotation driver'], ['Left hip abduction and rotation motor · PH.3 A', 'to Left hip abduction and rotation driver · X1.1 A', 'hip_ph_a']],
] as const) {
  test.describe(`a wire, ${lang}`, () => {
    test.use({ viewport: { width: 1280, height: 800 }, locale: lang === 'es' ? 'es-ES' : 'en-US' })
    test('is said whole from one end to the other wherever it is pressed or pointed at, an end to a line, with names as long as those of a robot', async ({ page, vigilancia }) => {
      void vigilancia
      const o = openedOf()
      for (const [i, id] of ['hip_motor', 'hip'].entries()) o.design.components.find((c) => c.id === id)!.label = { en: names[i]!, es: names[i]! }
      o.check.findings = [{ code: 'x', level: 'warning', text: { en: 'Short', es: 'Corto' }, at: [{ kind: 'wire', id: 'hip_ph_a' }, { kind: 'pin', id: 'hip:CAN_DBG1.2' }] }]
      await putElectronicsBridge(page, {}, o)
      const a = await open(page)
      /** Its lines, as they are seen; and that none of it is cut, neither by its box nor by the column. */
      const whole = async (at: ReturnType<Page['locator']>) => {
        await at.scrollIntoViewIfNeeded()
        expect((await at.locator('.electronics-wire > span').allInnerTexts())).toEqual([...says])
        const seen = await at.evaluate((el) => {
          const box = (el.closest('.panel__cuerpo') ?? el.closest('.visor__lienzo')!).getBoundingClientRect()
          const rows = [...el.querySelectorAll('.electronics-wire > span')].map((e) => e.getBoundingClientRect())
          return { cut: [el, ...el.querySelectorAll('*')].filter((e) => getComputedStyle(e).display !== 'inline' && e.scrollWidth > e.clientWidth + 1).map((e) => e.className), out: rows.some((r) => r.left < box.left || r.right > box.right + 0.5), under: rows.every((r, i) => i === 0 || r.top >= rows[i - 1]!.bottom - 0.5) }
        })
        expect(seen).toEqual({ cut: [], out: false, under: true })
      }
      try {
        await openExample(page, 'wiring')
        if (RULES) {
          await unfoldFinding(page, 'x')
          const points = page.locator('[data-finding="x"] [data-hace="electronics-point"]')
          await whole(points.first())
          // A pin with a long name too: how it ends is what tells it from the next one.
          expect(await points.nth(1).evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
        }
        await choose(page, 'hip')
        await card(page).locator('[data-to="net:hip_a"]').click()
        await whole(card(page).locator('[data-to="wire:hip_ph_a"]'))
        await card(page).locator('[data-to="wire:hip_ph_a"]').click()
        await expect(card(page)).toHaveAttribute('data-card', 'wire:hip_ph_a')
        await whole(page.locator('[data-wiring-under]'))
        await expect(card(page).locator('h2 .electronics-wire > span')).toHaveText([names[0], `${lang === 'es' ? 'a' : 'to'} ${names[1]}`, 'hip_ph_a'])
        for (const to of await card(page).locator('[data-hace="electronics-go"] .fila__texto').all()) expect(await to.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
      } finally {
        await a.cerrar()
      }
    })
  })
}

for (const [style, theme, width, height, lang] of [['hoy', 'claro', 1280, 800, 'en'], ['hoy', 'oscuro', 1600, 1000, 'es'], ['marco', 'oscuro', 1280, 800, 'es'], ['mesa', 'claro', 1100, 800, 'en']] as const) {
  test.describe(`${style} ${theme} ${width} ${lang}`, () => {
    test.use({ viewport: { width, height }, locale: lang === 'es' ? 'es-ES' : 'en-US' })
    test('nothing sticks out or is cut, no label of a drawing is wider than its box, every control does something or says why not, and nothing is green', async ({ page, vigilancia }) => {
      void vigilancia
      test.setTimeout(240_000)
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await putElectronicsBridge(page)
      const a = await open(page)
      const look = async (where: string) => {
        const out = await page_(page).evaluate((m) => {
          const c = m.getBoundingClientRect()
          return [...m.querySelectorAll('*')].filter((e) => {
            const r = e.getBoundingClientRect()
            return r.width > 1 && e.checkVisibility() && !e.closest('.todavia__globo, svg, .visor-host, .schematic') && (r.left < c.left - 1 || r.right > c.right + 1)
          }).map((e) => `${e.tagName} ${e.className}`)
        })
        expect(out, `${where}: sticks out`).toEqual([])
        const cut = await page_(page).evaluate((m) => [...m.querySelectorAll('button, label, h1, h2, h3, dt, .pestana')].filter((e) => e.checkVisibility() && !e.matches('.fila') && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline').map((e) => (e as HTMLElement).innerText))
        expect(cut, `${where}: cut`).toEqual([])
        // Of the drawings: what is written in a label or in a board fits in it.
        const wide = await page_(page).evaluate((m) => [
          ...[...m.querySelectorAll('.drawing-chip, .drawing-volts')].filter((e) => e.querySelector('text')!.getBoundingClientRect().width > e.querySelector('rect')!.getBoundingClientRect().width),
          ...[...m.querySelectorAll('.scheme-block')].filter((e) => { const r = e.querySelector('.scheme-block__body')!.getBoundingClientRect(); return [...e.querySelectorAll('.scheme-block__title, .scheme-block__sub, .scheme-row > text')].some((x) => { const q = x.getBoundingClientRect(); return q.left < r.left - 0.5 || q.right > r.right + 0.5 }) }),
        ].map((e) => e.textContent))
        expect(wide, `${where}: does not fit`).toEqual([])
        const dead = (await enumerar(page)).filter((v) => !v.hace && !v.todavia && !v.fila && v.como === 'control' && !v.clave.startsWith('canvas')).map((v) => v.clave)
        expect(dead, where).toEqual([])
        const green = await page_(page).evaluate((m) => {
          const probe = document.createElement('i')
          probe.style.color = 'var(--bien)'
          m.append(probe)
          const bien = getComputedStyle(probe).color
          probe.remove()
          return [...m.querySelectorAll('*')].filter((e) => { const s = getComputedStyle(e); return s.color === bien || s.backgroundColor === bien || s.fill === bien || s.stroke === bien }).length
        })
        expect(green, `${where}: green`).toBe(0)
      }
      try {
        await enter(page)
        await expect(hace(page, 'electronics-open-example')).toBeVisible()
        await look('start')
        await hace(page, 'electronics-open-example').click()
        await expect(page.locator('[data-wiring="ready"]')).toBeVisible({ timeout: 60_000 })
        await look('wiring')
        // All that the column has, open.
        for (const name of ['findings', 'dangers', 'never', 'boards', 'about']) if (await title(page, name).count() > 0) await unfold(page, name)
        for (const b of await page.locator('.electronics-panel [data-hace="electronics-finding"]').all()) await b.click()
        await expect(page.locator('.electronics-panel [data-folds][hidden]')).toHaveCount(0)
        await look('the whole column')
        await tab(page, 'schematic').click()
        await look('all the boards')
        for (const id of ['computer', 'knee', 'imu', 'power', 'end', 'hip_motor']) {
          await choose(page, id)
          await expect(page.locator(`[data-schematic="${id}"]`)).toBeVisible()
          await look(id)
        }
        await choose(page, 'knee')
        for (const r of await page.locator('.pinout__which [role="radio"]').all()) {
          await r.click()
          await look(`pins of ${await r.innerText()}`)
        }
        await page.locator('[data-pin]').first().click()
        await look('a pin')
      } finally {
        await a.cerrar()
      }
    })
  })
}
