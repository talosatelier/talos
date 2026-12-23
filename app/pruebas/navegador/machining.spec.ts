// «Machining» in the browser: getting in and out, the wizard step by step and how it looks, with a stand-in for its bridge
// (pruebas/puente-machining-pega.ts). The plan on screen is in machining-plan.spec.ts; what the app does underneath, in
// pruebas/unidad/machining-process.test.ts and pruebas/electron/machining.spec.ts.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { dosAgentes } from './como-el-boceto.ts'
import { enumerar } from './inventario.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase, type Respuestas } from './malo.ts'
import { ponerPuenteAgentes } from './puente-agentes.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { onMachining, putMachiningBridge } from './puente-machining.ts'

let base: Respuestas
let folder = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  folder = b.carpeta
})
test.afterAll(() => borrarCarpeta(folder))

const open = (page: Page) => abrirContraMalo(page, { r: Object.assign(structuredClone({ ...base, mallas: {}, datos: {} }), { mallas: base.mallas, datos: base.datos }) as Respuestas })
const hace = (page: Page, x: string) => page.locator(`[data-hace="${x}"]`)
const page_ = (page: Page) => page.locator('main.machining')
const step = (page: Page, x: string) => page.locator(`[data-step="${x}"] button`)
const box = (page: Page, label: string) => page_(page).getByLabel(label, { exact: true })
/** Left enough time for a second click not to be taken for the double of the first (400 ms). */
const QUIET = 500

async function enter(page: Page): Promise<void> {
  await trasPrimeraImagen(page)
  await hace(page, 'machining').click()
  await expect(page_(page)).toBeVisible()
}
/** With a part of the library, its material, a machine and the reference tools: up to «Generate». */
async function upToGenerate(page: Page): Promise<void> {
  await page.locator('[data-value="library"]').click()
  await page.locator('[data-part="servo_bracket"]').click()
  await expect(page.locator('[data-part-size]')).toHaveText(/^80 × 60 × 12 mm/)
  for (const x of ['stock', 'machine']) {
    await hace(page, 'machining-next').click()
    await expect(page.locator(`[data-machining="${x}"]`)).toBeVisible()
  }
  await hace(page, 'machining-machine').first().check()
  await step(page, 'generate').click()
  await expect(hace(page, 'machining-generate')).toBeEnabled()
}
/** What sticks out of the section, and every control in it that neither does anything nor says why it is off. */
async function fits(page: Page, where: string): Promise<void> {
  const out = await page_(page).evaluate((m) => {
    const c = m.getBoundingClientRect()
    return [...m.querySelectorAll('*')].filter((e) => {
      const r = e.getBoundingClientRect()
      return r.width > 1 && !e.closest('.todavia__globo, svg, .visor-host') && (r.left < c.left - 1 || r.right > c.right + 1)
    }).map((e) => `${e.tagName} ${e.className}`)
  })
  expect(out, `${where}: sticks out`).toEqual([])
  const cut = await page_(page).evaluate((m) => [...m.querySelectorAll('button, label, .machining-text, .opcion__texto, h2, h3')].filter((e) => e.checkVisibility() && !e.closest('.machining-reader-only') && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline'
    && !(e as HTMLElement).className.includes('fila')).map((e) => (e as HTMLElement).innerText))
  expect(cut, `${where}: cut`).toEqual([])
}

test('it is entered from the list on the left; the first time nothing is chosen, and each step not open yet says what is missing', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await expect(page.locator('.panel--derecha')).toHaveCount(0)
    await expect(page.locator('.panel--izquierda')).toBeVisible()
    await expect(page.locator('.zona-der [data-todavia]', { has: page.getByLabel('Ocultar la columna derecha') }).locator('.todavia__globo')).toHaveText('Ahora no se puede: «Mecanizado» ocupa también esa columna.')
    await expect(hace(page, 'machining')).toHaveAttribute('aria-current', 'true')
    await expect(hace(page, 'machining-assembly-part')).toHaveText(['base', 'tapa', 'soporte'])
    await expect(page.locator('[data-step]')).toHaveCount(7)
    await expect(step(page, 'part')).toHaveAttribute('aria-current', 'step')
    for (const x of ['stock', 'machine', 'tools', 'generate', 'simulate', 'export']) {
      await expect(step(page, x)).toBeDisabled()
      await expect(page.locator(`[data-step="${x}"] .todavia__globo`)).toHaveText('Ahora no se puede: falta elegir la pieza.')
    }
    // The keyboard starts at the step, and Tab goes to the first of its controls.
    await expect(page.locator('.machining__body')).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(page.locator('[data-value="assembly"]')).toBeFocused()
  } finally {
    await a.cerrar()
  }
})

