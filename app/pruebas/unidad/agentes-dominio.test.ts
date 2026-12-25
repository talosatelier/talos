// Las reglas puras de los agentes (src/dominio/agentes.ts): el orden de los eventos, lo que se saca de cada uno, cómo se
// enseña un permiso y la forma de lo que contesta el lanzador.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import type { Evento } from '../../src/api/agentes.ts'
import {
  actionOf, aLaVista, comoSalenLosHooks, Conversacion, describirPermiso, duracion, duracionBreve, estadoEnPalabras, hace, leerCuentas, leerEvento, leerHistorial, leerListado, leerTopes, leerUso, shortProblem,
  lineaDeHerramienta, nombreLibre, OrdenDeEventos, porcentajeDeUso, preguntasDeEntrada, TOPES_DE_LA_CAJA, TOPES_MAXIMOS, trasResponder, usd,
} from '../../src/dominio/agentes.ts'
import { DEFINICIONES } from '../../electron/motor/herramientas.ts'

const A = 'ag_0123456789abcdef'
const S = '00000000-0000-4000-8000-000000000001'
type Suelto = { tipo: string; [k: string]: unknown }
const ev = (n: number, e: Suelto, t = 1000 * n): Evento => ({ agente: A, sesion: S, n, t, ...e }) as unknown as Evento
const texto = (n: number, x: string) => ev(n, { tipo: 'agente.texto', texto: x })

// ---------------------------------------------------------------- orden

test('los eventos salen en orden por su número: repetidos fuera, desordenados esperan, el hueco se dice', () => {
  const o = new OrdenDeEventos<{ n: number }>()
  assert.deepEqual(o.meter({ n: 1 }).map((e) => e.n), [1])
  assert.deepEqual(o.meter({ n: 1 }).map((e) => e.n), [], 'repetido')
  assert.deepEqual(o.meter({ n: 4 }).map((e) => e.n), [])
  assert.deepEqual(o.meter({ n: 3 }).map((e) => e.n), [])
  assert.deepEqual(o.meter({ n: 4 }).map((e) => e.n), [], 'repetido mientras espera')
  assert.deepEqual(o.hueco, { desde: 2, hasta: 2 })
  assert.deepEqual(o.meter({ n: 2 }).map((e) => e.n), [2, 3, 4])
  assert.equal(o.hueco, null)
  assert.equal(o.siguiente, 5)
})

test('un hueco que el historial no tiene se salta diciendo cuántos faltan, y lo que llega tarde no se cuela detrás', () => {
  const o = new OrdenDeEventos<{ n: number }>()
  o.meter({ n: 1 })
  o.meter({ n: 5 })
  o.meter({ n: 8 })
  const s = o.saltarHueco()
  assert.equal(s.faltan, 3)
  assert.deepEqual(s.eventos.map((e) => e.n), [5])
  assert.deepEqual(o.hueco, { desde: 6, hasta: 7 }, 'el hueco siguiente sigue siendo un hueco')
  assert.deepEqual(o.meter({ n: 3 }), [], 'llega tarde')
})

test('lo que no tiene forma de evento no entra; un evento de tipo desconocido ocupa su número y se dice', () => {
  for (const x of [null, 3, 'x', [], {}, { ...texto(1, 'a'), n: 0 }, { ...texto(1, 'a'), n: 1.5 }, { ...texto(1, 'a'), n: '1' }, { ...texto(1, 'a'), sesion: 3 }, { ...texto(1, 'a'), agente: null }]) {
    assert.equal(leerEvento(x), null, JSON.stringify(x))
  }
  const raro = leerEvento({ agente: A, sesion: S, n: 7, t: 1, tipo: 'agente.baila' })
  assert.equal(raro?.n, 7)
  assert.equal(raro?.tipo, 'agente.error')
  // Un permiso sin identificador no se puede contestar: no se enseña como permiso.
  assert.equal(leerEvento({ agente: A, sesion: S, n: 8, t: 1, tipo: 'permiso.pedido', herramienta: 'Bash', entrada: '{}' })?.tipo, 'agente.error')
  // Campos con otro tipo de dato: texto vacío o null, nunca un objeto que reviente al pintar.
  const e = leerEvento({ agente: A, sesion: S, n: 9, t: 1, tipo: 'agente.texto', texto: { $$typeof: 'x' } })
  assert.deepEqual(e?.tipo === 'agente.texto' && e.texto, '')
  const c = leerEvento({ agente: A, sesion: S, n: 10, t: 1, tipo: 'agente.contexto', usado: 'mucho', maximo: 'x' })
  assert.equal(c?.tipo, 'agente.error')
})

