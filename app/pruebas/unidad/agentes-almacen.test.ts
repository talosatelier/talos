// El almacén de agentes (src/agentes.ts) contra el lanzador de pega: orden de eventos, huecos, permisos, envíos, gasto.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Agentes, puenteDeAgentes, type AgenteVista, type Memoria } from '../../src/agentes.ts'
import { crearPega, type OpcionesPega, type Pega } from '../puente-agentes-pega.ts'

const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms))
async function hasta(f: () => boolean, que: string, ms = 5000): Promise<void> {
  const t0 = Date.now()
  while (!f()) {
    if (Date.now() - t0 > ms) assert.fail(`no llega: ${que}`)
    await dormir(10)
  }
}
const memoria = (s: string | null = null): Memoria & { s: string | null } => ({ s, leer() { return this.s }, guardar(x) { this.s = x } })

async function con(o: OpcionesPega, f: (a: Agentes, p: Pega, m: ReturnType<typeof memoria>) => Promise<void>, m = memoria()): Promise<void> {
  const p = crearPega(o)
  const a = new Agentes(p.puente, m)
  a.iniciar()
  try {
    await hasta(() => a.estado.conexion !== 'conectando' && (a.estado.cuentas[0]?.sesion ?? null) !== null, 'conectar')
    // The agents of the list are shown up to 50 ms after the connection is ready.
    await hasta(() => a.estado.conexion !== 'lista' || a.estado.agentes.length >= (o.semilla?.length ?? 0), 'the agents of the list')
    await f(a, p, m)
  } finally {
    a.parar()
  }
}
const uno = (a: Agentes): AgenteVista => a.estado.agentes[0]!
const clases = (a: Agentes) => uno(a).lineas.map((l) => l.clase)
const textosDe = (a: Agentes) => uno(a).lineas.flatMap((l) => (l.clase === 'agente' ? [l.texto] : []))
const de = (p: Pega, tipo: string) => p.peticiones.filter((x) => x.tipo === tipo)

test('sin puente, o con algo que no lo es, no hay agentes', () => {
  for (const x of [undefined, null, {}, 3, { pedir: 1, alEvento: () => 1 }]) assert.equal(puenteDeAgentes(x), null)
  assert.ok(puenteDeAgentes(crearPega().puente))
})

test('sin ninguno elegido, lo escrito lanza uno de función «diseñar», con la cuenta elegida, los topes dichos y la habilidad de TALOS', async () => {
  await con({ cuentas: [{ id: 'suscripcion', nombre: 'Mía', tipo: 'suscripcion' }, { id: 'api_1', nombre: 'Clave', tipo: 'clave_api' }] }, async (a, p, m) => {
    a.elegirCuenta('api_1')
    assert.equal(await a.enviar('Hazme un soporte'), true)
    const l = de(p, 'agente.lanzar')
    assert.equal(l.length, 1)
    assert.deepEqual({ ...l[0], id: '' }, {
      id: '', tipo: 'agente.lanzar', cuenta: 'api_1', encargo: 'Hazme un soporte', topes: { gasto_usd: 5, vueltas: 40 },
      perfil: { nombre: 'Diseñador', funcion: 'diseñar', como_actua: '', instrucciones_fijas: [], skills: ['talos:talos'], hooks: [], mcp: ['talos'], permisos: 'normal' },
    })
    await hasta(() => a.estado.agentes.length === 1 && uno(a).lineas.length > 0, 'el agente')
    assert.equal(a.estado.elegida, uno(a).sesion)
    assert.deepEqual([uno(a).nombre, uno(a).estado, uno(a).vivo, uno(a).tope?.gasto_usd], ['Diseñador', 'trabajando', true, 5])
    assert.deepEqual(clases(a), ['persona'])
    // El siguiente mensaje va a ese agente; con «agente nuevo» elegido se lanza otro, con otro nombre.
    await a.enviar('Más ancho')
    assert.deepEqual(de(p, 'agente.mensaje').map((x) => x.tipo === 'agente.mensaje' && [x.agente, x.texto]), [[uno(a).agente, 'Más ancho']])
    a.elegir(null)
    await a.enviar('Otro')
    await hasta(() => a.estado.agentes.length === 2, 'el segundo')
    assert.deepEqual(a.estado.agentes.map((x) => x.nombre).sort(), ['Diseñador', 'Diseñador 2'])
    assert.equal(JSON.parse(m.s!).elegida, a.estado.elegida)
  })
})

