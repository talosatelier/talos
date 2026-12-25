import { Fragment, useState, type ReactElement, type ReactNode } from 'react'
import type { Falta, ReciboRaro, ReciboResumen, Recibos } from '../api/tipos.ts'
import { anteriores, instante, pruebasDelConjunto, pruebasDeUnaPieza, recuento, type Grupo } from '../dominio/pruebas.ts'
import {
  CATEGORIAS, diaCorto, estadoDeFila, fechaCorta, mensajeCorto, nombreDePrueba, palabraDeCategoria, palabraDeVeredicto, textoCaducado,
  textoCompletoDesconocido, textoContradicho, textoIncompleta, textoNoCoinciden, textoVersionAnterior, textoVersionDesconocida, textoViejo,
} from '../dominio/veredictos.ts'
import { t } from '../idioma/idioma.ts'
import type { Elegido } from './PanelVisor.tsx'
import { claseDeTono, Ficha, IconElectronics, IconMachining, IconoCubo, IconoDeAntes, IconoPruebas, IconoRotulo, IconoVeredicto, IconoVolver } from './iconos.tsx'

interface Props {
  recibos: Recibos | null
  /** Por qué no se pudieron leer las pruebas (o null). */
  error: string | null
  /** Lo que hay es de antes de perder la conexión: nada sale en verde. */
  viejo: boolean
  elegido: Elegido | null
  /** Ruta del sólido de la pieza elegida (para casar las del conjunto en las que entra). */
  rutaSolido: string | null
  /** Una línea que dice qué es lo elegido («pieza impresa · 4 416 triángulos», «tornillo M2x6 · une a y b»). */
  queEs: string | null
  abierto: ReciboResumen | null
  alAbrir: (r: ReciboResumen) => void
  alSoltar: () => void
  cargando: boolean
  /** Enters «Machining» with the chosen part; null if it is not a part or the app does not offer it. */
  alMecanizar?: (() => void) | null
  /** Enters «Electronics» with the chosen component; null if it is not one or the app does not offer it. */
  alElectronics?: (() => void) | null
}

export const mismoResultado = (a: ReciboResumen, b: ReciboResumen): boolean =>
  a.id === b.id && a.ruta === b.ruta && JSON.stringify(a.sobre) === JSON.stringify(b.sobre)

function FilaPrueba({ r, abierto, alAbrir, conPieza, viejo, masNuevo, conFecha, noCoinciden = 0 }: {
  r: ReciboResumen; abierto: ReciboResumen | null; alAbrir: (r: ReciboResumen) => void; conPieza: boolean; viejo: boolean
  masNuevo?: ReciboResumen | null; conFecha?: boolean
  /** Cuántos resultados publicados y al día de su grupo no coinciden (N-7): ninguna fila del grupo va en verde. */
  noCoinciden?: number
}): ReactElement {
  const e = estadoDeFila(r, viejo, { noCoinciden })
  const pieza = conPieza && r.sobre.tipo === 'pieza' ? r.sobre.pieza : null
  const notas = [
    e.noCoinciden > 0 ? textoNoCoinciden(e.noCoinciden) : null,
    e.versionDesconocida ? textoVersionDesconocida() : null,
    e.contradicho ? textoContradicho() : null,
    e.cotejo,
    e.incompleta ? textoIncompleta() : null,
    e.completoDesconocido ? textoCompletoDesconocido() : null,
    masNuevo ? t('pruebas.masNuevo') : null,
    conFecha ? fechaCorta(r.generado) : null,
  ].filter(Boolean)
  return (
    <button
      type="button"
      className="fila fila--doble"
      aria-current={abierto !== null && mismoResultado(abierto, r)}
      data-recibo={r.id}
      data-orden={r.orden ?? ''}
      data-pieza={r.sobre.tipo === 'pieza' ? r.sobre.pieza : ''}
      data-caducado={e.caducado}
      data-tono={e.tono}
      data-mas-nuevo={masNuevo ? masNuevo.id : undefined}
      data-no-coinciden={e.noCoinciden > 0 ? e.noCoinciden : undefined}
      data-hace="abrir-resultado"
      onClick={() => alAbrir(r)}
    >
      <span className={`fila__guia ${claseDeTono(e.tono)}`}><IconoVeredicto tono={e.tono} /></span>
      <span className="fila__cuerpo">
        <span className="fila__linea">
          <span className="fila__nombre">{nombreDePrueba(r.orden)}{pieza && <span className="fila__pieza"> · {pieza}</span>}</span>
          <span className="fila__fin">
            {e.versionAnterior && (
              <span className="fila__antes" role="img" data-marca="version-anterior" aria-label={textoVersionAnterior()} title={t('pruebas.versionAnterior.titulo', { texto: textoVersionAnterior(), antes: r.version_orden ?? t('comun.desconocido'), hoy: r.version_hoy ?? '' })}><IconoDeAntes className="icono--peq" /></span>
            )}
            {e.caducado && <span className="insignia insignia--mirar" data-marca="caducado" title={t('pruebas.caducado.titulo')}>{textoCaducado()}</span>}
            <span className="insignia" data-veredicto={r.veredicto ?? ''}>{e.palabra}</span>
          </span>
        </span>
        {r.mensaje !== null && <span className="fila__sub fila__sub--recortar" title={r.mensaje}>{mensajeCorto(r.mensaje)}</span>}
        {notas.length > 0 && <span className="fila__nota fila__sub--recortar" title={notas.join(' · ')}>{notas.join(' · ')}</span>}
      </span>
    </button>
  )
}

