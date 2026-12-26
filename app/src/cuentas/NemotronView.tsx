// Settings → Accounts → «NVIDIA Nemotron models»: the open models of NVIDIA to run on this computer or on a server of one's own, what
// each one asks for and how to get it (`nemotron.json`). It says when one is larger than this computer, and never stops anybody
// from adding it: the graphics card may be in another one. The name of NVIDIA goes only as text, with the line on its trademarks.
import { Fragment, useEffect, useId, useRef, useState, type ReactElement, type ReactNode } from 'react'
import type { MemoriaEquipo, ModelosLocales, PuenteAgentes } from '../api/agentes.ts'
import { IconoVolver } from '../componentes/iconos.tsx'
import { miles, t } from '../idioma/idioma.ts'
import { useIdioma } from '../idioma/react.ts'
import { pedir } from './cuentas.ts'
import CATALOGUE_DATA from './nemotron.json' with { type: 'json' }
import {
  comparedWith, dateText, entryText, figure, imagesText, inOllama, languageNames, languagesText, largerText, largerThan, largerWay, licenseText, llamaCommand, memoryBelowFiles, memoryLines, memorySentence, needsSeveralCards, parserText, readMemory, sizeText, triedText, unbroken, vllmCommand,
  type NemotronCatalogue, type NemotronModel,
} from './nemotron.ts'

const CATALOGUE = CATALOGUE_DATA as unknown as NemotronCatalogue
/** What Ollama recommends for an agent (the launcher says it too when launching: `MINIMO` in proveedores.ts). */
const AGENT_TOKENS = 64_000

export type AddWith = 'ollama' | 'lmstudio' | 'compatible'
type Memory = { state: 'asking' } | { state: 'known'; memory: MemoriaEquipo } | { state: 'notRead'; text: string }

/** The row that leads here, in the list of accounts and in «Add an account». */
export function NemotronEntry({ onOpen, focus = false }: { onOpen: () => void; focus?: boolean }): ReactElement {
  const button = useRef<HTMLButtonElement>(null)
  // Back from the view: the keyboard goes on from where it was.
  useEffect(() => {
    if (focus) button.current?.focus()
  }, [focus])
  return (
    <div className="ajuste nemotron-entry" data-nemotron-entry>
      <div>
        <div className="ajuste__nombre">{t('nemotron.entry.name')}</div>
        <div className="ajuste__texto">{entryText(CATALOGUE.models)}</div>
      </div>
      <div className="ajuste__control"><button ref={button} type="button" className="boton boton--secundario boton--peq" onClick={onOpen} data-hace="cuentas-nemotron">{t('nemotron.entry.button')}</button></div>
    </div>
  )
}