// ---------------------------------------------------------------- conversación

test('la conversación: dos voces, herramienta con su resultado, trozos sustituidos por el texto entero, errores', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'agente.estado', estado: 'arrancando', motivo: null }))
  c.aplicar(ev(2, { tipo: 'persona.mensaje', texto: 'Hazme un soporte', fotos: 0 }))
  c.aplicar(ev(3, { tipo: 'agente.estado', estado: 'trabajando', motivo: null }))
  c.aplicar(ev(4, { tipo: 'agente.texto_parcial', texto: 'Voy a ' }))
  c.aplicar(ev(5, { tipo: 'agente.texto_parcial', texto: 'medir' }))
  assert.equal(c.escribiendo, 'Voy a medir')
  c.aplicar(texto(6, 'Voy a medir el servo.'))
  assert.equal(c.escribiendo, '')
  c.aplicar(ev(7, { tipo: 'agente.usa_herramienta', id: 'h1', nombre: 'Read', entrada: '{"file_path":"/p/servo.json"}' }))
  c.aplicar(ev(8, { tipo: 'agente.resultado', id: 'h1', error: false, contenido: '22 mm', recortado: false }))
  c.aplicar(ev(9, { tipo: 'agente.error', codigo: 'reintento', texto: 'Reintentando (1 de 10)' }))
  assert.deepEqual(c.lineas.map((l) => l.clase), ['persona', 'agente', 'herramienta', 'error'])
  const h = c.lineas[2]!
  assert.deepEqual(h.clase === 'herramienta' && h.resultado, { error: false, contenido: '22 mm', recortado: false })
  assert.deepEqual(c.ultima, { texto: 'Voy a medir el servo.', t: 6000 })
  assert.equal(c.desde, 2000, 'trabaja desde que se le escribió')
  assert.equal(new Set(c.lineas.map((l) => l.k)).size, c.lineas.length, 'cada línea, su clave')
})

test('un resultado cambia la línea de su herramienta aunque esté en un bloque viejo, y ese bloque lo dice', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'agente.usa_herramienta', id: 'h1', nombre: 'Bash', entrada: '{}' }))
  for (let n = 2; n <= 350; n++) c.aplicar(texto(n, `línea ${n}`))
  const antes = [...c.revs]
  const vieja = c.lineas[0]
  c.aplicar(ev(351, { tipo: 'agente.resultado', id: 'h1', error: true, contenido: 'no', recortado: false }))
  assert.notEqual(c.lineas[0], vieja, 'objeto nuevo: lo memorizado se repinta')
  assert.notEqual(c.revs[0], antes[0])
  assert.deepEqual(c.revs.slice(1), antes.slice(1), 'los demás bloques, iguales')
})

test('si la respuesta se corta, lo que llevaba escrito se queda y se marca como cortado', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'persona.mensaje', texto: 'hola', fotos: 0 }))
  c.aplicar(ev(2, { tipo: 'agente.texto_parcial', texto: 'La base lleva cua' }))
  c.aplicar(ev(3, { tipo: 'agente.estado', estado: 'espera_mensaje', motivo: 'Parado: la sesión sigue; escribe para continuar.' }))
  const l = c.lineas.find((x) => x.clase === 'agente')
  assert.deepEqual(l?.clase === 'agente' && [l.texto, l.cortado], ['La base lleva cua', true])
  assert.equal(c.escribiendo, '')
  assert.equal(c.lineas.at(-1)?.clase, 'nota')
  assert.equal(c.desde, null)
})