/** Los resultados al día de un grupo que no coinciden (N-7), cada uno con su botón para abrirlo. */
function NoCoinciden({ g, abierto, alAbrir }: { g: Grupo; abierto: ReciboResumen | null; alAbrir: (r: ReciboResumen) => void }): ReactElement | null {
  if (g.noCoinciden.length === 0) return null
  return (
    <div className="no-coinciden" data-no-coinciden-lista={g.noCoinciden.length}>
      {g.noCoinciden.map((r) => (
        <button
          key={`${r.id}:${r.ruta}`} type="button" className="boton boton--texto texto-mini" data-hace="abrir-resultado" data-abre={r.id}
          aria-current={abierto !== null && mismoResultado(abierto, r)} onClick={() => alAbrir(r)}
        >
          {t('pruebas.abrirEl', { fecha: fechaCorta(r.generado), palabra: palabraDeVeredicto(r.veredicto) })}
        </button>
      ))}
    </div>
  )
}

function ListaGrupos({ grupos, abierto, alAbrir, conPieza, viejo }: { grupos: Grupo[]; abierto: ReciboResumen | null; alAbrir: (r: ReciboResumen) => void; conPieza: boolean; viejo: boolean }): ReactElement | null {
  if (grupos.length === 0) return null
  return (
    <div className="lista">
      {grupos.map((g) => (
        <Fragment key={g.clave}>
          <FilaPrueba r={g.principal} abierto={abierto} alAbrir={alAbrir} conPieza={conPieza} viejo={viejo} masNuevo={g.masNuevoSinContrastar} noCoinciden={g.noCoinciden.length} />
          <NoCoinciden g={g} abierto={abierto} alAbrir={alAbrir} />
        </Fragment>
      ))}
    </div>
  )
}

/** Los resultados que no son los de la fila, detrás de UNA etiqueta por sección (§7.9): «12 resultados anteriores». */
/** Cuántos resultados anteriores se pintan de cada vez: con miles, pintarlos todos de golpe congela la ventana segundos. */
export const ANTERIORES_POR_TANDA = 200

