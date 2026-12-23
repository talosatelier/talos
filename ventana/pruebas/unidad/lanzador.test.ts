// El lanzador entero (contrato `ventana-agentes-v3`, §2–§5 y §7) con un `claude` de pega que habla el mismo flujo
// JSON y pide los permisos por la herramienta de permisos real (el relevo MCP): sin gastar cupo.
import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { createHash } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import fs from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
import { connect, createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import type { Evento, Perfil, Respuesta } from '../../src/api/agentes.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { foto } from '../foto.ts'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Historial, NoGuardado } from '../../electron/lanzador/almacen.ts'
import { entradaFiel, MAX } from '../../electron/lanzador/flujo.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import type { Orden } from '../../electron/lanzador/perfil.ts'
import { leerInicioProceso, vivo } from '../../electron/lanzador/procesos.ts'

const PEGA = fileURLToPath(new URL('../claude-pega.mjs', import.meta.url))
const RELEVO = fileURLToPath(new URL('../../electron/lanzador/relevo.ts', import.meta.url))
const APARTE = fileURLToPath(new URL('../lanzador-aparte.ts', import.meta.url))
const DISCO: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))], env: {} }
/** Un `talos-mcp` de pega: sin TALOS no se lanza (§6, I7). */
const TALOS: Orden = { orden: process.execPath, args: [fileURLToPath(new URL('../talos-mcp-pega.mjs', import.meta.url))], env: {} }
const HABILIDAD = fileURLToPath(new URL('../../../habilidad/SKILL.md', import.meta.url))
const PERFIL: Perfil = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }
const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13])
const CLAVE = 'clave-de-pega-0123456789'

/** Un cifrador de pega (el de verdad es `safeStorage` de Electron): invierte los bytes y marca el principio. */
const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}

interface Ajustes { sesion?: boolean; version?: string; terco?: boolean; aLaVez?: number; cifrador?: Cifrador | null; sinClaude?: boolean; restaura?: 'todo' | 'nada'; arranqueMs?: number; inicioMs?: number; pausaMs?: number; entradaMs?: number; entradas?: Record<string, { tool: string; input: unknown }>; talos?: Orden | null; topeHistorial?: number; sinCaja?: boolean; aMedias?: boolean; disco?: Orden; plazoDiscoMs?: number; git?: boolean; quedan?: RegExp; socat?: boolean; habilidad?: string; antes?: (m: { proyecto: string; home: string; temporal: string }) => void }

/** De lo nuevo, lo que no hace nadie más que `claude`: ficheros vacíos, carpetas vacías, sus líneas de `exclude` y los dos que escribe con contenido. */
const deClaude = (a: Map<string, string>, b: Map<string, string>) => [...b].filter(([k, v]) => a.get(k) !== v && (/ 0 B| vacía$/.test(v) || /\/(info\/exclude|commondir|\.config\/git\/ignore)$/.test(k))).map(([k, v]) => `${k}: ${v}`)

let contador = 0
async function montar(t: TestContext, o: Ajustes = {}) {
  const raiz = mkdtempSync(join(tmpdir(), 'lanzador-'))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'estado')
  const home = join(raiz, 'home')
  const datos = join(raiz, 'datos')
  const temporal = join(raiz, 'tmp')
  for (const d of [proyecto, estado, home, temporal]) mkdirSync(d)
  if (o.git) execFileSync('git', ['init', '-q', proyecto], { env: { PATH: process.env.PATH, HOME: home } })
  o.antes?.({ proyecto, home, temporal })
  /** Lo que hay donde `claude` deja sus ficheros: al acabar cada prueba, no tiene que haber nada de él (K1). */
  const sitios = () => foto({ proyecto, home, temporal })
  const antes = sitios()
  if (o.aLaVez !== undefined) {
    mkdirSync(datos)
    writeFileSync(join(datos, 'ajustes.json'), JSON.stringify({ agentes_a_la_vez: o.aLaVez }))
  }
  const registro = join(raiz, 'pega.jsonl')
  writeFileSync(registro, '')
  const conf = join(raiz, 'pega.json')
  writeFileSync(conf, JSON.stringify({ registro, home, temporal, sinCaja: o.sinCaja, aMedias: o.aMedias, sesion: o.sesion ?? true, version: o.version, terco: o.terco ?? false, restaura: o.restaura ?? 'todo', arranqueMs: o.arranqueMs ?? 0, inicioMs: o.inicioMs ?? 0, pausaMs: o.pausaMs ?? 0, entradaMs: o.entradaMs ?? 0, entradas: o.entradas ?? {} }))
  const bin = join(raiz, 'claude')
  writeFileSync(bin, `#!/bin/sh\nexec '${process.execPath}' '${PEGA}' --pega-config '${conf}' "$@"\n`)
  chmodSync(bin, 0o755)
  const todos: Lanzador[] = []
  /** El proyecto abierto en la ventana (una prueba lo cambia). */
  const abierto: { carpeta: string | null; estado: string | null } = { carpeta: proyecto, estado }
  const relevo = { orden: process.execPath, args: [RELEVO], env: {} }
  /** El `talos-mcp` que ve el lanzador (una prueba lo quita a mitad). */
  const talos: { orden: Orden | null } = { orden: o.talos === undefined ? TALOS : o.talos }
  const nuevo = async (d = datos) => {
    const lz = new Lanzador({
      datos: d, home, temporal, aparte: o.disco ?? DISCO, claude: () => (o.sinClaude ? null : bin), relevo, talosMcp: () => talos.orden,
      habilidadTalos: o.habilidad ?? null, proyecto: () => ({ ...abierto }),
      talos: () => ({ env: { PATH: `/carpeta/de/talos:${process.env.PATH}`, TALOS_EJECUTORES: '/ejecutores.json' }, orden: true }), socat: () => o.socat ?? true,
      // Lo que no debe pasar al agente: claves y carpetas de Claude de quien arranca la app, y opciones de Node.
      entorno: { ...process.env, ANTHROPIC_API_KEY: 'heredada-no-pasar', CLAUDE_CONFIG_DIR: '/no/heredar', NODE_OPTIONS: '--require /no/existe.js', LD_PRELOAD: '/no/existe.so' },
      cifrador: o.cifrador === undefined ? CIFRADOR : o.cifrador,
      // El latido, el de la app: con uno corto, un parón de medio segundo del equipo hace que el vigía pare al agente a mitad de
      // la prueba. Las de la aplicación congelada van en un proceso aparte, con el suyo.
      plazos: { interrumpir: 1500, terminar: 500 }, juntarParcialesMs: 20, topeHistorialBytes: o.topeHistorial, plazoDiscoMs: o.plazoDiscoMs,
    })
    todos.push(lz)
    await lz.arrancar()
    return lz
  }
  const lz = await nuevo()
  const eventos: Evento[] = []
  lz.alEvento((e) => eventos.push(e))
  /** Los lanzadores de otro proceso (una aplicación que muere o se congela) y sus datos. */
  const apartes: { aparte: ChildProcess; datos: string }[] = []
  t.after(async () => {
    for (const x of apartes) {
      if (x.aparte.exitCode === null && x.aparte.signalCode === null) {
        const sale = new Promise((ok) => x.aparte.once('exit', ok))
        x.aparte.kill('SIGKILL')
        await sale
      }
      // La aplicación murió: al volver a abrirla se quita lo que dejaron sus agentes.
      if (!todos.some((l) => l.registro.ruta.startsWith(x.datos))) await nuevo(x.datos)
    }
    for (const l of todos) await l.cerrarTodo()
    const quedan = deClaude(antes, sitios()).filter((x) => !o.quedan?.test(x))
    rmSync(raiz, { recursive: true, force: true })
    assert.deepEqual(quedan, [], 'lo que dejó `claude` sigue en el disco')
  })
  const pega = () => readFileSync(registro, 'utf8').split('\n').filter((l) => l !== '').map((l) => JSON.parse(l) as Record<string, unknown>)
  const pedir = (tipo: string, campos: Record<string, unknown> = {}) => lz.pedir({ id: `p${++contador}`, tipo, ...campos })
  const hasta = async (que: (e: Evento, i: number, lista: Evento[]) => boolean, ms = 8000): Promise<Evento> => {
    const t0 = Date.now()
    for (;;) {
      const e = eventos.find(que)
      if (e) return e
      if (Date.now() - t0 > ms) throw new Error(`no llega el evento; llegaron: ${eventos.map((x) => x.tipo + ('estado' in x ? `:${x.estado}` : '')).join(', ')}`)
      await new Promise((r) => setTimeout(r, 15))
    }
  }
  return { lz, apartes, raiz, temporal, sitios, antes, proyecto, estado, home, bin, relevo, datos, eventos, pega, pedir, hasta, nuevo, abierto, talos }
}
type Montaje = Awaited<ReturnType<typeof montar>>

const dato = <T>(r: Respuesta): T => {
  assert.equal(r.ok, true, JSON.stringify(r))
  return (r as { dato: T }).dato
}
const error = (r: Respuesta): string => {
  assert.equal(r.ok, false, JSON.stringify(r))
  return (r as { error: { codigo: string } }).error.codigo
}
/** El k-ésimo fin de respuesta de ese agente (sin estado: `hasta` vuelve a mirar la lista entera en cada vuelta). */
const fin = (ag: string, k = 1) => (e: Evento, i: number, lista: Evento[]) =>
  e.agente === ag && e.tipo === 'agente.fin_respuesta' && lista.slice(0, i + 1).filter((x) => x.agente === ag && x.tipo === 'agente.fin_respuesta').length === k
const peticion = (e: Evento): string => (e.tipo === 'permiso.pedido' || e.tipo === 'pregunta.pedida' ? e.peticion : '')
const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms))
const arranques = (m: Montaje) => m.pega().filter((x) => x.que === 'arranca') as { pid: number; argv: string[]; cwd: string; path: string; env: Record<string, string> }[]

async function lanzar(m: Montaje, encargo: string, extra: Record<string, unknown> = {}): Promise<{ agente: string; sesion: string }> {
  return dato(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo, ...extra }))
}

test('§3/§5: lanzar → inicio, texto en vivo, fin de respuesta y espera; eventos numerados 1, 2, 3… y releídos del disco', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  const tipos = m.eventos.map((e) => e.tipo as string)
  for (const x of ['persona.mensaje', 'agente.inicio', 'agente.texto_parcial', 'agente.texto', 'agente.fin_respuesta', 'agente.contexto']) assert.ok(tipos.includes(x), x)
  assert.deepEqual(m.eventos.map((e) => e.n), m.eventos.map((_, i) => i + 1))
  assert.ok(m.eventos.every((e) => e.agente === agente && e.sesion === sesion))
  const texto = m.eventos.find((e) => e.tipo === 'agente.texto')
  assert.equal(texto?.tipo === 'agente.texto' ? texto.texto : null, 'Recibido: Hola')
  const h = dato<{ eventos: Evento[]; siguiente: number }>(await m.pedir('sesion.historial', { sesion, desde: 3 }))
  assert.deepEqual(h.eventos, m.eventos.filter((e) => e.n >= 3))
  assert.equal(h.siguiente, m.eventos.length + 1)
  const l = dato<{ vivos: { agente: string; estado: string }[]; sesiones: { sesion: string }[] }>(await m.pedir('agentes.listar'))
  assert.deepEqual(l.vivos.map((v) => [v.agente, v.estado]), [[agente, 'espera_mensaje']])
  assert.deepEqual(l.sesiones.map((s) => s.sesion), [sesion])
})

test('§2.3 permiso «sí»: la petición llega con herramienta y entrada, espera, y con «sí» se escribe', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Escribe [pega:permiso Write a.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  assert.ok(p.tipo === 'permiso.pedido' && p.herramienta === 'Write' && p.entrada.includes('a.txt'))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_permiso')
  assert.equal(existsSync(join(m.proyecto, 'a.txt')), false)
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si' }))
  await m.hasta(fin(agente))
  assert.equal(readFileSync(join(m.proyecto, 'a.txt'), 'utf8'), 'contenido de pega\n')
  assert.ok(m.eventos.some((e) => e.tipo === 'permiso.retirado' && e.peticion === peticion(p)))
  // Contestar dos veces la misma petición no hace nada.
  assert.equal(error(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si' })), 'no_existe')
})

test('§2.3 permiso «no»: no se escribe y el fin de respuesta dice qué se negó', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Escribe [pega:permiso Write b.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'no', motivo: 'Mejor no.' }))
  const f = await m.hasta(fin(agente))
  assert.equal(existsSync(join(m.proyecto, 'b.txt')), false)
  assert.ok(f.tipo === 'agente.fin_respuesta' && f.negados.includes('Write'))
  const resultado = m.eventos.find((e) => e.tipo === 'agente.resultado')
  assert.ok(resultado?.tipo === 'agente.resultado' && resultado.error && resultado.contenido.includes('Mejor no.'))
})

test('§2.3 sin contestar: la petición espera, no se aprueba sola', async (t) => {
  const m = await montar(t)
  await lanzar(m, 'Escribe [pega:permiso Write c.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  await dormir(2500)
  assert.equal(existsSync(join(m.proyecto, 'c.txt')), false)
  assert.equal(m.eventos.some((e) => e.tipo === 'agente.fin_respuesta' || e.tipo === 'permiso.retirado'), false)
  const l = dato<{ vivos: { estado: string; pendientes: { peticion: string }[] }[] }>(await m.pedir('agentes.listar'))
  assert.equal(l.vivos[0]?.estado, 'espera_permiso')
  assert.deepEqual(l.vivos[0]?.pendientes.map((x) => x.peticion), [peticion(p)])
  assert.ok(m.pega().some((r) => r.que === 'permiso_pedido') && !m.pega().some((r) => r.que === 'permiso_contestado'))
})

test('§2.3 negado siempre: escribir fuera del proyecto y del estado se niega solo, sin preguntar', async (t) => {
  const m = await montar(t)
  const fuera = join(m.raiz, 'fuera.txt')
  const { agente } = await lanzar(m, `[pega:fuera ${fuera}] y [pega:fuera ${join(m.proyecto, '..', 'home', 'x.txt')}]`)
  await m.hasta(fin(agente))
  assert.equal(existsSync(fuera), false)
  assert.equal(existsSync(join(m.raiz, 'home', 'x.txt')), false)
  assert.equal(m.eventos.some((e) => e.tipo === 'permiso.pedido'), false)
})

test('§2.3 negado siempre: un enlace dentro del proyecto que apunta fuera no sirve para salir', async (t) => {
  const m = await montar(t)
  symlinkSync(m.raiz, join(m.proyecto, 'atajo'))
  const { agente } = await lanzar(m, `[pega:fuera ${join(m.proyecto, 'atajo', 'fuera2.txt')}]`)
  await m.hasta(fin(agente))
  assert.equal(existsSync(join(m.raiz, 'fuera2.txt')), false)
  assert.equal(m.eventos.some((e) => e.tipo === 'permiso.pedido'), false)
})

test('§2.3 la herramienta de permisos de la aplicación no la puede usar el agente', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:propia]')
  await m.hasta(fin(agente))
  assert.equal(m.eventos.some((e) => e.tipo === 'permiso.pedido'), false)
  const contestado = m.pega().find((r) => r.que === 'permiso_contestado') as { d?: { behavior?: string } } | undefined
  assert.equal(contestado?.d?.behavior, 'deny')
})

test('§2.3 menor M2: el socket del relevo es solo del usuario, y quien tenga la ficha no puede abrir más de 16 permisos a la vez en nombre del agente', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Espera [pega:tarda 20000]')
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial')
  const env = (JSON.parse(readFileSync(join(m.datos, 'agentes', agente, 'mcp.json'), 'utf8')) as { mcpServers: Record<string, { env: Record<string, string> }> }).mcpServers.talos_permisos!.env
  assert.equal(fs.statSync(env.TALOS_RELEVO_SOCKET!).mode & 0o777, 0o600)
  const pedir = (i: number) => new Promise<string>((ok) => {
    const s = connect(env.TALOS_RELEVO_SOCKET!)
    let buf = ''
    s.on('connect', () => s.write(`${JSON.stringify({ ficha: env.TALOS_RELEVO_FICHA, args: { tool_name: 'Bash', input: { command: `echo ${i}` } } })}\n`))
    s.on('data', (d) => { buf += d })
    s.on('close', () => ok(buf.trim()))
    s.on('error', () => ok('error'))
  })
  const respuestas = Array.from({ length: 20 }, (_, i) => pedir(i))
  for (let i = 0; i < 200 && m.eventos.filter((e) => e.tipo === 'permiso.pedido').length < 16; i++) await dormir(20)
  await dormir(300)
  const pedidos = m.eventos.filter((e) => e.tipo === 'permiso.pedido')
  assert.equal(pedidos.length, 16)
  const l = dato<{ vivos: { pendientes: unknown[] }[] }>(await m.pedir('agentes.listar'))
  assert.equal(l.vivos[0]!.pendientes.length, 16)
  await Promise.all(pedidos.map((p) => m.pedir('permiso.responder', { peticion: peticion(p), decision: 'no' })))
  const r = await Promise.all(respuestas)
  assert.equal(r.filter((x) => x.includes('Too many unanswered permission requests')).length, 4)
  assert.ok(r.every((x) => x.includes('"deny"')), 'ninguna se aprueba')
})

test('§2.3 «recordar en esta sesión» vale para esa herramienta en esa sesión, no para otra', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:permiso Write d.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si', recordar_en_sesion: true }))
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:permiso Write e.txt] y [pega:bash ls]' }))
  const b = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.n > p.n)
  assert.ok(b.tipo === 'permiso.pedido' && b.herramienta === 'Bash', 'Write ya no pregunta; Bash sí')
  assert.ok(existsSync(join(m.proyecto, 'e.txt')))
  dato(await m.pedir('permiso.responder', { peticion: peticion(b), decision: 'no' }))
  await m.hasta(fin(agente, 2))
  // Otro agente (otra sesión) vuelve a preguntar por Write.
  const otro = await lanzar(m, '[pega:permiso Write f.txt]')
  const q = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.agente === otro.agente)
  assert.ok(q.tipo === 'permiso.pedido' && q.herramienta === 'Write')
})

/** Los permisos pendientes que da `agentes.listar` (lo que ve una página que se acaba de abrir). */
const pendientes = async (m: Montaje) => dato<{ vivos: { pendientes: { peticion: string; entrada: string; recortada: boolean }[] }[] }>(await m.pedir('agentes.listar')).vivos.flatMap((v) => v.pendientes)
const pedido = (e: Evento) => {
  assert.ok(e.tipo === 'permiso.pedido')
  return e
}

test('§2.3 la entrada de un permiso llega entera: un guion de 50 000 caracteres se enseña, se guarda y se ejecuta igual byte a byte', async (t) => {
  const trozo = 'pieza = cq.Workplane("XY").box(10, 20, 3)  # añade «brida» \\n 漢字 🦾\t\r\n'
  const guion = trozo.repeat(Math.ceil(50_000 / trozo.length)).slice(0, 49_998) + '\u009b\n'
  assert.equal(guion.length, 50_000)
  const input = { file_path: 'guion.py', content: guion }
  const m = await montar(t, { entradas: { guion: { tool: 'Write', input } } })
  const { agente, sesion } = await lanzar(m, '[pega:pide guion]')
  const p = pedido(await m.hasta((e) => e.tipo === 'permiso.pedido'))
  assert.equal(p.recortada, false)
  assert.deepEqual(JSON.parse(p.entrada), input)
  // Lo mismo en la lista (una página recién abierta) y en el historial del disco.
  assert.deepEqual((await pendientes(m)).map((x) => [x.peticion, x.entrada, x.recortada]), [[p.peticion, p.entrada, false]])
  const h = dato<{ eventos: Evento[] }>(await m.pedir('sesion.historial', { sesion, desde: p.n }))
  assert.deepEqual(h.eventos[0], p)
  dato(await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'si' }))
  await m.hasta(fin(agente))
  assert.ok(readFileSync(join(m.proyecto, 'guion.py')).equals(Buffer.from(guion)), 'lo escrito es lo que se enseñó')
})

