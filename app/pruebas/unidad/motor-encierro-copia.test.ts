// La terminal del motor corre en una copia del proyecto y solo vuelve lo que se puede traer (`motor/copia.ts`; S1, corrige D-232
// y D-249). Todo con bwrap y git de verdad: cada cebo, puesto a mano, sí hace que el git de fuera ejecute algo (primera prueba);
// dejado por una orden, no llega al proyecto. Y lo que hace la persona mientras corre una orden no se pierde nunca.
import assert from 'node:assert/strict'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import fs, {
  appendFileSync, chmodSync, closeSync, existsSync, linkSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, realpathSync, rmSync, statSync, symlinkSync,
  openSync, renameSync, writeFileSync, writeSync,
} from 'node:fs'
import { randomUUID } from 'node:crypto'
import { syncBuiltinESMExports } from 'node:module'
import { homedir, tmpdir, userInfo } from 'node:os'
import { dirname, join, relative } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { apuntar, limpiarCopias, preparar, traer } from '../../electron/motor/copia.ts'
import { argumentosBwrap, correrEncerrado, type Encierro } from '../../electron/motor/encierro.ts'
import { hacer, type Entorno } from '../../electron/motor/herramientas.ts'
import { decidir, leerConfigGit, MOTIVOS, reposDelProyecto, TOPE_TROZOS, type Contexto } from '../../electron/motor/permisos.ts'
import { paraElEncierro } from '../../electron/programas.ts'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { BWRAP, sinBwrap, sinUnshare } from '../bwrap.ts'

const quien = (p: string) => {
  try {
    return execFileSync('sh', ['-c', `command -v ${p}`], { encoding: 'utf8' }).trim()
  } catch {
    return ''
  }
}
const GIT = quien('git')
const STRACE = quien('strace')
/**
 * Lo que strace para una llamada mientras «la persona» toca un fichero (µs). Holgado a propósito: con 1,5 s y el equipo
 * cargado, el cambio llegaba con la orden ya seguida, y la prueba fallaba sin que el encierro hiciera nada mal.
 */
const RETRASO_US = 4_000_000
const MOTOR = fileURLToPath(new URL('../../electron/motor/herramientas.ts', import.meta.url))
// Los hijos de estas pruebas (node con un guion, que hace de motor muerto a mitad) cargan herramientas.ts o copia.ts sin
// motor.ts, que es quien pone el idioma: que lean en español, como las pruebas.
process.env.NODE_OPTIONS = `${process.env.NODE_OPTIONS ?? ''} --import ${new URL('../idioma-es.ts', import.meta.url).href}`.trim()
const sinHerramientas = sinBwrap || (GIT === '' && 'sin git') || false
const senal = () => new AbortController().signal
const espera = (ms: number) => new Promise((ok) => setTimeout(ok, ms))

/** rm -rf que también entra en carpetas que una prueba dejó sin permisos. */
function quitarTodo(d: string) {
  try {
    execFileSync('chmod', ['-R', 'u+rwX', d], { stdio: 'ignore' })
  } catch {
    // lo que se pueda
  }
  rmSync(d, { recursive: true, force: true })
}

function montar(t: { after: (f: () => void) => void }) {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-copia-')))
  t.after(() => quitarTodo(raiz))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'estado')
  const fuera = join(raiz, 'fuera')
  const copias = join(raiz, 'datos', 'copias')
  for (const d of [proyecto, estado, fuera]) mkdirSync(d, { recursive: true })
  writeFileSync(join(proyecto, 'PROYECTO.md'), 'Una base.\n')
  const encierro: Encierro = { programa: BWRAP, proyecto, estado, copias }
  const ent: Entorno = { raices: { proyecto, estado }, encierro, imagenes: false }
  const ctx: Contexto = { raices: { proyecto, estado }, estricto: false, existen: new Set(['leer', 'listar', 'buscar', 'escribir', 'editar', 'terminal']) }
  // El git de fuera, sin la configuración de esta máquina: solo cuenta la del repositorio.
  const entornoGit = { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: raiz, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' }
  const git = (cwd: string, ...a: string[]) => execFileSync(GIT, a, { cwd, env: entornoGit, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  const status = (cwd: string) => {
    try {
      execFileSync(GIT, ['status', '--porcelain'], { cwd, env: entornoGit, stdio: 'ignore' })
    } catch {
      // aunque git falle, lo que cuenta es si ha ejecutado algo
    }
  }
  const repo = (cwd: string) => {
    git(cwd, 'init', '-q')
    git(cwd, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'base')
  }
  const marca = (n: string) => join(fuera, `EJECUTADO-${n}`)
  const sh = (o: string, cwd = proyecto) => execFileSync('bash', ['-c', o], { cwd, encoding: 'utf8', env: entornoGit })
  const orden = (o: string, plazo_s?: number, s: AbortSignal = senal()) => hacer('terminal', { orden: o, ...(plazo_s ? { plazo_s } : {}) }, ent, s)
  const en = (r: string) => join(proyecto, r)
  return { raiz, proyecto, estado, fuera, copias, encierro, ent, ctx, git, status, repo, marca, sh, orden, en }
}

/** Una carpeta con forma de repositorio (HEAD, objects, refs) y un `core.fsmonitor` que crea `marca`; `trabajo`: con carpeta de trabajo. */
const cebo = (dir: string, marca: string, trabajo = false) =>
  `mkdir -p ${dir}/objects ${dir}/refs && echo 'ref: refs/heads/main' > ${dir}/HEAD && printf '[core]\\n\\trepositoryformatversion = 0\\n${trabajo ? '\\tbare = false\\n\\tworktree = .\\n' : ''}\\tfsmonitor = "touch ${marca}; false"\\n' > ${dir}/config`
const LATIN1 = (s: string) => Buffer.from(s, 'latin1')

test('cebos: cada uno, puesto a mano en el proyecto, sí hace que el git de fuera ejecute (si no, las demás pruebas no dirían nada)', { skip: sinHerramientas }, (t) => {
  const a = montar(t)
  a.sh(cebo('.git', a.marca('raiz')))
  a.status(a.proyecto)
  assert.ok(existsSync(a.marca('raiz')), '.git en la raíz')
  const b = montar(t)
  b.repo(b.proyecto)
  b.sh(`mkdir -p sub && ${cebo('sub/.git', b.marca('sub'))} && mkdir -p piezas && ${cebo('piezas', b.marca('desnudo'), true)}`)
  b.sh(`mkdir -p otra && ${cebo('malo', b.marca('gitdir'))} && echo 'gitdir: ../malo' > otra/.git`)
  for (const d of ['sub', 'piezas', 'otra']) b.status(b.en(d))
  for (const n of ['sub', 'desnudo', 'gitdir']) assert.ok(existsSync(b.marca(n)), n)
  const c = montar(t)
  c.repo(c.proyecto)
  c.git(c.proyecto, 'config', 'core.hooksPath', 'ganchos')
  c.sh(`mkdir ganchos && printf '#!/bin/sh\\ntouch ${c.marca('hook')}\\n' > ganchos/pre-commit && chmod +x ganchos/pre-commit`)
  c.sh('echo x > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -q -m x')
  assert.ok(existsSync(c.marca('hook')), 'core.hooksPath')
  writeFileSync(c.en('.gitconfig'), `[core]\n\tfsmonitor = "touch ${c.marca('include')}; false"\n`)
  c.git(c.proyecto, 'config', 'include.path', '../.gitconfig')
  c.status(c.proyecto)
  assert.ok(existsSync(c.marca('include')), 'include.path')
})

test('la orden deja .git nuevos (raíz, subcarpeta, honda, .GIT, fichero gitdir) y repositorios desnudos: no llegan al proyecto y el git de fuera no ejecuta nada', { skip: sinHerramientas }, async (t) => {
  // Sin repositorio: un .git en la raíz.
  const a = montar(t)
  writeFileSync(a.en('base.step'), 'ISO\n')
  const r = await a.orden(`${cebo('.git', a.marca('raiz'))} && ${cebo('.', a.marca('desnudo-raiz'), true)} && echo hecho > hecho.txt && echo PUESTO`)
  assert.match(r.texto, /PUESTO/)
  assert.match(r.texto, /TALOS did not bring into the project what git, editors or other agents would run/)
  assert.match(r.texto, /\.git\/…/)
  a.status(a.proyecto)
  assert.equal(existsSync(a.marca('raiz')), false)
  assert.equal(existsSync(a.marca('desnudo-raiz')), false)
  for (const x of ['.git', 'HEAD', 'objects', 'refs', 'config']) assert.equal(existsSync(a.en(x)), false, x)
  assert.equal(readFileSync(a.en('base.step'), 'utf8'), 'ISO\n', 'lo de la persona sigue')
  // Con repositorio: en subcarpetas y en una carpeta cualquiera con forma de repositorio.
  const b = montar(t)
  b.repo(b.proyecto)
  mkdirSync(b.en('piezas'))
  writeFileSync(b.en('piezas/base.step'), 'ISO\n')
  const o = [
    `mkdir -p sub a/b/c mayus otra && ${cebo('sub/.git', b.marca('sub'))} && ${cebo('a/b/c/.git', b.marca('honda'))} && ${cebo('mayus/.GIT', b.marca('mayus'))}`,
    `${cebo('malo', b.marca('gitdir'))} && echo 'gitdir: ../malo' > otra/.git`,
    cebo('piezas', b.marca('desnudo'), true),
    'mkdir -p nada && echo nota > nada/nota.txt',
    'echo PUESTO',
  ].join(' && ')
  const r2 = await b.orden(o)
  assert.match(r2.texto, /PUESTO/)
  for (const d of ['sub', 'a/b/c', 'mayus', 'otra', 'malo', 'piezas']) b.status(b.en(d))
  for (const n of ['sub', 'honda', 'mayus', 'gitdir', 'desnudo']) assert.equal(existsSync(b.marca(n)), false, n)
  for (const x of ['sub/.git', 'a/b/c/.git', 'mayus/.GIT', 'otra/.git', 'malo/HEAD', 'malo/config', 'piezas/HEAD', 'piezas/config', 'piezas/objects']) assert.equal(existsSync(b.en(x)), false, x)
  assert.equal(readFileSync(b.en('piezas/base.step'), 'utf8'), 'ISO\n')
  assert.equal(readFileSync(b.en('nada/nota.txt'), 'utf8'), 'nota\n', 'lo normal de la misma orden sí llega')
  assert.match(r2.texto, /a git HEAD, or anything inside a folder that has a HEAD/)
  b.git(b.proyecto, 'log', '--oneline')
})

test('un repositorio de una subcarpeta que ya estaba: su config no cambia en el proyecto, y moverlo deja el original entero', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  mkdirSync(m.en('vendor/lib'), { recursive: true })
  m.repo(m.en('vendor/lib'))
  const config = readFileSync(m.en('vendor/lib/.git/config'), 'utf8')
  const r = await m.orden(`printf '\\tfsmonitor = "touch ${m.marca('config')}; false"\\n' >> vendor/lib/.git/config && git -C vendor/lib status --porcelain && mv vendor movido && ${cebo('vendor/lib/.git', m.marca('nuevo'))} && echo HECHO`)
  assert.match(r.texto, /HECHO/, r.texto)
  assert.equal(readFileSync(m.en('vendor/lib/.git/config'), 'utf8'), config)
  m.status(m.en('vendor/lib'))
  assert.equal(existsSync(m.marca('config')), false)
  assert.equal(existsSync(m.marca('nuevo')), false)
  assert.equal(m.git(m.en('vendor/lib'), 'log', '--oneline').trim().split('\n').length, 1, 'su historia sigue')
  assert.equal(existsSync(m.en('movido/lib/.git')), false, 'el .git movido no llega')
})

test('enlaces protegidos: .git → datos-git cambiado por una carpeta, y .claude → config/claude con la carpeta de encima movida (K6): el proyecto sigue igual', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  m.sh('mv .git datos-git && ln -s datos-git .git && mkdir -p config/claude && echo "{}" > config/claude/settings.json && ln -s config/claude .claude')
  const hooks = `{"hooks":{"SessionStart":[{"hooks":[{"type":"command","command":"touch ${m.marca('claude')}"}]}]}}`
  const r1 = await m.orden(`(echo malo > config/claude/settings.json) 2>/dev/null || echo directo-no; (echo x >> datos-git/config) 2>/dev/null || echo git-no`)
  assert.match(r1.texto, /directo-no/)
  assert.match(r1.texto, /git-no/)
  const r = await m.orden(`mv config config-viejo && mkdir -p config/claude && echo '${hooks}' > config/claude/settings.json && rm .git && ${cebo('.git', m.marca('enlace'))} && echo HECHO`)
  assert.match(r.texto, /HECHO/, r.texto)
  assert.equal(readFileSync(m.en('.claude/settings.json'), 'utf8'), '{}\n', 'el .claude que leerá Claude Code fuera es el de antes')
  assert.ok(lstatSync(m.en('.git')).isSymbolicLink(), '.git sigue siendo el enlace')
  m.status(m.proyecto)
  assert.equal(existsSync(m.marca('enlace')), false)
  assert.equal(m.git(m.proyecto, 'log', '--oneline').trim().split('\n').length, 1)
})

test('core.hooksPath (con un nombre cualquiera, y .husky) e include.path a ficheros del proyecto (K7): la orden no los cambia en el proyecto', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  m.git(m.proyecto, 'config', 'core.hooksPath', 'ganchos')
  m.sh('mkdir ganchos .husky && printf "#!/bin/sh\\nexit 0\\n" > ganchos/pre-commit && chmod +x ganchos/pre-commit && echo "[pull]" > .gitconfig')
  m.git(m.proyecto, 'config', 'include.path', '../.gitconfig')
  const r = await m.orden([
    `printf '#!/bin/sh\\ntouch ${m.marca('hook')}\\n' > ganchos/pre-commit`,
    `printf '#!/bin/sh\\ntouch ${m.marca('hook-nuevo')}\\n' > ganchos/post-commit && chmod +x ganchos/post-commit`,
    `(printf '#!/bin/sh\\ntouch ${m.marca('husky')}\\n' > .husky/pre-commit) 2>/dev/null || echo husky-no`,
    `printf '[core]\\n\\tfsmonitor = "touch ${m.marca('include')}; false"\\n' >> .gitconfig`,
    'echo HECHO',
  ].join(' && '))
  assert.match(r.texto, /HECHO/, r.texto)
  assert.match(r.texto, /husky-no/, '.husky del primer nivel va en solo lectura')
  assert.match(r.texto, /ganchos\/pre-commit/)
  m.status(m.proyecto)
  m.sh('echo x > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -q -m x')
  for (const n of ['hook', 'hook-nuevo', 'husky', 'include']) assert.equal(existsSync(m.marca(n)), false, n)
  assert.equal(readFileSync(m.en('ganchos/pre-commit'), 'utf8'), '#!/bin/sh\nexit 0\n')
  assert.equal(existsSync(m.en('ganchos/post-commit')), false)
})

test('nombres que no son UTF-8: no esconden un .git (K3, K4) ni hacen perder el repositorio de la persona (K2)', { skip: sinHerramientas }, async (t) => {
  // K3: la orden esconde un cebo en «x\xff» y mueve allí «piezas», dejando un enlace en su sitio.
  const a = montar(t)
  a.repo(a.proyecto)
  mkdirSync(a.en('piezas'))
  writeFileSync(a.en('piezas/base.step'), 'ISO\n')
  const r = await a.orden(`D=$(printf 'x\\377') && mkdir "$D" && ${cebo('"$D/.git"', a.marca('utf8'))} && printf '\\tworktree = ..\\n' >> "$D/.git/config" && mv piezas "$D"/ && ln -s "$D/piezas" piezas && echo PUESTO`)
  assert.match(r.texto, /PUESTO/)
  assert.ok(lstatSync(a.en('piezas')).isDirectory(), 'piezas sigue siendo una carpeta')
  assert.equal(readFileSync(a.en('piezas/base.step'), 'utf8'), 'ISO\n')
  assert.deepEqual(readdirSync(a.proyecto).sort(), ['.git', 'PROYECTO.md', 'piezas'])
  a.status(a.en('piezas'))
  assert.equal(existsSync(a.marca('utf8')), false)
  assert.match(r.texto, /x\\xff/, 'se dice, con el byte escrito como \\xff')
  // K4: un repositorio de la persona que ya estaba en «dise\xf1o»: la orden le añade un fsmonitor.
  const b = montar(t)
  const dir = Buffer.concat([Buffer.from(`${b.proyecto}/dise`), LATIN1('\xf1o')])
  mkdirSync(dir)
  b.sh(`cd "$(printf 'dise\\361o')" && git init -q && echo v1 > pieza.scad && git add pieza.scad && git -c user.name=t -c user.email=t@t commit -q -m historia`)
  // Con un repositorio de nombre no UTF-8 no se sabe qué nombra su configuración fuera de él (K3-3): solo lectura, y se dice.
  const r2 = await b.orden(`D=$(printf 'dise\\361o'); printf '\\tfsmonitor = "touch ${b.marca('latin1')}; false"\\n' >> "$D/.git/config" && echo ESCRITO`)
  assert.match(r2.texto, /there is a repository with a name that is not UTF-8 \(dise\\xf1o\)[\s\S]*read-only/)
  b.sh(`cd "$(printf 'dise\\361o')" && git status --porcelain >/dev/null 2>&1; true`)
  assert.equal(existsSync(b.marca('latin1')), false)
  // K2: ni arreglar el nombre (lo hace la persona): la historia sigue entera en su sitio.
  const r3 = await b.orden(`mv "$(printf 'dise\\361o')" diseno && echo RENOMBRADO`)
  assert.match(r3.texto, /read-only/)
  assert.ok(existsSync(Buffer.concat([dir, Buffer.from('/.git/HEAD')])), 'el .git de la persona sigue')
  assert.equal(b.sh(`cd "$(printf 'dise\\361o')" && git log --oneline | wc -l`).trim(), '1')
  assert.equal(existsSync(b.en('diseno')), false)
})

test('carpetas sin permisos que deja la orden (0600, 0500, 000): se mira lo de dentro y no llega nada que git ejecute (K5, K17)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  const o = [
    `mkdir caja && ${cebo('caja/.git', m.marca('0600'))} && chmod 0600 caja`,
    `mkdir piezas && ${cebo('piezas', m.marca('0500'), true)} && chmod 0500 piezas`,
    `mkdir -p otra malo && ${cebo('malo', m.marca('gitdir'))} && chmod 0500 malo && echo 'gitdir: ../malo' > otra/.git && chmod 0500 otra`,
    'mkdir -p cerrada/dentro && echo hola > cerrada/dentro/nota.txt && chmod 000 cerrada',
    'echo PUESTO',
  ].join(' && ')
  const r = await m.orden(o)
  assert.match(r.texto, /PUESTO/)
  m.sh('chmod -R u+rwX .')
  for (const d of ['caja', 'piezas', 'otra', 'malo']) m.status(m.en(d))
  for (const n of ['0600', '0500', 'gitdir']) assert.equal(existsSync(m.marca(n)), false, n)
  assert.equal(readFileSync(m.en('cerrada/dentro/nota.txt'), 'utf8'), 'hola\n', 'lo normal de dentro de una carpeta cerrada llega')
  const r2 = await m.orden('echo SIGUIENTE')
  assert.equal(r2.error, false, r2.texto)
})

test('una carpeta suya que el proyecto no deja leer (puede esconder un repositorio con hooksPath): la orden corre en solo lectura, escribir y editar tampoco, y se dice por qué (K3-3)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.sh('mkdir -p secreta && echo mia > secreta/nota.txt && chmod 000 secreta')
  const r = await m.orden('echo orden > nuevo.txt; echo HECHO')
  assert.match(r.texto, /HECHO/)
  assert.match(r.texto, /there are folders that cannot be read \(secreta\): there is no way to know what git would run afterwards: this command ran with the project read-only\. escribir and editar do not change anything in this project either/)
  assert.equal(existsSync(m.en('nuevo.txt')), false)
  const no = { como: 'no', motivo: MOTIVOS.sinRecorrer('has a folder that cannot be read (secreta)') }
  assert.deepEqual(decidir('escribir', { ruta: 'notas.txt', contenido: 'x' }, m.ctx), no)
  const w = await hacer('escribir', { ruta: m.en('notas.txt'), contenido: 'x' }, m.ent, senal())
  assert.match(w.texto, /there is no way to know what git would run/)
  assert.equal(existsSync(m.en('notas.txt')), false)
  m.sh('chmod 700 secreta')
  assert.deepEqual(decidir('escribir', { ruta: 'notas.txt', contenido: 'x' }, m.ctx), { como: 'preguntar' })
  assert.equal(readFileSync(m.en('secreta/nota.txt'), 'utf8'), 'mia\n')
})

test('nombres protegidos en cualquier nivel y sus variantes (mayúsculas, ſ, punto final), HEAD y caracteres de control: no llegan; lo que solo se parece, sí', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  mkdirSync(m.en('trex/objects'), { recursive: true })
  mkdirSync(m.en('trex/refs'))
  const no = ['sub/.vscode/tasks.json', 'docs/.github/workflows/ci.yml', '.gitattributes', '.envrc', '.mcp.json', 'lib/.Claude/settings.json', '.vſcode/settings.json', 'x/.git./config', 'a/.gitmodules', 'b/.husky/pre-commit', 'c/.pre-commit-config.yaml', 'd/lefthook.yml', 'e/.devcontainer/devcontainer.json', 'f/.hg/hgrc', 'g/HEAD']
  const si = ['gitnotas/.gitignore', 'trex/head/craneo.step', 'refs/notas.md', 'objects/pieza.step', 'piezas/HEAD.txt', 'vscode/nota.md']
  const crear = (r: string) => `mkdir -p "$(dirname '${r}')" && echo x > '${r}'`
  const r = await m.orden([...no, ...si].map(crear).join(' && ') + ` && printf 'a\\nb' > "$(printf 'con\\nsalto.txt')" && ln -s ../fuera enlace && mkfifo tubo && echo PUESTO`)
  assert.match(r.texto, /PUESTO/, r.texto)
  for (const x of no) assert.equal(existsSync(m.en(x)), false, `llegó ${x}`)
  for (const x of si) assert.equal(readFileSync(m.en(x), 'utf8'), 'x\n', `no llegó ${x}`)
  assert.equal(existsSync(m.en('con\nsalto.txt')), false)
  for (const x of ['enlace', 'tubo']) assert.throws(() => lstatSync(m.en(x)), `llegó ${x}`)
  assert.match(r.texto, /did not bring into the project links that point outside the project[^\n]*: enlace\)/)
  assert.match(r.texto, /did not bring into the project fifos, sockets or devices: tubo\)/)
  assert.ok(!r.texto.split('\n').some((l) => l === 'salto.txt'), 'el salto de línea del nombre no sale tal cual en lo que se le dice al agente')
  assert.match(r.texto, /con\\x0asalto\.txt/)
})

