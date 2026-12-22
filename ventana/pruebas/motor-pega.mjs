#!/usr/bin/env node
// Un motor de TALOS de pega para las pruebas del lanzador: habla `talos-motor/1` (`contratos/ventana/MOTOR.md` §3) por stdin y
// stdout, sin modelo ni red. M1 hace el de verdad; este solo hace lo que el lanzador necesita ver.
//
//   node motor-pega.mjs --pega-config <conf.json>
//
// conf.json: { registro, entradas?, terco?, arranqueMs?, sinTalos? }. Lo que hace en cada respuesta lo dicen marcas en el mensaje:
//   [pega:pide <nombre>]       pide permiso con conf.entradas[nombre] ({herramienta, entrada, copia?}); con un sí, lo hace: escribe
//                              `entrada.ruta` con `entrada.contenido`, y deja en el proyecto lo que diga `copia` ([[de, a]…]); se apunta `ejecuta`
//   [pega:permiso <fichero>]   pide permiso para `escribir` ese fichero (relativo al proyecto o absoluto); con un sí, lo escribe
//   [pega:fuera <ruta>]        pide escribir en una ruta (para ver que el lanzador la niega sola)
//   [pega:terminal <orden>]    pide permiso para una orden de terminal (no la ejecuta)
//   [pega:herramienta <ms>]    usa `leer` durante ese tiempo (un mensaje que llegue entonces entra en la misma respuesta)
//   [pega:tarda <ms>]          escribe trozos de texto cada 100 ms durante ese tiempo
//   [pega:coste <usd>]         lo que cuesta cada llamada de esta respuesta (0,01 si no); sin precio en `empezar`, no se sabe
//   [pega:llamadas <n>]        la respuesta hace n llamadas al modelo (1 si no)
//   [pega:muere]               sale con 3 a mitad de la respuesta
//   [pega:rotas]               escribe una línea que no es JSON
//   [pega:malo]                pide un permiso mal formado
//   [pega:html]                contesta con HTML y un <script> (la página tiene que enseñarlo como texto)
//   [pega:error <codigo>]      dice un error (p. ej. `clave`) y sigue
// Lo que recibe y hace se apunta en conf.registro, una línea JSON por cosa (`arranca`, `mensaje` con sus `bloques`, `permiso_pedido`,
// `permiso_contestado`, `ejecuta`, `llamada`, `senal`, `parar`, `salir`, `entrada_cerrada`).
// Cada línea se mira con la comprobación del motor de verdad (`electron/motor/protocolo.ts`): lo que él rechaza, este también
// (con el mismo `error` `mensaje_no_valido`, y sin arrancar), para que una prueba no dé verde con lo que el real no acepta.
// La sesión va en `datos/sesion.jsonl`: al retomar sin ella, dice el error y sale con 1; empezar con ella, sale con 3. SIGINT: corta lo que hace, guarda y sale
// con 0 (lo que M3 propone a M1 para cuando la aplicación se congela); SIGTERM, sale con 143. Con conf.terco no hace caso a ninguna
// señal ni a `parar` ni a `salir`.
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { appendFileSync, cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, relative } from 'node:path'
import { leerEntrada } from '../electron/motor/protocolo.ts'

const argv = process.argv.slice(2)
let conf = {}
const ic = argv.indexOf('--pega-config')
if (ic >= 0) conf = JSON.parse(readFileSync(argv[ic + 1], 'utf8'))
const apuntar = (o) => { if (conf.registro) appendFileSync(conf.registro, `${JSON.stringify({ pid: process.pid, t: Date.now(), ...o })}\n`) }
const decir = (o) => process.stdout.write(`${JSON.stringify(o)}\n`)
process.stdout.on('error', () => undefined)
const dormir = (ms) => new Promise((r) => setTimeout(r, ms))

let e = null
let talos = null
let gastoProceso = 0
let llamadasProceso = 0
let enTurno = false
const cola = []
let juntados = []
let siguientePeticion = 1
const pendientes = new Map()
let ocupado = false
let entradaCerrada = false

const guardar = (linea) => { if (e) appendFileSync(join(e.datos, 'sesion.jsonl'), `${JSON.stringify(linea)}\n`) }
const salir = (codigo) => {
  try { talos?.kill('SIGKILL') } catch { /* */ }
  setTimeout(() => process.exit(codigo), 20)
}

