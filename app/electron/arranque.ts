// Lo que el proceso principal decide sin tocar nada de fuera (se prueba sin Electron): argumentos, la línea de
// arranque del servidor, qué peticiones salen, qué fichero del paquete se sirve y la CSP.

import { createHash } from 'node:crypto'
import { isAbsolute, join, normalize, relative, resolve, sep } from 'node:path'
import { lista, t } from '../src/idioma/idioma.ts'

export const ORIGEN_PAGINA = 'talos://ventana'
export const FORMATO_ARRANQUE = 'talos-ventana-arranque/1'

export interface Opciones {
  proyecto: string | null
  estado: string | null
  servidor: string | null
  /** Tamaño del contenido de la ventana pedido con `--tamano 1920x1080` (para medidas y capturas). */
  tamano: { ancho: number; alto: number } | null
}

/** Lee `--proyecto`, `--estado`, `--servidor`, `--tamano` (con espacio o con `=`); el servidor también de TALOS_VENTANA_BIN. */
export function leerOpciones(argv: readonly string[], env: Readonly<Record<string, string | undefined>>): Opciones {
  const valores = new Map<string, string>()
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]!
    const m = /^--(proyecto|estado|servidor|tamano)(?:=(.*))?$/.exec(a)
    if (!m) continue
    let v = m[2]
    if (v === undefined) {
      const siguiente = argv[i + 1]
      // Una bandera sin valor no se come la bandera que la sigue.
      if (siguiente !== undefined && !siguiente.startsWith('--')) {
        v = siguiente
        i++
      }
    }
    if (v !== undefined && v !== '') valores.set(m[1]!, v)
  }
  let tamano: Opciones['tamano'] = null
  const mt = /^(\d{3,5})x(\d{3,5})$/.exec(valores.get('tamano') ?? '')
  if (mt) tamano = { ancho: Number(mt[1]), alto: Number(mt[2]) }
  const servidor = valores.get('servidor') ?? (env.TALOS_VENTANA_BIN && env.TALOS_VENTANA_BIN !== '' ? env.TALOS_VENTANA_BIN : null)
  return { proyecto: valores.get('proyecto') ?? null, estado: valores.get('estado') ?? null, servidor, tamano }
}

export interface LineaArranque {
  url: string
  clave: string
  version: string
  pid: number
  puerto: number
}

/** Valida la línea que escribe el servidor al estar listo (§1 del contrato). */
export function leerLineaArranque(linea: string): LineaArranque | { error: string } {
  let j: unknown
  try {
    j = JSON.parse(linea)
  } catch {
    return { error: t('principal.arranque.noLinea') }
  }
  if (!j || typeof j !== 'object') return { error: t('principal.arranque.noObjeto') }
  const o = j as Record<string, unknown>
  if (o.formato !== FORMATO_ARRANQUE) return { error: t('principal.arranque.formato', { formato: String(o.formato) }) }
  const url = typeof o.url === 'string' ? o.url : ''
  const m = /^http:\/\/127\.0\.0\.1:(\d{1,5})$/.exec(url)
  if (!m || Number(m[1]) < 1 || Number(m[1]) > 65535) return { error: t('principal.arranque.direccion') }
  if (typeof o.clave !== 'string' || !/^[0-9a-f]{64}$/.test(o.clave)) return { error: t('principal.arranque.clave') }
  if (typeof o.version !== 'string' || o.version === '') return { error: t('principal.arranque.version') }
  if (typeof o.pid !== 'number' || !Number.isInteger(o.pid) || o.pid <= 0) return { error: t('principal.arranque.proceso') }
  return { url, clave: o.clave, version: o.version, pid: o.pid, puerto: Number(m[1]) }
}

/** Solo salen las peticiones al propio paquete y al servicio (127.0.0.1 en su puerto). Todo lo demás se corta. */
export function peticionPermitida(url: string, puerto: number | null): boolean {
  let u: URL
  try {
    u = new URL(url)
  } catch {
    return false
  }
  if (u.protocol === 'talos:') return u.host === 'ventana'
  if (u.protocol === 'devtools:') return true
  if (u.protocol === 'http:' && puerto !== null) return u.hostname === '127.0.0.1' && u.port === String(puerto)
  return false
}