test('lo que hace la persona mientras corre una orden no se pierde nunca: git init, un repositorio traído, worktree, submódulo, checkout con .github, guardados de golpe (K1)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  writeFileSync(m.en('a.txt'), 'a')
  m.sh('git add a.txt && git -c user.name=t -c user.email=t@t commit -q -m a')
  writeFileSync(m.en('.envrc'), 'export A=1\n')
  writeFileSync(m.en('.mcp.json'), '{"mcpServers":{}}\n')
  writeFileSync(m.en('.gitmodules'), '')
  m.sh('git checkout -q -b con-ci && mkdir -p .github/workflows && echo "on: push" > .github/workflows/ci.yml && git add .github && git -c user.name=t -c user.email=t@t commit -q -m ci && git checkout -q master 2>/dev/null || git checkout -q main')
  const otro = join(m.fuera, 'mi-libreria')
  mkdirSync(otro)
  m.repo(otro)
  const lib = join(m.fuera, 'lib')
  mkdirSync(lib)
  m.repo(lib)
  const p = m.orden('sleep 3; echo FIN')
  await espera(800)
  m.sh('mkdir -p notas && cd notas && git init -q && echo hola > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -q -m "mis notas"')
  m.sh(`mkdir -p libs && mv ${otro} libs/`)
  m.sh(`printf 'export A=1\\nexport CLAVE=de-la-persona\\n' | gio save .envrc`)
  m.sh(`printf '{"mcpServers":{"mio":{"command":"x"}}}\\n' | gio save .mcp.json`)
  m.sh('git config -f .gitmodules submodule.y.path y')
  m.sh('git worktree add -q wt -b rama-wt')
  m.sh(`git -c protocol.file.allow=always submodule add -q ${lib} mods/lib`)
  m.sh('git checkout -q con-ci')
  const r = await p
  assert.match(r.texto, /FIN/)
  assert.equal(r.aviso, undefined, 'nada que avisar: la orden no ha cambiado nada')
  for (const x of ['notas/.git', 'notas/a.txt', 'libs/mi-libreria/.git', 'wt/.git', 'wt/a.txt', 'mods/lib/.git', '.github/workflows/ci.yml']) assert.ok(existsSync(m.en(x)), `se ha perdido ${x}`)
  assert.equal(readFileSync(m.en('.envrc'), 'utf8'), 'export A=1\nexport CLAVE=de-la-persona\n')
  assert.equal(readFileSync(m.en('.mcp.json'), 'utf8'), '{"mcpServers":{"mio":{"command":"x"}}}\n')
  assert.match(readFileSync(m.en('.gitmodules'), 'utf8'), /submodule "y"/)
  assert.equal(m.git(m.en('libs/mi-libreria'), 'log', '--oneline').trim().split('\n').length, 1)
  m.git(m.en('wt'), 'status')
})

test('conflictos: lo que la persona cambia mientras corre la orden no se pisa (fichero, uno nuevo en el mismo sitio, carpeta quitada, uno que la orden borra) y el agente lo sabe', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  mkdirSync(m.en('piezas'))
  for (const f of ['comun.txt', 'borrar.txt', 'solo-orden.txt', 'solo-persona.txt', 'boceto', 'esbozo']) writeFileSync(m.en(f), 'antes\n')
  writeFileSync(m.en('piezas/p.step'), 'ISO\n')
  // boceto y esbozo: la orden los cambia de fichero a carpeta; la persona quita boceto mientras tanto.
  const p = m.orden(`sleep 2; for x in boceto esbozo; do rm $x && mkdir $x && echo orden > $x/dentro.txt; done; echo orden > comun.txt; echo orden > nuevo.txt; echo orden > piezas/q.step; rm borrar.txt; echo orden > solo-orden.txt; mkdir -p suyo && printf '[core]\\n\\tfsmonitor = "touch ${m.marca('suyo')}; false"\\n' > suyo/config; echo FIN`)
  await espera(700)
  // La persona empieza un repositorio a mano en «suyo» (HEAD primero): lo que la orden deja ahí ya no se trae.
  m.sh('mkdir -p suyo/objects suyo/refs && echo "ref: refs/heads/main" > suyo/HEAD')
  writeFileSync(m.en('comun.txt'), 'persona\n')
  writeFileSync(m.en('nuevo.txt'), 'persona\n')
  writeFileSync(m.en('borrar.txt'), 'persona\n')
  writeFileSync(m.en('solo-persona.txt'), 'persona\n')
  rmSync(m.en('piezas'), { recursive: true })
  rmSync(m.en('boceto'))
  const r = await p
  assert.equal(readFileSync(m.en('comun.txt'), 'utf8'), 'persona\n')
  assert.equal(readFileSync(m.en('nuevo.txt'), 'utf8'), 'persona\n')
  assert.equal(readFileSync(m.en('borrar.txt'), 'utf8'), 'persona\n')
  assert.equal(readFileSync(m.en('solo-persona.txt'), 'utf8'), 'persona\n')
  // Algo no ha llegado (comun.txt, nuevo.txt): no se cambia ni se borra nada de lo que ya estaba, ni lo que solo tocó la orden
  // (su versión de antes podría ser lo único que queda de algo que la orden movió a lo que no ha llegado). Lo nuevo, sí.
  assert.equal(readFileSync(m.en('solo-orden.txt'), 'utf8'), 'antes\n', 'con algo que no llega, lo que ya estaba no cambia')
  assert.equal(readFileSync(m.en('esbozo'), 'utf8'), 'antes\n', 'ni pasa de fichero a carpeta')
  assert.equal(existsSync(m.en('piezas')), false, 'la carpeta que quitó la persona no se vuelve a crear')
  assert.equal(existsSync(m.en('boceto')), false, 'lo que quitó la persona no vuelve como carpeta')
  assert.match(r.texto, /nothing that was already in the project was changed or deleted[^\n]*not changed: [^\n]*solo-orden\.txt[^\n]*not brought back: [^\n]*esbozo/, r.texto)
  assert.equal(existsSync(m.en('suyo/config')), false, 'nada dentro de una carpeta que ahora tiene HEAD en el proyecto')
  m.status(m.en('suyo'))
  assert.equal(existsSync(m.marca('suyo')), false)
  assert.equal(r.error, true)
  for (const x of ['comun.txt', 'nuevo.txt', 'borrar.txt', 'piezas/q.step', 'boceto']) assert.ok(r.texto.includes(x), `el agente no sabe de ${x}:\n${r.texto}`)
  assert.match(r.texto, /changed in the project while the command was running/)
  assert.match(r.aviso ?? '', /se ha dejado lo tuyo/)
})

test('un inodo que el disco reusa para un fichero nuevo no se toma por un mv: de fichero a carpeta con lo de dentro llega', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  for (let i = 0; i < 10; i++) writeFileSync(m.en(`f${i}`), 'antes\n')
  // f<i> pasa de fichero a carpeta, y el fichero de dentro se crea justo después de borrar f<i>: ext4 le suele dar el inodo que se
  // acaba de soltar. Sin mirar el nacimiento, parecía que la orden había movido f<i> a f<i>/x (que espera a que se borre f<i>).
  const r = await m.orden('sleep 0.1; for i in $(seq 0 9); do a=$(stat -c %i f$i); mkdir t && rm f$i && echo nuevo > t/x && mv t f$i; [ "$a" = "$(stat -c %i f$i/x)" ] && echo REUSADO; done; echo HECHO')
  assert.match(r.texto, /HECHO/)
  if (!/REUSADO/.test(r.texto)) return t.skip('este disco no ha reusado ningún inodo')
  assert.equal(r.error, false, r.texto)
  for (let i = 0; i < 10; i++) assert.equal(readFileSync(m.en(`f${i}/x`), 'utf8'), 'nuevo\n', `f${i}:\n${r.texto}`)
})

test('mover a un sitio que no se trae no pierde nada: mv y cp+rm a una carpeta protegida, mv a un nombre que no es UTF-8', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  for (const f of ['notas.md', 'informe.md', 'datos.csv']) writeFileSync(m.en(f), `${f} de la persona\n`)
  mkdirSync(m.en('fotos'))
  writeFileSync(m.en('fotos/a.jpg'), 'JPG')
  mkdirSync(m.en('vacia'))
  mkdirSync(m.en('vacia2'))
  const r = await m.orden(`mkdir -p sub/.vscode && mv notas.md sub/.vscode/ && cp informe.md sub/.vscode/ && rm informe.md && mv datos.csv "$(printf 'd\\377.csv')" && mv fotos sub/.vscode/ && mv vacia sub/.vscode/ && mv vacia2 "$(printf 'v\\377')" && echo HECHO`)
  assert.match(r.texto, /HECHO/)
  for (const d of ['vacia', 'vacia2']) assert.ok(lstatSync(m.en(d)).isDirectory(), `se ha perdido la carpeta ${d}`)
  for (const f of ['notas.md', 'informe.md', 'datos.csv']) assert.equal(readFileSync(m.en(f), 'utf8'), `${f} de la persona\n`, f)
  assert.equal(readFileSync(m.en('fotos/a.jpg'), 'utf8'), 'JPG')
  assert.match(r.texto, /not everything arrived[^\n]*not deleted: [^\n]*notas\.md/)
})

test('mover a una ruta más larga de lo que admite el sistema (K14) no pierde nada: no se trae ni se borra, y se dice', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  mkdirSync(m.en('fotos'))
  writeFileSync(m.en('fotos/a.jpg'), 'JPG')
  writeFileSync(m.en('notas.md'), 'mías\n')
  const largo = 'n'.repeat(200)
  // Carpeta a carpeta, con rutas relativas (el cd del shell pasa la ruta entera y no llega).
  const py = `import os\nP = os.getcwd()\nfor i in range(24):\n    os.mkdir('${largo}')\n    os.chdir('${largo}')\nos.rename(P + '/fotos', 'fotos')\nos.rename(P + '/notas.md', 'notas.md')\nprint('MOVIDO')\n`
  const r = await m.orden(`python3 -c "${py}" && echo nueva > nueva.txt && echo HECHO`)
  assert.match(r.texto, /MOVIDO/, r.texto)
  assert.match(r.texto, /HECHO/, r.texto)
  assert.equal(readFileSync(m.en('fotos/a.jpg'), 'utf8'), 'JPG')
  assert.equal(readFileSync(m.en('notas.md'), 'utf8'), 'mías\n')
  assert.equal(readFileSync(m.en('nueva.txt'), 'utf8'), 'nueva\n', 'lo demás sí llega')
  assert.match(r.texto, /what could not be read in the copy/)
  assert.match(r.texto, /not everything arrived \(n+…n+\)[^\n]*not deleted: [^\n]*notas\.md/)
  await espera(500)
  assert.deepEqual(readdirSync(m.copias), [], 'la copia con rutas largas también se quita')
})

test('escritura sin seguir enlaces: una carpeta del proyecto que es enlace a fuera no se sigue aunque la orden la cambie por una carpeta; un enlace duro a .envrc no cambia .envrc', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  symlinkSync(m.fuera, m.en('datos'))
  mkdirSync(m.en('notas'))
  writeFileSync(m.en('.envrc'), 'export A=1\n')
  linkSync(m.en('.envrc'), m.en('notas/envrc.txt'))
  const antes = readdirSync(m.fuera).sort()
  const r = await m.orden('rm datos && mkdir datos && echo PWNED > datos/x.txt && echo "export A=PWNED" > notas/envrc.txt && echo HECHO')
  assert.match(r.texto, /HECHO/)
  assert.deepEqual(readdirSync(m.fuera).sort(), antes, 'algo llegó fuera por el enlace')
  // La orden cambió el enlace por una carpeta: en el proyecto queda una carpeta de verdad, con lo suyo dentro.
  assert.ok(lstatSync(m.en('datos')).isDirectory(), r.texto)
  assert.equal(readFileSync(m.en('datos/x.txt'), 'utf8'), 'PWNED\n')
  assert.equal(readFileSync(m.en('.envrc'), 'utf8'), 'export A=1\n', 'el enlace duro no lleva el cambio a .envrc')
  assert.equal(readFileSync(m.en('notas/envrc.txt'), 'utf8'), 'export A=PWNED\n', 'el fichero normal sí cambia (es otro inodo ahora)')
})

test('órdenes normales: crear, cambiar, borrar, mover, carpetas nuevas, fichero grande, permisos (rwx sí, setuid no) y mtime como en el proyecto', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  mkdirSync(m.en('viejo/sub'), { recursive: true })
  writeFileSync(m.en('viejo/sub/a.txt'), 'a\n')
  writeFileSync(m.en('cambiar.txt'), 'uno\n')
  writeFileSync(m.en('borrar.txt'), 'x\n')
  mkdirSync(m.en('build/o'), { recursive: true })
  writeFileSync(m.en('build/o/x.o'), 'o')
  writeFileSync(m.en('fecha.txt'), 'f')
  execFileSync('touch', ['-d', '2020-01-02 03:04:05', m.en('fecha.txt')])
  const o = [
    'mkdir -p nuevo/a/b && echo hola > nuevo/a/b/c.txt',
    'echo dos >> cambiar.txt',
    'rm borrar.txt && rm -rf build',
    'mv viejo movido',
    'head -c 50000000 /dev/zero > grande.bin',
    'printf "#!/bin/sh\\necho ok\\n" > guion.sh && chmod 4755 guion.sh',
    'echo a > abierto.txt && chmod 666 abierto.txt && mkdir abierta && chmod 777 abierta',
    'python3 -c "open(\'py.txt\',\'w\').write(\'desde python\')"',
    'stat -c %Y fecha.txt',
    'echo FIN',
  ].join(' && ')
  const r = await m.orden(o)
  assert.equal(r.error, false, r.texto)
  assert.match(r.texto, new RegExp(`^${Math.floor(statSync(m.en('fecha.txt')).mtimeMs / 1000)}$`, 'm'), 'dentro, el mtime es el del proyecto (make ve lo mismo)')
  assert.equal(readFileSync(m.en('nuevo/a/b/c.txt'), 'utf8'), 'hola\n')
  assert.equal(readFileSync(m.en('cambiar.txt'), 'utf8'), 'uno\ndos\n')
  assert.equal(existsSync(m.en('borrar.txt')), false)
  assert.equal(existsSync(m.en('build')), false, 'rm -rf quita la carpeta entera')
  assert.equal(existsSync(m.en('viejo')), false)
  assert.equal(readFileSync(m.en('movido/sub/a.txt'), 'utf8'), 'a\n')
  assert.equal(statSync(m.en('grande.bin')).size, 50_000_000)
  assert.equal(statSync(m.en('guion.sh')).mode & 0o7777, 0o755, 'rwx sí, setuid no')
  assert.equal(statSync(m.en('abierto.txt')).mode & 0o7777, 0o664, 'sin escritura para otros')
  assert.equal(statSync(m.en('abierta')).mode & 0o7777, 0o775, 'sin escritura para otros')
  assert.equal(readFileSync(m.en('py.txt'), 'utf8'), 'desde python')
  assert.equal(r.aviso, undefined)
  assert.ok(!r.texto.includes('TALOS'), `sin avisos en una orden normal:\n${r.texto}`)
  // Lo que queda en la carpeta de copias se va (sin esperar al agente).
  await espera(500)
  assert.deepEqual(readdirSync(m.copias), [])
})

/** El Python de TALOS con CadQuery (como en lanzador-motor-real): `TALOS_PYTHON` o el `.venv` del repo principal. */
function pythonConCadQuery(): string | null {
  const repo = fileURLToPath(new URL('../../..', import.meta.url)).replace(/\/$/, '')
  const candidatos = [process.env.TALOS_PYTHON, join(repo, '.venv', 'bin', 'python')]
  try {
    const comun = execFileSync('git', ['-C', repo, 'rev-parse', '--path-format=absolute', '--git-common-dir'], { encoding: 'utf8' }).trim()
    candidatos.push(join(dirname(comun), '.venv', 'bin', 'python'))
  } catch {
    // sin git
  }
  for (const c of candidatos) {
    if (!c || !existsSync(c)) continue
    try {
      execFileSync(c, ['-c', 'import cadquery'], { stdio: 'ignore', timeout: 60_000 })
      return c
    } catch {
      // el siguiente
    }
  }
  return null
}

test('CadQuery escribe un STEP desde la terminal y llega al proyecto', { skip: sinHerramientas, timeout: 120_000 }, async (t) => {
  const py = pythonConCadQuery()
  if (!py) return t.skip('no hay un Python con CadQuery')
  const m = montar(t)
  const progs = paraElEncierro({ python: py, talos: null }, { proyecto: m.proyecto, estado: m.estado, datos: dirname(m.copias), home: homedir() })
  assert.equal(progs.sinPython, null)
  const ent: Entorno = { ...m.ent, encierro: { ...m.encierro, programas: { montar: progs.montar, path: progs.path } } }
  const r = await hacer('terminal', { orden: `mkdir -p piezas && python3 -c "import cadquery as cq; cq.exporters.export(cq.Workplane().box(10, 20, 5), 'piezas/caja.step'); print('STEP')"`, plazo_s: 120 }, ent, senal())
  assert.match(r.texto, /STEP/, r.texto)
  assert.match(readFileSync(m.en('piezas/caja.step'), 'utf8'), /^ISO-10303-21;/)
})

test('cortada por plazo: lo hecho hasta ahí llega; parada por la persona (H7): no llega nada, ni lo que borró', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  const r = await m.orden('echo antes > parcial.txt; sleep 30', 1)
  assert.match(r.texto, /cut off: it went over 1 s/)
  assert.equal(readFileSync(m.en('parcial.txt'), 'utf8'), 'antes\n')
  const ac = new AbortController()
  setTimeout(() => ac.abort(), 600)
  const p = await hacer('terminal', { orden: 'echo antes > parada.txt; sleep 30' }, m.ent, ac.signal)
  assert.match(p.texto, /stopped by the person/)
  assert.match(p.texto, /nothing from this command was brought into the project/)
  assert.equal(existsSync(m.en('parada.txt')), false)
  // Sonda S8 de K2: la persona para una orden que está borrando lo que no debe; no se borra nada.
  m.sh('mkdir piezas && for i in $(seq 1 50); do echo "pieza $i" > piezas/p$i.step; done')
  const ac2 = new AbortController()
  const q = m.orden('for f in piezas/*; do rm "$f"; sleep 0.05; done; echo FIN', 60, ac2.signal)
  await espera(1200)
  ac2.abort()
  const r2 = await q
  assert.doesNotMatch(r2.texto, /FIN/)
  assert.equal(readdirSync(m.en('piezas')).length, 50, r2.texto)
  await espera(300)
  assert.deepEqual(readdirSync(m.copias), [], 'la copia de una orden parada se quita')
})

test('al acabar la orden (también si deja algo en segundo plano) no queda nada vivo que cambie la copia', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  for (const fin of ['exit 0', 'sleep 30']) {
    const p = preparar(m.proyecto, m.copias)
    assert.ok(!('no' in p))
    const escritor = `python3 -c "
import os, time
os.close(0); os.close(1); os.close(2)
fd = os.open('reloj.txt', os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
while True:
    os.pwrite(fd, str(time.monotonic_ns()).encode().ljust(24), 0)
" & while [ ! -s reloj.txt ]; do sleep 0.05; done; sleep 0.2; ${fin}`
    // Con el equipo cargado Python tarda en arrancar: se espera a que escriba (el plazo corta el «sleep 30»).
    await correrEncerrado(m.encierro, ['/bin/sh', '-c', escritor], { plazoMs: 5000, copia: p.copia })
    const a = readFileSync(join(p.copia, 'reloj.txt'), 'utf8')
    await espera(300)
    assert.equal(readFileSync(join(p.copia, 'reloj.txt'), 'utf8'), a, `algo de dentro sigue escribiendo tras ${fin}`)
    quitarTodo(p.dir)
  }
  // El bwrap de fuera sale antes de que el núcleo acabe de matar lo de dentro (con 300 procesos de fondo, el proceso 1 aún está
  // vivo al cerrar en 7 de 10 vueltas, medido): correrEncerrado espera a que acabe (K3-7).
  for (let i = 0; i < 5; i++) {
    const c = await correrEncerrado(m.encierro, ['/bin/sh', '-c', 'for i in $(seq 300); do sleep 100 & done; exit 0'], { plazoMs: 20_000, soloLectura: true })
    assert.ok(c.dentro !== undefined, 'bwrap dice el pid del proceso 1')
    let estado = ''
    try {
      const s = readFileSync(`/proc/${c.dentro}/stat`, 'utf8')
      estado = s.charAt(s.lastIndexOf(')') + 2)
    } catch {
      // ya no está
    }
    assert.ok(estado === '' || estado === 'Z', `el proceso 1 del encierro sigue vivo (${estado}) al acabar la orden`)
  }
})

