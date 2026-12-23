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
type Recibo = { job_id: string; inputs: { role: string; path: string; sha256: string }[]; data: { loads?: { sha256: string } }; verdict: string }

/** Un proyecto con dos piezas y sus pruebas pasadas por el mismo `talos` de pega, como las deja un agente. */
function banco(o: { conMateriales?: boolean } = {}) {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-cadena-')))
  bases.push(base)
  const proyecto = join(base, 'project')
  const estado = join(base, 'state')
  const registro = join(base, 'registro')
  const en = (r: string) => join(proyecto, r)
  const escribir = (r: string, x: string) => { mkdirSync(dirname(en(r)), { recursive: true }); writeFileSync(en(r), x) }
  escribir('brazo.json', '{"format":"talos-assembly/1"}')
  escribir('project.3mf', 'slicer')
  escribir('materials.json', '{}')
  for (const p of ['base', 'tapa']) escribir(`parts/${p}.step`, p)
  writeFileSync(registro, '')
  const conf = (c: Record<string, unknown> = {}) => ({ ...process.env, TALOS_STATE: estado, PEGA_TALOS: JSON.stringify({ registro, ...c }) })
  const pasar = (orden: string, a: string, entradas: [string, string][], mas: Record<string, unknown> = {}) => {
    const l = spawnSync(process.execPath, [TALOS, 'submit', '-'], { cwd: proyecto, env: conf(), input: JSON.stringify({ format: 'talos-request/1', command: orden, inputs: entradas.map(([papel, ruta]) => ({ role: papel, path: ruta })), ...mas }), encoding: 'utf8' })
    const id = JSON.parse(l.stdout).job_id as string
    spawnSync(process.execPath, [TALOS, 'status', id], { cwd: proyecto, env: conf() })
    escribir(a, readFileSync(join(estado, 'jobs', id, 'receipt.json'), 'utf8'))
    return id
  }
  for (const p of ['base', 'tapa']) {
    pasar('prints', `receipts/${p}.prints.json`, [['part', `parts/${p}.step`], ['project', 'project.3mf']], { thresholds: { pared: { value: 1.2, unit: 'mm', origin: 'project' } }, parameters: { orientation: p } })
    pasar('measure', `receipts/${p}.measure.json`, [['solid', `parts/${p}.step`], ['print_receipt', `receipts/${p}.prints.json`]])
  }
  const s = pasar('simulate', 'receipts/simulate.json', [['assembly', 'brazo.json'], ...['base', 'tapa'].flatMap((p): [string, string][] => [['solid', `parts/${p}.step`], ['measure_receipt', `receipts/${p}.measure.json`]])])
  escribir('loads_brazo.json', readFileSync(join(estado, 'jobs', s, 'output', 'loads.json'), 'utf8'))
  pasar('holds', 'receipts/holds.json', [['assembly', 'brazo.json'], ['loads', 'loads_brazo.json'], ...(o.conMateriales ? [['materials', 'materials.json'] as [string, string]] : [])])
  writeFileSync(registro, '')
  const recibo = (r: string) => JSON.parse(readFileSync(en(`receipts/${r}.json`), 'utf8')) as Recibo
  /** Cada recibo del proyecto, ¿casa con los ficheros de hoy? Devuelve los que no. */
  const viejos = () => readdirSync(en('receipts')).filter((n) => (JSON.parse(readFileSync(en(`receipts/${n}`), 'utf8')) as Recibo).inputs.some((e) => sha(en(e.path)) !== e.sha256)).sort()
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
  assert.deepEqual([r.codigo, r.lineas], [0, [{ done: {} }]])
  assert.deepEqual(b.apuntado(), [])
})

