// «Usar TALOS desde tu agente» (D-247): lo que se copia tiene que valer tal cual en cada programa, también con rutas raras.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { conexionParaFuera, ordenPreparar } from '../../electron/lanzador/conexion-mcp.ts'
import { bloquesParaTuAgente, leerConexion, paraTerminal, type Conexion } from '../../src/dominio/trae-tu-agente.ts'

const RARA: Conexion = { orden: "/home/a b/bin/talos-mcp", args: ['--root', "/home/a b/mi caja d'Ale \"x\" \\ ñ"], env: { TALOS_STATE: '/home/a b/.local/state/talos' }, proyecto: "/home/a b/mi caja d'Ale \"x\" \\ ñ" }

/** Las palabras que `sh` saca de una línea (sin ejecutar nada de ella: solo `printf`). */
function palabras(linea: string): string[] {
  const r = spawnSync('sh', ['-c', `printf '%s\\0' ${linea}`], { encoding: 'utf8' })
  assert.equal(r.status, 0, r.stderr)
  return r.stdout.split('\0').slice(0, -1)
}

test('las órdenes para la terminal llegan enteras a sh, con espacios, comillas y eñes', () => {
  assert.deepEqual(palabras(paraTerminal("a b'c")), ["a b'c"])
  const b = Object.fromEntries(bloquesParaTuAgente(RARA).map((x) => [x.id, x]))
  const cc = palabras(b['claude-code']!.texto.replace(/^claude /, ''))
  assert.deepEqual(cc, ['mcp', 'add', '--env', `TALOS_STATE=${RARA.env.TALOS_STATE}`, '--transport', 'stdio', 'talos', '--', RARA.orden, ...RARA.args])
  const g = palabras(b.generico!.texto.replace(/^TALOS_STATE=/, ''))
  assert.deepEqual(g, [RARA.env.TALOS_STATE, RARA.orden, ...RARA.args])
  const codex = /codex mcp add (.*)$/.exec(b.codex!.donde)![1]!
  assert.deepEqual(palabras(codex), ['talos', '--env', `TALOS_STATE=${RARA.env.TALOS_STATE}`, '--', RARA.orden, ...RARA.args])
})

test('los bloques JSON se leen y dicen lo mismo; Grok Build con type stdio', () => {
  const b = Object.fromEntries(bloquesParaTuAgente(RARA).map((x) => [x.id, x]))
  for (const id of ['claude-desktop', 'cursor'] as const) {
    const s = JSON.parse(b[id]!.texto).mcpServers.talos
    assert.equal(s.command, RARA.orden)
    assert.deepEqual(s.args, RARA.args)
    assert.deepEqual(s.env, RARA.env)
  }
  assert.equal(JSON.parse(b.cursor!.texto).mcpServers.talos.type, 'stdio')
  assert.equal(JSON.parse(b['claude-desktop']!.texto).mcpServers.talos.type, undefined)
  // Sin variables, sin «env».
  const sin = bloquesParaTuAgente({ ...RARA, env: {} })
  assert.equal(JSON.parse(sin.find((x) => x.id === 'cursor')!.texto).mcpServers.talos.env, undefined)
  assert.ok(!sin.find((x) => x.id === 'codex')!.texto.includes('.env]'))
  assert.ok(!sin.find((x) => x.id === 'hermes')!.texto.includes('env:'))
})

/** Un Python con lector de TOML (`tomllib`, desde 3.11). */
const PY_TOML = ['python3', 'python3.13', 'python3.12', 'python3.11'].find((p) => spawnSync(p, ['-c', 'import tomllib'], { stdio: 'ignore' }).status === 0) ?? null

