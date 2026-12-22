import assert from 'node:assert/strict'
import { closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, realpathSync, renameSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test, { after } from 'node:test'
import { Exportador, type EstadoExportador } from '../../electron/exportador.ts'
import { crearProyecto } from '../proyecto-sintetico.mjs'

const PEGA = resolve(import.meta.dirname, '..', 'exportador-pega.mjs')
const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-exportador-')))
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
function banco(como: string, env: Record<string, string> = {}) {
  const carpeta = join(base, String(n++))
  mkdirSync(carpeta)
  const { proyecto } = crearProyecto(carpeta, 'completo')
  const registro = join(carpeta, 'registro')
  writeFileSync(registro, '')
  const vistos: EstadoExportador[] = []
  const ensenados: string[] = []
  const x = { proyecto: proyecto as string | null, env: { ...process.env, PEGA_EXPORTAR: como, PEGA_REGISTRO: registro, PEGA_TARDA: '50', ...env } as Record<string, string | undefined> }
  const g = new Exportador({
    donde: () => ({ programa: PEGA, carpeta: base }),
    env: x.env,
    proyecto: () => x.proyecto,
    hayConjunto: async (c) => c === 'banco',
    avisar: (e) => vistos.push(structuredClone(e)),
    ensenar: (ruta) => { ensenados.push(ruta) },
    // Al que ya guarda no se le mata: se le deja acabar.
    plazoParar: como === 'guardando' ? 10_000 : 400,
  })
  const apuntado = () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; nieto?: number; orden?: string; args?: string[] })
  const hechas = () => apuntado().filter((a) => a.orden === 'hacer')
  const acabar = () => hasta(() => g.ahora().estado === null, 'que acabe')
  return { g, vistos, ensenados, proyecto, x, apuntado, hechas, acabar }
}
const MJCF = { conjunto: 'banco', formato: 'mjcf', cargas: true }
const codigo = (r: unknown) => (r as { codigo?: string }).codigo
const NADA = { estado: null, fallo: null }

test('qué puede: lo que dice el programa, con su motivo; uno de antes (sin que-se-puede), solo MJCF; si no está o no contesta, ninguno y por qué', async () => {
  assert.deepEqual(await banco('bien').g.quePuede(), { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: true }], motivo: null })
  assert.deepEqual(await banco('sin_usd').g.quePuede(), { formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: false, motivo: 'Para exportar en USD hace falta usd-core.' }], motivo: null })
  assert.deepEqual(await banco('vieja').g.quePuede(), { formatos: [{ formato: 'mjcf', se_puede: true }], motivo: null })
  assert.deepEqual(await banco('sin_modulo').g.quePuede(), { formatos: [], motivo: 'este TALOS aún no sabe exportar.' })
  const muda = banco('muda')
  const m = new Exportador({ ...muda.g.d, plazoPreguntar: 200 })
  assert.deepEqual(await m.quePuede(), { formatos: [], motivo: 'el programa que exporta no contesta.' })
  await hasta(() => !vivo(muda.apuntado()[0]!.pid), 'el que no contesta, parado')
  const sin = new Exportador({ ...muda.g.d, donde: () => ({ motivo: 'falta el Python de TALOS.' }) })
  assert.deepEqual(await sin.quePuede(), { formatos: [], motivo: 'falta el Python de TALOS.' })
  assert.deepEqual(await sin.exportar(MJCF), { ok: false, codigo: 'sin_programa', texto: 'falta el Python de TALOS.' })
})

test('si algo no se puede, se vuelve a preguntar cada vez (se pone lo que falta y vale); si se puede con todo, una sola', async () => {
  const b = banco('sin_usd')
  assert.equal((await b.g.quePuede()).formatos[1]!.se_puede, false)
  b.x.env.PEGA_EXPORTAR = 'bien'
  assert.equal((await b.g.quePuede()).formatos[1]!.se_puede, true)
  await b.g.quePuede()
  assert.equal(b.apuntado().length, 2)
})

