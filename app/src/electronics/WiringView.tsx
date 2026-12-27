import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import { IconoEncuadrar } from '../componentes/iconos.tsx'
import { t, type ClaveSimple } from '../idioma/idioma.ts'
import { useIdioma } from '../idioma/react.ts'
import { modoPruebas } from '../conexion.ts'
import { keepBodies } from './mechanics.ts'
import { Named } from './Named.tsx'
import type { Electronics, ElectronicsState, OpenDesign } from './store.ts'
import { WiringViewer, type Body, type Pointed, type View } from './three/viewer.ts'
import type { Function } from './types.ts'
import { drawAll, undrawnNotes, withRest, type Drawn } from './undrawn.ts'

declare global {
  interface Window {
    /** Only if the app was started for tests: the viewer of the wiring on screen. */
    __wiringViewer?: WiringViewer
  }
}
const VIEWS: [View, ClaveSimple][] = [['front', 'visor.vista.frente'], ['side', 'visor.vista.lado'], ['top', 'visor.vista.planta'], ['iso', 'visor.vista.iso']]
const bufferOf = (b: Uint8Array): ArrayBuffer => (b.byteOffset === 0 && b.byteLength === b.buffer.byteLength ? b.buffer : b.slice().buffer) as ArrayBuffer

/** «3D wiring»: the viewer of three/viewer.ts and its tools. It stays made while the other views are on screen: its camera is not lost. */
export function WiringView({ store, state, design, bodies: given, shown }: {
  store: Electronics; state: ElectronicsState; design: OpenDesign
  /** The mechanics of the assembly that is open, if the design is of it. */
  bodies: Body[] | null
  shown: boolean
}): ReactElement {
  const lang = useIdioma()
  const held = useRef<Body[] | null>(null)
  const bodies = held.current = keepBodies(held.current, given)
  const host = useRef<HTMLDivElement>(null)
  const viewer = useRef<WiringViewer | null>(null)
  const [none, setNone] = useState(false)
  const [lost, setLost] = useState(false)
  const [drawing, setDrawing] = useState(true)
  /** What came of drawing it: null, not yet; 'broken', nothing of it can be relied on. */
  const [drawn, setDrawn] = useState<Drawn | 'broken' | null>(null)
  const [under, setUnder] = useState<Pointed | null>(null)
  const { selection, related, finding, hidden, mechanics, ghost, explode, flow, byFunction, from, pointed } = state
  const { opened } = design.index

  useLayoutEffect(() => {
    try {
      const v = new WiringViewer(host.current!, { label: t('electronics.wiring.canvas') })
      viewer.current = v
      setLost(false)
      v.onPick = (what) => store.select(what)
      v.onHover = setUnder
      v.onLost = setLost
      const tests = modoPruebas(window.talos)
      if (tests) window.__wiringViewer = v
      return () => {
        v.destroy()
        viewer.current = null
        if (tests) delete window.__wiringViewer
      }
    } catch {
      setNone(true)
      return undefined
    }
  }, [store])

  useEffect(() => {
    const v = viewer.current
    if (!v) return undefined
    let stale = false
    setDrawing(true)
    setDrawn(null)
    // It draws the mechanics a few at a time: until the last one is in, it is still drawing.
    drawAll(v, opened, bodies, (file) => store.file(file).then(bufferOf), () => !stale).then((all) => {
      if (stale || !all) return
      setDrawn(all)
      setDrawing(false)
    }).catch(() => { if (!stale) { setDrawn('broken'); setDrawing(false) } })
    return () => { stale = true }
  }, [store, opened, bodies])

  const layers = useMemo(() => {
    const { nets } = opened.design
    const seen = <T,>(all: T[], off: ReadonlySet<T>) => (off.size === 0 ? null : new Set(all.filter((x) => !off.has(x))))
    return { functions: seen<Function>(nets.map((n) => n.function), hidden.functions), voltages: seen(nets.map((n) => n.voltage_v), hidden.voltages), mechanics, colours: byFunction ? 'function' as const : 'insulation' as const }
  }, [opened, hidden, mechanics, byFunction])
  useEffect(() => { viewer.current?.layers(layers) }, [layers])
  /** What the 3D is told that is chosen: with a finding, the first thing it is about; the rest goes in what is lit. */
  const what = selection ?? (finding === null ? null : opened.check?.findings[finding]?.at[0] ?? null)
  // A wire at a time: the viewer lights up all those of a line that it is given, and here only some of them may be lit.
  useEffect(() => { viewer.current?.select(what, related && { ...related, nets: new Set() }) }, [opened, what, related])
  useEffect(() => { viewer.current?.ghost(ghost) }, [ghost])
  useEffect(() => { viewer.current?.explode(explode) }, [explode])
  useEffect(() => { viewer.current?.flow(flow && shown) }, [flow, shown])
  const seenFrom = useRef(from)
  useEffect(() => {
    if (seenFrom.current !== from) viewer.current?.view(from.view)
    seenFrom.current = from
  }, [from])
  const lastPointed = useRef(pointed)
  useEffect(() => {
    // Not until it is on screen: with nowhere to draw, there is nothing to fit it to.
    if (!shown || drawing || lastPointed.current === pointed) return
    lastPointed.current = pointed
    if (selection) viewer.current?.fit(selection)
    else viewer.current?.fit(finding !== null && opened.check?.findings[finding]?.at.length === 1 ? what! : undefined)
  }, [pointed, shown, drawing, selection, finding, opened, what])

  const named = under ?? selection
  const seen = drawn === 'broken' ? null : drawn
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const notes = useMemo(() => undrawnNotes(design.index, seen?.said ?? [], seen?.any), [design.index, seen, lang])
  return (
    <div className="visor wiring" hidden={!shown} role="group" aria-label={t('electronics.view.wiring')} data-wiring={drawing ? 'drawing' : 'ready'}>
      <div className="visor__lienzo">
        <div ref={host} className="visor-host" data-wiring-host />
        {none && <p className="flotante wiring__note" role="alert" data-wiring-none>{t('electronics.wiring.none')}</p>}
        {!none && lost && <p className="flotante wiring__note" role="alert" data-wiring-lost>{t('electronics.wiring.lost')}</p>}
        {!none && !lost && drawing && <p className="flotante wiring__note" role="status">{t('electronics.wiring.drawing')}</p>}
        {!none && !lost && !drawing && (drawn === 'broken' || notes.length > 0 || (seen?.failed.length ?? 0) > 0) && (
          <div className="flotante wiring__note" data-wiring-notes>
            {drawn === 'broken' && <div role="alert" data-wiring-failed>{t('electronics.wiring.broken')}</div>}
            {seen && seen.failed.length > 0 && <div role="alert" data-wiring-failed>{withRest(t('electronics.wiring.unread.files', { files: seen.failed.join(', ') }), seen.any)}</div>}
            {notes.map((n) => <div key={n.why} role={n.alert ? 'alert' : 'status'} {...(n.alert ? { 'data-wiring-failed': true } : {})} data-wiring-said={n.why}>{n.text}</div>)}
          </div>
        )}
        {!none && named && <p className="flotante wiring__under" data-wiring-under><Named x={design.index} of={named} /></p>}
      </div>
      <footer className="visor__pie visor-herramientas" role="group" aria-label={t('visor.herramientas')}>
        <span className="grupo-herr" role="group" aria-label={t('visor.vistas')}>
          <span className="segmentado">
            {VIEWS.map(([v, name]) => <button key={v} type="button" className="segmentado__opcion" disabled={none} onClick={() => store.seeFrom(v)} data-hace="electronics-from" data-from={v}>{t(name)}</button>)}
          </span>
          <button type="button" className="boton-icono" disabled={none} title={t(selection ? 'electronics.wiring.fit' : 'electronics.wiring.fitAll')} aria-label={t(selection ? 'electronics.wiring.fit' : 'electronics.wiring.fitAll')} onClick={() => viewer.current?.fit(selection ?? undefined)} data-hace="electronics-frame"><IconoEncuadrar /></button>
        </span>
        {seen?.approximate && <span className="flotante__texto" data-wiring-approximate>{t('electronics.wiring.approximate')}</span>}
      </footer>
    </div>
  )
}
