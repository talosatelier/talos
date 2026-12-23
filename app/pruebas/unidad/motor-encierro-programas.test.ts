// Los programas de TALOS en la terminal encerrada del motor (D-276 a D-279): el lanzador da las carpetas del Python de TALOS
// (con CadQuery) y de la orden `talos`; el motor las monta en solo lectura y las pone delante en el PATH. Lo que no se puede
// montar nunca (la carpeta personal entera, /proc, el proyecto o lo que lo contiene…) se rechaza en `empezar`; lo que `bwrap`
// no deja montar se quita y se dice. Con `bwrap` de verdad donde hace falta.
import assert from 'node:assert/strict'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { argumentosBwrap, MAX_CARPETAS_DE_PROGRAMAS, PATH_ENCERRADO, probarConProgramas, type Encierro } from '../../electron/motor/encierro.ts'
import { hacer, type Entorno } from '../../electron/motor/herramientas.ts'
import { leerEntrada } from '../../electron/motor/protocolo.ts'
import { paraElEncierro } from '../../electron/programas.ts'
import { BWRAP, sinBwrap } from '../bwrap.ts'

const senal = () => new AbortController().signal

function montar(t: TestContext) {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'encierro-prog-')))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const [proyecto, estado, datos, fuera] = ['proyecto', 'estado', 'datos/ses_1', 'fuera'].map((d) => join(raiz, d)) as [string, string, string, string]
  for (const d of [proyecto, estado, fuera]) mkdirSync(d, { recursive: true })
  writeFileSync(join(fuera, 'secreto.txt'), 'NO-DEBE-SALIR\n')
  /** Un fichero (ejecutable si `ejecutable`) con sus carpetas. */
  const poner = (r: string, contenido = '', ejecutable = true): string => {
    const p = join(raiz, r)
    mkdirSync(dirname(p), { recursive: true })
    writeFileSync(p, contenido)
    if (ejecutable) chmodSync(p, 0o755)
    return p
  }
  /** Una carpeta de programas con `bin/hola-talos`, que dice dónde está. */
  const programas = (nombre: string): string => {
    poner(`${nombre}/bin/hola-talos`, `#!/bin/sh\necho "hola desde ${nombre}"\n`)
    poner(`${nombre}/dentro.txt`, 'SE-VE-DENTRO\n', false)
    return join(raiz, nombre)
  }
  const empezar = (encierro: Record<string, unknown>) => JSON.stringify({
    tipo: 'empezar', sesion: 's', retomar: false, proyecto, estado, datos,
    proveedor: { protocolo: 'openai', url: 'http://127.0.0.1:1', modelo: 'm', contexto: 32_768, imagenes: false, precio_usd_mtok: null, cabecera: null },
    clave: null, instrucciones: 'i', herramientas_talos: null, topes: { vueltas: 1, gasto_usd: 1 }, permisos: 'normal',
    encierro: { programa: '/usr/bin/bwrap', ...encierro },
  })
  return { raiz, proyecto, estado, datos, fuera, poner, programas, empezar }
}

/** El error de `leerEntrada` con esas carpetas de programas (null si vale). */
const errorCon = (m: ReturnType<typeof montar>, programas: unknown): string | null => {
  const r = leerEntrada(m.empezar({ programas }))
  return r.ok ? null : r.error
}

test('empezar: sin carpetas de programas vale como antes (ninguna); con una carpeta y su bin/ dentro, vale y llegan tal cual', (t) => {
  const m = montar(t)
  const sin = leerEntrada(m.empezar({}))
  assert.ok(sin.ok && sin.m.tipo === 'empezar')
  assert.deepEqual(sin.m.encierro, { programa: '/usr/bin/bwrap', programas: { montar: [], path: [] } })
  const p = m.programas('venv')
  const con = leerEntrada(m.empezar({ programas: { montar: [p], path: [join(p, 'bin'), '/usr/local/bin'] } }))
  assert.ok(con.ok && con.m.tipo === 'empezar', JSON.stringify(con))
  assert.deepEqual(con.m.encierro.programas, { montar: [p], path: [join(p, 'bin'), '/usr/local/bin'] })
})

