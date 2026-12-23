import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactElement, type RefObject } from 'react'
import { modoPruebas } from '../conexion.ts'
import { IconoEncuadrar } from '../componentes/iconos.tsx'
import { leerStlBinario } from '../dominio/stl.ts'
import { t, type ClaveSimple } from '../idioma/idioma.ts'
import type { Vista } from '../visor/visor.ts'
import { ExportStep } from './ExportStep.tsx'
import { OperationDetail } from './OperationDetail.tsx'
import { OperationList } from './OperationList.tsx'
import { duration } from './plan-names.ts'
import { nearestTime, trackOf, type Track } from './plan-path.ts'
import { toolOf } from './plan-rules.ts'
import { readMoves } from './read.ts'
import { SimulateStep } from './SimulateStep.tsx'
import { say, type Machining, type MachiningState } from './store.ts'
import type { Check, Operation, Plan } from './types.ts'
import { PlanViewer, type Layers } from './viewer.ts'

declare global {
  interface Window {
    /** Only if the app was started for tests: the viewer of the plan on screen. */
    __planViewer?: PlanViewer
  }
}

/** The plan on screen: setups, operations and their paths, and the steps «Simulate» and «Export». */
export function PlanView({ store, state, plan, step }: { store: Machining; state: MachiningState; plan: Plan; step: 'generate' | 'simulate' | 'export' }): ReactElement {
  /** The fault being looked at; `n` goes up so that choosing it again goes back to it. */
  const [fault, setFault] = useState<{ check: Check; n: number } | null>(null)
  useEffect(() => setFault(null), [plan, step])
  const op = plan.operations.find((o) => o.id === state.op) ?? plan.operations[0] ?? null
  const choose = (id: string) => {
    setFault(null)
    store.selectOp(id)
  }
  const goToFault = (check: Check) => {
    const id = check.op ?? plan.operations.find((o) => o.setup === check.setup)?.id
    if (id === undefined) return
    store.selectOp(id)
    setFault((f) => ({ check, n: (f?.n ?? 0) + 1 }))
  }
  return (
    <section className="plan-view" data-plan={plan.id} data-plan-step={step} aria-label={t('machining.plan.title', { part: say(plan.part.name) })}>
      {step === 'export' ? <ExportStep store={store} state={state} plan={plan} /> : (
        <div className="plan-view__grid">
          <OperationList plan={plan} op={op} overrides={state.overrides} choose={choose} />
          <Stage store={store} plan={plan} op={op} fault={fault} left={step === 'simulate'} />
          {step === 'simulate' ? <SimulateStep state={state} plan={plan} op={op} fault={fault?.check ?? null} goTo={goToFault} />
            : op && <OperationDetail key={op.id} store={store} state={state} plan={plan} op={op} />}
        </div>
      )}
    </section>
  )
}

const VIEWS: [Vista, ClaveSimple][] = [['frente', 'visor.vista.frente'], ['lado', 'visor.vista.lado'], ['planta', 'visor.vista.planta'], ['iso', 'visor.vista.iso']]
const EXTRAS = ['stock', 'jaws', 'rapids'] as const

