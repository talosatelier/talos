// Lo que toca el disco del proyecto, en otro proceso y con plazo. Un disco que no contesta (de red caído, un montaje FUSE
// parado) deja colgado a quien lo toque: si fuera la aplicación, se pararía entera, y con ella la vigilancia de los agentes.
// Es lo mismo que `electron/comprobacion.ts` hace al abrir un proyecto, aquí para el lanzador y sin Electron.

import { spawn, type ChildProcess } from 'node:child_process'
import type { FotoGuardada } from '../../src/api/agentes.ts'
import type { CatalogoInterno } from './catalogo.ts'
import type { FotoLeida, FotoPedida, Guardadas } from './fotos.ts'
import type { Orden } from './perfil.ts'
import type { Preparado } from './preparar.ts'
import type { Raiz, RaizVista, Sitio } from './sitios.ts'
import { idioma, t as tr } from '../../src/idioma/idioma.ts'

export type PedidoAparte =
  | { que: 'proyecto'; carpeta: string; estado: string | null }
  | { que: 'estado'; estado: string }
  | { que: 'preparar'; proyecto: string; habilidad: string; soloHabilidad?: boolean }
  | { que: 'guardarFotos'; proyecto: string; fotos: FotoPedida[]; encargo: boolean; cuando: string }
  | { que: 'quitarFotos'; proyecto: string; creadas: string[]; rutas: string[] }
  | { que: 'leerFoto'; proyecto: string; foto: FotoGuardada; maximo: number }
  | { que: 'catalogo'; home: string; proyecto: string | null; habilidadTalos: string | null }
  | { que: 'mirar'; proyecto: string | null; casa: string | null; temporal: string }
  | { que: 'ver'; raices: Raiz[] }
  | { que: 'limpiar'; sitios: Sitio[]; temporales: string[] }
/** De un sitio (por su clave) o una carpeta temporal ya limpios, lo que se ha dejado por duda. */
export type Limpiado = [de: string, dudas: string[]]
export interface RespuestaAparte {
  proyecto: { carpeta: string; estado: string | null } | null
  /** La carpeta de estado, creada si no estaba; null si no se puede. */
  estado: string | null
  preparar: Preparado
  guardarFotos: Guardadas
  quitarFotos: null
  leerFoto: FotoLeida
  catalogo: Omit<CatalogoInterno, 'rechazados'> & { rechazados: [string, string][] }
  mirar: RaizVista[] | null
  ver: RaizVista[]
}

/** No ha contestado a tiempo (o no ha podido): no se sabe qué hay en ese disco. */
export class SinRespuesta extends Error {}

export class Aparte {
  private readonly orden: Orden
  private readonly plazoMs: number
  private readonly vivos = new Set<ChildProcess>()
  /** Lo que se pidió y sigue colgado: lo mismo otra vez contesta enseguida que no, sin lanzar otro. */
  private readonly colgados = new Set<string>()
  /** Unas fotos grandes en un disco lento (una memoria USB) tardan más que mirar una carpeta. */
  private static readonly VECES: Partial<Record<PedidoAparte['que'], number>> = { guardarFotos: 4 }

  constructor(orden: Orden, plazoMs: number) {
    this.orden = orden
    this.plazoMs = plazoMs
  }

  async pedir<P extends Exclude<PedidoAparte, { que: 'limpiar' }>>(p: P): Promise<RespuestaAparte[P['que']]> {
    const { lineas, error } = await this.correr(p)
    if (error) throw error
    return lineas[0] as RespuestaAparte[P['que']]
  }

  /** Limpia por orden. Si un disco no contesta a mitad, lo hecho hasta ahí vale, y `error` dice por qué no siguió. */
  async limpiar(sitios: Sitio[], temporales: string[]): Promise<{ hechos: Limpiado[]; error: Error | null }> {
    const { lineas, error } = await this.correr({ que: 'limpiar', sitios, temporales })
    return { hechos: lineas as Limpiado[], error }
  }

  /** Lo que escribe el proceso, una línea JSON por cosa, hasta que acaba o vence el plazo. */
  private correr(p: PedidoAparte): Promise<{ lineas: unknown[]; error: Error | null }> {
    const entrada = JSON.stringify(p)
    // Unas fotos pesan megas: lo que se apunta de ese pedido es su carpeta.
    const pedido = p.que === 'guardarFotos' ? `${p.que} ${p.proyecto}` : entrada
    return new Promise((ok) => {
      const decir = (error: Error | null, salida = '') => ok({ lineas: salida.split('\n').slice(0, -1).map((l) => JSON.parse(l) as unknown), error })
      if (this.colgados.has(pedido)) {
        decir(new SinRespuesta(tr('resto.disco.noContesta')))
        return
      }
      const h = spawn(this.orden.orden, this.orden.args, { env: { ...this.orden.env, TALOS_VENTANA_IDIOMA: idioma() }, stdio: ['pipe', 'pipe', 'pipe'] })
      this.vivos.add(h)
      let salida = ''
      let dijo = ''
      let salido = false
      const plazo = setTimeout(() => {
        if (!salido) this.colgados.add(pedido)
        h.kill('SIGKILL')
        decir(new SinRespuesta(tr('resto.disco.noContesta')), salida)
      }, this.plazoMs * (Aparte.VECES[p.que] ?? 1))
      h.stdout.setEncoding('utf8').on('data', (d: string) => { salida += d })
      h.stderr.setEncoding('utf8').on('data', (d: string) => { dijo = (dijo + d).slice(-2000) })
      h.stdin.on('error', () => undefined)
      h.stdin.end(entrada)
      h.on('error', (e) => { clearTimeout(plazo); this.vivos.delete(h); decir(e) })
      h.on('exit', () => {
        salido = true
        this.vivos.delete(h)
        this.colgados.delete(pedido)
      })
      h.on('close', (codigo) => {
        clearTimeout(plazo)
        decir(codigo === 0 ? null : new Error(`the separate process (${p.que}) exited with ${codigo}: ${dijo}`), salida)
      })
    })
  }

  /** Uno colgado no sobrevive a la aplicación. */
  matar(): void {
    for (const h of this.vivos) h.kill('SIGKILL')
  }
}
