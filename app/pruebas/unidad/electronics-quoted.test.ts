// What is written between backticks is painted as code, and nobody sees the backticks: not in a text, nor in what is read out of it.
import assert from 'node:assert/strict'
import test from 'node:test'
import { cutAt, firstOf, piecesOf, plain } from '../../src/electronics/quoted.ts'
import { say } from '../../src/electronics/names.ts'

const code = (s: string) => piecesOf(s).filter((p) => p.code).map((p) => p.text)
const all = (s: string) => piecesOf(s).map((p) => p.text).join('')

test('what goes between two backticks is code; one without its pair stays as it is', () => {
  assert.deepEqual(piecesOf('Never set `servo.max_voltage` over 51 V'), [{ text: 'Never set ', code: false }, { text: 'servo.max_voltage', code: true }, { text: ' over 51 V', code: false }])
  assert.deepEqual(code('`a` and `b c`'), ['a', 'b c'])
  assert.deepEqual(piecesOf('nothing'), [{ text: 'nothing', code: false }])
  assert.deepEqual(piecesOf(''), [])
  for (const alone of ['one ` alone', '`', '``', '5` and more', 'a `\nb`', '` spaced `']) assert.deepEqual([code(alone), all(alone), plain(alone)], [[], alone, alone], JSON.stringify(alone))
  // One alone before a pair does not take its first one.
  assert.deepEqual([code('5` long, and `max_a`'), plain('5` long, and `max_a`')], [['max_a'], '5` long, and max_a'])
  // It is text, and never HTML.
  assert.deepEqual(code('`<b>x</b>`'), ['<b>x</b>'])
})

test('where only text goes, as in a name that is read out, the backticks are taken away', () => {
  assert.equal(plain('Lower `servo.max_voltage`, or `max_a`.'), 'Lower servo.max_voltage, or max_a.')
  assert.equal(say({ en: 'Set `x`', es: 'Pon `x`' }), 'Pon x')
})

test('a long text is not cut in the middle of what is code', () => {
  const text = 'Look at `servo.max_voltage` now'
  const [start, end] = [text.indexOf('`'), text.lastIndexOf('`') + 1]
  for (let at = 0; at <= text.length; at++) {
    const cut = cutAt(text, at)
    assert.equal(cut, at > start && at < end ? start : at)
    assert.doesNotMatch(plain(text.slice(0, cut)), /`/)
  }
  // Of one that begins with it, not nothing: all of it.
  assert.equal(cutAt('`servo.max_voltage` now', 5), 19)
})

test('of a long text, what goes first is whole sentences, as many as fit; a short one is not cut', () => {
  const text = 'Nobody has built it. The fuse of 3.5 A of `J1.2` does not protect e.g. the wires. It is long? The rest goes behind.'
  const first = (most: number) => firstOf(text, most)
  const ends = ['built it.', 'the wires.', 'long?'].map((x) => text.indexOf(x) + x.length)
  // Up to the end of a sentence, and not a letter before; neither a figure nor «e.g.» is one.
  for (const [i, end] of ends.entries()) assert.deepEqual([first(end), i > 0 ? first(end - 1) : null], [text.slice(0, end), i > 0 ? text.slice(0, ends[i - 1]) : null])
  assert.equal(first(text.length), text)
  // One sentence that does not fit is cut, and says so.
  assert.equal(firstOf('Set `servo.max_voltage` to what the battery gives', 10), 'Set…')
  assert.equal(firstOf('', 10), '')
})
