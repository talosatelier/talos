// Motor (MOTOR.md §4): los dos clientes, con `fetch` y sin SDK, contra proveedores de pega que contestan como su documentación.
// Streaming, herramientas (también mal formadas), imágenes, tokens, y los fallos: 401, 429, 529, 400, cortes a mitad,
// redirecciones y la clave por http a otro equipo.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { setFlagsFromString } from 'node:v8'
import { runInNewContext } from 'node:vm'
import { llamarAnthropic, origenAnthropic, type LlamadaModelo } from '../../electron/motor/cliente-anthropic.ts'
import { llamarOpenAI } from '../../electron/motor/cliente-openai.ts'
import { leerImagen, type Mensaje } from '../../electron/motor/conversacion.ts'
import { sinClave as sinClaveDelLanzador } from '../../electron/lanzador/proveedores.ts'
import { enviar, ErrorProveedor, MAX_CUERPO_ERROR, sinClave, textoDeError } from '../../electron/motor/http.ts'
import type { ProveedorMotor } from '../../electron/motor/protocolo.ts'
import { anthropic, openai, proveedorPega, type Pega } from '../motor-pega.ts'

const PNG = Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201e5274d6e0000000049454e44ae426082', 'hex')

function llamada(pega: Pega, protocolo: 'anthropic' | 'openai', o: Partial<LlamadaModelo> & { clave?: string | null } = {}): LlamadaModelo & { textos: string[] } {
  const textos: string[] = []
  const proveedor: ProveedorMotor = { protocolo, url: protocolo === 'openai' ? `${pega.url}/v1` : pega.url, modelo: 'modelo-pega', contexto: 100_000, imagenes: true, precio_usd_mtok: null, cabecera: null, own: false }
  return {
    proveedor, clave: 'sk-secreta-123', sistema: 'Eres un agente de pruebas.', historial: [{ rol: 'persona', partes: [{ texto: 'hola' }] }],
    herramientas: [{ nombre: 'leer', descripcion: 'Lee', esquema: { type: 'object', properties: { ruta: { type: 'string' } }, required: ['ruta'] } }],
    salidaMax: 1000, paso: { imagenes: true, leer: (r) => leerImagen(r, () => true) }, senal: new AbortController().signal, alTexto: (t) => textos.push(t),
    textos, ...o,
  }
}

/** La llamada tiene que fallar con un `ErrorProveedor`. */
async function falla(p: Promise<unknown>): Promise<ErrorProveedor> {
  try {
    await p
  } catch (e) {
    assert.ok(e instanceof ErrorProveedor, String(e))
    return e
  }
  assert.fail('no ha fallado')
}

async function conPega(t: { after: (f: () => Promise<void> | void) => void }): Promise<Pega> {
  const p = await proveedorPega()
  t.after(() => p.cerrar())
  return p
}

test('anthropic: texto y una herramienta en streaming; tokens del message_start y del message_delta acumulado; cabeceras y cuerpo como la documentación', async (t) => {
  const p = await conPega(t)
  p.meter({ trozos: anthropic({ texto: 'Voy a leer el fichero.', herramientas: [{ id: 'toolu_1', nombre: 'leer', entrada: { ruta: 'a.txt' } }], uso: { entrada: 472, salida: 89, cache_leida: 10 } }) })
  const l = llamada(p, 'anthropic')
  const r = await llamarAnthropic(l)
  assert.equal(r.texto, 'Voy a leer el fichero.')
  assert.equal(l.textos.join(''), 'Voy a leer el fichero.', 'el texto llega a trozos')
  assert.deepEqual(r.llamadas, [{ id: 'toolu_1', nombre: 'leer', entrada: { ruta: 'a.txt' } }])
  assert.equal(r.parada, 'herramientas')
  assert.deepEqual(r.tokens, { entrada: 472, salida: 89, cache_leida: 10, cache_creada: 0 })
  assert.equal(r.sinUso, false)
  const v = p.peticiones[0]!
  assert.equal(v.ruta, '/v1/messages')
  assert.equal(v.cabeceras['x-api-key'], 'sk-secreta-123')
  assert.equal(v.cabeceras['anthropic-version'], '2023-06-01', 'un compatible: la versión que documentan')
  assert.equal(v.cabeceras.authorization, undefined)
  assert.equal(v.cuerpo.stream, true)
  assert.equal(v.cuerpo.max_tokens, 1000)
  assert.equal(v.cuerpo.system, 'Eres un agente de pruebas.')
  assert.deepEqual(v.cuerpo.tools, [{ name: 'leer', description: 'Lee', input_schema: { type: 'object', properties: { ruta: { type: 'string' } }, required: ['ruta'] } }])
  assert.equal('temperature' in v.cuerpo, false)
})

