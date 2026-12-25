// Lo que decide la app empaquetada (AppImage y .deb) sin tocar nada de fuera: qué servicio lanza, qué dice si el de
// dentro falta o no se puede ejecutar, y que no arranca sin el aislamiento de Chromium.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import {
  avisoSinAislamiento, BANDERAS_SIN_AISLAMIENTO, elegirServicio, entornoSinMontaje, falloServicioPropio, leerAislamiento,
  motivoSinAislamiento, nombrePerfilAppImage, ordenDeTerminal, ordenPerfilAppImage, perfilApparmor, pidePerfilApparmor, pideSinAislamiento, queQuitaElAislamiento,
  VARIABLES_SIN_AISLAMIENTO, type Equipo,
} from '../../electron/arranque.ts'
import { tEn } from '../../src/idioma/idioma.ts'

const VERSION = (JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'package.json'), 'utf8')) as { version: string }).version
const RECURSOS = '/tmp/.mount_TALOS a ñ/resources'

test('empaquetada y sin --server ni TALOS_APP_BIN, lanza el servicio que va en sus recursos', () => {
  assert.deepEqual(elegirServicio(null, true, RECURSOS), { ruta: join(RECURSOS, 'talos-ventana'), deLaApp: true })
})

test('--server (o la variable, que ya viene en el mismo campo) sigue mandando aunque la app esté empaquetada', () => {
  assert.deepEqual(elegirServicio('/otro/talos-ventana', true, RECURSOS), { ruta: '/otro/talos-ventana', deLaApp: false })
  assert.deepEqual(elegirServicio('/otro/talos-ventana', false, RECURSOS), { ruta: '/otro/talos-ventana', deLaApp: false })
})

test('sin empaquetar y sin --server no se inventa ningún servicio (como hasta ahora: la ventana pide la ruta)', () => {
  assert.equal(elegirServicio(null, false, RECURSOS), null)
  // Una carpeta de recursos vacía (no debería pasar en Electron) tampoco da una ruta relativa.
  assert.equal(elegirServicio(null, true, ''), null)
})

test('en el paquete, una palabra suelta al principio es una orden de la terminal; lo demás abre la ventana', () => {
  assert.deepEqual(ordenDeTerminal(['/x/talos', 'preparar', '--yes'], true), ['preparar', '--yes'])
  // El lanzador del AppImage añade --no-sandbox donde `unshare` no va.
  assert.deepEqual(ordenDeTerminal(['/x/talos', '--no-sandbox', 'revisar'], true), ['revisar'])
  assert.deepEqual(ordenDeTerminal(['/x/talos', 'prints', 'a.json'], true), ['prints', 'a.json'])
  for (const a of [[], ['--project', '/p'], ['/un/proyecto'], ['--apparmor-profile']]) assert.equal(ordenDeTerminal(['/x/talos', ...a], true), null, a.join(' '))
  assert.equal(ordenDeTerminal(['electron', '.', 'preparar'], false), null)
})

test('lo que sale del AppImage no se lleva las carpetas de su montaje', () => {
  const m = '/tmp/.mount_TALOSx'
  const env = { APPDIR: m, PATH: `${m}:${m}/usr/sbin:/usr/bin`, LD_LIBRARY_PATH: `${m}/usr/lib:`, HOME: '/h' }
  assert.deepEqual(entornoSinMontaje(env), { APPDIR: m, PATH: '/usr/bin', HOME: '/h' })
  assert.deepEqual(entornoSinMontaje({ PATH: '/usr/bin', LD_LIBRARY_PATH: '/mio' }), { PATH: '/usr/bin', LD_LIBRARY_PATH: '/mio' })
})

