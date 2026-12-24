#!/usr/bin/env node
// A stand-in for the machining program: the same command line and the same output as `python -m talos_trabajadores.machining`
// (contracts/machining), working nothing out: it leaves the made-up plan of machining-plan.mjs. It goes in TALOS_PYTHON; what it does is
// said by PEGA_MACHINING: good (the usual) · blocked (the simulation finds errors) · fails · garbage · quiet (ends well saying nothing) ·
// odd (answers with an id that is a path) · slow · deaf (does not heed SIGTERM) · saving (stops heeding it when it saves, and ends well) ·
// mute · no_module · other (what it can do is of another version). PEGA_ASIDE: the name it says the previous plan has now. PEGA_TARDA:
// how long it takes. Each start leaves its line in PEGA_REGISTRO.
import { createHash } from 'node:crypto'
import { appendFileSync, copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { inspectOf, partStl, planOf, shaOf, whatCan } from './machining-plan.mjs'

const [m, module, order, ...rest] = process.argv.slice(2)
const how = process.env.PEGA_MACHINING ?? 'good'
const say = (x) => process.stdout.write(`${typeof x === 'string' ? x : JSON.stringify(x)}\n`)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const note = (x) => { if (process.env.PEGA_REGISTRO) appendFileSync(process.env.PEGA_REGISTRO, `${JSON.stringify({ pid: process.pid, ...x })}\n`) }

// The window also asks the other two programs on loading: here there are none.
if (module === 'talos_trabajadores.generar') {
  say({ types: [{ type: 'finite_elements', possible: false, reason: 'Aquí solo se mecaniza.' }] })
  process.exit(0)
}
if (module === 'talos_trabajadores.exportar') {
  say({ formats: [{ format: 'mjcf', possible: false, reason: 'Aquí solo se mecaniza.' }] })
  process.exit(0)
}
note({ order, args: rest })
if (m !== '-m' || module !== 'talos_trabajadores.machining') process.exit(2)
if (how === 'no_module') {
  process.stderr.write('/usr/bin/python3: No module named talos_trabajadores.machining\n')
  process.exit(1)
}
const bad = (text) => {
  say({ failure: { code: 'bad_request', text } })
  process.exit(2)
}
const value = (name) => rest.find((x) => x.startsWith(`${name}=`))?.slice(name.length + 1) ?? (rest.includes(name) ? rest[rest.indexOf(name) + 1] : null)
/** In one go: a folder beside it, and then its name. */
function leave(folder, files) {
  const half = join(dirname(folder), `.talos-machining-${process.pid}`)
  for (const [name, bytes] of files) {
    mkdirSync(dirname(join(half, name)), { recursive: true })
    writeFileSync(join(half, name), bytes)
  }
  rmSync(folder, { recursive: true, force: true })
  renameSync(half, folder)
}

if (order === 'options') {
  if (how === 'mute') setInterval(() => undefined, 1000)
  else {
    say({ machining: how === 'other' ? { version: 3 } : whatCan() })
    process.exit(0)
  }
} else if (order === 'import') {
  const file = value('--file')
  if (!existsSync(file)) bad('No such file.')
  const folder = join(value('--project'), 'machining', 'imported')
  mkdirSync(folder, { recursive: true })
  copyFileSync(file, join(folder, basename(file)))
  say({ done: { id: basename(file) } })
  process.exit(0)
} else if (order === 'make') {
  let request
  try {
    request = JSON.parse(value('--request'))
  } catch {
    bad('The request is not JSON.')
  }
  const project = value('--project')
  const looking = request.do === 'inspect'
  if (how === 'deaf') process.on('SIGTERM', () => undefined)
  const phases = looking ? ['reading', 'features'] : ['reading', 'features', 'planning', 'toolpaths', 'simulating', 'second_opinion', 'writing', 'saving']
  const phase = (i) => say({ phase: phases[i], done: i, total: phases.length })
  phase(0)
  if (how === 'garbage') {
    say('Traceback: this is not JSON')
    say({ phase: { a: 1 }, done: -3, total: 'many' })
    process.stderr.write('it broke inside\n')
    process.exit(7)
  }
  if (how === 'slow' || how === 'deaf') {
    phase(1)
    setInterval(() => undefined, 1000)
  } else {
    for (let i = 1; i < phases.length; i++) {
      await sleep(Number(process.env.PEGA_TARDA ?? 1200) / phases.length)
      phase(i)
    }
    if (how === 'fails') {
      const es = 'No hay ninguna broca de 2,5 mm en tu almacén: los cuatro agujeros se quedan sin hacer.'
      const en = 'There is no 2.5 mm drill in your magazine: the four holes are left undone.'
      say({ failure: { code: 'no_tool', text: en, ...(process.env.PEGA_ONLY_ENGLISH ? {} : { texts: { en, es } }) } })
      process.exit(1)
    }
    if (how === 'quiet') process.exit(0)
    if (how === 'saving') {
      process.on('SIGTERM', () => undefined)
      say({ phase: 'saving', done: 7, total: 8 })
      await sleep(400)
    }
    let id = 'preview'
    // A part of the project has its file there: its fingerprint is that of the file.
    const { source, assembly, id: name } = request.part
    const bank = source === 'assembly' && join(project, `${assembly}.json`)
    const solid = source === 'imported' ? `machining/imported/${name}` : bank && existsSync(bank) ? JSON.parse(readFileSync(bank, 'utf8')).parts.find((p) => p.id === name).solid : null
    const sha256 = solid && existsSync(join(project, solid)) ? createHash('sha256').update(readFileSync(join(project, solid))).digest('hex') : shaOf(request.part)
    if (!looking && request.part.sha256 && request.part.sha256 !== sha256) {
      const es = 'La pieza ha cambiado desde que la miraste.'
      const en = 'The part has changed since you looked at it.'
      say({ failure: { code: 'part_changed', text: en, texts: { en, es } } })
      process.exit(1)
    }
    if (looking) {
      const folder = value('--preview')
      mkdirSync(folder, { recursive: true })
      writeFileSync(join(folder, 'part.stl'), partStl())
      writeFileSync(join(folder, 'inspect.json'), JSON.stringify(inspectOf(request.part, { sha256 })))
    } else {
      const { do: _, ...asked } = request
      const { plan, files } = planOf(asked, how === 'blocked' ? 'blocked' : 'clean', { solid, sha256, madeAt: new Date().toISOString(), ...(process.env.PEGA_RULES ? { rules: JSON.parse(process.env.PEGA_RULES) } : {}) })
      id = plan.id
      mkdirSync(join(project, 'machining'), { recursive: true })
      leave(join(project, 'machining', id), files)
    }
    say({ done: { id: how === 'odd' ? '../..' : id, ...(looking ? {} : { set_aside: process.env.PEGA_ASIDE ?? null }) } })
    process.exit(0)
  }
} else bad('The order is missing.')
