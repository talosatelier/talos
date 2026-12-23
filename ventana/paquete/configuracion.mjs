// Configuración de electron-builder 26.18.0 para el AppImage y el .deb de TALOS (solo Linux x86_64).
//
// Cada opción sale del esquema de la versión instalada, `node_modules/app-builder-lib/scheme.json`
// (`definitions.Configuration`, `LinuxConfiguration`, `AppImageOptions`, `DebOptions`, `FileSet`, `LinuxDesktopFile`), y
// de su código en `node_modules/app-builder-lib/out/` donde el esquema no basta; el comentario de cada una dice cuál.
// La usa `paquete/construir.mjs` (lo llama `empaquetar.sh`); las rutas de lo construido llegan como argumentos.

import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/**
 * Configuration.toolsets.appimage (ToolsetConfig): «1.0.3» = herramientas con el lanzador estático de AppImage
 * (AppImage/type2-runtime 20251108), que lleva FUSE dentro y no pide libfuse2 (Ubuntu 24.04 no la trae: con el de serie,
 * «0.0.0», el AppImage no hace nada al darle doble clic). El esquema la llama «beta». La usa también construir.mjs.
 */
export const HERRAMIENTAS_APPIMAGE = '1.0.3'

/**
 * El lanzador (runtime-x64) de esas herramientas: el `runtime-x86_64` que publica AppImage/type2-runtime en su versión
 * 20251108, tal cual. Sus licencias (lleva libfuse, LGPL-2.1, enlazada) van en paquete/textos-de-licencias/lanzador-appimage/,
 * leídas para ESE fichero: con otro, construir.mjs no construye hasta que se vuelvan a leer.
 */
export const LANZADOR_APPIMAGE_SHA256 = '2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d'

/**
 * Lo que enlazan de verdad los ejecutables y bibliotecas del .deb (NEEDED de `talos`, `chrome-sandbox`,
 * `chrome_crashpad_handler`, `resources/talos-ventana` y sus .so, sin las que van dentro) y el paquete que lo trae, con
 * el nombre de 24.04 (los «t64») antes que el de 22.04. Sacado con `apt-file` en contenedores ubuntu:24.04 y 22.04
 * (Electron 45.6.1); pruebas/paquete comprueba que el NEEDED del paquete construido es justo esto.
 */
export const DEPENDENCIAS_DEB = {
  'ld-linux-x86-64.so.2': 'libc6', 'libc.so.6': 'libc6', 'libdl.so.2': 'libc6', 'libm.so.6': 'libc6', 'libpthread.so.0': 'libc6',
  'libgcc_s.so.1': 'libgcc-s1',
  'libX11.so.6': 'libx11-6', 'libXcomposite.so.1': 'libxcomposite1', 'libXdamage.so.1': 'libxdamage1', 'libXext.so.6': 'libxext6',
  'libXfixes.so.3': 'libxfixes3', 'libXrandr.so.2': 'libxrandr2', 'libxcb.so.1': 'libxcb1', 'libxkbcommon.so.0': 'libxkbcommon0',
  'libasound.so.2': 'libasound2t64 | libasound2',
  'libatk-1.0.so.0': 'libatk1.0-0t64 | libatk1.0-0',
  'libatk-bridge-2.0.so.0': 'libatk-bridge2.0-0t64 | libatk-bridge2.0-0',
  'libatspi.so.0': 'libatspi2.0-0t64 | libatspi2.0-0',
  'libcairo.so.2': 'libcairo2',
  'libcups.so.2': 'libcups2t64 | libcups2',
  'libdbus-1.so.3': 'libdbus-1-3',
  'libexpat.so.1': 'libexpat1',
  'libgbm.so.1': 'libgbm1',
  'libgio-2.0.so.0': 'libglib2.0-0t64 | libglib2.0-0', 'libglib-2.0.so.0': 'libglib2.0-0t64 | libglib2.0-0',
  'libgobject-2.0.so.0': 'libglib2.0-0t64 | libglib2.0-0',
  'libgtk-3.so.0': 'libgtk-3-0t64 | libgtk-3-0',
  'libnspr4.so': 'libnspr4',
  'libnss3.so': 'libnss3', 'libnssutil3.so': 'libnss3', 'libsmime3.so': 'libnss3',
  'libpango-1.0.so.0': 'libpango-1.0-0',
  'libudev.so.1': 'libudev1',
}

/**
 * Lo que piden las ruedas de Python de los trabajadores y no traen dentro (D-145): no lo enlaza nada del paquete, pero sin
 * ello «talos preparar» acaba y las pruebas no cargan. Sacado con `readelf -d` de las de instalacion/entorno.json; la misma
 * tabla, para decirlo en un AppImage, en nucleo/talos-instalacion/src/revisar.rs. Un Ubuntu sin escritorio no las trae.
 */
