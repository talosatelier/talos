// Iconos de trazo fino dibujados para TALOS (no son los de Hermes). 16×16; el grosor lo pone la clase `icono`.

import type { ReactElement, ReactNode, SVGProps } from 'react'

type P = SVGProps<SVGSVGElement>
export type TonoIcono = 'bien' | 'mirar' | 'falla' | 'gris' | 'sin_hacer'

function Base({ children, className, viewBox = '0 0 16 16', ...p }: P & { children: ReactNode }): ReactElement {
  return (
    <svg viewBox={viewBox} className={className ? `icono ${className}` : 'icono'} aria-hidden="true" {...p}>
      {children}
    </svg>
  )
}

/** Ficha de color de una sección (se ve con los estilos con marco; con «hoy», escondida). */
export const Ficha = ({ Icono }: { Icono: (p: P) => ReactElement }) => <span className="ficha" aria-hidden="true"><Icono /></span>

export const IconoRotulo = (p: P) => (
  <svg viewBox="0 0 10 10" className="rotulo__icono" aria-hidden="true" {...p}>
    <circle cx="2.5" cy="2.5" r="1.3" fill="currentColor" /><circle cx="7.5" cy="2.5" r="1.3" fill="currentColor" />
    <circle cx="2.5" cy="7.5" r="1.3" fill="currentColor" /><circle cx="7.5" cy="7.5" r="1.3" fill="currentColor" />
  </svg>
)
export const IconoAgente = (p: P) => <Base {...p}><circle cx="6.5" cy="5.5" r="2.3" /><path d="M2.5 13.2c.5-2.4 2-3.7 4-3.7s3.5 1.3 4 3.7M11.5 4v4M9.5 6h4" /></Base>
export const IconoEncargo = (p: P) => <Base {...p}><path d="M4 2.5h5.5L12 5v8.5H4z" /><path d="M6 7.5h4M6 10h4" /></Base>
export const IconoLlave = (p: P) => <Base {...p}><circle cx="5" cy="8" r="2.5" /><path d="M7.5 8h6.5M12 8v2M14 8v1.6" /></Base>
export const IconoPruebas = (p: P) => <Base {...p}><path d="M2.5 4h6M2.5 8h6M2.5 12h4" /><path d="M10.3 3.6l1.2 1.2 2.2-2.4M10.3 7.6l1.2 1.2 2.2-2.4" /></Base>
export const IconoCubo = (p: P) => <Base {...p}><path d="M8 1.9l5.4 3.1v6L8 14.1 2.6 11V5z" /><path d="M2.6 5L8 8.1 13.4 5M8 8.1v6" /></Base>
export const IconoCodigo = (p: P) => <Base {...p}><path d="M5.5 4.5L2 8l3.5 3.5M10.5 4.5L14 8l-3.5 3.5" /></Base>
export const IconoCerrar = (p: P) => <Base {...p}><path d="M4 4l8 8M12 4l-8 8" /></Base>
export const IconoVolver = (p: P) => <Base {...p}><path d="M9.5 3.5L5 8l4.5 4.5" /></Base>
export const IconoAbajo = (p: P) => <Base {...p}><path d="M4.5 6.5L8 10l3.5-3.5" /></Base>
export const IconoDerecha = (p: P) => <Base {...p}><path d="M6.5 4.5L10 8l-3.5 3.5" /></Base>
export const IconoMas = (p: P) => <Base {...p}><path d="M8 3v10M3 8h10" /></Base>
export const IconoMicro = (p: P) => <Base {...p}><rect x="6" y="2" width="4" height="7.5" rx="2" /><path d="M3.8 8a4.2 4.2 0 0 0 8.4 0M8 12.2V14" /></Base>
export const IconoEnviar = (p: P) => <Base {...p}><path d="M8 13V3.5M4 7.3L8 3.3l4 4" /></Base>
export const IconoEncuadrar = (p: P) => <Base {...p}><path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10" /></Base>
export const IconoCorte = (p: P) => <Base {...p}><path d="M3 13L13 3" strokeDasharray="1.6 1.8" /><path d="M2.5 2.5h5v5h-5z" /></Base>
export const IconoInvertir = (p: P) => <Base {...p}><path d="M3 5.5h9.5L10 3M13 10.5H3.5L6 13" /></Base>
export const IconoDespiece = (p: P) => <Base {...p}><rect x="2.5" y="9" width="4.5" height="4.5" /><rect x="9" y="2.5" width="4.5" height="4.5" /><path d="M7.8 8.2l1-1" /></Base>
/** Hecho con una versión anterior de la prueba: un reloj que mira atrás. */
export const IconoDeAntes = (p: P) => <Base {...p}><path d="M3 8a5 5 0 1 0 1.6-3.7" /><path d="M3 2.8v2.4h2.4" /><path d="M8 5.5V8l1.8 1.2" /></Base>
export const IconoCarpeta = (p: P) => <Base {...p}><path d="M2.5 4.5h4l1.3 1.5h5.7v6.5h-11z" /></Base>
export const IconoExportar = (p: P) => <Base {...p}><path d="M8 9.5V2.25M5.25 5L8 2.25 10.75 5" /><path d="M4.75 7.5H3v6h10v-6h-1.75" /></Base>
export const IconoServicio = (p: P) => <Base {...p}><path d="M2 8h2.5l1.5-3.5 2.5 7 1.8-4.5.9 1H14" /></Base>
export const IconoNotas = (p: P) => <Base {...p}><path d="M3 6v4M5.5 4v8M8 6.5v3M10.5 3.5v9M13 6v4" /></Base>
export const IconoFotos = (p: P) => <Base {...p}><rect x="2.5" y="3.5" width="11" height="9" rx="1" /><path d="M2.5 10.5l3-3 3 3 2-2 3 3" /><circle cx="10.5" cy="6" r=".9" /></Base>
/** Machining: an end mill over the block it is cutting. */
export const IconMachining = (p: P) => <Base {...p}><path d="M6 1.75h4v3.5H6zM6.75 5.25v4M9.25 5.25v4M6.75 7.5l2.5-1.5M6.75 9.25h2.5" /><path d="M2.5 8.5h2.25v3h6.5v-3h2.25v5.25h-11z" /></Base>
/** Electronics: a chip with its legs, and one of them goes on as a wire. */
export const IconElectronics = (p: P) => <Base {...p}><rect x="4.5" y="4.5" width="7" height="7" rx="1" /><path d="M6.5 4.5V2M9.5 4.5V2M6.5 14v-2.5M9.5 11.5v2.5h4.25M4.5 6.5H2M4.5 9.5H2M11.5 8H14" /><circle cx="6.4" cy="6.4" r=".5" fill="currentColor" /></Base>
export const IconSchematic = (p: P) => <Base {...p}><rect x="1.75" y="5.75" width="4.5" height="4.5" rx=".5" /><rect x="10.25" y="2" width="4" height="4" rx=".5" /><rect x="10.25" y="10" width="4" height="4" rx=".5" /><path d="M6.25 7h2V4h2M6.25 9h2v3h2" /></Base>
export const IconThermal = (p: P) => <Base {...p}><path d="M6.5 9.2V3.5a1.5 1.5 0 0 1 3 0v5.7a2.75 2.75 0 1 1-3 0z" /><path d="M8 6v5M11.75 4h2M11.75 6.5h2" /></Base>
export const IconoPapelera = (p: P) => <Base {...p}><path d="M2.75 4.25h10.5M6.25 4.25V2.75h3.5v1.5M4 4.25l.6 9h6.8l.6-9M6.75 6.75v4M9.25 6.75v4" /></Base>
export const IconoAmpliar = (p: P) => <Base {...p}><path d="M9.75 2.25h4v4M14 2l-4.75 4.75M6.25 13.75h-4v-4M2 14l4.75-4.75" /></Base>
export const IconoPanelIzq = (p: P) => <Base {...p}><rect x="2" y="3" width="12" height="10" rx="1.5" /><path d="M6 3v10" /></Base>
export const IconoPanelDer = (p: P) => <Base {...p}><rect x="2" y="3" width="12" height="10" rx="1.5" /><path d="M10 3v10" /></Base>
export const IconInfo = (p: P) => <Base {...p}><circle cx="8" cy="8" r="6.2" /><path d="M8 7.4v3.6" /><circle cx="8" cy="5.1" r=".5" fill="currentColor" /></Base>
export const IconoAviso = (p: P) => <Base {...p}><path d="M8 2.2l6.2 11H1.8z" /><path d="M8 6.5v3.2" /><circle cx="8" cy="11.5" r=".5" fill="currentColor" /></Base>

