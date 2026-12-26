// The NVIDIA Nemotron catalogue of the accounts screen (`nemotron.json`), as data: its exact shape, its order, and that every
// figure says where it was read, on an official site. Without network: whether a figure is still true is checked by hand, against
// its `source`. Each rule is also run on a spoiled copy, to see that it does fall.

import assert from 'node:assert/strict'
import { test } from 'node:test'
import CATALOGUE from '../../src/cuentas/nemotron.json' with { type: 'json' }

type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
type Fields = Record<string, Json>
/** Says what is wrong with a value, in words that begin with where it is; nothing if it is right. */
type Check = (value: Json, at: string) => string[]

// ---------------------------------------------------------------- pieces of the shape

const rule = (what: string, ok: (value: Json) => boolean): Check => (value, at) => (ok(value) ? [] : [`${at}: ${what}, and it is ${JSON.stringify(value)}`])
const text = (what: string, shape: RegExp): Check => rule(what, (v) => typeof v === 'string' && shape.test(v))
const orNull = (check: Check): Check => (value, at) => (value === null ? [] : check(value, at))

/** An object with these fields: not one less, not one more. */
const fields = (shape: Record<string, Check>): Check => (value, at) => {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return [`${at}: not an object`]
  const missing = Object.keys(shape).filter((k) => !Object.hasOwn(value, k)).map((k) => `${at}.${k}: missing`)
  const extra = Object.keys(value).filter((k) => !Object.hasOwn(shape, k)).map((k) => `${at}.${k}: not in the contract`)
  return [...missing, ...extra, ...Object.entries(shape).flatMap(([k, check]) => (Object.hasOwn(value, k) ? check(value[k]!, `${at}.${k}`) : []))]
}

/** A list with something in it and nothing twice. */
const list = (each: Check): Check => (value, at) => {
  if (!Array.isArray(value) || value.length === 0) return [`${at}: not a list with something in it`]
  const twice = value.filter((v, i) => value.findIndex((w) => JSON.stringify(w) === JSON.stringify(v)) !== i).map((v) => `${at}: ${JSON.stringify(v)} is twice`)
  return [...twice, ...value.flatMap((v, i) => each(v, `${at}[${i}]`))]
}

const OFFICIAL = ['huggingface.co', 'ollama.com', 'lmstudio.ai', 'nvidia.com', 'openmdw.ai']
const link = rule('not a plain https address of an official site', (v) => {
  if (typeof v !== 'string' || !URL.canParse(v)) return false
  const u = new URL(v)
  // `href` against what is written: no user, port, query, odd letters or `..` that a reader would not see.
  return u.protocol === 'https:' && u.href === v && u.href === `https://${u.hostname}${u.pathname}` && OFFICIAL.some((h) => u.hostname === h || (h === 'nvidia.com' && u.hostname.endsWith('.nvidia.com')))
})

const gb = rule('not a size in GB, with two decimals at most', (v) => typeof v === 'number' && v > 0 && v < 2000 && Math.round(v * 100) / 100 === v)
const tokens = rule('not a number of tokens', (v) => typeof v === 'number' && Number.isInteger(v) && v >= 1000)
const flag = rule('not true or false', (v) => typeof v === 'boolean')
const format = text('not the name of a format', /^[A-Z][A-Z0-9_]+$/)
const parser = text('not the name of a parser', /^[a-z0-9_]+$/)
const language = rule('not a BCP 47 code in its canonical form', (v) => {
  try {
    return typeof v === 'string' && Intl.getCanonicalLocales(v)[0] === v
  } catch {
    return false
  }
})

