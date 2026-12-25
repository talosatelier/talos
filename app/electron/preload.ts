// Preload (con sandbox): la página recibe solo {url, clave, version} del servicio (y `pruebas` si la app se lanzó para
// pruebas), más una función para pedir que se vuelva a arrancar el servicio. Nada más de Node ni de Electron.
// Para la hoja de ajustes: los ajustes guardados y cómo guardarlos (los valida el proceso principal), y el proyecto
// abierto con sus recientes. Abrir otro proyecto (o la carpeta de un encargo nuevo) no lleva ninguna ruta: la elige el diálogo del sistema o se nombra un
// reciente por su id. «Como el sistema» lo decide el proceso principal: va con los ajustes (`sistemaOscuro`) y cada
// cambio del sistema llega por `alCambiarSistema`. Un aviso del espacio que llega después de cargar (otra instancia
// pidió algo que no se pudo abrir) llega por `alAviso`, sin recargar la página. Si la carpeta de cada reciente sigue en
// el disco se sabe después de cargar (se mira aparte, con plazo): llega por `alRecientes`, también lo que llegó antes de
// que la página lo pidiera.
// A project from an earlier TALOS is not opened: the answer brings an id, and with it `convertProject` makes a converted copy and
// opens it. It takes no path either: where to leave it, the system dialog asks. `onConverting` tells whether there is one in
// progress (also after reloading) and `stopConverting` stops it.
// Para los agentes, `talosAgentes`: un canal para peticiones (con respuesta) y otro para eventos.
import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'

const c = ipcRenderer.sendSync('talos:conexion') as { url: string | null; clave: string | null; version: string | null; pruebas?: boolean } | null
const ajustes = ipcRenderer.sendSync('talos:ajustes') as unknown
const espacio = ipcRenderer.sendSync('talos:espacio') as unknown
let recientes: { visto: unknown } | null = null
const oyentesRecientes: ((x: unknown) => void)[] = []
ipcRenderer.on('talos:recientes', (_e, x: unknown) => {
  recientes = { visto: x }
  for (const f of oyentesRecientes) f(x)
})

contextBridge.exposeInMainWorld(
  'talos',
  Object.freeze({
    url: c?.url ?? null,
    clave: c?.clave ?? null,
    version: c?.version ?? null,
    pruebas: c?.pruebas === true,
    reintentar: () => ipcRenderer.send('talos:reintentar'),
    ajustes: ajustes ?? null,
    guardarAjustes: (a: unknown) => ipcRenderer.invoke('talos:ajustes:guardar', a),
    alCambiarSistema: (f: unknown) => {
      if (typeof f !== 'function') return
      ipcRenderer.on('talos:sistema', (_e, oscuro: unknown) => (f as (o: boolean) => void)(oscuro === true))
    },
    espacio: espacio ?? null,
    alAviso: (f: unknown) => {
      if (typeof f !== 'function') return
      ipcRenderer.on('talos:aviso', (_e, aviso: unknown) => (f as (a: unknown) => void)(aviso))
    },
    alRecientes: (f: unknown) => {
      if (typeof f !== 'function') return
      oyentesRecientes.push(f as (x: unknown) => void)
      if (recientes) (f as (x: unknown) => void)(recientes.visto)
    },
    abrirProyecto: () => ipcRenderer.invoke('talos:proyecto:abrir'),
    nuevoProyecto: () => ipcRenderer.invoke('talos:proyecto:nuevo'),
    cambiarEstado: () => ipcRenderer.invoke('talos:proyecto:estado'),
    abrirReciente: (id: unknown) => ipcRenderer.invoke('talos:proyecto:reciente', typeof id === 'string' ? id : ''),
    convertProject: (id: unknown) => ipcRenderer.invoke('talos:project:convert', typeof id === 'string' ? id : ''),
    stopConverting: () => ipcRenderer.invoke('talos:project:stop-converting'),
    onConverting: (f: unknown) => {
      if (typeof f !== 'function') return
      const g = f as (x: unknown) => void
      ipcRenderer.on('talos:converting', (_e, x: unknown) => g(x))
      void ipcRenderer.invoke('talos:project:converting').then(g)
    },
  }),
)

// Generar simulaciones (contrato generar-simulacion-v1): la página manda el tipo y los ids, nunca rutas. El estado de ahora
// llega al apuntarse (también tras recargar) y luego cada cambio.
// Lo de ahora se pide al cargar, y con ello el turno del proyecto de esta página: va en cada petición (la página no lo ve).
const simulaciones = ipcRenderer.invoke('talos:simulaciones:ahora') as Promise<{ turno?: number }>
contextBridge.exposeInMainWorld(
  'talosSimulaciones',
  Object.freeze({
    quePuede: () => ipcRenderer.invoke('talos:simulaciones:que-puede'),
    generar: async (p: unknown) => ipcRenderer.invoke('talos:simulaciones:generar', p, (await simulaciones).turno ?? null),
    cancelar: () => ipcRenderer.invoke('talos:simulaciones:cancelar'),
    alCambiar: (f: unknown) => {
      if (typeof f !== 'function') return
      const g = f as (x: unknown) => void
      ipcRenderer.on('talos:simulaciones:estado', (_e, x: unknown) => g(x))
      void ipcRenderer.invoke('talos:simulaciones:ahora').then(g)
    },
  }),
)

