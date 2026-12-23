// Que lanzar un agente no deje nada (§3): el apunte, en disco y antes de arrancar a nadie, de lo que había en cada sitio
// donde `claude` pone sus ficheros vacíos (`sitios.ts`), y la limpieza cuando se va el último que trabaja ahí. Si la
// aplicación muere, el apunte queda y se limpia al volver a abrirla.
//
// Una cosa detrás de otra (cola): mirar, apuntar y limpiar no se pisan aunque se lance y se pare a la vez. Todo lo que toca
// el disco del proyecto va en un proceso aparte y con plazo; si no contesta, el apunte espera a la próxima vez.

import { randomBytes } from 'node:crypto'
import { mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Aparte } from './aparte.ts'
import { apartarCopia, escribirEntero } from './procesos.ts'
import { bloqueQuePondra, clave, llevaContenido, nacioEn, VENTANA_MS, type Plazo, type RaizVista, type Sitio } from './sitios.ts'

const FORMATO = 'talos-agentes-restos/2'

/** Un proceso de agente, desde antes de arrancarlo hasta que se ha limpiado lo suyo. */
export interface Lanzamiento {
  id: string
  /** De quién es, para decírselo en su historial (null: una comprobación de la aplicación). */
  sesion: string | null
  agente: string | null
  desde: number
  /** Cuándo dijo su primera línea: lo que nace después no lo ha puesto él al arrancar. null: aún no, o no se sabe. */
  dijo: number | null
  /** Ya está apuntado lo que puso al arrancar. */
  fijado: boolean
  /** El bloque que añadirá a `info/exclude`, y cuántos había antes. */
  bloque: string
  bloques: number
  /** Su carpeta temporal, propia. */
  temporal: string
  sitios: string[]
}
interface Apunte { lanzamientos: Lanzamiento[]; sitios: Sitio[] }
/** Entre qué horas pone un agente lo suyo al arrancar. */
const plazoDe = (l: Lanzamiento): Plazo => [l.desde, l.dijo ?? l.desde + VENTANA_MS]
export interface Quedan { sesion: string | null; agente: string | null; dudas: string[] }

export class Restos {
  private readonly ruta: string
  private readonly aparte: Aparte
  private readonly casa: string
  private readonly temporal: { base: string; fija: string }
  private cola: Promise<unknown> = Promise.resolve()
  /** Los que ya se han ido, por si su apunte no se pudo cambiar (disco lleno) o su sitio limpiar: la próxima vez. */
  private readonly idos = new Set<string>()
  /** Cuándo dijo cada uno su primera línea, por si no se pudo apuntar. */
  private readonly dijeron = new Map<string, number>()

  /** `temporal.base`: donde va la carpeta de cada agente; `fija`: donde `claude` escribe lo suyo diga lo que diga TMPDIR. */
  constructor(ruta: string, aparte: Aparte, casa: string, temporal: { base: string; fija: string }) {
    this.ruta = ruta
    this.aparte = aparte
    this.casa = casa
    this.temporal = temporal
  }

  private enCola<T>(f: () => Promise<T>): Promise<T> {
    const r = this.cola.then(f)
    this.cola = r.catch(() => undefined)
    return r
  }

  /** Cuando acabe lo que hay en marcha, y lo que eso ponga detrás. */
  async tranquilo(): Promise<void> {
    for (let c = null as Promise<unknown> | null; c !== this.cola;) {
      c = this.cola
      await c
      await new Promise((r) => setImmediate(r))
    }
  }