test('los eventos que llegan antes que la respuesta de lanzar no se pierden', async () => {
  await con({}, async (a, p) => {
    p.retener('agente.lanzar')
    const r = a.enviar('Hola')
    await dormir(20)
    p.soltar('agente.lanzar')
    assert.equal(await r, true)
    await hasta(() => a.estado.agentes.length === 1 && uno(a).lineas.length === 1, 'el encargo')
    assert.equal(uno(a).estado, 'trabajando')
    assert.equal(de(p, 'sesion.historial').length, 0, 'sin huecos no se pide el historial')
  })
})

test('doble envío: sale uno; si falla, dice por qué y el borrador se queda', async () => {
  await con({ maldades: { 'agente.lanzar': { error: { codigo: 'tope', texto: 'Ya hay 2 agentes trabajando (el tope es 2).' } } } }, async (a, p, m) => {
    a.apuntarBorrador('Hazme un soporte')
    const [x, y] = await Promise.all([a.enviar('Hazme un soporte'), a.enviar('Hazme un soporte')])
    assert.deepEqual([x, y], [false, false])
    assert.equal(de(p, 'agente.lanzar').length, 1)
    assert.deepEqual(a.estado.avisoEnvio, { codigo: 'tope', titulo: 'Se ha llegado a un tope.', texto: 'Ya hay 2 agentes trabajando (el tope es 2).' })
    assert.equal(a.borrador, 'Hazme un soporte')
    assert.equal(new Agentes(p.puente, m).borrador, 'Hazme un soporte', 'tras recargar sigue')
    assert.equal(a.estado.enviando, false)
  })
})

test('el puente que se rompe o contesta cualquier cosa no deja la caja encendida sin más: dice que no se sabe', async () => {
  for (const maldad of [{ rompe: true }, { contesta: null }, { contesta: { id: 'otro', ok: true, dato: null } }, { contesta: 'hola' }] as const) {
    await con({ maldades: { 'agente.lanzar': maldad as never } }, async (a) => {
      assert.equal(await a.enviar('x'), false)
      assert.ok(a.estado.avisoEnvio)
      assert.equal(a.estado.agentes.length, 0)
    })
  }
})

test('repetidos y desordenados: cada cosa una vez y en su sitio, sin pedir el historial de más', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    const es = ['uno', 'dos', 'tres'].map((texto) => p.emitir(s, { tipo: 'agente.texto', texto }, { entregar: false }))
    for (const i of [2, 0, 0, 1, 2]) p.entregar(es[i])
    await hasta(() => textosDe(a).length === 3, 'los tres')
    await dormir(100)
    assert.deepEqual(textosDe(a), ['uno', 'dos', 'tres'])
  })
})

test('un evento perdido se recupera del historial; uno que no se guardó se dice y no congela lo demás', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    p.emitir(s, { tipo: 'agente.texto', texto: 'perdido' }, { entregar: false })
    p.emitir(s, { tipo: 'agente.texto', texto: 'visto' })
    await hasta(() => textosDe(a).length === 2, 'el perdido')
    assert.deepEqual(textosDe(a), ['perdido', 'visto'])
    p.emitir(s, { tipo: 'agente.texto', texto: 'nunca' }, { entregar: false, guardar: false })
    p.emitir(s, { tipo: 'agente.texto', texto: 'después' })
    await hasta(() => textosDe(a).length === 3, 'lo de después')
    assert.deepEqual(textosDe(a), ['perdido', 'visto', 'después'])
    assert.ok(uno(a).lineas.some((l) => l.clase === 'nota' && /falta 1 cosa/.test(l.texto)))
  })
})

test('con el historial roto, lo que llega en vivo se enseña igual y dice lo que falta', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    p.maldades['sesion.historial'] = { error: { codigo: 'interno', texto: 'No se puede leer el historial de esta sesión.' } }
    p.emitir(s, { tipo: 'agente.texto', texto: 'perdido' }, { entregar: false })
    p.emitir(s, { tipo: 'agente.texto', texto: 'visto' })
    await hasta(() => textosDe(a).length === 1 && uno(a).historial === 'error', 'lo visto', 8000)
    assert.equal(uno(a).historial, 'error')
    assert.match(uno(a).errorHistorial ?? '', /No se puede leer/)
  })
})

