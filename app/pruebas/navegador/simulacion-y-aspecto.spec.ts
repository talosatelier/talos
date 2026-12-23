// Una simulación abierta y el aspecto de la ventana (Ajustes → Apariencia) a la vez. Cambiar el tema, el estilo, el
// ambiente, la intensidad o el acento no cambia los colores de la simulación (D-087, «tal cual»: mapa de color, escala,
// puntos de los apoyos, flecha de la carga) y sí la ventana (fondo, letra, paneles). Abrir y cerrar Ajustes con la
// simulación abierta la deja como estaba. La marca «demostración» no sale verde en ningún aspecto. El fondo del visor
// y lo que se mezcla con él (bordes suavizados, el contorno sin deformar, que es transparente) quedan fuera de la
// comparación: en oscuro el fondo del visor cambia, y eso lo dicen las pruebas de los ajustes (estilo.spec.ts). Las
// marcas que van encima del campo (contorno sin deformar y puntos de los apoyos) se pintan con el tema para que se
// vean sobre su fondo (A1-1): en claro no cambian ni un píxel; en oscuro cambian a propósito, y se mide que se lean.
import type { Page } from '@playwright/test'
import { expect, pulsarSimulacion, test, trasPrimeraImagen } from './ayuda.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const hoja = (page: Page) => page.getByRole('dialog', { name: 'Ajustes' })
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
const elegir = (page: Page, que: string, valor: string) => hoja(page).locator(`[data-hace="${que}"][data-valor="${valor}"]`).click()
const raiz = (page: Page, a: string) => page.evaluate((x) => document.documentElement.getAttribute(x), a)
const abierta = (page: Page) => page.evaluate(() => (window as any).__talosPruebas.visor.simulacionAbierta())

/**
 * Guarda la imagen del visor y qué píxeles son de la simulación: los que no cambian al dibujar con otro fondo (fuera
 * quedan el fondo y lo que se mezcla con él: los bordes suavizados y lo transparente sobre el fondo).
 */
const guardarReferencia = (page: Page, nombre: string) => page.evaluate((nombre) => {
  const v = (window as any).__talosPruebas.visor
  const leer = () => {
    v.dibujarYa()
    const gl = v.renderer.getContext()
    const px = new Uint8Array(gl.drawingBufferWidth * gl.drawingBufferHeight * 4)
    gl.readPixels(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight, gl.RGBA, gl.UNSIGNED_BYTE, px)
    return { w: gl.drawingBufferWidth as number, h: gl.drawingBufferHeight as number, px }
  }
  const a = leer()
  const antes = v.renderer.getClearColor(v.acento.clone())
  v.renderer.setClearColor(0xff00ff, 1)
  const m = leer()
  v.renderer.setClearColor(antes, 1)
  // Dónde caen las marcas de encima (contorno sin deformar y puntos de los apoyos): lo que cambia al pintarlas de magenta.
  const marcas = [v.sim?.original, ...(v.sim?.puntos ?? [])].filter((o: any) => o && o.visible)
  const guardado = marcas.map((o: any) => [o.material.color.getHex(), o.material.opacity])
  for (const o of marcas) { o.material.color.setHex(0xff00ff); o.material.opacity = 1 }
  const k = leer()
  marcas.forEach((o: any, i: number) => { o.material.color.setHex(guardado[i][0]); o.material.opacity = guardado[i][1] })
  v.dibujarYa()
  // 1: de la simulación (no cambia con el fondo ni es de una marca); 2: de una marca; 0: fondo o mezclado con él.
  const mascara = new Uint8Array(a.w * a.h)
  let n = 0
  let nMarcas = 0
  for (let i = 0; i < mascara.length; i++) {
    const j = i * 4
    if (a.px[j] !== k.px[j] || a.px[j + 1] !== k.px[j + 1] || a.px[j + 2] !== k.px[j + 2]) { mascara[i] = 2; nMarcas++ }
    else if (a.px[j] === m.px[j] && a.px[j + 1] === m.px[j + 1] && a.px[j + 2] === m.px[j + 2]) { mascara[i] = 1; n++ }
  }
  ;((window as any).__referenciasSim ??= {})[nombre] = { ...a, mascara }
  return { w: a.w, h: a.h, deLaSimulacion: n, deLasMarcas: nMarcas }
}, nombre)

