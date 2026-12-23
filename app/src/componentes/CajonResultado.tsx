import type { ReactElement } from 'react'
import type { ReciboEntero, ReciboResumen } from '../api/tipos.ts'
import {
  duracionLlana, estadoDeFila, fechaCorta, nombreDePapel, nombreDePrueba, numeroLlano, textoCaducado, textoCompletoDesconocido,
  textoContradicho, textoIncompleta, textoNoCoinciden, textoVersionAnterior, textoVersionDesconocida, textoViejo,
} from '../dominio/veredictos.ts'
import { t } from '../idioma/idioma.ts'
import { Arbol } from './Arbol.tsx'
import { claseDeTono, IconoVeredicto, IconoVolver } from './iconos.tsx'

interface Props {
  resumen: ReciboResumen
  entero: ReciboEntero | null
  error: string | null
  /** Lo que se enseña es de antes de perder la conexión (o de una carga que falló). */
  viejo: boolean
  /** Cuántos resultados publicados y al día de su misma prueba no coinciden (N-7); 0 si coinciden. */
  noCoinciden: number
  alVolver: () => void
}

function valorLlano(v: unknown): string {
  if (typeof v === 'number') return numeroLlano(v, 6)
  if (typeof v === 'string') return v
  if (typeof v === 'boolean') return v ? t('cajon.si') : t('cajon.no')
  try {
    return JSON.stringify(v) ?? String(v)
  } catch {
    return String(v)
  }
}

