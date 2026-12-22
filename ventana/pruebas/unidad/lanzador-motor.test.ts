// El lanzador con el motor de TALOS (`talos-motor/1`, MOTOR.md §3; D-230): un motor de pega que habla el protocolo, el vigía de
// verdad y `talos-mcp` de pega. Sin red ni claves de verdad: el proveedor es un nombre y una URL que nadie llama.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { Evento, Perfil, Respuesta } from '../../src/api/agentes.ts'
import { cuentasDelMotorDoble, PROVEEDORES_DOBLE, type ProveedorDoble } from '../cuentas-motor-doble.ts'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import type { Orden } from '../../electron/lanzador/perfil.ts'
import { descendientes, leerInicioProceso, vivo } from '../../electron/lanzador/procesos.ts'

const PEGA = fileURLToPath(new URL('../motor-pega.mjs', import.meta.url))
const VIGIA: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/vigia.ts', import.meta.url))], env: {} }
const DISCO: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))], env: {} }
const TALOS: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../talos-mcp-pega.mjs', import.meta.url))], env: {} }
const APARTE = fileURLToPath(new URL('../lanzador-motor-aparte.ts', import.meta.url))
const HABILIDAD = fileURLToPath(new URL('../../../habilidad/SKILL.md', import.meta.url))
const PERFIL: Perfil = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }
const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13])
const CLAVE = 'clave-de-pega-del-proveedor-0123'
const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}
/** Una lista de proveedores de pega: uno con precio (para contar el gasto) y uno del equipo sin precio. */
const CON_PRECIO: Record<string, ProveedorDoble> = {
  ...PROVEEDORES_DOBLE,
  caro: { nombre: 'Caro', protocolo: 'openai', url: 'http://127.0.0.1:9/v1', cabecera: 'bearer', pide_clave: true, solo_equipo: false, modelo_de_serie: 'caro-1', modelos: [{ id: 'caro-1', contexto: 200_000, imagenes: true, precio_usd_mtok: { entrada: 1, salida: 2, cache_leida: 0.1 } }] },
}

interface Ajustes { entradas?: Record<string, unknown>; sinBwrap?: boolean; sinMotor?: boolean; vigia?: Orden; terco?: boolean; sinTalos?: boolean; habilidad?: boolean }

