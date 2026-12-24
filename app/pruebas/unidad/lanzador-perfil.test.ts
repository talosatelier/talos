// Lanzador, §2.2, §2.6 y §6: el catálogo (solo listado) y un perfil convertido en opciones de lanzamiento. Todo lo que
// el agente carga se pasa explícito; nada de los ajustes personales entra solo; ningún campo del perfil llega a la
// carpeta, al ejecutable, al entorno, a otros MCP ni al modo que salta los permisos.
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { catalogoParaPagina, leerCatalogo, problemaDeSkill } from '../../electron/lanzador/catalogo.ts'
import { entornoDelAgente, HERRAMIENTA_PERMISOS, IDIOMA_DE_LA_RESPUESTA, instruccionesDelMotor, prepararLanzamiento } from '../../electron/lanzador/perfil.ts'
import type { Perfil } from '../../src/api/agentes.ts'

function montar(t: { after: (f: () => void) => void }) {
  const raiz = mkdtempSync(join(tmpdir(), 'lanzador-perfil-'))
  t.after(() => rmSync(raiz, { recursive: true, force: true }))
  const home = join(raiz, 'casa')
  const proyecto = join(raiz, 'proyecto')
  const escribir = (ruta: string, s: string) => {
    mkdirSync(join(ruta, '..'), { recursive: true })
    writeFileSync(ruta, s)
  }
  escribir(join(home, '.claude', 'CLAUDE.md'), '# Reglas de la persona\nNo hagas X.\n')
  escribir(join(home, '.claude', 'rules', 'git.md'), '# Git — reglas duras\nNada de push.\n')
  escribir(join(home, '.claude', 'skills', 'flujo-pr', 'SKILL.md'), '---\nname: flujo-pr\ndescription: Rama, commit y PR.\n---\n# Flujo\n')
  escribir(join(home, '.claude', 'skills', 'flujo-pr', 'guion.sh'), 'echo hola\n')
  escribir(join(home, '.claude', 'settings.json'), JSON.stringify({ hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [{ type: 'command', command: '~/.claude/hooks/guardia.sh' }] }], Stop: [{ hooks: [{ type: 'command', command: 'echo fin' }] }] }, permissions: { allow: ['Bash'] } }))
  escribir(join(proyecto, '.claude', 'skills', 'medir', 'SKILL.md'), '---\nname: medir\ndescription: Mide piezas.\n---\n')
  escribir(join(proyecto, '.claude', 'rules', 'piezas.md'), 'Las piezas van en mm.\n')
  escribir(join(proyecto, '.claude', 'settings.json'), JSON.stringify({ hooks: { PostToolUse: [{ matcher: 'Write', hooks: [{ type: 'command', command: 'npm run formato' }] }] } }))
  const habilidad = join(raiz, 'talos', 'habilidad', 'SKILL.md')
  escribir(habilidad, '---\nname: talos\ndescription: Usar al diseñar piezas impresas.\n---\n# TALOS\n')
  return { raiz, home, proyecto, habilidad }
}

const PERFIL: Perfil = {
  nombre: 'Diseñador', funcion: 'diseñar', como_actua: 'Primero mide, luego dibuja.', instrucciones_fijas: [], skills: [], hooks: [], mcp: ['talos'], permisos: 'normal',
}

test('catálogo: lista la habilidad de TALOS, skills, reglas y hooks de la persona y del proyecto, con origen y una línea', (t) => {
  const m = montar(t)
  const c = catalogoParaPagina(leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad }))
  assert.deepEqual(c.funciones, ['diseñar', 'revisar', 'probar', 'planificar', 'investigar'])
  assert.deepEqual(c.skills.map((s) => [s.id, s.origen, s.linea]), [
    ['talos:talos', 'TALOS', 'Usar al diseñar piezas impresas.'],
    ['usuario:flujo-pr', 'usuario', 'Rama, commit y PR.'],
    ['proyecto:medir', 'proyecto', 'Mide piezas.'],
  ])
  assert.deepEqual(c.instrucciones_fijas.map((s) => [s.id, s.linea]), [
    ['usuario:CLAUDE.md', 'Reglas de la persona'],
    ['usuario:regla:git.md', 'Git — reglas duras'],
    ['proyecto:regla:piezas.md', 'Las piezas van en mm.'],
  ])
  assert.equal(c.hooks.length, 3)
  assert.ok(c.hooks.every((h) => /^(usuario|proyecto):hook:[0-9a-f]{12}$/.test(h.id)))
  assert.deepEqual(c.hooks.map((h) => h.linea), ['PreToolUse (Bash): ~/.claude/hooks/guardia.sh', 'Stop: echo fin', 'PostToolUse (Write): npm run formato'])
  assert.deepEqual(c.mcp.map((x) => x.id), ['talos'])
  // A la página no van rutas ni el contenido: nombre, origen y una línea.
  assert.ok(!JSON.stringify(c).includes(m.raiz))
})