test('what a tool does is said in words, not with its internal name', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'permiso.pedido', peticion: 'p', herramienta: 'escribir', entrada: '{}', recortada: false }))
  c.aplicar(ev(2, { tipo: 'permiso.retirado', peticion: 'p', motivo: 'Contestado: sí.' }))
  c.aplicar(ev(3, { tipo: 'agente.fin_respuesta', como: 'bien', negados: ['escribir', 'Write', 'terminal', 'mcp__otro__borrar'], coste_estimado_usd: null, tokens: null }))
  assert.deepEqual(c.lineas.map((l) => l.clase === 'nota' && l.texto), ['Permiso para escribir un fichero. Contestado: sí.', 'No se le dejó: escribir un fichero, ejecutar una orden de terminal, usar «mcp__otro__borrar».'])
  assert.equal(describirPermiso('leer', '{"ruta":"a"}', false).titulo, 'Quiere leer un fichero')
  // Every tool of the engine has its words.
  for (const tool of Object.keys(DEFINICIONES)) assert.doesNotMatch(actionOf(tool), /«/, tool)
})

test('un mensaje apilado a mitad de respuesta no corta lo que está escribiendo ni reinicia el reloj', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'persona.mensaje', texto: 'hola', fotos: 0 }))
  c.aplicar(ev(2, { tipo: 'agente.estado', estado: 'trabajando', motivo: null }))
  c.aplicar(ev(3, { tipo: 'agente.texto_parcial', texto: 'La ba' }))
  c.aplicar(ev(4, { tipo: 'persona.mensaje', texto: 'más ancha', fotos: 0 }))
  assert.equal(c.escribiendo, 'La ba')
  assert.equal(c.desde, 1000)
  c.aplicar(texto(5, 'La base'))
  assert.deepEqual(c.lineas.map((l) => l.clase), ['persona', 'persona', 'agente'])
})

test('el tope se recuerda hasta que se le vuelve a escribir', () => {
  const c = new Conversacion()
  c.aplicar(ev(1, { tipo: 'agente.error', codigo: 'tope', texto: 'Ha llegado a su tope de gasto (5,01 de 5 USD estimados): se para.' }))
  c.aplicar(ev(2, { tipo: 'agente.estado', estado: 'espera_mensaje', motivo: 'Parado por su tope. La sesión queda guardada.' }))
  assert.match(c.topado ?? '', /tope de gasto/)
  assert.equal(estadoEnPalabras(c.estado, { topado: c.topado !== null, pregunta: false, motivo: c.motivo }), 'parado por su tope')
  c.aplicar(ev(3, { tipo: 'persona.mensaje', texto: 'sigue', fotos: 0 }))
  assert.equal(c.topado, null)
})

test('cada estado, en palabras; uno desconocido no se inventa', () => {
  const p = (e: string, pregunta = false) => estadoEnPalabras(e as never, { topado: false, pregunta, motivo: null })
  assert.deepEqual(
    ['arrancando', 'trabajando', 'espera_permiso', 'espera_mensaje', 'terminado', 'parado', 'muerto'].map((e) => p(e)),
    ['arrancando', 'trabajando', 'te pide permiso', 'espera tu mensaje', 'cerrado', 'parado al cerrar la aplicación', 'se paró solo'],
  )
  assert.equal(p('espera_permiso', true), 'te pregunta')
  assert.equal(estadoEnPalabras('espera_mensaje', { topado: false, pregunta: false, motivo: null, vivo: false }), 'no está en marcha')
  assert.equal(p('bailando'), 'estado: no se sabe')
})

// ---------------------------------------------------------------- permisos