export const IconoEscudo = (p: P) => <Base {...p}><path d="M8 1.75l5.25 2v4c0 3.2-2.2 5.4-5.25 6.5C4.95 13.15 2.75 10.95 2.75 7.75v-4z" /><path d="M5.75 8l1.6 1.6 2.9-3.1" /></Base>
export const IconoEquipo = (p: P) => <Base {...p}><rect x="2" y="3" width="12" height="8" rx="1" /><path d="M8 11v2.5M5.5 13.5h5" /></Base>
/* En qué está un agente. Sin verde, ámbar ni rojo: esos son de las pruebas (D-086). */
export const IconoTrabajando = (p: P) => <Base {...p} className="gira"><circle cx="8" cy="8" r="6" strokeOpacity=".25" /><path d="M8 2a6 6 0 0 1 6 6" /></Base>
export const IconoNecesita = (p: P) => <Base {...p}><circle cx="8" cy="8" r="6.25" /><path d="M8 1.75a6.25 6.25 0 0 1 0 12.5z" fill="currentColor" /></Base>
export const IconoEnPausa = (p: P) => <Base {...p}><circle cx="8" cy="8" r="6.25" /><path d="M6.5 5.75v4.5M9.5 5.75v4.5" /></Base>
export const IconoCerrado = (p: P) => <Base {...p}><circle cx="8" cy="8" r="6.25" strokeDasharray="2.3 2.1" /></Base>

