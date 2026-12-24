// Los arreglos de la revisión adversarial de U2p (H-1 … H-17), cada uno con su caso: datos raros del servicio,
// la regla de verdad, carreras al cambiar de conjunto, primera carga que falla, reconexión, 404 y el sitio del
// resultado. Contra un servicio «a voluntad» (malo.ts) con las respuestas reales del proyecto sintético.
import type { Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { abrirContraMalo, borrarCarpeta, dormir, enBlanco, respuestasBase, type Escenario, type Respuestas } from './malo.ts'
import { stlBinario } from '../herramientas/stl.mjs'

/* eslint-disable @typescript-eslint/no-explicit-any */
const columna = (page: Page) => page.getByRole('complementary', { name: 'Pruebas y notas' })
declare global {
  interface Window { __talosRomper?: string | null }
}
/** La página dibujó y ya pasó el congelado del primer cuadro (N-10): lo que se mida después no cae dentro. */
const visorListo = (page: Page) => trasPrimeraImagen(page)

let base: Respuestas
let carpeta = ''
test.beforeAll(async () => {
  const b = await respuestasBase()
  base = b.r
  carpeta = b.carpeta
})
test.afterAll(() => borrarCarpeta(carpeta))

function copia(): Respuestas {
  const r = structuredClone({ ...base, mallas: {} }) as Respuestas
  r.mallas = base.mallas
  return r
}
const banco = (r: Respuestas) => r.conjuntos.banco
const pieza = (r: Respuestas, id: string) => banco(r).assembly.parts.find((p: any) => p.id === id)

async function abrirCon(page: Page, cambia: (r: Respuestas) => void = () => {}, o: { gancho?: Escenario['gancho']; pruebas?: boolean } = {}) {
  const r = copia()
  cambia(r)
  const esc: Escenario = { r, gancho: o.gancho }
  const a = await abrirContraMalo(page, esc, { pruebas: o.pruebas })
  return { ...a, esc }
}

// ------------------------------------------------------------------ A. la ventana nunca en blanco (H-1, H-2, H-12, H-14)

const casosRaros: [string, (r: Respuestas) => void, (page: Page) => Promise<void>][] = [
  ['generado null (H-2)', (r) => { for (const x of r.recibos.banco.receipts) x.generated_at = null }, async (page) => {
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    await columna(page).locator('button[data-recibo]').first().click()
    await expect(columna(page).locator('[data-recibo-abierto]')).toContainText('sin fecha')
  }],
  ['does_not_cover null al abrir (H-2)', (r) => { for (const x of r.recibos.banco.receipts) x.does_not_cover = null }, async (page) => {
    await columna(page).locator('button[data-recibo]').first().click()
    await expect(columna(page).locator('[data-no-cubre-falta]')).toContainText('no se sabe')
  }],
  ['orden __proto__ (H-2)', (r) => { r.recibos.banco.receipts[0].command = '__proto__' }, async (page) => {
    await expect(columna(page).locator('button[data-orden="__proto__"]')).toContainText('Proto')
  }],
  ['veredicto __proto__ y constructor (H-2)', (r) => { r.recibos.banco.receipts[0].verdict = '__proto__'; r.recibos.banco.receipts[4].verdict = 'constructor' }, async (page) => {
    await expect(columna(page).locator('[data-veredicto="__proto__"]').first()).toContainText('veredicto desconocido «__proto__»')
    await expect(columna(page).locator('[data-veredicto="constructor"]').first()).toContainText('veredicto desconocido «constructor»')
  }],
  ['veredicto null', (r) => { r.recibos.banco.receipts[0].verdict = null }, async (page) => {
    await expect(columna(page).locator('[data-veredicto=""]').first()).toContainText('sin veredicto')
  }],
  ['papel __proto__ al abrir (H-2)', (r) => { for (const x of r.recibos.banco.receipts) x.inputs[0].role = '__proto__' }, async (page) => {
    await columna(page).locator('button[data-recibo]').first().click()
    await expect(columna(page).locator('[data-recibo-abierto] .tabla').first()).toContainText('__proto__')
  }],
  ['recibo sin umbrales al abrir (H-2)', (r) => { for (const k in r.recibo) delete r.recibo[k].receipt.thresholds }, async (page) => {
    await columna(page).locator('button[data-recibo]').first().click()
    await expect(columna(page).locator('[data-sin-umbrales]')).toBeVisible()
  }],
  ['unión sin une (H-2)', (r) => { delete banco(r).assembly.connections[0].joins }, async (page) => {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('tornillo_1'))).not.toBeNull()
  }],
  ['proyecto sin avisos (H-2)', (r) => { delete r.proyecto.warnings }, async (page) => {
    await visorListo(page)
    await expect(page.locator('[data-avisos]')).toHaveCount(0)
  }],
  ['colocación con eje cero (H-1)', (r) => { pieza(r, 'base').placement = { position_mm: [0, 0, 0], rotation: { axis: [0, 0, 0], degrees: 90 } } }, async (page) => {
    await visorListo(page)
    // Con la lista plegada ya se ve que falta algo; al abrirla, qué y por qué.
    // (el sintético ya trae una: `soporte`, en STEP sin malla)
    await expect(page.locator('[data-sin-dibujar-cuenta]')).toHaveText('2 sin dibujar')
    await page.locator('.lista-cuerpos__cabecera').click()
    await expect(page.locator('[data-sin-malla="base"]')).toContainText('Colocación no válida')
    expect(await page.evaluate(() => (window as any).__talosPruebas.dibujable.sinDibujo.find((s: any) => s.nombre === 'base').motivo)).toMatch(/Colocación no válida: el eje del giro es nulo/)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('tapa'))).not.toBeNull()
  }],
  ['colocación con giro sin grados (H-1)', (r) => { pieza(r, 'base').placement = { position_mm: [0, 0, 0], rotation: { axis: [0, 0, 1] } } }, async (page) => {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.dibujable.sinDibujo.find((s: any) => s.nombre === 'base').motivo)).toMatch(/faltan los «degrees»/)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('motor'))).not.toBeNull()
  }],
  ['colocación con grados en texto (H-1)', (r) => { banco(r).assembly.components[0].placement.rotation.degrees = '90' }, async (page) => {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.dibujable.sinDibujo.find((s: any) => s.nombre === 'motor').motivo)).toMatch(/no son un número/)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('base'))).not.toBeNull()
  }],
  ['nombre del conjunto null: el selector enseña el id (H-12)', (r) => { r.proyecto.assemblies[0].name = null }, async (page) => {
    await expect(page.getByRole('combobox', { name: 'Conjunto' }).locator('option:checked')).toHaveText('banco')
  }],
  ['pieza con id null', (r) => {
    const p = banco(r).parts.find((x: any) => x.id === 'soporte')
    p.id = null
    pieza(r, 'soporte').id = 7
  }, async (page) => {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.dibujable.sinDibujo.map((s: any) => s.nombre))).toContain('pieza 3 (sin identificador)')
  }],
  ['STL de 0 triángulos: «malla vacía» (H-14)', (r) => {
    const id = banco(r).parts.find((x: any) => x.id === 'base').mesh.id
    const vacia = Buffer.alloc(84)
    r.mallas = { ...r.mallas, [id]: vacia }
  }, async (page) => {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.dibujable.sinDibujo.find((s: any) => s.nombre === 'base').motivo)).toMatch(/Malla vacía/)
  }],
  ['HTML en los textos se enseña como texto', (r) => {
    const xss = '<img src=x onerror="window.__xss=1">'
    for (const x of r.recibos.banco.receipts) { x.message = xss; x.does_not_cover = [xss] }
    r.proyecto.assemblies[0].name = xss
  }, async (page) => {
    await columna(page).locator('button[data-recibo]').first().click()
    await dormir(300)
    expect(await page.evaluate(() => (window as any).__xss)).toBeUndefined()
  }],
  ['la lista de pruebas no tiene la forma del contrato: se dice en la columna, el visor sigue', (r) => { r.recibos.banco = { format: 'x' } }, async (page) => {
    await visorListo(page)
    await expect(columna(page).locator('[data-error-recibos]')).toContainText('«receipts» falta')
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('base'))).not.toBeNull()
  }],
  ['una fila sin lo esencial se dice como «respuesta que no se entiende» y las demás siguen', (r) => { delete r.recibos.banco.receipts[0].target }, async (page) => {
    await expect(columna(page).locator('[data-recibo-raro="target"]')).toContainText('no tiene la forma del contrato')
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
  }],
]

