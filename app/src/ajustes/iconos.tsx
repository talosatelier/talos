// Iconos de la hoja de ajustes, del mismo trazo que componentes/iconos.tsx (dibujos del boceto C). 16×16.
import type { ReactElement, ReactNode, SVGProps } from 'react'

type P = SVGProps<SVGSVGElement>

function Base({ children, ...p }: P & { children: ReactNode }): ReactElement {
  return <svg viewBox="0 0 16 16" className="icono" aria-hidden="true" {...p}>{children}</svg>
}

export const IconoAjustes = (p: P) => (
  <Base {...p}><path d="M2 4.5h12M2 11.5h12" /><circle cx="5.5" cy="4.5" r="1.75" className="icono__pomo" /><circle cx="10.5" cy="11.5" r="1.75" className="icono__pomo" /></Base>
)
export const IconoBuscar = (p: P) => <Base {...p}><circle cx="7" cy="7" r="4.5" /><path d="M10.4 10.4L14 14" /></Base>
export const IconoPaleta = (p: P) => (
  <Base {...p}>
    <path d="M8 1.75a6.25 6.25 0 1 0 0 12.5c.9 0 1.3-.6 1.3-1.2 0-.8-.7-1-.7-1.8 0-.7.6-1.25 1.3-1.25h1.4a2.95 2.95 0 0 0 2.95-2.95C14.25 4.2 11.45 1.75 8 1.75z" />
    <circle cx="4.9" cy="7.2" r=".8" /><circle cx="6.6" cy="4.6" r=".8" /><circle cx="9.7" cy="4.6" r=".8" />
  </Base>
)
export const IconoCarpetaHoja = (p: P) => <Base {...p}><path d="M1.75 4.25a1 1 0 0 1 1-1h3.4l1.5 1.5h5.6a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z" /></Base>
export const IconoTeclado = (p: P) => (
  <Base {...p}><rect x="1.75" y="4.25" width="12.5" height="7.5" rx="1.25" /><path d="M4.25 6.75h.01M6.75 6.75h.01M9.25 6.75h.01M11.75 6.75h.01M5 9.25h6" /></Base>
)
export const IconoInfo = (p: P) => <Base {...p}><circle cx="8" cy="8" r="6.25" /><path d="M8 7.25v4" /><circle cx="8" cy="5" r=".5" fill="currentColor" /></Base>
export const IconoMarca = (p: P) => <Base {...p}><path d="M3.5 8.25l3 3 6-6.5" /></Base>
export const IconoRegenerar = (p: P) => <Base {...p}><path d="M13.25 8A5.25 5.25 0 1 1 11.7 4.3" /><path d="M12.25 1.75v3h-3" /></Base>
