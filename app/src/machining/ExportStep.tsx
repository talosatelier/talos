import { Fragment, useEffect, useId, useState, type ReactElement, type ReactNode } from 'react'
import { IconoAviso, IconoDerecha } from '../componentes/iconos.tsx'
import { numero, numeroFijo, t } from '../idioma/idioma.ts'
import { LevelMark, Notices, TouchOff } from './OperationDetail.tsx'
import { duration, toolName } from './plan-names.ts'
import { beforeCutting, beforeFile, dangers, dryRunLift, inRuns, runOrder, saidApart, sheetOf, tabsWayOut, toolChanges, toolsIn, touchOff, whyNoFiles, type Look, type Place } from './plan-rules.ts'
import { filesHeld, outdated, pending, requestOf, say, type Machining, type MachiningState } from './store.ts'
import type { GcodeFile, Operation, Plan, Tool } from './types.ts'

/** The files, once the safety list has been gone through, the process sheet and the cost. TALOS does not talk to any machine. */
export function ExportStep({ store, state, plan }: { store: Machining; state: MachiningState; plan: Plan }): ReactElement {
  const why = whyNoFiles(plan)
  const whyId = useId()
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set())
  // Another plan is another part to hold and another zero to set: it is gone through again.
  useEffect(() => setTicked(new Set()), [plan])
  const missing = plan.safety.filter((x) => !ticked.has(x.id)).length
  const run = plan.gcode.files.filter((f) => f.kind === 'run')
  const alone = plan.gcode.files.filter((f) => f.kind === 'operation')
  const stuck = filesHeld(state)
  const held = why === null ? stuck : null
  const said = state.said
  const sheet = sheetOf(plan)
  const cannot = why !== null ? t(`machining.plan.exp.no.${why}`) : held !== null ? t(`machining.plan.exp.held.${held}`) : missing > 0 ? t('machining.plan.exp.missing', { n: missing }) : null
  return (
    <div className="plan-export">
      <section className="plan-export__do" aria-label={t('machining.plan.exp.title')}>
        <p className="plan-text aviso-tenido" data-plan-no-machine>{t('machining.plan.exp.noMachine')}</p>
        <NotCut plan={plan} />
        {state.aside !== null && <p className="plan-text estado--mirar" data-plan-set-aside><IconoAviso className="icono--peq" /> {t('machining.plan.exp.aside')}</p>}
        {held !== null && (
          <div className="plan-export__no" role="alert" data-plan-held={held}>
            <p id={whyId} className="plan-text estado--falla"><IconoAviso className="icono--peq" /> {cannot}</p>
            {held === 'remade' && <button type="button" className="boton boton--contorno" onClick={() => void store.openPlan(plan.id)} data-hace="plan-ver-el-nuevo">{t('machining.plan.exp.seeNew')}</button>}
            {held === 'touched' && !outdated(state) && state.running === null && requestOf(state.draft, {}) !== null && (
              <button type="button" className="boton boton--contorno" onClick={() => void store.generate()} data-hace="plan-generar-otra-vez">{t('machining.generate.again')}</button>
            )}
            {(held === 'unknown' || held === 'no_program') && <button type="button" className="boton boton--contorno" onClick={() => void store.lookAgain()} data-hace="plan-volver-a-mirar">{t('machining.askAgain')}</button>}
          </div>
        )}
        {why !== null && (
          <div className="plan-export__no" role="alert" data-plan-no-files={why}>
            <p id={whyId} className="plan-text estado--falla"><IconoAviso className="icono--peq" /> {cannot}</p>
            <ul className="lista-puntos">{saidApart(plan).map((x, i) => <li key={i}>{say(x)}</li>)}</ul>
            {why === 'simulation' && <button type="button" className="boton boton--contorno" onClick={() => store.go('simulate')} data-hace="plan-ver-fallos">{t('machining.plan.exp.seeFaults')}</button>}
          </div>
        )}
        <Dangers store={store} state={state} plan={plan} />
        <LookFirst store={store} plan={plan} />

        <fieldset className="plan-safety" disabled={why !== null || held !== null} data-plan-safety={missing}>
          <legend className="rotulo-gris">{t('machining.plan.exp.safety')}</legend>
          {plan.material.hazards.length > 0 && <p className="plan-text" data-plan-hazards><b>{say(plan.material.name)}.</b> {plan.material.hazards.map((x) => say(x)).join(' ')}</p>}
          {plan.safety.map((x) => (
            <label key={x.id} className="plan-safety__line">
              <input
                type="checkbox" checked={ticked.has(x.id)} data-plan-safe={x.id}
                onChange={(e) => setTicked((s) => {
                  const now = new Set(s)
                  if (e.target.checked) now.add(x.id)
                  else now.delete(x.id)
                  return now
                })}
              />
              <span>{say(x.text)}</span>
            </label>
          ))}
        </fieldset>
        <div className="plan-export__buttons">
          <button type="button" className="boton" disabled={cannot !== null} aria-describedby={cannot === null ? undefined : whyId} onClick={() => void store.showFiles(true)} data-hace="plan-ensenar-ficheros">{t('machining.plan.exp.show')}</button>
          {why === null && held === null && cannot !== null && <span id={whyId} className="nota-herr" data-plan-why-not>{cannot}</span>}
        </div>
        {why === null && held === null && (pending(state) || outdated(state)) && <p className="plan-text estado--mirar" data-plan-files-before><IconoAviso className="icono--peq" /> {t('machining.plan.exp.before')}</p>}
        {said?.what === 'show' && !said.ok && <p className="plan-text estado--falla" role="alert" data-plan-said="show">{said.text}</p>}
      </section>

      <section className="plan-export__what" aria-label={t('machining.plan.exp.files')}>
        <h3 className="rotulo-gris">{t('machining.plan.exp.files')}<span className="rotulo-gris__cuenta">{run.length}</span></h3>
        {run.length === 0 ? <p className="plan-text texto-3">{t('machining.plan.exp.files.none')}</p> : (
          <>
            {sheet !== null && <p className="plan-text" data-plan-sheet>{t('machining.plan.exp.sheetSize', { a: numero(sheet[0]), b: numero(sheet[1]), c: numero(sheet[2]) })}</p>}
            <p className="plan-text texto-3" data-plan-changes-by={toolChanges(plan)}>{t(`machining.plan.exp.mode.${toolChanges(plan)}`)}</p>
            <Files rows={runOrder(plan)} plan={plan} numbered />
            {alone.length > 0 && (
              <details className="desplegable" data-plan-alone>
                <summary><IconoDerecha className="icono--peq" />{t('machining.plan.exp.alone', { n: alone.length })}</summary>
                <Files rows={alone.map((file) => ({ file, byHand: null }))} plan={plan} />
              </details>
            )}
          </>
        )}

        <h3 className="rotulo-gris">{t('machining.plan.exp.sheet')}</h3>
        <p className="plan-text texto-3">{t('machining.plan.exp.sheet.text')}</p>
        <div className="plan-export__buttons">
          <button type="button" className="boton boton--contorno" disabled={state.makingPdf || stuck !== null} aria-describedby={stuck === null ? undefined : `${whyId}-pdf`} onClick={() => void store.makePdf()} data-hace="plan-hacer-pdf">{t(state.makingPdf ? 'machining.plan.exp.makingPdf' : 'machining.plan.exp.pdf')}</button>
          {stuck !== null && <span id={`${whyId}-pdf`} className="nota-herr" data-plan-no-pdf={stuck}>{t(`machining.plan.exp.held.${stuck}`)}</span>}
        </div>
        {said?.what === 'pdf' && (
          <p className={`plan-text${said.ok ? '' : ' estado--falla'}`} role="status" data-plan-said="pdf">{said.ok ? <>{t('machining.plan.exp.pdfAt')} <span className="ruta">{said.text}</span></> : said.text}</p>
        )}

        <h3 className="rotulo-gris">{t('machining.plan.exp.timeAndCost')}</h3>
        <dl className="propiedades" data-plan-times>
          <dt>{t('machining.plan.exp.total')}</dt><dd>{t('machining.plan.time', { total: duration(plan.times.total), cut: duration(plan.times.cut), rapid: duration(plan.times.rapid), change: duration(plan.times.change) })}</dd>
          {plan.cost?.lines.map((x, i) => <CostLine key={i} what={say(x.what)} eur={x.eur} />)}
          {plan.cost && <CostLine what={t('machining.plan.exp.cost')} eur={plan.cost.total_eur} />}
        </dl>
        {plan.cost === null && <p className="plan-text texto-3" data-plan-no-cost>{t('machining.plan.exp.noCost', { step: t('machining.step.machine') })}</p>}
        {/* What is not only to know is already beside the button. */}
        <Notices notices={plan.notices.filter((n) => n.level === 'info')} />
      </section>
    </div>
  )
}

