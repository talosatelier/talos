// Motor: qué razonamiento firmado (`thinking`, `redacted_thinking`) se devuelve a Anthropic al mandar el historial (D-280).
// Documentación (leída el 21-12-2026): https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks ,
// …/preserved-thinking/fix-bound-to-a-different-conversation y …/thinking/reference/tool-use. Cada bloque va atado a lo que
// tenía delante (sistema, herramientas y mensajes) al producirse: si eso cambia, la API contesta 400 «bound to a different
// conversation». Se pueden dejar fuera los más antiguos o todos, pero no uno de en medio; y en un bucle de herramientas, el
// mensaje del modelo va entero.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cuerpoAnthropic, esFirmaDePensarInvalida, origenAnthropic, type LlamadaModelo } from '../../electron/motor/cliente-anthropic.ts'
import { mandaPensamiento, type Mensaje } from '../../electron/motor/conversacion.ts'
import { ErrorProveedor } from '../../electron/motor/http.ts'
import type { ProveedorMotor } from '../../electron/motor/protocolo.ts'

type MensajeA = { role: string; content: Record<string, unknown>[] }

const ANTHROPIC: ProveedorMotor = { protocolo: 'anthropic', url: 'https://api.anthropic.com', modelo: 'claude-opus-5-5', contexto: 200_000, imagenes: true, precio_usd_mtok: null, cabecera: 'x-api-key', own: false }

function llamada(historial: Mensaje[], o: Partial<LlamadaModelo> = {}): LlamadaModelo {
  return {
    proveedor: ANTHROPIC, clave: null, sistema: 'Eres el agente de TALOS.', historial,
    herramientas: [{ nombre: 'terminal', descripcion: 'Orden', esquema: { type: 'object', properties: { orden: { type: 'string' } } } }],
    salidaMax: 1000, paso: { imagenes: true, leer: () => ({ falta: 'no' }) }, senal: new AbortController().signal, alTexto: () => {}, ...o,
  }
}

const mensajes = (l: LlamadaModelo) => cuerpoAnthropic(l).messages as MensajeA[]
const tipos = (ms: MensajeA[]) => ms.map((m) => `${m.role}[${m.content.map((b) => b.type).join(',')}]`).join(' > ')
const firma = (n: number) => `CAQSqAUKEAgkGAI4AUIIdGhpbmtpbmcS${n}`

/** La forma de la sesión real del 21-12 (claude-opus-5-5, cuenta Anthropic): razonamiento con texto vacío y firma, en
 *  `crudo`; sin `origen` (sesiones de antes de D-280); parada a mitad de un bucle y retomada con un mensaje de la persona. */
function sesionReal(): Mensaje[] {
  const modelo = (id: string, orden: string, conFirma: number | null): Mensaje => ({
    rol: 'modelo', texto: '', llamadas: [{ id, nombre: 'terminal', entrada: { orden } }], protocolo: 'anthropic',
    crudo: [...(conFirma === null ? [] : [{ type: 'thinking', thinking: '', signature: firma(conFirma) }]), { type: 'tool_use', id, name: 'terminal', input: { orden } }],
  })
  const resultado = (id: string, texto: string, error = false): Mensaje => ({ rol: 'herramientas', resultados: [{ id, nombre: 'terminal', error, texto, imagenes: [] }], partes: [] })
  return [
    { rol: 'persona', partes: [{ texto: 'Quiero un brazo pequeño de sobremesa que levante un gancho.' }] },
    modelo('toolu_01', 'ls -la; cat PROJECT.md', 1), resultado('toolu_01', 'total 88'),
    modelo('toolu_02', 'cat .claude/skills/talos/stages/1-brief.md', null), resultado('toolu_02', '# Etapa 1'),
    modelo('toolu_03', 'python3 -c "import json"', 2), resultado('toolu_03', 'frente_1 cuerpo'),
    modelo('toolu_04', 'python3 -c "import OCP"', 3), resultado('toolu_04', 'Traceback (most recent call last):'),
    modelo('toolu_05', 'ls /home', null), resultado('toolu_05', 'Not done: the person stopped the agent.', true),
    { rol: 'persona', partes: [{ texto: 'Te he parado porque la terminal no tenía el Python de TALOS.' }] },
  ]
}

