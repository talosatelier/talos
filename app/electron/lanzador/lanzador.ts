// El lanzador de agentes (contrato `ventana-agentes-v3`, §1–§5 y §7, y `MOTOR.md`): el único que arranca agentes.
//
// La aplicación lanza siempre el **motor de TALOS** (`talos-motor/1`, MOTOR.md §3; D-230, corregida por Ale el 20-12-2026): un
// proceso aparte que habla con el modelo de la cuenta y encierra lo que ejecuta. Se le habla por una línea JSON por mensaje
// (`motor-flujo.ts`); sus permisos llegan por su salida y se contestan por su entrada, con la misma tarjeta; un vigía aparte
// (`vigia.ts`) lo para si la aplicación muere o se congela.
//
// El código de antes, que lanza el programa `claude` instalado por su flujo JSON (`claude -p --input-format stream-json
// --output-format stream-json`, sin el SDK: D-084) y contesta sus permisos con el relevo MCP (`relevo.ts`), **sigue aquí** y
// con sus pruebas: se usa cuando no se da la opción `motor`, cosa que la aplicación ya no hace. Se quita cuando el motor haya
// hecho un encargo real (MOTOR.md §1).
//
// Se escribe como si fuera otro proceso: entra un mensaje (§4) y sale una respuesta; los eventos (§5) salen por
// `alEvento`. No sabe nada de Electron (el pegamento está en `electron.ts`): se prueba con Node y un `claude` de pega.

import { execFile, spawn, type ChildProcess } from 'node:child_process'
import { randomBytes, randomUUID, timingSafeEqual } from 'node:crypto'
import { chmodSync, cpSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, realpathSync, rmSync, statSync, unlinkSync, writeFileSync } from 'node:fs'
import { createServer, type Server, type Socket } from 'node:net'
import { tmpdir } from 'node:os'
import { basename, dirname, isAbsolute, join, resolve, sep } from 'node:path'
import type { CodigoError, Esfuerzo, EstadoAgente, Evento, Foto, FotoDelHistorial, FotoGuardada, MemoriaEquipo, Perfil, Peticion, Respuesta, Topes } from '../../src/api/agentes.ts'
import { Aparte, SinRespuesta } from './aparte.ts'
import { Historial, NoGuardado, Perfiles, type FichaSesion } from './almacen.ts'
import { catalogoParaPagina, problemaDeSkill, type CatalogoInterno } from './catalogo.ts'
import { Cuentas, type Cifrador, type CuentaGuardada } from './cuentas.ts'
import { cuentasDelMotor, type CuentaParaMotor, type CuentasDelMotor } from './cuenta-motor.ts'
import { askCompatible, cifra, listarParaPagina, loadInOllama, MINIMO, modelosLocales, sinClave, waitForCompatible, type Red } from './proveedores.ts'
import { CortadorDeLineas, entradaFiel, limpiarTexto, MAX, traducir, type EventoSuelto, type Traduccion } from './flujo.ts'
import { cuandoEs } from './fotos.ts'
import { VERSION_MINIMA } from './medido.ts'
import { LINEA_PARAR, LINEA_SALIR, lineaEmpezar, lineaMensaje, lineaPermiso, tienePrecio, traducirMotor, type TraduccionMotor } from './motor-flujo.ts'
import { LOADING_LIMIT_MS } from '../motor/http.ts'
import { leerEntrada } from '../motor/protocolo.ts'
import { FICHERO_SESION } from '../motor/sesion.ts'
import { paraElEncierro } from '../programas.ts'
import { machineMemory } from './machine-memory.ts'
import { entornoDelAgente, entornoDelMotor, HERRAMIENTA_PERMISOS, instruccionesDelMotor, PARADA, prepararLanzamiento, SERVIDOR_PERMISOS, SERVIDOR_TALOS, textoDeRechazada, type Cuenta, type Orden } from './perfil.ts'
import { acabarGrupo, descendientes, escribirEntero, esperarMuerto, leerInicioProceso, limpiarHuerfanos, lineaDeOrdenes, matarYa, pararPorPasos, PLAZOS, Registro, type Plazos } from './procesos.ts'
import { Restos, type Lanzamiento, type Quedan } from './restos.ts'
import { LIMITES, validarPeticion } from './validar.ts'
import { idioma, lista as enLista, t as tr, type ClaveSimple } from '../../src/idioma/idioma.ts'

export interface Opciones {
  /** Carpeta de datos del lanzador (dentro de la de la aplicación). */
  datos: string
  /** Carpeta personal (para el catálogo: `~/.claude/`). */
  home: string
  /** Ruta del programa `claude` (la fija la aplicación; null si no hay). */
  claude: () => string | null
  /** Cómo se arranca el relevo de permisos (Node o el Electron de la app como Node). */
  relevo: Orden
  /** Cómo se arranca el proceso que toca el disco del proyecto (`aparte-proceso.ts`). */
  aparte: Orden
  /** Cómo se arranca `talos-mcp` (null si no está configurado). */
  talosMcp: () => Orden | null
  habilidadTalos: string | null
  /** Lo que el agente necesita para usar la orden `talos` en su terminal: variables (PATH entre ellas) y si está. */
  talos?: () => { env: Record<string, string>; orden: boolean }
  /** ¿Está `socat`? Sin él, el agente arranca pero ninguna orden de su terminal funciona (`medido.ts`, 9). */
  socat?: () => boolean
  /** Cómo se pone a punto TALOS en este equipo, si la orden no es `talos setup` (un AppImage o el .deb). */
  preparar?: string
  /** El proyecto abierto y su carpeta de estado, como los abrió la aplicación (no se toca el disco aquí). */
  proyecto: () => { carpeta: string | null; estado: string | null }
  /** El entorno de la aplicación, del que sale la lista cerrada del de cada agente. */
  entorno: Readonly<Record<string, string | undefined>>
  cifrador: Cifrador | null
  /** La red con la que se comprueban las cuentas (las pruebas dan un servidor de pega; M2). */
  red?: Red
  plazos?: Plazos
  /** Cada cuánto se juntan los trozos de texto en un evento (para no escribir un evento por palabra). */
  juntarParcialesMs?: number
  /** Tope del historial de cada sesión (por defecto `MAX_SESION_BYTES`; las pruebas lo bajan). */
  topeHistorialBytes?: number
  /** Cada cuánto se da señales a los relevos (las pruebas lo bajan). */
  latidoMs?: number
  /** Lo que se espera a un disco que no contesta (las pruebas lo bajan). */
  plazoDiscoMs?: number
  /** La carpeta temporal del sistema (las pruebas dan la suya). */
  temporal?: string
  /**
   * Cómo se arranca el motor de TALOS (`talos-motor/1`); null si no está. Con esta opción todo agente es del motor (lo que hace la
   * aplicación: D-230); sin ella, de Claude Code (el código de antes, que hoy solo usan sus pruebas).
   */
  motor?: () => Orden | null
  /** El vigía de cada motor (`vigia.ts`): lo para si la aplicación muere o se congela. Sin él, el motor no se lanza. */
  vigia?: Orden
  /** `bwrap`, con el que el motor encierra cada orden de terminal: sin él no se lanza (MOTOR.md §4, como D-130). */
  bwrap?: () => string | null
  /**
   * El Python de TALOS y la orden `talos` (`programas.ts`): sus carpetas van, en solo lectura, en la terminal encerrada del motor
   * (D-276). Sin esta opción, ninguna (lo de antes; las pruebas que no lo miran).
   */
  programasEncierro?: () => { python: string | null; talos: string | null }
  /** Las cuentas con las que se lanza el motor. De serie, el doble de `cuenta-motor.ts` sobre esta carpeta y este cifrador (hasta M2). */
  cuentasMotor?: CuentasDelMotor
  /** Lo que se espera a que el motor diga `inicio` (las pruebas lo bajan). */
  plazoInicioMotorMs?: number
  /** How often a `compatible` server that is loading the model is asked again (the tests lower it). */
  loadingPollMs?: number
  /** How long in a row that server can answer badly before it is no longer waited for (the tests lower it). */
  loadingFailMs?: number
  /** The folder of the graphics drivers, for `equipo.memoria` (the tests give their own). */
  drm?: string
}

const POR_DEFECTO = { modelo: 'opus', esfuerzo: 'medium' as Esfuerzo, vueltas: 40, gasto_usd: 5 }
/** Agentes a la vez por proyecto, como mucho (D-160). `ajustes.json` lo puede bajar, no subir. */
const A_LA_VEZ = 2
/** Las fotos de un mensaje, ya en el proyecto, y las carpetas que se han hecho para ellas. */
interface Puestas { fotos: FotoGuardada[]; creadas: string[] }
const SIN_FOTOS: Puestas = { fotos: [], creadas: [] }
/** El principio de las carpetas vacías donde se corre `claude` para comprobar algo. */
const VACIA = 'vacia-'
const FINALES: EstadoAgente[] = ['terminado', 'parado', 'muerto']
/** Permisos sin contestar de un agente a la vez: Claude Code pide de uno en uno o pocos; más, se niegan (menor M2). */
const MAX_PENDIENTES = 16
/** Lo que se espera, tras salir `claude`, a leer lo último que escribió. */
const PLAZO_SALIDA_MS = 2000
const PLAZO_DISCO_MS = 5000
/** Con una carpeta temporal más larga, la caja de `claude` no arranca (sus sockets no admiten rutas largas). */
const MAX_TEMPORAL = 48

interface Pendiente {
  peticion: string
  /** Claude Code: la conexión de su relevo, por la que se contesta. Motor: null (se contesta por su entrada con `motorId`). */
  socket: Socket | null
  /** Motor: el identificador que dio el motor a la petición (la página solo ve el del lanzador). */
  motorId: string | null
  herramienta: string
  entrada: Record<string, unknown>
  pregunta: boolean
  /** La entrada tal como se enseña; recortada, solo se puede denegar (nadie ha visto lo que falta). */
  texto: string
  recortada: boolean
}

/** Lo comprobado y preparado antes de arrancar un proceso. Con el motor, `claude` va vacío, `cuenta` es null y lo suyo va en `motor`. */
interface Listo { claude: string; cuenta: Cuenta | null; motor: ListoMotor | null; catalogo: CatalogoInterno; sitio: Lanzamiento; estado: string | null; puesto: string | null; pid: number | null }
interface ListoMotor { orden: Orden; vigia: Orden; bwrap: string; cuenta: CuentaParaMotor; contexto: ContextoDelModelo }
/**
 * La ventana del modelo que se le da al motor: la de la lista, la que dice el programa del equipo, the one a `compatible` server says
 * (`servidor`), o la supuesta (D-260). `imagenes`: whether the server says it sees images; null, it does not say. `load`: the
 * window is only known once the model is loaded: Ollama has it on this computer, or the `compatible` server is still loading it.
 */
interface ContextoDelModelo { tokens: number; de: 'lista' | 'equipo' | 'servidor' | 'supuesto'; imagenes: boolean | null; load: 'ollama' | 'compatible' | null }
/** Lo que se espera a que el motor acabe la respuesta al pararlo; si no, se le para el proceso (la escalera de siempre). */
const PLAZO_PARAR_MOTOR_MS = 5000
/** Lo que se espera a que el vigía de un motor se conecte; sin él nadie para al motor si la aplicación muere. */
const PLAZO_VIGIA_MS = 5000
/** Lo que se espera a que el motor diga `inicio`: él espera hasta 30 s a `talos-mcp`, más lo que tarde en probar `bwrap` (D-260). */
const PLAZO_INICIO_MOTOR_MS = 45_000
/** El contexto que se supone cuando ni la lista ni el programa del equipo lo dicen (D-260): el motor para al 85 %. */
const CONTEXTO_SUPUESTO = 32_768
const textoSinPrecio = (): string => tr('lz.sinPrecio')
/** Lo que se dice al acabar un motor que ya no puede seguir, por el motivo que da (H4). */
const TEXTOS_TERMINADO: Record<string, ClaveSimple> = {
  clave: 'lz.terminado.clave',
  contexto: 'lz.terminado.contexto',
  small_window: 'lz.terminado.smallWindow',
}
const textoTerminado = (): string => tr('lz.terminado')
const textoSinEncierro = (): string => tr('lz.sinEncierro')
const textoContextoSupuesto = (): string => tr('lz.contextoSupuesto')

interface Agente {
  id: string
  sesion: string
  cuenta: string
  perfil: Perfil
  modelo: string
  esfuerzo: Esfuerzo
  topes: Required<Topes>
  proyecto: string
  estadoCarpeta: string | null
  carpeta: string
  ficha: string
  proceso: ChildProcess | null
  inicio: string | null
  /** El proceso sigue vivo para el lanzador (no se ha cerrado su cuenta). */
  vivo: boolean
  /** Ha llegado su `exit`: se acaba de leer lo que escribió y de cerrar su grupo; ya no se le puede escribir. */
  saliendo: boolean
  estado: EstadoAgente
  pendientes: Map<string, Pendiente>
  recordadas: Set<string>
  motivoParada: 'parar' | 'cerrar' | 'apagar' | 'cambio' | 'tope' | 'fallo' | 'disco' | 'acabado' | null
  /** Motor: por qué ya no puede seguir (`estado: terminado`), dicho en llano al acabar (H4). */
  terminadoPor: string | null
  /** Motor: quita la clave de su cuenta, entera o a trozos, de lo que dice antes de que llegue a la página o al historial (H12). */
  sinClave: (texto: string) => string
  /** Las conexiones con las que su relevo vigila que el lanzador vive (B2). */
  vigias: Set<Socket>
  inicioDado: boolean
  parcial: string
  relojParcial: NodeJS.Timeout | null
  stderr: string
  /** El último `total_cost_usd` de este proceso (null: aún ninguna respuesta). */
  totalProceso: number | null
  /** Lo apuntado para poder quitar lo que deje el proceso de ahora (`restos.ts`). */
  sitio: Lanzamiento | null
  /** Promesa que se cumple cuando sale el proceso de ahora y se ha limpiado lo que dejó. */
  salida: Promise<void> | null
  /** Motor: what waits to be written to it while the model is loaded and until it says `inicio`: it has not been sent. null, it is written at once. */
  queued: string[] | null
  /** Motor: how many messages have been written for it before it says `inicio`. If it ends before that, it has done none of them. */
  beforeStart: number
  /** `inicio` was read when the engine had already been killed. */
  lateStart: boolean
  /** Cuenta propia de gasto de la sesión (USD estimados): la que mira el tope (§2.5). De menos, solo lo de `sinSaberse`. */
  coste: number
  /** El `total_cost_usd` que `claude` tiene guardado para la sesión: desde ahí sigue al retomar. */
  costeClaude: number
  /** Lo que sumó la respuesta más cara de la sesión (va en la ficha): estima la llamada en curso de una sin cifra. */
  mayorRespuesta: number
  /** El `costeClaude` con el que arrancó el proceso de ahora (H2): si muere sin guardar, se vuelve a él. null sin proceso. */
  baseProceso: number | null
  /**
   * La cuenta está abierta: el proceso puede estar gastando, o a punto, algo que aún no ha dicho. Se abre (y se guarda)
   * antes de mandarle nada y en cuanto dice que despierta; se cierra solo cuando dice que está en reposo, ha leído todo lo
   * mandado y no le quedan órdenes en segundo plano.
   */
  abierta: boolean
  /** Hay una respuesta en marcha cuyo `result` no ha llegado. */
  respondiendo: boolean
  /** Los mensajes mandados que no ha leído, por su uuid. */
  porLeer: Set<string>
  /** Órdenes en segundo plano vivas: al acabar una, `claude` sigue él solo. */
  tareas: number
  /** Ha salido un subagente en el flujo: su gasto no se sabe, así que la cuenta se cierra con `sinSaberse`. */
  subagente: boolean
  /** El proceso de ahora ha escrito algo; y su último `result` es el de una respuesta interrumpida (detrás ya no hay otra). */
  haDicho: boolean
  interrumpida: boolean
  /** La conversación existe para `claude` (si no, no se puede retomar: se empieza). */
  empezada: boolean
  /** Vueltas (llamadas al modelo del hilo principal) de la sesión, por agente y no por mensaje (§2.5). */
  vueltas: number
  /** Las llamadas ya contadas de este proceso (cada una sale en varias líneas). */
  llamadasProceso: Set<string>
  /** Ya se ha dicho que su historial no se puede guardar (se vuelve a decir si vuelve a fallar tras guardar bien). */
  avisoDisco: boolean
  /** Es del motor de TALOS (no de Claude Code). */
  motor: boolean
  /** Motor: el modelo de su cuenta no tiene precio en la lista; no hay tope de gasto, solo de vueltas (MOTOR.md §4). */
  sinPrecio: boolean
  /** Motor: llamadas al modelo de la respuesta en curso ya contadas (por sus `contexto`). */
  vueltasRespuesta: number
  /** Motor: el plazo para que acabe la respuesta tras `parar`. */
  relojParar: NodeJS.Timeout | null
  /** Motor: el plazo para que diga `inicio`; sin él, se para (D-260). */
  relojInicio: NodeJS.Timeout | null
}

class ErrorLanzador extends Error {
  readonly codigo: CodigoError
  constructor(codigo: CodigoError, texto: string) {
    super(texto)
    this.codigo = codigo
  }
}
const fallo = (codigo: CodigoError, texto: string): never => {
  throw new ErrorLanzador(codigo, texto)
}
const textoCambio = (): string => tr('lz.cambio')
const textoEnTope = (): string => tr('lz.enTope')
const textoSilencio = (): string => tr('lz.silencio')
/**
 * Lo que va delante de cada foto, para que el agente no confunda de cuál se habla. Con su número en el mensaje y el comentario
 * entre comillas: en reposo Claude Code (2.1.353) respeta el orden texto-foto-texto, pero si está trabajando junta todos los
 * textos y pone las fotos detrás, en su orden (medido contra una API falsa).
 */
const textoDeFoto = (n: number, de: number, f: FotoGuardada): string =>
  `Photo ${n} of ${de} (image number ${n} in this message), saved in ${f.ruta}. ${f.comentario.trim() === '' ? 'The person wrote nothing about it.' : `The person says about it: “${f.comentario.trim()}”`}`