if (conf.terco) {
  process.on('SIGINT', () => apuntar({ que: 'senal', s: 'SIGINT' }))
  process.on('SIGTERM', () => apuntar({ que: 'senal', s: 'SIGTERM' }))
} else {
  process.on('SIGINT', () => {
    apuntar({ que: 'senal', s: 'SIGINT' })
    if (enTurno) fin('parado')
    salir(0)
  })
  process.on('SIGTERM', () => { apuntar({ que: 'senal', s: 'SIGTERM' }); salir(143) })
}

/** El texto y las fotos de un mensaje, como se los daría el motor al modelo: delante de cada foto, cuál es y lo que dice la persona. */
function bloquesDe(m) {
  const fotos = Array.isArray(m.fotos) ? m.fotos : []
  const b = fotos.flatMap((f, i) => {
    const rel = isAbsolute(f.ruta) ? relative(e.proyecto, f.ruta) : f.ruta
    let huella = null
    try { huella = createHash('sha256').update(readFileSync(isAbsolute(f.ruta) ? f.ruta : join(e.proyecto, f.ruta))).digest('hex') } catch { /* no está */ }
    const dice = (f.comentario ?? '').trim() === '' ? 'La persona no ha escrito nada de ella.' : `La persona dice de ella: «${f.comentario.trim()}»`
    return [{ texto: `Foto ${i + 1} de ${fotos.length}, guardada en ${rel}. ${dice}` }, { imagen: f.tipo, huella }]
  })
  if (fotos.length === 0) return [{ texto: m.texto }]
  return m.texto.trim() === '' ? b : [...b, { texto: `El mensaje de la persona:\n${m.texto}` }]
}
const marcasDe = (texto) => [...texto.matchAll(/\[pega:([a-z-]+)(?: ([^\]]*))?\]/g)].map((x) => [x[1], x[2] ?? ''])

let costeRespuesta = 0.01
let costeTurno = 0
let llamadasTurno = 0
const conPrecio = () => e.topes.gasto_usd !== null && e.proveedor.precio_usd_mtok !== null
/** Una llamada al modelo: false si ya no cabe en los topes de este proceso (entonces no se hace). */
function llamada() {
  if (llamadasProceso >= e.topes.vueltas) return false
  if (conPrecio() && gastoProceso >= e.topes.gasto_usd) return false
  llamadasProceso++
  llamadasTurno++
  if (conPrecio()) {
    gastoProceso += costeRespuesta
    costeTurno += costeRespuesta
  }
  apuntar({ que: 'llamada', usd: conPrecio() ? costeRespuesta : null })
  decir({ tipo: 'contexto', usado: 1000 * llamadasProceso, maximo: e.proveedor.contexto })
  return true
}
function fin(como) {
  if (!enTurno) return
  enTurno = false
  for (const [id, p] of pendientes) {
    decir({ tipo: 'permiso.retirado', peticion: id, motivo: 'cortado' })
    p({ decision: 'no' })
  }
  pendientes.clear()
  decir({ tipo: 'fin_respuesta', como, coste_usd: conPrecio() ? costeTurno : null, coste_de: conPrecio() ? 'precio_de_la_lista' : 'desconocido', tokens: { entrada: 10, salida: 5, cache_leida: 0, cache_creada: 0 }, vueltas: llamadasTurno })
  guardar({ rol: 'fin', como })
}

let idUso = 0
const usar = (nombre, entrada) => {
  const id = `h${++idUso}`
  decir({ tipo: 'usa_herramienta', id, nombre, entrada })
  return id
}
const resultado = (id, contenido, error = false) => decir({ tipo: 'resultado', id, error, contenido, recortado: false })

function pedirPermiso(herramienta, entrada) {
  const peticion = `pm${siguientePeticion++}`
  apuntar({ que: 'permiso_pedido', herramienta, peticion })
  decir({ tipo: 'estado', estado: 'espera_permiso' })
  decir({ tipo: 'permiso.pedido', peticion, herramienta, entrada: JSON.stringify(entrada), recortada: false })
  return new Promise((ok) => pendientes.set(peticion, (d) => {
    pendientes.delete(peticion)
    apuntar({ que: 'permiso_contestado', peticion, d })
    if (enTurno) decir({ tipo: 'estado', estado: 'trabajando' })
    ok(d)
  }))
}
async function permisoYEfecto(herramienta, entrada, efecto) {
  const id = usar(herramienta, entrada)
  const d = await pedirPermiso(herramienta, entrada)
  if (!enTurno) return false
  if (d.decision === 'si') {
    resultado(id, efecto ? efecto(entrada) : 'hecho')
    return true
  }
  resultado(id, d.motivo ?? 'No', true)
  return false
}
/** Tras una herramienta: lo que llegó mientras tanto entra en esta misma respuesta. */
function juntar(marcas) {
  for (const m of cola.splice(0)) {
    juntados.push(m)
    apuntar({ que: 'mensaje', texto: m.texto, junto: true, bloques: bloquesDe(m) })
    guardar({ rol: 'persona', texto: m.texto })
    marcas.push(...marcasDe(m.texto))
  }
}

