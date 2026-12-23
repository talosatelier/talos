// La cola de notas del proyecto abierto. Vive fuera de React y se guarda a cada cambio en este equipo, con los datos de la
// aplicación y no en la carpeta del proyecto: ahí el agente las leería antes de que se las manden.

import { leerNotas, MAX_NOTAS, notaLimpia, type Mirando, type Nota } from './dominio/notas.ts'
import { t } from './idioma/idioma.ts'

export interface EstadoNotas {
  notas: readonly Nota[]
  /** La que se está escribiendo. Puede estar vacía: aún no cuenta como nota ni se guarda. */
  editando: string | null
  borrada: { nota: Nota; sitio: number } | null
  aviso: string | null
}

export interface ApuntesDeNotas {
  leer(): string | null
  /** Falla si no se puede guardar. */
  guardar(s: string): void
  /** Aparta lo guardado que no se entiende, sin borrarlo. */
  apartar(s: string): void
}

const CLAVE = 'talos-ventana-notas'
const apuntes = (clave: string): ApuntesDeNotas => ({
  leer: () => { try { return localStorage.getItem(clave) } catch { return null } },
  guardar: (s) => (s === '[]' ? localStorage.removeItem(clave) : localStorage.setItem(clave, s)),
  apartar: (s) => localStorage.setItem(`${clave}:no-se-entiende`, s),
})

/** Las de cada proyecto, por su carpeta. Lo apuntado sin proyecto pasa al primero que se abra. */
export function notasDelProyecto(proyecto: string | null): Notas {
  const sueltas = apuntes(CLAVE)
  if (proyecto === null) return new Notas(sueltas)
  const notas = new Notas(apuntes(`${CLAVE}:${proyecto}`))
  const s = leerNotas(sueltas.leer())
  if (s && s.length > 0 && notas.adoptar(s)) sueltas.guardar('[]')
  return notas
}

export class Notas {
  private e: EstadoNotas = { notas: [], editando: null, borrada: null, aviso: null }
  private readonly oyentes = new Set<() => void>()
  private readonly apuntes: ApuntesDeNotas

  constructor(apuntes: ApuntesDeNotas) {
    this.apuntes = apuntes
    const guardado = apuntes.leer()
    const notas = leerNotas(guardado)
    if (notas) this.e.notas = notas
    else {
      try {
        apuntes.apartar(guardado!)
        this.e.aviso = t('notas.apartadas')
      } catch {
        this.e.aviso = t('notas.deCero')
      }
    }
  }

  get estado(): EstadoNotas {
    return this.e
  }

  suscribir = (f: () => void): (() => void) => {
    this.oyentes.add(f)
    return () => this.oyentes.delete(f)
  }

  /** Cambia y guarda. Devuelve si se ha podido guardar; si no, se dice y la nota sigue en pantalla. */
  private poner(cambios: Partial<EstadoNotas>): boolean {
    this.e = { ...this.e, aviso: null, ...cambios }
    let bien = true
    if (cambios.notas) {
      try {
        this.apuntes.guardar(JSON.stringify(this.e.notas.filter((n) => n.texto.trim() !== '')))
      } catch {
        bien = false
        this.e = { ...this.e, aviso: t('notas.noGuardadas') }
      }
    }
    for (const f of this.oyentes) f()
    return bien
  }

  private sinVacia(): Nota[] {
    return this.e.notas.filter((n) => n.texto.trim() !== '')
  }

  adoptar(otras: readonly Nota[]): boolean {
    return this.poner({ notas: [...this.e.notas, ...otras.filter((o) => !this.e.notas.some((n) => n.id === o.id))] })
  }

  /** Una nota en blanco al final, para escribirla. Si ya había una en blanco, esa. Devuelve false si no caben más. */
  nueva(mirando: Mirando): boolean {
    const notas = this.sinVacia()
    if (notas.length >= MAX_NOTAS) {
      this.poner({ notas, editando: null, aviso: t('notas.maximo', { n: MAX_NOTAS }) })
      return false
    }
    const id = crypto.randomUUID()
    this.poner({ notas: [...notas, { id, texto: '', mirando }], editando: id, borrada: null })
    return true
  }

  /** Lo que se miraba se queda con la primera letra: después se puede girar el 3D o elegir otra pieza sin que cambie. */
  escribir(id: string, texto: string, mirando: Mirando): void {
    this.poner({ notas: this.e.notas.map((n) => (n.id === id ? { ...n, texto: notaLimpia(texto), mirando: n.texto === '' ? mirando : n.mirando } : n)) })
  }

  editar(id: string | null): void {
    this.poner({ notas: this.e.notas.filter((n) => n.id === id || n.texto.trim() !== ''), editando: id })
  }

  mover(id: string, pasos: -1 | 1): void {
    const notas = [...this.e.notas]
    const i = notas.findIndex((n) => n.id === id)
    const j = i + pasos
    if (i < 0 || j < 0 || j >= notas.length) return
    ;[notas[i], notas[j]] = [notas[j]!, notas[i]!]
    this.poner({ notas })
  }

  borrar(id: string): void {
    const sitio = this.e.notas.findIndex((n) => n.id === id)
    const nota = this.e.notas[sitio]
    if (!nota) return
    this.poner({ notas: this.e.notas.filter((n) => n !== nota), borrada: nota.texto.trim() === '' ? null : { nota, sitio }, ...(this.e.editando === id ? { editando: null } : {}) })
  }

  recuperar(): void {
    const b = this.e.borrada
    if (b) this.poner({ notas: [...this.e.notas.slice(0, b.sitio), b.nota, ...this.e.notas.slice(b.sitio)], borrada: null })
  }

  /** Las que se van a mandar: todas las escritas, también la que esté a medio editar. */
  paraMandar(): Nota[] {
    return this.sinVacia()
  }

  /** Ya las tiene el agente: salen de la cola, menos lo que se haya cambiado o añadido entretanto. */
  mandadas(van: readonly Nota[]): void {
    const queda = this.e.notas.filter((n) => !van.some((v) => v.id === n.id && v.texto === n.texto))
    this.poner({ notas: queda, borrada: null, ...(queda.some((n) => n.id === this.e.editando) ? {} : { editando: null }) })
  }
}
