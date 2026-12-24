// La hoja de ajustes (como la del boceto C, que iguala la de Hermes): encima de la ventana, menú de secciones a la
// izquierda, buscador arriba, cerrar con Esc o la cruz, el foco atrapado dentro y devuelto al cerrar.
// Mientras está abierta, el teclado es suyo aunque el foco se haya quedado fuera de sus controles (al pulsar un texto
// suyo, el foco pasa a <body>): Esc la cierra y nada de la ventana de debajo se entera de ninguna tecla.
// Solo las secciones que funcionan hoy: Apariencia, Espacio de trabajo, Usar TALOS desde tu agente, Atajos y Acerca de.

import { Fragment, useEffect, useRef, useState, useSyncExternalStore, type ReactElement, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import licenciasMd from '../../LICENCIAS.md?raw'
import icono from '../../../brand/talos-icono.jpeg'
import { IconoCerrar, IconoLlave } from '../componentes/iconos.tsx'
import { almacenAjustes, leerEspacio, type Espacio, type OrigenEstado, type PuenteAjustes, type Respuesta } from './almacen.ts'
import { ATAJOS_AGENTES, ATAJOS_RATON, ATAJOS_TECLADO, textoDeTecla, type Atajo } from './atajos.ts'
import { cambioDeEstilo, type Acento, type Ambiente, type Estilo, type Letra, type Marco, type Tema } from './forma.ts'
import { HARA, Luego } from '../componentes/Apagado.tsx'
import { IconoAjustes, IconoBuscar, IconoCarpetaHoja, IconoInfo, IconoMarca, IconoPaleta, IconoRegenerar, IconoTeclado } from './iconos.tsx'
import { Converting, useConvertCopy, useConverting, WithCopy } from './ConvertCopy.tsx'
import { licenciasDe } from './licencias.ts'
import { UsarDesdeTuAgente } from './UsarDesdeTuAgente.tsx'
import { puenteDeAgentes } from '../agentes.ts'
import { IDIOMAS, NOMBRE_DE_IDIOMA, t, type ClaveSimple as Clave } from '../idioma/idioma.ts'
import { SeccionCuentas } from '../cuentas/PantallaCuentas.tsx'
import { alPedirCuentas, guardandoCuenta, suscribirGuardando } from '../cuentas/cuentas.ts'

declare const __VERSION_VENTANA__: string

export type Seccion = 'apariencia' | 'espacio' | 'agente' | 'cuentas' | 'atajos' | 'acerca'

const NOMBRES: Record<Seccion, [Clave, (p: object) => ReactElement]> = {
  apariencia: ['ajustes.seccion.apariencia', IconoPaleta],
  espacio: ['ajustes.seccion.espacio', IconoCarpetaHoja],
  agente: ['ajustes.seccion.agente', IconoMarca],
  cuentas: ['cuentas.menu', IconoLlave],
  atajos: ['ajustes.seccion.atajos', IconoTeclado],
  acerca: ['ajustes.seccion.acerca', IconoInfo],
}
/** Como el menú del boceto: grupos con una raya y un hueco antes de «Acerca de». */
const MENU: (Seccion | 'raya' | 'hueco')[] = ['apariencia', 'espacio', 'agente', 'cuentas', 'raya', 'atajos', 'hueco', 'acerca']
/** La ficha de color de cada sección del menú con los estilos con marco (como en el boceto E). */
const FICHA_MENU: Record<Seccion, string> = { apariencia: 'pruebas', espacio: 'piezas', agente: 'pruebas', cuentas: 'piezas', atajos: 'fotos', acerca: 'notas' }

const puente = (): PuenteAjustes | null => (window.talos ?? null) as unknown as PuenteAjustes | null
const CLAVE_AVISO = 'talos-ventana-aviso-espacio'

/**
 * Abierta o no y en qué sección. `Ctrl ,` la abre desde cualquier sitio. Si al cargar el proceso principal trae un
 * aviso nuevo de «abrir otro proyecto» (no se pudo y se siguió con el de antes), se abre sola en Espacio de trabajo
 * una vez, y solo con el servicio ya conectado (`listo`): ni «arrancando…» ni la pantalla de fallo del proyecto que no
 * arrancó (que se ve un instante antes de volver al de antes) se lo quedan.
 */
export function useHojaAjustes(listo: boolean) {
  const [estado, poner] = useState<{ abierta: boolean; seccion: Seccion }>(() => {
    const aviso = listo ? leerEspacio(puente()?.espacio)?.aviso : null
    try {
      if (aviso && sessionStorage.getItem(CLAVE_AVISO) !== String(aviso.n)) {
        sessionStorage.setItem(CLAVE_AVISO, String(aviso.n))
        return { abierta: true, seccion: 'espacio' }
      }
    } catch {
      // sin almacenamiento de sesión: no se abre sola
    }
    return { abierta: false, seccion: 'apariencia' }
  })
  // Un aviso que llega después de cargar (otra instancia pidió algo que no se pudo abrir): igual, sin recargar.
  const avisoEspacio = useSyncExternalStore(almacenAjustes().suscribir, () => almacenAjustes().leer().avisoEspacio)
  useEffect(() => {
    if (!listo || !avisoEspacio) return
    try {
      if (sessionStorage.getItem(CLAVE_AVISO) === String(avisoEspacio.n)) return
      sessionStorage.setItem(CLAVE_AVISO, String(avisoEspacio.n))
    } catch {
      return
    }
    poner({ abierta: true, seccion: 'espacio' })
  }, [listo, avisoEspacio])
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key === ',') {
        e.preventDefault()
        poner((s) => ({ ...s, abierta: true }))
      }
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [])
  // «+» y «Modelos del equipo» de la columna: abren aquí, en Cuentas (la sección toma el destino al montarse).
  useEffect(() => alPedirCuentas(() => poner({ abierta: true, seccion: 'cuentas' })), [])
  return {
    ...estado,
    abrir: () => poner((s) => ({ ...s, abierta: true })),
    cerrar: () => poner((s) => ({ ...s, abierta: false })),
    elegir: (seccion: Seccion) => poner({ abierta: true, seccion }),
  }
}

