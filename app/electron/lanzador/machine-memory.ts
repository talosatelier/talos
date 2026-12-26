// `equipo.memoria`: the graphics and main memory of this computer, so that the page can say when a model is larger than them. It only
// reads (`nvidia-smi` and the files of the AMD driver), takes nothing from the page and sends nothing out. What cannot be known is
// null: «there is no graphics card» ([]) is only said when `nvidia-smi` says so.

import { spawn } from 'node:child_process'
import { readdirSync, readFileSync } from 'node:fs'
import { totalmem } from 'node:os'
import { join } from 'node:path'
import type { MemoriaEquipo } from '../../src/api/agentes.ts'
import { enElPath } from '../programas.ts'

type Cards = NonNullable<MemoriaEquipo['graficas']>

export const MAX_CARDS = 32
export const MAX_NAME = 80
const MAX_OUTPUT = 16 * 1024
/** A laptop card that is asleep takes a few seconds to answer. */
const TIMEOUT_MS = 5000
const MIB = 1024 * 1024
const AMD_FOLDER = '/sys/class/drm'

/** A name for the screen: what is not seen (control, format, line breaks) becomes a space, and it is cut. */
const cleanName = (s: string): string => s.replace(/[\p{C}\p{Z}]+/gu, ' ').trim().slice(0, MAX_NAME).trim()

/** A whole number written in digits, times `unit`; null if it is anything else. */
function bytesOf(s: string, unit: number): number | null {
  if (!/^\d{1,16}$/.test(s)) return null
  const n = Number(s) * unit
  return n > 0 && Number.isSafeInteger(n) ? n : null
}

/**
 * The lines `name, MiB` of `nvidia-smi`. null if any is not understood: with a card missing, a model would look larger than what
 * there is. That is also what comes out where it says `[N/A]`, because graphics and main memory are the same one.
 */
export function readNvidiaSmi(output: string): Cards | null {
  const text = output.trim()
  if (text === '' || text === 'No devices were found') return []
  const lines = text.split('\n')
  if (lines.length > MAX_CARDS) return null
  const cards: Cards = []
  for (const line of lines) {
    const comma = line.lastIndexOf(',')
    const name = comma < 0 ? '' : cleanName(line.slice(0, comma))
    const bytes = comma < 0 ? null : bytesOf(line.slice(comma + 1).trim(), MIB)
    if (name === '' || bytes === null) return null
    cards.push({ nombre: name, memoria_bytes: bytes })
  }
  return cards
}

/** What a program writes if it ends well before the deadline; null if not. Never later than the deadline, even if it cannot be killed. */
function outputOf(program: string, args: readonly string[], PATH: string | undefined, timeoutMs: number): Promise<string | null> {
  return new Promise((resolve) => {
    let output = ''
    // In its own group, to stop whatever it may have started too.
    const child = spawn(program, args, { stdio: ['ignore', 'pipe', 'ignore'], detached: true, env: { LC_ALL: 'C', ...(PATH === undefined ? {} : { PATH }) } })
    const end = (result: string | null) => {
      clearTimeout(clock)
      child.stdout.destroy()
      resolve(result)
    }
    const stop = () => {
      try {
        if (child.pid) process.kill(-child.pid, 'SIGKILL')
      } catch {
        // it had already ended
      }
      end(null)
    }
    const clock = setTimeout(stop, timeoutMs)
    child.stdout.setEncoding('utf8').on('data', (d: string) => {
      output += d
      if (output.length > MAX_OUTPUT) stop()
    })
    child.on('error', () => end(null))
    child.on('close', (code) => end(code === 0 ? output : null))
  })
}

const readText = (file: string): string | null => {
  try {
    return readFileSync(file, 'utf8')
  } catch {
    return null
  }
}

/** The cards of the AMD driver. `none`: no card has its file; null: one has it and it is not understood. */
function amdCards(folder: string): Cards | 'none' | null {
  let entries: string[]
  try {
    entries = readdirSync(folder)
  } catch {
    return 'none'
  }
  const cards: Cards = []
  for (const entry of entries.filter((e) => /^card\d+$/.test(e)).sort().slice(0, MAX_CARDS)) {
    const vram = readText(join(folder, entry, 'device', 'mem_info_vram_total'))
    if (vram === null) continue
    const bytes = bytesOf(vram.trim(), 1)
    if (bytes === null) return null
    cards.push({ nombre: cleanName(readText(join(folder, entry, 'device', 'product_name')) ?? '') || `AMD (${entry})`, memoria_bytes: bytes })
  }
  return cards.length > 0 ? cards : 'none'
}

export interface WhereToLook {
  PATH: string | undefined
  /** The folder of the graphics drivers (the tests give their own). */
  drm?: string
  timeoutMs?: number
}

export async function machineMemory({ PATH, drm = AMD_FOLDER, timeoutMs = TIMEOUT_MS }: WhereToLook): Promise<MemoriaEquipo> {
  const smi = enElPath('nvidia-smi', PATH)
  const answer = smi ? await outputOf(smi, ['--query-gpu=name,memory.total', '--format=csv,noheader,nounits'], PATH, timeoutMs) : null
  const nvidia = !smi ? 'none' : answer === null ? null : readNvidiaSmi(answer)
  const amd = amdCards(drm)
  const graficas = nvidia === null || amd === null || (nvidia === 'none' && amd === 'none') ? null : [...(nvidia === 'none' ? [] : nvidia), ...(amd === 'none' ? [] : amd)]
  const ram = totalmem()
  return { ram_bytes: ram > 0 ? ram : null, graficas }
}
