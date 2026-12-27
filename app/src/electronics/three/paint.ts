// The materials. All that is solid is painted by one kind: colour, roughness and metalness come at each vertex (`solid.ts`), so a board with all
// its parts is one drawing. What is not chosen fades towards the background, without being seen through: nothing has to be put in order.

import * as THREE from 'three'

/** What all the materials share. It changes in one place. */
export class Shared {
  /** The colour that what is faded goes to. */
  readonly back = { value: new THREE.Color('#2b2f38') }
  readonly apart = { value: 0 }
  readonly time = { value: 0 }
  /** The table of the cables. */
  readonly table = { value: null as THREE.DataTexture | null }
}

type Shader = Parameters<THREE.Material['onBeforeCompile']>[0]
const FADE = `
  // Faded: a fifth of what it was, almost in grey, over the background.
  { float grey = dot(gl_FragColor.rgb, vec3(0.2126, 0.7152, 0.0722));
    vec3 away = mix(uBack, mix(vec3(grey), gl_FragColor.rgb, 0.4), 0.2);
    gl_FragColor.rgb = mix(away, gl_FragColor.rgb, LIT); }
`
const swap = (code: string, pairs: Record<string, string>): string => {
  let out = code
  for (const [chunk, more] of Object.entries(pairs)) {
    if (!out.includes(chunk)) throw new Error(`three has changed: ${chunk}`)
    out = out.replace(chunk, more)
  }
  return out
}

/** The table of the cables, a column for each: its colour, and whether it is seen through what is before it; lit, seen, bus, pointed at; and where each of its ends goes when all is taken apart. */
export const ROWS = 4
const CABLE_VERTEX = `
uniform sampler2D uTable;
uniform float uApart;
attribute float wire;
attribute float along;
vec4 rowOf(int row) { return texelFetch(uTable, ivec2(int(wire + 0.5), row), 0); }
vec3 movedBy() {
  vec4 a = rowOf(2);
  vec4 b = rowOf(3);
  float t = a.w > 0.0 ? smoothstep(0.0, 1.0, clamp(along / a.w, 0.0, 1.0)) : 0.0;
  return mix(a.xyz, b.xyz, t) * uApart;
}
`

/**
 * A face seen edge on is a hair wide, and its depth goes so far within one point that, being hidden, it comes out in dots through the wall before
 * it (the end of a plug, through its housing). Taken back by half a point of its own slope, it does not; one seen face on stays where it is.
 */
const EDGE_ON = { polygonOffset: true, polygonOffsetFactor: 0.5, polygonOffsetUnits: 0 } as const

/** For the boards and what is on them. `lit`: 1 as it is, 0 faded; `hot`: a bit lighter, under the pointer. */
export function solidPaint(shared: Shared, lit: { value: number }, hot: { value: number }): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ ...EDGE_ON, vertexColors: true })
  m.onBeforeCompile = (s: Shader) => {
    Object.assign(s.uniforms, { uBack: shared.back, uLit: lit, uHot: hot })
    s.vertexShader = swap(s.vertexShader, {
      '#include <common>': '#include <common>\nattribute vec3 finish;\nvarying vec3 vFinish;',
      '#include <begin_vertex>': '#include <begin_vertex>\nvFinish = finish;',
    })
    s.fragmentShader = swap(s.fragmentShader, {
      '#include <common>': '#include <common>\nvarying vec3 vFinish;\nuniform vec3 uBack;\nuniform float uLit;\nuniform float uHot;',
      '#include <roughnessmap_fragment>': 'float roughnessFactor = vFinish.x;',
      '#include <metalnessmap_fragment>': 'float metalnessFactor = vFinish.y;',
      // Something flat gives the sun back as a mirror, and from the other side it was burnt white: the lid of a can, the top of a black switch.
      // What shines is the room; of the sun, a quarter of white at most.
      '#include <lights_fragment_end>': `#include <lights_fragment_end>
        reflectedLight.directSpecular /= 1.0 + 4.0 * max(reflectedLight.directSpecular.r, max(reflectedLight.directSpecular.g, reflectedLight.directSpecular.b));`,
      '#include <opaque_fragment>': `#include <opaque_fragment>\ngl_FragColor.rgb *= 1.0 + 0.5 * uHot;\n${FADE.replace('LIT', 'uLit')}`,
    })
  }
  m.customProgramCacheKey = () => 'electronics-solid'
  return m
}

/** What a solder mask gives back of the light that goes into it: a black one is never as black as the chips on it. */
const VEIL = new THREE.Color().setRGB(0.036, 0.039, 0.047)

