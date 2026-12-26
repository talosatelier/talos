// The NVIDIA Nemotron models of `nemotron.json`, without React: how each figure is said, and when a model is larger than this
// computer. Only facts: what the source does not say is «unknown», and it is never said that a model fits (the context takes
// memory too, and how much is not known).
import type { MemoriaEquipo, ModelosLocales } from '../api/agentes.ts'
import { etiquetaDeIdioma, idioma, lista, miles, numero, t, type ClaveSimple } from '../idioma/idioma.ts'

export interface NemotronModel {
  id: string
  name: string
  /** Whether TALOS has worked with the real model. */
  tried: boolean
  /** The smallest of all the ways to get it that are given here, Ollama's too. */
  download: { gb: number; format: string; source: string }
  /** What NVIDIA says it needs; null if it does not say. `needs`: any one of them is enough. */
  /** `needs`: when it is a minimum, any one of them is enough; when it was measured, the graphics memory it took and on which card. */
  memory: { kind: 'minimum' | 'measured'; without_context: boolean; source: string; options: { format: string; needs: string[]; with_context: number | null }[] } | null
  context: { tokens: number; source: string }
  images: { value: boolean | null; source: string }
  languages: { codes: string[] | null; source: string }
  license: { id: string; name: string; url: string; source: string }
  /** A tag that runs on the computer, never a `:cloud` one. */
  ollama: { tag: string; gb: number; source: string } | null
  lmstudio: { id: string; source: string } | null
  /** `model`: the repository with its label, so that it downloads that file and not another. */
  llama_cpp: { model: string; gb: number; format: string; source: string } | null
  /** `built_in`: whether vLLM brings that reasoning parser; if not, `plugin` is its file in `repo`, or null if it is not known where it is.
   *  `smaller`: a smaller one NVIDIA publishes without a command to serve it. */
  vllm: { repo: string; gb: number; format: string; tool_call_parser: string; reasoning_parser: string; built_in: boolean; plugin: string | null; smaller: { repo: string; gb: number; format: string; source: string } | null; source: string } | null
}
export interface NemotronCatalogue { read_on: string; models: NemotronModel[] }

// ---------------------------------------------------------------- the memory of this computer

/** What `equipo.memoria` answers; null if it is not that. */
export function readMemory(data: unknown): MemoriaEquipo | null {
  const o = data as { ram_bytes?: unknown; graficas?: unknown } | null
  const bytes = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v > 0
  if (o === null || typeof o !== 'object' || !(o.ram_bytes === null || bytes(o.ram_bytes))) return null
  if (o.graficas === null) return { ram_bytes: o.ram_bytes, graficas: null }
  if (!Array.isArray(o.graficas)) return null
  const cards = o.graficas as { nombre?: unknown; memoria_bytes?: unknown }[]
  if (!cards.every((c) => c !== null && typeof c === 'object' && typeof c.nombre === 'string' && bytes(c.memoria_bytes))) return null
  return { ram_bytes: o.ram_bytes, graficas: cards.map((c) => ({ nombre: c.nombre as string, memoria_bytes: c.memoria_bytes as number })) }
}

const sum = (cards: readonly { memoria_bytes: number }[]): number => cards.reduce((s, c) => s + c.memoria_bytes, 0)
/** Memory as the cards announce it, in GiB and written «GB»: «8», «31». Only to show it: the sizes are compared with the bytes. */
const memoryGb = (bytes: number): string => numero(bytes / 2 ** 30, bytes < 2 ** 30 ? 1 : 0)

/** «8.6 GB of graphics memory (NVIDIA …), 33 GB of main memory»; what is not known is said. */
export function memorySentence(m: MemoriaEquipo): string {
  const main = m.ram_bytes === null ? t('nemotron.memory.mainUnknown') : t('nemotron.memory.main', { gb: memoryGb(m.ram_bytes) })
  if (m.graficas === null) return t('nemotron.memory.both', { graphics: t('nemotron.memory.graphicsUnknown'), main })
  if (m.graficas.length === 0) return t('nemotron.memory.both', { graphics: t('nemotron.memory.noGraphics'), main })
  const times = new Map<string, number>()
  for (const c of m.graficas) times.set(c.nombre, (times.get(c.nombre) ?? 0) + 1)
  const names = lista([...times].map(([name, n]) => (n > 1 ? `${n}× ${name}` : name)))
  return t('nemotron.memory.both', { graphics: t('nemotron.memory.graphics', { gb: memoryGb(sum(m.graficas)), names }), main })
}

/** With what the sizes are compared, when half of it is missing; null if everything is known. */
export function comparedWith(m: MemoriaEquipo): string | null {
  if (m.graficas !== null && m.ram_bytes !== null) return null
  if (m.ram_bytes !== null) return t('nemotron.compared.main')
  return m.graficas !== null && m.graficas.length > 0 ? t('nemotron.compared.graphics') : t('nemotron.compared.nothing')
}

/** `all`: larger than graphics and main memory together. `graphics`: larger than the cards, and the rest would run from main memory.
 *  `onlyGraphics`: larger than the cards, and it is not said what then. `knownMain`: than the main memory, the only one that is known. */
