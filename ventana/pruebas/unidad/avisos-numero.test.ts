// Lo que la columna enseña sin pulsar de la nota de un número. Depende de las palabras que escribe «Generar»: se leen de
// su propio código, para que cambiarlas allí sin cambiar aquí no pase en silencio.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { avisoDeNumero, nombreQueAvisa } from '../../src/dominio/avisos-numero.ts'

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

test('cada número que escribe «Generar» avisa, o no, como está aquí', () => {
  assert.deepEqual(numerosDelGenerador().map((n) => [n.nombre, avisoDeNumero(n.nota), nombreQueAvisa(n.nombre)]), [
    ['OJO: lo más cargado está {aviso[1]}', 'cambia con la malla', true],
    ['Tensión máxima', 'NO converge', false],
    ['Pico junto a tornillos y cargas', 'no es de fiar', false],
    ['Pico en esquinas vivas', 'cambia con la malla', false],
    ['Se mueve como mucho', 'NO converge', false],
    ['Par aplicado (sin flecha)', null, false],
    ['Sección peor de «Aguanta», maciza', null, false],
    ['Esa sección, impresa', 'no es el de la pieza', false],
  ], 'simulacion.py ha cambiado sus números o sus avisos: mira qué tiene que verse sin pulsar (src/dominio/avisos-numero.ts)')
})

test('las palabras son las de la nota; varias, seguidas; sin aviso, nada', () => {
  assert.equal(avisoDeNumero('a más de 1,5 mm de tornillos y cargas; NO converge'), 'NO converge')
  assert.equal(avisoDeNumero('No es de fiar: cambia con la malla, y no es poco: cambia con la malla'), 'No es de fiar · cambia con la malla')
  for (const nota of [null, undefined, '', 'maciza; la impresa, más', 'ya no cambia con la malla']) assert.equal(avisoDeNumero(nota), null)
  assert.equal(nombreQueAvisa('Tensión máxima'), false)
})
