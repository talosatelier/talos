// Motor (MOTOR.md §4): el cliente MCP de `talos-mcp`. Una llamada que no recibe respuesta (se cuelga, o contesta algo que no se
// entiende) acaba por plazo con un error que lo dice: el turno no se queda «trabajando» para siempre.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { ClienteMcp, PLAZO_LLAMADA_MS } from '../../electron/motor/mcp.ts'

// Un servidor MCP de pega: `bien` contesta, `cuelga` no contesta nunca y `rota` contesta una línea que no es JSON.
const SERVIDOR = `let b = ''
const decir = (m) => process.stdout.write(JSON.stringify({ jsonrpc: '2.0', ...m }) + '\\n')
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d) => {
  b += d
  for (let i = b.indexOf('\\n'); i >= 0; i = b.indexOf('\\n')) {
    const m = JSON.parse(b.slice(0, i))
    b = b.slice(i + 1)
    if (m.id === undefined) continue
    if (m.method === 'initialize') decir({ id: m.id, result: { protocolVersion: '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'talos', version: '0' } } })
    else if (m.method === 'tools/list') decir({ id: m.id, result: { tools: ['bien', 'cuelga', 'rota'].map((name) => ({ name, description: name, inputSchema: { type: 'object' } })) } })
    else if (m.params?.name === 'bien') decir({ id: m.id, result: { content: [{ type: 'text', text: 'hecho' }] } })
    else if (m.params?.name === 'rota') process.stdout.write('{"jsonrpc":"2.0","id":' + m.id + ',"result":{"content":[{"type":"te\\n')
  }
})
process.stdin.on('end', () => process.exit(0))
`

test('mcp: una llamada sin respuesta (colgada o rota) acaba por plazo y lo dice; el cliente sigue sirviendo; de serie, 120 s', { timeout: 20_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'motor-mcp-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  writeFileSync(join(dir, 'servidor.mjs'), SERVIDOR)
  const c = new ClienteMcp({ orden: process.execPath, args: [join(dir, 'servidor.mjs')], env: {} }, dir, () => undefined)
  t.after(() => c.cerrar())
  await c.arrancar(10_000)
  assert.equal(c.estado, 'conectado', c.motivo)
  const senal = new AbortController().signal
  for (const nombre of ['cuelga', 'rota']) {
    const inicio = Date.now()
    const r = await c.llamar(nombre, {}, senal, 300)
    assert.equal(r.error, true, nombre)
    assert.match(r.texto, /talos-mcp no ha contestado en 0 s/, nombre)
    assert.ok(Date.now() - inicio < 5000, `${nombre}: ${Date.now() - inicio} ms`)
  }
  assert.deepEqual(await c.llamar('bien', {}, senal, 300), { error: false, texto: 'hecho', imagenes: [] })
  assert.equal(PLAZO_LLAMADA_MS, 120_000)
})