test('anthropic: los tool_result van primero, con su imagen en base64; el razonamiento firmado vuelve entero; cabecera bearer si la lista lo dice', async (t) => {
  const raiz = mkdtempSync(join(tmpdir(), 'motor-cli-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  writeFileSync(join(raiz, 'foto.png'), PNG)
  const p = await conPega(t)
  p.meter({ trozos: anthropic({ pensamiento: { texto: 'pienso', firma: 'FIRMA==' }, texto: 'vale' }) }, { trozos: anthropic({ texto: 'listo' }) })
  const l = llamada(p, 'anthropic')
  l.proveedor.cabecera = 'bearer'
  const r1 = await llamarAnthropic(l)
  assert.deepEqual(r1.crudo, [{ type: 'thinking', thinking: 'pienso', signature: 'FIRMA==' }, { type: 'text', text: 'vale' }])
  assert.equal(r1.origen, origenAnthropic(l), 'la respuesta dice de qué llamada sale (D-280)')
  const historial: Mensaje[] = [
    { rol: 'persona', partes: [{ texto: 'mira' }] },
    { rol: 'modelo', texto: 'vale', llamadas: [{ id: 'toolu_9', nombre: 'ver_imagen', entrada: { ruta: 'foto.png' } }], protocolo: 'anthropic', crudo: [...(r1.crudo as unknown[]), { type: 'tool_use', id: 'toolu_9', name: 'ver_imagen', input: { ruta: 'foto.png' } }], origen: r1.origen },
    { rol: 'herramientas', resultados: [{ id: 'toolu_9', nombre: 'ver_imagen', error: false, texto: 'Imagen foto.png', imagenes: [{ ruta: join(raiz, 'foto.png'), tipo: 'image/png' }] }], partes: [{ texto: 'una nota de la persona' }] },
  ]
  await llamarAnthropic({ ...l, historial })
  const v = p.peticiones[1]!
  assert.equal(v.cabeceras.authorization, 'Bearer sk-secreta-123')
  assert.equal(v.cabeceras['x-api-key'], undefined)
  const ms = v.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.deepEqual(ms.map((m) => m.role), ['user', 'assistant', 'user'])
  assert.deepEqual(ms[1]!.content[0], { type: 'thinking', thinking: 'pienso', signature: 'FIRMA==' }, 'el razonamiento vuelve tal cual')
  const ultimo = ms[2]!.content
  assert.equal(ultimo[0]!.type, 'tool_result', 'los tool_result, lo primero')
  assert.equal(ultimo[0]!.tool_use_id, 'toolu_9')
  const dentro = ultimo[0]!.content as Record<string, unknown>[]
  assert.deepEqual(dentro[0], { type: 'text', text: 'Imagen foto.png' })
  assert.deepEqual(dentro[1], { type: 'image', source: { type: 'base64', media_type: 'image/png', data: PNG.toString('base64') } })
  assert.deepEqual(ultimo[1], { type: 'text', text: 'una nota de la persona' })
})

test('anthropic: argumentos que no son JSON → la llamada sale «malformada» y no se inventa nada', async (t) => {
  const p = await conPega(t)
  p.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_2', nombre: 'leer', json: '{"ruta": "a.t' }] }) })
  const r = await llamarAnthropic(llamada(p, 'anthropic'))
  assert.equal(r.llamadas.length, 1)
  assert.equal(r.llamadas[0]!.entrada, null)
  assert.match(r.llamadas[0]!.malformada ?? '', /are not valid JSON/)
})

test('anthropic: 401 → la clave no vale (sin repetir la clave aunque el proveedor la devuelva); 429 con retry-after y 529 → se puede reintentar; 400 → no', async (t) => {
  const p = await conPega(t)
  p.meter(
    { estado: 401, cuerpo: JSON.stringify({ type: 'error', error: { type: 'authentication_error', message: 'invalid x-api-key sk-secreta-123' } }) },
    { estado: 429, cabeceras: { 'retry-after': '7' }, cuerpo: JSON.stringify({ type: 'error', error: { type: 'rate_limit_error', message: 'despacio' } }) },
    { estado: 529, cuerpo: JSON.stringify({ type: 'error', error: { type: 'overloaded_error', message: 'Overloaded' } }) },
    { estado: 400, cuerpo: JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message: 'max_tokens: demasiado' } }) },
  )
  const l = llamada(p, 'anthropic')
  const e1 = await falla(llamarAnthropic(l))
  assert.ok(e1 instanceof ErrorProveedor)
  assert.equal(e1.clase, 'clave')
  assert.ok(!e1.message.includes('sk-secreta-123'), e1.message)
  assert.match(e1.message, /\[clave\]/)
  const e2 = await falla(llamarAnthropic(l))
  assert.equal(e2.clase, 'reintentable')
  assert.equal(e2.esperaMs, 7000)
  assert.equal((await falla(llamarAnthropic(l))).clase, 'reintentable')
  const e4 = await falla(llamarAnthropic(l))
  assert.equal(e4.clase, 'peticion')
  assert.match(e4.message, /max_tokens: demasiado/)
})

