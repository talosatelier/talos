// Where the boards are photographed: a dark slate room with a wide window above, or a bright one if the theme is light; its background, its
// lights and the soft shadow on its floor.

import * as THREE from 'three'
import { HorizontalBlurShader } from 'three/addons/shaders/HorizontalBlurShader.js'
import { VerticalBlurShader } from 'three/addons/shaders/VerticalBlurShader.js'
import { ORDER } from './ghost.ts'

interface Look { sky: [string, string, string]; faded: string; walls: number; window: number; sun: number; fill: number; ambient: number; env: number; shade: number }
const DARK: Look = { sky: ['#1b1e27', '#2f333e', '#1f252d'], faded: '#2a2e38', walls: 0.075, window: 11, sun: 2.3, fill: 0.9, ambient: 0.35, env: 1, shade: 0.75 }
const LIGHT: Look = { sky: ['#e9ecf1', '#f7f8fa', '#dfe3ea'], faded: '#eceef2', walls: 0.75, window: 6, sun: 1.9, fill: 0.7, ambient: 0.55, env: 0.8, shade: 0.4 }

export class Studio {
  readonly group = new THREE.Group()
  readonly sun = new THREE.DirectionalLight(0xfff4e6, 1)
  /** It goes with the camera, so that no side is left in the dark. */
  readonly fill = new THREE.DirectionalLight(0xdfe8ff, 1)
  private readonly ambient = new THREE.HemisphereLight(0xffffff, 0x8890a0, 0.4)
  private readonly sky: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>
  private readonly floor: THREE.Mesh<THREE.PlaneGeometry, THREE.ShaderMaterial>
  private readonly under = new THREE.OrthographicCamera()
  private readonly shade: [THREE.WebGLRenderTarget, THREE.WebGLRenderTarget]
  private readonly dark = new THREE.ShaderMaterial({
    vertexShader: 'varying float vZ; void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); vZ = gl_Position.z * 0.5 + 0.5; }',
    fragmentShader: 'varying float vZ; void main() { gl_FragColor = vec4(0.0, 0.0, 0.0, pow(clamp(1.0 - vZ, 0.0, 1.0), 1.6)); }',
    side: THREE.DoubleSide, depthTest: false, depthWrite: false,
  })
  private look: Look = DARK
  private readonly toDispose: { dispose(): void }[] = []