/** El fichero del paquete para una ruta de `talos://ventana/…`, o null si cae fuera de la carpeta de la página. */
export function ficheroDelPaquete(base: string, rutaUrl: string): string | null {
  let ruta: string
  try {
    ruta = decodeURIComponent(rutaUrl)
  } catch {
    return null
  }
  if (ruta.includes('\0') || ruta.includes('\\')) return null
  if (ruta === '/' || ruta === '') ruta = '/index.html'
  const pedido = normalize(ruta).replace(/^[/\\]+/, '')
  const final = resolve(base, pedido)
  const rel = relative(resolve(base), final)
  if (rel === '' || rel.startsWith('..') || isAbsolute(rel) || rel.split(sep).includes('..')) return null
  return final
}

const TIPOS = new Map<string, string>([
  ['html', 'text/html; charset=utf-8'], ['js', 'text/javascript; charset=utf-8'], ['css', 'text/css; charset=utf-8'],
  ['json', 'application/json'], ['jpeg', 'image/jpeg'], ['jpg', 'image/jpeg'], ['png', 'image/png'], ['svg', 'image/svg+xml'],
  ['woff2', 'font/woff2'], ['ico', 'image/x-icon'], ['txt', 'text/plain; charset=utf-8'],
])

export function tipoDeFichero(ruta: string): string {
  const ext = ruta.slice(ruta.lastIndexOf('.') + 1).toLowerCase()
  return TIPOS.get(ext) ?? 'application/octet-stream'
}

/** CSP de la página: sin unsafe-inline ni unsafe-eval; solo se habla con el servicio en su puerto. */
export function csp(puerto: number | null): string {
  return [
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self'",
    "font-src 'self'",
    `connect-src ${puerto !== null ? `http://127.0.0.1:${puerto}` : "'none'"}`,
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
  ].join('; ')
}

/** Lo que la página recibe en el `#` cuando no hay servicio. */
export function hashSinServicio(codigo: string, texto: string | null): string {
  const p = new URLSearchParams({ 'sin-servicio': codigo })
  if (texto) p.set('texto', texto.slice(0, 600))
  return `#${p.toString()}`
}

/** Últimos N caracteres de lo que el servidor dijo por stderr, en una línea llana. */
export function ultimoMensaje(stderr: string, max = 400): string | null {
  const ultimas = stderr.trim().split(/\r?\n/).filter((l) => l.trim() !== '').slice(-3).join(' ').trim()
  if (!ultimas) return null
  return ultimas.length > max ? `…${ultimas.slice(-max)}` : ultimas
}

/** El programa del servicio dentro de los recursos de la app empaquetada (`process.resourcesPath`). */
export const SERVICIO_EN_RECURSOS = 'talos-ventana'

/**
 * Qué servicio se lanza. El que se dé (`--servidor` o TALOS_VENTANA_BIN, ya en `dado`) manda siempre; si no, la app
 * empaquetada usa el de sus recursos; sin empaquetar, ninguno (la ventana pide la ruta, como hasta ahora).
 */
export function elegirServicio(dado: string | null, empaquetada: boolean, recursos: string): { ruta: string; deLaApp: boolean } | null {
  if (dado !== null) return { ruta: dado, deLaApp: false }
  if (!empaquetada || recursos === '') return null
  return { ruta: join(recursos, SERVICIO_EN_RECURSOS), deLaApp: true }
}

/** Lo que dice la ventana si no se puede lanzar el servicio que va dentro de la app empaquetada (`error` = errno). */
export function falloServicioPropio(error: string | undefined, ruta: string, mensaje: string): { codigo: 'sin_programa' | 'no_arranca'; texto: string } {
  const instalar = t('principal.servicio.reinstalar')
  if (error === 'ENOENT') return { codigo: 'sin_programa', texto: t('principal.servicio.falta', { ruta, instalar }) }
  if (error === 'EACCES') return { codigo: 'no_arranca', texto: t('principal.servicio.permiso', { ruta, instalar }) }
  return { codigo: 'no_arranca', texto: t('principal.servicio.noLanza', { ruta, mensaje }) }
}

/**
 * ¿Se pide quitar el aislamiento de Chromium? `--no-sandbox` como lo lee Chromium (uno o dos guiones, con o sin valor)
 * o ELECTRON_DISABLE_SANDBOX. El lanzador del AppImage de electron-builder lo añade solo si `unshare -Ur true` falla.
 */
export function pideSinAislamiento(argv: readonly string[], env: Readonly<Record<string, string | undefined>>): boolean {
  if ((env.ELECTRON_DISABLE_SANDBOX ?? '') !== '') return true
  return argv.some((a) => /^--?no-sandbox(=.*)?$/.test(a))
}

