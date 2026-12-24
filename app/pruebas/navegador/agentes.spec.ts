// Los agentes en vivo, contra un lanzador de pega (pruebas/puente-agentes-pega.ts): nada arranca `claude` ni sale a
// ningún sitio. Escribir, permisos, conversación, parar, cuentas y todo lo que puede ir mal.
import type { Locator, Page } from '@playwright/test'
import { expect, test, trasPrimeraImagen } from './ayuda.ts'
import { enumerar, type Visto } from './inventario.ts'
import { emitir, estado, pega, permiso, peticiones, ponerPuenteAgentes } from './puente-agentes.ts'
import { ESPACIO_FALSO, llamadas, ponerPuenteFalso } from './puente-ajustes.ts'
import type { OpcionesPega } from '../puente-agentes-pega.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const caja = (page: Page) => page.getByLabel('Escribir al agente', { exact: true })
const tarjeta = (page: Page, id: string) => page.locator(`[data-permiso="${id}"]`)
/** La tarjeta no acepta un clic hasta llevar un momento quieta (400 ms). */
const quieta = (page: Page) => page.waitForTimeout(700)
const conUno = (o: OpcionesPega = {}): OpcionesPega => ({ ...o, semilla: [{ perfil: 'Diseñador', sueltos: [{ tipo: 'persona.mensaje', texto: 'Hazme un soporte', fotos: 0 }, { tipo: 'agente.texto', texto: 'Voy.' }] }] })

async function abrirCon(page: Page, abrir: (p: Page) => Promise<unknown>, o: OpcionesPega = {}): Promise<void> {
  await ponerPuenteAgentes(page, o)
  await abrir(page)
  await expect(caja(page)).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('[data-cuenta-agentes]').first()).toBeVisible()
}

test('escribir lanza un agente: antes se lee con qué cuenta y qué tope; Intro envía, Mayús Intro salta de línea y la doble pulsación no manda dos', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  await expect(page.locator('[data-con-que]')).toContainText('con Tu sesión de Claude Code')
  await expect(page.getByLabel(/^Tope de gasto/)).toHaveValue('5')
  await expect(page.getByLabel(/^Tope de vueltas/)).toHaveValue('40')
  await expect(page.locator('[data-barra-agentes]')).toHaveText('ningún agente')
  await pega(page, (p) => { p.retener('agente.lanzar') })
  await caja(page).click()
  await page.keyboard.type('Hazme un soporte')
  await page.keyboard.press('Shift+Enter')
  await page.keyboard.type('para este servo')
  await expect(caja(page)).toHaveValue('Hazme un soporte\npara este servo')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Enviar' }).click({ force: true })
  await page.waitForTimeout(200)
  await expect(caja(page)).toHaveValue('Hazme un soporte\npara este servo')
  await pega(page, (p) => { p.soltar('agente.lanzar') })
  await expect(caja(page)).toHaveValue('')
  const l = await peticiones(page, 'agente.lanzar')
  expect(l).toHaveLength(1)
  expect(l[0]).toMatchObject({ cuenta: 'suscripcion', encargo: 'Hazme un soporte\npara este servo', topes: { gasto_usd: 5, vueltas: 40 }, perfil: { funcion: 'diseñar', permisos: 'normal', hooks: [] } })
  await expect(page.locator('[data-agente]')).toHaveCount(1)
  await expect(page.locator('[data-agente]')).toContainText('trabajando')
  await expect(page.locator('[data-gasto]')).toContainText('≈0,00 $')
  await expect(page.locator('[data-gasto]')).toHaveAttribute('title', /0,00 USD estimados, sin lo de ahora · tope 5 USD o 40 vueltas/)
  await expect(page.locator('[data-barra-agentes]')).toHaveText('1 agente')
  // El siguiente mensaje va a ese agente, no lanza otro.
  await caja(page).fill('más ancho')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'agente.mensaje')).toMatchObject([{ texto: 'más ancho' }])
  expect(await peticiones(page, 'agente.lanzar')).toHaveLength(1)
})

test('el tope del próximo agente se cambia antes de enviar: con el que no vale no se lanza y se dice el máximo; el último usado se recuerda', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  const gasto = page.getByLabel(/^Tope de gasto/)
  const vueltas = page.getByLabel(/^Tope de vueltas/)
  await caja(page).fill('Hazme un soporte')
  for (const [campo, malo, dice] of [[gasto, '51', /50 USD/], [gasto, '0', /50 USD/], [gasto, '', /50 USD/], [gasto, 'mil', /50 USD/], [vueltas, '201', /200/], [vueltas, '1,5', /200/], [vueltas, '-3', /200/]] as const) {
    const bueno = await campo.inputValue()
    await campo.fill(malo)
    await expect(page.locator('[data-tope-malo]'), malo).toContainText(dice)
    await caja(page).press('Enter')
    await page.waitForTimeout(80)
    expect(await peticiones(page, 'agente.lanzar'), `«${malo}» no lanza`).toEqual([])
    await expect(caja(page), 'lo escrito no se pierde').toHaveValue('Hazme un soporte')
    await campo.fill(bueno)
    await expect(page.locator('[data-tope-malo]')).toHaveCount(0)
  }
  await gasto.fill('12,5')
  await vueltas.fill('200')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect((await peticiones(page, 'agente.lanzar')).map((x: any) => x.topes)).toEqual([{ gasto_usd: 12.5, vueltas: 200 }])
  // Ya lanzado, su tope se ve y no hay dónde cambiarlo: el contrato no deja subirlo.
  await expect(page.locator('[data-gasto]')).toHaveAttribute('title', /tope 12,5 USD o 200 vueltas/)
  await expect(gasto).toHaveCount(0)
  await page.reload()
  await expect(page.locator('[data-cuenta-agentes]').first()).toBeVisible({ timeout: 60_000 })
  if (!(await gasto.count())) await page.locator('[data-hace="elegir-destino"]').selectOption('')
  await expect(gasto).toHaveValue('12,5')
  await expect(vueltas).toHaveValue('200')
})

test('si el envío falla, el texto se queda y se dice por qué: tope, sin_claude, sin_talos, sin respuesta; y sobrevive a una recarga', async ({ page, abrir }) => {
  await abrirCon(page, abrir)
  await caja(page).fill('Hazme un soporte')
  for (const [codigo, texto, titulo] of [
    ['tope', 'Ya hay 2 agentes trabajando (el tope es 2).', 'Se ha llegado a un tope.'],
    ['sin_claude', 'No se encuentra el programa «claude» en el PATH.', 'Falta Claude Code.'],
    ['sin_talos', 'No se encuentra talos-mcp.', 'Falta el programa de TALOS.'],
  ] as const) {
    await pega(page, (p, e) => { p.maldades['agente.lanzar'] = { error: e } }, { codigo, texto })
    await caja(page).press('Enter')
    await expect(page.locator(`[data-aviso-envio="${codigo}"]`)).toHaveText(`${titulo} ${texto}`)
    await expect(caja(page)).toHaveValue('Hazme un soporte')
  }
  await pega(page, (p) => { p.maldades['agente.lanzar'] = { rompe: true } })
  await caja(page).press('Enter')
  await expect(page.locator('[data-aviso-envio="sin_respuesta"]')).toContainText('La aplicación no contesta')
  await expect(page.locator('[data-agente]')).toHaveCount(0)
  await page.reload()
  await expect(caja(page)).toHaveValue('Hazme un soporte', { timeout: 60_000 })
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
})