test('from the card of a part: it goes in with it, drawn in 3D and with its drawing; Esc goes back to the 3D and nothing is lost', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await trasPrimeraImagen(page)
    await hace(page, 'desplegar-piezas').click()
    await page.locator('[data-cuerpo="tapa"]').click()
    await hace(page, 'machine-this-part').click()
    await expect(page.locator('[data-machining-part="tapa"]')).toBeVisible()
    expect(await onMachining(page, (s) => s.asked)).toEqual([{ do: 'inspect', part: { source: 'assembly', assembly: 'banco', id: 'tapa', params: {}, thickness_mm: null } }])
    await expect.poll(async () => Number(await page.locator('[data-part-shown]').getAttribute('data-part-shown'))).toBeGreaterThan(10)
    await expect(page.locator('.machining-part__drawing').getByRole('img', { name: /^Plano de / })).toBeVisible()
    await page.locator('[data-value="library"]').click()
    await page.keyboard.press('Escape')
    await expect(page_(page)).toHaveCount(0)
    await expect(hace(page, 'machining'), 'the keyboard is back where it came in').toBeFocused()
    await expect(page.locator('.panel--derecha [data-elegido="tapa"]'), 'the part is still chosen').toBeVisible()
    await trasPrimeraImagen(page)
    await hace(page, 'machining').click()
    await expect(page.locator('[data-machining-part="tapa"]')).toBeVisible()
    await expect(page.locator('[data-part-size]')).toBeVisible()
    expect((await onMachining(page, (s) => s.asked)).length, 'it is not looked at again').toBe(1)
  } finally {
    await a.cerrar()
  }
})

test('the holes that look like a thread are asked, never taken for one; pointing at one marks it on the drawing', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await hace(page, 'machining-assembly-part').first().click()
    const ask = page.locator('[data-machining-ask="M3"]')
    await expect(ask).toContainText('4 agujeros de Ø2,5 mm tienen la medida de una rosca M3. ¿Lo son?')
    const what = (id: string) => page.locator(`[data-hole="${id}"] select`)
    await expect(what('h1')).toHaveValue('')
    await what('h1').selectOption('plain')
    await expect(ask).toContainText('3 agujeros')
    await hace(page, 'machining-holes-thread').click()
    await expect(ask).toHaveCount(0)
    await expect(what('h2')).toHaveValue('thread:M3')
    await expect(what('h1'), 'what had been said is not changed').toHaveValue('plain')
    await what('h5').selectOption('fit:H7')
    await what('h5').focus()
    await expect(page.locator('[data-drawing-mark]')).toHaveCount(1)
    const at = () => page.locator('[data-drawing-mark]').evaluate((e) => `${e.getAttribute('cx')} ${e.getAttribute('cy')}`)
    const seen = [await at()]
    for (const id of ['h1', 'h2', 'h3', 'h4']) {
      await page.locator(`[data-hole="${id}"]`).hover()
      await expect.poll(at, id).not.toBe(seen.at(-1))
      seen.push(await at())
    }
    expect(new Set(seen).size, 'each one in its place').toBe(5)
    // To read its figures, the drawing alone in its row; and back.
    const drawing = page.locator('.machining-part__drawing .machining-drawing')
    const small = (await drawing.boundingBox())!
    await hace(page, 'machining-drawing-big').click()
    await expect(hace(page, 'machining-drawing-big')).toHaveAttribute('aria-pressed', 'true')
    const large = (await drawing.boundingBox())!
    expect(large.width * large.height).toBeGreaterThan(2 * small.width * small.height)
    await hace(page, 'machining-drawing-big').click()
    expect((await drawing.boundingBox())!.height).toBe(small.height)
  } finally {
    await a.cerrar()
  }
})

