// `empaquetar.sh --instalar-local` y `--desinstalar-local`, siempre con un prefijo temporal y con HOME y XDG_* también
// temporales: nada de esto puede tocar el ~/.local ni el ~/.config de quien prueba. Usan el AppImage ya construido de
// salidas/paquete/ (el mismo que da `empaquetar.sh --probar` en TALOS_PAQUETE_EJECUTABLE).
import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { EJECUTABLE, expect, RAIZ, test } from '../electron/ayuda.ts'

test.skip(!EJECUTABLE?.endsWith('.AppImage'), 'sin TALOS_PAQUETE_EJECUTABLE=<AppImage> (lo da `empaquetar.sh --probar`)')

const GUION = join(RAIZ, 'empaquetar.sh')
const TAMANOS = ['16x16', '32x32', '48x48', '64x64', '128x128', '256x256', '512x512']
const sha256 = (f: string) => createHash('sha256').update(readFileSync(f)).digest('hex')

/** Corre empaquetar.sh con HOME y XDG_* dentro de `carpeta` y desde otra carpeta de trabajo. */
function guion(carpeta: string, ...args: string[]) {
  const casa = join(carpeta, 'casa')
  const cwd = join(carpeta, 'otra carpeta')
  mkdirSync(casa, { recursive: true })
  mkdirSync(cwd, { recursive: true })
  const r = spawnSync('bash', [GUION, ...args], {
    cwd,
    encoding: 'utf8',
    env: { ...process.env, HOME: casa, XDG_CONFIG_HOME: join(casa, '.config'), XDG_DATA_HOME: join(casa, '.local', 'share') },
  })
  return { codigo: r.status, salida: `${r.stdout}${r.stderr}` }
}

function ficheros(dir: string): string[] {
  if (!existsSync(dir)) return []
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((e) => e.isFile())
    .map((e) => join(e.parentPath, e.name).slice(dir.length + 1))
    .sort()
}

test('instalar sin administrador bajo un prefijo con espacios y eñes: el AppImage, los iconos y una entrada de menú válida', async ({ carpeta }) => {
  const p = join(carpeta, 'prefijo con año ñ')
  const r = guion(carpeta, '--instalar-local', '--prefijo', p)
  expect(r.codigo, r.salida).toBe(0)
  const destino = join(p, 'bin', 'TALOS.AppImage')
  expect(ficheros(p)).toEqual(
    ['bin/TALOS.AppImage', 'share/applications/talos.desktop', ...TAMANOS.map((t) => `share/icons/hicolor/${t}/apps/talos.png`)].sort(),
  )
  expect(sha256(destino)).toBe(sha256(EJECUTABLE!))
  expect(statSync(destino).mode & 0o777).toBe(0o755)
  const escritorio = readFileSync(join(p, 'share', 'applications', 'talos.desktop'), 'utf8')
  expect(escritorio).toContain(`Exec="${destino}"\n`)
  expect(escritorio).toContain(`Icon=${join(p, 'share/icons/hicolor/512x512/apps/talos.png')}\n`)
  expect(escritorio).toContain('Categories=Graphics;3DGraphics;Engineering;\n')
  expect(escritorio).not.toContain('no-sandbox')
  if (spawnSync('sh', ['-c', 'command -v desktop-file-validate']).status === 0) {
    execFileSync('desktop-file-validate', [join(p, 'share', 'applications', 'talos.desktop')])
  }
  // Nada fuera del prefijo: ni en el HOME de la prueba.
  expect(ficheros(join(carpeta, 'casa'))).toEqual([])
  // Instalar otra vez encima vale y deja lo mismo.
  const otra = guion(carpeta, '--instalar-local', '--prefijo', p)
  expect(otra.codigo, otra.salida).toBe(0)
  expect(ficheros(p)).toHaveLength(2 + TAMANOS.length)
})

