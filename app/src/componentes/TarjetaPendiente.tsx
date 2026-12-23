import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactElement, type RefObject } from 'react'
import type { Agentes, PendienteVista } from '../agentes.ts'
import { aLaVista, describirPermiso, type Pregunta } from '../dominio/agentes.ts'
import { IconoEscudo, IconoNotas } from './iconos.tsx'
import { t } from '../idioma/idioma.ts'

/** Lo que una tarjeta tiene que llevar quieta para que un clic valga. */
const QUIETA_MS = 400

/** El «no» que deja seguir al agente cuando lo suyo pasa de lo que deja ver el lanzador (256 KiB). */
const partelo = (): string => t('tarjeta.partelo')

/**
 * Un clic solo vale si la tarjeta lleva un momento en su sitio: al contestar una, la de debajo sube justo al punto
 * donde está el ratón, y el segundo clic de un doble clic no puede aprobar otra orden. Si no vale, se dice. Se mira su
 * sitio en la pantalla, también al desplazar: al quitarse una tarjeta, la columna puede desplazarse sola.
 */
function useQuieta(ref: RefObject<HTMLElement | null>): { mover: string | null; si: (f: () => void) => () => void } {
  const visto = useRef({ y: NaN, desde: 0 })
  const [mover, setMover] = useState<string | null>(null)
  const mirar = () => {
    const y = Math.round(ref.current?.getBoundingClientRect().top ?? NaN)
    if (y !== visto.current.y) visto.current = { y, desde: performance.now() }
    return performance.now() - visto.current.desde >= QUIETA_MS
  }
  useLayoutEffect(() => { mirar() })
  useEffect(() => {
    const reloj = window.setInterval(mirar, 100)
    return () => clearInterval(reloj)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const si = (f: () => void) => () => {
    if (mirar()) {
      setMover(null)
      f()
    } else setMover(t('tarjeta.seMovio'))
  }
  return { mover, si }
}

/** Una petición que espera a la persona: un permiso o una pregunta. `quien`: se dice cuando no va debajo de su agente. */
export function TarjetaPendiente({ agentes, p, quien }: { agentes: Agentes; p: PendienteVista; quien?: string }): ReactElement {
  return p.preguntas === null ? <TarjetaPermiso agentes={agentes} p={p} quien={quien} /> : <TarjetaPregunta agentes={agentes} p={p} preguntas={p.preguntas} quien={quien} />
}

function TarjetaPermiso({ agentes, p, quien }: { agentes: Agentes; p: PendienteVista; quien: string | undefined }): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const id = useId()
  const { mover, si } = useQuieta(ref)
  const d = useMemo(() => describirPermiso(p.herramienta, p.entrada, p.recortada), [p.herramienta, p.entrada, p.recortada])
  const [entera, setEntera] = useState(false)
  const [motivo, setMotivo] = useState<string | null>(null)
  const sinVer = d.larga && !entera
  const porQueNo = !d.aprobable
    ? t(d.completa ? 'tarjeta.sinSobre' : 'tarjeta.noEntera')
    : sinVer ? t('tarjeta.abrela') : null
  const apagado = p.contestando || porQueNo !== null
  return (
    <div className="permiso" ref={ref} role="group" aria-label={`${quien ? `${quien}: ` : ''}${d.titulo}`} data-permiso={p.peticion} data-herramienta={p.herramienta}>
      {quien && <div className="permiso__quien">{quien}</div>}
      <div className="permiso__titulo"><IconoEscudo />{d.titulo}</div>
      <div className={`permiso__que${sinVer ? ' es-recortada' : ''}`} data-orden-entera={sinVer ? 'no' : 'si'}>
        {d.partes.map((x, i) => (
          <div key={i} className="permiso__parte">
            {x.clave !== null && <span className="permiso__clave">{x.clave}</span>}
            <code className="codigo-linea">{x.valor}</code>
          </div>
        ))}
      </div>
      {d.larga && (
        <button type="button" className="boton boton--secundario boton--peq permiso__entera" aria-expanded={entera} onClick={() => setEntera(!entera)} data-hace="ver-orden-entera">
          {t(entera ? 'tarjeta.recortarla' : 'tarjeta.verEntera')}
        </button>
      )}
      {d.dice !== null && <p className="permiso__dice">{t('tarjeta.dice', { dice: d.dice })}</p>}
      {d.terminal && <p className="permiso__nota" data-aviso-red>{t(d.red ? 'tarjeta.internet' : 'tarjeta.encerrada')}</p>}
      {porQueNo && <p className="permiso__nota" id={id} data-por-que-no>{porQueNo}</p>}
      {motivo === null ? (
        <div className="permiso__botones">
          <button type="button" className="boton boton--peq" disabled={apagado} aria-describedby={porQueNo ? id : undefined} onClick={si(() => void agentes.responderPermiso(p.peticion, 'si'))} data-hace="permiso-si">{t('tarjeta.si')}</button>
          <button type="button" className="boton boton--secundario boton--peq" disabled={apagado} aria-describedby={porQueNo ? id : undefined} title={d.aprobable ? t('tarjeta.enSesion.titulo', { que: d.enSesion }) : undefined}
            onClick={si(() => void agentes.responderPermiso(p.peticion, 'si', { recordar: true }))} data-hace="permiso-si-sesion">{t('tarjeta.siSesion')}</button>
          <button type="button" className="boton boton--fantasma boton--peq" disabled={p.contestando} onClick={si(() => setMotivo(d.completa ? '' : partelo()))} data-hace="permiso-no">{t('tarjeta.noPorQue')}</button>
        </div>
      ) : (
        <div className="permiso__motivo">
          <textarea className="campo" rows={2} maxLength={2000} value={motivo} autoFocus onChange={(e) => setMotivo(e.target.value)} placeholder={t('tarjeta.porQueNo.ph')} aria-label={t('tarjeta.porQueNo.aria')} data-hace="motivo-del-no" />
          <div className="permiso__botones">
            <button type="button" className="boton boton--peq" disabled={p.contestando} onClick={() => void agentes.responderPermiso(p.peticion, 'no', { motivo })} data-hace="enviar-no">{t('tarjeta.decirNo')}</button>
            <button type="button" className="boton boton--fantasma boton--peq" disabled={p.contestando} onClick={() => setMotivo(null)} data-hace="volver-del-no">{t('tarjeta.volver')}</button>
          </div>
        </div>
      )}
      <Pie p={p} mover={mover} />
    </div>
  )
}

function Pie({ p, mover }: { p: PendienteVista; mover: string | null }): ReactElement {
  return (
    <div role="status">
      {p.contestando && <p className="permiso__nota">{t('tarjeta.enviando')}</p>}
      {mover && !p.contestando && <p className="permiso__nota" data-recien-movida>{mover}</p>}
      {p.error && <p className="permiso__nota permiso__nota--fuerte" data-error-permiso>{t('tarjeta.noContestado', { error: p.error })}</p>}
    </div>
  )
}

function TarjetaPregunta({ agentes, p, preguntas, quien }: { agentes: Agentes; p: PendienteVista; preguntas: Pregunta[]; quien: string | undefined }): ReactElement {
  const ref = useRef<HTMLDivElement>(null)
  const id = useId()
  const { mover, si } = useQuieta(ref)
  const [elegidas, setElegidas] = useState<Record<number, string[]>>({})
  const [escritas, setEscritas] = useState<Record<number, string>>({})
  const respuestaDe = (q: Pregunta, i: number): string => {
    const escrita = (escritas[i] ?? '').trim()
    if (!q.varias && escrita !== '') return escrita
    return [...(elegidas[i] ?? []), ...(escrita ? [escrita] : [])].join(', ')
  }
  const falta = preguntas.some((q, i) => respuestaDe(q, i) === '')
  return (
    <div className="permiso" ref={ref} role="group" aria-label={`${quien ? `${quien}: ` : ''}${t('tarjeta.pregunta')}`} data-pregunta={p.peticion}>
      {quien && <div className="permiso__quien">{quien}</div>}
      <div className="permiso__titulo"><IconoNotas />{t('tarjeta.preguntas', { n: Math.max(1, preguntas.length) })}</div>
      {preguntas.length === 0 && <p className="permiso__nota">{t('tarjeta.noEnteraPregunta')}</p>}
      {preguntas.map((q, i) => (
        <fieldset key={i} className="pregunta">
          <legend>{aLaVista(q.pregunta)}</legend>
          {q.opciones.map((o) => (
            <label key={o} className="pregunta__opcion">
              <input
                type={q.varias ? 'checkbox' : 'radio'} name={`${id}-${i}`} checked={(elegidas[i] ?? []).includes(o)} data-hace="elegir-opcion"
                onChange={(e) => {
                  setElegidas({ ...elegidas, [i]: q.varias ? q.opciones.filter((x) => (x === o ? e.target.checked : (elegidas[i] ?? []).includes(x))) : [o] })
                  if (!q.varias) setEscritas({ ...escritas, [i]: '' })
                }}
              />
              <span>{aLaVista(o)}</span>
            </label>
          ))}
          <input
            className="campo" type="text" maxLength={4000} value={escritas[i] ?? ''} placeholder={t(q.opciones.length > 0 ? 'tarjeta.otra' : 'tarjeta.tuya')} aria-label={t('tarjeta.otraDe', { pregunta: q.pregunta })} data-hace="escribir-respuesta"
            onChange={(e) => {
              setEscritas({ ...escritas, [i]: e.target.value })
              if (!q.varias && e.target.value.trim() !== '') setElegidas({ ...elegidas, [i]: [] })
            }}
          />
        </fieldset>
      ))}
      {preguntas.length > 0 && (
        <div className="permiso__botones">
          <button type="button" className="boton boton--peq" disabled={falta || p.contestando} title={falta ? t('tarjeta.contestaAntes') : undefined} data-hace="contestar-pregunta"
            onClick={si(() => void agentes.responderPregunta(p.peticion, Object.fromEntries(preguntas.map((q, i) => [q.pregunta, respuestaDe(q, i)]))))}>{t('tarjeta.contestar')}</button>
        </div>
      )}
      <Pie p={p} mover={mover} />
    </div>
  )
}
