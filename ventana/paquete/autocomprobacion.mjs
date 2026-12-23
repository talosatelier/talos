// Autocomprobación de lo que acaba de construir empaquetar.sh, antes de darle su nombre final. Arranca cada paquete
// sin pantalla (el AppImage tal cual, montado; el .deb desempaquetado con dpkg-deb) sobre un proyecto sintético y
// exige: la barra dice las versiones que tocan, en el idioma del sistema (el AppImage se arranca en un sistema en inglés y
// el .deb en uno en español: no depende del de quien empaqueta, y se ven los dos); /api/v1/salud del servicio de dentro contesta con la
// versión esperada; el servicio que corre es el de dentro (/proc/<pid>/exe) y su sha256 es el del recién compilado.
// Se entra por el puerto de depuración de la página (CDP): el del proceso principal (`--inspect`), por el que entra
// `_electron` de Playwright, está apagado en el paquete (fusibles de Electron, que también se comprueban).
//
//   node paquete/autocomprobacion.mjs --appimage <f> --deb <f> --sha <sha256> --version <v> --version-servicio <v>
//
// Sale con 0 si todo casa; con 1 y lo que no casa, si no. Nada en ~/.config: datos y XDG_CONFIG_HOME temporales.
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
// @electron/asar no es dependencia directa: viene con electron-builder (app-builder-lib la fija a 3.4.1).
import asar from '@electron/asar'
// @electron/fuses, igual.
import { FuseV1Options, getCurrentFuseWire } from '@electron/fuses'
import { chromium } from '@playwright/test'
import { crearProyecto } from '../pruebas/proyecto-sintetico.mjs'
import { tEn } from '../src/idioma/idioma.ts'
import { LANZADOR_APPIMAGE_SHA256 } from './configuracion.mjs'

