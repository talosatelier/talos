// El gemelo del AppImage para las pruebas que entran en el proceso principal: los mismos bytes dentro, salvo un fusible de
// Electron. Playwright (`_electron`) entra por `--inspect`, que en el paquete está apagado (configuracion.mjs): aquí se
// enciende solo ese. No se publica ni se instala; lo llama `empaquetar.sh --probar`:
//
//   node paquete/gemelo-de-pruebas.mjs <AppImage> <gemelo que se escribe>
//
// Sale con 1 si lo que cambia en el ejecutable no es justo un byte.
import { execFileSync } from 'node:child_process'
import { chmodSync, closeSync, mkdtempSync, openSync, readFileSync, rmSync, writeSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { flipFuses, FuseV1Options, FuseVersion } from '@electron/fuses'
import { getAppImageTools } from 'app-builder-lib/out/toolsets/linux.js'
import { Arch } from 'electron-builder'
import { HERRAMIENTAS_APPIMAGE } from './configuracion.mjs'

const [appimage, gemelo] = process.argv.slice(2).map((r) => resolve(r))
if (!appimage || !gemelo) {
  console.error('uso: node paquete/gemelo-de-pruebas.mjs <AppImage> <gemelo>')
  process.exit(2)
}
const tmp = mkdtempSync(join(dirname(gemelo), 'gemelo-'))
try {
  execFileSync(appimage, ['--appimage-extract'], { cwd: tmp, stdio: 'ignore' })
  const raiz = join(tmp, 'squashfs-root')
  const ejecutable = join(raiz, 'talos')
  const antes = readFileSync(ejecutable)
  await flipFuses(ejecutable, { version: FuseVersion.V1, [FuseV1Options.EnableNodeCliInspectArguments]: true })
  const despues = readFileSync(ejecutable)
  let distintos = antes.length === despues.length ? 0 : Infinity
  for (let i = 0; distintos < 2 && i < antes.length; i++) if (antes[i] !== despues[i]) distintos++
  if (distintos !== 1) throw new Error(`en el ejecutable cambian ${distintos} bytes (se espera 1: el fusible de --inspect)`)
  const lanzador = readFileSync(appimage).subarray(0, Number(execFileSync(appimage, ['--appimage-offset'], { encoding: 'utf8' }).trim()))
  const { mksquashfs } = await getAppImageTools(HERRAMIENTAS_APPIMAGE, Arch.x64)
  // Las opciones de electron-builder (out/targets/appimage/appImageUtil.js).
  execFileSync(mksquashfs, [raiz, gemelo, '-offset', String(lanzador.length), '-all-root', '-noappend', '-no-progress', '-quiet', '-no-xattrs', '-no-fragments'], { stdio: 'inherit' })
  const fd = openSync(gemelo, 'r+')
  writeSync(fd, lanzador, 0, lanzador.length, 0)
  closeSync(fd)
  chmodSync(gemelo, 0o755)
} catch (e) {
  console.error(`No se pudo hacer el gemelo de pruebas: ${e.message}`)
  process.exitCode = 1
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
