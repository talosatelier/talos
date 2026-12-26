// Motor (MOTOR.md §3 y §4), el proceso entero por `talos-motor/1`, sin red: proveedores de pega de los dos protocolos y un
// `talos-mcp` de pega. Recorrido: encargo → escribe un STEP (con permiso) → pide una prueba de TALOS → recibe el recibo. Además:
// lo negado sin preguntar, «recordar», parar, topes de vueltas y de gasto, contexto al 85 %, reintentos, la clave que no vale,
// sesión en disco y retomar, sin encierro no arranca, y la clave no aparece en el entorno ni en los argumentos de nadie.
import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { createServer, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { BWRAP, sinBwrap } from '../bwrap.ts'
import { anthropic, openai, proveedorPega, type Pega } from '../motor-pega.ts'
import { miles } from '../../src/idioma/idioma.ts'

const AQUI = dirname(fileURLToPath(import.meta.url))
const MOTOR = join(AQUI, '..', '..', 'electron', 'motor', 'motor.ts')
const MCP_PEGA = join(AQUI, '..', 'motor-talos-mcp-pega.mjs')
const CLAVE = 'sk-prueba-SECRETA-0123456789'
const PNG = Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201e5274d6e0000000049454e44ae426082', 'hex')

type Ev = Record<string, unknown> & { tipo: string }

class Motor {
  readonly h: ChildProcess
  readonly eventos: Ev[] = []
  readonly registro: string[] = []
  private resto = ''
  private avisar: (() => void) | null = null
  readonly salida: Promise<number | null>

  constructor(env: Record<string, string> = {}) {
    this.h = spawn(process.execPath, [MOTOR], { stdio: ['pipe', 'pipe', 'pipe'], env: { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: process.env.HOME ?? '/tmp', TALOS_ENGINE_BASE_WAIT_MS: '10', TALOS_APP_LANGUAGE: 'es', ...env } })
    this.h.stdout!.setEncoding('utf8').on('data', (d: string) => {
      this.resto += d
      for (let i = this.resto.indexOf('\n'); i >= 0; i = this.resto.indexOf('\n')) {
        const l = this.resto.slice(0, i)
        this.resto = this.resto.slice(i + 1)
        this.eventos.push(JSON.parse(l) as Ev)
      }
      this.avisar?.()
    })
    this.h.stderr!.setEncoding('utf8').on('data', (d: string) => this.registro.push(d))
    this.salida = new Promise((ok) => this.h.on('exit', (c) => ok(c)))
  }

  mandar(o: unknown): void {
    this.h.stdin!.write(`${JSON.stringify(o)}\n`)
  }

  /** Espera al primer evento (desde `desde`) que cumpla `f`. */
  async esperar(f: (e: Ev) => boolean, desde = 0, ms = 15_000): Promise<Ev> {
    const fin = Date.now() + ms
    for (;;) {
      const e = this.eventos.slice(desde).find(f)
      if (e) return e
      if (Date.now() > fin) throw new Error(`no llega el evento; llegaron: ${JSON.stringify(this.eventos.map((x) => x.tipo === 'error' ? `${x.tipo}:${x.codigo}` : x.tipo))}\n${this.registro.join('')}`)
      await new Promise<void>((ok) => {
        const t = setTimeout(ok, 100)
        this.avisar = () => { clearTimeout(t); ok() }
      })
    }
  }

  /** Espera el fin de la respuesta número `n` (desde 1). */
  async finDeRespuesta(n = 1): Promise<Ev> {
    await this.esperar(() => this.eventos.filter((e) => e.tipo === 'fin_respuesta').length >= n)
    return this.eventos.filter((e) => e.tipo === 'fin_respuesta')[n - 1]!
  }

  de(tipo: string): Ev[] {
    return this.eventos.filter((e) => e.tipo === tipo)
  }
}

interface Montaje {
  raiz: string
  proyecto: string
  estado: string
  datos: string
  pega: Pega
  empezar: (o?: Record<string, unknown>) => Record<string, unknown>
  lanzar: (o?: Record<string, unknown>, env?: Record<string, string>) => Motor
}

async function montar(t: { after: (f: () => unknown) => void }, protocolo: 'anthropic' | 'openai' = 'anthropic'): Promise<Montaje> {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-rec-')))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'state')
  const datos = join(raiz, 'datos', 'ses_1')
  mkdirSync(proyecto, { recursive: true })
  mkdirSync(estado, { recursive: true })
  writeFileSync(join(proyecto, 'PROJECT.md'), '# Encargo\nUna base de 40 mm.\n')
  const pega = await proveedorPega()
  const motores: Motor[] = []
  t.after(async () => {
    for (const m of motores) m.h.kill('SIGKILL')
    await pega.cerrar()
    rmSync(raiz, { recursive: true, force: true })
  })
  const empezar = (o: Record<string, unknown> = {}) => ({
    tipo: 'empezar', sesion: 'ses_1', retomar: false, proyecto, estado, datos,
    proveedor: { protocolo, url: protocolo === 'openai' ? `${pega.url}/v1` : pega.url, modelo: 'modelo-pega', contexto: 200_000, imagenes: true, precio_usd_mtok: { entrada: 3, salida: 15, cache_leida: 0.3 }, cabecera: null },
    clave: CLAVE, instrucciones: 'Eres el agente de pruebas de TALOS.',
    herramientas_talos: { orden: process.execPath, args: [MCP_PEGA], env: { TALOS_STATE: estado, TALOS_FAKE_ENV: join(raiz, 'entorno-mcp.json') } },
    topes: { vueltas: 20, gasto_usd: 5 }, permisos: 'normal', encierro: { programa: BWRAP },
    ...o,
  })
  const lanzar = (o: Record<string, unknown> = {}, env: Record<string, string> = {}) => {
    const m = new Motor(env)
    motores.push(m)
    m.mandar(empezar(o))
    return m
  }
  return { raiz, proyecto, estado, datos, pega, empezar, lanzar }
}

const STEP = 'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n'

test('recorrido (Anthropic): encargo → escribe el STEP con permiso → prueba de TALOS → recibe el recibo; tokens, gasto, sesión', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ texto: 'Escribo la base.', herramientas: [{ id: 'toolu_e', nombre: 'escribir', entrada: { ruta: 'parts/base.step', contenido: STEP } }], uso: { entrada: 1000, salida: 200 } }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_p', nombre: 'mcp__talos__probar', entrada: { base_folder: m.proyecto, part: 'parts/base.step' } }], uso: { entrada: 1300, salida: 60 } }) },
    { trozos: anthropic({ texto: 'La base pasa la prueba (recibo rec_1).', uso: { entrada: 1500, salida: 30 } }) },
  )
  const mo = m.lanzar()
  const inicio = await mo.esperar((e) => e.tipo === 'inicio')
  assert.deepEqual(inicio.herramientas, ['leer', 'listar', 'buscar', 'escribir', 'editar', 'terminal', 'ver_imagen', 'mcp__talos__probar'])
  assert.deepEqual(inicio.mcp, [{ nombre: 'talos', estado: 'conectado' }])
  assert.equal(inicio.protocolo, 'talos-motor/1')
  assert.equal(inicio.tope_gasto, true)
  mo.mandar({ tipo: 'mensaje', texto: 'Diseña la base de PROJECT.md y pruébala.', fotos: [] })
  const pedido = await mo.esperar((e) => e.tipo === 'permiso.pedido')
  assert.equal(pedido.herramienta, 'escribir')
  assert.deepEqual(JSON.parse(pedido.entrada as string), { ruta: 'parts/base.step', contenido: STEP }, 'lo que se enseña es lo que se ejecuta')
  assert.equal(existsSync(join(m.proyecto, 'parts', 'base.step')), false, 'sin permiso, no se escribe')
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_permiso')
  mo.mandar({ tipo: 'permiso', peticion: pedido.peticion, decision: 'si', recordar: false })
  const fin = await mo.finDeRespuesta()
  assert.equal(fin.como, 'fin')
  assert.equal(readFileSync(join(m.proyecto, 'parts', 'base.step'), 'utf8'), STEP)
  const recibo = JSON.parse(readFileSync(join(m.estado, 'receipts', 'rec_1.json'), 'utf8'))
  assert.equal(recibo.verdict, 'passes')
  const resultados = mo.de('resultado')
  assert.equal(resultados.length, 2)
  assert.equal(resultados[1]!.error, false)
  assert.match(resultados[1]!.contenido as string, /"verdict":"passes"/)
  // El modelo recibe el recibo en la tercera llamada, como tool_result del mcp__talos__probar.
  const ms = m.pega.peticiones[2]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  const tr = ms.at(-1)!.content[0]!
  assert.equal(tr.type, 'tool_result')
  assert.equal(tr.tool_use_id, 'toolu_p')
  assert.match(JSON.stringify(tr.content), /rec_1/)
  assert.ok(JSON.stringify(tr.content).includes(recibo.fingerprint))
  // Lo que se cuenta.
  assert.deepEqual(fin.tokens, { entrada: 3800, salida: 290, cache_leida: 0, cache_creada: 0 })
  assert.equal(fin.coste_de, 'precio_de_la_lista')
  assert.ok(Math.abs((fin.coste_usd as number) - (3800 * 3 + 290 * 15) / 1e6) < 1e-12)
  assert.equal(fin.vueltas, 3)
  assert.deepEqual(fin.negados, [])
  assert.deepEqual(mo.de('contexto').at(-1), { tipo: 'contexto', usado: 1530, maximo: 200_000 })
  assert.equal(mo.de('texto').map((e) => e.texto).join('|'), 'Escribo la base.|La base pasa la prueba (recibo rec_1).')
  assert.equal(mo.de('texto_parcial').map((e) => e.texto).join(''), 'Escribo la base.La base pasa la prueba (recibo rec_1).')
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_mensaje', mo.eventos.indexOf(fin))
  // Sesión en disco: cabecera, persona, 3 del modelo, 2 de herramientas, 3 llamadas y el fin.
  const lineas = readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l) as { tipo: string; m?: { rol: string } })
  assert.deepEqual(lineas.map((l) => l.m?.rol ?? l.tipo), ['cabecera', 'persona', 'llamada', 'modelo', 'herramientas', 'llamada', 'modelo', 'herramientas', 'llamada', 'modelo', 'fin'])
  assert.ok(!readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').includes(CLAVE))
  // La clave no está en el entorno ni en los argumentos del motor ni de talos-mcp; sí llegó al proveedor.
  for (const f of ['environ', 'cmdline']) assert.ok(!readFileSync(`/proc/${mo.h.pid}/${f}`).toString('latin1').includes(CLAVE), `motor: ${f}`)
  assert.ok(!readFileSync(join(m.raiz, 'entorno-mcp.json'), 'utf8').includes(CLAVE), 'talos-mcp lleva la clave')
  assert.deepEqual(JSON.parse(readFileSync(join(m.raiz, 'entorno-mcp.json'), 'utf8')).args, ['--root', m.proyecto])
  assert.equal(m.pega.peticiones[0]!.cabeceras['x-api-key'], CLAVE)
  mo.mandar({ tipo: 'salir' })
  assert.equal(await mo.salida, 0)
})

test('recorrido (OpenAI): argumentos mal formados → error al modelo, que lo repite bien; prueba de TALOS y recibo', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  writeFileSync(join(m.proyecto, 'base.step'), STEP)
  m.pega.meter(
    { trozos: openai({ llamadas: [{ id: 'call_1', nombre: 'mcp__talos__probar', args: `{"base_folder": "${m.proyecto}", "part": ` }] }) },
    { trozos: openai({ llamadas: [{ id: 'call_2', nombre: 'mcp__talos__probar', args: JSON.stringify({ base_folder: m.proyecto, part: 'base.step' }) }] }) },
    { trozos: openai({ texto: 'Pasa.', uso: { entrada: 500, salida: 5, coste: 0.002 } }) },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'Prueba base.step', fotos: [] })
  const fin = await mo.finDeRespuesta()
  assert.equal(fin.como, 'fin')
  const r = mo.de('resultado')
  assert.equal(r[0]!.error, true)
  assert.match(r[0]!.contenido as string, /are not valid JSON/)
  assert.equal(r[1]!.error, false)
  assert.match(r[1]!.contenido as string, /rec_1/)
  const ms = m.pega.peticiones[1]!.cuerpo.messages as Record<string, unknown>[]
  assert.deepEqual(ms.slice(-2).map((x) => x.role), ['assistant', 'tool'])
  assert.equal((ms.at(-2)!.tool_calls as { function: { arguments: string } }[])[0]!.function.arguments, '{}', 'lo mal formado vuelve como objeto vacío')
  assert.match(ms.at(-1)!.content as string, /are not valid JSON/)
  assert.equal(m.pega.peticiones[0]!.cabeceras.authorization, `Bearer ${CLAVE}`)
  // Dos llamadas por la lista y una con el coste del proveedor: se suman; vale la lista.
  assert.equal(fin.coste_de, 'precio_de_la_lista')
})

