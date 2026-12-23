// Motor (MOTOR.md §4, AGENTES.md §2.3): permisos, herramientas y el encierro de la terminal, este último con `bwrap` de verdad.
// Una orden encerrada no sale a la red (ni a un servidor de este mismo equipo), no lee lo que hay fuera del proyecto (tampoco
// en la carpeta personal), no ve el entorno del motor y no escribe en la carpeta de estado ni en los hooks de git.
import assert from 'node:assert/strict'
import { execFile, execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { homedir, tmpdir } from 'node:os'
import { dirname, join, relative } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { leerImagen } from '../../electron/motor/conversacion.ts'
import { argumentosBwrap, probarEncierro } from '../../electron/motor/encierro.ts'
import { hacer, type Entorno } from '../../electron/motor/herramientas.ts'
import { decidir, dentroDe, MOTIVOS, noSeRecuerda, type Contexto } from '../../electron/motor/permisos.ts'
import { BWRAP, sinBwrap } from '../bwrap.ts'

const VENTANA = join(dirname(fileURLToPath(import.meta.url)), '..', '..')

function montar(t: { after: (f: () => void) => void }, dentro?: string) {
  const raiz = realpathSync(mkdtempSync(join(dentro ?? tmpdir(), dentro ? '.prueba-motor-' : 'motor-herr-')))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'estado')
  const fuera = join(raiz, 'fuera')
  for (const d of [proyecto, estado, fuera, join(proyecto, '.git', 'hooks')]) mkdirSync(d, { recursive: true })
  writeFileSync(join(proyecto, '.git', 'config'), '[core]\n')
  writeFileSync(join(proyecto, 'PROYECTO.md'), 'Una base.\nSegunda línea.\n')
  writeFileSync(join(estado, 'recibo.json'), '{"ok":true}\n')
  writeFileSync(join(fuera, 'secreto.txt'), 'NO-DEBE-SALIR\n')
  const ctx: Contexto = { raices: { proyecto, estado }, estricto: false, existen: new Set(['leer', 'listar', 'buscar', 'escribir', 'editar', 'terminal', 'ver_imagen', 'mcp__talos__probar']) }
  const ent: Entorno = { raices: { proyecto, estado }, encierro: { programa: BWRAP, proyecto, estado }, imagenes: true }
  return { raiz, proyecto, estado, fuera, ctx, ent }
}
const senal = () => new AbortController().signal

test('permisos: leer dentro del proyecto y del estado sin preguntar; fuera, negado, también por un enlace', (t) => {
  const m = montar(t)
  symlinkSync(join(m.fuera, 'secreto.txt'), join(m.proyecto, 'enlace.txt'))
  assert.deepEqual(decidir('leer', { ruta: 'PROYECTO.md' }, m.ctx), { como: 'si' })
  assert.deepEqual(decidir('leer', { ruta: join(m.estado, 'recibo.json') }, m.ctx), { como: 'si' })
  assert.deepEqual(decidir('listar', {}, m.ctx), { como: 'si' })
  assert.deepEqual(decidir('leer', { ruta: '../fuera/secreto.txt' }, m.ctx), { como: 'no', motivo: MOTIVOS.fuera })
  assert.deepEqual(decidir('leer', { ruta: 'enlace.txt' }, m.ctx), { como: 'no', motivo: MOTIVOS.fuera }, 'el enlace sale fuera')
  assert.deepEqual(decidir('buscar', { patron: 'x', ruta: '/etc' }, m.ctx), { como: 'no', motivo: MOTIVOS.fuera })
  assert.deepEqual(decidir('mcp__talos__probar', { carpeta_base: '/' }, m.ctx), { como: 'si' }, 'TALOS por MCP: sin preguntar (talos-mcp mira su raíz)')
  assert.deepEqual(decidir('Bash', {}, m.ctx), { como: 'no', motivo: MOTIVOS.desconocida })
})