test('the part changes while the wizard is filled in: it is looked at again and said, and what was said of a hole follows it', async ({ page, vigilancia }) => {
  void vigilancia
  const server = await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await hace(page, 'machining-assembly-part').filter({ hasText: 'tapa' }).click()
    const what = (id: string) => page.locator(`[data-hole="${id}"] select`)
    await what('h2').selectOption('thread:M3')
    await hace(page, 'machining-next').click()
    await hace(page, 'machining-material').first().check()
    await hace(page, 'machining-next').click()
    await hace(page, 'machining-machine').first().check()
    await step(page, 'generate').click()
    server.moved = true
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    const news = page.locator('[data-part-news]')
    await expect(news).toHaveText('La pieza ha cambiado desde que la miraste: esta es la de ahora. Mírala antes de generar.')
    await expect(what('h3')).toHaveValue('thread:M3')
    await expect(what('h2'), 'it is not on the one that has its name now').toHaveValue('')
    await expect(page.locator('[data-plan]')).toHaveCount(0)
    await step(page, 'generate').click()
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    await expect(page.locator('[data-plan]')).toBeVisible()
    await step(page, 'part').click()
    await expect(news).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('the library: filters, and its measures within their limits; a bad number is not taken and says so', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-value="library"]').click()
    await expect(hace(page, 'machining-library-part')).toHaveCount(9)
    await box(page, 'Tiempo').selectOption('15')
    await expect(hace(page, 'machining-library-part')).toHaveCount(2)
    await box(page, 'Máquina').selectOption('axis4')
    await box(page, 'Material').selectOption('steel')
    await expect(hace(page, 'machining-library-part')).toHaveCount(0)
    await hace(page, 'machining-clear-filters').click()
    await page.locator('[data-part="servo_bracket"]').click()
    const asked = () => onMachining(page, (s) => s.asked.map((x) => x.part.params.thickness as number))
    await expect.poll(asked).toEqual([12])
    const thickness = box(page, 'Espesor')
    await thickness.fill('10,5')
    expect(await asked(), 'not at each key').toEqual([12])
    await thickness.press('Enter')
    await expect.poll(asked).toEqual([12, 10.5])
    await thickness.fill('900')
    await thickness.blur()
    await expect(page.locator('.machining-field__bad')).toHaveText(/entre \d+ y \d+\. Se queda en 10,5\.$/)
    await expect(thickness).toHaveValue('10,5')
    // Esc in a box that is being written takes back what was written, and does not leave the section.
    await thickness.fill('11')
    await thickness.press('Escape')
    await expect(thickness).toHaveValue('10,5')
    await expect(page_(page)).toBeVisible()
    expect(await asked()).toEqual([12, 10.5])
    await thickness.press('Escape')
    await expect(page_(page)).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('to the end with the keyboard and the mouse: block, machine and tools go in the request; the plan is shown', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-value="library"]').click()
    await page.locator('[data-part="servo_bracket"]').focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('[data-part-size]')).toBeVisible()
    await hace(page, 'machining-next').click()
    await expect(page.getByRole('radio', { name: /Aluminio 6061/ }), 'the recommended one').toBeChecked()
    await page.locator('[data-value="own"]').click()
    await expect(box(page, 'Largo (X)')).toHaveValue('86')
    await box(page, 'Alto (Z)').fill('15')
    await page.getByRole('radio', { name: /Rápido/ }).check()
    await box(page, 'Precio del material (opcional)').fill('8,5')
    await hace(page, 'machining-next').click()
    await expect(page.locator('.machining__next .todavia__globo')).toHaveText('Ahora no se puede: falta elegir la máquina.')
    await hace(page, 'machining-machine').first().check()
    await box(page, 'Nombre').fill('La del taller')
    await box(page, 'Potencia').fill('1.500')
    await page.getByLabel('Sonda para el cero').check()
    await hace(page, 'machining-next').click()
    await page.getByRole('radio', { name: /Pestañas/ }).check()
    await expect(page.getByRole('radio', { name: /M6/ }), 'changes inside the file, only with LinuxCNC').toBeDisabled()
    await expect(page.locator('.machining-radios .todavia__globo')).toHaveText(/^Ahora no se puede: solo con LinuxCNC\. Con grbl 1\.1, .+\.$/)
    await step(page, 'machine').click()
    await box(page, 'Control').selectOption('linuxcnc')
    await hace(page, 'machining-next').click()
    await page.getByRole('radio', { name: /M6/ }).check()
    await hace(page, 'machining-tool-add').click()
    await box(page, 'Tipo').selectOption('chamfer')
    await box(page, 'Diámetro').fill('8')
    await box(page, 'Ángulo de punta').fill('90')
    await expect(box(page, 'Tuerca o portaherramientas'), 'not known').toHaveValue('')
    await expect(box(page, 'Tuerca o portaherramientas')).toHaveAccessibleDescription(/lo más ancho justo encima de la herramienta/)
    await box(page, 'Tuerca o portaherramientas').fill('25')
    await hace(page, 'machining-tool-remove').first().click()
    await hace(page, 'machining-next').click()
    await dormir(QUIET)
    await hace(page, 'machining-generate').dblclick()
    await expect(page.locator('[data-plan]')).toBeVisible()
    const plans = (await onMachining(page, (s) => s.asked)).filter((x) => x.do === 'plan')
    expect(plans.length, 'a double click asks for one').toBe(1)
    expect(plans[0]).toMatchObject({
      material: 'al6061', mode: 'fast', holding: 'tabs', tool_change: 'm6', stock: { auto: false, size_mm: [86, 66, 15] }, cost: { material_eur_kg: 8.5 },
      machine: { name: 'La del taller', controller: 'linuxcnc', spindle_w: 1500, probe: true },
    })
    expect(plans[0].tools.map((x: { number: number }) => x.number)).toEqual([2, 3, 4, 5, 6])
    expect(plans[0].tools.at(-1)).toMatchObject({ kind: 'chamfer', d_mm: 8, tip_angle_deg: 90, holder_d_mm: 25 })
    // Once there is a plan, what changes in the steps before says that it is no longer of that, and can be generated again.
    await expect(page.locator('[data-machining-bar]')).toHaveCount(0)
    await step(page, 'tools').click()
    await page.getByRole('radio', { name: /Mordaza/ }).check()
    await step(page, 'export').click()
    await expect(page.locator('[data-machining-bar="outdated"]')).toContainText('Este plan es de lo que había antes')
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    await expect(page.locator('[data-machining-bar]')).toHaveCount(0)
    await expect(page.locator('[data-machining="export"]')).toBeVisible()
    // The next time, the machine and the tools are there; the part is not.
    await page.reload()
    await enter(page)
    await expect(page.locator('[data-machining-part]')).toHaveCount(0)
    await expect(page.locator('[data-plan]'), 'and the plan is on the list').toHaveCount(1)
    await page.locator('[data-value="library"]').click()
    await page.locator('[data-part="servo_bracket"]').click()
    await step(page, 'tools').click()
    await expect(page.locator('[data-tool]')).toHaveCount(5)
    await step(page, 'machine').click()
    await expect(box(page, 'Nombre')).toHaveValue('La del taller')
  } finally {
    await a.cerrar()
  }
})

