// Lo que el lanzador y el motor de TALOS se dicen (`talos-motor/1`): las líneas que se le escriben y cómo se lee lo que escribe.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { cabeceraParaMotor, cuentasDelMotor } from '../../electron/lanzador/cuenta-motor.ts'
import { Cuentas } from '../../electron/lanzador/cuentas.ts'
import { lineaEmpezar, lineaPermiso, tienePrecio, traducirMotor } from '../../electron/lanzador/motor-flujo.ts'

test('traduce los eventos del motor con o sin el prefijo «agente.», como texto llano', () => {
  const t = traducirMotor(JSON.stringify({ tipo: 'agente.texto', texto: 'hola\u0007 <b>x</b>' }))
  assert.deepEqual(t.eventos, [{ tipo: 'agente.texto', texto: 'hola <b>x</b>' }])
  assert.equal(t.actividad, true)
  const i = traducirMotor(JSON.stringify({ tipo: 'inicio', modelo: 'm', herramientas: ['leer', 3], mcp: [{ nombre: 'talos', estado: 'connected' }], otro: { malo: true } }))
  assert.deepEqual(i.eventos, [{ tipo: 'agente.inicio', modelo: 'm', herramientas: ['leer'], mcp: [{ nombre: 'talos', estado: 'connected' }], skills: [] }])
  const u = traducirMotor(JSON.stringify({ tipo: 'usa_herramienta', id: 'h1', nombre: 'escribir', entrada: { ruta: '/p/x' } }))
  assert.deepEqual(u.eventos, [{ tipo: 'agente.usa_herramienta', id: 'h1', nombre: 'escribir', entrada: '{"ruta":"/p/x"}' }])
  assert.equal(traducirMotor('no es json').eventos[0]!.tipo, 'agente.error')
  assert.equal(traducirMotor('[1]').eventos[0]!.tipo, 'agente.error')
  assert.deepEqual(traducirMotor(JSON.stringify({ tipo: 'desconocido' })).eventos, [])
})

test('fin de respuesta: el gasto vale solo si dice de dónde sale; las vueltas, enteras', () => {
  const con = traducirMotor(JSON.stringify({ tipo: 'fin_respuesta', como: 'fin', coste_usd: 0.25, coste_de: 'precio_de_la_lista', tokens: { entrada: 3, salida: 'x' }, vueltas: 2 })).fin!
  assert.deepEqual(con, { como: 'fin', interrumpida: false, coste: 0.25, coste_de: 'precio_de_la_lista', tokens: { entrada: 3, salida: 0, cache_leida: 0, cache_creada: 0 }, vueltas: 2 })
  for (const raro of [{ coste_usd: 0.25 }, { coste_usd: 0.25, coste_de: 'desconocido' }, { coste_usd: -1, coste_de: 'proveedor' }, { coste_usd: 'mucho', coste_de: 'proveedor' }]) {
    const f = traducirMotor(JSON.stringify({ tipo: 'fin_respuesta', como: 'x', ...raro })).fin!
    assert.equal(f.coste, null, JSON.stringify(raro))
    assert.equal(f.coste_de, 'desconocido')
  }
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'fin_respuesta', vueltas: 1.5 })).fin!.vueltas, null)
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'contexto', usado: 10, maximo: 100 })).llamada, true)
})

test('permisos: uno que vale se pasa al lanzador; uno mal formado con identificador se contesta que no; el estado final no lo da el motor', () => {
  const p = traducirMotor(JSON.stringify({ tipo: 'permiso.pedido', peticion: 'pm1', herramienta: 'terminal', entrada: '{"orden":"ls"}', recortada: false }))
  assert.deepEqual(p.permiso, { peticion: 'pm1', herramienta: 'terminal', entrada: '{"orden":"ls"}', recortada: false })
  const m = traducirMotor(JSON.stringify({ tipo: 'permiso.pedido', peticion: 'pm2', herramienta: '' }))
  assert.equal(m.permiso, null)
  assert.equal(m.permisoMalo, 'pm2')
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'permiso.pedido', peticion: 'a b' })).permisoMalo, null)
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'permiso.retirado', peticion: 'pm1' })).retirado, 'pm1')
  assert.deepEqual(traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'espera_mensaje' })).estado, { estado: 'espera_mensaje', motivo: null })
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'terminado' })).estado, null)
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'error', codigo: 'Clave Mala', texto: 't' })).eventos[0]!.tipo === 'agente.error' && (traducirMotor(JSON.stringify({ tipo: 'error', codigo: 'Clave Mala', texto: 't' })).eventos[0] as { codigo: string }).codigo, 'motor')
})

