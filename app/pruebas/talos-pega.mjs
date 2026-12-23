#!/usr/bin/env node
// Una orden `talos` de pega, para las pruebas de las pruebas previas (electron/cadena.ts): `lanzar -`, `estado <id> --esperar S` y
// `cancelar <id>`, con las salidas y la carpeta de estado del núcleo (contracts/nucleo/), sin calcular nada. Como el de verdad,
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
const trabajos = join(process.env.TALOS_ESTADO, 'trabajos')
const sha = (b) => createHash('sha256').update(b).digest('hex')
const apuntar = (x) => { if (conf.registro) appendFileSync(conf.registro, `${JSON.stringify(x)}\n`) }
const decir = (x, salida) => {
  process.stdout.write(`${JSON.stringify(x)}\n`)
  process.exit(salida)
}
const error = (codigo, mensaje) => decir({ formato: 'talos-estado/1', estado: 'error', id_trabajo: null, codigo, mensaje, que_si_funcionaria: 'x' }, 3)
const enCurso = (id, orden) => ({ formato: 'talos-estado/1', estado: 'corriendo', id_trabajo: id, orden, version_orden: '0.1.0', lanzado: 'x', latido: null, turno: null, sin_tope: false, progreso: null, cancelacion_pedida: false, carpeta: join(trabajos, id) })

if (que === 'lanzar') {
  const p = JSON.parse(readFileSync(0, 'utf8'))
  if (Object.keys(p).some((k) => !['formato', 'orden', 'entradas', 'umbrales', 'parametros'].includes(k)) || p.formato !== 'talos-peticion/1') error('peticion_invalida', 'La petición no es talos-peticion/1.')
  if (conf.error === p.orden) error('entrada_ilegible', 'No se puede leer una entrada.')
  const entradas = (p.entradas ?? []).map((e) => {
    if (Object.keys(e).sort().join() !== 'papel,ruta' || e.ruta.startsWith('/')) error('peticion_invalida', `Entrada que no vale: ${JSON.stringify(e)}`)
    const b = readFileSync(e.ruta)
    return { ...e, sha256: sha(b), bytes: b.length }
  })
  const id = sha(JSON.stringify([p.orden, entradas.map((e) => [e.papel, e.sha256]), p.umbrales, p.parametros]))
  apuntar({ que, orden: p.orden, id, entradas: entradas.map((e) => e.ruta), umbrales: p.umbrales, parametros: p.parametros, cwd: process.cwd() })
  const dir = join(trabajos, id)
  mkdirSync(join(dir, 'salida'), { recursive: true })
  writeFileSync(join(dir, 'peticion.json'), JSON.stringify({ formato: 'talos-trabajo/1', id_trabajo: id, carpeta_base: join(dir, 'entradas'), orden: p.orden, version_orden: '0.1.0', entradas, umbrales: p.umbrales ?? {}, parametros: p.parametros ?? {} }))
  writeFileSync(join(dir, 'faltan'), String(conf.tarda ?? 0))
  decir(enCurso(id, p.orden), 0)
} else if (que === 'estado') {
  const dir = join(trabajos, args[0])
  const p = JSON.parse(readFileSync(join(dir, 'peticion.json'), 'utf8'))
  const faltan = Number(readFileSync(join(dir, 'faltan'), 'utf8'))
  const hasta = conf.espera?.[p.orden]
  if ((faltan > 0 || (hasta && !existsSync(hasta))) && !existsSync(join(dir, 'cancelado'))) {
    if (faltan > 0) writeFileSync(join(dir, 'faltan'), String(faltan - 1))
    await new Promise((r) => setTimeout(r, 100))
    decir(enCurso(args[0], p.orden), 75)
  }
  const veredicto = conf.veredicto?.[p.orden] ?? 'pasa'
  const datos = {}
  if (p.orden === 'simula' && veredicto !== 'no_evaluable') {
    const cargas = JSON.stringify({ formato: 'talos-cargas/1', de: p.id_trabajo })
    writeFileSync(join(dir, 'salida', 'cargas.json'), cargas)
    datos.cargas = { ruta: 'salida/cargas.json', sha256: sha(cargas) }
  }
  const recibo = { formato: 'talos-recibo/1', orden: p.orden, version_orden: p.version_orden, id_trabajo: p.id_trabajo, veredicto, codigo: 'x', mensaje: `De pega: ${veredicto}.`, completo: true, entradas: p.entradas, umbrales: p.umbrales, contexto: { generado: new Date().toISOString(), segundos: 1 }, datos }
  writeFileSync(join(dir, 'recibo.json'), JSON.stringify(recibo))
  decir(recibo, veredicto === 'pasa' || veredicto === 'a_mirar' ? 0 : veredicto === 'falla' ? 1 : 2)
} else if (que === 'cancelar') {
  apuntar({ que, id: args[0] })
  writeFileSync(join(trabajos, args[0], 'cancelado'), '')
  decir(enCurso(args[0], 'x'), 75)
} else error('uso_incorrecto', 'uso')
