import type { Design, Finding, Opened, Part } from '../src/electronics/types.ts'
import type { WhatCan } from '../src/electronics/bridge.ts'

export const FINDINGS: Finding[]
export function partOf(id: string): Part
export function modelOf(id: string): Buffer | null
export function designOf(changes?: Partial<Design>): Design
export function openedOf(changes?: Partial<Design>, check?: Partial<Opened['check']>, own?: Record<string, Part>): Opened
export function stretchesOf(changes?: Partial<Design>): Design
export function twoPorts(): Part
export function twoBusesOf(changes?: Partial<Design>): Design
export function whatCan(rules?: number): WhatCan
export function shellStl(): Buffer
export function filesOf(opened?: Opened): Map<string, Buffer>
