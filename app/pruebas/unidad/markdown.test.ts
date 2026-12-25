// What an agent writes, read as Markdown: what comes out as format, what stays as written, and that a long or broken text does not
// hang the page.
import assert from 'node:assert/strict'
import test from 'node:test'
import { plainText, readMarkdown, type Block, type Inline } from '../../src/dominio/markdown.ts'

/** A short way to write what is expected: **strong**, *em*, `code`, ~~strike~~ as tags. */
const show = (xs: Inline[]): string => xs.map((x) => (typeof x === 'string' ? x : x.kind === 'code' ? `<code>${x.text}</code>` : `<${x.kind}>${show(x.children)}</${x.kind}>`)).join('')
const block = (b: Block): string => {
  switch (b.kind) {
    case 'text': return show(b.children)
    case 'heading': return `h${b.level}(${show(b.children)})`
    case 'code': return `code(${b.text})`
    case 'rule': return 'rule'
    case 'quote': return `quote(${b.blocks.map(block).join(' / ')})`
    case 'list': return `${b.numbers === null ? 'ul' : `ol${b.numbers.every((x, k) => x === b.numbers![0]! + k) ? b.numbers[0] : b.numbers}`}(${b.items.map((i) => i.map(block).join(' / ')).join(' | ')})`
    case 'table': return `table(${[b.head, ...b.rows].map((r) => r.map(show).join(' | ')).join(' // ')})`
  }
}
const read = (t: string): string[] => readMarkdown(t).map(block)
const one = (t: string): string => read(t).join(' ## ')

test('bold, italics, code and struck text, also one inside another', () => {
  assert.equal(one('the same four are still **to review**, mostly'), 'the same four are still <strong>to review</strong>, mostly')
  assert.equal(one('**New tibia (`parts/tibia.step`):** longer'), '<strong>New tibia (<code>parts/tibia.step</code>):</strong> longer')
  assert.equal(one('**`assembly.json`:** moved'), '<strong><code>assembly.json</code>:</strong> moved')
  assert.equal(one('*a* _b_ __c__ ~~d~~ ***e***'), '<em>a</em> <em>b</em> <strong>c</strong> <strike>d</strike> <strong><em>e</em></strong>')
  assert.equal(one('**a *b* c**'), '<strong>a <em>b</em> c</strong>')
  assert.equal(one('``a ` b`` and ` x `'), '<code>a ` b</code> and <code>x</code>')
  assert.equal(one('这是**重点**文字'), '这是<strong>重点</strong>文字')
})

test('what is not format stays as it was written', () => {
  for (const t of ['2 * 3 * 4 = 24', '5*3*2 mm', '2**3**4', 'snake_case_name and __init__.py', 'M3*0.5*8', '**not closed', 'a ` alone', '`**', '** a **', 'a ~ b ~ c', '*** and ****', 'C:\\parts\\tibia', '<b>x</b> &amp; <img src=x onerror=alert(1)>'])
    assert.equal(one(t), t, t)
  assert.equal(one('`**a**`'), '<code>**a**</code>', 'inside code nothing is format')
  assert.equal(one('\\*a\\* and \\`b\\`'), '*a* and `b`', 'what is escaped comes out without the bar')
})

test('a product between brackets keeps its signs, and names in any alphabet keep their bars', () => {
  for (const t of ['(40-2)*3*(10+1) mm3', 'f(x)*2*g(y)', 'a[0]*2*[b]', '2*(3+4)*5', 'está_abierta_', 'la_señal_año', 'ñ_a_ñ'])
    assert.equal(one(t), t, t)
  assert.equal(one('*(a note)* and (*b*) and **(c)**(d)'), '<em>(a note)</em> and (<em>b</em>) and <strong>(c)</strong>(d)')
})

test('a backslash goes only in front of a sign of the format: formulas and commands stay as they were written', () => {
  assert.equal(one('\\*no\\* 1\\. a\\_b \\$5 \\\\'), '*no* 1. a_b $5 \\')
  for (const t of ['$ m = 1{,}2 \\, \\text{kg} $', '$$ \\sigma_{b} = \\frac{6 \\cdot M}{b h^2} $$', 'find . -name x -exec rm {} \\;', '{\\"a\\": 1}', '5\\!'])
    assert.equal(one(t), t, t)
})

