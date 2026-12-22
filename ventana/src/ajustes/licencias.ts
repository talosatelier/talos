// «Acerca de»: las licencias de lo que va dentro de la app, leídas de ventana/LICENCIAS.md (la misma tabla que se
// revisa a mano; aquí solo se lee). Secciones «What goes inside the page» y «The desktop app».

export interface Licencia {
  paquete: string
  version: string
  licencia: string
}

const SECCIONES = ['## What goes inside the page', '## The desktop app']

const llano = (t: string) => t.replace(/\*\*/g, '').replace(/`/g, '').trim()

export function licenciasDe(md: string): Licencia[] {
  const salida: Licencia[] = []
  let dentro = false
  for (const linea of md.split(/\r?\n/)) {
    if (linea.startsWith('## ')) dentro = SECCIONES.includes(linea.trim())
    if (!dentro || !linea.startsWith('|')) continue
    const celdas = linea.split('|').slice(1, -1).map((c) => c.trim())
    if (celdas.length < 3 || celdas[0] === 'Package' || /^-+$/.test(celdas[0]!)) continue
    salida.push({ paquete: llano(celdas[0]!), version: llano(celdas[1]!), licencia: llano(celdas[2]!) })
  }
  return salida
}
