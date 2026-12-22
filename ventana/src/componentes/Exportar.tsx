import { useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactElement, type ReactNode, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import type { CargaDelConjunto } from '../api/tipos.ts'
import { nombreDePrueba } from '../dominio/veredictos.ts'
import type { EstadoExportar, Exportador, Formato, Pedido } from '../exportador.ts'
import { lista, numero, t, type ClaveSimple } from '../idioma/idioma.ts'
import { Apagado } from './Apagado.tsx'
import { IconoDerecha, IconoExportar } from './iconos.tsx'
import { LineasPlegables, useRecortadas } from './LineasPlegables.tsx'

const SIN_PUENTE: EstadoExportar = { formatos: null, motivo: null, enMarcha: null, fallo: null, hecho: null, noEnsenada: null }
const nada = () => () => undefined

const FASES = new Map<string, ClaveSimple>([
  ['', 'exportar.fase.empezando'], ['leyendo', 'exportar.fase.leyendo'], ['mallando', 'exportar.fase.mallando'], ['escribiendo', 'exportar.fase.escribiendo'],
  ['comprobando', 'exportar.fase.comprobando'], ['guardando', 'exportar.fase.guardando'],
])
const fase = (f: string): string => (FASES.has(f) ? t(FASES.get(f)!) : f)
const ahoraNo = (motivo: string): string => {
  const m = /^\p{Lu}\p{Ll}/u.test(motivo) ? motivo[0]!.toLowerCase() + motivo.slice(1) : motivo
  return t('sim.ahoraNo', { motivo: /[.!?…]$/.test(m) ? m : `${m}.` })
}

/** Los pesos que se nombran; los demás se cuentan. */
const PESOS_NOMBRADOS = 3
/** «pie (100 g), mano (50 g) y 2 más». */
function losPesos(cargas: readonly CargaDelConjunto[]): string {
  const dichos = cargas.slice(0, PESOS_NOMBRADOS).map((c) => {
    const id = c.id ?? t('comun.desconocido')
    return c.masa_g === null ? id : t('exportar.peso', { id, masa: numero(c.masa_g) })
  })
  return lista(cargas.length > PESOS_NOMBRADOS ? [...dichos, t('exportar.masPesos', { n: cargas.length - PESOS_NOMBRADOS })] : dichos)
}

/** Lo que se arregla pidiéndole una prueba al agente se dice así, en el idioma de la ventana; lo demás, con las palabras del programa. */
function porQue(f: NonNullable<EstadoExportar['fallo']>): string {
  const prueba = nombreDePrueba('simula')
  if (f.codigo === 'faltan_cargas') return t('exportar.fallo.faltanCargas', { prueba })
  if (f.codigo === 'cargas_viejas') return t('exportar.fallo.cargasViejas', { prueba })
  return f.texto
}

/**
 * «Exportar» en la barra de título: abre un panel pequeño. Es una demostración, no una prueba (D-083, D-309): nada de aquí
 * va en verde ni entre las pruebas. Lo que está en marcha es de la aplicación: sigue con el panel cerrado, y el punto del
 * botón lo dice.
 */
export function BotonExportar({ exportador, conjunto, nombreDe, cargas, impide, encima }: {
  exportador: Exportador | null
  conjunto: string | null
  nombreDe: (conjunto: string) => string
  /** Los pesos que lleva ese conjunto; null si aún no se han leído. */
  cargas: readonly CargaDelConjunto[] | null
  /** Por qué ahora no se puede exportar nada, o null. */
  impide: string | null
  /** Hay algo encima de la ventana (los ajustes): el panel se cierra. */
  encima: boolean
}): ReactElement {
  const e = useSyncExternalStore(exportador?.suscribir ?? nada, () => exportador?.estado ?? SIN_PUENTE)
  const [abierto, setAbierto] = useState(false)
  const [formato, setFormato] = useState<Formato>('mjcf')
  const [conCargas, setConCargas] = useState(true)
  const [conFoco, setConFoco] = useState(false)
  const boton = useRef<HTMLButtonElement>(null)
  const id = useId()
  useEffect(() => { if (encima) setAbierto(false) }, [encima])
  const cerrar = (devolver: boolean) => {
    setAbierto(false)
    if (devolver) boton.current?.focus()
  }
  // Apagado y encendido no son el mismo botón: si cambia de uno a otro con el foco puesto, el foco sigue en él.
  useLayoutEffect(() => { if (conFoco && document.activeElement === document.body) boton.current?.focus() })
  const foco = { onFocus: () => setConFoco(true), onBlur: () => setConFoco(false) }
  if (!exportador || (impide !== null && !e.enMarcha && !abierto)) {
    return (
      <Apagado texto={ahoraNo(impide ?? t('exportar.sinAplicacion'))} lado="izquierda">
        {(descrito) => <button ref={boton} type="button" className="boton-icono" disabled={!conFoco} aria-disabled="true" aria-describedby={descrito} aria-label={t('exportar.titulo')} {...foco}><IconoExportar /></button>}
      </Apagado>
    )
  }
  const nombre = e.enMarcha ? t('exportar.boton.enMarcha') : e.fallo ? t('exportar.boton.fallo') : t('exportar.titulo')
  const no = conjunto === null ? (impide ?? t('app.sinLista.sinConjunto')) : (impide ?? (e.formatos?.length === 0 ? e.motivo : null))
  const elegido = no === null ? (e.formatos?.find((f) => f.formato === formato && f.sePuede) ?? e.formatos?.find((f) => f.sePuede))?.formato ?? null : null
  return (
    <>
      <button
        ref={boton} type="button" className={`boton-icono exportar-boton${abierto ? ' es-activa' : ''}`} aria-label={nombre} title={nombre}
        aria-haspopup="dialog" aria-expanded={abierto} aria-controls={abierto ? id : undefined} onClick={() => setAbierto(!abierto)} {...foco} data-hace="abrir-exportar"
      >
        <IconoExportar />
        {e.enMarcha ? <span className="punto punto--trabajando" data-exportar-punto="en_marcha" /> : e.fallo && <span className="punto punto--mirar" data-exportar-punto="fallo" />}
      </button>
      {abierto && (
        <Panel ancla={boton} id={id} alCerrar={cerrar} exportador={exportador} titulo={conjunto === null ? null : nombreDe(conjunto)}>
          {no !== null ? <p className="exportar__texto" data-exportar="no_se_puede">{ahoraNo(no)}</p>
            : e.formatos === null ? <p className="exportar__texto texto-3" role="status" data-exportar="mirando">{t('exportar.mirando')}</p>
              : <Opciones formatos={e.formatos} elegido={elegido} alElegir={setFormato} cargas={cargas} conCargas={conCargas} alPonerCargas={setConCargas} />}
          {/* El mismo botón en el mismo sitio, y todo lo que cambia debajo: el segundo clic de un doble clic no cae en otra cosa. */}
          {(e.enMarcha || elegido) && (
            <div className="exportar__pie">
              <button
                type="button" className={`boton${e.enMarcha ? ' boton--contorno' : ''}`} data-hace={e.enMarcha ? 'parar-exportar' : 'exportar'}
                onClick={() => { if (e.enMarcha) void exportador.parar(); else if (conjunto !== null && elegido) void exportador.hacer({ conjunto, formato: elegido, cargas: conCargas || cargas?.length === 0 }) }}
              >
                {t(e.enMarcha ? 'exportar.parar' : 'exportar.titulo')}
              </button>
            </div>
          )}
          {e.enMarcha ? <EnMarcha e={e.enMarcha} nombreDe={nombreDe} />
            : e.fallo ? <Fallo f={e.fallo} nombreDe={nombreDe} alReintentar={(p) => void exportador.hacer(p)} />
              : e.hecho && <Hecho h={e.hecho} noEnsenada={e.noEnsenada} nombreDe={nombreDe} alEnsenar={() => void exportador.ensenar()} />}
        </Panel>
      )}
    </>
  )
}

/** De qué es: el conjunto con el que se pidió (se puede haber cambiado mientras), el formato y si va sin los pesos que lleva. */
function Que({ titulo, p, nombreDe }: { titulo?: ReactNode; p: Pedido; nombreDe: (c: string) => string }): ReactElement {
  return (
    <p className="exportar__que">
      {titulo && <strong>{titulo}</strong>}
      <span className="texto-3" data-exportar-que>{t(p.cargas ? 'exportar.que' : 'exportar.queSinCargas', { conjunto: nombreDe(p.conjunto), formato: p.formato.toUpperCase() })}</span>
    </p>
  )
}

/** El panel, colgado del botón y fuera de la barra: con marco, la barra tiene sus propias tintas. */
function Panel({ ancla, id, alCerrar, exportador, titulo, children }: {
  ancla: RefObject<HTMLButtonElement | null>; id: string; alCerrar: (devolver: boolean) => void; exportador: Exportador; titulo: string | null; children: ReactNode
}): ReactElement {
  const caja = useRef<HTMLDivElement>(null)
  const [sitio, setSitio] = useState({ top: 0, right: 0 })
  const cerrar = useRef(alCerrar)
  cerrar.current = alCerrar

  useLayoutEffect(() => {
    const medir = () => {
      const r = ancla.current?.getBoundingClientRect()
      if (r) setSitio({ top: r.bottom, right: document.documentElement.clientWidth - r.right })
    }
    medir()
    window.addEventListener('resize', medir)
    return () => window.removeEventListener('resize', medir)
  }, [ancla])

  useEffect(() => { void exportador.preguntar() }, [exportador])

  // De los que se quitan en el acto al cerrarse: uno rezagado se quedaría con el siguiente Esc, que ya es de otro.
  useLayoutEffect(() => {
    const enfocables = () => [...caja.current!.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)')].filter((x) => !(x instanceof HTMLInputElement && x.type === 'radio' && !x.checked))
    ;(enfocables()[0] ?? caja.current)?.focus()
    // En `window` y en captura: el Esc es del panel aunque el foco no esté en él, y no llega al de la ventana.
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault()
        ev.stopImmediatePropagation()
        cerrar.current(true)
      } else if (ev.key === 'Enter' && ev.repeat) {
        // Mantenido, pulsaría el botón una y otra vez: la pediría y la pararía en bucle.
        ev.preventDefault()
      } else if (ev.key === 'Tab') {
        // Está al final de la página: al salir de él con el tabulador se vuelve al botón, no a lo que haya al principio.
        const f = enfocables()
        const i = f.indexOf(document.activeElement as HTMLElement)
        if (ev.shiftKey ? i > 0 : i < f.length - 1) return
        ev.preventDefault()
        cerrar.current(true)
      }
    }
    const fuera = (ev: Event) => {
      const x = ev.target as Node
      if (!caja.current?.contains(x) && !ancla.current?.contains(x)) cerrar.current(false)
    }
    window.addEventListener('keydown', tecla, true)
    document.addEventListener('pointerdown', fuera, true)
    document.addEventListener('focusin', fuera)
    return () => {
      window.removeEventListener('keydown', tecla, true)
      document.removeEventListener('pointerdown', fuera, true)
      document.removeEventListener('focusin', fuera)
    }
  }, [ancla])

  // Si se va el control que se había pulsado («Reintentar»), el foco sigue en el panel.
  useEffect(() => {
    if (document.activeElement === document.body) (caja.current?.querySelector<HTMLElement>('.exportar__pie button') ?? caja.current)?.focus()
  })

  return createPortal(
    <div ref={caja} id={id} className="flotante exportar" role="dialog" aria-label={t('exportar.titulo')} tabIndex={-1} style={sitio} data-panel-exportar>
      <div className="flotante__cabecera">
        <span className="flotante__titulo">{t('exportar.titulo')}</span>
        {titulo !== null && <span className="texto-peq texto-3 recortar" title={titulo}>{titulo}</span>}
      </div>
      {children}
    </div>,
    document.body,
  )
}

