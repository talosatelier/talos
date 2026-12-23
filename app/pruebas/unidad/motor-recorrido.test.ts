// Motor (MOTOR.md §3 y §4), el proceso entero por `talos-motor/1`, sin red: proveedores de pega de los dos protocolos y un
// `talos-mcp` de pega. Recorrido: encargo → escribe un STEP (con permiso) → pide una prueba de TALOS → recibe el recibo. Además:
// lo negado sin preguntar, «recordar», parar, topes de vueltas y de gasto, contexto al 85 %, reintentos, la clave que no vale,
// sesión en disco y retomar, sin encierro no arranca, y la clave no aparece en el entorno ni en los argumentos de nadie.
import assert from 'node:assert/strict'
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { BWRAP, sinBwrap } from '../bwrap.ts'
import { anthropic, openai, proveedorPega, type Pega } from '../motor-pega.ts'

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
    this.h = spawn(process.execPath, [MOTOR], { stdio: ['pipe', 'pipe', 'pipe'], env: { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: process.env.HOME ?? '/tmp', TALOS_MOTOR_ESPERA_BASE_MS: '10', TALOS_VENTANA_IDIOMA: 'es', ...env } })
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
  const estado = join(raiz, 'estado')
  const datos = join(raiz, 'datos', 'ses_1')
  mkdirSync(proyecto, { recursive: true })
  mkdirSync(estado, { recursive: true })
  writeFileSync(join(proyecto, 'PROYECTO.md'), '# Encargo\nUna base de 40 mm.\n')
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
    herramientas_talos: { orden: process.execPath, args: [MCP_PEGA], env: { TALOS_ESTADO: estado, TALOS_PEGA_ENTORNO: join(raiz, 'entorno-mcp.json') } },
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
    { trozos: anthropic({ texto: 'Escribo la base.', herramientas: [{ id: 'toolu_e', nombre: 'escribir', entrada: { ruta: 'piezas/base.step', contenido: STEP } }], uso: { entrada: 1000, salida: 200 } }) },
    { trozos: anthropic({ herramientas: [{ id: 'toolu_p', nombre: 'mcp__talos__probar', entrada: { carpeta_base: m.proyecto, pieza: 'piezas/base.step' } }], uso: { entrada: 1300, salida: 60 } }) },
    { trozos: anthropic({ texto: 'La base pasa la prueba (recibo rec_1).', uso: { entrada: 1500, salida: 30 } }) },
  )
  const mo = m.lanzar()
  const inicio = await mo.esperar((e) => e.tipo === 'inicio')
  assert.deepEqual(inicio.herramientas, ['leer', 'listar', 'buscar', 'escribir', 'editar', 'terminal', 'ver_imagen', 'mcp__talos__probar'])
  assert.deepEqual(inicio.mcp, [{ nombre: 'talos', estado: 'conectado' }])
  assert.equal(inicio.protocolo, 'talos-motor/1')
  assert.equal(inicio.tope_gasto, true)
  mo.mandar({ tipo: 'mensaje', texto: 'Diseña la base de PROYECTO.md y pruébala.', fotos: [] })
  const pedido = await mo.esperar((e) => e.tipo === 'permiso.pedido')
  assert.equal(pedido.herramienta, 'escribir')
  assert.deepEqual(JSON.parse(pedido.entrada as string), { ruta: 'piezas/base.step', contenido: STEP }, 'lo que se enseña es lo que se ejecuta')
  assert.equal(existsSync(join(m.proyecto, 'piezas', 'base.step')), false, 'sin permiso, no se escribe')
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'espera_permiso')
  mo.mandar({ tipo: 'permiso', peticion: pedido.peticion, decision: 'si', recordar: false })
  const fin = await mo.finDeRespuesta()
  assert.equal(fin.como, 'fin')
  assert.equal(readFileSync(join(m.proyecto, 'piezas', 'base.step'), 'utf8'), STEP)
  const recibo = JSON.parse(readFileSync(join(m.estado, 'recibos', 'rec_1.json'), 'utf8'))
  assert.equal(recibo.veredicto, 'pasa')
  const resultados = mo.de('resultado')
  assert.equal(resultados.length, 2)
  assert.equal(resultados[1]!.error, false)
  assert.match(resultados[1]!.contenido as string, /"veredicto":"pasa"/)
  // El modelo recibe el recibo en la tercera llamada, como tool_result del mcp__talos__probar.
  const ms = m.pega.peticiones[2]!.cuerpo.messages as { role: string; content: Record<string, unknown>[] }[]
  const tr = ms.at(-1)!.content[0]!
  assert.equal(tr.type, 'tool_result')
  assert.equal(tr.tool_use_id, 'toolu_p')
  assert.match(JSON.stringify(tr.content), /rec_1/)
  assert.ok(JSON.stringify(tr.content).includes(recibo.huella))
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
  assert.deepEqual(JSON.parse(readFileSync(join(m.raiz, 'entorno-mcp.json'), 'utf8')).args, ['--raiz', m.proyecto])
  assert.equal(m.pega.peticiones[0]!.cabeceras['x-api-key'], CLAVE)
  mo.mandar({ tipo: 'salir' })
  assert.equal(await mo.salida, 0)
})

