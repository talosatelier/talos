// Ajustes → Cuentas, sin React: pedir al lanzador lo de las cuentas (`proveedores.listar`, `cuentas.listar`, `cuenta.comprobar`,
// `cuenta.guardar`, `cuenta.borrar`, `modelos.locales`; MOTOR.md §1), leer lo que contesta, qué pide cada proveedor y qué se
// manda. La clave solo vive en el estado del formulario y en el mensaje que la lleva: aquí no se guarda, no se apunta en
// ningún registro y ningún texto que se enseña la lleva (lo que contesta el lanzador ya viene sin ella, y se le quita otra vez).
import type {
  CampoProveedor, ComprobacionCuenta, CuentaDeLista, ModeloLocal, ModelosLocales, OpcionesCuenta, Peticion, ProveedorDeLista, PuenteAgentes, SaldoCuenta,
} from '../api/agentes.ts'
import { miles, numero, numeroFijo, t } from '../idioma/idioma.ts'
import { nombreDeProveedor } from './textos.ts'

// ---------------------------------------------------------------- ir a la sección desde fuera

/** Dónde se abre la sección: la lista, «Añadir cuenta» (elegir proveedor) o la lista bajada hasta «Modelos del equipo». */
export type Destino = 'lista' | 'elegir' | 'modelos'

let pedido: Destino | null = null
const alPedir = new Set<() => void>()

/** Lo piden la columna de la izquierda («+» y «Modelos del equipo»): la hoja de ajustes se abre en Cuentas, ahí. */
export function irACuentas(d: Destino): void {
  pedido = d
  for (const f of [...alPedir]) f()
}
export function alPedirCuentas(f: () => void): () => void {
  alPedir.add(f)
  return () => {
    alPedir.delete(f)
  }
}
/** El destino pedido, una vez: quien lo toma lo deja vacío. */
export function tomarDestino(): Destino | null {
  const d = pedido
  pedido = null
  return d
}

/** Se ha guardado o borrado una cuenta: la columna vuelve a leer la lista (y elige la nueva para los agentes nuevos). */
const alCambiar = new Set<(nueva: string | null) => void>()
export function avisarCambioDeCuentas(nueva: string | null): void {
  for (const f of [...alCambiar]) f(nueva)
}
export function alCambiarCuentas(f: (nueva: string | null) => void): () => void {
  alCambiar.add(f)
  return () => {
    alCambiar.delete(f)
  }
}

/** Se está guardando una cuenta: hasta que se sepa cómo acaba no se cancela, no se cierra la hoja y no se guarda otra. */
let guardando = false
const alGuardando = new Set<() => void>()
export const guardandoCuenta = (): boolean => guardando
export function ponerGuardando(si: boolean): void {
  guardando = si
  for (const f of [...alGuardando]) f()
}
export function suscribirGuardando(f: () => void): () => void {
  alGuardando.add(f)
  return () => {
    alGuardando.delete(f)
  }
}

// ---------------------------------------------------------------- pedir al lanzador

type SinId<T> = T extends unknown ? Omit<T, 'id'> : never
export type Contestado<T> = { ok: true; dato: T } | { ok: false; codigo: string; texto: string }

/** Más que el plazo del lanzador (10 s al proveedor; con una dirección de la página se espera el plazo entero). */
export const PLAZO_MS = 30_000
let numeroPeticion = 0

function contestado<T>(r: unknown, leer: (x: unknown) => T | null): Contestado<T> {
  const o = r as { ok?: unknown; dato?: unknown; error?: { codigo?: unknown; texto?: unknown } } | null
  if (o?.ok === true) {
    const d = leer(o.dato)
    return d === null ? { ok: false, codigo: 'raro', texto: t('cuentas.raro') } : { ok: true, dato: d }
  }
  if (o?.ok === false && o.error && typeof o.error.texto === 'string') return { ok: false, codigo: typeof o.error.codigo === 'string' ? o.error.codigo : 'interno', texto: o.error.texto }
  return { ok: false, codigo: 'raro', texto: t('cuentas.raro') }
}

/**
 * Una petición al lanzador y su respuesta leída con `leer`. Nunca lanza: si el puente falla, no contesta a tiempo o contesta
 * algo que no se entiende, lo dice. Del fallo solo se apunta el tipo de petición (el mensaje puede llevar la clave).
 * `alLlegarTarde`: lo pedido se hizo, pero se contestó después del plazo (ya se había dicho «no ha contestado»).
 */
