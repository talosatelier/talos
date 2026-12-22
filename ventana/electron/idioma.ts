// El idioma del sistema, visto desde el proceso principal. Lo que se elige en la hoja de ajustes manda sobre esto
// (`espacio.ts`); esto vale la primera vez y con «como el sistema».
//
// TALOS_VENTANA_IDIOMA=en|es hace de idioma del sistema: lo usan las pruebas (que leen textos en español) y sirve
// para lanzar la app en otro idioma sin tocar el sistema. Un ajuste guardado sigue mandando.

import { app } from 'electron'
import { esIdioma, idiomaDelSistema, type Idioma } from '../src/idioma/idioma.ts'

export function idiomaDelEquipo(env: NodeJS.ProcessEnv = process.env): Idioma {
  const dado = env.TALOS_VENTANA_IDIOMA
  if (esIdioma(dado)) return dado
  try {
    // En Linux sale de LANGUAGE, LC_ALL, LC_MESSAGES y LANG; en Windows y macOS, de las preferencias del sistema.
    const l = app.getPreferredSystemLanguages()
    if (l.length > 0) return idiomaDelSistema(l)
  } catch {
    // antes de estar lista, o en una versión que no lo tiene: las variables
  }
  return idiomaDelSistema([env.LANGUAGE?.split(':')[0], env.LC_ALL, env.LC_MESSAGES, env.LANG])
}
