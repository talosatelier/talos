// La cola de notas sin pantalla: qué guarda cada una, qué recibe el agente, y que nada (un disco lleno, lo guardado roto, un
// envío a medias, otro proyecto) se lleve una nota.
import assert from 'node:assert/strict'
import { afterEach, beforeEach, test } from 'node:test'
import { enCorto, entero, leerNotas, MAX_NOTA, MAX_NOTAS, NADA, textoDeNotas, type Mirando } from '../../src/dominio/notas.ts'
import { Notas, notasDelProyecto, type ApuntesDeNotas } from '../../src/notas.ts'

const TAPA: Mirando = { conjunto: 'caja', elegido: { tipo: 'pieza', id: 'tapa' }, simulacion: null }
const FUERZA: Mirando = { conjunto: 'caja', elegido: null, simulacion: { id: 'tapa_tensiones', titulo: 'Fuerza en la tapa' } }

function disco(guardado: string | null = null) {
  const d = { guardado, apartado: null as string | null, falla: false }
  const apuntes: ApuntesDeNotas = {
    leer: () => d.guardado,
    guardar: (s) => { if (d.falla) throw new Error('lleno'); d.guardado = s },
    apartar: (s) => { d.apartado = s },
  }
  return { d, apuntes }
}
const con = (apuntes: ApuntesDeNotas, ...l: [string, Mirando][]) => {
  const n = new Notas(apuntes)
  for (const [texto, m] of l) {
    n.nueva(m)
    n.escribir(n.estado.editando!, texto, m)
  }
  n.editar(null)
  return n
}
const textos = (n: Notas) => n.estado.notas.map((x) => x.texto)

test('cada nota lleva lo que se miraba al empezarla, y al agente le llega con su nombre de verdad', () => {
  const n = con(disco().apuntes, ['Más gruesa aquí', TAPA], ['¿Y si la apoyo al revés?', FUERZA], ['Suelta', NADA])
  assert.equal(textoDeNotas(n.paraMandar()), `3 notas que he ido apuntando mirando el 3D. Si estás a medias con algo, acábalo antes.

1. Mirando la pieza «tapa», el conjunto «caja»:
Más gruesa aquí

2. Mirando el conjunto «caja», la simulación «Fuerza en la tapa» (tapa_tensiones):
¿Y si la apoyo al revés?

3. Sin nada abierto:
Suelta`)
  assert.match(textoDeNotas(n.paraMandar().slice(0, 1)), /^Una nota que he apuntado mirando el 3D\./)
  assert.deepEqual([TAPA, FUERZA, NADA, { ...TAPA, elegido: null }].map(enCorto), ['tapa', 'Fuerza en la tapa', '', 'caja'])
  assert.equal(entero({ conjunto: null, elegido: { tipo: 'tornillo', id: 't1' }, simulacion: { id: 'x', titulo: 'x' } }), 'Mirando el tornillo «t1», la simulación «x»')
})

test('lo que se mira se fija con la primera letra: elegir otra pieza a media nota no la cambia', () => {
  const n = new Notas(disco().apuntes)
  n.nueva(TAPA)
  const id = n.estado.editando!
  n.escribir(id, 'a', FUERZA)
  n.escribir(id, 'ab', NADA)
  assert.deepEqual(n.estado.notas[0], { id, texto: 'ab', mirando: FUERZA })
})

test('se guarda a cada letra, y la vacía no cuenta: ni se guarda, ni se envía, ni se apila', () => {
  const { d, apuntes } = disco()
  const n = new Notas(apuntes)
  n.nueva(TAPA)
  assert.equal(d.guardado, '[]')
  n.escribir(n.estado.editando!, 'h', TAPA)
  assert.deepEqual(textos(new Notas(apuntes)), ['h'], 'sin acabarla, cerrando de golpe')
  n.nueva(TAPA)
  n.nueva(TAPA)
  assert.deepEqual(textos(n), ['h', ''])
  assert.deepEqual(n.paraMandar().map((x) => x.texto), ['h'])
  n.editar(null)
  assert.deepEqual(textos(n), ['h'])
})

test('ordenar, borrar y deshacer', () => {
  const { apuntes } = disco()
  const n = con(apuntes, ['a', TAPA], ['b', TAPA], ['c', TAPA])
  const [a, b, c] = n.estado.notas
  n.mover(c!.id, -1)
  assert.deepEqual(textos(n), ['a', 'c', 'b'])
  n.mover(a!.id, -1)
  n.mover(b!.id, 1)
  assert.deepEqual(textos(new Notas(apuntes)), ['a', 'c', 'b'])
  n.borrar(c!.id)
  assert.deepEqual(textos(new Notas(apuntes)), ['a', 'b'])
  n.recuperar()
  n.recuperar()
  assert.deepEqual(textos(new Notas(apuntes)), ['a', 'c', 'b'])
})

