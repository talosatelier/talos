// The 3D viewer of a machining plan (three.js). One setup at a time, in its own frame (mm, Z up, origin at the work zero): the block, the
// part, what is left of the block, the jaws, the zero with its axes, the paths and the tool going along them. It draws only when something
// changes and gives everything back on closing.

import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import type { MallaLeida } from '../dominio/stl.ts'
import { numero, t } from '../idioma/idioma.ts'
import { COLOR_COMPONENTE, COLOR_PIEZA, COLOR_TORNILLO, direccionesDeVista, type Vista } from '../visor/visor.ts'
import { countUpTo, linesOf, pointAt, rowAt, type Lines, type Track } from './plan-path.ts'
import { axisNumber } from './plan-rules.ts'
import { toolProfile } from './plan-tool.ts'
import type { Level, Operation, Setup, Tool, Vec3 } from './types.ts'

export type Body = 'part' | 'result'
export interface Layers { body: Body; stock: boolean; jaws: boolean; rapids: boolean }

interface PathDrawn {
  track: Track
  lines: Lines
  /** Without the operation chosen, only this one is seen, in grey. */
  other: THREE.LineSegments
  /** What has been run and what is still to run share their points: only how many are drawn changes. */
  done: THREE.LineSegments
  rest: THREE.LineSegments
  /** Seen through the part: a drilled hole is all inside it. */
  behind: THREE.LineSegments
  hops: THREE.LineSegments
}

const UP = new THREE.Vector3(0, 0, 1)
const EDGES_UP_TO = 300_000
/** From here on the lines cover everything: seen through the part they add nothing, and without a graphics card they cost a third of the time. */
const BEHIND_UP_TO = 60_000
const RULER = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]

