// Las licencias de los paquetes de npm que van dentro de la app: de cada uno, el texto de sus ficheros de licencia. Qué
// paquetes son no sale de una lista escrita a mano, sino de lo que Vite metió de verdad en dist/ (`paquetesDentro`, que
// llama pruebas/herramientas/construir.mjs) más las dependencias que no son de desarrollo de package-lock.json (por si algo
// entrara sin que Vite lo diga, como un @import de CSS).
//
//   node paquete/licencias-npm.mjs <dist/npm-dentro.json> <fichero de salida> [<otro paquete>…]
//
// <otro paquete>: uno que pone algo suyo en el paquete sin pasar por Vite (electron-builder: el AppRun y los guiones del
// .deb). Sale con 1, diciendo cuál, si de alguno no hay texto de licencia: sin él no se puede repartir.
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const ES_LICENCIA = /^(licen[cs]e|copying|notice|unlicense|copyright)([-._].*)?$/i
const DE_NPM = /^(.*(?:^|\/)node_modules\/((?:@[^/]+\/)?[^/]+))\//

/** Los ficheros de licencia de `dir` (sin entrar en sus carpetas). */
const licenciasEn = (dir) => readdirSync(dir, { withFileTypes: true }).filter((e) => e.isFile() && ES_LICENCIA.test(e.name)).map((e) => e.name).sort()

/**
 * Los ficheros de npm que hay en lo que devuelve `build` de Vite, por paquete: { [carpeta desde raiz]: [fichero…] }. Lo que
 * el propio empaquetador añade («\0rolldown/runtime.js») cuenta como suyo.
 */
export function paquetesDentro(salidas, raiz) {
  const r = {}
  for (const s of salidas.flat().flatMap((x) => x.output)) {
    for (const id of s.type === 'chunk' ? s.moduleIds : s.originalFileNames) {
      const limpio = id.startsWith('\0') ? join(raiz, 'node_modules', id.slice(1)) : resolve(raiz, id.split('?')[0])
      const desde = limpio.startsWith(raiz + sep) ? limpio.slice(raiz.length + 1).split(sep).join('/') : limpio
      const m = DE_NPM.exec(desde)
      if (m) (r[m[1]] ??= []).push(desde.slice(m[1].length + 1))
    }
  }
  return Object.fromEntries(Object.entries(r).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => [k, [...new Set(v)].sort()]))
}

/** Las carpetas de package-lock.json que se instalan sin las de desarrollo. */
export function deProduccion(lock) {
  return Object.entries(lock.packages).filter(([k, v]) => k !== '' && !v.dev && !v.devOptional && !v.link).map(([k]) => k)
}

/**
 * El texto de cada paquete de `dentro` (lo de `paquetesDentro`): los ficheros de licencia de su carpeta y los que haya más
 * cerca de lo que se usa de él (las letras Selawik llevan la suya, OFL, dentro de fluorokit, que es MIT). `faltan`: los que
 * no traen ninguno.
 */
export function textosDeLicencia(dentro, raiz) {
  const partes = []
  const faltan = []
  for (const [carpeta, ficheros] of Object.entries(dentro)) {
    const dir = join(raiz, carpeta)
    const nombre = existsSync(join(dir, 'package.json')) ? JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8')) : null
    const dirs = new Set([''])
    for (const f of ficheros) for (let d = dirname(f); d !== '.'; d = dirname(d)) dirs.add(d)
    const textos = [...dirs].sort().filter((d) => existsSync(join(dir, d))).flatMap((d) => licenciasEn(join(dir, d)).map((f) => join(d, f)))
    const quien = nombre ? `${nombre.name} ${nombre.version}` : carpeta
    if (textos.length === 0) {
      faltan.push(quien)
      continue
    }
    partes.push([
      '='.repeat(100), quien, `package.json: ${typeof nombre?.license === 'string' ? nombre.license : '(no license field)'}`, '='.repeat(100),
      ...textos.map((f) => `--- ${f} ---\n${readFileSync(join(dir, f), 'utf8').trimEnd()}\n`),
    ].join('\n'))
  }
  return { partes, faltan }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [lista, salida, ...otros] = process.argv.slice(2)
  if (!lista || !salida) {
    console.error('uso: node paquete/licencias-npm.mjs <dist/npm-dentro.json> <fichero de salida> [<otro paquete>…]')
    process.exit(2)
  }
  const raiz = resolve(dirname(fileURLToPath(import.meta.url)), '..')
  const dentro = JSON.parse(readFileSync(lista, 'utf8'))
  for (const k of [...deProduccion(JSON.parse(readFileSync(join(raiz, 'package-lock.json'), 'utf8'))), ...otros.map((o) => `node_modules/${o}`)]) dentro[k] ??= []
  const { partes, faltan } = textosDeLicencia(dentro, raiz)
  if (faltan.length) {
    console.error(`licencias: sin texto de licencia en su paquete de npm, no se puede repartir: ${faltan.join(', ')}`)
    process.exit(1)
  }
  writeFileSync(salida, `Licences of the npm packages inside the TALOS app (${partes.length}). Each one with the text of the licence files it ships.\n\n${partes.join('\n')}\n`)
  console.log(`licencias de npm: ${partes.length} paquetes en ${salida}`)
}