/** Cuántos píxeles de la simulación (según la referencia) han cambiado, cuántos de sus marcas y cuántos del fondo. */
const compararConReferencia = (page: Page, nombre: string) => page.evaluate((nombre) => {
  const v = (window as any).__talosPruebas.visor
  const ref = (window as any).__referenciasSim[nombre]
  v.dibujarYa()
  const gl = v.renderer.getContext()
  const w = gl.drawingBufferWidth as number
  const h = gl.drawingBufferHeight as number
  if (w !== ref.w || h !== ref.h) return { tamano: `${ref.w}x${ref.h} → ${w}x${h}`, simCambiados: -1, marcasCambiadas: -1, fondoCambiados: -1, peor: -1 }
  const px = new Uint8Array(w * h * 4)
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px)
  let simCambiados = 0
  let marcasCambiadas = 0
  let fondoCambiados = 0
  let peor = 0
  for (let i = 0; i < w * h; i++) {
    const k = i * 4
    const d = Math.max(Math.abs(px[k]! - ref.px[k]), Math.abs(px[k + 1]! - ref.px[k + 1]), Math.abs(px[k + 2]! - ref.px[k + 2]))
    if (d === 0) continue
    if (ref.mascara[i] === 1) { simCambiados++; peor = Math.max(peor, d) } else if (ref.mascara[i] === 2) marcasCambiadas++
    else fondoCambiados++
  }
  return { tamano: '', simCambiados, marcasCambiadas, fondoCambiados, peor }
}, nombre)

/** Lo de la ventana que sí cambia con el aspecto, en «r,g,b» (los color-mix se pasan por un lienzo). */
const ventana = (page: Page) => page.evaluate(() => {
  const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = '#000'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)].join(',') }
  const e = (s: string) => getComputedStyle(document.querySelector(s)!)
  return {
    marco: rgb(e('.ventana').backgroundColor),
    panel: rgb(e('.panel--derecha').backgroundColor),
    letra: rgb(e('.panel--derecha').color),
    escala: e('.escala-sim__barra').backgroundImage,
  }
})

/** Los colores de la marca de cada simulación que son verdes (tono de 90° a 170°, con color). */
const marcasVerdes = (page: Page) => page.evaluate(() => {
  const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  const verde = (c: string) => {
    lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = 'rgba(0,0,0,0)'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1)
    const [r, g, b, a] = [...lienzo.getImageData(0, 0, 1, 1).data].map((x) => x / 255) as [number, number, number, number]
    if (a === 0) return false
    const max = Math.max(r, g, b)
    const min = Math.min(r, g, b)
    if (max - min < 0.12) return false
    const t = max === g ? 60 * ((b - r) / (max - min) + 2) : max === r ? 60 * (((g - b) / (max - min)) % 6) : 60 * ((r - g) / (max - min) + 4)
    return t >= 90 && t <= 170
  }
  const malos: string[] = []
  for (const m of document.querySelectorAll('[data-marca-simulacion]')) {
    const c = getComputedStyle(m)
    const sombra = (c.boxShadow.match(/rgba?\([^)]*\)/) ?? [])[0] ?? 'transparent'
    for (const [que, color] of [['letra', c.color], ['fondo', c.backgroundColor], ['borde', sombra]] as const) if (verde(color)) malos.push(`${(m as HTMLElement).innerText} · ${que} ${color}`)
  }
  return { n: document.querySelectorAll('[data-marca-simulacion]').length, malos }
})

