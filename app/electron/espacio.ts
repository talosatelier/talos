// Ajustes de la ventana y «Abrir otro proyecto», del lado del proceso principal.
//
// - Ajustes: se leen de la carpeta de datos de la app al arrancar (roto u otra versión: de fábrica y un aviso), van a
//   la página por el puente y vuelven validados para guardarse. El tema se pone en <html> al servir la página.
// - Proyecto: la ruta la elige el diálogo del sistema o sale de la lista de recientes que se guarda aquí; la página
//   solo nombra una entrada por su id. Antes de cambiar se comprueba la carpeta; si no vale, se dice y no se toca
//   nada. Al cambiar se paran todos los servicios (y se espera a que salgan) antes de arrancar el nuevo; si el nuevo no
//   arranca, se vuelve al de antes y se dice por qué.
// - Otra instancia de la app (con la misma carpeta de datos) no abre ventana: le pasa a esta su --project, que se
//   abre por el mismo camino que «Abrir otro…» (con sus comprobaciones), o se dice por qué no.
// - A project from an earlier TALOS is not opened, and the answer carries an id: with it the page can ask for a converted copy
//   (`converter.ts`). Where to leave it, the system dialog asks; the copy is opened by the same path as any other project.
// - Aquí no se toca el disco de un proyecto: lo mira otro proceso, con plazo (`comprobacion.ts`). Un disco que no contesta
//   no puede parar este proceso (la ventana dejaría de responder, y Chromium lo mata si otra instancia le habla entonces).
// - «Como el sistema» lo decide el proceso principal (`nativeTheme`): con eso sirve la página y pinta el fondo de la
//   ventana antes de que exista la página, y se lo dice a la página (al cargar y cada vez que cambia).