const textoDeQuedan = (dudas: string[]): string =>
  tr('resto.quedan', { lista: dudas.slice(0, 20).join(', '), mas: dudas.length > 20 ? tr('resto.quedan.mas', { n: dudas.length - 20 }) : '' })
const usd = (x: number): string => String(Math.round(x * 1e4) / 1e4)

/**
 * Lo que se suma por lo que acabó sin decir lo que gastó (H2): `claude` no empieza una llamada con su presupuesto gastado
 * (`medido.ts`, 1) y su presupuesto es lo que queda de tope, así que la sesión no pasa del tope más la llamada en curso. Esa se
 * estima como la respuesta más cara, y puede haber costado más (medido: 16,84 USD cobrados con la cuenta en 1,30): no es una
 * cota, y lo que se enseña no lo promete (K7). Queda en el tope o por encima: no se sigue con ella.
 */
function sinSaberse(coste: number, tope: number, mayor: number): number {
  return Math.max(0, tope - coste) + mayor
}
const textoSinSaberse = (como: string, sube: number, total: number, mayor: number): string => tr('lz.sinSaberse', {
  como, mas: mayor > 0 ? tr('lz.sinSaberse.mas', { usd: usd(mayor) }) : '', sube: usd(sube), total: usd(total),
  nota: tr(mayor > 0 ? 'lz.sinSaberse.pudo' : 'lz.sinSaberse.aparte'),
})

/**
 * Una sesión con un proceso en marcha cuando la aplicación se cerró sin verlo acabar (H2). Con la cuenta abierta, se cierra por
 * arriba; y `claude`, muerto sin salir por su pie, no guardó su gasto: al retomar sigue desde lo que tenía al arrancar
 * ese proceso (`medido.ts`, 2). Si llegó a guardarlo, la primera respuesta contará de más, nunca de menos.
 */
function cerrarAbierto(f: FichaSesion): { ficha: FichaSesion; sube: number } {
  const ab = f.abierto
  if (!ab) return { ficha: f, sube: 0 }
  // Sin precio (motor) no se cuenta nada en USD: no hay tope de gasto que guardar.
  const sube = ab.respuestas > 0 && f.sin_precio !== true ? sinSaberse(f.coste, f.topes.gasto_usd, f.mayor_respuesta ?? 0) : 0
  return { ficha: { ...f, coste: f.coste + sube, coste_claude: ab.coste_claude, abierto: null }, sube }
}

/** Lo que un agente tiene de su proceso, antes de arrancar ninguno. */
const SIN_PROCESO = () => ({
  carpeta: '', ficha: '', proceso: null, inicio: null, vivo: false, saliendo: false, pendientes: new Map<string, Pendiente>(), recordadas: new Set<string>(),
  motivoParada: null, vigias: new Set<Socket>(), inicioDado: false, parcial: '', relojParcial: null, stderr: '', totalProceso: null, sitio: null, salida: null, queued: null, beforeStart: 0, lateStart: false, baseProceso: null,
  abierta: false, respondiendo: false, porLeer: new Set<string>(), tareas: 0, subagente: false, haDicho: false, interrumpida: false,
  llamadasProceso: new Set<string>(), avisoDisco: false, vueltasRespuesta: 0, relojParar: null, relojInicio: null, terminadoPor: null, sinClave: (t: string) => t,
})

/** Por qué no vale la copia de una skill que se le va a dar a un agente, o null (cualquier `SKILL.md`, lo escriba como lo escriba). */
function problemaDeCopia(copia: string): string | null {
  const nombres = readdirSync(copia).filter((n) => n.toLowerCase() === 'skill.md')
  if (!nombres.includes('SKILL.md')) return tr('resto.skill.sinFichero')
  return nombres.map((n) => problemaDeSkill(readFileSync(join(copia, n), 'utf8'))).find((p) => p !== null) ?? null
}

/**
 * A dónde lleva `ruta` de verdad: sigue los enlaces, también uno roto (escribir en él crea su destino), y lo que aún no existe
 * cuelga de lo último que sí. null: no se sabe.
 */
function rutaDeVerdad(ruta: string, base: string): string | null {
  let r = resolve(base, ruta)
  for (let saltos = 0; saltos < 40; saltos++) {
    let hay = r
    const resto: string[] = []
    for (;;) {
      try {
        lstatSync(hay)
        break
      } catch {
        const padre = dirname(hay)
        if (padre === hay) return null
        resto.unshift(basename(hay))
        hay = padre
      }
    }
    try {
      return join(realpathSync(hay), ...resto)
    } catch {
      try {
        r = resolve(realpathSync(dirname(hay)), readlinkSync(hay), ...resto)
      } catch {
        return null
      }
    }
  }
  return null
}

/** ¿Cae `ruta` dentro de alguna de las raíces (ya resueltas)? */
export function dentroDe(ruta: string, raices: string[], base: string): boolean {
  const real = rutaDeVerdad(ruta, base)
  return real !== null && raices.some((raiz) => real === raiz || real.startsWith(raiz.endsWith(sep) ? raiz : raiz + sep))
}

/** Las herramientas que escriben: las de Claude Code y las del motor de TALOS (MOTOR.md §4). */
const ESCRIBEN = new Set(['Write', 'Edit', 'NotebookEdit', 'escribir', 'editar'])
/** Las de la terminal: su orden va en `command` (Claude Code) o en `orden` (motor). */
const TERMINAL = new Set(['Bash', 'terminal'])
/** Los campos de una entrada que nombran una ruta: los de Claude Code y los que puede usar el motor. */
const CAMPOS_DE_RUTA = ['file_path', 'path', 'notebook_path', 'ruta', 'carpeta']

export class Lanzador {
  private readonly o: Opciones
  private readonly plazos: Plazos
  readonly registro: Registro
  readonly historial: Historial
  readonly perfiles: Perfiles
  readonly cuentas: Cuentas
  private readonly cuentasMotor: CuentasDelMotor
  private readonly agentes = new Map<string, Agente>()
  /** Las cuentas de los agentes que están arrancando, una vez por cada uno. */
  private readonly arrancandoCon: string[] = []
  private readonly oyentes = new Set<(e: Evento) => void>()
  private servidor: Server | null = null
  private readonly conexiones = new Set<Socket>()
  private relojLatido: NodeJS.Timeout | null = null
  private rutaSocket = ''
  private carpetaSocket: string | null = null
  private cerrando = false
  /** Otra ventana de TALOS lleva los agentes de esta carpeta de datos: esta no lanza ni limpia nada. */
  private otraInstancia = false
  private readonly aparte: Aparte
  readonly restos: Restos
  /** El proyecto abierto ya mirado en el disco: lo que se vio vale mientras sea el mismo (K8). */
  private mirado: { carpeta: string; estado: string | null; real: { carpeta: string; estado: string | null } } | null = null
  /** El `claude` con el que ya se ha visto que la caja arranca. */
  private cajaVista: string | null = null
  /** What `equipo.memoria` read, once for the whole session. */
  private memory: Promise<MemoriaEquipo> | null = null
  private claudeVisto: { ruta: string; ok: boolean; texto: string } | null = null
  private readonly sesionVista = new Map<string, { t: number; dentro: boolean }>()

  constructor(o: Opciones) {
    // La carpeta personal, una sola: la que se mira es la que ve el agente.
    this.o = { ...o, entorno: { ...o.entorno, HOME: o.home } }
    this.plazos = o.plazos ?? PLAZOS
    mkdirSync(o.datos, { recursive: true, mode: 0o700 })
    this.registro = new Registro(join(o.datos, 'registro.json'))
    this.historial = new Historial(join(o.datos, 'sesiones'), { topeBytes: o.topeHistorialBytes })
    this.perfiles = new Perfiles(join(o.datos, 'perfiles.json'))
    this.cuentas = new Cuentas(o.datos, o.cifrador, o.red)
    this.cuentasMotor = o.cuentasMotor ?? cuentasDelMotor(this.cuentas)
    this.aparte = new Aparte(o.aparte, o.plazoDiscoMs ?? PLAZO_DISCO_MS)
    // La carpeta temporal de cada agente, en la de la aplicación: lo que quede en ella no ensucia la del sistema.
    const base = [join(o.datos, 't'), o.temporal ?? tmpdir()].find((c) => Buffer.byteLength(c) <= MAX_TEMPORAL) ?? '/tmp'
    this.restos = new Restos(join(o.datos, 'restos.json'), this.aparte, o.home, { base, fija: o.temporal ?? '/tmp' })
  }

  // ---------------------------------------------------------------- arranque y cierre

  private get rutaCerrojo(): string {
    return join(this.o.datos, 'lanzador.cerrojo')
  }

  /**
   * Al arrancar la aplicación: si otra instancia viva lleva esta carpeta de datos, esta no hace nada (y no le mata
   * sus agentes). Si no, toma el cerrojo, para los huérfanos del registro (pid **y** hora de arranque) y los apunta
   * como muertos, y abre el socket del relevo de permisos.
   */
  async arrancar(): Promise<{ huerfanos: number; registroRoto: boolean; otraInstancia: boolean }> {
    if (this.cerrojoDeOtra()) {
      this.otraInstancia = true
      return { huerfanos: 0, registroRoto: false, otraInstancia: true }
    }
    return this.tomarCerrojo()
  }

  /** ¿Lleva esta carpeta de datos otra instancia viva (cerrojo con su pid y su hora de arranque)? */
  private cerrojoDeOtra(): boolean {
    try {
      const c = JSON.parse(readFileSync(this.rutaCerrojo, 'utf8')) as { pid?: number; inicio?: string }
      return typeof c.pid === 'number' && c.pid !== process.pid && typeof c.inicio === 'string' && leerInicioProceso(c.pid) === c.inicio
    } catch {
      // sin cerrojo o ilegible: de nadie
      return false
    }
  }

  /**
   * Una ventana que arrancó con otra viva: si esa ya no está (cerrada, o muerta sin quitar su cerrojo), esta toma los
   * agentes al pedirle algo, sin reiniciarse (menor M1). Dos peticiones a la vez la toman una sola vez.
   */
  private tomando: Promise<unknown> | null = null
  private async siguenSiendoDeOtra(): Promise<boolean> {
    if (!this.otraInstancia) return false
    if (!this.tomando) {
      if (this.cerrojoDeOtra()) return true
      this.tomando = this.tomarCerrojo().then(() => { this.otraInstancia = false }).finally(() => { this.tomando = null })
    }
    await this.tomando
    return this.otraInstancia
  }

  private async tomarCerrojo(): Promise<{ huerfanos: number; registroRoto: boolean; otraInstancia: boolean }> {
    // El cerrojo es un aviso (se comprueba por pid y hora): sin esperar al disco.
    writeFileSync(this.rutaCerrojo, JSON.stringify({ pid: process.pid, inicio: leerInicioProceso(process.pid) }), { mode: 0o600 })
    const h = await limpiarHuerfanos(this.registro, this.plazos)
    for (const e of h.muertos) {
      const f = this.historial.ficha(e.sesion)
      if (f && !FINALES.includes(f.estado)) {
        try {
          const { ficha, sube } = cerrarAbierto(f)
          this.historial.guardarFicha({ ...ficha, estado: 'muerto', ultima: Date.now() })
          if (sube > 0) this.apuntarSinSaberse(ficha, sube)
          const porSilencio = existsSync(join(this.o.datos, 'agentes', e.agente, PARADA))
          this.historial.anadir({ tipo: 'agente.estado', agente: e.agente, sesion: e.sesion, t: Date.now(), estado: 'muerto', motivo: `${porSilencio ? textoSilencio() : tr('lz.cerroSinParar')} ${ficha.sin_precio !== true && ficha.coste >= ficha.topes.gasto_usd ? textoEnTope() : tr('lz.sePuedeRetomar')}` })
        } catch (err) {
          // Disco lleno: el huérfano ya está parado; su sesión se verá con el último estado que se pudo guardar.
          console.error('launcher: the state of an orphan is not saved', err)
        }
      }
    }
    // Las carpetas de lanzamiento de agentes que ya no están (con el registro ilegible no se sabe cuáles).
    if (!h.roto) {
      try { rmSync(join(this.o.datos, 'agentes'), { recursive: true, force: true }) } catch (e) { console.error('launcher: folders of agents that are gone are not deleted', e) }
      // Lo que dejaron en el disco, detrás y sin esperarlo: nadie arranca hasta que acabe (va en la misma cola).
      void this.restos.alReabrir().then((q) => this.decirQuedan(q)).catch((e) => console.error('launcher: what earlier agents left is not cleaned up', e))
    }
    for (const n of readdirSync(this.o.datos)) if (n.startsWith(VACIA)) rmSync(join(this.o.datos, n), { recursive: true, force: true })
    await this.abrirSocket()
    return { huerfanos: h.matados.length, registroRoto: h.roto, otraInstancia: false }
  }

  /** Lo que no se quitó al limpiar, al historial de su sesión. */
  private decirQuedan(quedan: Quedan[]): void {
    for (const q of quedan) {
      console.error(`launcher: left as it is: ${q.dudas.join(', ')}`)
      if (q.sesion === null || q.agente === null || !this.historial.ficha(q.sesion)) continue
      try {
        this.historial.anadir({ tipo: 'agente.error', codigo: 'aviso', agente: q.agente, sesion: q.sesion, t: Date.now(), texto: textoDeQuedan(q.dudas) })
      } catch (e) {
        console.error('launcher: the notice about what is left is not saved', e)
      }
    }
  }

  /** Lo que no se supo de una sesión sin agente (la aplicación se cerró a mitad de una respuesta): a su historial. */
  private apuntarSinSaberse(f: FichaSesion, sube: number): void {
    this.cuentas.apuntarGasto(f.cuenta, sube)
    try {
      this.historial.anadir({ tipo: 'agente.error', codigo: 'gasto', agente: f.agente, sesion: f.sesion, t: Date.now(), texto: textoSinSaberse(tr('lz.aMitad'), sube, f.coste, f.mayor_respuesta ?? 0) })
    } catch (e) {
      console.error('launcher: the notice about spending that is not known is not saved', e)
    }
  }

  private async abrirSocket(): Promise<void> {
    let ruta = join(this.o.datos, 'relevo.sock')
    // Un socket Unix no admite rutas largas (108 bytes en Linux): si no cabe, carpeta propia (0700) en una corta.
    if (Buffer.byteLength(ruta) > 100) {
      const base = [this.o.entorno.XDG_RUNTIME_DIR, tmpdir(), '/tmp'].find((d) => d && isAbsolute(d) && Buffer.byteLength(d) < 60 && existsSync(d)) ?? '/tmp'
      this.carpetaSocket = mkdtempSync(join(base, 'talos-'))
      ruta = join(this.carpetaSocket, 'relevo.sock')
    }
    try {
      unlinkSync(ruta)
    } catch {
      // no había
    }
    this.rutaSocket = ruta
    this.servidor = createServer((s) => this.alConectarRelevo(s))
    await new Promise<void>((ok, mal) => {
      this.servidor!.once('error', mal)
      this.servidor!.listen(ruta, () => ok())
    })
    // Solo del usuario (antes de que ningún agente tenga su ficha).
    chmodSync(ruta, 0o600)
    // El latido: mientras este proceso responde, los relevos lo saben. Si se congela, paran a su agente (`relevo.ts`).
    this.relojLatido = setInterval(() => {
      for (const a of this.agentes.values()) for (const s of a.vigias) s.write('\n')
    }, this.latidoMs)
    this.relojLatido.unref()
  }

  private get latidoMs(): number {
    return this.o.latidoMs ?? 1000
  }

  /** ¿Lanza el motor de TALOS? Lo que hace la aplicación; sin la opción `motor`, Claude Code (sus pruebas de antes). */
  private get conMotor(): boolean {
    return this.o.motor !== undefined
  }

  /** Cierre de la aplicación: a todos, interrumpir → 3 s → SIGTERM → 2 s → SIGKILL. Se cumple cuando no queda ninguno. */
  async cerrarTodo(): Promise<void> {
    this.cerrando = true
    await Promise.all([...this.agentes.values()].map((a) => (a.vivo ? this.pararProceso(a, 'apagar') : Promise.resolve())))
    await this.restos.tranquilo()
    if (this.relojLatido) clearInterval(this.relojLatido)
    for (const s of this.conexiones) s.destroy()
    await new Promise<void>((ok) => (this.servidor ? this.servidor.close(() => ok()) : ok()))
    if (this.carpetaSocket) rmSync(this.carpetaSocket, { recursive: true, force: true })
    else try { unlinkSync(this.rutaSocket) } catch { /* ya no está */ }
    if (!this.otraInstancia) rmSync(this.rutaCerrojo, { force: true })
  }

  /**
   * Se va a abrir otro proyecto (u otra carpeta de estado): se cierran los que queden, en reposo (con uno trabajando no se
   * cambia). Si no, ocuparían plaza, o despertarían, sin verse. La sesión se retoma al volver.
   */
  async soltarProyecto(): Promise<void> {
    await Promise.all([...this.agentes.values()].map((a) => {
      if (a.vivo) return this.pararProceso(a, 'cambio')
      if (!FINALES.includes(a.estado)) this.terminar(a, 'parado', textoCambio())
      return Promise.resolve()
    }))
  }

  /** Último recurso si la aplicación sale sin pasar por el cierre: SIGKILL ya a cada agente vivo y su grupo. */
  matarTodoYa(): void {
    for (const a of this.agentes.values()) if (a.vivo && a.proceso?.pid && a.inicio) matarYa({ pid: a.proceso.pid, inicio: a.inicio })
    this.aparte.matar()
  }

  /** Los agentes que están a medias de algo, por su nombre (para avisar antes de cerrar o de cambiar de proyecto). */
  ocupados(): string[] {
    return [...this.agentes.values()].filter((a) => a.vivo && (a.estado === 'arrancando' || a.estado === 'trabajando' || a.estado === 'espera_permiso' || a.tareas > 0)).map((a) => a.perfil.nombre)
  }

  trabajando(): number {
    return this.ocupados().length
  }

  /** Los pid vivos (para las pruebas: comprobar que ninguno queda). */
  pids(): number[] {
    return [...this.agentes.values()].flatMap((a) => (a.vivo && a.proceso?.pid ? [a.proceso.pid] : []))
  }

