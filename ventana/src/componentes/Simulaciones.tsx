// Simulaciones ya hechas (contrato §9): lo que se ve de una abierta (su cajón, la escala de colores encima del visor y la
// imagen de las que solo traen imagen). Su apartado en la columna derecha, en ApartadoSimulaciones.tsx. Una simulación es
// una demostración: nunca va en verde ni cuenta como prueba.

import { useEffect, useLayoutEffect, useRef, useState, type ReactElement } from 'react'
import type { CampoSimulacion, Simulacion } from '../api/tipos.ts'
import { avisoDeNumero, nombreQueAvisa } from '../dominio/avisos-numero.ts'
import { escalaReescalada } from '../dominio/reescalado.ts'
import { cifras, colorDeEscala, marcasDeEscala, nombreDeTipo, textoDeEscala, type CampoArmado, type EscalaCotejada, type SimulacionArmada } from '../dominio/simulacion.ts'
import { fechaCorta } from '../dominio/veredictos.ts'
import { hora, idioma, t } from '../idioma/idioma.ts'
import { IconoVolver } from './iconos.tsx'
import { LineasPlegables, useRecortadas, type LineaPlegable } from './LineasPlegables.tsx'

/**
 * Cómo va la bajada de los datos de la simulación abierta. Un fallo pasajero (5xx, respuesta cortada) se vuelve a pedir
 * solo: `reintentoEn` es la hora (Date.now) del siguiente intento y `intento` su número; null si no se reintenta.
 */
export type CargaSimulacion =
  | { estado: 'bajando' }
  | { estado: 'error'; motivo: string; reintentoEn?: number | null; intento?: number }
  | { estado: 'lista'; armada: SimulacionArmada | null; imagenes: ImageBitmap[] }

export const textoDemostracion = (): string => t('sim.demostracion')
export const textoPiezaCambiada = (): string => t('sim.piezaCambiada')

/**
 * La marca de una simulación abierta, la misma en la cabecera del visor y en la de su imagen: «la pieza ha
 * cambiado» (ámbar) si quien la sirve dice que su pieza cambió; si no, «demostración» (nunca en verde, D-083).
 */
export function MarcaSimulacion({ s }: { s: Simulacion }): ReactElement {
  const cambiada = s.al_dia === false
  return (
    <span className={`insignia ${cambiada ? 'insignia--mirar' : 'insignia--contorno'}`} data-marca-simulacion>
      {cambiada ? textoPiezaCambiada() : textoDemostracion()}
    </span>
  )
}

/** Qué es cada dibujo de §9.8 en el visor (como el pie de las imágenes de quien simuló: «negro: zona empotrada; flecha: fuerza»). */
function leyendaDeDibujos(s: Simulacion, contorno: boolean): string[] {
  return [
    ...s.apoyos.map((a) => t('sim.leyenda.negro', { que: a.tipo === 'empotrado' ? t('sim.leyenda.empotrada') : t('sim.leyenda.apoyo', { tipo: a.tipo }), texto: a.texto })),
    ...s.cargas.map((c) => t('sim.leyenda.flecha', { tipo: c.tipo, texto: c.texto })),
    ...(contorno ? [t('sim.leyenda.gris')] : []),
  ]
}

/**
 * Lo que una simulación supone y lo que no cubre (en el visor o con su imagen); en el visor (`leyenda`), también qué es
 * cada dibujo. Con su imagen, siempre a la vista; en el visor, solo `abierta` (la abre su botón de la barra, que la
 * nombra con `id`). `original`: con la fuerza cambiada (F1), la línea que dice que lo de debajo es del cálculo original.
 */
export function BandaSimulacion({ s, leyenda, id, abierta = true, original = null }: {
  s: Simulacion; leyenda?: { contorno: boolean }; id?: string; abierta?: boolean; original?: string | null
}): ReactElement {
  const dibujos = leyenda ? leyendaDeDibujos(s, leyenda.contorno) : []
  return (
    <div id={id} hidden={!abierta} className="banda-sim" role="note" aria-label={t('sim.banda')}>
      {original && <p className="banda-sim__linea estado--mirar" data-del-calculo-original>{original}</p>}
      {/* Primero qué es cada dibujo (una línea): con supuestos largos, la banda se desplaza y esto quedaría oculto. */}
      {dibujos.length > 0 && (
        <p className="banda-sim__linea" data-leyenda-sim>
          <span className="banda-sim__rotulo">{t('sim.enElDibujo')}</span> {dibujos.join(' · ')}
        </p>
      )}
      <p className="banda-sim__linea" data-supuestos-en-visor>
        <span className="banda-sim__rotulo">{t('sim.supuestos.rotulo')}</span> {s.supuestos.length === 0 ? t('sim.supuestos.ninguno') : s.supuestos.join(' · ')}
      </p>
      <p className="banda-sim__linea" data-no-cubre-en-visor>
        <span className="banda-sim__rotulo">{t('sim.noCubre.rotulo')}</span> {s.no_cubre.join(' · ')}
      </p>
    </div>
  )
}

