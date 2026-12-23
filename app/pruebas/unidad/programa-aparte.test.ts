import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after } from 'node:test'
import { Exportador } from '../../electron/exportador.ts'
import { Generador } from '../../electron/simulador.ts'

// Lo común de los programas aparte, en los dos: el que genera simulaciones y el que exporta.
const base = mkdtempSync(join(tmpdir(), 'talos-aparte-'))
after(() => rmSync(base, { recursive: true, force: true }))
const PROGRAMA = join(base, 'programa.mjs')
// Apunta con qué se le llama y hace lo que dice COMO: bien (de serie) · larga (una línea que no acaba nunca).
writeFileSync(PROGRAMA, `#!/usr/bin/env node
import { appendFileSync } from 'node:fs'
const [, , orden, ...args] = process.argv.slice(2)
const decir = (x) => process.stdout.write(JSON.stringify(x) + '\\n')
if (orden === 'que-se-puede') decir({ tipos: [{ tipo: 'calor', se_puede: true }], formatos: [{ formato: 'mjcf', se_puede: true }, { formato: 'usd', se_puede: true }] })
else {
  appendFileSync(process.env.REGISTRO, JSON.stringify({ pid: process.pid, args }) + '\\n')
  if (process.env.COMO === 'larga') {
    process.stdout.write('{"fase":"mallando","relleno":"')
    const trozo = 'x'.repeat(65536)
    let n = 0
    const mas = () => { while (n++ < 200) if (!process.stdout.write(trozo)) return process.stdout.once('drain', mas) }
    mas()
    setInterval(() => undefined, 1000)
  } else {
    decir({ fase: 'preparando', hecho: 0, total: 1 })
    decir({ hecho: { id: 'lo_que_sea' } })
  }
}
`, { mode: 0o755 })
const vivo = (pid: number) => { try { process.kill(pid, 0); return true } catch { return false } }
const hasta = async (f: () => boolean, que: string) => {
  for (let i = 0; i < 400; i++) {
    if (f()) return
    await new Promise((r) => setTimeout(r, 25))
  }
  assert.fail(`no llegó: ${que}`)
}

type Estado = { estado: object | null; fallo: { texto: string } | null }
let n = 0
/** Los dos con la misma cara: `pide(conjunto)` pide uno bueno de ese conjunto. */
const LOS_DOS = [
  ['generar', (d: ReturnType<typeof datos>) => {
    const g = new Generador({ ...d.comun, piezas: async () => { await d.comprobar(); return ['tapa'] } })
    return { g, pide: (conjunto = 'banco') => g.generar({ tipo: 'calor', conjunto, pieza: 'tapa' }) }
  }],
  ['exportar', (d: ReturnType<typeof datos>) => {
    const g = new Exportador({ ...d.comun, hayConjunto: async () => { await d.comprobar(); return true }, ensenar: () => undefined })
    return { g, pide: (conjunto = 'banco') => g.exportar({ conjunto, formato: 'mjcf', cargas: true }) }
  }],
] as const
function datos(como = 'bien', comprobar: () => Promise<void> = async () => undefined) {
  const carpeta = join(base, String(n++))
  mkdirSync(carpeta)
  const registro = join(carpeta, 'registro')
  writeFileSync(registro, '')
  const vistos: Estado[] = []
  const x = { trabajadores: carpeta }
  return {
    vistos, x, comprobar,
    llamadas: () => readFileSync(registro, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l) as { pid: number; args: string[] }),
    comun: {
      donde: () => ({ programa: PROGRAMA, carpeta: x.trabajadores }), env: { ...process.env, COMO: como, REGISTRO: registro }, proyecto: () => carpeta,
      avisar: (e: unknown) => { vistos.push(structuredClone(e) as Estado) }, plazoParar: 300,
    },
  }
}

for (const [cual, crear] of LOS_DOS) {
  test(`${cual}: si se niega tras comprobar, avisa de que no hay nada en marcha (una página recién cargada ya había leído que sí)`, async () => {
    const d = datos('bien', async () => { throw new Error('el servicio no contesta') })
    const { g, pide } = crear(d)
    const r = pide()
    assert.notEqual(g.ahora().estado, null, 'mientras se comprueba, en marcha')
    assert.equal((await r).ok, false)
    assert.deepEqual(d.vistos.at(-1), { estado: null, fallo: null })
  })

  test(`${cual}: si el sistema no deja arrancar el programa, se dice, y en cuanto deja vuelve a poder`, async () => {
    const d = datos()
    const { g, pide } = crear(d)
    const buena = d.x.trabajadores
    d.x.trabajadores = PROGRAMA // un fichero: arrancar ahí falla en el acto
    const q = await g.quePuede()
    assert.match(q.motivo!, /no contesta\.$/)
    d.x.trabajadores = buena
    assert.equal((await g.quePuede()).motivo, null)
    d.x.trabajadores = PROGRAMA
    const r = await pide()
    assert.equal(r.ok, false)
    assert.match((r as { texto: string }).texto, /sin decir por qué \(salida ENOTDIR\)\.$/)
    assert.deepEqual([g.ahora(), d.vistos.at(-1)], [{ estado: null, fallo: null }, { estado: null, fallo: null }])
    d.x.trabajadores = buena
    assert.deepEqual(await pide(), { ok: true }, 'no se queda ocupado')
    await hasta(() => g.ahora().estado === null, 'que acabe')
    assert.equal(d.llamadas().length, 1)
  })

  test(`${cual}: un conjunto que empieza por guion llega como conjunto, no como otra opción`, async () => {
    const d = datos()
    const { g, pide } = crear(d)
    for (const id of ['-x', '--sin-cargas', '-1']) {
      assert.deepEqual(await pide(id), { ok: true })
      await hasta(() => g.ahora().estado === null, 'que acabe')
      const { args } = d.llamadas().at(-1)!
      assert.ok(args.includes(`--conjunto=${id}`), args.join(' '))
      assert.ok(!args.includes(id), args.join(' '))
    }
  })

  test(`${cual}: una línea que no acaba no se guarda entera: se para y se dice`, async (t) => {
    const d = datos('larga')
    const { g, pide } = crear(d)
    t.after(() => g.parar())
    assert.deepEqual(await pide(), { ok: true })
    await hasta(() => g.ahora().estado === null, 'que se pare')
    assert.match(g.ahora().fallo!.texto, /^No se entiende lo que ha contestado el programa/)
    assert.equal(g.hayVivos(), false)
    assert.equal(vivo(d.llamadas()[0]!.pid), false)
  })
}

test('generar: si lo que no arranca es el cálculo, después de sus pruebas previas, se dice y no se queda en marcha', async () => {
  const d = datos()
  const previas = () => ({ programa: process.execPath, args: ['-e', `console.log('{"hecho":{}}')`], env: process.env })
  const g = new Generador({ ...d.comun, piezas: async () => ['tapa'], previas })
  d.x.trabajadores = PROGRAMA
  assert.deepEqual(await g.generar({ tipo: 'calor', conjunto: 'banco', pieza: 'tapa' }), { ok: true })
  await hasta(() => g.ahora().estado === null, 'que se suelte')
  assert.match(g.ahora().fallo!.texto, /sin decir por qué \(salida ENOTDIR\)\.$/)
  assert.deepEqual(d.vistos.at(-1), g.ahora())
})