/** The viewer with its tools. `left`: it opens showing what is left of the block, not the part. */
function Stage({ store, plan, op, fault, left }: { store: Machining; plan: Plan; op: Operation | null; fault: { check: Check; n: number } | null; left: boolean }): ReactElement {
  const host = useRef<HTMLDivElement>(null)
  const viewer = useRef<PlanViewer | null>(null)
  const [trouble, setTrouble] = useState<Record<string, string>>({})
  const [layers, setLayers] = useState<Layers>({ body: left ? 'result' : 'part', stock: true, jaws: true, rapids: true })
  const [tracks, setTracks] = useState<ReadonlyMap<string, Track>>(new Map())
  const setup = plan.setups.find((s) => s.id === op?.setup) ?? plan.setups[0] ?? null
  const tell = useCallback((what: string, e: unknown) => setTrouble((x) => ({ ...x, [what]: e instanceof Error ? e.message : String(e) })), [])

  // What puts things in the viewer goes in layout effects: the passive ones of `Transport`, which move the tool, come after all of them.
  useLayoutEffect(() => {
    try {
      const v = new PlanViewer(host.current!)
      viewer.current = v
      const tests = modoPruebas(window.talos)
      if (tests) window.__planViewer = v
      return () => {
        v.close()
        viewer.current = null
        if (tests) delete window.__planViewer
      }
    } catch {
      setTrouble((x) => ({ ...x, viewer: t('machining.plan.viewer.none') }))
      return undefined
    }
  }, [])

  // The part is the same in all the setups.
  useLayoutEffect(() => {
    let stale = false
    setTrouble((x) => Object.fromEntries(Object.entries(x).filter(([k]) => k === 'viewer')))
    viewer.current?.putPart(null)
    store.file('part.stl').then((b) => { if (!stale) viewer.current?.putPart(leerStlBinario(b)) }).catch((e: unknown) => { if (!stale) tell('part', e) })
    return () => { stale = true }
  }, [store, plan, tell])

  const seen = useRef('')
  const chosen = useRef(op)
  chosen.current = op
  useLayoutEffect(() => {
    if (!setup) return undefined
    let stale = false
    const place = `${plan.id}/${setup.id}`
    viewer.current?.putSetup(setup, seen.current === place)
    seen.current = place
    setTracks(new Map())
    const mine = plan.operations.filter((o) => o.setup === setup.id && o.path !== null)
    const machine = plan.request.machine
    // The one being looked at goes first; then the rest, one by one, without stopping the page.
    void (async () => {
      for (const o of mine.toSorted((a, b) => Number(b.id === chosen.current?.id) - Number(a.id === chosen.current?.id))) {
        try {
          const moves = readMoves(await store.file(o.path!))
          if (stale) return
          const track = trackOf(moves, { feed: o.feed_mm_min, plunge: o.plunge_mm_min, rapid: machine.rapid_mm_min }, o.time)
          viewer.current?.putPath(o.id, track)
          setTracks((m) => new Map(m).set(o.id, track))
        } catch (e) {
          if (stale) return
          tell(o.id, t('machining.plan.viewer.noPath', { op: say(o.title), why: e instanceof Error ? e.message : String(e) }))
        }
      }
    })()
    return () => { stale = true }
  }, [store, plan, setup, tell])

  useLayoutEffect(() => { viewer.current?.choose(op, op && toolOf(plan, op)) }, [plan, setup, op])

  useEffect(() => { setLayers((l) => ({ ...l, body: left ? 'result' : 'part' })) }, [left])
  useLayoutEffect(() => { viewer.current?.putLayers(layers) }, [layers])
  const result = plan.simulation.results.find((r) => r.setup === setup?.id)?.file ?? null
  const wantsResult = layers.body === 'result'
  useEffect(() => {
    if (!wantsResult || result === null) return undefined
    let stale = false
    store.file(result).then((b) => { if (!stale) viewer.current?.putResult(leerStlBinario(b)) }).catch((e: unknown) => { if (!stale) tell('result', e) })
    return () => { stale = true }
  }, [store, plan, setup, result, wantsResult, tell])

  const track = op === null ? null : (tracks.get(op.id) ?? null)
  const faultAt = fault?.check.at ?? null
  useEffect(() => {
    if (!fault || !faultAt) viewer.current?.unmark()
    else viewer.current?.signal(faultAt, fault.check.level)
  }, [fault, faultAt, setup])

  return (
    <div className="visor plan-stage" role="group" aria-label={t('machining.plan.viewer')}>
      <header className="visor__cabecera">
        <span className="visor__titulo">
          {setup && <span data-plan-setup={setup.id}>{t('machining.plan.setupOf', { n: setup.n, total: plan.setups.length })} · <b>{say(setup.title)}</b></span>}
        </span>
        <span className="segmentado plan-stage__body" role="group" aria-label={t('machining.plan.viewer.body')}>
          <button type="button" className="segmentado__opcion" aria-pressed={layers.body === 'part'} onClick={() => setLayers({ ...layers, body: 'part' })} data-hace="plan-ver-pieza">{t('machining.plan.viewer.part')}</button>
          <button
            type="button" className="segmentado__opcion" aria-pressed={layers.body === 'result'} disabled={result === null} title={result === null ? t('machining.plan.viewer.noResult') : t('machining.plan.viewer.result.title')}
            onClick={() => setLayers({ ...layers, body: 'result' })} data-hace="plan-ver-resultado"
          >{t('machining.plan.viewer.result')}</button>
        </span>
      </header>
      <div className="visor__lienzo">
        <div ref={host} className="visor-host" data-plan-viewer />
        {Object.keys(trouble).length > 0 && (
          <ul className="flotante plan-stage__trouble" role="alert" data-plan-trouble>{Object.entries(trouble).map(([k, x]) => <li key={k}>{x}</li>)}</ul>
        )}
      </div>
      {op && <Transport key={`${plan.made_at}/${op.id}`} viewer={viewer} op={op} track={track} fault={faultAt && fault ? { at: faultAt, n: fault.n } : null} />}
      <footer className="visor__pie visor-herramientas" role="group" aria-label={t('visor.herramientas')}>
        <span className="grupo-herr" role="group" aria-label={t('visor.vistas')}>
          <span className="segmentado">
            {VIEWS.map(([v, name]) => <button key={v} type="button" className="segmentado__opcion" onClick={() => viewer.current?.view(v)} data-hace="plan-vista" data-vista={v}>{t(name)}</button>)}
          </span>
          <button type="button" className="boton-icono" title={t('visor.encuadrar')} aria-label={t('visor.encuadrar')} onClick={() => viewer.current?.fit()} data-hace="plan-encuadrar"><IconoEncuadrar /></button>
        </span>
        <span className="separador-herr" />
        <span className="grupo-herr" role="group" aria-label={t('machining.plan.viewer.also')}>
          <span className="segmentado">
            {EXTRAS.map((k) => (
              <button key={k} type="button" className="segmentado__opcion" aria-pressed={layers[k]} onClick={() => setLayers({ ...layers, [k]: !layers[k] })} data-hace="plan-capa" data-capa={k}>{t(`machining.plan.viewer.${k}`)}</button>
            ))}
          </span>
        </span>
      </footer>
    </div>
  )
}

