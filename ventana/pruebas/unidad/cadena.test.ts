// Las pruebas previas de una simulación (electron/cadena.ts) en su proceso, con un `talos` de pega (pruebas/talos-pega.mjs): qué
// se repite según lo que haya cambiado, en qué orden, qué se guarda en el proyecto y qué se dice cuando no se puede.
import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { after, test } from 'node:test'

const CADENA = join(import.meta.dirname, '..', '..', 'electron', 'cadena-proceso.ts')
const TALOS = join(import.meta.dirname, '..', 'talos-pega.mjs')
const bases: string[] = []
after(() => { for (const b of bases) rmSync(b, { recursive: true, force: true }) })
const sha = (f: string) => createHash('sha256').update(readFileSync(f)).digest('hex')
type Recibo = { id_trabajo: string; entradas: { papel: string; ruta: string; sha256: string }[]; datos: { cargas?: { sha256: string } }; veredicto: string }

/** Un proyecto con dos piezas y sus pruebas pasadas por el mismo `talos` de pega, como las deja un agente. */
function banco(o: { conMateriales?: boolean } = {}) {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-cadena-')))
  bases.push(base)
  const proyecto = join(base, 'proyecto')
  const estado = join(base, 'estado')
  const registro = join(base, 'registro')
  const en = (r: string) => join(proyecto, r)
  const escribir = (r: string, x: string) => { mkdirSync(dirname(en(r)), { recursive: true }); writeFileSync(en(r), x) }
  escribir('brazo.json', '{"formato":"talos-conjunto/1"}')
  escribir('proyecto.3mf', 'laminador')
  escribir('materiales.json', '{}')
  for (const p of ['base', 'tapa']) escribir(`piezas/${p}.step`, p)
  writeFileSync(registro, '')
  const conf = (c: Record<string, unknown> = {}) => ({ ...process.env, TALOS_ESTADO: estado, PEGA_TALOS: JSON.stringify({ registro, ...c }) })
  const pasar = (orden: string, a: string, entradas: [string, string][], mas: Record<string, unknown> = {}) => {
    const l = spawnSync(process.execPath, [TALOS, 'lanzar', '-'], { cwd: proyecto, env: conf(), input: JSON.stringify({ formato: 'talos-peticion/1', orden, entradas: entradas.map(([papel, ruta]) => ({ papel, ruta })), ...mas }), encoding: 'utf8' })
    const id = JSON.parse(l.stdout).id_trabajo as string
    spawnSync(process.execPath, [TALOS, 'estado', id], { cwd: proyecto, env: conf() })
    escribir(a, readFileSync(join(estado, 'trabajos', id, 'recibo.json'), 'utf8'))
    return id
  }
  for (const p of ['base', 'tapa']) {
    pasar('se_imprime', `recibos/${p}.se_imprime.json`, [['pieza', `piezas/${p}.step`], ['proyecto', 'proyecto.3mf']], { umbrales: { pared: { valor: 1.2, unidad: 'mm', origen: 'proyecto' } }, parametros: { orientacion: p } })
    pasar('medir', `recibos/${p}.medir.json`, [['solido', `piezas/${p}.step`], ['impresion', `recibos/${p}.se_imprime.json`]])
  }
  const s = pasar('simula', 'recibos/simula.json', [['conjunto', 'brazo.json'], ...['base', 'tapa'].flatMap((p): [string, string][] => [['solido', `piezas/${p}.step`], ['medida', `recibos/${p}.medir.json`]])])
  escribir('cargas_brazo.json', readFileSync(join(estado, 'trabajos', s, 'salida', 'cargas.json'), 'utf8'))
  pasar('aguanta', 'recibos/aguanta.json', [['conjunto', 'brazo.json'], ['cargas', 'cargas_brazo.json'], ...(o.conMateriales ? [['materiales', 'materiales.json'] as [string, string]] : [])])
  writeFileSync(registro, '')
  const recibo = (r: string) => JSON.parse(readFileSync(en(`recibos/${r}.json`), 'utf8')) as Recibo
  /** Cada recibo del proyecto, ¿casa con los ficheros de hoy? Devuelve los que no. */
  const viejos = () => readdirSync(en('recibos')).filter((n) => (JSON.parse(readFileSync(en(`recibos/${n}`), 'utf8')) as Recibo).entradas.some((e) => sha(en(e.ruta)) !== e.sha256)).sort()
  const apuntado = () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { que: string; orden?: string; id: string; entradas?: string[]; cwd?: string; umbrales?: unknown; parametros?: unknown })
  const pedido = JSON.stringify({ proyecto, conjunto: 'brazo', estado, talos: TALOS, ejecutores: null })
  const lanzar = (c: Record<string, unknown> = {}) => spawn(process.execPath, [CADENA, pedido], { env: conf(c), stdio: ['ignore', 'pipe', 'inherit'] })
  const correr = async (c: Record<string, unknown> = {}) => {
    const h = lanzar(c)
    let s = ''
    h.stdout.on('data', (b) => { s += String(b) })
    const codigo = await new Promise<number | null>((r) => h.once('close', r))
    return { codigo, lineas: s.split('\n').filter(Boolean).map((l) => JSON.parse(l)) }
  }
  return { proyecto, estado, en, escribir, recibo, viejos, apuntado, correr, lanzar, pasadas: () => apuntado().map((x) => x.orden) }
}