for (const [nombre, cambia, comprobar] of casosRaros) {
  test(`datos raros, la ventana no se queda en blanco: ${nombre}`, async ({ page, vigilancia }) => {
    void vigilancia
    const a = await abrirCon(page, cambia)
    try {
      await expect(page.locator('[data-servicio="conectado"]')).toBeVisible()
      await comprobar(page)
      expect(await enBlanco(page)).toBe(false)
    } finally {
      await a.cerrar()
    }
  })
}

test('H-1: con una colocación rota y luego arreglada, la pieza aparece sola al avisar el cambio', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => { pieza(r, 'base').placement = { position_mm: [0, 0, 0], rotation: { axis: [0, 0, 1] } } })
  try {
    await visorListo(page)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('base'))).toBeNull()
    pieza(a.esc.r, 'base').placement = { position_mm: [0, 0, 0] }
    a.malo.emitir(['banco.json'])
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('base')), { timeout: 10_000 }).not.toBeNull()
  } finally {
    await a.cerrar()
  }
})

test('límites por zona: si el visor o la columna caen al pintarse, lo dicen, el resto sigue y se recuperan con el dato siguiente', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  // Cada recarga pide el proyecto al empezar y, al llegar, sube en uno la versión de los datos: con una recarga nueva
  // desde `desde` y las dos cuentas iguales, no queda ninguna en camino.
  const empezadas = () => a.malo.cuenta['/api/v1/project'] ?? 0
  const recargasAlDia = (desde: number) => expect.poll(async () => empezadas() > desde
    && Number(await page.locator('.visor-host').getAttribute('data-version-dibujada')) === empezadas()).toBe(true)
  try {
    await visorListo(page)
    await page.evaluate(() => { window.__talosRomper = 'el visor' })
    a.malo.emitir()
    await expect(page.locator('[data-zona-caida="el visor"]')).toContainText('No se ha podido enseñar el visor')
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    expect(await enBlanco(page)).toBe(false)
    await page.evaluate(() => { window.__talosRomper = null })
    let desde = empezadas()
    a.malo.emitir()
    await expect(page.locator('[data-zona-caida]')).toHaveCount(0, { timeout: 10_000 })
    await visorListo(page)
    await recargasAlDia(desde)
    desde = empezadas()
    await page.evaluate(() => { window.__talosRomper = 'la columna de pruebas' })
    a.malo.emitir()
    await expect(page.locator('[data-zona-caida="la columna de pruebas"]')).toBeVisible()
    await expect(page.locator('canvas.visor-lienzo')).toBeVisible()
    // La columna se cae al empezar la recarga (`cargando`; traza de PF) y, como la clave de su límite lleva la versión,
    // se vuelve a pintar —y a caer, con el fallo aún puesto— al llegar el dato. Con esa recarga llegada y ninguna otra en
    // camino, el botón es lo único que la vuelve a pintar. Antes se pulsaba solo si estaba, con 2 s de plazo y el fallo
    // tragado: con la página parada más de 2 s nadie la volvía a pintar (:190), y una recarga que ya venía podía
    // llevárselo.
    await recargasAlDia(desde)
    await expect(page.locator('[data-zona-caida="la columna de pruebas"]')).toBeVisible()
    await page.evaluate(() => { window.__talosRomper = null })
    await page.locator('[data-zona-caida="la columna de pruebas"] button').click()
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    // El resultado abierto tiene su propio límite: se cae él y la columna sigue con «volver a la lista».
    await page.evaluate(() => { window.__talosRomper = 'el resultado' })
    await columna(page).locator('button[data-recibo]').first().click()
    await expect(columna(page).locator('[data-zona-caida="el resultado"]')).toContainText('No se ha podido enseñar el resultado')
    // (Con el fallo aún puesto: si el resultado entero llega mientras tanto, la zona se vuelve a caer y sigue ahí.)
    await columna(page).locator('[data-zona-caida="el resultado"] button').click()
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    await page.evaluate(() => { window.__talosRomper = null })
    expect(await enBlanco(page)).toBe(false)
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ B. la regla de verdad (H-4, H-10, H-11)

test('H-4: dos «holds» al día: va delante el «fails» publicado, en rojo, con el aviso del más nuevo sin contrastar', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    const f = columna(page).locator('button[data-orden="holds"]').first()
    await expect(f.locator('[data-veredicto]')).toHaveText('falla')
    await expect(f).toHaveAttribute('data-tono', 'falla')
    await expect(f).toContainText('hay un resultado más nuevo sin contrastar')
    await expect(columna(page).locator('[data-recuento]')).toContainText('falla')
    // Nada sale en verde si no cumple las cuatro condiciones.
    for (const fila of await columna(page).locator('button[data-tono="bien"]').all()) {
      await expect(fila.locator('.fila__nota')).toHaveCount(0)
      await expect(fila).toHaveAttribute('data-caducado', 'false')
    }
  } finally {
    await a.cerrar()
  }
})

test('H-11: un «passes» con completo:false no es verde y dice «incompleta»', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => { for (const x of r.recibos.banco.receipts) if (x.command === 'measure' && x.up_to_date) x.complete = false })
  try {
    const f = columna(page).locator('button[data-orden="measure"]').first()
    await expect(f).toContainText('incompleta')
    await expect(f).not.toHaveAttribute('data-tono', 'bien')
    await expect(columna(page).locator('[data-recuento]')).not.toContainText(/\d bien/)
  } finally {
    await a.cerrar()
  }
})