test('permisos: lo negado no se pregunta; «no» llega al modelo; «recordar» vale para esa herramienta, no si nombra a claude', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ herramientas: [
      { id: 'toolu_1', nombre: 'escribir', entrada: { ruta: join(m.estado, 'receipts', 'falso.json'), contenido: '{}' } },
      { id: 'toolu_2', nombre: 'leer', entrada: { ruta: '/etc/passwd' } },
      { id: 'toolu_3', nombre: 'terminal', entrada: { orden: 'rm -rf piezas' } },
    ] }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_4', nombre: 'terminal', entrada: { orden: 'echo uno > uno.txt' } }] }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_5', nombre: 'terminal', entrada: { orden: 'echo dos > dos.txt' } }] }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_6', nombre: 'terminal', entrada: { orden: 'claude -p hola' } }] }) },
    { trozos: anthropic({ texto: 'vale' }) },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'haz cosas', fotos: [] })
  const p1 = await mo.esperar((e) => e.tipo === 'permiso.pedido')
  assert.equal(p1.herramienta, 'terminal', 'lo negado (estado, fuera) no se pregunta')
  mo.mandar({ tipo: 'permiso', peticion: p1.peticion, decision: 'no', motivo: 'no borres', recordar: false })
  const p2 = await mo.esperar((e) => e.tipo === 'permiso.pedido' && e.peticion !== p1.peticion)
  mo.mandar({ tipo: 'permiso', peticion: p2.peticion, decision: 'si', recordar: true })
  const p3 = await mo.esperar((e) => e.tipo === 'permiso.pedido' && e.peticion !== p1.peticion && e.peticion !== p2.peticion)
  assert.match(p3.entrada as string, /claude -p hola/, 'la segunda orden pasó sola (recordada); la que nombra a claude, no')
  mo.mandar({ tipo: 'permiso', peticion: p3.peticion, decision: 'no', recordar: false })
  const fin = await mo.finDeRespuesta()
  assert.deepEqual(fin.negados, ['escribir', 'leer', 'terminal', 'terminal'])
  const r = mo.de('resultado').map((x) => x.contenido as string)
  assert.match(r[0]!, /is read, not written/)
  assert.match(r[1]!, /Outside the project folder/)
  assert.match(r[2]!, /The person said no: no borres/)
  assert.equal(existsSync(join(m.estado, 'receipts', 'falso.json')), false)
  assert.equal(readFileSync(join(m.proyecto, 'uno.txt'), 'utf8'), 'uno\n')
  assert.equal(readFileSync(join(m.proyecto, 'dos.txt'), 'utf8'), 'dos\n')
  assert.equal(mo.de('permiso.pedido').length, 3)
  // Al modelo le llega el «no» como error del tool_result.
  const ms = m.pega.peticiones[1]!.cuerpo.messages as { content: Record<string, unknown>[] }[]
  assert.deepEqual(ms.at(-1)!.content.map((b) => b.is_error), [true, true, true])
})

test('parar: corta la respuesta en curso y la sesión sigue; parar con un permiso pendiente lo retira', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ texto: 'Esto va a ser muy largo y muy lento '.repeat(20) }), lento: 150 },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_t', nombre: 'terminal', entrada: { orden: 'ls' } }] }) },
    { trozos: anthropic({ texto: 'seguimos' }) },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'cuéntame', fotos: [] })
  await mo.esperar((e) => e.tipo === 'texto_parcial')
  mo.mandar({ tipo: 'parar' })
  const f1 = await mo.finDeRespuesta(1)
  assert.equal(f1.como, 'parado')
  // Lo que el proveedor ya había empezado a contestar se cobra: cuenta en el gasto, sin aviso de corte (lo ha parado la persona).
  assert.ok((f1.coste_usd as number) > 0, `coste ${f1.coste_usd}`)
  assert.equal(mo.de('error').filter((e) => e.codigo === 'cobrado_sin_respuesta').length, 0)
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_mensaje' && e.motivo === 'parado')
  mo.mandar({ tipo: 'mensaje', texto: 'mira la carpeta', fotos: [] })
  const p = await mo.esperar((e) => e.tipo === 'permiso.pedido')
  mo.mandar({ tipo: 'parar' })
  const ret = await mo.esperar((e) => e.tipo === 'permiso.retirado')
  assert.equal(ret.peticion, p.peticion)
  const f2 = await mo.finDeRespuesta(2)
  assert.equal(f2.como, 'parado')
  mo.mandar({ tipo: 'permiso', peticion: p.peticion, decision: 'si', recordar: false })
  await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'no_existe')
  mo.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  const f3 = await mo.finDeRespuesta(3)
  assert.equal(f3.como, 'fin')
  // La conversación sigue siendo válida: la llamada parada tiene su resultado («parado») antes del mensaje nuevo.
  const ms = m.pega.peticiones[2]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  const ultimo = ms.at(-1)!.content
  assert.equal(ultimo[0]!.type, 'tool_result')
  assert.match(JSON.stringify(ultimo[0]!.content), /stopped the agent/)
  assert.deepEqual(ultimo.at(-1), { type: 'text', text: 'sigue' })
})

test('topes: de vueltas; de gasto mirado antes de llamar (no sale la petición); sin precio, solo vueltas y se dice', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }] }) })
  const a = m.lanzar({ topes: { vueltas: 1, gasto_usd: 5 } })
  a.mandar({ tipo: 'mensaje', texto: 'lee', fotos: [] })
  const fa = await a.finDeRespuesta()
  assert.equal(fa.como, 'tope_vueltas')
  assert.match((await a.esperar((e) => e.tipo === 'error' && e.codigo === 'tope')).texto as string, /1 llamadas/)
  assert.equal(m.pega.peticiones.length, 1)
  // Gasto: la peor llamada (32 000 de salida a 15 USD/Mtok = 0,48 USD) no cabe en 0,10.
  const b = m.lanzar({ sesion: 'ses_2', datos: join(m.raiz, 'datos', 'ses_2'), topes: { vueltas: 20, gasto_usd: 0.1 } })
  b.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  const fb = await b.finDeRespuesta()
  assert.equal(fb.como, 'tope_gasto')
  assert.equal(m.pega.peticiones.length, 1, 'no se llama si la peor llamada pasa del tope')
  // Sin precio: se avisa al empezar y el tope de gasto no para.
  m.pega.meter({ trozos: anthropic({ texto: 'hola' }) })
  const c = m.lanzar({ sesion: 'ses_3', datos: join(m.raiz, 'datos', 'ses_3'), topes: { vueltas: 20, gasto_usd: 0 }, proveedor: { ...(m.empezar().proveedor as object), precio_usd_mtok: { entrada: null, salida: null, cache_leida: null } } })
  const ini = await c.esperar((e) => e.tipo === 'inicio')
  assert.equal(ini.tope_gasto, false)
  await c.esperar((e) => e.tipo === 'error' && e.codigo === 'sin_precio')
  c.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  const fc = await c.finDeRespuesta()
  assert.equal(fc.como, 'fin')
  assert.equal(fc.coste_usd, null)
  assert.equal(fc.coste_de, 'desconocido')
})

test('contexto: al 85 % de la ventana el motor para, lo dice y no admite más mensajes', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ herramientas: [{ id: 'toolu_k', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }], uso: { entrada: 5000, salida: 100 } }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }], uso: { entrada: 8600, salida: 100 } }) },
  )
  const mo = m.lanzar({ proveedor: { ...(m.empezar().proveedor as object), contexto: 10_000 } })
  mo.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  const f = await mo.finDeRespuesta()
  assert.equal(f.como, 'contexto')
  assert.match(mo.de('resultado')[1]!.contenido as string, /context is almost full/, 'la herramienta pedida no se hace')
  await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'contexto')
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'terminado')
  const n = mo.eventos.length
  mo.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'contexto', n)
  assert.equal(m.pega.peticiones.length, 2)
})

test('fallos del proveedor: 429 y corte a mitad se reintentan (y lo cobrado a medias se cuenta y se dice); 401 para sin reintentar', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { estado: 429, cabeceras: { 'retry-after': '0' }, cuerpo: '{"type":"error","error":{"type":"rate_limit_error","message":"despacio"}}' },
    { trozos: anthropic({ texto: 'hola hola hola', uso: { entrada: 10_000, salida: 10 } }), cortarTras: 3 },
    { trozos: anthropic({ texto: 'hola', uso: { entrada: 10_000, salida: 10 } }) },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  const f = await mo.finDeRespuesta()
  assert.equal(f.como, 'fin')
  assert.equal(mo.de('error').filter((e) => e.codigo === 'reintento').length, 2)
  assert.match((await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'cobrado_sin_respuesta')).texto as string, /pudo cobrarse \(unos 0\.0300 USD/)
  // Lo cortado: 10 000 de entrada y el token de salida que dice el message_start.
  assert.ok(Math.abs((f.coste_usd as number) - (2 * 10_000 * 3 + (10 + 1) * 15) / 1e6) < 1e-9, `coste ${f.coste_usd}`)
  assert.equal(m.pega.peticiones.length, 3)
  // 401: para, lo dice, no reintenta y el agente queda terminado.
  m.pega.meter({ estado: 401, cuerpo: `{"type":"error","error":{"type":"authentication_error","message":"bad key ${CLAVE}"}}` })
  mo.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  const f2 = await mo.finDeRespuesta(2)
  assert.equal(f2.como, 'error')
  const e = await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'clave')
  assert.ok(!(e.texto as string).includes(CLAVE))
  await mo.esperar((x) => x.tipo === 'estado' && x.estado === 'terminado')
  assert.equal(m.pega.peticiones.length, 4)
})

test('H12: un trozo de la clave en lo que contesta el proveedor no sale del motor (ni en un 400 ni en un 401)', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const trozo = CLAVE.slice(0, 16)
  const cola = CLAVE.slice(-12)
  m.pega.meter(
    { estado: 400, cuerpo: `{"type":"error","error":{"type":"invalid_request_error","message":"key ${trozo}... is not allowed for this model"}}` },
    { estado: 401, cuerpo: `{"type":"error","error":{"type":"authentication_error","message":"invalid key ending ...${cola}"}}` },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  await mo.finDeRespuesta()
  mo.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  await mo.finDeRespuesta(2)
  await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'clave')
  const dicho = JSON.stringify(mo.eventos)
  assert.ok(!dicho.includes(trozo) && !dicho.includes(cola), dicho)
  assert.equal(mo.de('error').filter((e) => /\[clave\]/.test(String(e.texto))).length, 2)
})

test('respuesta vacía (Qwen en Ollama): si el modelo solo piensa, el motor lo dice en llano y no guarda un mensaje del modelo vacío; los dos protocolos', { skip: sinBwrap }, async (t) => {
  for (const protocolo of ['anthropic', 'openai'] as const) {
    const m = await montar(t, protocolo)
    m.pega.meter(
      protocolo === 'anthropic'
        ? { trozos: anthropic({ pensamiento: { texto: 'Okay, let me think about the arm...', firma: '' }, uso: { entrada: 7347, salida: 841 } }) }
        : { trozos: openai({ razonamiento: { texto: 'Okay, let me think about the arm...', campo: 'reasoning' }, uso: { entrada: 7347, salida: 841 } }) },
      protocolo === 'anthropic' ? { trozos: anthropic({ texto: 'Ahora sí.' }) } : { trozos: openai({ texto: 'Ahora sí.' }) },
    )
    const mo = m.lanzar()
    mo.mandar({ tipo: 'mensaje', texto: 'Diseña el brazo.', fotos: [] })
    const f = await mo.finDeRespuesta()
    const aviso = mo.de('error').find((e) => e.codigo === 'aviso' && /no ha contestado nada/.test(String(e.texto)))
    assert.ok(aviso, `${protocolo}: ${JSON.stringify(mo.eventos)}`)
    assert.match(String(aviso.texto), /841 tokens/)
    assert.equal(f.vueltas, 1)
    const modelo = () => readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l) as { tipo: string; m?: { rol: string } }).filter((l) => l.m?.rol === 'modelo')
    assert.equal(modelo().length, 0, `${protocolo}: no se guarda un mensaje del modelo vacío`)
    // Lo que costó sí se apunta.
    assert.ok(readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').includes('"salida":841'))
    mo.mandar({ tipo: 'mensaje', texto: '¿Y bien?', fotos: [] })
    await mo.finDeRespuesta(2)
    const enviados = m.pega.peticiones[1]!.cuerpo.messages as { role: string }[]
    assert.equal(enviados.filter((x) => x.role === 'assistant').length, 0, `${protocolo}: ${JSON.stringify(enviados)}`)
    assert.equal(modelo().length, 1)
    assert.equal(mo.de('error').filter((e) => /no ha contestado nada/.test(String(e.texto))).length, 1)
  }
})

test('sesión: salir guarda y sale con 0; retomar sigue la conversación con lo guardado; una foto del mensaje llega como imagen', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  mkdirSync(join(m.proyecto, 'photos'))
  writeFileSync(join(m.proyecto, 'photos', 'boceto.png'), PNG)
  m.pega.meter({ trozos: anthropic({ texto: 'Veo el boceto.' }) })
  const a = m.lanzar()
  a.mandar({ tipo: 'mensaje', texto: 'mira', fotos: [{ ruta: 'photos/boceto.png', tipo: 'image/png', comentario: 'la pata, más gruesa' }] })
  await a.finDeRespuesta()
  const c0 = m.pega.peticiones[0]!.cuerpo.messages as { content: Record<string, unknown>[] }[]
  assert.deepEqual(c0[0]!.content.map((b) => b.type), ['text', 'text', 'image'])
  assert.match(c0[0]!.content[1]!.text as string, /la pata, más gruesa/)
  assert.equal((c0[0]!.content[2]!.source as { data: string }).data, PNG.toString('base64'))
  a.mandar({ tipo: 'salir' })
  assert.equal(await a.salida, 0)
  // Sin retomar, en la misma carpeta: no se pisa.
  const x = m.lanzar()
  assert.equal(await x.salida, 3)
  assert.ok(x.de('error').some((e) => /retomar/.test(e.texto as string)))
  m.pega.meter({ trozos: anthropic({ texto: 'Sigo.' }) })
  const b = m.lanzar({ retomar: true })
  b.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  await b.finDeRespuesta()
  const c1 = m.pega.peticiones[1]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.deepEqual(c1.map((x) => x.role), ['user', 'assistant', 'user'])
  assert.equal(c1[1]!.content[0]!.text, 'Veo el boceto.')
  assert.equal(c1[2]!.content[0]!.text, 'sigue')
})