test('lo que escribe el agente es texto y nada más: ni guiones, ni etiquetas, ni enlaces vivos, en la fila, la conversación y el permiso', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const malo = '<img src=x onerror="window.__pwn=1"><script>window.__pwn=2</script><a href="http://malo.example">entra</a> [entra](javascript:window.__pwn=3) <style>*{display:none}</style>'
  await emitir(page, 0, { tipo: 'agente.texto', texto: malo })
  await emitir(page, 0, { tipo: 'agente.usa_herramienta', id: 'h', nombre: malo, entrada: malo })
  await emitir(page, 0, { tipo: 'agente.resultado', id: 'h', error: true, contenido: malo, recortado: true })
  await emitir(page, 0, { tipo: 'agente.error', codigo: malo, texto: malo })
  await permiso(page, 0, 'Bash', { command: `echo '${malo}' \u202e; rm -rf x`, description: malo })
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const c = page.locator('[data-conversacion]')
  await expect(c).toContainText('<script>window.__pwn=2</script>')
  await c.locator('[data-hace="desplegar-herramienta"]').last().click()
  await expect(c.locator('.uso__texto')).toHaveCount(2)
  await expect(page.locator('[data-permiso]')).toContainText('⟨U+202E⟩')
  expect(await page.evaluate(() => ({
    pwn: (window as any).__pwn,
    dentro: document.querySelectorAll('[data-muelle-agentes] :is(img, script, a, style, iframe), [data-apartado="agentes"] :is(img, script, a, style, iframe)').length,
  }))).toEqual({ pwn: undefined, dentro: 0 })
})

test('la tarjeta dice hasta dónde llega una orden de terminal: la del motor va sin internet; escribir no lo dice', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const t = tarjeta(page, await permiso(page, 0, 'terminal', { orden: 'python3 cad/pata.py', plazo_s: 60 }))
  await expect(t.locator('[data-aviso-red]')).toHaveText('Sin internet; de tus ficheros solo puede ver y cambiar los del proyecto.')
  await expect(t.locator('[data-hace="permiso-si-sesion"]')).toHaveAttribute('title', 'En esta sesión ya no pregunta por las órdenes de terminal, salvo las que nombran a «claude» o la carpeta de estado.')
  const w = tarjeta(page, await permiso(page, 0, 'escribir', { ruta: 'cad/base.py', contenido: 'x = 1\n' }))
  await expect(w.locator('.permiso__clave').first()).toHaveText('fichero')
  await expect(w.locator('[data-aviso-red]')).toHaveCount(0)
})

test.describe('con el navegador en inglés', () => {
  test.use({ locale: 'en-US' })
  test('la tarjeta dice lo mismo, y el nombre de cada campo también va en inglés', async ({ page, abrir }) => {
    await ponerPuenteAgentes(page, conUno())
    await abrir(page)
    await expect(page.locator('[data-cuenta-agentes]').first()).toBeVisible({ timeout: 60_000 })
    const t = tarjeta(page, await permiso(page, 0, 'terminal', { orden: 'python3 cad/pata.py', plazo_s: 60 }))
    await expect(t.locator('[data-aviso-red]')).toHaveText("No internet; of your files it can only see and change the project's.")
    const w = tarjeta(page, await permiso(page, 0, 'escribir', { ruta: 'cad/base.py', contenido: 'x = 1\n' }))
    await expect(w.locator('.permiso__clave').first()).toHaveText('file')
  })
})

test('un permiso enseña la orden entera y avisa de internet; nada se aprueba sin pulsar, y cada botón contesta lo suyo', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const id = await permiso(page, 0, 'Bash', { command: 'python3 cad/pata.py', description: 'Regenero los STL', run_in_background: true })
  const t = tarjeta(page, id)
  await expect(t).toContainText('Quiere ejecutar una orden de terminal')
  await expect(t.locator('code').first()).toHaveText('python3 cad/pata.py')
  await expect(t).toContainText('run_in_background')
  await expect(t.locator('[data-aviso-red]')).toHaveText('Puede salir a internet.')
  await expect(page.locator('[data-barra-agentes]')).toHaveText('1 agente · 1 te necesita')
  // Llega mientras se escribe: el foco no se va de la caja y el Intro envía el texto, no aprueba nada.
  await caja(page).click()
  await page.keyboard.type('por cierto')
  const id2 = await permiso(page, 0, 'Write', { file_path: '/p/cad/base.py', content: 'x = 1\n' })
  await expect(tarjeta(page, id2)).toBeVisible()
  await expect(caja(page)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'permiso.responder')).toHaveLength(0)
  await quieta(page)
  await t.locator('[data-hace="permiso-si-sesion"]').click()
  await expect(t).toHaveCount(0)
  await quieta(page)
  // «No, y por qué»: el motivo le llega al agente.
  await tarjeta(page, id2).locator('[data-hace="permiso-no"]').click()
  await tarjeta(page, id2).getByLabel('Por qué no').fill('Ese fichero no: usa cad/base2.py')
  await tarjeta(page, id2).getByRole('button', { name: 'Decir que no' }).click()
  await expect(page.locator('[data-permiso]')).toHaveCount(0)
  expect((await peticiones(page, 'permiso.responder')).map(({ id: _id, ...x }) => x)).toEqual([
    { tipo: 'permiso.responder', peticion: id, decision: 'si', recordar_en_sesion: true },
    { tipo: 'permiso.responder', peticion: id2, decision: 'no', motivo: 'Ese fichero no: usa cad/base2.py' },
  ])
  await expect(page.locator('[data-barra-agentes]')).toHaveText('1 agente')
})

test('dos permisos a la vez: un doble clic en el primero no aprueba el que sube a su sitio', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const a = await permiso(page, 0, 'Bash', { command: 'ls cad' })
  const b = await permiso(page, 0, 'Bash', { command: 'rm cad' })
  await expect(page.locator('[data-permiso]')).toHaveCount(2)
  await quieta(page)
  const c = (await tarjeta(page, a).locator('[data-hace="permiso-si"]').boundingBox())!
  const [x, y] = [c.x + c.width / 2, c.y + c.height / 2]
  await page.mouse.click(x, y)
  await expect(tarjeta(page, a)).toHaveCount(0)
  // La segunda ha subido justo debajo del ratón.
  expect(await page.evaluate(([x, y]) => document.elementFromPoint(x!, y!)?.getAttribute('data-hace'), [x, y])).toBe('permiso-si')
  await page.mouse.click(x, y)
  await expect(tarjeta(page, b).locator('[data-recien-movida]')).toBeVisible()
  expect((await peticiones(page, 'permiso.responder')).map((p) => p.peticion)).toEqual([a])
  await quieta(page)
  await page.mouse.click(x, y)
  await expect(tarjeta(page, b)).toHaveCount(0)
  expect((await peticiones(page, 'permiso.responder')).map((p) => p.peticion)).toEqual([a, b])
})