test('al salir se quitan las mandadas; la que se cambió o se añadió mientras salían se queda', () => {
  const n = con(disco().apuntes, ['a', TAPA], ['b', TAPA])
  const van = n.paraMandar()
  n.escribir(van[1]!.id, 'b y algo más', TAPA)
  n.nueva(TAPA)
  n.escribir(n.estado.editando!, 'c', TAPA)
  n.mandadas(van)
  assert.deepEqual(textos(n), ['b y algo más', 'c'])
  assert.notEqual(n.estado.editando, null, 'se seguía escribiendo')
})

test('sin sitio en el disco se dice y las notas siguen en pantalla; al volver a haberlo, se guardan', () => {
  const { d, apuntes } = disco()
  const n = con(apuntes, ['a', TAPA])
  d.falla = true
  n.nueva(TAPA)
  n.escribir(n.estado.editando!, 'b', TAPA)
  assert.deepEqual(textos(n), ['a', 'b'])
  assert.match(n.estado.aviso!, /^No se han podido guardar/)
  d.falla = false
  n.editar(null)
  assert.equal(n.estado.aviso, null)
  assert.deepEqual(textos(new Notas(apuntes)), ['a', 'b'])
})

test('lo guardado que no se entiende se aparta sin borrarlo, y se dice', () => {
  for (const s of ['{', '7', '{"a":1}', '[1]', '[{"id":"x"}]']) {
    const { d, apuntes } = disco(s)
    const n = new Notas(apuntes)
    assert.deepEqual([n.estado.notas.length, d.apartado], [0, s])
    assert.match(n.estado.aviso!, /se han apartado sin borrarlas/)
  }
  assert.deepEqual(leerNotas('[{"id":"a","texto":"hola","mirando":{"conjunto":7,"elegido":{"tipo":"otra","id":"x"}}},{"id":"a","texto":"repetida"},{"id":"b","texto":"  "}]'), [{ id: 'a', texto: 'hola', mirando: NADA }])
})

test('tope: 50 notas y 2000 letras por nota; la que no cabe se dice y no se come otra', () => {
  const n = con(disco().apuntes, ...Array.from({ length: MAX_NOTAS }, (_, i): [string, Mirando] => [`n${i}`, TAPA]))
  assert.equal(n.nueva(TAPA), false)
  assert.match(n.estado.aviso!, /^Ya hay 50 notas/)
  assert.equal(n.estado.notas.length, MAX_NOTAS)
  n.escribir(n.estado.notas[0]!.id, 'x'.repeat(3000), TAPA)
  assert.equal(n.estado.notas[0]!.texto.length, MAX_NOTA)
  n.escribir(n.estado.notas[0]!.id, 'pegado\u0000 de\r\notro\u001b sitio\t.', TAPA)
  assert.equal(n.estado.notas[0]!.texto, 'pegado de\notro sitio\t.')
})

// ---------------------------------------------------------------- por proyecto

const guardado = new Map<string, string>()
beforeEach(() => {
  guardado.clear()
  ;(globalThis as unknown as { localStorage: unknown }).localStorage = {
    getItem: (k: string) => guardado.get(k) ?? null, setItem: (k: string, v: string) => { guardado.set(k, v) }, removeItem: (k: string) => { guardado.delete(k) },
  }
})
afterEach(() => { delete (globalThis as { localStorage?: unknown }).localStorage })

test('cada proyecto tiene las suyas; lo apuntado sin proyecto pasa al primero que se abre, una sola vez', () => {
  const apuntar = (n: Notas, t: string) => { n.nueva(NADA); n.escribir(n.estado.editando!, t, NADA) }
  apuntar(notasDelProyecto(null), 'idea')
  apuntar(notasDelProyecto('/a'), 'de a')
  assert.deepEqual(textos(notasDelProyecto('/a')), ['idea', 'de a'])
  assert.deepEqual(textos(notasDelProyecto('/b')), [])
  assert.deepEqual(textos(notasDelProyecto(null)), [])
  apuntar(notasDelProyecto('/b'), 'de b')
  assert.deepEqual([textos(notasDelProyecto('/a')), textos(notasDelProyecto('/b'))], [['idea', 'de a'], ['de b']])
  for (const p of ['/a', '/b']) {
    const n = notasDelProyecto(p)
    n.mandadas(n.paraMandar())
  }
  assert.deepEqual([...guardado.keys()], [], 'sin notas no queda nada guardado')
})