test('parar mientras arranca: el encargo que esperaba no se hace ni se llama al modelo; lo que llega después, sí', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  // Un talos-mcp what tarda en contestar: el motor sigue arrancando mientras llegan el encargo y «parar».
  const pega = m.empezar().herramientas_talos as { env: Record<string, string> }
  const lento = { orden: '/bin/sh', args: ['-c', `sleep 1.5; exec "${process.execPath}" "${MCP_PEGA}" "$@"`, 'talos-mcp-lento'], env: pega.env }
  m.pega.meter({ trozos: anthropic({ texto: 'esto no debería pedirse' }) })
  const mo = m.lanzar({ herramientas_talos: lento })
  mo.mandar({ tipo: 'mensaje', texto: 'haz algo caro', fotos: [] })
  mo.mandar({ tipo: 'parar' })
  const inicio = await mo.esperar((e) => e.tipo === 'inicio')
  assert.deepEqual(inicio.mcp, [{ nombre: 'talos', estado: 'conectado' }])
  const espera = await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_mensaje')
  await new Promise((ok) => setTimeout(ok, 500))
  assert.equal(m.pega.peticiones.length, 0, 'no se llama al modelo con el encargo que se paró')
  assert.equal(mo.de('fin_respuesta').length, 0)
  assert.equal(espera.motivo, 'parado')
  assert.equal(mo.de('error').filter((e) => e.codigo === 'mensaje_no_valido').length, 0)
  mo.mandar({ tipo: 'mensaje', texto: 'otra cosa', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  assert.equal(m.pega.peticiones.length, 1)
  const enviado = JSON.stringify(m.pega.peticiones[0]!.cuerpo.messages)
  assert.match(enviado, /otra cosa/)
  assert.doesNotMatch(enviado, /haz algo caro/)
})

test('H2: salir mientras arranca acaba sin decir inicio ni llamar al modelo; el encargo que esperaba no se hace y se avisa de que no se leyó', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const pega = m.empezar().herramientas_talos as { env: Record<string, string> }
  // Un talos-mcp what tarda en arrancar: «salir» llega con el motor esperándolo.
  const lento = { orden: '/bin/sh', args: ['-c', `sleep 1.5; exec "${process.execPath}" "${MCP_PEGA}" "$@"`, 'talos-mcp-lento'], env: pega.env }
  m.pega.meter({ trozos: anthropic({ texto: 'esto no debería pedirse' }) })
  const mo = m.lanzar({ herramientas_talos: lento })
  mo.mandar({ tipo: 'mensaje', texto: 'haz algo caro', fotos: [] })
  await new Promise((ok) => setTimeout(ok, 400))
  mo.mandar({ tipo: 'salir' })
  assert.equal(await mo.salida, 0)
  await new Promise((ok) => setTimeout(ok, 300))
  assert.equal(mo.de('inicio').length, 0, `no dice inicio tras salir; llegaron: ${JSON.stringify(mo.eventos)}`)
  assert.equal(m.pega.peticiones.length, 0, 'no se llama al modelo')
  assert.equal(mo.de('fin_respuesta').length, 0)
  assert.equal(mo.de('estado').filter((e) => e.estado === 'trabajando').length, 0)
  const avisos = mo.de('error').filter((e) => e.codigo === 'aviso' && /no se ha leído/i.test(String(e.texto)))
  assert.equal(avisos.length, 1, JSON.stringify(mo.eventos))
  // Sin mensaje en cola, salir mientras arranca tampoco empieza nada y no avisa de nada sin leer.
  const m2 = await montar(t)
  const mo2 = m2.lanzar({ herramientas_talos: lento })
  mo2.mandar({ tipo: 'salir' })
  assert.equal(await mo2.salida, 0)
  assert.equal(mo2.de('inicio').length, 0)
  assert.equal(mo2.de('error').filter((e) => e.codigo === 'aviso').length, 0)
})

test('imágenes de TALOS: con la carpeta de datos detrás de un enlace (p. ej. ~/.config enlazado), la imagen del resultado se manda', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  mkdirSync(join(m.raiz, 'datos-reales'))
  symlinkSync(join(m.raiz, 'datos-reales'), join(m.raiz, 'enlace-datos'))
  const datos = join(m.raiz, 'enlace-datos', 'ses_1')
  writeFileSync(join(m.proyecto, 'base.step'), STEP)
  const talos = m.empezar().herramientas_talos as { env: Record<string, string> }
  m.pega.meter(
    { trozos: anthropic({ herramientas: [{ id: 'toolu_p', nombre: 'mcp__talos__probar', entrada: { base_folder: m.proyecto, part: 'base.step' } }] }) },
    { trozos: anthropic({ texto: 'Veo el render.' }) },
  )
  const mo = m.lanzar({ datos, herramientas_talos: { ...talos, env: { ...talos.env, TALOS_FAKE_IMAGE: '1' } } })
  mo.mandar({ tipo: 'mensaje', texto: 'prueba base.step', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  const ms = m.pega.peticiones[1]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  const tr = ms.at(-1)!.content[0]!
  assert.equal(tr.type, 'tool_result')
  const bloques = tr.content as Record<string, unknown>[]
  assert.deepEqual(bloques.map((b) => b.type), ['text', 'image'], JSON.stringify(bloques).slice(0, 400))
  assert.equal(readdirSync(join(m.raiz, 'datos-reales', 'ses_1', 'imagenes')).length, 1)
})

/** Cada `tool_use` de una petición de Anthropic tiene su `tool_result` en el mensaje siguiente (si no, la API da 400). */
function sinLlamadasHuerfanas(ms: { role: string; content: Record<string, unknown>[] }[]): string[] {
  const mal: string[] = []
  ms.forEach((x, i) => {
    if (x.role !== 'assistant') return
    const resultados = new Set((ms[i + 1]?.content ?? []).filter((b) => b.type === 'tool_result').map((b) => b.tool_use_id))
    for (const b of x.content) if (b.type === 'tool_use' && !resultados.has(b.id)) mal.push(`${i}:${b.id as string}`)
  })
  return mal
}
const forma = (ms: { role: string; content: Record<string, unknown>[] }[]) => ms.map((x) => `${x.role}[${x.content.map((b) => b.type).join(',')}]`).join(' > ')

test('sesión: cae con un permiso pendiente, se retoma, cae y se retoma otra vez → al proveedor no le llega ningún tool_use sin resultado', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_c', nombre: 'terminal', entrada: { orden: 'echo hola' } }] }) })
  const a = m.lanzar()
  a.mandar({ tipo: 'mensaje', texto: 'haz la pieza', fotos: [] })
  await a.esperar((e) => e.tipo === 'permiso.pedido')
  a.h.kill('SIGKILL')
  await a.salida
  m.pega.meter({ trozos: anthropic({ texto: 'vale' }) })
  const b = m.lanzar({ retomar: true })
  b.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  assert.equal((await b.finDeRespuesta()).como, 'fin')
  b.h.kill('SIGKILL')
  await b.salida
  m.pega.meter({ trozos: anthropic({ texto: 'sigo' }) })
  const c = m.lanzar({ retomar: true })
  c.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  assert.equal((await c.finDeRespuesta()).como, 'fin')
  const ms = m.pega.peticiones[2]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.deepEqual(sinLlamadasHuerfanas(ms), [], forma(ms))
  assert.equal(forma(ms), 'user[text] > assistant[tool_use] > user[tool_result,text] > assistant[text] > user[text]')
  assert.match(JSON.stringify(ms[2]!.content[0]), /was cut off before this tool finished/)
  // El cierre está escrito en la sesión, justo detrás del mensaje del modelo que pidió la herramienta.
  const roles = readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => (JSON.parse(l) as { m?: { rol: string } }).m?.rol).filter((x) => x)
  assert.deepEqual(roles, ['persona', 'modelo', 'herramientas', 'persona', 'modelo', 'persona', 'modelo'])
})

test('contexto: al retomar se parte de lo que dijo el proveedor en la última llamada (no de estimarlo todo): una sesión al 43 % sigue', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const proveedor = { ...(m.empezar().proveedor as object), contexto: 20_000 }
  m.pega.meter({ trozos: anthropic({ texto: 'vale', uso: { entrada: 4300, salida: 10 } }) }, { trozos: anthropic({ texto: 'vale', uso: { entrada: 8700, salida: 10 } }) })
  const a = m.lanzar({ proveedor })
  a.mandar({ tipo: 'mensaje', texto: 'a'.repeat(16_000), fotos: [] })
  assert.equal((await a.finDeRespuesta(1)).como, 'fin')
  a.mandar({ tipo: 'mensaje', texto: 'b'.repeat(16_000), fotos: [] })
  assert.equal((await a.finDeRespuesta(2)).como, 'fin')
  assert.deepEqual(a.de('contexto').at(-1), { tipo: 'contexto', usado: 8710, maximo: 20_000 })
  a.mandar({ tipo: 'salir' })
  assert.equal(await a.salida, 0)
  m.pega.meter({ trozos: anthropic({ texto: 'sigo', uso: { entrada: 8800, salida: 10 } }) })
  const b = m.lanzar({ proveedor, retomar: true })
  b.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  const f = await b.finDeRespuesta()
  assert.equal(f.como, 'fin', JSON.stringify(b.de('error')))
  assert.equal(m.pega.peticiones.length, 3, 'se llama al proveedor')
  // Lo que de verdad no cabe sigue parando antes de llamar: lo nuevo, estimado, pasa del 85 %.
  const n = b.eventos.length
  b.mandar({ tipo: 'mensaje', texto: 'c'.repeat(18_000), fotos: [] })
  const f2 = await b.finDeRespuesta(2)
  assert.equal(f2.como, 'contexto', JSON.stringify(b.eventos.slice(n)))
  assert.equal(m.pega.peticiones.length, 3)
})

const PRLIMIT = (() => {
  try {
    return execFileSync('sh', ['-c', 'command -v prlimit'], { encoding: 'utf8' }).trim()
  } catch {
    return ''
  }
})()
const sinDiscoLleno = sinBwrap || (PRLIMIT === '' && 'sin prlimit')
/** Disco lleno de mentira para el motor ya lanzado: sus ficheros no pueden pasar de `bytes` (EFBIG); null lo quita. */
const discoLleno = (mo: Motor, bytes: number | null) => execFileSync(PRLIMIT, ['--pid', String(mo.h.pid), `--fsize=${bytes ?? 'unlimited'}:unlimited`])

test('sesión: si no se puede guardar el mensaje del modelo (disco lleno), lo dice («sesion»), no vuelve a llamar al modelo, y al retomar la conversación vale', { skip: sinDiscoLleno }, async (t) => {
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ texto: 'x'.repeat(5000), herramientas: [{ id: 'toolu_1', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }], uso: { entrada: 100, salida: 10 } }) })
  const mo = m.lanzar()
  await mo.esperar((e) => e.tipo === 'inicio')
  discoLleno(mo, 2500)
  mo.mandar({ tipo: 'mensaje', texto: 'lee PROJECT.md', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'error')
  const e = await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'sesion')
  assert.match(e.texto as string, /No se ha podido guardar la conversación en el disco \(EFBIG\).*retómalo/)
  assert.equal(mo.de('resultado').length, 0, 'la herramienta no se hace si no se ha guardado quién la pidió')
  // Vuelve a haber sitio: aun así no sigue (en disco falta lo que el modelo dijo); lo dice otra vez y no llama.
  discoLleno(mo, null)
  const n = mo.eventos.length
  mo.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'sesion', n)
  assert.equal(m.pega.peticiones.length, 1, 'no se vuelve a llamar al modelo con una conversación que no está guardada')
  mo.mandar({ tipo: 'salir' })
  assert.equal(await mo.salida, 0)
  m.pega.meter({ trozos: anthropic({ texto: 'sigo' }) })
  const b = m.lanzar({ retomar: true })
  b.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  assert.equal((await b.finDeRespuesta()).como, 'fin')
  const ms = m.pega.peticiones[1]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.deepEqual(sinLlamadasHuerfanas(ms), [], forma(ms))
})

test('sesión: si no se puede guardar el resultado de una herramienta, para igual; al retomar, la llamada sale cerrada y la conversación vale', { skip: sinDiscoLleno }, async (t) => {
  const m = await montar(t)
  writeFileSync(join(m.proyecto, 'grande.txt'), `${'línea larga del fichero '.repeat(20)}\n`.repeat(30))
  m.pega.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_g', nombre: 'leer', entrada: { ruta: 'grande.txt' } }], uso: { entrada: 100, salida: 10 } }) }, { trozos: anthropic({ texto: 'no debería llegar' }) })
  const mo = m.lanzar()
  await mo.esperar((e) => e.tipo === 'inicio')
  discoLleno(mo, 4000)
  mo.mandar({ tipo: 'mensaje', texto: 'lee grande.txt', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'error')
  await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'sesion')
  assert.equal(mo.de('resultado').length, 1, 'la herramienta sí se hizo')
  discoLleno(mo, null)
  const n = mo.eventos.length
  mo.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'sesion', n)
  assert.equal(m.pega.peticiones.length, 1, 'con un hueco en disco no sigue escribiendo detrás')
  mo.mandar({ tipo: 'salir' })
  assert.equal(await mo.salida, 0)
  const b = m.lanzar({ retomar: true })
  b.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  assert.equal((await b.finDeRespuesta()).como, 'fin')
  const ms = m.pega.peticiones[1]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.deepEqual(sinLlamadasHuerfanas(ms), [], forma(ms))
  assert.match(JSON.stringify(ms[2]!.content[0]), /was cut off before this tool finished/)
})