export function BotonAjustes({ alAbrir }: { alAbrir: () => void }): ReactElement {
  return (
    <button type="button" className="boton-icono" aria-label={t('ajustes.boton')} title={t('ajustes.boton.titulo')} onClick={alAbrir} data-hace="abrir-ajustes">
      <IconoAjustes />
    </button>
  )
}

/** En la barra de estado: los ajustes guardados no se entendían (se usan los de fábrica). */
export function AvisoAjustesBarra(): ReactElement | null {
  const a = useSyncExternalStore(almacenAjustes().suscribir, almacenAjustes().leer)
  if (!a.aviso) return null
  return <span className="barra-estado__dato barra-estado__dato--aviso" title={a.aviso} data-ajustes-aviso-barra>{t('ajustes.avisoBarra')}</span>
}

/**
 * En la pantalla sin servicio (sin proyecto, o el que había no arranca): el aviso que trajo el proceso principal (por
 * qué no se pudo abrir el que se pidió) y abrir otro con el diálogo, con su resultado al lado. Lo mismo que «Abrir
 * otro…» de la hoja. Sin la aplicación (página suelta), nada.
 */
export function AbrirDesdePantalla(): ReactElement | null {
  const p = puente()
  const aviso = useSyncExternalStore(almacenAjustes().suscribir, () => almacenAjustes().leer().avisoEspacio)
  const [resultado, setResultado] = useState<Dicho | null>(null)
  const [abriendo, setOcupado] = useState(false)
  const converting = useConverting()
  const ocupado = abriendo || converting
  const convert = useConvertCopy(setOcupado, setResultado)
  const abrir = p?.abrirProyecto
  if (typeof abrir !== 'function') return null
  const pedir = async () => {
    if (ocupado) return
    setOcupado(true)
    setResultado(null)
    try {
      const r = await abrir()
      if (r && !r.ok && typeof r.texto === 'string') setResultado({ ...r, texto: r.texto })
    } catch (err) {
      console.warn('[talos] asking the app:', err instanceof Error ? err.message : String(err))
      setResultado({ texto: t('ajustes.noContesta') })
    } finally {
      setOcupado(false)
    }
  }
  return (
    <>
      {aviso && resultado === null && <span className="ajustes-aviso estado--mirar" data-espacio-aviso data-aviso-de="principal"><WithCopy r={aviso} busy={ocupado} onConvert={convert}>{aviso.texto}</WithCopy></span>}
      <button type="button" className="boton" disabled={ocupado} aria-describedby={ocupado ? 'por-que-ocupado-pantalla' : undefined} onClick={() => void pedir()} data-hace="abrir-proyecto">
        <IconoCarpetaHoja />{t('ajustes.abrirProyecto')}
      </button>
      {converting
        ? <span id="por-que-ocupado-pantalla" data-converting><Converting /></span>
        : ocupado && <span className="texto-peq" role="status" id="por-que-ocupado-pantalla">{t('ajustes.abriendoRecarga')}</span>}
      {resultado && <span className="ajustes-aviso estado--mirar" role="alert" data-espacio-aviso data-aviso-de="pantalla"><WithCopy r={resultado} busy={ocupado} onConvert={convert}>{resultado.texto}</WithCopy></span>}
    </>
  )
}

/** Lo que contestó la aplicación, para enseñarlo. */
type Dicho = { texto: string; convert?: string }

/** Cómo se nombra un reciente: las dos últimas carpetas de su ruta (como en la hoja). */
const nombreDeReciente = (proyecto: string) => proyecto.split('/').slice(-2).join('/')

/**
 * En la pantalla sin proyecto: los recientes, los mismos y en el mismo orden que en la hoja (la lista que da el proceso
 * principal al cargar). Cada uno se abre como «Abrir» de la hoja (por su id); uno cuya carpeta ya no está se ve, dice
 * que no está y no se puede pulsar. Si su carpeta sigue en el disco se sabe después (`enDisco`): mientras, sin marca; si
 * el disco no contesta, lo dice y se puede pulsar igual. Sin recientes o sin la aplicación, nada.
 */