test('D-280, la sesión real: al retomar (instrucciones cambiadas, una línea nueva) no se devuelve ningún razonamiento de antes; las llamadas y sus resultados, sí', () => {
  const ms = mensajes(llamada(sesionReal(), { sistema: 'Eres el agente de TALOS.\nUna línea nueva.' }))
  assert.equal(JSON.stringify(ms).includes('"thinking"'), false, tipos(ms))
  assert.equal(tipos(ms), [
    'user[text]', 'assistant[tool_use]', 'user[tool_result]', 'assistant[tool_use]', 'user[tool_result]', 'assistant[tool_use]', 'user[tool_result]',
    'assistant[tool_use]', 'user[tool_result]', 'assistant[tool_use]', 'user[tool_result,text]',
  ].join(' > '))
  assert.deepEqual(ms[1]!.content[0], { type: 'tool_use', id: 'toolu_01', name: 'terminal', input: { orden: 'ls -la; cat PROJECT.md' } })
})

/** Un mensaje del modelo con su razonamiento, hecho con la llamada `l` (lleva su `origen`). */
function conPensamiento(l: LlamadaModelo, id: string, n: number, texto = ''): Mensaje {
  const crudo = [{ type: 'thinking', thinking: `pienso ${n}`, signature: firma(n) }, { type: 'redacted_thinking', data: `OCULTO${n}` }, ...(texto ? [{ type: 'text', text: texto }] : []), { type: 'tool_use', id, name: 'terminal', input: { orden: 'ls' } }]
  return { rol: 'modelo', texto, llamadas: [{ id, nombre: 'terminal', entrada: { orden: 'ls' } }], protocolo: 'anthropic', crudo, origen: origenAnthropic(l) }
}
const resultado = (id: string): Mensaje => ({ rol: 'herramientas', resultados: [{ id, nombre: 'terminal', error: false, texto: 'hecho', imagenes: [] }], partes: [] })
const persona = (texto: string): Mensaje => ({ rol: 'persona', partes: [{ texto }] })

test('D-280, caso normal: en un bucle de herramientas con la misma llamada, el mensaje del modelo vuelve entero (razonamiento y oculto, en su orden), también los de turnos anteriores', () => {
  const l = llamada([])
  l.historial = [persona('uno'), conPensamiento(l, 'toolu_a', 1, 'miro'), resultado('toolu_a'), { rol: 'modelo', texto: 'listo', llamadas: [], protocolo: 'anthropic', crudo: [{ type: 'thinking', thinking: '', signature: firma(2) }, { type: 'text', text: 'listo' }], origen: origenAnthropic(l) },
    persona('dos'), conPensamiento(l, 'toolu_b', 3), resultado('toolu_b')]
  const ms = mensajes(l)
  assert.equal(tipos(ms), 'user[text] > assistant[thinking,redacted_thinking,text,tool_use] > user[tool_result] > assistant[thinking,text] > user[text] > assistant[thinking,redacted_thinking,tool_use] > user[tool_result]')
  assert.deepEqual(ms[1]!.content.slice(0, 2), [{ type: 'thinking', thinking: 'pienso 1', signature: firma(1) }, { type: 'redacted_thinking', data: 'OCULTO1' }])
  assert.deepEqual(ms[5]!.content[0], { type: 'thinking', thinking: 'pienso 3', signature: firma(3) })
})

test('D-280: con otras instrucciones, otras herramientas u otro modelo, el razonamiento hecho antes no vuelve (el texto y las llamadas, sí, tal cual)', () => {
  const antes = llamada([])
  const historial = [persona('uno'), conPensamiento(antes, 'toolu_a', 1, 'miro'), resultado('toolu_a')]
  const cambios: Partial<LlamadaModelo>[] = [
    { sistema: `${antes.sistema}\nUna línea nueva.` },
    { herramientas: [...antes.herramientas, { nombre: 'leer', descripcion: 'Lee', esquema: { type: 'object' } }] },
    { proveedor: { ...ANTHROPIC, modelo: 'claude-sonnet-5-5' } },
  ]
  for (const c of cambios) {
    const ms = mensajes(llamada(historial, c))
    assert.equal(tipos(ms), 'user[text] > assistant[text,tool_use] > user[tool_result]', JSON.stringify(c))
    assert.deepEqual(ms[1]!.content, [{ type: 'text', text: 'miro' }, { type: 'tool_use', id: 'toolu_a', name: 'terminal', input: { orden: 'ls' } }])
  }
  // Y sin cambios, vuelve.
  assert.equal(tipos(mensajes(llamada(historial))), 'user[text] > assistant[thinking,redacted_thinking,text,tool_use] > user[tool_result]')
})

