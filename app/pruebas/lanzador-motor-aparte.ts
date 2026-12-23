// Un lanzador con el motor de TALOS en otro proceso, para las pruebas del vigía: arranca un agente con el motor de pega, dice
// el pid del motor cuando el agente ya escribe, y espera a que la prueba lo mate con SIGKILL (la aplicación que muere) o lo
// congele con SIGSTOP.
//   node lanzador-motor-aparte.ts '<opciones en JSON>'
import type { Orden } from '../electron/lanzador/perfil.ts'
import { Lanzador } from '../electron/lanzador/lanzador.ts'
import './idioma-es.ts' // los textos que miran las pruebas, en español

const o = JSON.parse(process.argv[2]!) as { datos: string; home: string; motor: Orden; vigia: Orden; aparte: Orden; temporal: string; talos: Orden; proyecto: string; estado: string; perfil: unknown; encargo: string; cuenta: string; latidoMs?: number }
const lz = new Lanzador({
  datos: o.datos, home: o.home, claude: () => null, relevo: o.vigia, aparte: o.aparte, temporal: o.temporal, talosMcp: () => o.talos, habilidadTalos: null,
  proyecto: () => ({ carpeta: o.proyecto, estado: o.estado }), entorno: process.env, cifrador: null, latidoMs: o.latidoMs,
  motor: () => o.motor, vigia: o.vigia, bwrap: () => '/bin/true',
  // Sin red: el contexto de su cuenta de Ollama no se le pregunta al que pueda haber en este equipo.
  red: async () => ({ fallo: 'conexion' }),
})
await lz.arrancar()
let dicho = false
lz.alEvento((e) => {
  if (dicho || e.tipo !== 'agente.texto_parcial') return
  dicho = true
  process.stdout.write(`${JSON.stringify({ agente: e.agente, sesion: e.sesion, pid: lz.pids()[0] })}\n`)
})
const r = await lz.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: o.cuenta, perfil: o.perfil, encargo: o.encargo })
if (!r.ok) {
  process.stderr.write(`${JSON.stringify(r)}\n`)
  process.exit(1)
}
setInterval(() => undefined, 1000)
