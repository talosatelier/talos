// El apartado «Simulaciones» de la columna derecha: fijo entre las pruebas y las notas, con una fila por tipo. A la
// izquierda, qué es (pulsarlo la abre en el visor o despliega las piezas); a la derecha, su acción o su fecha. Lo demás
// (título, supuestos, números, por qué no) al pasar el ratón o al abrirla. Nunca en verde ni contado como prueba (D-083).

import { useState, type ReactElement } from 'react'
import type { Simulaciones } from '../api/tipos.ts'
import { textoDeFase, TIPOS_EN_ORDEN, type Accion, type FilaDeTipo, type Linea } from '../dominio/filas-simulaciones.ts'
import { diaCorto, fechaCorta } from '../dominio/veredictos.ts'
import { queDira } from '../dominio/simulacion.ts'
import { Apagado, Luego } from './Apagado.tsx'
import { t, type ClaveSimple } from '../idioma/idioma.ts'
import { CajonSimulacion, type CargaSimulacion } from './Simulaciones.tsx'
import { Ficha, IconoAbajo, IconoCubo, IconoRotulo } from './iconos.tsx'

interface Comun {
  abierta: string | null
  carga: CargaSimulacion | null
  alAbrir: (id: string) => void
  alReintentar: () => void
  /** Con la fuerza de la abierta cambiada (F1): lo que se dice encima de sus números y supuestos. */
  reescalado: string | null
  /** Una o varias del mismo tipo, una detrás de otra. */
  alGenerar: (tipo: string, piezas: (string | null)[]) => void
  alParar: () => void
}

/** Lo que dice una hecha al pasar el ratón: su título, cuándo y si sigue siendo la de ahora. */
function detalle(l: Linea): string | undefined {
  const s = l.simulacion
  if (!s) return undefined
  const dia = s.al_dia === true ? t('sim.dia.igual') : s.al_dia === false ? t('sim.dia.cambio') : t('sim.dia.noSe')
  return t('sim.detalle', { titulo: s.titulo, fecha: fechaCorta(s.generado), dia })
}

function Boton({ texto, hace, espera, titulo, mirar = false, alPulsar }: { texto: string; hace: string; espera: string | null; titulo: string; mirar?: boolean; alPulsar: () => void }): ReactElement {
  return (
    // El porqué va en lo de fuera: un botón apagado no se entera del ratón.
    <span className="sim-linea__boton" title={espera ?? titulo}>
      <button
        type="button" className={`boton boton--secundario boton--peq${mirar ? ' boton--mirar' : ''}`} data-hace={hace} disabled={espera !== null}
        aria-label={espera ? `${titulo}. ${espera}` : titulo} onClick={alPulsar}
      >{texto}</button>
    </span>
  )
}

/** La acción de una línea, a la derecha y aparte de abrirla. La fecha no va aquí: no es un control. */
function Hacer({ tipo, nombre, l, conPieza = false, comun }: { tipo: string; nombre: string; l: Linea; /** Decir de qué pieza es la que está en marcha. */ conPieza?: boolean; comun: Comun }): ReactElement | null {
  const a: Accion = l.accion
  const que = l.pieza ? t('sim.que.pieza', { nombre, pieza: l.pieza }) : t('sim.que.conjunto', { nombre })
  const generar = () => comun.alGenerar(tipo, [l.pieza])
  if (a.que === 'generar') return <Boton texto={t('sim.generar')} hace="generar-simulacion" espera={a.espera} titulo={t('sim.generar.titulo', { que })} alPulsar={generar} />
  if (a.que === 'regenerar') return <Boton texto={t('sim.regenerar')} hace="regenerar-simulacion" espera={a.espera} titulo={t('sim.regenerar.titulo', { que })} mirar alPulsar={generar} />
  if (a.que === 'reintentar') return <Boton texto={t('sim.reintentar')} hace="reintentar-generar" espera={a.espera} titulo={t('sim.reintentar.titulo', { que })} alPulsar={generar} />
  if (a.que === 'marcha') {
    return (
      <>
        <span className="texto-mini texto-3 sim-linea__fase" role="status" data-fase>{conPieza && l.pieza && <><span className="sim-linea__de">{l.pieza}</span>{' · '}</>}<span>{textoDeFase(a.fase, a.hecho, a.total)}</span></span>
        <Boton texto={t('sim.parar')} hace="parar-simulacion" espera={null} titulo={a.esperan > 0 ? t('sim.parar.esperan', { que, n: a.esperan }) : t('sim.parar.titulo', { que })} alPulsar={comun.alParar} />
      </>
    )
  }
  return null
}