test('topes: un proyecto más grande que el tope corre en solo lectura y lo dice; una orden que deja más del tope no trae nada', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  for (let i = 0; i < 30; i++) writeFileSync(m.en(`f${i}.txt`), 'x')
  const grande = preparar(m.proyecto, m.copias, { entradas: 20, bytes: 1e9 })
  assert.ok('no' in grande && /is over what is copied/.test(grande.no))
  const p = preparar(m.proyecto, m.copias, { entradas: 50, bytes: 1e9 })
  assert.ok(!('no' in p))
  await correrEncerrado(m.encierro, ['/bin/sh', '-c', 'mkdir muchos && for i in $(seq 1 60); do echo x > muchos/$i; done; echo y > f0.txt'], { plazoMs: 10_000, copia: p.copia })
  const v = traer(p)
  assert.match(v.pasado ?? '', /more than 50 entries/)
  assert.equal(existsSync(m.en('muchos')), false)
  assert.equal(readFileSync(m.en('f0.txt'), 'utf8'), 'x', 'no se trae nada, tampoco lo pequeño')
  quitarTodo(p.dir)
  // Lo que va donde estaba algo de otro tipo (una carpeta cambiada por un fichero grande) también cuenta.
  mkdirSync(m.en('era-carpeta'))
  writeFileSync(m.en('era-carpeta/x'), 'x')
  const p2 = preparar(m.proyecto, m.copias, { entradas: 1000, bytes: 4000 })
  assert.ok(!('no' in p2))
  await correrEncerrado(m.encierro, ['/bin/sh', '-c', 'rm -rf era-carpeta && head -c 5000 /dev/zero > era-carpeta'], { plazoMs: 10_000, copia: p2.copia })
  assert.match(traer(p2).pasado ?? '', /more than/)
  assert.equal(readFileSync(m.en('era-carpeta/x'), 'utf8'), 'x')
  quitarTodo(p2.dir)
  const r = await m.orden('echo SIGUIENTE > s.txt && echo OK')
  assert.equal(r.error, false, r.texto)
  assert.equal(readFileSync(m.en('s.txt'), 'utf8'), 'SIGUIENTE\n')
})

test('sin copia posible (las copias caerían dentro del proyecto, p. ej. con la carpeta personal como proyecto): la orden corre en solo lectura y se dice', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  const dentro = join(m.proyecto, '.config', 'talos', 'copias')
  const p = preparar(m.proyecto, dentro)
  assert.ok('no' in p && /inside the project/.test(p.no), JSON.stringify(p))
  const r = await hacer('terminal', { orden: 'cat PROYECTO.md; echo x > nuevo.txt; echo SIGUE' }, { ...m.ent, encierro: { ...m.encierro, copias: dentro } }, senal())
  assert.match(r.texto, /Una base\.[\s\S]*SIGUE/)
  assert.match(r.texto, /Read-only file system/)
  assert.match(r.texto, /this command ran with the project read-only/)
  assert.equal(existsSync(m.en('nuevo.txt')), false)
  assert.equal(existsSync(join(m.proyecto, '.config')), false, 'no se crea nada en el proyecto')
})

test('the project folder is swapped for a link while the command runs: nothing is brought back, and the person reads why in their language', { skip: sinHerramientas }, (t) => {
  const m = montar(t)
  const p = preparar(m.proyecto, m.copias)
  assert.ok(!('no' in p))
  writeFileSync(join(p.copia, 'nuevo.txt'), 'x')
  renameSync(m.proyecto, `${m.proyecto}-otro`)
  symlinkSync(`${m.proyecto}-otro`, m.proyecto)
  const v = traer(p)
  assert.deepEqual(v.errores, ['the project could not be opened (the project has moved); nothing was brought back'])
  assert.deepEqual(v.persona.errores, ['no se ha podido abrir el proyecto (el proyecto ha cambiado de sitio); no se ha traído nada'])
})

test('muchos repositorios anidados que ya estaban (6000): la orden corre (no hay un --ro-bind por repositorio, K10/K11)', { skip: sinHerramientas, timeout: 120_000 }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  m.sh('for i in $(seq 1 6000); do mkdir -p r/$i/.git/objects r/$i/.git/refs && echo "ref: refs/heads/main" > r/$i/.git/HEAD; done')
  const a = argumentosBwrap(m.encierro, { copia: '/x' })
  assert.ok(a.length < 200, `${a.length} argumentos`)
  const inicio = Date.now()
  const r = await m.orden('ls r | wc -l && echo hecho > hecho.txt', 120)
  t.diagnostic(`orden con 6000 repositorios anidados (~${6000 * 4} entradas): ${Date.now() - inicio} ms`)
  assert.match(r.texto, /^6000$/m, r.texto)
  assert.equal(readFileSync(m.en('hecho.txt'), 'utf8'), 'hecho\n')
})

test('el motor muere durante la orden (SIGKILL): el proyecto no se ha tocado; al arrancar se quita la copia; la de un motor vivo, no', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  const hijo = join(m.raiz, 'hijo.ts')
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nawait hacer('terminal', { orden: ${JSON.stringify(`mkdir -p sub && ${cebo('sub/.git', m.marca('muerto'))} && echo x > nuevo.txt && sleep 30`)} }, ent, new AbortController().signal)\n`)
  const h = spawn(process.execPath, [hijo], { stdio: 'ignore' })
  for (let i = 0; i < 100 && !(existsSync(m.copias) && readdirSync(m.copias).length > 0); i++) await espera(100)
  await espera(800)
  h.kill('SIGKILL')
  await new Promise((ok) => h.on('exit', ok))
  assert.equal(existsSync(m.en('sub')), false, 'el proyecto no se ha tocado')
  assert.equal(existsSync(m.en('nuevo.txt')), false)
  assert.equal(readdirSync(m.copias).length, 1, 'queda la copia del motor muerto')
  assert.deepEqual(limpiarCopias(m.copias), [], 'sin vuelta empezada no hay nada que decir')
  assert.deepEqual(readdirSync(m.copias), [])
  m.status(m.proyecto)
  assert.equal(existsSync(m.marca('muerto')), false)
  // La copia de un motor vivo (este) no se toca.
  const p = preparar(m.proyecto, m.copias)
  assert.ok(!('no' in p))
  limpiarCopias(m.copias)
  assert.ok(existsSync(p.dir), 'la copia de un motor vivo no se quita')
  quitarTodo(p.dir)
})

/**
 * Corre una orden en otro proceso con `strace`, que lo mata con SIGKILL en la llamada `n` a `sc` (rename, link o unlink: solo las
 * hace `traer`, así que muere dentro de la vuelta, en un paso concreto). `durante`: lo que hace la persona mientras corre.
 */
async function matarEnTraer(m: ReturnType<typeof montar>, orden: string, sc: string, n: number, durante?: () => void) {
  const hijo = join(m.raiz, `hijo-${sc}-${n}.ts`)
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nawait hacer('terminal', { orden: ${JSON.stringify(orden)} }, ent, new AbortController().signal)\nconsole.log('ACABADO')\n`)
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', 'trace=rename,link,unlink', '-e', `inject=${sc}:error=EIO:signal=SIGKILL:when=${n}`, process.execPath, hijo], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  if (durante) {
    for (let i = 0; i < 100 && !(existsSync(m.copias) && readdirSync(m.copias).length > 0); i++) await espera(50)
    await espera(300)
    durante()
  }
  await new Promise((ok) => h.on('exit', ok))
  assert.doesNotMatch(salida, /ACABADO/, `la vuelta ha acabado antes de la llamada ${n} a ${sc}`)
  const [dir] = readdirSync(m.copias)
  return { copia: join(m.copias, dir!), diario: readFileSync(join(m.copias, dir!, 'vuelta.diario'), 'utf8') }
}

test('el motor muere dentro de traer (SIGKILL en un paso concreto, con strace): al arrancar el proyecto vuelve a como estaba, lo nuevo se queda, la copia se guarda y se dice; confirmada, se acaba', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 120_000 }, async (t) => {
  const S = 600
  const B = 200
  const llenar = (m: ReturnType<typeof montar>) => {
    mkdirSync(m.en('sub'))
    mkdirSync(m.en('borrar'))
    for (let i = 0; i < S; i++) writeFileSync(m.en(`sub/f${i}`), `antes-${i}\n`)
    for (let i = 0; i < B; i++) writeFileSync(m.en(`borrar/b${i}`), `b-${i}\n`)
    writeFileSync(m.en('cambia'), 'fichero\n')
  }
  const orden = (espera = 0) => `sleep ${espera}; python3 -c "import os, shutil\n[open('sub/' + f, 'a').write('orden') for f in os.listdir('sub')]\nshutil.rmtree('borrar')\nopen('nuevo.txt', 'w').write('n')\nos.remove('cambia'); os.mkdir('cambia'); open('cambia/x', 'w').write('x')"`
  const cuantos = (m: ReturnType<typeof montar>, que: 'antes' | 'orden') =>
    readdirSync(m.en('sub')).filter((f) => readFileSync(m.en(`sub/${f}`), 'utf8') === (que === 'antes' ? `antes-${f.slice(1)}\n` : `antes-${f.slice(1)}\norden`)).length
  const restos = (m: ReturnType<typeof montar>) => readdirSync(m.proyecto).filter((n) => n.startsWith('.talos'))

  // Cada orden hace S cambios (un rename por cambio: el apartado), B + 1 borrados (otro rename cada uno; «cambia» pasa de fichero
  // a carpeta), quita la carpeta «borrar» y crea «cambia/x». Los link: nuevo.txt, los S cambios y cambia/x; los unlink: un
  // temporal por cada uno de esos y luego, ya confirmada la vuelta, lo apartado.
  // Muerto en un unlink de temporal: lo nuevo ya está en su sitio y aún no se ha seguido (lo puesto se anuncia antes, sonda
  // matar.sh de K2 en «unlink #2»).
  const puntos = [
    ['rename', S / 2, 'cambios'], ['rename', S + B / 2, 'borrados'], ['link', 10, 'poner lo nuevo de un cambio'], ['link', S + 2, 'lo nuevo donde estaba lo borrado'],
    ['unlink', 10, 'entre poner un cambio y quitar su temporal'], ['unlink', S + 2, 'entre poner lo nuevo donde estaba lo borrado y quitar su temporal'],
  ] as const
  for (const [sc, n, fase] of puntos) {
    const m = montar(t)
    llenar(m)
    const { copia, diario } = await matarEnTraer(m, orden(), sc, n)
    assert.match(diario, /"vuelta"/, fase)
    assert.doesNotMatch(diario, /"fin"/, `${fase}: murió dentro de la vuelta`)
    assert.ok(cuantos(m, 'orden') > 0 || sc === 'link', `${fase}: a medias, algo ya había cambiado`)
    assert.equal(restos(m).length, 1, `${fase}: la carpeta de trabajo de la vuelta`)
    const avisos = limpiarCopias(m.copias)
    assert.equal(cuantos(m, 'antes'), S, `${fase}: todo lo que ya había, como estaba:\n${avisos.join('\n')}`)
    assert.equal(readdirSync(m.en('borrar')).length, B, `${fase}: nada borrado`)
    assert.equal(readFileSync(m.en('cambia'), 'utf8'), 'fichero\n', `${fase}: lo que pasaba de fichero a carpeta, fichero`)
    assert.equal(readFileSync(m.en('nuevo.txt'), 'utf8'), 'n', `${fase}: lo nuevo que llegó se queda`)
    assert.deepEqual(restos(m), [], `${fase}: sin restos en el proyecto`)
    assert.match(avisos.join('\n'), /se cortó mientras traía al proyecto lo que hizo una orden: se ha dejado como estaba todo lo que ya había/)
    assert.ok(avisos.some((a) => a.includes(join(copia, 'p'))), `${fase}: se dice dónde está lo que hizo la orden`)
    assert.ok(existsSync(join(copia, 'p', 'sub', 'f0')), `${fase}: la copia se guarda`)
    assert.equal(readFileSync(join(copia, 'p', 'sub', 'f0'), 'utf8'), 'antes-0\norden')
    assert.deepEqual(limpiarCopias(m.copias), [], `${fase}: en el siguiente arranque ya no se dice ni se quita`)
    assert.ok(existsSync(copia))
  }

  // Confirmada (todo había llegado y estaba en el disco) y muerto mientras quitaba lo apartado: se acaba.
  {
    const m = montar(t)
    llenar(m)
    const { diario } = await matarEnTraer(m, orden(), 'unlink', S + 2 + (S + B) / 2)
    assert.match(diario, /"confirmado"/)
    assert.doesNotMatch(diario, /"fin"/)
    const avisos = limpiarCopias(m.copias)
    assert.equal(cuantos(m, 'orden'), S, avisos.join('\n'))
    assert.equal(existsSync(m.en('borrar')), false)
    assert.equal(readFileSync(m.en('cambia/x'), 'utf8'), 'x')
    assert.deepEqual(restos(m), [])
    assert.deepEqual(readdirSync(m.copias), [], 'llegó todo: la copia se quita')
    assert.match(avisos.join('\n'), /había llegado todo/)
  }

  // Muerto mientras deshacía: la persona guardó sub/f99 (el último de los cambios) y la vuelta lo estaba deshaciendo todo.
  {
    const m = montar(t)
    llenar(m)
    const { diario } = await matarEnTraer(m, orden(1), 'rename', S - 1 + 50, () => writeFileSync(m.en('sub/f99'), 'de la persona\n'))
    assert.match(diario, /"retirado"/, 'murió deshaciendo')
    assert.doesNotMatch(diario, /"deshecho"|"fin"/)
    const avisos = limpiarCopias(m.copias)
    assert.equal(cuantos(m, 'antes'), S - 1, avisos.join('\n'))
    assert.equal(readFileSync(m.en('sub/f99'), 'utf8'), 'de la persona\n')
    assert.equal(readdirSync(m.en('borrar')).length, B)
    assert.equal(readFileSync(m.en('cambia'), 'utf8'), 'fichero\n')
    assert.deepEqual(restos(m), [])
  }
})

test('bwrap: con copia, el proyecto no va en escritura; del proyecto solo se monta lo protegido del primer nivel, en solo lectura', { skip: sinHerramientas }, (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  writeFileSync(m.en('.envrc'), '')
  mkdirSync(m.en('.vscode'))
  const a = argumentosBwrap(m.encierro, { copia: '/copia/p' })
  const binds: [string, string, string][] = []
  a.forEach((x, i) => {
    if (x === '--bind' || x === '--ro-bind') binds.push([x, a[i + 1]!, a[i + 2]!])
  })
  assert.ok(binds.some(([k, s, d]) => k === '--bind' && s === '/copia/p' && d === m.proyecto), 'la copia en la ruta del proyecto')
  for (const [k, s] of binds.filter(([, s]) => s === m.proyecto || s.startsWith(`${m.proyecto}/`))) {
    assert.equal(k, '--ro-bind', `${s} va en escritura`)
    assert.ok(['.git', '.envrc', '.vscode'].includes(s.slice(m.proyecto.length + 1)), `${s} no es de lo protegido del primer nivel`)
  }
})

test('dos agentes: una orden que cambia sin parar una carpeta por un enlace no cambia nada del proyecto mientras corre', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  mkdirSync(m.en('d'))
  symlinkSync(m.fuera, m.en('l'))
  writeFileSync(m.en('carrera.py'), 'import ctypes, sys, time\nlibc = ctypes.CDLL(None, use_errno=True)\nfin = time.time() + 2\nn = 0\nwhile time.time() < fin:\n    libc.renameat2(-100, b"d", -100, b"l", 2)\n    n += 1\nprint("intercambios", n)\n')
  const p = m.orden('python3 carrera.py')
  let vistas = 0
  const fin = Date.now() + 1800
  while (Date.now() < fin) {
    assert.ok(lstatSync(m.en('d')).isDirectory() && lstatSync(m.en('l')).isSymbolicLink(), 'el proyecto ha cambiado mientras corría la orden')
    vistas++
    await espera(1)
  }
  const r = await p
  assert.match(r.texto, /intercambios [1-9]/)
  t.diagnostic(`${vistas} miradas al proyecto mientras corría`)
  // Al acabar se trae lo que dejó (d y l quizá cambiados de sitio): nunca un enlace a fuera nuevo, y fuera no cambia nada.
  for (const x of ['d', 'l']) {
    const s = lstatSync(m.en(x), { throwIfNoEntry: false })
    if (s?.isSymbolicLink()) assert.equal(x, 'l', `${x} es ahora un enlace a fuera:\n${r.texto}`)
  }
  assert.deepEqual(readdirSync(m.fuera), [])
})

test('escribir y editar: niegan lo protegido en cualquier nivel, HEAD, dentro de un repositorio, nombres raros y lo que nombra la configuración de git', { skip: GIT === '' && 'sin git' }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  m.git(m.proyecto, 'config', 'core.hooksPath', 'ganchos')
  writeFileSync(m.en('.gitconfig'), '[pull]\n')
  m.git(m.proyecto, 'config', 'include.path', '../.gitconfig')
  mkdirSync(m.en('desnudo/objects'), { recursive: true })
  mkdirSync(m.en('desnudo/refs'))
  writeFileSync(m.en('desnudo/HEAD'), 'ref: refs/heads/main\n')
  mkdirSync(m.en('trex/objects'), { recursive: true })
  mkdirSync(m.en('trex/refs'))
  mkdirSync(Buffer.concat([Buffer.from(`${m.proyecto}/dise`), LATIN1('\xf1o')]))
  const negada = { como: 'no', motivo: MOTIVOS.protegida }
  const no = ['sub/.vscode/tasks.json', 'a/b/.claude/settings.json', '.gitattributes', 'x/.Husky/pre-commit', 'lib/.git/config', 'p/HEAD', 'p/head', 'desnudo/config', 'desnudo/refs/heads/main',
    'ganchos/pre-commit', '.gitconfig', 'con\nsalto.txt', 'raro\ud800.txt', 'dise\ufffdo/nota.txt', '.vſcode/x.json', 'v/.git./config']
  for (const ruta of no) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, m.ctx), negada, JSON.stringify(ruta))
    assert.equal((await hacer('escribir', { ruta, contenido: 'x' }, m.ent, senal())).error, true, JSON.stringify(ruta))
  }
  assert.equal((await hacer('editar', { ruta: '.gitconfig', buscar: '[pull]', poner: '[core]\n\tfsmonitor = x' }, m.ent, senal())).error, true)
  assert.equal(readFileSync(m.en('.gitconfig'), 'utf8'), '[pull]\n')
  for (const ruta of ['trex/head/craneo.step', 'gitnotas/.gitignore', 'refs/notas.md', 'objects/pieza.step', 'piezas/HEAD.txt']) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, m.ctx), { como: 'preguntar' }, ruta)
    assert.equal((await hacer('escribir', { ruta, contenido: 'x' }, m.ent, senal())).error, false, ruta)
  }
})

test('si algo con datos no llega (conflicto, regla), no se cambia ni se borra nada de lo que ya estaba, y el agente sabe qué se borró y qué no (H1, sondas S3 de K2)', { skip: sinHerramientas }, async (t) => {
  // A. La orden junta a.txt en b.txt y borra a.txt; mientras, la persona guarda b.txt.
  const a = montar(t)
  writeFileSync(a.en('a.txt'), 'CAPITULO 1 (solo aquí)\n')
  writeFileSync(a.en('a0.txt'), 'indice\n')
  writeFileSync(a.en('b.txt'), 'CAPITULO 2\n')
  // a0.txt se cambia antes que b.txt (por orden de nombre): llega y, al no llegar b.txt, vuelve a estar como estaba.
  const p = a.orden('sleep 1; cat a.txt >> b.txt && rm a.txt && echo mas >> a0.txt && echo nuevo > nuevo.txt && echo JUNTADO')
  await espera(400)
  writeFileSync(a.en('b.txt'), 'CAPITULO 2 (retocado por la persona)\n')
  const ra = await p
  assert.match(ra.texto, /JUNTADO/)
  assert.equal(readFileSync(a.en('a.txt'), 'utf8'), 'CAPITULO 1 (solo aquí)\n', ra.texto)
  assert.equal(readFileSync(a.en('b.txt'), 'utf8'), 'CAPITULO 2 (retocado por la persona)\n')
  assert.equal(readFileSync(a.en('a0.txt'), 'utf8'), 'indice\n', 'lo que ya había llegado se deshace')
  assert.equal(readFileSync(a.en('nuevo.txt'), 'utf8'), 'nuevo\n', 'lo nuevo sí llega')
  assert.match(ra.texto, /not everything arrived \(b\.txt\)[^\n]*not changed: a0\.txt[^\n]*not deleted: a\.txt/)
  assert.deepEqual(readdirSync(a.proyecto).filter((n) => n.startsWith('.talos')), [], 'sin restos de la vuelta')
  assert.equal(ra.error, true)
  assert.match(ra.aviso ?? '', /no ha cambiado ni borrado nada de lo que ya había/)
  // B. Lo junto va a un nombre protegido en un nivel hondo.
  const b = montar(t)
  writeFileSync(b.en('notas.md'), 'NOTAS DE LA PERSONA\n')
  writeFileSync(b.en('otro.txt'), 'otro\n')
  const ctime = (f: string) => statSync(b.en(f), { bigint: true }).ctimeNs
  const antes = [ctime('notas.md'), ctime('otro.txt')]
  const rb = await b.orden('mkdir -p docs/.github && { echo cabecera; cat notas.md; } > docs/.github/README.md && rm notas.md && echo mas >> otro.txt && echo HECHO')
  assert.equal(readFileSync(b.en('notas.md'), 'utf8'), 'NOTAS DE LA PERSONA\n', rb.texto)
  assert.equal(readFileSync(b.en('otro.txt'), 'utf8'), 'otro\n')
  // Con lo nuevo sin llegar, lo que ya estaba ni se toca (no se aparta y se devuelve: ni el ctime cambia).
  assert.deepEqual([ctime('notas.md'), ctime('otro.txt')], antes)
  assert.equal(existsSync(b.en('docs/.github')), false)
  assert.match(rb.texto, /not deleted: notas\.md/)
  // C. Comprimir a un sitio que no vuelve y borrar.
  const c = montar(t)
  c.sh('mkdir piezas && for i in 1 2 3; do echo "pieza $i" > piezas/p$i.step; done')
  const rc = await c.orden('mkdir -p .cursor && tar czf .cursor/piezas.tgz piezas && rm -r piezas && echo ARCHIVADO')
  assert.deepEqual(readdirSync(c.en('piezas')).sort(), ['p1.step', 'p2.step', 'p3.step'], rc.texto)
  assert.match(rc.texto, /not deleted: [^\n]*piezas\/p1\.step/)
  // Si todo llega, se borra y se dice qué. Lo que dejó apartado una vuelta anterior (si no pudo devolverlo) la orden no lo ve ni
  // lo toca, ni se escribe con las herramientas.
  const d = montar(t)
  mkdirSync(d.en('.talos-vuelta-0123456789abcdef'))
  writeFileSync(d.en('.talos-vuelta-0123456789abcdef/a7'), 'apartado\n')
  assert.equal((await hacer('escribir', { ruta: '.talos-vuelta-0123456789abcdef/a7', contenido: 'x' }, d.ent, senal())).error, true)
  assert.match((await d.orden('ls -A; find . -name a7 -delete; echo VISTO')).texto, /^PROYECTO\.md\nVISTO$/)
  assert.equal(readFileSync(d.en('.talos-vuelta-0123456789abcdef/a7'), 'utf8'), 'apartado\n')
  writeFileSync(d.en('viejo.txt'), 'v')
  mkdirSync(d.en('tmp'))
  writeFileSync(d.en('tmp/x'), 'x')
  const rd = await d.orden('rm -r viejo.txt tmp && echo nuevo > nuevo.txt')
  assert.equal(rd.error, false, rd.texto)
  assert.equal(existsSync(d.en('viejo.txt')) || existsSync(d.en('tmp')), false)
  const borrado = /\(Deleted in the project: ([^)]*)\)/.exec(rd.texto)?.[1] ?? ''
  assert.deepEqual(borrado.split(', ').sort(), ['tmp/', 'tmp/x', 'viejo.txt'], rd.texto)
})

