// El visor 3D de la ventana (three.js, WebGL). Dibuja solo cuando algo cambia (cámara, corte, despiece, elección):
// en reposo no gasta. Unidades: milímetros, en el sistema del conjunto.
//
// Piezas: su malla (STL) con la colocación del conjunto. Componentes: las formas de su ficha. Tornillos: un cilindro
// por designación. Elegir: por color de identidad en un 1×1 fuera de pantalla (no depende del número de triángulos).
// Corte: un plano por eje con la sección tapada por plantilla (stencil), una tapa por cuerpo.

import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import type { MallaLeida } from '../dominio/stl.ts'
import type { Primitiva } from '../dominio/formas.ts'
import { matrizColocacion, type Colocacion, type Vec3 } from '../dominio/colocacion.ts'
import { deformar, escalaCotejada, flechaDeCarga, indicesDeColor, ladoMayor, textoDeCarga, type Escala, type SimulacionArmada } from '../dominio/simulacion.ts'
import type { CargaAplicada, PresentacionSimulacion } from '../api/tipos.ts'
import { TURBO_SRGB } from '../dominio/turbo.ts'
import { numero, t as tr } from '../idioma/idioma.ts'

export type TipoCuerpo = 'pieza' | 'componente' | 'tornillo'
export type Vista = 'frente' | 'lado' | 'planta' | 'iso'
export type Eje = 'x' | 'y' | 'z'

export interface EntradaVisor {
  /** Identifica el conjunto: si es el mismo que el anterior, se conserva la cámara. */
  clave: string
  gravedad?: Vec3 | null
  piezas: { id: string; malla: MallaLeida; colocacion: Colocacion }[]
  componentes: { id: string; colocacion: Colocacion; primitivas: Primitiva[] }[]
  tornillos: { id: string; primitiva: Primitiva }[]
}

export interface Corte {
  eje: Eje
  /** 0 = en el mínimo de la caja del conjunto, 1 = en el máximo. */
  fraccion: number
  invertir: boolean
}

/** Una simulación ya leída y comprobada (contrato §9) para pintar en lugar de su pieza. */
export interface EntradaSimulacion {
  id: string
  /** La pieza que sustituye (y en cuyo sitio va), o null. */
  pieza: string | null
  sistema: 'part' | 'assembly'
  /** La colocación de la pieza según el conjunto, por si su cuerpo no está dibujado. */
  colocacion: Colocacion | null
  armada: SimulacionArmada
  /**
   * Cómo la enseñó quien simuló (§9.8): se abre sola, con su vista, su campo, su deformada, sus luces y sus aristas.
   * Sin ella, en su sitio del conjunto y sin luces (§9.6).
   */
  presentacion?: PresentacionSimulacion | null
  /** Las cargas que se dibujan (flecha y valor), en el sistema de la malla. */
  cargas?: CargaAplicada[]
  /** Los apoyos al día, si han cambiado después de bajar `armada` (si no, los suyos). */
  apoyos?: Uint8Array[]
}

/** «sola»: la pieza simulada sola, en su sistema (§9.8); «conjunto»: en su sitio, con lo demás atenuado (§9.6). */
export type ModoSimulacion = 'sola' | 'conjunto'

export interface EstadoSimulacion {
  id: string
  campo: number
  /** Veces que se exagera la deformada, o null sin deformada. */
  exageracion: number | null
  verOriginal: boolean
  modo: ModoSimulacion
  /** Con las luces de quien simuló; sin ellas («color exacto»), el color de cada punto es el de la escala. */
  luces: boolean
  aristas: boolean
}

interface EstadoCamara {
  posicion: Vec3
  objetivo: Vec3
  near: number
  far: number
  arriba: Vec3
  /** Solo en el encuadre de la simulación: desde dónde se pidió (si no era la de su presentación). */
  vista?: { desde: Vec3; arriba: Vec3 }
}

interface Sim {
  e: EntradaSimulacion
  geo: THREE.BufferGeometry
  malla: THREE.Mesh
  /**
   * La forma sin deformar, en líneas finas (se enseña a petición). Se construye la primera vez que se enseña: con
   * millones de triángulos cuesta segundos y memoria (revisión E1p, M6).
   */
  original: THREE.LineSegments | null
  plantilla: THREE.Mesh[]
  tapa: THREE.Mesh
  /** Lleva la malla a su sitio: hijo del cuerpo de la pieza (sigue su colocación y el despiece) o de la raíz. */
  sujeto: THREE.Group
  campo: number
  /** La escala con que se pinta el campo (la que se ve en la página); null: la cotejada con lo que dice la simulación. */
  escala: Escala | null
  exageracion: number | null
  verOriginal: boolean
  camaraAntes: EstadoCamara
  modo: ModoSimulacion
  luces: boolean
  verAristas: boolean
  /** Las aristas de la malla (comparten los vértices de la malla: siguen a la deformada); se hacen al enseñarlas. */
  aristas: THREE.LineSegments | null
  /** Pares de vértices de cada arista, sin repetir (para las aristas y el contorno). */
  indiceAristas: Uint32Array | null
  /** La flecha de cada carga y los puntos de cada apoyo, en la forma sin deformar (como en las imágenes de E0). */
  flechas: THREE.Group | null
  puntos: THREE.Points[]
  /** El valor de cada carga, al lado de la mitad de su flecha (en el sistema de la malla). */
  etiquetas: { el: HTMLElement; donde: THREE.Vector3; carga: CargaAplicada }[]
  /** Materiales que llevan las luces (la malla y las flechas). */
  conLuces: THREE.ShaderMaterial[]
  /** La fuerza reescalada (F1): k = F′/F; 1, como se simuló. */
  k: number
  /** El k con que está deformada la malla ahora. */
  kDeformada: number
}

/**
 * Las luces de las imágenes de quien simuló (pyvista/VTK: el «light kit» de serie, leído de vtk 9.7.2 con
 * `vtkLightKit` y `Plotter.renderer.lights`): cinco luces que siguen a la cámara, en su sistema (x a la derecha, y
 * arriba, z hacia quien mira), cada una con su intensidad por su color. Material como el de pyvista: ambiente 0,
 * difusa 1, especular 0, y luz por las dos caras.
 */
const LUCES_VTK: [Vec3, number, Vec3][] = [
  [[0, 0, 1], 0.25, [1, 1, 1]],
  [[0.11162, 0.76604, 0.63302], 0.75, [1, 0.97255, 0.90196]],
  [[-0.04494, -0.96593, 0.25489], 0.25, [0.9098, 0.93333, 1]],
  [[0.93969, 0, -0.34202], 0.21429, [1, 1, 1]],
  [[-0.93969, 0, -0.34202], 0.21429, [1, 1, 1]],
]
/** Así encuadra pyvista (render.py): `reset_camera()` (ángulo de 30°, a R / sen 15°) y `camera.zoom(1.15)`. */
const MEDIO_ALTO_VTK = Math.tan(THREE.MathUtils.degToRad(30 / 1.15 / 2)) / Math.sin(THREE.MathUtils.degToRad(15))
const ASPECTO_VTK = 1400 / 1000
/** La flecha, en el magenta de pyvista; los apoyos, puntos a medias de 4 px y el contorno, con el tema (colorearMarcas). */
const MAGENTA: Vec3 = [1, 0, 1]

const VERTICE_SIM = `
#include <common>
#include <clipping_planes_pars_vertex>
varying vec3 vColor;
varying vec3 vNormal;
void main() {
  vColor = color;
  vNormal = normalMatrix * normal;
  #include <begin_vertex>
  #include <project_vertex>
  #include <clipping_planes_vertex>
}`
// El color va tal cual (sRGB, sin pasar por el espacio lineal ni el tono): con luces, por la suma de las cinco, como
// hace VTK; sin ellas, el de la escala.
const FRAGMENTO_SIM = `
#include <clipping_planes_pars_fragment>
uniform float luces;
uniform vec3 dirLuz[5];
uniform vec3 colorLuz[5];
varying vec3 vColor;
varying vec3 vNormal;
void main() {
  #include <clipping_planes_fragment>
  vec3 c = vColor;
  if (luces > 0.5) {
    vec3 n = normalize(vNormal);
    if (!gl_FrontFacing) n = -n;
    vec3 k = vec3(0.0);
    for (int i = 0; i < 5; i++) k += colorLuz[i] * max(dot(n, dirLuz[i]), 0.0);
    c = clamp(c * k, 0.0, 1.0);
  }
  gl_FragColor = vec4(c, 1.0);
}`

/** Los pares de vértices de cada arista de unos triángulos, sin repetir. */
function aristasDe(indices: Uint32Array, n: number): Uint32Array {
  const vistas = new Set<number>()
  const pares: number[] = []
  for (let t = 0; t < indices.length; t += 3) {
    for (let k = 0; k < 3; k++) {
      const a = indices[t + k]!
      const b = indices[t + ((k + 1) % 3)]!
      const lo = Math.min(a, b)
      const hi = Math.max(a, b)
      const clave = lo * n + hi
      if (vistas.has(clave)) continue
      vistas.add(clave)
      pares.push(lo, hi)
    }
  }
  return Uint32Array.from(pares)
}

/** Un disco blanco de 16×16 (los puntos de los apoyos, redondos como las esferas de pyvista). */
function texturaDisco(): THREE.DataTexture {
  const n = 16
  const px = new Uint8Array(n * n * 4)
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const dentro = Math.hypot(x + 0.5 - n / 2, y + 0.5 - n / 2) <= n / 2
      px.set([255, 255, 255, dentro ? 255 : 0], (y * n + x) * 4)
    }
  }
  const t = new THREE.DataTexture(px, n, n)
  t.needsUpdate = true
  return t
}

interface Cuerpo {
  id: string
  tipo: TipoCuerpo
  grupo: THREE.Group
  base: THREE.Matrix4
  mallas: THREE.Mesh[]
  aristas: THREE.LineSegments | null
  plantilla: THREE.Mesh[]
  tapa: THREE.Mesh
  triangulos: number
  colorPick: number
  matNormal: THREE.Material
  matElegido: THREE.Material
  matPick: THREE.MeshBasicMaterial
  tapaNormal: THREE.MeshBasicMaterial
  tapaElegida: THREE.MeshBasicMaterial
  tapaPick: THREE.MeshBasicMaterial
}

// Los mismos colores base que el render del boceto de estética (boceto-b/visor-guiones/render_blender.py): piezas
// de PLA gris claro #cfd1d4, lo comprado (cuerpo del servo) #34363b, tornillos de acero #c3c6cb. Fondo blanco.
export const COLOR_PIEZA = 0xcfd1d4
export const COLOR_COMPONENTE = 0x34363b
export const COLOR_TORNILLO = 0xc3c6cb
const ACENTO_DE_SERIE = '#0053fd'
const UMBRAL_ARISTAS_TRIANGULOS = 300_000
const EJES: Record<Eje, THREE.Vector3> = { x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1) }

/** El acento de la página (variable --acento de tokens.css), para teñir lo elegido igual que el resto. */
function acentoDeLaPagina(): THREE.Color {
  return colorDeLaPagina('--acento', ACENTO_DE_SERIE)
}

/** Un color del tema de la página (variables --visor-* de tokens.css y tema-oscuro.css); si no se entiende, el de serie. */
function colorDeLaPagina(variable: string, deSerie: string): THREE.Color {
  const v = getComputedStyle(document.documentElement).getPropertyValue(variable).trim()
  return new THREE.Color(/^#[0-9a-f]{6}$/i.test(v) ? v : deSerie)
}

/** Un número del tema de la página (opacidades de las marcas de la simulación); si no se entiende, el de serie. */
function numeroDeLaPagina(variable: string, deSerie: number): number {
  const v = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue(variable))
  return Number.isFinite(v) && v >= 0 && v <= 1 ? v : deSerie
}

/** Teñido «multiplicar» por el acento aclarado, mezclado en sRGB como --acento-tinte (30 % de acento sobre blanco). */
function tenido(base: number, acento: THREE.Color): THREE.Color {
  const a = acento.clone().convertLinearToSRGB()
  const tinte = new THREE.Color().setRGB(0.7 + 0.3 * a.r, 0.7 + 0.3 * a.g, 0.7 + 0.3 * a.b, THREE.SRGBColorSpace)
  return new THREE.Color(base).multiply(tinte)
}