function Anteriores({ grupos, abierto, alAbrir, conPieza, viejo }: { grupos: Grupo[]; abierto: ReciboResumen | null; alAbrir: (r: ReciboResumen) => void; conPieza: boolean; viejo: boolean }): ReactElement | null {
  const [desplegado, setDesplegado] = useState(false)
  const [cuantos, setCuantos] = useState(ANTERIORES_POR_TANDA)
  const lista = anteriores(grupos)
  if (lista.length === 0) return null
  // Un resultado anterior de un grupo cuyos resultados al día no coinciden tampoco va en verde (N-7).
  const noCoinciden = new Map<ReciboResumen, number>()
  for (const g of grupos) for (const r of g.mas) noCoinciden.set(r, g.noCoinciden.length)
  return (
    <>
      <div className="mas-resultados">
        <button type="button" className="boton boton--texto texto-mini" aria-expanded={desplegado} data-hace="desplegar-anteriores" onClick={() => setDesplegado(!desplegado)}>
          {desplegado ? t('pruebas.ocultarAnteriores') : t('pruebas.anteriores', { n: lista.length })}
        </button>
      </div>
      {desplegado && (
        <div className="lista lista--anidada" data-anteriores={lista.length}>
          {lista.slice(0, cuantos).map((r) => (
            <div key={`${r.id}:${r.ruta}:${JSON.stringify(r.sobre)}`}>
              <FilaPrueba r={r} abierto={abierto} alAbrir={alAbrir} conPieza={conPieza} viejo={viejo} noCoinciden={noCoinciden.get(r) ?? 0} />
              <span className="lista__donde">{fechaCorta(r.generado)} · {r.ruta}</span>
            </div>
          ))}
          {lista.length > cuantos && (
            <div className="mas-resultados">
              <button type="button" className="boton boton--texto texto-mini" data-mas-anteriores data-hace="ver-mas-anteriores" onClick={() => setCuantos(cuantos + ANTERIORES_POR_TANDA)}>
                {t('pruebas.verMas', { n: Math.min(ANTERIORES_POR_TANDA, lista.length - cuantos), quedan: lista.length - cuantos })}
              </button>
            </div>
          )}
        </div>
      )}
    </>
  )
}

function FilasFaltan({ faltan, conPieza }: { faltan: Falta[]; conPieza: boolean }): ReactElement | null {
  if (faltan.length === 0) return null
  return (
    <div className="lista">
      {faltan.map((f, i) => (
        <div key={`${f.orden}:${f.sobre.tipo === 'pieza' ? f.sobre.pieza : 'c'}:${i}`} className="fila es-apagada" data-falta={f.orden}>
          <span className={`fila__guia ${claseDeTono('sin_hacer')}`}><IconoVeredicto tono="sin_hacer" /></span>
          <span className="fila__texto">{nombreDePrueba(f.orden)}{conPieza && f.sobre.tipo === 'pieza' && <span className="fila__pieza"> · {f.sobre.pieza}</span>}</span>
          <span className="fila__fin"><span className="insignia insignia--contorno">{t('pruebas.sinHacer')}</span></span>
        </div>
      ))}
    </div>
  )
}