test('recorrido (OpenAI): argumentos mal formados → error al modelo, que lo repite bien; prueba de TALOS y recibo', { skip: sinBwrap }, async (t) => {
  const m = await montar(t, 'openai')
  writeFileSync(join(m.proyecto, 'base.step'), STEP)
  m.pega.meter(
    { trozos: openai({ llamadas: [{ id: 'call_1', nombre: 'mcp__talos__probar', args: `{"carpeta_base": "${m.proyecto}", "pieza": ` }] }) },
    { trozos: openai({ llamadas: [{ id: 'call_2', nombre: 'mcp__talos__probar', args: JSON.stringify({ carpeta_base: m.proyecto, pieza: 'base.step' }) }] }) },
    { trozos: openai({ texto: 'Pasa.', uso: { entrada: 500, salida: 5, coste: 0.002 } }) },
  )
  const mo = m.lanzar()
  mo.mandar({ tipo: 'mensaje', texto: 'Prueba base.step', fotos: [] })
  const fin = await mo.finDeRespuesta()
  assert.equal(fin.como, 'fin')
  const r = mo.de('resultado')
  assert.equal(r[0]!.error, true)
  assert.match(r[0]!.contenido as string, /no son JSON válido/)
  assert.equal(r[1]!.error, false)
  assert.match(r[1]!.contenido as string, /rec_1/)
  const ms = m.pega.peticiones[1]!.cuerpo.messages as Record<string, unknown>[]
  assert.deepEqual(ms.slice(-2).map((x) => x.role), ['assistant', 'tool'])
  assert.equal((ms.at(-2)!.tool_calls as { function: { arguments: string } }[])[0]!.function.arguments, '{}', 'lo mal formado vuelve como objeto vacío')
  assert.match(ms.at(-1)!.content as string, /no son JSON válido/)
  assert.equal(m.pega.peticiones[0]!.cabeceras.authorization, `Bearer ${CLAVE}`)
  // Dos llamadas por la lista y una con el coste del proveedor: se suman; vale la lista.
  assert.equal(fin.coste_de, 'precio_de_la_lista')
})