test('al cambiar una pieza se repite lo suyo, en orden y como se pidió, y sus recibos quedan en su sitio con las cargas nuevas', async () => {
  const b = banco()
  const antes = b.recibo('tapa.measure').job_id
  b.escribir('parts/base.step', 'base más ancha')
  const r = await b.correr({ tarda: 1 })
  assert.equal(r.codigo, 0, JSON.stringify(r.lineas))
  assert.deepEqual(b.pasadas(), ['prints', 'measure', 'simulate'])
  const [i] = b.apuntado()
  assert.deepEqual([i!.cwd, i!.umbrales, i!.parametros], [b.proyecto, { pared: { value: 1.2, unit: 'mm', origin: 'project' } }, { orientation: 'base' }])
  assert.deepEqual(r.lineas.filter((l) => l.phase), [{ phase: 'Se imprime · base', done: 0, total: 3 }, { phase: 'Medidas y masa · base', done: 1, total: 3 }, { phase: 'Se sostiene', done: 2, total: 3 }])
  // «Aguanta» no hacía falta: queda vieja, y la ventana ya lo dice.
  assert.deepEqual(b.viejos(), ['holds.json'])
  assert.equal(b.recibo('tapa.measure').job_id, antes)
  assert.equal(sha(b.en('loads_brazo.json')), b.recibo('simulate').data.loads!.sha256)
  assert.equal(readFileSync(b.en('receipts/simulate.json'), 'utf8'), readFileSync(join(b.estado, 'jobs', b.recibo('simulate').job_id, 'receipt.json'), 'utf8'), 'byte a byte')
  assert.deepEqual(readdirSync(b.en('receipts')).filter((n) => !n.endsWith('.json')), [])
  assert.deepEqual((await b.correr()).lineas, [{ done: {} }], 'la segunda vez, nada')
})

test('solo lo que hace falta: si el conjunto cambia, «Se sostiene»; si el agente ya repitió la impresión, desde «Medidas»; el laminador solo no obliga a nada', async () => {
  const b = banco()
  b.escribir('project.3mf', 'otro')
  assert.deepEqual((await b.correr()).lineas, [{ done: {} }])
  b.escribir('brazo.json', '{"format":"talos-assembly/1","note":"x"}')
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), ['simulate'])
  const c = banco()
  c.escribir('parts/tapa.step', 'otra')
  await c.correr({ veredicto: { measure: 'not_evaluable' } })
  await c.correr({ veredicto: { simulate: 'not_evaluable' } })
  assert.equal((await c.correr()).codigo, 0)
  assert.deepEqual(c.pasadas(), ['prints', 'measure', 'measure', 'simulate', 'simulate'])
})

test('con una tabla de materiales propia, «Aguanta» también: sin ella la simulación usaría otro material', async () => {
  const b = banco({ conMateriales: true })
  b.escribir('parts/tapa.step', 'otra')
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), ['prints', 'measure', 'simulate', 'holds'])
  assert.deepEqual(b.viejos(), [])
  assert.ok(b.recibo('holds').inputs.some((e) => e.role === 'materials'))
})

test('si una no se puede evaluar o TALOS la rechaza, se para ahí y dice cuál y por qué; una que falla se guarda y se sigue', async () => {
  const b = banco()
  b.escribir('parts/base.step', 'otra')
  const r = await b.correr({ veredicto: { measure: 'not_evaluable' } })
  assert.equal(r.codigo, 1)
  assert.match(r.lineas.at(-1).failure.text, /«Medidas y masa» de base.*De pega: not_evaluable/)
  assert.deepEqual(b.pasadas(), ['prints', 'measure'])
  const c = banco()
  c.escribir('parts/base.step', 'otra')
  assert.match((await c.correr({ error: 'prints' })).lineas.at(-1).failure.text, /«Se imprime» de base.*No se puede leer una entrada/)
  assert.equal((await c.correr({ veredicto: { prints: 'fails' } })).codigo, 0)
  assert.equal(c.recibo('base.prints').verdict, 'fails')
})

