// The plan on screen (src/machining/PlanView.tsx): its operations, the viewer, the values changed by hand, «Simulate» and «Export».
import type { Page } from '@playwright/test'
import { realSpacer } from '../machining-plan.mjs'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { comoElBoceto } from './como-el-boceto.ts'
import { abrirContraMalo, borrarCarpeta, dormir, respuestasBase } from './malo.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { onMachining, putMachiningBridge } from './puente-machining.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const hace = (page: Page, x: string) => page.locator(`[data-hace="${x}"]`)
const viewer = (page: Page) => page.evaluate(() => (window as any).__planViewer.state())
const op = (page: Page, id: string) => page.locator(`[data-op="${id}"]`)
/** «Generate» takes no notice of a click less than 400 ms after something ended, where «Stop» was: a person is slower than that. */
const generate = async (page: Page, where = '') => {
  await dormir(500)
  await page.locator(`${where} [data-hace="machining-generate"]`).click()
}

/** Opens the app, goes through the wizard and generates the plan. `twist` changes each plan before it reaches the page. */
async function withPlan(page: Page, how: 'clean' | 'blocked' | 'big', body: () => Promise<void>, twist: (plan: any) => void = () => {}): Promise<void> {
  const b = await respuestasBase()
  const server = await putMachiningBridge(page, {}, how)
  const keep = server.plans.set.bind(server.plans)
  server.plans.set = (id, made) => {
    twist(made.plan)
    made.files.set('plan.json', Buffer.from(JSON.stringify(made.plan)))
    return keep(id, made)
  }
  const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
  try {
    await trasPrimeraImagen(page)
    await hace(page, 'machining').click()
    await page.locator('[data-value="library"]').click()
    await page.locator('[data-part="servo_bracket"]').click()
    await expect(page.locator('[data-part-shown]')).toBeVisible()
    for (const step of ['stock', 'machine']) {
      await hace(page, 'machining-next').click()
      await expect(page.locator(`[data-machining="${step}"]`)).toBeVisible()
    }
    await hace(page, 'machining-machine').first().check()
    await hace(page, 'machining-next').click()
    await hace(page, 'machining-next').click()
    await generate(page)
    await expect(page.locator('[data-plan]')).toBeVisible()
    if (await page.locator('[data-op]').count() > 0) await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible({ timeout: 60_000 })
    await body()
  } finally {
    await a.cerrar()
    borrarCarpeta(b.carpeta)
  }
}

test('the operations in order, with the tool changes between them; the arrows and the viewer go together', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await expect(page.locator('[data-op]')).toHaveCount(8)
    // Steps 1 and 2 share the tool: there is no change between them.
    expect(await page.locator('[data-plan-ops] [data-op], [data-plan-ops] [data-plan-change]').evaluateAll((all) => all.slice(0, 5).map((x) => (x as HTMLElement).dataset.op ?? 'change'))).toEqual(['change', 's1-face-1', 's1-rough-1', 'change', 's1-contour_finish-1'])
    await op(page, 's1-face-1').click()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await expect(op(page, 's1-contour_finish-1')).toBeFocused()
    await expect(page.locator('[data-plan-detail="s1-contour_finish-1"]')).toBeVisible()
    expect((await viewer(page)).chosen).toBe('s1-contour_finish-1')
    // The eight points, always all of them.
    await expect(page.locator('[data-plan-point]')).toHaveCount(8)
    // The last one is of the other setup: other block, other paths.
    await page.keyboard.press('End')
    await expect(page.locator('[data-plan-setup="s2"]')).toBeVisible()
    await expect.poll(async () => (await viewer(page)).paths).toEqual(['s2-face-1'])
    // A step by hand has no path to run.
    await page.keyboard.press('ArrowUp')
    await expect(page.locator('[data-plan-transport="none"]')).toBeVisible()
    // Nor is it «dry», when its steps ask for a drop of oil, nor held in a collet.
    await expect(page.locator('[data-plan-point="4"]')).toContainText('A mano')
    await expect(page.locator('[data-plan-point="4"]')).not.toContainText('En seco')
    await expect(page.locator('[data-plan-point="2"]')).toContainText('Macho')
    await expect(page.locator('[data-plan-point="2"]')).not.toContainText('pinza')
  })
})

test('a step says the same time in the list, in its detail and in the player: the tool change is told apart, where it is made', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    const said: string[] = []
    for (const id of ['s1-face-1', 's1-rough-1', 's1-contour_finish-1']) {
      await op(page, id).click()
      await expect(page.locator(`[data-plan-detail="${id}"]`)).toBeVisible()
      await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible()
      const time = await op(page, id).locator('.fila__meta').innerText()
      said.push(time)
      await expect(page.locator('[data-plan-op-time]')).toHaveText(new RegExp(`^${time} \\(corte [^,]+, rápidos [^,]+\\)$`))
      await expect(page.locator('[data-plan-time]')).toHaveText(`0 s de ${time}`)
    }
    expect(said.every((x) => /\d/.test(x))).toBe(true)
    await expect(page.locator('[data-plan-change="flat-3-2f"]').first()).toHaveText('Cambio a T2, a mano, unos 2 min')
  })
})

test('«Simulate» is ticked once it has been opened with this plan, not for having gone past it', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    const at = page.locator('[data-step="simulate"]')
    await step(page, 'export').click()
    await expect(page.locator('[data-step="generate"]')).toHaveAttribute('data-done', 'true')
    await expect(at).not.toHaveAttribute('data-done')
    await step(page, 'simulate').click()
    await step(page, 'export').click()
    await expect(at).toHaveAttribute('data-done', 'true')
    // Another plan, that nobody has looked at yet.
    await step(page, 'generate').click()
    await op(page, 's1-rough-1').click()
    await page.locator('[data-campo="rpm"]').fill('14000')
    await page.locator('[data-campo="rpm"]').press('Enter')
    await expect(at).not.toHaveAttribute('data-done')
    await generate(page, '[data-machining-bar="pending"]')
    await expect(page.locator('[data-plan-changes]')).toHaveCount(0)
    await expect(page.locator('[data-step="generate"]')).toHaveAttribute('data-done', 'true')
    await expect(at).not.toHaveAttribute('data-done')
  })
})