test('H-10: si la recarga se corta, lo que hay se marca «de antes de perder la conexión» y nada sale en verde', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/net::ERR_/)
  let cortar = false
  const a = await abrirCon(page, () => {}, {
    gancho: (u, res) => {
      if (cortar && u.pathname === '/api/v1/receipts') { res.destroy(); return true }
      return false
    },
  })
  try {
    await expect(columna(page).locator('button[data-tono="bien"]').first()).toBeVisible()
    cortar = true
    a.malo.emitir()
    await expect(columna(page).locator('[data-viejos]')).toBeVisible({ timeout: 10_000 })
    await expect(columna(page).locator('button[data-tono="bien"]')).toHaveCount(0)
    await expect(page.locator('[data-viejos-barra]')).toBeVisible()
    // Se reintenta solo, cada vez más espaciado (2 s, 4 s, 8 s…), contando los intentos de uno en uno (la barra
    // dice el número del intento que viene: tras el primer fallo, el 2).
    const conBoton = page.locator('span[title]:has([data-reintentar])')
    const vistos = new Set<number>()
    const t0 = Date.now()
    while (Date.now() - t0 < 25_000 && !vistos.has(4)) {
      const m = /intento (\d+)\)/.exec((await conBoton.getAttribute('title', { timeout: 500 }).catch(() => null)) ?? '')
      if (m) vistos.add(Number(m[1]))
      await dormir(100)
    }
    expect([...vistos].sort((x, y) => x - y)).toEqual([2, 3, 4])
    // Con el servicio arreglado, el botón lo pide ya (sin esperar a los 8 s del siguiente).
    cortar = false
    await page.locator('[data-reintentar]').click()
    // Antes del siguiente reintento automático (a los 8 s): lo pidió el botón, no el reloj.
    await expect(columna(page).locator('[data-viejos]')).toHaveCount(0, { timeout: 6_000 })
    await expect(columna(page).locator('button[data-tono="bien"]').first()).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('una caída con una carga en vuelo cuenta un solo intento: la barra enseña el mismo intento y la misma hora hasta que reintenta', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/net::ERR_/)
  // `enVuelo`: la recarga que se deja colgada; `salud`: contesta el primer reintento, al que se hace esperar.
  const s: { colgar: boolean; caido: boolean; enVuelo: { destroy: () => void } | null; salud: (() => void) | null } = {
    colgar: false, caido: false, enVuelo: null, salud: null,
  }
  const a = await abrirCon(page, () => {}, {
    gancho: (u, res, json) => {
      if (s.caido) {
        if (u.pathname === '/api/v1/health' && !s.salud) {
          s.salud = () => json(base.salud)
          return true
        }
        res.destroy()
        return true
      }
      if (s.colgar && u.pathname === '/api/v1/receipts') {
        s.enVuelo = res
        return true
      }
      return false
    },
  })
  try {
    await visorListo(page)
    s.colgar = true
    a.malo.emitir()
    await expect.poll(() => s.enVuelo !== null).toBe(true)
    // Se cae el servicio con esa recarga en vuelo: primero se corta el flujo de eventos…
    s.caido = true
    a.malo.cortarEventos()
    const estado = page.locator('[role="status"][data-servicio]')
    await expect(estado).toHaveAttribute('data-servicio', 'caido')
    const conBoton = page.locator('span[title]:has([data-reintentar])')
    await expect(conBoton).toHaveAttribute('title', /\(intento 2\)\.$/)
    const tras = await conBoton.getAttribute('title')
    // …y después se corta la recarga (misma caída: no cuenta otro intento ni mueve la hora del reintento).
    s.enVuelo!.destroy()
    // El reintento llega y se le hace esperar: mientras espera, la barra no cambia; lo que dice es lo que ha contado.
    await expect.poll(() => s.salud !== null).toBe(true)
    expect(await conBoton.getAttribute('title')).toBe(tras)
    s.caido = false
    s.colgar = false
    s.salud!()
    await expect(estado).toHaveAttribute('data-servicio', 'conectado')
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ C. otras épocas plegadas (§7.9)

test('los resultados anteriores van detrás de UNA etiqueta por sección, y al desplegarla salen con su fecha', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    const botones = columna(page).locator('.mas-resultados button')
    await expect(botones).toHaveCount(2)
    await expect(botones.nth(0)).toHaveText('3 resultados anteriores')
    await expect(botones.nth(1)).toHaveText('1 resultado anterior')
    // Una sola fila por prueba y sobre qué.
    await expect(columna(page).locator('[data-vista="conjunto"] > .seccion').first().locator(':scope > .lista > button[data-recibo]')).toHaveCount(3)
    await botones.nth(0).click()
    const lista = columna(page).locator('[data-anteriores="3"]')
    await expect(lista.locator('button[data-recibo]')).toHaveCount(3)
    await expect(lista.locator('.lista__donde').first()).toContainText('3-12-2026 14:00')
    await expect(lista.locator('.lista__donde').nth(2)).toContainText('28-11-2026')
  } finally {
    await a.cerrar()
  }
})

