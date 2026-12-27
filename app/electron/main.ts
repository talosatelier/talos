// Proceso principal de la ventana de TALOS. Arranca el servicio `talos-ventana`, abre la página por
// talos://ventana y corta toda petición que no vaya al paquete o al servicio. Solo lectura.

import { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, protocol, session, type IpcMainInvokeEvent } from 'electron'
import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { accessSync, constants as fsc, existsSync, mkdirSync, readFileSync, rmSync, writeSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { homedir, tmpdir } from 'node:os'
import { isAbsolute, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import {
  avisoSinAislamiento, csp, elegirServicio, entornoSinMontaje, falloServicioPropio, ficheroDelPaquete, hashSinServicio, leerAislamiento,
  leerLineaArranque, leerOpciones, motivoSinAislamiento, ordenDeTerminal, ORIGEN_PAGINA, perfilApparmor, peticionPermitida, pidePerfilApparmor,
  queQuitaElAislamiento, tipoDeFichero, ultimoMensaje, type AvisoSinAislamiento, type Equipo, type LineaArranque,
} from './arranque.ts'
import { vigilarCierre } from './cierre.ts'
import { conAtributos } from './ajustes.ts'
import { prepararEspacio } from './espacio.ts'
import { buscarProgramas, estadoDeSerie } from './programas.ts'
import { carpetaDeAviso } from './fichero.ts'
import { registrarExportador } from './exportador-canal.ts'
import { registerMachining } from './machining-canal.ts'
import { registerElectronics } from './electronics-canal.ts'
import { registrarSimulador } from './simulador-canal.ts'
import { registrarLanzador } from './lanzador/electron.ts'
import type { Lanzador } from './lanzador/lanzador.ts'
import { ponerIdioma, t } from '../src/idioma/idioma.ts'
import { idiomaDelEquipo } from './idioma.ts'

// Hasta leer los ajustes (`prepararEspacio`), los avisos van en el idioma del sistema.
ponerIdioma(idiomaDelEquipo())

// `TALOS.AppImage setup`, `talos doctor`… (D-149): lo atiende el `talos` de los recursos, en esta terminal, y se sale
// con su código antes de nada más, también sin pantalla.
const orden = ordenDeTerminal(process.argv, app.isPackaged)
if (orden) {
  const r = spawnSync(join(process.resourcesPath, 'talos'), orden, { stdio: 'inherit', env: entornoSinMontaje(process.env) })
  if (r.error) console.error(`[talos] The terminal command of the package does not start: ${r.error.message}`)
  app.exit(r.status ?? 1)
}

// `TALOS.AppImage --apparmor-profile` (la orden que da el aviso de «sin aislamiento») escribe el perfil para su ruta y
// sale antes de nada más: sin ventana, sin carpeta de datos ni cerrojo de una sola instancia. app.exit() aquí corta ya.
// Con la salida cerrada (`>&-`) o la tubería ya cerrada (`| true`) escribir falla: se dice en una línea y se sale con 1,
// sin excepción (que con pantalla sería una ventana de «JavaScript error»).
if (pidePerfilApparmor(process.argv)) {
  const perfil = perfilApparmor(process.env.APPIMAGE ?? '')
  const escribir = (fd: number, texto: string): boolean => {
    try {
      writeSync(fd, texto)
      return true
    } catch {
      return false
    }
  }
  if ('error' in perfil) {
    escribir(2, `${perfil.error}\n`)
    app.exit(2)
  } else if (escribir(1, perfil.texto)) {
    app.exit(0)
  } else {
    escribir(2, '[talos] The profile could not be written: the output or the pipe is closed.\n')
    app.exit(1)
  }
}

protocol.registerSchemesAsPrivileged([
  { scheme: 'talos', privileges: { standard: true, secure: true, supportFetchAPI: true } },
])

const opciones = leerOpciones(process.argv.slice(1), process.env)
// Empaquetada (AppImage o .deb) y sin --server ni TALOS_APP_BIN: el servicio que va en sus recursos.
const servicio = elegirServicio(opciones.servidor, app.isPackaged, process.resourcesPath ?? '')
opciones.servidor = servicio?.ruta ?? null
const servicioPropio = servicio?.deLaApp === true
// Empaquetada no se abre sin el aislamiento de Chromium. Lo que pide quitarlo o rebajarlo en la línea de órdenes se dice
// ya (el lanzador del AppImage pone --no-sandbox si `unshare` no va); lo que no esté en la lista lo para la comprobación
// en positivo (`comprobarAislamiento`), antes de cargar nada del proyecto. Sin empaquetar (desarrollo y pruebas de
// electron/) no se mira nada.
const quitaAislamiento = app.isPackaged ? queQuitaElAislamiento((b) => app.commandLine.hasSwitch(b), process.argv, process.env) : []
// Por qué no pasó la comprobación en positivo, si esta app es la que otra lanzó solo para decirlo (`salirSinAislamiento`).
const VARIABLE_AVISO = 'TALOS_APP_ISOLATION_WARNING'
const motivoDeOtra = (app.isPackaged && process.env[VARIABLE_AVISO]) || null
const sinAislamiento = motivoDeOtra !== null || quitaAislamiento.length > 0
const conPantalla = !!(process.env.DISPLAY || process.env.WAYLAND_DISPLAY)
// Se dice ya en la salida de errores: sin pantalla (o con una que no contesta) Electron no llega a estar listo («Missing X
// server or $DISPLAY»). Sin pantalla no hay nada más que enseñar: se sale aquí, sin tocar la carpeta de datos.
const avisoDeEntrada = sinAislamiento
  ? avisoSinAislamiento({
    appimage: process.env.APPIMAGE || null, version: app.getVersion(), quita: quitaAislamiento, motivo: motivoDeOtra,
    equipo: process.env.APPIMAGE && motivoDeOtra === null ? mirarEquipo() : null,
  })
  : null
if (avisoDeEntrada) {
  decirSinAislamiento(avisoDeEntrada)
  if (!conPantalla) app.exit(1)
}
const DIR_PAGINA = resolve(__dirname, '..', 'pagina')
const ICONO = join(__dirname, 'talos-icono.jpeg')
const MAX_REARRANQUES = 3
/** Solo cuando se lanza para pruebas (TALOS_APP_TESTS=1) se deja inspeccionar el proceso y el visor. */
const PRUEBAS = process.env.TALOS_APP_TESTS === '1'
/** Cuánto se espera a que el servicio diga que está listo. En pruebas se puede acortar (TALOS_APP_WAIT_MS). */
const ESPERA_ARRANQUE_MS = PRUEBAS && Number(process.env.TALOS_APP_WAIT_MS) > 0 ? Number(process.env.TALOS_APP_WAIT_MS) : 20_000
/** Lo que se deja a la página tras una caída antes de rearrancar. En pruebas se puede alargar (TALOS_APP_RESTART_MS). */
const ESPERA_REARRANQUE_MS = PRUEBAS && Number(process.env.TALOS_APP_RESTART_MS) > 0 ? Number(process.env.TALOS_APP_RESTART_MS) : 1500

interface Fallo {
  codigo: 'sin_proyecto' | 'sin_programa' | 'no_arranca' | 'se_cayo'
  texto: string | null
}

let servidor: ChildProcess | null = null
let conexion: LineaArranque | null = null
let fallo: Fallo | null = null
let ventana: BrowserWindow | null = null
/** El lanzador de agentes: existe desde que la app está lista. */
let lanzador: Lanzador | null = null
let saliendo = false
/** Hay un arranque del servicio en marcha (para no lanzar dos a la vez si se pulsa «reintentar» varias veces). */
let arrancando = false
const rearranques: number[] = []
/**
 * Sube con cada cambio de proyecto. Un rearranque tras una caída que estaba esperando cuando se cambió de proyecto se
 * da cuenta al despertar de que ya no toca (si no, quedarían dos servicios del proyecto nuevo).
 */
let turno = 0
/** Rearranques tras una caída que están esperando (para las pruebas). */
let rearranquesEnEspera = 0
/** Lo más que hubo de servicios vivos a la vez al lanzar uno (para las pruebas: nunca más de uno). */
let maxALaVez = 0
/** Lo que pidió cada otra instancia de la app (para las pruebas). */
const otrasInstancias: unknown[] = []
/** Ya se comprobó que la página sale aislada (o no hacía falta): antes, nada de lo que pida otra instancia se abre. */
let aislado = false
/** Lo último que pidió otra instancia antes de eso: se abre al acabar el arranque. */
let pedidoPendiente: { proyecto: string | null; estado: string | null } | null = null
/** Todos los servicios lanzados que siguen vivos (también los que no llegaron a arrancar y se están parando). */
const hijos = new Set<ChildProcess>()
/** Lo que se espera desde SIGTERM hasta SIGKILL. */
const PLAZO_SIGKILL_MS = 2000
/** El cierre de la app ya esperó a que se parasen los servicios: el segundo `before-quit` deja salir. */
let cierreListo = false
/** Peticiones cortadas (para la prueba de red). */
const bloqueadas: string[] = []
if (PRUEBAS) {
  ;(globalThis as Record<string, unknown>).__talos = {
    bloqueadas,
    servidorPid: () => servidor?.pid ?? null,
    conexion: () => (conexion ? { url: conexion.url, version: conexion.version, pid: conexion.pid } : null),
    fallo: () => fallo,
    hijos: () => [...hijos].filter((h) => !acabado(h)).map((h) => h.pid),
    rearranquesEnEspera: () => rearranquesEnEspera,
    maxALaVez: () => maxALaVez,
    otrasInstancias: () => otrasInstancias.slice(),
  }
}

app.setName('TALOS')
// El aviso de «sin aislamiento» no es TALOS abierto: no coge el cerrojo de una sola instancia (otro TALOS que se abra con
// el aviso a la vista, p. ej. el .deb que recomienda, se abre normal y el aviso sigue) ni toca la carpeta de datos de
// verdad: usa una temporal, puesta antes de que nadie pida la otra (pedirla la crea) y borrada al salir (`salirTrasAviso`).
const datosDelAviso = sinAislamiento ? carpetaDeAviso(tmpdir()) : null
const espacio = prepararEspacio({
  ventana: () => ventana,
  ocupado: () => arrancando || saliendo,
  agentesTrabajando: () => lanzador?.trabajando() ?? 0,
  soltarAgentes: async () => lanzador?.soltarProyecto(),
  machiningAtWork: () => machining.atWork(),
  actual: () => ({ proyecto: opciones.proyecto ? resolve(opciones.proyecto) : null, estado: opciones.estado ? resolve(opciones.estado) : null }),
  deLaPagina: (e) => deLaPagina(e),
  estadoDeSerie: () => estadoDeSerie(process.env, homedir()),
  programas: () => programas(),
  pararTodos: async () => {
    turno++
    // Primero la página se va a «arrancando…» (deja de hablar con el servicio viejo: nada a medias que falle en ella).
    if (ventana && !ventana.isDestroyed()) await ventana.loadURL(`${ORIGEN_PAGINA}/index.html#arrancando`).catch(() => undefined)
    // Ya no es «el servicio»: que salga no es una caída y no se vuelve a lanzar solo.
    servidor = null
    conexion = null
    await Promise.all([...[...hijos].map(parar), simulador.parar(), exportador.parar(), machining.parar(), electronics.parar()])
  },
  abrir: async (proyecto, estado) => {
    turno++
    opciones.proyecto = proyecto
    opciones.estado = estado
    rearranques.length = 0
    await arrancarYCargar()
    return fallo ? (fallo.texto ?? t('principal.noArranco')) : null
  },
}, datosDelAviso)

/** Genera simulaciones (un programa aparte, uno cada vez): su canal con la página y su cierre los lleva él. */
/** Se mira cada vez que hace falta: «talos setup» se puede hacer con la app abierta. */
const programas = () => buscarProgramas({ env: process.env, home: homedir(), empaquetada: app.isPackaged, recursos: process.resourcesPath ?? '', repo: resolve(__dirname, '..', '..', '..') })
/** La elegida o, sin ninguna, la de serie: la misma que usan `talos` y `talos-mcp`. */
const carpetaDeEstado = () => (opciones.estado ? resolve(opciones.estado) : estadoDeSerie(process.env, homedir()))
const paraLosProgramas = {
  programas,
  proyecto: () => (opciones.proyecto ? resolve(opciones.proyecto) : null),
  servicio: () => conexion,
  ventana: () => ventana,
  deLaPagina: (e: IpcMainInvokeEvent) => deLaPagina(e),
}
const simulador = registrarSimulador({ ...paraLosProgramas, estado: carpetaDeEstado })
/** Exporta para los simuladores: otro programa aparte, con el mismo trato. */
const exportador = registrarExportador(paraLosProgramas)
/** Machining: another one, with the same treatment. */
const machining = registerMachining({ ...paraLosProgramas, previewFolder: join(espacio.datos, 'machining-preview') })
/** Electronics: another one. */
const electronics = registerElectronics({ ...paraLosProgramas, previewFolder: join(espacio.datos, 'electronics-preview') })

/** Sale con 1 tras el aviso, sin dejar su carpeta temporal (con `app.exit` no llega a correr `process.on('exit')`). */
function salirTrasAviso(): void {
  if (datosDelAviso) rmSync(datosDelAviso, { recursive: true, force: true })
  app.exit(1)
}

// Una sola instancia por carpeta de datos (el cerrojo de Chromium vive en ella: ya está fijada en prepararEspacio).
// La segunda no abre ventana ni arranca nada: le pasa su --project (y --state) a la primera y sale.
// Con la carpeta de datos de solo lectura no se puede poner el cerrojo (y `requestSingleInstanceLock` dice que no como
// si hubiera otra): entonces no hay cerrojo, se arranca igual y se dice en el registro (los ajustes ya dirán que no se
// pueden guardar).
const pedido = { proyecto: opciones.proyecto ? resolve(opciones.proyecto) : null, estado: opciones.estado ? resolve(opciones.estado) : null }
const escribible = !sinAislamiento && sePuedeEscribir(espacio.datos)
if (!sinAislamiento && !escribible) console.warn(`[talos] the data folder ${espacio.datos} cannot be written: no single-instance lock`)
const primera = !sinAislamiento && (!escribible || app.requestSingleInstanceLock(pedido))
if (!primera && !sinAislamiento) app.quit()

function sePuedeEscribir(dir: string): boolean {
  try {
    mkdirSync(dir, { recursive: true })
    accessSync(dir, fsc.W_OK)
    return true
  } catch {
    return false
  }
}

/** Lo que manda otra instancia, comprobado (no se fía: rutas absolutas o nada). */
function leerPedido(x: unknown): { proyecto: string | null; estado: string | null } {
  const o = (x && typeof x === 'object' ? x : {}) as Record<string, unknown>
  const ruta = (v: unknown) => (typeof v === 'string' && v.length < 4096 && isAbsolute(v) ? v : null)
  return { proyecto: ruta(o.proyecto), estado: ruta(o.estado) }
}

app.on('second-instance', (_e, _argv, _cwd, datos) => {
  const p = leerPedido(datos)
  if (PRUEBAS) otrasInstancias.push(p)
  if (ventana && !ventana.isDestroyed()) {
    if (ventana.isMinimized()) ventana.restore()
    ventana.focus()
  }
  if (!p.proyecto) return
  if (aislado) void espacio.abrirDeFuera(p.proyecto, p.estado)
  else pedidoPendiente = p
})

function arrancarServidor(): Promise<void> {
  conexion = null
  if (!opciones.proyecto) {
    fallo = { codigo: 'sin_proyecto', texto: null }
    return Promise.resolve()
  }
  if (!opciones.servidor) {
    fallo = { codigo: 'sin_programa', texto: t('principal.sinPrograma') }
    return Promise.resolve()
  }
  const args = ['--project', resolve(opciones.proyecto)]
  if (opciones.estado) args.push('--state', resolve(opciones.estado))
  args.push('--origin', ORIGEN_PAGINA)
  return new Promise((listo) => {
    let hecho = false
    let stderr = ''
    const terminar = (f: Fallo | null, c: LineaArranque | null) => {
      if (hecho) return
      hecho = true
      clearTimeout(reloj)
      fallo = f
      conexion = c
      // Si no arrancó, este hijo ya no es «el servicio»: que salga (porque se le mata por plazo o por una línea mala)
      // no es una caída y no se vuelve a lanzar solo. La página lo dice y ofrece reintentar.
      if (f && servidor === hijo) servidor = null
      listo()
    }
    let hijo: ChildProcess
    try {
      hijo = spawn(opciones.servidor!, args, { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true })
    } catch (e) {
      terminar(servicioPropio
        ? falloServicioPropio((e as NodeJS.ErrnoException).code, opciones.servidor!, (e as Error).message)
        : { codigo: 'sin_programa', texto: t('principal.noLanzado', { servidor: opciones.servidor ?? '', error: (e as Error).message }) }, null)
      return
    }
    servidor = hijo
    maxALaVez = Math.max(maxALaVez, [...hijos].filter((h) => !acabado(h)).length + 1)
    hijos.add(hijo)
    const reloj = setTimeout(() => {
      terminar({ codigo: 'no_arranca', texto: t('principal.noListo', { s: ESPERA_ARRANQUE_MS / 1000 }) }, null)
      parar(hijo)
    }, ESPERA_ARRANQUE_MS)
    hijo.stderr!.setEncoding('utf8')
    hijo.stderr!.on('data', (trozo: string) => {
      stderr = (stderr + trozo).slice(-4000)
    })
    const lineas = createInterface({ input: hijo.stdout! })
    lineas.once('line', (l) => {
      const r = leerLineaArranque(l)
      if ('error' in r) {
        terminar({ codigo: 'no_arranca', texto: r.error }, null)
        parar(hijo)
      } else terminar(null, r)
    })
    hijo.on('error', (e: NodeJS.ErrnoException) => {
      terminar(servicioPropio
        ? falloServicioPropio(e.code, opciones.servidor!, e.message)
        : { codigo: e.code === 'ENOENT' || e.code === 'EACCES' ? 'sin_programa' : 'no_arranca', texto: `${opciones.servidor}: ${e.message}` }, null)
    })
    hijo.on('exit', (codigo, senal) => {
      hijos.delete(hijo)
      if (!hecho) {
        terminar({ codigo: 'no_arranca', texto: ultimoMensaje(stderr) ?? t('principal.salio', { codigo: String(codigo ?? senal) }) }, null)
        return
      }
      if (servidor === hijo) {
        servidor = null
        if (!saliendo) void alCaerse(ultimoMensaje(stderr))
      }
    })
  })
}

/** El servicio se ha parado sin que se lo pidiéramos: se vuelve a arrancar (unas pocas veces) y se recarga la página. */
async function alCaerse(texto: string | null): Promise<void> {
  conexion = null
  if (arrancando) return
  const mio = turno
  const ahora = Date.now()
  while (rearranques.length && ahora - rearranques[0]! > 60_000) rearranques.shift()
  if (rearranques.length >= MAX_REARRANQUES) {
    fallo = { codigo: 'se_cayo', texto }
    cargarPagina()
    return
  }
  rearranques.push(ahora)
  // La página ya dice «sin conexión · reintentando» por su cuenta; se le deja un momento antes de recargar.
  rearranquesEnEspera++
  try {
    await new Promise((r) => setTimeout(r, ESPERA_REARRANQUE_MS))
  } finally {
    rearranquesEnEspera--
  }
  // Si entre tanto se abrió otro proyecto (o se está cerrando), este rearranque ya no toca.
  if (saliendo || turno !== mio) return
  await arrancarYCargar()
}

/** Arranca el servicio con la ventana ya a la vista diciendo «arrancando…»; al acabar, carga la página o el fallo. */
async function arrancarYCargar(): Promise<void> {
  if (arrancando || saliendo) return
  arrancando = true
  try {
    cargarPagina('#arrancando')
    await arrancarServidor()
    if (!fallo && conexion) espacio.alArrancar()
  } finally {
    arrancando = false
  }
  if (!saliendo) cargarPagina()
}

function cargarPagina(hash?: string): void {
  if (!ventana || ventana.isDestroyed()) return
  const destino = `${ORIGEN_PAGINA}/index.html${hash ?? (fallo ? hashSinServicio(fallo.codigo, fallo.texto) : '')}`
  void ventana.loadURL(destino)
}

/** Ya salió (o nunca llegó a estar vivo). */
const acabado = (h: ChildProcess) => h.exitCode !== null || h.signalCode !== null

/**
 * Para un servicio: se le cierra la entrada y SIGTERM; si a los 2 s sigue vivo, SIGKILL. Se resuelve cuando sale.
 * Un servicio colgado que no hace caso de nada no queda huérfano (N-11).
 */
function parar(h: ChildProcess): Promise<void> {
  if (acabado(h)) return Promise.resolve()
  return new Promise((listo) => {
    const matar = setTimeout(() => {
      if (!acabado(h)) h.kill('SIGKILL')
    }, PLAZO_SIGKILL_MS)
    h.once('exit', () => {
      clearTimeout(matar)
      listo()
    })
    try {
      h.stdin?.end()
    } catch {
      // ya cerrada
    }
    h.kill('SIGTERM')
  })
}

/** Para todos los servicios vivos; se resuelve cuando han salido todos (como mucho, poco más de 2 s). */
function cerrarServidores(): Promise<void> {
  saliendo = true
  return Promise.all([...hijos].map(parar)).then(() => undefined)
}

/**
 * Before any window, also the hidden one of `comprobarAislamiento`: with the first page, Chromium asks Google for the dictionary of the
 * system's language, and that does not go through `onBeforeRequest`.
 */
function noSpellChecker(): void {
  session.defaultSession.setSpellCheckerEnabled(false)
  session.defaultSession.setSpellCheckerLanguages([])
}

function prepararSesion(): void {
  const s = session.defaultSession
  // Lo que se está escribiendo (notas, la caja) se guarda a cada letra, pero Chromium lo lleva al disco cuando le parece, y cuanto
  // más se escribe, más lo retrasa: con un corte de golpe se perderían minutos. Así, como mucho, los dos últimos segundos.
  setInterval(() => s.flushStorageData(), 2000).unref()
  s.webRequest.onBeforeRequest((detalles, responder) => {
    const vale = peticionPermitida(detalles.url, conexion?.puerto ?? null)
    if (!vale) bloqueadas.push(detalles.url)
    responder({ cancel: !vale })
  })
  s.webRequest.onHeadersReceived((detalles, responder) => {
    if (detalles.url.startsWith(`${ORIGEN_PAGINA}/`) && detalles.resourceType === 'mainFrame') {
      responder({ responseHeaders: { ...detalles.responseHeaders, 'Content-Security-Policy': [csp(conexion?.puerto ?? null)] } })
    } else responder({})
  })
  s.setPermissionRequestHandler((_wc, _permiso, decidir) => decidir(false))
  s.setPermissionCheckHandler(() => false)

  protocol.handle('talos', async (peticion) => {
    const u = new URL(peticion.url)
    if (u.host !== 'ventana' || peticion.method !== 'GET') return new Response('Not found.', { status: 404 })
    const fichero = ficheroDelPaquete(DIR_PAGINA, u.pathname)
    if (!fichero) return new Response('Not found.', { status: 404 })
    try {
      const datos = await readFile(fichero)
      const cabeceras: Record<string, string> = { 'Content-Type': tipoDeFichero(fichero), 'X-Content-Type-Options': 'nosniff' }
      if (fichero.endsWith('.html')) cabeceras['Content-Security-Policy'] = csp(conexion?.puerto ?? null)
      // La página sale ya con su tema en <html>: sin parpadeo al arrancar ni al recargar.
      const cuerpo = fichero.endsWith('.html') ? conAtributos(datos.toString('utf8'), espacio.atributos()) : datos
      return new Response(cuerpo, { status: 200, headers: cabeceras })
    } catch {
      return new Response('Not found.', { status: 404 })
    }
  })
}

function crearVentana(): BrowserWindow {
  const v = new BrowserWindow({
    title: 'TALOS',
    icon: ICONO,
    width: opciones.tamano?.ancho ?? 1600,
    height: opciones.tamano?.alto ?? 960,
    useContentSize: opciones.tamano !== null,
    minWidth: 1100,
    minHeight: 640,
    show: false,
    backgroundColor: espacio.fondo(),
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      spellcheck: false,
      navigateOnDragDrop: false,
      webviewTag: false,
    },
  })
  v.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  // Solo se deja recargar la propia página (el botón «Recargar la ventana» y el cambio de estado del servicio); ir a
  // cualquier otro sitio se corta.
  v.webContents.on('will-navigate', (e) => {
    if (!esLaPagina(e.url)) e.preventDefault()
  })
  v.webContents.on('will-redirect', (e) => e.preventDefault())
  v.webContents.on('will-attach-webview', (e) => e.preventDefault())
  v.once('ready-to-show', () => v.show())
  vigilarCierre(v, {
    ocupados: () => (saliendo ? [] : (lanzador?.ocupados() ?? [])),
    preguntar: async (p) => (await dialog.showMessageBox(v, p)).response,
    salir: () => app.quit(),
  })
  v.on('closed', () => {
    ventana = null
  })
  return v
}

const deLaPagina = (e: Electron.IpcMainEvent | Electron.IpcMainInvokeEvent): boolean => (e.senderFrame?.url ?? '').startsWith(`${ORIGEN_PAGINA}/`)

ipcMain.on('talos:conexion', (e) => {
  if (!deLaPagina(e) || !conexion) {
    e.returnValue = { url: null, clave: null, version: null, pruebas: PRUEBAS }
    return
  }
  e.returnValue = { url: conexion.url, clave: conexion.clave, version: conexion.version, pruebas: PRUEBAS }
})

// La página pide volver a arrancar el servicio (no arrancó, o se paró y no volvió). Si ya hay uno vivo, se recarga.
ipcMain.on('talos:reintentar', (e) => {
  if (!deLaPagina(e) || arrancando || saliendo || espacio.cambiando()) return
  rearranques.length = 0
  if (servidor && conexion) {
    cargarPagina()
    return
  }
  void arrancarYCargar()
})

app.on('web-contents-created', (_e, wc) => {
  wc.setWindowOpenHandler(() => ({ action: 'deny' }))
  wc.on('will-navigate', (ev) => {
    if (!esLaPagina(ev.url)) ev.preventDefault()
  })
})

/** ¿Es la página de la ventana (talos://ventana/index.html, con cualquier #)? */
function esLaPagina(url: string): boolean {
  try {
    const u = new URL(url)
    return `${u.protocol}//${u.host}` === ORIGEN_PAGINA && u.pathname === '/index.html' && u.search === ''
  } catch {
    return false
  }
}

/**
 * El aviso de «sin aislamiento» en un cuadro del sistema (GTK: sin página ni proceso de dibujo). Cada botón copia su orden
 * y el cuadro vuelve a salir diciéndolo: la app sigue viva, así lo copiado sigue en el portapapeles hasta cerrarlo.
 */
function avisarSinAislamiento(aviso: AvisoSinAislamiento): void {
  const botones = [...aviso.ordenes.map((o) => o.boton), t('principal.aisl.cerrar')]
  let mensaje = aviso.mensaje
  for (;;) {
    const i = dialog.showMessageBoxSync({
      type: 'error', title: aviso.titulo, message: mensaje, detail: aviso.detalle, buttons: botones,
      defaultId: botones.length - 1, cancelId: botones.length - 1, noLink: true,
    })
    const o = aviso.ordenes[i]
    if (!o) return
    clipboard.writeText(o.orden)
    mensaje = t('principal.aisl.pegala', { hecho: o.hecho })
  }
}

/** Lo que el aviso del AppImage necesita saber del equipo para no decir nada que no sepa (`Equipo`). */
function mirarEquipo(): Equipo {
  let restringe = ''
  try {
    restringe = readFileSync('/proc/sys/kernel/apparmor_restrict_unprivileged_userns', 'utf8').trim()
  } catch {
    // sin AppArmor (o sin esa opción): no restringe
  }
  return {
    espaciosDeNombres: spawnSync('unshare', ['-Ur', 'true'], { stdio: 'ignore', timeout: 5000 }).status === 0,
    appArmorRestringe: restringe === '1',
    apt: existsSync('/usr/bin/apt'),
    apparmorParser: existsSync('/usr/sbin/apparmor_parser') || existsSync('/sbin/apparmor_parser'),
  }
}

/** En la salida de errores, una primera línea que lo dice sola y después el aviso entero. */
function decirSinAislamiento(aviso: AvisoSinAislamiento): void {
  console.error(`[talos] ${t('principal.aisl.primera')}\n${aviso.mensaje}\n\n${aviso.detalle}`)
}

/**
 * La comprobación en positivo no ha pasado: lo dice en la salida de errores y sale con 1. Con pantalla, el cuadro lo enseña
 * otra app lanzada solo para eso (`motivoDeOtra`), con su carpeta temporal y sin cerrojo: esta ya tiene un Chromium sobre
 * la carpeta de datos de verdad, y mientras siguiera viva otro TALOS que se abriera la encontraría cogida.
 */
function salirSinAislamiento(motivo: string): void {
  decirSinAislamiento(avisoSinAislamiento({ appimage: process.env.APPIMAGE || null, version: app.getVersion(), quita: [], motivo, equipo: null }))
  if (conPantalla) {
    const otra = spawn(process.env.APPIMAGE || process.execPath, process.argv.slice(1), {
      detached: true, stdio: 'ignore', env: { ...process.env, [VARIABLE_AVISO]: motivo },
    })
    otra.on('error', (e) => console.error(`[talos] could not show the notice: ${e.message}`))
    otra.unref()
  }
  app.exit(1)
}

/**
 * La comprobación en positivo, con Electron listo y antes de nada del proyecto o del servicio: una página vacía y oculta
 * (`about:blank`, sin preload) y lo que dice /proc/<pid>/status de su proceso y del de dibujo (`motivoSinAislamiento`).
 * La página de verdad sale del mismo zygote, con las mismas banderas. Devuelve también la ventana de la sonda: se cierra
 * cuando ya hay otra (si no, «window-all-closed» cerraría la app).
 */
async function comprobarAislamiento(): Promise<{ sonda: BrowserWindow; motivo: string | null }> {
  const sonda = new BrowserWindow({ show: false, webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: false } })
  const status = (pid: number) => {
    try {
      return readFileSync(`/proc/${pid}/status`, 'utf8')
    } catch {
      return ''
    }
  }
  let reloj: NodeJS.Timeout | undefined
  try {
    const plazo = new Promise<never>((_, no) => {
      reloj = setTimeout(() => no(new Error(t('principal.aisl.paginaVacia'))), 20_000)
    })
    await Promise.race([sonda.loadURL('about:blank'), plazo])
    const pagina = leerAislamiento(status(sonda.webContents.getOSProcessId()))
    // El de dibujo arranca con Chromium; si justo se está relanzando, se le deja un momento (con --in-process-gpu no sale).
    let gpu = app.getAppMetrics().filter((m) => m.type === 'GPU')
    for (let i = 0; i < 10 && gpu.length === 0; i++) {
      await new Promise((r) => setTimeout(r, 200))
      gpu = app.getAppMetrics().filter((m) => m.type === 'GPU')
    }
    return { sonda, motivo: motivoSinAislamiento(pagina, gpu.map((m) => leerAislamiento(status(m.pid)))) }
  } catch (e) {
    return { sonda, motivo: t('principal.aisl.noComprobado', { error: (e as Error).message }) }
  } finally {
    clearTimeout(reloj)
  }
}