test('the tool goes along its path: dragging, with the arrows and by itself', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await op(page, 's1-rough-1').click()
    await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible()
    // Not started: the whole path is seen as one.
    const whole = await viewer(page)
    expect(whole.rest).toBe(0)
    const bar = hace(page, 'plan-recorrido')
    await bar.focus()
    await page.keyboard.press('ArrowRight')
    const start = await viewer(page)
    for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowRight')
    const later = await viewer(page)
    expect(later.tool).not.toEqual(start.tool)
    expect(later.done).toBeGreaterThan(start.done)
    for (const x of [start, later]) expect(x.done + x.rest).toBe(whole.done)
    const before = Number(await bar.inputValue())
    await page.locator('[data-hace="plan-velocidad"]').last().click()
    await hace(page, 'plan-reproducir').click()
    await expect.poll(async () => Number(await bar.inputValue())).toBeGreaterThan(before)
    await hace(page, 'plan-reproducir').click()
  })
})

test('a value by hand: warned outside what is published, more if dangerous, refused if impossible; and the way back', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await op(page, 's1-rough-1').click()
    const fz = page.locator('[data-campo="fz_mm"]')
    const says = page.locator('[data-plan-value="fz_mm"] + tr [data-plan-says]')
    const was = await fz.inputValue()
    await fz.fill('0,1')
    await expect(says).toHaveAttribute('data-plan-says', 'outside')
    await fz.fill('0,15')
    await expect(says).toHaveAttribute('data-plan-says', 'danger')
    await fz.fill('9')
    await expect(says).toHaveAttribute('data-plan-says', 'impossible')
    await expect(fz).toHaveAttribute('aria-invalid', 'true')
    // Impossible: it is not taken, and what there was stays.
    await fz.press('Enter')
    await expect(fz).toHaveValue(was)
    await expect(page.locator('[data-plan-changes]')).toHaveCount(0)
    // Escape undoes what is being typed, and «Machining» stays open.
    await fz.fill('0,1')
    await fz.press('Escape')
    await expect(fz).toHaveValue(was)
    await expect(page.locator('[data-plan]')).toBeVisible()

    await fz.fill('0,1')
    await fz.press('Enter')
    await expect(page.locator('[data-plan-changes="1"]')).toBeVisible()
    await expect(op(page, 's1-rough-1').locator('[data-plan-touched]')).toBeVisible()
    await generate(page, '[data-machining-bar="pending"]')
    await expect(page.locator('[data-plan-changes]')).toHaveCount(0)
    expect(await onMachining(page, (s) => s.asked.at(-1).overrides)).toEqual({ 's1-rough-1': { fz_mm: 0.1 } })
    // It is in the new plan, marked as put by hand, and it can go back.
    await op(page, 's1-rough-1').click()
    await expect(page.locator('[data-plan-state="mine"]')).toBeVisible()
    await expect(page.locator('[data-plan-calculated]')).toHaveText('Calculado: 0,05 mm.')
    await hace(page, 'plan-volver-al-calculado').click()
    await expect(page.locator('[data-plan-state="back"]')).toBeVisible()
    await expect(fz).toHaveValue(was)
    await generate(page, '[data-machining-bar="pending"]')
    await expect(page.locator('[data-plan-changes]')).toHaveCount(0)
    expect(await onMachining(page, (s) => s.asked.at(-1).overrides)).toEqual({})
  })
})

