// What a server with no parser leaves inside the text (electron/motor/loose-output.ts): where the thinking is cut, by what is known
// of the server in that session, and what is left whole. The cases come from the review R1 (25-12-2026); the marks, from the chat
// templates cited in `motor-local-servers.test.ts`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { looseToolCall, showAfterThinking, splitLooseThinking, type KnownThinking } from '../../electron/motor/loose-output.ts'

const F = '`'.repeat(3)
const split = (text: string, known: KnownThinking | null = null, cut = false) => {
  const s = splitLooseThinking(text, cut, known)
  return s === null ? null : [s.thought, s.answer]
}

/** Text of an answer that talks about the marks: nothing of it is thinking. */
const TALKS_ABOUT_THEM: [string, boolean?][] = [
  ['He leído plantilla.txt. Tiene un fallo grave en la línea 3: el bloque acaba así:\n</think>\ny le falta la apertura. No la he tocado.'],
  ['La plantilla acaba así:\n</think>\ny le falta la marca de apertura. Hay que añadir <think> al principio.'],
  [`Este es el fichero:\n${F}xml\n<a>\n</think>\n<b/>\n`, true],
  ['Ejemplo de plantilla:\n~~~\nrazona\n</think>\nrespuesta\n~~~\nEso es todo.'],
  ['Ejemplo de plantilla:\n~~~\nrazona\n</think>\nrespuesta, y se corta', true],
  ['Ejemplo de plantilla:\n\n    razona\n    fin</think>\n    respuesta\n\nEso es todo.'],
  ['Ejemplo de plantilla:\n\n\trazona\n\tfin</think>\n\trespuesta\n\nEso es todo.'],
  [`Ejemplo:\n${F}\`\n${F}\nhola\n${F}\nfin</think>\nresp\n${F}\`\nEso es todo.`],
  [`- En una lista:\n  ${F}\n  razona\n  </think>\n  ${F}\n- Nada más.`],
  ['Marcas que uso:\n- apertura:<think>\n- cierre:</think>\nNada más.'],
  ['Marcas de cierre:\n- Nemotron:</think>\n- Gemma:<channel|>\nNada más.'],
  ['The template closes the thinking with </think> and then answers.'],
  ['It closes with "</think>" and then answers.'],
  ['It closes with "</think>\nand then answers.'],
]
/** What a model really writes with its thinking inside: [text, thinking, answer]. */
const REAL: [string, string, string][] = [
  [`Lo pondré en ${F}python para que se lea.</think>\nAquí va:\n${F}python\nprint(40)\n${F}\nListo.`, `Lo pondré en ${F}python para que se lea.`, `Aquí va:\n${F}python\nprint(40)\n${F}\nListo.`],
  ['I will answer now.\r\n</think>\r\nHola.', 'I will answer now.', 'Hola.'],
  ['Say "yes"\n</think>\nyes', 'Say "yes"', 'yes'],
  ['La persona saluda. Contesto "Hola."</think>\nHola.', 'La persona saluda. Contesto "Hola."', 'Hola.'],
]
/** Real too, but in a way that could be talking about the mark: it is only cut once the server is known to mix them. */
const DOUBTFUL: [string, string, string][] = [
  ['I will answer now. </think>\nHola.', 'I will answer now.', 'Hola.'],
  ['I will answer now.\n</think> Hola.', 'I will answer now.', 'Hola.'],
  ['I will quote it.\n</think>"Hola" es el texto.', 'I will quote it.', '"Hola" es el texto.'],
  ['The person asks about the <think> tag of the template.\n</think>\nEs la marca de apertura.', 'The person asks about the <think> tag of the template.', 'Es la marca de apertura.'],
  ['I must not use ` here.</think>Usa `M3` siempre.', 'I must not use ` here.', 'Usa `M3` siempre.'],
  [`I will write:\n${F}python\nprint(1)</think>\nHere it is.`, `I will write:\n${F}python\nprint(1)`, 'Here it is.'],
  ['I will list them:\n</think>\nM3 and M4.', 'I will list them:', 'M3 and M4.'],
]

test('not known yet: text that talks about the marks is left whole, also in `~~~`, in indented code and in a fence with no end', () => {
  for (const [text, cut] of TALKS_ABOUT_THEM) assert.equal(split(text, null, cut), null, JSON.stringify(text))
})

test('not known yet: the mark as the template writes it is cut, also with a ``` with no pair in the thinking; when in doubt, the text stays whole', () => {
  for (const [text, thought, answer] of REAL) assert.deepEqual(split(text), [thought, answer], JSON.stringify(text))
  for (const [text] of DOUBTFUL) assert.equal(split(text), null, JSON.stringify(text))
})

