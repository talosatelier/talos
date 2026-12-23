// Las pruebas previas de una simulación de tensiones: al cambiar una pieza, lo que se pasó con la de antes ya no vale
// («Se imprime» y «Medidas y masa» de esa pieza, «Se sostiene» del conjunto). Aquí se mira qué se ha quedado viejo y se repite
// con la orden `talos`, tal como se pidió la última vez: la petición está en la carpeta del trabajo (`<estado>/trabajos/<id>/
// peticion.json`). Cada recibo nuevo va al mismo fichero del proyecto, byte a byte como lo dejó TALOS.
//
// Nada se supone: si falta la petición de alguna, o un recibo del proyecto no es el que guardó TALOS, no se empieza; el generador
// dirá qué prueba hay que pasar. Va siguiendo los recibos por sus huellas, igual que `trabajadores/…/generar/proyecto.py`.
//
// Toca el disco del proyecto: corre en su proceso (`cadena-proceso.ts`).

import { createHash, randomBytes } from 'node:crypto'
import { existsSync, readdirSync, readFileSync, realpathSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join, sep } from 'node:path'
import { isDeepStrictEqual } from 'node:util'
import { t as tr, type ClaveSimple } from '../src/idioma/idioma.ts'

export interface Pedido {
  proyecto: string
  conjunto: string
  estado: string
  talos: string
  ejecutores: string | null
}

type Orden = 'se_imprime' | 'medir' | 'simula' | 'aguanta'
/** Como se llama cada prueba en la ventana (`src/dominio/pruebas.ts`). */
const ROTULO: Record<Orden, ClaveSimple> = { se_imprime: 'prueba.se_imprime', medir: 'prueba.medir', simula: 'prueba.simula', aguanta: 'prueba.aguanta' }

interface Entrada { papel: string; ruta: string; sha256: string }
export interface Recibo { orden: string; id_trabajo: string; veredicto: string; mensaje: string; entradas: Entrada[]; generado: string; cargas: string | null }
/** Lo que se manda a `talos lanzar` (talos-peticion/1). */
export interface Peticion { formato: 'talos-peticion/1'; orden: string; entradas: { papel: string; ruta: string }[]; umbrales: Record<string, unknown>; parametros: Record<string, unknown> }

/** Algo que la persona tiene que saber; para la cadena. */
export class Fallo extends Error {}

const MAX_JSON = 16 << 20
const ID = /^[0-9a-f]{64}$/
const sha = (b: Buffer) => createHash('sha256').update(b).digest('hex')
const objeto = (x: unknown): Record<string, unknown> | null => (x !== null && typeof x === 'object' && !Array.isArray(x) ? (x as Record<string, unknown>) : null)

export function leerRecibo(x: unknown): Recibo | null {
  const o = objeto(x)
  const datos = objeto(o?.datos)
  if (!o || o.formato !== 'talos-recibo/1' || !datos || typeof o.orden !== 'string' || typeof o.id_trabajo !== 'string' || !ID.test(o.id_trabajo)) return null
  const cargas = objeto(datos.cargas)?.sha256
  return {
    orden: o.orden, id_trabajo: o.id_trabajo, veredicto: String(o.veredicto), mensaje: typeof o.mensaje === 'string' ? o.mensaje : '',
    entradas: (Array.isArray(o.entradas) ? o.entradas : []).flatMap((v): Entrada[] => {
      const e = objeto(v)
      return e && typeof e.papel === 'string' && typeof e.ruta === 'string' && typeof e.sha256 === 'string' ? [{ papel: e.papel, ruta: e.ruta, sha256: e.sha256 }] : []
    }),
    generado: String(objeto(o.contexto)?.generado ?? ''), cargas: typeof cargas === 'string' ? cargas : null,
  }
}
/** ¿Dio un resultado, bueno o malo? */
const sirve = (r: Recibo) => r.veredicto !== 'no_evaluable' && r.veredicto !== 'rechazado'
const de = (r: Recibo, papel: string) => r.entradas.filter((e) => e.papel === papel)