test('empezar: rechaza carpetas de programas relativas, con «..», que no existen, ficheros, demasiadas, o un PATH fuera de lo montado', (t) => {
  const m = montar(t)
  const p = m.programas('venv')
  const f = m.poner('suelto.txt', 'x', false)
  for (const [que, programas] of [
    ['relativa', { montar: ['venv'], path: [] }],
    ['con ..', { montar: [`${m.raiz}/otra/../venv`], path: [] }],
    ['con //', { montar: [`${m.raiz}//venv`], path: [] }],
    ['con / al final', { montar: [`${p}/`], path: [] }],
    ['no existe', { montar: [join(m.raiz, 'no-esta')], path: [] }],
    ['un fichero', { montar: [f], path: [] }],
    ['sin path', { montar: [p] }],
    ['no es lista', { montar: p, path: [] }],
    ['PATH fuera de lo montado', { montar: [p], path: [join(m.raiz, 'fuera')] }],
    ['PATH relativo', { montar: [p], path: ['venv/bin'] }],
  ] as const) {
    const e = errorCon(m, programas)
    assert.ok(e !== null && e.startsWith('encierro.programas'), `${que}: ${e}`)
  }
  const muchas = Array.from({ length: MAX_CARPETAS_DE_PROGRAMAS + 1 }, (_, i) => m.programas(`p${i}`))
  assert.match(errorCon(m, { montar: muchas, path: [] }) ?? '', /^encierro\.programas/)
  assert.equal(errorCon(m, { montar: muchas.slice(0, MAX_CARPETAS_DE_PROGRAMAS), path: [] }), null)
})

test('empezar: nunca se monta /, /home, la carpeta personal, /proc, /sys, /dev, /run, /tmp entero, ni el proyecto, el estado o los datos (ni lo que los contiene)', (t) => {
  const m = montar(t)
  const casa = homedir()
  const vetadas = ['/', '/home', casa, '/proc', '/proc/self', '/sys', '/dev', '/run', '/tmp', m.proyecto, join(m.proyecto, 'sub'), m.raiz, m.estado, join(m.estado, 'trabajos'), join(m.raiz, 'datos')]
  mkdirSync(join(m.proyecto, 'sub'))
  mkdirSync(join(m.estado, 'trabajos'))
  mkdirSync(join(m.raiz, 'datos'))
  // La configuración de la persona (ahí está la clave de antes) y sus claves de ssh, si existen en este equipo.
  for (const d of ['.config', '.ssh', '.gnupg']) if (existsSync(join(casa, d))) vetadas.push(join(casa, d))
  for (const v of vetadas) {
    if (!existsSync(v)) continue
    const e = errorCon(m, { montar: [v], path: [] })
    assert.ok(e !== null && e.startsWith('encierro.programas.montar'), `«${v}» se aceptaría (${e})`)
  }
  // Un enlace que lleva al proyecto o a la raíz: cuenta a donde lleva.
  symlinkSync(m.proyecto, join(m.raiz, 'al-proyecto'))
  symlinkSync('/', join(m.raiz, 'a-la-raiz'))
  for (const v of ['al-proyecto', 'a-la-raiz']) assert.match(errorCon(m, { montar: [join(m.raiz, v)], path: [] }) ?? '', /^encierro\.programas\.montar/, v)
})

test('bwrap: las carpetas de programas van en solo lectura y delante en el PATH; sin ellas, el PATH de siempre; TALOS_ESTADO dice el estado', (t) => {
  const m = montar(t)
  const p = m.programas('venv')
  const e: Encierro = { programa: BWRAP, proyecto: m.proyecto, estado: m.estado, programas: { montar: [p], path: [join(p, 'bin')] } }
  const a = argumentosBwrap(e)
  const valor = (k: string) => a[a.findIndex((x, i) => x === '--setenv' && a[i + 1] === k) + 2]
  assert.equal(valor('PATH'), `${join(p, 'bin')}:${PATH_ENCERRADO}`)
  assert.equal(valor('TALOS_ESTADO'), m.estado)
  assert.ok(a.some((x, i) => x === '--ro-bind' && a[i + 1] === p && a[i + 2] === p), 'la carpeta, en solo lectura')
  assert.ok(!a.some((x, i) => x === '--bind' && a[i + 1] === p), 'nunca en escritura')
  // Después de la /tmp vacía del encierro: si no, una carpeta de programas bajo /tmp (un AppImage montado) quedaría tapada.
  assert.ok(a.indexOf(p) > a.indexOf('--tmpfs'))
  const sin = argumentosBwrap({ programa: e.programa, proyecto: m.proyecto, estado: null })
  assert.equal(sin[sin.findIndex((x, i) => x === '--setenv' && sin[i + 1] === 'PATH') + 2], PATH_ENCERRADO)
  assert.ok(!sin.includes('TALOS_ESTADO'))
})

