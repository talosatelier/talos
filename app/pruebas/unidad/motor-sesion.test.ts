// Motor (MOTOR.md §4): la sesión en disco y cómo se rehace al retomar. Una conversación rehecha tiene que valer para las dos
// APIs: cada llamada del modelo, con su resultado justo detrás (si no, las dos dan 400 en cada mensaje).
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { aAnthropic, aOpenAI, type Mensaje } from '../../electron/motor/conversacion.ts'
import { FICHERO_SESION, FORMATO_SESION, leerSesion, type Linea } from '../../electron/motor/sesion.ts'

const paso = { imagenes: false, leer: () => ({ falta: 'sin imágenes' }) }

function carpeta(t: { after: (f: () => void) => void }, lineas: Linea[]): string {
  const datos = mkdtempSync(join(tmpdir(), 'motor-sesion-'))
  t.after(() => rmSync(datos, { recursive: true, force: true }))
  writeFileSync(join(datos, FICHERO_SESION), lineas.map((l) => `${JSON.stringify(l)}\n`).join(''))
  return datos
}
const cabecera: Linea = { t: 1, tipo: 'cabecera', formato: FORMATO_SESION, sesion: 'S1', modelo: 'm', protocolo: 'anthropic' }
const persona = (texto: string): Linea => ({ t: 2, tipo: 'mensaje', m: { rol: 'persona', partes: [{ texto }] } })
const pide = (id: string): Linea => ({ t: 3, tipo: 'mensaje', m: { rol: 'modelo', texto: '', llamadas: [{ id, nombre: 'terminal', entrada: { orden: 'ls' } }], protocolo: 'anthropic' } })
const contesta = (texto: string): Linea => ({ t: 4, tipo: 'mensaje', m: { rol: 'modelo', texto, llamadas: [], protocolo: 'anthropic' } })

test('sesión: una llamada a medias que no es la última (una sesión ya rota) se cierra al leer, para los dos protocolos', (t) => {
  // Lo que dejaba retomar dos veces antes del arreglo: el cierre solo en memoria, y detrás más conversación.
  const datos = carpeta(t, [cabecera, persona('haz la pieza'), pide('toolu_1'), persona('sigue'), contesta('vale')])
  const l = leerSesion(datos, 'S1')
  assert.ok(!('error' in l), JSON.stringify(l))
  assert.deepEqual(l.mensajes.map((m) => m.rol), ['persona', 'modelo', 'herramientas', 'persona', 'modelo'])
  const cierre = l.mensajes[2] as Extract<Mensaje, { rol: 'herramientas' }>
  assert.deepEqual(cierre.resultados.map((r) => [r.id, r.error]), [['toolu_1', true]])
  assert.equal(l.cierre, null, 'en medio no se escribe detrás: se vuelve a cerrar igual en cada lectura')
  const a = aAnthropic(l.mensajes, paso)
  assert.deepEqual(a.map((m) => `${m.role}[${m.content.map((b) => b.type).join(',')}]`), ['user[text]', 'assistant[tool_use]', 'user[tool_result,text]', 'assistant[text]'])
  const o = aOpenAI('sis', l.mensajes, paso)
  assert.deepEqual(o.map((m) => m.role), ['system', 'user', 'assistant', 'tool', 'user', 'assistant'])
  assert.equal(o[3]!.tool_call_id, 'toolu_1')
})

test('sesión: lo último que dijo el proveedor (la llamada que trajo un mensaje del modelo) y hasta qué mensaje cubre; lo cobrado a medias no cuenta', (t) => {
  const tokens = (entrada: number, salida: number) => ({ entrada, salida, cache_leida: 0, cache_creada: 0 })
  const llamada = (entrada: number, salida: number, sin_uso = false): Linea => ({ t: 5, tipo: 'llamada', tokens: tokens(entrada, salida), coste_usd: 0.01, sin_uso })
  const datos = carpeta(t, [
    cabecera, persona('haz la pieza'), llamada(1000, 50), pide('toolu_1'),
    // Se cayó sin el resultado; al retomar se escribió otra cosa detrás (una sesión de antes): el cierre se mete en medio.
    persona('sigue'),
    // Una llamada cortada que se cobró y su reintento, que sí trajo respuesta.
    llamada(1200, 3, true), llamada(1300, 20), contesta('vale'),
    persona('otra'), llamada(9999, 1, true),
  ])
  const l = leerSesion(datos, 'S1')
  assert.ok(!('error' in l), JSON.stringify(l))
  assert.deepEqual(l.mensajes.map((m) => m.rol), ['persona', 'modelo', 'herramientas', 'persona', 'modelo', 'persona'])
  assert.deepEqual(l.ultimoUso, { tokens: tokens(1300, 20), cubreHasta: 5 })
  // Sin ninguna respuesta entera, no hay nada que usar; tokens que no son números, tampoco.
  const rara: Linea = { t: 5, tipo: 'llamada', tokens: { entrada: 'mucho' as unknown as number, salida: 1, cache_leida: 0, cache_creada: 0 }, coste_usd: null, sin_uso: false }
  const sin = leerSesion(carpeta(t, [cabecera, persona('hola'), llamada(500, 1, true), rara, contesta('hola')]), 'S1')
  assert.ok(!('error' in sin))
  assert.equal(sin.ultimoUso, null)
})

test('sesión: la llamada a medias del final se devuelve aparte («cierre»), para que el motor la escriba al retomar', (t) => {
  const datos = carpeta(t, [cabecera, persona('haz la pieza'), pide('toolu_1')])
  const l = leerSesion(datos, 'S1')
  assert.ok(!('error' in l), JSON.stringify(l))
  assert.deepEqual(l.mensajes.map((m) => m.rol), ['persona', 'modelo'])
  assert.equal(l.cierre?.rol, 'herramientas')
  assert.deepEqual((l.cierre as Extract<Mensaje, { rol: 'herramientas' }>).resultados.map((r) => r.id), ['toolu_1'])
  const bien = leerSesion(carpeta(t, [cabecera, persona('hola'), contesta('hola')]), 'S1')
  assert.ok(!('error' in bien))
  assert.equal(bien.cierre, null)
})
