import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactElement } from 'react'
import { flushSync } from 'react-dom'
import type { ReciboEntero, ReciboResumen } from './api/tipos.ts'
import { ErrorServicio } from './api/cliente.ts'
import type { Arranque } from './conexion.ts'
import { esPasajero, esperaParcial, type Datos, type EstadoDatos } from './datos.ts'
import { guardar, type Camara, type Elegido, type Guardado } from './guardado.ts'
import { CajonResultado } from './componentes/CajonResultado.tsx'
import { ColumnaPruebas, mismoResultado } from './componentes/ColumnaPruebas.tsx'
import type { Agentes } from './agentes.ts'
import { ApartadosAgentes, BarraAgentes, BarraQuienEscribe } from './componentes/ColumnaAgentes.tsx'
import { Limite, type Zona } from './componentes/Limite.tsx'
import { enfocarCaja, MuelleAgentes } from './componentes/MuelleAgentes.tsx'
import { Apagado, HARA, Luego, sinAgentes } from './componentes/Apagado.tsx'
import { useFotos, useRecogerFotos, VentanaFotos } from './componentes/VentanaFotos.tsx'
import { enfocarNota, PanelNotas, useNotas } from './componentes/PanelNotas.tsx'
import { miles, PanelVisor, textoReintento, type RememberedView } from './componentes/PanelVisor.tsx'
import {
  Ficha, IconElectronics, IconMachining, IconoAbajo, IconoAgente, IconoAviso, IconoCarpeta, IconoEncargo, IconoEnviar, IconoFotos, IconoLlave, IconoMas,
  IconoMicro, IconoNotas, IconoPanelDer, IconoPanelIzq, IconoRotulo, IconoServicio,
} from './componentes/iconos.tsx'
import { MachiningPage, useMachining } from './machining/MachiningPage.tsx'
import type { Machining } from './machining/store.ts'
import { ElectronicsPage, useElectronics } from './electronics/ElectronicsPage.tsx'
import { openAssembly as assemblyOf } from './electronics/mechanics.ts'
import type { Electronics } from './electronics/store.ts'
import { whenTurnEnds } from './electronics/turns.ts'
import { ApartadoSimulaciones } from './componentes/ApartadoSimulaciones.tsx'
import { BotonExportar } from './componentes/Exportar.tsx'
import type { CargaSimulacion } from './componentes/Simulaciones.tsx'
import { filasDeSimulaciones, sinGenerador } from './dominio/filas-simulaciones.ts'
import type { Mirando } from './dominio/notas.ts'
import type { Notas } from './notas.ts'
import type { Exportador } from './exportador.ts'
import type { Simulador } from './simulador.ts'
import { claveDeSobre, queNoCoinciden } from './dominio/pruebas.ts'
import { avisoDeReescalado, leerReescalado } from './dominio/reescalado.ts'
import { ErrorSimulacion } from './dominio/simulacion.ts'
import { nombreDePrueba, textoViejo } from './dominio/veredictos.ts'
import { AbrirDesdePantalla, AvisoAjustesBarra, BotonAjustes, HojaAjustes, RecientesDesdePantalla, useHojaAjustes } from './ajustes/HojaAjustes.tsx'
import { ConvertingInBar } from './ajustes/ConvertCopy.tsx'
import icono from '../../brand/talos-icono.jpeg'
import { lista, t, type ClaveSimple } from './idioma/idioma.ts'
import { tituloSinServicio } from './conexion.ts'

declare const __VERSION_VENTANA__: string

declare global {
  interface Window {
    /** Solo en modo pruebas: el nombre de una zona que la prueba quiere hacer caer al pintarse (para probar su límite). */
    __talosRomper?: string | null
  }
}

/** En modo pruebas, hace caer la zona que la prueba pida; fuera de pruebas no hace nada. */
function Romper({ zona, pruebas }: { zona: Zona; pruebas: boolean }): null {
  if (pruebas && window.__talosRomper === zona) throw new Error(`failure caused by the test in ${zona}`)
  return null
}

const NOMBRE_LISTA: Record<'piezas' | 'componentes' | 'uniones', ClaveSimple> = { piezas: 'app.lista.piezas', componentes: 'app.lista.componentes', uniones: 'app.lista.uniones' }

/** «3 piezas», o «piezas: dato que no se entiende» si en el conjunto esa lista no es una lista (N-5: nunca «0»). */
/** As `validar.ts` calls them, which is as they are in the file. */
const IN_THE_FILE = { piezas: 'parts', componentes: 'components', uniones: 'connections' }
function cuenta(raras: string[], cual: 'piezas' | 'componentes' | 'uniones', n: number): ReactElement | string {
  if (!raras.includes(IN_THE_FILE[cual])) return t(`app.cuenta.${cual}`, { n })
  return <span className="estado--mirar" data-cuenta-rara={cual}>{t('app.cuentaRara', { lista: t(NOMBRE_LISTA[cual]) })}</span>
}

interface Columnas {
  izq: boolean
  der: boolean
  alternarIzq: () => void
  alternarDer: () => void
  /** Why the right one cannot be shown or hidden now, or null. */
  sinDer: string | null
}

