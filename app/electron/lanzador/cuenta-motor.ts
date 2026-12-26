// Las cuentas con las que se lanza el motor de TALOS (MOTOR.md §1), vistas desde el lanzador: cuáles se ofrecen y qué
// necesita el motor de cada una (proveedor, modelo y clave). Se monta sobre `Cuentas` (M2): la lista fija de proveedores
// (`proveedores.json`) y `Cuentas.paraElMotor`. El doble que M3 usaba mientras no estaba M2 vive ahora solo en las pruebas
// (`pruebas/cuentas-motor-doble.ts`).
//
// Siempre el motor de TALOS (Ale, 20-12-2026): la cuenta `suscripcion` (la sesión de Claude Code) no se ofrece para lanzar;
// las condiciones de Anthropic solo dejan usarla desde sus programas. Quien la quiera usar conecta Claude Code a TALOS por
// «trae tu agente» (§5). Nada de lo que sale de aquí hacia la página lleva una clave.

import type { CodigoError } from '../../src/api/agentes.ts'
import { notaSuscripcion, type Cuentas } from './cuentas.ts'
import type { ProveedorDelMotor } from './motor-flujo.ts'
import type { Cabecera } from './proveedores.ts'
import { t as tr } from '../../src/idioma/idioma.ts'

export interface CuentaParaMotor {
  id: string
  nombre: string
  proveedor: ProveedorDelMotor & { id: string }
  clave: string | null
}

export type FalloCuenta = { error: CodigoError; texto: string }

/** Lo que el lanzador necesita de las cuentas para el motor. La aplicación usa `cuentasDelMotor`; las pruebas, un doble. */
export interface CuentasDelMotor {
  /** Las guardadas, sin nada secreto, también las que no se pueden usar (`para_lanzar` falso). Nunca la de la sesión de Claude Code. */
  listar(): { id: string; nombre: string; tipo: string; proveedor: string | null }[]
  paraMotor(id: string): CuentaParaMotor | FalloCuenta
}

/**
 * La cabecera de la lista (M2) en la forma del motor (MOTOR.md §3): `anthropic` es `x-api-key` (el motor añade la versión de la
 * API); `ninguna`, o una cuenta sin clave, es null.
 */
export function cabeceraParaMotor(c: Cabecera, clave: string | null): ProveedorDelMotor['cabecera'] {
  if (clave === null || c === 'ninguna') return null
  return c === 'bearer' || c === 'ambas' ? c : 'x-api-key'
}

/** The accounts of a model server of the person's own; the rest are cloud providers. */
const OWN_SERVERS = new Set(['ollama', 'lmstudio', 'compatible'])

/** Las cuentas del motor sobre las de M2. */
export function cuentasDelMotor(cuentas: Cuentas): CuentasDelMotor {
  return {
    listar() {
      // Las de `Cuentas.listar` (con `modelo`, `comprobada` y `para_lanzar`), menos la sesión de Claude Code.
      return cuentas.listar().filter((c) => c.tipo !== 'suscripcion')
    },
    paraMotor(id) {
      const c = cuentas.obtener(id)
      const motivo = c ? null : cuentas.motivo(id)
      if (motivo !== null) return { error: 'sin_sesion', texto: motivo }
      if (!c) return { error: 'no_existe', texto: cuentas.problema() ?? tr('resto.cuenta.noExiste') }
      if (c.tipo === 'suscripcion') return { error: 'sin_sesion', texto: notaSuscripcion() }
      const r = cuentas.paraElMotor(id)
      if (r === null) return { error: 'no_existe', texto: tr('resto.cuenta.noExiste') }
      if ('error' in r) return { error: r.codigo, texto: tr('resto.cuenta.error', { nombre: c.nombre, error: r.error }) }
      if (r.proveedor.modelo === '') return { error: 'mensaje_no_valido', texto: tr('resto.cuenta.sinModelo', { nombre: c.nombre }) }
      const p = r.proveedor
      return {
        id: c.id, nombre: c.nombre, clave: r.clave,
        proveedor: { id: p.id, protocolo: p.protocolo, url: p.url, modelo: p.modelo, contexto: p.contexto, imagenes: p.imagenes ?? false, precio_usd_mtok: p.precio_usd_mtok, cabecera: cabeceraParaMotor(p.cabecera, r.clave), own: OWN_SERVERS.has(p.id) },
      }
    },
  }
}