test('con miles de resultados anteriores se pintan de 200 en 200 (sin congelar la ventana)', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => {
    const l = r.recibos.banco.receipts
    const medir = l.find((x: any) => x.command === 'measure' && x.up_to_date)
    for (let i = 0; i < 450; i++) {
      const y = structuredClone(medir)
      y.id = i.toString(16).padStart(64, '0')
      y.path = `receipts/historial/muchos/${i}.json`
      y.up_to_date = false
      y.generated_at = `2026-11-${String(1 + (i % 28)).padStart(2, '0')}T10:00:00.000+01:00`
      l.push(y)
    }
  })
  try {
    // Los 450 van a la sección de las piezas (son de `medir` sobre la tapa), con los anteriores que ya había.
    const boton = columna(page).locator('.mas-resultados button').last()
    await expect(boton).toHaveText(/^45\d resultados anteriores$/, { timeout: 15_000 })
    const n = Number((await boton.innerText()).match(/\d+/)![0])
    await boton.click()
    const lista = columna(page).locator(`[data-anteriores="${n}"]`)
    await expect(lista.locator('button[data-recibo]')).toHaveCount(200)
    await expect(lista.locator('[data-mas-anteriores]')).toHaveText(`ver 200 más (quedan ${n - 200})`)
    await lista.locator('[data-mas-anteriores]').click()
    await expect(lista.locator('button[data-recibo]')).toHaveCount(400)
    await lista.locator('[data-mas-anteriores]').click()
    await expect(lista.locator('button[data-recibo]')).toHaveCount(n)
    await expect(lista.locator('[data-mas-anteriores]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ D. conexión y carreras (H-3, H-6, H-7, H-9, H-16)

test('H-3: si la primera carga falla, se dice el motivo, se reintenta solo y con el botón, y al arreglarse se abre', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 500/)
  let fallar = true
  const a = await abrirCon(page, () => {}, {
    gancho: (u, _res, json) => {
      if (fallar && u.pathname === '/api/v1/project') { json({ format: 'talos-app-error/1', code: 'unreadable_project', text: 'No se puede leer la carpeta del proyecto.' }, 500); return true }
      return false
    },
  })
  try {
    await expect(page.locator('[data-vacio="fallo_carga"]')).toContainText('No se puede leer la carpeta del proyecto.')
    await expect(page.locator('[data-problema]')).toContainText('No se puede leer la carpeta del proyecto.')
    const antes = a.malo.cuenta['/api/v1/project'] ?? 0
    await expect.poll(() => a.malo.cuenta['/api/v1/project'] ?? 0, { timeout: 30_000 }).toBeGreaterThan(antes)
    // Se escucha el flujo de eventos aunque la primera carga haya fallado.
    expect(a.malo.cuenta['/api/v1/events'] ?? 0).toBeGreaterThan(0)
    fallar = false
    await page.locator('[data-vacio="fallo_carga"] button').click()
    await visorListo(page)
    await expect(page.locator('[data-problema]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('H-6: elegir otro conjunto con una recarga en vuelo: gana lo que eligió la persona', async ({ page, vigilancia }) => {
  void vigilancia
  let lento = false
  const a = await abrirCon(page, () => {}, {
    gancho: async (u) => {
      if (lento && u.pathname === '/api/v1/receipts' && u.searchParams.get('assembly') === 'banco') await dormir(3000)
      return false
    },
  })
  try {
    await visorListo(page)
    lento = true
    a.malo.emitir()
    await dormir(400)
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('sin_piezas')
    await dormir(5000)
    await expect(page.getByRole('combobox', { name: 'Conjunto' })).toHaveValue('sin_piezas')
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('H-7: al cambiar de conjunto el visor se vacía enseguida; si el nuevo da 500 se dice, sin enseñar el anterior', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 500/)
  let modo: 'lento' | '500' = 'lento'
  const a = await abrirCon(page, () => {}, {
    gancho: async (u, _res, json) => {
      if (u.pathname === '/api/v1/assemblies/sin_piezas') {
        // 8 s: bajo carga, la página sin GPU (SwiftShader) llega a quedarse congelada ~5 s al cambiar de conjunto
        // (visto 3 de 12 veces con probar.sh y otros agentes en la máquina); con 3 s la carga acababa dentro del
        // congelado y no se veía el «Abriendo…».
        if (modo === 'lento') await dormir(8000)
        else { json({ format: 'talos-app-error/1', code: 'conjunto_ilegible', text: 'The assembly cannot be read.' }, 500); return true }
      }
      return false
    },
  })
  try {
    await visorListo(page)
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('sin_piezas')
    await dormir(300)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length)).toBe(0)
    await expect(page.locator('.visor__titulo')).not.toContainText('Banco')
    await expect(page.locator('[data-vacio="cargando"]')).toContainText('sin_piezas', { timeout: 30_000 })
    modo = '500'
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('banco')
    // `visorListo` solo mira la primera imagen: aquí se espera a que «banco» esté dibujado otra vez.
    await page.waitForFunction(() => { const p = (window as any).__talosPruebas; return p?.dibujable?.entrada.clave === 'banco' && p.visor.idsDeCuerpos().length > 0 })
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('sin_piezas')
    await expect(page.locator('[data-vacio="error_conjunto"]')).toContainText('The assembly cannot be read.')
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length)).toBe(0)
  } finally {
    await a.cerrar()
  }
})

test('un solo contexto WebGL: ni al arrancar ni al cambiar de conjunto se crea otro, y el corte y el despiece se olvidan', async ({ page, vigilancia }) => {
  void vigilancia
  // Crear y destruir un contexto por conjunto bloqueaba la ventana ~5 s al abrirla (destruir el contexto viejo en la
  // GPU por software); se cuentan los lienzos que piden un contexto WebGL.
  await page.addInitScript(() => {
    const w = window as any
    const vistos = new WeakSet<HTMLCanvasElement>()
    w.__lienzosWebgl = 0
    const original = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, tipo: string, ...resto: unknown[]) {
      if ((tipo === 'webgl2' || tipo === 'webgl') && !vistos.has(this)) { vistos.add(this); w.__lienzosWebgl++ }
      return (original as any).call(this, tipo, ...resto)
    } as typeof original
  })
  const a = await abrirCon(page)
  try {
    await visorListo(page)
    const despiece = page.getByRole('slider', { name: 'Despiece' })
    await despiece.focus()
    await page.keyboard.press('End')
    await expect(despiece).toHaveValue('1')
    const corteZ = page.getByRole('button', { name: 'Cortar con un plano perpendicular a Z' })
    await corteZ.click()
    await expect(corteZ).toHaveAttribute('aria-pressed', 'true')
    const sel = page.getByRole('combobox', { name: 'Conjunto' })
    await sel.selectOption('sin_piezas')
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible()
    await sel.selectOption('banco')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length)).toBeGreaterThan(0)
    await expect(despiece).toHaveValue('0')
    await expect(corteZ).toHaveAttribute('aria-pressed', 'false')
    expect(await page.evaluate(() => (window as any).__lienzosWebgl)).toBe(1)
  } finally {
    await a.cerrar()
  }
})

test('volver al conjunto anterior vacía el visor pero no vuelve a bajar sus mallas', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    await visorListo(page)
    const sel = page.getByRole('combobox', { name: 'Conjunto' })
    await sel.selectOption('sin_piezas')
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible()
    const antes = a.malo.cuenta['/api/v1/meshes/{id}'] ?? 0
    expect(antes).toBeGreaterThan(0)
    await sel.selectOption('banco')
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas?.visor.idsDeCuerpos().length ?? 0)).toBeGreaterThan(0)
    expect(await page.evaluate(() => (window as any).__talosPruebas.visor.puntoParaPulsar('base'))).not.toBeNull()
    expect(a.malo.cuenta['/api/v1/meshes/{id}'] ?? 0).toBe(antes)
  } finally {
    await a.cerrar()
  }
})

test('H-16: al conectar el flujo de eventos se vuelve a pedir lo abierto (un cambio antes de conectar no se pierde)', async ({ page, vigilancia }) => {
  // Cortar el flujo de eventos a propósito lo apunta el navegador como error de red.
  vigilancia.permitidos.push(/ERR_INCOMPLETE_CHUNKED_ENCODING/)
  let primera = true
  let esc: Escenario | null = null
  const a = await abrirCon(page, () => {}, {
    gancho: async (u) => {
      if (u.pathname === '/api/v1/events' && primera) {
        primera = false
        // La primera carga ya ha respondido; el cambio cae justo antes de que se abra el flujo: no se avisa nunca.
        await dormir(2500)
        const simula = esc!.r.recibos.banco.receipts.find((x: any) => x.command === 'simulate')
        simula.message = 'Cambiado antes de conectar.'
      }
      return false
    },
  })
  esc = a.esc
  try {
    await visorListo(page)
    await expect(columna(page).locator('button[data-orden="simulate"]').first()).toContainText('Cambiado antes de conectar', { timeout: 30_000 })
    // Y si el flujo se corta y vuelve, también se vuelve a pedir.
    const antes = a.malo.cuenta['/api/v1/project'] ?? 0
    a.malo.cortarEventos()
    await expect.poll(() => a.malo.cuenta['/api/v1/project'] ?? 0, { timeout: 15_000 }).toBeGreaterThan(antes)
  } finally {
    await a.cerrar()
  }
})