for (const { locale, notZero, nowhere, zeroBefore, formula, measured, far, stays, again, oldFiles, past, less, below } of [
  { locale: 'es-ES', notZero: 'No escribas 0', nowhere: 'No queda dónde tocar arriba con T2', zeroBefore: 'ahora no se repite', formula: 'Z = lo que mide el bloque − 13 mm', measured: '13,2', far: 'Se aparta más de 0,3 mm de los 13 mm', stays: 'Sigue T2 · cero de X, Y y Z', again: 'se ponen otra vez X, Y y Z', oldFiles: 'son de antes de tus cambios', past: 'Corta 0,005 mm por encima de la medida, al centro de la tolerancia.', less: '-0,01', below: 'queda por debajo de lo publicado (150 a 400 m/min): tu husillo no pasa de 24' },
  { locale: 'en-US', notZero: "Don't write 0", nowhere: 'There is nowhere left to touch the top with T2', zeroBefore: 'not done again now', formula: 'Z = what the block measures − 13 mm', measured: '13.2', far: 'It is more than 0.3 mm off the 13 mm', stays: 'T2 stays · zero of X, Y and Z', again: 'X, Y and Z are set again', oldFiles: 'are from before your changes', past: 'Cuts 0.005 mm past the size, to the middle of the tolerance.', less: '-0.01', below: 'is below what is published (150 to 400 m/min): your spindle does not go over 24' },
]) {
  test.describe(locale, () => {
    test.use({ locale })
    test('after a tool change: where to touch, and the Z to write there, in the step, in the viewer and between the files', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        // On the raw block it is 0, and nothing warns of it.
        const mine = page.locator('[data-plan-detail] [data-plan-touch]')
        await expect(mine).toHaveAttribute('data-plan-touch', '0.000')
        await expect(mine).not.toContainText(notZero)
        // Once faced, it is not: with 0 the next file would cut 1 mm too deep.
        await op(page, 's1-contour_finish-1').click()
        await expect(mine).toHaveAttribute('data-plan-touch', '-1.000')
        await expect(mine).toContainText('X12.000 Y33.000')
        await expect(mine).toContainText(notZero)
        expect((await viewer(page)).touch).toEqual([12, 33, -1])
        await expect(page.locator('.plan-axis--touch')).toHaveText('Z -1.000')
        await expect(page.locator('[data-plan-point="6"]')).toContainText(zeroBefore)
        // What is copied is what the machine takes, in either language: a plain minus sign and a point.
        await mine.locator('[data-hace="plan-copiar-z"]').click()
        const field = page.locator('[data-campo="fz_mm"]')
        await field.fill('')
        await field.press('Control+v')
        await expect(field).toHaveValue('-1.000')
        await field.press('Escape')
        // The same tool goes on: there is nothing to touch off.
        await op(page, 's1-rough-1').click()
        await expect(mine).toHaveCount(0)
        expect((await viewer(page)).touch).toBeNull()

        await page.locator('[data-step="simulate"] button').click()
        await page.locator('[data-step="export"] button').click()
        expect(await page.locator('[data-plan-before] [data-plan-touch]').evaluateAll((all) => all.map((x) => (x as HTMLElement).dataset.planTouch))).toEqual(['0.000', '-1.000', '-1.000', '-1.000', '-1.000', 'measure'])
        // Each with the Z to run it first in the air: 19 mm higher, from where that file is touched off and not from the raw face.
        expect(await page.locator('[data-plan-before] [data-plan-dry]').evaluateAll((all) => all.map((x) => (x as HTMLElement).dataset.planDry))).toEqual(['-19.000', '-20.000', '-20.000', '-20.000', '-20.000'])
        const last = page.locator('[data-plan-before]').last()
        await last.locator('[data-campo="measured"]').fill(measured)
        await expect(last.locator('[data-plan-dry]')).toHaveAttribute('data-plan-dry', '-5.800')
      })
    })
    test('nowhere left to touch: it is said, and no number is given', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'big', async () => {
        await op(page, 's1-contour_finish-1').click()
        const mine = page.locator('[data-plan-detail] [data-plan-touch]')
        await expect(mine).toHaveAttribute('data-plan-touch', 'nowhere')
        await expect(mine).toContainText(nowhere)
        await expect(page.locator('[data-plan-detail] [data-hace="plan-copiar-z"]')).toHaveCount(0)
        expect((await viewer(page)).touch).toBeNull()
        await page.locator('[data-step="export"] button').click()
        await expect(page.locator('[data-plan-before] [data-plan-touch="nowhere"]')).toContainText(nowhere)
        await expect(page.locator('[data-plan-before] [data-plan-dry="any"]')).toContainText('19')
      })
    })
    test('turned over, the face on top is raw: without what the block measures there is no Z to copy', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        await op(page, 's2-face-1').click()
        for (const where of ['[data-plan-detail]', '[data-plan-before][data-plan-zero="xyz"]:has([data-plan-formula])']) {
          const mine = page.locator(`${where} [data-plan-touch]`)
          await expect(mine).toHaveAttribute('data-plan-touch', 'measure')
          await expect(mine.locator('[data-plan-formula]')).toHaveText(formula)
          const copy = mine.locator('[data-hace="plan-copiar-z"]')
          await expect(copy).toHaveCount(0)
          const box = mine.locator('[data-campo="measured"]')
          await box.fill(measured)
          await expect(mine).toHaveAttribute('data-plan-touch', '0.200')
          await expect(copy).toBeVisible()
          // 1.32 for 13.2: that Z would send the tool through the block.
          await box.fill(measured.replace(/[.,]/, '').replace('1', '1.'))
          await expect(mine).toContainText(far)
          await expect(copy).toHaveCount(0)
          await box.press('Escape')
          await expect(box).toHaveValue('')
          if (where !== '[data-plan-detail]') break
          await expect(page.locator('.plan-axis--touch')).toHaveText(formula)
          await page.locator('[data-step="export"] button').click()
        }
      })
    })
    test('a new setup with the tool that was in: its X, Y and Z are asked for in the list, in the step and between the files', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        await expect(page.locator('[data-plan-begins="s2"]')).toContainText(stays)
        await op(page, 's2-face-1').click()
        await expect(page.locator('[data-plan-point="5"]')).toContainText(again)
        await expect(page.locator('[data-plan-detail] [data-plan-touch]')).toHaveAttribute('data-plan-touch', 'nowhere')
        await page.locator('[data-step="export"] button').click()
        const last = page.locator('[data-plan-before]').last()
        await expect(last).toHaveAttribute('data-plan-zero', 'xyz')
        await expect(last.locator('[data-plan-touch]')).toHaveAttribute('data-plan-touch', 'nowhere')
      }, (plan) => {
        // The tool of the last file is that of the one before, and there is no place to touch.
        Object.assign(plan.operations.at(-1), { tool: 'flat-3-2f', change: 'none', change_steps: [], touch: null })
        for (const f of plan.gcode.files) if (f.setup === 's2') f.tool = 'flat-3-2f'
      })
    })
    test('what TALOS leaves outside what is published says why, quietly; what the person puts, warned; and what is cut past the size', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        await op(page, 's1-contour_finish-1').click()
        const says = page.locator('[data-plan-value="rpm"] + tr [data-plan-says]')
        await expect(says).toHaveAttribute('data-tone', 'quiet')
        await expect(says).toContainText(below)
        await expect(page.locator('[data-plan-past]')).toHaveText(past)
        const left = page.locator('[data-campo="leave_side_mm"]')
        await left.fill(less)
        await left.press('Enter')
        await expect(page.locator('[data-plan-changes="1"]')).toBeVisible()
        const rpm = page.locator('[data-campo="rpm"]')
        await rpm.fill('14000')
        await expect(says).toHaveAttribute('data-tone', 'warn')
        await rpm.press('Enter')
        // The files are still those of before: it is said beside the button that shows them.
        await page.locator('[data-step="simulate"] button').click()
        await page.locator('[data-step="export"] button').click()
        await expect(page.locator('[data-plan-files-before]')).toContainText(oldFiles)
      }, (plan) => {
        const o = plan.operations.find((x: any) => x.id === 's1-contour_finish-1')
        Object.assign(o, { rpm: 15000, vc_m_min: 141.4, leave_side_mm: -0.005 })
        o.editable.rpm.calculated = 15000
        o.editable.leave_side_mm = { min: -0.1, max: 1, danger_above: null, danger_below: null, step: 0.005, calculated: -0.005 }
      })
    })
  })
}

test('a fault of the simulation: it goes to its operation, puts the tool there and leaves no files', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'blocked', async () => {
    await page.locator('[data-step="simulate"] button').click()
    await expect(page.locator('[data-plan-simulation="faults"]')).toBeVisible()
    // With points, as the machine shows them.
    await expect(page.locator('[data-plan-check="gouge"]')).toContainText('· X22.5 Y33.0 Z-7.0')
    await page.locator('[data-plan-check="gouge"]').click()
    await expect(op(page, 's1-contour_finish-1')).toHaveAttribute('aria-current', 'true')
    await expect.poll(async () => (await viewer(page)).marked).toEqual([22.5, 33, -7])
    await expect.poll(async () => { const [x, y] = (await viewer(page)).tool; return Math.hypot(x - 22.5, y - 33) }).toBeLessThan(0.5)
    // The other one is of another operation.
    await page.locator('[data-plan-check="fixture_hit"]').click()
    await expect(op(page, 's1-rough-1')).toHaveAttribute('aria-current', 'true')
    await expect.poll(async () => (await viewer(page)).marked).toEqual([40, -0.3, -7])

    await page.locator('[data-step="export"] button').click()
    await expect(page.locator('[data-plan-no-files="simulation"]')).toBeVisible()
    await expect(hace(page, 'plan-ensenar-ficheros')).toBeDisabled()
    await expect(page.locator('[data-plan-safe]').first()).toBeDisabled()
  })
})