const { values: o } = parseArgs({ options: { appimage: { type: 'string' }, deb: { type: 'string' }, sha: { type: 'string' }, version: { type: 'string' }, 'version-servicio': { type: 'string' } } })
for (const k of ['appimage', 'deb', 'sha', 'version', 'version-servicio']) {
  if (!o[k]) {
    console.error(`self-check: --${k} is missing`)
    process.exit(2)
  }
}
o.appimage = resolve(o.appimage)
o.deb = resolve(o.deb)
const VENTANA = resolve(import.meta.dirname, '..')
const SIN_PANTALLA = ['--ozone-platform=headless', '--ozone-override-screen-size=2560,1440', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']
const sha256 = (f) => createHash('sha256').update(readFileSync(f)).digest('hex')
const fallos = []
const bien = []
const exigir = (ok, texto) => (ok ? bien : fallos).push(texto)
const tmp = mkdtempSync(join(tmpdir(), 'talos-autocomprobacion-'))
const vivo = (pid) => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

/** Lo que va dentro del app.asar: solo lo construido en dist/ y package.json, con la versión de package.json. */
function mirarAsar(nombre, fichero) {
  const lista = asar.listPackage(fichero, { isPack: false })
  const otros = lista.filter((f) => !(f === '/dist' || f.startsWith('/dist/pagina') || f.startsWith('/dist/electron') || f === '/package.json'))
  exigir(otros.length === 0, `${nombre}: app.asar only with dist/pagina, dist/electron and package.json${otros.length ? ` (should not be there: ${otros.slice(0, 5).join(', ')})` : ''}`)
  const version = JSON.parse(asar.extractFile(fichero, 'package.json').toString('utf8')).version
  exigir(version === o.version, `${nombre}: the package.json inside says ${version} (expected ${o.version})`)
}

/** Los programas que junta instalacion/montar_programa.py: todos los de paquete.json, con su huella, y `talos` contesta. */
function mirarProgramas(nombre, recursos) {
  const ficha = JSON.parse(readFileSync(join(recursos, 'paquete.json'), 'utf8'))
  const malos = Object.entries(ficha.ficheros).filter(([f, h]) => !existsSync(join(recursos, f)) || sha256(join(recursos, f)) !== h)
  exigir(malos.length === 0, `${nombre}: the ${Object.keys(ficha.ficheros).length} files of paquete.json, with their fingerprint${malos.length ? ` (wrong: ${malos.slice(0, 5).map(([f]) => f).join(', ')})` : ''}`)
  const r = spawnSync(join(recursos, 'talos'), ['revisar', '--json'], { encoding: 'utf8', env: { ...process.env, TALOS_DATOS: join(tmp, 'sin-preparar') } })
  let v = {}
  try {
    v = JSON.parse(r.stdout)
  } catch {
    // se dice abajo
  }
  exigir(v.version === o.version && v.commit === ficha.commit && r.status === 1, `${nombre}: “talos revisar” says ${v.version} ${v.commit?.slice(0, 8)} and that it still has to be prepared (exits with ${r.status})`)
}

/**
 * Las licencias que tienen que ir en cada paquete: la de TALOS, tal cual; la de cada paquete de npm que Vite metió en la app
 * (dist/npm-dentro.json); los crates; la biblioteca estándar de Rust; Electron y Chromium; y las del lanzador del AppImage.
 */
function mirarLicencias(nombre, raizApp) {
  const dir = join(raizApp, 'resources', 'licencias')
  const leer = (f) => (existsSync(f) ? readFileSync(f, 'utf8') : '')
  exigir(leer(join(dir, 'TALOS-LICENSE.txt')) === readFileSync(join(VENTANA, '..', 'LICENSE'), 'utf8'), `${nombre}: licencias/TALOS-LICENSE.txt is the LICENSE of the repo`)
  const npm = leer(join(dir, 'ventana-npm.txt'))
  const dentro = Object.keys(JSON.parse(readFileSync(join(VENTANA, 'dist', 'npm-dentro.json'), 'utf8')))
  const sin = dentro.filter((d) => {
    const p = JSON.parse(readFileSync(join(VENTANA, d, 'package.json'), 'utf8'))
    return !npm.includes(`\n${p.name} ${p.version}\n`)
  })
  exigir(dentro.length > 0 && sin.length === 0, `${nombre}: licencias/ventana-npm.txt has the ${dentro.length} npm packages that are in the app${sin.length ? ` (missing: ${sin.join(', ')})` : ''}`)
  const lanzador = join(VENTANA, 'paquete', 'textos-de-licencias', 'lanzador-appimage')
  const distintos = readdirSync(lanzador).filter((f) => leer(join(dir, 'lanzador-appimage', f)) !== readFileSync(join(lanzador, f), 'utf8'))
  exigir(distintos.length === 0, `${nombre}: licencias/lanzador-appimage has those of the AppImage launcher${distintos.length ? ` (wrong: ${distintos.join(', ')})` : ''}`)
  const TURBO = 'turbo-colormap-LICENSE.txt'
  exigir(leer(join(dir, TURBO)) === readFileSync(join(VENTANA, 'paquete', 'textos-de-licencias', TURBO), 'utf8'), `${nombre}: licencias/${TURBO} is the one of the colour map of the simulations`)
  const vacios = ['resources/licencias/servicio-talos-ventana-crates.txt', 'resources/licencias/rust-standard-library.html', 'LICENSE.electron.txt', 'LICENSES.chromium.html'].filter((f) => leer(join(raizApp, f)) === '')
  exigir(vacios.length === 0, `${nombre}: with the licences of the crates, the Rust standard library, Electron and Chromium${vacios.length ? ` (missing: ${vacios.join(', ')})` : ''}`)
}

/** Los fusibles de Electron grabados en el ejecutable: los que importan, uno a uno ('1' encendido, '0' apagado). */
async function mirarFusibles(nombre, ejecutable) {
  const f = await getCurrentFuseWire(ejecutable)
  for (const [k, v] of [['EnableNodeCliInspectArguments', '0'], ['EnableNodeOptionsEnvironmentVariable', '0'], ['RunAsNode', '1']]) {
    const hay = String.fromCharCode(f[FuseV1Options[k]])
    exigir(hay === v, `${nombre}: fuse ${k} ${hay === '1' ? 'on' : 'off'} (expected ${v === '1' ? 'on' : 'off'})`)
  }
}

/** El servicio vivo que abrió `proyecto` (por su línea de órdenes, en /proc) y el proceso que lo lanzó. */
function servicioDe(proyecto) {
  for (const d of readdirSync('/proc')) {
    if (!/^\d+$/.test(d)) continue
    try {
      const argv = readFileSync(`/proc/${d}/cmdline`, 'utf8').split('\0')
      if (!argv[0].endsWith('/talos-ventana') || argv[argv.indexOf('--proyecto') + 1] !== proyecto) continue
      const stat = readFileSync(`/proc/${d}/stat`, 'utf8')
      return { pid: Number(d), padre: Number(stat.slice(stat.lastIndexOf(')') + 2).split(' ')[1]) }
    } catch {
      // ya salió
    }
  }
  return null
}

/** Lo que mira Electron para saber el idioma del sistema, puesto entero (lo que traiga quien empaqueta no cuenta). */
const SISTEMA = { en: 'C.UTF-8', es: 'es_ES.UTF-8' }
const enIdioma = (idioma) => ({ TALOS_VENTANA_IDIOMA: '', LANGUAGE: '', LC_ALL: '', LC_MESSAGES: '', LANG: SISTEMA[idioma] })

/** Arranca el ejecutable sin pantalla con un proyecto sintético y sin --servidor: debe usar el servicio de dentro. */
async function arrancar(nombre, ejecutable, idioma, env = {}) {
  const c = mkdtempSync(join(tmp, 'arranque-'))
  const { proyecto, estado } = crearProyecto(join(c, 'banco'), 'completo')
  const app = spawn(ejecutable, [...SIN_PANTALLA, '--remote-debugging-port=0', '--proyecto', proyecto, '--estado', estado], {
    stdio: ['ignore', 'ignore', 'pipe'],
    env: { ...process.env, DISPLAY: '', WAYLAND_DISPLAY: '', TALOS_VENTANA_BIN: '', TALOS_VENTANA_DATOS: join(c, 'datos'), XDG_CONFIG_HOME: join(c, 'config'), ...enIdioma(idioma), ...env },
  })
  const salida = new Promise((listo) => app.once('exit', listo))
  let dicho = ''
  let servicio = null
  let navegador = null
  try {
    const puerto = await new Promise((listo, no) => {
      const reloj = setTimeout(() => no(new Error(`it did not open the page port in 60 s: ${dicho.slice(-300)}`)), 60_000)
      app.stderr.on('data', (b) => {
        dicho += b
        const m = /DevTools listening on (ws:\S+)/.exec(dicho)
        if (m) {
          clearTimeout(reloj)
          listo(m[1])
        }
      })
      app.once('error', no)
      app.once('exit', (codigo) => no(new Error(`it exited with ${codigo}: ${dicho.slice(-300)}`)))
    })
    navegador = await chromium.connectOverCDP(puerto)
    // Antes de la página de TALOS hay una vacía (la comprobación del aislamiento).
    let ventana
    const t0 = Date.now()
    while (!(ventana = navegador.contexts().flatMap((x) => x.pages()).find((p) => p.url().startsWith('talos://')))) {
      if (Date.now() - t0 > 60_000) throw new Error('the TALOS page did not come up in 60 s')
      await new Promise((r) => setTimeout(r, 100))
    }
    await ventana.locator('[data-servicio="conectado"]').waitFor({ timeout: 60_000 })
    const puente = await ventana.evaluate(() => ({ url: window.talos.url, clave: window.talos.clave }))
    const versiones = await ventana.locator('[data-versiones]').innerText()
    // Las dos frases, con los textos de la propia app.
    const esperadas = tEn(idioma, 'app.versiones', { ventana: o.version }) + tEn(idioma, 'app.versiones.servicio', { servicio: o['version-servicio'] })
    exigir(versiones === esperadas, `${nombre}: with the system in “${idioma}”, the bar says “${versiones}” (expected “${esperadas}”)`)
    const salud = await fetch(`${puente.url}/api/v1/salud`, { headers: { Authorization: `Bearer ${puente.clave}` } }).then((x) => x.json())
    exigir(salud.version === o['version-servicio'], `${nombre}: /api/v1/salud of the service inside says version ${salud.version} (expected ${o['version-servicio']})`)
    servicio = servicioDe(proyecto)
    const exe = servicio ? readlinkSync(`/proc/${servicio.pid}/exe`) : null
    const dentro = servicio ? join(dirname(readlinkSync(`/proc/${servicio.padre}/exe`)), 'resources', 'talos-ventana') : null
    exigir(exe !== null && exe === dentro, `${nombre}: the running service is ${exe} (the one inside: ${dentro})`)
    const h = servicio ? sha256(`/proc/${servicio.pid}/exe`) : null
    exigir(h === o.sha, `${nombre}: sha256 of the running service ${h?.slice(0, 16)}… (just compiled ${o.sha.slice(0, 16)}…)`)
  } catch (e) {
    fallos.push(`${nombre}: it did not start as expected: ${e.message.split('\n')[0]}`)
  } finally {
    // SIGTERM al proceso principal: cierra como al cerrar la ventana. Si no sale en 15 s, SIGKILL.
    const principal = servicio?.padre ?? app.pid
    try {
      process.kill(principal, 'SIGTERM')
    } catch {
      // ya salió
    }
    const reloj = setTimeout(() => {
      fallos.push(`${nombre}: it does not exit in 15 s with SIGTERM`)
      for (const p of [principal, app.pid]) {
        try {
          process.kill(p, 'SIGKILL')
        } catch {
          // ya salió
        }
      }
    }, 15_000)
    if (app.pid !== undefined) await salida
    clearTimeout(reloj)
    // Después: con la app abierta, cerrar la conexión tarda 30 s.
    await navegador?.close().catch(() => undefined)
  }
  if (servicio) {
    const t0 = Date.now()
    while (vivo(servicio.pid) && Date.now() - t0 < 10_000) await new Promise((r) => setTimeout(r, 100))
    exigir(!vivo(servicio.pid), `${nombre}: the service ${servicio.pid} exits when the app closes`)
  }
}

try {
  // AppImage: lo de dentro (desempaquetado con su propio --appimage-extract) y el fichero tal cual, montado.
  const dA = join(tmp, 'appimage')
  execFileSync('mkdir', ['-p', dA])
  execFileSync(o.appimage, ['--appimage-extract'], { cwd: dA, stdio: 'ignore' })
  const raizA = join(dA, 'squashfs-root')
  exigir(sha256(join(raizA, 'resources', 'talos-ventana')) === o.sha, 'AppImage: sha256 of the service inside = the one just compiled')
  const escritorio = readFileSync(join(raizA, 'talos.desktop'), 'utf8')
  exigir(!/sandbox/.test(escritorio), `AppImage: the .desktop does not have --no-sandbox (${/^Exec=.*$/m.exec(escritorio)?.[0]})`)
  mirarAsar('AppImage', join(raizA, 'resources', 'app.asar'))
  mirarProgramas('AppImage', join(raizA, 'resources'))
  mirarLicencias('AppImage', raizA)
  await mirarFusibles('AppImage', join(raizA, 'talos'))
  // Sin las bibliotecas que traen las herramientas de electron-builder (construir.mjs las deja fuera).
  const libs = existsSync(join(raizA, 'usr', 'lib')) ? readdirSync(join(raizA, 'usr', 'lib')) : []
  exigir(libs.length === 0, `AppImage: usr/lib empty${libs.length ? ` (should not be there: ${libs.join(', ')})` : ''}`)
  // El lanzador es el estático (lleva FUSE dentro): no pide libfuse.so.2, que Ubuntu 24.04 no trae.
  const offset = Number(execFileSync(o.appimage, ['--appimage-offset'], { encoding: 'utf8' }).trim())
  const lanzador = readFileSync(o.appimage).subarray(0, offset)
  exigir(offset > 0 && !lanzador.includes('libfuse.so.2'), `AppImage: the launcher (${offset} B) does not ask for libfuse.so.2`)
  exigir(createHash('sha256').update(lanzador).digest('hex') === LANZADOR_APPIMAGE_SHA256, 'AppImage: the launcher is the one of the licences it has (type2-runtime 20251108)')
  // Sin FUSE no se puede montar: se dice y se usa la extracción del propio AppImage.
  const fuse = existsSync('/dev/fuse') && ['/bin/fusermount', '/usr/bin/fusermount', '/bin/fusermount3', '/usr/bin/fusermount3'].some(existsSync)
  if (!fuse) console.log('self-check: no FUSE on this computer; the AppImage is started with APPIMAGE_EXTRACT_AND_RUN=1')
  await arrancar('AppImage', o.appimage, 'en', fuse ? {} : { APPIMAGE_EXTRACT_AND_RUN: '1' })

  // .deb: su control, lo de dentro, y el ejecutable desempaquetado (sin instalar: no hay permisos de administrador).
  const campo = (k) => execFileSync('dpkg-deb', ['-f', o.deb, k], { encoding: 'utf8' }).trim()
  exigir(campo('Version') === o.version && campo('Architecture') === 'amd64' && campo('Package') === 'talos', `.deb: ${campo('Package')} ${campo('Version')} ${campo('Architecture')}`)
  exigir(campo('Maintainer') === 'AAlexmc <162327180+AAlexmc@users.noreply.github.com>', `.deb: Maintainer ${campo('Maintainer')}`)
  exigir(campo('License') === 'MIT', `.deb: License ${campo('License')}`)
  const dD = join(tmp, 'deb')
  execFileSync('dpkg-deb', ['-x', o.deb, dD])
  const copyright = join(dD, 'usr', 'share', 'doc', 'talos', 'copyright')
  exigir(existsSync(copyright) && readFileSync(copyright, 'utf8').includes('License: MIT'), '.deb: /usr/share/doc/talos/copyright says “License: MIT”')
  // El modo, de la lista del paquete (lo que instala apt), no del fichero sacado (que pasa por la umask).
  const modoCopyright = execFileSync('dpkg-deb', ['-c', o.deb], { encoding: 'utf8' }).split('\n').find((l) => l.endsWith(' ./usr/share/doc/talos/copyright'))?.split(' ')[0]
  exigir(modoCopyright === '-rw-r--r--', `.deb: /usr/share/doc/talos/copyright is installed as ${modoCopyright} (expected -rw-r--r--)`)
  const raizD = join(dD, 'opt', 'TALOS')
  exigir(sha256(join(raizD, 'resources', 'talos-ventana')) === o.sha, '.deb: sha256 of the service inside = the one just compiled')
  mirarAsar('.deb', join(raizD, 'resources', 'app.asar'))
  mirarProgramas('.deb', join(raizD, 'resources'))
  mirarLicencias('.deb', raizD)
  await mirarFusibles('.deb', join(raizD, 'talos'))
  await arrancar('.deb', join(raizD, 'talos'), 'es')
} catch (e) {
  fallos.push(`it could not be checked: ${e.message.split('\n')[0]}`)
} finally {
  rmSync(tmp, { recursive: true, force: true })
}

for (const b of bien) console.log(`  ok: ${b}`)
for (const f of fallos) console.log(`  MISMATCH: ${f}`)
process.exit(fallos.length ? 1 : 0)