let contador = 0
async function montar(t: TestContext, o: Ajustes = {}) {
  const raiz = mkdtempSync(join(tmpdir(), 'lanzador-motor-'))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'estado')
  const home = join(raiz, 'home')
  const datos = join(raiz, 'datos')
  const temporal = join(raiz, 'tmp')
  for (const d of [proyecto, estado, home, temporal, datos, join(datos, 'claves')]) mkdirSync(d, { recursive: true })
  // Tres cuentas: un modelo del equipo (sin clave ni precio), una de pago con precio y la sesión de Claude Code de antes.
  writeFileSync(join(datos, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [
    { id: 'cta_local', nombre: 'Ollama de casa', tipo: 'proveedor', proveedor: 'ollama', modelo: 'qwen-pega', comprobada: true },
    { id: 'cta_caro', nombre: 'Caro', tipo: 'proveedor', proveedor: 'caro', modelo: 'caro-1' },
    { id: 'vieja', nombre: 'Claude Code', tipo: 'suscripcion', carpeta: null },
  ] }))
  writeFileSync(join(datos, 'claves', 'cta_caro.bin'), CIFRADOR.cifrar(CLAVE))
  const registro = join(raiz, 'pega.jsonl')
  writeFileSync(registro, '')
  const conf = join(raiz, 'pega.json')
  writeFileSync(conf, JSON.stringify({ registro, entradas: o.entradas ?? {}, terco: o.terco ?? false, sinTalos: o.sinTalos ?? false }))
  const motor: Orden = { orden: process.execPath, args: [PEGA, '--pega-config', conf], env: { TALOS_MOTOR_PEGA: '1' } }
  const abierto = { carpeta: proyecto as string | null, estado: estado as string | null }
  const todos: Lanzador[] = []
  const nuevo = async () => {
    const lz = new Lanzador({
      datos, home, temporal, aparte: DISCO, claude: () => null, relevo: VIGIA, talosMcp: () => TALOS, habilidadTalos: o.habilidad ? HABILIDAD : null,
      proyecto: () => ({ ...abierto }), talos: () => ({ env: { PATH: process.env.PATH ?? '' }, orden: false }),
      entorno: { ...process.env, ANTHROPIC_API_KEY: 'heredada-no-pasar', OPENAI_API_KEY: 'heredada-no-pasar', NODE_OPTIONS: '--require /no/existe.js' },
      // El latido, el de la app: con uno corto, un parón de medio segundo del equipo hace que el vigía pare al agente a mitad de
      // la prueba. Las de la aplicación congelada van en un proceso aparte, con el suyo.
      cifrador: CIFRADOR, plazos: { interrumpir: 1500, terminar: 500 }, juntarParcialesMs: 20,
      motor: () => (o.sinMotor ? null : motor), vigia: o.vigia ?? VIGIA, bwrap: () => (o.sinBwrap ? null : '/usr/bin/bwrap-de-pega'),
      cuentasMotor: cuentasDelMotorDoble(datos, CIFRADOR, CON_PRECIO),
      // Sin red: el contexto de «Ollama de casa» no se le pregunta al Ollama que pueda haber en este equipo (se supone).
      red: async () => ({ fallo: 'conexion' }),
    })
    todos.push(lz)
    await lz.arrancar()
    return lz
  }
  const lz = await nuevo()
  const eventos: Evento[] = []
  lz.alEvento((e) => eventos.push(e))
  const apartes: ReturnType<typeof spawn>[] = []
  t.after(async () => {
    for (const x of apartes) if (x.exitCode === null && x.signalCode === null) x.kill('SIGKILL')
    for (const l of todos) await l.cerrarTodo()
    rmSync(raiz, { recursive: true, force: true })
  })
  const pega = () => readFileSync(registro, 'utf8').split('\n').filter((l) => l !== '').map((l) => JSON.parse(l) as Record<string, unknown>)
  const pedir = (tipo: string, campos: Record<string, unknown> = {}, l = lz) => l.pedir({ id: `p${++contador}`, tipo, ...campos })
  const hasta = async (que: (e: Evento) => boolean, ms = 8000): Promise<Evento> => {
    const t0 = Date.now()
    for (;;) {
      const e = eventos.find(que)
      if (e) return e
      if (Date.now() - t0 > ms) throw new Error(`no llega el evento; llegaron: ${eventos.map((x) => x.tipo + ('estado' in x ? `:${x.estado}` : '') + ('codigo' in x ? `:${x.codigo}` : '')).join(', ')}`)
      await new Promise((r) => setTimeout(r, 15))
    }
  }
  return { lz, raiz, proyecto, estado, home, datos, temporal, motor, conf, registro, eventos, pega, pedir, hasta, nuevo, apartes, abierto }
}
type Montaje = Awaited<ReturnType<typeof montar>>

const dato = <T>(r: Respuesta): T => {
  assert.equal(r.ok, true, JSON.stringify(r))
  return (r as { dato: T }).dato
}
const error = (r: Respuesta): { codigo: string; texto: string } => {
  assert.equal(r.ok, false, JSON.stringify(r))
  return (r as { error: { codigo: string; texto: string } }).error
}
const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms))
const esperar = async (cond: () => boolean, ms = 8000, que = 'la condición') => {
  const t0 = Date.now()
  while (!cond()) {
    if (Date.now() - t0 > ms) throw new Error(`no se cumple ${que}`)
    await dormir(20)
  }
}
const arranques = (m: Montaje) => m.pega().filter((x) => x.que === 'arranca') as Record<string, any>[]
const estadoDe = (ag: string, estado: string) => (e: Evento) => e.agente === ag && e.tipo === 'agente.estado' && e.estado === estado
async function lanzar(m: Montaje, encargo: string, extra: Record<string, unknown> = {}): Promise<{ agente: string; sesion: string }> {
  return dato<{ agente: string; sesion: string }>(await m.pedir('agente.lanzar', { cuenta: 'cta_local', perfil: PERFIL, encargo, ...extra }))
}

