// What an agent writes, read as Markdown: the part of it that agents use (bold, code, lists, tables, headings, quotes), and nothing
// else. It gives data and never HTML: React writes it as text, so nothing in a reply can put anything of its own on the page. A
// link is not one that can be pressed: its text and its address are shown.
//
// Two rules differ from CommonMark, so that sizes and names come out as they were written: `*`, `_` and `~~` do not count between
// two letters or digits (`5*3*2`, `snake_case`), and a new line inside a paragraph is kept.
//
// Every step goes once over the text, or stops at a fixed depth: a long or broken reply cannot hang the page.

export type Inline = string | { kind: 'code'; text: string } | { kind: 'strong' | 'em' | 'strike'; children: Inline[] }
export type Align = 'left' | 'center' | 'right' | null
export type Block =
  | { kind: 'text'; children: Inline[] }
  | { kind: 'heading'; level: number; children: Inline[] }
  | { kind: 'code'; text: string }
  | { kind: 'rule' }
  | { kind: 'quote'; blocks: Block[] }
  /** `numbers`: the one of each item, or null with bullets. */
  | { kind: 'list'; numbers: number[] | null; items: Block[][] }
  | { kind: 'table'; align: Align[]; head: Inline[][]; rows: Inline[][][] }

const MAX_DEPTH = 8
const MAX_COLUMNS = 40

// ---------------------------------------------------------------- inside a line

const KIND: Record<string, 'strong' | 'em' | 'strike'> = { '**': 'strong', __: 'strong', '*': 'em', _: 'em', '~~': 'strike' }
const word = (c: string | undefined): boolean => c !== undefined && /[A-Za-z0-9]/.test(c)
/** For `_`, any alphabet: it is only part of names. For `*` that would leave `这是**重点**文字` as written. */
const letter = (c: string | undefined): boolean => c !== undefined && /[\p{L}\p{N}]/u.test(c)
/** What loses the backslash in front: the signs of the format, and `$ % &`. Not the rest: `1.2 \, \text{kg}` would gain a comma, and
    `find … {} \;` would no longer work. */
const ESCAPED = /[\\`*_[\]()#+\-.|~<>$%&]/
const space = (c: string | undefined): boolean => c === undefined || /\s/.test(c)
const LINK = /\[([^[\]\n]*)\]\(([^()\s]+)\)/y
const ADDRESS = /https?:\/\/[^\s<>"'`|*)\]]+/y
const at = (r: RegExp, text: string, i: number): RegExpExecArray | null => {
  r.lastIndex = i
  return r.exec(text)
}

const put = (out: Inline[], s: string): void => {
  const last = out.length - 1
  if (typeof out[last] === 'string') out[last] += s
  else if (s !== '') out.push(s)
}
const putAll = (out: Inline[], xs: readonly Inline[]): void => {
  for (const x of xs) {
    if (typeof x === 'string') put(out, x)
    else out.push(x)
  }
}

