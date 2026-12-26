// The Nemotron models of the accounts screen, without React: when a model is said to be larger than this computer (only facts, and
// never that it fits), and how each figure is said in both languages, with what is not known as «unknown».
import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import type { MemoriaEquipo, ModeloLocal } from '../../src/api/agentes.ts'
import {
  comparedWith, dateText, entryText, imagesText, inOllama, languageNames, languagesText, largerText, largerThan, largerWay, licenseText, llamaCommand, memoryBelowFiles, memoryLines, memorySentence, needsSeveralCards, parserText, readMemory, sizeText, triedText, unbroken, vllmCommand,
  type NemotronModel,
} from '../../src/cuentas/nemotron.ts'
import CATALOGUE from '../../src/cuentas/nemotron.json' with { type: 'json' }
import { ponerIdioma } from '../../src/idioma/idioma.ts'

const SOURCE = 'https://example.com/card'
const SMALL: NemotronModel = {
  id: 'small', name: 'Small 2B', tried: false, download: { gb: 4.09, format: 'Q4_K_M', source: SOURCE }, memory: null, context: { tokens: 65536, source: SOURCE }, images: { value: null, source: SOURCE },
  languages: { codes: ['en', 'es', 'ja'], source: SOURCE }, license: { id: 'openmdw-1.1', name: 'OpenMDW-1.1', url: SOURCE, source: SOURCE },
  ollama: { tag: 'small:e2b', gb: 4.1, source: SOURCE }, lmstudio: null, llama_cpp: { model: 'nvidia/Small-GGUF:Q4_K_M', gb: 4.09, format: 'Q4_K_M', source: SOURCE },
  vllm: { repo: 'nvidia/Small-BF16', gb: 10.2, format: 'BF16', tool_call_parser: 'gemma4', reasoning_parser: 'gemma4', built_in: true, plugin: null, smaller: null, source: SOURCE },
}
const LARGE: NemotronModel = {
  ...SMALL, id: 'large', name: 'Large 550B', download: { gb: 352, format: 'NVFP4', source: SOURCE }, images: { value: true, source: SOURCE }, languages: { codes: ['en'], source: SOURCE }, ollama: null,
  memory: { kind: 'minimum', without_context: true, source: SOURCE, options: [{ format: 'NVFP4', needs: ['8× H100', '4× B200'], with_context: null }, { format: 'FP8', needs: ['16× H100'], with_context: 262144 }] },
}
const card = (gb: number, nombre = 'NVIDIA X') => ({ nombre, memoria_bytes: Math.round(gb * 1e9) })
const machine = (ram: number | null, graficas: MemoriaEquipo['graficas']): MemoriaEquipo => ({ ram_bytes: ram === null ? null : Math.round(ram * 1e9), graficas })

function inEnglish(t: TestContext): void {
  ponerIdioma('en')
  t.after(() => ponerIdioma('es'))
}

/** A model whose smallest download is Ollama's, of that size. */
const sized = (gb: number): NemotronModel => ({ ...SMALL, download: { ...SMALL.download, gb }, ollama: { ...SMALL.ollama!, gb }, llama_cpp: null })

test('larger than the cards, than everything, or nothing: exactly the same size is not larger', () => {
  const m = machine(33, [card(8.59)])
  assert.equal(largerThan(sized(8.59), m), null)
  assert.equal(largerThan(sized(8.6), m), 'graphics')
  assert.equal(largerThan(sized(41.59), m), 'graphics')
  assert.equal(largerThan(sized(41.6), m), 'all')
  // Also when the figure has no exact binary form (4.09 × 10⁹ is not a whole number).
  assert.equal(largerThan(sized(4.09), machine(33, [card(4.09)])), null)
  // The cards are added up.
  assert.equal(largerThan(sized(40), machine(10, [card(24), card(24)])), null)
})