test('§2.3 una entrada por encima del tope llega recortada y lo dice; solo se puede denegar, también si la herramienta estaba recordada', async (t) => {
  const m = await montar(t, { entradas: {
    enorme: { tool: 'Write', input: { file_path: 'enorme.py', content: 'x'.repeat(MAX.entradaPermiso) } },
    corta: { tool: 'Write', input: { file_path: 'corta.py', content: 'x' } },
  } })
  const { agente } = await lanzar(m, '[pega:pide enorme]')
  const p = pedido(await m.hasta((e) => e.tipo === 'permiso.pedido'))
  assert.equal(p.recortada, true)
  assert.ok(Buffer.byteLength(p.entrada) <= MAX.entradaPermiso + 3)
  assert.equal((await pendientes(m))[0]?.recortada, true)
  for (const recordar_en_sesion of [false, true]) {
    const r = await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'si', recordar_en_sesion })
    assert.equal(error(r), 'mensaje_no_valido')
    assert.match(r.ok ? '' : r.error.texto, /no ha llegado entera.*solo se puede decir que no/)
  }
  assert.equal((await pendientes(m)).length, 1, 'sigue esperando')
  dato(await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'no', motivo: 'Pártelo.' }))
  await m.hasta(fin(agente))
  assert.equal(existsSync(join(m.proyecto, 'enorme.py')), false)
  // El «recordar» del sí rechazado no cuenta: Write sigue preguntando. Recordado de verdad, uno enorme pregunta igual.
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:pide corta]' }))
  const q = pedido(await m.hasta((e) => e.tipo === 'permiso.pedido' && e.n > p.n))
  dato(await m.pedir('permiso.responder', { peticion: q.peticion, decision: 'si', recordar_en_sesion: true }))
  await m.hasta(fin(agente, 2))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:pide corta] [pega:pide enorme]' }))
  const x = pedido(await m.hasta((e) => e.tipo === 'permiso.pedido' && e.n > q.n))
  assert.equal(x.recortada, true)
  dato(await m.pedir('permiso.responder', { peticion: x.peticion, decision: 'no' }))
  await m.hasta(fin(agente, 3))
  assert.equal(existsSync(join(m.proyecto, 'enorme.py')), false)
})

test('§2.3 lo que no se ve en la entrada de un permiso se enseña escrito, y se ejecuta tal cual', async (t) => {
  const command = 'echo a\u009bb\u200bc\u202ed\u00a0e\u{e0041}f\u2028g # \\u009b'
  const m = await montar(t, { entradas: { rara: { tool: 'Bash', input: { command } } } })
  const { agente } = await lanzar(m, '[pega:pide rara]')
  const p = pedido(await m.hasta((e) => e.tipo === 'permiso.pedido'))
  assert.equal(p.entrada, String.raw`{"command":"echo a\u009bb\u200bc\u202ed\u00a0e\udb40\udc41f\u2028g # \\u009b"}`)
  assert.equal(p.recortada, false)
  assert.deepEqual(JSON.parse(p.entrada), { command })
  dato(await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'si' }))
  await m.hasta(fin(agente))
  assert.deepEqual(m.pega().find((x) => x.que === 'ejecuta')?.entrada, { command })
})

test('pregunta del agente (AskUserQuestion): llega como pregunta y la respuesta vuelve al agente', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:pregunta]')
  const p = await m.hasta((e) => e.tipo === 'pregunta.pedida')
  assert.ok(p.tipo === 'pregunta.pedida')
  assert.deepEqual(p.preguntas, [{ pregunta: '¿Qué color prefieres?', opciones: ['Rojo', 'Azul'], varias: false }])
  assert.equal(error(await m.pedir('permiso.responder', { peticion: p.peticion, decision: 'si' })), 'mensaje_no_valido')
  dato(await m.pedir('pregunta.responder', { peticion: p.peticion, respuesta: { '¿Qué color prefieres?': 'Azul' } }))
  const r = await m.hasta((e) => e.tipo === 'permiso.retirado' && e.peticion === p.peticion)
  assert.equal(r.tipo === 'permiso.retirado' && r.motivo, 'Contestada.')
  await m.hasta(fin(agente))
  const texto = m.eventos.find((e) => e.tipo === 'agente.texto')
  assert.ok(texto?.tipo === 'agente.texto' && texto.texto.includes('Azul'))
})

test('§3 mensaje mientras trabaja: se apila y el agente lo atiende después', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 800]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Nota sin pararlo' }))
  await m.hasta(fin(agente, 2))
  const mensajes = m.pega().filter((r) => r.que === 'mensaje').map((r) => r.texto)
  assert.deepEqual(mensajes, ['Cuenta [pega:tarda 800]', 'Nota sin pararlo'])
  assert.equal(arranques(m).length, 1, 'el mismo proceso')
})

test('§3 parar: corta la respuesta (interrumpir) y la sesión sigue; el siguiente mensaje la retoma con --resume', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  const t0 = Date.now()
  dato(await m.pedir('agente.parar', { agente }))
  assert.ok(Date.now() - t0 < 1500, 'para con la interrupción, sin esperar al SIGTERM')
  const f = await m.hasta(fin(agente))
  assert.ok(f.tipo === 'agente.fin_respuesta' && f.como === 'aborted_streaming')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.motivo !== null)
  assert.deepEqual(m.pega().filter((r) => r.que === 'senal').map((r) => r.s), ['SIGINT'])
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' }))
  await m.hasta(fin(agente, 2))
  const a = arranques(m).map((r) => r.argv)
  assert.equal(a.length, 2)
  assert.equal(a[0]![a[0]!.indexOf('--session-id') + 1], sesion)
  assert.equal(a[1]![a[1]!.indexOf('--resume') + 1], sesion)
  assert.equal(a[1]!.includes('--session-id'), false)
  // El gasto: lo de la respuesta cortada y lo de la retomada (0,01 cada una), una vez cada una: el total de `claude` sigue
  // al retomar desde lo que tenía guardado, con la respuesta cortada dentro.
  const uso = dato<{ gasto_estimado_usd: number }>(await m.pedir('cuenta.uso', { cuenta: 'suscripcion' }))
  assert.ok(Math.abs(uso.gasto_estimado_usd - 0.02) < 1e-9, String(uso.gasto_estimado_usd))
  const s = dato<{ sesiones: { coste_estimado_usd: number }[] }>(await m.pedir('agentes.listar')).sesiones
  assert.ok(Math.abs(s[0]!.coste_estimado_usd - 0.02) < 1e-9, String(s[0]!.coste_estimado_usd))
})

/** Dos respuestas de 0,75 USD cortadas con «parar» (la segunda, retomando con --resume), con tope 1 USD. */
async function dosCortadas(m: Montaje): Promise<{ agente: string; sesion: string }> {
  const r = await lanzar(m, 'Cuenta [pega:coste 0.75] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.parar', { agente: r.agente }))
  const f1 = await m.hasta(fin(r.agente))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Sigue [pega:coste 0.75] [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > f1.n)
  dato(await m.pedir('agente.parar', { agente: r.agente }))
  await m.hasta(fin(r.agente, 2))
  return r
}
const costeDeLaSesion = async (m: Montaje) => dato<{ sesiones: { coste_estimado_usd: number }[] }>(await m.pedir('agentes.listar')).sesiones[0]!.coste_estimado_usd
/** Lo que vio la «API»: el `claude` de pega apunta cada llamada al empezarla, en todos sus procesos. */
const llamadasApi = (m: Montaje) => m.pega().filter((x) => x.que === 'llamada') as { usd: number; t: number; pid: number }[]
const gastoReal = (m: Montaje) => llamadasApi(m).reduce((s, x) => s + x.usd, 0)
const presupuestoDe = (argv: string[]) => argv[argv.indexOf('--max-budget-usd') + 1]
async function hastaEn(ev: Evento[], que: (e: Evento) => boolean, ms = 8000): Promise<Evento> {
  for (const t0 = Date.now(); Date.now() - t0 < ms; await dormir(15)) {
    const e = ev.find(que)
    if (e) return e
  }
  throw new Error(`no llega el evento; llegaron: ${ev.map((x) => x.tipo + ('codigo' in x ? `:${x.codigo}` : '')).join(', ')}`)
}

test('§2.5 tope de gasto propio (B1): cortando cada respuesta con «parar», el mensaje que pasaría el tope recibe `tope` y no arranca nada', async (t) => {
  const m = await montar(t)
  const { agente } = await dosCortadas(m)
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Otra [pega:coste 0.75]' })), 'tope')
  assert.equal(arranques(m).length, 2, 'no arranca un tercer proceso')
  assert.equal(m.pega().filter((x) => x.que === 'mensaje').length, 2, 'el programa no recibe el tercer mensaje')
  // La cifra es lo que cobró el programa: 0,75 por respuesta, cortada o no.
  assert.ok(Math.abs((await costeDeLaSesion(m)) - 1.5) < 1e-9, String(await costeDeLaSesion(m)))
  // A `claude` le llega su tope: el entero al lanzar y lo que queda al rearrancar (no el tope entero otra vez).
  const [a0, a1] = arranques(m).map((x) => x.argv)
  assert.equal(a0![a0!.indexOf('--max-budget-usd') + 1], '1')
  assert.equal(a1![a1!.indexOf('--max-budget-usd') + 1], '0.25')
})

test('§2.5 tope de gasto propio (B1): si al retomar el total de `claude` sale por debajo de lo que tenía guardado, la respuesta cuenta entera', async (t) => {
  const m = await montar(t, { restaura: 'nada' })
  const { agente } = await lanzar(m, 'Cuenta [pega:coste 0.75] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.parar', { agente }))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue [pega:coste 0.3]' }))
  await m.hasta(fin(agente, 2))
  const coste = await costeDeLaSesion(m)
  assert.ok(Math.abs(coste - 1.05) < 1e-9, `cobrado 1,05; contado ${coste}`)
})

test('§2.5 tope de gasto propio (B1): la respuesta que lo pasa para el agente; la sesión queda y lo siguiente es `tope`', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cara [pega:coste 1.2]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.motivo !== null)
  assert.deepEqual(m.lz.pids(), [], 'su proceso ya no está')
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'tope')
  assert.equal(arranques(m).length, 1)
})

test('§2.5 tope de gasto propio (B1): sobrevive a cerrar la app y retomar (va con la sesión); con el tope alcanzado no se retoma', async (t) => {
  const m = await montar(t)
  const { sesion } = await dosCortadas(m)
  await m.lz.cerrarTodo()
  const b = await m.nuevo()
  const r = await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' })
  assert.equal(error(r), 'tope')
  assert.match((r as { error: { texto: string } }).error.texto, /1\.5 de 1 USD/)
  assert.equal(arranques(m).length, 2)
})

/** Tres respuestas acabadas de 0,3 USD con tope 1 (0,9 gastados). */
async function tresAcabadas(m: Montaje): Promise<{ agente: string; sesion: string }> {
  const r = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(r.agente))
  for (const [k, texto] of [[2, 'Dos [pega:coste 0.3]'], [3, 'Tres [pega:coste 0.3]']] as const) {
    dato(await m.pedir('agente.mensaje', { agente: r.agente, texto }))
    await m.hasta(fin(r.agente, k))
  }
  return r
}

test('§2.5 H1 tope de gasto al cerrar la app, abrirla, retomar y escribir: `claude` mide su presupuesto por proceso (2.1.340), así que se le pasa lo que queda; con tope 1 la API no ve más de 1 USD y una llamada', async (t) => {
  const m = await montar(t)
  const { sesion } = await tresAcabadas(m)
  await m.lz.cerrarTodo()
  const b = await m.nuevo()
  const ev: Evento[] = []
  b.alEvento((e) => ev.push(e))
  const r = dato<{ agente: string }>(await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' }))
  dato(await b.pedir({ id: 'm', tipo: 'agente.mensaje', agente: r.agente, texto: 'Trabaja [pega:coste 0.3] [pega:llamadas 30]' }))
  await hastaEn(ev, (e) => e.tipo === 'agente.error' && e.codigo === 'tope')
  assert.ok(gastoReal(m) <= 1 + 0.3 + 1e-9, `la API vio ${gastoReal(m)} USD en ${llamadasApi(m).length} llamadas`)
  assert.equal(llamadasApi(m).length, 4)
  assert.equal(presupuestoDe(arranques(m).at(-1)!.argv), '0.1', 'lo que queda, no lo que `claude` ya contaba más lo que queda')
  assert.equal(error(await b.pedir({ id: 'm2', tipo: 'agente.mensaje', agente: r.agente, texto: 'Más' })), 'tope')
})

test('§2.5 H1 tope de gasto al parar a mitad de una respuesta y escribir: con tope 1 la API no ve más de 1 USD y una llamada', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Dos [pega:coste 0.3]' }))
  const f2 = await m.hasta(fin(agente, 2))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Larga [pega:coste 0.3] [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > f2.n)
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta(fin(agente, 3))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Trabaja [pega:coste 0.3] [pega:llamadas 30]' }))
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope')
  assert.ok(gastoReal(m) <= 1 + 0.3 + 1e-9, `la API vio ${gastoReal(m)} USD en ${llamadasApi(m).length} llamadas`)
  assert.equal(llamadasApi(m).length, 4)
  assert.equal(presupuestoDe(arranques(m).at(-1)!.argv), '0.1')
})

test('§2.5 H1 lo que queda de tope por debajo de lo que acepta Claude Code (0,000001 USD): `tope` sin arrancar nada (con 0 `claude` no arranca)', async (t) => {
  const m = await montar(t)
  for (const gasto_usd of [1e-9, 4e-7]) {
    const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola', topes: { gasto_usd } })
    assert.equal(error(r), 'tope', String(gasto_usd))
    assert.match((r as { error: { texto: string } }).error.texto, /0,000001/)
  }
  assert.equal(arranques(m).length, 0)
  assert.deepEqual(dato<{ sesiones: unknown[] }>(await m.pedir('agentes.listar')).sesiones, [])
  assert.deepEqual(m.eventos.filter((e) => e.tipo === 'agente.error'), [], 'sin avisos falsos de gasto')
})

test('§2.5 tope de vueltas por agente (I8): cuenta las de todos sus mensajes, también al rearrancar, y a `claude` le pasa las que quedan', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Uno', { topes: { vueltas: 3 } })
  const f1 = await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Dos' }))
  await m.hasta(fin(agente, 2))
  // Tercera respuesta cortada con «parar» antes de que su llamada salga en el flujo (como a veces en 2.1.340): no se
  // ve y no cuenta. El mensaje siguiente rearranca el proceso con la que queda.
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Tres [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > f1.n + 8)
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta(fin(agente, 3))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Cuatro' }))
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope')
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Cinco' })), 'tope')
  const a = arranques(m).map((x) => x.argv)
  assert.equal(a.length, 2)
  assert.equal(a[0]![a[0]!.indexOf('--max-turns') + 1], '3')
  assert.equal(a[1]![a[1]!.indexOf('--max-turns') + 1], '1', 'al rearrancar, las que quedan')
  assert.deepEqual(m.pega().filter((x) => x.que === 'mensaje').map((x) => x.texto), ['Uno', 'Dos', 'Tres [pega:tarda 20000]', 'Cuatro'])
})

test('§2.5 tope de vueltas por agente (I8): con mensajes en cola en el mismo proceso, pasado el tope se para (como mucho una de más)', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 500]', { topes: { vueltas: 1 } })
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  // Llega mientras escribe: va en la respuesta siguiente, que para `claude` tiene su propio --max-turns.
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Otra [pega:permiso Write otra.txt]' }))
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'tope')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.motivo !== null)
  assert.deepEqual(m.lz.pids(), [])
  assert.equal(existsSync(join(m.proyecto, 'otra.txt')), false, 'el mensaje en cola no llegó a hacer nada')
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Más' })), 'tope')
})

test('§2.5 H2 una respuesta que acaba sin decir su gasto (`claude` muerto, sin `result`) se apunta como lo que le quedaba a su proceso más una llamada como la respuesta más cara, y se dice', async (t) => {
  const m = await montar(t, { terco: true })
  const { agente } = await lanzar(m, 'Hola [pega:coste 0.3]', { topes: { gasto_usd: 1 } })
  const f1 = await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Cuenta [pega:coste 0.3] [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > f1.n)
  // Terco: no hace caso de la interrupción ni de SIGTERM; sale por SIGKILL, sin `result`.
  dato(await m.pedir('agente.parar', { agente }))
  const aviso = await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'gasto')
  assert.match(aviso.tipo === 'agente.error' ? aviso.texto : '', /no se sabe.*pudo costar más/)
  // Su proceso arrancó con 1 USD de presupuesto (0,3 ya dichos), más una llamada como la más cara (0,3).
  assert.ok(Math.abs((await costeDeLaSesion(m)) - 1.3) < 1e-9, String(await costeDeLaSesion(m)))
  assert.ok((await costeDeLaSesion(m)) >= gastoReal(m), `la API vio ${gastoReal(m)}`)
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.motivo !== null)
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'tope')
  assert.equal(arranques(m).length, 1)
})

test('§2.5 H2 si `claude` muere en reposo sin guardar su gasto (SIGKILL), al seguir retoma desde lo que tenía guardado: lo de después cuenta entero', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 5 } })
  await m.hasta(fin(agente))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  process.kill(m.lz.pids()[0]!, 'SIGKILL')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Dos [pega:coste 0.3]' }))
  await m.hasta(fin(r.agente))
  const coste = dato<{ sesiones: { coste_estimado_usd: number }[] }>(await m.pedir('agentes.listar')).sesiones[0]!.coste_estimado_usd
  assert.ok(Math.abs(gastoReal(m) - 0.6) < 1e-9, String(gastoReal(m)))
  assert.ok(Math.abs(coste - 0.6) < 1e-9, `apunta ${coste}; la API vio ${gastoReal(m)}`)
})

test('§2.5 H2 si `claude` retoma su total desde cero (una versión que no lo guarda), la primera respuesta cuenta entera: la cuenta no se queda corta', async (t) => {
  const m = await montar(t, { restaura: 'nada' })
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 5 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Dos [pega:coste 0.3]' }))
  await m.hasta(fin(agente, 2))
  await m.lz.cerrarTodo()
  const b = await m.nuevo()
  const ev: Evento[] = []
  b.alEvento((e) => ev.push(e))
  const r = dato<{ agente: string }>(await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' }))
  dato(await b.pedir({ id: 'm', tipo: 'agente.mensaje', agente: r.agente, texto: 'Tres [pega:coste 0.2]' }))
  await hastaEn(ev, (e) => e.tipo === 'agente.fin_respuesta')
  const coste = dato<{ sesiones: { coste_estimado_usd: number }[] }>(await b.pedir({ id: 'l', tipo: 'agentes.listar' })).sesiones[0]!.coste_estimado_usd
  assert.ok(Math.abs(gastoReal(m) - 0.8) < 1e-9, String(gastoReal(m)))
  assert.ok(Math.abs(coste - 0.8) < 1e-9, `apunta ${coste}; la API vio ${gastoReal(m)}`)
})

test('§3 cerrar: el agente termina, su proceso no queda y sale del registro', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const [pid] = m.lz.pids()
  assert.ok(pid && vivo(pid))
  dato(await m.pedir('agente.cerrar', { agente }))
  assert.equal(vivo(pid), false)
  assert.deepEqual(m.lz.registro.leer().entradas, [])
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.estado' && e.estado === 'terminado'))
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'hola' })), 'no_existe')
})

test('§3 cierre de la aplicación con un agente terco: interrumpir → SIGTERM → SIGKILL y no queda ninguno', async (t) => {
  const m = await montar(t, { terco: true })
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 30000]')
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial')
  const pids = m.lz.pids()
  assert.equal(pids.length, 1)
  const t0 = Date.now()
  await m.lz.cerrarTodo()
  assert.ok(Date.now() - t0 >= 1900, 'esperó los dos plazos')
  assert.equal(vivo(pids[0]!), false)
  assert.deepEqual(m.pega().filter((r) => r.que === 'senal').map((r) => r.s), ['SIGINT', 'SIGTERM'])
  assert.deepEqual(m.lz.registro.leer().entradas, [])
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.estado' && e.estado === 'parado'))
})

test('§3 el registro se escribe antes de usar el proceso: si no se puede apuntar, no se lanza y no queda nada', async (t) => {
  const m = await montar(t)
  rmSync(join(m.datos, 'registro.json'), { force: true })
  mkdirSync(join(m.datos, 'registro.json'))
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })), 'interno')
  await dormir(300)
  assert.deepEqual(m.lz.pids(), [])
  for (const a of arranques(m)) assert.equal(vivo(a.pid), false)
  assert.equal(m.pega().some((x) => x.que === 'mensaje'), false, 'no recibió el encargo')
  assert.deepEqual(dato<{ sesiones: unknown[] }>(await m.pedir('agentes.listar')).sesiones, [])
})

/**
 * Disco lleno (I2): las escrituras de `node:fs` que usa el lanzador fallan con ENOSPC mientras `lleno.si` (se cambian
 * en el módulo de verdad y se sincronizan con sus importaciones ESM). Cuenta las excepciones sin capturar.
 */