const MODEL = fields({
  id: text('not an id', /^nemotron-[a-z0-9.]+(-[a-z0-9.]+)*$/),
  name: text('not a name in plain text', /^Nemotron [A-Za-z0-9. ]+$/),
  tried: rule('nobody has tried TALOS with it', (v) => v === false),
  download: fields({ gb, format, source: link }),
  memory: orNull(fields({
    kind: rule('neither minimum nor measured', (v) => v === 'minimum' || v === 'measured'),
    without_context: flag,
    source: link,
    options: list(fields({
      format,
      // Without words: they are not translated.
      needs: list(text('neither «1× B200», «2× 38 GB» nor «4.3 GB»', /^([1-9]\d*× [A-Z0-9][A-Za-z0-9 ]*[A-Za-z0-9]|\d+(\.\d+)? GB)$/)),
      with_context: orNull(tokens),
    })),
  })),
  context: fields({ tokens, source: link }),
  images: fields({ value: orNull(flag), source: link }),
  languages: fields({ codes: orNull(list(language)), source: link }),
  license: fields({ id: text('not an id', /^[a-z0-9.-]+$/), name: text('not a name', /^[A-Za-z0-9. -]+$/), url: link, source: link }),
  ollama: orNull(fields({ tag: text('not a tag that runs on the computer', /^(?!.*cloud)[a-z0-9.-]+:[a-z0-9._-]+$/i), gb, source: link })),
  lmstudio: orNull(fields({ id: text('not a model of NVIDIA', /^nvidia\/[a-z0-9.-]+$/), source: link })),
  llama_cpp: orNull(fields({ model: text('neither a repository of NVIDIA nor of ggml-org', /^(nvidia|ggml-org)\/[A-Za-z0-9._-]+(:[A-Z0-9_]+)?$/), gb, format, source: link })),
  vllm: orNull(fields({
    repo: text('not a repository of NVIDIA', /^nvidia\/[A-Za-z0-9._-]+$/),
    gb,
    format,
    tool_call_parser: parser,
    reasoning_parser: parser,
    built_in: flag,
    // Its path inside `repo`.
    plugin: orNull(text('not a Python file of the repository', /^([a-z0-9_]+\/)*[a-z0-9_]+\.py$/)),
    smaller: orNull(fields({ repo: text('not a repository of NVIDIA', /^nvidia\/[A-Za-z0-9._-]+$/), gb, format, source: link })),
    source: link,
  })),
})

const LICENSES: Readonly<Record<string, readonly [name: string, url: string]>> = {
  'openmdw-1.1': ['OpenMDW-1.1', 'https://openmdw.ai/license/1-1/'],
  'nemotron-oml': ['NVIDIA Nemotron Open Model License', 'https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-nemotron-open-model-license/'],
  'nvidia-open-model-agreement': ['NVIDIA Open Model Agreement', 'https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-agreement/'],
  'nvidia-oml': ['NVIDIA Open Model License', 'https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/'],
}

// ---------------------------------------------------------------- the whole catalogue

/** What two fields of a model say about the same thing has to agree. Only for one with the right shape. */
function disagreements(m: typeof CATALOGUE.models[number], at: string): string[] {
  const wrong: string[] = []
  const same = (field: string, is: unknown, expected: unknown) => { if (is !== expected) wrong.push(`${at}.${field}: ${JSON.stringify(is)} is not ${JSON.stringify(expected)}`) }
  const files = (repo: string): string => `https://huggingface.co/${repo}/tree/main`
  if (m.llama_cpp !== null) {
    const [repo, tag] = m.llama_cpp.model.split(':')
    same('llama_cpp.source', m.llama_cpp.source, files(repo!))
    // Without a tag, only where the repository has a single model.
    if (tag !== undefined) same('llama_cpp.format', m.llama_cpp.format, tag)
  }
  if (m.vllm !== null) {
    same('vllm.source', m.vllm.source, `https://huggingface.co/${m.vllm.repo}`)
    if (m.vllm.smaller !== null) {
      same('vllm.smaller.source', m.vllm.smaller.source, files(m.vllm.smaller.repo))
      if (m.vllm.smaller.gb >= m.download.gb) wrong.push(`${at}.vllm.smaller: it is not smaller`)
    }
    if (m.vllm.built_in && m.vllm.plugin !== null) wrong.push(`${at}.vllm.plugin: vLLM already brings that parser`)
  }
  // The download is one of the ways of getting it, and none is smaller.
  const ways = [
    ...(m.llama_cpp === null ? [] : [{ gb: m.llama_cpp.gb, format: m.llama_cpp.format, source: m.llama_cpp.source }]),
    ...(m.vllm === null ? [] : [{ gb: m.vllm.gb, format: m.vllm.format, source: files(m.vllm.repo) }]),
    ...(m.ollama === null ? [] : [{ gb: m.ollama.gb, format: null, source: m.ollama.source }]),
  ]
  if (!ways.some((w) => w.gb === m.download.gb && w.source === m.download.source && (w.format ?? m.download.format) === m.download.format)) wrong.push(`${at}.download: it is none of the ways of getting it`)
  for (const w of ways) if (w.gb < m.download.gb) wrong.push(`${at}.download: ${w.source} is smaller`)
  if (m.ollama !== null) same('ollama.source', m.ollama.source, `https://ollama.com/library/${m.ollama.tag.split(':')[0]}/tags`)
  if (m.lmstudio !== null) same('lmstudio.source', m.lmstudio.source, `https://lmstudio.ai/models/${m.lmstudio.id}`)
  const license = Object.hasOwn(LICENSES, m.license.id) ? LICENSES[m.license.id]! : null
  same('license.name', m.license.name, license?.[0])
  same('license.url', m.license.url, license?.[1])
  for (const o of m.memory?.options ?? []) {
    if (o.with_context !== null && o.with_context > m.context.tokens) wrong.push(`${at}.memory: a figure with ${o.with_context} tokens, and the model takes ${m.context.tokens}`)
  }
  return wrong
}