test('while it runs: its phase in words, «Stop», and it goes on outside; what fails says why in the words of the program', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await upToGenerate(page)
    await onMachining(page, (s) => { s.options.waits = true })
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    const phase = page.locator('[data-machining-phase]')
    await expect(phase).toHaveText('Calculando las trayectorias')
    await onMachining(page, (s) => { s.put({ estado: { do: 'plan', part: s.asked.at(-1).part, fase: 'second_opinion', hecho: 4, total: 8 } }) })
    await expect(phase).toHaveText('Repasándolo con otro programa')
    expect(await page.locator('.avance').evaluate((e) => (e.firstElementChild as HTMLElement).offsetWidth / (e as HTMLElement).offsetWidth)).toBeCloseTo(0.5, 1)
    await step(page, 'machine').click()
    await expect(page.locator('.machining__background')).toContainText('Generando el plan: Repasándolo con otro programa')
    await hace(page, 'machining-leave').click()
    await expect(hace(page, 'machining').getByRole('img', { name: 'en marcha' })).toBeVisible()
    await trasPrimeraImagen(page)
    await hace(page, 'machining').click()
    await hace(page, 'machining-see-running').click()
    await dormir(QUIET)
    await hace(page, 'machining-stop').click()
    await expect(hace(page, 'machining-generate')).toBeVisible()
    await expect(page.locator('[data-machining-trouble]'), 'stopping it is not a failure').toHaveCount(0)
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    const why = 'No hay ninguna broca de 2,5 mm en tu almacén: <b>los cuatro agujeros</b> se quedan sin hacer.'
    await onMachining(page, (s, texto) => { s.put({ fallo: { do: 'plan', part: s.asked.at(-1).part, texto, codigo: 'no_tool' } }) }, why)
    await expect(page.locator('[data-machining-why]')).toHaveText(why)
    await expect(hace(page, 'machining-generate')).toBeEnabled()
  } finally {
    await a.cerrar()
  }
})