test('catálogo: sin proyecto, sin carpeta personal o con ficheros rotos, lista lo que hay y no falla', (t) => {
  const m = montar(t)
  writeFileSync(join(m.home, '.claude', 'settings.json'), '{ roto')
  const c = catalogoParaPagina(leerCatalogo({ home: join(m.raiz, 'no-existe'), proyecto: null, habilidadTalos: null }))
  assert.deepEqual([c.skills, c.instrucciones_fijas, c.hooks], [[], [], []])
  const d = catalogoParaPagina(leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad }))
  assert.equal(d.hooks.length, 1, 'el settings.json roto de la persona no aporta hooks; el del proyecto sí')
})

function preparar(m: ReturnType<typeof montar>, perfil: Perfil, extra: Partial<Parameters<typeof prepararLanzamiento>[2]> = {}) {
  const cat = leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad })
  return prepararLanzamiento(perfil, cat, {
    proyecto: m.proyecto, estado: join(m.raiz, 'estado'), carpeta: join(m.raiz, 'datos', 'ag_1'), sesion: { nueva: '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f' },
    modelo: 'opus', esfuerzo: 'low', topes: { vueltas: 30, gasto_usd: 1 },
    relevo: { orden: '/usr/bin/node', args: ['/app/relevo.cjs'], env: {} }, socket: '/run/s.sock', ficha: 'f'.repeat(64),
    talosMcp: { orden: '/opt/talos-mcp', args: [], env: { TALOS_EJECUTORES: '/opt/ejec.json' } },
    ...extra,
  })
}

const valor = (argv: string[], bandera: string) => {
  const i = argv.indexOf(bandera)
  return i < 0 ? undefined : argv[i + 1]
}

test('§2.6 aislado: sin fuentes de ajustes, MCP estrictos, permisos por la herramienta del lanzador; nada que salte permisos', (t) => {
  const m = montar(t)
  const l = preparar(m, PERFIL)
  if ('error' in l) throw new Error(l.error)
  const a = l.argv
  assert.equal(valor(a, '--setting-sources'), '')
  assert.ok(a.includes('--strict-mcp-config'))
  assert.equal(valor(a, '--permission-mode'), 'default')
  assert.equal(valor(a, '--permission-prompt-tool'), HERRAMIENTA_PERMISOS)
  assert.equal(valor(a, '--session-id'), '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f')
  assert.equal(valor(a, '--input-format'), 'stream-json')
  for (const prohibido of ['--dangerously-skip-permissions', '--allow-dangerously-skip-permissions', 'bypassPermissions', 'acceptEdits', 'auto', 'dontAsk', '--bare', '--continue', '--add-dir=/']) {
    assert.ok(!a.includes(prohibido), prohibido)
  }
  assert.equal(valor(a, '--add-dir'), join(m.raiz, 'estado'))
  const mcp = JSON.parse(l.ficheros.get(valor(a, '--mcp-config')!)!)
  assert.deepEqual(Object.keys(mcp.mcpServers).sort(), ['talos', 'talos_permisos'])
  assert.deepEqual(mcp.mcpServers.talos.args, ['--raiz', m.proyecto])
  assert.equal(mcp.mcpServers.talos_permisos.timeout, 2147483647)
  const ajustes = JSON.parse(l.ficheros.get(valor(a, '--settings')!)!)
  assert.equal(ajustes.permissions.blockReadsOutsideWorkingDirectories, true)
  assert.equal(ajustes.permissions.blockWritesOutsideWorkingDirectories, true)
  assert.equal(ajustes.permissions.disableBypassPermissionsMode, 'disable')
  assert.deepEqual(ajustes.permissions.allow, ['mcp__talos__*'])
  for (const r of ['WebFetch', 'WebSearch', 'Read(~/.claude/**)', 'Edit(~/.claude/**)', 'Edit(.claude/**)']) assert.ok(ajustes.permissions.deny.includes(r), r)
  assert.ok(ajustes.permissions.ask.includes('Bash'), 'toda orden de terminal pregunta')
  assert.equal(ajustes.hooks, undefined, 'sin hooks si el perfil no marca ninguno')
  // Las instrucciones: función, cómo actúa; nada de la persona si no se marca.
  const instr = l.ficheros.get(valor(a, '--append-system-prompt-file')!)!
  assert.match(instr, /Role: diseñar/)
  assert.match(IDIOMA_DE_LA_RESPUESTA, /^Reply to the person in the language they write in\. The project files that TALOS reads keep the form the TALOS skill asks for\.$/)
  assert.equal(instr.split('\n').filter((x) => x === IDIOMA_DE_LA_RESPUESTA).length, 1)
  assert.match(instr, /Primero mide, luego dibuja\./)
  assert.doesNotMatch(instr, /No hagas X|Nada de push/)
  assert.equal(l.plugin, null)
})

