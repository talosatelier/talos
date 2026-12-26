// `empaquetar.sh` por fuera, con programas de mentira delante en el PATH (sin compilar ni descargar nada): qué deja en
// salidas/paquete/ cuando la autocomprobación no pasa. El recorrido de verdad es `bash empaquetar.sh`.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

const VENTANA = join(import.meta.dirname, '..', '..')
const VERSION = (JSON.parse(readFileSync(join(VENTANA, 'package.json'), 'utf8')) as { version: string }).version

/** Un repo de mentira con el empaquetar.sh de verdad; `comprobacion` es lo que hace la autocomprobación (guion de sh). */
function empaquetar(raiz: string, comprobacion: string) {
  const v = join(raiz, 'app')
  const bin = join(raiz, 'bin')
  for (const d of ['app/node_modules/electron-builder', 'core/target/release', 'core/talos-ventana', 'bin']) mkdirSync(join(raiz, d), { recursive: true })
  copyFileSync(join(VENTANA, 'empaquetar.sh'), join(v, 'empaquetar.sh'))
  for (const d of ['app/paquete/textos-de-licencias/lanzador-appimage', 'share/doc/rust']) mkdirSync(join(raiz, d), { recursive: true })
  writeFileSync(join(raiz, 'app/paquete/textos-de-licencias/turbo-colormap-LICENSE.txt'), 'x\n')
  for (const f of ['LICENSE', 'share/doc/rust/COPYRIGHT-library.html', 'app/LICENCIAS.md', 'core/talos-ventana/LICENCIAS.md', 'core/target/release/talos-ventana']) writeFileSync(join(raiz, f), 'x', { mode: 0o755 })
  const node = [
    '#!/bin/sh',
    'case "$*" in',
    `  *"require('electron')"*) echo '${join(bin, 'electron')}' ;;`,
    `  *paquete/construir.mjs*) touch "$2/TALOS-${VERSION}-x86_64.AppImage" "$2/TALOS-${VERSION}-amd64.deb" ;;`,
    `  *paquete/autocomprobacion.mjs*) ls salidas/paquete/*.parcial > '${join(raiz, 'comprobados')}'; printf '%s\\n' "$@" > '${join(raiz, 'self-check-args')}'; ${comprobacion} ;;`,
    `  *) echo ${VERSION} ;;`,
    'esac',
  ].join('\n')
  writeFileSync(join(bin, 'node'), `${node}\n`, { mode: 0o755 })
  for (const p of ['npm', 'cargo', 'python3', 'dpkg-deb', 'electron']) writeFileSync(join(bin, p), '#!/bin/sh\nexit 0\n', { mode: 0o755 })
  writeFileSync(join(bin, 'rustc'), `#!/bin/sh\necho '${raiz}'\n`, { mode: 0o755 })
  const r = spawnSync('bash', [join(v, 'empaquetar.sh')], { encoding: 'utf8', env: { ...process.env, PATH: `${bin}:${process.env.PATH}` } })
  return { codigo: r.status, salida: `${r.stdout}${r.stderr}`, comprobo: existsSync(join(raiz, 'comprobados')), quedan: readdirSync(join(v, 'salidas', 'paquete')).filter((f) => f !== 'obra').sort() }
}

for (const [cuando, comprobacion, codigo] of [
  ['la autocomprobación falla', 'exit 1', 1],
  ['se corta con SIGTERM a media autocomprobación', 'kill -TERM $PPID', 143],
] as const) {
  test(`si ${cuando}, no quedan paquetes .parcial ni con su nombre final, y se dice cuáles se han borrado`, () => {
    const raiz = mkdtempSync(join(tmpdir(), 'talos-empaquetar-'))
    try {
      const r = empaquetar(raiz, comprobacion)
      assert.equal(r.codigo, codigo, r.salida)
      assert.ok(r.comprobo, `no llegó a la autocomprobación: ${r.salida}`)
      assert.deepEqual(r.quedan, [], r.salida)
      for (const f of [`TALOS-${VERSION}-x86_64.AppImage.parcial`, `TALOS-${VERSION}-amd64.deb.parcial`]) assert.ok(r.salida.includes(`deleted ${f}`), r.salida)
    } finally {
      rmSync(raiz, { recursive: true, force: true })
    }
  })
}

test('si todo casa, quedan los dos paquetes con su nombre final', () => {
  const raiz = mkdtempSync(join(tmpdir(), 'talos-empaquetar-'))
  try {
    const r = empaquetar(raiz, 'exit 0')
    assert.equal(r.codigo, 0, r.salida)
    assert.deepEqual(r.quedan, [`TALOS-${VERSION}-amd64.deb`, `TALOS-${VERSION}-x86_64.AppImage`])
  } finally {
    rmSync(raiz, { recursive: true, force: true })
  }
})

test('the self-check takes every option empaquetar.sh gives it', () => {
  const root = mkdtempSync(join(tmpdir(), 'talos-empaquetar-'))
  try {
    const r = empaquetar(root, 'exit 0')
    assert.equal(r.codigo, 0, r.salida)
    // The options as empaquetar.sh writes them, to the real self-check, with packages that are not there: it has to get as far as opening them.
    const args = readFileSync(join(root, 'self-check-args'), 'utf8').trimEnd().split('\n').slice(1).map((a) => (a.endsWith('.parcial') ? join(root, 'not-there', a) : a || 'x'))
    const c = spawnSync(process.execPath, [join(VENTANA, 'paquete', 'autocomprobacion.mjs'), ...args], { encoding: 'utf8', timeout: 60_000 })
    assert.equal(c.status, 1, `${c.stdout}${c.stderr}`)
    assert.match(`${c.stdout}${c.stderr}`, /ENOENT/)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})