/** Lo que dice el botón de los supuestos sin abrirlos: «Supuestos 4 · No cubre 7» (o «sin supuestos declarados · …»). */
export function cuentaDeSupuestos(s: Simulacion): string {
  return t('sim.cuenta.noCubre', { supuestos: s.supuestos.length === 0 ? t('sim.cuenta.sinSupuestos') : t('sim.cuenta.supuestos', { n: s.supuestos.length }), n: s.no_cubre.length })
}

/**
 * Arriba a la izquierda del visor, con la pieza sola (§9.8), como el título de las imágenes de quien simuló: la
 * simulación, el campo y, con la deformada, cuántas veces se exagera y el desplazamiento real máximo.
 */
export function TituloEnVisor({ s, campo, exageracion, real, contorno }: {
  s: Simulacion; campo: CampoSimulacion; exageracion: number | null; real: string | null; contorno: boolean
}): ReactElement {
  return (
    <div className="titulo-en-visor" data-titulo-en-visor>
      <div className="titulo-en-visor__linea">{s.titulo}</div>
      <div className="titulo-en-visor__linea texto-2">
        {campo.nombre}{campo.unidad ? ` [${campo.unidad}]` : ''}
        {exageracion !== null && `${t('sim.deformada', { x: cifras(exageracion, 2) })}${real ? t('sim.deformada.real', { real }) : ''}`}
        {contorno && ` · ${t('sim.leyenda.gris')}`}
      </div>
    </div>
  )
}

/** «Se vuelve a pedir sola a las 10:31:05 (intento 3).» */
function textoReintentoSim(en: number, intento: number): string {
  return t('sim.reintento', { hora: hora(en), intento })
}

/** Un número de quien simuló, tal cual (con la coma decimal del idioma), con su unidad. */
function numeroTalCual(v: unknown, unidad: string | null): string {
  const x = typeof v === 'number' ? (idioma() === 'es' ? String(v).replace('.', ',') : String(v)) : typeof v === 'string' ? v : v === null || v === undefined ? t('comun.desconocido') : JSON.stringify(v)
  return unidad ? `${x} ${unidad}` : x
}

/** Las líneas de una simulación, con las palabras de quien la hizo. */
function lineasDe(s: Simulacion): { numeros: LineaPlegable[]; supuestos: LineaPlegable[]; noCubre: LineaPlegable[] } {
  return {
    numeros: (s.numeros ?? []).map((n, i) => ({ clave: `numero-${i}`, texto: n.nombre ?? t('comun.desconocido'), valor: numeroTalCual(n.valor, n.unidad), detalle: n.nota, aviso: avisoDeNumero(n.nota), entera: nombreQueAvisa(n.nombre ?? '') })),
    supuestos: s.supuestos.map((texto, i) => ({ clave: `supuesto-${i}`, texto })),
    noCubre: s.no_cubre.map((texto, i) => ({ clave: `no-cubre-${i}`, texto })),
  }
}

/**
 * Lo que hay debajo de una simulación abierta: por qué no se ve, números, supuestos, lo que no cubre y cómo se hizo. Cada
 * cosa en una línea y entera al pulsarla (F1b). Siempre a la vista, también al desplazarlo: que es una demostración, que
 * está reescalada y cuántos supuestos y límites hay.
 */