app.whenReady().then(async () => {
  if (avisoDeEntrada) {
    // Ya dicho en la salida de errores; aquí solo llega con pantalla.
    avisarSinAislamiento(avisoDeEntrada)
    salirTrasAviso()
    return
  }
  if (!primera) return
  noSpellChecker()
  // Nada del proyecto (ni la página, ni lo que pida otra instancia) ni el servicio antes de esto.
  const comprobado = app.isPackaged ? await comprobarAislamiento() : null
  if (comprobado?.motivo) {
    salirSinAislamiento(comprobado.motivo)
    return
  }
  aislado = true
  espacio.alEmpezar()
  Menu.setApplicationMenu(null)
  prepararSesion()
  // Los agentes de Claude Code (contrato ventana-agentes-v3): su propio canal y su propio cierre.
  // Mientras se cambia de proyecto no hay ninguno abierto: un agente a medio lanzar no arranca en el que se deja.
  // Sin carpeta de estado elegida, el agente y `talos-mcp` usan la de serie: la misma para los dos, y dicha (solo se lee, D-161).
  const abierto = () => (espacio.cambiando() ? { carpeta: null, estado: null } : {
    carpeta: opciones.proyecto ? resolve(opciones.proyecto) : null,
    estado: carpetaDeEstado(),
  })
  lanzador = registrarLanzador({ proyecto: abierto, ventana: () => ventana, esLaPagina, pruebas: PRUEBAS, programas })
  ventana = crearVentana()
  comprobado?.sonda.destroy()
  // La ventana sale enseguida con «arrancando el servicio…»; el servicio arranca detrás.
  await arrancarYCargar()
  if (pedidoPendiente?.proyecto) void espacio.abrirDeFuera(pedidoPendiente.proyecto, pedidoPendiente.estado)
})

app.on('window-all-closed', () => app.quit())
// Al cerrar: la app espera a que salgan los servicios (SIGTERM y, a los 2 s, SIGKILL) y después sale de verdad.
app.on('before-quit', (e) => {
  if (cierreListo) return
  const vivos = [...hijos].filter((h) => !acabado(h))
  if (vivos.length === 0) {
    saliendo = true
    return
  }
  e.preventDefault()
  // Por si algo se cuelga: no se espera más que el plazo de SIGKILL y un margen.
  const tope = setTimeout(() => { cierreListo = true; app.quit() }, PLAZO_SIGKILL_MS + 1500)
  void cerrarServidores().then(() => {
    clearTimeout(tope)
    cierreListo = true
    app.quit()
  })
})
// Último recurso si el proceso sale sin pasar por `before-quit` (app.exit, un fallo): nada queda vivo.
process.on('exit', () => {
  for (const h of hijos) if (!acabado(h)) h.kill('SIGKILL')
})
