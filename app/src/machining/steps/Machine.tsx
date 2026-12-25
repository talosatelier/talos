import { useId, type ReactElement } from 'react'
import { t } from '../../idioma/idioma.ts'
import { Check, Group, NumberBox, Radios, Select, Supposed } from '../fields.tsx'
import type { Machining, MachiningState } from '../store.ts'
import { CONTROLLERS, MACHINE_COOLANTS, MACHINE_KINDS, RIGIDITIES, type Machine as MachineData, type Vec3 } from '../types.ts'
import { supposedOfMachine } from '../wizard.ts'
import { Asking } from './Part.tsx'

const AXES = ['X', 'Y', 'Z'] as const

export function Machine({ store, state }: { store: Machining; state: MachiningState }): ReactElement {
  const { can, draft: { machine } } = state
  const put = (x: Partial<MachineData>) => { if (machine) store.set({ machine: { ...machine, ...x } }) }
  const reference = can?.machines.find((m) => JSON.stringify(m.machine) === JSON.stringify(machine))?.id ?? null
  const nameId = useId()
  const supposed = machine && can ? supposedOfMachine(machine, can.machines) : {}
  const number = (name: 'rpm_min' | 'rpm_max' | 'spindle_w' | 'feed_max_mm_min' | 'plunge_max_mm_min' | 'rapid_mm_min' | 'spinup_s', label: string, unit: string, min: number, max: number, help?: string) => (
    <NumberBox label={label} value={machine![name]} min={min} max={max} decimals={name === 'spinup_s' ? 1 : 0} unit={unit} onChange={(x) => { if (x !== null) put({ [name]: x }) }} hace="machining-machine-number" help={help} supposed={supposed[name]} />
  )
  return (
    <div className="machining-columns">
      <Group title={t('machining.machine.reference')} help={t('machining.machine.reference.help')}>
        {!can ? <Asking state={state} /> : can.machines.length === 0 ? <p className="machining-text texto-3">{t('machining.machine.none')}</p> : (
          <Radios
            label={t('machining.machine.reference')} value={reference} hace="machining-machine" onChange={(id) => store.set({ machine: can.machines.find((m) => m.id === id)!.machine })}
            options={can.machines.map((m) => ({ id: m.id, name: m.name, help: m.source === '' ? t('machining.machine.noSource') : t('machining.machine.source', { source: m.source.replace(/^https?:\/\//, '') }) }))}
          />
        )}
      </Group>
      {machine && (
        <Group title={t('machining.machine.yours')}>
          <div className="machining-fields">
            <div className="machining-field">
              <label htmlFor={nameId} className="machining-field__label">{t('machining.machine.name')}</label>
              <input id={nameId} className="campo" type="text" maxLength={100} value={machine.name} onChange={(e) => put({ name: e.target.value })} data-hace="machining-machine-name" />
            </div>
            <Select label={t('machining.machine.controller')} value={machine.controller} options={CONTROLLERS.map((c) => [c, can?.controllers.find((x) => x.id === c)?.name ?? c] as const)} onChange={(controller) => put({ controller })} hace="machining-machine-pick" supposed={supposed.controller} />
            <Select label={t('machining.machine.kind')} value={machine.kind} options={MACHINE_KINDS.map((k) => [k, t(`machining.machine.kind.${k}`)] as const)} onChange={(kind) => put({ kind })} hace="machining-machine-pick" />
            <Select label={t('machining.machine.rigidity')} value={machine.rigidity} options={RIGIDITIES.map((r) => [r, t(`machining.machine.rigidity.${r}`)] as const)} onChange={(rigidity) => put({ rigidity })} hace="machining-machine-pick" supposed={supposed.rigidity} />
          </div>
          <div className="machining-field__head"><h4 className="rotulo-gris">{t('machining.machine.travel')}</h4><Supposed what={t('machining.machine.travel')} why={supposed.travel_mm} /></div>
          <div className="machining-fields">
            {AXES.map((axis, i) => (
              <NumberBox
                key={axis} label={t('machining.machine.axis', { axis })} value={machine.travel_mm[i]!} min={1} max={20000} decimals={1} unit="mm" hace="machining-machine-number"
                onChange={(x) => { if (x !== null) put({ travel_mm: machine.travel_mm.with(i, x) as Vec3 }) }}
              />
            ))}
          </div>
          <h4 className="rotulo-gris">{t('machining.machine.spindle')}</h4>
          <div className="machining-fields">
            {number('rpm_min', t('machining.machine.rpmMin'), 'rpm', 0, machine.rpm_max)}
            {number('rpm_max', t('machining.machine.rpmMax'), 'rpm', Math.max(1, machine.rpm_min), 200000)}
            {number('spindle_w', t('machining.machine.power'), 'W', 0, 100000, t('machining.machine.power.help'))}
            {number('spinup_s', t('machining.machine.spinup'), 's', 1, 60)}
          </div>
          <h4 className="rotulo-gris">{t('machining.machine.feeds')}</h4>
          <div className="machining-fields">
            {number('feed_max_mm_min', t('machining.machine.feedMax'), 'mm/min', 1, 100000)}
            {number('plunge_max_mm_min', t('machining.machine.plungeMax'), 'mm/min', 1, 100000)}
            {number('rapid_mm_min', t('machining.machine.rapid'), 'mm/min', 1, 200000)}
          </div>
          <h4 className="rotulo-gris">{t('machining.machine.has')}</h4>
          <div className="machining-checks">
            <Check label={t('machining.machine.atc')} value={machine.atc} onChange={(atc) => put({ atc })} hace="machining-machine-has" supposed={supposed.atc} />
            <Check label={t('machining.machine.homing')} value={machine.homing} onChange={(homing) => put({ homing })} hace="machining-machine-has" supposed={supposed.homing} />
            <Check label={t('machining.machine.probe')} value={machine.probe} onChange={(probe) => put({ probe })} hace="machining-machine-has" supposed={supposed.probe} />
            <Check label={t('machining.machine.rigidTapping')} value={machine.rigid_tapping} onChange={(rigid_tapping) => put({ rigid_tapping })} hace="machining-machine-has" supposed={supposed.rigid_tapping} />
          </div>
          <div className="machining-field__head"><h4 className="rotulo-gris">{t('machining.machine.coolant')}</h4><Supposed what={t('machining.machine.coolant')} why={supposed.coolant} /></div>
          <div className="machining-checks">
            {MACHINE_COOLANTS.map((c) => (
              <Check key={c} label={t(`machining.machine.coolant.${c}`)} value={machine.coolant.includes(c)} onChange={(on) => put({ coolant: MACHINE_COOLANTS.filter((x) => (x === c ? on : machine.coolant.includes(x))) })} hace="machining-machine-has" />
            ))}
          </div>
          <h4 className="rotulo-gris">{t('machining.cost')}</h4>
          <div className="machining-fields"><CostBox name="machine_eur_h" unit="€/h" store={store} state={state} /></div>
        </Group>
      )}
    </div>
  )
}

/** With a plan open, the machine and the tools are those it was made with: it is said, with the way back to the person's own. */
export function Borrowed({ store, state }: { store: Machining; state: MachiningState }): ReactElement | null {
  if (!state.borrowed) return null
  return (
    <div className="machining-ask" role="status" data-machining-borrowed>
      <span>{t('machining.borrowed')}</span>
      <button type="button" className="boton boton--contorno boton--peq" onClick={() => store.useMine()} data-hace="machining-use-mine">{t('machining.borrowed.back')}</button>
    </div>
  )
}

/** What the person pays, to work out what the part costs. */
export function CostBox({ name, unit, store, state }: { name: 'machine_eur_h' | 'material_eur_kg'; unit: string; store: Machining; state: MachiningState }): ReactElement {
  const { cost } = state.draft
  return (
    <NumberBox
      optional label={t(name === 'machine_eur_h' ? 'machining.cost.machine' : 'machining.cost.material')} value={cost[name] ?? null} min={0} max={10000} decimals={2} unit={unit} hace="machining-cost-number"
      onChange={(x) => {
        const { [name]: _, ...rest } = cost
        store.set({ cost: x === null ? rest : { ...rest, [name]: x } })
      }}
    />
  )
}
