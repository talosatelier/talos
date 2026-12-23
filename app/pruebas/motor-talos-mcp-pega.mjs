// Un `talos-mcp` de pega para las pruebas del motor: servidor MCP por stdio con una orden `probar` que lee un STEP del proyecto,
// deja un recibo en la carpeta de estado (`TALOS_STATE/receipts/`) y lo devuelve, como haría una prueba de TALOS. Solo mira
// dentro de su raíz (`--root`). Con `TALOS_FAKE_ENV`, escribe ahí su entorno y sus argumentos (para ver que no lleva la clave).
// Con `TALOS_FAKE_IMAGE`, el resultado de `probar` lleva además una imagen (un PNG de 1 × 1), como un render de TALOS.
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, resolve } from 'node:path'

const args = process.argv.slice(2)
const raices = args.flatMap((a, i) => (a === '--root' ? [realpathSync(args[i + 1])] : []))
if (process.env.TALOS_FAKE_ENV) writeFileSync(process.env.TALOS_FAKE_ENV, JSON.stringify({ env: process.env, args }))
const decir = (m) => process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...m })}\n`)
let n = 0
const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M/A8B8ABQACAeUnTW4AAAAASUVORK5CYII='
const conImagen = (r) => (process.env.TALOS_FAKE_IMAGE ? { ...r, content: [...r.content, { type: 'image', data: PNG, mimeType: 'image/png' }] } : r)

function probar(a) {
  const base = typeof a?.carpeta_base === 'string' ? a.carpeta_base : ''
  if (!isAbsolute(base) || !raices.some((r) => base === r || base.startsWith(`${r}/`))) return { isError: true, content: [{ type: 'text', text: `base_folder fuera de las raíces permitidas: ${base}` }] }
  const ruta = resolve(base, String(a.pieza ?? ''))
  let datos
  try {
    datos = readFileSync(ruta)
  } catch {
    return { isError: true, content: [{ type: 'text', text: `no existe la pieza ${a.pieza}` }] }
  }
  const huella = `sha256:${createHash('sha256').update(datos).digest('hex')}`
  const veredicto = datos.toString('latin1').startsWith('ISO-10303-21;') ? 'passes' : 'no_pasa'
  const recibo = { receipt: `rec_${++n}`, command: 'probar', part: a.pieza, fingerprint: huella, verdict: veredicto }
  const dir = join(process.env.TALOS_STATE ?? base, 'receipts')
  mkdirSync(dir, { recursive: true })
  writeFileSync(join(dir, `${recibo.receipt}.json`), `${JSON.stringify(recibo)}\n`)
  return { content: [{ type: 'text', text: JSON.stringify(recibo) }] }
}

let b = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d) => {
  b += d
  for (let i = b.indexOf('\n'); i >= 0; i = b.indexOf('\n')) {
    const l = b.slice(0, i)
    b = b.slice(i + 1)
    let m
    try { m = JSON.parse(l) } catch { continue }
    if (m.id === undefined) continue
    if (m.method === 'initialize') decir({ id: m.id, result: { protocolVersion: m.params?.protocolVersion ?? '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'talos', version: '0' } } })
    else if (m.method === 'tools/list') {
      decir({ id: m.id, result: { tools: [{ name: 'probar', description: 'Prueba una pieza STEP y deja un recibo.', inputSchema: { type: 'object', properties: { base_folder: { type: 'string' }, part: { type: 'string' } }, required: ['base_folder', 'part'] } }] } })
    } else if (m.method === 'tools/call' && m.params?.name === 'probar') decir({ id: m.id, result: conImagen(probar(m.params.arguments)) })
    else decir({ id: m.id, error: { code: -32601, message: 'no' } })
  }
})
process.stdin.on('end', () => process.exit(0))
