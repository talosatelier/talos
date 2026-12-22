#!/usr/bin/env node
// Servicio que no arranca con algunos proyectos: si la carpeta del proyecto tiene un fichero NO_ARRANCA, sale sin
// decir que está listo (con su mensaje en stderr, como el de verdad cuando algo no va). Con los demás hace de servidor
// de pega con los mismos argumentos. Para probar «abrir otro proyecto» cuando el nuevo no arranca.
import { existsSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const args = process.argv.slice(2)
const i = args.indexOf('--proyecto')
const proyecto = i >= 0 ? args[i + 1] : undefined
if (proyecto && existsSync(join(proyecto, 'NO_ARRANCA'))) {
  process.stderr.write('error: este proyecto no arranca (prueba)\n')
  process.exit(3)
}
const pega = join(dirname(fileURLToPath(import.meta.url)), '..', 'servidor-pega.mjs')
const hijo = spawn(process.execPath, [pega, ...args], { stdio: ['pipe', 'inherit', 'inherit'] })
process.stdin.pipe(hijo.stdin)
process.on('SIGTERM', () => { hijo.kill('SIGTERM') })
hijo.on('exit', (c) => process.exit(c ?? 0))