test('D-280: lo que hizo otro proveedor con el protocolo de Anthropic (Ollama, con sus firmas) no se reenvía tal cual a Anthropic: texto y llamadas rehechos', () => {
  const ollama = llamada([], { proveedor: { ...ANTHROPIC, url: 'http://127.0.0.1:11434', modelo: 'qwen3' } })
  const m = conPensamiento(ollama, 'toolu_o', 7, 'miro')
  const ms = mensajes(llamada([persona('uno'), m, resultado('toolu_o')]))
  assert.deepEqual(ms[1]!.content, [{ type: 'text', text: 'miro' }, { type: 'tool_use', id: 'toolu_o', name: 'terminal', input: { orden: 'ls' } }])
  // Y al revés: lo de Anthropic no va a Ollama con firmas de Anthropic.
  const deAnthropic = conPensamiento(llamada([]), 'toolu_x', 8)
  assert.equal(JSON.stringify(mensajes({ ...ollama, historial: [persona('uno'), deAnthropic, resultado('toolu_x')] })).includes('thinking'), false)
})

test('D-280: `pensarDesde` deja fuera el razonamiento de los mensajes anteriores a esa posición (los más antiguos: la API lo permite) y deja el de detrás', () => {
  const l = llamada([])
  l.historial = [persona('uno'), conPensamiento(l, 'toolu_a', 1), resultado('toolu_a'), conPensamiento(l, 'toolu_b', 2), resultado('toolu_b')]
  assert.equal(tipos(mensajes({ ...l, pensarDesde: 3 })), 'user[text] > assistant[tool_use] > user[tool_result] > assistant[thinking,redacted_thinking,tool_use] > user[tool_result]')
  assert.equal(tipos(mensajes({ ...l, pensarDesde: 5 })), 'user[text] > assistant[tool_use] > user[tool_result] > assistant[tool_use] > user[tool_result]')
  assert.equal(mandaPensamiento(l.historial, { origen: origenAnthropic(l), pensarDesde: 3 }), true)
  assert.equal(mandaPensamiento(l.historial, { origen: origenAnthropic(l), pensarDesde: 5 }), false)
  assert.equal(mandaPensamiento(sesionReal(), { origen: origenAnthropic(l), pensarDesde: 0 }), false, 'la sesión real, sin origen: no lleva nada que quitar')
})

test('D-280: el origen cambia con la dirección, el modelo, las instrucciones y las herramientas; no con la clave ni con la cabecera, y no la lleva', () => {
  const base = llamada([], { clave: 'sk-ant-SECRETA-0123456789' })
  const o = origenAnthropic(base)
  assert.match(o, /^a1:[0-9a-f]{32}$/)
  const otraClave: LlamadaModelo = { ...base, clave: 'otra-clave-0123456789', proveedor: { ...ANTHROPIC, cabecera: 'bearer' } }
  assert.equal(origenAnthropic(otraClave), o)
  assert.ok(!o.includes('SECRETA'))
  for (const c of [{ proveedor: { ...ANTHROPIC, url: 'https://otro.example' } }, { proveedor: { ...ANTHROPIC, modelo: 'claude-fable-5-2' } }, { sistema: 'otro' }, { herramientas: [] }]) {
    assert.notEqual(origenAnthropic({ ...base, ...c }), o, JSON.stringify(c))
  }
})

test('D-280: el 400 de firma de razonamiento se reconoce (el de hoy y el de una firma que no vale); otros 400, no', () => {
  const e = (estado: number, texto: string) => new ErrorProveedor('peticion', texto, { estado })
  assert.equal(esFirmaDePensarInvalida(e(400, "El proveedor rechaza la petición (400): messages.1.content.0: Invalid `signature` in `thinking` block. The block is bound to a different conversation. Remove the block, or set `thinking.…")), true)
  assert.equal(esFirmaDePensarInvalida(e(400, 'El proveedor rechaza la petición (400): messages.3.content.0: Invalid `signature` in `thinking` block.')), true)
  assert.equal(esFirmaDePensarInvalida(e(400, 'El proveedor rechaza la petición (400): max_tokens: demasiado.')), false)
  assert.equal(esFirmaDePensarInvalida(e(401, 'Invalid `signature` in `thinking` block. The block is bound to a different conversation.')), false)
})
