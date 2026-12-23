// La pregunta al cerrar la ventana con agentes a medias (electron/cierre.ts). Con la app de verdad, pruebas/electron/cierre.spec.ts.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { preguntaDeCierre, vigilarCierre } from '../../electron/cierre.ts'

test('sin agentes a medias no se pregunta; con ellos se dice cuáles, qué pasa al cerrar y cómo se sigue; lo que sale solo no cierra', () => {
  assert.equal(preguntaDeCierre([]), null)
  const uno = preguntaDeCierre(['Diseñador'])!
  assert.match(uno.message, /«Diseñador»/)
  assert.match(uno.detail, /se para/)
  assert.match(uno.detail, /se queda en el proyecto, salvo lo de una orden de terminal a medias/)
  assert.match(uno.detail, /«Retomar»/)
  const dos = preguntaDeCierre(['Diseñador', 'Diseñador 2'])!
  assert.match(dos.message, /«Diseñador» y «Diseñador 2»/)
  assert.deepEqual(dos.buttons, ['Seguir aquí', 'Parar y cerrar'])
  assert.deepEqual([dos.defaultId, dos.cancelId], [0, 0])
})

/** Una ventana de pega: cerrar() hace lo que el botón de cerrar; dice si se cerró. */
function ventana() {
  let f: (e: { preventDefault(): void }) => void = () => undefined
  return {
    on: (_que: 'close', g: typeof f) => { f = g },
    cerrar: () => {
      let cortada = false
      f({ preventDefault: () => { cortada = true } })
      return !cortada
    },
  }
}
const vuelta = () => new Promise((r) => setTimeout(r, 5))

test('cerrar: se corta mientras se pregunta (una vez, aunque se pulse más); «seguir» no cierra; «cerrar» sale; si no se puede preguntar, también', async () => {
  const v = ventana()
  let ocupados = ['Diseñador']
  const preguntas: ((r: number | Error) => void)[] = []
  let salidas = 0
  vigilarCierre(v, {
    ocupados: () => ocupados,
    preguntar: () => new Promise((si, no) => { preguntas.push((r) => (typeof r === 'number' ? si(r) : no(r))) }),
    salir: () => { salidas++ },
  })
  assert.equal(v.cerrar(), false)
  assert.equal(v.cerrar(), false)
  assert.equal(preguntas.length, 1)
  preguntas[0]!(0)
  await vuelta()
  assert.equal(salidas, 0)
  assert.equal(v.cerrar(), false)
  preguntas[1]!(1)
  await vuelta()
  assert.equal(salidas, 1)
  assert.equal(v.cerrar(), true, 'ya dicho que sí: no se vuelve a preguntar')

  const w = ventana()
  ocupados = []
  vigilarCierre(w, { ocupados: () => ocupados, preguntar: () => Promise.reject(new Error('sin pantalla')), salir: () => { salidas++ } })
  assert.equal(w.cerrar(), true)
  ocupados = ['Diseñador']
  assert.equal(w.cerrar(), false)
  await vuelta()
  assert.equal(salidas, 2)
})