/** Un fichero de dentro del proyecto: nada que salga de él, tampoco por un enlace. */
class Proyecto {
  private readonly raiz: string
  constructor(raiz: string) {
    this.raiz = realpathSync(raiz)
  }

  camino(ruta: string): string | null {
    if (isAbsolute(ruta) || ruta.split(/[\\/]/).includes('..')) return null
    const c = join(this.raiz, ruta)
    try {
      const carpeta = realpathSync(dirname(c))
      if (carpeta !== this.raiz && !carpeta.startsWith(this.raiz + sep)) return null
      return existsSync(c) && !realpathSync(c).startsWith(this.raiz + sep) ? null : c
    } catch {
      return null
    }
  }

  leer(ruta: string, max = Infinity): Buffer | null {
    const c = this.camino(ruta)
    try {
      const s = c === null ? null : statSync(c)
      return c !== null && s!.isFile() && s!.size <= max ? readFileSync(c) : null
    } catch {
      return null
    }
  }

  huella(ruta: string): string | null {
    const b = this.leer(ruta)
    return b && sha(b)
  }

  json(ruta: string): unknown {
    try {
      return JSON.parse(this.leer(ruta, MAX_JSON)?.toString('utf8') ?? 'null')
    } catch {
      return null
    }
  }

  /** Los recibos del proyecto, el más nuevo primero. */
  recibos(): { ruta: string; r: Recibo }[] {
    const l: { ruta: string; r: Recibo }[] = []
    const mirar = (carpeta: string) => {
      const c = this.camino(carpeta)
      for (const d of c === null ? [] : readdirSync(c, { withFileTypes: true })) {
        const ruta = `${carpeta}/${d.name}`
        if (d.isDirectory() && !d.name.startsWith('.')) mirar(ruta)
        else if (d.isFile() && d.name.endsWith('.json')) {
          const r = leerRecibo(this.json(ruta))
          if (r) l.push({ ruta, r })
        }
      }
    }
    try {
      mirar('recibos')
    } catch {
      // sin carpeta de recibos, o ilegible: los que se hayan leído
    }
    return l.sort((a, b) => (a.r.generado < b.r.generado ? 1 : a.r.generado > b.r.generado ? -1 : 0))
  }

  /** Los `.json` de la raíz. */
  deLaRaiz(): string[] {
    return readdirSync(this.raiz).filter((n) => n.endsWith('.json')).sort()
  }

  /** Pone el fichero entero o no lo pone. */
  poner(ruta: string, b: Buffer): void {
    const c = this.camino(ruta)
    if (c === null) throw new Fallo(tr('resto.cadena.fueraProyecto', { ruta }))
    const temporal = `${c}.${randomBytes(6).toString('hex')}.parcial`
    try {
      writeFileSync(temporal, b, { flag: 'wx' })
      renameSync(temporal, c)
    } catch (e) {
      rmSync(temporal, { force: true })
      throw new Fallo(tr('resto.cadena.noEscribe', { ruta, codigo: (e as NodeJS.ErrnoException).code ?? 'error' }))
    }
  }
}

interface Paso {
  orden: Orden
  /** De qué pieza, para decirlo; null: del conjunto. */
  pieza: string | null
  /** Dónde está su recibo en el proyecto: ahí va el nuevo. */
  ruta: string
  peticion: Peticion
}

const nombreDe = (ruta: string) => ruta.split('/').at(-1)!.replace(/\.[^.]+$/, '')
const casa = (a: string, b: string) => a.normalize('NFC') === b.normalize('NFC')

/**
 * Lo que hay que repetir, en orden, o null si falta con qué hacerlo. `cargas`: las de la «Se sostiene» que valía hasta ahora.
 */