test('al abrir con agentes en marcha: se leen enteros (por páginas), con su permiso, y se sigue con el último', async () => {
  const sueltos = [{ tipo: 'persona.mensaje', texto: 'Hola', fotos: 0 }, ...Array.from({ length: 4500 }, (_, i) => ({ tipo: 'agente.texto', texto: `t${i}` }))]
  await con({ semilla: [{ creada: 1, estado: 'trabajando', sueltos }, { creada: 2, estado: 'muerto', vivo: false, perfil: 'Otro', sueltos: [{ tipo: 'agente.texto', texto: 'viejo' }] }] }, async (a, p) => {
    const viva = a.estado.agentes.find((x) => x.vivo)!
    assert.equal(a.estado.elegida, viva.sesion)
    await hasta(() => a.estado.agentes.find((x) => x.vivo)!.lineas.length === 4501, 'todo el historial')
    assert.ok(de(p, 'sesion.historial').length >= 3)
    const otra = a.estado.agentes.find((x) => !x.vivo)!
    assert.deepEqual([otra.historial, otra.lineas.length, otra.deAhora], ['sin_pedir', 0, false], 'la guardada no se lee hasta abrirla')
    a.elegir(otra.sesion)
    await hasta(() => a.estado.agentes.find((x) => !x.vivo)!.lineas.length === 1, 'la guardada')
  })
})

test('permisos: dos a la vez, contestar uno quita solo ese; el aviso repetido o tardío no lo resucita', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    const p1 = p.permiso(s, 'Bash', { command: 'ls' })
    const p2 = p.permiso(s, 'Write', { file_path: '/p/a', content: 'x' })
    const pedido = p.agentes[0]!.eventos.find((e) => e.tipo === 'permiso.pedido')
    await hasta(() => uno(a).pendientes.length === 2, 'los dos')
    await Promise.all([a.responderPermiso(p1, 'si'), a.responderPermiso(p1, 'si')])
    assert.deepEqual(de(p, 'permiso.responder').map((x) => ({ ...x, id: '' })), [{ id: '', tipo: 'permiso.responder', peticion: p1, decision: 'si' }])
    p.entregar(pedido)
    await dormir(80)
    assert.deepEqual(uno(a).pendientes.map((x) => x.peticion), [p2])
    await a.responderPermiso(p2, 'no', { motivo: ' así no ' })
    assert.deepEqual({ ...de(p, 'permiso.responder')[1], id: '' }, { id: '', tipo: 'permiso.responder', peticion: p2, decision: 'no', motivo: 'así no' })
    await hasta(() => uno(a).pendientes.length === 0 && uno(a).estado === 'trabajando', 'ninguno')
  })
})

test('un permiso adelantado a un hueco se enseña ya; uno retirado desaparece; uno del historial de un muerto no sale', async () => {
  await con({ semilla: [{ estado: 'muerto', vivo: false, sueltos: [{ tipo: 'permiso.pedido', peticion: 'viejo', herramienta: 'Bash', entrada: '{"command":"x"}' }] }] }, async (a, p) => {
    a.elegir(uno(a).sesion)
    await hasta(() => uno(a).historial === 'bien', 'historial')
    assert.deepEqual(uno(a).pendientes, [])
    a.elegir(null)
    await a.enviar('Hola')
    p.maldades['sesion.historial'] = { nunca: true }
    const s = a.estado.elegida!
    p.emitir(s, { tipo: 'agente.texto', texto: 'perdido' }, { entregar: false })
    const x = p.permiso(s, 'Bash', { command: 'ls' })
    const suyo = () => a.estado.agentes.find((v) => v.sesion === s)!
    await hasta(() => suyo().pendientes.length === 1, 'el permiso')
    p.retirar(x, 'El agente ya no espera esta respuesta.')
    await hasta(() => suyo().pendientes.length === 0, 'retirado')
  })
})

test('contestar algo que ya no se espera lo dice, y el listado lo quita', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const x = p.permiso(uno(a).sesion, 'Bash', { command: 'ls' })
    await hasta(() => uno(a).pendientes.length === 1, 'el permiso')
    p.agentes[0]!.pendientes = []
    await a.responderPermiso(x, 'si')
    await hasta(() => uno(a).pendientes.length === 0, 'fuera')
  })
})