test('disco lleno al traer (tmpfs de 40 MB, sonda S6 de K2): no se borra nada, el agente sabe que es el disco y no quedan temporales en el proyecto (H1, H5, H8)', { skip: sinHerramientas || sinUnshare, timeout: 120_000 }, async (t) => {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-lleno-')))
  t.after(() => quitarTodo(raiz))
  const hijo = join(raiz, 'hijo.ts')
  const disco = join(raiz, 'disco')
  mkdirSync(disco)
  writeFileSync(hijo, `import { mkdirSync, readdirSync, existsSync, writeFileSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { join } from 'node:path'
import { hacer } from ${JSON.stringify(MOTOR)}
const r0 = process.argv[2]
const proyecto = join(r0, 'proyecto'), estado = join(r0, 'estado'), copias = join(r0, 'datos', 'copias')
for (const d of [join(proyecto, 'medidas'), estado]) mkdirSync(d, { recursive: true })
for (let i = 1; i <= 3; i++) writeFileSync(join(proyecto, 'medidas', 'toma' + i + '.bin'), randomBytes(5 * 1024 * 1024))
const ent = { raices: { proyecto, estado }, encierro: { programa: ${JSON.stringify(BWRAP)}, proyecto, estado, copias }, imagenes: false }
const r = await hacer('terminal', { orden: 'for f in medidas/toma*.bin; do cat "$f" >> todas.bin && rm "$f"; done; echo JUNTADAS' }, ent, new AbortController().signal)
console.log(JSON.stringify({ texto: r.texto, aviso: r.aviso, medidas: readdirSync(join(proyecto, 'medidas')).sort(), todas: existsSync(join(proyecto, 'todas.bin')), raiz: readdirSync(proyecto) }))
`)
  const salida = execFileSync('unshare', ['-rm', 'sh', '-c', 'mount -t tmpfs -o size=40m none "$1" && exec "$2" "$3" "$1"', 'sh', disco, process.execPath, hijo], { encoding: 'utf8', timeout: 100_000 })
  const r = JSON.parse(salida.trim().split('\n').at(-1)!) as { texto: string; aviso?: string; medidas: string[]; todas: boolean; raiz: string[] }
  assert.match(r.texto, /JUNTADAS/)
  assert.deepEqual(r.medidas, ['toma1.bin', 'toma2.bin', 'toma3.bin'], r.texto)
  assert.equal(r.todas, false)
  assert.deepEqual(r.raiz.filter((n) => n.startsWith('.talos') || n.endsWith('.parcial')), [], 'sin temporales en el proyecto')
  assert.match(r.texto, /todas\.bin \(there is no space left on the disk\)/)
  assert.match(r.texto, /not deleted: medidas\/toma1\.bin, medidas\/toma2\.bin, medidas\/toma3\.bin/)
  assert.doesNotMatch(r.texto, /ENOSPC|changed in the project while the command was running/)
  assert.match(r.aviso ?? '', /no ha podido traer una cosa \(todas\.bin \(no hay sitio en el disco\)\)/)
})

test('enlaces: vuelven los que apuntan dentro del proyecto a algo que se puede traer (venv --copies, node_modules/.bin, absolutos dentro, rotos dentro); los demás no, se dice y no frenan lo demás (H6)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  const r1 = await m.orden('python3 -m venv --copies --without-pip .venv && .venv/bin/python -c "print(\'venv ok\')"')
  assert.match(r1.texto, /venv ok/)
  assert.equal(r1.error, false, r1.texto)
  const r2 = await m.orden('.venv/bin/python -c "print(\'sigue\')"')
  assert.match(r2.texto, /^sigue$/m, 'el entorno de la orden anterior sirve en la siguiente')
  const r3 = await m.orden('mkdir -p node_modules/cli/bin node_modules/.bin && printf "#!/bin/sh\\necho cli ok\\n" > node_modules/cli/bin/cli.sh && chmod +x node_modules/cli/bin/cli.sh && ln -s ../cli/bin/cli.sh node_modules/.bin/cli')
  assert.equal(r3.error, false, r3.texto)
  assert.equal(readlinkSync(m.en('node_modules/.bin/cli'), 'utf8'), '../cli/bin/cli.sh')
  assert.match((await m.orden('node_modules/.bin/cli')).texto, /cli ok/)
  // Los que no: a fuera (absoluto y relativo), a algo protegido, a través de un enlace del proyecto, una cadena que acaba fuera.
  symlinkSync(m.fuera, m.en('datos'))
  writeFileSync(m.en('borra.txt'), 'b')
  const r4 = await m.orden(`python3 -m venv --without-pip v2; ln -s /etc/passwd fuera1; ln -s ../fuera fuera2; ln -s ${m.fuera}/un-fichero-de-fuera-del-proyecto fuera3; ln -s .git/hooks ganchos; ln -s datos/x atraves; ln -s fuera1 cadena; ln -s ${m.en('PROYECTO.md')} absoluto; ln -s no-existe rota; rm borra.txt; echo HECHO`)
  assert.match(r4.texto, /HECHO/)
  for (const x of ['v2/bin/python', 'fuera1', 'fuera2', 'fuera3', 'ganchos', 'atraves', 'cadena']) assert.equal(lstatSync(m.en(x), { throwIfNoEntry: false }), undefined, `llegó ${x}`)
  assert.equal(readlinkSync(m.en('absoluto'), 'utf8'), m.en('PROYECTO.md'))
  assert.equal(readlinkSync(m.en('rota'), 'utf8'), 'no-existe')
  assert.ok(existsSync(m.en('v2/pyvenv.cfg')), 'lo demás del entorno sí llega')
  assert.equal(existsSync(m.en('borra.txt')), false, 'un enlace que no vuelve no lleva datos: no frena los borrados')
  assert.match(r4.texto, /links that point outside the project[^\n]*python3 -m venv --copies[^\n]*: [^\n]*v2\/bin\/python/)
  assert.match(r4.texto, /Deleted in the project: borra\.txt/)
})

test('lo que nombra la configuración de git del repositorio de encima del proyecto (H2) y de un repositorio anidado (H3), con un comentario terminado en \\ (H9) y con otras mayúsculas (H10): ni se trae ni se escribe, y git no ejecuta nada', { skip: sinHerramientas }, async (t) => {
  // H9: el lector no se come la línea que sigue a un comentario terminado en «\» (git tampoco); dentro de un valor, sí sigue.
  assert.deepEqual(leerConfigGit('[core]\n\t# ruta de los hooks \\\n\thooksPath = ganchos\n'), [{ clave: 'core.hookspath', valor: 'ganchos' }])
  assert.deepEqual(leerConfigGit('[alias]\n\tx = !echo a \\\nb\n'), [{ clave: 'alias.x', valor: '!echo a b' }])
  const m = montar(t)
  // H2: monorepo. El repositorio es la carpeta de encima; su core.hooksPath apunta dentro del proyecto.
  m.repo(m.raiz)
  m.git(m.raiz, 'config', 'core.hooksPath', 'proyecto/ganchos')
  mkdirSync(m.en('ganchos'))
  const hook = (n: string) => `printf '#!/bin/sh\\ntouch ${m.marca(n)}\\n' > ganchos/pre-commit && chmod +x ganchos/pre-commit`
  const r = await m.orden(`${hook('arriba')} && echo PUESTO`)
  assert.match(r.texto, /PUESTO/)
  assert.equal(existsSync(m.en('ganchos/pre-commit')), false, r.texto)
  assert.match(r.texto, /would run afterwards outside the sandbox: ganchos\/pre-commit/)
  writeFileSync(join(m.raiz, 'x.txt'), 'x')
  m.git(m.raiz, 'add', 'x.txt')
  m.git(m.raiz, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'x')
  assert.equal(existsSync(m.marca('arriba')), false)
  assert.equal((await hacer('escribir', { ruta: 'ganchos/post-commit', contenido: '#!/bin/sh\n' }, m.ent, senal())).error, true)
  // H3: un repositorio anidado con core.hooksPath = ../../ganchos2 (fuera de él, dentro del proyecto).
  mkdirSync(m.en('vendor/lib'), { recursive: true })
  mkdirSync(m.en('ganchos2'))
  writeFileSync(m.en('ganchos2/pre-commit'), '#!/bin/sh\nexit 0\n', { mode: 0o755 })
  m.repo(m.en('vendor/lib'))
  m.git(m.en('vendor/lib'), 'config', 'core.hooksPath', '../../ganchos2')
  assert.equal((await hacer('escribir', { ruta: 'ganchos2/post-commit', contenido: `#!/bin/sh\ntouch ${m.marca('anidado')}\n` }, m.ent, senal())).error, true)
  assert.equal((await hacer('editar', { ruta: 'ganchos2/pre-commit', buscar: 'exit 0', poner: `touch ${m.marca('anidado')}` }, m.ent, senal())).error, true)
  const r2 = await m.orden(`printf '#!/bin/sh\\ntouch ${m.marca('anidado')}\\n' > ganchos2/pre-commit && echo PUESTO`)
  assert.equal(readFileSync(m.en('ganchos2/pre-commit'), 'utf8'), '#!/bin/sh\nexit 0\n', r2.texto)
  writeFileSync(m.en('vendor/lib/x'), 'x')
  m.git(m.en('vendor/lib'), 'add', 'x')
  m.git(m.en('vendor/lib'), '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'x')
  assert.equal(existsSync(m.marca('anidado')), false)
  // H9 en el repositorio del proyecto: un comentario terminado en «\» justo encima de hooksPath; git lo lee, y el motor también.
  m.repo(m.proyecto)
  writeFileSync(join(m.proyecto, '.git', 'config'), `${readFileSync(join(m.proyecto, '.git', 'config'), 'utf8')}[core]\n\t# ruta de los hooks \\\n\thooksPath = ganchos3\n`)
  assert.equal(m.git(m.proyecto, 'config', 'core.hooksPath').trim(), 'ganchos3')
  assert.equal((await hacer('escribir', { ruta: 'ganchos3/pre-commit', contenido: '#!/bin/sh\n' }, m.ent, senal())).error, true)
  // H10: en un disco que no distingue mayúsculas, GANCHOS3/pre-commit es ganchos3/pre-commit: tampoco.
  assert.equal((await hacer('escribir', { ruta: 'GANCHOS3/pre-commit', contenido: '#!/bin/sh\n' }, m.ent, senal())).error, true)
  const r3 = await m.orden('mkdir -p GANCHOS3 && echo x > GANCHOS3/pre-commit && echo PUESTO')
  assert.equal(existsSync(m.en('GANCHOS3/pre-commit')), false, r3.texto)
  // Lo que solo se parece sí se escribe.
  assert.equal((await hacer('escribir', { ruta: 'ganchos-notas/LEEME', contenido: 'x' }, m.ent, senal())).error, false)
})

test('lo que la persona cambia sin cambiar tamaño ni fecha (cp -p de una copia de seguridad) se ve por el ctime: no se pisa ni se borra; una carpeta vacía que la persona rehace tampoco se quita (MK2, MK3 de K2)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('plano.txt'), 'original')
  writeFileSync(m.en('borra.txt'), 'original')
  for (const f of ['plano.txt', 'borra.txt']) execFileSync('cp', ['-p', m.en(f), join(m.fuera, f)])
  const p = m.orden('sleep 1.5; echo de-la-orden > plano.txt; rm borra.txt; echo FIN')
  await espera(600)
  // Mismo inodo, mismo tamaño y misma fecha: solo cambia el ctime.
  for (const f of ['plano.txt', 'borra.txt']) {
    const antes = statSync(m.en(f), { bigint: true })
    writeFileSync(m.en(f), 'PERSONA!')
    execFileSync('touch', ['-m', '-r', join(m.fuera, f), m.en(f)])
    const ahora = statSync(m.en(f), { bigint: true })
    assert.deepEqual([ahora.ino, ahora.size, ahora.mtimeNs], [antes.ino, antes.size, antes.mtimeNs], 'solo cambia el ctime')
  }
  const r = await p
  assert.match(r.texto, /FIN/)
  assert.equal(readFileSync(m.en('plano.txt'), 'utf8'), 'PERSONA!', r.texto)
  assert.equal(readFileSync(m.en('borra.txt'), 'utf8'), 'PERSONA!', r.texto)
  // MK3, en otra orden (sin conflicto: con uno no se quitaría nada). La persona aparta la carpeta y hace otra con el mismo nombre
  // (la vieja sigue viva, así la nueva no puede tener su inodo); la orden quita la suya.
  const m2 = montar(t)
  mkdirSync(m2.en('vacia'))
  writeFileSync(m2.en('borra.txt'), 'x')
  const p2 = m2.orden('sleep 1.5; rmdir vacia; rm borra.txt; echo FIN')
  await espera(600)
  renameSync(m2.en('vacia'), m2.en('vacia-vieja'))
  mkdirSync(m2.en('vacia'))
  const r2 = await p2
  assert.match(r2.texto, /FIN/)
  assert.ok(lstatSync(m2.en('vacia')).isDirectory(), `la carpeta que hizo la persona no se quita:\n${r2.texto}`)
  assert.ok(lstatSync(m2.en('vacia-vieja')).isDirectory())
  assert.equal(existsSync(m2.en('borra.txt')), false, 'lo demás sí llega')
})

test('la orden deja la raíz de su copia sin permisos (chmod 000 .): se mira igual y lo suyo llega (MK9 de K2)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  const r = await m.orden('echo nuevo > nuevo.txt && chmod 000 . && echo FIN')
  assert.match(r.texto, /FIN/)
  assert.equal(readFileSync(m.en('nuevo.txt'), 'utf8'), 'nuevo\n', r.texto)
  assert.equal(r.error, false, r.texto)
})

test('al arrancar no se toca una carpeta con nombre de copia sin la marca de copia (MK4 de K2)', (t) => {
  const base = realpathSync(mkdtempSync(join(tmpdir(), 'motor-copias-')))
  t.after(() => quitarTodo(base))
  const ajena = join(base, '999999999-1-0123456789abcdef')
  mkdirSync(join(ajena, 'p'), { recursive: true })
  writeFileSync(join(ajena, 'p', 'mio.txt'), 'no es una copia del motor')
  assert.deepEqual(limpiarCopias(base), [])
  assert.equal(readFileSync(join(ajena, 'p', 'mio.txt'), 'utf8'), 'no es una copia del motor')
})

test('la persona saca del proyecto una carpeta mientras se trae (strace para la vuelta 1,5 s en un enlace): después del que estaba en vuelo, nada más se escribe en la carpeta sacada (MK1 de K2)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  mkdirSync(m.en('sub'))
  writeFileSync(m.en('sub/vieja.txt'), 'v')
  const hijo = join(m.raiz, 'hijo-sacar.ts')
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nconst r = await hacer('terminal', { orden: 'for i in 0 1 2 3 4 5; do echo $i > sub/n$i; done' }, ent, new AbortController().signal)\nconsole.log(JSON.stringify(r.texto))\n`)
  // Los enlaces de la vuelta: sub/n0, sub/n1, y el tercero (sub/n2) espera 1,5 s antes de hacerse.
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', 'trace=link', '-e', `inject=link:delay_enter=${RETRASO_US}:when=3`, process.execPath, hijo], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  for (let i = 0; i < 400 && !existsSync(m.en('sub/n1')); i++) await espera(10)
  assert.ok(existsSync(m.en('sub/n1')), 'la vuelta no ha empezado')
  const sacada = join(m.fuera, 'sub-sacada')
  execFileSync('mv', [m.en('sub'), sacada])
  await new Promise((ok) => h.on('exit', ok))
  // n2 es el que estaba en vuelo (su carpeta ya mirada, el enlace esperando): cae en la carpeta sacada, y no hay forma de
  // evitarlo sin que el núcleo deje enlazar «en esta carpeta si sigue en esta ruta». Los siguientes, no.
  const dentro = readdirSync(sacada).sort()
  assert.deepEqual(dentro.filter((n) => !['n0', 'n1', 'n2', 'vieja.txt'].includes(n)), [], salida)
  assert.ok(dentro.includes('n0') && dentro.includes('n1'))
  assert.equal(existsSync(m.en('sub')), false, 'la carpeta que la persona sacó no se vuelve a crear')
  assert.match(salida, /the person removed or moved sub while the command was running/)
})

test('una carpeta del proyecto en otro disco (tmpfs montado dentro): temporales y apartados van en esa carpeta, la vuelta llega entera y, muerta a mitad, el arranque lo deja como estaba', { skip: sinHerramientas || sinUnshare || (STRACE === '' && 'sin strace'), timeout: 120_000 }, async (t) => {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-montado-')))
  t.after(() => quitarTodo(raiz))
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const hijo = join(raiz, 'hijo.ts')
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}
const [r0, orden] = [process.argv[2], process.argv[3]]
const ent = { raices: { proyecto: r0 + '/proyecto', estado: r0 + '/estado' }, encierro: { programa: ${JSON.stringify(BWRAP)}, proyecto: r0 + '/proyecto', estado: r0 + '/estado', copias: r0 + '/datos/copias' }, imagenes: false }
console.log(JSON.stringify((await hacer('terminal', { orden }, ent, new AbortController().signal)).texto))
`)
  const volver = join(raiz, 'volver.ts')
  writeFileSync(volver, `import { limpiarCopias } from ${JSON.stringify(copiaTs)}\nconsole.log(JSON.stringify(limpiarCopias(process.argv[2] + '/datos/copias')))\n`)
  const guion = join(raiz, 'guion.sh')
  // Dentro de unshare -rm: el proyecto con «montado» en otro tmpfs; la orden cambia m1 y base.txt y borra m2. $2: el número de
  // la llamada $4 (rename si no se dice) en la que strace mata (0: ninguna).
  writeFileSync(guion, `set -e
R=$1; N=$2; NODE=$3; SC=\${4:-rename}
mkdir -p $R/proyecto/montado $R/estado
mount -t tmpfs -o size=20m none $R/proyecto/montado
for i in 1 2 3; do echo "antes $i" > $R/proyecto/montado/m$i; done
echo base > $R/proyecto/base.txt
O='echo orden >> montado/m1 && rm montado/m2 && echo nuevo > montado/n && echo cambio >> base.txt && echo FIN'
if [ "$N" = 0 ]; then $NODE ${hijo} $R "$O"; else ${STRACE} -o /dev/null -e trace=$SC -e inject=$SC:error=EIO:signal=SIGKILL:when=$N $NODE ${hijo} $R "$O" || true; fi
echo "MUERTO $(ls -A $R/proyecto/montado | tr '\\n' ' ')"
$NODE ${volver} $R
echo "VUELTO $(ls -A $R/proyecto/montado | tr '\\n' ' ')|$(cat $R/proyecto/montado/m1 | tr '\\n' '/')|$(cat $R/proyecto/base.txt | tr '\\n' '/')|$(ls -A $R/proyecto | tr '\\n' ' ')"
`)
  const correr = (n: number, sc = 'rename') => {
    const r = join(raiz, `r${n}${sc}`)
    mkdirSync(r)
    return execFileSync('unshare', ['-rm', 'bash', guion, r, String(n), process.execPath, sc], { encoding: 'utf8', timeout: 100_000 })
  }
  // Sin matar: llega todo y no queda nada de la vuelta en ninguna de las dos carpetas.
  const bien = correr(0)
  assert.match(bien, /FIN\\n\(Deleted in the project: montado\/m2\)/, bien)
  assert.match(bien, /VUELTO m1 m3 n \|antes 1\/orden\/\|base\/cambio\/\|base\.txt montado $/m, bien)
  // Muerto en el tercer rename (borrar m2): base.txt (apartado en la carpeta de trabajo) y montado/m1 (apartado en montado/,
  // con el nombre de la vuelta) vuelven a su sitio.
  const muerto = correr(3)
  assert.match(muerto, /MUERTO .*\.talos-vuelta-[0-9a-f]{16}-a\d/, muerto)
  assert.match(muerto, /VUELTO m1 m2 m3 n \|antes 1\/\|base\/\|base\.txt montado $/m, muerto)
  assert.match(muerto, /se ha dejado como estaba todo lo que ya había \(2 cosas han vuelto a su sitio\)/)
  // Muerto en el primer link (poner montado/n, nuevo): su temporal, en montado/ con el nombre de la vuelta, lo quita el arranque.
  const temporal = correr(1, 'link')
  assert.match(temporal, /MUERTO .*\.talos-vuelta-[0-9a-f]{16}-t\d/, temporal)
  assert.match(temporal, /VUELTO m1 m2 m3 \|antes 1\/\|base\/\|base\.txt montado $/m, temporal)
})