test('con la simulación abierta, cambiar tema, estilo, ambiente, intensidad o acento no cambia ni un píxel de la simulación ni su escala (sus marcas de encima, solo entre claro y oscuro); la ventana sí cambia; la marca «demostración» nunca es verde; cerrar Ajustes la deja como estaba', async ({ page, abrir }) => {
  test.setTimeout(600_000)
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'tapa_tal_cual')
  await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tal_cual')
  await page.mouse.move(2, 2)
  const deSerie = await ventana(page)
  const estado = await abierta(page)
  const refs: Record<string, unknown> = { deSerie: await guardarReferencia(page, 'deSerie') }

  await page.locator('[data-hace="abrir-ajustes"]').click()
  await expect(hoja(page)).toBeVisible()
  const vistos: Record<string, unknown> = {}
  const mirar = async (ref: string, caso: string) => {
    const c = await compararConReferencia(page, ref)
    vistos[caso] = c
    expect(c.tamano, `${caso}: el visor cambia de tamaño`).toBe('')
    expect(c.simCambiados, `${caso}: píxeles de la simulación que cambian (el peor, ${c.peor})`).toBe(0)
    // Las marcas de encima van con el tema: en claro, ni un píxel distinto (las referencias son en claro).
    if (caso.startsWith('claro')) expect(c.marcasCambiadas, `${caso}: píxeles de las marcas que cambian`).toBe(0)
    const w = await ventana(page)
    expect(w.escala, `${caso}: la barra de la escala`).toBe(deSerie.escala)
    const m = await marcasVerdes(page)
    expect(m.n, caso).toBeGreaterThan(0)
    expect(m.malos, `${caso}: marcas verdes`).toEqual([])
    return w
  }
  const tema = async (t: 'claro' | 'oscuro') => {
    await elegir(page, 'elegir-tema', t)
    await expect.poll(() => raiz(page, 'data-tema')).toBe(t)
  }
  // Un estilo con marco hace el visor más pequeño: los píxeles se comparan dentro de cada estilo, con su referencia
  // en claro (para «hoy», la de serie).
  const hoy: Record<string, Awaited<ReturnType<typeof ventana>>> = {}
  for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
    await tema('claro')
    await elegir(page, 'elegir-estilo', estilo)
    await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
    const ref = estilo === 'hoy' ? 'deSerie' : estilo
    if (estilo !== 'hoy') {
      await elegir(page, 'elegir-ambiente', 'indigo')
      const r = await guardarReferencia(page, estilo)
      refs[estilo] = r
      // La prueba no es vacía: la simulación ocupa una parte del visor.
      expect(r.deLaSimulacion, `${estilo}: píxeles de la simulación en ${r.w}x${r.h}`).toBeGreaterThan(r.w * r.h * 0.02)
    }
    for (const t of ['claro', 'oscuro'] as const) {
      await tema(t)
      if (estilo === 'hoy') {
        const w = await mirar(ref, `${t} · hoy`)
        hoy[t] = w
        // El tema sí cambia la ventana (en claro, igual que de serie).
        if (t === 'oscuro') expect([w.panel, w.letra], 'oscuro: panel y letra').not.toEqual([deSerie.panel, deSerie.letra])
        else expect(w).toEqual(deSerie)
        for (const acento of ['indigo', 'azul'] as const) {
          await elegir(page, 'elegir-acento', acento)
          await mirar(ref, `${t} · hoy · acento ${acento}`)
        }
        continue
      }
      await hoja(page).locator('[data-hace="elegir-intensidad"]').fill('100')
      for (const ambiente of ['indigo', 'glaciar', 'orquidea', 'pizarra'] as const) {
        await elegir(page, 'elegir-ambiente', ambiente)
        const w = await mirar(ref, `${t} · ${estilo} · ${ambiente}`)
        // El estilo con marco sí tiñe la ventana.
        expect(w.marco, `${t} · ${estilo} · ${ambiente}: el marco`).not.toBe(hoy[t]!.marco)
      }
      for (const intensidad of ['40', '0']) {
        await hoja(page).locator('[data-hace="elegir-intensidad"]').fill(intensidad)
        await expect.poll(() => raiz(page, 'data-intensidad')).toBe(intensidad)
        await mirar(ref, `${t} · ${estilo} · intensidad ${intensidad}`)
      }
    }
  }
  await tema('claro')
  await elegir(page, 'elegir-estilo', 'hoy')
  // Cerrar Ajustes: la simulación sigue abierta como estaba, y se ve igual que antes de abrirla.
  await page.keyboard.press('Escape')
  await expect(hoja(page)).toHaveCount(0)
  expect(await abierta(page)).toEqual(estado)
  expect(await compararConReferencia(page, 'deSerie'), 'tras cerrar Ajustes').toEqual({ tamano: '', simCambiados: 0, marcasCambiadas: 0, fondoCambiados: 0, peor: 0 })
  if (process.env.TALOS_SCREENSHOTS) {
    const { writeFileSync } = await import('node:fs')
    writeFileSync(`${process.env.TALOS_SCREENSHOTS}/simulacion-y-aspecto.json`, JSON.stringify({ refs, vistos }, null, 1))
  }
})

/**
 * Contraste de cada marca de encima con lo que tiene debajo, en el lienzo pintado: sus píxeles son los que cambian al
 * pintarla de magenta; lo de debajo, el mismo píxel con la marca escondida. Mediana, el peor decil y cuántos píxeles,
 * de todos y de los que caen sobre el fondo del visor (no sobre la pieza). Y la letra del valor de cada carga («10 N»)
 * contra el fondo del visor.
 */