test('si falta el servicio de dentro, la ventana lo dice en llano y con la ruta, y pide volver a instalar', () => {
  const ruta = join(RECURSOS, 'talos-ventana')
  const f = falloServicioPropio('ENOENT', ruta, `spawn ${ruta} ENOENT`)
  assert.equal(f.codigo, 'sin_programa')
  assert.match(f.texto, /^Falta el programa del servicio que va dentro de TALOS/)
  assert.ok(f.texto.includes(ruta), f.texto)
  assert.match(f.texto, /instala/)
  assert.ok(!f.texto.includes('spawn'), 'sin la jerga de Node')
})

test('si el servicio de dentro no tiene permiso de ejecución, no se dice «no se encuentra»: se dice que no se puede ejecutar', () => {
  const ruta = join(RECURSOS, 'talos-ventana')
  const f = falloServicioPropio('EACCES', ruta, `spawn ${ruta} EACCES`)
  assert.equal(f.codigo, 'no_arranca')
  assert.match(f.texto, /no se puede ejecutar/)
  assert.ok(f.texto.includes(ruta), f.texto)
  assert.ok(!f.texto.includes('spawn'), 'sin la jerga de Node')
})

test('cualquier otro fallo al lanzar el de dentro se dice con lo que contestó el sistema', () => {
  const f = falloServicioPropio('E2BIG', '/r/talos-ventana', 'spawn E2BIG')
  assert.equal(f.codigo, 'no_arranca')
  assert.ok(f.texto.includes('/r/talos-ventana') && f.texto.includes('E2BIG'), f.texto)
  assert.equal(falloServicioPropio(undefined, '/r/talos-ventana', 'raro').codigo, 'no_arranca')
})

test('--no-sandbox (como lo lee Chromium: uno o dos guiones, con o sin valor) o ELECTRON_DISABLE_SANDBOX piden quitar el aislamiento', () => {
  for (const a of ['--no-sandbox', '-no-sandbox', '--no-sandbox=1', '--no-sandbox=']) assert.equal(pideSinAislamiento(['/opt/TALOS/talos', a], {}), true, a)
  assert.equal(pideSinAislamiento(['/opt/TALOS/talos'], { ELECTRON_DISABLE_SANDBOX: '1' }), true)
  assert.equal(pideSinAislamiento(['/opt/TALOS/talos'], { ELECTRON_DISABLE_SANDBOX: '' }), false)
  for (const a of ['--no-sandboxes', '--sandbox', '--project', '/p/--no-sandbox', 'no-sandbox']) assert.equal(pideSinAislamiento(['/opt/TALOS/talos', a], {}), false, a)
  assert.equal(pideSinAislamiento([], {}), false)
})

test('la lista de banderas y variables que quitan o rebajan el aislamiento es esta: quitar una, aquí se ve', () => {
  // Escrita a mano, no sacada del fuente: las demás pruebas recorren la lista del fuente y no notarían que falte una.
  assert.deepEqual([...BANDERAS_SIN_AISLAMIENTO].sort(), [
    'allow-sandbox-debugging', 'browser-subprocess-path', 'disable-gpu-sandbox', 'disable-namespace-sandbox', 'disable-seccomp-filter-sandbox',
    'disable-setuid-sandbox', 'gpu-launcher', 'in-process-gpu', 'no-sandbox', 'no-zygote', 'no-zygote-sandbox', 'renderer-cmd-prefix',
    'single-process', 'utility-cmd-prefix', 'zygote-cmd-prefix',
  ])
  assert.deepEqual([...VARIABLES_SIN_AISLAMIENTO].sort(), ['CHROME_SANDBOX_DEBUGGING', 'ELECTRON_DISABLE_SANDBOX'])
})