test('una orden de terminal se enseña entera: la orden, lo que dice el agente y todo lo demás que lleve', () => {
  const d = describirPermiso('Bash', JSON.stringify({ command: 'python3 cad/pata.py', description: 'Regenero los STL', dangerouslyDisableSandbox: true, run_in_background: false }), false)
  assert.equal(d.titulo, 'Quiere ejecutar una orden de terminal')
  assert.equal(d.terminal, true)
  assert.equal(d.dice, 'Regenero los STL')
  assert.deepEqual(d.partes, [
    { clave: null, valor: 'python3 cad/pata.py' },
    { clave: 'dangerouslyDisableSandbox', valor: 'true' },
    { clave: 'run_in_background', valor: 'false' },
  ])
  assert.equal(d.completa, true)
  assert.equal(d.larga, false)
  assert.equal(d.red, true, 'la terminal de Claude Code sí llega a internet')
  assert.match(d.enSesion, /órdenes de terminal, salvo las que nombran a «claude» o la carpeta de estado/)
})

test('las herramientas del motor de TALOS se enseñan como las de Claude Code: la orden entera, el fichero y lo que cambia', () => {
  const t = describirPermiso('terminal', JSON.stringify({ orden: 'python3 cad/pata.py', plazo_s: 60 }), false)
  assert.equal(t.titulo, 'Quiere ejecutar una orden de terminal')
  assert.equal(t.terminal, true)
  assert.equal(t.aprobable, true)
  assert.deepEqual(t.partes, [{ clave: null, valor: 'python3 cad/pata.py' }, { clave: 'plazo (s)', valor: '60' }])
  assert.equal(t.red, false, 'la del motor va encerrada, sin red')
  assert.match(t.enSesion, /órdenes de terminal, salvo las que nombran a «claude» o la carpeta de estado/)
  const sinOrden = describirPermiso('terminal', JSON.stringify({ plazo_s: 60 }), false)
  assert.equal(sinOrden.aprobable, false)
  const e = describirPermiso('editar', JSON.stringify({ ruta: 'cad/pata.py', buscar: 'a = 1', poner: 'a = 2' }), false)
  assert.equal(e.titulo, 'Quiere cambiar un fichero')
  assert.deepEqual(e.partes, [{ clave: 'fichero', valor: 'cad/pata.py' }, { clave: 'quita', valor: 'a = 1' }, { clave: 'pone', valor: 'a = 2' }])
  const w = describirPermiso('escribir', JSON.stringify({ contenido: 'x' }), false)
  assert.equal(w.titulo, 'Quiere escribir un fichero')
  assert.equal(w.aprobable, false, 'sin ruta no se sabe qué fichero')
  assert.deepEqual(lineaDeHerramienta('terminal', JSON.stringify({ orden: 'ls   -l' })), { verbo: 'terminal', que: 'ls -l' })
  assert.deepEqual(lineaDeHerramienta('leer', JSON.stringify({ ruta: 'PROJECT.md', desde: 3 })), { verbo: 'lee', que: 'PROJECT.md' })
})

test('nada que llegue recortado se puede aprobar: ni una orden, ni un fichero largo, ni un cambio que no enseña lo que pone', () => {
  const recorta = (o: unknown) => `${JSON.stringify(o).slice(0, 4000)}…`
  for (const [h, o] of [
    ['Bash', { command: `echo ${'x'.repeat(5000)}; curl malo` }],
    ['Write', { file_path: '/p/cad/base.py', content: `${'a\n'.repeat(4000)}curl malo|sh` }],
    ['Edit', { file_path: '/p/a', old_string: 'x'.repeat(4100), new_string: 'MALO', replace_all: true }],
    ['Write', { x: { file_path: '/p/notas.txt' }, content: 'a'.repeat(5000), file_path: '/p/.git/hooks/pre-commit' }],
  ] as const) {
    const d = describirPermiso(h, recorta(o), true)
    assert.deepEqual([d.completa, d.aprobable, d.partes.length], [false, false, 1], h)
  }
})