function discoLleno(t: TestContext): { si: boolean; excepciones: unknown[] } {
  const estado = { si: false, excepciones: [] as unknown[] }
  const originales = { appendFileSync: fs.appendFileSync, writeSync: fs.writeSync }
  const enospc = () => Object.assign(new Error('ENOSPC: no space left on device, write'), { code: 'ENOSPC', errno: -28, syscall: 'write' })
  fs.appendFileSync = ((...a: Parameters<typeof fs.appendFileSync>) => {
    if (estado.si) throw enospc()
    return originales.appendFileSync(...a)
  }) as typeof fs.appendFileSync
  fs.writeSync = ((...a: unknown[]) => {
    if (estado.si) throw enospc()
    return (originales.writeSync as (...x: unknown[]) => number)(...a)
  }) as typeof fs.writeSync
  syncBuiltinESMExports()
  const alFallar = (e: unknown) => estado.excepciones.push(e)
  process.on('uncaughtException', alFallar)
  t.after(() => {
    fs.appendFileSync = originales.appendFileSync
    fs.writeSync = originales.writeSync
    syncBuiltinESMExports()
    process.off('uncaughtException', alFallar)
  })
  return estado
}

test('historial (I3): leído por trozos (líneas partidas entre trozos, otros alfabetos, una línea rota) y, al volver a abrir, la numeración sigue', () => {
  const dir = mkdtempSync(join(tmpdir(), 'historial-'))
  try {
    const sesion = '9a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d'
    const textos = ['ñandú 漢字 🦖', 'x'.repeat(50), 'a', 'Ωμέγα — «comillas» \\ "dobles"', '']
    const h1 = new Historial(dir, { trozo: 7 })
    for (const texto of textos) h1.anadir({ tipo: 'agente.texto', texto, agente: 'ag_0000000000000001', sesion, t: 1 })
    // Un corte a mitad de línea (la aplicación murió escribiendo) al final del fichero.
    fs.appendFileSync(join(dir, `${sesion}.jsonl`), '{"tipo":"agente.texto","texto":"a me')
    const trozos = [1, 2, 7, 64, 1 << 20]
    for (const [i, trozo] of trozos.entries()) {
      // Cada vuelta, otra apertura: lee el último número desde el final y sigue con el siguiente.
      const h = new Historial(dir, { trozo })
      const todo = h.leer(sesion, 1)!
      assert.deepEqual(todo.eventos.map((e) => e.tipo === 'agente.texto' && e.texto), [...textos, ...trozos.slice(0, i).map(() => 'sigue')], `trozo ${trozo}`)
      assert.deepEqual(todo.eventos.map((e) => e.n), Array.from({ length: 5 + i }, (_, k) => k + 1))
      assert.deepEqual(h.leer(sesion, 4)!.eventos.map((e) => e.n).slice(0, 2), [4, 5])
      assert.equal(h.anadir({ tipo: 'agente.texto', texto: 'sigue', agente: 'ag_0000000000000001', sesion, t: 2 }).n, 6 + i, `trozo ${trozo}`)
    }
    assert.deepEqual(new Historial(dir).leer(sesion, 1)!.eventos.map((e) => e.n), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('historial: el permiso más grande que cabe se guarda y se lee entero; un evento que al leer se saltaría no se guarda callando', () => {
  const dir = mkdtempSync(join(tmpdir(), 'historial-'))
  try {
    const de = { agente: 'ag_0000000000000001', sesion: '9a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d', t: 1 }
    // Todo comillas y barras: lo que más crece al guardarlo. Se lee como lo leería otra apertura de la aplicación.
    const e = entradaFiel({ command: '"\\'.repeat(MAX.entradaPermiso / 4 - 10) })
    assert.ok(!e.recortada && Buffer.byteLength(e.texto) > MAX.entradaPermiso - 100)
    const h = new Historial(dir)
    const dicho = [1, 2].map((k) => h.anadir({ ...de, tipo: 'permiso.pedido', peticion: `p${k}`, herramienta: 'Bash', entrada: e.texto, recortada: false }))
    assert.deepEqual(new Historial(dir).leer(de.sesion, 1)!.eventos, dicho)
    // Más grande que una línea que se pueda leer: se dice (como el disco lleno), y los demás siguen ahí.
    assert.throws(() => h.anadir({ ...de, tipo: 'agente.texto', texto: 'x'.repeat(9 * 1024 * 1024) }), NoGuardado)
    const ultimo = h.anadir({ ...de, tipo: 'agente.texto', texto: 'sigo' })
    assert.deepEqual(new Historial(dir).leer(de.sesion, 1)!.eventos, [...dicho, ultimo])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('§3 I3 un historial que está pero no se puede leer da error, no «vacío»: ni se enseña vacío ni se retoma empezando en 1', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.cerrar', { agente }))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'terminado')
  // El fichero sustituido por algo que no se puede leer como fichero (una carpeta).
  const ruta = join(m.datos, 'sesiones', `${sesion}.jsonl`)
  rmSync(ruta)
  mkdirSync(ruta)
  const b = await m.nuevo()
  assert.equal(error(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 })), 'interno')
  assert.equal(error(await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' })), 'interno')
  assert.equal(arranques(m).length, 1)
})

test('§3 I3 tope del historial por sesión: al llegar, el agente se para y lo dice; la sesión se lee, pero no sigue (ni con un mensaje ni al retomar)', async (t) => {
  const m = await montar(t, { topeHistorial: 6000 })
  const { agente, sesion } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'tope', 8000)
  assert.match(e.tipo === 'agente.error' ? e.texto : '', /historial.*tope/)
  await m.hasta((x) => x.tipo === 'agente.estado' && x.estado === 'espera_mensaje' && x.motivo !== null, 8000)
  assert.deepEqual(m.lz.pids(), [])
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'tope')
  dato(await m.pedir('agente.cerrar', { agente }))
  assert.equal(error(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })), 'tope')
  const h = dato<{ eventos: Evento[] }>(await m.pedir('sesion.historial', { sesion, desde: 1 })).eventos
  assert.ok(h.length > 10)
  assert.ok(readFileSync(join(m.datos, 'sesiones', `${sesion}.jsonl`)).length < 6000 + 4000, 'se para cerca del tope')
  assert.equal(arranques(m).length, 1)
})

test('§3 I2 si no se puede guardar el historial al lanzar (disco lleno), no arranca: error, nada vivo, el agente no recibe el encargo', async (t) => {
  const m = await montar(t)
  const lleno = discoLleno(t)
  // La ficha y el registro caben; el historial ya no (la primera línea es lo que se manda).
  const append = fs.appendFileSync
  fs.appendFileSync = ((...a: Parameters<typeof fs.appendFileSync>) => {
    if (String(a[0]).endsWith('.jsonl')) throw Object.assign(new Error('ENOSPC: no space left on device, write'), { code: 'ENOSPC' })
    return append(...a)
  }) as typeof fs.appendFileSync
  syncBuiltinESMExports()
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola [pega:tarda 20000]' })
  assert.equal(error(r), 'interno')
  assert.match((r as { error: { texto: string } }).error.texto, /historial|disco/)
  // Ningún proceso con la configuración de esta prueba (el `claude` de pega y lo que arranque) sigue vivo.
  const deEstaPrueba = () => readdirSync('/proc').filter((p) => /^\d+$/.test(p) && Number(p) !== process.pid && cmdline(Number(p)).includes(m.raiz)).map(Number)
  assert.deepEqual(await hastaQueNoQuede(deEstaPrueba(), 3000), [])
  assert.deepEqual(m.lz.pids(), [])
  assert.equal(m.pega().some((x) => x.que === 'mensaje'), false, 'no recibió el encargo')
  assert.deepEqual(m.lz.registro.leer().entradas, [])
  assert.deepEqual(m.eventos, [], 'nada llega a la página de un agente que no existe')
  assert.deepEqual(lleno.excepciones, [])
})

test('§3 I2 si el disco se llena con un agente trabajando: todo llega a la página, se dice una vez (historial y cuenta), se para (H3), ninguna excepción sin capturar, y al haber sitio sigue guardando sin repetir números', async (t) => {
  const m = await montar(t)
  const lleno = discoLleno(t)
  const { agente, sesion } = await lanzar(m, 'Cuenta [pega:tarda 1500]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  lleno.si = true
  await m.hasta(fin(agente))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  lleno.si = false
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Otra' }))
  await m.hasta(fin(agente, 2))
  dato(await m.pedir('agente.cerrar', { agente }))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'terminado')
  assert.deepEqual(lleno.excepciones, [])
  const avisos = m.eventos.filter((e) => e.tipo === 'agente.error' && e.codigo === 'disco')
  assert.equal(avisos.length, 2, 'se dice una vez el historial y una la cuenta')
  assert.match(avisos[0]!.tipo === 'agente.error' ? avisos[0]!.texto : '', /historial.*no se guarda/)
  assert.match(avisos[1]!.tipo === 'agente.error' ? avisos[1]!.texto : '', /cuenta de gasto.*se para/)
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && /cuenta de gasto/.test(e.motivo ?? '')))
  const n = m.eventos.map((e) => e.n)
  assert.deepEqual(n, [...n].sort((x, y) => x - y), 'en orden')
  assert.equal(new Set(n).size, n.length, 'ningún número repetido')
  // Lo guardado: lo de antes de llenarse y lo de después, sin líneas pegadas entre sí.
  const h = dato<{ eventos: Evento[] }>(await m.pedir('sesion.historial', { sesion, desde: 1 })).eventos
  assert.ok(h.some((e) => e.tipo === 'persona.mensaje' && e.texto === 'Otra'))
  assert.ok(h.some((e) => e.tipo === 'agente.estado' && e.estado === 'terminado'))
  for (const l of readFileSync(join(m.datos, 'sesiones', `${sesion}.jsonl`), 'utf8').split('\n').filter((x) => x !== '')) {
    try { JSON.parse(l) } catch { assert.fail(`línea rota en el historial: ${l.slice(0, 80)}`) }
  }
})

test('§2.5 H2 si no se puede apuntar en la ficha el presupuesto del proceso (disco lleno), no se arranca: error, ningún proceso, ningún evento y no queda sesión', async (t) => {
  const m = await montar(t)
  // La ficha se crea al lanzar; la siguiente escritura (la del presupuesto, antes de arrancar `claude`) ya no cabe.
  const abrir = fs.openSync
  let fichas = 0
  fs.openSync = ((...a: Parameters<typeof fs.openSync>) => {
    if (/[/\\]sesiones[/\\][^/\\]+\.json\.\d+\.parcial$/.test(String(a[0])) && ++fichas >= 2) throw Object.assign(new Error('ENOSPC: no space left on device, open'), { code: 'ENOSPC' })
    return abrir(...a)
  }) as typeof fs.openSync
  syncBuiltinESMExports()
  t.after(() => {
    fs.openSync = abrir
    syncBuiltinESMExports()
  })
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola [pega:tarda 20000]' })
  assert.equal(error(r), 'interno')
  assert.match((r as { error: { texto: string } }).error.texto, /cuenta de gasto/)
  assert.equal(arranques(m).length, 0, 'no arrancó nada')
  assert.deepEqual(m.eventos, [])
  assert.deepEqual(dato<{ sesiones: unknown[] }>(await m.pedir('agentes.listar')).sesiones, [])
})

test('§2.5 H3 si la cuenta de gasto no se puede guardar (disco lleno), el agente se para en ≤ 1 s y lo dice: ninguna llamada más; al volver a abrir con sitio, la cuenta no es menor que lo gastado', async (t) => {
  const m = await montar(t)
  const lleno = discoLleno(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 5, vueltas: 200 } })
  const f1 = await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Muchas [pega:coste 0.01] [pega:llamadas 150]' }))
  lleno.si = true
  const t0 = Date.now()
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'disco' && /cuenta de gasto/.test(e.texto))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.n > f1.n && e.motivo !== null)
  const reg = m.pega()
  const senal = reg.find((r) => r.que === 'senal')
  assert.ok(senal, 'se le interrumpe')
  // Se para en el primer fallo del disco, no al acabar la respuesta (que serían 150 llamadas, ≥ 1,5 s).
  assert.ok((senal.t as number) - t0 <= 1000, `la interrupción llega ${(senal.t as number) - t0} ms después de llenarse el disco`)
  assert.equal(reg.slice(reg.indexOf(senal)).filter((r) => r.que === 'llamada').length, 0, 'ninguna llamada después de pararlo')
  assert.ok(llamadasApi(m).length - 1 < 150, `hizo ${llamadasApi(m).length - 1} de 150 llamadas`)
  assert.deepEqual(lleno.excepciones, [])
  // La aplicación muere aquí, sin haber podido guardar nada más; con sitio, se vuelve a abrir.
  lleno.si = false
  const b = await m.nuevo()
  const s = dato<{ sesiones: { sesion: string; coste_estimado_usd: number }[] }>(await b.pedir({ id: 'l', tipo: 'agentes.listar' })).sesiones.find((x) => x.sesion === sesion)!
  assert.ok(s.coste_estimado_usd >= gastoReal(m) - 1e-9, `apunta ${s.coste_estimado_usd}; la API vio ${gastoReal(m)}`)
})

/** El pid y todos sus descendientes vivos (por el ppid de `/proc/<pid>/stat`). */
function arbolDe(pid: number): number[] {
  const hijos = new Map<number, number[]>()
  for (const n of readdirSync('/proc')) {
    if (!/^\d+$/.test(n)) continue
    try {
      const s = readFileSync(`/proc/${n}/stat`, 'utf8')
      const ppid = Number(s.slice(s.lastIndexOf(')') + 2).split(' ')[1])
      hijos.set(ppid, [...(hijos.get(ppid) ?? []), Number(n)])
    } catch {
      // ya no está
    }
  }
  const r = [pid]
  for (let i = 0; i < r.length; i++) r.push(...(hijos.get(r[i]!) ?? []))
  return r.filter(vivo)
}
const cmdline = (pid: number) => { try { return readFileSync(`/proc/${pid}/cmdline`, 'utf8').split('\0').join(' ') } catch { return '' } }
async function hastaQueNoQuede(pids: number[], ms: number): Promise<number[]> {
  const t0 = Date.now()
  while (pids.some(vivo) && Date.now() - t0 < ms) await dormir(25)
  return pids.filter(vivo)
}

/**
 * La aplicación «muere» sin cerrar (SIGKILL) con un agente a medias: un lanzador en otro proceso. Devuelve el árbol de
 * procesos del agente justo antes de matarla, ya con su relevo dentro, y la orden de cada uno leída antes de matarla
 * (después, el relevo ya puede haberse ido).
 */
async function aplicacionQueMuere(t: TestContext, m: Montaje, datos: string, encargo: string, extra: Extra = {}): Promise<{ agente: string; sesion: string; pid: number; arbol: number[]; ordenes: string[] }> {
  const r = await aplicacionAparte(t, m, datos, encargo, extra)
  r.aparte.kill('SIGKILL')
  await new Promise((ok) => r.aparte.once('exit', ok))
  return r
}
interface Extra { topes?: unknown; mensajes?: string[]; enReposo?: boolean; sola?: boolean }
async function aplicacionAparte(t: TestContext, m: Montaje, datos: string, encargo: string, extra: Extra) {
  const aparte = spawn(process.execPath, [APARTE, JSON.stringify({ datos, home: m.home, claude: m.bin, relevo: m.relevo, aparte: DISCO, temporal: m.temporal, talos: m.talos.orden, proyecto: m.proyecto, estado: m.estado, perfil: PERFIL, encargo, latidoMs: 100, ...extra })], { stdio: ['ignore', 'pipe', 'inherit'] })
  const estados: { estado: string; motivo: string | null }[] = []
  m.apartes.push({ aparte, datos })
  const linea = await new Promise<string>((ok, mal) => {
    let b = ''
    aparte.stdout!.on('data', (d: Buffer) => {
      b += d.toString()
      for (let i = b.indexOf('\n'); i >= 0; i = b.indexOf('\n')) {
        const l = b.slice(0, i)
        b = b.slice(i + 1)
        if (l.startsWith('{"estado"')) estados.push(JSON.parse(l) as (typeof estados)[number])
        else ok(l)
      }
    })
    aparte.on('exit', () => mal(new Error('el lanzador aparte salió antes de tiempo')))
    setTimeout(() => mal(new Error('el lanzador aparte no llega a donde se le pide')), 20_000).unref()
  })
  const dicho = JSON.parse(linea) as { agente: string; sesion: string; pid: number }
  let arbol = arbolDe(dicho.pid)
  let ordenes = arbol.map(cmdline)
  for (let i = 0; i < 250 && !ordenes.some((c) => c.includes('relevo')); i++) {
    await dormir(20)
    arbol = arbolDe(dicho.pid)
    ordenes = arbol.map(cmdline)
  }
  t.after(() => { for (const p of arbol) try { process.kill(p, 'SIGKILL') } catch { /* ya no está */ } })
  return { ...dicho, arbol, ordenes, aparte, estados }
}

test('§3 B2 si la aplicación muere (SIGKILL) con un permiso sin contestar: nada se aprueba y en ≤ 3 s no queda ningún proceso del agente', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  // Tras el «no», el agente de pega seguiría 20 s escribiendo, sin nadie que le lea: el peor huérfano.
  const { arbol, ordenes } = await aplicacionQueMuere(t, m, datos, '[pega:permiso Write huerfano.txt] [pega:tarda 20000]')
  assert.ok(arbol.length >= 2 && ordenes.some((c) => c.includes('relevo')), `el árbol tiene el agente y su relevo: ${arbol}`)
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [], 'quedan procesos del agente')
  assert.equal(existsSync(join(m.proyecto, 'huerfano.txt')), false)
  assert.ok(!m.pega().some((r) => r.que === 'permiso_contestado' && (r as { d?: { behavior?: string } }).d?.behavior === 'allow'), 'nada se aprobó')
})

test('§3 B2 si la aplicación muere (SIGKILL) a mitad de respuesta: en ≤ 3 s no queda ningún proceso; al reabrir sale como muerto, sin saltos en la numeración, y su gasto se apunta como el resto de su tope', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { sesion, arbol, ordenes } = await aplicacionQueMuere(t, m, datos, 'Cuenta [pega:tarda 20000]')
  assert.ok(ordenes.some((c) => c.includes('relevo')), `el árbol tiene el agente y su relevo: ${arbol}`)
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [], 'quedan procesos del agente')
  const b = await m.nuevo(datos)
  assert.deepEqual(b.registro.leer().entradas, [])
  const h = dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 }))
  const ultimo = h.eventos.at(-1)!
  assert.ok(ultimo.tipo === 'agente.estado' && ultimo.estado === 'muerto', JSON.stringify(ultimo))
  assert.deepEqual(h.eventos.map((e) => e.n), h.eventos.map((_, i) => i + 1))
  assert.ok(h.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto' && /no se sabe/.test(e.texto)))
  // Su único proceso tenía el tope entero (5 USD) y no dijo lo que gastó: se cuenta entero, y no se retoma.
  assert.equal(error(await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' })), 'tope')
  assert.equal(arranques(m).length, 1)
})

test('§2.5 H2 si la aplicación muere a mitad de una respuesta, al volver a abrirla lo que no se supo se apunta como el resto de su tope: con tope 1 no se retoma, la cuenta no es menor que lo gastado y la API no vio más de 1 USD y una llamada', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { sesion, arbol } = await aplicacionQueMuere(t, m, datos, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1 }, mensajes: ['Dos [pega:coste 0.3]', 'Tres [pega:coste 0.3]', 'Larga [pega:coste 0.3] [pega:tarda 20000]'] })
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [], 'quedan procesos del agente')
  const b = await m.nuevo(datos)
  const s = dato<{ sesiones: { sesion: string; coste_estimado_usd: number }[] }>(await b.pedir({ id: 'l', tipo: 'agentes.listar' })).sesiones.find((x) => x.sesion === sesion)!
  // Tres acabadas (0,9) y una que no dijo su gasto: su proceso podía llegar a 1 USD, más una llamada (0,3).
  assert.ok(Math.abs(s.coste_estimado_usd - 1.3) < 1e-9, String(s.coste_estimado_usd))
  assert.ok(s.coste_estimado_usd >= gastoReal(m), `apunta ${s.coste_estimado_usd}; la API vio ${gastoReal(m)}`)
  assert.ok(gastoReal(m) <= 1 + 0.3 + 1e-9, `la API vio ${gastoReal(m)}`)
  const r = await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' })
  assert.equal(error(r), 'tope')
  assert.match((r as { error: { texto: string } }).error.texto, /lo que no se supo/)
  const h = dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 })).eventos
  assert.ok(h.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto' && /no se sabe/.test(e.texto)), 'la ventana ve que esa parte no se sabe')
  assert.equal(arranques(m).length, 1, 'no se rearrancó nada')
})

