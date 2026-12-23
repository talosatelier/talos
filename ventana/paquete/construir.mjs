// Construye el AppImage y el .deb con electron-builder (por su API: sin el aviso de versiones nuevas de su línea de
// órdenes, que va a la red). Lo llama empaquetar.sh con lo ya construido:
//
//   node paquete/construir.mjs <obra> <servicio> <iconos> <licencias> <programa>
//
// Escribe en stdout una línea `paquete: <ruta>` por paquete. Si falla por falta de red (una descarga de las que hace
// electron-builder la primera vez), lo dice en llano y sale con 3; cualquier otro fallo, con 1.
import { createHash } from 'node:crypto'
import { chmodSync, copyFileSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
// getAppImageTools no es API pública de electron-builder: es su propia función (app-builder-lib 26.18.0, versión fijada)
// que descarga las herramientas de AppImage, coteja su sha256 y devuelve dónde están.
import { getAppImageTools } from 'app-builder-lib/out/toolsets/linux.js'
import { Arch, build, Platform } from 'electron-builder'
import { configuracion, HERRAMIENTAS_APPIMAGE, LANZADOR_APPIMAGE_SHA256 } from './configuracion.mjs'

const raiz = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const [obra, servicio, iconos, licencias, programa] = process.argv.slice(2).map((r) => resolve(r))
if (!obra || !servicio || !iconos || !licencias || !programa) {
  console.error('usage: node paquete/construir.mjs <work folder> <service> <icons> <licences> <program>')
  process.exit(2)
}

const RED = /ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENETUNREACH|EHOSTUNREACH|getaddrinfo|socket hang up|Timeout awaiting|network/i

/**
 * electron-builder copia en usr/lib del AppImage todo lo que traigan sus herramientas en lib/x64 (libgconf-2,
 * libindicator3, libappindicator3, libnotify, libXtst, libXss: el ejecutable no las enlaza ni las abre, y no traen ni
 * licencia ni procedencia). Se le da (APPIMAGE_TOOLS_PATH) una carpeta con las mismas herramientas, ya cotejadas, y
 * lib/x64 vacía. La forma de la carpeta es la que lee getAppImageTools para las herramientas ≥ 1.0.0.
 */
async function herramientasSinBibliotecas() {
  const reales = await getAppImageTools(HERRAMIENTAS_APPIMAGE, Arch.x64)
  const lanzador = createHash('sha256').update(readFileSync(reales.runtime)).digest('hex')
  if (lanzador !== LANZADOR_APPIMAGE_SHA256) {
    throw new Error(`the AppImage launcher is not the one of the licences in paquete/textos-de-licencias/lanzador-appimage/ (sha256 ${lanzador}): read those of the new one and write its fingerprint in configuracion.mjs`)
  }
  const dir = join(obra, 'herramientas-appimage')
  rmSync(dir, { recursive: true, force: true })
  mkdirSync(join(dir, 'runtimes'), { recursive: true })
  mkdirSync(join(dir, 'lib', 'x64'), { recursive: true })
  // mksquashfs y desktop-file-validate son un guion que busca sus binarios junto a sí mismo: se le llama por su ruta.
  const citar = (s) => `'${s.replace(/'/g, `'\\''`)}'`
  writeFileSync(join(dir, 'mksquashfs'), `#!/bin/sh\nexec ${citar(reales.mksquashfs)} "$@"\n`, { mode: 0o755 })
  writeFileSync(join(dir, 'desktop-file-validate'), `#!/bin/sh\nexec ${citar(reales.desktopFileValidate)} "$@"\n`, { mode: 0o755 })
  symlinkSync(reales.runtime, join(dir, 'runtimes', 'runtime-x64'))
  return dir
}

try {
  process.env.APPIMAGE_TOOLS_PATH = await herramientasSinBibliotecas()
  // El copyright del .deb, con el modo que se instala (configuracion.mjs, `deb.fpm`).
  mkdirSync(join(obra, 'deb'), { recursive: true })
  copyFileSync(join(raiz, 'paquete', 'deb', 'copyright'), join(obra, 'deb', 'copyright'))
  chmodSync(join(obra, 'deb', 'copyright'), 0o644)
  const salidas = await build({
    projectDir: raiz,
    targets: Platform.LINUX.createTarget(['AppImage', 'deb'], Arch.x64),
    config: configuracion({ raiz, obra, servicio, iconos, licencias, programa }),
    publish: 'never',
  })
  for (const s of salidas) if (/\.(AppImage|deb)$/.test(s)) console.log(`package: ${s}`)
} catch (e) {
  const texto = `${e?.message ?? e}\n${e?.stack ?? ''}`
  if (RED.test(texto)) {
    const cache = process.env.ELECTRON_BUILDER_CACHE || join(process.env.XDG_CACHE_HOME || join(process.env.HOME ?? '~', '.cache'), 'electron-builder')
    console.error([
      '',
      'The package cannot be built: a network connection is needed and there is none (or it does not reply).',
      `The first time, electron-builder downloads its tools from GitHub (appimage@${HERRAMIENTAS_APPIMAGE} for the AppImage, 7zip and fpm`,
      `for the .deb) and, if it is not already in the @electron/get cache, Electron. They stay in ${cache} and in ~/.cache/electron;`,
      'with that in the cache, the network is not needed again.',
      `What it replied: ${String(e?.message ?? e).split('\n')[0]}`,
    ].join('\n'))
    process.exit(3)
  }
  console.error(`The package could not be built: ${e?.message ?? e}`)
  process.exit(1)
}