test('cada bandera de Chromium que quita o rebaja el aislamiento se dice por su nombre; sin ninguna, nada', () => {
  const sinNada = queQuitaElAislamiento(() => false, ['/opt/TALOS/talos', '--project', '/p'], {})
  assert.deepEqual(sinNada, [])
  for (const b of BANDERAS_SIN_AISLAMIENTO) {
    assert.deepEqual(queQuitaElAislamiento((x) => x === b, ['/opt/TALOS/talos'], {}), [`--${b}`], b)
  }
  // Dos a la vez: las dos.
  assert.deepEqual(queQuitaElAislamiento((x) => x === 'in-process-gpu' || x === 'disable-gpu-sandbox', [], {}), ['--disable-gpu-sandbox', '--in-process-gpu'])
  // --no-sandbox en argv aunque Chromium no lo cuente como bandera (tras `--`): se dice igual, una vez.
  assert.deepEqual(queQuitaElAislamiento(() => false, ['/t/talos', '--', '--no-sandbox'], {}), ['--no-sandbox'])
  assert.deepEqual(queQuitaElAislamiento((x) => x === 'no-sandbox', ['/t/talos', '--no-sandbox'], {}), ['--no-sandbox'])
  // Las variables cuentan aunque estén vacías (Electron mira si existen).
  assert.deepEqual(queQuitaElAislamiento(() => false, [], { ELECTRON_DISABLE_SANDBOX: '' }), ['ELECTRON_DISABLE_SANDBOX'])
  assert.deepEqual(queQuitaElAislamiento(() => false, [], { CHROME_SANDBOX_DEBUGGING: '1' }), ['CHROME_SANDBOX_DEBUGGING'])
})

/** /proc/<pid>/status de verdad: tabuladores, y Seccomp_filters justo debajo de Seccomp. */
const status = (seccomp: string, nnp: string) => [
  'Name:\ttalos', 'Umask:\t0002', 'State:\tS (sleeping)', 'Tgid:\t317749', 'Pid:\t317749', 'PPid:\t317700', 'Uid:\t1000\t1000\t1000\t1000',
  'CapEff:\t0000000000000000', `NoNewPrivs:\t${nnp}`, `Seccomp:\t${seccomp}`, 'Seccomp_filters:\t3', 'Speculation_Store_Bypass:\tthread vulnerable', '',
].join('\n')

test('lo que dice /proc/<pid>/status del aislamiento: Seccomp y NoNewPrivs; sin fichero o raro, sin dato', () => {
  assert.deepEqual(leerAislamiento(status('2', '1')), { seccomp: 2, noNewPrivs: 1 })
  assert.deepEqual(leerAislamiento(status('0', '1')), { seccomp: 0, noNewPrivs: 1 })
  assert.deepEqual(leerAislamiento(''), { seccomp: null, noNewPrivs: null })
  assert.deepEqual(leerAislamiento('Seccomp_filters:\t2\nNoNewPrivs:\tx\n'), { seccomp: null, noNewPrivs: null })
})

test('la comprobación en positivo: solo vale la página con Seccomp 2 y NoNewPrivs 1 y un proceso de dibujo aparte que no gana privilegios', () => {
  const bien = { seccomp: 2, noNewPrivs: 1 }
  const dibujo = { seccomp: 0, noNewPrivs: 1 }
  assert.equal(motivoSinAislamiento(bien, [dibujo]), null)
  assert.match(motivoSinAislamiento({ seccomp: 0, noNewPrivs: 1 }, [dibujo])!, /Seccomp 0 y NoNewPrivs 1/)
  assert.match(motivoSinAislamiento({ seccomp: 2, noNewPrivs: 0 }, [dibujo])!, /NoNewPrivs 0/)
  assert.match(motivoSinAislamiento({ seccomp: null, noNewPrivs: null }, [dibujo])!, /sin dato/)
  // --in-process-gpu: no hay proceso de dibujo; --disable-gpu-sandbox: lo hay pero puede ganar privilegios.
  assert.match(motivoSinAislamiento(bien, [])!, /No hay proceso de dibujo aparte/)
  assert.match(motivoSinAislamiento(bien, [{ seccomp: 0, noNewPrivs: 0 }])!, /proceso de dibujo corre con NoNewPrivs 0/)
})