function BarraTitulo({ d, alElegirConjunto, columnas, exportar, alAbrirAjustes }: { d: EstadoDatos | null; alElegirConjunto: (id: string) => void; columnas: Columnas; exportar: ReactElement; alAbrirAjustes: () => void }): ReactElement {
  const conjuntos = d?.proyecto?.conjuntos ?? []
  const c = d?.conjunto?.conjunto
  const nombreProyecto = d?.proyecto?.nombre ?? d?.salud?.proyecto.nombre ?? (d?.proyecto ? t('app.proyectoSinNombre') : t('app.sinProyecto'))
  const raros = d?.proyecto?.raros ?? []
  // Lo que el conjunto servido trae y no se entiende (N-5): del fichero del conjunto y de la respuesta.
  const rarosConjunto = d?.conjunto ? [...d.conjunto.conjunto.raros.map((x) => t('app.rarosPrefijo', { x })), ...d.conjunto.raros] : []
  const avisosConjunto = d?.conjunto?.avisos ?? []
  return (
    <header className="barra-titulo">
      <div className="zona-izq">
        <span className="barra-titulo__marca"><img src={icono} alt="" />TALOS</span>
        <span className="zona-izq__fin">
          <button type="button" className="boton-icono" aria-pressed={!columnas.izq} aria-label={columnas.izq ? t('app.ocultarIzq') : t('app.ensenarIzq')} title={columnas.izq ? t('app.ocultarIzq') : t('app.ensenarIzq')} onClick={columnas.alternarIzq} data-alternar="izquierda" data-hace="alternar-columna">
            <IconoPanelIzq />
          </button>
        </span>
      </div>
      <nav className="zona-centro" aria-label={t('app.migas')}>
        <span className="miga" title={d?.proyecto?.carpeta ?? ''} data-proyecto>
          <IconoCarpeta />{nombreProyecto}
        </span>
        <span className="miga-barra" aria-hidden="true">/</span>
        <span className="miga-selector">
          <select
            aria-label={t('app.conjunto')} value={d?.conjuntoId ?? ''} disabled={conjuntos.length < 2} data-hace="elegir-conjunto"
            title={conjuntos.length < 2 ? (conjuntos.length === 1 ? t('app.unSoloConjunto') : t('app.ningunConjuntoTitulo')) : undefined}
            onChange={(e) => alElegirConjunto(e.target.value)}
          >
            {conjuntos.length === 0 && <option value="">{t('app.ningunConjunto')}</option>}
            {conjuntos.map((x) => <option key={x.id} value={x.id}>{x.nombre ?? x.id}</option>)}
          </select>
          <IconoAbajo />
        </span>
        {c && (
          <span className="miga-cuenta" data-cuenta>
            {cuenta(c.listasRaras, 'piezas', c.piezas.length)} · {cuenta(c.listasRaras, 'componentes', c.componentes.length)} · {cuenta(c.listasRaras, 'uniones', c.uniones.filter((u) => u.tipo === 'screw').length)}
          </span>
        )}
        {rarosConjunto.length > 0 && (
          <span className="insignia insignia--mirar" title={rarosConjunto.join('\n')} data-conjunto-raros={rarosConjunto.length}>
            <IconoAviso />{t('app.rarosConjunto', { n: rarosConjunto.length })}: {rarosConjunto.join(' · ')}
          </span>
        )}
        {avisosConjunto.length > 0 && (
          <span className="insignia insignia--mirar" title={avisosConjunto.map((a) => `${a.ruta ?? ''}: ${a.texto}`).join('\n')} data-conjunto-avisos={avisosConjunto.length}>
            <IconoAviso />{t('app.avisosConjunto', { n: avisosConjunto.length })}
          </span>
        )}
        {d?.proyecto && d.proyecto.avisos.length > 0 && (
          <span className="insignia insignia--mirar" title={d.proyecto.avisos.map((a) => `${a.ruta ?? ''}: ${a.texto}`).join('\n')} data-avisos={d.proyecto.avisos.length}>
            <IconoAviso />{t('app.ficherosNoLeidos', { n: d.proyecto.avisos.length })}
          </span>
        )}
        {raros.length > 0 && (
          <span className="insignia insignia--mirar" title={raros.join('\n')} data-proyecto-raros={raros.length}>
            <IconoAviso />{t('app.conjuntosRaros', { n: raros.length })}
          </span>
        )}
      </nav>
      <div className="zona-der">
        <span className="pestanas" role="tablist" aria-label={t('app.modo')}>
          <button type="button" role="tab" className="pestana" aria-selected="true" data-hace="modo-normal">{t('app.modo.normal')}</button>
          <Luego hara={HARA.extenso} lado="izquierda">
            {(id) => <button type="button" role="tab" className="pestana" aria-selected="false" disabled aria-disabled="true" aria-describedby={id}>{t('app.modo.extenso')}</button>}
          </Luego>
        </span>
        {exportar}
        <BotonAjustes alAbrir={alAbrirAjustes} />
        {columnas.sinDer !== null ? (
          <Apagado texto={columnas.sinDer} lado="izquierda">
            {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('app.ocultarDer')}><IconoPanelDer /></button>}
          </Apagado>
        ) : <button type="button" className="boton-icono" aria-pressed={!columnas.der} aria-label={columnas.der ? t('app.ocultarDer') : t('app.ensenarDer')} title={columnas.der ? t('app.ocultarDer') : t('app.ensenarDer')} onClick={columnas.alternarDer} data-alternar="derecha" data-hace="alternar-columna">
          <IconoPanelDer />
        </button>}
      </div>
    </header>
  )
}

/** Sin el puente de los agentes: los apartados en su sitio, diciendo qué falla. */
function ApartadosApagados(): ReactElement {
  return (
    <>
      <section className="seccion" data-apartado="agentes" data-sec="agentes">
        <div className="seccion__cabecera"><span className="rotulo"><IconoRotulo /><Ficha Icono={IconoAgente} />{t('app.agentes')}</span></div>
        <p className="parrafo">{t('app.agentes.apagados', { porQue: sinAgentes() })}</p>
      </section>
      <section className="seccion" data-apartado="cuentas" data-sec="cuentas">
        <div className="seccion__cabecera">
          <span className="rotulo"><IconoRotulo /><Ficha Icono={IconoLlave} />{t('app.cuentas')}</span>
          <Apagado texto={t('cuentas.columna.sinLanzador')} lado="izquierda" accion>
            {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('cuentas.columna.anadir')}><IconoMas /></button>}
          </Apagado>
        </div>
        <p className="parrafo">{t('app.cuentas.apagadas')}</p>
      </section>
    </>
  )
}

function CuantasFotos({ agentes }: { agentes: Agentes }): ReactElement | null {
  const n = useFotos(agentes.fotos).fotos.length
  return n > 0 ? <span className="texto-mini texto-3">{n}</span> : null
}

