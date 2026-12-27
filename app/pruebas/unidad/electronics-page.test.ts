// What «Electronics» puts on screen, as React writes it, without a browser: the card with where each figure comes from, and the notices.
// What needs a browser (the keyboard, the layout) is in pruebas/navegador/electronics.spec.ts.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test, { after, before } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createElement, type ComponentType } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer, type ViteDevServer } from 'vite'
import { index } from '../../src/electronics/related.ts'
import { noticesOf } from '../../src/electronics/notices.ts'
import { Electronics, SECTIONS, type ElectronicsState } from '../../src/electronics/store.ts'
import type { Opened, Part } from '../../src/electronics/types.ts'
import { designOf, openedOf, partOf } from '../electronics-design.mjs'

const folder = mkdtempSync(join(tmpdir(), 'talos-page-'))
let vite: ViteDevServer
let Page: ComponentType<Record<string, unknown>>
before(async () => {
  vite = await createServer({
    root: fileURLToPath(new URL('../..', import.meta.url)), configFile: false, appType: 'custom', cacheDir: folder, logLevel: 'error',
    server: { middlewareMode: true, hmr: false, watch: null, ws: false }, optimizeDeps: { noDiscovery: true, include: [] },
  })
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  ponerIdioma('es')
  Page = ((await vite.ssrLoadModule('/src/electronics/ElectronicsPage.tsx')) as { ElectronicsPage: typeof Page }).ElectronicsPage
})
after(async () => {
  await vite.close()
  rmSync(folder, { recursive: true, force: true })
})

const LIST = { designs: [], misnamed: [], more: 0, project: true, trouble: null }
/** `rules`: said in each test, and not that of the app, which may be either. */
const stateOf = (o: Opened, x: Partial<ElectronicsState> = {}, rules = true): ElectronicsState => ({
  ...new Electronics({} as never, null, rules).state, open: true, list: LIST, compared: true, design: { ref: { source: 'example', id: 'leg' }, turn: 1, sha256: null, index: index(o, rules) }, ...x,
})
function page(state: ElectronicsState): string {
  const store = new Electronics({} as never, null, state.rules)
  store.state = state
  return renderToStaticMarkup(createElement(Page, { store, state, assembly: null, loading: false }))
}
const text = (s: string): string => s.replace(/<svg.*?<\/svg>/gs, '').replace(/<[^>]+>/g, '|').replace(/\s*\|[\s|]*/g, ' | ')
/** What is in sight: without what is folded, which is in the page and hidden. */
function seen(s: string): string {
  let [out, depth, hidden] = ['', 0, 0]
  for (const [piece] of s.replace(/<svg.*?<\/svg>/gs, '').matchAll(/<[^>]+>|[^<]+/g)) {
    if (piece.startsWith('</')) { if (hidden === 0) out += piece; if (depth === hidden) hidden = 0; depth--; continue }
    const opens = /^<[a-z]/.test(piece) && !/\/>$/.test(piece) && !/^<(input|br|hr|img)\b/.test(piece)
    if (opens) depth++
    if (opens && hidden === 0 && / hidden=""/.test(piece)) hidden = depth
    if (hidden === 0) out += piece
  }
  return out
}
/** Every section of the column open, and every finding: to look at what is in them. */
const ALL_OPEN: Partial<ElectronicsState> = { unfolded: { sections: new Set(SECTIONS), findings: new Set(Array.from({ length: 20 }, (_, i) => i)) } }
const column = (s: string): string => s.slice(s.indexOf('<aside'), s.indexOf('</aside>'))
/** Each section of the column, in its order: its name, whether it is open and what its title says. The card is «card». */
const sectionsOf = (s: string) => column(s).split('<section').slice(1).map((one) => ({
  name: /^[^>]* data-section="([^"]+)"/.exec(one)?.[1] ?? 'card', open: /^[^>]* data-section=.*?<h2[^>]*><button[^>]*aria-expanded="true"/s.test(one), title: text(/^[^>]* data-section=.*?<h2[^>]*>(.*?)<\/h2>/s.exec(one)?.[1] ?? '').trim(),
}))
/** The row of the card of that name: its value, and what goes under it at the whole width. */
function row(s: string, name: string): string {
  const [, value, under] = new RegExp(`<dt>${name}</dt><dd>(.*?)</dd>(?:<dd class="electronics-under">(.*?)</dd>)?`, 's').exec(s) ?? []
  return value === undefined ? 'no row' : text(value + (under === undefined ? '' : `<br>${under}`))
}

const SOURCES = [
  { id: 'sheet', title: 'Datasheet', url: 'https://maker.example/sheet', read: '2026-12-25', revision: 'Rev. 2', kind: 'maker' as const },
  { id: 'shop', title: 'Shop', url: 'https://shop.example', read: '2026-12-25', kind: 'other' as const },
  { id: 'old', title: 'Drawing', url: 'https://maker.example/old', read: '2026-12-25' },
]
const battery = (): Part => {
  const p = partOf('tattu-funfly-6s-1300')
  return {
    ...p, sources: SOURCES, pins: p.pins.map((q) => ({ ...q, max_v: 51, origin: q.id === 'XT60.1' ? 'source' as const : 'not_read' as const, source: q.id === 'XT60.1' ? 'shop' : undefined })) as Part['pins'],
    electrical: {
      ...p.electrical, max_a: { value: 130, origin: 'source', source: 'shop', at: 'p. 1' }, supply_max_v: { value: 25.2, origin: 'source', source: 'sheet', at: 'p. 3, table 1' },
      supply_min_v: { value: 18, origin: 'source', source: 'old' }, typical_a: { value: 9, origin: 'assumed' }, supply_abs_max_v: { value: null, origin: 'not_published' },
    },
  }
}
const own = () => openedOf({}, {}, { 'tattu-funfly-6s-1300': battery() })

test('in the row of each figure: its document, what its citation lacks, and that it is not of the maker', () => {
  const s = page(stateOf(own(), { selection: { kind: 'component', id: 'battery' } }))
  assert.equal(row(s, 'Alimentación, hasta'), ' | 25,2 V | con fuente | Datasheet · Rev. 2 · p. 3, table 1 | ')
  assert.equal(row(s, 'Corriente máxima'), ' | 130 A | con fuente | no es del fabricante | Shop · p. 1 | falta: revisión | ')
  assert.equal(row(s, 'Alimentación, desde'), ' | 18 V | con fuente | Drawing | falta: de quién es, revisión, página | ')
  assert.equal(row(s, 'Corriente normal'), ' | 9 A | supuesto | ')
  assert.equal(row(s, 'Se estropea por encima de'), ' | no publicado | ')
})

