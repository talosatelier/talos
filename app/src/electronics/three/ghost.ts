// The mechanics, as glass: what is inside is seen whole and in its colours, and of the shell, above all, where it turns away and its edges.
//
// The order it is drawn in is what keeps it clean. The solid things go first. Then, over them: the edges behind the glass, very faint; the
// depth of the glass, without painting anything; its skin, only the one that is nearest at each point (so that ten walls one behind the other do
// not end in fog); and its edges. As the solid things are already there, the depth of the glass hides none of them.

import * as THREE from 'three'
import type { MallaLeida } from '../../dominio/stl.ts'
import { creased } from './crease.ts'

/** What is drawn after what: the solid things are 0. */
export const ORDER = { solid: 0, floor: 1, edgesBehind: 10, depth: 11, skin: 12, edges: 13, pins: 30 } as const

export const GHOST_MIN = 0.05
export const GHOST_MAX = 0.25

/** How opaque the skin is where it is seen at this cosine between it and who looks (1, face on). The same sum is in the shader. */
export const skinOpacity = (opacity: number, facing: number): number => Math.min(0.8, opacity * (0.42 + 3.4 * (1 - Math.abs(facing)) ** 2.4))

const VERTEX = `
varying vec3 vN;
varying vec3 vP;
void main() {
  vec4 p = modelViewMatrix * vec4(position, 1.0);
  vN = normalMatrix * normal;
  vP = p.xyz;
  gl_Position = projectionMatrix * p;
}`

export class Ghost {
  readonly group = new THREE.Group()
  private readonly depth = new THREE.ShaderMaterial({ vertexShader: VERTEX, fragmentShader: 'void main() { gl_FragColor = vec4(0.0); }', colorWrite: false, transparent: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 2 })
  private readonly skin = new THREE.ShaderMaterial({
    uniforms: { uOpacity: { value: 0.12 }, uColour: { value: new THREE.Color('#c3cfe2') }, uShine: { value: 1 } },
    vertexShader: VERTEX,
    fragmentShader: `
uniform float uOpacity;
uniform float uShine;
uniform vec3 uColour;
varying vec3 vN;
varying vec3 vP;
void main() {
  vec3 n = normalize(vN);
  vec3 v = normalize(-vP);
  if (dot(n, v) < 0.0) n = -n;
  float a = min(0.8, uOpacity * (0.42 + 3.4 * pow(1.0 - abs(dot(n, v)), 2.4)));
  // The gleam of a window, up and to the left.
  float gleam = pow(max(dot(n, normalize(v + normalize(vec3(-0.45, 0.8, 0.55)))), 0.0), 60.0) * uShine;
  gl_FragColor = vec4(uColour + gleam * 0.5, min(0.9, a + gleam * uOpacity * 1.6));
  #include <colorspace_fragment>
}`,
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
  })
  private readonly edges = new THREE.LineBasicMaterial({ transparent: true, depthWrite: false, vertexColors: true })
  private readonly behind = new THREE.LineBasicMaterial({ transparent: true, depthWrite: false, vertexColors: true })
  private dark = true

  constructor() {
    this.opacity(0.12)
  }

  /** A body of the mechanics; `matrix` takes it to the assembly. Its middle goes with it, to take it apart. */
  add(id: string, mesh: MallaLeida, matrix: THREE.Matrix4 | null): void {
    const c = creased(mesh.posiciones)
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(c.position, 3))
    g.setAttribute('normal', new THREE.BufferAttribute(c.normal, 3))
    g.setIndex(new THREE.BufferAttribute(c.index, 1))
    const lines = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(c.edges, 3))
    const tone = new Uint8Array((c.edges.length / 3) * 4).fill(255)
    for (let i = 3; i < tone.length; i += 4) tone[i] = Math.round(255 * c.clear ** 0.8)
    lines.setAttribute('color', new THREE.BufferAttribute(tone, 4, true))
    const body = new THREE.Group()
    body.name = id
    const inside = new THREE.Group()
    if (matrix) {
      inside.matrixAutoUpdate = false
      inside.matrix.copy(matrix)
    }
    const put = (o: THREE.Object3D, order: number): void => {
      o.renderOrder = order
      inside.add(o)
    }
    put(new THREE.LineSegments(lines, this.behind), ORDER.edgesBehind)
    put(new THREE.Mesh(g, this.depth), ORDER.depth)
    put(new THREE.Mesh(g, this.skin), ORDER.skin)
    put(new THREE.LineSegments(lines, this.edges), ORDER.edges)
    body.add(inside)
    this.group.add(body)
  }

  opacity(value: number): void {
    const o = Math.min(GHOST_MAX, Math.max(GHOST_MIN, value))
    this.skin.uniforms.uOpacity!.value = o
    this.edges.opacity = Math.min(1, (this.dark ? 0.16 : 0.24) + o * 1.5)
    this.behind.opacity = this.edges.opacity * 0.2
  }

  theme(dark: boolean): void {
    this.dark = dark
    ;(this.skin.uniforms.uColour!.value as THREE.Color).set(dark ? '#bccae0' : '#67758f')
    this.skin.uniforms.uShine!.value = dark ? 1 : 0.35
    for (const m of [this.edges, this.behind]) m.color.set(dark ? '#aebdd6' : '#4d5a72')
    this.opacity(this.skin.uniforms.uOpacity!.value as number)
  }

  /** How many triangles and edges there are. */
  count(): { triangles: number; edges: number } {
    const n = { triangles: 0, edges: 0 }
    this.group.traverse((o) => {
      if (o instanceof THREE.Mesh && o.material === this.skin) n.triangles += (o.geometry as THREE.BufferGeometry).index!.count / 3
      if (o instanceof THREE.LineSegments && o.material === this.edges) n.edges += (o.geometry as THREE.BufferGeometry).getAttribute('position').count / 2
    })
    return n
  }

  clear(): void {
    this.group.traverse((o) => { if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) (o.geometry as THREE.BufferGeometry).dispose() })
    this.group.clear()
  }

  dispose(): void {
    this.clear()
    for (const m of [this.depth, this.skin, this.edges, this.behind]) m.dispose()
  }
}
