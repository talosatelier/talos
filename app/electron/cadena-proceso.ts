// El proceso aparte de `cadena.ts`: pasa las pruebas previas con la orden `talos` y dice por dónde va con las mismas líneas que el
// generador de simulaciones (contrato generar-simulacion-v1): {"fase","hecho","total"}, y al acabar {"hecho":{}} o {"fallo":{…}}.
// Con SIGTERM cancela en TALOS el trabajo en marcha (lo lleva otro proceso, que seguiría solo) y sale sin tocar nada más.

import { spawn, type ChildProcess } from 'node:child_process'
import { writeSync } from 'node:fs'
import { Fallo, leerRecibo, ponerAlDia, type Pedido, type Peticion, type Recibo } from './cadena.ts'
import { esIdioma, ponerIdioma, t as tr } from '../src/idioma/idioma.ts'

// Lo que dice a la persona, en el idioma de la app (se lo pasa quien lo lanza).
const idiomaDado = process.env.TALOS_VENTANA_IDIOMA
if (esIdioma(idiomaDado)) ponerIdioma(idiomaDado)

const decir = (x: unknown) => writeSync(1, `${JSON.stringify(x)}\n`)
const p = JSON.parse(process.argv[2]!) as Pedido

let parando = false
let enMarcha: string | null = null
let preguntando: ChildProcess | null = null

/** Una llamada a `talos`. Va en su grupo: al parar esto, quien lanza llega a saber qué trabajo hay que cancelar. */
function talos(args: string[], entrada?: string): Promise<{ codigo: number | null; dicho: unknown }> {
  return new Promise((listo, no) => {
    const h = spawn(p.talos, args, { cwd: p.proyecto, stdio: ['pipe', 'pipe', 'ignore'], detached: true })
    preguntando = h
    let s = ''
    h.stdout.setEncoding('utf8').on('data', (t: string) => { s += t })
    h.stdin.on('error', () => undefined)
    h.stdin.end(entrada ?? '')
    h.once('error', (e) => no(new Fallo(tr('resto.cadena.noArranca', { codigo: (e as NodeJS.ErrnoException).code ?? e.message }))))
    h.once('close', (codigo) => {
      preguntando = null
      let dicho: unknown = null
      try {
        dicho = JSON.parse(s)
      } catch {
        // no es una respuesta de TALOS: lo dice el código
      }
      listo({ codigo, dicho })
    })
  })
}

const mensaje = (x: unknown, codigo: number | null) => (typeof (x as { mensaje?: unknown } | null)?.mensaje === 'string' ? (x as { mensaje: string }).mensaje : tr('resto.cadena.salio', { codigo: codigo === null ? '?' : String(codigo) }))

function cancelarYSalir(): never {
  if (enMarcha) spawn(p.talos, ['cancelar', enMarcha], { cwd: p.proyecto, stdio: 'ignore', detached: true }).unref()
  process.exit(143)
}

async function pasar(peticion: Peticion): Promise<Recibo> {
  const l = await talos(['lanzar', '-', ...(p.ejecutores ? ['--ejecutores', p.ejecutores] : [])], JSON.stringify(peticion))
  const id = (l.dicho as { id_trabajo?: unknown } | null)?.id_trabajo
  if (l.codigo === 3 || typeof id !== 'string') throw new Fallo(mensaje(l.dicho, l.codigo))
  enMarcha = id
  if (parando) cancelarYSalir()
  for (;;) {
    const e = await talos(['estado', id, '--esperar', '30'])
    if (parando) cancelarYSalir()
    const r = leerRecibo(e.dicho)
    if (r) {
      enMarcha = null
      return r
    }
    if (e.codigo !== 75) throw new Fallo(mensaje(e.dicho, e.codigo))
  }
}

process.on('SIGTERM', () => {
  parando = true
  // Con el trabajo ya aceptado no se espera más; si se está lanzando, en cuanto se sepa cuál es.
  if (enMarcha) {
    preguntando?.kill('SIGTERM')
    cancelarYSalir()
  }
})

void (async () => {
  await ponerAlDia(p, { pasar, decir: (fase, hecho, total) => decir({ fase, hecho, total }) })
  decir({ hecho: {} })
})().catch((e: unknown) => {
  if (!(e instanceof Fallo)) console.error(e)
  decir({ fallo: { codigo: 'previas', texto: e instanceof Fallo ? e.message : tr('resto.cadena.previas') } })
  process.exitCode = 1
})
