// Fotos para las pruebas, hechas aquí: cuatro cuadrantes de color (arriba rojo y verde, abajo azul y amarillo) para saber si
// una ha salido girada, y una cabecera EXIF como la de un móvil (hacia dónde va y en qué lugar se hizo).
import { deflateSync } from 'node:zlib'

/** JPEG de 48×32. */
export const JPEG = new Uint8Array(Buffer.from(
  '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh' +
  '4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCAAgADADAREAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF' +
  'BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmq' +
  'KjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC' +
  'AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqK' +
  'mqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDz2vjD+mAoAKAOvpn8ChQAUAchSP76CgAoA6+mfwKFABQB5xX9bn3oUAFAH2bX+dR+phQA' +
  'UAfGVf6Kn5YFABQB9m1/nUfqYUAFAH//2Q==', 'base64'))
/** WebP de 48×32, lo mismo. */
export const WEBP = new Uint8Array(Buffer.from(
  'UklGRngAAABXRUJQVlA4IGwAAABwBQCdASowACAAPl0kjUWjoiEdXmQAOAXEswBdnOB/APxA1zvgH4q/kByAR36DPQedp1sAAP7wGvvAaP8IQG9rAvng6i//g9U3wexS8f6P3B8cPcEKXtTFEAfJ7+' +
  'cx//wKWlW9wxtQQpvgAAA=', 'base64'))

const CRC = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0 })
const crc = (b: Uint8Array) => { let c = 0xffffffff; for (const x of b) c = CRC[(c ^ x) & 0xff]! ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0 }
function trozo(tipo: string, datos: Uint8Array): Buffer {
  const cuerpo = Buffer.concat([Buffer.from(tipo, 'latin1'), datos])
  const largo = Buffer.alloc(4)
  const fin = Buffer.alloc(4)
  largo.writeUInt32BE(datos.length)
  fin.writeUInt32BE(crc(cuerpo))
  return Buffer.concat([largo, cuerpo, fin])
}
/** PNG de un color; con `ruido`, cada punto distinto (no se comprime: pesa lo que mide). `dice`: otras medidas en su cabecera. */
export function png(ancho: number, alto: number, color: readonly [number, number, number], o: { ruido?: boolean; dice?: [number, number] } = {}): Uint8Array {
  const fila = 1 + ancho * 3
  const b = Buffer.alloc(fila * alto)
  let s = 7
  for (let y = 0; y < alto; y++) for (let i = 1; i < fila; i++) b[y * fila + i] = o.ruido ? (s = (s * 1103515245 + 12345) & 0x7fffffff) >> 16 & 0xff : color[(i - 1) % 3]!
  const cab = Buffer.alloc(13)
  cab.writeUInt32BE(o.dice?.[0] ?? ancho, 0)
  cab.writeUInt32BE(o.dice?.[1] ?? alto, 4)
  cab.set([8, 2, 0, 0, 0], 8)
  return new Uint8Array(Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), trozo('IHDR', cab), trozo('IDAT', deflateSync(b, { level: o.ruido ? 0 : 6 })), trozo('IEND', new Uint8Array())]))
}

/** El mismo JPEG con la cabecera de un móvil: la orientación (6: hay que girarla un cuarto a la derecha) y el lugar. */
export function conExif(jpeg: Uint8Array, orientacion: number): Uint8Array {
  const t = Buffer.alloc(200)
  let i = t.write('Exif\0\0', 'latin1')
  const base = i
  i += t.write('MM\0*', i, 'latin1')
  i = t.writeUInt32BE(8, i)
  const campo = (etiqueta: number, tipo: number, cuantos: number, valor: () => void) => {
    i = t.writeUInt16BE(etiqueta, i)
    i = t.writeUInt16BE(tipo, i)
    i = t.writeUInt32BE(cuantos, i)
    valor()
  }
  i = t.writeUInt16BE(2, i)
  campo(0x0112, 3, 1, () => { t.writeUInt16BE(orientacion, i); i += 4 })
  campo(0x8825, 4, 1, () => { i = t.writeUInt32BE(38, i) })
  i = t.writeUInt32BE(0, i)
  if (i - base !== 38) throw new Error('la cabecera de prueba no cuadra')
  // El lugar: 41° 23′ 19″ N, 2° 10′ 27″ E.
  i = t.writeUInt16BE(4, i)
  const grados = base + 38 + 2 + 4 * 12 + 4
  campo(1, 2, 2, () => { i += t.write('N\0\0\0', i, 'latin1') })
  campo(2, 5, 3, () => { i = t.writeUInt32BE(grados - base, i) })
  campo(3, 2, 2, () => { i += t.write('E\0\0\0', i, 'latin1') })
  campo(4, 5, 3, () => { i = t.writeUInt32BE(grados - base + 24, i) })
  i = t.writeUInt32BE(0, i)
  for (const n of [41, 23, 19, 2, 10, 27]) i = t.writeUInt32BE(1, t.writeUInt32BE(n, i))
  const app1 = Buffer.alloc(4)
  app1.writeUInt16BE(0xffe1, 0)
  app1.writeUInt16BE(i + 2, 2)
  return new Uint8Array(Buffer.concat([jpeg.subarray(0, 2), app1, t.subarray(0, i), jpeg.subarray(2)]))
}