export class PlanViewer {
  readonly canvas: HTMLCanvasElement
  /** How many times it has drawn (at rest it does not go up). */
  frames = 0
  private readonly host: HTMLElement
  private readonly renderer: THREE.WebGLRenderer
  private readonly scene = new THREE.Scene()
  private readonly camera = new THREE.PerspectiveCamera(32, 1, 0.1, 10000)
  private readonly controls: OrbitControls
  private readonly fixed = new THREE.Group()
  private readonly jaws = new THREE.Group()
  private readonly block = new THREE.Group()
  private readonly part = new THREE.Group()
  private readonly result = new THREE.Group()
  private readonly paths = new THREE.Group()
  private readonly tool = new THREE.Group()
  private readonly byHand = new THREE.Group()
  private readonly mark: THREE.Points
  private readonly drawn = new Map<string, PathDrawn>()
  private readonly gizmo: SVGSVGElement
  private readonly ruler: HTMLDivElement
  private readonly axes: { el: HTMLSpanElement; at: THREE.Vector3 }[]
  private readonly probe = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
  private readonly sizes: ResizeObserver
  private readonly theme: MutationObserver
  private readonly ink = {
    cut: new THREE.LineBasicMaterial(),
    rest: new THREE.LineBasicMaterial({ transparent: true, opacity: 0.35, depthWrite: false }),
    behind: new THREE.LineBasicMaterial({ transparent: true, opacity: 0.22, depthTest: false, depthWrite: false }),
    other: new THREE.LineBasicMaterial({ transparent: true, opacity: 0.2, depthWrite: false }),
    hop: new THREE.LineDashedMaterial({ transparent: true, opacity: 0.85, depthWrite: false }),
    edge: new THREE.LineBasicMaterial({ transparent: true, opacity: 0.55, depthWrite: false }),
    axis: new THREE.MeshBasicMaterial(),
    zero: new THREE.MeshBasicMaterial(),
    // Seen through the part and the paths: it is what the hands look for.
    touch: new THREE.MeshBasicMaterial({ transparent: true, depthTest: false, depthWrite: false }),
  }
  private readonly paint = {
    part: new THREE.MeshStandardMaterial({ color: COLOR_PIEZA, roughness: 0.66, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }),
    partEdge: new THREE.LineBasicMaterial({ color: 0x2a3040, transparent: true, opacity: 0.28, depthWrite: false }),
    block: new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.07, depthWrite: false, side: THREE.DoubleSide }),
    jaw: new THREE.MeshStandardMaterial({ color: COLOR_COMPONENTE, roughness: 0.55, transparent: true, opacity: 0.2, depthWrite: false }),
    /** What the person puts beside a thin wall: denser than the jaws, so that it is not taken for one of them. */
    rest: new THREE.MeshStandardMaterial({ roughness: 0.55, transparent: true, opacity: 0.6, depthWrite: false }),
    cutting: new THREE.MeshStandardMaterial({ color: 0x8d9199, roughness: 0.3, metalness: 0.6 }),
    // It is wide: what it would hide is seen through it.
    holder: new THREE.MeshStandardMaterial({ color: COLOR_TORNILLO, roughness: 0.5, transparent: true, opacity: 0.3, depthWrite: false, side: THREE.DoubleSide }),
    shank: new THREE.MeshStandardMaterial({ color: COLOR_TORNILLO, roughness: 0.38, metalness: 0.55 }),
  }
  /** Where the new tool of the step chosen is touched off, with the Z to write there. */
  private readonly touch = { group: new THREE.Group(), at: new THREE.Vector3(), el: document.createElement('span') }
  private setup: Setup | null = null
  private layers: Layers = { body: 'part', stock: true, jaws: true, rapids: true }
  private chosen: string | null = null
  private minute = 0
  private asked = 0
  private closed = false

  constructor(host: HTMLElement) {
    this.host = host
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    this.renderer.toneMapping = THREE.NeutralToneMapping
    this.canvas = this.renderer.domElement
    this.canvas.className = 'visor-lienzo'
    this.canvas.setAttribute('role', 'img')
    this.canvas.setAttribute('aria-label', t('machining.plan.viewer.canvas'))
    host.appendChild(this.canvas)

    this.scene.environment = this.lightMap()
    this.scene.environmentIntensity = 0.75
    const sun = new THREE.DirectionalLight(0xffffff, 1)
    sun.position.set(-0.4, -0.7, 1)
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xcfcfcf, 0.7), sun)

    this.mark = new THREE.Points(
      new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0], 3)),
      new THREE.PointsMaterial({ size: 26, sizeAttenuation: false, map: ringTexture(), transparent: true, depthTest: false, depthWrite: false }),
    )
    this.mark.visible = false
    this.mark.renderOrder = 9
    this.scene.add(this.fixed, this.block, this.jaws, this.part, this.result, this.paths, this.byHand, this.touch.group, this.tool, this.mark)
    this.part.matrixAutoUpdate = false

    this.camera.up.copy(UP)
    this.controls = new OrbitControls(this.camera, this.canvas)
    this.controls.enableDamping = false
    this.controls.screenSpacePanning = true
    this.controls.zoomToCursor = true
    this.controls.rotateSpeed = 0.9
    this.controls.addEventListener('change', this.draw)
    this.camera.position.set(200, -200, 160)

    this.gizmo = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    this.gizmo.setAttribute('class', 'visor-ejes')
    this.gizmo.setAttribute('viewBox', '-30 -30 60 60')
    this.gizmo.setAttribute('aria-hidden', 'true')
    this.ruler = document.createElement('div')
    this.ruler.className = 'visor-regla'
    this.ruler.setAttribute('aria-hidden', 'true')
    this.axes = ['X', 'Y', 'Z'].map((name) => {
      const el = document.createElement('span')
      el.className = 'plan-axis'
      el.setAttribute('aria-hidden', 'true')
      el.textContent = name
      return { el, at: new THREE.Vector3() }
    })
    this.touch.el.className = 'plan-axis plan-axis--touch'
    this.touch.el.setAttribute('aria-hidden', 'true')
    host.append(this.gizmo, this.ruler, ...this.axes.map((a) => a.el), this.touch.el)

    this.canvas.addEventListener('webglcontextlost', keep)
    // After three's own listener, which was put there when the renderer was made.
    this.canvas.addEventListener('webglcontextrestored', this.contextBack)
    this.sizes = new ResizeObserver(() => this.fitCanvas())
    this.sizes.observe(host)
    this.theme = new MutationObserver(() => this.takeTheme())
    this.theme.observe(document.documentElement, { attributes: true })
    this.takeTheme()
    this.fitCanvas()
  }

  // ---------------------------------------------------------------- what is seen

  /** Another setup: its block, its jaws and its zero. Its paths and its solids are put afterwards, as they are read. */
  putSetup(s: Setup, keepCamera: boolean): void {
    this.setup = s
    for (const g of [this.fixed, this.block, this.jaws, this.byHand]) empty(g)
    for (const id of [...this.drawn.keys()]) this.dropPath(id)
    this.putResult(null)
    this.unmark()
    const [sx, sy, sz] = s.stock_mm
    this.block.add(...box([0, 0, -sz, sx, sy, 0], this.paint.block, this.ink.edge))
    // In a vise the first two are the jaws, and the others the blocks beside a wall. On the board, all of them hold.
    const jaws = s.holding === 'vise' || s.holding === 'fixture_plate' ? 2 : s.keepout.length
    s.keepout.forEach((b, i) => this.jaws.add(...box(b, i < jaws ? this.paint.jaw : this.paint.rest, this.ink.edge)))
    for (const p of s.pins) {
      const pin = new THREE.Mesh(new THREE.CylinderGeometry(p.d_mm / 2, p.d_mm / 2, p.depth_mm, 24).rotateX(Math.PI / 2).translate(p.x, p.y, -sz - p.depth_mm / 2), this.paint.jaw)
      this.jaws.add(pin)
    }
    const long = Math.min(40, Math.max(8, Math.max(sx, sy) * 0.2))
    this.axes.forEach((a, i) => {
      const dir = new THREE.Vector3().setComponent(i, 1)
      const turn = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir)
      const line = new THREE.CylinderGeometry(long / 90, long / 90, long, 8).translate(0, long / 2, 0).applyQuaternion(turn)
      const tip = new THREE.ConeGeometry(long / 28, long / 8, 16).translate(0, long, 0).applyQuaternion(turn)
      this.fixed.add(new THREE.Mesh(line, this.ink.axis), new THREE.Mesh(tip, this.ink.axis))
      a.at.copy(dir).multiplyScalar(long * 1.22)
    })
    this.fixed.add(new THREE.Mesh(new THREE.SphereGeometry(long / 22, 20, 14), this.ink.zero))
    this.ink.hop.dashSize = Math.max(sx, sy) / 70
    this.ink.hop.gapSize = Math.max(sx, sy) / 90
    this.part.matrix.set(...(s.matrix.flat() as Parameters<THREE.Matrix4['set']>))
    this.applyLayers()
    if (!keepCamera) this.view('iso')
    this.draw()
  }

  /** `m` in the frame of the part: `Setup.matrix` takes it to its place. */
  putPart(m: MallaLeida | null): void {
    this.putSolid(this.part, m, true)
  }

  /** What is left of the block after this setup, already in its frame. */
  putResult(m: MallaLeida | null): void {
    this.putSolid(this.result, m, false)
  }

  putLayers(l: Layers): void {
    this.layers = l
    this.applyLayers()
    this.draw()
  }

  // ---------------------------------------------------------------- paths and tool

  putPath(id: string, track: Track): void {
    this.dropPath(id)
    const lines = linesOf(track.moves)
    const cut = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(lines.cut, 3))
    const rapid = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(lines.rapid, 3)).setAttribute('lineDistance', new THREE.BufferAttribute(lines.rapidDistance, 1))
    // The same points in the graphics card for the three; `rest` starts where `done` ends.
    const same = () => new THREE.BufferGeometry().setAttribute('position', cut.getAttribute('position'))
    const make = (g: THREE.BufferGeometry, m: THREE.Material, order: number) => {
      const l = new THREE.LineSegments(g, m)
      l.renderOrder = order
      l.frustumCulled = false
      this.paths.add(l)
      return l
    }
    this.drawn.set(id, {
      track, lines, other: make(cut, this.ink.other, 2), behind: make(cut, this.ink.behind, 3), rest: make(same(), this.ink.rest, 4), done: make(same(), this.ink.cut, 5), hops: make(rapid, this.ink.hop, 3),
    })
    this.applyChoice()
    this.draw()
  }

  /** The operation looked at, with its tool at the start; the others are left faint. */
  choose(o: Operation | null, tool: Tool | null): void {
    this.chosen = o?.id ?? null
    this.minute = 0
    this.unmark()
    empty(this.tool)
    empty(this.byHand)
    if (tool && o && !o.manual) {
      const { cutting, shank, holder } = toolProfile(tool)
      for (const [profile, m] of [[cutting, this.paint.cutting], [shank, this.paint.shank], [holder, this.paint.holder]] as const) {
        if (profile.length === 0) continue
        this.tool.add(new THREE.Mesh(new THREE.LatheGeometry(profile.map(([r, z]) => new THREE.Vector2(r, z)), 40).rotateX(Math.PI / 2), m))
      }
    }
    // A step done by hand has no path: what is seen is where it is done.
    if (o?.manual) {
      for (const h of o.holes) {
        const ring = new THREE.Mesh(new THREE.TorusGeometry(h.d_mm / 2 + 0.6, 0.35, 10, 40).translate(h.x, h.y, h.z_top + 0.3), this.ink.zero)
        this.byHand.add(ring)
      }
    }
    this.putTouch(o)
    this.applyChoice()
    this.draw()
  }

  /** Takes the tool to that minute of the operation chosen. */
  goTo(minute: number): void {
    this.minute = minute
    this.applyTime()
    this.draw()
  }

  /** Points at a place (a fault of the simulation) and goes near it. */
  signal(at: Vec3, level: Level): void {
    this.mark.position.set(...at)
    this.mark.visible = true
    ;(this.mark.material as THREE.PointsMaterial).color = this.colour(level === 'error' ? '--falla' : level === 'warning' ? '--mirar' : '--acento')
    const [sx, sy, sz] = this.setup?.stock_mm ?? [50, 50, 20]
    this.lookAt(this.mark.position, Math.max(10, Math.hypot(sx, sy, sz) * 0.22), this.camera.position.clone().sub(this.controls.target))
  }

  unmark(): void {
    this.mark.visible = false
    this.draw()
  }

  // ---------------------------------------------------------------- camera

  view(v: Vista): void {
    this.fit(direccionesDeVista(UP)[v])
  }

  fit(from: THREE.Vector3 = this.camera.position.clone().sub(this.controls.target)): void {
    if (!this.setup) return
    const [sx, sy, sz] = this.setup.stock_mm
    this.lookAt(new THREE.Vector3(sx / 2, sy / 2, -sz / 2), Math.hypot(sx, sy, sz) / 2 * 1.25, from)
  }

  private lookAt(centre: THREE.Vector3, radius: number, from: THREE.Vector3): void {
    const dir = from.clone().normalize()
    // Straight from above, «up» on the screen needs a hair of tilt.
    if (Math.abs(dir.dot(UP)) > 0.999) dir.add(new THREE.Vector3(0, -0.002, 0)).normalize()
    const v = THREE.MathUtils.degToRad(this.camera.fov)
    const h = 2 * Math.atan(Math.tan(v / 2) * this.camera.aspect)
    const far = radius / Math.sin(Math.min(v, h) / 2)
    this.controls.target.copy(centre)
    this.camera.position.copy(centre).addScaledVector(dir, far)
    this.camera.near = Math.max(far / 200, 0.05)
    this.camera.far = far * 20 + 2000
    this.camera.updateProjectionMatrix()
    this.controls.update()
    this.draw()
  }

  // ---------------------------------------------------------------- for the tests and the measures

  /** Draws now and waits for the graphics card: what a whole frame costs, in ms. */
  drawNow(): number {
    const t0 = performance.now()
    this.render()
    const gl = this.renderer.getContext()
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4))
    return performance.now() - t0
  }

  state(): { setup: string | null; chosen: string | null; paths: string[]; done: number; rest: number; tool: Vec3 | null; marked: Vec3 | null; touch: Vec3 | null; rests: number; layers: Layers; triangles: { part: number; result: number }; geometries: number } {
    const p = this.chosen === null ? undefined : this.drawn.get(this.chosen)
    const triangles = (g: THREE.Group) => g.children.reduce((n, m) => n + (m instanceof THREE.Mesh ? (m.geometry as THREE.BufferGeometry).getAttribute('position').count / 3 : 0), 0)
    return {
      setup: this.setup?.id ?? null, chosen: this.chosen, paths: [...this.drawn.keys()], done: (p?.done.geometry.drawRange.count ?? 0) / 2, rest: (p?.rest.geometry.drawRange.count ?? 0) / 2,
      tool: this.tool.visible && this.tool.children.length > 0 ? this.tool.position.toArray() : null, marked: this.mark.visible ? this.mark.position.toArray() : null, touch: this.touch.group.visible ? this.touch.at.toArray() : null, layers: this.layers,
      rests: this.jaws.children.filter((m) => m instanceof THREE.Mesh && m.material === this.paint.rest).length,
      triangles: { part: triangles(this.part), result: triangles(this.result) }, geometries: this.renderer.info.memory.geometries,
    }
  }

  close(): void {
    this.closed = true
    cancelAnimationFrame(this.asked)
    this.sizes.disconnect()
    this.theme.disconnect()
    this.controls.dispose()
    for (const id of [...this.drawn.keys()]) this.dropPath(id)
    for (const g of [this.fixed, this.block, this.jaws, this.part, this.result, this.tool, this.byHand, this.touch.group]) empty(g)
    this.mark.geometry.dispose()
    ;(this.mark.material as THREE.PointsMaterial).map?.dispose()
    for (const m of [this.mark.material as THREE.Material, ...Object.values(this.ink), ...Object.values(this.paint)]) m.dispose()
    this.scene.environment?.dispose()
    this.renderer.dispose()
    // The card gives the memory back now, not when the page is next cleaned up: this section is opened and closed many times.
    this.canvas.removeEventListener('webglcontextlost', keep)
    this.canvas.removeEventListener('webglcontextrestored', this.contextBack)
    this.renderer.forceContextLoss()
    for (const el of [this.canvas, this.gizmo, this.ruler, ...this.axes.map((a) => a.el), this.touch.el]) el.remove()
  }

  // ---------------------------------------------------------------- inside

  private putTouch(o: Operation | null): void {
    const { group, at, el } = this.touch
    empty(group)
    const x = o && !o.manual ? o.touch : null
    group.visible = x !== null
    el.hidden = x === null
    if (x === null) return
    at.set(x.x, x.y, x.z_mm)
    el.textContent = x.measure_mm === null ? `Z ${axisNumber(x.z_mm)}` : t('machining.plan.touch.formula', { mm: numero(x.measure_mm - x.z_mm, 3) })
    const [sx, sy] = this.setup?.stock_mm ?? [50, 50]
    // No wider than what is flat there.
    const r = Math.min(x.flat_mm / 2 || Infinity, Math.max(sx, sy) * 0.045)
    for (const g of [new THREE.RingGeometry(r * 0.72, r, 48), new THREE.CircleGeometry(r * 0.26, 24)]) {
      const m = new THREE.Mesh(g.translate(x.x, x.y, x.z_mm), this.ink.touch)
      m.renderOrder = 8
      group.add(m)
    }
  }

  private putSolid(g: THREE.Group, m: MallaLeida | null, edges: boolean): void {
    empty(g)
    if (m) {
      const geo = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(m.posiciones, 3)).setAttribute('normal', new THREE.BufferAttribute(m.normales, 3))
      g.add(new THREE.Mesh(geo, this.paint.part))
      if (edges && m.triangulos <= EDGES_UP_TO) g.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo, 28), this.paint.partEdge))
    }
    this.applyLayers()
    this.draw()
  }

  private dropPath(id: string): void {
    const p = this.drawn.get(id)
    if (!p) return
    for (const l of [p.other, p.behind, p.rest, p.done, p.hops]) {
      this.paths.remove(l)
      l.geometry.dispose()
    }
    this.drawn.delete(id)
  }

  private applyLayers(): void {
    this.block.visible = this.layers.stock
    this.jaws.visible = this.layers.jaws
    // While what is left has not been read, the part stays: an empty viewer says nothing.
    const left = this.layers.body === 'result' && this.result.children.length > 0
    this.result.visible = left
    this.part.visible = !left
    this.applyChoice()
  }

  private applyChoice(): void {
    for (const [id, p] of this.drawn) {
      const mine = id === this.chosen
      p.other.visible = !mine
      for (const l of [p.rest, p.done]) l.visible = mine
      p.behind.visible = mine && p.lines.cutRows.length <= BEHIND_UP_TO
      p.hops.visible = mine && this.layers.rapids
    }
    this.applyTime()
  }

  private applyTime(): void {
    const p = this.chosen === null ? undefined : this.drawn.get(this.chosen)
    this.tool.visible = p !== undefined
    if (!p) return
    this.tool.position.set(...pointAt(p.track, this.minute))
    const all = p.lines.cutRows.length
    // At the start the whole path is seen as it is; from there on, what has been run stands out.
    const n = this.minute <= 0 ? all : countUpTo(p.lines.cutRows, rowAt(p.track, this.minute))
    p.done.geometry.setDrawRange(0, n * 2)
    p.rest.geometry.setDrawRange(n * 2, (all - n) * 2)
  }

  /** Any colour of the theme, however it is written (`color-mix`…). */
  private colour(variable: string): THREE.Color {
    this.canvas.style.color = `var(${variable})`
    this.probe.fillStyle = getComputedStyle(this.canvas).color
    this.probe.fillRect(0, 0, 1, 1)
    const [r, g, b] = this.probe.getImageData(0, 0, 1, 1).data
    return new THREE.Color().setRGB(r! / 255, g! / 255, b! / 255, THREE.SRGBColorSpace)
  }

  /** The light of the room, drawn into a texture: it is lost with the WebGL context. */
  private lightMap(): THREE.Texture {
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    const room = new RoomEnvironment()
    const { texture } = pmrem.fromScene(room, 0.04)
    room.dispose()
    pmrem.dispose()
    return texture
  }

  /**
   * The graphics process has started again. three uploads the shapes and the materials by itself, but it goes back to a black background,
   * it does not draw the light map again, and nobody asks it to draw.
   */
  private readonly contextBack = (): void => {
    if (this.closed) return
    this.scene.environment?.dispose()
    this.scene.environment = this.lightMap()
    this.takeTheme()
  }

  private takeTheme(): void {
    this.renderer.setClearColor(this.colour('--visor-fondo'), 1)
    const [accent, axis, ink] = [this.colour('--acento'), this.colour('--visor-ejes'), this.colour('--tinta-3')]
    for (const m of [this.ink.cut, this.ink.rest, this.ink.behind, this.ink.zero, this.ink.touch]) m.color = accent
    for (const m of [this.ink.other, this.ink.hop, this.ink.edge, this.ink.axis]) m.color = axis
    this.paint.block.color = ink
    this.paint.rest.color = this.colour('--tinta-2')
    this.draw()
  }

  private fitCanvas(): void {
    const [w, h] = [Math.max(1, this.host.clientWidth), Math.max(1, this.host.clientHeight)]
    this.renderer.setSize(w, h, false)
    this.canvas.style.width = `${w}px`
    this.canvas.style.height = `${h}px`
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.draw()
  }

  private readonly draw = (): void => {
    if (this.asked || this.closed) return
    this.asked = requestAnimationFrame(() => {
      this.asked = 0
      this.render()
    })
  }

  private render(): void {
    if (this.closed) return
    this.renderer.render(this.scene, this.camera)
    this.frames++
    this.placeLabels()
  }

  private placeLabels(): void {
    const [w, h] = [this.host.clientWidth || 1, this.host.clientHeight || 1]
    const p = new THREE.Vector3()
    for (const a of [...this.axes, this.touch]) {
      p.copy(a.at).project(this.camera)
      a.el.style.transform = `translate(-50%, -50%) translate(${((p.x + 1) / 2 * w).toFixed(1)}px, ${((1 - p.y) / 2 * h).toFixed(1)}px)`
    }
    const q = this.camera.quaternion.clone().invert()
    this.gizmo.innerHTML = ['X', 'Y', 'Z'].map((n, i) => ({ n, v: new THREE.Vector3().setComponent(i, 1).applyQuaternion(q) })).sort((a, b) => a.v.z - b.v.z).map(({ n, v }) => {
      const seen = (0.45 + 0.55 * (v.z + 1) / 2).toFixed(2)
      const [x, y] = [v.x * 19, -v.y * 19]
      return `<line x1="0" y1="0" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="currentColor" stroke-width="1.1" stroke-linecap="round" opacity="${seen}"/>`
        + `<text x="${(x * 1.32).toFixed(1)}" y="${(y * 1.32 + 3).toFixed(1)}" text-anchor="middle" font-size="8.5" fill="currentColor" opacity="${seen}">${n}</text>`
    }).join('')
    const mm = 2 * this.camera.position.distanceTo(this.controls.target) * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2) / h
    const long = RULER.find((x) => x / mm >= 70) ?? RULER.at(-1)!
    this.ruler.style.setProperty('--largo', `${(long / mm).toFixed(1)}px`)
    this.ruler.textContent = `${numero(long)} mm`
  }
}

