// El vigía del motor de TALOS: lo que el relevo de permisos (`relevo.ts`) hace por un agente de Claude Code, para un motor.
// Con Claude Code el relevo vive dentro del grupo del agente porque Claude Code lo arranca como servidor MCP; al motor no se
// le pide arrancar nada del lanzador, así que el vigía va aparte: lo arranca el lanzador justo después del motor, en su
// propio grupo (no muere con un Ctrl+C a la aplicación), con el pid y la hora de arranque del motor.
//
// - Tiene abierta con el lanzador la conexión de vigilancia de siempre (`{ficha, vigilar: true}`) por el socket del relevo.
//   Si se cierra (el lanzador ha muerto), mata el grupo del motor (el motor es jefe de su grupo: lo arranca así el lanzador),
//   con todo lo que haya lanzado: `talos-mcp` y las órdenes encerradas.
// - Por esa conexión llega el latido. Si deja de llegar (la aplicación congelada, nadie lee lo que gasta), deja dicho en
//   `TALOS_RELEVO_PARADA` que lo paró por eso, manda SIGINT al motor (que debe cortar, guardar su sesión y salir: `DUDAS.md` de
//   M3) y, dos tics después, mata el grupo entero.
// - Se va solo cuando el motor ya no está.
//
// Un pid solo vale con su hora de arranque: si el motor ya no es ese proceso, no se mata nada. Sin dependencias fuera de Node y
// de `procesos.ts`; corre con Node (`node vigia.ts`) o con el Electron de la app como Node (`dist/electron/vigia.cjs`).

import { writeFileSync } from 'node:fs'
import { connect } from 'node:net'
import { leerInicioProceso } from './procesos.ts'

const SOCKET = process.env.TALOS_RELEVO_SOCKET ?? ''
const FICHA = process.env.TALOS_RELEVO_FICHA ?? ''
const PARADA = process.env.TALOS_RELEVO_PARADA ?? ''
const LATIDO_MS = Number(process.env.TALOS_RELEVO_LATIDO_MS) || 1000
const PID = Number(process.env.TALOS_VIGIA_PID)
const INICIO = process.env.TALOS_VIGIA_INICIO ?? ''
const TICS_SIN_LATIDO = 5
const TICS_TRAS_INTERRUMPIR = 2

/** ¿Sigue ahí el motor que se vigila (el mismo pid con la misma hora de arranque)? */
const sigue = (): boolean => Number.isSafeInteger(PID) && PID > 1 && INICIO !== '' && leerInicioProceso(PID) === INICIO
let acabado = false
let parando = false

/** Fuera el grupo del motor (si sigue siendo él) y fuera el vigía. */
function matarMotor(): void {
  if (acabado) return
  acabado = true
  if (sigue()) {
    try {
      process.kill(-PID, 'SIGKILL')
    } catch {
      // no es jefe de grupo: al menos él
      try { process.kill(PID, 'SIGKILL') } catch { /* ya no estaba */ }
    }
  }
  process.exit(0)
}

function pararPorSilencio(): void {
  if (acabado || parando) return
  parando = true
  try {
    if (PARADA !== '') writeFileSync(PARADA, `${JSON.stringify({ t: Date.now() })}\n`, { mode: 0o600 })
  } catch {
    // sin el aviso, se para igual
  }
  try {
    if (sigue()) process.kill(PID, 'SIGINT')
  } catch {
    // ya no estaba
  }
  setTimeout(matarMotor, TICS_TRAS_INTERRUMPIR * LATIDO_MS)
}

if (!sigue() || SOCKET === '' || FICHA === '') matarMotor()
else {
  const s = connect(SOCKET)
  s.on('connect', () => s.write(`${JSON.stringify({ ficha: FICHA, vigilar: true })}\n`))
  let tics = 0
  s.on('data', () => { tics = 0 })
  s.on('error', () => matarMotor())
  s.on('close', () => matarMotor())
  setInterval(() => {
    // El motor se ha ido (por su pie o parado por el lanzador): ya no hay nada que vigilar.
    if (!sigue()) {
      acabado = true
      s.destroy()
      process.exit(0)
    }
    if (++tics > TICS_SIN_LATIDO) pararPorSilencio()
  }, LATIDO_MS)
  // Las señales de cierre al vigía no paran al motor: lo para el lanzador, o el vigía si el lanzador falta.
  process.on('SIGINT', () => undefined)
  process.on('SIGTERM', () => undefined)
}