const DE_GRUPO: Record<'generar' | 'regenerar' | 'reintentar', { texto: ClaveSimple; hace: string; cuales: ClaveSimple }> = {
  generar: { texto: 'sim.generar', hace: 'generar-simulacion', cuales: 'sim.cuales.generar' },
  regenerar: { texto: 'sim.regenerar', hace: 'regenerar-simulacion', cuales: 'sim.cuales.regenerar' },
  reintentar: { texto: 'sim.reintentar', hace: 'reintentar-generar', cuales: 'sim.cuales.reintentar' },
}

/** Lo mismo con el tipo plegado: de una vez, lo que falta de ese tipo. */
function HacerGrupo({ f, comun }: { f: FilaDeTipo; comun: Comun }): ReactElement | null {
  const g = f.grupo
  if (g.que === 'nada') return null
  if (g.que === 'linea') {
    if (g.linea.accion.que === 'marcha') return <Hacer tipo={f.tipo} nombre={f.nombre} l={g.linea} conPieza comun={comun} />
    const dia = g.linea.simulacion?.generado ?? null
    return <span className="texto-mini texto-3 sim-linea__fecha" data-fecha-sim title={t('sim.laUltima', { fecha: fechaCorta(dia) })}>{diaCorto(dia) ?? t('fecha.sin')}</span>
  }
  const x = DE_GRUPO[g.que]
  return (
    <Boton
      texto={t(x.texto)} hace={x.hace} espera={g.espera} mirar={g.que === 'regenerar'} alPulsar={() => comun.alGenerar(f.tipo, g.piezas)}
      titulo={t('sim.grupo.titulo', { accion: t(x.texto), nombre: f.nombre, cuales: t(x.cuales), piezas: g.piezas.map((p) => p ?? t('sim.elConjunto')).join(', ') })}
    />
  )
}

