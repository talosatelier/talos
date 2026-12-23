import { useEffect, useRef, useSyncExternalStore, type KeyboardEvent, type ReactElement } from 'react'
import type { Agentes } from '../agentes.ts'
import { A_LA_VEZ, trabaja } from '../dominio/agentes.ts'
import { cuantasNotas, enCorto, entero, MAX_NOTA, textoDeNotas, type Mirando, type Nota } from '../dominio/notas.ts'
import type { Notas } from '../notas.ts'
import { useAgentes } from './ColumnaAgentes.tsx'
import { Ficha, IconoAbajo, IconoAviso, IconoCerrar, IconoMas, IconoMicro, IconoNotas, IconoPapelera, IconoRotulo } from './iconos.tsx'
import { HARA, Luego, noArrancan } from './Apagado.tsx'
import { t } from '../idioma/idioma.ts'

export const useNotas = (n: Notas) => useSyncExternalStore(n.suscribir, () => n.estado)

/** Una nota en blanco con el cursor dentro: del botón, de la columna izquierda o de Ctrl N. */
export function enfocarNota(): void {
  const c = document.querySelector<HTMLTextAreaElement>('[data-hace="escribir-nota"]')
  c?.focus()
  c?.scrollIntoView({ block: 'nearest' })
}

function UnaNota({ notas, n, i, total, editando, mirando, quieta }: { notas: Notas; n: Nota; i: number; total: number; editando: boolean; mirando: Mirando; quieta: boolean }): ReactElement {
  const campo = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (!editando) return
    enfocarNota()
    campo.current?.setSelectionRange(n.texto.length, n.texto.length)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editando])
  const tecla = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Escape' || (e.key === 'Enter' && !e.shiftKey)) {
      e.preventDefault()
      // Esc aquí solo acaba la nota: no suelta la pieza elegida ni cierra la simulación que se está mirando.
      e.stopPropagation()
      notas.editar(null)
    }
  }
  const visto = n.texto === '' ? mirando : n.mirando
  return (
    <li className="nota" data-nota={i + 1}>
      <div className="nota__meta">
        <b>{i + 1}</b><span className="recortar" title={entero(visto)} data-mirando>{enCorto(visto) || t('notas.sinNada')}</span>
        <span className="nota__acciones">
          <button type="button" className="boton-icono" aria-label={t('notas.subirLa', { i: i + 1 })} title={t('notas.subir')} disabled={quieta || i === 0} onClick={() => notas.mover(n.id, -1)} data-hace="subir-nota"><IconoAbajo className="nota__sube" /></button>
          <button type="button" className="boton-icono" aria-label={t('notas.bajarLa', { i: i + 1 })} title={t('notas.bajar')} disabled={quieta || i === total - 1} onClick={() => notas.mover(n.id, 1)} data-hace="bajar-nota"><IconoAbajo /></button>
          <button type="button" className="boton-icono" aria-label={t('notas.borrarLa', { i: i + 1 })} title={t('notas.borrar')} disabled={quieta} onClick={() => notas.borrar(n.id)} data-hace="borrar-nota"><IconoPapelera /></button>
        </span>
      </div>
      {editando ? (
        <textarea
          ref={campo} className="campo nota__campo" rows={2} value={n.texto} maxLength={MAX_NOTA} readOnly={quieta} placeholder={t('notas.ph')} aria-label={t('notas.nota', { i: i + 1 })}
          onChange={(e) => notas.escribir(n.id, e.target.value, mirando)} onKeyDown={tecla} data-hace="escribir-nota"
        />
      ) : <button type="button" className="nota__texto texto-llano" title={t('notas.cambiarla')} disabled={quieta} onClick={() => notas.editar(n.id)} data-hace="editar-nota">{n.texto}</button>}
    </li>
  )
}