test('anthropic: corte a mitad tras message_start → se puede reintentar, pero ya pudo cobrarse (lleva los tokens de entrada); un evento error de sobrecarga, igual', async (t) => {
  const p = await conPega(t)
  p.meter({ trozos: anthropic({ texto: 'hola que tal', uso: { entrada: 5000, salida: 50 } }), cortarTras: 3 })
  p.meter({ trozos: [anthropic({ texto: 'x' })[0]!, 'event: error\ndata: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}\n\n'] })
  const l = llamada(p, 'anthropic')
  const e = await falla(llamarAnthropic(l))
  assert.ok(e instanceof ErrorProveedor, String(e))
  assert.equal(e.clase, 'reintentable')
  assert.equal(e.cobrado, true)
  assert.equal(e.parcial?.entrada, 5000)
  const e2 = await falla(llamarAnthropic(l))
  assert.equal(e2.clase, 'reintentable')
  assert.equal(e2.cobrado, true)
})

test('parar a mitad: no se repite, pero lo que ya había empezado sale cobrado (entrada del message_start y la salida ya escrita); con OpenAI, la salida escrita', async (t) => {
  const p = await conPega(t)
  const largo = 'palabra '.repeat(400)
  p.meter({ trozos: anthropic({ texto: largo, uso: { entrada: 7000, salida: 900 } }), lento: 60 }, { trozos: openai({ texto: largo }), lento: 60 })
  for (const [protocolo, llamar] of [['anthropic', llamarAnthropic], ['openai', llamarOpenAI]] as const) {
    const ac = new AbortController()
    const l = llamada(p, protocolo, { senal: ac.signal, alTexto: () => ac.abort() })
    const e = await falla(llamar(l))
    assert.equal(e.clase, 'parado', protocolo)
    assert.equal(e.cobrado, true, protocolo)
    assert.ok((e.parcial?.salida ?? 0) >= 1, `${protocolo}: salida ${e.parcial?.salida}`)
    if (protocolo === 'anthropic') assert.equal(e.parcial?.entrada, 7000)
  }
  // Parado antes de que conteste nada: no se cobra.
  const ac = new AbortController()
  ac.abort()
  const e = await falla(llamarAnthropic(llamada(p, 'anthropic', { senal: ac.signal })))
  assert.equal(e.clase, 'parado')
  assert.equal(e.cobrado, false)
})