test('arranque: sin bwrap no se lanza (sale con 3); un mensaje antes de empezar o mal formado se rechaza sin repetir la clave', async (t) => {
  const m = await montar(t)
  const mo = m.lanzar({ encierro: { programa: '/no/esta/bwrap' } })
  assert.equal(await mo.salida, 3)
  assert.ok(mo.de('error').some((e) => e.codigo === 'sin_encierro'))
  assert.equal(mo.de('inicio').length, 0)
  assert.equal(m.pega.peticiones.length, 0)
  const n = new Motor()
  t.after(() => { n.h.kill('SIGKILL') })
  n.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  await n.esperar((e) => e.tipo === 'error' && e.codigo === 'mensaje_no_valido')
  n.mandar({ ...m.empezar(), proveedor: { ...(m.empezar().proveedor as object), url: `https://usuario:${CLAVE}@ejemplo.invalid` } })
  const e = await n.esperar((x) => x.tipo === 'error' && /proveedor\.url/.test(x.texto as string))
  assert.ok(!JSON.stringify(e).includes(CLAVE))
  n.h.stdin!.end()
  assert.equal(await n.salida, 0, 'cerrar su entrada = salir')
  assert.deepEqual(readdirSync(m.raiz).filter((x) => x === 'datos'), [], 'nada escrito si no arranca')
})

test('lanzador que no lee (aplicación congelada): el motor no vuelve a llamar al modelo hasta que lea lo pendiente', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  // Una respuesta que deja más de 1 MiB de eventos por leer (200 trozos de 10 000 caracteres) y pide una herramienta.
  const base = anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }] })
  const texto = [
    'event: content_block_start\ndata: {"type":"content_block_start","index":5,"content_block":{"type":"text","text":""}}\n\n',
    ...Array.from({ length: 200 }, () => `event: content_block_delta\ndata: ${JSON.stringify({ type: 'content_block_delta', index: 5, delta: { type: 'text_delta', text: 'y'.repeat(10_000) } })}\n\n`),
    'event: content_block_stop\ndata: {"type":"content_block_stop","index":5}\n\n',
  ]
  m.pega.meter({ trozos: [base[0]!, ...texto, ...base.slice(1)] }, { trozos: anthropic({ texto: 'fin' }) })
  const mo = m.lanzar()
  await mo.esperar((e) => e.tipo === 'inicio')
  mo.h.stdout!.pause()
  mo.mandar({ tipo: 'mensaje', texto: 'lee', fotos: [] })
  await new Promise((ok) => setTimeout(ok, 3000))
  assert.equal(m.pega.peticiones.length, 1, 'con más de 1 MiB sin leer no hace la segunda llamada')
  mo.h.stdout!.resume()
  const f = await mo.finDeRespuesta()
  assert.equal(f.como, 'fin')
  assert.equal(m.pega.peticiones.length, 2)
})

/** Una carpeta de programas con `bin/hola-talos`, que dice cuál es (D-276). */
function carpetaDeProgramas(raiz: string, nombre: string): string {
  mkdirSync(join(raiz, nombre, 'bin'), { recursive: true })
  writeFileSync(join(raiz, nombre, 'bin', 'hola-talos'), `#!/bin/sh\necho "hola desde ${nombre}"\n`, { mode: 0o755 })
  return join(raiz, nombre)
}

test('programas en el encierro (D-276, D-278): la terminal los usa por su nombre; los que bwrap no monta se quitan, se dice y el agente lo sabe', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const buena = carpetaDeProgramas(m.raiz, 'buena')
  const rota = carpetaDeProgramas(m.raiz, 'programa-rota')
  // Un `bwrap` que no sabe montar lo que se llama «programa-rota» (como podría pasar con un AppImage montado: sin comprobar).
  const falso = join(m.raiz, 'bwrap-falso')
  writeFileSync(falso, `#!/bin/sh\ncase "$*" in *programa-rota*) echo "bwrap: Can't bind mount" >&2; exit 1;; esac\nexec ${BWRAP} "$@"\n`, { mode: 0o755 })
  m.pega.meter(
    { trozos: anthropic({ herramientas: [{ id: 'toolu_h', nombre: 'terminal', entrada: { orden: 'hola-talos; echo "estado=$TALOS_STATE"' } }] }) },
    { trozos: anthropic({ texto: 'Hecho.' }) },
  )
  const mo = m.lanzar({ encierro: { programa: falso, programas: { montar: [rota, buena], path: [join(rota, 'bin'), join(buena, 'bin')] } } })
  await mo.esperar((e) => e.tipo === 'inicio')
  const aviso = mo.de('error').find((e) => e.codigo === 'aviso')
  assert.ok(aviso && (aviso.texto as string).includes(rota) && !(aviso.texto as string).includes(buena), JSON.stringify(mo.de('error')))
  mo.mandar({ tipo: 'mensaje', texto: 'Saluda.', fotos: [] })
  const pedido = await mo.esperar((e) => e.tipo === 'permiso.pedido')
  mo.mandar({ tipo: 'permiso', peticion: pedido.peticion, decision: 'si', recordar: false })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  const r = mo.de('resultado')[0]!
  assert.equal(r.error, false, r.contenido as string)
  assert.match(r.contenido as string, /hola desde buena/)
  assert.ok((r.contenido as string).includes(`estado=${m.estado}`))
  assert.match(JSON.stringify(m.pega.peticiones[0]!.cuerpo.system), /could not be mounted/)
})

test('programas en el encierro (D-277): una carpeta que no se puede montar (dentro del proyecto, la carpeta personal) no arranca el motor y no repite nada', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  mkdirSync(join(m.proyecto, 'bin'))
  for (const montar of [[m.proyecto], [join(m.proyecto, 'bin')], [process.env.HOME ?? '/home'], ['/']]) {
    const n = new Motor()
    t.after(() => { n.h.kill('SIGKILL') })
    n.mandar(m.empezar({ encierro: { programa: BWRAP, programas: { montar, path: [] } } }))
    const e = await n.esperar((x) => x.tipo === 'error' && x.codigo === 'mensaje_no_valido')
    assert.match(e.texto as string, /encierro\.programas\.montar\[0\]/)
    assert.equal(n.de('inicio').length, 0)
    n.h.stdin!.end()
    assert.equal(await n.salida, 0)
  }
  assert.equal(m.pega.peticiones.length, 0)
})

const FIRMA_400 = '{"type":"error","error":{"type":"invalid_request_error","message":"messages.1.content.0: Invalid `signature` in `thinking` block. The block is bound to a different conversation. Remove the block, or set `thinking.block_binding.prefix_mismatch_behavior` to \\"drop_block\\"."}}'
const pensamientos = (cuerpo: Record<string, unknown>) => (cuerpo.messages as { content: Record<string, unknown>[] }[]).flatMap((x) => x.content).filter((b) => b.type === 'thinking').map((b) => b.signature)

test('D-280: el razonamiento vuelve entero en el bucle de herramientas y en los turnos siguientes; al retomar con otras instrucciones no vuelve (el fallo del 21-12)', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-1' }, herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }] }) },
    { trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-2' }, texto: 'Leído.' }) },
    { trozos: anthropic({ texto: 'Vale.' }) },
  )
  const a = m.lanzar()
  a.mandar({ tipo: 'mensaje', texto: 'Lee el encargo.', fotos: [] })
  assert.equal((await a.finDeRespuesta()).como, 'fin')
  assert.equal(m.pega.peticiones.length, 2)
  const bucle = m.pega.peticiones[1]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.equal(forma(bucle), 'user[text] > assistant[thinking,tool_use] > user[tool_result]')
  assert.deepEqual(bucle[1]!.content[0], { type: 'thinking', thinking: '', signature: 'FIRMA-1' }, 'en el bucle, tal cual')
  a.mandar({ tipo: 'mensaje', texto: '¿Y ahora?', fotos: [] })
  await a.finDeRespuesta(2)
  assert.deepEqual(pensamientos(m.pega.peticiones[2]!.cuerpo), ['FIRMA-1', 'FIRMA-2'], 'misma llamada: también los de turnos anteriores')
  const origenes = readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l) as { m?: { rol: string; origen?: string } }).filter((l) => l.m?.rol === 'modelo').map((l) => l.m!.origen)
  assert.equal(origenes.length, 3)
  assert.ok(origenes.every((o) => /^a1:[0-9a-f]{32}$/.test(o ?? '') && o === origenes[0]), JSON.stringify(origenes))
  a.mandar({ tipo: 'salir' })
  assert.equal(await a.salida, 0)
  // Se actualiza la aplicación: las instrucciones del motor llevan una línea nueva. Al retomar, nada del razonamiento de antes.
  m.pega.meter({ trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-3' }, herramientas: [{ id: 'toolu_m', nombre: 'leer', entrada: { ruta: 'PROJECT.md' } }] }) }, { trozos: anthropic({ texto: 'Sigo.' }) })
  const b = m.lanzar({ retomar: true, instrucciones: 'Eres el agente de pruebas de TALOS.\nUna línea nueva.' })
  b.mandar({ tipo: 'mensaje', texto: 'Sigue.', fotos: [] })
  assert.equal((await b.finDeRespuesta()).como, 'fin')
  assert.deepEqual(pensamientos(m.pega.peticiones[3]!.cuerpo), [], 'lo de antes no vuelve')
  assert.deepEqual(pensamientos(m.pega.peticiones[4]!.cuerpo), ['FIRMA-3'], 'lo de ahora, en su bucle, sí')
  assert.equal(b.de('error').filter((e) => e.codigo === 'aviso').length, 0)
})

test('D-280, red de seguridad: un 400 de firma de razonamiento se repite una vez sin el razonamiento de antes, sin cobrar, y se dice; si vuelve, el error de siempre', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-1' }, texto: 'Hola.' }) },
    { estado: 400, cuerpo: FIRMA_400 },
    { trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-2' }, texto: 'Sigo.' }) },
    { trozos: anthropic({ texto: 'Otra.' }) },
  )
  const a = m.lanzar()
  a.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  await a.finDeRespuesta()
  a.mandar({ tipo: 'mensaje', texto: 'sigue', fotos: [] })
  const f = await a.finDeRespuesta(2)
  assert.equal(f.como, 'fin')
  assert.equal(f.vueltas, 1)
  assert.equal(m.pega.peticiones.length, 3)
  assert.deepEqual(pensamientos(m.pega.peticiones[1]!.cuerpo), ['FIRMA-1'])
  assert.deepEqual(pensamientos(m.pega.peticiones[2]!.cuerpo), [], 'la repetición, sin razonamiento de antes')
  const aviso = a.de('error').filter((e) => e.codigo === 'aviso')
  assert.equal(aviso.length, 1, JSON.stringify(a.eventos))
  assert.match(String(aviso[0]!.texto), /no acepta el razonamiento guardado/)
  assert.equal(a.de('error').filter((e) => e.codigo === 'reintento' || e.codigo === 'cobrado_sin_respuesta').length, 0, 'un 400 no se cobra ni es un reintento')
  assert.match(a.registro.join(''), /400 about the reasoning signature: repeated once/)
  const llamadas = readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').filter((l) => (JSON.parse(l) as { tipo: string }).tipo === 'llamada')
  assert.equal(llamadas.length, 2, 'se apuntan las dos que contestaron, no el 400')
  // Lo quitado sigue fuera en las vueltas siguientes; lo de después de la repetición, dentro.
  a.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  await a.finDeRespuesta(3)
  assert.deepEqual(pensamientos(m.pega.peticiones[3]!.cuerpo), ['FIRMA-2'])
  // Si la repetición también falla: el error de siempre, y no se repite más.
  m.pega.meter({ estado: 400, cuerpo: FIRMA_400 }, { estado: 400, cuerpo: FIRMA_400 })
  a.mandar({ tipo: 'mensaje', texto: 'y otra', fotos: [] })
  const f4 = await a.finDeRespuesta(4)
  assert.equal(f4.como, 'error')
  assert.equal(m.pega.peticiones.length, 6)
  assert.deepEqual(pensamientos(m.pega.peticiones[5]!.cuerpo), [])
  assert.ok(a.de('error').some((e) => /bound to a different conversation/.test(String(e.texto))), JSON.stringify(a.de('error')))
})

// ---------------------------------------------------------------------------------------- servers people run at home (Nemotron)

const notices = (mo: Motor) => mo.de('error').filter((e) => e.codigo === 'aviso').map((e) => String(e.texto))
/** A provider with no price in the list and no key, like a server at home. */
const atHome = (m: Montaje, more: object = {}) => ({ clave: null, proveedor: { ...(m.empezar().proveedor as object), precio_usd_mtok: { entrada: 0, salida: 0, cache_leida: 0 }, own: true, ...more } })
// NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16 chat_template.jinja (commit a9904d2), the call as the template writes it.
const nemotronCall = (name: string) => `<tool_call>\n<function=${name}>\n<parameter=ruta>\nPROJECT.md\n</parameter>\n</function>\n</tool_call>`
// Bolt E2B/E4B: vLLM v0.36.0 parser/gemma4.py and examples/tool_chat_template_gemma4.jinja.
const gemmaCall = (name: string) => `<|tool_call>call:${name}{ruta:<|"|>PROJECT.md<|"|>}<tool_call|>`

