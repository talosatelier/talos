#!/usr/bin/env node
// Servidor de pega que se cae (sale con 1) cuando aparece <proyecto>/CAER_AHORA: la caída del servicio cuando la
// prueba quiere. Viene de la sonda 9 de la revisión adversarial U10. Hace de servidor-pega.mjs, que lanza como hijo.
import { existsSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
const args = process.argv.slice(2)
const proyecto = args[args.indexOf('--proyecto') + 1]
const pega = join(dirname(fileURLToPath(import.meta.url)), '..', 'servidor-pega.mjs')
const hijo = spawn(process.execPath, [pega, ...args], { stdio: ['pipe', 'inherit', 'inherit'] })
process.stdin.pipe(hijo.stdin)
const fin = (c) => { try { hijo.kill('SIGKILL') } catch {} ; process.exit(c) }
process.on('SIGTERM', () => fin(0))
process.stdin.on('end', () => fin(0))
hijo.on('exit', (c) => process.exit(c ?? 0))
setInterval(() => { if (existsSync(join(proyecto, 'CAER_AHORA'))) { process.stderr.write('se cae (sonda)\n'); fin(1) } }, 30)
