// Lo que la página y el lanzador de agentes se dicen (contrato `ventana-agentes-v3`, §4 y §5). El lanzador vive en el
// proceso principal de Electron (`electron/lanzador/`); la página solo manda estas peticiones y recibe estos eventos
// por el puente (`window.talosAgentes`). La página no elige carpeta, ejecutable, entorno, servidores MCP ni hooks
// fuera del catálogo, ni el modo que salta los permisos: esos campos no existen, y uno que no esté aquí hace que el
// lanzador conteste `mensaje_no_valido`.

/** `sin_motor`: falta el motor de TALOS o `bwrap` en este equipo (MOTOR.md §4); el texto dice qué instalar. `clave_no_vale` y `sin_almacen`: solo `cuenta.guardar` con proveedor (el proveedor rechaza la clave o no se pudo comprobar; el equipo no tiene almacén seguro). */
export type CodigoError = 'mensaje_no_valido' | 'no_existe' | 'tope' | 'sin_sesion' | 'sin_claude' | 'sin_motor' | 'sin_talos' | 'ocupado' | 'interno' | 'clave_no_vale' | 'sin_almacen'

export type Esfuerzo = 'low' | 'medium' | 'high' | 'xhigh' | 'max'
export type Funcion = 'diseñar' | 'revisar' | 'probar' | 'planificar' | 'investigar'
/** `normal`: §2.3 tal cual. `estricto`: además no escribe ni usa la terminal (solo lee y llama a TALOS). */
export type NivelPermisos = 'normal' | 'estricto'

/**
 * Una foto del mensaje: PNG, JPEG o WebP (el lanzador mira sus primeros bytes), hasta 5 MiB; como mucho 8. `comentario`: lo
 * que la persona dice de esa foto; al agente le llega pegado a ella.
 */
export interface Foto {
  tipo: 'image/png' | 'image/jpeg' | 'image/webp'
  datos: Uint8Array
  comentario?: string
}

/** Una foto ya mandada: dónde quedó en el proyecto y la huella (SHA-256) de lo que se mandó. */
export interface FotoGuardada {
  ruta: string
  tipo: Foto['tipo']
  comentario: string
  huella: string
}

/** Lo que contesta `foto.leer`: la que se mandó, o que ya no está en su sitio o ha cambiado desde entonces. */
export type FotoDelHistorial = { tipo: Foto['tipo']; datos: Uint8Array } | { falta: 'no_esta' | 'cambiada' }

/** El agente a medida (§6). Lo que viene «del catálogo» se da por su `id` de `catalogo.listar`. */
export interface Perfil {
  nombre: string
  /** Una de la lista o texto propio. */
  funcion: Funcion | { propia: string }
  como_actua: string
  instrucciones_fijas: string[]
  skills: string[]
  hooks: string[]
  /** Siempre lleva `talos`; no hay otros en el catálogo todavía. */
  mcp: string[]
  permisos: NivelPermisos
  modelo?: string
  esfuerzo?: Esfuerzo
}

export interface Topes {
  /** Vueltas (llamadas al modelo) por agente, sumando todas sus respuestas (§2.5); el lanzador no deja pasar de su máximo. */
  vueltas?: number
  /** Gasto estimado por agente, en USD (estimación del programa, no la factura). */
  gasto_usd?: number
}

