// Dónde pone `claude` sus ficheros vacíos y cómo se quitan, con git de verdad: subcarpeta, `worktree`, submódulo, y un
// `info/exclude` con cosas de la persona. Los ficheros los pone la prueba, como lo medido (sondas b02 a b06 y b11).
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs, { chmodSync, existsSync, linkSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, realpathSync, rmSync, statSync, symlinkSync, unlinkSync, writeFileSync } from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import { Aparte, SinRespuesta } from '../../electron/lanzador/aparte.ts'
import { Restos } from '../../electron/lanzador/restos.ts'
import { limpiarSitio, limpiarTemporal, mirarSitios, type Sitio } from '../../electron/lanzador/sitios.ts'
import { foto } from '../foto.ts'

const APARTE = fileURLToPath(new URL('../../electron/lanzador/aparte-proceso.ts', import.meta.url))
const BLOQUE = '\n# claude-code scrub-mode stubs\n/package.json\n/.npmrc\n/.env\n'

function montar(t: TestContext) {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'lanzador-sitios-')))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const casa = join(raiz, 'casa')
  const temporal = join(raiz, 't')
  const repo = join(raiz, 'repo')
  for (const c of [casa, temporal, repo, join(raiz, 'datos')]) mkdirSync(c)
  const git = (donde: string, ...args: string[]) => execFileSync('git', ['-C', donde, '-c', 'user.name=x', '-c', 'user.email=x@x', '-c', 'protocol.file.allow=always', '-c', 'maintenance.auto=false', ...args], {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], env: { PATH: process.env.PATH, HOME: casa, GIT_CONFIG_NOSYSTEM: '1' },
  })
  git(repo, 'init', '-q', '-b', 'main')
  writeFileSync(join(repo, 'a.txt'), 'a\n')
  mkdirSync(join(repo, 'sub'))
  writeFileSync(join(repo, 'sub', 'b.txt'), 'b\n')
  git(repo, 'add', 'a.txt', 'sub/b.txt')
  git(repo, 'commit', '-q', '-m', 'uno')
  const aparte = new Aparte({ orden: process.execPath, args: [APARTE], env: {} }, 8000)
  const abrir = () => new Restos(join(raiz, 'datos', 'restos.json'), aparte, casa, { base: temporal, fija: temporal })
  return { raiz, casa, temporal, repo, git, aparte, abrir, restos: abrir() }
}
type Montaje = ReturnType<typeof montar>

const vacio = (r: string, modo = 0o644) => {
  mkdirSync(dirname(r), { recursive: true })
  writeFileSync(r, '', { flag: 'wx', mode: modo })
}
const mas = (r: string, s: string) => writeFileSync(r, readFileSync(r, 'latin1') + s, 'latin1')

/** Un agente en `proyecto`: lo que pone al arrancar, lo que pasa mientras trabaja, y se va. */
async function trabaja(m: Montaje, proyecto: string, pone: () => void, mientras: () => void = () => undefined): Promise<string[]> {
  const l = (await m.restos.preparar({ proyecto, sesion: 's', agente: 'a' }))!
  pone()
  await m.restos.fijar(l.id)
  mientras()
  return m.restos.soltar(l.id)
}

test('K1 en una subcarpeta, un `worktree` o un submódulo, lo que `claude` pone en el `.git` de verdad y en la carpeta del repositorio también se quita; y git sigue entero', async (t) => {
  const m = montar(t)
  const otro = join(m.raiz, 'otro')
  mkdirSync(otro)
  m.git(otro, 'init', '-q', '-b', 'main')
  writeFileSync(join(otro, 'c.txt'), 'c\n')
  m.git(otro, 'add', 'c.txt')
  m.git(otro, 'commit', '-q', '-m', 'c')
  m.git(m.repo, 'submodule', 'add', '-q', otro, 'dep')
  m.git(m.repo, 'commit', '-q', '-m', 'dep')
  const arbol = join(m.raiz, 'arbol')
  m.git(m.repo, 'worktree', 'add', '-q', arbol)
  const G = join(m.repo, '.git')
  const casos: [string, Record<string, string>, string[]][] = [
    [join(m.repo, 'sub'), { proyecto: join(m.repo, 'sub'), git: G, repo: m.repo }, []],
    [arbol, { proyecto: arbol, git: G, repo: m.repo, arbol: join(G, 'worktrees', 'arbol') }, ['arbol']],
    [join(m.repo, 'dep'), { proyecto: join(m.repo, 'dep'), git: join(G, 'modules', 'dep') }, []],
  ]
  for (const [proyecto, sitios] of casos) {
    const vistos = Object.fromEntries(mirarSitios({ proyecto, casa: m.casa, temporal: m.temporal })!.filter((x) => x.clase !== 'casa' && x.clase !== 'temporal').map((x) => [x.clase, x.dir]))
    assert.deepEqual(vistos, sitios)
    const antes = foto({ raiz: m.repo, arbol, casa: m.casa, t: m.temporal })
    const dudas = await trabaja(m, proyecto, () => {
      for (const n of ['package.json', '.npmrc', '.env']) vacio(join(proyecto, n))
      vacio(join(sitios.git!, 'config.worktree'))
      vacio(join(sitios.git!, 'objects', 'info', 'alternates'))
      mkdirSync(join(sitios.git!, 'glab-cli'))
      if (sitios.arbol) mkdirSync(join(sitios.arbol, 'glab-cli'))
      mkdirSync(join(sitios.repo ?? proyecto, '.claude', '.cc-writes'), { recursive: true })
      vacio(join(m.casa, '.bash_profile'))
      mkdirSync(join(m.casa, '.config', 'gh'), { recursive: true })
    }, () => {
      // La primera orden, a la que matan a mitad.
      vacio(join(sitios.git!, 'config.lock'), 0o444)
      vacio(join(proyecto, 'scripts'), 0o444)
    })
    assert.deepEqual(dudas, [])
    assert.deepEqual(foto({ raiz: m.repo, arbol, casa: m.casa, t: m.temporal }), antes, proyecto)
  }
  m.git(m.repo, 'fsck', '--strict')
  assert.equal(m.git(m.repo, 'status', '--porcelain'), '')
  m.git(m.repo, 'config', 'x.y', 'z')
})