test('a tool call that arrives as text (SGLang or TensorRT-LLM with no tool parser): it is not run and the engine says how to start the server; both protocols and both formats', { skip: sinBwrap }, async (t) => {
  for (const protocolo of ['openai', 'anthropic'] as const) {
    for (const texto of [`I will read it.\n${nemotronCall('leer')}`, `I should read it...</think>\n${nemotronCall('leer')}\n${nemotronCall('listar')}\n`, `I will read it.${gemmaCall('leer')}`]) {
      const m = await montar(t, protocolo)
      m.pega.meter({ trozos: protocolo === 'openai' ? openai({ texto }) : anthropic({ texto }) })
      const mo = m.lanzar(atHome(m))
      mo.mandar({ tipo: 'mensaje', texto: 'Read the brief.', fotos: [] })
      const f = await mo.finDeRespuesta()
      assert.equal(f.como, 'fin')
      const said = notices(mo).filter((x) => /--tool-call-parser/.test(x))
      assert.equal(said.length, 1, `${protocolo}: ${JSON.stringify(mo.eventos)}`)
      assert.match(said[0]!, /«leer»/)
      assert.equal(mo.de('usa_herramienta').length + mo.de('resultado').length + mo.de('permiso.pedido').length, 0, 'it is not run')
      assert.equal(m.pega.peticiones.length, 1)
    }
  }
})

test('in the cloud, a call written in the text is text like any other: no notice about how a server is started', { skip: sinBwrap }, async (t) => {
  for (const protocolo of ['openai', 'anthropic'] as const) {
    const m = await montar(t, protocolo)
    const texto = `I will read it.\n${nemotronCall('leer')}`
    m.pega.meter({ trozos: protocolo === 'openai' ? openai({ texto }) : anthropic({ texto }) })
    const mo = m.lanzar(atHome(m, { own: false }))
    await conversation(mo, 1)
    assert.deepEqual(notices(mo), [], protocolo)
    assert.equal(mo.de('texto')[0]!.texto, texto)
  }
})

test('text that only talks about the call format, names a tool that does not exist, or comes with a real call: no notice', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  const texts = [
    `The format is:\n\`\`\`\n${nemotronCall('leer')}\n\`\`\``,
    `The format is:\n${nemotronCall('leer')}\nand the server has to split it.`,
    `Write \`<tool_call><function=leer></function></tool_call>\``,
    `It says <tool_call><function=leer></function></tool_call>`,
    `> ${nemotronCall('leer')}`,
    nemotronCall('example_function_name'),
    `The format is ${gemmaCall('leer')}`,
    '<tool_call>\n<function=leer> opens a call.',
  ]
  m.pega.meter(...texts.map((texto) => ({ trozos: openai({ texto }) })), { trozos: openai({ texto: nemotronCall('leer'), llamadas: [{ id: 'call_1', nombre: 'leer', args: '{"ruta":"PROJECT.md"}' }] }) }, { trozos: openai({ texto: 'Read.' }) })
  const mo = m.lanzar(atHome(m))
  for (let i = 0; i <= texts.length; i++) {
    mo.mandar({ tipo: 'mensaje', texto: 'Go on.', fotos: [] })
    assert.equal((await mo.finDeRespuesta(i + 1)).como, 'fin')
  }
  assert.deepEqual(notices(mo), [])
  assert.equal(mo.de('texto')[0]!.texto, texts[0], 'the text is shown whole')
})

test('thinking inside the text: said once per session, never saved nor left on screen as the answer; once it has come twice in a row it is not even shown live, and with nothing behind it the text is shown as it came', { skip: sinBwrap }, async (t) => {
  for (const protocolo of ['openai', 'anthropic'] as const) {
    const m = await montar(t, protocolo)
    const answers = ['First thought.</think>\nFirst answer.', 'Second thought.</think>\nSecond answer.', 'Third thought.</think>\nThird answer.', 'Only a thought.</think>\n']
    m.pega.meter(...answers.map((texto) => ({ trozos: protocolo === 'openai' ? openai({ texto }) : anthropic({ texto }) })))
    const mo = m.lanzar(atHome(m))
    for (let i = 0; i < answers.length; i++) {
      mo.mandar({ tipo: 'mensaje', texto: 'Go on.', fotos: [] })
      await mo.finDeRespuesta(i + 1)
    }
    assert.equal(notices(mo).filter((x) => /--reasoning-parser/.test(x)).length, 1, JSON.stringify(notices(mo)))
    // The page replaces what is being written with each `texto`: an empty one clears it (src/dominio/agentes.ts).
    assert.deepEqual(mo.de('texto').map((e) => e.texto), ['First answer.', 'Second answer.', 'Third answer.', answers[3]])
    const live = mo.de('texto_parcial').map((e) => e.texto).join('')
    assert.match(live, /First thought[^]*Second thought/, 'it could still be something the answer talks about')
    assert.doesNotMatch(live, /Third thought/)
    assert.match(live, /Third answer/)
    assert.equal(notices(mo).filter((x) => /no ha contestado nada/.test(x)).length, 0)
    const saved = readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l) as { m?: { rol: string; texto?: string } }).filter((l) => l.m?.rol === 'modelo')
    assert.deepEqual(saved.map((l) => l.m!.texto), ['First answer.', 'Second answer.', 'Third answer.', answers[3]])
    const sent = JSON.stringify(m.pega.peticiones[1]!.cuerpo.messages)
    assert.doesNotMatch(sent, /<\/think>/)
  }
})

test('a server loading the model (llama.cpp, 503 «Loading model»): it waits past the three retries and says it once; «Parar» cuts the wait; with a limit', { skip: sinBwrap }, async (t) => {
  // llama.cpp v1.2.0 tools/server/server-http.cpp, `middleware_server_state`.
  const loading = { estado: 503, cuerpo: '{"error":{"code":503,"message":"Loading model","type":"unavailable_error"}}' }
  const m = await montar(t, 'openai')
  m.pega.meter(...Array.from({ length: 8 }, () => loading), { trozos: openai({ texto: 'Ready.' }) })
  const mo = m.lanzar(atHome(m))
  mo.mandar({ tipo: 'mensaje', texto: 'hello', fotos: [] })
  const f = await mo.finDeRespuesta()
  assert.equal(f.como, 'fin', JSON.stringify(mo.de('error')))
  assert.equal(f.vueltas, 1)
  assert.equal(m.pega.peticiones.length, 9)
  assert.equal(notices(mo).filter((x) => /cargando el modelo/.test(x)).length, 1, JSON.stringify(mo.de('error')))
  assert.equal(mo.de('error').filter((e) => e.codigo === 'reintento').length, 0)
  // Any other 503: three retries and the error, as always.
  m.pega.meter(...Array.from({ length: 5 }, () => ({ estado: 503, cuerpo: '{"error":{"message":"Overloaded"}}' })))
  mo.mandar({ tipo: 'mensaje', texto: 'hello', fotos: [] })
  assert.equal((await mo.finDeRespuesta(2)).como, 'error')
  assert.equal(m.pega.peticiones.length, 13)
  // «Parar» during a long wait.
  const m2 = await montar(t, 'openai')
  m2.pega.meter(loading)
  const mo2 = m2.lanzar(atHome(m2), { TALOS_ENGINE_BASE_WAIT_MS: '30000' })
  mo2.mandar({ tipo: 'mensaje', texto: 'hello', fotos: [] })
  await mo2.esperar((e) => e.tipo === 'error' && /cargando el modelo/.test(String(e.texto)))
  const t0 = Date.now()
  mo2.mandar({ tipo: 'parar' })
  assert.equal((await mo2.finDeRespuesta()).como, 'parado')
  assert.ok(Date.now() - t0 < 5000, `it took ${Date.now() - t0} ms to stop`)
  assert.equal(m2.pega.peticiones.length, 1)
  // The limit.
  const m3 = await montar(t, 'openai')
  m3.pega.meter(...Array.from({ length: 200 }, () => loading))
  const mo3 = m3.lanzar(atHome(m3), { TALOS_ENGINE_LOADING_TIMEOUT_MS: '300' })
  mo3.mandar({ tipo: 'mensaje', texto: 'hello', fotos: [] })
  assert.equal((await mo3.finDeRespuesta()).como, 'error')
  assert.ok(mo3.de('error').some((e) => e.codigo === 'proveedor' && /sigue cargando el modelo/.test(String(e.texto))), JSON.stringify(mo3.de('error')))
})

/**
 * A streamed answer of vLLM v0.36.0 through Messages (entrypoints/anthropic/serving.py, `message_stream_converter`): thinking in
 * small deltas, one `signature_delta` with a random hex id (`uuid4().hex`) before closing the block, each call in its own block
 * with `chatcmpl-tool-…` as its id and its arguments in pieces, no `ping`, and `usage` whole in the `message_delta`.
 */
function vllm(c: { thinking: string; signature: string; text?: string; calls?: { id: string; name: string; args: string }[] }): string[] {
  const ev = (type: string, o: object = {}) => `event: ${type}\ndata: ${JSON.stringify({ type, ...o })}\n\n`
  const pieces = (s: string, n: number) => Array.from({ length: Math.ceil(s.length / n) }, (_, i) => s.slice(i * n, i * n + n))
  let index = 0
  const block = (content_block: object, deltas: object[]) => {
    const r = [ev('content_block_start', { index, content_block }), ...deltas.map((delta) => ev('content_block_delta', { index, delta })), ev('content_block_stop', { index })]
    index++
    return r
  }
  const calls = c.calls ?? []
  return [
    ev('message_start', { message: { id: 'chatcmpl-9f', type: 'message', role: 'assistant', content: [], model: 'nemotron', stop_reason: null, stop_sequence: null, usage: { output_tokens: 0, input_tokens: 900 } } }),
    ...block({ type: 'thinking', thinking: '' }, [...pieces(c.thinking, 9).map((thinking) => ({ type: 'thinking_delta', thinking })), { type: 'signature_delta', signature: c.signature }]),
    ...(c.text ? block({ type: 'text', text: '' }, pieces(c.text, 6).map((text) => ({ type: 'text_delta', text }))) : []),
    ...calls.flatMap((x) => block({ type: 'tool_use', id: x.id, name: x.name, input: {} }, pieces(x.args, 4).map((partial_json) => ({ type: 'input_json_delta', partial_json })))),
    ev('message_delta', { delta: { stop_reason: calls.length > 0 ? 'tool_use' : 'end_turn', stop_sequence: null }, usage: { output_tokens: 60, input_tokens: 900 } }),
    ev('message_stop'),
  ]
}

test('a Nemotron on vLLM through Messages: several calls in one turn with their arguments in pieces, and the thinking of the whole errand goes back with its calls', { skip: sinBwrap }, async (t) => {
  // The template keeps the thinking after the last message of the person and drops the earlier one by itself: all of it is sent.
  const m = await montar(t)
  writeFileSync(join(m.proyecto, 'notes.txt'), 'M3 screws\n')
  const s1 = '0b7e6f2a9c5d4e118a3b2c1d0e9f8a7b'
  const s2 = '5c1d9e8f7a6b4c3d92e1f0a9b8c7d6e5'
  const ids = ['chatcmpl-tool-8f3a1c5e7b9d4f20a1b2c3d4e5f60718', 'chatcmpl-tool-1a2b3c4d5e6f40718293a4b5c6d7e8f9', 'chatcmpl-tool-99887766554433221100ffeeddccbbaa']
  const th1 = 'The brief first.\nThen the "notes", both at once.'
  const th2 = 'Now the list — ñ, 40 mm.'
  m.pega.meter(
    { trozos: vllm({ thinking: th1, signature: s1, text: 'Reading both.', calls: [{ id: ids[0]!, name: 'leer', args: '{"ruta": "PROJECT.md"}' }, { id: ids[1]!, name: 'leer', args: '{"ruta": "notes.txt"}' }] }) },
    { trozos: vllm({ thinking: th2, signature: s2, calls: [{ id: ids[2]!, name: 'listar', args: '{"ruta": "."}' }] }) },
    { trozos: vllm({ thinking: 'Done.', signature: s1, text: 'A 40 mm base with M3 screws.' }) },
  )
  const mo = m.lanzar({ ...atHome(m), clave: CLAVE, proveedor: { ...atHome(m).proveedor, cabecera: 'ambas' } })
  mo.mandar({ tipo: 'mensaje', texto: 'Read the brief and the notes.', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  assert.deepEqual(notices(mo), [])
  assert.equal(m.pega.peticiones[0]!.cabeceras.authorization, `Bearer ${CLAVE}`)
  const r = mo.de('resultado')
  assert.deepEqual(r.map((x) => x.error), [false, false, false])
  assert.match(String(r[1]!.contenido), /M3 screws/)
  const ms = m.pega.peticiones[2]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  assert.equal(forma(ms), 'user[text] > assistant[thinking,text,tool_use,tool_use] > user[tool_result,tool_result] > assistant[thinking,tool_use] > user[tool_result]')
  assert.deepEqual(ms[1]!.content, [
    { type: 'thinking', thinking: th1, signature: s1 }, { type: 'text', text: 'Reading both.' },
    { type: 'tool_use', id: ids[0], name: 'leer', input: { ruta: 'PROJECT.md' } }, { type: 'tool_use', id: ids[1], name: 'leer', input: { ruta: 'notes.txt' } },
  ])
  assert.deepEqual(ms[3]!.content[0], { type: 'thinking', thinking: th2, signature: s2 })
  assert.deepEqual(ms[2]!.content.map((b) => b.tool_use_id), [ids[0], ids[1]])
  assert.doesNotMatch(mo.de('texto_parcial').map((e) => e.texto).join(''), /both at once/)
})

// ------------------------------------------------------------------------------------------ what the review R1 found (25-12-2026)

/** A server of its own, for what the scripted one cannot do: it answers by what it is asked. */
async function served(t: { after: (f: () => unknown) => void }, answer: (body: Record<string, any>, res: ServerResponse) => void): Promise<string> {
  const s = createServer((req, res) => {
    let b = ''
    req.setEncoding('utf8').on('data', (d: string) => { b += d }).on('end', () => answer(JSON.parse(b) as Record<string, any>, res))
  })
  await new Promise<void>((ok) => s.listen(0, '127.0.0.1', ok))
  t.after(() => { s.closeAllConnections(); s.close() })
  return `http://127.0.0.1:${(s.address() as AddressInfo).port}`
}
const stream = (res: ServerResponse, pieces: string[]) => void res.writeHead(200, { 'content-type': 'text/event-stream' }).end(pieces.join(''))
const refuse = (res: ServerResponse, status: number, body: object) => void res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body))
const saved = (m: Montaje) => readFileSync(join(m.datos, 'sesion.jsonl'), 'utf8').trim().split('\n').map((l) => JSON.parse(l) as Record<string, any>)

