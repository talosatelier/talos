// The 3D viewer of «Electronics» (three.js): the boards and the cables in colour, inside the mechanics, which is seen through. Millimetres,
// in the frame of the assembly, Z up. It draws only when something changes and gives everything back on closing.

import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { matrizColocacion, type Colocacion } from '../../dominio/colocacion.ts'
import { leerStlBinario, type MallaLeida } from '../../dominio/stl.ts'
import type { Component, Function, Part, Selection, Shown, Vec3 } from '../types.ts'
import { drawBoard, faceGeometry, paintFace, printOf, type BoardDrawn, type Face } from './board.ts'
import { drawCables, pinPlace, type CablesDrawn, type Plug } from './cables.ts'
import { colourOf, own } from './colours.ts'
import { approximate, gripOf, unkeyed, unshaped } from './connectors.ts'
import { Ghost, ORDER } from './ghost.ts'
import { CAN_OHMS, drawResistor, drawShape, isResistor, readModel } from './model.ts'
import { cableBehind, cableNumbers, cablePaint, cableShadow, facePaint, numberPaint, ROWS, Shared, solidPaint } from './paint.ts'
import { boundsOf, frameOf, splitPin, still, wayAt } from './places.ts'
import type { Remark } from './remarks.ts'
import { Solid } from './solid.ts'
import { Studio } from './studio.ts'
import { drawnFor, firstMet, sharedWay, socketsOf, touchedFace, touchedSolid, type Met, type Socket, type Touched } from './under.ts'

/** What lights up with what is chosen (it is worked out by `related.ts`). `pins`: `component:pin`. */
export interface Related { components: ReadonlySet<string>; pins: ReadonlySet<string>; nets: ReadonlySet<string>; wires: ReadonlySet<string> }

export interface Layers {
  /** The functions whose wires are seen; null, all. */
  functions: ReadonlySet<Function> | null
  /** The voltages whose wires are seen, as `Net.voltage_v` says them (null in the set: those not known); null, all. */
  voltages: ReadonlySet<number | null> | null
  mechanics: boolean
  /** The wires as they are bought (`insulation`, the default) or each one in the colour of its function. */
  colours?: 'insulation' | 'function'
}

/** A body of the mechanics: its mesh, already read, and where it goes. */
export interface Body { id: string; mesh: MallaLeida; placement?: Colocacion | null }

/** What `open` answers: the files that could not be read, what is not drawn as the design says it, and if some shape follows no drawing of its maker. */
export interface Drawing { failed: string[]; said: Remark[]; approximate: boolean }

/** What is under the pointer. `connector`: it is on that one of the component, and on which of its ways is not known for certain. */
export type Pointed = Selection & { connector?: string }

export type View = 'front' | 'side' | 'top' | 'iso'

export interface ViewerOptions {
  /** What a screen reader says of the canvas. */
  label?: string
}

const UP = new THREE.Vector3(0, 0, 1)
const VIEWS: Record<View, Vec3> = { front: [0, -1, 0.06], side: [1, 0, 0.06], top: [0, 0, 1], iso: [0.72, -0.8, 0.5] }
/** The lines along which something is said: a light runs along them. */
const BUSES: ReadonlySet<Function> = new Set<Function>(['i2c', 'spi', 'uart', 'usb', 'can', 'rs485', 'servo'])
const PULSE_MM_S = 95
/** How far the parts go when they are taken apart, for each millimetre they are from the middle. */
const APART = 0.75
/** The way of a connector is pointed at only if it is at least this wide on the screen: from far, it is the whole board. */
const GRIP_PX = 7
const PICK = 9
/** Half of the ring on a pin that is lit. */
const RING_PX = 8.5
/** How much nearer than any other ring the one that is meant has to be. */
const APART_PX = 3
/** The tip of a pointer, in px around its point: all that it is on has to be of one way, or none is said. */
const TIP: readonly (readonly [number, number])[] = [[1.5, 0], [-1.5, 0], [0, 1.5], [0, -1.5], [1, 1], [-1, 1], [1, -1], [-1, -1]]
/** Half of the 24 px that something to be pressed has to have. */
const NEAR_PX = 12
const GLIDE_MS = 420
/** The camera is never nearer than this to what it looks at: from no distance there is nowhere to look. */
const NEAREST_MM = 5
interface Pose { target: THREE.Vector3; away: THREE.Vector3 }

interface Drawn {
  c: Component
  part: Part
  /** Goes with its body when all is taken apart. */
  group: THREE.Group
  /** The same, where what is under the pointer is looked for. */
  twin: THREE.Group
  lit: { value: number }
  hot: { value: number }
  number: number
  apart: THREE.Vector3
  /** In the assembly, without taking it apart. */
  sphere: THREE.Sphere
}

/** `ways`: of which way of its connector each triangle of its solid is (`Solid.ways`). */
interface PartDrawn { solid: THREE.BufferGeometry; ways: readonly number[]; faces: { face: Face; geometry: THREE.BufferGeometry; texture: THREE.Texture; area: ReturnType<typeof printOf>; colour: string }[]; sphere: THREE.Sphere; sockets: Socket[] }

export class WiringViewer {
  readonly canvas: HTMLCanvasElement
  /** How many times it has drawn (at rest it does not go up). */
  frames = 0
  /** A click, or a tap: what is under it, or null on nothing. It chooses nothing by itself: `select` does. */
  onPick: (what: Selection | null) => void = () => {}
  /** The pointer goes over something else, or over nothing. */
  onHover: (what: Pointed | null) => void = () => {}
  /** The graphics card has let go of the 3D, and nothing of it is seen (`true`); or it is back, and drawn again (`false`). */
  onLost: (lost: boolean) => void = () => {}
  private readonly renderer: THREE.WebGLRenderer
  private readonly scene = new THREE.Scene()
  private readonly camera = new THREE.PerspectiveCamera(30, 1, 1, 10000)
  private readonly controls: OrbitControls
  private readonly studio: Studio
  private readonly ghosts = new Ghost()
  private readonly shared = new Shared()
  private readonly things = new THREE.Group()
  private readonly numbers = new THREE.Scene()
  /** The scene of the numbers, as big as the canvas: it is drawn again only if what it shows has changed. */
  private readonly target = new THREE.WebGLRenderTarget(PICK, PICK)
  /** The camera and the `version` that `target` was drawn with. */
  private counted: number[] = []
  /** Goes up when something is put, taken away, moved or hidden. */
  private version = 0
  private readonly pinMarks: THREE.Points
  private readonly probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  private readonly sizes: ResizeObserver
  private readonly theme: MutationObserver
  private readonly calm = window.matchMedia('(prefers-reduced-motion: reduce)')
  private opened: Shown | null = null
  private drawn = new Map<string, Drawn>()
  private partsDrawn = new Map<string, PartDrawn>()
  private cables: CablesDrawn | null = null
  private cableMesh: THREE.Mesh | null = null
  /** The wires that are chosen, seen through what is before them. */
  private readonly behind = new THREE.Group()
  /** The ways with a ring on them. */
  private rings: { id: string; at: THREE.Vector3; wide: number }[] = []
  private bodies = new Map<string, THREE.Vector3>()
  private centre = new THREE.Vector3()
  /** A ball around everything; null if it has to be worked out again. */
  private whole: THREE.Sphere | null = null
  private chosen: { what: Selection | null; related: Related | null } = { what: null, related: null }
  private shown: Layers = { functions: null, voltages: null, mechanics: true }
  private over: string | null = null
  private overConnector: string | undefined
  private pointer: { x: number; y: number } | null = null
  private down: { x: number; y: number } | null = null
  private running = false
  /** There is some wire along which the light is seen to run. */
  private flowing = false
  /** Which wires are not hidden by the layers. */
  private seen: boolean[] = []
  private size = { w: 0, h: 0 }
  /** Nobody has moved the camera since the design was opened: it is framed again if something more comes, or if its place changes. */
  private untouched = false
  private trip: { a: Pose; b: Pose; since: number } | null = null
  private turn = 0
  private bodiesTurn = 0
  private asked = 0
  private last = 0
  private stale = { shadow: true, floor: true }
  private closed = false
  private paints: THREE.Material[] = []

