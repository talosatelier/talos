import { useEffect, useRef, useState, type ReactElement } from 'react'
import type { Foto } from '../api/agentes.ts'
import { t } from '../idioma/idioma.ts'

/**
 * Una foto pintada en un lienzo: la política de la página no deja `blob:` ni `data:` en un `<img>` (solo lo del paquete).
 * `lado`: los píxeles de su lado largo, como mucho; el tamaño en pantalla lo pone el CSS.
 */
export function LienzoDeFoto({ foto, lado, nombre, clase }: { foto: Pick<Foto, 'tipo'> & { datos: Uint8Array }; lado: number; nombre: string; clase?: string }): ReactElement {
  const lienzo = useRef<HTMLCanvasElement>(null)
  const [estado, setEstado] = useState<'pintando' | 'bien' | 'mal'>('pintando')
  const { datos, tipo } = foto
  useEffect(() => {
    let fuera = false
    setEstado('pintando')
    createImageBitmap(new Blob([new Uint8Array(datos)], { type: tipo })).then((m) => {
      const c = lienzo.current
      if (!fuera && c) {
        const f = Math.min(1, lado / Math.max(m.width, m.height))
        c.width = Math.max(1, Math.round(m.width * f))
        c.height = Math.max(1, Math.round(m.height * f))
        const x = c.getContext('2d')
        if (x) {
          x.imageSmoothingQuality = 'high'
          x.drawImage(m, 0, 0, c.width, c.height)
        }
        setEstado(x ? 'bien' : 'mal')
      }
      m.close()
    }, () => { if (!fuera) setEstado('mal') })
    return () => { fuera = true }
  }, [datos, tipo, lado])
  return <canvas ref={lienzo} className={clase} role="img" aria-label={estado === 'mal' ? t('fotos.noSePinta', { nombre }) : nombre} data-lienzo-foto={estado} />
}
