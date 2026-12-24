import { defineConfig } from '@playwright/test'

// La app de verdad (Electron) sin pantalla: plataforma «headless» de Chromium y WebGL por SwiftShader.
// No abre ninguna ventana en el escritorio del usuario.
export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  outputDir: '../../salidas/electron',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  // Drawn by software on a busy computer, the page now and then takes over 5 s (the default) to answer: 5.7 s measured, 1 of 20.
  expect: { timeout: 20_000 },
  reporter: [['list']],
})
