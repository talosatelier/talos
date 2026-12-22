import { useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactElement, type ReactNode } from 'react'
import type { FotoDelHistorial, FotoGuardada } from '../api/agentes.ts'
import type { Agentes } from '../agentes.ts'
import { deDondeSale, type FotoDelMensaje, type FotosDelMensaje } from '../fotos.ts'
import { cuentaDeFotos, MAX_COMENTARIO, MAX_FOTOS } from '../dominio/fotos.ts'
import { useAgentes } from './ColumnaAgentes.tsx'
import { IconoAmpliar, IconoAviso, IconoCerrar, IconoDerecha, IconoMas, IconoPapelera, IconoVolver } from './iconos.tsx'
import { LienzoDeFoto } from './LienzoDeFoto.tsx'
import { t } from '../idioma/idioma.ts'

/** Píxeles del lado largo en cada sitio (con holgura para pantallas densas). */
const LADO = { mini: 160, carta: 720, entera: 2000 }

export const useFotos = (f: FotosDelMensaje) => useSyncExternalStore(f.suscribir, () => f.estado)

// ---------------------------------------------------------------- la ventana encima

/** Otra capa, más pequeña que la aplicación: lo de debajo se ve y no se puede tocar. Esc es suyo. */
function Encima({ etiqueta, alEsc, alCerrar, alTeclear, soltando = false, children }: { etiqueta: string; alEsc: () => void; alCerrar: () => void; alTeclear?: (e: KeyboardEvent) => void; soltando?: boolean; children: ReactNode }): ReactElement {
  const d = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const x = d.current
    const antes = document.activeElement
    x?.showModal()
    return () => {
      x?.close()
      if (antes instanceof HTMLElement) antes.focus()
    }
  }, [])
  const tecla = (e: KeyboardEvent) => {
    // Nada de aquí llega a la ventana de debajo: ni su Esc ni sus atajos.
    e.stopPropagation()
    if (e.key === 'Escape') {
      e.preventDefault()
      if (!e.nativeEvent.isComposing) alEsc()
    } else alTeclear?.(e)
  }
  return (
    <dialog
      ref={d} className={`ventana-encima${soltando ? ' es-soltando' : ''}`} aria-label={etiqueta} onKeyDown={tecla} data-ventana-encima
      onCancel={(e) => { e.preventDefault(); alEsc() }} onPointerDown={(e) => { if (e.target === d.current) alCerrar() }}
    >
      <div className="ventana-encima__todo">{children}</div>
    </dialog>
  )
}

/** Una foto en grande, con las demás debajo, flechas, y al lado lo que se diga de ella. */
function Ampliada({ i, total, alIr, escena, mini, children }: { i: number; total: number; alIr: (i: number) => void; escena: ReactNode; mini: (i: number) => ReactNode; children: ReactNode }): ReactElement {
  const caja = useRef<HTMLDivElement>(null)
  // El foco, en la foto: las flechas del teclado pasan de una a otra sin tocar el texto.
  useEffect(() => { caja.current?.focus() }, [])
  return (
    <div className="ampliada" data-ampliada={i + 1}>
      <div className="ampliada__escena" ref={caja} tabIndex={-1}>
        <div className="ampliada__imagen">{escena}</div>
        {total > 1 && <button type="button" className="ampliada__flecha ampliada__flecha--izq" aria-label={t('fotos.anterior')} title={t('fotos.anterior.titulo')} onClick={() => alIr((i + total - 1) % total)} data-hace="foto-anterior"><IconoVolver /></button>}
        {total > 1 && <button type="button" className="ampliada__flecha ampliada__flecha--der" aria-label={t('fotos.siguiente')} title={t('fotos.siguiente.titulo')} onClick={() => alIr((i + 1) % total)} data-hace="foto-siguiente"><IconoDerecha /></button>}
        {total > 1 && (
          <div className="ampliada__tira">
            {Array.from({ length: total }, (_, k) => (
              <button key={k} type="button" className={k === i ? 'es-elegida' : undefined} aria-label={t('fotos.foto', { i: k + 1 })} aria-current={k === i} onClick={() => alIr(k)} data-hace="ir-a-la-foto">{mini(k)}</button>
            ))}
          </div>
        )}
      </div>
      <div className="ampliada__lado">{children}</div>
    </div>
  )
}

