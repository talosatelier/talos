// Ajustes → Cuentas de punta a punta en Chromium, en inglés y en español, con el lanzador de verdad y proveedores de pega
// en 127.0.0.1 (pruebas/navegador/puente-cuentas.ts): «+» de la columna → elegir proveedor → sus datos → «Comprobar» →
// guardar; la lista con borrar; «Modelos del equipo»; lo que se dice con la clave mala, sin almacén seguro y con Ollama
// apagado. La clave va en un campo de contraseña, se borra al guardar y al cancelar, y no sale en la página, en la
// consola, en lo que contesta el lanzador ni en su carpeta de datos. Ningún texto se corta.
import type { Page } from '@playwright/test'
import { readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { totalmem } from 'node:os'
import { join } from 'node:path'
import NEMOTRON from '../../src/cuentas/nemotron.json' with { type: 'json' }
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { ponerPuenteFalso } from './puente-ajustes.ts'
import { BUENA, cortados, lanzadorDePrueba, MALA, ponerPuenteConCuentas, SIN_ALMACEN, type ConCuentas } from './puente-cuentas.ts'

const TEXTOS = {
  es: {
    titulo: 'Cuentas', elegir: '¿Con qué va a trabajar el motor?', probados: 'Probados con una cuenta de verdad: Anthropic (Claude) y Ollama. Los demás, todavía no', comprobar: 'Comprobar', guardar: 'Guardar la cuenta',
    sinComprobar: 'Guardar sin comprobar', noVale: 'DeepSeek dice que la clave no vale (401)', saldo: 'Saldo: 12,50 USD', guardada: 'Guardada «DeepSeek».', borrar: 'Borrar',
    roto: 'No se sabe qué cuentas hay: cuentas.json tiene un error', sinSuClave: 'En este equipo no está su clave', retirado: 'Esta versión no conoce el proveedor «retirado»', noSirve: 'no se puede usar',
    sinSaldo: 'DeepSeek acepta la clave, pero dice que no hay saldo', cero: 'Saldo: 0,00 USD',
    sinAlmacen: 'Este equipo no tiene un almacén seguro de claves: la clave no se guarda.', equipo: 'Modelos del equipo', ollamaApagado: 'Ollama no está en marcha en localhost:11434',
    sinLlamada: 'Qwen (Alibaba Cloud Model Studio) no tiene una llamada que compruebe la clave sin gastar.', sinProbar: 'Sin probar con una cuenta de verdad', comprobada: 'comprobada',
    noAccount: 'con ninguna cuenta · Añadir una · tope', details: 'Más sobre el próximo agente', localModel: 'un modelo de tu equipo (Ollama, LM Studio)', stops: 'se para en el primer tope al que llegue',
  },
  en: {
    titulo: 'Accounts', elegir: 'What will the engine work with?', probados: 'Tested with a real account: Anthropic (Claude) and Ollama. The others, not yet', comprobar: 'Check', guardar: 'Save account',
    sinComprobar: 'Save unchecked', noVale: 'DeepSeek says the key is not valid (401)', saldo: 'Balance: 12.50 USD', guardada: 'Saved “DeepSeek”.', borrar: 'Delete',
    roto: 'Unknown which accounts there are: cuentas.json has an error', sinSuClave: 'Its key is not on this computer', retirado: 'This version does not know the provider “retirado”', noSirve: 'cannot be used',
    sinSaldo: 'DeepSeek accepts the key, but says there is no balance', cero: 'Balance: 0.00 USD',
    sinAlmacen: 'This computer has no secure key store: the key is not saved.', equipo: 'Models on this computer', ollamaApagado: 'Ollama is not running at localhost:11434',
    sinLlamada: 'Qwen (Alibaba Cloud Model Studio) has no call that checks the key without spending.', sinProbar: 'Not tested with a real account', comprobada: 'checked',
    noAccount: 'with no account · Add one · limit', details: 'More about the next agent', localModel: 'a model on your computer (Ollama, LM Studio)', stops: 'stops at the first limit it reaches',
  },
} as const
type Idioma = keyof typeof TEXTOS

const hoja = (page: Page) => page.locator('[data-hoja-ajustes]')
const cuentas = (page: Page) => hoja(page).locator('[data-cuentas]')

/** La página con el lanzador de pruebas, en `idioma` (el guardado manda sobre el del navegador). */
async function abrirConCuentas(page: Page, abrir: (p: Page) => Promise<unknown>, c: ConCuentas, idioma: Idioma): Promise<void> {
  ponerIdioma(idioma)
  await ponerPuenteFalso(page, { ajustes: { ajustes: { tema: 'claro', idioma }, aviso: null } })
  await ponerPuenteConCuentas(page, c)
  await abrir(page)
  await trasPrimeraImagen(page)
}

/** Que la clave no esté en el texto ni en el HTML de la página, en lo que contestó el lanzador ni en su disco. */
async function sinLaClave(page: Page, c: ConCuentas, consola: string[]): Promise<void> {
  const pagina = await page.evaluate(() => document.documentElement.outerHTML + document.body.innerText)
  for (const k of [BUENA, MALA]) {
    expect(pagina.includes(k), 'la clave en la página').toBe(false)
    expect(c.disco().includes(k), 'la clave en la carpeta de datos').toBe(false)
    expect(consola.some((l) => l.includes(k)), 'la clave en la consola').toBe(false)
    expect(JSON.stringify(c.llegado).includes(k), 'la prueba apunta lo llegado sin clave').toBe(false)
  }
}

/** Una cuenta de DeepSeek ya guardada, sin pasar por la página. Devuelve su id. */
async function guardarYa(c: ConCuentas, nombre: string): Promise<string> {
  const r = await c.lanzador.pedir({ id: 'ya', tipo: 'cuenta.guardar', nombre, proveedor: 'deepseek', modelo: 'deepseek-flash', clave: BUENA })
  if (!r.ok) throw new Error(r.error.texto)
  return (r.dato as { cuenta: { id: string } }).cuenta.id
}

/** Lo que se pida de `tipo` al lanzador se queda sin atender hasta que se suelta. */
function retener(c: ConCuentas, tipo: string): () => void {
  const pedir = c.lanzador.pedir.bind(c.lanzador)
  let soltar = () => {}
  const suelto = new Promise<void>((ok) => { soltar = ok })
  c.lanzador.pedir = async (p) => {
    if ((p as { tipo?: unknown }).tipo === tipo) await suelto
    return pedir(p)
  }
  return soltar
}

/** «+» → DeepSeek → la clave buena → «Comprobar» → «Guardar la cuenta», con la respuesta retenida. */
async function guardarRetenida(page: Page, c: ConCuentas): Promise<() => void> {
  const soltar = retener(c, 'cuenta.guardar')
  await page.locator('[data-hace="anadir-cuenta"]').click()
  await cuentas(page).locator('[data-valor="deepseek"]').click()
  await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
  await cuentas(page).locator('[data-hace="cuentas-comprobar"]').click()
  await expect(cuentas(page).locator('[data-resultado="vale"]')).toBeVisible()
  await cuentas(page).locator('[data-hace="cuentas-guardar"]').click()
  await expect.poll(() => c.llegado.filter((x) => x.tipo === 'cuenta.guardar').length).toBe(1)
  return soltar
}

test('mientras guarda no se puede cancelar ni cerrar la hoja (Esc, la cruz o fuera); al acabar, la lista y la barra la tienen', async ({ page, abrir }) => {
  const c = await lanzadorDePrueba()
  try {
    await abrirConCuentas(page, abrir, c, 'es')
    const soltar = await guardarRetenida(page, c)
    for (const que of ['cuentas-cancelar', 'cuentas-volver', 'cuentas-otro-proveedor', 'cuentas-guardar', 'cuentas-comprobar']) await expect(cuentas(page).locator(`[data-hace="${que}"]`)).toBeDisabled()
    await expect(hoja(page).locator('[data-hace="cerrar-ajustes"]')).toBeDisabled()
    await page.keyboard.press('Escape')
    await page.mouse.click(5, 5)
    await expect(cuentas(page)).toHaveAttribute('data-vista', 'formulario')
    soltar()
    await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
    await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
    await expect(page.locator('[data-quien-paga]')).toContainText('DeepSeek')
    await expect(hoja(page).locator('[data-hace="cerrar-ajustes"]')).toBeEnabled()
    await page.keyboard.press('Escape')
    await expect(hoja(page)).toHaveCount(0)
  } finally {
    await c.cerrar()
  }
})

test('si mientras guarda se va a otra sección, al acabar la barra la tiene, y la lista también al volver', async ({ page, abrir }) => {
  const c = await lanzadorDePrueba()
  try {
    await abrirConCuentas(page, abrir, c, 'es')
    const soltar = await guardarRetenida(page, c)
    await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="atajos"]').click()
    await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
    await expect(cuentas(page).locator('[data-cuentas-ninguna]')).toBeVisible()
    soltar()
    await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
    await expect(page.locator('[data-quien-paga]')).toContainText('DeepSeek')
  } finally {
    await c.cerrar()
  }
})