test('lanza el motor con lo de §3: la clave solo por su entrada, TALOS con la raíz del proyecto, bwrap, topes; y traduce sus eventos', async (t) => {
  const m = await montar(t, { habilidad: true })
  const { agente, sesion } = await lanzar(m, 'Hazme una caja', { cuenta: 'cta_caro', perfil: { ...PERFIL, skills: ['talos:talos'] }, topes: { gasto_usd: 2, vueltas: 10 } })
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  const [a] = arranques(m)
  assert.equal(a!.protocolo, 'talos-motor/1')
  assert.equal(a!.sesion, sesion)
  assert.equal(a!.retomar, false)
  assert.equal(a!.proyecto, m.proyecto)
  assert.equal(a!.estado, m.estado)
  assert.equal(a!.datos, join(m.datos, 'motor', sesion))
  assert.deepEqual(a!.proveedor, { protocolo: 'openai', url: 'http://127.0.0.1:9/v1', modelo: 'caro-1', contexto: 200_000, imagenes: true, precio_usd_mtok: { entrada: 1, salida: 2, cache_leida: 0.1 }, cabecera: 'bearer' })
  assert.equal(a!.clave, CLAVE)
  // La clave no va en el entorno ni en los argumentos del motor, ni nada heredado de quien arranca la aplicación.
  assert.ok(!JSON.stringify(a!.env).includes(CLAVE) && !JSON.stringify(a!.argv).includes(CLAVE))
  assert.ok(!Object.keys(a!.env).some((k) => /ANTHROPIC|OPENAI|NODE_OPTIONS/.test(k)), Object.keys(a!.env).join(','))
  assert.equal(a!.env.TALOS_MOTOR_PEGA, '1')
  assert.equal(a!.cwd, m.proyecto)
  assert.deepEqual(a!.herramientas_talos.args.slice(-2), ['--raiz', m.proyecto])
  assert.equal(a!.herramientas_talos.env.TALOS_ESTADO, m.estado)
  assert.deepEqual(a!.topes, { vueltas: 10, gasto_usd: 2 })
  assert.equal(a!.permisos, 'normal')
  assert.deepEqual(a!.encierro, { programa: '/usr/bin/bwrap-de-pega' })
  // Las instrucciones: el perfil, TALOS en este proyecto y la habilidad entera (el motor no carga skills).
  assert.match(a!.instrucciones, /# Agente de TALOS: Diseñadora/)
  assert.match(a!.instrucciones, /carpeta_base/)
  assert.ok(a!.instrucciones.includes(readFileSync(HABILIDAD, 'utf8').trim().slice(0, 200)), 'lleva la habilidad')
  const inicio = await m.hasta((e) => e.tipo === 'agente.inicio')
  assert.equal(inicio.tipo === 'agente.inicio' && inicio.modelo, 'caro-1')
  await m.hasta((e) => e.tipo === 'agente.texto' && e.texto === 'Recibido: Hazme una caja')
  const fin = await m.hasta((e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(fin.tipo === 'agente.fin_respuesta' && fin.coste_de === 'precio_de_la_lista' && Math.abs(fin.coste_estimado_usd! - 0.01) < 1e-9, JSON.stringify(fin))
  await m.hasta((e) => e.tipo === 'agente.contexto' && e.usado === 1000 && e.maximo === 200_000)
  // Con TALOS vivo (descendiente del motor con su raíz) y el vigía conectado, sigue en reposo, con su proceso.
  await dormir(700)
  const listado = dato<{ vivos: { agente: string; proceso: boolean; modelo: string }[] }>(await m.pedir('agentes.listar'))
  assert.deepEqual(listado.vivos.map((v) => [v.agente, v.proceso, v.modelo]), [[agente, true, 'caro-1']])
  const pid = m.lz.pids()[0]!
  assert.ok(descendientes(pid).length >= 1, 'el motor ha arrancado talos-mcp')
  // Cerrar: le pide salir por su entrada y sale solo (sin señales).
  dato(await m.pedir('agente.cerrar', { agente }))
  assert.equal(vivo(pid), false)
  assert.ok(m.pega().some((x) => x.que === 'salir'))
  assert.ok(!m.pega().some((x) => x.que === 'senal'), 'no ha hecho falta ninguna señal')
  await m.hasta(estadoDe(agente, 'terminado'))
})

test('cuentas: no se ofrece la sesión de Claude Code; lo que falta (motor, bwrap) y el precio se dicen antes de escribir', async (t) => {
  const m = await montar(t)
  assert.deepEqual(dato<{ id: string }[]>(await m.pedir('cuentas.listar')).map((c) => c.id), ['cta_local', 'cta_caro'])
  const local = dato<Record<string, any>>(await m.pedir('cuenta.estado', { cuenta: 'cta_local' }))
  assert.equal(local.sesion, true)
  assert.equal(local.gasto.de, 'desconocido')
  assert.match(local.gasto.texto, /solo por vueltas/)
  assert.equal(local.falta, undefined)
  const caro = dato<Record<string, any>>(await m.pedir('cuenta.estado', { cuenta: 'cta_caro' }))
  assert.equal(caro.gasto.de, 'precio_de_la_lista')
  // La de Claude Code: ni se lista ni se lanza, y se dice por qué y qué hacer.
  const e = error(await m.pedir('agente.lanzar', { cuenta: 'vieja', perfil: PERFIL, encargo: 'x' }))
  assert.equal(e.codigo, 'sin_sesion')
  assert.match(e.texto, /Usar TALOS desde tu agente/)
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x' })).codigo, 'sin_sesion')
  assert.equal(error(await m.pedir('cuenta.estado', { cuenta: 'no-esta' })).codigo, 'no_existe')
  assert.deepEqual(arranques(m), [])
})

test('con el motor el catálogo no trae hooks aunque la persona los tenga en ~/.claude: la página los enseña apagados (D-248, D-295)', async (t) => {
  const m = await montar(t)
  mkdirSync(join(m.home, '.claude'), { recursive: true })
  writeFileSync(join(m.home, '.claude', 'settings.json'), JSON.stringify({ hooks: { Stop: [{ hooks: [{ type: 'command', command: '/bin/true' }] }] } }))
  const c = dato<{ hooks: unknown[]; skills: unknown[] }>(await m.pedir('catalogo.listar'))
  assert.deepEqual(c.hooks, [])
  assert.ok(Array.isArray(c.skills))
})

test('sin bwrap o sin motor no se lanza nada, y cuenta.estado lo adelanta con su arreglo', async (t) => {
  for (const o of [{ sinBwrap: true }, { sinMotor: true }]) {
    const m = await montar(t, o)
    const d = dato<Record<string, any>>(await m.pedir('cuenta.estado', { cuenta: 'cta_local' }))
    assert.equal(d.falta.codigo, 'sin_motor')
    assert.match(d.falta.texto, o.sinBwrap ? /bubblewrap/ : /motor de TALOS/)
    assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'cta_local', perfil: PERFIL, encargo: 'x' })).codigo, 'sin_motor')
    assert.deepEqual(arranques(m), [])
  }
})

