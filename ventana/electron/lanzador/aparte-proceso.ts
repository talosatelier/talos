// El proceso aparte de `aparte.ts`: hace lo que le piden (por su entrada, JSON) en el disco del proyecto y lo escribe en su
// salida. Si el disco no contesta, se queda colgado él, no la aplicación. Va construido en dist/electron/aparte.cjs.

import { mkdirSync, readFileSync, realpathSync, statSync, writeFileSync } from 'node:fs'
import type { PedidoAparte, RespuestaAparte } from './aparte.ts'
import { leerCatalogo } from './catalogo.ts'
import { guardarFotos, leerFoto, quitarFotos } from './fotos.ts'
import { prepararProyecto } from './preparar.ts'
import { clave, limpiarSitio, limpiarTemporal, mirarSitios, verRaiz } from './sitios.ts'
import { esIdioma, ponerIdioma } from '../../src/idioma/idioma.ts'

// Lo que dice a la persona (por qué no se quita algo, por qué no se prepara el proyecto), en el idioma de la app.
const idiomaDado = process.env.TALOS_VENTANA_IDIOMA
if (esIdioma(idiomaDado)) ponerIdioma(idiomaDado)

const real = (r: string | null): string | null => {
  try {
    return r === null ? null : realpathSync(r)
  } catch {
    return null
  }
}

// De golpe: si lo siguiente se queda colgado, lo hecho ya se sabe.
const decir = (x: unknown) => writeFileSync(1, `${JSON.stringify(x)}\n`)

function hacer(p: Exclude<PedidoAparte, { que: 'limpiar' }>): RespuestaAparte[keyof RespuestaAparte] {
  switch (p.que) {
    case 'proyecto': {
      const carpeta = real(p.carpeta)
      return carpeta !== null && statSync(carpeta).isDirectory() ? { carpeta, estado: real(p.estado) ?? p.estado } : null
    }
    case 'estado': {
      try {
        mkdirSync(p.estado, { recursive: true, mode: 0o700 })
      } catch {
        return null
      }
      const r = real(p.estado)
      return r !== null && statSync(r).isDirectory() ? r : null
    }
    case 'preparar': return prepararProyecto(p.proyecto, p.habilidad, { plantilla: p.soloHabilidad !== true })
    case 'guardarFotos': return guardarFotos(p.proyecto, p.fotos, p.encargo, p.cuando)
    case 'quitarFotos': {
      quitarFotos(p.proyecto, p.creadas, p.rutas)
      return null
    }
    case 'leerFoto': return leerFoto(p.proyecto, p.foto, p.maximo)
    case 'catalogo': {
      const c = leerCatalogo(p)
      return { ...c, rechazados: [...c.rechazados] }
    }
    case 'mirar': return mirarSitios(p)
    case 'ver': return p.raices.map(verRaiz)
  }
}

const p = JSON.parse(readFileSync(0, 'utf8')) as PedidoAparte
if (p.que === 'limpiar') {
  for (const t of p.temporales) decir([t, limpiarTemporal(t)])
  for (const s of p.sitios) decir([clave(s), limpiarSitio(s)])
} else decir(hacer(p))
process.exit(0)