export type Larger = 'all' | 'graphics' | 'onlyGraphics' | 'knownMain'

/** Whether the smallest download is one that is shared out between the card and main memory by itself: Ollama's or llama.cpp's.
 *  vLLM's is not (its `cpu_offload_gb` is 0 by default); the size of LM Studio's is not known, so it is never the one compared. */
const sharedOut = (m: NemotronModel): boolean => [m.ollama, m.llama_cpp].some((w) => w?.gb === m.download.gb)

/** In what a download is larger than this computer; null if in nothing that is known (which is not «it fits»). `shared`: see `sharedOut`. */
function larger(gb: number, shared: boolean, m: MemoriaEquipo | null): Larger | null {
  if (!m) return null
  const size = Math.round(gb * 1e9)
  const graphics = m.graficas === null ? null : sum(m.graficas)
  if (graphics === null) return m.ram_bytes !== null && size > m.ram_bytes ? 'knownMain' : null
  if (m.ram_bytes === null) return graphics > 0 && size > graphics ? 'onlyGraphics' : null
  if (size > graphics + m.ram_bytes) return 'all'
  if (graphics === 0 || size <= graphics) return null
  return shared ? 'graphics' : 'onlyGraphics'
}
/** The smallest download, in the list. */
export const largerThan = (model: NemotronModel, m: MemoriaEquipo | null): Larger | null => larger(model.download.gb, sharedOut(model), m)
/** That of one program, in the detail: vLLM's can be larger than the card when the smallest one is not. */
export function largerWay(model: NemotronModel, way: 'ollama' | 'llama_cpp' | 'vllm', m: MemoriaEquipo | null): Larger | null {
  const gb = model[way]?.gb
  return gb === undefined ? null : larger(gb, way !== 'vllm', m)
}

export function largerText(l: Larger, cards: number): string {
  if (l === 'all') return t('nemotron.larger.all')
  if (l === 'knownMain') return t('nemotron.larger.knownMain')
  return l === 'graphics' ? t('nemotron.larger.graphics', { n: cards }) : t('nemotron.larger.onlyGraphics', { n: cards })
}

// ---------------------------------------------------------------- how each figure is said

export const sizeText = (gb: number): string => t('cuentas.equipo.gb', { n: numero(gb, 2) })

/** A size inside a longer text: a line does not end between the figure and its unit. */
export const unbroken = (text: string): string => text.replace(/(\d) (?=GB\b)/g, '$1\u00a0')

/** The line of the list of accounts: how many there are and from what size to what size, from the data. */
export function entryText(models: readonly NemotronModel[]): string {
  const sizes = models.map((m) => m.download.gb)
  return t('nemotron.entry.text', { n: models.length, from: numero(Math.min(...sizes), 1), to: numero(Math.max(...sizes), sizes.some((x) => x >= 100) ? 0 : 1) })
}

/** What has been tried with the real model: nothing, or which. */
export function triedText(models: readonly NemotronModel[]): string {
  const tried = models.filter((m) => m.tried).map((m) => m.name)
  return tried.length === 0 ? t('nemotron.tried.none') : t('nemotron.tried.some', { names: lista(tried) })
}

/** A figure inside a sentence: a line does not end between its thousands. */
export const figure = (n: number): string => miles(n, undefined, '\u202f')

type Option = NonNullable<NemotronModel['memory']>['options'][number]
/** «3.5 GB of graphics memory on RTX 5070 12 GB»: what it took, and on which card. */
function measuredText(o: Option): string {
  const amounts = o.needs.filter((n) => /^[\d.]+ GB$/.test(n)).map((n) => sizeText(parseFloat(n)))
  const cards = o.needs.filter((n) => n.includes('×')).map((n) => n.replace(/^1× /, ''))
  return cards.length > 0 ? t('nemotron.memory.measuredOn', { memory: lista(amounts), card: lista(cards) }) : t('nemotron.memory.measuredGraphics', { memory: lista(amounts) })
}
/** «1× B200 or 1× DGX Spark»: any one of them is enough. */
const needsText = (o: Option): string => new Intl.ListFormat(etiquetaDeIdioma(), { style: 'long', type: 'disjunction' }).format(o.needs)

/** What NVIDIA says it needs, one line for each figure; null if it does not say. `onlyFirst`: those of the first format (the smallest). */
export function memoryLines(m: NemotronModel, onlyFirst = false): { format: string; text: string }[] | null {
  if (!m.memory || m.memory.options.length === 0) return null
  const { kind, options, without_context } = m.memory
  const say = kind === 'measured' ? measuredText : needsText
  return options.filter((o) => !onlyFirst || o.format === options[0]!.format).map((o) => ({
    format: kind === 'measured' ? t('nemotron.memory.measured', { format: o.format }) : without_context ? t('nemotron.memory.contextApart', { format: o.format }) : o.format,
    text: o.with_context === null ? say(o) : t('nemotron.memory.withContext', { needs: say(o), tokens: figure(o.with_context) }),
  }))
}

