#!/usr/bin/env node
// A fake `talos convert PROJECT NEW_FOLDER --json`: the same command line and the same answer as the real one (the contract
// is `talos-convert/1`), without converting anything. It goes in TALOS_BIN. FAKE_CONVERT says what it does: ok (the default:
// NEW_FOLDER is a copy of FAKE_MODEL, whole or not at all) · problems (things it does not understand) · code:<code> (it cannot, with that code, and FAKE_PROBLEM_PATHS as its problems) · slow (it does not end
// until it is stopped, and then it tidies up) · stubborn (like slow, and it ignores SIGTERM) · late (told to stop, it ends
// what it was doing) · garbage · silent (it breaks without a word) · liar (it says it is done and there is nothing) · endless
// (an answer that never ends). FAKE_LINKS: the
// links it leaves out, and FAKE_LOADS the loads files it warns about; FAKE_WARNINGS, any others, as `code:path`, and FAKE_GATE what it
// leaves out of the check of the G-code. With FAKE_LOG, it writes there each call: { pid, args, executors }.
import { appendFileSync, cpSync, existsSync, mkdirSync, renameSync, rmSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'

const how = process.env.FAKE_CONVERT ?? 'ok'
const args = process.argv.slice(2)
if (process.env.FAKE_LOG) appendFileSync(process.env.FAKE_LOG, `${JSON.stringify({ pid: process.pid, args, executors: process.env.TALOS_EXECUTORS ?? null })}\n`)
const [command, project, target] = args
const say = (x) => process.stdout.write(`${JSON.stringify(x)}\n`)
const loads = (process.env.FAKE_LOADS ?? '').split(' ').filter(Boolean).map((path) => ({ code: 'loads', path: `old/${path}`, new_path: path, text: 'loads' }))
const links = (process.env.FAKE_LINKS ?? '').split(' ').filter(Boolean).map((path) => ({ code: 'link', path, text: 'link' }))
const gate = (process.env.FAKE_GATE ?? '').split(' ').filter(Boolean).map((path) => ({ code: 'gcode_gate', path, text: 'gate' }))
const others = (process.env.FAKE_WARNINGS ?? '').split(' ').filter(Boolean).map((x) => ({ code: x.split(':')[0], path: x.slice(x.indexOf(':') + 1), text: 'x' }))
const answer = (code, more = {}) => ({
  format: 'talos-convert/1', done: code === null, code, text: code && `In English: ${code}.`, project, new_folder: target,
  converted: code ? 0 : 3, copied: code ? 0 : 2, receipts: 4, sign_offs: 1, left_out: [{ code: 'export', path: 'exportado/x', text: 'exports' }, ...links, ...gate],
  warnings: [{ code: 'not_read', path: 'cad/x.json', text: 'not read' }, ...loads, ...others], problems: [], ...more,
})
const refuse = (code, exit, more) => {
  say(answer(code, more))
  process.exit(exit)
}
if (command !== 'convert' || args.length !== 4 || args[3] !== '--json') refuse('incorrect_usage', 3)
if (existsSync(target)) refuse('folder_exists', 2)

const half = join(dirname(target), `.${basename(target)}-half`)
const finish = () => {
  if (process.env.FAKE_MODEL) cpSync(process.env.FAKE_MODEL, half, { recursive: true })
  else mkdirSync(half, { recursive: true })
  renameSync(half, target)
  say(answer(null))
  process.exit(0)
}
const wait = () => setInterval(() => undefined, 1000)

if (how === 'problems') {
  const n = Number(process.env.FAKE_PROBLEMS ?? 5)
  refuse('not_understood', 2, { problems: Array.from({ length: n }, (_, i) => ({ code: 'unknown_field', path: `part_${i + 1}.json`, text: `unknown field «x${i + 1}»` })) })
} else if (how.startsWith('code:')) {
  refuse(how.slice(5), 3, { problems: (process.env.FAKE_PROBLEM_PATHS ?? '').split(',').filter(Boolean).map((path) => ({ code: how.slice(5), path, text: 'x' })) })
} else if (how === 'garbage') {
  process.stdout.write('hello\n')
} else if (how === 'silent') {
  process.stderr.write('Traceback: something\n')
  process.exit(9)
} else if (how === 'liar') say(answer(null))
else if (how === 'endless') {
  const chunk = 'x'.repeat(65536)
  const more = () => { while (process.stdout.write(chunk)) { /* until it is full */ } process.stdout.once('drain', more) }
  more()
} else if (how === 'ok') finish()
else {
  mkdirSync(half)
  process.on('SIGTERM', () => {
    if (how === 'stubborn') return
    if (how === 'late') return finish()
    rmSync(half, { recursive: true, force: true })
    refuse('stopped', 143)
  })
  wait()
}
