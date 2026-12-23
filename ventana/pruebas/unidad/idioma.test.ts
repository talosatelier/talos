// Los dos idiomas de la ventana: que el inglés tenga lo mismo que el español (claves, huecos y plurales), que `t` y los
// formatos escriban como cada idioma, y que no quede español escrito a mano en lo que ve la persona (`src/` y `electron/`).
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { GRUPOS as GRUPOS_EN } from '../../src/idioma/en/index.ts'
import { GRUPOS as GRUPOS_ES } from '../../src/idioma/es/index.ts'
import { idioma, idiomaDelSistema, lista, miles, numero, numeroFijo, ponerIdioma, suscribirIdioma, t, tamano, tEn, type Texto } from '../../src/idioma/idioma.ts'
import { literales, textosJsx } from '../herramientas/literales.ts'

const RAIZ = fileURLToPath(new URL('../..', import.meta.url))
type Grupo = Readonly<Record<string, Texto>>
const huecos = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
const huecosDe = (v: Texto) => (typeof v === 'string' ? huecos(v) : [...new Set([...huecos(v.one), ...huecos(v.other), 'n'])].sort())

test('cada grupo tiene las mismas claves en los dos idiomas, y una clave está en un solo grupo', () => {
  assert.deepEqual(Object.keys(GRUPOS_EN).sort(), Object.keys(GRUPOS_ES).sort())
  const vistas = new Map<string, string>()
  for (const [nombre, es] of Object.entries(GRUPOS_ES as Record<string, Grupo>)) {
    const en = (GRUPOS_EN as Record<string, Grupo>)[nombre]!
    assert.deepEqual(Object.keys(en).sort(), Object.keys(es).sort(), `grupo ${nombre}`)
    for (const k of Object.keys(es)) {
      assert.ok(!vistas.has(k), `«${k}» está en ${vistas.get(k)} y en ${nombre}`)
      vistas.set(k, nombre)
    }
  }
  assert.ok(vistas.size > 1000, `solo ${vistas.size} claves`)
})

test('cada texto tiene en inglés los mismos huecos que en español, y es plural en los dos o en ninguno', () => {
  for (const [nombre, es] of Object.entries(GRUPOS_ES as Record<string, Grupo>)) {
    const en = (GRUPOS_EN as Record<string, Grupo>)[nombre]!
    for (const [k, v] of Object.entries(es)) {
      const w = en[k]!
      assert.equal(typeof w, typeof v, `${k}: plural en un idioma y no en el otro`)
      assert.deepEqual(huecosDe(w), huecosDe(v), `${k}: huecos distintos`)
      for (const s of typeof v === 'string' ? [v, w as string] : [v.one, v.other, (w as Exclude<Texto, string>).one, (w as Exclude<Texto, string>).other]) {
        assert.ok(s.trim() !== '' || k.endsWith('.vacio') || s === '', `${k}: vacío`)
      }
    }
  }
})

test('el inglés no lleva letras ni comillas del español', () => {
  // Lo que se nombra tal cual (una orden, un fichero del proyecto) va en su idioma: son nombres, no texto.
  const NOMBRES = /talos preparar|PROYECTO\.md|perfiles\.json|Español/g
  for (const en of Object.values(GRUPOS_EN as Record<string, Grupo>)) {
    for (const [k, v] of Object.entries(en)) {
      for (const s of typeof v === 'string' ? [v] : [v.one, v.other]) {
        assert.doesNotMatch(s.replace(NOMBRES, ''), /[¿¡«»ñáéíóú]/i, `${k}: «${s}»`)
      }
    }
  }
})