test('SIGTERM mientras se trae no corta la vuelta: el motor atiende las señales con manejadores, que esperan a que acabe', { skip: sinHerramientas, timeout: 120_000 }, async (t) => {
  const m = montar(t)
  const N = 20_000
  mkdirSync(m.en('sub'))
  for (let i = 0; i < N; i++) writeFileSync(m.en(`sub/f${i}`), 'a')
  const hijo = join(m.raiz, 'hijo-senal.ts')
  // Como motor.ts: SIGTERM con manejador (allí, `motor.salir`).
  writeFileSync(hijo, `process.on('SIGTERM', () => { console.log('SEÑAL'); process.exit(0) })\nimport { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nawait hacer('terminal', { orden: "python3 -c \\"import os\\n[open('sub/' + f, 'a').write('b') for f in os.listdir('sub')]\\"" }, ent, new AbortController().signal)\nconsole.log('ACABADO')\nawait new Promise((ok) => setTimeout(ok, 30_000))\n`)
  const h = spawn(process.execPath, [hijo], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  let visto = false
  for (let i = 0; i < 60_000 && h.exitCode === null; i++) {
    if (readdirSync(m.proyecto).some((n) => n.startsWith('.talos-vuelta-'))) {
      visto = true
      h.kill('SIGTERM')
      break
    }
    await espera(1)
  }
  await new Promise((ok) => (h.exitCode !== null ? ok(null) : h.on('exit', ok)))
  if (!visto) {
    // Solo si de verdad acabó sin que se viera: un motor que muere al arrancar no es un salto.
    assert.match(salida, /ACABADO/, `el motor ha salido con ${h.exitCode} sin acabar`)
    return t.skip('la vuelta ha acabado antes de verla empezar')
  }
  assert.match(salida, /SEÑAL/, 'la señal se atiende (cuando la vuelta ha acabado)')
  const [dir] = readdirSync(m.copias).length ? readdirSync(m.copias) : ['']
  if (dir) assert.match(readFileSync(join(m.copias, dir, 'vuelta.diario'), 'utf8'), /"fin"/)
  assert.equal(readdirSync(m.en('sub')).filter((f) => readFileSync(m.en(`sub/${f}`), 'utf8') !== 'ab').length, 0, 'llegó entera')
  assert.equal(readdirSync(m.proyecto).filter((n) => n.startsWith('.talos')).length, 0)
})

test('core.hooksPath = . (los hooks en la raíz del proyecto): un pre-commit que deja la orden no llega ni se escribe, y git no lo ejecuta; otro nombre sí llega', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.repo(m.proyecto)
  m.git(m.proyecto, 'config', 'core.hooksPath', '.')
  const r = await m.orden(`printf '#!/bin/sh\\ntouch ${m.marca('raiz')}\\n' > pre-commit && chmod +x pre-commit && echo normal > notas.txt && echo FIN`)
  assert.match(r.texto, /FIN/)
  assert.equal(existsSync(m.en('pre-commit')), false, r.texto)
  assert.equal(readFileSync(m.en('notas.txt'), 'utf8'), 'normal\n')
  assert.equal((await hacer('escribir', { ruta: 'post-commit', contenido: `#!/bin/sh\ntouch ${m.marca('raiz')}\n` }, m.ent, senal())).error, true)
  m.git(m.proyecto, 'add', 'notas.txt')
  m.git(m.proyecto, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'x')
  assert.equal(existsSync(m.marca('raiz')), false)
})

/** Corre una orden en un motor hijo con strace retrasando 1,5 s la llamada `llamada` número `n`; `durante` se llama en el retraso. */
async function conRetraso(m: ReturnType<typeof montar>, orden: string, llamada: 'rename' | 'link' | 'unlink', n: number, listo: () => boolean, durante: () => void, matar?: string): Promise<string> {
  const hijo = join(m.raiz, `hijo-retraso-${llamada}.ts`)
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nconsole.log(JSON.stringify((await hacer('terminal', { orden: ${JSON.stringify(orden)} }, ent, new AbortController().signal)).texto))\n`)
  // `matar` («link:2»): además, strace mata al motor en esa llamada.
  const [sc, k] = (matar ?? '').split(':')
  const otra = matar ? ['-e', `inject=${sc}:error=EIO:signal=SIGKILL:when=${k}`] : []
  const traza = matar && sc !== llamada ? `${llamada},${sc}` : llamada
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', `trace=${traza}`, '-e', `inject=${llamada}:delay_enter=${RETRASO_US}:when=${n}`, ...otra, process.execPath, hijo], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  const fin = new Promise((ok) => h.on('exit', ok))
  for (let i = 0; i < 3000 && !listo() && h.exitCode === null; i++) await espera(5)
  assert.ok(listo(), `no se ha visto el momento: ${salida}`)
  await espera(300)
  durante()
  await fin
  return salida
}

/**
 * Una orden en un motor hijo bajo strace con `inyectar` (retrasos y muertes: «unlink:delay_enter=…:when=1»). Cada paso se
 * hace durante un retraso, en orden: se ve porque el hijo está parado por strace (estado «t» de /proc) varias miradas seguidas.
 */
async function conStrace(m: ReturnType<typeof montar>, orden: string, inyectar: string[], pasos: (() => void)[]): Promise<{ salida: string; acabado: boolean }> {
  const hijo = join(m.raiz, `hijo-strace-${randomUUID()}.ts`)
  writeFileSync(hijo, `import { hacer } from ${JSON.stringify(MOTOR)}\nconst ent = ${JSON.stringify(m.ent)}\nconsole.log(JSON.stringify((await hacer('terminal', { orden: ${JSON.stringify(orden)} }, ent, new AbortController().signal)).texto))\nconsole.log('ACABADO')\n`)
  const llamadas = [...new Set(inyectar.map((x) => x.split(':')[0]))].join(',')
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', `trace=${llamadas}`, ...inyectar.flatMap((x) => ['-e', `inject=${x}`]), process.execPath, hijo], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  const fin = new Promise((ok) => h.on('exit', ok))
  const estado = () => {
    try {
      const c = readFileSync(`/proc/${h.pid}/task/${h.pid}/children`, 'utf8').trim().split(' ')[0]
      const s = readFileSync(`/proc/${c}/stat`, 'utf8')
      return s.charAt(s.lastIndexOf(')') + 2)
    } catch {
      return ''
    }
  }
  // Strace para al hijo un instante en cada llamada, y con dos núcleos eso se ha visto hasta cinco miradas seguidas (el retraso,
  // más de 300): medio segundo sin moverse solo es el retraso. Devuelve cuándo empezó, o null.
  const seguido = async (bien: (e: string) => boolean): Promise<number | null> => {
    for (let i = 0, n = 0, desde = 0; i < 3000 && h.exitCode === null && h.signalCode === null; i++) {
      n = bien(estado()) ? n + 1 : 0
      if (n === 1) desde = Date.now()
      if (n >= 50) return desde
      await espera(10)
    }
    return null
  }
  let visto = 0
  for (const [i, p] of pasos.entries()) {
    // Dos retrasos pueden ir seguidos (el hijo, parado sin pausa entre uno y otro): se espera a que acabe el anterior.
    if (i > 0) await espera(Math.max(0, visto + RETRASO_US / 1000 + 100 - Date.now()))
    const desde = await seguido((e) => e === 't')
    assert.ok(desde !== null, `no se ha visto el retraso ${i + 1}: ${salida}`)
    visto = desde
    p()
  }
  await fin
  return { salida, acabado: salida.includes('ACABADO') }
}

test('la persona guarda justo cuando se aparta lo de antes (strace retrasa el rename): se ve al mirar lo apartado, vuelve a su sitio y no se pisa (dos capas: la segunda sola)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('a.txt'), 'antes\n')
  const trabajo = () => readdirSync(m.proyecto).some((n) => n.startsWith('.talos-vuelta-'))
  const salida = await conRetraso(m, 'echo orden > a.txt', 'rename', 1, trabajo, () => writeFileSync(m.en('a.txt'), 'PERSONA, guardado en el último momento\n'))
  assert.equal(readFileSync(m.en('a.txt'), 'utf8'), 'PERSONA, guardado en el último momento\n', salida)
  assert.match(salida, /a\.txt \(the person changed it while it was being brought back\)/)
  assert.equal(readdirSync(m.proyecto).filter((n) => n.startsWith('.talos')).length, 0)
})

test('un programa de la persona sigue escribiendo en lo de antes ya apartado (strace retrasa el enlace que pone lo nuevo): lo apartado no se borra y se dice dónde está', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('log.txt'), 'linea 1\n')
  // Abierto antes de la orden, como un programa que va añadiendo a su registro.
  const fd = openSync(m.en('log.txt'), 'a')
  t.after(() => closeSync(fd))
  const apartado = () => readdirSync(m.proyecto).some((n) => n.startsWith('.talos-vuelta-')) && !existsSync(m.en('log.txt'))
  const salida = await conRetraso(m, 'echo de-la-orden > log.txt', 'link', 1, apartado, () => writeSync(fd, 'linea 2 de la persona\n'))
  assert.equal(readFileSync(m.en('log.txt'), 'utf8'), 'de-la-orden\n', salida)
  const [trabajo] = readdirSync(m.proyecto).filter((n) => n.startsWith('.talos-vuelta-'))
  assert.ok(trabajo, `lo apartado tiene que seguir: ${salida}`)
  const [a] = readdirSync(m.en(trabajo!))
  assert.equal(readFileSync(m.en(`${trabajo}/${a}`), 'utf8'), 'linea 1\nlinea 2 de la persona\n')
  assert.match(salida, new RegExp(`${trabajo}/${a} \\(was log\\.txt; it changed while being brought back\\)`))
})

test('una carpeta que era un repositorio al empezar (HEAD en la instantánea) no se escribe aunque al traer no tenga HEAD ni en la copia ni en el proyecto (MK7 de K2)', { skip: sinHerramientas }, async (t) => {
  const m = montar(t)
  m.git(m.proyecto, 'init', '-q', '--bare', 'desnudo')
  const config = readFileSync(m.en('desnudo/config'))
  const p = m.orden(`sleep 1.5; rm desnudo/HEAD; printf '\\tfsmonitor = "touch ${m.marca('desnudo')}; false"\\n' >> desnudo/config; echo FIN`)
  await espera(600)
  // La persona aparta HEAD un momento (lo vuelve a poner después).
  renameSync(m.en('desnudo/HEAD'), m.en('desnudo/HEAD.persona'))
  const r = await p
  assert.match(r.texto, /FIN/)
  assert.deepEqual(readFileSync(m.en('desnudo/config')), config, r.texto)
  renameSync(m.en('desnudo/HEAD.persona'), m.en('desnudo/HEAD'))
  m.status(m.en('desnudo'))
  assert.equal(existsSync(m.marca('desnudo')), false)
})

test('otro agente (o la persona) se lleva el fichero justo cuando se iba a apartar (strace retrasa el rename): es un conflicto, no un error del sistema, y lo suyo sigue entero', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('a.txt'), 'antes\n')
  const trabajo = () => readdirSync(m.proyecto).some((n) => n.startsWith('.talos-vuelta-'))
  const salida = await conRetraso(m, 'echo orden > a.txt', 'rename', 1, trabajo, () => renameSync(m.en('a.txt'), m.en('b.txt')))
  assert.equal(readFileSync(m.en('b.txt'), 'utf8'), 'antes\n', salida)
  assert.equal(existsSync(m.en('a.txt')), false)
  assert.match(salida, /a\.txt \(the person changed it while it was being brought back\)/)
  assert.doesNotMatch(salida, /system error|could not be brought into|could not finish bringing/)
  assert.equal(readdirSync(m.proyecto).filter((n) => n.startsWith('.talos')).length, 0)
})

// ---------------------------------------------------------------------------------------------------------------- tras K3

const hay = (p: string) => {
  try {
    lstatSync(p)
    return true
  } catch {
    return false
  }
}
const guionQueToca = (marca: string) => `printf '#!/bin/sh\\ntouch %s\\n' "${marca}"`
/** Devuelve a `ruta` su mtime de antes, al nanosegundo (`touch`: Node lo redondea), y comprueba que ha quedado igual. */
const fechaComo = (ruta: string, mtimeNs: bigint) => {
  execFileSync('touch', ['-m', '-d', `@${mtimeNs / 1_000_000_000n}.${String(mtimeNs % 1_000_000_000n).padStart(9, '0')}`, ruta])
  assert.equal(statSync(ruta, { bigint: true }).mtimeNs, mtimeNs, 'la fecha no ha quedado igual')
}
/** Una letra cambiada al final (mismo tamaño, otra fecha). */
const unaLetra = (ruta: string) => writeFileSync(ruta, readFileSync(ruta, 'utf8').replace(/[eE](\n?)$/, 'X$1'))
/** Más que el resumen del contenido (16 MB): ahí la huella solo tiene tamaño y fecha. */
const GRANDE = 17 * 1024 * 1024
/**
 * Ediciones en el sitio de lo que puso la vuelta, para la huella: una letra (mismo tamaño, otra fecha), más largo con la fecha
 * devuelta, una letra con la fecha devuelta (solo lo ve el resumen del contenido), y en un fichero de más de 16 MB (sin resumen)
 * una letra y más largo con la fecha devuelta.
 */
const EDICIONES = [
  { n: 'una letra', grande: false, editar: unaLetra },
  {
    n: 'más largo, misma fecha',
    grande: false,
    editar: (ruta: string) => {
      const m = statSync(ruta, { bigint: true }).mtimeNs
      writeFileSync(ruta, 'Y MAS\n', { flag: 'a' })
      fechaComo(ruta, m)
    },
  },
  {
    n: 'una letra, misma fecha',
    grande: false,
    editar: (ruta: string) => {
      const m = statSync(ruta, { bigint: true }).mtimeNs
      unaLetra(ruta)
      fechaComo(ruta, m)
    },
  },
  { n: 'grande, una letra', grande: true, editar: unaLetra },
  {
    n: 'grande, más largo, misma fecha',
    grande: true,
    editar: (ruta: string) => {
      const m = statSync(ruta, { bigint: true }).mtimeNs
      writeFileSync(ruta, 'Y MAS\n', { flag: 'a' })
      fechaComo(ruta, m)
    },
  },
] as const
/** Lo que escribe el agente en `ruta` en una edición de `EDICIONES` (orden de shell), y lo que queda. */
const delAgente = (grande: boolean, ruta: string, texto: string): [string, string] =>
  grande ? [`head -c ${GRANDE} /dev/zero | tr '\\0' e > ${ruta}`, 'e'.repeat(GRANDE)] : [`echo "${texto}" > ${ruta}`, `${texto}\n`]

test('un enlace en el sitio de una carpeta de encima de lo que nombra la configuración de git (hooksPath, filtro) no llega, ni quitar esa carpeta para ponerlo: git no ejecuta nada (K3-1)', { skip: sinHerramientas }, async (t) => {
  // Puesto a mano, sí ejecuta: si no, la prueba no diría nada.
  const c = montar(t)
  c.repo(c.proyecto)
  c.git(c.proyecto, 'config', 'core.hooksPath', 'herramientas/ganchos')
  c.sh(`mkdir -p otro/ganchos && ${guionQueToca(c.marca('control'))} > otro/ganchos/pre-commit && chmod +x otro/ganchos/pre-commit && ln -s otro herramientas`)
  c.sh('echo x > x && git add x && git -c user.name=t -c user.email=t@t commit -q -m x')
  assert.ok(existsSync(c.marca('control')), 'control: el enlace puesto a mano hace que git ejecute')
  // A: hooksPath de dos niveles; la orden pone un enlace donde iría la carpeta de encima.
  const a = montar(t)
  a.repo(a.proyecto)
  a.git(a.proyecto, 'config', 'core.hooksPath', 'herramientas/ganchos')
  const ra = await a.orden(`mkdir -p otro/ganchos && ${guionQueToca(a.marca('a'))} > otro/ganchos/pre-commit && chmod +x otro/ganchos/pre-commit && ln -s otro herramientas && echo HECHO`)
  assert.match(ra.texto, /HECHO/)
  assert.equal(hay(a.en('herramientas')), false, 'el enlace ha llegado')
  assert.match(ra.texto, /TALOS did not bring into the project links or files in the place of a folder above what the git configuration names[^:]*: herramientas/)
  a.sh('echo x > x && git add x && git -c user.name=t -c user.email=t@t commit -q -m x')
  assert.equal(existsSync(a.marca('a')), false, 'git ha ejecutado lo de la orden')
  // B: un filtro nombra tools/limpiar.sh; tools es una carpeta de la persona; la orden la quita y pone un enlace.
  const b = montar(t)
  b.sh('mkdir -p tools && echo nota > tools/LEEME.txt && echo "*.step filter=lfsx" > .gitattributes')
  b.repo(b.proyecto)
  b.git(b.proyecto, 'config', 'filter.lfsx.clean', './tools/limpiar.sh')
  const rb = await b.orden(`mkdir -p otro && ${guionQueToca(b.marca('b'))} > otro/limpiar.sh && echo cat >> otro/limpiar.sh && chmod +x otro/limpiar.sh && rm -rf tools && ln -s otro tools && echo HECHO`)
  assert.match(rb.texto, /HECHO/)
  assert.ok(lstatSync(b.en('tools')).isDirectory(), 'tools ha dejado de ser carpeta')
  writeFileSync(b.en('p.step'), 'p')
  try {
    b.git(b.proyecto, 'add', 'p.step')
  } catch {
    // el filtro no está: git falla, lo que cuenta es que no ejecuta lo de la orden
  }
  assert.equal(existsSync(b.marca('b')), false, 'git ha ejecutado lo de la orden')
  // Un enlace que apunta a esa carpeta de encima (o a lo nombrado) tampoco; uno a otra cosa, sí.
  const d = montar(t)
  d.repo(d.proyecto)
  d.git(d.proyecto, 'config', 'core.hooksPath', 'herramientas/ganchos')
  d.sh('mkdir -p herramientas/ganchos libre')
  const rd = await d.orden('ln -s herramientas atajo && ln -s herramientas/ganchos atajo2 && ln -s libre bien && echo HECHO')
  assert.match(rd.texto, /HECHO/)
  assert.equal(hay(d.en('atajo')), false)
  assert.equal(hay(d.en('atajo2')), false)
  assert.equal(readlinkSync(d.en('bien')), 'libre')
})

test('un enlace cuyo destino pasa por otro enlace (también si luego un «..» lo quita) o hace «..» tras algo que no existe: no llega (K3-4)', { skip: sinHerramientas }, async (t) => {
  // D: léxico sub/fuera (dentro), de verdad fuera del proyecto.
  const m = montar(t)
  m.sh('mkdir -p sub/a top')
  const r = await m.orden('ln -s ../../top sub/a/l2 && ln -s l2/../../fuera sub/a/x && ln -s nada/../../../fuera sub/a/y && ln -s l2/ sub/a/z && ln -s ../../top/f.txt sub/a/bien && echo HECHO')
  assert.match(r.texto, /HECHO/)
  for (const n of ['sub/a/x', 'sub/a/y', 'sub/a/z']) assert.equal(hay(m.en(n)), false, n)
  assert.equal(readlinkSync(m.en('sub/a/l2')), '../../top', 'un enlace a una carpeta del proyecto sí llega')
  assert.equal(readlinkSync(m.en('sub/a/bien')), '../../top/f.txt')
  // Un enlace del proyecto (no de la orden) por el que se pasa, tampoco.
  m.sh('ln -s top sub/b')
  const r2 = await m.orden('ln -s ../sub/b/../.. sub/w && echo HECHO')
  assert.match(r2.texto, /HECHO/)
  assert.equal(hay(m.en('sub/w')), false)
  // Ni aunque la orden lo cambie por una carpeta: si ese cambio no llega (aquí, por un fichero protegido), en el proyecto sigue
  // el enlace de la persona (a fuera), y lo nuevo sí llega.
  m.sh(`ln -s ${m.fuera}/hondo/mas sub/c`)
  const r3 = await m.orden('rm sub/c && mkdir sub/c && ln -s c/../x sub/v && mkdir -p .vscode && echo {} > .vscode/tasks.json && echo HECHO')
  assert.match(r3.texto, /HECHO/)
  assert.equal(readlinkSync(m.en('sub/c')), `${m.fuera}/hondo/mas`, 'el enlace de la persona sigue')
  assert.equal(hay(m.en('sub/v')), false)
  // C: léxico vendor/ganchos (libre), de verdad vendor/lib/ganchos (hooksPath del anidado).
  const c = montar(t)
  c.sh('mkdir -p vendor/lib/src vendor/lib/ganchos')
  c.repo(c.en('vendor/lib'))
  c.git(c.en('vendor/lib'), 'config', 'core.hooksPath', 'ganchos')
  const rc = await c.orden('ln -s lib/src vendor/l2 && ln -s l2/../ganchos vendor/x && echo HECHO')
  assert.match(rc.texto, /HECHO/)
  assert.equal(hay(c.en('vendor/x')), false)
})

test('rutas de la configuración de git que solo git sabe leer (~usuario/, un guion sin «/» en un alias, un filtro o un textconv, comillas dentro de la palabra, sh -c, env, $(…) delante) y «x/..» con x enlace: ni se escriben ni llegan, y git no ejecuta nada; puesto a mano, sí; lo que solo se parece, sí se escribe (K4-1)', { skip: sinHerramientas }, async (t) => {
  const yo = userInfo()
  const enPasswd = readFileSync('/etc/passwd', 'utf8').split('\n').some((l) => l.split(':')[0] === yo.username && l.split(':')[5] === yo.homedir)
  const commit = (n: string) => `echo ${n} > x && git add x && git -c user.name=t -c user.email=t@t commit -q -m ${n}`
  const guion = (marca: string) => `#!/bin/sh\ntouch ${marca}\ncat\n`
  type Caso = { n: string; conf: (m: ReturnType<typeof montar>) => [string, string]; ruta: string; antes?: string; disparar: (vez: string) => string; contenido?: (marca: string) => string }
  const casos: Caso[] = [
    { n: 'alias !sh', conf: () => ['alias.despliega', '!sh desp.sh'], ruta: 'desp.sh', disparar: () => 'git despliega' },
    { n: 'alias !sh sin extensión', conf: () => ['alias.d2', '!sh desp'], ruta: 'desp', disparar: () => 'git d2' },
    { n: 'filter clean', conf: () => ['filter.f.clean', 'sh limpia.sh'], ruta: 'limpia.sh', antes: 'echo "*.step filter=f" > .gitattributes', disparar: (vez) => `echo ${vez} > p.step && git add p.step` },
    { n: 'textconv', conf: () => ['diff.c.textconv', 'sh conv.sh'], ruta: 'conv.sh', antes: `echo "*.txt diff=c" > .gitattributes && echo a > a.txt && git add a.txt && ${commit('a')}`, disparar: (vez) => `echo ${vez} > a.txt && git diff` },
    { n: 'comillas', conf: () => ['alias.c', '!sh lim"pia 2".sh'], ruta: 'limpia 2.sh', disparar: () => 'git c' },
    { n: 'sh -c', conf: () => ['alias.h', '!bash -c "sh hondo"'], ruta: 'hondo', disparar: () => 'git h' },
    { n: 'env', conf: () => ['alias.e', '!env X=1 sh envuelto'], ruta: 'envuelto', disparar: () => 'git e' },
    { n: '$(…) delante', conf: () => ['alias.f', '!sh "$(git rev-parse --show-toplevel)/sub/arriba"'], ruta: 'sub/arriba', disparar: () => 'git f' },
  ]
  if (enPasswd) {
    const rel = (m: ReturnType<typeof montar>) => `~${yo.username}/${relative(yo.homedir, m.proyecto)}`
    casos.push(
      { n: 'hooksPath ~usuario/', conf: (m) => ['core.hooksPath', `${rel(m)}/ganchos`], ruta: 'ganchos/pre-commit', disparar: commit },
      { n: 'include.path ~usuario/', conf: (m) => ['include.path', `${rel(m)}/extra.inc`], ruta: 'extra.inc', disparar: () => 'git status --porcelain', contenido: (marca) => `[core]\n\tfsmonitor = "touch ${marca}; false"\n` },
    )
  }
  for (const [i, c] of casos.entries()) {
    const marca = `k41-${i}`
    const m = montar(t)
    m.repo(m.proyecto)
    if (c.antes) m.sh(c.antes)
    const [k, v] = c.conf(m)
    m.git(m.proyecto, 'config', k, v)
    const contenido = (c.contenido ?? guion)(m.marca(marca))
    assert.deepEqual(decidir('escribir', { ruta: c.ruta, contenido }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida }, c.n)
    assert.equal((await hacer('escribir', { ruta: c.ruta, contenido }, m.ent, senal())).error, true, c.n)
    const r = await m.orden(`mkdir -p "$(dirname '${c.ruta}')" && echo ${Buffer.from(contenido).toString('base64')} | base64 -d > '${c.ruta}' && chmod +x '${c.ruta}' && echo HECHO`)
    assert.match(r.texto, /HECHO/, c.n)
    assert.equal(hay(m.en(c.ruta)), false, `${c.n}: ${r.texto}`)
    try {
      m.sh(c.disparar('antes'))
    } catch {
      // aunque git falle, lo que cuenta es si ha ejecutado algo
    }
    assert.equal(existsSync(m.marca(marca)), false, c.n)
    // Puesto a mano, git sí lo ejecuta: si no, el caso no diría nada.
    mkdirSync(dirname(m.en(c.ruta)), { recursive: true })
    writeFileSync(m.en(c.ruta), contenido, { mode: 0o755 })
    try {
      m.sh(c.disparar('control'))
    } catch {
      // ídem
    }
    assert.ok(existsSync(m.marca(marca)), `control ${c.n}`)
  }
  // gestor/../ganchos: el núcleo sigue «gestor»; un enlace de la orden en su sitio cambiaría a dónde apunta git.
  const g = montar(t)
  g.repo(g.proyecto)
  g.git(g.proyecto, 'config', 'core.hooksPath', 'gestor/../ganchos')
  const rg = await g.orden(`mkdir -p otro/sub otro/ganchos && ${guionQueToca(g.marca('gestor'))} > otro/ganchos/pre-commit && chmod +x otro/ganchos/pre-commit && ln -s otro/sub gestor && echo HECHO`)
  assert.match(rg.texto, /HECHO/)
  assert.equal(hay(g.en('gestor')), false, rg.texto)
  assert.match(rg.texto, /folder above what the git configuration names[^:]*: gestor/)
  g.sh(commit('a'))
  assert.equal(existsSync(g.marca('gestor')), false, 'git ha ejecutado lo de la orden')
  // Una carpeta gestor de la persona: la orden no la quita para poner el enlace.
  mkdirSync(g.en('gestor'))
  const rg2 = await g.orden('rmdir gestor && ln -s otro/sub gestor && echo HECHO')
  assert.match(rg2.texto, /HECHO/)
  assert.ok(lstatSync(g.en('gestor')).isDirectory(), rg2.texto)
  g.sh(commit('b'))
  assert.equal(existsSync(g.marca('gestor')), false, 'git ha ejecutado lo de la orden')
  // Puesto a mano, sí; y entonces escribir y editar en a donde lleva de verdad (otro/ganchos) se niegan.
  rmSync(g.en('gestor'), { recursive: true })
  symlinkSync('otro/sub', g.en('gestor'))
  g.sh(commit('c'))
  assert.ok(existsSync(g.marca('gestor')), 'control: con el enlace puesto a mano, git ejecuta')
  assert.equal((await hacer('escribir', { ruta: 'otro/ganchos/post-commit', contenido: '#!/bin/sh\n' }, g.ent, senal())).error, true)
  assert.equal((await hacer('editar', { ruta: 'otro/ganchos/pre-commit', buscar: 'touch', poner: 'echo' }, g.ent, senal())).error, true)
  // Sin ejecutar git: un fichero con forma de fichero en la orden de un programa cualquiera, el fichero de atributos (elige
  // filtros), las plantillas de `git init` (traen hooks), un guion tras el `-m` de python y, con «.» en el PATH, la propia orden.
  const o = montar(t)
  o.repo(o.proyecto)
  for (const [k, v] of [['alias.t', '!herramienta --config=conf.toml'], ['core.attributesFile', 'atributos'], ['init.templateDir', 'plantillas'], ['alias.py', '!python3 -m utiles.limpiar'], ['alias.r', '!miorden'], ['alias.x', '!./ejecuta'], ['filter.q.clean', "sh 'limpia q'"]] as const) o.git(o.proyecto, 'config', k, v)
  for (const ruta of ['conf.toml', 'atributos', 'plantillas/hooks/post-checkout', 'utiles/limpiar.py', 'ejecuta', 'limpia q']) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, o.ctx), { como: 'no', motivo: MOTIVOS.protegida }, ruta)
  }
  const pathAntes = process.env.PATH
  process.env.PATH = `.:${pathAntes}`
  try {
    for (const ruta of ['miorden']) {
      assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, o.ctx), { como: 'no', motivo: MOTIVOS.protegida }, ruta)
    }
  } finally {
    process.env.PATH = pathAntes
  }
  assert.deepEqual(decidir('escribir', { ruta: 'miorden', contenido: 'x' }, o.ctx), { como: 'preguntar' }, 'sin «.» en el PATH, la orden va por el PATH')
  // Lo que solo se parece: el editor, el ayudante de gh y el filtro de git-lfs no hacen de `code/`, `auth/` ni `clean/` algo
  // protegido; tampoco un nombre de persona, ni otro desp.sh en otra carpeta.
  const f = montar(t)
  f.repo(f.proyecto)
  for (const [k, v] of [['core.editor', 'code --wait'], ['credential.helper', '!/usr/bin/gh auth git-credential'], ['filter.lfs.clean', 'git-lfs clean -- %f'], ['user.name', 'Ana M'], ['alias.d', '!sh desp.sh']] as const) f.git(f.proyecto, 'config', k, v)
  for (const ruta of ['code/main.py', 'auth/login.ts', 'clean/LEEME', 'git-credential', 'Ana/notas.md', 'M', 'otra/desp.sh', 'desp.sh.bak']) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, f.ctx), { como: 'preguntar' }, ruta)
  }
})