test('the rest runs from main memory only when the download compared is one that is shared out: not when it is vLLM’s', () => {
  const models = CATALOGUE.models as unknown as NemotronModel[]
  const large = machine(256, [card(8.59)])
  const of = (id: string) => largerThan(models.find((m) => m.id === id)!, large)
  // Only for vLLM.
  for (const id of ['nemotron-labs-3-elastic', 'nemotron-labs-3-puzzle-75b', 'nemotron-labs-cascade-3']) assert.equal(of(id), 'onlyGraphics', id)
  // With Ollama and llama.cpp too, but the smallest, which is the one compared, is vLLM's.
  assert.equal(of('nemotron-3-nano-30b'), 'onlyGraphics')
  assert.equal(of('nemotron-3.5-lightning'), 'graphics', 'llama.cpp’s')
  assert.equal(of('nemotron-cascade-2'), 'graphics', 'Ollama’s')
})

test('each way of getting it, by its own size: vLLM’s can be larger than the card when the smallest one is not', () => {
  const m = machine(33, [card(8.59)])
  assert.equal(largerThan(SMALL, m), null)
  assert.deepEqual((['ollama', 'llama_cpp', 'vllm'] as const).map((way) => largerWay(SMALL, way, m)), [null, null, 'onlyGraphics'])
  const big = { ...SMALL, ollama: { ...SMALL.ollama!, gb: 9 }, llama_cpp: { ...SMALL.llama_cpp!, gb: 42 } }
  assert.deepEqual((['ollama', 'llama_cpp'] as const).map((way) => largerWay(big, way, m)), ['graphics', 'all'])
  assert.equal(largerWay({ ...SMALL, vllm: null }, 'vllm', m), null)
  assert.equal(largerWay(SMALL, 'vllm', null), null, 'the memory is not known')
})

test('NVIDIA states less memory than the files take: it is said, only then and only for the same format', (t) => {
  inEnglish(t)
  const need = (needs: string[], format = 'BF16', kind: 'minimum' | 'measured' = 'minimum'): NemotronModel => ({ ...SMALL, memory: { kind, without_context: true, source: SOURCE, options: [{ format, needs, with_context: null }] } })
  assert.equal(memoryBelowFiles(need(['2× 6 GB', '1× 10 GB'])), 'It says 1× 10 GB, and the BF16 files take 10.2 GB. It may be counting in GiB; it does not say.')
  for (const m of [need(['1× 11 GB', '2× 5.1 GB', '1× B200']), need(['1× 10 GB'], 'NVFP4'), need(['3 GB'], 'BF16', 'measured'), SMALL]) assert.equal(memoryBelowFiles(m), null)
  const models = CATALOGUE.models as unknown as NemotronModel[]
  assert.deepEqual(models.filter((m) => memoryBelowFiles(m) !== null).map((m) => m.id), ['nemotron-3.5-super-vl'])
})

test('the commands: only for this computer, with the window an agent needs, and never more than the model takes', () => {
  const wide = { ...SMALL, context: { ...SMALL.context, tokens: 262_144 } }
  assert.equal(vllmCommand(wide), 'vllm serve nvidia/Small-BF16 --host 127.0.0.1 --max-model-len 65536 --enable-auto-tool-choice --tool-call-parser gemma4 --reasoning-parser gemma4')
  assert.equal(llamaCommand(wide), 'llama-server -hf nvidia/Small-GGUF:Q4_K_M -c 65536')
  const short = { ...SMALL, context: { ...SMALL.context, tokens: 32_768 } }
  assert.match(vllmCommand(short)!, / --max-model-len 32768 /)
  assert.match(llamaCommand(short)!, / -c 32768$/)
  assert.equal(vllmCommand({ ...SMALL, vllm: null }), null)
  assert.equal(llamaCommand({ ...SMALL, llama_cpp: null }), null)
})

test('vLLM without the reasoning parser: the file and its path, that it is a program to read first, or that nobody says where it is', (t) => {
  inEnglish(t)
  const v = SMALL.vllm!
  assert.equal(parserText(v), null)
  const withFile = { ...v, reasoning_parser: 'nano_v3', built_in: false, plugin: 'scripts/nano_v3_reasoning_parser.py' }
  assert.match(vllmCommand({ ...SMALL, vllm: withFile })!, / --reasoning-parser nano_v3 --reasoning-parser-plugin scripts\/nano_v3_reasoning_parser\.py$/)
  assert.match(parserText(withFile)!, /does not bring .*: it is the file scripts\/nano_v3_reasoning_parser\.py, in that same repository.* at that path.* runs with your permissions: read it before/)
  const nowhere = { ...withFile, plugin: null }
  assert.equal(vllmCommand({ ...SMALL, vllm: nowhere }), null, 'a command that would not start is not given')
  assert.match(parserText(nowhere)!, /does not say where to get it.*no command to copy/)
})