test('permisos por la misma tarjeta: fuera del proyecto y escribir en el estado se niegan solos; recordar vale para esa herramienta', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Escribe [pega:permiso uno.txt]')
  const p1 = await m.hasta((e) => e.tipo === 'permiso.pedido')
  assert.ok(p1.tipo === 'permiso.pedido')
  assert.equal(p1.herramienta, 'escribir')
  assert.match(p1.peticion, /^[0-9a-f-]{36}$/, 'la página ve el identificador del lanzador, no el del motor')
  assert.deepEqual(JSON.parse(p1.entrada), { ruta: join(m.proyecto, 'uno.txt'), contenido: 'contenido de pega\n' })
  await m.hasta(estadoDe(agente, 'espera_permiso'))
  assert.equal(existsSync(join(m.proyecto, 'uno.txt')), false)
  dato(await m.pedir('permiso.responder', { peticion: p1.peticion, decision: 'si', recordar_en_sesion: true }))
  await esperar(() => existsSync(join(m.proyecto, 'uno.txt')), 8000, 'que escriba tras el sí')
  await m.hasta((e) => e.tipo === 'permiso.retirado' && e.peticion === p1.peticion)
  // Al motor se le contesta sin «recordar»: lo recuerda el lanzador.
  assert.deepEqual(m.pega().find((x) => x.que === 'permiso_contestado')!.d, { tipo: 'permiso', peticion: 'pm1', decision: 'si', recordar: false })
  // La primera respuesta acaba después de escribir: se espera a ella para no confundirla con la segunda.
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  const n = m.eventos.length
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Otro [pega:permiso dos.txt] y [pega:fuera /etc/talos-pega.txt] y [pega:permiso ' + join(m.estado, 'recibo.json') + '] y [pega:malo]' }))
  await esperar(() => existsSync(join(m.proyecto, 'dos.txt')), 8000, 'lo recordado pasa sin preguntar')
  await m.hasta((e) => e.tipo === 'agente.fin_respuesta' && m.eventos.indexOf(e) > n)
  // El mal formado se dice y se le contesta que no.
  assert.ok(m.eventos.slice(n).some((e) => e.tipo === 'agente.error' && e.codigo === 'linea_rota'))
  assert.equal(m.eventos.slice(n).filter((e) => e.tipo === 'permiso.pedido').length, 0, 'ninguno de estos se pregunta')
  const negados = m.pega().filter((x) => x.que === 'permiso_contestado' && (x.d as { decision: string }).decision === 'no').map((x) => (x.d as { motivo: string }).motivo)
  assert.deepEqual(negados, ['Fuera de la carpeta del proyecto: no se deja.', 'La carpeta de estado de TALOS se lee, no se escribe: solo la cambian las órdenes de TALOS.', 'Petición de permiso mal formada.'])
  assert.equal(existsSync('/etc/talos-pega.txt'), false)
  assert.equal(existsSync(join(m.estado, 'recibo.json')), false)
})

