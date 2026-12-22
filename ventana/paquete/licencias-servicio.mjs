// Las licencias de los crates que van compilados dentro de los programas del paquete (dependencias normales y de
// construcción para x86_64-unknown-linux-gnu, sin las de pruebas), leídas del fichero de licencia que trae cada
// paquete publicado (D-016), no del campo `license` de su Cargo.toml (que solo se apunta al lado).
//
//   node paquete/licencias-servicio.mjs <carpeta nucleo/> <fichero de salida> <programa>…
//
// Un crate de fuera del repo que no trae ningún fichero de licencia lleva el que se leyó en su repositorio, en el commit del
// que salió (LEIDAS, abajo); si no está ahí, se sale con 1 diciendo cuál: sin su texto no se puede repartir (D-016).
import { execFileSync } from 'node:child_process'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Los crates publicados sin su licencia, con el texto leído a mano en su repositorio (textos-de-licencias/crates/) en el
 * commit que dice el `.cargo_vcs_info.json` del propio crate. Va por versión: con otra, se vuelve a leer.
 */
const LEIDAS = {
  'jsonschema-regex 0.63.2': { fichero: 'jsonschema-4e9ce22-LICENSE.txt', de: 'https://github.com/Stranger6667/jsonschema/blob/4e9ce220e6f0213bd05489663bbdc355037be6e6/LICENSE' },
  'jsonschema-value 0.63.2': { fichero: 'jsonschema-4e9ce22-LICENSE.txt', de: 'https://github.com/Stranger6667/jsonschema/blob/4e9ce220e6f0213bd05489663bbdc355037be6e6/LICENSE' },
  'uuid-simd 0.8.0': { fichero: 'simd-d74c030-LICENSE.txt', de: 'https://github.com/Nugine/simd/blob/d74c030d9dc4f3cae02146d1f497ff62726ef09a/LICENSE' },
  'vsimd 0.8.0': { fichero: 'simd-d74c030-LICENSE.txt', de: 'https://github.com/Nugine/simd/blob/d74c030d9dc4f3cae02146d1f497ff62726ef09a/LICENSE' },
}
const TEXTOS = join(dirname(fileURLToPath(import.meta.url)), 'textos-de-licencias', 'crates')

const [nucleo, salida, ...programas] = process.argv.slice(2)
if (!nucleo || !salida || !programas.length) {
  console.error('uso: node paquete/licencias-servicio.mjs <carpeta nucleo/> <fichero de salida> <programa>…')
  process.exit(2)
}
const meta = JSON.parse(execFileSync('cargo', ['metadata', '--format-version', '1', '--locked', '--offline', '--filter-platform', 'x86_64-unknown-linux-gnu'], { cwd: nucleo, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }))
const paquetes = new Map(meta.packages.map((p) => [p.id, p]))
const nodos = new Map(meta.resolve.nodes.map((n) => [n.id, n]))
const raices = programas.map((n) => meta.packages.find((p) => p.name === n && meta.workspace_members.includes(p.id))?.id)
if (raices.includes(undefined)) {
  console.error(`licencias: alguno de ${programas.join(', ')} no está en el workspace`)
  process.exit(1)
}
const vistos = new Set(raices)
const cola = [...raices]
while (cola.length) {
  const n = nodos.get(cola.shift())
  for (const d of n?.deps ?? []) {
    if (!d.dep_kinds.some((k) => k.kind !== 'dev')) continue
    if (!vistos.has(d.pkg)) {
      vistos.add(d.pkg)
      cola.push(d.pkg)
    }
  }
}
const DEL_REPO = new Set(meta.workspace_members)
const ES_LICENCIA = /^(licen[cs]e|copying|notice|unlicense|copyright)([-._].*)?$/i
const partes = []
const sinFichero = []
const lista = [...vistos].map((id) => paquetes.get(id)).sort((a, b) => a.name.localeCompare(b.name) || a.version.localeCompare(b.version))
for (const p of lista) {
  if (DEL_REPO.has(p.id)) continue
  const dir = dirname(p.manifest_path)
  const ficheros = readdirSync(dir).filter((f) => ES_LICENCIA.test(f)).sort()
  const leida = ficheros.length === 0 ? LEIDAS[`${p.name} ${p.version}`] : undefined
  if (ficheros.length === 0 && !leida) {
    sinFichero.push(`${p.name} ${p.version} (${p.license ?? 'sin campo license'}; ${p.repository ?? 'sin repositorio'})`)
    continue
  }
  partes.push([
    '='.repeat(100),
    `${p.name} ${p.version}`,
    `Cargo.toml: ${p.license ?? '(no license field)'}${p.license_file ? ` (license-file: ${p.license_file})` : ''}`,
    ficheros.length
      ? `Licence files: ${ficheros.join(', ')}`
      : `The published package ships no licence file; this one was read at ${leida.de}`,
    '='.repeat(100),
    ...(leida ? [`--- LICENSE ---\n${readFileSync(join(TEXTOS, leida.fichero), 'utf8').trimEnd()}\n`] : []),
    ...ficheros.map((f) => `--- ${f} ---\n${readFileSync(join(dir, f), 'utf8').trimEnd()}\n`),
  ].join('\n'))
}
if (sinFichero.length) {
  console.error(`licencias: sin texto de licencia en su paquete, no se puede repartir (léelo en su repositorio y apúntalo en LEIDAS): ${sinFichero.join('; ')}`)
  process.exit(1)
}
const propios = lista.filter((p) => DEL_REPO.has(p.id)).map((p) => `${p.name} ${p.version}`)
const cabecera = [
  `Licences of the crates compiled into the TALOS programs: ${programas.join(', ')}.`,
  `From the TALOS repository itself (MIT, see TALOS-LICENSE.txt): ${propios.join(', ')}.`,
  `From others: ${lista.length - propios.length} crates, each one with the text of its licence files. The Rust standard library, in rust-standard-library.html.`,
  '',
].join('\n')
writeFileSync(salida, `${cabecera}\n${partes.join('\n')}\n`)
console.log(`licencias del servicio: ${lista.length - propios.length} crates de fuera en ${salida}`)
