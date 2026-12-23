#!/usr/bin/env node
// Una orden `talos` de pega, para las pruebas de las pruebas previas (electron/cadena.ts): `lanzar -`, `estado <id> --wait S` y
// `cancelar <id>`, con las salidas y la carpeta de estado del núcleo (contracts/core/), sin calcular nada. Como el de verdad,
// el id sale de la orden y de las huellas de lo que entra, la petición se guarda en el trabajo y el recibo se deja allí.
//
// PEGA_TALOS (JSON): { registro, tarda?: <veces que `estado` dice 75>, veredicto?: { <orden>: <veredicto> }, error?: <orden>,
//   espera?: { <orden>: <fichero> } }. Con `espera`, esa orden sigue en curso (75) hasta que exista el fichero: así una prueba
//   ve en la ventana la fase de esa orden sin depender de cuánto tarda ni de cuándo mira.
import { createHash } from 'node:crypto'
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const conf = JSON.parse(process.env.PEGA_TALOS ?? '{}')
const [que, ...args] = process.argv.slice(2)
const trabajos = join(process.env.TALOS_STATE, 'jobs')
const sha = (b) => createHash('sha256').update(b).digest('hex')
const apuntar = (x) => { if (conf.registro) appendFileSync(conf.registro, `${JSON.stringify(x)}\n`) }
const decir = (x, salida) => {
  process.stdout.write(`${JSON.stringify(x)}\n`)
  process.exit(salida)
}
const error = (codigo, mensaje) => decir({ format: 'talos-status/1', status: 'error', job_id: null, code: codigo, message: mensaje, what_would_work: 'x' }, 3)
const enCurso = (id, orden) => ({ format: 'talos-status/1', status: 'running', job_id: id, command: orden, command_version: '0.1.0', submitted_at: 'x', heartbeat_at: null, slot: null, without_limit: false, progress: null, cancel_requested: false, folder: join(trabajos, id) })

if (que === 'submit') {
  const p = JSON.parse(readFileSync(0, 'utf8'))
  if (Object.keys(p).some((k) => !['format', 'command', 'inputs', 'thresholds', 'parameters'].includes(k)) || p.format !== 'talos-request/1') error('invalid_request', 'La petición no es talos-request/1.')
  if (conf.error === p.command) error('unreadable_input', 'No se puede leer una entrada.')
  const entradas = (p.inputs ?? []).map((e) => {
    if (Object.keys(e).sort().join() !== 'path,role' || e.path.startsWith('/')) error('invalid_request', `Entrada que no vale: ${JSON.stringify(e)}`)
    const b = readFileSync(e.path)
    return { ...e, sha256: sha(b), bytes: b.length }
  })
  const id = sha(JSON.stringify([p.command, entradas.map((e) => [e.role, e.sha256]), p.thresholds, p.parameters]))
  apuntar({ que, orden: p.command, id, entradas: entradas.map((e) => e.path), umbrales: p.thresholds, parametros: p.parameters, cwd: process.cwd() })
  const dir = join(trabajos, id)
  mkdirSync(join(dir, 'output'), { recursive: true })
  writeFileSync(join(dir, 'request.json'), JSON.stringify({ format: 'talos-job/1', job_id: id, base_folder: join(dir, 'inputs'), command: p.command, command_version: '0.1.0', inputs: entradas, thresholds: p.thresholds ?? {}, parameters: p.parameters ?? {} }))
  writeFileSync(join(dir, 'faltan'), String(conf.tarda ?? 0))
  decir(enCurso(id, p.command), 0)
} else if (que === 'status') {
  const dir = join(trabajos, args[0])
  const p = JSON.parse(readFileSync(join(dir, 'request.json'), 'utf8'))
  const faltan = Number(readFileSync(join(dir, 'faltan'), 'utf8'))
  const hasta = conf.espera?.[p.command]
  if ((faltan > 0 || (hasta && !existsSync(hasta))) && !existsSync(join(dir, 'cancelado'))) {
    if (faltan > 0) writeFileSync(join(dir, 'faltan'), String(faltan - 1))
    await new Promise((r) => setTimeout(r, 100))
    decir(enCurso(args[0], p.command), 75)
  }
  const veredicto = conf.veredicto?.[p.command] ?? 'passes'
  const datos = {}
  if (p.command === 'simulate' && veredicto !== 'not_evaluable') {
    const cargas = JSON.stringify({ format: 'talos-loads/1', de: p.job_id })
    writeFileSync(join(dir, 'output', 'loads.json'), cargas)
    datos.loads = { path: 'output/loads.json', sha256: sha(cargas) }
  }
  const recibo = { format: 'talos-receipt/1', command: p.command, command_version: p.command_version, job_id: p.job_id, verdict: veredicto, code: 'x', message: `De pega: ${veredicto}.`, complete: true, inputs: p.inputs, thresholds: p.thresholds, context: { generated_at: new Date().toISOString(), seconds: 1 }, data: datos }
  writeFileSync(join(dir, 'receipt.json'), JSON.stringify(recibo))
  decir(recibo, veredicto === 'passes' || veredicto === 'to_review' ? 0 : veredicto === 'fails' ? 1 : 2)
} else if (que === 'cancel') {
  apuntar({ que, id: args[0] })
  writeFileSync(join(trabajos, args[0], 'cancelado'), '')
  decir(enCurso(args[0], 'x'), 75)
} else error('incorrect_usage', 'usage')