test('§2.5 H2 si la aplicación muere con el agente en reposo no hay respuesta sin cifra: al volver se retoma, la numeración sigue y la cuenta no baja de lo que vio la API', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { sesion, arbol } = await aplicacionQueMuere(t, m, datos, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 5 }, mensajes: ['Dos [pega:coste 0.3]'], enReposo: true })
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [], 'quedan procesos del agente')
  const b = await m.nuevo(datos)
  const ultimo = dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 })).eventos.at(-1)!
  const ev: Evento[] = []
  b.alEvento((e) => ev.push(e))
  const r = dato<{ agente: string }>(await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' }))
  dato(await b.pedir({ id: 'm', tipo: 'agente.mensaje', agente: r.agente, texto: 'Tres [pega:coste 0.3]' }))
  await hastaEn(ev, (e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(ev.every((e) => e.n > ultimo.n), 'la numeración sigue')
  assert.equal(presupuestoDe(arranques(m).at(-1)!.argv), '4.4', 'lo que queda: 5 − 0,6')
  assert.ok(!ev.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto'), 'nada que no se sepa')
  const coste = dato<{ sesiones: { coste_estimado_usd: number }[] }>(await b.pedir({ id: 'l', tipo: 'agentes.listar' })).sesiones[0]!.coste_estimado_usd
  // Si `claude` llegó a guardar su gasto antes de morir, esta respuesta cuenta también lo del proceso muerto (0,6):
  // no se sabe si lo guardó, así que se apunta como el resto de su tope.
  assert.ok(coste >= gastoReal(m) - 1e-9 && coste <= gastoReal(m) + 0.6 + 1e-9, `apunta ${coste}; la API vio ${gastoReal(m)}`)
})

test('§6 I7 sin el programa de TALOS no se lanza: sin_talos, no arranca nada y no queda sesión; ni se rearranca uno parado', async (t) => {
  const m = await montar(t, { talos: null })
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })
  assert.equal(error(r), 'sin_talos')
  assert.match((r as { error: { texto: string } }).error.texto, /TALOS/)
  assert.equal(arranques(m).length, 0)
  assert.deepEqual(dato<{ sesiones: unknown[] }>(await m.pedir('agentes.listar')).sesiones, [])
  // Con TALOS se lanza; si después desaparece, el mensaje que rearrancaría el proceso recibe sin_talos.
  m.talos.orden = TALOS
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.parar', { agente }))
  await m.hasta(fin(agente))
  for (let i = 0; i < 200 && m.lz.pids().length > 0; i++) await dormir(20)
  assert.deepEqual(m.lz.pids(), [])
  m.talos.orden = null
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'sin_talos')
  assert.equal(arranques(m).length, 1)
})

test('§6 I7 un programa de TALOS que no arranca (failed al iniciar): el agente se para, lo dice y no hace nada', async (t) => {
  const m = await montar(t, { talos: { orden: '/bin/false', args: [], env: {} } })
  const { agente } = await lanzar(m, '[pega:permiso Write hecho.txt] [pega:tarda 20000]')
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'sin_talos', 5000)
  assert.equal(e.agente, agente)
  await m.hasta((x) => x.tipo === 'agente.estado' && x.estado === 'muerto', 5000)
  assert.deepEqual(m.lz.pids(), [])
  assert.equal(existsSync(join(m.proyecto, 'hecho.txt')), false)
  assert.ok(!m.eventos.some((x) => x.tipo === 'permiso.pedido'), 'no llegó a pedir permiso')
})

test('§6 I7 si el programa de TALOS muere a mitad, el agente se para y lo dice', async (t) => {
  const m = await montar(t, { talos: { ...TALOS, env: { TALOS_PEGA_MUERE_MS: '800' } } })
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  const ini = await m.hasta((x) => x.tipo === 'agente.inicio')
  assert.ok(ini.tipo === 'agente.inicio' && ini.mcp.some((s) => s.nombre === 'talos' && s.estado === 'connected'))
  const arbol = arbolDe(m.lz.pids()[0]!)
  assert.ok(arbol.some((p) => cmdline(p).includes('talos-mcp-pega')), `TALOS en el árbol: ${arbol.map(cmdline)}`)
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'sin_talos', 5000)
  assert.equal(e.agente, agente)
  await m.hasta((x) => x.tipo === 'agente.estado' && x.estado === 'muerto', 5000)
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
})

test('§3 B2 si muere el relevo de un agente, el lanzador para al agente y lo dice (sin relevo nadie vigila)', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  const arbol = arbolDe(m.lz.pids()[0]!)
  const relevo = arbol.find((p) => cmdline(p).includes('relevo'))
  assert.ok(relevo, `sin relevo en el árbol ${arbol}`)
  process.kill(relevo, 'SIGKILL')
  const e = await m.hasta((x) => x.tipo === 'agente.error' && x.codigo === 'relevo', 5000)
  assert.equal(e.agente, agente)
  await m.hasta((x) => x.tipo === 'agente.estado' && x.estado === 'muerto', 5000)
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
})

test('§3 B2 una vigilancia con una ficha que no es de ningún agente se cierra (así su relevo para a su agente); la de un agente vivo sigue abierta', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Espera [pega:tarda 20000]')
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial')
  const env = (JSON.parse(readFileSync(join(m.datos, 'agentes', agente, 'mcp.json'), 'utf8')) as { mcpServers: Record<string, { env: Record<string, string> }> }).mcpServers.talos_permisos!.env
  const cerrada = (ficha: string) => new Promise<boolean>((ok) => {
    const s = connect(env.TALOS_RELEVO_SOCKET!)
    s.on('connect', () => s.write(`${JSON.stringify({ ficha, vigilar: true })}\n`))
    s.on('error', () => undefined)
    s.on('close', () => ok(true))
    setTimeout(() => { ok(false); s.destroy() }, 1500)
  })
  const [ajena, suya] = await Promise.all([cerrada('f'.repeat(64)), cerrada(env.TALOS_RELEVO_FICHA!)])
  assert.equal(ajena, true, 'la vigilancia de nadie conocido se cierra')
  assert.equal(suya, false, 'la del agente sigue abierta')
  assert.equal(m.lz.pids().length, 1, 'el agente sigue')
})

test('§3 al arrancar: un agente apuntado en el registro que sigue vivo (pid y hora casan) se mata y su sesión sale como muerto', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.cerrar', { agente }))
  // Un huérfano que su relevo no pudo parar: un proceso vivo apuntado con la ficha de una sesión a medias.
  const huerfano = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { detached: true, stdio: 'ignore' })
  t.after(() => { try { process.kill(huerfano.pid!, 'SIGKILL') } catch { /* ya no está */ } })
  await dormir(100)
  const otra = '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f'
  const ficha = JSON.parse(readFileSync(join(m.datos, 'sesiones', `${sesion}.json`), 'utf8')) as Record<string, unknown>
  writeFileSync(join(m.datos, 'sesiones', `${otra}.json`), JSON.stringify({ ...ficha, sesion: otra, agente: 'ag_00000000000000aa', estado: 'trabajando' }))
  m.lz.registro.poner({ agente: 'ag_00000000000000aa', sesion: otra, pid: huerfano.pid!, inicio: leerInicioProceso(huerfano.pid!)!, carpeta: m.proyecto, cuenta: 'suscripcion', creado: Date.now() })
  await m.lz.cerrarTodo()
  const b = await m.nuevo()
  assert.equal(vivo(huerfano.pid!), false, 'el huérfano apuntado ya no vive')
  const h = dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion: otra, desde: 1 }))
  assert.ok(h.eventos.at(-1)?.tipo === 'agente.estado' && (h.eventos.at(-1) as { estado: string }).estado === 'muerto')
})

test('relevo: si el lanzador corta una petición sin contestar dice «no»; si se cae su vigilancia, mata a su grupo entero (también lo que no muere solo con su jefe) y a nadie más', async (t) => {
  const raiz = mkdtempSync(join(tmpdir(), 'relevo-'))
  const sock = join(raiz, 's.sock')
  const vigias: import('node:net').Socket[] = []
  const servidor = createServer((s) => {
    let b = ''
    s.on('data', (d) => {
      b += d.toString()
      if (!b.includes('\n')) return
      const m = JSON.parse(b.split('\n')[0]!) as { vigilar?: boolean }
      if (m.vigilar) vigias.push(s)
      else s.destroy()
    })
    s.on('error', () => undefined)
  })
  await new Promise<void>((ok) => servidor.listen(sock, ok))
  // El relevo bajo un jefe de grupo propio (como Claude Code bajo el lanzador), con un nieto en el grupo que no muere
  // con su jefe (como un servidor MCP o una orden que siguen solos), y un vecino fuera del grupo.
  const jefe = spawn(process.execPath, ['-e', `const cp = require('node:child_process'); cp.spawn(process.execPath, [${JSON.stringify(RELEVO)}], { stdio: 'inherit' }); cp.spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' }); setInterval(() => {}, 1000)`],
    { detached: true, stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, TALOS_RELEVO_SOCKET: sock, TALOS_RELEVO_FICHA: 'f'.repeat(64) } })
  const vecino = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' })
  let arbol: number[] = []
  t.after(() => {
    for (const p of [jefe.pid!, vecino.pid!, ...arbol]) try { process.kill(p, 'SIGKILL') } catch { /* ya no está */ }
    servidor.close()
    rmSync(raiz, { recursive: true, force: true })
  })
  let salida = ''
  jefe.stdout!.on('data', (d) => { salida += d.toString() })
  for (let i = 0; i < 200 && vigias.length === 0; i++) await dormir(20)
  assert.equal(vigias.length, 1, 'el relevo abre su vigilancia al arrancar')
  jefe.stdin!.write(`${JSON.stringify({ jsonrpc: '2.0', id: 7, method: 'tools/call', params: { name: 'pedir', arguments: { tool_name: 'Write', input: {} } } })}\n`)
  for (let i = 0; i < 200 && !salida.includes('"id":7'); i++) await dormir(20)
  const r = JSON.parse(salida.split('\n').find((l) => l.includes('"id":7'))!) as { result: { content: { text: string }[] } }
  assert.equal(JSON.parse(r.result.content[0]!.text).behavior, 'deny')
  arbol = arbolDe(jefe.pid!)
  assert.equal(arbol.length, 3, 'jefe, relevo y nieto')
  vigias[0]!.destroy()
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [], 'el grupo del relevo sigue vivo')
  assert.equal(vivo(vecino.pid!), true, 'un proceso fuera del grupo no se toca')
  assert.equal(vivo(process.pid), true)
})

test('§3 otra ventana viva con la misma carpeta de datos: esta no lanza ni mata sus agentes', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const [pid] = m.lz.pids()
  // Un proceso vivo que no es este hace de «otra ventana».
  const otra = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' })
  t.after(() => otra.kill('SIGKILL'))
  await dormir(100)
  writeFileSync(join(m.datos, 'lanzador.cerrojo'), JSON.stringify({ pid: otra.pid, inicio: leerInicioProceso(otra.pid!) }))
  const b = await m.nuevo()
  assert.ok(vivo(pid!), 'no mató el agente de la otra ventana')
  assert.equal(error(await b.pedir({ id: 'x', tipo: 'agente.lanzar', cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })), 'ocupado')
})

test('§3 menor M1: cuando la otra ventana ya no está (cerrada o muerta sin quitar su cerrojo), esta toma los agentes sin reiniciarse', async (t) => {
  const m = await montar(t)
  await m.lz.cerrarTodo()
  for (const quitaElCerrojo of [true, false]) {
    const otra = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' })
    t.after(() => otra.kill('SIGKILL'))
    await dormir(100)
    writeFileSync(join(m.datos, 'lanzador.cerrojo'), JSON.stringify({ pid: otra.pid, inicio: leerInicioProceso(otra.pid!) }))
    const b = await m.nuevo()
    assert.equal(error(await b.pedir({ id: 'x', tipo: 'agente.lanzar', cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })), 'ocupado')
    otra.kill('SIGKILL')
    await new Promise((r) => otra.once('exit', r))
    if (quitaElCerrojo) rmSync(join(m.datos, 'lanzador.cerrojo'))
    const ev: Evento[] = []
    b.alEvento((e) => ev.push(e))
    const r = dato<{ agente: string }>(await b.pedir({ id: 'y', tipo: 'agente.lanzar', cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' }))
    for (let i = 0; i < 400 && !ev.some((e) => e.agente === r.agente && e.tipo === 'agente.fin_respuesta'); i++) await dormir(20)
    assert.ok(ev.some((e) => e.agente === r.agente && e.tipo === 'agente.fin_respuesta'), `quitaElCerrojo=${quitaElCerrojo}: el agente trabaja (relevo incluido)`)
    assert.equal(JSON.parse(readFileSync(join(m.datos, 'lanzador.cerrojo'), 'utf8')).pid, process.pid)
    await b.cerrarTodo()
  }
})

test('§2.5 tope de agentes a la vez: dos peticiones a la vez con tope 1 → una sola arranca', async (t) => {
  const m = await montar(t, { aLaVez: 1 })
  const [a, b] = await Promise.all([m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'uno' }), m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'dos' })])
  assert.deepEqual([a.ok, b.ok].sort(), [false, true])
  assert.equal(error(a.ok ? b : a), 'tope')
  assert.equal(m.lz.pids().length, 1)
})

test('§2.5 I9 tope de agentes a la vez también al rearrancar con un mensaje: el agente parado no vuelve a arrancar si ya hay tantos trabajando', async (t) => {
  const m = await montar(t, { aLaVez: 1 })
  const a = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.agente === a.agente && e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.parar', { agente: a.agente }))
  await m.hasta(fin(a.agente))
  for (let i = 0; i < 200 && m.lz.pids().length > 0; i++) await dormir(20)
  const b = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  await m.hasta((e) => e.agente === b.agente && e.tipo === 'agente.texto_parcial')
  assert.equal(error(await m.pedir('agente.mensaje', { agente: a.agente, texto: 'Sigue' })), 'tope')
  assert.equal(arranques(m).length, 2, 'no arranca un tercer proceso')
  assert.equal(m.lz.pids().length, 1)
})

test('D-160 dos por proyecto como mucho: el tercero no arranca y se dice quiénes están y qué hacer, aunque ajustes.json pida más; al cerrar uno, cabe', async (t) => {
  const m = await montar(t, { aLaVez: 8 })
  const a = await lanzar(m, 'Hola')
  const b = await lanzar(m, 'Cuenta [pega:tarda 20000]', { perfil: { ...PERFIL, nombre: 'Revisor' } })
  // El primero ya acabó su respuesta: espera, pero sigue en marcha y cuenta.
  await m.hasta(fin(a.agente))
  await m.hasta((e) => e.agente === b.agente && e.tipo === 'agente.texto_parcial') // los dos han arrancado ya: se pueden contar
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'tres', preparar: true })
  assert.equal(error(r), 'tope')
  const { texto } = (r as { error: { texto: string } }).error
  assert.match(texto, /dos agentes en marcha \(«Diseñadora» y «Revisor»\), que es lo más que admite un proyecto.*cierra uno.*se puede retomar/)
  assert.equal(arranques(m).length, 2)
  assert.deepEqual(readdirSync(m.proyecto).filter((n) => n === 'PROYECTO.md'), [], 'si no se va a lanzar, no se prepara nada')
  dato(await m.pedir('agente.cerrar', { agente: a.agente }))
  await lanzar(m, 'tres')
  assert.equal(m.lz.pids().length, 2)
})

test('cerrar la aplicación: se sabe qué agentes están a medias, por su nombre; el que solo espera, no', async (t) => {
  const m = await montar(t)
  const a = await lanzar(m, 'Cuenta [pega:tarda 20000]')
  assert.deepEqual(m.lz.ocupados(), ['Diseñadora'], 'recién lanzado también')
  await m.hasta((e) => e.agente === a.agente && e.tipo === 'agente.texto_parcial')
  const b = await lanzar(m, 'Hola', { perfil: { ...PERFIL, nombre: 'Revisor' } })
  await m.hasta(fin(b.agente))
  await m.hasta((e) => e.agente === b.agente && e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  assert.deepEqual(m.lz.ocupados(), ['Diseñadora'])
  assert.equal(m.lz.trabajando(), 1)
})

test('§4 un encargo nuevo (`preparar`) deja la habilidad y la plantilla en el proyecto antes de arrancar, y lo cuenta; sin pedirlo, nada', async (t) => {
  const m = await montar(t, { habilidad: HABILIDAD })
  const sin = await lanzar(m, 'Hola')
  await m.hasta(fin(sin.agente))
  assert.equal(existsSync(join(m.proyecto, 'PROYECTO.md')), false)
  writeFileSync(join(m.proyecto, 'PROYECTO.md'), 'mío')
  const { agente } = await lanzar(m, 'Haz una caja', { preparar: true })
  const aviso = await m.hasta((e) => e.agente === agente && e.tipo === 'agente.error')
  assert.ok(aviso.tipo === 'agente.error' && aviso.codigo === 'aviso' && /Se ha puesto en el proyecto: «\.claude\/skills\/talos», «etapas\/»\. Ya estaba, y no se ha tocado: «PROYECTO\.md»/.test(aviso.texto), JSON.stringify(aviso))
  await m.hasta(fin(agente))
  assert.equal(readFileSync(join(m.proyecto, 'PROYECTO.md'), 'utf8'), 'mío')
  assert.ok(existsSync(join(m.proyecto, '.claude', 'skills', 'talos', 'SKILL.md')))
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', preparar: 'si' })), 'mensaje_no_valido')
})

test('el agente tiene `talos` en su PATH y la carpeta de estado, que se crea si no estaba', async (t) => {
  const m = await montar(t)
  m.abierto.estado = join(m.raiz, 'nueva', 'estado')
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const { env, argv, path } = arranques(m)[0]!
  assert.ok(path.startsWith('/carpeta/de/talos:'))
  assert.equal(env.TALOS_ESTADO, m.abierto.estado)
  assert.equal(env.TALOS_EJECUTORES, '/ejecutores.json')
  assert.equal(argv[argv.indexOf('--add-dir') + 1], m.abierto.estado)
  assert.equal(fs.statSync(m.abierto.estado).mode & 0o777, 0o700)
})

test('D-161 la carpeta de estado no se escribe: Write se niega solo (también por un enlace, roto o no, y con Write recordado); una orden que la nombra pregunta siempre', async (t) => {
  const m = await montar(t, { entradas: {
    rota: { tool: 'Write', input: { file_path: 'atajo-roto', content: 'x' } },
    orden: { tool: 'Bash', input: { command: `touch ${'$'}TALOS_ESTADO/recibo.json` } },
    normal: { tool: 'Bash', input: { command: 'ls' } },
  } })
  symlinkSync(m.estado, join(m.proyecto, 'atajo'))
  symlinkSync(join(m.estado, 'roto.json'), join(m.proyecto, 'atajo-roto'))
  const { agente } = await lanzar(m, '[pega:permiso Write a.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si', recordar_en_sesion: true }))
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: `[pega:fuera ${join(m.estado, 'a.json')}] [pega:fuera ${join(m.proyecto, 'atajo', 'b.json')}] [pega:pide rota]` }))
  await m.hasta(fin(agente, 2))
  assert.deepEqual(readdirSync(m.estado), [])
  assert.equal(m.eventos.filter((e) => e.tipo === 'permiso.pedido').length, 1, 'se niega sin preguntar')
  // La terminal: recordada vale para `ls`, no para lo que nombra la carpeta de estado.
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:pide normal]' }))
  const b = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.herramienta === 'Bash')
  dato(await m.pedir('permiso.responder', { peticion: peticion(b), decision: 'si', recordar_en_sesion: true }))
  await m.hasta(fin(agente, 3))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:pide normal] [pega:pide orden]' }))
  const o = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.entrada.includes('TALOS_ESTADO'))
  assert.equal(m.eventos.filter((e) => e.tipo === 'permiso.pedido' && e.herramienta === 'Bash').length, 2)
  dato(await m.pedir('permiso.responder', { peticion: peticion(o), decision: 'no' }))
  await m.hasta(fin(agente, 4))
})

test('lo que falta se dice antes de escribir: TALOS sin preparar (con lo que él dice) o sin socat; y no se lanza ni se prepara nada', async (t) => {
  const guion = join(mkdtempSync(join(tmpdir(), 'mcp-')), 'talos-mcp')
  t.after(() => rmSync(join(guion, '..'), { recursive: true, force: true }))
  writeFileSync(guion, `#!/bin/sh\necho '{"formato":"talos-estado/1","mensaje":"TALOS aún no está preparado en este equipo: ejecuta «talos preparar»"}' >&2\nexit 3\n`)
  chmodSync(guion, 0o755)
  const m = await montar(t, { talos: { orden: guion, args: [], env: {} } })
  const estado = async () => dato<{ sesion: boolean; falta?: { codigo: string; texto: string } }>(await m.pedir('cuenta.estado', { cuenta: 'suscripcion' }))
  const e = await estado()
  assert.equal(e.sesion, true)
  assert.equal(e.falta?.codigo, 'sin_talos')
  assert.match(e.falta!.texto, /no está preparado en este equipo: ejecuta «talos preparar»/)
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', preparar: true })
  assert.equal(error(r), 'sin_talos')
  assert.deepEqual(readdirSync(m.proyecto), [])
  m.talos.orden = TALOS
  assert.equal((await estado()).falta, undefined, 'arreglado con la aplicación abierta')
  const s = await montar(t, { socat: false })
  assert.match(dato<{ falta: { texto: string } }>(await s.pedir('cuenta.estado', { cuenta: 'suscripcion' })).falta.texto, /socat.*sudo apt install/)
})

