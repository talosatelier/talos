import { memo, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactElement } from 'react'
import { sinCuentas, type Agentes, type AgenteVista, type EstadoAgentes } from '../agentes.ts'
import { ElegirCarpeta, nombreDelProyecto } from '../ajustes/ElegirCarpeta.tsx'
import { A_LA_VEZ, aLaVista, comoSalenLosHooks, lineaDeHerramienta, leerTopes, nombreLibre, POR_BLOQUE, porcentajeDeUso, shortProblem, textoDeLleno, TOPES_MAXIMOS, type Linea, type TopesEscritos } from '../dominio/agentes.ts'
import { Hace, IconoDeEstado, palabras, textoDeGasto, urge, useAgentes } from './ColumnaAgentes.tsx'
import { IconoAbajo, IconoAviso, IconoCerrar, IconoDerecha, IconoEnviar, IconoMas, IconoMicro } from './iconos.tsx'
import { Reply } from './Reply.tsx'
import { TarjetaPendiente } from './TarjetaPendiente.tsx'
import { HARA, Luego } from './Apagado.tsx'
import { Info, type InfoRow } from './Info.tsx'
import { irACuentas } from '../cuentas/cuentas.ts'
import { BandejaDeFotos, FotosMandadas, useFotos } from './VentanaFotos.tsx'
import { plainText } from '../dominio/markdown.ts'
import { miles, t, type ClaveSimple } from '../idioma/idioma.ts'
import { useIdioma } from '../idioma/react.ts'

const FILAS_PLEGADA = 3
/** Cuántos bloques de líneas se pintan de golpe (los últimos); los de antes, con «ver lo anterior». */
const BLOQUES = 3
const PEGADO_PX = 40

// ---------------------------------------------------------------- la conversación

/** Los avisos del programa que no son un fallo se dicen como lo que son. */
const COMO_SE_LLAMA = new Map<string, ClaveSimple>([['aviso', 'muelle.aviso.aviso'], ['reintento', 'muelle.aviso.reintento'], ['tope', 'muelle.aviso.tope'], ['gasto', 'muelle.aviso.gasto'], ['relevo', 'muelle.aviso.aviso']])

/** Una herramienta en una línea; al abrirla, lo que se le pidió y lo que devolvió (solo entonces se pinta). */
function Herramienta({ l }: { l: Extract<Linea, { clase: 'herramienta' }> }): ReactElement {
  const [abierta, setAbierta] = useState(false)
  const { verbo, que } = lineaDeHerramienta(l.nombre, l.entrada)
  const r = l.resultado
  return (
    <details className="uso" onToggle={(e) => setAbierta(e.currentTarget.open)}>
      <summary className="mensaje--herramienta" data-hace="desplegar-herramienta">
        <IconoDerecha className="uso__caret" />
        <span className="uso__verbo">{verbo}</span>
        <span className="uso__que">{que}</span>
        <span className="uso__como">{t(r === null ? 'muelle.sinRespuesta' : r.error ? 'muelle.fallo' : 'muelle.hecho')}</span>
      </summary>
      {abierta && (
        <div className="uso__cuerpo">
          {l.entrada !== '' && <pre className="uso__texto">{aLaVista(l.entrada)}</pre>}
          {r && <pre className="uso__texto">{r.contenido === '' ? t('muelle.sinTexto') : aLaVista(r.contenido)}</pre>}
          {r?.recortado && <p className="uso__nota">{t('muelle.recortado')}</p>}
        </div>
      )}
    </details>
  )
}

