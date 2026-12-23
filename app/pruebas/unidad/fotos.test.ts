// Las fotos del mensaje sin pantalla: qué se admite, cómo se dice lo que no, y que ni un fallo al guardar ni un cierre a
// medias pierdan una foto o lo que se escribió de ella.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cuentaDeFotos, comentarioLimpio, medidasAlMandar, medidasDe, pesoEnMB, porQueNoVale, tipoPorBytes } from '../../src/dominio/fotos.ts'
import { FotosDelMensaje, type Almacen, type FotoPreparada } from '../../src/fotos.ts'
import { conExif, JPEG, png, WEBP } from '../fotos-de-prueba.ts'

const letra = (s: string) => new TextEncoder().encode(s)

test('medidas: se leen de la cabecera de PNG, JPEG (con y sin la del móvil) y WebP; con la cabecera cortada, null y no se cae', () => {
  assert.deepEqual(medidasDe(png(300, 200, [1, 2, 3])), { ancho: 300, alto: 200 })
  assert.deepEqual(medidasDe(JPEG), { ancho: 48, alto: 32 })
  assert.deepEqual(medidasDe(conExif(JPEG, 6)), { ancho: 48, alto: 32 })
  assert.deepEqual(medidasDe(WEBP), { ancho: 48, alto: 32 })
  for (const b of [png(30, 20, [1, 2, 3]), JPEG, conExif(JPEG, 6), WEBP]) {
    for (let n = 0; n < Math.min(b.length, 400); n++) {
      const m = medidasDe(b.subarray(0, n))
      assert.ok(m === null || (Number.isFinite(m.ancho) && Number.isFinite(m.alto)), `${n} bytes: ${JSON.stringify(m)}`)
      assert.doesNotThrow(() => porQueNoVale(b.subarray(0, n)))
    }
    // Y con cualquier byte cambiado.
    for (let i = 0; i < Math.min(b.length, 60); i++) for (const x of [0x00, 0x7f, 0x80, 0xff]) {
      const c = b.slice()
      c[i] = x
      assert.doesNotThrow(() => porQueNoVale(c), `byte ${i} = ${x}`)
    }
  }
})

test('lo que no vale se dice por lo que es, no por cómo se llama', () => {
  const ftyp = (m: string) => Uint8Array.from([0, 0, 0, 24, ...letra(`ftyp${m}`), 0, 0, 0, 0])
  for (const [b, dice] of [
    [ftyp('heic'), /HEIC/], [ftyp('mif1'), /HEIC/], [ftyp('avif'), /AVIF/], [ftyp('isom'), /vídeo/], [letra('GIF89a'), /GIF/], [letra('BM123456'), /BMP/], [letra('%PDF-1.7'), /PDF/],
    [letra('<?xml version="1.0"?><svg xmlns="x"/>'), /SVG/], [letra('hola'), /^no es una foto/], [new Uint8Array(), /^está vacío/], [png(4, 4, [1, 2, 3], { dice: [20_000, 20_000] }), /^mide 20000 × 20000 píxeles/],
  ] as const) assert.match(porQueNoVale(b) ?? 'vale', dice)
  for (const b of [JPEG, WEBP, png(4, 4, [1, 2, 3])]) assert.equal(porQueNoVale(b), null)
  assert.equal(tipoPorBytes(letra('RIFF1234WAVE')), null)
})

test('tamaño: el lado largo se queda en 2000 sin deformarla, y las pequeñas no se tocan', () => {
  assert.deepEqual(medidasAlMandar({ ancho: 4032, alto: 3024 }), { ancho: 2000, alto: 1500, reducida: true })
  assert.deepEqual(medidasAlMandar({ ancho: 2000, alto: 10 }), { ancho: 2000, alto: 10, reducida: false })
  assert.deepEqual(medidasAlMandar({ ancho: 60_000, alto: 2 }), { ancho: 2000, alto: 1, reducida: true })
})

test('palabras: la cuenta, el peso y el comentario sin lo que el lanzador no admite', () => {
  assert.deepEqual([[''], ['a'], ['a', ' '], ['', ''], ['a', 'b']].map(cuentaDeFotos), ['1 foto · sin texto', '1 foto · con texto', '2 fotos · 1 con texto', '2 fotos · sin texto', '2 fotos · todas con texto'])
  assert.deepEqual([700, 7_400_000, 12_000].map(pesoEnMB), ['1 kB', '7,4 MB', '12 kB'])
  assert.equal(comentarioLimpio('a\r\nb\u0000\u001b[31mñ\t🦖'), 'a\nb[31mñ\t🦖')
  assert.equal(comentarioLimpio('x'.repeat(3000)).length, 2000)
})

// ---------------------------------------------------------------- la lista, con un almacén de pega

