// Lo que escribió quien simuló (sus números, sus supuestos, lo que no cubre), cada cosa en una línea; lo que no cabe, o su
// nota, al pulsarla (F1b). El texto es siempre el suyo: la línea es su principio, recortado por la propia pantalla, y
// entero en la página aunque no se vea (un lector de pantalla lo lee todo). Lo que ya cabe no se puede pulsar.

import { useEffect, useId, useLayoutEffect, useState, type ReactElement, type RefObject } from 'react'
import { IconoDerecha } from './iconos.tsx'

export interface LineaPlegable {
  /** Única en su simulación. */
  clave: string
  texto: string
  /** A la derecha de la misma línea (el valor de un número). */
  valor?: string
  /** Debajo, solo con la línea abierta (la nota de un número). */
  detalle?: string | null
  /** Debajo, siempre a la vista y en ámbar: el trozo de la nota que avisa de que el número no vale (D-185). */
  aviso?: string | null
  /** El texto avisa él mismo: no se recorta nunca. */
  entera?: boolean
}

/** Las claves de las líneas de `raiz` cuyo texto no cabe en una: se mide en la página, plegadas o abiertas. */
export function useRecortadas(raiz: RefObject<HTMLElement | null>): ReadonlySet<string> {
  const [recortadas, setRecortadas] = useState<ReadonlySet<string>>(new Set())
  const medir = () => {
    if (!raiz.current) return
    const ahora = new Set<string>()
    for (const li of raiz.current.querySelectorAll<HTMLElement>('[data-clave-linea]')) {
      for (const t of li.querySelectorAll<HTMLElement>('[data-recortable]')) {
        const dentro = t.firstElementChild!
        // Abierta, ocupa varios renglones; plegada, es más ancha que su sitio (y Chromium la da en trozos si la recorta).
        if (dentro.getClientRects().length > 1 || dentro.getBoundingClientRect().width > t.getBoundingClientRect().width + 0.01) ahora.add(li.dataset.claveLinea!)
      }
    }
    setRecortadas((antes) => (antes.size === ahora.size && [...ahora].every((c) => antes.has(c)) ? antes : ahora))
  }
  useLayoutEffect(medir)
  useEffect(() => {
    // Otro ancho de ventana, otro tamaño de letra o la letra que acaba de llegar.
    const o = new ResizeObserver(medir)
    if (raiz.current) o.observe(raiz.current)
    document.fonts.addEventListener('loadingdone', medir)
    return () => {
      o.disconnect()
      document.fonts.removeEventListener('loadingdone', medir)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return recortadas
}

const Recortable = ({ clase, texto }: { clase: string; texto: string }): ReactElement => <span className={clase} data-recortable><span>{texto}</span></span>

function Linea({ l, abrible, abierta, alPulsar, dato }: { l: LineaPlegable; abrible: boolean; abierta: boolean; alPulsar: () => void; dato: Record<string, string> }): ReactElement {
  const id = useId()
  const idAviso = `${id}-aviso`
  const dentro = (
    <>
      {/* El mismo hueco con flecha o con punto: si no, lo que cabe cambiaría al ponerla. */}
      <span className="linea-sim__guia">{abrible ? <IconoDerecha className="icono--peq" /> : <span className="linea-sim__punto" />}</span>
      {l.entera ? <span className="linea-sim__texto linea-sim__texto--entera">{l.texto}</span> : <Recortable clase="linea-sim__texto" texto={l.texto} />}
      {l.valor !== undefined && <Recortable clase="linea-sim__valor" texto={l.valor} />}
    </>
  )
  return (
    <li data-clave-linea={l.clave} data-abierta={abierta} {...dato}>
      {abrible ? (
        <button type="button" className="linea-sim" aria-expanded={abierta} aria-controls={l.detalle ? id : undefined} aria-describedby={l.aviso ? idAviso : undefined} data-hace="ver-linea-simulacion" onClick={alPulsar}>{dentro}</button>
      ) : <div className="linea-sim">{dentro}</div>}
      {l.aviso && <p id={idAviso} className="linea-sim__aviso estado--mirar" data-aviso-numero>{l.aviso}</p>}
      {l.detalle && <p id={id} className="linea-sim__detalle" hidden={!abierta}>{l.detalle}</p>}
    </li>
  )
}

export function LineasPlegables({ lineas, sePuedeAbrir, abiertas, alPulsar, datoLista = {}, datoLinea = {} }: {
  lineas: LineaPlegable[]
  sePuedeAbrir: (l: LineaPlegable) => boolean
  abiertas: ReadonlySet<string>
  alPulsar: (clave: string) => void
  datoLista?: Record<string, string>
  datoLinea?: Record<string, string>
}): ReactElement {
  return (
    <ul className="lineas-sim" {...datoLista}>
      {lineas.map((l) => <Linea key={l.clave} l={l} abrible={sePuedeAbrir(l)} abierta={abiertas.has(l.clave)} alPulsar={() => alPulsar(l.clave)} dato={datoLinea} />)}
    </ul>
  )
}
