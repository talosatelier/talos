import { useState, type ReactElement } from 'react'
import { IconElectronics } from '../componentes/iconos.tsx'
import { t } from '../idioma/idioma.ts'
import { say, written } from './names.ts'
import { firstOf } from './quoted.ts'
import { Said } from './Said.tsx'
import type { Electronics, ElectronicsState } from './store.ts'

/** The first time, and to change design: those of the project, the examples, said to be examples, and how to have one's own. */
export function Start({ store, state }: { store: Electronics; state: ElectronicsState }): ReactElement {
  const { list, listTrouble, can, cannot, running, reading, design, rules } = state
  const busy = running !== null || reading
  const again = <button type="button" className="boton boton--contorno boton--peq" onClick={() => void store.lookAgain()} data-hace="electronics-look-again">{t('electronics.askAgain')}</button>
  return (
    <div className="electronics-start" data-electronics-start>
      <div className="electronics-start__width">
        <span className="electronics-start__icon" aria-hidden="true"><IconElectronics /></span>
        <h1>{t(rules ? 'electronics.start.title' : 'electronics.start.title.noRules')}</h1>
        <p className="parrafo">{t(rules ? 'electronics.start.text' : 'electronics.start.text.noRules')}</p>
        {design && <button type="button" className="boton boton--contorno" onClick={() => store.choose(false)} data-hace="electronics-back-to-design">{t('electronics.start.back', { name: say(design.index.opened.design.name) })}</button>}

        <section aria-label={t('electronics.start.project')}>
          <h2 className="rotulo-gris">{t('electronics.start.project')}</h2>
          {listTrouble !== null ? <><p className="parrafo estado--mirar" role="alert" data-list-trouble><Said text={listTrouble} /></p>{again}</> : list === null ? <p className="parrafo" role="status">{t('electronics.start.reading')}</p>
            : !list.project ? <p className="parrafo" data-no-project>{t('electronics.start.noProject')}</p>
            : list.designs.length + list.misnamed.length === 0 ? <p className="parrafo" data-no-designs>{t('electronics.start.none')}</p> : (
              <div className="lista">
                {list.designs.map((d) => (
                  <button key={d.id} type="button" className="fila fila--doble" disabled={busy || cannot !== null} onClick={() => void store.openDesign({ source: 'project', id: d.id })} data-hace="electronics-open-own" data-design={d.id}>
                    <span className="fila__guia"><IconElectronics /></span>
                    <span className="fila__cuerpo"><span className="fila__texto">{d.name ? say(d.name) : d.id}</span><span className={d.name ? 'fila__sub' : 'fila__sub estado--mirar'}>{d.name ? `electronics/${d.id}.json` : t('electronics.start.unreadable')}</span></span>
                  </button>
                ))}
                {list.misnamed.map((f) => (
                  <button key={f} type="button" className="fila fila--doble" disabled data-hace="electronics-misnamed" data-misnamed={f}>
                    <span className="fila__guia"><IconElectronics /></span>
                    <span className="fila__cuerpo"><span className="fila__texto">{f}</span><span className="fila__sub estado--mirar">{t('electronics.start.misnamed')}</span></span>
                  </button>
                ))}
              </div>
            )}
          {list !== null && list.more > 0 && <p className="parrafo texto-mini">{t('electronics.start.more', { n: list.more })}</p>}
        </section>

        {can === null && cannot === null && <p className="parrafo" role="status" data-asking>{t('electronics.start.asking')}</p>}
        {can === null && cannot !== null && <p className="parrafo" data-example-later>{t('electronics.start.exampleLater')}</p>}
        {can !== null && can.examples.length > 0 && (
          <section aria-label={t('electronics.start.examples')}>
            <h2 className="rotulo-gris">{t('electronics.start.examples')}</h2>
            {can.examples.map((e) => (
              <article key={e.id} className="electronics-example" data-example={e.id}>
                <h3>{say(e.name)} <span className="insignia insignia--ejemplo">{t('electronics.start.example')}</span></h3>
                <Described text={written(e.description)} />
                <button type="button" className="boton" disabled={busy || cannot !== null} onClick={() => void store.openDesign({ source: 'example', id: e.id })} data-hace="electronics-open-example">{t('electronics.start.open')}</button>
              </article>
            ))}
            <p className="parrafo texto-mini">{t('electronics.start.exampleNote')}</p>
          </section>
        )}

        <section aria-label={t('electronics.start.how')}>
          <h2 className="rotulo-gris">{t('electronics.start.how')}</h2>
          <p className="parrafo">{t('electronics.start.how.text')}</p>
          <blockquote className="electronics-start__sample">{t('electronics.start.how.sample')}</blockquote>
          <p className="parrafo">{t('electronics.start.how.then')}</p>
          {list !== null && list.project && again}
        </section>
      </div>
    </div>
  )
}

/** What is said of an example before opening it: some three lines, and the rest is asked for. What matters most is written first. */
const IN_SIGHT = 300
function Described({ text }: { text: string }): ReactElement {
  const [whole, setWhole] = useState(false)
  const first = firstOf(text, IN_SIGHT)
  return (
    <p className="parrafo">
      <Said text={whole ? text : first} />
      {first !== text && <> <button type="button" className="boton boton--texto boton--peq" aria-expanded={whole} onClick={() => setWhole(!whole)} data-hace="electronics-whole-example">{t(whole ? 'electronics.findings.less' : 'electronics.findings.whole')}</button></>}
    </p>
  )
}
