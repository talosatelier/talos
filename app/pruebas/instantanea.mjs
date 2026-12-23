#!/usr/bin/env node
// Instantánea: las respuestas del contrato (§4) para un proyecto real, guardadas en una carpeta, para abrir la
// página con datos de verdad sin el servidor de verdad (`servidor-pega.mjs --instantanea <carpeta>`) y para
// contrastar el servidor de verdad contra ellas. Solo lee el proyecto y el estado.
//
//   node pruebas/instantanea.mjs --proyecto <carpeta> [--estado <carpeta>] --salida <carpeta>
//
// La salida NO va al repo (datos reales: D-003, D-004).

import { copyFileSync, mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import * as lector from './contrato/lector.mjs'

const AQUI = path.dirname(fileURLToPath(import.meta.url))

function argumentos(argv) {
  const a = {}
  for (let i = 0; i < argv.length; i += 2) {
    const k = argv[i]
    if (!['--proyecto', '--estado', '--salida'].includes(k) || argv[i + 1] === undefined) {
      process.stderr.write(`argumento no válido: ${k}\nuso: node pruebas/instantanea.mjs --proyecto <carpeta> [--estado <carpeta>] --salida <carpeta>\n`)
      process.exit(2)
    }
    a[k.slice(2)] = argv[i + 1]
  }
  if (!a.proyecto || !a.salida) {
    process.stderr.write('faltan --proyecto y --salida\n')
    process.exit(2)
  }
  return a
}

const a = argumentos(process.argv.slice(2))
const salida = path.resolve(a.salida)
const cfg = {
  proyecto: path.resolve(a.proyecto),
  estado: a.estado ? path.resolve(a.estado) : null,
  ordenes: lector.ordenesDeclaradas(path.resolve(AQUI, '../../contracts/ordenes')),
}
const escribir = (rel, obj) => {
  const f = path.join(salida, rel)
  mkdirSync(path.dirname(f), { recursive: true })
  writeFileSync(f, JSON.stringify(obj, null, 1) + '\n')
}

const resumen = { conjuntos: 0, recibos: 0, mallas: 0, sinMalla: [] }
escribir('salud.json', lector.salud(cfg, '0.1.0-instantanea'))
const proyecto = await lector.proyecto(cfg)
escribir('proyecto.json', proyecto)
const mallas = new Map()
const dados = new Set()
for (const c of proyecto.conjuntos) {
  const conj = await lector.conjunto(cfg, c.id, mallas)
  escribir(`conjuntos/${c.id}.json`, conj)
  resumen.conjuntos++
  for (const p of conj.piezas) if (!p.malla.disponible) resumen.sinMalla.push(`${c.id}/${p.id}: ${p.malla.motivo}`)
  const recibos = await lector.recibosDe(cfg, c.id, dados)
  escribir(`recibos-de/${c.id}.json`, recibos)
}
for (const id of dados) {
  escribir(`recibos/${id}.json`, await lector.recibo(cfg, id))
  resumen.recibos++
}
mkdirSync(path.join(salida, 'mallas'), { recursive: true })
for (const [id, fichero] of mallas) {
  copyFileSync(fichero, path.join(salida, 'mallas', `${id}.stl`))
  resumen.mallas++
}
process.stdout.write(JSON.stringify({ salida, ...resumen }) + '\n')