function planear(y: Proyecto, p: Pedido): { pasos: Paso[]; simula: { ruta: string; r: Recibo } } | null {
  const conjunto = `${p.conjunto}.json`
  const recibos = y.recibos()
  const cambiado = (r: Recibo) => r.entradas.some((e) => y.huella(e.ruta) !== e.sha256)
  const suyas = recibos.filter(({ r }) => r.orden === 'simula' && r.cargas !== null && de(r, 'conjunto').some((e) => casa(e.ruta, conjunto)))
  const simula = suyas.find(({ r }) => !cambiado(r)) ?? suyas[0]
  if (!simula) return null
  let completo = true
  const pasos: Paso[] = []
  const anadir = (orden: Orden, ruta: string, r: Recibo, pieza: string | null) => {
    const peticion = peticionDe(y, p.estado, ruta, r, orden)
    if (peticion) pasos.push({ orden, pieza, ruta, peticion })
    else completo = false
  }
  const medidas: Paso[] = []
  for (const { ruta } of de(simula.r, 'medida')) {
    const m = leerRecibo(y.json(ruta))
    const solido = m ? de(m, 'solido') : []
    const impresion = m ? de(m, 'impresion') : []
    if (!m || m.orden !== 'medir' || solido.length !== 1 || impresion.length !== 1) return null
    const hoy = y.huella(solido[0]!.ruta)
    if (hoy === null) return null
    const esDe = (r: Recibo | null, huella: string) => r?.orden === 'se_imprime' && sirve(r) && de(r, 'pieza').length === 1 && de(r, 'pieza')[0]!.sha256 === huella
    // Al día: pesada con la pieza de hoy, y el recibo de su impresión sigue en el proyecto (esté donde esté).
    const suya = [impresion[0]!.ruta, ...recibos.map((x) => x.ruta)].some((x) => y.huella(x) === impresion[0]!.sha256 && esDe(leerRecibo(y.json(x)), solido[0]!.sha256))
    if (solido[0]!.sha256 === hoy && suya && sirve(m)) continue
    const pieza = nombreDe(solido[0]!.ruta)
    const i = leerRecibo(y.json(impresion[0]!.ruta))
    if (!i || i.orden !== 'se_imprime') return null
    if (!esDe(i, hoy)) anadir('se_imprime', impresion[0]!.ruta, i, pieza)
    const antes = pasos.length
    anadir('medir', ruta, m, pieza)
    if (pasos.length > antes) medidas.push(pasos.pop()!)
  }
  pasos.push(...medidas)
  if (pasos.length > 0 || !completo || cambiado(simula.r)) {
    anadir('simula', simula.ruta, simula.r, null)
    // La tabla de materiales la dice la última «Aguanta» con esas cargas: con cargas nuevas, hay que volver a pasarla.
    const aguanta = recibos.find(({ r }) => r.orden === 'aguanta' && de(r, 'cargas').some((e) => e.sha256 === simula.r.cargas))
    if (aguanta && de(aguanta.r, 'materiales').length > 0) anadir('aguanta', aguanta.ruta, aguanta.r, null)
  }
  return completo ? { pasos, simula } : null
}

/** La petición con la que se hizo ese recibo; null si no está, o si el recibo del proyecto no es el que guardó TALOS. */
function peticionDe(y: Proyecto, estado: string, ruta: string, r: Recibo, orden: Orden): Peticion | null {
  const trabajo = join(estado, 'trabajos', r.id_trabajo)
  try {
    // Al poner el nuevo se pierde el del proyecto: solo si dice lo mismo que el que guardó TALOS (puede estar escrito con otros espacios).
    if (!isDeepStrictEqual(JSON.parse(readFileSync(join(trabajo, 'recibo.json'), 'utf8')), y.json(ruta))) return null
    const t = objeto(JSON.parse(readFileSync(join(trabajo, 'peticion.json'), 'utf8')))
    if (t?.formato !== 'talos-trabajo/1' || t.orden !== orden || !Array.isArray(t.entradas)) return null
    const entradas = t.entradas.map((v) => {
      const e = objeto(v)
      if (typeof e?.papel !== 'string' || typeof e.ruta !== 'string') throw new Error('input that cannot be understood')
      return { papel: e.papel, ruta: e.ruta }
    })
    // Los topes `nucleo_…` los pone TALOS: no se piden.
    const umbrales = Object.fromEntries(Object.entries(objeto(t.umbrales) ?? {}).filter(([k]) => !k.startsWith('nucleo_')))
    return { formato: 'talos-peticion/1', orden, entradas, umbrales, parametros: objeto(t.parametros) ?? {} }
  } catch {
    return null
  }
}

