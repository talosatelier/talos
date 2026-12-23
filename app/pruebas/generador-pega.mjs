#!/usr/bin/env node
// Un generador de simulaciones de pega: la misma línea de órdenes y la misma salida que `python -m
// talos_trabajadores.generar` (contrato generar-simulacion-v1), sin calcular nada. Se pone en TALOS_PYTHON; qué hace lo dice
// PEGA_GENERAR: bien (de serie) · falla · basura · sorda (no hace caso de SIGTERM) · lenta · muda · sin_modulo.
// Con `bien` copia una simulación del proyecto sintético con el id nuevo. Cada arranque deja su línea en PEGA_REGISTRO.
import { createHash } from 'node:crypto'
import { appendFileSync, cpSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { spawn } from 'node:child_process'

const [m, modulo, orden, ...resto] = process.argv.slice(2)
const como = process.env.PEGA_GENERAR ?? 'bien'
const decir = (x) => process.stdout.write(`${typeof x === 'string' ? x : JSON.stringify(x)}\n`)
const dormir = (ms) => new Promise((r) => setTimeout(r, ms))
const apuntar = (x) => { if (process.env.PEGA_REGISTRO) appendFileSync(process.env.PEGA_REGISTRO, `${JSON.stringify({ pid: process.pid, ...x })}\n`) }
const o = {}
for (let i = 0; i < resto.length; i += 2) o[resto[i].replace(/^--/, '')] = resto[i + 1]
apuntar({ orden, ...o })

if (m !== '-m' || modulo !== 'talos_trabajadores.generar') process.exit(2)
if (como === 'sin_modulo') {
  process.stderr.write('/usr/bin/python3: No module named talos_trabajadores.generar\n')
  process.exit(1)
}
if (orden === 'options') {
  if (como === 'muda') setInterval(() => undefined, 1000)
  else {
    decir({ types: ['finite_elements', 'fluids', 'heat', 'motion', 'vibration'].map((tipo) => (tipo === 'finite_elements' ? { type: tipo, possible: true } : { type: tipo, possible: false, ...(tipo === 'vibration' ? { reason: 'The vibration program is missing.' } : { not_yet: true, reason: 'TALOS cannot do it yet.' }) })) })
    process.exit(0)
  }
} else if (orden === 'make') {
  // Como el de verdad, puede tener a su vez un programa colgando (el mallador): con él se ve que se para entero.
  let nieto = null
  if (como === 'sorda' || como === 'lenta') {
    nieto = spawn(process.execPath, ['-e', 'setInterval(() => undefined, 1000)'], { stdio: 'ignore' })
    apuntar({ nieto: nieto.pid })
  }
  if (como === 'sorda') process.on('SIGTERM', () => undefined)
  decir({ phase: 'preparando', done: 0, total: 3 })
  await dormir(150)
  if (como === 'basura') {
    decir('Traceback: esto no es JSON')
    decir('[1, 2')
    decir({ phase: { a: 1 }, done: -3, total: 'muchos' })
  }
  decir({ phase: 'meshing', done: 1, total: 3 })
  if (nieto) setInterval(() => undefined, 1000)
  else {
    // Playwright mira cada cierto rato: con menos, en un equipo cargado se le pasa la fase.
    await dormir(1200)
    if (como === 'falla') {
      decir({ failure: { code: 'no_loads', text: 'First run “Stands”.' } })
      process.exit(1)
    }
    if (como === 'basura') {
      process.stderr.write('se rompió por dentro\n')
      process.exit(7)
    }
    const id = `${o.part ?? o.assembly}_${o.type}`
    const dir = join(o.project, 'simulations')
    const temporal = join(dir, `.${id}.${process.pid}`)
    cpSync(join(dir, 'tapa_tensiones'), temporal, { recursive: true })
    const s = JSON.parse(readFileSync(join(temporal, 'simulation.json'), 'utf8'))
    const pieza = readdirSync(o.project).filter((f) => f.endsWith('.json')).flatMap((f) => {
      try {
        return JSON.parse(readFileSync(join(o.project, f), 'utf8')).parts ?? []
      } catch {
        return []
      }
    }).find((p) => p.id === o.part)
    const sha = createHash('sha256').update(readFileSync(join(o.project, pieza.solid))).digest('hex')
    writeFileSync(join(temporal, 'simulation.json'), JSON.stringify({ ...s, id, part: o.part, part_sha256: sha, title: 'Tensiones (generada de pega)', generated_at: new Date().toISOString() }))
    rmSync(join(dir, id), { recursive: true, force: true })
    renameSync(temporal, join(dir, id))
    decir({ done: { id } })
    process.exit(0)
  }
} else process.exit(2)