/** When NVIDIA states less memory than the files of that same format take, it is said: null if it does not. */
export function memoryBelowFiles(m: NemotronModel): string | null {
  if (m.memory?.kind !== 'minimum') return null
  for (const way of [m.vllm, m.llama_cpp]) {
    for (const o of m.memory.options.filter((x) => x.format === way?.format)) {
      const needs = o.needs.find((n) => {
        const [, cards, gb] = /^(\d+)× ([\d.]+) GB$/.exec(n) ?? []
        return gb !== undefined && Number(cards) * Number(gb) < way!.gb
      })
      if (needs !== undefined) return t('nemotron.about.memoryBelowFiles', { needs, format: o.format, size: sizeText(way!.gb) })
    }
  }
  return null
}

export const imagesText = (m: NemotronModel): string => t(m.images.value === null ? 'nemotron.unknown' : m.images.value ? 'nemotron.yes' : 'nemotron.no')

export function languagesText(m: NemotronModel): string {
  const codes = m.languages.codes
  if (codes === null) return t('nemotron.unknown')
  if (codes.length === 1 && /^en(-|$)/i.test(codes[0]!)) return t('nemotron.languages.onlyEnglish')
  return codes.some((c) => /^es(-|$)/i.test(c)) ? t('nemotron.languages.withSpanish', { n: codes.length }) : t('nemotron.languages.withoutSpanish', { n: codes.length })
}

/** All its languages by name, in the language of now; null if they are not known. A code without a name is said as it is. */
export function languageNames(m: NemotronModel): string | null {
  if (m.languages.codes === null) return null
  const names = new Intl.DisplayNames([etiquetaDeIdioma()], { type: 'language' })
  return lista(m.languages.codes.map((c) => {
    try {
      return names.of(c) ?? c
    } catch {
      return c
    }
  }))
}

/** `read_on` (YYYY-MM-DD) as a date of the language of now, without moving it with the time zone. */
export const dateText = (day: string): string => new Intl.DateTimeFormat(idioma() === 'es' ? 'es-ES' : 'en-US', { dateStyle: 'long', timeZone: 'UTC' }).format(new Date(`${day}T00:00:00Z`))

/** Whether that exact tag is in Ollama, on this computer. */
export const inOllama = (m: NemotronModel, ollama: ModelosLocales | null): boolean => m.ollama !== null && (ollama?.modelos.some((x) => x.en_equipo && x.id === m.ollama!.tag) ?? false)

const LICENSES: Readonly<Record<string, ClaveSimple>> = {
  'openmdw-1.1': 'nemotron.license.openmdw',
  'nemotron-oml': 'nemotron.license.claims',
  'nvidia-open-model-agreement': 'nemotron.license.claims',
  'nvidia-oml': 'nemotron.license.responsible',
}
/** What the licence says about what is designed with the model, in a sentence; null for one that is not known here. */
export const licenseText = (id: string): string | null => (Object.hasOwn(LICENSES, id) ? t(LICENSES[id]!) : null)

/** The window it is served with: enough for an agent (64,000), and never more than the model takes. */
const AGENT_CONTEXT = 65_536
const servedContext = (m: NemotronModel): number => Math.min(AGENT_CONTEXT, m.context.tokens)

/** How llama.cpp is started with it. Without `-c`, the window is fitted to the memory and may go down to 4,096. */
export const llamaCommand = (m: NemotronModel): string | null => (m.llama_cpp ? `llama-server -hf ${m.llama_cpp.model} -c ${servedContext(m)}` : null)

/** Whether every way NVIDIA gives of running what vLLM would download takes several cards at once. */
export function needsSeveralCards(m: NemotronModel): boolean {
  const options = m.memory?.kind === 'minimum' ? m.memory.options.filter((o) => o.format === m.vllm?.format) : []
  return options.length > 0 && options.every((o) => o.needs.every((n) => parseInt(n, 10) > 1))
}

/** How vLLM is started with it: only for this computer (without `--host` it listens on every network, and without a key),
 *  and with what it needs to understand its tools and its thinking. null: there is none that could be relied on to start (nobody
 *  says where its parser is, or it needs several cards, and how to share it out among them is for NVIDIA to say). */
export function vllmCommand(m: NemotronModel): string | null {
  const v = m.vllm
  if (!v || (!v.built_in && v.plugin === null) || needsSeveralCards(m)) return null
  const plugin = !v.built_in ? ` --reasoning-parser-plugin ${v.plugin}` : ''
  return `vllm serve ${v.repo} --host 127.0.0.1 --max-model-len ${servedContext(m)} --enable-auto-tool-choice --tool-call-parser ${v.tool_call_parser} --reasoning-parser ${v.reasoning_parser}${plugin}`
}

/** What is missing when vLLM does not bring its reasoning parser; null if it brings it. */
export function parserText(v: NonNullable<NemotronModel['vllm']>): string | null {
  if (v.built_in) return null
  return v.plugin === null ? t('nemotron.vllm.parserNowhere', { parser: v.reasoning_parser }) : t('nemotron.vllm.parserFile', { parser: v.reasoning_parser, file: v.plugin })
}
