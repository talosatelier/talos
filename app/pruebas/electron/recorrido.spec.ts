// El recorrido entero de la persona, por la pantalla y desde cero, con el motor de TALOS de pega (`talos-motor/1`, D-230): sin
// proyecto → encargo nuevo en una carpeta vacía → permisos → la pieza sale en el visor y sus pruebas en la columna → cerrar con él
// trabajando (se pregunta) → volver a abrir y retomar. Y lo que se dice si falta una cuenta o bubblewrap.
import { createHash } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { ElectronApplication, Page } from '@playwright/test'
import { foto } from '../foto.ts'
import { png } from '../fotos-de-prueba.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { dialogoDevuelve, esperarProyecto } from './ayuda-espacio.ts'
import { esperarDibujo, expect, lanzarApp, PEGA, RAIZ, test, vivo } from './ayuda.ts'

const CAPTURAS = process.env.TALOS_SCREENSHOTS
const captura = async (v: Page, nombre: string) => { if (CAPTURAS) { await v.waitForTimeout(400); await v.screenshot({ path: join(CAPTURAS, `${nombre}.png`) }) } }
const caja = (v: Page) => v.getByLabel('Escribir al agente', { exact: true })
const pids = (app: ElectronApplication) => app.evaluate(() => (globalThis as any).__talosAgentes.pids() as number[])