test('the list of plans: one whose design has changed says so; one that is opened fills the steps with what it was asked with', async ({ page, vigilancia }) => {
  void vigilancia
  const server = await putMachiningBridge(page)
  const a = await open(page)
  try {
    await enter(page)
    await upToGenerate(page)
    await dormir(QUIET)
    await hace(page, 'machining-generate').click()
    await expect(page.locator('[data-plan]')).toBeVisible()
    await page.reload()
    server.design = 'changed'
    await enter(page)
    await expect(page.locator('[data-machining-plans]')).toContainText('Placa de servo')
    await expect(page.locator('[data-plan-look]')).toHaveText(['El diseño ha cambiado: vuelve a generar'])
    await hace(page, 'machining-open-plan').click()
    await expect(page.locator('[data-machining="generate"]')).toBeVisible()
    await expect(page.locator('[data-machining-bar]'), 'it is of what is put').toHaveCount(0)
    server.plans.get('servo_bracket').files.set('plan.json', Buffer.from('{"half'))
    await step(page, 'part').click()
    await hace(page, 'machining-open-plan').click()
    await expect(page.locator('[data-plan-trouble]')).toHaveText('Hay algo que esta versión de TALOS no entiende (plan.json).')
  } finally {
    await a.cerrar()
  }
})

test('importing: a STEP goes in as it is; a DXF asks for its thickness before looking at it', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page, { picks: 'placa rara.DXF' })
  const a = await open(page)
  try {
    await enter(page)
    await page.locator('[data-value="imported"]').click()
    await hace(page, 'machining-import').click()
    await expect(page.locator('[data-machining-part="placa rara.DXF"]')).toBeVisible()
    expect((await onMachining(page, (s) => s.asked)).length).toBe(0)
    await box(page, 'Grosor').fill('5')
    await box(page, 'Grosor').press('Enter')
    await expect(page.locator('[data-part-size]')).toBeVisible()
    await onMachining(page, (s) => { s.options.picks = 'pata.step' })
    await hace(page, 'machining-import').click()
    await expect(page.locator('[data-machining-part="pata.step"] [data-part-size]')).toBeVisible()
    await expect(hace(page, 'machining-imported-part')).toHaveText(['placa rara.DXF', 'pata.step'])
  } finally {
    await a.cerrar()
  }
})

test('from the left column one goes back to the agents and the notes: the box is there and has the focus', async ({ page, vigilancia }) => {
  void vigilancia
  await ponerPuenteFalso(page)
  await ponerPuenteAgentes(page, dosAgentes())
  await putMachiningBridge(page)
  const a = await open(page)
  try {
    for (const go of [
      () => hace(page, 'nuevo-agente').click(), () => hace(page, 'encargo-nuevo').click(), () => hace(page, 'elegir-agente').first().click(), () => page.keyboard.press('Control+n'),
    ]) {
      await enter(page)
      await go()
      await expect(page_(page)).toHaveCount(0)
      await expect(page.locator('[data-hace="escribir-al-agente"]')).toBeVisible()
    }
    await expect(page.locator('[data-hace="escribir-nota"]')).toBeFocused()
    await page.keyboard.press('Escape')
    await enter(page)
    await hace(page, 'nuevo-agente').click()
    await expect(page.locator('[data-hace="escribir-al-agente"]')).toBeFocused()
  } finally {
    await a.cerrar()
  }
})