/**
 * Banderas de Chromium que quitan o rebajan el aislamiento de algún proceso (la página, el de dibujo, los hijos, o lo
 * lanzan a través de otro programa). Todas están como cadena en el ejecutable de Electron 45.6.1. Con cualquiera, la
 * app empaquetada no se abre. La lista sola no basta (siempre faltará alguna): antes de cargar nada se comprueba además
 * en positivo una página (`motivoSinAislamiento`); la lista es para decirlo antes y con su nombre.
 */
export const BANDERAS_SIN_AISLAMIENTO = [
  'no-sandbox', 'disable-seccomp-filter-sandbox', 'disable-namespace-sandbox', 'disable-setuid-sandbox', 'no-zygote',
  'no-zygote-sandbox', 'single-process', 'disable-gpu-sandbox', 'in-process-gpu', 'renderer-cmd-prefix', 'gpu-launcher',
  'utility-cmd-prefix', 'zygote-cmd-prefix', 'browser-subprocess-path', 'allow-sandbox-debugging',
] as const

/** Variables de entorno que hacen lo mismo (ELECTRON_DISABLE_SANDBOX pone --no-sandbox; la otra deja depurar los aislados). */
export const VARIABLES_SIN_AISLAMIENTO = ['ELECTRON_DISABLE_SANDBOX', 'CHROME_SANDBOX_DEBUGGING'] as const

/**
 * Lo que pide quitar o rebajar el aislamiento, como se escribió: `--bandera` o el nombre de la variable. `tiene` es
 * `app.commandLine.hasSwitch` (Chromium lee uno o dos guiones, con o sin valor, y nada tras `--`); además `--no-sandbox`
 * en cualquier sitio de `argv`, como hasta ahora.
 */
export function queQuitaElAislamiento(tiene: (bandera: string) => boolean, argv: readonly string[], env: Readonly<Record<string, string | undefined>>): string[] {
  const r: string[] = BANDERAS_SIN_AISLAMIENTO.filter((b) => tiene(b)).map((b) => `--${b}`)
  if (!r.includes('--no-sandbox') && pideSinAislamiento(argv, {})) r.unshift('--no-sandbox')
  for (const v of VARIABLES_SIN_AISLAMIENTO) if (env[v] !== undefined) r.push(v)
  return r
}

export interface Aislamiento {
  /** `Seccomp:` de /proc/<pid>/status: 2 = filtro seccomp-bpf puesto. */
  seccomp: number | null
  /** `NoNewPrivs:`: 1 = el proceso no puede ganar privilegios. */
  noNewPrivs: number | null
}

/** Lo que dice /proc/<pid>/status del aislamiento de un proceso (texto vacío o raro: null en los dos). */
export function leerAislamiento(status: string): Aislamiento {
  const campo = (k: string) => {
    const m = new RegExp(`^${k}:\\s*(\\d+)\\s*$`, 'm').exec(status)
    return m ? Number(m[1]) : null
  }
  return { seccomp: campo('Seccomp'), noNewPrivs: campo('NoNewPrivs') }
}

/**
 * La comprobación en positivo, con lo leído de /proc: la página con el filtro seccomp (2) y sin poder ganar privilegios
 * (1), y un proceso de dibujo aparte (si no, dibujaría el proceso principal, que no está aislado) que tampoco puede
 * ganarlos. Devuelve por qué no vale, en llano, o null si vale.
 */
export function motivoSinAislamiento(pagina: Aislamiento, dibujo: readonly Aislamiento[]): string | null {
  const n = (x: number | null) => (x === null ? t('principal.aisl.sinDato') : String(x))
  if (pagina.seccomp !== 2 || pagina.noNewPrivs !== 1) {
    return t('principal.aisl.pagina', { seccomp: n(pagina.seccomp), nnp: n(pagina.noNewPrivs) })
  }
  if (dibujo.length === 0) return t('principal.aisl.sinDibujo')
  const suelto = dibujo.find((d) => d.noNewPrivs !== 1)
  if (suelto) return t('principal.aisl.dibujo', { nnp: n(suelto.noNewPrivs) })
  return null
}

/**
 * `TALOS.AppImage preparar`, `talos revisar`…: en el paquete, si lo primero es una palabra suelta, es una orden de la
 * terminal (la atiende el `talos` de los recursos, D-149) y no se abre la ventana. Devuelve sus argumentos, o null.
 * `--no-sandbox` no cuenta: lo añade el lanzador del AppImage.
 */