test('a server known to mix them: cut at the first closing mark, wherever it is; with none, all is thinking only if the output limit cut it', () => {
  for (const [text, thought, answer] of [...REAL, ...DOUBTFUL]) assert.deepEqual(split(text, '</think>'), [thought, answer], JSON.stringify(text))
  assert.deepEqual(split('Pienso y pienso en la base de 40 mm y', '</think>', true), ['Pienso y pienso en la base de 40 mm y', ''])
  assert.equal(split('Hola, sin pensar.', '</think>'), null)
  // The mark of the other family is only text for this one.
  assert.equal(split('Gemma closes with\n<channel|>\nand answers.', '</think>'), null)
  assert.deepEqual(split('A <channel|>Uno.', '<channel|>'), ['A', 'Uno.'])
})

test('a text that starts with the opening mark is cut at the first closing one, known or not', () => {
  for (const known of [null, '</think>'] as const) {
    assert.deepEqual(split('<think>\nI will answer "Hola." </think> Hola </think>.', known), ['I will answer "Hola."', 'Hola </think>.'])
    assert.deepEqual(split('\n<think>\nLet me think and', known, true), ['Let me think and', ''])
  }
  assert.equal(split('<think> is the opening mark; it has no closing here.'), null)
})

test('a server that has sent thinking apart separates it well: no text is touched', () => {
  for (const [text] of [...TALKS_ABOUT_THEM, ...REAL, ...DOUBTFUL]) for (const cut of [false, true]) assert.equal(split(text, 'apart', cut), null, JSON.stringify(text))
  assert.equal(split('<think>\nx</think>\ny', 'apart'), null)
})

/** Shows a text live in pieces; gives what has been shown before finishing, and after it. */
function live(text: string, sizes: () => number, known: Exclude<KnownThinking, 'apart'> = '</think>') {
  let shown = ''
  const s = showAfterThinking((d) => { shown += d }, known)
  for (let i = 0; i < text.length;) {
    const n = Math.max(1, sizes())
    s.add(text.slice(i, i + n))
    i += n
  }
  const before = shown
  s.release()
  return { before, after: shown }
}

test('live, with a server that mixes them: only the answer, whole and in as many pieces as it comes, however it is cut', () => {
  let seed = 7
  const random = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff
  for (const text of ['Pienso A.</think>\nHola `</think>` fin.', '<think>\nuno "dos"\n</think>\n\nRespuesta.\nMás.', 'La marca:</think>, y sigo.', 'a </think> b\n</think>\nHola.']) {
    const final = split(text, '</think>')![1]!
    for (let k = 0; k < 500; k++) {
      const r = live(text, () => 1 + Math.floor(random() * random() * 14))
      assert.equal(r.before.trim(), final, JSON.stringify(text))
      assert.equal(r.after, r.before, 'nothing of the thinking is let go afterwards')
    }
  }
})

test('live, with a server that mixes them: what was held is shown whole when the answer stops with no closing mark', () => {
  const text = 'frase 1. '.repeat(5000)
  const r = live(text, () => 9)
  assert.equal(r.before, '')
  assert.equal(r.after, text)
})

test('live: the cost of holding a long thinking is linear (R1: 100 000 pieces took 11 s)', () => {
  const s = showAfterThinking(() => {}, '</think>')
  const t0 = performance.now()
  for (let i = 0; i < 200_000; i++) s.add('hola ')
  s.add('</think>')
  s.release()
  assert.ok(performance.now() - t0 < 2000, `${Math.round(performance.now() - t0)} ms`)
})

const call = (name: string) => `<tool_call>\n<function=${name}>\n<parameter=ruta>\nPROJECT.md\n</parameter>\n</function>\n</tool_call>`

test('a loose call is also recognised stuck to the end of a sentence; mentioned after a space, in code or in a fence left open, no', () => {
  const tools = ['leer', 'escribir']
  for (const text of [`I will read it.${call('leer')}`, `Lo miro${call('leer')}`, call('leer'), `I will read it.\n${call('leer')}`]) assert.equal(looseToolCall(text, tools, false), 'leer', JSON.stringify(text))
  // What the call itself carries does not count as code around it.
  assert.equal(looseToolCall(`I write it.<tool_call>\n<function=escribir>\n<parameter=contenido>\n${F}python\nprint(1)\n</parameter>\n</function>\n</tool_call>`, tools, false), 'escribir')
  for (const [text, cut] of [[`It says ${call('leer')}`, false], [`\`${call('leer')}\``, false], [`The format is:\n${F}\n${call('leer')}\nand then the result`, true], [`I will read it.${call('other')}`, false], [`I read it.${call('leer')}\nWaiting.`, false]] as const) {
    assert.equal(looseToolCall(text, tools, cut), null, JSON.stringify(text))
  }
})