test('H-9: si el resultado abierto ya no existe (404), se vuelve a pedir la lista', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 404/)
  const a = await abrirCon(page, (r) => { for (const k of Object.keys(r.recibo)) delete r.recibo[k] })
  try {
    await visorListo(page)
    // Las dos cargas del principio (la primera y la de al conectar los eventos) ya han pedido la lista.
    await expect.poll(() => a.malo.cuenta['/api/v1/receipts?'] ?? 0).toBe(2)
    const antes = 2
    await columna(page).locator('button[data-orden="fits"]').first().click()
    await expect(columna(page).locator('[data-recibo-abierto] [role="alert"]')).toContainText(/se vuelve a pedir la lista|ya no se puede leer/)
    await expect.poll(() => a.malo.cuenta['/api/v1/receipts?'] ?? 0).toBeGreaterThan(antes)
    // La lista nueva sigue trayéndolo y sigue sin existir: se dice, y no se pide la lista otra vez (sin bucle; la
    // sonda s05 del revisor contó 50 peticiones en 6 s antes de este arreglo).
    await expect(columna(page).locator('[data-recibo-abierto] [role="alert"]')).toContainText('ya no se puede leer')
    const detalle = a.malo.cuenta['/api/v1/receipts/{id}'] ?? 0
    await dormir(3000)
    expect(a.malo.cuenta['/api/v1/receipts?'] ?? 0).toBe(antes + 1)
    expect(a.malo.cuenta['/api/v1/receipts/{id}'] ?? 0).toBe(detalle)
    expect(detalle).toBeLessThanOrEqual(3)
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ F y G. visor y sitio del resultado

test('H-13: la pasada de elegir usa el mismo desplazamiento de profundidad que la imagen', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    await visorListo(page)
    const dif = await page.evaluate(() => {
      const v = (window as any).__talosPruebas.visor
      const malos: string[] = []
      for (const c of v.porId.values()) {
        for (const k of ['polygonOffset', 'polygonOffsetFactor', 'polygonOffsetUnits']) if (c.matPick[k] !== c.matNormal[k]) malos.push(`${c.id}.${k}`)
        if (c.matPick.clippingPlanes !== c.matNormal.clippingPlanes) malos.push(`${c.id}.clippingPlanes`)
      }
      return malos
    })
    expect(dif).toEqual([])
  } finally {
    await a.cerrar()
  }
})

for (const [ancho, alto] of [[1920, 1080], [1366, 768]] as const) {
  test(`G: a ${ancho}×${alto} el resultado se abre en la columna derecha y el modelo se sigue viendo entero`, async ({ page, vigilancia }) => {
    void vigilancia
    await page.setViewportSize({ width: ancho, height: alto })
    // Umbrales con textos largos sin espacios, como los de la pata real («cabecera gcode: 3MF: layer_height…»).
    const a = await abrirCon(page, (r) => {
      for (const x of Object.values(r.recibo) as any[]) {
        if (x.receipt.command !== 'fits') continue
        x.receipt.thresholds = {
          max_arc_mm: { value: 1, unit: 'mm', origin: 'tool_decision', origin_detail: 'lo más que recorre entre dos ángulos mirados; data.sweep[].max_arc_mm' },
          layer_height: { value: 0.2, unit: 'mm', origin: 'gcode_header', origin_detail: '3MF: Metadata/process_settings_1.config:layer_height=«0.2»(estado/jobs/de0617411e4281a10b7224005e46a231f834749c1b1cd0989b43048aca05b19d)' },
          profile: { value: '0.20mm Standard @BBL X1C con perímetros y relleno del proyecto real', unit: '', origin: 'project', origin_detail: 'project' },
        }
        x.receipt.data = { ...x.receipt.data, nota_larga: 'ficha datasheets/xl330-m288-t.json: mass_g; stall_torque_nm; '.repeat(8) }
        x.receipt.scope = { ...x.receipt.scope, measured_on: 'la masa, de los gramos del recibo de impresión receipts/pata_colgando/espinilla.prints.json/estado/jobs/de0617411e4281a10b7224005e46a231f834749c1b1cd0989b43048aca05b19d, que laminó este STEP' }
      }
    })
    try {
      await visorListo(page)
      const lienzo = page.locator('canvas.visor-lienzo')
      const antes = await lienzo.boundingBox()
      await columna(page).locator('button[data-orden="fits"]').first().click()
      const resultado = columna(page).locator('[data-recibo-abierto]')
      await expect(resultado).toBeVisible()
      expect(await lienzo.boundingBox()).toEqual(antes)
      const caja = (await resultado.boundingBox())!
      expect(caja.x).toBeGreaterThanOrEqual(antes!.x + antes!.width - 1)
      // Todos los cuerpos dibujados se pueden pulsar con el resultado abierto: nada los tapa.
      for (const id of ['base', 'tapa', 'motor']) expect(await page.evaluate((i) => (window as any).__talosPruebas.visor.puntoParaPulsar(i), id), id).not.toBeNull()
      // El nombre del conjunto sale una vez (en la barra), no otra vez encima del visor.
      expect(await page.getByText('Banco de pruebas', { exact: true }).count()).toBe(1)
      await expect(page.locator('.visor__titulo')).toContainText('resultado: Encaja y se monta')
      // El resultado se lee sin desplazar a lo ancho: las tablas se parten dentro de la columna.
      await expect(resultado.locator('td', { hasText: 'process_settings_1' })).toBeVisible()
      const cuerpo = resultado.locator('.cajon__cuerpo')
      expect(await cuerpo.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0)
    } finally {
      await a.cerrar()
    }
  })
}

test('G: los botones de la barra ocultan y enseñan las columnas; el lienzo crece', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    await visorListo(page)
    const lienzo = page.locator('canvas.visor-lienzo')
    const w0 = (await lienzo.boundingBox())!.width
    await page.locator('[data-alternar="derecha"]').click()
    await expect(columna(page)).toHaveCount(0)
    await page.locator('[data-alternar="izquierda"]').click()
    await expect(page.getByRole('complementary', { name: 'Agentes y cuentas' })).toHaveCount(0)
    await expect.poll(async () => (await lienzo.boundingBox())!.width).toBeGreaterThan(w0 + 300)
    await page.locator('[data-alternar="derecha"]').click()
    await expect(columna(page)).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('G: sin modo pruebas no existe window.__talosPruebas', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, () => {}, { pruebas: false })
  try {
    await expect(page.locator('canvas.visor-lienzo')).toBeVisible()
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    expect(await page.evaluate(() => typeof (window as any).__talosPruebas)).toBe('undefined')
    expect(await page.evaluate(() => typeof (window as any).__talosCarga)).toBe('undefined')
  } finally {
    await a.cerrar()
  }
})