export function RecientesDesdePantalla(): ReactElement | null {
  const p = puente()
  const [recientes] = useState(() => leerEspacio(p?.espacio)?.recientes ?? [])
  const enDisco = useSyncExternalStore(almacenAjustes().suscribir, () => almacenAjustes().leer().enDisco)
  const [resultado, setResultado] = useState<Dicho & { id: string } | null>(null)
  const [ocupado, setOcupado] = useState<string | null>(null)
  const converting = useConverting()
  const [asking, setAsking] = useState(false)
  const convert = useConvertCopy(setAsking, (r) => setResultado((x) => (x ? { ...r, id: x.id } : x)))
  const abrir = p?.abrirReciente
  if (recientes.length === 0 || typeof abrir !== 'function') return null
  const pedir = async (id: string) => {
    if (ocupado) return
    setOcupado(id)
    setResultado(null)
    try {
      const r = await abrir(id)
      if (r && !r.ok && typeof r.texto === 'string') setResultado({ ...r, id, texto: r.texto })
    } catch (err) {
      console.warn('[talos] asking the app:', err instanceof Error ? err.message : String(err))
      setResultado({ id, texto: t('ajustes.noContesta') })
    } finally {
      setOcupado(null)
    }
  }
  const sub = (r: Espacio['recientes'][number]) => `${r.proyecto}${r.estado ? t('ajustes.recientes.estado', { estado: r.estado }) : t('ajustes.recientes.sinEstado')}`
  return (
    <nav className="recientes-pantalla" aria-labelledby="recientes-pantalla-titulo" data-recientes-pantalla>
      <div className="rotulo-gris" id="recientes-pantalla-titulo">{t('ajustes.recientes.titulo')} <span className="rotulo-gris__cuenta">{recientes.length}</span></div>
      <ul className="lista recientes-pantalla__lista">
        {recientes.map((r) => ({ ...r, existe: r.id in enDisco ? (enDisco[r.id] ?? null) : r.existe })).map((r) => (
          <li key={r.id} data-reciente-pantalla={r.id} {...(r.existe === false ? { 'data-falta': '' } : {})} {...(r.existe === 'no_contesta' ? { 'data-no-contesta': '' } : {})}>
            {r.existe !== false
              ? (
                <button type="button" className="fila fila--doble" disabled={ocupado !== null || asking || converting} onClick={() => void pedir(r.id)} data-hace="abrir-reciente" data-reciente={r.id}>
                  <span className="fila__guia"><IconoCarpetaHoja /></span>
                  <span className="fila__cuerpo">
                    <span className="fila__nombre">{nombreDeReciente(r.proyecto)}</span>
                    <span className="fila__sub fila__sub--recortar" title={sub(r)}>
                      {r.existe === 'no_contesta' && <><span className="estado--mirar">{t('ajustes.recientes.noSeSabe')}</span> · </>}{sub(r)}
                    </span>
                  </span>
                  {ocupado === r.id && <span className="fila__meta" role="status">{t('ajustes.recientes.abriendo')}</span>}
                </button>
              )
              : (
                <div className="fila fila--doble recientes-pantalla__falta">
                  <span className="fila__guia"><IconoCarpetaHoja /></span>
                  <span className="fila__cuerpo">
                    <span className="fila__nombre">{nombreDeReciente(r.proyecto)}</span>
                    <span className="fila__sub fila__sub--recortar" title={sub(r)}><span className="estado--mirar">{t('ajustes.recientes.yaNoEsta')}</span> · {r.proyecto}</span>
                  </span>
                </div>
              )}
            {resultado?.id === r.id && <span className="ajustes-aviso estado--mirar" role="alert" data-espacio-aviso data-aviso-de="pantalla"><WithCopy r={resultado} busy={asking || converting || ocupado !== null} onConvert={convert}>{resultado.texto}</WithCopy></span>}
          </li>
        ))}
      </ul>
    </nav>
  )
}

/** Minúsculas y sin acentos, para buscar. */
const llano = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

interface Bloque {
  id: string
  seccion: Seccion
  /** Lo que el buscador mira (título, texto y nombres de lo que hay dentro). */
  palabras: string
  nodo: ReactNode
}

function Tarjetas({ children }: { children: ReactNode }): ReactElement {
  return <div className="tarjetas tarjetas--3">{children}</div>
}

function BloqueAjustes({ id, titulo, texto, aparte, children }: { id: string; titulo: string; texto?: string; aparte?: ReactNode; children: ReactNode }): ReactElement {
  return (
    <section className="bloque" data-bloque={id} aria-label={titulo}>
      <div className="bloque__cabecera">
        <div className="bloque__textos"><h2 className="bloque__titulo">{titulo}</h2>{texto && <p className="bloque__texto">{texto}</p>}</div>
        {aparte && <div className="bloque__aparte">{aparte}</div>}
      </div>
      <div className="bloque__cuerpo">{children}</div>
    </section>
  )
}

function Ajuste({ nombre, texto, children }: { nombre: string; texto?: ReactNode; children?: ReactNode }): ReactElement {
  return (
    <div className="ajuste">
      <div><div className="ajuste__nombre">{nombre}</div>{texto && <div className="ajuste__texto">{texto}</div>}</div>
      <div className="ajuste__control">{children}</div>
    </div>
  )
}

const Marca = () => <span className="marca-elegida" aria-hidden="true"><IconoMarca /></span>

function Miniatura({ clase, partida = false }: { clase: string; partida?: boolean }): ReactElement {
  return (
    <div className={`miniatura ${clase}${partida ? ' miniatura--partida' : ''}`} aria-hidden="true">
      <div className="miniatura__izq"><i /><i /><i className="miniatura__80" /><i className="miniatura__55" /></div>
      <div className="miniatura__centro"><div className="miniatura__barra" /><div className="miniatura__barra miniatura__barra--2" /><div className="miniatura__caja" /></div>
      <div className="miniatura__der"><i /><i /><i className="miniatura__75" /></div>
    </div>
  )
}

// Los textos de cada opción son claves del diccionario: se leen al pintar, en el idioma de ese momento.
const TEMAS: [Tema, Clave, Clave, string][] = [
  ['claro', 'ajustes.tema.claro', 'ajustes.tema.claro.texto', 'tema-claro-m'],
  ['oscuro', 'ajustes.tema.oscuro', 'ajustes.tema.oscuro.texto', 'tema-oscuro-m'],
  ['sistema', 'ajustes.tema.sistema', 'ajustes.tema.sistema.texto', 'tema-partido-m'],
]
const ACENTOS: [Acento, Clave, string, Clave][] = [
  ['indigo', 'ajustes.acento.indigo', '#4b4fd6', 'ajustes.acento.indigo.texto'],
  ['azul', 'ajustes.acento.azul', '#0053fd', 'ajustes.acento.azul.texto'],
  ['teja', 'ajustes.acento.teja', '#c4501b', 'ajustes.acento.teja.texto'],
]
const ESTILOS: [Estilo, Clave, Clave][] = [
  ['hoy', 'ajustes.estilo.hoy', 'ajustes.estilo.hoy.texto'],
  ['marco', 'ajustes.estilo.marco', 'ajustes.estilo.marco.texto'],
  ['piezas', 'ajustes.estilo.piezas', 'ajustes.estilo.piezas.texto'],
  ['mesa', 'ajustes.estilo.mesa', 'ajustes.estilo.mesa.texto'],
]
const AMBIENTES_V: [Ambiente, Clave, Clave][] = [
  ['indigo', 'ajustes.ambiente.indigo', 'ajustes.ambiente.indigo.texto'],
  ['glaciar', 'ajustes.ambiente.glaciar', 'ajustes.ambiente.glaciar.texto'],
  ['orquidea', 'ajustes.ambiente.orquidea', 'ajustes.ambiente.orquidea.texto'],
  ['pizarra', 'ajustes.ambiente.pizarra', 'ajustes.ambiente.pizarra.texto'],
]
/** Qué queda con la intensidad a 0 en cada estilo (se dice junto al deslizador). */
const A_CERO: Record<Exclude<Estilo, 'hoy'>, Clave> = {
  marco: 'ajustes.marco.aCero.marco',
  piezas: 'ajustes.marco.aCero.piezas',
  mesa: 'ajustes.marco.aCero.mesa',
}
const MARCOS_V: [Marco, Clave][] = [['degradado', 'ajustes.marco.degradado'], ['liso', 'ajustes.marco.liso']]

