// El `bwrap` del equipo para las pruebas que lo usan de verdad, y cuándo se saltan. El mismo criterio que las de disco lleno del
// núcleo (`no_deja_espacio_propio`, nucleo/talos/tests/comun/mod.rs): solo si el sistema no deja crear los espacios de nombres, y
// diciéndolo; en el CI (`CI` puesta, como hace GitHub), nunca. Que falte `bwrap`, o cualquier otro fallo suyo, es un fallo.
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

// EPERM y EACCES (AppArmor, seccomp o `kernel.unprivileged_userns_clone`) y ENOSPC (`user.max_user_namespaces` a 0), dichos al
// crear los espacios de nombres y no después (un «Permission denied» de un montaje no es «no deja»).
const NEGADO_BWRAP = /^bwrap: (?:(?:setting up uid map|loopback: Failed RTM_NEW(?:ADDR|LINK)): (?:Operation not permitted|Permission denied)|No permissions to create (?:a )?new namespace|Creating new namespace failed:.*(?:ENOSPC|No space left on device|Operation not permitted|Permission denied))/m
const NEGADO_UNSHARE = /^unshare: (?:unshare failed|write failed \/proc\/self\/\w+): (?:Operation not permitted|Permission denied|No space left on device)/m

function quienRestringe(): string {
  try {
    if (readFileSync('/proc/sys/kernel/apparmor_restrict_unprivileged_userns', 'utf8').trim() === '1') {
      return '; lo restringe AppArmor, como viene Ubuntu 24.04 (kernel.apparmor_restrict_unprivileged_userns = 1)'
    }
  } catch {
    // sin AppArmor, o sin esa opción
  }
  return ''
}

/** Por qué el sistema no deja a `programa` crear espacios de nombres, o false si deja, si falla por otra cosa o si es el CI. */
function noDeja(programa: string, args: string[], negado: RegExp): string | false {
  const r = spawnSync(programa, args, { encoding: 'utf8', stdio: ['ignore', 'ignore', 'pipe'], timeout: 10_000, env: { ...process.env, LC_ALL: 'C' } })
  if (r.error || r.status === 0 || !negado.test(r.stderr) || (process.env.CI ?? '') !== '') return false
  return `este sistema no deja crear espacios de nombres (${r.stderr.trim().split('\n')[0]})${quienRestringe()}`
}

/** El del PATH; si no está, donde lo pone el paquete de Ubuntu: las pruebas fallan diciendo que no está. */
export const BWRAP = spawnSync('sh', ['-c', 'command -v bwrap'], { encoding: 'utf8' }).stdout.trim() || '/usr/bin/bwrap'
/** Para `skip`: por qué el sistema no deja usar `bwrap`, o false. */
export const sinBwrap = noDeja(BWRAP, ['--unshare-all', '--ro-bind', '/', '/', 'true'], NEGADO_BWRAP)
/** Para `skip`: por qué el sistema no deja `unshare -rm`, con lo que unas pocas montan sin sudo un disco aparte, o false. */
export const sinUnshare = noDeja('unshare', ['-rm', 'true'], NEGADO_UNSHARE)