  private readonly host: HTMLElement

  constructor(host: HTMLElement, options: ViewerOptions = {}) {
    this.host = host
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    this.renderer.toneMapping = THREE.NeutralToneMapping
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFShadowMap
    this.renderer.shadowMap.autoUpdate = false
    this.canvas = this.renderer.domElement
    this.canvas.className = 'visor-lienzo'
    this.canvas.setAttribute('role', 'img')
    if (options.label) this.canvas.setAttribute('aria-label', options.label)
    host.appendChild(this.canvas)

    this.studio = new Studio(this.renderer, this.scene)
    this.pinMarks = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({ size: 17, sizeAttenuation: false, vertexColors: true, map: ringTexture(), transparent: true, depthTest: false, depthWrite: false }))
    this.pinMarks.renderOrder = ORDER.pins
    this.pinMarks.frustumCulled = false
    this.pinMarks.visible = false
    this.behind.visible = false
    this.scene.add(this.studio.group, this.things, this.behind, this.ghosts.group, this.pinMarks)

    this.camera.up.copy(UP)
    this.camera.position.set(600, -700, 500)
    this.controls = new OrbitControls(this.camera, this.canvas)
    this.controls.enableDamping = false
    this.controls.screenSpacePanning = true
    this.controls.zoomToCursor = true
    this.controls.rotateSpeed = 0.9
    this.controls.addEventListener('change', this.moved)
    this.controls.addEventListener('start', () => { this.trip = null; this.untouched = false }) // whoever takes it, has it