test('t: rellena los huecos, elige el plural con las reglas de cada idioma y sigue al idioma de ahora', () => {
  assert.equal(idioma(), 'es', 'las pruebas de unidad leen en español (pruebas/idioma-es.ts)')
  assert.equal(t('resto.cadena.dichoDe', { prueba: 'Se imprime', pieza: 'pata' }), '«Se imprime» de pata')
  assert.equal(tEn('en', 'resto.cadena.dichoDe', { prueba: 'Prints', pieza: 'leg' }), '“Prints” for leg')
  assert.equal(tEn('es', 'columna.barra.n', { n: 1 }), '1 agente')
  assert.equal(tEn('es', 'columna.barra.n', { n: 0 }), '0 agentes')
  assert.equal(tEn('en', 'columna.barra.n', { n: 1 }), '1 agent')
  assert.equal(tEn('en', 'columna.barra.n', { n: 2 }), '2 agents')
  let avisos = 0
  const quitar = suscribirIdioma(() => avisos++)
  try {
    ponerIdioma('en')
    assert.equal(t('columna.barra.n', { n: 3 }), '3 agents')
    ponerIdioma('en')
    assert.equal(avisos, 1, 'poner el mismo idioma no avisa')
  } finally {
    ponerIdioma('es')
    quitar()
  }
  assert.equal(avisos, 2)
  assert.equal(t('columna.barra.n', { n: 3 }), '3 agentes')
})

test('el idioma del sistema: español si empieza por «es», inglés en cualquier otro caso', () => {
  for (const x of ['es', 'es-ES', 'es_MX.UTF-8', 'ES', 'es@euro', ['', 'C', 'es-AR', 'en']]) assert.equal(idiomaDelSistema(x), 'es', String(x))
  for (const x of ['en-US', 'fr_FR.UTF-8', 'eu-ES', 'est', 'C', 'POSIX', '', null, undefined, [], ['ca-ES', 'es-ES']]) assert.equal(idiomaDelSistema(x), 'en', String(x))
})

test('números, miles, tamaños y listas se escriben como en cada idioma', () => {
  assert.equal(numero(0.4, 2, 'es'), '0,4')
  assert.equal(numero(0.4, 2, 'en'), '0.4')
  assert.equal(numero(-0.0001, 2, 'en'), '0')
  assert.equal(numeroFijo(1.5, 2, 'es'), '1,50')
  assert.equal(numeroFijo(1.5, 2, 'en'), '1.50')
  assert.equal(miles(12345, 'es'), '12\u2009345', 'con espacio fino, como el resto de la ventana')
  assert.equal(miles(12345, 'en'), '12,345')
  assert.equal(tamano(1_234_567, 'es'), '1,2 MB')
  assert.equal(tamano(1_234_567, 'en'), '1.2 MB')
  assert.equal(tamano(2_500_000, 'en'), '2.5 MB')
  assert.equal(tamano(50_000, 'en'), '50 kB')
  assert.equal(lista(['a', 'b', 'c'], 'es'), 'a, b y c')
  assert.equal(lista(['a', 'b', 'c'], 'en'), 'a, b, and c')
})