test('bien: la orden, las fases y lo que queda dicho; sobrevive hasta la siguiente', async () => {
  const { g, vistos, proyecto, hechas, acabar } = banco('bien')
  assert.deepEqual(await g.exportar({ conjunto: 'banco', formato: 'usd', cargas: false }), { ok: true })
  assert.deepEqual(vistos[0], { estado: { conjunto: 'banco', formato: 'usd', cargas: false, fase: '', hecho: null, total: null }, fallo: null })
  await acabar()
  assert.ok(vistos.some((v) => v.estado?.fase === 'mallando' && v.estado.hecho === 1 && v.estado.total === 5))
  const hecho = { conjunto: 'banco', formato: 'usd', cargas: false, carpeta: 'exportado/banco_usd', avisos: [], mas: 0, noCubre: ['El rozamiento.'], masNoCubre: 0, leido: true, apartada: null }
  assert.deepEqual(vistos.at(-1), { ...NADA, hecho })
  assert.deepEqual(g.ahora(), { ...NADA, hecho })
  assert.deepEqual(hechas()[0]!.args, ['--proyecto', proyecto, '--conjunto', 'banco', '--formato', 'usd', '--sin-cargas'])
  assert.ok(existsSync(join(proyecto, 'exportado', 'banco_usd', 'exportado.json')))
  assert.deepEqual(await g.exportar(MJCF), { ok: true })
  assert.equal(g.ahora().hecho, undefined)
  await acabar()
  assert.deepEqual(hechas()[1]!.args, ['--proyecto', proyecto, '--conjunto', 'banco', '--formato', 'mjcf'])
})

test('a un programa de antes se le llama sin --formato, y USD no se le pide', async () => {
  const { g, hechas, proyecto, acabar } = banco('vieja')
  assert.equal(codigo(await g.exportar({ ...MJCF, formato: 'usd' })), 'peticion_mala')
  assert.deepEqual(await g.exportar(MJCF), { ok: true })
  await acabar()
  assert.equal(g.ahora().hecho?.carpeta, 'exportado/banco_mjcf')
  assert.deepEqual(hechas().map((a) => a.args), [['--proyecto', proyecto, '--conjunto', 'banco']])
})

test('un formato que no se puede no llega al programa, y se dice su motivo', async () => {
  const { g, hechas } = banco('sin_usd')
  assert.deepEqual(await g.exportar({ ...MJCF, formato: 'usd' }), { ok: false, codigo: 'peticion_mala', texto: 'Para exportar en USD hace falta usd-core.' })
  assert.deepEqual([g.ahora(), hechas()], [NADA, []])
})

test('si falla, el motivo del programa entero y con qué código; repetir lo borra', async () => {
  const { g, acabar } = banco('falla')
  await g.exportar(MJCF)
  await acabar()
  const f = g.ahora().fallo!
  assert.deepEqual({ ...f, texto: '' }, { ...MJCF, codigo: 'modelo_no_carga', texto: '' })
  assert.match(f.texto, /^MuJoCo no carga lo exportado: .{700,} fin\.$/)
  assert.deepEqual(await g.exportar(MJCF), { ok: true })
  assert.equal(g.ahora().fallo, null)
  await g.parar()
})

test('un código de fallo que no puede ser suyo no llega a la página; su texto, sí', async () => {
  for (const c of [undefined, 3, '', 'Otra Cosa', '../x', 'x'.repeat(200)]) {
    const { g, acabar } = banco('falla', { PEGA_FALLO: JSON.stringify({ codigo: c, texto: 'No sale.' }) })
    await g.exportar(MJCF)
    await acabar()
    assert.deepEqual(g.ahora().fallo, { ...MJCF, texto: 'No sale.' }, JSON.stringify(c)?.slice(0, 40))
  }
})

test('si muere sin contestar, calla, o dice que está hecho y sale mal, no se da por hecho y se dice cómo salió', async () => {
  for (const [como, salida] of [['basura', 7], ['calla', 0], ['tarde', 3]] as const) {
    const { g, vistos, acabar } = banco(como)
    await g.exportar(MJCF)
    await acabar()
    assert.deepEqual(g.ahora(), { estado: null, fallo: { ...MJCF, texto: `Se ha cortado sin decir por qué (salida ${salida}).` } }, como)
    for (const v of vistos) if (v.estado) assert.ok(typeof v.estado.fase === 'string' && (v.estado.hecho === null || v.estado.hecho >= 0))
  }
})