// Exportar para los simuladores (contracts/app §9.10), con el mismo trato. `ensenar` no lleva nada: la carpeta la sabe el
// proceso principal.
const exportado = ipcRenderer.invoke('talos:exportar:ahora') as Promise<{ turno?: number }>
contextBridge.exposeInMainWorld(
  'talosExportar',
  Object.freeze({
    quePuede: () => ipcRenderer.invoke('talos:exportar:que-puede'),
    hacer: async (p: unknown) => ipcRenderer.invoke('talos:exportar:hacer', p, (await exportado).turno ?? null),
    cancelar: () => ipcRenderer.invoke('talos:exportar:cancelar'),
    ensenar: () => ipcRenderer.invoke('talos:exportar:ensenar'),
    alCambiar: (f: unknown) => {
      if (typeof f !== 'function') return
      const g = f as (x: unknown) => void
      ipcRenderer.on('talos:exportar:estado', (_e, x: unknown) => g(x))
      void ipcRenderer.invoke('talos:exportar:ahora').then(g)
    },
  }),
)

// Machining (contracts/machining), treated the same way. Files are asked for by the name of the plan and theirs in the contract; `importar`
// takes nothing: the file is chosen with the dialog of the system.
const machining = ipcRenderer.invoke('talos:machining:ahora') as Promise<{ turno?: number }>
contextBridge.exposeInMainWorld(
  'talosMachining',
  Object.freeze({
    quePuede: () => ipcRenderer.invoke('talos:machining:que-puede'),
    hacer: async (p: unknown) => ipcRenderer.invoke('talos:machining:hacer', p, (await machining).turno ?? null),
    cancelar: () => ipcRenderer.invoke('talos:machining:cancelar'),
    alCambiar: (f: unknown) => {
      if (typeof f !== 'function') return
      const g = f as (x: unknown) => void
      ipcRenderer.on('talos:machining:estado', (_e, x: unknown) => g(x))
      void ipcRenderer.invoke('talos:machining:ahora').then(g)
    },
    leer: (x: unknown) => ipcRenderer.invoke('talos:machining:leer', x),
    lista: () => ipcRenderer.invoke('talos:machining:lista'),
    importar: async () => ipcRenderer.invoke('talos:machining:importar', (await machining).turno ?? null),
    ensenar: (x: unknown) => ipcRenderer.invoke('talos:machining:ensenar', x),
    pdf: (x: unknown) => ipcRenderer.invoke('talos:machining:pdf', x),
  }),
)

// Electronics (contracts/electronics), treated the same way. A design is asked for by its id, and its files by their name in the contract.
const electronics = ipcRenderer.invoke('talos:electronics:ahora') as Promise<{ turno?: number }>
contextBridge.exposeInMainWorld(
  'talosElectronics',
  Object.freeze({
    quePuede: () => ipcRenderer.invoke('talos:electronics:que-puede'),
    hacer: async (p: unknown) => ipcRenderer.invoke('talos:electronics:hacer', p, (await electronics).turno ?? null),
    cancelar: () => ipcRenderer.invoke('talos:electronics:cancelar'),
    alCambiar: (f: unknown) => {
      if (typeof f !== 'function') return
      const g = f as (x: unknown) => void
      ipcRenderer.on('talos:electronics:estado', (_e, x: unknown) => g(x))
      void ipcRenderer.invoke('talos:electronics:ahora').then(g)
    },
    leer: (x: unknown) => ipcRenderer.invoke('talos:electronics:leer', x),
    lista: () => ipcRenderer.invoke('talos:electronics:lista'),
  }),
)

// El lanzador valida cada petición (contrato ventana-agentes-v3 §4); aquí solo se pasa. Al oyente no le llega el
// objeto de Electron, solo el dato.
contextBridge.exposeInMainWorld(
  'talosAgentes',
  Object.freeze({
    pedir: (p: unknown) => ipcRenderer.invoke('talos:agentes', p),
    alEvento: (f: unknown) => {
      if (typeof f !== 'function') throw new TypeError('alEvento expects a function')
      const oyente = (_e: IpcRendererEvent, ev: unknown) => (f as (ev: unknown) => void)(ev)
      ipcRenderer.on('talos:agentes:evento', oyente)
      return () => {
        ipcRenderer.removeListener('talos:agentes:evento', oyente)
      }
    },
  }),
)
