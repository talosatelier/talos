#!/usr/bin/env node
// Sirve dist/pagina en 127.0.0.1 (solo para las pruebas en navegador). Escribe una línea JSON con su dirección.
//   node pruebas/herramientas/servidor-estatico.mjs [carpeta]
import { createReadStream, statSync } from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const base = path.resolve(process.argv[2] ?? path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'dist', 'pagina'))
const TIPOS = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.jpeg': 'image/jpeg', '.png': 'image/png', '.woff2': 'font/woff2' }

const srv = http.createServer((req, res) => {
  const u = new URL(req.url ?? '/', 'http://127.0.0.1')
  let ruta = decodeURIComponent(u.pathname)
  if (ruta === '/') ruta = '/index.html'
  const f = path.resolve(base, '.' + ruta)
  if (!f.startsWith(base + path.sep)) { res.writeHead(404).end(); return }
  try { if (!statSync(f).isFile()) throw new Error() } catch { res.writeHead(404).end(); return }
  res.writeHead(200, { 'Content-Type': TIPOS[path.extname(f)] ?? 'application/octet-stream', 'Cache-Control': 'no-store' })
  createReadStream(f).pipe(res)
})
srv.listen(0, '127.0.0.1', () => {
  const { port } = srv.address()
  process.stdout.write(JSON.stringify({ url: `http://127.0.0.1:${port}` }) + '\n')
})
const salir = () => srv.close(() => process.exit(0))
process.stdin.on('end', salir)
process.stdin.on('close', salir)
process.stdin.resume()
process.on('SIGTERM', salir)
process.on('SIGINT', salir)