test('un id que no puede ser una carpeta suya no se da por bueno ni se busca en el disco', async () => {
  for (const id of ['../otra', 'a/b', '..', '.', '', '/etc', 'x'.repeat(256), 'con espacio']) {
    const { g, acabar, ensenados } = banco('bien', { PEGA_ID: id })
    await g.exportar(MJCF)
    await acabar()
    assert.deepEqual(g.ahora(), { estado: null, fallo: { ...MJCF, texto: 'No se entiende lo que ha contestado el programa que exporta.' } }, id)
    assert.equal((await g.ensenar()).ok, false)
    assert.deepEqual(ensenados, [])
  }
})

test('un conjunto de nombre muy largo: vale hasta lo que cabe en el nombre de una carpeta', async () => {
  const id = 'x'.repeat(255)
  const { g, acabar, proyecto } = banco('bien', { PEGA_ID: id })
  mkdirSync(join(proyecto, 'exportado', id), { recursive: true })
  writeFileSync(join(proyecto, 'exportado', id, 'exportado.json'), JSON.stringify({ formato: 'talos-exportado/1', avisos: [], no_cubre: [] }))
  await g.exportar(MJCF)
  await acabar()
  assert.deepEqual([g.ahora().fallo, g.ahora().hecho?.carpeta, g.ahora().hecho?.leido], [null, `exportado/${id}`, true])
})

test('los avisos de exportado.json y lo que dice que no lleva, con tope; si está roto, es enorme, no es un fichero suyo o no está, se dice que no se han leído', async () => {
  const a = banco('avisos')
  await a.g.exportar(MJCF)
  await a.acabar()
  const h = a.g.ahora().hecho!
  assert.equal(h.leido, true)
  assert.equal(h.avisos[0], 'tibia: la malla va a 0.4 mm y no a 0.05.')
  assert.ok(h.avisos[1]!.startsWith('largo largo') && h.avisos[1]!.length <= 601 && h.avisos[1]!.endsWith('…'))
  assert.deepEqual([h.avisos.length, h.mas], [20, 12])
  assert.equal(h.noCubre[0], 'amortiguación: no lleva.')
  assert.ok(h.noCubre[1]!.startsWith('hueco hueco') && h.noCubre[1]!.length <= 601 && h.noCubre[1]!.endsWith('…'))
  assert.deepEqual([h.noCubre.length, h.masNoCubre], [20, 7])
  for (const como of ['roto', 'enorme', 'carpeta', 'otro_formato', 'sin_no_cubre', 'sin_fichero']) {
    const b = banco(como)
    await b.g.exportar(MJCF)
    await b.acabar()
    assert.deepEqual(b.g.ahora(), { ...NADA, hecho: { ...MJCF, carpeta: 'exportado/banco_mjcf', avisos: [], mas: 0, noCubre: [], masNoCubre: 0, leido: false, apartada: null } }, como)
  }
})

test('si exportado.json no es un fichero no se abre: leerlo podría no acabar nunca', async (t) => {
  const { g, acabar, proyecto } = banco('fifo')
  // Si se hubiera quedado esperando en él, así se suelta y la prueba acaba.
  t.after(() => closeSync(openSync(join(proyecto, 'exportado', 'banco_mjcf', 'exportado.json'), 'r+')))
  await g.exportar(MJCF)
  await hasta(() => !g.hayVivos(), 'que salga')
  const desde = performance.now()
  await acabar()
  assert.equal(g.ahora().hecho?.leido, false)
  assert.ok(performance.now() - desde < 4000, 'sin agotar los 5 s que se le dan al disco')
})

test('si la anterior estaba tocada y se ha apartado, se dice dónde; un nombre que no vale no se enseña, pero se dice que la hay', async () => {
  for (const [dicha, queda] of [['banco_mjcf_1', 'exportado/banco_mjcf_1'], ['../fuera', ''], ['x'.repeat(300), ''], [3, ''], [null, null]] as const) {
    const { g, acabar } = banco('bien', { PEGA_APARTADA: JSON.stringify(dicha) })
    await g.exportar(MJCF)
    await acabar()
    assert.equal(g.ahora().hecho?.apartada, queda, JSON.stringify(dicha).slice(0, 40))
    assert.equal(g.ahora().hecho?.carpeta, 'exportado/banco_mjcf')
  }
})

