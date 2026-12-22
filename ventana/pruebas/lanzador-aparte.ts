// Un lanzador en otro proceso, para las pruebas de huérfanos: arranca un agente, dice su pid cuando el agente ya
// escribe o pide un permiso, y espera a que la prueba lo mate con SIGKILL (la aplicación que muere sin cerrar) o lo
// congele con SIGSTOP. Con `mensajes`, antes le manda esos, uno tras cada fin de respuesta, y dice su pid con el último; con
// `enReposo`, cuando el último ha acabado y el agente espera (su cuenta cerrada, o con órdenes en segundo plano); con
// `sola`, cuando escribe una respuesta que nadie le ha pedido. Después dice cada cambio de estado.
//   node lanzador-aparte.ts '<opciones en JSON>'
import type { Orden } from '../electron/lanzador/perfil.ts'
import { Lanzador } from '../electron/lanzador/lanzador.ts'
import './idioma-es.ts' // los textos que miran las pruebas, en español

const o = JSON.parse(process.argv[2]!) as { datos: string; home: string; claude: string; relevo: Orden; aparte: Orden; temporal: string; talos: Orden | null; proyecto: string; estado: string; perfil: unknown; encargo: string; topes?: unknown; mensajes?: string[]; enReposo?: boolean; sola?: boolean; latidoMs?: number }
const lz = new Lanzador({
  datos: o.datos, home: o.home, claude: () => o.claude, relevo: o.relevo, aparte: o.aparte, temporal: o.temporal, talosMcp: () => o.talos, habilidadTalos: null,
  proyecto: () => ({ carpeta: o.proyecto, estado: o.estado }), entorno: process.env, cifrador: null, latidoMs: o.latidoMs,
})
await lz.arrancar()
let dicho = false
const quedan = [...(o.mensajes ?? [])]
const respuestas = 1 + quedan.length
let fines = 0
lz.alEvento((e) => {
  if (e.tipo === 'agente.fin_respuesta') {
    fines++
    const siguiente = quedan.shift()
    if (siguiente !== undefined) void lz.pedir({ id: `m${fines}`, tipo: 'agente.mensaje', agente: e.agente, texto: siguiente })
  }
  const toca = o.enReposo
    ? fines === respuestas && e.tipo === 'agente.estado' && e.estado === 'espera_mensaje'
    : fines === (o.sola ? respuestas : respuestas - 1) && (e.tipo === 'agente.texto_parcial' || e.tipo === 'permiso.pedido')
  if (dicho && e.tipo === 'agente.estado') process.stdout.write(`${JSON.stringify({ estado: e.estado, motivo: e.motivo })}\n`)
  if (dicho || !toca) return
  dicho = true
  const decir = () => {
    // El `result` llega un instante antes que el aviso de reposo.
    const ab = lz.historial.ficha(e.sesion)?.abierto
    if (o.enReposo && ab?.respuestas !== 0 && !/segundo plano/.test(e.tipo === 'agente.estado' ? (e.motivo ?? '') : '')) setTimeout(decir, 5)
    else process.stdout.write(`${JSON.stringify({ agente: e.agente, sesion: e.sesion, pid: lz.pids()[0] })}\n`)
  }
  decir()
})
const r = await lz.pedir({ id: '1', tipo: 'agente.lanzar', cuenta: 'suscripcion', perfil: o.perfil, encargo: o.encargo, ...(o.topes ? { topes: o.topes } : {}) })
if (!r.ok) {
  process.stderr.write(`${JSON.stringify(r)}\n`)
  process.exit(1)
}
setInterval(() => undefined, 1000)
