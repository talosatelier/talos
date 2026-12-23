// «Abrir otro proyecto» y el tema oscuro con el servidor de verdad (talos-ventana, en Rust) sobre dos proyectos de
// verdad. Solo corre si se le dan:
//
//   TALOS_REAL_SERVIDOR=<talos-ventana> TALOS_REAL_PROYECTO=<carpeta> [TALOS_REAL_ESTADO=<carpeta>] \
//   TALOS_REAL_PROYECTO_2=<otra carpeta> [TALOS_REAL_ESTADO_2=<carpeta>] \
//     npx playwright test --config pruebas/electron/playwright.config.ts ajustes-real
//
// Con TALOS_CAPTURAS=<carpeta> deja la app entera en oscuro con cada proyecto, a 1920×1080 y a 1440×900.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { tmpdir } from 'node:os'
import { esperarDibujo, expect, lanzarApp, test, vivo } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const servidor = process.env.TALOS_REAL_SERVIDOR ?? ''
const p1 = process.env.TALOS_REAL_PROYECTO ?? ''
const e1 = process.env.TALOS_REAL_ESTADO ?? ''
const p2 = process.env.TALOS_REAL_PROYECTO_2 ?? ''
const e2 = process.env.TALOS_REAL_ESTADO_2 ?? ''
const capturas = process.env.TALOS_CAPTURAS ?? ''

test.skip(servidor === '' || p1 === '' || p2 === '', 'sin TALOS_REAL_SERVIDOR, TALOS_REAL_PROYECTO y TALOS_REAL_PROYECTO_2')

const nombre = (p: string) => basename(dirname(p))

for (const tamano of ['1920x1080', '1440x900']) {
  test(`servidor de verdad, en oscuro a ${tamano}: abrir el otro proyecto con el diálogo; el servicio viejo muere`, async () => {
    test.setTimeout(600_000)
    const datos = mkdtempSync(join(tmpdir(), 'talos-ventana-datos-real-'))
    mkdirSync(datos, { recursive: true })
    writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ formato: 'talos-ventana-ajustes/1', tema: 'oscuro', acento: 'azul', letra: 'normal' }))
    const args = ['--proyecto', p1, '--servidor', servidor, '--tamano', tamano]
    if (e1 !== '') args.push('--estado', e1)
    const { app, ventana, errores } = await lanzarApp(args, { TALOS_VENTANA_DATOS: datos })
    try {
      await esperarDibujo(ventana)
      await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 60_000 })
      expect(await ventana.evaluate(() => document.documentElement.dataset.tema)).toBe('oscuro')
      await ventana.waitForTimeout(800)
      if (capturas) await ventana.screenshot({ path: `${capturas}/app_oscuro_${nombre(p1)}_${tamano}.png` })
      const pid1 = await app.evaluate(() => (globalThis as any).__talos.servidorPid() as number)
      // El diálogo del sistema, sustituido: elige el segundo proyecto. Su estado, el de la convención o el dado.
      await app.evaluate(({ dialog }, r) => {
        dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: [r] })) as any
      }, p2)
      await ventana.locator('[data-hace="abrir-ajustes"]').click()
      await ventana.getByRole('dialog', { name: 'Ajustes' }).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
      await ventana.locator('[data-hace="abrir-proyecto"]').click()
      await expect.poll(() => ventana.evaluate(() => (window as any).talos?.espacio?.proyecto ?? null).catch(() => null), { timeout: 120_000 }).toBe(p2)
      await expect.poll(() => ventana.evaluate(() => {
        const p = (window as any).__talosPruebas
        return !!p && p.versionDibujada >= 1 && p.primeraImagen !== null
      }).catch(() => false), { timeout: 120_000 }).toBe(true)
      const t0 = Date.now()
      while (vivo(pid1) && Date.now() - t0 < 10_000) await new Promise((r) => setTimeout(r, 100))
      expect(vivo(pid1), `el servicio viejo ${pid1} sigue vivo`).toBe(false)
      const vivos = await app.evaluate(() => (globalThis as any).__talos.hijos() as number[])
      expect(vivos).toHaveLength(1)
      const espacio = await ventana.evaluate(() => (window as any).talos.espacio)
      process.stdout.write(`abierto con el servidor de verdad: ${espacio.proyecto} · estado ${espacio.estado} (${espacio.origenEstado})\n`)
      if (e2 !== '') expect(espacio.estado).toBe(e2)
      await expect(ventana.locator('[data-servicio="conectado"]')).toBeVisible({ timeout: 60_000 })
      await expect(ventana.locator('[data-versiones]')).not.toContainText('pega')
      await ventana.waitForTimeout(800)
      if (capturas) await ventana.screenshot({ path: `${capturas}/app_oscuro_${nombre(p2)}_${tamano}.png` })
      expect(await app.evaluate(() => (globalThis as any).__talos.bloqueadas.slice())).toEqual([])
      expect(errores).toEqual([])
    } finally {
      const pid: number | null = await app.evaluate(() => (globalThis as any).__talos.servidorPid()).catch(() => null)
      await app.close()
      rmSync(datos, { recursive: true, force: true })
      if (pid !== null) {
        const t0 = Date.now()
        while (vivo(pid) && Date.now() - t0 < 5000) await new Promise((r) => setTimeout(r, 100))
        expect(vivo(pid), `el servicio ${pid} sigue vivo`).toBe(false)
      }
    }
  })
}
