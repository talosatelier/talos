// La app con el servidor de verdad (talos-ventana, en Rust) sobre un proyecto de verdad. Solo corre si se le dan:
//
//   TALOS_REAL_SERVER=<ruta de talos-ventana> TALOS_REAL_PROJECT=<carpeta> [TALOS_REAL_STATE=<carpeta>] \
//     npx playwright test --config pruebas/electron/playwright.config.ts servidor-real
//
// Sin esas variables se salta (el repo no lleva proyectos reales). Solo lee el proyecto y el estado.
import { expect, test } from '@playwright/test'
import { esperarDibujo, lanzarApp, vivo } from './ayuda.ts'

const servidor = process.env.TALOS_REAL_SERVER ?? ''
const proyecto = process.env.TALOS_REAL_PROJECT ?? ''
const estado = process.env.TALOS_REAL_STATE ?? ''

test.skip(servidor === '' || proyecto === '', 'sin TALOS_REAL_SERVER y TALOS_REAL_PROJECT')

test('con el servidor de verdad: arranca, dibuja cada conjunto, abre un resultado y lo cierra todo al salir', async () => {
  // Un proyecto de verdad puede tener muchos conjuntos (el del T-rex, 9; con la máquina cargada, más de 90 s).
  test.setTimeout(600_000)
  const args = ['--project', proyecto, '--server', servidor]
  if (estado !== '') args.push('--state', estado)
  const { app, ventana, errores } = await lanzarApp(args)
  try {
    await esperarDibujo(ventana)
    await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible()
    await expect(ventana.locator('[data-versiones]')).not.toContainText('pega')
    // Cada conjunto del proyecto se abre y se dibuja (o dice por qué no).
    const sel = ventana.getByRole('combobox', { name: 'Conjunto' })
    const ids = await sel.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value))
    expect(ids.length).toBeGreaterThan(0)
    const vistos: string[] = []
    for (const id of ids) {
      if (ids.length > 1) await sel.selectOption(id)
      await ventana.waitForFunction((i) => {
        const p = (window as any).__talosPruebas
        return (!!p && !!p.dibujable && p.dibujable.entrada.clave === i && p.versionDibujada >= 1) || document.querySelector('[data-vacio]:not([data-vacio="cargando"])') !== null
      }, id, { timeout: 60_000 })
      const n = await ventana.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length)
      const sinMalla = await ventana.locator('[data-sin-malla]').count()
      vistos.push(`${id}: ${n} cuerpos, ${sinMalla} sin malla`)
      // Con TALOS_SCREENSHOTS=<carpeta>, una captura de cada conjunto (para mirarla, no para comparar).
      if (process.env.TALOS_SCREENSHOTS) await ventana.screenshot({ path: `${process.env.TALOS_SCREENSHOTS}/real_${id}.png` })
    }
    process.stdout.write(`conjuntos vistos con el servidor de verdad: ${vistos.join('; ')}\n`)
    // Un resultado del conjunto se abre y enseña lo que no cubre.
    const fila = ventana.locator('button[data-recibo][data-pieza=""]').first()
    if ((await fila.count()) > 0) {
      await fila.click()
      await expect(ventana.locator('[data-recibo-abierto]')).toBeVisible()
      await expect(ventana.locator('[data-apartado="no_cubre"]')).toBeVisible()
    }
    const bloqueadas = await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())
    expect(bloqueadas).toEqual([])
    expect(errores).toEqual([])
  } finally {
    const pid: number | null = await app.evaluate(() => (globalThis as any).__talos.servidorPid()).catch(() => null)
    await app.close()
    if (pid !== null) {
      const t0 = Date.now()
      while (vivo(pid) && Date.now() - t0 < 5000) await new Promise((r) => setTimeout(r, 100))
      expect(vivo(pid), `el servicio ${pid} sigue vivo`).toBe(false)
    }
  }
})