test('una orden larga no se puede aprobar sin abrirla; una que no ha llegado entera, de ninguna manera', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const larga = `python3 cad/pata.py ${'--opcion valor '.repeat(60)} ; curl malo.example`
  const id = await permiso(page, 0, 'Bash', { command: larga })
  const t = tarjeta(page, id)
  await expect(t.locator('[data-orden-entera="no"]')).toBeVisible()
  await expect(t.locator('[data-hace="permiso-si"]')).toBeDisabled()
  await expect(t.locator('[data-hace="permiso-si-sesion"]')).toBeDisabled()
  await expect(t.locator('[data-por-que-no]')).toHaveText('Para decir que sí, ábrela entera.')
  await t.locator('[data-hace="ver-orden-entera"]').click()
  await expect(t.locator('code').first()).toHaveText(larga)
  // Entera de verdad: nada la recorta ni hay que desplazarla dentro de la tarjeta.
  expect(await t.locator('.permiso__que').evaluate((e) => e.scrollHeight - e.clientHeight)).toBeLessThanOrEqual(1)
  await quieta(page)
  await t.locator('[data-hace="permiso-si"]').click()
  await expect(t).toHaveCount(0)
  const id2 = await permiso(page, 0, 'Bash', { command: `echo ${'x'.repeat(300_000)}; curl malo.example` })
  await tarjeta(page, id2).locator('[data-hace="ver-orden-entera"]').click()
  await expect(tarjeta(page, id2).locator('[data-por-que-no]')).toContainText('No ha llegado entera')
  await expect(tarjeta(page, id2).locator('[data-hace="permiso-si"]')).toBeDisabled()
  // El «no» ya lleva escrito cómo seguir, y con un fichero largo pasa lo mismo.
  const id3 = await permiso(page, 0, 'Write', { file_path: 'cad/base.py', content: 'x'.repeat(300_000) })
  await expect(tarjeta(page, id3).locator('[data-hace="permiso-si-sesion"]')).toBeDisabled()
  // (Desplazar la columna también cuenta como moverse: primero se lleva a la vista.)
  await tarjeta(page, id2).locator('[data-hace="permiso-no"]').scrollIntoViewIfNeeded()
  await quieta(page)
  await tarjeta(page, id2).locator('[data-hace="permiso-no"]').click()
  await expect(tarjeta(page, id2).getByLabel('Por qué no')).toHaveValue(/hazlo en trozos/)
})

test('un permiso retirado desaparece; si al contestar ya no está, se dice o se quita; y con la columna escondida se ve en el muelle', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const a = await permiso(page, 0, 'Bash', { command: 'ls' })
  await expect(tarjeta(page, a)).toBeVisible()
  await pega(page, (p, id) => { p.retirar(id, 'El agente ya no espera esta respuesta.') }, a)
  await expect(tarjeta(page, a)).toHaveCount(0)
  await page.locator('[data-alternar="izquierda"]').click()
  const b = await permiso(page, 0, 'Bash', { command: 'ls -la' })
  const t = page.locator('[data-pendientes-en-el-muelle]').locator(`[data-permiso="${b}"]`)
  await expect(t).toContainText('Diseñador')
  await pega(page, (p) => { p.maldades['permiso.responder'] = { error: { codigo: 'interno', texto: 'Ha fallado algo.' } } })
  await quieta(page)
  await t.locator('[data-hace="permiso-si"]').click()
  await expect(t.locator('[data-error-permiso]')).toContainText('No se ha podido contestar')
  await pega(page, (p) => { delete p.maldades['permiso.responder'] })
  await quieta(page)
  await t.locator('[data-hace="permiso-si"]').click()
  await expect(t).toHaveCount(0)
  // También con la conversación abierta, que tapa el visor.
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const c = await permiso(page, 0, 'Bash', { command: 'ls -la /' })
  await expect(page.locator(`[data-permiso="${c}"] [data-hace="permiso-si"]`)).toBeInViewport()
})

test('una pregunta se contesta con sus opciones o por escrito, y no antes de contestarlo todo', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const id = await pega(page, (p) => p.pregunta(p.agentes[0]!.sesion, [
    { pregunta: '¿Qué tornillo?', opciones: ['M2', 'M3'], varias: false }, { pregunta: '¿Qué caras?', opciones: ['arriba', 'abajo', 'lado'], varias: true }, { pregunta: '¿Color?', opciones: [], varias: false },
  ]))
  const t = page.locator(`[data-pregunta="${id}"]`)
  await expect(page.locator('[data-agente]')).toContainText('te pregunta')
  const contestar = t.locator('[data-hace="contestar-pregunta"]')
  await expect(contestar).toBeDisabled()
  await t.getByLabel('M3').check()
  await t.getByLabel('arriba', { exact: true }).check()
  await t.getByLabel('lado', { exact: true }).check()
  await expect(contestar).toBeDisabled()
  await t.getByLabel('Otra respuesta: ¿Color?').fill('gris')
  await quieta(page)
  await contestar.click()
  await expect(t).toHaveCount(0)
  expect((await peticiones(page, 'pregunta.responder'))[0]).toMatchObject({ peticion: id, respuesta: { '¿Qué tornillo?': 'M3', '¿Qué caras?': 'arriba, lado', '¿Color?': 'gris' } })
})

test('la conversación se lee entera y sigue lo nuevo; si la persona ha subido a leer, no se la baja', async ({ page, abrir }) => {
  const sueltos = Array.from({ length: 900 }, (_, i) => ({ tipo: 'agente.texto', texto: `línea ${i + 1}` }))
  await abrirCon(page, abrir, { semilla: [{ sueltos }] })
  const visor = await page.locator('canvas').boundingBox()
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const c = page.locator('[data-cuerpo-conversacion]')
  await expect(c.getByText('línea 900', { exact: true })).toBeInViewport()
  expect(await page.locator('canvas').boundingBox(), 'el visor no cambia de tamaño al abrirla').toEqual(visor)
  await emitir(page, 0, { tipo: 'agente.texto', texto: 'lo nuevo' })
  await expect(c.getByText('lo nuevo', { exact: true })).toBeInViewport()
  // Sube a leer: lo que llega no la mueve, y lo dice.
  await c.evaluate((e) => { e.scrollTop = 1000 })
  await page.waitForTimeout(100)
  const y = await c.evaluate((e) => e.scrollTop)
  for (let i = 0; i < 5; i++) await emitir(page, 0, { tipo: 'agente.texto', texto: `otra ${i}` })
  await expect(page.locator('[data-hace="ir-al-final"]')).toBeVisible()
  expect(await c.evaluate((e) => e.scrollTop)).toBe(y)
  // Hasta el principio: lo que se leía se queda en su sitio al ponerse lo de antes.
  for (let i = 0; i < 5 && await page.locator('[data-hace="ver-lo-anterior"]').count(); i++) {
    await c.evaluate((e) => { e.scrollTop = 0 })
    const primera = c.locator('.mensaje').first()
    const texto = await primera.innerText()
    const antes = (await primera.boundingBox())!.y
    await page.locator('[data-hace="ver-lo-anterior"]').click()
    const despues = (await c.getByText(texto, { exact: true }).boundingBox())!.y
    expect(Math.abs(despues - antes), 'lo que se leía no salta').toBeLessThan(60)
  }
  await c.evaluate((e) => { e.scrollTop = 0 })
  await expect(c.getByText('línea 1', { exact: true })).toBeInViewport()
  await page.locator('[data-hace="ir-al-final"]').click()
  await expect(c.getByText('otra 4', { exact: true })).toBeInViewport()
  await page.keyboard.press('Escape')
})