/** `preparar` (en `agente.lanzar`): es un encargo nuevo; antes se ponen en el proyecto la habilidad de TALOS y su plantilla, sin pisar nada. */
export type Peticion =
  | { id: string; tipo: 'agente.lanzar'; cuenta: string; perfil: string | Perfil; encargo: string; fotos?: Foto[]; modelo?: string; esfuerzo?: Esfuerzo; topes?: Topes; preparar?: boolean }
  | { id: string; tipo: 'agente.mensaje'; agente: string; texto: string; fotos?: Foto[] }
  | { id: string; tipo: 'agente.parar'; agente: string }
  | { id: string; tipo: 'agente.cerrar'; agente: string }
  | { id: string; tipo: 'agente.retomar'; sesion: string; cuenta: string }
  | { id: string; tipo: 'agentes.listar' }
  | { id: string; tipo: 'sesion.historial'; sesion: string; desde: number }
  /** La foto número `foto` (desde 1) del `persona.mensaje` número `n` de esa sesión. La página no da rutas. */
  | { id: string; tipo: 'foto.leer'; sesion: string; n: number; foto: number }
  | { id: string; tipo: 'permiso.responder'; peticion: string; decision: 'si' | 'no'; motivo?: string; recordar_en_sesion?: boolean }
  | { id: string; tipo: 'pregunta.responder'; peticion: string; respuesta: Record<string, string> }
  | { id: string; tipo: 'cuentas.listar' }
  | { id: string; tipo: 'cuenta.estado'; cuenta: string }
  | { id: string; tipo: 'cuenta.uso'; cuenta: string }
  /** Sin `proveedor`, la de antes: una clave de Anthropic, sin comprobar. Con `proveedor` (MOTOR.md §1): se comprueba antes de guardar. */
  | { id: string; tipo: 'cuenta.guardar'; nombre: string; clave_api: string }
  | { id: string; tipo: 'cuenta.guardar'; nombre: string; proveedor: string; modelo: string; clave?: string; opciones?: OpcionesCuenta }
  /** La lista fija de proveedores, sin nada secreto. */
  | { id: string; tipo: 'proveedores.listar' }
  /** La llamada barata del proveedor, con plazo de 10 s. No guarda nada. */
  | { id: string; tipo: 'cuenta.comprobar'; proveedor: string; clave?: string; opciones?: OpcionesCuenta }
  /** Lo instalado en Ollama o LM Studio, por su API del equipo. `clave`: solo LM Studio con «Require Authentication». */
  | { id: string; tipo: 'modelos.locales'; proveedor: 'ollama' | 'lmstudio'; clave?: string; opciones?: OpcionesCuenta }
  /** The graphics and main memory of this computer, read once per session. It takes nothing from the page. */
  | { id: string; tipo: 'equipo.memoria' }
  | { id: string; tipo: 'cuenta.borrar'; cuenta: string }
  | { id: string; tipo: 'catalogo.listar' }
  | { id: string; tipo: 'perfiles.listar' }
  | { id: string; tipo: 'perfil.guardar'; perfil: Perfil }
  | { id: string; tipo: 'perfil.borrar'; nombre: string }
  /** «Usar TALOS desde tu agente» (D-247): cómo arranca otro programa `talos-mcp` para el proyecto abierto. No va al lanzador: la
   * contesta el proceso principal con `{ orden, args, env, proyecto }`, o `no_existe` (sin proyecto) / `sin_talos`. */
  | { id: string; tipo: 'talos.conexion' }

export type TipoPeticion = Peticion['tipo']

// ---------------------------------------------------------------- cuentas de proveedores (MOTOR.md §1 y §2)

/**
 * Lo que una cuenta lleva además de la clave, según los `campos` de su proveedor: `acceso` (región o plan, de su lista),
 * `espacio` (el identificador del espacio de trabajo de Alibaba), `url` (solo `compatible`, o otro puerto de Ollama o LM Studio)
 * y `protocolo` (solo `compatible`).
 */
export interface OpcionesCuenta { acceso?: string; espacio?: string; url?: string; protocolo?: 'anthropic' | 'openai' }

export type CampoProveedor = 'clave' | 'clave_opcional' | 'acceso' | 'espacio' | 'url' | 'url_local' | 'protocolo'

/** Un proveedor de `proveedores.listar`. `sin_probar`: nada de lo que dice se ha probado con una clave de verdad. */
export interface ProveedorDeLista {
  id: string
  nombre: string
  grupo: 'nube' | 'equipo' | 'otro'
  protocolo: 'anthropic' | 'openai' | null
  campos: CampoProveedor[]
  /** `espacio`: ese acceso lleva el identificador del espacio de trabajo (`opciones.espacio`) dentro de su dirección. */
  accesos: { id: string; nombre: string; nota?: string; se_comprueba: boolean; espacio: boolean }[]
  modelos: { id: string; contexto: number | null; imagenes: boolean | null; precio_usd_mtok: { entrada: number | null; salida: number | null; cache_leida: number | null }; nota?: string }[]
  /** Dónde se trata lo que mandas y si entrenan con ello, según su documentación. */
  datos: string
  aviso?: string
  /** Si tiene una llamada que compruebe la clave sin gastar. */
  se_comprueba: boolean
  sin_probar: boolean
  fuente: string
}

export interface SaldoCuenta { moneda: string; cantidad: number; que: 'saldo' | 'limite_de_la_clave' }

/** `cuenta.comprobar`. `vale` null: no se ha podido saber; `motivo` dice por qué (`sin_llamada`: ese proveedor no tiene forma de comprobar sin gastar). */
export interface ComprobacionCuenta {
  vale: boolean | null
  texto: string
  motivo?: 'sin_llamada' | 'no_contesta' | 'raro'
  modelos?: string[]
  saldo?: SaldoCuenta[]
  /** La clave vale, pero no queda saldo (o límite) para gastar. */
  sin_saldo?: true
}

/** Una cuenta de `cuentas.listar`. `para_lanzar` falso: la sesión de Claude Code, que el motor de TALOS no puede usar, o una que no sirve (sin su clave, de un proveedor que ya no está); `nota` dice por qué. */
export interface CuentaDeLista {
  id: string
  nombre: string
  tipo: 'suscripcion' | 'clave_api' | 'proveedor'
  proveedor: string | null
  modelo: string | null
  para_lanzar: boolean
  comprobada: boolean | null
  nota?: string
}

