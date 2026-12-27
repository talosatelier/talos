import assert from 'node:assert/strict'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test, { after } from 'node:test'
import { buscarGenerador, Generador, type EstadoGenerador } from '../../electron/simulador.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const PEGA = resolve(import.meta.dirname, '..', 'generador-pega.mjs')
const base = mkdtempSync(join(tmpdir(), 'talos-simulador-'))
after(() => rmSync(base, { recursive: true, force: true }))
const vivo = (pid: number) => { try { process.kill(pid, 0); return true } catch { return false } }
const hasta = async (f: () => boolean, que: string) => {
  for (let i = 0; i < 400; i++) {
    if (f()) return
    await new Promise((r) => setTimeout(r, 25))
  }
  assert.fail(`no llegó: ${que}`)
}

let n = 0
function banco(como: string, o: { conjuntos?: Record<string, string[]>; /** Un guion de node que hace de pruebas previas. */ previas?: string } = {}) {
  const carpeta = join(base, String(n++))
  mkdirSync(carpeta)
  const { proyecto } = crearProyecto(carpeta, 'completo')
  const registro = join(carpeta, 'registro')
  writeFileSync(registro, '')
  const vistos: EstadoGenerador[] = []
  const x = { proyecto: proyecto as string | null }
  const conjuntos = o.conjuntos ?? { banco: ['base', 'tapa', 'soporte'] }
  const g = new Generador({
    donde: () => ({ programa: PEGA, carpeta: base }),
    env: { ...process.env, PEGA_GENERAR: como, PEGA_REGISTRO: registro },
    proyecto: () => x.proyecto,
    piezas: async (c) => (Object.hasOwn(conjuntos, c) ? conjuntos[c]! : null),
    avisar: (e) => vistos.push(structuredClone(e)),
    plazoParar: 400,
    ...(o.previas ? { previas: () => ({ programa: process.execPath, args: ['-e', o.previas!], env: process.env }) } : {}),
  })
  const apuntado = () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; nieto?: number; orden?: string; project?: string; part?: string })
  return { g, vistos, proyecto, x, apuntado }
}
const TAPA = { tipo: 'finite_elements', conjunto: 'banco', pieza: 'tapa' }

test('dónde está el generador: el Python y los trabajadores que dice programas.ts; si falta uno, cuál', () => {
  assert.deepEqual(buscarGenerador({ python: PEGA, trabajadores: base }), { programa: PEGA, carpeta: base })
  assert.match((buscarGenerador({ python: null, trabajadores: base }) as { motivo: string }).motivo, /Python/)
  assert.match((buscarGenerador({ python: PEGA, trabajadores: null }) as { motivo: string }).motivo, /programas de cálculo/)
})

test('from an AppImage there is no `talos` yet: it says the AppImage, as it is written in a terminal', () => {
  const before = process.env.APPIMAGE
  process.env.APPIMAGE = '/home/ana/My apps/TALOS.AppImage'
  try {
    for (const missing of [{ python: null, trabajadores: base }, { python: PEGA, trabajadores: null }]) {
      const said = (buscarGenerador(missing) as { motivo: string }).motivo
      assert.ok(said.includes("«'/home/ana/My apps/TALOS.AppImage' setup» en una terminal"), said)
      assert.doesNotMatch(said, /talos setup/)
    }
  } finally {
    if (before === undefined) delete process.env.APPIMAGE
    else process.env.APPIMAGE = before
  }
})

test('sea lo que sea lo que falte, dice cómo se pone: la app recién instalada no tiene ninguno de los dos', () => {
  for (const idioma of ['es', 'en'] as const) {
    ponerIdioma(idioma)
    try {
      for (const falta of [{ python: null, trabajadores: base }, { python: PEGA, trabajadores: null }, { python: null, trabajadores: null }]) {
        assert.match((buscarGenerador(falta) as { motivo: string }).motivo, idioma === 'es' ? /«talos setup» en una terminal/ : /“talos setup” in a terminal/)
      }
    } finally {
      ponerIdioma('es')
    }
  }
})