test('the files, only with the safety list gone through whole; in order, with what is done by hand', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await page.locator('[data-step="simulate"] button').click()
    await expect(page.locator('[data-plan-simulation="clean"]')).toBeVisible()
    await page.locator('[data-step="export"] button').click()
    const show = hace(page, 'plan-ensenar-ficheros')
    const boxes = page.locator('[data-plan-safe]')
    const n = await boxes.count()
    expect(n).toBeGreaterThan(1)
    for (let i = 0; i < n; i++) {
      await expect(show).toBeDisabled()
      await boxes.nth(i).check()
    }
    await expect(page.locator('[data-plan-files-before]')).toHaveCount(0)
    await show.click()
    expect(await onMachining(page, (s) => s.shown.at(-1).confirmed)).toBe(true)
    await boxes.first().uncheck()
    await expect(show).toBeDisabled()
    const rows = await page.locator('[data-plan-files]').first().locator('tbody tr').evaluateAll((all) => all.map((x) => ((d) => d.planByHand ?? (d.planBefore ? `before ${d.planZero}` : 'file'))((x as HTMLElement).dataset)))
    expect(rows).toEqual(['before xyz', 'file', 'before z', 'file', 'before z', 'file', 'before z', 'file', 'before z', 'file', 's1-tap-1', 'before xyz', 'file'])
    // Nothing is held yet: there is nothing to release.
    await expect(page.locator('[data-plan-before]').first()).toContainText('Sujeta el bloque como dice el montaje 1.')
    await expect(page.locator('[data-plan-before]').last()).toContainText('Suelta la pieza')
    await hace(page, 'plan-hacer-pdf').click()
    await expect(page.locator('[data-plan-said="pdf"]')).toContainText('sheet.es.pdf')
  })
})

test('300 000 moves: the page answers, still it draws nothing, and on leaving it gives the memory back', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'big', async () => {
    await op(page, 's1-contour_finish-1').click()
    await expect(page.locator('[data-plan-transport="ready"]')).toBeVisible({ timeout: 60_000 })
    const shown = await viewer(page)
    expect(shown.done + shown.rest).toBe(300_000)
    const frames = () => page.evaluate(() => (window as any).__planViewer.frames as number)
    await page.evaluate(() => { (window as any).__planViewer.drawNow() })
    await page.waitForTimeout(500)
    const still = await frames()
    await page.waitForTimeout(1500)
    expect(await frames()).toBe(still)
    // Asking for the moment of the path is a search, not a walk: 200 places well under a drawing.
    const ms = await page.evaluate(() => { const v = (window as any).__planViewer; const t = performance.now(); for (let i = 0; i < 200; i++) v.goTo(i / 100); return performance.now() - t })
    expect(ms).toBeLessThan(500)
    await page.evaluate(() => { (window as any).__gl = (window as any).__planViewer.canvas.getContext('webgl2') })
    await hace(page, 'machining-leave').click()
    await expect(page.locator('[data-plan]')).toHaveCount(0)
    expect(await page.evaluate(() => [(window as any).__planViewer === undefined, (window as any).__gl.isContextLost()])).toEqual([true, true])
  })
})

/** What sticks out of the section to the sides. */
const out = (page: Page) => page.locator('main.machining').evaluate((m) => {
  const c = m.getBoundingClientRect()
  return [...m.querySelectorAll('*')].filter((e) => {
    const r = e.getBoundingClientRect()
    return r.width > 1 && !e.closest('.todavia__globo, svg, .visor-host') && (r.left < c.left - 1 || r.right > c.right + 1)
  }).map((e) => `${e.tagName} ${e.className}`)
})
const step = (page: Page, x: string) => page.locator(`[data-step="${x}"] button`)

test('one file with its changes inside, in a mill without a changer: it is the person who changes the tool, and which ones and in what order', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await expect(page.locator('[data-plan-change="flat-3-2f"]').first()).toHaveText('Cambio a T2, a mano, unos 2 min')
    await step(page, 'export').click()
    const by = page.locator('[data-plan-changes-by]')
    await expect(by).toHaveText('El fichero se para en cada cambio y pide la herramienta: la pones tú y confirmas. No te vayas de la máquina.')
    await expect(page.locator('.plan-export')).not.toContainText('sola')
    await expect(page.locator('[data-plan-before] [data-plan-dry="any"]')).toHaveCount(2)
    const tools = page.locator('[data-plan-file="gcode/01_s1.ngc"] .plan-files__tools li')
    expect((await tools.allInnerTexts()).map((x) => x.slice(0, 2))).toEqual(['T1', 'T2', 'T3', 'T4', 'T2'])
  }, (plan) => {
    const f = plan.gcode.files.find((x: any) => x.kind === 'run')
    plan.gcode.mode = 'm6'
    // The lengths are in the table of the machine: the program gives nowhere to touch off.
    for (const o of plan.operations) o.touch = null
    plan.gcode.files = ['s1', 's2'].map((s, i) => ({ ...f, file: `gcode/0${i + 1}_${s}.ngc`, setup: s, tool: s === 's1' ? null : 'o-flute-6-1f', operations: plan.operations.filter((o: any) => o.setup === s && !o.manual).map((o: any) => o.id) }))
  })
})

const NOT_CUT = 'Nada de lo que escribe TALOS se ha cortado todavía en una máquina real. La simulación no ve las fuerzas: ni la flexión, ni la vibración, ni si la pieza resbala.'
for (const [controller, tabs, more] of [
  ['grbl', null, ''],
  ['grbl', { count: 4, width_mm: 5, height_mm: 1.5 }, ' No está calculado cuánta fuerza aguantan los puentes.'],
  ['linuxcnc', null, ''],
] as const) {
  test(`that nothing has been cut on a real machine is said before the files, and stops nothing: ${controller}${tabs ? ', with tabs' : ''}`, async ({ page, vigilancia }) => {
    void vigilancia
    await withPlan(page, 'clean', async () => {
      await step(page, 'export').click()
      const said = page.locator('[data-plan-not-cut]')
      await expect(said).toHaveText(NOT_CUT + more)
      await expect(said).toBeInViewport({ ratio: 1 })
      expect((await said.boundingBox())!.y).toBeLessThan((await page.locator('[data-plan-safety]').boundingBox())!.y)
      for (const x of await page.locator('[data-plan-safe]').all()) await x.check()
      await expect(hace(page, 'plan-ensenar-ficheros')).toBeEnabled()
    }, (plan) => {
      plan.request.machine.controller = controller
      plan.operations[2].tabs = tabs
    })
  })
}