function ColumnaIzquierda({ agentes, notas, alAbrirFotos, alApuntar, machining, electronics, alVolver }: { agentes: Agentes | null; notas: Notas; alAbrirFotos: () => void; alApuntar: () => void; machining: Machining | null; electronics: Electronics | null; /** Leaves «Machining» and «Electronics»: the box of the agents is in the place they take. */ alVolver: () => void }): ReactElement {
  const mecanizado = useMachining(machining)
  const wiring = useElectronics(electronics)
  const cuantas = useNotas(notas).notas.filter((n) => n.texto.trim() !== '').length
  const apagada = (Icono: (p: object) => ReactElement, texto: string, sec: string, porQue = sinAgentes()) => (
    <Apagado texto={porQue} bloque>
      {(id) => (
        <div className="fila es-apagada" data-sec={sec} aria-disabled="true" aria-describedby={id}>
          <span className="fila__guia"><Icono /></span>
          <span className="fila__texto">{texto}</span>
        </div>
      )}
    </Apagado>
  )
  const activa = (Icono: (p: object) => ReactElement, texto: string, hace: string, sec: string, alPulsar: () => void, fin?: ReactElement, actual = false) => (
    <button type="button" className={actual ? 'fila es-elegida' : 'fila'} aria-current={actual ? 'true' : undefined} data-sec={sec} onClick={alPulsar} data-hace={hace}>
      <span className="fila__guia"><Icono /></span>
      <span className="fila__texto">{texto}</span>
      {fin && <span className="fila__fin">{fin}</span>}
    </button>
  )
  return (
    <aside className="panel panel--izquierda" aria-label={t('app.columnaIzq')}>
      <div className="panel__cuerpo">
        <div className="lista seccion">
          {agentes ? activa(IconoAgente, t('app.nuevoAgente'), 'nuevo-agente', 'agentes', () => { alVolver(); agentes.elegir(null); enfocarCaja() }) : apagada(IconoAgente, t('app.nuevoAgente'), 'agentes')}
          {agentes ? activa(IconoEncargo, t('app.encargoNuevo'), 'encargo-nuevo', 'encargo', () => { alVolver(); agentes.nuevoEncargo(); enfocarCaja() }) : apagada(IconoEncargo, t('app.encargoNuevo'), 'encargo')}
          {activa(IconoNotas, t('app.notas'), 'notas', 'notas', alApuntar, <>{cuantas > 0 && <span className="texto-mini texto-3">{cuantas}</span>}<span className="tecla">Ctrl N</span></>)}
          {agentes ? activa(IconoFotos, t('app.fotosMensaje'), 'abrir-fotos', 'fotos', alAbrirFotos, <CuantasFotos agentes={agentes} />) : apagada(IconoFotos, t('app.fotosMensaje'), 'fotos')}
          {machining && mecanizado
            ? activa(IconMachining, t('machining.title'), 'machining', 'encargo', () => { electronics?.leave(); machining.enter() }, mecanizado.running?.do === 'plan' ? <span className="punto punto--trabajando" role="img" aria-label={t('machining.row.running')} /> : undefined, mecanizado.open)
            : apagada(IconMachining, t('machining.title'), 'encargo', t('sim.ahoraNo', { motivo: t('machining.noBridge') }))}
          {electronics && wiring
            ? activa(IconElectronics, t('electronics.title'), 'electronics', 'encargo', () => { machining?.leave(); electronics.enter() }, wiring.running ? <span className="punto punto--trabajando" role="img" aria-label={t('electronics.row.running')} /> : undefined, wiring.open)
            : apagada(IconElectronics, t('electronics.title'), 'encargo', t('sim.ahoraNo', { motivo: t('electronics.noBridge') }))}
        </div>
        {agentes ? (
          <Limite zona="los agentes" clave={agentes} accion={{ texto: t('limite.reintentar') }}>
            {/* The conversation of the one chosen is in the place «Machining» takes. */}
            <div onClick={(e) => { if ((e.target as Element).closest('[data-hace="elegir-agente"]')) alVolver() }}><ApartadosAgentes agentes={agentes} /></div>
          </Limite>
        ) : <ApartadosApagados />}
      </div>
    </aside>
  )
}

/** La caja sin el puente de los agentes: en su sitio, y dice qué falla. */
function Muelle(): ReactElement {
  return (
    <div className="muelle">
      <div className="caja-escribir es-apagada">
        <Apagado texto={sinAgentes()} lado="arriba">
          {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('app.anadirFotos')}><IconoMas /></button>}
        </Apagado>
        <Apagado texto={sinAgentes()} lado="arriba" crece>
          {(id) => <input className="caja-escribir__texto" type="text" disabled aria-disabled="true" aria-describedby={id} placeholder={t('app.noSePuedeEscribir')} aria-label={t('app.escribirAlAgente')} />}
        </Apagado>
        <Luego hara={HARA.dictar} lado="arriba-izquierda">
          {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('app.dictar')}><IconoMicro /></button>}
        </Luego>
        <Apagado texto={sinAgentes()} lado="arriba-izquierda">
          {(id) => <button type="button" className="boton-redondo" disabled aria-disabled="true" aria-describedby={id} aria-label={t('app.enviar')}><IconoEnviar /></button>}
        </Apagado>
      </div>
    </div>
  )
}