export async function pedir<T>(puente: PuenteAgentes, p: SinId<Peticion>, leer: (x: unknown) => T | null, plazoMs = PLAZO_MS, alLlegarTarde?: (dato: T) => void): Promise<Contestado<T>> {
  const id = `cuentas-${++numeroPeticion}`
  let reloj: ReturnType<typeof setTimeout> | undefined
  try {
    const respuesta = Promise.resolve(puente.pedir({ ...p, id } as Peticion))
    const r = await Promise.race([
      respuesta,
      new Promise<null>((listo) => { reloj = setTimeout(() => listo(null), plazoMs) }),
    ])
    if (r === null) {
      if (alLlegarTarde) {
        void respuesta.then((x) => {
          const c = contestado(x, leer)
          if (c.ok) alLlegarTarde(c.dato)
        }).catch(() => undefined)
      }
      return { ok: false, codigo: 'no_contesta', texto: t('cuentas.noContesta') }
    }
    return contestado(r, leer)
  } catch {
    console.warn('[talos] accounts: the app did not reply to', p.tipo)
    return { ok: false, codigo: 'no_contesta', texto: t('cuentas.noContesta') }
  } finally {
    clearTimeout(reloj)
  }
}

// ---------------------------------------------------------------- leer lo que contesta

type O = Record<string, unknown>
const objeto = (v: unknown): O | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as O) : null)
const txt = (v: unknown): v is string => typeof v === 'string'
const numONull = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const boolONull = (v: unknown): boolean | null => (typeof v === 'boolean' ? v : null)
const CAMPOS: readonly CampoProveedor[] = ['clave', 'clave_opcional', 'acceso', 'espacio', 'url', 'url_local', 'protocolo']

/** La lista de `proveedores.listar`. Un proveedor mal formado no sale; una lista que no es lista, null. */
export function leerProveedores(dato: unknown): ProveedorDeLista[] | null {
  if (!Array.isArray(dato)) return null
  return dato.flatMap((v): ProveedorDeLista[] => {
    const p = objeto(v)
    if (!p || !txt(p.id) || !txt(p.nombre) || !txt(p.datos) || !['nube', 'equipo', 'otro'].includes(p.grupo as string)) return []
    if (!Array.isArray(p.campos) || p.campos.some((c) => !CAMPOS.includes(c as CampoProveedor))) return []
    const accesos = (Array.isArray(p.accesos) ? p.accesos : []).flatMap((x) => {
      const a = objeto(x)
      return a && txt(a.id) && txt(a.nombre) ? [{ id: a.id, nombre: a.nombre, ...(txt(a.nota) ? { nota: a.nota } : {}), se_comprueba: a.se_comprueba === true, espacio: a.espacio === true }] : []
    })
    const modelos = (Array.isArray(p.modelos) ? p.modelos : []).flatMap((x) => {
      const m = objeto(x)
      if (!m || !txt(m.id)) return []
      const pr = objeto(m.precio_usd_mtok)
      return [{
        id: m.id, contexto: numONull(m.contexto), imagenes: boolONull(m.imagenes),
        precio_usd_mtok: { entrada: numONull(pr?.entrada), salida: numONull(pr?.salida), cache_leida: numONull(pr?.cache_leida) }, ...(txt(m.nota) ? { nota: m.nota } : {}),
      }]
    })
    return [{
      id: p.id, nombre: p.nombre, grupo: p.grupo as ProveedorDeLista['grupo'], protocolo: p.protocolo === 'anthropic' || p.protocolo === 'openai' ? p.protocolo : null,
      campos: p.campos as CampoProveedor[], accesos, modelos, datos: p.datos, ...(txt(p.aviso) ? { aviso: p.aviso } : {}),
      se_comprueba: p.se_comprueba === true, sin_probar: p.sin_probar !== false, fuente: txt(p.fuente) ? p.fuente : '',
    }]
  })
}

/** `cuentas.listar`, sin la sesión de Claude Code (no sirve para el motor: tiene su apartado aparte). */
export function leerCuentas(dato: unknown): CuentaDeLista[] | null {
  if (!Array.isArray(dato)) return null
  return dato.flatMap((v): CuentaDeLista[] => {
    const c = objeto(v)
    if (!c || !txt(c.id) || !txt(c.nombre) || (c.tipo !== 'clave_api' && c.tipo !== 'proveedor')) return []
    return [{ id: c.id, nombre: c.nombre, tipo: c.tipo, proveedor: txt(c.proveedor) ? c.proveedor : null, modelo: txt(c.modelo) ? c.modelo : null, para_lanzar: c.para_lanzar === true, comprobada: boolONull(c.comprobada), ...(txt(c.nota) ? { nota: c.nota } : {}) }]
  })
}

