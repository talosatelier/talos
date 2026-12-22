// Los iconos del paquete (NxN.png) a partir de marca/talos-icono.jpeg, con el propio Electron (nativeImage), sin
// herramientas de imagen aparte. Se lanza sin pantalla desde empaquetar.sh:
//
//   electron paquete/iconos.cjs --ozone-platform=headless <jpeg> <carpeta de salida>
//
// Sale con 0 si escribió todos; con 1 y un mensaje si no pudo leer la imagen.
const { app, nativeImage } = require('electron')
const { mkdirSync, mkdtempSync, rmSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')

const TAMANOS = [16, 32, 48, 64, 128, 256, 512]
const [entrada, salida] = process.argv.slice(-2)
// Nada de la carpeta de datos de Electron en la del usuario.
const datos = mkdtempSync(join(tmpdir(), 'talos-iconos-'))
app.setPath('userData', datos)

app.whenReady().then(() => {
  let codigo = 0
  try {
    const imagen = nativeImage.createFromPath(entrada)
    if (imagen.isEmpty()) throw new Error(`no se pudo leer la imagen ${entrada}`)
    mkdirSync(salida, { recursive: true })
    for (const n of TAMANOS) writeFileSync(join(salida, `${n}x${n}.png`), imagen.resize({ width: n, height: n, quality: 'best' }).toPNG())
    console.log(`iconos: ${TAMANOS.map((n) => `${n}x${n}`).join(', ')} en ${salida}`)
  } catch (e) {
    console.error(`iconos: ${e.message}`)
    codigo = 1
  }
  rmSync(datos, { recursive: true, force: true })
  app.exit(codigo)
})