/** Where each run of backticks closes: at the next run of its same length. */
function codeSpans(text: string): Map<number, number> {
  const closes = new Map<number, number>()
  const before = new Map<number, number>()
  const runs = [...text.matchAll(/`+/g)]
  for (const { 0: { length }, index } of runs) {
    const open = before.get(length)
    if (open !== undefined) closes.set(open, index)
    before.set(length, index)
  }
  return closes
}

function readInline(text: string): Inline[] {
  const closes = codeSpans(text)
  /** What is open: its mark and what it has inside so far. The first one is the line itself. */
  const open: { mark: string; out: Inline[] }[] = [{ mark: '', out: [] }]
  const out = (): Inline[] => open[open.length - 1]!.out
  const isOpen = (mark: string): boolean => open.some((o) => o.mark === mark)
  const start = (mark: string): void => {
    if (open.length > MAX_DEPTH) put(out(), mark)
    else open.push({ mark, out: [] })
  }
  /** What stayed open from `from` on was not format: it goes back to what holds it, with its mark. */
  const giveBack = (from: number): void => {
    for (const o of open.splice(from)) {
      put(out(), o.mark)
      putAll(out(), o.out)
    }
  }
  const close = (mark: string): void => {
    giveBack(open.findLastIndex((o) => o.mark === mark) + 1)
    const { out: children } = open.pop()!
    out().push({ kind: KIND[mark]!, children })
  }

  let i = 0
  while (i < text.length) {
    const c = text[i]!
    if (c === '\\' && ESCAPED.test(text[i + 1] ?? '')) {
      put(out(), text[i + 1]!)
      i += 2
    } else if (c === '`') {
      let n = 1
      while (text[i + n] === '`') n++
      const end = closes.get(i)
      if (end === undefined) put(out(), text.slice(i, i + n))
      else {
        const inside = text.slice(i + n, end)
        const padded = inside.startsWith(' ') && inside.endsWith(' ') && inside.trim() !== ''
        out().push({ kind: 'code', text: padded ? inside.slice(1, -1) : inside })
      }
      i = end === undefined ? i + n : end + n
    } else if ((c === '[' || (c === '!' && text[i + 1] === '[')) && !word(text[i - 1]) && at(LINK, text, c === '!' ? i + 1 : i)) {
      const [whole, label, address] = at(LINK, text, c === '!' ? i + 1 : i)!
      putAll(out(), readInline(label!))
      if (label !== address) put(out(), label!.trim() === '' ? address! : ` (${address})`)
      i += whole.length + (c === '!' ? 1 : 0)
    } else if (c === 'h' && !word(text[i - 1]) && at(ADDRESS, text, i)) {
      const [address] = at(ADDRESS, text, i)!
      put(out(), address)
      i += address.length
    } else if (c === '*' || c === '_' || c === '~') {
      let n = 1
      while (text[i + n] === c) n++
      const [before, after] = [text[i - 1], text[i + n]]
      // `_` is part of names and paths, also next to a dot or a bar: `__init__.py`, `/_x_/y`.
      const inName = (near: string | undefined, beyond: string | undefined): boolean => (c === '_' ? letter(near) || (near !== undefined && './\\:=-'.includes(near) && letter(beyond)) : word(near))
      // One `*` next to a bracket is a product: `(40-2)*3*(10+1)`.
      const product = (near: string | undefined, brackets: string): boolean => c === '*' && n === 1 && near !== undefined && brackets.includes(near)
      const canOpen = !space(after) && !inName(before, text[i - 2]) && !product(before, ')]')
      const canClose = !space(before) && !inName(after, text[i + n + 1]) && !product(after, '([')
      const [one, two] = [c, c + c]
      const marks = c === '~' ? (n === 2 ? [two] : []) : n === 1 ? [one] : n === 2 ? [two] : n === 3 ? [two, one] : []
      const closing = canClose ? marks.filter(isOpen).sort((a, b) => open.findLastIndex((o) => o.mark === b) - open.findLastIndex((o) => o.mark === a)) : []
      if (closing.length > 0) {
        for (const m of closing) close(m)
        put(out(), c.repeat(n - closing.join('').length))
      } else if (canOpen && marks.length > 0) marks.forEach(start)
      else put(out(), c.repeat(n))
      i += n
    } else {
      let end = i + 1
      while (end < text.length && !/[\\`[!h*_~]/.test(text[end]!)) end++
      put(out(), text.slice(i, end))
      i = end
    }
  }
  giveBack(1)
  return open[0]!.out
}

// ---------------------------------------------------------------- the blocks

const blank = (line: string): boolean => line.trim() === ''
const indentOf = (line: string): number => line.length - line.trimStart().length

interface Item { indent: number; offset: number; ordered: boolean; mark: string; number: number; text: string }
function itemOf(line: string): Item | null {
  const m = /^( *)([-*+]|\d{1,9}[.)]) +(?=\S)/.exec(line)
  if (!m || isRule(line)) return null
  const mark = m[2]!
  const ordered = mark.length > 1
  const text = line.slice(m[0].length).replace(/^\[( |x|X)\] +/, (_, x: string) => (x === ' ' ? '☐ ' : '☑ '))
  return { indent: m[1]!.length, offset: m[0].length, ordered, mark: ordered ? mark.at(-1)! : mark, number: ordered ? Number.parseInt(mark, 10) : 0, text }
}
const isRule = (line: string): boolean => /^(-{3,}|\*{3,}|_{3,})$/.test(line.replace(/\s/g, ''))
const fenceOf = (line: string): { indent: number; mark: string } | null => {
  const m = /^( *)(`{3,}|~{3,})[^`]*$/.exec(line)
  return m ? { indent: m[1]!.length, mark: m[2]! } : null
}
const isHeading = (line: string): boolean => /^ {0,3}#{1,6} +\S/.test(line)
const isQuote = (line: string): boolean => /^ {0,3}>/.test(line)

/** The cells of a row, split at the bars that are not escaped; with `code`, neither at those inside code. */
function cellsOf(line: string, code = false): string[] {
  const s = line.trim()
  const closes = code ? codeSpans(s) : null
  const cells: string[] = []
  let cell = ''
  for (let i = s.startsWith('|') ? 1 : 0; i < s.length; i++) {
    if (s[i] === '\\' && s[i + 1] === '|') {
      cell += '|'
      i++
    } else if (s[i] === '|') {
      cells.push(cell.trim())
      cell = ''
    } else if (closes && s[i] === '`') {
      let n = 1
      while (s[i + n] === '`') n++
      const end = (closes.get(i) ?? i) + n
      cell += s.slice(i, end).replaceAll('\\|', '|')
      i = end - 1
    } else cell += s[i]
  }
  if (cell !== '') cells.push(cell.trim())
  return cells
}
/** A row under a head of so many columns. With cells left over, a bar was usually inside code (`fits|holds`); what is still left over
    goes in the last cell, with its bars: cut, as in GitHub, it would hide a result. */
function rowOf(line: string, columns: number): string[] {
  let cells = cellsOf(line)
  if (cells.length <= columns) return cells
  const whole = cellsOf(line, true)
  if (whole.length >= columns) cells = whole
  while (cells.length > columns && cells.at(-1) === '') cells.pop()
  return [...cells.slice(0, columns - 1), cells.slice(columns - 1).join(' | ')]
}
/** The columns, if these two lines are the head of a table and the line under it. */
function columnsOf(line: string, under: string | undefined): { head: string[]; align: Align[] } | null {
  if (under === undefined || !line.includes('|') || !/^[\s|:-]+$/.test(under) || !under.includes('-')) return null
  const [head, marks] = [cellsOf(line), cellsOf(under)]
  if (head.length !== marks.length || head.length > MAX_COLUMNS || !marks.every((m) => /^:?-+:?$/.test(m))) return null
  return { head, align: marks.map((m) => (m.endsWith(':') ? (m.startsWith(':') ? 'center' : 'right') : m.startsWith(':') ? 'left' : null)) }
}

/** Does this line start another block, right under a paragraph? */
const interrupts = (line: string, under: string | undefined): boolean => {
  const item = itemOf(line)
  return (item !== null && (!item.ordered || item.number === 1)) || fenceOf(line) !== null || isHeading(line) || isRule(line) || isQuote(line) || columnsOf(line, under) !== null
}

function readBlocks(lines: readonly string[], depth: number): Block[] {
  const out: Block[] = []
  if (depth > MAX_DEPTH) {
    const text = lines.join('\n').trim()
    return text === '' ? [] : [{ kind: 'text', children: [text] }]
  }
  let i = 0
  while (i < lines.length) {
    const line = lines[i]!
    if (blank(line)) {
      i++
      continue
    }
    const fence = fenceOf(line)
    if (fence) {
      const text: string[] = []
      for (i++; i < lines.length; i++) {
        const l = lines[i]!
        const end = l.trim()
        if (end.length >= fence.mark.length && end === fence.mark[0]!.repeat(end.length)) break
        text.push(l.slice(Math.min(fence.indent, indentOf(l))))
      }
      i++
      out.push({ kind: 'code', text: text.join('\n') })
      continue
    }
    if (isHeading(line)) {
      const s = line.trim()
      const level = /^#+/.exec(s)![0].length
      let end = s.length
      while (s[end - 1] === '#') end--
      out.push({ kind: 'heading', level, children: readInline(s.slice(level, s[end - 1] === ' ' ? end : s.length).trim()) })
      i++
      continue
    }
    if (isRule(line)) {
      out.push({ kind: 'rule' })
      i++
      continue
    }
    if (isQuote(line)) {
      const inside: string[] = []
      for (; i < lines.length && isQuote(lines[i]!); i++) inside.push(lines[i]!.trimStart().replace(/^> ?/, ''))
      out.push({ kind: 'quote', blocks: readBlocks(inside, depth + 1) })
      continue
    }
    const first = itemOf(line)
    if (first) {
      const items: Block[][] = []
      const written: number[] = []
      for (let item: Item | null = first; item !== null;) {
        const inside = [item.text]
        written.push(item.number)
        const { indent, offset, ordered } = item
        const sibling = (l: string): Item | null => {
          const x = itemOf(l)
          return x && x.ordered === ordered && x.indent < offset ? x : null
        }
        for (i++; i < lines.length; i++) {
          let next = i
          while (next < lines.length && blank(lines[next]!)) next++
          const l = lines[next]
          if (l === undefined || sibling(l)) break
          if (indentOf(l) > indent) {
            for (; i < next; i++) inside.push('')
            inside.push(l.slice(Math.min(indentOf(l), offset)))
          } else if (next === i && !interrupts(l, lines[i + 1])) inside.push(l)
          else break
        }
        items.push(readBlocks(inside, depth + 1))
        while (i < lines.length && blank(lines[i]!)) i++
        const following: Item | null = i < lines.length ? sibling(lines[i]!) : null
        item = following?.mark === first.mark ? following : null
      }
      // «2. 5. 7.» are kept, since the text may name them; if one is repeated («1. 1. 1.») they are counted, as is the custom.
      const repeated = written.some((x, k) => k > 0 && x === written[k - 1])
      out.push({ kind: 'list', numbers: first.ordered ? (repeated ? written.map((_, k) => first.number + k) : written) : null, items })
      continue
    }
    const columns = columnsOf(line, lines[i + 1])
    if (columns) {
      const rows: Inline[][][] = []
      for (i += 2; i < lines.length && !blank(lines[i]!) && lines[i]!.includes('|') && !fenceOf(lines[i]!); i++) {
        const cells = rowOf(lines[i]!, columns.head.length)
        rows.push(columns.head.map((_, k) => readInline(cells[k] ?? '')))
      }
      out.push({ kind: 'table', align: columns.align, head: columns.head.map(readInline), rows })
      continue
    }
    const text = [line.trim()]
    for (i++; i < lines.length && !blank(lines[i]!) && !interrupts(lines[i]!, lines[i + 1]); i++) text.push(lines[i]!.trimEnd())
    out.push({ kind: 'text', children: readInline(text.join('\n')) })
  }
  return out
}

export function readMarkdown(text: string): Block[] {
  return readBlocks(text.split(/\r?\n/).map((l) => l.replace(/^[ \t]+/, (s) => s.replaceAll('\t', '    '))), 0)
}

// ---------------------------------------------------------------- only the words

const wordsOf = (xs: readonly Inline[]): string => xs.map((x) => (typeof x === 'string' ? x : x.kind === 'code' ? x.text : wordsOf(x.children))).join('')
const blockWords = (b: Block): string => {
  switch (b.kind) {
    case 'text': case 'heading': return wordsOf(b.children)
    case 'code': return b.text
    case 'rule': return ''
    case 'quote': return b.blocks.map(blockWords).join(' ')
    case 'list': return b.items.map((x, i) => (b.numbers ? `${b.numbers[i]}. ` : '') + x.map(blockWords).join(' ')).join(' ')
    case 'table': return [b.head, ...b.rows].map((r) => r.map(wordsOf).join(' · ')).join(' ')
  }
}
/** The same, in one line and without its format: for the rows that show the end of a reply. */
export const plainText = (text: string): string => readMarkdown(text).map(blockWords).join(' ').replace(/\s+/g, ' ').trim()
