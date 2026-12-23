// Los avisos de que un número no vale, que quien simuló escribe dentro de su nota. La nota va plegada (D-185); esto es
// lo que se ve sin pulsar. Los textos salen de `_numeros` y `_de_aguanta`, en
// trabajadores/talos_trabajadores/generar/simulacion.py (pruebas/unidad/avisos-numero.test.ts los lee de ahí).
// They are written in English: they are looked for here and shown with the words of the dictionary, whose English ones
// are those of the note.

import { t, type ClaveSimple } from '../idioma/idioma.ts'

/** What to look for in the note, and what to show. “No longer changes with the mesh” says the opposite: not a warning. */
const WARNINGS: readonly (readonly [pattern: RegExp, key: ClaveSimple])[] = [
  [/\bnot reliable\b/i, 'sim.number.notReliable'],
  [/\bdoes not converge\b/i, 'sim.number.doesNotConverge'],
  [/(?<!\bno longer )\bchanges with the mesh\b/i, 'sim.number.changesWithTheMesh'],
  [/\bnot the safety factor of the part\b/i, 'sim.number.notTheOneOfThePart'],
]

/** The warnings in the note, in the order they come in it and each one once, in the language of the window. */
export function avisoDeNumero(nota: string | null | undefined): string | null {
  const found = WARNINGS.map(([pattern, key]) => ({ at: (nota ?? '').search(pattern), key })).filter((x) => x.at >= 0).sort((a, b) => a.at - b.at)
  return found.length > 0 ? found.map((x) => t(x.key)).join(' · ') : null
}

/** Un número que ya avisa en su nombre («WARNING: the highest stress is…»): el nombre no se recorta. */
export const nombreQueAvisa = (nombre: string): boolean => /^WARNING:/.test(nombre)