function Opciones({ formatos, elegido, alElegir, cargas, conCargas, alPonerCargas }: {
  formatos: NonNullable<EstadoExportar['formatos']>; elegido: Formato | null; alElegir: (f: Formato) => void
  cargas: readonly CargaDelConjunto[] | null; conCargas: boolean; alPonerCargas: (x: boolean) => void
}): ReactElement {
  const grupo = useId()
  const opcion = (f: Formato, apagada: string | null) => (
    <label className={`opcion${apagada === null ? '' : ' es-apagada'}`} aria-disabled={apagada === null ? undefined : true} data-formato={f}>
      <input
        type="radio" name={grupo} value={f} checked={elegido === f} disabled={apagada !== null} aria-describedby={apagada ?? undefined}
        onChange={() => alElegir(f)} data-hace={apagada === null ? 'formato-exportar' : undefined}
      />
      <span className="opcion__texto"><span className="opcion__nombre">{t(`exportar.formato.${f}`)}</span><span className="opcion__ayuda">{f.toUpperCase()}</span></span>
    </label>
  )
  return (
    <>
      <fieldset className="exportar__formatos">
        <legend className="texto-peq texto-3">{t('exportar.para')}</legend>
        {formatos.map((f) => (f.sePuede
          ? <div key={f.formato}>{opcion(f.formato, null)}</div>
          : <Apagado key={f.formato} bloque texto={ahoraNo(f.motivo ?? t('exportar.sinMotivo'))}>{(descrito) => opcion(f.formato, descrito)}</Apagado>))}
      </fieldset>
      {elegido && cargas?.length !== 0 && (
        <label className="exportar__cargas">
          <input type="checkbox" checked={conCargas} onChange={(ev) => alPonerCargas(ev.target.checked)} data-hace="cargas-exportar" />
          <span>{cargas ? t('exportar.cargasCuales', { pesos: losPesos(cargas) }) : t('exportar.cargas')}</span>
        </label>
      )}
    </>
  )
}