const foto = (n: number): FotoPreparada => ({ tipo: 'image/jpeg', datos: Uint8Array.from([0xff, 0xd8, 0xff, n]), medidas: { ancho: 4, alto: 3 }, original: { ancho: 4, alto: 3, bytes: 4 } })
function disco() {
  const bytes = new Map<string, Uint8Array>()
  const d = { apuntes: null as string | null, falla: false }
  const almacen: Almacen = {
    poner: async (id, b) => { if (d.falla) throw new Error('lleno'); bytes.set(id, b) },
    leer: async (id) => bytes.get(id) ?? null,
    dejarSolo: async (ids) => { for (const k of [...bytes.keys()]) if (!ids.includes(k)) bytes.delete(k) },
  }
  return { d, bytes, opciones: { almacen, apuntes: { leer: () => d.apuntes, guardar: (s: string) => { d.apuntes = s } }, preparar: async (b: Blob) => (b.size === 0 ? { error: 'está vacío.' } : foto(b.size)) } }
}
const ficheros = (...n: number[]) => n.map((x) => ({ nombre: `${x}.jpg`, fichero: new Blob([new Uint8Array(x)]) }))
const asentar = () => new Promise((r) => setTimeout(r, 5))

test('añadir: la que no vale y la novena se dicen, y las demás entran en su orden', async () => {
  const f = new FotosDelMensaje(disco().opciones)
  void f.anadir(ficheros(1, 0, 2))
  assert.equal(f.estado.preparando, 3)
  await f.anadir(ficheros(3, 4, 5, 6, 7, 8, 9, 10))
  assert.deepEqual(f.estado.fotos.map((x) => x.nombre), [1, 2, 3, 4, 5, 6, 7, 8].map((x) => `${x}.jpg`))
  assert.deepEqual(f.estado.avisos.map((a) => a.nombre), ['0.jpg', '9.jpg', '10.jpg'])
  assert.equal(f.estado.preparando, 0)
})

test('cerrar a medias: al volver están las fotos, en orden y con lo escrito; la que se ha perdido se dice, con su texto', async () => {
  const { d, bytes, opciones } = disco()
  const f = new FotosDelMensaje(opciones)
  await f.anadir(ficheros(1, 2, 3))
  const [a, b, c] = f.estado.fotos
  f.comentar(a!.id, 'la curva')
  f.comentar(b!.id, 'el hueco')
  bytes.delete(b!.id)
  bytes.set('de otro mensaje', new Uint8Array(1))
  const g = new FotosDelMensaje(opciones)
  assert.equal(g.estado.preparando, 3, 'hasta recuperarlas no se puede enviar')
  assert.equal(g.hay, true)
  // Cerrar otra vez antes de que acabe no pierde nada.
  assert.equal((JSON.parse(d.apuntes!) as unknown[]).length, 3)
  await asentar()
  assert.deepEqual(g.estado.fotos.map((x) => [x.id, x.comentario]), [[a!.id, 'la curva'], [c!.id, '']])
  assert.match(g.estado.avisos[0]!.texto, /^no se ha podido recuperar: vuelve a añadirla\. Su texto era: «el hueco»$/)
  assert.deepEqual([...bytes.keys()].sort(), [a!.id, c!.id].sort(), 'lo que no es de este mensaje se limpia')
})

test('sin sitio para guardarla, la foto va igual con el mensaje y se dice que no está a salvo', async () => {
  const { d, opciones } = disco()
  d.falla = true
  const f = new FotosDelMensaje(opciones)
  await f.anadir(ficheros(1))
  assert.equal(f.estado.fotos.length, 1)
  assert.match(f.estado.avisos[0]!.texto, /no se ha podido guardar/)
  assert.equal(f.paraMandar().fotos.length, 1)
})

test('quitar las mandadas no se lleva las que han entrado entretanto', async () => {
  const { bytes, opciones } = disco()
  const f = new FotosDelMensaje(opciones)
  await f.anadir(ficheros(1, 2))
  const { ids } = f.paraMandar()
  await f.anadir(ficheros(3))
  f.quitar(ids)
  await asentar()
  assert.deepEqual(f.estado.fotos.map((x) => x.nombre), ['3.jpg'])
  assert.equal(bytes.size, 1)
})

test('apuntes de otra versión o rotos: se empieza sin fotos, sin caerse', async () => {
  for (const s of ['{', '7', 'null', '[1,null,{"id":3}]', '[{"id":"a","nombre":"x","comentario":"y"}]']) {
    const { d, opciones } = disco()
    d.apuntes = s
    const f = new FotosDelMensaje(opciones)
    await asentar()
    assert.deepEqual([f.estado.fotos.length, f.estado.preparando, f.hay], [0, 0, false], s)
  }
})