export const DEPENDENCIAS_TRABAJADORES = ['libgl1', 'libx11-6', 'libxrender1', 'libexpat1', 'libstdc++6']

/**
 * @param {{ raiz: string, obra: string, servicio: string, iconos: string, licencias: string, programa: string }} r
 *   raiz = ventana/; obra = carpeta de trabajo de electron-builder; servicio = talos-ventana recién compilado;
 *   iconos = carpeta con NxN.png; licencias = carpeta con las licencias que van en resources/licencias/;
 *   programa = lo que junta instalacion/montar_programa.py (talos, talos-mcp, trabajadores, habilidad…).
 */
export function configuracion({ raiz, obra, servicio, iconos, licencias, programa }) {
  const version = JSON.parse(readFileSync(join(raiz, 'node_modules', 'electron', 'package.json'), 'utf8')).version
  const sumas = JSON.parse(readFileSync(join(raiz, 'node_modules', 'electron', 'checksums.json'), 'utf8'))
  const zip = `electron-v${version}-linux-x64.zip`
  if (!sumas[zip]) throw new Error(`node_modules/electron/checksums.json does not have the fingerprint of ${zip}`)
  return {
    // Configuration.productName: el nombre que se ve (ventana, menú, nombre del fichero).
    productName: 'TALOS',
    // Configuration.directories (MetadataDirectories): output = dónde deja los paquetes; buildResources = de dónde
    // lee recursos de construir (ahí busca license.txt/eula.txt para el AppImage: carpeta propia y vacía, sin EULA).
    directories: { output: obra, buildResources: join(obra, 'recursos-construir') },
    // Configuration.files (FileSet): solo lo construido y package.json. `!node_modules/**/*`: la página va ya
    // empaquetada por Vite en dist/pagina; sin esto electron-builder mete las «dependencies» de package.json.
    files: ['dist/pagina/**/*', 'dist/electron/**/*', 'package.json', '!node_modules/**/*'],
    // Configuration.extraResources (FileSet from/to): el servicio, las licencias y los programas (con sus rutas tal cual:
    // paquete.json las nombra), junto a app.asar en resources/.
    extraResources: [
      { from: programa, to: '.' },
      { from: servicio, to: 'talos-ventana' },
      { from: licencias, to: 'licencias' },
    ],
    // Configuration.asar: el código de la app en un solo archivo app.asar (de serie ya es true; se deja dicho).
    asar: true,
    // Configuration.npmRebuild: sin módulos nativos; así no instala ni recompila dependencias (ni va a la red).
    npmRebuild: false,
    // Configuration.publish: null = sin publicar ni app-update.yml (sin actualización automática).
    publish: null,
    // Configuration.extraMetadata: se añade al package.json que va dentro (no al del repo). `homepage`: el .deb la
    // exige (out/targets/FpmTarget.js, computeFpmMetaInfoOptions); apunta al repo público (D-296). `desktopName`: Electron
    // saca de ahí el app_id de Wayland y electron-builder el StartupWMClass (out/targets/LinuxTargetHelper.js): que case
    // con talos.desktop. `license`: FpmTarget lo pasa tal cual a fpm (`--license`, campo License del .deb): MIT (D-291).
    extraMetadata: {
      homepage: 'https://github.com/talosatelier/talos',
      desktopName: 'talos.desktop',
      license: 'MIT',
    },
    // Configuration.toolsets (ToolsetConfig): ver HERRAMIENTAS_APPIMAGE arriba.
    toolsets: { appimage: HERRAMIENTAS_APPIMAGE },
    // Configuration.electronFuses (FuseOptionsV1): interruptores grabados en el ejecutable. Apagados: `--inspect` y
    // SIGUSR1 (abrían el depurador de Node en el proceso principal) y NODE_OPTIONS / NODE_EXTRA_CA_CERTS.
    // `runAsNode` (ELECTRON_RUN_AS_NODE) se deja encendido a propósito: el relevo de permisos de los agentes
    // (electron/lanzador/) lo arranca Claude Code con el propio ejecutable de la app como Node. Los demás, de serie.
    electronFuses: { runAsNode: true, enableNodeCliInspectArguments: false, enableNodeOptionsEnvironmentVariable: false },
    // Configuration.electronDownload (ElectronGetOptions de @electron/get, ver out/util/electronGet.d.ts): con la huella
    // que trae el paquete npm de electron, la descarga se coteja sin pedir SHASUMS256.txt a la red
    // (out/util/electronGet.js, buildElectronArtifactConfig); si el zip ya está en la caché de @electron/get, no baja nada.
    electronDownload: { checksums: { [zip]: sumas[zip] } },
    linux: {
      // LinuxConfiguration.target: los dos formatos, solo x64.
      target: [{ target: 'AppImage', arch: ['x64'] }, { target: 'deb', arch: ['x64'] }],
      // LinuxConfiguration.executableName: en Linux, de serie sería el «name» de package.json (talos-ventana-pagina).
      executableName: 'talos',
      // LinuxConfiguration.icon: «path to icon set directory», ficheros NxN.png (los hace paquete/iconos.cjs).
      icon: iconos,
      // LinuxConfiguration.category: computeDesktopEntry escribe `Categories=<category>;` tal cual y pisa lo que se dé en
      // desktop.entry (out/targets/LinuxTargetHelper.js): aquí va la lista entera, la principal Graphics y las
      // secundarias 3DGraphics y Engineering (con Science al lado, desktop-file-validate avisa de que saldría dos veces
      // en el menú: dos principales).
      category: 'Graphics;3DGraphics;Engineering;',
      // LinuxConfiguration.synopsis (resumen del .deb) y description (cuerpo del .deb y Comment del .desktop:
      // computeDesktopEntry pone la descripción como Comment).
      synopsis: 'Design parts with AI agents and check them in 3D',
      description: 'Design parts with AI agents and check them in 3D',
      // LinuxDesktopFile.entry: además de lo que escribe computeDesktopEntry, el Comment en español.
      desktop: { entry: { 'Comment[es]': 'Diseña piezas con agentes de IA y compruébalas en 3D' } },
      // LinuxConfiguration.maintainer: obligatorio en el .deb (si no, lo saca del «author», que no hay). El autor de los
      // commits del repo. FpmTarget lo usa también de «vendor».
      maintainer: 'AAlexmc <162327180+AAlexmc@users.noreply.github.com>',
      // LinuxConfiguration.artifactName (plantilla ${productName}, ${version}, ${arch}, ${ext}).
      artifactName: '${productName}-${version}-${arch}.${ext}',
    },
    appImage: {
      // AppImageOptions.executableArgs: con la herramienta «0.0.0» electron-builder pone `--no-sandbox` en el Exec del
      // .desktop si no se da nada (out/targets/appimage/AppImageTarget.js, defaultArgs); con «1.0.3» ya no, pero se deja
      // dicho. Vacío: sin --no-sandbox. (Su lanzador AppRun lo añade igual si `unshare -Ur true` falla, como en Ubuntu
      // 24.04: lo para la propia app y lo dice en un cuadro, electron/main.ts.)
      executableArgs: [],
    },
    deb: {
      // DebOptions.packageName: de serie sería el «name» de package.json.
      packageName: 'talos',
      // DebOptions.packageCategory (Section de Debian).
      packageCategory: 'graphics',
      // DebOptions.priority.
      priority: 'optional',
      // DebOptions.depends: lo que enlaza de verdad (DEPENDENCIAS_DEB). El de serie de electron-builder
      // (out/targets/FpmTarget.js, getDefaultDepends) no traía libasound2 ni libgbm1: en un Ubuntu mínimo el .deb se
      // instalaba y `talos` no cargaba. Y traía libxss1, libxtst6 y libuuid1, que ni enlaza ni nombra.
      depends: [...new Set([...Object.values(DEPENDENCIAS_DEB), ...DEPENDENCIAS_TRABAJADORES])],
      // DebOptions.recommends: el de serie (libappindicator3-1) más lo que Electron nombra para cargarlo al usarlo
      // (libnotify.so.4, libsecret-1.so.0, xdg-open: notificaciones, llavero —cifra las claves de Cuentas— y abrir
      // enlaces) y bubblewrap, que encierra la terminal de los agentes: sin él no se lanza ninguno, lo demás va.
      recommends: ['bubblewrap', 'libappindicator3-1', 'libnotify4', 'libsecret-1-0', 'xdg-utils'],
      // DebOptions.fpm (argumentos de más para fpm): FpmTarget los pone justo antes de los ficheros `origen=destino`;
      // así entra el fichero copyright de Debian, que fpm no escribe. fpm guarda el modo del fichero de origen, que en el
      // repo depende de la umask de quien lo sacó (664 con 002): va la copia con 644 que deja construir.mjs en la obra.
      fpm: [`${join(obra, 'deb', 'copyright')}=/usr/share/doc/talos/copyright`],
      // DebOptions.afterRemove: el postrm de electron-builder 26.18.0 (templates/linux/after-remove.tpl) más borrar la
      // copia compilada del perfil de AppArmor, que su postinst deja en /var/cache/apparmor (`--write-cache`) y su
      // postrm no quitaba (visto en Ubuntu 24.04.5 tras `apt purge`).
      afterRemove: join(raiz, 'paquete', 'deb', 'postrm.tpl'),
    },
  }
}