test('the termination a part has is a figure of it, with its citation; what the design sets is not of any document', () => {
  type E = Part['electrical']
  const of = (has: E['can_termination'], from?: E['can_termination_from']) => {
    const p = partOf('mjcanfd-usb-1x')
    const { can_termination_from: _, ...electrical } = p.electrical
    const changed = { ...p, sources: SOURCES, electrical: { ...electrical, can_termination: has, ...(from ? { can_termination_from: from } : {}) } }
    return page(stateOf(openedOf({}, {}, { [p.id]: changed }), { selection: { kind: 'component', id: 'can' } }))
  }
  const said = (...x: Parameters<typeof of>) => row(of(...x), 'Terminación CAN')
  const none = ' | no se dice de qué documento sale | '
  assert.deepEqual([said('fixed'), said('none'), said('selectable'), said(null)], [`120 Ω, fija${none}`, `no tiene${none}`, `120 Ω, encendida${none}`, 'la pieza no lo dice'])
  assert.equal(said('fixed', { origin: 'source', source: 'sheet', at: 'p. 2' }), '120 Ω, fija | con fuente | Datasheet · Rev. 2 · p. 2 | ')
  assert.equal(said('fixed', { origin: 'source', source: 'shop', at: 'p. 2' }), '120 Ω, fija | con fuente | no es del fabricante | Shop · p. 2 | falta: revisión | ')
  assert.equal(said('fixed', { origin: 'assumed', note: 'By eye' }), '120 Ω, fija | supuesto | By eye | ')
  assert.equal(said(null, { origin: 'not_read', note: 'Not opened' }), ' | sin leer | Not opened | ')
  // And in the band, as any other figure.
  assert.match(text(of('fixed', { origin: 'assumed', note: 'By eye' })), /adaptador CAN «[^»]+» \(terminación CAN, 120 Ω, fija[;)]/)
  assert.match(text(of(null, { origin: 'not_read', note: 'Not opened' })), /adaptador CAN «[^»]+» \(terminación CAN, sin leer[;)]/)
  assert.doesNotMatch(text(of('fixed', { origin: 'source', source: 'sheet' })), /terminación CAN,/)
})

test('whether a battery cuts by itself is on its card with its document, and that nobody says it too', () => {
  type E = Part['electrical']
  const of = (more: Pick<E, 'cuts_itself' | 'cuts_itself_from'>, kind: Part['kind'] = 'battery') => {
    const p = partOf('tattu-funfly-6s-1300')
    const { cuts_itself: _, cuts_itself_from: __, ...electrical } = p.electrical
    return page(stateOf(openedOf({}, {}, { [p.id]: { ...p, kind, sources: [...p.sources, ...SOURCES], electrical: { ...electrical, ...more } } }), { selection: { kind: 'component', id: 'battery' } }))
  }
  const said = (...x: Parameters<typeof of>) => row(of(...x), 'Corta por su cuenta en un cortocircuito')
  assert.equal(said({ cuts_itself: true, cuts_itself_from: { origin: 'source', source: 'sheet', at: 'p. 2' } }), 'sí | con fuente | Datasheet · Rev. 2 · p. 2 | ')
  assert.equal(said({ cuts_itself: false }), 'no | no se dice de qué documento sale | ')
  assert.equal(said({ cuts_itself_from: { origin: 'not_published', note: 'Nobody says it' } }), ' | no publicado | Nobody says it | ')
  assert.deepEqual([said({}), said({}, 'charger')], ['la pieza no lo dice', 'la pieza no lo dice'])
  assert.doesNotMatch(of({}, 'regulator'), /Corta por su cuenta en un cortocircuito/)
  assert.match(text(of({ cuts_itself: true, cuts_itself_from: { origin: 'assumed', note: 'By eye' } })), /batería «[^»]+» \((?:[^)]*; )?corta por su cuenta en un cortocircuito, sí[;)]/)
})

test('a pin of a contact that chooses says with which one it is joined in each position', () => {
  const o = openedOf()
  const [id, p] = Object.entries(o.parts).find(([, q]) => q.pins.length > 2)!
  const [a, b, c] = p.pins.map((q) => q.id) as [string, string, string]
  const links: Part['links'] = [{ id: 'l1', function: 'power', level_v: null, pins: [a, b], position: 'rest' }, { id: 'l2', function: 'power', level_v: null, pins: [a, c], position: '2' }]
  const at = o.design.components.find((x) => x.part === id)!.id
  const of = (pin: string, its = links) => page(stateOf(openedOf({}, {}, { [id]: { ...p, kind: 'switch', links: its } }), { selection: { kind: 'pin', id: `${at}:${pin}` } }))
  assert.equal(row(of(a), 'Unida según la posición'), `en reposo, con ${b}; en «2», con ${c}`)
  assert.equal(row(of(c), 'Unida según la posición'), `en «2», con ${a}`)
  assert.doesNotMatch(of(a, links.map(({ position: _, ...l }) => l)), /Unida según la posición/)
})

test('the figures of the text of a part say where they come from, or that nobody says it', () => {
  const of = (summary: string, from?: Part['summary_from'], look = (s: string) => s) => {
    const { summary_from: _, conditions: __, ...plain } = battery()
    const p = { ...plain, summary: { en: summary, es: summary }, ...(from ? { summary_from: from } : {}) }
    return text(look(page(stateOf(openedOf({}, {}, { [p.id]: p }), { selection: { kind: 'component', id: 'battery' } })))).split('| Modelo |')[0]!.split(summary)[1]
  }
  assert.equal(of('Hasta 250 W y 20 A.'), ' | Las cifras de este texto van sin cita. ')
  assert.equal(of('Habla por I2C, y es un D36V.')!.trim(), '')
  // Its documents are one button away; that one is not of the maker, and what its citation lacks, in sight.
  assert.equal(of('Hasta 250 W.', [{ source: 'sheet', at: 'p. 4' }, { source: 'shop' }]), ' | De dónde sale | Datasheet · Rev. 2 · p. 4 | no es del fabricante | Shop | falta: revisión, página ')
  assert.equal(of('Hasta 250 W.', [{ source: 'sheet', at: 'p. 4' }, { source: 'shop' }], seen), ' | De dónde sale | no es del fabricante | falta: revisión, página ')
})

test('a pin, by the same measure; a figure of one that nobody has read does not look like a published one', () => {
  const of = (id: string) => page(stateOf(own(), { selection: { kind: 'pin', id: `battery:${id}` } }))
  assert.equal(row(of('XT60.1'), 'De dónde sale'), ' | con fuente | no es del fabricante | Shop | falta: revisión, página | ')
  assert.equal(row(of('XT60.1'), 'Aguanta hasta'), '51 V')
  assert.equal(row(of('XT60.2'), 'Aguanta hasta'), '51 V | sin leer | ')
})