test('si guardar pasa del plazo no se dice «no se ha guardado»: se dice que no se sabe, se puede salir, y al llegar se ve en la lista y en la barra', async ({ page, abrir }) => {
  const c = await lanzadorDePrueba()
  try {
    await abrirConCuentas(page, abrir, c, 'en')
    const soltar = await guardarRetenida(page, c)
    const aviso = cuentas(page).locator('[data-resultado="no-se-sabe-si-guardo"]')
    await expect(aviso).toContainText('it is not known whether the account was saved', { timeout: 45_000 })
    await expect(aviso).not.toContainText('Not saved')
    await cuentas(page).locator('[data-hace="cuentas-cancelar"]').click()
    await expect(cuentas(page).locator('[data-cuentas-ninguna]')).toBeVisible()
    soltar()
    await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
    await expect(page.locator('[data-quien-paga]')).toContainText('DeepSeek')
  } finally {
    await c.cerrar()
  }
})

for (const idioma of ['en', 'es'] as const) {
  const T = TEXTOS[idioma]

  test(`(${idioma}) with no account, one short line under the box: «Add one» opens the form, and the long part is behind the (i)`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      const line = page.locator('[data-con-que="agente"]')
      const bubble = line.locator('[data-info-text]')
      await expect(line.locator('[data-problema-de-la-cuenta]')).toBeVisible()
      await expect.poll(async () => (await line.innerText()).replace(/\s+/g, ' ')).toContain(T.noAccount)
      // One line, at the usual width and at the narrowest one of the design.
      for (const width of [1920, 1100]) {
        await page.setViewportSize({ width, height: 800 })
        const { high, row } = await line.evaluate((e) => ({ high: e.getBoundingClientRect().height, row: parseFloat(getComputedStyle(e).lineHeight) }))
        expect(high, `at ${width} px wide`).toBeLessThan(row * 1.6)
      }
      // The long part is not on the page until it is asked for, and then it is read whole, inside the window.
      await expect(bubble).toBeHidden()
      await line.getByRole('button', { name: T.details }).hover()
      await expect(bubble).toBeVisible()
      await expect(bubble).toContainText(T.localModel)
      await expect(bubble).toContainText('Claude Code')
      await expect(bubble).toContainText(T.stops)
      const b = (await bubble.boundingBox())!
      expect(b.x >= 0 && b.y >= 0 && b.x + b.width <= 1100 && b.y + b.height <= 800, JSON.stringify(b)).toBe(true)
      await page.mouse.move(5, 5)
      await expect(bubble).toBeHidden()
      await line.locator('[data-hace="add-account-from-the-box"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'elegir')
      await expect(cuentas(page)).toContainText(T.elegir)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) añadir DeepSeek desde el «+»: la clave mala no se guarda, la buena sí; se ve en la lista y en la columna, y se borra`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    const consola: string[] = []
    page.on('console', (m) => consola.push(m.text()))
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      // «+» de la columna → la hoja se abre en Cuentas, eligiendo proveedor.
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'elegir')
      await expect(cuentas(page)).toContainText(T.elegir)
      await expect(cuentas(page).locator('[data-probados]')).toContainText(T.probados)
      await expect(cuentas(page).locator('[data-grupo="nube"] [data-hace="cuentas-elegir-proveedor"]')).toHaveCount(11)
      await expect(cuentas(page).locator('[data-grupo="equipo"] [data-hace="cuentas-elegir-proveedor"]')).toHaveCount(2)
      await expect(cuentas(page).locator('[data-grupo="otro"] [data-hace="cuentas-elegir-proveedor"]')).toHaveCount(1)
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados al elegir').toEqual([])

      await cuentas(page).locator('[data-valor="deepseek"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-proveedor', 'deepseek')
      await expect(cuentas(page).locator('[data-sin-probar]')).toContainText(T.sinProbar)
      const clave = cuentas(page).locator('[data-campo="clave"]')
      await expect(clave).toHaveAttribute('type', 'password')
      await expect(clave).toHaveAttribute('autocomplete', 'off')
      const guardar = cuentas(page).locator('[data-hace="cuentas-guardar"]')
      await expect(guardar).toBeDisabled()

      // La mala: no vale, y no se puede guardar.
      await clave.fill(MALA)
      // React no la copia al atributo `value` (el campo no es controlado): no está en el HTML de la página.
      expect(await clave.getAttribute('value') ?? '').toBe('')
      await cuentas(page).getByRole('button', { name: T.comprobar, exact: true }).click()
      await expect(cuentas(page).locator('[data-resultado="no-vale"]')).toContainText(T.noVale)
      await expect(guardar).toBeDisabled()
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados con la clave mala').toEqual([])
      await sinLaClave(page, c, consola)

      // La buena: vale, con su saldo; cambiar la clave quita el resultado de antes.
      await clave.fill(BUENA)
      await expect(cuentas(page).locator('[data-resultado]')).toHaveCount(0)
      await cuentas(page).getByRole('button', { name: T.comprobar, exact: true }).click()
      await expect(cuentas(page).locator('[data-resultado="vale"]')).toContainText(T.saldo)
      await expect(guardar).toBeEnabled()
      await expect(guardar).toHaveText(T.guardar)
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados con la clave buena').toEqual([])
      await guardar.click()

      // De vuelta a la lista: guardada, comprobada, y la columna la tiene (y la elige para los agentes nuevos).
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      await expect(cuentas(page).locator('[data-cuenta-guardada]')).toContainText(T.guardada)
      const fila = cuentas(page).locator('[data-cuenta]').filter({ hasText: 'DeepSeek' })
      await expect(fila).toHaveCount(1)
      await expect(fila).toContainText(T.comprobada)
      await expect(page.locator('[data-apartado="cuentas"]')).toContainText('DeepSeek')
      const guardadas = c.llegado.filter((x) => x.tipo === 'cuenta.guardar')
      expect(guardadas).toEqual([expect.objectContaining({ nombre: 'DeepSeek', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: 'CLAVE' })])
      expect(c.disco()).toContain('"proveedor": "deepseek"')
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados en la lista').toEqual([])
      await sinLaClave(page, c, consola)

      // Borrar: pregunta en la fila, «No» no borra, «Borrar» sí; la columna deja de tenerla.
      await fila.locator('[data-hace="cuentas-borrar"]').click()
      await fila.locator('[data-hace="cuentas-borrar-no"]').click()
      await expect(fila).toHaveCount(1)
      await fila.locator('[data-hace="cuentas-borrar"]').click()
      await fila.locator('[data-hace="cuentas-borrar-si"]').click()
      await expect(cuentas(page).locator('[data-cuenta]').filter({ hasText: 'DeepSeek' })).toHaveCount(0)
      await expect(page.locator('[data-apartado="cuentas"]')).not.toContainText('DeepSeek')
      expect(c.disco()).not.toContain('"proveedor": "deepseek"')
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) con cuentas.json roto se dice arriba, y también antes de escribir otra clave: no «ninguna»; arreglado, vuelven`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      await guardarYa(c, 'Una')
      const ruta = join(c.datos, 'cuentas.json')
      const entero = readFileSync(ruta, 'utf8')
      writeFileSync(ruta, entero.slice(0, 60))
      await abrirConCuentas(page, abrir, c, idioma)
      await expect(page.locator('[data-apartado="cuentas"]')).toContainText('cuentas.json')
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await expect(cuentas(page).locator('[data-cuentas-no-se-sabe]')).toContainText(T.roto)
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados al elegir').toEqual([])
      await cuentas(page).locator('[data-hace="cuentas-volver"]').click()
      await expect(cuentas(page).locator('[data-cuentas-no-se-sabe]')).toContainText(T.roto)
      await expect(cuentas(page).locator('[data-cuentas-ninguna]')).toHaveCount(0)
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados en la lista').toEqual([])
      expect(readFileSync(ruta, 'utf8')).toBe(entero.slice(0, 60))
      writeFileSync(ruta, entero)
      await cuentas(page).locator('[data-hace="cuentas-reintentar"]').click()
      await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
      await expect(cuentas(page).locator('[data-cuentas-no-se-sabe]')).toHaveCount(0)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) una cuenta sin su clave y otra de un proveedor retirado se ven con su motivo, no se eligen solas y se borran`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      const [sinClave, retirada] = [await guardarYa(c, 'Sin clave'), await guardarYa(c, 'Retirada')]
      await guardarYa(c, 'Buena')
      rmSync(join(c.datos, 'claves', `${sinClave}.bin`))
      const ruta = join(c.datos, 'cuentas.json')
      const j = JSON.parse(readFileSync(ruta, 'utf8')) as { cuentas: { id: string; proveedor: string }[] }
      j.cuentas.find((x) => x.id === retirada)!.proveedor = 'retirado'
      writeFileSync(ruta, JSON.stringify(j))
      await abrirConCuentas(page, abrir, c, idioma)
      await expect(page.locator('[data-quien-paga]')).toContainText('Buena')
      await page.locator('[data-hace="abrir-ajustes"]').click()
      await hoja(page).locator('[data-hace="seccion-ajustes"][data-seccion="cuentas"]').click()
      const fila = (id: string) => cuentas(page).locator(`[data-cuenta="${id}"]`)
      await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(3)
      await expect(fila(sinClave)).toContainText(T.sinSuClave)
      await expect(fila(retirada)).toContainText(T.retirado)
      for (const id of [sinClave, retirada]) {
        await expect(fila(id)).toContainText(T.noSirve)
        await expect(fila(id)).not.toContainText(T.comprobada)
      }
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados en la lista').toEqual([])
      for (const id of [sinClave, retirada]) {
        await fila(id).locator('[data-hace="cuentas-borrar"]').click()
        await fila(id).locator('[data-hace="cuentas-borrar-si"]').click()
        await expect(fila(id)).toHaveCount(0)
      }
      await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
      expect(readdirSync(join(c.datos, 'claves'))).toHaveLength(1)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) una clave buena sin saldo sale en ámbar, no con la marca de «bien», y se puede guardar`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba({ saldo: '0.00' })
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await cuentas(page).locator('[data-valor="deepseek"]').click()
      await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
      await cuentas(page).locator('[data-hace="cuentas-comprobar"]').click()
      const caja = cuentas(page).locator('[data-resultado="sin-saldo"]')
      await expect(caja).toContainText(T.sinSaldo)
      await expect(caja).toContainText(T.cero)
      await expect(caja).toHaveClass(/resultado--mirar/)
      await expect(cuentas(page).locator('[data-resultado="vale"]')).toHaveCount(0)
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados sin saldo').toEqual([])
      await cuentas(page).locator('[data-hace="cuentas-guardar"]').click()
      await expect(cuentas(page).locator('[data-cuenta]')).toHaveCount(1)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) la clave se borra al cancelar y al volver; Qwen (sin llamada) pide el espacio de trabajo y se guarda sin comprobar`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await cuentas(page).locator('[data-valor="deepseek"]').click()
      await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
      await cuentas(page).locator('[data-hace="cuentas-cancelar"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      await cuentas(page).locator('[data-hace="cuentas-anadir"]').click()
      await cuentas(page).locator('[data-valor="deepseek"]').click()
      await expect(cuentas(page).locator('[data-campo="clave"]')).toHaveValue('')
      await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
      await cuentas(page).locator('[data-hace="cuentas-otro-proveedor"]').click()
      await cuentas(page).locator('[data-valor="qwen"]').click()
      await expect(cuentas(page).locator('[data-campo="clave"]')).toHaveValue('')

      // Qwen: sin «Comprobar»; lo dice, y el botón es «Guardar sin comprobar». El espacio, solo en los de pago por uso.
      await expect(cuentas(page).locator('[data-hace="cuentas-comprobar"]')).toHaveCount(0)
      await expect(cuentas(page).locator('[data-resultado="sin-llamada"]')).toContainText(T.sinLlamada)
      await expect(cuentas(page).locator('[data-campo="espacio"]')).toBeVisible()
      await cuentas(page).locator('[data-campo="acceso"]').selectOption('token_plan')
      await expect(cuentas(page).locator('[data-campo="espacio"]')).toHaveCount(0)
      await cuentas(page).locator('[data-campo="acceso"]').selectOption('singapur')
      await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
      const guardar = cuentas(page).locator('[data-hace="cuentas-guardar"]')
      await expect(guardar).toHaveText(T.sinComprobar)
      await guardar.click()
      // Sin el espacio no se manda: se dice en su campo.
      await expect(cuentas(page).locator('[data-mal]')).toHaveCount(1)
      expect(c.llegado.filter((x) => x.tipo === 'cuenta.guardar')).toEqual([])
      await cuentas(page).locator('[data-campo="espacio"]').fill('ws-prueba-01')
      await guardar.click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      expect(c.llegado.filter((x) => x.tipo === 'cuenta.guardar')).toEqual([
        expect.objectContaining({ proveedor: 'qwen', clave: 'CLAVE', opciones: { acceso: 'singapur', espacio: 'ws-prueba-01' } }),
      ])
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados').toEqual([])
      expect(c.disco().includes(BUENA)).toBe(false)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) Ollama: «Modelos del equipo» desde la columna, elegir un modelo en su tabla y guardarlo; apagado, lo dice`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="modelos-del-equipo"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      const equipo = cuentas(page).locator('[data-bloque="cuentas-equipo"]')
      await expect(equipo).toContainText(T.equipo)
      await expect(equipo.locator('[data-equipo="ollama"] [data-modelo-local]')).toHaveCount(3)
      await expect(equipo.locator('[data-equipo="lmstudio"] [data-equipo-texto]')).toBeVisible()
      await expect(equipo).toBeInViewport()
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados en Modelos del equipo').toEqual([])

      await cuentas(page).locator('[data-hace="cuentas-anadir"]').click()
      await cuentas(page).locator('[data-valor="ollama"]').click()
      await expect(cuentas(page).locator('[data-resultado="local-en-marcha"]')).toBeVisible()
      await expect(cuentas(page).locator('[data-campo="clave"]')).toHaveCount(0)
      await cuentas(page).locator('[data-modelo-local="qwen3-coder:30b"]').click()
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados en el formulario de Ollama').toEqual([])
      await cuentas(page).locator('[data-hace="cuentas-guardar"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      expect(c.llegado.filter((x) => x.tipo === 'cuenta.guardar')).toEqual([expect.objectContaining({ proveedor: 'ollama', modelo: 'qwen3-coder:30b' })])
      await expect(cuentas(page).locator('[data-cuenta]').filter({ hasText: 'qwen3-coder:30b' })).toHaveCount(1)
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) Ollama apagado y sin almacén seguro: se dice qué pasa y qué hacer, y no se guarda nada`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba({ cifrador: SIN_ALMACEN, ollama: false })
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="anadir-cuenta"]').click()
      await cuentas(page).locator('[data-valor="ollama"]').click()
      await expect(cuentas(page).locator('[data-resultado="local-apagado"]')).toContainText(T.ollamaApagado)
      await expect(cuentas(page).locator('[data-resultado="local-apagado"]')).toContainText('ollama serve')
      await expect(cuentas(page).locator('[data-hace="cuentas-guardar"]')).toBeDisabled()
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados con Ollama apagado').toEqual([])

      await cuentas(page).locator('[data-hace="cuentas-otro-proveedor"]').click()
      await cuentas(page).locator('[data-valor="deepseek"]').click()
      await cuentas(page).locator('[data-campo="clave"]').fill(BUENA)
      await cuentas(page).getByRole('button', { name: T.comprobar, exact: true }).click()
      await expect(cuentas(page).locator('[data-resultado="vale"]')).toBeVisible()
      await cuentas(page).locator('[data-hace="cuentas-guardar"]').click()
      await expect(cuentas(page).locator('[data-resultado="sin-almacen"]')).toContainText(T.sinAlmacen)
      await expect(cuentas(page).locator('[data-hace="cuentas-guardar"]')).toBeDisabled()
      expect(await cortados(page, '[data-cuentas]'), 'textos cortados sin almacén').toEqual([])
      expect(c.disco().includes(BUENA)).toBe(false)
      expect(c.disco()).not.toContain('"proveedor": "deepseek"')
    } finally {
      await c.cerrar()
    }
  })
}

// ---------------------------------------------------------------- the NVIDIA Nemotron models

const NEMOTRON_TEXTS = {
  es: {
    entry: `${NEMOTRON.models.length} modelos abiertos, de`, title: 'Modelos NVIDIA Nemotron', untried: 'no se ha probado con ninguno', memory: /Este equipo: 8 GB de memoria gráfica \(NVIDIA Test Card\), .* de memoria principal\./, unknownMemory: 'memoria gráfica desconocida',
    onlyMain: 'solo con la memoria principal', slower: 'Más grande que tu tarjeta gráfica: una parte correría desde la memoria principal', larger: 'Más grande que tu tarjeta gráfica', all: 'Más grande que la memoria de este equipo', main: 'Más grande que la memoria principal de este equipo',
    copied: 'Copiado', mine: 'En tu Ollama', back: 'Cuentas', backToAdd: 'Añadir cuenta', trademark: 'NVIDIA y Nemotron son marcas de NVIDIA Corporation. TALOS no está afiliado a NVIDIA ni cuenta con su respaldo.',
  },
  en: {
    entry: `${NEMOTRON.models.length} open models, from`, title: 'NVIDIA Nemotron models', untried: 'has not been tried with any', memory: /This computer: 8 GB of graphics memory \(NVIDIA Test Card\), .* of main memory\./, unknownMemory: 'graphics memory unknown',
    onlyMain: 'only with the main memory', slower: 'Larger than your graphics card: part of it would run from main memory, much slower', larger: 'Larger than your graphics card', all: "Larger than this computer's memory", main: "Larger than this computer's main memory",
    copied: 'Copied', mine: 'In your Ollama', back: 'Accounts', backToAdd: 'Add account', trademark: 'NVIDIA and Nemotron are trademarks of NVIDIA Corporation. TALOS is not affiliated with or endorsed by NVIDIA.',
  },
} as const
const WITH_OLLAMA = NEMOTRON.models.find((m) => m.ollama !== null)!
const LARGEST = NEMOTRON.models.at(-1)!
const model = (page: Page, id: string) => cuentas(page).locator(`[data-nemotron-model="${id}"]`)
const detail = (page: Page, id: string) => cuentas(page).locator(`[data-nemotron-detail="${id}"]`)

for (const idioma of ['en', 'es'] as const) {
  const T = NEMOTRON_TEXTS[idioma]

  test(`(${idioma}) Nemotron: from the list, the models with what is known, one detail, copy, «Add with Ollama» takes to its form with that model`, async ({ page, abrir, context }) => {
    const c = await lanzadorDePrueba({ graphics: 'NVIDIA Test Card, 8192\n', tags: [WITH_OLLAMA.ollama!.tag] })
    try {
      await context.grantPermissions(['clipboard-read'])
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="modelos-del-equipo"]').click()
      const entry = cuentas(page).locator('[data-bloque="cuentas-equipo"] [data-nemotron-entry]')
      await expect(entry).toContainText(T.entry)
      expect(c.llegado.filter((x) => x.tipo === 'equipo.memoria'), 'the memory is only looked at in the view').toEqual([])
      await entry.locator('[data-hace="cuentas-nemotron"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'nemotron')
      await expect(cuentas(page).locator('h1')).toHaveText(T.title)
      await expect(cuentas(page).locator('[data-nemotron-tried]')).toContainText(T.untried)
      await expect(cuentas(page).locator('[data-nemotron-memory="known"]')).toHaveText(T.memory)
      await expect(cuentas(page).locator('[data-nemotron-model]')).toHaveCount(NEMOTRON.models.length)
      await expect(cuentas(page).locator('[data-nemotron-trademark]')).toHaveText(T.trademark)
      // The one that is in Ollama, and only that one.
      await expect(cuentas(page).locator('[data-nemotron-in-ollama]')).toHaveCount(1)
      await expect(model(page, WITH_OLLAMA.id)).toContainText(T.mine)
      // Each one with its notice, or without it, by its size; no button is off.
      const graphics = 8192 * 1024 * 1024
      const ram = totalmem()
      for (const m of NEMOTRON.models) {
        const bytes = m.download.gb * 1e9
        const notice = cuentas(page).locator(`[data-nemotron-model="${m.id}"] + [data-nemotron-larger]`)
        if (bytes > graphics + ram) await expect(notice).toHaveText(T.all)
        // The rest runs from main memory only when what is compared is Ollama's or llama.cpp's.
        else if (bytes > graphics && [m.ollama, m.llama_cpp].some((w) => w?.gb === m.download.gb)) await expect(notice).toContainText(T.slower)
        else if (bytes > graphics) {
          await expect(notice).toHaveAttribute('data-nemotron-larger', 'onlyGraphics')
          await expect(notice).not.toContainText(T.slower)
        }
        else await expect(notice).toHaveCount(0)
        await expect(model(page, m.id).locator('[data-hace="nemotron-how"]')).toBeEnabled()
      }

      // At the end of the list, the headings are still there, over the rows and with none of them above.
      await cuentas(page).locator('[data-nemotron-trademark]').scrollIntoViewIfNeeded()
      const heading = cuentas(page).locator('[data-nemotron-table] th').first()
      await expect(heading).toBeInViewport()
      expect(await heading.evaluate((th) => Math.abs(th.getBoundingClientRect().top - th.closest('.hoja-cuerpo')!.getBoundingClientRect().top))).toBeLessThan(1.5)
      expect(await heading.evaluate((th) => { const b = th.getBoundingClientRect(); return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2) === th })).toBe(true)

      // In the detail, each way with the notice of its own size: here the smallest is not larger than the card, and vLLM's is.
      const e2b = NEMOTRON.models.find((m) => m.id === 'nemotron-3.5-bolt-e2b')!
      expect([e2b.download.gb * 1e9 < graphics, e2b.vllm!.gb * 1e9 > graphics]).toEqual([true, true])
      await model(page, e2b.id).locator('[data-hace="nemotron-how"]').click()
      await expect(detail(page, e2b.id).locator('[data-nemotron-way-larger]')).toHaveCount(1)
      await expect(detail(page, e2b.id).locator('[data-nemotron-way="vllm"] [data-nemotron-way-larger]')).toHaveText(T.larger)
      await model(page, e2b.id).locator('[data-hace="nemotron-how"]').click()
      // A smaller one that NVIDIA publishes without a command is not kept quiet.
      const elastic = NEMOTRON.models.find((m) => m.vllm.smaller !== null)!
      await expect(cuentas(page).locator('[data-nemotron-smaller]')).toHaveCount(1)
      await expect(model(page, elastic.id).locator('[data-nemotron-smaller]')).toContainText(elastic.vllm.smaller!.format)

      const how = model(page, WITH_OLLAMA.id).locator('[data-hace="nemotron-how"]')
      await expect(how).toHaveAttribute('aria-expanded', 'false')
      await how.click()
      await expect(how).toHaveAttribute('aria-expanded', 'true')
      const d = detail(page, WITH_OLLAMA.id)
      const copy = d.locator('[data-nemotron-way="ollama"] [data-hace="nemotron-copy"]')
      await copy.click()
      await expect(copy).toHaveText(T.copied)
      expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(`ollama pull ${WITH_OLLAMA.ollama!.tag}`)
      await expect(d.locator('[data-nemotron-way="license"]')).toContainText(WITH_OLLAMA.license.url)
      await expect(d.locator('a')).toHaveCount(0)
      await how.click()
      await expect(d).toHaveCount(0)

      await how.click()
      await d.locator('[data-hace="nemotron-add"][data-valor="ollama"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-proveedor', 'ollama')
      await expect(cuentas(page).locator(`[data-modelo-local="${WITH_OLLAMA.ollama!.tag}"] input`)).toBeChecked()
      await expect(cuentas(page).locator('[data-hace="cuentas-guardar"]')).toBeEnabled()
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) Nemotron: «Add with Ollama» for a model that is not downloaded says so, and no other is chosen in its place`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba()
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="modelos-del-equipo"]').click()
      await cuentas(page).locator('[data-hace="cuentas-nemotron"]').click()
      await model(page, WITH_OLLAMA.id).locator('[data-hace="nemotron-how"]').click()
      await detail(page, WITH_OLLAMA.id).locator('[data-hace="nemotron-add"][data-valor="ollama"]').click()
      await expect(cuentas(page).locator('[data-resultado="local-missing"]')).toContainText(WITH_OLLAMA.ollama!.tag)
      await expect(cuentas(page).locator('[data-modelo-local]').first()).toBeVisible()
      await expect(cuentas(page).locator('[data-modelo-local] input:checked')).toHaveCount(0)
      await expect(cuentas(page).locator('[data-hace="cuentas-guardar"]')).toBeDisabled()
      expect(await cortados(page, '[data-cuentas]')).toEqual([])
      await cuentas(page).locator('[data-modelo-local] input').first().check()
      await expect(cuentas(page).locator('[data-resultado="local-missing"]')).toHaveCount(0)
      await expect(cuentas(page).locator('[data-hace="cuentas-guardar"]')).toBeEnabled()
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) Nemotron: with the keyboard from «Add an account», and back to where it came from; the largest one can be added too`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba({ ollama: false })
    try {
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="anadir-cuenta"]').click()
      const enter = cuentas(page).locator('[data-hace="cuentas-nemotron"]')
      await enter.focus()
      await page.keyboard.press('Enter')
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'nemotron')
      // No `nvidia-smi`: unknown, and it says with what it compares.
      await expect(cuentas(page).locator('[data-nemotron-memory="known"]')).toContainText(T.unknownMemory)
      await expect(cuentas(page).locator('[data-nemotron-memory="known"]')).toContainText(T.onlyMain)
      await expect(cuentas(page).locator('[data-nemotron-larger]:not([data-nemotron-larger="knownMain"])')).toHaveCount(0)
      if (LARGEST.download.gb * 1e9 > totalmem()) await expect(cuentas(page).locator(`[data-nemotron-model="${LARGEST.id}"] + [data-nemotron-larger]`)).toHaveText(T.main)
      const back = cuentas(page).locator('[data-hace="nemotron-volver"]')
      await expect(back).toBeFocused()
      await expect(back).toHaveText(T.backToAdd)
      await page.keyboard.press('Tab')
      const first = model(page, NEMOTRON.models[0]!.id).locator('[data-hace="nemotron-how"]')
      await expect(first).toBeFocused()
      await page.keyboard.press('Space')
      await expect(first).toHaveAttribute('aria-expanded', 'true')
      await page.keyboard.press('Tab')
      expect(await detail(page, NEMOTRON.models[0]!.id).evaluate((e) => e.contains(document.activeElement)), 'the detail comes right after its button').toBe(true)
      await back.focus()
      await page.keyboard.press('Enter')
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'elegir')
      await expect(enter).toBeFocused()

      // The largest one, which does not fit here: its button takes to the form all the same.
      await page.keyboard.press('Enter')
      await model(page, LARGEST.id).locator('[data-hace="nemotron-how"]').click()
      await detail(page, LARGEST.id).locator('[data-hace="nemotron-add"][data-valor="compatible"]').click()
      await expect(cuentas(page)).toHaveAttribute('data-proveedor', 'compatible')
      await cuentas(page).locator('[data-hace="cuentas-cancelar"]').click()
      await cuentas(page).locator('[data-hace="cuentas-nemotron"]').click()
      await expect(back).toHaveText(T.back)
      await back.click()
      await expect(cuentas(page)).toHaveAttribute('data-vista', 'lista')
      await expect(cuentas(page).locator('[data-hace="cuentas-nemotron"]')).toBeFocused()
    } finally {
      await c.cerrar()
    }
  })

  test(`(${idioma}) Nemotron: nothing is cut in the narrowest window, with every detail open, also with large letters`, async ({ page, abrir }) => {
    const c = await lanzadorDePrueba({ graphics: 'NVIDIA Test Card, 8192\nNVIDIA Test Card With A Much Longer Name Laptop GPU, 24576\n', tags: NEMOTRON.models.flatMap((m) => (m.ollama ? [m.ollama.tag] : [])) })
    try {
      await page.setViewportSize({ width: 1100, height: 640 })
      await abrirConCuentas(page, abrir, c, idioma)
      await page.locator('[data-hace="modelos-del-equipo"]').click()
      expect(await cortados(page, '[data-cuentas]'), 'the row of the list').toEqual([])
      await cuentas(page).locator('[data-hace="cuentas-nemotron"]').click()
      await expect(cuentas(page).locator('[data-nemotron-memory="known"]')).toBeVisible()
      for (const m of NEMOTRON.models) await model(page, m.id).locator('[data-hace="nemotron-how"]').click()
      await expect(cuentas(page).locator('[data-nemotron-detail]')).toHaveCount(NEMOTRON.models.length)
      for (const letter of ['normal', 'grande']) {
        await page.evaluate((l) => document.documentElement.setAttribute('data-letra', l), letter)
        expect(await cortados(page, '[data-cuentas]'), `letter ${letter}`).toEqual([])
      }
    } finally {
      await c.cerrar()
    }
  })
}
