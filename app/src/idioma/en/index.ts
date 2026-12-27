// El diccionario inglés: las mismas claves que el español (si falta una, `npm run tipos` falla).
import type { ES } from '../es/index.ts'
import type { Traduccion } from '../tipos.ts'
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

export const EN: Traduccion<typeof ES> = { ...AJUSTES, ...APP, ...PRUEBAS, ...SIM, ...VISOR, ...FOTOS, ...AGENTES, ...DATOS, ...PRINCIPAL, ...LANZADOR, ...MOTOR, ...RESTO, ...CUENTAS, ...EXPORTAR, ...CONVERT, ...MACHINING, ...MACHINING_PLAN, ...NEMOTRON, ...ELECTRONICS }
