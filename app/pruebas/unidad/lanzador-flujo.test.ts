// Lanzador, §5: cada línea del flujo JSON de `claude -p` se traduce a eventos de la página. Los datos son líneas
// reales de Claude Code 2.1.337 (paso 0 del encargo U5a), saneadas: rutas cambiadas, ids (sesión, uuid, msg_, req_,
// toolu_) por otros falsos con un mapa fijo (el mismo id da siempre el mismo falso), firmas por «PRUEBA» y sin los
// campos de la cuenta (socket, caducidad de la credencial, overage*). Cubren inicio, trozos de texto, uso de
// herramienta, resultado, permiso negado, límite de cuenta, plazo vencido y una respuesta cortada con SIGINT.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { CortadorDeLineas, entradaFiel, limpiarTexto, MAX, traducir } from '../../electron/lanzador/flujo.ts'

const AQUI = dirname(fileURLToPath(import.meta.url))
const REAL = readFileSync(join(AQUI, 'datos', 'flujo-claude-2.1.337.jsonl'), 'utf8').split('\n').filter((l) => l !== '')

test('flujo real: inicio, texto, herramienta, resultado, fin, contexto y límite, sin perder ninguno', () => {
  const eventos = REAL.flatMap((l) => traducir(l, 'suscripcion').eventos)
  const cuenta = (t: string) => eventos.filter((e) => e.tipo === t).length
  assert.equal(cuenta('agente.inicio'), 3)
  assert.equal(cuenta('agente.usa_herramienta'), 2)
  assert.equal(cuenta('agente.resultado'), 3)
  assert.equal(cuenta('agente.fin_respuesta'), 3)
  assert.equal(cuenta('cuenta.limite'), 1)
  assert.ok(cuenta('agente.texto_parcial') > 10)
  const inicio = eventos.find((e) => e.tipo === 'agente.inicio')!
  assert.deepEqual(inicio.tipo === 'agente.inicio' && inicio.mcp, [{ nombre: 'permisos', estado: 'connected' }])
  assert.equal(inicio.tipo === 'agente.inicio' && inicio.modelo, 'claude-opus-5-5')
  const usa = eventos.find((e) => e.tipo === 'agente.usa_herramienta')!
  assert.equal(usa.tipo === 'agente.usa_herramienta' && usa.nombre, 'Write')
  assert.equal(usa.tipo === 'agente.usa_herramienta' && typeof usa.entrada, 'string')
  assert.match(usa.tipo === 'agente.usa_herramienta' ? usa.entrada : '', /"file_path":"\/proyecto\/a\.txt"/)
  const fines = eventos.filter((e) => e.tipo === 'agente.fin_respuesta')
  assert.deepEqual(fines.map((f) => f.tipo === 'agente.fin_respuesta' && f.como), ['completed', 'completed', 'aborted_streaming'])
  assert.deepEqual(fines.map((f) => f.tipo === 'agente.fin_respuesta' && f.negados), [[], ['Write'], []])
  assert.ok(fines.every((f) => f.tipo === 'agente.fin_respuesta' && typeof f.coste_estimado_usd === 'number'))
  const ctx = eventos.find((e) => e.tipo === 'agente.contexto')!
  assert.ok(ctx.tipo === 'agente.contexto' && ctx.usado > 1000 && ctx.maximo === 1_000_000)
  const lim = eventos.find((e) => e.tipo === 'cuenta.limite')!
  assert.ok(lim.tipo === 'cuenta.limite' && lim.utilizacion === 0.39 && lim.ventana === 'seven_day' && lim.se_reinicia === 1796997600_000)
  const plazo = eventos.filter((e) => e.tipo === 'agente.resultado' && e.error)
  assert.ok(plazo.some((e) => e.tipo === 'agente.resultado' && /timed out after 5s/.test(e.contenido)))
  // Todo lo que sale es texto, número, sí/no o listas de eso: nada que la página pueda ejecutar.
  const tiposValidos = (v: unknown): boolean => v === null || ['string', 'number', 'boolean'].includes(typeof v) || (Array.isArray(v) ? v.every(tiposValidos) : typeof v === 'object' && Object.values(v as object).every(tiposValidos))
  assert.ok(eventos.every(tiposValidos))
})

test('flujo: la respuesta cortada con SIGINT acaba la respuesta y lo dice', () => {
  const r = traducir(REAL.find((l) => l.includes('"error_during_execution"'))!, 's')
  assert.equal(r.fin, true)
  assert.equal(r.eventos[0]!.tipo, 'agente.fin_respuesta')
})