const VERTICE_PLANO = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }'
// Contorno de lo elegido: un píxel es contorno si no es del cuerpo elegido y alguno de sus vecinos sí lo es.
const FRAGMENTO_CONTORNO = `
uniform sampler2D mapa;
uniform vec2 paso;
uniform vec3 id;
uniform vec3 color;
varying vec2 vUv;
bool es(vec2 p) { vec3 c = texture2D(mapa, p).rgb; return all(lessThan(abs(c - id), vec3(0.5 / 255.0))); }
void main() {
  if (es(vUv)) discard;
  float n = 0.0;
  for (int i = 0; i < 12; i++) {
    float a = float(i) * 0.5235988;
    if (es(vUv + vec2(cos(a), sin(a)) * paso)) n += 1.0;
  }
  if (n < 0.5) discard;
  gl_FragColor = vec4(color, min(1.0, n / 3.0));
}`

/** Arriba para enseñar: −gravedad si el conjunto la declara (redondeada al eje principal), si no +Z. */
export function arribaDeGravedad(g: Vec3 | null | undefined): THREE.Vector3 {
  if (!g || !g.every((x) => Number.isFinite(x)) || Math.hypot(...g) === 0) return new THREE.Vector3(0, 0, 1)
  const v = new THREE.Vector3(-g[0], -g[1], -g[2]).normalize()
  const a = [Math.abs(v.x), Math.abs(v.y), Math.abs(v.z)]
  const i = a.indexOf(Math.max(...a))
  const r = new THREE.Vector3()
  r.setComponent(i, Math.sign(v.getComponent(i)))
  return r
}

/** Direcciones desde las que mira cada vista fija (del centro hacia la cámara), según qué eje es arriba. */
export function direccionesDeVista(arriba: THREE.Vector3): Record<Vista, THREE.Vector3> {
  const key = `${arriba.x},${arriba.y},${arriba.z}`
  // frente y lado elegidos para que con +Z arriba sean los de un CAD (frente desde −Y, lado desde +X) y con −Y arriba
  // (gravedad en +Y, con «+X hacia delante, +Z a lo largo de los ejes de giro») frente desde +X y lado desde +Z.
  const tabla: Record<string, [Vec3, Vec3]> = {
    '0,0,1': [[0, -1, 0], [1, 0, 0]],
    '0,0,-1': [[0, 1, 0], [1, 0, 0]],
    '0,-1,0': [[1, 0, 0], [0, 0, 1]],
    '0,1,0': [[1, 0, 0], [0, 0, -1]],
    '1,0,0': [[0, -1, 0], [0, 0, 1]],
    '-1,0,0': [[0, 1, 0], [0, 0, 1]],
  }
  const [f, l] = tabla[key] ?? [[0, -1, 0], [1, 0, 0]]
  const frente = new THREE.Vector3(...f)
  const lado = new THREE.Vector3(...l)
  const iso = frente.clone().add(lado.clone().multiplyScalar(0.8)).add(arriba.clone().multiplyScalar(0.75)).normalize()
  return { frente, lado, planta: arriba.clone(), iso }
}

