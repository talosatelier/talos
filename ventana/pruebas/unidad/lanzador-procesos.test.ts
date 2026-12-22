// Lanzador, §3: ningún agente queda vivo. Cierre por pasos (interrumpir → 3 s → SIGTERM → 2 s → SIGKILL) y, al
// arrancar, los huérfanos del registro se matan solo si su pid **y** su hora de arranque son los apuntados.
import assert from 'node:assert/strict'
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { leerInicioProceso, limpiarHuerfanos, pararPorPasos, Registro, vivo } from '../../electron/lanzador/procesos.ts'

const PLAZOS = { interrumpir: 400, terminar: 300 }
// Un proceso de pega que apunta las señales que recibe; según `TERCO` hace caso o no.
const GUION = `
const fs = require('node:fs')
const reg = process.env.REG
const apuntar = (s) => fs.appendFileSync(reg, s + '\\n')
const terco = (process.env.TERCO || '').split(',')
for (const s of ['SIGINT', 'SIGTERM']) process.on(s, () => { apuntar(s); if (!terco.includes(s)) process.exit(0) })
apuntar('listo')
setInterval(() => {}, 1000)
`

function lanzar(carpeta: string, terco: string, nombre = 'p'): { hijo: ChildProcess; reg: string } {
  const reg = join(carpeta, `${nombre}.reg`)
  writeFileSync(reg, '')
  const hijo = spawn(process.execPath, ['-e', GUION], { env: { ...process.env, REG: reg, TERCO: terco }, detached: true, stdio: ['pipe', 'ignore', 'ignore'] })
  return { hijo, reg }
}

async function hastaListo(reg: string): Promise<void> {
  const t0 = Date.now()
  while (!readFileSync(reg, 'utf8').includes('listo')) {
    if (Date.now() - t0 > 5000) throw new Error('el proceso de pega no arranca')
    await new Promise((r) => setTimeout(r, 20))
  }
}

const senales = (reg: string) => readFileSync(reg, 'utf8').split('\n').filter((l) => l.startsWith('SIG'))

test('cierre: el que hace caso a la interrupción no recibe nada más', async (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-proc-'))
  t.after(() => rmSync(c, { recursive: true, force: true }))
  const { hijo, reg } = lanzar(c, '')
  await hastaListo(reg)
  const paso = await pararPorPasos({ pid: hijo.pid!, inicio: leerInicioProceso(hijo.pid!)!, entrada: hijo.stdin }, PLAZOS)
  assert.equal(paso, 'interrumpir')
  assert.deepEqual(senales(reg), ['SIGINT'])
  assert.equal(vivo(hijo.pid!), false)
})

test('cierre: sordo a la interrupción → SIGTERM pasado su plazo', async (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-proc-'))
  t.after(() => rmSync(c, { recursive: true, force: true }))
  const { hijo, reg } = lanzar(c, 'SIGINT')
  await hastaListo(reg)
  const t0 = Date.now()
  const paso = await pararPorPasos({ pid: hijo.pid!, inicio: leerInicioProceso(hijo.pid!)!, entrada: hijo.stdin }, PLAZOS)
  assert.equal(paso, 'sigterm')
  assert.ok(Date.now() - t0 >= PLAZOS.interrumpir - 20, 'esperó el plazo de la interrupción')
  assert.deepEqual(senales(reg), ['SIGINT', 'SIGTERM'])
  assert.equal(vivo(hijo.pid!), false)
})

test('cierre: sordo a todo → SIGKILL al final, a él y a su grupo; no queda vivo', async (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-proc-'))
  t.after(() => rmSync(c, { recursive: true, force: true }))
  const { hijo, reg } = lanzar(c, 'SIGINT,SIGTERM')
  await hastaListo(reg)
  const t0 = Date.now()
  const paso = await pararPorPasos({ pid: hijo.pid!, inicio: leerInicioProceso(hijo.pid!)!, entrada: hijo.stdin }, PLAZOS)
  assert.equal(paso, 'sigkill')
  assert.ok(Date.now() - t0 >= PLAZOS.interrumpir + PLAZOS.terminar - 40)
  assert.deepEqual(senales(reg), ['SIGINT', 'SIGTERM'])
  await new Promise((r) => setTimeout(r, 100))
  assert.equal(vivo(hijo.pid!), false, `el proceso ${hijo.pid} sigue vivo`)
})