test('running in the air is told file by file, with the Z of each, and never all of them first', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'simulate').click()
    const dry = page.locator('[data-plan-dry-run="s1"]')
    await expect(dry).toHaveAttribute('data-lift', '19')
    await expect(dry).toContainText('No los corras todos seguidos en el aire')
    await expect(dry.locator('ol > li')).toHaveText([/escribe 19 menos/, /parada de emergencia/, /Toca Z otra vez en el mismo sitio, escribe la del plan y corta/, /Solo entonces, el fichero siguiente/])
    await expect(dry.locator('[data-plan-dry-file]')).toHaveCount(5)
    await expect(dry.locator('[data-plan-dry-file]').first()).toContainText('en el aire Z -19.000 · para cortar Z 0.000')
    await expect(dry.locator('[data-plan-dry-file]').nth(1)).toContainText('en el aire Z -20.000 · para cortar Z -1.000')
    await op(page, 's2-face-1').click()
    await expect(page.locator('[data-plan-dry-run="s2"] [data-plan-dry-file]')).toHaveText(/en el aire, 6 menos de la Z que salga al medir el bloque/)
  })
})

const warns = (code: string, es: string, more: object = {}) => ({ code, level: 'warning', at: null, text: { en: es, es }, ...more })
test('what has to be looked at before cutting is beside the button, each with the way to its place, and it stops nothing', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'export').click()
    const looks = page.locator('[data-plan-looks]')
    await expect(looks.locator('h3')).toHaveText(/^Mira esto antes de cortar/)
    await expect(looks.locator('[data-plan-look-first]')).toHaveCount(8)
    expect(await looks.locator('[data-plan-look-first]').evaluateAll((all) => all.map((x) => (x as HTMLElement).dataset.planLookFirst))).toEqual(['second_opinion', 'thin_grip', 'low_rigidity', 'over_power', 'comes_loose', 'leftover', 'leftover', 'leftover'])
    // Over the safety list, and not again under the files.
    expect((await looks.boundingBox())!.y).toBeLessThan((await page.locator('[data-plan-safety]').boundingBox())!.y)
    await expect(page.locator('.plan-export').getByText('Debajo solo hay una pared fina.')).toHaveCount(1)
    await expect(looks.locator('[data-plan-look-first="over_power"]')).toHaveText(/El husillo se puede parar\. ×2\s*paso 3\s*paso 6/)
    await expect(looks.locator('[data-plan-looks-more]')).toContainText('Y 2 más que vio la simulación.')
    expect(await out(page)).toEqual([])
    for (const x of await page.locator('[data-plan-safe]').all()) await x.check()
    await expect(hace(page, 'plan-ensenar-ficheros')).toBeEnabled()

    await looks.getByRole('button', { name: 'paso 6', exact: true }).click()
    await expect(page.locator('[data-machining="generate"] [data-plan-detail="s1-bore-1"]')).toBeVisible()
    await step(page, 'export').click()
    await looks.locator('[data-plan-look-first="comes_loose"]').click()
    await expect(page.locator('[data-machining="generate"] [data-plan-detail="s2-face-1"]')).toBeVisible()
    await step(page, 'export').click()
    await looks.locator('[data-plan-look-first="leftover"]').first().click()
    await expect(page.locator('[data-machining="simulate"]')).toBeVisible()
    await expect(op(page, 's1-contour_finish-1')).toHaveAttribute('aria-current', 'true')
    await step(page, 'export').click()
    await looks.locator('[data-plan-look-first="second_opinion"]').click()
    await expect(page.locator('[data-plan-second="differs"]')).toBeVisible()
  }, (plan) => {
    Object.assign(plan.second_opinion, { state: 'differs', text: { en: 'It does not match.', es: 'CAMotics no cuadra con TALOS.' }, volume_mm3: 50000, expected_mm3: 46250 })
    plan.notices.push(warns('thin_grip', 'Debajo solo hay una pared fina.'))
    for (const i of [2, 5]) plan.operations[i].notices.push(warns('over_power', 'El husillo se puede parar.'))
    plan.operations.at(-1).notices.push(warns('comes_loose', 'Solo la sujeta el vacío: puede salir despedida.'))
    for (const i of [1, 2, 3, 4]) plan.simulation.checks.push(warns('leftover', `Quedan 0,${i} mm.`, { op: 's1-rough-1', setup: 's1', value_mm: i / 10 }))
  })
})

test('what the spindle gives is that of the speed of the step, never that of its label; if it is not known, it is said once', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    const limited = page.locator('[data-plan-limited]')
    await op(page, 's1-rough-1').click()
    await expect(limited).toHaveText('Por tu máquina: a este giro, tu husillo da 153 W.')
    await op(page, 's1-face-1').click()
    await expect(limited).toHaveText('Por tu máquina: tu husillo no da para más.')
    await expect(page.locator('[data-plan-detail]')).toContainText('El husillo baja a 5968 rpm.')
    await step(page, 'export').click()
    const it = page.locator('[data-plan-look-first="spindle_unknown"]')
    await expect(it).toHaveCount(1)
    await expect(it).toContainText('No se sabe la potencia de tu husillo: nadie ha comprobado que pueda con estos pasos. Escríbela en «Máquina» y genera otra vez. ×8')
    await expect(page.locator('[data-plan-look-first="slow_for_its_feed"]')).toHaveCount(0)
    await it.click()
    await expect(page.locator('[data-machining="machine"]')).toBeVisible()
  }, (plan) => {
    plan.operations.forEach((o: any, i: number) => o.notices.push(warns('spindle_unknown', `Este corte pide ${20 + i} W y no se sabe la potencia de tu husillo.`)))
    const [face, rough] = plan.operations
    for (const o of [face, rough]) o.limited_by = ['power']
    face.notices.push(warns('slow_for_its_feed', 'El husillo baja a 5968 rpm.', { level: 'info' }))
    rough.formulas.push({ name: 'Pmax', formula: 'P₀·n/n₀', with: '360 × 12732 / 30000', value: 152.78, unit: 'W' })
  })
})

