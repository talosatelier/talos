import type { ReactElement } from 'react'
import { piecesOf } from './quoted.ts'

/** A text of the program: what it writes between backticks, as code. */
export const Said = ({ text }: { text: string }): ReactElement => <>{piecesOf(text).map((p, i) => (p.code ? <code key={i} className="mono">{p.text}</code> : p.text))}</>