test('§6: instrucciones fijas, skills y hooks elegidos llegan, y solo esos', (t) => {
  const m = montar(t)
  const cat = catalogoParaPagina(leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad }))
  const hookBash = cat.hooks.find((h) => h.linea.startsWith('PreToolUse'))!.id
  const l = preparar(m, { ...PERFIL, funcion: { propia: 'Dibuja garras' }, instrucciones_fijas: ['usuario:regla:git.md'], skills: ['talos:talos', 'usuario:flujo-pr'], hooks: [hookBash] })
  if ('error' in l) throw new Error(l.error)
  const instr = l.ficheros.get(valor(l.argv, '--append-system-prompt-file')!)!
  assert.match(instr, /Role: Dibuja garras/)
  assert.match(instr, /## Fixed instruction: git\.md \(usuario\)\n# Git — reglas duras\nNada de push\./)
  assert.doesNotMatch(instr, /No hagas X/)
  assert.deepEqual(l.plugin?.skills.map((s) => s.nombre), ['talos', 'flujo-pr'])
  assert.equal(valor(l.argv, '--plugin-dir'), l.plugin?.carpeta)
  const ajustes = JSON.parse(l.ficheros.get(valor(l.argv, '--settings')!)!)
  assert.deepEqual(ajustes.hooks, { PreToolUse: [{ matcher: 'Bash', hooks: [{ type: 'command', command: '~/.claude/hooks/guardia.sh' }] }] })
  assert.equal(ajustes.permissions.allow.length, 1, 'el `allow: [Bash]` de los ajustes de la persona no entra')
})

test('§6: lo que no está en el catálogo no se lanza (no_existe), y «estricto» quita escribir y la terminal', (t) => {
  const m = montar(t)
  for (const p of [{ ...PERFIL, skills: ['usuario:no-existe'] }, { ...PERFIL, hooks: ['usuario:hook:000000000000'] }, { ...PERFIL, instrucciones_fijas: ['usuario:regla:../../etc/passwd'] }]) {
    const l = preparar(m, p)
    assert.ok('error' in l, JSON.stringify(p))
  }
  const l = preparar(m, { ...PERFIL, permisos: 'estricto' })
  if ('error' in l) throw new Error(l.error)
  assert.equal(valor(l.argv, '--tools'), 'Read,Glob,Grep,Skill,AskUserQuestion')
  const ajustes = JSON.parse(l.ficheros.get(valor(l.argv, '--settings')!)!)
  for (const r of ['Bash', 'Write', 'Edit', 'NotebookEdit']) assert.ok(ajustes.permissions.deny.includes(r), r)
})