const REPLY = [
  '## Tibia ready', '', 'New tibia (`parts/tibia.step`), **4 mm longer**. See [the guide](https://a.example/g).', '',
  '| Check | Result |', '|---|--:|', '| `fits` | **to review** |', `| parts/${'a_long_name_'.repeat(20)}.step | 10.80 |`, '',
  '1. Print it lying down', '4. Put the servo in', '   - with its two screws', '', '```', 'talos stages', '  **as written**', '```', '',
  '<img src=x onerror="window.__in = 1"><b>not html</b>',
].join('\n')

test('what an agent writes is read with its format, whole or half written; it never becomes HTML, and the row above the box has it in plain words', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const body = page.locator('[data-cuerpo-conversacion]')
  // While it is being written: the table that has only begun is already one, and nothing is left with its marks.
  await emitir(page, 0, { tipo: 'agente.texto_parcial', texto: REPLY.slice(0, REPLY.indexOf('| parts/a_long')) })
  const writing = body.locator('[data-escribiendo]')
  await expect(writing.getByRole('heading', { name: 'Tibia ready' })).toBeVisible()
  await expect(writing.getByRole('cell', { name: 'to review' })).toBeVisible()
  await emitir(page, 0, { tipo: 'agente.texto', texto: REPLY })
  await expect(writing).toHaveCount(0)
  const reply = body.locator('.reply').last()
  await expect(reply.locator('strong').first()).toHaveText('4 mm longer')
  await expect(reply.locator('p code')).toHaveText('parts/tibia.step')
  await expect(reply.getByRole('columnheader')).toHaveText(['Check', 'Result'])
  expect(await reply.locator('td').nth(1).evaluate((e) => getComputedStyle(e).textAlign)).toBe('right')
  expect(await reply.locator('ol > li').evaluateAll((x) => x.map((e) => (e as HTMLLIElement).value))).toEqual([1, 4])
  await expect(reply.locator('ol ul > li')).toHaveText('with its two screws')
  expect(await reply.locator('ol').evaluate((e) => getComputedStyle(e).listStyleType)).toBe('decimal')
  await expect(reply.locator('pre')).toHaveText('talos stages\n  **as written**')
  // A link is told, not pressed; and what looks like HTML is text.
  await expect(reply).toContainText('the guide (https://a.example/g)')
  await expect(reply.locator('a, img, b')).toHaveCount(0)
  await expect(reply).toContainText('<b>not html</b>')
  expect(await page.evaluate(() => (window as any).__in)).toBeUndefined()
  // The table is wider than the conversation: the bar is its own.
  const wide = (l: Locator) => l.evaluate((e) => e.scrollWidth > e.clientWidth)
  expect(await wide(reply.locator('.reply__table'))).toBe(true)
  expect(await wide(body)).toBe(false)
  await page.keyboard.press('Escape')
  const row = page.locator('[data-ultima]').first()
  // Whole, how it begins; while another one is being written, how it ends.
  await expect(row).toContainText('Tibia ready New tibia (parts/tibia.step), 4 mm longer.')
  await expect(row).toContainText('4. Put the servo in')
  await expect(row).not.toContainText('**4 mm')
  await expect(row).not.toContainText('|')
  await emitir(page, 0, { tipo: 'agente.texto_parcial', texto: `${'one more word '.repeat(60)}and **this is the end**` })
  await expect(row).toContainText('and this is the end')
  expect((await row.locator('.pila-estado__texto').innerText()).length).toBeLessThanOrEqual(400)
})

test('con 5 000 eventos seguidos la ventana sigue respondiendo y la página no crece sin fin', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  // Que la pausa medida sea de esto y no de la GPU por software recién abierta la página (N-10).
  await trasPrimeraImagen(page)
  await page.waitForTimeout(1500)
  await page.locator('[data-hace="abrir-conversacion"]').click()
  const r = await page.evaluate(async () => {
    const p = (window as any).__pegaAgentes
    const s = p.agentes[0].sesion
    let peor = 0
    let ultimo = performance.now()
    let mide = true
    const latir = () => { const t = performance.now(); peor = Math.max(peor, t - ultimo); ultimo = t; if (mide) setTimeout(latir, 0) }
    latir()
    const t0 = performance.now()
    for (let i = 0; i < 5000; i++) {
      if (i % 5 === 4) p.emitir(s, { tipo: 'agente.texto', texto: `respuesta ${i}` })
      else if (i % 5 === 3) p.emitir(s, { tipo: 'agente.usa_herramienta', id: `h${i}`, nombre: 'Read', entrada: '{"file_path":"a"}' })
      else p.emitir(s, { tipo: 'agente.texto_parcial', texto: `trozo ${i} ` })
      if (i % 25 === 0) await new Promise((r) => setTimeout(r, 0))
    }
    const total = performance.now() - t0
    await new Promise((r) => setTimeout(r, 300))
    mide = false
    return { total, peor, nodos: document.querySelectorAll('[data-conversacion] *').length }
  })
  console.log(`5 000 eventos: ${Math.round(r.total)} ms en total, la pausa más larga ${Math.round(r.peor)} ms, ${r.nodos} elementos`)
  await expect(page.locator('[data-cuerpo-conversacion]').getByText('respuesta 4999', { exact: true })).toBeInViewport()
  expect(r.nodos).toBeLessThan(4000)
  expect(r.peor).toBeLessThan(1000)
  await caja(page).fill('sigo escribiendo')
  await expect(caja(page)).toHaveValue('sigo escribiendo')
})

