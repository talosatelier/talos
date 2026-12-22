// La comprobación de una carpeta en otro proceso y con plazo (electron/comprobacion.ts y comprobar.ts), con Node.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, realpathSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { comprobarPedido, crearComprobador, type Pedido, type Proceso } from '../../electron/comprobacion.ts'

const COMPROBAR = join(import.meta.dirname, '..', '..', 'electron', 'comprobar.ts')
const lanzados: number[] = []
/** Como lo lanza la app, pero con Node (u otra orden, para lo que no contesta). */
const lanzar = (orden = process.execPath, args = [COMPROBAR]) => (pedido: string): Proceso => {
  const h = spawn(orden, [...args, pedido], { stdio: ['ignore', 'pipe', 'ignore'] })
  lanzados.push(h.pid!)
  return { salida: h.stdout, alSalir: (f) => h.once('exit', f), matar: () => h.kill('SIGKILL') }
}
const vivo = (pid: number) => {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

function carpetas() {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-comprobacion-')))
  const proyecto = join(base, 'proyecto ñ "1"')
  const estado = join(base, 'estado')
  mkdirSync(proyecto)
  mkdirSync(join(estado, 'trabajos'), { recursive: true })
  mkdirSync(join(base, 'vacia'))
  writeFileSync(join(proyecto, 'pata.json'), JSON.stringify({ formato: 'talos-conjunto/1', piezas: [] }))
  return { base, proyecto, estado }
}

test('el proceso aparte contesta lo mismo que comprobar aquí: vale, por convención, estado dado, estado solo, y lo que no vale', async () => {
  const { base, proyecto, estado } = carpetas()
  try {
    const comprobar = crearComprobador(lanzar(), 20_000)
    const casos: [Pedido, unknown][] = [
      [{ que: 'proyecto', proyecto, estado: null, convencion: true }, { ok: true, proyecto, estado }],
      [{ que: 'proyecto', proyecto, estado: null, convencion: false }, { ok: true, proyecto, estado: null }],
      [{ que: 'proyecto', proyecto, estado, convencion: false }, { ok: true, proyecto, estado }],
      [{ que: 'estado', proyecto, estado }, { ok: true, proyecto, estado }],
      [{ que: 'proyecto', proyecto: join(base, 'vacia'), estado: null, convencion: true }, /ningún conjunto/],
      [{ que: 'proyecto', proyecto, estado: join(base, 'vacia'), convencion: false }, /trabajos/],
      [{ que: 'estado', proyecto, estado: join(base, 'no está') }, /La carpeta de estado no existe/],
    ]
    for (const [pedido, espera] of casos) {
      const r = await comprobar(pedido)
      if (espera instanceof RegExp) assert.match(r.ok ? '' : r.texto, espera)
      else assert.deepEqual(r, espera)
      assert.deepEqual(comprobarPedido(pedido), r)
    }
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})

test('encargo nuevo: vale una carpeta vacía o con cosas, con su estado (el de al lado, o el de serie, que se crea); nunca la personal ni una que la tenga dentro', () => {
  const { base, proyecto, estado } = carpetas()
  const otra = realpathSync(mkdtempSync(join(tmpdir(), 'talos-nuevo-')))
  try {
    const home = join(otra, 'casa')
    const serie = join(home, '.local', 'state', 'talos')
    const mia = join(home, 'disenos', 'caja')
    mkdirSync(mia, { recursive: true })
    const nuevo = (p: string, s = serie) => comprobarPedido({ que: 'nuevo', proyecto: p, serie: s, home })
    assert.deepEqual(nuevo(mia), { ok: true, proyecto: mia, estado: serie })
    assert.ok(statSync(join(serie, 'trabajos')).isDirectory())
    assert.deepEqual(nuevo(join(base, 'vacia')), { ok: true, proyecto: join(base, 'vacia'), estado }, 'el «estado» de al lado manda')
    assert.deepEqual(nuevo(proyecto), { ok: true, proyecto, estado })
    for (const [p, dice] of [[home, /carpeta personal/], [otra, /carpeta personal/], ['/', /carpeta personal/], [join(home, '.local'), /estado/], [join(otra, 'no está'), /no existe/]] as const) {
      const r = nuevo(p)
      assert.match(r.ok ? 'vale' : r.texto, dice, p)
    }
    // Si el de serie no se puede crear, se dice: sin él el agente no puede trabajar.
    writeFileSync(join(otra, 'fichero'), '')
    const r = nuevo(mia, join(otra, 'fichero', 'talos'))
    assert.match(r.ok ? 'vale' : r.texto, /estado/)
    // Uno empezado con «Encargo nuevo» se vuelve a abrir desde los recientes aunque el agente no haya escrito aún nada.
    const reciente = (p: string) => comprobarPedido({ que: 'proyecto', proyecto: p, estado: serie, convencion: false, reciente: true })
    assert.deepEqual(reciente(mia), { ok: true, proyecto: mia, estado: serie })
    writeFileSync(join(mia, 'nota.txt'), 'x')
    assert.equal(reciente(mia).ok, false)
  } finally {
    rmSync(base, { recursive: true, force: true })
    rmSync(otra, { recursive: true, force: true })
  }
})

test('si no contesta a tiempo se dice qué carpeta se estaba mirando, se mata al que miraba y el que pregunta no se para', async () => {
  // Dice que está con la de estado y se queda colgado.
  const guion = 'echo "{\\"mirando\\":{\\"que\\":\\"de estado\\",\\"ruta\\":\\"/red/estado\\"}}"; exec sleep 60'
  const comprobar = crearComprobador(lanzar('sh', ['-c', guion]), 400)
  const t0 = Date.now()
  const tic = new Promise<number>((r) => setTimeout(() => r(Date.now() - t0), 50))
  const p = comprobar({ que: 'proyecto', proyecto: '/red/p', estado: '/red/estado', convencion: false })
  assert.ok((await tic) < 300, 'algo paró el proceso')
  assert.deepEqual(await p, { ok: false, texto: 'El disco de la carpeta de estado no contesta (no se sabe si sigue ahí): /red/estado' })
  const tarde = Date.now() - t0
  assert.ok(tarde >= 390 && tarde < 3000, `${tarde} ms`)
  const pid = lanzados.at(-1)!
  for (let i = 0; i < 100 && vivo(pid); i++) await new Promise((r) => setTimeout(r, 20))
  assert.equal(vivo(pid), false)
})

test('mientras uno que no se deja matar siga ahí, el mismo pedido contesta enseguida sin lanzar otro; cuando sale, se vuelve a mirar', async () => {
  let cuantos = 0
  let salir: () => void = () => undefined
  const comprobar = crearComprobador(() => {
    cuantos++
    const h = spawn('true', { stdio: ['ignore', 'pipe', 'ignore'] })
    return { salida: h.stdout, alSalir: (f) => { salir = f }, matar: () => undefined }
  }, 150)
  const pedido: Pedido = { que: 'proyecto', proyecto: '/red/p', estado: null, convencion: true }
  const uno = await comprobar(pedido)
  assert.match(uno.ok ? '' : uno.texto, /El disco de la carpeta del proyecto no contesta .*: \/red\/p$/)
  const t0 = Date.now()
  assert.deepEqual(await comprobar(pedido), uno)
  assert.ok(Date.now() - t0 < 100)
  assert.equal(cuantos, 1)
  salir()
  await comprobar(pedido)
  assert.equal(cuantos, 2)
  salir()
})

test('si el proceso aparte no se puede lanzar, sale sin decir nada o escribe algo raro, se dice que no se ha podido comprobar (no que no contesta)', async () => {
  const pedido: Pedido = { que: 'estado', proyecto: '/p', estado: '/e' }
  const noSePudo = { ok: false, texto: 'No se ha podido comprobar la carpeta de estado: /e Vuelve a intentarlo.' }
  for (const l of [lanzar('false', []), lanzar('sh', ['-c', 'echo raro; echo "{}"; echo null']), () => { throw new Error('sin memoria') }]) {
    assert.deepEqual(await crearComprobador(l, 10_000)(pedido), noSePudo)
  }
})
