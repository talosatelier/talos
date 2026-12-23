import { memo, useEffect, useState, useSyncExternalStore, type ReactElement } from 'react'
import type { Agentes, AgenteVista, CuentaVista, EstadoAgentes } from '../agentes.ts'
import { duracion, duracionBreve, estadoEnPalabras, hace, porcentajeDeUso, trabaja, usd } from '../dominio/agentes.ts'
import {
  Ficha, IconoAgente, IconoCerrado, IconoDerecha, IconoEnPausa, IconoEquipo, IconoLlave, IconoMas, IconoNecesita, IconoRotulo, IconoTrabajando,
} from './iconos.tsx'
import { numeroLlano } from '../dominio/veredictos.ts'
import { TarjetaPendiente } from './TarjetaPendiente.tsx'
import { irACuentas } from '../cuentas/cuentas.ts'
import { t, type ClaveSimple } from '../idioma/idioma.ts'
import { useIdioma } from '../idioma/react.ts'

const ANTERIORES_DE_GOLPE = 20

export function useAgentes(a: Agentes): EstadoAgentes {
  return useSyncExternalStore(a.suscribir, () => a.estado)
}

/** La hora, al día cada `ms` (para «lleva 1 min 12 s» y «hace 3 min»). */
export function useAhora(ms: number): number {
  const [ahora, setAhora] = useState(Date.now)
  useEffect(() => {
    const reloj = window.setInterval(() => setAhora(Date.now()), ms)
    return () => clearInterval(reloj)
  }, [ms])
  return ahora
}

/** Cuánto lleva, en breve («1 min»); entero, al pasar el ratón. */
function Lleva({ desde }: { desde: number }): ReactElement {
  const ms = useAhora(1000) - desde
  return <span className="agente__lleva" title={t('columna.lleva', { t: duracion(ms) })}> · {duracionBreve(ms)}</span>
}
/** «3 min» (o «ahora»); `frase`: « · hace 3 min» / « · 3 min ago». */
export function Hace({ t: desde, frase = false }: { t: number; frase?: boolean }): ReactElement {
  const ms = useAhora(20_000) - desde
  if (!frase) return <>{hace(ms)}</>
  return <>{ms < 60_000 ? t('columna.haceAhora') : t('columna.hace', { t: hace(ms) })}</>
}

export function IconoDeEstado({ v }: { v: Pick<AgenteVista, 'estado' | 'vivo' | 'pendientes'> }): ReactElement {
  if (v.pendientes.length > 0 || v.estado === 'espera_permiso') return <IconoNecesita />
  if (trabaja(v.estado)) return <IconoTrabajando />
  return v.vivo ? <IconoEnPausa /> : <IconoCerrado />
}

/** Va en el acento: trabaja o te necesita. Lo demás, en gris. */
export const urge = (v: AgenteVista): boolean => v.pendientes.length > 0 || trabaja(v.estado)
export const palabras = (v: AgenteVista): string => estadoEnPalabras(v.estado, { topado: v.topado !== null, pregunta: v.pendientes.some((p) => p.preguntas !== null), motivo: v.motivo, vivo: v.vivo })

/**
 * Lo gastado frente a su tope. Siempre «estimado»: lo calcula el programa, no es la factura. El lanzador lo suma al
 * acabar cada respuesta: mientras trabaja, lo de ahora no está contado, y se dice.
 */
export function textoDeGasto(v: Pick<AgenteVista, 'gasto' | 'tope' | 'estado'>): string {
  const tope = v.tope ? t('columna.tope', { gasto: numeroLlano(v.tope.gasto_usd, 2), vueltas: v.tope.vueltas }) : t('columna.topeNoSe')
  if (v.gasto === null) return t('columna.gastoNoSe', { tope })
  return t('columna.gasto', { usd: usd(v.gasto), ahora: trabaja(v.estado) ? t('columna.sinAhora') : '', tope })
}

