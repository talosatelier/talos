// Las fotos en el disco del proyecto (D-190): cada envío en su carpeta, con sus comentarios; sin pisar, sin enlaces y sin
// dejar nada a medias.
import assert from 'node:assert/strict'
import { chmodSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { cuandoEs, guardarFotos, huellaDe, leerFoto, quitarFotos, type FotoPedida } from '../../electron/lanzador/fotos.ts'

const base64 = (s: string) => Buffer.from(s).toString('base64')
const TRES: FotoPedida[] = [
  { tipo: 'image/jpeg', datos: base64('uno'), comentario: 'La curva de arriba me gusta' },
  { tipo: 'image/png', datos: base64('dos'), comentario: '' },
  { tipo: 'image/webp', datos: base64('tres'), comentario: 'Más «fino»\nque este' },
]
const CUANDO = '2026-12-20-1433'
const MAXIMO = 5 * 1024 * 1024

function carpeta(t: TestContext): string {
  const d = mkdtempSync(join(tmpdir(), 'photos-'))
  t.after(() => rmSync(d, { recursive: true, force: true }))
  return d
}
const bien = (r: ReturnType<typeof guardarFotos>) => {
  assert.ok(!('error' in r), JSON.stringify(r))
  return r as Exclude<typeof r, { error: string }>
}

test('guardar: cada foto en su fichero, en orden, y lo que se dijo de cada una al lado', (t) => {
  const p = carpeta(t)
  const r = bien(guardarFotos(p, TRES, false, CUANDO))
  assert.deepEqual(r.fotos.map((f) => [f.ruta, f.comentario]), [
    [`photos/${CUANDO}/foto-1.jpg`, 'La curva de arriba me gusta'], [`photos/${CUANDO}/foto-2.png`, ''], [`photos/${CUANDO}/foto-3.webp`, 'Más «fino»\nque este'],
  ])
  assert.equal(readFileSync(join(p, r.fotos[2]!.ruta), 'utf8'), 'tres')
  assert.equal(readFileSync(join(p, 'photos', CUANDO, 'comments.txt'), 'utf8'), 'foto-1.jpg\nLa curva de arriba me gusta\n\nfoto-2.png\n(no comment)\n\nfoto-3.webp\nMás «fino»\nque este\n')
  assert.deepEqual(readdirSync(join(p, 'photos')), [CUANDO], 'queda algo a medias')
})

test('guardar: las del encargo van a `brief/`, y dos envíos en el mismo minuto no se pisan', (t) => {
  const p = carpeta(t)
  mkdirSync(join(p, 'brief'))
  writeFileSync(join(p, 'brief', 'croquis.txt'), 'de la persona')
  const rutas = [0, 1, 2].map(() => bien(guardarFotos(p, TRES.slice(0, 1), true, CUANDO)).fotos[0]!.ruta)
  assert.deepEqual(rutas, [`brief/photos-${CUANDO}/foto-1.jpg`, `brief/photos-${CUANDO}-2/foto-1.jpg`, `brief/photos-${CUANDO}-3/foto-1.jpg`])
  assert.equal(readFileSync(join(p, 'brief', 'croquis.txt'), 'utf8'), 'de la persona')
})

test('guardar: `fotos` que es un enlace (o un fichero) no se sigue ni se pisa; nada sale del proyecto', (t) => {
  const p = carpeta(t)
  const fuera = carpeta(t)
  symlinkSync(fuera, join(p, 'photos'))
  const r = guardarFotos(p, TRES, false, CUANDO)
  assert.match('error' in r ? r.error : '', /«photos» no es una carpeta \(o es un enlace\)/)
  assert.deepEqual(readdirSync(fuera), [])
  rmSync(join(p, 'photos'))
  writeFileSync(join(p, 'photos'), 'apuntes')
  assert.ok('error' in guardarFotos(p, TRES, false, CUANDO))
  assert.equal(readFileSync(join(p, 'photos'), 'utf8'), 'apuntes')
})

test('guardar: sin permiso de escribir se dice, y no queda ni la carpeta', (t) => {
  const p = carpeta(t)
  chmodSync(p, 0o500)
  const r = guardarFotos(p, TRES, false, CUANDO)
  chmodSync(p, 0o700)
  assert.match('error' in r ? r.error : '', /mira los permisos/)
  assert.deepEqual(readdirSync(p), [])
})

test('read: the photos of a conversation saved by the beta (v0.1.0-beta) are still seen, by the path it wrote', (t) => {
  const p = carpeta(t)
  for (const ruta of [`encargo/fotos-${CUANDO}/foto-1.png`, `encargo/fotos-${CUANDO}-2/foto-1.jpg`, `fotos/${CUANDO}/foto-3.webp`]) {
    mkdirSync(join(p, ruta, '..'), { recursive: true })
    writeFileSync(join(p, ruta), 'beta')
    const foto = { ruta, tipo: 'image/png' as const, comentario: '', huella: huellaDe(Buffer.from('beta')) }
    assert.deepEqual(leerFoto(p, foto, MAXIMO), { tipo: 'image/png', datos: base64('beta') }, ruta)
  }
  // Nothing new is written with those names.
  assert.deepEqual([true, false].map((e) => bien(guardarFotos(p, TRES, e, CUANDO)).creadas[0]), ['brief', 'photos'])
})

test('quitar: solo lo que puso ese envío; lo que ha entrado después, y lo de antes, se quedan', (t) => {
  const p = carpeta(t)
  const uno = bien(guardarFotos(p, TRES, false, CUANDO))
  const dos = bien(guardarFotos(p, TRES, false, CUANDO))
  quitarFotos(p, dos.creadas, dos.fotos.map((f) => f.ruta))
  assert.deepEqual(readdirSync(join(p, 'photos')), [CUANDO])
  writeFileSync(join(p, 'photos', CUANDO, 'mio.txt'), 'de la persona')
  quitarFotos(p, uno.creadas, uno.fotos.map((f) => f.ruta))
  assert.deepEqual(readdirSync(join(p, 'photos', CUANDO)), ['mio.txt'])
  const otro = carpeta(t)
  const solo = bien(guardarFotos(otro, TRES, false, CUANDO))
  quitarFotos(otro, solo.creadas, solo.fotos.map((f) => f.ruta))
  assert.equal(existsSync(join(otro, 'photos')), false, 'queda la carpeta vacía')
})

test('leer: la que se guardó; si la han quitado, cambiado, o puesto un enlace en su sitio, se dice', (t) => {
  const p = carpeta(t)
  const [f] = bien(guardarFotos(p, TRES, false, CUANDO)).fotos
  assert.deepEqual(leerFoto(p, f!, MAXIMO), { tipo: 'image/jpeg', datos: base64('uno') })
  const ruta = join(p, f!.ruta)
  writeFileSync(ruta, 'otra')
  assert.deepEqual(leerFoto(p, f!, MAXIMO), { falta: 'cambiada' })
  rmSync(ruta)
  assert.deepEqual(leerFoto(p, f!, MAXIMO), { falta: 'no_esta' })
  const fuera = join(carpeta(t), 'uno.jpg')
  writeFileSync(fuera, 'uno')
  symlinkSync(fuera, ruta)
  assert.ok(lstatSync(ruta).isSymbolicLink())
  assert.deepEqual(leerFoto(p, f!, MAXIMO), { falta: 'no_esta' })
})

test('leer: una ruta que no es de las que escribe la aplicación no se abre, aunque la huella sea la suya', (t) => {
  const p = carpeta(t)
  writeFileSync(join(p, 'secreto.png'), 'uno')
  mkdirSync(join(p, 'photos', CUANDO), { recursive: true })
  for (const ruta of ['secreto.png', '../secreto.png', `photos/${CUANDO}/../../secreto.png`, `photos/${CUANDO}/foto-9.png`, '/etc/hostname']) {
    assert.deepEqual(leerFoto(p, { ruta, tipo: 'image/png', comentario: '', huella: huellaDe(Buffer.from('uno')) }, MAXIMO), { falta: 'no_esta' }, ruta)
  }
})

test('la carpeta lleva la hora de aquí, no la de Greenwich', () => {
  assert.equal(cuandoEs(new Date(2026, 0, 5, 0, 7)), '2026-01-05-0007')
})
