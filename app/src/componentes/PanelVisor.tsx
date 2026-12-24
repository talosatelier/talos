import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactElement, type RefObject } from 'react'
import type { EstadoDatos } from '../datos.ts'
import type { Camara, Elegido } from '../guardado.ts'
import { desplazamientos, motivoSinDespiece, type PasoMontaje } from '../dominio/despiece.ts'
import { construirDibujable, type Dibujable, type ElementoLista, type SinDibujo } from '../visor/entrada.ts'
import { Visor, type Eje, type ModoSimulacion, type TipoCuerpo, type Vista } from '../visor/visor.ts'
import { IconoCodigo, IconoCorte, IconoCubo, IconoDerecha, IconoDespiece, IconoEncuadrar, IconoInvertir } from './iconos.tsx'
import { HARA, Luego } from './Apagado.tsx'
import type { Simulacion } from '../api/tipos.ts'
import type { Colocacion } from '../dominio/colocacion.ts'
import { cifras, escalaCotejada, nombreDeTipo } from '../dominio/simulacion.ts'
import {
  factorDeCarga, fuerzaDelDeslizador, fuerzaEscrita, lineaDelCalculoOriginal, marcaDeReescalado, reescaladoEnLaEscala, textoDeFuerza, textoNoCubreReescalado,
  type Reescalable,
} from '../dominio/reescalado.ts'
import { BandaSimulacion, cuentaDeSupuestos, EscalaSimulacion, ImagenSimulacion, MarcaSimulacion, TituloEnVisor, type CargaSimulacion } from './Simulaciones.tsx'
import { IconoVolver } from './iconos.tsx'
import { hora, miles, t, type ClaveSimple } from '../idioma/idioma.ts'

/** Dos cifras significativas: la exageración se lee y se elige en números redondos. */
const dosCifras = (x: number): number => Number(x.toPrecision(2))

export type { Camara, Elegido } from '../guardado.ts'

type Corte = { eje: Eje | null; fraccion: number; invertir: boolean }
/** What the viewer keeps when «Machining» takes its place, besides the camera: whoever mounts it holds it, and it opens with it. */
export interface RememberedView {
  conjunto: string | null
  corte: Corte
  despiece: number
  sim: {
    id: string
    /** Its presentation, as text: with another one, the new one counts. */
    presentacion: string
    campo: number; deformada: boolean; exageracion: number; verOriginal: boolean; modo: ModoSimulacion; luces: boolean; aristas: boolean
    /** Where the camera goes back to on closing it. */
    camaraAntes: Camara | null
  } | null
}

interface Props {
  datos: EstadoDatos
  elegido: Elegido | null
  alElegir: (e: Elegido | null) => void
  camaraInicial: Camara | null
  alMoverCamara: (c: Camara) => void
  remembered: RefObject<RememberedView | null>
  /** Qué resultado hay abierto en la columna derecha (para la cabecera), o null. */
  resultadoAbierto: string | null
  /** Solo si la app se lanzó para pruebas: deja `window.__talosPruebas` para inspeccionar el visor. */
  pruebas: boolean
  alReintentar: () => void
  /**
   * La simulación abierta con sus datos ya bajados y comprobados (§9), o null. `s` es la de la lista de ahora (título,
   * escala), `colocacion`, la de su pieza en el conjunto de ahora, y `apoyos`, los de ahora (si no, los de `carga`).
   */
  simulacion?: { s: Simulacion; carga: Extract<CargaSimulacion, { estado: 'lista' }>; colocacion: Colocacion | null; apoyos?: Uint8Array[] | null } | null
  alCerrarSimulacion?: () => void
  /** Si la simulación abierta deja cambiar su fuerza sin recalcular (F1): su rango, la fuerza de ahora y cómo cambiarla. */
  fuerza?: { r: Reescalable; valor: number; alCambiar: (f: number) => void } | null
}

declare global {
  interface Window {
    /** Inspección de solo lectura del visor, para las pruebas y las medidas. Solo existe si la app se lanzó para pruebas. */
    __talosPruebas?: {
      visor: Visor
      /** Date.now() de la primera imagen con piezas, y la versión de datos que se dibujó la última vez. */
      primeraImagen: number | null
      msPonerYDibujar?: number
      versionDibujada: number
      dibujable: Dibujable | null
      /** Las imágenes descodificadas de la simulación abierta (para comprobar que se sueltan al cerrarla). */
      imagenesSim?: ImageBitmap[]
    }
  }
}

export { miles }
export const NOMBRE_TIPO = new Map<TipoCuerpo, ClaveSimple>([['pieza', 'visor.tipo.pieza'], ['componente', 'visor.tipo.componente'], ['tornillo', 'visor.tipo.tornillo']])

export function textoReintento(d: EstadoDatos): string {
  if (d.reintentoEn === null) return ''
  return t('visor.reintento', { hora: hora(d.reintentoEn), intento: d.reintentos + 1 })
}

const VISTAS: [Vista, ClaveSimple][] = [['frente', 'visor.vista.frente'], ['lado', 'visor.vista.lado'], ['planta', 'visor.vista.planta'], ['iso', 'visor.vista.iso']]

