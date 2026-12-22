// Los avisos de que un número no vale, que quien simuló escribe dentro de su nota. La nota va plegada (D-185); esto es
// lo que se ve sin pulsar. Se enseñan sus palabras, no unas nuestras: los textos salen de `_numeros` y `_de_aguanta`, en
// trabajadores/talos_trabajadores/generar/simulacion.py (pruebas/unidad/avisos-numero.test.ts los lee de ahí).

/** «No cambia con la malla» diría lo contrario: esa no es un aviso. */
const AVISOS = /no es de fiar|no converge|(?<!\bno )cambia con la malla|no es el de la pieza/gi

/** Los trozos de la nota que avisan, tal como están escritos: «no es de fiar», «NO converge», «cambia con la malla»,
 * «no es el de la pieza». */
export function avisoDeNumero(nota: string | null | undefined): string | null {
  const vistos = [...new Set((nota ?? '').match(AVISOS) ?? [])]
  return vistos.length > 0 ? vistos.join(' · ') : null
}

/** Un número que ya avisa en su nombre («OJO: lo más cargado está…»): el nombre no se recorta. */
export const nombreQueAvisa = (nombre: string): boolean => /^OJO:/.test(nombre)