test('anthropic: sin redirecciones (se llevarían la clave) y sin mandar la clave por http a otro equipo', async (t) => {
  const p = await conPega(t)
  p.meter({ estado: 307, cabeceras: { location: 'http://127.0.0.1:9/otro' }, cuerpo: '' })
  const e = await falla(llamarAnthropic(llamada(p, 'anthropic')))
  assert.equal(e.clase, 'peticion')
  assert.match(e.message, /otra dirección/)
  const l = llamada(p, 'anthropic')
  l.proveedor.url = 'http://192.0.2.1:8080'
  const e2 = await falla(llamarAnthropic(l))
  assert.equal(e2.clase, 'peticion')
  assert.match(e2.message, /sin cifrar/)
  assert.equal(p.peticiones.length, 1, 'la segunda no sale')
})

test('openai: texto y dos llamadas a trozos por índice; usage al final con caché y coste del proveedor; Bearer, stream_options y max_tokens', async (t) => {
  const p = await conPega(t)
  p.meter({ trozos: openai({ texto: 'Miro dos cosas.', llamadas: [{ id: 'call_a', nombre: 'leer', args: '{"ruta":"a.txt"}' }, { id: 'call_b', nombre: 'leer', args: '{"ruta":"b.txt"}' }], uso: { entrada: 300, salida: 40, cache: 100, coste: 0.0012 } }) })
  const l = llamada(p, 'openai')
  const r = await llamarOpenAI(l)
  assert.equal(r.texto, 'Miro dos cosas.')
  assert.deepEqual(r.llamadas, [{ id: 'call_a', nombre: 'leer', entrada: { ruta: 'a.txt' } }, { id: 'call_b', nombre: 'leer', entrada: { ruta: 'b.txt' } }])
  assert.deepEqual(r.tokens, { entrada: 200, salida: 40, cache_leida: 100, cache_creada: 0 })
  assert.equal(r.costeProveedor, 0.0012)
  assert.equal(r.parada, 'herramientas')
  const v = p.peticiones[0]!
  assert.equal(v.ruta, '/v1/chat/completions')
  assert.equal(v.cabeceras.authorization, 'Bearer sk-secreta-123')
  assert.deepEqual(v.cuerpo.stream_options, { include_usage: true })
  assert.equal(v.cuerpo.max_tokens, 1000)
  assert.deepEqual((v.cuerpo.messages as unknown[])[0], { role: 'system', content: 'Eres un agente de pruebas.' })
  assert.deepEqual(v.cuerpo.tools, [{ type: 'function', function: { name: 'leer', description: 'Lee', parameters: { type: 'object', properties: { ruta: { type: 'string' } }, required: ['ruta'] } } }])
})

