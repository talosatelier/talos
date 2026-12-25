import { Component, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App.tsx'
import { Agentes, puenteDeAgentes } from './agentes.ts'
import { leerArranque, modoPruebas } from './conexion.ts'
import { Datos } from './datos.ts'
import { Exportador, puenteDeExportar } from './exportador.ts'
import { puenteDeSimulaciones, Simulador } from './simulador.ts'
import { machiningBridge } from './machining/read.ts'
import { Machining } from './machining/store.ts'
import { electronicsBridge } from './electronics/read.ts'
import { Electronics } from './electronics/store.ts'
import { leerGuardado } from './guardado.ts'
import { notasDelProyecto } from './notas.ts'
import { iniciarAjustes, leerEspacio, type PuenteAjustes } from './ajustes/almacen.ts'
import { olvidarVistaDeOtroProyecto } from './ajustes/espacio.ts'
import { useIdioma } from './idioma/react.ts'
import { t } from './idioma/idioma.ts'
import './estilo/letras.css'
import './estilo/tokens.css'
import './estilo/temas.css'
import './estilo/tema-oscuro.css'
import './estilo/componentes.css'
import './estilo/ventana.css'
import './estilo/agentes.css'
import './estilo/ajustes.css'
import './estilo/cuentas.css'
import './estilo/fotos.css'
import './estilo/notas.css'
import './estilo/exportar.css'
import './estilo/machining.css'
import './estilo/machining-plan.css'
import './estilo/electronics.css'
// El estilo de la ventana (marco, ambiente, intensidad) va encima de todo: solo cambia variables y lo que pide su boceto.
import './estilo/ambientes.css'
import './estilo/estilos.css'

/** El último recurso: si algo se escapa de los límites de cada zona, la ventana dice qué pasó y deja recargar. */
class LimiteRaiz extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) }
  }
  render(): ReactNode {
    if (!this.state.error) return this.props.children
    return (
      <div className="caida-total" role="alert" data-caida-total>
        <strong>{t('raiz.fallo')}</strong>
        <span>{this.state.error.message}</span>
        <span className="texto-3">{agentes ? t('raiz.agentesSiguen') : t('raiz.soloLee')}{t('raiz.recargarPide')}</span>
        <button type="button" className="boton" onClick={() => window.location.reload()} data-hace="recargar-ventana">{t('raiz.recargar')}</button>
      </div>
    )
  }
}

// La app cambia el # cuando cambia el estado del servicio («arrancando», «no arranca»…). Eso no recarga la página por
// sí solo, y el puente (`window.talos`) se lee al cargar: se recarga entera para leer los dos de nuevo.
window.addEventListener('hashchange', () => window.location.reload())

// Los ajustes (tema, acento, letra) van a <html> antes de pintar nada; la app ya los puso al servir la página.
iniciarAjustes(window.talos as unknown as PuenteAjustes | undefined, document.documentElement, window.matchMedia('(prefers-color-scheme: dark)'), navigator.languages ?? [navigator.language])
olvidarVistaDeOtroProyecto(window.talos as unknown as PuenteAjustes | undefined)
const arranque = leerArranque(window.location.hash, window.talos)
const pruebas = modoPruebas(window.talos)
const guardado = leerGuardado()
// Los datos viven fuera de React: un fallo al pintar una zona no para la conexión ni las recargas.
const datos = arranque.tipo === 'ok' ? new Datos(arranque.conexion, guardado.conjuntoId, pruebas) : null
datos?.iniciar()

// Los agentes, solo si la aplicación da su puente; si no, todo lo suyo se queda apagado diciendo por qué.
const puente = puenteDeAgentes(window.talosAgentes)
const agentes = puente ? new Agentes(puente) : null
agentes?.iniciar()

// Las notas no necesitan a los agentes para apuntarse; para enviarlas, sí.
const notas = notasDelProyecto(leerEspacio((window.talos as unknown as PuenteAjustes | undefined)?.espacio)?.proyecto ?? null)

// El generador de simulaciones, igual: sin su puente, las hechas se ven y lo demás dice por qué no. Al acabar una se
// vuelve a leer el proyecto, sin esperar a que el servicio avise del cambio.
const puenteSim = puenteDeSimulaciones(window.talosSimulaciones)
const simulador = puenteSim ? new Simulador(puenteSim, () => void datos?.cargar()) : null
simulador?.iniciar()

// Exportar para los simuladores. No toca lo que se ve: lo exportado va a su carpeta del proyecto.
const puenteExp = puenteDeExportar(window.talosExportar)
const exportador = puenteExp ? new Exportador(puenteExp) : null
exportador?.iniciar()

// Machining (src/machining): what is put in its wizard lives here, so leaving it loses nothing.
const bridge = machiningBridge(window.talosMachining)
const machining = bridge ? new Machining(bridge) : null
machining?.start()

// Electronics (src/electronics): the design that is open and what is chosen in it live here, for the same reason.
const wiring = electronicsBridge(window.talosElectronics)
const electronics = wiring ? new Electronics(wiring, agentes) : null
electronics?.start()

/** La raíz se vuelve a pintar entera al cambiar el idioma (sin recargar: lo abierto sigue abierto). */
function Raiz(): ReactNode {
  useIdioma()
  return (
    <LimiteRaiz>
      <App arranque={arranque} datos={datos} agentes={agentes} notas={notas} simulador={simulador} exportador={exportador} machining={machining} electronics={electronics} guardado={guardado} pruebas={pruebas} />
    </LimiteRaiz>
  )
}

createRoot(document.getElementById('raiz')!, {
  // Un fallo que recoge un límite ya se enseña en su zona: queda en el registro como aviso, no como error.
  onCaughtError: (error, info) => {
    console.warn('[talos] failure caught by a boundary:', error instanceof Error ? error.message : String(error), info.componentStack ?? '')
  },
  onUncaughtError: (error) => {
    console.error('[talos] uncaught failure:', error)
  },
}).render(<Raiz />)
