// Doble de las cuentas del motor, SOLO PARA PRUEBAS del lanzador: lee `cuentas.json` por su cuenta y deja poner una lista de
// proveedores de pega (con precio) sin tocar `proveedores.json`. La aplicación usa `cuentasDelMotor` (`electron/lanzador/cuenta-motor.ts`),
// montado sobre `Cuentas.paraElMotor` (M2). Era el doble de M3 mientras M2 no estaba.

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Cifrador } from '../electron/lanzador/cuentas.ts'
import type { CuentasDelMotor, FalloCuenta } from '../electron/lanzador/cuenta-motor.ts'
import type { ProveedorDelMotor } from '../electron/lanzador/motor-flujo.ts'
import { leerEditable, textoDeRoto } from '../electron/lanzador/procesos.ts'

/** Una entrada de la lista fija, en lo que el doble necesita. `pide_clave` falso: un modelo del equipo. */
export interface ProveedorDoble {
  nombre: string
  protocolo: 'anthropic' | 'openai'
  /** null: la da la cuenta (`opciones.url`), solo `local` y `compatible`. */
  url: string | null
  cabecera: 'bearer' | 'x-api-key'
  pide_clave: boolean
  /** Solo `127.0.0.1`, `localhost` o `::1` en `opciones.url`. */
  solo_equipo: boolean
  modelo_de_serie: string | null
  modelos: { id: string; contexto: number | null; imagenes: boolean; precio_usd_mtok: ProveedorDelMotor['precio_usd_mtok'] }[]
}

/**
 * La lista mínima del doble, solo lo que hace falta para probar el lanzador y para un modelo del equipo. Sin precios: un precio
 * que no sale de la página oficial es null (§2), y la lista con fuentes es de M2. URLs de la investigación U8, fuera del repo (tabla
 * resumen y §5), leídas el 20-12-2026, sin probar con una clave.
 */
export const PROVEEDORES_DOBLE: Readonly<Record<string, ProveedorDoble>> = {
  // https://platform.claude.com/docs/en/api/models/list (la URL base es la de esa llamada)
  anthropic: { nombre: 'Anthropic', protocolo: 'anthropic', url: 'https://api.anthropic.com', cabecera: 'x-api-key', pide_clave: true, solo_equipo: false, modelo_de_serie: 'claude-opus-5-5', modelos: [] },
  // https://docs.ollama.com/integrations/claude-code
  ollama: { nombre: 'Ollama (en este equipo)', protocolo: 'anthropic', url: 'http://localhost:11434', cabecera: 'bearer', pide_clave: false, solo_equipo: true, modelo_de_serie: null, modelos: [] },
  // https://lmstudio.ai/docs/integrations/claude-code
  lmstudio: { nombre: 'LM Studio (en este equipo)', protocolo: 'anthropic', url: 'http://localhost:1234', cabecera: 'bearer', pide_clave: false, solo_equipo: true, modelo_de_serie: null, modelos: [] },
  local: { nombre: 'Otro servidor de este equipo', protocolo: 'openai', url: null, cabecera: 'bearer', pide_clave: false, solo_equipo: true, modelo_de_serie: null, modelos: [] },
  compatible: { nombre: 'Compatible (URL a mano)', protocolo: 'openai', url: null, cabecera: 'bearer', pide_clave: true, solo_equipo: false, modelo_de_serie: null, modelos: [] },
}

const FORMATO = 'talos-cuentas/1'
const EQUIPO = new Set(['127.0.0.1', 'localhost', '[::1]', '::1'])