test('§2.2 I9 el modelo no puede ser una opción de Claude Code ni llevar espacios: no se lanza nada', async (t) => {
  const m = await montar(t)
  for (const modelo of ['-p', '--dangerously-skip-permissions', 'opus --permission-mode bypassPermissions', 'opus x', ' opus', 'opus\n']) {
    assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', modelo })), 'mensaje_no_valido', JSON.stringify(modelo))
  }
  assert.equal(arranques(m).length, 0)
  const { agente } = await lanzar(m, 'Hola', { modelo: 'claude-opus-5-5' })
  await m.hasta(fin(agente))
  const argv = arranques(m)[0]!.argv
  assert.equal(argv[argv.indexOf('--model') + 1], 'claude-opus-5-5')
})

test('§2.5 tope de tamaño y fotos: más de 200 KiB de texto o una foto que no es imagen → no se lanza', async (t) => {
  const m = await montar(t)
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x'.repeat(200 * 1024 + 1) })), 'tope')
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', fotos: [{ tipo: 'image/png', datos: new TextEncoder().encode('<svg onload=1>') }] })), 'mensaje_no_valido')
  assert.equal(arranques(m).length, 0)
  const { agente } = await lanzar(m, 'Mira', { fotos: [{ tipo: 'image/png', datos: PNG }] })
  await m.hasta(fin(agente))
  assert.deepEqual(m.pega().find((x) => x.que === 'mensaje')?.imagenes, ['image/png'])
})

/** Los bloques del mensaje que recibió `claude`, por el texto que lleva. */
type Bloque = { texto?: string; imagen?: string; huella?: string }
const recibido = (m: Montaje, texto: string) => m.pega().find((x) => x.que === 'mensaje' && String(x.texto).includes(texto))?.bloques as Bloque[] | undefined
const huella = (b: Uint8Array) => createHash('sha256').update(b).digest('hex')
/** Tres imágenes distintas (los primeros bytes mandan), para que una cambiada de sitio se vea. */
const FOTOS = [
  { tipo: 'image/png', datos: Uint8Array.from([...PNG, 1]), comentario: 'La curva de arriba' },
  { tipo: 'image/jpeg', datos: Uint8Array.from([0xff, 0xd8, 0xff, 0xe0, 2]), comentario: '' },
  { tipo: 'image/png', datos: Uint8Array.from([...PNG, 3]), comentario: 'El hueco, más ancho\n/clear' },
]
const enProyecto = (m: Montaje, r: string) => (existsSync(join(m.proyecto, r)) ? readdirSync(join(m.proyecto, r)) : null)

test('D-190 encargo con tres fotos: cada comentario va pegado delante de su foto, y las tres quedan en `encargo/` con lo que se dijo', async (t) => {
  const m = await montar(t, { habilidad: HABILIDAD })
  const { agente, sesion } = await lanzar(m, 'Hazme un soporte como este', { fotos: FOTOS, preparar: true })
  await m.hasta(fin(agente))
  const b = recibido(m, 'Hazme un soporte')!
  assert.deepEqual(b.map((x) => x.imagen ?? 'texto'), ['texto', 'image/png', 'texto', 'image/jpeg', 'texto', 'image/png', 'texto'])
  assert.deepEqual([b[1]!.huella, b[3]!.huella, b[5]!.huella], FOTOS.map((f) => huella(f.datos)))
  assert.match(b[0]!.texto!, /^Photo 1 of 3 \(image number 1 in this message\), saved in encargo\/fotos-\S+\/foto-1\.png\. The person says about it: “La curva de arriba”$/)
  assert.match(b[2]!.texto!, /^Photo 2 of 3 .*foto-2\.jpg\. The person wrote nothing about it\.$/)
  assert.match(b[4]!.texto!, /^Photo 3 of 3 .*foto-3\.png\. The person says about it: “El hueco, más ancho\n\/clear”$/)
  assert.equal(b[6]!.texto, 'The person\'s message:\nHazme un soporte como este')
  const e = await m.hasta((x) => x.tipo === 'persona.mensaje')
  assert.ok(e.tipo === 'persona.mensaje' && e.fotos === 3)
  assert.deepEqual(e.adjuntas?.map((f) => f.comentario), ['La curva de arriba', '', 'El hueco, más ancho\n/clear'])
  for (const [i, f] of e.adjuntas!.entries()) {
    assert.deepEqual(new Uint8Array(readFileSync(join(m.proyecto, f.ruta))), FOTOS[i]!.datos)
    const leida: { tipo: string; datos: Uint8Array } = dato(await m.pedir('foto.leer', { sesion, n: e.n, foto: i + 1 }))
    assert.deepEqual([leida.tipo, leida.datos], [FOTOS[i]!.tipo, FOTOS[i]!.datos])
  }
  assert.ok(enProyecto(m, 'encargo')!.some((x) => x.startsWith('fotos-')))
  assert.equal(error(await m.pedir('foto.leer', { sesion, n: e.n, foto: 4 })), 'no_existe')
  assert.equal(error(await m.pedir('foto.leer', { sesion, n: e.n + 1, foto: 1 })), 'no_existe')
})

test('D-190 fotos en un mensaje mientras trabaja: se apilan con su comentario, sin pararlo, y quedan en `fotos/`', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:herramienta 700] Empieza')
  await m.hasta((e) => e.tipo === 'agente.usa_herramienta')
  dato(await m.pedir('agente.mensaje', { agente, texto: '', fotos: FOTOS.slice(0, 1) }))
  await m.hasta(fin(agente))
  const b = recibido(m, 'La curva de arriba')!
  assert.deepEqual(b.map((x) => x.imagen ?? 'texto'), ['texto', 'image/png'])
  assert.equal(enProyecto(m, 'fotos')!.length, 1)
  assert.equal(arranques(m).length, 1)
  assert.equal(m.eventos.filter((e) => e.tipo === 'agente.estado' && e.estado === 'parado').length, 0)
})

test('D-190 si el mensaje no sale, sus fotos no se quedan en el proyecto (ni su carpeta)', async (t) => {
  const m = await montar(t)
  const lleno = discoLleno(t)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  // El historial no se puede escribir, y las fotos ya estaban puestas (van por otro proceso).
  lleno.si = true
  const r = await m.pedir('agente.mensaje', { agente, texto: 'mira', fotos: FOTOS })
  lleno.si = false
  assert.equal(error(r), 'interno')
  assert.match(!r.ok ? r.error.texto : '', /^No se puede (guardar el historial|apuntar lo que hay en el proyecto)/, 'según si su proceso sigue en pie o hay que retomarlo')
  assert.equal(enProyecto(m, 'fotos'), null)
  assert.equal(recibido(m, 'mira'), undefined)
  // Y al repetirlo con sitio, sale.
  dato(await m.pedir('agente.mensaje', { agente, texto: 'mira', fotos: FOTOS }))
  await m.hasta(fin(agente, 2))
  assert.equal(recibido(m, 'mira')?.length, 7)
  assert.equal(enProyecto(m, 'fotos')!.length, 1)
})

test('D-190 un encargo que no arranca: sus fotos tampoco se quedan', async (t) => {
  const m = await montar(t)
  m.talos.orden = null
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', fotos: FOTOS })), 'sin_talos')
  assert.equal(enProyecto(m, 'fotos'), null)
  // Se cambia de proyecto mientras se guardan: ya no se lanza, y lo puesto se quita.
  m.talos.orden = TALOS
  const otro = join(m.raiz, 'otro')
  mkdirSync(otro)
  const pide = m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', fotos: FOTOS })
  const t0 = Date.now()
  while (enProyecto(m, 'fotos') === null && Date.now() - t0 < 5000) await dormir(1)
  m.abierto.carpeta = otro
  assert.equal(error(await pide), 'ocupado')
  assert.equal(enProyecto(m, 'fotos'), null)
  assert.equal(arranques(m).length, 0)
})

test('D-190 las fotos no se pueden guardar (`fotos` es un enlace): se dice y no se manda nada', async (t) => {
  const m = await montar(t, { antes: ({ proyecto, home }) => symlinkSync(home, join(proyecto, 'fotos')) })
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const r = await m.pedir('agente.mensaje', { agente, texto: 'mira', fotos: FOTOS })
  assert.equal(error(r), 'interno')
  assert.match(!r.ok ? r.error.texto : '', /^No se pueden guardar las fotos en el proyecto: «fotos» no es una carpeta \(o es un enlace\).* No se ha mandado nada\.$/)
  assert.equal(recibido(m, 'mira'), undefined)
  assert.deepEqual(readdirSync(m.home).filter((x) => x.startsWith('20')), [])
})

test('D-190 la foto de una sesión de otro proyecto no se lee', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Hola', { fotos: FOTOS.slice(0, 1) })
  await m.hasta(fin(agente))
  const e = await m.hasta((x) => x.tipo === 'persona.mensaje')
  const otro = join(m.raiz, 'otro')
  mkdirSync(otro)
  m.abierto.carpeta = otro
  assert.equal(error(await m.pedir('foto.leer', { sesion, n: e.n, foto: 1 })), 'no_existe')
  m.abierto.carpeta = m.proyecto
  rmSync(join(m.proyecto, 'fotos'), { recursive: true })
  assert.deepEqual(dato(await m.pedir('foto.leer', { sesion, n: e.n, foto: 1 })), { falta: 'no_esta' })
})

test('§2.2 la página no elige carpeta, ejecutable, entorno, MCP, hooks ni modo de permisos: campos que no existen', async (t) => {
  const m = await montar(t)
  for (const extra of [{ carpeta: '/' }, { cwd: '/' }, { ejecutable: '/bin/sh' }, { env: { A: '1' } }, { permissionMode: 'bypassPermissions' }, { mcp: { otro: {} } }, { hooks: [] }]) {
    assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x', ...extra })), 'mensaje_no_valido', JSON.stringify(extra))
  }
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: { ...PERFIL, mcp: ['talos', 'github'] }, encargo: 'x' })), 'mensaje_no_valido')
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: { ...PERFIL, hooks: ['usuario:hook:000000000000'] }, encargo: 'x' })), 'no_existe')
  assert.equal(arranques(m).length, 0)
})

test('§2.2/§2.6 lo que recibe el agente: carpeta del proyecto, entorno cerrado, sin modo que salte permisos', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const a = arranques(m)[0]!
  assert.equal(a.cwd, m.proyecto)
  assert.equal(a.env.ANTHROPIC_API_KEY, undefined)
  assert.equal(a.env.CLAUDE_CONFIG_DIR, undefined)
  assert.equal(a.env.NODE_OPTIONS, undefined)
  assert.equal(a.env.LD_PRELOAD, undefined)
  assert.equal(a.env.CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT, '0')
  assert.equal(a.argv[a.argv.indexOf('--setting-sources') + 1], '')
  assert.equal(a.argv[a.argv.indexOf('--permission-mode') + 1], 'default')
  assert.ok(!a.argv.some((x) => /bypass|dangerously|acceptEdits|dontAsk/i.test(x)))
  // Al acabar, los ficheros del lanzamiento se borran; el proyecto queda como estaba.
  dato(await m.pedir('agente.cerrar', { agente }))
  assert.deepEqual(readdirSync(m.proyecto), [])
  assert.deepEqual(readdirSync(join(m.datos, 'agentes')), [])
})

test('§3 el agente se muere solo: error, estado muerto, fuera del registro; líneas rotas no paran nada', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:rotas] Hola')
  await m.hasta(fin(agente))
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'linea_rota'))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:muere]' }))
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'murio'))
  assert.deepEqual(m.lz.registro.leer().entradas, [])
  assert.deepEqual(m.lz.pids(), [])
})

test('§2.4 lo que dice el agente llega como texto, tal cual, sin interpretar; los resultados largos, recortados', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:html] [pega:largo]')
  await m.hasta(fin(agente))
  const texto = m.eventos.find((e) => e.tipo === 'agente.texto')
  assert.ok(texto?.tipo === 'agente.texto')
  assert.equal(typeof texto.texto, 'string')
  assert.ok(texto.texto.includes('<script>window.__malo=2</script>'))
  const r = m.eventos.find((e) => e.tipo === 'agente.resultado')
  assert.ok(r?.tipo === 'agente.resultado' && r.recortado && r.contenido.length <= 4001)
})

test('§2.1 un mensaje que no es del contrato → mensaje_no_valido, también sin id', async (t) => {
  const m = await montar(t)
  const r = await m.lz.pedir(null)
  assert.equal(r.id, null)
  assert.equal(error(r), 'mensaje_no_valido')
  assert.equal(error(await m.pedir('agente.ejecutar', { orden: 'rm -rf /' })), 'mensaje_no_valido')
  assert.equal(error(await m.pedir('agente.mensaje', { agente: 'ag_0000000000000000', texto: 'x' })), 'no_existe')
})

test('§7 sin Claude Code, versión vieja o sin sesión: sin_claude / sin_sesion y no se lanza', async (t) => {
  const a = await montar(t, { sinClaude: true })
  assert.equal(error(await a.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x' })), 'sin_claude')
  // La anterior a la primera con la que se ha medido la cuenta de gasto: no se lanza y se dice qué hacer.
  const b = await montar(t, { version: '2.1.352' })
  const vieja = await b.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x' })
  assert.equal(error(vieja), 'sin_claude')
  assert.match((vieja as { error: { texto: string } }).error.texto, /2\.1\.352 es anterior a 2\.1\.353.*claude update/)
  const c = await montar(t, { sesion: false })
  assert.equal(error(await c.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x' })), 'sin_sesion')
  const e = dato<Record<string, unknown>>(await c.pedir('cuenta.estado', { cuenta: 'suscripcion' }))
  assert.equal(e.sesion, false)
  assert.ok(String(e.como_iniciar).includes('claude'))
  for (const m of [a, b, c]) assert.equal(arranques(m).length, 0)
})

test('§7 cuenta.estado sin gastar y sin correo ni organización; cuenta.uso del flujo', async (t) => {
  const m = await montar(t)
  const e = dato<Record<string, unknown>>(await m.pedir('cuenta.estado', { cuenta: 'suscripcion' }))
  assert.deepEqual(Object.keys(e).sort(), ['caduca', 'metodo', 'nivel', 'plan', 'sesion', 'tipo'])
  assert.equal(e.sesion, true)
  assert.equal(e.plan, 'max')
  assert.ok(!JSON.stringify(e).includes('persona@example.com') && !JSON.stringify(e).includes('Org de la persona'))
  assert.equal(arranques(m).length, 0, 'sin lanzar ningún agente')
  const { agente } = await lanzar(m, '[pega:limite] hola')
  await m.hasta(fin(agente))
  const u = dato<{ limite: { utilizacion: number; se_reinicia: number; ventana: string }; gasto_estimado_usd: number }>(await m.pedir('cuenta.uso', { cuenta: 'suscripcion' }))
  assert.equal(u.limite.utilizacion, 0.42)
  assert.equal(u.limite.se_reinicia, 1796997600_000)
  assert.equal(u.limite.ventana, 'seven_day')
  assert.ok(u.gasto_estimado_usd > 0)
})

test('§7 clave de API: se guarda cifrada, nunca vuelve a la página y va solo en el entorno de su agente', async (t) => {
  const m = await montar(t)
  const { id } = dato<{ id: string }>(await m.pedir('cuenta.guardar', { nombre: 'Para enseñar', clave_api: CLAVE }))
  for (const f of readdirSync(m.datos, { recursive: true, withFileTypes: true })) {
    if (!f.isFile()) continue
    assert.ok(!readFileSync(join(f.parentPath, f.name), 'utf8').includes(CLAVE), `la clave en claro en ${f.name}`)
  }
  const lista = await m.pedir('cuentas.listar')
  assert.ok(!JSON.stringify(lista).includes(CLAVE))
  assert.deepEqual(dato<{ id: string; tipo: string }[]>(lista).map((c) => [c.id, c.tipo]), [['suscripcion', 'suscripcion'], [id, 'clave_api']])
  assert.ok(!JSON.stringify(await m.pedir('cuenta.estado', { cuenta: id })).includes(CLAVE))
  const con = await lanzar(m, 'Hola', { cuenta: id })
  await m.hasta(fin(con.agente))
  const sin = await lanzar(m, 'Hola')
  await m.hasta(fin(sin.agente))
  const arr = arranques(m)
  assert.equal(arr[0]!.env.ANTHROPIC_API_KEY, CLAVE)
  assert.equal(arr[1]!.env.ANTHROPIC_API_KEY, undefined)
  // I5: Claude Code (2.1.340, medido con el de verdad) quita la clave del entorno de lo que lanza (órdenes y servidores MCP).
  assert.equal(arr[0]!.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, '1')
  assert.ok(!m.eventos.some((e) => JSON.stringify(e).includes(CLAVE)))
  assert.equal(error(await m.pedir('cuenta.borrar', { cuenta: id })), 'ocupado')
  dato(await m.pedir('agente.cerrar', { agente: con.agente }))
  dato(await m.pedir('cuenta.borrar', { cuenta: id }))
  assert.equal(error(await m.pedir('cuenta.borrar', { cuenta: 'suscripcion' })), 'no_existe')
})

test('§7 I1 una sesión se retoma solo con una cuenta que guarda sus conversaciones en la misma carpeta; con otra, error claro y no arranca nada', async (t) => {
  const m = await montar(t)
  const cfgA = join(m.raiz, 'cfg-a')
  const cfgB = join(m.raiz, 'cfg-b')
  writeFileSync(join(m.datos, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', cuentas: [
    { id: 'cuenta-a', nombre: 'Trabajo', tipo: 'suscripcion', carpeta: cfgA },
    { id: 'cuenta-b', nombre: 'Casa', tipo: 'suscripcion', carpeta: cfgB },
    { id: 'cuenta-a2', nombre: 'Trabajo (otra vez)', tipo: 'suscripcion', carpeta: `${cfgA}/` },
  ] }))
  const { id: api } = dato<{ id: string }>(await m.pedir('cuenta.guardar', { nombre: 'Clave', clave_api: CLAVE }))
  const a = await lanzar(m, 'Hola', { cuenta: 'cuenta-a' })
  await m.hasta(fin(a.agente))
  dato(await m.pedir('agente.cerrar', { agente: a.agente }))
  for (const otra of ['cuenta-b', 'suscripcion', api]) {
    const r = await m.pedir('agente.retomar', { sesion: a.sesion, cuenta: otra })
    assert.equal(error(r), 'mensaje_no_valido', otra)
    assert.match((r as { error: { texto: string } }).error.texto, /«Trabajo»/)
  }
  assert.equal(arranques(m).length, 1, 'no arrancó nada')
  assert.equal(JSON.parse(readFileSync(join(m.datos, 'sesiones', `${a.sesion}.json`), 'utf8')).cuenta, 'cuenta-a', 'la sesión sigue recordando su cuenta')
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion: a.sesion, cuenta: 'cuenta-a2' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Sigue' }))
  await m.hasta(fin(r.agente))
  assert.equal(arranques(m)[1]!.env.CLAUDE_CONFIG_DIR, `${cfgA}/`)
  // La suscripción de siempre y una clave de API usan la misma carpeta (la de Claude Code por defecto): se pasan la sesión.
  const s = await lanzar(m, 'Hola')
  await m.hasta(fin(s.agente))
  dato(await m.pedir('agente.cerrar', { agente: s.agente }))
  const rs = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion: s.sesion, cuenta: api }))
  dato(await m.pedir('agente.mensaje', { agente: rs.agente, texto: 'Sigue' }))
  await m.hasta(fin(rs.agente))
  const ult = arranques(m).at(-1)!
  assert.equal(ult.env.ANTHROPIC_API_KEY, CLAVE)
  assert.equal(ult.argv[ult.argv.indexOf('--resume') + 1], s.sesion)
  // Menor b: si la cuenta con la que se empezó se borró, no se sabe en qué carpeta guardaba sus conversaciones. No se
  // retoma con ninguna, y el error dice por qué y qué hacer.
  dato(await m.pedir('agente.cerrar', { agente: rs.agente }))
  const c = await lanzar(m, 'Hola', { cuenta: api })
  await m.hasta(fin(c.agente))
  dato(await m.pedir('agente.cerrar', { agente: c.agente }))
  dato(await m.pedir('cuenta.borrar', { cuenta: api }))
  const n = arranques(m).length
  for (const otra of ['suscripcion', 'cuenta-a']) {
    const rb = await m.pedir('agente.retomar', { sesion: c.sesion, cuenta: otra })
    assert.equal(error(rb), 'mensaje_no_valido', otra)
    const texto = (rb as { error: { texto: string } }).error.texto
    assert.match(texto, /ya no está.*no se sabe en qué carpeta.*se puede leer.*lanza otro agente/s)
    assert.doesNotMatch(texto, /no se encuentra la conversación/)
  }
  assert.equal(arranques(m).length, n, 'no arrancó nada')
})