export interface Ayuda {
  /** Pasa una prueba con `talos` y devuelve su recibo, o lanza `Fallo` con lo que dijo TALOS. */
  pasar: (p: Peticion) => Promise<Recibo>
  decir: (fase: string, hecho: number, total: number) => void
}

export async function ponerAlDia(p: Pedido, a: Ayuda): Promise<void> {
  const y = new Proyecto(p.proyecto)
  const plan = planear(y, p)
  if (!plan) return
  let { r: simula } = plan.simula
  let donde = cargasDe(y, simula)
  for (const [i, paso] of plan.pasos.entries()) {
    const prueba = tr(ROTULO[paso.orden])
    const que = paso.pieza ? tr('resto.cadena.que', { prueba, pieza: paso.pieza }) : prueba
    const dicho = paso.pieza ? tr('resto.cadena.dichoDe', { prueba, pieza: paso.pieza }) : tr('resto.cadena.dicho', { prueba })
    a.decir(que, i, plan.pasos.length)
    let r: Recibo
    try {
      r = await a.pasar(paso.peticion)
    } catch (e) {
      if (e instanceof Fallo) throw new Fallo(tr('resto.cadena.noRepite', { dicho, error: e.message }))
      throw e
    }
    // Sin resultado no se guarda: se quitaría de en medio el último que valía, y la próxima vez no se sabría por dónde ir.
    if (!sirve(r)) throw new Fallo(tr('resto.cadena.noSirve', { dicho, mensaje: r.mensaje }))
    if (paso.orden === 'simula' && r.cargas === null) throw new Fallo(tr('resto.cadena.sinFuerzas', { dicho, mensaje: r.mensaje }))
    y.poner(paso.ruta, readFileSync(join(p.estado, 'trabajos', r.id_trabajo, 'recibo.json')))
    if (paso.orden !== 'simula') continue
    donde = ponerCargas(y, p, r, donde, simula.cargas)
    simula = r
    // «Aguanta» va con las cargas de ahora, estén donde estén.
    for (const otro of plan.pasos.slice(i + 1)) for (const e of otro.peticion.entradas) if (e.papel === 'cargas') e.ruta = donde
  }
  if (donde === null) ponerCargas(y, p, simula, null, null)
}

/** Dónde están en el proyecto las cargas de esa `simula`, por su huella; null si no están. */
function cargasDe(y: Proyecto, simula: Recibo): string | null {
  const nombradas = y.recibos().flatMap(({ r }) => de(r, 'cargas').map((e) => e.ruta))
  return [...nombradas, ...y.deLaRaiz()].find((r) => y.huella(r) === simula.cargas) ?? null
}

/** Copia las cargas del trabajo al proyecto: donde estaban las de antes o, si no, en la raíz con un nombre que no pise nada. */
function ponerCargas(y: Proyecto, p: Pedido, simula: Recibo, donde: string | null, deAntes: string | null): string {
  let b: Buffer
  try {
    b = readFileSync(join(p.estado, 'trabajos', simula.id_trabajo, 'salida', 'cargas.json'))
  } catch {
    throw new Fallo(tr('resto.cadena.cargasNoEstan'))
  }
  if (sha(b) !== simula.cargas) throw new Fallo(tr('resto.cadena.cargasOtras'))
  let ruta = donde !== null && y.huella(donde) === deAntes ? donde : null
  for (let n = 1; ruta === null; n++) {
    const r = `cargas_${p.conjunto}${n === 1 ? '' : `_${n}`}.json`
    if (y.huella(r) === null && y.camino(r) !== null) ruta = r
  }
  y.poner(ruta, b)
  return ruta
}
