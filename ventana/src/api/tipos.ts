// Lo que la página usa de las respuestas del servidor `talos-ventana` (contrato ventana-api-v1, §4), ya comprobado
// y normalizado por `validar.ts`. Nada de esto se lee directamente del JSON: lo que llega del servicio pasa siempre
// por la puerta de `validar.ts`, y lo que no tiene la forma del contrato se queda fuera con el campo que falla.
// Los campos «del fichero, tal cual» que pueden faltar o venir de otro tipo (§7.1) son `null` aquí.

import type { Colocacion, Vec3 } from '../dominio/colocacion.ts'

export interface Salud {
  version: string | null
  proyecto: { nombre: string | null; carpeta: string | null }
  /** null sin carpeta de estado (sin ella nada se contrasta con el original). */
  estado: { carpeta: string | null } | null
}

export interface Aviso {
  codigo: string
  ruta: string | null
  texto: string
}

export interface ConjuntoEnLista {
  id: string
  /** El campo `nombre` del conjunto, o null si no lo trae (se enseña el id). */
  nombre: string | null
}

export interface Proyecto {
  nombre: string | null
  carpeta: string | null
  conjuntos: ConjuntoEnLista[]
  avisos: Aviso[]
  /** Entradas de la respuesta que no se entienden, con el campo que falla («conjuntos[2].id»). */
  raros: string[]
}

export type MallaDePieza =
  | { disponible: true; id: string; origen: string; triangulos: number | null }
  | { disponible: false; motivo: string; texto: string }

export interface PiezaServida {
  /** null si el conjunto no le da un identificador de texto (A2). */
  id: string | null
  /** Posición en `conjunto.piezas[]` (el servidor sigue ese orden). */
  indice: number
  solido: { ruta: string | null; tipo: string }
  malla: MallaDePieza
}

export interface PiezaDelConjunto {
  id: string | null
  solido: string | null
  /** La colocación si es válida; si no, null y `motivoColocacion` dice por qué. */
  colocacion: Colocacion | null
  motivoColocacion: string | null
}

export interface ComponenteDelConjunto {
  id: string | null
  ficha: string | null
  colocacion: Colocacion | null
  motivoColocacion: string | null
}

export interface UnionDelConjunto {
  id: string | null
  tipo: string | null
  /** Lo que une (ids); null si no viene como lista de textos. */
  une: string[] | null
  designacion: string | null
  posicion_mm: unknown
  eje: unknown
}

/** Un peso que lleva el conjunto y que no es un cuerpo (lo que levanta). El id puede repetirse. */
export interface CargaDelConjunto {
  id: string | null
  /** null si no es un número de gramos. */
  masa_g: number | null
}

/** El fichero del conjunto (§4.3 `conjunto`), con lo que la página usa comprobado. */
export interface ConjuntoLeido {
  nombre: string | null
  gravedad: Vec3 | null
  piezas: PiezaDelConjunto[]
  componentes: ComponenteDelConjunto[]
  uniones: UnionDelConjunto[]
  cargas: CargaDelConjunto[]
  /** Tal cual: lo comprueba `motivoSinDespiece` antes de usarlo. */
  montaje: unknown
  /** Partes del fichero que no se entienden («piezas[3].colocacion»…). */
  raros: string[]
  /** Cuáles de `piezas`, `componentes`, `uniones` y `cargas` vienen y no son una lista (no se cuentan como 0: se dice). */
  listasRaras: string[]
}

export type FichaServida = { ficha: unknown } | { error: { codigo: string; texto: string } }

export interface ConjuntoServido {
  id: string
  ruta: string | null
  conjunto: ConjuntoLeido
  piezas: PiezaServida[]
  /** Por la ruta de la ficha tal como está en el conjunto. Un Map: las claves vienen de fuera. */
  fichas: Map<string, FichaServida>
  avisos: Aviso[]
  raros: string[]
}

export type Sobre = { tipo: 'conjunto' } | { tipo: 'pieza'; pieza: string }

export interface EntradaResumen {
  papel: string | null
  ruta: string | null
  sha256_hoy: string | null
  al_dia: boolean
}

export interface ReciboResumen {
  id: string
  ruta: string
  orden: string | null
  version_orden: string | null
  version_hoy: string | null
  veredicto: string | null
  codigo: string | null
  mensaje: string | null
  completo: boolean | null
  /** `contexto.generado` tal cual (ISO 8601 con zona) o null si falta. */
  generado: string | null
  segundos: number | null
  sobre: Sobre
  entradas: EntradaResumen[]
  al_dia: boolean
  cotejo: string
  /** null si el recibo no lo trae o no es una lista de textos. */
  no_cubre: string[] | null
}