/** For the faces of a board: its texture says what is ink, what is metal and how much light gets there; the edges are sharp from near. */
export function facePaint(shared: Shared, lit: { value: number }, hot: { value: number }, print: THREE.Texture, area: { x: number; y: number; w: number; h: number }, mask: string): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ ...EDGE_ON, color: mask })
  m.color.add(VEIL.clone().multiplyScalar(Math.max(0, 1 - 6 * Math.max(m.color.r, m.color.g, m.color.b)))) // only the dark ones: the others have a colour of their own
  m.onBeforeCompile = (s: Shader) => {
    Object.assign(s.uniforms, { uBack: shared.back, uLit: lit, uHot: hot, uPrint: { value: print }, uArea: { value: new THREE.Vector4(area.x, area.y, area.w, area.h) } })
    s.vertexShader = swap(s.vertexShader, {
      '#include <common>': '#include <common>\nuniform vec4 uArea;\nvarying vec2 vPrint;',
      '#include <begin_vertex>': '#include <begin_vertex>\nvPrint = (uv - uArea.xy) / uArea.zw;',
    })
    s.fragmentShader = swap(s.fragmentShader, {
      '#include <common>': '#include <common>\nvarying vec2 vPrint;\nuniform sampler2D uPrint;\nuniform vec3 uBack;\nuniform float uLit;\nuniform float uHot;',
      '#include <color_fragment>': `
        vec4 print = texture2D(uPrint, vPrint);
        vec2 texels = fwidth(vPrint) * vec2(textureSize(uPrint, 0));
        float soft = clamp(0.5 * max(texels.x, texels.y), 0.08, 0.5);
        float inked = smoothstep(0.5 - soft, 0.5 + soft, print.r);
        float metal = smoothstep(0.5 - soft, 0.5 + soft, print.g);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.80, 0.81, 0.80), inked);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.72, 0.53, 0.24), metal);`,
      '#include <roughnessmap_fragment>': 'float roughnessFactor = mix(mix(0.56, 0.8, inked), 0.4, metal);',
      '#include <metalnessmap_fragment>': 'float metalnessFactor = 0.45 * metal;',
      '#include <opaque_fragment>': `outgoingLight *= mix(0.12, 1.0, print.b);\n#include <opaque_fragment>\ngl_FragColor.rgb *= 1.0 + 0.5 * uHot;\n${FADE.replace('LIT', 'uLit')}`,
    })
  }
  m.customProgramCacheKey = () => 'electronics-face'
  return m
}

/** For all the cables at once, with their plugs. */
export function cablePaint(shared: Shared): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ ...EDGE_ON, vertexColors: true })
  m.onBeforeCompile = (s: Shader) => {
    Object.assign(s.uniforms, { uBack: shared.back, uTable: shared.table, uApart: shared.apart, uTime: shared.time })
    s.vertexShader = swap(s.vertexShader, {
      '#include <common>': `#include <common>\n${CABLE_VERTEX}\nattribute vec3 finish;\nvarying vec3 vFinish;\nvarying vec4 vState;\nvarying vec3 vInk;\nvarying float vAlong;`,
      '#include <begin_vertex>': '#include <begin_vertex>\nvFinish = finish;\nvState = rowOf(1);\nvInk = mix(vec3(1.0), rowOf(0).rgb, finish.z);\nvAlong = along;\ntransformed += movedBy();',
      '#include <project_vertex>': '#include <project_vertex>\nif (rowOf(1).y < 0.5) gl_Position = vec4(2.0, 2.0, 2.0, 0.0);',
    })
    s.fragmentShader = swap(s.fragmentShader, {
      '#include <common>': '#include <common>\nvarying vec3 vFinish;\nvarying vec4 vState;\nvarying vec3 vInk;\nvarying float vAlong;\nuniform vec3 uBack;\nuniform float uTime;',
      '#include <color_fragment>': '#include <color_fragment>\ndiffuseColor.rgb *= vInk;',
      '#include <roughnessmap_fragment>': 'float roughnessFactor = vFinish.x;',
      '#include <metalnessmap_fragment>': 'float metalnessFactor = vFinish.y;',
      // A light that runs under the insulation, long and soft, with its head sharper than its tail.
      '#include <opaque_fragment>': `
        float run = fract((vAlong - uTime) / 130.0);
        float light = vState.z * vFinish.z * smoothstep(0.62, 0.93, run) * (1.0 - smoothstep(0.955, 1.0, run));
        outgoingLight = mix(outgoingLight, vec3(1.0) * 0.55 + diffuseColor.rgb * 1.1, light * 0.85);
        #include <opaque_fragment>
        gl_FragColor.rgb *= 1.0 + 0.6 * vState.w;\n${FADE.replace('LIT', 'vState.x')}`,
    })
  }
  m.customProgramCacheKey = () => 'electronics-cables'
  return m
}

