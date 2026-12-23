// Las licencias que van en el paquete salen de lo que lleva dentro, no de una lista a mano, y sin el texto de una no hay
// paquete (paquete/licencias-npm.mjs y paquete/licencias-servicio.mjs).
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { LANZADOR_APPIMAGE_SHA256 } from '../../paquete/configuracion.mjs'
import { deProduccion, paquetesDentro, textosDeLicencia } from '../../paquete/licencias-npm.mjs'

const VENTANA = join(import.meta.dirname, '..', '..')

function enCarpeta(ficheros, hacer) {
  const raiz = mkdtempSync(join(tmpdir(), 'talos-licencias-'))
  try {
    for (const [f, texto] of Object.entries(ficheros)) {
      mkdirSync(dirname(join(raiz, f)), { recursive: true })
      writeFileSync(join(raiz, f), texto)
    }
    return hacer(raiz)
  } finally {
    rmSync(raiz, { recursive: true, force: true })
  }
}

test('de lo que devuelve Vite salen los paquetes de npm de dentro: módulos, letras, los anidados y lo que añade el empaquetador', () => {
  const raiz = '/r/ventana'
  const salidas = [
    { output: [
      { type: 'chunk', moduleIds: ['\0rolldown/runtime.js', `${raiz}/node_modules/react/index.js`, `${raiz}/node_modules/a/node_modules/@x/b/lib/c.js?v=1`, `${raiz}/src/main.tsx`, '\0vite/preload-helper.js'] },
      { type: 'asset', originalFileNames: ['node_modules/@fontsource/letra/files/l.woff2', '../marca/icono.jpeg'] },
    ] },
    [{ output: [{ type: 'chunk', moduleIds: [`${raiz}/node_modules/react/index.js`, `${raiz}/electron/main.ts`] }] }],
  ]
  assert.deepEqual(paquetesDentro(salidas, raiz), {
    'node_modules/@fontsource/letra': ['files/l.woff2'],
    'node_modules/a/node_modules/@x/b': ['lib/c.js'],
    'node_modules/react': ['index.js'],
    'node_modules/rolldown': ['runtime.js'],
    'node_modules/vite': ['preload-helper.js'],
  })
})

test('de cada paquete va su licencia y la que tenga más cerca lo que se usa de él; el que no trae ninguna sale en «faltan»', () => {
  enCarpeta({
    'node_modules/uno/package.json': '{"name":"uno","version":"1.0.0","license":"MIT"}',
    'node_modules/uno/LICENSE': 'licencia de uno',
    'node_modules/uno/letras/LICENSE.txt': 'licencia de las letras',
    'node_modules/uno/otra/LICENSE.txt': 'de algo que no se usa',
    'node_modules/sin/package.json': '{"name":"sin","version":"2.0.0","license":"MIT"}',
    'node_modules/sin/licencias.js': 'no es una licencia',
  }, (raiz) => {
    const { partes, faltan } = textosDeLicencia({ 'node_modules/uno': ['letras/a.woff2'], 'node_modules/sin': ['index.js'], 'node_modules/no-esta': [] }, raiz)
    assert.equal(partes.length, 1)
    assert.match(partes[0], /\nuno 1\.0\.0\n[\s\S]*licencia de uno[\s\S]*licencia de las letras/)
    assert.doesNotMatch(partes[0], /que no se usa/)
    // Aunque su package.json diga MIT: lo que se reparte es el texto, no el campo.
    assert.deepEqual(faltan, ['sin 2.0.0', 'node_modules/no-esta'])
  })
})

test('las dependencias de package.json tienen todas su texto; las de desarrollo no cuentan', () => {
  const carpetas = deProduccion(JSON.parse(readFileSync(join(VENTANA, 'package-lock.json'), 'utf8')))
  for (const n of Object.keys(JSON.parse(readFileSync(join(VENTANA, 'package.json'), 'utf8')).dependencies)) assert.ok(carpetas.includes(`node_modules/${n}`), n)
  assert.ok(!carpetas.includes('node_modules/vite'))
  assert.deepEqual(textosDeLicencia(Object.fromEntries(carpetas.map((c) => [c, []])), VENTANA).faltan, [])
})