export function ordenDeTerminal(argv: readonly string[], empaquetada: boolean): string[] | null {
  const args = argv.slice(1).filter((a) => a !== '--no-sandbox')
  return empaquetada && /^[a-z][a-z_-]*$/.test(args[0] ?? '') ? args : null
}

/** El entorno para lo que sale del AppImage: sin las carpetas de su montaje, que se desmonta al acabar. */
export function entornoSinMontaje(env: Readonly<Record<string, string | undefined>>): Record<string, string | undefined> {
  const montaje = env.APPDIR
  const limpio = { ...env }
  if (!montaje) return limpio
  for (const v of ['PATH', 'LD_LIBRARY_PATH', 'XDG_DATA_DIRS']) {
    const queda = (env[v] ?? '').split(':').filter((d) => d !== '' && d !== montaje && !d.startsWith(`${montaje}/`)).join(':')
    if (queda) limpio[v] = queda
    else delete limpio[v]
  }
  return limpio
}

/** `TALOS.AppImage --perfil-apparmor` escribe el perfil de AppArmor para la ruta del AppImage y sale. */
export const BANDERA_PERFIL = '--perfil-apparmor'

export function pidePerfilApparmor(argv: readonly string[]): boolean {
  return argv.includes(BANDERA_PERFIL)
}

/** Un perfil por ruta (como hace /etc/apparmor.d: un fichero por perfil), para que dos AppImage no se pisen. */
export function nombrePerfilAppImage(ruta: string): string {
  return `talos-appimage-${createHash('sha256').update(ruta, 'utf8').digest('hex').slice(0, 10)}`
}

/**
 * El perfil que deja al AppImage de `ruta` (y a lo que lanza: su AppRun, Electron y el servicio, que se quedan en él al
 * no haber otro perfil para ellos) crear espacios de nombres de usuario, que es lo que Ubuntu 24.04 restringe y lo que
 * necesita el aislamiento de Chromium. `flags=(unconfined)`: no limita nada más; es la forma del perfil que trae el .deb.
 * Probado a mano en Ubuntu 24.04.5 (`kernel.apparmor_restrict_unprivileged_userns = 1`).
 */