function LineaSim({ tipo, nombre, l, conTipo, conPieza, conTitulo = false, comun }: {
  tipo: string; nombre: string; l: Linea; conTipo: boolean; conPieza: boolean
  /** Hay otra de la misma pieza: se dice su título para distinguirlas. */
  conTitulo?: boolean
  comun: Comun
}): ReactElement {
  const [motivo, setMotivo] = useState(false)
  const a = l.accion
  const s = l.simulacion
  const rotulo = (
    <>
      {conTipo && <span className="fila__guia texto-3"><IconoCubo /></span>}
      <span className="fila__texto">
        {conTipo ? nombre : (l.pieza ?? 'conjunto')}
        {conTipo && conPieza && l.pieza && <span className="fila__pieza"> · {l.pieza}</span>}
        {conTitulo && s && <span className="fila__pieza"> · {s.titulo}</span>}
      </span>
    </>
  )
  if (a.que === 'luego' || a.que === 'no_se_puede') {
    // El texto sale hacia dentro de la lista: si no, su borde lo recortaría.
    const sitio = { bloque: true, lado: (TIPOS_EN_ORDEN as readonly string[]).indexOf(tipo) < 2 ? 'abajo' as const : 'arriba' as const }
    const fila = (id: string) => <div className="fila es-apagada" aria-disabled="true" aria-describedby={id}>{rotulo}</div>
    return (
      <div className="sim-linea" data-linea={tipo} data-accion={a.que}>
        {a.que === 'luego' ? <Luego hara={queDira(tipo)} {...sitio}>{fila}</Luego>
          : <Apagado texto={t('sim.ahoraNo', { motivo: a.motivo })} etiqueta={<span className="texto-mini texto-4 todavia__no">{t('sim.noSePuede')}</span>} {...sitio}>{fila}</Apagado>}
      </div>
    )
  }
  const fin = a.que === 'fecha'
    ? <span className="fila__fin texto-mini texto-3" data-fecha-sim>{diaCorto(a.generado) ?? t('fecha.sin')}</span>
    : a.que === 'de_antes'
      ? <span className="fila__fin"><span className="insignia insignia--mirar" data-de-antes title={t('sim.deAntes.titulo', { motivo: a.motivo })}>{t('sim.deAntes')}</span></span>
      : a.que === 'cola' ? <span className="fila__fin texto-mini texto-3" data-en-cola title={t('sim.cola.titulo')}>{t('sim.enCola')}</span>
      : a.que === 'mirando' ? <span className="fila__fin texto-mini texto-3" title={t('sim.mirando')}>…</span> : null
  const abierta = s !== null && comun.abierta === s.id
  return (
    <>
      <div className="sim-linea" data-linea={tipo} data-pieza={l.pieza ?? ''} data-accion={a.que}>
        {s ? (
          <button
            type="button" className="fila" aria-expanded={abierta} aria-current={abierta} title={detalle(l)} data-simulacion={s.id}
            data-hace="abrir-simulacion" onClick={() => comun.alAbrir(s.id)}
          >{rotulo}{fin}</button>
        ) : a.que === 'reintentar' ? (
          <button
            type="button" className="fila" aria-expanded={motivo} title={a.motivo} data-hace="ver-motivo-simulacion" onClick={() => setMotivo(!motivo)}
          >{rotulo}</button>
        ) : <div className="fila">{rotulo}{fin}</div>}
        <Hacer tipo={tipo} nombre={nombre} l={l} comun={comun} />
      </div>
      {a.que === 'reintentar' && (motivo || abierta) && <p className="parrafo estado--mirar sim-motivo" role="alert" data-motivo-simulacion>{t('sim.noSeGenero', { motivo: a.motivo })}</p>}
      {abierta && <CajonSimulacion key={s.id} s={s} carga={comun.carga} alReintentar={comun.alReintentar} reescalado={comun.reescalado} />}
    </>
  )
}

/**
 * Un tipo con varias líneas. Plegado, junto al nombre cuántas hay hechas (y si alguna falló o es de antes) y a la derecha
 * lo que se hace con todas; desplegarlo es otro control y entonces cada pieza lleva lo suyo.
 */
function Grupo({ f, comun, pedido, alPedir }: { f: FilaDeTipo; comun: Comun; pedido: boolean | undefined; alPedir: (si: boolean) => void }): ReactElement {
  // La que está abierta en el visor no se queda escondida en su grupo, salvo que se pliegue a mano.
  const desplegado = pedido ?? f.lineas.some((l) => l.simulacion !== null && l.simulacion.id === comun.abierta)
  const cuantas = (que: Accion['que']) => f.lineas.filter((l) => l.accion.que === que).length
  // De cuántas (piezas, o el conjunto) hay alguna hecha.
  const todas = new Set(f.lineas.map((l) => l.pieza)).size
  const hechas = new Set(f.lineas.filter((l) => l.simulacion !== null).map((l) => l.pieza)).size
  const fallidas = f.grupo.que === 'reintentar' ? 0 : cuantas('reintentar')
  const deAntes = cuantas('de_antes')
  const enMarcha = cuantas('marcha') > 0
  return (
    <>
      <div className="sim-linea" data-linea={f.tipo} data-grupo={f.lineas.length} data-accion-grupo={desplegado ? undefined : f.grupo.que}>
        <button type="button" className="fila" aria-expanded={desplegado} data-hace="desplegar-tipo" data-tipo={f.tipo} onClick={() => alPedir(!desplegado)}>
          <span className="fila__guia texto-3"><IconoCubo /></span>
          <span className="fila__texto">
            {`${f.nombre} `}
            {/* En marcha no cabe todo: manda la fase. */}
            {!(enMarcha && !desplegado) && <span className="texto-mini texto-3 sim-linea__cuenta" title={t('sim.hechas.titulo', { hechas, todas })} data-hechas>{t('sim.hechas', { hechas, todas })}</span>}
            {!desplegado && !enMarcha && fallidas > 0 && <span className="texto-mini estado--mirar sim-linea__cuenta" data-fallidas>{t('sim.fallaron', { n: fallidas })}</span>}
            {!desplegado && !enMarcha && deAntes > 0 && <span className="texto-mini estado--mirar sim-linea__cuenta" title={t('sim.deAntesCuenta.titulo')}>{t('sim.deAntesCuenta', { n: deAntes })}</span>}
            <IconoAbajo className="icono--peq sim-linea__flecha" />
          </span>
        </button>
        {!desplegado && <HacerGrupo f={f} comun={comun} />}
      </div>
      {desplegado && (
        <div className="lista lista--anidada">
          {f.lineas.map((l) => <LineaSim key={`${l.pieza}:${l.simulacion?.id ?? ''}`} tipo={f.tipo} nombre={f.nombre} l={l} conTipo={false} conPieza conTitulo={f.lineas.filter((o) => o.simulacion !== null && o.pieza === l.pieza).length > 1} comun={comun} />)}
        </div>
      )}
    </>
  )
}

