// La página (src/) se construye en dist/pagina con rutas relativas: Electron la sirve por talos://ventana/.
import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

const paquete = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')) as { version: string }

export default defineConfig({
  base: './',
  define: { __VERSION_VENTANA__: JSON.stringify(paquete.version) },
  oxc: { jsx: { runtime: 'automatic', importSource: 'react' } },
  build: {
    outDir: 'dist/pagina',
    emptyOutDir: true,
    // Nada en línea (data:): la CSP solo deja cargar del propio paquete.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    target: 'chrome140',
    sourcemap: false,
    reportCompressedSize: false,
    chunkSizeWarningLimit: 2000,
  },
})
