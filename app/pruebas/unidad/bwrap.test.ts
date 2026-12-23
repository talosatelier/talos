// Cuándo se saltan las pruebas que usan `bwrap` de verdad (`pruebas/bwrap.ts`), con un `bwrap` y un `unshare` de pega en el PATH que
// dicen lo que dicen los de verdad: solo si el sistema no deja crear espacios de nombres, y en el CI nunca.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

const AYUDANTE = new URL('../bwrap.ts', import.meta.url).href

/** Lo que decide `bwrap.ts` con programas que fallan diciendo eso (null: el programa sale bien). */
function decide(t: { after: (f: () => void) => void }, dicen: { bwrap?: string | null; unshare?: string | null }, ci = '') {
  const bin = mkdtempSync(join(tmpdir(), 'bwrap-pega-'))
  t.after(() => rmSync(bin, { recursive: true, force: true }))
  for (const [nombre, dice] of Object.entries(dicen)) {
    writeFileSync(join(bin, nombre), dice === null ? '#!/bin/sh\nexit 0\n' : `#!/bin/sh\necho "${dice}" >&2\nexit 1\n`)
    chmodSync(join(bin, nombre), 0o755)
  }
  const guion = `import { sinBwrap, sinUnshare } from ${JSON.stringify(AYUDANTE)}; console.log(JSON.stringify({ sinBwrap, sinUnshare }))`
  const env = { ...process.env, PATH: `${bin}:${process.env.PATH ?? ''}`, CI: ci }
  return JSON.parse(execFileSync(process.execPath, ['--input-type=module', '-e', guion], { env, encoding: 'utf8' })) as { sinBwrap: string | false; sinUnshare: string | false }
}

// Lo que dicen los de Ubuntu 24.04 de serie (bubblewrap 0.9.0, util-linux 2.39) y bwrap con los otros dos cierres del núcleo.
const NO_DEJA = [
  'bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted',
  'bwrap: setting up uid map: Permission denied',
  'bwrap: No permissions to create new namespace, likely because the kernel does not allow non-privileged user namespaces.',
  'bwrap: Creating new namespace failed: nesting depth or /proc/sys/user/max_*_namespaces exceeded (ENOSPC)',
]
const UNSHARE_NO = 'unshare: write failed /proc/self/uid_map: Operation not permitted'

test('si el sistema no deja crear espacios de nombres, se saltan diciendo lo que ha dicho', (t) => {
  for (const dice of NO_DEJA) {
    const r = decide(t, { bwrap: dice, unshare: UNSHARE_NO })
    assert.ok(r.sinBwrap !== false && r.sinBwrap.includes(dice), `${dice} → ${r.sinBwrap}`)
    assert.ok(r.sinUnshare !== false && r.sinUnshare.includes(UNSHARE_NO), String(r.sinUnshare))
  }
})

test('en el CI no se saltan nunca', (t) => {
  for (const dice of NO_DEJA) assert.deepEqual(decide(t, { bwrap: dice, unshare: UNSHARE_NO }, 'true'), { sinBwrap: false, sinUnshare: false }, dice)
})

test('si funcionan, o si fallan por otra cosa, no se saltan', (t) => {
  assert.deepEqual(decide(t, { bwrap: null, unshare: null }), { sinBwrap: false, sinUnshare: false })
  for (const dice of ["bwrap: Can't bind mount /oldroot/usr on /newroot/usr: Permission denied", 'bwrap: execvp true: Permission denied', 'bwrap: Unknown option --unshare-all', '']) {
    assert.deepEqual(decide(t, { bwrap: dice, unshare: 'unshare: failed to execute true: Permission denied' }), { sinBwrap: false, sinUnshare: false }, dice)
  }
})