test('una orden de terminal se pregunta siempre que nombre la carpeta de estado, aunque la terminal esté recordada; un no llega con su motivo', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Uno [pega:terminal ls]')
  const p1 = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: (p1 as { peticion: string }).peticion, decision: 'si', recordar_en_sesion: true }))
  await m.hasta((e) => e.tipo === 'agente.fin_respuesta')
  dato(await m.pedir('agente.mensaje', { agente, texto: `Dos [pega:terminal cat ${m.estado}/x]` }))
  const p2 = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.entrada.includes(m.estado))
  dato(await m.pedir('permiso.responder', { peticion: (p2 as { peticion: string }).peticion, decision: 'no', motivo: 'Eso no' }))
  await m.hasta((e) => e.tipo === 'agente.texto' && e.texto === 'No he ejecutado la orden.')
  assert.equal((m.pega().filter((x) => x.que === 'permiso_contestado').at(-1)!.d as { motivo: string }).motivo, 'Eso no')
})

test('gasto con precio: el que dice el motor, sumado por sesión; al tope se para', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Caro [pega:coste 0.3] [pega:llamadas 3]', { cuenta: 'cta_caro', topes: { gasto_usd: 1, vueltas: 50 } })
  const f1 = await m.hasta((e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(f1.tipo === 'agente.fin_respuesta' && Math.abs(f1.coste_estimado_usd! - 0.9) < 1e-9, JSON.stringify(f1))
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Más [pega:coste 0.3] [pega:llamadas 3]' }))
  // El motor tiene 0,1 de tope en este proceso: hace una llamada y no empieza otra; el lanzador lo para por el tope.
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope' && /tope de gasto/.test(e.texto))
  await esperar(() => m.lz.pids().length === 0, 8000, 'que se pare')
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'sigue' })).codigo, 'tope')
  const s = dato<{ sesiones: { coste_estimado_usd: number; sin_precio?: boolean }[] }>(await m.pedir('agentes.listar')).sesiones[0]!
  assert.ok(Math.abs(s.coste_estimado_usd - 1.2) < 1e-9, JSON.stringify(s))
  assert.equal(s.sin_precio, undefined)
  assert.deepEqual(arranques(m).map((a) => a.topes), [{ vueltas: 50, gasto_usd: 1 }])
})

test('sin precio: no hay tope de gasto ni USD, solo vueltas; la caja y el historial lo dicen', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Local [pega:llamadas 3]', { topes: { gasto_usd: 0.01, vueltas: 4 } })
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /no tiene precio/.test(e.texto))
  const f1 = await m.hasta((e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(f1.tipo === 'agente.fin_respuesta' && f1.coste_estimado_usd === null && f1.coste_de === 'desconocido')
  // El tope de gasto va igual, como número (el motor real no acepta otra cosa); sin precio, el motor no lo vigila.
  assert.deepEqual(arranques(m)[0]!.topes, { vueltas: 4, gasto_usd: 0.01 })
  assert.equal(arranques(m)[0]!.proveedor.contexto, 32_768, 'sin contexto conocido, el supuesto')
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  // Con 0,01 USD de tope y sin precio, sigue: lo que para es la vuelta 5.
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Otra [pega:llamadas 3]' }))
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope' && /tope de vueltas/.test(e.texto))
  await esperar(() => m.lz.pids().length === 0, 8000, 'que se pare')
  const s = dato<{ sesiones: { sesion: string; sin_precio?: boolean; coste_estimado_usd: number | null }[] }>(await m.pedir('agentes.listar')).sesiones.find((x) => x.sesion === sesion)!
  assert.equal(s.sin_precio, true)
  assert.equal(s.coste_estimado_usd, null, 'sin precio no se da un 0 que parezca gratis')
})