function EnMarcha({ e, nombreDe }: { e: NonNullable<EstadoExportar['enMarcha']>; nombreDe: (c: string) => string }): ReactElement {
  return (
    <div className="exportar__final" data-exportar="en_marcha">
      <Que p={e} nombreDe={nombreDe} />
      <p className="exportar__texto" role="status" data-exportar-fase>{fase(e.fase)}</p>
      <div className="avance" aria-hidden="true"><span className="avance__lleno" style={{ width: `${e.total ? Math.min(100, ((e.hecho ?? 0) / e.total) * 100) : 0}%` }} /></div>
    </div>
  )
}

function Fallo({ f, nombreDe, alReintentar }: { f: NonNullable<EstadoExportar['fallo']>; nombreDe: (c: string) => string; alReintentar: (p: Pedido) => void }): ReactElement {
  return (
    <div className="exportar__final" role="alert" data-exportar="fallo">
      <Que titulo={<span className="estado--mirar">{t('exportar.fallo')}</span>} p={f} nombreDe={nombreDe} />
      <p className="exportar__texto" data-exportar-motivo>{porQue(f)}</p>
      <button type="button" className="boton boton--contorno" onClick={() => alReintentar({ conjunto: f.conjunto, formato: f.formato, cargas: f.cargas })} data-hace="reintentar-exportar">{t('exportar.reintentar')}</button>
    </div>
  )
}

