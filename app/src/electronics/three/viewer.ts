// The 3D viewer of «Electronics» (three.js): the boards and the cables in colour, inside the mechanics, which is seen through. Millimetres,
// in the frame of the assembly, Z up. It draws only when something changes and gives everything back on closing.

import * as THREE from 'three'
import type { Colocacion } from '../../dominio/colocacion.ts'
import type { MallaLeida } from '../../dominio/stl.ts'
import type { Function, Opened, Selection } from '../types.ts'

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

export type View = 'front' | 'side' | 'top' | 'iso'

export interface ViewerOptions {
  /** What a screen reader says of the canvas. */
  label?: string
}

export class WiringViewer {
  readonly canvas: HTMLCanvasElement
  /** How many times it has drawn (at rest it does not go up). */
  frames = 0
  /** A click, or a tap: what is under it, or null on nothing. It chooses nothing by itself: `select` does. */
  onPick: (what: Selection | null) => void = () => {}
  /** The pointer goes over something else, or over nothing. */
  onHover: (what: Selection | null) => void = () => {}
  private readonly renderer: THREE.WebGLRenderer

  constructor(host: HTMLElement, options: ViewerOptions = {}) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    this.canvas = this.renderer.domElement
    this.canvas.className = 'visor-lienzo'
    this.canvas.setAttribute('role', 'img')
    if (options.label) this.canvas.setAttribute('aria-label', options.label)
    host.appendChild(this.canvas)
  }

  /**
   * Draws a design. `load` gives the bytes of a file of the preview folder (`opened.models`, and `opened.mechanics` if it has any). It is
   * done when all is on screen; a file that cannot be read does not stop the others, and is in what it answers.
   */
  async open(_opened: Opened, _load: (file: string) => Promise<ArrayBuffer>): Promise<{ failed: string[] }> {
    return { failed: [] }
  }

  /** The mechanics of the open assembly, in place of that of the preview. */
  mechanics(_bodies: Body[]): void {}

  /** What is chosen, in full colour with what goes with it; the rest is dimmed, and is still seen. */
  select(_what: Selection | null, _related: Related | null = null): void {}

  layers(_l: Layers): void {}

  /** How much of the mechanics is seen: from 0.05 to 0.25. */
  ghost(_opacity: number): void {}

  /** Takes the parts of the mechanics away from the middle, with what each one carries: from 0 to 1. */
  explode(_amount: number): void {}

  /** A light that runs along the buses. With «reduce motion» it stays still. */
  flow(_on: boolean): void {}

  view(_v: View): void {}

  /** Everything, or what is said. */
  fit(_target?: Selection): void {}

  destroy(): void {
    this.renderer.dispose()
    this.renderer.forceContextLoss()
    this.canvas.remove()
  }
}
