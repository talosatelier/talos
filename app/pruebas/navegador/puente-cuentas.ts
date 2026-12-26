// Ajustes → Cuentas en Chromium con el lanzador DE VERDAD: los mensajes de cuentas (`proveedores.listar`, `cuenta.*`,
// `cuentas.listar`, `modelos.locales`) los atiende un `Lanzador` en el proceso de la prueba (como el proceso principal de
// la app), con su carpeta de datos temporal, un cifrador de pega y la red llevada a un proveedor de pega en 127.0.0.1;
// lo demás, la pega de agentes de siempre. Ninguna clave de verdad ni ninguna llamada fuera del equipo.
import type { Page } from '@playwright/test'
import { chmodSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { Cifrador } from '../../electron/lanzador/cuentas.ts'
import { Lanzador } from '../../electron/lanzador/lanzador.ts'
import { redDeVerdad } from '../../electron/lanzador/proveedores.ts'
import { crearPega, type OpcionesPega } from '../puente-agentes-pega.ts'

export const BUENA = 'sk-prueba-buena-0123456789abcdef'
export const MALA = 'sk-prueba-mala-fedcba9876543210'
export const CIFRADOR: Cifrador = {
  disponible: () => true,
  cifrar: (s) => Buffer.concat([Buffer.from('CIFRADO:'), Buffer.from(s).reverse()]),
  descifrar: (b) => Buffer.from(b.subarray(8)).reverse().toString(),
}
export const SIN_ALMACEN: Cifrador = { disponible: () => false, cifrar: () => Buffer.alloc(0), descifrar: () => '' }

const DE_CUENTAS = ['proveedores.listar', 'cuenta.comprobar', 'cuenta.guardar', 'cuenta.borrar', 'cuentas.listar', 'modelos.locales', 'equipo.memoria', 'cuenta.estado', 'cuenta.uso']

export interface ConCuentas {
  lanzador: Lanzador
  datos: string
  /** Todo lo que hay en la carpeta de datos del lanzador, junto (para buscar la clave en claro). */
  disco: () => string
  /** Lo que ha llegado al lanzador (sin la clave: se cambia por «CLAVE»). */
  llegado: Record<string, unknown>[]
  cerrar: () => Promise<void>
}

/**
 * Un proveedor de pega que hace de todos: con la clave buena DeepSeek da saldo; OpenAI da tres modelos; Ollama (si
 * `ollama`) está en marcha con dos modelos, uno de su nube; con otra clave, 401 con la clave en el cuerpo, a propósito.
 */
async function proveedorDePega(ollama: boolean, saldo: string, tags: readonly string[]): Promise<{ servidor: Server; puerto: number }> {
  const servidor = createServer((req, res) => {
    const [, host = '', ...resto] = (req.url ?? '').split('/')
    const ruta = `/${resto.join('/')}`
    const clave = String(req.headers.authorization ?? '').replace(/^Bearer /, '') || String(req.headers['x-api-key'] ?? '')
    const json = (estado: number, cuerpo: unknown) => { res.writeHead(estado, { 'content-type': 'application/json' }); res.end(JSON.stringify(cuerpo)) }
    if (host.startsWith('localhost:11434')) {
      if (!ollama) { res.destroy(); return }
      if (ruta === '/api/version') return json(200, { version: '0.13.0' })
      if (ruta === '/api/tags') {
        return json(200, { models: [
          { name: 'qwen3:4b', size: 2_600_000_000, details: { parameter_size: '4.0B', quantization_level: 'Q4_K_M' } },
          { name: 'qwen3-coder:30b', size: 18_600_000_000, details: { parameter_size: '30.5B', quantization_level: 'Q4_K_M' } },
          { name: 'gpt-oss:120b-cloud', remote_host: 'https://ollama.com:443', details: {} },
          ...tags.map((name) => ({ name, size: 4_100_000_000, details: {} })),
        ] })
      }
      if (ruta === '/api/ps') return json(200, { models: [{ name: 'qwen3:4b', context_length: 4096 }] })
      if (ruta === '/api/show') return json(200, { model_info: { 'general.architecture': 'qwen3', 'qwen3.context_length': 262144 } })
      return json(404, {})
    }
    if (host.startsWith('localhost:1234')) { res.destroy(); return }
    if (clave === BUENA && ruta.endsWith('/user/balance')) return json(200, { is_available: Number(saldo) > 0, balance_infos: [{ currency: 'USD', total_balance: saldo }] })
    if (clave === BUENA && ruta.endsWith('/models')) return json(200, { data: [{ id: 'gpt-5.5' }, { id: 'gpt-5.5-mini' }] })
    json(401, { error: { message: `Incorrect API key provided: ${clave}` } })
  })
  await new Promise<void>((ok) => servidor.listen(0, '127.0.0.1', ok))
  return { servidor, puerto: (servidor.address() as AddressInfo).port }
}

/**
 * `tags`: more models in the fake Ollama. `graphics`: what the fake `nvidia-smi` answers (without it there is none, and the graphics
 * memory is unknown), or `this computer` to ask the real one (only for the screenshots).
 */
export async function lanzadorDePrueba(o: { cifrador?: Cifrador; ollama?: boolean; saldo?: string; tags?: readonly string[]; graphics?: string } = {}): Promise<ConCuentas> {
  const raiz = mkdtempSync(join(tmpdir(), 'talos-cuentas-navegador-'))
  const { servidor, puerto } = await proveedorDePega(o.ollama !== false, o.saldo ?? '12.50', o.tags ?? [])
  const datos = join(raiz, 'datos')
  const real = o.graphics === 'this computer'
  const bin = join(raiz, 'bin')
  mkdirSync(bin)
  if (o.graphics !== undefined && !real) {
    writeFileSync(join(bin, 'answer'), o.graphics)
    writeFileSync(join(bin, 'nvidia-smi'), `#!/bin/sh\nexec /bin/cat '${join(bin, 'answer')}'\n`)
    chmodSync(join(bin, 'nvidia-smi'), 0o755)
  }
  const lanzador = new Lanzador({
    datos, home: raiz, claude: () => null, relevo: { orden: process.execPath, args: [], env: {} },
    aparte: { orden: process.execPath, args: [], env: {} }, talosMcp: () => null, habilidadTalos: null, proyecto: () => ({ carpeta: null, estado: null }), entorno: { PATH: real ? process.env.PATH : bin }, ...(real ? {} : { drm: join(raiz, 'no-drm') }),
    // Con el motor de TALOS, como la aplicación (D-230): `cuentas.listar` sin la sesión de Claude Code. El motor no hace
    // falta aquí (nada se lanza): sin él, `cuenta.estado` dice que falta, como en un equipo sin preparar.
    motor: () => null,
    cifrador: o.cifrador ?? CIFRADOR, red: redDeVerdad((u) => new URL(`http://127.0.0.1:${puerto}/${u.host}${u.pathname}`)),
  })
  const disco = () => readdirSync(raiz, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => readFileSync(join(e.parentPath, e.name)).toString('latin1')).join('\n')
  return {
    lanzador, datos, disco, llegado: [],
    cerrar: async () => {
      await lanzador.cerrarTodo()
      servidor.closeAllConnections()
      await new Promise<void>((ok) => servidor.close(() => ok()))
      rmSync(raiz, { recursive: true, force: true })
    },
  }
}

/** Pone `window.talosAgentes`: los mensajes de cuentas van al lanzador de verdad; lo demás, a la pega de agentes. */
export async function ponerPuenteConCuentas(page: Page, c: ConCuentas, o: OpcionesPega = {}): Promise<void> {
  await page.exposeFunction('__lanzadorCuentas', async (p: Record<string, unknown>) => {
    c.llegado.push({ ...p, ...(typeof p.clave === 'string' ? { clave: 'CLAVE' } : {}) })
    return c.lanzador.pedir(p)
  })
  await page.addInitScript(`(() => {
    const pega = (${crearPega.toString()})(${JSON.stringify(o)})
    window.__pegaAgentes = pega
    const deCuentas = new Set(${JSON.stringify(DE_CUENTAS)})
    const puente = { ...pega.puente, pedir: (p) => deCuentas.has(p.tipo) ? window.__lanzadorCuentas(p) : pega.puente.pedir(p) }
    Object.defineProperty(window, 'talosAgentes', { value: Object.freeze(puente), writable: false })
  })()`)
}

/** Textos que no caben en su caja dentro de `selector` (cortados o que se salen por la derecha). */
export function cortados(page: Page, selector: string): Promise<string[]> {
  return page.evaluate((sel) => {
    const malos: string[] = []
    for (const raiz of document.querySelectorAll<HTMLElement>(sel)) {
      const borde = raiz.getBoundingClientRect().right
      for (const e of [raiz, ...raiz.querySelectorAll<HTMLElement>('*')]) {
        const cs = getComputedStyle(e)
        if (cs.display === 'none' || cs.visibility === 'hidden' || e.closest('[aria-hidden="true"]') || e.classList.contains('solo-lector')) continue
        const texto = (e.innerText ?? '').trim().slice(0, 60)
        if (cs.display !== 'inline' && e.tagName !== 'SELECT' && e.tagName !== 'INPUT' && e.scrollWidth > e.clientWidth + 1 && cs.overflowX !== 'visible') malos.push(`cortado: ${e.tagName}.${e.className} «${texto}»`)
        const r = e.getBoundingClientRect()
        if (r.width > 0 && r.right > borde + 1 && texto) malos.push(`se sale: ${e.tagName}.${e.className} «${texto}»`)
      }
    }
    return malos
  }, selector)
}