test('M10: un cambio avisado mientras hay una carga en vuelo no se pierde: se vuelve a cargar al acabar', async ({ page, vigilancia }) => {
  void vigilancia
  let lento = false
  let esc: Escenario | null = null
  const a = await abrirCon(page, () => {}, {
    gancho: async (u, _res, json) => {
      if (lento && u.pathname === '/api/v1/receipts') {
        // Responde lo que había al llegar la petición (una foto), aunque cambie mientras tanto.
        const foto = JSON.stringify(esc!.r.recibos.banco)
        await dormir(2500)
        json(foto)
        return true
      }
      return false
    },
  })
  esc = a.esc
  try {
    await visorListo(page)
    // La carga del principio y la de al conectar el flujo de eventos (§7.5) piden la lista una vez cada una.
    await expect.poll(() => a.malo.cuenta['/api/v1/receipts?'] ?? 0).toBe(2)
    await dormir(300)
    lento = true
    a.malo.emitir()
    // La recarga por este aviso está en vuelo (recibos tarda 2,5 s): ahora cambia el proyecto y se avisa otra vez.
    await expect.poll(() => a.malo.cuenta['/api/v1/receipts?'] ?? 0).toBe(3)
    lento = false
    const simula = a.esc.r.recibos.banco.receipts.find((x: any) => x.command === 'simulate')
    simula.message = 'Cambio que llegó durante una carga.'
    a.malo.emitir()
    await expect(columna(page).locator('button[data-orden="simulate"]').first()).toContainText('Cambio que llegó durante una carga', { timeout: 10_000 })
  } finally {
    await a.cerrar()
  }
})

// ------------------------------------------------------------------ U2p-arreglos-2: N-1 … N-12 de la segunda revisión

const OCUPADO = { format: 'talos-app-error/1', code: 'busy', text: 'The server is handling too many connections: try again in a moment.' }
const ID_TAPA_NUEVA = 'e'.repeat(64)
/** Lo que dice la barra y el visor en cada momento, para ver que nunca se dijo «sin conexión» con el servicio vivo. */
async function vigilarServicio(page: Page): Promise<() => Promise<string[]>> {
  await page.evaluate(() => {
    const w = window as any
    w.__estadosVistos = new Set<string>()
    const mirar = () => {
      w.__estadosVistos.add(document.querySelector('[data-servicio]')?.getAttribute('data-servicio') ?? 'ninguno')
      const v = document.querySelector('[data-vacio]')?.getAttribute('data-vacio')
      if (v) w.__estadosVistos.add(`vacio:${v}`)
    }
    new MutationObserver(mirar).observe(document.body, { subtree: true, childList: true, attributes: true })
    mirar()
  })
  return () => page.evaluate(() => [...(window as any).__estadosVistos] as string[])
}
/** La malla de la tapa cambia de id (como cuando el STL cambia): así se vuelve a pedir. */
function tapaConOtroId(r: Respuestas): void {
  const p = banco(r).parts.find((x: any) => x.id === 'tapa')
  r.mallas = { ...r.mallas, [ID_TAPA_NUEVA]: r.mallas[p.mesh.id]! }
  p.mesh.id = ID_TAPA_NUEVA
}
/** Escribe la mitad de una malla con su Content-Length entero y corta (§8.3). */
function cortarMalla(res: import('node:http').ServerResponse, b: Buffer): void {
  res.writeHead(200, { 'Access-Control-Allow-Origin': '*', 'Content-Type': 'model/stl', 'Content-Length': b.length })
  res.write(b.subarray(0, Math.floor(b.length / 2)))
  setTimeout(() => res.socket?.destroy(), 50)
}
const dibujado = (page: Page, id: string) => page.evaluate((i) => (window as any).__talosPruebas.visor.puntoParaPulsar(i), id)

