// Comparar dos JSON «por contenido» como lo hace scripts/informe_proyecto.py (`canonico`): claves ordenadas, sin
// espacios; una clave repetida deja el fichero sin forma canónica; 1, 1.0 y true son distintos (en Python un entero
// y un real no se escriben igual), pero 1.5 y 1.50 son iguales. JSON.parse no distingue 1 de 1.0, así que aquí hay
// un lector propio que guarda de qué clase es cada número.

class ErrorJson extends Error {}

function leer(texto) {
  let i = 0
  const espacios = () => {
    while (i < texto.length && ' \t\n\r'.includes(texto[i])) i++
  }
  const valor = () => {
    espacios()
    const c = texto[i]
    if (c === '{') return objeto()
    if (c === '[') return lista()
    if (c === '"') return cadena()
    if (c === 't' && texto.startsWith('true', i)) { i += 4; return { t: 'b', v: true } }
    if (c === 'f' && texto.startsWith('false', i)) { i += 5; return { t: 'b', v: false } }
    if (c === 'n' && texto.startsWith('null', i)) { i += 4; return { t: 'n' } }
    return numero()
  }
  const objeto = () => {
    i++
    const pares = new Map()
    espacios()
    if (texto[i] === '}') { i++; return { t: 'o', v: pares } }
    for (;;) {
      espacios()
      if (texto[i] !== '"') throw new ErrorJson('clave')
      const k = cadena().v
      espacios()
      if (texto[i] !== ':') throw new ErrorJson(':')
      i++
      if (pares.has(k)) throw new ErrorJson('clave repetida')
      pares.set(k, valor())
      espacios()
      if (texto[i] === ',') { i++; continue }
      if (texto[i] === '}') { i++; return { t: 'o', v: pares } }
      throw new ErrorJson('objeto')
    }
  }
  const lista = () => {
    i++
    const v = []
    espacios()
    if (texto[i] === ']') { i++; return { t: 'l', v } }
    for (;;) {
      v.push(valor())
      espacios()
      if (texto[i] === ',') { i++; continue }
      if (texto[i] === ']') { i++; return { t: 'l', v } }
      throw new ErrorJson('lista')
    }
  }
  const cadena = () => {
    const m = /^"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/.exec(texto.slice(i))
    if (!m) throw new ErrorJson('cadena')
    i += m[0].length
    return { t: 's', v: JSON.parse(m[0]) }
  }
  const numero = () => {
    const m = /^-?(?:0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?/.exec(texto.slice(i))
    if (!m) throw new ErrorJson('valor')
    i += m[0].length
    if (m[1] === undefined && m[2] === undefined) return { t: 'i', v: BigInt(m[0]).toString() }
    const x = Number(m[0])
    return { t: 'f', v: Object.is(x, -0) ? '-0' : String(x) }
  }
  const v = valor()
  espacios()
  if (i !== texto.length) throw new ErrorJson('sobra texto')
  return v
}

function escribir(n) {
  switch (n.t) {
    case 'o': {
      const claves = [...n.v.keys()].sort((a, b) => {
        const x = [...a].map((c) => c.codePointAt(0))
        const y = [...b].map((c) => c.codePointAt(0))
        for (let k = 0; k < Math.min(x.length, y.length); k++) if (x[k] !== y[k]) return x[k] - y[k]
        return x.length - y.length
      })
      return '{' + claves.map((k) => JSON.stringify(k) + ':' + escribir(n.v.get(k))).join(',') + '}'
    }
    case 'l': return '[' + n.v.map(escribir).join(',') + ']'
    case 's': return JSON.stringify(n.v)
    case 'b': return n.v ? 'true' : 'false'
    case 'n': return 'null'
    case 'i': return 'i' + n.v
    case 'f': return 'f' + n.v
  }
  throw new ErrorJson('nodo')
}

/** La forma canónica de unos bytes JSON, o null si no son JSON en UTF-8 o repiten una clave. */
export function canonico(bytes) {
  let texto
  try {
    texto = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    return null
  }
  if (texto.charCodeAt(0) === 0xfeff) return null
  try {
    return escribir(leer(texto))
  } catch (e) {
    if (e instanceof ErrorJson || e instanceof RangeError || e instanceof SyntaxError) return null
    throw e
  }
}

/** ¿Mismo contenido? Bytes iguales, o la misma forma canónica. */
export function mismoContenido(a, b) {
  if (Buffer.from(a).equals(Buffer.from(b))) return true
  const ca = canonico(a)
  return ca !== null && ca === canonico(b)
}