test('retomar: --resume con la sesión, sin --session-id', (t) => {
  const m = montar(t)
  const l = preparar(m, PERFIL, { sesion: { retomar: '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f' } })
  if ('error' in l) throw new Error(l.error)
  assert.equal(valor(l.argv, '--resume'), '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f')
  assert.equal(l.argv.includes('--session-id'), false)
})

test('sin talos-mcp configurado: sin servidor talos y se dice', (t) => {
  const m = montar(t)
  const l = preparar(m, PERFIL, { talosMcp: null })
  if ('error' in l) throw new Error(l.error)
  const mcp = JSON.parse(l.ficheros.get(valor(l.argv, '--mcp-config')!)!)
  assert.deepEqual(Object.keys(mcp.mcpServers), ['talos_permisos'])
  assert.equal(l.avisos.length, 1)
})

test('la carpeta de estado se lee y no se escribe (D-161): va en --add-dir y negada a Edit; el agente sabe dónde está', (t) => {
  const m = montar(t)
  const l = preparar(m, PERFIL, { orden: true })
  if ('error' in l) throw new Error(l.error)
  const estado = join(m.raiz, 'estado')
  assert.equal(valor(l.argv, '--add-dir'), estado)
  const { deny } = JSON.parse(l.ficheros.get(valor(l.argv, '--settings')!)!).permissions as { deny: string[] }
  // `//` delante: ruta desde la raíz del disco. Una regla de Edit vale para todo lo que edita ficheros.
  assert.ok(deny.includes(`Edit(/${estado}/**)`) && `/${estado}`.startsWith('//'), deny.join(' '))
  assert.ok(deny.includes('Edit(~/.local/state/talos/**)'))
  assert.ok(!deny.some((r) => r.startsWith('Read(') && r.includes(estado)), 'leerla, sí')
  const instr = l.ficheros.get(valor(l.argv, '--append-system-prompt-file')!)!
  assert.ok(instr.includes(`\`${estado}\`, is read and not written`) && instr.includes('`talos etapas .`') && instr.includes(`\`carpeta_base\` = \`${m.proyecto}\``), instr)
  const sin = preparar(m, PERFIL, { estado: null })
  if ('error' in sin) throw new Error(sin.error)
  assert.ok(sin.ficheros.get(valor(sin.argv, '--append-system-prompt-file')!)!.includes('does not have the `talos` command'))
})

test('§2.2 entorno: lista cerrada; ni CLAUDE*/ANTHROPIC* heredados, ni LD_PRELOAD ni NODE_OPTIONS; la cuenta pone lo suyo', () => {
  const base = { PATH: '/usr/bin', HOME: '/h', LANG: 'es_ES.UTF-8', LC_ALL: 'es_ES.UTF-8', CLAUDECODE: '1', CLAUDE_CODE_ENTRYPOINT: 'cli', ANTHROPIC_API_KEY: 'sk-de-fuera', LD_PRELOAD: '/x.so', NODE_OPTIONS: '--require /x', ELECTRON_RUN_AS_NODE: '1', SECRETO: 'x' }
  const s = entornoDelAgente(base, { tipo: 'suscripcion', carpeta: null })
  assert.deepEqual(Object.keys(s).sort(), ['CLAUDE_CODE_DISABLE_AUTO_MEMORY', 'CLAUDE_CODE_DISABLE_BUNDLED_SKILLS', 'CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS', 'CLAUDE_CODE_MAX_OUTPUT_TOKENS', 'CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT', 'CLAUDE_CODE_SUBPROCESS_ENV_SCRUB', 'HOME', 'LANG', 'LC_ALL', 'PATH'])
  // La cuenta de gasto: que diga cuándo trabaja, y que una respuesta tenga un tope de salida.
  assert.equal(s.CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS, '1')
  assert.equal(s.CLAUDE_CODE_MAX_OUTPUT_TOKENS, '32000')
  assert.equal(s.CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT, '0', 'una petición de permiso no caduca por inactividad')
  // I5: las órdenes que lanza el agente no ven la clave de su cuenta; I6: sin las skills que trae Claude Code.
  assert.equal(s.CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, '1')
  // K10: es lo que impide que otro `claude` lanzado desde su terminal vea la cuenta; no se hereda ni se puede apagar desde fuera.
  for (const cuenta of [{ tipo: 'suscripcion', carpeta: null }, { tipo: 'clave_api', clave: 'x' }] as const) {
    assert.equal(entornoDelAgente({ ...base, CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: '0' }, cuenta).CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, '1')
  }
  assert.equal(entornoDelAgente({ ...base, TMPDIR: '/tmp' }, { tipo: 'suscripcion', carpeta: null }, '/tmp/talos-1').TMPDIR, '/tmp/talos-1', 'su carpeta temporal, propia')
  assert.equal(s.CLAUDE_CODE_DISABLE_BUNDLED_SKILLS, '1')
  assert.equal(entornoDelAgente(base, { tipo: 'suscripcion', carpeta: '/cfg/b' }).CLAUDE_CONFIG_DIR, '/cfg/b')
  const k = entornoDelAgente(base, { tipo: 'clave_api', clave: 'sk-ant-propia' })
  assert.equal(k.ANTHROPIC_API_KEY, 'sk-ant-propia')
  assert.equal(entornoDelAgente(base, { tipo: 'suscripcion', carpeta: null }).ANTHROPIC_API_KEY, undefined)
})