test('parar corta la respuesta con el mismo proceso; un mensaje después sigue en él', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  const pid = m.lz.pids()[0]!
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta((e) => estadoDe(agente, 'espera_mensaje')(e) && e.tipo === 'agente.estado' && /^Parado/.test(e.motivo ?? ''))
  assert.ok(m.pega().some((x) => x.que === 'parar'))
  assert.deepEqual(m.lz.pids(), [pid])
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' }))
  await m.hasta((e) => e.tipo === 'agente.texto' && e.texto === 'Recibido: Sigue')
  assert.deepEqual(m.lz.pids(), [pid])
  assert.equal(arranques(m).length, 1)
})

test('con dos en marcha no cabe otro: parar no hace sitio (el motor sigue ahí), cerrar sí, y el aviso dice eso', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  const dos = await lanzar(m, 'Hola')
  await m.hasta(estadoDe(dos.agente, 'espera_mensaje'))
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  const otro = { cuenta: 'cta_local', perfil: PERFIL, encargo: 'Otro' }
  const e = error(await m.pedir('agente.lanzar', otro))
  assert.equal(e.codigo, 'tope')
  assert.match(e.texto, /cierra uno en la lista de agentes \(si está trabajando, páralo primero\)/)
  dato(await m.pedir('agente.cerrar', { agente }))
  dato(await m.pedir('agente.lanzar', otro))
})

test('un motor que no hace caso: parar y cerrar acaban con la escalera de señales', async (t) => {
  const m = await montar(t, { terco: true })
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 60000]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  const pid = m.lz.pids()[0]!
  const t0 = Date.now()
  dato(await m.pedir('agente.parar', { agente }))
  assert.equal(vivo(pid), false)
  assert.ok(Date.now() - t0 < 12_000)
  // Primero `parar`, después `salir`, y solo entonces SIGTERM (ni SIGINT: el primer paso con el motor es pedirle salir).
  const que = m.pega().filter((x) => ['parar', 'salir', 'senal'].includes(x.que as string)).map((x) => (x.que === 'senal' ? x.s : x.que))
  assert.deepEqual(que.slice(0, 3), ['parar', 'salir', 'SIGTERM'])
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
})

test('retomar: cerrado, se retoma con su sesión del motor y su gasto; una sesión de Claude Code no se retoma con el motor', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Primero [pega:coste 0.2]', { cuenta: 'cta_caro' })
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  dato(await m.pedir('agente.cerrar', { agente }))
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'cta_caro' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Segundo [pega:coste 0.2]' }))
  await m.hasta((e) => e.tipo === 'agente.texto' && e.texto === 'Recibido: Segundo')
  const [a1, a2] = arranques(m)
  assert.equal(a2!.retomar, true)
  assert.equal(a2!.datos, a1!.datos)
  assert.equal(a2!.sesion, sesion)
  assert.ok(Math.abs(a2!.topes.gasto_usd - 4.8) < 1e-9, JSON.stringify(a2!.topes))
  const f2 = await m.hasta((e) => e.tipo === 'agente.fin_respuesta' && e.agente === r.agente)
  assert.ok(f2.tipo === 'agente.fin_respuesta' && Math.abs(f2.coste_estimado_usd! - 0.4) < 1e-9)
  // Una sesión que se hizo con Claude Code: se lee, pero no se sigue con el motor.
  const ficha = JSON.parse(readFileSync(join(m.datos, 'sesiones', `${sesion}.json`), 'utf8'))
  delete ficha.motor
  writeFileSync(join(m.datos, 'sesiones', '00000000-0000-4000-8000-000000000001.json'), JSON.stringify({ ...ficha, sesion: '00000000-0000-4000-8000-000000000001', estado: 'parado' }))
  const e = error(await m.pedir('agente.retomar', { sesion: '00000000-0000-4000-8000-000000000001', cuenta: 'cta_caro' }))
  assert.equal(e.codigo, 'mensaje_no_valido')
  assert.match(e.texto, /Claude Code/)
})

