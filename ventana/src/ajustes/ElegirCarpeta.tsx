import { useState, type ReactElement } from 'react'
import { leerEspacio, type PuenteAjustes } from './almacen.ts'
import { t } from '../idioma/idioma.ts'

const puente = (): PuenteAjustes | null => (window.talos ?? null) as unknown as PuenteAjustes | null

/** El nombre de la carpeta del proyecto abierto, o null (sin proyecto, o la página fuera de la aplicación). */
export const nombreDelProyecto = (): string | null => leerEspacio(puente()?.espacio)?.proyecto?.split('/').at(-1) ?? null

/**
 * Elegir (o crear) la carpeta de un encargo nuevo, con el diálogo del sistema. Si sale bien la ventana se recarga con ella, y
 * lo escrito en la caja sigue ahí. Sin la aplicación (la página suelta), nada.
 */
export function ElegirCarpeta({ texto, clase = 'boton boton--secundario boton--peq' }: { texto: string; clase?: string }): ReactElement | null {
  const [ocupado, setOcupado] = useState(false)
  const [mal, setMal] = useState<string | null>(null)
  const elegir = puente()?.nuevoProyecto
  if (typeof elegir !== 'function') return null
  const pedir = async () => {
    if (ocupado) return
    setOcupado(true)
    setMal(null)
    try {
      const r = await elegir()
      if (r && !r.ok && typeof r.texto === 'string') setMal(r.texto)
    } catch (err) {
      console.warn('[talos] choosing a folder:', err instanceof Error ? err.message : String(err))
      setMal(t('elegirCarpeta.noContesto'))
    } finally {
      setOcupado(false)
    }
  }
  return (
    <>
      <button type="button" className={clase} disabled={ocupado} onClick={() => void pedir()} data-hace="elegir-carpeta">{ocupado ? t('elegirCarpeta.abriendo') : texto}</button>
      {mal && <span role="alert" data-carpeta-mal> <b>{mal}</b></span>}
    </>
  )
}