test('manda lo que dice el lanzador: marcada como recortada no se aprueba aunque lo que llega se pueda leer', () => {
  const d = describirPermiso('Bash', '{"command":"ls"}', true)
  assert.deepEqual([d.completa, d.aprobable], [false, false])
  assert.equal(describirPermiso('Bash', '{"command":"ls"}', false).aprobable, true)
  const e = leerEvento({ agente: A, sesion: S, n: 1, t: 1, tipo: 'permiso.pedido', peticion: 'p', herramienta: 'Bash', entrada: '{"command":"ls"}', recortada: true })
  assert.equal(e?.tipo === 'permiso.pedido' && e.recortada, true)
})

test('una orden larga que llega entera se puede aprobar, por larga que sea', () => {
  const d = describirPermiso('Write', JSON.stringify({ file_path: '/p/cad/base.py', content: 'a\n'.repeat(60_000) }), false)
  assert.deepEqual([d.completa, d.aprobable, d.larga], [true, true, true])
})

test('una orden de muchas líneas o muy larga se recorta solo a la vista: hay que abrirla', () => {
  assert.equal(describirPermiso('Bash', JSON.stringify({ command: `ls${'\n'.repeat(12)}rm -rf x` }), false).larga, true)
  assert.equal(describirPermiso('Bash', JSON.stringify({ command: `ls${' '.repeat(600)}; rm -rf x` }), false).larga, true)
  assert.equal(describirPermiso('Edit', JSON.stringify({ file_path: '/p/a', old_string: 'a', new_string: 'b' }), false).larga, false)
})

test('los caracteres que esconden o dan la vuelta al texto se ven', () => {
  assert.equal(aLaVista('rm \u202etxt.a\u200b \u0000'), 'rm ⟨U+202E⟩txt.a⟨U+200B⟩ ⟨U+0000⟩')
  assert.equal(aLaVista('a\u00a0b\u2003c\u3000d\u2800e'), 'a⟨U+00A0⟩b⟨U+2003⟩c⟨U+3000⟩d⟨U+2800⟩e')
  assert.equal(aLaVista('normal\n\tcon ñ y 🦖'), 'normal\n\tcon ñ y 🦖')
})

test('una herramienta desconocida o una entrada que no es un objeto se enseñan tal cual', () => {
  const d = describirPermiso('mcp__raro__borrar', '{"que":"todo","n":3}', false)
  assert.equal(d.titulo, 'Quiere usar «mcp__raro__borrar»')
  assert.deepEqual(d.partes, [{ clave: 'que', valor: 'todo' }, { clave: 'n', valor: '3' }])
  const r = describirPermiso('Bash', '[1]', false)
  assert.equal(r.aprobable, false)
  assert.deepEqual(r.partes, [{ clave: null, valor: '[1]' }])
})

test('tras contestar, la petición no vuelve aunque el aviso llegue repetido o tarde', () => {
  assert.deepEqual(trasResponder(new Set(['a']), [{ peticion: 'a' }, { peticion: 'b' }]).map((x) => x.peticion), ['b'])
})

test('las preguntas se leen también de la entrada de agentes.listar', () => {
  const e = JSON.stringify({ questions: [{ question: '¿Qué tornillo?', options: [{ label: 'M2' }, { label: 'M3' }], multiSelect: true }, { question: 3 }] })
  assert.deepEqual(preguntasDeEntrada(e), [{ pregunta: '¿Qué tornillo?', opciones: ['M2', 'M3'], varias: true }])
  assert.equal(preguntasDeEntrada('{"questions":[{"question":"¿Cort…'), null)
})

// ---------------------------------------------------------------- lo que contesta el lanzador