async function turno(texto) {
  enTurno = true
  costeTurno = 0
  llamadasTurno = 0
  decir({ tipo: 'estado', estado: 'trabajando' })
  const marcas = marcasDe(texto)
  costeRespuesta = Number(marcas.find(([m]) => m === 'coste')?.[1] ?? 0.01)
  if (!llamada()) {
    fin(llamadasProceso >= e.topes.vueltas ? 'tope_vueltas' : 'tope_gasto')
    return
  }
  let dicho = `Recibido: ${texto.replace(/\[pega:[^\]]*\]/g, '').trim().slice(0, 80)}`
  for (const [m, arg] of marcas) {
    if (!enTurno) return
    if (m === 'pide') {
      const { herramienta, entrada, copia } = conf.entradas[arg]
      const si = await permisoYEfecto(herramienta, entrada, (x) => {
        if (typeof x.ruta === 'string' && typeof x.contenido === 'string') writeFileSync(isAbsolute(x.ruta) ? x.ruta : join(e.proyecto, x.ruta), x.contenido)
        for (const [de, a] of copia ?? []) cpSync(de, join(e.proyecto, a), { recursive: true })
        apuntar({ que: 'ejecuta', herramienta, entrada: x })
        return 'hecho'
      })
      dicho = si ? 'Hecho.' : 'No lo he hecho.'
    } else if (m === 'permiso' || m === 'fuera') {
      const ruta = isAbsolute(arg) ? arg : join(e.proyecto, arg)
      const si = await permisoYEfecto('escribir', { ruta, contenido: 'contenido de pega\n' }, (x) => { writeFileSync(x.ruta, x.contenido); return `Escrito ${x.ruta}` })
      dicho = si ? `He escrito ${arg}.` : `No he escrito ${arg}: me han dicho que no.`
    } else if (m === 'terminal') {
      const si = await permisoYEfecto('terminal', { orden: arg, descripcion: 'orden de pega' }, () => '(salida de pega)')
      dicho = si ? 'Orden ejecutada.' : 'No he ejecutado la orden.'
      juntar(marcas)
    } else if (m === 'herramienta') {
      const id = usar('leer', { ruta: join(e.proyecto, 'lento.txt') })
      await dormir(Number(arg))
      if (!enTurno) return
      resultado(id, 'leído')
      juntar(marcas)
    } else if (m === 'tarda') {
      const hasta = Date.now() + Number(arg)
      let k = 0
      while (Date.now() < hasta && enTurno) {
        decir({ tipo: 'texto_parcial', texto: `${++k}, ` })
        await dormir(100)
      }
      if (!enTurno) return
      dicho = `Conté hasta ${k}.`
    } else if (m === 'llamadas') {
      for (let k = 2; k <= Number(arg); k++) {
        await dormir(10)
        if (!enTurno) return
        if (!llamada()) {
          fin(llamadasProceso >= e.topes.vueltas ? 'tope_vueltas' : 'tope_gasto')
          return
        }
        decir({ tipo: 'texto', texto: `llamada ${k}` })
      }
    } else if (m === 'muere') {
      decir({ tipo: 'texto_parcial', texto: 'me mue' })
      apuntar({ que: 'muere' })
      process.exit(3)
    } else if (m === 'rotas') {
      process.stdout.write('esto no es json\n')
    } else if (m === 'html') {
      dicho = '<img src=x onerror="window.__malo=1"><script>window.__malo=2</script> **negrita** [enlace](javascript:alert(1))'
    } else if (m === 'malo') {
      decir({ tipo: 'permiso.pedido', peticion: `pm${siguientePeticion++}`, herramienta: '', entrada: '{}' })
    } else if (m === 'error') {
      decir({ tipo: 'error', codigo: arg, texto: `Error de pega: ${arg}` })
    }
  }
  if (!enTurno) return
  decir({ tipo: 'texto', texto: dicho })
  guardar({ rol: 'modelo', texto: dicho })
  fin('fin')
}