/** Miniatura de un estilo de la ventana, pintada con los colores de ese estilo y del ambiente elegido. */
function MuestraEstilo({ estilo }: { estilo: Estilo }): ReactElement {
  if (estilo === 'hoy') return <Miniatura clase="muestra-hoy" />
  return (
    <div className="muestra-estilo" data-estilo={estilo} aria-hidden="true">
      <div className="muestra-estilo__izq"><i className="muestra-estilo__ficha" /><i /><i /><i className="muestra-estilo__corta" /></div>
      <div className="muestra-estilo__papel" />
      <div className="muestra-estilo__papel muestra-estilo__papel--der"><i /><i /><i /></div>
    </div>
  )
}
const LETRAS: [Letra, Clave][] = [['pequena', 'ajustes.letra.pequena'], ['normal', 'ajustes.letra.normal'], ['grande', 'ajustes.letra.grande']]

const ORIGEN: Record<Exclude<OrigenEstado, null>, Clave> = {
  dado: 'ajustes.origen.dado',
  convencion: 'ajustes.origen.convencion',
  serie: 'ajustes.origen.serie',
  elegido: 'ajustes.origen.elegido',
  reciente: 'ajustes.origen.reciente',
}

function FilaAtajo({ a }: { a: Atajo }): ReactElement {
  return <tr><td>{t(a.que)}</td><td><span className="tecla" data-hace={a.hace}>{textoDeTecla(a.tecla)}</span></td><td className="sec">{t(a.donde)}</td></tr>
}