test('el permiso que solo da el listado (la página se recargó) se enseña, y la pregunta con sus opciones', async () => {
  const entrada = JSON.stringify({ questions: [{ question: '¿M2 o M3?', options: [{ label: 'M2' }, { label: 'M3' }], multiSelect: false }] })
  await con({ semilla: [{ estado: 'espera_permiso', pendientes: [{ peticion: 'a', herramienta: 'Bash', pregunta: false, entrada: '{"command":"ls"}' }, { peticion: 'b', herramienta: 'AskUserQuestion', pregunta: true, entrada }] }] }, async (a) => {
    assert.deepEqual(uno(a).pendientes.map((x) => [x.peticion, x.preguntas]), [['a', null], ['b', [{ pregunta: '¿M2 o M3?', opciones: ['M2', 'M3'], varias: false }]]])
  })
})

test('parar, cerrar y retomar: una vez cada uno; cerrado no admite mensajes y el texto se queda', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    await Promise.all([a.pararAgente(s), a.pararAgente(s)])
    assert.equal(de(p, 'agente.parar').length, 1)
    await hasta(() => uno(a).estado === 'espera_mensaje', 'parado')
    await a.cerrarAgente(s)
    await hasta(() => !uno(a).vivo, 'cerrado')
    assert.equal(uno(a).deAhora, true, 'sigue a la vista')
    assert.equal(await a.enviar('más'), false)
    assert.match(a.estado.avisoEnvio!.titulo, /ya no está en marcha/)
    assert.equal(de(p, 'agente.mensaje').length, 0)
    const viejo = uno(a).agente
    await a.retomarAgente(s)
    assert.notEqual(uno(a).agente, viejo)
    assert.equal(uno(a).vivo, true)
    assert.equal(await a.enviar('más'), true)
  })
})

test('el gasto es el del lanzador: se vuelve a pedir al acabar cada respuesta, y no se suma aquí', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    p.agentes[0]!.coste = 0.42
    p.emitir(s, { tipo: 'agente.fin_respuesta', como: 'completed', coste_estimado_usd: 0.4, tokens: null, negados: [] })
    await hasta(() => uno(a).gasto === 0.42, 'el gasto')
  })
})

test('el uso de la cuenta llega por el flujo', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    p.emitir(uno(a).sesion, { tipo: 'cuenta.limite', cuenta: 'suscripcion', utilizacion: 0.39, se_reinicia: 1, ventana: 'seven_day', estado: 'allowed' })
    await hasta(() => a.estado.cuentas[0]?.uso?.utilizacion === 0.39, 'el uso')
  })
})

test('los eventos de agentes de otro proyecto no salen ni hacen pedir la lista sin parar', async () => {
  await con({}, async (a, p) => {
    const antes = de(p, 'agentes.listar').length
    for (let n = 1; n <= 60; n++) {
      p.entregar({ agente: 'ag_ffffffffffffffff', sesion: 'ajena', n, t: 1, tipo: 'agente.texto', texto: 'x' })
      await dormir(10)
    }
    await dormir(300)
    assert.equal(a.estado.agentes.length, 0)
    assert.ok(de(p, 'agentes.listar').length - antes <= 3, `${de(p, 'agentes.listar').length - antes} listados`)
  })
})

test('si otra ventana lleva los agentes, se dice y se sigue intentando', async () => {
  const p = crearPega({ maldades: { 'agentes.listar': { error: { codigo: 'ocupado', texto: 'Otra ventana de TALOS lleva los agentes; ciérrala o usa esa.' } } } })
  const a = new Agentes(p.puente, memoria())
  a.iniciar()
  try {
    await hasta(() => a.estado.conexion === 'error', 'el error')
    assert.match(a.estado.problema!, /Otra ventana/)
    delete p.maldades['agentes.listar']
    await hasta(() => a.estado.conexion === 'lista', 'que vuelva')
    assert.equal(a.estado.problema, null)
  } finally {
    a.parar()
  }
})