/** Without this the context never comes back. What is done when it does: `contextBack`. */
const keep = (e: Event): void => e.preventDefault()

/** `[xmin, ymin, zmin, xmax, ymax, zmax]`: its faces and its edges. */
function box(b: readonly number[], faces: THREE.Material, edges: THREE.Material): THREE.Object3D[] {
  const [x0, y0, z0, x1, y1, z1] = b as [number, number, number, number, number, number]
  const g = new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0).translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
  return [new THREE.Mesh(g, faces), new THREE.LineSegments(new THREE.EdgesGeometry(g), edges)]
}

/** The materials are of the viewer: only the shapes go. */
function empty(g: THREE.Group): void {
  for (const o of g.children) if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) (o.geometry as THREE.BufferGeometry).dispose()
  g.clear()
}

/** A white ring with a dot, of 64 × 64. */
function ringTexture(): THREE.DataTexture {
  const n = 64
  const px = new Uint8Array(n * n * 4)
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const r = Math.hypot(x + 0.5 - n / 2, y + 0.5 - n / 2)
      const cover = Math.max(1 - Math.max(0, Math.abs(r - 25) - 4), 1 - Math.max(0, r - 6))
      px.set([255, 255, 255, 255 * Math.min(1, Math.max(0, cover))], (y * n + x) * 4)
    }
  }
  const tx = new THREE.DataTexture(px, n, n)
  tx.magFilter = tx.minFilter = THREE.LinearFilter
  tx.needsUpdate = true
  return tx
}