export function NemotronView({ bridge, ollama, backTo, onBack, onAdd }: {
  bridge: PuenteAgentes; ollama: ModelosLocales | null; backTo: string; onBack: () => void; onAdd: (provider: AddWith, model?: string) => void
}): ReactElement {
  useIdioma()
  const [memory, setMemory] = useState<Memory>({ state: 'asking' })
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set())
  const back = useRef<HTMLButtonElement>(null)
  const id = useId()
  useEffect(() => back.current?.focus(), [])
  useEffect(() => {
    let alive = true
    void pedir(bridge, { tipo: 'equipo.memoria' }, readMemory).then((r) => {
      if (alive) setMemory(r.ok ? { state: 'known', memory: r.dato } : { state: 'notRead', text: r.texto })
    })
    return () => { alive = false }
  }, [bridge])
  const known = memory.state === 'known' ? memory.memory : null
  const toggle = (model: string) => setOpen((o) => {
    const next = new Set(o)
    if (!next.delete(model)) next.add(model)
    return next
  })
  return (
    <>
      <nav aria-label={t('cuentas.migas')} className="cabeza-alta nemotron-path">
        <button ref={back} type="button" className="boton boton--texto" onClick={onBack} data-hace="nemotron-volver"><IconoVolver />{backTo}</button>
        <span className="miga-barra" aria-hidden="true">/</span>
        <span className="texto-peq" aria-current="page">{t('nemotron.title')}</span>
      </nav>
      <div className="hoja-titulo"><h1>{t('nemotron.title')}</h1><p data-nemotron-tried>{t('nemotron.intro')} {triedText(CATALOGUE.models)}</p></div>
      <p className="ajustes-nota nemotron-memory" role="status" data-nemotron-memory={memory.state}>
        {memory.state === 'asking' && t('nemotron.memory.asking')}
        {memory.state === 'notRead' && t('nemotron.memory.notRead', { text: memory.text })}
        {known && <>{t('nemotron.memory.this', { memory: memorySentence(known) })}{comparedWith(known) !== null && ` ${comparedWith(known)}`}</>}
      </p>
      <p className="ajustes-nota">{t('nemotron.notAPromise')}</p>
      <p className="ajustes-nota" data-nemotron-formats>{t('nemotron.formats')}</p>
      <table className="tabla nemotron-table" data-nemotron-table>
        <thead><tr>
          <th>{t('nemotron.col.model')}</th><th>{t('nemotron.col.download')}</th><th>{t('nemotron.col.memory')}</th><th>{t('nemotron.col.context')}</th><th>{t('nemotron.col.images')}</th><th>{t('nemotron.col.languages')}</th>
          <th><span className="solo-lector">{t('nemotron.col.get')}</span></th>
        </tr></thead>
        <tbody>
          {CATALOGUE.models.map((m) => {
            const larger = largerThan(m, known)
            const lines = memoryLines(m, true)
            const isOpen = open.has(m.id)
            return (
              <Fragment key={m.id}>
                <tr className={larger || isOpen ? 'nemotron-goes-on' : undefined} data-nemotron-model={m.id}>
                  <td>
                    {m.name}
                    {m.tried && <> <span className="insignia insignia--bien">{t('nemotron.tried.badge')}</span></>}
                    {inOllama(m, ollama) && <> <span className="insignia insignia--bien" data-nemotron-in-ollama>{t('nemotron.inOllama')}</span></>}
                  </td>
                  <td><span className="nemotron-figure">{sizeText(m.download.gb)}</span><div className="sec">{m.download.format}</div>{m.vllm?.smaller && <div className="sec" data-nemotron-smaller>{t('nemotron.alsoSmaller', { format: m.vllm.smaller.format, size: unbroken(sizeText(m.vllm.smaller.gb)) })}</div>}</td>
                  <td className={lines ? undefined : 'sec'}>{lines ? lines.map((l, i) => <div key={i}>{unbroken(l.text)} <span className="sec">{l.format}</span></div>) : t('nemotron.memory.notStated')}</td>
                  <td className="nemotron-figure">{miles(m.context.tokens)}</td>
                  <td className={m.images.value === null ? 'sec' : undefined}>{imagesText(m)}</td>
                  <td className={m.languages.codes === null ? 'sec' : 'nemotron-figure'}>{languagesText(m)}</td>
                  <td className="nemotron-get">
                    <button type="button" className="boton boton--secundario boton--peq" aria-expanded={isOpen} aria-controls={isOpen ? `${id}-${m.id}` : undefined} aria-label={t('nemotron.howOf', { model: m.name })} onClick={() => toggle(m.id)} data-hace="nemotron-how">{t('nemotron.how')}</button>
                  </td>
                </tr>
                {larger && (
                  <tr className={isOpen ? 'nemotron-goes-on nemotron-larger' : 'nemotron-larger'} data-nemotron-larger={larger}>
                    <td colSpan={7} className="texto-mirar">{largerText(larger, known?.graficas?.length ?? 0)}</td>
                  </tr>
                )}
                {isOpen && <tr id={`${id}-${m.id}`} data-nemotron-detail={m.id}><td colSpan={7}><Detail m={m} memory={known} onAdd={onAdd} /></td></tr>}
              </Fragment>
            )
          })}
        </tbody>
      </table>
      <p className="nota-baja">{t('nemotron.about.read', { date: dateText(CATALOGUE.read_on) })} <span data-nemotron-trademark>{t('nemotron.trademark')}</span></p>
    </>
  )
}

/** A text to take somewhere else (a command, a name, an address: the app opens no links), with its button to copy it. */
function CopyLine({ text }: { text: string }): ReactElement {
  const [copied, setCopied] = useState<boolean | null>(null)
  const code = useRef<HTMLElement>(null)
  // The page has no leave for the clipboard (main.ts denies them all): what is selected is copied, and so it is seen what.
  const copy = () => {
    const selection = window.getSelection()
    if (!code.current || !selection) return setCopied(false)
    selection.selectAllChildren(code.current)
    setCopied(document.execCommand('copy'))
  }
  return (
    <>
      <div className="nemotron-copy">
        <code ref={code} className="codigo-linea">{text}</code>
        <button type="button" className="boton boton--contorno boton--peq" onClick={copy} aria-label={t('nemotron.copy', { text })} data-hace="nemotron-copy">{t(copied ? 'tuAgente.copiado' : 'tuAgente.copiar')}</button>
      </div>
      {copied !== null && <span className={copied ? 'solo-lector' : 'estado--falla'} role="status">{t(copied ? 'tuAgente.copiado' : 'tuAgente.noCopiado')}</span>}
    </>
  )
}

function Way({ what, name, size, larger = null, children, control }: { what: string; name: string; size?: string; larger?: string | null; children: ReactNode; control?: ReactNode }): ReactElement {
  return (
    <div className="ajuste" data-nemotron-way={what}>
      <div><div className="ajuste__nombre">{name}{size !== undefined && <span className="texto-3 texto-peq"> · {size}</span>}</div>{larger !== null && <p className="texto-mirar texto-peq" data-nemotron-way-larger>{larger}</p>}<div className="ajuste__texto">{children}</div></div>
      <div className="ajuste__control">{control}</div>
    </div>
  )
}