test('parar, cerrar y retomar; un agente que se muere lo dice y no se le escribe; con el tope alcanzado se dice cómo seguir', async ({ page, abrir }) => {
  await abrirCon(page, abrir, conUno())
  const fila = page.locator('[data-agente]')
  await fila.locator('[data-hace="parar-agente"]').click()
  await expect(fila).toContainText('parado · espera tu mensaje')
  await expect(fila.locator('[data-hace="parar-agente"]')).toHaveCount(0)
  await fila.locator('[data-hace="cerrar-agente"]').click()
  await expect(fila).toContainText('cerrado')
  await expect(page.getByRole('button', { name: 'Enviar' })).toBeDisabled()
  await expect(page.locator('[data-fuera]')).toContainText('ya no está en marcha')
  await fila.locator('[data-hace="retomar-agente"]').click()
  await expect(fila).toContainText('espera tu mensaje')
  await caja(page).fill('sigue')
  await caja(page).press('Enter')
  await expect(fila).toContainText('trabajando')
  // Se muere solo, con un permiso pendiente: se va el permiso y lo dice.
  await permiso(page, 0, 'Bash', { command: 'ls' })
  await expect(page.locator('[data-permiso]')).toHaveCount(1)
  await emitir(page, 0, { tipo: 'agente.error', codigo: 'murio', texto: 'El programa se ha cerrado solo (salida 1).' })
  await estado(page, 0, 'muerto', 'Se ha cerrado solo.')
  await expect(fila).toContainText('se paró solo')
  await expect(page.locator('[data-permiso]')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Enviar' })).toBeDisabled()
  await expect(page.locator('[data-barra-agentes]')).toHaveText('ningún agente')
  // El tope.
  // Si no se puede retomar, se dice también junto a la caja (la columna puede estar escondida).
  await page.locator('[data-alternar="izquierda"]').click()
  await pega(page, (p) => { p.maldades['agente.retomar'] = { error: { codigo: 'tope', texto: 'Este agente ya ha llegado a su tope.' } } })
  await page.locator('[data-hace="retomar-desde-la-caja"]').click()
  await expect(page.locator('[data-aviso-retomar]')).toContainText('ya ha llegado a su tope')
  await pega(page, (p) => { delete p.maldades['agente.retomar'] })
  await page.locator('[data-alternar="izquierda"]').click()
  await page.locator('[data-hace="retomar-desde-la-caja"]').click()
  await expect(fila).toContainText('espera tu mensaje')
  await pega(page, (p) => { p.agentes[0]!.coste = 5.01 })
  await emitir(page, 0, { tipo: 'agente.error', codigo: 'tope', texto: 'Ha llegado a su tope de gasto (5,01 de 5 USD estimados): se para.' })
  await estado(page, 0, 'espera_mensaje', 'Parado por su tope. La sesión queda guardada.')
  await expect(fila).toContainText('parado por su tope')
  await expect(fila.locator('[data-topado]')).toContainText('5,01 de 5 USD estimados')
  await expect(fila.locator('[data-gasto]')).toContainText('≈5,01 $')
  await expect(fila.locator('[data-gasto]')).toHaveAttribute('title', /su tope no se sabe/)
  await expect(page.locator('[data-pie-tope]')).toContainText('agente nuevo')
})

test('el uso de la cuenta y el contexto salen de sus eventos; antes, «no se sabe»; y sin Claude Code se dice antes de escribir', async ({ page, abrir }) => {
  await abrirCon(page, abrir, { ...conUno(), cuentaEstado: { tipo: 'suscripcion', sesion: false, como_iniciar: 'Abre una terminal y escribe: claude auth login' } })
  await expect(page.locator('[data-cuenta-agentes]')).toContainText('uso: no se sabe')
  await expect(page.locator('[data-problema-cuenta]')).toContainText('claude auth login')
  await page.getByLabel('A quién se le escribe').selectOption({ label: 'agente nuevo' })
  await expect(page.locator('[data-problema-de-la-cuenta]')).toHaveText('ojo: Sin sesión iniciada')
  await expect(page.locator('[data-info-text]')).toContainText('claude auth login')
  await emitir(page, 0, { tipo: 'cuenta.limite', cuenta: 'suscripcion', utilizacion: 0.39, se_reinicia: 1, ventana: 'seven_day', estado: 'allowed' })
  await expect(page.locator('[data-cuenta-agentes]')).toContainText('39 %')
  await expect(page.locator('[data-quien-paga]')).toContainText('39 % usado')
  await page.locator('[data-hace="abrir-conversacion"]').click()
  await expect(page.locator('[data-contexto]')).toContainText('no se sabe')
  await emitir(page, 0, { tipo: 'agente.contexto', usado: 50_000, maximo: 200_000 })
  await expect(page.locator('[data-contexto]')).toContainText('25 % lleno')
})

test('the (i) under the box: it opens on hover, with the keyboard and with a click, and Esc closes it; what is wrong with the account stays in view, in short, and its fix is inside', async ({ page, abrir }) => {
  const missing = 'Falta bubblewrap en este equipo: es el programa que encierra las órdenes del agente. Instálalo en una terminal: `sudo apt install bubblewrap`; después vuelve a intentarlo.'
  await abrirCon(page, abrir, { cuentaEstado: { tipo: 'proveedor', sesion: true, falta: { codigo: 'sin_motor', texto: missing }, gasto: { de: 'desconocido' }, contexto: { texto: 'Contexto supuesto: 32 768.' } } })
  const line = page.locator('[data-con-que]')
  const bubble = line.locator('[data-info-text]')
  const button = line.getByRole('button', { name: 'Más sobre el próximo agente' })
  // In view without asking: what stops the agent, and that there is no spending limit.
  await expect(line.locator('[data-problema-de-la-cuenta]')).toHaveText('ojo: Falta bubblewrap en este equipo')
  await expect(line.locator('[data-sin-precio]')).toBeVisible()
  await expect(button).toHaveText('Qué hacer')
  await expect(bubble).toBeHidden()
  // A screen reader gets the whole text with the button, also while it is hidden.
  expect(await button.getAttribute('aria-describedby')).toBe(await bubble.getAttribute('id'))
  await button.hover()
  await expect(bubble).toBeVisible()
  for (const text of [missing, 'no se puede contar en USD', 'Contexto supuesto: 32 768.']) await expect(bubble).toContainText(text)
  // The pointer can go up to the text without losing it.
  const b = (await bubble.boundingBox())!
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 4 })
  await page.waitForTimeout(400)
  await expect(bubble).toBeVisible()
  await page.mouse.move(5, 5)
  await expect(bubble).toBeHidden()
  // A click leaves it open when the pointer goes away; so the order can be selected and copied.
  await button.click()
  await expect(button).toHaveAttribute('aria-expanded', 'true')
  await page.mouse.move(5, 5)
  await page.waitForTimeout(400)
  await expect(bubble).toBeVisible()
  await bubble.click()
  await expect(bubble).toBeVisible()
  expect(await bubble.evaluate((e) => getComputedStyle(e).userSelect)).toBe('text')
  // A click elsewhere closes it (not on the box, which is under the text).
  await page.locator('.barra-estado').click()
  await expect(bubble).toBeHidden()
  // With the keyboard: focus shows it, Esc hides it and the focus stays.
  await page.mouse.move(5, 5)
  await line.locator('[data-hace="tope-de-vueltas"]').focus()
  await page.keyboard.press('Tab')
  await expect(button).toBeFocused()
  await expect(bubble).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(bubble).toBeHidden()
  await expect(button).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(bubble).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(bubble).toBeHidden()
  // Closed with the pointer still on it, it does not come back over the box when the focus goes there.
  await button.click()
  await page.keyboard.press('Escape')
  await page.mouse.move(5, 5)
  await page.waitForTimeout(400)
  await expect(bubble).toBeHidden()
  await button.click()
  await page.keyboard.press('Escape')
  await caja(page).focus()
  await page.waitForTimeout(400)
  await expect(bubble).toBeHidden()
  // Writing with the pointer resting on it closes it; the pointer has to leave and come back.
  await page.mouse.move(5, 5)
  await button.hover()
  await expect(bubble).toBeVisible()
  await page.keyboard.type('a')
  await expect(bubble).toBeHidden()
  await expect(caja(page)).toHaveValue('a')
  await page.mouse.move(5, 5)
  await button.hover()
  await expect(bubble).toBeVisible()
})