test('a model that NVIDIA only runs on several cards has no vLLM command of ours: with one that is enough, it does', () => {
  const need = (needs: string[], format = 'BF16'): NemotronModel => ({ ...SMALL, memory: { kind: 'minimum', without_context: false, source: SOURCE, options: [{ format, needs, with_context: null }] } })
  assert.equal(needsSeveralCards(need(['4× B200', '8× H100'])), true)
  assert.equal(vllmCommand(need(['4× B200', '8× H100'])), null)
  for (const m of [need(['1× B200', '2× H100']), need(['4× B200'], 'FP8'), SMALL]) {
    assert.equal(needsSeveralCards(m), false)
    assert.ok(vllmCommand(m))
  }
  const models = CATALOGUE.models as unknown as NemotronModel[]
  assert.deepEqual(models.filter(needsSeveralCards).map((m) => m.id), ['nemotron-3-ultra'])
  assert.deepEqual(models.filter((m) => vllmCommand(m) === null).map((m) => m.id), ['nemotron-cascade-2', 'nemotron-3-ultra'])
})

test('without a card, or without knowing: only against what is known', () => {
  assert.equal(largerThan(sized(30), machine(33, [])), null, 'no card: nothing is «larger than your card»')
  assert.equal(largerThan(sized(34), machine(33, [])), 'all')
  assert.equal(largerThan(sized(30), machine(33, null)), null)
  assert.equal(largerThan(sized(34), machine(33, null)), 'knownMain')
  assert.equal(largerThan(sized(9), machine(null, [card(8.6)])), 'onlyGraphics')
  assert.equal(largerThan(sized(8), machine(null, [card(8.6)])), null)
  assert.equal(largerThan(sized(352), machine(null, [])), null)
  assert.equal(largerThan(sized(352), machine(null, null)), null)
  assert.equal(largerThan(sized(352), null), null)
})

test('the notice says what it knows, for one card and for several, in both languages; none says that it fits', (t) => {
  assert.equal(largerText('all', 1), 'Más grande que la memoria de este equipo')
  assert.match(largerText('graphics', 1), /^Más grande que tu tarjeta gráfica: una parte/)
  assert.match(largerText('graphics', 2), /^Más grande que tus tarjetas gráficas juntas: una parte/)
  inEnglish(t)
  assert.equal(largerText('all', 1), "Larger than this computer's memory")
  assert.equal(largerText('graphics', 1), 'Larger than your graphics card: part of it would run from main memory, much slower')
  assert.match(largerText('graphics', 2), /^Larger than your graphics cards together: part/)
  assert.equal(largerText('knownMain', 0), "Larger than this computer's main memory")
  assert.equal(largerText('onlyGraphics', 1), 'Larger than your graphics card')
})

test('the memory of this computer: one card, two the same, none, unknown; and with what it is compared', (t) => {
  inEnglish(t)
  const mine = { ram_bytes: 33_300_000_000, graficas: [{ nombre: 'NVIDIA GeForce RTX 3070 Ti', memoria_bytes: 8192 * 1024 * 1024 }] }
  assert.equal(memorySentence(mine), '8 GB of graphics memory (NVIDIA GeForce RTX 3070 Ti), 31 GB of main memory')
  const gib = (n: number, nombre: string) => ({ nombre, memoria_bytes: n * 2 ** 30 })
  assert.equal(memorySentence({ ram_bytes: 128 * 2 ** 30, graficas: [gib(24, 'A'), gib(24, 'A'), gib(16, 'B')] }), '64 GB of graphics memory (2× A and B), 128 GB of main memory')
  assert.equal(memorySentence({ ram_bytes: 16 * 2 ** 30, graficas: [gib(0.5, 'C')] }), '0.5 GB of graphics memory (C), 16 GB of main memory')
  assert.equal(memorySentence(machine(16, [])), 'no graphics card, 15 GB of main memory')
  assert.equal(memorySentence(machine(16, null)), 'graphics memory unknown, 15 GB of main memory')
  assert.equal(memorySentence(machine(null, null)), 'graphics memory unknown, main memory unknown')
  assert.equal(comparedWith(mine), null)
  assert.equal(comparedWith(machine(16, [])), null)
  assert.match(comparedWith(machine(16, null))!, /only with the main memory/)
  assert.match(comparedWith(machine(null, [card(8)]))!, /only with the graphics memory/)
  assert.match(comparedWith(machine(null, null))!, /cannot be compared/)
  ponerIdioma('es')
  assert.equal(memorySentence(mine), '8 GB de memoria gráfica (NVIDIA GeForce RTX 3070 Ti), 31 GB de memoria principal')
})