test('the band names the board with pins that nobody has read or that are not of its maker', () => {
  const s = page(stateOf(own()))
  assert.match(text(s), /batería «FunFly 6S 1300 mAh» \(.*1 pin sin leer; 1 pin de una fuente que no es del fabricante\)/)
})

test('however much there is to say, two lines are in sight and the rest are one button away', () => {
  const far = openedOf(designOf({ assembly: 'robot' }))
  const all: Partial<ElectronicsState> = {
    failure: { do: 'open', design: { source: 'project', id: 'other' }, text: 'Está roto.', code: null }, cannot: 'no contesta.', notHere: { assembly: 'robot', id: 'camera', why: 'absent' }, list: null, listTrouble: 'Sin permiso.',
  }
  const state = stateOf(far, all)
  state.design = { ...state.design!, ref: { source: 'project', id: 'mine' }, sha256: 'a'.repeat(64) }
  assert.deepEqual(noticesOf(state, 'Falta una pieza.').map((n) => n.mark), ['failure', 'not-here', 'cannot', 'unsure', 'mechanics'])
  assert.match(noticesOf(state, null).find((n) => n.mark === 'unsure')!.text, /desde que lo abriste\. Sin permiso\.$/, 'why the list cannot be read')
  const s = page(state)
  assert.deepEqual([...s.matchAll(/data-bar="([^"]+)"/g)].map((m) => m[1]), ['failure', 'not-here'])
  assert.match(text(s), /\| 3 notas más \|/)
  // Nothing to fold, nothing to press.
  assert.doesNotMatch(page(stateOf(openedOf())), /electronics-notices|data-bar/)
  // With the designs on screen, what is of the one that is open is not said.
  assert.deepEqual(noticesOf({ ...state, choosing: true }, null).map((n) => n.mark), ['failure', 'cannot'])
})

test('what the program writes between backticks is seen as code, in every place where a text of it is, and in no name that is read out', () => {
  const tick = (what: string) => ({ en: `See \`${what}\` here`, es: `Mira \`${what}\` aquí` })
  const p = battery()
  const own = { ...p, summary: tick('in.summary'), summary_from: [{ source: 'sheet', at: 'p. 4' }], conditions: [{ text: tick('in.condition'), source: 'sheet', at: 'p. 5: «see `in.cite`»' }], drawn: { ...p.drawn, note: tick('in.drawn') },
    electrical: { ...p.electrical, max_a: { value: 130, origin: 'source' as const, source: 'sheet', at: 'p. 1', note: 'See `in.note`', condition: tick('in.figure') } } }
  const o = openedOf({ description: tick('in.description'), name: tick('in.name') }, { findings: [{ code: 'x', level: 'warning', text: tick('in.finding'), at: [] }], not_checked: [tick('in.list')] }, { [p.id]: own })
  const s = page(stateOf(o, { selection: { kind: 'component', id: 'battery' }, failure: { do: 'open', design: { source: 'project', id: 'other' }, text: 'Falta `in.failure`.', code: null } }))
  for (const what of ['summary', 'condition', 'cite', 'drawn', 'note', 'figure', 'description', 'finding', 'list', 'failure']) assert.ok(s.includes(`<code class="mono">in.${what}</code>`), what)
  assert.match(s, /title="Mira in\.name aquí"/)
  assert.doesNotMatch(s, /`/)
  // And one without its pair, as it was written.
  assert.match(page(stateOf(openedOf({}, { not_checked: [{ en: 'x', es: 'Un `suelto' }] }))), /Un `suelto/)
})

test('what takes many words is not cut in the middle of what is code', () => {
  const long = `${'a'.repeat(410)} \`servo.max_voltage\` ${'b'.repeat(200)}`
  const s = page(stateOf(openedOf({}, { not_checked: [{ en: long, es: long }] }), ALL_OPEN))
  assert.match(seen(s), /a{410}… /)
  assert.doesNotMatch(s, /`|servo\.max/)
})

/** The card of a part of the example, as it comes or with other warnings. */
const cardOf = (id: string, part: string, conditions?: Part['conditions']) => {
  const p = partOf(part)
  const s = page(stateOf(openedOf({}, {}, { [part]: { ...p, ...(conditions ? { conditions } : {}) } }), { selection: { kind: 'component', id } }))
  return s.slice(s.indexOf('data-card='), s.indexOf('</section>', s.indexOf('data-card=')))
}
const itemsOf = (s: string) => [.../<ul[^>]* data-conditions="true".*?<\/ul>/s.exec(s)![0].matchAll(/<li.*?<\/li>/gs)].map((m) => m[0])

test('the card of a part begins with what is looked for: its three first warnings, and then its figures; the rest and the citations, one button away', () => {
  const s = cardOf('knee', 'moteus-c1')
  const p = partOf('moteus-c1')
  assert.equal(p.conditions!.length, 8)
  assert.equal(itemsOf(s).length, 8)
  const inSight = itemsOf(seen(s))
  assert.deepEqual(inSight.map((li) => /^ \| (.*?) \|/.exec(text(li))?.[1]), p.conditions!.slice(0, 3).map((c) => c.text.es))
  for (const li of inSight) assert.match(text(li), /\| De dónde sale \|/)
  assert.match(text(seen(s)), /\| Ver los otros 5 \| Modelo \|/)
  // No citation of theirs is in sight, and all of them are there. Those of the figures are always seen.
  const before = (x: string) => x.slice(0, x.indexOf('<dl'))
  assert.doesNotMatch(before(seen(s)), /data-cited/)
  assert.equal([...before(s).matchAll(/data-cited=/g)].length, 8 + p.summary_from!.length)
  assert.match(row(seen(s), 'Alimentación, hasta'), /\| moteus, /)
  // Each button says whether it is open, what it opens and what it is about, and all of that is on the page.
  const ids = new Set([...s.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]))
  const buttons = [...s.matchAll(/<button[^>]*data-hace="electronics-(?:cite|conditions)"[^>]*>/g)].map((m) => m[0])
  assert.equal(buttons.length, 10)
  for (const b of buttons) {
    assert.match(b, /aria-expanded="false"/)
    for (const id of [...b.matchAll(/ aria-(?:controls|describedby)="([^"]+)"/g)].flatMap((m) => m[1]!.split(' '))) assert.ok(ids.has(id), b)
  }
})

test('what is a warning about a datum is never behind a button: that it is assumed, that it is not of the maker, what its citation lacks', () => {
  const said = (n: number) => ({ en: `Do ${n}`, es: `Haz ${n}` })
  const doubts: Part['conditions'] = [{ text: said(1) }, { text: said(2), source: 'shop' }, { text: said(3), source: 'gone' }, { text: said(4), source: 'sheet', at: 'p. 1' }]
  const p = { ...battery(), conditions: doubts }
  const of = (conditions: Part['conditions']) => { const s = page(stateOf(openedOf({}, {}, { [p.id]: { ...p, conditions } }), { selection: { kind: 'component', id: 'battery' } })); return [itemsOf(seen(s)).map((li) => text(li).trim()), text(seen(s))] as const }
  const [items, all] = of(doubts)
  assert.deepEqual(items, ['| Haz 1 | supuesto |', '| Haz 2 | De dónde sale | no es del fabricante | falta: revisión, página |', '| Haz 3 | no se dice de qué documento sale |'])
  assert.match(all, /\| Ver el otro \|/)
  // Of the ones that are folded, how many have it is told by the button.
  assert.match(of([...doubts].reverse())[1], /\| Ver el otro, con su dato en duda \|/)
  assert.match(of([...doubts, ...doubts])[1], /\| Ver los otros 5, 3 con su dato en duda \|/)
  assert.doesNotMatch(of(doubts.slice(0, 3))[1], /Ver el otro|Ver los otros/)
})

test('what has to be so for a figure to hold is in sight, under it', () => {
  const p = battery()
  const s = page(stateOf(openedOf({}, {}, { [p.id]: { ...p, electrical: { ...p.electrical, max_a: { value: 130, origin: 'source', source: 'sheet', at: 'p. 1', condition: { en: 'At 20 °C', es: 'A 20 °C' } } } } }), { selection: { kind: 'component', id: 'battery' } }))
  assert.equal(row(seen(s), 'Corriente máxima'), ' | 130 A | con fuente | Datasheet · Rev. 2 · p. 1 | A 20 °C | ')
})

const COUNTS = /data-hace="electronics-to-findings">(.*?)<\/button>/
test('the band counts apart what has not been checked of this design and what the app does not look at in any; with none of the first, it does not look as if all were right', async () => {
  type F = Opened['check']['findings'][number]
  const said = { en: 'x', es: 'x' }
  const finding = (level: F['level']): F => ({ code: 'x', level, text: said, at: [] })
  const of = (levels: F['level'][], never: number) => COUNTS.exec(page(stateOf(openedOf({}, { findings: levels.map(finding), not_checked: Array(never).fill(said) }))))![1]
  const cases: [F['level'][], number, string, string][] = [
    [['warning', ...Array(6).fill('info')], 18, '1 aviso · 6 cosas sin comprobar · 18 que la app no mira', "1 warning · 6 things not checked · 18 the app doesn't look at"],
    [['error', 'error', 'info'], 1, '2 errores · 1 cosa sin comprobar · 1 que la app no mira', "2 errors · 1 thing not checked · 1 the app doesn't look at"],
    [['warning'], 18, '1 aviso · 18 cosas que la app no mira', "1 warning · 18 things the app doesn't look at"],
    [[], 18, 'Las reglas no encuentran nada · 18 cosas que la app no mira', "The rules find nothing · 18 things the app doesn't look at"],
    [[], 1, 'Las reglas no encuentran nada · 1 cosa que la app no mira', "The rules find nothing · 1 thing the app doesn't look at"],
    [['info'], 0, '1 cosa sin comprobar', '1 thing not checked'],
    [[], 0, 'Las reglas no encuentran nada', 'The rules find nothing'],
  ]
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  try {
    for (const [levels, never, es] of cases) assert.equal(of(levels, never), es)
    ponerIdioma('en')
    for (const [levels, never, , en] of cases) assert.equal(of(levels, never)!.replaceAll('&#x27;', "'"), en)
  } finally {
    ponerIdioma('es')
  }
  // And the list says it is the same for every design.
  assert.match(text(page(stateOf(openedOf()))), /\| Lo que la app no mira en ningún diseño \| 2 \|/)
})

test('with TALOS not set up yet, the first page says that there will be an example; with it, or while it is not known, not a word of that', () => {
  const start = (x: Partial<ElectronicsState>): string => text(page({ ...stateOf(openedOf()), design: null, can: null, cannot: null, ...x }))
  const later = /aquí saldrá también un diseño de ejemplo/
  assert.match(start({ cannot: 'falta el Python de TALOS en este equipo.' }), later)
  assert.doesNotMatch(start({}), later)
  assert.doesNotMatch(start({ can: { examples: [{ id: 'x', name: { en: 'X', es: 'X' }, description: { en: 'X', es: 'X' } }] } as never }), later)
})

test('with the rules fallen, nowhere does it look as if they had found nothing, nor as if there were one error alone', () => {
  const failed = { code: 'rules_failed', level: 'error' as const, text: { en: 'The check itself has failed.', es: 'La propia comprobación ha fallado.' }, at: [] }
  for (const findings of [[failed], []]) {
    const s = page(stateOf(openedOf({}, { findings, checked: [], wires: {} })))
    const [, look, band] = /<button type="button" class="([^"]*)"[^>]* data-hace="electronics-to-findings">(.*?)<\/button>/s.exec(s)!
    assert.equal(band, 'No se ha comprobado nada: la comprobación ha fallado')
    assert.match(look!, /estado--falla/)
    assert.doesNotMatch(s, /no encuentran nada|1 error|0 reglas/)
    assert.match(text(s), /No ha corrido ninguna regla, así que de este diseño no se ha comprobado nada\./)
    if (findings.length > 0) assert.match(s, /La propia comprobación ha fallado\./)
  }
})

test('the rules say they are in testing, in the band that is always in sight and at the top of the findings, whatever they have found', async () => {
  const some = { code: 'x', level: 'error' as const, text: { en: 'x', es: 'x' }, at: [] }
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  const cases: ['es' | 'en', string, RegExp][] = [
    ['es', 'Reglas en pruebas', /pueden callar un peligro o avisar sin motivo.*No sustituyen a un polímetro ni a alguien que sepa de electrónica/],
    ['en', 'Rules in testing', /may miss a danger or warn for no reason.*do not replace a multimeter or someone who knows electronics/],
  ]
  try {
    for (const [language, mark, says] of cases) {
      ponerIdioma(language)
      for (const check of [{ findings: [some] }, { findings: [] }, { findings: [], checked: [], wires: {} }]) {
        const s = seen(page(stateOf(openedOf({}, check), ALL_OPEN)))
        const band = s.slice(s.indexOf('<div class="electronics-paper"'), s.indexOf('<div class="electronics__body"'))
        assert.ok(text(band).includes(`| ${mark} |`), text(band))
        const found = s.slice(s.indexOf('id="electronics-findings"'))
        assert.match(text(found), says)
        assert.ok(found.search(/data-testing-text/) < found.search(/data-finding=|class="parrafo">|data-not-checked/), 'before what they have found')
      }
    }
  } finally {
    ponerIdioma('es')
  }
})

test('what may burn, break or not stop and nobody looks at has a section of its own, after what is found, with its harms one by one', () => {
  const both = (en: string, es: string) => ({ en, es })
  const harm = Array.from({ length: 10 }, (_, i) => ({ ...both(`Long ${i}`, `Largo ${i}`), danger: both(`Harm ${i}`, `Daño ${i}`) }))
  const not_checked = [...harm, both('The noise', 'El ruido')]
  const list = (s: string) => /<section[^>]* data-section="dangers".*?<h2[^>]*>(.*?)<\/h2>.*?<ul[^>]*data-dangers[^>]*>(.*?)<\/ul>/s.exec(s)
  // Whatever they have found, and also with the rules fallen.
  const fell = { code: 'rules_failed', level: 'error' as const, text: both('It fell', 'Se ha caído'), at: [] }
  for (const check of [{ not_checked }, { not_checked, findings: [] }, { not_checked, findings: [], checked: [], wires: {} }, { not_checked, findings: [fell], checked: [], wires: {} }]) {
    const s = seen(page(stateOf(openedOf({}, check), ALL_OPEN)))
    const [, title, its] = list(s)!
    assert.equal(text(title!).trim(), '| No lo mira nadie, y puede quemar, romper o no parar | 10 |')
    assert.doesNotMatch(s, /<details/)
    assert.deepEqual(text(its!).split('|').map((x) => x.trim()).filter(Boolean), harm.map((x) => x.danger.es))
    const at = [/data-testing-text/, /data-finding=|class="parrafo">/, /data-dangers/, /data-not-checked/].map((re) => s.slice(s.indexOf('id="electronics-findings"')).search(re))
    assert.deepEqual([...at].sort((a, b) => a - b), at)
    // Neither is part of what is found: each one is a section, with its title.
    assert.deepEqual(sectionsOf(s).map((x) => x.name).filter((x) => ['findings', 'dangers', 'never'].includes(x)), ['findings', 'dangers', 'never'])
    const titles = [...column(s).matchAll(/<h3[^>]*>([^<]*)/g)].map((m) => m[1]!.trim())
    assert.deepEqual(titles, /data-finding=/.test(s) ? ['checked' in check ? 'No se ha comprobado nada: la comprobación ha fallado' : 'Lo que encuentran las reglas'] : [])
    // The long list is the same as ever, with these too.
    assert.match(text(/data-not-checked[^>]*>(.*?)<\/ul>/s.exec(s)![1]!), /Largo 0.*Largo 9.*El ruido/s)
  }
  const none = page(stateOf(openedOf({}, { not_checked: [both('The noise', 'El ruido')] })))
  assert.doesNotMatch(none, /data-dangers|data-section="dangers"|puede quemar|pueden quemar|electronics-to-dangers/)
})

test('how many of those there are is said in the first line of the band, which is always in sight, with a button that leads to them', async () => {
  const both = (en: string, es: string) => ({ en, es })
  const harm = (n: number) => Array.from({ length: n }, (_, i) => ({ ...both(`Long ${i}`, `Largo ${i}`), danger: both(`Harm ${i}`, `Daño ${i}`) }))
  const fell = { code: 'rules_failed', level: 'error' as const, text: both('It fell', 'Se ha caído'), at: [] }
  const first = (o: Opened, view: 'wiring' | 'schematic') => text(/<div class="electronics-paper"[^>]*><p[^>]*>(.*?)<\/p>/s.exec(seen(page(stateOf(o, { view }))))![1]!)
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  try {
    for (const [language, many, one, none] of [
      ['es', ' | Reglas en pruebas | Hay 11 cosas que pueden quemar, romper o no parar, y que nadie mira. | Verlas | ', ' | Reglas en pruebas | Hay 1 cosa que puede quemar, romper o no parar, y que nadie mira. | Verla | ', ' | Reglas en pruebas | Pueden callar un peligro o avisar sin motivo.'],
      ['en', ' | Rules in testing | Nobody checks 11 things that can burn, break or fail to stop. | See them | ', ' | Rules in testing | Nobody checks 1 thing that can burn, break or fail to stop. | See it | ', ' | Rules in testing | They may miss a danger or warn for no reason.'],
    ] as const) {
      ponerIdioma(language)
      for (const view of ['wiring', 'schematic'] as const) {
        // Whatever they have found, and also with the rules fallen.
        for (const check of [{}, { findings: [] }, { findings: [], checked: [], wires: {} }, { findings: [fell], checked: [], wires: {} }]) {
          const its = (n: number) => first(openedOf({}, { ...check, not_checked: [...harm(n), both('The noise', 'El ruido')] }), view).trimEnd()
          assert.deepEqual([its(11), its(1), its(0)], [many.trimEnd(), one.trimEnd(), none], `${language} ${view}`)
        }
      }
    }
  } finally {
    ponerIdioma('es')
  }
  // Where each button leads: to a section that is there, whose title takes the keyboard. And what is heard of «Verlas» says of what.
  const titleOf = (check: object, button: string): string => {
    const s = page(stateOf(openedOf({}, { not_checked: harm(2), ...check })))
    const its = new RegExp(`<button[^>]*aria-controls="([^"]+)"[^>]*data-hace="${button}"`).exec(s)![1]!
    return text(new RegExp(`<section[^>]* id="${its}"[^>]*><div class="seccion__cabecera"><h2[^>]*><button[^>]* id="${its}-title"[^>]*>(.*?)</button>`, 's').exec(s)![1]!).split('|').map((x) => x.trim()).filter(Boolean)[0]!
  }
  for (const check of [{}, { findings: [] }, { findings: [fell], checked: [], wires: {} }]) {
    assert.equal(titleOf(check, 'electronics-to-dangers'), 'No lo mira nadie, y puede quemar, romper o no parar')
    assert.equal(titleOf(check, 'electronics-to-findings'), 'Avisos')
  }
  const s = page(stateOf(openedOf({}, { not_checked: harm(2) })))
  const about = /<button[^>]*aria-describedby="([^"]+)"[^>]*data-hace="electronics-to-dangers"/.exec(s)![1]!
  assert.equal(new RegExp(`<span id="${about}">([^<]*)</span>`).exec(s)![1], 'Hay 2 cosas que pueden quemar, romper o no parar, y que nadie mira.')
  assert.match(s, /<ul[^>]*aria-labelledby="electronics-dangers-title"[^>]*data-dangers/)
})