function UnaLinea({ agentes, sesion, l }: { agentes: Agentes; sesion: string; l: Linea }): ReactElement {
  switch (l.clase) {
    case 'persona':
      return (
        <div className="mensaje mensaje--mio">
          <div className="mensaje__quien">{t('muelle.tu')}</div>
          {l.adjuntas.length > 0 && <FotosMandadas agentes={agentes} de={{ sesion, n: l.n }} adjuntas={l.adjuntas} />}
          {l.texto !== '' && <div className="texto-llano">{l.texto}</div>}
          {l.fotos > 0 && l.adjuntas.length === 0 && <div className="mensaje__quien">{t('muelle.conFotos', { n: l.fotos })}</div>}
        </div>
      )
    case 'agente': return <div className="mensaje"><Reply text={l.texto} />{l.cortado && <div className="mensaje__quien">{t('muelle.seCorto')}</div>}</div>
    case 'herramienta': return <Herramienta l={l} />
    case 'error': return <div className="mensaje mensaje--error" data-codigo={l.codigo}><IconoAviso /><span className="texto-llano"><b>{t(COMO_SE_LLAMA.get(l.codigo) ?? 'muelle.error')}.</b> {l.texto}</span></div>
    case 'nota': return <div className="mensaje mensaje--nota texto-llano">{l.texto}</div>
  }
}

/** Cien líneas: se repinta solo si cambia su revisión. `lineas` es la lista viva del almacén. */
const Bloque = memo(function Bloque({ agentes, sesion, lineas, b }: { agentes: Agentes; sesion: string; lineas: readonly Linea[]; b: number; rev: number }): ReactElement {
  useIdioma()
  return <div data-bloque={b}>{lineas.slice(b * POR_BLOQUE, (b + 1) * POR_BLOQUE).map((l) => <UnaLinea key={l.k} agentes={agentes} sesion={sesion} l={l} />)}</div>
})

function Conversacion({ agentes, v, alCerrar }: { agentes: Agentes; v: AgenteVista; alCerrar: () => void }): ReactElement {
  const caja = useRef<HTMLDivElement>(null)
  /** Está leyendo el final: lo nuevo la sigue. Si la persona ha subido, no se la mueve. */
  const pegada = useRef(true)
  const [masAbajo, setMasAbajo] = useState(false)
  const n = v.revs.length
  /** El primer bloque que se pinta; null: los últimos, según llegan. */
  const [inicio, setInicio] = useState<number | null>(null)
  const desde = Math.min(inicio ?? Infinity, Math.max(0, n - BLOQUES))
  const antesDeCrecer = useRef<number | null>(null)

  useEffect(() => { caja.current?.focus({ preventScroll: true }) }, [])
  useLayoutEffect(() => {
    const c = caja.current
    if (!c) return
    if (antesDeCrecer.current !== null) {
      // Se han puesto líneas por encima: lo que se estaba leyendo se queda donde estaba.
      c.scrollTop += c.scrollHeight - antesDeCrecer.current
      antesDeCrecer.current = null
    } else if (pegada.current) c.scrollTop = c.scrollHeight
    else if (c.scrollHeight - c.scrollTop - c.clientHeight > PEGADO_PX) setMasAbajo(true)
  }, [v, desde])
  const alMover = () => {
    const c = caja.current!
    pegada.current = c.scrollHeight - c.scrollTop - c.clientHeight <= PEGADO_PX
    if (pegada.current) setMasAbajo(false)
    else if (inicio === null) setInicio(desde)
  }
  const alFinal = () => {
    pegada.current = true
    setMasAbajo(false)
    setInicio(null)
    const c = caja.current!
    c.scrollTop = c.scrollHeight
  }
  const bloques: ReactElement[] = []
  for (let b = desde; b < n; b++) bloques.push(<Bloque key={b} agentes={agentes} sesion={v.sesion} lineas={v.lineas} b={b} rev={v.revs[b]!} />)
  const pct = v.contexto?.maximo ? Math.round((v.contexto.usado / v.contexto.maximo) * 100) : null
  return (
    <section className="conversacion flotante" aria-label={t('muelle.conversacionCon', { nombre: v.nombre })} data-conversacion={v.sesion}>
      <div className="conversacion__cabecera">
        <span className={`agente__icono${urge(v) ? ' agente__guia--urge' : ''}`}><IconoDeEstado v={v} /></span>
        <span className="conversacion__titulo">{v.nombre}</span>
        <span className="conversacion__datos">
          {palabras(v)}{v.modelo && ` · ${v.modelo}`} · {textoDeGasto(v)}
          <span data-contexto>{t('muelle.contexto', { que: v.contexto === null ? t('muelle.noSe') : pct === null ? t('muelle.fichas', { n: miles(v.contexto.usado) }) : t('muelle.lleno', { pct }) })}</span>
        </span>
        <button type="button" className="boton-icono" aria-label={t('muelle.plegar')} onClick={alCerrar} data-hace="plegar-conversacion"><IconoCerrar /></button>
      </div>
      <div className="conversacion__cuerpo" ref={caja} tabIndex={-1} onScroll={alMover} data-cuerpo-conversacion>
        {desde > 0 && (
          <button type="button" className="boton boton--secundario boton--peq conversacion__antes" data-hace="ver-lo-anterior"
            onClick={() => { antesDeCrecer.current = caja.current!.scrollHeight; pegada.current = false; setInicio(Math.max(0, desde - BLOQUES)) }}>{t('muelle.verAnterior', { n: desde * POR_BLOQUE })}</button>
        )}
        {v.historial === 'cargando' && <p className="mensaje mensaje--nota">{t('muelle.leyendoAnterior')}</p>}
        {bloques}
        {v.escribiendo !== '' && <div className="mensaje" data-escribiendo><Reply text={v.escribiendo} /></div>}
        {v.historial === 'error' && (
          <div className="mensaje mensaje--nota" data-error-historial>{t('muelle.noLeido', { error: v.errorHistorial ?? '' })}<button type="button" className="boton boton--texto" onClick={() => agentes.releerHistorial(v.sesion)} data-hace="releer-historial">{t('muelle.volverIntentar')}</button></div>
        )}
        {v.historial === 'bien' && v.lineas.length === 0 && v.escribiendo === '' && <p className="mensaje mensaje--nota">{t('muelle.nadaEscrito')}</p>}
      </div>
      {masAbajo && <button type="button" className="boton boton--peq conversacion__abajo" onClick={alFinal} data-hace="ir-al-final"><IconoAbajo />{t('muelle.masAbajo')}</button>}
    </section>
  )
}