/** La cuenta de las pruebas: un modelo del equipo (sin clave ni precio); nadie la llama, el motor es de pega. */
const CUENTAS = { formato: 'talos-cuentas/1', cuentas: [{ id: 'cta_local', nombre: 'Ollama de casa', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen-pega', comprobada: true }] }

/** Un equipo de pega: carpeta personal, temporal, motor, `bwrap`, cuenta y TALOS propios de la prueba. */
function equipo(carpeta: string, conf: Record<string, unknown> = {}, o: { sinCuenta?: boolean } = {}) {
  const home = join(carpeta, 'home')
  for (const c of [home, join(carpeta, 't'), join(carpeta, 'bin')]) mkdirSync(c, { recursive: true })
  const registro = join(carpeta, 'pega.jsonl')
  writeFileSync(registro, '')
  const guion = (nombre: string, fichero: string, ...mas: string[]) => {
    const bin = join(carpeta, 'bin', nombre)
    writeFileSync(bin, `#!/bin/sh\nexec '${process.execPath}' '${join(RAIZ, 'pruebas', fichero)}' ${mas.map((x) => `'${x}'`).join(' ')} "$@"\n`)
    chmodSync(bin, 0o755)
    return bin
  }
  const configurar = (c: Record<string, unknown>) => writeFileSync(join(carpeta, 'pega.json'), JSON.stringify({ registro, home, ...c }))
  configurar(conf)
  // El motor de pega no encierra nada: `bwrap` solo tiene que estar (el lanzador lo busca antes de lanzar).
  const bwrap = join(carpeta, 'bin', 'bwrap')
  writeFileSync(bwrap, '#!/bin/sh\nexit 0\n')
  chmodSync(bwrap, 0o755)
  const datos = join(carpeta, 'datos-agentes')
  const ponerCuenta = () => {
    mkdirSync(datos, { recursive: true })
    writeFileSync(join(datos, 'cuentas.json'), JSON.stringify(CUENTAS))
  }
  if (!o.sinCuenta) ponerCuenta()
  const env = {
    HOME: home, TMPDIR: join(carpeta, 't'), XDG_STATE_HOME: join(home, 'estado-xdg'), TALOS_ENGINE_BIN: guion('motor', 'motor-pega.mjs', '--pega-config', join(carpeta, 'pega.json')),
    TALOS_BWRAP_BIN: bwrap, TALOS_MCP_BIN: guion('talos-mcp', 'talos-mcp-pega.mjs'), TALOS_AGENTS_DATA: datos, TALOS_APP_DATA: join(carpeta, 'datos-ventana'),
  }
  return { env, home, configurar, registro, ponerCuenta, abrir: (args: string[] = []) => lanzarApp(['--server', PEGA, ...args], env) }
}

/** La pregunta del cierre, contestada por la prueba; devuelve lo que se ha preguntado. */
const contestarCierre = (app: ElectronApplication, boton: number) => app.evaluate(({ dialog }, b) => {
  const g = globalThis as any
  g.__cierres = []
  dialog.showMessageBox = (async (_v: unknown, o: unknown) => { g.__cierres.push(o); return { response: b, checkboxChecked: false } }) as any
}, boton)
const cierres = (app: ElectronApplication) => app.evaluate(() => (globalThis as any).__cierres as { message: string; detail: string }[])
/** Lo que hace el botón de cerrar de la ventana. */
const pulsarCerrar = (app: ElectronApplication) => app.evaluate(({ BrowserWindow }) => { BrowserWindow.getAllWindows()[0]!.close() })

test('un encargo con tres fotos comentadas y tres notas mientras trabaja: todo llega entero, en su orden y sin pararlo; y al volver a abrir sigue ahí', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const { proyecto, estado } = crearProyecto(join(carpeta, 'hecho'), 'completo')
  const eq = equipo(carpeta)
  const args = ['--project', proyecto, '--state', estado]
  const recibidos = () => readFileSync(eq.registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((x) => x.bloques || x.texto !== undefined) as { pid: number; texto?: string; bloques?: { texto?: string; imagen?: string; huella?: string }[] }[]
  const huella = (f: string) => createHash('sha256').update(readFileSync(join(proyecto, f))).digest('hex')
  let r = await eq.abrir(args)
  try {
    let v = r.ventana
    await esperarDibujo(v)
    await v.getByRole('button', { name: 'Encargo nuevo' }).click()
    await caja(v).fill('Un soporte como estos [pega:herramienta 25000] [pega:tarda 60000]')
    await v.getByRole('button', { name: 'Añadir fotos', exact: true }).first().click()
    await v.locator('[data-elegir-fotos]').setInputFiles([['curva.png', [200, 30, 30]], ['hueco.png', [30, 160, 60]], ['color.png', [30, 60, 200]]].map(([n, c]) => ({ name: n as string, mimeType: 'image/png', buffer: Buffer.from(png(320, 240, c as [number, number, number])) })))
    // Prepararlas (abrir, girar, reducir) va en la página: con el equipo cargado tarda segundos.
    await expect(v.locator('[data-foto]')).toHaveCount(3, { timeout: 60_000 })
    const dichos = ['Esta curva sí', 'El hueco, más ancho', 'De esta, solo el color']
    for (const [i, t] of dichos.entries()) await v.getByLabel(`Texto de la foto ${i + 1}`, { exact: true }).fill(t)
    await captura(v, 'fotos')
    await v.keyboard.press('Escape')
    // Se cierra sin querer con todo a medias: al volver, el texto, las fotos y lo escrito de cada una.
    const fuera = r.app.waitForEvent('close', { timeout: 30_000 })
    await pulsarCerrar(r.app).catch(() => undefined)
    await fuera
    r = await eq.abrir(args)
    v = r.ventana
    await esperarDibujo(v)
    await expect(caja(v)).toHaveValue(/^Un soporte como estos/, { timeout: 60_000 })
    await expect(v.locator('[data-bandeja]')).toHaveText('3 fotos · todas con texto', { timeout: 30_000 })
    await v.getByRole('button', { name: 'Encargo nuevo' }).click()
    await v.getByRole('button', { name: 'Enviar', exact: true }).click()
    const fila = v.locator('[data-agente]')
    await expect(fila).toContainText('trabajando', { timeout: 60_000 })
    await expect(v.locator('[data-bandeja]')).toHaveCount(0)
    // Lo que le ha llegado al motor: cada foto justo detrás de su texto, y el encargo al final.
    // «trabajando» puede salir antes de que el motor haya arrancado (visto: el registro aún vacío); lo apunta un momento después.
    await expect.poll(() => recibidos().some((x) => x.bloques), { timeout: 15_000 }).toBe(true)
    const primero = recibidos().find((x) => x.bloques)!
    expect(primero.bloques).toHaveLength(7)
    const [carpetaFotos] = readdirSync(join(proyecto, 'brief')).filter((x) => x.startsWith('photos-'))
    for (const [i, t] of dichos.entries()) {
      const f = `brief/${carpetaFotos}/foto-${i + 1}.png`
      expect(primero.bloques![i * 2]!.texto).toContain(f)
      expect(primero.bloques![i * 2]!.texto).toContain(t)
      expect(primero.bloques![i * 2 + 1]!.huella).toBe(huella(f))
    }
    expect(primero.bloques![6]!.texto).toContain('Un soporte como estos')
    expect(readFileSync(join(proyecto, 'brief', carpetaFotos!, 'comments.txt'), 'utf8')).toContain('El hueco, más ancho')

    // Tres notas con él trabajando, mirando una pieza.
    const [pid] = await pids(r.app)
    await v.locator('.lista-cuerpos__cabecera').click()
    await v.getByLabel('Piezas del conjunto').locator('[data-cuerpo="tapa"]').click()
    for (const t of ['La tapa, más gruesa', 'Otro tornillo aquí', '¿Cabe el cable?']) {
      await v.keyboard.press('Control+n')
      await expect(v.locator('[data-hace="escribir-nota"]')).toBeFocused()
      await v.keyboard.type(t)
      await v.keyboard.press('Enter')
    }
    await expect(v.locator('[data-nota]')).toHaveCount(3)
    await captura(v, 'notas')
    await v.locator('[data-hace="enviar-notas"]').click()
    await expect(v.locator('[data-nota]')).toHaveCount(0)
    // Le llegan al acabar lo que tiene entre manos (una herramienta), en la misma respuesta.
    await expect.poll(() => JSON.stringify(recibidos()), { timeout: 60_000 }).toContain('3 notas que he ido apuntando')
    const notas = JSON.stringify(recibidos().at(-1))
    expect(notas).toContain('"junto":true')
    for (const t of ['La tapa, más gruesa', 'Otro tornillo aquí', '¿Cabe el cable?', 'la pieza «tapa»']) expect(notas).toContain(t)
    expect(await pids(r.app), 'es el mismo proceso').toEqual([pid])
    expect(vivo(pid!)).toBe(true)
    await expect(fila).toContainText('trabajando')
    const senales = readFileSync(eq.registro, 'utf8').split('\n').filter((l) => l.includes('"senal"'))
    expect(senales, 'no se le ha interrumpido').toEqual([])

    // Una nota sin mandar y la aplicación muerta de golpe: la nota, y la conversación con sus fotos, siguen.
    await v.keyboard.press('Control+n')
    await v.keyboard.type('sin mandar')
    // Lo escrito llega al disco cada dos segundos (main.ts).
    await v.waitForTimeout(4000)
    const muerta = r.app.waitForEvent('close', { timeout: 30_000 })
    process.kill(r.app.process().pid!, 'SIGKILL')
    await muerta
    r = await eq.abrir(args)
    v = r.ventana
    await esperarDibujo(v)
    await expect(v.locator('[data-hace="editar-nota"]')).toHaveText(['sin mandar'], { timeout: 30_000 })
    await v.locator('[data-hace="desplegar-sesiones"]').click()
    await v.locator('[data-agente] [data-hace="elegir-agente"]').first().click()
    await v.locator('[data-hace="abrir-conversacion"]').click()
    const mias = v.locator('[data-fotos-mandadas] li')
    await expect(mias).toHaveCount(3, { timeout: 30_000 })
    await expect(mias.nth(1)).toContainText('El hueco, más ancho')
    await expect(v.locator('[data-foto-mandada="bien"]').first()).toBeVisible({ timeout: 30_000 })
    // Otra foto puesta en su sitio: no se enseña como si fuera la suya.
    writeFileSync(join(proyecto, `brief/${carpetaFotos}/foto-1.png`), Buffer.from(png(20, 20, [0, 0, 0])))
    rmSync(join(proyecto, `brief/${carpetaFotos}/foto-2.png`))
    await v.keyboard.press('Escape')
    await v.locator('[data-hace="abrir-conversacion"]').click()
    await expect(mias.nth(0)).toContainText('Ha cambiado desde que la mandaste', { timeout: 30_000 })
    await expect(mias.nth(1)).toContainText('Ya no está en su sitio', { timeout: 30_000 })
    await captura(v, 'conversacion_con_fotos')
    expect(r.errores).toEqual([])
  } finally {
    await r.app.close().catch(() => undefined)
  }
})

test('de cero a una pieza con sus pruebas: carpeta vacía, encargo, permisos, visor, cerrar y retomar', async ({ carpeta }) => {
  test.setTimeout(240_000)
  const hecho = crearProyecto(join(carpeta, 'hecho'), 'completo')
  const mia = join(carpeta, 'mi-caja')
  mkdirSync(mia)
  const eq = equipo(carpeta, {
    entradas: {
      guion: { herramienta: 'escribir', entrada: { ruta: join(mia, 'cad.py'), contenido: 'import cadquery\n' } },
      pieza: { herramienta: 'terminal', entrada: { orden: 'python3 cad.py', descripcion: 'Saca la pieza y su conjunto' }, copia: ['banco.json', 'datasheets', 'parts'].map((x) => [join(hecho.proyecto, x), x]) },
      pruebas: { herramienta: 'terminal', entrada: { orden: 'talos submit request.json', descripcion: 'Pasa las pruebas' }, copia: [[join(hecho.proyecto, 'receipts', 'banco'), 'receipts/banco']] },
    },
  })
  let r = await eq.abrir()
  let cerrada = false
  try {
    let v = r.ventana
    // Sin proyecto: la caja ya dice qué falta, y no se puede enviar sin ello.
    await expect(v.locator('[data-sin-servicio="sin_proyecto"]')).toBeVisible({ timeout: 60_000 })
    await v.getByRole('button', { name: 'Encargo nuevo' }).click()
    await expect(caja(v)).toBeFocused()
    await caja(v).fill('Una caja para el sensor [pega:pide guion] [pega:pide pieza] [pega:pide pruebas]')
    await expect(v.locator('[data-sin-carpeta]')).toContainText('Falta la carpeta')
    await expect(v.getByRole('button', { name: 'Enviar' })).toBeDisabled()
    await captura(v, 'sin_carpeta')
    // La personal no vale, y lo dice.
    await dialogoDevuelve(r.app, eq.home)
    await v.locator('[data-hace="elegir-carpeta"]').click()
    await expect(v.locator('[data-carpeta-mal]')).toContainText('carpeta personal')
    await dialogoDevuelve(r.app, mia)
    await v.locator('[data-hace="elegir-carpeta"]').click().catch(() => undefined)
    await expect.poll(() => v.evaluate(() => (window as any).talos?.espacio?.proyecto ?? null).catch(() => null), { timeout: 60_000 }).toBe(mia)
    expect(await v.evaluate(() => (window as any).talos.espacio.estado)).toBe(join(eq.env.XDG_STATE_HOME, 'talos'))
    // Lo escrito sigue, y sigue siendo un encargo.
    await expect(caja(v)).toHaveValue(/^Una caja para el sensor/, { timeout: 60_000 })
    await expect(v.locator('[data-con-que="encargo"]')).toContainText('«mi-caja»')
    await captura(v, 'encargo')
    await caja(v).press('Enter')
    await expect(caja(v)).toHaveValue('', { timeout: 60_000 })

    const permiso = v.locator('[data-permiso]')
    for (const [que, fichero] of [['cad.py', 'cad.py'], ['python3 cad.py', 'banco.json'], ['talos submit', 'receipts/banco/fits.json']] as const) {
      await expect(permiso).toContainText(que, { timeout: 30_000 })
      expect(existsSync(join(mia, fichero)), `${fichero} antes del sí`).toBe(false)
      if (que === 'python3 cad.py') await captura(v, 'permiso')
      await v.waitForTimeout(700)
      await permiso.locator('[data-hace="permiso-si"]').click()
      await expect.poll(() => existsSync(join(mia, fichero))).toBe(true)
    }
    // El proyecto quedó preparado.
    expect(existsSync(join(mia, '.claude/skills/talos/SKILL.md'))).toBe(true)
    expect(readFileSync(join(mia, 'PROJECT.md'), 'utf8')).toBe(readFileSync(join(RAIZ, '..', 'skill', 'template', 'PROJECT.md'), 'utf8'))
    // La pieza y las pruebas salen solas.
    await expect(v.getByLabel('Piezas del conjunto')).toBeVisible({ timeout: 60_000 })
    await expect(v.locator('button[data-orden="fits"]').first()).toBeVisible({ timeout: 60_000 })
    const fila = v.locator('[data-agente]')
    await expect(fila).toContainText('espera tu mensaje')
    await captura(v, 'pieza_y_pruebas')

    // Cerrar con él trabajando: se pregunta; «seguir» no cierra.
    await caja(v).fill('Ahora más ancha [pega:tarda 120000]')
    await caja(v).press('Enter')
    await expect(fila).toContainText('trabajando')
    const [pid] = await pids(r.app)
    await contestarCierre(r.app, 0)
    await pulsarCerrar(r.app)
    await expect.poll(() => cierres(r.app)).toHaveLength(1)
    const [p] = await cierres(r.app)
    expect(p!.message).toContain('«Diseñador»')
    expect(p!.detail).toContain('«Retomar»')
    await v.waitForTimeout(500)
    expect(vivo(pid!)).toBe(true)
    await expect(fila).toContainText('trabajando')
    const fuera = r.app.waitForEvent('close', { timeout: 30_000 })
    await contestarCierre(r.app, 1)
    await pulsarCerrar(r.app).catch(() => undefined)
    await fuera
    cerrada = true
    expect(vivo(pid!), 'el agente se ha parado').toBe(false)

    // Al volver: está en recientes, el agente en la lista, y retomado sigue con la misma sesión.
    r = await eq.abrir()
    cerrada = false
    v = r.ventana
    await v.locator('[data-hace="abrir-reciente"]').first().click({ timeout: 60_000 }).catch(() => undefined)
    await esperarProyecto(v, mia)
    await v.locator('[data-hace="desplegar-sesiones"]').click()
    const guardada = v.locator('[data-agente]')
    await expect(guardada).toContainText('Diseñador')
    await guardada.locator('[data-hace="elegir-agente"]').click()
    await guardada.locator('[data-hace="retomar-agente"]').click()
    await expect(guardada).toContainText('espera tu mensaje', { timeout: 60_000 })
    await caja(v).fill('Sigue')
    await caja(v).press('Enter')
    await expect(v.locator('[data-ultima]')).toContainText('Recibido: Sigue', { timeout: 60_000 })
    await captura(v, 'retomado')
    const arranques = readFileSync(eq.registro, 'utf8').split('\n').filter((l) => l.includes('"arranca"')).map((l) => JSON.parse(l) as { retomar: boolean; sesion: string })
    expect(arranques.at(-1)!.retomar, 'el motor retoma su sesión').toBe(true)
    expect(arranques.at(-1)!.sesion).toBe(arranques[0]!.sesion)
    expect(r.errores).toEqual([])
    // Sin nadie a medias no se pregunta: cierra.
    await contestarCierre(r.app, 0)
    const otra = r.app.waitForEvent('close', { timeout: 30_000 })
    await pulsarCerrar(r.app).catch(() => undefined)
    await otra
    cerrada = true
  } finally {
    if (!cerrada) await r.app.close()
  }
})

test('lo que falta se dice antes de escribir, con su arreglo, y al arreglarlo se quita solo: sin cuenta y sin bubblewrap', async ({ carpeta }) => {
  test.setTimeout(180_000)
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const eq = equipo(carpeta, {}, { sinCuenta: true })
  const bwrap = eq.env.TALOS_BWRAP_BIN
  const guardado = readFileSync(bwrap)
  rmSync(bwrap)
  const antes = foto({ proyecto })
  const { app, ventana: v } = await eq.abrir(['--project', proyecto, '--state', estado])
  try {
    const problema = v.locator('[data-problema-de-la-cuenta]')
    const volver = () => v.evaluate(() => { window.dispatchEvent(new Event('focus')) })
    const inside = v.locator('[data-info-text]')
    await expect(problema).toHaveText('ninguna cuenta · Añadir una', { timeout: 60_000 })
    await expect(inside).toContainText('modelo de tu equipo')
    await captura(v, 'sin_cuenta')
    // Escribir igual no pierde el texto y dice lo mismo.
    await caja(v).fill('Hazme una caja')
    await caja(v).press('Enter')
    await expect(v.locator('[data-aviso-envio="sin_sesion"]')).toBeVisible()
    await expect(caja(v)).toHaveValue('Hazme una caja')
    // Con la cuenta puesta (lo que hará «Cuentas»), lo siguiente que falta: bubblewrap, con cómo instalarlo.
    eq.ponerCuenta()
    await volver()
    await expect(problema).toHaveText('ojo: Falta bubblewrap en este equipo', { timeout: 30_000 })
    await expect(inside).toContainText('sudo apt install bubblewrap')
    await expect(v.locator('[data-aviso-envio]'), 'lo que ya está arreglado no se sigue diciendo').toHaveCount(0)
    // Sin precio en la lista: no hay tope de gasto, y la caja lo dice en vez del campo.
    await expect(v.locator('[data-sin-precio]')).toBeVisible()
    await expect(v.locator('[data-hace="tope-de-gasto"]')).toHaveCount(0)
    await captura(v, 'sin_bwrap')
    writeFileSync(bwrap, guardado)
    chmodSync(bwrap, 0o755)
    await volver()
    await expect(problema).toHaveCount(0, { timeout: 30_000 })
    await caja(v).press('Enter')
    await expect(v.locator('[data-agente]')).toContainText('espera tu mensaje', { timeout: 60_000 })
    // «Nuevo agente» no es un encargo: no pone la plantilla en el proyecto. Con el motor, solo la habilidad de TALOS en
    // `.claude/skills/talos/`, para que pueda leer sus etapas (D-268).
    const nuevos = [...foto({ proyecto }).keys()].filter((k) => !antes.has(k))
    expect(nuevos.filter((k) => !/^proyecto\/\.claude(\/skills(\/talos(\/.*)?)?)?$/.test(k) && /skills|PROJECT|stages/.test(k))).toEqual([])
    expect(nuevos, 'la habilidad de TALOS, en el proyecto (D-268)').toContain('proyecto/.claude/skills/talos/SKILL.md')
  } finally {
    await app.close()
  }
})

test('with TALOS_DATA in another folder, the agent starts and its talos-mcp is told which one it is', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(join(carpeta, 'hecho'), 'completo')
  const eq = equipo(carpeta)
  const data = join(carpeta, 'other-data')
  const { app, ventana: v } = await lanzarApp(['--server', PEGA, '--project', proyecto, '--state', estado], { ...eq.env, TALOS_DATA: data })
  try {
    await esperarDibujo(v)
    await v.getByRole('button', { name: 'Encargo nuevo' }).click()
    await caja(v).fill('Un soporte')
    await v.getByRole('button', { name: 'Enviar', exact: true }).click()
    const started = () => readFileSync(eq.registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)).find((x) => x.que === 'arranca')
    await expect.poll(() => started()?.herramientas_talos.env.TALOS_DATA, { timeout: 60_000 }).toBe(data)
  } finally {
    await app.close()
  }
})
