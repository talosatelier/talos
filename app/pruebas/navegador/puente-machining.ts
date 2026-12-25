// Puts a stand-in `window.talosMachining` (pruebas/puente-machining-pega.ts) in the page before it loads, and leaves its controls in
// `window.__machining`. The plans and their files stay in the test: `server.how`, `server.plans`.
import type { Page } from '@playwright/test'
import { machiningServer, makeMachiningBridge, type BridgeOptions, type StandIn } from '../puente-machining-pega.ts'

export async function putMachiningBridge(page: Page, o: BridgeOptions = {}, how: 'clean' | 'blocked' | 'big' = 'clean'): Promise<ReturnType<typeof machiningServer>> {
  const server = machiningServer(how)
  await page.exposeFunction('__machiningServer', (what: string, x: unknown) => server(what, x))
  await page.addInitScript(`(() => {
    const standIn = (${makeMachiningBridge.toString()})((what, x) => window.__machiningServer(what, x), ${JSON.stringify(o)})
    window.__machining = standIn
    Object.defineProperty(window, 'talosMachining', { value: Object.freeze(standIn.bridge), writable: false })
  })()`)
  return server
}

/** Runs something with the controls of the stand-in, inside the page. */
export function onMachining<T, A = undefined>(page: Page, f: (s: StandIn, a: A) => T, a?: A): Promise<T> {
  return page.evaluate(`((${f.toString()})(window.__machining, ${JSON.stringify(a) ?? 'undefined'}))`) as Promise<T>
}