  alEvento(f: (e: Evento) => void): () => void {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  // ---------------------------------------------------------------- la puerta: un mensaje, una respuesta

  async pedir(m: unknown): Promise<Respuesta> {
    const id = m !== null && typeof m === 'object' && typeof (m as { id?: unknown }).id === 'string' ? ((m as { id: string }).id.slice(0, 64)) : null
    const v = validarPeticion(m)
    if (!v.ok) return { id, ok: false, error: { codigo: v.codigo, texto: v.texto } }
    try {
      return { id, ok: true, dato: await this.atender(v.peticion) }
    } catch (e) {
      if (e instanceof ErrorLanzador) return { id, ok: false, error: { codigo: e.codigo, texto: e.message } }
      console.error('launcher: internal error', e)
      return { id, ok: false, error: { codigo: 'interno', texto: tr('lz.interno') } }
    }
  }

  private async atender(p: Peticion): Promise<unknown> {
    if (p.tipo !== 'catalogo.listar' && p.tipo !== 'cuentas.listar' && p.tipo !== 'perfiles.listar' && p.tipo !== 'proveedores.listar' && p.tipo !== 'equipo.memoria' && (await this.siguenSiendoDeOtra())) {
      fallo('ocupado', tr('lz.otraVentana'))
    }
    switch (p.tipo) {
      case 'agente.lanzar': return this.usandoCuenta(p.cuenta, () => this.lanzar(p))
      case 'agente.mensaje': return this.usandoCuenta(this.agentes.get(p.agente)?.cuenta, () => this.mensaje(p.agente, p.texto, p.fotos ?? []))
      case 'agente.parar': return this.parar(p.agente)
      case 'agente.cerrar': return this.cerrar(p.agente)
      case 'agente.retomar': return this.retomar(p.sesion, p.cuenta)
      case 'agentes.listar': return this.listar()
      case 'sesion.historial': {
        // Solo las sesiones del proyecto abierto.
        const f = this.historial.ficha(p.sesion)
        const abierto = await this.proyectoAbierto()
        let h: ReturnType<Historial['leer']> = null
        try {
          h = f && f.proyecto === abierto?.carpeta ? this.historial.leer(p.sesion, p.desde) : null
        } catch (e) {
          console.error('launcher: a history cannot be read', e)
          fallo('interno', tr('lz.historialNoLeido'))
        }
        if (!h) fallo('no_existe', tr('lz.sinSesionId'))
        return h
      }
      case 'foto.leer': return this.leerFoto(p.sesion, p.n, p.foto)
      case 'permiso.responder': return this.responderPermiso(p.peticion, p.decision === 'si', p.motivo, p.recordar_en_sesion === true)
      case 'pregunta.responder': return this.responderPregunta(p.peticion, p.respuesta)
      // Con el motor, nunca la sesión de Claude Code (MOTOR.md §1).
      case 'cuentas.listar': {
        if (!this.conMotor) return this.cuentas.listar()
        // Con el fichero roto o ilegible no se sabe cuáles hay: se dice, no «ninguna».
        const problema = this.cuentas.problema()
        if (problema) fallo('interno', problema)
        return this.cuentasMotor.listar()
      }
      case 'cuenta.estado': return this.conMotor ? this.estadoCuentaMotor(p.cuenta) : this.estadoCuenta(p.cuenta)
      case 'cuenta.uso': {
        if (this.conMotor ? !this.cuentasMotor.listar().some((c) => c.id === p.cuenta) : !this.cuentas.obtener(p.cuenta)) fallo('no_existe', tr('lz.cuentaNoExiste'))
        return { ...this.cuentas.uso(p.cuenta), nota: tr(this.conMotor ? 'lz.notaMotor' : 'lz.notaEstimacion') }
      }
      case 'cuenta.guardar': {
        if ('clave_api' in p) {
          const r = this.cuentas.guardarClave(p.nombre, p.clave_api)
          if ('error' in r) fallo('interno', r.error)
          return r
        }
        const r = await this.cuentas.guardarCuenta(p)
        if ('error' in r) fallo(r.codigo === 'no_vale' ? 'clave_no_vale' : r.codigo, r.error)
        return r
      }
      case 'proveedores.listar': return listarParaPagina()
      case 'equipo.memoria': return (this.memory ??= machineMemory({ PATH: this.o.entorno.PATH, ...(this.o.drm === undefined ? {} : { drm: this.o.drm }) }))
      case 'cuenta.comprobar': {
        const r = await this.cuentas.comprobar(p.proveedor, p.clave, p.opciones)
        if ('error' in r) fallo('mensaje_no_valido', r.error)
        return r
      }
      case 'modelos.locales': {
        const r = await modelosLocales(p.proveedor, p.clave, p.opciones, this.cuentas.red)
        if ('error' in r) fallo('mensaje_no_valido', r.error)
        return r
      }
      case 'cuenta.borrar': {
        const problema = this.cuentas.problema()
        if (problema) fallo('interno', problema)
        if (!this.cuentas.sePuedeBorrar(p.cuenta)) fallo('no_existe', tr('lz.cuentaNoBorrable'))
        if (this.arrancandoCon.includes(p.cuenta) || [...this.agentes.values()].some((a) => a.cuenta === p.cuenta && a.vivo)) fallo('ocupado', tr('lz.cuentaConAgentes'))
        const r = this.cuentas.borrar(p.cuenta)
        if (typeof r === 'object') fallo('interno', r.error)
        if (!r) fallo('no_existe', tr('lz.cuentaNoBorrable'))
        return null
      }
      case 'catalogo.listar': {
        const c = catalogoParaPagina(await this.catalogo())
        // Los hooks son de Claude Code: el motor de TALOS no los corre, así que no se ofrecen (MOTOR.md §3).
        return this.conMotor ? { ...c, hooks: [] } : c
      }
      case 'perfiles.listar': return this.perfiles.listar()
      case 'perfil.guardar': {
        const r = this.perfiles.guardar(p.perfil)
        if (typeof r === 'object') fallo(r.codigo, r.error)
        if (!r) fallo('tope', tr('lz.muchosPerfiles'))
        return null
      }
      case 'perfil.borrar': {
        const r = this.perfiles.borrar(p.nombre)
        if (typeof r === 'object') fallo(r.codigo, r.error)
        if (!r) fallo('no_existe', tr('lz.sinPerfil'))
        return null
      }
    }
  }

  /** Lo que toca el disco del proyecto, fuera y con plazo (K8): si no contesta, se dice, y la aplicación sigue. */
  private async conDisco<T>(f: Promise<T>): Promise<T> {
    try {
      return await f
    } catch (e) {
      if (e instanceof SinRespuesta) fallo('interno', tr('lz.discoNoContesta', { carpeta: String(this.o.proyecto().carpeta) }))
      throw e
    }
  }

  private async catalogo(): Promise<CatalogoInterno> {
    const proyecto = (await this.proyectoAbierto())?.carpeta ?? null
    const c = await this.conDisco(this.aparte.pedir({ que: 'catalogo', home: this.o.home, proyecto, habilidadTalos: this.o.habilidadTalos }))
    return { ...c, rechazados: new Map(c.rechazados) }
  }

  /** El proyecto abierto, con su ruta de verdad. Se mira una vez por proyecto: la aplicación ya lo comprobó al abrirlo. */
  private async proyectoAbierto(): Promise<{ carpeta: string; estado: string | null } | null> {
    const { carpeta, estado } = this.o.proyecto()
    if (!carpeta) return null
    if (this.mirado?.carpeta !== carpeta || this.mirado.estado !== estado) {
      const real = await this.conDisco(this.aparte.pedir({ que: 'proyecto', carpeta, estado }))
      if (!real) return null
      this.mirado = { carpeta, estado, real }
      return real
    }
    return this.mirado.real
  }

  /** Lo mismo, sin esperar: null si el que está abierto ahora no es el último que se miró. */
  private abiertoAhora(): { carpeta: string; estado: string | null } | null {
    const { carpeta, estado } = this.o.proyecto()
    return carpeta && this.mirado?.carpeta === carpeta && this.mirado.estado === estado ? this.mirado.real : null
  }

  /** Solo se escribe a los agentes del proyecto abierto: los de otro no se ven, y trabajarían (y gastarían) a escondidas. */
  private exigirSuProyecto(a: Agente): void {
    if (this.abiertoAhora()?.carpeta !== a.proyecto) fallo('no_existe', tr('lz.otroProyecto'))
  }

  /** Mientras `f` corre (arrancar un agente lleva varias esperas con la clave ya leída), esa cuenta no se puede borrar. */
  private async usandoCuenta<T>(cuenta: string | undefined, f: () => Promise<T>): Promise<T> {
    if (cuenta === undefined) return f()
    this.arrancandoCon.push(cuenta)
    try {
      return await f()
    } finally {
      this.arrancandoCon.splice(this.arrancandoCon.indexOf(cuenta), 1)
    }
  }

  private agente(id: string): Agente {
    const a = this.agentes.get(id)
    if (!a) fallo('no_existe', tr('lz.sinAgente'))
    return a!
  }

  private ajustes(): { aLaVez: number } {
    try {
      const j = JSON.parse(readFileSync(join(this.o.datos, 'ajustes.json'), 'utf8')) as { agentes_a_la_vez?: unknown }
      const n = j.agentes_a_la_vez
      if (typeof n === 'number' && Number.isInteger(n) && n >= 1) return { aLaVez: Math.min(n, A_LA_VEZ) }
    } catch {
      // sin ajustes: los de serie
    }
    return { aLaVez: A_LA_VEZ }
  }

  /** El tope de agentes a la vez: el que no cabe no arranca, y se dice cuáles están y qué hacer. Los que esperan también cuentan. */
  private exigirHueco(): void {
    const vivos = [...this.agentes.values()].filter((x) => x.vivo)
    const { aLaVez } = this.ajustes()
    if (vivos.length < aLaVez) return
    const quienes = enLista(vivos.map((a) => tr('lz.entre', { n: a.perfil.nombre })))
    fallo('tope', aLaVez === 1 ? tr('lz.soloUno', { quienes }) : tr('lz.varios', { cuantos: vivos.length === 2 ? tr('lz.dos') : vivos.length, quienes }))
  }

  // ---------------------------------------------------------------- comprobaciones con el programa (sin gastar)

  /**
   * `claude` para una comprobación, sin agente: en una carpeta propia y vacía, que se quita después. Sin la variable que
   * encierra a los agentes (aquí no hay ninguno), que es la que le hace dejar ficheros (`medido.ts`, 11).
   */
  private async correr(args: string[], cuenta: Cuenta, encerrado = false): Promise<{ codigo: number | null; salida: string; dijo: string }> {
    const ruta = this.o.claude()
    if (!ruta) return { codigo: null, salida: '', dijo: '' }
    const carpeta = mkdtempSync(join(this.o.datos, VACIA))
    const { CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: encierra, ...env } = entornoDelAgente(this.o.entorno, cuenta)
    if (encerrado) Object.assign(env, { CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: encierra, HOME: carpeta, TMPDIR: carpeta })
    try {
      return await new Promise((ok) => {
        execFile(ruta, args, { env, timeout: 15_000, maxBuffer: 1024 * 1024, cwd: carpeta }, (error, stdout, stderr) => {
          ok({ codigo: error ? (typeof error.code === 'number' ? error.code : null) : 0, salida: String(stdout), dijo: limpiarTexto(String(stderr).trim(), 400).texto })
        })
      })
    } finally {
      rmSync(carpeta, { recursive: true, force: true })
    }
  }

  /**
   * ¿Puede `claude` encerrar lo que ejecute el agente (K9)? Sin bubblewrap no arranca, y sin encerrarlo el agente podría gastar
   * fuera de la cuenta. Se mira con `auth status`, que falla igual y no gasta, en una carpeta personal vacía: sin la cuenta.
   */
  private async comprobarCaja(claude: string): Promise<void> {
    if (this.o.socat?.() === false) fallo('sin_claude', tr('lz.sinSocat'))
    if (this.cajaVista === claude) return
    const sitio = await this.restos.preparar({ proyecto: null, sesion: null, agente: null })
    try {
      const r = await this.correr(['auth', 'status', '--json'], { tipo: 'suscripcion', carpeta: null }, true)
      await this.restos.fijar(sitio!.id)
      try {
        JSON.parse(r.salida)
      } catch {
        fallo('sin_claude', /bubblewrap|bwrap/i.test(r.dijo)
          ? tr('lz.sinBwrapClaude')
          : tr('lz.claudeNoArranca', { dijo: r.dijo || tr('lz.haSalido', { codigo: String(r.codigo) }) }))
      }
      this.cajaVista = claude
    } finally {
      await this.restos.soltar(sitio!.id)
    }
  }

  /** ¿Hay Claude Code instalado y de una versión que vale? (`sin_claude` si no). */
  private async comprobarClaude(): Promise<string> {
    const ruta = this.o.claude()
    if (!ruta) fallo('sin_claude', tr('lz.sinClaude'))
    if (this.claudeVisto?.ruta === ruta && this.claudeVisto.ok) return ruta!
    const r = await this.correr(['--version'], { tipo: 'suscripcion', carpeta: null })
    const m = /^(\d+)\.(\d+)\.(\d+)/.exec(r.salida.trim())
    let ok = false
    let texto = tr('lz.noEjecuta', { ruta: String(ruta) })
    if (m) {
      const v = [Number(m[1]), Number(m[2]), Number(m[3])]
      ok = v[0]! > VERSION_MINIMA[0] || (v[0] === VERSION_MINIMA[0] && (v[1]! > VERSION_MINIMA[1] || (v[1] === VERSION_MINIMA[1] && v[2]! >= VERSION_MINIMA[2])))
      texto = tr('lz.claudeViejo', { version: m[0], minima: VERSION_MINIMA.join('.') })
    }
    this.claudeVisto = { ruta: ruta!, ok, texto }
    if (!ok) fallo('sin_claude', texto)
    return ruta!
  }

  /** Lo que impediría lanzar aunque la cuenta esté bien (la caja, TALOS), para decirlo antes de escribir el encargo. */
  private async loQueFalta(claude: string): Promise<{ falta?: { codigo: CodigoError; texto: string } }> {
    try {
      await this.comprobarCaja(claude)
      await this.comprobarTalos((await this.proyectoAbierto())?.carpeta ?? null)
      return {}
    } catch (e) {
      if (e instanceof ErrorLanzador) return { falta: { codigo: e.codigo, texto: e.message } }
      console.error('launcher: what is missing cannot be checked', e)
      return {}
    }
  }

  /** `cuenta.estado`, sin gastar: `claude auth status` con el entorno de esa cuenta. Nunca vuelve correo ni organización. */
  private async estadoCuenta(id: string): Promise<unknown> {
    const c = this.cuentas.obtener(id)
    if (!c) fallo('no_existe', tr('lz.cuentaNoExiste'))
    const claude = await this.comprobarClaude()
    const falta = await this.loQueFalta(claude)
    if (c!.tipo !== 'suscripcion') {
      const l = this.cuentas.paraLanzar(id)
      return { ...falta, tipo: 'clave_api', sesion: !('error' in l), comprobada: false, nota: tr('lz.notaClaveApi') }
    }
    const r = await this.correr(['auth', 'status', '--json'], { tipo: 'suscripcion', carpeta: c!.carpeta ?? null })
    let j: Record<string, unknown> = {}
    try {
      j = JSON.parse(r.salida) as Record<string, unknown>
    } catch {
      fallo('interno', tr('lz.claudeSinEstado', { dijo: r.dijo ? `: ${r.dijo}` : '.' }))
    }
    const dentro = j.loggedIn === true
    this.sesionVista.set(id, { t: Date.now(), dentro })
    const s = (v: unknown) => (typeof v === 'string' ? v.slice(0, 60) : null)
    return {
      ...falta, tipo: 'suscripcion', sesion: dentro, metodo: s(j.authMethod), plan: s(j.subscriptionType), nivel: s(j.planTier), caduca: s(j.loginExpiresAt),
      ...(dentro ? {} : { como_iniciar: tr('lz.comoIniciar') }),
    }
  }

  // ---------------------------------------------------------------- el motor de TALOS: comprobaciones (sin gastar)

  /** El motor, su vigía y `bwrap`, o `sin_motor` con lo que hay que hacer. */
  private comprobarMotor(): Omit<ListoMotor, 'cuenta' | 'contexto'> {
    const orden = this.o.motor?.() ?? null
    if (!orden || !this.o.vigia) fallo('sin_motor', tr('lz.sinMotor'))
    const bwrap = this.o.bwrap?.() ?? null
    if (!bwrap) fallo('sin_motor', tr('lz.sinBwrapMotor'))
    return { orden: orden!, vigia: this.o.vigia!, bwrap: bwrap! }
  }

  /** Lo que el motor necesita de la cuenta, o el error con su texto (sin cuenta, sin clave, la sesión de Claude Code…). */
  private exigirCuentaMotor(id: string): CuentaParaMotor {
    const c = this.cuentasMotor.paraMotor(id)
    if ('error' in c) fallo(c.error, c.texto)
    return c as CuentaParaMotor
  }

  /**
   * La ventana del modelo, que el motor exige (D-260): la de la lista; si no la trae, la que dicen Ollama o LM Studio del modelo
   * (la cargada, or the one Ollama will serve it with; never the maximum) or the `compatible` server; y si nadie la sabe,
   * `CONTEXTO_SUPUESTO`, que se dice como supuesto. It loads nothing: that is only done when launching (`startOnceLoaded`).
   */
  private async contextoDe(c: CuentaParaMotor): Promise<ContextoDelModelo> {
    if (c.proveedor.contexto !== null) return { tokens: c.proveedor.contexto, de: 'lista', imagenes: null, load: null }
    const id = c.proveedor.id
    let imagenes: boolean | null = null
    let load: ContextoDelModelo['load'] = null
    if (id === 'ollama' || id === 'lmstudio') {
      try {
        const r = await modelosLocales(id, c.clave ?? undefined, { url: c.proveedor.url }, this.cuentas.red)
        const m = 'error' in r ? undefined : r.modelos.find((x) => x.id === c.proveedor.modelo)
        const n = m ? (m.contexto_cargado ?? m.contexto) : null
        imagenes = m?.imagenes ?? null
        if (n !== null && Number.isSafeInteger(n) && n >= 1024) return { tokens: n, de: 'equipo', imagenes, load: null }
        if (id === 'ollama' && m?.en_equipo && n === null) load = 'ollama'
      } catch (e) {
        console.error('launcher: the program on this computer cannot be asked for the context', e)
      }
    }
    if (id === 'compatible') {
      try {
        const r = await askCompatible(c.proveedor.modelo, c.clave ?? undefined, { url: c.proveedor.url, protocolo: c.proveedor.protocolo }, this.cuentas.red)
        if (!('error' in r)) {
          imagenes = r.imagenes
          if (r.contexto !== null) return { tokens: r.contexto, de: 'servidor', imagenes, load: null }
          if (r.loading) load = 'compatible'
        }
      } catch (e) {
        console.error('launcher: the server of the account cannot be asked for the context', e)
      }
    }
    return { tokens: CONTEXTO_SUPUESTO, de: 'supuesto', imagenes, load }
  }

  /** Lo que impediría lanzar el motor aunque la cuenta esté bien (el motor, `bwrap`, TALOS), para decirlo antes de escribir. */
  private async loQueFaltaMotor(): Promise<{ falta?: { codigo: CodigoError; texto: string } }> {
    try {
      this.comprobarMotor()
      await this.comprobarTalos((await this.proyectoAbierto())?.carpeta ?? null)
      return {}
    } catch (e) {
      if (e instanceof ErrorLanzador) return { falta: { codigo: e.codigo, texto: e.message } }
      console.error('launcher: what is missing cannot be checked', e)
      return {}
    }
  }

  /**
   * `cuenta.estado` con el motor, sin gastar ni llamar a ningún modelo (comprobar la clave contra el proveedor es `cuenta.comprobar`, de M2).
   * `sesion` dice si la cuenta se puede usar; `gasto`, si lo que gasta su modelo se puede contar (sin precio, solo tope de vueltas).
   */
  private async estadoCuentaMotor(id: string): Promise<unknown> {
    const c = this.cuentasMotor.paraMotor(id)
    if ('error' in c && c.error === 'no_existe') fallo('no_existe', c.texto)
    const falta = await this.loQueFaltaMotor()
    if ('error' in c) return { falta: falta.falta ?? { codigo: c.error, texto: c.texto }, tipo: 'proveedor', sesion: null }
    const precio = tienePrecio(c.proveedor)
    const contexto = await this.contextoDe(c)
    return {
      ...falta, tipo: 'proveedor', proveedor: c.proveedor.id, modelo: c.proveedor.modelo, sesion: true,
      gasto: precio ? { de: 'precio_de_la_lista', texto: null } : { de: 'desconocido', texto: textoSinPrecio() },
      contexto: { tokens: contexto.tokens, de: contexto.de, texto: contexto.load === 'ollama' ? tr('lz.contextAtLaunch') : contexto.de === 'supuesto' ? textoContextoSupuesto() : null },
    }
  }

  private async exigirSesion(cuentaId: string): Promise<Cuenta> {
    const c = this.cuentas.paraLanzar(cuentaId)
    if ('error' in c) fallo(c.error, c.texto)
    const cuenta = c as Cuenta
    if (cuenta.tipo === 'suscripcion') {
      const visto = this.sesionVista.get(cuentaId)
      if (!visto || Date.now() - visto.t > 30_000 || !visto.dentro) await this.estadoCuenta(cuentaId)
      if (!this.sesionVista.get(cuentaId)?.dentro) fallo('sin_sesion', tr('lz.sinSesionCuenta'))
    }
    return cuenta
  }

  // ---------------------------------------------------------------- vida de un agente

  private async lanzar(p: Extract<Peticion, { tipo: 'agente.lanzar' }>): Promise<{ agente: string; sesion: string }> {
    if (this.cerrando) fallo('ocupado', tr('lz.cerrando'))
    const proyecto = await this.proyectoAbierto()
    if (!proyecto) fallo('no_existe', tr('lz.sinProyecto'))
    let perfil: Perfil
    if (typeof p.perfil === 'string') {
      const g = this.perfiles.obtener(p.perfil)
      if (!g) fallo('no_existe', tr('lz.sinPerfilGuardado'))
      perfil = g!
    } else perfil = p.perfil
    this.exigirHueco()
    const id = `ag_${randomBytes(8).toString('hex')}`
    const sesion = randomUUID()
    const listo = await this.antesDeArrancar({ cuenta: p.cuenta, proyecto: proyecto!, agente: id, sesion, preparar: p.preparar === true, talos: perfil.skills.includes('talos:talos') })
    let puestas = SIN_FOTOS
    try {
      puestas = await this.guardarFotos(proyecto!.carpeta, p.fotos ?? [], p.preparar === true)
      const r = this.lanzarYa(p, puestas.fotos, perfil, proyecto!, listo, id, sesion)
      const a = this.agentes.get(id)
      if (listo.puesto && a) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: listo.puesto })
      return r
    } catch (e) {
      await this.quitarFotos(proyecto!.carpeta, puestas)
      await this.soltarSitio(listo)
      throw e
    }
  }

  /** Las fotos de un mensaje, al proyecto antes de mandarlo (D-190): el agente recibe dónde está cada una. */
  private async guardarFotos(proyecto: string, fotos: Foto[], encargo: boolean): Promise<Puestas> {
    if (fotos.length === 0) return SIN_FOTOS
    const r = await this.conDisco(this.aparte.pedir({
      que: 'guardarFotos', proyecto, encargo, cuando: cuandoEs(new Date()),
      fotos: fotos.map((f) => ({ tipo: f.tipo, datos: Buffer.from(f.datos).toString('base64'), comentario: limpiarTexto(f.comentario ?? '', LIMITES.comentario).texto })),
    }))
    if ('error' in r) fallo('interno', tr('lz.fotosNoGuardadas', { error: r.error }))
    return r as Puestas
  }

  /** El mensaje no salió: las fotos que se habían puesto para él se quitan (y solo esas). */
  private async quitarFotos(proyecto: string, p: Puestas): Promise<void> {
    if (p.creadas.length === 0) return
    try {
      await this.aparte.pedir({ que: 'quitarFotos', proyecto, creadas: p.creadas, rutas: p.fotos.map((f) => f.ruta) })
    } catch (e) {
      console.error('launcher: the photos of a message that was not sent stay in the project', p.creadas, e)
    }
  }

  /** Una foto de lo que se mandó, del proyecto abierto. Se busca por el evento: la página no da rutas. */
  private async leerFoto(sesion: string, n: number, foto: number): Promise<FotoDelHistorial> {
    const abierto = await this.proyectoAbierto()
    const f = this.historial.ficha(sesion)
    let e: Evento | undefined
    try {
      e = f && f.proyecto === abierto?.carpeta ? this.historial.leer(sesion, n)?.eventos[0] : undefined
    } catch (err) {
      console.error('launcher: a history cannot be read', err)
      fallo('interno', tr('lz.historialNoLeido'))
    }
    const g = e?.tipo === 'persona.mensaje' && e.n === n ? e.adjuntas?.[foto - 1] : undefined
    if (!g) fallo('no_existe', tr('lz.fotoNoEsta'))
    const r = await this.conDisco(this.aparte.pedir({ que: 'leerFoto', proyecto: abierto!.carpeta, foto: g!, maximo: LIMITES.fotoBytes }))
    return 'falta' in r ? r : { tipo: r.tipo, datos: new Uint8Array(Buffer.from(r.datos, 'base64')) }
  }

  /** Lo que se espera antes de arrancar un proceso: el programa, la cuenta, la caja, el catálogo y el apunte de lo que hay. */
  private async antesDeArrancar(q: { cuenta: string; proyecto: { carpeta: string; estado: string | null }; agente: string; sesion: string; preparar?: boolean; talos?: boolean }): Promise<Listo> {
    let claude = ''
    let cuenta: Cuenta | null = null
    let motor: ListoMotor | null = null
    if (this.conMotor) {
      const programas = this.comprobarMotor()
      const cuenta = this.exigirCuentaMotor(q.cuenta)
      motor = { ...programas, cuenta, contexto: await this.contextoDe(cuenta) }
    } else {
      claude = await this.comprobarClaude()
      cuenta = await this.exigirSesion(q.cuenta)
    }
    const { carpeta, estado: pedida } = q.proyecto
    let sitio: Lanzamiento | null = null
    try {
      if (!motor) await this.comprobarCaja(claude)
      // La carpeta de estado tiene que estar antes: `claude` solo deja leer las que hay al arrancar.
      const estado = pedida === null ? null : await this.conDisco(this.aparte.pedir({ que: 'estado', estado: pedida }))
      if (pedida !== null && estado === null) fallo('interno', tr('lz.noCreaEstado', { ruta: pedida }))
      await this.comprobarTalos(carpeta)
      // El motor no lee fuera del proyecto: la habilidad de TALOS tiene que estar en él para que lea sus etapas (H7).
      const conHabilidad = motor !== null && q.talos === true && !q.preparar
      const puesto = q.preparar ? await this.prepararProyecto(carpeta) : conHabilidad ? await this.ponerHabilidad(carpeta) : null
      const catalogo = motor !== null && q.talos === true ? this.conHabilidadDelProyecto(await this.catalogo(), carpeta) : await this.catalogo()
      sitio = await this.conDisco(this.restos.preparar({ proyecto: carpeta, agente: q.agente, sesion: q.sesion }))
      if (!sitio) fallo('no_existe', tr('lz.proyectoNoEsta', { carpeta }))
      return { claude, cuenta, motor, catalogo, sitio: sitio!, estado, puesto, pid: null }
    } catch (e) {
      if (e instanceof ErrorLanzador) throw e
      console.error('launcher: what is in the project cannot be noted down', e)
      return fallo('interno', tr('lz.noApunta'))
    }
  }

  /**
   * ¿Arranca `talos-mcp` para este proyecto? Se le cierra la entrada nada más abrir: si algo no vale (TALOS sin preparar, la
   * carpeta de estado dentro del proyecto…), sale con 3 y dice qué; si vale, acaba solo. Así se sabe antes de lanzar y de gastar.
   */
  private async comprobarTalos(proyecto: string | null): Promise<void> {
    const t = this.o.talosMcp()
    if (!t) fallo('sin_talos', tr('lz.sinTalosMcp'))
    const { orden, args, env } = t!
    const r = await new Promise<{ codigo: number | string | null; dijo: string }>((ok) => {
      const h = execFile(orden, [...args, '--root', proyecto ?? this.o.datos], { env: { ...entornoDelAgente(this.o.entorno, { tipo: 'suscripcion', carpeta: null }, undefined, this.o.talos?.().env), ...env }, timeout: 15_000, maxBuffer: 1024 * 1024 }, (e, _salida, dijo) => ok({ codigo: e ? (e.code ?? null) : 0, dijo: String(dijo) }))
      h.stdin?.on('error', () => undefined)
      h.stdin?.end()
    })
    if (typeof r.codigo === 'string') fallo('sin_talos', tr('lz.talosNoEjecuta', { orden }))
    if (r.codigo !== 3) return
    const dicho = r.dijo.split('\n').map((l) => {
      try {
        return (JSON.parse(l) as { message?: unknown }).message
      } catch {
        return null
      }
    }).find((m) => typeof m === 'string') as string | undefined
    const texto = limpiarTexto(dicho ?? tr('lz.noHaDicho'), MAX.error).texto
    const como = this.o.preparar && /talos setup/.test(texto) ? tr('lz.enTerminal', { orden: this.o.preparar }) : ''
    fallo('sin_talos', tr('lz.noTrabajaAqui', { texto, como }))
  }

  /** Lo que un encargo necesita en el proyecto: la habilidad de TALOS y su plantilla (§4). No pisa nada. Devuelve lo que se dice. */
  private async prepararProyecto(proyecto: string): Promise<string | null> {
    if (!this.o.habilidadTalos) return tr('lz.sinHabilidad')
    const r = await this.conDisco(this.aparte.pedir({ que: 'preparar', proyecto, habilidad: dirname(this.o.habilidadTalos) }))
    if ('error' in r) fallo('interno', tr('lz.noPrepara', { error: r.error }))
    const { puestos, dejados } = r as { puestos: string[]; dejados: string[] }
    const lista = (x: string[]) => x.map((n) => tr('lz.entre', { n })).join(', ')
    return [
      ...(puestos.length > 0 ? [tr('lz.puesto', { lista: lista(puestos) })] : []),
      ...(dejados.length > 0 ? [tr('lz.yaEstaba', { lista: lista(dejados) })] : []),
    ].join(' ') || null
  }

  /** Con el motor y la habilidad de TALOS: la pone en `.claude/skills/talos/` si no está (sin pisar nada). Devuelve lo que se dice. */
  private async ponerHabilidad(proyecto: string): Promise<string | null> {
    if (!this.o.habilidadTalos) return null
    const r = await this.conDisco(this.aparte.pedir({ que: 'preparar', proyecto, habilidad: dirname(this.o.habilidadTalos), soloHabilidad: true }))
    if ('error' in r) return tr('lz.habilidadNoPuesta', { error: r.error })
    return (r as { puestos: string[] }).puestos.length > 0 ? tr('lz.habilidadPuesta') : null
  }

  /** La habilidad de TALOS que se le da al motor es la del proyecto, si está: es la que puede leer, con sus etapas (H7). */
  private conHabilidadDelProyecto(c: CatalogoInterno, proyecto: string): CatalogoInterno {
    const enProyecto = join(proyecto, '.claude', 'skills', 'talos')
    if (!existsSync(join(enProyecto, 'SKILL.md'))) return c
    return { ...c, skills: c.skills.map((s) => (s.id === 'talos:talos' ? { ...s, carpeta: enProyecto, raices: [proyecto, enProyecto] } : s)) }
  }

  /** Un sitio preparado que se queda sin proceso (o cuyo proceso se acaba de matar): se limpia cuando no quede nadie. */
  private async soltarSitio({ sitio, pid }: Listo): Promise<void> {
    if (pid !== null) await esperarMuerto(pid)
    try {
      const dudas = await this.restos.soltar(sitio.id)
      if (dudas.length > 0) console.error(`launcher: left as it is: ${dudas.join(', ')}`)
    } catch (e) {
      console.error('launcher: what an agent that did not start left is not cleaned up', e)
    }
  }

  private lanzarYa(p: Extract<Peticion, { tipo: 'agente.lanzar' }>, guardadas: FotoGuardada[], perfil: Perfil, proyecto: { carpeta: string; estado: string | null }, listo: Listo, id: string, sesion: string): { agente: string; sesion: string } {
    // Mientras se comprobaba se pudo abrir otro proyecto: trabajaría en el de antes sin que nadie lo viera.
    const ahoraAbierto = this.abiertoAhora()
    if (ahoraAbierto?.carpeta !== proyecto.carpeta || ahoraAbierto.estado !== proyecto.estado) fallo('ocupado', tr('lz.cambioProyecto'))
    const a: Agente = {
      id, sesion, cuenta: p.cuenta, perfil,
      // Con el motor, el modelo es el de la cuenta (la página no lo elige).
      modelo: listo.motor ? listo.motor.cuenta.proveedor.modelo : p.modelo ?? perfil.modelo ?? POR_DEFECTO.modelo, esfuerzo: p.esfuerzo ?? perfil.esfuerzo ?? POR_DEFECTO.esfuerzo,
      topes: { vueltas: p.topes?.vueltas ?? POR_DEFECTO.vueltas, gasto_usd: p.topes?.gasto_usd ?? POR_DEFECTO.gasto_usd },
      proyecto: proyecto.carpeta, estadoCarpeta: proyecto.estado, estado: 'arrancando', ...SIN_PROCESO(),
      coste: 0, costeClaude: 0, mayorRespuesta: 0, vueltas: 0, empezada: false,
      motor: listo.motor !== null, sinPrecio: listo.motor !== null && !tienePrecio(listo.motor.cuenta.proveedor),
    }
    a.carpeta = join(this.o.datos, 'agentes', a.id)
    if (this.cerrando) fallo('ocupado', tr('lz.cerrando'))
    const ahora = Date.now()
    try {
      this.historial.guardarFicha({ sesion: a.sesion, proyecto: a.proyecto, agente: a.id, cuenta: a.cuenta, perfil, modelo: a.modelo, esfuerzo: a.esfuerzo, topes: a.topes, estado: 'arrancando', creada: ahora, ultima: ahora, coste: 0, coste_claude: 0, empezada: false, vueltas: 0, ...(a.motor ? { motor: 'talos' as const, sin_precio: a.sinPrecio } : {}) })
    } catch (e) {
      console.error('launcher: the session could not be saved', e)
      fallo('interno', tr('lz.noGuardaSesion'))
    }
    try {
      this.arrancarProceso(a, listo)
      this.escribir(a, p.encargo, p.fotos ?? [], guardadas)
    } catch (e) {
      // No llegó a arrancar (o no se puede guardar lo que hace): ni proceso ni sesión.
      this.deshacerArranque(a)
      this.agentes.delete(a.id)
      this.historial.borrar(a.sesion)
      throw e
    }
    return { agente: a.id, sesion: a.sesion }
  }

  /**
   * Arranca el proceso de un agente (nuevo o retomado). Entre comprobar el tope y apuntarlo no hay ninguna espera,
   * así que dos peticiones a la vez no pasan el tope. El registro se escribe **antes** de mandarle nada.
   */
  private arrancarProceso(a: Agente, listo: Listo): void {
    if (listo.motor) return this.arrancarMotor(a, listo, listo.motor)
    const { claude, catalogo, sitio } = listo
    const cuenta = listo.cuenta!
    a.estadoCarpeta = listo.estado
    this.exigirHueco()
    // Sin TALOS no se lanza (§6): el agente no podría medir ni dejar recibos.
    const talos = this.o.talosMcp()
    if (!talos) fallo('sin_talos', tr('lz.sinTalosMcp'))
    const quedan = this.quedan(a)
    // `claude` no acepta un presupuesto de 0 (y lo da en millonésimas de dólar).
    if (quedan.gasto_usd < 1e-6) fallo('tope', tr('lz.quedanMinimo', { usd: usd(Math.max(0, a.topes.gasto_usd - a.coste)) }))
    a.ficha = randomBytes(32).toString('hex')
    const l = prepararLanzamiento(a.perfil, catalogo, {
      proyecto: a.proyecto, estado: a.estadoCarpeta, carpeta: a.carpeta, sesion: a.empezada ? { retomar: a.sesion } : { nueva: a.sesion }, modelo: a.modelo, esfuerzo: a.esfuerzo, topes: quedan,
      relevo: { ...this.o.relevo, env: { ...this.o.relevo.env, TALOS_RELAY_HEARTBEAT_MS: String(this.latidoMs) } }, socket: this.rutaSocket, ficha: a.ficha, talosMcp: talos, orden: this.o.talos?.().orden ?? false,
    })
    if ('error' in l) fallo('no_existe', l.error)
    const lz = l as Exclude<typeof l, { error: string }>
    rmSync(a.carpeta, { recursive: true, force: true })
    mkdirSync(a.carpeta, { recursive: true, mode: 0o700 })
    for (const [ruta, texto] of lz.ficheros) {
      mkdirSync(dirname(ruta), { recursive: true, mode: 0o700 })
      writeFileSync(ruta, texto, { mode: 0o600 })
    }
    if (lz.plugin) {
      for (const s of lz.plugin.skills) {
        const copia = join(lz.plugin.carpeta, 'skills', s.nombre)
        cpSync(s.carpeta, copia, { recursive: true, dereference: true, filter: (src) => {
          try { return statSync(src).size <= 10 * 1024 * 1024 } catch { return false }
        } })
        // Se mira lo que se va a usar, no lo que se listó: el fichero ha podido cambiar entre medias.
        const problema = problemaDeCopia(copia)
        if (problema) {
          rmSync(a.carpeta, { recursive: true, force: true })
          fallo('no_existe', textoDeRechazada(s.id, problema))
        }
      }
    }
    // Antes de dejarle trabajar, en disco que hay un proceso y desde dónde cuenta (H2).
    a.baseProceso = a.costeClaude
    a.abierta = false
    a.respondiendo = false
    a.porLeer = new Set()
    a.tareas = 0
    a.subagente = false
    a.haDicho = false
    a.interrumpida = false
    if (!this.guardarCuenta(a)) {
      a.baseProceso = null
      fallo('interno', tr('lz.noGuardaGasto'))
    }
    const env = entornoDelAgente(this.o.entorno, cuenta, sitio.temporal, { ...this.o.talos?.().env, ...(a.estadoCarpeta ? { TALOS_STATE: a.estadoCarpeta } : {}) })
    const hijo = spawn(claude, lz.argv, { cwd: a.proyecto, env, stdio: ['pipe', 'pipe', 'pipe'], detached: true, windowsHide: true })
    const pid = hijo.pid
    listo.pid = pid ?? null
    const inicio = pid ? leerInicioProceso(pid) : null
    if (!pid || !inicio) {
      try { if (pid) process.kill(-pid, 'SIGKILL') } catch { /* */ }
      hijo.on('error', () => undefined)
      a.baseProceso = null
      this.guardarCuenta(a)
      fallo('sin_claude', tr('lz.noArrancaClaude', { claude }))
    }
    try {
      this.registro.poner({ agente: a.id, sesion: a.sesion, pid: pid!, inicio: inicio!, carpeta: a.proyecto, cuenta: a.cuenta, creado: Date.now() })
    } catch (e) {
      try { process.kill(-pid!, 'SIGKILL') } catch { /* */ }
      console.error('launcher: it could not be added to the registry', e)
      a.baseProceso = null
      this.guardarCuenta(a)
      fallo('interno', tr('lz.noRegistro'))
    }
    this.seguirProceso(a, hijo, pid!, inicio!, sitio, (l) => this.alLinea(a, hijo, l))
    for (const aviso of lz.avisos) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: aviso })
    this.cambiarEstado(a, 'arrancando', null)
  }

  /**
   * Lo común a los dos programas, ya arrancado y apuntado en el registro: el agente pasa a tener proceso, se vigila su
   * `talos-mcp`, se lee lo que escribe y, al salir, se cierra su cuenta y se limpia lo que dejó.
   */
  private seguirProceso(a: Agente, hijo: ChildProcess, pid: number, inicio: string, sitio: Lanzamiento, alLinea: (l: string) => void): void {
    a.proceso = hijo
    a.inicio = inicio
    a.sitio = sitio
    a.vivo = true
    a.saliendo = false
    a.motivoParada = null
    a.queued = null
    a.beforeStart = 0
    a.lateStart = false
    a.inicioDado = false
    a.stderr = ''
    a.totalProceso = null
    a.llamadasProceso = new Set()
    this.agentes.set(a.id, a)
    this.vigilarTalos(a, hijo)
    const leido = new Promise<void>((ok) => hijo.stdout!.once('close', () => ok()))
    a.salida = new Promise((ok) => hijo.once('exit', (codigo, senal) => {
      if (a.proceso === hijo) a.saliendo = true
      let entera = false
      // Su cuenta se cierra cuando se ha leído todo lo que escribió (el `exit` puede llegar antes) y no queda nada suyo.
      void Promise.all([
        acabarGrupo(pid),
        new Promise<void>((r) => {
          const plazo = setTimeout(r, PLAZO_SALIDA_MS)
          void leido.then(() => { entera = true; clearTimeout(plazo); r() })
        }),
      ]).then(() => this.alSalir(a, hijo, codigo, senal, entera)).finally(() => this.limpiarTras(a, sitio)).finally(ok)
    }))
    hijo.on('error', (e) => this.emitir(a, { tipo: 'agente.error', codigo: 'proceso', texto: limpiarTexto(e.message, MAX.error).texto }))
    hijo.stdin!.on('error', () => undefined)
    const cortador = new CortadorDeLineas()
    hijo.stdout!.setEncoding('utf8')
    hijo.stdout!.on('data', (d: string) => { for (const l of cortador.meter(d)) alLinea(l) })
    hijo.stdout!.on('end', () => { for (const l of cortador.fin()) alLinea(l) })
    hijo.stderr!.setEncoding('utf8')
    hijo.stderr!.on('data', (t: string) => { a.stderr = (a.stderr + t).slice(-4000) })
  }

  /**
   * Arranca el motor de TALOS de un agente (nuevo o retomado): como `claude`, jefe de su grupo y apuntado en el registro antes de
   * mandarle nada; detrás, su vigía. Lo primero que se le escribe es `empezar` (MOTOR.md §3), con la clave solo ahí.
   */
  private arrancarMotor(a: Agente, listo: Listo, m: ListoMotor): void {
    const { catalogo, sitio } = listo
    a.estadoCarpeta = listo.estado
    this.exigirHueco()
    // Sin TALOS no se lanza (§6): el agente no podría medir ni dejar recibos.
    const talos = this.o.talosMcp()
    if (!talos) fallo('sin_talos', tr('lz.sinTalosMcp'))
    // Lo que se sabe gastar depende de la cuenta de este arranque: otra cuenta al retomar puede tener precio, o no.
    a.sinPrecio = !tienePrecio(m.cuenta.proveedor)
    a.modelo = m.cuenta.proveedor.modelo
    const clave = m.cuenta.clave ?? undefined
    a.sinClave = (t) => sinClave(t, clave)
    const quedan = this.quedan(a)
    if (!a.sinPrecio && quedan.gasto_usd < 1e-6) fallo('tope', tr('lz.quedan', { usd: usd(Math.max(0, a.topes.gasto_usd - a.coste)) }))
    if (quedan.vueltas < 1) fallo('tope', tr('lz.vueltasArranca', { vueltas: a.vueltas, tope: a.topes.vueltas }))
    // La sesión del motor vive con la de la aplicación: sobrevive a parar, retomar y reiniciar.
    const datosSesion = join(this.o.datos, 'motor', a.sesion)
    // Lo que tiene su terminal encerrada (D-276): el Python de TALOS (con CadQuery) y `talos`, si se pueden montar.
    const progs = this.o.programasEncierro ? paraElEncierro(this.o.programasEncierro(), { proyecto: a.proyecto, estado: a.estadoCarpeta, datos: datosSesion, home: this.o.home }) : null
    const instr = instruccionesDelMotor(a.perfil, catalogo, { proyecto: a.proyecto, estado: a.estadoCarpeta, orden: progs?.talos ?? false, ...(progs ? { python: progs.python } : {}) })
    if ('error' in instr) fallo('no_existe', instr.error)
    const { texto: instrucciones, avisos } = instr as { texto: string; avisos: string[] }
    if (progs?.sinPython) avisos.push(progs.sinPython)
    const talosEnv = { ...talos!.env, ...this.o.talos?.().env, ...(a.estadoCarpeta ? { TALOS_STATE: a.estadoCarpeta } : {}) }
    // Se retoma si su sesión está en el disco, la haya empezado o no del todo: el motor la escribe antes de decir `inicio` (H3).
    const retomar = existsSync(join(datosSesion, FICHERO_SESION))
    if (a.empezada && !retomar) avisos.push(tr('lz.sinConversacion'))
    const lineFor = (tokens: number | null, imagenes = m.contexto.imagenes): string => lineaEmpezar({
      sesion: a.sesion, retomar, proyecto: a.proyecto, estado: a.estadoCarpeta, datos: datosSesion,
      proveedor: { ...(({ id: _id, ...p }) => p)(m.cuenta.proveedor), contexto: tokens ?? CONTEXTO_SUPUESTO, ...(tokens === null ? { window_assumed: true as const } : {}), imagenes: imagenes ?? m.cuenta.proveedor.imagenes }, clave: m.cuenta.clave, instrucciones,
      herramientas_talos: { orden: talos!.orden, args: [...talos!.args, '--root', a.proyecto], env: talosEnv },
      // Siempre un número (D-260): sin precio, el motor no lo vigila y lo dice; con precio, lo que le queda.
      topes: { vueltas: quedan.vueltas, gasto_usd: Math.max(0, quedan.gasto_usd) }, permisos: a.perfil.permisos,
      encierro: { programa: m.bwrap, ...(progs ? { programas: { montar: progs.montar, path: progs.path } } : {}) },
    })
    const known = m.contexto.de === 'supuesto' ? null : m.contexto.tokens
    const empezar = lineFor(known)
    // Lo que el motor de verdad acepta, mirado con su propia comprobación antes de arrancarlo: si no, se quedaría esperando.
    const valido = leerEntrada(empezar)
    if (!valido.ok) fallo('interno', tr('lz.cuentaNoVale', { error: valido.error }))
    a.ficha = randomBytes(32).toString('hex')
    rmSync(a.carpeta, { recursive: true, force: true })
    mkdirSync(a.carpeta, { recursive: true, mode: 0o700 })
    mkdirSync(datosSesion, { recursive: true, mode: 0o700 })
    a.baseProceso = a.costeClaude
    a.abierta = false
    a.respondiendo = false
    a.porLeer = new Set()
    a.tareas = 0
    a.subagente = false
    a.haDicho = false
    a.interrumpida = false
    a.vueltasRespuesta = 0
    if (!this.guardarCuenta(a)) {
      a.baseProceso = null
      fallo('interno', tr('lz.noGuardaGasto'))
    }
    // El idioma de la app, para lo que el motor dice a la persona (sus avisos y fallos).
    const env = { ...entornoDelMotor(this.o.entorno, sitio.temporal, m.orden.env), TALOS_APP_LANGUAGE: idioma() }
    const hijo = spawn(m.orden.orden, m.orden.args, { cwd: a.proyecto, env, stdio: ['pipe', 'pipe', 'pipe'], detached: true, windowsHide: true })
    const pid = hijo.pid
    listo.pid = pid ?? null
    const inicio = pid ? leerInicioProceso(pid) : null
    if (!pid || !inicio) {
      try { if (pid) process.kill(-pid, 'SIGKILL') } catch { /* */ }
      hijo.on('error', () => undefined)
      a.baseProceso = null
      this.guardarCuenta(a)
      fallo('sin_motor', tr('lz.noMotor'))
    }
    try {
      this.registro.poner({ agente: a.id, sesion: a.sesion, pid: pid!, inicio: inicio!, carpeta: a.proyecto, cuenta: a.cuenta, creado: Date.now() })
    } catch (e) {
      try { process.kill(-pid!, 'SIGKILL') } catch { /* */ }
      console.error('launcher: it could not be added to the registry', e)
      a.baseProceso = null
      this.guardarCuenta(a)
      fallo('interno', tr('lz.noRegistro'))
    }
    this.seguirProceso(a, hijo, pid!, inicio!, sitio, (l) => this.alLineaMotor(a, hijo, l))
    this.arrancarVigia(a, hijo, m.vigia, pid!, inicio!)
    if (!m.contexto.load) {
      hijo.stdin!.write(empezar)
      this.esperarInicioMotor(a, hijo)
    }
    for (const aviso of avisos) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: aviso })
    if (a.sinPrecio) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: textoSinPrecio() })
    if (m.contexto.load) {
      this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: m.contexto.load === 'ollama' ? tr('lz.ollamaLoading') : tr('lz.serverLoading', { min: Math.ceil(LOADING_LIMIT_MS / 60_000) }) })
      void this.startOnceLoaded(a, hijo, m, lineFor).catch((e) => console.error('launcher: starting once the model is loaded', e))
    } else this.warnAboutWindow(a, m, known)
    this.cambiarEstado(a, 'arrancando', null)
  }

  /** What is said when launching about the window: that it is supposed (null), or that Ollama serves less than an agent needs. */
  private warnAboutWindow(a: Agente, m: ListoMotor, tokens: number | null): void {
    if (tokens === null) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: textoContextoSupuesto() })
    else if (m.cuenta.proveedor.id === 'ollama' && tokens < MINIMO.ollama) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: tr('lz.ollamaSmallWindow', { n: cifra(tokens), minimum: cifra(MINIMO.ollama) }) })
  }

  /**
   * Ollama only knows the window of the model once it is loaded: it is asked to load it. A `compatible` server that is loading it is
   * waited for. Then the engine gets `empezar` with the real one and, once it says `inicio`, what was waiting. The engine, meanwhile, waits without calling anyone: stopping the agent kills it (H2)
   * and cuts the request. If it does not load, it starts with the supposed window, as it is said.
   */
  private async startOnceLoaded(a: Agente, hijo: ChildProcess, m: ListoMotor, lineFor: (tokens: number | null, imagenes?: boolean | null) => string): Promise<void> {
    a.queued = []
    const cut = new AbortController()
    hijo.once('exit', () => cut.abort())
    const { url, modelo, protocolo } = m.cuenta.proveedor
    let tokens: number | null = null
    let imagenes = m.contexto.imagenes
    let refused = false
    try {
      if (m.contexto.load === 'ollama') tokens = await loadInOllama(url, modelo, this.cuentas.red, cut.signal)
      else {
        const served = await waitForCompatible(modelo, m.cuenta.clave ?? undefined, { url, protocolo }, this.cuentas.red, cut.signal, this.o.loadingPollMs, undefined, this.o.loadingFailMs)
        tokens = served?.contexto ?? null
        imagenes = served?.imagenes ?? null
        refused = served?.refused === true
      }
    } catch (e) {
      console.error('launcher: the server cannot be asked for the model it loads', e)
    }
    if (a.proceso !== hijo || !a.vivo || a.saliendo || a.motivoParada) return
    hijo.stdin!.write(lineFor(tokens, imagenes))
    this.esperarInicioMotor(a, hijo)
    if (refused) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: tr('lz.serverRefused') })
    this.warnAboutWindow(a, m, tokens)
  }

  /**
   * El vigía del motor (`vigia.ts`): aparte y en su propio grupo, con el pid y la hora de arranque del motor. Si no se conecta a
   * tiempo, nadie pararía al motor si la aplicación muere: se para y se dice.
   */
  private arrancarVigia(a: Agente, hijo: ChildProcess, vigia: Orden, pid: number, inicio: string): void {
    try {
      const v = spawn(vigia.orden, vigia.args, {
        env: { ...vigia.env, TALOS_RELAY_SOCKET: this.rutaSocket, TALOS_RELAY_TOKEN: a.ficha, TALOS_RELAY_STOP: join(a.carpeta, PARADA), TALOS_RELAY_HEARTBEAT_MS: String(this.latidoMs), TALOS_WATCHER_PID: String(pid), TALOS_WATCHER_START: inicio },
        stdio: 'ignore', detached: true, windowsHide: true,
      })
      v.on('error', (e) => console.error('launcher: the engine watcher does not start', e))
      v.unref()
    } catch (e) {
      console.error('launcher: the engine watcher does not start', e)
    }
    setTimeout(() => {
      if (a.proceso !== hijo || !a.vivo || a.saliendo || a.motivoParada || a.vigias.size > 0) return
      this.emitir(a, { tipo: 'agente.error', codigo: 'relevo', texto: tr('lz.sinVigia') })
      void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping without a watcher', e))
    }, PLAZO_VIGIA_MS).unref()
  }

  /**
   * Si el motor no dice `inicio` a tiempo (un `empezar` que no aceptó, un `talos-mcp` que no contesta…), no trabaja ni va a
   * trabajar: se dice en llano y se para, en vez de dejarlo «trabajando» para siempre (D-260).
   */
  private esperarInicioMotor(a: Agente, hijo: ChildProcess): void {
    if (a.relojInicio) clearTimeout(a.relojInicio)
    const plazo = this.o.plazoInicioMotorMs ?? PLAZO_INICIO_MOTOR_MS
    a.relojInicio = setTimeout(() => {
      a.relojInicio = null
      if (a.proceso !== hijo || !a.vivo || a.saliendo || a.motivoParada || a.inicioDado) return
      this.emitir(a, { tipo: 'agente.error', codigo: 'sin_motor', texto: tr('lz.motorNoArranco', { s: Math.round(plazo / 1000) }) })
      void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping an engine that does not start', e))
    }, plazo)
    a.relojInicio.unref()
  }

  /** Ya no queda nada suyo: se quita lo que `claude` dejó en el disco. Lo que no es seguro que sea suyo se deja, y se dice. */
  private async limpiarTras(a: Agente, sitio: Lanzamiento): Promise<void> {
    try {
      const dudas = await this.restos.soltar(sitio.id)
      if (dudas.length > 0) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: textoDeQuedan(dudas) })
    } catch (e) {
      console.error('launcher: what an agent left is not cleaned up; it will be tried again when the app is reopened', e)
    }
  }

  /**
   * Manda un mensaje al proceso, con un uuid para que diga cuándo lo lee. Primero se apunta en el historial y se abre su
   * cuenta (si acaba sin decir lo que gastó, se apunta con `sinSaberse`: H2): si no se puede (disco lleno), no se manda nada (I2,
   * H3). Cada foto va detrás de un texto que dice cuál es, dónde está guardada y lo que la persona dice de ella.
   */
  private escribir(a: Agente, texto: string, fotos: Foto[], guardadas: FotoGuardada[]): void {
    if (!this.emitir(a, { tipo: 'persona.mensaje', texto: limpiarTexto(texto, MAX.texto).texto, fotos: fotos.length, ...(guardadas.length > 0 ? { adjuntas: guardadas } : {}) }, true)) {
      fallo('interno', tr('lz.noGuardaHistorialManda'))
    }
    const antes = a.abierta
    a.abierta = true
    if (!this.guardarCuenta(a)) {
      a.abierta = antes
      fallo('interno', tr('lz.noGuardaGastoManda'))
    }
    if (a.motor) {
      // El motor recibe dónde está cada foto en el proyecto y lo que dice la persona de ella (MOTOR.md §3); la abre él.
      a.respondiendo = true
      const line = lineaMensaje(texto, guardadas.map((g) => ({ ruta: join(a.proyecto, g.ruta), tipo: g.tipo, comentario: g.comentario })))
      if (!a.inicioDado) a.beforeStart++
      if (a.queued) a.queued.push(line)
      else a.proceso!.stdin!.write(line)
      if (a.estado === 'arrancando' || a.estado === 'espera_mensaje') this.cambiarEstado(a, 'trabajando', null)
      return
    }
    const contenido = fotos.length === 0
      ? texto
      : [
          ...fotos.flatMap((f, i) => [
            { type: 'text', text: textoDeFoto(i + 1, fotos.length, guardadas[i]!) },
            { type: 'image', source: { type: 'base64', media_type: f.tipo, data: Buffer.from(f.datos).toString('base64') } },
          ]),
          ...(texto.trim() === '' ? [] : [{ type: 'text', text: `The person's message:\n${texto}` }]),
        ]
    const uuid = randomUUID()
    a.porLeer.add(uuid)
    a.proceso!.stdin!.write(`${JSON.stringify({ type: 'user', message: { role: 'user', content: contenido }, parent_tool_use_id: null, session_id: '', uuid })}\n`)
    if (a.estado === 'arrancando' || a.estado === 'espera_mensaje') this.cambiarEstado(a, 'trabajando', null)
  }

  /** Mensaje a un agente. Sus fotos, primero al proyecto; si no sale, se quitan. */
  private async mensaje(id: string, texto: string, fotos: Foto[]): Promise<null> {
    if (fotos.length === 0) return this.mandar(id, texto, [], [])
    const a = this.agente(id)
    await this.proyectoAbierto()
    if (FINALES.includes(a.estado)) fallo('no_existe', tr('lz.yaTermino'))
    this.exigirSuProyecto(a)
    this.comprobarTopes(a)
    const puestas = await this.guardarFotos(a.proyecto, fotos, false)
    try {
      return await this.mandar(id, texto, fotos, puestas.fotos)
    } catch (e) {
      await this.quitarFotos(a.proyecto, puestas)
      throw e
    }
  }

  /** Si trabaja, se apila (llega al acabar las herramientas en curso). Si se paró, se retoma. */
  private async mandar(id: string, texto: string, fotos: Foto[], guardadas: FotoGuardada[]): Promise<null> {
    const a = this.agente(id)
    // Si se está parando, se espera a que salga y se retoma con este mensaje.
    if (a.vivo && (a.motivoParada || a.saliendo)) await a.salida
    await this.proyectoAbierto()
    /** Lo que se vuelve a mirar después de cada espera. */
    const sePuede = () => {
      if (FINALES.includes(a.estado) || this.agentes.get(id) !== a) fallo('no_existe', tr('lz.yaTermino'))
      this.exigirSuProyecto(a)
    }
    sePuede()
    this.comprobarTopes(a)
    if (!a.vivo) {
      if (this.cerrando) fallo('ocupado', tr('lz.cerrando'))
      this.exigirHueco()
      const listo = await this.antesDeArrancar({ cuenta: a.cuenta, proyecto: { carpeta: a.proyecto, estado: a.estadoCarpeta }, agente: a.id, sesion: a.sesion, talos: a.perfil.skills.includes('talos:talos') })
      try {
        if (this.cerrando) fallo('ocupado', tr('lz.cerrando'))
        sePuede()
        // Otro mensaje pudo arrancarlo mientras tanto: entonces este va al mismo proceso.
        if (!a.vivo) {
          this.arrancarProceso(a, listo)
          try {
            this.escribir(a, texto, fotos, guardadas)
          } catch (e) {
            this.deshacerArranque(a)
            throw e
          }
          return null
        }
      } catch (e) {
        await this.soltarSitio(listo)
        throw e
      }
      void this.soltarSitio(listo)
    }
    this.escribir(a, texto, fotos, guardadas)
    return null
  }

  /** Parar: corta la respuesta en curso (SIGINT, la vía documentada; Claude Code acaba el turno y sale). La sesión sigue. */
  private async parar(id: string): Promise<null> {
    const a = this.agente(id)
    // Esperando un mensaje no hay nada que parar, salvo que haya dejado órdenes en segundo plano: al acabar, seguiría solo.
    if (!a.vivo || (a.estado === 'espera_mensaje' && !a.abierta)) return null
    // Antes de `inicio` el motor no hace caso de `parar` y aún no ha llamado al modelo: se para el proceso, sin gasto (H2).
    if (a.motor && a.inicioDado) return this.pararMotor(a)
    await this.pararProceso(a, 'parar')
    return null
  }

  /**
   * Parar el motor: `parar` corta la respuesta en curso y la sesión sigue, con el mismo proceso. Si a los pocos segundos no ha
   * vuelto a esperar un mensaje, se le para el proceso con la escalera de siempre; el siguiente mensaje lo retoma.
   */
  private async pararMotor(a: Agente): Promise<null> {
    const hijo = a.proceso
    try {
      hijo?.stdin?.write(LINEA_PARAR)
    } catch {
      // ya cerrada: se para el proceso
    }
    if (!a.relojParar) a.relojParar = setTimeout(() => { a.relojParar = null }, PLAZO_PARAR_MOTOR_MS)
    const hasta = Date.now() + PLAZO_PARAR_MOTOR_MS
    while (a.vivo && a.proceso === hijo && a.abierta && Date.now() < hasta) await new Promise((r) => setTimeout(r, 25))
    if (a.vivo && a.proceso === hijo && a.abierta && !a.motivoParada) await this.pararProceso(a, 'parar')
    return null
  }

  private async cerrar(id: string): Promise<null> {
    const a = this.agente(id)
    if (a.vivo) await this.pararProceso(a, 'cerrar')
    else this.terminar(a, 'terminado', tr('lz.cerrado'))
    return null
  }

  private async pararProceso(a: Agente, motivo: NonNullable<Agente['motivoParada']>): Promise<void> {
    if (!a.vivo || !a.proceso?.pid || !a.inicio) return
    a.motivoParada = motivo
    const salida = a.salida
    // Antes de `inicio` el motor no tiene nada que guardar, y con `salir` (o SIGTERM) acabaría de arrancar y empezaría con lo
    // que tiene en cola antes de salir: se mata su grupo ya, sin llegar a llamar al modelo (H2).
    if (a.motor && !a.inicioDado) matarYa({ pid: a.proceso.pid, inicio: a.inicio })
    else if (a.motor) {
      // El primer paso con el motor es pedirle que guarde y salga (`salir`); después, la misma escalera de señales.
      try {
        a.proceso.stdin?.write(LINEA_SALIR)
      } catch {
        // ya cerrada
      }
      await pararPorPasos({ pid: a.proceso.pid, inicio: a.inicio, entrada: a.proceso.stdin }, this.plazos, 'salir')
    } else await pararPorPasos({ pid: a.proceso.pid, inicio: a.inicio, entrada: a.proceso.stdin }, this.plazos)
    await salida
  }

  private async retomar(sesion: string, cuentaId: string): Promise<{ agente: string; sesion: string }> {
    const f = this.historial.ficha(sesion)
    const proyecto = await this.proyectoAbierto()
    if (!f || !proyecto || f.proyecto !== proyecto.carpeta) fallo('no_existe', tr('lz.sinSesionId'))
    if (this.conMotor) {
      // La sesión del motor vive en los datos de la aplicación: se retoma con cualquier cuenta del motor. Una de Claude Code no:
      // su conversación está en la carpeta de Claude Code y el motor no la lee.
      if (f!.motor !== 'talos') fallo('mensaje_no_valido', tr('lz.deClaudeCode'))
      const c = this.cuentasMotor.paraMotor(cuentaId)
      if ('error' in c && c.error === 'no_existe') fallo('no_existe', c.texto)
    }
    const elegida = this.conMotor ? null : this.cuentas.obtener(cuentaId)
    if (!this.conMotor && !elegida) fallo('no_existe', tr('lz.cuentaNoExiste'))
    // Claude Code guarda cada conversación en la carpeta de configuración de su cuenta: con otra no la encuentra.
    const suya = this.conMotor ? null : this.cuentas.obtener(f!.cuenta)
    const carpetaDe = (c: CuentaGuardada) => (c.tipo === 'suscripcion' && c.carpeta ? resolve(c.carpeta) : null)
    if (!this.conMotor && (!suya || carpetaDe(suya) !== carpetaDe(elegida!))) {
      fallo('mensaje_no_valido', suya
        ? tr('lz.otraCuenta', { nombre: suya.nombre })
        : tr('lz.cuentaBorrada'))
    }
    this.comprobarHistorial(sesion)
    for (const a of this.agentes.values()) {
      if (a.sesion === sesion && !FINALES.includes(a.estado)) {
        if (a.vivo) fallo('ocupado', tr('lz.yaVivo'))
        return { agente: a.id, sesion }
      }
    }
    let fs = f as FichaSesion
    // La aplicación se cerró sin ver acabar su proceso (y al abrirla no se pudo apuntar): lo que no se supo, ahora (H2).
    if (fs.abierto) {
      const c = cerrarAbierto(fs)
      try {
        this.historial.guardarFicha(c.ficha)
      } catch (e) {
        console.error('launcher: the spending record is not saved when resuming', e)
        fallo('interno', tr('lz.noGuardaGastoRetoma'))
      }
      if (c.sube > 0) this.apuntarSinSaberse(c.ficha, c.sube)
      fs = c.ficha
    }
    if (fs.sin_precio !== true && fs.coste >= fs.topes.gasto_usd) fallo('tope', tr('lz.topeGastoRetoma', { coste: usd(fs.coste), tope: usd(fs.topes.gasto_usd) }))
    if ((fs.vueltas ?? 0) >= fs.topes.vueltas) fallo('tope', tr('lz.topeVueltasRetoma', { vueltas: fs.vueltas ?? 0, tope: fs.topes.vueltas }))
    const a: Agente = {
      id: `ag_${randomBytes(8).toString('hex')}`, sesion, cuenta: cuentaId, perfil: fs.perfil, modelo: fs.modelo, esfuerzo: fs.esfuerzo as Esfuerzo, topes: fs.topes,
      proyecto: fs.proyecto, estadoCarpeta: proyecto!.estado, estado: 'espera_mensaje', ...SIN_PROCESO(),
      coste: fs.coste, costeClaude: fs.coste_claude, mayorRespuesta: fs.mayor_respuesta ?? 0, vueltas: fs.vueltas ?? 0, empezada: fs.empezada !== false,
      motor: this.conMotor, sinPrecio: fs.sin_precio === true,
    }
    a.carpeta = join(this.o.datos, 'agentes', a.id)
    this.agentes.set(a.id, a)
    this.historial.guardarFicha({ ...fs, agente: a.id, cuenta: cuentaId, estado: 'espera_mensaje', ultima: Date.now() })
    // Sin lanzar nada: el proceso arranca (con --resume) con el primer mensaje.
    this.emitir(a, { tipo: 'agente.estado', estado: 'espera_mensaje', motivo: tr('lz.retomada') })
    return { agente: a.id, sesion }
  }

  private async listar(): Promise<unknown> {
    const proyecto = await this.proyectoAbierto()
    const vivos = [...this.agentes.values()].filter((a) => !FINALES.includes(a.estado) && a.proyecto === proyecto?.carpeta).map((a) => ({
      agente: a.id, sesion: a.sesion, estado: a.estado, cuenta: a.cuenta, perfil: a.perfil.nombre, modelo: a.modelo, proceso: a.vivo, ...(a.sinPrecio ? { sin_precio: true } : {}),
      pendientes: [...a.pendientes.values()].map((p) => ({ peticion: p.peticion, herramienta: p.herramienta, pregunta: p.pregunta, entrada: p.texto, recortada: p.recortada })),
    }))
    const sesiones = proyecto ? this.historial.listar(proyecto.carpeta).map((f) => ({ sesion: f.sesion, estado: f.estado, perfil: f.perfil.nombre, cuenta: f.cuenta, creada: f.creada, ultima: f.ultima, // Sin precio no hay gasto en USD que dar: null («no se sabe»), no un 0 que parezca gratis.
      coste_estimado_usd: f.sin_precio === true ? null : f.coste, ...(f.sin_precio === true ? { sin_precio: true } : {}) })) : []
    return { vivos, sesiones, trabajando: this.trabajando() }
  }

  // ---------------------------------------------------------------- lo que dice el agente

  private alLinea(a: Agente, hijo: ChildProcess, l: string): void {
    // Una línea de un proceso cuya cuenta ya se cerró no se apunta al siguiente.
    if (a.proceso !== hijo) return
    if (!a.haDicho && a.sitio) void this.restos.fijar(a.sitio.id).catch((e) => console.error('launcher: what an agent added when starting is not noted down', e))
    a.haDicho = true
    if (l === CortadorDeLineas.DEMASIADO_LARGA) {
      this.emitir(a, { tipo: 'agente.error', codigo: 'linea_larga', texto: tr('lz.lineaLarga') })
      return
    }
    const t = traducir(l, a.cuenta)
    this.llevarCuenta(a, t)
    if (t.llamada !== null && !a.llamadasProceso.has(t.llamada)) this.contarVuelta(a, t.llamada)
    for (const ev of t.eventos) {
      if (ev.tipo === 'agente.inicio') {
        if (a.inicioDado) continue
        a.inicioDado = true
      }
      if (ev.tipo === 'agente.texto_parcial') {
        a.parcial += ev.texto
        if (a.parcial.length >= MAX.parcial) this.soltarParcial(a)
        else a.relojParcial ??= setTimeout(() => this.soltarParcial(a), this.o.juntarParcialesMs ?? 100)
        continue
      }
      this.soltarParcial(a)
      if (ev.tipo === 'cuenta.limite') this.cuentas.apuntarLimite(a.cuenta, { utilizacion: ev.utilizacion, se_reinicia: ev.se_reinicia, ventana: ev.ventana, estado: ev.estado }, Date.now())
      if (ev.tipo === 'agente.fin_respuesta') {
        this.contarRespuesta(a, ev.coste_estimado_usd)
        a.interrumpida = /^aborted/.test(ev.como)
      }
      this.emitir(a, ev)
      if (ev.tipo === 'agente.fin_respuesta') this.pararSiPasa(a)
      if (ev.tipo === 'agente.inicio') this.comprobarInicio(a, ev.mcp)
    }
    if ((t.actividad || t.marcha === 'gasta') && (a.estado === 'espera_mensaje' || a.estado === 'arrancando')) this.cambiarEstado(a, 'trabajando', null)
    if (t.fin && a.pendientes.size === 0 && a.estado !== 'espera_mensaje') {
      this.cambiarEstado(a, 'espera_mensaje', a.tareas === 0 ? null : tr('lz.segundoPlano', { n: a.tareas }))
    }
  }

  /**
   * Una línea del motor de TALOS (`talos-motor/1`). Los eventos van a la página como los de Claude Code; los permisos pasan antes
   * por las mismas reglas (`decidirComun`); el gasto y las vueltas los cuenta el lanzador con lo que dice el motor.
   */
  private alLineaMotor(a: Agente, hijo: ChildProcess, l: string): void {
    if (a.proceso !== hijo) return
    if (!a.haDicho && a.sitio) void this.restos.fijar(a.sitio.id).catch((e) => console.error('launcher: what an agent added when starting is not noted down', e))
    a.haDicho = true
    if (l === CortadorDeLineas.DEMASIADO_LARGA) {
      this.emitir(a, { tipo: 'agente.error', codigo: 'linea_larga', texto: tr('lz.lineaLargaMotor') })
      return
    }
    const t: TraduccionMotor = traducirMotor(l)
    a.beforeStart = Math.max(0, a.beforeStart - t.unread)
    if (t.llamada) this.contarVueltaMotor(a)
    for (const ev of t.eventos) {
      if (ev.tipo === 'agente.inicio') {
        if (a.inicioDado) continue
        a.inicioDado = true
        if (a.relojInicio) clearTimeout(a.relojInicio)
        a.relojInicio = null
        if (a.motivoParada) a.lateStart = true // what is held here stays, for `alSalir` to say that it was not sent
        else {
          for (const line of a.queued ?? []) hijo.stdin!.write(line)
          a.queued = null
        }
        // Ya existe su sesión en disco: al rearrancar se retoma.
        if (!a.empezada) {
          a.empezada = true
          this.guardarCuenta(a)
        }
      }
      if (ev.tipo === 'agente.texto_parcial') {
        a.parcial += ev.texto
        if (a.parcial.length >= MAX.parcial) this.soltarParcial(a)
        else a.relojParcial ??= setTimeout(() => this.soltarParcial(a), this.o.juntarParcialesMs ?? 100)
        continue
      }
      // Que no tiene precio ya lo ha dicho el lanzador al arrancar, con lo que pasa con el tope (TEXTO_SIN_PRECIO).
      if (ev.tipo === 'agente.error' && ev.codigo === 'sin_precio' && a.sinPrecio) continue
      // Un error del motor puede traer lo que contestó el proveedor, con trozos de la clave (H12).
      if (ev.tipo === 'agente.error') ev.texto = a.sinClave(ev.texto)
      // El motor sale porque `bwrap` no funciona: es lo que falta en el equipo, dicho como cuando falta bubblewrap (H2).
      if (ev.tipo === 'agente.error' && ev.codigo === 'sin_encierro') {
        a.motivoParada ??= 'fallo'
        this.soltarParcial(a)
        this.emitir(a, { tipo: 'agente.error', codigo: 'sin_motor', texto: textoSinEncierro() })
        continue
      }
      this.soltarParcial(a)
      this.emitir(a, ev)
      if (ev.tipo === 'agente.inicio') this.comprobarInicioMotor(a, ev.mcp)
    }
    if (t.permiso) {
      this.soltarParcial(a)
      this.decidirMotor(a, t.permiso)
    }
    if (t.permisoMalo) this.escribirAlMotor(a, lineaPermiso(t.permisoMalo, false, 'Malformed permission request.', false))
    if (t.retirado) {
      const p = [...a.pendientes.values()].find((x) => x.motorId === t.retirado)
      if (p) this.quitarPendiente(a, p, tr('lz.noEsperaRespuesta'))
    }
    if (t.fin) {
      this.soltarParcial(a)
      this.finMotor(a, t.fin)
    }
    if (t.terminado) {
      // Ya no puede seguir y no va a volver a esperar un mensaje: se le para y el agente acaba con su motivo (H4).
      a.terminadoPor = tr(TEXTOS_TERMINADO[t.terminado.motivo] ?? 'lz.terminado')
      a.respondiendo = false
      if (a.abierta) {
        a.abierta = false
        this.guardarCuenta(a)
      }
      void this.pararProceso(a, 'acabado').catch((e) => console.error('launcher: stopping an engine that has finished', e))
      return
    }
    if ((t.actividad || t.estado?.estado === 'trabajando') && (a.estado === 'espera_mensaje' || a.estado === 'arrancando')) this.cambiarEstado(a, 'trabajando', null)
    if (t.estado?.estado === 'trabajando' && !a.abierta) {
      // Despierta: puede gastar algo que aún no ha dicho (H2).
      a.abierta = true
      a.respondiendo = true
      this.guardarCuenta(a)
    }
    if (t.estado?.estado === 'espera_mensaje') {
      const paraba = a.relojParar !== null
      if (a.relojParar) clearTimeout(a.relojParar)
      a.relojParar = null
      a.respondiendo = false
      if (a.abierta) {
        a.abierta = false
        this.guardarCuenta(a)
      }
      if (a.pendientes.size === 0 && (a.estado !== 'espera_mensaje' || paraba)) {
        const puede = (a.sinPrecio || a.coste < a.topes.gasto_usd) && a.vueltas < a.topes.vueltas
        this.cambiarEstado(a, 'espera_mensaje', paraba ? (puede ? tr('lz.paradoSigue') : tr('lz.paradoEnTope', { enTope: textoEnTope() })) : t.estado.motivo)
      }
    }
  }

  /** Lo que se le escribe al motor; si ya no se puede (salió), no pasa nada: lo dirá su salida. */
  private escribirAlMotor(a: Agente, linea: string): void {
    try {
      if (a.vivo && !a.saliendo) a.proceso?.stdin?.write(linea)
    } catch (e) {
      console.error('launcher: the engine cannot be written to', e)
    }
  }

  /** Una llamada más al modelo (§2.5): se guarda una a una. Si se pasa del tope (con mensajes en cola), se para ya. */
  private contarVueltaMotor(a: Agente): void {
    a.vueltas++
    a.vueltasRespuesta++
    this.guardarCuenta(a)
    if (a.vueltas > a.topes.vueltas) this.pararPorTope(a)
  }

  /**
   * Acaba una respuesta del motor: las vueltas que diga y no se hayan visto, y su gasto, el que dice el motor (MOTOR.md §3). Sin
   * precio, no se cuenta nada en USD. Con precio, una respuesta que no dice lo que gastó se apunta como en H2: todo lo que quedaba.
   * A la página va el gasto de la sesión entera, como con Claude Code, y de dónde sale.
   */
  private finMotor(a: Agente, f: NonNullable<TraduccionMotor['fin']>): void {
    a.respondiendo = false
    for (let k = a.vueltasRespuesta; k < (f.vueltas ?? 0); k++) this.contarVueltaMotor(a)
    a.vueltasRespuesta = 0
    if (!a.sinPrecio) {
      if (f.coste === null) this.contarSinSaberse(a, tr('lz.unaRespuesta'))
      else this.sumarGasto(a, f.coste)
    }
    a.interrumpida = f.interrumpida
    this.emitir(a, {
      tipo: 'agente.fin_respuesta', como: f.como, coste_estimado_usd: a.sinPrecio ? null : a.coste,
      coste_de: a.sinPrecio ? 'desconocido' : f.coste === null ? 'desconocido' : f.coste_de, tokens: f.tokens, negados: [],
    })
    this.pararSiPasa(a)
  }

  /** Al arrancar el motor: sin TALOS conectado no puede medir ni dejar recibos (§6): no trabaja. */
  private comprobarInicioMotor(a: Agente, mcp: { nombre: string; estado: string }[]): void {
    if (mcp.some((m) => m.nombre === SERVIDOR_TALOS && (m.estado === 'connected' || m.estado === 'conectado'))) return
    this.emitir(a, { tipo: 'agente.error', codigo: 'sin_talos', texto: tr('lz.sinTalosArranque') })
    void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping at start', e))
  }

  /**
   * Cuándo puede estar gastando (§2.5), por lo que dice su flujo (`medido.ts`, 3 y 4). La cuenta se abre, y se guarda, en cuanto
   * despierta o deja algo en segundo plano; se cierra solo en reposo, con todo leído y sin nada pendiente. Un `result` no la
   * cierra: detrás puede venir otra respuesta.
   */
  private llevarCuenta(a: Agente, t: Traduccion): void {
    if (t.leido !== null) a.porLeer.delete(t.leido)
    if (t.tareas !== null) a.tareas = t.tareas
    if (t.marcha === 'gasta') a.respondiendo = true
    if (t.subagente && !a.subagente) this.alVerSubagente(a)
    const antes = a.abierta
    if (t.marcha === 'reposo') a.abierta = a.respondiendo || a.porLeer.size > 0 || a.tareas > 0 || a.subagente
    else if (t.marcha !== null || a.tareas > 0) a.abierta = true
    const empieza = t.marcha === 'gasta' && !a.empezada
    if (empieza) a.empezada = true
    if (a.abierta !== antes || empieza) this.guardarCuenta(a)
  }

  /** Un subagente gasta sin que el presupuesto lo pare y sin decirlo a tiempo: no debería haber ninguno; si sale, se para. */
  private alVerSubagente(a: Agente): void {
    a.subagente = true
    if (a.motivoParada) return
    this.emitir(a, { tipo: 'agente.error', codigo: 'subagente', texto: tr('lz.abreSubagente') })
    void this.pararProceso(a, 'tope').catch((e) => console.error('launcher: stopping because of a subagent', e))
  }

  private soltarParcial(a: Agente): void {
    if (a.relojParcial) clearTimeout(a.relojParcial)
    a.relojParcial = null
    if (a.parcial === '') return
    const texto = a.parcial
    a.parcial = ''
    this.emitir(a, { tipo: 'agente.texto_parcial', texto })
  }

  // ---------------------------------------------------------------- topes (§2.5): la cuenta propia del lanzador

  /**
   * Los topes que se le pasan a `claude` al (re)arrancar: lo que queda según la cuenta propia. `--max-budget-usd` lo
   * mide `claude` contra lo que gasta ese proceso, desde 0, aunque al retomar su `total_cost_usd` siga desde lo guardado
   * (`medido.ts`, 1 y 2). Si alguna versión lo midiera contra el total de la sesión, cortaría antes, nunca después.
   */
  private quedan(a: Agente): Required<Topes> {
    return { vueltas: a.topes.vueltas - a.vueltas, gasto_usd: Math.floor((a.topes.gasto_usd - a.coste) * 1e6) / 1e6 }
  }

  /** Antes de escribir un mensaje o de rearrancar: con un tope alcanzado no se manda nada. */
  private comprobarTopes(a: Agente): void {
    if (!a.sinPrecio && a.coste >= a.topes.gasto_usd) fallo('tope', tr('lz.topeGastoManda', { coste: usd(a.coste), tope: usd(a.topes.gasto_usd) }))
    if (a.vueltas >= a.topes.vueltas) fallo('tope', tr('lz.topeVueltasManda', { vueltas: a.vueltas, tope: a.topes.vueltas }))
    this.comprobarHistorial(a.sesion)
  }

  /** Una sesión con el historial en su tope (I3) no sigue; uno que no se puede leer, tampoco (no se sabría su número). */
  private comprobarHistorial(sesion: string): void {
    let lleno: boolean
    try {
      lleno = this.historial.lleno(sesion)
    } catch (e) {
      console.error('launcher: a history cannot be read', e)
      fallo('interno', tr('lz.historialNoSigue'))
    }
    if (lleno!) fallo('tope', tr('lz.historialTope', { mib: this.historial.topeMiB }))
  }

  /** Al llegar el historial a su tope con el agente trabajando, se para y se dice (la sesión queda para leerla). */
  private pararPorHistorial(a: Agente): void {
    if (!a.vivo || a.motivoParada) return
    void this.pararProceso(a, 'tope').catch((e) => console.error('launcher: stopping because of the history', e))
    this.emitir(a, { tipo: 'agente.error', codigo: 'tope', texto: tr('lz.historialTopePara', { mib: this.historial.topeMiB }) })
  }

  /**
   * Una llamada al modelo más (§2.5, por agente: `--max-turns` de `claude` cuenta por mensaje). Se guarda una a una: si la
   * aplicación muere, las ya dadas cuentan. Una respuesta cortada antes de que su llamada salga en el flujo no se ve: puede
   * faltar una por corte. Si con mensajes en cola se pasa del tope, se para ya.
   */
  private contarVuelta(a: Agente, llamada: string): void {
    a.llamadasProceso.add(llamada)
    a.vueltas++
    this.guardarCuenta(a)
    if (a.vueltas > a.topes.vueltas) this.pararPorTope(a)
  }

  /**
   * Lo que suma una respuesta a la cuenta propia: lo que sube `total_cost_usd`, también en una cortada. En la primera de un
   * proceso retomado se resta `costeClaude`, lo que `claude` tenía guardado; si el total queda por debajo (una versión que
   * empezara de cero), cuenta entero: de más, nunca de menos.
   */
  private contarRespuesta(a: Agente, total: number | null): void {
    a.respondiendo = false
    if (total === null) {
      this.contarSinSaberse(a, tr('lz.unaRespuesta'))
      return
    }
    const base = a.totalProceso ?? a.costeClaude
    const sube = total >= base ? total - base : total
    a.totalProceso = total
    a.costeClaude = total
    this.sumarGasto(a, sube)
  }

  /** Algo que acabó sin decir su gasto (H2): se apunta con `sinSaberse` y se dice. */
  private contarSinSaberse(a: Agente, como: string): void {
    // Sin precio no se cuenta nada en USD (el tope de gasto no vale y la caja lo dijo): no hay nada que apuntar.
    if (a.sinPrecio) return
    const sube = sinSaberse(a.coste, a.topes.gasto_usd, a.mayorRespuesta)
    a.coste += sube
    this.cuentas.apuntarGasto(a.cuenta, sube)
    this.guardarCuenta(a)
    this.emitir(a, { tipo: 'agente.error', codigo: 'gasto', texto: textoSinSaberse(como, sube, a.coste, a.mayorRespuesta) })
  }

  private sumarGasto(a: Agente, usdMas: number): void {
    a.coste += usdMas
    a.mayorRespuesta = Math.max(a.mayorRespuesta, usdMas)
    this.cuentas.apuntarGasto(a.cuenta, usdMas)
    this.guardarCuenta(a)
  }

  /**
   * La cuenta propia va con la sesión: sobrevive a parar, retomar y reiniciar la aplicación. Con ella, el proceso en
   * marcha y si está abierta (H2). Devuelve si quedó guardada.
   */
  private guardarCuenta(a: Agente): boolean {
    const f = this.historial.ficha(a.sesion)
    try {
      if (!f) throw new Error('the session record cannot be read')
      this.historial.guardarFicha({
        ...f, coste: a.coste, coste_claude: a.costeClaude, empezada: a.empezada, vueltas: a.vueltas, mayor_respuesta: a.mayorRespuesta,
        abierto: a.baseProceso === null ? null : { coste_claude: a.baseProceso, respuestas: a.abierta ? 1 : 0 }, ultima: Date.now(),
        ...(a.motor ? { motor: 'talos' as const, sin_precio: a.sinPrecio } : {}),
      })
      return true
    } catch (e) {
      console.error('launcher: the spending record is not saved', e)
      if (this.agentes.get(a.id) === a) this.sinCuenta(a)
      return false
    }
  }

  /** Sin su cuenta de gasto en disco, el tope no vale: el agente no trabaja (H3). Se para ya y se dice. */
  private sinCuenta(a: Agente): void {
    if (!a.vivo || a.motivoParada) {
      this.avisarDisco(a)
      return
    }
    void this.pararProceso(a, 'disco').catch((e) => console.error('launcher: stopping without a spending record', e))
    this.emitir(a, { tipo: 'agente.error', codigo: 'disco', texto: tr('lz.noGuardaGastoPara') })
  }

  /** Al acabar una respuesta con un tope alcanzado, se para (con mensajes en cola, `claude` seguiría); la sesión queda. */
  private pararSiPasa(a: Agente): void {
    if ((!a.sinPrecio && a.coste >= a.topes.gasto_usd) || a.vueltas >= a.topes.vueltas) this.pararPorTope(a)
  }

  private pararPorTope(a: Agente): void {
    if (!a.vivo || a.motivoParada) return
    const texto = !a.sinPrecio && a.coste >= a.topes.gasto_usd
      ? tr('lz.topeGasto', { coste: usd(a.coste), tope: usd(a.topes.gasto_usd) })
      : tr('lz.topeVueltas', { vueltas: a.vueltas, tope: a.topes.vueltas })
    this.emitir(a, { tipo: 'agente.error', codigo: 'tope', texto })
    void this.pararProceso(a, 'tope').catch((e) => console.error('launcher: stopping because of a limit', e))
  }

  /**
   * Al salir `claude`: lo último de su cuenta. Si salió por su pie y se ha leído todo lo que escribió, se sabe lo que hizo: solo
   * falta el gasto de una respuesta sin `result`. Si lo mataron, o no se pudo leer el final, basta con que la cuenta siga
   * abierta para contarla con `sinSaberse`.
   */
  private alSalir(a: Agente, hijo: ChildProcess, codigo: number | null, senal: NodeJS.Signals | null, entera: boolean): void {
    if (a.proceso !== hijo) return
    this.soltarParcial(a)
    const porSilencio = existsSync(join(a.carpeta, PARADA))
    const porSuPie = senal === null && codigo !== null && codigo < 128
    // Con la aplicación congelada la tubería se llena y puede faltar el final: solo vale si se ve el `result` interrumpido.
    const seSabe = porSuPie && entera && (!porSilencio || a.interrumpida)
    // Interrumpido antes de su primera línea: no ha llamado a nadie (`medido.ts`, 5).
    const niEmpezo = !a.haDicho && entera && (porSuPie || senal === 'SIGINT')
    // El motor no llama al modelo antes de `inicio` (MOTOR.md §3): parado o caído antes, no hay gasto que no se sepa (H2).
    const antesDeInicio = a.motor && !a.inicioDado
    const sinSaber = !antesDeInicio && (a.subagente || a.respondiendo || (a.abierta && !seSabe && !niEmpezo))
    const sinLeer = a.porLeer.size
    // Ended before `inicio`: the engine has done nothing of what was written, whether it was held here (`queued`) or in its own queue.
    // Killed when it had just started: what was held here did not leave, and the rest may have been read or not.
    const held = a.queued?.length ?? 0
    const notSent = antesDeInicio ? a.beforeStart : held
    const maybeRead = a.lateStart ? a.beforeStart - held : 0
    a.queued = null
    if (a.relojParar) clearTimeout(a.relojParar)
    a.relojParar = null
    if (a.relojInicio) clearTimeout(a.relojInicio)
    a.relojInicio = null
    for (const p of a.pendientes.values()) {
      p.socket?.destroy()
      this.emitir(a, { tipo: 'permiso.retirado', peticion: p.peticion, motivo: tr('lz.haTerminado') })
    }
    a.pendientes.clear()
    a.vivo = false
    a.saliendo = false
    a.proceso = null
    a.inicio = null
    if (sinSaber) this.contarSinSaberse(a, tr(a.subagente ? 'lz.subagente' : 'lz.acabo'))
    // Muerto por una señal, `claude` no guarda su gasto: al retomar sigue desde lo que tenía al arrancar este proceso.
    if (senal !== null && a.baseProceso !== null) a.costeClaude = a.baseProceso
    a.baseProceso = null
    a.abierta = false
    a.respondiendo = false
    a.porLeer.clear()
    this.guardarCuenta(a)
    // Después de la cuenta: si la aplicación muere entre medias, al volver aún se ve que este agente estaba en marcha.
    try {
      this.registro.quitar(a.id)
    } catch (e) {
      console.error('launcher: it could not be removed from the registry', e)
    }
    rmSync(a.carpeta, { recursive: true, force: true })
    if (sinLeer > 0) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: tr('lz.sinLeer', { n: sinLeer }) })
    if (notSent > 0) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: tr('lz.notSent', { n: notSent }) })
    if (maybeRead > 0) this.emitir(a, { tipo: 'agente.error', codigo: 'aviso', texto: tr('lz.maybeRead', { n: maybeRead }) })
    const motivo = a.motivoParada
    a.motivoParada = null
    const puede = (a.sinPrecio || a.coste < a.topes.gasto_usd) && a.vueltas < a.topes.vueltas
    const sigue = puede ? tr('lz.sigue') : textoEnTope()
    const retoma = puede ? tr('lz.sePuedeRetomar') : textoEnTope()
    if (motivo === 'parar') this.cambiarEstado(a, 'espera_mensaje', puede ? tr('lz.paradoSigue') : tr('lz.paradoEnTope', { enTope: textoEnTope() }))
    else if (motivo === 'tope') this.cambiarEstado(a, 'espera_mensaje', tr('lz.paradoTope'))
    else if (motivo === 'cerrar') this.terminar(a, 'terminado', tr('lz.cerrado'))
    else if (motivo === 'acabado') this.terminar(a, 'terminado', a.terminadoPor ?? textoTerminado())
    else if (motivo === 'apagar') this.terminar(a, 'parado', tr('lz.paradoAlCerrar', { retoma }))
    else if (motivo === 'cambio') this.terminar(a, 'parado', textoCambio())
    else if (motivo === 'fallo') this.terminar(a, 'muerto', tr('lz.paradoFallo', { retoma }))
    else if (motivo === 'disco') this.cambiarEstado(a, 'espera_mensaje', tr('lz.paradoDisco'))
    else if (porSilencio) this.cambiarEstado(a, 'espera_mensaje', `${textoSilencio()} ${sigue}`)
    else if (codigo === 0) this.terminar(a, 'terminado', tr('lz.haAcabado'))
    else {
      const dijo = limpiarTexto(a.sinClave(a.stderr.trim().split('\n').slice(-3).join(' ')), 400).texto
      this.emitir(a, { tipo: 'agente.error', codigo: 'murio', texto: tr('lz.paradoSolo', { codigo: String(codigo ?? senal), dijo: dijo ? `: ${dijo}` : '.' }) })
      this.terminar(a, 'muerto', tr('lz.seParoSolo', { retoma }))
    }
  }

  private terminar(a: Agente, estado: 'terminado' | 'parado' | 'muerto', motivo: string): void {
    this.cambiarEstado(a, estado, motivo)
    this.agentes.delete(a.id)
  }

  private cambiarEstado(a: Agente, estado: EstadoAgente, motivo: string | null): void {
    if (a.estado === estado && motivo === null) return
    a.estado = estado
    const f = this.historial.ficha(a.sesion)
    try {
      if (f) this.historial.guardarFicha({ ...f, estado, ultima: Date.now() })
    } catch (e) {
      console.error('launcher: the session record is not saved', e)
      this.avisarDisco(a)
    }
    this.emitir(a, { tipo: 'agente.estado', estado, motivo })
  }

  /**
   * Apunta el evento en el historial y lo entrega a la página. Si no se puede apuntar (I2), se entrega igual y se dice
   * una vez; con `exigirGuardado`, ni se entrega. Devuelve si quedó guardado.
   */
  private emitir(a: Agente, ev: EventoSuelto, exigirGuardado = false): boolean {
    let e: Evento
    let guardado = true
    try {
      e = this.historial.anadir({ ...ev, agente: a.id, sesion: a.sesion, t: Date.now() } as Omit<Evento, 'n'>) as Evento
    } catch (err) {
      if (!(err instanceof NoGuardado)) throw err
      if (!a.avisoDisco) console.error('launcher: the history is not saved', err.cause)
      if (exigirGuardado) return false
      e = err.evento
      guardado = false
    }
    for (const f of this.oyentes) {
      try {
        f(e)
      } catch (err) {
        console.error('launcher: an event listener failed', err)
      }
    }
    if (guardado) {
      a.avisoDisco = false
      if (a.vivo && !a.motivoParada && this.historial.lleno(a.sesion)) this.pararPorHistorial(a)
    } else this.avisarDisco(a)
    return guardado
  }

  private avisarDisco(a: Agente): void {
    if (a.avisoDisco) return
    a.avisoDisco = true
    this.emitir(a, { tipo: 'agente.error', codigo: 'disco', texto: tr('lz.noGuardaHistorial') })
    // Si tampoco cabe su cuenta de gasto, no sigue trabajando (H3): se mira ya, no al acabar la respuesta.
    if (a.vivo && !a.motivoParada) this.guardarCuenta(a)
  }

  /** Un proceso recién arrancado que no se queda (I2): fuera ya, sin eventos, y fuera del registro. */
  private deshacerArranque(a: Agente): void {
    const pid = a.proceso?.pid
    const inicio = a.inicio
    a.proceso = null
    a.vivo = false
    a.inicio = null
    // No llegó a recibir nada: no hay gasto que contar (en la ficha puede quedar `abierto` con la cuenta cerrada, que no suma).
    a.baseProceso = null
    a.abierta = false
    if (pid && inicio) {
      matarYa({ pid, inicio })
      try {
        this.registro.quitar(a.id)
      } catch (e) {
        console.error('launcher: it could not be removed from the registry', e)
      }
    }
    rmSync(a.carpeta, { recursive: true, force: true })
  }

  // ---------------------------------------------------------------- permisos (§2.3)

  private alConectarRelevo(s: Socket): void {
    this.conexiones.add(s)
    s.on('close', () => this.conexiones.delete(s))
    let buf = ''
    let leida = false
    s.setEncoding('utf8')
    s.on('error', () => undefined)
    s.on('data', (d: string) => {
      if (leida) return
      buf += d
      const i = buf.indexOf('\n')
      if (i < 0) {
        if (buf.length > 64 * 1024 * 1024) s.destroy()
        return
      }
      leida = true
      let m: { ficha?: unknown; args?: unknown; vigilar?: unknown }
      try {
        m = JSON.parse(buf.slice(0, i))
      } catch {
        s.destroy()
        return
      }
      const a = this.agentePorFicha(m.ficha)
      if (m.vigilar === true) {
        // La conexión con la que el relevo vigila que el lanzador vive (B2): queda abierta. De nadie conocido, se cierra
        // (y su relevo para a su agente).
        if (!a) s.destroy()
        else {
          a.vigias.add(s)
          s.write('\n')
          s.on('close', () => this.alCaerRelevo(a, s))
        }
        return
      }
      if (!a) {
        this.contestar(s, { behavior: 'deny', message: 'Permission request from an unknown sender.' })
        return
      }
      this.decidir(a, s, m.args)
    })
  }

  /**
   * Al arrancar el proceso: sin su relevo conectado no se le vigila ni puede pedir permiso, y sin TALOS no puede medir
   * ni dejar recibos (§6): en los dos casos no trabaja.
   */
  private comprobarInicio(a: Agente, mcp: { nombre: string; estado: string }[]): void {
    const conectado = (nombre: string) => mcp.some((m) => m.nombre === nombre && m.estado === 'connected')
    if (!conectado(SERVIDOR_PERMISOS)) {
      this.emitir(a, { tipo: 'agente.error', codigo: 'relevo', texto: tr('lz.relevoNoArranca') })
    } else if (!conectado(SERVIDOR_TALOS)) {
      this.emitir(a, { tipo: 'agente.error', codigo: 'sin_talos', texto: tr('lz.sinTalosArranque') })
    } else return
    void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping at start', e))
  }

  /**
   * El `talos-mcp` de este agente (lo arranca Claude Code con `--root <proyecto>`) tiene que vivir mientras vive el
   * agente: si muere a mitad, el agente se para y se dice (§6). Se busca entre los descendientes hasta verlo; después
   * basta mirar su pid con su hora de arranque.
   */
  private vigilarTalos(a: Agente, hijo: ChildProcess): void {
    let visto: { pid: number; inicio: string } | null = null
    let falta = false
    const reloj = setInterval(() => {
      if (a.proceso !== hijo || !a.vivo) {
        clearInterval(reloj)
        return
      }
      if (visto && leerInicioProceso(visto.pid) === visto.inicio) return
      if (visto) {
        // Puede que sea el agente el que se va (cierra antes a los suyos): se da una vuelta más para ver su salida.
        if (!falta) {
          falta = true
          return
        }
        clearInterval(reloj)
        if (a.motivoParada) return
        this.emitir(a, { tipo: 'agente.error', codigo: 'sin_talos', texto: tr('lz.talosParado') })
        void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping without TALOS', e))
        return
      }
      for (const p of descendientes(hijo.pid!)) {
        const l = lineaDeOrdenes(p)
        const i = l.indexOf('--root')
        const inicio = leerInicioProceso(p)
        if (i >= 0 && l[i + 1] === a.proyecto && inicio) {
          visto = { pid: p, inicio }
          break
        }
      }
    }, 500)
    reloj.unref()
  }

  /**
   * Se ha ido la vigilancia de un relevo. Si al segundo el agente sigue vivo sin ninguna (el relevo murió, no el
   * agente), nadie le vigila y no puede pedir permiso: se para y se dice.
   */
  private alCaerRelevo(a: Agente, s: Socket): void {
    a.vigias.delete(s)
    const proceso = a.proceso
    setTimeout(() => {
      if (!a.vivo || a.saliendo || a.proceso !== proceso || a.motivoParada || a.vigias.size > 0) return
      this.emitir(a, { tipo: 'agente.error', codigo: 'relevo', texto: tr('lz.relevoParado') })
      void this.pararProceso(a, 'fallo').catch((e) => console.error('launcher: stopping without the relay', e))
    }, 1000).unref()
  }

  private agentePorFicha(f: unknown): Agente | null {
    if (typeof f !== 'string' || !/^[0-9a-f]{64}$/.test(f)) return null
    const b = Buffer.from(f)
    for (const a of this.agentes.values()) {
      if (a.vivo && a.ficha.length === 64 && timingSafeEqual(Buffer.from(a.ficha), b)) return a
    }
    return null
  }

  private contestar(s: Socket, resultado: Record<string, unknown>): void {
    if (!s.destroyed) s.end(`${JSON.stringify({ resultado })}\n`)
  }

  /** La respuesta a un permiso por donde llegó: el socket del relevo (Claude Code) o la entrada del motor, sin `recordar`. */
  private contestarVia(a: Agente, via: { socket: Socket | null; motorId: string | null }, r: Record<string, unknown>): void {
    if (via.socket) this.contestar(via.socket, r)
    else if (via.motorId !== null) this.escribirAlMotor(a, lineaPermiso(via.motorId, r.behavior === 'allow', typeof r.message === 'string' ? r.message : undefined, false))
  }

  /**
   * Antes de preguntar a la persona: lo que es de la propia herramienta de permisos o va fuera del proyecto y del
   * estado se niega solo; lo que la persona dijo «recordar en esta sesión» pasa. Lo demás espera la respuesta, sin
   * plazo: nada se aprueba solo.
   */
  private decidir(a: Agente, s: Socket, args: unknown): void {
    const objeto = (v: unknown) => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
    const o = objeto(args)
    const herramienta = typeof o?.tool_name === 'string' && o.tool_name.length <= 200 ? o.tool_name : null
    const e = objeto(o?.input)
    if (!herramienta || !e) {
      this.contestar(s, { behavior: 'deny', message: 'Malformed permission request.' })
      return
    }
    this.decidirComun(a, { socket: s, motorId: null }, herramienta, e, null)
  }

  /**
   * Un permiso que pide el motor de TALOS. Su entrada llega como texto JSON: entera se lee y pasa por las mismas reglas; recortada
   * no se puede mirar, así que solo se puede denegar (como con Claude Code). Lo que el motor recordaría, lo recuerda el lanzador:
   * al motor siempre se le contesta sin `recordar`, para que estas reglas valgan también la segunda vez.
   */
  private decidirMotor(a: Agente, p: { peticion: string; herramienta: string; entrada: string; recortada: boolean }): void {
    const via = { socket: null, motorId: p.peticion }
    if (p.recortada) {
      this.decidirComun(a, via, p.herramienta, {}, limpiarTexto(p.entrada, MAX.entradaPermiso).texto)
      return
    }
    let e: Record<string, unknown> | null = null
    try {
      const v: unknown = JSON.parse(p.entrada)
      e = v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
    } catch {
      e = null
    }
    if (!e) {
      this.contestarVia(a, via, { behavior: 'deny', message: 'Malformed permission request.' })
      return
    }
    this.decidirComun(a, via, p.herramienta, e, null)
  }

  /**
   * Lo común a los dos programas. `recortadaDada`: el motor ya la dio recortada (ese es el texto que se enseña; solo se puede denegar).
   */
  private decidirComun(a: Agente, via: { socket: Socket | null; motorId: string | null }, herramienta: string, e: Record<string, unknown>, recortadaDada: string | null): void {
    const contestar = (r: Record<string, unknown>) => this.contestarVia(a, via, r)
    if (a.motivoParada) {
      contestar({ behavior: 'deny', message: 'The agent is stopping.' })
      return
    }
    if (herramienta === HERRAMIENTA_PERMISOS || herramienta.startsWith(`mcp__${SERVIDOR_PERMISOS}__`)) {
      contestar({ behavior: 'deny', message: 'That tool belongs to the app; it cannot be used.' })
      return
    }
    const raices = [a.proyecto, ...(a.estadoCarpeta ? [a.estadoCarpeta] : [])]
    for (const k of CAMPOS_DE_RUTA) {
      const v = e[k]
      if (typeof v === 'string' && !dentroDe(v, raices, a.proyecto)) {
        contestar({ behavior: 'deny', message: 'Outside the project folder: not allowed.' })
        return
      }
      // La carpeta de estado se lee y no se escribe: ahí están los trabajos y los recibos de TALOS (D-161).
      if (typeof v === 'string' && a.estadoCarpeta && ESCRIBEN.has(herramienta) && dentroDe(v, [a.estadoCarpeta], a.proyecto)) {
        contestar({ behavior: 'deny', message: 'The TALOS state folder is read, not written: only the TALOS commands change it.' })
        return
      }
    }
    const { texto, recortada } = recortadaDada !== null ? { texto: recortadaDada, recortada: true } : entradaFiel(e)
    // Lo recordado no vale para una orden que nombra a `claude` (lo que gastara iría fuera del tope) o la carpeta de estado, ni
    // para lo que no se puede enseñar entero: se pregunta.
    const orden = TERMINAL.has(herramienta) ? (typeof e.command === 'string' ? e.command : typeof e.orden === 'string' ? e.orden : null) : null
    const otroClaude = orden !== null && /\bclaude\b/i.test(orden)
    const nombraElEstado = orden !== null && this.nombraElEstado(a, orden)
    if (a.recordadas.has(herramienta) && herramienta !== 'AskUserQuestion' && !otroClaude && !nombraElEstado && !recortada) {
      contestar({ behavior: 'allow' })
      return
    }
    if (a.pendientes.size >= MAX_PENDIENTES) {
      contestar({ behavior: 'deny', message: 'Too many unanswered permission requests from this agent: no more are asked until those are answered.' })
      return
    }
    const peticion = randomUUID()
    const pregunta = herramienta === 'AskUserQuestion' && via.socket !== null
    const p: Pendiente = { peticion, socket: via.socket, motorId: via.motorId, herramienta, entrada: e, pregunta, texto, recortada }
    a.pendientes.set(peticion, p)
    via.socket?.on('close', () => {
      if (a.pendientes.get(peticion) !== p) return
      a.pendientes.delete(peticion)
      this.emitir(a, { tipo: 'permiso.retirado', peticion, motivo: tr('lz.noEsperaRespuesta') })
      if (a.pendientes.size === 0 && a.estado === 'espera_permiso') this.cambiarEstado(a, 'trabajando', null)
    })
    if (pregunta) {
      const qs = Array.isArray(e.questions) ? e.questions.slice(0, 20) : []
      this.emitir(a, {
        tipo: 'pregunta.pedida', peticion,
        preguntas: qs.map((q) => {
          const x = q !== null && typeof q === 'object' ? (q as Record<string, unknown>) : {}
          const opciones = Array.isArray(x.options) ? x.options.slice(0, 20).map((op) => limpiarTexto(String((op as { label?: unknown })?.label ?? ''), 200).texto) : []
          return { pregunta: limpiarTexto(String(x.question ?? ''), 1000).texto, opciones, varias: x.multiSelect === true }
        }),
      })
    } else this.emitir(a, { tipo: 'permiso.pedido', peticion, herramienta: limpiarTexto(herramienta, 200).texto, entrada: texto, recortada })
    if (a.estado !== 'espera_permiso') this.cambiarEstado(a, 'espera_permiso', null)
  }

  /** ¿La orden escribe a la vista la carpeta de estado? Como con `claude`, es para que la persona lo vea, no una defensa. */
  private nombraElEstado(a: Agente, orden: string): boolean {
    return /TALOS_STATE|\.local\/state/.test(orden) || (a.estadoCarpeta !== null && orden.includes(a.estadoCarpeta))
  }

  private buscarPendiente(peticion: string): { a: Agente; p: Pendiente } {
    for (const a of this.agentes.values()) {
      const p = a.pendientes.get(peticion)
      if (p) return { a, p }
    }
    return fallo('no_existe', tr('lz.noPendiente'))
  }

  private quitarPendiente(a: Agente, p: Pendiente, motivo: string): void {
    a.pendientes.delete(p.peticion)
    this.emitir(a, { tipo: 'permiso.retirado', peticion: p.peticion, motivo })
    if (a.pendientes.size === 0 && a.estado === 'espera_permiso') this.cambiarEstado(a, 'trabajando', null)
  }

  private responderPermiso(peticion: string, si: boolean, motivo: string | undefined, recordar: boolean): null {
    const { a, p } = this.buscarPendiente(peticion)
    if (p.pregunta) fallo('mensaje_no_valido', tr('lz.esPregunta'))
    if (si) {
      if (p.recortada) fallo('mensaje_no_valido', tr('lz.noEntera'))
      if (recordar) a.recordadas.add(p.herramienta)
      this.contestarVia(a, p, { behavior: 'allow' })
      this.quitarPendiente(a, p, tr(recordar ? 'lz.siRecordado' : 'lz.si'))
    } else {
      this.contestarVia(a, p, { behavior: 'deny', message: motivo && motivo.trim() !== '' ? motivo : 'The person said no.' })
      this.quitarPendiente(a, p, tr('lz.no'))
    }
    return null
  }

  private responderPregunta(peticion: string, respuesta: Record<string, string>): null {
    const { a, p } = this.buscarPendiente(peticion)
    if (!p.pregunta) fallo('mensaje_no_valido', tr('lz.esPermiso'))
    this.contestarVia(a, p, { behavior: 'allow', updatedInput: { questions: p.entrada.questions ?? [], answers: { ...respuesta } } })
    this.quitarPendiente(a, p, tr('lz.contestada'))
    return null
  }
}
