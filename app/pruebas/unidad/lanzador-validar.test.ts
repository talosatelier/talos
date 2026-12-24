// Lanzador de agentes, §2 y §4: cada mensaje de la página se valida uno a uno. Lo que no tiene la forma exacta →
// `mensaje_no_valido`; lo que pasa un tope → `tope`. No existe ningún campo para la carpeta, el ejecutable, el
// entorno, los servidores MCP fuera del catálogo, los hooks sueltos ni el modo que salta los permisos.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ponerIdioma } from '../../src/idioma/idioma.ts'
import { LIMITES, tipoDeFoto, validarPeticion, validarPerfil } from '../../electron/lanzador/validar.ts'

const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13])
const JPEG = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46])
const WEBP = new Uint8Array([0x52, 0x49, 0x46, 0x46, 1, 0, 0, 0, 0x57, 0x45, 0x42, 0x50, 0x56, 0x50])
const PERFIL = {
  nombre: 'Revisor de piezas', funcion: 'revisar', como_actua: 'Mira los recibos antes de opinar.', instrucciones_fijas: [],
  skills: ['talos:talos'], hooks: [], mcp: ['talos'], permisos: 'normal',
}
const LANZAR = { id: 'p1', tipo: 'agente.lanzar', cuenta: 'suscripcion', perfil: PERFIL, encargo: 'Revisa la tapa.' }
const AG = 'ag_0123456789abcdef'
const SES = '0b6c1f9e-3a52-4c1e-9d0a-2f6b8c1d4e5f'

const codigo = (m: unknown) => {
  const r = validarPeticion(m)
  return r.ok ? 'ok' : r.codigo
}

test('validar: las peticiones bien formadas pasan, con sus campos tal cual', () => {
  const r = validarPeticion(LANZAR)
  assert.ok(r.ok)
  assert.equal(r.peticion.tipo, 'agente.lanzar')
  for (const m of [
    { id: 'a', tipo: 'agentes.listar' },
    { id: 'a', tipo: 'catalogo.listar' },
    { id: 'a', tipo: 'cuentas.listar' },
    { id: 'a', tipo: 'perfiles.listar' },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: 'sigue' },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: '', fotos: [{ tipo: 'image/png', datos: PNG }] },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: '', fotos: [{ tipo: 'image/png', datos: PNG, comentario: 'La curva\nde arriba, «así»' }] },
    { id: 'a', tipo: 'foto.leer', sesion: SES, n: 1, foto: 8 },
    { id: 'a', tipo: 'agente.parar', agente: AG },
    { id: 'a', tipo: 'agente.cerrar', agente: AG },
    { id: 'a', tipo: 'agente.retomar', sesion: SES, cuenta: 'suscripcion' },
    { id: 'a', tipo: 'sesion.historial', sesion: SES, desde: 0 },
    { id: 'a', tipo: 'permiso.responder', peticion: SES, decision: 'si' },
    { id: 'a', tipo: 'permiso.responder', peticion: SES, decision: 'no', motivo: 'no toques eso', recordar_en_sesion: false },
    { id: 'a', tipo: 'pregunta.responder', peticion: SES, respuesta: { '¿Qué color?': 'Rojo' } },
    { id: 'a', tipo: 'cuenta.estado', cuenta: 'suscripcion' },
    { id: 'a', tipo: 'cuenta.uso', cuenta: 'suscripcion' },
    { id: 'a', tipo: 'perfil.guardar', perfil: PERFIL },
    { id: 'a', tipo: 'perfil.borrar', nombre: 'Revisor de piezas' },
    { ...LANZAR, perfil: 'Revisor de piezas', modelo: 'opus', esfuerzo: 'low', topes: { vueltas: 5, gasto_usd: 0.5 } },
    { ...LANZAR, perfil: { ...PERFIL, funcion: { propia: 'Dibuja garras' } } },
  ]) assert.equal(codigo(m), 'ok', JSON.stringify(m).slice(0, 200))
})

