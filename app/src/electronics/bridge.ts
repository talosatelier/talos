// What the page and the main process say to each other of «Electronics» (electron/electronics.ts). The shapes of a design are in types.ts,
// which is the contract with the program.

import type { Text } from './types.ts'

/** Where a design is: an example, which comes with the program, or `<project>/electronics/<id>.json`. */
export interface DesignRef { source: 'example' | 'project'; id: string }
export interface About { do: 'open'; design: DesignRef }

export interface Example { id: string; name: Text; description: Text }
export interface LibraryEntry { id: string; name: string; maker: string; kind: string }
/** What the program answers to `options`. */
export interface WhatCan { version: string; rules: number; examples: Example[]; parts: LibraryEntry[] }

/** A design of the project, as its file says it. `name` null: the file is there and cannot be read. `sha256`: of it and of the parts of the project it names. */
export interface DesignEntry { id: string; name: Text | null; sha256: string | null }
export interface DesignList {
  designs: DesignEntry[]
  /** Files that are there with a name a design cannot have: they cannot be opened. */
  misnamed: string[]
  /** Those that do not fit. */
  more: number
  /** Whether there is a project open. */
  project: boolean
  /** Why it is not known which ones there are, or null. */
  trouble: string | null
}

export interface Running extends About { phase: string }
export interface Failure extends About { text: string; code: string | null }
/** `sha256`: of the design it was opened from and the parts of the project it names, to know if any has changed since; null in an example. */
export interface Done extends About { sha256: string | null; turn: number }

/** `window.talosElectronics`. Whatever it gives is of another process: `read.ts` looks at all of it. */
export interface ElectronicsBridge {
  quePuede(): Promise<unknown>
  hacer(x: { do: 'open'; design: DesignRef }): Promise<unknown>
  cancelar(): Promise<unknown>
  alCambiar(f: (x: unknown) => void): void
  /** A file of the design that is open, by its name in the contract. */
  leer(x: { file: string }): Promise<unknown>
  lista(): Promise<unknown>
}