test('bwrap de verdad: la terminal usa lo de la carpeta de programas por su nombre, la lee y no la escribe, y lo de al lado no se ve', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  const p = m.programas('venv')
  m.poner('al-lado-de-venv.txt', 'NO-DEBE-SALIR\n', false)
  const ent: Entorno = { raices: { proyecto: m.proyecto, estado: m.estado }, encierro: { programa: BWRAP, proyecto: m.proyecto, estado: m.estado, programas: { montar: [p], path: [join(p, 'bin')] } }, imagenes: false }
  const orden = [
    'hola-talos',
    `cat ${p}/dentro.txt`,
    `(touch ${p}/nuevo) 2>/dev/null || echo programas-no-se-escriben`,
    `(cat ${m.raiz}/al-lado-de-venv.txt) 2>/dev/null || echo al-lado-no`,
    `(cat ${m.fuera}/secreto.txt) 2>/dev/null || echo fuera-no`,
    'echo "estado=$TALOS_ESTADO"',
  ].join('; ')
  const r = await hacer('terminal', { orden }, ent, senal())
  for (const x of ['hola desde venv', 'SE-VE-DENTRO', 'programas-no-se-escriben', 'al-lado-no', 'fuera-no', `estado=${m.estado}`]) assert.ok(r.texto.includes(x), `falta «${x}» en:\n${r.texto}`)
  assert.ok(!r.texto.includes('NO-DEBE-SALIR'))
  assert.equal(existsSync(join(p, 'nuevo')), false)
})

test('bwrap: si con las carpetas de programas no arranca, se queda con las que sí (una a una) y dice cuáles quita; si no arranca sin ellas, falla como siempre', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  const buena = m.programas('buena')
  const rota = m.programas('programa-rota')
  // Un `bwrap` que no sabe montar lo que se llama «programa-rota» (como podría pasar con un AppImage: sin comprobar).
  const falso = m.poner('bwrap-falso', `#!/bin/sh\ncase "$*" in *programa-rota*) echo "bwrap: Can't bind mount" >&2; exit 1;; esac\nexec ${BWRAP} "$@"\n`)
  const e: Encierro = { programa: falso, proyecto: m.proyecto, estado: m.estado, programas: { montar: [buena, rota], path: [join(buena, 'bin'), join(rota, 'bin')] } }
  const r = await probarConProgramas(e)
  assert.ok('encierro' in r, JSON.stringify(r))
  assert.deepEqual(r.encierro.programas, { montar: [buena], path: [join(buena, 'bin')] })
  assert.deepEqual(r.quitadas, [rota])
  const todo = await probarConProgramas({ ...e, programas: { montar: [buena], path: [join(buena, 'bin')] } })
  assert.ok('encierro' in todo && todo.quitadas.length === 0 && todo.encierro.programas?.montar.length === 1)
  const nunca = m.poner('bwrap-nunca', '#!/bin/sh\necho "bwrap: no" >&2\nexit 1\n')
  const f = await probarConProgramas({ ...e, programa: nunca })
  assert.ok('fallo' in f && /bwrap: no/.test(f.fallo), JSON.stringify(f))
})

test('lanzador: el Python de «talos preparar» (sin venv) se monta por su carpeta raíz, no solo bin/; y la de talos va delante', (t) => {
  const m = montar(t)
  const casa = join(m.raiz, 'casa')
  const py = m.poner('casa/.local/share/talos/python/ent1/python/bin/python3.10')
  symlinkSync('python3.10', join(dirname(py), 'python3'))
  const talos = m.poner('resources/talos')
  const r = paraElEncierro({ python: py, talos }, { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: casa })
  const raizPy = join(casa, '.local/share/talos/python/ent1/python')
  assert.deepEqual(r, { montar: [join(m.raiz, 'resources'), raizPy], path: [join(m.raiz, 'resources'), join(raizPy, 'bin')], python: true, talos: true, sinPython: null })
  // Lo que da el lanzador lo acepta el motor.
  assert.equal(errorCon(m, { montar: r.montar, path: r.path }), null)
})

test('lanzador: un venv sobre el Python del sistema monta solo el venv; si su intérprete está fuera del sistema, también el prefijo de ese intérprete', (t) => {
  const m = montar(t)
  const vetadas = { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: join(m.raiz, 'casa') }
  // Como el `.venv` de uv sobre /usr/bin/python3.10.
  const sistema = ['/usr/bin/python3', '/usr/bin/sh'].find((x) => existsSync(x))!
  m.poner('venv/pyvenv.cfg', `home = ${dirname(sistema)}\n`, false)
  mkdirSync(join(m.raiz, 'venv', 'bin'))
  symlinkSync(sistema, join(m.raiz, 'venv', 'bin', 'python'))
  symlinkSync('python', join(m.raiz, 'venv', 'bin', 'python3'))
  const v = join(m.raiz, 'venv')
  assert.deepEqual(paraElEncierro({ python: join(v, 'bin', 'python'), talos: null }, vetadas), { montar: [v], path: [join(v, 'bin')], python: true, talos: false, sinPython: null })
  // Un venv sobre un Python que no es del sistema (uno de uv, dado por su ruta real).
  const interprete = m.poner('uv/cpython-3.10.20/bin/python3.10')
  m.poner('venv2/pyvenv.cfg', `home = ${dirname(interprete)}\n`, false)
  mkdirSync(join(m.raiz, 'venv2', 'bin'))
  symlinkSync(interprete, join(m.raiz, 'venv2', 'bin', 'python'))
  const v2 = join(m.raiz, 'venv2')
  const r2 = paraElEncierro({ python: join(v2, 'bin', 'python'), talos: null }, vetadas)
  assert.deepEqual(r2, { montar: [v2, join(m.raiz, 'uv/cpython-3.10.20')], path: [join(v2, 'bin')], python: true, talos: false, sinPython: null })
  assert.equal(errorCon(m, { montar: r2.montar, path: r2.path }), null)
})

