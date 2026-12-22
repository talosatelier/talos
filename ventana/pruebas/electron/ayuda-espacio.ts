// Lo que comparten las pruebas de ajustes y de «abrir otro proyecto» con la app de verdad.
import { spawn } from 'node:child_process'
import { accessSync, constants, mkdirSync, readdirSync, readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import type { ElectronApplication, Page } from '@playwright/test'
import { EJECUTABLE, expect, RAIZ, SIN_PANTALLA, vivo } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
export const hoja = (v: Page) => v.getByRole('dialog', { name: 'Ajustes' })

/** El diálogo de carpetas del sistema, sustituido: devuelve `ruta` (o cancela con null) y apunta cuántas veces se abrió. */
export async function dialogoDevuelve(app: ElectronApplication, ruta: string | null): Promise<void> {
  await app.evaluate(({ dialog }, r) => {
    const g = globalThis as any
    g.__dialogos = g.__dialogos ?? 0
    dialog.showOpenDialog = (async () => {
      g.__dialogos++
      return r === null ? { canceled: true, filePaths: [] } : { canceled: false, filePaths: [r] }
    }) as any
  }, ruta)
}
export const servicio = (app: ElectronApplication) => app.evaluate(() => (globalThis as any).__talos.servidorPid() as number | null)
export const hijos = (app: ElectronApplication) => app.evaluate(() => (globalThis as any).__talos.hijos() as number[])
export const espacioDeLaPagina = (v: Page) => v.evaluate(() => (window as any).talos.espacio)

export async function esperarMuerto(pid: number): Promise<void> {
  const t0 = Date.now()
  while (vivo(pid) && Date.now() - t0 < 10_000) await new Promise((r) => setTimeout(r, 100))
  expect(vivo(pid), `el servicio viejo ${pid} sigue vivo`).toBe(false)
}

export async function abrirEspacio(v: Page): Promise<void> {
  if ((await hoja(v).count()) === 0) await v.locator('[data-hace="abrir-ajustes"]').click()
  await hoja(v).locator('[data-hace="seccion-ajustes"][data-seccion="espacio"]').click()
}

/** Espera a que la ventana se haya recargado con `proyecto` abierto y dibujado. */
export async function esperarProyecto(v: Page, proyecto: string): Promise<void> {
  // La página se recarga (dos veces: «arrancando…» y la buena): se pregunta hasta que contesta la nueva.
  await expect.poll(() => v.evaluate(() => (window as any).talos?.espacio?.proyecto ?? null).catch(() => null), { timeout: 60_000 }).toBe(proyecto)
  await expect.poll(() => v.evaluate(() => {
    const p = (window as any).__talosPruebas
    return !!p && p.versionDibujada >= 1 && p.primeraImagen !== null
  }).catch(() => false), { timeout: 60_000 }).toBe(true)
}

/**
 * Los procesos vivos del servidor de pega `programa` lanzados con un --proyecto dentro de `carpeta` (leídos de /proc,
 * no de lo que dice la app): «pid proyecto».
 */
export function serviciosDe(carpeta: string, programa = 'servidor-cae.mjs'): string[] {
  const r: string[] = []
  for (const d of readdirSync('/proc')) {
    if (!/^\d+$/.test(d)) continue
    try {
      const argv = readFileSync(`/proc/${d}/cmdline`, 'utf8').split('\0')
      const i = argv.indexOf('--proyecto')
      if (i > 0 && (argv[i + 1] ?? '').startsWith(carpeta) && (argv[1] ?? '').endsWith(`/${programa}`)) r.push(`${d} ${argv[i + 1]}`)
    } catch {
      // ya salió
    }
  }
  return r
}

/**
 * Lanza la app como lo haría alguien desde la línea de órdenes (sin Playwright): para la segunda instancia, que no
 * abre ventana y sale. Devuelve su código de salida, o null si a los `plazo` ms sigue viva (y entonces se mata).
 */
/**
 * La app como proceso suelto (sin Playwright), con su salida entera desde el primer byte. Acaba cuando sale sola, cuando
 * su salida casa con `hasta` (entonces se le manda SIGTERM: `visto`) o, si no, a los `plazo` ms (SIGKILL; código null).
 */
export async function lanzarSuelta(args: string[], env: Record<string, string>, plazo = 60_000, hasta?: RegExp): Promise<{ codigo: number | null; salida: string; visto: boolean; senal: NodeJS.Signals | null }> {
  const electron = EJECUTABLE ?? (createRequire(import.meta.url)('electron') as unknown as string)
  const p = spawn(electron, [...(EJECUTABLE ? [] : [RAIZ]), ...SIN_PANTALLA, ...args], {
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_VENTANA_PRUEBAS: '1', TALOS_VENTANA_IDIOMA: 'es', ...env },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  let salida = ''
  let visto = false
  let senal: NodeJS.Signals | null = null
  const leer = (b: Buffer) => {
    salida += String(b)
    if (hasta && !visto && hasta.test(salida)) {
      visto = true
      p.kill('SIGTERM')
    }
  }
  p.stdout!.on('data', leer)
  p.stderr!.on('data', leer)
  const codigo = await new Promise<number | null>((listo) => {
    const reloj = setTimeout(() => {
      p.kill('SIGKILL')
      listo(null)
    }, plazo)
    p.once('exit', (c, s) => {
      clearTimeout(reloj)
      senal = s
      listo(c)
    })
  })
  return { codigo, salida, visto, senal }
}

/** ¿Se puede montar un sistema de ficheros FUSE sin administrador en este equipo? */
export const HAY_FUSE = (() => {
  try {
    accessSync('/dev/fuse', constants.W_OK)
    return (process.env.PATH ?? '').split(':').some((d) => ['fusermount3', 'fusermount'].some((p) => {
      try {
        accessSync(join(d, p), constants.X_OK)
        return true
      } catch {
        return false
      }
    }))
  } catch {
    return false
  }
})()

/**
 * Monta en `carpeta` (que se crea) un disco que no contesta, de verdad (`pruebas/herramientas/disco-parado.py`, FUSE).
 * «raiz»: `test -d` sobre él dice que sí y leerlo no acaba nunca; «nada»: no contesta ni a eso; `terco`: quien se queda
 * esperando no muere ni con SIGKILL. `soltar` lo quita (quien esperaba recibe un error).
 */
export async function discoParado(carpeta: string, modo: 'raiz' | 'nada', terco = false): Promise<{ soltar: () => Promise<void> }> {
  mkdirSync(carpeta)
  const p = spawn('python3', [join(RAIZ, 'pruebas', 'herramientas', 'disco-parado.py'), carpeta, modo, ...(terco ? ['terco'] : [])], { stdio: ['pipe', 'pipe', 'inherit'] })
  const salido = new Promise<void>((listo) => p.once('exit', () => listo()))
  await new Promise<void>((listo, no) => {
    p.stdout.once('data', () => listo())
    void salido.then(() => no(new Error('el disco parado no se ha montado')))
  })
  return {
    soltar: async () => {
      p.stdin.end()
      await salido
    },
  }
}

/** Lo que tarda en contestar el proceso principal, en ms (con un tope: si no contesta, Infinity). */
export async function tardaElPrincipal(app: ElectronApplication, tope = 2000): Promise<number> {
  const t0 = Date.now()
  const contesta = await Promise.race([app.evaluate(() => true).catch(() => false), new Promise<boolean>((r) => setTimeout(() => r(false), tope))])
  return contesta ? Date.now() - t0 : Infinity
}

/** Los procesos vivos con `texto` en su línea de órdenes (menos el que mira y el propio disco parado). */
export function procesosCon(texto: string): string[] {
  return readdirSync('/proc').filter((d) => /^\d+$/.test(d) && Number(d) !== process.pid).flatMap((d) => {
    try {
      const c = readFileSync(`/proc/${d}/cmdline`, 'utf8').split('\0').join(' ')
      return c.includes(texto) && !c.includes('disco-parado.py') ? [`${d} ${c}`] : []
    } catch {
      return []
    }
  })
}

/** Los procesos que están comprobando una carpeta (`utilityProcess`: su pedido no sale en la línea de órdenes) de la app `principal`. */
export function comprobadoresDe(principal: number): number[] {
  const padre = (pid: number) => {
    try {
      const s = readFileSync(`/proc/${pid}/stat`, 'utf8')
      return Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[1])
    } catch {
      return 0
    }
  }
  return procesosCon('--utility-sub-type=node.mojom.NodeService').map((l) => Number(l.split(' ')[0])).filter((pid) => {
    for (let p = padre(pid); p > 1; p = padre(p)) if (p === principal) return true
    return false
  })
}
