import assert from 'node:assert/strict'
import { test } from 'node:test'
import { AlmacenAjustes, leerEspacio, type MediaOscura, type PuenteAjustes } from '../../src/ajustes/almacen.ts'
import { DE_FABRICA, type Ajustes } from '../../src/ajustes/forma.ts'

function raiz() {
  const a = new Map<string, string>()
  return { a, setAttribute: (k: string, v: string) => { a.set(k, v) } }
}
function media(matches: boolean) {
  const oyentes: (() => void)[] = []
  const m: MediaOscura & { cambiar: (v: boolean) => void } = {
    matches,
    addEventListener: (_t: 'change', f: () => void) => { oyentes.push(f) },
    cambiar: (v: boolean) => { m.matches = v; for (const f of oyentes) f() },
  }
  return m
}
const esperar = () => new Promise((r) => setTimeout(r, 0))

test('al crearse pone en <html> los ajustes guardados, antes de pintar nada', () => {
  const r = raiz()
  const puente: PuenteAjustes = { ajustes: { ajustes: { ...DE_FABRICA, tema: 'oscuro', acento: 'teja', letra: 'grande', estilo: 'piezas', ambiente: 'pizarra', intensidad: 30, marco: 'liso' }, aviso: null } }
  const al = new AlmacenAjustes(puente, r, media(false))
  assert.deepEqual(Object.fromEntries(r.a), {
    lang: 'es', 'data-tema': 'oscuro', 'data-tema-elegido': 'oscuro', 'data-acento': 'teja', 'data-letra': 'grande',
    'data-estilo': 'piezas', 'data-con-marco': 'si', 'data-ambiente': 'pizarra', 'data-intensidad': '30', 'data-degradado': 'liso',
  })
  assert.equal(al.estado.guardables, false)
})

test('cambiar un ajuste cambia la raíz al momento, avisa y manda a guardar solo lo cambiado (restablecer, todo)', async () => {
  const r = raiz()
  const guardados: unknown[] = []
  const puente: PuenteAjustes = { ajustes: { ajustes: DE_FABRICA, aviso: null }, guardarAjustes: async (a) => { guardados.push(a); return { ok: true, texto: null } } }
  const al = new AlmacenAjustes(puente, r, media(false))
  let avisos = 0
  al.suscribir(() => avisos++)
  al.poner({ tema: 'oscuro' })
  assert.equal(r.a.get('data-tema'), 'oscuro')
  assert.ok(avisos >= 1)
  await esperar()
  assert.deepEqual(guardados, [{ tema: 'oscuro' }])
  assert.equal(al.estado.guardables, true)
  al.poner({ acento: 'teja', letra: 'pequena' })
  await esperar()
  assert.deepEqual(guardados.at(-1), { acento: 'teja', letra: 'pequena' })
  assert.deepEqual(al.estado.ajustes, { ...DE_FABRICA, tema: 'oscuro', acento: 'teja', letra: 'pequena' })
  // El deslizador de intensidad: se ve al moverlo (sin guardar) y se guarda al soltarlo.
  const antes = guardados.length
  al.previsualizar({ intensidad: 40 })
  al.previsualizar({ intensidad: 20 })
  assert.equal(r.a.get('data-intensidad'), '20')
  await esperar()
  assert.equal(guardados.length, antes)
  al.poner({ intensidad: 20 })
  await esperar()
  assert.deepEqual(guardados.at(-1), { intensidad: 20 })
  al.restablecer()
  await esperar()
  assert.deepEqual(guardados.at(-1), DE_FABRICA)
  assert.equal(r.a.get('data-tema'), 'claro')
})

