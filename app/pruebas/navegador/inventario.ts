// Los controles que se ven en la página, con lo que dicen ser (para los inventarios: ningún botón muerto).
import type { Page } from '@playwright/test'

const SELECTOR = [
  'button', 'input', 'select', 'textarea', 'a[href]', 'summary', '[role="button"]', '[role="tab"]',
  '[tabindex]:not([tabindex="-1"])', '[onclick]', '.fila', '.tecla', 'canvas',
].join(', ')

export interface Visto {
  clave: string
  como: string
  hace: string | null
  todavia: boolean
  fila: boolean
}

/** Todos los controles visibles de la página ahora, con su nombre para el informe. */
export async function enumerar(page: Page): Promise<Visto[]> {
  return page.evaluate((sel) => {
    const nombre = (e: Element) => {
      const h = e as HTMLElement
      const t = (h.getAttribute('aria-label') ?? h.innerText ?? '').replace(/\s+/g, ' ').trim().slice(0, 50)
      return `${e.tagName.toLowerCase()}${h.className && typeof h.className === 'string' ? `.${h.className.split(' ')[0]}` : ''} «${t}»`
    }
    const salida: { clave: string; como: string; hace: string | null; todavia: boolean; fila: boolean }[] = []
    for (const e of document.querySelectorAll(sel)) {
      const h = e as HTMLElement
      if (!h.checkVisibility()) continue
      // Lo que vive dentro de un control ya contado (el icono de un botón) no es otro control.
      if (h.parentElement?.closest('button, summary, select') && !h.matches('button, summary, select')) continue
      salida.push({
        clave: nombre(e),
        como: h.matches('button, input, select, textarea, summary, canvas, [role="tab"], [role="button"]') ? 'control' : 'aspecto',
        hace: h.getAttribute('data-hace'),
        todavia: !!h.closest('[data-todavia]'),
        fila: h.matches('.fila:not(button):not([role="button"])'),
      })
    }
    return salida
  }, SELECTOR)
}
