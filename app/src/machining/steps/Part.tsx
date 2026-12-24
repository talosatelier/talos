import { useState, type ReactElement } from 'react'
import { Apagado } from '../../componentes/Apagado.tsx'
import { IconoAmpliar, IconoDerecha } from '../../componentes/iconos.tsx'
import { numero, t } from '../../idioma/idioma.ts'
import { Drawing } from '../Drawing.tsx'
import { NumberBox, phaseName, Progress, Segments, Select, Trouble } from '../fields.tsx'
import { PartView } from '../PartView.tsx'
import { duration, when } from '../plan-names.ts'
import { inspected, lacksThickness, rulesHold, say, type Machining, type MachiningState } from '../store.ts'
import { MATERIALS, NEEDS, SUBSYSTEMS, type Annotation, type Hole, type Inspect, type LibraryPart, type PartRef, type PlanSummary } from '../types.ts'
import { annotationOf, defaultsOf, filterLibrary, NO_FILTER, saidOf, threadsFor, undecided } from '../wizard.ts'

/** The assembly open in the window, as the wizard needs it. */
export interface OpenAssembly { id: string; parts: string[] }

const materialName = (s: MachiningState, id: string): string => {
  const m = s.can?.materials.find((x) => x.id === id)
  return m ? say(m.name) : id
}
const mm = (x: number, d = 2): string => numero(x, d)
export const boxOf = ({ features: { box_min: a, box_max: b } }: Inspect): string => a.map((x, i) => mm(b[i]! - x)).join(' × ')

export function Part({ store, state, assembly }: { store: Machining; state: MachiningState; assembly: OpenAssembly | null }): ReactElement {
  const { part } = state.draft
  const [from, setFrom] = useState<PartRef['source']>(part?.source ?? (assembly && assembly.parts.length > 0 ? 'assembly' : 'library'))
  return (
    <div className="machining-part">
      <div className="machining-part__choose">
        <Segments
          label={t('machining.from.group')} value={from} onChange={setFrom} hace="machining-from"
          options={[['assembly', t('machining.from.assembly')], ['library', t('machining.from.library')], ['imported', t('machining.from.imported')]]}
        />
        {from === 'assembly' ? <FromAssembly store={store} state={state} assembly={assembly} />
          : from === 'library' ? <FromLibrary store={store} state={state} />
            : <Imported store={store} state={state} />}
        <Plans store={store} state={state} />
      </div>
      <Chosen store={store} state={state} />
    </div>
  )
}