/**
 * Un modelo de `modelos.locales`. `en_equipo` falso: corre en otro sitio (los «cloud» de Ollama). `contexto`: the window it will be
 * served with, not loaded (only Ollama says it); `contexto_maximo`: the most the model takes, which is not the one it is served with.
 * `imagenes`: whether it sees images, according to the program; null, it does not say.
 */
export interface ModeloLocal {
  id: string
  en_equipo: boolean
  contexto: number | null
  contexto_cargado: number | null
  contexto_maximo: number | null
  imagenes: boolean | null
  tamano_bytes: number | null
  parametros: string | null
  cuantizacion: string | null
  aviso: string | null
}

export interface ModelosLocales { en_marcha: boolean; texto: string; modelos: ModeloLocal[] }

/** `equipo.memoria`. null: it is not known. `graficas` empty: it was looked at and there is none. */
export interface MemoriaEquipo { ram_bytes: number | null; graficas: { nombre: string; memoria_bytes: number }[] | null }

export type Respuesta = { id: string | null; ok: true; dato: unknown } | { id: string | null; ok: false; error: { codigo: CodigoError; texto: string } }

export type EstadoAgente = 'arrancando' | 'trabajando' | 'espera_permiso' | 'espera_mensaje' | 'terminado' | 'parado' | 'muerto'

interface Base {
  agente: string
  sesion: string
  /** Número del evento dentro de su sesión: 1, 2, 3… sin huecos, también al retomar. */
  n: number
  /** Hora del lanzador (ms desde 1970). */
  t: number
}

/** Todo texto que viene del agente llega como texto llano (nunca HTML ni código para ejecutar) y recortado. */
export type Evento = Base & (
  | { tipo: 'agente.inicio'; modelo: string; herramientas: string[]; mcp: { nombre: string; estado: string }[]; skills: string[] }
  /**
   * Lo que la persona mandó (el encargo o un mensaje), para que el historial tenga las dos voces. `adjuntas`: cada foto con su
   * comentario; falta en lo que se mandó antes de la v3.
   */
  | { tipo: 'persona.mensaje'; texto: string; fotos: number; adjuntas?: FotoGuardada[] }
  | { tipo: 'agente.texto_parcial'; texto: string }
  | { tipo: 'agente.texto'; texto: string }
  | { tipo: 'agente.usa_herramienta'; id: string; nombre: string; entrada: string }
  | { tipo: 'agente.resultado'; id: string; error: boolean; contenido: string; recortado: boolean }
  /**
   * `entrada`: el JSON entero de lo que pide, en texto llano, con lo que no se ve escrito con su código (`\u009b`); leerlo
   * como JSON da exactamente lo que se ejecutaría. `recortada`: es demasiado grande y falta el final; solo se puede denegar.
   */
  | { tipo: 'permiso.pedido'; peticion: string; herramienta: string; entrada: string; recortada: boolean }
  | { tipo: 'permiso.retirado'; peticion: string; motivo: string }
  | { tipo: 'pregunta.pedida'; peticion: string; preguntas: { pregunta: string; opciones: string[]; varias: boolean }[] }
  /**
   * `coste_estimado_usd`: lo gastado por la sesión entera hasta aquí (no solo esta respuesta). Con el motor de TALOS, `coste_de` dice de
   * dónde sale (`precio_de_la_lista`, `proveedor` o `desconocido`: entonces es null y el tope de gasto no vale); falta con Claude Code.
   */
  | { tipo: 'agente.fin_respuesta'; como: string; coste_estimado_usd: number | null; coste_de?: 'precio_de_la_lista' | 'proveedor' | 'desconocido'; tokens: { entrada: number; salida: number; cache_leida: number; cache_creada: number } | null; negados: string[] }
  | { tipo: 'agente.contexto'; usado: number; maximo: number | null }
  | { tipo: 'agente.estado'; estado: EstadoAgente; motivo: string | null }
  | { tipo: 'agente.error'; codigo: string; texto: string }
  | { tipo: 'cuenta.limite'; cuenta: string; utilizacion: number | null; se_reinicia: number | null; ventana: string | null; estado: string | null }
)

export type TipoEvento = Evento['tipo']

/** Lo que el preload da a la página: un canal para peticiones y otro para eventos. Nada más. */
export interface PuenteAgentes {
  pedir(p: Peticion): Promise<Respuesta>
  /** Devuelve la función que deja de escuchar. */
  alEvento(f: (e: Evento) => void): () => void
}

declare global {
  interface Window {
    talosAgentes?: PuenteAgentes
  }
}