test('if the graphics process starts again, the plan comes back the same, without touching anything', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await page.mouse.move(2, 2)
    // The paths of the other steps of the setup come one by one, once that of the first is already on screen.
    await expect.poll(async () => { const v = await viewer(page); return [v.paths.length, v.triangles.part > 0] }, { timeout: 30_000 }).toEqual([6, true])
    // One drawing and one reading of the whole canvas.
    const colors = () => page.evaluate(() => {
      const v = (window as any).__planViewer
      v.drawNow()
      const gl = v.canvas.getContext('webgl2') as WebGL2RenderingContext
      const [w, h] = [gl.drawingBufferWidth, gl.drawingBufferHeight]
      const px = new Uint8Array(w * h * 4)
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px)
      const seen: number[][] = []
      for (let x = 1; x < 48; x++) for (let y = 1; y < 48; y++) {
        const i = (Math.floor((h * y) / 48) * w + Math.floor((w * x) / 48)) * 4
        seen.push([px[i]!, px[i + 1]!, px[i + 2]!])
      }
      return seen
    })
    const before = await colors()
    // Whether it draws by itself is asked before `colors`, which also draws.
    const drew = await page.evaluate(async () => {
      const v = (window as any).__planViewer
      const canvas = v.canvas as HTMLCanvasElement
      const ext = canvas.getContext('webgl2')!.getExtension('WEBGL_lose_context')!
      const event = (name: string) => new Promise((r) => canvas.addEventListener(name, r, { once: true }))
      const gone = event('webglcontextlost')
      ext.loseContext()
      await gone
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
      const frames = v.frames as number
      const back = event('webglcontextrestored')
      ext.restoreContext()
      await back
      for (let i = 0; i < 300 && v.frames === frames; i++) await new Promise((r) => setTimeout(r, 100))
      return v.frames > frames
    })
    expect(drew, 'it draws without anyone touching it').toBe(true)
    const after = await colors()
    const different = before.filter((c, i) => c.some((n, k) => Math.abs(n - after[i]![k]!) > 2)).length
    expect(before.filter((c) => c.join() !== before[0]!.join()).length, 'there is something to compare').toBeGreaterThan(20)
    expect(different, `of ${before.length} points`).toBe(0)
  })
})

for (const theme of ['claro', 'oscuro']) {
  test(`a block beside a thin wall is not painted as one more jaw: ${theme}`, async ({ page, vigilancia }) => {
    void vigilancia
    await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: theme, estilo: 'hoy', acento: 'indigo', letra: 'normal' }, aviso: null } })
    await withPlan(page, 'clean', async () => {
      expect((await viewer(page)).rests).toBe(1)
      if (process.env.TALOS_SCREENSHOTS) await page.locator('.plan-view').screenshot({ path: `${process.env.TALOS_SCREENSHOTS}/taco_${theme}.png` })
      // On the board there are no jaws: what holds it down is painted as always.
      await op(page, 's2-face-1').click()
      await expect.poll(async () => (await viewer(page)).setup).toBe('s2')
      expect((await viewer(page)).rests).toBe(0)
    }, (plan) => {
      plan.setups[0].keepout.push([30, -8, -30, 56, 12, -3])
      Object.assign(plan.setups[1], { holding: 'clamps', keepout: [0, 1, 2, 3].map((i) => [i % 2 ? 76 : 0, i > 1 ? 56 : 0, 0, i % 2 ? 86 : 10, i > 1 ? 66 : 10, 5]) })
    })
  })
}

test('a plan with no steps says so, and is not told as one the simulation finds no faults in', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await expect(page.locator('[data-plan-empty]')).toHaveText('Este plan no tiene ningún paso: no hay nada que cortar.')
    await step(page, 'simulate').click()
    await expect(page.locator('[data-plan-simulation="empty"] h3')).toHaveText('No hay nada que simular')
    await expect(page.locator('main.machining')).not.toContainText('no encuentra fallos')
    await step(page, 'export').click()
    await expect(page.locator('.plan-export')).toContainText('Este plan no tiene ningún fichero que correr.')
    await expect(hace(page, 'plan-ensenar-ficheros')).toBeDisabled()
  }, (plan) => {
    Object.assign(plan, { operations: [], setups: plan.setups.slice(0, 1) })
    plan.gcode.files = []
    Object.assign(plan.simulation, { checks: [], results: [] })
  })
})

test('eighty steps: they are gone through with the keyboard, and the file that has them all tells the first and the last', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await expect(page.locator('[data-op]')).toHaveCount(80)
    await op(page, 'x-1').focus()
    await page.keyboard.press('End')
    await expect(op(page, 'x-80')).toBeFocused()
    await expect(op(page, 'x-80')).toBeInViewport()
    await expect(page.locator('[data-plan-detail="x-80"]')).toBeVisible()
    await step(page, 'export').click()
    await expect(page.locator('[data-plan-file] .plan-files__steps').first()).toHaveText('pasos 1 a 80')
  }, (plan) => {
    const o = plan.operations[2]
    plan.operations = Array.from({ length: 80 }, (_, i) => ({ ...o, id: `x-${i + 1}`, n: i + 1, change: i === 0 ? 'manual' : 'none' }))
    plan.gcode.files = [{ ...plan.gcode.files[0], operations: plan.operations.map((x: any) => x.id) }]
    Object.assign(plan.simulation, { checks: [] })
  })
})

const DANGEROUS = { code: 'dangerous_value', level: 'warning', at: null, text: { en: 'Depth per pass: 20 is over what is published (0.72). The tool may break.', es: 'Profundidad por pasada: 20 pasa de lo publicado (0,72). La herramienta puede romperse.' } }
test('a dangerous value put by hand is told beside the button that gives the files, with the way to its step', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'export').click()
    const it = page.locator('[data-plan-dangers="1"] [data-plan-danger="dangerous_value"]')
    await expect(it).toContainText('20 pasa de lo publicado (0,72)')
    await expect(it).toContainText('Paso 2, Desbastar el contorno y la caja')
    // Over the safety list, not under the files.
    expect((await it.boundingBox())!.y).toBeLessThan((await page.locator('[data-plan-safety]').boundingBox())!.y)
    // The line the program adds for it is one more to tick.
    await expect(page.locator('[data-plan-safe]')).toHaveCount(5)
    await it.click()
    await expect(page.locator('[data-machining="generate"]')).toBeVisible()
    await expect(page.locator('[data-plan-detail="s1-rough-1"]')).toBeVisible()
  }, (plan) => {
    plan.operations[1].notices.push(DANGEROUS)
    plan.safety.push({ id: 'dangerous', text: { en: 'I have looked at step 2.', es: 'He mirado el paso 2, que lleva valores peligrosos puestos por mí.' } })
  })
})

test('an error in what the plan says: no files, said once, and also if the program had let them through', async ({ page, vigilancia }) => {
  void vigilancia
  const grip = { code: 'thin_grip', level: 'error', at: null, text: { en: 'Held by a thin wall.', es: 'Sujeta por una pared fina.' } }
  await withPlan(page, 'clean', async () => {
    await step(page, 'export').click()
    await expect(page.locator('[data-plan-no-files="blocked"]')).toBeVisible()
    await expect(hace(page, 'plan-ensenar-ficheros')).toBeDisabled()
    await expect(page.locator('[data-plan-danger="thin_grip"]')).toHaveText('Sujeta por una pared fina.')
    await expect(page.locator('.plan-export').getByText('Sujeta por una pared fina.')).toHaveCount(1)
  }, (plan) => {
    plan.notices.push(grip)
    plan.gcode.blocked = [grip.text]
  })
})