test('lo que no se sabe repetir no se empieza a medias: sin la petición guardada, o con un recibo que alguien cambió, no se toca nada', async () => {
  for (const romper of [
    (b: ReturnType<typeof banco>) => renameSync(join(b.estado, 'jobs', b.recibo('simulate').job_id), join(b.estado, 'jobs', 'fuera')),
    (b: ReturnType<typeof banco>) => writeFileSync(b.en('receipts/base.measure.json'), readFileSync(b.en('receipts/base.measure.json'), 'utf8').replace('De pega', 'Retocado')),
    (b: ReturnType<typeof banco>) => { writeFileSync(join(b.estado, 'jobs', b.recibo('simulate').job_id, 'request.json'), '{') },
    // Un recibo que sale del proyecto por un enlace: no se escribe fuera.
    (b: ReturnType<typeof banco>) => { renameSync(b.en('receipts'), join(b.estado, 'r')); symlinkSync(join(b.estado, 'r'), b.en('receipts')) },
  ]) {
    const b = banco()
    b.escribir('parts/base.step', 'otra')
    romper(b)
    const antes = readdirSync(join(b.en('receipts'))).map((n) => sha(b.en(`receipts/${n}`)))
    const r = await b.correr()
    // Lo dice el generador, que es quien sabe qué prueba falta.
    assert.deepEqual([r.codigo, r.lineas], [0, [{ done: {} }]])
    assert.deepEqual(b.apuntado(), [])
    assert.deepEqual(readdirSync(b.en('receipts')).map((n) => sha(b.en(`receipts/${n}`))), antes)
  }
  // Sin «Se sostiene» nunca pasada, tampoco.
  const b = banco()
  rmSync(b.en('receipts/simulate.json'))
  assert.deepEqual((await b.correr()).lineas, [{ done: {} }])
})

test('las cargas que faltan se traen del trabajo sin repetir nada; un fichero de cargas cambiado a mano no se pisa', async () => {
  const b = banco()
  rmSync(b.en('loads_brazo.json'))
  assert.equal((await b.correr()).codigo, 0)
  assert.deepEqual(b.pasadas(), [])
  assert.equal(sha(b.en('loads_brazo.json')), b.recibo('simulate').data.loads!.sha256)
  b.escribir('loads_brazo.json', '{"format":"talos-loads/1","mias":true}')
  b.escribir('parts/tapa.step', 'otra')
  assert.equal((await b.correr()).codigo, 0)
  assert.match(readFileSync(b.en('loads_brazo.json'), 'utf8'), /mias/)
  const nuevas = readdirSync(b.proyecto).filter((n) => /^loads_brazo_\d+\.json$/.test(n))
  assert.equal(nuevas.length, 1)
  assert.equal(sha(b.en(nuevas[0]!)), b.recibo('simulate').data.loads!.sha256)
})

test('al pararla se cancela el trabajo en TALOS y no se toca el proyecto', async () => {
  const b = banco()
  b.escribir('parts/base.step', 'otra')
  const antes = sha(b.en('receipts/base.prints.json'))
  const h = b.lanzar({ tarda: 1000 })
  const t0 = Date.now()
  while (!b.pasadas().includes('prints')) { assert.ok(Date.now() - t0 < 10_000); await new Promise((r) => setTimeout(r, 20)) }
  await new Promise((r) => setTimeout(r, 200))
  h.kill('SIGTERM')
  await new Promise((r) => h.once('close', r))
  const t1 = Date.now()
  while (!b.apuntado().some((x) => x.que === 'cancel')) { assert.ok(Date.now() - t1 < 10_000, 'se cancela'); await new Promise((r) => setTimeout(r, 20)) }
  assert.equal(b.apuntado().at(-1)!.id, b.apuntado()[0]!.id)
  assert.equal(sha(b.en('receipts/base.prints.json')), antes)
  assert.ok(!existsSync(join(b.estado, 'jobs', b.apuntado()[0]!.id, 'receipt.json')))
})