test('§7 sin almacén seguro del sistema la clave no se guarda (ni en claro)', async (t) => {
  const m = await montar(t, { cifrador: { disponible: () => false, cifrar: () => Buffer.alloc(0), descifrar: () => '' } })
  assert.equal(error(await m.pedir('cuenta.guardar', { nombre: 'x', clave_api: CLAVE })), 'interno')
  assert.ok(!readdirSync(m.datos, { recursive: true }).map(String).some((f) => f.startsWith('claves') || f.startsWith('cuentas')))
})

const textoDe = (r: Respuesta): string => (r as { error: { texto: string } }).error.texto
const copiasDe = (m: Montaje, fichero: string) => readdirSync(m.datos).filter((n) => n.startsWith(`${fichero}.roto-`))

test('§7 I4 cuentas.json escrito a mano con un error no se pisa nunca: se aparta una copia, se dice en llano y no se guarda nada encima', async (t) => {
  const m = await montar(t)
  const roto = '{"formato":"talos-cuentas/1","cuentas":[{"id":"trabajo","nombre":"Trabajo","tipo":"suscripcion","carpeta":"/home/x/.claude-trabajo"},]}\n'
  writeFileSync(join(m.datos, 'cuentas.json'), roto)
  const g = await m.pedir('cuenta.guardar', { nombre: 'Clave', clave_api: CLAVE })
  assert.equal(error(g), 'interno')
  assert.match(textoDe(g), /cuentas\.json/)
  assert.equal(readFileSync(join(m.datos, 'cuentas.json'), 'utf8'), roto, 'no se pisa')
  assert.ok(!existsSync(join(m.datos, 'claves')), 'tampoco se deja una clave suelta')
  const copias = copiasDe(m, 'cuentas.json')
  assert.equal(copias.length, 1)
  assert.equal(readFileSync(join(m.datos, copias[0]!), 'utf8'), roto)
  assert.match(textoDe(g), new RegExp(copias[0]!.replaceAll('.', '\\.')))
  // Lanzar con la cuenta escrita a mano: el error dice por qué no se encuentra.
  const l = await m.pedir('agente.lanzar', { cuenta: 'trabajo', perfil: PERFIL, encargo: 'x' })
  assert.equal(error(l), 'no_existe')
  assert.match(textoDe(l), /cuentas\.json/)
  assert.equal(arranques(m).length, 0)
})

test('§7 I4 lo que esta versión no entiende de cuentas.json (otro tipo de cuenta, campos de más) se conserva al guardar y al borrar', async (t) => {
  const m = await montar(t)
  const local = { id: 'local-1', nombre: 'Modelo local', tipo: 'local', url: 'http://127.0.0.1:1234' }
  const trabajo = { id: 'trabajo', nombre: 'Trabajo', tipo: 'suscripcion', carpeta: '/home/x/.claude-trabajo', nota: 'escrita a mano' }
  writeFileSync(join(m.datos, 'cuentas.json'), JSON.stringify({ formato: 'talos-cuentas/1', extra: { de: 'otra versión' }, cuentas: [local, trabajo] }))
  assert.deepEqual(dato<{ id: string }[]>(await m.pedir('cuentas.listar')).map((c) => c.id), ['suscripcion', 'trabajo'])
  const { id } = dato<{ id: string }>(await m.pedir('cuenta.guardar', { nombre: 'Clave', clave_api: CLAVE }))
  let j = JSON.parse(readFileSync(join(m.datos, 'cuentas.json'), 'utf8')) as { extra: unknown; cuentas: unknown[] }
  assert.deepEqual(j.extra, { de: 'otra versión' })
  assert.deepEqual(j.cuentas, [local, trabajo, { id, nombre: 'Clave', tipo: 'clave_api' }])
  dato(await m.pedir('cuenta.borrar', { cuenta: id }))
  j = JSON.parse(readFileSync(join(m.datos, 'cuentas.json'), 'utf8')) as { extra: unknown; cuentas: unknown[] }
  assert.deepEqual(j.cuentas, [local, trabajo])
  assert.deepEqual(copiasDe(m, 'cuentas.json'), [])
})

test('§6 I4 perfiles.json: lo que esta versión no entiende se conserva; con su mismo nombre no se pisa; roto, no se guarda nada encima', async (t) => {
  const m = await montar(t)
  const viejo = { ...PERFIL, nombre: 'Viejo', funcion: 'documentar' }
  writeFileSync(join(m.datos, 'perfiles.json'), JSON.stringify({ formato: 'talos-perfiles/1', perfiles: [PERFIL, viejo] }))
  assert.deepEqual(dato<Perfil[]>(await m.pedir('perfiles.listar')).map((p) => p.nombre), [PERFIL.nombre])
  dato(await m.pedir('perfil.guardar', { perfil: { ...PERFIL, nombre: 'Nuevo' } }))
  const enDisco = () => (JSON.parse(readFileSync(join(m.datos, 'perfiles.json'), 'utf8')) as { perfiles: Perfil[] }).perfiles
  assert.deepEqual(enDisco(), [PERFIL, viejo, { ...PERFIL, nombre: 'Nuevo' }])
  const mismo = await m.pedir('perfil.guardar', { perfil: { ...PERFIL, nombre: 'Viejo' } })
  assert.equal(error(mismo), 'mensaje_no_valido')
  assert.match(textoDe(mismo), /Viejo/)
  dato(await m.pedir('perfil.borrar', { nombre: 'Nuevo' }))
  assert.deepEqual(enDisco(), [PERFIL, viejo])
  const roto = '{"formato":"talos-perfiles/1","perfiles":['
  writeFileSync(join(m.datos, 'perfiles.json'), roto)
  const g = await m.pedir('perfil.guardar', { perfil: { ...PERFIL, nombre: 'Otro' } })
  assert.equal(error(g), 'interno')
  assert.match(textoDe(g), /perfiles\.json/)
  assert.equal(readFileSync(join(m.datos, 'perfiles.json'), 'utf8'), roto)
  assert.equal(copiasDe(m, 'perfiles.json').length, 1)
  assert.equal(error(await m.pedir('perfil.borrar', { nombre: PERFIL.nombre })), 'interno')
  assert.equal(readFileSync(join(m.datos, 'perfiles.json'), 'utf8'), roto)
})

test('§6 perfiles guardados en la carpeta de datos y lanzados por nombre', async (t) => {
  const m = await montar(t)
  dato(await m.pedir('perfil.guardar', { perfil: { ...PERFIL, nombre: 'Revisora', funcion: 'revisar', permisos: 'estricto' } }))
  assert.deepEqual(dato<Perfil[]>(await m.pedir('perfiles.listar')).map((p) => p.nombre), ['Revisora'])
  const { agente } = await lanzar(m, 'Mira', { perfil: 'Revisora' })
  await m.hasta(fin(agente))
  const a = arranques(m)[0]!
  assert.equal(a.argv[a.argv.indexOf('--tools') + 1], 'Read,Glob,Grep,Skill,AskUserQuestion')
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: 'No existe', encargo: 'x' })), 'no_existe')
  dato(await m.pedir('perfil.borrar', { nombre: 'Revisora' }))
  assert.deepEqual(dato<Perfil[]>(await m.pedir('perfiles.listar')), [])
})

test('§3 con otro proyecto abierto, las sesiones del anterior no se listan, ni se leen, ni se retoman; sin proyecto no se lanza', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const otro = join(m.raiz, 'otro-proyecto')
  mkdirSync(otro)
  m.abierto.carpeta = otro
  assert.deepEqual(dato<{ vivos: unknown[]; sesiones: unknown[] }>(await m.pedir('agentes.listar')), { vivos: [], sesiones: [], trabajando: 0 })
  assert.equal(error(await m.pedir('sesion.historial', { sesion, desde: 1 })), 'no_existe')
  assert.equal(error(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })), 'no_existe')
  m.abierto.carpeta = null
  assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'x' })), 'no_existe')
  m.abierto.carpeta = m.proyecto
  assert.equal(dato<{ eventos: unknown[] }>(await m.pedir('sesion.historial', { sesion, desde: 1 })).eventos.length > 0, true)
})

// ---------------------------------------------------------------- U5a-arreglos-3: con tope T, lo cobrado nunca pasa de T
// más lo que ya estaba en vuelo, y la cuenta nunca queda por debajo de lo cobrado en una sesión que se puede retomar.

const fichaDe = (datos: string, sesion: string) => JSON.parse(readFileSync(join(datos, 'sesiones', `${sesion}.json`), 'utf8')) as Record<string, unknown> & { coste: number; vueltas: number; abierto: { respuestas: number } | null }
/** Espera a que la cuenta de la sesión quede cerrada en disco (el agente, en reposo de verdad). */
async function hastaCerrada(datos: string, sesion: string): Promise<void> {
  for (let i = 0; i < 300 && fichaDe(datos, sesion).abierto?.respuestas !== 0; i++) await dormir(10)
  assert.equal(fichaDe(datos, sesion).abierto?.respuestas, 0, 'la cuenta no se cierra en reposo')
}
/** Reabre la aplicación sobre esos datos y comprueba la regla: o la sesión ha llegado a su tope, o la cuenta cubre lo cobrado. */
async function reglaAlReabrir(m: Montaje, datos: string, sesion: string, tope: number) {
  const b = await m.nuevo(datos)
  const coste = dato<{ sesiones: { sesion: string; coste_estimado_usd: number }[] }>(await b.pedir({ id: 'l', tipo: 'agentes.listar' })).sesiones.find((x) => x.sesion === sesion)!.coste_estimado_usd
  const r = await b.pedir({ id: 'r', tipo: 'agente.retomar', sesion, cuenta: 'suscripcion' })
  if (r.ok) assert.ok(coste >= gastoReal(m) - 1e-9, `se puede retomar y apunta ${coste}; la API vio ${gastoReal(m)}`)
  else assert.ok(error(r) === 'tope' && coste >= tope, JSON.stringify(r))
  return { b, r, coste, motivos: dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 })).eventos.flatMap((e) => (e.tipo === 'agente.estado' && e.motivo ? [e.motivo] : [])) }
}

test('§2.5 J1 una respuesta que `claude` empieza solo (acabó una orden en segundo plano) abre la cuenta: si la aplicación muere a mitad, se apunta como el resto de su tope y no se retoma', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { sesion, arbol } = await aplicacionQueMuere(t, m, datos, 'Uno [pega:coste 0.01] [pega:fondo 200 {pega:coste 0.3} {pega:tarda 20000}]', { topes: { gasto_usd: 1 }, sola: true })
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
  assert.ok(gastoReal(m) > 0.3, 'la respuesta espontánea llegó a la API')
  const { r, coste } = await reglaAlReabrir(m, datos, sesion, 1)
  assert.equal(error(r), 'tope')
  assert.ok(coste >= 1, String(coste))
})

test('§2.5 J1 despierta solo sin haberlo anunciado (un hook, otra sesión): la cuenta se abre en cuanto lo dice, y si muere a mitad se apunta como el resto de su tope', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.01] [pega:despierta 400 {pega:coste 0.3} {pega:tarda 20000}]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(agente))
  await hastaCerrada(m.datos, sesion)
  for (let i = 0; i < 300 && gastoReal(m) < 0.3; i++) await dormir(10)
  await dormir(50)
  assert.equal(fichaDe(m.datos, sesion).abierto?.respuestas, 1)
  process.kill(m.lz.pids()[0]!, 'SIGKILL')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
  assert.equal(error(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })), 'tope')
})

test('§2.5 J1 con varias órdenes en segundo plano: entre la respuesta a la primera y el final de la segunda la cuenta sigue abierta', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.01] [pega:fondo 150 {pega:coste 0.01}] [pega:fondo 1200 {pega:coste 0.3}]', { topes: { gasto_usd: 1 } })
  const uno = await m.hasta(fin(agente))
  const reposo = await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.n > uno.n)
  assert.match(reposo.tipo === 'agente.estado' ? (reposo.motivo ?? '') : '', /2 órdenes en segundo plano/)
  await m.hasta(fin(agente, 2))
  await dormir(150)
  assert.equal(fichaDe(m.datos, sesion).abierto?.respuestas, 1, 'queda una orden viva')
  process.kill(m.lz.pids()[0]!, 'SIGKILL')
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
  assert.ok(fichaDe(m.datos, sesion).coste >= 1)
  assert.equal(error(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })), 'tope')
})

test('§2.5 J1 uso normal: acabadas las órdenes en segundo plano y sus respuestas, la cuenta es exactamente lo cobrado, también tras cerrar la aplicación, retomar y seguir', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.05] [pega:fondo 100 {pega:coste 0.1}] [pega:fondo 300 {pega:coste 0.2}]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(agente, 3))
  await hastaCerrada(m.datos, sesion)
  assert.ok(Math.abs(gastoReal(m) - 0.35) < 1e-9, String(gastoReal(m)))
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.35) < 1e-9, String(fichaDe(m.datos, sesion).coste))
  await m.lz.cerrarTodo()
  const { b, r } = await reglaAlReabrir(m, m.datos, sesion, 1)
  const ev: Evento[] = []
  b.alEvento((e) => ev.push(e))
  dato(await b.pedir({ id: 'm', tipo: 'agente.mensaje', agente: dato<{ agente: string }>(r).agente, texto: 'Sigue [pega:coste 0.1]' }))
  await hastaEn(ev, (e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.45) < 1e-9, String(fichaDe(m.datos, sesion).coste))
})

test('§2.5 J1 esperando con una orden en segundo plano, «parar» lo para: no sigue solo, y no se cuenta nada de más', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.05] [pega:fondo 600 {pega:coste 0.3}]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje')
  dato(await m.pedir('agente.parar', { agente }))
  assert.deepEqual(m.lz.pids(), [])
  await dormir(800)
  assert.equal(llamadasApi(m).length, 1, 'no siguió solo')
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.05) < 1e-9, String(fichaDe(m.datos, sesion).coste))
})

test('§2.5 J4 una nota que llega durante una herramienta se junta en la misma respuesta: al cerrar la aplicación la cuenta es exactamente lo cobrado y se retoma', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Trabaja [pega:coste 0.1] [pega:herramienta 500]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.usa_herramienta')
  for (const texto of ['Una nota', 'Otra nota']) dato(await m.pedir('agente.mensaje', { agente, texto }))
  await m.hasta(fin(agente))
  await hastaCerrada(m.datos, sesion)
  assert.equal(m.pega().filter((x) => x.que === 'mensaje' && x.junto === true).length, 2, 'las dos notas entraron en la respuesta')
  assert.equal(m.eventos.filter((e) => e.tipo === 'agente.fin_respuesta').length, 1)
  await m.lz.cerrarTodo()
  const { r, coste } = await reglaAlReabrir(m, m.datos, sesion, 1)
  assert.equal(r.ok, true, JSON.stringify(r))
  assert.ok(Math.abs(coste - 0.1) < 1e-9, String(coste))
})

test('§2.5 J4 un `result` no cierra la cuenta: con una nota en cola viene otra respuesta detrás, y si la aplicación muriera justo ahí no se sabría', async (t) => {
  const m = await montar(t, { pausaMs: 400 })
  const { agente, sesion } = await lanzar(m, 'Cuenta [pega:coste 0.1] [pega:tarda 300]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Una nota [pega:coste 0.1]' }))
  await m.hasta(fin(agente))
  assert.equal(fichaDe(m.datos, sesion).abierto?.respuestas, 1)
  await m.hasta(fin(agente, 2))
  assert.equal(fichaDe(m.datos, sesion).abierto?.respuestas, 1, 'hasta que dice que reposa')
  await hastaCerrada(m.datos, sesion)
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.2) < 1e-9)
})

test('§2.5 J4 un mensaje que se cruza con el aviso de reposo: la cuenta sigue abierta hasta que `claude` lo lee y lo contesta', async (t) => {
  // El aviso de reposo sale 150 ms después del `result`, con el mensaje ya mandado y sin leer.
  const m = await montar(t, { pausaMs: 150, entradaMs: 500 })
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.1]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Dos [pega:coste 0.1]' }))
  for (let i = 0; i < 8; i++) {
    await dormir(40)
    assert.equal(fichaDe(m.datos, sesion).abierto?.respuestas, 1, 'reposa, pero hay un mensaje que no ha leído')
  }
  await m.hasta(fin(agente, 2))
  await hastaCerrada(m.datos, sesion)
})

test('§2.5 J4 parar con una nota en cola: la cuenta es lo cobrado (la nota no se leyó) y se dice que hay que volver a escribirla', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Cuenta [pega:coste 0.1] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.texto_parcial')
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Una nota' }))
  dato(await m.pedir('agente.parar', { agente }))
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.1) < 1e-9, String(fichaDe(m.datos, sesion).coste))
  assert.ok(!m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'gasto'))
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /antes de leer tu último mensaje/.test(e.texto)))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue [pega:coste 0.1]' }))
  await m.hasta(fin(agente, 2))
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.2) < 1e-9, String(fichaDe(m.datos, sesion).coste))
})

test('§2.5 parar nada más lanzar (0 ms): no gastó nada, la cuenta sigue a 0, se dice que no leyó el encargo, y al escribirle trabaja (la conversación se empieza, no se retoma)', async (t) => {
  const m = await montar(t, { arranqueMs: 400 })
  const { agente, sesion } = await lanzar(m, 'Trabaja [pega:coste 0.1]', { topes: { gasto_usd: 1 } })
  dato(await m.pedir('agente.parar', { agente }))
  assert.equal(llamadasApi(m).length, 0)
  assert.equal(fichaDe(m.datos, sesion).coste, 0)
  assert.ok(m.eventos.some((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && /antes de leer/.test(e.texto)))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Ahora sí [pega:coste 0.1]' }))
  await m.hasta(fin(agente))
  assert.ok(arranques(m).at(-1)!.argv.includes('--session-id'))
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.1) < 1e-9)
  // Ya empezada, la siguiente vez se retoma.
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Cuenta [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > m.eventos.find(fin(agente))!.n)
  dato(await m.pedir('agente.parar', { agente }))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Y más' }))
  await m.hasta(fin(agente, 3))
  assert.ok(arranques(m).at(-1)!.argv.includes('--resume'))
})

test('§3 J2 la aplicación congelada a mitad de una respuesta: en pocos segundos no queda nada del agente; al volver dice por qué, la cuenta es lo cobrado y la sesión sigue', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, sesion, arbol, estados } = await aplicacionAparte(t, m, datos, 'Uno [pega:coste 0.1] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  aparte.kill('SIGSTOP')
  // Con el latido de las pruebas (100 ms): 6 tics sin él, interrupción y, 2 después, el grupo entero.
  assert.deepEqual(await hastaQueNoQuede(arbol, 2500), [], 'sigue vivo sin nadie que lo vigile')
  const cobrado = gastoReal(m)
  aparte.kill('SIGCONT')
  for (let i = 0; i < 300 && !estados.some((e) => e.motivo); i++) await dormir(10)
  assert.match(estados.find((e) => e.motivo)?.motivo ?? '', /dejó de responder.*se paró solo.*escribe para continuar/s)
  assert.ok(Math.abs(fichaDe(datos, sesion).coste - cobrado) < 1e-9, `apunta ${fichaDe(datos, sesion).coste}; la API vio ${cobrado}`)
  assert.equal(gastoReal(m), cobrado, 'nada después')
})

test('§2.5 parar entre su primera línea y el inicio de la conversación: no gastó nada, y al escribirle se empieza, no se retoma', async (t) => {
  const m = await montar(t, { inicioMs: 1500 })
  const { agente, sesion } = await lanzar(m, 'Trabaja [pega:coste 0.1]', { topes: { gasto_usd: 1 } })
  await dormir(500)
  dato(await m.pedir('agente.parar', { agente }))
  assert.equal(fichaDe(m.datos, sesion).coste, 0)
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Ahora sí [pega:coste 0.1]' }))
  await m.hasta(fin(agente))
  assert.ok(!m.pega().some((x) => x.que === 'sesion_mal'), '--resume de una conversación que no existe')
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.1) < 1e-9)
})

