import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readdirSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import {
  anadirReciente, buscarReciente, cargarRecientes, comprobarEstado, comprobarProyecto, estadoPorConvencion, guardarRecientes,
  idDeReciente, leerRecientes, MAX_RECIENTES, mirarCarpeta,
} from '../../electron/proyectos.ts'
import { comprobarPedido } from '../../electron/comprobacion.ts'

function carpetas(): { base: string; proyecto: string; estado: string } {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'talos-proyectos-')))
  const proyecto = join(base, 'project')
  const estado = join(base, 'state')
  mkdirSync(proyecto)
  mkdirSync(join(estado, 'jobs'), { recursive: true })
  writeFileSync(join(proyecto, 'pata.json'), JSON.stringify({ format: 'talos-assembly/1', parts: [] }))
  return { base, proyecto, estado }
}

test('proyecto: vale una carpeta con algún conjunto de TALOS en su raíz; lo demás se dice en llano', () => {
  const { base, proyecto } = carpetas()
  try {
    assert.deepEqual(comprobarProyecto(proyecto), { ok: true, carpeta: proyecto })
    // por un enlace también vale, y se guarda la carpeta de verdad
    symlinkSync(proyecto, join(base, 'enlace'))
    assert.deepEqual(comprobarProyecto(join(base, 'enlace')), { ok: true, carpeta: proyecto })
    // Uno empezado con un encargo aún no tiene conjunto: lo dice su hoja de proyecto, con sus etapas.
    const empezado = join(base, 'empezado')
    mkdirSync(join(empezado, 'stages'), { recursive: true })
    assert.match((comprobarProyecto(empezado) as { texto: string }).texto, /Encargo nuevo/)
    writeFileSync(join(empezado, 'PROJECT.md'), '# Proyecto')
    assert.deepEqual(comprobarProyecto(empezado), { ok: true, carpeta: empezado })
    // One made before the names in English is not «not a project»: it has to be converted.
    const conConjunto = join(base, 'de-antes')
    mkdirSync(conConjunto)
    writeFileSync(join(conConjunto, 'pata.json'), '{"formato": "talos-conjunto/1", "piezas": []}') // old names
    const conHoja = join(base, 'de-antes-sin-conjunto')
    mkdirSync(join(conHoja, 'etapas'), { recursive: true }) // old names
    writeFileSync(join(conHoja, 'PROYECTO.md'), '# Proyecto') // old names
    for (const f of [conConjunto, conHoja]) assert.match((comprobarProyecto(f) as { texto: string }).texto, /versión anterior .* Hay que convertirlo/)
    const vacia = join(base, 'vacia')
    mkdirSync(vacia)
    writeFileSync(join(vacia, 'otro.json'), JSON.stringify({ format: 'talos-receipt/1' }))
    writeFileSync(join(vacia, 'roto.json'), '{')
    mkdirSync(join(vacia, 'sub.json'))
    for (const [ruta, dice] of [
      [vacia, /ningún conjunto/],
      [join(base, 'no-existe'), /no existe/],
      [join(proyecto, 'pata.json'), /no es una carpeta/],
      ['', /no existe/],
      ['relativa/proyecto', /no existe|absoluta/],
    ] as const) {
      const r = comprobarProyecto(ruta)
      assert.equal(r.ok, false, ruta)
      if (!r.ok) assert.match(r.texto, dice, ruta)
    }
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})

test('estado: carpeta con jobs/ y fuera del proyecto; por convención, «status» junto al proyecto', () => {
  const { base, proyecto, estado } = carpetas()
  try {
    assert.deepEqual(comprobarEstado(estado, proyecto), { ok: true, carpeta: estado })
    assert.equal(estadoPorConvencion(proyecto), estado)
    const sinTrabajos = join(base, 'otro')
    mkdirSync(sinTrabajos)
    const r1 = comprobarEstado(sinTrabajos, proyecto)
    assert.equal(r1.ok, false)
    if (!r1.ok) assert.match(r1.texto, /jobs/)
    mkdirSync(join(proyecto, 'est', 'jobs'), { recursive: true })
    const r2 = comprobarEstado(join(proyecto, 'est'), proyecto)
    assert.equal(r2.ok, false)
    if (!r2.ok) assert.match(r2.texto, /dentro/)
    // sin «estado» al lado (o sin jobs/), ninguno
    rmSync(join(estado, 'jobs'), { recursive: true })
    assert.equal(estadoPorConvencion(proyecto), null)
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})

test('recientes: el último arriba, sin repetir proyecto, como mucho los que caben; ids que solo da el proceso principal', () => {
  let l = anadirReciente([], '/a/project', '/a/status', '2026-12-05T10:00:00Z')
  l = anadirReciente(l, '/b/project', null, '2026-12-05T10:01:00Z')
  l = anadirReciente(l, '/a/project', null, '2026-12-05T10:02:00Z')
  assert.deepEqual(l.map((r) => [r.proyecto, r.estado]), [['/a/project', null], ['/b/project', null]])
  assert.match(l[0]!.id, /^[0-9a-f]{16}$/)
  assert.equal(l[0]!.id, idDeReciente('/a/project', null))
  assert.notEqual(idDeReciente('/a/project', null), idDeReciente('/a/project', '/a/status'))
  for (let i = 0; i < 20; i++) l = anadirReciente(l, `/p${i}`, null, '2026-12-05T11:00:00Z')
  assert.equal(l.length, MAX_RECIENTES)
  assert.equal(l[0]!.proyecto, '/p19')
  assert.equal(buscarReciente(l, l[2]!.id)?.proyecto, '/p17')
  // Lo que no es un id de la lista no abre nada: tampoco una ruta.
  for (const malo of ['/p17', '', 'x'.repeat(16), null, 3, { id: l[2]!.id }]) assert.equal(buscarReciente(l, malo), null)
})

test('si la carpeta sigue en el disco: una carpeta sí; lo borrado o un fichero, no; la ruta no pasa por ningún intérprete', async () => {
  const { base, proyecto } = carpetas()
  try {
    const fichero = join(base, 'file')
    writeFileSync(fichero, 'x')
    assert.equal(await mirarCarpeta(proyecto, 5000), true)
    assert.equal(await mirarCarpeta(fichero, 5000), false)
    assert.equal(await mirarCarpeta(join(base, 'deleted'), 5000), false)
    const rara = join(base, "a b; touch MARCA $(touch MARCA2) `touch MARCA3` 'ñ\n")
    mkdirSync(rara)
    assert.equal(await mirarCarpeta(rara, 5000), true)
    assert.deepEqual(readdirSync(base).filter((f) => f.startsWith('MARCA')), [])
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})

test('una carpeta en un disco que no contesta: «no contesta» al acabar el plazo (nunca «no está»), sin parar al proceso que pregunta', async () => {
  const { base, proyecto } = carpetas()
  const antes = process.env.PATH
  try {
    // Un `test` que se queda colgado con lo que esté en «colgado», como un stat sobre un disco de red caído.
    const bin = join(base, 'bin')
    mkdirSync(bin)
    writeFileSync(join(bin, 'test'), '#!/bin/sh\ncase "$2" in *colgado*) exec sleep 60;; esac\nexec /usr/bin/test "$@"\n', { mode: 0o755 })
    process.env.PATH = `${bin}:${antes}`
    let salio = false
    const t0 = Date.now()
    // El bucle de eventos sigue: un temporizador de 50 ms llega mientras se espera.
    const tic = new Promise<number>((r) => setTimeout(() => r(Date.now() - t0), 50))
    const visto = mirarCarpeta(join(base, 'colgado', 'project'), 400, () => { salio = true })
    assert.ok((await tic) < 300, 'el temporizador llegó tarde: algo paró el proceso')
    assert.equal(await visto, 'no_contesta')
    const tarde = Date.now() - t0
    assert.ok(tarde >= 390 && tarde < 3000, `${tarde} ms`)
    // Pasado el plazo se mata el que miraba.
    for (let i = 0; i < 50 && !salio; i++) await new Promise((r) => setTimeout(r, 20))
    assert.equal(salio, true)
    // Lo que sí contesta, sigue contestando con el mismo `test`.
    assert.equal(await mirarCarpeta(proyecto, 5000), true)
  } finally {
    process.env.PATH = antes
    rmSync(base, { recursive: true, force: true })
  }
})

test('fichero de recientes: roto o raro, lista vacía (sin romper); entradas raras fuera; se guarda de golpe', () => {
  assert.deepEqual(leerRecientes(null), [])
  assert.deepEqual(leerRecientes('{'), [])
  assert.deepEqual(leerRecientes(JSON.stringify({ format: 'otro/9', recientes: [] })), [])
  const bueno = anadirReciente([], '/a/project', '/a/status', '2026-12-05T10:00:00Z')[0]!
  const texto = JSON.stringify({ formato: 'talos-ventana-recientes/1', recientes: [bueno, { ...bueno, id: 'falso' }, { proyecto: 3 }, null, { ...bueno, proyecto: 'relativa' }] })
  assert.deepEqual(leerRecientes(texto), [bueno])
  const dir = mkdtempSync(join(tmpdir(), 'talos-recientes-'))
  try {
    assert.deepEqual(cargarRecientes(dir), [])
    guardarRecientes(dir, [bueno])
    assert.deepEqual(readdirSync(dir), ['recientes.json'])
    assert.deepEqual(cargarRecientes(dir), [bueno])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('a project from an earlier TALOS comes with its real folder, so that a copy can be converted; one that is not a project does not', () => {
  const base = mkdtempSync(join(tmpdir(), 'talos-earlier-'))
  try {
    const earlier = join(base, 'earlier')
    mkdirSync(join(earlier, 'etapas'), { recursive: true }) // old names
    writeFileSync(join(earlier, 'PROYECTO.md'), '# x\n') // old names
    symlinkSync(earlier, join(base, 'link'))
    const r = comprobarProyecto(join(base, 'link'))
    assert.equal(r.ok, false)
    assert.equal((r as { earlier?: string }).earlier, realpathSync(earlier))
    assert.match((r as { texto: string }).texto, /el tuyo no se toca\. .*resultados.*vistos buenos.*exportado.*repetirlos/)
    mkdirSync(join(base, 'empty'))
    assert.equal('earlier' in comprobarProyecto(join(base, 'empty')), false)
    assert.deepEqual(comprobarPedido({ que: 'proyecto', proyecto: join(base, 'link'), estado: null, convencion: true }), r)
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})