test('on opening a design, of the column only the layers and how it looks are open; the rest is its title, with how many there are', () => {
  const is = (x: Partial<ElectronicsState> = {}, rules = true) => sectionsOf(page(stateOf(openedOf(), x, rules)))
  assert.deepEqual(is().map((x) => [x.name, x.open, x.title]), [
    ['layers', true, '| Capas |'], ['look', true, '| Cómo se ve |'], ['card', false, ''], ['findings', false, '| Avisos | 3 | 1 error | 1 aviso |'], ['dangers', false, '| No lo mira nadie, y puede quemar, romper o no parar | 1 |'],
    ['never', false, '| Lo que la app no mira en ningún diseño | 2 |'], ['boards', false, '| Placas y componentes | 12 |'], ['about', false, '| Este diseño |'],
  ])
  const s = column(seen(page(stateOf(openedOf()))))
  assert.match(s, /data-hace="electronics-layer".*data-hace="electronics-ghost"/s)
  assert.doesNotMatch(s, /data-testing-text|data-finding=|data-dangers|data-not-checked|data-component=|data-description/)
  // In 3D the layers and how it looks go before the card, also with something chosen; in the schematic, the card goes first.
  const pin = { selection: { kind: 'pin' as const, id: 'knee:CAN1.1' } }
  const after = ['findings', 'dangers', 'never', 'boards', 'about']
  for (const x of [{}, pin]) {
    assert.deepEqual(is(x).map((y) => y.name), ['layers', 'look', 'card', ...after])
    assert.deepEqual(is({ ...x, view: 'schematic' }).map((y) => y.name), ['card', 'layers', ...after])
  }
  // Without the rules there is none of the three.
  assert.deepEqual(is({}, false).map((x) => x.name), ['layers', 'look', 'card', 'boards', 'about'])
})

