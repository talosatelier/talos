// Lo común del canal entre la página y un programa aparte (`programa-aparte.ts`): sus mensajes, contar por dónde va, lo que
// se pregunta al servicio para comprobar los ids y su cierre al salir de la app.

import { app, ipcMain, type BrowserWindow, type IpcMainInvokeEvent } from 'electron'
import { no } from './programa-aparte.ts'
import { t as tr } from '../src/idioma/idioma.ts'

/** Cada cuánto se cuenta a la página por dónde va, como mucho. */
const CADA_MS = 100

export interface Ventana {
  ventana: () => BrowserWindow | null
  deLaPagina: (e: IpcMainInvokeEvent) => boolean
}

interface Programa {
  turno: number
  ahora: () => object
  quePuede: () => Promise<unknown>
  cancelar: () => Promise<void>
  parar: () => Promise<void>
  hayVivos: () => boolean
  matar: () => void
}

/** Los ids de las piezas de ese conjunto del proyecto abierto, o null si no hay tal conjunto. */
export async function piezasDe(s: { url: string; clave: string } | null, conjunto: string): Promise<string[] | null> {
  const solidos = await solidosDe(s, conjunto)
  return solidos && [...solidos.keys()]
}

/** The same, each with its solid as the assembly says it (null if it does not). */
export async function solidosDe(s: { url: string; clave: string } | null, conjunto: string): Promise<Map<string, string | null> | null> {
  if (!s) throw new Error('no service')
  const r = await fetch(`${s.url}/api/v1/assemblies/${encodeURIComponent(conjunto)}`, { headers: { Authorization: `Bearer ${s.clave}` }, signal: AbortSignal.timeout(20_000) })
  if (r.status === 404 || r.status === 400) return null
  if (!r.ok) throw new Error(`the service replied ${r.status}`)
  const c = (await r.json()) as { id?: unknown; assembly?: { parts?: unknown } }
  if (c.id !== conjunto) return null
  const parts = (Array.isArray(c.assembly?.parts) ? c.assembly.parts : []) as ({ id?: unknown; solid?: unknown } | null)[]
  return new Map(parts.flatMap((p) => (typeof p?.id === 'string' ? [[p.id, typeof p.solid === 'string' ? p.solid : null]] : [])))
}

/** `crear` recibe con qué avisar de cada cambio; `ordenes`, lo que se le puede pedir además de lo de todos. */
export function registrarPrograma<G extends Programa>(
  canal: string, o: Ventana, crear: (avisar: () => void) => G, ordenes: (g: G) => Record<string, (...args: unknown[]) => unknown>,
): G {
  let reloj: NodeJS.Timeout | null = null
  const contar = () => {
    reloj = null
    const v = o.ventana()
    if (v && !v.isDestroyed()) v.webContents.send(`${canal}:estado`, g.ahora())
  }
  const g = crear(() => { reloj ??= setTimeout(contar, CADA_MS) })
  const todas: Record<string, (...args: unknown[]) => unknown> = {
    'que-puede': () => g.quePuede(),
    ahora: () => ({ ...g.ahora(), turno: g.turno }),
    cancelar: async () => {
      await g.cancelar()
      return { ok: true }
    },
    ...ordenes(g),
  }
  for (const [nombre, hacer] of Object.entries(todas)) {
    ipcMain.handle(`${canal}:${nombre}`, (e, ...args: unknown[]) => (o.deLaPagina(e) ? hacer(...args) : no('peticion_mala', tr('resto.sim.soloVentana'))))
  }
  cerrarConLaApp(g)
  return g
}

/**
 * Al cerrar, la app espera a que salga lo que se esté haciendo (SIGTERM y, si no hace caso en su plazo, SIGKILL) y entonces sale. Convive
 * con el `before-quit` de main.ts (los servicios) y con el de otro programa: cada uno corta la salida mientras lo suyo
 * siga vivo.
 */
export function cerrarConLaApp(g: Pick<Programa, 'hayVivos' | 'parar' | 'matar'>): void {
  app.on('before-quit', (e) => {
    if (!g.hayVivos()) return
    e.preventDefault()
    void g.parar().then(() => app.quit())
  })
  process.on('exit', () => g.matar())
}