/** ← y → pasan de foto; dentro de un texto, mueven el cursor. */
const conFlechas = (i: number, total: number, alIr: (i: number) => void) => (e: KeyboardEvent) => {
  if (e.target instanceof HTMLTextAreaElement || e.altKey || e.ctrlKey || e.metaKey || total < 2) return
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
  e.preventDefault()
  alIr((i + (e.key === 'ArrowLeft' ? total - 1 : 1)) % total)
}

// ---------------------------------------------------------------- las del próximo mensaje

/** Las fotos del próximo mensaje: verlas, decir algo de cada una, añadir y quitar. Lo escrito se guarda según se escribe. */
export function VentanaFotos({ agentes, soltando, alCerrar }: { agentes: Agentes; soltando: boolean; alCerrar: () => void }): ReactElement {
  const { fotos, preparando, avisos } = useFotos(agentes.fotos)
  const e = useAgentes(agentes)
  const [grande, setGrande] = useState<string | null>(null)
  const elegir = useRef<HTMLInputElement>(null)
  const i = fotos.findIndex((f) => f.id === grande)
  const f = fotos[i]
  const destino = e.agentes.find((v) => v.sesion === e.elegida)?.nombre ?? null
  const llena = fotos.length + preparando >= MAX_FOTOS
  const pedir = () => elegir.current?.click()
  const quitar = (x: FotoDelMensaje) => {
    if (x.id === grande) setGrande(fotos[i + 1]?.id ?? fotos[i - 1]?.id ?? null)
    agentes.fotos.quitar([x.id])
  }
  const ir = (k: number) => setGrande(fotos[k]?.id ?? null)
  const texto = (x: FotoDelMensaje, k: number, clase: string) => (
    <textarea
      className={clase} aria-label={t('fotos.textoDe', { i: k + 1 })} placeholder={t('fotos.escribe')} maxLength={MAX_COMENTARIO} readOnly={e.enviando}
      value={x.comentario} onChange={(ev) => agentes.fotos.comentar(x.id, ev.target.value)} data-hace="comentar-foto"
    />
  )
  return (
    <Encima etiqueta={t('fotos.titulo')} soltando={soltando} alCerrar={alCerrar} alEsc={() => (f ? setGrande(null) : alCerrar())} alTeclear={f ? conFlechas(i, fotos.length, ir) : undefined}>
      <input ref={elegir} type="file" accept="image/*" multiple hidden onChange={(x) => { recoger(agentes, x.target.files); x.target.value = '' }} data-elegir-fotos />
      <div className="ventana-encima__cabecera">
        <span className="ventana-encima__titulo">{t('fotos.titulo')}</span>
        {fotos.length > 0 && <span className="rotulo__cuenta" data-cuantas-fotos>{fotos.length}</span>}
        {f ? (
          <>
            <button type="button" className="boton boton--fantasma boton--peq" onClick={() => setGrande(null)} data-hace="volver-a-todas"><IconoVolver />{t('fotos.todas')}</button>
            <span className="texto-peq texto-3">{t('fotos.iDeN', { i: i + 1, n: fotos.length })}</span>
          </>
        ) : <span className="texto-peq texto-3 recortar">{t('fotos.ayuda')}</span>}
        <button type="button" className="boton boton--secundario ventana-encima__anadir" disabled={llena} title={llena ? t('fotos.llena', { n: MAX_FOTOS }) : undefined} onClick={pedir} data-hace="anadir-fotos"><IconoMas />{t('fotos.anadir')}</button>
        <button type="button" className="boton-icono" aria-label={t('fotos.cerrar')} title={t('fotos.cerrar.titulo')} onClick={alCerrar} data-hace="cerrar-fotos"><IconoCerrar /></button>
      </div>
      {avisos.length > 0 && (
        <div className="aviso-fotos" role="alert" data-avisos-fotos>
          <IconoAviso />
          <div>{avisos.map((a) => <p key={a.k}><b>{a.nombre}</b> {a.texto}</p>)}</div>
          <button type="button" className="boton-icono" aria-label={t('fotos.quitarAviso')} onClick={() => agentes.fotos.quitarAvisos()} data-hace="quitar-aviso-fotos"><IconoCerrar /></button>
        </div>
      )}
      {f ? (
        <Ampliada i={i} total={fotos.length} alIr={ir} escena={<LienzoDeFoto foto={f} lado={LADO.entera} nombre={f.nombre} />} mini={(k) => <LienzoDeFoto foto={fotos[k]!} lado={LADO.mini} nombre={fotos[k]!.nombre} />}>
          <div>
            <div className="texto-mini texto-3">{t('fotos.fotoIDeN', { i: i + 1, n: fotos.length })}</div>
            <div className="ampliada__nombre">{f.nombre}</div>
          </div>
          <div className="ampliada__rotulo">{t('fotos.tuTexto')}</div>
          {texto(f, i, 'campo ampliada__texto')}
          <div className="texto-mini texto-3">{t('fotos.vaConEsta')}</div>
          <div className="ampliada__rotulo">{t('fotos.deDonde')}</div>
          <div className="texto-mini texto-3" data-de-donde-sale>{deDondeSale(f)}{t('fotos.sinDatos')}</div>
          <div className="ampliada__pie">
            <button type="button" className="boton boton--fantasma" disabled={e.enviando} onClick={() => quitar(f)} data-hace="quitar-foto"><IconoPapelera />{t('fotos.quitarDelMensaje')}</button>
            <span className="texto-mini texto-4">{t('fotos.paraPasar')}</span>
          </div>
        </Ampliada>
      ) : (
        <div className="ventana-encima__cuerpo">
          <div className={`rejilla-fotos${fotos.length + preparando === 0 ? ' rejilla-fotos--vacia' : ''}`} data-rejilla-fotos>
            {fotos.map((x, k) => (
              <figure key={x.id} className="foto-carta" data-foto={k + 1}>
                <div className="foto-carta__marco">
                  <button type="button" className="foto-carta__ver" aria-label={t('fotos.verGrande', { i: k + 1 })} onClick={() => setGrande(x.id)} data-hace="ampliar-foto">
                    <LienzoDeFoto foto={x} lado={LADO.carta} nombre={x.nombre} />
                    <span className="foto-carta__ampliar"><IconoAmpliar className="icono--peq" />{t('fotos.verGrande.corto')}</span>
                  </button>
                  <button type="button" className="foto-carta__quitar" aria-label={t('fotos.quitarFoto', { i: k + 1 })} title={t('fotos.quitarDelMensaje')} disabled={e.enviando} onClick={() => quitar(x)} data-hace="quitar-foto"><IconoPapelera className="icono--peq" /></button>
                </div>
                <figcaption className="foto-carta__pie" title={deDondeSale(x)}><b>{k + 1}</b><span className="recortar">{x.nombre}</span>{x.medidas.ancho !== x.original.ancho && <span data-reducida>{t('fotos.reducida')}</span>}</figcaption>
                {texto(x, k, 'campo')}
              </figure>
            ))}
            {Array.from({ length: preparando }, (_, k) => <div key={`p${k}`} className="foto-nueva" role="status" data-preparando-foto>{t('fotos.preparando')}</div>)}
            {!llena && (
              <button type="button" className="foto-nueva" onClick={pedir} data-hace="anadir-fotos-aqui">
                <IconoMas /><span>{fotos.length === 0 ? t('fotos.anadir') : t('fotos.anadirOtra')}</span><span className="texto-mini">{t('fotos.arrastralas')}</span>
              </button>
            )}
          </div>
        </div>
      )}
      <div className="ventana-encima__pie">
        <span className="texto-peq texto-3" data-pie-fotos>
          {fotos.length === 0 ? t('fotos.hasta') : destino === null && e.encargo
            ? t('fotos.van.encargo', { cuenta: cuentaDeFotos(fotos.map((x) => x.comentario)), n: fotos.length })
            : <>{t('fotos.van.mensaje', { cuenta: cuentaDeFotos(fotos.map((x) => x.comentario)), n: fotos.length })}<span className="texto-1">{destino ?? t('fotos.agenteNuevo')}</span>{t('fotos.van.fin')}</>}
        </span>
        <button type="button" className="boton" onClick={alCerrar} data-hace="listo-fotos">{t('fotos.listo')}</button>
      </div>
    </Encima>
  )
}