test('K1 de `info/exclude` solo se quita lo que añadió `claude`: lo de la persona, con sus finales de línea y lo que escriba detrás mientras tanto, queda byte a byte', async (t) => {
  const m = montar(t)
  const ruta = join(m.repo, '.git', 'info', 'exclude')
  const casos: [string, string | null, (antes: string) => string, string | null][] = [
    ['con lo que trae git', '# git ls-files\n*.o\n', (x) => x + BLOQUE, '# git ls-files\n*.o\n'],
    ['sin salto al final', 'salidas/', (x) => x + BLOQUE, 'salidas/'],
    ['con CRLF y bytes que no son UTF-8', 'a\r\n\xf1o\r\n', (x) => x + BLOQUE, 'a\r\n\xf1o\r\n'],
    ['vacío', '', (x) => x + BLOQUE, ''],
    ['no lo había', null, (x) => x + BLOQUE, null],
    ['dos agentes, dos bloques', 'a\n', (x) => x + BLOQUE + BLOQUE, 'a\n'],
    ['uno de antes, que ya estaba', `a\n${BLOQUE}b\n`, (x) => x + BLOQUE, `a\n${BLOQUE}b\n`],
    ['la persona escribe detrás', 'a\n', (x) => `${x}${BLOQUE}mio/\n`, 'a\nmio/\n'],
    ['la persona escribe delante', 'a\n', (x) => `antes/\n${x}${BLOQUE}`, 'antes/\na\n'],
    ['la persona mete una línea suya en el bloque', 'a\n', (x) => `${x}\n# claude-code scrub-mode stubs\n/package.json\nmio/\n/.env\n`, 'a\nmio/\n/.env\n'],
    ['la persona ya lo ha quitado', 'a\n', (x) => x, 'a\n'],
  ]
  for (const [que, antes, pone, queda] of casos) {
    rmSync(ruta, { force: true })
    if (antes !== null) writeFileSync(ruta, antes, 'latin1')
    assert.deepEqual(await trabaja(m, m.repo, () => writeFileSync(ruta, pone(antes ?? ''), 'latin1')), [], que)
    assert.equal(existsSync(ruta) ? readFileSync(ruta, 'latin1') : null, queda, que)
    assert.ok(!existsSync(`${ruta}.talos`), que)
  }
  // Un enlace: `claude` escribe al otro lado; no se sigue, y se dice.
  const fuera = join(m.raiz, 'mis-exclusiones')
  writeFileSync(fuera, 'a\n')
  rmSync(ruta)
  symlinkSync(fuera, ruta)
  const dudas = await trabaja(m, m.repo, () => mas(ruta, BLOQUE))
  assert.equal(readFileSync(fuera, 'utf8'), `a\n${BLOQUE}`)
  assert.match(dudas.join('\n'), /info\/exclude \(es un enlace/)
})

test('K1 lo que ya estaba no se toca aunque esté vacío y en la lista, ni lo que tiene contenido, un enlace duro, un enlace a otro sitio o una carpeta con algo', async (t) => {
  const m = montar(t)
  const p = m.repo
  const fuera = join(m.raiz, 'fuera')
  mkdirSync(fuera)
  writeFileSync(join(fuera, 'vacio'), '')
  vacio(join(p, '.env'))
  vacio(join(p, 'scripts'), 0o444)
  mkdirSync(join(p, 'node_modules'))
  symlinkSync(join(fuera, 'vacio'), join(p, '.npmrc'))
  symlinkSync(join(fuera, 'no-esta'), join(p, '.yarnrc'))
  symlinkSync(fuera, join(p, '.claude'))
  const antes = foto({ p, fuera })
  const dudas = await trabaja(m, p, () => {
    vacio(join(p, 'package.json'))
    vacio(join(p, 'bunfig.toml'))
    vacio(join(p, '.gitmodules'))
    vacio(join(p, 'yarn.lock'))
    writeFileSync(join(p, '.yarnrc'), '') // crea el de fuera, por el enlace
    mkdirSync(join(fuera, 'agents'))
  }, () => {
    writeFileSync(join(p, 'package.json'), '{}\n') // el agente lo rellena
    linkSync(join(p, 'bunfig.toml'), join(fuera, 'otro-nombre')) // la persona lo enlaza
    // La persona quita uno y hace el suyo, también vacío.
    unlinkSync(join(p, '.gitmodules'))
    vacio(join(p, '.gitmodules'))
    // Y hace uno de solo lectura, con nombre de los que tapa una orden.
    vacio(join(p, '.mcp.json'))
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 30)
    chmodSync(join(p, '.mcp.json'), 0o444)
  })
  const ahora = foto({ p, fuera })
  for (const [k, v] of antes) assert.equal(ahora.get(k), v.replace(' vacía', ahora.get(k)?.endsWith(' vacía') ? ' vacía' : ''), k)
  assert.deepEqual([...ahora.keys()].filter((k) => !antes.has(k)).sort(), ['fuera/agents', 'fuera/no-esta', 'fuera/otro-nombre', 'p/.gitmodules', 'p/.mcp.json', 'p/bunfig.toml', 'p/package.json'])
  assert.match(dudas.join('\n'), /bunfig\.toml/)
  assert.match(dudas.join('\n'), /\.gitmodules/)
  assert.match(dudas.join('\n'), /\.yarnrc \(es un enlace/)
})

/** Lo que `claude` escribe con contenido (medido, sonda b11): al arrancar, y con la primera orden. */
const COMMONDIR = '.'
const IGNORA = '**/.claude/.cc-writes/\n'
const arranca = (m: Montaje) => () => {
  mkdirSync(join(m.casa, '.config', 'git'), { recursive: true })
  if (!existsSync(join(m.repo, '.git', 'commondir'))) writeFileSync(join(m.repo, '.git', 'commondir'), COMMONDIR)
}
const ordena = (m: Montaje) => () => {
  if (!existsSync(join(m.casa, '.config', 'git', 'ignore'))) writeFileSync(join(m.casa, '.config', 'git', 'ignore'), IGNORA)
}
const espera = (ms: number) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms)