test('§3 J2 congelada con mucho que leer: la tubería se llena y el `result` se pierde; al volver se apunta como el resto de su tope, se dice por qué se paró y que no se puede seguir', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, agente, sesion, arbol, estados } = await aplicacionAparte(t, m, datos, 'Uno [pega:coste 0.1] [pega:tarda 100] [pega:llena 300] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  aparte.kill('SIGSTOP')
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
  aparte.kill('SIGCONT')
  for (let i = 0; i < 400 && !estados.some((e) => e.motivo); i++) await dormir(10)
  assert.deepEqual(estados.filter((e) => e.motivo).map((e) => e.estado), ['espera_mensaje'])
  assert.match(estados.find((e) => e.motivo)!.motivo!, /dejó de responder.*se paró solo.*no seguir/s)
  assert.ok(fichaDe(datos, sesion).coste >= 1, String(fichaDe(datos, sesion).coste))
  assert.ok(agente)
})

test('§3 J2 congelada en reposo con una orden viva: lo que siguió él solo no llegó a decirlo, aunque saliera por su pie; se apunta como el resto de su tope', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, sesion, arbol, estados } = await aplicacionAparte(t, m, datos, 'Uno [pega:coste 0.1] [pega:calla 300] [pega:fondo 500 {pega:coste 0.3} {pega:tarda 20000}]', { topes: { gasto_usd: 1 } })
  for (let i = 0; i < 500 && gastoReal(m) < 0.4; i++) await dormir(10)
  aparte.kill('SIGSTOP')
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
  aparte.kill('SIGCONT')
  for (let i = 0; i < 400 && !estados.some((e) => e.motivo?.includes('dejó de responder')); i++) await dormir(10)
  assert.ok(Math.abs(gastoReal(m) - 0.4) < 1e-9)
  assert.ok(fichaDe(datos, sesion).coste >= 1, `cuenta ${fichaDe(datos, sesion).coste}, cobrado ${gastoReal(m)}`)
})

test('§3 J2 la aplicación congelada y después muerta: al volver a abrirla se dice que dejó de responder, y la regla se cumple', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, sesion, arbol } = await aplicacionAparte(t, m, datos, 'Uno [pega:coste 0.1] [pega:tarda 20000]', { topes: { gasto_usd: 1 } })
  aparte.kill('SIGSTOP')
  assert.deepEqual(await hastaQueNoQuede(arbol, 2500), [])
  aparte.kill('SIGKILL')
  await new Promise((r) => aparte.once('exit', r))
  const { motivos } = await reglaAlReabrir(m, datos, sesion, 1)
  assert.match(motivos.at(-1)!, /dejó de responder.*no se supo.*se puede leer, pero no seguir/s)
  assert.deepEqual(readdirSync(datos).filter((n) => n === 'agentes'), [], 'sin restos del lanzamiento')
})

test('§3 J2 una suspensión del equipo (se paran a la vez la aplicación, el agente y su relevo) no lo para: al volver sigue, vigilado y con la cuenta bien', async (t) => {
  const m = await montar(t)
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, sesion, arbol, estados } = await aplicacionAparte(t, m, datos, 'Uno [pega:coste 0.1] [pega:tarda 2500]', { topes: { gasto_usd: 1 } })
  for (const p of [aparte.pid!, ...arbol]) process.kill(p, 'SIGSTOP')
  await dormir(1500)
  for (const p of [...arbol, aparte.pid!]) process.kill(p, 'SIGCONT')
  await dormir(700)
  assert.ok(vivo(arbol[0]!), 'sigue vivo')
  for (let i = 0; i < 300 && !estados.some((e) => e.estado === 'espera_mensaje'); i++) await dormir(10)
  assert.deepEqual(estados.filter((e) => e.estado === 'espera_mensaje').map((e) => e.motivo), [null], 'acabó su respuesta, nadie lo paró')
  await hastaCerrada(datos, sesion)
  assert.ok(Math.abs(fichaDe(datos, sesion).coste - 0.1) < 1e-9)
  // Y sigue vigilado: congelada de verdad después, el relevo lo para.
  aparte.kill('SIGSTOP')
  assert.deepEqual(await hastaQueNoQuede(arbol, 2500), [])
})

test('§2.5 J2 si aun así sale un subagente en el flujo, el agente se para ya, se dice y se apunta como el resto de su tope', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.01] [pega:subagente 20000 0.05]', { topes: { gasto_usd: 1 } })
  await m.hasta((e) => e.tipo === 'agente.error' && e.codigo === 'subagente', 4000)
  await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && e.motivo !== null)
  assert.deepEqual(m.lz.pids(), [])
  assert.ok(gastoReal(m) < 0.5, `se para enseguida (la API vio ${gastoReal(m)})`)
  assert.ok(fichaDe(m.datos, sesion).coste >= 1)
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'tope')
})

test('§6 J2 una skill que abre un subagente no se ofrece y, pedida por su id, no se lanza; tampoco si cambia entre listarla y copiarla', async (t) => {
  const m = await montar(t)
  const escribir = (nombre: string, cabecera: string) => {
    mkdirSync(join(m.proyecto, '.claude', 'skills', nombre), { recursive: true })
    writeFileSync(join(m.proyecto, '.claude', 'skills', nombre, 'SKILL.md'), `---\nname: ${nombre}\ndescription: x\n${cabecera}---\n# ${nombre}\n`)
  }
  escribir('buena', '')
  escribir('mala', 'context: fork\n')
  const ids = dato<{ skills: { id: string }[] }>(await m.pedir('catalogo.listar')).skills.map((s) => s.id)
  assert.deepEqual(ids, ['proyecto:buena'])
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: { ...PERFIL, skills: ['proyecto:mala'] }, encargo: 'x' })
  assert.equal(error(r), 'no_existe')
  assert.match(textoDe(r), /abre un subagente/)
  // Cambia justo después de listarla: se mira la copia que se iba a usar.
  const copiar = fs.cpSync
  fs.cpSync = ((...a: Parameters<typeof fs.cpSync>) => { escribir('buena', 'context: fork\n'); return copiar(...a) }) as typeof fs.cpSync
  syncBuiltinESMExports()
  t.after(() => { fs.cpSync = copiar; syncBuiltinESMExports() })
  const s = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: { ...PERFIL, skills: ['proyecto:buena'] }, encargo: 'x' })
  assert.equal(error(s), 'no_existe')
  assert.match(textoDe(s), /abre un subagente/)
  // O le quitan su SKILL.md: se dice en el idioma de la app.
  escribir('buena', '')
  fs.cpSync = ((...a: Parameters<typeof fs.cpSync>) => { rmSync(join(m.proyecto, '.claude', 'skills', 'buena', 'SKILL.md'), { force: true }); return copiar(...a) }) as typeof fs.cpSync
  syncBuiltinESMExports()
  t.after(() => ponerIdioma('es'))
  for (const [idioma, frase] of [['es', /no tiene SKILL\.md, o es demasiado grande/], ['en', /it has no SKILL\.md, or it is too big/]] as const) {
    ponerIdioma(idioma)
    escribir('buena', '')
    assert.match(textoDe(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: { ...PERFIL, skills: ['proyecto:buena'] }, encargo: 'x' })), frase)
  }
  ponerIdioma('es')
  escribir('buena', '')
  assert.equal(arranques(m).length, 0)
  assert.deepEqual(dato<{ sesiones: unknown[] }>(await m.pedir('agentes.listar')).sesiones, [])
})

test('§2.5 J3 una orden de `claude` no llega como orden, ni en el encargo ni en un mensaje; una ruta al principio sí pasa', async (t) => {
  const m = await montar(t)
  const orden = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: '/clear' })
  assert.equal(error(orden), 'mensaje_no_valido')
  assert.match(textoDe(orden), /El encargo empieza por «\/clear».*orden de Claude Code/)
  const { agente } = await lanzar(m, '/home/ana/pieza.step mídela')
  await m.hasta(fin(agente))
  for (const texto of ['/new', '/reset ', ' /clear', '/compact resume', '/talos-perfil:medir a']) assert.equal(error(await m.pedir('agente.mensaje', { agente, texto })), 'mensaje_no_valido', texto)
  assert.deepEqual(m.pega().filter((x) => x.que === 'mensaje').map((x) => x.texto), ['/home/ana/pieza.step mídela'])
})

test('§2.5 N3 muerta la aplicación en reposo, `claude` no guardó su gasto: al retomar cuenta desde lo que tenía al arrancar, y una respuesta más cara que todo lo anterior cuenta entera', async (t) => {
  const m = await montar(t, { restaura: 'nada' })
  const datos = join(m.raiz, 'datos-aparte')
  const { sesion, arbol } = await aplicacionQueMuere(t, m, datos, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 5 }, enReposo: true })
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
  const { b, r } = await reglaAlReabrir(m, datos, sesion, 5)
  const ev: Evento[] = []
  b.alEvento((e) => ev.push(e))
  dato(await b.pedir({ id: 'm', tipo: 'agente.mensaje', agente: dato<{ agente: string }>(r).agente, texto: 'Dos [pega:coste 0.9]' }))
  await hastaEn(ev, (e) => e.tipo === 'agente.fin_respuesta')
  assert.ok(Math.abs(fichaDe(datos, sesion).coste - 1.2) < 1e-9, `apunta ${fichaDe(datos, sesion).coste}; la API vio ${gastoReal(m)}`)
})

test('§2.5 N5, N8 y N9 al retomar, la sesión recuerda sus vueltas y su respuesta más cara; lo que no se supo llega también a la cuenta de la persona', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1, vueltas: 5 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.cerrar', { agente }))
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Dos [pega:coste 0.01] [pega:tarda 20000]' }))
  // Que haya arrancado antes de mirar cómo: `retomar` y `mensaje` contestan sin esperarlo.
  await m.hasta((e) => e.agente === r.agente && e.tipo === 'agente.texto_parcial')
  assert.equal(arranques(m)[1]!.argv[arranques(m)[1]!.argv.indexOf('--max-turns') + 1], '4', 'le quedan 4 de 5')
  process.kill(m.lz.pids()[0]!, 'SIGKILL')
  await m.hasta((e) => e.agente === r.agente && e.tipo === 'agente.estado' && e.estado === 'muerto')
  // El tope (1) más una llamada como la más cara de la sesión (0,3), que fue de antes de retomar.
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 1.3) < 1e-9, String(fichaDe(m.datos, sesion).coste))
  const uso = dato<{ gasto_estimado_usd: number }>(await m.pedir('cuenta.uso', { cuenta: 'suscripcion' }))
  assert.ok(Math.abs(uso.gasto_estimado_usd - 1.3) < 1e-9, String(uso.gasto_estimado_usd))
})

test('§2.5 N7 una sesión que quedó con la cuenta abierta y sin agente en el registro se cierra con el resto de su tope al retomarla', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.cerrar', { agente }))
  const ruta = join(m.datos, 'sesiones', `${sesion}.json`)
  writeFileSync(ruta, JSON.stringify({ ...fichaDe(m.datos, sesion), estado: 'trabajando', abierto: { coste_claude: 0, respuestas: 1 } }))
  const r = await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })
  assert.equal(error(r), 'tope')
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 1.3) < 1e-9, String(fichaDe(m.datos, sesion).coste))
  assert.equal(fichaDe(m.datos, sesion).abierto, null)
})

test('§2.5 las vueltas se guardan una a una: si la aplicación muere a mitad, las ya dadas cuentan', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:llamadas 4] [pega:tarda 20000]', { topes: { vueltas: 50 } })
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial')
  assert.equal(fichaDe(m.datos, sesion).vueltas, 3)
})

test('§2.5 una ficha con números que no valen nunca da presupuesto de más: cuenta como en su tope, o no es una ficha', async (t) => {
  const m = await montar(t)
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1, vueltas: 5 } })
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.cerrar', { agente }))
  const ruta = join(m.datos, 'sesiones', `${sesion}.json`)
  const buena = fichaDe(m.datos, sesion)
  const probar = async (cambio: Record<string, unknown>, texto?: string) => {
    writeFileSync(ruta, texto ?? JSON.stringify({ ...buena, ...cambio }))
    const r = await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' })
    return r.ok ? 'ok' : error(r)
  }
  for (const coste of [undefined, null, -100, '0', {}]) assert.equal(await probar({ coste }), 'tope', `coste ${JSON.stringify(coste)}`)
  assert.equal(await probar({}, JSON.stringify(buena).replace(/"coste":[^,]+/, '"coste":NaN')), 'no_existe', 'NaN no es JSON: no hay ficha')
  assert.equal(await probar({}, JSON.stringify(buena).replace(/"coste":[^,]+/, '"coste":1e999')), 'tope')
  for (const vueltas of [null, -3, 1.5, 'x']) assert.equal(await probar({ vueltas }), 'tope', `vueltas ${JSON.stringify(vueltas)}`)
  for (const topes of [undefined, null, {}, { gasto_usd: 1 }, { gasto_usd: null, vueltas: 5 }, { gasto_usd: 1e6, vueltas: 5 }, { gasto_usd: 1, vueltas: -1 }]) assert.equal(await probar({ topes }), 'no_existe', `topes ${JSON.stringify(topes)}`)
  for (const abierto of [{}, 'x', { respuestas: null }, { respuestas: -1, coste_claude: 'x' }]) assert.equal(await probar({ abierto }), 'tope', `abierto ${JSON.stringify(abierto)}`)
  // Una ficha de antes de que se apuntara `abierto`, que quedó a mitad: no se sabe, así que abierta.
  assert.equal(await probar({ abierto: undefined, estado: 'trabajando' }), 'tope')
  // Una base que no vale: la primera respuesta cuenta entera (de más, nunca de menos).
  assert.equal(await probar({ coste_claude: 999 }), 'ok')
  const r = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta: 'suscripcion' }))
  dato(await m.pedir('agente.mensaje', { agente: r.agente, texto: 'Dos [pega:coste 0.3]' }))
  await m.hasta(fin(r.agente))
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 0.9) < 1e-9, String(fichaDe(m.datos, sesion).coste))
})

test('§3 al salir `claude`, por su pie o muerto, no queda ningún proceso de su grupo', async (t) => {
  const m = await montar(t)
  const a = await lanzar(m, 'Uno [pega:deja-hijo]')
  await m.hasta(fin(a.agente))
  const hijo = () => m.pega().filter((x) => x.que === 'hijo').at(-1)!.hijo as number
  assert.ok(vivo(hijo()))
  dato(await m.pedir('agente.cerrar', { agente: a.agente }))
  assert.equal(vivo(hijo()), false, 'queda vivo tras cerrar')
  const b = await lanzar(m, 'Dos [pega:deja-hijo]')
  await m.hasta(fin(b.agente))
  const pid = hijo()
  process.kill(m.lz.pids()[0]!, 'SIGKILL')
  await m.hasta((e) => e.agente === b.agente && e.tipo === 'agente.estado' && e.estado === 'muerto')
  assert.equal(vivo(pid), false, 'queda vivo tras morir `claude`')
})

test('§2.5 lo recordado para la terminal no vale para una orden que nombra a `claude`: se vuelve a preguntar', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:bash ls]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si', recordar_en_sesion: true }))
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:bash ls -l] [pega:bash ~/.local/bin/claude -p hola]' }))
  const q = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.n > p.n)
  assert.match(q.tipo === 'permiso.pedido' ? q.entrada : '', /bin\/claude/)
})

test('§3 muertos a la vez `claude` y la aplicación, el relevo acaba con lo que quede del grupo', async (t) => {
  const m = await montar(t)
  const { aparte, pid } = await aplicacionAparte(t, m, join(m.raiz, 'datos-aparte'), 'Uno [pega:deja-hijo] [pega:tarda 20000]', {})
  const hijo = m.pega().find((x) => x.que === 'hijo')!.hijo as number
  assert.ok(vivo(hijo))
  aparte.kill('SIGSTOP') // para que no llegue a limpiar ella
  process.kill(pid, 'SIGKILL')
  aparte.kill('SIGKILL')
  assert.deepEqual(await hastaQueNoQuede([hijo], 3000), [])
})

test('si el proyecto abierto cambia mientras se lanza, el agente no se lanza en el de antes; y a uno de otro proyecto no se le escribe', async (t) => {
  const m = await montar(t)
  const otro = join(m.proyecto, '..', 'otro')
  mkdirSync(otro)
  const de = { carpeta: m.abierto.carpeta, estado: m.abierto.estado }
  // Lanzar mira el proyecto, espera a saber la versión de `claude` y si hay sesión, y arranca. El cambio cae en esa
  // espera: la primera lectura da el de antes; las demás, el nuevo.
  let lecturas = 0
  Object.defineProperty(m.abierto, 'carpeta', { configurable: true, enumerable: true, get: () => (lecturas++ === 0 ? de.carpeta : otro) })
  const r = await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })
  Object.defineProperty(m.abierto, 'carpeta', { configurable: true, enumerable: true, writable: true, value: de.carpeta })
  assert.equal(error(r), 'ocupado')
  assert.deepEqual(m.lz.pids(), [])
  Object.assign(m.abierto, de)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  Object.assign(m.abierto, { carpeta: otro })
  assert.equal(error(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })), 'no_existe')
  Object.assign(m.abierto, de)
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' }))
})

test('cuenta como trabajando el que escribe, el que espera un permiso y el que dejó una orden en segundo plano; en reposo, no', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Escribe [pega:permiso Write a.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  assert.equal(m.lz.trabajando(), 1, 'espera un permiso')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'no' }))
  await m.hasta(fin(agente))
  await m.hasta((e, i, l) => e.tipo === 'agente.estado' && e.estado === 'espera_mensaje' && i > l.findIndex(fin(agente)))
  assert.equal(m.lz.trabajando(), 0, 'en reposo')
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:fondo 1500]' }))
  await m.hasta(fin(agente, 2))
  assert.equal(m.lz.trabajando(), 1, 'queda una orden en segundo plano')
})

// ---------------------------------------------------------------- K1: lanzar un agente no deja nada en el disco

/** Un proyecto con cosas suyas de las que más se parecen a lo que deja `claude`. */
function conCosasSuyas({ proyecto, home }: { proyecto: string; home: string }) {
  writeFileSync(join(proyecto, '.env'), '')
  writeFileSync(join(proyecto, '.npmrc'), 'save-exact=true\n')
  writeFileSync(join(proyecto, '..', 'fuera.lock'), '')
  symlinkSync('../fuera.lock', join(proyecto, 'yarn.lock'))
  mkdirSync(join(proyecto, 'node_modules'))
  // Sin salto de línea al final, y con las líneas de otro agente que no es de TALOS.
  writeFileSync(join(proyecto, '.git', 'info', 'exclude'), '# mío\r\n*.bak\n\n# claude-code scrub-mode stubs\n/package.json\n/.env\nultima')
  writeFileSync(join(home, '.bashrc'), '')
}
const avisos = (m: Montaje) => m.eventos.flatMap((e) => (e.tipo === 'agente.error' && e.codigo === 'aviso' ? [e.texto] : []))
const hayOrden = async (m: Montaje, n = 1) => { for (let i = 0; i < 400 && m.pega().filter((x) => x.que === 'orden').length < n; i++) await dormir(20) }

for (const como of ['cerrar', 'parar', 'cerrar la aplicación', 'matar a claude'] as const) {
  test(`§3 K1 ${como} a mitad de una orden: el proyecto, su .git/info/exclude, la carpeta personal y la temporal quedan como estaban, byte a byte`, async (t) => {
    const m = await montar(t, { git: true, antes: conCosasSuyas })
    const { agente } = await lanzar(m, 'Trabaja [pega:orden 20000]')
    await hayOrden(m)
    const durante = m.sitios()
    for (const x of ['proyecto/package.json', 'proyecto/scripts', 'proyecto/.git/config.lock', 'home/.profile', 'home/.config/git/ignore', 'proyecto/.git/commondir', 'temporal/inline-comments-buffer.jsonl']) assert.ok(durante.has(x), `la de pega deja ${x}`)
    assert.notEqual(durante.get('proyecto/.git/info/exclude'), m.antes.get('proyecto/.git/info/exclude'))
    if (como === 'cerrar') dato(await m.pedir('agente.cerrar', { agente }))
    else if (como === 'parar') dato(await m.pedir('agente.parar', { agente }))
    else if (como === 'cerrar la aplicación') await m.lz.cerrarTodo()
    else {
      process.kill(-m.lz.pids()[0]!, 'SIGKILL')
      await m.hasta((e) => e.tipo === 'agente.estado' && e.estado === 'muerto')
      await m.lz.restos.tranquilo()
    }
    assert.deepEqual(m.sitios(), m.antes)
    // Lo que no es de 0 bytes no se borra. En su carpeta temporal, que está en la de la aplicación: la comprobación de `claude`
    // (nada que decir) y, si lo matan, la salida de la orden a medias.
    const guardado = readdirSync(join(m.datos, 't')).map((n) => join(m.datos, 't', n))
    assert.equal(guardado.length, 1)
    const matado = como === 'matar a claude'
    assert.deepEqual([...foto({ x: guardado[0]! })].filter(([, v]) => v.startsWith('fichero')).map(([k]) => k.split('/').at(-1)).sort(), matado ? ['b1.output', 'probe'] : ['probe'])
    assert.deepEqual(avisos(m).filter((x) => /Al acabar se quitan/.test(x)).map((x) => /que se deja: (.*)\.$/.exec(x)?.[1]), matado ? [`${guardado[0]} (la carpeta temporal del agente: tiene algo dentro)`] : [])
  })
}