test('enseñar la carpeta: el fichero de lo último exportado, por su ruta de verdad; sin nada exportado, no', async () => {
  const { g, ensenados, proyecto, acabar, x } = banco('bien')
  assert.equal(codigo(await g.ensenar()), 'no_esta')
  await g.exportar(MJCF)
  await acabar()
  assert.deepEqual(await g.ensenar(), { ok: true })
  const fichero = join(realpathSync(proyecto), 'exportado', 'banco_mjcf', 'exportado.json')
  assert.deepEqual(ensenados, [fichero])
  // Movido o borrado mientras: se dice, y no se enseña otra cosa.
  renameSync(join(proyecto, 'exportado'), join(proyecto, 'antes'))
  assert.deepEqual(await g.ensenar(), { ok: false, codigo: 'no_esta', texto: 'No se puede enseñar esa carpeta.' })
  renameSync(join(proyecto, 'antes'), join(proyecto, 'exportado'))
  assert.equal((await g.ensenar()).ok, true)
  x.proyecto = '/otro'
  assert.equal(codigo(await g.ensenar()), 'no_esta')
  assert.equal(ensenados.length, 2)
})

test('enseñar la carpeta: nada que acabe fuera de exportado/, por enlaces de la carpeta, del fichero o de exportado/', async () => {
  const f = banco('fuera')
  await f.g.exportar(MJCF)
  await f.acabar()
  assert.deepEqual(f.g.ahora().hecho?.leido, false, 'ni se lee')
  assert.equal(codigo(await f.g.ensenar()), 'no_esta')
  assert.deepEqual(f.ensenados, [])

  const { g, ensenados, proyecto, acabar } = banco('bien')
  await g.exportar(MJCF)
  await acabar()
  const fuera = join(proyecto, '..', 'fuera')
  mkdirSync(fuera)
  const fichero = join(proyecto, 'exportado', 'banco_mjcf', 'exportado.json')
  renameSync(fichero, join(fuera, 'exportado.json'))
  symlinkSync(join(fuera, 'exportado.json'), fichero)
  assert.equal(codigo(await g.ensenar()), 'no_esta', 'el fichero')
  rmSync(fichero)
  renameSync(join(fuera, 'exportado.json'), fichero)
  assert.equal((await g.ensenar()).ok, true)
  renameSync(join(proyecto, 'exportado'), join(fuera, 'exportado'))
  symlinkSync(join(fuera, 'exportado'), join(proyecto, 'exportado'))
  assert.equal(codigo(await g.ensenar()), 'no_esta', 'exportado/')
  assert.equal(ensenados.length, 1)

  // Al lado de `exportado/` y con su mismo principio tampoco es dentro.
  const o = banco('bien')
  await o.g.exportar(MJCF)
  await o.acabar()
  renameSync(join(o.proyecto, 'exportado', 'banco_mjcf'), join(o.proyecto, 'exportado_viejo'))
  symlinkSync(join(o.proyecto, 'exportado_viejo'), join(o.proyecto, 'exportado', 'banco_mjcf'))
  assert.equal(codigo(await o.g.ensenar()), 'no_esta', 'exportado_viejo')
  assert.deepEqual(o.ensenados, [])
})

test('parar lo para entero, también lo que hubiera lanzado él, y no es un fallo; si no hace caso, se le mata', async () => {
  for (const como of ['lenta', 'sorda']) {
    const { g, apuntado } = banco(como)
    await g.exportar(MJCF)
    await hasta(() => apuntado().some((a) => a.nieto) && g.ahora().estado?.fase === 'mallando', 'que esté en ello')
    const dos = Promise.all([g.cancelar(), g.cancelar()])
    assert.notEqual(g.ahora().estado, null, como)
    await dos
    assert.deepEqual(g.ahora(), NADA, como)
    for (const a of apuntado()) await hasta(() => !vivo(a.nieto ?? a.pid), `${como}: nada vivo`)
  }
})

