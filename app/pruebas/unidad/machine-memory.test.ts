// `equipo.memoria`: how much memory this computer has, read from `nvidia-smi` (a fake one here) and from the files of the AMD
// driver. What cannot be known is null, never «there is none».
import assert from 'node:assert/strict'
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { totalmem, tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { type TestContext } from 'node:test'
import { machineMemory, MAX_CARDS, MAX_NAME, readNvidiaSmi } from '../../electron/lanzador/machine-memory.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import { validarPeticion } from '../../electron/lanzador/validar.ts'

const MIB = 1024 * 1024

function folder(t: TestContext): string {
  const dir = mkdtempSync(join(tmpdir(), 'talos-memory-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  return dir
}

/** A fake `nvidia-smi` in its own folder; returns that folder, to be used as PATH. It appends its arguments to `calls`. */
function fakeSmi(dir: string, body: string): string {
  const bin = join(dir, 'bin')
  mkdirSync(bin, { recursive: true })
  const file = join(bin, 'nvidia-smi')
  writeFileSync(file, `#!/bin/sh\necho "$@" >> '${join(dir, 'calls')}'\n${body}\n`)
  chmodSync(file, 0o755)
  return bin
}

/** The AMD driver's files for the cards given (bytes as written; undefined, a card without that file). */
function fakeDrm(dir: string, cards: Record<string, string | undefined>, names: Record<string, string> = {}): string {
  const drm = join(dir, 'drm')
  mkdirSync(drm)
  for (const [card, vram] of Object.entries(cards)) {
    mkdirSync(join(drm, card, 'device'), { recursive: true })
    if (vram !== undefined) writeFileSync(join(drm, card, 'device', 'mem_info_vram_total'), vram)
    if (names[card] !== undefined) writeFileSync(join(drm, card, 'device', 'product_name'), names[card]!)
  }
  return drm
}
const nothing = (dir: string) => join(dir, 'not-there')

test('one NVIDIA card: its name and its memory in bytes, asked with exactly those arguments, and the main memory', async (t) => {
  const dir = folder(t)
  const PATH = fakeSmi(dir, "echo 'NVIDIA GeForce RTX 3070 Ti Laptop GPU, 8192'")
  const m = await machineMemory({ PATH, drm: nothing(dir) })
  assert.deepEqual(m, { ram_bytes: totalmem(), graficas: [{ nombre: 'NVIDIA GeForce RTX 3070 Ti Laptop GPU', memoria_bytes: 8192 * MIB }] })
  assert.equal(readFileSync(join(dir, 'calls'), 'utf8'), '--query-gpu=name,memory.total --format=csv,noheader,nounits\n')
})

test('two cards, also when a name has a comma; and none, if the program says so', () => {
  assert.deepEqual(readNvidiaSmi('NVIDIA RTX A6000, 49140\nNVIDIA B200, rev 2, 183359\n'), [
    { nombre: 'NVIDIA RTX A6000', memoria_bytes: 49140 * MIB }, { nombre: 'NVIDIA B200, rev 2', memoria_bytes: 183359 * MIB },
  ])
  assert.deepEqual(readNvidiaSmi(''), [])
  assert.deepEqual(readNvidiaSmi('No devices were found\n'), [])
})

test('an answer that is not understood is «unknown», not «none»: garbage, a card without its figure, zero, negative, endless', () => {
  // `[N/A]` is what it says where graphics and main memory are the same one.
  for (const bad of ['hello', 'NVIDIA DGX Spark, [N/A]', 'NVIDIA X, 0', 'NVIDIA X, -5', 'NVIDIA X, 1e9', 'NVIDIA X, 99999999999999', ', 8192', 'NVIDIA A, 8192\nNVIDIA B, [Not Supported]', '{"gpus":[]}']) {
    assert.equal(readNvidiaSmi(bad), null, bad)
  }
  assert.equal(readNvidiaSmi(Array.from({ length: MAX_CARDS + 1 }, () => 'NVIDIA X, 8192').join('\n')), null)
})

test('the name of a card comes out clean and short', () => {
  const [card] = readNvidiaSmi(`NVIDIA \u001b[31mRed\u0007\u202e ${'x'.repeat(500)}, 8192`)!
  assert.ok(card!.nombre.length <= MAX_NAME, String(card!.nombre.length))
  assert.doesNotMatch(card!.nombre, /[\p{Cc}\p{Cf}]/u)
  assert.match(card!.nombre, /^NVIDIA/)
})

test('without `nvidia-smi` or AMD files, the graphics memory is unknown (null); the main memory is still said', async (t) => {
  const dir = folder(t)
  for (const PATH of [undefined, '', dir, 'relative/bin']) {
    assert.deepEqual(await machineMemory({ PATH, drm: nothing(dir) }), { ram_bytes: totalmem(), graficas: null })
  }
})

test('a program that fails, answers garbage, answers without end or hangs: unknown, and soon', async (t) => {
  for (const [what, body] of [['fails', "echo 'NVIDIA X, 8192'; exit 9"], ['garbage', "echo 'Segmentation fault'"], ['endless', 'while :; do echo "NVIDIA X, 8192"; done'], ['hangs', 'exec /bin/sleep 60'], ['leaves a child with its output', '/bin/sleep 60 & wait']] as const) {
    const dir = folder(t)
    const started = Date.now()
    const m = await machineMemory({ PATH: fakeSmi(dir, body), drm: nothing(dir), timeoutMs: 400 })
    assert.equal(m.graficas, null, what)
    assert.ok(Date.now() - started < 10_000, what)
  }
})

test('an answer that is far too long is not read to the end, even if it would be understood', async (t) => {
  const dir = folder(t)
  writeFileSync(join(dir, 'answer'), `NVIDIA ${'X'.repeat(100_000)}, 8192\n`)
  assert.equal((await machineMemory({ PATH: fakeSmi(dir, `/bin/cat '${join(dir, 'answer')}'`), drm: nothing(dir) })).graficas, null)
})

test('a program that hangs is stopped with whatever it had started', async (t) => {
  const dir = folder(t)
  const PATH = fakeSmi(dir, `/bin/sleep 60 & echo $! > '${join(dir, 'child')}'; wait`)
  assert.equal((await machineMemory({ PATH, drm: nothing(dir), timeoutMs: 1000 })).graficas, null)
  const child = Number(readFileSync(join(dir, 'child'), 'utf8'))
  assert.ok(child > 1)
  const alive = () => {
    try {
      return process.kill(child, 0)
    } catch {
      return false
    }
  }
  t.after(() => { if (alive()) process.kill(child, 'SIGKILL') })
  for (let i = 0; i < 100 && alive(); i++) await new Promise((ok) => setTimeout(ok, 50))
  assert.equal(alive(), false)
})

test('AMD: the driver’s files, with its name if it gives one; connectors and other drivers’ cards do not count', async (t) => {
  const dir = folder(t)
  const drm = fakeDrm(dir, { card0: '17163091968\n', card1: '536870912', 'card0-DP-1': '999', card2: undefined }, { card0: 'Radeon RX 7800 XT\n' })
  assert.deepEqual((await machineMemory({ PATH: '', drm })).graficas, [{ nombre: 'Radeon RX 7800 XT', memoria_bytes: 17163091968 }, { nombre: 'AMD (card1)', memoria_bytes: 536870912 }])
})

test('AMD: a file that says something else is «unknown»; with an NVIDIA card too, both count, and if one is unknown, all are', async (t) => {
  const bad = folder(t)
  assert.equal((await machineMemory({ PATH: '', drm: fakeDrm(bad, { card0: 'many' }) })).graficas, null)
  const both = folder(t)
  const drm = fakeDrm(both, { card0: '17163091968' })
  assert.deepEqual((await machineMemory({ PATH: fakeSmi(both, "echo 'NVIDIA X, 8192'"), drm })).graficas?.map((g) => g.memoria_bytes), [8192 * MIB, 17163091968])
  // Half the cards would make a model look larger than what there is.
  assert.equal((await machineMemory({ PATH: fakeSmi(both, 'exit 1'), drm })).graficas, null)
})

test('the door: `equipo.memoria` takes nothing from the page', () => {
  assert.deepEqual(validarPeticion({ id: 'a', tipo: 'equipo.memoria' }), { ok: true, peticion: { id: 'a', tipo: 'equipo.memoria' } })
  for (const more of [{ programa: '/bin/sh' }, { PATH: '/tmp' }, { drm: '/tmp' }]) {
    const r = validarPeticion({ id: 'a', tipo: 'equipo.memoria', ...more })
    assert.ok(!r.ok && r.codigo === 'mensaje_no_valido', JSON.stringify(more))
  }
})

test('through the launcher: with the PATH of the app, once per session however many times it is asked', async (t) => {
  const dir = folder(t)
  const PATH = fakeSmi(dir, "echo 'NVIDIA X, 8192'")
  const lz = new Lanzador({
    datos: join(dir, 'data'), home: dir, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} }, aparte: { orden: process.execPath, args: [], env: {} },
    talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: { PATH }, cifrador: null, drm: nothing(dir),
  })
  t.after(() => lz.cerrarTodo())
  const ask = () => lz.pedir({ id: 'm', tipo: 'equipo.memoria' })
  const [a, b] = await Promise.all([ask(), ask()])
  const c = await ask()
  assert.deepEqual(a, { id: 'm', ok: true, dato: { ram_bytes: totalmem(), graficas: [{ nombre: 'NVIDIA X', memoria_bytes: 8192 * MIB }] } })
  assert.deepEqual(b, a)
  assert.deepEqual(c, a)
  assert.equal(readFileSync(join(dir, 'calls'), 'utf8').trim().split('\n').length, 1)
})
