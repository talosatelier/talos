#!/usr/bin/env node
// Un exportador de pega: la misma línea de órdenes y la misma salida que `python -m talos_trabajadores.exportar`, sin
// exportar nada. Se pone en TALOS_PYTHON; qué hace lo dice PEGA_EXPORTAR: bien (de serie) · sin_usd · vieja (no conoce
// `que-se-puede` ni `--formato`) · falla · basura · calla (sale bien sin decir nada) · tarde (dice que está hecho y sale mal)
// · sorda (no hace caso de SIGTERM) · guardando (deja de hacerle caso al guardar, y acaba bien) · perezosa (tarda 3 s en
// recoger lo suyo al pararla) · deja (acaba bien y deja algo suyo vivo) · suelta (lo que deja, además, no es de su grupo)
// · lenta · muda · sin_modulo · avisos · roto · enorme · carpeta · fifo · otro_formato · sin_no_cubre · sin_fichero (lo que
// deja como exportado.json) · fuera (lo exportado es un enlace a otra carpeta). PEGA_ID: el id que contesta. PEGA_APARTADA:
// la carpeta en la que dice haber guardado la anterior (JSON). PEGA_FALLO: el fallo que da `falla` (JSON). Cada arranque deja
// su línea en PEGA_REGISTRO.
import { appendFileSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { execFileSync, spawn } from 'node:child_process'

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
  const de = (n) => resto.find((x) => x.startsWith(`${n}=`))?.slice(n.length + 1) ?? (resto.includes(n) ? resto[resto.indexOf(n) + 1] : null)
  // Como argparse: lo que empieza por guion es otra opción, no el valor de la de antes.
  if (resto.some((x, i) => ['--proyecto', '--conjunto', '--formato'].includes(x) && (resto[i + 1] ?? '-').startsWith('-'))) mal('argument --conjunto: expected one argument')
  if (como === 'vieja' && resto.includes('--formato')) mal('unrecognized arguments: --formato')
  // Como el de verdad, puede tener a su vez un programa colgando: con él se ve que se para entero.
  if (como === 'sorda' || como === 'lenta') {
    const nieto = spawn(process.execPath, ['-e', 'setInterval(() => undefined, 1000)'], { stdio: 'ignore' })
    apuntar({ nieto: nieto.pid })
  }
  if (como === 'sorda') process.on('SIGTERM', () => undefined)
  if (como === 'perezosa') {
    const suyo = join(de('--proyecto'), 'exportado', '.talos-exportar-1')
    mkdirSync(suyo, { recursive: true })
    process.on('SIGTERM', () => setTimeout(() => {
      rmSync(suyo, { recursive: true })
      process.exit(143)
    }, 3000))
  }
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
  if (['sorda', 'lenta', 'perezosa'].includes(como)) setInterval(() => undefined, 1000)
  else {
    // Playwright mira cada cierto rato: con menos, en un equipo cargado se le pasa la fase.
    await dormir(Number(process.env.PEGA_TARDA ?? 1200))
    if (como === 'falla') {
      decir({ fallo: process.env.PEGA_FALLO ? JSON.parse(process.env.PEGA_FALLO) : { codigo: 'modelo_no_carga', texto: `MuJoCo no carga lo exportado: ${'una cosa más, '.repeat(70)}fin.` } })
      process.exit(1)
    }
    if (como === 'basura') {
      process.stderr.write('se rompió por dentro\n')
      process.exit(7)
    }
    if (como === 'calla') process.exit(0)
    if (como === 'guardando') process.on('SIGTERM', () => undefined)
    fase(4)
    if (como === 'guardando') await dormir(400)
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
    else if (como === 'fifo') execFileSync('mkfifo', [x])
    else if (como === 'otro_formato') writeFileSync(x, JSON.stringify({ ...serie, formato: 'talos-exportado/2' }))
    else if (como === 'sin_no_cubre') writeFileSync(x, JSON.stringify({ ...serie, no_cubre: undefined }))
    else if (como !== 'sin_fichero') writeFileSync(x, JSON.stringify(como === 'avisos' ? { ...serie, avisos: ['tibia: la malla va a 0.4 mm y no a 0.05.', 3, null, '', `${'largo '.repeat(400)}`, ...Array.from({ length: 30 }, (_, i) => `aviso ${i}`)], no_cubre: ['amortiguación: no lleva.', 3, `${'hueco '.repeat(400)}`, ...Array.from({ length: 25 }, (_, i) => `falta ${i}`)] } : serie))
    if (como === 'deja' || como === 'suelta') apuntar({ nieto: spawn(process.execPath, ['-e', 'setInterval(() => undefined, 1000)'], { stdio: 'inherit', detached: como === 'suelta' }).pid })
    decir({ hecho: { id, ...(process.env.PEGA_APARTADA ? { apartada: JSON.parse(process.env.PEGA_APARTADA) } : {}) } })
    process.exit(como === 'tarde' ? 3 : 0)
  }
} else mal('falta la orden.')
