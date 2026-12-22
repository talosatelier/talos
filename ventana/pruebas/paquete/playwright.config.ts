import { defineConfig } from '@playwright/test'

// Las pruebas sobre el paquete ya construido (el AppImage), sin pantalla: las de este directorio y las de
// pruebas/electron/app.spec.ts lanzadas contra el paquete. Solo con TALOS_PAQUETE_EJECUTABLE=<AppImage> (lo pone
// `empaquetar.sh --probar`); no entran en probar.sh ni en el CI: tardan y necesitan el paquete.
export default defineConfig({
  testDir: '..',
  testMatch: /(paquete\/[^/]+\.spec\.ts|electron\/app\.spec\.ts)$/,
  outputDir: '../../salidas/paquete-pruebas',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  reporter: [['list']],
})