async function bucle() {
  if (ocupado) return
  ocupado = true
  while (cola.length > 0) {
    juntados = cola.splice(0)
    for (const m of juntados) {
      apuntar({ que: 'mensaje', texto: m.texto, bloques: bloquesDe(m) })
      guardar({ rol: 'persona', texto: m.texto })
    }
    await turno(juntados.map((m) => m.texto).join('\n'))
  }
  ocupado = false
  decir({ tipo: 'estado', estado: 'espera_mensaje' })
  if (entradaCerrada) salir(0)
}

function empezar(m) {
  e = m
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !['PATH', 'HOME', 'LANG', 'SHELL', 'USER', 'LOGNAME', 'TMPDIR', 'XDG_RUNTIME_DIR'].includes(k)))
  apuntar({ que: 'arranca', retomar: m.retomar, sesion: m.sesion, protocolo: m.protocolo, proyecto: m.proyecto, estado: m.estado, datos: m.datos, proveedor: m.proveedor, clave: m.clave, instrucciones: m.instrucciones, herramientas_talos: m.herramientas_talos, topes: m.topes, permisos: m.permisos, encierro: m.encierro, argv, env, cwd: process.cwd() })
  mkdirSync(m.datos, { recursive: true })
  if (m.retomar && !existsSync(join(m.datos, 'sesion.jsonl'))) {
    decir({ tipo: 'error', codigo: 'sesion', texto: 'No encuentro la sesión que hay que retomar.' })
    apuntar({ que: 'sesion_mal' })
    salir(1)
    return
  }
  // Como el de verdad: empezar de nuevo encima de una sesión guardada no se hace (se pide retomar).
  if (!m.retomar && existsSync(join(m.datos, 'sesion.jsonl'))) {
    decir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: 'Ya hay una sesión guardada en esa carpeta: para seguirla, retomar.' })
    apuntar({ que: 'sesion_mal' })
    salir(3)
    return
  }
  if (!m.retomar) writeFileSync(join(m.datos, 'sesion.jsonl'), '')
  let estadoTalos = 'failed'
  if (!conf.sinTalos) {
    const t = m.herramientas_talos
    talos = spawn(t.orden, t.args, { env: { ...process.env, ...t.env }, stdio: ['pipe', 'ignore', 'ignore'] })
    talos.on('error', () => undefined)
    talos.stdin.on('error', () => undefined)
    estadoTalos = 'connected'
  }
  decir({ tipo: 'inicio', modelo: m.proveedor.modelo, herramientas: ['leer', 'listar', 'buscar', 'escribir', 'editar', 'terminal', 'ver_imagen', 'talos__medir'], mcp: [{ nombre: 'talos', estado: estadoTalos }] })
}

let buf = ''
process.stdin.setEncoding('utf8')
const atender = (l) => {
  const v = leerEntrada(l)
  if (!v.ok) {
    apuntar({ que: 'no_vale', error: v.error })
    decir({ tipo: 'error', codigo: 'mensaje_no_valido', texto: `Mensaje no válido: ${v.error}.` })
    return
  }
  const m = JSON.parse(l)
  if (m.tipo === 'empezar') empezar(m)
  else if (m.tipo === 'mensaje') {
    cola.push({ texto: m.texto, fotos: m.fotos })
    void bucle()
  } else if (m.tipo === 'permiso') {
    const f = pendientes.get(m.peticion)
    if (f) f(m)
    else apuntar({ que: 'permiso_contestado', peticion: m.peticion, d: m, suelto: true })
  }
  else if (m.tipo === 'parar') {
    apuntar({ que: 'parar' })
    if (conf.terco) return
    cola.splice(0)
    fin('parado')
  } else if (m.tipo === 'salir') {
    apuntar({ que: 'salir' })
    if (conf.terco) return
    fin('parado')
    salir(0)
  }
}
const leer = () => process.stdin.on('data', (d) => {
  buf += d
  for (let i = buf.indexOf('\n'); i >= 0; i = buf.indexOf('\n')) {
    const l = buf.slice(0, i)
    buf = buf.slice(i + 1)
    atender(l)
  }
})
if (conf.arranqueMs) setTimeout(leer, conf.arranqueMs)
else leer()
process.stdin.on('end', () => {
  entradaCerrada = true
  apuntar({ que: 'entrada_cerrada' })
  if (!ocupado) salir(0)
})
