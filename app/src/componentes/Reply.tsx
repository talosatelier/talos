import { memo, type ReactElement, type ReactNode } from 'react'
import { readMarkdown, type Block, type Inline } from '../dominio/markdown.ts'

const TAG = { strong: 'strong', em: 'em', strike: 's' } as const

const inline = (xs: readonly Inline[]): ReactNode =>
  xs.map((x, i) => {
    if (typeof x === 'string') return x
    if (x.kind === 'code') return <code key={i}>{x.text}</code>
    const Tag = TAG[x.kind]
    return <Tag key={i}>{inline(x.children)}</Tag>
  })

function One({ b }: { b: Block }): ReactElement {
  switch (b.kind) {
    case 'text': return <p>{inline(b.children)}</p>
    // Below the headings of the window itself, whatever level the agent gives it.
    case 'heading': return <div className="reply__heading" role="heading" aria-level={Math.min(b.level + 2, 6)}>{inline(b.children)}</div>
    case 'code': return <pre className="reply__code">{b.text}</pre>
    case 'rule': return <hr />
    case 'quote': return <blockquote><Blocks of={b.blocks} /></blockquote>
    case 'list': {
      const items = b.items.map((x, i) => <li key={i} value={b.numbers?.[i]}><Blocks of={x} /></li>)
      return b.numbers === null ? <ul>{items}</ul> : <ol>{items}</ol>
    }
    case 'table':
      return (
        <div className="reply__table">
          <table>
            <thead><tr>{b.head.map((c, k) => <th key={k} data-align={b.align[k] ?? undefined}>{inline(c)}</th>)}</tr></thead>
            <tbody>{b.rows.map((r, i) => <tr key={i}>{r.map((c, k) => <td key={k} data-align={b.align[k] ?? undefined}>{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )
  }
}
const Blocks = ({ of }: { of: readonly Block[] }): ReactElement => <>{of.map((b, i) => <One key={i} b={b} />)}</>

/**
 * What an agent writes, with its format (D-388): bold, code, lists, tables, headings and quotes. It goes on the page as text of
 * React's, never as HTML, and a link is not one that can be pressed (`dominio/markdown.ts`). Painted again only if the text changes.
 */
export const Reply = memo(function Reply({ text }: { text: string }): ReactElement {
  return <div className="reply"><Blocks of={readMarkdown(text)} /></div>
})