export function CajonSimulacion({ s, carga, alReintentar, reescalado = null }: {
  s: Simulacion; carga: CargaSimulacion | null; alReintentar: () => void
  /** Con la fuerza cambiada en el visor (F1): lo que se dice encima de los números, que siguen siendo los de quien simuló. */
  reescalado?: string | null
}): ReactElement {
  const raiz = useRef<HTMLDivElement>(null)
  const [abiertas, setAbiertas] = useState<ReadonlySet<string>>(new Set())
  const recortadas = useRecortadas(raiz)
  const { numeros, supuestos, noCubre } = lineasDe(s)
  const sePuedeAbrir = (l: LineaPlegable) => !!l.detalle || recortadas.has(l.clave)
  const queSeAbren = [...numeros, ...supuestos, ...noCubre].filter(sePuedeAbrir)
  const todas = queSeAbren.every((l) => abiertas.has(l.clave))
  const pulsar = (clave: string) => setAbiertas((antes) => {
    const a = new Set(antes)
    if (!a.delete(clave)) a.add(clave)
    return a
  })
  const comun = { sePuedeAbrir, abiertas, alPulsar: pulsar }
  // Al abrirla, si no cabe en el apartado, su fila sube: si no, lo que tiene que verse sin pulsar quedaría debajo.
  useLayoutEffect(() => {
    const lista = raiz.current?.closest('.apartado-fijo__lista')
    if (!raiz.current || !lista) return
    let fila: Element = raiz.current
    while (fila.previousElementSibling && !fila.classList.contains('sim-linea')) fila = fila.previousElementSibling
    const arriba = lista.getBoundingClientRect().top
    const falta = raiz.current.getBoundingClientRect().bottom - lista.getBoundingClientRect().bottom
    if (falta > 0) lista.scrollTop += Math.max(0, Math.min(falta, fila.getBoundingClientRect().top - arriba))
  }, [])
  return (
    <div ref={raiz} className="cajon-sim" data-cajon-simulacion={s.id}>
      {carga?.estado === 'bajando' && <p className="cajon__texto texto-3" data-simulacion-bajando>{t('sim.bajando')}</p>}
      {carga?.estado === 'error' && (
        <div className="cajon__texto estado--mirar" role="alert" data-simulacion-error data-reintento-en={carga.reintentoEn ?? undefined}>
          {t('sim.noSePuedeEnsenar', { motivo: carga.motivo })}
          {carga.reintentoEn != null && (
            <>
              {' '}{textoReintentoSim(carga.reintentoEn, carga.intento ?? 2)}{' '}
              <button type="button" className="boton boton--texto texto-mini" data-hace="reintentar-simulacion" onClick={alReintentar}>{t('sim.reintentarAhora')}</button>
            </>
          )}
        </div>
      )}
      <div className="cajon-sim__siempre" data-siempre-a-la-vista>
        <p className="cajon__texto texto-3">{t('sim.noEsPrueba')}</p>
        {reescalado && <p className="cajon__texto estado--mirar" data-del-calculo-original>{reescalado}</p>}
        <div className="cajon-sim__cuentas">
          <span className="texto-mini" data-cuentas-simulacion>{cuentaDeSupuestos(s)}</span>
          {queSeAbren.length > 0 && (
            <button type="button" className="boton boton--fantasma boton--peq" data-hace="ver-todo-simulacion" onClick={() => setAbiertas(new Set(todas ? [] : queSeAbren.map((l) => l.clave)))}>
              {todas ? t('sim.plegarTodo') : t('sim.verTodo')}
            </button>
          )}
        </div>
      </div>
      {numeros.length > 0 && (
        <>
          <div className="rotulo-gris">{t('sim.numeros')} <span className="rotulo-gris__cuenta">{numeros.length}</span></div>
          <LineasPlegables lineas={numeros} {...comun} datoLinea={{ 'data-numero': '' }} />
        </>
      )}
      <div className="rotulo-gris">{t('sim.supuestos')} <span className="rotulo-gris__cuenta">{supuestos.length}</span></div>
      {supuestos.length === 0
        ? <p className="cajon__texto">{t('sim.noDeclara')}</p>
        : <LineasPlegables lineas={supuestos} {...comun} datoLista={{ 'data-supuestos': '' }} />}
      <div className="rotulo-gris">{t('sim.noCubre')} <span className="rotulo-gris__cuenta">{noCubre.length}</span></div>
      <LineasPlegables lineas={noCubre} {...comun} datoLista={{ 'data-no-cubre-simulacion': '' }} />
      {/* Entera: aquí dice quien simuló si sus números no son de fiar. */}
      <div className="rotulo-gris">{t('sim.comprobacion')}</div>
      <p className="cajon__texto" data-comprobacion>
        {s.comprobacion?.texto ?? t('sim.comprobacion.no')}
        {s.comprobacion?.error_pct != null && t('sim.comprobacion.error', { pct: cifras(s.comprobacion.error_pct, 2) })}
      </p>
      <div className="rotulo-gris">{t('sim.programas')}</div>
      {s.programas && s.programas.length > 0 ? (
        <div className="cajon-sim__programas">
          {s.programas.map((p, i) => (
            <span key={i} className="insignia insignia--contorno" data-programa>{p.nombre ?? t('comun.desconocido')} {p.version ?? t('comun.desconocido')} · {p.licencia ?? t('sim.licenciaSinDecir')}</span>
          ))}
        </div>
      ) : <p className="cajon__texto">{t('sim.programas.no')}</p>}
      <p className="cajon__texto texto-mini texto-3">{t('sim.hecha', { fecha: fechaCorta(s.generado) })}</p>
    </div>
  )
}