test('what the launcher answers is looked at before it is used', () => {
  const good = { ram_bytes: 1, graficas: [{ nombre: 'X', memoria_bytes: 2 }] }
  assert.deepEqual(readMemory(good), good)
  assert.deepEqual(readMemory({ ram_bytes: null, graficas: null }), { ram_bytes: null, graficas: null })
  assert.deepEqual(readMemory({ ram_bytes: 1, graficas: [] }), { ram_bytes: 1, graficas: [] })
  for (const bad of [null, undefined, 'x', 3, [], {}, { ram_bytes: 0, graficas: null }, { ram_bytes: '8', graficas: null }, { ram_bytes: 1 }, { ram_bytes: 1, graficas: {} }, { ram_bytes: 1, graficas: [null] }, { ram_bytes: 1, graficas: [{ nombre: 'X' }] }, { ram_bytes: 1, graficas: [{ nombre: 'X', memoria_bytes: Infinity }] }]) {
    assert.equal(readMemory(bad), null, JSON.stringify(bad))
  }
})

test('each figure in both languages, and what is not known as «unknown»', (t) => {
  assert.equal(entryText([SMALL, LARGE]), '2 modelos abiertos, de 4,1 a 352 GB: qué pide cada uno y cómo conseguirlo')
  const noSpanish = { ...SMALL, languages: { codes: ['en', 'ja'], source: SOURCE } }
  assert.equal(languagesText(SMALL), '3, con español')
  assert.equal(languagesText(noSpanish), '2, sin español')
  assert.equal(languagesText(LARGE), 'solo inglés')
  assert.equal(languageNames(SMALL), 'inglés, español y japonés')
  assert.equal(sizeText(4.09), '4,09 GB')
  assert.equal(dateText('2026-12-25'), '25 de diciembre de 2026')
  inEnglish(t)
  assert.equal(entryText([SMALL, LARGE]), '2 open models, from 4.1 to 352 GB: what each one asks for and how to get it')
  assert.equal(entryText([{ ...SMALL, download: { ...SMALL.download, gb: 2.84 } }, { ...SMALL, download: { ...SMALL.download, gb: 22.4 } }]), '2 open models, from 2.8 to 22.4 GB: what each one asks for and how to get it')
  assert.equal(sizeText(80.3), '80.3 GB')
  assert.equal(languagesText(SMALL), '3 languages')
  assert.equal(languagesText(noSpanish), '2 languages')
  assert.equal(languagesText(LARGE), 'English only')
  assert.equal(languageNames(SMALL), 'English, Spanish, and Japanese')
  const unknown = { ...SMALL, languages: { codes: null, source: SOURCE } }
  assert.equal(languagesText(unknown), 'unknown')
  assert.equal(languageNames(unknown), null)
  assert.equal(languageNames({ ...SMALL, languages: { codes: ['en', 'not a code'], source: SOURCE } }), 'English and not a code')
  assert.equal(imagesText(SMALL), 'unknown')
  assert.equal(imagesText(LARGE), 'yes')
  assert.equal(imagesText({ ...SMALL, images: { value: false, source: SOURCE } }), 'no')
  assert.equal(memoryLines(SMALL), null)
  assert.deepEqual(memoryLines(LARGE), [{ format: 'NVFP4, not counting a long context', text: '8× H100 or 4× B200' }, { format: 'FP8, not counting a long context', text: '16× H100, with 262,144 tokens of context' }])
  assert.deepEqual(memoryLines({ ...LARGE, memory: { ...LARGE.memory!, without_context: false } }, true), [{ format: 'NVFP4', text: '8× H100 or 4× B200' }])
  assert.deepEqual(memoryLines({ ...SMALL, memory: { kind: 'measured', without_context: false, source: SOURCE, options: [{ format: 'Q4_K_M', needs: ['3.5 GB', '1× RTX 5070 12 GB'], with_context: 3000 }, { format: 'Q4_K_M', needs: ['4 GB'], with_context: null }] } }), [{ format: 'Q4_K_M, measured', text: '3.5 GB of graphics memory on RTX 5070 12 GB, with 3,000 tokens of context' }, { format: 'Q4_K_M, measured', text: '4 GB of graphics memory' }])
  assert.equal(dateText('2026-12-25'), 'December 25, 2026')
})