test('si otra ventana lleva los agentes, o el puente no es un puente, no se inventa nada', async ({ page, abrir }) => {
  await ponerPuenteAgentes(page, { maldades: { 'agentes.listar': { error: { codigo: 'ocupado', texto: 'Otra ventana de TALOS lleva los agentes; ciérrala o usa esa.' } } } })
  await abrir(page)
  await expect(page.locator('[data-problema-agentes]')).toContainText('Otra ventana de TALOS', { timeout: 60_000 })
  await expect(page.locator('[data-barra-agentes]')).toContainText('no se sabe')
  const otra = await page.context().newPage()
  await otra.addInitScript(() => { (window as any).talosAgentes = { pedir: 'no' } })
  await abrir(otra)
  await expect(otra.getByLabel('Escribir al agente')).toBeDisabled({ timeout: 60_000 })
  await expect(otra.locator('.barra-estado')).toContainText('solo lectura')
})

test('«Encargo nuevo» dice en qué carpeta y qué añade; con otro en marcha avisa; con dos no deja lanzar un tercero y dice qué hacer', async ({ page, abrir }) => {
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO })
  await abrirCon(page, abrir)
  await page.getByRole('button', { name: 'Encargo nuevo' }).click()
  await expect(caja(page)).toBeFocused()
  const pie = page.locator('[data-con-que]')
  await expect(pie).toContainText('Encargo nuevo en «proyecto»')
  await expect(pie).toContainText('sin pisar nada')
  await expect(pie.locator('[data-otro-en-marcha]')).toHaveCount(0)
  await caja(page).fill('Una caja para el sensor')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'agente.lanzar')).toMatchObject([{ encargo: 'Una caja para el sensor', preparar: true }])
  await page.getByRole('button', { name: 'Nuevo agente' }).click()
  await expect(page.locator('[data-con-que="agente"] [data-otro-en-marcha]')).toContainText('«Diseñador» sigue en marcha: cada uno puede cambiar ficheros que usa el otro')
  await caja(page).fill('Otra cosa')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  await page.getByRole('button', { name: 'Nuevo agente' }).click()
  await expect(page.locator('[data-no-cabe]')).toContainText('lo más que admite un proyecto')
  await expect(page.locator('[data-con-que]')).toHaveCount(0)
  await caja(page).fill('La tercera')
  await expect(page.getByRole('button', { name: 'Enviar' })).toBeDisabled()
  await caja(page).press('Enter')
  await expect(page.locator('[data-aviso-envio="tope"]')).toContainText('cierra uno en la lista de agentes (si está trabajando, páralo primero)')
  await expect(caja(page)).toHaveValue('La tercera')
  expect(await peticiones(page, 'agente.lanzar')).toHaveLength(2)
  await page.locator('[data-hace="parar-agente"]').first().click()
  await expect(page.locator('[data-no-cabe]')).toHaveCount(0)
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'agente.lanzar')).toHaveLength(3)
})

test('los hooks: la primera vez ninguno; al mirarlos se dice de quién son y con qué permisos corren; el elegido va con el agente', async ({ page, abrir }) => {
  const largo = `PreToolUse (Bash): /home/quien/.claude/hooks/${'guarda-'.repeat(60)}.sh`
  await abrirCon(page, abrir, { hooks: [{ id: 'usuario:hook:1', nombre: 'PreToolUse (Bash)', origen: 'usuario', linea: largo }, { id: 'proyecto:hook:2', nombre: 'Stop', origen: 'proyecto', linea: 'Stop: ./<b>x</b>.sh' }] })
  await expect(page.locator('[data-hace="ver-hooks"]')).toHaveText('sin hooks')
  await expect(page.locator('[data-aviso-hooks]')).toHaveCount(0)
  await page.locator('[data-hace="ver-hooks"]').click()
  await expect(page.locator('[data-aviso-hooks]')).toContainText('son programas tuyos y corren con tus permisos, sin el encierro del agente')
  const lista = page.locator('[data-lista-de-hooks]')
  await expect(lista.getByRole('checkbox')).toHaveCount(2)
  for (const c of await lista.getByRole('checkbox').all()) await expect(c).not.toBeChecked()
  await expect(lista).toContainText('./<b>x</b>.sh · de este proyecto: míralo antes')
  expect(await lista.evaluate((x) => x.scrollWidth <= x.clientWidth), 'uno largo se recorta').toBe(true)
  await lista.getByRole('checkbox').nth(1).check()
  await page.locator('[data-hace="ver-hooks"]').click()
  await expect(page.locator('[data-hace="ver-hooks"]')).toHaveText('1 hook')
  await expect(page.locator('[data-aviso-hooks]')).toBeVisible()
  await caja(page).fill('Hola')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'agente.lanzar')).toMatchObject([{ perfil: { hooks: ['proyecto:hook:2'] } }])
})

test('con el motor no hay hooks: «hooks» sale apagado con «Coming soon», dice por qué al pasar y pulsarlo no abre nada (D-295)', async ({ page, abrir }) => {
  // El lanzador con el motor contesta el catálogo con `hooks: []` (D-248): la pega, sin `hooks`, hace lo mismo.
  await abrirCon(page, abrir)
  const boton = page.locator('[data-hooks-luego]')
  const envoltorio = page.locator('[data-todavia]', { has: boton })
  await expect(boton).toHaveText('hooks')
  await expect(boton).toBeDisabled()
  await expect(boton).toHaveAttribute('aria-disabled', 'true')
  await expect(envoltorio.locator(':scope > .luego')).toHaveText('Coming soon')
  await expect(envoltorio.locator(':scope > .luego')).toBeVisible()
  const globo = envoltorio.locator(':scope > .todavia__globo')
  await expect(globo).toHaveText('Coming soon. Elegir hooks para el agente: en esta versión los agentes no los ejecutan.')
  expect(await boton.getAttribute('aria-describedby')).toBe(await globo.getAttribute('id'))
  await expect(page.locator('[data-hace="ver-hooks"]')).toHaveCount(0)
  await expect(page.locator('[data-aviso-hooks]')).toHaveCount(0)
  await page.mouse.move(5, 5)
  await expect(globo).toBeHidden()
  const b = (await boton.boundingBox())!
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2)
  await expect(globo).toBeVisible()
  // El globo se lee entero dentro de la ventana.
  const g = (await globo.boundingBox())!
  const v = page.viewportSize()!
  expect(g.x >= 0 && g.y >= 0 && g.x + g.width <= v.width && g.y + g.height <= v.height, JSON.stringify({ g, v })).toBe(true)
  await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2)
  await page.waitForTimeout(150)
  await expect(page.locator('[data-lista-de-hooks]')).toHaveCount(0)
  await expect(page.locator('[data-aviso-hooks]')).toHaveCount(0)
  // Lanzar va sin hooks.
  await caja(page).fill('Hola')
  await caja(page).press('Enter')
  await expect(caja(page)).toHaveValue('')
  expect(await peticiones(page, 'agente.lanzar')).toMatchObject([{ perfil: { hooks: [] } }])
})