test('flujo (I8): cada llamada al modelo del hilo principal se ve por su id, una vez aunque salga en varias líneas; las de un subagente no', () => {
  const ids = REAL.map((l) => traducir(l, 's').llamada).filter((x) => x !== null)
  // Cinco llamadas en el flujo real (dos, dos y la cortada), cada una en su message_start y en su assistant (o dos).
  assert.equal(new Set(ids).size, 5)
  assert.equal(ids.length, 11)
  const sub = REAL.filter((l) => l.includes('"message_start"') || l.includes('"type":"assistant"')).map((l) => {
    const m = JSON.parse(l) as Record<string, unknown>
    return JSON.stringify({ ...m, parent_tool_use_id: 'toolu_01Subagente' })
  })
  assert.deepEqual(sub.map((l) => traducir(l, 's').llamada), sub.map(() => null))
})

test('§2.4: lo que dice el agente sale como texto llano, sin caracteres de control y recortado', () => {
  const html = '<img src=x onerror="alert(1)"><script>fetch("//x")</script>'
  const m = { type: 'assistant', message: { content: [{ type: 'text', text: `${html}\u0000\u001b[31m rojo\u0007` }] }, session_id: 's' }
  const [e] = traducir(JSON.stringify(m), 's').eventos
  assert.equal(e!.tipo, 'agente.texto')
  assert.equal(e!.tipo === 'agente.texto' && e!.texto, `${html}[31m rojo`)
  const largo = { type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: 't1', content: 'x'.repeat(MAX.resultado + 50), is_error: false }] } }
  const [r] = traducir(JSON.stringify(largo), 's').eventos
  assert.ok(r!.tipo === 'agente.resultado' && r!.recortado && r!.contenido.length <= MAX.resultado + 1)
  const conBloques = { type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: 't2', content: [{ type: 'text', text: 'hola' }, { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'AAAA' } }] }] } }
  const [b] = traducir(JSON.stringify(conBloques), 's').eventos
  assert.equal(b!.tipo === 'agente.resultado' && b!.contenido, 'hola\n[imagen]')
  // Una entrada con claves raras sale como texto JSON, no como objeto con esas claves.
  const raro = { type: 'assistant', message: { content: [{ type: 'tool_use', id: 'u', name: 'Write', input: { __proto__: { x: 1 }, constructor: 'y' } }] } }
  const [u] = traducir(JSON.stringify(raro), 's').eventos
  assert.equal(u!.tipo === 'agente.usa_herramienta' && typeof u!.entrada, 'string')
  assert.equal(limpiarTexto('a‮b\ud800c', 10).texto, 'a‮b�c')
})

test('flujo: líneas rotas o desconocidas no tiran nada; una rota se dice', () => {
  const r = traducir('{"type": "assistant", "mess', 's')
  assert.equal(r.eventos[0]!.tipo, 'agente.error')
  assert.equal(traducir('{"type":"system","subtype":"status","status":"requesting"}', 's').eventos.length, 0)
  assert.equal(traducir('{"type":"algo_nuevo"}', 's').eventos.length, 0)
  assert.equal(traducir('[]', 's').eventos[0]!.tipo, 'agente.error')
  assert.equal(traducir('{"type":"assistant","message":null}', 's').eventos.length, 0)
  assert.equal(traducir('{"type":"result"}', 's').eventos[0]!.tipo, 'agente.fin_respuesta')
  assert.deepEqual(traducir('{"type":"system","subtype":"api_retry","attempt":2,"max_retries":10,"error":"overloaded"}', 's').eventos, [{ tipo: 'agente.error', codigo: 'reintento', texto: 'Reintentando (2 de 10): overloaded' }])
})

test('cortador de líneas: trozos partidos, CRLF y una línea gigante que no se guarda entera', () => {
  const c = new CortadorDeLineas(20)
  assert.deepEqual(c.meter('ab'), [])
  assert.deepEqual(c.meter('c\nde\r\nf'), ['abc', 'de'])
  assert.deepEqual(c.meter('x'.repeat(30)), [])
  assert.deepEqual(c.meter('y\nok\n'), [CortadorDeLineas.DEMASIADO_LARGA, 'ok'])
  assert.deepEqual(c.fin(), [])
})

