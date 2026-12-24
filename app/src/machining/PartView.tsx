import { useEffect, useRef, useState, type ReactElement } from 'react'
import { leerStlBinario, type MallaLeida } from '../dominio/stl.ts'
import { t } from '../idioma/idioma.ts'
import { Visor } from '../visor/visor.ts'

const AT_ORIGIN = { position_mm: [0, 0, 0] as [number, number, number] }

/** The part looked at, in 3D, on its own. `load` gives its STL; `name` says which part it is: when it changes, it is loaded again. */
export function PartView({ name, load }: { name: string; load: () => Promise<Uint8Array> }): ReactElement {
  const host = useRef<HTMLDivElement>(null)
  const viewer = useRef<Visor | null>(null)
  const [why, setWhy] = useState<string | null>(null)
  useEffect(() => {
    let v: Visor
    try {
      v = new Visor(host.current!)
    } catch (e) {
      setWhy(e instanceof Error ? e.message : String(e))
      return
    }
    viewer.current = v
    return () => {
      viewer.current = null
      v.destruir()
    }
  }, [])
  useEffect(() => {
    let current = true
    const show = (mesh: MallaLeida | null) => {
      if (!current || !viewer.current) return
      viewer.current.ponerConjunto({ clave: name, piezas: mesh ? [{ id: name, malla: mesh, colocacion: AT_ORIGIN }] : [], componentes: [], tornillos: [] })
      host.current?.setAttribute('data-part-shown', mesh ? String(mesh.triangulos) : '')
    }
    load().then((b) => {
      const mesh = leerStlBinario(b)
      if (current) setWhy(null)
      show(mesh)
    }).catch((e: unknown) => {
      if (!current) return
      setWhy(e instanceof Error ? e.message : String(e))
      show(null)
    })
    return () => { current = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name])
  return (
    <div className="machining-view" data-part-view>
      <div ref={host} className="visor-host" role="img" aria-label={t('machining.part.view')} />
      {why !== null && <p className="machining-view__why machining-text estado--mirar" role="alert">{t('machining.part.noView', { why })}</p>}
    </div>
  )
}