test('lanzador: un venv cuyo intérprete llega por una carpeta enlace de fuera del sistema no se puede poner: no está, y se dice por qué', (t) => {
  const m = montar(t)
  // Como uv desde 0.8: `home` del venv apunta a «cpython-3.12-…», un enlace a «cpython-3.12.13-…». Dentro, ese enlace no existiría
  // y `python3` sería en silencio el del sistema (medido el 21-12).
  const interprete = m.poner('uv/cpython-3.12.13/bin/python3.12')
  symlinkSync(join(m.raiz, 'uv/cpython-3.12.13'), join(m.raiz, 'uv/cpython-3.12'))
  m.poner('venv/pyvenv.cfg', `home = ${join(m.raiz, 'uv/cpython-3.12/bin')}\n`, false)
  mkdirSync(join(m.raiz, 'venv', 'bin'))
  symlinkSync(join(m.raiz, 'uv/cpython-3.12/bin/python3.12'), join(m.raiz, 'venv', 'bin', 'python'))
  assert.ok(existsSync(interprete))
  const r = paraElEncierro({ python: join(m.raiz, 'venv', 'bin', 'python'), talos: null }, { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: join(m.raiz, 'casa') })
  assert.equal(r.python, false)
  assert.deepEqual([r.montar, r.path], [[], []])
  assert.match(r.sinPython ?? '', /enlace/)
  assert.match(r.sinPython ?? '', /cpython-3\.12\//)
  // Un salto por un enlace que está en una carpeta que no se monta (como /etc/alternatives, pero fuera del sistema): tampoco.
  const otro = m.poner('uv/cpython-3.10.20/bin/python3.10')
  mkdirSync(join(m.raiz, 'alternativas'))
  symlinkSync(otro, join(m.raiz, 'alternativas', 'python'))
  mkdirSync(join(m.raiz, 'venv3', 'bin'), { recursive: true })
  symlinkSync(join(m.raiz, 'alternativas', 'python'), join(m.raiz, 'venv3', 'bin', 'python'))
  const r3 = paraElEncierro({ python: join(m.raiz, 'venv3', 'bin', 'python'), talos: null }, { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: join(m.raiz, 'casa') })
  assert.deepEqual([r3.python, r3.montar], [false, []])
  assert.match(r3.sinPython ?? '', /alternativas, que no se monta/)
})

test('lanzador: sin Python, o con uno que obligaría a montar la carpeta personal entera, no está; dentro del proyecto ya se ve y no se monta', (t) => {
  const m = montar(t)
  const casa = join(m.raiz, 'casa')
  const vetadas = { proyecto: m.proyecto, estado: m.estado, datos: m.datos, home: casa }
  const nada = paraElEncierro({ python: null, talos: null }, vetadas)
  assert.deepEqual([nada.montar, nada.path, nada.python, nada.talos], [[], [], false, false])
  assert.match(nada.sinPython ?? '', /talos preparar/)
  // TALOS_PYTHON=~/bin/python: su carpeta raíz sería la carpeta personal.
  const enCasa = paraElEncierro({ python: m.poner('casa/bin/python'), talos: null }, vetadas)
  assert.equal(enCasa.python, false)
  assert.deepEqual(enCasa.montar, [])
  assert.match(enCasa.sinPython ?? '', /carpeta personal|no se monta/)
  // El repo abierto como proyecto: su `.venv` ya se ve por el proyecto (en escritura, como todo él).
  const py = m.poner('proyecto/.venv/bin/python')
  const dentro = paraElEncierro({ python: py, talos: null }, vetadas)
  assert.deepEqual(dentro, { montar: [], path: [join(m.proyecto, '.venv', 'bin')], python: true, talos: false, sinPython: null })
  assert.equal(errorCon(m, { montar: dentro.montar, path: dentro.path }), null)
})