test('lo escrito para el lanzamiento queda en la carpeta del agente, no en el proyecto', (t) => {
  const m = montar(t)
  const l = preparar(m, PERFIL)
  if ('error' in l) throw new Error(l.error)
  for (const ruta of l.ficheros.keys()) assert.ok(ruta.startsWith(join(m.raiz, 'datos', 'ag_1')), ruta)
  assert.equal(readFileSync(join(m.home, '.claude', 'settings.json'), 'utf8').includes('guardia'), true, 'no se toca ~/.claude')
})

test('§6 J2 la cabecera de una skill: cada forma de escribir `context: fork` que Claude Code entiende se rechaza; las de andar por casa pasan', () => {
  const con = (...l: string[]) => `---\nname: x\ndescription: y\n${l.join('\n')}\n---\n# x\n`
  // Las que abrieron un subagente con Claude Code de verdad (sonda b04 de U5a-arreglos-3), y otras que se le parecen.
  const malas: Record<string, string> = {
    fork: con('context: fork'), comillas: con('context: "fork"'), simples: con("context: 'fork'"), clavecomillas: con('"context": fork'), espacioantes: con('context : fork'),
    flujo: '---\n{name: x, description: y, context: fork}\n---\n', plegado: con('context: >-', '  fork'), comentario: con('context: fork # inline'), bom: `\uFEFF${con('context: fork')}`,
    crlf: con('context: fork').replace(/\n/g, '\r\n'), escape: con('"c\\u006fntext": fork'), valorescape: con('context: "f\\u006frk"'), ancla: con('a: &a fork', 'context: *a'),
    mezcla: con('<<: {context: fork}'), explicita: con('? context', ': fork'), etiqueta: con('context: !!str fork'), tabulador: con('context:\tfork'), espaciofin: con('context: fork  '),
    invalida: con('descripcion: a: b: c', 'context: fork'), cierrepegado: '---\nname: x\ncontext: fork\n---# x\n', guionesconespacio: '--- \nname: x\ncontext: fork\n--- \n',
    sangrada: '---\n  name: x\n  context: fork\n---\n', mayus: con('Context: fork'), retorno: con('a: b\rcontext: fork'), nel: con('a: b\u0085context: fork'), separador: con('a: b\u2028context: fork'),
    lineasantes: `\n\n${con('context: fork')}`, vacio: con('context:', '  fork'), otro: con('context: new-session'), hooks: con('hooks:', '  Stop:', '    - hooks: [{type: agent, prompt: x}]'),
    hookscomillas: con('"hooks": {}'), sincerrar: '---\nname: x\ncontext: fork\n', cuatro: '----\ncontext: fork\n----\n', documento: '--- {context: fork}\n---\n',
  }
  for (const [n, s] of Object.entries(malas)) assert.notEqual(problemaDeSkill(s), null, `${n} pasa: ${JSON.stringify(s)}`)
  assert.match(problemaDeSkill(malas.fork!)!, /abre un subagente.*context: fork/)
  assert.match(problemaDeSkill(malas.hooks!)!, /trae hooks/)
  const buenas: Record<string, string> = {
    llana: con(), inline: con('context: inline'), sincabecera: '# x\n\ncontext: fork\n', cuerpo: `${con()}\ncontext: fork\nhooks: x\n`, vacia: '', comentario: con('# context: fork'),
    lista: con('allowed-tools:', '  - Read', '  - Bash(git *)'), listapegada: con('allowed-tools:', '- Read'), plegada: con('when_to_use: >', '  Cuando la persona', '', '  habla del contexto: fork no.'),
    acentos: con('versión: 1', 'argument-hint: "[pieza]"'), crlf: con('version: 1').replace(/\n/g, '\r\n'), agente: con('agent: Explore'),
  }
  for (const [n, s] of Object.entries(buenas)) assert.equal(problemaDeSkill(s), null, n)
})