const SPEEDS = [1, 10, 60] as const

/** Runs the tool along the path of the operation: dragging, or by itself with the times of the plan. */
function Transport({ viewer, op, track, fault }: { viewer: RefObject<PlanViewer | null>; op: Operation; track: Track | null; fault: { at: Check['at']; n: number } | null }): ReactElement {
  const [minute, setMinute] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(10)
  const now = useRef(0)
  const total = track?.total ?? 0
  const goTo = useCallback((x: number) => {
    now.current = x
    setMinute(x)
    viewer.current?.goTo(x)
  }, [viewer])

  useEffect(() => {
    if (!playing || total === 0) return undefined
    let [frame, before] = [0, performance.now()]
    const step = (at: number) => {
      const next = Math.min(total, now.current + Math.max(0, at - before) / 60_000 * speed)
      before = at
      goTo(next)
      if (next < total) frame = requestAnimationFrame(step)
      else setPlaying(false)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [playing, total, speed, goTo])

  useEffect(() => {
    if (!fault?.at || !track) return
    setPlaying(false)
    goTo(nearestTime(track, fault.at))
    // A fault looked at again is another `n`, with the same place.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fault?.n, track, goTo])

  if (op.path === null) return <div className="plan-transport" data-plan-transport="none"><span className="nota-herr">{t(op.manual ? 'machining.plan.transport.byHand' : 'machining.plan.transport.noPath')}</span></div>
  const ready = total > 0
  return (
    <div className="plan-transport" role="group" aria-label={t('machining.plan.transport')} data-plan-transport={ready ? 'ready' : 'reading'}>
      <button
        type="button" className="boton-icono" disabled={!ready} aria-label={t(playing ? 'machining.plan.transport.pause' : 'machining.plan.transport.play')} title={t(playing ? 'machining.plan.transport.pause' : 'machining.plan.transport.play')} data-hace="plan-reproducir"
        onClick={() => {
          if (!playing && now.current >= total) goTo(0)
          setPlaying(!playing)
        }}
      >
        <svg className="icono" viewBox="0 0 16 16" aria-hidden="true">{playing ? <path d="M5.5 3.5v9M10.5 3.5v9" /> : <path d="M5 3l7.5 5L5 13z" />}</svg>
      </button>
      <input
        type="range" className="deslizador" min={0} max={total || 1} step="any" value={minute} disabled={!ready} aria-label={t('machining.plan.transport.at')} aria-valuetext={t('machining.plan.transport.of', { now: duration(minute), total: duration(total) })} data-hace="plan-recorrido"
        onChange={(e) => {
          setPlaying(false)
          goTo(Number(e.target.value))
        }}
        // «any» makes the arrows go by hundredths of a minute: here, by hundredths of the path.
        onKeyDown={(e) => {
          const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]
          if (by === undefined) return
          e.preventDefault()
          setPlaying(false)
          goTo(Math.min(total, Math.max(0, now.current + by * total / 100)))
        }}
      />
      <span className="plan-transport__time" data-plan-time>{t('machining.plan.transport.of', { now: duration(minute), total: duration(total) })}</span>
      <span className="segmentado" role="group" aria-label={t('machining.plan.transport.speed')}>
        {SPEEDS.map((x) => <button key={x} type="button" className="segmentado__opcion" aria-pressed={speed === x} onClick={() => setSpeed(x)} data-hace="plan-velocidad">×{x}</button>)}
      </span>
    </div>
  )
}