test('volver a leer un historial que falló recupera lo que faltaba; si vuelve a fallar, no se pierde lo que se veía', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    const roto = { error: { codigo: 'no_existe', texto: 'No se puede leer.' } }
    p.maldades['sesion.historial'] = roto
    p.emitir(s, { tipo: 'agente.texto', texto: 'perdido' }, { entregar: false })
    p.emitir(s, { tipo: 'agente.texto', texto: 'visto' })
    await hasta(() => uno(a).historial === 'error', 'el fallo')
    a.releerHistorial(s)
    await hasta(() => uno(a).historial === 'error' && de(p, 'sesion.historial').length === 2, 'el segundo fallo')
    assert.deepEqual(textosDe(a), ['visto'])
    delete p.maldades['sesion.historial']
    a.releerHistorial(s)
    await hasta(() => uno(a).historial === 'bien' && textosDe(a).length === 2, 'recuperado')
    assert.deepEqual(textosDe(a), ['perdido', 'visto'])
    assert.ok(!uno(a).lineas.some((l) => l.clase === 'nota'))
  })
})

test('si la ventana se recarga con un envío en vuelo, el texto sigue y se avisa de que pudo llegar', async () => {
  await con({}, async (a, p, m) => {
    p.retener('agente.lanzar')
    a.apuntarBorrador('Hazme un soporte')
    void a.enviar('Hazme un soporte')
    const otra = new Agentes(p.puente, memoria(m.s))
    assert.equal(otra.borrador, 'Hazme un soporte')
    assert.equal(otra.estado.avisoEnvio?.codigo, 'recargada')
    p.soltar('agente.lanzar')
    await hasta(() => a.borrador === '', 'enviado')
    assert.equal(new Agentes(p.puente, memoria(m.s)).estado.avisoEnvio, null)
  })
})

test('una sesión guardada como «espera tu mensaje» que nadie lleva ya no lo dice, tampoco al leer su historial', async () => {
  await con({ semilla: [{ estado: 'espera_mensaje', vivo: false, sueltos: [{ tipo: 'agente.estado', estado: 'espera_mensaje', motivo: null }] }] }, async (a) => {
    a.elegir(uno(a).sesion)
    await hasta(() => uno(a).historial === 'bien', 'el historial')
    assert.deepEqual([uno(a).vivo, uno(a).estado], [false, null])
  })
})

test('un historial largo con un evento sin guardar se lee entero igual', async () => {
  const sueltos = Array.from({ length: 5000 }, (_, i) => ({ tipo: 'agente.texto', texto: `t${i + 1}` }))
  await con({ semilla: [{ estado: 'terminado', vivo: false, sueltos }] }, async (a, p) => {
    p.agentes[0]!.eventos.splice(4, 1)
    a.elegir(uno(a).sesion)
    await hasta(() => uno(a).historial === 'bien', 'el historial', 10_000)
    assert.equal(textosDe(a).length, 4999)
    assert.equal(textosDe(a).at(-1), 't5000')
  })
})

test('sin saber aún qué agentes hay no se lanza otro: se espera al listado y, si cambia el destino, se pregunta', async () => {
  const p = crearPega({ semilla: [{ estado: 'trabajando' }] })
  p.retener('agentes.listar')
  const a = new Agentes(p.puente, memoria())
  a.iniciar()
  try {
    await hasta(() => a.estado.cuentasLeidas, 'las cuentas')
    const r = a.enviar('hola')
    await dormir(30)
    p.soltar('agentes.listar')
    assert.equal(await r, false)
    assert.equal(a.estado.avisoEnvio?.codigo, 'otro_destino')
    assert.equal(a.estado.elegida, p.agentes[0]!.sesion)
    assert.equal(de(p, 'agente.lanzar').length, 0)
    assert.equal(await a.enviar('hola'), true)
    assert.equal(de(p, 'agente.mensaje').length, 1)
  } finally {
    a.parar()
  }
})

test('si el primer listado falla y el segundo no, se sigue con el agente en marcha igual', async () => {
  const p = crearPega({ semilla: [{ estado: 'trabajando' }], maldades: { 'agentes.listar': { rompe: true } } })
  const a = new Agentes(p.puente, memoria())
  a.iniciar()
  try {
    await hasta(() => a.estado.conexion === 'error', 'el fallo')
    assert.equal(await a.enviar('hola'), false)
    assert.equal(a.estado.avisoEnvio?.codigo, 'sin_lista')
    delete p.maldades['agentes.listar']
    await hasta(() => a.estado.conexion === 'lista', 'que vuelva')
    assert.equal(a.estado.elegida, p.agentes[0]!.sesion)
  } finally {
    a.parar()
  }
})

