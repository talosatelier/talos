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
  reporter: [['list']],
})
