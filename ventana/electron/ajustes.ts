// Los ajustes de la ventana en el disco (carpeta de datos de la app) y en la página servida. Se prueba sin Electron.
// El fichero lo escribe solo el proceso principal, con lo que la página manda ya validado (`validarCambio`).

import { copyFileSync, mkdirSync, renameSync } from 'node:fs'
import { join } from 'node:path'
import { leerAjustes, notaDeLeidos, temaEfectivo, textoDeAjustes, type Ajustes } from '../src/ajustes/forma.ts'
import { t } from '../src/idioma/idioma.ts'
import { escribirDeGolpe, leerFicheroNormal } from './fichero.ts'

export const FICHERO_AJUSTES = 'ajustes.json'
/** Más grande que esto no es un fichero de ajustes: no se lee. */
const MAX_BYTES = 64 * 1024

/**
 * Lee los ajustes guardados. Nunca lanza ni se cuelga: sin fichero, de fábrica; si no se entiende, de fábrica y un
 * aviso. `registro`: lo que no traía (un fichero de la versión anterior) o no se conoce, para el registro (sin aviso).
 */
export function cargarAjustes(dir: string): { ajustes: Ajustes; aviso: string | null; registro: string | null } {
  const r = leerConCampos(dir)
  return { ajustes: r.ajustes, aviso: r.aviso, registro: notaDeLeidos(r) }
}

function leerConCampos(dir: string): ReturnType<typeof leerAjustes> & { apartar: 'copiar' | 'renombrar' | null } {
  const l = leerFicheroNormal(join(dir, FICHERO_AJUSTES), MAX_BYTES)
  switch (l.tipo) {
    case 'no_hay':
      return { ...leerAjustes(null), apartar: null }
    case 'texto': {
      const r = leerAjustes(l.texto)
      return { ...r, apartar: r.aviso === null ? null : 'copiar' }
    }
    case 'raro':
      return { ...leerAjustes(null), aviso: t('ajustesFichero.raro'), apartar: 'renombrar' }
    case 'grande':
      return { ...leerAjustes(null), aviso: t('ajustesFichero.grande'), apartar: 'copiar' }
    case 'error':
      return { ...leerAjustes(null), aviso: t('ajustesFichero.error', { codigo: l.codigo }), apartar: 'renombrar' }
  }
}

/** Solo para pruebas: qué pasa al escribir (simular un disco lleno). */
export interface PruebaGuardar {
  alEscribir?: () => void
}

/**
 * Guarda un cambio de ajustes aplicándolo sobre lo que hay en el disco (si otro lo cambió por fuera, lo demás no se
 * pisa); los campos que el disco no trae o no se entienden salen de `base` (lo que tiene la app). Se escribe de golpe
 * (temporal llevado al disco y renombrado). Si el que había no se entendía, se guarda una copia en
 * `ajustes.json.anterior`, pero solo cuando el nuevo ya está escrito: si no se puede escribir, el que había queda en
 * su sitio (y cada arranque lo vuelve a decir). Devuelve lo que quedó guardado. Lanza si no se puede escribir.
 */
export function guardarCambio(dir: string, cambio: Partial<Ajustes>, base: Ajustes, prueba?: PruebaGuardar): Ajustes {
  mkdirSync(dir, { recursive: true })
  const f = join(dir, FICHERO_AJUSTES)
  const r = leerConCampos(dir)
  const delDisco: Partial<Ajustes> = {}
  for (const c of r.campos) (delDisco as Record<string, unknown>)[c] = r.ajustes[c]
  const nuevo: Ajustes = { ...base, ...delDisco, ...cambio }
  escribirDeGolpe(f, textoDeAjustes(nuevo), {
    alEscribir: prueba?.alEscribir,
    antesDeRenombrar: () => {
      if (r.apartar === 'copiar') copyFileSync(f, `${f}.anterior`)
      else if (r.apartar === 'renombrar') renameSync(f, `${f}.anterior`)
    },
  })
  return nuevo
}

/** Lo que se dice en la página cuando no se pudo guardar: en llano, sin rutas ni texto del sistema (eso, al registro). */
export function textoDeErrorAlGuardar(e: unknown): string {
  const c = String((e as NodeJS.ErrnoException)?.code ?? '')
  const motivo = c === 'EACCES' || c === 'EPERM' ? t('ajustesFichero.sinPermiso')
    : c === 'ENOSPC' ? t('ajustesFichero.lleno')
      : c === 'EDQUOT' ? t('ajustesFichero.cuota')
        : c === 'EROFS' ? t('ajustesFichero.soloLectura')
          : t('ajustesFichero.otro')
  return t('ajustesFichero.noGuardados', { motivo })
}

const escapar = (v: string) => v.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

/**
 * Pone los atributos en la etiqueta `<html lang="es">` de la página (así el tema y el idioma valen desde el primer
 * pintado). Si trae `lang`, ese sustituye al de la etiqueta.
 */
export function conAtributos(html: string, atributos: Record<string, string>): string {
  const etiqueta = '<html lang="es">'
  if (!html.includes(etiqueta)) return html
  const { lang = 'es', ...resto } = atributos
  const extra = Object.entries(resto).map(([k, v]) => ` ${k}="${escapar(v)}"`).join('')
  return html.replace(etiqueta, `<html lang="${escapar(lang)}"${extra}>`)
}

/** El fondo de la ventana nativa mientras la página no ha pintado (el mismo que `--fondo` de cada tema). */
export function fondoDeVentana(a: Ajustes, sistemaOscuro: boolean): string {
  return temaEfectivo(a.tema, sistemaOscuro) === 'oscuro' ? '#060607' : '#ffffff'
}