test('N-1: un 503 «busy» en el conjunto se reintenta solo con espera creciente, con botón, y el texto lo dice', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 503/)
  let fallos = 0
  const pedidos: number[] = []
  const a = await abrirCon(page, () => {}, {
    gancho: (u, _res, json) => {
      if (u.pathname !== '/api/v1/assemblies/banco' || fallos <= 0) return false
      fallos--
      pedidos.push(Date.now())
      json(OCUPADO, 503)
      return true
    },
  })
  try {
    await visorListo(page)
    fallos = 1000
    a.malo.emitir()
    const vacio = page.locator('[data-vacio="error_conjunto"]')
    await expect(vacio).toContainText('too many connections', { timeout: 30_000 })
    await expect(vacio).toContainText('Se vuelve a intentar solo')
    await expect(vacio).not.toContainText('solo cuando cambie')
    await expect(vacio.locator('button[data-hace="reintentar"]')).toBeVisible()
    await expect(page.locator('[data-reintentar]')).toBeVisible()
    // Sigue fallando: se vuelve a pedir solo (el texto cuenta los intentos), cada vez más espaciado (1, 2, 4, 8… s;
    // la cuenta exacta está en la prueba de unidad de `esperaParcial`). Dos avisos que llegan juntos (el reintento y
    // un cambio) hacen una sola ráfaga de dos cargas seguidas: se cuentan como una.
    await expect(vacio).toContainText(/intento [3-9]/, { timeout: 30_000 })
    await expect.poll(() => pedidos.length, { timeout: 30_000 }).toBeGreaterThanOrEqual(4)
    await expect.poll(() => pedidos.filter((t, i) => i === 0 || t - pedidos[i - 1]! > 500).length, { timeout: 30_000 }).toBeGreaterThanOrEqual(4)
    const r = pedidos.filter((t, i) => i === 0 || t - pedidos[i - 1]! > 500)
    const huecos = r.slice(1).map((t, i) => t - r[i]!)
    // El último hueco ya pasa de 3,5 s (vamos por el 4.º o más) y en total no hay bucle: pocas cargas en todo el rato.
    expect(huecos.at(-1)!, `huecos ${huecos}`).toBeGreaterThan(3500)
    expect(pedidos.length, `pedidos ${pedidos.map((t) => t - pedidos[0]!)}`).toBeLessThanOrEqual(2 * r.length)
    // Con el servicio libre otra vez, el botón lo pide ya y el conjunto vuelve.
    fallos = 0
    await vacio.locator('button[data-hace="reintentar"]').click()
    await expect.poll(() => dibujado(page, 'base'), { timeout: 30_000 }).not.toBeNull()
    await expect(page.locator('[data-problema]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('N-1: un 503 una vez en las pruebas o en una malla se reintenta solo y vuelve', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/status of 503/)
  let ruta = ''
  let fallos = 0
  const a = await abrirCon(page, () => {}, {
    gancho: (u, _res, json) => {
      if (fallos <= 0 || !u.pathname.startsWith(ruta)) return false
      fallos--
      json(OCUPADO, 503)
      return true
    },
  })
  try {
    await visorListo(page)
    ruta = '/api/v1/receipts'
    fallos = 2
    a.malo.emitir()
    await expect(columna(page).locator('[data-error-recibos]')).toContainText('Se vuelve a intentar solo', { timeout: 30_000 })
    await expect(columna(page).locator('[data-error-recibos]')).toHaveCount(0, { timeout: 30_000 })
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    // Una malla: la de la tapa cambia y su nueva malla da 503 dos veces.
    await page.locator('.lista-cuerpos__cabecera').click()
    ruta = '/api/v1/meshes/'
    fallos = 2
    tapaConOtroId(a.esc.r)
    a.malo.emitir()
    await expect(page.locator('[data-sin-malla="tapa"]')).toContainText('Se vuelve a pedir sola', { timeout: 30_000 })
    await expect.poll(() => dibujado(page, 'tapa'), { timeout: 30_000 }).not.toBeNull()
    await expect(page.locator('[data-sin-malla="tapa"]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})

test('N-2: una malla cortada es un fallo de esa pieza: lo dice, lo demás se ve, no dice «sin conexión» y vuelve', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/net::ERR_/)
  let cortes = 0
  const a = await abrirCon(page, () => {}, {
    gancho: (u, res) => {
      if (cortes <= 0 || u.pathname !== `/api/v1/meshes/${ID_TAPA_NUEVA}`) return false
      cortes--
      cortarMalla(res, a.esc.r.mallas[ID_TAPA_NUEVA]!)
      return true
    },
  })
  try {
    await visorListo(page)
    await page.locator('.lista-cuerpos__cabecera').click()
    const vistos = await vigilarServicio(page)
    cortes = 1
    tapaConOtroId(a.esc.r)
    a.malo.emitir()
    await expect(page.locator('[data-sin-malla="tapa"]')).toContainText('cortada', { timeout: 30_000 })
    expect(await dibujado(page, 'base')).not.toBeNull()
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    await expect.poll(() => dibujado(page, 'tapa'), { timeout: 30_000 }).not.toBeNull()
    const v = await vistos()
    expect(v, v.join(' ')).not.toContain('caido')
    expect(v, v.join(' ')).not.toContain('vacio:sin_conexion')
  } finally {
    await a.cerrar()
  }
})

test('N-2: una malla siempre cortada desde la primera carga: se ve todo lo demás, sin bucle de caídas', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/net::ERR_/)
  let idTapa = ''
  let bytesTapa: Buffer = Buffer.alloc(0)
  const a = await abrirCon(page, (r) => {
    idTapa = banco(r).parts.find((x: any) => x.id === 'tapa').mesh.id
    bytesTapa = r.mallas[idTapa]!
  }, {
    gancho: (u, res) => {
      if (u.pathname !== `/api/v1/meshes/${idTapa}`) return false
      cortarMalla(res, bytesTapa)
      return true
    },
  })
  try {
    const vistos = await vigilarServicio(page)
    await expect.poll(() => page.evaluate(() => (window as any).__talosPruebas?.dibujable?.entrada.piezas.length ?? 0), { timeout: 30_000 }).toBe(1)
    await expect(columna(page).locator('button[data-recibo]').first()).toBeVisible()
    await page.locator('.lista-cuerpos__cabecera').click()
    await expect(page.locator('[data-sin-malla="tapa"]')).toContainText('cortada')
    expect(await dibujado(page, 'base')).not.toBeNull()
    const t0 = Date.now()
    const antes = a.malo.cuenta['/api/v1/meshes/{id}'] ?? 0
    await dormir(10_000)
    const pedidas = (a.malo.cuenta['/api/v1/meshes/{id}'] ?? 0) - antes
    // Espera creciente hasta 15 s: en 10 s, unas pocas veces (no un bucle).
    expect(pedidas, `${pedidas} mallas en ${Date.now() - t0} ms`).toBeLessThanOrEqual(5)
    const v = await vistos()
    expect(v, v.join(' ')).not.toContain('caido')
    expect(v, v.join(' ')).not.toContain('vacio:sin_conexion')
    await expect(page.locator('[data-servicio="conectado"]')).toBeVisible()
  } finally {
    await a.cerrar()
  }
})

test('N-3: si el flujo de eventos se corta y se elige otro conjunto antes del reintento, el flujo vuelve; mientras no está, la barra no dice «conectado»', async ({ page, vigilancia }) => {
  vigilancia.permitidos.push(/ERR_INCOMPLETE_CHUNKED_ENCODING/, /status of 503/)
  let sinEventos = false
  const a = await abrirCon(page, () => {}, {
    gancho: (u, _res, json) => {
      if (sinEventos && u.pathname === '/api/v1/events') { json(OCUPADO, 503); return true }
      return false
    },
  })
  try {
    await visorListo(page)
    await expect(page.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 30_000 })
    sinEventos = true
    a.malo.cortarEventos()
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('sin_piezas')
    await expect(page.locator('[data-vacio="conjunto_sin_piezas"]')).toBeVisible({ timeout: 30_000 })
    const estado = page.locator('[role="status"][data-servicio]')
    await expect(estado).toHaveAttribute('data-servicio', 'sin_avisos', { timeout: 30_000 })
    await expect(estado).not.toContainText('conectado')
    const antes = a.malo.cuenta['/api/v1/events'] ?? 0
    sinEventos = false
    await expect.poll(() => a.malo.cuenta['/api/v1/events'] ?? 0, { timeout: 30_000 }).toBeGreaterThan(antes)
    await expect(estado).toHaveAttribute('data-servicio', 'conectado', { timeout: 30_000 })
    // Y un cambio que llega por el flujo nuevo se ve.
    await page.getByRole('combobox', { name: 'Conjunto' }).selectOption('banco')
    await visorListo(page)
    await expect.poll(() => dibujado(page, 'base'), { timeout: 30_000 }).not.toBeNull()
    a.esc.r.recibos.banco.receipts.find((x: any) => x.command === 'simulate').message = 'Cambio tras volver el flujo.'
    a.malo.emitir()
    await expect(columna(page).locator('button[data-orden="simulate"]').first()).toContainText('Cambio tras volver el flujo', { timeout: 30_000 })
  } finally {
    await a.cerrar()
  }
})

const verdes = (page: Page) => columna(page).locator('[data-recibo][data-tono="bien"]')
const medirTapa = (r: Respuestas) => r.recibos.banco.receipts.find((x: any) => x.command === 'measure' && x.up_to_date)

test('el proyecto sintético tiene un solo «ok» en verde: «Medidas y masa» de la tapa (base de las pruebas de abajo)', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page)
  try {
    await expect(verdes(page)).toHaveCount(1, { timeout: 30_000 })
    await expect(verdes(page)).toHaveAttribute('data-orden', 'measure')
    await expect(columna(page).locator('[data-recuento]')).toContainText('1 bien')
  } finally {
    await a.cerrar()
  }
})

const casosN4: [string, (r: Respuestas) => void, string][] = [
  ['completo "false"', (r) => { medirTapa(r).complete = 'false' }, 'completo-desconocido'],
  ['completo ausente', (r) => { delete medirTapa(r).complete }, 'completo-desconocido'],
  ['completo 0', (r) => { medirTapa(r).complete = 0 }, 'completo-desconocido'],
  ['up_to_date true con todas sus entradas caducadas', (r) => { for (const e of medirTapa(r).inputs) e.up_to_date = false }, 'contradicho'],
  ['up_to_date true sin entradas', (r) => { medirTapa(r).inputs = [] }, 'contradicho'],
  ['hecho con una versión anterior de la prueba', (r) => { medirTapa(r).version_now = '9.9.9' }, 'version-anterior'],
]
for (const [nombre, cambia, marca] of casosN4) {
  test(`N-4: ${nombre}: ni la fila, ni el recuento, ni el cajón dicen «ok»; el cajón dice por qué`, async ({ page, vigilancia }) => {
    void vigilancia
    const a = await abrirCon(page, cambia)
    try {
      const f = columna(page).locator('button[data-orden="measure"]').first()
      await expect(f).toBeVisible({ timeout: 30_000 })
      await expect(verdes(page)).toHaveCount(0)
      await expect(f.locator('[data-veredicto]')).toHaveText('sin confirmar')
      await expect(columna(page).locator('[data-recuento]')).not.toContainText(/\d bien/)
      await f.click()
      const cajon = columna(page).locator('[data-recibo-abierto]')
      await expect(cajon.locator('.cajon__titular .insignia')).toHaveText('sin confirmar')
      await expect(cajon.locator('.cajon__titular .insignia')).not.toHaveAttribute('data-tono', 'bien')
      await expect(cajon.locator(`[data-marca="${marca}"]`)).toBeVisible()
    } finally {
      await a.cerrar()
    }
  })
}