/** What nobody has tried yet. Clamps leave tabs too: it is the steps that say it. */
const NotCut = ({ plan }: { plan: Plan }): ReactElement => (
  <p className="plan-text estado--mirar" data-plan-not-cut>
    <IconoAviso className="icono--peq" /> {t('machining.plan.exp.notCut')}{plan.operations.some((o) => o.tabs !== null) && ` ${t('machining.plan.exp.notCut.tabs')}`}
  </p>
)

const CostLine = ({ what, eur }: { what: string; eur: number }): ReactElement => <><dt>{what}</dt><dd>{numeroFijo(eur, 2)} €</dd></>

/** What is dangerous in the plan, each with the way to its step: beside the button, it cannot be missed. */
function Dangers({ store, state, plan }: { store: Machining; state: MachiningState; plan: Plan }): ReactElement | null {
  const id = useId()
  const all = dangers(plan)
  // If something else has been put since, the bar over the plan already offers to generate it again.
  const wayOut = !outdated(state) && state.running === null && requestOf(state.draft, {}) !== null ? tabsWayOut(plan) : null
  const drops = Object.keys(state.overrides).length > 0
  if (all.length === 0) return null
  return (
    <section className="plan-export__no" data-plan-dangers={all.length}>
      <h3 className="rotulo-gris">{t('machining.plan.exp.dangers')}<span className="rotulo-gris__cuenta">{all.length}</span></h3>
      {all.map(({ op, notice }, i) => {
        const inside = (
          <>
            <LevelMark level="error" />
            <span id={notice === wayOut ? `${id}-why` : undefined} className="hallazgo__texto">{say(notice.text)}{op && <span className="plan-check__where">{t('machining.plan.sim.inOp', { n: op.n, title: say(op.title) })}</span>}</span>
          </>
        )
        return op === null ? (
          <Fragment key={i}>
            <div className="hallazgo" data-plan-danger={notice.code}>{inside}</div>
            {notice === wayOut && (
              <>
                {drops && <p id={`${id}-drops`} className="plan-text texto-3" data-plan-drops>{t('machining.generate.dropsChanges')}</p>}
                <button type="button" className="boton boton--contorno" aria-describedby={drops ? `${id}-why ${id}-drops` : `${id}-why`} onClick={() => void store.cutFromSheet()} data-hace="plan-cut-from-sheet">{t('machining.plan.exp.fromSheet')}</button>
              </>
            )}
          </Fragment>
        ) : (
          <button
            key={i} type="button" className="hallazgo plan-check" data-plan-danger={notice.code} data-hace="plan-ir-al-paso"
            onClick={() => {
              store.selectOp(op.id)
              store.go('generate')
            }}
          >{inside}<span className="hallazgo__ir">{t('machining.plan.sim.see')}</span></button>
        )
      })}
    </section>
  )
}