test('la salida de errores empieza siempre por la misma frase, corta y sin culpar a nadie, en el idioma de la ventana', () => {
  assert.equal(tEn('es', 'principal.aisl.primera'), 'TALOS no se abre sin el aislamiento de Chromium.')
  assert.equal(tEn('en', 'principal.aisl.primera'), "TALOS won't open without Chromium's sandbox.")
})

test('aviso con una bandera que quita el aislamiento (también en el AppImage): dice cuál y que se abra sin ella, sin órdenes', () => {
  for (const appimage of [null, APPIMAGE]) {
    const a = avisoSinAislamiento({ appimage, version: VERSION, quita: ['--disable-seccomp-filter-sandbox'], motivo: null, equipo: UBUNTU_24 })
    assert.deepEqual(a.ordenes, [])
    assert.match(a.detalle, /con --disable-seccomp-filter-sandbox, que quita o rebaja el aislamiento\. Ábrelo sin esa opción\./)
    assert.doesNotMatch(`${a.mensaje}\n${a.detalle}`, /AppArmor|apt install/)
  }
  const dos = avisoSinAislamiento({ appimage: null, version: VERSION, quita: ['--in-process-gpu', 'ELECTRON_DISABLE_SANDBOX'], motivo: null, equipo: null })
  assert.match(dos.detalle, /con --in-process-gpu y la variable ELECTRON_DISABLE_SANDBOX, que quitan o rebajan el aislamiento\. Ábrelo sin esas opciones\./)
})

test('aviso cuando la comprobación en positivo no pasa: dice qué se vio, sin órdenes', () => {
  const a = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: [], motivo: 'La página corre con Seccomp 0 y NoNewPrivs 1 (hacen falta 2 y 1).', equipo: UBUNTU_24 })
  assert.deepEqual(a.ordenes, [])
  assert.match(a.mensaje, /no ha arrancado con el aislamiento/)
  assert.match(a.detalle, /^La página corre con Seccomp 0/)
})

const APPIMAGE = `/home/ana/Descargas/TALOS-${VERSION}-x86_64.AppImage`
/** Ubuntu 24.04 de serie, como lo ve el aviso (probado en la máquina: `unshare -Ur true` falla, sysctl a 1). */
const UBUNTU_24: Equipo = { espaciosDeNombres: false, appArmorRestringe: true, apt: true, apparmorParser: true }

test('--apparmor-profile se pide con la bandera exacta, en cualquier sitio de la línea de órdenes', () => {
  assert.equal(pidePerfilApparmor(['/tmp/.mount_TALOS/talos', '--no-sandbox', '--apparmor-profile']), true)
  for (const a of ['--apparmor-profile=1', '-perfil-apparmor', '--perfil', 'perfil-apparmor']) assert.equal(pidePerfilApparmor(['/t/talos', a]), false, a)
})

test('the flags of the AppImage that the README names are the ones it understands', () => {
  const readme = readFileSync(new URL('../../README.md', import.meta.url), 'utf8')
  const flags = [...readme.matchAll(/`TALOS….AppImage (--[a-z-]+)`/g)].map((m) => m[1]!)
  assert.ok(flags.length > 0)
  for (const f of flags) assert.equal(pidePerfilApparmor(['/t/talos', f]), true, f)
})

test('el perfil del AppImage lleva su ruta y solo da permiso de crear espacios de nombres, con un nombre propio de esa ruta', () => {
  const r = perfilApparmor(APPIMAGE)
  assert.ok(!('error' in r), JSON.stringify(r))
  assert.equal(r.nombre, nombrePerfilAppImage(APPIMAGE))
  assert.match(r.nombre, /^talos-appimage-[0-9a-f]{10}$/)
  assert.equal(r.texto, [
    'abi <abi/4.0>,',
    'include <tunables/global>',
    '',
    '# From TALOS: lets the AppImage at this path use the Chromium sandbox.',
    `profile ${r.nombre} "${APPIMAGE}" flags=(unconfined) {`,
    '  userns,',
    '}',
    '',
  ].join('\n'))
  assert.notEqual(nombrePerfilAppImage('/otra/TALOS.AppImage'), r.nombre, 'otra ruta, otro perfil (no se pisan)')
})

