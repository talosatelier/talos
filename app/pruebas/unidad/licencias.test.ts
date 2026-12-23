import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'
import { licenciasDe } from '../../src/ajustes/licencias.ts'

test('«Acerca de» saca de LICENCIAS.md lo que va dentro de la app (página y Electron), no lo de construir', () => {
  const md = readFileSync(join(import.meta.dirname, '..', '..', 'LICENCIAS.md'), 'utf8')
  const l = licenciasDe(md)
  const nombres = l.map((x) => x.paquete)
  for (const n of ['react', 'react-dom', 'three', 'fluorokit', '@fontsource/jetbrains-mono', 'electron']) assert.ok(nombres.includes(n), n)
  for (const n of ['vite', 'typescript', 'ajv', 'lightningcss (and 12 optional per-platform binaries)']) assert.ok(!nombres.includes(n), n)
  const three = l.find((x) => x.paquete === 'three')!
  assert.equal(three.version, '0.187.0')
  assert.match(three.licencia, /^MIT/)
  // Sin las marcas de Markdown.
  assert.ok(l.every((x) => !/\*\*|`/.test(`${x.paquete}${x.licencia}`)), JSON.stringify(l))
  assert.deepEqual(licenciasDe('nada'), [])
})
