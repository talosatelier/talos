// `empaquetar.sh` por fuera, con programas de mentira delante en el PATH (sin compilar ni descargar nada): qué deja en
// salidas/paquete/ cuando la autocomprobación no pasa. El recorrido de verdad es `bash empaquetar.sh`.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

const VENTANA = join(import.meta.dirname, '..', '..')

/** Un repo de mentira con el empaquetar.sh de verdad; `comprobacion` es lo que hace la autocomprobación (guion de sh). */
function empaquetar(raiz: string, comprobacion: string) {
  const v = join(raiz, 'ventana')
  const bin = join(raiz, 'bin')
  for (const d of ['ventana/node_modules/electron-builder', 'nucleo/target/release', 'nucleo/talos-ventana', 'bin']) mkdirSync(join(raiz, d), { recursive: true })
  copyFileSync(join(VENTANA, 'empaquetar.sh'), join(v, 'empaquetar.sh'))
  for (const d of ['ventana/paquete/textos-de-licencias/lanzador-appimage', 'share/doc/rust']) mkdirSync(join(raiz, d), { recursive: true })
  writeFileSync(join(raiz, 'ventana/paquete/textos-de-licencias/turbo-colormap-LICENSE.txt'), 'x\n')
  for (const f of ['LICENSE', 'share/doc/rust/COPYRIGHT-library.html', 'ventana/LICENCIAS.md', 'nucleo/talos-ventana/LICENCIAS.md', 'nucleo/target/release/talos-ventana']) writeFileSync(join(raiz, f), 'x', { mode: 0o755 })
  const node = [
    '#!/bin/sh',
    'case "$*" in',
    `  *"require('electron')"*) echo '${join(bin, 'electron')}' ;;`,
    '  *paquete/construir.mjs*) touch "$2/TALOS-0.1.0-x86_64.AppImage" "$2/TALOS-0.1.0-amd64.deb" ;;',
    `  *paquete/autocomprobacion.mjs*) ls salidas/paquete/*.parcial > '${join(raiz, 'comprobados')}'; ${comprobacion} ;;`,
    '  *) echo 0.1.0 ;;',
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
      for (const f of ['TALOS-0.1.0-x86_64.AppImage.parcial', 'TALOS-0.1.0-amd64.deb.parcial']) assert.ok(r.salida.includes(`deleted ${f}`), r.salida)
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
    assert.deepEqual(r.quedan, ['TALOS-0.1.0-amd64.deb', 'TALOS-0.1.0-x86_64.AppImage'])
  } finally {
    rmSync(raiz, { recursive: true, force: true })
  }
})
