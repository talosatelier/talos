// paquete/probar-en-ubuntu.sh se corre a mano dentro de una máquina y busca avisos de la app por su texto: aquí se compara lo
// que busca con lo que la app dice, en los dos idiomas.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'
import { tEn } from '../../src/idioma/idioma.ts'

const GUION = readFileSync(join(import.meta.dirname, '..', '..', 'paquete', 'probar-en-ubuntu.sh'), 'utf8')
const TABLA = /^export TALOS_VENTANA_IDIOMA=[\s\S]*?^esac$/m.exec(GUION)?.[0] ?? ''

function textos(idioma: string) {
  const r = spawnSync('bash', ['-uc', `${TABLA}\nprintf '%s\\n' "$TALOS_VENTANA_IDIOMA" "$NO_SE_ABRE" "$SIN_AISLAMIENTO" "$DIBUJO_SUELTO" "$LANZADO_CON"`], { encoding: 'utf8', env: { PATH: process.env.PATH, TALOS_VENTANA_IDIOMA: idioma } })
  assert.equal(r.status, 0, r.stderr)
  return r.stdout.trimEnd().split('\n')
}

for (const idioma of ['en', 'es'] as const) {
  test(`los avisos que busca probar-en-ubuntu.sh son los de la app en «${idioma}»`, () => {
    const [dicho, noSeAbre, sinAislamiento, dibujo, lanzado] = textos(idioma)
    assert.equal(dicho, idioma)
    assert.equal(noSeAbre, tEn(idioma, 'principal.aisl.titulo'))
    assert.equal(sinAislamiento, tEn(idioma, 'principal.aisl.primera'))
    assert.ok(tEn(idioma, 'principal.aisl.dibujo', { nnp: 0 }).startsWith(`${dibujo} (`), dibujo)
    for (const n of [1, 2]) assert.ok(tEn(idioma, 'principal.aisl.lanzadoDetalle', { n, dichas: '--x' }).startsWith(`${lanzado} --x`), lanzado)
  })
}

test('sin decir idioma, la app se abre en inglés; y fuera de la tabla no se busca ningún aviso por su texto', () => {
  assert.equal(textos('')[0], 'en')
  assert.doesNotMatch(GUION.replace(TABLA, ''), /TALOS no se abre|TALOS won't open|El proceso de dibujo|The GPU process|Lo han lanzado|It was started/)
})
