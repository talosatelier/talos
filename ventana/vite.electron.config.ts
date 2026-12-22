// El proceso principal, el preload, el proceso que comprueba carpetas, el de las pruebas previas de una simulación, el relevo de permisos
// de los agentes, el motor de TALOS (`motor/motor.ts`) y su vigía: ficheros CommonJS en dist/electron (electron queda fuera).
import { defineConfig } from 'vite'

export default defineConfig({
  build: {
    ssr: true,
    outDir: 'dist/electron',
    emptyOutDir: true,
    target: 'node22',
    sourcemap: false,
    minify: false,
    reportCompressedSize: false,
    rolldownOptions: {
      input: { main: 'electron/main.ts', preload: 'electron/preload.ts', comprobar: 'electron/comprobar.ts', cadena: 'electron/cadena-proceso.ts', relevo: 'electron/lanzador/relevo.ts', aparte: 'electron/lanzador/aparte-proceso.ts', motor: 'electron/motor/motor.ts', vigia: 'electron/lanzador/vigia.ts' },
      external: ['electron', /^node:/],
      output: { format: 'cjs', entryFileNames: '[name].cjs', chunkFileNames: '[name].cjs' },
    },
  },
})