function FromAssembly({ store, state, assembly }: { store: Machining; state: MachiningState; assembly: OpenAssembly | null }): ReactElement {
  if (!assembly) return <p className="machining-text texto-3">{t('machining.assembly.closed')}</p>
  if (assembly.parts.length === 0) return <p className="machining-text texto-3">{t('machining.assembly.none')}</p>
  const { part } = state.draft
  return (
    <ul className="machining-list">
      {assembly.parts.map((id) => (
        <li key={id}>
          <button
            type="button" className="fila" aria-current={part?.source === 'assembly' && part.assembly === assembly.id && part.id === id ? 'true' : undefined}
            onClick={() => store.choosePart({ source: 'assembly', assembly: assembly.id, id, params: {}, thickness_mm: null })} data-hace="machining-assembly-part"
          >
            <span className="fila__texto">{id}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

const MINUTES = ['15', '30', '60', '120'] as const

function FromLibrary({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const [filter, setFilter] = useState(NO_FILTER)
  const { can } = state
  if (!can) return <Asking state={state} />
  const any = ['', t('machining.filter.any')] as const
  const shown = filterLibrary(can.library, filter)
  return (
    <>
      <div className="machining-filters">
        <Select label={t('machining.filter.material')} value={filter.material ?? ''} options={[any, ...MATERIALS.map((m) => [m, materialName(state, m)] as const)]} onChange={(x) => setFilter({ ...filter, material: x === '' ? null : x })} hace="machining-filter" />
        <Select label={t('machining.filter.machine')} value={filter.machine ?? ''} options={[any, ...NEEDS.map((m) => [m, t(`machining.needsMachine.${m}`)] as const)]} onChange={(x) => setFilter({ ...filter, machine: x === '' ? null : x })} hace="machining-filter" />
        {can.library.some((p) => p.minutes !== null) && <Select label={t('machining.filter.minutes')} value={String(filter.minutes ?? '')} options={[any, ...MINUTES.map((m) => [m, t('machining.filter.upTo', { time: duration(Number(m)) })] as const)]} onChange={(x) => setFilter({ ...filter, minutes: x === '' ? null : Number(x) })} hace="machining-filter" />}
        <Select label={t('machining.filter.difficulty')} value={String(filter.difficulty ?? '')} options={[any, ['1', t('machining.difficulty.upTo.1')], ['2', t('machining.difficulty.upTo.2')]]} onChange={(x) => setFilter({ ...filter, difficulty: x === '' ? null : (Number(x) as 1 | 2) })} hace="machining-filter" />
      </div>
      {shown.length === 0 && (
        <p className="machining-text texto-3" role="status">
          {t('machining.library.none')} <button type="button" className="boton boton--texto" onClick={() => setFilter(NO_FILTER)} data-hace="machining-clear-filters">{t('machining.library.clear')}</button>
        </p>
      )}
      {SUBSYSTEMS.map((s) => [s, shown.filter((p) => p.subsystem === s)] as const).filter(([, parts]) => parts.length > 0).map(([s, parts]) => (
        <section key={s} className="machining-subsystem">
          <h3 className="rotulo-gris">{t(`machining.subsystem.${s}`)}</h3>
          <ul className="machining-list">{parts.map((p) => <li key={p.id}><LibraryCard p={p} store={store} state={state} /></li>)}</ul>
        </section>
      ))}
    </>
  )
}

function LibraryCard({ p, store, state }: { p: LibraryPart; store: Machining; state: MachiningState }): ReactElement {
  const { part } = state.draft
  const chosen = part?.source === 'library' && part.id === p.id
  return (
    <button
      type="button" className="fila machining-card" aria-current={chosen ? 'true' : undefined} data-hace="machining-library-part" data-part={p.id}
      // Pressing the one already chosen does not take its measures back to the usual ones.
      onClick={() => { if (!chosen) store.choosePart({ source: 'library', assembly: null, id: p.id, params: defaultsOf(p), thickness_mm: null }) }}
    >
      <span className="machining-card__thumb">{p.thumb && <Drawing data={p.thumb} />}</span>
      <span className="machining-card__text">
        <span className="machining-card__name">{say(p.name)}</span>
        <span className="machining-card__help">{say(p.description)}</span>
        <span className="machining-card__meta">
          {[materialName(state, p.material), p.minutes === null ? null : duration(p.minutes), t(`machining.difficulty.${p.difficulty}`), t(`machining.needsMachine.${p.needs}`)].filter((x) => x !== null).join(' · ')}
        </span>
      </span>
    </button>
  )
}

function Imported({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const files = state.list?.imported ?? []
  const { part } = state.draft
  const importing = state.running?.do === 'import'
  return (
    <>
      <div>
        {state.cannot === null ? <button type="button" className="boton" disabled={state.running !== null} onClick={() => void store.importFile()} data-hace="machining-import">{t('machining.import.choose')}</button> : (
          <Apagado texto={t('sim.ahoraNo', { motivo: t('machining.import.noProgram') })}>{(id) => <button type="button" className="boton" disabled aria-disabled="true" aria-describedby={id}>{t('machining.import.choose')}</button>}</Apagado>
        )}
      </div>
      <p className="machining-text texto-3">{t('machining.import.help')}</p>
      {importing && <Progress title={t('machining.import.running')} phase={phaseName(state.running!.phase)} done={state.running!.done} total={state.running!.total} onStop={() => void store.stop()} />}
      {state.said?.what === 'import' && <p className="machining-text estado--mirar" role="alert">{state.said.text}</p>}
      {state.failure?.do === 'import' && <p className="machining-text estado--mirar" role="alert" data-machining-why>{state.failure.text}</p>}
      {files.length > 0 && (
        <section className="machining-subsystem">
          <h3 className="rotulo-gris">{t('machining.import.before')}</h3>
          <ul className="machining-list">
            {files.map((id) => {
              const chosen = part?.source === 'imported' && part.id === id
              return (
                <li key={id}>
                  <button type="button" className="fila" aria-current={chosen ? 'true' : undefined} onClick={() => { if (!chosen) store.choosePart({ source: 'imported', assembly: null, id, params: {}, thickness_mm: null }) }} data-hace="machining-imported-part">
                    <span className="fila__texto">{id}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </>
  )
}

function Plans({ store, state }: { store: Machining; state: MachiningState }): ReactElement | null {
  const { list, listTrouble, opening, planTrouble } = state
  if (!listTrouble && !planTrouble && (!list || (list.plans.length === 0 && list.unreadable === 0 && list.more === 0))) return null
  return (
    <section className="machining-subsystem" data-machining-plans>
      <h3 className="rotulo-gris">{t('machining.plans')}</h3>
      {listTrouble && <p className="machining-text estado--mirar" role="alert">{listTrouble}</p>}
      {planTrouble && <p className="machining-text estado--mirar" role="alert" data-plan-trouble>{planTrouble}</p>}
      {opening && <p className="machining-text texto-3" role="status">{t('machining.plans.opening')}</p>}
      <ul className="machining-list">{list?.plans.map((p) => <li key={p.id}><PlanRow p={p} state={state} onOpen={() => void store.openPlan(p.id)} /></li>)}</ul>
      {list !== null && list.unreadable > 0 && <p className="machining-text estado--mirar">{t('machining.plans.unreadable', { n: list.unreadable })}</p>}
      {list !== null && list.more > 0 && <p className="machining-text texto-3" data-plans-more>{t('machining.plans.more', { n: list.more })}</p>}
    </section>
  )
}

function PlanRow({ p, state, onOpen }: { p: PlanSummary; state: MachiningState; onOpen: () => void }): ReactElement {
  // Of other rules, what stopped it (or did not) is not what would stop it now: that is all there is to say of it.
  const old = rulesHold(state, p.rules) === false
  const look = [old ? t('machining.plans.otherRules') : null, p.files === 'changed' ? t('machining.plans.touched') : null, p.design === 'changed' ? t('machining.plans.changed') : p.design === 'gone' ? t('machining.plans.gone') : null, p.blocked && !old ? t('machining.plans.blocked') : null].filter((x) => x !== null)
  return (
    <button type="button" className="fila machining-card" onClick={onOpen} data-hace="machining-open-plan" data-plan={p.id}>
      <span className="machining-card__text">
        <span className="machining-card__name">{say(p.name)}</span>
        <span className="machining-card__meta">{[materialName(state, p.material), p.machine, t('machining.plans.steps', { n: p.operations }), duration(p.minutes)].filter((x) => x !== '').join(' · ')}</span>
        {when(p.made_at) !== '' && <span className="machining-card__meta" data-plan-when>{when(p.made_at)}</span>}
        {p.aside !== null && <span className="machining-card__meta" data-plan-aside>{t('machining.plans.aside')}</span>}
        {look.map((x) => <span key={x} className="machining-card__meta estado--mirar" data-plan-look>{x}</span>)}
      </span>
      <IconoDerecha />
    </button>
  )
}

/** While the program has not said what it can do. */
export function Asking({ state }: { state: MachiningState }): ReactElement | null {
  return state.cannot === null ? <p className="machining-text texto-3" role="status">{t('machining.asking')}</p> : null
}

// ------------------------------------------------------------------------------------------------ the part chosen
function Chosen({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const { part, annotations } = state.draft
  const [hole, setHole] = useState<string | null>(null)
  /** The drawing alone in its row, to read its figures. */
  const [big, setBig] = useState(false)
  if (!part) return <div className="machining-part__chosen machining-empty"><p className="machining-text texto-3">{t('machining.part.none')}</p></div>
  const data = inspected(state)
  const entry = part.source === 'library' ? state.can?.library.find((p) => p.id === part.id) : undefined
  const name = data ? say(data.name) : entry ? say(entry.name) : part.id
  const running = state.running?.do === 'inspect' ? state.running : null
  const failure = state.failure?.do === 'inspect' ? state.failure : null
  const mark = hole !== null ? (data?.holes[hole] ?? null) : null
  return (
    <div className="machining-part__chosen" data-machining-part={part.id}>
      <header className="machining-part__head">
        <h2>{name}</h2>
        {data && <p className="machining-text texto-3" data-part-size>{boxOf(data)} mm · {t('machining.part.volume', { v: numero(data.features.volume_mm3 / 1000, 1) })}</p>}
      </header>
      {state.news && (
        <div className="machining-ask" role="status" data-part-news>
          <span>{[state.news.moved ? t('machining.part.moved') : null, state.news.lost > 0 ? t('machining.part.lost', { n: state.news.lost }) : null].filter(Boolean).join(' ')}</span>
        </div>
      )}
      {part.source === 'imported' && /\.dxf$/i.test(part.id) && (
        <div className="machining-fields">
          <NumberBox label={t('machining.thickness')} value={part.thickness_mm} min={0.1} max={500} decimals={2} unit="mm" onChange={(x) => store.choosePart({ ...part, thickness_mm: x })} hace="machining-thickness" />
          {lacksThickness(part) && <p className="machining-text texto-3">{t('machining.thickness.why')}</p>}
        </div>
      )}
      {entry && entry.params.length > 0 && (
        <section className="machining-subsystem">
          <h3 className="rotulo-gris">{t('machining.part.measures')}</h3>
          <div className="machining-fields">
            {entry.params.map((p) => (
              <NumberBox
                key={`${entry.id}.${p.id}`} label={say(p.name)} value={part.params[p.id] ?? p.default} min={p.min} max={p.max} decimals={p.unit === null ? 0 : 3} unit={p.unit ?? undefined}
                onChange={(x) => { if (x !== null) store.choosePart({ ...part, params: { ...part.params, [p.id]: x } }) }} hace="machining-measure"
              />
            ))}
          </div>
        </section>
      )}
      {running && <Progress title={t('machining.part.looking')} phase={phaseName(running.phase)} done={running.done} total={running.total} onStop={() => void store.stop()} />}
      {!data && state.running?.do === 'plan' && !lacksThickness(part) && <p className="machining-text" role="status" data-part-waits>{t('machining.part.waits')}</p>}
      {failure && <Trouble title={t('machining.part.failed')} text={failure.text} onRetry={() => void store.inspect()} />}
      {!data && !running && !failure && !lacksThickness(part) && state.running === null && (
        <div><button type="button" className="boton boton--contorno" onClick={() => void store.inspect()} data-hace="machining-retry">{t('machining.retry')}</button></div>
      )}
      {data && (
        <>
          <div className={big ? 'machining-part__pictures machining-part__pictures--big' : 'machining-part__pictures'}>
            <PartView name={`${part.id} ${data.sha256}`} load={() => store.previewFile('part.stl')} />
            <div className="machining-part__drawing">
              <Drawing data={data.drawing} mark={mark} label={t('machining.part.drawing', { part: name })} />
              <button type="button" className="boton-icono machining-part__enlarge" aria-pressed={big} aria-label={t('machining.part.enlarge')} onClick={() => setBig(!big)} data-hace="machining-drawing-big"><IconoAmpliar /></button>
            </div>
          </div>
          <Holes data={data} said={annotations} threads={state.can?.threads ?? []} onSay={(x) => store.set({ annotations: x })} onPoint={setHole} />
          {data.features.warnings.length > 0 && (
            <section className="machining-subsystem">
              <h3 className="rotulo-gris">{t('machining.part.notices')}</h3>
              <ul className="lista-puntos">{data.features.warnings.map((w, i) => <li key={i} className={w.level === 'info' ? undefined : 'estado--mirar'}>{say(w.text)}</li>)}</ul>
            </section>
          )}
          {entry && entry.critical.length > 0 && (
            <section className="machining-subsystem">
              <h3 className="rotulo-gris">{t('machining.part.critical')}</h3>
              <ul className="lista-puntos">{entry.critical.map((x, i) => <li key={i}>{say(x)}</li>)}</ul>
            </section>
          )}
        </>
      )}
    </div>
  )
}

/** The only fit the contract speaks of. */
const FITS = ['H7'] as const

/** Each hole and what it is. What looks like a thread is asked, all those of a size at once; until it is said, it is not taken for one. */
function Holes({ data, said, threads, onSay, onPoint }: {
  data: Inspect; said: Record<string, Annotation>; threads: readonly string[]; onSay: (x: Record<string, Annotation>) => void; onPoint: (hole: string | null) => void
}): ReactElement {
  const { holes } = data.features
  const say1 = (these: readonly Hole[], a: Annotation | null) => {
    const next = { ...said }
    for (const h of these) {
      if (a) next[h.id] = a
      else delete next[h.id]
    }
    onSay(next)
  }
  const asked = new Map<string, Hole[]>()
  for (const h of undecided(holes, said)) {
    const key = `${h.suggests} ${h.d_mm}`
    asked.set(key, [...(asked.get(key) ?? []), h])
  }
  const what = (h: Hole): string => (h.thread ? t('machining.holes.thread', { thread: h.thread }) : h.fit ? t('machining.holes.fit', { fit: h.fit }) : '')
  return (
    <section className="machining-subsystem" data-machining-holes>
      <h3 className="rotulo-gris">{t('machining.holes')} <span className="rotulo-gris__cuenta">{holes.length}</span></h3>
      {holes.length === 0 && <p className="machining-text texto-3">{t('machining.holes.none')}</p>}
      {[...asked].map(([key, these]) => {
        const thread = these[0]!.suggests!
        return (
          <div key={key} className="machining-ask" data-machining-ask={thread}>
            <span>{t('machining.holes.ask', { n: these.length, d: mm(these[0]!.d_mm), thread })}</span>
            <span className="machining-ask__answers">
              <button type="button" className="boton boton--contorno boton--peq" onClick={() => say1(these, { thread })} data-hace="machining-holes-thread">{t('machining.holes.yes', { thread })}</button>
              <button type="button" className="boton boton--contorno boton--peq" onClick={() => say1(these, { plain: true })} data-hace="machining-holes-plain">{t('machining.holes.no')}</button>
            </span>
          </div>
        )
      })}
      {holes.length > 0 && (
        <div className="machining-table" onMouseLeave={() => onPoint(null)}>
          <table className="tabla">
            <thead><tr><th>{t('machining.holes.id')}</th><th className="num">Ø</th><th className="num">{t('machining.holes.depth')}</th><th>{t('machining.holes.what')}</th></tr></thead>
            <tbody>
              {holes.map((h) => (
                <tr key={h.id} onMouseEnter={() => onPoint(h.id)} onFocus={() => onPoint(h.id)} onBlur={() => onPoint(null)} data-hole={h.id}>
                  <td className="nombre">{h.id}</td>
                  <td className="num">{mm(h.d_mm)}</td>
                  <td className="num">{h.through ? t('machining.holes.through') : mm(h.depth_mm)}</td>
                  <td>
                    <Select
                      hidden label={t('machining.holes.whatOf', { id: h.id })} value={saidOf(said[h.id])} onChange={(x) => say1([h], annotationOf(x))} hace="machining-hole"
                      options={[
                        ['', what(h) !== '' ? t('machining.holes.asPart', { what: what(h) }) : h.suggests ? t('machining.holes.unsaidMaybe', { thread: h.suggests }) : t('machining.holes.unsaid')],
                        ['plain', t('machining.holes.plain')], ...FITS.map((fit) => [`fit:${fit}`, t('machining.holes.fit', { fit })] as const),
                        ...threadsFor(h, threads).map((thread) => [`thread:${thread}`, t('machining.holes.thread', { thread })] as const),
                      ]}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