test('desinstalar quita solo lo que puso: ni otras entradas de menú ni los ajustes del usuario', async ({ carpeta }) => {
  const p = join(carpeta, 'prefijo')
  expect(guion(carpeta, '--instalar-local', '--prefijo', p).codigo).toBe(0)
  writeFileSync(join(p, 'share', 'applications', 'otra.desktop'), '[Desktop Entry]\nName=Otra\nType=Application\nExec=otra\n')
  const ajustes = join(carpeta, 'casa', '.config', 'TALOS')
  mkdirSync(ajustes, { recursive: true })
  writeFileSync(join(ajustes, 'ajustes.json'), '{}')
  const r = guion(carpeta, '--desinstalar-local', '--prefijo', p)
  expect(r.codigo, r.salida).toBe(0)
  expect(ficheros(p)).toEqual(['share/applications/otra.desktop'])
  expect(ficheros(join(carpeta, 'casa'))).toEqual(['.config/TALOS/ajustes.json'])
  const otra = guion(carpeta, '--desinstalar-local', '--prefijo', p)
  expect(otra.codigo, otra.salida).toBe(0)
  expect(otra.salida).toContain('nothing from TALOS was installed')
})

test('una entrada talos.desktop que no puso el guion no se desinstala: sale con 1 y no toca nada', async ({ carpeta }) => {
  const p = join(carpeta, 'prefijo')
  expect(guion(carpeta, '--instalar-local', '--prefijo', p).codigo).toBe(0)
  const escritorio = join(p, 'share', 'applications', 'talos.desktop')
  writeFileSync(escritorio, readFileSync(escritorio, 'utf8').replace(/^X-TALOS-Instalado-Por=.*\n/m, ''))
  const antes = ficheros(p)
  const r = guion(carpeta, '--desinstalar-local', '--prefijo', p)
  expect(r.codigo, r.salida).toBe(1)
  expect(r.salida).toContain('was not put there by this script')
  expect(ficheros(p)).toEqual(antes)
})

test('una entrada talos.desktop que no puso el guion no se pisa al instalar: sale con 1 y no copia nada', async ({ carpeta }) => {
  const p = join(carpeta, 'prefijo')
  const escritorio = join(p, 'share', 'applications', 'talos.desktop')
  mkdirSync(join(p, 'share', 'applications'), { recursive: true })
  const ajena = '[Desktop Entry]\nName=Talos de otro\nType=Application\nExec=/opt/otro/talos\n'
  writeFileSync(escritorio, ajena)
  const r = guion(carpeta, '--instalar-local', '--prefijo', p)
  expect(r.codigo, r.salida).toBe(1)
  expect(r.salida).toContain('was not put there by this script')
  expect(readFileSync(escritorio, 'utf8')).toBe(ajena)
  expect(ficheros(p)).toEqual(['share/applications/talos.desktop'])
})

test('si copiar el AppImage se corta, no queda un TALOS.AppImage a medias (ni el de antes estropeado)', async ({ carpeta }) => {
  const p = join(carpeta, 'prefijo')
  expect(guion(carpeta, '--instalar-local', '--prefijo', p).codigo).toBe(0)
  const destino = join(p, 'bin', 'TALOS.AppImage')
  const antes = sha256(destino)
  // Un `install` que escribe la mitad y falla, delante en el PATH (como un disco que se llena a media copia).
  const bin = join(carpeta, 'bin-falso')
  mkdirSync(bin)
  writeFileSync(join(bin, 'install'), [
    '#!/bin/bash',
    'origen="${@: -2:1}"; destino="${@: -1}"',
    'case "$origen" in *.AppImage) mkdir -p "$(dirname "$destino")"; head -c 1000000 "$origen" > "$destino"; exit 1;; esac',
    'exec /usr/bin/install "$@"',
    '',
  ].join('\n'), { mode: 0o755 })
  const casa = join(carpeta, 'casa')
  const r = spawnSync('bash', [GUION, '--instalar-local', '--prefijo', p], {
    cwd: join(carpeta, 'otra carpeta'), encoding: 'utf8',
    env: { ...process.env, PATH: `${bin}:${process.env.PATH}`, HOME: casa, XDG_CONFIG_HOME: join(casa, '.config'), XDG_DATA_HOME: join(casa, '.local', 'share') },
  })
  expect(r.status, `${r.stdout}${r.stderr}`).toBe(1)
  expect(sha256(destino)).toBe(antes)
  expect(ficheros(join(p, 'bin'))).toEqual(['TALOS.AppImage'])
})

test('un prefijo con comillas, $ o % no se instala (pedirían escapes en el Exec) y no deja nada', async ({ carpeta }) => {
  for (const nombre of ['con "comillas"', 'con $dolar', 'con 100%']) {
    const p = join(carpeta, nombre)
    const r = guion(carpeta, '--instalar-local', '--prefijo', p)
    expect(r.codigo, r.salida).toBe(2)
    expect(existsSync(p)).toBe(false)
  }
})