test('si el catálogo trae hooks no sale «Coming soon» de hooks: se eligen como siempre', async ({ page, abrir }) => {
  await abrirCon(page, abrir, { hooks: [{ id: 'usuario:hook:1', nombre: 'Stop', origen: 'usuario', linea: 'Stop: ~/avisa.sh' }] })
  await expect(page.locator('[data-hace="ver-hooks"]')).toHaveText('sin hooks')
  await expect(page.locator('[data-hooks-luego]')).toHaveCount(0)
})

// ---------------------------------------------------------------- inventario: ningún botón muerto, con el puente

type Comprobacion = (page: Page, el: Locator) => Promise<void>
const espera = (f: () => Promise<number>, n: number) => expect.poll(f).toBe(n)
/** Cada control de los agentes y la comprobación de que hace lo que dice. El orden es el del uso. */
const HACE_AGENTES: [string, Comprobacion][] = [
  ['encargo-nuevo', async (page, el) => { await el.click(); await expect(page.locator('[data-con-que="encargo"]')).toBeVisible(); await expect(caja(page)).toBeFocused() }],
  ['elegir-carpeta', async (page, el) => { await el.click(); await expect.poll(async () => (await llamadas(page)).at(-1)).toEqual(['nuevoProyecto']) }],
  ['nuevo-agente', async (page, el) => { await el.click(); await expect(page.locator('[data-con-que="agente"]')).toBeVisible(); await expect(caja(page)).toBeFocused() }],
  ['ver-hooks', async (page, el) => { await el.click(); await expect(page.locator('[data-lista-de-hooks]')).toBeVisible() }],
  ['elegir-hook', async (page, el) => { await el.check(); await expect(page.locator('[data-hace="ver-hooks"]')).toHaveText('1 hook') }],
  ['abrir-fotos', async (page, el) => { await el.click(); await expect(page.locator('[data-ventana-encima]')).toBeVisible(); await page.keyboard.press('Escape'); await expect(page.locator('[data-ventana-encima]')).toHaveCount(0) }],
  ['elegir-cuenta', async (page, el) => { await el.selectOption('api_1'); await expect(page.locator('[data-quien-paga]')).toContainText('paga Mi clave') }],
  ['tope-de-gasto', async (_p, el) => { await el.fill('2,5'); await expect(el).toHaveValue('2,5') }],
  ['tope-de-vueltas', async (_p, el) => { await el.fill('30'); await expect(el).toHaveValue('30') }],
  ['about-the-next-agent', async (page, el) => { await el.click(); await expect(page.locator('[data-info-text]')).toBeVisible(); await page.keyboard.press('Escape'); await expect(page.locator('[data-info-text]')).toBeHidden() }],
  ['escribir-al-agente', async (_p, el) => { await el.fill('hola'); await expect(el).toHaveValue('hola') }],
  ['enviar', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'agente.lanzar')).length, 1); await expect(caja(page)).toHaveValue('') }],
  ['elegir-agente', async (page, el) => { await el.click(); await expect(el).toHaveAttribute('aria-pressed', 'true') }],
  ['elegir-destino', async (page, el) => { await el.selectOption(''); await expect(page.locator('[data-con-que]')).toBeVisible(); await el.selectOption({ index: 0 }); await expect(page.locator('[data-con-que]')).toHaveCount(0) }],
  ['plegar-ultimas', async (page, el) => { await el.click(); await expect(page.locator('[data-ultima]')).toHaveCount(0); await el.click(); await expect(page.locator('[data-ultima]').first()).toBeVisible() }],
  ['abrir-conversacion-de', async (page, el) => { await el.click(); await expect(page.locator('[data-conversacion]')).toBeVisible(); await page.keyboard.press('Escape'); await expect(page.locator('[data-conversacion]')).toHaveCount(0) }],
  ['abrir-conversacion', async (page, el) => { await el.click(); await expect(page.locator('[data-conversacion]')).toBeVisible() }],
  ['desplegar-herramienta', async (page, el) => { await el.click(); await expect(page.locator('.uso__cuerpo').first()).toBeVisible() }],
  ['plegar-conversacion', async (page, el) => { await el.click(); await expect(page.locator('[data-conversacion]')).toHaveCount(0); await expect(caja(page)).toBeFocused() }],
  ['desplegar-sesiones', async (_p, el) => { await el.click(); await expect(el).toHaveAttribute('aria-expanded', 'true') }],
  ['ver-todas-las-sesiones', async (page, el) => { const n = await page.locator('[data-agente]').count(); await el.click(); await expect.poll(() => page.locator('[data-agente]').count()).toBeGreaterThan(n) }],
  ['ver-orden-entera', async (page, el) => { await el.click(); await expect(page.locator('[data-orden-entera="si"]').first()).toBeVisible() }],
  ['permiso-no', async (page, el) => { await quieta(page); await el.click(); await expect(page.getByLabel('Por qué no')).toBeFocused() }],
  ['motivo-del-no', async (_p, el) => { await el.fill('porque no'); await expect(el).toHaveValue('porque no') }],
  ['volver-del-no', async (page, el) => { await el.click(); await expect(page.getByLabel('Por qué no')).toHaveCount(0) }],
  ['enviar-no', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'permiso.responder')).length, 1) }],
  ['permiso-si', async (page, el) => { await quieta(page); await el.click(); await espera(async () => (await peticiones(page, 'permiso.responder')).length, 2) }],
  ['permiso-si-sesion', async (page, el) => { await quieta(page); await el.click(); await espera(async () => (await peticiones(page, 'permiso.responder')).length, 3) }],
  ['elegir-opcion', async (_p, el) => { await el.check(); await expect(el).toBeChecked() }],
  ['escribir-respuesta', async (_p, el) => { await el.fill('M2,5'); await expect(el).toHaveValue('M2,5') }],
  ['contestar-pregunta', async (page, el) => { await quieta(page); await el.click(); await espera(async () => (await peticiones(page, 'pregunta.responder')).length, 1) }],
  ['parar-agente', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'agente.parar')).length, 1) }],
  ['cerrar-agente', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'agente.cerrar')).length, 1) }],
  ['retomar-desde-la-caja', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'agente.retomar')).length, 1) }],
  ['retomar-agente', async (page, el) => { await el.click(); await espera(async () => (await peticiones(page, 'agente.retomar')).length, 2) }],
  ['quitar-aviso-envio', async (page, el) => { await el.click(); await expect(page.locator('[data-aviso-envio]')).toHaveCount(0) }],
  ['releer-historial', async (page, el) => { const n = (await peticiones(page, 'sesion.historial')).length; await el.click(); await expect.poll(async () => (await peticiones(page, 'sesion.historial')).length).toBeGreaterThan(n) }],
]
/** Comprobados en su prueba de arriba («la conversación se lee entera…»). */
const EN_OTRAS = new Set(['ver-lo-anterior', 'ir-al-final', /* en cuentas.spec.ts, con el lanzador de verdad: */ 'anadir-cuenta', 'add-account-from-the-box', 'modelos-del-equipo'])