test('TOML de Codex y YAML de Hermes: el TOML lo lee Python (tomllib); el YAML lleva sus cadenas en forma JSON', { skip: PY_TOML === null ? 'no hay ningún Python con tomllib (3.11 o más) en este equipo' : false }, () => {
  const b = Object.fromEntries(bloquesParaTuAgente(RARA).map((x) => [x.id, x]))
  const py = spawnSync(PY_TOML!, ['-c', 'import sys, tomllib, json; print(json.dumps(tomllib.loads(sys.stdin.read())))'], { input: b.codex!.texto, encoding: 'utf8' })
  assert.equal(py.status, 0, py.stderr)
  assert.deepEqual(JSON.parse(py.stdout), { mcp_servers: { talos: { command: RARA.orden, args: RARA.args, env: RARA.env } } })
  const lineas = b.hermes!.texto.split('\n')
  assert.deepEqual(lineas.slice(0, 2), ['mcp_servers:', '  talos:'])
  assert.equal(JSON.parse(lineas[2]!.replace(/^ {4}command: /, '')), RARA.orden)
  assert.deepEqual(JSON.parse(lineas[3]!.replace(/^ {4}args: /, '')), RARA.args)
  assert.equal(lineas[4], '    env:')
  assert.equal(JSON.parse(lineas[5]!.replace(/^ {6}TALOS_STATE: /, '')), RARA.env.TALOS_STATE)
  // Cada bloque dice de qué documentación sale.
  for (const x of bloquesParaTuAgente(RARA)) assert.match(x.fuente, /^https:\/\//)
})

test('lo que contesta la aplicación se mira campo a campo', () => {
  assert.deepEqual(leerConexion(RARA), RARA)
  for (const malo of [null, {}, { ...RARA, orden: 'talos-mcp' }, { ...RARA, args: ['a\nb'] }, { ...RARA, env: { 'mal nombre': 'x' } }, { ...RARA, env: { A: 3 } }, { ...RARA, proyecto: 'relativo' }]) {
    assert.equal(leerConexion(malo), null, JSON.stringify(malo))
  }
})

test('la conexión: sin proyecto no hay; empaquetada, la copia de preparar (no la del AppImage); sin empaquetar, la del repo con sus ejecutores', () => {
  const raiz = mkdtempSync(join(tmpdir(), 'conexion-mcp-'))
  try {
    const repo = join(raiz, 'repo-talos-mcp')
    writeFileSync(repo, '#!/bin/sh\n')
    chmodSync(repo, 0o755)
    const base = { talosMcp: repo, ejecutores: '/r/executors.json', empaquetada: false, env: {}, home: join(raiz, 'home'), proyecto: '/p', estado: '/e', preparar: "'/x/TALOS.AppImage' setup" }
    assert.deepEqual(conexionParaFuera({ ...base, proyecto: null }), { error: { codigo: 'no_existe', texto: 'Abre un proyecto: la configuración es para el proyecto abierto (su carpeta va en --root).' } })
    assert.deepEqual(conexionParaFuera(base), { ok: { orden: repo, args: ['--executors', '/r/executors.json', '--root', '/p'], env: { TALOS_STATE: '/e' }, proyecto: '/p' } })
    const sinEstado = conexionParaFuera({ ...base, estado: null, ejecutores: null })
    assert.ok('ok' in sinEstado && sinEstado.ok.args.join(' ') === '--root /p' && Object.keys(sinEstado.ok.env).length === 0)
    const sinPreparar = conexionParaFuera({ ...base, empaquetada: true })
    assert.ok('error' in sinPreparar && sinPreparar.error.codigo === 'sin_talos' && sinPreparar.error.texto.includes("'/x/TALOS.AppImage' setup"))
    const bin = join(raiz, 'home', '.local', 'share', 'talos', 'bin')
    mkdirSync(bin, { recursive: true })
    writeFileSync(join(bin, 'talos-mcp'), '#!/bin/sh\n')
    chmodSync(join(bin, 'talos-mcp'), 0o755)
    const pack = conexionParaFuera({ ...base, empaquetada: true })
    assert.deepEqual(pack, { ok: { orden: join(bin, 'talos-mcp'), args: ['--root', '/p'], env: { TALOS_STATE: '/e' }, proyecto: '/p' } })
    const otra = conexionParaFuera({ ...base, empaquetada: true, env: { TALOS_DATA: join(raiz, 'otra') } })
    assert.ok('error' in otra, 'TALOS_DATA manda, como en preparar')
    // With another data folder, `talos-mcp` finds what `talos setup` left only if it is told: the other agent does not have the app's variables.
    const other = join(raiz, 'otra', 'bin')
    mkdirSync(other, { recursive: true })
    writeFileSync(join(other, 'talos-mcp'), '#!/bin/sh\n')
    chmodSync(join(other, 'talos-mcp'), 0o755)
    const moved = conexionParaFuera({ ...base, empaquetada: true, env: { TALOS_DATA: join(raiz, 'otra') } })
    assert.deepEqual(moved, { ok: { orden: join(other, 'talos-mcp'), args: ['--root', '/p'], env: { TALOS_STATE: '/e', TALOS_DATA: join(raiz, 'otra') }, proyecto: '/p' } })
  } finally {
    rmSync(raiz, { recursive: true, force: true })
  }
})

test('H9: la orden de preparar con el AppImage va escapada para sh, se llame como se llame', () => {
  const dir = mkdtempSync(join(tmpdir(), 'preparar-orden-'))
  try {
    assert.equal(ordenPreparar(undefined), 'talos setup')
    // Tried on a clean Ubuntu, coming from 0.2.0: `talos` was that of 0.2.0, first on the PATH, and it said that all was set up.
    assert.equal(ordenPreparar(undefined, '/opt/TALOS/talos'), '/usr/bin/talos setup')
    assert.equal(ordenPreparar('/x/TALOS.AppImage', '/tmp/.mount_TALOS/talos'), '/x/TALOS.AppImage setup')
    for (const nombre of ["TALOS de Ale's.AppImage", "x'$(touch HECHO)'.AppImage", 'normal.AppImage', 'con "comillas" y $HOME.AppImage']) {
      const appimage = join(dir, nombre)
      const orden = ordenPreparar(appimage)
      // sh la lee como dos palabras: la ruta tal cual y «preparar»; y no ejecuta nada de dentro.
      const r = spawnSync('sh', ['-c', `set -- ${orden}; printf '%s\\n' "$#" "$1" "$2"`], { cwd: dir, encoding: 'utf8' })
      assert.equal(r.status, 0, nombre)
      assert.deepEqual(r.stdout.split('\n').slice(0, 3), ['2', appimage, 'setup'], nombre)
    }
    assert.ok(!spawnSync('ls', [dir], { encoding: 'utf8' }).stdout.includes('HECHO'), 'no se ha ejecutado lo de dentro')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

/** Un Python con PyYAML (el lector de YAML de Hermes es de Python: que use PyYAML, sin verificar). */
const PY_YAML = ['python3', 'python3.13', 'python3.12', 'python3.11'].find((p) => spawnSync(p, ['-c', 'import yaml'], { stdio: 'ignore' }).status === 0) ?? null

test('H10: el bloque de Hermes con caracteres que YAML no admite tal cual (C1, NEL, separadores de Unicode) lo lee PyYAML exacto', { skip: PY_YAML === null ? 'no hay PyYAML en este equipo' : false }, () => {
  const rara: Conexion = { orden: '/opt/ta\u0085los/\u0080talos-mcp', args: ['--root', '/p/\u009bpieza\u2028 \u2029x\ufeff', '--executors', '/e/\u0090.json'], env: { TALOS_STATE: '/e/\u009fest\u0085ado' }, proyecto: '/p/\u009bpieza' }
  const hermes = bloquesParaTuAgente(rara).find((x) => x.id === 'hermes')!.texto
  const py = spawnSync(PY_YAML!, ['-c', 'import sys, yaml, json; print(json.dumps(yaml.safe_load(sys.stdin.read())))'], { input: hermes, encoding: 'utf8' })
  assert.equal(py.status, 0, py.stderr)
  assert.deepEqual(JSON.parse(py.stdout), { mcp_servers: { talos: { command: rara.orden, args: rara.args, env: rara.env } } })
})
