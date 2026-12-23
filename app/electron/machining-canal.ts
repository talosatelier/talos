// The channel between the page and the machining program (electron/machining.ts). What is common to any separate program is in
// programa-aparte-canal.ts. The page sends no paths: the file to bring in is chosen with the dialog of the system, and folders are only shown.

import { BrowserWindow, dialog, session, shell } from 'electron'
import { rename, rm, writeFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { Machining } from './machining.ts'
import { registrarPrograma, solidosDe, type Ventana } from './programa-aparte-canal.ts'
import { buscarTrabajadores } from './programa-aparte.ts'
import type { Programas } from './programas.ts'
import { t } from '../src/idioma/idioma.ts'

/** What a sheet of a few pages may take to be laid out and printed. */
const PRINT_MS = 60_000

/**
 * Prints a page of the project to a PDF in a hidden window of its own: no scripts, no preload, and a session that lets nothing in but
 * that file. It is written whole or not at all.
 */
export async function printToPdf(html: string, pdf: string): Promise<void> {
  const url = pathToFileURL(html).href
  const alone = session.fromPartition('talos-machining-sheet')
  alone.webRequest.onBeforeRequest((d, answer) => answer({ cancel: d.url !== url && !d.url.startsWith('data:') }))
  alone.setPermissionRequestHandler((_wc, _p, decide) => decide(false))
  const w = new BrowserWindow({
    show: false,
    webPreferences: { session: alone, sandbox: true, contextIsolation: true, nodeIntegration: false, javascript: false, webviewTag: false, spellcheck: false },
  })
  let clock: NodeJS.Timeout | undefined
  try {
    const late = new Promise<never>((_, fail) => { clock = setTimeout(() => fail(new Error(t('machining.program.noAnswer'))), PRINT_MS) })
    const b = await Promise.race([w.loadURL(url).then(() => w.webContents.printToPDF({ printBackground: true, preferCSSPageSize: true })), late])
    const half = `${pdf}.partial`
    try {
      await writeFile(half, b)
      await rename(half, pdf)
    } finally {
      await rm(half, { force: true })
    }
  } finally {
    clearTimeout(clock)
    w.destroy()
  }
}

export function registerMachining(o: Ventana & {
  programas: () => Programas
  proyecto: () => string | null
  servicio: () => { url: string; clave: string } | null
  previewFolder: string
}): Machining {
  return registrarPrograma('talos:machining', o, (avisar) => new Machining({
    donde: () => buscarTrabajadores(o.programas()),
    env: process.env,
    proyecto: o.proyecto,
    parts: (assembly) => solidosDe(o.servicio(), assembly),
    previewFolder: o.previewFolder,
    pickFile: async () => {
      const w = o.ventana()
      const ask = { title: t('machining.import.title'), properties: ['openFile' as const], filters: [{ name: 'STEP, DXF', extensions: ['step', 'stp', 'STEP', 'STP', 'dxf', 'DXF'] }] }
      const r = w ? await dialog.showOpenDialog(w, ask) : await dialog.showOpenDialog(ask)
      return r.canceled ? null : (r.filePaths[0] ?? null)
    },
    // Points at the file in its folder; it does not open it (`openPath` would launch whatever the system has for it).
    show: (path) => shell.showItemInFolder(path),
    print: printToPdf,
    avisar,
  }), (m) => ({
    hacer: (x, turn) => m.do(x, turn), leer: (x) => m.read(x), lista: () => m.list(), importar: (turn) => m.importFile(turn), ensenar: (x) => m.show(x), pdf: (x) => m.pdf(x),
  }))
}