  private leer(): Apunte {
    let s: string
    try {
      s = readFileSync(this.ruta, 'utf8')
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code === 'ENOENT') return { lanzamientos: [], sitios: [] }
      throw e
    }
    try {
      const j = JSON.parse(s) as { formato?: unknown } & Apunte
      if (j.formato === FORMATO && Array.isArray(j.lanzamientos) && Array.isArray(j.sitios)) {
        for (const l of j.lanzamientos) l.dijo ??= this.dijeron.get(l.id) ?? null
        return { lanzamientos: j.lanzamientos, sitios: j.sitios }
      }
    } catch {
      // abajo
    }
    // No se sabe qué había: no se quita nada. Queda una copia y se empieza otro.
    console.error(`launcher: ${this.ruta} cannot be understood; whatever was left to remove stays (copy: ${apartarCopia(this.ruta)})`)
    return { lanzamientos: [], sitios: [] }
  }

  private guardar(a: Apunte): void {
    escribirEntero(this.ruta, `${JSON.stringify({ formato: FORMATO, ...a })}\n`)
  }

  /**
   * Antes de arrancar un proceso: mira y apunta lo que hay. Lanza `SinRespuesta` si el disco no contesta, o lo que falle al
   * apuntar (disco lleno): sin apunte no se arranca. null: el proyecto ya no está.
   */
  preparar(q: { proyecto: string | null; sesion: string | null; agente: string | null }): Promise<Lanzamiento | null> {
    return this.enCola(async () => {
      const mirar = () => this.aparte.pedir({ que: 'mirar', proyecto: q.proyecto, casa: q.proyecto === null ? null : this.casa, temporal: this.temporal.fija })
      let a = this.leer()
      let vistas = await mirar()
      // Un sitio de estos que no se pudo limpiar en su día: ahora.
      const pendientes = a.sitios.filter((s) => vistas?.some((v) => clave(v) === clave(s)) && !a.lanzamientos.some((l) => !this.idos.has(l.id) && l.sitios.includes(clave(s))))
      if (vistas !== null && pendientes.length > 0) {
        a = (await this.limpiar(a, pendientes)).apunte
        vistas = await mirar()
      }
      if (vistas === null) return null
      const l: Lanzamiento = {
        id: randomBytes(8).toString('hex'), sesion: q.sesion, agente: q.agente, desde: Date.now(), dijo: null, fijado: false,
        bloque: bloqueQuePondra(vistas), bloques: vistas.find((v) => v.clase === 'git')?.exclude?.bloques.length ?? 0,
        temporal: join(this.temporal.base, `talos-${randomBytes(6).toString('hex')}`), sitios: vistas.map(clave),
      }
      this.guardar({ lanzamientos: [...a.lanzamientos, l], sitios: juntar(a, vistas) })
      try {
        mkdirSync(l.temporal, { recursive: true, mode: 0o700 })
      } catch (e) {
        this.guardar(a)
        throw e
      }
      return l
    })
  }

  /**
   * Ya ha escrito su primera línea: todo lo que pone al arrancar está puesto (`medido.ts`, 11). Se apunta cuál es: lo que nació entre
   * que se miró y esa línea. Si falla, queda apuntada la hora, y con ella se sabrá al limpiar.
   */
  fijar(id: string): Promise<void> {
    if (!this.dijeron.has(id)) this.dijeron.set(id, Date.now())
    return this.enCola(async () => {
      const a = this.leer()
      const l = a.lanzamientos.find((x) => x.id === id)
      if (!l || l.fijado) return
      const suyos = a.sitios.filter((s) => l.sitios.includes(clave(s)))
      let vistas: RaizVista[]
      try {
        vistas = await this.aparte.pedir({ que: 'ver', raices: suyos.map(({ clase, dir }) => ({ clase, dir })) })
      } catch (e) {
        this.guardar(a)
        throw e
      }
      for (const v of vistas) {
        const s = suyos.find((x) => clave(x) === clave(v))!
        for (const [n, x] of Object.entries(v.nombres)) {
          if (s.habia.includes(n) || (x.tipo !== 'carpeta' && !((x.vacio || x.deClaude) && x.intacto))) continue
          if (nacioEn(x, plazoDe(l))) s.nuestros[n] = x.huella
        }
        // Su bloque: uno que no estaba al mirar y que no es de otro, ya apuntado.
        const ya = [...s.bloques].sort((x, y) => y.length - x.length)
        const antes = s.exclude?.bloques.length ?? 0
        for (const [n, b] of (v.exclude?.bloques ?? []).entries()) {
          if (n < antes) continue
          const i = ya.findIndex((x) => b.startsWith(x))
          if (i >= 0) ya.splice(i, 1)
          else if (n >= l.bloques) s.bloques.push(b)
        }
      }
      l.fijado = true
      this.guardar(a)
    })
  }

  /** Ha salido (él y su grupo): se quita lo suyo, y lo de cada sitio donde ya no queda nadie. Devuelve lo que se ha dejado por duda. */
  soltar(id: string): Promise<string[]> {
    return this.enCola(async () => {
      this.idos.add(id)
      const a = this.leer()
      const l = a.lanzamientos.find((x) => x.id === id)
      return l ? (await this.limpiar(a, a.sitios.filter((s) => l.sitios.includes(clave(s))))).quedan.flatMap((q) => q.dudas) : []
    })
  }

  /** Al abrir la aplicación, con los agentes de antes ya muertos. */
  alReabrir(): Promise<Quedan[]> {
    return this.enCola(async () => {
      const a = this.leer()
      for (const l of a.lanzamientos) this.idos.add(l.id)
      return (await this.limpiar(a, a.sitios)).quedan
    })
  }

  /** Quita del apunte a los que se han ido y limpia, de esos sitios, los que se quedan sin nadie. */
  private async limpiar(a: Apunte, sitios: Sitio[]): Promise<{ apunte: Apunte; quedan: Quedan[] }> {
    const seVan = a.lanzamientos.filter((l) => this.idos.has(l.id))
    if (seVan.length === 0 && sitios.length === 0) return { apunte: a, quedan: [] }
    const siguen = a.lanzamientos.filter((l) => !this.idos.has(l.id))
    for (const l of seVan) {
      if (l.fijado) continue
      for (const s of a.sitios) {
        if (!l.sitios.includes(clave(s))) continue
        s.aMedias.push(plazoDe(l))
        if (s.clase === 'git' && l.bloque !== '') s.bloques.push(l.bloque)
      }
      l.fijado = true
    }
    const libres = sitios.filter((s) => !siguen.some((l) => l.sitios.includes(clave(s))))
    // Los sitios de la aplicación delante y el proyecto al final: si su disco no contesta, lo demás ya está.
    const orden = [...libres].sort((x, y) => Number(x.clase !== 'casa' && x.clase !== 'temporal') - Number(y.clase !== 'casa' && y.clase !== 'temporal'))
    const { hechos, error } = await this.aparte.limpiar(orden, seVan.map((l) => l.temporal))
    if (error) console.error('launcher: not everything an agent left could be cleaned up; it will be tried again later', error)
    const quedan = hechos.filter(([, dudas]) => dudas.length > 0).map(([de, dudas]): Quedan => {
      const l = seVan.findLast((x) => x.temporal === de || x.sitios.includes(de))
      return { sesion: l?.sesion ?? null, agente: l?.agente ?? null, dudas }
    })
    const hecho = new Set(hechos.map(([de]) => de))
    const apunte = { lanzamientos: [...siguen, ...seVan.filter((l) => !hecho.has(l.temporal))], sitios: a.sitios.filter((s) => !hecho.has(clave(s))) }
    this.guardar(apunte)
    for (const l of seVan) this.dijeron.delete(l.id)
    return { apunte, quedan }
  }
}