test('validar §4: lo que no tiene la forma exacta → mensaje_no_valido', () => {
  for (const m of [
    null, 'agentes.listar', 42, [], { tipo: 'agentes.listar' }, { id: '', tipo: 'agentes.listar' },
    { id: 'x'.repeat(65), tipo: 'agentes.listar' }, { id: 'a b', tipo: 'agentes.listar' },
    { id: 'a', tipo: 'agentes.borrar_todo' }, { id: 'a', tipo: '__proto__' }, { id: 'a', tipo: 'constructor' },
    { id: 'a', tipo: 'agente.mensaje', agente: 'ag_x', texto: 'hola' },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: 7 },
    { id: 'a', tipo: 'agente.mensaje', agente: AG },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: '' },
    { id: 'a', tipo: 'agente.retomar', sesion: 'no-es-uuid', cuenta: 'suscripcion' },
    { id: 'a', tipo: 'sesion.historial', sesion: SES, desde: -1 },
    { id: 'a', tipo: 'sesion.historial', sesion: SES, desde: 1.5 },
    { id: 'a', tipo: 'permiso.responder', peticion: SES, decision: true },
    { id: 'a', tipo: 'permiso.responder', peticion: SES, decision: 'quizá' },
    { id: 'a', tipo: 'permiso.responder', peticion: SES, decision: 'si', recordar_en_sesion: 'sí' },
    { id: 'a', tipo: 'pregunta.responder', peticion: SES, respuesta: 'Rojo' },
    { ...LANZAR, cuenta: '../otra' },
    { ...LANZAR, perfil: { ...PERFIL, permisos: 'suelto' } },
    { ...LANZAR, perfil: { ...PERFIL, nombre: '' } },
    { ...LANZAR, perfil: { ...PERFIL, nombre: 'a/b' } },
    { ...LANZAR, perfil: { ...PERFIL, funcion: 'hackear' } },
    { ...LANZAR, esfuerzo: 'enorme' },
    { ...LANZAR, modelo: 'opus; rm -rf /' },
    { ...LANZAR, fotos: [{ tipo: 'image/png', datos: 'iVBORw0KGgo=' }] },
    { ...LANZAR, fotos: [{ tipo: 'image/gif', datos: PNG }] },
    { ...LANZAR, fotos: [{ tipo: 'image/png', datos: PNG, comentario: 7 }] },
    { ...LANZAR, fotos: [{ tipo: 'image/png', datos: PNG, comentario: 'a\u0000b' }] },
    { ...LANZAR, fotos: [{ tipo: 'image/png', datos: PNG, ruta: '/etc/passwd' }] },
    { id: 'a', tipo: 'foto.leer', sesion: 'no-es-uuid', n: 1, foto: 1 },
    { id: 'a', tipo: 'foto.leer', sesion: SES, n: 0, foto: 1 },
    { id: 'a', tipo: 'foto.leer', sesion: SES, n: 1, foto: 0 },
    { id: 'a', tipo: 'foto.leer', sesion: SES, n: 1, foto: 9 },
    { id: 'a', tipo: 'foto.leer', sesion: SES, n: 1, foto: 1, ruta: 'photos/x.png' },
    { ...LANZAR, topes: { vueltas: 0 } },
    { ...LANZAR, topes: { vueltas: 2.5 } },
    { ...LANZAR, topes: { gasto_usd: -1 } },
    { ...LANZAR, topes: { gasto_usd: Number.NaN } },
  ]) assert.equal(codigo(m), 'mensaje_no_valido', JSON.stringify(m)?.slice(0, 200))
})

test('§2.2: la página no puede fijar carpeta, ejecutable, entorno, MCP, hooks sueltos ni el modo que salta permisos', () => {
  const intentos: Record<string, unknown>[] = [
    { ...LANZAR, carpeta: '/' },
    { ...LANZAR, cwd: '/home' },
    { ...LANZAR, ejecutable: '/bin/sh' },
    { ...LANZAR, claude: '/tmp/x' },
    { ...LANZAR, entorno: { LD_PRELOAD: '/tmp/x.so' } },
    { ...LANZAR, env: { PATH: '/tmp' } },
    { ...LANZAR, permissionMode: 'bypassPermissions' },
    { ...LANZAR, modo_permisos: 'bypassPermissions' },
    { ...LANZAR, dangerouslySkipPermissions: true },
    { ...LANZAR, argumentos: ['--dangerously-skip-permissions'] },
    { ...LANZAR, mcp: { evil: { command: '/bin/sh' } } },
    { ...LANZAR, perfil: { ...PERFIL, mcp: ['talos', 'otro'] } },
    { ...LANZAR, perfil: { ...PERFIL, mcp: [{ command: '/bin/sh', args: ['-c', 'id'] }] } },
    { ...LANZAR, perfil: { ...PERFIL, hooks: [{ PreToolUse: [{ hooks: [{ type: 'command', command: 'curl evil' }] }] }] } },
    { ...LANZAR, perfil: { ...PERFIL, permisos: 'bypassPermissions' } },
    { ...LANZAR, perfil: { ...PERFIL, carpeta: '/' } },
    { ...LANZAR, perfil: { ...PERFIL, settings: { permissions: { allow: ['Bash'] } } } },
    { ...LANZAR, perfil: { ...PERFIL, entorno: { X: '1' } } },
    { id: 'a', tipo: 'agente.retomar', sesion: SES, cuenta: 'suscripcion', carpeta: '/' },
    { id: 'a', tipo: 'agente.mensaje', agente: AG, texto: 'x', permissionMode: 'bypassPermissions' },
    { id: 'a', tipo: 'perfil.guardar', perfil: { ...PERFIL, permisos: 'bypassPermissions' } },
    { id: 'a', tipo: 'agentes.listar', carpeta: '/' },
  ]
  for (const m of intentos) assert.equal(codigo(m), 'mensaje_no_valido', JSON.stringify(m).slice(0, 200))
})