function FilasRaras({ raros }: { raros: ReciboRaro[] }): ReactElement | null {
  if (raros.length === 0) return null
  return (
    <section className="seccion" data-raros={raros.length}>
      <div className="seccion__cabecera">
        <span className="rotulo"><IconoRotulo />{t('pruebas.raros')}<span className="rotulo__cuenta">{raros.length}</span></span>
      </div>
      <div className="lista">
        {raros.map((x) => (
          <div key={x.indice} className="fila fila--doble es-apagada" data-recibo-raro={x.campo}>
            <span className={`fila__guia ${claseDeTono('gris')}`}><IconoVeredicto tono="gris" /></span>
            <span className="fila__cuerpo">
              <span className="fila__linea"><span className="fila__nombre">{t('pruebas.raro')}</span></span>
              <span className="fila__sub">{t('pruebas.raro.campo', { campo: x.campo })}{x.ruta ? ` · ${x.ruta}` : ''}</span>
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}

/** Una sección de la columna. `sec`: de qué es (pruebas del conjunto o de piezas), para su ficha de color con marco. */
function Seccion({ titulo, cuenta, sec, children }: { titulo: string; cuenta: number | null; sec: 'pruebas' | 'piezas'; children: ReactNode }): ReactElement {
  return (
    <section className="seccion" data-sec={sec}>
      <div className="seccion__cabecera">
        <span className="rotulo"><IconoRotulo /><Ficha Icono={sec === 'piezas' ? IconoCubo : IconoPruebas} />{titulo}{cuenta !== null && <span className="rotulo__cuenta">{cuenta}</span>}</span>
      </div>
      {children}
    </section>
  )
}

/** Qué quiere decir el icono de las filas, una vez, si alguna lo lleva (D-086). */
function LeyendaDeAntes({ recibos, viejo }: { recibos: ReciboResumen[]; viejo: boolean }): ReactElement | null {
  if (!recibos.some((r) => estadoDeFila(r, viejo, {}).versionAnterior)) return null
  return <p className="parrafo texto-mini leyenda-antes" data-leyenda-antes><IconoDeAntes className="icono--peq" />{textoVersionAnterior()}</p>
}

function Vacio({ children }: { children: ReactNode }): ReactElement {
  return <p className="parrafo">{children}</p>
}

const ORDEN_RECUENTO = [...CATEGORIAS.keys()]

export function lineaRecuento(grupos: Grupo[], viejo: boolean): string {
  const r = recuento(grupos, viejo)
  const claves = [...ORDEN_RECUENTO.filter((k) => r.has(k)), ...[...r.keys()].filter((k) => !ORDEN_RECUENTO.includes(k) && k !== 'caducada')]
  const partes = claves.map((k) => t('veredicto.cuenta', { n: r.get(k) ?? 0, palabra: palabraDeCategoria(k) }))
  const caducadas = r.get('caducada') ?? 0
  if (caducadas) partes.push(t('veredicto.caducada', { n: caducadas }))
  return partes.join(' · ')
}

/** El día del resultado más reciente que trae fecha legible, o null. */
function ultimoDia(recibos: ReciboResumen[]): string | null {
  let mejor: ReciboResumen | null = null
  for (const r of recibos) if (instante(r.generado) > (mejor ? instante(mejor.generado) : -Infinity)) mejor = r
  return mejor ? diaCorto(mejor.generado) : null
}

/** Lo que se desplaza de la columna derecha: las pruebas. Las simulaciones y las notas van debajo, fijas (App.tsx). */
export function ColumnaPruebas({ recibos, error, viejo, elegido, rutaSolido, queEs, abierto, alAbrir, alSoltar, cargando, alMecanizar = null, alElectronics = null }: Props): ReactElement {
  let cuerpo: ReactElement
  const fecha = recibos ? ultimoDia(recibos.recibos) : null
  const comun = { abierto, alAbrir, viejo }
  if (!recibos) {
    cuerpo = error
      ? <p className="parrafo estado--mirar" role="alert" data-error-recibos>{t('pruebas.errorLeer', { error })}</p>
      : <Vacio>{cargando ? t('pruebas.leyendo') : t('pruebas.sinConjunto')}</Vacio>
  } else if (elegido && elegido.tipo === 'pieza' && rutaSolido) {
    const p = pruebasDeUnaPieza(recibos.recibos, recibos.faltan, elegido.id, rutaSolido)
    cuerpo = (
      <>
        <Seccion titulo={t('pruebas.dePieza')} cuenta={p.dePieza.length} sec="piezas">
          {p.dePieza.length + p.faltanPieza.length === 0 && <Vacio>{t('pruebas.dePieza.ninguna')}</Vacio>}
          <ListaGrupos grupos={p.dePieza} conPieza={false} {...comun} />
          <FilasFaltan faltan={p.faltanPieza} conPieza={false} />
          <Anteriores grupos={p.dePieza} conPieza={false} {...comun} />
        </Seccion>
        <Seccion titulo={t('pruebas.enLasQueEntra')} cuenta={p.delConjunto.length} sec="pruebas">
          {p.delConjunto.length + p.faltanConjunto.length === 0 && <Vacio>{t('pruebas.enLasQueEntra.ninguna')}</Vacio>}
          <ListaGrupos grupos={p.delConjunto} conPieza={false} {...comun} />
          <FilasFaltan faltan={p.faltanConjunto} conPieza={false} />
          <Anteriores grupos={p.delConjunto} conPieza={false} {...comun} />
          {p.conjuntoSinElla.length > 0 && (
            <Vacio>{t('pruebas.sinElla', { n: p.conjuntoSinElla.length })}</Vacio>
          )}
        </Seccion>
        <FilasRaras raros={recibos.raros} />
        <LeyendaDeAntes recibos={recibos.recibos} viejo={viejo} />
      </>
    )
  } else {
    const p = pruebasDelConjunto(recibos.recibos, recibos.faltan)
    cuerpo = (
      <>
        {elegido && (
          <Vacio>{elegido.tipo === 'tornillo' ? t('pruebas.porSeparado.tornillo') : t('pruebas.porSeparado.componente')}</Vacio>
        )}
        <Seccion titulo={t('pruebas.delConjunto')} cuenta={p.conjunto.length} sec="pruebas">
          {p.conjunto.length + p.faltanConjunto.length === 0 && <Vacio>{t('pruebas.delConjunto.ninguna')}</Vacio>}
          <ListaGrupos grupos={p.conjunto} conPieza={false} {...comun} />
          <FilasFaltan faltan={p.faltanConjunto} conPieza={false} />
          <Anteriores grupos={p.conjunto} conPieza={false} {...comun} />
        </Seccion>
        <Seccion titulo={t('pruebas.deCadaPieza')} cuenta={p.piezas.length} sec="piezas">
          {p.piezas.length + p.faltanPiezas.length === 0 && <Vacio>{t('pruebas.deCadaPieza.ninguna')}</Vacio>}
          <ListaGrupos grupos={p.piezas} conPieza {...comun} />
          <FilasFaltan faltan={p.faltanPiezas} conPieza />
          <Anteriores grupos={p.piezas} conPieza {...comun} />
        </Seccion>
        <FilasRaras raros={recibos.raros} />
        {recibos.recibos.length > 0 && <p className="parrafo texto-mini" data-recuento>{lineaRecuento([...p.conjunto, ...p.piezas], viejo)}</p>}
        <LeyendaDeAntes recibos={recibos.recibos} viejo={viejo} />
      </>
    )
  }
  return (
    <>
      <div className="panel__cabecera">
        {elegido ? (
          <button type="button" className="boton boton--fantasma boton--peq volver-conjunto" onClick={alSoltar} title={t('pruebas.volverConjunto.titulo')} data-hace="volver-al-conjunto">
            <IconoVolver className="icono--peq" />{t('pruebas.volverConjunto')}
          </button>
        ) : (
          <span className="texto-peq texto-3 recortar">{t('pruebas.conjuntoEntero')}</span>
        )}
        {fecha && <span className="panel__cabecera-fin texto-mini texto-3">{t('pruebas.resultadosDel', { fecha })}</span>}
      </div>
      <div className="panel__cuerpo seleccionable" data-vista={elegido?.tipo === 'pieza' ? `pieza:${elegido.id}` : 'conjunto'}>
        {viejo && (
          <p className="parrafo estado--mirar" role="status" data-viejos>{t('pruebas.viejos', { viejo: textoViejo() })}</p>
        )}
        {recibos && error && <p className="parrafo estado--mirar" role="alert" data-error-recibos>{t('pruebas.errorLeer', { error })}</p>}
        {elegido && (
          <div className="pieza-elegida" data-elegido={elegido.id}>
            <span className="rotulo"><IconoRotulo />{elegido.tipo === 'pieza' ? t('pruebas.elegida.pieza') : elegido.tipo === 'tornillo' ? t('pruebas.elegida.tornillo') : t('pruebas.elegida.componente')}</span>
            <h2 className="pieza-elegida__titulo">{elegido.id}</h2>
            {queEs && <div className="texto-peq texto-3">{queEs}</div>}
            {alMecanizar && <button type="button" className="boton boton--contorno boton--peq pieza-elegida__machining" onClick={alMecanizar} data-hace="machine-this-part"><IconMachining />{t('machining.part.machine')}</button>}
            {alElectronics && <button type="button" className="boton boton--contorno boton--peq pieza-elegida__electronics" onClick={alElectronics} data-hace="component-electronics"><IconElectronics />{t('electronics.component.see')}</button>}
          </div>
        )}
        {cuerpo}
      </div>
    </>
  )
}