function BarraEstado({ d, arranque, alReintentar, agentes }: { d: EstadoDatos | null; arranque: Arranque; alReintentar: () => void; agentes: Agentes | null }): ReactElement {
  let punto = ''
  let texto = t('app.servicio.sin')
  let clase = 'barra-estado__dato barra-estado__dato--alerta'
  let estado: string = arranque.tipo === 'arrancando' ? 'arrancando' : (d?.servicio ?? 'sin_servicio')
  if (arranque.tipo === 'ok' && d) {
    // «Conectado» solo con el flujo de eventos abierto: sin él, un cambio en el proyecto no llega a la pantalla (N-3).
    if (d.servicio === 'conectado' && d.avisos === 'abiertos') { punto = 'punto--bien'; texto = t('app.servicio.conectado'); clase = 'barra-estado__dato' }
    else if (d.servicio === 'conectado' && d.avisos === 'caidos') {
      punto = 'punto--mirar'; texto = t('app.servicio.sinAvisos'); clase = 'barra-estado__dato barra-estado__dato--aviso'; estado = 'sin_avisos'
    } else if (d.servicio === 'conectado') { punto = 'punto--hueco'; texto = t('app.servicio.conectando'); clase = 'barra-estado__dato'; estado = 'conectando' }
    else if (d.servicio === 'conectando') { punto = 'punto--hueco'; texto = t('app.servicio.conectando'); clase = 'barra-estado__dato' }
    else if (d.servicio === 'caido') { punto = 'punto--falla'; texto = t('app.servicio.caido') }
    else { punto = 'punto--falla'; texto = t('app.servicio.clave') }
  } else if (arranque.tipo === 'arrancando') {
    punto = 'punto--hueco'; texto = t('app.servicio.arrancando'); clase = 'barra-estado__dato'
  } else punto = 'punto--falla'
  const servicio = d?.salud?.version ?? (arranque.tipo === 'ok' ? arranque.conexion.version : '')
  const puedeReintentar = d !== null && (d.servicio === 'caido' || d.falloCarga || d.reintentoEn !== null || d.avisos === 'caidos')
  return (
    <footer className="barra-estado" aria-label={t('app.barra')}>
      <span className="barra-estado__grupo">
        <span className={clase} role="status" data-servicio={estado}>
          <span className={`punto ${punto}`} /><IconoServicio />{texto}
        </span>
        {agentes && <BarraAgentes agentes={agentes} />}
        {d?.salud && !d.salud.estado && (
          <span className="barra-estado__dato barra-estado__dato--aviso" data-sin-estado>{t('app.sinEstado')}</span>
        )}
        {d?.problema && <span className="barra-estado__dato barra-estado__dato--aviso" role="alert" data-problema>{d.problema}</span>}
        <AvisoAjustesBarra />
        <ConvertingInBar />
        {d?.viejos && <span className="barra-estado__dato barra-estado__dato--aviso" data-viejos-barra>{t('app.viejos', { viejo: textoViejo() })}</span>}
        {puedeReintentar && (
          <span className="barra-estado__dato" title={textoReintento(d)}>
            <button type="button" className="boton boton--texto texto-mini" onClick={alReintentar} data-reintentar data-hace="reintentar">{t('app.reintentarAhora')}</button>
          </span>
        )}
        {d?.msCarga != null && d.servicio === 'conectado' && !d.falloCarga && (
          <span className="barra-estado__dato" title={t('app.leido.titulo')}>{t('app.leido', { ms: miles(Math.round(d.msCarga)) })}</span>
        )}
      </span>
      <span className="barra-estado__grupo">
        {d?.salud && (
          <span className="barra-estado__dato" title={d.salud.proyecto.carpeta ?? undefined}><IconoCarpeta />{d.salud.proyecto.nombre ?? t('app.proyectoSinNombre')} · {d.salud.proyecto.carpeta ?? t('comun.desconocido')}</span>
        )}
        {agentes ? <BarraQuienEscribe agentes={agentes} /> : <span className="barra-estado__dato"><IconoLlave />{t('app.soloLectura')}</span>}
        <span className="barra-estado__dato" data-versiones>{t('app.versiones', { ventana: __VERSION_VENTANA__ })}{servicio ? t('app.versiones.servicio', { servicio }) : ''}</span>
      </span>
    </footer>
  )
}

function PantallaSinServicio({ a }: { a: Extract<Arranque, { tipo: 'sin_servicio' }> }): ReactElement {
  const reintentar = window.talos?.reintentar
  return (
    <section className="visor" aria-label={t('app.visor')}>
      <div className="visor__lienzo">
        <div className="visor-vacio" data-sin-servicio={a.codigo} role="alert">
          <strong>{tituloSinServicio(a.codigo)}</strong>
          {a.texto && <span className="dice">{a.texto}</span>}
          {typeof reintentar === 'function' && a.codigo !== 'sin_proyecto' && a.codigo !== 'sin_puente' && (
            <button type="button" className="boton" onClick={() => reintentar()} data-reintentar-arranque data-hace="rearrancar-servicio">{t('app.rearrancar')}</button>
          )}
          {a.codigo !== 'sin_puente' && <AbrirDesdePantalla />}
          {a.codigo === 'sin_proyecto' && <RecientesDesdePantalla />}
          {a.codigo === 'sin_proyecto' && (
            <span className="texto-peq texto-3">{t('app.arrancarCon')}<span className="codigo-linea">{t('app.startOptions')}</span></span>
          )}
        </div>
      </div>
    </section>
  )
}

function PantallaArrancando(): ReactElement {
  return (
    <section className="visor" aria-label={t('app.visor')}>
      <div className="visor__lienzo">
        <div className="visor-vacio" data-arrancando role="status">
          <strong>{t('app.arrancando.titulo')}</strong>
          <span>{t('app.arrancando.texto')}</span>
        </div>
      </div>
    </section>
  )
}

const NADA = () => () => undefined