test('§6 J2 un hook que llama al modelo por su cuenta, o que despierta al agente, no se ofrece ni se lanza por su id, y se dice por qué', (t) => {
  const m = montar(t)
  const grupo = (h: object) => ({ hooks: [h] })
  writeFileSync(join(m.proyecto, '.claude', 'settings.json'), JSON.stringify({ hooks: {
    Stop: [grupo({ type: 'agent', prompt: 'Revisa' }), grupo({ type: 'prompt', prompt: 'Revisa' }), grupo({ type: 'mcp_tool', server: 'x', tool: 'y' }), grupo({ type: 'command', command: 'espera', asyncRewake: true }), grupo({ command: 'sin tipo' })],
    PreToolUse: [grupo({ type: 'command', command: 'guardia' }), grupo({ type: 'http', url: 'http://127.0.0.1/x' })],
  } }))
  const cat = leerCatalogo({ home: join(m.raiz, 'no-existe'), proyecto: m.proyecto, habilidadTalos: m.habilidad })
  assert.deepEqual(cat.hooks.map((h) => h.linea), ['PreToolUse: guardia', 'PreToolUse: http://127.0.0.1/x'])
  assert.equal(cat.rechazados.size, 5)
  for (const id of cat.rechazados.keys()) {
    const l = prepararLanzamiento({ ...PERFIL, hooks: [id] }, cat, { proyecto: m.proyecto, estado: m.raiz, carpeta: join(m.raiz, 'a'), sesion: { nueva: 'x' }, modelo: 'opus', esfuerzo: 'low', topes: { vueltas: 1, gasto_usd: 1 }, relevo: { orden: 'x', args: [], env: {} }, socket: 's', ficha: 'f', talosMcp: null })
    assert.ok('error' in l && /no se puede usar con un agente/.test(l.error), JSON.stringify(l))
  }
})