/** Beside the button too, and it stops nothing: what has to be looked at before cutting, each with the way to where it is seen. */
function LookFirst({ store, plan }: { store: Machining; plan: Plan }): ReactElement | null {
  const { looks, more } = beforeCutting(plan)
  if (looks.length === 0) return null
  return (
    <section className="plan-export__no" data-plan-looks={looks.length}>
      <h3 className="rotulo-gris">{t('machining.plan.exp.look')}<span className="rotulo-gris__cuenta">{looks.length + more}</span></h3>
      {looks.map((x, i) => <LookRow key={i} look={x} store={store} plan={plan} />)}
      {more > 0 && (
        <button type="button" className="hallazgo plan-check" onClick={() => store.go('simulate')} data-plan-looks-more={more} data-hace="plan-ver-el-resto">
          <LevelMark level="warning" /><span className="hallazgo__texto">{t('machining.plan.exp.look.more', { n: more })}</span><span className="hallazgo__ir">{t('machining.plan.sim.see')}</span>
        </button>
      )}
    </section>
  )
}

/** In one place, the whole row goes there; in several, each has its own way. */
function LookRow({ look: { code, text, times, places, see }, store, plan }: { look: Look; store: Machining; plan: Plan }): ReactElement {
  const goTo = (at?: Place) => {
    const id = at?.op?.id ?? plan.operations.find((o) => o.setup === at?.setup?.id)?.id
    if (id !== undefined) store.selectOp(id)
    if (see !== null) store.go(see)
  }
  const inside = (where: ReactNode) => (
    <>
      <LevelMark level="warning" />
      <span className="hallazgo__texto">{see === 'machine' ? t('machining.plan.exp.look.spindle') : say(text)}{times > 1 && <b className="plan-look__times" data-plan-times-said={times}> ×{times}</b>}{where !== null && <span className="plan-check__where">{where}</span>}</span>
    </>
  )
  const [place] = places
  if (see === null) return <div className="hallazgo" data-plan-look-first={code}>{inside(null)}</div>
  if (places.length > 1) {
    return (
      <div className="hallazgo" data-plan-look-first={code}>
        {inside(places.map((x, i) => (
          <button key={i} type="button" className="boton boton--texto plan-look__place" onClick={() => goTo(x)} data-hace="plan-ir-al-aviso">
            {x.op ? t('machining.plan.exp.look.step', { n: x.op.n }) : t('machining.plan.setup', { n: x.setup!.n })}
          </button>
        )))}
      </div>
    )
  }
  return (
    <button type="button" className="hallazgo plan-check" onClick={() => goTo(place)} data-plan-look-first={code} data-hace="plan-ir-al-aviso">
      {inside(place?.op ? t('machining.plan.sim.inOp', { n: place.op.n, title: say(place.op.title) }) : place?.setup ? t('machining.plan.setup', { n: place.setup.n }) : null)}
      <span className="hallazgo__ir">{t('machining.plan.sim.see')}</span>
    </button>
  )
}

