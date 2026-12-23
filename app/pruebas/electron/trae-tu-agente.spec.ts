// «Usar TALOS desde tu agente» (MOTOR.md §5, D-247) con la app de verdad: en Ajustes, para el proyecto abierto, la orden de
// talos-mcp y el bloque de cada programa, que se copia tal cual; sin proyecto, se dice. Con TALOS_CAPTURAS, capturas claro y oscuro.
import { chmodSync, mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { crearProyecto } from '../proyecto-sintetico.mjs'
import { hoja } from './ayuda-espacio.ts'
import { esperarDibujo, expect, lanzarApp, PEGA, test } from './ayuda.ts'

const CAPTURAS = process.env.TALOS_CAPTURAS
const captura = async (v: Page, nombre: string) => { if (CAPTURAS) { await v.waitForTimeout(400); await v.screenshot({ path: join(CAPTURAS, `${nombre}.png`) }) } }

/** Un talos-mcp que solo tiene que estar (no se arranca). */
function talosMcp(carpeta: string): string {
  mkdirSync(join(carpeta, 'bin'), { recursive: true })
  const bin = join(carpeta, 'bin', 'talos-mcp')
  writeFileSync(bin, '#!/bin/sh\nexit 0\n')
  chmodSync(bin, 0o755)
  return bin
}

async function abrirApartado(v: Page): Promise<void> {
  await v.locator('[data-hace="abrir-ajustes"]').click()
  await hoja(v).locator('[data-hace="seccion-ajustes"][data-seccion="agente"]').click()
}

test('con un proyecto abierto: la orden con su raíz y su estado, un bloque por programa con su fuente, y se copia tal cual', async ({ carpeta }) => {
  const { proyecto, estado } = crearProyecto(join(carpeta, 'mi proyecto'), 'completo')
  const bin = talosMcp(carpeta)
  const { app, ventana: v, errores } = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { TALOS_MCP_BIN: bin, TALOS_VENTANA_DATOS: join(carpeta, 'datos') })
  try {
    await esperarDibujo(v)
    await abrirApartado(v)
    const apartado = hoja(v).locator('[data-usar-desde-tu-agente]')
    await expect(apartado).toHaveAttribute('data-usar-desde-tu-agente', 'ok', { timeout: 30_000 })
    await expect(apartado.locator('[data-no-cubre]')).toContainText('no los de TALOS')
    await expect(apartado.locator('[data-programa]')).toHaveCount(6)
    const cc = apartado.locator('[data-programa="claude-code"] pre')
    await expect(cc).toContainText(`claude mcp add --env 'TALOS_ESTADO=${estado}' --transport stdio talos -- ${bin}`)
    await expect(cc).toContainText(`--raiz '${proyecto}'`)
    const cursor = JSON.parse((await apartado.locator('[data-programa="cursor"] pre').textContent())!) as { mcpServers: { talos: { command: string; args: string[]; env: Record<string, string> } } }
    expect(cursor.mcpServers.talos.command).toBe(bin)
    expect(cursor.mcpServers.talos.args.slice(-2)).toEqual(['--raiz', proyecto])
    expect(cursor.mcpServers.talos.env).toEqual({ TALOS_ESTADO: estado })
    for (const id of ['claude-code', 'claude-desktop', 'codex', 'hermes', 'cursor', 'generico']) await expect(apartado.locator(`[data-programa="${id}"] .tu-agente__fuente`)).toContainText('https://')
    // Copiar: lo que queda en el portapapeles es el texto del bloque, entero.
    await app.evaluate(({ clipboard }) => clipboard.writeText('nada'))
    await apartado.locator('[data-programa="codex"] [data-hace="copiar-configuracion"]').click()
    await expect(apartado.locator('[data-programa="codex"] [data-hace="copiar-configuracion"]')).toHaveText('Copiado')
    expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toBe(await apartado.locator('[data-programa="codex"] pre').textContent())
    await captura(v, 'trae_tu_agente_claro')
    // El buscador de los ajustes lo encuentra.
    await hoja(v).getByLabel('Buscar en los ajustes').fill('codex')
    await expect(hoja(v).locator('[data-bloque="tu-agente"]')).toBeVisible()
    await hoja(v).getByLabel('Buscar en los ajustes').fill('')
    await hoja(v).locator('[data-hace="seccion-ajustes"][data-seccion="apariencia"]').click()
    await hoja(v).locator('[data-hace="elegir-tema"][data-valor="oscuro"]').click()
    await hoja(v).locator('[data-hace="seccion-ajustes"][data-seccion="agente"]').click()
    await expect(hoja(v).locator('[data-usar-desde-tu-agente="ok"]')).toBeVisible({ timeout: 30_000 })
    await captura(v, 'trae_tu_agente_oscuro')
    expect(errores).toEqual([])
  } finally {
    await app.close()
  }
})

test('sin proyecto abierto lo dice, y sin talos-mcp también', async ({ carpeta }) => {
  const { app, ventana: v } = await lanzarApp(['--servidor', PEGA], { TALOS_MCP_BIN: join(carpeta, 'no-esta'), TALOS_VENTANA_DATOS: join(carpeta, 'datos') })
  try {
    await abrirApartado(v)
    await expect(hoja(v).locator('[data-sin-conexion]')).toContainText('Abre un proyecto', { timeout: 30_000 })
  } finally {
    await app.close()
  }
  const { proyecto, estado } = crearProyecto(join(carpeta, 'p'), 'completo')
  const otra = await lanzarApp(['--proyecto', proyecto, '--estado', estado, '--servidor', PEGA], { TALOS_MCP_BIN: join(carpeta, 'no-esta'), TALOS_VENTANA_DATOS: join(carpeta, 'datos') })
  try {
    await esperarDibujo(otra.ventana)
    await abrirApartado(otra.ventana)
    await expect(hoja(otra.ventana).locator('[data-sin-conexion]')).toContainText('No se encuentra talos-mcp', { timeout: 30_000 })
  } finally {
    await otra.app.close()
  }
})