test('in Spanish a line does not end between the thousands of a figure', () => {
  assert.match(memoryLines(LARGE)![1]!.text, /\s262\u202f144 tokens/)
})

test('a line does not end between a size and its unit, also in the name of a card', () => {
  assert.equal(unbroken('4.3 GB of graphics memory on RTX 5070 12 GB, with 34,000 tokens'), '4.3\u00a0GB of graphics memory on RTX 5070 12\u00a0GB, with 34,000 tokens')
  assert.equal(unbroken('8× H100 o 4× B200'), '8× H100 o 4× B200')
})

test('not one is said to be tried until it is; then, only that one', (t) => {
  inEnglish(t)
  assert.match(triedText([SMALL, LARGE]), /has not been tried with any/)
  assert.match(triedText([{ ...SMALL, tried: true }, LARGE]), /only been tried with Small 2B\./)
})

test('«in your Ollama»: the exact tag, on this computer', () => {
  const local = (id: string, en_equipo = true): ModeloLocal => ({ id, en_equipo, contexto: null, contexto_cargado: null, contexto_maximo: null, imagenes: null, tamano_bytes: null, parametros: null, cuantizacion: null, aviso: null })
  const ollama = (...modelos: ModeloLocal[]) => ({ en_marcha: true, texto: '', modelos })
  assert.equal(inOllama(SMALL, ollama(local('qwen3:4b'), local('small:e2b'))), true)
  assert.equal(inOllama(SMALL, ollama(local('small:e2b-bf16'), local('small'))), false)
  assert.equal(inOllama(SMALL, ollama(local('small:e2b', false))), false)
  assert.equal(inOllama(LARGE, ollama(local('small:e2b'))), false)
  assert.equal(inOllama(SMALL, null), false)
})

test('a licence that is not known here has no sentence, instead of the one of another', () => {
  for (const id of ['openmdw-1.1', 'nemotron-oml', 'nvidia-open-model-agreement', 'nvidia-oml']) assert.ok(licenseText(id), id)
  assert.equal(licenseText('mit'), null)
  assert.equal(licenseText('constructor'), null)
})

test('the real list: what the view needs of each model is there, none is said to be tried, and every licence has its sentence', () => {
  const models = CATALOGUE.models as unknown as NemotronModel[]
  assert.ok(models.length > 0)
  assert.equal(new Set(models.map((m) => m.id)).size, models.length)
  assert.match(CATALOGUE.read_on, /^\d{4}-\d{2}-\d{2}$/)
  for (const m of models) {
    assert.equal(m.tried, false, m.id)
    assert.ok(licenseText(m.license.id), `${m.id}: ${m.license.id}`)
    assert.equal(m.download.gb, Math.min(...[m.ollama, m.llama_cpp, m.vllm].flatMap((w) => (w ? [w.gb] : []))), `${m.id}: the smallest of all`)
    if (vllmCommand(m) !== null) assert.match(vllmCommand(m)!, / --host 127\.0\.0\.1 --max-model-len \d+ /, `${m.id}: vLLM only listens on this computer`)
    if (m.llama_cpp) assert.match(llamaCommand(m)!, / -c \d+$/, m.id)
    assert.doesNotMatch(m.ollama?.tag ?? '', /cloud/, m.id)
    for (const code of m.languages.codes ?? []) assert.notEqual(new Intl.DisplayNames(['en'], { type: 'language', fallback: 'none' }).of(code), undefined, `${m.id}: ${code}`)
  }
})