/** La tira de la caja de escribir: las primeras, y cuántas van. */
export function BandejaDeFotos({ agentes, alAbrir }: { agentes: Agentes; alAbrir: () => void }): ReactElement | null {
  const { fotos, preparando } = useFotos(agentes.fotos)
  if (fotos.length + preparando === 0) return null
  return (
    <button type="button" className="bandeja" title={t('fotos.verLas')} onClick={alAbrir} data-hace="ver-fotos" data-bandeja>
      {fotos.slice(0, 3).map((f) => <LienzoDeFoto key={f.id} foto={f} lado={64} nombre={f.nombre} />)}
      <span>{fotos.length > 0 && cuentaDeFotos(fotos.map((f) => f.comentario))}{preparando > 0 && `${fotos.length > 0 ? ' · ' : ''}${t('fotos.preparandoN', { n: preparando })}`}</span>
    </button>
  )
}

// ---------------------------------------------------------------- entrar: soltar y pegar

/** Los ficheros que llegan, a las fotos del mensaje (las que no valgan, dichas allí). Devuelve si había alguno. */
function recoger(agentes: Agentes, l: FileList | readonly File[] | null | undefined, pegadas = false): boolean {
  const ficheros = [...(l ?? [])]
  void agentes.fotos.anadir(ficheros.map((f) => ({ nombre: pegadas && f.name === 'image.png' ? t('fotos.imagenPegada') : f.name, fichero: f })))
  return ficheros.length > 0
}