/**
 * SGLang v1.0.1 `python/sglang/srt/managers/tokenizer_manager.py`: 400 if the input plus `max_tokens` goes over the window. The input,
 * counted as a tokenizer would: `perByte` tokens a byte, and 14 for the marks of each message.
 */
async function sglang(t: { after: (f: () => unknown) => void }, window: number, base: number, perByte: number, hidden = (_turn: number) => 0) {
  const asked: { input: number; output: number; refused: boolean }[] = []
  const url = await served(t, (c, res) => {
    const messages = c.messages as { content: string }[]
    const input = base + hidden(messages.filter((x) => (x as unknown as { role: string }).role === 'user').length) + messages.slice(1).reduce((n, x) => n + 14 + Math.ceil(Buffer.byteLength(x.content) * perByte), 0)
    const output = c.max_tokens as number
    const refused = input + output > window
    asked.push({ input, output, refused })
    if (refused) refuse(res, 400, { object: 'error', message: `Requested token count exceeds the model's maximum context length of ${window} tokens. You requested a total of ${input + output} tokens: ${input} tokens from the input messages and ${output} tokens for the completion.`, type: 'BadRequestError', code: 400 })
    else stream(res, openai({ texto: 'Go on.', uso: { entrada: input, salida: 4 } }))
  })
  return { asked, url: `${url}/v1` }
}

test('the output asked for always fits in what is left of the window: a conversation goes from 75 % to 85 % on a server that refuses what does not fit (SGLang), and ends as a full context, without a single 400', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  const s = await sglang(t, 131_072, 95_000, 0.25)
  const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072 }))
  let n = 0
  // Long messages and short ones: in the short ones, the marks of the template weigh more than the text.
  for (; !mo.de('fin_respuesta').some((e) => e.como !== 'fin') && n < 40; n++) {
    mo.mandar({ tipo: 'mensaje', texto: n % 2 === 0 ? 'Sigue' : 'La base lleva cuatro agujeros. '.repeat(200), fotos: [] })
    await mo.finDeRespuesta(n + 1)
  }
  assert.equal(mo.de('fin_respuesta').at(-1)!.como, 'contexto', JSON.stringify(mo.de('error')))
  assert.deepEqual(mo.de('error').map((e) => e.codigo), ['contexto'])
  assert.ok(s.asked.at(-1)!.input > 0.8 * 131_072, 'it got to the end of the window')
  assert.ok(s.asked.every((x) => !x.refused), JSON.stringify(s.asked))
  assert.equal(s.asked[0]!.output, 32_000, 'it is only lowered when it would not fit')
  assert.ok(s.asked.at(-1)!.output < 32_000)
})

test('a text that takes more tokens than estimated (symbols: one a byte): refused once, it is asked again with the output that fits by the count of the server', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  const s = await sglang(t, 131_072, 80_000, 1)
  const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072 }))
  mo.mandar({ tipo: 'mensaje', texto: 'Hola', fotos: [] })
  await mo.finDeRespuesta()
  mo.mandar({ tipo: 'mensaje', texto: '#$(*,;)=|~'.repeat(2500), fotos: [] })
  assert.equal((await mo.finDeRespuesta(2)).como, 'fin', JSON.stringify(mo.de('error')))
  assert.deepEqual(s.asked.map((x) => x.refused), [false, true, false])
  assert.ok(s.asked[2]!.output > 20_000, 'and it is not left with a tiny one')
  // What nothing in the conversation announces (E7 of R1: 40 000 tokens from one message to the next): also by its count, and nothing is
  // said, because nothing is lost.
  const jump = await montar(t, 'openai')
  const s2 = await sglang(t, 131_072, 60_000, 0.25, (turn) => (turn > 1 ? 40_500 : 0))
  const mo1 = jump.lanzar(atHome(jump, { url: s2.url, contexto: 131_072 }))
  await conversation(mo1, 3)
  assert.deepEqual(mo1.de('fin_respuesta').map((e) => e.como), ['fin', 'fin', 'fin'], JSON.stringify(mo1.de('error')))
  assert.deepEqual(s2.asked.map((x) => [x.output, x.refused]).slice(0, 3), [[32_000, false], [32_000, true], [131_072 - s2.asked[1]!.input - 256, false]])
  assert.ok(s2.asked.length === 4 && s2.asked[3]!.output > 25_000 && !s2.asked[3]!.refused)
  assert.deepEqual(notices(mo1), [])
  // A 400 with plenty of room and about something else is not about that: it is said, as always, without asking again.
  let calls = 0
  const other = await montar(t, 'openai')
  const url = await served(t, (_c, res) => { calls++; refuse(res, 400, { error: { message: 'unknown field' } }) })
  const mo2 = other.lanzar(atHome(other, { url: `${url}/v1`, contexto: 131_072 }))
  mo2.mandar({ tipo: 'mensaje', texto: 'Hola', fotos: [] })
  assert.equal((await mo2.finDeRespuesta()).como, 'error')
  assert.equal(calls, 1)
})

test('in the cloud, a window that is only assumed does not make the answers shorter: nobody has said it ends there', { skip: sinBwrap }, async (t) => {
  // 27 000 of 32 768: what is left of a window that is known, and in the cloud with one that is not, what was always asked for.
  for (const [more, second] of [[{ own: false, window_assumed: true }, (n: number) => n === 8192], [{ own: false }, (n: number) => n < 5600], [{ own: true, window_assumed: true }, (n: number) => n < 5600]] as const) {
    const m = await montar(t, 'openai')
    m.pega.meter({ trozos: openai({ texto: 'Uno.', uso: { entrada: 27_000, salida: 10 } }) }, { trozos: openai({ texto: 'Dos.', uso: { entrada: 27_020, salida: 10 } }) })
    const mo = m.lanzar(atHome(m, { contexto: 32_768, ...more }))
    await conversation(mo, 2)
    assert.deepEqual(mo.de('fin_respuesta').map((e) => e.como), ['fin', 'fin'], JSON.stringify(mo.de('error')))
    const asked = m.pega.peticiones.map((x) => x.cuerpo.max_tokens as number)
    assert.equal(asked[0], 8192)
    assert.ok(second(asked[1]!), `${JSON.stringify(more)}: ${asked[1]}`)
  }
})

test('the worst call is reckoned with the same output that is asked for', { skip: sinBwrap }, async (t) => {
  // A window of 40 000: up to 10 000 of output (1 USD at 100 USD a million), and about 8 500 once 31 000 are taken.
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ texto: 'Uno.', uso: { entrada: 31_000, salida: 10 } }) }, { trozos: anthropic({ texto: 'Dos.', uso: { entrada: 31_020, salida: 10 } }) })
  const mo = m.lanzar({ topes: { vueltas: 20, gasto_usd: 1.0005 }, proveedor: { ...(m.empezar().proveedor as object), contexto: 40_000, precio_usd_mtok: { entrada: 0, salida: 100, cache_leida: 0 } } })
  mo.mandar({ tipo: 'mensaje', texto: 'uno', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  mo.mandar({ tipo: 'mensaje', texto: 'dos', fotos: [] })
  assert.equal((await mo.finDeRespuesta(2)).como, 'fin', JSON.stringify(mo.de('error')))
  assert.equal(m.pega.peticiones[0]!.cuerpo.max_tokens, 10_000)
  assert.ok((m.pega.peticiones[1]!.cuerpo.max_tokens as number) < 9000)
})

test('a window in which not even the instructions of TALOS fit: it is said with its figures and how to raise it, without calling the model nor sending to another agent that would do the same', { skip: sinBwrap }, async (t) => {
  // R1, G1: 4096 is what Ollama serves by default with less than 24 GB of graphics memory.
  const instrucciones = 'You design parts to be made. '.repeat(250)
  for (const [contexto, calls] of [[4096, 0], [8192, 1]] as const) {
    const m = await montar(t)
    // 7347: the first real call of Qwen3-4B with TALOS.
    m.pega.meter({ trozos: anthropic({ texto: 'Hola.', uso: { entrada: 7347, salida: 5 } }) })
    const mo = m.lanzar({ ...atHome(m, { contexto }), instrucciones })
    mo.mandar({ tipo: 'mensaje', texto: 'Design a 40 mm base.', fotos: [] })
    assert.equal((await mo.finDeRespuesta()).como, 'contexto')
    assert.equal(m.pega.peticiones.length, calls, `${contexto}`)
    const e = await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'small_window')
    const text = String(e.texto)
    assert.match(text, new RegExp(`${String(contexto).replace(/(\d)(\d{3})$/, '$1\\s?$2')} tokens`))
    assert.match(text, calls === 0 ? /unos [3-6]\s?\d{3} / : /unos 7\s?3\d\d /)
    assert.match(text, /OLLAMA_CONTEXT_LENGTH=64000 ollama serve/)
    assert.match(text, /lanza otro agente/)
    assert.doesNotMatch(mo.de('error').map((x) => x.texto).join(' '), /PROJECT\.md/)
    assert.equal((await mo.esperar((x) => x.tipo === 'estado' && x.estado === 'terminado')).motivo, 'small_window')
  }
  // Two messages written before it started: the two are what the person takes, not the instructions.
  const both = await montar(t)
  const mo2 = both.lanzar({ ...atHome(both, { contexto: 4096 }), instrucciones })
  for (const texto of ['Design a 40 mm base.', 'a'.repeat(2000)]) mo2.mandar({ tipo: 'mensaje', texto, fotos: [] })
  assert.match(String((await mo2.esperar((x) => x.tipo === 'error' && x.codigo === 'small_window')).texto), /tu mensaje unos 1\s?0\d\d:/)
  // One that starts and fills up later is a full context, as always.
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ texto: 'Uno.', uso: { entrada: 7347, salida: 5 } }) }, { trozos: anthropic({ texto: 'Dos.', uso: { entrada: 15_000, salida: 5 } }) })
  const mo = m.lanzar({ ...atHome(m, { contexto: 16_384 }), instrucciones })
  mo.mandar({ tipo: 'mensaje', texto: 'uno', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'fin')
  mo.mandar({ tipo: 'mensaje', texto: 'dos', fotos: [] })
  assert.equal((await mo.finDeRespuesta(2)).como, 'contexto')
  await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'contexto')
})

const say = (protocolo: 'openai' | 'anthropic', texto: string, more: { cut?: boolean; apart?: string } = {}) => ({
  trozos: protocolo === 'openai'
    ? openai({ texto, ...(more.cut ? { fin: 'length' } : {}), ...(more.apart ? { razonamiento: { texto: more.apart, campo: 'reasoning_content' as const } } : {}) })
    : anthropic({ texto, ...(more.cut ? { parada: 'max_tokens' } : {}), ...(more.apart ? { pensamiento: { texto: more.apart, firma: '' } } : {}) }),
})
/** Asks as many times as there are answers, one after the other. */
async function conversation(mo: Motor, answers: number) {
  for (let i = 1; i <= answers; i++) {
    mo.mandar({ tipo: 'mensaje', texto: 'Go on.', fotos: [] })
    await mo.finDeRespuesta(i)
  }
}

test('loose thinking, by what is known of the server: once it has sent some apart no text is touched; once it has mixed them, the first closing mark cuts, and with none and cut by the limit it is shown as it came, never an empty answer', { skip: sinBwrap }, async (t) => {
  // Alone on its line, as the template writes it: with nothing known, it would be cut.
  const quotes = 'The file reads.\n</think>\nand has no opening mark.'
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    m.pega.meter(say(p, 'Uno.', { apart: 'I think.' }), say(p, quotes))
    const mo = m.lanzar(atHome(m))
    await conversation(mo, 2)
    assert.deepEqual(mo.de('texto').map((e) => e.texto), ['Uno.', quotes], p)
    assert.deepEqual(notices(mo), [], p)
    const m2 = await montar(t, p)
    m2.pega.meter(say(p, '<think>I think.</think>\nUno.'), say(p, 'I will say "Dos."</think>\nDos.'), say(p, 'I think and think of the 40 mm base and', { cut: true }), say(p, 'Cuatro, without thinking.'))
    const mo2 = m2.lanzar(atHome(m2))
    await conversation(mo2, 4)
    assert.deepEqual(mo2.de('texto').map((e) => e.texto), ['Uno.', 'Dos.', 'I think and think of the 40 mm base and', 'Cuatro, without thinking.'], p)
    assert.doesNotMatch(mo2.de('texto_parcial').map((e) => e.texto).join(''), /I will say/, p)
    assert.equal(mo2.de('fin_respuesta')[2]!.como, 'salida_max', p)
  }
})