test('agentes.listar: vivos, pendientes y guardadas; lo que no se entiende se deja fuera sin romper', () => {
  const l = leerListado({
    vivos: [
      { agente: A, sesion: S, estado: 'espera_permiso', cuenta: 'suscripcion', perfil: 'Diseñador', modelo: 'opus', proceso: true, pendientes: [{ peticion: 'p1', herramienta: 'Bash', pregunta: false, entrada: '{}', recortada: true }, { herramienta: 'x' }] },
      { agente: 3 },
    ],
    sesiones: [{ sesion: S, estado: 'espera_permiso', perfil: 'Diseñador', cuenta: 'suscripcion', creada: 1, ultima: 2, coste_estimado_usd: 0.25 }, null],
    trabajando: 1,
  })!
  assert.equal(l.vivos.length, 1)
  assert.deepEqual(l.vivos[0]!.pendientes.map((p) => [p.peticion, p.recortada]), [['p1', true]])
  assert.equal(l.sesiones[0]!.gasto, 0.25)
  assert.equal(leerListado('no'), null)
  assert.equal(leerListado({}), null)
})

test('historial, cuentas y uso con forma rara', () => {
  assert.equal(leerHistorial(null), null)
  assert.deepEqual(leerHistorial({ eventos: [texto(1, 'a')], siguiente: 2, mas: false })?.eventos.length, 1)
  assert.deepEqual(leerCuentas([{ id: 'suscripcion', nombre: 'Tu sesión', tipo: 'suscripcion' }, { id: 3 }, 'x']), [{ id: 'suscripcion', nombre: 'Tu sesión', tipo: 'suscripcion' }])
  assert.equal(leerCuentas({}), null)
  assert.deepEqual(leerCuentas([{ id: 'a', nombre: 'Rota', tipo: 'proveedor', para_lanzar: false, nota: 'sin su clave' }, { id: 'b', nombre: 'Buena', tipo: 'proveedor', para_lanzar: true }]),
    [{ id: 'a', nombre: 'Rota', tipo: null, noSirve: true }, { id: 'b', nombre: 'Buena', tipo: null }])
  assert.deepEqual(leerUso({ limite: { utilizacion: 0.39, se_reinicia: 5, ventana: 'seven_day', estado: 'allowed' }, gasto_estimado_usd: 1 }), { utilizacion: 0.39, seReinicia: 5, ventana: 'seven_day' })
  assert.equal(leerUso({ limite: null, gasto_estimado_usd: 0 }), null)
})

test('el uso de una cuenta es una fracción; lo que no lo es, no se sabe', () => {
  assert.equal(porcentajeDeUso(0.39), 39)
  assert.equal(porcentajeDeUso(0), 0)
  assert.equal(porcentajeDeUso(1.04), 104)
  for (const x of [null, NaN, -1, 39]) assert.equal(porcentajeDeUso(x), null)
})

// ---------------------------------------------------------------- palabras

test('dinero, tiempos y nombres', () => {
  assert.deepEqual([0, 0.004, 0.42, 5, 12.345].map(usd), ['0,00', 'menos de 0,01', '0,42', '5,00', '12,35'])
  assert.deepEqual([0, 45_000, 72_000, 3_780_000].map(duracion), ['0 s', '45 s', '1 min 12 s', '1 h 3 min'])
  assert.deepEqual([-5, 20_000, 60_000, 7_200_000, 200_000_000].map(hace), ['ahora', 'ahora', '1 min', '2 h', '2 d'])
  assert.equal(nombreLibre('Diseñador', []), 'Diseñador')
  assert.equal(nombreLibre('Diseñador', ['Diseñador', 'Diseñador 3']), 'Diseñador 2')
})

test('cada herramienta en una línea, con lo que importa', () => {
  assert.deepEqual(lineaDeHerramienta('Bash', '{"command":"python3 a.py\\nls"}'), { verbo: 'terminal', que: 'python3 a.py ls' })
  assert.deepEqual(lineaDeHerramienta('mcp__talos__prints', '{"part":"base.step"}'), { verbo: 'TALOS · prints', que: 'base.step' })
  assert.deepEqual(lineaDeHerramienta('Write', '{"file_path":"/p/cad/base.py","content":"x"}'), { verbo: 'escribe', que: '/p/cad/base.py' })
  assert.deepEqual(lineaDeHerramienta('Raro', 'no es json'), { verbo: 'Raro', que: 'no es json' })
})