test('con todo al día no se repite nada', async () => {
  const b = banco()
  const r = await b.correr()
  assert.deepEqual([r.codigo, r.lineas], [0, [{ hecho: {} }]])
  assert.deepEqual(b.apuntado(), [])
})

test('al cambiar una pieza se repite lo suyo, en orden y como se pidió, y sus recibos quedan en su sitio con las cargas nuevas', async () => {
  const b = banco()
  const antes = b.recibo('tapa.medir').id_trabajo
  b.escribir('piezas/base.step', 'base más ancha')
  const r = await b.correr({ tarda: 1 })
  assert.equal(r.codigo, 0, JSON.stringify(r.lineas))
  assert.deepEqual(b.pasadas(), ['se_imprime', 'medir', 'simula'])
  const [i] = b.apuntado()
  assert.deepEqual([i!.cwd, i!.umbrales, i!.parametros], [b.proyecto, { pared: { valor: 1.2, unidad: 'mm', origen: 'proyecto' } }, { orientacion: 'base' }])
  assert.deepEqual(r.lineas.filter((l) => l.fase), [{ fase: 'Se imprime · base', hecho: 0, total: 3 }, { fase: 'Medidas y masa · base', hecho: 1, total: 3 }, { fase: 'Se sostiene', hecho: 2, total: 3 }])
  // «Aguanta» no hacía falta: queda vieja, y la ventana ya lo dice.
  assert.deepEqual(b.viejos(), ['aguanta.json'])
  assert.equal(b.recibo('tapa.medir').id_trabajo, antes)
  assert.equal(sha(b.en('cargas_brazo.json')), b.recibo('simula').datos.cargas!.sha256)
  assert.equal(readFileSync(b.en('recibos/simula.json'), 'utf8'), readFileSync(join(b.estado, 'trabajos', b.recibo('simula').id_trabajo, 'recibo.json'), 'utf8'), 'byte a byte')
  assert.deepEqual(readdirSync(b.en('recibos')).filter((n) => !n.endsWith('.json')), [])
  assert.deepEqual((await b.correr()).lineas, [{ hecho: {} }], 'la segunda vez, nada')
})

test('solo lo que hace falta: si el conjunto cambia, «Se sostiene»; si el agente ya repitió la impresión, desde «Medidas»; el laminador solo no obliga a nada', async () => {
  const b = banco()
  b.escribir('proyecto.3mf', 'otro')
  assert.deepEqual((await b.correr()).lineas, [{ hecho: {} }])
  b.escribir('brazo.json', '{"formato":"talos-conjunto/1","nota":"x"}')
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), ['simula'])
  const c = banco()
  c.escribir('piezas/tapa.step', 'otra')
  await c.correr({ veredicto: { medir: 'no_evaluable' } })
  await c.correr({ veredicto: { simula: 'no_evaluable' } })
  assert.equal((await c.correr()).codigo, 0)
  assert.deepEqual(c.pasadas(), ['se_imprime', 'medir', 'medir', 'simula', 'simula'])
})

test('con una tabla de materiales propia, «Aguanta» también: sin ella la simulación usaría otro material', async () => {
  const b = banco({ conMateriales: true })
  b.escribir('piezas/tapa.step', 'otra')
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), ['se_imprime', 'medir', 'simula', 'aguanta'])
  assert.deepEqual(b.viejos(), [])
  assert.ok(b.recibo('aguanta').entradas.some((e) => e.papel === 'materiales'))
})