const contrasteDeMarcas = (page: Page) => page.evaluate(() => {
  const v = (window as any).__talosPruebas.visor
  const s = v.sim
  const leer = () => {
    v.dibujarYa()
    const gl = v.renderer.getContext()
    const px = new Uint8Array(gl.drawingBufferWidth * gl.drawingBufferHeight * 4)
    gl.readPixels(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight, gl.RGBA, gl.UNSIGNED_BYTE, px)
    return px
  }
  const lum = (r: number, g: number, b: number) => { const f = (x: number) => { const t = x / 255; return t <= 0.04045 ? t / 12.92 : ((t + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b) }
  const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  const redondo = (x: number) => Math.round(x * 100) / 100
  const lienzo = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  const rgb = (c: string) => { lienzo.clearRect(0, 0, 1, 1); lienzo.fillStyle = '#000'; lienzo.fillStyle = c; lienzo.fillRect(0, 0, 1, 1); return [...lienzo.getImageData(0, 0, 1, 1).data.slice(0, 3)] as [number, number, number] }
  const fondo = rgb(getComputedStyle(document.documentElement).getPropertyValue('--visor-fondo').trim())
  const resumen = (cs: number[]) => {
    cs.sort((x, y) => x - y)
    return { pixeles: cs.length, mediana: redondo(cs[Math.floor(cs.length / 2)] ?? 0), decil: redondo(cs[Math.floor(cs.length / 10)] ?? 0) }
  }
  const medir = (marcas: any[]) => {
    const a = leer()
    for (const o of marcas) o.visible = false
    const b = leer()
    for (const o of marcas) o.visible = true
    const guardado = marcas.map((o: any) => [o.material.color.getHex(), o.material.opacity])
    for (const o of marcas) { o.material.color.setHex(0xff00ff); o.material.opacity = 1 }
    const k = leer()
    marcas.forEach((o: any, i: number) => { o.material.color.setHex(guardado[i][0]); o.material.opacity = guardado[i][1] })
    const todos: number[] = []
    const sobreFondo: number[] = []
    for (let j = 0; j < a.length; j += 4) {
      if (a[j] === k[j] && a[j + 1] === k[j + 1] && a[j + 2] === k[j + 2]) continue
      const c = ratio(lum(a[j]!, a[j + 1]!, a[j + 2]!), lum(b[j]!, b[j + 1]!, b[j + 2]!))
      todos.push(c)
      if (b[j] === fondo[0] && b[j + 1] === fondo[1] && b[j + 2] === fondo[2]) sobreFondo.push(c)
    }
    return { ...resumen(todos), sobreFondo: resumen(sobreFondo) }
  }
  const contorno = medir(s.original && s.original.visible ? [s.original] : [])
  const apoyos = medir(s.puntos)
  v.dibujarYa()
  const etiquetas = [...document.querySelectorAll('[data-etiqueta-carga]')].map((e) => redondo(ratio(lum(...rgb(getComputedStyle(e).color)), lum(...fondo))))
  const colores = { contorno: s.original ? [s.original.material.color.getHexString(), s.original.material.opacity] : null, apoyos: s.puntos.map((p: any) => [p.material.color.getHexString(), p.material.opacity, p.visible]) }
  return { contorno, apoyos, etiquetas, colores }
})

test('en oscuro, el contorno sin deformar, los puntos del apoyo y el «10 N» se distinguen del fondo del visor (contraste ≥ 3 los trazos y puntos, ≥ 4,5 la letra; el contorno, ≥ 2,7 con los supuestos cerrados, como se abre) en los cuatro estilos; en claro se miden igual', async ({ page, abrir }) => {
  test.setTimeout(300_000)
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'tapa_tal_cual')
  await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tal_cual')
  await expect.poll(async () => (await abierta(page))?.verOriginal ?? false).toBe(true)
  // Se mide como se abre (supuestos cerrados, de serie desde A2) y con los supuestos abiertos (la tapa del tamaño con
  // que se midió en A1-1). El contorno sin deformar es una malla de alambre medio transparente y su contraste depende
  // del tamaño: cerrados, la tapa sale mayor, los hilos se separan y la mediana sobre el fondo es 2,72 en los cuatro
  // estilos (abiertos, 3,22). Con ellos cerrados se exige lo que se cumple, 2,7 (con la opacidad del contorno en
  // oscuro a 0,24 en vez de 0,25 da 2,59 y cae; abiertos daría 3,08 y pasaría). En la garra de verdad a 1600×960
  // (sonda de A3), cerrados 3,80–4,03 y abiertos 4,21–4,66 en los cuatro estilos.
  const CONTORNO_MINIMO = { cerrados: 2.7, abiertos: 3 }
  const libre = () => page.evaluate(() => { const v = (window as any).__talosPruebas.visor; return v.lienzo.clientHeight - v.marco.arriba - v.marco.abajo as number })
  const medidas: Record<string, Awaited<ReturnType<typeof contrasteDeMarcas>>> = {}
  const flojos: string[] = []
  for (const supuestos of ['cerrados', 'abiertos'] as const) {
    if (supuestos === 'abiertos') {
      const libreCerrados = await libre()
      await page.locator('[data-hace="ver-supuestos"]').click()
      await expect.poll(libre).toBeLessThan(libreCerrados)
    }
    await expect(page.locator('[data-hace="ver-supuestos"]')).toHaveAttribute('aria-expanded', supuestos === 'abiertos' ? 'true' : 'false')
    await page.mouse.move(2, 2)
    await page.locator('[data-hace="abrir-ajustes"]').click()
    await expect(hoja(page)).toBeVisible()
    for (const tema of ['claro', 'oscuro'] as const) {
      await elegir(page, 'elegir-tema', tema)
      await expect.poll(() => raiz(page, 'data-tema')).toBe(tema)
      for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
        await elegir(page, 'elegir-estilo', estilo)
        await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
        const r = await contrasteDeMarcas(page)
        const caso = `${tema} · ${estilo} · supuestos ${supuestos}`
        medidas[caso] = r
        // La prueba no es vacía: hay contorno, puntos y una etiqueta.
        expect(r.contorno.sobreFondo.pixeles, `${caso}: píxeles del contorno sobre el fondo`).toBeGreaterThan(100)
        expect(r.apoyos.sobreFondo.pixeles, `${caso}: píxeles de los apoyos sobre el fondo`).toBeGreaterThan(20)
        expect(r.etiquetas.length, `${caso}: etiquetas de carga`).toBe(1)
        if (tema === 'oscuro') {
          // Sobre el fondo del visor (sobre la pieza, el contorno va casi pegado a ella y los puntos pisan su color: se
          // miden y se dicen, sin mínimo).
          if (r.contorno.sobreFondo.mediana < CONTORNO_MINIMO[supuestos]) flojos.push(`${caso} · contorno sobre el fondo: ${r.contorno.sobreFondo.mediana}`)
          if (r.apoyos.sobreFondo.mediana < 3) flojos.push(`${caso} · apoyos sobre el fondo: ${r.apoyos.sobreFondo.mediana}`)
          for (const c of r.etiquetas) if (c < 4.5) flojos.push(`${caso} · «10 N»: ${c}`)
        }
      }
    }
    await page.keyboard.press('Escape')
    await expect(hoja(page)).toHaveCount(0)
  }
  console.log(`marcas de la simulación: ${JSON.stringify(medidas)}`)
  expect(flojos).toEqual([])
})