test('permisos: lo negado no se pregunta; «no» llega al modelo; «recordar» vale para esa herramienta, no si nombra a claude', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter(
    { trozos: anthropic({ herramientas: [
      { id: 'toolu_1', nombre: 'escribir', entrada: { ruta: join(m.estado, 'recibos', 'falso.json'), contenido: '{}' } },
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
  assert.match(r[0]!, /se lee, no se escribe/)
  assert.match(r[1]!, /Fuera de la carpeta del proyecto/)
  assert.match(r[2]!, /La persona ha dicho que no: no borres/)
  assert.equal(existsSync(join(m.estado, 'recibos', 'falso.json')), false)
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
  assert.match(JSON.stringify(ultimo[0]!.content), /parado/)
  assert.deepEqual(ultimo.at(-1), { type: 'text', text: 'sigue' })
})

test('topes: de vueltas; de gasto mirado antes de llamar (no sale la petición); sin precio, solo vueltas y se dice', { skip: sinBwrap }, async (t) => {
  const m = await montar(t)
  m.pega.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }] }) })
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
  m.pega.meter({ trozos: anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }], uso: { entrada: 8600, salida: 100 } }) })
  const mo = m.lanzar({ proveedor: { ...(m.empezar().proveedor as object), contexto: 10_000 } })
  mo.mandar({ tipo: 'mensaje', texto: 'hola', fotos: [] })
  const f = await mo.finDeRespuesta()
  assert.equal(f.como, 'contexto')
  assert.match(mo.de('resultado')[0]!.contenido as string, /contexto está casi lleno/, 'la herramienta pedida no se hace')
  await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'contexto')
  await mo.esperar((e) => e.tipo === 'estado' && e.estado === 'terminado')
  const n = mo.eventos.length
  mo.mandar({ tipo: 'mensaje', texto: 'otra', fotos: [] })
  await mo.esperar((e) => e.tipo === 'error' && e.codigo === 'contexto', n)
  assert.equal(m.pega.peticiones.length, 1)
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
  mkdirSync(join(m.proyecto, 'fotos'))
  writeFileSync(join(m.proyecto, 'fotos', 'boceto.png'), PNG)
  m.pega.meter({ trozos: anthropic({ texto: 'Veo el boceto.' }) })
  const a = m.lanzar()
  a.mandar({ tipo: 'mensaje', texto: 'mira', fotos: [{ ruta: 'fotos/boceto.png', tipo: 'image/png', comentario: 'la pata, más gruesa' }] })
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
  // Un talos-mcp que tarda en contestar: el motor sigue arrancando mientras llegan el encargo y «parar».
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
  // Un talos-mcp que tarda en arrancar: «salir» llega con el motor esperándolo.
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
    { trozos: anthropic({ herramientas: [{ id: 'toolu_p', nombre: 'mcp__talos__probar', entrada: { carpeta_base: m.proyecto, pieza: 'base.step' } }] }) },
    { trozos: anthropic({ texto: 'Veo el render.' }) },
  )
  const mo = m.lanzar({ datos, herramientas_talos: { ...talos, env: { ...talos.env, TALOS_PEGA_IMAGEN: '1' } } })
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
  assert.match(JSON.stringify(ms[2]!.content[0]), /se cortó antes de acabar esta herramienta/)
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
  m.pega.meter({ trozos: anthropic({ texto: 'x'.repeat(5000), herramientas: [{ id: 'toolu_1', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }], uso: { entrada: 100, salida: 10 } }) })
  const mo = m.lanzar()
  await mo.esperar((e) => e.tipo === 'inicio')
  discoLleno(mo, 2500)
  mo.mandar({ tipo: 'mensaje', texto: 'lee PROYECTO.md', fotos: [] })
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
  assert.match(JSON.stringify(ms[2]!.content[0]), /se cortó antes de acabar esta herramienta/)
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
  const base = anthropic({ herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }] })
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
    { trozos: anthropic({ herramientas: [{ id: 'toolu_h', nombre: 'terminal', entrada: { orden: 'hola-talos; echo "estado=$TALOS_ESTADO"' } }] }) },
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
  assert.match(JSON.stringify(m.pega.peticiones[0]!.cuerpo.system), /no se han podido montar/)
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
    { trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-1' }, herramientas: [{ id: 'toolu_l', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }] }) },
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
  m.pega.meter({ trozos: anthropic({ pensamiento: { texto: '', firma: 'FIRMA-3' }, herramientas: [{ id: 'toolu_m', nombre: 'leer', entrada: { ruta: 'PROYECTO.md' } }] }) }, { trozos: anthropic({ texto: 'Sigo.' }) })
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
  assert.match(a.registro.join(''), /400 de firma de razonamiento: se repite una vez/)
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
