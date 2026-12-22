// Cerrar la ventana con agentes a medias: se pregunta antes, con cuáles son y qué pasa si se cierra.
//
// Solo se pregunta al cerrar la ventana, que es como sale una persona. Si la que se cierra es la sesión del equipo (SIGTERM)
// no se pregunta nada: los agentes se paran igual, por pasos (lanzador/electron.ts).

import type { MessageBoxOptions } from 'electron'
import { lista, t } from '../src/idioma/idioma.ts'

const CERRAR = 1

export type Pregunta = MessageBoxOptions & { detail: string }

/** Qué se pregunta, o null si no hay nadie a medias. */
export function preguntaDeCierre(nombres: readonly string[]): Pregunta | null {
  if (nombres.length === 0) return null
  const quienes = nombres.map((n) => t('principal.cierre.entre', { n }))
  const varios = nombres.length > 1
  return {
    type: 'question',
    title: t('principal.cierre.titulo'),
    message: varios ? t('principal.cierre.varios', { n: nombres.length, quienes: lista(quienes) }) : t('principal.cierre.uno', { quien: quienes[0]! }),
    detail: t(varios ? 'principal.cierre.detalleVarios' : 'principal.cierre.detalleUno'),
    buttons: [t('principal.cierre.seguir'), t('principal.cierre.parar')],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
  }
}

export interface Cierre {
  /** Los nombres de los agentes a medias. */
  ocupados: () => string[]
  /** Enseña la pregunta; contesta el número del botón. */
  preguntar: (p: Pregunta) => Promise<number>
  salir: () => void
}

export function vigilarCierre(v: { on: (que: 'close', f: (e: { preventDefault: () => void }) => void) => unknown }, c: Cierre): void {
  let preguntando = false
  let dicho = false
  v.on('close', (e) => {
    if (dicho) return
    const p = preguntaDeCierre(c.ocupados())
    if (!p && !preguntando) return
    e.preventDefault()
    if (preguntando || !p) return
    preguntando = true
    c.preguntar(p).then((r) => r === CERRAR, (err: unknown) => {
      // Sin poder preguntar, la ventana tiene que poder cerrarse.
      console.error('[talos] no se pudo preguntar al cerrar:', err)
      return true
    }).then((si) => {
      preguntando = false
      if (!si) return
      dicho = true
      c.salir()
    })
  })
}