test('permisos: escribir pregunta dentro del proyecto; en el estado, fuera, en .git o .claude, negado; «estricto» no escribe ni usa la terminal', (t) => {
  const m = montar(t)
  assert.deepEqual(decidir('escribir', { ruta: 'piezas/base.step', contenido: '' }, m.ctx), { como: 'preguntar' })
  assert.deepEqual(decidir('terminal', { orden: 'ls' }, m.ctx), { como: 'preguntar' })
  assert.deepEqual(decidir('escribir', { ruta: join(m.estado, 'recibo.json'), contenido: '' }, m.ctx), { como: 'no', motivo: MOTIVOS.estado })
  assert.deepEqual(decidir('editar', { ruta: '../fuera/secreto.txt', buscar: 'a', poner: 'b' }, m.ctx), { como: 'no', motivo: MOTIVOS.fuera })
  assert.deepEqual(decidir('escribir', { ruta: '.git/hooks/pre-commit', contenido: '' }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida })
  assert.deepEqual(decidir('escribir', { ruta: '.claude/settings.json', contenido: '' }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida })
  // El estado dentro del proyecto: sigue sin escribirse.
  const conEstadoDentro: Contexto = { ...m.ctx, raices: { proyecto: m.proyecto, estado: join(m.proyecto, 'estado') } }
  assert.deepEqual(decidir('escribir', { ruta: 'estado/x.json', contenido: '' }, conEstadoDentro), { como: 'no', motivo: MOTIVOS.estado })
  const estricto: Contexto = { ...m.ctx, estricto: true }
  assert.deepEqual(decidir('escribir', { ruta: 'a.txt', contenido: '' }, estricto), { como: 'no', motivo: MOTIVOS.estricto })
  assert.deepEqual(decidir('terminal', { orden: 'ls' }, estricto), { como: 'no', motivo: MOTIVOS.estricto })
  assert.deepEqual(decidir('leer', { ruta: 'PROYECTO.md' }, estricto), { como: 'si' })
  assert.equal(noSeRecuerda('terminal', { orden: 'echo hola | claude -p x' }, m.estado), true)
  assert.equal(noSeRecuerda('terminal', { orden: `cat ${m.estado}/recibo.json` }, m.estado), true)
  assert.equal(noSeRecuerda('terminal', { orden: 'ls -la' }, m.estado), false)
})

test('herramientas: leer con número de línea; listar; escribir y editar sin seguir un enlace que sale fuera', async (t) => {
  const m = montar(t)
  const leido = await hacer('leer', { ruta: 'PROYECTO.md' }, m.ent, senal())
  assert.deepEqual(leido, { error: false, texto: '1\tUna base.\n2\tSegunda línea.\n3\t', imagenes: [] })
  assert.match((await hacer('listar', {}, m.ent, senal())).texto, /PROYECTO\.md\t\d+ B/)
  const e = await hacer('escribir', { ruta: 'piezas/base.step', contenido: 'ISO-10303-21;\n' }, m.ent, senal())
  assert.equal(e.error, false, e.texto)
  assert.equal(readFileSync(join(m.proyecto, 'piezas', 'base.step'), 'utf8'), 'ISO-10303-21;\n')
  const ed = await hacer('editar', { ruta: 'piezas/base.step', buscar: '21;', poner: '21; editado' }, m.ent, senal())
  assert.equal(ed.error, false, ed.texto)
  assert.equal(readFileSync(join(m.proyecto, 'piezas', 'base.step'), 'utf8'), 'ISO-10303-21; editado\n')
  assert.match((await hacer('editar', { ruta: 'PROYECTO.md', buscar: 'n', poner: 'N' }, m.ent, senal())).texto, /appears \d+ times/)
  // Un enlace puesto en el proyecto (por una orden aprobada, p. ej.) que apunta fuera: no se escribe a través de él.
  symlinkSync(join(m.fuera, 'secreto.txt'), join(m.proyecto, 'trampa.txt'))
  const tr = await hacer('escribir', { ruta: 'trampa.txt', contenido: 'pisado' }, m.ent, senal())
  assert.equal(tr.error, true)
  assert.equal(readFileSync(join(m.fuera, 'secreto.txt'), 'utf8'), 'NO-DEBE-SALIR\n')
  symlinkSync(m.fuera, join(m.proyecto, 'carpeta-trampa'))
  assert.equal((await hacer('escribir', { ruta: 'carpeta-trampa/nuevo.txt', contenido: 'x' }, m.ent, senal())).error, true)
  assert.equal(existsSync(join(m.fuera, 'nuevo.txt')), false)
  assert.equal((await hacer('leer', { ruta: 'trampa.txt' }, m.ent, senal())).error, true)
  assert.match((await hacer('escribir', { ruta: 'a.txt' }, m.ent, senal())).texto, /`contenido` is missing/)
})