test('en la ruta del perfil, espacios y eñes van tal cual y lo que AppArmor leería como comodín o comilla va escapado', () => {
  const ruta = '/home/ana/Diseños de año/[v2] {copia} *a?^ "x" \\ y.AppImage'
  const r = perfilApparmor(ruta)
  assert.ok(!('error' in r), JSON.stringify(r))
  assert.ok(r.texto.includes('"/home/ana/Diseños de año/\\[v2\\] \\{copia\\} \\*a\\?\\^ \\"x\\" \\\\ y.AppImage"'), r.texto)
})

test('sin ruta, con ruta relativa o con caracteres de control no hay perfil: se dice por qué', () => {
  for (const mala of ['', 'TALOS.AppImage', './TALOS.AppImage', '/a/b\nc.AppImage', '/a/b\0.AppImage', '/a/\tb.AppImage', '/a/\x7fb']) {
    const r = perfilApparmor(mala)
    assert.ok('error' in r, JSON.stringify(mala))
  }
  assert.match((perfilApparmor('') as { error: string }).error, /AppImage/)
})

/** Las rutas difíciles de la revisión U9 (comodines y escapes de AppArmor, de la terminal, UTF-8, muy larga). */
const RUTAS_DIFICILES = [
  '/home/ana/1/a*b/x', '/home/ana/2/**', '/home/ana/3/a?b', '/home/ana/4/a[xy]b', '/home/ana/5/{p,q}', '/home/ana/6/@{HOME}/x',
  '/home/ana/7/a^b', '/home/ana/8/a\\b', '/home/ana/9/a"b', '/home/ana/10/a,b}#c', '/home/ana/11/x ', "/home/ana/12/a$b'c",
  '/home/ana/13/ñ\u202eé́🙂', '/home/ana/14/@HOME/x', '/home/ana/15/x\\', `/home/ana/16/${'d'.repeat(200)}/`.repeat(19).slice(0, 3990),
  "/home/ana/17/$(touch MARCA-1)/`touch MARCA-2`; touch MARCA-3 #!x/TALOS.AppImage",
]

test('la orden del perfil es una línea con sudo que lleva dentro el perfil: lo que lee root es el perfil de esa ruta, y nada de la ruta se ejecuta', () => {
  const carpeta = mkdtempSync(join(tmpdir(), 'talos-orden-'))
  try {
    // Un `sudo` de mentira delante en el PATH: guarda lo que le llega por la entrada (lo que leería `sh -c` como root).
    const bin = join(carpeta, 'bin')
    mkdirSync(bin)
    writeFileSync(join(bin, 'sudo'), `#!/bin/sh\ncat > '${join(carpeta, 'leido')}'\nprintf '%s\\n' "$@" > '${join(carpeta, 'args')}'\n`, { mode: 0o755 })
    for (const ruta of RUTAS_DIFICILES) {
      const perfil = perfilApparmor(ruta)
      assert.ok(!('error' in perfil), JSON.stringify(ruta))
      const orden = ordenPerfilAppImage(ruta)!
      assert.ok(!orden.includes('\n'), 'una sola línea')
      assert.ok(orden.startsWith("printf '%s\\n' 'abi <abi/4.0>,' "), orden.slice(0, 80))
      assert.ok(!orden.includes('--apparmor-profile'), 'no ejecuta el AppImage')
      const r = spawnSync('bash', ['-c', orden], { cwd: carpeta, env: { ...process.env, PATH: `${bin}:${process.env.PATH}` }, encoding: 'utf8' })
      assert.equal(r.status, 0, `${JSON.stringify(ruta)}: ${r.stderr}`)
      assert.equal(readFileSync(join(carpeta, 'leido'), 'utf8'), perfil.texto, JSON.stringify(ruta))
      const args = readFileSync(join(carpeta, 'args'), 'utf8')
      assert.ok(args.startsWith('sh\n-c\n'), args)
      // Se carga desde un temporal; /etc/apparmor.d solo si cargó bien, y el temporal se borra pase lo que pase.
      assert.ok(args.includes('apparmor_parser -r "$f" && install -m 644 "$f" /etc/apparmor.d/' + perfil.nombre + ';'), args)
      assert.match(args, /\[ -s "\$f" \]/)
      assert.match(args, /rm -f "\$f"/)
    }
    assert.deepEqual(readdirSync(carpeta).filter((f) => f.startsWith('MARCA')), [], 'nada de la ruta se ejecutó')
  } finally {
    rmSync(carpeta, { recursive: true, force: true })
  }
})

