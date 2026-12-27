import { Component, type ErrorInfo, type ReactNode } from 'react'
import { t } from '../idioma/idioma.ts'

/** Las zonas con límite. El nombre es también su marca (`data-zona-caida`, las pruebas); el texto sale del diccionario. */
export type Zona = 'los agentes' | 'el resultado' | 'el visor' | 'la caja de los agentes' | 'la columna de pruebas' | 'las simulaciones' | 'las notas' | 'machining' | 'electronics'

interface Props {
  /** Qué zona es («el visor», «la columna de pruebas»…), para el texto. */
  zona: Zona
  /** Cuando cambia (llega un dato nuevo), la zona caída se vuelve a intentar pintar. */
  clave: unknown
  /** Botón de la zona caída: lo hace `alVolver` (si hay) y vuelve a intentar pintar la zona. */
  accion?: { texto: string; alVolver?: () => void }
  children: ReactNode
}

interface Estado {
  error: Error | null
  clave: unknown
}

/**
 * Límite de errores de una zona: si algo se escapa al pintarla, se cae esa zona (dice qué pasó) y no la ventana.
 * Se recupera sola cuando cambia `clave` (la versión de los datos): no hace falta recargar.
 */
export class Limite extends Component<Props, Estado> {
  state: Estado = { error: null, clave: this.props.clave }

  static getDerivedStateFromError(error: unknown): Partial<Estado> {
    return { error: error instanceof Error ? error : new Error(String(error)) }
  }

  static getDerivedStateFromProps(props: Props, estado: Estado): Partial<Estado> | null {
    if (props.clave !== estado.clave) return { clave: props.clave, error: null }
    return null
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.warn(`[talos] crashed zone “${this.props.zona}”:`, error.message, info.componentStack ?? '')
  }

  render(): ReactNode {
    if (!this.state.error) return this.props.children
    return (
      <div className="zona-caida" role="alert" data-zona-caida={this.props.zona}>
        <strong>{t('limite.titulo', { zona: t(`limite.zona.${this.props.zona}`) })}</strong>
        <span>{t('limite.texto', { error: this.state.error.message })}</span>
        <span className="texto-3">{t('limite.sigue')}</span>
        {this.props.accion && (
          <button
            type="button"
            className="boton boton--secundario boton--peq"
            data-hace="rehacer-zona"
            onClick={() => {
              this.props.accion?.alVolver?.()
              this.setState({ error: null })
            }}
          >
            {this.props.accion.texto}
          </button>
        )}
      </div>
    )
  }
}