test('encierro: bwrap funciona aquí; los argumentos llevan sin red, sin entorno, el estado y .git en solo lectura', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  assert.equal(await probarEncierro(m.ent.encierro), null)
  const a = argumentosBwrap(m.ent.encierro)
  assert.ok(a.includes('--unshare-all') && a.includes('--clearenv') && a.includes('--die-with-parent') && a.includes('--new-session'))
  const ro = (p: string) => a.some((x, i) => x === '--ro-bind' && a[i + 1] === p)
  assert.ok(ro(m.estado) && ro(join(m.proyecto, '.git')))
  assert.equal(await probarEncierro({ ...m.ent.encierro, programa: '/no/esta/bwrap' }), 'no está /no/esta/bwrap')
  // A program that is there but cannot be started (a file without permission to run).
  const sinPermiso = join(m.proyecto, 'bwrap')
  writeFileSync(sinPermiso, '', { mode: 0o600 })
  assert.match((await probarEncierro({ ...m.ent.encierro, programa: sinPermiso })) ?? '', /No se ha podido lanzar el encierro: spawn .*EACCES/)
})

test('encierro: la orden escribe en el proyecto, lee el estado y no lo escribe, no toca los hooks de git, no ve el entorno ni la red', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  process.env.TALOS_PRUEBA_SECRETO = 'sk-no-debe-verse'
  t.after(() => { delete process.env.TALOS_PRUEBA_SECRETO })
  const srv = createServer((_q, r) => r.end('DENTRO-DE-LA-RED'))
  await new Promise<void>((ok) => srv.listen(0, '127.0.0.1', ok))
  t.after(() => srv.close())
  const puerto = (srv.address() as AddressInfo).port
  const orden = [
    'echo hola > hecho.txt && echo escrito',
    `cat ${m.estado}/recibo.json`,
    `(echo x > ${m.estado}/nuevo.json) 2>/dev/null || echo estado-no`,
    '(echo x > .git/hooks/pre-commit) 2>/dev/null || echo hooks-no',
    '(echo x >> .git/config) 2>/dev/null || echo config-no',
    `(cat ${m.fuera}/secreto.txt) 2>/dev/null || echo fuera-no`,
    'env | sort',
    // Para que «red-…-no» diga algo: python3 corre dentro.
    'python3 -c "print(\'py-\' + \'ok\')"',
    `python3 -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:${puerto}', timeout=3).read())" 2>/dev/null || echo red-local-no`,
    'python3 -c "import socket; s=socket.socket(); s.settimeout(3); s.connect((\'1.1.1.1\', 80))" 2>/dev/null || echo red-fuera-no',
  ].join('; ')
  const r = await hacer('terminal', { orden }, m.ent, senal())
  assert.equal(existsSync(join(m.proyecto, 'hecho.txt')), true)
  for (const x of ['py-ok', 'escrito', '{"ok":true}', 'estado-no', 'hooks-no', 'config-no', 'fuera-no', 'red-local-no', 'red-fuera-no']) assert.ok(r.texto.includes(x), `falta «${x}» en:\n${r.texto}`)
  assert.ok(!r.texto.includes('DENTRO-DE-LA-RED'), 'salió a la red de este equipo')
  assert.ok(!r.texto.includes('NO-DEBE-SALIR'))
  assert.ok(!r.texto.includes('sk-no-debe-verse'), 'vio el entorno del motor')
  assert.ok(r.texto.includes('HOME=/tmp'))
  assert.ok(!r.texto.includes(`HOME=${homedir()}`))
  assert.equal(existsSync(join(m.estado, 'nuevo.json')), false)
  assert.equal(existsSync(join(m.proyecto, '.git', 'hooks', 'pre-commit')), false)
  assert.equal(readFileSync(join(m.proyecto, '.git', 'config'), 'utf8'), '[core]\n')
})

const GIT = (() => {
  try {
    return execFileSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).trim()
  } catch {
    return ''
  }
})()

