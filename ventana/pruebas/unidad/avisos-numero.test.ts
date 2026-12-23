// Lo que la columna enseña sin pulsar de la nota de un número. Depende de las palabras que escribe «Generar»: se leen de
// su propio código, para que cambiarlas allí sin cambiar aquí no pase en silencio.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { avisoDeNumero, nombreQueAvisa } from '../../src/dominio/avisos-numero.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'

const FUENTE = readFileSync(new URL('../../../trabajadores/talos_trabajadores/generar/simulacion.py', import.meta.url), 'utf8')

/** Los textos de un trozo de Python, seguidos (los `f"…"` con sus llaves). */
const textos = (py: string) => [...py.matchAll(/"((?:[^"\\\n]|\\.)*)"/g)].map((m) => m[1]!)

/** Cada número que escriben `_numeros` y `_de_aguanta`, con todo el texto que lleva hasta el siguiente. Los de la segunda dejan
 * lo que cambia en una variable de antes (`de_quien`): su texto cuenta en la nota que la lleva. */
function numerosDelGenerador(): { nombre: string; nota: string }[] {
  return [...numerosDe('_numeros'), ...numerosDe('_de_aguanta')]
}
function numerosDe(funcion: string): { nombre: string; nota: string }[] {
  const cuerpo = new RegExp(`^def ${funcion}\\(.*?\\n(?=\\S|$(?![\\s\\S]))`, 'ms').exec(FUENTE)?.[0]
  assert.ok(cuerpo, `\`${funcion}\` ya no está en simulacion.py`)
  const deQuien = textos(/^ *de_quien = (.*)$/m.exec(cuerpo)?.[1] ?? '').join('')
  return cuerpo.split('"nombre":').slice(1).map((trozo) => {
    const [antes, ...resto] = trozo.split('"nota":')
    return { nombre: textos(antes!)[0]!, nota: textos(resto.join('')).join('').replace('{de_quien}', deQuien) }
  })
}

/** Each number, with its warning (in Spanish, the language these tests run in) and whether its name already warns. */
const AS_SHOWN: [name: string, warning: string | null, inTheName: boolean][] = [
  ['WARNING: the highest stress is {aviso[1]}', 'cambia con la malla', true],
  ['Maximum stress', 'NO converge', false],
  ['Peak next to screws and loads', 'no es de fiar', false],
  ['Peak at sharp corners', 'cambia con la malla', false],
  ['Largest displacement', 'NO converge', false],
  ['Applied torque (no arrow)', null, false],
  ['Worst section of “Holds”, solid', null, false],
  ['That section, printed', 'no es el de la pieza', false],
]

test('cada número que escribe «Generar» avisa, o no, como está aquí', () => {
  assert.deepEqual(numerosDelGenerador().map((n) => [n.nombre, avisoDeNumero(n.nota), nombreQueAvisa(n.nombre)]), AS_SHOWN,
    'simulacion.py ha cambiado sus números o sus avisos: mira qué tiene que verse sin pulsar (src/dominio/avisos-numero.ts)')
})

test('in English the same numbers warn, with the words of their note exactly as written', () => {
  ponerIdioma('en')
  try {
    const numbers = numerosDelGenerador()
    assert.deepEqual(numbers.map((n) => avisoDeNumero(n.nota) !== null), AS_SHOWN.map(([, warning]) => warning !== null))
    for (const n of numbers) {
      const warning = avisoDeNumero(n.nota)
      if (warning !== null) assert.ok(n.nota.includes(warning), `“${warning}” is not written like that in the note: ${n.nota}`)
    }
  } finally {
    ponerIdioma('es')
  }
})

test('the warnings of the note, each one once and in its order; without a warning, nothing', () => {
  assert.equal(avisoDeNumero('more than 1.5 mm away from screws and loads; it does NOT converge'), 'NO converge')
  assert.equal(avisoDeNumero('Not reliable: it changes with the mesh, and by a lot: it changes with the mesh'), 'no es de fiar · cambia con la malla')
  assert.equal(avisoDeNumero('it changes with the mesh; not reliable'), 'cambia con la malla · no es de fiar')
  for (const nota of [null, undefined, '', 'solid; the printed part, more', 'it no longer changes with the mesh']) assert.equal(avisoDeNumero(nota), null)
  assert.equal(nombreQueAvisa('Maximum stress'), false)
})