const FilaAgente = memo(function FilaAgente({ agentes, v, elegida }: { agentes: Agentes; v: AgenteVista; elegida: boolean }): ReactElement {
  useIdioma()
  const mira = urge(v)
  const conPie = v.deAhora || elegida
  const boton = (accion: NonNullable<AgenteVista['accion']>, texto: ClaveSimple, haciendo: ClaveSimple, hace: string, f: () => void) => (
    <button type="button" className="boton boton--secundario boton--peq" disabled={v.accion !== null} aria-label={t('columna.accionDe', { accion: t(texto), nombre: v.nombre })} onClick={f} data-hace={hace}>{t(v.accion === accion ? haciendo : texto)}</button>
  )
  return (
    <li className="agente" data-agente={v.sesion} data-estado={v.estado ?? 'no_se_sabe'} data-con-pie={conPie ? '' : undefined}>
      <div className="agente__cabeza">
      <button type="button" className={`fila fila--doble agente__fila${elegida ? ' es-elegida' : ''}`} aria-pressed={elegida} onClick={() => agentes.elegir(v.sesion)} data-hace="elegir-agente">
        <span className={`fila__guia${mira ? ' agente__guia--urge' : ''}`}><IconoDeEstado v={v} /></span>
        <span className="fila__cuerpo">
          <span className="fila__linea"><span className="fila__nombre">{v.nombre}</span>{v.modelo && <span className="fila__meta agente__modelo" title={v.modelo}>{/^(?:claude-)?([a-z]+)/.exec(v.modelo)?.[1] ?? v.modelo}</span>}</span>
          {/* Todo en una línea; lo que no cabe entero (cuánto lleva) salta abajo y no se ve: está en su texto al pasar. */}
          <span className="fila__sub agente__estado">
            <span className="agente__que">
              <span className={`recortar${mira ? ' agente__estado--urge' : ''}`}>{palabras(v)}</span>
              {conPie && <span title={textoDeGasto(v)} data-gasto> · {v.gasto === null ? t('columna.gastoNoSeCorto') : t('columna.gastoCorto', { usd: usd(v.gasto) })}</span>}
            </span>
            {v.desde !== null ? <Lleva desde={v.desde} /> : !v.deAhora && v.creada > 0 && <span><Hace t={v.creada} frase /></span>}
          </span>
        </span>
      </button>
      {conPie && (
        <div className="agente__pie">
          {v.vivo && trabaja(v.estado) && boton('parando', 'columna.parar', 'columna.parando', 'parar-agente', () => void agentes.pararAgente(v.sesion))}
          {v.vivo && !trabaja(v.estado) && boton('cerrando', 'columna.cerrar', 'columna.cerrando', 'cerrar-agente', () => void agentes.cerrarAgente(v.sesion))}
          {!v.vivo && boton('retomando', 'columna.retomar', 'columna.retomando', 'retomar-agente', () => void agentes.retomarAgente(v.sesion))}
        </div>
      )}
      </div>
      {v.topado !== null && <p className="agente__aviso" data-topado>{v.topado}</p>}
      {v.aviso && <p className="agente__aviso" role="alert" data-aviso-agente>{v.aviso.titulo} {v.aviso.texto}</p>}
      {v.pendientes.length > 0 && <div className="agente__pendientes">{v.pendientes.map((p) => <TarjetaPendiente key={p.peticion} agentes={agentes} p={p} />)}</div>}
    </li>
  )
})

const VENTANAS = new Map<string, ClaveSimple>([['five_hour', 'columna.ventana.five_hour'], ['seven_day', 'columna.ventana.seven_day']])

function Cuenta({ c }: { c: CuentaVista }): ReactElement {
  const pct = porcentajeDeUso(c.uso?.utilizacion ?? null)
  const ventana = VENTANAS.get(c.uso?.ventana ?? '')
  const usado = t('columna.usado', { pct: pct ?? '', ventana: ventana ? t(ventana) : '' })
  return (
    <li data-cuenta-agentes={c.id}>
      <div className="fila fila--doble fila--dato">
        <span className="fila__guia"><IconoLlave /></span>
        <span className="fila__cuerpo">
          <span className="fila__linea">
            <span className="fila__nombre">{c.nombre}</span>
            {pct !== null && <span className="fila__meta" title={usado}>{pct} %</span>}
          </span>
          {pct !== null && <span className="medidor" role="img" aria-label={usado} title={usado}><span className="medidor__lleno" style={{ width: `${Math.min(100, pct)}%` }} /></span>}
          {pct === null && <span className="cuenta__uso" title={t('columna.usoNoSe.titulo')}>{t('columna.usoNoSe')}</span>}
        </span>
      </div>
      {c.problema && <p className="agente__aviso" data-problema-cuenta>{c.problema}</p>}
    </li>
  )
}