test('nothing is lost: what is taken out of the text stays in the session with both protocols, the OpenAI one never sends it back, and a text that is all thinking is an answer like any other', { skip: sinBwrap }, async (t) => {
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    m.pega.meter(say(p, 'First thought.</think>\nUno.'), say(p, 'Only a thought.</think>\n'), say(p, 'Tres.'))
    const mo = m.lanzar(atHome(m))
    await conversation(mo, 3)
    assert.deepEqual(saved(m).filter((l) => l.tipo === 'llamada').map((l) => l.loose_thinking), ['First thought.', undefined, undefined], p)
    const sent = JSON.stringify(m.pega.peticiones[2]!.cuerpo)
    if (p === 'openai') assert.doesNotMatch(sent, /First thought/)
    assert.match(sent, /Only a thought/)
    // Resuming reads it with no complaint, and sends the same as before.
    mo.mandar({ tipo: 'salir' })
    await mo.salida
    m.pega.meter(say(p, 'Cuatro.'))
    const again = m.lanzar({ ...atHome(m), retomar: true })
    await conversation(again, 1)
    assert.deepEqual(notices(again), [], p)
    if (p === 'openai') assert.doesNotMatch(JSON.stringify(m.pega.peticiones[3]!.cuerpo), /First thought/)
  }
})

test('stopped before its closing mark on a server that mixes them: what had been written is shown, instead of nothing', { skip: sinBwrap }, async (t) => {
  // R1, E4: 0 `texto_parcial` in an answer of 2,5 s.
  const m = await montar(t, 'openai')
  const pieces = Array.from({ length: 400 }, (_, i) => `data: ${JSON.stringify({ choices: [{ index: 0, delta: { content: `frase ${i}. ` }, finish_reason: null }] })}\n\n`)
  m.pega.meter(say('openai', '<think>I think.</think>\nUno.'), { trozos: pieces, lento: 10 })
  const mo = m.lanzar(atHome(m))
  await conversation(mo, 1)
  const n = mo.eventos.length
  mo.mandar({ tipo: 'mensaje', texto: 'Go on.', fotos: [] })
  while (m.pega.peticiones.length < 2) await new Promise((ok) => setTimeout(ok, 10))
  await new Promise((ok) => setTimeout(ok, 500))
  mo.mandar({ tipo: 'parar' })
  assert.equal((await mo.finDeRespuesta(2)).como, 'parado')
  assert.match(mo.eventos.slice(n).filter((e) => e.tipo === 'texto_parcial').map((e) => e.texto).join(''), /^frase 0\. frase 1\. /)
})

test('a server that refuses the thinking blocks TALOS makes (no signature): asked again once without them, whatever its 400 says, and they do not go again', { skip: sinBwrap }, async (t) => {
  // R1, E1.
  const m = await montar(t)
  const sent: number[] = []
  let n = 0
  const url = await served(t, (c, res) => {
    const blocks = (c.messages as { content: { type: string; signature?: string }[] }[]).flatMap((x) => x.content).filter((b) => b.type === 'thinking')
    sent.push(blocks.length)
    if (blocks.some((b) => !b.signature)) return refuse(res, 400, { type: 'error', error: { type: 'invalid_request_error', message: 'messages.1.content.0: Input should be valid' } })
    stream(res, anthropic({ texto: `Thought ${++n}.</think>\nAnswer ${n}.` }))
  })
  const mo = m.lanzar(atHome(m, { url }))
  await conversation(mo, 4)
  assert.deepEqual(mo.de('texto').map((e) => e.texto), [1, 2, 3, 4].map((i) => `Answer ${i}.`), JSON.stringify(mo.de('error')))
  assert.deepEqual(sent, [0, 1, 0, 0, 0])
  // A 400 with none of those blocks in it is said the first time.
  let calls = 0
  const other = await montar(t)
  const url2 = await served(t, (_c, res) => { calls++; refuse(res, 400, { error: { message: 'no' } }) })
  const mo2 = other.lanzar(atHome(other, { url: url2 }))
  await conversation(mo2, 1)
  assert.equal(calls, 1)
})

test('a server of the person that does not start to reply in the time `fetch` waits: asked again once, said, and then it stops with its cause; in the cloud, the usual retries', { skip: sinBwrap }, async (t) => {
  let calls = 0
  const silent = createServer((q) => { calls++; q.resume() })
  await new Promise<void>((ok) => silent.listen(0, '127.0.0.1', ok))
  t.after(() => { silent.closeAllConnections(); silent.close() })
  const url = `http://127.0.0.1:${(silent.address() as AddressInfo).port}`
  // The dispatcher of Node's `fetch`, with 200 ms instead of 300 s.
  const shorter = "await fetch('data:,x');const k=Symbol.for('undici.globalDispatcher.1');globalThis[k]=new globalThis[k].constructor({headersTimeout:200})"
  const env = { NODE_OPTIONS: `--import data:text/javascript,${encodeURIComponent(shorter)}` }
  const m = await montar(t)
  const mo = m.lanzar(atHome(m, { url }), env)
  await conversation(mo, 1)
  assert.equal(calls, 2)
  assert.deepEqual(mo.de('error').map((e) => e.codigo), ['reintento', 'proveedor'])
  assert.match(String(mo.de('error')[0]!.texto), /no cabe en su gráfica\. Se vuelve a intentar \(1 de 1\)/)
  assert.match(String(mo.de('error')[1]!.texto), /No se le vuelve a pedir; prueba con un modelo más pequeño/)
  calls = 0
  const cloud = m.lanzar({ ...atHome(m, { url, own: false }), sesion: 'ses_2', datos: join(m.raiz, 'datos', 'ses_2') }, env)
  await conversation(cloud, 1)
  assert.equal(calls, 4)
})

// ------------------------------------------------------------------------------------------ what the review R2 found (25-12-2026)

/** A server that refuses what `refuses` says, with its words, and answers the rest. `inside`: the error comes in a 200, as SGLang sends it when streaming. */
async function picky(t: { after: (f: () => unknown) => void }, p: 'openai' | 'anthropic', refuses: (output: number, turn: number) => string | null, o: { inside?: boolean; input?: (turn: number) => number; cut?: (turn: number) => boolean } = {}) {
  const asked: number[] = []
  const url = await served(t, (c, res) => {
    const output = c.max_tokens as number
    asked.push(output)
    const turn = (c.messages as { role: string }[]).filter((x) => x.role === 'user').length
    const message = refuses(output, turn)
    // SGLang v1.0.1: `ErrorResponse` in entrypoints/openai/protocol.py, and entrypoints/anthropic/serving.py l.1171 and l.1366.
    const error = p === 'openai' ? { error: { object: 'error', message, type: 'BadRequestError', code: 400 } } : { type: 'error', error: { type: 'invalid_request_error', message } }
    if (message !== null) return o.inside ? stream(res, [p === 'openai' ? `data: ${JSON.stringify(error)}\n\n` : `event: error\ndata: ${JSON.stringify(error)}\n\n`]) : refuse(res, 400, error)
    const uso = { entrada: o.input?.(turn) ?? 9000, salida: 20 }
    const cut = o.cut?.(turn) === true
    stream(res, p === 'openai' ? openai({ texto: 'Go on.', uso, ...(cut ? { fin: 'length' } : {}) }) : anthropic({ texto: 'Go on.', uso, ...(cut ? { parada: 'max_tokens' } : {}) }))
  })
  return { asked, url: p === 'openai' ? `${url}/v1` : url }
}
const wide = (s: string) => s.replace(/\s/g, ' ')

test('a server that limits the output (R2-1): the limit it gives is what is asked from then on, without another double request; its words are shown once, and a cut answer says why', { skip: sinBwrap }, async (t) => {
  const limits = [
    ['openai', 16_384, 'max_tokens is too large: 32000. This model supports at most 16384 completion tokens, whereas you provided 32000.'],
    ['openai', 8192, '`max_tokens` must be less than or equal to `8192`, the maximum value for `max_tokens` is less than the `context_window` for this model'],
    ['openai', 8192, 'Invalid max_tokens value, the valid range of max_tokens is [1, 8192]'],
    ['anthropic', 512, 'max_tokens: 32000 > 512, which is the maximum allowed number of output tokens for nemotron'],
  ] as const
  for (const [p, limit, message] of limits) {
    const m = await montar(t, p)
    const s = await picky(t, p, (output) => (output > limit ? message : null), { cut: (turn) => turn === 3 })
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072 }))
    await conversation(mo, 4)
    assert.deepEqual(s.asked, [32_000, limit, limit, limit, limit], message)
    assert.deepEqual(mo.de('fin_respuesta').map((e) => e.como), ['fin', 'fin', 'salida_max', 'fin'])
    const said = notices(mo).map(wide)
    assert.equal(said.length, 2, JSON.stringify(said))
    assert.ok(said[0]!.includes(message) && said[0]!.includes(wide(miles(limit))), said[0])
    assert.match(said[1]!, new RegExp(`cortada.*${wide(miles(limit))}`))
  }
})

test('a server whose limit goes down each time it is asked: a few times and it is a failure, not one request after another', { skip: sinBwrap }, async (t) => {
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    const s = await picky(t, p, (output) => `This model supports at most ${output - 1} completion tokens`)
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072 }))
    await conversation(mo, 1)
    assert.equal(mo.de('fin_respuesta')[0]!.como, 'error')
    assert.deepEqual(s.asked, [32_000, 31_999, 31_998, 31_997, 31_996])
    assert.match(String(mo.de('error').at(-1)!.texto), /at most 31995 completion tokens/, 'with the last words of the server')
  }
})

test('a limit of the output and no room for it either: the limit is kept, and what fits is asked for', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  const s = await picky(t, 'openai', (output) => (output > 12_000 ? 'This model supports at most 12000 completion tokens' : 54_000 + output > 65_536 ? "This model's maximum context length is 65536 tokens. However, your request has 54000 input tokens." : null), { input: () => 54_000 })
  const mo = m.lanzar(atHome(m, { url: s.url, contexto: 65_536 }))
  await conversation(mo, 2)
  assert.deepEqual(s.asked.slice(0, 3), [16_384, 12_000, 65_536 - 54_000 - 256])
  assert.ok(s.asked.length === 4 && s.asked[3]! > 11_000, s.asked.join())
})

test('a server that works with fewer tokens than TALOS counted on (R3): it is counted on what it says from then on, said once, and the agent stops at 85 % of that', { skip: sinBwrap }, async (t) => {
  // SGLang states the window of the model and takes what fits in the graphics card; vLLM, with a window TALOS had to assume.
  const cases = [
    ['openai', 131_072, 40_000, (n: number, input: number, output: number) => `Requested token count exceeds the model's maximum context length. This model's maximum context length is ${n} tokens on this server. You requested a total of ${input + output} tokens: ${input} tokens from the input messages and ${output} tokens for the completion.`],
    ['anthropic', 32_768, 16_384, (n: number, input: number, output: number) => `'max_tokens' or 'max_completion_tokens' is too large: ${output}. This model's maximum context length is ${n} tokens and your request has ${input} input tokens (${output} > ${n} - ${input}).`],
  ] as const
  for (const [p, thought, real, message] of cases) {
    const m = await montar(t, p)
    const input = (turn: number) => Math.round((turn === 5 ? 0.9 : 0.5) * real) + 10 * turn
    const s = await picky(t, p, (output, turn) => (input(turn) + output > real ? message(real, input(turn), output) : null), { input })
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: thought, ...(p === 'anthropic' ? { window_assumed: true } : {}) }))
    await conversation(mo, 5)
    assert.deepEqual(mo.de('fin_respuesta').map((e) => e.como), ['fin', 'fin', 'fin', 'fin', 'contexto'], JSON.stringify(mo.de('error')))
    // One double request, the first; the last one is refused because it no longer fits, and it is not asked again.
    assert.equal(s.asked.length, 6, s.asked.join())
    // What is always asked for with a window of that size.
    assert.deepEqual(s.asked.slice(1, 5), Array(4).fill(real / 4))
    const said = notices(mo).map(wide)
    assert.equal(said.length, 1, JSON.stringify(said))
    assert.ok(said[0]!.includes(wide(miles(real))) && said[0]!.includes(wide(miles(thought))) && said[0]!.includes(`is ${real} tokens`), said[0])
    assert.ok(mo.de('contexto').every((e) => e.maximo === real))
  }
})

test('a server that says it does not fit but not how much it takes (vLLM: «at least»): a short answer that once, which brings the count', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  const s = await picky(t, 'openai', (output) => (50_000 + output > 65_536 ? `This model's maximum context length is 65536 tokens. However, your prompt contains at least ${65_536 - output + 1} input tokens, which exceeds this limit even without any output tokens. Please reduce the length of the input prompt.` : null), { input: () => 50_000 })
  const mo = m.lanzar(atHome(m, { url: s.url, contexto: 65_536 }))
  await conversation(mo, 2)
  assert.deepEqual(s.asked.slice(0, 2), [16_384, 1024])
  assert.ok(s.asked.length === 3 && s.asked[2]! > 14_000, s.asked.join())
  assert.deepEqual(notices(mo), [])
})

