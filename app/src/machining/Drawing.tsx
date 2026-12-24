import type { ReactElement } from 'react'
import { say } from './store.ts'
import type { DrawingData } from './types.ts'

/**
 * A drawing of the contract (data, in mm of paper) with the inks of the theme. `mark`: a point to call attention to (the hole being
 * talked about). `label`: what a screen reader says; without it, it is only decoration.
 */
export function Drawing({ data, mark = null, label }: { data: DrawingData; mark?: [number, number] | null; label?: string }): ReactElement {
  const [w, h] = data.size
  return (
    <svg className="machining-drawing" viewBox={`0 0 ${w} ${h}`} {...(label === undefined ? { 'aria-hidden': true } : { role: 'img', 'aria-label': label })}>
      {data.paths.map((p, i) => <path key={i} className={`machining-drawing__${p.kind}`} d={p.d} />)}
      {data.texts.map((x, i) => (
        <text key={i} x={x.x} y={x.y} fontSize={x.size} textAnchor={x.anchor} transform={x.angle === 0 ? undefined : `rotate(${x.angle} ${x.x} ${x.y})`}>{say(x.text)}</text>
      ))}
      {mark && <circle className="machining-drawing__mark" cx={mark[0]} cy={mark[1]} r={Math.max(w, h) / 45} data-drawing-mark />}
    </svg>
  )
}