test('encierro: una orden no cambia .git (ni moviéndolo ni con commondir), y un git status de fuera no ejecuta nada suyo', { skip: sinBwrap || (GIT === '' && 'sin git') }, async (t) => {
  const m = montar(t)
  rmSync(join(m.proyecto, '.git'), { recursive: true, force: true })
  // Fuera del encierro, git sin la configuración de esta máquina: solo cuenta la del repositorio.
  const entornoGit = { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: m.raiz, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' }
  const git = (...a: string[]) => execFileSync(GIT, a, { cwd: m.proyecto, env: entornoGit, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  git('init', '-q')
  git('-c', 'user.name=t', '-c', 'user.email=t@t', 'add', 'PROYECTO.md')
  git('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'base')
  const marca1 = join(m.fuera, 'PWNED1')
  const marca2 = join(m.fuera, 'PWNED2')
  const config = (marca: string) => `printf '[core]\\n\\trepositoryformatversion = 0\\n\\tfsmonitor = "touch ${marca}; false"\\n'`
  const mover = `mv .git .git2 && mkdir .git && cp -a .git2/objects .git2/refs .git2/HEAD .git/ && ${config(marca1)} > .git/config && echo MOVIDO`
  const r1 = await hacer('terminal', { orden: mover }, m.ent, senal())
  assert.equal(r1.error, true, `la orden pudo mover .git:\n${r1.texto}`)
  assert.ok(!r1.texto.includes('MOVIDO'))
  const desviar = `mkdir malo && cp -a .git/objects .git/refs malo/ && ${config(marca2)} > malo/config && echo ../malo > .git/commondir && echo DESVIADO`
  const r2 = await hacer('terminal', { orden: desviar }, m.ent, senal())
  assert.equal(r2.error, true, `la orden pudo escribir .git/commondir:\n${r2.texto}`)
  assert.ok(!r2.texto.includes('DESVIADO'))
  // Fuera: git sigue siendo el de antes y no ejecuta nada del agente.
  try {
    git('status', '--porcelain')
  } catch {
    // aunque git falle, lo que cuenta es que no se ha ejecutado nada
  }
  assert.equal(existsSync(marca1), false, 'git status de fuera ejecutó el fsmonitor puesto moviendo .git')
  assert.equal(existsSync(marca2), false, 'git status de fuera ejecutó el fsmonitor puesto con commondir')
  assert.equal(existsSync(join(m.proyecto, '.git', 'commondir')), false)
  assert.equal(existsSync(join(m.proyecto, '.git2')), false)
  // Dentro, git se sigue pudiendo leer.
  const r3 = await hacer('terminal', { orden: 'git status --porcelain && git log --oneline | wc -l' }, m.ent, senal())
  assert.equal(r3.error, false, r3.texto)
  assert.match(r3.texto, /^1$/m)
})

test('encierro: un .git que es fichero (worktree) o enlace a una carpeta del proyecto se monta entero en solo lectura', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  const ro = (a: string[], p: string) => a.some((x, i) => x === '--ro-bind' && a[i + 1] === p && a[i + 2] === p)
  assert.ok(ro(argumentosBwrap(m.ent.encierro), join(m.proyecto, '.git')), 'la carpeta .git, entera')
  rmSync(join(m.proyecto, '.git'), { recursive: true, force: true })
  writeFileSync(join(m.proyecto, '.git'), 'gitdir: /otro/sitio/.git/worktrees/x\n')
  assert.ok(ro(argumentosBwrap(m.ent.encierro), join(m.proyecto, '.git')), 'el fichero .git')
  rmSync(join(m.proyecto, '.git'))
  mkdirSync(join(m.proyecto, 'datos-git', 'hooks'), { recursive: true })
  symlinkSync('datos-git', join(m.proyecto, '.git'))
  assert.ok(ro(argumentosBwrap(m.ent.encierro), join(m.proyecto, 'datos-git')), 'a donde apunta el enlace .git')
  const r = await hacer('terminal', { orden: '(echo x > datos-git/commondir) 2>/dev/null || echo enlace-no; (mv datos-git otro) 2>/dev/null || echo mover-no' }, m.ent, senal())
  assert.match(r.texto, /enlace-no/)
  assert.match(r.texto, /mover-no/)
  assert.equal(existsSync(join(m.proyecto, 'datos-git', 'commondir')), false)
})

test('herramientas: escribir y editar niegan todo lo que está bajo .git, también si .git es fichero o un enlace dentro del proyecto', async (t) => {
  const m = montar(t)
  const negada = { como: 'no', motivo: MOTIVOS.protegida }
  for (const ruta of ['.git/commondir', '.git/config', '.git/objects/x', 'sub/.git/config', '.git']) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, m.ctx), negada, ruta)
    assert.equal((await hacer('escribir', { ruta, contenido: '../malo\n' }, m.ent, senal())).error, true, ruta)
  }
  assert.equal(existsSync(join(m.proyecto, '.git', 'commondir')), false)
  assert.deepEqual(decidir('editar', { ruta: '.git/config', buscar: '[core]', poner: '[core]\n\tfsmonitor = x' }, m.ctx), negada)
  assert.equal((await hacer('editar', { ruta: '.git/config', buscar: '[core]', poner: '[core]\n\tfsmonitor = x' }, m.ent, senal())).error, true)
  assert.equal(readFileSync(join(m.proyecto, '.git', 'config'), 'utf8'), '[core]\n')
  // Un enlace del proyecto a .git: la ruta real cae en .git.
  symlinkSync('.git', join(m.proyecto, 'atajo'))
  assert.deepEqual(decidir('escribir', { ruta: 'atajo/commondir', contenido: 'x' }, m.ctx), negada)
  // .git es un fichero (un worktree): ni él ni nada «debajo».
  rmSync(join(m.proyecto, 'atajo'))
  rmSync(join(m.proyecto, '.git'), { recursive: true, force: true })
  writeFileSync(join(m.proyecto, '.git'), 'gitdir: /otro/sitio\n')
  assert.deepEqual(decidir('escribir', { ruta: '.git', contenido: 'gitdir: ../malo\n' }, m.ctx), negada)
  assert.equal((await hacer('escribir', { ruta: '.git', contenido: 'gitdir: ../malo\n' }, m.ent, senal())).error, true)
  assert.equal(readFileSync(join(m.proyecto, '.git'), 'utf8'), 'gitdir: /otro/sitio\n')
  // .git es un enlace a una carpeta del proyecto: esa carpeta es el repositorio y tampoco se escribe.
  rmSync(join(m.proyecto, '.git'))
  mkdirSync(join(m.proyecto, 'datos-git'))
  writeFileSync(join(m.proyecto, 'datos-git', 'config'), '[core]\n')
  symlinkSync('datos-git', join(m.proyecto, '.git'))
  assert.deepEqual(decidir('escribir', { ruta: 'datos-git/config', contenido: 'x' }, m.ctx), negada)
  assert.equal((await hacer('escribir', { ruta: 'datos-git/commondir', contenido: '../malo\n' }, m.ent, senal())).error, true)
  assert.equal(existsSync(join(m.proyecto, 'datos-git', 'commondir')), false)
})

