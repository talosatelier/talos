// What the page has to say above the design, one line each and what matters most first: what is being done, what has gone wrong with what was
// just asked for, and what is no longer as it was.

import { t } from '../idioma/idioma.ts'
import type { DesignRef } from './bridge.ts'
import { say } from './names.ts'
import { changed, sameDesign, unsure, type ElectronicsState } from './store.ts'

export interface Notice {
  mark: 'running' | 'failure' | 'not-here' | 'cannot' | 'unsure' | 'gone' | 'changed' | 'mechanics'
  text: string
  /** It is a trouble: it is read out at once. */
  alert?: boolean
  /** What can be done about it. */
  act?: 'stop' | 'again' | 'reopen'
  /** It is taken away by whoever has read it. */
  close?: 'failure' | 'notHere'
}
/** Those in sight without asking. */
export const IN_SIGHT = 2

const PHASES = ['reading', 'mechanics', 'checking', 'saving'] as const

/** The program goes over the connections all the same; if the page is not going to say anything of it, it does not say that it is done either. */
const phaseOf = (phase: string, rules: boolean) => phase === 'checking' && !rules ? 'electronics.phase.drawing' as const : `electronics.phase.${PHASES.find((p) => p === phase) ?? 'start'}` as const

/** `note`: what is missing of the parts seen through (mechanics.ts), if they are in sight. */
export function noticesOf(s: ElectronicsState, note: string | null): Notice[] {
  const { running, failure, notHere, cannot, design, list, listTrouble, can } = s
  const nameOf = (d: DesignRef): string => {
    const known = d.source === 'example' ? can?.examples.find((e) => e.id === d.id)?.name : list?.designs.find((e) => e.id === d.id)?.name
    return known ? say(known) : d.id
  }
  const all: Notice[] = []
  if (running) all.push({ mark: 'running', text: t('electronics.opening', { name: nameOf(running.design), phase: t(phaseOf(running.phase, s.rules)) }), act: 'stop' })
  else if (failure) all.push({ mark: 'failure', text: t('electronics.failed', { name: nameOf(failure.design), why: failure.text }), alert: true, close: 'failure' })
  const seen = design !== null && !s.choosing
  if (seen && notHere) all.push({ mark: 'not-here', text: t(notHere.why === 'absent' ? 'electronics.notHere.absent' : 'electronics.notHere.elsewhere', { id: notHere.id, assembly: notHere.assembly }), close: 'notHere' })
  if (cannot !== null) all.push({ mark: 'cannot', text: t('electronics.cannot', { why: cannot }), alert: true, act: 'again' })
  if (seen && !running) {
    if (unsure(s)) all.push({ mark: 'unsure', text: listTrouble === null ? t('electronics.unsure') : t('electronics.unsure.why', { why: listTrouble }), act: 'reopen' })
    else if (changed(s) === true) {
      if (list!.designs.some((d) => sameDesign({ source: 'project', id: d.id }, design.ref))) all.push({ mark: 'changed', text: t('electronics.changed'), act: 'reopen' })
      else all.push({ mark: 'gone', text: t('electronics.gone') })
    }
  }
  if (seen && note !== null) all.push({ mark: 'mechanics', text: note })
  return all
}