test('H6: las skills y el CLAUDE.md del proyecto no se leen por enlaces que salen de él, ni de /proc, /sys o /dev', (t) => {
  const m = montar(t)
  const fuera = join(m.raiz, 'secreto.txt')
  writeFileSync(fuera, 'SECRETO-DE-FUERA\n')
  process.env.TALOS_PRUEBA_H6 = 'VARIABLE-DEL-PROCESO'
  t.after(() => { delete process.env.TALOS_PRUEBA_H6 })
  const skills = join(m.proyecto, '.claude', 'skills')
  for (const [n, destino] of [['diseno', fuera], ['entorno', '/proc/self/environ'], ['raiz', '/sys/kernel/hostname']] as const) {
    mkdirSync(join(skills, n), { recursive: true })
    symlinkSync(destino, join(skills, n, 'SKILL.md'))
  }
  // Una carpeta de skill que es un enlace fuera del proyecto, con un SKILL.md de verdad dentro.
  mkdirSync(join(m.raiz, 'otra'), { recursive: true })
  writeFileSync(join(m.raiz, 'otra', 'SKILL.md'), '---\nname: otra\ndescription: De fuera.\n---\nSECRETO-DE-FUERA\n')
  symlinkSync(join(m.raiz, 'otra'), join(skills, 'carpeta-fuera'))
  rmSync(join(m.proyecto, 'CLAUDE.md'), { force: true })
  symlinkSync(fuera, join(m.proyecto, 'CLAUDE.md'))
  symlinkSync('/proc/self/environ', join(m.proyecto, '.claude', 'rules', 'entorno.md'))
  // Una skill de la persona que es un enlace a su propia carpeta (como las de `~/.agents/skills/`) sí vale.
  mkdirSync(join(m.raiz, 'agentes', 'mia'), { recursive: true })
  writeFileSync(join(m.raiz, 'agentes', 'mia', 'SKILL.md'), '---\nname: mia\ndescription: La mía.\n---\n# Mía\n')
  symlinkSync(join(m.raiz, 'agentes', 'mia'), join(m.home, '.claude', 'skills', 'mia'))
  const cat = leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad })
  const ids = new Set([...cat.skills.map((x) => x.id), ...cat.instrucciones_fijas.map((x) => x.id)])
  for (const id of ['proyecto:diseno', 'proyecto:entorno', 'proyecto:raiz', 'proyecto:carpeta-fuera', 'proyecto:CLAUDE.md', 'proyecto:regla:entorno.md']) assert.ok(!ids.has(id), id)
  assert.ok(ids.has('usuario:mia'), 'la skill enlazada de la persona sigue')
  assert.ok(ids.has('proyecto:medir'))
  const todo = JSON.stringify(catalogoParaPagina(cat))
  assert.ok(!todo.includes('SECRETO') && !todo.includes('VARIABLE-DEL-PROCESO') && !todo.includes('SHELL='))
  // Y si el catálogo se leyó antes de que el enlace apareciese, al lanzar tampoco se lee.
  const antes = leerCatalogo({ home: m.home, proyecto: join(m.raiz, 'otro-proyecto'), habilidadTalos: m.habilidad })
  const conMedir = { ...antes, skills: [...antes.skills, { ...cat.skills.find((x) => x.id === 'proyecto:medir')! }] }
  rmSync(join(skills, 'medir', 'SKILL.md'))
  symlinkSync('/proc/self/environ', join(skills, 'medir', 'SKILL.md'))
  const r = instruccionesDelMotor({ ...PERFIL, skills: ['proyecto:medir', 'usuario:mia'] }, conMedir, { proyecto: m.proyecto, estado: null, orden: false })
  assert.ok('error' in r, JSON.stringify(r).slice(0, 200))
  assert.ok(!JSON.stringify(r).includes('VARIABLE-DEL-PROCESO'))
  const bien = instruccionesDelMotor({ ...PERFIL, skills: ['usuario:mia'] }, cat, { proyecto: m.proyecto, estado: null, orden: false })
  assert.ok(!('error' in bien) && bien.texto.includes('# Mía'))
})

test('motor (D-279): las instrucciones dicen en una línea si la terminal encerrada tiene python3 con CadQuery, y la orden talos solo si está montada', (t) => {
  const m = montar(t)
  const cat = leerCatalogo({ home: m.home, proyecto: m.proyecto, habilidadTalos: m.habilidad })
  const texto = (c: { orden: boolean; python?: boolean }) => {
    const r = instruccionesDelMotor(PERFIL, cat, { proyecto: m.proyecto, estado: null, ...c })
    assert.ok(!('error' in r))
    return r.texto
  }
  const con = texto({ orden: true, python: true })
  assert.equal(con.split('\n').filter((x) => x === IDIOMA_DE_LA_RESPUESTA).length, 1)
  const lineas = con.split('\n').filter((l) => l.includes('`python3`'))
  assert.equal(lineas.length, 1)
  assert.match(lineas[0]!, /CadQuery/)
  assert.match(lineas[0]!, /[Nn]o network/)
  assert.match(con, /The terminal has the `talos` command/)
  const sin = texto({ orden: false, python: false })
  assert.match(sin, /does not have the TALOS Python/)
  assert.match(sin, /The terminal does not have the `talos` command/)
  // Sin dato (Claude Code): no se dice nada del Python.
  assert.ok(!texto({ orden: false }).includes('TALOS Python') && !texto({ orden: false }).includes('`python3`'))
})
