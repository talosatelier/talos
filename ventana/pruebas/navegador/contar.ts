// Cuántos caracteres se leen de verdad en una zona de la página: los que caen dentro de lo que se ve (ni recortados con
// puntos suspensivos, ni fuera de una zona que se desplaza, ni escondidos, ni solo para el lector de pantalla). Sirve
// para comparar cuánto texto hay con el boceto C, contando los dos con la misma regla.
import type { Page } from '@playwright/test'

export interface Contado { n: number; texto: string }

/** Sin contar los espacios en blanco. `entera`: cuenta también lo que se ve al desplazar la zona (no lo recortado). */
export function contarVisibles(page: Page, selector: string, entera = false): Promise<Contado> {
  return page.evaluate(([selector, entera]) => {
    const raiz = document.querySelector(selector as string)
    if (!raiz) return { n: 0, texto: '' }
    const corta = (e: Element) => {
      const s = getComputedStyle(e)
      const eje = (o: string, dentro: number, caja: number) => o === 'hidden' || o === 'clip' || (!entera && (o === 'auto' || o === 'scroll') && dentro > caja)
      return { x: eje(s.overflowX, e.scrollWidth, e.clientWidth), y: eje(s.overflowY, e.scrollHeight, e.clientHeight) }
    }
    const paseo = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT)
    let texto = ''
    const rango = document.createRange()
    for (let n = paseo.nextNode(); n; n = paseo.nextNode()) {
      const padre = n.parentElement!
      if (!padre.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || padre.closest('select, option, style, script, textarea')) continue
      const cajas: { r: DOMRect; x: boolean; y: boolean; puntos: boolean }[] = []
      for (let e: Element | null = padre; e && e !== raiz.parentElement; e = e.parentElement) {
        const c = corta(e)
        if (c.x || c.y) cajas.push({ r: e.getBoundingClientRect(), ...c, puntos: false })
      }
      const t = n.textContent ?? ''
      let visto = ''
      for (let i = 0; i < t.length; i++) {
        if (/\s/.test(t[i]!)) { visto += visto.endsWith(' ') ? '' : ' '; continue }
        rango.setStart(n, i)
        rango.setEnd(n, i + 1)
        const r = rango.getClientRects()[0]
        if (!r || r.width === 0) continue
        const cx = r.x + r.width / 2
        const cy = r.y + r.height / 2
        if (cajas.every((c) => (!c.x || (cx > c.r.left && cx < c.r.right)) && (!c.y || (cy > c.r.top && cy < c.r.bottom)))) visto += t[i]
      }
      if (visto.trim()) texto += `${visto.trim()}\n`
    }
    for (const c of raiz.querySelectorAll('input')) if (c.checkVisibility()) texto += `${c.value || c.placeholder}\n`
    return { n: texto.replace(/\s/g, '').length, texto }
  }, [selector, entera] as const)
}
