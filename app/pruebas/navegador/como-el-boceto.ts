// Un proyecto con lo mismo que enseña el boceto C («agente lanzado»): dos agentes, uno pidiendo permiso, tres pruebas del
// conjunto y cinco de las piezas, cuatro hechas con una versión anterior. Los mensajes son inventados, con la forma y el
// largo de los de verdad (los de TALOS son más largos que los del boceto).
import type { OpcionesPega } from '../puente-agentes-pega.ts'
import type { Respuestas } from './malo.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
const minuto = 60_000
export const USO = { limite: { utilizacion: 0.62, se_reinicia: 1, ventana: 'seven_day', estado: 'allowed' }, gasto_estimado_usd: 0.42, nota: '' }
export const ORDEN = { command: 'python3 cad/pata.py', description: 'Antes de laminar regenero los STL de las cuatro piezas desde su guion.' }
export const dosAgentes = (): OpcionesPega => ({
  cuentaUso: USO,
  cuentas: [{ id: 'suscripcion', nombre: 'Claude Code', tipo: 'suscripcion' }],
  semilla: [
    { perfil: 'Escritor', estado: 'espera_mensaje', creada: Date.now() - 50 * minuto, coste: 0.18, modelo: 'haiku', sueltos: [{ tipo: 'agente.texto', texto: 'El informe está en informes/soporte.md.', t: Date.now() - 40 * minuto }] },
    { perfil: 'Probador de impresión', estado: 'trabajando', creada: Date.now() - 72_000, coste: 0.42, sueltos: [
      { tipo: 'agente.inicio', modelo: 'claude-opus-5-5', herramientas: [], mcp: [], skills: [], t: Date.now() - 72_000 },
      { tipo: 'agente.texto', texto: 'Antes de laminar regenero los STL desde cad/pata.py: te pido permiso a la izquierda.', t: Date.now() - minuto },
    ] },
  ],
})

const PRUEBAS: [string, string | null, string, string, boolean][] = [
  ['encaja', null, 'a_mirar', 'It fits, with things to review: 9. The first: the datasheet of motor has 26 data this command uses without measuring them on the component (fuente, supuesto).', true],
  ['simula', null, 'a_mirar', 'The motors hold the pose with a margin of 7.561× (bisagra); things not verified: 29; the first: the stall torque of motor at 5 V is «fuente» (not measured).', true],
  ['aguanta', null, 'a_mirar', 'By calculation it holds: lowest safety factor 1.249 in the connection tornillo_1 (aplastamiento in base, caida) (minimum 1); things to review: 41.', true],
  ['se_imprime', 'base', 'a_mirar', 'It prints, with 4 findings to review.', false],
  ['se_imprime', 'tapa', 'a_mirar', 'It prints, with 4 findings to review.', false],
  ['se_imprime', 'soporte', 'a_mirar', 'It prints, with 5 findings to review.', false],
  ['se_imprime', 'brazo', 'a_mirar', 'It prints, with 3 findings to review.', false],
  ['medir', 'tapa', 'pasa', 'Measured: 10,477.077 mm³, 6.42 g from the slicing, center of mass at (-1.982, 0, 6.848) mm.', true],
]

/** Las respuestas del proyecto sintético con esas ocho pruebas en lugar de las suyas. */
export function comoElBoceto(base: Respuestas): Respuestas {
  const r = structuredClone({ ...base, mallas: {}, datos: {} }) as Respuestas
  r.mallas = base.mallas
  r.datos = base.datos
  const lista = r.recibos.banco.recibos as any[]
  const molde = lista.find((x) => x.orden === 'simula' && x.al_dia === true)
  r.recibos.banco.recibos = PRUEBAS.map(([orden, pieza, veredicto, mensaje, vieja], i) => ({
    ...structuredClone(molde), id: i.toString(16).padStart(64, 'a'), ruta: `recibos/banco/${pieza ?? 'conjunto'}.${orden}.json`, orden, veredicto, mensaje,
    version_orden: vieja ? '0.1.0' : '0.9.0', version_hoy: '0.9.0', sobre: pieza ? { tipo: 'pieza', pieza } : { tipo: 'conjunto' },
  }))
  r.recibos.banco.faltan = []
  r.proyecto.avisos = []
  return r
}
