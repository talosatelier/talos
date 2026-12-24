import { defineConfig } from '@playwright/test'

// Las pruebas sobre el paquete ya construido (el AppImage), sin pantalla: las de este directorio y las de
// pruebas/electron/app.spec.ts lanzadas contra el paquete. Solo con TALOS_PACKAGE_EXECUTABLE=<AppImage> (lo pone
// `empaquetar.sh --test`); no entran en probar.sh ni en el CI: tardan y necesitan el paquete.
export default defineConfig({
  testDir: '..',
  testMatch: /(paquete\/[^/]+\.spec\.ts|electron\/app\.spec\.ts)$/,
  outputDir: '../../salidas/paquete-pruebas',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  // Drawn by software on a busy computer, the page now and then takes over 5 s (the default) to answer: 5.7 s measured, 1 of 20.
  expect: { timeout: 20_000 },
  reporter: [['list']],
})
