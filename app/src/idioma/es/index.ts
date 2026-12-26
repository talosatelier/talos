// El diccionario español: la referencia. Cada grupo en su fichero (el de su parte de la ventana); una clave, en un solo
// grupo (lo mira una prueba).
import { AJUSTES } from './ajustes.ts'
import { APP } from './app.ts'
import { PRUEBAS } from './pruebas.ts'
import { SIM } from './sim.ts'
import { VISOR } from './visor.ts'
import { FOTOS } from './fotos.ts'
import { AGENTES } from './agentes.ts'
import { DATOS } from './datos.ts'
import { PRINCIPAL } from './principal.ts'
import { LANZADOR } from './lanzador.ts'
import { MOTOR } from './motor.ts'
import { RESTO } from './resto.ts'
import { CUENTAS } from './cuentas.ts'
import { EXPORTAR } from './exportar.ts'
import { CONVERT } from './convert.ts'
import { MACHINING } from './machining.ts'
import { MACHINING_PLAN } from './machining-plan.ts'
import { NEMOTRON } from './nemotron.ts'
import { ELECTRONICS } from './electronics.ts'

export const GRUPOS = { AJUSTES, APP, PRUEBAS, SIM, VISOR, FOTOS, AGENTES, DATOS, PRINCIPAL, LANZADOR, MOTOR, RESTO, CUENTAS, EXPORTAR, CONVERT, MACHINING, MACHINING_PLAN, NEMOTRON, ELECTRONICS } as const

export const ES = { ...AJUSTES, ...APP, ...PRUEBAS, ...SIM, ...VISOR, ...FOTOS, ...AGENTES, ...DATOS, ...PRINCIPAL, ...LANZADOR, ...MOTOR, ...RESTO, ...CUENTAS, ...EXPORTAR, ...CONVERT, ...MACHINING, ...MACHINING_PLAN, ...NEMOTRON, ...ELECTRONICS } as const