/**
 * Lo que hay ahora, junto a lo ya apuntado de los sitios donde trabaja otro. En esos, lo que ha aparecido desde que se miró es
 * de alguien (no se toca) salvo lo que puede ser de ese otro: lo que puso al arrancar, si aún no está apuntado, o lo que tapa
 * mientras corre una orden. De las carpetas y de los dos ficheros con contenido decide la limpieza: solo quita lo que sabe de quién es.
 */
function juntar(a: Apunte, vistas: RaizVista[]): Sitio[] {
  const otros = a.sitios.filter((s) => !vistas.some((v) => clave(v) === clave(s)))
  return [...otros, ...vistas.map((v): Sitio => {
    const ya = a.sitios.find((s) => clave(s) === clave(v))
    if (!ya) return { clase: v.clase, dir: v.dir, habia: Object.keys(v.nombres), alOtroLado: v.alOtroLado, exclude: v.exclude, nuestros: {}, bloques: [], aMedias: [] }
    const arrancando = [...ya.aMedias, ...a.lanzamientos.filter((l) => !l.fijado && l.sitios.includes(clave(v))).map(plazoDe)]
    const nuevos = Object.entries(v.nombres).filter(([n, x]) =>
      !ya.habia.includes(n) && ya.nuestros[n] !== x.huella && x.tipo !== 'carpeta' && !llevaContenido(v.clase, n) && !(x.vacio && (x.soloLectura || arrancando.some((p) => nacioEn(x, p)))))
    return { ...ya, habia: [...ya.habia, ...nuevos.map(([n]) => n)] }
  })]
}
