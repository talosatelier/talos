// What a server with no parser for the model leaves inside the text: its thinking («…</think>answer», usually without the opening
// mark, because the chat template writes it in the request) and its tool calls. The marks are those of the Nemotron 3 and 3.5
// templates and those of Gemma 4, which Bolt E2B and E4B use. Nothing here runs or interprets a call: it only recognises one.
// The first time, a mark could also be something the answer talks about: when in doubt, the text is left as it came. Once the
// server is known to mix them, or to send the thinking apart, there is no doubt left.

const THINKING_MARKS = [['<think>', '</think>'], ['<|channel>', '<channel|>']] as const
export type ClosingMark = (typeof THINKING_MARKS)[number][1]
/** What a server has shown in this session: it sends the thinking apart, or inside the text, closed by that mark. */
export type KnownThinking = 'apart' | ClosingMark

/** A mark alone on its line, or stuck to what is before (also a closing quote): after a space, an opening quote or a bracket, a sentence is talking about it. */
const NOT_MENTIONED = /(?<=^|\n|[^\s"'`(«“‘]["']?)/.source
/** And after it, these do not: the end of the line, or the answer stuck to it. */
const THEN_ANSWER = /(?=[ \t]*(?:\n|$)|[^ \t.,;:)\]"'»”’`])/.source

/** The text with its code covered up, letter by letter (positions stay the same): fences, also `~~~` or left open, indented lines and what goes between backticks. */
function coverCode(text: string): string {
  let fence: string | null = null
  return text.split('\n').map((line) => {
    const covered = 'x'.repeat(line.length)
    if (fence !== null) {
      const closes = /^[ \t>]*(`{3,}|~{3,})[ \t\r]*$/.exec(line)?.[1]
      if (closes?.startsWith(fence)) fence = null
      return covered
    }
    fence = /^[ \t>]*(`{3,}(?=[^`]*$)|~{3,})/.exec(line)?.[1] ?? null
    if (fence !== null || /^(?: {4}| {0,3}\t)/.test(line)) return covered
    return line.replace(/`[^`]*`/g, (c) => 'x'.repeat(c.length))
  }).join('\n')
}

/** Where the thinking closes, if nothing is known of the server: the mark as the template writes it, outside code, and not announced by a «:». -1: not for sure. */
function closesForSure(text: string, open: string, close: string): number {
  const covered = coverCode(text)
  const at = new RegExp(`${NOT_MENTIONED}${close.replace('|', '\\|')}${THEN_ANSWER}`).exec(covered)?.index ?? -1
  const before = covered.slice(0, Math.max(0, at))
  return before.includes(open) || before.trimEnd().endsWith(':') ? -1 : at
}

export interface SplitText {
  thought: string
  answer: string
  mark: ClosingMark
  /** The text began with the opening mark: it can only be thinking. */
  opened: boolean
}

/** Separates the thinking from the answer, or null if there is none for sure. `cut`: the output limit cut the text. */
export function splitLooseThinking(text: string, cut: boolean, known: KnownThinking | null = null): SplitText | null {
  if (known === 'apart') return null
  const start = text.length - text.trimStart().length
  for (const [open, close] of THINKING_MARKS) {
    const opened = text.startsWith(open, start)
    const sure = opened || known === close
    if (!sure && (known !== null || !text.includes(close))) continue
    const from = opened ? start + open.length : 0
    const end = sure ? text.indexOf(close, from) : closesForSure(text, open, close)
    if (end >= 0) return { thought: text.slice(from, end).trim(), answer: text.slice(end + close.length).trimStart(), mark: close, opened }
    if (sure && cut) return { thought: text.slice(from).trim(), answer: '', mark: close, opened }
  }
  return null
}

/** Shows live, of a server known to mix them, only what comes after the closing mark. `release`: the answer ended without it, and what was held is shown. */
export function showAfterThinking(show: (text: string) => void, mark: ClosingMark): { add: (delta: string) => void; release: () => void } {
  let held: string[] = []
  let closed = false
  // Only the end is looked at: a long thinking comes in hundreds of thousands of pieces.
  let end = ''
  return {
    add(delta) {
      if (closed) return show(delta)
      held.push(delta)
      end += delta
      if (!end.includes(mark)) {
        end = end.slice(1 - mark.length)
        return
      }
      closed = true
      const text = held.join('')
      const answer = text.slice(text.indexOf(mark) + mark.length).trimStart()
      if (answer !== '') show(answer)
    },
    release() {
      let text = ''
      for (const piece of closed ? [] : held) {
        text += piece
        if (text.length < 10_000) continue
        show(text)
        text = ''
      }
      if (text !== '') show(text)
      held = []
    },
  }
}

/**
 * The tool that a text asks for with the model's own format, or null. Only when it is clear: the call ends the text (the template
 * asks for «NO suffix»), or the output limit cut it, it is not inside code or mentioned in a sentence, and the tool exists.
 */
export function looseToolCall(text: string, tools: readonly string[], cut: boolean): string | null {
  const covered = coverCode(text)
  const formats = [
    { call: new RegExp(`(?:(?:^|\\n) {0,3}|${NOT_MENTIONED})<tool_call>\\s*<function=([^>\\n]+)>`, 'g'), ends: ['</tool_call>'] },
    { call: new RegExp(`${NOT_MENTIONED}<\\|tool_call>call:([\\w.-]+)\\{`, 'g'), ends: ['<tool_call|>', '<turn|>'] },
  ]
  for (const { call, ends } of formats) {
    if (!cut && !ends.some((e) => text.trimEnd().endsWith(e))) continue
    for (const m of covered.matchAll(call)) if (tools.includes(m[1]!.trim())) return m[1]!.trim()
  }
  return null
}