test('«como el sistema» sigue al sistema en vivo; los otros temas no', () => {
  const r = raiz()
  const m = media(true)
  const al = new AlmacenAjustes({ ajustes: { ajustes: { ...DE_FABRICA, tema: 'sistema' }, aviso: null } }, r, m)
  assert.equal(r.a.get('data-tema'), 'oscuro')
  m.cambiar(false)
  assert.equal(r.a.get('data-tema'), 'claro')
  assert.equal(al.estado.sistemaOscuro, false)
  al.poner({ tema: 'oscuro' })
  m.cambiar(true)
  m.cambiar(false)
  assert.equal(r.a.get('data-tema'), 'oscuro')
})

test('con la app, «como el sistema» lo decide el proceso principal: la página no mira prefers-color-scheme', () => {
  const r = raiz()
  const m = media(false)
  let avisar: ((o: boolean) => void) | null = null
  const al = new AlmacenAjustes({ ajustes: { ajustes: { ...DE_FABRICA, tema: 'sistema' }, aviso: null, sistemaOscuro: true }, alCambiarSistema: (f) => { avisar = f } }, r, m)
  // El principal dice oscuro aunque el navegador diga claro: manda el principal (con eso sirvió la página y pintó el fondo).
  assert.equal(r.a.get('data-tema'), 'oscuro')
  m.cambiar(false)
  assert.equal(r.a.get('data-tema'), 'oscuro')
  avisar!(false)
  assert.equal(r.a.get('data-tema'), 'claro')
  assert.equal(al.estado.sistemaOscuro, false)
  avisar!(true)
  assert.equal(r.a.get('data-tema'), 'oscuro')
  // Sin el aviso del principal (página fuera de la app o puente viejo), el navegador.
  const r2 = raiz()
  new AlmacenAjustes({ ajustes: { ajustes: { ...DE_FABRICA, tema: 'sistema' }, aviso: null } }, r2, media(true))
  assert.equal(r2.a.get('data-tema'), 'oscuro')
})

test('lo que no se entiende del puente, o un fallo al guardar, se dice; la ventana sigue con lo de fábrica', async () => {
  const r = raiz()
  const al = new AlmacenAjustes({ ajustes: { ajustes: { tema: 'negro' } as unknown as Ajustes, aviso: null } }, r, null)
  assert.deepEqual(al.estado.ajustes, DE_FABRICA)
  assert.match(al.estado.aviso ?? '', /no se entienden/)
  const al2 = new AlmacenAjustes({ ajustes: { ajustes: DE_FABRICA, aviso: 'El fichero de ajustes no se entiende: se usan los de fábrica.' } }, raiz(), null)
  assert.match(al2.estado.aviso ?? '', /no se entiende/)
  const al3 = new AlmacenAjustes({ ajustes: null, guardarAjustes: async () => ({ ok: false, texto: 'disco lleno' }) }, raiz(), null)
  al3.poner({ letra: 'grande' })
  await esperar()
  assert.match(al3.estado.errorGuardar ?? '', /disco lleno/)
  assert.equal(al3.estado.ajustes.letra, 'grande')
  const al4 = new AlmacenAjustes({ ajustes: null, guardarAjustes: () => Promise.reject(new Error('sin puente')) }, raiz(), null)
  al4.poner({ letra: 'grande' })
  await esperar()
  // En llano: el texto del error va a la consola, no a la página.
  assert.match(al4.estado.errorGuardar ?? '', /no se pudieron guardar/i)
  assert.doesNotMatch(al4.estado.errorGuardar ?? '', /sin puente/)
  // Al guardar bien, el aviso del fichero roto se va (ya se ha escrito uno bueno).
  const al5 = new AlmacenAjustes({ ajustes: { ajustes: DE_FABRICA, aviso: 'roto' }, guardarAjustes: async () => ({ ok: true, texto: null }) }, raiz(), null)
  al5.poner({ tema: 'oscuro' })
  await esperar()
  assert.equal(al5.estado.aviso, null)
})

