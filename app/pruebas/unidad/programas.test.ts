// De dónde salen los programas de TALOS (encargo U5d, punto 6): un solo sitio, en desarrollo del repo y empaquetada de sus
// recursos, con los nombres que pone el instalador.
import assert from 'node:assert/strict'
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import { buscarProgramas, conDelante, dataFolderVariable, estadoDeSerie } from '../../electron/programas.ts'

function montar(t: TestContext) {
  const raiz = mkdtempSync(join(tmpdir(), 'programas-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const poner = (r: string, modo = 0o755) => {
    mkdirSync(dirname(join(raiz, r)), { recursive: true })
    writeFileSync(join(raiz, r), '')
    chmodSync(join(raiz, r), modo)
    return join(raiz, r)
  }
  const en = { home: join(raiz, 'casa'), recursos: join(raiz, 'resources'), repo: join(raiz, 'repo') }
  return { raiz, poner, en }
}

test('empaquetada: todo sale de sus recursos, y las variables no lo cambian; sin recursos, nada', (t) => {
  const { raiz, poner, en } = montar(t)
  const otro = poner('otro/talos-mcp')
  const env = { TALOS_MCP_BIN: otro, TALOS_BIN: otro, TALOS_SKILL: otro, TALOS_EXECUTORS: otro }
  const q = { env, empaquetada: true, ...en }
  assert.deepEqual(buscarProgramas(q), { talos: null, talosMcp: null, habilidad: null, ejecutores: null, python: null, trabajadores: null, path: [] })
  const talos = poner('resources/talos')
  const mcp = poner('resources/talos-mcp')
  const habilidad = poner('resources/skill/SKILL.md', 0o644)
  poner('resources/workers/talos_trabajadores/__init__.py', 0o644)
  // El Python llega con «talos setup»: hasta entonces no hay generador.
  assert.deepEqual(buscarProgramas(q), { talos, talosMcp: mcp, habilidad, ejecutores: null, python: null, trabajadores: null, path: [en.recursos] })
  // The `installed.json` is the example of the contracts, not one written here: `talos setup` is checked against that same file
  // (core/talos/tests/instalar.rs, `installed_json_is_the_one_of_the_contracts`).
  const example = JSON.parse(readFileSync(new URL('../../../contracts/examples/installed.json', import.meta.url), 'utf8')) as Record<string, string>
  const datos = 'casa/.local/share/talos'
  const py = poner(`${datos}/python/${example.environment}/python/bin/python3.10`)
  poner(`${datos}/program/${example.package}/workers/correr.py`, 0o644)
  const instalado = join(raiz, datos, 'installed.json')
  writeFileSync(instalado, JSON.stringify(example))
  assert.deepEqual([buscarProgramas(q).python, buscarProgramas(q).trabajadores], [py, join(raiz, datos, 'program', example.package!, 'workers')])
  // Un id que no es un nombre de carpeta no sale de la de datos.
  writeFileSync(instalado, JSON.stringify({ ...example, package: '../x' }))
  assert.equal(buscarProgramas(q).python, null)
  assert.equal(buscarProgramas({ ...q, recursos: '' }).talosMcp, null)
})

test('sin empaquetar: lo compilado en el repo, con su .venv y sus ejecutores; los recursos no cuentan', (t) => {
  const { poner, en } = montar(t)
  poner('resources/talos-mcp')
  const q = { env: {}, empaquetada: false, ...en }
  assert.equal(buscarProgramas(q).talosMcp, null)
  const deDebug = poner('repo/core/target/debug/talos-mcp')
  const talosDeDebug = poner('repo/core/target/debug/talos')
  assert.deepEqual([buscarProgramas(q).talosMcp, buscarProgramas(q).talos], [deDebug, talosDeDebug])
  const mcp = poner('repo/core/target/release/talos-mcp')
  const talos = poner('repo/core/target/release/talos')
  const py = poner('repo/.venv/bin/python')
  const ejecutores = poner('repo/workers/ejecutores.ejemplo.json', 0o644)
  const habilidad = poner('repo/skill/SKILL.md', 0o644)
  assert.deepEqual(buscarProgramas(q), {
    talos, talosMcp: mcp, habilidad, ejecutores, python: py, trabajadores: join(en.repo, 'workers'), path: [dirname(talos), dirname(py)],
  })
})

test('sin empaquetar: una variable puesta manda, y si lo que nombra no vale no se coge otro; `talos` es el de al lado de su talos-mcp', (t) => {
  const { poner, en } = montar(t)
  const delRepo = poner('repo/core/target/debug/talos')
  poner('repo/core/target/debug/talos-mcp')
  const mcp = poner('suyo/talos-mcp')
  const con = (env: Record<string, string>) => buscarProgramas({ env, empaquetada: false, ...en })
  assert.deepEqual([con({ TALOS_MCP_BIN: mcp }).talosMcp, con({ TALOS_MCP_BIN: mcp }).talos], [mcp, delRepo])
  const talos = poner('suyo/talos')
  assert.equal(con({ TALOS_MCP_BIN: mcp }).talos, talos)
  for (const malo of ['', 'talos-mcp', join(en.repo, 'no-esta')]) assert.equal(con({ TALOS_MCP_BIN: malo }).talosMcp, null, malo)
  assert.equal(con({ TALOS_PYTHON: 'python3' }).python, null, 'una ruta que no es entera no se busca en el PATH')
})

test('los nombres de la habilidad y los ejecutores son los que hay en el repo', () => {
  const repo = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
  const p = buscarProgramas({ env: {}, home: '/no', empaquetada: false, recursos: '', repo })
  assert.deepEqual([p.habilidad, p.ejecutores], [join(repo, 'skill', 'SKILL.md'), join(repo, 'workers', 'ejecutores.ejemplo.json')])
})

test('the data folder is passed on only when it is the one that the app uses: a whole path in TALOS_DATA', () => {
  assert.deepEqual(dataFolderVariable({ TALOS_DATA: '/d', XDG_DATA_HOME: '/x' }), { TALOS_DATA: '/d' })
  for (const env of [{}, { TALOS_DATA: '' }, { TALOS_DATA: 'relative' }, { XDG_DATA_HOME: '/x' }]) assert.deepEqual(dataFolderVariable(env), {}, JSON.stringify(env))
})

test('la carpeta de estado de serie es la misma que usa `talos` (core/talos-nucleo/src/rutas.rs)', () => {
  assert.equal(estadoDeSerie({}, '/casa'), '/casa/.local/state/talos')
  assert.equal(estadoDeSerie({ XDG_STATE_HOME: '/x' }, '/casa'), '/x/talos')
  assert.equal(estadoDeSerie({ XDG_STATE_HOME: 'relativa' }, '/casa'), '/casa/.local/state/talos')
  assert.equal(estadoDeSerie({ TALOS_STATE: '/e', XDG_STATE_HOME: '/x' }, '/casa'), '/e')
  assert.equal(conDelante(['/a'], '/b:/c'), '/a:/b:/c')
  assert.equal(conDelante(['/a'], undefined), '/a')
})