test('openai: resultados como mensajes «tool» y la imagen de un resultado detrás, como mensaje de la persona; sin imágenes, una línea de texto', async (t) => {
  const raiz = mkdtempSync(join(tmpdir(), 'motor-cli-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  writeFileSync(join(raiz, 'foto.png'), PNG)
  const p = await conPega(t)
  p.meter({ trozos: openai({ texto: 'ok' }) }, { trozos: openai({ texto: 'ok' }) })
  const historial: Mensaje[] = [
    { rol: 'persona', partes: [{ texto: 'mira' }] },
    { rol: 'modelo', texto: '', llamadas: [{ id: 'call_1', nombre: 'ver_imagen', entrada: { ruta: 'foto.png' } }], protocolo: 'openai' },
    { rol: 'herramientas', resultados: [{ id: 'call_1', nombre: 'ver_imagen', error: false, texto: 'Imagen foto.png', imagenes: [{ ruta: join(raiz, 'foto.png'), tipo: 'image/png' }] }], partes: [] },
  ]
  await llamarOpenAI({ ...llamada(p, 'openai'), historial })
  const ms = p.peticiones[0]!.cuerpo.messages as Record<string, unknown>[]
  assert.deepEqual(ms.map((m) => m.role), ['system', 'user', 'assistant', 'tool', 'user'])
  assert.deepEqual(ms[2], { role: 'assistant', content: null, tool_calls: [{ id: 'call_1', type: 'function', function: { name: 'ver_imagen', arguments: '{"ruta":"foto.png"}' } }] })
  assert.deepEqual(ms[3], { role: 'tool', tool_call_id: 'call_1', content: 'Imagen foto.png' })
  const partes = ms[4]!.content as Record<string, unknown>[]
  assert.deepEqual(partes[1], { type: 'image_url', image_url: { url: `data:image/png;base64,${PNG.toString('base64')}` } })
  await llamarOpenAI({ ...llamada(p, 'openai'), historial, paso: { imagenes: false, leer: () => ({ falta: 'no' }) } })
  const sin = p.peticiones[1]!.cuerpo.messages as Record<string, unknown>[]
  assert.equal(typeof sin[4]!.content, 'string')
  assert.match(sin[4]!.content as string, /does not see images/)
})

test('openai: argumentos mal formados → «malformada»; sin usage → se estima y se dice; «length» → salida máxima; corte antes del fin → reintentable', async (t) => {
  const p = await conPega(t)
  p.meter(
    { trozos: openai({ llamadas: [{ nombre: 'leer', args: '{"ruta": ' }] }) },
    { trozos: openai({ texto: 'abcdefgh', uso: null }) },
    { trozos: openai({ texto: 'corto', fin: 'length' }) },
    { trozos: openai({ texto: 'hola' }), cortarTras: 2 },
  )
  const l = llamada(p, 'openai')
  const r1 = await llamarOpenAI(l)
  assert.equal(r1.llamadas[0]!.entrada, null)
  assert.match(r1.llamadas[0]!.malformada ?? '', /JSON/)
  const r2 = await llamarOpenAI(l)
  assert.equal(r2.sinUso, true)
  assert.ok(r2.tokens.salida >= 4)
  assert.equal((await llamarOpenAI(l)).parada, 'salida_max')
  const e = await falla(llamarOpenAI(l))
  assert.equal(e.clase, 'reintentable')
  assert.equal(e.cobrado, true)
  assert.ok((e.parcial?.salida ?? 0) >= 1, 'lo escrito antes del corte cuenta como salida')
})

test('H12: un trozo de la clave en el error del proveedor no pasa (los primeros o los últimos caracteres, 12 o más); con el mismo criterio que el lanzador', async (t) => {
  const clave = 'sk-falsa-prueba-AbCdEfGhIjKlMnOpQrSt-0123456789'
  const principio = clave.slice(0, 16)
  const fin = clave.slice(-14)
  const t1 = textoDeError(JSON.stringify({ type: 'error', error: { type: 'authentication_error', message: `invalid x-api-key ${principio}… (…${fin})` } }), clave)
  assert.ok(!t1.includes(principio) && !t1.includes(fin), t1)
  assert.match(t1, /\[clave\]/)
  assert.ok(!textoDeError(`clave ${clave.slice(5, 25)} rechazada`, clave).includes(clave.slice(5, 25)))
  // Un carácter de control en medio de la clave no la salva.
  assert.ok(!textoDeError(`clave ${clave.slice(0, 11)}\u0007${clave.slice(11, 22)} rechazada`, clave).includes(clave.slice(0, 12)))
  // Lo corto (menos de 12) no se toca: «sk-falsa-» solo es un prefijo.
  assert.match(textoDeError('usa una clave sk-falsa-…', clave), /sk-falsa-…/)
  // El mismo criterio que `sinClave` del lanzador (D-269), caso a caso.
  for (const [texto, k] of [[`a ${principio} b ${fin} c ${clave}`, clave], ['nada que ver', clave], [`x ${clave.slice(3, 15)} y`, clave], ['corta k-1234567 z', 'k-1234567'], ['sin clave', '']] as const) {
    assert.equal(sinClave(texto, k), sinClaveDelLanzador(texto, k || undefined), texto)
  }
  // Por la llamada de verdad: un 401 y un 400 con trozos de la clave.
  const p = await conPega(t)
  p.meter(
    { estado: 401, cuerpo: JSON.stringify({ type: 'error', error: { type: 'authentication_error', message: `invalid x-api-key ${clave.slice(0, 20)}...` } }) },
    { estado: 400, cuerpo: JSON.stringify({ error: { message: `bad key ending in ${clave.slice(-12)}` } }) },
  )
  const e1 = await falla(llamarAnthropic(llamada(p, 'anthropic', { clave })))
  assert.equal(e1.clase, 'clave')
  assert.ok(!e1.message.includes(clave.slice(0, 20)) && !e1.message.includes(clave.slice(0, 12)), e1.message)
  const e2 = await falla(llamarOpenAI(llamada(p, 'openai', { clave })))
  assert.ok(!e2.message.includes(clave.slice(-12)), e2.message)
  // Un error a mitad de la respuesta (evento `error` del streaming), con la clave entera y con un trozo.
  p.meter(
    { trozos: [`event: error\ndata: ${JSON.stringify({ type: 'error', error: { type: 'overloaded_error', message: `para ${clave} y ${clave.slice(2, 18)}` } })}\n\n`] },
    { trozos: [`data: ${JSON.stringify({ error: { message: `para ${clave} y ${clave.slice(-15)}` } })}\n\n`] },
  )
  const e3 = await falla(llamarAnthropic(llamada(p, 'anthropic', { clave })))
  assert.ok(!e3.message.includes(clave.slice(2, 14)) && /cortado/.test(e3.message), e3.message)
  const e4 = await falla(llamarOpenAI(llamada(p, 'openai', { clave })))
  assert.ok(!e4.message.includes(clave.slice(-12)) && /cortado/.test(e4.message), e4.message)
})

/** Un proveedor que contesta 500 y escribe el cuerpo como diga `f`; `cerrada` se cumple cuando se corta la conexión. */
async function queFalla(t: { after: (f: () => Promise<void> | void) => void }, f: (r: ServerResponse) => void) {
  let cerrar = () => {}
  const cerrada = new Promise<void>((ok) => { cerrar = ok })
  const s = createServer((q, r) => {
    q.resume()
    r.on('close', cerrar)
    r.writeHead(500, { 'content-type': 'application/json' })
    f(r)
  })
  await new Promise<void>((ok) => s.listen(0, '127.0.0.1', ok))
  t.after(() => { s.closeAllConnections(); s.close() })
  const pedir = (senal = new AbortController().signal, clave = 'sk-secreta-0123456789-abcdef') => falla(enviar({ url: `http://127.0.0.1:${(s.address() as AddressInfo).port}/v1`, cabeceras: {}, cuerpo: {}, clave, senal, plazoErrorMs: 300 }))
  return { pedir, cerrada }
}

test('K7-H6: el cuerpo de un error se lee hasta el tope, no entero, y se corta la conexión; lo que dice el proveedor llega', async (t) => {
  let mandado = 0
  const { pedir, cerrada } = await queFalla(t, (r) => {
    r.write('No puedo ahora, prueba luego. ')
    const trozo = Buffer.alloc(64 * 1024, 97)
    const mas = (): void => {
      while (!r.destroyed && mandado < 200 * 1024 * 1024) {
        mandado += trozo.length
        if (!r.write(trozo)) return void r.once('drain', mas)
      }
      r.end()
    }
    mas()
  })
  const e = await pedir()
  assert.equal(e.clase, 'reintentable')
  assert.match(e.message, /\(500\): No puedo ahora, prueba luego\. aaa/)
  await cerrada
  assert.ok(mandado < 100 * 1024 * 1024, `ha leído ${mandado} bytes`)
})

test('K7-H6: un error que gotea sin acabar se deja al cumplirse el plazo, con lo que haya llegado', async (t) => {
  const { pedir, cerrada } = await queFalla(t, (r) => {
    r.write('Sobrecargado')
    const i = setInterval(() => r.write(' '), 20)
    r.on('close', () => clearInterval(i))
  })
  const t0 = Date.now()
  const e = await pedir()
  assert.equal(e.clase, 'reintentable')
  assert.match(e.message, /\(500\): Sobrecargado/)
  assert.ok(Date.now() - t0 < 5000, `ha tardado ${Date.now() - t0} ms`)
  await cerrada
})

test('K7-H6: «Parar» corta la lectura de un error, también si antes ha pasado el recolector de memoria', async (t) => {
  const { pedir, cerrada } = await queFalla(t, (r) => {
    r.write(' ')
    const i = setInterval(() => r.write(' '), 20)
    r.on('close', () => clearInterval(i))
  })
  setFlagsFromString('--expose-gc')
  const recoger = runInNewContext('gc') as () => void
  const c = new AbortController()
  const p = pedir(c.signal)
  await new Promise((ok) => setTimeout(ok, 200))
  for (let i = 0; i < 5; i++) recoger()
  const t0 = Date.now()
  c.abort()
  const e = await p
  assert.equal(e.clase, 'parado')
  assert.ok(Date.now() - t0 < 500, `ha tardado ${Date.now() - t0} ms en parar`)
  await cerrada
})

test('K7-H6: la clave no pasa aunque el corte, por tope o por plazo, caiga en medio de ella', async (t) => {
  const clave = 'sk-secreta-0123456789-abcdef'
  for (const n of [3, 8, 11, 12, 20, clave.length]) {
    // Por tope: espacios hasta que solo quepan `n` letras de la clave (los espacios se juntan: lo del final se vería).
    const tope = await queFalla(t, (r) => {
      const antes = 'Clave mala: '
      r.end(`${antes}${' '.repeat(MAX_CUERPO_ERROR - antes.length - n)}${clave} y más`)
    })
    // Por plazo: el proveedor se queda callado a mitad de la clave.
    const plazo = await queFalla(t, (r) => void r.write(`Clave mala: ${clave.slice(0, n)}`))
    for (const { pedir } of [tope, plazo]) {
      const { message } = await pedir(undefined, clave)
      assert.match(message, /Clave mala:/)
      assert.ok(!message.includes(clave.slice(0, 3)), `con ${n} letras: ${message}`)
    }
  }
})

test('lo pensado aparte del texto (`reasoning` de Ollama, `reasoning_content` de DeepSeek y vLLM; bloques `thinking`) se cuenta en `pensado`, no como texto', async (t) => {
  const p = await conPega(t)
  p.meter(
    { trozos: openai({ razonamiento: { texto: 'pienso mucho', campo: 'reasoning' }, uso: null }) },
    { trozos: openai({ razonamiento: { texto: 'pienso', campo: 'reasoning_content' }, texto: 'hola' }) },
    { estado: 200, cabeceras: { 'content-type': 'application/json' }, cuerpo: JSON.stringify({ choices: [{ message: { role: 'assistant', content: '', reasoning: 'pienso sin stream' }, finish_reason: 'stop' }], usage: { prompt_tokens: 5, completion_tokens: 9 } }) },
    { trozos: anthropic({ pensamiento: { texto: 'pienso en Anthropic', firma: 'f' } }) },
  )
  const r1 = await llamarOpenAI(llamada(p, 'openai'))
  assert.equal(r1.texto, '')
  assert.equal(r1.pensado, 'pienso mucho'.length)
  // Sin `usage`, lo pensado cuenta en la salida estimada (es lo que se ha cobrado).
  assert.ok(r1.sinUso && r1.tokens.salida > 0)
  const r2 = await llamarOpenAI(llamada(p, 'openai'))
  assert.equal(r2.texto, 'hola')
  assert.equal(r2.pensado, 'pienso'.length)
  const r3 = await llamarOpenAI(llamada(p, 'openai'))
  assert.equal(r3.texto, '')
  assert.equal(r3.pensado, 'pienso sin stream'.length)
  const r4 = await llamarAnthropic(llamada(p, 'anthropic'))
  assert.equal(r4.texto, '')
  assert.equal(r4.pensado, 'pienso en Anthropic'.length)
})
