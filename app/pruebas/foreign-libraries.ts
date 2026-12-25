// The Python libraries of the person that are none of TALOS's business, where Python looks before it gets to those of TALOS: ~/.local
// (`PYTHONUSERBASE`), and `PYTHONPATH`, which ROS sets. For the tests of the programs that the app launches with the Python of TALOS (D-389).
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { isAbsolute, join } from 'node:path'

/** The variables with which `python` finds in `folder` a module `inPath` and another `atHome`: whoever imports one stops there. */
export function foreignLibraries(python: string, folder: string, { inPath, atHome }: { inPath: string; atHome: string }): { PYTHONPATH: string; PYTHONUSERBASE: string } {
  const env = { PYTHONPATH: join(folder, 'path'), PYTHONUSERBASE: join(folder, 'home') }
  const site = spawnSync(python, ['-c', 'import site; print(site.getusersitepackages())'], { env: { ...process.env, ...env }, encoding: 'utf8' }).stdout.trim()
  for (const [dir, name] of [[env.PYTHONPATH, inPath], [site, atHome]] as const) {
    mkdirSync(dir, { recursive: true })
    writeFileSync(join(dir, `${name}.py`), `raise ImportError("this ${name} is not the one of TALOS")\n`)
  }
  return env
}

/** A Python of this computer that looks in ~/.local. That of a venv does not, and with it a test would prove nothing. */
export function pythonThatLooksAtHome(): string {
  const env = { ...process.env, PYTHONNOUSERSITE: '' }
  const all = (process.env.PATH ?? '').split(':').filter(isAbsolute).flatMap((d) => [join(d, 'python3'), join(d, 'python3.10')])
  const one = all.find((p) => existsSync(p) && spawnSync(p, ['-c', 'import site, sys; sys.exit(0 if site.ENABLE_USER_SITE else 1)'], { env }).status === 0)
  if (!one) throw new Error('there is no Python in the PATH that looks in ~/.local')
  return one
}
