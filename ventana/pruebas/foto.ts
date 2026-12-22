// Lo que hay en varias carpetas, para comparar antes y después: de cada cosa, qué es, sus permisos y su contenido (huella).
import { createHash } from 'node:crypto'
import { lstatSync, readdirSync, readFileSync, readlinkSync } from 'node:fs'
import { join } from 'node:path'

export function foto(raices: Record<string, string>): Map<string, string> {
  const r = new Map<string, string>()
  const ver = (k: string, ruta: string, esRaiz: boolean) => {
    const s = lstatSync(ruta)
    const modo = (s.mode & 0o777).toString(8)
    if (s.isDirectory()) {
      const dentro = readdirSync(ruta)
      if (!esRaiz) r.set(k, `carpeta ${modo}${dentro.length === 0 ? ' vacía' : ''}`)
      for (const n of dentro) ver(`${k}/${n}`, join(ruta, n), false)
    } else if (s.isSymbolicLink()) r.set(k, `enlace a ${readlinkSync(ruta)}`)
    else if (s.isFile()) r.set(k, `fichero ${modo} ${s.size} B ${createHash('sha1').update(readFileSync(ruta)).digest('hex').slice(0, 8)}`)
    else r.set(k, 'otro')
  }
  for (const [n, c] of Object.entries(raices)) ver(n, c, true)
  return r
}
