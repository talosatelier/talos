import { useEffect, useId, useState, type ReactElement } from 'react'
import { IconoAviso, IconoDerecha } from '../componentes/iconos.tsx'
import { numeroFijo, t } from '../idioma/idioma.ts'
import { Notices, TouchOff } from './OperationDetail.tsx'
import { duration, toolName } from './plan-names.ts'
import { beforeFile, runOrder, touchOff, whyNoFiles } from './plan-rules.ts'
import { outdated, pending, say, type Machining, type MachiningState } from './store.ts'
import type { GcodeFile, Operation, Plan } from './types.ts'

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
  const design = state.list?.plans.find((p) => p.id === plan.id)?.design ?? 'same'
  const said = state.said
  const cannot = why === null ? (missing > 0 ? t('machining.plan.exp.missing', { n: missing }) : null) : t(`machining.plan.exp.no.${why}`)
  return (
    <div className="plan-export">
      <section className="plan-export__do" aria-label={t('machining.plan.exp.title')}>
        <p className="plan-text aviso-tenido" data-plan-no-machine>{t('machining.plan.exp.noMachine')}</p>
        {design !== 'same' && <p className="plan-text estado--mirar" data-plan-design={design}>{t(design === 'changed' ? 'machining.plan.exp.designChanged' : 'machining.plan.exp.designGone')}</p>}
        {why !== null && (
          <div className="plan-export__no" role="alert" data-plan-no-files={why}>
            <p id={whyId} className="plan-text estado--falla"><IconoAviso className="icono--peq" /> {cannot}</p>
            <ul className="lista-puntos">{plan.gcode.blocked.map((x, i) => <li key={i}>{say(x)}</li>)}</ul>
            {why === 'simulation' && <button type="button" className="boton boton--contorno" onClick={() => store.go('simulate')} data-hace="plan-ver-fallos">{t('machining.plan.exp.seeFaults')}</button>}
          </div>
        )}

        <fieldset className="plan-safety" disabled={why !== null} data-plan-safety={missing}>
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
          {why === null && cannot !== null && <span id={whyId} className="nota-herr" data-plan-why-not>{cannot}</span>}
        </div>
        {why === null && (pending(state) || outdated(state)) && <p className="plan-text estado--mirar" data-plan-files-before><IconoAviso className="icono--peq" /> {t('machining.plan.exp.before')}</p>}
        {said?.what === 'show' && !said.ok && <p className="plan-text estado--falla" role="alert" data-plan-said="show">{said.text}</p>}
      </section>

      <section className="plan-export__what" aria-label={t('machining.plan.exp.files')}>
        <h3 className="rotulo-gris">{t('machining.plan.exp.files')}<span className="rotulo-gris__cuenta">{run.length}</span></h3>
        {run.length === 0 ? <p className="plan-text texto-3">{t('machining.plan.exp.files.none')}</p> : (
          <>
            <p className="plan-text texto-3">{t(plan.gcode.mode === 'split' ? 'machining.plan.exp.mode.split' : 'machining.plan.exp.mode.m6')}</p>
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
          <button type="button" className="boton boton--contorno" disabled={state.makingPdf} onClick={() => void store.makePdf()} data-hace="plan-hacer-pdf">{t(state.makingPdf ? 'machining.plan.exp.makingPdf' : 'machining.plan.exp.pdf')}</button>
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
        <Notices notices={plan.notices} />
      </section>
    </div>
  )
}

const CostLine = ({ what, eur }: { what: string; eur: number }): ReactElement => <><dt>{what}</dt><dd>{numeroFijo(eur, 2)} €</dd></>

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
          const tool = plan.tools.find((x) => x.id === (file ?? byHand).tool)
          return [
            change && <BeforeFile key={`${file!.file}-before`} change={change} plan={plan} file={file!} columns={several ? 5 : 4} />,
            <tr key={file?.file ?? byHand!.id} {...(file ? { 'data-plan-file': file.file } : { 'data-plan-by-hand': byHand.id })}>
              {numbered && <td>{i + 1}</td>}
              <td>
                {file ? <span className="ruta">{file.file.replace(/^gcode\//, '')}</span> : <span>{say(byHand.title)}</span>}
                <span className="plan-files__steps">{t('machining.plan.exp.steps', { n: steps.length, list: steps.join(', ') })}</span>
              </td>
              <td>{tool ? `T${tool.number} · ${toolName(tool)}` : t('machining.plan.exp.severalTools')}</td>
              {several && <td className="num">{setupOf((file ?? byHand).setup)}</td>}
              <td className="num">{file ? duration(file.minutes) : t('machining.plan.byHand')}</td>
            </tr>,
          ]
        })}
      </tbody>
    </table>
  )
}

/** What is done at the machine before each file. With the part still held, only Z is touched off again. */
function BeforeFile({ change: { tool, setup }, plan, file, columns }: { change: NonNullable<ReturnType<typeof beforeFile>>; plan: Plan; file: GcodeFile; columns: number }): ReactElement {
  const op = plan.operations.find((o) => o.id === file.operations[0])
  const touch = op ? touchOff(plan, op) : null
  // Before the first file there is nothing to release or to take out.
  const first = plan.gcode.files.find((f) => f.kind === 'run') === file
  return (
    <tr className="plan-files__change" data-plan-before={file.file} data-plan-zero={setup ? 'xyz' : 'z'}>
      <td colSpan={columns}>
        <ol>
          <li>{t('machining.plan.exp.stopped')}</li>
          {setup && <li>{t(first ? 'machining.plan.exp.holdFirst' : 'machining.plan.exp.hold', { n: setup.n })}</li>}
          {tool && <li>{t(first ? 'machining.plan.exp.fitFirst' : 'machining.plan.exp.fit', { n: tool.number })}</li>}
          {setup && <li>{t(touch === null ? 'machining.plan.exp.zeroAll' : 'machining.plan.exp.zeroXY', { wcs: setup.wcs })}</li>}
          {!setup && <li>{t('machining.plan.exp.zeroZ')}</li>}
          {op && touch !== null && <li className="plan-files__touch"><TouchOff key={plan.made_at} plan={plan} op={op} /></li>}
          <li>{t('machining.plan.exp.load', { file: file.file.replace(/^gcode\//, '') })}</li>
        </ol>
      </td>
    </tr>
  )
}
