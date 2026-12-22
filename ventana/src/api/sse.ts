// Lector del flujo de eventos (§4.7: `text/event-stream`), leído con fetch porque EventSource no manda la clave.
// Sigue el formato del estándar: líneas `event:` y `data:` (varias `data:` se juntan con salto de línea), una línea
// en blanco cierra el evento, `:` al principio es un comentario, CR, LF o CRLF como fin de línea.

export interface EventoSse {
  evento: string
  datos: string
}

export class LectorSse {
  private resto = ''
  private evento = ''
  private datos: string[] = []
  private hayDatos = false
  private ultimoFueCr = false

  /** Mete un trozo de texto y devuelve los eventos que ha cerrado. */
  meter(trozo: string): EventoSse[] {
    let texto = trozo
    if (this.ultimoFueCr && texto.startsWith('\n')) texto = texto.slice(1)
    this.ultimoFueCr = texto.endsWith('\r')
    const todo = this.resto + texto
    const lineas = todo.split(/\r\n|\r|\n/)
    this.resto = lineas.pop() ?? ''
    const salida: EventoSse[] = []
    for (const l of lineas) {
      const e = this.linea(l)
      if (e) salida.push(e)
    }
    return salida
  }

  private linea(l: string): EventoSse | null {
    if (l === '') {
      if (!this.hayDatos) {
        this.evento = ''
        return null
      }
      const e = { evento: this.evento || 'message', datos: this.datos.join('\n') }
      this.evento = ''
      this.datos = []
      this.hayDatos = false
      return e
    }
    if (l.startsWith(':')) return null
    const i = l.indexOf(':')
    const campo = i === -1 ? l : l.slice(0, i)
    let valor = i === -1 ? '' : l.slice(i + 1)
    if (valor.startsWith(' ')) valor = valor.slice(1)
    if (campo === 'event') this.evento = valor
    else if (campo === 'data') {
      this.datos.push(valor)
      this.hayDatos = true
    }
    return null
  }
}