test('fotos: se guardan en el proyecto y el motor recibe dónde está cada una y lo que dice la persona', async (t) => {
  const m = await montar(t)
  await lanzar(m, 'Como esta', { fotos: [{ tipo: 'image/png', datos: PNG, comentario: 'La curva' }], preparar: true })
  await m.hasta((e) => e.tipo === 'agente.fin_respuesta')
  const msj = m.pega().find((x) => x.que === 'mensaje') as { bloques: { texto?: string; imagen?: string; huella?: string }[] }
  const ruta = /guardada en (encargo\/fotos-[^/]+\/foto-1\.png)/.exec(msj.bloques[0]!.texto!)![1]!
  assert.match(msj.bloques[0]!.texto!, /«La curva»/)
  assert.equal(msj.bloques[1]!.huella, createHash('sha256').update(PNG).digest('hex'))
  assert.match(msj.bloques[2]!.texto!, /Como esta/)
  assert.ok(existsSync(join(m.proyecto, ruta)))
  const persona = m.eventos.find((e) => e.tipo === 'persona.mensaje')
  assert.ok(persona?.tipo === 'persona.mensaje' && persona.adjuntas?.[0]?.ruta === ruta)
})

test('el motor que muere a mitad: muerto, y con precio lo que no se supo de su gasto se apunta como todo lo que quedaba', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Muere [pega:muere]', { cuenta: 'cta_caro', topes: { gasto_usd: 3, vueltas: 40 } })
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'murio')
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'gasto')
  await m.hasta(estadoDe(agente, 'muerto'))
  // Lo que no se supo cuenta como todo lo que quedaba: el tope se ha alcanzado y ya no se retoma.
  assert.equal(error(await m.pedir('agente.retomar', { sesion, cuenta: 'cta_caro' })).codigo, 'tope')
})

test('sin TALOS conectado en el motor no trabaja; sin vigía tampoco', async (t) => {
  const m = await montar(t, { sinTalos: true })
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'sin_talos')
  await esperar(() => m.lz.pids().length === 0, 8000, 'que se pare')
  await m.hasta(estadoDe(agente, 'muerto'))
  const n = await montar(t, { vigia: { orden: process.execPath, args: ['-e', ''], env: {} } })
  const b = await lanzar(n, 'Hola')
  await n.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'relevo', 10_000)
  await n.hasta(estadoDe(b.agente, 'muerto'))
})

test('el vigía: si la aplicación muere, el motor y lo que lanzó mueren; si se congela, se le interrumpe y al volver queda dicho', async (t) => {
  const m = await montar(t)
  const arrancar = () => {
    const aparte = spawn(process.execPath, [APARTE, JSON.stringify({ datos: m.datos, home: m.home, motor: m.motor, vigia: VIGIA, aparte: DISCO, temporal: m.temporal, talos: TALOS, proyecto: m.proyecto, estado: m.estado, perfil: PERFIL, encargo: 'Largo [pega:tarda 60000]', cuenta: 'cta_local', latidoMs: 100 })], { stdio: ['ignore', 'pipe', 'inherit'] })
    m.apartes.push(aparte)
    return new Promise<{ aparte: typeof aparte; pid: number; sesion: string }>((ok, mal) => {
      let b = ''
      aparte.stdout!.setEncoding('utf8')
      aparte.stdout!.on('data', (d: string) => {
        b += d
        const i = b.indexOf('\n')
        if (i >= 0) {
          const j = JSON.parse(b.slice(0, i)) as { pid: number; sesion: string }
          ok({ aparte, ...j })
        }
      })
      aparte.once('exit', (c) => mal(new Error(`el lanzador aparte salió con ${c}`)))
    })
  }
  // Muere de golpe.
  await m.lz.cerrarTodo()
  const uno = await arrancar()
  await dormir(500)
  const hijos = descendientes(uno.pid)
  assert.ok(hijos.length >= 1)
  uno.aparte.kill('SIGKILL')
  await esperar(() => !vivo(uno.pid) && hijos.every((h) => !vivo(h)), 5000, 'que el vigía acabe con el motor y su grupo')
  // Se congela: el vigía deja dicho por qué y le interrumpe (SIGINT); el motor sale.
  const dos = await arrancar()
  const inicio = leerInicioProceso(dos.pid)
  dos.aparte.kill('SIGSTOP')
  await esperar(() => leerInicioProceso(dos.pid) !== inicio, 5000, 'que el vigía pare al motor')
  assert.ok(m.pega().some((x) => x.que === 'senal' && x.s === 'SIGINT' && x.pid === dos.pid))
  const fuera = new Promise((ok) => dos.aparte.once('exit', ok))
  dos.aparte.kill('SIGKILL')
  // Su cerrojo vale mientras su proceso exista (también sin recoger): se espera a que haya salido.
  await fuera
  // Al volver a abrir: los dos como muertos, el segundo con el motivo de la congelación.
  const lz = await m.nuevo()
  const listado = dato<{ sesiones: { sesion: string; estado: string }[] }>(await m.pedir('agentes.listar', {}, lz))
  for (const s of [uno.sesion, dos.sesion]) assert.equal(listado.sesiones.find((x) => x.sesion === s)?.estado, 'muerto')
  const h = dato<{ eventos: Evento[] }>(await m.pedir('sesion.historial', { sesion: dos.sesion, desde: 1 }, lz)).eventos
  assert.ok(h.some((e) => e.tipo === 'agente.estado' && /dejó de responder/.test(e.motivo ?? '')), JSON.stringify(h.slice(-3)))
})

