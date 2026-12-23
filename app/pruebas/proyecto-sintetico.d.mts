// Tipos de proyecto-sintetico.mjs.
export function crearProyecto(carpeta: string, variante?: 'completo' | 'vacio'): {
  proyecto: string
  estado: string
  conjunto?: Record<string, unknown>
  recibos?: Record<string, Record<string, unknown>>
  ficheros?: Record<string, string>
  fueraDelEsquema?: string[]
}
export function cambiarSimula(proyecto: string, estado: string, veredicto: string, mensaje: string): void
export function reciboSintetico(o: Record<string, unknown>): Record<string, unknown>