test('una ruta que no vale para un perfil (relativa, con saltos de línea) no da orden', () => {
  for (const mala of ['TALOS.AppImage', '/a/b\nc.AppImage', '']) assert.equal(ordenPerfilAppImage(mala), null, JSON.stringify(mala))
})

test('aviso del AppImage en Ubuntu 24.04: dice que es AppArmor, recomienda primero el .deb y da las dos órdenes para copiar', () => {
  const a = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: UBUNTU_24 })
  assert.equal(a.titulo, 'TALOS no se abre')
  assert.deepEqual(a.ordenes.map((o) => o.boton), ['Copiar la orden del .deb', 'Copiar la orden del AppImage'])
  assert.equal(a.ordenes[0]!.orden, `sudo apt install ./TALOS-${VERSION}-amd64.deb`)
  assert.equal(a.ordenes[1]!.orden, ordenPerfilAppImage(APPIMAGE))
  const todo = `${a.mensaje}\n${a.detalle}`
  for (const o of a.ordenes) assert.ok(todo.includes(o.orden), o.orden)
  assert.ok(todo.indexOf('apt install') < todo.indexOf('apparmor_parser'), 'el .deb va primero')
  assert.match(todo, /[Rr]ecomendad/)
  assert.match(todo, /cualquier programa/, 'la pega del perfil en una carpeta del usuario, dicha en llano')
  assert.match(todo, /lleva dentro el perfil/)
  assert.match(todo, /AppArmor no se lo deja/)
  assert.match(todo, /Ubuntu 24\.04/)
  assert.doesNotMatch(todo, /solo para TALOS|\bsolo\b/, 'el permiso del .deb no es «solo para TALOS» (otro programa puede usarlo a través de él)')
  assert.match(todo, /Las dos piden la contraseña/)
})

test('aviso del AppImage donde no es AppArmor lo que lo impide: no lo culpa ni da la orden del perfil; sin apt, tampoco la del .deb', () => {
  const sinAppArmor = { espaciosDeNombres: false, appArmorRestringe: false, apt: true, apparmorParser: true }
  const a = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: sinAppArmor })
  assert.deepEqual(a.ordenes.map((o) => o.orden), [`sudo apt install ./TALOS-${VERSION}-amd64.deb`])
  assert.doesNotMatch(a.detalle, /AppArmor no|Ubuntu 24|apparmor_parser|[Rr]ecomendad/)
  assert.match(a.detalle, /Este equipo no lo deja/)
  assert.match(a.detalle, /La orden pide la contraseña/)
  // Fedora y parecidos: ni apt ni AppArmor.
  const fedora = { espaciosDeNombres: false, appArmorRestringe: false, apt: false, apparmorParser: false }
  const f = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: fedora })
  assert.deepEqual(f.ordenes, [])
  assert.doesNotMatch(f.detalle, /apt|AppArmor|apparmor_parser|sudo/)
  assert.match(f.detalle, /Pide a quien administre el equipo/)
  // AppArmor restringe pero no hay apparmor_parser: solo el .deb.
  const sinParser = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: { ...UBUNTU_24, apparmorParser: false } })
  assert.deepEqual(sinParser.ordenes.map((o) => o.boton), ['Copiar la orden del .deb'])
})