/** Lo que no se pudo leer o no se entiende: una línea corta que se abre; nada se pierde. */
function NoLeidas({ simulaciones, error }: { simulaciones: Simulaciones | null; error: string | null }): ReactElement | null {
  const [ver, setVer] = useState(false)
  const raras = simulaciones?.raras ?? []
  const avisos = simulaciones?.avisos ?? []
  const n = raras.length + avisos.length
  if (n === 0 && !error) return null
  return (
    <>
      <button type="button" className="fila estado--mirar texto-mini" aria-expanded={ver} data-hace="ver-no-leidas" onClick={() => setVer(!ver)}>
        <span className="fila__guia" />
        <span className="fila__texto">{error ? t('sim.lista.error') : t('sim.lista.noLeidas', { n })}</span>
      </button>
      {ver && (
        <div className="cajon-sim texto-mini">
          {error && <p className="cajon__texto estado--mirar" data-error-simulaciones>{error}</p>}
          {raras.map((x) => (
            <p key={x.indice} className="cajon__texto" data-simulacion-rara={x.campo}>{x.id ? t('sim.raraDe', { id: x.id }) : ''}{t('sim.rara', { campo: x.campo })}</p>
          ))}
          {avisos.map((a, i) => (
            <p key={i} className="cajon__texto" data-simulacion-ilegible={a.codigo}>{a.texto}{a.ruta && <> <span className="ruta">{a.ruta}</span></>}</p>
          ))}
        </div>
      )}
    </>
  )
}

export function ApartadoSimulaciones({ filas, conPieza, simulaciones, error, ...comun }: Comun & {
  filas: FilaDeTipo[]
  /** Con el conjunto elegido, cada línea dice de qué pieza es. */
  conPieza: boolean
  simulaciones: Simulaciones | null
  error: string | null
}): ReactElement {
  // Lo que se ha plegado o desplegado a mano, por tipo. Aquí y no en el grupo: si una lectura falla, el grupo se va un momento.
  const [pedidos, setPedidos] = useState<Record<string, boolean>>({})
  return (
    // Con marco, su ficha de color: la de las secciones de piezas (cada simulación es de una pieza; su fila lleva el cubo).
    <section className="apartado-fijo" data-apartado="simulaciones" data-sec="piezas" aria-label={t('sim.titulo')}>
      <div className="seccion__cabecera">
        <span className="rotulo"><IconoRotulo /><Ficha Icono={IconoCubo} />{t('sim.titulo')}{simulaciones && <span className="rotulo__cuenta">{simulaciones.simulaciones.length}</span>}</span>
      </div>
      <div className="apartado-fijo__lista">
        <div className="lista">
          {filas.map((f) => (f.lineas.length === 1
            ? <LineaSim key={f.tipo} tipo={f.tipo} nombre={f.nombre} l={f.lineas[0]!} conTipo conPieza={conPieza} comun={comun} />
            : <Grupo key={f.tipo} f={f} comun={comun} pedido={pedidos[f.tipo]} alPedir={(si) => setPedidos((x) => ({ ...x, [f.tipo]: si }))} />))}
        </div>
        <NoLeidas simulaciones={simulaciones} error={error} />
      </div>
    </section>
  )
}