test('each section opens and closes alone, and each title says whether it is open and what it opens', () => {
  const state = stateOf(openedOf())
  const store = new Electronics({} as never, null, true)
  store.state = state
  const open = () => sectionsOf(page(store.state)).filter((x) => x.open).map((x) => x.name)
  for (const name of SECTIONS) {
    const before = open()
    store.fold(name)
    assert.deepEqual(new Set(open()), new Set(before.includes(name) ? before.filter((x) => x !== name) : [...before, name]), name)
    store.fold(name)
    assert.deepEqual(open(), before, name)
  }
  const s = page(state)
  assert.equal([...column(s).matchAll(/<button[^>]* id="([^"]+)-title"/g)].length, SECTIONS.length)
  for (const [, id, body] of column(s).matchAll(/<button[^>]* id="([^"]+)-title"[^>]*aria-controls="([^"]+)"/g)) assert.match(s, new RegExp(`<div id="${body}"[^>]*>`), id)
  // «Show all» of the layers is in sight also with them put away, and it is not in their title.
  const hidden = { functions: new Set(['phase' as const]), voltages: new Set<number | null>() }
  const folded = seen(page({ ...state, hidden, unfolded: { sections: new Set(), findings: new Set() } }))
  assert.match(folded, /<\/button><\/h2><button[^>]*data-hace="electronics-show-all"/)
  assert.doesNotMatch(folded, /data-hace="electronics-layer"/)
})

test('with all put away, how many errors and warnings there are, or that the check has failed, is said in the title of the findings, with its mark and its words', () => {
  type F = Opened['check']['findings'][number]
  const finding = (level: F['level'], code = 'x'): F => ({ code, level, text: { en: 'x', es: 'x' }, at: [] })
  const title = (check: object) => { const s = page(stateOf(openedOf({}, check), { unfolded: { sections: new Set(), findings: new Set() } })); return /<button[^>]* id="electronics-findings-title".*?<\/button>/s.exec(s)![0] }
  const marks = (s: string) => [...s.matchAll(/<span class="insignia insignia--(\w+)"><svg.*?<\/svg>(.*?)<\/span>/gs)].map((m) => [m[1], m[2]])
  for (const [levels, says] of [
    [['error'], [['falla', '1 error']]], [['warning'], [['mirar', '1 aviso']]], [['warning', 'error', 'info', 'error', 'warning'], [['falla', '2 errores'], ['mirar', '2 avisos']]], [['info', 'info'], []], [[], []],
  ] as [F['level'][], string[][]][]) {
    const s = title({ findings: levels.map((l) => finding(l)) })
    assert.deepEqual(marks(s), says)
    assert.equal(s.split('class="insignia').length - 1, says.length)
  }
  for (const findings of [[], [finding('error', 'rules_failed')], [finding('error', 'rules_failed'), finding('warning')]]) {
    const s = title({ findings, checked: [], wires: {} })
    assert.deepEqual(marks(s), [['falla', 'No se ha comprobado nada: la comprobación ha fallado']])
  }
})

test('each finding is one line, with its mark and how it begins; open, all that there is of it, and its beginning is not said twice', () => {
  const long = `Empieza así y sigue. ${'Mira `servo.max_voltage` antes de nada. '.repeat(60)}`
  const at = openedOf().design.wires.map((w) => ({ kind: 'wire' as const, id: w.id }))
  const o = openedOf({}, { findings: [{ code: 'not_looked_at', level: 'warning', text: { en: long, es: long }, at }, { code: 'x', level: 'info', text: { en: 'Short', es: 'Corto' }, at: [] }] })
  const rows = (open: number[]) => [...seen(page(stateOf(o, { unfolded: { sections: new Set(['findings'] as const), findings: new Set(open) } }))).matchAll(/<li class="electronics-finding".*?<\/li>/gs)].map((m) => m[0])
  const [closed, short] = rows([])
  assert.match(closed!, /<button[^>]*aria-expanded="false"[^>]*data-hace="electronics-finding"/)
  assert.match(text(closed!), /^ \| Aviso \| Empieza así y sigue\. Mira \| servo\.max_voltage \| /)
  assert.ok(text(closed!).length < 260, 'two thousand letters are not the name of a button')
  assert.doesNotMatch(closed!, /`|electronics-light|electronics-point|electronics-whole-text/)
  assert.equal(text(short!), ' | Para saber | Corto | ')
  const [open, other] = rows([0])
  assert.equal(other, short, 'the other one stays as it was')
  assert.match(open!, /<button[^>]*aria-expanded="true"[^>]*data-hace="electronics-finding"/)
  assert.equal(open!.split('Empieza así').length, 2)
  assert.match(text(open!), new RegExp(`Ver entero \\| Iluminar los ${at.length} \\| .*y ${at.length - 4} más`))
  assert.equal(rows([0, 1]).filter((r) => /aria-expanded="true"/.test(r)).length, 2, 'several may be open')
})

test('a wire is said from one end to the other, with what the file calls it apart: on the button of a finding, in the list of its line, in its card and under the pointer', async () => {
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  const wire = { kind: 'wire', id: 'hip_ph_a' } as const
  const o = openedOf({}, { findings: [{ code: 'x', level: 'warning', text: { en: 'Short', es: 'Corto' }, at: [wire, { kind: 'pin', id: 'hip:X1.1' }, { kind: 'component', id: 'hip' }, { kind: 'net', id: 'hip_a' }] }] })
  const buttons = (s: string, hace: string) => [...s.matchAll(new RegExp(`<button[^>]*data-hace="${hace}"[^>]*>(.*?)</button>`, 'gs'))].map((m) => m[1]!)
  const apart = /<span class="electronics-wire__id mono">hip_ph_a<\/span>/
  try {
    for (const [tongue, from, to, boards, pin, board] of [
      ['es', 'Motor de la cadera · PH.3 A', 'a Placa de la cadera · X1.1 A', 'Motor de la cadera | a Placa de la cadera', 'Placa de la cadera · X1.1 A', 'Placa de la cadera'],
      ['en', 'Hip motor · PH.3 A', 'to Hip board · X1.1 A', 'Hip motor | to Hip board', 'Hip board · X1.1 A', 'Hip board'],
    ] as const) {
      ponerIdioma(tongue)
      const ends = ` | ${from} | ${to} | hip_ph_a | `
      const points = buttons(page(stateOf(o, ALL_OPEN)), 'electronics-point')
      assert.deepEqual(points.map((b) => text(b)), [ends, pin, board, 'HIP_A'])
      assert.match(points[0]!, apart)
      const line = buttons(page(stateOf(o, { selection: { kind: 'net', id: 'hip_a' } })), 'electronics-go').map((b) => text(b))
      assert.equal(line.at(-1), ends)
      // The rows of its card say each end with its pin, and its title does not say them again.
      const card = page(stateOf(o, { selection: wire }))
      const title = /<h2 class="pieza-elegida__titulo">(.*?)<\/h2>/s.exec(card)![1]!
      assert.equal(text(title), ` | ${boards} | hip_ph_a | `)
      assert.match(title, apart)
      assert.match(/data-wiring-under[^>]*>(.*?)<\/p>/s.exec(card)![1]!, apart)
      assert.equal(text(/data-wiring-under[^>]*>(.*?)<\/p>/s.exec(card)![1]!), ends)
    }
  } finally {
    ponerIdioma('es')
  }
})

test('without the rules, the schematic says which pins no wire gets to; with them, it is they who say it', () => {
  const { nets, wires } = designOf()
  const cut = openedOf({ nets, wires: wires.filter((w) => w.id !== 'knee_v') })
  const said = (o: Opened, rules: boolean, focus: string | null = null) => /data-unwired[^>]*>([^<]*)/.exec(page(stateOf(o, { view: 'schematic', focus }, rules)))?.[1] ?? null
  assert.match(said(cut, false)!, /ningún hilo suyo llega a ellas: .* · J1\.1/)
  assert.deepEqual([said(cut, true), said(openedOf(), false), said(cut, false, 'hip')], [null, null, null])
  assert.notEqual(said(cut, false, 'knee'), null)
})

test('without the rules, it is always said that nobody has checked the design, and nothing that they say is anywhere, nor anything that looks like a «right»', async () => {
  const { ponerIdioma } = (await vite.ssrLoadModule('/src/idioma/idioma.ts')) as { ponerIdioma: (i: string) => void }
  const all = openedOf()
  const right = openedOf({ built: true }, { findings: [] })
  const fallen = openedOf({}, { findings: [], checked: [], wires: {} })
  // What only the rules say, in any of their states; and the words of their part of the page.
  const heard = (s: string) => [...s.matchAll(/(?:aria-label|title|placeholder)="([^"]*)"/g)].map((m) => m[1]!).join(' | ')
  const theirs = /data-finding|electronics-findings|electronics-to-findings|data-not-checked|data-dangers|data-testing|estado--(bien|ok|falla)|insignia--(bien|ok|pasa)/
  const words = {
    es: /Avisos|\d+ (errores|error|avisos?)\b|[Rr]eglas?\b|sin comprobar\b(?!<)|no encuentran|que la app no mira|repasa|la comprobación/,
    en: /Findings|\d+ (errors?|warnings?|problems?)\b|\brules?\b|not checked\b|find nothing|the app doesn't look|goes over|the check/i,
  }
  try {
    for (const [tongue, said, whole] of [
      ['es', 'Este diseño no lo ha comprobado nadie', 'TALOS solo lo dibuja: no dice si está bien ni si es peligroso. Antes de conectar la batería, mide con un polímetro y pide que lo mire alguien que sepa de electrónica.'],
      ['en', 'This design has not been checked by anyone', 'TALOS only draws it: it doesn&#x27;t say whether it is right or dangerous. Before you connect the battery, test the wiring with a multimeter and have someone who knows electronics look at the design.'],
    ] as const) {
      ponerIdioma(tongue)
      for (const o of [all, right, fallen]) {
        for (const x of [{}, { view: 'schematic' as const }, { view: 'schematic' as const, focus: 'knee' }, { selection: { kind: 'wire' as const, id: 'bat_plus' } }, { selection: { kind: 'component' as const, id: 'knee' } }, { selection: { kind: 'pin' as const, id: 'knee:CAN1.1' } }, { selection: { kind: 'net' as const, id: 'can_h' } }]) {
          const s = page(stateOf(o, x, false))
          const at = JSON.stringify([tongue, o.check.findings.length, x])
          // The first thing under the head, and not hidden.
          const band = /<div class="electronics-paper"[^>]*><p class="electronics-paper__first electronics-paper__nobody"[^>]*>(.*?)<\/p>/s.exec(seen(s))
          assert.equal(text(band![1]!), ` | ${said} | ${whole}`, at)
          assert.match(s, /aria-describedby="electronics-nobody"/, at)
          assert.doesNotMatch(s, theirs, at)
          for (const f of [...o.check.findings, ...o.check.not_checked]) for (const one of [f, 'text' in f ? f.text : f, 'danger' in f ? f.danger! : f] as { en?: string; es?: string }[]) if (one[tongue]) assert.ok(!s.includes(one[tongue]!), `${at}: ${one[tongue]}`)
          // Neither to who sees it nor to who hears it. Without that phrase itself, nor what each datum says of its origin.
          assert.doesNotMatch(`${text(s)} | ${heard(s)}`.replaceAll(said, '').replace(/Supuesto, sin comprobar|Assumed, not checked/g, ''), words[tongue], at)
        }
      }
      // What is measured on the drawing of a wire stays, and as a figure alone.
      const wire = page(stateOf(all, { selection: { kind: 'wire', id: 'bat_plus' } }, false))
      assert.equal(row(wire, tongue === 'es' ? 'Curva más cerrada' : 'Tightest bend'), tongue === 'es' ? '21,4 mm' : '21.4 mm')
      // Of what the design sets, it does not say what TALOS uses: it uses none of it.
      const odd = openedOf({ components: designOf().components.map((c) => (c.id === 'knee' ? { ...c, settings: { ...c.settings, foo: 3 } } : c)) })
      const knee = (rules: boolean) => page(stateOf(odd, { selection: { kind: 'component', id: 'knee' } }, rules))
      assert.match(knee(true), /TALOS (no lo usa|doesn&#x27;t use it)/)
      assert.match(knee(false), /foo/)
      assert.doesNotMatch(knee(false), /TALOS (no lo usa|doesn&#x27;t use it)/)
      // Notes of the page, several, are not called what the rules say.
      const notes = stateOf(all, { failure: { do: 'open', design: { source: 'project', id: 'other' }, text: '…', code: null }, cannot: '…', notHere: { assembly: 'robot', id: 'camera', why: 'absent' } }, false)
      assert.match(page(notes), /electronics-notices/)
      assert.doesNotMatch(text(page(notes)).replaceAll(said, '').replace(/Supuesto, sin comprobar|Assumed, not checked/g, ''), words[tongue])
      // Choosing another one, with this one open.
      const other = page(stateOf(all, { choosing: true }, false))
      assert.doesNotMatch(`${text(other)} | ${heard(other)}`, words[tongue])
      // Before opening one, and while it opens.
      const start = page(stateOf(all, { design: null, running: { do: 'open', design: { source: 'example', id: 'leg' }, phase: 'checking' } }, false))
      assert.doesNotMatch(`${text(start)} | ${heard(start)}`, words[tongue])
      assert.ok(heard(start).includes(tongue === 'es' ? 'Ver la electrónica de un robot' : 'See the electronics of a robot'), heard(start))
      assert.match(text(start), tongue === 'es' ? /Preparando el dibujo.*no comprueba si están bien/s : /Preparing the drawing.*doesn(&#x27;|')t check whether they are right/s)
    }
  } finally {
    ponerIdioma('es')
  }
  // With them, that phrase is not there: somebody has looked at something.
  assert.doesNotMatch(page(stateOf(all)), /data-nobody|no lo ha comprobado nadie/)
  assert.match(text(page(stateOf(all, { design: null, running: { do: 'open', design: { source: 'example', id: 'leg' }, phase: 'checking' } }))), /Repasando las conexiones.*TALOS repasa las conexiones/s)
})

test('of an example, what goes first is in sight and the rest is asked for', () => {
  const start = (es: string) => text(page(stateOf(openedOf(), { design: null, can: { examples: [{ id: 'leg', name: { en: 'Leg', es: 'Pierna' }, description: { en: es, es } }] } as never })))
  const first = 'Nadie lo ha construido. La seta no corta la corriente de los motores.'
  const long = `${first} ${'Lo demás se cuenta después, y es largo de leer. '.repeat(8)}`.trim()
  const s = start(long)
  assert.match(s, /Nadie lo ha construido\. La seta no corta la corriente de los motores\./)
  assert.match(s, /leer\. \| Ver entero \| Abrir el ejemplo/)
  assert.ok(!s.includes(long))
  assert.match(start(first), /corriente de los motores\. \| Abrir el ejemplo/)
})

test('the band says in one line that nobody has built it and how many parts have something assumed; which, one button away', () => {
  const band = (o: Opened) => { const s = page(stateOf(o)); return s.slice(s.indexOf('<div class="electronics-paper"'), s.indexOf('<div class="electronics__body"')) }
  const s = band(openedOf())
  assert.match(text(seen(s)), /^ \| Reglas en pruebas \| Hay 1 cosa que puede quemar, romper o no parar, y que nadie mira\. \| Verla \| Nadie lo ha construido \| Es un diseño sobre el papel: nada se ha medido en un robot de verdad\. \| 6 modelos de pieza llevan datos supuestos o sin confirmar \| Ver cuáles \| 1 error · /)
  assert.doesNotMatch(seen(s), /Raspberry|FunFly/)
  assert.match(s, /<button[^>]*aria-expanded="false"[^>]*data-hace="electronics-assumed"/)
  const list = /<ul[^>]*data-assumed="true"[^>]*>.*<\/ul>/s.exec(s)![0]
  assert.equal([...list.matchAll(/<li>/g)].length, 6)
  for (const part of ['FunFly 6S 1300 mAh', 'Raspberry Pi 5', 'moteus-c1 r1.2']) assert.ok(list.includes(part), part)
  assert.ok(s.includes(`aria-controls="${/ id="([^"]+)"/.exec(list)![1]}"`))
  // One of them; and with nothing assumed, nothing to open.
  const sure = (p: Part): Part => {
    const pin = ({ figures_from: _, ...q }: Part['pins'][number]) => ({ ...q, origin: 'measured' as const })
    const figure = { value: 1, origin: 'measured' as const }
    const { can_termination_from: __, efficiency: ___, max_a_at: ____, ...e } = p.electrical
    const { shared_limits: _____, ...rest } = p
    return { ...rest, pins: p.pins.map(pin), devices: p.devices.map((d) => ({ ...d, pins: d.pins.map(pin) })), electrical: { ...e, supply_min_v: figure, supply_max_v: figure, supply_abs_max_v: figure, typical_a: figure, max_a: figure } }
  }
  const all = Object.fromEntries(Object.entries(openedOf().parts).map(([id, p]) => [id, sure(p)]))
  assert.match(text(seen(band(openedOf({}, {}, { ...all, 'moteus-c1': partOf('moteus-c1') })))), /\| 1 modelo de pieza lleva datos supuestos o sin confirmar \| Ver cuál \|/)
  assert.doesNotMatch(band(openedOf({}, {}, all)), /supuestos|data-assumed|electronics-assumed/)
})

test('a pin that takes its supply does not say that it gives a voltage, and one that is joined inside its board is not said to be on nothing', () => {
  const of = (id: string) => page(stateOf(openedOf(), { selection: { kind: 'pin', id } }))
  const vbat = of('knee:U3.VBAT')
  assert.equal(row(vbat, 'Voltaje al que va'), '3,3 V')
  assert.equal(row(vbat, 'Qué hace'), 'recibe alimentación')
  assert.doesNotMatch(vbat, /Voltaje que da/)
  assert.deepEqual([row(vbat, 'Línea dentro de la placa').trim(), row(vbat, 'Línea del diseño')], ['| 3V3 |', 'ninguna'])
  assert.match(row(of('regulator:J1.1'), 'Voltaje que da'), /^5 V \| con fuente \|/)
})
