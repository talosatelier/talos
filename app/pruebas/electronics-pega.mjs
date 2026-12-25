#!/usr/bin/env node
// A stand-in for the electronics program: the same command line and the same output as `python -m talos_trabajadores.electronics`
// (contracts/electronics), checking nothing: it leaves the made-up design of electronics-design.mjs. It goes in TALOS_PYTHON; what it does is
// said by PEGA_ELECTRONICS: good (the usual) · fails · garbage · quiet (ends well saying nothing) · odd (answers with an id that is a path) ·
// slow · mute · no_module · other (what it can do is of another version). PEGA_TARDA: how long each phase takes. Each start leaves its line
// in PEGA_REGISTRO.
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { filesOf, openedOf, whatCan } from './electronics-design.mjs'

const [m, module, order, ...rest] = process.argv.slice(2)
const how = process.env.PEGA_ELECTRONICS ?? 'good'
const say = (x) => process.stdout.write(`${typeof x === 'string' ? x : JSON.stringify(x)}\n`)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// The window also asks the other programs on loading: here there are none.
if (module === 'talos_trabajadores.generar') {
  say({ types: [{ type: 'finite_elements', possible: false, reason: 'Aquí solo hay electrónica.' }] })
  process.exit(0)
}
if (module === 'talos_trabajadores.exportar') {
  say({ formats: [{ format: 'mjcf', possible: false, reason: 'Aquí solo hay electrónica.' }] })
  process.exit(0)
}
if (process.env.PEGA_REGISTRO) appendFileSync(process.env.PEGA_REGISTRO, `${JSON.stringify({ pid: process.pid, order, args: rest })}\n`)
if (m !== '-m' || module !== 'talos_trabajadores.electronics') process.exit(2)
if (how === 'no_module') {
  process.stderr.write('/usr/bin/python3: No module named talos_trabajadores.electronics\n')
  process.exit(1)
}
const value = (name) => rest[rest.indexOf(name) + 1]
const fails = (code, en, es) => {
  say({ failure: { code, text: en, texts: { en, es } } })
  process.exit(1)
}

if (order === 'options') {
  if (how === 'mute') setInterval(() => undefined, 1000)
  else {
    say({ electronics: how === 'other' ? { version: 3 } : whatCan() })
    process.exit(0)
  }
} else if (order === 'make') {
  const { design } = JSON.parse(value('--request'))
  const preview = value('--preview')
  for (const phase of ['reading', 'mechanics', 'checking', 'saving']) {
    say({ phase })
    await sleep(how === 'slow' ? 60_000 : Number(process.env.PEGA_TARDA ?? 5))
  }
  if (how === 'fails') fails('design_unreadable', 'The design cannot be read: wires[3].awg.', 'El diseño no se puede leer: wires[3].awg.')
  if (how === 'garbage') { say('not a line of JSON'); process.exit(3) }
  if (how === 'quiet') process.exit(0)
  let opened = openedOf()
  if (design.source === 'project') {
    let own
    try {
      own = JSON.parse(readFileSync(join(value('--project'), 'electronics', `${design.id}.json`), 'utf8'))
    } catch {
      fails('no_design', `There is no design “${design.id}”.`, `No hay ningún diseño «${design.id}».`)
    }
    const parts = join(value('--project'), 'electronics', 'parts')
    const brought = existsSync(parts) ? readdirSync(parts).filter((x) => x.endsWith('.json')).map((x) => [x.slice(0, -5), { ...JSON.parse(readFileSync(join(parts, x), 'utf8')), id: x.slice(0, -5) }]) : []
    opened = openedOf(own, {}, Object.fromEntries(brought))
  } else if (design.id !== 'leg') fails('no_design', `There is no example “${design.id}”.`, `No hay ningún ejemplo «${design.id}».`)
  mkdirSync(preview, { recursive: true })
  for (const [name, bytes] of filesOf(opened)) writeFileSync(join(preview, name), bytes)
  say({ done: { id: how === 'odd' ? '../preview' : 'preview' } })
  process.exit(0)
} else process.exit(2)
