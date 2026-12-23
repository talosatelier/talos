// `escribirEntero` (cuentas, perfiles, registro, fichas de sesión, restos) con un disco que escribe menos de lo pedido sin dar
// error, como uno casi lleno (K7-H5): o queda el fichero entero, o el de antes intacto y se dice. Nunca uno cortado.
import assert from 'node:assert/strict'
import fs, { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { syncBuiltinESMExports } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import type { Perfil } from '../../src/api/agentes.ts'
import { Historial, Perfiles, type FichaSesion } from '../../electron/lanzador/almacen.ts'
import { escribirEntero, Registro } from '../../electron/lanzador/procesos.ts'

function carpeta(t: TestContext): string {
  const d = mkdtempSync(join(tmpdir(), 'escribir-entero-'))
  t.after(() => rmSync(d, { recursive: true, force: true }))
  return d
}

/** `writeSync` escribe como mucho `trozo` bytes por llamada; tras `caben`, ENOSPC (como el disco al llenarse). */
function discoCorto(t: TestContext, trozo: number, caben = Infinity): void {
  const deVerdad = fs.writeSync
  let van = 0
  const corto = (fd: number, datos: string | NodeJS.ArrayBufferView, desde?: number | null, largo?: number | null): number => {
    const b = typeof datos === 'string' ? Buffer.from(datos) : Buffer.from(datos.buffer, datos.byteOffset, datos.byteLength)
    const i = typeof datos === 'string' ? 0 : desde ?? 0
    const n = Math.min(trozo, typeof datos === 'string' ? b.length : largo ?? b.length - i, caben - van)
    if (n <= 0) throw Object.assign(new Error('ENOSPC: no space left on device, write'), { code: 'ENOSPC' })
    van += n
    return deVerdad(fd, b, i, n)
  }
  fs.writeSync = corto as typeof fs.writeSync
  syncBuiltinESMExports()
  t.after(() => {
    fs.writeSync = deVerdad
    syncBuiltinESMExports()
  })
}

test('escribir a trozos deja el fichero entero, también con letras de varios bytes', (t) => {
  const ruta = join(carpeta(t), 'cuentas.json')
  const datos = JSON.stringify({ nombres: Array.from({ length: 300 }, (_, i) => `Cuenta número ${i} 日本`) })
  discoCorto(t, 4095)
  escribirEntero(ruta, datos)
  const escrito = readFileSync(ruta, 'utf8')
  assert.ok(escrito === datos, `se pidieron ${datos.length} letras y hay ${escrito.length}`)
})

test('si el disco se llena a mitad, lanza: queda el fichero de antes y ningún temporal', (t) => {
  const dir = carpeta(t)
  const ruta = join(dir, 'cuentas.json')
  writeFileSync(ruta, '{"antes":true}')
  discoCorto(t, 4096, 4096)
  assert.throws(() => escribirEntero(ruta, 'x'.repeat(5000)), /ENOSPC/)
  assert.equal(readFileSync(ruta, 'utf8'), '{"antes":true}')
  assert.deepEqual(readdirSync(dir), ['cuentas.json'])
})

test('el registro de agentes, los perfiles y la ficha de una sesión se leen enteros después', (t) => {
  const dir = carpeta(t)
  discoCorto(t, 100)
  const r = new Registro(join(dir, 'registro.json'))
  const entrada = { agente: 'ag_1', sesion: 's1', pid: 123, inicio: '456', carpeta: '/proyecto/niño', cuenta: 'cta_1', creado: 1 }
  r.poner(entrada)
  assert.deepEqual(r.leer(), { entradas: [entrada], roto: false })
  const perfil: Perfil = { nombre: 'Diseñadora', funcion: 'diseñar', como_actua: 'Breve. '.repeat(30), instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal' }
  const p = new Perfiles(join(dir, 'perfiles.json'))
  assert.equal(p.guardar(perfil), true)
  assert.deepEqual(p.obtener('Diseñadora'), perfil)
  const h = new Historial(join(dir, 'sesiones'))
  const sesion = '00000000-0000-4000-8000-000000000001'
  const ficha = { sesion, proyecto: '/proyecto/niño', agente: 'ag_1', cuenta: 'cta_1', perfil, modelo: 'm', esfuerzo: 'medium', topes: { vueltas: 10, gasto_usd: 1 }, estado: 'terminado', creada: 1, ultima: 2, coste: 0, coste_claude: 0, mayor_respuesta: 0, abierto: null, empezada: true, vueltas: 1 } as FichaSesion
  h.guardarFicha(ficha)
  assert.ok(existsSync(join(dir, 'sesiones', `${sesion}.json`)))
  assert.deepEqual(new Historial(join(dir, 'sesiones')).ficha(sesion), ficha)
})