/** Soltar ficheros en cualquier sitio de la ventana, o pegar una imagen: se añaden y se abre la ventana de fotos. */
export function useRecogerFotos(agentes: Agentes | null, quieto: boolean, alLlegar: () => void): boolean {
  const [soltando, setSoltando] = useState(false)
  const llegar = useRef(alLlegar)
  llegar.current = alLlegar
  useEffect(() => {
    if (!agentes) return
    const conFicheros = (e: DragEvent) => e.dataTransfer?.types.includes('Files') ?? false
    const encima = (e: DragEvent) => {
      if (!conFicheros(e)) return
      e.preventDefault()
      if (quieto) e.dataTransfer!.dropEffect = 'none'
      else setSoltando(true)
    }
    const fuera = (e: DragEvent) => { if (e.relatedTarget === null) setSoltando(false) }
    const soltar = (e: DragEvent) => {
      setSoltando(false)
      if (!conFicheros(e)) return
      e.preventDefault()
      if (!quieto && recoger(agentes, e.dataTransfer?.files)) llegar.current()
    }
    const pegar = (e: ClipboardEvent) => {
      const d = e.clipboardData
      // Lo copiado de un documento trae su texto y, además, su dibujo (sin nombre propio): se pega el texto, como siempre.
      if (quieto || !d || (d.types.includes('text/plain') && [...d.files].every((f) => f.name === 'image.png'))) return
      if (recoger(agentes, d.files, true)) {
        e.preventDefault()
        llegar.current()
      }
    }
    window.addEventListener('dragenter', encima)
    window.addEventListener('dragover', encima)
    window.addEventListener('dragleave', fuera)
    window.addEventListener('drop', soltar)
    window.addEventListener('paste', pegar)
    return () => {
      window.removeEventListener('dragenter', encima)
      window.removeEventListener('dragover', encima)
      window.removeEventListener('dragleave', fuera)
      window.removeEventListener('drop', soltar)
      window.removeEventListener('paste', pegar)
    }
  }, [agentes, quieto])
  return soltando
}

// ---------------------------------------------------------------- las de un mensaje ya mandado

type Leida = FotoDelHistorial | { error: string } | null
const porQueFalta = (l: Exclude<Leida, null>): string | null =>
  'error' in l ? t('fotos.noSeEnsena', { error: l.error }) : 'falta' in l ? (l.falta === 'no_esta' ? t('fotos.noEsta') : t('fotos.cambio')) : null

