// «Usar TALOS desde tu agente» (MOTOR.md §5, D-247): para el proyecto abierto, la orden de `talos-mcp` y el bloque de
// configuración de cada programa, para copiar; y lo que eso no cubre. Lo pide a la aplicación (`talos.conexion`): sin ella, lo dice.

import { useEffect, useRef, useState, type ReactElement } from 'react'
import type { PuenteAgentes } from '../api/agentes.ts'
import { bloquesParaTuAgente, leerConexion, NO_CUBRE, type Bloque, type Conexion } from '../dominio/trae-tu-agente.ts'
import { t } from '../idioma/idioma.ts'

type Estado = { tipo: 'pidiendo' } | { tipo: 'sin_app' } | { tipo: 'error'; texto: string } | { tipo: 'ok'; conexion: Conexion }

function BloqueCopiable({ b }: { b: Bloque }): ReactElement {
  const [copiado, setCopiado] = useState<'si' | 'no' | null>(null)
  const texto = useRef<HTMLPreElement>(null)
  // La aplicación no da permisos a la página (main.ts los niega todos), y `navigator.clipboard` los pide: se copia lo seleccionado,
  // que Chromium deja tras pulsar un botón. Así además se ve qué se ha copiado.
  const copiar = () => {
    const pre = texto.current
    const sel = window.getSelection()
    if (!pre || !sel) return setCopiado('no')
    const r = document.createRange()
    r.selectNodeContents(pre)
    sel.removeAllRanges()
    sel.addRange(r)
    let hecho = false
    try {
      hecho = document.execCommand('copy')
    } catch {
      hecho = false
    }
    setCopiado(hecho ? 'si' : 'no')
  }
  return (
    <div className="tu-agente" data-programa={b.id}>
      <div className="tu-agente__cabecera">
        <span className="tu-agente__programa">{b.programa}</span>
        <button type="button" className="boton boton--secundario boton--peq" onClick={copiar} aria-label={t('tuAgente.copiarDe', { programa: b.programa })} data-hace="copiar-configuracion">
          {copiado === 'si' ? t('tuAgente.copiado') : t('tuAgente.copiar')}
        </button>
      </div>
      <p className="ajustes-nota tu-agente__donde">{b.donde}</p>
      <pre ref={texto} className="tu-agente__texto" data-formato={b.formato} tabIndex={0}>{b.texto}</pre>
      {copiado === 'no' && <p className="ajustes-aviso estado--falla" role="alert">{t('tuAgente.noCopiado')}</p>}
      {b.nota && <p className="ajustes-nota">{b.nota}</p>}
      <p className="ajustes-nota tu-agente__fuente">{t('tuAgente.deSuDoc')}<span className="ruta-ajuste">{b.fuente}</span></p>
    </div>
  )
}

export function UsarDesdeTuAgente({ puente }: { puente: PuenteAgentes | null }): ReactElement {
  const [e, setE] = useState<Estado>(() => (puente ? { tipo: 'pidiendo' } : { tipo: 'sin_app' }))
  useEffect(() => {
    if (!puente) return
    let vivo = true
    void Promise.resolve(puente.pedir({ id: `conexion-${Date.now()}`, tipo: 'talos.conexion' })).then(
      (r) => {
        if (!vivo) return
        if (!r.ok) return setE({ tipo: 'error', texto: r.error.texto })
        const c = leerConexion(r.dato)
        setE(c ? { tipo: 'ok', conexion: c } : { tipo: 'error', texto: t('tuAgente.noSeEntiende') })
      },
      () => { if (vivo) setE({ tipo: 'error', texto: t('tuAgente.noContesta') }) },
    )
    return () => { vivo = false }
  }, [puente])
  return (
    <div data-usar-desde-tu-agente={e.tipo}>
      <ul className="tu-agente__no-cubre" data-no-cubre>
        {NO_CUBRE.map((k) => <li key={k}>{t(k)}</li>)}
      </ul>
      {e.tipo === 'pidiendo' && <p className="ajustes-nota" role="status">{t('tuAgente.mirando')}</p>}
      {e.tipo === 'sin_app' && <p className="ajustes-nota">{t('tuAgente.sinApp')}</p>}
      {e.tipo === 'error' && <p className="ajustes-aviso estado--mirar" role="status" data-sin-conexion>{e.texto}</p>}
      {e.tipo === 'ok' && (
        <>
          <p className="ajustes-nota">{t('tuAgente.proyecto')}<span className="ruta-ajuste" data-proyecto-conexion>{e.conexion.proyecto}</span></p>
          {bloquesParaTuAgente(e.conexion).map((b) => <BloqueCopiable key={b.id} b={b} />)}
        </>
      )}
    </div>
  )
}