/** Una fila de §4.4 que no tiene la forma del contrato: no se enseña como resultado, se dice qué campo falla. */
export interface ReciboRaro {
  indice: number
  ruta: string | null
  campo: string
}

export interface Falta {
  orden: string
  sobre: Sobre
}

export interface Recibos {
  recibos: ReciboResumen[]
  raros: ReciboRaro[]
  faltan: Falta[]
}

export interface Umbral {
  clave: string
  valor: unknown
  unidad: string | null
  origen: string | null
  detalle: string | null
}

/** Un fichero de datos de una simulación, que baja por §9.4 con su huella. */
export interface DatosRef {
  id: string
  bytes: number
}

export interface MallaSimulacion {
  /** «pieza»: en el sistema del sólido de la pieza (se le aplica su colocación); «conjunto»: ya colocada. */
  sistema: 'pieza' | 'conjunto'
  n_vertices: number
  n_triangulos: number
  vertices: DatosRef
  triangulos: DatosRef
}

export interface CampoSimulacion {
  id: string
  nombre: string
  unidad: string
  componentes: 1 | 3
  /** Del módulo, tal como los dio quien simuló. */
  min: number
  max: number
  /** Donde quien simuló propone cortar la escala de colores, o null. */
  tope_escala: number | null
  datos: DatosRef
}

/** Un número de quien simuló, tal cual (§7.1: lo que falta es null; `valor` con el tipo que traiga). */
export interface NumeroSimulacion {
  nombre: string | null
  valor: unknown
  unidad: string | null
  nota: string | null
}

export interface ProgramaSimulacion {
  nombre: string | null
  version: string | null
  licencia: string | null
}

/** Una simulación ya hecha (§9.3). No es un resultado de prueba: nunca va en verde. */
export interface Simulacion {
  id: string
  tipo: string
  titulo: string
  pieza: string | null
  generado: string | null
  /** true si la pieza no ha cambiado desde la simulación; false si ha cambiado; null si no nombra pieza. */
  al_dia: boolean | null
  programas: ProgramaSimulacion[] | null
  supuestos: string[]
  no_cubre: string[]
  comprobacion: { texto: string | null; error_pct: number | null } | null
  numeros: NumeroSimulacion[] | null
  malla: MallaSimulacion | null
  campos: CampoSimulacion[]
  imagenes: { titulo: string; datos: DatosRef }[]
  /** Cómo la enseñó quien simuló (§9.8), o null si no lo dice. */
  presentacion: PresentacionSimulacion | null
  cargas: CargaAplicada[]
  apoyos: ApoyoSimulacion[]
}

/** §9.8: lo que enseñó quien simuló, para verlo «tal cual». Vectores en el sistema de la malla. */
export interface PresentacionSimulacion {
  /** Id del campo que se pinta. */
  campo: string
  deformada: { campo: string; factor: number; contorno_sin_deformar: boolean } | null
  vista: { desde: [number, number, number]; arriba: [number, number, number] }
  aristas: boolean
  luces: boolean
  /**
   * Si quien simuló deja cambiar la fuerza sin recalcular (F1), tal cual llega: `{lineal: true, min, max}` en la unidad
   * de la carga. La lee `dominio/reescalado.ts`; mal formada no aparta la simulación. Sin ella, no está.
   */
  reescalar_carga?: unknown
}

/** §9.8: una carga que se dibuja (flecha en su punto); en el sistema y la unidad de la malla. */
export interface CargaAplicada {
  tipo: 'fuerza'
  punto: [number, number, number]
  vector: [number, number, number]
  unidad: string
  texto: string
}

/** §9.8: un apoyo que se dibuja: los vértices marcados (fichero de n_vertices bytes, 0 o 1). */
export interface ApoyoSimulacion {
  tipo: string
  vertices: DatosRef
  texto: string
}

/** Una simulación de la lista que no tiene la forma del contrato: no se abre, se dice qué campo falla. */
export interface SimulacionRara {
  indice: number
  id: string | null
  campo: string
}

export interface Simulaciones {
  conjunto: string
  simulaciones: Simulacion[]
  raras: SimulacionRara[]
  /** Las que el servicio no pudo leer, con el motivo en llano. */
  avisos: Aviso[]
}

/** Lo que el panel del resultado usa del recibo entero (§4.5). */
export interface ReciboEntero {
  id: string
  al_dia: boolean | null
  cotejo: string | null
  que_si_funcionaria: string | null
  medido_sobre: string | null
  umbrales: Umbral[] | null
  herramientas: { nombre: string; version: string }[] | null
  datos: unknown
  raros: string[]
}