test('qué puede: lo que dice el programa; si no está, no trae el generador o no contesta, ninguno y por qué', async () => {
  const b = await banco('bien').g.quePuede()
  assert.deepEqual(b.tipos.map((t) => [t.tipo, t.se_puede, t.todavia]), [['finite_elements', true, undefined], ['fluids', false, true], ['heat', false, true], ['motion', false, true], ['vibration', false, undefined]])
  assert.deepEqual(await banco('sin_modulo').g.quePuede(), { tipos: [], motivo: 'este TALOS aún no trae el generador de simulaciones.' })
  const sin = new Generador({ donde: () => ({ motivo: 'falta el Python de TALOS.' }), env: {}, proyecto: () => '/x', piezas: async () => [], avisar: () => undefined })
  assert.deepEqual(await sin.quePuede(), { tipos: [], motivo: 'falta el Python de TALOS.' })
  assert.deepEqual(await sin.generar(TAPA), { ok: false, codigo: 'sin_generador', texto: 'falta el Python de TALOS.' })
  const muda = banco('muda')
  const m = new Generador({ ...muda.g.d, plazoPreguntar: 200 })
  assert.equal((await m.quePuede()).motivo, 'el generador de simulaciones no contesta.')
  await hasta(() => !vivo(muda.apuntado()[0]!.pid), 'el que no contesta, parado')
})

test('bien: dice las fases, escribe la simulación y acaba sin fallo', async () => {
  const { g, vistos, proyecto, apuntado } = banco('bien')
  assert.deepEqual(await g.generar(TAPA), { ok: true })
  assert.deepEqual(vistos[0], { estado: { ...TAPA, fase: '', hecho: null, total: null }, fallo: null })
  await hasta(() => g.ahora().estado === null, 'que acabe')
  assert.ok(vistos.some((v) => v.estado?.fase === 'meshing' && v.estado.hecho === 1 && v.estado.total === 3))
  assert.deepEqual(vistos.at(-1), { estado: null, fallo: null })
  assert.ok(existsSync(join(proyecto, 'simulations', 'tapa_finite_elements', 'simulation.json')))
  assert.equal(apuntado()[0]!.project, proyecto)
})

test('si falla, el motivo del programa; si se rompe sin decir nada, se dice que se rompió; repetir lo borra', async () => {
  const f = banco('falla')
  await f.g.generar(TAPA)
  await hasta(() => f.g.ahora().estado === null, 'que acabe')
  assert.deepEqual(f.g.ahora().fallo, { ...TAPA, texto: 'First run “Stands”.' })
  assert.deepEqual(await f.g.generar(TAPA), { ok: true })
  assert.equal(f.g.ahora().fallo, null)
  await f.g.parar()
  const b = banco('basura')
  await b.g.generar(TAPA)
  await hasta(() => b.g.ahora().estado === null, 'que acabe')
  assert.equal(b.g.ahora().fallo?.texto, 'El cálculo se ha cortado sin decir por qué (salida 7).')
  for (const v of b.vistos) if (v.estado) assert.ok(typeof v.estado.fase === 'string' && (v.estado.hecho === null || v.estado.hecho >= 0))
})

test('cancelar lo para entero, también lo que hubiera lanzado él, y no es un fallo; si no hace caso, se le mata', async () => {
  for (const como of ['lenta', 'sorda']) {
    const { g, apuntado } = banco(como)
    await g.generar(TAPA)
    await hasta(() => apuntado().some((a) => a.nieto) && g.ahora().estado?.fase === 'meshing', 'que esté en ello')
    // Pulsar dos veces no lo da por parado antes de que lo esté.
    const dos = Promise.all([g.cancelar(), g.cancelar()])
    assert.notEqual(g.ahora().estado, null, como)
    await dos
    assert.deepEqual(g.ahora(), { estado: null, fallo: null }, como)
    for (const a of apuntado()) await hasta(() => !vivo(a.nieto ?? a.pid), `${como}: nada vivo`)
  }
})

test('una a la vez: otra petición, ocupado, también si llegan juntas', async () => {
  const { g, apuntado } = banco('lenta')
  const [a, b] = await Promise.all([g.generar(TAPA), g.generar({ ...TAPA, pieza: 'base' })])
  assert.deepEqual(a, { ok: true })
  assert.equal((b as { codigo: string }).codigo, 'ocupado')
  assert.equal(((await g.generar(TAPA)) as { codigo: string }).codigo, 'ocupado')
  await hasta(() => apuntado().length > 0, 'que arranque')
  await g.parar()
  assert.equal(apuntado().filter((x) => x.orden === 'make').length, 1)
})