test('N-5: componentes o uniones que no son lista se dicen («dato que no se entiende»), no «0 comprados»', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => {
    banco(r).assembly.components = { engine: banco(r).assembly.components[0] }
    banco(r).assembly.connections = 4
  })
  try {
    const cuenta = page.locator('[data-cuenta]')
    await expect(cuenta).toBeVisible({ timeout: 30_000 })
    await expect(cuenta).not.toContainText('0 comprados')
    await expect(cuenta).not.toContainText('0 tornillos')
    await expect(cuenta.locator('[data-cuenta-rara="componentes"]')).toHaveText('comprados: dato que no se entiende')
    await expect(cuenta.locator('[data-cuenta-rara="uniones"]')).toHaveText('tornillos: dato que no se entiende')
    await expect(page.locator('[data-conjunto-raros]')).toContainText('components no es una lista')
    await expect(page.locator('[data-conjunto-raros]')).toContainText('connections no es una lista')
  } finally {
    await a.cerrar()
  }
})

test('N-7: dos resultados publicados y al día que no coinciden: la fila no es verde, lo dice y deja abrir cada uno', async ({ page, vigilancia }) => {
  void vigilancia
  const otroId = 'c'.repeat(64)
  const a = await abrirCon(page, (r) => {
    const pasa = medirTapa(r)
    const falla = { ...structuredClone(pasa), id: otroId, path: 'receipts/banco/tapa.measure.otro.json', verdict: 'fails', message: 'La masa no cuadra.', generated_at: '2026-12-03T09:00:00.000+01:00' }
    r.recibos.banco.receipts.push(falla)
    r.recibo[otroId] = { ...structuredClone(r.recibo[pasa.id]), id: otroId }
  })
  try {
    const f = columna(page).locator('button[data-orden="measure"][data-pieza="tapa"]').first()
    await expect(f).toHaveAttribute('data-no-coinciden', '2', { timeout: 30_000 })
    await expect(f).not.toHaveAttribute('data-tono', 'bien')
    await expect(f).toContainText('hay 2 resultados al día que no coinciden')
    await expect(verdes(page)).toHaveCount(0)
    const botones = columna(page).locator('[data-no-coinciden-lista] button')
    await expect(botones).toHaveCount(2)
    await columna(page).locator(`[data-no-coinciden-lista] button[data-abre="${otroId}"]`).click()
    const cajon = columna(page).locator('[data-recibo-abierto]')
    await expect(cajon).toHaveAttribute('data-recibo-abierto', otroId)
    await expect(cajon).toContainText('La masa no cuadra.')
    await expect(cajon.locator('[data-marca="no-coinciden"]')).toBeVisible()
    await columna(page).locator('[data-volver]').click()
    // El «pasa», abierto por su botón, tampoco sale en verde en el cajón.
    await columna(page).locator('[data-no-coinciden-lista] button').filter({ hasNotText: 'falla' }).click()
    await expect(cajon.locator('.cajon__titular .insignia')).toHaveText('sin confirmar')
  } finally {
    await a.cerrar()
  }
})

test('N-8: lo que falta no repite una prueba que ya tiene fila (caducada) ni sale dos veces', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => { r.recibos.banco.missing.push({ command: 'measure', target: { type: 'part', part: 'base' } }) })
  try {
    await expect(columna(page).locator('button[data-orden="prints"][data-pieza="base"]')).toBeVisible({ timeout: 30_000 })
    // «se_imprime · base» tiene fila (caducada): no sale también como «sin hacer».
    await expect(columna(page).locator('[data-falta="prints"]')).toHaveCount(1)
    await expect(columna(page).locator('[data-falta="measure"]')).toHaveCount(2)
    const textos = await columna(page).locator('[data-falta]').allInnerTexts()
    expect(new Set(textos).size, textos.join(' | ')).toBe(textos.length)
  } finally {
    await a.cerrar()
  }
})

test('N-9: la columna enseña los triángulos de la malla cargada, no el número que dice el servicio', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => { banco(r).parts.find((x: any) => x.id === 'tapa').mesh.triangles = 1e15 })
  try {
    await visorListo(page)
    await page.locator('.lista-cuerpos__cabecera').click()
    await page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    const pieza = columna(page).locator('[data-elegido="tapa"]')
    await expect(pieza).toContainText('12 triángulos')
    await expect(pieza).not.toContainText('1 000 000')
  } finally {
    await a.cerrar()
  }
})

for (const [nombre, colocacion, motivo] of [
  ['grados 1e308', { position_mm: [0, 0, 0], rotation: { axis: [0, 0, 1], degrees: 1e308 } }, /Colocación no válida/],
  ['posición a 10 km', { position_mm: [1e7, 0, 0] }, /fuera de escala/],
  ['posición 1e39', { position_mm: [1e39, 0, 0] }, /fuera de escala/],
] as const) {
  test(`N-6: una pieza con ${nombre} se lista como tal y no vacía el visor`, async ({ page, vigilancia }) => {
    void vigilancia
    const a = await abrirCon(page, (r) => { pieza(r, 'tapa').placement = colocacion })
    try {
      await visorListo(page)
      await page.locator('.lista-cuerpos__cabecera').click()
      await expect(page.locator('[data-sin-malla="tapa"]')).toContainText(motivo)
      const px = await page.evaluate(() => (window as any).__talosPruebas.visor.contarPixelesNoFondo())
      expect(px.noFondo / px.total).toBeGreaterThan(0.02)
      expect(await dibujado(page, 'base')).not.toBeNull()
    } finally {
      await a.cerrar()
    }
  })
}

test('N-12: una malla con todos sus triángulos de área cero se dice «sin superficie», no se da por dibujada', async ({ page, vigilancia }) => {
  void vigilancia
  const a = await abrirCon(page, (r) => {
    const id = banco(r).parts.find((x: any) => x.id === 'tapa').mesh.id
    r.mallas = { ...r.mallas, [id]: Buffer.from(stlBinario([[[1, 1, 1], [1, 1, 1], [1, 1, 1]], [[0, 0, 0], [1, 1, 1], [2, 2, 2]]])) }
  })
  try {
    await visorListo(page)
    await page.locator('.lista-cuerpos__cabecera').click()
    await expect(page.locator('[data-sin-malla="tapa"]')).toContainText('sin superficie')
    await expect(page.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]')).toHaveCount(0)
  } finally {
    await a.cerrar()
  }
})