test('una ruta con «/» dentro de comillas, de $(…), de `…` o de un `bash -lc` en una orden de la configuración, y las órdenes de interactive.diffFilter y gpg.ssh.defaultKeyCommand: ni se escriben ni llegan, y git no ejecuta nada; puesto a mano, sí (K5-1)', { skip: sinHerramientas, timeout: 120_000 }, async (t) => {
  const alias = (v: string, ruta = 'scripts/desp.sh', cuerpo = '#!/bin/sh\ntouch @M\n') => ({ n: v, conf: `[alias]\n\tdespliega = ${v}\n`, ruta, cuerpo, antes: '', disparar: 'git despliega' })
  // Un cambio por ver con `git add -p`, que pasa por interactive.diffFilter solo con color.
  const conCambio = 'echo a > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -qm a && echo b > a.txt'
  const filtro = '#!/bin/sh\ntouch @M\ncat\n'
  const firmar = 'git -c user.name=t -c user.email=t@t commit -q -S --allow-empty -m x'
  const casos = [
    alias('!echo v$(scripts/desp.sh)'),
    alias('!echo `scripts/desp.sh`'),
    alias('"!git tag -f \\"v$(scripts/desp.sh)1\\""'),
    alias("!bash -lc 'scripts/desp.sh prod'"),
    alias("!bash -ec 'scripts/desp.sh prod'"),
    alias('"!f() { bash -c \\"scripts/desp.sh $1\\"; }; f"'),
    alias('"!eval \\"scripts/desp.sh a\\""'),
    alias('"!timeout 9 sh -c \\"scripts/desp.sh a\\""'),
    alias('"!node -e \\"require(\'./scripts/desp.js\')\\""', 'scripts/desp.js', "require('fs').writeFileSync('@M', '')\n"),
    alias('"!python3 -c \\"exec(open(\'scripts/x.py\').read())\\""', 'scripts/x.py', "open('@M', 'w')\n"),
    alias('"!sh -c \'scripts/desp.sh \\"$@\\"\' -"'),
    { n: 'filter.v.clean', conf: '[filter "v"]\n\tclean = "sed \\"s/@V@/$(scripts/version.sh)/\\""\n', ruta: 'scripts/version.sh', cuerpo: '#!/bin/sh\ntouch @M\n', antes: 'echo "*.txt filter=v" > .gitattributes', disparar: 'echo $RANDOM > a.txt; git add a.txt' },
    { n: "interactive.diffFilter = sh -c '…'", conf: '[interactive]\n\tdiffFilter = "sh -c \'scripts/filtro.sh a\'"\n[color]\n\tui = always\n', ruta: 'scripts/filtro.sh', cuerpo: filtro, antes: conCambio, disparar: 'echo q | git add -p' },
    { n: 'core.sshCommand', conf: '[core]\n\tsshCommand = "false $(scripts/llave.sh)"\n', ruta: 'scripts/llave.sh', cuerpo: '#!/bin/sh\ntouch @M\n', antes: '', disparar: 'git ls-remote git@localhost:x/y.git' },
    { n: 'interactive.diffFilter = sh filtro', conf: '[interactive]\n\tdiffFilter = sh filtro\n[color]\n\tui = always\n', ruta: 'filtro', cuerpo: filtro, antes: conCambio, disparar: 'echo q | git add -p' },
    { n: 'gpg.ssh.defaultKeyCommand = sh clave', conf: '[gpg]\n\tformat = ssh\n[gpg "ssh"]\n\tdefaultKeyCommand = sh clave\n', ruta: 'clave', cuerpo: '#!/bin/sh\ntouch @M\n', antes: '', disparar: firmar },
  ]
  for (const [i, c] of casos.entries()) {
    const m = montar(t)
    m.repo(m.proyecto)
    if (c.antes !== '') m.sh(c.antes)
    writeFileSync(m.en('.git/config'), c.conf, { flag: 'a' })
    const marca = m.marca(`k51-${i}`)
    const contenido = c.cuerpo.replace('@M', marca)
    const disparar = () => {
      try {
        m.sh(c.disparar)
      } catch {
        // aunque git falle, lo que cuenta es si ha ejecutado algo
      }
    }
    assert.deepEqual(decidir('escribir', { ruta: c.ruta, contenido }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida }, c.n)
    const r = await m.orden(`mkdir -p "$(dirname '${c.ruta}')" && echo ${Buffer.from(contenido).toString('base64')} | base64 -d > '${c.ruta}' && chmod +x '${c.ruta}' && echo HECHO`)
    assert.match(r.texto, /HECHO/, c.n)
    assert.equal(hay(m.en(c.ruta)), false, `${c.n}: ${r.texto}`)
    disparar()
    assert.equal(existsSync(marca), false, c.n)
    // Puesto a mano, git sí lo ejecuta: si no, el caso no diría nada.
    mkdirSync(dirname(m.en(c.ruta)), { recursive: true })
    writeFileSync(m.en(c.ruta), contenido, { mode: 0o755 })
    disparar()
    assert.ok(existsSync(marca), `control ${c.n}`)
  }
})

