// La comprobación de una carpeta (¿vale como proyecto?, ¿y como estado?) entera en otro proceso y con plazo.
//
// Un disco que no contesta (de red caído, un montaje FUSE parado) deja colgado a quien lo toque, en cualquiera de sus
// llamadas: aunque `test -d` conteste (el núcleo guarda los atributos un rato), leer la carpeta puede no acabar nunca. Si
// eso pasa en el proceso principal, la ventana deja de responder, y si otra instancia de la app le habla entonces,
// Chromium lo da por colgado y a los 20 s lo mata. Por eso aquí no se toca el disco: lo toca `comprobar.ts`, que corre en
// un proceso aparte (en la app, `utilityProcess`) y escribe lo que ve en su salida, una línea JSON por cosa.
//
// Se prueba sin Electron: quien lo usa dice cómo se lanza el proceso.

import { realpathSync } from 'node:fs'
import { t } from '../src/idioma/idioma.ts'
import { comprobarEstado, comprobarNuevo, comprobarProyecto, estadoDeSerieListo, estadoPorConvencion, estaVacia } from './proyectos.ts'

/**
 * Qué se comprueba. `convencion`: si no se da estado, se busca `<parent>/state` (`estadoPorConvencion`). `reciente`: ya se
 * abrió una vez, así que vale también si sigue vacía (un encargo cuyo agente aún no ha escrito nada). `nuevo`: la carpeta de un
 * encargo nuevo; su estado es el de al lado o, si no hay, el de serie (`serie`), que se crea.
 */
export type Pedido =
  | { que: 'proyecto'; proyecto: string; estado: string | null; convencion: boolean; reciente?: boolean }
  | { que: 'nuevo'; proyecto: string; serie: string; home: string }
  | { que: 'estado'; proyecto: string; estado: string }

export type Comprobacion = { ok: true; proyecto: string; estado: string | null } | { ok: false; texto: string; earlier?: string }

/** Qué carpeta se está mirando: si el plazo vence, es la que no contesta. */
interface Mirando { que: 'del proyecto' | 'de estado'; ruta: string }

/** Todo lo que toca el disco, síncrono: solo para el proceso aparte. `mirando` se llama antes de empezar con cada carpeta. */
export function comprobarPedido(p: Pedido, mirando: (m: Mirando) => void = () => undefined): Comprobacion {
  if (p.que === 'estado') {
    mirando({ que: 'de estado', ruta: p.estado })
    const s = comprobarEstado(p.estado, p.proyecto)
    return s.ok ? { ok: true, proyecto: p.proyecto, estado: s.carpeta } : s
  }
  mirando({ que: 'del proyecto', ruta: p.proyecto })
  if (p.que === 'nuevo') {
    const n = comprobarNuevo(p.proyecto, p.home)
    if (!n.ok) return n
    const alLado = estadoPorConvencion(n.carpeta)
    if (alLado) return { ok: true, proyecto: n.carpeta, estado: alLado }
    mirando({ que: 'de estado', ruta: p.serie })
    const s = estadoDeSerieListo(p.serie, n.carpeta)
    return s.ok ? { ok: true, proyecto: n.carpeta, estado: s.carpeta } : s
  }
  let c = comprobarProyecto(p.proyecto)
  if (!c.ok && p.reciente) {
    try {
      const real = realpathSync(p.proyecto)
      if (estaVacia(real)) c = { ok: true, carpeta: real }
    } catch {
      // ya no está: lo dice `c`
    }
  }
  if (!c.ok) return c
  if (p.estado === null) return { ok: true, proyecto: c.carpeta, estado: p.convencion ? estadoPorConvencion(c.carpeta) : null }
  mirando({ que: 'de estado', ruta: p.estado })
  const s = comprobarEstado(p.estado, c.carpeta)
  return s.ok ? { ok: true, proyecto: c.carpeta, estado: s.carpeta } : s
}

/** «la carpeta del proyecto» / «la carpeta de estado», para los textos (`que` es lo que viaja entre procesos). */
const carpetaDicha = (m: Mirando): string => t(m.que === 'del proyecto' ? 'principal.carpeta.proyectoMin' : 'principal.carpeta.estadoMin')

/** Lo que escribe el proceso aparte, una por línea. */
export type Linea = { mirando: Mirando } | { hecho: Comprobacion }

/** Un proceso `comprobar` recién lanzado, sea de Electron (`utilityProcess`) o de Node (en las pruebas). */
export interface Proceso {
  salida: NodeJS.ReadableStream
  alSalir: (f: () => void) => void
  matar: () => void
}

/** Tras salir el proceso, lo que se espera a que llegue lo último que escribió. */
const ESPERA_SALIDA_MS = 1000

/**
 * Devuelve la función que comprueba: nunca para al proceso que pregunta y siempre contesta, como mucho a los `plazoMs`
 * (entonces dice qué disco no contesta y mata al que miraba). Si uno no sale ni matándolo (el núcleo lo tiene esperando al
 * disco), se queda él solo, y mientras siga ahí el mismo pedido contesta enseguida lo mismo, sin lanzar otro.
 */
export function crearComprobador(lanzar: (pedido: string) => Proceso, plazoMs: number): (p: Pedido) => Promise<Comprobacion> {
  const colgados = new Map<string, Comprobacion>()
  const vivos = new Set<Proceso>()
  // Uno colgado no sobrevive a la app.
  process.once('exit', () => {
    for (const h of vivos) h.matar()
  })
  return (p) => {
    const pedido = JSON.stringify(p)
    const ya = colgados.get(pedido)
    if (ya) return Promise.resolve(ya)
    return new Promise((resolver) => {
      let en: Mirando = p.que === 'estado' ? { que: 'de estado', ruta: p.estado } : { que: 'del proyecto', ruta: p.proyecto }
      let dicho = false
      let salido = false
      let plazo: NodeJS.Timeout | undefined
      const decir = (c: Comprobacion) => {
        if (dicho) return
        dicho = true
        clearTimeout(plazo)
        resolver(c)
      }
      const sinRespuesta = () => decir({ ok: false, texto: t('principal.carpeta.noComprobada', { carpeta: carpetaDicha(en), ruta: en.ruta }) })
      let h: Proceso
      try {
        h = lanzar(pedido)
      } catch (e) {
        console.warn(`[talos] could not start the check of ${en.ruta}: ${(e as Error).message}`)
        sinRespuesta()
        return
      }
      vivos.add(h)
      plazo = setTimeout(() => {
        const c: Comprobacion = { ok: false, texto: t('principal.carpeta.noContesta', { carpeta: carpetaDicha(en), ruta: en.ruta }) }
        if (!salido) colgados.set(pedido, c)
        decir(c)
        h.matar()
      }, plazoMs)
      let resto = ''
      h.salida.on('data', (b: Buffer | string) => {
        const lineas = (resto + String(b)).split('\n')
        resto = lineas.pop()!
        for (const l of lineas) {
          try {
            const o = JSON.parse(l) as Linea
            if ('mirando' in o) en = o.mirando
            else if ('hecho' in o) decir(o.hecho)
          } catch {
            // algo que no es nuestro en esa salida: no cuenta
          }
        }
      })
      h.salida.on('error', () => undefined)
      h.alSalir(() => {
        salido = true
        vivos.delete(h)
        colgados.delete(pedido)
        // Lo último que escribió puede llegar después de su salida.
        if (!dicho) setTimeout(sinRespuesta, ESPERA_SALIDA_MS)
      })
    })
  }
}
