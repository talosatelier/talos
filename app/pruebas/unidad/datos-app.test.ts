// La carpeta de datos de la app (ajustes.json, recientes.json) ante lo que pasa fuera de la app: un fichero con BOM,
// una tubería o un enlace en vez del fichero, temporales que dejó un cierre a mitad, otro que lo cambió por fuera, el
// disco lleno al guardar y un lector que mira mientras se escribe. Sin Electron: las funciones del proceso principal.
import assert from 'node:assert/strict'
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import fs, { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { mock, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { DE_FABRICA, FORMATO_AJUSTES, leerAjustes } from '../../src/ajustes/forma.ts'
import { cargarAjustes, guardarCambio } from '../../electron/ajustes.ts'
import { barrerTemporales, carpetaDeAviso } from '../../electron/fichero.ts'
import { apuntarReciente, cargarRecientes, comprobarEstado } from '../../electron/proyectos.ts'

const AQUI = dirname(fileURLToPath(import.meta.url))
const ESTILO = { estilo: 'marco', ambiente: 'glaciar', intensidad: 60, marco: 'liso', idioma: 'sistema' } as const
/** Los procesos que lanza la prueba leen los textos en español, como ella. */
const EN_ESPANOL = ['--import', join(AQUI, '..', 'idioma-es.ts')]
const bueno = { formato: FORMATO_AJUSTES, tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO }
const BUENO = `${JSON.stringify(bueno)}\n`

function carpeta(): string {
  return mkdtempSync(join(tmpdir(), 'talos-datos-app-'))
}

test('un ajustes.json bueno guardado con BOM (como lo deja algún editor) se lee bien', () => {
  assert.deepEqual(leerAjustes(`﻿${BUENO}`), leerAjustes(BUENO))
  assert.equal(leerAjustes(`﻿${BUENO}`).aviso, null)
  const dir = carpeta()
  try {
    writeFileSync(join(dir, 'ajustes.json'), Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from(BUENO)]))
    assert.deepEqual(cargarAjustes(dir).ajustes, { tema: 'oscuro', acento: 'teja', letra: 'grande', ...ESTILO })
    assert.equal(cargarAjustes(dir).aviso, null)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('lo que no es un fichero normal en el sitio de ajustes.json o recientes.json no se lee: no cuelga y se dice', () => {
  // En otro proceso con plazo: si leyera la tubería, se quedaría esperando para siempre.
  const dir = carpeta()
  try {
    execFileSync('mkfifo', [join(dir, 'ajustes.json')])
    execFileSync('mkfifo', [join(dir, 'recientes.json')])
    const guion = `
      const { cargarAjustes } = await import(${JSON.stringify(join(AQUI, '..', '..', 'electron', 'ajustes.ts'))})
      const { cargarRecientes } = await import(${JSON.stringify(join(AQUI, '..', '..', 'electron', 'proyectos.ts'))})
      console.log(JSON.stringify({ a: cargarAjustes(${JSON.stringify(dir)}), r: cargarRecientes(${JSON.stringify(dir)}) }))`
    const r = spawnSync(process.execPath, [...EN_ESPANOL, '--input-type=module', '-e', guion], { encoding: 'utf8', timeout: 20_000 })
    assert.equal(r.signal, null, `se colgó leyendo una tubería (${r.stderr})`)
    assert.equal(r.status, 0, r.stderr)
    const { a, r: rec } = JSON.parse(r.stdout.trim().split('\n').at(-1)!)
    assert.deepEqual(a.ajustes, DE_FABRICA)
    assert.match(a.aviso, /no es un fichero normal/)
    assert.deepEqual(rec, [])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
  // Un enlace o una carpeta tampoco se leen; uno de 10 MiB, tampoco (y no se lee entero para saberlo).
  const dir2 = carpeta()
  try {
    writeFileSync(join(dir2, 'otro.json'), BUENO)
    symlinkSync(join(dir2, 'otro.json'), join(dir2, 'ajustes.json'))
    assert.match(cargarAjustes(dir2).aviso ?? '', /no es un fichero normal/)
    rmSync(join(dir2, 'ajustes.json'))
    mkdirSync(join(dir2, 'ajustes.json'))
    assert.match(cargarAjustes(dir2).aviso ?? '', /no es un fichero normal/)
    rmSync(join(dir2, 'ajustes.json'), { recursive: true })
    writeFileSync(join(dir2, 'ajustes.json'), BUENO + ' '.repeat(10 * 1024 * 1024))
    const g = cargarAjustes(dir2)
    assert.deepEqual(g.ajustes, DE_FABRICA)
    assert.match(g.aviso ?? '', /demasiado grande/)
  } finally {
    rmSync(dir2, { recursive: true, force: true })
  }
})

test('los temporales que deja un cierre a mitad de guardar se barren al arrancar; lo demás no se toca', () => {
  const dir = carpeta()
  try {
    writeFileSync(join(dir, 'ajustes.json'), BUENO)
    for (const n of ['ajustes.json.4242.1.tmp', 'ajustes.json.99.17.tmp', 'recientes.json.7.3.tmp']) writeFileSync(join(dir, n), '{"a medias')
    for (const n of ['otra-cosa.tmp', 'ajustes.json.anterior', 'Preferences']) writeFileSync(join(dir, n), 'x')
    const borrados = barrerTemporales(dir, ['ajustes.json', 'recientes.json'])
    assert.deepEqual(borrados.sort(), ['ajustes.json.4242.1.tmp', 'ajustes.json.99.17.tmp', 'recientes.json.7.3.tmp'])
    assert.deepEqual(readdirSync(dir).sort(), ['Preferences', 'ajustes.json', 'ajustes.json.anterior', 'otra-cosa.tmp'])
    assert.equal(readFileSync(join(dir, 'ajustes.json'), 'utf8'), BUENO)
    assert.deepEqual(barrerTemporales(join(dir, 'no-existe'), ['ajustes.json']), [])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('la carpeta temporal del aviso lleva su proceso, y al hacerla se borran solo las de avisos que ya no están', () => {
  const dir = carpeta()
  try {
    const muerto = spawnSync('true').pid
    const viejas = [`talos-aviso-${muerto}-abc`, `talos-aviso-${process.pid}-vivo`, 'talos-aviso-AbC123', `talos-avisos-${muerto}-x`]
    for (const n of viejas) {
      mkdirSync(join(dir, n, 'GPUCache'), { recursive: true })
      writeFileSync(join(dir, n, 'GPUCache', 'index'), 'x')
    }
    // Un enlace con ese nombre no se sigue ni se borra.
    symlinkSync(join(dir, viejas[3]!), join(dir, `talos-aviso-${muerto}-enlace`))
    const nueva = carpetaDeAviso(dir)
    assert.match(nueva.slice(dir.length), new RegExp(`^/talos-aviso-${process.pid}-`))
    assert.deepEqual(readdirSync(dir).sort(), [...viejas.slice(1), `talos-aviso-${muerto}-enlace`, nueva.slice(dir.length + 1)].sort())
    assert.deepEqual(readdirSync(nueva), [])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('guardar aplica solo lo cambiado sobre lo que hay en el disco (si otro lo cambió por fuera, no se pisa)', () => {
  const dir = carpeta()
  try {
    // La app cree que es claro/azul/normal y de serie; por fuera alguien dejó oscuro/teja/grande, marco glaciar. Se cambia la letra.
    writeFileSync(join(dir, 'ajustes.json'), BUENO)
    const r = guardarCambio(dir, { letra: 'pequena' }, { ...DE_FABRICA, tema: 'claro', acento: 'azul', letra: 'normal' })
    assert.deepEqual(r, { tema: 'oscuro', acento: 'teja', letra: 'pequena', ...ESTILO })
    assert.deepEqual(JSON.parse(readFileSync(join(dir, 'ajustes.json'), 'utf8')), { ...bueno, letra: 'pequena' })
    // Sin fichero, lo de la app más lo cambiado.
    rmSync(join(dir, 'ajustes.json'))
    assert.deepEqual(guardarCambio(dir, { tema: 'sistema' }, { ...DE_FABRICA, tema: 'claro', acento: 'indigo', letra: 'grande' }), { ...DE_FABRICA, tema: 'sistema', acento: 'indigo', letra: 'grande' })
    // Con un campo raro en el disco, ese campo sale de la app; los buenos, del disco; y el original se guarda aparte.
    const raro = JSON.stringify({ ...bueno, acento: 'fucsia' })
    writeFileSync(join(dir, 'ajustes.json'), raro)
    assert.deepEqual(guardarCambio(dir, { letra: 'normal' }, { ...DE_FABRICA, tema: 'claro', acento: 'azul', letra: 'grande' }), { tema: 'oscuro', acento: 'azul', letra: 'normal', ...ESTILO })
    assert.equal(readFileSync(join(dir, 'ajustes.json.anterior'), 'utf8'), raro)
    assert.deepEqual(readdirSync(dir).sort(), ['ajustes.json', 'ajustes.json.anterior'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('si no se puede escribir el nuevo, el roto no se aparta: sigue en su sitio y el siguiente arranque lo vuelve a decir', () => {
  const dir = carpeta()
  try {
    writeFileSync(join(dir, 'ajustes.json'), '{roto')
    // El disco se llena justo al escribir el nuevo (la escritura del temporal falla).
    assert.throws(() => guardarCambio(dir, { tema: 'oscuro' }, DE_FABRICA, { alEscribir: () => { throw Object.assign(new Error('ENOSPC: no space left on device'), { code: 'ENOSPC' }) } }), /ENOSPC/)
    assert.deepEqual(readdirSync(dir), ['ajustes.json'])
    assert.equal(readFileSync(join(dir, 'ajustes.json'), 'utf8'), '{roto')
    assert.match(cargarAjustes(dir).aviso ?? '', /no se entiende/)
    // Y si se puede, el roto queda en .anterior y el nuevo en su sitio.
    guardarCambio(dir, { tema: 'oscuro' }, DE_FABRICA)
    assert.equal(readFileSync(join(dir, 'ajustes.json.anterior'), 'utf8'), '{roto')
    assert.equal(cargarAjustes(dir).aviso, null)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('guardar lleva el temporal al disco (fsync) antes de ponerlo en su sitio, y después la carpeta', () => {
  const dir = carpeta()
  // Lo que hace el proceso con los ficheros, en orden, sin cambiarlo (espía sobre node:fs; las importaciones con nombre
  // lo ven por syncBuiltinESMExports).
  const pasos: string[] = []
  const deFd = new Map<number, string>()
  const nombre = (x: unknown) => (typeof x === 'string' ? (x === dir ? 'carpeta' : /\.tmp$/.test(x) ? 'temporal' : x.slice(dir.length + 1)) : String(x))
  const espiar = <K extends 'openSync' | 'fsyncSync' | 'renameSync' | 'closeSync'>(k: K, f: (orig: (...a: unknown[]) => unknown, a: unknown[]) => unknown) => {
    const orig = (fs[k] as (...a: unknown[]) => unknown).bind(fs)
    mock.method(fs, k, (...a: unknown[]) => f(orig, a))
  }
  espiar('openSync', (orig, a) => {
    const fd = orig(...a) as number
    deFd.set(fd, nombre(a[0]))
    return fd
  })
  espiar('fsyncSync', (orig, a) => {
    pasos.push(`fsync ${deFd.get(a[0] as number)}`)
    return orig(...a)
  })
  espiar('renameSync', (orig, a) => {
    pasos.push(`rename ${nombre(a[0])} → ${nombre(a[1])}`)
    return orig(...a)
  })
  syncBuiltinESMExports()
  try {
    guardarCambio(dir, { tema: 'oscuro' }, DE_FABRICA)
  } finally {
    mock.restoreAll()
    syncBuiltinESMExports()
  }
  try {
    assert.deepEqual(pasos, ['fsync temporal', 'rename temporal → ajustes.json', 'fsync carpeta'])
    assert.equal(leerAjustes(readFileSync(join(dir, 'ajustes.json'), 'utf8')).ajustes.tema, 'oscuro')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('un lector que mira mientras se guarda nunca ve un ajustes.json a medias, y matar a mitad no deja ninguno roto', async () => {
  const dir = carpeta()
  const ajustesTs = join(AQUI, '..', '..', 'electron', 'ajustes.ts')
  const escritor = `
    const { guardarCambio } = await import(${JSON.stringify(ajustesTs)})
    const t = ['claro', 'oscuro', 'sistema']; let i = 0
    let a = { tema: 'claro', acento: 'teja', letra: 'grande' }
    process.stdout.write('listo\\n')
    for (;;) a = guardarCambio(${JSON.stringify(dir)}, { tema: t[i++ % 3] }, a)`
  try {
    writeFileSync(join(dir, 'ajustes.json'), BUENO)
    // 1) Un lector en este proceso, mientras otro escribe sin parar.
    const p = spawn(process.execPath, ['--input-type=module', '-e', escritor], { stdio: ['ignore', 'pipe', 'inherit'] })
    await new Promise((r) => p.stdout!.once('data', r))
    let lecturas = 0
    const rotas: string[] = []
    const t0 = Date.now()
    while (Date.now() - t0 < 1500) {
      let texto = ''
      try {
        texto = readFileSync(join(dir, 'ajustes.json'), 'utf8')
      } catch (e) {
        rotas.push(`no está: ${(e as NodeJS.ErrnoException).code}`)
        continue
      }
      lecturas++
      try {
        if (JSON.parse(texto).formato !== FORMATO_AJUSTES) rotas.push(texto.slice(0, 40))
      } catch {
        rotas.push(texto.slice(0, 40) || '(vacío)')
      }
      await new Promise((r) => setImmediate(r))
    }
    p.kill('SIGKILL')
    await new Promise((r) => p.once('exit', r))
    assert.ok(lecturas > 50, `pocas lecturas (${lecturas})`)
    assert.deepEqual(rotas.slice(0, 5), [], `${rotas.length} lecturas de ${lecturas} vieron el fichero a medias`)
    // 2) Matar al que escribe en un momento cualquiera, varias veces: el fichero siempre entero; los temporales se barren.
    for (let n = 0; n < 20; n++) {
      const q = spawn(process.execPath, ['--input-type=module', '-e', escritor], { stdio: ['ignore', 'pipe', 'inherit'] })
      await new Promise((r) => q.stdout!.once('data', r))
      await new Promise((r) => setTimeout(r, 5 + Math.random() * 30))
      q.kill('SIGKILL')
      await new Promise((r) => q.once('exit', r))
      assert.equal(JSON.parse(readFileSync(join(dir, 'ajustes.json'), 'utf8')).formato, FORMATO_AJUSTES, `ronda ${n}`)
    }
    barrerTemporales(dir, ['ajustes.json'])
    assert.deepEqual(readdirSync(dir), ['ajustes.json'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('la carpeta de estado no puede estar dentro del proyecto ni al revés, como dice el servidor (también «..algo»)', () => {
  const base = carpeta()
  try {
    const proyecto = join(base, 'p')
    mkdirSync(proyecto)
    for (const d of ['..estado', '...', 'sub/..x']) mkdirSync(join(proyecto, d, 'trabajos'), { recursive: true })
    for (const d of ['..estado', '...', 'sub/..x']) {
      const r = comprobarEstado(join(proyecto, d), proyecto)
      assert.equal(r.ok, false, d)
      if (!r.ok) assert.match(r.texto, /dentro/, d)
    }
    // Una hermana que empieza por puntos sí vale (está fuera).
    mkdirSync(join(base, '..hermana', 'trabajos'), { recursive: true })
    assert.equal(comprobarEstado(join(base, '..hermana'), proyecto).ok, true)
  } finally {
    rmSync(base, { recursive: true, force: true })
  }
})

test('recientes: al añadir uno se parte de lo que dice el disco (otro pudo añadir uno) y se escribe de golpe; con BOM también', () => {
  const dir = carpeta()
  try {
    const ahora = '2026-12-05T10:00:00.000Z'
    // La app tenía [A]; por fuera (otra app con otra carpeta no, pero un cierre a medias o una versión vieja sí) quedó [B].
    const enMemoria = apuntarReciente(dir, [], '/x/a', null, ahora)
    assert.deepEqual(enMemoria.map((r) => r.proyecto), ['/x/a'])
    const deFuera = apuntarReciente(join(dir, 'otra'), [], '/x/b', '/x/b-estado', ahora)
    writeFileSync(join(dir, 'recientes.json'), `\ufeff${readFileSync(join(dir, 'otra', 'recientes.json'), 'utf8')}`)
    assert.deepEqual(cargarRecientes(dir).map((r) => r.proyecto), ['/x/b'])
    const r = apuntarReciente(dir, enMemoria, '/x/c', null, ahora)
    assert.deepEqual(r.map((x) => x.proyecto), ['/x/c', '/x/b'])
    assert.deepEqual(cargarRecientes(dir), r)
    assert.deepEqual(readdirSync(dir).sort(), ['otra', 'recientes.json'])
    // Si el del disco no se entiende, se parte de lo que tiene la app.
    writeFileSync(join(dir, 'recientes.json'), '{roto')
    assert.deepEqual(apuntarReciente(dir, r, '/x/d', null, ahora).map((x) => x.proyecto), ['/x/d', '/x/c', '/x/b'])
    void deFuera
    // Si no se puede escribir, lanza con la lista nueva (la app sigue con ella).
    writeFileSync(join(dir, 'fichero'), 'x')
    assert.throws(() => apuntarReciente(join(dir, 'fichero', 'dentro'), r, '/x/e', null, ahora), (e: unknown) => Array.isArray((e as { lista?: unknown }).lista))
    assert.ok(existsSync(join(dir, 'recientes.json')))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})