function problems(catalogue: Json): string[] {
  const shape = fields({ read_on: rule('not a date', (v) => typeof v === 'string' && /^\d{4}-\d\d-\d\d$/.test(v) && !Number.isNaN(Date.parse(v)) && new Date(v).toISOString().startsWith(v)), models: list(MODEL) })(catalogue, 'catalogue')
  if (shape.length > 0) return shape
  const { models } = catalogue as unknown as typeof CATALOGUE
  const wrong = models.length === 14 ? [] : [`catalogue.models: ${models.length}, not 14`]
  models.forEach((m, i) => {
    if (models.findIndex((x) => x.id === m.id) !== i) wrong.push(`${m.id}: twice`)
    if (models.findIndex((x) => x.name === m.name) !== i) wrong.push(`${m.name}: two models with this name`)
    if (i > 0 && models[i - 1]!.download.gb > m.download.gb) wrong.push(`${m.id}: after a larger one`)
    wrong.push(...disagreements(m, m.id))
    // vLLM either brings a parser or does not, whatever the model.
    const other = models.find((x) => x.vllm !== null && x.vllm.reasoning_parser === m.vllm?.reasoning_parser)
    if (m.vllm !== null && other!.vllm!.built_in !== m.vllm.built_in) wrong.push(`${m.id}.vllm.built_in: ${other!.id} says the opposite of the same parser`)
  })
  return wrong
}

test('the catalogue: 14 models from the smallest download to the largest, each figure with its official source, and none tried', () => {
  assert.deepEqual(problems(CATALOGUE as unknown as Json), [])
})