test('lo que se le escribe: una línea JSON; la clave solo en empezar; al permiso, sin recordar si no se pide', () => {
  const e = lineaEmpezar({ sesion: 's', retomar: false, proyecto: '/p', estado: null, datos: '/d', proveedor: { protocolo: 'openai', url: 'http://x', modelo: 'm', contexto: 32_768, imagenes: false, precio_usd_mtok: null, cabecera: null, own: false }, clave: null, instrucciones: 'i', herramientas_talos: { orden: 't', args: [], env: {} }, topes: { vueltas: 1, gasto_usd: 5 }, permisos: 'normal', encierro: { programa: '/b' } })
  assert.ok(e.endsWith('\n') && !e.slice(0, -1).includes('\n'))
  assert.equal(JSON.parse(e).protocolo, 'talos-motor/1')
  assert.deepEqual(JSON.parse(lineaPermiso('pm1', true, undefined, false)), { tipo: 'permiso', peticion: 'pm1', decision: 'si', recordar: false })
  assert.equal(tienePrecio({ protocolo: 'openai', url: '', modelo: '', contexto: null, imagenes: false, precio_usd_mtok: { entrada: 1, salida: null, cache_leida: null }, cabecera: null, own: false }), false)
})

test('cuentas del motor sobre las de M2: la clave_api de antes es Anthropic con su modelo y precio, la cabecera en la forma del motor, la sesión de Claude Code no', () => {
  assert.equal(cabeceraParaMotor('anthropic', 'k'), 'x-api-key')
  assert.equal(cabeceraParaMotor('x-api-key', 'k'), 'x-api-key')
  assert.equal(cabeceraParaMotor('bearer', 'k'), 'bearer')
  assert.equal(cabeceraParaMotor('bearer', null), null)
  assert.equal(cabeceraParaMotor('ninguna', 'k'), null)
  const dir = mkdtempSync(join(tmpdir(), 'cuentas-motor-'))
  try {
    mkdirSync(join(dir, 'claves'))
    writeFileSync(join(dir, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [
      { id: 'api_1', nombre: 'La de hoy', tipo: 'clave_api' },
      { id: 'cta_ds', nombre: 'DeepSeek', tipo: 'proveedor', proveedor: 'deepseek', modelo: 'deepseek-flash', comprobada: true },
      { id: 'cta_ol', nombre: 'Ollama', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen', comprobada: true },
      { id: 'cta_lm', nombre: 'LM Studio', tipo: 'proveedor', proveedor: 'lmstudio', modelo: 'qwen', comprobada: true },
      { id: 'cta_casa', nombre: 'Nemotron', tipo: 'proveedor', proveedor: 'compatible', modelo: 'nemotron', comprobada: true, opciones: { url: 'https://nemotron.casa.example', protocolo: 'openai' } },
      { id: 'cta_sin', nombre: 'Sin clave', tipo: 'proveedor', proveedor: 'deepseek', modelo: 'deepseek-flash', comprobada: true },
      { id: 'rara', nombre: 'Rara', tipo: 'proveedor', proveedor: 'no-existe', modelo: 'x', comprobada: false },
    ] }))
    writeFileSync(join(dir, 'claves', 'api_1.bin'), 'k-1')
    writeFileSync(join(dir, 'claves', 'cta_ds.bin'), 'k-2')
    writeFileSync(join(dir, 'claves', 'cta_casa.bin'), 'k-3')
    const cifrador = { disponible: () => true, cifrar: (s: string) => Buffer.from(s), descifrar: (b: Buffer) => b.toString() }
    const guardadas = new Cuentas(dir, cifrador)
    const c = cuentasDelMotor(guardadas)
    const ids = c.listar().map((x) => x.id)
    assert.ok(!ids.includes('suscripcion') && ids.includes('api_1') && ids.includes('cta_ds'))
    const a = c.paraMotor('api_1')
    assert.ok(!('error' in a), JSON.stringify(a))
    assert.deepEqual([a.proveedor.id, a.proveedor.protocolo, a.proveedor.url, a.proveedor.cabecera, a.clave], ['anthropic', 'anthropic', 'https://api.anthropic.com', 'x-api-key', 'k-1'])
    assert.equal(a.proveedor.modelo, 'claude-opus-5-5')
    assert.deepEqual(a.proveedor.precio_usd_mtok, { entrada: 4, salida: 20, cache_leida: 0.2 })
    assert.equal(tienePrecio(a.proveedor), true)
    const d = c.paraMotor('cta_ds')
    assert.ok(!('error' in d) && d.proveedor.cabecera === 'bearer' && d.proveedor.modelo === 'deepseek-flash' && d.clave === 'k-2')
    const o = c.paraMotor('cta_ol')
    assert.ok(!('error' in o) && o.clave === null && o.proveedor.cabecera === null && o.proveedor.url.startsWith('http://localhost'), JSON.stringify(o))
    // A server of the person, by the account and not by its address or its key: this one is in another house, with https and a key.
    const own = (id: string) => { const x = c.paraMotor(id); return 'error' in x ? x : x.proveedor.own }
    assert.deepEqual(['api_1', 'cta_ds', 'cta_ol', 'cta_lm', 'cta_casa'].map(own), [false, false, true, true, true])
    const s = c.paraMotor('suscripcion')
    assert.ok('error' in s && s.error === 'sin_sesion' && /Usar TALOS desde tu agente/.test(s.texto))
    // Una cuenta que pide clave y no la tiene se lista con su motivo, no para lanzar, y no se lanza (K7-H4).
    const sin = c.paraMotor('cta_sin')
    assert.ok('error' in sin && sin.error === 'sin_sesion' && /no está su clave/.test(sin.texto), JSON.stringify(sin))
    assert.ok(ids.includes('cta_sin'))
    assert.equal(guardadas.listar().find((x) => x.id === 'cta_sin')?.para_lanzar, false)
    const r = c.paraMotor('rara')
    assert.ok('error' in r, JSON.stringify(r))
    assert.ok('error' in c.paraMotor('no-hay') && (c.paraMotor('no-hay') as { error: string }).error === 'no_existe')
    const roto = cuentasDelMotor(new Cuentas(dir, null)).paraMotor('api_1')
    assert.ok('error' in roto && roto.error === 'sin_sesion', JSON.stringify(roto))
    assert.ok(!JSON.stringify(c.listar()).includes('k-1') && !JSON.stringify(c.listar()).includes('k-2'))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('H11: cómo acaba una respuesta, con las palabras del motor: solo «parado» es una respuesta interrumpida', () => {
  for (const como of ['fin', 'parado', 'tope_vueltas', 'tope_gasto', 'contexto', 'salida_max', 'error']) {
    const f = traducirMotor(JSON.stringify({ tipo: 'fin_respuesta', como, coste_usd: null, coste_de: 'desconocido', tokens: null, vueltas: 1 })).fin!
    assert.equal(f.como, como)
    assert.equal(f.interrumpida, como === 'parado', como)
  }
  // Lo que no es del motor (el `completada` del de pega de antes) no se da por bueno ni por interrumpido.
  for (const raro of ['completada', 'aborted', '', 7]) {
    const f = traducirMotor(JSON.stringify({ tipo: 'fin_respuesta', como: raro })).fin!
    assert.equal(f.como, 'desconocido', String(raro))
    assert.equal(f.interrumpida, false)
  }
})

test('H4: el estado «terminado» del motor se pasa al lanzador con su motivo (no es un estado de trabajo)', () => {
  const t = traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'terminado', motivo: 'clave' }))
  assert.equal(t.estado, null)
  assert.deepEqual(t.terminado, { motivo: 'clave' })
  assert.deepEqual(traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'terminado', motivo: 'contexto' })).terminado, { motivo: 'contexto' })
  assert.deepEqual(traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'terminado', motivo: '<b>raro</b>' })).terminado, { motivo: 'motor' })
  assert.equal(traducirMotor(JSON.stringify({ tipo: 'estado', estado: 'espera_mensaje' })).terminado, null)
})