test('a round part in the vise gives no files: beside why, one press cuts it from a sheet with tabs, also with the keyboard', async ({ page, vigilancia }) => {
  void vigilancia
  const b = await respuestasBase()
  const server = await putMachiningBridge(page)
  const real = realSpacer()
  server.plans.set(real.plan.id, real)
  const a = await abrirContraMalo(page, { r: comoElBoceto(b.r) })
  try {
    await trasPrimeraImagen(page)
    await hace(page, 'machining').click()
    await page.locator(`[data-machining-plans] [data-plan="${real.plan.id}"]`).click()
    await step(page, 'export').click()
    await expect(page.locator('[data-plan-no-files="blocked"]')).toBeVisible()
    const why = page.locator('[data-plan-danger="round_outline"]')
    const way = hace(page, 'plan-cut-from-sheet')
    await expect(way).toHaveCount(1)
    await expect(way).toHaveText('Sacarla de una plancha con puentes')
    await expect(way).toHaveAccessibleDescription(/^En el montaje 2 las mordazas casi no tocan caras planas/)
    // Right under what it puts right, and over the safety list.
    const [over, it, under] = await Promise.all([why, way, page.locator('[data-plan-safety]')].map(async (x) => (await x.boundingBox())!))
    expect(it!.y).toBeGreaterThanOrEqual(over!.y + over!.height)
    expect(it!.y - over!.y - over!.height).toBeLessThan(12)
    expect(it!.y + it!.height).toBeLessThan(under!.y)
    // Until it is pressed, nothing is asked for.
    expect((await onMachining(page, (s) => s.asked)).filter((x) => x.do === 'plan')).toEqual([])
    await dormir(500)
    await way.focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('[data-plan-file]')).not.toHaveCount(0)
    await expect(page.locator('[data-plan-no-files]')).toHaveCount(0)
    await expect(way).toHaveCount(0)
    await expect(page.locator('[data-machining="export"] .machining__body'), 'the keyboard stays in the step').toBeFocused()
    const asked = (await onMachining(page, (s) => s.asked)).filter((x) => x.do === 'plan')
    expect(asked.map((x) => [x.holding, x.material, x.machine.name, x.part.id])).toEqual([['tabs', 'pom', '3018', 'spacer.step']])
    await step(page, 'tools').click()
    await expect(page.getByRole('radio', { name: /Puentes/ })).toBeChecked()
  } finally {
    await a.cerrar()
    borrarCarpeta(b.carpeta)
  }
})

for (const lang of ['es', 'en'] as const) {
  test.describe(`what the part comes from, ${lang}`, () => {
    test.use({ locale: lang === 'es' ? 'es-ES' : 'en-US' })
    const says = {
      es: { sheet: 'Sale de una plancha de 86,5 × 66 × 14 mm, sujeta con puentes.', hold: 'Sujeta la plancha como dice el montaje 1.', block: 'Sujeta el bloque como dice el montaje 1.', others: [/^Bridas/, /^Mordaza/], tabs: /^Puentes/ },
      en: { sheet: 'It comes from a sheet of 86.5 × 66 × 14 mm, held with tabs.', hold: 'Hold the sheet as setup 1 says.', block: 'Hold the block as setup 1 says.', others: [/^Clamps/, /^Vise/], tabs: /^Tabs/ },
    }[lang]
    test('held with tabs, «Export» says that it is a sheet and its size, before anything of the files; held otherwise, a block', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        const line = page.locator('[data-plan-sheet]')
        const first = page.locator('[data-plan-before]').first()
        const heldBy = async (name: RegExp) => {
          await step(page, 'tools').click()
          await page.getByRole('radio', { name }).check()
          await step(page, 'generate').click()
          await expect(page.locator('[data-machining-bar="outdated"]')).toBeVisible()
          await generate(page)
          await expect(page.locator('[data-machining-bar="outdated"]')).toHaveCount(0)
          await step(page, 'export').click()
          await expect(first).toBeVisible()
        }
        await step(page, 'export').click()
        await expect(first).toContainText(says.block)
        await expect(line).toHaveCount(0)
        await heldBy(says.tabs)
        await expect(line).toHaveText(says.sheet)
        await expect(first).toContainText(says.hold)
        await expect(first).not.toContainText(says.block)
        const [title, it, order] = await Promise.all([page.locator('.plan-export__what h3').first(), line, page.locator('[data-plan-changes-by]')].map(async (x) => (await x.boundingBox())!))
        expect(it!.y).toBeGreaterThanOrEqual(title!.y + title!.height)
        expect(it!.y + it!.height).toBeLessThanOrEqual(order!.y)
        for (const other of says.others) {
          await heldBy(other)
          await expect(line).toHaveCount(0)
          await expect(first).toContainText(says.block)
        }
      }, (plan) => { plan.setups[0].stock_mm = [86.5, 66, 14] })
    })
  })
}

test('a sheet that gives no files is not said to be where the part comes from', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'export').click()
    await expect(page.locator('[data-plan-no-files="blocked"]')).toBeVisible()
    await expect(page.locator('.plan-export__what')).toContainText('Ninguno.')
    await expect(page.locator('[data-plan-sheet]')).toHaveCount(0)
  }, (plan) => {
    plan.request.holding = 'tabs'
    plan.gcode = { ...plan.gcode, blocked: [{ en: 'It does not fit.', es: 'No cabe.' }], files: [] }
  })
})

test('cutting it from a sheet drops the values changed by hand, and says so first; with another holding put, it is not offered', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'export').click()
    const way = hace(page, 'plan-cut-from-sheet')
    await expect(way).toBeVisible()
    await expect(page.locator('[data-plan-drops]')).toHaveCount(0)
    await step(page, 'generate').click()
    await op(page, 's1-rough-1').click()
    await page.locator('[data-campo="rpm"]').fill('14000')
    await page.locator('[data-campo="rpm"]').press('Enter')
    await step(page, 'export').click()
    await expect(page.locator('[data-plan-drops]')).toHaveText('Al generar otra vez, los valores cambiados a mano se pierden.')
    await expect(way).toHaveAccessibleDescription(/casi no tocan caras planas.* los valores cambiados a mano se pierden\.$/)
    await step(page, 'tools').click()
    await page.getByRole('radio', { name: /Bridas/ }).check()
    await step(page, 'export').click()
    await expect(page.locator('[data-machining-bar="outdated"]')).toBeVisible()
    await expect(way).toHaveCount(0)
  }, (plan) => {
    const { plan: real } = realSpacer()
    plan.notices.push(...real.notices)
    plan.gcode.blocked = real.gcode.blocked
  })
})