test('each kind of mistake is seen, and said where it is', () => {
  const find = (c: typeof CATALOGUE, has: (m: typeof CATALOGUE.models[number]) => boolean): Fields => {
    const m = c.models.find(has)
    assert.ok(m)
    return m as unknown as Fields
  }
  const inside = (m: Fields, ...path: (string | number)[]): Fields => path.reduce<Json>((v, k) => (v as Fields)[k]!, m) as Fields
  const withMemory = (c: typeof CATALOGUE) => find(c, (m) => m.memory !== null && m.memory.options.some((o) => o.with_context !== null))
  const withOllama = (c: typeof CATALOGUE) => find(c, (m) => m.ollama !== null)
  const withLmStudio = (c: typeof CATALOGUE) => find(c, (m) => m.lmstudio !== null)
  const withPlugin = (c: typeof CATALOGUE) => find(c, (m) => m.vllm?.plugin != null)
  const withSmaller = (c: typeof CATALOGUE) => find(c, (m) => m.vllm?.smaller != null)
  const withLlamaCpp = (c: typeof CATALOGUE) => find(c, (m) => m.llama_cpp !== null)
  const byOllama = (c: typeof CATALOGUE) => find(c, (m) => m.download.source === m.ollama?.source)
  const first = (c: typeof CATALOGUE) => find(c, () => true)

  const mistakes: [what: string, spoil: (c: typeof CATALOGUE) => void, said: RegExp][] = [
    ['one model less', (c) => { c.models.pop() }, /13, not 14/],
    ['the same model twice', (c) => { c.models[1] = structuredClone(c.models[0]!) }, /is twice/],
    ['two with one id', (c) => { c.models[1]!.id = c.models[0]!.id }, /: twice/],
    ['two with one name', (c) => { c.models[1]!.name = c.models[0]!.name }, /two models with this name/],
    ['the order', (c) => { c.models.reverse() }, /after a larger one/],
    ['a date that does not exist', (c) => { c.read_on = '2026-02-30' }, /read_on: not a date/],
    ['a field too many', (c) => { first(c).stars = 5 }, /\.stars: not in the contract/],
    ['a field too many, inside', (c) => { inside(first(c), 'download').files = 1 }, /download\.files: not in the contract/],
    ['a field missing', (c) => { delete first(c).languages }, /languages: missing/],
    ['said to be tried', (c) => { first(c).tried = true }, /\.tried: nobody has tried/],
    ['a size in text', (c) => { inside(first(c), 'download').gb = '2.84' }, /download\.gb: not a size/],
    ['a size in bytes', (c) => { inside(first(c), 'download').gb = 2_837_072_864 }, /download\.gb: not a size/],
    ['a format in words', (c) => { inside(first(c), 'download').format = '4 bits' }, /download\.format: not the name of a format/],
    ['a kind of memory of its own', (c) => { inside(withMemory(c), 'memory').kind = 'recommended' }, /memory\.kind: neither/],
    ['memory in words', (c) => { inside(withMemory(c), 'memory', 'options', 0).needs = ['about 4 GB'] }, /needs\[0\]: neither/],
    ['memory with no figure', (c) => { inside(withMemory(c), 'memory').options = [] }, /memory\.options: not a list/],
    ['memory for more context than the model takes', (c) => { inside(withMemory(c), 'memory', 'options', 0).with_context = 2_000_000 }, /and the model takes/],
    ['context in text', (c) => { inside(first(c), 'context').tokens = '256K' }, /context\.tokens: not a number/],
    ['context in thousands', (c) => { inside(first(c), 'context').tokens = 256 }, /context\.tokens: not a number/],
    ['images in words', (c) => { inside(first(c), 'images').value = 'unknown' }, /images\.value: not true or false/],
    ['a language by its name', (c) => { inside(first(c), 'languages').codes = ['English'] }, /codes\[0\]: not a BCP 47/],
    ['a code not in its form', (c) => { inside(first(c), 'languages').codes = ['pt-br'] }, /codes\[0\]: not a BCP 47/],
    ['a language twice', (c) => { inside(first(c), 'languages').codes = ['en', 'en'] }, /"en" is twice/],
    ['no languages, instead of null', (c) => { inside(first(c), 'languages').codes = [] }, /codes: not a list/],
    ['a licence not known', (c) => { inside(first(c), 'license').id = 'mit' }, /license\.name: .* is not undefined/],
    ['the name of another licence', (c) => { inside(first(c), 'license').name = 'Apache 2.0' }, /license\.name/],
    ['the text of another licence', (c) => { inside(first(c), 'license').url = 'https://www.nvidia.com/en-us/agreements/' }, /license\.url/],
    ['a tag of the Ollama cloud', (c) => { inside(withOllama(c), 'ollama').tag = 'nemotron-3-super:cloud' }, /ollama\.tag: not a tag that runs/],
    ['a tag of the Ollama cloud, with its size', (c) => { inside(withOllama(c), 'ollama').tag = 'nemotron-3-super:120b-cloud' }, /ollama\.tag: not a tag that runs/],
    ['a name without its tag', (c) => { inside(withOllama(c), 'ollama').tag = 'nemotron-3-nano' }, /ollama\.tag: not a tag/],
    ['the page of another Ollama model', (c) => { inside(withOllama(c), 'ollama').source = 'https://ollama.com/library/llama3/tags' }, /ollama\.source/],
    ['the LM Studio of somebody else', (c) => { inside(withLmStudio(c), 'lmstudio').id = 'someone/nemotron' }, /lmstudio\.id: not a model of NVIDIA/],
    ['the page of another LM Studio model', (c) => { inside(withLmStudio(c), 'lmstudio').source = 'https://lmstudio.ai/models/nvidia/other' }, /lmstudio\.source/],
    ['the GGUF of somebody else', (c) => { inside(withLlamaCpp(c), 'llama_cpp').model = 'someone/Nemotron-GGUF:Q4_0' }, /llama_cpp\.model: neither/],
    ['the tag of another file', (c) => { inside(withLlamaCpp(c), 'llama_cpp').model += '_X' }, /llama_cpp\.format/],
    ['the page of another GGUF', (c) => { inside(withLlamaCpp(c), 'llama_cpp').source = 'https://huggingface.co/nvidia/Other/tree/main' }, /llama_cpp\.source/],
    ['the repository of somebody else', (c) => { inside(first(c), 'vllm').repo = 'someone/Nemotron' }, /vllm\.repo: not a repository of NVIDIA/],
    ['the recipe of another repository', (c) => { inside(first(c), 'vllm').source = 'https://huggingface.co/nvidia/Other' }, /vllm\.source/],
    ['a smaller one that is not', (c) => { inside(withSmaller(c), 'vllm', 'smaller').gb = 40 }, /vllm\.smaller: it is not smaller/],
    ['the page of another smaller one', (c) => { inside(withSmaller(c), 'vllm', 'smaller').source = 'https://huggingface.co/nvidia/Other/tree/main' }, /vllm\.smaller\.source/],
    ['the old field', (c) => { first(c).huggingface = null }, /huggingface: not in the contract/],
    ['a download from another repository', (c) => { inside(first(c), 'download').source = 'https://huggingface.co/nvidia/Other/tree/main' }, /download: it is none of the ways/],
    ['a download with the format of another', (c) => { inside(first(c), 'download').format = 'BF16' }, /download: it is none of the ways/],
    ['a download that is not the smallest', (c) => { const m = byOllama(c); m.download = { gb: inside(m, 'vllm').gb!, format: inside(m, 'vllm').format!, source: `${String(inside(m, 'vllm').source)}/tree/main` } }, /download: https:\/\/ollama\.com\/.* is smaller/],
    ['a model with no way of getting it', (c) => { Object.assign(first(c), { ollama: null, llama_cpp: null, vllm: null }) }, /download: it is none of the ways/],
    ['a parser that vLLM brings, with its file', (c) => { inside(withPlugin(c), 'vllm').built_in = true }, /vllm\.plugin: vLLM already brings/],
    ['a parser that vLLM brings for one model and not for another', (c) => { const v = inside(withPlugin(c), 'vllm'); v.built_in = true; v.plugin = null }, /vllm\.built_in: .* says the opposite/],
    ['whether vLLM brings it, in words', (c) => { inside(first(c), 'vllm').built_in = 'yes' }, /vllm\.built_in: not true or false/],
    ['a parser with its option', (c) => { inside(withPlugin(c), 'vllm').reasoning_parser = '--reasoning-parser x' }, /reasoning_parser: not the name/],
    ['a parser file outside the repository', (c) => { inside(withPlugin(c), 'vllm').plugin = '/app/parser.py' }, /plugin: not a Python file/],
    ['a parser file above the repository', (c) => { inside(withPlugin(c), 'vllm').plugin = '../parser.py' }, /plugin: not a Python file/],
    ['a figure without a source', (c) => { inside(first(c), 'context').source = '' }, /context\.source: not a plain https/],
    ['http', (c) => { inside(first(c), 'context').source = 'http://huggingface.co/nvidia/x' }, /context\.source: not a plain https/],
    ['a site that is not official', (c) => { inside(first(c), 'images').source = 'https://example.com/nvidia' }, /images\.source: not a plain https/],
    ['a site that looks official', (c) => { inside(first(c), 'languages').source = 'https://huggingface.co.example.com/nvidia' }, /languages\.source: not a plain https/],
    ['a site that ends like NVIDIA', (c) => { inside(first(c), 'license').source = 'https://notnvidia.com/x' }, /license\.source: not a plain https/],
    ['a user in the address', (c) => { inside(first(c), 'context').source = 'https://nvidia.com@huggingface.co/x' }, /context\.source: not a plain https/],
  ]
  for (const [what, spoil, said] of mistakes) {
    const copy = structuredClone(CATALOGUE)
    spoil(copy)
    const found = problems(copy as unknown as Json)
    assert.ok(found.some((p) => said.test(p)), `${what}: ${found.length === 0 ? 'not seen' : found.join('; ')}`)
  }
})