export function perfilApparmor(ruta: string): { nombre: string; texto: string } | { error: string } {
  if (ruta === '') return { error: 'The path of the AppImage is not known (APPIMAGE is missing): --perfil-apparmor only works when launching the file TALOS….AppImage.' }
  if (!isAbsolute(ruta)) return { error: `The path of the AppImage is not absolute: ${ruta}` }
  if (/[\u0000-\u001f\u007f]/.test(ruta)) return { error: 'The path of the AppImage has control characters (line breaks, tabs…): move it to a folder with a normal name.' }
  // Dentro de las comillas, AppArmor lee \ y " como escapes y * ? [ ] { } ^ como comodines: van escapados.
  const enPerfil = ruta.replace(/[\\"*?[\]{}^]/g, (c) => `\\${c}`)
  const nombre = nombrePerfilAppImage(ruta)
  const texto = [
    'abi <abi/4.0>,',
    'include <tunables/global>',
    '',
    '# From TALOS: lets the AppImage at this path use the Chromium sandbox.',
    `profile ${nombre} "${enPerfil}" flags=(unconfined) {`,
    '  userns,',
    '}',
    '',
  ].join('\n')
  return { nombre, texto }
}

const enComillasSimples = (s: string) => `'${s.replace(/'/g, `'\\''`)}'`

/**
 * La orden, en una línea, que instala el perfil del AppImage de `ruta`. Lleva dentro el texto del perfil (`printf`, una
 * línea por argumento): lo que carga el administrador es lo que se ve y se pega, y no se ejecuta nada de esa ruta (un
 * programa del usuario podría cambiar el fichero entre el aviso y el pegado). Se carga desde un temporal y solo si
 * AppArmor lo acepta se deja en /etc/apparmor.d (para que siga tras reiniciar); el temporal se borra. Null si la ruta
 * no vale para un perfil (`perfilApparmor`).
 */
export function ordenPerfilAppImage(ruta: string): string | null {
  const perfil = perfilApparmor(ruta)
  if ('error' in perfil) return null
  const lineas = perfil.texto.replace(/\n$/, '').split('\n')
  return `printf '%s\\n' ${lineas.map(enComillasSimples).join(' ')} | sudo sh -c 'f=$(mktemp) && cat > "$f" && [ -s "$f" ] && ` +
    `apparmor_parser -r "$f" && install -m 644 "$f" /etc/apparmor.d/${perfil.nombre}; e=$?; rm -f "$f"; exit $e'`
}

/** Lo que el aviso del AppImage mira del equipo antes de decir por qué no se abre y qué salidas hay. */
export interface Equipo {
  /** `unshare -Ur true` sale bien: el equipo sí deja crear espacios de nombres (el --no-sandbox no lo puso el lanzador). */
  espaciosDeNombres: boolean
  /** /proc/sys/kernel/apparmor_restrict_unprivileged_userns es 1 (Ubuntu 24.04 de serie): lo restringe AppArmor. */
  appArmorRestringe: boolean
  /** Hay `apt` para instalar el .deb. */
  apt: boolean
  /** Hay `apparmor_parser` para cargar un perfil. */
  apparmorParser: boolean
}

export interface AvisoSinAislamiento {
  titulo: string
  mensaje: string
  detalle: string
  /** Lo que se puede copiar desde el aviso, en el orden en que se recomienda. */
  ordenes: { boton: string; hecho: string; orden: string }[]
}

/**
 * Lo que se enseña (en una ventana, si hay pantalla; siempre en la salida de errores) cuando TALOS no se abre por
 * faltarle el aislamiento de Chromium. `quita`: lo que lo pidió en la línea de órdenes (`queQuitaElAislamiento`);
 * `motivo`: por qué no pasó la comprobación en positivo (`motivoSinAislamiento`), si se llegó a ella; `equipo`: lo que se
 * miró del equipo (solo hace falta para el AppImage con --no-sandbox).
 */
export function avisoSinAislamiento({ appimage, version, quita, motivo, equipo }: {
  appimage: string | null; version: string; quita: readonly string[]; motivo: string | null; equipo: Equipo | null
}): AvisoSinAislamiento {
  const titulo = t('principal.aisl.titulo')
  if (motivo !== null) {
    return { titulo, mensaje: t('principal.aisl.paginaMensaje'), detalle: t('principal.aisl.paginaDetalle', { motivo }), ordenes: [] }
  }
  // El lanzador del AppImage pone --no-sandbox (y solo eso) cuando el equipo no deja crear espacios de nombres.
  if (!appimage || quita.length !== 1 || quita[0] !== '--no-sandbox' || !equipo || equipo.espaciosDeNombres) {
    const dichas = quita.map((q) => (q.startsWith('-') ? q : t('principal.aisl.variable', { q })))
    return { titulo, mensaje: t('principal.aisl.lanzado'), detalle: t('principal.aisl.lanzadoDetalle', { n: quita.length, dichas: lista(dichas) }), ordenes: [] }
  }
  const deb = `TALOS-${version}-amd64.deb`
  const ordenDeb = `sudo apt install ./${deb}`
  // El perfil solo ayuda si lo que restringe es AppArmor; el .deb, si hay apt.
  const ordenPerfil = equipo.appArmorRestringe && equipo.apparmorParser ? ordenPerfilAppImage(appimage) : null
  const ordenes: AvisoSinAislamiento['ordenes'] = []
  const partes = [t('principal.aisl.explica', { porque: t(equipo.appArmorRestringe ? 'principal.aisl.apparmor' : 'principal.aisl.noDeja') })]
  if (equipo.apt) {
    ordenes.push({ boton: t('principal.aisl.copiarDeb'), hecho: t('principal.aisl.copiadaDeb'), orden: ordenDeb })
    partes.push(t('principal.aisl.deb', {
      n: ordenes.length, instalar: t(ordenPerfil ? 'principal.aisl.recomendada' : 'principal.aisl.instalar'), deb,
      permiso: equipo.appArmorRestringe ? t('principal.aisl.permisoOpt') : '', orden: ordenDeb,
    }))
  }
  if (ordenPerfil) {
    ordenes.push({ boton: t('principal.aisl.copiarAppImage'), hecho: t('principal.aisl.copiadaAppImage'), orden: ordenPerfil })
    partes.push(t('principal.aisl.appimage', { n: ordenes.length, orden: ordenPerfil }))
  }
  partes.push(t(ordenes.length === 0 ? 'principal.aisl.pideAdmin' : ordenes.length === 1 ? 'principal.aisl.unaOrden' : 'principal.aisl.dosOrdenes'))
  return {
    titulo,
    mensaje: t('principal.aisl.equipoMensaje'),
    detalle: partes.join('\n\n'),
    ordenes,
  }
}
