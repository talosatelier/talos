// Tipos de stl.mjs (generador de STL binario para las pruebas).
export type Triangulo = [number[], number[], number[]]
export function stlBinario(triangulos: Triangulo[], cabecera?: string): Uint8Array<ArrayBuffer>
export function trianguloscaja(min: number[], max: number[]): Triangulo[]
export function trianguloscilindro(r: number, alto: number, lados: number, centro?: number[]): Triangulo[]
