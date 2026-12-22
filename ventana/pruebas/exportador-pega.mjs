#!/usr/bin/env node
// Un exportador de pega: la misma línea de órdenes y la misma salida que `python -m talos_trabajadores.exportar`, sin
// exportar nada. Se pone en TALOS_PYTHON; qué hace lo dice PEGA_EXPORTAR: bien (de serie) · sin_usd · vieja (no conoce
// `que-se-puede` ni `--formato`) · falla · basura · calla (sale bien sin decir nada) · tarde (dice que está hecho y sale mal)
// · sorda (no hace caso de SIGTERM) · lenta · muda · sin_modulo · avisos · roto · enorme · carpeta · sin_fichero (lo que
// deja como exportado.json) · fuera (lo exportado es un enlace a otra carpeta). PEGA_ID: el id que contesta. PEGA_APARTADA:
// la carpeta en la que dice haber guardado la anterior (JSON). Cada arranque deja su línea en PEGA_REGISTRO.
import { appendFileSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { spawn } from 'node:child_process'

const [m, modulo, orden, ...resto] = process.argv.slice(2)
const como = process.env.PEGA_EXPORTAR ?? 'bien'
const decir = (x) => process.stdout.write(`${typeof x === 'string' ? x : JSON.stringify(x)}\n`)
const dormir = (ms) => new Promise((r) => setTimeout(r, ms))
const apuntar = (x) => { if (process.env.PEGA_REGISTRO) appendFileSync(process.env.PEGA_REGISTRO, `${JSON.stringify({ pid: process.pid, ...x })}\n`) }

// La ventana pregunta también a «Generar» al cargar: aquí no hay.
if (modulo === 'talos_trabajadores.generar') {
  decir({ tipos: [{ tipo: 'elementos_finitos', se_puede: false, motivo: 'Aquí solo se exporta.' }] })
  process.exit(0)
}
apuntar({ orden, args: resto })
if (m !== '-m' || modulo !== 'talos_trabajadores.exportar') process.exit(2)
if (como === 'sin_modulo') {
  process.stderr.write('/usr/bin/python3: No module named talos_trabajadores.exportar\n')
  process.exit(1)
}
const mal = (texto) => {
  decir({ fallo: { codigo: 'peticion_mala', texto: `No se entiende la petición: ${texto}` } })
  process.exit(2)
}
if (orden === 'que-se-puede') {
  if (como === 'vieja') mal("argument orden: invalid choice: 'que-se-puede' (choose from 'hacer').")
  if (como === 'muda') setInterval(() => undefined, 1000)
  else {
    decir({ formatos: [{ formato: 'mjcf', se_puede: true }, como === 'sin_usd' ? { formato: 'usd', se_puede: false, motivo: 'Para exportar en USD hace falta usd-core.' } : { formato: 'usd', se_puede: true }] })
    process.exit(0)
  }
} else if (orden === 'hacer') {
  const de = (n) => (resto.includes(n) ? resto[resto.indexOf(n) + 1] : null)
  if (como === 'vieja' && resto.includes('--formato')) mal('unrecognized arguments: --formato')
  // Como el de verdad, puede tener a su vez un programa colgando: con él se ve que se para entero.
  if (como === 'sorda' || como === 'lenta') {
    const nieto = spawn(process.execPath, ['-e', 'setInterval(() => undefined, 1000)'], { stdio: 'ignore' })
    apuntar({ nieto: nieto.pid })
  }
  if (como === 'sorda') process.on('SIGTERM', () => undefined)
  const fases = ['leyendo', 'mallando', 'escribiendo', 'comprobando', 'guardando']
  const fase = (i) => decir({ fase: fases[i], hecho: i, total: fases.length })
  fase(0)
  await dormir(150)
  if (como === 'basura') {
    decir('Traceback: esto no es JSON')
    decir('[1, 2')
    decir({ fase: { a: 1 }, hecho: -3, total: 'muchos' })
  }
  fase(1)
  if (como === 'sorda' || como === 'lenta') setInterval(() => undefined, 1000)
  else {
    // Playwright mira cada cierto rato: con menos, en un equipo cargado se le pasa la fase.
    await dormir(Number(process.env.PEGA_TARDA ?? 1200))
    if (como === 'falla') {
      decir({ fallo: { codigo: 'faltan_cargas', texto: `Primero pasa «Se sostiene»: de ahí salen las masas y las juntas. ${'Y otra cosa más. '.repeat(60)}Fin.` } })
      process.exit(1)
    }
    if (como === 'basura') {
      process.stderr.write('se rompió por dentro\n')
      process.exit(7)
    }
    if (como === 'calla') process.exit(0)
    fase(4)
    const formato = de('--formato') ?? 'mjcf'
    const id = process.env.PEGA_ID ?? `${de('--conjunto')}_${formato}`
    const todas = join(de('--proyecto'), 'exportado')
    const dir = join(todas, `${de('--conjunto')}_${formato}`)
    mkdirSync(todas, { recursive: true })
    rmSync(dir, { recursive: true, force: true })
    if (como === 'fuera') {
      mkdirSync(join(de('--proyecto'), '..', 'otra'), { recursive: true })
      symlinkSync(join(de('--proyecto'), '..', 'otra'), dir)
    } else mkdirSync(dir)
    writeFileSync(join(dir, formato === 'usd' ? 'robot.usdc' : 'robot.xml'), 'x')
    const x = join(dir, 'exportado.json')
    const serie = { formato: 'talos-exportado/1', que_es: 'Una demostración.', cargas: { dentro: !resto.includes('--sin-cargas'), texto: 'Dentro.' }, avisos: [], no_cubre: ['El rozamiento.'] }
    if (como === 'roto') writeFileSync(x, '{"formato": "talos-exportado/1", "avisos": [')
    else if (como === 'enorme') writeFileSync(x, JSON.stringify({ ...serie, avisos: ['x'.repeat(5_000_000)] }))
    else if (como === 'carpeta') mkdirSync(x)
    else if (como !== 'sin_fichero') writeFileSync(x, JSON.stringify(como === 'avisos' ? { ...serie, avisos: ['tibia: la malla va a 0.4 mm y no a 0.05.', 3, null, '', `${'largo '.repeat(400)}`, ...Array.from({ length: 30 }, (_, i) => `aviso ${i}`)] } : serie))
    decir({ hecho: { id, ...(process.env.PEGA_APARTADA ? { apartada: JSON.parse(process.env.PEGA_APARTADA) } : {}) } })
    process.exit(como === 'tarde' ? 3 : 0)
  }
} else mal('falta la orden.')