test('lo que se dice de la cuenta se vuelve a mirar al lanzar; un aviso de uso sin cifra no borra la que hay; el catálogo se reintenta', async () => {
  const o: OpcionesPega = { cuentaEstado: { tipo: 'suscripcion', sesion: false, como_iniciar: 'claude auth login' }, maldades: { 'catalogo.listar': { error: { codigo: 'interno', texto: 'x' } } } }
  await con(o, async (a, p) => {
    assert.match(a.estado.cuentas[0]!.problema!, /Sin sesión/)
    assert.equal(a.estado.habilidad, null)
    o.cuentaEstado = { tipo: 'suscripcion', sesion: true }
    delete p.maldades['catalogo.listar']
    await a.enviar('Hola')
    const l = de(p, 'agente.lanzar')[0] as { perfil: { skills: string[] } }
    assert.deepEqual(l.perfil.skills, ['talos:talos'])
    await hasta(() => a.estado.cuentas[0]!.problema === null, 'que se quite')
    const s = uno(a).sesion
    for (const utilizacion of [0.39, null]) p.emitir(s, { tipo: 'cuenta.limite', cuenta: 'suscripcion', utilizacion, se_reinicia: null, ventana: null, estado: 'allowed' })
    await dormir(80)
    assert.equal(a.estado.cuentas[0]!.uso?.utilizacion, 0.39)
  })
})

test('un permiso cuyo evento se pierde sale del listado', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Hola')
    const s = uno(a).sesion
    p.agentes[0]!.pendientes.push({ peticion: 'x', herramienta: 'Bash', pregunta: false, entrada: '{"command":"ls"}' })
    p.estado(s, 'espera_permiso')
    await hasta(() => uno(a).pendientes.length === 1, 'el permiso')
  })
})

const HOOK = (id: string, origen = 'usuario') => ({ id, nombre: 'PreToolUse (Bash)', origen, linea: `PreToolUse (Bash): ~/guarda-${id}.sh` })

test('«Encargo nuevo» lanza pidiendo que el proyecto se prepare, una vez; «Nuevo agente», sin ello; y lo elegido sobrevive a la recarga', async () => {
  const m = memoria()
  await con({}, async (a, p) => {
    a.elegir(null)
    assert.equal(a.estado.encargo, false)
    a.nuevoEncargo()
    assert.deepEqual([a.estado.elegida, a.estado.encargo], [null, true])
    const b = new Agentes(p.puente, m)
    assert.equal(b.estado.encargo, true, 'recargada')
    b.parar()
    assert.equal(await a.enviar('Una caja para el sensor'), true)
    assert.equal((de(p, 'agente.lanzar')[0] as { preparar?: boolean }).preparar, true)
    assert.equal(a.estado.encargo, false)
    a.elegir(null)
    await a.enviar('Otro')
    assert.equal('preparar' in de(p, 'agente.lanzar')[1]!, false)
  }, m)
})

test('los hooks: ninguno va sin elegirlo; los elegidos van en el perfil y se recuerdan; uno que ya no está en el catálogo no se manda', async () => {
  const t = memoria()
  const abrir = async (hooks: ReturnType<typeof HOOK>[], f: (a: Agentes, p: Pega) => Promise<void>) => {
    const p = crearPega({ hooks })
    const a = new Agentes(p.puente, memoria(), t)
    a.iniciar()
    try {
      await hasta(() => a.estado.conexion === 'lista' && a.estado.hooks.length === hooks.length && a.estado.cuentaElegida !== null, 'conectar')
      await f(a, p)
    } finally {
      a.parar()
    }
  }
  const perfil = (p: Pega) => (de(p, 'agente.lanzar').at(-1) as { perfil: { hooks: string[] } }).perfil.hooks
  await abrir([HOOK('a'), HOOK('b', 'proyecto')], async (a, p) => {
    assert.deepEqual(a.estado.hooks.map((h) => [h.id, h.origen, h.elegido]), [['a', 'usuario', false], ['b', 'proyecto', false]])
    await a.enviar('Uno')
    assert.deepEqual(perfil(p), [])
    a.elegir(null)
    a.elegirHook('b', true)
    a.elegirHook('no existe', true)
    await a.enviar('Dos')
    assert.deepEqual(perfil(p), ['b'])
  })
  await abrir([HOOK('a'), HOOK('b', 'proyecto')], async (a) => { assert.deepEqual(a.estado.hooks.map((h) => h.elegido), [false, true]) })
  // El hook ha cambiado (su huella es otra): no vale lo que se eligió antes.
  await abrir([HOOK('a'), HOOK('b2', 'proyecto')], async (a, p) => {
    await a.enviar('Tres')
    assert.deepEqual(perfil(p), [])
  })
})

