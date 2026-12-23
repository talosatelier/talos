// Prueba real del motor con un modelo del equipo (Ollama), sin gastar: el mismo recorrido que `unidad/motor-recorrido.test.ts`
// (encargo → escribe el STEP → prueba de TALOS → recibo), pero con un modelo de verdad que decide solo. Va aparte de
// `npm run unidad` (usa la gráfica y tarda minutos): `node --test pruebas/motor-real/ollama.test.ts`. Se salta sola si Ollama no
// contesta en 127.0.0.1:11434 o no tiene el modelo. No descarga nada ni cambia la configuración de Ollama.
// `TALOS_MOTOR_OLLAMA_MODELO` cambia el modelo; `TALOS_MOTOR_OLLAMA_INFORME`, fichero donde se deja lo que pasó (JSON).
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { BWRAP, sinBwrap } from '../bwrap.ts'

const AQUI = dirname(fileURLToPath(import.meta.url))
const MOTOR = join(AQUI, '..', '..', 'electron', 'motor', 'motor.ts')
const MCP_PEGA = join(AQUI, '..', 'motor-talos-mcp-pega.mjs')
const OLLAMA = 'http://127.0.0.1:11434'
const MODELO = process.env.TALOS_MOTOR_OLLAMA_MODELO ?? 'hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M'
const INFORME = process.env.TALOS_MOTOR_OLLAMA_INFORME ?? ''
const STEP = 'ISO-10303-21;\nHEADER;\nFILE_NAME(\'base.step\');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n'

async function hayModelo(): Promise<string | false> {
  try {
    const r = await fetch(`${OLLAMA}/api/tags`, { signal: AbortSignal.timeout(3000) })
    const d = (await r.json()) as { models?: { name?: string }[] }
    return d.models?.some((m) => m.name === MODELO) ? false : `Ollama no tiene ${MODELO}`
  } catch {
    return 'Ollama no contesta en 127.0.0.1:11434'
  }
}
const salto = sinBwrap || (await hayModelo())

type Ev = Record<string, unknown> & { tipo: string }

async function recorrido(protocolo: 'openai' | 'anthropic', t: { after: (f: () => void) => void }) {
  const raiz = realpathSync(mkdtempSync(join(tmpdir(), 'motor-ollama-')))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const proyecto = join(raiz, 'proyecto')
  const estado = join(raiz, 'estado')
  mkdirSync(proyecto)
  mkdirSync(estado)
  const h = spawn(process.execPath, [MOTOR], { stdio: ['pipe', 'pipe', 'pipe'], env: { PATH: process.env.PATH ?? '/usr/bin:/bin', HOME: process.env.HOME ?? '/tmp' } })
  t.after(() => h.kill('SIGKILL'))
  const eventos: Ev[] = []
  let resto = ''
  let avisar = () => {}
  h.stdout.setEncoding('utf8').on('data', (d: string) => {
    resto += d
    for (let i = resto.indexOf('\n'); i >= 0; i = resto.indexOf('\n')) {
      const e = JSON.parse(resto.slice(0, i)) as Ev
      resto = resto.slice(i + 1)
      eventos.push(e)
      // La persona de la prueba: deja escribir; la terminal, no (no hace falta para este encargo).
      if (e.tipo === 'permiso.pedido') mandar({ tipo: 'permiso', peticion: e.peticion, decision: e.herramienta === 'escribir' || e.herramienta === 'editar' ? 'si' : 'no', motivo: 'no hace falta la terminal', recordar: false })
    }
    avisar()
  })
  h.stderr.setEncoding('utf8').on('data', () => undefined)
  const mandar = (o: unknown) => h.stdin.write(`${JSON.stringify(o)}\n`)
  const url = protocolo === 'openai' ? `${OLLAMA}/v1` : OLLAMA
  mandar({
    tipo: 'empezar', sesion: 'ollama', retomar: false, proyecto, estado, datos: join(raiz, 'datos'),
    proveedor: { protocolo, url, modelo: MODELO, contexto: 40_960, imagenes: false, precio_usd_mtok: { entrada: 0, salida: 0, cache_leida: 0 }, cabecera: null },
    clave: null, instrucciones: 'Eres un agente de TALOS que diseña piezas. Usa las herramientas; no expliques de más.',
    herramientas_talos: { orden: process.execPath, args: [MCP_PEGA], env: { TALOS_ESTADO: estado } },
    topes: { vueltas: 8, gasto_usd: 1 }, permisos: 'normal', encierro: { programa: BWRAP },
  })
  mandar({
    tipo: 'mensaje', fotos: [],
    texto: `Haz estas dos cosas, en orden:\n1. Con la herramienta escribir, crea el fichero piezas/base.step con exactamente este contenido:\n${STEP}\n2. Con la herramienta mcp__talos__probar, prueba esa pieza: carpeta_base = "${proyecto}", pieza = "piezas/base.step".\nAl final, di en una línea el veredicto y el identificador del recibo.`,
  })
  const inicio = Date.now()
  while (!eventos.some((e) => e.tipo === 'fin_respuesta' || (e.tipo === 'estado' && e.estado === 'muerto'))) {
    if (Date.now() - inicio > 600_000) break
    await new Promise<void>((ok) => {
      const x = setTimeout(ok, 500)
      avisar = () => { clearTimeout(x); ok() }
    })
  }
  const segundos = Math.round((Date.now() - inicio) / 1000)
  mandar({ tipo: 'salir' })
  const escrito = existsSync(join(proyecto, 'piezas', 'base.step')) ? readFileSync(join(proyecto, 'piezas', 'base.step'), 'utf8') : null
  const recibos = existsSync(join(estado, 'recibos')) ? readdirSync(join(estado, 'recibos')) : []
  const fin = eventos.find((e) => e.tipo === 'fin_respuesta')
  const informe = {
    protocolo, modelo: MODELO, segundos, como: fin?.como ?? null, vueltas: fin?.vueltas ?? null, tokens: fin?.tokens ?? null,
    herramientas: eventos.filter((e) => e.tipo === 'usa_herramienta').map((e) => `${e.nombre} ${String(e.entrada).slice(0, 160)}`),
    resultados: eventos.filter((e) => e.tipo === 'resultado').map((e) => `${e.error ? 'ERROR ' : ''}${String(e.contenido).slice(0, 160)}`),
    errores: eventos.filter((e) => e.tipo === 'error').map((e) => `${e.codigo}: ${String(e.texto).slice(0, 200)}`),
    texto_final: eventos.filter((e) => e.tipo === 'texto').map((e) => String(e.texto)).join('\n').slice(-600),
    step_identico: escrito === STEP, step_empieza_bien: escrito?.startsWith('ISO-10303-21;') ?? false, recibos,
  }
  if (INFORME) appendFileSync(INFORME, `${JSON.stringify(informe)}\n`)
  return informe
}

for (const protocolo of ['openai', 'anthropic'] as const) {
  test(`Ollama de verdad (${protocolo}): encargo → escribe el STEP → prueba de TALOS → recibo`, { skip: salto, timeout: 700_000 }, async (t) => {
    const r = await recorrido(protocolo, t)
    assert.equal(r.como, 'fin', JSON.stringify(r, null, 1))
    assert.ok(r.step_empieza_bien, JSON.stringify(r, null, 1))
    assert.deepEqual(r.recibos, ['rec_1.json'], JSON.stringify(r, null, 1))
  })
}
