// Puts a stand-in `window.talosElectronics` (pruebas/puente-electronics-pega.ts) in the page before it loads, and leaves its controls in
// `window.__electronics`. The designs and their files stay in the test: `server.designs`, `server.example`.
import type { Page } from '@playwright/test'
import type { Opened } from '../../src/electronics/types.ts'
import { electronicsServer, makeElectronicsBridge, type BridgeOptions, type ElectronicsServer, type StandIn } from '../puente-electronics-pega.ts'

export async function putElectronicsBridge(page: Page, o: BridgeOptions = {}, example?: Opened): Promise<ElectronicsServer> {
  const server = electronicsServer(example)
  await page.exposeFunction('__electronicsServer', (what: string, x: unknown) => server(what, x))
  await page.addInitScript(`(() => {
    const standIn = (${makeElectronicsBridge.toString()})((what, x) => window.__electronicsServer(what, x), ${JSON.stringify(o)})
    window.__electronics = standIn
    Object.defineProperty(window, 'talosElectronics', { value: Object.freeze(standIn.bridge), writable: false })
  })()`)
  return server
}

/** Runs something with the controls of the stand-in, inside the page. */
export function onElectronics<T, A = undefined>(page: Page, f: (s: StandIn, a: A) => T, a?: A): Promise<T> {
  return page.evaluate(`((${f.toString()})(window.__electronics, ${JSON.stringify(a) ?? 'undefined'}))`) as Promise<T>
}