/**
 * Lo que el programa dice que lo exportado no lleva: plegado y con cuántas cosas son (D-088); abierto, cada una en una
 * línea que se abre entera al pulsarla (D-185).
 */
function NoLleva({ cosas, mas }: { cosas: string[]; mas: number }): ReactElement {
  const id = useId()
  const raiz = useRef<HTMLDivElement>(null)
  const recortadas = useRecortadas(raiz)
  const [abierto, setAbierto] = useState(false)
  const [abiertas, setAbiertas] = useState<ReadonlySet<string>>(new Set())
  const pulsar = (clave: string) => setAbiertas((antes) => {
    const a = new Set(antes)
    if (!a.delete(clave)) a.add(clave)
    return a
  })
  return (
    <div ref={raiz} className="exportar__no-lleva" data-exportar-no-lleva>
      <button type="button" className="linea-sim" aria-expanded={abierto} aria-controls={abierto ? id : undefined} onClick={() => setAbierto(!abierto)} data-hace="ver-no-lleva">
        <span className="linea-sim__guia"><IconoDerecha className="icono--peq" /></span>
        <span className="linea-sim__texto">{t('exportar.noLleva', { n: cosas.length + mas })}</span>
      </button>
      {abierto && (
        <div id={id}>
          <LineasPlegables lineas={cosas.map((texto, i) => ({ clave: `no-lleva-${i}`, texto }))} sePuedeAbrir={(l) => recortadas.has(l.clave)} abiertas={abiertas} alPulsar={pulsar} />
          {mas > 0 && <p className="exportar__texto texto-3">{t('exportar.masAvisos', { n: mas })}</p>}
        </div>
      )}
    </div>
  )
}

function Hecho({ h, noEnsenada, nombreDe, alEnsenar }: { h: NonNullable<EstadoExportar['hecho']>; noEnsenada: string | null; nombreDe: (c: string) => string; alEnsenar: () => void }): ReactElement {
  return (
    <div className="exportar__final" role="status" data-exportar="hecho">
      <Que titulo={t('exportar.hecho')} p={h} nombreDe={nombreDe} />
      <p className="exportar__texto texto-3">{t('exportar.noEsPrueba')}</p>
      {h.apartada !== null && <p className="exportar__texto" data-exportar-apartada>{h.apartada === '' ? t('exportar.apartadaSinNombre') : t('exportar.apartada', { carpeta: h.apartada })}</p>}
      {!h.leido && <p className="exportar__texto estado--mirar" data-exportar-sin-leer>{t('exportar.avisosSinLeer')}</p>}
      {h.avisos.length > 0 && (
        <div data-exportar-avisos>
          <p className="exportar__texto estado--mirar">{t('exportar.avisos', { n: h.avisos.length + h.mas })}</p>
          <ul className="exportar__avisos">
            {h.avisos.map((a, i) => <li key={i}>{a}</li>)}
            {h.mas > 0 && <li className="texto-3">{t('exportar.masAvisos', { n: h.mas })}</li>}
          </ul>
        </div>
      )}
      {h.noCubre.length > 0 && <NoLleva cosas={h.noCubre} mas={h.masNoCubre} />}
      <p className="ruta" data-exportar-carpeta>{h.carpeta}</p>
      <button type="button" className="boton boton--contorno" onClick={alEnsenar} data-hace="ensenar-carpeta">{t('exportar.ensenar')}</button>
      {noEnsenada !== null && <p className="exportar__texto estado--mirar" role="alert" data-exportar-no-ensenada>{noEnsenada}</p>}
    </div>
  )
}
