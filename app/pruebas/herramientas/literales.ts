// Los literales de texto de un fichero TypeScript, sin comentarios: comillas simples, dobles y las partes fijas de las
// plantillas, con su línea; y el texto suelto de JSX (`<p>«{x}»</p>`). Lo usa la prueba que busca español sin traducir
// (`pruebas/unidad/idioma.test.ts`). No es un analizador entero: distingue una expresión regular de una división por lo
// que va delante, y el texto de JSX por ir entre `>` y `<` o `{`, que basta para este código.

export interface Literal { linea: number; texto: string; antes: string }

const ANTES_DE_REGEX = /(?:^|[(,=:[!&|?{};+\-*%<>~^]|\breturn|\btypeof|\bcase|\bin|\bof|=>)\s*$/

export function literales(fuente: string): Literal[] {
  return leer(fuente).salida
}

/** El texto suelto de JSX (solo en .tsx): lo que queda entre `>` y `<` (o `{`, o desde `}`) sin comentarios ni cadenas. */
export function textosJsx(fuente: string): Literal[] {
  const limpio = leer(fuente).limpio
  const r: Literal[] = []
  for (const m of limpio.matchAll(/[>}]([^<>{}]*)[<{]/g)) {
    const texto = m[1]!.replace(/\s+/g, ' ').trim()
    // Código entre un `>` y una llave (una comparación, un tipo genérico, una flecha) no es texto de JSX.
    if (!/[\p{L}«»¿¡]/u.test(texto) || /[=;]|\b(?:const|let|return|async|await|Promise|void)\b|[\w)]\s*:\s*\w+[,)]/u.test(texto)) continue
    const linea = limpio.slice(0, m.index).split('\n').length
    r.push({ linea, texto, antes: '' })
  }
  return r
}

function leer(fuente: string): { salida: Literal[]; limpio: string } {
  const salida: Literal[] = []
  const limpio = fuente.split('') // por unidades de UTF-16, como los índices
  const borrar = (desde: number, hasta: number) => { for (let k = desde; k < hasta && k < limpio.length; k++) if (limpio[k] !== '\n') limpio[k] = ' ' }
  let i = 0
  let linea = 1
  let codigo = '' // lo último de código (sin cadenas), para saber qué va delante
  const pila: number[] = [] // llaves abiertas dentro de `${…}`: cuántas hay en cada nivel de plantilla
  const n = fuente.length
  const avanzar = (c: string) => { if (c === '\n') linea++ }
  const lineaDe = (desde: number) => fuente.slice(Math.max(0, fuente.lastIndexOf('\n', desde - 1) + 1), desde)
  const leerPlantilla = () => {
    // i está justo después de la comilla invertida o de la llave que cierra un `${…}`
    let trozo = ''
    let empieza = linea
    const ini = i
    while (i < n) {
      const c = fuente[i]!
      if (c === '\\') { trozo += fuente.slice(i, i + 2); avanzar(fuente[i + 1] ?? ''); i += 2; continue }
      if (c === '`') { i++; borrar(ini - 1, i); salida.push({ linea: empieza, texto: trozo, antes: lineaDe(ini) }); return 'fin' }
      if (c === '$' && fuente[i + 1] === '{') { i += 2; borrar(ini - 1, i); salida.push({ linea: empieza, texto: trozo, antes: lineaDe(ini) }); pila.push(0); return 'hueco' }
      avanzar(c)
      trozo += c
      i++
    }
    void empieza
    return 'fin'
  }
  while (i < n) {
    const c = fuente[i]!
    const d = fuente[i + 1]
    if (c === '/' && d === '/') { const ini = i; while (i < n && fuente[i] !== '\n') i++; borrar(ini, i); continue }
    if (c === '/' && d === '*') { const f = fuente.indexOf('*/', i + 2); const fin = f < 0 ? n : f + 2; for (let k = i; k < fin; k++) avanzar(fuente[k]!); borrar(i, fin); i = fin; continue }
    if (c === "'" || c === '"') {
      const ini = i
      let trozo = ''
      i++
      while (i < n && fuente[i] !== c && fuente[i] !== '\n') {
        if (fuente[i] === '\\') { trozo += fuente.slice(i, i + 2); i += 2; continue }
        trozo += fuente[i]
        i++
      }
      i++
      borrar(ini, i)
      salida.push({ linea, texto: trozo, antes: lineaDe(ini) })
      codigo += ' 0'
      continue
    }
    if (c === '`') { i++; if (leerPlantilla() === 'fin') codigo += ' 0'; continue }
    if (c === '/' && ANTES_DE_REGEX.test(codigo)) {
      // expresión regular: hasta la barra que la cierra (fuera de una clase […])
      const ini = i
      i++
      let clase = false
      while (i < n && fuente[i] !== '\n') {
        const x = fuente[i]!
        if (x === '\\') { i += 2; continue }
        if (x === '[') clase = true
        else if (x === ']') clase = false
        else if (x === '/' && !clase) break
        i++
      }
      i++
      while (i < n && /[a-z]/.test(fuente[i]!)) i++
      borrar(ini, i)
      codigo += ' 0'
      continue
    }
    if (pila.length > 0) {
      if (c === '{') pila[pila.length - 1]!++
      else if (c === '}') {
        if (pila[pila.length - 1] === 0) { pila.pop(); i++; if (leerPlantilla() === 'fin') codigo += ' 0'; continue }
        pila[pila.length - 1]!--
      }
    }
    avanzar(c)
    codigo = (codigo + c).slice(-40)
    i++
  }
  return { salida, limpio: limpio.join('') }
}
