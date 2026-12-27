// «Usar TALOS desde tu agente» (MOTOR.md §5, D-247): cómo arranca otro programa (Claude Code, Codex, Grok Build…) el `talos-mcp` de
// este equipo para el proyecto abierto. Lo pide la página (`talos.conexion`) y lo contesta electron.ts sin pasar por el lanzador:
// no arranca nada ni toca el disco.
//
// Empaquetada, el `talos-mcp` del paquete no vale: el AppImage se monta en una ruta distinta cada vez. Vale la copia que deja
// «preparar» en la carpeta de datos (`<data>/bin/talos-mcp`, lo mismo que dice `talos setup` al acabar).

import { accessSync, constants, statSync } from 'node:fs'
import { isAbsolute, join } from 'node:path'
import { paraTerminal } from '../../src/dominio/trae-tu-agente.ts'
import { carpetaDeDatos, dataFolderVariable } from '../programas.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

type Entorno = Readonly<Record<string, string | undefined>>

export interface ConexionMcp {
  orden: string
  args: string[]
  env: Record<string, string>
  proyecto: string
}

export interface DeDondeConexion {
  /** El `talos-mcp` que usa la aplicación (sin empaquetar: el del repo) y su fichero de ejecutores. */
  talosMcp: string | null
  ejecutores: string | null
  empaquetada: boolean
  env: Entorno
  home: string
  /** El proyecto abierto y su carpeta de estado. */
  proyecto: string | null
  estado: string | null
  /** La orden con la que se prepara TALOS, para decirla si falta (`'<AppImage>' setup`, `/usr/bin/talos setup` o `talos setup`). */
  preparar: string
}

const ejecutable = (r: string): boolean => {
  try {
    accessSync(r, constants.X_OK)
    return statSync(r).isFile()
  } catch {
    return false
  }
}

/**
 * La orden que prepara TALOS en este equipo, para pegarla en una terminal: el AppImage, escapado para sh (H9), o `talos`. The one of the .deb,
 * whole: `setup` says to put its folder first on the PATH, and the `talos` that a version before left there only sets up that version.
 */
export function ordenPreparar(appimage: string | undefined, app: string = process.execPath): string {
  if (appimage) return `${paraTerminal(appimage)} setup`
  return app.startsWith('/opt/TALOS/') ? '/usr/bin/talos setup' : 'talos setup'
}

export function conexionParaFuera(d: DeDondeConexion): { ok: ConexionMcp } | { error: { codigo: 'no_existe' | 'sin_talos'; texto: string } } {
  if (!d.proyecto || !isAbsolute(d.proyecto)) return { error: { codigo: 'no_existe', texto: tr('resto.mcp.abreProyecto') } }
  let orden: string | null
  const args: string[] = []
  if (d.empaquetada) {
    const bin = join(carpetaDeDatos(d.env, d.home), 'bin', 'talos-mcp')
    orden = ejecutable(bin) ? bin : null
    if (!orden) return { error: { codigo: 'sin_talos', texto: tr('resto.mcp.prepara', { orden: d.preparar, ruta: join(carpetaDeDatos(d.env, d.home), 'bin') }) } }
  } else {
    orden = d.talosMcp && isAbsolute(d.talosMcp) && ejecutable(d.talosMcp) ? d.talosMcp : null
    if (!orden) return { error: { codigo: 'sin_talos', texto: tr('resto.mcp.sinMcp') } }
    if (d.ejecutores) args.push('--executors', d.ejecutores)
  }
  args.push('--root', d.proyecto)
  // La misma carpeta de estado que la ventana: si no, los trabajos de tu agente no saldrían en ella.
  // And the same data folder, if it is another one: that agent does not have the app's variables.
  return { ok: { orden, args, env: { ...(d.estado ? { TALOS_STATE: d.estado } : {}), ...dataFolderVariable(d.env) }, proyecto: d.proyecto } }
}