test('K1 `.git/commondir` y `~/.config/git/ignore`, los dos que `claude` escribe con contenido, se quitan con sus carpetas si no estaban; con uno o dos agentes', async (t) => {
  const m = montar(t)
  const antes = foto({ repo: m.repo, casa: m.casa })
  assert.deepEqual(await trabaja(m, m.repo, arranca(m), ordena(m)), [])
  assert.deepEqual(foto({ repo: m.repo, casa: m.casa }), antes)
  // El segundo llega con los del primero puestos: no los toma por cosas que ya estaban, y no se quitan hasta que se va el último.
  const uno = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
  arranca(m)()
  await m.restos.fijar(uno.id)
  ordena(m)()
  const dos = (await m.restos.preparar({ proyecto: m.repo, sesion: 's2', agente: 'b' }))!
  await m.restos.fijar(dos.id)
  const puestos = foto({ repo: m.repo, casa: m.casa })
  assert.deepEqual(await m.restos.soltar(uno.id), [])
  assert.deepEqual(foto({ repo: m.repo, casa: m.casa }), puestos)
  assert.deepEqual(await m.restos.soltar(dos.id), [])
  assert.deepEqual(foto({ repo: m.repo, casa: m.casa }), antes)
  // Muerto antes de poder apuntar lo que puso, y con `~/.config` de la persona: se quedan las suyas.
  mkdirSync(join(m.casa, '.config', 'mio'), { recursive: true })
  const conLoSuyo = foto({ repo: m.repo, casa: m.casa })
  await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' })
  arranca(m)()
  assert.deepEqual(await m.abrir().alReabrir(), [])
  assert.deepEqual(foto({ repo: m.repo, casa: m.casa }), conLoSuyo)
  assert.equal(m.git(m.repo, 'status', '--porcelain'), '')
})