export function App({ arranque, datos, agentes, notas, simulador, exportador, machining, electronics, guardado, pruebas }: { arranque: Arranque; datos: Datos | null; agentes: Agentes | null; notas: Notas; simulador: Simulador | null; exportador: Exportador | null; machining: Machining | null; electronics: Electronics | null; guardado: Guardado; pruebas: boolean }): ReactElement {
  const mecanizado = useMachining(machining)
  const wiring = useElectronics(electronics)
  const suscribir = useMemo(() => datos?.suscribir ?? (() => () => undefined), [datos])
  const d = useSyncExternalStore(suscribir, () => datos?.estado ?? null)
  const generador = useSyncExternalStore(simulador?.suscribir ?? NADA, () => simulador?.estado ?? sinGenerador())
  const [elegido, setElegido] = useState<Elegido | null>(guardado.elegido)
  const [abierto, setAbierto] = useState<ReciboResumen | null>(null)
  const [entero, setEntero] = useState<ReciboEntero | null>(null)
  const [errorEntero, setErrorEntero] = useState<string | null>(null)
  const [camara, setCamara] = useState<Camara | null>(guardado.camara)
  /** The cut, the exploded view and how the simulation was being seen, while «Machining» is in the place of the viewer. */
  const remembered = useRef<RememberedView | null>(null)
  const [izq, setIzq] = useState(true)
  const [der, setDer] = useState(true)
  /** La simulación abierta (§9): su fila está desplegada y, cuando sus datos han llegado bien, se ve en el visor. */
  const [simId, setSimId] = useState<string | null>(null)
  const [cargaSim, setCargaSim] = useState<CargaSimulacion | null>(null)
  const sim = simId ? (d?.simulaciones?.simulaciones.find((s) => s.id === simId) ?? null) : null
  // Si la simulación abierta desaparece de la lista, se cierra; si cambia lo que sale de sus ficheros (ids, forma, la
  // unidad de lo que deforma, qué campo deforma), se vuelve a bajar. Lo demás (título, escala, unidades que solo se
  // leen, cargas, presentación) se pinta al día sin bajar nada (revisión E1p, I5), y los apoyos se bajan solos (abajo).
  const claveSim = sim
    ? JSON.stringify([
      sim.id, sim.pieza, sim.malla, sim.campos.map((c) => [c.id, c.componentes, c.componentes === 3 ? c.unidad : null, c.datos.id]),
      sim.imagenes.map((i) => i.datos.id), sim.presentacion?.deformada?.campo ?? null,
    ])
    : null
  /**
   * Los apoyos de la simulación abierta al día (segunda revisión, H1): si cambia su fichero con ella abierta, se baja
   * solo él y el visor repinta los puntos sin cerrarla ni tocar la cámara. `ids`: las huellas de lo bajado.
   */
  const [apoyosSim, setApoyosSim] = useState<{ id: string; ids: string; apoyos: Uint8Array[] } | null>(null)
  const idsApoyos = sim ? JSON.stringify(sim.apoyos.map((a) => a.vertices.id)) : null
  // Dónde va la pieza según el conjunto de ahora (revisión E1p, M3: no la de cuando se abrió).
  const colocacionSim = sim?.pieza != null ? (d?.conjunto?.conjunto.piezas.find((p) => p.id === sim.pieza)?.colocacion ?? null) : null
  // Sin colocación no se sabe dónde va una malla en el sistema de su pieza; eso solo se sabe con el conjunto leído.
  const sinSitio = sim?.malla?.sistema === 'part' && d?.conjunto && colocacionSim === null
    ? t('app.sinSitio', { pieza: sim.pieza ?? t('comun.desconocido') })
    : null
  /** Cuántas veces se ha pulsado «reintentar ahora» (vuelve a bajar los datos ya). */
  const [reintentoSim, setReintentoSim] = useState(0)
  useEffect(() => {
    if (simId && d && !d.cargando && !sim) setSimId(null)
  }, [simId, sim, d])
  useEffect(() => {
    if (!sim || !datos) {
      setCargaSim(null)
      return
    }
    const control = new AbortController()
    let reloj = 0
    // Las imágenes ya descodificadas se sueltan al cerrar o cambiar de simulación (revisión E1p, P3).
    let bitmaps: ImageBitmap[] = []
    const soltar = (b: ImageBitmap[]) => { for (const x of b) x.close() }
    if (!sim.malla && sim.imagenes.length === 0) {
      setCargaSim({ estado: 'error', motivo: t('app.sinMallaNiImagen') })
      return () => control.abort()
    }
    // Un fallo pasajero (5xx, respuesta cortada) se vuelve a pedir solo, con la espera creciente de las mallas (M2).
    const intentar = (n: number) => {
      datos.bajarSimulacion(sim, control.signal).then(
        async (b) => {
          const imagenes: ImageBitmap[] = []
          try {
            for (const x of b.imagenes) imagenes.push(await createImageBitmap(new Blob([x], { type: 'image/png' })))
          } catch {
            soltar(imagenes)
            throw new ErrorSimulacion(t('app.imagenNoPng'))
          }
          if (control.signal.aborted) {
            soltar(imagenes)
            return
          }
          bitmaps = imagenes
          if (pruebas && window.__talosPruebas) window.__talosPruebas.imagenesSim = imagenes
          setApoyosSim({ id: sim.id, ids: JSON.stringify(sim.apoyos.map((a) => a.vertices.id)), apoyos: b.armada?.apoyos ?? [] })
          setCargaSim({ estado: 'lista', armada: b.armada, imagenes })
        },
      ).catch((e: unknown) => {
        if (control.signal.aborted) return
        const motivo = e instanceof Error ? e.message : String(e)
        if (!esPasajero(e)) {
          setCargaSim({ estado: 'error', motivo })
          return
        }
        const espera = esperaParcial(n)
        setCargaSim({ estado: 'error', motivo, reintentoEn: Date.now() + espera, intento: n + 1 })
        reloj = window.setTimeout(() => intentar(n + 1), espera)
      })
    }
    setCargaSim({ estado: 'bajando' })
    intentar(1)
    return () => {
      control.abort()
      clearTimeout(reloj)
      soltar(bitmaps)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claveSim, datos, reintentoSim])
  useEffect(() => {
    if (!sim || !datos || cargaSim?.estado !== 'lista' || apoyosSim?.id !== sim.id || apoyosSim.ids === idsApoyos) return
    const control = new AbortController()
    datos.bajarApoyos(sim, control.signal).then(
      (apoyos) => { if (!control.signal.aborted) setApoyosSim({ id: sim.id, ids: idsApoyos!, apoyos }) },
      // Si no se puede (un fallo pasajero, un fichero que no cuadra), se baja entera, con sus reintentos y su motivo.
      () => { if (!control.signal.aborted) setReintentoSim((n) => n + 1) },
    )
    return () => control.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idsApoyos, cargaSim, apoyosSim])
  const alAbrirSim = (id: string) => setSimId(simId === id ? null : id)
  const cargaVista: CargaSimulacion | null = sinSitio ? { estado: 'error', motivo: sinSitio } : cargaSim
  // La fuerza de la simulación abierta, si quien simuló deja cambiarla sin recalcular (F1). Dura mientras esté abierta:
  // al cerrarla o pasar a otra vuelve a la suya; si cambian su clave o su carga, también. Lo mal formado, a la consola.
  const lecturaFuerza = useMemo(() => (sim ? leerReescalado(sim) : null), [sim])
  const reescalable = lecturaFuerza?.reescalable ?? null
  const claveFuerza = sim && reescalable ? JSON.stringify([sim.id, reescalable]) : null
  const [fuerzaElegida, setFuerzaElegida] = useState<{ clave: string; fuerza: number } | null>(null)
  useEffect(() => { setFuerzaElegida(null) }, [simId])
  const fuerzaSim = reescalable ? (fuerzaElegida?.clave === claveFuerza ? fuerzaElegida.fuerza : reescalable.fuerza) : null
  const motivoSinFuerza = lecturaFuerza?.motivo ?? null
  useEffect(() => {
    if (sim && motivoSinFuerza) console.warn(`[talos] the simulation “${sim.id}” does not allow changing the force: ${motivoSinFuerza}.`)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sim?.id, motivoSinFuerza])
  const hoja = useHojaAjustes(arranque.tipo === 'ok')
  const [fotosAbiertas, setFotosAbiertas] = useState(false)
  const abrirFotos = () => setFotosAbiertas(true)
  const soltando = useRecogerFotos(agentes, hoja.abierta, abrirFotos)
  const hojaAbierta = useRef(hoja.abierta)
  hojaAbierta.current = hoja.abierta

  // Tras cada carga: se suelta lo elegido si ya no existe; el resultado abierto se sigue por id o por su fichero.
  useEffect(() => {
    if (!d || d.version === 0) return
    const c = d.conjunto?.conjunto
    if (!c) {
      if (d.conjunto === null && !d.cargando) setElegido(null)
      return
    }
    const cuerpos = new Set<string>()
    for (const x of [...c.piezas, ...c.componentes, ...c.uniones]) if (x.id !== null) cuerpos.add(x.id)
    if (elegido && !cuerpos.has(elegido.id)) setElegido(null)
    if (abierto) {
      const todos = d.recibos?.recibos ?? []
      const mismo = todos.find((r) => mismoResultado(r, abierto))
      const porRuta = todos.find((r) => r.ruta === abierto.ruta && JSON.stringify(r.sobre) === JSON.stringify(abierto.sobre))
      setAbierto(mismo ?? porRuta ?? null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d?.version])

  // El resultado por el que ya se volvió a pedir la lista tras un 404: si sigue sin existir, no se pide otra vez (si
  // no, la lista nueva vuelve a abrirlo, vuelve a dar 404 y se pide la lista sin fin).
  const listaPedidaPor = useRef<string | null>(null)
  useEffect(() => {
    if (!abierto || !datos) {
      setEntero(null)
      setErrorEntero(null)
      return
    }
    const control = new AbortController()
    setErrorEntero(null)
    datos.cliente.recibo(abierto.id, control.signal).then(
      (r) => {
        if (control.signal.aborted) return
        if (listaPedidaPor.current === abierto.id) listaPedidaPor.current = null
        setEntero(r)
      },
      (e) => {
        if (control.signal.aborted) return
        setEntero(null)
        if (e instanceof ErrorServicio && e.codigo === 'not_found' && listaPedidaPor.current !== abierto.id) {
          // El fichero cambió entre la lista y el resultado: se vuelve a pedir la lista (una vez) y se sigue por su ruta.
          listaPedidaPor.current = abierto.id
          setErrorEntero(t('app.resultadoCambio'))
          void datos.cargar()
        } else if (e instanceof ErrorServicio && e.codigo === 'not_found') {
          setErrorEntero(t('app.resultadoNoExiste'))
        } else {
          setErrorEntero(t('app.resultadoNoLeido', { error: e instanceof Error ? e.message : String(e) }))
        }
      },
    )
    return () => control.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierto?.id, abierto?.ruta, d?.version, datos])

  useEffect(() => {
    guardar({ conjuntoId: d?.conjuntoId ?? null, elegido, camara })
  }, [d?.conjuntoId, elegido, camara])

  const mirando: Mirando = {
    conjunto: d?.conjuntoId ?? null, elegido: elegido && { tipo: elegido.tipo, id: elegido.id },
    simulacion: sim ? { id: sim.id, titulo: sim.titulo } : null,
  }
  /** Out of «Machining» or «Electronics», already painted: whoever calls goes on with what is under it. */
  const volverAl3D = () => { if (machining?.state.open || electronics?.state.open) flushSync(() => { machining?.leave(); electronics?.leave() }) }
  /** Una nota en blanco, mirando lo que se mire: el botón, la columna izquierda y Ctrl N. Si la columna está escondida, sale. */
  const apuntar = () => {
    volverAl3D()
    setDer(true)
    if (notas.nueva(mirando)) enfocarNota()
  }
  const apuntarAhora = useRef(apuntar)
  apuntarAhora.current = apuntar
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (!e.ctrlKey || e.altKey || e.shiftKey || e.metaKey || e.key.toLowerCase() !== 'n') return
      e.preventDefault()
      // Con los ajustes o las fotos encima, la columna de las notas está tapada.
      if (!e.repeat && !hojaAbierta.current && document.querySelector('dialog[open]') === null) apuntarAhora.current()
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [])

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      // Con la hoja de ajustes abierta, Esc es suyo (lo coge antes, en captura); aquí, por si acaso, nada.
      if (e.key !== 'Escape' || hojaAbierta.current) return
      if (machining?.state.open) machining.leave()
      else if (electronics?.state.open) electronics.leave()
      else if (simId) setSimId(null)
      else if (abierto) setAbierto(null)
      else setElegido(null)
    }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [abierto, simId, machining, electronics])

  const c = d?.conjunto
  // Only while it is looked at: what «Electronics» sees through, if the design is of this assembly.
  const seeThrough = wiring?.open === true
  const openAssembly = useMemo(() => (seeThrough && d ? assemblyOf(d) : null), [seeThrough, c, d?.conjuntoId, d?.mallas, d?.erroresMalla])
  // An agent that ends its turn may have left a design, or changed the one that is open.
  useEffect(() => (agentes && electronics ? whenTurnEnds(agentes, () => electronics.refresh()) : undefined), [agentes, electronics])
  const decl = elegido?.tipo === 'pieza' ? c?.conjunto.piezas.find((p) => p.id === elegido.id) : undefined
  const rutaSolido = decl?.solido ?? null
  let queEs: string | null = null
  if (elegido && c) {
    if (elegido.tipo === 'pieza') {
      const p = c.piezas.find((x) => x.id === elegido.id)
      // Un solo número de triángulos: el de la malla cargada; el que dice el servicio, solo mientras llega, y dicho.
      const leida = p?.malla.disponible ? d?.mallas.get(p.malla.id) : undefined
      const tri = leida
        ? t('app.triangulos', { n: miles(leida.triangulos) })
        : p?.malla.disponible && p.malla.triangulos !== null && d?.cargando ? t('app.triangulosServicio', { n: miles(p.malla.triangulos) }) : ''
      queEs = t('app.queEs.impresa', { tri, ruta: p?.solido.ruta ?? rutaSolido ?? '' })
    } else if (elegido.tipo === 'tornillo') {
      const u = c.conjunto.uniones.find((x) => x.id === elegido.id)
      queEs = u ? t('app.queEs.tornillo', { designacion: u.designacion ?? t('comun.desconocido'), une: u.une ? lista(u.une) : t('comun.desconocido') }) : t('app.queEs.tornilloSolo')
    } else {
      const comp = c.conjunto.componentes.find((x) => x.id === elegido.id)
      const fs = comp?.ficha ? c.fichas.get(comp.ficha) : undefined
      const ficha = fs && 'ficha' in fs ? (fs.ficha as { name?: unknown } | null) : null
      const nombre = ficha && typeof ficha === 'object' && typeof ficha.name === 'string' ? ficha.name : (comp?.ficha ?? '')
      queEs = t('app.queEs.componente', { nombre })
    }
  }

  const viejo = d?.viejos ?? false
  // Los resultados de la misma prueba sobre lo mismo que el abierto: si los publicados y al día no coinciden, el
  // cajón tampoco lo da por bueno (N-7).
  const noCoincidenAbierto = abierto
    ? queNoCoinciden((d?.recibos?.recibos ?? []).filter((r) => r.orden === abierto.orden && claveDeSobre(r.sobre) === claveDeSobre(abierto.sobre))).length
    : 0
  const resultado = abierto ? (
    <Limite zona="el resultado" clave={`${d?.version ?? 0}:${abierto.id}:${entero?.id ?? ''}`} accion={{ texto: t('limite.volverLista'), alVolver: () => setAbierto(null) }}>
      <Romper zona="el resultado" pruebas={pruebas} />
      <CajonResultado resumen={abierto} entero={entero?.id === abierto.id ? entero : null} error={errorEntero} viejo={viejo} noCoinciden={noCoincidenAbierto} alVolver={() => setAbierto(null)} />
    </Limite>
  ) : null
  const piezaElegida = elegido?.tipo === 'pieza' ? elegido.id : null
  // Un servicio que no da simulaciones contesta 404: la lista llega vacía y sin error (§9.5).
  const sinLista = d === null
    ? (arranque.tipo !== 'sin_servicio' ? null : arranque.codigo === 'sin_proyecto' ? t('app.sinLista.abreProyecto') : t('app.sinLista.sinServicio'))
    : d.errorSimulaciones !== null ? t('app.sinLista.error')
      : d.servicio === 'caido' || d.servicio === 'clave_rechazada' ? t('app.sinLista.caido')
        : d.cargando ? null
          : d.conjuntoId === null ? t('app.sinLista.sinConjunto') : t('app.sinLista.sinSimulaciones')
  const filasSim = filasDeSimulaciones({
    simulaciones: d?.simulaciones ?? null, sinLista,
    parado: d === null || d.viejos || d.servicio === 'caido' ? t('app.parado.caido')
      : d.conjunto === null ? t('app.parado.sinConjunto') : null,
    conjunto: d?.conjuntoId ?? null, piezas: (c?.conjunto.piezas ?? []).flatMap((p) => (p.id === null ? [] : [p.id])),
    elegida: piezaElegida, abierta: simId, simulador: generador,
  })
  const sinExportar = d === null
    ? (arranque.tipo !== 'sin_servicio' ? t('exportar.arrancando') : arranque.codigo === 'sin_proyecto' ? t('app.sinLista.abreProyecto') : t('app.sinLista.caido'))
    : d.servicio === 'caido' || d.servicio === 'clave_rechazada' ? t('app.sinLista.caido')
      : d.conjuntoId !== null ? null : d.proyecto === null ? t('exportar.arrancando') : t('app.sinLista.sinConjunto')
  const exportar = (
    <BotonExportar
      exportador={exportador} conjunto={d?.conjuntoId ?? null} impide={sinExportar} encima={hoja.abierta}
      cargas={d?.conjunto?.conjunto.cargas ?? null}
      nombreDe={(id) => d?.proyecto?.conjuntos.find((x) => x.id === id)?.nombre ?? id}
    />
  )
  const reintentar = () => datos?.reintentarYa()
  const columnas: Columnas = { izq, der, alternarIzq: () => setIzq(!izq), alternarDer: () => setDer(!der), sinDer: mecanizado?.open ? t('sim.ahoraNo', { motivo: t('machining.takesColumn') }) : wiring?.open ? t('sim.ahoraNo', { motivo: t('electronics.takesColumn') }) : null }

  return (
    <div className="ventana" data-sin-izq={izq ? undefined : ''} data-sin-der={der ? undefined : ''} inert={hoja.abierta}>
      <BarraTitulo d={d} columnas={columnas} exportar={exportar} alAbrirAjustes={hoja.abrir} alElegirConjunto={(id) => { setElegido(null); setAbierto(null); setSimId(null); setCamara(null); datos?.elegirConjunto(id) }} />
      <div className="cuerpo">
        {izq && <ColumnaIzquierda agentes={agentes} notas={notas} alAbrirFotos={abrirFotos} alApuntar={apuntar} machining={machining} electronics={electronics} alVolver={volverAl3D} />}
        {machining && mecanizado?.open ? (
          <Limite zona="machining" clave={`${mecanizado.step}:${mecanizado.plan?.made_at ?? ''}`} accion={{ texto: t('machining.back'), alVolver: volverAl3D }}>
            <MachiningPage store={machining} state={mecanizado} assembly={c && d?.conjuntoId ? { id: d.conjuntoId, parts: c.conjunto.piezas.flatMap((p) => (p.id === null ? [] : [p.id])) } : null} />
          </Limite>
        ) : electronics && wiring?.open ? (
          <Limite zona="electronics" clave={`${wiring.view}:${wiring.design?.turn ?? 0}`} accion={{ texto: t('electronics.back'), alVolver: volverAl3D }}>
            <ElectronicsPage store={electronics} state={wiring} assembly={openAssembly} loading={d?.cargando ?? false} />
          </Limite>
        ) : (<>
        <main className="centro">
          {arranque.tipo === 'ok' && d ? (
            <Limite zona="el visor" clave={`${d.version}:${d.conjuntoId}`}>
              <Romper zona="el visor" pruebas={pruebas} />
              <PanelVisor
                datos={d} elegido={elegido} alElegir={setElegido} camaraInicial={camara} alMoverCamara={setCamara} remembered={remembered}
                resultadoAbierto={abierto ? nombreDePrueba(abierto.orden) : null} pruebas={pruebas} alReintentar={reintentar}
                simulacion={sim && cargaVista?.estado === 'lista' ? { s: sim, carga: cargaVista, colocacion: colocacionSim, apoyos: apoyosSim?.id === sim.id ? apoyosSim.apoyos : null } : null}
                alCerrarSimulacion={() => setSimId(null)}
                fuerza={reescalable && fuerzaSim !== null ? { r: reescalable, valor: fuerzaSim, alCambiar: (f) => setFuerzaElegida({ clave: claveFuerza!, fuerza: f }) } : null}
              />
            </Limite>
          ) : arranque.tipo === 'sin_servicio' ? (
            <PantallaSinServicio a={arranque} />
          ) : arranque.tipo === 'arrancando' ? (
            <PantallaArrancando />
          ) : null}
          {agentes ? (
            <Limite zona="la caja de los agentes" clave={agentes} accion={{ texto: t('limite.reintentar') }}><MuelleAgentes agentes={agentes} alAbrirFotos={abrirFotos} sinColumna={!izq} sinProyecto={arranque.tipo === 'sin_servicio' && arranque.codigo === 'sin_proyecto'} /></Limite>
          ) : <Muelle />}
        </main>
        {der && (
          <aside className="panel panel--derecha" aria-label={t('app.columnaDer')}>
            <Limite
              zona="la columna de pruebas"
              clave={`${d?.version ?? 0}:${abierto?.id ?? ''}:${elegido?.id ?? ''}`}
              accion={{ texto: t('limite.volverLista'), alVolver: () => { setAbierto(null); setElegido(null) } }}
            >
              <Romper zona="la columna de pruebas" pruebas={pruebas} />
              {resultado ?? (
                <ColumnaPruebas
                  recibos={d?.recibos ?? null}
                  error={d?.errorRecibos ? (d.reintentoEn !== null ? `${d.errorRecibos} ${textoReintento(d)}` : d.errorRecibos) : null}
                  viejo={viejo}
                  elegido={elegido}
                  rutaSolido={rutaSolido}
                  queEs={queEs}
                  abierto={abierto}
                  alAbrir={(r) => setAbierto(abierto && mismoResultado(abierto, r) ? null : r)}
                  alSoltar={() => setElegido(null)}
                  cargando={d?.cargando ?? false}
                  alElectronics={electronics && d?.conjuntoId && elegido?.tipo === 'componente' ? () => electronics.enter({ assembly: d.conjuntoId!, id: elegido.id }) : null}
                  alMecanizar={machining && piezaElegida !== null && d?.conjuntoId ? () => machining.enter({ source: 'assembly', assembly: d.conjuntoId, id: piezaElegida, params: {}, thickness_mm: null }) : null}
                />
              )}
            </Limite>
            {/* Fijo: está siempre, pase lo que pase con las pruebas de encima (que son lo que se desplaza). */}
            <Limite zona="las simulaciones" clave={`${d?.version ?? 0}:${elegido?.id ?? ''}`} accion={{ texto: t('limite.reintentar') }}>
              <Romper zona="las simulaciones" pruebas={pruebas} />
              <ApartadoSimulaciones
                key={`${d?.conjuntoId ?? ''}:${piezaElegida ?? ''}`} filas={filasSim} conPieza={piezaElegida === null}
                simulaciones={d?.simulaciones ?? null} error={d?.errorSimulaciones ?? null} abierta={simId} carga={cargaVista} alAbrir={alAbrirSim}
                alReintentar={() => setReintentoSim((n) => n + 1)}
                reescalado={reescalable && fuerzaSim !== null && fuerzaSim !== reescalable.fuerza ? avisoDeReescalado(reescalable, fuerzaSim) : null}
                alGenerar={(tipo, piezas) => { if (d?.conjuntoId) void simulador?.generar(tipo, d.conjuntoId, piezas) }}
                alParar={() => void simulador?.parar()}
              />
            </Limite>
            <Limite zona="las notas" clave={notas} accion={{ texto: t('limite.reintentar') }}><PanelNotas notas={notas} agentes={agentes} mirando={mirando} /></Limite>
          </aside>
        )}
        </>)}
      </div>
      <BarraEstado d={d} arranque={arranque} alReintentar={reintentar} agentes={agentes} />
      {agentes && fotosAbiertas && <VentanaFotos agentes={agentes} soltando={soltando} alCerrar={() => setFotosAbiertas(false)} />}
      {soltando && !fotosAbiertas && <div className="suelta-fotos" role="status" data-suelta-fotos>{t('app.sueltaFotos')}</div>}
      {hoja.abierta && (
        <HojaAjustes conAgentes={agentes !== null} seccion={hoja.seccion} alElegir={hoja.elegir} alCerrar={hoja.cerrar} versionServicio={d?.salud?.version ?? (arranque.tipo === 'ok' ? arranque.conexion.version || null : null)} />
      )}
    </div>
  )
}