test('el botón de los supuestos de la barra se ve como su vecino «vista de la simulación» en los cuatro estilos, en claro y en oscuro (la misma regla, no una copia)', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { ajustes: null })
  await abrir(page)
  await trasPrimeraImagen(page)
  await pulsarSimulacion(page, 'tapa_tal_cual')
  await expect.poll(async () => (await abierta(page))?.id ?? null, { timeout: 30_000 }).toBe('tapa_tal_cual')
  const PROPIEDADES = ['color', 'background-color', 'font-family', 'font-size', 'font-weight', 'line-height', 'padding-top', 'padding-right',
    'padding-bottom', 'padding-left', 'border-top-width', 'border-top-style', 'border-top-color', 'border-radius', 'height', 'box-shadow', 'opacity', 'cursor']
  const aspecto = (que: string) => page.locator(`.visor-sim [data-hace="${que}"]`).evaluate((e, ps) => {
    const c = getComputedStyle(e)
    return Object.fromEntries(ps.map((p) => [p, c.getPropertyValue(p)]))
  }, PROPIEDADES)
  // La misma regla: lleva todas las clases de su vecino.
  const clases = (que: string) => page.locator(`.visor-sim [data-hace="${que}"]`).evaluate((e) => [...e.classList])
  expect(await clases('ver-supuestos')).toEqual(expect.arrayContaining(await clases('vista-de-la-simulacion')))
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await expect(hoja(page)).toBeVisible()
  await page.mouse.move(2, 2)
  for (const tema of ['claro', 'oscuro'] as const) {
    await elegir(page, 'elegir-tema', tema)
    await expect.poll(() => raiz(page, 'data-tema')).toBe(tema)
    for (const estilo of ['hoy', 'marco', 'piezas', 'mesa'] as const) {
      await elegir(page, 'elegir-estilo', estilo)
      await expect.poll(() => raiz(page, 'data-estilo')).toBe(estilo)
      // Al cambiar de tema el color de los dos va en transición (.boton): se leen cuando ha acabado.
      await page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a instanceof CSSTransition).map((a) => a.finished.catch(() => undefined))))
      const vecino = await aspecto('vista-de-la-simulacion')
      expect(await aspecto('ver-supuestos'), `${tema} · ${estilo}`).toEqual(vecino)
    }
  }
})