/** Icono de veredicto: el color solo en el trazo (lo pone la clase `estado--…` del contenedor). */
export function IconoVeredicto({ tono, caducado }: { tono: TonoIcono; caducado?: boolean }): ReactElement {
  if (caducado) {
    return <Base><circle cx="8" cy="8" r="6.2" strokeDasharray="2.3 2.1" /><path d="M8 4.8V8l2.1 1.4" /></Base>
  }
  switch (tono) {
    case 'bien':
      return <Base><circle cx="8" cy="8" r="6.2" /><path d="M5.3 8.3l1.9 1.8 3.5-3.9" /></Base>
    case 'mirar':
      return <Base><path d="M8 2.2l6.2 11H1.8z" /><path d="M8 6.5v3.2" /><circle cx="8" cy="11.5" r=".5" fill="currentColor" /></Base>
    case 'falla':
      return <Base><rect x="2.1" y="2.1" width="11.8" height="11.8" rx="2.4" /><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8" /></Base>
    case 'sin_hacer':
      return <Base><circle cx="8" cy="8" r="6.2" strokeDasharray="2.3 2.1" /></Base>
    default:
      return <Base><circle cx="8" cy="8" r="6.2" /><path d="M5.5 8h5" /></Base>
  }
}

/** Clase de estado (color del trazo) para cada tono. */
export function claseDeTono(tono: TonoIcono): string {
  return tono === 'bien' ? 'estado--bien' : tono === 'mirar' ? 'estado--mirar' : tono === 'falla' ? 'estado--falla' : 'estado--sin-hacer'
}