/** How many dashes of what is hidden fit in the height of the picture, more or less: from far as from near, they are seen as long. */
const DASHES = 38

/**
 * What is chosen, where something solid is before it: in dashes, as a drawing has what is hidden, for it not to look stuck on what covers it.
 * A wire between a motor and its board has the motor before it from half of the sides. Taken towards who looks by a hair, so that what is
 * already seen of it is not painted twice.
 */
export function cableBehind(shared: Shared): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { uTable: shared.table, uApart: shared.apart },
    vertexShader: `${CABLE_VERTEX}\nflat varying vec3 vInk;\nflat varying float vStep;\nvarying float vAlong;\nvoid main() { vInk = rowOf(0).rgb; vStep = 2.0 / (projectionMatrix[1][1] * ${DASHES}.0); vAlong = along; gl_Position = rowOf(1).y < 0.5 || rowOf(0).w < 0.5 ? vec4(2.0, 2.0, 2.0, 0.0) : projectionMatrix * modelViewMatrix * vec4(position + movedBy(), 1.0); }`,
    // A dash is of a power of two of millimetres: on going nearer each one splits in two, and none of them runs along the wire.
    // One that is almost black is not seen on a black motor: it goes in the grey of the rings.
    fragmentShader: `flat varying vec3 vInk;
flat varying float vStep;
varying float vAlong;
void main() {
  float dash = exp2(round(log2(vStep / gl_FragCoord.w)));
  if (fract(vAlong / dash) > 0.58) discard;
  gl_FragColor = vec4(max(vInk.r, max(vInk.g, vInk.b)) < 0.05 ? vec3(0.323, 0.366, 0.434) : vInk, 0.8);
  #include <colorspace_fragment>
}`,
    transparent: true, depthWrite: false, depthFunc: THREE.GreaterDepth, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -8,
  })
}

/** The shadow of the cables: where they have moved to, and only those that are seen. */
export function cableShadow(shared: Shared): THREE.MeshDepthMaterial {
  const m = new THREE.MeshDepthMaterial()
  m.onBeforeCompile = (s: Shader) => {
    Object.assign(s.uniforms, { uTable: shared.table, uApart: shared.apart })
    s.vertexShader = swap(s.vertexShader, {
      '#include <common>': `#include <common>\n${CABLE_VERTEX}`,
      '#include <begin_vertex>': '#include <begin_vertex>\ntransformed += movedBy();',
      '#include <project_vertex>': '#include <project_vertex>\nif (rowOf(1).y < 0.5) gl_Position = vec4(2.0, 2.0, 2.0, 0.0);',
    })
  }
  m.customProgramCacheKey = () => 'electronics-cable-shadow'
  return m
}

const COLOUR_OF = 'vec4 colourOf(float n) { return vec4(floor(mod(n / 65536.0, 256.0)), floor(mod(n / 256.0, 256.0)), mod(n, 256.0), 255.0) / 255.0; }'

/** Paints each thing with its number: what is under the pointer is read from there. */
export function numberPaint(id: number): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { uId: { value: id } },
    vertexShader: 'void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `uniform float uId;\n${COLOUR_OF}\nvoid main() { gl_FragColor = colourOf(uId); }`,
    side: THREE.DoubleSide,
  })
}

/** The same for the cables: the number of the first one and its column. */
export function cableNumbers(shared: Shared, first: number): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: { uFirst: { value: first }, uTable: shared.table, uApart: shared.apart },
    vertexShader: `${CABLE_VERTEX}\nflat varying float vId;\nuniform float uFirst;\nvoid main() { vId = uFirst + floor(wire + 0.5); gl_Position = rowOf(1).y < 0.5 ? vec4(2.0, 2.0, 2.0, 0.0) : projectionMatrix * modelViewMatrix * vec4(position + movedBy(), 1.0); }`,
    fragmentShader: `flat varying float vId;\n${COLOUR_OF}\nvoid main() { gl_FragColor = colourOf(floor(vId + 0.5)); }`,
    side: THREE.DoubleSide,
  })
}
