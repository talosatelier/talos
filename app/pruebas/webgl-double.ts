// A DOM and a WebGL2 of nothing, as small as the 3D viewer of «Electronics» needs, to run it whole without a browser: three works as always,
// and what it asks the card for is counted instead of drawn. What is seen is looked at in a browser: here, what is made, given back and said.
// It has to be imported before the viewer.

type Any = any

/** What the card holds now, by kind: it goes back to nothing when all is given back. */
export const held: Record<string, number> = { Buffer: 0, VertexArray: 0, Texture: 0, Framebuffer: 0, Renderbuffer: 0, Program: 0, Shader: 0 }
/** The frames that have been asked for and not drawn yet, and the observers that are alive. */
const asked = new Map<number, (now: number) => void>()
export const observers: { kind: 'size' | 'theme'; run: () => void; options?: Any }[] = []
/** What `readPixels` puts in the points it is asked for, and how many times it has been asked. */
export const card = { reads: 0, pixels: null as ((px: Uint8Array, w: number, h: number) => void) | null }
/** With «reduce motion» the camera is at once where it goes, and no light runs. */
export const motion = { reduced: true }
let clock = 1000
let count = 0

/** The frames that were asked for, `ms` later. Answers how many there were. */
export function nextFrame(ms = 16): number {
  clock += ms
  const all = [...asked.values()]
  asked.clear()
  for (const f of all) f(clock)
  return all.length
}

export class Element {
  style: Record<string, string> = {}
  children: Element[] = []
  width = 300
  height = 150
  clientWidth = 1200
  clientHeight = 800
  className = ''
  parent: Element | null = null
  private readonly heard: [string, (e: Any) => void][] = []
  private context: Any = null
  readonly ownerDocument = globalThis.document
  setAttribute(): void {}
  getRootNode(): Element { return root }
  getBoundingClientRect(): object { return { left: 0, top: 0, width: this.clientWidth, height: this.clientHeight } }
  setPointerCapture(): void {}
  releasePointerCapture(): void {}
  appendChild(e: Element): Element { this.children.push(e); e.parent = this; return e }
  remove(): void { if (this.parent) this.parent.children = this.parent.children.filter((x) => x !== this) }
  addEventListener(name: string, f: (e: Any) => void): void { this.heard.push([name, f]) }
  removeEventListener(name: string, f: (e: Any) => void): void {
    const i = this.heard.findIndex(([n, g]) => n === name && g === f)
    if (i >= 0) this.heard.splice(i, 1)
  }
  fire(name: string, e: object = {}): void { for (const [n, f] of [...this.heard]) if (n === name) f({ preventDefault() {}, ...e }) }
  getContext(kind: string): Any { return this.context ??= kind === '2d' ? paper() : webgl(this) }
}

/** Every call to a 2D canvas, with the paint it was made with. */
export const painted: { name: string; args: Any[]; fillStyle: string }[] = []
function paper(): Any {
  const own: Any = { getImageData: () => ({ data: [40, 40, 40, 255] }) }
  return new Proxy(own, { get: (o, k) => (k in o ? o[k] : (...args: Any[]) => { painted.push({ name: String(k), args, fillStyle: o.fillStyle }) }), set: (o, k, v) => { o[k] = v; return true } })
}

