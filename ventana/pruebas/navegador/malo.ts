// Un servicio «a voluntad» para las pruebas de datos raros, carreras y caídas: responde lo mismo que el lector de
// referencia del contrato sobre el proyecto sintético, pero cada prueba puede cambiar las respuestas (`esc.r`), meter
// un gancho por petición (retrasos, 500, cortes) y emitir eventos. Vive en el proceso de la prueba.

import { randomBytes } from 'node:crypto'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import http from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import * as lector from '../contrato/lector.mjs'
import { lanzar, parar, RAIZ, type Proceso } from './ayuda.ts'

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface Respuestas {
  salud: any
  proyecto: any
  conjuntos: Record<string, any>
  recibos: Record<string, any>
  recibo: Record<string, any>
  mallas: Record<string, Buffer>
  /** §9.3 por conjunto; uno que no esté da 404 (como un servidor sin la ruta). */
  simulaciones?: Record<string, any>
  /** §9.4 por huella. */
  datos?: Record<string, Buffer>
}

export type Gancho = (u: URL, res: http.ServerResponse, json: (o: unknown, estado?: number) => void) => Promise<boolean> | boolean

export interface Escenario {
  r: Respuestas
  gancho?: Gancho
}

export interface Malo {
  url: string
  clave: string
  /** Peticiones por ruta («/api/v1/recibos/{id}», «/api/v1/recibos?»…), sin contar OPTIONS. */
  cuenta: Record<string, number>
  esc: Escenario
  emitir: (rutas?: string[]) => void
  /** Corta los flujos de eventos abiertos (la página tiene que reconectar). */
  cortarEventos: () => void
  cerrar: () => Promise<void>
}

/** Respuestas reales (lector de referencia) del proyecto sintético «completo». */
export async function respuestasBase(): Promise<{ r: Respuestas; carpeta: string; proyecto: string; estado: string }> {
  const carpeta = mkdtempSync(join(tmpdir(), 'talos-malo-'))
  const { proyecto, estado } = crearProyecto(carpeta, 'completo')
  const cfg = { proyecto, estado, ordenes: lector.ordenesDeclaradas(join(RAIZ, '../contratos/ordenes')) }
  const mallas = new Map<string, string>()
  const dados = new Set<string>()
  const conjuntos: Record<string, any> = {}
  const recibos: Record<string, any> = {}
  const simulaciones: Record<string, any> = {}
  const datos = new Map<string, string>()
  const pr = await lector.proyecto(cfg)
  for (const c of pr.conjuntos) {
    conjuntos[c.id] = await lector.conjunto(cfg, c.id, mallas)
    recibos[c.id] = await lector.recibosDe(cfg, c.id, dados)
    simulaciones[c.id] = await lector.simulacionesDe(cfg, c.id, datos)
  }
  const r: Respuestas = { salud: lector.salud(cfg, '9.9.9-malo'), proyecto: pr, conjuntos, recibos, recibo: {}, mallas: {}, simulaciones, datos: {} }
  for (const id of dados) r.recibo[id] = await lector.recibo(cfg, id)
  for (const [id, f] of mallas) r.mallas[id] = readFileSync(f)
  for (const [id, f] of datos) r.datos![id] = readFileSync(f)
  return { r, carpeta, proyecto, estado }
}