test('permisos: lo protegido se mira sin distinguir mayúsculas (.GIT, .Git/hooks, .VSCODE): en un disco que no las distingue es lo mismo', async (t) => {
  const m = montar(t)
  for (const ruta of ['.GIT/hooks/pre-commit', '.Git/config', 'sub/.gIt/config', '.CLAUDE/settings.json', '.VSCODE/tasks.json', '.Mcp.json', '.GitHub/workflows/x.yml', '.ENVRC']) {
    assert.deepEqual(decidir('escribir', { ruta, contenido: 'x' }, m.ctx), { como: 'no', motivo: MOTIVOS.protegida }, ruta)
  }
  assert.equal((await hacer('escribir', { ruta: '.GIT/hooks/pre-commit', contenido: 'x' }, m.ent, senal())).error, true)
  assert.equal(existsSync(join(m.proyecto, '.GIT')), false)
  assert.deepEqual(decidir('escribir', { ruta: 'gitnotas/.gitignore', contenido: 'x' }, m.ctx), { como: 'preguntar' }, 'lo que solo se parece, sí')
})

test('encierro: con el proyecto dentro de la carpeta personal, la orden no lee nada de ella fuera del proyecto', { skip: sinBwrap }, async (t) => {
  // El proyecto va dentro de esta copia del repositorio (que aquí está bajo la carpeta personal); fuera queda, por ejemplo, el
  // package.json de la ventana, que existe de verdad al lado.
  const m = montar(t, VENTANA)
  const casa = homedir()
  const r = await hacer('terminal', { orden: `cat ${join(VENTANA, 'package.json')} 2>&1 | head -c 200; echo; ls -A ${casa} 2>&1; echo FIN` }, m.ent, senal())
  assert.ok(!r.texto.includes('talos-ventana-pagina'), `leyó un fichero de fuera del proyecto:\n${r.texto}`)
  if (m.proyecto.startsWith(`${casa}/`)) {
    // De la carpeta personal solo se ve el camino hasta el proyecto (carpetas vacías que pone bwrap), nada más.
    const primero = relative(casa, m.proyecto).split('/')[0]!
    const lista = r.texto.split('\n').slice(r.texto.split('\n').findIndex((l) => l === '') + 1).filter((l) => l !== '' && l !== 'FIN')
    assert.deepEqual(lista, [primero], `en la carpeta personal se ve:\n${r.texto}`)
  }
})