test('flujo (§2.5, la cuenta): cuándo despierta, cuándo gasta, cuándo reposa; qué mensaje ha leído; qué deja en segundo plano', () => {
  const de = (o: Record<string, unknown>) => {
    const { marcha, leido, tareas, subagente } = traducir(JSON.stringify(o), 'suscripcion')
    return { marcha, leido, tareas, subagente }
  }
  const nada = { marcha: null, leido: null, tareas: null, subagente: false }
  // Líneas con la forma de Claude Code 2.1.353 (sondas b01 y b15 de U5a-arreglos-3).
  assert.deepEqual(de({ type: 'system', subtype: 'session_state_changed', state: 'running' }), { ...nada, marcha: 'despierta' })
  assert.deepEqual(de({ type: 'system', subtype: 'session_state_changed', state: 'requires_action' }), { ...nada, marcha: 'despierta' })
  assert.deepEqual(de({ type: 'system', subtype: 'session_state_changed', state: 'idle' }), { ...nada, marcha: 'reposo' })
  assert.deepEqual(de({ type: 'system', subtype: 'status', status: 'requesting' }), { ...nada, marcha: 'gasta' })
  assert.deepEqual(de({ type: 'system', subtype: 'status', status: null }), nada)
  assert.deepEqual(de({ type: 'system', subtype: 'init', mcp_servers: [] }), { ...nada, marcha: 'gasta' })
  assert.deepEqual(de({ type: 'stream_event', event: { type: 'message_start', message: { id: 'msg_1' } }, parent_tool_use_id: null }), { ...nada, marcha: 'gasta' })
  assert.deepEqual(de({ type: 'command_lifecycle', command_uuid: 'u-1', state: 'queued' }), nada)
  assert.deepEqual(de({ type: 'command_lifecycle', command_uuid: 'u-1', state: 'started' }), { ...nada, leido: 'u-1' })
  assert.deepEqual(de({ type: 'command_lifecycle', command_uuid: 'u-1', state: 'completed' }), { ...nada, leido: 'u-1' })
  // Interrumpido con él en cola: no lo leyó.
  assert.deepEqual(de({ type: 'command_lifecycle', command_uuid: 'u-1', state: 'cancelled' }), nada)
  assert.deepEqual(de({ type: 'system', subtype: 'background_tasks_changed', tasks: [{ task_type: 'local_bash' }, { task_type: 'local_bash' }] }), { ...nada, tareas: 2 })
  assert.deepEqual(de({ type: 'system', subtype: 'background_tasks_changed', tasks: [] }), { ...nada, tareas: 0 })
  // Lo que llama al modelo por su cuenta: por el tipo de tarea, o porque la línea cuelga de otra herramienta.
  for (const tipo of ['local_agent', 'remote_agent', 'in_process_teammate', 'local_workflow']) assert.equal(de({ type: 'system', subtype: 'task_started', task_type: tipo }).subagente, true, tipo)
  assert.equal(de({ type: 'system', subtype: 'task_started', task_type: 'local_bash' }).subagente, false)
  assert.equal(de({ type: 'assistant', message: { id: 'm', content: [] }, parent_tool_use_id: 'toolu_1' }).subagente, true)
  assert.equal(de({ type: 'assistant', message: { id: 'm', content: [] }, parent_tool_use_id: null }).subagente, false)
})

test('§2.3 la entrada de un permiso es el JSON de lo que pide, con lo que no se ve escrito con su código: leerlo da lo mismo', () => {
  const invisibles = ['\u0000', '\u001b', '\u007f', '\u009b', '\u00a0', '\u00ad', '\u034f', '\u061c', '\u115f', '\u180e', '\u200b', '\u200d', '\u200f', '\u2028', '\u202e', '\u2060', '\u2066', '\u2800', '\u3000', '\u3164', '\ud800', '\ue000', '\ufe0f', '\ufeff', '\ufff9', '\u{e0041}', '\u{e0100}', '\u{f0000}']
  for (const c of invisibles) {
    const input = { [`k${c}`]: `a${c}b` }
    const e = entradaFiel(input)
    const escrito = [...Array(c.length).keys()].map((i) => `\\u${c.charCodeAt(i).toString(16).padStart(4, '0')}`).join('')
    assert.equal(e.texto, `{"k${escrito}":"a${escrito}b"}`, escrito)
    assert.deepEqual(JSON.parse(e.texto), input, escrito)
  }
  // Lo que se ve no se toca, y un «\\u009b» escrito por el agente no se confunde con el carácter.
  const normal = { command: 'echo "ñandú 漢字 🦖 — «hola»"\n\tfin \\u009b' }
  assert.equal(entradaFiel(normal).texto, JSON.stringify(normal))
})

test('§2.3 el tope de la entrada de un permiso va en bytes de lo que se enseña: justo en él entera, un byte más no, y al cortar no se parte una letra', () => {
  const sobra = Buffer.byteLength(JSON.stringify({ c: '' }))
  const justo = entradaFiel({ c: 'x'.repeat(MAX.entradaPermiso - sobra) })
  assert.deepEqual([justo.recortada, justo.texto.length], [false, MAX.entradaPermiso])
  assert.equal(entradaFiel({ c: 'x'.repeat(MAX.entradaPermiso - sobra + 1) }).recortada, true)
  // Pocos caracteres que ocupan mucho: cuentan los bytes, y lo escrito con su código.
  for (const c of ['漢', '🦖', '\u009b']) {
    const e = entradaFiel({ c: c.repeat(MAX.entradaPermiso / 3) })
    assert.ok(e.recortada && Buffer.byteLength(e.texto) <= MAX.entradaPermiso + 3 && e.texto.endsWith('…') && !e.texto.includes('\ufffd'), c)
  }
})
