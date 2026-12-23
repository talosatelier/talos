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
  ['encaja', null, 'a_mirar', 'Encaja, con 9 cosas a mirar. La primera: la ficha de motor tiene 26 datos que usa esta orden sin medir en el componente (fuente, supuesto).', true],
  ['simula', null, 'a_mirar', 'Sostiene con 7,561× de margen (bisagra), con 29 cosas sin contrastar: el par de bloqueo del motor a 5 V es «fuente» (no medido).', true],
  ['aguanta', null, 'a_mirar', 'Por cálculo aguanta: coeficiente mínimo 1,249 en la unión tornillo_1 (aplastamiento en base, caida) (mínimo 1), con 41 cosas a mirar.', true],
  ['se_imprime', 'base', 'a_mirar', 'Se imprime, con 4 hallazgos a mirar.', false],
  ['se_imprime', 'tapa', 'a_mirar', 'Se imprime, con 4 hallazgos a mirar.', false],
  ['se_imprime', 'soporte', 'a_mirar', 'Se imprime, con 5 hallazgos a mirar.', false],
  ['se_imprime', 'brazo', 'a_mirar', 'Se imprime, con 3 hallazgos a mirar.', false],
  ['medir', 'tapa', 'pasa', 'Medido: 10477,077 mm³, 6,42 g del laminado, centro de masas en (-1,982; 0; 6,848) mm.', true],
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