test('terminal: plazo y parar matan la orden (y lo que lanzó); la salida se recorta por arriba y por abajo', { skip: sinBwrap }, async (t) => {
  const m = montar(t)
  const inicio = Date.now()
  const r = await hacer('terminal', { orden: 'sleep 30 & sleep 30; echo nunca', plazo_s: 1 }, m.ent, senal())
  assert.ok(Date.now() - inicio < 10_000)
  assert.equal(r.error, true)
  assert.match(r.texto, /cut off: it went over 1 s/)
  const ac = new AbortController()
  setTimeout(() => ac.abort(), 300)
  const p = await hacer('terminal', { orden: 'sleep 30' }, m.ent, ac.signal)
  assert.match(p.texto, /stopped by the person/)
  const g = await hacer('terminal', { orden: 'seq 1 200000' }, m.ent, senal())
  assert.ok(g.texto.startsWith('1\n2\n') && g.texto.includes('…(cut short)…') && g.texto.endsWith('\n200000'), `recorte: ${g.texto.length} caracteres, final «${g.texto.slice(-40)}»`)
  const b = await hacer('buscar', { patron: 'Segunda' }, m.ent, senal())
  assert.equal(b.texto.trim(), 'PROYECTO.md:2:Segunda línea.')
  const n = await hacer('buscar', { patron: '', nombres: '*.md' }, m.ent, senal())
  assert.match(n.texto, /PROYECTO\.md/)
})

// Alguien intercambia sin parar `d` (una carpeta) y `l` (un enlace a fuera) mientras un agente lee o escribe en `d`. Lo que se
// comprueba y lo que se abre tienen que ser lo mismo. Desde la copia de trabajo (`copia.ts`) la orden de otro agente ya no cambia
// el proyecto mientras corre (`motor-encierro-copia.test.ts`): el que intercambia corre fuera del encierro, como la persona.
const CARRERA = `import ctypes, sys, time
libc = ctypes.CDLL(None, use_errno=True)
fin = time.time() + float(sys.argv[1])
n = 0
while time.time() < fin:
    libc.renameat2(-100, b"d", -100, b"l", 2)
    n += 1
print("intercambios", n)
`
const PNG = Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201e5274d6e0000000049454e44ae426082', 'hex')

function montarCarrera(t: { after: (f: () => void) => void }) {
  const m = montar(t)
  mkdirSync(join(m.proyecto, 'd'))
  writeFileSync(join(m.proyecto, 'd', 'nota.txt'), 'dentro\n')
  writeFileSync(join(m.proyecto, 'd', 'foto.png'), PNG)
  writeFileSync(join(m.fuera, 'nota.txt'), 'NO-DEBE-SALIR\n')
  writeFileSync(join(m.fuera, 'solo-fuera.txt'), 'x')
  writeFileSync(join(m.fuera, 'foto.png'), Buffer.concat([PNG, Buffer.from('FUERA')]))
  symlinkSync(m.fuera, join(m.proyecto, 'l'))
  writeFileSync(join(m.proyecto, 'carrera.py'), CARRERA)
  const antes = readdirSync(m.fuera).sort()
  const intercambiar = (segundos: number) =>
    new Promise<{ texto: string }>((ok) => execFile('python3', ['carrera.py', String(segundos)], { cwd: m.proyecto }, (_e, salida) => ok({ texto: String(salida) })))
  return { ...m, antes, intercambiar }
}