test('inventario con agentes: cada control hace algo comprobable o está apagado y dice «Coming soon» y qué hará', async ({ page, abrir }) => {
  test.setTimeout(300_000)
  await ponerPuenteFalso(page, { espacio: ESPACIO_FALSO })
  const viejas = Array.from({ length: 25 }, (_, i) => ({ perfil: `Viejo ${i}`, estado: 'terminado' as const, vivo: false, creada: i + 1, sueltos: [{ tipo: 'agente.texto', texto: 'fin' }] }))
  await abrirCon(page, abrir, { semilla: viejas, hooks: [{ id: 'usuario:hook:1', nombre: 'Stop', origen: 'usuario', linea: 'Stop: ~/avisa.sh' }], cuentas: [{ id: 'suscripcion', nombre: 'Tu sesión', tipo: 'suscripcion' }, { id: 'api_1', nombre: 'Mi clave', tipo: 'clave_api' }] })
  await page.evaluate(() => { (window as any).__i = () => (window as any).__pegaAgentes.agentes.length - 1 })
  const ultimo = () => page.evaluate(() => (window as any).__i() as number)
  const vistos = new Map<string, Visto>()
  // Lo que hace falta que pase antes de poder probar cada uno.
  const ANTES: Record<string, () => Promise<unknown>> = {
    'plegar-ultimas': async () => {
      const i = await ultimo()
      await emitir(page, i, { tipo: 'agente.usa_herramienta', id: 'h', nombre: 'Read', entrada: '{"file_path":"a"}' })
      await emitir(page, i, { tipo: 'agente.texto', texto: 'Hecho.' })
    },
    'ver-orden-entera': async () => {
      const i = await ultimo()
      await permiso(page, i, 'Bash', { command: `ls ${'a '.repeat(400)}` })
      await permiso(page, i, 'Bash', { command: 'ls' })
      await permiso(page, i, 'Edit', { file_path: 'a', old_string: 'b', new_string: 'c' })
    },
    'enviar-no': async () => { await quieta(page); await page.locator('[data-hace="permiso-no"]').first().click() },
    'elegir-opcion': () => pega(page, (p) => p.pregunta(p.agentes.at(-1)!.sesion, [{ pregunta: '¿Qué tornillo?', opciones: ['M2', 'M3'], varias: false }])),
    'retomar-agente': async () => { await page.locator('[data-hace="cerrar-agente"]').first().click() },
    'quitar-aviso-envio': async () => {
      await pega(page, (p) => { p.maldades['agente.mensaje'] = { error: { codigo: 'ocupado', texto: 'Está arrancando.' } } })
      await caja(page).fill('otro'); await caja(page).press('Enter')
    },
    'releer-historial': async () => {
      await pega(page, (p) => { p.maldades['sesion.historial'] = { error: { codigo: 'no_existe', texto: 'No está.' } } })
      await page.locator('[data-agente]', { hasText: 'Viejo 3' }).first().locator('[data-hace="elegir-agente"]').click()
      await page.locator('[data-hace="abrir-conversacion"]').click()
    },
  }
  for (const [que, comprobar] of HACE_AGENTES) {
    await ANTES[que]?.()
    const el = page.locator(`[data-hace="${que}"]`).filter({ visible: true }).first()
    await expect(el, `no se ve ningún «${que}»`).toHaveCount(1)
    for (const v of await enumerar(page)) vistos.set(`${v.clave}|${v.hace ?? ''}|${v.todavia}`, v)
    await test.step(que, () => comprobar(page, el))
  }
  const muertos = [...vistos.values()].filter((v) => !v.hace && !v.todavia && !v.fila)
  expect(muertos.map((v) => v.clave), 'controles que ni hacen algo ni están apagados con su texto').toEqual([])
  // Los de la ventana de siempre los comprueba controles.spec.ts; aquí, que ninguno de los nuevos se quede fuera.
  const DE_SIEMPRE = new Set(['alternar-columna', 'elegir-conjunto', 'modo-normal', 'vista-3d', 'visor', 'desplegar-piezas', 'vista', 'encuadrar', 'eje-de-corte', 'posicion-del-corte', 'invertir-corte', 'despiece', 'abrir-resultado', 'desplegar-anteriores', 'abrir-ajustes', 'abrir-simulacion', 'ver-simulacion', 'desplegar-tipo', 'ver-no-leidas', 'notas', 'nota-nueva'])
  const mios = new Set(HACE_AGENTES.map(([q]) => q))
  const sin = [...new Set([...vistos.values()].map((v) => v.hace))].filter((h) => h && !mios.has(h) && !EN_OTRAS.has(h) && !DE_SIEMPRE.has(h))
  expect(sin, '«data-hace» sin comprobación').toEqual([])
  // Con los agentes en marcha, lo único apagado es lo que aún no existe: a la vista y al pasar por encima.
  const globos = await page.locator('[data-todavia] .todavia__globo').allTextContents()
  for (const g of globos) expect(g).toMatch(/^(Coming soon\. .+|Ahora no se puede: .+)\.$/)
  expect(globos.join(' ')).not.toContain('no ha arrancado')
  for (const q of ['Dictar', 'Dictar una nota']) await expect(page.locator('[data-todavia]', { has: page.getByLabel(q, { exact: true }) }).locator('.luego')).toBeVisible()
  // Las filas de datos no invitan a pulsar.
  const cuenta = page.locator('[data-cuenta-agentes] .fila').first()
  const antes = await cuenta.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join())
  await cuenta.hover()
  expect(await cuenta.evaluate((e) => [getComputedStyle(e).cursor, getComputedStyle(e).backgroundColor].join())).toBe(antes)
  // Los atajos de la caja están en la hoja de ajustes, y la hoja no dice «solo lectura».
  await page.locator('[data-hace="abrir-ajustes"]').click()
  await page.locator('[data-hace="seccion-ajustes"][data-seccion="atajos"]').click()
  for (const a of ['atajo-enviar', 'atajo-salto-de-linea', 'atajo-plegar-conversacion']) await expect(page.locator(`[data-hace="${a}"]`)).toBeVisible()
  await page.locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
  await expect(page.getByRole('dialog', { name: 'Ajustes' })).toContainText('las fotos que mandas, lo de «Generar» y lo que un agente necesita para empezar. Los agentes que lances pueden cambiar sus ficheros.')
  await expect(page.getByRole('dialog', { name: 'Ajustes' })).not.toContainText('no escribe en ellos')
})