/** Los apartados «Agentes» y «Cuentas» con agentes de verdad (sin el puente, App pone los de siempre, apagados). */
export function ApartadosAgentes({ agentes }: { agentes: Agentes }): ReactElement {
  const e = useAgentes(agentes)
  const [verAnteriores, setVerAnteriores] = useState(false)
  const [todas, setTodas] = useState(false)
  const deAhora = e.agentes.filter((v) => v.deAhora)
  const anteriores = e.agentes.filter((v) => !v.deAhora)
  const enseñadas = todas ? anteriores : anteriores.slice(0, ANTERIORES_DE_GOLPE)
  return (
    <>
      <section className="seccion" data-apartado="agentes" data-sec="agentes">
        <div className="seccion__cabecera">
          <span className="rotulo"><IconoRotulo /><Ficha Icono={IconoAgente} />{t('columna.agentes')}{deAhora.length > 0 && <span className="rotulo__cuenta">{deAhora.length}</span>}</span>
        </div>
        {e.problema !== null && <p className="parrafo" role="alert" data-problema-agentes>{t('columna.problema', { problema: e.problema })}</p>}
        {deAhora.length === 0 && e.problema === null && (
          <p className="parrafo">{t(e.conexion === 'conectando' ? 'columna.preguntando' : 'columna.ninguno')}</p>
        )}
        {deAhora.length > 0 && <ul className="agentes">{deAhora.map((v) => <FilaAgente key={v.sesion} agentes={agentes} v={v} elegida={v.sesion === e.elegida} />)}</ul>}
        {anteriores.length > 0 && (
          <>
            <button type="button" className="rotulo-gris rotulo-gris--boton" aria-expanded={verAnteriores} onClick={() => setVerAnteriores(!verAnteriores)} data-hace="desplegar-sesiones">
              <IconoDerecha />{t('columna.anteriores')} <span className="rotulo-gris__cuenta">{anteriores.length}</span>
            </button>
            {verAnteriores && (
              <ul className="agentes">
                {enseñadas.map((v) => <FilaAgente key={v.sesion} agentes={agentes} v={v} elegida={v.sesion === e.elegida} />)}
                {enseñadas.length < anteriores.length && <li><button type="button" className="boton boton--fantasma boton--peq agentes__mas" onClick={() => setTodas(true)} data-hace="ver-todas-las-sesiones">{t('columna.verLas', { n: anteriores.length })}</button></li>}
              </ul>
            )}
          </>
        )}
      </section>
      <section className="seccion" data-apartado="cuentas" data-sec="cuentas">
        <div className="seccion__cabecera">
          <span className="rotulo"><IconoRotulo /><Ficha Icono={IconoLlave} />{t('columna.cuentas')}</span>
          <button type="button" className="boton-icono seccion__accion" aria-label={t('cuentas.columna.anadir')} title={t('cuentas.columna.anadir')} onClick={() => irACuentas('elegir')} data-hace="anadir-cuenta"><IconoMas /></button>
        </div>
        {e.cuentas.length > 0
          ? <ul className="agentes">{e.cuentas.map((c) => <Cuenta key={c.id} c={c} />)}</ul>
          : <p className="parrafo">{e.problemaCuentas !== null ? t('columna.cuentasNoSe', { problema: e.problemaCuentas }) : t(e.cuentasLeidas ? 'columna.sinCuentas' : 'columna.preguntandoCuentas')}</p>}
        <button type="button" className="fila" onClick={() => irACuentas('modelos')} data-hace="modelos-del-equipo">
          <span className="fila__guia"><IconoEquipo /></span><span className="fila__texto">{t('cuentas.columna.equipo')}</span>
        </button>
      </section>
    </>
  )
}

/** Lo de los agentes en la barra de abajo: cuántos trabajan o esperan, y si alguno te necesita. */
export function BarraAgentes({ agentes }: { agentes: Agentes }): ReactElement {
  const e = useAgentes(agentes)
  const n = e.agentes.filter((v) => v.vivo).length
  const esperan = e.agentes.filter((v) => v.pendientes.length > 0).length
  return (
    <span className="barra-estado__dato" role="status" data-barra-agentes>
      <IconoAgente />
      {e.conexion === 'error' ? t('columna.barra.noSe') : e.conexion === 'conectando' ? t('columna.barra.preguntando') : n === 0 ? t('columna.barra.ninguno') : t('columna.barra.n', { n })}
      {esperan > 0 && <> · <span className="agente__estado--urge">{t('columna.barra.necesitan', { n: esperan })}</span></>}
    </span>
  )
}

/** En lugar de «solo lectura», que con agentes no es verdad: ellos sí pueden escribir. Y quién paga. */
export function BarraQuienEscribe({ agentes }: { agentes: Agentes }): ReactElement {
  const e = useAgentes(agentes)
  const elegido = e.agentes.find((v) => v.sesion === e.elegida)
  const c = e.cuentas.find((x) => x.id === (elegido?.cuenta ?? e.cuentaElegida))
  const pct = porcentajeDeUso(c?.uso?.utilizacion ?? null)
  return (
    <>
      <span className="barra-estado__dato" title={t('columna.escriben.titulo')} data-quien-escribe>{t('columna.escriben')}</span>
      {c && <span className="barra-estado__dato" data-quien-paga><IconoLlave />{t('columna.paga', { nombre: c.nombre })}{pct !== null && t('columna.pagaUsado', { pct })}</span>}
    </>
  )
}