type Row = { file: GcodeFile; byHand: null } | { file: null; byHand: Operation }

function Files({ rows, plan, numbered = false }: { rows: Row[]; plan: Plan; numbered?: boolean }): ReactElement {
  const several = plan.setups.length > 1
  const setupOf = (id: string) => plan.setups.find((s) => s.id === id)?.n
  return (
    <table className="tabla plan-files" data-plan-files={rows.length}>
      <thead>
        <tr>
          {numbered && <th>{t('machining.plan.exp.order')}</th>}<th>{t('machining.plan.exp.file')}</th><th>{t('machining.plan.exp.tool')}</th>{several && <th className="num">{t('machining.plan.exp.setup')}</th>}
          <th className="num">{t('machining.plan.exp.time')}</th>
        </tr>
      </thead>
      <tbody>
        {rows.flatMap(({ file, byHand }, i) => {
          const change = numbered && file ? beforeFile(plan, file) : null
          const steps = file ? file.operations.map((id) => plan.operations.find((o) => o.id === id)?.n).filter((n) => n !== undefined) : [byHand.n]
          const tools = file ? toolsIn(plan, file) : plan.tools.filter((x) => x.id === byHand.tool)
          return [
            change && <BeforeFile key={`${file!.file}-before`} change={change} plan={plan} file={file!} columns={several ? 5 : 4} />,
            <tr key={file?.file ?? byHand!.id} {...(file ? { 'data-plan-file': file.file } : { 'data-plan-by-hand': byHand.id })}>
              {numbered && <td>{i + 1}</td>}
              <td>
                {file ? <span className="ruta">{file.file.replace(/^gcode\//, '')}</span> : <span>{say(byHand.title)}</span>}
                <span className="plan-files__steps">{t('machining.plan.exp.steps', { n: steps.length, list: inRuns(steps).map((x) => (typeof x === 'number' ? x : t('machining.plan.exp.range', { from: x[0], to: x[1] }))).join(', ') })}</span>
              </td>
              <td><ToolsOf tools={tools} /></td>
              {several && <td className="num">{setupOf((file ?? byHand).setup)}</td>}
              <td className="num">{file ? duration(file.minutes) : t('machining.plan.byHand')}</td>
            </tr>,
          ]
        })}
      </tbody>
    </table>
  )
}

/** Several, in the order the file asks for them. */
const ToolsOf = ({ tools }: { tools: Tool[] }): ReactElement => {
  const name = (x: Tool) => `T${x.number} · ${toolName(x)}`
  return tools.length === 1 ? <>{name(tools[0]!)}</> : <ol className="plan-files__tools">{tools.map((x, i) => <li key={i}>{name(x)}</li>)}</ol>
}

/** What is done at the machine before each file. With the part still held, only Z is touched off again. */
function BeforeFile({ change: { tool, setup }, plan, file, columns }: { change: NonNullable<ReturnType<typeof beforeFile>>; plan: Plan; file: GcodeFile; columns: number }): ReactElement {
  const op = plan.operations.find((o) => o.id === file.operations[0])
  const touch = op ? touchOff(plan, op) : null
  // Before the first file there is nothing to release or to take out.
  const first = plan.gcode.files.find((f) => f.kind === 'run') === file
  const lift = dryRunLift(plan, file.setup)
  return (
    <tr className="plan-files__change" data-plan-before={file.file} data-plan-zero={setup ? 'xyz' : 'z'}>
      <td colSpan={columns}>
        <ol>
          <li>{t('machining.plan.exp.stopped')}</li>
          {setup && <li>{t(first ? (sheetOf(plan) === null ? 'machining.plan.exp.holdFirst' : 'machining.plan.exp.holdSheetFirst') : 'machining.plan.exp.hold', { n: setup.n })}</li>}
          {tool && <li>{t(first ? 'machining.plan.exp.fitFirst' : 'machining.plan.exp.fit', { n: tool.number })}</li>}
          {setup && <li>{t(touch === null ? 'machining.plan.exp.zeroAll' : 'machining.plan.exp.zeroXY', { wcs: setup.wcs })}</li>}
          {/* Loaded before touching off: the next thing is to run it in the air. */}
          <li>{t('machining.plan.exp.load', { file: file.file.replace(/^gcode\//, '') })}</li>
          {!setup && <li>{t('machining.plan.exp.zeroZ')}</li>}
          {op && touch !== null && <li className="plan-files__touch"><TouchOff key={plan.made_at} plan={plan} op={op} lift={lift} /></li>}
          {(touch === null || touch === 'nowhere') && <li data-plan-dry="any">{t('machining.plan.exp.dryAny', { mm: lift })}</li>}
        </ol>
      </td>
    </tr>
  )
}