const TYPES: Record<string, number> = { float: 0x1406, vec2: 0x8b50, vec3: 0x8b51, vec4: 0x8b52, mat3: 0x8b5b, mat4: 0x8b5c, int: 0x1404, bool: 0x8b56, sampler2D: 0x8b5e, samplerCube: 0x8b60 }
/** What the sources of a program declare, one `word type name;` after another. */
function declared(program: Any, word: string): { name: string; type: number; size: number }[] {
  const found = new Map<string, number>()
  for (const source of program.sources ?? []) for (const m of source.matchAll(new RegExp(`(?:^|;|\\n)\\s*(?:${word})\\s+(?:(?:highp|mediump|lowp)\\s+)?(\\w+)\\s+(\\w+)\\s*(?=;)`, 'g'))) if (TYPES[m[1]!]) found.set(m[2]!, TYPES[m[1]!]!)
  return [...found].map(([name, type]) => ({ name, type, size: 1 }))
}
function webgl(canvas: Element): Any {
  const mine: Record<string, Set<object>> = {}
  const gl: Any = { canvas, drawingBufferWidth: 1200, drawingBufferHeight: 800, drawingBufferColorSpace: 'srgb' }
  for (const kind of Object.keys(held)) {
    const its = mine[kind] = new Set()
    gl[`create${kind}`] = () => { const o = {}; its.add(o); held[kind]!++; return o }
    gl[`delete${kind}`] = (o: object) => { if (its.delete(o)) held[kind]!-- }
  }
  let lost = false
  const lose = (): void => {
    lost = true
    for (const [kind, its] of Object.entries(mine)) { held[kind]! -= its.size; its.clear() }
  }
  Object.assign(gl, {
    shaderSource: (s: Any, source: string) => { s.source = source },
    attachShader: (p: Any, s: Any) => { (p.sources ??= []).push(s.source) },
    getShaderParameter: () => true, getShaderInfoLog: () => '', getProgramInfoLog: () => '',
    getProgramParameter: (p: Any, what: number) => (what === gl.ACTIVE_UNIFORMS ? (p.uniforms = declared(p, 'uniform')).length : what === gl.ACTIVE_ATTRIBUTES ? (p.attributes = declared(p, 'in|attribute')).length : true),
    getActiveUniform: (p: Any, i: number) => p.uniforms[i], getActiveAttrib: (p: Any, i: number) => p.attributes[i],
    getAttribLocation: (p: Any, name: string) => p.attributes.findIndex((a: Any) => a.name === name), getUniformLocation: (_: Any, name: string) => ({ name }),
    getShaderPrecisionFormat: () => ({ precision: 23, rangeMin: 127, rangeMax: 127 }), getContextAttributes: () => ({ alpha: true, antialias: true }), isContextLost: () => lost,
    getSupportedExtensions: () => [], getExtension: (name: string) => (name === 'WEBGL_lose_context' ? { loseContext: lose, restoreContext() {} } : /EXT_color_buffer|float/.test(name) ? {} : null),
    getParameter: (what: number) => (what === gl.VERSION ? 'WebGL 2.0' : what === gl.SCISSOR_BOX || what === gl.VIEWPORT ? [0, 0, 1200, 800] : 16384),
    checkFramebufferStatus: () => gl.FRAMEBUFFER_COMPLETE,
    readPixels: (_x: number, _y: number, w: number, h: number, _f: number, _t: number, px: Uint8Array) => { card.reads++; card.pixels?.(px, w, h) },
  })
  let next = 40_000
  return new Proxy(gl, { get: (o, k) => (k in o ? o[k] : typeof k === 'string' && /^[A-Z0-9_]+$/.test(k) ? (o[k] = next++) : () => null), set: (o, k, v) => { o[k] = v; return true } })
}

const page: Any = { createElement: () => new Element(), createElementNS: () => new Element(), addEventListener() {}, removeEventListener() {} }
const put = (name: string, value: unknown): void => { Object.defineProperty(globalThis, name, { value, configurable: true, writable: true }) }
put('document', page)
const root = new Element()
page.documentElement = root
const observer = (kind: 'size' | 'theme') => class {
  private readonly mine: (typeof observers)[number]
  constructor(run: () => void) { this.mine = { kind, run } }
  observe(_: unknown, options?: Any): void { this.mine.options = options; observers.push(this.mine) }
  disconnect(): void { const i = observers.indexOf(this.mine); if (i >= 0) observers.splice(i, 1) }
}
put('window', globalThis)
put('HTMLCanvasElement', Element)
put('HTMLImageElement', class {})
put('devicePixelRatio', 1)
put('getComputedStyle', () => ({ color: 'rgb(30, 30, 30)' }))
put('matchMedia', () => ({ get matches() { return motion.reduced }, addEventListener() {}, removeEventListener() {} }))
put('ResizeObserver', observer('size'))
put('MutationObserver', observer('theme'))
put('requestAnimationFrame', (f: (now: number) => void) => { asked.set(++count, f); return count })
put('cancelAnimationFrame', (i: number) => { asked.delete(i) })

/** Somewhere to put a viewer. */
export const host = (): HTMLElement => new Element() as Any
