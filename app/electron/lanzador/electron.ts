// El lanzador dentro de la aplicación Electron: un canal para las peticiones de la página (`talos:agentes`, con
// respuesta) y otro para los eventos (`talos:agentes:evento`). Solo atiende a la página de la ventana. Al cerrar la
// aplicación, para a todos los agentes por pasos antes de salir; si sale sin cerrar, SIGKILL a todos.
//
// Lo que fija la aplicación (nunca la página): la carpeta de datos (`<datos de la app>/agentes`), el programa `claude`
// (`TALOS_CLAUDE_BIN` o el del PATH), y lo de TALOS (`talos`, `talos-mcp`, la habilidad): sale de `programas.ts`.

import { app, ipcMain, safeStorage, type BrowserWindow, type IpcMainInvokeEvent } from 'electron'
import { accessSync, constants, existsSync, mkdtempSync, rmSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { delimiter, isAbsolute, join } from 'node:path'
import type { Respuesta } from '../../src/api/agentes.ts'
import type { Cifrador } from './cuentas.ts'
import { conexionParaFuera, ordenPreparar } from './conexion-mcp.ts'
import { Lanzador } from './lanzador.ts'
import { conDelante, dataFolderVariable, enElPath, type Programas } from '../programas.ts'
import type { Orden } from './perfil.ts'

export const CANAL_PETICIONES = 'talos:agentes'
export const CANAL_EVENTOS = 'talos:agentes:evento'

/** El primer `claude` ejecutable: `TALOS_CLAUDE_BIN`, el PATH, o `~/.local/bin` (donde lo deja el instalador). */
export function buscarClaude(env: Readonly<Record<string, string | undefined>>, home: string): string | null {
  const dado = env.TALOS_CLAUDE_BIN
  const candidatos = dado ? [dado] : [...(env.PATH ?? '').split(delimiter).filter((d) => isAbsolute(d)).map((d) => join(d, 'claude')), join(home, '.local', 'bin', 'claude')]
  for (const c of candidatos) {
    try {
      accessSync(c, constants.X_OK)
      return c
    } catch {
      // el siguiente
    }
  }
  return null
}

/** ¿Es un ejecutable? */
function ejecutable(ruta: string): boolean {
  try {
    accessSync(ruta, constants.X_OK)
    return true
  } catch {
    return false
  }
}

/**
 * El motor de TALOS (MOTOR.md §0): el de la aplicación (`motor.cjs`, junto a este fichero, con el Node de Electron). En pruebas,
 * `TALOS_ENGINE_BIN` (un ejecutable) lo cambia por uno de pega; fuera de ellas no se hace caso: el motor es siempre el de la app.
 */
export function buscarMotor(env: Readonly<Record<string, string | undefined>>, pruebas: boolean, dir: string): Orden | null {
  if (pruebas && env.TALOS_ENGINE_BIN) return isAbsolute(env.TALOS_ENGINE_BIN) && ejecutable(env.TALOS_ENGINE_BIN) ? { orden: env.TALOS_ENGINE_BIN, args: [], env: {} } : null
  const guion = join(dir, 'motor.cjs')
  return existsSync(guion) ? { orden: process.execPath, args: [guion], env: { ELECTRON_RUN_AS_NODE: '1' } } : null
}

/** `bwrap` para encerrar las órdenes del motor: el del PATH (en pruebas, `TALOS_BWRAP_BIN` lo cambia). */
export function buscarBwrap(env: Readonly<Record<string, string | undefined>>, pruebas: boolean): string | null {
  if (pruebas && env.TALOS_BWRAP_BIN) return isAbsolute(env.TALOS_BWRAP_BIN) && ejecutable(env.TALOS_BWRAP_BIN) ? env.TALOS_BWRAP_BIN : null
  return enElPath('bwrap', env.PATH)
}

/** `safeStorage` de Electron. En Linux, si solo hay el almacén «basic_text» (clave fija), cuenta como no disponible. */
const cifradorDelSistema: Cifrador = {
  disponible: () => {
    if (!safeStorage.isEncryptionAvailable()) return false
    if (process.platform === 'linux' && safeStorage.getSelectedStorageBackend() === 'basic_text') return false
    return true
  },
  cifrar: (texto) => safeStorage.encryptString(texto),
  descifrar: (datos) => safeStorage.decryptString(datos),
}

export interface Enganche {
  proyecto: () => { carpeta: string | null; estado: string | null }
  ventana: () => BrowserWindow | null
  /** ¿Es una URL de la página de la ventana? */
  esLaPagina: (url: string) => boolean
  pruebas: boolean
  programas: () => Programas
}

export function registrarLanzador(g: Enganche): Lanzador {
  const env = process.env
  const home = homedir()
  // En pruebas, nunca la carpeta de datos de verdad (ni su registro de agentes, que se limpia al arrancar).
  let temporal: string | null = null
  let datos: string
  if (g.pruebas) {
    datos = env.TALOS_AGENTS_DATA && isAbsolute(env.TALOS_AGENTS_DATA) ? env.TALOS_AGENTS_DATA : (temporal = mkdtempSync(join(tmpdir(), 'talos-agentes-')))
  } else datos = join(app.getPath('userData'), 'agentes')
  const deLaApp = (guion: string): Orden => ({ orden: process.execPath, args: [join(__dirname, guion)], env: { ELECTRON_RUN_AS_NODE: '1' } })
  const lz = new Lanzador({
    datos, home, relevo: deLaApp('relevo.cjs'), aparte: deLaApp('aparte.cjs'), habilidadTalos: g.programas().habilidad, entorno: env, cifrador: cifradorDelSistema, proyecto: g.proyecto,
    claude: () => buscarClaude(env, home),
    // Siempre el motor de TALOS (D-230): el camino de Claude Code queda en el lanzador, fuera del de la página.
    motor: () => buscarMotor(env, g.pruebas, __dirname),
    vigia: deLaApp('vigia.cjs'),
    bwrap: () => buscarBwrap(env, g.pruebas),
    // El Python de TALOS (con CadQuery) y `talos`, en la terminal encerrada del motor (D-276).
    programasEncierro: () => {
      const { python, talos } = g.programas()
      return { python, talos }
    },
    talosMcp: (): Orden | null => {
      const { talosMcp, ejecutores, path } = g.programas()
      if (!talosMcp) return null
      const { estado } = g.proyecto()
      return { orden: talosMcp, args: ejecutores ? ['--executors', ejecutores] : [], env: { PATH: conDelante(path, env.PATH), ...dataFolderVariable(env), ...(estado ? { TALOS_STATE: estado } : {}) } }
    },
    talos: () => {
      const { talos, ejecutores, path } = g.programas()
      return { orden: talos !== null, env: { PATH: conDelante(path, env.PATH), ...dataFolderVariable(env), ...(ejecutores ? { TALOS_EXECUTORS: ejecutores } : {}) } }
    },
    socat: () => enElPath('socat', env.PATH) !== null,
    ...(ordenPreparar(env.APPIMAGE) === 'talos setup' ? {} : { preparar: ordenPreparar(env.APPIMAGE) }),
  })
  const listo = lz.arrancar().then(
    (r) => {
      if (r.huerfanos > 0) console.error(`launcher: orphan agents stopped at start: ${r.huerfanos}`)
      if (r.registroRoto) console.error('launcher: the agent registry was broken; nothing was stopped')
    },
    (e) => console.error('launcher: it does not start', e),
  )

  const deLaPagina = (e: IpcMainInvokeEvent) => g.esLaPagina(e.senderFrame?.url ?? '')
  ipcMain.handle(CANAL_PETICIONES, async (e, m: unknown): Promise<Respuesta> => {
    if (!deLaPagina(e)) return { id: null, ok: false, error: { codigo: 'mensaje_no_valido', texto: 'Only the page of the app talks to the launcher.' } }
    // «Usar TALOS desde tu agente» (D-247): no es del lanzador; lo contesta esto con lo que ya sabe de los programas.
    if (m !== null && typeof m === 'object' && (m as { tipo?: unknown }).tipo === 'talos.conexion') {
      const id = typeof (m as { id?: unknown }).id === 'string' ? (m as { id: string }).id : null
      const { talosMcp, ejecutores } = g.programas()
      const { carpeta, estado } = g.proyecto()
      const r = conexionParaFuera({ talosMcp, ejecutores, empaquetada: app.isPackaged, env, home, proyecto: carpeta, estado, preparar: ordenPreparar(env.APPIMAGE) })
      return 'ok' in r ? { id, ok: true, dato: r.ok } : { id, ok: false, error: r.error }
    }
    await listo
    return lz.pedir(m)
  })
  lz.alEvento((ev) => {
    const v = g.ventana()
    if (!v || v.isDestroyed() || !g.esLaPagina(v.webContents.getURL())) return
    v.webContents.send(CANAL_EVENTOS, ev)
  })
  if (g.pruebas) (globalThis as Record<string, unknown>).__talosAgentes = { pids: () => lz.pids(), datos }

  // Al cerrar: interrumpir → 3 s → SIGTERM → 2 s → SIGKILL a todos, y después se deja salir.
  let cerrado = false
  let cerrando = false
  app.on('before-quit', (e) => {
    if (cerrado) return
    e.preventDefault()
    if (cerrando) return
    cerrando = true
    const salir = () => {
      if (cerrado) return
      cerrado = true
      clearTimeout(tope)
      if (temporal) rmSync(temporal, { recursive: true, force: true })
      app.quit()
    }
    // Si algo se cuelga, no se espera más que los dos plazos y un margen; lo que quede, SIGKILL.
    const tope = setTimeout(() => {
      lz.matarTodoYa()
      salir()
    }, 8000)
    void listo.then(() => lz.cerrarTodo()).catch((err) => console.error('launcher: closing', err)).finally(salir)
  })
  process.on('exit', () => lz.matarTodoYa())
  return lz
}
