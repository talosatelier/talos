// Where the boards are photographed: a dark slate room under a wide and soft ceiling of light, or a bright one if the theme is light; its
// background, its lights and the soft shadow on its floor.

import * as THREE from 'three'
import { HorizontalBlurShader } from 'three/addons/shaders/HorizontalBlurShader.js'
import { VerticalBlurShader } from 'three/addons/shaders/VerticalBlurShader.js'
import { ORDER } from './ghost.ts'

interface Look { sky: [string, string, string]; faded: string; ceiling: number; walls: number; floor: number; window: number; sun: number; lamp: number; fill: number; ambient: number; env: number; shade: number; grid: string; lines: number }
const DARK: Look = { sky: ['#22262f', '#343945', '#262c35'], faded: '#2f343f', ceiling: 0.62, walls: 0.13, floor: 0.09, window: 4.6, sun: 0.8, lamp: 0.62, fill: 1.25, ambient: 0.75, env: 0.9, shade: 0.8, grid: '#74879b', lines: 0.3 }
const LIGHT: Look = { sky: ['#e9ecf1', '#f7f8fa', '#dfe3ea'], faded: '#eceef2', ceiling: 1, walls: 0.6, floor: 0.6, window: 3.6, sun: 1.15, lamp: 0.75, fill: 0.6, ambient: 0.8, env: 0.8, shade: 0.4, grid: '#8d99ab', lines: 0.4 }

/** Where the sun is: above, in front (-Y) and to the left, as in the pictures: what looks at us is lit, and the shadows go away from us. */
const SUN = new THREE.Vector3(-0.38, -0.55, 1).normalize()

const SHADE = 1024

export class Studio {
  readonly group = new THREE.Group()
  readonly sun = new THREE.DirectionalLight(0xfffaf3, 1)
  /** It goes with the camera, so that no side is left in the dark. */
  readonly fill = new THREE.DirectionalLight(0xdfe8ff, 1)
  /** A lamp near what is looked at: there is a pool of light on it, and it goes darker away from it. */
  readonly lamp = new THREE.PointLight(0xfff8ee, 1, 0, 2)
  private readonly ambient = new THREE.HemisphereLight(0xffffff, 0x8890a0, 0.4)
  private readonly sky: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>
  private readonly floor: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>
  /** The lines of the bench, that fade away from what stands on it. */
  private readonly bench: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>
  private readonly under = new THREE.OrthographicCamera()
  /** The shadow on the floor, close and around, and where each is blurred. */
  private readonly shade: [THREE.WebGLRenderTarget, THREE.WebGLRenderTarget, THREE.WebGLRenderTarget, THREE.WebGLRenderTarget]
  private readonly dark = new THREE.ShaderMaterial({
    vertexShader: 'varying float vZ; void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); vZ = gl_Position.z * 0.5 + 0.5; }',
    fragmentShader: 'varying float vZ; void main() { gl_FragColor = vec4(0.0, 0.0, 0.0, pow(clamp(1.0 - vZ, 0.0, 1.0), 1.6)); }',
    side: THREE.DoubleSide, depthTest: false, depthWrite: false,
  })
  private look: Look = DARK
  /** Where the light of the room is drawn: closing its texture alone gives nothing back. */
  private room: THREE.WebGLRenderTarget | null = null
  private readonly toDispose: { dispose(): void }[] = []

  private readonly renderer: THREE.WebGLRenderer
  private readonly scene: THREE.Scene