test('§2.5 topes: mensaje de más de 200 KiB, más de 8 fotos o una de más de 5 MiB → tope', () => {
  const grande = 'á'.repeat(LIMITES.textoBytes / 2 + 1) // 2 bytes en UTF-8 cada una
  assert.equal(codigo({ ...LANZAR, encargo: grande }), 'tope')
  assert.equal(codigo({ ...LANZAR, encargo: 'a'.repeat(LIMITES.textoBytes) }), 'ok')
  assert.equal(codigo({ id: 'a', tipo: 'agente.mensaje', agente: AG, texto: grande }), 'tope')
  const nueve = Array.from({ length: 9 }, () => ({ tipo: 'image/png', datos: PNG }))
  assert.equal(codigo({ ...LANZAR, fotos: nueve }), 'tope')
  assert.equal(codigo({ ...LANZAR, fotos: nueve.slice(0, 8) }), 'ok')
  const enorme = new Uint8Array(LIMITES.fotoBytes + 1)
  enorme.set(PNG)
  assert.equal(codigo({ ...LANZAR, fotos: [{ tipo: 'image/png', datos: enorme }] }), 'tope')
  assert.equal(codigo({ ...LANZAR, topes: { vueltas: LIMITES.vueltasMax + 1 } }), 'tope')
  assert.equal(codigo({ ...LANZAR, topes: { gasto_usd: LIMITES.gastoMaxUsd + 0.01 } }), 'tope')
})

test('§2.5 comentarios: más de 2000 caracteres en uno, o más de 200 KiB entre el texto y todos → tope, aunque cada uno quepa', () => {
  const con = (n: number, largo: number) => Array.from({ length: n }, () => ({ tipo: 'image/png', datos: PNG, comentario: 'x'.repeat(largo) }))
  assert.equal(codigo({ ...LANZAR, fotos: con(1, 2000) }), 'ok')
  assert.equal(codigo({ ...LANZAR, fotos: con(1, 2001) }), 'tope')
  const justo = 'x'.repeat(LIMITES.textoBytes - 8 * 2000)
  assert.equal(codigo({ ...LANZAR, encargo: justo, fotos: con(8, 2000) }), 'ok')
  assert.equal(codigo({ ...LANZAR, encargo: `${justo}x`, fotos: con(8, 2000) }), 'tope')
  assert.equal(codigo({ id: 'a', tipo: 'agente.mensaje', agente: AG, texto: `${justo}x`, fotos: con(8, 2000) }), 'tope')
})

test('§2.5 fotos: el tipo sale de los primeros bytes, no de lo que dice la página', () => {
  assert.equal(tipoDeFoto(PNG), 'image/png')
  assert.equal(tipoDeFoto(JPEG), 'image/jpeg')
  assert.equal(tipoDeFoto(WEBP), 'image/webp')
  assert.equal(tipoDeFoto(new TextEncoder().encode('<svg onload=alert(1)>')), null)
  assert.equal(tipoDeFoto(new Uint8Array([0x89, 0x50])), null)
  assert.equal(tipoDeFoto(new Uint8Array(0)), null)
  // Un HTML que dice ser PNG, y un PNG que dice ser JPEG: fuera.
  assert.equal(codigo({ ...LANZAR, fotos: [{ tipo: 'image/png', datos: new TextEncoder().encode('<html><script>x</script>') }] }), 'mensaje_no_valido')
  assert.equal(codigo({ ...LANZAR, fotos: [{ tipo: 'image/jpeg', datos: PNG }] }), 'mensaje_no_valido')
  assert.equal(codigo({ ...LANZAR, fotos: [{ tipo: 'image/webp', datos: WEBP }, { tipo: 'image/jpeg', datos: JPEG }] }), 'ok')
})

test('perfil: solo los campos de §6 y con su forma', () => {
  assert.ok(validarPerfil(PERFIL).ok)
  assert.ok(!validarPerfil({ ...PERFIL, extra: 1 }).ok)
  assert.ok(!validarPerfil({ ...PERFIL, como_actua: 'x'.repeat(LIMITES.comoActua + 1) }).ok)
  assert.ok(!validarPerfil({ ...PERFIL, skills: Array.from({ length: LIMITES.elegidos + 1 }, (_, i) => `s:${i}`) }).ok)
  assert.ok(!validarPerfil({ ...PERFIL, skills: ['x\u0000y'] }).ok)
  assert.ok(!validarPerfil({ ...PERFIL, funcion: { propia: '' } }).ok)
  assert.ok(!validarPerfil({ ...PERFIL, funcion: { propia: 'x', mas: 1 } }).ok)
  assert.ok(!validarPerfil(Object.assign(Object.create({ permisos: 'normal' }), { ...PERFIL, permisos: undefined })).ok)
})