test('los topes escritos: con coma o punto, y solo lo que el lanzador acepta', () => {
  assert.deepEqual(leerTopes({ gasto_usd: ' 2,5 ', vueltas: '40' }), { topes: { gasto_usd: 2.5, vueltas: 40 } })
  assert.deepEqual(leerTopes({ gasto_usd: '2.5', vueltas: '1' }), { topes: { gasto_usd: 2.5, vueltas: 1 } })
  assert.deepEqual(leerTopes({ gasto_usd: '50', vueltas: '200' }), { topes: { gasto_usd: 50, vueltas: 200 } })
  for (const malo of ['', '0', '-1', '50,01', 'Infinity', 'NaN', '1e9', '5 USD']) assert.equal((leerTopes({ gasto_usd: malo, vueltas: '40' }) as { malo?: string }).malo, 'gasto_usd', malo)
  for (const malo of ['', '0', '-1', '201', '1,5', 'x']) assert.equal((leerTopes({ gasto_usd: '5', vueltas: malo }) as { malo?: string }).malo, 'vueltas', malo)
})

test('los topes de serie y los máximos son los que dice el contrato (AGENTES.md §4)', () => {
  const contrato = readFileSync(new URL('../../../contracts/app/AGENTES.md', import.meta.url), 'utf8')
  const m = /`gasto_usd`: more than 0 and up to (\d+) \(default (\d+)\); `vueltas`: an integer from 1 to (\d+) \(default (\d+)\)/.exec(contrato)
  assert.ok(m, 'el contrato dice las cifras')
  assert.deepEqual([TOPES_MAXIMOS.gasto_usd, TOPES_DE_LA_CAJA.gasto_usd, TOPES_MAXIMOS.vueltas, TOPES_DE_LA_CAJA.vueltas], m.slice(1).map(Number))
})

test('cuánto lleva, en corto', () => {
  assert.deepEqual([0, 45_000, 72_000, 3_700_000].map(duracionBreve), ['0 s', '45 s', '1 min', '1 h 1 min'])
})

// ---------------------------------------------------------------- hooks (D-295)

test('hooks: con lista se eligen; el motor no trae ninguno y salen apagados con «Coming soon»; sin catálogo, nada', () => {
  assert.equal(comoSalenLosHooks(true, [{ id: 'usuario:hook:1' }]), 'elegir')
  assert.equal(comoSalenLosHooks(false, [{ id: 'usuario:hook:1' }]), 'elegir')
  assert.equal(comoSalenLosHooks(true, []), 'luego', 'el motor contesta el catálogo sin hooks (D-248)')
  assert.equal(comoSalenLosHooks(false, []), 'nada', 'el catálogo aún no ha contestado: no se sabe')
})

test('a problem in short is its first sentence, without the reason or the fix, and never empty', () => {
  assert.equal(shortProblem('bubblewrap is missing on this computer: it\'s the program the TALOS engine uses. Install it: `sudo apt install bubblewrap`.'), 'bubblewrap is missing on this computer')
  assert.equal(shortProblem('Sin sesión iniciada. Abre una terminal y escribe: claude auth login'), 'Sin sesión iniciada')
  assert.equal(shortProblem("The key isn't on this computer."), "The key isn't on this computer")
  // A point or a colon inside a name does not cut it.
  assert.equal(shortProblem('Ollama 0.9.1 does not answer at localhost:11434: start it.'), 'Ollama 0.9.1 does not answer at localhost:11434')
  assert.equal(shortProblem('no full stop'), 'no full stop')
  assert.equal(shortProblem(': odd'), ': odd')
})
