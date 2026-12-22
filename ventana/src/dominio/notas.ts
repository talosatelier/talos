// Las notas que se apuntan mientras se mira el 3D: qué guarda cada una, cómo se lee lo guardado y cómo se le cuentan al
// agente. Sin efectos: solo valores.

import { t } from '../idioma/idioma.ts'

export const MAX_NOTAS = 50
export const MAX_NOTA = 2000

/** Lo que había en pantalla al empezar a escribir la nota. Con sus ids: el agente los busca en el proyecto. */
export interface Mirando {
  conjunto: string | null
  elegido: { tipo: 'pieza' | 'componente' | 'tornillo'; id: string } | null
  simulacion: { id: string; titulo: string } | null
}

export interface Nota {
  id: string
  texto: string
  mirando: Mirando
}

/** Sin los caracteres de control que se cuelan al pegar: el lanzador no los admite. Con saltos y tabuladores. */
export const notaLimpia = (s: string): string => s.replace(/\r\n?/g, '\n').replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '').slice(0, MAX_NOTA)

export const NADA: Mirando = { conjunto: null, elegido: null, simulacion: null }

const QUE = { pieza: 'notas.que.pieza', componente: 'notas.que.componente', tornillo: 'notas.que.tornillo' } as const
const texto = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v.slice(0, 300) : null)

function leerMirando(v: unknown): Mirando {
  const m = (v !== null && typeof v === 'object' ? v : {}) as Record<string, { tipo?: unknown; id?: unknown; titulo?: unknown } | null | undefined>
  const tipo = m.elegido?.tipo
  const id = texto(m.elegido?.id)
  const sim = texto(m.simulacion?.id)
  return {
    conjunto: texto(m.conjunto),
    elegido: id !== null && (tipo === 'pieza' || tipo === 'componente' || tipo === 'tornillo') ? { tipo, id } : null,
    simulacion: sim === null ? null : { id: sim, titulo: texto(m.simulacion?.titulo) ?? sim },
  }
}

/** Lo guardado, o null si no se entiende (no es una lista de notas): quien llama no lo pisa. */
export function leerNotas(guardado: string | null): Nota[] | null {
  if (guardado === null) return []
  let l: unknown
  try {
    l = JSON.parse(guardado)
  } catch {
    return null
  }
  if (!Array.isArray(l)) return null
  const notas: Nota[] = []
  for (const x of l as { id?: unknown; texto?: unknown; mirando?: unknown }[]) {
    if (typeof x?.id !== 'string' || typeof x.texto !== 'string') return null
    if (x.texto.trim() !== '' && !notas.some((n) => n.id === x.id)) notas.push({ id: x.id, texto: x.texto, mirando: leerMirando(x.mirando) })
  }
  return notas
}

/** Qué se estaba mirando, en corto (para su etiqueta): lo más concreto. */
export function enCorto(m: Mirando): string {
  return [m.elegido?.id ?? (m.simulacion ? null : m.conjunto), m.simulacion?.titulo].filter((x) => x != null).join(' · ')
}

/** Lo mismo, entero, para el agente: con sus nombres de verdad y sin decir lo que no se sabe. */
export function entero(m: Mirando): string {
  const que = [
    m.elegido && t(QUE[m.elegido.tipo], { id: m.elegido.id }),
    m.conjunto && t('notas.que.conjunto', { id: m.conjunto }),
    m.simulacion && t('notas.que.simulacion', { titulo: m.simulacion.titulo, id: m.simulacion.titulo === m.simulacion.id ? '' : ` (${m.simulacion.id})` }),
  ].filter((x) => x !== null && x !== '')
  return que.length === 0 ? t('notas.sinNadaAbierto') : t('notas.mirando', { que: que.join(', ') })
}

/** Todas en un mensaje, numeradas y cada una con lo que se miraba. Lo que el agente tenga entre manos va antes. */
export function textoDeNotas(notas: readonly Nota[]): string {
  return `${t('notas.cabeza', { n: notas.length })} ${t('notas.acabaAntes')}\n\n${notas.map((n, i) => `${i + 1}. ${entero(n.mirando)}:\n${n.texto.trim()}`).join('\n\n')}`
}

export const cuantasNotas = (n: number): string => t('notas.cuantas', { n })