test('el motor de pega rechaza lo que rechaza el de verdad: un «empezar» sin contexto o sin tope de gasto no arranca', async (t) => {
  const raiz = mkdtempSync(join(tmpdir(), 'motor-pega-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const registro = join(raiz, 'pega.jsonl')
  writeFileSync(registro, '')
  writeFileSync(join(raiz, 'pega.json'), JSON.stringify({ registro, sinTalos: true }))
  const base = {
    tipo: 'empezar', sesion: 's1', retomar: false, proyecto: raiz, estado: null, datos: join(raiz, 'datos'), clave: null, instrucciones: 'x',
    proveedor: { protocolo: 'openai', url: 'http://127.0.0.1:9/v1', modelo: 'm', contexto: 32_768, imagenes: false, precio_usd_mtok: null, cabecera: null },
    herramientas_talos: null, topes: { vueltas: 4, gasto_usd: 5 }, permisos: 'normal', encierro: { programa: '/usr/bin/bwrap' },
  }
  const una = async (e: unknown): Promise<Record<string, any>[]> => {
    const h = spawn(process.execPath, [PEGA, '--pega-config', join(raiz, 'pega.json')], { stdio: ['pipe', 'pipe', 'ignore'] })
    let out = ''
    h.stdout!.setEncoding('utf8').on('data', (d: string) => { out += d })
    // Con la entrada cerrada sale él, cuando ya ha contestado: se espera a eso, no un rato fijo.
    const cierra = new Promise((ok) => h.once('close', ok))
    h.stdin!.end(`${JSON.stringify(e)}\n`)
    const plazo = setTimeout(() => h.kill('SIGKILL'), 30_000)
    await cierra
    clearTimeout(plazo)
    return out.split('\n').filter((l) => l !== '').map((l) => JSON.parse(l))
  }
  for (const malo of [{ ...base, topes: { vueltas: 4, gasto_usd: null } }, { ...base, proveedor: { ...base.proveedor, contexto: null } }, { ...base, proveedor: { ...base.proveedor, cabecera: 'anthropic' } }]) {
    const dicho = await una(malo)
    assert.ok(dicho.some((x) => x.tipo === 'error' && x.codigo === 'mensaje_no_valido'), JSON.stringify(dicho))
    assert.ok(!dicho.some((x) => x.tipo === 'inicio'), 'no arranca')
  }
  assert.ok((await una(base)).some((x) => x.tipo === 'inicio'), 'el bueno arranca')
})

test('K7-H7: no se borra una cuenta mientras un agente suyo arranca, al lanzarlo o al escribirle; si no arranca o ya se cerró, sí', async (t) => {
  const m = await montar(t)
  const borrar = () => m.pedir('cuenta.borrar', { cuenta: 'cta_local' })
  const lanzando = lanzar(m, 'hola')
  assert.equal(error(await borrar()).codigo, 'ocupado', 'arrancando')
  const { agente, sesion } = await lanzando
  assert.equal(error(await borrar()).codigo, 'ocupado', 'en marcha')
  await m.hasta(estadoDe(agente, 'espera_mensaje'))
  dato(await m.pedir('agente.cerrar', { agente }))
  // Retomada, sin proceso hasta el primer mensaje.
  const otra = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'cta_local' }))
  const escribiendo = m.pedir('agente.mensaje', { agente: otra.agente, texto: 'sigue' })
  assert.equal(error(await borrar()).codigo, 'ocupado', 'arrancando con un mensaje')
  dato(await escribiendo)
  await m.hasta(estadoDe(otra.agente, 'espera_mensaje'))
  dato(await m.pedir('agente.cerrar', { agente: otra.agente }))
  // Un lanzamiento que falla no la deja ocupada.
  error(await m.pedir('agente.lanzar', { cuenta: 'cta_local', perfil: 'no existe', encargo: 'hola' }))
  dato(await borrar())
})