test('the numbers of a list are the ones that were written, unless they are repeated', () => {
  assert.deepEqual(read('2. knee\n5. hip\n7. neck'), ['ol2,5,7(knee | hip | neck)'])
  assert.deepEqual(read('1. a\n1. b\n1. c'), ['ol1(a | b | c)'])
  assert.deepEqual(read('3. a\n2. b\n1. c'), ['ol3,2,1(a | b | c)'])
  assert.equal(plainText('2. knee\n5. hip'), '2. knee 5. hip')
})

test('a link shows where it goes: its text and its address', () => {
  assert.equal(one('see [the page](https://a.example/x_y_z) now'), 'see the page (https://a.example/x_y_z) now')
  assert.equal(one('[https://a.example](https://a.example)'), 'https://a.example')
  assert.equal(one('![a photo](brief/a.png)'), 'a photo (brief/a.png)')
  assert.equal(one('https://a.example/x_y_z*'), 'https://a.example/x_y_z*')
  assert.equal(one('a[0](x y) and [b] (c)'), 'a[0](x y) and [b] (c)')
})

test('paragraphs, headings, lines, quotes and blocks of code', () => {
  assert.deepEqual(read('one\ntwo\n\nthree'), ['one\ntwo', 'three'], 'a new line inside a paragraph is kept')
  assert.deepEqual(read('# A\n### B **c** ##\n#no\n####### no'), ['h1(A)', 'h3(B <strong>c</strong>)', '#no\n####### no'])
  assert.deepEqual(read('a\n\n---\n\nb\n***\n- - -'), ['a', 'rule', 'b', 'rule', 'rule'])
  assert.deepEqual(read('> a\n> - b\n\nc'), ['quote(a / ul(b))', 'c'])
  assert.deepEqual(read('x\n```python\na = "**b**"\n\n  c\n```\ny'), ['x', 'code(a = "**b**"\n\n  c)', 'y'])
  assert.deepEqual(read('```\nnot closed yet\n- a'), ['code(not closed yet\n- a)'], 'while it is being written')
  assert.deepEqual(read('````\n```\n````'), ['code(```)'])
  assert.deepEqual(read(''), [])
  assert.deepEqual(read(' \r\n\r\na\r\nb'), ['a\nb'])
})

test('lists: with bullets, with numbers, one inside another, and with several paragraphs', () => {
  assert.deepEqual(read('**What I changed**\n- **How:** x\n  goes on\n- y'), ['<strong>What I changed</strong>', 'ul(<strong>How:</strong> x\ngoes on | y)'])
  assert.deepEqual(read('3. a\n4. b\n   - c\n   - d\n5) e'), ['ol3(a | b / ul(c | d))', 'ol5(e)'])
  assert.deepEqual(read('- a\n\n- b\n\n  second\n\nout'), ['ul(a | b / second)', 'out'])
  assert.deepEqual(read('- a\n  ```\n  x\n    y\n  ```\n- b'), ['ul(a / code(x\n  y) | b)'])
  assert.deepEqual(read('- a\nb'), ['ul(a\nb)'], 'a line that goes on without its indent')
  assert.deepEqual(read('* a\n+ b'), ['ul(a)', 'ul(b)'])
  assert.deepEqual(read('In 2026. ok\n2026. a year\n-5 mm\n1.5 mm'), ['In 2026. ok\n2026. a year\n-5 mm\n1.5 mm'], 'inside a paragraph, only 1. starts a list')
  assert.deepEqual(read('- [ ] a\n- [x] b'), ['ul(☐ a | ☑ b)'])
})

test('tables: with their lines or without them, and what is not a table', () => {
  assert.deepEqual(read('**Results**\n\n| Check | Now |\n|---|:-:|\n| `prints` | to review, 17 |\n| `simulate` | **10.80×** |\n\nend'),
    ['<strong>Results</strong>', 'table(Check | Now // <code>prints</code> | to review, 17 // <code>simulate</code> | <strong>10.80×</strong>)', 'end'])
  const [t] = readMarkdown('a | b | c\n:-- | --: | :-:\n1 | 2\n1 | 2 | 3 | 4\n`x \\| y` | \\| | z')
  assert.equal(block(t!), 'table(a | b | c // 1 | 2 |  // 1 | 2 | 3 | 4 // <code>x | y</code> | | | z)', 'a short row is filled, and a long one keeps what is left over in its last cell')
  assert.deepEqual(t!.kind === 'table' && t!.align, ['left', 'right', 'center'])
  assert.deepEqual(read('a | b\nc | d'), ['a | b\nc | d'])
  assert.deepEqual(read('a | b\n---'), ['a | b', 'rule'])
  assert.deepEqual(read('| a |\n|---|---|'), ['| a |\n|---|---|'], 'with another number of columns it is not one')
  assert.deepEqual(read('Summary:\n| a | b |\n|---|---|\n| 1 | 2 |'), ['Summary:', 'table(a | b // 1 | 2)'])
})

