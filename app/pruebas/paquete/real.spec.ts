// El paquete con un proyecto de verdad (solo lo lee): dibuja un conjunto y abre una simulación, con capturas para
// mirarlas (no para comparar), y mientras corre mira con `ss` que ningún proceso de la app tenga una conexión que no
// sea de 127.0.0.1 (D-009). Solo corre si se le dan:
//
//   TALOS_PAQUETE_EJECUTABLE=<AppImage> TALOS_REAL_PROYECTO=<carpeta> [TALOS_REAL_ESTADO=<carpeta>]
//   TALOS_REAL_CONJUNTO=<id> [TALOS_REAL_SIMULACION=<conjunto>/<simulación>] [TALOS_CAPTURAS=<carpeta>]
import { execFileSync } from 'node:child_process'
import { readdirSync, readFileSync, readlinkSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { servicio } from '../electron/ayuda-espacio.ts'
import { EJECUTABLE, esperarDibujo, expect, lanzarApp, test, vivo } from '../electron/ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const proyecto = process.env.TALOS_REAL_PROYECTO ?? ''
const estado = process.env.TALOS_REAL_ESTADO ?? ''
const conjunto = process.env.TALOS_REAL_CONJUNTO ?? ''
const [simConjunto, simId] = (process.env.TALOS_REAL_SIMULACION ?? '/').split('/')
const capturas = process.env.TALOS_CAPTURAS ?? ''

test.skip(!EJECUTABLE || proyecto === '' || conjunto === '', 'sin TALOS_PAQUETE_EJECUTABLE, TALOS_REAL_PROYECTO y TALOS_REAL_CONJUNTO')

/** Los pid vivos de la app: los que corren desde la carpeta del paquete (exe o línea de órdenes) y el servicio. */
function pidsDeLaApp(raiz: string): Set<number> {
  const r = new Set<number>()
  for (const d of readdirSync('/proc')) {
    if (!/^\d+$/.test(d)) continue
    try {
      let exe = ''
      try {
        exe = readlinkSync(`/proc/${d}/exe`)
      } catch {
        // proceso aislado: su línea de órdenes basta
      }
      if (exe.startsWith(raiz) || readFileSync(`/proc/${d}/cmdline`, 'utf8').startsWith(raiz)) r.add(Number(d))
    } catch {
      // ya salió
    }
  }
  return r
}

// Dirección propia: solo bucle local (escuchar en 0.0.0.0 o * ya sería abrirse a la red). La del otro lado puede
// ser además «cualquiera» (`*`, `0.0.0.0:*`, `[::]:*`): la de un socket que escucha o sin conectar.
const LOCAL = /^(127\.\d+\.\d+\.\d+|\[::1\]|\[::ffff:127\.\d+\.\d+\.\d+\])(:|%|$)/
const OTRO_LADO = /^(127\.\d+\.\d+\.\d+|\[::1\]|\[::ffff:127\.\d+\.\d+\.\d+\]|\*|0\.0\.0\.0|\[::\])(:|%|$)/

test('con un proyecto de verdad: dibuja el conjunto, abre la simulación y nada habla fuera de 127.0.0.1', async () => {
  test.setTimeout(600_000)
  const args = ['--proyecto', proyecto, '--tamano', '1920x1080']
  if (estado !== '') args.push('--estado', estado)
  const { app, ventana, errores } = await lanzarApp(args)
  const raiz = dirname(await app.evaluate(() => process.resourcesPath))
  const vistos = new Set<string>()
  const ajenos = new Set<string>()
  let muestras = 0
  let mirando = true
  const mirar = (async () => {
    while (mirando) {
      const pids = pidsDeLaApp(raiz)
      const sp = await servicio(app).catch(() => null)
      if (sp) pids.add(sp)
      for (const l of execFileSync('ss', ['-tuanpH'], { encoding: 'utf8' }).split('\n')) {
        const pid = [...l.matchAll(/pid=(\d+)/g)].map((m) => Number(m[1])).find((p) => pids.has(p))
        if (pid === undefined) continue
        const c = l.trim().split(/\s+/)
        const linea = `${c[0]} ${c[1]} local=${c[4]} remoto=${c[5]}`
        vistos.add(linea)
        if (!LOCAL.test(c[4] ?? '') || !OTRO_LADO.test(c[5] ?? '')) ajenos.add(l.trim())
      }
      muestras++
      await new Promise((r) => setTimeout(r, 250))
    }
  })()
  try {
    await esperarDibujo(ventana)
    const sp = (await servicio(app))!
    expect(readlinkSync(`/proc/${sp}/exe`)).toBe(join(raiz, 'resources', 'talos-ventana'))
    const sel = ventana.locator('select[data-hace="elegir-conjunto"]')
    const dibujado = (id: string) => ventana.waitForFunction((i) => {
      const p = (window as any).__talosPruebas
      return !!p && !!p.dibujable && p.dibujable.entrada.clave === i && p.versionDibujada >= 1 && p.primeraImagen !== null
    }, id, { timeout: 300_000 })
    const quieto = () => ventana.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))))
    await sel.selectOption(conjunto)
    await dibujado(conjunto)
    await quieto()
    await ventana.mouse.move(5, 5)
    if (capturas) await ventana.screenshot({ path: join(capturas, `paquete_${conjunto}.png`) })
    const cuerpos = await ventana.evaluate(() => (window as any).__talosPruebas.visor.idsDeCuerpos().length)
    expect(cuerpos).toBeGreaterThan(0)
    if (simId) {
      await sel.selectOption(simConjunto!)
      await dibujado(simConjunto!)
      const apartado = ventana.getByRole('complementary', { name: 'Pruebas y notas' }).locator('[data-apartado="simulaciones"]')
      for (const g of await apartado.locator('[data-hace="desplegar-tipo"][aria-expanded="false"]').all()) await g.click()
      await apartado.locator(`button[data-simulacion="${simId}"]`).click()
      await ventana.waitForFunction((i) => (window as any).__talosPruebas.visor.simulacionAbierta()?.id === i, simId, { timeout: 300_000 })
      await quieto()
      await ventana.mouse.move(5, 5)
      await ventana.waitForTimeout(500)
      if (capturas) await ventana.screenshot({ path: join(capturas, `paquete_${simId}.png`) })
    }
    expect(await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())).toEqual([])
    expect(errores).toEqual([])
    process.stdout.write(`real: ${cuerpos} cuerpos en ${conjunto}; ${muestras} muestras de ss\n`)
  } finally {
    mirando = false
    await mirar
    const sp = await servicio(app).catch(() => null)
    await app.close()
    if (sp) {
      const t0 = Date.now()
      while (vivo(sp) && Date.now() - t0 < 5000) await new Promise((r) => setTimeout(r, 100))
      expect(vivo(sp), `el servicio ${sp} sigue vivo`).toBe(false)
    }
    if (capturas) writeFileSync(join(capturas, 'paquete_conexiones.txt'), `${muestras} muestras de \`ss -tuanp\` (cada 250 ms, también lo que escucha) de los procesos de la app:\n${[...vistos].sort().join('\n')}\n`)
  }
  expect([...ajenos], 'conexiones fuera de 127.0.0.1').toEqual([])
})
