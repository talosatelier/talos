import type { ReactElement } from 'react'
import { numero, t } from '../../idioma/idioma.ts'
import { Group, NumberBox, Radios, Segments } from '../fields.tsx'
import { FAR_MM } from '../plan-rules.ts'
import { inspected, say, type Machining, type MachiningState } from '../store.ts'
import type { Vec3 } from '../types.ts'
import { CostBox } from './Machine.tsx'
import { Asking, boxOf } from './Part.tsx'

const AXES = ['x', 'y', 'z'] as const

export function Stock({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const { part, material, stock, mode } = state.draft
  const data = inspected(state)
  const recommended = part?.source === 'library' ? state.can?.library.find((p) => p.id === part.id)?.material : undefined
  /** To begin with, the box of the part with what is left over: the person puts theirs over it. */
  const around = (): Vec3 | null => {
    if (!data) return null
    const { box_min: a, box_max: b } = data.features
    const side = 2 * stock.allowance_side_mm
    return [b[0] - a[0] + side, b[1] - a[1] + side, b[2] - a[2] + stock.allowance_top_mm].map((x) => Math.ceil(x)) as Vec3
  }
  const size = stock.size_mm
  /** Still what TALOS put there, and not what the block measures. */
  const unmeasured = !stock.auto && size !== null && around()?.every((x, i) => x === size[i]) === true
  return (
    <div className="machining-columns">
      <Group title={t('machining.material')}>
        {!state.can ? <Asking state={state} /> : (
          <Radios
            label={t('machining.material')} value={material} onChange={(x) => store.set({ material: x })} hace="machining-material"
            options={state.can.materials.map((m) => {
              const mass = data?.mass_g[m.id]
              return {
                id: m.id, name: say(m.name),
                help: [mass === undefined ? null : t('machining.material.mass', { g: numero(mass, mass < 10 ? 1 : 0) }), ...m.hazards.map(say)].filter((x) => x !== null).join(' · '),
                end: m.id === recommended && <span className="insignia insignia--acento">{t('machining.material.recommended')}</span>,
              }
            })}
          />
        )}
        <div className="machining-fields"><CostBox name="material_eur_kg" unit="€/kg" store={store} state={state} /></div>
      </Group>
      <div className="machining-stack">
        <Group title={t('machining.stock')} help={data && t('machining.stock.allowances', { box: boxOf(data) })}>
          <p className="machining-text" data-stock-ask>{t('machining.stock.ask', { mm: numero(FAR_MM) })}</p>
          <Segments
            label={t('machining.stock.group')} value={stock.auto ? 'auto' : 'own'} hace="machining-stock"
            options={[['auto', t('machining.stock.auto')], ['own', t('machining.stock.own')]]}
            onChange={(x) => store.set({ stock: x === 'auto' ? { ...stock, auto: true, size_mm: null } : { ...stock, auto: false, size_mm: size ?? around() } })}
          />
          {unmeasured && <p className="machining-text estado--mirar" role="status" data-stock-unmeasured>{t('machining.stock.unmeasured')}</p>}
          {!stock.auto && size && (
            <div className="machining-fields">
              {AXES.map((axis, i) => (
                <NumberBox
                  key={axis} label={t(`machining.stock.${axis}`)} value={size[i]!} min={1} max={5000} decimals={2} unit="mm" hace="machining-stock-size"
                  onChange={(x) => { if (x !== null) store.set({ stock: { ...stock, size_mm: size.with(i, x) as Vec3 } }) }}
                />
              ))}
            </div>
          )}
          <div className="machining-fields">
            <NumberBox label={t('machining.stock.side')} value={stock.allowance_side_mm} min={0} max={100} decimals={2} unit="mm" onChange={(x) => { if (x !== null) store.set({ stock: { ...stock, allowance_side_mm: x } }) }} hace="machining-allowance" />
            <NumberBox label={t('machining.stock.top')} value={stock.allowance_top_mm} min={0} max={100} decimals={2} unit="mm" onChange={(x) => { if (x !== null) store.set({ stock: { ...stock, allowance_top_mm: x } }) }} hace="machining-allowance" />
          </div>
        </Group>
        <Group title={t('machining.mode')}>
          <Radios
            label={t('machining.mode.group')} value={mode} onChange={(x) => store.set({ mode: x })} hace="machining-mode"
            options={(['final', 'fast'] as const).map((id) => ({ id, name: t(`machining.mode.${id}`), help: t(`machining.mode.${id}.why`) }))}
          />
        </Group>
      </div>
    </div>
  )
}