test('ids inventados, rutas y formas raras no llegan al programa', async () => {
  const { g, apuntado, x } = banco('bien')
  for (const p of [
    null, 'tapa', {}, { ...TAPA, tipo: 'acustica' }, { ...TAPA, tipo: '--project' }, { ...TAPA, conjunto: 'otro' }, { ...TAPA, conjunto: '../otro' }, { ...TAPA, pieza: 'inventada' },
    { ...TAPA, pieza: '../../etc' }, { ...TAPA, pieza: 3 }, { tipo: TAPA.tipo, conjunto: 'banco' }, { ...TAPA, conjunto: '__proto__' },
  ]) assert.equal(((await g.generar(p)) as { codigo?: string }).codigo, 'peticion_mala', JSON.stringify(p))
  x.proyecto = null
  assert.equal(((await g.generar(TAPA)) as { codigo?: string }).codigo, 'sin_proyecto')
  assert.deepEqual(apuntado(), [])
  assert.deepEqual(g.ahora(), { estado: null, fallo: null })
})

test('si se cambia de proyecto mientras se comprueba la petición, no arranca sobre el nuevo', async () => {
  const { g, apuntado, x } = banco('bien')
  const p = g.generar(TAPA)
  x.proyecto = '/otro'
  assert.equal(((await p) as { codigo?: string }).codigo, 'sin_proyecto')
  assert.deepEqual(apuntado(), [])
})

test('parar mientras se comprueba la petición: no llega a arrancar', async () => {
  const { g, apuntado } = banco('bien')
  const p = g.generar(TAPA)
  await g.parar()
  assert.equal((await p).ok, false)
  assert.deepEqual(apuntado(), [])
  assert.deepEqual(g.ahora(), { estado: null, fallo: null })
})

test('lo que pide una página de antes de cambiar de proyecto no se genera en el nuevo, aunque los ids casen', async () => {
  const b = banco('lenta')
  const deAntes = b.g.turno
  assert.equal((await b.g.generar(TAPA, deAntes)).ok, true)
  await b.g.parar()
  const otro = join(base, `otro${n}`)
  mkdirSync(otro)
  b.x.proyecto = crearProyecto(otro, 'completo').proyecto
  const hay = b.apuntado().length
  const r = await b.g.generar({ ...TAPA, pieza: 'base' }, deAntes)
  assert.equal(r.ok === false && r.codigo, 'sin_proyecto')
  assert.equal((await b.g.generar(TAPA, null)).ok, false, 'sin turno tampoco')
  assert.equal(b.g.ahora().estado, null)
  assert.equal(b.apuntado().length, hay)
  assert.equal((await b.g.generar(TAPA, b.g.turno)).ok, true)
  await b.g.parar()
})

test('antes de calcular van las pruebas previas, con su fase; si no salen, se dice y no se calcula; y se paran como lo demás', async () => {
  const fase = `process.stdout.write('{"phase":"Se imprime · tapa","done":0,"total":3}\\n');`
  const b = banco('bien', { previas: `${fase}setTimeout(() => process.stdout.write('{"done":{}}\\n'), 100)` })
  assert.deepEqual(await b.g.generar(TAPA), { ok: true })
  await hasta(() => b.g.ahora().estado === null, 'que acabe')
  const fases = b.vistos.map((v) => v.estado?.fase)
  assert.ok(fases.indexOf('Se imprime · tapa') > 0 && fases.indexOf('meshing') > fases.indexOf('Se imprime · tapa'), fases.join())
  assert.deepEqual(b.vistos.at(-1), { estado: null, fallo: null })

  const mal = banco('bien', { previas: `process.stdout.write('{"failure":{"code":"previas","text":"No ha podido ser."}}\\n'); process.exitCode = 1` })
  await mal.g.generar(TAPA)
  await hasta(() => mal.g.ahora().fallo !== null, 'que falle')
  assert.deepEqual([mal.g.ahora().fallo!.texto, mal.apuntado()], ['No ha podido ser.', []])

  const lenta = banco('bien', { previas: `${fase}setInterval(() => undefined, 1000)` })
  await lenta.g.generar(TAPA)
  await hasta(() => lenta.g.ahora().estado?.fase === 'Se imprime · tapa', 'que arranque')
  await lenta.g.cancelar()
  assert.deepEqual([lenta.g.ahora(), lenta.g.hayVivos(), lenta.apuntado()], [{ estado: null, fallo: null }, false, []])
})