test('si una no se puede evaluar o TALOS la rechaza, se para ahí y dice cuál y por qué; una que falla se guarda y se sigue', async () => {
  const b = banco()
  b.escribir('piezas/base.step', 'otra')
  const r = await b.correr({ veredicto: { medir: 'no_evaluable' } })
  assert.equal(r.codigo, 1)
  assert.match(r.lineas.at(-1).fallo.texto, /«Medidas y masa» de base.*De pega: no_evaluable/)
  assert.deepEqual(b.pasadas(), ['se_imprime', 'medir'])
  const c = banco()
  c.escribir('piezas/base.step', 'otra')
  assert.match((await c.correr({ error: 'se_imprime' })).lineas.at(-1).fallo.texto, /«Se imprime» de base.*No se puede leer una entrada/)
  assert.equal((await c.correr({ veredicto: { se_imprime: 'falla' } })).codigo, 0)
  assert.equal(c.recibo('base.se_imprime').veredicto, 'falla')
})

test('lo que no se sabe repetir no se empieza a medias: sin la petición guardada, o con un recibo que alguien cambió, no se toca nada', async () => {
  for (const romper of [
    (b: ReturnType<typeof banco>) => renameSync(join(b.estado, 'trabajos', b.recibo('simula').id_trabajo), join(b.estado, 'trabajos', 'fuera')),
    (b: ReturnType<typeof banco>) => writeFileSync(b.en('recibos/base.medir.json'), readFileSync(b.en('recibos/base.medir.json'), 'utf8').replace('De pega', 'Retocado')),
    (b: ReturnType<typeof banco>) => { writeFileSync(join(b.estado, 'trabajos', b.recibo('simula').id_trabajo, 'peticion.json'), '{') },
    // Un recibo que sale del proyecto por un enlace: no se escribe fuera.
    (b: ReturnType<typeof banco>) => { renameSync(b.en('recibos'), join(b.estado, 'r')); symlinkSync(join(b.estado, 'r'), b.en('recibos')) },
  ]) {
    const b = banco()
    b.escribir('piezas/base.step', 'otra')
    romper(b)
    const antes = readdirSync(join(b.en('recibos'))).map((n) => sha(b.en(`recibos/${n}`)))
    const r = await b.correr()
    // Lo dice el generador, que es quien sabe qué prueba falta.
    assert.deepEqual([r.codigo, r.lineas], [0, [{ hecho: {} }]])
    assert.deepEqual(b.apuntado(), [])
    assert.deepEqual(readdirSync(b.en('recibos')).map((n) => sha(b.en(`recibos/${n}`))), antes)
  }
  // Sin «Se sostiene» nunca pasada, tampoco.
  const b = banco()
  rmSync(b.en('recibos/simula.json'))
  assert.deepEqual((await b.correr()).lineas, [{ hecho: {} }])
})

test('las cargas que faltan se traen del trabajo sin repetir nada; un fichero de cargas cambiado a mano no se pisa', async () => {
  const b = banco()
  rmSync(b.en('cargas_brazo.json'))
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), [])
  assert.equal(sha(b.en('cargas_brazo.json')), b.recibo('simula').datos.cargas!.sha256)
  b.escribir('cargas_brazo.json', '{"formato":"talos-cargas/1","mias":true}')
  b.escribir('piezas/tapa.step', 'otra')
  assert.equal((await b.correr()).codigo, 0)
  assert.match(readFileSync(b.en('cargas_brazo.json'), 'utf8'), /mias/)
  const nuevas = readdirSync(b.proyecto).filter((n) => /^cargas_brazo_\d+\.json$/.test(n))
  assert.equal(nuevas.length, 1)
  assert.equal(sha(b.en(nuevas[0]!)), b.recibo('simula').datos.cargas!.sha256)
})

test('al pararla se cancela el trabajo en TALOS y no se toca el proyecto', async () => {
  const b = banco()
  b.escribir('piezas/base.step', 'otra')
  const antes = sha(b.en('recibos/base.se_imprime.json'))
  const h = b.lanzar({ tarda: 1000 })
  const t0 = Date.now()
  while (!b.pasadas().includes('se_imprime')) { assert.ok(Date.now() - t0 < 10_000); await new Promise((r) => setTimeout(r, 20)) }
  await new Promise((r) => setTimeout(r, 200))
  h.kill('SIGTERM')
  await new Promise((r) => h.once('close', r))
  const t1 = Date.now()
  while (!b.apuntado().some((x) => x.que === 'cancelar')) { assert.ok(Date.now() - t1 < 10_000, 'se cancela'); await new Promise((r) => setTimeout(r, 20)) }
  assert.equal(b.apuntado().at(-1)!.id, b.apuntado()[0]!.id)
  assert.equal(sha(b.en('recibos/base.se_imprime.json')), antes)
  assert.ok(!existsSync(join(b.estado, 'trabajos', b.apuntado()[0]!.id, 'recibo.json')))
})
