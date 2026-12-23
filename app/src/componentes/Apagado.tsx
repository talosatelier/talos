import { useId, type ReactElement, type ReactNode } from 'react'
import { t, type ClaveSimple } from '../idioma/idioma.ts'

/** Lo que se lee en todo control que aún no hace nada. Las dos palabras las ha puesto Ale, tal cual y en inglés. */
export const LUEGO = 'Coming soon'

/** Qué hará cada uno, en una frase (clave del diccionario: `Luego` la lee al pintar). */
export const HARA = {
  extenso: 'hara.extenso',
  codigo: 'hara.codigo',
  dictar: 'hara.dictar',
  columna: 'hara.columna',
  hooks: 'hara.hooks',
} as const satisfies Record<string, ClaveSimple>

/** Lo de los agentes ya funciona: si no está, es que algo ha fallado, y eso es lo que se dice. */
export const noArrancan = (): string => t('apagado.noArrancan')
export const sinAgentes = (): string => t('apagado.sinAgentes', { porQue: noArrancan() })

interface Sitio {
  /**
   * Hacia dónde sale el texto: abajo (de serie), arriba (cerca del borde de abajo), abajo a la izquierda (borde
   * derecho) o arriba a la izquierda (esquina de abajo a la derecha: con marco, el papel recorta lo que se sale).
   */
  lado?: 'abajo' | 'arriba' | 'izquierda' | 'arriba-izquierda'
  /** Ocupa el ancho de su fila (filas de una lista). */
  bloque?: boolean
  /** Crece para llenar el hueco (la caja de escribir). */
  crece?: boolean
  /** Va al final de la cabecera de su sección (como `seccion__accion`). */
  accion?: boolean
  /** El control. Recibe el id del texto, para `aria-describedby`. */
  children: (descrito: string) => ReactNode
}

/**
 * Un control que ahora no se puede usar: se queda en su sitio (la distribución está aprobada), apagado (atenuado, sin
 * cambio al pasar ni al pulsar, `disabled`/`aria-disabled`), y al pasar por encima dice por qué. El texto es un elemento
 * de verdad (se ve en una captura y lo lee un lector de pantalla), no un `title`.
 */
export function Apagado({ texto, etiqueta, lado = 'abajo', bloque = false, crece = false, accion = false, children }: Sitio & { texto: string; /** Lo que se lee a su lado sin pasar el ratón. */ etiqueta?: ReactNode }): ReactElement {
  const id = useId()
  return (
    <span className={`todavia todavia--${lado}${bloque ? ' todavia--bloque' : ''}${crece ? ' todavia--crece' : ''}${accion ? ' seccion__accion' : ''}`} data-todavia>
      {children(id)}
      {etiqueta}
      <span className="todavia__globo" role="tooltip" id={id}>{texto}</span>
    </span>
  )
}

/** Lo que aún no existe: lleva «Coming soon» a su lado, y al pasar por encima dice además qué hará. */
export function Luego({ hara, ...sitio }: Sitio & { hara: ClaveSimple }): ReactElement {
  return <Apagado texto={`${LUEGO}. ${t(hara)}`} etiqueta={<span className="luego" aria-hidden="true">{LUEGO}</span>} {...sitio} />
}