test('a failure in the middle of an answer is not a refusal (R3), whatever its code and its words: it is asked again as always, and no answer is made shorter', { skip: sinBwrap }, async (t) => {
  // vLLM 0.11 to 0.17 send any failure of theirs half way with code 400; the first text is that of the harmony library.
  for (const message of ['unexpected tokens remaining in message header: ["to=functions.write"]', "Expecting ',' delimiter: line 1 column 40 (char 39)", "This model's maximum context length is 2048 tokens. However, your request has 900 input tokens."]) {
    for (const p of ['openai', 'anthropic'] as const) {
      const m = await montar(t, p)
      const asked: number[] = []
      const url = await served(t, (c, res) => {
        asked.push(c.max_tokens as number)
        const uso = { entrada: 9000, salida: 20 }
        if (asked.length !== 2) return stream(res, p === 'openai' ? openai({ texto: 'Go on.', uso }) : anthropic({ texto: 'Go on.', uso }))
        const error = p === 'openai' ? `data: ${JSON.stringify({ error: { message, type: 'BadRequestError', code: 400 } })}\n\n` : `event: error\ndata: ${JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message } })}\n\n`
        stream(res, [...(p === 'openai' ? openai({ texto: 'I will look', uso }).slice(0, 2) : anthropic({ texto: 'I will look', uso }).slice(0, 3)), error])
      })
      const mo = m.lanzar(atHome(m, { url: p === 'openai' ? `${url}/v1` : url, contexto: 131_072 }))
      await conversation(mo, 3)
      // As before these changes: the OpenAI one is asked again; the Anthropic one says the error, and the agent goes on.
      assert.deepEqual(mo.de('fin_respuesta').map((e) => e.como), ['fin', p === 'openai' ? 'fin' : 'error', 'fin'], JSON.stringify(mo.de('error')))
      assert.deepEqual(asked, Array(p === 'openai' ? 4 : 3).fill(32_000), message)
      assert.deepEqual(notices(mo), [])
    }
  }
})

test('in the cloud a 400 is said the first time, whatever it says: no answer is made shorter', { skip: sinBwrap }, async (t) => {
  for (const p of ['openai', 'anthropic'] as const) {
    for (const inside of [false, true]) {
      const m = await montar(t, p)
      const s = await picky(t, p, (output) => (output > 16_384 ? 'This model supports at most 16384 completion tokens' : null), { inside })
      const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072, own: false }))
      await conversation(mo, 1)
      assert.equal(mo.de('fin_respuesta')[0]!.como, 'error')
      assert.ok(s.asked.every((x) => x === 32_000), JSON.stringify(s.asked))
      // As before: OpenAI's error inside a 200 is retried as a cut answer.
      assert.equal(s.asked.length, p === 'openai' && inside ? 4 : 1)
    }
  }
})

test('an answer cut half way that was charged counts before asking again: the spending cap stops it', { skip: sinBwrap }, async (t) => {
  // 32 000 of input at 10 USD a million: 0.32 for each cut answer, so the second one already goes over the cap.
  const m = await montar(t)
  const half = () => ({ trozos: anthropic({ texto: 'Half of it', uso: { entrada: 32_000, salida: 5 } }).slice(0, 3) })
  m.pega.meter(half(), half(), half(), half())
  const mo = m.lanzar({ topes: { vueltas: 20, gasto_usd: 0.6 }, proveedor: { ...(m.empezar().proveedor as object), contexto: 40_000, precio_usd_mtok: { entrada: 10, salida: 1, cache_leida: 1 } } })
  mo.mandar({ tipo: 'mensaje', texto: 'uno', fotos: [] })
  assert.equal((await mo.finDeRespuesta()).como, 'tope_gasto', JSON.stringify(mo.de('error')))
  assert.equal(m.pega.peticiones.length, 2)
})

test('in the cloud, a window that does not hold the first message is not said to be raised where the model is served', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const mo = m.lanzar({ ...atHome(m, { contexto: 4096, own: false }), instrucciones: 'You design parts to be made. '.repeat(250) })
  mo.mandar({ tipo: 'mensaje', texto: 'Design a 40 mm base.', fotos: [] })
  const text = String((await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'small_window')).texto)
  assert.doesNotMatch(text, /OLLAMA|donde sirves/)
  assert.match(text, /con un modelo de más contexto o con un mensaje más corto/)
})

test('a window that is only assumed (R2-3): it is said to be so, not that the model works with it, nor to raise it; it stops where it did', { skip: sinBwrap }, async (t) => {
  for (const own of [true, false]) {
    const m = await montar(t)
    const mo = m.lanzar(atHome(m, { contexto: 32_768, own, window_assumed: true }))
    mo.mandar({ tipo: 'mensaje', texto: 'Design it like this. '.repeat(3000), fotos: [] })
    assert.equal((await mo.finDeRespuesta()).como, 'contexto')
    const text = wide(String((await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'small_window')).texto))
    assert.match(text, /^No se sabe con cuántos tokens trabaja este modelo: se suponen 32 768\./)
    assert.doesNotMatch(text, /trabaja con 32|[Ss]úbelo|OLLAMA/)
    assert.equal(m.pega.peticiones.length, 0)
    // What fits in the assumed one is sent, as always.
    const m2 = await montar(t)
    m2.pega.meter({ trozos: anthropic({ texto: 'Uno.' }) })
    const mo2 = m2.lanzar(atHome(m2, { contexto: 32_768, own, window_assumed: true }))
    await conversation(mo2, 1)
    assert.equal(mo2.de('fin_respuesta')[0]!.como, 'fin')
  }
  const m = await montar(t)
  const mo = m.lanzar(atHome(m, { window_assumed: 'yes' }))
  assert.match(String((await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'mensaje_no_valido')).texto), /window_assumed/)
})

test('figures count a token each (R2-2): a STEP file pasted is asked for right at the first go', { skip: sinBwrap }, async (t) => {
  const line = "#1234=CARTESIAN_POINT('',(12.3456789,-98.7654321,0.0123456));\n"
  const m = await montar(t, 'openai')
  // One token a figure and one every three of the other bytes.
  const count = (x: string) => (x.match(/\d/g) ?? []).length + Math.ceil(x.replace(/\d/g, '').length / 3)
  const asked: { input: number; output: number }[] = []
  const url = await served(t, (c, res) => {
    const input = 20_000 + (c.messages as { content: string }[]).slice(1).reduce((n, x) => n + count(x.content), 0)
    asked.push({ input, output: c.max_tokens as number })
    if (input + c.max_tokens > 65_536) refuse(res, 400, { error: { message: 'Requested token count exceeds the maximum context length', code: 400 } })
    else stream(res, openai({ texto: 'Read.', uso: { entrada: input, salida: 4 } }))
  })
  const mo = m.lanzar(atHome(m, { url: `${url}/v1`, contexto: 65_536 }))
  mo.mandar({ tipo: 'mensaje', texto: 'Hola', fotos: [] })
  await mo.finDeRespuesta()
  mo.mandar({ tipo: 'mensaje', texto: line.repeat(740), fotos: [] })
  assert.equal((await mo.finDeRespuesta(2)).como, 'fin', JSON.stringify(mo.de('error')))
  assert.equal(asked.length, 2, JSON.stringify(asked))
  assert.ok(asked[1]!.input > 50_000)
  assert.deepEqual(notices(mo), [])
  // In the cloud it is reckoned as always: 45 880 bytes, half as many tokens.
  const m2 = await montar(t, 'openai')
  const s2 = await picky(t, 'openai', () => null, { input: () => 20_000 })
  const cloud = m2.lanzar(atHome(m2, { url: s2.url, contexto: 65_536, own: false }))
  cloud.mandar({ tipo: 'mensaje', texto: 'Hola', fotos: [] })
  await cloud.finDeRespuesta()
  cloud.mandar({ tipo: 'mensaje', texto: line.repeat(740), fotos: [] })
  await cloud.finDeRespuesta(2)
  assert.deepEqual(s2.asked, [16_384, 16_384])
})

test('the refusal inside a 200 (SGLang when streaming) is treated the same with both protocols, and one of space is not taken for a limit nor said', { skip: sinBwrap }, async (t) => {
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    const input = (turn: number) => (turn === 1 ? 30_000 : 50_500)
    const s = await picky(t, p, (output, turn) => (input(turn) + output > 65_536 ? `Requested token count exceeds the model's maximum context length of 65536 tokens. You requested a total of ${input(turn) + output} tokens: ${input(turn)} tokens from the input messages and ${output} tokens for the completion.` : null), { inside: true, input })
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: 65_536 }))
    await conversation(mo, 3)
    assert.deepEqual(mo.de('fin_respuesta').map((e) => e.como), ['fin', 'fin', 'fin'], JSON.stringify(mo.de('error')))
    assert.deepEqual(s.asked.slice(0, 3), [16_384, 16_384, 65_536 - 50_500 - 256], p)
    assert.ok(s.asked.length === 4 && s.asked[3]! > 14_000, `${p}: ${s.asked.join()}`)
    assert.equal(mo.de('error').filter((e) => e.codigo === 'reintento').length, 0)
    assert.deepEqual(notices(mo), [])
  }
})

test('if by what the server says it no longer fits, it ends as a full context, never in one 400 after another', { skip: sinBwrap }, async (t) => {
  const message = 'request (40000 tokens) exceeds the available context size (32768 tokens), try increasing it'
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    const s = await picky(t, p, (_output, turn) => (turn > 1 ? message : null))
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: 65_536 }))
    await conversation(mo, 2)
    assert.equal(mo.de('fin_respuesta')[1]!.como, 'contexto')
    assert.match(String((await mo.esperar((x) => x.tipo === 'error' && x.codigo === 'contexto')).texto), /PROJECT\.md/)
    assert.ok(notices(mo).length === 1 && notices(mo)[0]!.includes(message), JSON.stringify(notices(mo)))
    assert.equal(s.asked.length, 2, s.asked.join())
    mo.mandar({ tipo: 'mensaje', texto: 'And now?', fotos: [] })
    await mo.esperar(() => mo.de('error').filter((x) => x.codigo === 'contexto').length === 2)
    assert.equal(s.asked.length, 2)
    // From the first message, another agent would do the same: it is said with the figures of the server, not with what was assumed.
    const m2 = await montar(t, p)
    const s2 = await picky(t, p, () => message)
    const mo2 = m2.lanzar(atHome(m2, { url: s2.url, contexto: 65_536, window_assumed: true }))
    await conversation(mo2, 1)
    const small = wide(String((await mo2.esperar((x) => x.tipo === 'error' && x.codigo === 'small_window')).texto))
    assert.match(small, /trabaja con 32 768 tokens.*unos 39 9\d\d y tu mensaje.*OLLAMA_CONTEXT_LENGTH/)
    assert.doesNotMatch(small, /PROJECT\.md/)
    assert.equal(s2.asked.length, 1)
  }
})

test('a 400 with no figures is said as it is, whatever it names, and does not end the agent nor shorten its answers', { skip: sinBwrap }, async (t) => {
  for (const message of ["Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.", 'Cannot use chat template functions because tokenizer.chat_template is not set', '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set', 'DeepSeekR1ReasoningParser reasoning parser could not locate think start/end tokens in the tokenizer!', 'Prompt contains invalid tokens', 'Too many tokens requested.']) {
    const m = await montar(t, 'openai')
    const s = await picky(t, 'openai', () => message)
    const mo = m.lanzar(atHome(m, { url: s.url, contexto: 131_072 }))
    await conversation(mo, 1)
    assert.equal(mo.de('fin_respuesta')[0]!.como, 'error')
    assert.equal(s.asked.length, 1, message)
    assert.ok(mo.de('error').some((e) => e.codigo === 'proveedor' && String(e.texto).includes(message)))
    await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_mensaje', mo.eventos.findIndex((e) => e.tipo === 'fin_respuesta'))
  }
})

test('refused for its thinking blocks with the window half full: without them it is asked again with the whole output (R2-10)', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  const asked: [number, number][] = []
  let n = 0
  const url = await served(t, (c, res) => {
    const blocks = (c.messages as { content: { type: string }[] }[]).flatMap((x) => x.content).filter((b) => b.type === 'thinking').length
    asked.push([blocks, c.max_tokens as number])
    if (blocks > 0) return refuse(res, 400, { type: 'error', error: { type: 'invalid_request_error', message: 'messages.1.content.0.thinking.signature: Field required (context: thinking block)' } })
    stream(res, anthropic({ texto: `Thought ${++n}.</think>\nAnswer ${n}.`, uso: { entrada: 60_000, salida: 20 } }))
  })
  const mo = m.lanzar(atHome(m, { url, contexto: 131_072 }))
  await conversation(mo, 2)
  assert.deepEqual(asked, [[0, 32_000], [1, 32_000], [0, 32_000]])
  assert.deepEqual(notices(mo).filter((x) => /signature/.test(x)), [])
})

test('a single `</think>` of the answer does not mark the server (R2-6): the next ones are left whole, cut or not', { skip: sinBwrap }, async (t) => {
  for (const p of ['openai', 'anthropic'] as const) {
    const m = await montar(t, p)
    const quoted = 'The template closes it with `</think>` and then answers.'
    m.pega.meter(say(p, 'The block ends like this\n</think>\nand then it answers.'), say(p, 'A long answer that the limit cuts', { cut: true }), say(p, quoted), say(p, 'And so\n</think>\nit ends.'), say(p, quoted))
    const mo = m.lanzar(atHome(m))
    await conversation(mo, 5)
    assert.deepEqual(mo.de('texto').map((e) => e.texto).filter((_, i) => i !== 0 && i !== 3), ['A long answer that the limit cuts', quoted, quoted], p)
    assert.equal(notices(mo).filter((x) => /--reasoning-parser/.test(x)).length, 1)
    assert.equal(notices(mo).filter((x) => /no ha contestado nada/.test(x)).length, 0)
  }
})

test('thinking with a tool call behind and nothing said: the call is what there is to show, and the thinking stays out of the text', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  m.pega.meter({ trozos: openai({ texto: '<think>I need the brief.</think>\n', llamadas: [{ id: 'call_1', nombre: 'leer', args: '{"ruta":"PROJECT.md"}' }] }) }, say('openai', 'Read.'))
  const mo = m.lanzar(atHome(m))
  await conversation(mo, 1)
  assert.deepEqual(mo.de('texto').map((e) => e.texto), ['', 'Read.'])
  assert.equal(mo.de('resultado').length, 1)
})
