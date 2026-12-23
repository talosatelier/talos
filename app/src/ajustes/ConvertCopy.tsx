// The way out when somebody opens a project from an earlier TALOS: a button in the notice itself that converts a copy and opens
// it. The page only sends the id the notice came with; where to leave the copy, the system dialog asks (electron/espacio.ts).

import { useEffect, useRef, useState, useSyncExternalStore, type ReactElement, type ReactNode } from 'react'
import { t } from '../idioma/idioma.ts'
import { almacenAjustes, type PuenteAjustes, type Respuesta } from './almacen.ts'

const bridge = (): PuenteAjustes | null => (window.talos ?? null) as unknown as PuenteAjustes | null

/** Is a copy being converted? The main process says so: also with the sheet closed, or after loading the page again. */
export const useConverting = (): boolean => useSyncExternalStore(almacenAjustes().suscribir, () => almacenAjustes().leer().converting)

/**
 * Asks for the copy. `say` gets the answer when there is something to say (if it was opened, the window loads again; if the
 * dialog was cancelled, or it was stopped, what was there stays). It takes a while: if whoever asked is no longer there
 * (the sheet was closed), the answer goes out as a notice.
 */
export function useConvertCopy(setBusy: (busy: boolean) => void, say: (r: Respuesta & { texto: string }) => void): (id: string) => Promise<void> {
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => { here.current = false }
  }, [])
  return async (id) => {
    const convert = bridge()?.convertProject
    if (!convert) return
    setBusy(true)
    let r: Respuesta | undefined
    try {
      r = await convert(id)
    } catch (err) {
      console.warn('[talos] asking the app:', err instanceof Error ? err.message : String(err))
      r = { ok: false, texto: t('ajustes.noContesta'), convert: id }
    }
    if (!here.current) return almacenAjustes().notify(r)
    setBusy(false)
    if (r && !r.ok && typeof r.texto === 'string') say({ ...r, texto: r.texto })
  }
}

/** The text of a notice and, if it is about a project from an earlier TALOS, its button. */
export function WithCopy({ r, busy, onConvert, children }: {
  r: { convert?: string }; busy: boolean; onConvert: (id: string) => Promise<void>; children: ReactNode
}): ReactElement {
  const id = r.convert
  return (
    <>
      {children}
      {id !== undefined && typeof bridge()?.convertProject === 'function' && (
        <>{' '}<button type="button" className="boton boton--secundario boton--peq" disabled={busy} onClick={() => void onConvert(id)} data-hace="convert-copy">{t('convert.button')}</button></>
      )}
    </>
  )
}

/** That it is being converted, and how to stop it: two pieces, for whoever puts them in place. */
export function Converting(): ReactElement {
  const [stopping, setStopping] = useState(false)
  const stop = () => {
    setStopping(true)
    void bridge()?.stopConverting?.().catch(() => setStopping(false))
  }
  return (
    <>
      <span className="texto-peq" role="status">{t(stopping ? 'convert.stopping' : 'convert.running')}</span>{' '}
      <button type="button" className="boton boton--secundario boton--peq" disabled={stopping} onClick={stop} data-hace="stop-converting">{t('convert.stop')}</button>
    </>
  )
}

/** In the status bar: it goes on with the sheet closed, and when it ends the window changes project. */
export function ConvertingInBar(): ReactElement | null {
  return useConverting() ? <span className="barra-estado__dato" role="status" data-converting-bar>{t('convert.bar')}</span> : null
}