function leerSaldo(v: unknown): SaldoCuenta[] {
  if (!Array.isArray(v)) return []
  return v.flatMap((x) => {
    const s = objeto(x)
    return s && txt(s.moneda) && numONull(s.cantidad) !== null && (s.que === 'saldo' || s.que === 'limite_de_la_clave') ? [{ moneda: s.moneda, cantidad: s.cantidad as number, que: s.que }] : []
  })
}

export function leerComprobacion(dato: unknown): ComprobacionCuenta | null {
  const c = objeto(dato)
  if (!c || !txt(c.texto) || (c.vale !== true && c.vale !== false && c.vale !== null)) return null
  const motivo = c.motivo === 'sin_llamada' || c.motivo === 'no_contesta' || c.motivo === 'raro' ? c.motivo : undefined
  return { vale: c.vale, texto: c.texto, ...(motivo ? { motivo } : {}), ...(Array.isArray(c.modelos) ? { modelos: c.modelos.filter(txt) } : {}), ...(Array.isArray(c.saldo) ? { saldo: leerSaldo(c.saldo) } : {}), ...(c.sin_saldo === true ? { sin_saldo: true as const } : {}) }
}

export function leerLocales(dato: unknown): ModelosLocales | null {
  const l = objeto(dato)
  if (!l || typeof l.en_marcha !== 'boolean' || !txt(l.texto) || !Array.isArray(l.modelos)) return null
  const modelos = l.modelos.flatMap((x): ModeloLocal[] => {
    const m = objeto(x)
    if (!m || !txt(m.id)) return []
    return [{
      id: m.id, en_equipo: m.en_equipo !== false, contexto: numONull(m.contexto), contexto_cargado: numONull(m.contexto_cargado), contexto_maximo: numONull(m.contexto_maximo), imagenes: boolONull(m.imagenes), tamano_bytes: numONull(m.tamano_bytes),
      parametros: txt(m.parametros) ? m.parametros : null, cuantizacion: txt(m.cuantizacion) ? m.cuantizacion : null, aviso: txt(m.aviso) ? m.aviso : null,
    }]
  })
  return { en_marcha: l.en_marcha, texto: l.texto, modelos }
}

export function leerGuardada(dato: unknown): { cuenta: CuentaDeLista; comprobacion: ComprobacionCuenta | null } | null {
  const g = objeto(dato)
  const c = leerCuentas([g?.cuenta])?.[0]
  return c ? { cuenta: c, comprobacion: leerComprobacion(g?.comprobacion) } : null
}

export const leerNada = (): true => true

// ---------------------------------------------------------------- el formulario

/** Las direcciones de serie de los del equipo (las de `proveedores.json`; lo mira una prueba). La página solo las enseña. */
export const DIRECCION_DE_SERIE: Readonly<Record<string, string>> = { ollama: 'http://localhost:11434', lmstudio: 'http://localhost:1234' }
export const LOCALES = ['ollama', 'lmstudio'] as const
export type Local = (typeof LOCALES)[number]
export const esLocal = (id: string): id is Local => (LOCALES as readonly string[]).includes(id)