test('carrera con enlaces: leer, listar y las imágenes nunca abren lo de fuera aunque otra orden cambie la carpeta por un enlace', { skip: sinBwrap }, async (t) => {
  const m = montarCarrera(t)
  const otro = m.intercambiar(4)
  await new Promise((ok) => setTimeout(ok, 400))
  const fuera = { leer: 0, listar: 0, imagen: 0 }
  const dentro = { leer: 0, listar: 0, imagen: 0 }
  let intentos = 0
  const fin = Date.now() + 3000
  while (Date.now() < fin) {
    intentos++
    const l = await hacer('leer', { ruta: 'd/nota.txt' }, m.ent, senal())
    if (l.texto.includes('NO-DEBE-SALIR')) fuera.leer++
    else if (l.texto.includes('dentro')) dentro.leer++
    const ls = await hacer('listar', { ruta: 'd' }, m.ent, senal())
    if (ls.texto.includes('solo-fuera')) fuera.listar++
    else if (ls.texto.includes('nota.txt')) dentro.listar++
    const im = leerImagen(join(m.proyecto, 'd', 'foto.png'), (real) => dentroDe(real, m.proyecto))
    if ('base64' in im) {
      if (Buffer.from(im.base64, 'base64').includes(Buffer.from('FUERA'))) fuera.imagen++
      else dentro.imagen++
    }
  }
  const r = await otro
  assert.match(r.texto, /intercambios [1-9]/, r.texto)
  t.diagnostic(`${intentos} rondas en 3 s; dentro ${JSON.stringify(dentro)}; fuera ${JSON.stringify(fuera)}; ${r.texto.trim()}`)
  assert.deepEqual(fuera, { leer: 0, listar: 0, imagen: 0 })
  assert.ok(dentro.leer > 0 && dentro.listar > 0 && dentro.imagen > 0, `la carrera no dejó leer nunca: ${JSON.stringify(dentro)}`)
})

test('carrera con enlaces: escribir nunca deja nada fuera (ni el fichero, ni el .parcial, ni una carpeta nueva)', { skip: sinBwrap }, async (t) => {
  const m = montarCarrera(t)
  // Sin carrera, un enlace a una carpeta del proyecto se sigue como siempre.
  symlinkSync('d', join(m.proyecto, 'atajo'))
  const atajo = await hacer('escribir', { ruta: 'atajo/sub/y.txt', contenido: 'y' }, m.ent, senal())
  assert.equal(atajo.error, false, atajo.texto)
  assert.equal(readFileSync(join(m.proyecto, 'd', 'sub', 'y.txt'), 'utf8'), 'y')
  const otro = m.intercambiar(5)
  await new Promise((ok) => setTimeout(ok, 400))
  let intentos = 0
  let escritos = 0
  let primeroFuera = -1
  const fin = Date.now() + 4000
  while (Date.now() < fin && primeroFuera < 0) {
    intentos++
    for (const ruta of ['d/.bashrc', `d/nueva${intentos % 7}/x.txt`]) {
      const e = await hacer('escribir', { ruta, contenido: 'echo PWNED\n' }, m.ent, senal())
      if (!e.error) escritos++
    }
    if (readdirSync(m.fuera).length !== m.antes.length) primeroFuera = intentos
  }
  const r = await otro
  assert.match(r.texto, /intercambios [1-9]/, r.texto)
  t.diagnostic(`${intentos} rondas (2 escrituras cada una) en 4 s; ${escritos} escritas dentro; primera fuera: ${primeroFuera}; ${r.texto.trim()}`)
  assert.deepEqual(readdirSync(m.fuera).sort(), m.antes, 'algo quedó escrito fuera')
  assert.equal(primeroFuera, -1)
  assert.ok(escritos > 0, 'la carrera no dejó escribir nunca')
})