test('K1 los dos con contenido se quedan si ya estaban, si cambia un byte o si alguien los ha tocado, y lo dudoso se dice', async (t) => {
  const casos: { que: string; antes?: (c: string, i: string) => void; mientras?: (c: string, i: string) => void; commondir: string | null; ignora: string | null; dice: RegExp[] }[] = [
    { que: 'ya estaban, iguales a los de `claude`', antes: (c, i) => { writeFileSync(c, COMMONDIR); mkdirSync(dirname(i), { recursive: true }); writeFileSync(i, IGNORA) }, commondir: COMMONDIR, ignora: IGNORA, dice: [] },
    { que: 'ya estaban, con lo suyo', antes: (c, i) => { writeFileSync(c, '../otro\n'); mkdirSync(dirname(i), { recursive: true }); writeFileSync(i, '*.o\n') }, mientras: (_c, i) => mas(i, `\n${IGNORA}`), commondir: '../otro\n', ignora: `*.o\n\n${IGNORA}`, dice: [] },
    { que: 'un byte más', mientras: (c, i) => { mas(c, '\n'); mas(i, '\n') }, commondir: '.\n', ignora: `${IGNORA}\n`, dice: [/\.git\/commondir \(/, /\.config\/git\/ignore \(/] },
    { que: 'un byte cambiado, del mismo tamaño', mientras: (c, i) => { writeFileSync(c, '/'); writeFileSync(i, IGNORA.replace('cc-writes', 'cc-writez')) }, commondir: '/', ignora: IGNORA.replace('cc-writes', 'cc-writez'), dice: [/\.git\/commondir \(/, /\.config\/git\/ignore \(/] },
    { que: 'lo mismo, escrito otra vez por la persona', mientras: (c, i) => { espera(300); for (const [r, s] of [[c, COMMONDIR], [i, IGNORA]] as const) writeFileSync(r, s) }, commondir: COMMONDIR, ignora: IGNORA, dice: [/\.git\/commondir \(/, /\.config\/git\/ignore \(/] },
    { que: 'el `commondir` quitado y hecho de nuevo por la persona', mientras: (c) => { unlinkSync(c); writeFileSync(c, COMMONDIR) }, commondir: COMMONDIR, ignora: null, dice: [/\.git\/commondir \(/] },
    { que: 'con otros permisos', mientras: (c, i) => { espera(300); chmodSync(c, 0o600); chmodSync(i, 0o600) }, commondir: COMMONDIR, ignora: IGNORA, dice: [/\.git\/commondir \(/, /\.config\/git\/ignore \(/] },
  ]
  for (const { que, antes, mientras, commondir, ignora, dice } of casos) {
    for (const otro of [false, true]) {
      const m = montar(t)
      const c = join(m.repo, '.git', 'commondir')
      const i = join(m.casa, '.config', 'git', 'ignore')
      antes?.(c, i)
      const dudas = await trabaja(m, m.repo, arranca(m), () => { ordena(m)(); mientras?.(c, i) })
      const queda = (r: string) => (existsSync(r) ? readFileSync(r, 'utf8') : null)
      assert.deepEqual([queda(c), queda(i)], [commondir, ignora], que)
      assert.equal(dudas.length, dice.length, `${que}: ${dudas.join('; ')}`)
      for (const x of dice) assert.match(dudas.join('\n'), x, que)
      if (!otro) continue
      // Con un segundo agente que llega después del cambio, lo mismo.
      const n = montar(t)
      const [c2, i2] = [join(n.repo, '.git', 'commondir'), join(n.casa, '.config', 'git', 'ignore')]
      antes?.(c2, i2)
      const uno = (await n.restos.preparar({ proyecto: n.repo, sesion: 's', agente: 'a' }))!
      arranca(n)()
      await n.restos.fijar(uno.id)
      ordena(n)()
      mientras?.(c2, i2)
      const dos = (await n.restos.preparar({ proyecto: n.repo, sesion: 's2', agente: 'b' }))!
      await n.restos.fijar(dos.id)
      assert.deepEqual(await n.restos.soltar(uno.id), [], que)
      const dicho = await n.restos.soltar(dos.id)
      assert.deepEqual([queda(c2), queda(i2)], [commondir, ignora], `${que}, con dos`)
      assert.equal(dicho.length, dice.length, `${que}, con dos: ${dicho.join('; ')}`)
    }
  }
})

test('K1 el `commondir` de verdad de un `worktree` no se toca, aunque diga lo mismo que el de `claude` o aparezca mientras trabaja', async (t) => {
  const m = montar(t)
  const G = join(m.repo, '.git')
  const uno = join(m.raiz, 'uno')
  m.git(m.repo, 'worktree', 'add', '-q', uno)
  const suyo = readFileSync(join(G, 'worktrees', 'uno', 'commondir'), 'utf8')
  for (const proyecto of [m.repo, uno]) {
    const otro = join(m.raiz, `otro-${proyecto === uno ? 1 : 0}`)
    assert.deepEqual(await trabaja(m, proyecto, arranca(m), () => {
      ordena(m)()
      m.git(m.repo, 'worktree', 'add', '-q', otro) // lo hace el agente, trabajando
    }), [])
    assert.equal(readFileSync(join(G, 'worktrees', 'uno', 'commondir'), 'utf8'), suyo)
    assert.ok(existsSync(join(G, 'worktrees', proyecto === uno ? 'otro-1' : 'otro-0', 'commondir')))
    assert.ok(!existsSync(join(G, 'commondir')))
    assert.equal(m.git(otro, 'status', '--porcelain'), '')
  }
  // El `.git` del proyecto es él mismo una carpeta con `commondir` de verdad: ya estaba.
  const raro = join(m.raiz, 'raro')
  mkdirSync(raro)
  m.git(raro, 'init', '-q')
  writeFileSync(join(raro, '.git', 'commondir'), `${G}\n`)
  assert.deepEqual(await trabaja(m, raro, () => undefined), [])
  assert.equal(readFileSync(join(raro, '.git', 'commondir'), 'utf8'), `${G}\n`)
})

test('K1 si lo matan antes de poder apuntar lo que puso, se quita lo nacido en ese momento; lo que nació mucho después, no: se dice', async (t) => {
  const m = montar(t)
  const l = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
  vacio(join(m.repo, 'package.json'))
  // Como si el agente hubiera arrancado hace un minuto: lo de ahora ya no es de su arranque.
  const apunte = join(m.raiz, 'datos', 'restos.json')
  const a = JSON.parse(readFileSync(apunte, 'utf8')) as { lanzamientos: { desde: number }[] }
  const bien = readFileSync(apunte, 'utf8')
  a.lanzamientos[0]!.desde -= 60_000
  writeFileSync(apunte, JSON.stringify(a))
  assert.match((await m.restos.soltar(l.id)).join('\n'), /package\.json \(está vacío, pero alguien lo ha tocado o no se sabe quién lo puso\)/)
  assert.ok(existsSync(join(m.repo, 'package.json')))
  // Con su hora de verdad, sí. Y por otra aplicación, que solo tiene el apunte del disco.
  writeFileSync(apunte, bien)
  assert.deepEqual(await m.abrir().alReabrir(), [])
  assert.ok(!existsSync(join(m.repo, 'package.json')))
  // Un proyecto que ya no está: no se lanza, y no queda nada apuntado ni en la temporal.
  assert.equal(await m.restos.preparar({ proyecto: join(m.raiz, 'no-esta'), sesion: null, agente: null }), null)
  assert.deepEqual([...foto({ t: m.temporal }).keys()], [])
})

test('K1 si algo de la carpeta temporal desaparece o aparece mientras se limpia, se sigue con lo demás', (t) => {
  const m = montar(t)
  const suya = join(m.temporal, 'talos-0123456789ab')
  const [host, socks] = [join(suya, 'claude-host-1000'), join(suya, 'cc-socks')]
  const leer = fs.readdirSync
  t.after(() => { fs.readdirSync = leer; syncBuiltinESMExports() })
  /** Limpia y, justo después de leer `cuando` por `vez` vez, hace `algo`: lo que haría otro proceso en ese momento. */
  const limpiarMientras = (cuando: string, vez: number, algo: () => void) => {
    for (const d of [host, socks]) mkdirSync(d, { recursive: true })
    writeFileSync(join(suya, 'inline-comments-buffer.jsonl'), '')
    fs.readdirSync = ((d: string, o: never) => {
      const x = leer(d, o)
      if (d === cuando && --vez === 0) algo()
      return x
    }) as typeof leer
    syncBuiltinESMExports()
    try { return limpiarTemporal(suya) } finally { fs.readdirSync = leer; syncBuiltinESMExports() }
  }
  assert.deepEqual(limpiarMientras(suya, 1, () => rmSync(host, { recursive: true })), [], 'se va una carpeta')
  assert.ok(!existsSync(suya))
  assert.deepEqual(limpiarMientras(suya, 1, () => unlinkSync(join(suya, 'inline-comments-buffer.jsonl'))), [], 'se va un fichero')
  assert.ok(!existsSync(suya))
  assert.deepEqual(limpiarMientras(suya, 1, () => rmSync(suya, { recursive: true })), [], 'se va entera')
  assert.ok(!existsSync(suya))
  const aviso = [`${suya} (la carpeta temporal del agente: tiene algo dentro)`]
  assert.deepEqual(limpiarMientras(host, 2, () => writeFileSync(join(host, 'nuevo'), 'algo')), aviso, 'llega un fichero')
  assert.equal(readFileSync(join(host, 'nuevo'), 'utf8'), 'algo')
  assert.ok(!existsSync(socks), 'lo demás se limpia')
})

test('K1 la carpeta temporal de un agente solo se borra si lo que hay dentro es de `claude` y está vacío; si no, se deja y se dice; y ninguna otra carpeta se toca', (t) => {
  const m = montar(t)
  const suya = join(m.temporal, 'talos-0123456789ab')
  const tareas = join(suya, 'claude-1000', '-p', '00000000-0000-4000-8000-000000000000', 'tasks')
  const poner = () => {
    mkdirSync(tareas, { recursive: true })
    mkdirSync(join(suya, 'cc-socks'), { recursive: true })
    writeFileSync(join(tareas, 'x1.output'), '')
  }
  poner()
  assert.deepEqual(limpiarTemporal(suya), [])
  assert.ok(!existsSync(suya))
  poner()
  writeFileSync(join(suya, 'resultado.csv'), '')
  writeFileSync(join(tareas, 'x2.output'), 'algo')
  symlinkSync(m.repo, join(suya, 'enlace'))
  assert.deepEqual(limpiarTemporal(suya), [`${suya} (la carpeta temporal del agente: tiene algo dentro)`])
  assert.ok(existsSync(join(suya, 'resultado.csv')) && existsSync(join(suya, 'enlace', 'a.txt')) && !existsSync(join(suya, 'cc-socks')))
  assert.equal(readFileSync(join(tareas, 'x2.output'), 'utf8'), 'algo')
  // Solo la comprobación de `claude`: se queda sin decir nada.
  const deSonda = join(m.temporal, 'talos-ba9876543210')
  mkdirSync(join(deSonda, 'claude-1000', 'fswatch-probe-12ab'), { recursive: true })
  writeFileSync(join(deSonda, 'claude-1000', 'fswatch-probe-12ab', 'probe'), '1')
  assert.deepEqual(limpiarTemporal(deSonda), [])
  assert.ok(existsSync(join(deSonda, 'claude-1000', 'fswatch-probe-12ab', 'probe')))
  const otra = join(m.temporal, 'talos-mia')
  mkdirSync(otra)
  assert.deepEqual(limpiarTemporal(otra), [])
  assert.ok(existsSync(otra))
})

// ---------------------------------------------------------------- la limpieza no pierde nada de la persona (U5a-arreglos-6)

const CABECERA = '\n# claude-code scrub-mode stubs\n'
/** El bloque como lo escribe `claude` (medido, sonda b05): todos los nombres que faltan o están vacíos, siempre en este orden. */
const NOMBRES = ['bunfig.toml', 'package.json', '.npmrc', '.yarnrc', '.yarnrc.yml', '.gitmodules', 'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', '.env', '.env.local', '.env.development', '.env.development.local', '.env.test', '.env.test.local', '.env.production', '.env.production.local']
const bloqueSin = (...hay: string[]) => CABECERA + NOMBRES.filter((n) => !hay.includes(n)).map((n) => `/${n}\n`).join('')
const excludeDe = (m: Montaje) => join(m.repo, '.git', 'info', 'exclude')
const modoDe = (r: string) => statSync(r).mode & 0o777
const leer = (r: string) => readFileSync(r, 'latin1')

/** El sitio `.git` como está en el apunte, para limpiarlo en este proceso y poder meterse en medio. */
async function sitioGit(m: Montaje, pone: () => void): Promise<Sitio> {
  const l = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
  pone()
  await m.restos.fijar(l.id)
  return (JSON.parse(readFileSync(join(m.raiz, 'datos', 'restos.json'), 'utf8')) as { sitios: Sitio[] }).sitios.find((s) => s.clase === 'git')!
}

/** Corre `f` con algunas funciones de `fs` cambiadas. */
function conFs<T>(cambios: Partial<Record<keyof typeof fs, (bien: (...a: unknown[]) => unknown) => (...a: unknown[]) => unknown>>, f: () => T): T {
  const de = fs as unknown as Record<string, (...a: unknown[]) => unknown>
  const antes = Object.keys(cambios).map((n) => [n, de[n]!] as const)
  for (const [n, bien] of antes) de[n] = cambios[n as keyof typeof fs]!(bien)
  syncBuiltinESMExports()
  try {
    return f()
  } finally {
    for (const [n, bien] of antes) de[n] = bien
    syncBuiltinESMExports()
  }
}

test('K1 limpiar `info/exclude` no escribe en ningún otro fichero: lo que la persona tenga al lado, o un enlace con ese nombre, queda igual, y no deja nada suyo', async (t) => {
  for (const como of ['enlace', 'fichero'] as const) {
    const m = montar(t)
    const ruta = excludeDe(m)
    const mio = join(m.casa, 'notas.txt')
    writeFileSync(mio, 'mis notas\n')
    chmodSync(mio, 0o600)
    writeFileSync(ruta, 'a\n')
    chmodSync(ruta, 0o640)
    assert.deepEqual(await trabaja(m, m.repo, () => mas(ruta, BLOQUE), () => {
      mas(ruta, 'mio/\n')
      if (como === 'enlace') symlinkSync(mio, `${ruta}.talos`)
      else writeFileSync(`${ruta}.talos`, 'otra cosa mia\n', { mode: 0o600 })
    }), [], como)
    assert.deepEqual([leer(mio), modoDe(mio)], ['mis notas\n', 0o600], como)
    assert.deepEqual([leer(ruta), modoDe(ruta), lstatSync(ruta).isFile()], ['a\nmio/\n', 0o640, true], como)
    assert.deepEqual(readdirSync(dirname(ruta)).sort(), ['exclude', 'exclude.talos'], como)
    if (como === 'fichero') assert.deepEqual([leer(`${ruta}.talos`), modoDe(`${ruta}.talos`)], ['otra cosa mia\n', 0o600])
    else assert.equal(readlinkSync(`${ruta}.talos`), mio)
  }
})

test('K1 si algo falla al limpiar `info/exclude`, el original conserva contenido y permisos, no queda ningún temporal y se dice', async (t) => {
  for (const falla of ['renameSync', 'writeFileSync', 'fchmodSync'] as const) {
    const m = montar(t)
    const ruta = excludeDe(m)
    writeFileSync(ruta, 'a\n')
    chmodSync(ruta, 0o640)
    const s = await sitioGit(m, () => mas(ruta, BLOQUE))
    const dudas = conFs({ [falla]: () => () => { throw Object.assign(new Error('EIO'), { code: 'EIO' }) } }, () => limpiarSitio(s))
    assert.deepEqual([leer(ruta), modoDe(ruta)], [`a\n${BLOQUE}`, 0o640], falla)
    assert.deepEqual(readdirSync(dirname(ruta)), ['exclude'], falla)
    assert.match(dudas.join('\n'), /info\/exclude \(no se ha podido quitar: EIO\)/, falla)
  }
  // Alguien se adelanta y pone un enlace con el nombre del temporal: ni se escribe al otro lado ni se quita.
  const n = montar(t)
  const mio = join(n.casa, 'notas.txt')
  writeFileSync(mio, 'mis notas\n', { mode: 0o600 })
  writeFileSync(excludeDe(n), 'a\n')
  const s = await sitioGit(n, () => mas(excludeDe(n), BLOQUE))
  let puesto = ''
  const dudas = conFs({ openSync: (bien) => (...a) => {
    if (puesto === '' && String(a[0]).startsWith(`${excludeDe(n)}.`)) symlinkSync(mio, puesto = String(a[0]))
    return bien(...a)
  } }, () => limpiarSitio(s))
  assert.notEqual(puesto, '')
  assert.deepEqual([leer(mio), modoDe(mio), readlinkSync(puesto), leer(excludeDe(n))], ['mis notas\n', 0o600, mio, `a\n${BLOQUE}`])
  assert.match(dudas.join('\n'), /info\/exclude \(no se ha podido quitar: EEXIST\)/)
  // Con otro nombre en el disco (enlace duro), cambiarlo por uno nuevo los separaría: se deja y se dice.
  const m = montar(t)
  const ruta = excludeDe(m)
  writeFileSync(ruta, 'a\n')
  linkSync(ruta, join(m.casa, 'mis-exclusiones'))
  assert.match((await trabaja(m, m.repo, () => mas(ruta, BLOQUE))).join('\n'), /info\/exclude \(/)
  assert.equal(leer(ruta), `a\n${BLOQUE}`)
  assert.equal(statSync(ruta).ino, statSync(join(m.casa, 'mis-exclusiones')).ino)
})

test('K1 una línea de la persona justo detrás del bloque de `claude` en `info/exclude` se queda, aunque sea un nombre de la lista', async (t) => {
  const casos: { que: string; hay: string[]; linea: string }[] = [
    { que: 'fuera de su orden', hay: ['.env.local'], linea: '/.env.local\n' },
    { que: 'la que seguiría en la lista', hay: ['.env.production.local'], linea: '/.env.production.local\n' },
    { que: 'sin salto al final', hay: ['.env.production.local'], linea: '/.env.production.local' },
  ]
  for (const { que, hay, linea } of casos) {
    // Como siempre; muerta la aplicación antes de poder apuntar lo que puso; y con otro agente que llega después.
    for (const como of ['apuntado', 'sin apuntar', 'con otro'] as const) {
      const m = montar(t)
      const ruta = excludeDe(m)
      for (const n of hay) writeFileSync(join(m.repo, n), 'CLAVE=1\n')
      writeFileSync(ruta, 'a\n')
      const l = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
      mas(ruta, bloqueSin(...hay))
      if (como !== 'sin apuntar') await m.restos.fijar(l.id)
      mas(ruta, linea)
      if (como === 'con otro') {
        const dos = (await m.restos.preparar({ proyecto: m.repo, sesion: 's2', agente: 'b' }))!
        mas(ruta, bloqueSin(...hay))
        await m.restos.fijar(dos.id)
        assert.deepEqual(await m.restos.soltar(dos.id), [])
      }
      assert.deepEqual(como === 'sin apuntar' ? await m.abrir().alReabrir() : await m.restos.soltar(l.id), [], `${que}, ${como}`)
      assert.equal(leer(ruta), `a\n${linea}`, `${que}, ${como}`)
    }
  }
  // Escrita antes de que se apunte el bloque: la delata el orden, que en los de `claude` es siempre el mismo.
  const o = montar(t)
  writeFileSync(excludeDe(o), 'a\n')
  assert.deepEqual(await trabaja(o, o.repo, () => mas(excludeDe(o), `${bloqueSin('.env.local')}/.env.local\n`)), [])
  assert.equal(leer(excludeDe(o)), 'a\n/.env.local\n')
  // Un bloque que alguien ha cambiado por dentro: no se sabe qué es de quién.
  const m = montar(t)
  const ruta = excludeDe(m)
  writeFileSync(ruta, 'a\n')
  const dudas = await trabaja(m, m.repo, () => mas(ruta, BLOQUE), () => writeFileSync(ruta, `a\n${CABECERA}/.env\n`))
  assert.equal(leer(ruta), `a\n${CABECERA}/.env\n`)
  assert.match(dudas.join('\n'), /info\/exclude \(/)
  // Nada que tapar y sin apuntar: este agente no pone bloque, así que el que haya es de otro `claude`, de fuera de TALOS.
  const n = montar(t)
  for (const x of NOMBRES) writeFileSync(join(n.repo, x), 'mio\n')
  writeFileSync(excludeDe(n), 'a\n')
  await n.restos.preparar({ proyecto: n.repo, sesion: 's', agente: 'a' })
  mas(excludeDe(n), BLOQUE)
  assert.match((await n.abrir().alReabrir()).flatMap((q) => q.dudas).join('\n'), /info\/exclude \(tiene líneas de Claude Code/)
  assert.equal(leer(excludeDe(n)), `a\n${BLOQUE}`)
})

test('K1 `info/exclude` con CRLF, sin salto final o con acentos: lo de la persona queda byte a byte, y una línea suya no se pega a otra', async (t) => {
  const utf8 = (s: string) => Buffer.from(s, 'utf8').toString('latin1')
  const casos: [string, string, string, string][] = [
    // [qué, antes, lo que la persona añade detrás, lo que queda]
    ['CRLF', 'a\r\nb\r\n', 'c\r\n', 'a\r\nb\r\nc\r\n'],
    ['CRLF, sin salto final', 'a\r\nb', '', 'a\r\nb'],
    ['acentos en UTF-8', utf8('# año\nspañol/\n日本/\n'), utf8('ñandú/\n'), utf8('# año\nspañol/\n日本/\nñandú/\n')],
    ['acentos en Latin-1, sin salto final', '\xe1rbol/', '', '\xe1rbol/'],
    ['con marca de UTF-8 al principio', '\xef\xbb\xbfa\n', '', '\xef\xbb\xbfa\n'],
    ['sin salto final, y escribe detrás', 'salidas/', 'mio/\n', 'salidas/\nmio/\n'],
    ['CRLF sin salto final, y escribe detrás', 'a\r\nb', 'c\r\n', 'a\r\nb\nc\r\n'],
    ['su última línea, sin salto', 'a\n', utf8('año'), utf8('a\naño')],
  ]
  for (const bloques of [1, 2]) {
    for (const [que, antes, detras, queda] of casos) {
      const m = montar(t)
      const ruta = excludeDe(m)
      writeFileSync(ruta, antes, 'latin1')
      assert.deepEqual(await trabaja(m, m.repo, () => mas(ruta, BLOQUE.repeat(bloques)), () => mas(ruta, detras)), [], que)
      assert.equal(leer(ruta), queda, `${que}, ${bloques}`)
    }
  }
})

test('K1 una carpeta vacía que la persona crea mientras trabaja un agente se queda aunque después llegue otro, y se dice', async (t) => {
  const m = montar(t)
  const uno = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
  mkdirSync(join(m.repo, '.claude', 'agents'), { recursive: true })
  await m.restos.fijar(uno.id)
  const suyas = [join(m.casa, 'bin'), join(m.repo, 'node_modules')]
  for (const c of suyas) mkdirSync(c)
  const dos = (await m.restos.preparar({ proyecto: m.repo, sesion: 's2', agente: 'b' }))!
  mkdirSync(join(m.repo, '.claude', 'commands'))
  await m.restos.fijar(dos.id)
  const dudas = [...await m.restos.soltar(uno.id), ...await m.restos.soltar(dos.id)]
  for (const c of suyas) {
    assert.ok(existsSync(c), c)
    assert.ok(dudas.some((x) => x.startsWith(`${c} (`)), `${c}: ${dudas.join('; ')}`)
  }
  // Las de los agentes, de uno y de otro, sí.
  assert.ok(!existsSync(join(m.repo, '.claude')))
})

test('K1 si apuntar lo del arranque falla una vez, lo vacío que la persona crea después no se toma por nuestro; lo que puso `claude` sí se quita', async (t) => {
  for (const otro of [false, true]) {
    const m = montar(t)
    const ruta = excludeDe(m)
    writeFileSync(ruta, 'a\n')
    const uno = (await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' }))!
    for (const n of NOMBRES.filter((x) => x !== '.env.local')) vacio(join(m.repo, n))
    mkdirSync(join(m.repo, '.claude', 'agents'), { recursive: true })
    mas(ruta, bloqueSin())
    const pedir = m.aparte.pedir.bind(m.aparte)
    m.aparte.pedir = () => Promise.reject(new SinRespuesta('El disco no contesta.'))
    await assert.rejects(m.restos.fijar(uno.id), SinRespuesta)
    m.aparte.pedir = pedir
    espera(100)
    const suyos = [join(m.repo, '.env.local'), join(m.repo, 'node_modules'), join(m.casa, '.npmrc')]
    for (const r of suyos) if (r.endsWith('modules')) mkdirSync(r); else vacio(r)
    const dudas: string[] = []
    if (otro) {
      const dos = (await m.restos.preparar({ proyecto: m.repo, sesion: 's2', agente: 'b' }))!
      mas(ruta, bloqueSin())
      await m.restos.fijar(dos.id)
      dudas.push(...await m.restos.soltar(uno.id), ...await m.restos.soltar(dos.id))
      // Con otro agente delante, lo suyo ya estaba cuando llegó: no hay duda que decir (la carpeta, sí).
      assert.equal(dudas.length, 1, dudas.join('; '))
      assert.ok(dudas[0]!.startsWith(`${suyos[1]!} (`), dudas[0])
    } else {
      // Aunque la aplicación se cierre y sea otra la que limpia.
      dudas.push(...(await m.abrir().alReabrir()).flatMap((q) => q.dudas))
      for (const r of suyos) assert.ok(dudas.some((x) => x.startsWith(`${r} (`)), `${r}: ${dudas.join('; ')}`)
    }
    for (const r of suyos) assert.ok(existsSync(r), `${r}, ${otro}`)
    for (const n of [...NOMBRES.filter((x) => x !== '.env.local'), '.claude']) assert.ok(!existsSync(join(m.repo, n)), `${n}, ${otro}: ${dudas.join('; ')}`)
    assert.equal(leer(ruta), 'a\n')
  }
})

test('K1 si `info/exclude` cambia mientras se limpia, se vuelve a mirar en el momento y lo que la persona ha escrito queda; si no para, se deja entero y se dice', async (t) => {
  for (const veces of [1, Infinity]) {
    const m = montar(t)
    const ruta = excludeDe(m)
    writeFileSync(ruta, 'a\n')
    const s = await sitioGit(m, () => mas(ruta, BLOQUE))
    let van = 0
    let dentro = false
    // La persona guarda justo después de que se haya leído y antes de que se cambie.
    const enMedio = (bien: (...a: unknown[]) => unknown) => (...a: unknown[]) => {
      const r = String(a[0])
      const escribe = !dentro && r.startsWith(ruta) && (r !== ruta || bien.name === 'statSync')
      if (escribe && van < veces) {
        dentro = true
        fs.appendFileSync(ruta, `mio${van++}/\n`)
        dentro = false
      }
      return bien(...a)
    }
    const dudas = conFs({ openSync: enMedio, statSync: enMedio }, () => limpiarSitio(s))
    assert.ok(van > 0)
    const suyo = Array.from({ length: van }, (_, i) => `mio${i}/\n`).join('')
    assert.equal(leer(ruta), veces === 1 ? `a\n${suyo}` : `a\n${BLOQUE}${suyo}`)
    assert.deepEqual(readdirSync(dirname(ruta)), ['exclude'])
    if (veces === 1) assert.deepEqual(dudas, [])
    else assert.match(dudas.join('\n'), /info\/exclude \(no deja de cambiar/)
  }
})

test('K1 un `info/exclude` o un `commondir` que no es un fichero normal (una tubería) no deja esperando: se contesta, se limpia lo demás y no se toca', async (t) => {
  const tuberia = (r: string) => { rmSync(r, { force: true }); execFileSync('mkfifo', [r]) }
  const queda = (m: Montaje) => (JSON.parse(readFileSync(join(m.raiz, 'datos', 'restos.json'), 'utf8')) as { sitios: Sitio[] }).sitios
  for (const que of ['exclude, desde antes', 'exclude, a mitad', 'enlace a una tubería', 'commondir', 'commondir de un worktree'] as const) {
    const m = montar(t)
    const ruta = excludeDe(m)
    const G = join(m.repo, '.git')
    let proyecto = m.repo
    if (que === 'exclude, desde antes') tuberia(ruta)
    if (que === 'enlace a una tubería') { tuberia(join(m.casa, 'tubo')); rmSync(ruta); symlinkSync(join(m.casa, 'tubo'), ruta) }
    if (que === 'commondir') tuberia(join(G, 'commondir'))
    if (que === 'commondir de un worktree') {
      proyecto = join(m.raiz, 'arbol')
      m.git(m.repo, 'worktree', 'add', '-q', proyecto)
      tuberia(join(G, 'worktrees', 'arbol', 'commondir'))
    }
    const t0 = Date.now()
    const dudas = await trabaja(m, proyecto, () => vacio(join(proyecto, 'package.json')), () => { if (que === 'exclude, a mitad') tuberia(ruta) })
    assert.ok(Date.now() - t0 < 6000, `${que}: ${Date.now() - t0} ms`)
    assert.deepEqual(queda(m), [], que)
    assert.ok(!existsSync(join(proyecto, 'package.json')), que)
    assert.equal(dudas.length, que === 'exclude, a mitad' ? 1 : 0, `${que}: ${dudas.join('; ')}`)
    if (que.startsWith('exclude')) assert.ok(lstatSync(ruta).isFIFO(), que)
  }
})

test('K1 lo que nació con el agente pero alguien ha tocado se queda, aunque lo mataran antes de apuntarlo; y una carpeta de la persona no se va por llevar dentro una del agente', async (t) => {
  const m = montar(t)
  await m.restos.preparar({ proyecto: m.repo, sesion: 's', agente: 'a' })
  for (const n of ['.env', '.npmrc', '.yarnrc', 'yarn.lock']) vacio(join(m.repo, n))
  espera(30)
  chmodSync(join(m.repo, '.env'), 0o600)
  fs.utimesSync(join(m.repo, '.npmrc'), new Date(), new Date())
  fs.renameSync(join(m.repo, '.yarnrc'), join(m.repo, 'x'))
  fs.renameSync(join(m.repo, 'x'), join(m.repo, '.yarnrc'))
  const dudas = (await m.abrir().alReabrir()).flatMap((q) => q.dudas)
  assert.deepEqual(dudas.map((x) => x.slice(m.repo.length + 1, x.indexOf(' ('))).sort(), ['.env', '.npmrc', '.yarnrc'])
  assert.deepEqual(readdirSync(m.repo).sort(), ['.env', '.git', '.npmrc', '.yarnrc', 'a.txt', 'sub'])
  // La persona crea `.claude`; más tarde, la primera orden del agente pone dentro la suya.
  const n = montar(t)
  const suya = join(n.repo, '.claude')
  const dicho = await trabaja(n, n.repo, () => undefined, () => { mkdirSync(suya); espera(1100); mkdirSync(join(suya, '.cc-writes')) })
  assert.deepEqual(readdirSync(suya), [])
  assert.ok(dicho.some((x) => x.startsWith(`${suya} (`)), dicho.join('; '))
})