  constructor(renderer: THREE.WebGLRenderer, scene: THREE.Scene) {
    this.renderer = renderer
    this.scene = scene
    const all = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3))
    this.sky = new THREE.Mesh(all, new THREE.ShaderMaterial({
      uniforms: { uA: { value: new THREE.Color() }, uB: { value: new THREE.Color() }, uC: { value: new THREE.Color() } },
      vertexShader: 'varying vec2 vAt; void main() { vAt = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 1.0, 1.0); }',
      // With a grain of half a level: so wide a gradient would be seen in steps.
      fragmentShader: `uniform vec3 uA; uniform vec3 uB; uniform vec3 uC; varying vec2 vAt;
        float grain(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
        void main() {
          float up = vAt.y;
          vec3 c = up > 0.52 ? mix(uB, uA, smoothstep(0.0, 1.0, (up - 0.52) / 0.48)) : mix(uB, uC, smoothstep(0.0, 1.0, (0.52 - up) / 0.52));
          c *= 1.0 - 0.10 * smoothstep(0.35, 0.95, distance(vAt, vec2(0.5, 0.5)) * 1.25);
          gl_FragColor = vec4(c + (grain(gl_FragCoord.xy) - 0.5) / 255.0, 1.0);
        }`,
      depthTest: false, depthWrite: false,
    }))
    this.sky.frustumCulled = false
    this.sky.renderOrder = -100
    this.shade = [SHADE, SHADE, SHADE / 4, SHADE / 4].map((n) => new THREE.WebGLRenderTarget(n, n, { depthBuffer: false })) as typeof this.shade
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
      uniforms: { uShade: { value: this.shade[0].texture }, uAround: { value: this.shade[2].texture }, uStrength: { value: 0.7 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform sampler2D uShade; uniform sampler2D uAround; uniform float uStrength; varying vec2 vUv; void main() { gl_FragColor = vec4(0.0, 0.0, 0.0, min(0.9, (0.62 * texture2D(uShade, vec2(1.0 - vUv.x, vUv.y)).a + 0.62 * texture2D(uAround, vec2(1.0 - vUv.x, vUv.y)).a) * uStrength)); }',
      transparent: true, depthWrite: false,
    }))
    this.floor.renderOrder = ORDER.floor
    this.floor.visible = false
    this.bench = new THREE.Mesh(this.floor.geometry, new THREE.ShaderMaterial({
      uniforms: { uCell: { value: 10 }, uInk: { value: new THREE.Color() }, uStrength: { value: 0.3 }, uReach: { value: 100 } },
      vertexShader: 'varying vec2 vAt; void main() { vec4 p = modelMatrix * vec4(position, 1.0); vAt = p.xy - modelMatrix[3].xy; gl_Position = projectionMatrix * viewMatrix * p; }',
      // Each line, a pixel wide wherever it is; where they would be closer than a few pixels, they go out instead of shimmering.
      fragmentShader: `uniform float uCell; uniform vec3 uInk; uniform float uStrength; uniform float uReach; varying vec2 vAt;
        float lines(vec2 at, float cell) {
          vec2 q = at / cell;
          vec2 w = max(fwidth(q), vec2(1e-6));
          vec2 near = abs(fract(q - 0.5) - 0.5) / w;
          vec2 on = (1.0 - smoothstep(0.35, 1.25, near)) * (1.0 - smoothstep(0.12, 0.4, w));
          return max(on.x, on.y);
        }
        void main() {
          float far = 1.0 - smoothstep(0.12, 1.0, length(vAt) / uReach);
          gl_FragColor = vec4(uInk, max(lines(vAt, uCell * 5.0), 0.4 * lines(vAt, uCell)) * far * far * uStrength);
        }`,
      transparent: true, depthWrite: false,
    }))
    this.bench.renderOrder = ORDER.floor
    this.bench.visible = false
    this.sun.castShadow = true
    this.sun.shadow.mapSize.set(2048, 2048)
    this.sun.shadow.radius = 2.4
    this.group.add(this.sky, this.floor, this.bench, this.sun, this.sun.target, this.fill, this.fill.target, this.lamp, this.ambient)
    this.toDispose.push(all, this.sky.material, this.floor.geometry, this.floor.material, this.bench.material, this.dark, ...this.shade)
  }

  /** The colour that what is not chosen fades to, in linear. */
  get faded(): THREE.Color { return new THREE.Color(this.look.faded) }

  theme(dark: boolean): void {
    this.look = dark ? DARK : LIGHT
    const raw = (c: string): THREE.Color => new THREE.Color().setStyle(c, THREE.LinearSRGBColorSpace) // it goes to the screen as it is
    const u = this.sky.material.uniforms
    u.uA!.value = raw(this.look.sky[0]); u.uB!.value = raw(this.look.sky[1]); u.uC!.value = raw(this.look.sky[2])
    this.sun.intensity = this.look.sun
    this.fill.intensity = this.look.fill
    this.ambient.intensity = this.look.ambient
    this.floor.material.uniforms.uStrength!.value = this.look.shade
    this.bench.material.uniforms.uInk!.value = raw(this.look.grid)
    this.bench.material.uniforms.uStrength!.value = this.look.lines
    this.scene.environmentIntensity = this.look.env
    this.light()
  }

  /** What the metals reflect. It is drawn into a texture, that is lost with the WebGL context: it is then drawn again. */
  light(): void {
    const { ceiling, walls, floor, window: glass } = this.look
    const room = new THREE.Scene()
    const made: { dispose(): void }[] = []
    const add = (g: THREE.BufferGeometry, colour: THREE.Color, side: THREE.Side, at?: [number, number, number], look = false): void => {
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: colour, side }))
      if (at) m.position.set(...at)
      if (look) m.lookAt(0, 0, 0)
      made.push(g, m.material)
      room.add(m)
    }
    // All around, from the floor to the ceiling, a bit brighter behind and to the right. A flat lid is a mirror: with a small and strong window
    // above it was grey from one side and burnt white from another. It gets as much light from this, and hardly changes as one goes around it.
    const dome = new THREE.SphereGeometry(12, 48, 32)
    const at = dome.getAttribute('position')
    const [d, back] = [new THREE.Vector3(), new THREE.Vector3(0.35, 0.5, 0.8).normalize()]
    dome.setAttribute('color', new THREE.Float32BufferAttribute(Array.from({ length: at.count }, (_, i) => {
      d.fromBufferAttribute(at, i).normalize()
      const up = d.z < 0 ? THREE.MathUtils.lerp(walls, floor, THREE.MathUtils.smoothstep(-d.z, 0, 0.3)) : THREE.MathUtils.lerp(walls, ceiling, THREE.MathUtils.smoothstep(d.z, 0.12, 0.62))
      const k = up * (d.z < 0 ? 1 : 0.85 + 0.3 * Math.max(0, d.dot(back)))
      return [0.98 * k, 0.99 * k, 1.02 * k]
    }).flat(), 3))
    const around = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide })
    room.add(new THREE.Mesh(dome, around))
    made.push(dome, around)
    const pane = (w: number, h: number, at: [number, number, number], k: number, warm = 0): void => add(new THREE.PlaneGeometry(w, h), new THREE.Color(1 + warm * 0.04, 1, 1 - warm * 0.08).multiplyScalar(glass * k), THREE.DoubleSide, at, true)
    pane(1.6, 9, [-8.5, -2, 3.5], 0.55) // a long window at each side: the lines of light on the cans and on the cables
    pane(1.2, 8, [8.8, -4, 2.5], 0.6, 1)
    pane(6, 1, [0, -9, 4.5], 0.35)
    pane(6, 7, [-4, -8.5, 0.5], 0.13) // a big and dim one in front, to the left: the sides of the metals go from grey to dark
    const maker = new THREE.PMREMGenerator(this.renderer)
    this.room?.dispose()
    this.room = maker.fromScene(room, 0.02)
    this.scene.environment = this.room.texture
    maker.dispose()
    for (const m of made) m.dispose()
  }

  /** The sun looks at what is being looked at: its shadows are as fine as what is seen. Says if they have to be drawn again. */
  aim(centre: THREE.Vector3, radius: number): boolean {
    const c = this.sun.shadow.camera
    const [had, r] = [c.right, radius]
    if (had > r * 0.99 && had < r * 1.7 && this.sun.target.position.distanceTo(centre) < had - r * 0.99 + 1e-6) return false
    const wide = r * 1.3
    this.sun.target.position.copy(centre)
    this.sun.position.copy(centre).addScaledVector(SUN, wide * 4)
    c.left = c.bottom = -wide
    c.right = c.top = wide
    c.near = wide * 0.5
    c.far = wide * 7.5
    c.updateProjectionMatrix()
    this.sun.shadow.normalBias = wide / 900
    this.sun.shadow.bias = -0.0004
    return true
  }

  /** The light that goes with the camera, from its upper left; and the lamp, over what it looks at and towards it. `seen`: how much is seen around. */
  follow(camera: THREE.Camera, target: THREE.Vector3, seen: number): void {
    const d = camera.position.distanceTo(target)
    const high = seen * 1.05
    this.lamp.position.copy(camera.position).sub(target).normalize().multiplyScalar(high * 0.55).add(target)
    this.lamp.position.z += high * 0.75
    this.lamp.position.x -= high * 0.18
    this.lamp.intensity = this.look.lamp * this.lamp.position.distanceToSquared(target)
    this.fill.target.position.copy(target)
    this.fill.position.copy(new THREE.Vector3(-0.5, 0.6, 0).applyQuaternion(camera.quaternion).multiplyScalar(d)).add(camera.position)
  }

  /** The shadow on the floor, of what is within a tenth of the height from it: drawn from below, and blurred. */
  stand(box: THREE.Box3, things: THREE.Object3D[]): void {
    this.floor.visible = this.bench.visible = !box.isEmpty()
    if (box.isEmpty()) return
    const [size, centre] = [box.getSize(new THREE.Vector3()), box.getCenter(new THREE.Vector3())]
    const wide = Math.max(size.x, size.y) * 1.9 + 20
    const tall = Math.max(6, size.z * 0.14)
    this.floor.position.set(centre.x, centre.y, box.min.z - Math.max(0.15, size.z * 0.002))
    this.floor.scale.set(wide, wide, 1)
    const reach = Math.max(size.x, size.y, size.z) * 1.5 + 60
    this.bench.position.copy(this.floor.position)
    this.bench.scale.set(reach * 2, reach * 2, 1)
    this.bench.material.uniforms.uReach!.value = reach
    this.bench.material.uniforms.uCell!.value = size.length() > 260 ? 20 : 5
    const c = this.under
    c.left = c.bottom = -wide / 2
    c.right = c.top = wide / 2
    c.near = 0
    c.far = tall
    // Seen from below, X goes to the left: it is read turned over.
    c.position.set(centre.x, centre.y, box.min.z - 0.1)
    c.up.set(0, 1, 0)
    c.lookAt(centre.x, centre.y, box.min.z + 1)
    c.updateProjectionMatrix()
    const from = new THREE.Scene()
    const parents = things.map((o) => o.parent)
    const colour = this.renderer.getClearColor(new THREE.Color())
    const alpha = this.renderer.getClearAlpha()
    things.forEach((o) => from.add(o))
    from.overrideMaterial = this.dark
    this.renderer.setClearColor(0x000000, 0)
    this.renderer.setRenderTarget(this.shade[0])
    this.renderer.clear()
    this.renderer.render(from, c)
    from.overrideMaterial = null
    things.forEach((o, i) => parents[i]?.add(o))
    const plane = new THREE.PlaneGeometry(2, 2)
    const flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
    // Close to what stands on it, sharp; and then, from that one, a wide and weak one around.
    const near = Math.min(0.008, 1.6 / wide)
    const steps: [number, number, typeof HorizontalBlurShader | typeof VerticalBlurShader, string, number][] = [[0, 1, HorizontalBlurShader, 'h', near], [1, 0, VerticalBlurShader, 'v', near], [0, 1, HorizontalBlurShader, 'h', near * 0.45], [1, 0, VerticalBlurShader, 'v', near * 0.45]]
    const spread = Math.min(0.03, (0.05 * Math.min(size.x, size.y) + 1.5) / wide)
    for (const [n, k] of [0.35, 0.8, 1].entries()) steps.push([n === 0 ? 0 : 2, 3, HorizontalBlurShader, 'h', spread * k], [3, 2, VerticalBlurShader, 'v', spread * k])
    for (const [i, to, shader, name, amount] of steps) {
      const m = new THREE.ShaderMaterial({ vertexShader: shader.vertexShader, fragmentShader: shader.fragmentShader, uniforms: { tDiffuse: { value: this.shade[i]!.texture }, [name]: { value: amount } }, depthTest: false })
      this.renderer.setRenderTarget(this.shade[to]!)
      this.renderer.clear()
      this.renderer.render(new THREE.Mesh(plane, m), flat)
      m.dispose()
    }
    plane.dispose()
    this.renderer.setRenderTarget(null)
    this.renderer.setClearColor(colour, alpha)
  }

  dispose(): void {
    this.room?.dispose()
    this.scene.environment = null
    this.sun.dispose()
    this.fill.dispose()
    for (const d of this.toDispose) d.dispose()
  }
}