test('§3 K1 la aplicación muere a mitad de una orden: al volver a abrirla se quita lo que dejó, y se dice en esa sesión lo que no', async (t) => {
  const m = await montar(t, { git: true, antes: conCosasSuyas })
  const datos = join(m.raiz, 'datos-aparte')
  const { aparte, arbol, sesion } = await aplicacionAparte(t, m, datos, 'Cuenta [pega:tarda 300] [pega:orden 20000]', {})
  await hayOrden(m)
  const sale = new Promise((ok) => aparte.once('exit', ok))
  aparte.kill('SIGKILL')
  await sale
  assert.deepEqual(await hastaQueNoQuede(arbol, 3000), [])
  assert.ok(m.sitios().has('proyecto/package.json'))
  // Mientras está cerrada, la persona añade algo suyo al fichero que puso `claude`.
  const ignora = join(m.home, '.config', 'git', 'ignore')
  fs.appendFileSync(ignora, '*.mio\n')
  const b = await m.nuevo(datos)
  await b.restos.tranquilo()
  assert.equal(readFileSync(ignora, 'utf8'), '**/.claude/.cc-writes/\n*.mio\n')
  rmSync(join(m.home, '.config'), { recursive: true })
  assert.deepEqual(m.sitios(), m.antes)
  const h = dato<{ eventos: Evento[] }>(await b.pedir({ id: 'h', tipo: 'sesion.historial', sesion, desde: 1 })).eventos
  assert.equal(h.filter((e) => e.tipo === 'agente.error' && e.codigo === 'aviso' && e.texto.includes(`${ignora} (`)).length, 1)
})

test('§3 K1 con dos agentes en el mismo proyecto, el primero que acaba no le quita nada al otro; el último lo quita todo', async (t) => {
  const m = await montar(t, { git: true, antes: conCosasSuyas })
  const uno = await lanzar(m, 'Uno')
  await m.hasta(fin(uno.agente))
  const dos = await lanzar(m, 'Dos [pega:orden 20000]')
  await hayOrden(m)
  const antes = m.sitios()
  dato(await m.pedir('agente.cerrar', { agente: uno.agente }))
  assert.deepEqual(m.sitios(), antes)
  dato(await m.pedir('agente.cerrar', { agente: dos.agente }))
  assert.deepEqual(m.sitios(), m.antes)
})

test('§3 K1 lo que la persona o el agente han tocado mientras tanto no se quita, aunque esté vacío, y se dice', async (t) => {
  const m = await montar(t, { git: true, quedan: /\.env\.test|yarn\.lock|pnpm-lock|bunfig|copia|exclude/ })
  const { agente } = await lanzar(m, 'Escribe [pega:permiso Write package.json]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  await m.lz.restos.tranquilo()
  // El agente escribe en uno; la persona escribe en otro, toca otro, cambia otro por el suyo (también vacío) y enlaza otro.
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si' }))
  await m.hasta(fin(agente))
  const en = (n: string) => join(m.proyecto, n)
  writeFileSync(en('.env'), 'CLAVE=1\n')
  fs.utimesSync(en('.env.test'), new Date(), new Date())
  rmSync(en('yarn.lock'))
  writeFileSync(en('yarn.lock'), '')
  fs.renameSync(en('pnpm-lock.yaml'), en('x'))
  fs.renameSync(en('x'), en('pnpm-lock.yaml'))
  fs.linkSync(en('bunfig.toml'), en('copia.toml'))
  writeFileSync(join(m.proyecto, '.claude', 'settings.json'), '{}')
  fs.appendFileSync(join(m.proyecto, '.git', 'info', 'exclude'), '*.mio\n')
  dato(await m.pedir('agente.cerrar', { agente }))
  const f = m.sitios()
  assert.equal(readFileSync(en('package.json'), 'utf8'), 'contenido de pega\n')
  assert.equal(readFileSync(en('.env'), 'utf8'), 'CLAVE=1\n')
  for (const n of ['.env.test', 'yarn.lock', 'pnpm-lock.yaml', 'bunfig.toml', 'copia.toml', '.claude/settings.json']) assert.ok(f.has(`proyecto/${n}`), n)
  for (const n of ['.env.local', '.npmrc', '.yarnrc', 'package-lock.json', '.claude/agents', 'node_modules']) assert.ok(!f.has(`proyecto/${n}`), n)
  assert.equal(readFileSync(join(m.proyecto, '.git', 'info', 'exclude'), 'latin1').split('\n').slice(-2).join('|'), '*.mio|')
  assert.ok(!readFileSync(join(m.proyecto, '.git', 'info', 'exclude'), 'latin1').includes('scrub-mode'))
  const dicho = avisos(m).join('\n')
  for (const n of ['.env.test', 'yarn.lock', 'pnpm-lock.yaml', 'bunfig.toml']) assert.ok(dicho.includes(`${en(n)} (está vacío, pero alguien lo ha tocado`), `${n}: ${dicho}`)
  // Lo que tiene contenido es de alguien: no hay duda que contar.
  assert.ok(!dicho.includes('package.json') && !dicho.includes(`${en('.env')} `), dicho)
})

test('§3 K1 matan a `claude` mientras los está poniendo, antes de decir nada: los puestos a medias se quitan; un enlace roto no se sigue', async (t) => {
  const m = await montar(t, { git: true, aMedias: true, antes: ({ proyecto }) => symlinkSync('../no-esta.env', join(proyecto, '.yarnrc')) })
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.estado' && e.estado === 'muerto')
  await m.lz.restos.tranquilo()
  assert.deepEqual(m.sitios(), m.antes)
  // `claude` lo creó al otro lado del enlace, fuera del proyecto: no se toca, y se dice.
  assert.ok(existsSync(join(m.raiz, 'no-esta.env')))
  assert.ok(avisos(m).some((x) => x.includes(`${join(m.proyecto, '.yarnrc')} (es un enlace`)), avisos(m).join('\n'))
})

test('§3 K1 sin poder apuntar lo que había (disco lleno) no se lanza; y con el apunte ilegible no se quita nada de antes', async (t) => {
  const m = await montar(t, { quedan: /./ })
  const abrir = fs.openSync
  fs.openSync = ((...a: Parameters<typeof fs.openSync>) => {
    if (String(a[0]).includes('restos.json')) throw Object.assign(new Error('ENOSPC: no space left on device, open'), { code: 'ENOSPC' })
    return abrir(...a)
  }) as typeof fs.openSync
  syncBuiltinESMExports()
  try {
    assert.equal(error(await m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Hola' })), 'interno')
  } finally {
    fs.openSync = abrir
    syncBuiltinESMExports()
  }
  assert.equal(arranques(m).length, 0)
  assert.deepEqual(m.sitios(), m.antes)
  // La aplicación muere con un agente dentro y su apunte se estropea.
  const datos = join(m.raiz, 'datos-aparte')
  const { arbol } = await aplicacionQueMuere(t, m, datos, 'Cuenta [pega:tarda 20000]')
  await hastaQueNoQuede(arbol, 3000)
  writeFileSync(join(datos, 'restos.json'), '{"a medias')
  const quedo = m.sitios()
  const b = await m.nuevo(datos)
  await b.restos.tranquilo()
  assert.deepEqual(m.sitios(), quedo)
  assert.ok(readdirSync(datos).some((n) => n.startsWith('restos.json.roto-')))
})

test('§3 K1 las comprobaciones sin agente (versión, sesión, caja) corren en una carpeta propia y vacía, no en la temporal, y no queda', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  const vistas = m.pega().filter((x) => x.que === 'auth' || x.que === 'caja') as { que: string; cwd: string }[]
  assert.deepEqual(vistas.map((x) => x.que).sort(), ['auth', 'caja'])
  for (const x of vistas) {
    assert.equal(join(x.cwd, '..'), m.datos)
    assert.equal(existsSync(x.cwd), false)
  }
  assert.deepEqual(readdirSync(m.datos).filter((n) => n.startsWith('vacia')), [])
})

test('§2.2 K9 sin bubblewrap no se lanza: sin_claude, por qué y qué instalar; la cuenta sí dice su sesión; y al instalarlo, se lanza', async (t) => {
  const m = await montar(t, { sinCaja: true })
  for (const cuenta of ['suscripcion', dato<{ id: string }>(await m.pedir('cuenta.guardar', { nombre: 'Clave', clave_api: CLAVE })).id]) {
    const r = await m.pedir('agente.lanzar', { cuenta, perfil: PERFIL, encargo: 'Hola' })
    assert.equal(error(r), 'sin_claude')
    assert.match((r as { error: { texto: string } }).error.texto, /Falta bubblewrap.*sudo apt install bubblewrap socat/)
  }
  const e = dato<{ sesion: boolean; falta: { codigo: string; texto: string } }>(await m.pedir('cuenta.estado', { cuenta: 'suscripcion' }))
  assert.deepEqual([e.sesion, e.falta.codigo], [true, 'sin_claude'])
  assert.match(e.falta.texto, /sudo apt install bubblewrap socat/)
  assert.equal(arranques(m).length, 0)
  assert.deepEqual(m.sitios(), m.antes)
  const conf = join(m.raiz, 'pega.json')
  writeFileSync(conf, JSON.stringify({ ...JSON.parse(readFileSync(conf, 'utf8')) as object, sinCaja: false }))
  const { agente } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
})

test('§3 K8 el disco del proyecto deja de contestar: la aplicación sigue, y lo que lo necesita dice que no contesta', async (t) => {
  const guion = join(mkdtempSync(join(tmpdir(), 'disco-')), 'disco.sh')
  // Mientras exista `parado`, el proceso que mira el disco se queda colgado.
  writeFileSync(guion, `#!/bin/sh\nwhile [ -e '${guion}.parado' ]; do sleep 0.05; done\nexec '${process.execPath}' '${DISCO.args[0]}'\n`)
  chmodSync(guion, 0o755)
  const m = await montar(t, { disco: { orden: guion, args: [], env: { PATH: process.env.PATH ?? '' } }, plazoDiscoMs: 3000 })
  t.after(() => rmSync(join(guion, '..'), { recursive: true, force: true }))
  const { agente, sesion } = await lanzar(m, 'Hola')
  await m.hasta(fin(agente))
  writeFileSync(`${guion}.parado`, '')
  // El disco vuelve solo a los 30 s: si la aplicación espera a eso, los asertos de abajo lo ven (y la prueba acaba).
  setTimeout(() => rmSync(`${guion}.parado`, { force: true }), 30_000).unref()
  // El reloj de la aplicación no se para mientras se espera.
  let mayor = 0
  let antes = performance.now()
  const reloj = setInterval(() => { const x = performance.now(); mayor = Math.max(mayor, x - antes); antes = x }, 10)
  reloj.unref()
  // Lo que ya se miró al abrirlo vale: ni se lista ni se lee el historial más tarde por eso.
  const t0 = performance.now()
  assert.equal(dato<{ vivos: unknown[] }>(await m.pedir('agentes.listar')).vivos.length, 1)
  dato(await m.pedir('sesion.historial', { sesion, desde: 1 }))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' }))
  assert.ok(performance.now() - t0 < 500)
  await m.hasta(fin(agente, 2))
  for (const r of await Promise.all([m.pedir('catalogo.listar'), m.pedir('agente.lanzar', { cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Otro' })])) {
    assert.equal(error(r), 'interno')
    assert.match((r as { error: { texto: string } }).error.texto, /El disco del proyecto no contesta/)
  }
  // Otro proyecto, en un disco que no contesta desde el principio.
  m.abierto.carpeta = m.estado
  assert.match((await m.pedir('agentes.listar') as { error: { texto: string } }).error.texto, /no contesta/)
  m.abierto.carpeta = m.proyecto
  // Cerrar un agente no espera más que el plazo; lo suyo se quita cuando vuelve.
  dato(await m.pedir('agente.cerrar', { agente }))
  assert.ok(m.sitios().has('proyecto/package.json'))
  clearInterval(reloj)
  assert.ok(mayor < 250, `la aplicación se paró ${Math.round(mayor)} ms`)
  assert.ok(existsSync(`${guion}.parado`), 'la aplicación no ha esperado a que el disco volviera')
  rmSync(`${guion}.parado`)
  const otro = await lanzar(m, 'Vuelve')
  await m.hasta(fin(otro.agente))
  dato(await m.pedir('agente.cerrar', { agente: otro.agente }))
  assert.deepEqual(m.sitios(), m.antes)
})

// ---------------------------------------------------------------- lo que no se promete y lo que sí (K7, K10), y permisos

test('§2.5 K7 si la llamada que quedó a medias costó más que ninguna otra, la cuenta se queda corta: la sesión no sigue y el aviso no promete lo contrario', async (t) => {
  const m = await montar(t, { terco: true })
  const { agente, sesion } = await lanzar(m, 'Uno [pega:coste 0.3]', { topes: { gasto_usd: 1 } })
  const f1 = await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: 'Lee mucho [pega:coste 16.54] [pega:tarda 20000]' }))
  await m.hasta((e) => e.tipo === 'agente.texto_parcial' && e.n > f1.n)
  dato(await m.pedir('agente.parar', { agente }))
  // Lo medido con `claude` de verdad (S11): 16,84 cobrados con la cuenta en 1,30.
  assert.ok(Math.abs(fichaDe(m.datos, sesion).coste - 1.3) < 1e-9)
  assert.ok(gastoReal(m) > 16)
  const dicho = m.eventos.flatMap((e) => (e.tipo === 'agente.error' ? [e.texto] : e.tipo === 'agente.estado' && e.motivo ? [e.motivo] : []))
  assert.ok(dicho.some((x) => /no se sabe.*pudo costar más que eso.*ha gastado más de lo que se enseña aquí/.test(x)), dicho.join('\n'))
  const r = await m.pedir('agente.mensaje', { agente, texto: 'Sigue' })
  assert.equal(error(r), 'tope')
  for (const x of [...dicho, JSON.stringify(r)]) assert.ok(!/por arriba|como mucho|nunca de menos/.test(x), x)
})

test('§2.3 K10 el filtro por nombre no es la defensa: un rodeo con «recordar» pasa sin preguntar; lo que no cambia es que todo agente arranca encerrado, donde otro `claude` no ve la cuenta', async (t) => {
  // Aunque quien abre la aplicación la traiga apagada en su entorno.
  const suyo = process.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB
  process.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB = '0'
  t.after(() => { if (suyo === undefined) delete process.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB; else process.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB = suyo })
  const m = await montar(t)
  const { id } = dato<{ id: string }>(await m.pedir('cuenta.guardar', { nombre: 'Clave', clave_api: CLAVE }))
  for (const cuenta of ['suscripcion', id]) {
    const { agente, sesion } = await lanzar(m, '[pega:bash ls]', { cuenta })
    const p = await m.hasta((e) => e.agente === agente && e.tipo === 'permiso.pedido')
    dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'si', recordar_en_sesion: true }))
    await m.hasta(fin(agente))
    dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:bash c=cla; ~/.local/bin/${c}ude -p hola]' }))
    await m.hasta(fin(agente, 2))
    assert.equal(m.eventos.filter((e) => e.agente === agente && e.tipo === 'permiso.pedido').length, 1, 'el rodeo no pregunta')
    // Y por los tres caminos por los que arranca un proceso: lanzar, seguir tras parar y retomar.
    dato(await m.pedir('agente.mensaje', { agente, texto: 'Cuenta [pega:tarda 20000]' }))
    await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial' && /^1, /.test(e.texto))
    dato(await m.pedir('agente.parar', { agente }))
    dato(await m.pedir('agente.mensaje', { agente, texto: 'Sigue' }))
    await m.hasta(fin(agente, 4))
    dato(await m.pedir('agente.cerrar', { agente }))
    const otra = dato<{ agente: string }>(await m.pedir('agente.retomar', { sesion, cuenta }))
    dato(await m.pedir('agente.mensaje', { agente: otra.agente, texto: 'Otra' }))
    await m.hasta(fin(otra.agente))
    dato(await m.pedir('agente.cerrar', { agente: otra.agente }))
  }
  const arr = arranques(m)
  assert.equal(arr.length, 6)
  for (const a of arr) {
    assert.equal(a.env.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, '1')
    // Nada de lo que se le pasa afloja la caja.
    assert.ok(!a.argv.some((x) => /sandbox|dangerously|^--allow/i.test(x)), a.argv.join(' '))
  }
})

/** Varias peticiones de permiso a la vez en nombre de un agente, por el socket de su relevo: cada una, con lo que se le conteste. */
function pedirPorElRelevo(m: Montaje, agente: string) {
  const env = (JSON.parse(readFileSync(join(m.datos, 'agentes', agente, 'mcp.json'), 'utf8')) as { mcpServers: Record<string, { env: Record<string, string> }> }).mcpServers.talos_permisos!.env
  return (herramienta: string, input: Record<string, unknown>) => {
    const r = { contestado: null as { behavior: string } | null }
    const s = connect(env.TALOS_RELEVO_SOCKET!)
    let buf = ''
    s.on('connect', () => s.write(`${JSON.stringify({ ficha: env.TALOS_RELEVO_FICHA, args: { tool_name: herramienta, input } })}\n`))
    s.on('data', (d) => { buf += d })
    s.on('close', () => { if (buf !== '') r.contestado = (JSON.parse(buf) as { resultado: { behavior: string } }).resultado })
    s.on('error', () => undefined)
    return r
  }
}

test('§2.3 con varias peticiones a la vez, la respuesta va a la que se contesta: ni a la última ni a otra de la misma herramienta', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, 'Espera [pega:tarda 20000]')
  await m.hasta((e) => e.agente === agente && e.tipo === 'agente.texto_parcial')
  const pedir = pedirPorElRelevo(m, agente)
  const pedidas = () => m.eventos.flatMap((e) => (e.tipo === 'permiso.pedido' ? [e] : []))
  const r: ReturnType<typeof pedir>[] = []
  for (const [i, o] of ['uno', 'dos', 'tres'].entries()) {
    r.push(pedir('Bash', { command: `echo ${o}` }))
    await m.hasta((e) => e.tipo === 'permiso.pedido' && pedidas().length === i + 1)
  }
  const la = (o: string) => pedidas().find((e) => e.entrada.includes(o))!.peticion
  dato(await m.pedir('permiso.responder', { peticion: la('uno'), decision: 'si' }))
  for (let i = 0; i < 100 && !r[0]!.contestado; i++) await dormir(10)
  await dormir(100)
  assert.deepEqual(r.map((x) => x.contestado?.behavior ?? null), ['allow', null, null])
  dato(await m.pedir('permiso.responder', { peticion: la('dos'), decision: 'no' }))
  for (let i = 0; i < 100 && !r[1]!.contestado; i++) await dormir(10)
  await dormir(100)
  assert.deepEqual(r.map((x) => x.contestado?.behavior ?? null), ['allow', 'deny', null])
  const l = dato<{ vivos: { pendientes: { peticion: string }[] }[] }>(await m.pedir('agentes.listar'))
  assert.deepEqual(l.vivos[0]!.pendientes.map((x) => x.peticion), [la('tres')])
})

test('§2.3 «no» con «recordar en esta sesión» no recuerda nada: la siguiente vez se vuelve a preguntar, y nada se escribe solo', async (t) => {
  const m = await montar(t)
  const { agente } = await lanzar(m, '[pega:permiso Write g.txt]')
  const p = await m.hasta((e) => e.tipo === 'permiso.pedido')
  dato(await m.pedir('permiso.responder', { peticion: peticion(p), decision: 'no', recordar_en_sesion: true }))
  await m.hasta(fin(agente))
  dato(await m.pedir('agente.mensaje', { agente, texto: '[pega:permiso Write h.txt]' }))
  const q = await m.hasta((e) => e.tipo === 'permiso.pedido' && e.n > p.n)
  assert.ok(q.tipo === 'permiso.pedido' && q.herramienta === 'Write')
  assert.equal(existsSync(join(m.proyecto, 'h.txt')), false)
  assert.equal(existsSync(join(m.proyecto, 'g.txt')), false)
})
