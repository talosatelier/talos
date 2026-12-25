import { useState, type ReactElement } from 'react'
import { IconoMas, IconoPapelera } from '../../componentes/iconos.tsx'
import { numero, t } from '../../idioma/idioma.ts'
import { Group, NumberBox, Radios, Select } from '../fields.tsx'
import { toolName } from '../plan-names.ts'
import type { Machining, MachiningState } from '../store.ts'
import { COATINGS, HOLDINGS, TOOL_CHANGES, TOOL_KINDS, TOOL_MATERIALS, type Tool } from '../types.ts'
import { cornered, newTool, pointed, supposedOfTool, takesM6, withKind } from '../wizard.ts'

export function Tools({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const { holding, machine, tool_change, tools } = state.draft
  const [open, setOpen] = useState<string | null>(null)
  const sorted = tools.toSorted((a, b) => a.number - b.number)
  const repeated = [...new Set(sorted.filter((x, i) => sorted[i + 1]?.number === x.number).map((x) => x.number))]
  const typical = state.can !== null && tools.some((x) => Object.keys(supposedOfTool(x, state.can!)).length > 0)
  const add = () => {
    const x = newTool(tools)
    store.set({ tools: [...tools, x] })
    setOpen(x.id)
  }
  return (
    <div className="machining-columns">
      <div className="machining-stack">
        <Group title={t('machining.holding')}>
          <Radios
            label={t('machining.holding')} value={holding} onChange={(x) => store.set({ holding: x })} hace="machining-holding"
            options={HOLDINGS.map((id) => ({ id, name: t(`machining.holding.${id}`), help: t(`machining.holding.${id}.why`) }))}
          />
        </Group>
        <Group title={t('machining.change')}>
          <Radios
            label={t('machining.change')} value={tool_change} onChange={(x) => store.set({ tool_change: x })} hace="machining-change"
            options={TOOL_CHANGES.map((id) => ({
              id, name: t(`machining.change.${id}`), help: id === 'split' ? t('machining.change.split.why') : undefined,
              off: id === 'm6' && machine && !takesM6(machine.controller) ? t('sim.ahoraNo', { motivo: t('machining.change.m6.off', { controller: state.can?.controllers.find((c) => c.id === machine.controller)?.name ?? machine.controller }) }) : null,
            }))}
          />
        </Group>
      </div>
      <Group title={t('machining.tools')} help={t('machining.tools.help')}>
        {typical && <p className="machining-text texto-3" data-tools-typical>{t('machining.tools.typical')}</p>}
        {tools.length === 0 ? <p className="machining-text texto-3" role="status">{t('machining.tools.none')}</p> : (
          <ul className="machining-list machining-tools">
            {sorted.map((x) => (
              <li key={x.id} data-tool={x.id}>
                <div className="machining-tools__row">
                  <button type="button" className="fila" aria-expanded={open === x.id} aria-label={t('machining.tools.edit', { tool: `T${x.number} ${toolName(x)}` })} onClick={() => setOpen(open === x.id ? null : x.id)} data-hace="machining-tool-edit">
                    <span className="machining-tools__number">T{x.number}</span>
                    <span className="fila__texto">{toolName(x)}</span>
                    <span className="fila__meta">{t(`machining.tool.material.${x.material}`)}</span>
                  </button>
                  <button type="button" className="boton-icono" aria-label={t('machining.tools.remove', { tool: `T${x.number} ${toolName(x)}` })} onClick={() => store.set({ tools: tools.filter((y) => y.id !== x.id) })} data-hace="machining-tool-remove"><IconoPapelera /></button>
                </div>
                {open === x.id && <Editor x={x} store={store} state={state} />}
              </li>
            ))}
          </ul>
        )}
        {repeated.map((n) => <p key={n} className="machining-text estado--mirar" role="status">{t('machining.tool.sameNumber', { n })}</p>)}
        <div className="machining-buttons">
          <button type="button" className="boton boton--contorno" onClick={add} data-hace="machining-tool-add"><IconoMas />{t('machining.tools.add')}</button>
          {state.can && JSON.stringify(state.can.tools) !== JSON.stringify(tools) && (
            <button type="button" className="boton boton--fantasma" onClick={() => { setOpen(null); store.referenceTools() }} data-hace="machining-tools-reference">{t('machining.tools.reference')}</button>
          )}
        </div>
      </Group>
    </div>
  )
}

function Editor({ x, store, state }: { x: Tool; store: Machining; state: MachiningState }): ReactElement {
  const { tools, cost } = state.draft
  const threads = state.can?.threads ?? []
  const supposed = state.can ? supposedOfTool(x, state.can) : {}
  const put = (y: Partial<Tool>) => store.set({ tools: tools.map((z) => (z.id === x.id ? { ...z, ...y } : z)) })
  const number = (name: 'd_mm' | 'flute_length_mm' | 'stickout_mm' | 'shank_d_mm' | 'corner_radius_mm', label: string, min: number, max: number) => (
    <NumberBox label={label} value={x[name]} min={min} max={max} decimals={3} unit="mm" onChange={(v) => { if (v !== null) put({ [name]: v }) }} hace="machining-tool-number" supposed={supposed[name]} />
  )
  const price = cost.tool_eur?.[x.id]
  const putPrice = (v: number | null) => {
    const { [x.id]: _, ...rest } = cost.tool_eur ?? {}
    const { tool_eur: __, ...others } = cost
    const mine = v === null ? rest : { ...rest, [x.id]: v }
    store.set({ cost: Object.keys(mine).length > 0 ? { ...others, tool_eur: mine } : others })
  }
  return (
    <div className="machining-fields machining-tools__editor">
      <NumberBox label={t('machining.tool.number')} value={x.number} min={1} max={999} onChange={(v) => { if (v !== null) put({ number: v }) }} hace="machining-tool-number" />
      <Select label={t('machining.tool.kind')} value={x.kind} options={TOOL_KINDS.map((k) => [k, t(`machining.tool.kind.${k}`)] as const)} onChange={(k) => put(withKind(x, k, threads))} hace="machining-tool-pick" />
      {x.kind === 'tap'
        ? <Select label={t('machining.tool.thread')} value={x.thread ?? ''} options={[...new Set([x.thread ?? '', ...threads])].filter((y) => y !== '').map((y) => [y, y] as const)} onChange={(y) => put(withKind({ ...x, thread: y }, 'tap', threads))} hace="machining-tool-pick" />
        : number('d_mm', t('machining.tool.d'), 0.05, 200)}
      <NumberBox label={t('machining.tool.flutes')} value={x.flutes} min={1} max={12} onChange={(v) => { if (v !== null) put({ flutes: v }) }} hace="machining-tool-number" />
      {number('flute_length_mm', t('machining.tool.cut'), 0.1, 500)}
      {number('stickout_mm', t('machining.tool.stickout'), 0.1, 500)}
      <NumberBox optional label={t('machining.tool.holder')} help={t('machining.tool.holder.help')} value={x.holder_d_mm === 0 ? null : x.holder_d_mm} min={1} max={200} decimals={3} unit="mm" onChange={(v) => put({ holder_d_mm: v ?? 0 })} hace="machining-tool-number" supposed={supposed.holder_d_mm} />
      {number('shank_d_mm', t('machining.tool.shank'), 0.1, 200)}
      {cornered(x.kind) && number('corner_radius_mm', t('machining.tool.radius'), 0, x.d_mm / 2)}
      {pointed(x.kind) && <NumberBox optional label={t('machining.tool.angle')} value={x.tip_angle_deg} min={1} max={180} decimals={1} unit="°" onChange={(v) => put({ tip_angle_deg: v })} hace="machining-tool-number" supposed={supposed.tip_angle_deg} />}
      <Select label={t('machining.tool.material')} value={x.material} options={TOOL_MATERIALS.map((m) => [m, t(`machining.tool.material.${m}`)] as const)} onChange={(material) => put({ material })} hace="machining-tool-pick" />
      <Select label={t('machining.tool.coating')} value={x.coating} options={COATINGS.map((c) => [c, c === 'none' ? t('machining.tool.coating.none') : c.toUpperCase()] as const)} onChange={(coating) => put({ coating })} hace="machining-tool-pick" />
      <NumberBox optional label={t('machining.tool.price')} value={price ?? null} min={0} max={100000} decimals={2} unit="€" onChange={putPrice} hace="machining-tool-number" />
    </div>
  )
}

/** «T1 Ø6», for the summary. */
export const toolsInShort = (tools: readonly Tool[]): string => tools.map((x) => `T${x.number} Ø${numero(x.d_mm, 3)}`).join(' · ')