/** `opciones.url` de una cuenta `local` o `compatible` (§1): http o https, sin usuario ni contraseña; `local`, solo de este equipo. */
export function urlDeCuenta(v: unknown, soloEquipo: boolean): string | null {
  if (typeof v !== 'string' || v.length > 2000) return null
  let u: URL
  try {
    u = new URL(v)
  } catch {
    return null
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null
  if (u.username !== '' || u.password !== '') return null
  if (soloEquipo && !EQUIPO.has(u.hostname)) return null
  return u.toString().replace(/\/$/, '')
}

const TEXTO_SUSCRIPCION = 'La sesión de Claude Code no sirve para el motor de TALOS: las condiciones de Anthropic solo dejan usar la suscripción desde sus programas. Para usar Claude Code con TALOS, conéctalo desde Ajustes → «Usar TALOS desde tu agente».'

/**
 * El doble: lee `cuentas.json` (la misma carpeta y el mismo formato que `cuentas.ts`) y descifra la clave con el mismo
 * cifrador. `clave_api` (la de hoy) se lee como `proveedor: anthropic`. Lo que no entiende no lo ofrece.
 */
export function cuentasDelMotorDoble(dir: string, cifrador: Cifrador | null, proveedores: Readonly<Record<string, ProveedorDoble>> = PROVEEDORES_DOBLE): CuentasDelMotor {
  const ruta = join(dir, 'cuentas.json')
  type Leida = { id: string; nombre: string; tipo: string; proveedor: string | null; modelo: string | null; opciones: Record<string, unknown> }
  const leidas = (): Leida[] | FalloCuenta => {
    const l = leerEditable(ruta, FORMATO, 'cuentas')
    if (l.estado === 'roto') return { error: 'interno', texto: textoDeRoto(ruta) }
    if (l.estado !== 'ok') return []
    return l.lista.flatMap((c): Leida[] => {
      const o = c as Record<string, unknown> | null
      if (!o || typeof o.id !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,39}$/.test(o.id) || typeof o.nombre !== 'string') return []
      const opciones = o.opciones !== null && typeof o.opciones === 'object' && !Array.isArray(o.opciones) ? (o.opciones as Record<string, unknown>) : {}
      const modelo = typeof o.modelo === 'string' && o.modelo !== '' && o.modelo.length <= 200 ? o.modelo : null
      if (o.tipo === 'clave_api') return [{ id: o.id, nombre: o.nombre.slice(0, 200), tipo: 'clave_api', proveedor: 'anthropic', modelo, opciones }]
      if (o.tipo === 'proveedor' && typeof o.proveedor === 'string' && Object.hasOwn(proveedores, o.proveedor)) {
        return [{ id: o.id, nombre: o.nombre.slice(0, 200), tipo: 'proveedor', proveedor: o.proveedor, modelo, opciones }]
      }
      // La sesión de Claude Code se lee para poder decir por qué no vale; no se ofrece. Lo que no se entiende, tampoco.
      if (o.tipo === 'suscripcion') return [{ id: o.id, nombre: o.nombre.slice(0, 200), tipo: 'suscripcion', proveedor: null, modelo, opciones }]
      return []
    })
  }
  const clave = (id: string): string | null => {
    if (!cifrador?.disponible()) return null
    try {
      return cifrador.descifrar(readFileSync(join(dir, 'claves', `${id}.bin`)))
    } catch {
      return null
    }
  }
  return {
    listar() {
      const l = leidas()
      return Array.isArray(l) ? l.filter((c) => c.tipo !== 'suscripcion').map(({ id, nombre, tipo, proveedor }) => ({ id, nombre, tipo, proveedor })) : []
    },
    paraMotor(id) {
      if (id === 'suscripcion') return { error: 'sin_sesion', texto: TEXTO_SUSCRIPCION }
      const l = leidas()
      if (!Array.isArray(l)) return l
      const c = l.find((x) => x.id === id)
      if (!c) return { error: 'no_existe', texto: 'Esa cuenta no existe.' }
      if (c.tipo === 'suscripcion') return { error: 'sin_sesion', texto: TEXTO_SUSCRIPCION }
      const p = proveedores[c.proveedor!]!
      const url = p.url ?? urlDeCuenta(c.opciones.url, p.solo_equipo)
      if (url === null) return { error: 'mensaje_no_valido', texto: p.solo_equipo ? `La cuenta «${c.nombre}» no tiene una dirección válida de este equipo (http://localhost:…).` : `La cuenta «${c.nombre}» no tiene una dirección válida (http o https, sin usuario ni contraseña).` }
      const modelo = c.modelo ?? p.modelo_de_serie
      if (modelo === null) return { error: 'mensaje_no_valido', texto: `La cuenta «${c.nombre}» no dice con qué modelo trabajar.` }
      const protocolo = c.proveedor === 'compatible' || c.proveedor === 'local' ? (c.opciones.protocolo === 'anthropic' ? 'anthropic' : 'openai') : p.protocolo
      const m = p.modelos.find((x) => x.id === modelo)
      const contexto = typeof c.opciones.contexto === 'number' && Number.isInteger(c.opciones.contexto) && c.opciones.contexto > 0 ? c.opciones.contexto : (m?.contexto ?? null)
      let k: string | null = null
      if (p.pide_clave) {
        k = clave(c.id)
        if (k === null) return { error: 'sin_sesion', texto: cifrador?.disponible() ? `No se puede leer la clave guardada de «${c.nombre}» (¿ha cambiado el almacén del sistema?). Bórrala y vuelve a ponerla.` : 'Este equipo no tiene un almacén seguro de claves disponible: no se puede leer la clave guardada.' }
      }
      return {
        id: c.id, nombre: c.nombre, clave: k,
        proveedor: { id: c.proveedor!, protocolo, url, modelo, contexto, imagenes: m?.imagenes ?? false, precio_usd_mtok: m?.precio_usd_mtok ?? null, cabecera: k === null ? null : p.cabecera, own: ['ollama', 'lmstudio', 'local', 'compatible'].includes(c.proveedor!) },
      }
    },
  }
}