// Las mismas formas que mira el lanzador (validar.ts y proveedores.ts; lo mira una prueba): lo que no las cumple no se manda.
export const RE_CLAVE = /^[\x21-\x7e]{8,400}$/
export const RE_ID_MODELO = /^[A-Za-z0-9~][A-Za-z0-9._:/@~+-]{0,127}$/
const RE_ID_MODELO_COMPATIBLE = /^(?!.*\p{Default_Ignorable_Code_Point})[\p{L}\p{N}~/.\\([](?:[\p{L}\p{M}\p{N}._:/@~+()[\]\\ -]{0,198}[\p{L}\p{M}\p{N}._:/@~+()[\]\\-])?$/u
/** In `compatible`, the name can be a path (llama.cpp, vLLM). */
export const modelIdPattern = (id: string): RegExp => (id === 'compatible' ? RE_ID_MODELO_COMPATIBLE : RE_ID_MODELO)
export const RE_ESPACIO = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f]/
export const MAX_NOMBRE = 60

export type Protocolo = 'anthropic' | 'openai'
export interface Formulario { nombre: string; acceso: string; espacio: string; url: string; protocolo: Protocolo; clave: string; modelo: string }
export type CampoFormulario = keyof Formulario

export function formularioDe(p: ProveedorDeLista): Formulario {
  return { nombre: nombreDeProveedor(p).slice(0, MAX_NOMBRE), acceso: p.accesos[0]?.id ?? '', espacio: '', url: DIRECCION_DE_SERIE[p.id] ?? '', protocolo: 'openai', clave: '', modelo: p.modelos[0]?.id ?? '' }
}

/**
 * The model the form is left with once the program of this computer says which ones it has: the chosen one, or the first that is here.
 * `asked`: the one the form was opened for («Add with Ollama»); if it is not there, it is said, and no other is chosen in its place.
 */
export function localChoice(chosen: string, asked: string | undefined, models: readonly { id: string; en_equipo: boolean }[]): { model: string; missing: boolean } {
  if (models.some((m) => m.id === chosen)) return { model: chosen, missing: false }
  if (asked !== undefined && chosen === asked) return { model: asked, missing: true }
  return { model: (models.find((m) => m.en_equipo) ?? models[0])?.id ?? '', missing: false }
}

export const pide = (p: ProveedorDeLista, c: CampoProveedor): boolean => p.campos.includes(c)
export const accesoElegido = (p: ProveedorDeLista, f: Formulario) => p.accesos.find((a) => a.id === f.acceso) ?? null
export const pideEspacio = (p: ProveedorDeLista, f: Formulario): boolean => pide(p, 'espacio') && (accesoElegido(p, f) as { espacio?: boolean } | null)?.espacio === true
/** Si hay una llamada para comprobar la clave (la del acceso elegido, si tiene accesos). */
export const seComprueba = (p: ProveedorDeLista, f: Formulario): boolean => (p.accesos.length > 0 ? (accesoElegido(p, f)?.se_comprueba ?? false) : p.se_comprueba)
export const llevaClave = (p: ProveedorDeLista): boolean => pide(p, 'clave') || pide(p, 'clave_opcional')

export type Mandar = { ok: true; clave?: string; opciones?: OpcionesCuenta; nombre: string; modelo: string } | { ok: false; mal: Partial<Record<CampoFormulario, string>> }

/**
 * Lo que se manda al lanzador con lo escrito: la clave y las opciones que pide ese proveedor, sin espacios alrededor y sin
 * campos vacíos. `guardar`: además el nombre y el modelo. Lo que no tiene la forma que acepta el lanzador se dice en su campo.
 */
export function paraMandar(p: ProveedorDeLista, f: Formulario, guardar: boolean): Mandar {
  const mal: Partial<Record<CampoFormulario, string>> = {}
  const opciones: OpcionesCuenta = {}
  const nombre = f.nombre.trim()
  if (guardar && (nombre === '' || nombre.length > MAX_NOMBRE || CONTROL.test(nombre))) mal.nombre = t('cuentas.mal.nombre')
  const clave = f.clave.trim()
  if (pide(p, 'clave') || (pide(p, 'clave_opcional') && clave !== '')) {
    if (!RE_CLAVE.test(clave)) mal.clave = t('cuentas.mal.clave')
  }
  if (pide(p, 'acceso')) opciones.acceso = f.acceso
  if (pideEspacio(p, f)) {
    if (RE_ESPACIO.test(f.espacio.trim())) opciones.espacio = f.espacio.trim()
    else mal.espacio = t('cuentas.mal.espacio')
  }
  const url = f.url.trim()
  if (pide(p, 'url')) {
    if (url === '' || /\s/.test(url) || url.length > 300) mal.url = t('cuentas.mal.direccion')
    else opciones.url = url
  } else if (pide(p, 'url_local') && url !== '' && url !== DIRECCION_DE_SERIE[p.id]) {
    if (/\s/.test(url) || url.length > 300) mal.url = t('cuentas.mal.direccion')
    else opciones.url = url
  }
  if (pide(p, 'protocolo')) opciones.protocolo = f.protocolo
  const modelo = f.modelo.trim()
  if (guardar && !modelIdPattern(p.id).test(modelo)) mal.modelo = modelo === '' ? t('cuentas.mal.modelo') : t(p.id === 'compatible' ? 'cuentas.mal.modelPath' : 'cuentas.mal.modeloNombre')
  if (Object.keys(mal).length > 0) return { ok: false, mal }
  return { ok: true, nombre, modelo, ...(clave !== '' && llevaClave(p) ? { clave } : {}), ...(Object.keys(opciones).length > 0 ? { opciones } : {}) }
}

/** Quita la clave de un texto que se va a enseñar, por si acaso (el lanzador ya la quita). */
export function sinClave(texto: string, clave: string): string {
  const k = clave.trim()
  return k.length >= 8 ? texto.split(k).join('•••') : texto
}

// ---------------------------------------------------------------- cómo se dice cada cosa

/** Contexto en corto: «1 M», «128k», «4096». */
export function contextoCorto(n: number): string {
  if (n >= 1_000_000) return `${numero(n / 1_000_000, 1)} M`
  if (n >= 10_000) return `${numero(n / 1000, 0)}k`
  return String(n)
}

const precioDe = (m: ProveedorDeLista['modelos'][number]): string | null =>
  m.precio_usd_mtok.entrada !== null && m.precio_usd_mtok.salida !== null ? t('cuentas.modelo.precio', { entrada: numeroFijo(m.precio_usd_mtok.entrada, 2), salida: numeroFijo(m.precio_usd_mtok.salida, 2) }) : null
export const sinPrecio = (m: ProveedorDeLista['modelos'][number] | undefined): boolean => !m || m.precio_usd_mtok.entrada === null || m.precio_usd_mtok.salida === null

/** Un modelo de la lista en una línea: «deepseek-flash · 1 M de contexto · ve imágenes · 0,30 / 1,20 USD por millón». */
export function lineaDeModelo(m: ProveedorDeLista['modelos'][number]): string {
  const partes = [m.id]
  if (m.contexto !== null) partes.push(t('cuentas.modelo.contexto', { n: contextoCorto(m.contexto) }))
  if (m.imagenes !== null) partes.push(m.imagenes ? t('cuentas.modelo.imagenes') : t('cuentas.modelo.sinImagenes'))
  partes.push(precioDe(m) ?? t('cuentas.modelo.sinPrecio'))
  return partes.join(' · ')
}

/** Los modelos para elegir: los de la lista del proveedor; si no trae ninguno, los que dio «Comprobar». */
export function modelosParaElegir(p: ProveedorDeLista, comprobados: readonly string[] | null): { id: string; texto: string }[] {
  if (p.modelos.length > 0) return p.modelos.map((m) => ({ id: m.id, texto: lineaDeModelo(m) }))
  return (comprobados ?? []).filter((id) => modelIdPattern(p.id).test(id)).map((id) => ({ id, texto: id }))
}

export function lineaDeSaldo(s: SaldoCuenta): string {
  const v = { cantidad: numeroFijo(s.cantidad, 2), moneda: s.moneda }
  return s.que === 'saldo' ? t('cuentas.saldo', v) : t('cuentas.limiteClave', v)
}

/** Lo que se dice de una cuenta debajo de su nombre: por qué no se puede usar, o contexto y precio del modelo y por qué no está comprobada. */
export function lineaDeCuenta(c: CuentaDeLista, p: ProveedorDeLista | null): string {
  if (c.tipo === 'clave_api') return t('cuentas.fila.antesTexto')
  if (!c.para_lanzar && c.nota) return c.nota
  if (!p) return ''
  const partes: string[] = []
  if (c.comprobada === false && p.grupo !== 'equipo') partes.push(t('cuentas.fila.sinLlamada', { proveedor: nombreDeProveedor(p) }))
  const m = p.modelos.find((x) => x.id === c.modelo)
  const dato = [m?.contexto ? t('cuentas.fila.contexto', { contexto: contextoCorto(m.contexto) }) : null, m && !sinPrecio(m) ? t('cuentas.fila.precio', { entrada: numeroFijo(m.precio_usd_mtok.entrada!, 2), salida: numeroFijo(m.precio_usd_mtok.salida!, 2) }) : null].filter(Boolean)
  if (dato.length > 0) partes.push(`${dato.join('; ')}.`)
  if (p.grupo !== 'equipo' && sinPrecio(m)) partes.push(t('cuentas.fila.sinPrecio'))
  return partes.join(' ')
}

/** Tamaño de un modelo: «3,3 GB». */
export const tamanoModelo = (bytes: number): string => t('cuentas.equipo.gb', { n: numero(bytes / 1e9, 1) })

/** Lo de un modelo del equipo para su fila: tamaño, contexto y dónde corre. */
export function filaDeLocal(m: ModeloLocal): { tamano: string; contexto: string } {
  const tamano = m.en_equipo ? [m.tamano_bytes !== null ? tamanoModelo(m.tamano_bytes) : null, m.parametros, m.cuantizacion].filter(Boolean).join(' · ') || '—' : '—'
  const contexto = !m.en_equipo ? '—' : m.contexto_cargado !== null ? t('cuentas.equipo.cargado', { n: miles(m.contexto_cargado) }) : m.contexto !== null ? miles(m.contexto) : m.contexto_maximo !== null ? t('cuentas.equipo.maximo', { n: miles(m.contexto_maximo) }) : t('cuentas.equipo.alCargar')
  return { tamano, contexto }
}

/** El nombre del servidor de una dirección («localhost:11434»), para decir dónde no contesta. */
export function hostDe(url: string): string {
  try {
    return new URL(url).host
  } catch {
    return url
  }
}
