// Construye la página (dist/pagina) y el proceso principal + preload de Electron (dist/electron).
import { copyFileSync, mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import { paquetesDentro } from '../../paquete/licencias-npm.mjs'

const raiz = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
process.chdir(raiz)
const pagina = await build({ configFile: join(raiz, 'vite.config.ts'), logLevel: 'warn' })
const electron = await build({ configFile: join(raiz, 'vite.electron.config.ts'), logLevel: 'warn' })
mkdirSync(join(raiz, 'dist', 'electron'), { recursive: true })
copyFileSync(join(raiz, '..', 'brand', 'talos-icono.jpeg'), join(raiz, 'dist', 'electron', 'talos-icono.jpeg'))
// Las letras van en la página como ficheros de sus paquetes de npm; su licencia (OFL-1.1) va al lado, como pide la
// propia licencia al repartirlas.
const licencias = join(raiz, 'dist', 'pagina', 'licencias')
mkdirSync(licencias, { recursive: true })
copyFileSync(join(raiz, 'node_modules', 'fluorokit', 'dist', 'fonts', 'selawik', 'LICENSE.txt'), join(licencias, 'selawik-OFL.txt'))
copyFileSync(join(raiz, 'node_modules', '@fontsource', 'jetbrains-mono', 'LICENSE'), join(licencias, 'jetbrains-mono-OFL.txt'))
// Qué paquetes de npm han quedado dentro: empaquetar.sh pone la licencia de cada uno (no va en el app.asar).
writeFileSync(join(raiz, 'dist', 'npm-dentro.json'), `${JSON.stringify(paquetesDentro([pagina, electron], raiz), null, 1)}\n`)
console.log('construido: dist/pagina y dist/electron')