test('con dos en marcha el tercero no sale de la página y dice quiénes son y qué hacer; parar uno deja sitio; uno parado no cuenta', async () => {
  await con({}, async (a, p) => {
    await a.enviar('Uno')
    a.elegir(null)
    await a.enviar('Dos')
    await hasta(() => a.estado.agentes.filter((v) => v.enMarcha).length === 2, 'dos en marcha')
    a.elegir(null)
    assert.equal(await a.enviar('Tres'), false)
    assert.equal(de(p, 'agente.lanzar').length, 2, 'ni se pide')
    const av = a.estado.avisoEnvio!
    assert.equal(av.codigo, 'tope')
    assert.match(av.texto, /«Diseñador».*«Diseñador 2»|«Diseñador 2».*«Diseñador»/)
    assert.match(av.texto, /cierra uno en la lista de agentes \(si está trabajando, páralo primero\)/)
    await a.pararAgente(a.estado.agentes[0]!.sesion)
    await hasta(() => a.estado.agentes.filter((v) => v.enMarcha).length === 1, 'uno parado')
    assert.equal(await a.enviar('Tres'), true)
    assert.equal(de(p, 'agente.lanzar').length, 3)
  })
})

test('K8-3: con cuentas.json roto, enviar dice que no se sabe qué cuentas hay, no que se añada una', async () => {
  const p = crearPega({})
  p.maldades['cuentas.listar'] = { error: { codigo: 'interno', texto: 'cuentas.json tiene un error.' } }
  const a = new Agentes(p.puente, memoria())
  a.iniciar()
  try {
    await hasta(() => a.estado.problemaCuentas !== null, 'el problema de las cuentas')
    assert.equal(await a.enviar('Hazme un soporte'), false)
    assert.deepEqual(a.estado.avisoEnvio, { codigo: 'sin_sesion', titulo: 'No se ha enviado: no se sabe qué cuentas hay.', texto: 'cuentas.json tiene un error.' })
  } finally {
    a.parar()
  }
})

test('lo que falta en el equipo (la caja, socat, TALOS) se dice con la cuenta, antes de escribir, y deja de decirse al arreglarlo', async () => {
  const bien = { tipo: 'suscripcion', sesion: true, plan: 'max' }
  const estado = { ...bien, falta: { codigo: 'bubblewrap', texto: 'Falta bubblewrap. En una terminal: sudo apt install bubblewrap.' } }
  await con({ cuentaEstado: estado }, async (a, p) => {
    assert.match(a.estado.cuentas[0]!.problema ?? '', /apt install bubblewrap/)
    p.maldades['cuenta.estado'] = { error: { codigo: 'sin_claude', texto: 'No se encuentra Claude Code en este equipo.' } }
    await a.volverAMirar()
    await hasta(() => /No se encuentra Claude Code/.test(a.estado.cuentas[0]!.problema ?? ''), 'sin claude')
    // Enviar así lo dice; si al volver a mirar sigue igual, se queda; si ya es otra cosa, no se dicen las dos.
    p.maldades['agente.lanzar'] = { error: { codigo: 'sin_claude', texto: 'No se encuentra Claude Code en este equipo.' } }
    assert.equal(await a.enviar('Uno'), false)
    await a.volverAMirar()
    assert.equal(a.estado.avisoEnvio?.codigo, 'sin_claude')
    delete p.maldades['cuenta.estado']
    Object.assign(estado, { sesion: false, como_iniciar: 'Abre una terminal.' })
    await a.volverAMirar()
    assert.match(a.estado.cuentas[0]!.problema ?? '', /Sin sesión iniciada/)
    assert.equal(a.estado.avisoEnvio, null)
  })
})