/** What one line shows of a reply, without its format: how it ends while it is being written, how it begins once it is whole. Only that part is
    read: it is painted again with every word that comes in. */
const inOneLine = (v: AgenteVista): string => (v.escribiendo !== '' ? plainText(v.escribiendo.slice(-2000)).slice(-400) : plainText((v.ultima?.texto ?? '').slice(0, 2000)).slice(0, 400))

/** Lo último de cada agente, encima de la caja. */
function Ultimas({ agentes, e, alAbrir }: { agentes: Agentes; e: EstadoAgentes; alAbrir: () => void }): ReactElement | null {
  const [vistas, setVistas] = useState(true)
  const con = e.agentes.filter((v) => v.sesion === e.elegida || (v.deAhora && (v.lineas.length > 0 || v.escribiendo !== '')))
    .sort((a, b) => Number(b.sesion === e.elegida) - Number(a.sesion === e.elegida))
  if (con.length === 0) return null
  const abrir = (sesion: string) => () => { agentes.elegir(sesion); alAbrir() }
  return (
    <div className="pila-estado" data-ultimas>
      <div className="pila-estado__cabecera">
        <button type="button" className="boton boton--texto" aria-expanded={vistas} onClick={() => setVistas(!vistas)} data-hace="plegar-ultimas">
          <IconoAbajo className={vistas ? undefined : 'icono--plegado'} />{t('muelle.ultimas', { n: con.length })}
        </button>
        <button type="button" className="boton boton--texto" onClick={abrir(con[0]!.sesion)} data-hace="abrir-conversacion">{t('muelle.leerEntera')}</button>
      </div>
      {vistas && con.slice(0, FILAS_PLEGADA).map((v) => (
        <button key={v.sesion} type="button" className="pila-estado__fila" onClick={abrir(v.sesion)} data-hace="abrir-conversacion-de" data-ultima={v.sesion}>
          <span className="pila-estado__quien"><span className={`agente__icono${urge(v) ? ' agente__guia--urge' : ''}`}><IconoDeEstado v={v} /></span><span className="recortar">{v.nombre}</span></span>
          <span className="pila-estado__texto">{inOneLine(v) || t(v.historial === 'cargando' ? 'muelle.leyendo' : 'muelle.aunNada')}</span>
          {v.ultima && v.escribiendo === '' && <span className="pila-estado__hora"><Hace t={v.ultima.t} /></span>}
        </button>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- la caja de escribir

/** Pone el cursor en la caja de escribir (los botones de la columna izquierda). */
export function enfocarCaja(): void {
  document.querySelector<HTMLTextAreaElement>('[data-hace="escribir-al-agente"]')?.focus()
}

/** Con otro en marcha: los dos trabajan sobre la misma carpeta, y nada lo impide. */
function Otro({ e, menos = null }: { e: EstadoAgentes; menos?: string | null }): ReactElement | null {
  const otro = e.agentes.find((v) => v.enMarcha && v.sesion !== menos)
  return otro ? <span data-otro-en-marcha>{t('muelle.otro', { nombre: otro.nombre })}</span> : null
}

/** Los hooks del próximo agente. Nada va marcado la primera vez: son programas, y los elige la persona. */
function Hooks({ agentes, e, id }: { agentes: Agentes; e: EstadoAgentes; id: string }): ReactElement {
  return (
    <div className="muelle__pie muelle__hooks" id={id} data-lista-de-hooks>
      {e.hooks.map((h) => (
        <label key={h.id} title={h.linea}>
          <input type="checkbox" checked={h.elegido} disabled={e.enviando} onChange={(x) => agentes.elegirHook(h.id, x.target.checked)} data-hace="elegir-hook" />
          <span className="recortar">{h.linea}</span>{h.origen === 'proyecto' && <span>{t('muelle.deEsteProyecto')}</span>}
        </label>
      ))}
    </div>
  )
}

/**
 * Con quién y con qué tope se va a lanzar: se lee antes de enviar. In one line (D-384): what costs money, what runs with
 * the person's permissions and what stops the agent stay in view; the explanations are behind the (i).
 */
function ConQue({ agentes, e }: { agentes: Agentes; e: EstadoAgentes }): ReactElement {
  const c = e.cuentas.find((x) => x.id === e.cuentaElegida)
  const pct = porcentajeDeUso(c?.uso?.utilizacion ?? null)
  const leidos = leerTopes(e.topes)
  const malo = 'malo' in leidos ? leidos : null
  const [verHooks, setVerHooks] = useState(false)
  const conHooks = e.hooks.filter((h) => h.elegido).length
  const hooks = comoSalenLosHooks(e.habilidad !== null, e.hooks)
  const donde = nombreDelProyecto()
  const noAccount = !c && e.cuentasLeidas && e.cuentas.length === 0
  const rows: InfoRow[] = []
  if (c?.problema) rows.push({ label: t('info.account'), text: c.problema })
  if (noAccount) rows.push({ label: t('info.account'), text: sinCuentas() })
  rows.push({ label: t('info.limits'), text: t(c?.sinPrecio ? 'info.limits.noPrice' : 'info.limits.text') })
  if (c?.contextoSupuesto) rows.push({ label: t('info.context'), text: c.contextoSupuesto })
  // habilidad null: el catálogo no ha contestado aún.
  if (e.habilidad === null) rows.push({ label: t('info.skill'), text: t('info.skill.unknown') })
  if (hooks !== 'nada') rows.push({ label: t('info.hooks'), text: t(hooks === 'luego' ? 'info.hooks.later' : 'info.hooks.text') })
  const campo = (cual: keyof TopesEscritos, modo: 'decimal' | 'numeric', que: string, hace: string) => (
    <input
      className="muelle__tope" type="text" inputMode={modo} maxLength={6} value={e.topes[cual]} disabled={e.enviando} aria-invalid={malo?.malo === cual}
      aria-label={que} title={t('muelle.seRecuerda', { que })} onFocus={(x) => x.target.select()} onChange={(x) => agentes.ponerTope(cual, x.target.value)} data-hace={hace}
    />
  )
  return (
    <>
    {verHooks && hooks === 'elegir' && <Hooks agentes={agentes} e={e} id="hooks-del-agente" />}
    <p className="muelle__pie" data-con-que={e.encargo ? 'encargo' : 'agente'}>
      {e.encargo && <><b>{t('muelle.encargoNuevo')}</b>{donde && t('muelle.en', { donde })} <ElegirCarpeta texto={t('muelle.otraCarpeta')} clase="muelle__cuenta" />{t('muelle.instrucciones')}</>}
      {t('muelle.agenteNuevo', { nombre: nombreLibre(t('agentes.disenador'), e.agentes.map((v) => v.nombre)) })}
      {e.cuentas.length > 1 ? (
        <select className="muelle__cuenta" value={e.cuentaElegida ?? ''} onChange={(x) => agentes.elegirCuenta(x.target.value)} aria-label={t('muelle.conQueCuenta')} data-hace="elegir-cuenta">
          {e.cuentas.map((x) => <option key={x.id} value={x.id}>{x.nombre}</option>)}
        </select>
      ) : noAccount ? (
        <span data-problema-de-la-cuenta><b>{t('muelle.ningunaCuenta')}</b> · <button type="button" className="muelle__cuenta" onClick={() => irACuentas('elegir')} data-hace="add-account-from-the-box">{t('muelle.addOne')}</button></span>
      ) : <b>{c?.nombre ?? t('muelle.laQueDiga')}</b>}
      {pct !== null && t('muelle.usado', { pct })} ·{' '}
      {c?.sinPrecio
        ? <><span data-sin-precio>{t('muelle.sinPrecio')}</span> · {t('muelle.tope')}{' '}</>
        : <>{t('muelle.tope')} {campo('gasto_usd', 'decimal', t('muelle.topeGasto', { max: TOPES_MAXIMOS.gasto_usd }), 'tope-de-gasto')} {t('muelle.usdO')}{' '}</>}
      {campo('vueltas', 'numeric', t('muelle.topeVueltas', { max: TOPES_MAXIMOS.vueltas }), 'tope-de-vueltas')} {t('muelle.vueltas')}
      {malo && <span role="alert" data-tope-malo> · <b>{malo.texto}</b></span>}
      {hooks === 'elegir' && (
        <> · <button type="button" className="muelle__cuenta" aria-expanded={verHooks} aria-controls="hooks-del-agente" onClick={() => setVerHooks(!verHooks)} data-hace="ver-hooks">{conHooks === 0 ? t('muelle.sinHooks') : t('muelle.hooks', { n: conHooks })}</button></>
      )}
      {hooks === 'luego' && (
        <> · <Luego hara={HARA.hooks} lado="arriba">
          {(id) => <button type="button" className="muelle__cuenta" disabled aria-disabled="true" aria-describedby={id} data-hooks-luego>{t('muelle.hooksLuego')}</button>}
        </Luego></>
      )}
      {hooks === 'elegir' && (verHooks || conHooks > 0) && <span data-aviso-hooks>{t('muelle.avisoHooks', { n: conHooks })}</span>}
      <Otro e={e} />
      {e.habilidad === false && t('muelle.sinHabilidad')}
      {c?.problema && <> · <b data-problema-de-la-cuenta>{t('muelle.ojo', { problema: shortProblem(c.problema) })}</b></>}
      {' '}<Info name={t('info.name')} label={c?.problema ? t('info.whatToDo') : undefined} rows={rows} does="about-the-next-agent" />
    </p>
    </>
  )
}

/** El muelle con agentes de verdad: lo último, la conversación y la caja (sin el puente, App pone la de siempre, apagada). */
export function MuelleAgentes({ agentes, sinColumna, sinProyecto, alAbrirFotos }: { agentes: Agentes; sinColumna: boolean; sinProyecto: boolean; alAbrirFotos: () => void }): ReactElement {
  const e = useAgentes(agentes)
  const { fotos, preparando } = useFotos(agentes.fotos)
  const [texto, setTexto] = useState(agentes.borrador)
  const [abierta, setAbierta] = useState(false)
  /** Lo que medía el muelle al abrir la conversación: su hueco se queda igual y el visor no cambia de tamaño. */
  const [hueco, setHueco] = useState(0)
  const muelle = useRef<HTMLDivElement>(null)
  const campo = useRef<HTMLTextAreaElement>(null)
  const elegido = e.agentes.find((v) => v.sesion === e.elegida) ?? null
  const leyendo = abierta && elegido !== null
  const abrir = () => {
    setHueco(muelle.current?.offsetHeight ?? 0)
    setAbierta(true)
  }
  const cerrar = () => {
    setAbierta(false)
    campo.current?.focus()
  }
  const poner = (escrito: string) => {
    setTexto(escrito)
    agentes.apuntarBorrador(escrito)
  }
  const enviar = async () => {
    if (sinSitio || (texto.trim() === '' && fotos.length === 0)) {
      campo.current?.focus()
      return
    }
    if (await agentes.enviar(texto)) setTexto('')
  }
  const tecla = (x: KeyboardEvent<HTMLTextAreaElement>) => {
    // Con una tilde o un carácter a medio componer, Intro es del teclado, no de la caja.
    if (x.key !== 'Enter' || x.shiftKey || x.nativeEvent.isComposing) return
    x.preventDefault()
    if (!x.repeat) void enviar()
  }
  const esc = (x: KeyboardEvent) => {
    if (x.key !== 'Escape' || !leyendo) return
    x.stopPropagation()
    cerrar()
  }
  const fuera = elegido !== null && !elegido.vivo
  const enMarcha = e.agentes.filter((v) => v.enMarcha)
  /** Lo escrito iría a uno nuevo y ya no cabe, o no hay carpeta en la que trabaje. */
  const noCabe = elegido === null && enMarcha.length >= A_LA_VEZ
  const sinSitio = elegido === null && sinProyecto
  const porQueNo = fuera ? t('muelle.porQueNo.fuera') : sinSitio ? t('muelle.porQueNo.sinSitio') : noCabe ? t('muelle.porQueNo.noCabe') : preparando > 0 ? t('muelle.porQueNo.fotos') : null
  // Los que se pueden elegir: los de ahora y el que esté elegido, aunque sea de antes.
  const destinos = e.agentes.filter((v) => v.deAhora || v.sesion === e.elegida)
  const pendientes = sinColumna ? e.agentes.flatMap((v) => v.pendientes.map((p) => ({ v, p }))) : []
  return (
    <>
      {leyendo && <div style={{ flex: '0 0 auto', height: hueco }} />}
      <div className={`muelle${leyendo ? ' es-abierto' : ''}`} ref={muelle} onKeyDown={esc} data-muelle-agentes>
        {leyendo && <Conversacion key={elegido.sesion} agentes={agentes} v={elegido} alCerrar={cerrar} />}
        {pendientes.length > 0 && (
          <div className="muelle__pendientes" data-pendientes-en-el-muelle>{pendientes.map(({ v, p }) => <TarjetaPendiente key={p.peticion} agentes={agentes} p={p} quien={v.nombre} />)}</div>
        )}
        {e.avisoEnvio && (
          <div className="aviso-envio" role="alert" data-aviso-envio={e.avisoEnvio.codigo}>
            <IconoAviso /><span><b>{e.avisoEnvio.titulo}</b> {e.avisoEnvio.texto}</span>
            <button type="button" className="boton-icono" aria-label={t('muelle.quitarAviso')} onClick={() => agentes.quitarAviso()} data-hace="quitar-aviso-envio"><IconoCerrar /></button>
          </div>
        )}
        {!leyendo && <Ultimas agentes={agentes} e={e} alAbrir={abrir} />}
        <div className="caja-escribir" aria-busy={e.enviando}>
          <button type="button" className="boton-icono" aria-label={t('muelle.anadirFotos')} title={t('muelle.anadirFotos')} onClick={alAbrirFotos} data-hace="abrir-fotos"><IconoMas /></button>
          <BandejaDeFotos agentes={agentes} alAbrir={alAbrirFotos} />
          <textarea
            ref={campo} className="caja-escribir__texto" rows={1} value={texto} readOnly={e.enviando} onChange={(x) => poner(x.target.value)} onKeyDown={tecla}
            placeholder={t(e.encargo && elegido === null ? 'muelle.ph.encargo' : e.agentes.some((v) => v.deAhora) ? 'muelle.ph.cambio' : 'muelle.ph.pieza')} aria-label={t('muelle.escribir')} data-hace="escribir-al-agente"
          />
          <span className="caja-escribir__a miga-selector">
            <span aria-hidden="true">{t('muelle.a')}</span>
            <select value={e.elegida ?? ''} disabled={e.enviando} onChange={(x) => agentes.elegir(x.target.value || null)} aria-label={t('muelle.aQuien')} data-hace="elegir-destino">
              {destinos.map((v) => <option key={v.sesion} value={v.sesion}>{v.nombre}{v.vivo ? '' : t('muelle.cerrado')}</option>)}
              <option value="">{t(e.encargo ? 'muelle.encargoNuevoMin' : 'muelle.agenteNuevoMin')}</option>
            </select>
            <IconoAbajo />
          </span>
          <Luego hara={HARA.dictar} lado="arriba-izquierda">
            {(id) => <button type="button" className="boton-icono" disabled aria-disabled="true" aria-describedby={id} aria-label={t('muelle.dictar')}><IconoMicro /></button>}
          </Luego>
          <button type="button" className="boton-redondo" disabled={e.enviando || porQueNo !== null} title={porQueNo ?? (e.enviando ? t('muelle.enviando') : undefined)} aria-label={t('muelle.enviar')} onClick={() => void enviar()} data-hace="enviar"><IconoEnviar /></button>
        </div>
        {sinSitio && <p className="muelle__pie" data-sin-carpeta>{t('muelle.faltaCarpeta')}<ElegirCarpeta texto={t('muelle.elegirCarpeta')} /></p>}
        {noCabe && !sinSitio && <p className="muelle__pie" role="status" data-no-cabe>{textoDeLleno(enMarcha.map((v) => v.nombre))}</p>}
        {elegido === null && !sinSitio && !noCabe && (e.conexion === 'lista' ? <ConQue agentes={agentes} e={e} /> : <p className="muelle__pie">{t(e.conexion === 'conectando' ? 'muelle.preguntando' : 'muelle.noSeSabeAgentes')}</p>)}
        {fuera && (
          <p className="muelle__pie" data-fuera>
            {t('muelle.fuera', { nombre: elegido.nombre })}{' '}
            <button type="button" className="boton boton--secundario boton--peq" disabled={elegido.accion !== null} onClick={() => void agentes.retomarAgente(elegido.sesion)} data-hace="retomar-desde-la-caja">{t(elegido.accion === 'retomando' ? 'muelle.retomando' : 'muelle.retomarlo')}</button>{' '}
            {t('muelle.oElige')}
            <Otro e={e} menos={elegido.sesion} />
            {elegido.aviso && <span role="alert" data-aviso-retomar> {elegido.aviso.titulo} {elegido.aviso.texto}</span>}
          </p>
        )}
        {!fuera && elegido?.topado != null && <p className="muelle__pie" data-pie-tope>{t('muelle.paroTope')}</p>}
      </div>
    </>
  )
}