/** La barra de la escala con 64 tramos de la tabla, de abajo (mínimo) arriba (tope o máximo). */
function degradado(min: number, alto: number): string {
  const n = 64
  const tramos: string[] = []
  for (let k = 0; k < n; k++) {
    const v = min + ((alto - min) * (k + 0.5)) / n
    const [r, g, b] = colorDeEscala(v, min, alto).map((c) => Math.round(c * 255))
    tramos.push(`rgb(${r}, ${g}, ${b}) ${((k / n) * 100).toFixed(2)}% ${(((k + 1) / n) * 100).toFixed(2)}%`)
  }
  return `linear-gradient(to top, ${tramos.join(', ')})`
}

/**
 * La escala de colores del campo que se ve, con su tope y el valor bajo el ratón. `e` es la escala cotejada con los
 * datos (lo que se pinta); lo declarado que no cuadra se dice debajo. Con la fuerza × `k` (F1), los colores no se
 * mueven; el mínimo y el máximo reales que se dicen, × k, y `reescalado` lo dice en ámbar.
 */
export function EscalaSimulacion({ c, e, valor, k = 1, reescalado = null }: {
  c: CampoArmado; e: EscalaCotejada; valor: number | null; k?: number; reescalado?: string | null
}): ReactElement {
  const marcas = marcasDeEscala(e.min, e.alto, 6).reverse()
  const u = c.campo.unidad
  const real = escalaReescalada(e, k)
  return (
    <div className="flotante escala-sim" data-escala aria-label={t('sim.escala.aria', { nombre: c.campo.nombre })}>
      <div className="escala-sim__nombre">{c.campo.nombre}</div>
      <div className="escala-sim__unidad">{u || t('sim.sinUnidad')}</div>
      <div className="escala-sim__cuerpo">
        <span className="escala-sim__barra" style={{ backgroundImage: degradado(e.min, e.alto) }} />
        <span className="escala-sim__marcas">
          {marcas.map((m, i) => (
            <span key={i}>{cifras(m)}{i === 0 && e.tope !== null ? t('sim.marca.tope') : i === marcas.length - 1 ? t('sim.marca.min') : ''}</span>
          ))}
        </span>
      </div>
      <div className="escala-sim__texto" data-escala-texto>{textoDeEscala(real, u)}</div>
      {reescalado && <div className="escala-sim__nota estado--mirar" data-escala-reescalada>{reescalado}</div>}
      {e.tope !== null && real.max > e.tope && <div className="escala-sim__nota">{t('sim.encimaTope')}</div>}
      {e.tope === null && real.max > e.alto && <div className="escala-sim__nota" data-por-encima>{t('sim.encimaDe', { valor: `${cifras(e.alto)}${u ? ` ${u}` : ''}` })}</div>}
      {e.avisos.length > 0 && (
        <div className="escala-sim__nota estado--mirar" data-escala-aviso>
          {t('sim.noCuadra', { avisos: e.avisos.join(' · ') })}
        </div>
      )}
      <div className="escala-sim__valor" data-valor-aqui>
        {valor === null ? t('sim.valorRaton') : t('sim.aqui', { valor: `${cifras(valor)}${u ? ` ${u}` : ''}` })}
      </div>
    </div>
  )
}

function Lienzo2d({ imagen }: { imagen: ImageBitmap }): ReactElement {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current
    if (!c) return
    c.width = imagen.width
    c.height = imagen.height
    c.getContext('2d')?.drawImage(imagen, 0, 0)
  }, [imagen])
  return <canvas ref={ref} className="imagen-sim__lienzo" data-hace="imagen-de-simulacion" aria-label={t('sim.imagen')} />
}

/** Una simulación que solo trae imágenes: se enseñan en lugar del visor, con su título, lo que no cubre y «volver». */
export function ImagenSimulacion({ s, imagenes, alVolver }: { s: Simulacion; imagenes: ImageBitmap[]; alVolver: () => void }): ReactElement {
  return (
    <div className="imagen-sim" data-imagen-simulacion={s.id} role="region" aria-label={t('sim.region', { titulo: s.titulo })}>
      <div className="imagen-sim__cabecera">
        <span className="imagen-sim__titulo">{nombreDeTipo(s.tipo)} · {s.titulo}</span>
        <MarcaSimulacion s={s} />
        <button type="button" className="boton boton--fantasma boton--peq" data-hace="cerrar-simulacion" onClick={alVolver}>
          <IconoVolver className="icono--peq" />{t('sim.volver')}
        </button>
      </div>
      {s.imagenes.map((im, i) => imagenes[i] && (
        <figure key={i} className="imagen-sim__figura">
          <Lienzo2d imagen={imagenes[i]} />
          <figcaption>{im.titulo}</figcaption>
        </figure>
      ))}
      <BandaSimulacion s={s} />
    </div>
  )
}
