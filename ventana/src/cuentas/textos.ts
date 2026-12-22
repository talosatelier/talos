// Los textos fijos de cada proveedor de `proveedores.json` (nombre, dónde van tus datos, aviso, accesos, notas de los
// modelos), en el idioma de ahora. Sin DOM ni Node: los usan la página (src/cuentas/) y el lanzador (proveedores.ts),
// cada uno con su idioma. En español son los mismos de `proveedores.json` (lo mira una prueba); un proveedor, acceso o
// modelo que el diccionario no tiene (una lista más nueva que la ventana) se dice con el texto de la lista, tal cual.
import { ES } from '../idioma/es/index.ts'
import { t } from '../idioma/idioma.ts'

/** El texto de una clave hecha con un id de la lista, si el diccionario la tiene (sin huecos). */
export function textoSiHay(clave: string): string | null {
  if (!Object.prototype.hasOwnProperty.call(ES, clave)) return null
  return (t as unknown as (k: string) => string)(clave)
}

interface ConId { id: string }

export const nombreDeProveedor = (p: ConId & { nombre: string }): string => textoSiHay(`proveedor.${p.id}.nombre`) ?? p.nombre
export const datosDeProveedor = (p: ConId & { datos: string }): string => textoSiHay(`proveedor.${p.id}.datos`) ?? p.datos
export const avisoDeProveedor = (p: ConId & { aviso?: string }): string | null => (p.aviso === undefined ? null : textoSiHay(`proveedor.${p.id}.aviso`) ?? p.aviso)
/** La frase corta de su tarjeta (solo en la pantalla; null si no la tiene). */
export const tarjetaDeProveedor = (p: ConId): string | null => textoSiHay(`proveedor.${p.id}.tarjeta`)
export const nombreDeAcceso = (p: ConId, a: ConId & { nombre: string }): string => textoSiHay(`proveedor.${p.id}.acceso.${a.id}`) ?? a.nombre
export const notaDeAcceso = (p: ConId, a: ConId & { nota?: string }): string | null => (a.nota === undefined ? null : textoSiHay(`proveedor.${p.id}.accesoNota.${a.id}`) ?? a.nota)
export const notaDeModelo = (p: ConId, m: ConId & { nota?: string }): string | null => (m.nota === undefined ? null : textoSiHay(`proveedor.${p.id}.nota.${m.id}`) ?? m.nota)