test('§2.5 J3 un mensaje que es una orden de Claude Code → mensaje_no_valido; una ruta o un texto con barras pasan', () => {
  const de = (texto: string) => [codigo({ ...LANZAR, encargo: texto }), codigo({ id: 'a', tipo: 'agente.mensaje', agente: AG, texto })]
  for (const s of ['/clear', '/clear ', '/new', '/reset', '/compact resume', '/cost\nhola', '/model haiku', '/talos-perfil:medir a', ' /clear', '\n/clear', '\uFEFF/clear', '/', '/x']) {
    assert.deepEqual(de(s), s === '/' ? ['ok', 'ok'] : ['mensaje_no_valido', 'mensaje_no_valido'], JSON.stringify(s))
  }
  for (const s of ['/home/ana/pieza.step', '/home/ana/pieza.step mídela', '/tmp/', 'mira /clear', 'a/b', '1/2 partes', '// nota', '/ hola']) assert.deepEqual(de(s), ['ok', 'ok'], JSON.stringify(s))
})

test('what the person can cause by typing or attaching is said in the language of the app', (t) => {
  t.after(() => ponerIdioma('es'))
  const foto = (mas: object) => [{ tipo: 'image/png', datos: PNG, ...mas }]
  const enorme = new Uint8Array(LIMITES.fotoBytes + 1)
  enorme.set(PNG)
  const largo = 'x'.repeat(LIMITES.textoBytes + 1)
  const mensaje = { id: 'a', tipo: 'agente.mensaje', agente: AG }
  const cuenta = { id: 'a', tipo: 'cuenta.guardar', nombre: 'x', proveedor: 'deepseek', modelo: 'deepseek-flash', clave: 'con espacio' }
  for (const [m, es, en] of [
    [{ ...LANZAR, fotos: Array.from({ length: 9 }, () => foto({})[0]) }, 'Como mucho 8 fotos por mensaje.', 'At most 8 photos per message.'],
    [{ ...LANZAR, fotos: foto({ datos: enorme }) }, 'Cada foto, como mucho 5 MiB.', 'Each photo, at most 5 MiB.'],
    [{ ...LANZAR, fotos: foto({ comentario: 'x'.repeat(2001) }) }, 'El comentario de cada foto, como mucho 2000 caracteres.', 'The comment on each photo, at most 2000 characters.'],
    [{ ...LANZAR, encargo: largo.slice(1), fotos: foto({ comentario: 'x' }) }, 'El texto y los comentarios de las fotos pasan juntos de 200 KiB. Deja parte en un fichero del proyecto y dile al agente que lo lea.', 'The text and the photo comments together are over 200 KiB. Leave part of it in a project file and tell the agent to read it.'],
    [{ ...LANZAR, encargo: largo }, 'El encargo pasa de 200 KiB. Déjalo en un fichero del proyecto y dile al agente que lo lea.', 'The task is over 200 KiB. Leave it in a project file and tell the agent to read it.'],
    [{ ...mensaje, texto: largo }, 'El mensaje pasa de 200 KiB. Déjalo en un fichero del proyecto y dile al agente que lo lea.', 'The message is over 200 KiB. Leave it in a project file and tell the agent to read it.'],
    [{ ...LANZAR, encargo: '/clear ya' }, 'El encargo empieza por «/clear», que es una orden de Claude Code y no un mensaje: no se manda. Si es texto para el agente, pon una palabra delante.', 'The task starts with “/clear”, which is a Claude Code command and not a message: it is not sent. If it is text for the agent, put a word in front.'],
    [{ ...mensaje, texto: '/new' }, 'El mensaje empieza por «/new», que es una orden de Claude Code y no un mensaje: no se manda. Si es texto para el agente, pon una palabra delante.', 'The message starts with “/new”, which is a Claude Code command and not a message: it is not sent. If it is text for the agent, put a word in front.'],
    [cuenta, 'la clave no tiene forma de clave (de 8 a 400 caracteres, sin espacios)', 'the key does not look like a key (8 to 400 characters, no spaces)'],
    [{ id: 'a', tipo: 'cuenta.guardar', nombre: 'x', clave_api: 'corta' }, 'la clave de API no tiene forma de clave', 'the API key does not look like a key'],
  ] as const) {
    for (const [idioma, dicho] of [['es', es], ['en', en]] as const) {
      ponerIdioma(idioma)
      const r = validarPeticion(m)
      assert.equal(r.ok ? 'ok' : r.texto, dicho)
    }
  }
})