    this.canvas.addEventListener('pointermove', this.onMove)
    this.canvas.addEventListener('pointerleave', this.onLeave)
    this.canvas.addEventListener('pointerdown', this.onDown)
    this.canvas.addEventListener('pointerup', this.onUp)
    this.canvas.addEventListener('webglcontextlost', this.contextGone)
    // After three's own listener, which was put there when the renderer was made.
    this.canvas.addEventListener('webglcontextrestored', this.contextBack)
    this.calm.addEventListener('change', this.draw)
    this.sizes = new ResizeObserver(() => this.fitCanvas())
    this.sizes.observe(host)
    this.theme = new MutationObserver(() => this.takeTheme())
    this.theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-tema', 'data-acento'] })
    this.takeTheme()
    this.fitCanvas()
  }

  // ---------------------------------------------------------------- what is seen

  /**
   * Draws a design. `load` gives the bytes of a file of the preview folder (`opened.models`, and `opened.mechanics` if it has any). It is
   * done when all is on screen; a file that cannot be read, or something that cannot be drawn, does not stop the others, and is in what it answers.
   */
  async open(opened: Shown, load: (file: string) => Promise<ArrayBuffer>): Promise<Drawing> {
    const first = this.opened === null || this.opened.design.id !== opened.design.id
    const turn = ++this.turn
    const failed: string[] = []
    const said: Remark[] = []
    const answer = { failed, said, approximate: false }
    const models = new Map<string, (s: Solid) => void>()
    const read = async <T>(file: string, how: (bytes: ArrayBuffer) => T | Promise<T>): Promise<T | null> => {
      try {
        return await how(await load(file))
      } catch {
        failed.push(file)
        return null
      }
    }
    const used = new Set(opened.design.components.map((c) => c.part))
    await Promise.all(Object.entries(opened.models).filter(([id]) => used.has(id)).map(async ([id, file]) => {
      const model = await read(file, readModel)
      if (model) models.set(id, model)
    }))
    if (this.closed || turn !== this.turn) return answer
    this.clear()
    this.opened = opened
    for (const c of opened.design.components) {
      const part = own(opened.parts, c.part)
      try {
        if (part) this.addComponent(c, part, models.get(part.id) ?? null)
      } catch {
        said.push({ why: 'failed', kind: 'component', id: c.id })
      }
    }
    this.addCables(opened)
    said.push(...this.cables!.said, ...this.shapeless(new Set(models.keys())))
    answer.approximate = this.cables!.plugs.length > 0 || [...this.drawn.values()].some((d) => d.part.board !== null && !models.has(d.part.id) && d.part.connectors.some(approximate))
    this.refresh()
    if (first) this.untouched = true
    this.reframe()
    const bodies = ++this.bodiesTurn
    for (const m of opened.mechanics) {
      const mesh = await read(m.file, leerStlBinario)
      if (this.closed || bodies !== this.bodiesTurn) return answer
      if (mesh) this.addBody({ id: m.id, mesh }, said)
      await breath()
      if (this.closed || bodies !== this.bodiesTurn) return answer
    }
    this.placeBodies()
    this.reframe()
    return answer
  }

  private addBody(b: Body, said: Remark[]): void {
    try {
      this.ghosts.add(b.id, b.mesh, b.placement ? new THREE.Matrix4().fromArray(matrizColocacion(b.placement)) : null)
    } catch {
      said.push({ why: 'failed', kind: 'body', id: b.id })
    }
  }

  /** What nobody has drawn, of each component: one without a shape, a connector without a body, or one whose poles are not known. */
  private shapeless(modelled: ReadonlySet<string>): Remark[] {
    const plugged = new Set(this.cables!.plugs.map((p) => `${p.component}:${p.connector}`))
    return [...this.drawn.values()].flatMap(({ c, part }): Remark[] => {
      const own = !modelled.has(part.id)
      const nothing = own && part.board === null && part.shapes.length === 0
      return [...(nothing ? [{ why: 'unshaped', kind: 'component', id: c.id } as const] : []), ...part.connectors.flatMap((k): Remark[] => {
        const id = `${c.id}:${k.id}`
        const why = plugged.has(id) || (part.board !== null && own) ? unkeyed(part, k) : null
        return [...(own && !nothing && unshaped(k, part) ? ['unshaped' as const] : []), ...(why ? [why] : [])].map((w) => ({ why: w, kind: 'connector', id }))
      })]
    })
  }

  /**
   * The mechanics of the open assembly, in place of that of the preview. It is done when all of it is drawn: a body is some milliseconds of
   * work, and the page answers between them. After `open`, that begins from nothing. Answers which ones could not be drawn.
   */
  async mechanics(bodies: Body[]): Promise<Remark[]> {
    const said: Remark[] = []
    const turn = ++this.bodiesTurn
    this.ghosts.clear()
    let since = performance.now()
    for (const b of bodies) {
      this.addBody(b, said)
      if (performance.now() - since < 12) continue
      await breath()
      if (this.closed || turn !== this.bodiesTurn) return said
      since = performance.now()
    }
    this.placeBodies()
    this.reframe()
    return said
  }

  /** What is chosen, in full colour with what goes with it; the rest is dimmed, and is still seen. */
  select(what: Selection | null, related: Related | null = null): void {
    this.chosen = { what, related }
    this.refresh()
  }

  layers(l: Layers): void {
    this.shown = l
    this.whole = null
    this.version++
    this.ghosts.group.visible = l.mechanics
    this.stale.shadow = this.stale.floor = true
    this.refresh()
  }

  /** How much of the mechanics is seen: from 0.05 to 0.25. */
  ghost(opacity: number): void {
    this.ghosts.opacity(opacity)
    this.draw()
  }

  /** Takes the parts of the mechanics away from the middle, with what each one carries: from 0 to 1. */
  explode(amount: number): void {
    this.shared.apart.value = Math.min(1, Math.max(0, amount))
    this.applyApart()
    this.draw()
  }

  /** A light that runs along the buses. With «reduce motion» it stays still. */
  flow(on: boolean): void {
    this.running = on
    this.refresh()
  }

  // ---------------------------------------------------------------- camera

  view(v: View): void {
    this.glide(() => { this.frame(new THREE.Vector3(...VIEWS[v])) })
  }

  private reframe(): void {
    if (this.untouched && this.host.clientWidth > 1) this.frame(new THREE.Vector3(...VIEWS.iso))
  }

  /** Goes to where `put` leaves the camera, without a jump: one sees where one is going. With «reduce motion», at once. */
  private glide(put: () => void): void {
    this.arrive()
    this.untouched = false
    const pose = (): Pose => ({ target: this.controls.target.clone(), away: this.camera.position.clone().sub(this.controls.target) })
    const a = pose()
    put()
    const b = pose()
    if (this.calm.matches || (a.target.distanceTo(b.target) < 0.01 && a.away.distanceTo(b.away) < 0.01)) return
    this.trip = { a, b, since: -1 }
    this.pose(a)
  }

  private pose(p: Pose): void {
    this.controls.target.copy(p.target)
    this.camera.position.copy(p.target).add(p.away)
    this.controls.update()
    this.moved()
  }

  /** The camera, on its way. */
  private step(now: number): void {
    const trip = this.trip
    if (!trip) return
    if (trip.since < 0) trip.since = now
    const t = (now - trip.since) / GLIDE_MS
    if (t >= 1) return this.arrive()
    const k = t * t * (3 - 2 * t)
    const [from, to] = [trip.a.away.length(), trip.b.away.length()]
    const away = trip.a.away.clone().divideScalar(from).lerp(trip.b.away.clone().divideScalar(to), k)
    if (away.lengthSq() < 1e-4) return this.arrive() // just the opposite side: there is no way that is shorter
    this.pose({ target: trip.a.target.clone().lerp(trip.b.target, k), away: away.normalize().multiplyScalar(from ** (1 - k) * to ** k) })
  }

  private arrive(): void {
    const trip = this.trip
    this.trip = null
    if (trip) this.pose(trip.b)
  }

  /** Everything, as big as it fits: its box, and not a ball around it, which would leave something tall small. With nothing to see, the camera stays. */
  private frame(from: THREE.Vector3): void {
    const box = this.boxOf()
    if (box.isEmpty()) return
    this.lookAt(box.getCenter(new THREE.Vector3()), 1, from)
    this.camera.updateMatrixWorld()
    const [right, up, back] = [0, 1, 2].map((i) => new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, i)) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]
    const v = Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2) * 0.93
    const h = v * this.camera.aspect
    // The corners of each thing, seen from there: how far to each side they go, to put them in the middle, and from how far they fit.
    const corners = [...this.drawn.values()].filter((d) => d.group.visible).map((d) => d.group as THREE.Object3D)
      .concat(this.shown.mechanics ? this.ghosts.group.children : []).map((o) => boundsOf([o])).concat(this.wireBoxes()).filter((b) => !b.isEmpty())
      .flatMap((b) => Array.from({ length: 8 }, (_, i) => new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(this.controls.target)))
    let far = 0
    for (let again = 0; again < 3; again++) {
      const seen = { x: [Infinity, -Infinity], y: [Infinity, -Infinity] } as { x: [number, number]; y: [number, number] }
      far = 0
      for (const p of corners) far = Math.max(far, p.dot(back) + Math.max(Math.abs(p.dot(right)) / h, Math.abs(p.dot(up)) / v))
      for (const p of corners) {
        const near = Math.max(1e-6, far - p.dot(back))
        const [x, y] = [p.dot(right) / near, p.dot(up) / near]
        seen.x = [Math.min(seen.x[0], x), Math.max(seen.x[1], x)]
        seen.y = [Math.min(seen.y[0], y), Math.max(seen.y[1], y)]
      }
      const move = right.clone().multiplyScalar(((seen.x[0] + seen.x[1]) / 2) * far).addScaledVector(up, ((seen.y[0] + seen.y[1]) / 2) * far)
      this.controls.target.add(move)
      for (const p of corners) p.sub(move)
    }
    for (const p of corners) far = Math.max(far, p.dot(back) + Math.max(Math.abs(p.dot(right)) / h, Math.abs(p.dot(up)) / v))
    this.camera.position.copy(this.controls.target).addScaledVector(back, Math.max(far, NEAREST_MM))
    this.controls.update()
    this.moved()
  }

  /** Everything, or what is said. */
  fit(target?: Selection): void {
    this.glide(() => { this.goTo(target) })
  }

  private goTo(target?: Selection): void {
    const from = this.camera.position.clone().sub(this.controls.target).normalize()
    if (!target) return this.frame(from)
    const s = this.sphereOf(target)
    if (!s) return
    // A board is looked at from the side of its parts.
    const id = target.kind === 'component' ? target.id : target.kind === 'pin' ? splitPin(target.id)[0] : null
    const d = id === null ? undefined : this.drawn.get(id)
    if (d?.part.board) {
      const face = new THREE.Vector3(0, 0, 1).transformDirection(frameOf(d.c))
      const facing = from.dot(face)
      if (facing < 0.6) {
        const aside = from.clone().addScaledVector(face, -facing)
        if (aside.lengthSq() < 0.02) aside.copy(UP).addScaledVector(face, -UP.dot(face)).add(new THREE.Vector3(0.1, 0.05, 0.02))
        from.copy(face).multiplyScalar(0.82).addScaledVector(aside.normalize(), 0.57)
      }
    }
    this.lookAt(s.center, s.radius, from)
  }

  private sphereOf(target?: Selection): THREE.Sphere | null {
    if (!target && this.whole) return this.whole
    const box = target ? new THREE.Box3() : this.boxOf()
    if (target?.kind === 'component') {
      const d = this.drawn.get(target.id)
      if (!d) return null
      return new THREE.Sphere(d.sphere.center.clone().add(d.group.position), d.sphere.radius * 1.25)
    }
    if (target?.kind === 'pin') {
      const p = this.pinAt(target.id)
      return p && new THREE.Sphere(p, 14)
    }
    if (target) {
      this.opened?.design.wires.forEach((w, i) => { if ((target.kind === 'wire' ? w.id : w.net) === target.id) for (const p of this.pathOf(i)) box.expandByPoint(p) })
      if (box.isEmpty()) return null
      const s = box.getBoundingSphere(new THREE.Sphere())
      // A wire, with the two things it joins: a short one alone was looked at from inside one of them.
      const w = target.kind === 'wire' ? this.opened?.design.wires.find((x) => x.id === target.id) : undefined
      for (const pin of w ? [w.from, w.to] : []) { const of = this.sphereOf({ kind: 'component', id: splitPin(pin)[0] }); if (of) s.radius = Math.max(s.radius, of.center.distanceTo(s.center) + of.radius) }
      return s
    }
    if (box.isEmpty()) return null
    this.whole = box.getBoundingSphere(new THREE.Sphere())
    return this.whole
  }

  private toSee(): THREE.Object3D[] {
    return this.shown.mechanics ? [this.things, this.ghosts.group] : [this.things]
  }

  private boxOf(): THREE.Box3 {
    const box = boundsOf([...this.things.children.filter((o) => o !== this.cableMesh), ...(this.shown.mechanics ? [this.ghosts.group] : [])])
    for (const b of this.wireBoxes()) box.union(b)
    return box
  }

  /** The points of a wire where they are now: when all is taken apart its ends go with what they are on, and the rest between them, as in `movedBy` (paint.ts). */
  private pathOf(i: number): THREE.Vector3[] {
    const w = this.cables?.wires[i]
    if (!w) return []
    const k = this.shared.apart.value
    const points = w.path.map((p) => new THREE.Vector3(...p))
    const [from, to] = [w.from, w.to].map((id) => this.drawn.get(splitPin(id)[0])?.apart ?? new THREE.Vector3()) as [THREE.Vector3, THREE.Vector3]
    let sum = 0
    const far = points.map((p, j) => (sum += j ? p.distanceTo(points[j - 1]!) : 0))
    return points.map((p, j) => {
      const t = sum > 0 ? THREE.MathUtils.smoothstep(far[j]! / sum, 0, 1) : 0
      return p.clone().addScaledVector(from, k * (1 - t)).addScaledVector(to, k * t)
    })
  }

  /** How far each wire that is seen goes. */
  private wireBoxes(): THREE.Box3[] {
    return (this.cables?.wires ?? []).flatMap((w, i) => (w.length > 0 && this.seen[i] !== false ? [new THREE.Box3().setFromPoints(this.pathOf(i)).expandByScalar(this.opened!.design.wires[i]!.d_mm / 2)] : []))
  }

  private lookAt(centre: THREE.Vector3, radius: number, from: THREE.Vector3): void {
    const dir = from.clone().normalize()
    // Straight from above, «up» on the screen needs a hair of tilt.
    if (Math.abs(dir.dot(UP)) > 0.999) dir.add(new THREE.Vector3(0, -0.002, 0)).normalize()
    const v = THREE.MathUtils.degToRad(this.camera.fov)
    const h = 2 * Math.atan(Math.tan(v / 2) * this.camera.aspect)
    this.controls.target.copy(centre)
    this.camera.position.copy(centre).addScaledVector(dir, Math.max(NEAREST_MM, radius / Math.sin(Math.min(v, h) / 2)))
    this.controls.update()
    this.moved()
  }

  // ---------------------------------------------------------------- for the tests and the measures

  /** Draws now and waits for the graphics card: what a whole frame costs, in ms. */
  drawNow(): number {
    this.arrive()
    const t0 = performance.now()
    this.render(t0)
    const gl = this.renderer.getContext()
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4))
    return performance.now() - t0
  }

  /** What there is under a point of the canvas (px of the page). */
  at(x: number, y: number): Pointed | null {
    this.arrive()
    return this.pick(x, y)
  }

  /** Where something is on the canvas (px of the page), or null if it is behind who looks. */
  whereIs(id: string): { x: number; y: number } | null {
    this.arrive()
    this.camera.updateMatrixWorld()
    const p = id.includes(':') ? this.pinAt(id) : this.drawn.get(id)?.sphere.center.clone().add(this.drawn.get(id)!.group.position)
    return p ? this.onCanvas(p) : null
  }

  state(): { design: string | null; components: number; wires: number; seen: number; lit: { components: number; wires: number; pins: number }; triangles: { solid: number; cables: number; mechanics: number }; edges: number; calls: number; running: boolean; apart: number } {
    const table = this.shared.table.value
    const rows = table ? (table.image.data as unknown as Float32Array) : new Float32Array(0)
    const n = this.cables ? this.cables.wires.length : 0
    const w = table?.image.width ?? 0
    let [seen, lit] = [0, 0]
    for (let i = 0; i < n; i++) {
      seen += rows[(w + i) * 4 + 1]!
      lit += rows[(w + i) * 4]! * rows[(w + i) * 4 + 1]!
    }
    const ghosts = this.ghosts.count()
    let solid = 0
    for (const d of this.drawn.values()) solid += this.partsDrawn.get(d.part.id)!.solid.index!.count / 3
    return {
      design: this.opened?.design.id ?? null, components: this.drawn.size, wires: n, seen, lit: { components: [...this.drawn.values()].filter((d) => d.lit.value === 1).length, wires: lit, pins: this.pinMarks.visible ? this.pinMarks.geometry.getAttribute('position').count : 0 },
      triangles: { solid, cables: (this.cables?.solid.triangles ?? 0), mechanics: ghosts.triangles }, edges: ghosts.edges, calls: this.renderer.info.render.calls, running: this.running, apart: this.shared.apart.value,
    }
  }

  destroy(): void {
    this.closed = true
    this.turn++
    cancelAnimationFrame(this.asked)
    this.sizes.disconnect()
    this.theme.disconnect()
    this.controls.dispose()
    this.calm.removeEventListener('change', this.draw)
    this.clear()
    this.ghosts.dispose()
    this.studio.dispose()
    this.target.dispose()
    this.pinMarks.geometry.dispose()
    ;(this.pinMarks.material as THREE.PointsMaterial).map?.dispose()
    ;(this.pinMarks.material as THREE.PointsMaterial).dispose()
    this.renderer.dispose()
    for (const [name, f] of [['pointermove', this.onMove], ['pointerleave', this.onLeave], ['pointerdown', this.onDown], ['pointerup', this.onUp]] as const) this.canvas.removeEventListener(name, f as EventListener)
    // The card gives the memory back now, not when the page is next cleaned up: this section is opened and closed many times.
    this.canvas.removeEventListener('webglcontextlost', this.contextGone)
    this.canvas.removeEventListener('webglcontextrestored', this.contextBack)
    this.renderer.forceContextLoss()
    this.canvas.remove()
  }

  // ---------------------------------------------------------------- the scene

  private clear(): void {
    if (this.over !== null && !this.closed) { // what was under the pointer is not there any more
      this.canvas.style.cursor = ''
      this.onHover(null)
    }
    this.version++
    this.rings = []
    this.seen = []
    this.flowing = false
    for (const p of this.partsDrawn.values()) {
      p.solid.dispose()
      for (const f of p.faces) { f.geometry.dispose(); f.texture.dispose() }
    }
    this.partsDrawn.clear()
    this.drawn.clear()
    this.things.clear()
    this.behind.clear()
    for (const m of this.paints) m.dispose()
    this.paints = []
    this.cableMesh?.geometry.dispose()
    this.shared.table.value?.dispose()
    this.shared.table.value = null
    this.cables = this.cableMesh = null
    this.numbers.clear()
    this.ghosts.clear()
    this.bodies.clear()
    this.over = this.whole = null
    this.overConnector = undefined
    this.stale = { shadow: true, floor: true }
  }

  /** The same part is drawn once, however many there are of it. */
  private drawPart(part: Part, model: ((s: Solid) => void) | null): PartDrawn {
    const had = this.partsDrawn.get(part.id)
    if (had) return had
    let solid = new Solid()
    const faces: PartDrawn['faces'] = []
    let board: BoardDrawn | null = null
    if (model) model(solid)
    else {
      if (part.board) {
        const b = board = drawBoard(part, part.board)
        solid = b.solid
        for (const f of b.faces) {
          const canvas = document.createElement('canvas')
          paintFace(f, canvas)
          const texture = new THREE.CanvasTexture(canvas)
          texture.colorSpace = THREE.NoColorSpace
          texture.anisotropy = 8
          faces.push({ face: f, geometry: faceGeometry(f, b.thickness), texture, area: printOf(f), colour: b.colour })
        }
      }
      const ends = part.kind === 'connector' && part.electrical.can_termination === 'fixed'
      for (const s of part.shapes) {
        if (ends && isResistor(s)) drawResistor(solid, s, CAN_OHMS)
        else drawShape(solid, s)
      }
    }
    const geometry = solid.geometry()
    geometry.computeBoundingSphere()
    const made = { solid: geometry, ways: solid.ways, faces, sphere: geometry.boundingSphere ?? new THREE.Sphere(new THREE.Vector3(), 1), sockets: socketsOf(part, solid, board) }
    this.partsDrawn.set(part.id, made)
    return made
  }

  private addComponent(c: Component, part: Part, model: ((s: Solid) => void) | null): void {
    const p = this.drawPart(part, model)
    const [lit, hot] = [{ value: 1 }, { value: 0 }]
    const group = new THREE.Group()
    const inside = still(frameOf(c))
    const add = (g: THREE.BufferGeometry, m: THREE.Material): void => {
      const mesh = new THREE.Mesh(g, m)
      mesh.castShadow = mesh.receiveShadow = true
      this.paints.push(m)
      inside.add(mesh)
    }
    add(p.solid, solidPaint(this.shared, lit, hot))
    for (const f of p.faces) add(f.geometry, facePaint(this.shared, lit, hot, f.texture, f.area, f.colour))
    group.add(inside)
    this.things.add(group)
    const number = this.drawn.size + 1
    const paint = numberPaint(number)
    this.paints.push(paint)
    const same = new THREE.Group()
    const twin = still(inside.matrix)
    for (const g of [p.solid, ...p.faces.map((f) => f.geometry)]) twin.add(new THREE.Mesh(g, paint))
    same.add(twin)
    this.numbers.add(same)
    this.drawn.set(c.id, { c, part, group, twin: same, lit, hot, number, apart: new THREE.Vector3(), sphere: p.sphere.clone().applyMatrix4(inside.matrix) })
  }

  private addCables(opened: Shown): void {
    this.cables = drawCables(opened.design, opened.parts)
    const count = this.cables.wires.length + this.cables.plugs.length
    if (count === 0) return
    const table = new THREE.DataTexture(new Float32Array(count * ROWS * 4), count, ROWS, THREE.RGBAFormat, THREE.FloatType)
    this.shared.table.value = table
    const [paint, shadow, numbers, through] = [cablePaint(this.shared), cableShadow(this.shared), cableNumbers(this.shared, this.drawn.size + 1), cableBehind(this.shared)]
    this.paints.push(paint, shadow, numbers, through)
    const geometry = this.cables.solid.geometry(true)
    const mesh = new THREE.Mesh(geometry, paint)
    mesh.castShadow = mesh.receiveShadow = true
    mesh.customDepthMaterial = shadow
    mesh.frustumCulled = false
    this.cableMesh = mesh
    this.things.add(mesh)
    const again = new THREE.Mesh(geometry, through)
    again.renderOrder = ORDER.wiresBehind
    again.frustumCulled = false
    this.behind.add(again)
    const twin = new THREE.Mesh(geometry, numbers)
    twin.frustumCulled = false
    this.numbers.add(twin)
  }

  /** Which body each component goes with, and where each body goes when all is taken apart. */
  private placeBodies(): void {
    this.bodies.clear()
    for (const b of this.ghosts.group.children) b.position.set(0, 0, 0) // they are measured put together, though they are shown apart
    const box = boundsOf([this.ghosts.group])
    if (box.isEmpty()) for (const d of this.drawn.values()) box.expandByPoint(d.sphere.center)
    box.getCenter(this.centre)
    for (const b of this.ghosts.group.children) this.bodies.set(b.name, boundsOf([b]).getCenter(new THREE.Vector3()).sub(this.centre).multiplyScalar(APART))
    for (const d of this.drawn.values()) d.apart.copy((d.c.body && this.bodies.get(d.c.body)) || new THREE.Vector3())
    this.ghosts.group.visible = this.shown.mechanics
    this.fillEnds()
    this.applyApart()
    this.stale = { shadow: true, floor: true }
    this.draw()
  }

  private applyApart(): void {
    this.version++
    const k = this.shared.apart.value
    for (const b of this.ghosts.group.children) b.position.copy(this.bodies.get(b.name) ?? new THREE.Vector3()).multiplyScalar(k)
    for (const d of this.drawn.values()) d.twin.position.copy(d.group.position.copy(d.apart).multiplyScalar(k))
    this.whole = null
    this.stale = { shadow: true, floor: true }
    this.markPins()
  }

  /** The two rows of the table that say where the ends of each cable go. */
  private fillEnds(): void {
    const table = this.shared.table.value
    if (!table || !this.cables) return
    const data = table.image.data as unknown as Float32Array
    const n = table.image.width
    const put = (row: number, i: number, v: THREE.Vector3, w: number): void => { data.set([v.x, v.y, v.z, w], (row * n + i) * 4) }
    const none = new THREE.Vector3()
    const apart = (component: string): THREE.Vector3 => this.drawn.get(component)?.apart ?? none
    this.cables.wires.forEach((w, i) => { put(2, i, apart(splitPin(w.from)[0]), w.length); put(3, i, apart(splitPin(w.to)[0]), 0) })
    this.cables.plugs.forEach((p, i) => { for (const row of [2, 3]) put(row, this.cables!.wires.length + i, apart(p.component), 0) })
    table.needsUpdate = true
  }

  // ---------------------------------------------------------------- what is lit

  /** Puts in the table and in the materials what is chosen, what is under the pointer and the layers. */
  private refresh(): void {
    const { what } = this.chosen
    const related = this.chosen.related ?? this.itself(what)
    const some = what !== null && related !== null
    const over = this.over
    for (const d of this.drawn.values()) {
      d.lit.value = !some || related.components.has(d.c.id) ? 1 : 0
      d.hot.value = over === `component ${d.c.id}` ? 1 : 0
    }
    const table = this.shared.table.value
    if (table && this.cables && this.opened) {
      const data = table.image.data as unknown as Float32Array
      const n = table.image.width
      const nets = new Map(this.opened.design.nets.map((x) => [x.id, x]))
      const states = new Map<string, { lit: boolean; seen: boolean }>()
      const colour = new THREE.Color()
      const { functions, voltages, colours } = this.shown
      this.flowing = false
      // Those of a wire or of a line. A board lights up all of its own: over it, they would be a tangle.
      const alone = some && (what.kind === 'wire' || what.kind === 'net')
      this.behind.visible = false
      this.opened.design.wires.forEach((w, i) => {
        const net = nets.get(w.net)
        const does = net?.function ?? 'gpio'
        const seen = (!functions || functions.has(does)) && (!voltages || voltages.has(net?.voltage_v ?? null))
        const lit = !some || related.wires.has(w.id) || related.nets.has(w.net)
        states.set(w.id, { lit, seen })
        this.seen[i] = seen
        const runs = this.running && BUSES.has(does) && lit
        if (runs && seen && this.cables!.wires[i]!.length > 0) this.flowing = true
        colour.set((colours !== 'function' && w.colour) || colourOf(does))
        const through = alone && lit && seen
        if (through) this.behind.visible = true
        data.set([colour.r, colour.g, colour.b, through ? 1 : 0], i * 4)
        data.set([lit ? 1 : 0, seen ? 1 : 0, runs ? 1 : 0, over === `wire ${w.id}` ? 1 : 0], (n + i) * 4)
      })
      this.cables.plugs.forEach((p, i) => {
        const mine = p.wires.map((id) => states.get(id)!)
        const at = this.cables!.wires.length + i
        data.set([1, 1, 1, 0], at * 4)
        data.set([mine.some((s) => s.lit && s.seen) ? 1 : 0, mine.some((s) => s.seen) ? 1 : 0, 0, over === `component ${p.component}` ? 1 : 0], (n + at) * 4)
      })
      table.needsUpdate = true
    }
    this.markPins()
    this.draw()
  }

  /** What goes with what is chosen, if nobody has said it: itself, and no more. */
  private itself(what: Selection | null): Related | null {
    if (!what) return null
    const only = (kind: Selection['kind']): ReadonlySet<string> => new Set(what.kind === kind ? [what.id] : [])
    return { components: what.kind === 'pin' ? new Set([splitPin(what.id)[0]]) : only('component'), pins: only('pin'), nets: only('net'), wires: only('wire') }
  }

  /** A ring on each pin that is lit, in the colour of its function, seen through everything. */
  private markPins(): void {
    const { related, what } = this.chosen
    const pins = what && related ? [...related.pins] : []
    const [at, ink] = [[] as number[], [] as number[]]
    const c = new THREE.Color()
    this.rings = []
    for (const id of pins) {
      const p = this.pinAt(id)
      if (!p) continue
      const [component, pin] = splitPin(id)
      const part = this.drawn.get(component)!.part
      const does = (part.pins.find((x) => x.id === pin) ?? part.devices.flatMap((d) => d.pins).find((x) => x.id === pin))?.function ?? 'gpio'
      at.push(p.x, p.y, p.z)
      const contact = pinPlace(part, pin)
      if (contact) this.rings.push({ id, at: p, wide: contact.k.pitch_mm || gripOf(contact.k, 1).size[0] })
      c.set(colourOf(does))
      // Those that are almost black are not seen on a black board.
      if (does === 'ground') c.set('#9aa3b0')
      ink.push(c.r, c.g, c.b)
    }
    this.pinMarks.visible = at.length > 0
    this.pinMarks.geometry.dispose()
    this.pinMarks.geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(at, 3)).setAttribute('color', new THREE.Float32BufferAttribute(ink, 3))
  }

  /** Where a pin is: that of a connector, at its contact; that of a chip, over its middle. */
  private pinAt(id: string): THREE.Vector3 | null {
    const [component, pin] = splitPin(id)
    const d = this.drawn.get(component)
    if (!d) return null
    const place = pinPlace(d.part, pin)?.at ?? ((): Vec3 | null => {
      const chip = d.part.board?.placed.find((p) => pin.startsWith(`${p.ref}.`))
      const t = d.part.board?.thickness_mm ?? 0
      return chip ? [chip.at[0], chip.at[1], chip.side === 'top' ? chip.size_mm[2] : -t - chip.size_mm[2]] : null
    })()
    return place && new THREE.Vector3(...place).applyMatrix4(frameOf(d.c)).add(d.group.position)
  }

  // ---------------------------------------------------------------- the pointer

  private pick(x: number, y: number): Pointed | null {
    const [w, h] = [this.host.clientWidth, this.host.clientHeight]
    if (!this.opened || w < PICK || h < PICK) return null
    this.countAll(w, h)
    // The point, and those around it that are on the canvas; the card counts them from below.
    const [px, py] = [Math.floor(x), h - 1 - Math.floor(y)]
    const half = (PICK - 1) / 2
    const [left, low] = [Math.max(0, Math.min(w - PICK, px - half)), Math.max(0, Math.min(h - PICK, py - half))]
    const dots = new Uint8Array(PICK * PICK * 4)
    this.renderer.readRenderTargetPixels(this.target, left, low, PICK, PICK, dots)
    let [best, id] = [Infinity, 0]
    for (let j = 0; j < PICK; j++) {
      for (let i = 0; i < PICK; i++) {
        const o = (j * PICK + i) * 4
        const n = dots[o]! * 65536 + dots[o + 1]! * 256 + dots[o + 2]!
        const far = (left + i - px) ** 2 + (low + j - py) ** 2
        if (n > 0 && far < best) [best, id] = [far, n]
      }
    }
    return this.meant(x, y, id, best === 0)
  }

  /** Draws the scene of the numbers, if something has changed since the last time: the pointer moves many times over a scene that is still. */
  private countAll(w: number, h: number): void {
    this.camera.updateMatrixWorld()
    const now = [this.version, w, h, ...this.camera.matrixWorld.elements, ...this.camera.projectionMatrix.elements]
    if (now.every((v, i) => v === this.counted[i])) return
    this.counted = now
    this.target.setSize(w, h)
    const colour = this.renderer.getClearColor(new THREE.Color())
    this.renderer.setClearColor(0x000000, 0)
    this.renderer.setRenderTarget(this.target)
    this.renderer.clear()
    this.renderer.render(this.numbers, this.camera)
    this.renderer.setRenderTarget(null)
    this.renderer.setClearColor(colour, 1)
  }

  /**
   * What whoever points there means, if the thing with that number is what is under the pointer. A plug, or the mouth of a connector, is the way
   * that is touched. A ring is seen over everything, and is what it is on, unless a contact of another component is before it: first, what is
   * touched. Over another contact of its own component it is of neither: whoever solders by the 3V3 that is said there may be on the 5V. `on`: it
   * is just under it, and not only near.
   */
  private meant(x: number, y: number, id: number, on = true): Pointed | null {
    const ring = this.ringAt(x, y)
    const plug = this.cables?.plugs[id - 1 - this.drawn.size - this.cables.wires.length]
    const what = this.numbered(id)
    const d = what?.kind === 'component' ? this.drawn.get(what.id) : undefined
    const touched = d && (on ? this.touchedOf(d, x, y, plug) : plug ? { connector: plug.connector, way: null } : null)
    if (touched && touched.way !== null) {
      const its = `${d.c.id}:${touched.connector}.${touched.way}`
      if (ring === null || ring === its || splitPin(ring)[0] !== d.c.id) return { kind: 'pin', id: its }
      const [connector] = splitPin(ring)[1].split('.')
      return { kind: 'component', id: d.c.id, ...(connector === touched.connector && { connector }) }
    }
    if (ring !== null) return { kind: 'pin', id: ring }
    const meant = this.small(x, y, what)
    return touched && meant?.kind === 'component' && meant.id === d.c.id ? { ...meant, connector: touched.connector } : meant
  }

  /** The pin whose ring is meant there. Not one of two rings that are one on the other, nor one whose circle goes over the contact beside it, if that contact is nearer. */
  private ringAt(x: number, y: number): string | null {
    const off = (at: THREE.Vector3): number => { const p = this.onCanvas(at); return p ? Math.hypot(p.x - x, p.y - y) : Infinity }
    const [first, second] = this.rings.filter((r) => this.widthOf(r.wide, r.at) >= GRIP_PX).map((r) => ({ id: r.id, off: off(r.at) })).sort((a, b) => a.off - b.off)
    if (!first || first.off >= RING_PX || (second && second.off - first.off < APART_PX)) return null
    const [component] = splitPin(first.id)
    const beside = this.drawn.get(component)!.part.connectors.some((k) => Array.from({ length: k.ways }, (_, i) => `${component}:${k.id}.${i + 1}`).some((id) => id !== first.id && off(this.pinAt(id)!) < first.off))
    return beside ? null : first.id
  }

  /**
   * The connector of a component that the pointer is on, and the way of it that is touched: null if it is not known for certain, or if the tip of the
   * pointer is on two of them. By its plug, or by what is seen in its mouth. Null, on none, or from so far that its ways cannot be told apart.
   */
  private touchedOf(d: Drawn, x: number, y: number, plug?: Plug): Touched | null {
    const home = frameOf(d.c).invert()
    const { sockets, ways } = this.partsDrawn.get(d.part.id)!
    const plugged = plug && sockets.find((s) => s.k.id === plug.connector)
    const touch = (dx: number, dy: number): Touched | null => {
      const ray = this.rayAt(Math.floor(x) + dx, Math.floor(y) + dy)
      ray.origin.sub(d.group.position) // where it was drawn, before being taken apart
      const local = ray.clone().applyMatrix4(home)
      if (!plug && !sockets.some((s) => local.intersectsBox(s.box))) return null
      let met: (Met & { face?: Face | null }) | null = plug ? firstMet(this.cables!.solid.position, this.cables!.solid.index, ray, plug.from, plug.until, this.isDrawn) : this.metOf(d.part, local)
      // From inside of something, or so near that it is cut, what is seen there is not what the ray meets, but what is behind: of that, only which connector it is.
      const cut = this.camera.near / ray.direction.dot(this.camera.getWorldDirection(new THREE.Vector3()))
      const within = met !== null && (met.back || met.far < cut)
      if (within && !plug) met = this.metOf(d.part, local, cut)
      if (!met) return null
      const at = plug ? met.at.applyMatrix4(home) : met.at
      const on = plugged
        ? { connector: plugged.k.id, way: drawnFor(this.cables!.solid.ways, met) || sharedWay(plugged.k, at.clone().applyMatrix4(plugged.inside)) }
        : met.face ? touchedFace(sockets, met.face, at) : touchedSolid(sockets, ways, met, at)
      if (!on) return null
      const { k } = sockets.find((s) => s.k.id === on.connector)!
      if (k.ways > 1 && this.widthOf(k.pitch_mm, at.applyMatrix4(frameOf(d.c)).add(d.group.position)) < GRIP_PX) return null
      return within ? { ...on, way: null } : on
    }
    const on = touch(0, 0)
    if (!on || on.way === null) return on
    // And the very point that is told, that may not be the middle of the one of the canvas.
    const very: [number, number] = [x - Math.floor(x) - 0.5, y - Math.floor(y) - 0.5]
    return [very, ...TIP].every(([dx, dy]) => { const o = touch(dx, dy); return !o || (o.connector === on.connector && (o.way === on.way || o.way === null)) }) ? on : { connector: on.connector, way: null }
  }

  /** If what has that vertex of the cables is drawn now: what is of a wire that the layers hide is not. */
  private readonly isDrawn = (vertex: number): boolean => {
    const { data, width } = this.shared.table.value!.image as unknown as { data: Float32Array; width: number }
    return data[(width + this.cables!.solid.wire[vertex]!) * 4 + 1]! > 0.5
  }

  /** The first thing of a part that a ray in its frame meets. `face`: the one of its board that it is on, or null if it is its solid. `cut`: see `firstMet`. */
  private metOf(part: Part, ray: THREE.Ray, cut = 0): (Met & { face: Face | null }) | null {
    const { solid, faces } = this.partsDrawn.get(part.id)!
    return [{ geometry: solid, face: null }, ...faces].reduce<(Met & { face: Face | null }) | null>((best, { geometry: g, face }) => {
      const met = firstMet(g.getAttribute('position').array, g.index!.array, ray, undefined, undefined, null, cut)
      return met && (!best || met.far < best.far) ? { ...met, face } : best
    }, null)
  }

  /** The ray that goes through the middle of a point of the canvas. */
  private rayAt(x: number, y: number): THREE.Ray {
    const { clientWidth: w, clientHeight: h } = this.host
    const ray = new THREE.Raycaster()
    ray.setFromCamera(new THREE.Vector2(((x + 0.5) / w) * 2 - 1, 1 - ((y + 0.5) / h) * 2), this.camera)
    return ray.ray
  }

  /** Where a point is on the canvas, or null if it is behind who looks. */
  private onCanvas(at: THREE.Vector3): { x: number; y: number } | null {
    const p = at.clone().project(this.camera)
    return p.z > 1 ? null : { x: ((p.x + 1) / 2) * this.host.clientWidth, y: ((1 - p.y) / 2) * this.host.clientHeight }
  }

  /** How many px something of so many millimetres takes there. */
  private widthOf(mm: number, at: THREE.Vector3): number {
    return (mm * this.host.clientHeight) / (2 * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2)) / at.distanceTo(this.camera.position)
  }

  /**
   * Something small, seen from far, is pointed at from a little further: whoever is within a finger's width of its middle means it, unless
   * what is under the pointer is a wire or a pin, or is in front of it.
   */
  private small(x: number, y: number, under: Selection | null): Selection | null {
    if (under && under.kind !== 'component') return under
    const [w, h] = [this.host.clientWidth, this.host.clientHeight]
    const scale = h / 2 / Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2)
    const eye = this.camera.position
    const reach = (d: Drawn): number => d.sphere.center.clone().add(d.group.position).distanceTo(eye)
    const over = under && this.drawn.get(under.id)
    const front = over ? reach(over) : Infinity
    let [best, id] = [NEAR_PX, null as string | null]
    for (const [key, d] of this.drawn) {
      const far = reach(d)
      if ((d.sphere.radius * scale) / far > NEAR_PX || far > front) continue
      const p = d.sphere.center.clone().add(d.group.position).project(this.camera)
      const off = Math.hypot(((p.x + 1) / 2) * w - x, ((1 - p.y) / 2) * h - y)
      if (p.z < 1 && off < best) [best, id] = [off, key]
    }
    return id === null ? under : { kind: 'component', id }
  }

  private numbered(id: number): Selection | null {
    if (id === 0) return null
    let i = id - 1
    if (i < this.drawn.size) return { kind: 'component', id: [...this.drawn.keys()][i]! }
    i -= this.drawn.size
    if (this.cables) {
      if (i < this.cables.wires.length) return { kind: 'wire', id: this.cables.wires[i]!.id }
      i -= this.cables.wires.length
      if (i < this.cables.plugs.length) return { kind: 'component', id: this.cables.plugs[i]!.component }
    }
    return null
  }

  private readonly onMove = (e: PointerEvent): void => {
    if (e.buttons !== 0) return
    const asked = this.pointer !== null
    this.pointer = this.place(e)
    if (!asked) requestAnimationFrame(() => {
      const p = this.pointer
      this.pointer = null
      if (p && !this.closed) this.hover(this.pick(p.x, p.y))
    })
  }
  private readonly onLeave = (): void => {
    this.pointer = null // what it was over when it left is not looked for
    this.hover(null)
  }
  private readonly onDown = (e: PointerEvent): void => { this.down = e.button === 0 ? this.place(e) : null }
  private readonly onUp = (e: PointerEvent): void => {
    const [from, to] = [this.down, this.place(e)]
    this.down = null
    // Turning the view is not choosing.
    if (!from || Math.hypot(to.x - from.x, to.y - from.y) >= 4) return
    const what = this.pick(to.x, to.y)
    this.onPick(what && ({ kind: what.kind, id: what.id })) // a connector is not chosen: its component is
  }

  private place(e: PointerEvent): { x: number; y: number } {
    const r = this.canvas.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  private hover(what: Pointed | null): void {
    const key = what && `${what.kind} ${what.id}`
    if (key === this.over && what?.connector === this.overConnector) return
    this.over = key
    this.overConnector = what?.connector
    this.canvas.style.cursor = what ? 'pointer' : ''
    this.refresh()
    this.onHover(what)
  }

  // ---------------------------------------------------------------- inside

  /** Any colour of the theme, however it is written (`color-mix`…). */
  private lightness(variable: string): number {
    this.canvas.style.color = `var(${variable})`
    this.probe.fillStyle = getComputedStyle(this.canvas).color
    this.probe.fillRect(0, 0, 1, 1)
    const [r, g, b] = this.probe.getImageData(0, 0, 1, 1).data
    return (0.3 * r! + 0.59 * g! + 0.11 * b!) / 255
  }

  private takeTheme(): void {
    const dark = this.lightness('--visor-fondo') < 0.5
    this.studio.theme(dark)
    this.ghosts.theme(dark)
    this.shared.back.value.copy(this.studio.faded)
    this.stale.shadow = true
    this.draw()
  }

  /**
   * The graphics process has started again. three uploads the shapes and the materials by itself, but it does not draw again what it had
   * drawn into a texture (the light of the room, the shadows), and nobody asks it to draw.
   */
  private readonly contextBack = (): void => {
    if (this.closed) return
    this.stale = { shadow: true, floor: true }
    this.version++
    this.takeTheme()
    this.onLost(false)
  }

  /** The browser only gives it back if it is told that it is wanted. */
  private readonly contextGone = (e: Event): void => {
    e.preventDefault()
    this.onLost(true)
  }

  private fitCanvas(): void {
    const [w, h] = [Math.max(1, this.host.clientWidth), Math.max(1, this.host.clientHeight)]
    if (w === this.size.w && h === this.size.h) return
    this.size = { w, h }
    this.renderer.setSize(w, h, false)
    this.canvas.style.width = `${w}px`
    this.canvas.style.height = `${h}px`
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.reframe()
    // A canvas is wiped when it changes its size, and that is known after this frame was drawn: it is drawn again now, or it would be seen empty.
    if (this.opened && w > 1) {
      cancelAnimationFrame(this.asked)
      this.asked = 0
      this.render(performance.now())
    }
    if (!this.opened || this.flowing || this.trip) this.draw()
  }

  private readonly moved = (): void => { this.draw() }

  private readonly draw = (): void => {
    if (this.asked || this.closed) return
    this.asked = requestAnimationFrame((now) => {
      this.asked = 0
      this.render(now)
      if (this.flowing && !this.calm.matches) this.draw()
    })
  }

  private render(now: number): void {
    if (this.closed) return
    const passed = Math.min(0.1, Math.max(0, (now - this.last) / 1000))
    this.last = now
    this.step(now)
    if (this.flowing && !this.calm.matches) this.shared.time.value = (this.shared.time.value + passed * PULSE_MM_S) % 13000
    const far = this.camera.position.distanceTo(this.controls.target)
    this.camera.near = Math.max(0.3, far / 60)
    this.camera.far = far * 12 + 3000
    this.camera.updateProjectionMatrix()
    this.camera.updateMatrixWorld()
    // What is seen, more or less: a ball around what is looked at.
    const seen = far * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2) * Math.max(1, Math.min(this.camera.aspect, 1.4))
    this.studio.follow(this.camera, this.controls.target, seen)
    const all = this.sphereOf()
    const whole = all && all.radius * 1.1 < seen * 1.2
    if (all && this.studio.aim(whole ? all.center : this.controls.target, Math.min(seen * 1.15, all.radius * 1.25))) this.stale.shadow = true
    if (this.stale.floor) {
      this.stale.floor = false
      this.studio.stand(this.boxOf(), this.toSee())
    }
    if (this.stale.shadow) {
      this.stale.shadow = false
      this.renderer.shadowMap.needsUpdate = true
    }
    this.renderer.render(this.scene, this.camera)
    this.frames++
  }
}

/** Lets the page answer between two heavy things. */
const breath = (): Promise<void> => new Promise((done) => { setTimeout(done, 0) })

/** A white ring with a dot, of 64 × 64. */
function ringTexture(): THREE.DataTexture {
  const n = 64
  const px = new Uint8Array(n * n * 4)
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const r = Math.hypot(x + 0.5 - n / 2, y + 0.5 - n / 2)
      const cover = Math.max(1 - Math.max(0, Math.abs(r - 23) - 5), 1 - Math.max(0, r - 9))
      px.set([255, 255, 255, 255 * Math.min(1, Math.max(0, cover))], (y * n + x) * 4)
    }
  }
  const tx = new THREE.DataTexture(px, n, n)
  tx.magFilter = tx.minFilter = THREE.LinearFilter
  tx.needsUpdate = true
  return tx
}