for (const width of [1440, 1100]) {
  test.describe(`the last thing before each file, ${width}`, () => {
    test.use({ viewport: { width, height: 900 } })
    test('its number is level with the first line of the box of the Z', async ({ page, vigilancia }) => {
      void vigilancia
      await withPlan(page, 'clean', async () => {
        await step(page, 'export').click()
        await expect(page.locator('.plan-files__touch')).not.toHaveCount(0)
        const levels = await page.locator('.plan-files__touch').evaluateAll((all) => all.map((li) => {
          const box = li.querySelector('.plan-touch')!
          // Where the number is written: an empty mark in its place takes its base line.
          const mark = document.createElement('span')
          mark.style.cssText = 'display:inline-block;width:0;height:0'
          const line = box.querySelector('.plan-text')!
          line.prepend(mark)
          const text = mark.getBoundingClientRect().bottom
          mark.remove()
          const number = document.createElement('span')
          number.textContent = '5. '
          number.style.cssText = 'flex:none'
          const base = document.createElement('span')
          base.style.cssText = 'display:inline-block;width:0;height:0'
          number.append(base)
          li.prepend(number)
          const own = base.getBoundingClientRect().bottom
          number.remove()
          return Math.abs(own - text)
        }))
        expect(Math.max(...levels), levels.join(' ')).toBeLessThan(1)
      })
    })
  })
}

test('a number is the same in every box: «8.000» rpm is eight thousand; what is not clear is not guessed; the limits told are taken', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await op(page, 's1-rough-1').click()
    const field = (name: string) => page.locator(`[data-campo="${name}"]`)
    const says = (name: string) => page.locator(`[data-plan-value="${name}"] + tr [data-plan-says]`)
    for (const s of ['8.000', '8,000', '8 000']) {
      await field('rpm').fill(s)
      await field('rpm').press('Enter')
      await expect(field('rpm'), s).toHaveValue('8000')
      await field('rpm').fill('18000')
      await field('rpm').press('Enter')
    }
    await field('rpm').fill('80.00')
    await expect(says('rpm')).toHaveText('Aquí va un número entero, sin decimales.')
    await field('rpm').press('Enter')
    await expect(field('rpm')).toHaveValue('18000')
    await field('ap_mm').fill('1.200')
    await field('ap_mm').press('Enter')
    await expect(field('ap_mm')).toHaveValue('1,2')
    await field('ap_mm').fill('3,02')
    await expect(says('ap_mm')).toHaveText('No se puede: tiene que ir de 0,05 a 3,01 mm.')
    await field('ap_mm').fill('3,01')
    await field('ap_mm').press('Enter')
    await expect(field('ap_mm')).toHaveValue('3,01')

    await step(page, 'machine').click()
    const machine = (label: string) => page.locator('main').getByLabel(label, { exact: true })
    await machine('Máximo').fill('12.000')
    await machine('Máximo').press('Enter')
    await expect(machine('Máximo')).toHaveValue('12000')
    await machine('Máximo').fill('80.00')
    await machine('Máximo').press('Enter')
    await expect(page.locator('.machining-field__bad')).toHaveText(/número entero, sin decimales, entre .+ Se queda en 12000\.$/)
    // In a box with decimals it may be a travel of 1.2 mm or of 1200: how it has been read is said.
    await machine('Recorrido en X').fill('1.200')
    await machine('Recorrido en X').press('Enter')
    await expect(machine('Recorrido en X')).toHaveValue('1,2')
    await expect(page.locator('[data-read-as]')).toHaveText('Leído como 1,2. Si querías 1200, escríbelo sin punto ni coma.')
    await machine('Recorrido en X').fill('1200')
    await machine('Recorrido en X').press('Enter')
    await expect(page.locator('[data-read-as]')).toHaveCount(0)
  }, (plan) => {
    const { editable } = plan.operations.find((x: any) => x.id === 's1-rough-1')
    editable.rpm.min = 0
    Object.assign(editable.ap_mm, { min: 0.05, max: 3.0163 })
  })
})

for (const lang of ['es-ES', 'en-US']) {
  test.describe(`long names, ${lang}`, () => {
    test.use({ viewport: { width: 1100, height: 640 }, locale: lang })
    test('a name of eighty letters without a space neither covers the title nor pushes the columns out', async ({ page, vigilancia }) => {
      void vigilancia
      const long = 'soporte_del_servo_de_la_cadera_izquierda_version_definitiva_revisada_por_segunda_vez'
      await withPlan(page, 'clean', async () => {
        for (const x of ['generate', 'simulate', 'export']) {
          await step(page, x).click()
          expect(await out(page), x).toEqual([])
          const [title, name] = [await page.locator('.machining__head .rotulo').evaluate((e) => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().right }), await page.locator('.machining__name').boundingBox()]
          expect(name!.x, x).toBeGreaterThanOrEqual(title)
          expect(name!.width, x).toBeGreaterThan(50)
        }
      }, (plan) => {
        plan.part.name = { en: long, es: long }
        for (const o of plan.operations) o.title = { en: long, es: long }
        for (const f of plan.gcode.files) f.file = f.file.replace('gcode/', `gcode/${long}_`)
        plan.safety[0].text = { en: long, es: long }
      })
    })
  })
}

test('without CAMotics, how to get it is said once, and without words for programmers', async ({ page, vigilancia }) => {
  void vigilancia
  await withPlan(page, 'clean', async () => {
    await step(page, 'simulate').click()
    const second = page.locator('[data-plan-second="not_installed"]')
    await expect(second).toContainText('https://camotics.org')
    expect((await second.innerText()).match(/nst[aá]la/g)).toHaveLength(1)
    await expect(second).not.toContainText('TALOS_')
  }, (plan) => {
    // The words of the program (workers/…/machining/camotics.py).
    plan.second_opinion.text = { en: 'CAMotics is not on this computer. It is optional: install it from https://camotics.org, or say where its «camsim» is in TALOS_CAMSIM.', es: 'CAMotics no está en este equipo. Es opcional: instálalo desde https://camotics.org o di dónde está su «camsim» en TALOS_CAMSIM.' }
  })
})
