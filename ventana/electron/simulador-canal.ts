// El canal entre la página y el generador de simulaciones (electron/simulador.ts). Todo lo suyo está aquí: sus mensajes,
// lo que pregunta al servicio para comprobar los ids y su cierre al salir de la app.

import { app, ipcMain, type BrowserWindow, type IpcMainInvokeEvent } from 'electron'
import { join } from 'node:path'
import type { Pedido } from './cadena.ts'
import { conDelante, type Programas } from './programas.ts'
import { buscarGenerador, Generador, type Contesta } from './simulador.ts'
import { idioma, t as tr } from '../src/idioma/idioma.ts'

const CANAL = 'talos:simulaciones'
/** Cada cuánto se cuenta a la página por dónde va, como mucho. */
const CADA_MS = 100

export function registrarSimulador(o: {
  programas: () => Programas
  proyecto: () => string | null
  /** La carpeta de estado de TALOS: donde están los trabajos con los que se hizo cada recibo. */
  estado: () => string
  servicio: () => { url: string; clave: string } | null
  ventana: () => BrowserWindow | null
  deLaPagina: (e: IpcMainInvokeEvent) => boolean
}): Generador {
  let reloj: NodeJS.Timeout | null = null
  const contar = () => {
    reloj = null
    const v = o.ventana()
    if (v && !v.isDestroyed()) v.webContents.send(`${CANAL}:estado`, g.ahora())
  }
  const g = new Generador({
    donde: () => buscarGenerador(o.programas()),
    env: process.env,
    proyecto: o.proyecto,
    piezas: async (conjunto) => {
      const s = o.servicio()
      if (!s) throw new Error('sin servicio')
      const r = await fetch(`${s.url}/api/v1/conjuntos/${encodeURIComponent(conjunto)}`, { headers: { Authorization: `Bearer ${s.clave}` }, signal: AbortSignal.timeout(20_000) })
      if (r.status === 404 || r.status === 400) return null
      if (!r.ok) throw new Error(`el servicio contestó ${r.status}`)
      const c = (await r.json()) as { id?: unknown; conjunto?: { piezas?: unknown } }
      if (c.id !== conjunto) return null
      return Array.isArray(c.conjunto?.piezas) ? c.conjunto.piezas.flatMap((p: unknown) => (typeof (p as { id?: unknown } | null)?.id === 'string' ? [(p as { id: string }).id] : [])) : []
    },
    previas: (p, proyecto) => {
      const { talos, ejecutores, path } = o.programas()
      // Solo las tensiones salen de pruebas anteriores. Sin la orden `talos` no se repite nada: el generador dice qué falta.
      if (p.tipo !== 'elementos_finitos' || talos === null) return null
      const pedido: Pedido = { proyecto, conjunto: p.conjunto, estado: o.estado(), talos, ejecutores }
      return {
        programa: process.execPath, args: [join(__dirname, 'cadena.cjs'), JSON.stringify(pedido)],
        env: { ...process.env, ELECTRON_RUN_AS_NODE: '1', PATH: conDelante(path, process.env.PATH), TALOS_ESTADO: pedido.estado, TALOS_VENTANA_IDIOMA: idioma() },
      }
    },
    avisar: () => { reloj ??= setTimeout(contar, CADA_MS) },
  })
  const NO = (): Contesta => ({ ok: false, codigo: 'peticion_mala', texto: tr('resto.sim.soloVentana') })
  ipcMain.handle(`${CANAL}:que-puede`, (e) => (o.deLaPagina(e) ? g.quePuede() : NO()))
  ipcMain.handle(`${CANAL}:ahora`, (e) => (o.deLaPagina(e) ? { ...g.ahora(), turno: g.turno } : NO()))
  ipcMain.handle(`${CANAL}:generar`, (e, x: unknown, turno: unknown) => (o.deLaPagina(e) ? g.generar(x, turno) : NO()))
  ipcMain.handle(`${CANAL}:cancelar`, async (e) => {
    if (!o.deLaPagina(e)) return NO()
    await g.cancelar()
    return { ok: true }
  })
  // Al cerrar, la app espera a que salga lo que se esté generando (SIGTERM y, a los 2 s, SIGKILL) y entonces sale. Convive
  // con el `before-quit` de main.ts (los servicios): cada uno corta la salida mientras lo suyo siga vivo.
  app.on('before-quit', (e) => {
    if (!g.hayVivos()) return
    e.preventDefault()
    void g.parar().then(() => app.quit())
  })
  process.on('exit', () => g.matar())
  return g
}