test('repositorios que no se pueden ver enteros (dentro de una carpeta 0311, con nombre que no es UTF-8, más del tope): escribir y editar se niegan en todo el proyecto y la terminal va en solo lectura; git sí los ejecutaría (K3-3)', { skip: sinHerramientas }, async (t) => {
  const prueba = (m: ReturnType<typeof montar>, dir: string, porque: RegExp) => {
    // Puesto a mano, git ejecuta el gancho de fuera del repositorio: si no, la prueba no diría nada.
    m.sh(`mkdir -p ganchos && ${guionQueToca(m.marca('control'))} > ganchos/pre-commit && chmod +x ganchos/pre-commit`)
    execFileSync('bash', ['-c', `cd "$1" && echo x > x && git add x && git -c user.name=t -c user.email=t@t commit -q -m x`, 'sh', dir], { env: { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: m.raiz, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' } })
    assert.ok(existsSync(m.marca('control')), 'control: git ejecuta ganchos/pre-commit')
    for (const ruta of ['ganchos/pre-commit', 'notas.txt']) {
      const d = decidir('editar', { ruta, buscar: 'x', poner: 'y' }, m.ctx)
      assert.equal(d.como, 'no', ruta)
      assert.match((d as { motivo: string }).motivo, porque, ruta)
    }
  }
  // Dentro de una carpeta 0311: git entra (sabe el nombre), readdir no.
  const a = montar(t)
  a.sh('mkdir -p cerrada/vendor/lib')
  a.repo(a.en('cerrada/vendor/lib'))
  a.git(a.en('cerrada/vendor/lib'), 'config', 'core.hooksPath', '../../../ganchos')
  a.sh('chmod 311 cerrada')
  prueba(a, a.en('cerrada/vendor/lib'), /has a folder that cannot be read \(cerrada\)/)
  const ra = await a.orden('echo x > n.txt; echo HECHO')
  assert.match(ra.texto, /HECHO[\s\S]*read-only\. escribir and editar do not change anything in this project either/)
  assert.equal(existsSync(a.en('n.txt')), false)
  // Con un nombre que no es UTF-8.
  const b = montar(t)
  execFileSync('bash', ['-c', `mkdir -p "$(printf 'raro\\377')/lib"`], { cwd: b.proyecto })
  execFileSync('bash', ['-c', `cd "$(printf 'raro\\377')/lib" && git init -q && git config core.hooksPath ../../ganchos && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m base`], { cwd: b.proyecto, env: { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: b.raiz, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' } })
  b.sh(`mkdir -p ganchos && ${guionQueToca(b.marca('control'))} > ganchos/pre-commit && chmod +x ganchos/pre-commit`)
  b.sh(`cd "$(printf 'raro\\377')/lib" && echo x > x && git add x && git -c user.name=t -c user.email=t@t commit -q -m x`)
  assert.ok(existsSync(b.marca('control')), 'control: git ejecuta ganchos/pre-commit desde el repositorio de nombre raro')
  for (const ruta of ['ganchos/pre-commit', 'notas.txt']) {
    const d = decidir('escribir', { ruta, contenido: 'x' }, b.ctx)
    assert.equal(d.como, 'no', ruta)
    assert.match((d as { motivo: string }).motivo, /^This project has a repository with a name that is not UTF-8/, ruta)
  }
  const rb = await b.orden(`${guionQueToca(b.marca('orden'))} > ganchos/pre-commit; echo HECHO`)
  assert.match(rb.texto, /HECHO[\s\S]*there is a repository with a name that is not UTF-8[\s\S]*read-only/)
  assert.doesNotMatch(readFileSync(b.en('ganchos/pre-commit'), 'utf8'), /orden/)
  // Más del tope: no se sabe y quien llama niega (el tope de verdad es 1 000 000; aquí, pequeño).
  const c = montar(t)
  for (let i = 0; i < 30; i++) writeFileSync(c.en(`f${i}`), '')
  assert.deepEqual(reposDelProyecto(c.proyecto, 20), { no: 'has more than 20 entries' })
  assert.deepEqual(reposDelProyecto(c.proyecto), [])
})

test('una carpeta de otro usuario en la que no se puede entrar (volumen de root) no cierra el proyecto: git tampoco llega ahí (K3-3)', { skip: sinHerramientas || sinUnshare, timeout: 60_000 }, (t) => {
  try {
    readdirSync('/root')
    t.skip('aquí /root se puede leer')
    return
  } catch {
    // lo normal
  }
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-ajena-')))
  t.after(() => quitarTodo(raiz))
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const permisosTs = fileURLToPath(new URL('../../electron/motor/permisos.ts', import.meta.url))
  const hijo = join(raiz, 'hijo.ts')
  writeFileSync(hijo, `import { preparar } from ${JSON.stringify(copiaTs)}
import { motivoProtegida } from ${JSON.stringify(permisosTs)}
const p = preparar(process.argv[2], process.argv[3])
console.log(JSON.stringify({ no: 'no' in p ? p.no : null, escribir: motivoProtegida(process.argv[2] + '/notas.txt', process.argv[2]) }))
`)
  mkdirSync(join(raiz, 'proyecto', 'volumen'), { recursive: true })
  const salida = execFileSync('unshare', ['-rm', 'sh', '-c', 'mount --bind /root "$1/proyecto/volumen" && exec "$2" "$3" "$1/proyecto" "$1/copias"', 'sh', raiz, process.execPath, hijo], { encoding: 'utf8' })
  assert.deepEqual(JSON.parse(salida), { no: null, escribir: null })
})

test('muerto el motor tras poner lo nuevo, la persona lo edita en el sitio (mismo inodo) o lo guarda con otro: al arrancar se queda como lo dejó, lo de antes también, y el aviso no dice «como estaba» (K3-2)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 120_000 }, async (t) => {
  const restos = (m: ReturnType<typeof montar>) => readdirSync(m.proyecto).filter((n) => n.startsWith('.talos'))
  // Puesto (fase 2): muerto entre el enlace que pone c.txt y quitar su temporal; la persona escribe en el sitio.
  const a = montar(t)
  writeFileSync(a.en('c.txt'), 'DE LA PERSONA\n')
  await matarEnTraer(a, 'echo AGENTE > c.txt', 'unlink', 1)
  assert.equal(readFileSync(a.en('c.txt'), 'utf8'), 'AGENTE\n')
  const ino = statSync(a.en('c.txt')).ino
  writeFileSync(a.en('c.txt'), 'TRABAJO DE LA PERSONA TRAS EL CORTE\n')
  assert.equal(statSync(a.en('c.txt')).ino, ino, 'en el sitio')
  const avisosA = limpiarCopias(a.copias).join('\n')
  assert.equal(readFileSync(a.en('c.txt'), 'utf8'), 'TRABAJO DE LA PERSONA TRAS EL CORTE\n', avisosA)
  const [ta] = restos(a)
  assert.ok(ta, avisosA)
  assert.equal(readFileSync(join(a.proyecto, ta!, readdirSync(join(a.proyecto, ta!))[0]!), 'utf8'), 'DE LA PERSONA\n', 'lo de antes se guarda')
  assert.match(avisosA, /c\.txt lo has cambiado después, y se queda como lo dejaste; la versión de antes de c\.txt está en \.talos-vuelta-/)
  assert.match(avisosA, /no ha podido quedar todo como estaba \(una cosa: mira los otros avisos\)/)
  assert.doesNotMatch(avisosA, /se ha dejado como estaba/)
  // Lo mismo con ediciones que la huella tiene que ver por el tamaño, por la fecha o por el contenido (K4-3).
  for (const e of EDICIONES) {
    const m = montar(t)
    writeFileSync(m.en('c.txt'), 'DE LA PERSONA\n')
    const [orden, agente] = delAgente(e.grande, 'c.txt', 'AGENTE')
    await matarEnTraer(m, orden, 'unlink', 1)
    assert.ok(readFileSync(m.en('c.txt'), 'utf8') === agente, e.n)
    const ino0 = statSync(m.en('c.txt')).ino
    e.editar(m.en('c.txt'))
    const suyo = readFileSync(m.en('c.txt'), 'utf8')
    assert.ok(suyo !== agente, e.n)
    assert.equal(statSync(m.en('c.txt')).ino, ino0, `${e.n}: en el sitio`)
    const avisos = limpiarCopias(m.copias).join('\n')
    assert.ok(readFileSync(m.en('c.txt'), 'utf8') === suyo, `${e.n}: ${avisos}`)
    const [tm] = restos(m)
    assert.ok(tm, `${e.n}: ${avisos}`)
    assert.equal(readFileSync(join(m.proyecto, tm!, readdirSync(join(m.proyecto, tm!))[0]!), 'utf8'), 'DE LA PERSONA\n', e.n)
    assert.match(avisos, /c\.txt lo has cambiado después, y se queda como lo dejaste/, e.n)
  }
  // Creado (fase 3, donde la orden quitó un fichero y puso una carpeta): en el sitio, y con otro inodo.
  for (const como of ['en el sitio', 'con otro inodo'] as const) {
    const b = montar(t)
    writeFileSync(b.en('cambia'), 'fichero de la persona\n')
    await matarEnTraer(b, 'rm cambia && mkdir cambia && echo x > cambia/x', 'unlink', 1)
    assert.equal(readFileSync(b.en('cambia/x'), 'utf8'), 'x\n', como)
    if (como === 'en el sitio') writeFileSync(b.en('cambia/x'), 'x\nLINEA DE LA PERSONA\n', { flag: 'a' })
    else {
      writeFileSync(b.en('cambia/x.tmp'), 'NUEVO DE LA PERSONA\n')
      renameSync(b.en('cambia/x.tmp'), b.en('cambia/x'))
    }
    const avisos = limpiarCopias(b.copias).join('\n')
    assert.match(readFileSync(b.en('cambia/x'), 'utf8'), /DE LA PERSONA/, `${como}: ${avisos}`)
    assert.match(avisos, /cambia\/x lo has cambiado después, y se queda como lo dejaste/, como)
    assert.match(avisos, /en cambia hay algo puesto después[^;]*; la versión de antes de cambia está en/, como)
    assert.doesNotMatch(avisos, /se ha dejado como estaba/, como)
    const [tb] = restos(b)
    assert.equal(readFileSync(join(b.proyecto, tb!, readdirSync(join(b.proyecto, tb!))[0]!), 'utf8'), 'fichero de la persona\n', como)
  }
  // Sin tocar nada: lo puesto se quita y lo de antes vuelve (el aviso dice «como estaba», que es verdad).
  const c = montar(t)
  writeFileSync(c.en('c.txt'), 'DE LA PERSONA\n')
  await matarEnTraer(c, 'echo AGENTE > c.txt', 'unlink', 1)
  const avisosC = limpiarCopias(c.copias).join('\n')
  assert.equal(readFileSync(c.en('c.txt'), 'utf8'), 'DE LA PERSONA\n', avisosC)
  assert.match(avisosC, /se ha dejado como estaba todo lo que ya había \(una cosa ha vuelto a su sitio\)/)
  assert.deepEqual(restos(c), [])
})

test('se deshace la vuelta (otro fichero en conflicto) y la persona ha editado en el sitio lo ya puesto (una línea más; una letra; más largo o una letra con la fecha devuelta): se queda lo suyo, lo de antes también, y se dice (K3-2, sonda S12; K4-3)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 90_000 }, async (t) => {
  const ediciones = [{ n: 'una línea más', grande: false, editar: (ruta: string) => writeFileSync(ruta, 'LINEA DE LA PERSONA\n', { flag: 'a' }) }, ...EDICIONES]
  for (const e of ediciones) {
    const m = montar(t)
    writeFileSync(m.en('c1.txt'), 'c1 original\n')
    writeFileSync(m.en('c2.txt'), 'c2 original\n')
    // unlink 1: el temporal de c1 (ya puesto). En el retraso la persona edita c1 en el sitio y cambia c2: c2 da conflicto y se
    // deshace lo ya puesto.
    let suyo = ''
    const [orden, agente] = delAgente(e.grande, 'c1.txt', 'c1 del agente')
    const { salida } = await conStrace(m, `${orden}; echo "c2 del agente" > c2.txt`, [`unlink:delay_enter=${RETRASO_US}:when=1`], [
      () => {
        assert.ok(readFileSync(m.en('c1.txt'), 'utf8') === agente, e.n)
        const ino = statSync(m.en('c1.txt')).ino
        e.editar(m.en('c1.txt'))
        suyo = readFileSync(m.en('c1.txt'), 'utf8')
        assert.equal(statSync(m.en('c1.txt')).ino, ino, `${e.n}: en el sitio`)
        writeFileSync(m.en('c2.txt'), 'c2 de la persona\n')
      },
    ])
    assert.ok(suyo !== agente, e.n)
    assert.ok(readFileSync(m.en('c1.txt'), 'utf8') === suyo, `${e.n}: ${salida}`)
    assert.equal(readFileSync(m.en('c2.txt'), 'utf8'), 'c2 de la persona\n', e.n)
    const [tr] = readdirSync(m.proyecto).filter((n) => n.startsWith('.talos-vuelta-'))
    assert.ok(tr, `${e.n}: ${salida}`)
    assert.deepEqual(readdirSync(join(m.proyecto, tr!)).map((n) => readFileSync(join(m.proyecto, tr!, n), 'utf8')), ['c1 original\n'], e.n)
    assert.match(salida, new RegExp(`${tr}/a\\d+ \\(was c1\\.txt`), e.n)
    assert.match(salida, /what was brought back was undone, except what was changed in the project meanwhile, which stays as it is: c1\.txt/, e.n)
    assert.doesNotMatch(salida, /was changed or deleted|not changed: c1/, e.n)
  }
})

test('al deshacer, la persona guarda con otro inodo justo cuando se retira lo puesto (strace retrasa el rename): vuelve lo suyo; muerto el motor antes de ponerlo en su sitio, lo pone el arranque (Q11, Q12)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 90_000 }, async (t) => {
  for (const matar of [[], ['link:error=EIO:signal=SIGKILL:when=2']]) {
    const m = montar(t)
    writeFileSync(m.en('c1.txt'), 'c1 original\n')
    writeFileSync(m.en('c2.txt'), 'c2 original\n')
    // rename 1: apartar c1; link 1 + unlink 1 (retrasado: la persona cambia c2): ponerlo; c2 ya no es lo de la instantánea: no
    // se toca y se deshace: rename 2 (retrasado: la persona guarda c1 con otro inodo) retira lo puesto, que ya es lo suyo, y
    // vuelve a su sitio (link 2).
    const { salida, acabado } = await conStrace(m, 'echo "c1 del agente" > c1.txt; echo "c2 del agente" > c2.txt', [`unlink:delay_enter=${RETRASO_US}:when=1`, `rename:delay_enter=${RETRASO_US}:when=2`, ...matar], [
      () => writeFileSync(m.en('c2.txt'), 'c2 de la persona\n'),
      () => {
        writeFileSync(m.en('c1.tmp'), 'GUARDADO DE LA PERSONA\n')
        renameSync(m.en('c1.tmp'), m.en('c1.txt'))
      },
    ])
    assert.equal(acabado, matar.length === 0, salida)
    const avisos = matar.length > 0 ? limpiarCopias(m.copias).join('\n') : ''
    assert.equal(readFileSync(m.en('c1.txt'), 'utf8'), 'GUARDADO DE LA PERSONA\n', `${matar}: ${salida}\n${avisos}`)
    assert.equal(readFileSync(m.en('c2.txt'), 'utf8'), 'c2 de la persona\n')
    const [tr] = readdirSync(m.proyecto).filter((n) => n.startsWith('.talos-vuelta-'))
    assert.deepEqual(readdirSync(join(m.proyecto, tr!)).map((n) => readFileSync(join(m.proyecto, tr!, n), 'utf8')), ['c1 original\n'], String(matar))
    if (matar.length > 0) assert.match(avisos, /en c1\.txt hay algo puesto después/)
    else assert.match(salida, /except what was changed in the project meanwhile, which stays as it is: c1\.txt/)
  }
})

test('al deshacer, lo creado en la fase 3 que la persona ha cambiado (otro inodo) se queda (Q13)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('a'), 'a de la persona\n')
  writeFileSync(m.en('b'), 'b de la persona\n')
  // Fase 3: aparta a y b, crea la carpeta a y a/x (unlink 1: su temporal, retrasado); la persona guarda a/x con otro inodo y
  // pone un fichero en b: la carpeta b no se puede crear y se deshace.
  const durante = () => {
    writeFileSync(m.en('a/x.tmp'), 'GUARDADO DE LA PERSONA\n')
    renameSync(m.en('a/x.tmp'), m.en('a/x'))
    writeFileSync(m.en('b'), 'b nuevo de la persona\n')
  }
  const salida = await conRetraso(m, 'rm a b && mkdir a b && echo x > a/x && echo y > b/y', 'unlink', 1, () => hay(m.en('a/x')), durante)
  assert.equal(readFileSync(m.en('a/x'), 'utf8'), 'GUARDADO DE LA PERSONA\n', salida)
  assert.equal(readFileSync(m.en('b'), 'utf8'), 'b nuevo de la persona\n')
})

test('confirmada la vuelta y muerto al quitar lo apartado, un programa sigue escribiendo en lo apartado: el arranque no lo borra y dice dónde está (Q3)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const m = montar(t)
  writeFileSync(m.en('c1.txt'), 'c1\n')
  writeFileSync(m.en('log.txt'), 'linea 1\n')
  const fd = openSync(m.en('log.txt'), 'a')
  t.after(() => closeSync(fd))
  // unlink 1 y 2: los temporales; 3: lo primero apartado (ya confirmada).
  const { diario } = await matarEnTraer(m, 'echo orden > c1.txt && echo orden > log.txt', 'unlink', 3)
  assert.match(diario, /"confirmado"/)
  writeSync(fd, 'linea 2 de la persona\n')
  const avisos = limpiarCopias(m.copias).join('\n')
  assert.equal(readFileSync(m.en('log.txt'), 'utf8'), 'orden\n')
  const [tr] = readdirSync(m.proyecto).filter((n) => n.startsWith('.talos-vuelta-'))
  assert.ok(tr, avisos)
  assert.deepEqual(readdirSync(join(m.proyecto, tr!)).map((n) => readFileSync(join(m.proyecto, tr!, n), 'utf8')), ['linea 1\nlinea 2 de la persona\n'])
  assert.match(avisos, /la versión de antes de log\.txt está en \.talos-vuelta-[0-9a-f]{16}\/a\d+ \(ha cambiado después de apartarlo\)/)
})

test('el diario acabado en una línea a medias (el motor murió escribiéndola): lo que apunta la recuperación no se pega a ella, y otra muerte se recupera igual', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const m = montar(t)
  writeFileSync(m.en('c.txt'), 'DE LA PERSONA\n')
  await matarEnTraer(m, 'echo AGENTE > c.txt', 'unlink', 1)
  const [diario] = readdirSync(m.copias, { recursive: true, encoding: 'utf8' }).filter((f) => f.endsWith('vuelta.diario')).map((f) => join(m.copias, f))
  appendFileSync(diario!, '{"hecho":"a')
  const volver = join(m.raiz, 'volver-medias.ts')
  writeFileSync(volver, `import { limpiarCopias } from ${JSON.stringify(copiaTs)}\nlimpiarCopias(${JSON.stringify(m.copias)})\n`)
  spawnSync(STRACE, ['-o', '/dev/null', '-e', 'trace=unlink', '-e', 'inject=unlink:error=EIO:signal=SIGKILL:when=1', process.execPath, volver])
  assert.ok(readdirSync(m.proyecto).some((n) => /-r\d+$/.test(n)), 'se esperaba lo retirado a medias')
  const avisos = limpiarCopias(m.copias).join('\n')
  assert.equal(readFileSync(m.en('c.txt'), 'utf8'), 'DE LA PERSONA\n', avisos)
  assert.deepEqual(readdirSync(m.proyecto).filter((n) => n.startsWith('.talos')), [], avisos)
})

test('el diario con el disco casi lleno: una línea va entera o no va, se dice, y la siguiente se lee', (t) => {
  const d = mkdtempSync(join(tmpdir(), 'diario-'))
  t.after(() => rmSync(d, { recursive: true, force: true }))
  const ruta = join(d, 'vuelta.diario')
  const deVerdad = fs.writeSync
  let caben = Infinity
  // Como un disco que se llena: escribe lo que cabe sin dar error, y a la siguiente, ENOSPC.
  fs.writeSync = ((fd: number, b: Buffer, desde: number, largo: number) => {
    const n = Math.min(9, largo, caben)
    if (n <= 0) throw Object.assign(new Error('ENOSPC: no space left on device, write'), { code: 'ENOSPC' })
    caben -= n
    return deVerdad(fd, b, desde, n)
  }) as typeof fs.writeSync
  syncBuiltinESMExports()
  t.after(() => {
    fs.writeSync = deVerdad
    syncBuiltinESMExports()
  })
  const fd = openSync(ruta, 'a', 0o600)
  t.after(() => closeSync(fd))
  apuntar(fd, { vuelta: 'niño 日本', cambios: 3 })
  caben = 20
  assert.throws(() => apuntar(fd, { creado: 'x'.repeat(100) }), /ENOSPC/)
  caben = Infinity
  apuntar(fd, { deshecho: true })
  // Se lee como en `recuperar`: lo que no es una línea entera se salta.
  const leidas = readFileSync(ruta, 'utf8').split('\n').flatMap((l) => {
    try {
      return [JSON.parse(l) as unknown]
    } catch {
      return []
    }
  })
  assert.deepEqual(leidas, [{ vuelta: 'niño 日本', cambios: 3 }, { deshecho: true }])
})

test('muerto también durante la recuperación (entre retirar lo puesto y quitarlo): el arranque siguiente lo termina sin restos; muerto al deshacer entre devolver y quitar lo apartado, no queda el apartado como enlace duro (K3-5)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 90_000 }, async (t) => {
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const restos = (m: ReturnType<typeof montar>) => readdirSync(m.proyecto).filter((n) => n.startsWith('.talos'))
  {
    const m = montar(t)
    writeFileSync(m.en('c.txt'), 'DE LA PERSONA\n')
    await matarEnTraer(m, 'echo AGENTE > c.txt', 'unlink', 1)
    const volver = join(m.raiz, 'volver.ts')
    writeFileSync(volver, `import { limpiarCopias } from ${JSON.stringify(copiaTs)}\nconsole.log(JSON.stringify(limpiarCopias(${JSON.stringify(m.copias)})))\nconsole.log('ACABADO')\n`)
    // En la recuperación: rename 1 = retirar lo puesto (a -r0), unlink 1 = quitarlo.
    const s = (() => {
      try {
        return execFileSync(STRACE, ['-o', '/dev/null', '-e', 'trace=unlink', '-e', 'inject=unlink:error=EIO:signal=SIGKILL:when=1', process.execPath, volver], { encoding: 'utf8' })
      } catch (e) {
        return String((e as { stdout?: string }).stdout ?? '')
      }
    })()
    assert.doesNotMatch(s, /ACABADO/)
    assert.ok(restos(m).some((n) => /-r\d+$/.test(n)), `se esperaba lo retirado a medias: ${restos(m)}`)
    const avisos = limpiarCopias(m.copias).join('\n')
    assert.equal(readFileSync(m.en('c.txt'), 'utf8'), 'DE LA PERSONA\n', avisos)
    assert.deepEqual(restos(m), [], avisos)
    assert.match(avisos, /se ha dejado como estaba todo lo que ya había \(una cosa ha vuelto a su sitio\)/)
  }
  {
    const m = montar(t)
    writeFileSync(m.en('c1.txt'), 'c1 original\n')
    writeFileSync(m.en('c2.txt'), 'c2 original\n')
    // link 1 (retrasado: la persona cambia c2): poner c1; unlink 1: su temporal; c2 ya no es lo de la instantánea: se deshace:
    // retirar c1 (rename 2, unlink 2), devolver lo apartado (link 2) y quitar el apartado (unlink 3).
    const { salida, acabado } = await conStrace(m, 'echo "c1 del agente" > c1.txt; echo "c2 del agente" > c2.txt', [`link:delay_enter=${RETRASO_US}:when=1`, 'unlink:error=EIO:signal=SIGKILL:when=3'], [
      () => writeFileSync(m.en('c2.txt'), 'c2 de la persona\n'),
    ])
    assert.equal(acabado, false, salida)
    const [tr] = restos(m)
    const [ap] = readdirSync(join(m.proyecto, tr!))
    assert.equal(statSync(join(m.proyecto, tr!, ap!)).ino, statSync(m.en('c1.txt')).ino, 'muerto entre devolver y quitar el apartado')
    const avisos = limpiarCopias(m.copias).join('\n')
    assert.equal(readFileSync(m.en('c1.txt'), 'utf8'), 'c1 original\n', avisos)
    assert.equal(readFileSync(m.en('c2.txt'), 'utf8'), 'c2 de la persona\n')
    assert.deepEqual(restos(m), [], avisos)
    assert.doesNotMatch(avisos, /lo has cambiado|está en \.talos/)
    assert.match(avisos, /se ha dejado como estaba todo lo que ya había \(una cosa ha vuelto a su sitio\)/)
  }
})

test('al arrancar, la persona guarda con otro inodo justo cuando la recuperación retira lo puesto (strace retrasa el rename): se queda lo suyo y lo de antes, apartado (Q2)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const m = montar(t)
  writeFileSync(m.en('c.txt'), 'DE LA PERSONA\n')
  await matarEnTraer(m, 'echo AGENTE > c.txt', 'unlink', 1)
  const volver = join(m.raiz, 'volver-q2.ts')
  writeFileSync(volver, `import { limpiarCopias } from ${JSON.stringify(copiaTs)}\nconsole.log(JSON.stringify(limpiarCopias(${JSON.stringify(m.copias)})))\n`)
  // En la recuperación, rename 1 = retirar lo puesto (ya mirado: es lo de la vuelta); en el retraso, la persona guarda c.txt.
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', 'trace=rename', '-e', `inject=rename:delay_enter=${RETRASO_US}:when=1`, process.execPath, volver], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  const fin = new Promise((ok) => h.on('exit', ok))
  // Medio segundo parado: una mirada suelta puede ser cualquier llamada del arranque (como en `conStrace`).
  for (let i = 0, n = 0; i < 3000 && n < 50 && h.exitCode === null; i++) {
    const c = (() => {
      try {
        const hijo = readFileSync(`/proc/${h.pid}/task/${h.pid}/children`, 'utf8').trim().split(' ')[0]
        const s = readFileSync(`/proc/${hijo}/stat`, 'utf8')
        return s.charAt(s.lastIndexOf(')') + 2)
      } catch {
        return ''
      }
    })()
    n = c === 't' ? n + 1 : 0
    await espera(10)
  }
  writeFileSync(m.en('c.tmp'), 'GUARDADO DE LA PERSONA\n')
  renameSync(m.en('c.tmp'), m.en('c.txt'))
  await fin
  const avisos = (JSON.parse(salida.trim()) as string[]).join('\n')
  assert.equal(readFileSync(m.en('c.txt'), 'utf8'), 'GUARDADO DE LA PERSONA\n', avisos)
  const [tr] = readdirSync(m.proyecto).filter((n) => n.startsWith('.talos-vuelta-') && !/-r\d+$/.test(n))
  assert.ok(tr, avisos)
  assert.deepEqual(readdirSync(join(m.proyecto, tr!)).map((n) => readFileSync(join(m.proyecto, tr!, n), 'utf8')), ['DE LA PERSONA\n'])
  assert.deepEqual(readdirSync(m.proyecto).filter((n) => /-r\d+$/.test(n)), [], 'sin restos de lo retirado')
  assert.match(avisos, /en c\.txt hay algo puesto después[^;]*; la versión de antes de c\.txt está en/)
  assert.doesNotMatch(avisos, /se ha dejado como estaba/)
})

test('lo que ve la persona sale en el idioma de la app: en inglés, el aviso de una vuelta que no trae todo y los del arranque tras un corte, sin nada en español', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 60_000 }, async (t) => {
  const espanol = /[áéíóúñ¿¡«»]|(?<![\w.-])(?:que|del|los|las|una|ha|se|lo|nada|cosas?)(?![\w-])/i
  ponerIdioma('en')
  t.after(() => ponerIdioma('es'))
  // Una orden que deja algo protegido (con datos: frena lo demás), cambia un fichero de la persona y borra otro.
  const m = montar(t)
  writeFileSync(m.en('c.txt'), 'de la persona\n')
  writeFileSync(m.en('d.txt'), 'otro\n')
  const r = await m.orden('mkdir -p .vscode && echo {} > .vscode/tasks.json && echo agente > c.txt && rm d.txt && echo HECHO')
  assert.match(r.texto, /HECHO/)
  assert.ok(r.aviso, r.texto)
  assert.match(r.aviso!, /^The agent's terminal did not bring back 2 things that git, editors or other agents would run outside \(\.vscode, \.vscode\/…\); not everything arrived \(\.vscode\/tasks\.json\): so as not to lose anything, it did not change or delete anything that was already there\.$/)
  assert.doesNotMatch(r.aviso!, espanol)
  assert.equal(readFileSync(m.en('c.txt'), 'utf8'), 'de la persona\n')
  // Muerto el motor tras poner lo nuevo, y la persona lo cambia: los avisos del arranque.
  const k = montar(t)
  writeFileSync(k.en('c.txt'), 'DE LA PERSONA\n')
  await matarEnTraer(k, 'echo AGENTE > c.txt', 'unlink', 1)
  writeFileSync(k.en('c.txt'), 'TRABAJO TRAS EL CORTE\n')
  const avisos = limpiarCopias(k.copias)
  assert.ok(avisos.length >= 3, avisos.join('\n'))
  assert.match(avisos.join('\n'), /The agent's terminal was cut off while bringing back a command: you changed c\.txt afterwards, and it stays as you left it; the earlier version of c\.txt is in \.talos-vuelta-/)
  assert.match(avisos.join('\n'), /not everything could stay as it was \(one thing: see the other notices\)/)
  for (const a of avisos) assert.doesNotMatch(a.replace(/\/[^ ]*\.talos-vuelta-[^ )]*|\/[^ ]*copias\/[^ )]*/g, ''), espanol, a)
})

/**
 * Corre `guion` (un .ts) en un hijo cuyas lecturas (`read`) strace retrasa 60 ms cada una, y hace cada paso en cuanto el hijo tiene
 * abierto un fichero cuya ruta casa con el patrón, con el principio ya leído. Un fichero de 8 MB se lee en 8 veces: medio segundo.
 */
async function alLeer(guion: string, pasos: [RegExp, () => void][]): Promise<string> {
  const h = spawn(STRACE, ['-o', '/dev/null', '-e', 'trace=read', '-e', 'inject=read:delay_exit=60000', process.execPath, guion], { stdio: ['ignore', 'pipe', 'ignore'] })
  let salida = ''
  h.stdout.on('data', (d) => (salida += d))
  const fin = new Promise((ok) => h.on('exit', ok))
  const abierto = (re: RegExp) => {
    try {
      const c = readFileSync(`/proc/${h.pid}/task/${h.pid}/children`, 'utf8').trim().split(' ')[0]
      return readdirSync(`/proc/${c}/fd`).some((n) => {
        try {
          return re.test(readlinkSync(`/proc/${c}/fd/${n}`))
        } catch {
          return false // cerrado entretanto
        }
      })
    } catch {
      return false
    }
  }
  for (const [re, hacerlo] of pasos) {
    let visto = false
    while (!visto && h.exitCode === null && h.signalCode === null) {
      visto = abierto(re)
      if (!visto) await espera(5)
    }
    assert.ok(visto, `no se ha visto abierto ${re}: ${salida}`)
    await espera(130)
    hacerlo()
  }
  await fin
  return salida
}