  constructor(private readonly renderer: THREE.WebGLRenderer, private readonly scene: THREE.Scene) {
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
    this.shade = [0, 1].map(() => new THREE.WebGLRenderTarget(512, 512, { depthBuffer: false })) as [THREE.WebGLRenderTarget, THREE.WebGLRenderTarget]
    this.floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
      uniforms: { uShade: { value: this.shade[0].texture }, uStrength: { value: 0.7 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform sampler2D uShade; uniform float uStrength; varying vec2 vUv; void main() { gl_FragColor = vec4(0.0, 0.0, 0.0, min(0.9, texture2D(uShade, vec2(1.0 - vUv.x, vUv.y)).a * uStrength)); }',
      transparent: true, depthWrite: false,
    }))
    this.floor.renderOrder = ORDER.floor
    this.floor.visible = false
    this.sun.castShadow = true
    this.sun.shadow.mapSize.set(2048, 2048)
    this.sun.shadow.radius = 2.4
    this.group.add(this.sky, this.floor, this.sun, this.sun.target, this.fill, this.fill.target, this.ambient)
    this.toDispose.push(all, this.sky.material, this.floor.geometry, this.floor.material, this.dark, ...this.shade)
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
    this.scene.environmentIntensity = this.look.env
    this.light()
  }

  /** What the metals reflect. It is drawn into a texture, that is lost with the WebGL context: it is then drawn again. */
  light(): void {
    const { walls, window: glass } = this.look
    const room = new THREE.Scene()
    const made: { dispose(): void }[] = []
    const add = (g: THREE.BufferGeometry, colour: THREE.Color, side: THREE.Side, at?: [number, number, number], look = false): void => {
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: colour, side }))
      if (at) m.position.set(...at)
      if (look) m.lookAt(0, 0, 0)
      made.push(g, m.material)
      room.add(m)
    }
    add(new THREE.BoxGeometry(20, 20, 14), new THREE.Color(0.86, 0.93, 1.1).multiplyScalar(walls), THREE.BackSide)
    add(new THREE.PlaneGeometry(20, 20), new THREE.Color(0.9, 0.95, 1).multiplyScalar(walls * 0.7), THREE.DoubleSide, [0, 0, -6.9])
    const pane = (w: number, h: number, at: [number, number, number], k: number, warm = 0): void => add(new THREE.PlaneGeometry(w, h), new THREE.Color(1 + warm * 0.1, 1, 1 - warm * 0.16).multiplyScalar(glass * k), THREE.DoubleSide, at, true)
    pane(7, 4.5, [1.5, 3.5, 6.6], 1, 1) // the window: above and behind
    pane(1.6, 9, [-8.5, -2, 3.5], 0.55) // a tall one at each side: the lines of light on the cans and on the cables
    pane(1.2, 8, [8.8, -4, 2.5], 0.6, 1)
    pane(6, 1, [0, -9, 4.5], 0.35)
    const maker = new THREE.PMREMGenerator(this.renderer)
    this.scene.environment?.dispose()
    this.scene.environment = maker.fromScene(room, 0.02).texture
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
    this.sun.position.copy(centre).addScaledVector(new THREE.Vector3(0.42, 0.5, 1).normalize(), wide * 4)
    c.left = c.bottom = -wide
    c.right = c.top = wide
    c.near = wide * 0.5
    c.far = wide * 7.5
    c.updateProjectionMatrix()
    this.sun.shadow.normalBias = wide / 900
    this.sun.shadow.bias = -0.0004
    return true
  }

  /** The light that goes with the camera, from its upper left. */
  follow(camera: THREE.Camera, target: THREE.Vector3): void {
    const d = camera.position.distanceTo(target)
    this.fill.target.position.copy(target)
    this.fill.position.copy(new THREE.Vector3(-0.5, 0.6, 0).applyQuaternion(camera.quaternion).multiplyScalar(d)).add(camera.position)
  }

  /** The shadow on the floor, of what is within a tenth of the height from it: drawn from below, and blurred. */
  stand(box: THREE.Box3, things: THREE.Object3D[]): void {
    this.floor.visible = !box.isEmpty()
    if (box.isEmpty()) return
    const [size, centre] = [box.getSize(new THREE.Vector3()), box.getCenter(new THREE.Vector3())]
    const wide = Math.max(size.x, size.y) * 1.9 + 20
    const tall = Math.max(6, size.z * 0.14)
    this.floor.position.set(centre.x, centre.y, box.min.z - Math.max(0.15, size.z * 0.002))
    this.floor.scale.set(wide, wide, 1)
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
    for (const amount of [5, 2.2]) {
      for (const [i, shader, name] of [[0, HorizontalBlurShader, 'h'], [1, VerticalBlurShader, 'v']] as const) {
        const m = new THREE.ShaderMaterial({ ...shader, uniforms: THREE.UniformsUtils.clone(shader.uniforms), depthTest: false })
        m.uniforms.tDiffuse!.value = this.shade[i]!.texture
        m.uniforms[name]!.value = amount / 512
        this.renderer.setRenderTarget(this.shade[1 - i]!)
        this.renderer.clear()
        this.renderer.render(new THREE.Mesh(plane, m), flat)
        m.dispose()
      }
    }
    plane.dispose()
    this.renderer.setRenderTarget(null)
    this.renderer.setClearColor(colour, alpha)
  }

  dispose(): void {
    this.scene.environment?.dispose()
    this.sun.dispose()
    this.fill.dispose()
    for (const d of this.toDispose) d.dispose()
  }
}