test('AppImage con --no-sandbox en un equipo que sí deja crear espacios de nombres: lo puso quien lo lanzó, no el lanzador', () => {
  const a = avisoSinAislamiento({ appimage: APPIMAGE, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: { ...UBUNTU_24, espaciosDeNombres: true } })
  assert.deepEqual(a.ordenes, [])
  assert.match(a.detalle, /Lo han lanzado con --no-sandbox/)
})

test('aviso sin aislamiento fuera del AppImage (p. ej. el .deb lanzado con --no-sandbox): sin órdenes que no vienen al caso', () => {
  const a = avisoSinAislamiento({ appimage: null, version: VERSION, quita: ['--no-sandbox'], motivo: null, equipo: UBUNTU_24 })
  assert.deepEqual(a.ordenes, [])
  assert.match(`${a.mensaje}\n${a.detalle}`, /--no-sandbox/)
  assert.doesNotMatch(`${a.mensaje}\n${a.detalle}`, /apparmor_parser|apt install/)
})

/** El postrm del .deb (paquete/deb/postrm.tpl) como lo deja electron-builder, con /etc y /var dentro de `raiz`. */
function postrmEn(raiz: string): string {
  const tpl = readFileSync(join(import.meta.dirname, '..', '..', 'paquete', 'deb', 'postrm.tpl'), 'utf8')
  return tpl.replaceAll('${executable}', 'talos').replaceAll('${sanitizedProductName}', 'TALOS')
    .replaceAll('/etc/apparmor.d/', `${raiz}/etc/apparmor.d/`).replaceAll('/var/cache/apparmor/', `${raiz}/var/cache/apparmor/`)
}

test('el postrm del .deb quita el perfil de AppArmor y su copia compilada en la caché, y nada más de la caché', () => {
  const raiz = mkdtempSync(join(tmpdir(), 'talos-postrm-'))
  try {
    for (const f of ['etc/apparmor.d/talos', 'etc/apparmor.d/otro', 'var/cache/apparmor/0a1b2c3d.0/talos', 'var/cache/apparmor/0a1b2c3d.0/otro', 'var/cache/apparmor/ffee.0/talos']) {
      mkdirSync(join(raiz, f, '..'), { recursive: true })
      writeFileSync(join(raiz, f), 'x')
    }
    // Sin tocar el sistema: update-alternatives y apparmor_status de mentira (AppArmor «apagado»: no se descarga nada).
    const bin = join(raiz, 'bin')
    mkdirSync(bin)
    writeFileSync(join(bin, 'update-alternatives'), '#!/bin/sh\nexit 0\n', { mode: 0o755 })
    writeFileSync(join(bin, 'apparmor_status'), '#!/bin/sh\nexit 1\n', { mode: 0o755 })
    writeFileSync(join(raiz, 'postrm'), postrmEn(raiz))
    for (const arg of ['purge', 'remove']) {
      const r = spawnSync('bash', [join(raiz, 'postrm'), arg], { env: { ...process.env, PATH: `${bin}:${process.env.PATH}` }, encoding: 'utf8' })
      assert.equal(r.status, 0, `${arg}: ${r.stderr}`)
    }
    const quedan = (d: string) => readdirSync(join(raiz, d), { recursive: true }).map(String).sort()
    assert.deepEqual(quedan('etc/apparmor.d'), ['otro'])
    assert.deepEqual(quedan('var/cache/apparmor'), ['0a1b2c3d.0', '0a1b2c3d.0/otro', 'ffee.0'])
  } finally {
    rmSync(raiz, { recursive: true, force: true })
  }
})
