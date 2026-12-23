#!/usr/bin/env node
// Servicio que tarda en arrancar: espera LENTO_MS (solo en el primer lanzamiento si LENTO_SOLO_PRIMERO=1) y después
// hace de servidor de pega con los mismos argumentos. Apunta cada lanzamiento y cada señal en LENTO_REGISTRO.
// Muere si se le cierra la entrada, como el de verdad; con LENTO_TERCO=1 no hace caso ni de eso ni de SIGTERM (un
// servicio colgado: solo lo para SIGKILL).
import { appendFileSync, existsSync, readFileSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const reg = process.env.LENTO_REGISTRO
const apuntar = (t) => { if (reg) appendFileSync(reg, `${Date.now()} ${t} pid=${process.pid}\n`) }
const previos = reg && existsSync(reg) ? readFileSync(reg, 'utf8').split('\n').filter((l) => l.includes(' lanzado ')).length : 0
apuntar('lanzado')
let hijo = null
const salir = (motivo) => { apuntar(motivo); hijo?.kill('SIGTERM'); process.exit(0) }
const terco = process.env.LENTO_TERCO === '1'
process.stdin.resume()
process.stdin.on('end', () => (terco ? apuntar('entrada cerrada (no hago caso)') : salir('entrada cerrada')))
process.on('SIGTERM', () => (terco ? apuntar('SIGTERM (no hago caso)') : salir('SIGTERM')))
const espera = process.env.LENTO_SOLO_PRIMERO === '1' && previos > 0 ? 0 : Number(process.env.LENTO_MS ?? 8000)
setTimeout(() => {
  const pega = join(dirname(fileURLToPath(import.meta.url)), '..', 'servidor-pega.mjs')
  hijo = spawn(process.execPath, [pega, ...process.argv.slice(2)], { stdio: ['pipe', 'inherit', 'inherit'] })
  apuntar(`pega hijo=${hijo.pid}`)
  hijo.on('exit', (c) => process.exit(c ?? 0))
}, espera)
