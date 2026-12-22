// Las pruebas de unidad leen los textos en español: este fichero se carga antes que ellas (`--import`, en el `unidad`
// de package.json) y pone el idioma. Las que miran el inglés lo cambian ellas mismas.
import { ponerIdioma } from '../src/idioma/idioma.ts'

ponerIdioma('es')
// Y los procesos aparte que lanzan las pruebas (la comprobación de carpetas, la cadena…).
process.env.TALOS_VENTANA_IDIOMA = 'es'