test('parar cuando ya está guardando: si acaba bien, está hecho, con su carpeta y la que ha apartado; al cambiar de proyecto o cerrar, se olvida', async () => {
  const env = { PEGA_APARTADA: '"banco_mjcf_1"' }
  const b = banco('guardando', env)
  await b.g.exportar(MJCF)
  await hasta(() => b.g.ahora().estado?.fase === 'guardando', 'que guarde')
  await Promise.all([b.g.cancelar(), b.g.cancelar()])
  assert.deepEqual([b.g.ahora().estado, b.g.ahora().fallo, b.g.ahora().hecho?.carpeta, b.g.ahora().hecho?.apartada], [null, null, 'exportado/banco_mjcf', 'exportado/banco_mjcf_1'])
  assert.deepEqual(b.vistos.at(-1), b.g.ahora())
  assert.deepEqual(await b.g.ensenar(), { ok: true })
  assert.deepEqual(await b.g.exportar(MJCF), { ok: true }, 'y se puede volver a exportar')
  await b.g.parar()

  for (const antes of [false, true]) {
    const c = banco('guardando', env)
    await c.g.exportar(MJCF)
    await hasta(() => c.g.ahora().estado?.fase === 'guardando', 'que guarde')
    const parada = antes ? c.g.cancelar() : null
    await c.g.parar()
    await parada
    await new Promise((r) => setTimeout(r, 200))
    assert.deepEqual([c.g.ahora(), c.vistos.at(-1)], [NADA, NADA], antes ? 'con «Parar» pulsado antes' : 'sin «Parar»')
    assert.equal(c.vistos.some((v) => v.hecho), false)
  }
})

test('parar cuando el programa ya ha acabado y se está leyendo lo que ha dejado: está hecho', async () => {
  const { g } = banco('bien')
  await g.exportar(MJCF)
  while (g.hayVivos()) await new Promise((r) => setImmediate(r))
  await g.cancelar()
  assert.equal(g.ahora().hecho?.carpeta, 'exportado/banco_mjcf')
})

test('cambiar de proyecto mientras se lee lo que ha dejado, o mientras se va a enseñar: se olvida, y no se enseña', async () => {
  const { g, vistos } = banco('bien')
  await g.exportar(MJCF)
  while ((g as unknown as { hijo: unknown }).hijo) await new Promise((r) => setImmediate(r))
  assert.ok(g.ahora().estado, 'aún se está leyendo')
  await g.parar()
  await new Promise((r) => setTimeout(r, 200))
  assert.deepEqual([g.ahora(), vistos.some((v) => v.hecho)], [NADA, false])

  const b = banco('bien')
  await b.g.exportar(MJCF)
  await b.acabar()
  const [r] = await Promise.all([b.g.ensenar(), b.g.parar()])
  assert.deepEqual([codigo(r), b.ensenados], ['no_esta', []])
})

test('al parar se le dan 5 s para recoger lo suyo antes de matarlo, también al cerrar', async () => {
  await Promise.all((['cancelar', 'parar'] as const).map(async (como) => {
    const b = banco('perezosa')
    const g = new Exportador({ ...b.g.d, plazoParar: undefined })
    await g.exportar(MJCF)
    const suyo = join(b.proyecto, 'exportado', '.talos-exportar-1')
    await hasta(() => existsSync(suyo), 'que esté en ello')
    await hasta(() => g.ahora().estado?.fase === 'mallando', 'que atienda a la señal')
    await g[como]()
    assert.equal(existsSync(suyo), false, como)
    assert.deepEqual(g.ahora(), NADA)
  }))
})

test('lo que el programa deje vivo al acabar se mata, y lo exportado cuenta como hecho', async () => {
  const { g, apuntado, acabar } = banco('deja')
  await g.exportar(MJCF)
  await acabar()
  assert.equal(g.ahora().hecho?.carpeta, 'exportado/banco_mjcf')
  const { nieto } = apuntado().find((a) => a.nieto)!
  await hasta(() => !vivo(nieto!), 'nada vivo')
})