test('without its bridge it is off, and says why', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await open(page)
  try {
    await trasPrimeraImagen(page)
    await expect(page.locator('[data-todavia]', { hasText: 'Mecanizado' }).locator('.todavia__globo')).toHaveText('Ahora no se puede: la aplicación no da «Mecanizado».')
    await expect(hace(page, 'machining')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('if the program cannot be used it says why; once it can, it is asked again', async ({ page, vigilancia }) => {
  void vigilancia
  await putMachiningBridge(page, { can: { machining: null, why: 'este TALOS aún no sabe mecanizar.' } })
  const a = await open(page)
  try {
    await enter(page)
    await expect(page.locator('[data-machining-cannot]')).toContainText('Ahora no se puede calcular nada: este TALOS aún no sabe mecanizar.')
    await onMachining(page, (s) => { delete s.options.can })
    await hace(page, 'machining-ask-again').click()
    await expect(page.locator('[data-machining-cannot]')).toHaveCount(0)
    await page.locator('[data-value="library"]').click()
    await expect(hace(page, 'machining-library-part')).toHaveCount(9)
  } finally {
    await a.cerrar()
  }
})

/** The contrast of a text with what is really painted under it (the frame may be a gradient): the darkest and lightest points of a picture of it. */
async function contrast(page: Page, what: ReturnType<Page['locator']>): Promise<number> {
  const png = (await what.screenshot()).toString('base64')
  return page.evaluate(async (b64) => {
    const bitmap = await createImageBitmap(new Blob([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], { type: 'image/png' }))
    const g = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d')!
    g.drawImage(bitmap, 0, 0)
    const { data } = g.getImageData(0, 0, bitmap.width, bitmap.height)
    const channel = (v: number) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)
    const lights: number[] = []
    for (let i = 0; i < data.length; i += 4) lights.push(0.2126 * channel(data[i]!) + 0.7152 * channel(data[i + 1]!) + 0.0722 * channel(data[i + 2]!))
    return (Math.max(...lights) + 0.05) / (Math.min(...lights) + 0.05)
  }, png)
}

test.describe('the row on the left', () => {
  test.use({ viewport: { width: 1440, height: 900 } })
  for (const style of ['hoy', 'marco', 'piezas', 'mesa']) for (const theme of ['claro', 'oscuro']) {
    test(`it can be read while it is chosen: ${style}, ${theme}`, async ({ page, vigilancia }) => {
      void vigilancia
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await putMachiningBridge(page)
      const a = await open(page)
      try {
        await enter(page)
        await page.mouse.move(700, 500)
        await dormir(250)
        expect(await contrast(page, hace(page, 'machining').locator('.fila__texto'))).toBeGreaterThan(4.5)
      } finally {
        await a.cerrar()
      }
    })
  }
})

for (const [style, theme, width, lang] of [['hoy', 'claro', 1100, 'en'], ['marco', 'oscuro', 1440, 'es'], ['piezas', 'claro', 1100, 'es'], ['mesa', 'oscuro', 1100, 'en'], ['hoy', 'oscuro', 2400, 'es']] as const) {
  test.describe(`${style} ${theme} ${width} ${lang}`, () => {
    test.use({ viewport: { width, height: 800 }, locale: lang === 'es' ? 'es-ES' : 'en-US' })
    test('at each step nothing sticks out or is cut, every control does something or says why not, and nothing is green', async ({ page, vigilancia }) => {
      void vigilancia
      await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: style, acento: 'indigo', letra: 'normal' }, aviso: null } })
      await putMachiningBridge(page)
      const a = await open(page)
      const look = async (where: string) => {
        await fits(page, where)
        const dead = (await enumerar(page)).filter((v) => !v.hace && !v.todavia && !v.fila).map((v) => v.clave)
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
        await look('empty')
        await hace(page, 'machining-assembly-part').first().click()
        await expect(page.locator('[data-machining-ask]')).toBeVisible()
        await look('part of the robot')
        await page.locator('[data-value="library"]').click()
        await page.locator('[data-part="servo_bracket"]').click()
        await expect(page.locator('[data-part-size]')).toBeVisible()
        await look('library')
        await hace(page, 'machining-next').click()
        await page.locator('[data-value="own"]').click()
        await look('stock')
        await hace(page, 'machining-next').click()
        await hace(page, 'machining-machine').first().check()
        await look('machine')
        await hace(page, 'machining-next').click()
        await hace(page, 'machining-tool-edit').first().click()
        await look('tools')
        await hace(page, 'machining-next').click()
        await look('generate')
      } finally {
        await a.cerrar()
      }
    })
  })
}