/** A quién van, y el botón; o por qué no se pueden mandar ahora. */
function Enviar({ agentes, notas, cuantas }: { agentes: Agentes; notas: Notas; cuantas: number }): ReactElement {
  const e = useAgentes(agentes)
  const a = e.agentes.find((v) => v.sesion === e.elegida) ?? null
  const porQueNo = e.conexion !== 'lista' ? t(e.conexion === 'conectando' ? 'notas.preguntando' : 'notas.noSe')
    : a && !a.vivo ? t('notas.yaNoEsta', { nombre: a.nombre })
      : !a && e.agentes.filter((v) => v.enMarcha).length >= A_LA_VEZ ? t('notas.dosEnMarcha') : null
  const mandar = async () => {
    notas.editar(null)
    const van = notas.paraMandar()
    if (van.length > 0 && (await agentes.enviarNotas(textoDeNotas(van)))) notas.mandadas(van)
  }
  return (
    <>
      {e.avisoNotas && (
        <div className="aviso-envio nota__aviso" role="alert" data-aviso-notas={e.avisoNotas.codigo}>
          <IconoAviso /><span><b>{e.avisoNotas.titulo}</b> {e.avisoNotas.texto}{t('notas.siguen')}</span>
          <button type="button" className="boton-icono" aria-label={t('notas.quitarAviso')} onClick={() => agentes.quitarAvisoNotas()} data-hace="quitar-aviso-notas"><IconoCerrar /></button>
        </div>
      )}
      <div className="notas__enviar">
        <button type="button" className="boton boton--peq" disabled={e.enviando || porQueNo !== null || cuantas === 0} onClick={() => void mandar()} data-hace="enviar-notas">
          <span className="recortar">{t('notas.enviarA', { cuantas: cuantasNotas(cuantas), a: a ? a.nombre : t(e.encargo ? 'notas.encargoNuevo' : 'notas.agenteNuevo') })}</span>
        </button>
        <span className="texto-mini texto-3" data-pie-notas>{porQueNo ?? (a && trabaja(a.estado) ? t('notas.sinPararlo') : '')}</span>
      </div>
    </>
  )
}

/** El apartado de abajo a la derecha: se apuntan mirando el 3D, se apilan y van juntas al agente. */
export function PanelNotas({ notas, agentes, mirando }: { notas: Notas; agentes: Agentes | null; mirando: Mirando }): ReactElement {
  const { notas: lista, editando, borrada, aviso } = useNotas(notas)
  const escritas = lista.filter((n) => n.texto.trim() !== '').length
  const quieta = useQuieta(agentes)
  return (
    <div className="panel__pie notas" data-apartado="notas" data-sec="notas">
      <div className="seccion__cabecera">
        <span className="rotulo"><IconoRotulo /><Ficha Icono={IconoNotas} />{t('notas.titulo')}{escritas > 0 && <span className="rotulo__cuenta" data-cuantas-notas>{escritas}</span>}</span>
        <Luego hara={HARA.dictar} lado="izquierda" accion>
          {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('notas.dictar')}><IconoMicro /></button>}
        </Luego>
        <button type="button" className="boton boton--fantasma boton--peq notas__nueva" title={t('notas.nueva.titulo')} aria-label={t('notas.nueva')} onClick={() => { if (notas.nueva(mirando)) enfocarNota() }} data-hace="nota-nueva"><IconoMas /><span className="tecla">Ctrl N</span></button>
      </div>
      {lista.length === 0 ? <p className="parrafo aviso-tenido" data-sin-notas>{t('notas.ninguna')}</p> : (
        <ol className="notas__lista" data-notas>
          {lista.map((n, i) => <UnaNota key={n.id} notas={notas} n={n} i={i} total={lista.length} editando={editando === n.id} mirando={mirando} quieta={quieta} />)}
        </ol>
      )}
      {aviso && <p className="parrafo notas__mal" role="alert" data-notas-mal>{aviso}</p>}
      {borrada && <p className="notas__borrada texto-mini texto-3" role="status">{t('notas.borrada')}<button type="button" className="boton boton--texto" onClick={() => notas.recuperar()} data-hace="recuperar-nota">{t('notas.deshacer')}</button></p>}
      {lista.length > 0 && (agentes
        ? <Enviar agentes={agentes} notas={notas} cuantas={escritas} />
        : <p className="texto-mini texto-3 notas__enviar" data-pie-notas>{t('notas.sinEnviar', { porQue: noArrancan() })}</p>)}
    </div>
  )
}

const SIN = () => () => undefined
/** Mientras se envía algo, las notas no se tocan: lo que sale es lo que se ve. */
const useQuieta = (agentes: Agentes | null): boolean => useSyncExternalStore(agentes?.suscribir ?? SIN, () => agentes?.estado.enviando ?? false)