export function PanelVisor({ datos, elegido, alElegir, camaraInicial, alMoverCamara, remembered, resultadoAbierto, pruebas, alReintentar, simulacion = null, alCerrarSimulacion = () => {}, fuerza = null }: Props): ReactElement {
  const host = useRef<HTMLDivElement>(null)
  const visor = useRef<Visor | null>(null)
  /** How it was left, if it is of this assembly. Only counts on opening. */
  const [before] = useState(() => (remembered.current?.conjunto === datos.conjuntoId ? remembered.current : null))
  const [opened, setOpened] = useState(false)
  const [corte, setCorte] = useState<Corte>(before?.corte ?? { eje: null, fraccion: 0.5, invertir: false })
  const [despiece, setDespiece] = useState(before?.despiece ?? 0)
  // En pantallas anchas la lista cabe al lado de la pieza; en las demás empieza plegada para no taparla.
  const [listaAbierta, setListaAbierta] = useState(() => window.innerWidth >= 2200)
  const [tornillosAbiertos, setTornillosAbiertos] = useState(false)
  /** Cuerpos que el visor no pudo poner (geometría que three.js no acepta…), con el porqué. */
  const [fallidos, setFallidos] = useState<SinDibujo[]>([])
  const alElegirRef = useRef(alElegir)
  alElegirRef.current = alElegir
  const alMoverRef = useRef(alMoverCamara)
  alMoverRef.current = alMoverCamara
  const camaraInicialRef = useRef(camaraInicial)

  // Al cambiar de conjunto se olvidan el corte, el despiece y lo que no se pudo poner del anterior. El visor (y su
  // contexto WebGL) se queda: crear y destruir uno por conjunto bloqueaba la ventana segundos (sonda zz_diez_mil).
  const conjuntoVisto = useRef(datos.conjuntoId)
  useEffect(() => {
    const antes = conjuntoVisto.current
    if (antes === datos.conjuntoId) return
    conjuntoVisto.current = datos.conjuntoId
    if (antes === null) return
    setCorte({ eje: null, fraccion: 0.5, invertir: false })
    setDespiece(0)
    setTornillosAbiertos(false)
    setFallidos([])
    camaraInicialRef.current = null
  }, [datos.conjuntoId])

  const dibujable = useMemo(
    () => (datos.conjunto ? construirDibujable(datos.conjunto, datos.mallas, datos.erroresMalla) : null),
    // Solo se rehace cuando llega una carga nueva entera.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [datos.version],
  )
  const montaje = datos.conjunto?.conjunto.montaje
  const sinDespiece = datos.conjunto ? motivoSinDespiece(montaje) : t('visor.sinConjunto')

  useEffect(() => {
    const v = new Visor(host.current!)
    visor.current = v
    setOpened(true)
    if (pruebas) window.__talosPruebas = { visor: v, primeraImagen: null, versionDibujada: 0, dibujable: null }
    const quitar = v.alElegir((id, tipo) => alElegirRef.current(id && tipo ? { id, tipo } : null))
    let espera = 0
    const quitarDibujo = v.alDibujar(() => {
      if (espera) return
      espera = window.setTimeout(() => {
        espera = 0
        alMoverRef.current(v.camaraActual())
      }, 400)
    })
    return () => {
      quitar()
      quitarDibujo()
      // Moved just now and still to be told: it is not lost.
      if (espera) alMoverRef.current(v.camaraActual())
      clearTimeout(espera)
      v.destruir()
      visor.current = null
      if (pruebas) delete window.__talosPruebas
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const v = visor.current
    if (!v) return
    const p = window.__talosPruebas
    if (p) p.dibujable = dibujable
    if (!dibujable || dibujable.lista.length === 0) {
      v.vaciarConjunto()
      setFallidos([])
    } else {
      const t0 = performance.now()
      const malos = v.ponerConjunto(dibujable.entrada)
      setFallidos(malos.map((m) => ({ nombre: m.id, tipo: m.tipo, motivo: t('visor.noLoPudoPoner', { motivo: m.motivo }) })))
      if (camaraInicialRef.current) {
        v.ponerCamara(camaraInicialRef.current)
        camaraInicialRef.current = null
      }
      if (!motivoSinDespiece(montaje)) v.ponerDesplazamientos(desplazamientos(montaje as PasoMontaje[], despiece))
      v.ponerCorte(corte.eje ? { eje: corte.eje, fraccion: corte.fraccion, invertir: corte.invertir } : null)
      v.elegir(elegido?.id ?? null)
      v.dibujarYa()
      if (p) p.msPonerYDibujar = Math.round(performance.now() - t0)
      // La primera imagen está en pantalla cuando el navegador va a por el cuadro siguiente.
      if (p && p.primeraImagen === null && dibujable.entrada.piezas.length > 0) {
        requestAnimationFrame(() => {
          if (p.primeraImagen === null) p.primeraImagen = Date.now()
        })
      }
    }
    if (p) p.versionDibujada = datos.version
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dibujable])

  useEffect(() => {
    visor.current?.elegir(elegido?.id ?? null)
  }, [elegido])

  // Simulación (§9): con malla, en el visor en lugar de su pieza; solo con imágenes, la imagen en lugar del visor.
  const armada = simulacion?.carga.armada ?? null
  const simEnVisor = simulacion && armada ? simulacion : null
  const simImagen = simulacion && !armada ? simulacion : null
  // Cómo se enseña viaja con la simulación (D-087): si cambia con ella abierta, manda lo nuevo, como al abrirla.
  const presentacionSim = simEnVisor ? JSON.stringify(simEnVisor.s.presentacion ?? null) : null
  /** How the same simulation was being seen, until it is open again. */
  const simBefore = useRef(before?.sim && before.sim.id === simEnVisor?.s.id && before.sim.presentacion === presentacionSim ? before.sim : null)
  const camaraAntesDeSim = useRef<Camara | null>(null)
  const [campoSim, setCampoSim] = useState(simBefore.current?.campo ?? 0)
  const [deformada, setDeformada] = useState(simBefore.current?.deformada ?? false)
  const [exageracion, setExageracion] = useState(simBefore.current?.exageracion ?? 1)
  const [verOriginal, setVerOriginal] = useState(simBefore.current?.verOriginal ?? false)
  const [valorAqui, setValorAqui] = useState<number | null>(null)
  // Cómo se ve (§9.8): la pieza sola o en el conjunto, con o sin luces, con o sin aristas.
  const [modoSim, setModoSim] = useState<ModoSimulacion>(simBefore.current?.modo ?? 'conjunto')
  const [lucesSim, setLucesSim] = useState(simBefore.current?.luces ?? false)
  const [aristasSim, setAristasSim] = useState(simBefore.current?.aristas ?? false)
  const presentacionAbierta = useRef<string | null>(null)
  useEffect(() => {
    const v = visor.current
    if (!v) return
    if (!simEnVisor || !armada) {
      v.cerrarSimulacion()
      return
    }
    if (v.simulacionAbierta()?.id === simEnVisor.s.id && presentacionAbierta.current !== presentacionSim) v.cerrarSimulacion()
    presentacionAbierta.current = presentacionSim
    const again = simBefore.current
    simBefore.current = null
    if (again?.camaraAntes) v.ponerCamara(again.camaraAntes)
    if (!v.simulacionAbierta()) camaraAntesDeSim.current = v.camaraActual()
    // El visor abre como la enseñó quien simuló (o como se estaba viendo, si es la misma con datos nuevos) y la
    // página se pone con lo que él dice.
    const st = v.abrirSimulacion({
      id: simEnVisor.s.id, pieza: simEnVisor.s.pieza, sistema: simEnVisor.s.malla!.sistema, colocacion: simEnVisor.colocacion, armada,
      presentacion: simEnVisor.s.presentacion, cargas: simEnVisor.s.cargas, apoyos: simEnVisor.apoyos ?? undefined,
    })
    // Coming back to it, the page already has how it was being seen: the effects below put it in the viewer.
    if (again) return
    setCampoSim(st.campo)
    setDeformada(st.exageracion !== null)
    setExageracion(st.exageracion ?? armada.exageracion ?? 1)
    setVerOriginal(st.verOriginal)
    setModoSim(st.modo)
    setLucesSim(st.luces)
    setAristasSim(st.aristas)
    setValorAqui(null)
    // Solo con datos nuevos o con otra presentación; lo demás de la lista se pone al día abajo sin volver a abrirla.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [simEnVisor?.carga, armada, presentacionSim])
  useEffect(() => { visor.current?.ponerColocacionSimulacion(simEnVisor?.colocacion ?? null) }, [simEnVisor?.colocacion])
  // Cargas y apoyos nuevos con la simulación abierta: se repintan sin cerrarla ni tocar la cámara (segunda revisión, H1).
  useEffect(() => { if (simEnVisor) visor.current?.ponerCargasSimulacion(simEnVisor.s.cargas) }, [simEnVisor?.s.cargas])
  useEffect(() => { if (simEnVisor?.apoyos) visor.current?.ponerApoyosSimulacion(simEnVisor.apoyos) }, [simEnVisor?.apoyos])
  // La fuerza (F1): k = F′/F al visor (campo, deformada, valor de la flecha y bajo el ratón), también al volver a abrirla.
  const fuerzaSim = simEnVisor ? fuerza : null
  const k = fuerzaSim ? factorDeCarga(fuerzaSim.valor, fuerzaSim.r) : 1
  useEffect(() => {
    if (simEnVisor) visor.current?.ponerFactorDeCarga(k)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [k, simEnVisor?.carga, armada, presentacionSim])
  // Lo escrito en su casilla, hasta que se acepta o se deshace (Esc), y por qué no se acepta.
  const [escritoFuerza, setEscritoFuerza] = useState<string | null>(null)
  const [errorFuerza, setErrorFuerza] = useState<string | null>(null)
  useEffect(() => {
    setEscritoFuerza(null)
    setErrorFuerza(null)
  }, [simEnVisor?.s.id])
  const deslizadorFuerza = useRef<HTMLInputElement>(null)
  const elegirFuerza = (f: number) => {
    setEscritoFuerza(null)
    setErrorFuerza(null)
    fuerzaSim?.alCambiar(f)
  }
  /** Lo escrito: si vale, es la fuerza; si no, se dice por qué (y al salir de la casilla vuelve a la de ahora). */
  const aceptarEscrito = (alSalir: boolean) => {
    if (!fuerzaSim || escritoFuerza === null) return
    const r = fuerzaEscrita(escritoFuerza, fuerzaSim.r)
    if (r.error === null) elegirFuerza(r.fuerza)
    else {
      setErrorFuerza(r.error)
      if (alSalir) setEscritoFuerza(null)
    }
  }
  useEffect(() => visor.current?.alValor((x) => setValorAqui(x ? x.valor : null)), [])
  // Los campos como dice la lista de ahora (nombre, unidad, tope), con la escala cotejada con sus datos (I3, I5).
  const camposSim = useMemo(
    () => (simEnVisor && armada
      ? armada.campos.map((c, i) => {
        const campo = simEnVisor.s.campos[i] ?? c.campo
        return { c: { ...c, campo }, e: escalaCotejada(campo, c.medido) }
      })
      : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [simEnVisor?.s, armada],
  )
  useEffect(() => { visor.current?.ponerCampoSimulacion(campoSim, camposSim[campoSim]?.e) }, [campoSim, camposSim])
  useEffect(() => {
    if (simEnVisor) visor.current?.ponerDeformada(deformada ? exageracion : null, verOriginal)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deformada, exageracion, verOriginal])
  useEffect(() => { visor.current?.ponerModoSimulacion(modoSim) }, [modoSim])
  // Qué es cada dibujo, los supuestos y lo que no cubre: cerrados al abrir una simulación, los abre su botón de la
  // barra; lo que se elija se queda mientras dure la ventana (otra simulación no los reabre ni los cierra).
  const [supuestosAbiertos, setSupuestosAbiertos] = useState(false)
  const idSupuestos = useId()
  // Los de la fuerza (F1), sacados de este y no de `useId` (que cuenta en toda la página): sin la clave, los id de la
  // página son los de antes.
  const idNoCubreFuerza = `${idSupuestos}fuerza-no-cubre`
  const idErrorFuerza = `${idSupuestos}fuerza-error`
  const botonSupuestos = useRef<HTMLButtonElement>(null)
  // Esc, con ellos abiertos, los cierra y no cierra la simulación: aquí, en `document`, llega antes que a `window`
  // (donde la cierra App); la hoja de ajustes lo coge antes que los dos.
  const conSupuestos = !!simEnVisor && supuestosAbiertos
  useEffect(() => {
    if (!conSupuestos) return
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      if (document.getElementById(idSupuestos)?.contains(document.activeElement)) botonSupuestos.current?.focus()
      setSupuestosAbiertos(false)
    }
    document.addEventListener('keydown', tecla)
    return () => document.removeEventListener('keydown', tecla)
  }, [conSupuestos, idSupuestos])
  // Con la pieza sola, se encuadra en lo que dejan libre el título (arriba) y las herramientas y supuestos (abajo).
  const lienzoSim = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const caja = lienzoSim.current
    const v = visor.current
    if (!caja || !v) return
    const medir = () => {
      const r = caja.getBoundingClientRect()
      const titulo = caja.querySelector('[data-titulo-en-visor]')?.getBoundingClientRect()
      const abajo = caja.querySelector('.sim-abajo')?.getBoundingClientRect()
      // La escala, arriba a la derecha: las vistas fijas y «Encuadrar todo» no dejan nada debajo (segunda revisión, H6).
      const escala = caja.querySelector('.escala-sim')?.getBoundingClientRect()
      v.ponerMarco(titulo ? titulo.bottom - r.top + 8 : 0, abajo ? r.bottom - abajo.top + 8 : 0,
        escala ? { izquierda: escala.left - r.left - 8, abajo: escala.bottom - r.top + 8 } : null)
    }
    medir()
    const o = new ResizeObserver(medir)
    o.observe(caja)
    for (const el of caja.querySelectorAll('[data-titulo-en-visor], .sim-abajo, .escala-sim')) o.observe(el)
    return () => o.disconnect()
  }, [opened, simulacion, modoSim, deformada, verOriginal, campoSim])
  useEffect(() => { visor.current?.ponerLucesSimulacion(lucesSim) }, [lucesSim])
  useEffect(() => { visor.current?.ponerAristasSimulacion(aristasSim) }, [aristasSim])
  // El deslizador llega al doble del factor de quien simuló (si lo hay) y a cuatro veces el de serie, y baja hasta su
  // factor si es menor que la centésima parte de eso (con factor 1, el 1: segunda revisión, H5).
  const factorPr = simEnVisor?.s.presentacion?.deformada?.factor ?? 0
  const maxExageracion = armada?.exageracion ? Math.max(armada.exageracion * 4, factorPr * 2) : 1
  const minExageracion = Math.min(maxExageracion / 100, factorPr > 0 ? factorPr : Infinity)

  useEffect(() => {
    visor.current?.ponerCorte(corte.eje ? { eje: corte.eje, fraccion: corte.fraccion, invertir: corte.invertir } : null)
  }, [corte])

  useEffect(() => {
    const v = visor.current
    if (!v || motivoSinDespiece(montaje)) return
    v.ponerDesplazamientos(desplazamientos(montaje as PasoMontaje[], despiece), despiece > 0)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [despiece])

  // After all that has just been put back, some of which frames on its own: the camera, where it was.
  useEffect(() => {
    if (before && camaraInicial) visor.current?.ponerCamara(camaraInicial)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    remembered.current = {
      conjunto: datos.conjuntoId, corte, despiece,
      sim: simEnVisor && presentacionSim !== null ? {
        id: simEnVisor.s.id, presentacion: presentacionSim, campo: campoSim, deformada, exageracion, verOriginal, modo: modoSim, luces: lucesSim, aristas: aristasSim, camaraAntes: camaraAntesDeSim.current,
      } : null,
    }
  })

  const lista = dibujable?.lista ?? []
  const piezas = lista.filter((x) => x.tipo === 'pieza')
  const comprados = lista.filter((x) => x.tipo === 'componente')
  const tornillos = lista.filter((x) => x.tipo === 'tornillo')
  const fallidosIds = new Set(fallidos.map((f) => f.nombre))
  const sinDibujo = [...(dibujable?.sinDibujo ?? []), ...fallidos]
  const piezasDibujadas = piezas.filter((x) => !fallidosIds.has(x.id))
  const triangulos = dibujable ? dibujable.entrada.piezas.reduce((s, p) => s + p.malla.triangulos, 0) : 0
  // Con la imagen de una simulación delante, las herramientas del visor no harían nada que se viera: apagadas, y cada
  // una dice por qué (revisión E1p, M1). Con la pieza simulada sola (§9.8), se mira (y se corta) ella.
  const sola = !!simEnVisor && modoSim === 'sola'
  const hayVisor = (lista.length > 0 || sola) && !simImagen
  const porSola = sola ? t('visor.porSola') : null
  const porImagen = simImagen ? t('visor.porImagen') : null
  const campoVisto = simEnVisor ? (camposSim[campoSim] ?? null) : null
  // El desplazamiento real máximo del campo de la deformada (medido en sus datos), para el título.
  const campoDef = camposSim.find(({ c }) => c.campo.id === simEnVisor?.s.presentacion?.deformada?.campo)
  const realDeformada = campoDef ? `${cifras(campoDef.e.max * k)} ${campoDef.c.campo.unidad}`.trim() : null
  // Con una simulación abierta, un problema del conjunto se dice en una franja que no la tapa (revisión E1p, B1).
  const claseVacio = simulacion ? 'visor-vacio visor-vacio--franja' : 'visor-vacio'

  const fila = (x: ElementoLista): ReactElement => (
    <button
      key={`${x.tipo}:${x.id}`}
      type="button"
      className="fila"
      aria-current={elegido?.id === x.id}
      data-cuerpo={x.id}
      data-hace="elegir-cuerpo"
      hidden={fallidosIds.has(x.id)}
      title={x.detalle}
      onClick={() => alElegir(elegido?.id === x.id ? null : { id: x.id, tipo: x.tipo })}
    >
      <span className="fila__guia"><span className={`muestra muestra--${x.tipo}`} /></span>
      <span className="fila__texto">{x.nombre}</span>
      {x.tipo === 'pieza' && <span className="fila__meta">{x.detalle.split(' · ')[0]}</span>}
      {x.tipo === 'tornillo' && <span className="fila__meta">{x.detalle.split(' · ')[0]}</span>}
    </button>
  )

  let mensajeVacio: ReactElement | null = null
  if (datos.servicio === 'conectado' && datos.proyecto && datos.proyecto.conjuntos.length === 0) {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="proyecto_sin_conjuntos">
        <strong>{t('visor.vacio.sinConjuntos')}</strong>
        <span>{t('visor.vacio.sinConjuntos.texto1')}<span className="codigo-linea">.json</span>{t('visor.vacio.sinConjuntos.texto2')}<span className="codigo-linea">"formato": "talos-conjunto/1"</span>{t('visor.vacio.sinConjuntos.texto3')}</span>
      </div>
    )
  } else if (datos.conjunto && datos.conjunto.piezas.length === 0 && lista.length === 0 && sinDibujo.length === 0) {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="conjunto_sin_piezas">
        <strong>{t('visor.vacio.sinPiezas')}</strong>
        <span>{t('visor.vacio.sinPiezas.texto1')}<span className="codigo-linea">{datos.conjunto.ruta}</span>{t('visor.vacio.sinPiezas.texto2')}</span>
      </div>
    )
  } else if (datos.conjunto && lista.length === 0) {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="nada_que_dibujar">
        <strong>{t('visor.vacio.nada')}</strong>
        <span>{t('visor.vacio.nada.texto')}</span>
      </div>
    )
  } else if (!datos.conjunto && datos.servicio === 'caido') {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="sin_conexion" role="alert">
        <strong>{t('visor.vacio.sinConexion')}</strong>
        <span>{datos.problema ?? ''} {textoReintento(datos)}</span>
        <button type="button" className="boton" onClick={alReintentar} data-hace="reintentar">{t('visor.reintentarAhora')}</button>
      </div>
    )
  } else if (!datos.conjunto && datos.servicio === 'clave_rechazada') {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="clave_rechazada" role="alert">
        <strong>{t('visor.vacio.clave')}</strong>
        <span>{t('visor.vacio.clave.texto')}</span>
      </div>
    )
  } else if (!datos.conjunto && datos.errorConjunto) {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="error_conjunto" role="alert">
        <strong>{t('visor.vacio.errorConjunto', { conjunto: datos.conjuntoId ?? '' })}</strong>
        <span className="dice">{datos.errorConjunto}</span>
        <span>{datos.reintentoEn !== null ? textoReintento(datos) : t('visor.vacio.sePide')}</span>
        <button type="button" className="boton" onClick={alReintentar} data-hace="reintentar">{t('visor.reintentarAhora')}</button>
      </div>
    )
  } else if (!datos.conjunto && datos.falloCarga) {
    mensajeVacio = (
      <div className={claseVacio} data-vacio="fallo_carga" role="alert">
        <strong>{t('visor.vacio.falloCarga')}</strong>
        <span className="dice">{datos.problema}</span>
        <span>{textoReintento(datos)}</span>
        <button type="button" className="boton" onClick={alReintentar} data-hace="reintentar">{t('visor.reintentarAhora')}</button>
      </div>
    )
  } else if (!datos.conjunto && datos.conjuntoId && (datos.servicio === 'conectando' || datos.cargando)) {
    mensajeVacio = <div className={claseVacio} data-vacio="cargando"><span>{t('visor.abriendo', { conjunto: datos.conjuntoId })}</span></div>
  } else if (!datos.conjunto && (datos.servicio === 'conectando' || datos.cargando)) {
    mensajeVacio = <div className={claseVacio} data-vacio="cargando"><span>{t('visor.abriendoProyecto')}</span></div>
  }

  const motivoCorto = sinDespiece ? (montaje === undefined || montaje === null || !Array.isArray(montaje) || montaje.length === 0 ? t('visor.sinMontaje') : t('visor.montajeNoValido')) : null

  return (
    <section className="visor" aria-label={t('visor.titulo')}>
      <header className="visor__cabecera">
        <span className="visor__titulo">
          {simulacion ? (
            <span className="visor__titulo-sim" data-titulo-simulacion>
              {/* Si no cabe se recorta el título, no la marca. */}
              <span>{simulacion.s.pieza && <><b>{simulacion.s.pieza}</b> · </>}{simulacion.s.titulo} <span className="texto-3">· {nombreDeTipo(simulacion.s.tipo)} ·</span></span>{' '}
              <MarcaSimulacion s={simulacion.s} />
            </span>
          ) : elegido ? (
            <span data-titulo-elegido>{t(NOMBRE_TIPO.get(elegido.tipo)!)} <b>{elegido.id}</b></span>
          ) : (
            <span>{datos.conjunto ? t('visor.conjuntoEntero') : ''}</span>
          )}
          {resultadoAbierto && <span className="texto-3" data-titulo-resultado>{t('visor.resultado', { resultado: resultadoAbierto })}</span>}
        </span>
        {/* Con la fuerza cambiada (F1), siempre a la vista: fuera del título, que se recorta si no cabe. */}
        {fuerzaSim && k !== 1 && <span className="insignia insignia--mirar" data-marca-reescalado>{marcaDeReescalado(fuerzaSim.r)}</span>}
        {simEnVisor && (
          <button type="button" className="boton boton--fantasma boton--peq" data-hace="cerrar-simulacion" title={t('visor.volverConjunto.titulo')} onClick={alCerrarSimulacion}>
            <IconoVolver className="icono--peq" />{t('visor.volverConjunto')}
          </button>
        )}
        <span className="pestanas" role="tablist" aria-label={t('visor.centro')}>
          <button type="button" role="tab" className="pestana" aria-selected="true" data-hace="vista-3d"><IconoCubo />3D</button>
          <Luego hara={HARA.codigo} lado="izquierda">
            {(id) => (
              <button type="button" role="tab" className="pestana" aria-selected="false" disabled aria-disabled="true" aria-describedby={id}>
                <IconoCodigo />{t('visor.codigo')}
              </button>
            )}
          </Luego>
        </span>
      </header>

      <div className="visor__lienzo" ref={lienzoSim}>
        <div ref={host} className="visor-host" data-version-dibujada={datos.version} />
        {mensajeVacio}

        {datos.conjunto && !sola && (lista.length > 0 || sinDibujo.length > 0) && (
          <div className="flotante lista-cuerpos" aria-label={t('visor.piezasDelConjunto')}>
            <button type="button" className="lista-cuerpos__cabecera" aria-expanded={listaAbierta} data-hace="desplegar-piezas" onClick={() => setListaAbierta(!listaAbierta)}>
              <span className="rotulo">{t('visor.piezas')}<span className="rotulo__cuenta">{piezasDibujadas.length + sinDibujo.filter((s) => s.tipo === 'pieza').length}</span></span>
              {sinDibujo.length > 0 && (
                <span className="lista-cuerpos__aviso" data-sin-dibujar-cuenta={sinDibujo.length}>{t('visor.sinDibujarCuenta', { n: sinDibujo.length })}</span>
              )}
              <IconoDerecha />
            </button>
            {listaAbierta && (
              <div className="lista-cuerpos__cuerpo">
                <div className="lista">{piezas.map(fila)}</div>
                {comprados.length > 0 && (
                  <>
                    <div className="rotulo-gris">{t('visor.comprados')} <span className="rotulo-gris__cuenta">{comprados.length}</span></div>
                    <div className="lista">{comprados.map(fila)}</div>
                  </>
                )}
                {tornillos.length > 0 && (
                  <>
                    <button type="button" className="rotulo-gris rotulo-gris--boton" aria-expanded={tornillosAbiertos} data-hace="desplegar-tornillos" onClick={() => setTornillosAbiertos(!tornillosAbiertos)}>
                      {t('visor.tornillos')} <span className="rotulo-gris__cuenta">{tornillos.length}</span><IconoDerecha />
                    </button>
                    {tornillosAbiertos && <div className="lista">{tornillos.map(fila)}</div>}
                  </>
                )}
                {sinDibujo.length > 0 && (
                  <>
                    <div className="rotulo-gris">{t('visor.sinDibujar')} <span className="rotulo-gris__cuenta">{sinDibujo.length}</span></div>
                    {sinDibujo.map((s, i) => (
                      <div key={`${s.tipo}:${s.nombre}:${i}`} className="sin-malla" data-sin-malla={s.nombre}>
                        <span className="sin-malla__nombre"><span className="muestra muestra--vacia" />{s.nombre}</span>
                        <span className="sin-malla__motivo">{s.motivo}</span>
                      </div>
                    ))}
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {campoVisto && (
          <EscalaSimulacion
            c={campoVisto.c} e={campoVisto.e} valor={valorAqui} k={k}
            reescalado={fuerzaSim && k !== 1 ? reescaladoEnLaEscala(fuerzaSim.r, fuerzaSim.valor) : null}
          />
        )}
        {sola && campoVisto && (
          <TituloEnVisor
            s={simEnVisor.s} campo={campoVisto.c.campo} exageracion={deformada ? exageracion : null} real={realDeformada} contorno={deformada && verOriginal}
          />
        )}
        {simImagen && <ImagenSimulacion s={simImagen.s} imagenes={simImagen.carga.imagenes} alVolver={alCerrarSimulacion} />}
        {simEnVisor && armada && (
          <div className="sim-abajo">
            <div className="flotante visor-herramientas visor-sim" role="group" aria-label={t('visor.simulacion')}>
              {camposSim.length > 1 && (
                <span className="grupo-herr" role="group" aria-label={t('visor.campo')}>
                  <span className="etiqueta-herr">{t('visor.campo')}</span>
                  <span className="segmentado">
                    {camposSim.map(({ c }, i) => (
                      <button key={c.campo.id} type="button" className="segmentado__opcion" aria-pressed={i === campoSim} data-hace="campo-de-simulacion" onClick={() => setCampoSim(i)}>
                        {c.campo.nombre}{c.campo.unidad ? ` · ${c.campo.unidad}` : ''}
                      </button>
                    ))}
                  </span>
                </span>
              )}
              {armada.desplazamientos && armada.exageracion !== null && (
                <>
                  <span className="separador-herr" />
                  <span className="grupo-herr" role="group" aria-label={t('visor.deformada')}>
                    <span className="segmentado">
                      <button type="button" className="segmentado__opcion" aria-pressed={deformada} data-hace="deformada" onClick={() => setDeformada(!deformada)}>{t('visor.deformada')}</button>
                    </span>
                    <input
                      className="deslizador" type="range" min={minExageracion} max={maxExageracion} step="any" value={exageracion}
                      disabled={!deformada} title={deformada ? undefined : t('visor.enciendeDeformada')} data-hace="exageracion"
                      aria-label={t('visor.exageracion')} onChange={(ev) => setExageracion(dosCifras(Number(ev.target.value)))}
                    />
                    <span className="nota-herr" data-exageracion>×{cifras(exageracion, 2)}</span>
                    <span className="segmentado">
                      <button
                        type="button" className="segmentado__opcion" aria-pressed={verOriginal} disabled={!deformada}
                        title={deformada ? undefined : t('visor.enciendeDeformada')} data-hace="contorno-sin-deformar" onClick={() => setVerOriginal(!verOriginal)}
                      >
                        {t('visor.sinDeformar')}
                      </button>
                    </span>
                  </span>
                </>
              )}
              {fuerzaSim && (
                <>
                  <span className="separador-herr" />
                  <span className="grupo-herr grupo-fuerza" role="group" aria-label={t('visor.fuerza')} data-fuerza>
                    <span className="etiqueta-herr">{t('visor.fuerza')}</span>
                    <input
                      ref={deslizadorFuerza} className="deslizador" type="range" min={fuerzaSim.r.min} max={fuerzaSim.r.max} step="any" value={fuerzaSim.valor}
                      data-hace="fuerza" aria-label={t('visor.fuerza')} aria-valuetext={textoDeFuerza(fuerzaSim.valor, fuerzaSim.r.unidad)} aria-describedby={idNoCubreFuerza}
                      onChange={(ev) => elegirFuerza(fuerzaDelDeslizador(Number(ev.target.value), fuerzaSim.r))}
                    />
                    <input
                      className="casilla-herr" type="text" inputMode="decimal" autoComplete="off" spellCheck={false} data-hace="fuerza-escrita"
                      aria-label={fuerzaSim.r.unidad ? t('visor.fuerzaEn', { unidad: fuerzaSim.r.unidad }) : t('visor.fuerza')} aria-invalid={errorFuerza !== null}
                      aria-describedby={errorFuerza !== null ? `${idNoCubreFuerza} ${idErrorFuerza}` : idNoCubreFuerza}
                      value={escritoFuerza ?? cifras(fuerzaSim.valor)}
                      onChange={(ev) => {
                        setEscritoFuerza(ev.target.value)
                        setErrorFuerza(null)
                      }}
                      onKeyDown={(ev) => {
                        if (ev.key === 'Enter') aceptarEscrito(false)
                        else if (ev.key === 'Escape' && (escritoFuerza !== null || errorFuerza !== null)) {
                          // Deshace lo escrito; la simulación no se cierra (eso, con la casilla limpia).
                          ev.stopPropagation()
                          setEscritoFuerza(null)
                          setErrorFuerza(null)
                        }
                      }}
                      onBlur={() => aceptarEscrito(true)}
                    />
                    <span className="nota-herr" data-fuerza-unidad>{fuerzaSim.r.unidad}</span>
                    <button
                      type="button" className="boton boton--fantasma boton--peq" data-hace="fuerza-como-se-simulo" disabled={k === 1}
                      title={k === 1
                        ? t('visor.yaEsta', { fuerza: textoDeFuerza(fuerzaSim.r.fuerza, fuerzaSim.r.unidad) })
                        : t('visor.volverA', { fuerza: textoDeFuerza(fuerzaSim.r.fuerza, fuerzaSim.r.unidad) })}
                      onClick={() => {
                        elegirFuerza(fuerzaSim.r.fuerza)
                        deslizadorFuerza.current?.focus()
                      }}
                    >
                      {t('visor.comoSeSimulo')}
                    </button>
                    <span className="globo-herr" role="tooltip" id={idNoCubreFuerza} data-fuerza-no-cubre>{textoNoCubreReescalado()}</span>
                    {errorFuerza !== null && <span className="nota-herr estado--mirar" role="alert" id={idErrorFuerza} data-fuerza-error>{errorFuerza}</span>}
                  </span>
                </>
              )}
              {armada.motivoSinDeformada && <span className="nota-herr" data-sin-deformada>{armada.motivoSinDeformada}</span>}
              {simEnVisor.s.presentacion ? (
                <>
                  <span className="separador-herr" />
                  <span className="grupo-herr" role="group" aria-label={t('visor.comoSeVe')}>
                    <span className="segmentado">
                      <button
                        type="button" className="segmentado__opcion" aria-pressed={modoSim === 'conjunto'} data-hace="ver-en-el-conjunto"
                        title={t('visor.enConjunto.titulo')} onClick={() => setModoSim(modoSim === 'conjunto' ? 'sola' : 'conjunto')}
                      >
                        {t('visor.enConjunto')}
                      </button>
                      <button
                        type="button" className="segmentado__opcion" aria-pressed={!lucesSim} data-hace="color-exacto"
                        title={t('visor.colorExacto.titulo')} onClick={() => setLucesSim(!lucesSim)}
                      >
                        {t('visor.colorExacto')}
                      </button>
                      <button type="button" className="segmentado__opcion" aria-pressed={aristasSim} data-hace="aristas-de-la-malla" onClick={() => setAristasSim(!aristasSim)}>
                        {t('visor.aristas')}
                      </button>
                    </span>
                    <button
                      type="button" className="boton boton--fantasma boton--peq" data-hace="vista-de-la-simulacion"
                      title={t('visor.vistaSim.titulo')} onClick={() => { setModoSim('sola'); visor.current?.vistaDeSimulacion() }}
                    >
                      {t('visor.vistaSim')}
                    </button>
                  </span>
                </>
              ) : (
                <span className="nota-herr" data-sin-presentacion>{t('visor.sinPresentacion')}</span>
              )}
              <span className="separador-herr" />
              <button
                ref={botonSupuestos} type="button" className="boton boton--fantasma boton--peq boton-supuestos" aria-expanded={supuestosAbiertos}
                aria-controls={idSupuestos} data-hace="ver-supuestos" onClick={() => setSupuestosAbiertos(!supuestosAbiertos)}
                title={supuestosAbiertos ? t('visor.supuestos.cerrar') : t('visor.supuestos.abrir')}
              >
                <IconoDerecha className="icono--peq" />{cuentaDeSupuestos(simEnVisor.s)}
              </button>
              <span className="nota-herr">{sola ? t('visor.sola') : t('visor.atenuado')}</span>
            </div>
            <BandaSimulacion
              s={simEnVisor.s} leyenda={{ contorno: deformada && verOriginal }} id={idSupuestos} abierta={supuestosAbiertos}
              original={fuerzaSim && k !== 1 ? lineaDelCalculoOriginal(fuerzaSim.r) : null}
            />
          </div>
        )}

        {lista.length > 0 && !simImagen && !simEnVisor && (
          <div className="visor-leyenda">
            <span><span className="muestra muestra--pieza" />{t('visor.leyenda.pieza')}</span>
            {comprados.length > 0 && <span><span className="muestra muestra--componente" />{t('visor.leyenda.comprado')}</span>}
            {tornillos.length > 0 && <span><span className="muestra muestra--tornillo" />{t('visor.leyenda.tornillo')}</span>}
            {(comprados.length > 0 || tornillos.length > 0) && <span>{t('visor.leyenda.simplificada')}</span>}
            <span data-triangulos={triangulos}>{t('visor.leyenda.triangulos', { n: miles(triangulos) })}</span>
          </div>
        )}

      </div>

      <footer className="visor__pie visor-herramientas" aria-label={t('visor.herramientas')} data-apagadas={hayVisor ? undefined : ""}>
        <span className="grupo-herr" role="group" aria-label={t('visor.vistas')}>
          <span className="segmentado">
            {VISTAS.map(([v, nombre]) => (
              <button key={v} type="button" className="segmentado__opcion" disabled={!hayVisor} title={porImagen ?? undefined} data-hace="vista" onClick={() => visor.current?.vista(v)}>{t(nombre)}</button>
            ))}
          </span>
          <button type="button" className="boton-icono" title={porImagen ?? t('visor.encuadrar')} aria-label={t('visor.encuadrar')} disabled={!hayVisor} data-hace="encuadrar" onClick={() => visor.current?.encuadrar()}>
            <IconoEncuadrar />
          </button>
        </span>
        <span className="separador-herr" />
        <span className="grupo-herr" role="group" aria-label={t('visor.corte')}>
          <IconoCorte />
          <span className="etiqueta-herr">{t('visor.corte')}</span>
          <span className="segmentado">
            {(['x', 'y', 'z'] as Eje[]).map((e) => (
              <button
                key={e}
                type="button"
                className="segmentado__opcion"
                aria-pressed={corte.eje === e}
                aria-label={t('visor.cortarCon', { eje: e.toUpperCase() })}
                title={porImagen ?? undefined}
                disabled={!hayVisor}
                data-hace="eje-de-corte"
                onClick={() => setCorte({ ...corte, eje: corte.eje === e ? null : e })}
              >
                {e.toUpperCase()}
              </button>
            ))}
          </span>
          <input
            className="deslizador"
            type="range" min={0} max={1} step={0.005}
            value={corte.fraccion}
            disabled={!hayVisor || !corte.eje}
            title={porImagen ?? (corte.eje ? undefined : t('visor.eligeEje'))}
            data-hace="posicion-del-corte"
            aria-label={t('visor.posicionCorte')}
            onChange={(ev) => setCorte({ ...corte, fraccion: Number(ev.target.value) })}
          />
          <button type="button" className="boton-icono" aria-pressed={corte.invertir} title={porImagen ?? (corte.eje ? t('visor.quitarOtroLado') : t('visor.eligeEje'))} aria-label={t('visor.quitarOtroLado.aria')} disabled={!hayVisor || !corte.eje} data-hace="invertir-corte" onClick={() => setCorte({ ...corte, invertir: !corte.invertir })}>
            <IconoInvertir />
          </button>
        </span>
        <span className="separador-herr" />
        <span className="grupo-herr" role="group" aria-label={t('visor.despiece')} title={sinDespiece ?? t('visor.despiece.titulo')}>
          <IconoDespiece />
          <span className="etiqueta-herr">{t('visor.despiece')}</span>
          <input
            className="deslizador"
            type="range" min={0} max={1} step={0.005}
            value={sinDespiece ? 0 : despiece}
            disabled={!hayVisor || sinDespiece !== null || sola}
            title={porImagen ?? porSola ?? undefined}
            data-hace="despiece"
            aria-label={t('visor.despiece')}
            onChange={(ev) => setDespiece(Number(ev.target.value))}
          />
          {motivoCorto && hayVisor && <span className="nota-herr" data-motivo-despiece={sinDespiece}>{motivoCorto}</span>}
        </span>
      </footer>
    </section>
  )
}