test('el aviso de la terminal es una frase entera en los dos idiomas, con una cosa o con varias', () => {
  const partes = ['noTraido', 'conflictos', 'errores', 'noBorrados', 'apartados'] as const
  for (const n of [1, 2]) for (const parte of partes) {
    const frase = (i: 'es' | 'en') => tEn(i, 'motor.copia.p.aviso', { partes: tEn(i, `motor.copia.p.${parte}`, { n, que: 'x', lista: 'a.txt' }) })
    assert.match(frase('es'), /^La terminal del agente (no )?ha \p{L}+ .*a\.txt/u, frase('es'))
    assert.match(frase('en'), /^The agent's terminal (did not|could not|set aside) .*a\.txt/, frase('en'))
  }
})

// --- Español escrito a mano en lo que ve la persona ---

// Ficheros enteros cuyo texto no lo lee la persona en la ventana.
const FICHEROS: Readonly<Record<string, string>> = {
  'electron/motor/herramientas.ts': 'las herramientas del motor: sus definiciones y sus resultados los lee el modelo',
  'electron/motor/conversacion.ts': 'lo que se le manda al modelo (las fotos y lo que no se puede mandar de ellas)',
  'electron/motor/permisos.ts': 'por qué no se deja algo: se le dice al modelo, como resultado de su herramienta',
  'electron/motor/copia.ts': 'lo que vuelve de una orden de la terminal, dicho al modelo; lo que ve la persona va por t() (motor.copia.*, lo mira motor-encierro-copia.test.ts en inglés)',
  'electron/lanzador/relevo.ts': 'el relevo MCP de los permisos: lo lee Claude Code',
  'electron/lanzador/validar.ts': 'lo que pide la página, validado: solo falla con una petición mal hecha (un fallo del programa); hace de contrato',
  'electron/motor/protocolo.ts': 'los mensajes entre el lanzador y el motor, validados: contrato interno',
  'src/ajustes/licencias.ts': 'lee LICENCIAS.md por sus títulos, que están en español',
}

// Textos sueltos: [fichero, trozo del texto, por qué no se traduce].
const SUELTOS: readonly (readonly [string, string, string])[] = [
  ['src/App.tsx', 'fallo provocado por la prueba', 'solo en modo pruebas'],
  ['src/App.tsx', 'la caja de los agentes', 'nombre de zona del límite de errores: es la clave de su texto (limite.zona.*)'],
  ['src/App.tsx', 'la columna de pruebas', 'nombre de zona del límite de errores: es la clave de su texto (limite.zona.*)'],
  ['src/componentes/Limite.tsx', 'la caja de los agentes', 'nombre de zona (clave de limite.zona.*)'],
  ['src/componentes/Limite.tsx', 'la columna de pruebas', 'nombre de zona (clave de limite.zona.*)'],
  ['src/ajustes/forma.ts', 'no se conoce y se ignora', 'nota de lo leído: solo va al registro'],
  ['src/ajustes/forma.ts', 'el fichero de ajustes', 'nota de lo leído: solo va al registro'],
  ['src/dominio/pruebas.ts', 'grupo vacío', 'error del programa, no de la persona'],
  ['src/dominio/veredictos.ts', 'no se pudo evaluar', 'categoría del contrato de veredictos; se traduce por su clave'],
  ['src/fotos.ts', 'no se abre', 'error interno del almacén de fotos: se recoge y se dice con fotos.noGuardada'],
  ['src/fotos.ts', 'no se guarda', 'error interno del almacén de fotos'],
  ['src/fotos.ts', 'no se codifica', 'error interno del almacén de fotos'],
  ['electron/arranque.ts', 'AppImage', 'la orden --perfil-apparmor: se lee en la terminal'],
  ['electron/cadena.ts', 'entrada que no se entiende', 'error interno: se recoge y no se enseña'],
  ['electron/lanzador/almacen.ts', 'no se pudo guardar el evento', 'error interno: va al registro'],
  ['electron/lanzador/almacen.ts', 'sesión no válida', 'error del programa'],
  ['electron/lanzador/almacen.ts', 'al leerlo se saltaría', 'error interno: va al registro'],
  ['electron/lanzador/catalogo.ts', 'Las órdenes de TALOS (se_imprime', 'descripción del servidor MCP para el agente'],
  ['electron/lanzador/electron.ts', 'Solo la página de la ventana habla', 'solo lo ve quien no es la página'],
  ['electron/lanzador/lanzador.ts', 'la imagen número', 'las fotos, dichas al agente'],
  ['electron/lanzador/lanzador.ts', 'de este mensaje), guardada en', 'las fotos, dichas al agente'],
  ['electron/lanzador/lanzador.ts', 'La persona no ha escrito nada de ella', 'las fotos, dichas al agente'],
  ['electron/lanzador/lanzador.ts', 'La persona dice de ella', 'las fotos, dichas al agente'],
  ['electron/lanzador/lanzador.ts', '»', 'cierre de la cita de una foto, dicha al agente'],
  ['electron/lanzador/lanzador.ts', 'El mensaje de la persona:', 'para el agente'],
  ['electron/lanzador/lanzador.ts', 'Petición de permiso', 'protocolo del relevo de permisos'],
  ['electron/lanzador/lanzador.ts', 'no se puede leer la ficha de la sesión', 'error interno: va al registro'],
  ['electron/lanzador/lanzador.ts', 'El agente se está parando.', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/lanzador.ts', 'Esa herramienta es de la aplicación', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/lanzador.ts', 'Fuera de la carpeta del proyecto: no se deja.', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/lanzador.ts', 'La carpeta de estado de TALOS se lee', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/lanzador.ts', 'Demasiados permisos sin contestar', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/lanzador.ts', 'La persona ha dicho que no.', 'respuesta a un permiso: la lee el agente'],
  ['electron/lanzador/perfil.ts', '- ', 'instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', '## ', 'instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', 'Skills del perfil', 'instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', '»', 'cierre de «Skills del perfil «…»», instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', 'Sus ficheros están en', 'instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', 'se lee y no se escribe', 'instrucciones para el agente'],
  ['electron/lanzador/perfil.ts', 'Son las únicas que dejan recibos', 'instrucciones para el agente'],
  ['electron/lanzador/sitios.ts', '/no/hay', 'una ruta que no existe'],
  ['electron/motor/cliente-openai.ts', 'la llamada no dice qué herramienta', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/encierro.ts', 'No se ha podido lanzar el encierro', 'salida de la orden: la lee el modelo'],
  ['electron/motor/http.ts', 'los argumentos no son', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/mcp.ts', 'talos-mcp', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/mcp.ts', 'no se sabe si esa orden de TALOS se ha hecho', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', '## Dónde trabajas', 'instrucciones para el modelo'],
  ['electron/motor/motor.ts', '- ', 'instrucciones para el modelo'],
  ['electron/motor/motor.ts', 'se lee y no se escribe', 'instrucciones para el modelo'],
  ['electron/motor/motor.ts', 'las rutas relativas van desde ahí', 'instrucciones para el modelo'],
  ['electron/motor/motor.ts', 'está fuera del proyecto y no se manda', 'las fotos, dichas al modelo'],
  ['electron/motor/motor.ts', 'La persona dice de ella', 'las fotos, dichas al modelo'],
  ['electron/motor/motor.ts', '»', 'cierre de la cita de una foto, dicha al modelo'],
  ['electron/motor/motor.ts', 'No se ha hecho', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'entrada no válida', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'Vuelve a llamarla con un objeto JSON', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'No se deja: ', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'Entrada no válida: ', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'La persona ha dicho que no', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/motor.ts', 'Las órdenes de TALOS no están (', 'resultado de herramienta: lo lee el modelo'],
  ['electron/motor/sesion.ts', 'La sesión se cortó antes de acabar esta herramienta', 'resultado de herramienta al retomar: lo lee el modelo'],
  ['electron/preload.ts', 'alEvento espera una función', 'error del programa'],
  ['electron/lanzador/proveedores.ts', 'comprobación mal formada en ', 'error del programa: proveedores.json del repo mal formado (lo mira proveedores.test.ts)'],
  ['electron/lanzador/proveedores.ts', ' sin url ni accesos', 'error del programa: proveedores.json del repo mal formado (lo mira proveedores.test.ts)'],
  ['electron/programa-aparte-canal.ts', 'el servicio contestó', 'error interno: se recoge y se dice con resto.sim.noLee'],
]

// Español: una letra o un signo suyo, o dos palabras suyas distintas, en un texto de dos palabras o más.
const PALABRAS = /(?<![\p{L}\d_.-])(?:de|la|el|los|las|no|se|que|en|con|por|para|una?|del|al|hay|está|ya|lo|su|sus|pero|como|más|sin|ni|le)(?![\p{L}\d_-])/giu
const RAROS = /[áéíóúñ¿¡«»]/i
const pareceEspanol = (s: string) => /\p{L}{2,}[\s\p{P}]+\p{L}{2,}/u.test(s) && (RAROS.test(s) || new Set((s.match(PALABRAS) ?? []).map((x) => x.toLowerCase())).size >= 2)
// Lo que va al registro (con su prefijo, o dentro de console.*) no lo ve la persona.
const deRegistro = (texto: string, antes: string) => /^\s*(?:\[talos\]|lanzador:)/.test(texto) || /\b(?:console\.\w+|registrar|process\.std(?:err|out)\.write)\(/.test(antes)

function fuentes(): string[] {
  const r: string[] = []
  const recorrer = (d: string) => {
    for (const n of readdirSync(d)) {
      const p = join(d, n)
      if (statSync(p).isDirectory()) recorrer(p)
      else if (/\.tsx?$/.test(n) && !n.endsWith('.d.ts')) r.push(p)
    }
  }
  recorrer(join(RAIZ, 'src'))
  recorrer(join(RAIZ, 'electron'))
  return r
}

test('no queda español escrito a mano en lo que ve la persona (src/ y electron/), salvo lo dicho con su porqué', () => {
  const sobran: string[] = []
  const usados = new Set<string>()
  for (const f of fuentes()) {
    const r = relative(RAIZ, f).split('\\').join('/')
    if (r.startsWith('src/idioma/') || FICHEROS[r]) continue
    const fuente = readFileSync(f, 'utf8')
    for (const l of [...literales(fuente), ...(r.endsWith('.tsx') ? textosJsx(fuente) : [])]) {
      if (!(pareceEspanol(l.texto) || /[«»¿¡]/.test(l.texto)) || deRegistro(l.texto, l.antes)) continue
      const suelto = SUELTOS.find(([fichero, trozo]) => fichero === r && l.texto.includes(trozo))
      if (suelto) usados.add(`${suelto[0]}|${suelto[1]}`)
      else sobran.push(`${r}:${l.linea}: ${l.texto.slice(0, 100)}`)
    }
  }
  assert.deepEqual(sobran, [], 'texto en español sin pasar por t() (o falta su excepción, con su porqué)')
  // Una excepción que ya no hace falta se quita: si no, tapa lo que venga después.
  assert.deepEqual(SUELTOS.filter(([f, trozo]) => !usados.has(`${f}|${trozo}`)).map(([f, trozo]) => `${f}: ${trozo}`), [])
  for (const f of Object.keys(FICHEROS)) assert.ok(statSync(join(RAIZ, f)).isFile(), `${f} ya no está`)
})

test('el detector ve el español donde está (cadenas y texto de JSX) y no en el inglés, los comentarios, las expresiones regulares ni el código', () => {
  const fuente = [
    "// un comentario que no se traduce",
    "const a = 'No se puede abrir el proyecto.'",
    "const b = `Hay ${n} piezas en el conjunto`",
    "const c = 'The project can\\'t be opened.'",
    "const d = /^(?:Parado|Stopped)\\b/.test(x) ? 1 : 2",
    "/* otro comentario: no se dice */ const e = \"sin decir por qué\"",
    "console.warn(`[talos] no se ha podido leer`)",
  ].join('\n')
  const vistos = literales(fuente).filter((l) => pareceEspanol(l.texto) && !deRegistro(l.texto, l.antes)).map((l) => [l.linea, l.texto])
  assert.deepEqual(vistos, [[2, 'No se puede abrir el proyecto.'], [3, ' piezas en el conjunto'], [6, 'sin decir por qué']])
  // Y el texto suelto de JSX: el de las etiquetas, no el código que va entre un `>` y una llave.
  const jsx = [
    'const a = <p className="x">Lo que dice: {texto}</p>',
    'const b = <p>«{d.dice}»</p>',
    'if (n > tamaño) { hacer() }',
    "const c = <span>{t('arbol.mas', { n })}</span>",
  ].join('\n')
  assert.deepEqual(textosJsx(jsx).filter((l) => pareceEspanol(l.texto) || /[«»¿¡]/.test(l.texto)).map((l) => [l.linea, l.texto]), [[1, 'Lo que dice:'], [2, '«'], [2, '»']])
})
