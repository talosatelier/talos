import { defineConfig } from '@playwright/test'

// Chromium sin pantalla. WebGL por SwiftShader (sin gráfica): solo para probar, las medidas van aparte.
export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  outputDir: '../../salidas/navegador',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  // A dos núcleos, con la GPU por software, la página se congela 5–17 s tras navegar, hasta que la GPU vacía su cola
  // (N-10; causa en `trasPrimeraImagen`): las pruebas esperan al estado (`trasPrimeraImagen`, que espera a eso) y los
  // plazos son de unas 5 veces lo medido, no de lo que tarda en un equipo libre.
  timeout: 120_000,
  expect: { timeout: 20_000 },
  reporter: [['list']],
  use: {
    browserName: 'chromium',
    headless: true,
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    // La página sigue al idioma del navegador: en español, que es lo que leen las pruebas (las de inglés lo cambian).
    locale: 'es-ES',
    launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] },
    trace: 'off',
    screenshot: 'off',
  },
})