test('licencias-npm.mjs sale con 1 y dice cuál si un paquete no trae licencia, y no escribe nada', () => {
  enCarpeta({ 'dentro.json': '{"node_modules/.bin":[]}' }, (raiz) => {
    const r = spawnSync(process.execPath, [join(VENTANA, 'paquete', 'licencias-npm.mjs'), join(raiz, 'dentro.json'), join(raiz, 'salida.txt')], { encoding: 'utf8' })
    assert.equal(r.status, 1, r.stderr)
    assert.match(r.stderr, /it cannot be distributed: node_modules\/\.bin/)
    assert.throws(() => readFileSync(join(raiz, 'salida.txt')))
  })
})

const HAY_CARGO = spawnSync('cargo', ['--version']).status === 0
test('un crate de fuera sin licencia en su paquete, y sin leer en su repositorio, no deja empaquetar: sale con 1 y dice cuál', { skip: HAY_CARGO ? false : 'sin cargo' }, () => {
  const crate = (nombre, mas = '') => `[package]\nname = "${nombre}"\nversion = "1.0.0"\nedition = "2021"\n${mas}`
  enCarpeta({
    'nucleo/Cargo.toml': '[workspace]\nmembers = ["programa"]\nresolver = "2"\n',
    'nucleo/programa/Cargo.toml': crate('programa', '[dependencies]\ncon = { path = "../../con" }\nsin = { path = "../../sin" }\n'),
    'nucleo/programa/src/main.rs': 'fn main() {}\n',
    'con/Cargo.toml': crate('con', '[workspace]\n'), 'con/src/lib.rs': '', 'con/LICENSE': 'licencia de con',
    'sin/Cargo.toml': crate('sin', 'license = "MIT"\n[workspace]\n'), 'sin/src/lib.rs': '',
  }, (raiz) => {
    const nucleo = join(raiz, 'nucleo')
    assert.equal(spawnSync('cargo', ['generate-lockfile', '--offline'], { cwd: nucleo }).status, 0)
    const correr = () => spawnSync(process.execPath, [join(VENTANA, 'paquete', 'licencias-servicio.mjs'), nucleo, join(raiz, 'crates.txt'), 'programa'], { encoding: 'utf8' })
    const r = correr()
    assert.equal(r.status, 1, r.stderr)
    assert.match(r.stderr, /it cannot be distributed.*: sin 1\.0\.0 \(MIT; no repository\)/)
    writeFileSync(join(raiz, 'sin', 'LICENSE'), 'licencia de sin')
    const b = correr()
    assert.equal(b.status, 0, b.stderr)
    assert.match(readFileSync(join(raiz, 'crates.txt'), 'utf8'), /licencia de con[\s\S]*licencia de sin/)
  })
})

test('las licencias del lanzador del AppImage son las del fichero que se reparte: su huella y sus textos, nombrados en su README', () => {
  const dir = join(VENTANA, 'paquete', 'textos-de-licencias', 'lanzador-appimage')
  const leeme = readFileSync(join(dir, 'README.txt'), 'utf8')
  assert.ok(leeme.includes(LANZADOR_APPIMAGE_SHA256))
  const nombrados = [...new Set(leeme.match(/[\w.-]+-(?:LICENSE|COPYRIGHT|LGPL-2\.1)\.txt/g))]
  assert.equal(nombrados.length, 7)
  for (const f of nombrados) assert.ok(readFileSync(join(dir, f), 'utf8').length > 500, f)
  // La LGPL-2.1 entera, tal cual la reparte libfuse 3.15.0 (LGPL2.txt).
  assert.equal(createHash('sha256').update(readFileSync(join(dir, 'libfuse-LGPL-2.1.txt'))).digest('hex'), 'dc626520dcd53a22f727af3ee42c770e56c97a64fe3adb063799d8ab032fe551')
})