function Detail({ m, memory, onAdd }: { m: NemotronModel; memory: MemoriaEquipo | null; onAdd: (provider: AddWith, model?: string) => void }): ReactElement {
  const add = (provider: AddWith, text: string, model?: string) => <button type="button" className="boton boton--contorno boton--peq" onClick={() => onAdd(provider, model)} data-hace="nemotron-add" data-valor={provider}>{text}</button>
  const names = languageNames(m)
  const license = licenseText(m.license.id)
  const parser = m.vllm ? parserText(m.vllm) : null
  const vllm = vllmCommand(m)
  const below = memoryBelowFiles(m)
  const larger = (way: 'ollama' | 'llama_cpp' | 'vllm'): string | null => {
    const l = largerWay(m, way, memory)
    return l === null ? null : largerText(l, memory?.graficas?.length ?? 0)
  }
  return (
    <div className="nemotron-detail">
      {m.ollama ? (
        <Way what="ollama" name="Ollama" size={sizeText(m.ollama.gb)} larger={larger('ollama')} control={add('ollama', t('nemotron.ollama.add'), m.ollama.tag)}>
          <CopyLine text={`ollama pull ${m.ollama.tag}`} />
          <p>{t('nemotron.ollama.then')} {t('nemotron.ollama.context', { tokens: figure(AGENT_TOKENS) })}</p>
        </Way>
      ) : <Way what="ollama" name="Ollama"><p>{t('nemotron.ollama.none')}</p></Way>}
      {m.lmstudio ? (
        <Way what="lmstudio" name="LM Studio" size={t('nemotron.sizeUnknown')} control={add('lmstudio', t('nemotron.lmstudio.add'), m.lmstudio.id)}>
          <p>{t('nemotron.lmstudio.search')}</p>
          <CopyLine text={m.lmstudio.id} />
        </Way>
      ) : <Way what="lmstudio" name="LM Studio"><p>{t('nemotron.lmstudio.none')}</p></Way>}
      {m.llama_cpp ? (
        <Way what="llama_cpp" name="llama.cpp" size={`${sizeText(m.llama_cpp.gb)}, ${m.llama_cpp.format}`} larger={larger('llama_cpp')}><CopyLine text={llamaCommand(m)!} /></Way>
      ) : <Way what="llama_cpp" name="llama.cpp"><p>{t('nemotron.llama.none')}</p></Way>}
      {m.vllm ? (
        <Way what="vllm" name="vLLM" size={`${sizeText(m.vllm.gb)}, ${m.vllm.format}`} larger={larger('vllm')}>
          {vllm !== null && <CopyLine text={vllm} />}
          {parser !== null && <p data-nemotron-parser>{parser}</p>}
          {needsSeveralCards(m) && <><p data-nemotron-several-cards>{t('nemotron.vllm.severalCards')}</p><CopyLine text={m.vllm.source} /></>}
          {m.vllm.smaller && <><p>{unbroken(t('nemotron.vllm.smaller', { format: m.vllm.smaller.format, size: sizeText(m.vllm.smaller.gb), served: m.vllm.format }))}</p><CopyLine text={m.vllm.smaller.source} /></>}
        </Way>
      ) : <Way what="vllm" name="vLLM"><p>{t('nemotron.vllm.none')}</p></Way>}
      <Way what="server" name={t('nemotron.server.name')} control={add('compatible', t('nemotron.server.add'))}>
        <p>{t('nemotron.server.text')} {t('nemotron.server.api', { messages: t('cuentas.campo.api.anthropic') })}</p>
      </Way>
      <Way what="license" name={t('nemotron.license.name', { name: m.license.name })}>
        <p>{t('nemotron.license.using')} {license} {t('nemotron.license.read')}</p>
        <CopyLine text={m.license.url} />
      </Way>
      <Way what="about" name={t('nemotron.about.name')}>
        <p>{names === null ? t('nemotron.about.languagesUnknown') : t('nemotron.about.languages', { names })}</p>
        {m.memory ? (
          <>
            <p>{t('nemotron.about.memoryName')}</p>
            <ul>{memoryLines(m)?.map((l, i) => <li key={i}>{unbroken(l.text)} ({l.format})</li>)}</ul>
            {below !== null && <p data-nemotron-below-files>{below}</p>}
            <p>{m.memory.kind === 'measured' && `${t('nemotron.about.measured')} `}{t('nemotron.about.memory')}</p>
            <CopyLine text={m.memory.source} />
          </>
        ) : <p>{t('nemotron.about.memoryUnknown')}</p>}
        <p>{t('nemotron.about.read', { date: dateText(CATALOGUE.read_on) })}</p>
        <p data-nemotron-guide>{t('nemotron.about.guide', { file: 'docs/local-models.md', repo: 'github.com/talosatelier/talos' })}</p>
      </Way>
    </div>
  )
}