import { app, dialog, ipcMain, nativeTheme, utilityProcess, type BrowserWindow, type IpcMainEvent, type IpcMainInvokeEvent } from 'electron'
import { mkdirSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { atributosDeAjustes, idiomaEfectivo, validarCambio, type Ajustes } from '../src/ajustes/forma.ts'
import { idioma, ponerIdioma, t } from '../src/idioma/idioma.ts'
import { idiomaDelEquipo } from './idioma.ts'
import { cargarAjustes, FICHERO_AJUSTES, fondoDeVentana, guardarCambio, textoDeErrorAlGuardar } from './ajustes.ts'
import { crearComprobador, type Comprobacion } from './comprobacion.ts'
import { barrerTemporales } from './fichero.ts'
import { Converter, freeName, shortList } from './converter.ts'
import { cerrarConLaApp } from './programa-aparte-canal.ts'
import type { Programas } from './programas.ts'
import { apuntarReciente, buscarReciente, cargarRecientes, FICHERO_RECIENTES, idDeReciente, mirarCarpeta, type EnDisco, type Reciente } from './proyectos.ts'

/** Cuánto se espera a que un disco diga si la carpeta de un reciente sigue ahí; después, «no contesta». */
const PLAZO_DISCO_MS = 3000
/** Cuánto se espera a que un disco deje comprobar entera la carpeta que se quiere abrir; después, «no contesta». */
const PLAZO_COMPROBAR_MS = 5000

/** De dónde salió la carpeta de estado abierta (lo dice la hoja de ajustes). */
export type OrigenEstado = 'dado' | 'convencion' | 'serie' | 'elegido' | 'reciente' | null

export interface Motor {
  ventana: () => BrowserWindow | null
  /** Hay un arranque o un cierre en marcha. */
  ocupado: () => boolean
  /** Agentes a media tarea. La página solo enseña los del proyecto abierto: al cambiar, seguirían gastando sin verse. */
  agentesTrabajando: () => number
  /** Cierra los agentes en reposo del proyecto que se deja; se cumple cuando no queda ninguno. */
  soltarAgentes: () => Promise<void>
  /** What «Machining» would lose by changing project now; null if nothing. */
  machiningAtWork: () => 'plan' | 'pdf' | null
  actual: () => { proyecto: string | null; estado: string | null }
  deLaPagina: (e: IpcMainEvent | IpcMainInvokeEvent) => boolean
  /** Para todos los servicios vivos sin que cuente como caída; se resuelve cuando han salido todos. */
  pararTodos: () => Promise<void>
  /** La carpeta de estado de serie de TALOS, para un encargo nuevo sin otra. */
  estadoDeSerie: () => string
  programas: () => Programas
  /** Pone proyecto y estado, arranca el servicio y carga la página. Devuelve por qué no arrancó, o null. */
  abrir: (proyecto: string, estado: string | null) => Promise<string | null>
}

/** `convert`: it is a project from an earlier TALOS; with this id the page can ask for a converted copy. */
export type Respuesta = { ok: true } | { ok: false; texto: string | null; convert?: string }

/** Lo que la página ve del espacio de trabajo (por el puente, al cargar). */
export interface VistaEspacio {
  proyecto: string | null
  estado: string | null
  origenEstado: OrigenEstado
  /** `existe`: null mientras no se sabe (se mira aparte, `mirarCarpeta`); lo que se sepa después llega por `talos:recientes`. */
  recientes: (Reciente & { existe: EnDisco | null })[]
  /** Lo que pasó al intentar abrir otro proyecto, con un número para enseñarlo una sola vez. */
  aviso: { n: number; texto: string; convert?: string } | null
}

/** `carpeta`: la de datos, si no es la de siempre (la temporal del aviso de «sin aislamiento»). */
export function prepararEspacio(motor: Motor, carpeta: string | null) {
  // En pruebas (y para quien quiera otra carpeta), la carpeta de datos se da con TALOS_APP_DATA.
  const otra = carpeta ?? process.env.TALOS_APP_DATA
  if (otra) {
    mkdirSync(otra, { recursive: true })
    app.setPath('userData', resolve(otra))
  }
  const datos = app.getPath('userData')
  const leidos = cargarAjustes(datos)
  if (leidos.registro) console.warn(`[talos] ${leidos.registro} (${join(datos, FICHERO_AJUSTES)})`)
  let ajustes: Ajustes = leidos.ajustes
  let avisoAjustes = leidos.aviso
  // El idioma de este proceso (sus avisos, sus diálogos) es el de la página: el elegido o, si no, el del sistema.
  const sistemaIdioma = idiomaDelEquipo()
  const ponerElIdioma = () => ponerIdioma(idiomaEfectivo(ajustes.idioma, sistemaIdioma))
  ponerElIdioma()
  let recientes = cargarRecientes(datos)
  let origenEstado: OrigenEstado = motor.actual().estado ? 'dado' : null
  let aviso: VistaEspacio['aviso'] = null
  let avisos = 0
  let cambiando = false
  /** Se está comprobando (en otro proceso) lo que se quiere abrir. */
  let comprobando = false

  const comprobar = crearComprobador((pedido) => {
    const h = utilityProcess.fork(join(__dirname, 'comprobar.cjs'), [pedido], { stdio: ['ignore', 'pipe', 'ignore'], serviceName: 'TALOS check folder', env: { ...process.env, TALOS_APP_LANGUAGE: idioma() } })
    h.on('error', () => undefined) // sale después: lo dice `alSalir`
    return {
      salida: h.stdout!,
      alSalir: (f) => h.once('exit', f),
      // SIGKILL: uno que espera a un disco no atiende a nada más.
      matar: () => {
        try {
          if (h.pid) process.kill(h.pid, 'SIGKILL')
        } catch {
          // ya salió
        }
      },
    }
  }, PLAZO_COMPROBAR_MS)

  // Si la carpeta de cada reciente sigue en el disco: se mira aparte y con plazo, nunca al dar la vista (un disco que no
  // contesta no puede parar la ventana). Se vuelve a mirar en cada vista; cada respuesta que cambia algo va a la página.
  // Mientras el proceso que mira una carpeta no ha salido (también uno colgado), se usa su respuesta y no se lanza otro.
  const enDisco = new Map<string, EnDisco>()
  const enVuelo = new Map<string, Promise<EnDisco>>()
  const recientesDeLaVista = () => recientes.map((r) => ({ ...r, existe: enDisco.get(r.proyecto) ?? null }))
  const mirar = (carpeta: string): Promise<EnDisco> => {
    const ya = enVuelo.get(carpeta)
    if (ya) return ya
    let salido = false
    const p = mirarCarpeta(carpeta, PLAZO_DISCO_MS, () => {
      salido = true
      enVuelo.delete(carpeta)
    }).then((e) => {
      if (enDisco.get(carpeta) !== e) {
        enDisco.set(carpeta, e)
        const v = motor.ventana()
        if (recientes.some((r) => r.proyecto === carpeta) && v && !v.isDestroyed()) v.webContents.send('talos:recientes', recientesDeLaVista())
      }
      return e
    })
    if (!salido) enVuelo.set(carpeta, p)
    return p
  }

  const vista = (): VistaEspacio => {
    const a = motor.actual()
    for (const r of recientes) void mirar(r.proyecto)
    return { proyecto: a.proyecto, estado: a.estado, origenEstado, recientes: recientesDeLaVista(), aviso }
  }

  const converter = new Converter({
    programs: motor.programas, env: process.env,
    tell: (converting) => {
      const v = motor.ventana()
      if (v && !v.isDestroyed()) v.webContents.send('talos:converting', converting)
    },
  })
  cerrarConLaApp(converter)
  /** The projects from an earlier TALOS somebody has tried to open, by the id the page gets: it never sends a path. */
  const earlier = new Map<string, string>()
  const convertible = (c: { earlier?: string }): { convert?: string } => {
    if (c.earlier === undefined) return {}
    const id = idDeReciente(c.earlier, null)
    earlier.set(id, c.earlier)
    return { convert: id }
  }

  const yaSeAbre = (): string => t(converter.hayVivos() ? 'convert.busy' : 'principal.esp.yaSeAbre')
  /** Por qué no se puede cambiar de proyecto (o de carpeta de estado) con agentes trabajando; null si no hay ninguno. */
  const porLosAgentes = (): string | null => {
    const n = motor.agentesTrabajando()
    if (n === 0) return null
    return t('principal.esp.agentes', { n })
  }
  /** Why the project (or the state folder) cannot be changed now: agents at work, or a plan or a sheet of «Machining» half made. */
  const whyNotNow = (): string | null => {
    const making = motor.machiningAtWork()
    return porLosAgentes() ?? (making && t(making === 'plan' ? 'machining.program.stayPlan' : 'machining.program.stayPdf'))
  }

  /** Una apertura cada vez, desde que se empieza a comprobar la carpeta (que puede tardar hasta el plazo). */
  async function deUnaEnUna(abrir: () => Promise<Respuesta>): Promise<Respuesta> {
    if (comprobando || cambiando || motor.ocupado()) return { ok: false, texto: yaSeAbre() }
    comprobando = true
    aviso = null
    try {
      return await abrir()
    } finally {
      comprobando = false
    }
  }

  /** Cambia de proyecto. Solo con rutas ya comprobadas, que vienen del diálogo o de la lista de recientes. */
  async function cambiar(proyecto: string, estado: string | null, origen: OrigenEstado): Promise<Respuesta> {
    const a = motor.actual()
    if (a.proyecto === proyecto && a.estado === estado) return { ok: false, texto: t('principal.esp.yaAbierto') }
    if (cambiando || motor.ocupado()) return { ok: false, texto: yaSeAbre() }
    const agentes = whyNotNow()
    if (agentes) return { ok: false, texto: agentes }
    cambiando = true
    try {
      const antes = { ...a, origen: origenEstado }
      await motor.soltarAgentes()
      await motor.pararTodos()
      origenEstado = origen
      const fallo = await motor.abrir(proyecto, estado)
      if (fallo === null) return { ok: true }
      // No arrancó: se vuelve al de antes y la página lo dice al cargar (esta respuesta ya no le llega).
      const dicho = t('principal.esp.noAbierto', { proyecto, fallo })
      aviso = { n: ++avisos, texto: t('principal.esp.sigues', { dicho, antes: antes.proyecto ?? t('principal.esp.ninguno') }) }
      origenEstado = antes.origen
      if (antes.proyecto) {
        const otraVez = await motor.abrir(antes.proyecto, antes.estado)
        // Si el de antes tampoco arranca, no se dice «sigues con…»: no hay ninguno.
        if (otraVez !== null) aviso = { n: aviso.n, texto: t('principal.esp.tampoco', { dicho, antes: antes.proyecto, error: otraVez }) }
      }
      return { ok: false, texto: aviso.texto }
    } finally {
      cambiando = false
    }
  }

  const noDeLaPagina: Respuesta = { ok: false, texto: null }
  /** Without a project open there is no previous one to go on with. */
  const goesOn = (): string => (motor.actual().proyecto ? t('principal.esp.siguesAntes') : '')
  const noVale = (c: Comprobacion & { ok: false }, sigue = goesOn()): Respuesta => ({ ok: false, texto: `${c.texto} ${sigue}`.trim(), ...convertible(c) })

  /**
   * La carpeta en la que se abre el diálogo: la que tiene dentro el proyecto, si su disco contesta (el diálogo la mira
   * desde este proceso); si no, la que ponga el sistema.
   */
  const dondeEmpezar = async (proyecto: string | null): Promise<string | undefined> => {
    if (!proyecto) return undefined
    const dentroDe = dirname(proyecto)
    return (await mirar(dentroDe)) === true ? dentroDe : undefined
  }

  /** El fondo de la ventana nativa, el del tema que se ve (el elegido, o el del sistema con «como el sistema»). */
  const pintarFondo = () => {
    const v = motor.ventana()
    if (v && !v.isDestroyed()) v.setBackgroundColor(fondoDeVentana(ajustes, nativeTheme.shouldUseDarkColors))
  }
  // El sistema pasa a claro u oscuro con la app abierta: el fondo nativo y la página lo siguen (la página no lo decide).
  nativeTheme.on('updated', () => {
    pintarFondo()
    const v = motor.ventana()
    if (v && !v.isDestroyed()) v.webContents.send('talos:sistema', nativeTheme.shouldUseDarkColors)
  })

  ipcMain.on('talos:ajustes', (e) => {
    e.returnValue = motor.deLaPagina(e) ? { ajustes, aviso: avisoAjustes, sistemaOscuro: nativeTheme.shouldUseDarkColors, sistemaIdioma } : null
  })
  // La página manda solo lo que cambió; se aplica sobre lo que hay en el disco (por si cambió por fuera).
  ipcMain.handle('talos:ajustes:guardar', (e, x: unknown): Respuesta => {
    if (!motor.deLaPagina(e)) return noDeLaPagina
    const cambio = validarCambio(x)
    if (!cambio) return { ok: false, texto: t('ajustesFichero.noSeEntienden') }
    try {
      ajustes = guardarCambio(datos, cambio, ajustes)
    } catch (err) {
      // Valen hasta cerrar: la ventana los enseña y el fondo nativo los sigue. El detalle, al registro.
      ajustes = { ...ajustes, ...cambio }
      console.warn(`[talos] settings not saved in ${datos}: ${(err as Error).message}`)
      ponerElIdioma()
      pintarFondo()
      return { ok: false, texto: textoDeErrorAlGuardar(err) }
    }
    avisoAjustes = null
    ponerElIdioma()
    pintarFondo()
    return { ok: true }
  })
  ipcMain.on('talos:espacio', (e) => {
    e.returnValue = motor.deLaPagina(e) ? vista() : null
  })
  // Nada de lo que mande la página se usa como ruta: ni un argumento de estas dos, ni otra cosa que un id de la lista.
  ipcMain.handle('talos:proyecto:abrir', async (e): Promise<Respuesta> => {
    const v = motor.ventana()
    if (!motor.deLaPagina(e) || !v) return noDeLaPagina
    if (comprobando || cambiando || motor.ocupado()) return { ok: false, texto: yaSeAbre() }
    const actual = motor.actual().proyecto
    const r = await dialog.showOpenDialog(v, {
      title: t('principal.esp.abrirTitulo'), buttonLabel: t('principal.esp.abrir'), properties: ['openDirectory', 'dontAddToRecent'],
      defaultPath: await dondeEmpezar(actual),
    })
    const elegida = r.canceled ? undefined : r.filePaths[0]
    if (!elegida) return { ok: false, texto: null }
    return deUnaEnUna(async () => {
      const c = await comprobar({ que: 'proyecto', proyecto: elegida, estado: null, convencion: true })
      return c.ok ? cambiar(c.proyecto, c.estado, c.estado ? 'convencion' : null) : noVale(c)
    })
  })
  // La carpeta de un encargo nuevo: vale también vacía. Es el diálogo del sistema quien la elige, o la crea.
  ipcMain.handle('talos:proyecto:nuevo', async (e): Promise<Respuesta> => {
    const v = motor.ventana()
    if (!motor.deLaPagina(e) || !v) return noDeLaPagina
    if (comprobando || cambiando || motor.ocupado()) return { ok: false, texto: yaSeAbre() }
    const r = await dialog.showOpenDialog(v, {
      title: t('principal.esp.nuevoTitulo'), buttonLabel: t('principal.esp.elegir'), properties: ['openDirectory', 'createDirectory', 'dontAddToRecent'],
      defaultPath: await dondeEmpezar(motor.actual().proyecto),
    })
    const elegida = r.canceled ? undefined : r.filePaths[0]
    if (!elegida) return { ok: false, texto: null }
    return deUnaEnUna(async () => {
      const serie = motor.estadoDeSerie()
      const c = await comprobar({ que: 'nuevo', proyecto: elegida, serie, home: app.getPath('home') })
      if (!c.ok) return noVale(c)
      // El mismo que ya está abierto: no hay nada que cambiar, y el encargo sigue ahí.
      if (motor.actual().proyecto === c.proyecto) return { ok: true }
      return cambiar(c.proyecto, c.estado, c.estado === serie ? 'serie' : 'convencion')
    })
  })
  ipcMain.handle('talos:proyecto:estado', async (e): Promise<Respuesta> => {
    const v = motor.ventana()
    const proyecto = motor.actual().proyecto
    if (!motor.deLaPagina(e) || !v) return noDeLaPagina
    if (!proyecto) return { ok: false, texto: t('principal.esp.sinProyecto') }
    if (comprobando || cambiando || motor.ocupado()) return { ok: false, texto: yaSeAbre() }
    const r = await dialog.showOpenDialog(v, {
      title: t('principal.esp.estadoTitulo'), buttonLabel: t('principal.esp.elegir'), properties: ['openDirectory', 'dontAddToRecent'],
      defaultPath: await dondeEmpezar(proyecto),
    })
    const elegida = r.canceled ? undefined : r.filePaths[0]
    if (!elegida) return { ok: false, texto: null }
    return deUnaEnUna(async () => {
      const c = await comprobar({ que: 'estado', proyecto, estado: elegida })
      return c.ok ? cambiar(proyecto, c.estado, 'elegido') : noVale(c, t('principal.esp.sigueLaDeAntes'))
    })
  })
  ipcMain.handle('talos:proyecto:reciente', async (e, id: unknown): Promise<Respuesta> => {
    if (!motor.deLaPagina(e)) return noDeLaPagina
    const r = buscarReciente(recientes, id)
    if (!r) return { ok: false, texto: t('principal.esp.noReciente') }
    return deUnaEnUna(async () => {
      const c = await comprobar({ que: 'proyecto', proyecto: r.proyecto, estado: r.estado, convencion: false, reciente: true })
      return c.ok ? cambiar(c.proyecto, r.estado, r.estado ? 'reciente' : null) : noVale(c)
    })
  })

  /** The converted copy of a project from an earlier TALOS: where, the system dialog asks. If it ends well, it is opened. */
  async function convertCopy(project: string, id: string, v: BrowserWindow): Promise<Respuesta> {
    const agents = whyNotNow()
    if (agents) return { ok: false, texto: agents, convert: id }
    const beside = (await dondeEmpezar(project)) !== undefined
    const r = await dialog.showSaveDialog(v, {
      title: t('convert.dialog.title'), buttonLabel: t('convert.dialog.accept'), properties: ['createDirectory', 'dontAddToRecent'],
      ...(beside ? { defaultPath: await freeName(project, (path) => mirarCarpeta(path, PLAZO_DISCO_MS)) } : {}),
    })
    if (r.canceled || !r.filePath) return { ok: false, texto: null }
    const folder = resolve(r.filePath)
    const done = await converter.convert(project, folder)
    if (!done.done) return done.stopped ? { ok: false, texto: null } : { ok: false, texto: t('convert.failed', { project, why: done.why }), convert: id }
    const notOpened = (why: string): Respuesta => ({ ok: false, texto: t('convert.notOpened', { folder, why }) })
    if (done.stopped) return notOpened(t('convert.stopped'))
    const c = await comprobar({ que: 'proyecto', proyecto: folder, estado: null, convencion: true })
    if (!c.ok) return notOpened(c.texto)
    const cannot = whyNotNow() ?? (motor.ocupado() ? yaSeAbre() : null)
    if (cannot) return notOpened(cannot)
    // The page reads it when it loads with the copy open; if it does not start, `cambiar` puts its own.
    const [n, loads] = [done.links.length, done.loads.length]
    const said = [
      ...(n > 0 ? [t('convert.links', { n, folder, list: shortList(done.links) })] : []),
      ...(loads > 0 ? [t('convert.loads', { n: loads, list: shortList(done.loads) })] : []),
    ]
    if (said.length > 0) aviso = { n: ++avisos, texto: said.join(' ') }
    return cambiar(c.proyecto, c.estado, c.estado ? 'convencion' : null)
  }
  ipcMain.handle('talos:project:convert', async (e, id: unknown): Promise<Respuesta> => {
    const v = motor.ventana()
    if (!motor.deLaPagina(e) || !v) return noDeLaPagina
    const project = typeof id === 'string' ? earlier.get(id) : undefined
    if (project === undefined) return { ok: false, texto: t('convert.unknown') }
    // The dialog too goes inside: while it is there, nothing else is opened and there is no second one.
    return deUnaEnUna(() => convertCopy(project, id as string, v))
  })
  ipcMain.handle('talos:project:stop-converting', async (e): Promise<void> => {
    if (motor.deLaPagina(e)) await converter.parar()
  })
  ipcMain.handle('talos:project:converting', (e): boolean => motor.deLaPagina(e) && converter.hayVivos())

  /**
   * Un aviso para la página fuera de una petición suya (otra instancia pidió algo): se le manda sin recargar (lo que
   * tiene abierto sigue abierto). Si la página no lo recibe (se está cargando), lo lee al cargar, con la vista.
   */
  const avisar = (texto: string, more: { convert?: string } = {}) => {
    aviso = { n: ++avisos, texto, ...more }
    const v = motor.ventana()
    if (v && !v.isDestroyed()) v.webContents.send('talos:aviso', aviso)
  }

  /**
   * Otra instancia de la app pidió abrir un proyecto (su --project, y su --state si lo dio): por el mismo camino que
   * «Abrir otro…», con las mismas comprobaciones. Si es el que ya está abierto, nada.
   */
  async function abrirDeFuera(proyecto: string, estado: string | null): Promise<void> {
    const esElDeAhora = (p: string, e: string | null) => {
      const a = motor.actual()
      return a.proyecto === p && (estado === null || a.estado === e)
    }
    if (esElDeAhora(proyecto, estado)) return
    const texto = t('principal.esp.otroAbriendo', { proyecto })
    if (cambiando || motor.ocupado()) {
      // Sin recargar: la página se recarga sola al acabar lo que está en marcha, y lo verá.
      aviso = { n: ++avisos, texto }
      return
    }
    if (comprobando) return avisar(texto)
    await deUnaEnUna(async () => {
      const c = await comprobar({ que: 'proyecto', proyecto, estado, convencion: estado === null })
      if (!c.ok) avisar(`${c.texto} ${goesOn()}`.trim(), convertible(c))
      else if (esElDeAhora(c.proyecto, c.estado)) return { ok: true }
      // Mientras se comprobaba, el servicio se cayó y está volviendo a arrancar.
      else if (motor.ocupado()) aviso = { n: ++avisos, texto }
      else if (whyNotNow()) avisar(t('principal.esp.noSeAbrio', { proyecto: c.proyecto, porque: whyNotNow()! }))
      else return cambiar(c.proyecto, c.estado, estado !== null ? 'dado' : c.estado ? 'convencion' : null)
      return { ok: false, texto: null }
    })
  }

  return {
    datos,
    abrirDeFuera,
    /** Al arrancar la instancia única: se barren los temporales que dejó un cierre a mitad de guardar. */
    alEmpezar: () => {
      const b = barrerTemporales(datos, [FICHERO_AJUSTES, FICHERO_RECIENTES])
      if (b.length) console.warn(`[talos] half-written temporary files deleted from ${datos}: ${b.join(', ')}`)
    },
    /** Atributos de <html> para servir la página ya con su tema. */
    atributos: () => atributosDeAjustes(ajustes, nativeTheme.shouldUseDarkColors, sistemaIdioma),
    fondo: () => fondoDeVentana(ajustes, nativeTheme.shouldUseDarkColors),
    cambiando: () => cambiando,
    /** El servicio arrancó con el proyecto de ahora: va el primero de los recientes. */
    alArrancar: () => {
      const a = motor.actual()
      if (!a.proyecto) return
      try {
        recientes = apuntarReciente(datos, recientes, a.proyecto, a.estado, new Date().toISOString())
      } catch (err) {
        recientes = (err as { lista?: Reciente[] }).lista ?? recientes
        console.warn(`[talos] could not save the list of recent projects in ${datos}: ${(err as Error).message}`)
      }
    },
  }
}