export function HojaAjustes({ conAgentes, seccion, alElegir, alCerrar, versionServicio }: {
  /** La aplicación da el puente de los agentes: entonces «solo lectura» no es verdad y hay más atajos. */
  conAgentes: boolean
  seccion: Seccion
  alElegir: (s: Seccion) => void
  alCerrar: () => void
  versionServicio: string | null
}): ReactElement {
  const almacen = almacenAjustes()
  const a = useSyncExternalStore(almacen.suscribir, almacen.leer)
  const teclado = conAgentes ? [...ATAJOS_TECLADO, ...ATAJOS_AGENTES] : ATAJOS_TECLADO
  const [busca, setBusca] = useState('')
  const [espacio] = useState<Espacio | null>(() => leerEspacio(puente()?.espacio))
  /** Lo que contestó la aplicación a un botón del espacio de trabajo, y cuál (se enseña junto a él). */
  const [resultado, setResultado] = useState<Dicho & { donde: string } | null>(null)
  const [abriendo, setOcupado] = useState(false)
  const ocupado = abriendo || a.converting
  const convert = useConvertCopy(setOcupado, (r) => setResultado((x) => ({ ...r, donde: x?.donde ?? 'proyecto' })))
  const caja = useRef<HTMLDivElement>(null)
  const buscador = useRef<HTMLInputElement>(null)
  // Guardar una cuenta no se cancela a medias: hasta que acabe (como mucho, su plazo), la hoja no se cierra.
  const guardando = useSyncExternalStore(suscribirGuardando, guardandoCuenta)
  const salir = () => { if (!guardando) alCerrar() }
  const cerrar = useRef(salir)
  cerrar.current = salir
  // El deslizador de intensidad: se ve al moverlo (previsualizar) y se guarda al soltarlo (el «change» de verdad).
  const deslizador = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const d = deslizador.current
    if (!d) return
    const soltar = () => almacen.poner({ intensidad: Number(d.value) })
    d.addEventListener('change', soltar)
    return () => d.removeEventListener('change', soltar)
  })

  useEffect(() => {
    const antes = document.activeElement instanceof HTMLElement ? document.activeElement : null
    buscador.current?.focus()
    return () => {
      if (antes?.isConnected) antes.focus()
    }
  }, [])

  // En `window` y en fase de captura: llega antes que nadie, tenga el foco quien lo tenga.
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      const dentro = caja.current?.contains(e.target as Node) ?? false
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopImmediatePropagation()
        cerrar.current()
        return
      }
      if (e.key === 'Tab' && caja.current) {
        const f = [...caja.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])')]
          .filter((x) => x.checkVisibility())
        const i = f.indexOf(document.activeElement as HTMLElement)
        if (f.length > 0 && e.shiftKey && i <= 0) {
          e.preventDefault()
          f[f.length - 1]!.focus()
        } else if (f.length > 0 && !e.shiftKey && (i === -1 || i === f.length - 1)) {
          e.preventDefault()
          f[0]!.focus()
        }
      }
      // Lo que no va a un control de la hoja no sigue: la ventana de debajo no se entera.
      if (!dentro) e.stopImmediatePropagation()
    }
    window.addEventListener('keydown', tecla, true)
    return () => window.removeEventListener('keydown', tecla, true)
  }, [])

  const p = puente()
  const pedir = (donde: string, f: (() => Promise<Respuesta>) | undefined) => async () => {
    if (typeof f !== 'function' || ocupado) return
    setOcupado(true)
    setResultado(null)
    try {
      const r = await f()
      // Si se abrió, la ventana se recarga con el nuevo; si no, se dice por qué (cancelar no dice nada).
      if (r && !r.ok && typeof r.texto === 'string') setResultado({ ...r, donde, texto: r.texto })
    } catch (err) {
      console.warn('[talos] asking the app:', err instanceof Error ? err.message : String(err))
      setResultado({ donde, texto: t('ajustes.noContesta') })
    } finally {
      setOcupado(false)
    }
  }
  const puedeAbrir = typeof p?.abrirProyecto === 'function'
  /** El resultado de un botón, justo debajo de su fila (se vea la sección entera o solo ese bloque con el buscador). */
  const resultadoDe = (donde: string) => resultado?.donde === donde
    ? <p className="ajustes-aviso estado--mirar" role="alert" data-espacio-aviso data-aviso-de={donde}><WithCopy r={resultado} busy={ocupado} onConvert={convert}>{resultado.texto}</WithCopy></p>
    : null
  // El aviso que trae el proceso principal al cargar o después (no se pudo abrir otro proyecto), en el bloque del proyecto.
  const avisoPrincipal = resultado ? null : a.avisoEspacio
  /** Por qué está apagado un botón del espacio de trabajo (D-081: un control apagado lo dice). */
  const porQue = ocupado ? 'por-que-ocupado' : undefined

  const sinMarco = a.ajustes.estilo === 'hoy'
  const intensidad = a.ajustes.intensidad
  const temaInsignia = a.ajustes.tema === 'sistema' ? t('ajustes.tema.insigniaSistema', { tema: t(a.sistemaOscuro ? 'ajustes.tema.oscuroMin' : 'ajustes.tema.claroMin') }) : t(TEMAS.find((x) => x[0] === a.ajustes.tema)![1])
  const idiomaVisto = almacen.idioma()
  const bloques: Bloque[] = [
    {
      // El nombre de cada idioma va en ese idioma, y el título en los dos: así lo encuentra quien no lee el de ahora.
      id: 'idioma', seccion: 'apariencia', palabras: 'idioma language english espanol ingles sistema system',
      nodo: (
        <BloqueAjustes id="idioma" titulo={t('ajustes.idioma.titulo')} texto={t('ajustes.idioma.texto')} aparte={<span className="insignia">{a.ajustes.idioma === 'sistema' ? `${t('ajustes.idioma.sistema')} · ${NOMBRE_DE_IDIOMA[idiomaVisto]}` : NOMBRE_DE_IDIOMA[idiomaVisto]}</span>}>
          <Ajuste nombre={t('ajustes.idioma.grupo')} texto={a.ajustes.idioma === 'sistema' ? t('ajustes.idioma.sigueSistema', { idioma: NOMBRE_DE_IDIOMA[a.sistemaIdioma] }) : undefined}>
            <span className="segmentado" role="group" aria-label={t('ajustes.idioma.grupo')}>
              {IDIOMAS.map((i) => (
                <button key={i} type="button" className="segmentado__opcion" lang={i} aria-pressed={idiomaVisto === i} data-hace="elegir-idioma" data-valor={i} onClick={() => almacen.poner({ idioma: i })}>{NOMBRE_DE_IDIOMA[i]}</button>
              ))}
            </span>
          </Ajuste>
        </BloqueAjustes>
      ),
    },
    {
      id: 'tema', seccion: 'apariencia', palabras: t('ajustes.palabras.tema'),
      nodo: (
        <BloqueAjustes id="tema" titulo={t('ajustes.tema.titulo')} texto={t('ajustes.tema.texto')} aparte={<span className="insignia">{temaInsignia}</span>}>
          <Tarjetas>
            {TEMAS.map(([v, nombre, texto, clase]) => (
              <button key={v} type="button" className="tarjeta tarjeta--tema" aria-pressed={a.ajustes.tema === v} data-hace="elegir-tema" data-valor={v} onClick={() => almacen.poner({ tema: v })}>
                <Miniatura clase={clase} partida={v === 'sistema'} />
                <div className="tarjeta__pie"><div className="tarjeta__nombre">{t(nombre)}{a.ajustes.tema === v && <Marca />}</div><div className="tarjeta__texto">{t(texto)}</div></div>
              </button>
            ))}
          </Tarjetas>
        </BloqueAjustes>
      ),
    },
    {
      id: 'estilo', seccion: 'apariencia', palabras: t('ajustes.palabras.estilo'),
      nodo: (
        <BloqueAjustes id="estilo" titulo={t('ajustes.estilo.titulo')} texto={t('ajustes.estilo.texto')} aparte={<span className="insignia">{t(ESTILOS.find((x) => x[0] === a.ajustes.estilo)![1])}</span>}>
          <div className="tarjetas tarjetas--4">
            {ESTILOS.map(([v, nombre, texto]) => (
              <button key={v} type="button" className="tarjeta tarjeta--tema" aria-pressed={a.ajustes.estilo === v} data-hace="elegir-estilo" data-valor={v} onClick={() => { if (a.ajustes.estilo !== v) almacen.poner(cambioDeEstilo(v)) }}>
                <MuestraEstilo estilo={v} />
                <div className="tarjeta__pie"><div className="tarjeta__nombre">{t(nombre)}{a.ajustes.estilo === v && <Marca />}</div><div className="tarjeta__texto">{t(texto)}</div></div>
              </button>
            ))}
          </div>
        </BloqueAjustes>
      ),
    },
    {
      id: 'ambiente', seccion: 'apariencia', palabras: t('ajustes.palabras.ambiente'),
      nodo: (
        <BloqueAjustes id="ambiente" titulo={t('ajustes.ambiente.titulo')} texto={t('ajustes.ambiente.texto')} aparte={<span className="insignia">{t(AMBIENTES_V.find((x) => x[0] === a.ajustes.ambiente)![1])}</span>}>
          <div className="tarjetas tarjetas--4">
            {AMBIENTES_V.map(([v, nombre, texto]) => (
              <button key={v} type="button" className="tarjeta tarjeta--tema amb-tarjeta" aria-pressed={a.ajustes.ambiente === v} disabled={sinMarco} aria-describedby={sinMarco ? 'por-que-sin-marco' : undefined}
                data-hace="elegir-ambiente" data-valor={v} onClick={() => almacen.poner({ ambiente: v })}>
                <div className="muestra-ambiente" data-ambiente={v} aria-hidden="true"><span className="muestra-ambiente__papel" /><span className="muestra-ambiente__papel muestra-ambiente__papel--der" /></div>
                <div className="tarjeta__pie">
                  <div className="tarjeta__nombre">{t(nombre)}<span className="muestra-ambiente amb-puntos" data-ambiente={v} aria-hidden="true"><i /><i /><i /></span>{a.ajustes.ambiente === v && <Marca />}</div>
                  <div className="tarjeta__texto">{t(texto)}</div>
                </div>
              </button>
            ))}
          </div>
          {sinMarco && <p className="ajustes-nota" id="por-que-sin-marco">{t('ajustes.ambiente.sinMarco')}</p>}
        </BloqueAjustes>
      ),
    },
    {
      id: 'marco', seccion: 'apariencia', palabras: t('ajustes.palabras.marco'),
      nodo: (
        <BloqueAjustes id="marco" titulo={t('ajustes.marco.titulo')} aparte={<span className="insignia">{sinMarco ? t('ajustes.marco.sinMarco') : `${intensidad} · ${t(a.ajustes.marco === 'liso' ? 'ajustes.marco.lisoMin' : 'ajustes.marco.degradadoMin')}`}</span>}>
          <Ajuste nombre={t('ajustes.marco.intensidad')} texto={sinMarco ? t('ajustes.marco.intensidad.texto') : `${t('ajustes.marco.intensidad.texto')} ${t(A_CERO[a.ajustes.estilo as Exclude<Estilo, 'hoy'>])}`}>
            <div className="intensidad-marco">
              <input ref={deslizador} type="range" min={0} max={100} step={1} value={intensidad} disabled={sinMarco} aria-describedby={sinMarco ? 'por-que-sin-marco-2' : undefined}
                aria-label={t('ajustes.marco.intensidad.aria')} aria-valuetext={t('ajustes.marco.intensidad.valor', { n: intensidad })} className="intensidad-marco__control" data-hace="elegir-intensidad"
                onChange={(e) => almacen.previsualizar({ intensidad: Number(e.target.value) })} />
              <span className="intensidad-marco__marcas" aria-hidden="true"><span>{t('ajustes.marco.marca0')}</span><span>50</span><span>{t('ajustes.marco.marca100')}</span></span>
            </div>
          </Ajuste>
          <Ajuste nombre={t('ajustes.marco.degradadoLiso')} texto={t('ajustes.marco.degradadoLiso.texto')}>
            <span className="segmentado" role="group" aria-label={t('ajustes.marco.degradadoLiso')}>
              {MARCOS_V.map(([v, nombre]) => (
                <button key={v} type="button" className="segmentado__opcion" aria-pressed={a.ajustes.marco === v} disabled={sinMarco} aria-describedby={sinMarco ? 'por-que-sin-marco-2' : undefined}
                  data-hace="elegir-degradado" data-valor={v} onClick={() => almacen.poner({ marco: v })}>
                  <span className={`muestra-ambiente mini-${v}`} data-ambiente={a.ajustes.ambiente} aria-hidden="true" />{t(nombre)}
                </button>
              ))}
            </span>
          </Ajuste>
          {sinMarco && <p className="ajustes-nota" id="por-que-sin-marco-2">{t('ajustes.marco.sinMarcoNota')}</p>}
        </BloqueAjustes>
      ),
    },
    {
      id: 'columna', seccion: 'apariencia', palabras: t('ajustes.palabras.columna'),
      nodo: (
        <BloqueAjustes id="columna" titulo={t('ajustes.columna.titulo')} texto={t('ajustes.columna.texto')}>
          <Ajuste nombre={t('ajustes.columna.estilo')} texto={t('ajustes.columna.estilo.texto')}>
            <Luego hara={HARA.columna} lado="izquierda">
              {(id) => <button type="button" className="boton boton--secundario" disabled aria-disabled="true" aria-describedby={id}>{t('ajustes.columna.elegir')}</button>}
            </Luego>
          </Ajuste>
        </BloqueAjustes>
      ),
    },
    {
      id: 'acento', seccion: 'apariencia', palabras: t('ajustes.palabras.acento'),
      nodo: (
        <BloqueAjustes id="acento" titulo={t('ajustes.acento.titulo')} texto={t('ajustes.acento.texto')} aparte={<span className="insignia">{t(ACENTOS.find((x) => x[0] === a.ajustes.acento)![1])}</span>}>
          <Tarjetas>
            {ACENTOS.map(([v, nombre, hex, texto]) => (
              <button key={v} type="button" className="tarjeta tarjeta--tema" aria-pressed={a.ajustes.acento === v} data-hace="elegir-acento" data-valor={v} onClick={() => almacen.poner({ acento: v })}>
                <div className={`acento-muestra acento-muestra--${v}`} aria-hidden="true"><span className="acento-muestra__rotulo">{t('ajustes.acento.muestra')}</span><span className="acento-muestra__fila" /><span className="acento-muestra__boton" /></div>
                <div className="tarjeta__pie">
                  <div className="tarjeta__nombre">{t(nombre)}<span className="mono texto-4 acento-hex">{hex}</span>{a.ajustes.acento === v && <Marca />}</div>
                  <div className="tarjeta__texto">{t(texto)}</div>
                </div>
              </button>
            ))}
          </Tarjetas>
        </BloqueAjustes>
      ),
    },
    {
      id: 'letra', seccion: 'apariencia', palabras: t('ajustes.palabras.letra'),
      nodo: (
        <BloqueAjustes id="letra" titulo={t('ajustes.letra.titulo')} texto={t('ajustes.letra.texto')} aparte={<span className="insignia">{t(LETRAS.find((x) => x[0] === a.ajustes.letra)![1]).split(' ·')[0]}</span>}>
          <div className="ajuste ajuste--primero">
            <div><div className="ajuste__nombre">{t('ajustes.letra.tamano')}</div><div className="ajuste__texto">{t('ajustes.letra.tamano.texto')}</div></div>
            <div className="ajuste__control">
              <span className="segmentado" role="group" aria-label={t('ajustes.letra.tamano.aria')}>
                {LETRAS.map(([v, nombre]) => (
                  <button key={v} type="button" className="segmentado__opcion" aria-pressed={a.ajustes.letra === v} data-hace="elegir-letra" data-valor={v} onClick={() => almacen.poner({ letra: v })}>{t(nombre)}</button>
                ))}
              </span>
            </div>
          </div>
          <div className="letra-muestra texto-peq"><b>{t('ajustes.letra.muestraNegrita')}</b>{t('ajustes.letra.muestra')}</div>
        </BloqueAjustes>
      ),
    },
    {
      id: 'proyecto', seccion: 'espacio', palabras: t('ajustes.palabras.proyecto'),
      nodo: (
        <BloqueAjustes id="proyecto" titulo={t('ajustes.proyecto.titulo')} texto={conAgentes ? t('ajustes.proyecto.textoAgentes') : t('ajustes.proyecto.textoSoloLee')} aparte={conAgentes ? undefined : <span className="insignia">{t('ajustes.proyecto.soloLectura')}</span>}>
          <Ajuste nombre={t('ajustes.proyecto.carpeta')} texto={t('ajustes.proyecto.carpeta.texto')}>
            <span className="ruta-ajuste" data-carpeta-proyecto>{espacio?.proyecto ?? t('ajustes.proyecto.ninguno')}</span>
            {puedeAbrir && <button type="button" className="boton boton--secundario" disabled={ocupado} aria-describedby={porQue} onClick={pedir('proyecto', p?.abrirProyecto)} data-hace="abrir-proyecto"><IconoCarpetaHoja />{t('ajustes.proyecto.abrirOtro')}</button>}
          </Ajuste>
          {resultadoDe('proyecto')}
          <Ajuste
            nombre={t('ajustes.proyecto.estado')}
            texto={espacio?.estado
              ? t('ajustes.proyecto.estado.texto', { origen: t(ORIGEN[espacio.origenEstado ?? 'dado']) })
              : t('ajustes.proyecto.estado.ninguna')}
          >
            <span className="ruta-ajuste" data-carpeta-estado>{espacio?.estado ?? t('ajustes.proyecto.ninguna')}</span>
            {puedeAbrir && (
              <button type="button" className="boton boton--secundario" disabled={ocupado || !espacio?.proyecto}
                aria-describedby={porQue ?? (espacio?.proyecto ? undefined : 'por-que-sin-proyecto')} onClick={pedir('estado', p?.cambiarEstado)} data-hace="cambiar-estado">{t('ajustes.proyecto.cambiar')}</button>
            )}
          </Ajuste>
          {puedeAbrir && !espacio?.proyecto && <p className="ajustes-nota" id="por-que-sin-proyecto">{t('ajustes.proyecto.antesProyecto')}</p>}
          {resultadoDe('estado')}
          {!puedeAbrir && <p className="ajustes-nota" data-sin-app>{t('ajustes.proyecto.sinApp')}</p>}
          {avisoPrincipal && <p className="ajustes-aviso estado--mirar" role="alert" data-espacio-aviso data-aviso-de="principal"><WithCopy r={avisoPrincipal} busy={ocupado} onConvert={convert}>{avisoPrincipal.texto}</WithCopy></p>}
        </BloqueAjustes>
      ),
    },
    {
      id: 'recientes', seccion: 'espacio', palabras: t('ajustes.palabras.recientes'),
      nodo: (
        <BloqueAjustes id="recientes" titulo={t('ajustes.recientes.titulo')} texto={t('ajustes.recientes.texto')}>
          {(espacio?.recientes ?? []).length === 0 && <p className="ajustes-nota">{t('ajustes.recientes.ninguno')}</p>}
          {(espacio?.recientes ?? []).map((r) => {
            const abierto = r.proyecto === espacio?.proyecto && r.estado === espacio?.estado
            return (
              <Fragment key={r.id}>
                <Ajuste nombre={r.proyecto.split('/').slice(-2).join('/')} texto={<><span className="ruta-ajuste">{r.proyecto}</span>{r.estado ? <>{t('ajustes.recientes.estadoPalabra')}<span className="ruta-ajuste">{r.estado}</span></> : t('ajustes.recientes.sinEstado')}</>}>
                  {abierto
                    ? <span className="insignia insignia--acento">{t('ajustes.recientes.abierto')}</span>
                    : puedeAbrir && <button type="button" className="boton boton--secundario boton--peq" disabled={ocupado} aria-describedby={porQue} onClick={pedir(`reciente:${r.id}`, () => p!.abrirReciente!(r.id))} data-hace="abrir-reciente" data-reciente={r.id}>{t('ajustes.recientes.abrir')}</button>}
                </Ajuste>
                {resultadoDe(`reciente:${r.id}`)}
              </Fragment>
            )
          })}
        </BloqueAjustes>
      ),
    },
    {
      id: 'tu-agente', seccion: 'agente', palabras: t('ajustes.palabras.tuAgente'),
      nodo: (
        <BloqueAjustes id="tu-agente" titulo={t('ajustes.seccion.agente')} texto={t('ajustes.tuAgente.texto')}>
          <UsarDesdeTuAgente puente={puenteDeAgentes(window.talosAgentes)} />
        </BloqueAjustes>
      ),
    },
    {
      id: 'cuentas', seccion: 'cuentas', palabras: t('cuentas.palabras'),
      nodo: <SeccionCuentas alUsarDesdeTuAgente={() => { setBusca(''); alElegir('agente') }} />,
    },
    {
      id: 'teclado', seccion: 'atajos', palabras: `${t('ajustes.palabras.teclado')} ${teclado.map((x) => `${t(x.que)} ${textoDeTecla(x.tecla)}`).join(' ')}`,
      nodo: (
        <BloqueAjustes id="teclado" titulo={t('ajustes.teclado.titulo')} texto={t('ajustes.teclado.texto')}>
          <table className="tabla"><thead><tr><th>{t('ajustes.tabla.que')}</th><th>{t('ajustes.tabla.tecla')}</th><th>{t('ajustes.tabla.donde')}</th></tr></thead><tbody>{teclado.map((x) => <FilaAtajo key={x.hace} a={x} />)}</tbody></table>
        </BloqueAjustes>
      ),
    },
    {
      id: 'raton', seccion: 'atajos', palabras: `${t('ajustes.palabras.raton')} ${ATAJOS_RATON.map((x) => `${t(x.que)} ${textoDeTecla(x.tecla)}`).join(' ')}`,
      nodo: (
        <BloqueAjustes id="raton" titulo={t('ajustes.raton.titulo')}>
          <table className="tabla"><thead><tr><th>{t('ajustes.tabla.que')}</th><th>{t('ajustes.tabla.como')}</th><th>{t('ajustes.tabla.donde')}</th></tr></thead><tbody>{ATAJOS_RATON.map((x) => <FilaAtajo key={x.hace} a={x} />)}</tbody></table>
        </BloqueAjustes>
      ),
    },
    {
      id: 'versiones', seccion: 'acerca', palabras: t('ajustes.palabras.versiones'),
      nodo: (
        <BloqueAjustes id="versiones" titulo={t('ajustes.versiones.titulo')}>
          <Ajuste nombre={t('ajustes.versiones.ventana')} texto={t('ajustes.versiones.ventana.texto')}><span className="texto-peq" data-version-ventana>{__VERSION_VENTANA__}</span></Ajuste>
          <Ajuste nombre={t('ajustes.versiones.servicio')} texto={t('ajustes.versiones.servicio.texto')}><span className="texto-peq" data-version-servicio>{versionServicio ?? t('ajustes.versiones.sinServicio')}</span></Ajuste>
        </BloqueAjustes>
      ),
    },
    {
      id: 'licencias', seccion: 'acerca', palabras: t('ajustes.palabras.licencias'),
      nodo: (
        <BloqueAjustes id="licencias" titulo={t('ajustes.licencias.titulo')} texto={t('ajustes.licencias.texto')}>
          <table className="tabla"><thead><tr><th>{t('ajustes.licencias.paquete')}</th><th>{t('ajustes.licencias.version')}</th><th>{t('ajustes.licencias.licencia')}</th></tr></thead>
            <tbody>{licenciasDe(licenciasMd).map((l) => <tr key={l.paquete}><td className="nombre">{l.paquete}</td><td className="mono">{l.version}</td><td className="sec">{l.licencia}</td></tr>)}</tbody>
          </table>
        </BloqueAjustes>
      ),
    },
  ]

  const q = llano(busca).split(/\s+/).filter(Boolean)
  const vistos = q.length ? bloques.filter((b) => q.every((w) => llano(b.palabras).includes(w))) : bloques.filter((b) => b.seccion === seccion)

  return createPortal(
    <div className="capa-ajustes">
      <div className="velo" aria-hidden="true" onClick={salir} />
      <div className="hoja-ajustes" role="dialog" aria-modal="true" aria-label={t('ajustes.boton')} data-hoja-ajustes ref={caja}>
        <nav className="hoja-menu" aria-label={t('ajustes.hoja.secciones')}>
          {MENU.map((m, i) => {
            if (m === 'raya') return <div key={i} className="hoja-menu__separador" aria-hidden="true" />
            if (m === 'hueco') return <div key={i} className="hoja-menu__hueco" aria-hidden="true" />
            const [nombre, Icono] = NOMBRES[m]
            return (
              <button key={m} type="button" className={`hoja-menu__fila${m === seccion ? ' es-elegida' : ''}`} aria-current={m === seccion ? 'page' : undefined}
                data-hace="seccion-ajustes" data-seccion={m} data-sec={FICHA_MENU[m]} onClick={() => { setBusca(''); alElegir(m) }}>
                <Icono /><span>{t(nombre)}</span>
              </button>
            )
          })}
          <div className="hoja-menu__pie">
            <button type="button" className="boton-icono" aria-label={t('ajustes.hoja.restablecer')} title={t('ajustes.hoja.restablecer.titulo')} onClick={() => almacen.restablecer()} data-hace="restablecer-ajustes">
              <IconoRegenerar />
            </button>
          </div>
        </nav>
        <div className="hoja-cuerpo">
          <div className="hoja__buscador">
            <label className="buscador"><IconoBuscar /><input ref={buscador} type="search" placeholder={t('ajustes.hoja.buscar')} aria-label={t('ajustes.hoja.buscar.aria')} value={busca} onChange={(e) => setBusca(e.target.value)} data-hace="buscar-ajustes" /></label>
          </div>
          <button type="button" className="boton-icono hoja__cerrar" aria-label={t('ajustes.hoja.cerrar.aria')} title={t('ajustes.hoja.cerrar.titulo')} disabled={guardando} onClick={salir} data-hace="cerrar-ajustes"><IconoCerrar /></button>
          <div className="hoja-cuerpo__ancho">
            {a.converting
              ? <div className="ajuste" id="por-que-ocupado" data-converting><Converting /></div>
              : ocupado && <p className="ajustes-nota" role="status" id="por-que-ocupado">{t('ajustes.abriendoRecarga')}</p>}
            {a.aviso && <p className="ajustes-aviso estado--mirar" role="status" data-ajustes-aviso>{a.aviso}</p>}
            {a.errorGuardar && <p className="ajustes-aviso estado--falla" role="alert" data-ajustes-error>{a.errorGuardar}</p>}
            {!a.guardables && seccion === 'apariencia' && !q.length && <p className="ajustes-nota" data-sin-guardar>{t('ajustes.hoja.sinGuardar')}</p>}
            {!q.length && seccion === 'acerca' && (
              <div className="acerca-cabecera"><img src={icono} alt="" /><div><div className="acerca-cabecera__nombre">TALOS</div><div className="texto-peq texto-3">{t('ajustes.hoja.lema')}</div></div></div>
            )}
            {vistos.map((b) => <div key={b.id}>{b.nodo}</div>)}
            {q.length > 0 && vistos.length === 0 && (
              <div className="sin-resultados" data-sin-resultados>
                <strong>{t('ajustes.hoja.sinResultados', { busca: busca.trim() })}</strong>
                <span>{t('ajustes.hoja.sinResultados.texto')}</span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}