/** El resultado abierto, en la columna derecha (la lista le cede su sitio; «volver» la trae de nuevo). */
export function CajonResultado({ resumen, entero, error, viejo, noCoinciden, alVolver }: Props): ReactElement {
  const e = estadoDeFila(resumen, viejo, { noCoinciden })
  const r = entero
  const sobre = resumen.sobre.tipo === 'pieza' ? t('cajon.sobrePieza', { pieza: resumen.sobre.pieza }) : t('cajon.sobreConjunto')
  const noCubre = resumen.no_cubre
  return (
    <div className="cajon" role="region" aria-label={t('cajon.region', { prueba: nombreDePrueba(resumen.orden) })} data-recibo-abierto={resumen.id}>
      <div className="cajon__cabecera">
        <button type="button" className="boton boton--fantasma boton--peq" onClick={alVolver} title={t('cajon.volver.titulo')} data-volver data-hace="volver-a-la-lista">
          <IconoVolver className="icono--peq" />{t('cajon.volver')}
        </button>
      </div>
      <div className="cajon__cuerpo seleccionable">
        <div className="cajon__titular">
          <span className={`fila__guia ${claseDeTono(e.tono)}`}><IconoVeredicto tono={e.tono} /></span>
          <span className="cajon__titulo">
            <span>{nombreDePrueba(resumen.orden)}</span>
            <span className="texto-3">{t('cajon.sobre', { sobre })}</span>
          </span>
          <span className="insignia" data-veredicto={resumen.veredicto ?? ''} data-tono={e.tono}>{e.palabra}</span>
        </div>
        {resumen.mensaje !== null && <p className="mensaje">{resumen.mensaje}</p>}
        {(e.caducado || e.versionAnterior || e.cotejo || e.incompleta || viejo || resumen.veredicto === 'passes' || e.noCoinciden > 0 || e.contradicho || e.versionDesconocida || e.completoDesconocido) && (
          <div className="cajon__marcas">
            {e.noCoinciden > 0 && <span className="insignia insignia--mirar" data-marca="no-coinciden">{t('cajon.noCoinciden', { texto: textoNoCoinciden(e.noCoinciden) })}</span>}
            {e.caducado && <span className="insignia insignia--mirar" data-marca="caducado">{t('cajon.caducado', { texto: textoCaducado() })}</span>}
            {e.contradicho && <span className="insignia insignia--mirar" data-marca="contradicho">{textoContradicho()}</span>}
            {e.versionAnterior && <span className="insignia" data-marca="version-anterior" title={t('cajon.version.titulo', { antes: resumen.version_orden ?? t('comun.desconocido'), hoy: resumen.version_hoy ?? '' })}>{textoVersionAnterior()}</span>}
            {e.versionDesconocida && <span className="insignia" data-marca="version-desconocida">{textoVersionDesconocida()}</span>}
            {e.cotejo && <span className="insignia insignia--contorno" data-marca="cotejo">{e.cotejo}</span>}
            {e.incompleta && <span className="insignia insignia--mirar" data-marca="incompleta">{textoIncompleta()}</span>}
            {e.completoDesconocido && <span className="insignia insignia--mirar" data-marca="completo-desconocido">{textoCompletoDesconocido()}</span>}
            {viejo && <span className="insignia insignia--mirar" data-marca="viejo">{textoViejo()}</span>}
            {resumen.veredicto === 'passes' && e.tono !== 'bien' && (
              <span className="insignia insignia--contorno" data-marca="sin-confirmar">{t('cajon.sinConfirmar')}</span>
            )}
          </div>
        )}

        <div className="rotulo-gris" data-apartado="no_cubre">{t('cajon.noCubre')} {noCubre && <span className="rotulo-gris__cuenta">{noCubre.length}</span>}</div>
        {noCubre === null ? (
          <p className="cajon__texto" data-no-cubre-falta>{t('cajon.noCubre.falta')}</p>
        ) : noCubre.length === 0 ? (
          <p className="cajon__texto">{t('cajon.noCubre.nada')}</p>
        ) : (
          <ul className="lista-puntos" data-no-cubre>{noCubre.map((x, i) => <li key={i}>{x}</li>)}</ul>
        )}

        {r?.que_si_funcionaria && (
          <>
            <div className="rotulo-gris">{t('cajon.queSi')}</div>
            <p className="cajon__texto">{r.que_si_funcionaria}</p>
          </>
        )}

        <div className="rotulo-gris">{t('cajon.medidoSobre')}</div>
        <p className="cajon__texto">{r ? (r.medido_sobre ?? t('cajon.noLoDice')) : error ? '—' : t('cajon.leyendo')}</p>

        <div className="rotulo-gris">{t('cajon.entradas')} <span className="rotulo-gris__cuenta">{resumen.entradas.length}</span></div>
        <table className="tabla">
          <thead><tr><th>{t('cajon.queEs')}</th><th>{t('cajon.fichero')}</th><th>{t('cajon.hoy')}</th></tr></thead>
          <tbody>
            {resumen.entradas.map((en, i) => (
              <tr key={i} data-entrada-al-dia={en.al_dia}>
                <td className="sec">{nombreDePapel(en.papel)}</td>
                <td><span className="ruta">{en.ruta ?? t('comun.desconocido')}</span></td>
                <td className={en.al_dia ? 'estado--bien' : 'estado--mirar'}>{en.al_dia ? t('cajon.igual') : en.sha256_hoy === null ? t('cajon.yaNoEsta') : t('cajon.haCambiado')}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {r?.umbrales && r.umbrales.length > 0 && (
          <>
            <div className="rotulo-gris">{t('cajon.umbrales')} <span className="rotulo-gris__cuenta">{r.umbrales.length}</span></div>
            <table className="tabla">
              <thead><tr><th>{t('cajon.regla')}</th><th className="num">{t('cajon.valor')}</th><th>{t('cajon.deDonde')}</th></tr></thead>
              <tbody>
                {r.umbrales.map((u) => (
                  <tr key={u.clave}>
                    <td><span className="ruta">{u.clave}</span></td>
                    <td className="num">{valorLlano(u.valor)}{u.unidad ? ` ${u.unidad}` : ''}</td>
                    <td className="sec">{u.origen ? u.origen.replace(/_/g, ' ') : t('comun.desconocido')}{u.detalle ? `: ${u.detalle}` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        {r && r.umbrales === null && <p className="cajon__texto texto-3" data-sin-umbrales>{t('cajon.sinUmbrales')}</p>}
        {r && r.raros.length > 0 && (
          <p className="cajon__texto estado--mirar" data-recibo-raro>{t('cajon.raros', { lista: r.raros.join(', ') })}</p>
        )}

        <div className="rotulo-gris">{t('cajon.datos')}</div>
        {r ? <div className="arbol" data-arbol><Arbol valor={r.datos} nombre="datos" /></div> : <p className="cajon__texto">{error ?? t('cajon.leyendo')}</p>}

        <div className="rotulo-gris">{t('cajon.deEste')}</div>
        <dl className="propiedades">
          <dt>{t('cajon.hecho')}</dt><dd>{fechaCorta(resumen.generado)}</dd>
          <dt>{t('cajon.tardo')}</dt><dd>{duracionLlana(resumen.segundos)}</dd>
          <dt>{t('cajon.version')}</dt><dd>{resumen.version_orden ?? t('comun.desconocido')}{resumen.version_hoy && resumen.version_hoy !== resumen.version_orden ? t('cajon.laDeHoy', { hoy: resumen.version_hoy }) : ''}</dd>
          {r?.herramientas && <><dt>{t('cajon.herramientas')}</dt><dd>{r.herramientas.map((h) => `${h.nombre} ${h.version}`).join(' · ')}</dd></>}
          <dt>{t('cajon.fichero')}</dt><dd><span className="ruta">{resumen.ruta}</span></dd>
        </dl>
        {error && <p className="cajon__texto estado--mirar" role="alert">{error}</p>}
      </div>
    </div>
  )
}