test('hora de arranque: la del propio proceso existe y no cambia; la de un pid que no existe es null', () => {
  const a = leerInicioProceso(process.pid)
  assert.match(a ?? '', /^\d+$/)
  assert.equal(leerInicioProceso(process.pid), a)
  assert.equal(leerInicioProceso(2 ** 22 + 12345), null)
  assert.equal(leerInicioProceso(-1), null)
  assert.equal(leerInicioProceso(0), null)
})

test('registro: se escribe entero cada vez (fichero temporal + renombrar) y se lee igual', (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-reg-'))
  t.after(() => rmSync(c, { recursive: true, force: true }))
  const r = new Registro(join(c, 'registro.json'))
  assert.deepEqual(r.leer().entradas, [])
  const e = { agente: 'ag_0000000000000001', sesion: '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f', pid: 123, inicio: '456', carpeta: '/p', cuenta: 'suscripcion', creado: 1 }
  r.poner(e)
  r.poner({ ...e, agente: 'ag_0000000000000002', pid: 124 })
  assert.equal(new Registro(join(c, 'registro.json')).leer().entradas.length, 2)
  r.quitar('ag_0000000000000001')
  assert.deepEqual(r.leer().entradas.map((x) => x.pid), [124])
  writeFileSync(join(c, 'registro.json'), '{ roto')
  const roto = r.leer()
  assert.equal(roto.roto, true, 'un registro ilegible se dice; no se toma por vacío')
})

test('huérfanos: se mata al apuntado (pid y hora casan); no al que reusa el pid ni a uno que ya no está', async (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-huerf-'))
  const hijos: ChildProcess[] = []
  t.after(() => {
    for (const h of hijos) try { process.kill(-h.pid!, 'SIGKILL') } catch { /* ya no está */ }
    rmSync(c, { recursive: true, force: true })
  })
  const huerfano = lanzar(c, 'SIGINT', 'huerfano')
  const otro = lanzar(c, '', 'otro')
  hijos.push(huerfano.hijo, otro.hijo)
  await hastaListo(huerfano.reg)
  await hastaListo(otro.reg)
  const r = new Registro(join(c, 'registro.json'))
  const base = { sesion: '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f', carpeta: '/p', cuenta: 'suscripcion', creado: 1 }
  r.poner({ ...base, agente: 'ag_000000000000000a', pid: huerfano.hijo.pid!, inicio: leerInicioProceso(huerfano.hijo.pid!)! })
  // El pid de `otro` con una hora que no es la suya: como si el agente apuntado hubiera muerto y el sistema hubiera
  // dado su número a otro proceso.
  r.poner({ ...base, agente: 'ag_000000000000000b', pid: otro.hijo.pid!, inicio: String(Number(leerInicioProceso(otro.hijo.pid!)) - 7) })
  r.poner({ ...base, agente: 'ag_000000000000000c', pid: 2 ** 22 + 4321, inicio: '1' })
  const res = await limpiarHuerfanos(r, PLAZOS)
  assert.deepEqual(res.matados.map((e) => e.agente), ['ag_000000000000000a'])
  assert.deepEqual(res.muertos.map((e) => e.agente).sort(), ['ag_000000000000000a', 'ag_000000000000000b', 'ag_000000000000000c'])
  assert.equal(vivo(huerfano.hijo.pid!), false, 'el huérfano apuntado ya no vive')
  assert.equal(vivo(otro.hijo.pid!), true, 'el proceso que reusa el pid sigue vivo')
  assert.deepEqual(senales(otro.reg), [], 'y no ha recibido ninguna señal')
  assert.deepEqual(r.leer().entradas, [], 'el registro queda vacío')
})

test('huérfanos: con el registro ilegible no se mata nada y se dice', async (t) => {
  const c = mkdtempSync(join(tmpdir(), 'lanzador-huerf-'))
  t.after(() => rmSync(c, { recursive: true, force: true }))
  writeFileSync(join(c, 'registro.json'), 'no es json')
  const res = await limpiarHuerfanos(new Registro(join(c, 'registro.json')), PLAZOS)
  assert.equal(res.roto, true)
  assert.deepEqual(res.matados, [])
})