test('«Parar» acaba aunque algo que se soltó del programa tenga cogida su salida', { timeout: 30_000 }, async (t) => {
  const { g, apuntado } = banco('suelta')
  await g.exportar(MJCF)
  await hasta(() => apuntado().some((a) => a.nieto) && !g.hayVivos(), 'que salga')
  t.after(() => process.kill(apuntado().find((a) => a.nieto)!.nieto!, 'SIGKILL'))
  await g.cancelar()
  assert.deepEqual(g.ahora(), NADA)
  assert.deepEqual(await g.exportar({ ...MJCF, conjunto: 'otro' }), { ok: false, codigo: 'peticion_mala', texto: 'Eso ya no está en el proyecto abierto.' }, 'y no se queda ocupado')
})

test('una a la vez: otra petición, ocupado, también si llegan juntas', async () => {
  const { g, hechas } = banco('lenta')
  const [a, b] = await Promise.all([g.exportar(MJCF), g.exportar(MJCF)])
  assert.deepEqual(a, { ok: true })
  assert.deepEqual(b, { ok: false, codigo: 'ocupado', texto: 'Se está exportando otro: espera a que acabe o páralo.' })
  assert.equal(codigo(await g.exportar({ ...MJCF, cargas: false })), 'ocupado')
  await hasta(() => hechas().length > 0, 'que arranque')
  await g.parar()
  assert.equal(hechas().length, 1)
})

test('conjuntos inventados, rutas y formas raras no llegan al programa', async () => {
  const { g, hechas, x } = banco('bien')
  for (const p of [
    null, 'banco', [], {}, { ...MJCF, conjunto: 'otro' }, { ...MJCF, conjunto: '../otro' }, { ...MJCF, conjunto: '--sin-cargas' }, { ...MJCF, conjunto: 3 }, { ...MJCF, conjunto: '__proto__' },
    { ...MJCF, formato: 'urdf' }, { ...MJCF, formato: '--proyecto' }, { ...MJCF, formato: null }, { conjunto: 'banco', formato: 'mjcf' }, { ...MJCF, cargas: 'no' },
  ]) assert.equal(codigo(await g.exportar(p)), 'peticion_mala', JSON.stringify(p))
  x.proyecto = null
  assert.equal(codigo(await g.exportar(MJCF)), 'sin_proyecto')
  assert.deepEqual(hechas(), [])
  assert.deepEqual(g.ahora(), NADA)
})

test('al cambiar de proyecto: lo que se comprobaba no arranca, lo exportado y lo que falló se olvidan, y una página de antes no pide en el nuevo', async () => {
  const c = banco('bien')
  const p = c.g.exportar(MJCF)
  c.x.proyecto = '/otro'
  assert.equal(codigo(await p), 'sin_proyecto')
  assert.deepEqual([c.hechas(), c.g.ahora()], [[], NADA])

  const parada = banco('bien')
  const q = parada.g.exportar(MJCF)
  await parada.g.parar()
  assert.equal((await q).ok, false)
  assert.deepEqual([parada.hechas(), parada.g.ahora()], [[], NADA])

  for (const como of ['bien', 'falla']) {
    const b = banco(como)
    const deAntes = b.g.turno
    assert.equal((await b.g.exportar(MJCF, deAntes)).ok, true)
    await b.acabar()
    assert.ok(b.g.ahora().hecho ?? b.g.ahora().fallo)
    await b.g.parar()
    assert.deepEqual([b.g.ahora(), b.vistos.at(-1)], [NADA, NADA])
    assert.equal(codigo(await b.g.ensenar()), 'no_esta')
    assert.equal(codigo(await b.g.exportar(MJCF, deAntes)), 'sin_proyecto')
    assert.equal(codigo(await b.g.exportar(MJCF, null)), 'sin_proyecto')
    assert.equal(b.hechas().length, 1)
  }
})

test('al cerrar no queda nada vivo, tampoco el que se preguntaba qué se puede', async () => {
  const b = banco('muda')
  void b.g.quePuede()
  await hasta(() => b.apuntado().length > 0, 'que arranque')
  assert.equal(b.g.hayVivos(), true)
  await b.g.parar()
  assert.equal(b.g.hayVivos(), false)
  assert.equal(vivo(b.apuntado()[0]!.pid), false)
})
