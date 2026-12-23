import type { ReactElement } from 'react'
import { t } from '../idioma/idioma.ts'

/** Hasta qué hondura se pinta el árbol y cuántas entradas por nivel: lo de fuera no puede colgar la ventana. */
const HONDURA_MAX = 24
const ENTRADAS_MAX = 400

/** Los `datos` de un resultado en un árbol plegable. Se enseñan tal cual: la página no los interpreta. */
export function Arbol({ valor, nombre, abierto = true, nivel = 0 }: { valor: unknown; nombre?: string; abierto?: boolean; nivel?: number }): ReactElement {
  const clave = nombre !== undefined ? <span className="clave">{nombre}: </span> : null
  if (valor !== null && typeof valor === 'object') {
    const esLista = Array.isArray(valor)
    const entradas = esLista ? (valor as unknown[]).map((v, i) => [String(i), v] as const) : Object.entries(valor as Record<string, unknown>)
    const resumen = esLista ? `[${entradas.length}]` : `{${entradas.length}}`
    if (entradas.length === 0) {
      return <div className="hoja">{clave}<span className="cuenta">{esLista ? '[ ]' : '{ }'}</span></div>
    }
    if (nivel >= HONDURA_MAX) {
      return <div className="hoja">{clave}<span className="cuenta">{resumen} {t('arbol.hondo', { n: HONDURA_MAX })}</span></div>
    }
    const vistas = entradas.slice(0, ENTRADAS_MAX)
    return (
      <details open={abierto && nivel < 1 && entradas.length <= 40}>
        <summary data-hace="plegar-datos">{clave}<span className="cuenta">{resumen}</span></summary>
        {vistas.map(([k, v]) => <Arbol key={k} valor={v} nombre={k} abierto={abierto} nivel={nivel + 1} />)}
        {entradas.length > ENTRADAS_MAX && <div className="hoja"><span className="cuenta">{t('arbol.mas', { n: entradas.length - ENTRADAS_MAX })}</span></div>}
      </details>
    )
  }
  let texto: ReactElement
  if (typeof valor === 'number') texto = <span className="valor-num">{String(valor)}</span>
  else if (typeof valor === 'string') texto = <span className="valor-txt">"{valor}"</span>
  else texto = <span className="valor-otro">{String(valor)}</span>
  return <div className="hoja">{clave}{texto}</div>
}