export class Visor {
  readonly lienzo: HTMLCanvasElement
  private readonly host: HTMLElement
  private readonly renderer: THREE.WebGLRenderer
  private readonly escena = new THREE.Scene()
  private readonly camara = new THREE.PerspectiveCamera(32, 1, 0.1, 10000)
  private controles: OrbitControls
  private readonly raiz = new THREE.Group()
  private readonly tapas = new THREE.Group()
  private readonly suelo: THREE.Mesh
  private readonly luz: THREE.DirectionalLight
  private readonly pick: THREE.WebGLRenderTarget
  /** Identidades a tamaño completo, para el contorno de lo elegido. */
  private readonly ids: THREE.WebGLRenderTarget
  private readonly escenaContorno = new THREE.Scene()
  private readonly camaraPlana = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  private readonly matContorno: THREE.ShaderMaterial
  private acento: THREE.Color
  /** Cambia el tema o el acento de la página (atributos de <html>): el visor cambia con ellos. */
  private readonly vigiaTema: MutationObserver
  private readonly geoTapa = new THREE.PlaneGeometry(1, 1)
  /** El disco de los puntos de los apoyos (uno para todos). */
  private readonly disco = texturaDisco()
  /**
   * Lo que tapan arriba y abajo los letreros de la página sobre el lienzo (px CSS): con la pieza sola (§9.8) se encuadra
   * en lo que queda, como la imagen de quien simuló en la suya. `dy`: cuánto baja el centro de la imagen por ello.
   */
  private marco = { arriba: 0, abajo: 0, dy: 0 }
  /** Lo que tapa la escala, arriba a la derecha del lienzo (px CSS): desde dónde a lo ancho y hasta dónde a lo alto. */
  private escalaEncima: { izquierda: number; abajo: number } | null = null
  /**
   * Con la pieza sola, la cámara tal como la dejó el último encuadre (la vista de la simulación, una vista fija o
   * «Encuadrar todo») y cómo rehacerlo: si cambia el marco y no se ha tocado, se rehace en el hueco nuevo (A2: abrir
   * los supuestos tras una vista fija dejaba la pieza debajo).
   */
  private encuadreSim: { camara: EstadoCamara; rehacer: () => void } | null = null
  private readonly plano = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0)
  private readonly planos: THREE.Plane[] = []
  /** La simulación en las pasadas de identidad: negro (nada), para que tape lo de detrás sin parecer un cuerpo. */
  private readonly matSimPick = new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.DoubleSide, clippingPlanes: this.planos })
  private cuerpos: Cuerpo[] = []
  private porId = new Map<string, Cuerpo>()
  private porColor = new Map<number, Cuerpo>()
  private clave: string | null = null
  /** El conjunto que había antes de vaciar el visor (un fallo pasajero): si vuelve el mismo, la simulación sigue. */
  private claveVaciada: string | null = null
  private arriba = new THREE.Vector3(0, 0, 1)
  private caja = new THREE.Box3()
  private elegido: string | null = null
  private corte: Corte | null = null
  private pendiente = 0
  private oyentesElegir: ((id: string | null, tipo: TipoCuerpo | null) => void)[] = []
  private oyentesDibujo: (() => void)[] = []
  private readonly observador: ResizeObserver
  private readonly gizmo: SVGSVGElement
  private readonly regla: HTMLDivElement
  private abajo: { x: number; y: number; t: number } | null = null
  private dibujos = 0
  private destruido = false
  private sim: Sim | null = null
  /** Lo que no es la pieza simulada, mientras hay una simulación: gris claro y transparente. */
  private readonly matTenue = new THREE.MeshStandardMaterial({
    color: COLOR_PIEZA, roughness: 0.7, transparent: true, opacity: 0.2, depthWrite: false, clippingPlanes: this.planos,
  })
  private oyentesValor: ((v: { valor: number; indice: number } | null) => void)[] = []
  private pasoPendiente = 0
  /** Dónde está el ratón sobre el lienzo (px CSS), o null fuera: su valor se pone al día si cambia la fuerza (F1). */
  private ultimoPaso: { x: number; y: number } | null = null

  constructor(host: HTMLElement) {
    this.host = host
    this.renderer = new THREE.WebGLRenderer({ antialias: true, stencil: true, alpha: false, powerPreference: 'high-performance' })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    this.renderer.setClearColor(colorDeLaPagina('--visor-fondo', '#ffffff'), 1)
    this.renderer.localClippingEnabled = true
    this.renderer.toneMapping = THREE.NeutralToneMapping
    this.renderer.toneMappingExposure = 1.0
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.VSMShadowMap
    this.renderer.shadowMap.autoUpdate = false
    this.lienzo = this.renderer.domElement
    this.lienzo.className = 'visor-lienzo'
    this.lienzo.dataset.hace = 'visor'
    this.lienzo.setAttribute('aria-label', tr('visor.lienzo'))
    host.appendChild(this.lienzo)

    this.escena.environment = this.lightMap()
    this.escena.environmentIntensity = 0.75
    this.escena.add(new THREE.HemisphereLight(0xffffff, 0xcfcfcf, 0.7))
    this.luz = new THREE.DirectionalLight(0xffffff, 1.0)
    this.luz.castShadow = true
    this.luz.shadow.mapSize.set(1024, 1024)
    this.luz.shadow.radius = 18
    this.luz.shadow.blurSamples = 24
    this.luz.shadow.bias = -0.0005
    this.escena.add(this.luz, this.luz.target)

    this.suelo = new THREE.Mesh(new THREE.CircleGeometry(0.5, 96), new THREE.ShadowMaterial({ color: colorDeLaPagina('--visor-sombra', '#202226'), opacity: 0.11 }))
    this.suelo.receiveShadow = true
    this.suelo.visible = false
    this.escena.add(this.raiz, this.tapas, this.suelo)

    this.pick = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true, stencilBuffer: true })
    this.ids = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true, stencilBuffer: true, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, generateMipmaps: false })
    this.acento = acentoDeLaPagina()
    this.matContorno = new THREE.ShaderMaterial({
      uniforms: {
        mapa: { value: this.ids.texture },
        paso: { value: new THREE.Vector2(1, 1) },
        id: { value: new THREE.Vector3() },
        color: { value: (() => { const c = this.acento.clone().convertLinearToSRGB(); return new THREE.Vector3(c.r, c.g, c.b) })() },
      },
      vertexShader: VERTICE_PLANO,
      fragmentShader: FRAGMENTO_CONTORNO,
      transparent: true, depthTest: false, depthWrite: false, toneMapped: false,
    })
    const plano = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.matContorno)
    plano.frustumCulled = false
    this.escenaContorno.add(plano)

    // Primero el «arriba»: OrbitControls lo fija al crearse (con el de serie, +Y, giraba alrededor de Y y, mirando
    // a lo largo de Y, se atascaba en el polo).
    this.camara.up.set(0, 0, 1)
    this.controles = this.crearControles()
    this.camara.position.set(200, -200, 160)

    this.gizmo = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    this.gizmo.setAttribute('class', 'visor-ejes')
    this.gizmo.setAttribute('viewBox', '-30 -30 60 60')
    this.gizmo.setAttribute('aria-hidden', 'true')
    host.appendChild(this.gizmo)
    this.regla = document.createElement('div')
    this.regla.className = 'visor-regla'
    this.regla.setAttribute('aria-label', tr('visor.escala'))
    host.appendChild(this.regla)

    this.lienzo.addEventListener('pointerdown', this.alBajar)
    this.lienzo.addEventListener('pointerup', this.alSubir)
    this.lienzo.addEventListener('pointermove', this.alPasar)
    this.lienzo.addEventListener('pointerleave', this.alSalir)
    this.lienzo.addEventListener('webglcontextlost', (e) => e.preventDefault())
    // After three's own listener, which was put there when the renderer was made.
    this.lienzo.addEventListener('webglcontextrestored', () => this.contextBack())
    this.observador = new ResizeObserver(() => this.ajustarTamano())
    this.observador.observe(host)
    this.vigiaTema = new MutationObserver(() => this.aplicarTema())
    this.vigiaTema.observe(document.documentElement, { attributes: true, attributeFilter: ['data-tema', 'data-acento'] })
    this.ajustarTamano()
  }

  // ---------- API ----------

  alElegir(f: (id: string | null, tipo: TipoCuerpo | null) => void): () => void {
    this.oyentesElegir.push(f)
    return () => { this.oyentesElegir = this.oyentesElegir.filter((x) => x !== f) }
  }

  /** Avisa cada vez que se dibuja (para guardar la cámara, por ejemplo). */
  alDibujar(f: () => void): () => void {
    this.oyentesDibujo.push(f)
    return () => { this.oyentesDibujo = this.oyentesDibujo.filter((x) => x !== f) }
  }

  /** Pone el conjunto. Devuelve los cuerpos que no se pudieron poner, con el motivo (los demás sí están). */
  ponerConjunto(e: EntradaVisor): { id: string; tipo: TipoCuerpo; motivo: string }[] {
    const mismo = this.clave === e.clave
    const camaraAntes = mismo ? this.camaraActual() : null
    // La simulación abierta sigue mientras no se cambie a OTRO conjunto (también tras vaciar el visor por un fallo
    // pasajero: revisión E1p, B1); solo la cierra la página. Se suelta antes de rehacer los cuerpos (cuelga de uno) y
    // se vuelve a enganchar después.
    const antes = this.clave ?? this.claveVaciada
    const sim = this.sim && (antes === null || antes === e.clave) ? this.sim : null
    if (sim) sim.sujeto.removeFromParent()
    else this.quitarSim()
    this.vaciar()
    this.clave = e.clave
    this.claveVaciada = null
    const arriba = arribaDeGravedad(e.gravedad ?? null)
    if (!arriba.equals(this.arriba)) {
      this.arriba.copy(arriba)
      // Con la pieza sola (§9.8), la cámara sigue con el «arriba» de la simulación.
      if (this.sim?.modo !== 'sola') this.ponerArribaDeCamara(arriba)
    }
    let color = 1
    const fallidos: { id: string; tipo: TipoCuerpo; motivo: string }[] = []
    // Cada cuerpo por separado: si uno no se puede poner, se dice y los demás se dibujan igual.
    const poner = (id: string, tipo: TipoCuerpo, f: () => void) => {
      try {
        f()
      } catch (err) {
        fallidos.push({ id, tipo, motivo: err instanceof Error ? err.message : String(err) })
      }
    }
    for (const p of e.piezas) {
      poner(p.id, 'pieza', () => {
        const m = new THREE.Matrix4().fromArray(matrizColocacion(p.colocacion))
        const geo = new THREE.BufferGeometry()
        geo.setAttribute('position', new THREE.BufferAttribute(p.malla.posiciones, 3))
        geo.setAttribute('normal', new THREE.BufferAttribute(p.malla.normales, 3))
        geo.computeBoundingBox()
        geo.computeBoundingSphere()
        this.anadir(p.id, 'pieza', [geo], m, COLOR_PIEZA, color++, p.malla.triangulos)
      })
    }
    for (const c of e.componentes) {
      poner(c.id, 'componente', () => {
        const m = new THREE.Matrix4().fromArray(matrizColocacion(c.colocacion))
        this.anadir(c.id, 'componente', c.primitivas.map((pr) => geometriaDePrimitiva(pr)), m, COLOR_COMPONENTE, color++, null)
      })
    }
    for (const t of e.tornillos) {
      poner(t.id, 'tornillo', () => this.anadir(t.id, 'tornillo', [geometriaDePrimitiva(t.primitiva)], new THREE.Matrix4(), COLOR_TORNILLO, color++, null))
    }
    if (sim) this.engancharSim(sim)
    this.raiz.updateMatrixWorld(true)
    this.caja = this.cajaDe(this.cuerpos)
    this.colocarSueloYLuz()
    if (this.elegido && !this.porId.has(this.elegido)) this.elegido = null
    this.aplicarEleccion()
    this.aplicarCorte()
    // Con una simulación abierta la cámara se queda mirándola.
    if (camaraAntes) this.ponerCamara(camaraAntes)
    else if (!sim) this.vista('iso')
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
    return fallidos
  }

  /** Quita los cuerpos. Una simulación abierta se queda (en su sitio según su colocación) hasta que la página la cierre. */
  vaciarConjunto(): void {
    const s = this.sim
    if (s) s.sujeto.removeFromParent()
    this.vaciar()
    if (this.clave !== null) this.claveVaciada = this.clave
    this.clave = null
    this.caja.makeEmpty()
    this.suelo.visible = false
    if (s) {
      this.engancharSim(s)
      this.raiz.updateMatrixWorld(true)
      this.aplicarCorte()
    }
    this.pedirDibujo()
  }

  elegir(id: string | null): void {
    const nuevo = id && this.porId.has(id) ? id : null
    if (nuevo === this.elegido) return
    this.elegido = nuevo
    this.aplicarEleccion()
    this.pedirDibujo()
  }

  get idElegido(): string | null { return this.elegido }

  /** Mira desde una vista fija, encuadrando todo; con una simulación abierta, la pieza simulada. */
  vista(v: Vista): void {
    const dirs = direccionesDeVista(this.sim?.modo === 'sola' ? this.camara.up.clone() : this.arriba)
    // Con la pieza sola, lo que se ve de la simulación (`cajaActual`); en el conjunto, su malla.
    this.encuadrar(dirs[v], this.sim && this.sim.modo !== 'sola' ? new THREE.Box3().setFromObject(this.sim.malla) : undefined)
  }

  /** Encuadra todo el conjunto (tal como está, con el despiece), desde la dirección dada o desde donde está la cámara. */
  encuadrar(desde?: THREE.Vector3, caja?: THREE.Box3): void {
    const b = caja ?? this.cajaActual()
    if (b.isEmpty()) return
    const centro = b.getCenter(new THREE.Vector3())
    const radio = Math.max(b.getSize(new THREE.Vector3()).length() / 2, 1)
    const dir = (desde ?? this.camara.position.clone().sub(this.controles.target)).clone().normalize()
    if (dir.lengthSq() === 0) dir.set(1, -1, 1).normalize()
    const vfov = THREE.MathUtils.degToRad(this.camara.fov)
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * this.camara.aspect)
    const dist = (radio * 1.08) / Math.sin(Math.min(vfov, hfov) / 2)
    // Una vista desde arriba o abajo exacto necesita un «arriba» de pantalla que no sea paralelo a la mirada.
    const arriba = this.camara.up
    if (Math.abs(dir.dot(arriba)) > 0.999) dir.add(direccionesDeVista(arriba.clone()).frente.multiplyScalar(-0.002)).normalize()
    // Con la pieza sola, en el hueco que dejan los letreros de la página, como al abrirla (segunda revisión, H6).
    if (this.sim?.modo === 'sola') {
      this.encuadrarEnElHueco(b, dir)
      this.encuadreSim = { camara: this.estadoCamara(), rehacer: () => this.encuadrar(dir, caja) }
      return
    }
    this.controles.target.copy(centro)
    this.camara.position.copy(centro).addScaledVector(dir, dist)
    this.camara.near = Math.max(dist / 200, 0.05)
    this.camara.far = dist * 20
    this.camara.updateProjectionMatrix()
    this.controles.update()
    this.pedirDibujo()
  }

  ponerCorte(c: Corte | null): void {
    this.corte = c
    this.aplicarCorte()
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
  }

  /** Desplazamientos del despiece por id (cuerpo o tornillo). Los que no estén vuelven a su sitio. */
  /**
   * Mueve cada cuerpo lo que diga el despiece. Con `reencuadrar` (la persona mueve el deslizador y algo queda abierto)
   * y lo separado fuera de la vista, se reencuadra desde donde se mira para que todo quede dentro. Al cerrarlo, o al
   * recargar los datos, no se toca la cámara.
   */
  ponerDesplazamientos(d: Map<string, Vec3>, reencuadrar = false): void {
    for (const c of this.cuerpos) {
      const off = d.get(c.id)
      const m = new THREE.Matrix4()
      if (off) m.makeTranslation(off[0], off[1], off[2])
      c.grupo.matrix.copy(m.multiply(c.base))
      c.grupo.matrixWorldNeedsUpdate = true
    }
    this.raiz.updateMatrixWorld(true)
    this.aplicarCorte()
    this.renderer.shadowMap.needsUpdate = true
    if (reencuadrar && d.size > 0 && !this.cabeEnLaVista(this.cajaActual())) this.encuadrar(undefined, this.cajaActual())
    this.pedirDibujo()
  }

  /** La caja de todo lo que se dibuja, tal como está ahora (con el despiece). */
  cajaActual(): THREE.Box3 {
    // Con la pieza sola, lo que se ve es la simulación (con sus flechas y puntos), no los cuerpos ocultos.
    if (this.sim?.modo === 'sola') return this.cajaDeLoQueSeVe(this.sim)
    return this.cajaDe(this.cuerpos)
  }

  /** ¿Se ven las ocho esquinas de la caja dentro de la imagen (con un pequeño margen)? */
  cabeEnLaVista(b: THREE.Box3, margen = 0.97): boolean {
    if (b.isEmpty()) return true
    this.camara.updateMatrixWorld()
    for (let i = 0; i < 8; i++) {
      const p = new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).project(this.camara)
      if (Math.abs(p.x) > margen || Math.abs(p.y) > margen || p.z > 1) return false
    }
    return true
  }

  triangulos(): number {
    return this.cuerpos.reduce((s, c) => s + c.triangulos, 0)
  }

  camaraActual(): { posicion: Vec3; objetivo: Vec3 } {
    const p = this.camara.position
    const t = this.controles.target
    return { posicion: [p.x, p.y, p.z], objetivo: [t.x, t.y, t.z] }
  }

  /** El «arriba» de la pantalla (el de la simulación con la pieza sola; si no, el del conjunto). */
  arribaDeCamara(): Vec3 {
    return [this.camara.up.x, this.camara.up.y, this.camara.up.z]
  }

  ponerCamara(c: { posicion: Vec3; objetivo: Vec3 }): void {
    this.camara.position.set(...c.posicion)
    this.controles.target.set(...c.objetivo)
    const dist = this.camara.position.distanceTo(this.controles.target)
    this.camara.near = Math.max(dist / 200, 0.05)
    this.camara.far = dist * 20 + this.caja.getSize(new THREE.Vector3()).length() * 4
    this.camara.updateProjectionMatrix()
    // OrbitControls repone la posición pasando por coordenadas esféricas en su sistema (con z arriba, girado): la
    // última cifra deriva. La cámara se deja exactamente donde se pidió, como en `ponerEstadoCamara`.
    this.controles.update()
    this.camara.position.set(...c.posicion)
    this.camara.lookAt(this.controles.target)
    this.pedirDibujo()
  }

  /** La cadena del renderizador de WebGL (para saber si dibuja la gráfica o un sustituto por programa). */
  infoGrafica(): { renderizador: string; fabricante: string } {
    const gl = this.renderer.getContext()
    const ext = gl.getExtension('WEBGL_debug_renderer_info')
    return {
      renderizador: String(ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)),
      fabricante: String(ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR)),
    }
  }

  get numeroDeDibujos(): number { return this.dibujos }

  /** Gira la cámara alrededor del objetivo (para medir fps sin ratón). */
  girar(grados: number): void {
    const q = new THREE.Quaternion().setFromAxisAngle(this.camara.up, THREE.MathUtils.degToRad(grados))
    const v = this.camara.position.clone().sub(this.controles.target).applyQuaternion(q)
    this.camara.position.copy(this.controles.target).add(v)
    this.controles.update()
    this.pedirDibujo()
  }

  /** Dibuja ya (sin esperar al siguiente cuadro). */
  dibujarYa(): void {
    if (this.pendiente) cancelAnimationFrame(this.pendiente)
    this.pendiente = 0
    this.dibujar()
  }

  /**
   * Un punto de pantalla (en píxeles CSS del lienzo) donde se ve el cuerpo `id`, sacado sin el sistema de elegir:
   * se proyectan los centros de sus triángulos, del más cercano al centro de la pieza al más lejano, y se acepta el
   * primero en el que un rayo (Raycaster, en la CPU) da antes en ese cuerpo que en ningún otro (y no enrasa con otro a
   * menos de 0,05 mm). Null si no se ve.
   */
  puntoParaPulsar(id: string): { x: number; y: number } | null {
    const c = this.porId.get(id)
    if (!c) return null
    const rect = this.lienzo.getBoundingClientRect()
    const centro = new THREE.Box3().setFromObject(c.grupo).getCenter(new THREE.Vector3())
    const candidatos: { p: THREE.Vector3; d: number }[] = []
    for (const m of c.mallas) {
      const pos = m.geometry.getAttribute('position') as THREE.BufferAttribute
      const paso = Math.max(1, Math.floor(pos.count / 3 / 4000))
      for (let t = 0; t < pos.count / 3; t += paso) {
        const p = new THREE.Vector3()
        for (let k = 0; k < 3; k++) p.add(new THREE.Vector3().fromBufferAttribute(pos, t * 3 + k))
        p.multiplyScalar(1 / 3).applyMatrix4(m.matrixWorld)
        candidatos.push({ p, d: p.distanceToSquared(centro) })
      }
    }
    candidatos.sort((a, b) => a.d - b.d)
    const ray = new THREE.Raycaster()
    const objetivos = this.cuerpos.flatMap((x) => x.mallas)
    for (const { p } of candidatos.slice(0, 600)) {
      const ndc = p.clone().project(this.camara)
      if (Math.abs(ndc.x) > 0.96 || Math.abs(ndc.y) > 0.96 || ndc.z > 1) continue
      const x = ((ndc.x + 1) / 2) * rect.width
      const y = ((1 - ndc.y) / 2) * rect.height
      ray.setFromCamera(new THREE.Vector2(ndc.x, ndc.y), this.camara)
      const golpes = ray.intersectObjects(objetivos, false).filter((g) => this.visibleTrasCorte(g.point))
      if (!golpes.length || golpes[0]!.object.userData.cuerpo !== id) continue
      // Donde otro cuerpo enrasa con este (caras a la misma profundidad), lo que se ve lo decide el desplazamiento de
      // profundidad de la imagen, no el rayo: ese punto no vale para pulsar sin dudas.
      const otro = golpes.find((g) => g.object.userData.cuerpo !== id)
      if (otro && otro.distance - golpes[0]!.distance < 0.05) continue
      // Que encima no haya nada de la página (la lista de piezas, la leyenda, el cajón…).
      if (document.elementFromPoint(rect.left + x, rect.top + y) !== this.lienzo) continue
      return { x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 }
    }
    return null
  }

  /** Centro (en el mundo) de la caja de un cuerpo tal como está dibujado ahora (con despiece). */
  centroDe(id: string): Vec3 | null {
    const c = this.porId.get(id)
    if (!c) return null
    const b = new THREE.Box3()
    for (const m of c.mallas) b.expandByObject(m)
    const v = b.getCenter(new THREE.Vector3())
    return [v.x, v.y, v.z]
  }

  /** Dibuja y cuenta los píxeles del lienzo que no son el fondo (para saber que se ve algo). */
  contarPixelesNoFondo(): { total: number; noFondo: number } {
    this.dibujarYa()
    const gl = this.renderer.getContext()
    const w = gl.drawingBufferWidth
    const h = gl.drawingBufferHeight
    const px = new Uint8Array(w * h * 4)
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px)
    const f = this.renderer.getClearColor(new THREE.Color()).clone().convertLinearToSRGB()
    const fondo = [f.r * 255, f.g * 255, f.b * 255]
    let n = 0
    for (let i = 0; i < px.length; i += 4) if (Math.abs(px[i]! - fondo[0]!) > 10 || Math.abs(px[i + 1]! - fondo[1]!) > 10 || Math.abs(px[i + 2]! - fondo[2]!) > 10) n++
    return { total: w * h, noFondo: n }
  }

  /** Dibuja y devuelve el color [r, g, b] (0–255) del píxel (x, y) del lienzo, en píxeles CSS: lo que se ve. */
  colorEn(x: number, y: number): [number, number, number] {
    this.dibujarYa()
    const gl = this.renderer.getContext()
    const pr = this.renderer.getPixelRatio()
    const px = new Uint8Array(4)
    gl.readPixels(Math.floor(x * pr), gl.drawingBufferHeight - 1 - Math.floor(y * pr), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px)
    return [px[0]!, px[1]!, px[2]!]
  }

  idsDeCuerpos(): { id: string; tipo: TipoCuerpo }[] {
    return this.cuerpos.map((c) => ({ id: c.id, tipo: c.tipo }))
  }

  // ---------- simulaciones (contrato §9) ----------

  /**
   * Pinta la simulación en lugar de su pieza (en su sitio, con su colocación y el despiece) y atenúa lo demás. La
   * cámara encuadra la pieza; `cerrarSimulacion` la devuelve a donde estaba. Colores: la tabla «turbo» por vértice,
   * sin luces ni tono (el píxel en un vértice es el color de la escala).
   */
  abrirSimulacion(e: EntradaSimulacion, campo = 0): EstadoSimulacion {
    // La misma simulación con datos nuevos: la cámara, el modo y lo elegido se quedan (y sigue sabiendo adónde volver).
    const antes = this.sim?.e.id === e.id ? this.sim : null
    const camaraAntes = this.sim?.camaraAntes ?? this.estadoCamara()
    this.quitarSim()
    const a = e.armada
    const pr = e.presentacion ?? null
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(a.posiciones), 3))
    geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(a.posiciones.length), 3))
    geo.setIndex(new THREE.BufferAttribute(a.indices, 1))
    geo.computeBoundingBox()
    geo.computeBoundingSphere()
    // Va en la pasada de lo transparente, después de lo atenuado: nada de lo atenuado la tiñe. Un poco hacia atrás en
    // profundidad: las aristas, el contorno y los puntos de los apoyos que caen sobre ella se ven.
    const matMalla = this.materialConLuces({ transparent: true, depthWrite: true, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 })
    const malla = new THREE.Mesh(geo, matMalla)
    malla.renderOrder = 1000
    malla.castShadow = true
    const plantilla: THREE.Mesh[] = []
    for (const lado of [THREE.BackSide, THREE.FrontSide] as const) {
      const mat = new THREE.MeshBasicMaterial({
        side: lado, depthWrite: false, depthTest: false, colorWrite: false, stencilWrite: true, toneMapped: false,
        stencilFunc: THREE.AlwaysStencilFunc, clippingPlanes: [this.plano],
      })
      const op = lado === THREE.BackSide ? THREE.IncrementWrapStencilOp : THREE.DecrementWrapStencilOp
      mat.stencilFail = op
      mat.stencilZFail = op
      mat.stencilZPass = op
      const s = new THREE.Mesh(geo, mat)
      s.visible = false
      s.renderOrder = 900
      plantilla.push(s)
    }
    const tapa = new THREE.Mesh(this.geoTapa, new THREE.MeshBasicMaterial({
      color: new THREE.Color(COLOR_PIEZA).multiplyScalar(0.42), stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.ReplaceStencilOp, stencilZFail: THREE.ReplaceStencilOp, stencilZPass: THREE.ReplaceStencilOp, side: THREE.DoubleSide,
    }))
    tapa.renderOrder = 901
    tapa.visible = false
    tapa.onAfterRender = (r) => r.clearStencil()
    const sujeto = new THREE.Group()
    sujeto.matrixAutoUpdate = false
    sujeto.add(malla, ...plantilla)
    this.tapas.add(tapa)
    // Lo de quien simuló (§9.8); con la misma simulación, lo que se estaba viendo.
    const campoPr = pr ? a.campos.findIndex((c) => c.campo.id === pr.campo) : -1
    const elegido = antes?.campo ?? (campoPr >= 0 ? campoPr : campo)
    const factor = pr?.deformada && a.desplazamientos ? pr.deformada.factor : null
    const sim: Sim = {
      e, geo, malla, original: null, plantilla, tapa, sujeto, campo: Math.min(Math.max(0, elegido), Math.max(0, a.campos.length - 1)),
      escala: null, exageracion: null, verOriginal: false, camaraAntes,
      modo: antes?.modo ?? (pr ? 'sola' : 'conjunto'), luces: antes?.luces ?? pr?.luces ?? false, verAristas: antes?.verAristas ?? pr?.aristas ?? false,
      aristas: null, indiceAristas: null, flechas: null, puntos: [], etiquetas: [], conLuces: [matMalla], k: 1, kDeformada: 1,
    }
    this.sim = sim
    this.ponerFlechasYApoyos(sim)
    this.pintarCampo()
    this.engancharSim(sim)
    this.aplicarDeformada(sim, antes ? antes.exageracion : factor, antes ? antes.verOriginal : !!pr?.deformada?.contorno_sin_deformar)
    this.aplicarLuces(sim)
    if (sim.verAristas) this.aplicarAristas(sim)
    this.raiz.updateMatrixWorld(true)
    this.aplicarEleccion()
    this.aplicarCorte()
    this.aplicarMarco()
    if (!antes) {
      if (sim.modo === 'sola') this.vistaDePresentacion()
      else this.encuadrar(undefined, new THREE.Box3().setFromObject(malla))
    }
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
    return this.simulacionAbierta()!
  }

  /**
   * La pieza sola en su sistema, como la enseñó quien simuló (§9.8), o en su sitio del conjunto con lo demás atenuado
   * (§9.6). Sola, la cámara vuelve a la vista de la simulación; en el conjunto, encuadra la pieza desde donde se mira.
   */
  ponerModoSimulacion(modo: ModoSimulacion): void {
    const s = this.sim
    if (!s || s.modo === modo || (modo === 'sola' && !s.e.presentacion)) return
    s.modo = modo
    s.sujeto.removeFromParent()
    this.engancharSim(s)
    this.raiz.updateMatrixWorld(true)
    this.aplicarEleccion()
    this.aplicarCorte()
    this.aplicarMarco()
    if (modo === 'sola') this.vistaDePresentacion()
    else {
      this.ponerArribaDeCamara(this.arriba)
      this.encuadrar(undefined, new THREE.Box3().setFromObject(s.malla))
    }
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
  }

  /**
   * Vuelve a la vista con la que quien simuló hizo su imagen (con la pieza sola). Con `desde` y `arriba` (en el sistema
   * de la malla), desde ahí pero encuadrada igual (para cotejar con sus otras imágenes).
   */
  vistaDeSimulacion(desde?: Vec3, arriba?: Vec3): void {
    const s = this.sim
    if (!s?.e.presentacion) return
    if (s.modo !== 'sola') this.ponerModoSimulacion('sola')
    if (desde && arriba) this.vistaDePresentacion(desde, arriba)
    else if (s.modo === 'sola') this.vistaDePresentacion()
  }

  /** Con las luces de quien simuló, o sin ellas («color exacto»: el color de cada punto es el de la escala). */
  ponerLucesSimulacion(luces: boolean): void {
    const s = this.sim
    if (!s || s.luces === luces) return
    s.luces = luces
    this.aplicarLuces(s)
    this.pedirDibujo()
  }

  /**
   * Cuánto tapan arriba y abajo los letreros de la página (px CSS). Si la cámara sigue donde la puso la vista de la
   * simulación, se vuelve a encuadrar en lo que queda libre. `escala`: lo que tapa la escala (ver `escalaEncima`; solo
   * cuenta al encuadrar con las vistas fijas y «Encuadrar todo»).
   */
  ponerMarco(arriba: number, abajo: number, escala: { izquierda: number; abajo: number } | null = null): void {
    this.escalaEncima = escala
    const a = Math.max(0, Math.round(arriba))
    const b = Math.max(0, Math.round(abajo))
    if (a === this.marco.arriba && b === this.marco.abajo) return
    const quieta = this.encuadreSim !== null && JSON.stringify(this.estadoCamara()) === JSON.stringify(this.encuadreSim.camara)
    this.marco = { arriba: a, abajo: b, dy: this.marco.dy }
    this.aplicarMarco()
    if (quieta && this.sim?.modo === 'sola') this.encuadreSim!.rehacer()
    this.pedirDibujo()
  }

  /** Las aristas de la malla (siguen a la deformada). */
  ponerAristasSimulacion(ver: boolean): void {
    const s = this.sim
    if (!s || s.verAristas === ver) return
    s.verAristas = ver
    this.aplicarAristas(s)
    this.pedirDibujo()
  }

  /**
   * Cambia el campo que se pinta (índice en `armada.campos`) y la escala con que se pinta: la que enseña la página, con
   * el tope y lo medido al día aunque los ficheros no hayan cambiado (revisión E1p, I5).
   */
  ponerCampoSimulacion(i: number, escala?: Escala): void {
    const s = this.sim
    if (!s || i < 0 || i >= s.e.armada.campos.length) return
    const igual = (a: Escala | null, b: Escala | null) => a === b || (a !== null && b !== null && a.min === b.min && a.alto === b.alto)
    if (i === s.campo && igual(s.escala, escala ?? null)) return
    s.campo = i
    s.escala = escala ?? null
    this.pintarCampo()
    this.pedirDibujo()
  }

  /**
   * La colocación de la pieza según el conjunto, al día (revisión E1p, M3): si su cuerpo no está dibujado, la
   * simulación va donde diga el conjunto ahora, no donde estaba al abrirla.
   */
  ponerColocacionSimulacion(c: Colocacion | null): void {
    const s = this.sim
    if (!s || JSON.stringify(s.e.colocacion) === JSON.stringify(c)) return
    s.e = { ...s.e, colocacion: c }
    s.sujeto.removeFromParent()
    this.engancharSim(s)
    this.raiz.updateMatrixWorld(true)
    this.pedirDibujo()
  }

  /**
   * Las cargas según la lista de ahora (segunda revisión, H1): si han cambiado con la simulación abierta, se rehacen
   * sus flechas y sus valores; la cámara, el campo y los botones se quedan como estaban.
   */
  ponerCargasSimulacion(cargas: CargaAplicada[]): void {
    const s = this.sim
    if (!s || JSON.stringify(s.e.cargas ?? []) === JSON.stringify(cargas)) return
    if (s.flechas) {
      s.flechas.removeFromParent()
      s.flechas.traverse((o) => { if (o instanceof THREE.Mesh) o.geometry.dispose() })
      const mat = (s.flechas.children[0] as THREE.Mesh | undefined)?.material as THREE.ShaderMaterial | undefined
      if (mat) {
        s.conLuces = s.conLuces.filter((m) => m !== mat)
        mat.dispose()
      }
      s.flechas = null
    }
    for (const { el } of s.etiquetas) el.remove()
    s.etiquetas = []
    s.e = { ...s.e, cargas }
    this.ponerFlechasYApoyos(s, true, false)
    this.aplicarLuces(s)
    this.raiz.updateMatrixWorld(true)
    this.pedirDibujo()
  }

  /** Los apoyos al día (segunda revisión, H1): se rehacen sus puntos sin tocar lo demás. */
  ponerApoyosSimulacion(apoyos: Uint8Array[]): void {
    const s = this.sim
    if (!s || (s.e.apoyos ?? s.e.armada.apoyos) === apoyos) return
    for (const p of s.puntos) {
      p.removeFromParent()
      p.geometry.dispose()
      ;(p.material as THREE.Material).dispose()
    }
    s.puntos = []
    s.e = { ...s.e, apoyos }
    this.ponerFlechasYApoyos(s, false, true)
    this.raiz.updateMatrixWorld(true)
    this.pedirDibujo()
  }

  /** ¿Se ha construido ya el contorno sin deformar? (Solo se construye al enseñarlo.) */
  contornoConstruido(): boolean {
    return this.sim?.original != null
  }

  /**
   * La fuerza reescalada sin recalcular (F1; elasticidad lineal): con k = F′/F, el campo se pinta con cada valor × k en
   * la misma escala, la deformada se mueve k veces más con la misma exageración, el valor de cada flecha dice su fuerza
   * × k (la flecha no cambia de tamaño) y el valor bajo el ratón sale × k. k = 1: como se simuló.
   */
  ponerFactorDeCarga(k: number): void {
    const s = this.sim
    if (!s || !(k > 0) || !Number.isFinite(k) || k === s.k) return
    s.k = k
    this.pintarCampo()
    this.aplicarDeformada(s, s.exageracion, s.verOriginal)
    for (const { el, carga } of s.etiquetas) el.textContent = textoDeCarga(carga, k)
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
    // El ratón quieto sobre la pieza: su valor, al día.
    if (this.ultimoPaso && this.oyentesValor.length > 0) {
      const v = this.valorEn(this.ultimoPaso.x, this.ultimoPaso.y)
      for (const f of this.oyentesValor) f(v)
    }
  }

  /** El k de la fuerza de la simulación abierta (1: como se simuló), o null sin simulación. */
  factorDeCarga(): number | null {
    return this.sim?.k ?? null
  }

  /** Deformada: la malla más N veces el desplazamiento (null: sin deformar), y si se ve la forma sin deformar. */
  ponerDeformada(n: number | null, verOriginal: boolean): void {
    const s = this.sim
    if (!s) return
    this.aplicarDeformada(s, n, verOriginal)
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
  }

  /** Quita la simulación: los cuerpos vuelven a como estaban y la cámara a donde estaba al abrirla. */
  cerrarSimulacion(): void {
    const s = this.sim
    if (!s) return
    this.quitarSim()
    this.aplicarEleccion()
    this.aplicarCorte()
    this.aplicarMarco()
    this.ponerEstadoCamara(s.camaraAntes)
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
  }

  simulacionAbierta(): EstadoSimulacion | null {
    const s = this.sim
    return s
      ? { id: s.e.id, campo: s.campo, exageracion: s.exageracion, verOriginal: s.verOriginal, modo: s.modo, luces: s.luces, aristas: s.verAristas }
      : null
  }

  /** Avisa del valor bajo el ratón (el del vértice más cercano del triángulo que se ve), o null fuera de la pieza. */
  alValor(f: (v: { valor: number; indice: number } | null) => void): () => void {
    this.oyentesValor.push(f)
    return () => { this.oyentesValor = this.oyentesValor.filter((x) => x !== f) }
  }

  /** El valor del campo que se ve en el píxel (x, y) del lienzo (píxeles CSS): el del vértice más cercano. */
  valorEn(x: number, y: number): { valor: number; indice: number } | null {
    const s = this.sim
    if (!s) return null
    this.camara.updateMatrixWorld()
    const rect = this.lienzo.getBoundingClientRect()
    const ray = new THREE.Raycaster()
    ray.setFromCamera(new THREE.Vector2((x / rect.width) * 2 - 1, 1 - (y / rect.height) * 2), this.camara)
    const g = ray.intersectObject(s.malla, false).find((h) => this.visibleTrasCorte(h.point))
    if (!g || !g.face || !g.barycoord) return null
    // Con corte, una cara vista por detrás es el interior: delante está la tapa de la sección, no la superficie.
    if (this.planos.length > 0) {
      const n = g.face.normal.clone().transformDirection(s.malla.matrixWorld)
      if (n.dot(ray.ray.direction) > 0) return null
    }
    const b = g.barycoord
    const indice = b.x >= b.y && b.x >= b.z ? g.face.a : b.y >= b.z ? g.face.b : g.face.c
    return { valor: s.e.armada.campos[s.campo]!.valores[indice]! * s.k, indice }
  }

  /** Centro (en el mundo) de la caja de la simulación tal como se dibuja. */
  centroDeSimulacion(): Vec3 | null {
    const b = this.cajaDeSimulacion()
    if (!b) return null
    return [0, 1, 2].map((i) => (b.min[i]! + b.max[i]!) / 2) as Vec3
  }

  cajaDeSimulacion(): { min: Vec3; max: Vec3 } | null {
    const s = this.sim
    if (!s) return null
    this.raiz.updateMatrixWorld(true)
    const b = new THREE.Box3().setFromObject(s.malla)
    return { min: [b.min.x, b.min.y, b.min.z], max: [b.max.x, b.max.y, b.max.z] }
  }

  /** Los cuerpos atenuados ahora (los que no son la pieza simulada, con una simulación abierta). */
  atenuados(): string[] {
    return this.sim ? this.cuerpos.filter((c) => c.mallas.some((m) => m.material === this.matTenue)).map((c) => c.id) : []
  }

  /**
   * Vértices de la simulación que se ven (hasta `max`, repartidos): su posición en el sistema de la malla, su valor y
   * el punto de pantalla (píxeles CSS) donde se ven, comprobado con un rayo y con que encima no haya nada de la página.
   */
  verticesVisiblesDeSim(max = 400): { indice: number; local: Vec3; valor: number; x: number; y: number }[] {
    const s = this.sim
    if (!s) return []
    this.raiz.updateMatrixWorld(true)
    this.camara.updateMatrixWorld()
    const rect = this.lienzo.getBoundingClientRect()
    const pos = s.geo.getAttribute('position') as THREE.BufferAttribute
    const n = pos.count
    const paso = Math.max(1, Math.floor(n / max))
    const ray = new THREE.Raycaster()
    const tam = s.geo.boundingSphere?.radius ?? 1
    const salida: { indice: number; local: Vec3; valor: number; x: number; y: number }[] = []
    for (let i = 0; i < n; i += paso) {
      const p = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(s.malla.matrixWorld)
      if (!this.visibleTrasCorte(p)) continue
      const ndc = p.clone().project(this.camara)
      if (Math.abs(ndc.x) > 0.95 || Math.abs(ndc.y) > 0.95 || ndc.z > 1) continue
      ray.setFromCamera(new THREE.Vector2(ndc.x, ndc.y), this.camara)
      const g = ray.intersectObject(s.malla, false).find((h) => this.visibleTrasCorte(h.point))
      if (!g || g.point.distanceTo(p) > tam * 1e-4) continue
      const x = ((ndc.x + 1) / 2) * rect.width
      const y = ((1 - ndc.y) / 2) * rect.height
      if (document.elementFromPoint(rect.left + x, rect.top + y) !== this.lienzo) continue
      const a = s.e.armada.posiciones
      salida.push({ indice: i, local: [a[i * 3]!, a[i * 3 + 1]!, a[i * 3 + 2]!], valor: s.e.armada.campos[s.campo]!.valores[i]! * s.k, x, y })
    }
    return salida
  }

  /** Los cuerpos del conjunto que se dibujan ahora (con la pieza sola, ninguno). */
  cuerposVisibles(): string[] {
    return this.cuerpos.filter((c) => c.grupo.visible && c.mallas.some((m) => m.visible)).map((c) => c.id)
  }

  /** Dónde se ve (píxeles CSS del lienzo) un punto en el sistema de la malla de la simulación. */
  puntoEnPantalla(p: Vec3): { x: number; y: number } | null {
    const s = this.sim
    if (!s) return null
    this.raiz.updateMatrixWorld(true)
    this.camara.updateMatrixWorld()
    const v = new THREE.Vector3(...p).applyMatrix4(s.sujeto.matrixWorld).project(this.camara)
    const rect = this.lienzo.getBoundingClientRect()
    return { x: ((v.x + 1) / 2) * rect.width, y: ((1 - v.y) / 2) * rect.height }
  }

  /** Dibuja y cuenta los píxeles que cumplen `f` (0–255), con su centro en píxeles CSS del lienzo. */
  buscarPixeles(f: (r: number, g: number, b: number) => boolean): { n: number; x: number; y: number } {
    this.dibujarYa()
    const gl = this.renderer.getContext()
    const w = gl.drawingBufferWidth
    const h = gl.drawingBufferHeight
    const px = new Uint8Array(w * h * 4)
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px)
    let n = 0
    let sx = 0
    let sy = 0
    for (let i = 0; i < px.length; i += 4) {
      if (!f(px[i]!, px[i + 1]!, px[i + 2]!)) continue
      const k = i / 4
      n++
      sx += k % w
      sy += h - 1 - Math.floor(k / w)
    }
    const pr = this.renderer.getPixelRatio()
    return n ? { n, x: (sx / n + 0.5) / pr, y: (sy / n + 0.5) / pr } : { n: 0, x: NaN, y: NaN }
  }

  /** Una huella de la imagen entera (para comprobar que algo vuelve a verse exactamente igual). */
  huellaDeImagen(): string {
    this.dibujarYa()
    const gl = this.renderer.getContext()
    const px = new Uint8Array(gl.drawingBufferWidth * gl.drawingBufferHeight * 4)
    gl.readPixels(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight, gl.RGBA, gl.UNSIGNED_BYTE, px)
    let h = 0x811c9dc5
    for (let i = 0; i < px.length; i++) h = Math.imul(h ^ px[i]!, 0x01000193)
    return `${gl.drawingBufferWidth}x${gl.drawingBufferHeight}:${(h >>> 0).toString(16)}`
  }

  destruir(): void {
    this.destruido = true
    this.observador.disconnect()
    this.vigiaTema.disconnect()
    this.lienzo.removeEventListener('pointerdown', this.alBajar)
    this.lienzo.removeEventListener('pointerup', this.alSubir)
    this.lienzo.removeEventListener('pointermove', this.alPasar)
    this.lienzo.removeEventListener('pointerleave', this.alSalir)
    if (this.pendiente) cancelAnimationFrame(this.pendiente)
    if (this.pasoPendiente) cancelAnimationFrame(this.pasoPendiente)
    this.quitarSim()
    this.matTenue.dispose()
    this.disco.dispose()
    this.matSimPick.dispose()
    this.vaciar()
    this.controles.dispose()
    this.pick.dispose()
    this.ids.dispose()
    this.matContorno.dispose()
    this.escena.environment?.dispose()
    this.renderer.dispose()
    this.lienzo.remove()
    this.gizmo.remove()
    this.regla.remove()
  }

  // ---------- por dentro ----------

  /** The light of the room, drawn into a texture: it is lost with the WebGL context. */
  private lightMap(): THREE.Texture {
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    const texture = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    pmrem.dispose()
    return texture
  }

  /**
   * The graphics process has started again. three uploads the meshes and materials by itself, but it goes back to a black background,
   * it does not redraw the light map or the shadows, and nobody asks it to draw.
   */
  private contextBack(): void {
    if (this.destruido) return
    this.escena.environment?.dispose()
    this.escena.environment = this.lightMap()
    this.aplicarTema()
  }

  /** Vuelve a leer los colores del tema (fondo, sombra, acento de lo elegido y su contorno) y redibuja. */
  private aplicarTema(): void {
    if (this.destruido) return
    this.renderer.setClearColor(colorDeLaPagina('--visor-fondo', '#ffffff'), 1)
    ;(this.suelo.material as THREE.ShadowMaterial).color = colorDeLaPagina('--visor-sombra', '#202226')
    this.acento = acentoDeLaPagina()
    const c = this.acento.clone().convertLinearToSRGB()
    ;(this.matContorno.uniforms.color!.value as THREE.Vector3).set(c.r, c.g, c.b)
    for (const cu of this.cuerpos) {
      const base = (cu.matNormal as THREE.MeshStandardMaterial).color.getHex()
      ;(cu.matElegido as THREE.MeshStandardMaterial).color = cu.tipo === 'componente' ? new THREE.Color(base).lerp(this.acento, 0.55) : tenido(base, this.acento)
      cu.tapaElegida.color = tenido(base, this.acento).multiplyScalar(0.6)
    }
    if (this.sim) this.colorearMarcas(this.sim)
    this.renderer.shadowMap.needsUpdate = true
    this.pedirDibujo()
  }

  /**
   * El contorno sin deformar y los puntos de los apoyos, con los colores del tema (--visor-sim-*): en claro, los de las
   * imágenes de quien simuló (gris a 0,15 y negro a medias); en oscuro, claros, para que se vean sobre el fondo negro.
   * El campo, la flecha y las aristas no cambian con el tema.
   */
  private colorearMarcas(s: Sim): void {
    if (s.original) {
      const m = s.original.material as THREE.LineBasicMaterial
      m.color = colorDeLaPagina('--visor-sim-contorno', '#808080')
      m.opacity = numeroDeLaPagina('--visor-sim-contorno-opacidad', 0.15)
    }
    for (const p of s.puntos) (p.material as THREE.PointsMaterial).color = colorDeLaPagina('--visor-sim-apoyo', '#000000')
  }

  private crearControles(): OrbitControls {
    const c = new OrbitControls(this.camara, this.lienzo)
    c.enableDamping = false
    c.screenSpacePanning = true
    c.zoomToCursor = true
    c.rotateSpeed = 0.9
    c.addEventListener('change', () => this.pedirDibujo())
    return c
  }

  private anadir(id: string, tipo: TipoCuerpo, geos: THREE.BufferGeometry[], base: THREE.Matrix4, color: number, colorPick: number, triangulos: number | null): void {
    const grupo = new THREE.Group()
    grupo.matrixAutoUpdate = false
    grupo.matrix.copy(base)
    grupo.userData.cuerpo = id
    const matNormal = new THREE.MeshStandardMaterial({
      color, roughness: tipo === 'tornillo' ? 0.38 : tipo === 'componente' ? 0.55 : 0.66,
      metalness: tipo === 'tornillo' ? 0.55 : 0.0, clippingPlanes: this.planos, clipShadows: true,
      // Lo comprado y los tornillos ceden ante la pieza en las caras que coinciden (sin parpadeo).
      polygonOffset: true, polygonOffsetFactor: tipo === 'pieza' ? 1 : 2, polygonOffsetUnits: tipo === 'pieza' ? 1 : 6,
    })
    const matElegido = matNormal.clone()
    // Lo comprado es oscuro: teñirlo por multiplicación no se vería; se aclara hacia el acento.
    matElegido.color = tipo === 'componente' ? new THREE.Color(color).lerp(this.acento, 0.55) : tenido(color, this.acento)
    const idColor = new THREE.Color().setRGB(((colorPick >> 16) & 255) / 255, ((colorPick >> 8) & 255) / 255, (colorPick & 255) / 255, THREE.LinearSRGBColorSpace)
    // La pasada de elegir usa los mismos planos de corte y el mismo desplazamiento de profundidad que la imagen: se
    // elige lo que se ve (donde un tornillo enrasa con la pieza, gana la pieza en las dos).
    const matPick = new THREE.MeshBasicMaterial({
      color: idColor, clippingPlanes: this.planos, toneMapped: false,
      polygonOffset: matNormal.polygonOffset, polygonOffsetFactor: matNormal.polygonOffsetFactor, polygonOffsetUnits: matNormal.polygonOffsetUnits,
    })
    const mallas: THREE.Mesh[] = []
    const plantilla: THREE.Mesh[] = []
    let tri = 0
    for (const g of geos) {
      const m = new THREE.Mesh(g, matNormal)
      m.castShadow = true
      m.userData.cuerpo = id
      mallas.push(m)
      grupo.add(m)
      tri += (g.index ? g.index.count : g.getAttribute('position').count) / 3
      for (const lado of [THREE.BackSide, THREE.FrontSide] as const) {
        const mat = new THREE.MeshBasicMaterial({
          side: lado, depthWrite: false, depthTest: false, colorWrite: false, stencilWrite: true, toneMapped: false,
          stencilFunc: THREE.AlwaysStencilFunc, clippingPlanes: [this.plano],
        })
        const op = lado === THREE.BackSide ? THREE.IncrementWrapStencilOp : THREE.DecrementWrapStencilOp
        mat.stencilFail = op
        mat.stencilZFail = op
        mat.stencilZPass = op
        const s = new THREE.Mesh(g, mat)
        s.visible = false
        s.renderOrder = 10 + this.cuerpos.length * 2
        plantilla.push(s)
        grupo.add(s)
      }
    }
    let aristas: THREE.LineSegments | null = null
    if (tipo !== 'tornillo' && tri <= UMBRAL_ARISTAS_TRIANGULOS) {
      for (const g of geos) {
        const lineas = new THREE.LineSegments(
          new THREE.EdgesGeometry(g, tipo === 'pieza' ? 28 : 40),
          new THREE.LineBasicMaterial({ color: 0x2a3040, transparent: true, opacity: tipo === 'pieza' ? 0.28 : 0.22, clippingPlanes: this.planos, depthWrite: false }),
        )
        lineas.userData.arista = true
        grupo.add(lineas)
        aristas = lineas
      }
    }
    const capa = (c: THREE.Color | number, pick = false) => new THREE.MeshBasicMaterial({
      color: c, stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.ReplaceStencilOp, stencilZFail: THREE.ReplaceStencilOp, stencilZPass: THREE.ReplaceStencilOp,
      side: THREE.DoubleSide, toneMapped: !pick,
    })
    // La sección se ve más oscura que las caras (gris medio en las piezas) para que se lea como corte.
    const tapaNormal = capa(new THREE.Color(color).multiplyScalar(tipo === 'pieza' ? 0.42 : 0.8))
    const tapaElegida = capa(tenido(color, this.acento).multiplyScalar(0.6))
    const tapaPick = capa(idColor, true)
    const tapa = new THREE.Mesh(this.geoTapa, tapaNormal)
    tapa.renderOrder = 10 + this.cuerpos.length * 2 + 1
    tapa.visible = false
    tapa.userData.cuerpo = id
    tapa.onAfterRender = (r) => r.clearStencil()
    this.tapas.add(tapa)
    this.raiz.add(grupo)
    const cuerpo: Cuerpo = {
      id, tipo, grupo, base: base.clone(), mallas, aristas, plantilla, tapa, triangulos: triangulos ?? tri, colorPick,
      matNormal, matElegido, matPick, tapaNormal, tapaElegida, tapaPick,
    }
    this.cuerpos.push(cuerpo)
    this.porId.set(id, cuerpo)
    this.porColor.set(colorPick, cuerpo)
  }

  private vaciar(): void {
    for (const c of this.cuerpos) {
      c.grupo.traverse((o) => {
        if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
          if (!(o instanceof THREE.Mesh) || !c.plantilla.includes(o)) o.geometry.dispose()
          const mats = Array.isArray(o.material) ? o.material : [o.material]
          for (const m of mats) m.dispose()
        }
      })
      for (const m of [c.matNormal, c.matElegido, c.matPick, c.tapaNormal, c.tapaElegida, c.tapaPick]) m.dispose()
      this.raiz.remove(c.grupo)
      this.tapas.remove(c.tapa)
    }
    this.cuerpos = []
    this.porId.clear()
    this.porColor.clear()
  }

  private estadoCamara(): EstadoCamara {
    const c = this.camaraActual()
    return { ...c, near: this.camara.near, far: this.camara.far, arriba: this.arribaDeCamara() }
  }

  /** Cambia el «arriba» de la cámara (los controles de giro lo fijan al crearse: se rehacen). */
  private ponerArribaDeCamara(v: THREE.Vector3): void {
    if (this.camara.up.equals(v)) return
    this.camara.up.copy(v)
    this.controles.dispose()
    this.controles = this.crearControles()
  }

  /** Deja la cámara exactamente como estaba (también sus planos cercano y lejano: la imagen sale igual). */
  private ponerEstadoCamara(c: EstadoCamara): void {
    this.ponerArribaDeCamara(new THREE.Vector3(...c.arriba))
    this.camara.position.set(...c.posicion)
    this.controles.target.set(...c.objetivo)
    this.camara.near = c.near
    this.camara.far = c.far
    this.camara.updateProjectionMatrix()
    this.camara.lookAt(this.controles.target)
    this.pedirDibujo()
  }

  /** La forma sin deformar de la simulación, en líneas finas (una por arista), gris a 0,15 como en render.py. */
  private contornoDe(s: Sim): THREE.LineSegments {
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(s.e.armada.posiciones, 3))
    geo.setIndex(new THREE.BufferAttribute(this.indiceDeAristas(s), 1))
    const original = new THREE.LineSegments(
      geo, new THREE.LineBasicMaterial({ transparent: true, depthWrite: false, clippingPlanes: this.planos }),
    )
    original.renderOrder = 1001
    s.sujeto.add(original)
    return original
  }

  private indiceDeAristas(s: Sim): Uint32Array {
    s.indiceAristas ??= aristasDe(s.e.armada.indices, s.e.armada.posiciones.length / 3)
    return s.indiceAristas
  }

  /** Material de la malla y las flechas: color por vértice tal cual, con o sin las luces de VTK. */
  private materialConLuces(o: THREE.ShaderMaterialParameters = {}): THREE.ShaderMaterial {
    return new THREE.ShaderMaterial({
      vertexShader: VERTICE_SIM, fragmentShader: FRAGMENTO_SIM, vertexColors: true, side: THREE.DoubleSide,
      clipping: true, clippingPlanes: this.planos,
      uniforms: {
        luces: { value: 0 },
        dirLuz: { value: LUCES_VTK.map(([d]) => new THREE.Vector3(...d).normalize()) },
        colorLuz: { value: LUCES_VTK.map(([, i, c]) => new THREE.Vector3(...c).multiplyScalar(i)) },
      },
      ...o,
    })
  }

  private aplicarLuces(s: Sim): void {
    if (s.luces && !s.geo.getAttribute('normal')) s.geo.computeVertexNormals()
    for (const m of s.conLuces) m.uniforms.luces!.value = s.luces ? 1 : 0
  }

  private aplicarAristas(s: Sim): void {
    if (s.verAristas && !s.aristas) {
      const geo = new THREE.BufferGeometry()
      geo.setAttribute('position', s.geo.getAttribute('position'))
      geo.setIndex(new THREE.BufferAttribute(this.indiceDeAristas(s), 1))
      // Como `show_edges` de pyvista: negras.
      s.aristas = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x000000, clippingPlanes: this.planos }))
      s.sujeto.add(s.aristas)
    }
    if (s.aristas) s.aristas.visible = s.verAristas
  }

  /** La malla más N veces el desplazamiento (null: sin deformar), y si se ve la forma sin deformar. */
  private aplicarDeformada(s: Sim, n: number | null, verOriginal: boolean): void {
    const d = s.e.armada.desplazamientos
    const ex = d && n !== null && Number.isFinite(n) && n > 0 ? n : null
    const ver = verOriginal && ex !== null
    const pos = s.geo.getAttribute('position') as THREE.BufferAttribute
    if (ex !== s.exageracion || s.k !== s.kDeformada) {
      s.exageracion = ex
      s.kDeformada = s.k
      // Con la fuerza × k (F1), el desplazamiento real × k con la misma exageración.
      ;(pos.array as Float32Array).set(ex !== null ? deformar(s.e.armada.posiciones, d!, ex * s.k) : s.e.armada.posiciones)
      pos.needsUpdate = true
      s.geo.computeBoundingBox()
      s.geo.computeBoundingSphere()
      // Las luces van con la forma que se ve (pyvista calcula las normales de la deformada).
      if (s.geo.getAttribute('normal')) s.geo.computeVertexNormals()
    }
    s.verOriginal = ver
    if (s.verOriginal && !s.original) {
      s.original = this.contornoDe(s)
      this.colorearMarcas(s)
    }
    if (s.original) s.original.visible = s.verOriginal
  }

  /** Las flechas de las cargas (con su valor al lado) y los puntos de los apoyos, en la forma sin deformar. */
  private ponerFlechasYApoyos(s: Sim, flechas = true, apoyos = true): void {
    const a = s.e.armada
    const cargas = flechas ? (s.e.cargas ?? []) : []
    if (cargas.length > 0) {
      const mat = this.materialConLuces()
      s.conLuces.push(mat)
      const grupo = new THREE.Group()
      const lado = ladoMayor(a.posiciones)
      for (const c of cargas) {
        const f = flechaDeCarga(c.punto, c.vector, lado)
        // Como pv.Arrow: vástago de 0,7 del largo y radio 0,04; punta de 0,3 y radio 0,1.
        const vastago = new THREE.CylinderGeometry(0.04 * f.largo, 0.04 * f.largo, 0.7 * f.largo, 20).translate(0, 0.35 * f.largo, 0)
        const punta = new THREE.ConeGeometry(0.1 * f.largo, 0.3 * f.largo, 20).translate(0, 0.85 * f.largo, 0)
        for (const g of [vastago, punta]) {
          g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(g.getAttribute('position').count * 3).map((_, i) => MAGENTA[i % 3]!), 3))
          const m = new THREE.Mesh(g, mat)
          m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(...f.direccion))
          m.position.set(...f.cola)
          grupo.add(m)
        }
        const el = document.createElement('div')
        el.className = 'visor-etiqueta-carga'
        el.dataset.etiquetaCarga = ''
        el.textContent = textoDeCarga(c, s.k)
        this.host.appendChild(el)
        // Al lado de la mitad de la flecha.
        s.etiquetas.push({ el, donde: new THREE.Vector3(...f.cola).addScaledVector(new THREE.Vector3(...f.direccion), f.largo / 2), carga: c })
      }
      s.flechas = grupo
      s.sujeto.add(grupo)
    }
    for (const m of apoyos ? (s.e.apoyos ?? a.apoyos) : []) {
      const pos: number[] = []
      for (let i = 0; i < m.length; i++) if (m[i]) pos.push(a.posiciones[i * 3]!, a.posiciones[i * 3 + 1]!, a.posiciones[i * 3 + 2]!)
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
      const p = new THREE.Points(g, new THREE.PointsMaterial({
        size: 4, sizeAttenuation: false, transparent: true, opacity: 0.5, depthWrite: false, map: this.disco,
        alphaTest: 0.25, toneMapped: false, clippingPlanes: this.planos,
      }))
      p.renderOrder = 1002
      s.puntos.push(p)
      s.sujeto.add(p)
    }
    this.colorearMarcas(s)
  }

  /**
   * La cámara como en las imágenes de quien simuló: desde `vista.desde`, con `vista.arriba` arriba, y encuadrada como
   * pyvista (lo que se dibuja: la malla, el contorno si se ve, las flechas y los puntos; ver `MEDIO_ALTO_VTK`). Si la
   * ventana es más estrecha que su imagen (1400 × 1000), se encuadra a lo ancho para que quepa lo mismo.
   */
  private vistaDePresentacion(otraDesde?: Vec3, otraArriba?: Vec3): void {
    const s = this.sim
    const pr = s?.e.presentacion
    if (!s || !pr) return
    const vista = otraDesde && otraArriba ? { desde: otraDesde, arriba: otraArriba } : pr.vista
    const caja = this.cajaDeLoQueSeVe(s)
    const giro = new THREE.Matrix3().setFromMatrix4(s.sujeto.matrixWorld)
    const desde = new THREE.Vector3(...vista.desde).applyMatrix3(giro).normalize()
    const arriba = new THREE.Vector3(...vista.arriba).applyMatrix3(giro)
    arriba.addScaledVector(desde, -arriba.dot(desde)).normalize()
    this.ponerArribaDeCamara(arriba)
    this.encuadrarEnElHueco(caja, desde)
    this.encuadreSim = { camara: this.estadoCamara(), rehacer: () => this.vistaDePresentacion(otraDesde, otraArriba) }
    this.pedirDibujo()
  }

  /**
   * Con la pieza sola: la cámara desde `desde` (unitario), encuadrada como pyvista (ver `MEDIO_ALTO_VTK`) en lo que
   * dejan libre los letreros de la página (`marco`), como pyvista en su imagen entera. Lo usan la vista de la
   * simulación, las vistas fijas y «Encuadrar todo» (segunda revisión, H6). Si no queda hueco (ventana mínima), en el
   * que haya. Si así algo de lo dibujado queda bajo los letreros o la escala (una vista en la que la pieza es más ancha
   * que en la de quien simuló, o al abrir con los supuestos cerrados, A2), se aleja hasta que no.
   */
  private encuadrarEnElHueco(caja: THREE.Box3, desde: THREE.Vector3): void {
    const centro = caja.getCenter(new THREE.Vector3())
    const r = Math.max(caja.getSize(new THREE.Vector3()).length() / 2, 1e-3)
    this.aplicarMarco()
    const alto = Math.max(1, this.lienzo.clientHeight)
    const libre = Math.max(alto - this.marco.arriba - this.marco.abajo, 1)
    const aspecto = Math.max(1, this.lienzo.clientWidth) / libre
    const medio = MEDIO_ALTO_VTK * r * (aspecto >= ASPECTO_VTK ? 1 : ASPECTO_VTK / aspecto) * (alto / libre)
    let dist = medio / Math.tan(THREE.MathUtils.degToRad(this.camara.fov / 2))
    this.controles.target.copy(centro)
    for (let i = 0; ; i++) {
      this.camara.position.copy(centro).addScaledVector(desde, dist)
      // Mirando ya hacia el centro (lo que hará controles.update), o algoTapado proyecta con la orientación de antes y,
      // al cambiar de vista, da «tapado» las 40 veces: la pieza acababa 7 veces más lejos (A1-4).
      this.camara.lookAt(centro)
      this.camara.near = Math.max(dist / 200, 0.01)
      this.camara.far = dist * 20
      this.camara.updateProjectionMatrix()
      if (!this.sim || i >= 40 || !this.algoTapado(this.sim)) break
      dist *= 1.05
    }
    this.controles.update()
    this.pedirDibujo()
  }

  /**
   * ¿Algún vértice de lo que dibuja la simulación (malla, flechas, puntos) cae fuera del hueco que dejan los letreros
   * (`marco`) o bajo la escala (`escalaEncima`)? En píxeles CSS del lienzo, con la cámara de ahora.
   */
  private algoTapado(s: Sim): boolean {
    this.raiz.updateMatrixWorld(true)
    this.camara.updateMatrixWorld()
    const w = this.lienzo.clientWidth
    const h = this.lienzo.clientHeight
    const e = this.escalaEncima
    const p = new THREE.Vector3()
    const tapado = (pos: THREE.BufferAttribute | THREE.InterleavedBufferAttribute, m: THREE.Matrix4) => {
      for (let i = 0; i < pos.count; i++) {
        p.fromBufferAttribute(pos, i).applyMatrix4(m).project(this.camara)
        const x = ((p.x + 1) / 2) * w
        const y = ((1 - p.y) / 2) * h
        if (x < 0 || x > w || y < this.marco.arriba || y > h - this.marco.abajo || (e && x > e.izquierda && y < e.abajo)) return true
      }
      return false
    }
    const partes: THREE.Object3D[] = [s.malla, ...s.puntos]
    s.flechas?.traverse((o) => { if (o instanceof THREE.Mesh) partes.push(o) })
    return partes.some((o) => o instanceof THREE.Mesh || o instanceof THREE.Points ? tapado(o.geometry.getAttribute('position'), o.matrixWorld) : false)
  }

  /** Con la pieza sola, el centro de la imagen baja (o sube) al centro de lo que dejan libre los letreros. */
  private aplicarMarco(): void {
    const w = this.lienzo.clientWidth
    const h = this.lienzo.clientHeight
    const dy = this.sim?.modo === 'sola' && w > 0 && h > 0 ? (this.marco.arriba - this.marco.abajo) / 2 : 0
    this.marco.dy = dy
    if (dy === 0) this.camara.clearViewOffset()
    else this.camara.setViewOffset(w, h, 0, -dy, w, h)
  }

  /** La malla, el contorno si se ve, las flechas y los puntos de los apoyos (lo que encuadra pyvista). */
  private cajaDeLoQueSeVe(s: Sim): THREE.Box3 {
    this.raiz.updateMatrixWorld(true)
    const caja = new THREE.Box3().setFromObject(s.malla)
    for (const o of [s.original?.visible ? s.original : null, s.flechas, ...s.puntos]) if (o) caja.union(new THREE.Box3().setFromObject(o))
    return caja
  }

  private actualizarEtiquetas(): void {
    const s = this.sim
    if (!s || s.etiquetas.length === 0) return
    const w = this.lienzo.clientWidth
    const h = this.lienzo.clientHeight
    for (const { el, donde } of s.etiquetas) {
      const v = donde.clone().applyMatrix4(s.sujeto.matrixWorld).project(this.camara)
      const fuera = v.z > 1 || Math.abs(v.x) > 1 || Math.abs(v.y) > 1 || !this.visibleTrasCorte(donde.clone().applyMatrix4(s.sujeto.matrixWorld))
      el.hidden = fuera
      el.style.left = `${((v.x + 1) / 2) * w}px`
      el.style.top = `${((1 - v.y) / 2) * h}px`
    }
  }

  /** Colores de la simulación con el campo elegido: la escala va del mínimo al tope (o al máximo si no hay tope). */
  private pintarCampo(): void {
    const s = this.sim
    if (!s) return
    const col = s.geo.getAttribute('color') as THREE.BufferAttribute
    const arr = col.array as Float32Array
    const c = s.e.armada.campos[s.campo]
    if (!c) {
      arr.fill(new THREE.Color(COLOR_PIEZA).r)
    } else {
      const idx = indicesDeColor(c.valores, s.escala ?? escalaCotejada(c.campo, c.medido), s.k)
      for (let i = 0; i < idx.length; i++) {
        const k = idx[i]! * 3
        arr[i * 3] = TURBO_SRGB[k]!
        arr[i * 3 + 1] = TURBO_SRGB[k + 1]!
        arr[i * 3 + 2] = TURBO_SRGB[k + 2]!
      }
    }
    col.needsUpdate = true
  }

  /** Cuelga la simulación de su pieza (sistema «pieza»: con su colocación; «conjunto»: deshaciéndola) o de la raíz. */
  private engancharSim(s: Sim): void {
    // Sola (§9.8): en el sistema de su malla, en la raíz.
    if (s.modo === 'sola') {
      s.sujeto.matrix.identity()
      this.raiz.add(s.sujeto)
      s.sujeto.matrixWorldNeedsUpdate = true
      return
    }
    const c = s.e.pieza !== null ? this.porId.get(s.e.pieza) : undefined
    if (c) {
      s.sujeto.matrix.copy(s.e.sistema === 'part' ? new THREE.Matrix4() : c.base.clone().invert())
      c.grupo.add(s.sujeto)
    } else {
      s.sujeto.matrix.copy(s.e.sistema === 'part' && s.e.colocacion ? new THREE.Matrix4().fromArray(matrizColocacion(s.e.colocacion)) : new THREE.Matrix4())
      this.raiz.add(s.sujeto)
    }
    s.sujeto.matrixWorldNeedsUpdate = true
  }

  /** Quita la simulación sin tocar la cámara ni los cuerpos (quien llama los repone). */
  private quitarSim(): void {
    const s = this.sim
    if (!s) return
    this.sim = null
    this.encuadreSim = null
    s.sujeto.removeFromParent()
    this.tapas.remove(s.tapa)
    s.geo.dispose()
    s.original?.geometry.dispose()
    s.aristas?.geometry.dispose()
    s.flechas?.traverse((o) => { if (o instanceof THREE.Mesh) o.geometry.dispose() })
    for (const p of s.puntos) p.geometry.dispose()
    for (const { el } of s.etiquetas) el.remove()
    for (const m of [
      s.malla.material, s.original?.material, s.aristas?.material, s.tapa.material, ...s.plantilla.map((p) => p.material), ...s.conLuces,
      ...s.puntos.map((p) => p.material),
    ]) (m as THREE.Material | undefined)?.dispose()
    for (const f of this.oyentesValor) f(null)
  }

  private cajaDe(cuerpos: Cuerpo[]): THREE.Box3 {
    const b = new THREE.Box3()
    for (const c of cuerpos) for (const m of c.mallas) b.expandByObject(m)
    return b
  }

  private colocarSueloYLuz(): void {
    if (this.caja.isEmpty()) {
      this.suelo.visible = false
      return
    }
    const centro = this.caja.getCenter(new THREE.Vector3())
    const tam = this.caja.getSize(new THREE.Vector3())
    const radio = Math.max(tam.length() / 2, 1)
    // El suelo: perpendicular a «arriba», un poco por debajo del punto más bajo.
    const bajo = Math.min(
      ...[this.caja.min, this.caja.max].flatMap((p) => [p.x * this.arriba.x + p.y * this.arriba.y + p.z * this.arriba.z]),
    )
    const centroSuelo = centro.clone().addScaledVector(this.arriba, bajo - centro.dot(this.arriba) - radio * 0.01)
    this.suelo.position.copy(centroSuelo)
    this.suelo.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), this.arriba)
    // Un disco que cabe dentro de lo que ve la cámara de la sombra (±1,6·radio): fuera de ella la sombra de varianza
    // deja una raya tenue en el borde, y con el suelo más pequeño ese borde no llega a dibujarse.
    this.suelo.scale.setScalar(radio * 2.8)
    this.suelo.visible = this.sim?.modo !== 'sola'
    const lateral = direccionesDeVista(this.arriba)
    // Luz casi cenital: la sombra cae debajo, como una sombra de contacto, no como una mancha alargada.
    this.luz.position.copy(centro).addScaledVector(this.arriba, radio * 3).addScaledVector(lateral.frente, radio * 0.45).addScaledVector(lateral.lado, -radio * 0.3)
    this.luz.target.position.copy(centro)
    this.luz.target.updateMatrixWorld()
    const cam = this.luz.shadow.camera
    cam.left = -radio * 1.6
    cam.right = radio * 1.6
    cam.top = radio * 1.6
    cam.bottom = -radio * 1.6
    cam.near = radio * 0.5
    cam.far = radio * 6
    cam.updateProjectionMatrix()
  }

  private aplicarEleccion(): void {
    // Con una simulación abierta: su pieza no se dibuja (la sustituye), lo demás va atenuado y sin aristas; con la
    // pieza sola (§9.8), no se dibuja nada del conjunto (ni el suelo).
    const simulada = this.sim?.e.pieza ?? null
    const sola = this.sim?.modo === 'sola'
    this.suelo.visible = !sola && !this.caja.isEmpty()
    for (const c of this.cuerpos) {
      c.grupo.visible = !sola
      const el = c.id === this.elegido
      for (const m of c.mallas) {
        m.material = this.sim && c.id !== simulada ? this.matTenue : el ? c.matElegido : c.matNormal
        m.visible = !(this.sim && c.id === simulada)
      }
      c.tapa.material = el ? c.tapaElegida : c.tapaNormal
      c.grupo.traverse((o) => { if (o.userData.arista) o.visible = !this.sim })
    }
  }

  private aplicarCorte(): void {
    this.planos.length = 0
    // Con la pieza sola, el corte va por su caja (el conjunto no se ve).
    const caja = this.sim?.modo === 'sola' ? new THREE.Box3().setFromObject(this.sim.malla) : this.caja
    const activo = this.corte !== null && !caja.isEmpty()
    if (activo) {
      const c = this.corte!
      const eje = EJES[c.eje]
      const min = caja.min.getComponent('xyz'.indexOf(c.eje))
      const max = caja.max.getComponent('xyz'.indexOf(c.eje))
      const pos = min + (max - min) * Math.min(1, Math.max(0, c.fraccion))
      // Se quita lo que queda por encima del plano (o por debajo, invertido).
      if (c.invertir) this.plano.set(eje.clone(), -pos)
      else this.plano.set(eje.clone().negate(), pos)
      this.planos.push(this.plano)
      const centro = caja.getCenter(new THREE.Vector3())
      const radio = Math.max(caja.getSize(new THREE.Vector3()).length(), 1)
      // Con una simulación, solo ella lleva tapa: lo atenuado se corta sin tapar la sección.
      const conTapa = [
        ...this.cuerpos.map((cu) => ({ tapa: cu.tapa, plantilla: cu.plantilla, si: !this.sim })),
        ...(this.sim ? [{ tapa: this.sim.tapa, plantilla: this.sim.plantilla, si: true }] : []),
      ]
      for (const cu of conTapa) {
        const t = cu.tapa
        t.position.copy(centro).setComponent('xyz'.indexOf(c.eje), pos)
        t.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), eje)
        t.scale.setScalar(radio * 2)
        t.updateMatrixWorld()
        t.visible = cu.si
        for (const s of cu.plantilla) s.visible = cu.si
      }
    } else {
      for (const cu of [...this.cuerpos, ...(this.sim ? [this.sim] : [])]) {
        cu.tapa.visible = false
        for (const s of cu.plantilla) s.visible = false
      }
    }
  }

  private visibleTrasCorte(p: THREE.Vector3): boolean {
    return this.planos.every((pl) => pl.distanceToPoint(p) >= -1e-6)
  }

  private ajustarTamano(): void {
    const w = Math.max(1, this.host.clientWidth)
    const h = Math.max(1, this.host.clientHeight)
    this.renderer.setSize(w, h, false)
    this.lienzo.style.width = `${w}px`
    this.lienzo.style.height = `${h}px`
    this.camara.aspect = w / h
    this.camara.updateProjectionMatrix()
    this.aplicarMarco()
    this.pedirDibujo()
  }

  private pedirDibujo(): void {
    if (this.pendiente || this.destruido) return
    this.pendiente = requestAnimationFrame(() => {
      this.pendiente = 0
      this.dibujar()
    })
  }

  private dibujar(): void {
    if (this.destruido) return
    this.renderer.render(this.escena, this.camara)
    const el = this.elegido && !this.sim ? this.porId.get(this.elegido) : undefined
    if (el) this.dibujarContorno(el)
    this.dibujos++
    this.actualizarGizmoYRegla()
    this.actualizarEtiquetas()
    for (const f of this.oyentesDibujo) f()
  }

  /** Contorno fino en el acento alrededor de lo que se ve del cuerpo elegido (también contra otras piezas). */
  private dibujarContorno(c: Cuerpo): void {
    const tam = this.renderer.getDrawingBufferSize(new THREE.Vector2())
    if (this.ids.width !== tam.x || this.ids.height !== tam.y) this.ids.setSize(tam.x, tam.y)
    this.conMaterialesDeId(() => {
      this.renderer.setRenderTarget(this.ids)
      this.renderer.clear()
      this.renderer.render(this.escena, this.camara)
      this.renderer.setRenderTarget(null)
    })
    const pr = this.renderer.getPixelRatio()
    const u = this.matContorno.uniforms
    ;(u.paso!.value as THREE.Vector2).set((1.25 * pr) / tam.x, (1.25 * pr) / tam.y)
    ;(u.id!.value as THREE.Vector3).set(((c.colorPick >> 16) & 255) / 255, ((c.colorPick >> 8) & 255) / 255, (c.colorPick & 255) / 255)
    const auto = this.renderer.autoClear
    this.renderer.autoClear = false
    this.renderer.render(this.escenaContorno, this.camaraPlana)
    this.renderer.autoClear = auto
  }

  /** Cambia cada cuerpo a su color de identidad (sin luces ni sombras ni aristas), hace `f` y lo deja como estaba. */
  private conMaterialesDeId<T>(f: () => T): T {
    const cambios: [THREE.Mesh, THREE.Material | THREE.Material[]][] = []
    const ocultos: THREE.Object3D[] = []
    for (const c of this.cuerpos) {
      for (const m of c.mallas) {
        cambios.push([m, m.material])
        m.material = c.matPick
      }
      cambios.push([c.tapa, c.tapa.material])
      c.tapa.material = c.tapaPick
      if (c.aristas && c.aristas.visible) {
        ocultos.push(c.aristas)
        c.aristas.visible = false
      }
    }
    if (this.suelo.visible) { ocultos.push(this.suelo); this.suelo.visible = false }
    // La simulación (con luces, sus colores pueden caer en el de un cuerpo): en negro; sus flechas, fuera.
    if (this.sim) {
      cambios.push([this.sim.malla, this.sim.malla.material])
      this.sim.malla.material = this.matSimPick
      if (this.sim.flechas?.visible) { ocultos.push(this.sim.flechas); this.sim.flechas.visible = false }
    }
    const fondoAntes = this.renderer.getClearColor(new THREE.Color()).getHex()
    this.renderer.setClearColor(0x000000, 1)
    try {
      return f()
    } finally {
      this.renderer.setClearColor(fondoAntes, 1)
      for (const [m, mat] of cambios) m.material = mat
      for (const o of ocultos) o.visible = true
    }
  }

  private actualizarGizmoYRegla(): void {
    // Ejes: la proyección de X, Y, Z en pantalla, en gris; la letra en la punta.
    const q = this.camara.quaternion.clone().invert()
    const partes: string[] = []
    const ejes: [string, THREE.Vector3][] = [['X', EJES.x], ['Y', EJES.y], ['Z', EJES.z]]
    const proyectados = ejes.map(([n, v]) => {
      const p = v.clone().applyQuaternion(q)
      return { n, x: p.x * 19, y: -p.y * 19, z: p.z }
    }).sort((a, b) => a.z - b.z)
    for (const e of proyectados) {
      const op = (0.45 + 0.55 * (e.z + 1) / 2).toFixed(2)
      partes.push(`<line x1="0" y1="0" x2="${e.x.toFixed(1)}" y2="${e.y.toFixed(1)}" stroke="currentColor" stroke-width="1.1" stroke-linecap="round" opacity="${op}"/>`)
      partes.push(`<text x="${(e.x * 1.32).toFixed(1)}" y="${(e.y * 1.32 + 3).toFixed(1)}" text-anchor="middle" font-size="8.5" fill="currentColor" opacity="${op}">${e.n}</text>`)
    }
    this.gizmo.innerHTML = partes.join('')
    // Regla: milímetros por píxel a la distancia del objetivo.
    const h = this.host.clientHeight || 1
    const dist = this.camara.position.distanceTo(this.controles.target)
    const mmPorPx = (2 * dist * Math.tan(THREE.MathUtils.degToRad(this.camara.fov) / 2)) / h
    const bonitos = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
    const largo = bonitos.find((b) => b / mmPorPx >= 70) ?? bonitos[bonitos.length - 1]!
    const px = largo / mmPorPx
    this.regla.style.setProperty('--largo', `${px.toFixed(1)}px`)
    this.regla.dataset.mm = String(largo)
    this.regla.textContent = `${numero(largo)} mm`
  }

  private readonly alBajar = (e: PointerEvent): void => {
    if (e.button !== 0) return
    this.abajo = { x: e.clientX, y: e.clientY, t: performance.now() }
  }

  private readonly alSubir = (e: PointerEvent): void => {
    if (e.button !== 0 || !this.abajo) return
    const d = Math.hypot(e.clientX - this.abajo.x, e.clientY - this.abajo.y)
    const dt = performance.now() - this.abajo.t
    this.abajo = null
    // Con una simulación abierta, pulsar no elige (lo de alrededor está atenuado; el valor sale al pasar el ratón).
    if (d > 4 || dt > 800 || this.sim) return
    const rect = this.lienzo.getBoundingClientRect()
    const c = this.cuerpoEn(e.clientX - rect.left, e.clientY - rect.top)
    this.elegir(c ? c.id : null)
    for (const f of this.oyentesElegir) f(c ? c.id : null, c ? c.tipo : null)
  }

  private readonly alPasar = (e: PointerEvent): void => {
    if (!this.sim || this.oyentesValor.length === 0) return
    const rect = this.lienzo.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    this.ultimoPaso = { x, y }
    if (this.pasoPendiente) cancelAnimationFrame(this.pasoPendiente)
    this.pasoPendiente = requestAnimationFrame(() => {
      this.pasoPendiente = 0
      const v = this.valorEn(x, y)
      for (const f of this.oyentesValor) f(v)
    })
  }

  private readonly alSalir = (): void => {
    if (this.pasoPendiente) cancelAnimationFrame(this.pasoPendiente)
    this.pasoPendiente = 0
    this.ultimoPaso = null
    for (const f of this.oyentesValor) f(null)
  }

  /** El cuerpo que se ve en el píxel (x, y) del lienzo (píxeles CSS), por su color de identidad. */
  cuerpoEn(x: number, y: number): Cuerpo | null {
    if (this.cuerpos.length === 0) return null
    const w = this.lienzo.clientWidth
    const h = this.lienzo.clientHeight
    const pr = this.renderer.getPixelRatio()
    const px = new Uint8Array(4)
    this.conMaterialesDeId(() => {
      this.camara.setViewOffset(w * pr, h * pr, Math.floor(x * pr), Math.floor((y - this.marco.dy) * pr), 1, 1)
      this.renderer.setRenderTarget(this.pick)
      this.renderer.clear()
      this.renderer.render(this.escena, this.camara)
      this.renderer.readRenderTargetPixels(this.pick, 0, 0, 1, 1, px)
      this.renderer.setRenderTarget(null)
      this.aplicarMarco()
    })
    this.pedirDibujo()
    const id = (px[0]! << 16) | (px[1]! << 8) | px[2]!
    return this.porColor.get(id) ?? null
  }
}

/** Geometría de una caja o un cilindro de una ficha (o de un tornillo), en su sistema. */
export function geometriaDePrimitiva(p: Primitiva): THREE.BufferGeometry {
  if (p.tipo === 'caja') {
    const tam = [0, 1, 2].map((i) => p.max[i]! - p.min[i]!)
    const g = new THREE.BoxGeometry(tam[0], tam[1], tam[2])
    g.translate((p.min[0] + p.max[0]) / 2, (p.min[1] + p.max[1]) / 2, (p.min[2] + p.max[2]) / 2)
    g.deleteAttribute('uv')
    return g
  }
  const g = new THREE.CylinderGeometry(p.radio, p.radio, p.largo, p.radio < 2 ? 20 : 48, 1, false)
  g.deleteAttribute('uv')
  // CylinderGeometry va a lo largo de +Y y centrado: se lleva a «desde la base, a lo largo del eje».
  g.translate(0, p.largo / 2, 0)
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(...p.eje).normalize())
  g.applyQuaternion(q)
  g.translate(p.base[0], p.base[1], p.base[2])
  return g
}