export async function servidorMalo(esc: Escenario): Promise<Malo> {
  const clave = randomBytes(32).toString('hex')
  const cuenta: Record<string, number> = {}
  const clientes = new Set<http.ServerResponse>()
  const srv = http.createServer(async (req, res) => {
    const u = new URL(req.url ?? '/', 'http://x')
    const cors: Record<string, string> = req.headers.origin ? { 'Access-Control-Allow-Origin': req.headers.origin, Vary: 'Origin' } : {}
    if (req.method === 'OPTIONS') {
      res.writeHead(204, { ...cors, 'Access-Control-Allow-Headers': 'authorization', 'Access-Control-Allow-Methods': 'GET' })
      res.end()
      return
    }
    const k = u.pathname.replace(/[0-9a-f]{64}/, '{id}') + (u.search ? '?' : '')
    cuenta[k] = (cuenta[k] ?? 0) + 1
    const json = (o: unknown, st = 200) => {
      res.writeHead(st, { ...cors, 'Content-Type': 'application/json', 'Cache-Control': 'no-store' })
      res.end(typeof o === 'string' ? o : JSON.stringify(o))
    }
    if (req.headers.authorization !== `Bearer ${clave}`) return json({ codigo: 'sin_clave', texto: 'Falta la clave.' }, 401)
    const no = () => json({ formato: 'talos-ventana-error/1', codigo: 'no_existe', texto: 'No existe.' }, 404)
    try {
      if (esc.gancho && (await esc.gancho(u, res, json))) return
      const p = u.pathname
      const r = esc.r
      let m: RegExpExecArray | null
      if (p === '/api/v1/salud') return json(r.salud)
      if (p === '/api/v1/proyecto') return json(r.proyecto)
      if ((m = /^\/api\/v1\/conjuntos\/(.+)$/.exec(p))) {
        const c = r.conjuntos[decodeURIComponent(m[1]!)]
        return c ? json(c) : no()
      }
      if (p === '/api/v1/recibos') {
        const x = r.recibos[u.searchParams.get('conjunto') ?? '']
        return x ? json(x) : no()
      }
      if ((m = /^\/api\/v1\/recibos\/(.+)$/.exec(p))) return r.recibo[m[1]!] ? json(r.recibo[m[1]!]) : no()
      if ((m = /^\/api\/v1\/mallas\/(.+)$/.exec(p))) {
        const b = r.mallas[m[1]!]
        if (!b) return no()
        res.writeHead(200, { ...cors, 'Content-Type': 'model/stl', 'Content-Length': b.length })
        res.end(b)
        return
      }
      if (p === '/api/v1/simulaciones') {
        const x = r.simulaciones?.[u.searchParams.get('conjunto') ?? '']
        return x ? json(x) : no()
      }
      if ((m = /^\/api\/v1\/datos\/(.+)$/.exec(p))) {
        const b = r.datos?.[m[1]!]
        if (!b) return no()
        res.writeHead(200, { ...cors, 'Content-Type': 'application/octet-stream', 'Content-Length': b.length })
        res.end(b)
        return
      }
      if (p === '/api/v1/eventos') {
        res.writeHead(200, { ...cors, 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store' })
        res.write(': talos-ventana\n\n')
        clientes.add(res)
        req.on('close', () => clientes.delete(res))
        return
      }
      return no()
    } catch (e) {
      try {
        json({ codigo: 'interno', texto: String(e) }, 500)
      } catch {
        // ya respondida
      }
    }
  })
  await new Promise<void>((ok) => srv.listen(0, '127.0.0.1', ok))
  const dir = srv.address() as { port: number }
  return {
    url: `http://127.0.0.1:${dir.port}`, clave, cuenta, esc,
    emitir: (rutas = ['recibos/x.json']) => {
      for (const c of clientes) c.write(`event: cambio\ndata: ${JSON.stringify({ rutas })}\n\n`)
    },
    cortarEventos: () => {
      for (const c of clientes) c.destroy()
      clientes.clear()
    },
    cerrar: () => new Promise<void>((ok) => {
      for (const c of clientes) c.destroy()
      srv.closeAllConnections()
      srv.close(() => ok())
    }),
  }
}

export interface AbiertoMalo {
  malo: Malo
  estatico: Proceso
  base: Respuestas
}

/** Abre la página construida contra un servicio «a voluntad». Devuelve lo necesario para cambiarlo y cerrarlo. */
export async function abrirContraMalo(page: Page, esc: Escenario, o: { pruebas?: boolean } = {}): Promise<{ malo: Malo; cerrar: () => Promise<void> }> {
  const estatico = await lanzar(process.execPath, [join(RAIZ, 'pruebas/herramientas/servidor-estatico.mjs')])
  const malo = await servidorMalo(esc)
  await page.addInitScript((c) => {
    Object.defineProperty(window, 'talos', { value: Object.freeze({ ...c, ...((window as any).__talosPuenteExtra?.() ?? {}) }), writable: false })
  }, { url: malo.url, clave: malo.clave, version: '9.9.9-malo', pruebas: o.pruebas !== false })
  await page.goto(`${String(estatico.linea.url)}/index.html`)
  return {
    malo,
    cerrar: async () => {
      await page.close()
      await malo.cerrar()
      await parar(estatico)
    },
  }
}

export const borrarCarpeta = (c: string) => rmSync(c, { recursive: true, force: true })
export const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** ¿La ventana está en blanco? (React desmontó la raíz: ni barra de título ni columnas). */
export function enBlanco(page: Page): Promise<boolean> {
  return page.evaluate(() => {
    const raiz = document.getElementById('raiz')
    return !raiz || raiz.children.length === 0 || !document.querySelector('.barra-titulo')
  })
}
