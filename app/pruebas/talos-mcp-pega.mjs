// Un `talos-mcp` de pega para las pruebas del lanzador: servidor MCP por stdio (JSON-RPC por líneas) con una orden
// `medir` que no hace nada. Con `TALOS_PEGA_MUERE_MS` sale con error pasados esos milisegundos (TALOS que muere a mitad).
process.stdin.setEncoding('utf8')
let b = ''
const decir = (m) => process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...m })}\n`)
process.stdin.on('data', (d) => {
  b += d
  for (let i = b.indexOf('\n'); i >= 0; i = b.indexOf('\n')) {
    const l = b.slice(0, i)
    b = b.slice(i + 1)
    let m
    try { m = JSON.parse(l) } catch { continue }
    if (m.id === undefined) continue
    if (m.method === 'initialize') decir({ id: m.id, result: { protocolVersion: m.params?.protocolVersion ?? '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'talos', version: '0' } } })
    else if (m.method === 'tools/list') decir({ id: m.id, result: { tools: [{ name: 'medir', description: 'Mide una pieza.', inputSchema: { type: 'object' } }] } })
    else decir({ id: m.id, result: {} })
  }
})
process.stdin.on('end', () => process.exit(0))
const muere = Number(process.env.TALOS_PEGA_MUERE_MS)
if (muere > 0) setTimeout(() => process.exit(1), muere)
