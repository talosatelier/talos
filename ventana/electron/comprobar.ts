// El proceso aparte de `comprobacion.ts`: mira en el disco la carpeta del pedido (su único argumento, JSON) y escribe lo
// que ve en su salida. Si el disco no contesta, se queda colgado él, no la app. Va construido en dist/electron/comprobar.cjs.

import { writeSync } from 'node:fs'
import { comprobarPedido, type Linea, type Pedido } from './comprobacion.ts'
import { esIdioma, ponerIdioma } from '../src/idioma/idioma.ts'

// Los textos, en el idioma que tiene la app ahora (se lo pasa quien lo lanza).
const idioma = process.env.TALOS_VENTANA_IDIOMA
if (esIdioma(idioma)) ponerIdioma(idioma)

// De golpe (writeSync): lo que se está mirando tiene que haber salido antes de tocar el disco.
const decir = (l: Linea) => writeSync(1, `${JSON.stringify(l)}\n`)

decir({ hecho: comprobarPedido(JSON.parse(process.argv[2]!) as Pedido, (m) => decir({ mirando: m })) })
process.exit(0)