/** Una foto del historial, leída de donde se guardó cuando llega a la vista. Si no es la que se mandó, se dice. */
function FotoMandada({ agentes, de, i, lado }: { agentes: Agentes; de: { sesion: string; n: number }; i: number; lado: number }): ReactElement {
  const caja = useRef<HTMLSpanElement>(null)
  const [l, setL] = useState<Leida>(null)
  const { sesion, n } = de
  useEffect(() => {
    let fuera = false
    setL(null)
    const mira = new IntersectionObserver((x) => {
      if (!x.some((y) => y.isIntersecting)) return
      mira.disconnect()
      void agentes.leerFoto(sesion, n, i + 1).then((r) => { if (!fuera) setL(r) })
    })
    if (caja.current) mira.observe(caja.current)
    return () => {
      fuera = true
      mira.disconnect()
    }
  }, [agentes, sesion, n, i])
  const falta = l && porQueFalta(l)
  return (
    <span ref={caja} className="foto-mandada" data-foto-mandada={l === null ? 'leyendo' : falta ? 'falta' : 'bien'}>
      {l && 'datos' in l ? <LienzoDeFoto foto={l} lado={lado} nombre={t('fotos.foto', { i: i + 1 })} /> : <span className="foto-mandada__falta">{falta ?? t('fotos.leyendo')}</span>}
    </span>
  )
}

/** En la conversación: cada foto con lo que se dijo de ella; al pulsarla, en grande, sin poder cambiar nada. */
export function FotosMandadas({ agentes, de, adjuntas }: { agentes: Agentes; de: { sesion: string; n: number }; adjuntas: readonly FotoGuardada[] }): ReactElement {
  const [grande, setGrande] = useState<number | null>(null)
  return (
    <>
      <ul className="fotos-mandadas" data-fotos-mandadas={adjuntas.length}>
        {adjuntas.map((f, i) => (
          <li key={f.ruta}>
            <button type="button" aria-label={t('fotos.verLa', { i: i + 1 })} title={f.ruta} onClick={() => setGrande(i)} data-hace="ver-foto-mandada"><FotoMandada agentes={agentes} de={de} i={i} lado={LADO.mini * 2} /></button>
            <span className="texto-llano">{f.comentario.trim() === '' ? <span className="texto-3">{t('fotos.sinTexto')}</span> : f.comentario}</span>
          </li>
        ))}
      </ul>
      {grande !== null && (
        <Encima etiqueta={t('fotos.deTuMensaje')} alCerrar={() => setGrande(null)} alEsc={() => setGrande(null)} alTeclear={conFlechas(grande, adjuntas.length, setGrande)}>
          <div className="ventana-encima__cabecera">
            <span className="ventana-encima__titulo">{t('fotos.deTuMensaje')}</span>
            <span className="texto-peq texto-3">{t('fotos.yaMandadas', { i: grande + 1, n: adjuntas.length })}</span>
            <button type="button" className="boton-icono ventana-encima__anadir" aria-label={t('fotos.cerrar')} title={t('fotos.cerrar.titulo')} onClick={() => setGrande(null)} data-hace="cerrar-fotos"><IconoCerrar /></button>
          </div>
          <Ampliada i={grande} total={adjuntas.length} alIr={setGrande} escena={<FotoMandada agentes={agentes} de={de} i={grande} lado={LADO.entera} />} mini={(k) => <FotoMandada agentes={agentes} de={de} i={k} lado={LADO.mini} />}>
            <div className="texto-mini texto-3">{t('fotos.fotoIDeN', { i: grande + 1, n: adjuntas.length })}</div>
            <div className="ampliada__rotulo">{t('fotos.tuTexto')}</div>
            <div className="texto-llano">{adjuntas[grande]!.comentario.trim() === '' ? <span className="texto-3">{t('fotos.noEscribiste')}</span> : adjuntas[grande]!.comentario}</div>
            <div className="ampliada__rotulo">{t('fotos.guardada')}</div>
            <div className="mono texto-mini texto-3 ampliada__ruta">{adjuntas[grande]!.ruta}</div>
          </Ampliada>
        </Encima>
      )}
    </>
  )
}