test('espacio de trabajo: lo que manda el proceso principal se comprueba campo a campo', () => {
  const bueno = {
    proyecto: '/a/project', estado: '/a/status', origenEstado: 'convencion',
    recientes: [{ id: '0123456789abcdef', proyecto: '/a/project', estado: '/a/status', abierto: '2026-12-05T10:00:00Z', existe: true }, { id: 3 }],
    aviso: { n: 2, texto: 'No se pudo abrir' },
  }
  assert.deepEqual(leerEspacio(bueno), { ...bueno, recientes: [bueno.recientes[0]] })
  assert.equal(leerEspacio(null), null)
  assert.equal(leerEspacio('x'), null)
  assert.deepEqual(leerEspacio({ proyecto: 3 }), { proyecto: null, estado: null, origenEstado: null, recientes: [], aviso: null })
})

test('espacio de trabajo: si la carpeta de un reciente sigue en el disco llega tal cual (sí, no, no contesta); sin el dato (o raro), no se sabe', () => {
  const r = { id: '0123456789abcdef', proyecto: '/a/project', estado: null, abierto: '2026-12-05T10:00:00Z' }
  const leidos = leerEspacio({
    recientes: [{ ...r, existe: false }, { ...r, id: '1', existe: true }, { ...r, id: '2', existe: 'no_contesta' }, { ...r, id: '3' }, { ...r, id: '4', existe: 'no' }, { ...r, id: '5', existe: null }],
  })!.recientes
  assert.deepEqual(leidos.map((x) => x.existe), [false, true, 'no_contesta', null, null, null])
})

test('lo que se sabe después de si sigue en el disco llega por el puente y se guarda por id; lo de antes se queda hasta entonces', () => {
  const r = { id: '0123456789abcdef', proyecto: '/a/project', estado: null, abierto: '2026-12-05T10:00:00Z' }
  let mandar: (x: unknown) => void = () => undefined
  const almacen = new AlmacenAjustes({ espacio: { recientes: [{ ...r, existe: null }] }, alRecientes: (f) => { mandar = f } }, { setAttribute: () => undefined }, null)
  assert.deepEqual(almacen.leer().enDisco, { [r.id]: null })
  let avisos = 0
  almacen.suscribir(() => avisos++)
  mandar([{ ...r, existe: 'no_contesta' }])
  assert.deepEqual(almacen.leer().enDisco, { [r.id]: 'no_contesta' })
  assert.equal(avisos, 1)
  mandar('raro')
  assert.deepEqual(almacen.leer().enDisco, {})
})

test('a notice about a project from an earlier TALOS keeps the id its copy is asked with; anything else in its place is left out', () => {
  const notice = (convert: unknown) => leerEspacio({ aviso: { n: 1, texto: 'x', convert } })!.aviso
  assert.deepEqual(notice('0123456789abcdef'), { n: 1, texto: 'x', convert: '0123456789abcdef' })
  for (const bad of [3, null, undefined, {}]) assert.deepEqual(notice(bad), { n: 1, texto: 'x' })
})

test('converting: the store follows what the main process says, and keeps the answer whoever asked is no longer there to read', () => {
  let tell: ((x: unknown) => void) | null = null
  const al = new AlmacenAjustes({ onConverting: (f) => { tell = f } }, raiz(), null)
  assert.equal(al.estado.converting, false)
  tell!(true)
  assert.equal(al.estado.converting, true)
  tell!('yes')
  assert.equal(al.estado.converting, false)
  al.notify({ ok: false, texto: 'It could not be converted', convert: '0123456789abcdef' })
  const first = al.estado.avisoEspacio!
  assert.deepEqual([first.texto, first.convert], ['It could not be converted', '0123456789abcdef'])
  al.notify({ ok: false, texto: 'Again' })
  assert.notEqual(al.estado.avisoEspacio!.n, first.n, 'each one is a new notice')
  al.notify({ ok: false, texto: null })
  al.notify({ ok: true, texto: null })
  assert.equal(al.estado.avisoEspacio!.texto, 'Again', 'nothing to say, nothing changes')
})