test('a row with more cells than the head loses nothing: a result is never hidden', () => {
  const rows = (head: string, ...xs: string[]): Inline[][][] => {
    const [t] = readMarkdown([head, head.replace(/[^|]+/g, '---'), ...xs].join('\n'))
    return t?.kind === 'table' ? t.rows : assert.fail('it is not a table')
  }
  const cells = (row: string, head = '| Check | Result |'): string[] => rows(head, row)[0]!.map(show)
  assert.deepEqual(cells('| `fits|holds` | fails |'), ['<code>fits|holds</code>', 'fails'], 'a bar inside code does not split, if that way the row fits')
  assert.deepEqual(cells('| ``a|`b`` | `c \\| d|e` |'), ['<code>a|`b</code>', '<code>c | d|e</code>'])
  assert.deepEqual(cells('| tibia | passes | but the knee fails: 0.35 |'), ['tibia', 'passes | but the knee fails: 0.35'])
  assert.deepEqual(cells('| |F| max | 12 N |'), ['', 'F | max | 12 N'])
  assert.deepEqual(cells('| `a|b` | c | d |'), ['<code>a|b</code>', 'c | d'], 'also when there is still one left over')
  assert.deepEqual(cells('| a ` b | c | ` d |'), ['a ` b', 'c | ` d'], 'one that does not close is not code')
  assert.deepEqual(cells('| a | b | |'), ['a', 'b'], 'an empty one says nothing')
  assert.equal(plainText('| Check | Result |\n|---|---|\n| `fits|holds` | fails |'), 'Check · Result fits|holds · fails')

  // Whatever the row, every word of it comes out, and in its order.
  let seed = 7
  const pick = (n: number): number => (seed = (seed * 48271) % 2147483647) % n
  for (let k = 0; k < 4000; k++) {
    let n = 0
    const row = Array.from({ length: 1 + pick(14) }, () => ['|', '|', '`', '``', '\\|', ' ', `w${n++}`, `w${n++}`][pick(8)]!).join('')
    const line = row.trim() === '' || !row.includes('|') ? `| ${row} |` : row
    if (/^\s*(`{3,}|[-*+] |>)/.test(line)) continue
    assert.deepEqual(plainText(`| a | b |\n|---|---|\n${line}`).match(/w\d+/g), line.match(/w\d+/g), JSON.stringify(line))
  }
})

test('in one line, only the words', () => {
  assert.equal(plainText('**Results**\n\n| a | b |\n|---|---|\n| `x` | *2* |\n\n- one\n- two\n\n```\nz\n```'), 'Results a · b x · 2 one two z')
  assert.equal(plainText('2 * 3 and [p](q)'), '2 * 3 and p (q)')
})

test('nothing takes longer than its length asks for, and no depth breaks it', () => {
  const n = 40_000
  const hard: Record<string, string> = {
    stars: '*a '.repeat(n), doubles: '**a'.repeat(n), ticks: Array.from({ length: 900 }, (_, i) => '`'.repeat(i % 60 + 1) + 'x').join(' '), brackets: '['.repeat(n), links: '[a]('.repeat(n),
    quotes: '>'.repeat(n), lists: Array.from({ length: 1500 }, (_, i) => `${' '.repeat(i)}- a`).join('\n'), pipes: `${'|a'.repeat(n)}\n${'|-'.repeat(n)}`, hashes: `# a${' #'.repeat(n)}b`,
    dashes: `${'- '.repeat(n)}x`, spaces: `a${' '.repeat(n)}b`, bars: '\\'.repeat(n), mixed: '*a **b _c ~~d `e'.repeat(n / 8), longRow: `|a|b|\n|-|-|\n${'|`x'.repeat(n)}`, fences: '```\n'.repeat(n / 4), nested: '- '.repeat(n) + 'a',
  }
  for (const [name, text] of Object.entries(hard)) {
    const start = performance.now()
    readMarkdown(text)
    plainText(text)
    assert.ok(performance.now() - start < 3000, `${name}: ${Math.round(performance.now() - start)} ms`)
  }
})