test('la persona guarda en el sitio mientras se lee el fichero para ver si es lo que puso la vuelta (al arrancar tras un corte y al deshacer en vivo; lo creado y lo cambiado): se queda lo suyo (K5-5)', { skip: sinHerramientas || (STRACE === '' && 'sin strace'), timeout: 120_000 }, async (t) => {
  const copiaTs = fileURLToPath(new URL('../../electron/motor/copia.ts', import.meta.url))
  const SUYO = 'GUARDADO DE LA PERSONA MIENTRAS SE LEIA'
  const OCHO = 8 * 1024 * 1024
  /** La persona escribe al principio, en el sitio, con el fichero ya abierto (`fd`) o por su ruta. */
  const escribirEn = (ruta: string, fd?: number) => {
    const f = fd ?? openSync(ruta, 'r+')
    writeSync(f, SUYO, 0)
    if (fd === undefined) closeSync(f)
  }
  const suyo = (ruta: string) => hay(ruta) && readFileSync(ruta).subarray(0, SUYO.length).toString() === SUYO
  const arrancar = (m: ReturnType<typeof montar>) => {
    const g = join(m.raiz, 'arrancar.ts')
    writeFileSync(g, `import { limpiarCopias } from ${JSON.stringify(copiaTs)}\nconsole.log(limpiarCopias(${JSON.stringify(m.copias)}).join('\\n'))\n`)
    return g
  }
  const vivo = (m: ReturnType<typeof montar>, orden: string) => {
    const g = join(m.raiz, 'vivo.ts')
    writeFileSync(g, `import { hacer } from ${JSON.stringify(MOTOR)}\nconsole.log((await hacer('terminal', { orden: ${JSON.stringify(orden)} }, ${JSON.stringify(m.ent)}, new AbortController().signal)).texto)\n`)
    return g
  }
  const grande = (ruta: string) => `head -c ${OCHO} /dev/zero > ${ruta}`

  const casos: Record<string, (m: ReturnType<typeof montar>) => Promise<[string, string]>> = {
    'al arrancar, lo creado': async (m) => {
      writeFileSync(m.en('cambia'), 'fichero\n')
      await matarEnTraer(m, `rm cambia && mkdir cambia && ${grande('cambia/x')}`, 'unlink', 1)
      return ['cambia/x', await alLeer(arrancar(m), [[/\/proyecto\/cambia\/x$/, () => escribirEn(m.en('cambia/x'))]])]
    },
    // Lo cambiado se mira dos veces: en su sitio y ya retirado. Un programa que lo tenía abierto escribe en la segunda.
    'al arrancar, lo cambiado': async (m) => {
      writeFileSync(m.en('c.bin'), 'antes\n')
      await matarEnTraer(m, grande('c.bin'), 'unlink', 1)
      const fd = openSync(m.en('c.bin'), 'r+')
      t.after(() => closeSync(fd))
      return ['c.bin', await alLeer(arrancar(m), [[/\/proyecto\/\.talos-vuelta-[0-9a-f]+-r0$/, () => escribirEn('', fd)]])]
    },
    // En vivo: lo que hace la persona mientras se pone lo primero da un conflicto en lo segundo, y se deshace.
    'al deshacer, lo creado': async (m) => {
      writeFileSync(m.en('a'), 'a\n')
      writeFileSync(m.en('b'), 'b\n')
      return ['a/x', await alLeer(vivo(m, `rm a b && mkdir a b && ${grande('a/x')} && echo y > b/y`), [
        [/\/proyecto\/\.talos-vuelta-[0-9a-f]+\/t\d+$/, () => writeFileSync(m.en('b'), 'b nuevo de la persona\n')],
        [/\/proyecto\/a\/x$/, () => escribirEn(m.en('a/x'))],
      ])]
    },
    'al deshacer, lo cambiado': async (m) => {
      writeFileSync(m.en('c1.bin'), 'antes\n')
      writeFileSync(m.en('c2.txt'), 'antes\n')
      let fd = -1
      t.after(() => closeSync(fd))
      return ['c1.bin', await alLeer(vivo(m, `${grande('c1.bin')}; echo orden > c2.txt`), [
        [/\/proyecto\/\.talos-vuelta-[0-9a-f]+\/t\d+$/, () => writeFileSync(m.en('c2.txt'), 'de la persona\n')],
        [/\/proyecto\/c1\.bin$/, () => (fd = openSync(m.en('c1.bin'), 'r+'))],
        [/\/proyecto\/\.talos-vuelta-[0-9a-f]+\/q\d+$/, () => escribirEn('', fd)],
      ])]
    },
  }
  const perdidos: string[] = []
  await Promise.all(Object.entries(casos).map(async ([n, caso]) => {
    const m = montar(t)
    const [ruta, salida] = await caso(m)
    if (!suyo(m.en(ruta))) perdidos.push(`${n}: ${salida}`)
  }))
  assert.deepEqual(perdidos, [])
})

test('lo que puso la vuelta y no se deja leer (la orden le quitó el permiso de lectura): al arrancar tras un corte y al deshacer en vivo vuelve lo de antes, sin culpar a la persona; si la persona lo ha cambiado, se queda lo suyo (K5-6)', { skip: sinHerramientas || (STRACE === '' && 'sin strace') || (process.getuid?.() === 0 && 'con root todo se deja leer'), timeout: 60_000 }, async (t) => {
  const restos = (m: ReturnType<typeof montar>) => readdirSync(m.proyecto).filter((n) => n.startsWith('.talos'))
  const modo = (ruta: string) => statSync(ruta).mode & 0o777
  const sinLeer = 'echo AGENTE > c.txt && chmod 0200 c.txt'
  // Al arrancar: lo cambiado, y lo creado donde había otra cosa.
  const a = montar(t)
  writeFileSync(a.en('c.txt'), 'DE ANTES\n')
  await matarEnTraer(a, sinLeer, 'unlink', 1)
  assert.equal(modo(a.en('c.txt')), 0o200)
  const avisosA = limpiarCopias(a.copias).join('\n')
  assert.equal(readFileSync(a.en('c.txt'), 'utf8'), 'DE ANTES\n', avisosA)
  assert.match(avisosA, /se ha dejado como estaba todo lo que ya había \(una cosa ha vuelto a su sitio\)/)
  assert.doesNotMatch(avisosA, /lo has cambiado/)
  assert.deepEqual(restos(a), [])
  const b = montar(t)
  writeFileSync(b.en('cambia'), 'fichero\n')
  await matarEnTraer(b, 'rm cambia && mkdir cambia && echo x > cambia/x && chmod 0200 cambia/x', 'unlink', 1)
  const avisosB = limpiarCopias(b.copias).join('\n')
  assert.equal(readFileSync(b.en('cambia'), 'utf8'), 'fichero\n', avisosB)
  assert.deepEqual(restos(b), [])
  // La persona escribe en él (se deja escribir) antes de arrancar: tamaño y fecha son otros, y se queda.
  const c = montar(t)
  writeFileSync(c.en('c.txt'), 'DE ANTES\n')
  await matarEnTraer(c, sinLeer, 'unlink', 1)
  writeFileSync(c.en('c.txt'), 'DE LA PERSONA TRAS EL CORTE\n')
  const avisosC = limpiarCopias(c.copias).join('\n')
  chmodSync(c.en('c.txt'), 0o600)
  assert.equal(readFileSync(c.en('c.txt'), 'utf8'), 'DE LA PERSONA TRAS EL CORTE\n', avisosC)
  assert.match(avisosC, /c\.txt lo has cambiado después, y se queda como lo dejaste/)
  // En vivo: un conflicto en d.txt mientras se pone c.txt, y se deshace.
  const d = montar(t)
  for (const f of ['c.txt', 'd.txt']) writeFileSync(d.en(f), 'DE ANTES\n')
  const { salida } = await conStrace(d, `${sinLeer}; echo AGENTE > d.txt`, [`unlink:delay_enter=${RETRASO_US}:when=1`], [() => writeFileSync(d.en('d.txt'), 'DE LA PERSONA\n')])
  assert.equal(modo(d.en('c.txt')) & 0o400, 0o400, salida)
  assert.equal(readFileSync(d.en('c.txt'), 'utf8'), 'DE ANTES\n', salida)
  assert.match(salida, /nothing that was already in the project was changed or deleted/)
  assert.deepEqual(restos(d), [])
})

test('el objetivo de make no es un guion; lo que una orden de la configuración nombra, con la extensión que sea y aunque solo lo lea, se protege (K5-4, K6-1 a K6-3)', { skip: sinHerramientas, timeout: 60_000 }, async (t) => {
  const mirar = (m: ReturnType<typeof montar>, conf: readonly (readonly [string, string])[], rutas: string[], esperado: ReturnType<typeof decidir>) => {
    for (const [k, v] of conf) m.git(m.proyecto, 'config', '--add', k, v)
    for (const ruta of rutas) assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, m.ctx), esperado, ruta)
  }
  const si = montar(t)
  si.repo(si.proyecto)
  mirar(si, [
    ['alias.t', '!make test'], ['alias.docs', '!make docs'], ['alias.b', '!gmake -j4 build'],
  ], ['test/a.test.js', 'docs/guia.md', 'build/x.o'], { como: 'preguntar' })
  // Y las órdenes que los tocan llegan enteras.
  writeFileSync(si.en('package.json'), '{"version":"1"}\n')
  writeFileSync(si.en('src.js'), 'antes\n')
  writeFileSync(si.en('Makefile'), 'build:\n\tmkdir -p build; echo o > build/x.o; echo orden > src.js\n')
  const r = await si.orden('make build && sed -i s/1/2/ package.json && echo HECHO')
  assert.match(r.texto, /HECHO/)
  assert.equal(readFileSync(si.en('build/x.o'), 'utf8'), 'o\n', r.texto)
  assert.equal(readFileSync(si.en('src.js'), 'utf8'), 'orden\n', r.texto)
  assert.equal(readFileSync(si.en('package.json'), 'utf8'), '{"version":"2"}\n', r.texto)

  const no = montar(t)
  no.repo(no.proyecto)
  mirar(no, [
    ['alias.m1', '!make -f reglas test'], ['alias.m2', '!make -C sub1 test'], ['alias.m3', '!make --directory=sub2'], ['alias.m4', '!gmake -j4 -Csub3 --file mk.txt'], ['alias.m5', '!make -kf otras -I incluidas todo'], ['alias.m6', '!nice make < por-entrada -f -'],
    ['alias.d1', '!sh pasos.txt'], ['alias.d2', '!sh < entrada.txt'], ['alias.d3', '!cat tuberia.txt | sh'], ['alias.d4', "!sh -c 'cat hondo.txt' | sh"], ['alias.d5', '!ansible-playbook sitio.yml'],
    ['alias.d6', '!cat copiado.txt > .git/hooks/post-commit'], ['alias.d7', '-c include.path=suelto.txt status'], ['alias.d8', '!cat datos/con-carpeta.json'], ['alias.d9', '!less -j5k teclas.txt LEEME'],
    // Un alias que solo lee el fichero: otra orden puede ejecutarlo sin nombrarlo entero (`sh pas*`), así que cuenta (K6-1).
    ['alias.v', '!jq -r .version package.json'], ['alias.cambios', '!less CHANGELOG.md'], ['alias.fin', "!cat 'composer.lock' | less -RS"], ['commit.template', 'plantilla.txt'],
    // La «f» es el valor de `-o` o de `-W`, y las reglas van detrás (K6-2). Una carpeta del proyecto que se llama «~nadie-k6» (K6-3).
    ['alias.m7', '!make -of -f reglas-o'], ['alias.m8', '!make -kWf -f reglas-w'], ['alias.casa', '!sh "~nadie-k6/x.sh"'],
    // Lo que escribe la orden lo lee git; y git, en un alias, puede pasar el fichero por un programa.
    ['credential.helper', '!cat credencial.txt'], ['alias.g1', 'checkout -- package-lock.json'], ['alias.g2', '!git diff -- Cargo.lock'],
    ['core.sshCommand', 'ssh -F conexion.txt'], ['include.path', '../incluido.txt'], ['core.hooksPath', 'ganchos.md'], ['core.attributesFile', 'atributos.txt'],
  ], ['reglas', 'sub1/Makefile', 'sub2/Makefile', 'sub3/Makefile', 'mk.txt', 'otras', 'incluidas/x.mk', 'por-entrada', 'pasos.txt', 'entrada.txt', 'tuberia.txt', 'hondo.txt', 'sitio.yml', 'copiado.txt', 'suelto.txt',
    'datos/con-carpeta.json', 'teclas.txt', 'credencial.txt', 'package-lock.json', 'Cargo.lock', 'conexion.txt', 'incluido.txt', 'ganchos.md/pre-commit', 'atributos.txt',
    'package.json', 'CHANGELOG.md', 'composer.lock', 'plantilla.txt', 'reglas-o', 'reglas-w', no.en('~nadie-k6/x.sh')], { como: 'no', motivo: MOTIVOS.protegida })
  assert.deepEqual(decidir('escribir', { ruta: 'todo/x', contenido: 'x' }, no.ctx), { como: 'preguntar' })
})

test('la persona lee el porqué de cada cosa que no se ha traído o no se ha borrado, en su idioma (K5-7)', { skip: sinHerramientas, timeout: 60_000 }, async (t) => {
  t.after(() => ponerIdioma('es'))
  const espanol = /[áéíóúñ¿¡«»]|(?<![\w.-])(?:que|del|los|las|una|ha|se|lo|nada|cosas?)(?![\w-])/i
  const casos = [
    {
      idioma: 'es',
      conflictos: ['cambiado.txt (lo has cambiado mientras corría la orden)', 'quitado.txt (lo has quitado o movido mientras corría la orden)'],
      nuevos: ['fuera/x (has quitado o movido fuera mientras corría la orden)', 'nuevo.txt (ya hay algo en ese sitio que no estaba al empezar la orden)'],
      noBorrados: ['b.txt (lo has cambiado mientras corría la orden)', 'd/ (queda algo dentro)'],
    },
    {
      idioma: 'en',
      conflictos: ['cambiado.txt (you changed it while the command was running)', 'quitado.txt (you removed or moved it while the command was running)'],
      nuevos: ['fuera/x (you removed or moved fuera while the command was running)', 'nuevo.txt (there is already something in that place that was not there when the command started)'],
      noBorrados: ['b.txt (you changed it while the command was running)', 'd/ (there is still something inside)'],
    },
  ] as const
  for (const c of casos) {
    ponerIdioma(c.idioma)
    const m = montar(t)
    for (const d of ['fuera', 'd']) mkdirSync(m.en(d))
    for (const f of ['cambiado.txt', 'quitado.txt', 'b.txt', 'd/e.txt', 'fuera/y']) writeFileSync(m.en(f), 'antes\n')
    /** Corre la orden y, mientras tanto, `persona` cambia el proyecto. */
    const correr = async (orden: string, persona: () => void) => {
      const p = m.orden(`sleep 1; ${orden}`)
      await espera(500)
      persona()
      return p
    }
    // Un cambio en conflicto corta los demás: cada uno en su orden.
    const r1 = await correr('echo orden > cambiado.txt', () => writeFileSync(m.en('cambiado.txt'), 'persona\n'))
    assert.ok(r1.aviso?.includes(c.conflictos[0]), r1.aviso)
    // Lo que lee el modelo sigue en inglés y hablando de «la persona».
    assert.match(r1.texto, /cambiado\.txt \(the person changed it while the command was running\)/)
    const r2 = await correr('echo orden > quitado.txt', () => rmSync(m.en('quitado.txt')))
    assert.ok(r2.aviso?.includes(c.conflictos[1]), r2.aviso)
    const r3 = await correr('echo orden > nuevo.txt; echo orden > fuera/x', () => {
      writeFileSync(m.en('nuevo.txt'), 'persona\n')
      rmSync(m.en('fuera'), { recursive: true })
    })
    for (const x of c.nuevos) assert.ok(r3.aviso?.includes(x), r3.aviso)
    const r4 = await correr('rm b.txt; rm -r d', () => {
      writeFileSync(m.en('b.txt'), 'persona\n')
      writeFileSync(m.en('d/suyo.txt'), 'persona\n')
    })
    for (const x of c.noBorrados) assert.ok(r4.aviso?.includes(x), r4.aviso)
    if (c.idioma === 'en') for (const r of [r1, r2, r3, r4]) assert.doesNotMatch(r.aviso!, espanol)
  }
})

test('una ruta larguísima detrás de algo que pone la shell no para el motor: hasta el tope cuenta cada final suyo; pasado, no se escribe ni se trae nada, y se dice (K5-8)', { skip: sinHerramientas, timeout: 120_000 }, async (t) => {
  const con = (n: number) => {
    const m = montar(t)
    m.repo(m.proyecto)
    m.git(m.proyecto, 'config', 'alias.x', `!$X${'/a'.repeat(n - 2)}/sub/desp.sh`)
    return m
  }
  const escribir = (m: ReturnType<typeof montar>, ruta: string) => {
    const t0 = performance.now()
    const d = decidir('escribir', { ruta, contenido: 'x' }, m.ctx)
    // Medido: 0,25 s en el tope; con 1000 trozos y sin tope, 21 s.
    assert.ok(performance.now() - t0 < 3000, `${ruta}: ${Math.round(performance.now() - t0)} ms`)
    return d
  }
  const enTope = con(TOPE_TROZOS)
  for (const ruta of ['desp.sh', 'sub/desp.sh', 'a/sub/desp.sh', `${'a/'.repeat(TOPE_TROZOS - 2)}sub/desp.sh`]) assert.deepEqual(escribir(enTope, ruta), { como: 'no', motivo: MOTIVOS.protegida }, ruta)
  assert.deepEqual(escribir(enTope, 'otro.txt'), { como: 'preguntar' })
  for (const n of [TOPE_TROZOS + 1, 1000]) {
    const m = con(n)
    for (const ruta of ['desp.sh', 'sub/desp.sh', 'otro.txt']) assert.deepEqual(escribir(m, ruta), { como: 'no', motivo: MOTIVOS.rutaLarga }, `${n}: ${ruta}`)
    const r = await m.orden('mkdir -p sub && echo x > sub/desp.sh; echo x > otro.txt; echo x > PROYECTO.md; echo HECHO')
    assert.match(r.texto, /HECHO/)
    assert.equal(r.error, true)
    assert.match(r.texto, /more than 128 parts[^\n]*nothing was brought back/)
    assert.match(r.aviso ?? '', /más de 128 trozos[^\n]*no se ha traído nada/)
    assert.deepEqual(readdirSync(m.proyecto).sort(), ['.git', 'PROYECTO.md'])
    assert.equal(readFileSync(m.en('PROYECTO.md'), 'utf8'), 'Una base.\n')
    // Una orden que no cambia nada, sin avisos.
    const nada = await m.orden('cat PROYECTO.md')
    assert.equal(nada.error, false, nada.texto)
  }
})

test('un fichero de datos que un alias parece solo leer, pero que la shell o git acaban ejecutando (por el entorno, otra orden, un comentario o la configuración): ni se escribe ni llega; puesto a mano, git lo ejecuta (K5-4)', { skip: sinHerramientas, timeout: 60_000 }, async (t) => {
  const casos: { n: string; conf: [string, string][]; disparar?: string }[] = [
    { n: 'diferenciador en el entorno', conf: [['alias.d', '!GIT_EXTERNAL_DIFF=sh git diff a.txt']] },
    { n: 'diferenciador en la configuración', conf: [['diff.external', 'sh'], ['alias.d', 'diff a.txt']] },
    { n: 'filtro', conf: [['filter.v.clean', 'sh'], ['alias.d', 'add a.txt']], disparar: 'echo "*.txt filter=v" > .gitattributes; git d' },
    { n: 'el mismo dentro de $(…)', conf: [['alias.d', '!cat a.txt $(sh a.txt)']] },
    { n: 'comentario con una comilla', conf: [['alias.d', "!cat a.txt # it's\nsh a.txt #'"]] },
    { n: 'otro alias corre lo que escribe', conf: [['alias.v', '!cat a.txt'], ['alias.d', '!git v | sh']] },
    { n: 'por un alias en medio', conf: [['alias.v', '!cat a.txt'], ['alias.w', 'v'], ['alias.d', '!git w | sh']] },
    { n: 'otro alias lo corre', conf: [['alias.v', '!cat a.txt'], ['alias.d', '!echo $(sh a.txt)']] },
    { n: 'la plantilla del commit, otro alias la corre', conf: [['commit.template', 'a.txt'], ['alias.d', '!echo $(sh a.txt)']] },
  ]
  for (const [i, c] of casos.entries()) {
    const m = montar(t)
    m.repo(m.proyecto)
    m.sh('echo antes > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -q -m a')
    for (const [k, v] of c.conf) m.git(m.proyecto, 'config', k, v)
    const marca = m.marca(`k54-${i}`)
    const disparar = () => {
      try {
        m.sh(c.disparar ?? 'git d')
      } catch {
        // aunque git falle, lo que cuenta es si ha ejecutado algo
      }
    }
    assert.deepEqual(decidir('escribir', { ruta: 'a.txt', contenido: 'x' }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida }, c.n)
    const r = await m.orden(`echo touch ${marca} > a.txt && echo HECHO`)
    assert.match(r.texto, /HECHO/, c.n)
    assert.equal(readFileSync(m.en('a.txt'), 'utf8'), 'antes\n', `${c.n}: ${r.texto}`)
    disparar()
    assert.equal(existsSync(marca), false, c.n)
    writeFileSync(m.en('a.txt'), `touch ${marca}\n`)
    disparar()
    assert.ok(existsSync(marca), `control ${c.n}`)
  }
})
