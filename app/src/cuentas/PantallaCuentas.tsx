// Ajustes → Cuentas (boceto M2 con «vale» de Ale, 21-12): la lista de cuentas con borrar, «Modelos del equipo» y la nota de
// Claude Code; «Añadir cuenta» → elegir proveedor (en la nube, en este equipo, otro) → sus datos → «Comprobar» → guardar.
// La clave va en un campo de contraseña, solo en el estado de este formulario y en el mensaje que la manda; se borra al
// guardar, al cancelar y al salir. Nada de lo que se enseña la lleva.
import { useCallback, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore, type ReactElement, type ReactNode } from 'react'
import type { ComprobacionCuenta, CuentaDeLista, ModelosLocales, ProveedorDeLista, PuenteAgentes } from '../api/agentes.ts'
import { puenteDeAgentes } from '../agentes.ts'
import { IconoMas, IconoVeredicto, IconoVolver, type TonoIcono } from '../componentes/iconos.tsx'
import { IconoInfo } from '../ajustes/iconos.tsx'
import { lista, t } from '../idioma/idioma.ts'
import { useIdioma } from '../idioma/react.ts'
import {
  accesoElegido, alCambiarCuentas, alPedirCuentas, avisarCambioDeCuentas, DIRECCION_DE_SERIE, esLocal, filaDeLocal, formularioDe, guardandoCuenta, hostDe, leerComprobacion, leerCuentas, leerGuardada, leerLocales,
  leerNada, leerProveedores, lineaDeCuenta, lineaDeSaldo, localChoice, LOCALES, MAX_NOMBRE, modelosParaElegir, paraMandar, pedir, pide, pideEspacio, PLAZO_MS, ponerGuardando, seComprueba, sinClave, sinPrecio,
  suscribirGuardando, tomarDestino, type CampoFormulario, type Contestado, type Destino, type Formulario, type Local,
} from './cuentas.ts'
import { NemotronEntry, NemotronView } from './NemotronView.tsx'
import { avisoDeProveedor, datosDeProveedor, nombreDeAcceso, nombreDeProveedor, notaDeAcceso, notaDeModelo, tarjetaDeProveedor } from './textos.ts'

type Cargando<T> = { estado: 'cargando' } | { estado: 'listo'; dato: T } | { estado: 'mal'; texto: string }
/** `nemotron`: back from the view of the Nemotron models, on the row that led to it. `modelo`: the one to pick if the program has it. */
type Vista = { que: 'lista'; bajar?: boolean; nemotron?: boolean } | { que: 'elegir'; nemotron?: boolean } | { que: 'formulario'; proveedor: string; modelo?: string } | { que: 'nemotron'; desde: 'lista' | 'elegir' }

const vistaDe = (d: Destino | null): Vista => (d === 'elegir' ? { que: 'elegir' } : { que: 'lista', bajar: d === 'modelos' })

function deContestado<T>(r: Contestado<T>): Cargando<T> {
  return r.ok ? { estado: 'listo', dato: r.dato } : { estado: 'mal', texto: r.texto }
}

/** La sección entera. `alUsarDesdeTuAgente`: lleva a esa sección de la hoja (la nota de Claude Code). */
export function SeccionCuentas({ alUsarDesdeTuAgente }: { alUsarDesdeTuAgente: () => void }): ReactElement {
  useIdioma()
  const puente = useMemo(() => puenteDeAgentes(window.talosAgentes), [])
  if (!puente) {
    return (
      <div className="cuentas" data-cuentas>
        <Titulo />
        <p className="ajustes-nota" data-cuentas-sin-lanzador>{t('cuentas.sinLanzador')}</p>
      </div>
    )
  }
  return <ConLanzador puente={puente} alUsarDesdeTuAgente={alUsarDesdeTuAgente} />
}

function Titulo(): ReactElement {
  return <div className="hoja-titulo"><h1>{t('cuentas.titulo')}</h1><p>{t('cuentas.subtitulo')}</p></div>
}

function ConLanzador({ puente, alUsarDesdeTuAgente }: { puente: PuenteAgentes; alUsarDesdeTuAgente: () => void }): ReactElement {
  const [vista, setVista] = useState<Vista>(() => vistaDe(tomarDestino()))
  const [proveedores, setProveedores] = useState<Cargando<ProveedorDeLista[]>>({ estado: 'cargando' })
  const [cuentas, setCuentas] = useState<Cargando<CuentaDeLista[]>>({ estado: 'cargando' })
  const [locales, setLocales] = useState<Record<Local, Cargando<ModelosLocales>>>({ ollama: { estado: 'cargando' }, lmstudio: { estado: 'cargando' } })
  const [guardada, setGuardada] = useState<string | null>(null)
  const vivo = useRef(true)
  useEffect(() => () => { vivo.current = false }, [])

  const leerLista = useCallback(async () => {
    setProveedores({ estado: 'cargando' })
    const r = deContestado(await pedir(puente, { tipo: 'proveedores.listar' }, leerProveedores))
    if (vivo.current) setProveedores(r)
  }, [puente])
  const leerSusCuentas = useCallback(async () => {
    const r = deContestado(await pedir(puente, { tipo: 'cuentas.listar' }, leerCuentas))
    if (vivo.current) setCuentas(r)
  }, [puente])
  const mirarLocal = useCallback(async (id: Local) => {
    setLocales((l) => ({ ...l, [id]: { estado: 'cargando' } }))
    const r = deContestado(await pedir(puente, { tipo: 'modelos.locales', proveedor: id }, leerLocales))
    if (vivo.current) setLocales((l) => ({ ...l, [id]: r }))
  }, [puente])

  useEffect(() => {
    void leerLista()
    void leerSusCuentas()
    for (const id of LOCALES) void mirarLocal(id)
  }, [leerLista, leerSusCuentas, mirarLocal])
  // Pedido desde la columna con la hoja ya abierta aquí.
  useEffect(() => alPedirCuentas(() => setVista(vistaDe(tomarDestino()))), [])
  // Se guardó o se borró una, también si quien lo pidió ya no está o se contestó tarde.
  useEffect(() => alCambiarCuentas(() => void leerSusCuentas()), [leerSusCuentas])

  const lista = proveedores.estado === 'listo' ? proveedores.dato : []
  const alGuardar = (c: CuentaDeLista) => {
    setGuardada(c.nombre)
    setVista({ que: 'lista' })
  }

  if (vista.que === 'nemotron') {
    return (
      <div className="cuentas" data-cuentas data-vista="nemotron">
        <NemotronView bridge={puente} ollama={locales.ollama.estado === 'listo' ? locales.ollama.dato : null} backTo={t(vista.desde === 'elegir' ? 'cuentas.migas.anadir' : 'cuentas.migas.volver')}
          onBack={() => setVista({ que: vista.desde, nemotron: true })} onAdd={(proveedor, modelo) => setVista({ que: 'formulario', proveedor, modelo })} />
      </div>
    )
  }
  if (vista.que === 'elegir') {
    return (
      <div className="cuentas" data-cuentas data-vista="elegir">
        <Migas paso={1} alVolver={() => setVista({ que: 'lista' })} />
        {cuentas.estado === 'mal' && <NoSeSabenCuentas texto={cuentas.texto} alReintentar={() => void leerSusCuentas()} />}
        <Elegir proveedores={proveedores} locales={locales} alReintentar={() => void leerLista()} alElegir={(id) => setVista({ que: 'formulario', proveedor: id })}
          alNemotron={() => setVista({ que: 'nemotron', desde: 'elegir' })} deNemotron={vista.nemotron === true} />
      </div>
    )
  }
  if (vista.que === 'formulario') {
    const p = lista.find((x) => x.id === vista.proveedor)
    if (p) {
      return (
        <div className="cuentas" data-cuentas data-vista="formulario" data-proveedor={p.id}>
          <FormularioCuenta key={p.id} puente={puente} p={p} modelo={vista.modelo} alVolver={() => setVista({ que: 'lista' })} alElegirOtro={() => setVista({ que: 'elegir' })} alGuardar={alGuardar} />
        </div>
      )
    }
  }
  return (
    <div className="cuentas" data-cuentas data-vista="lista">
      <Titulo />
      {guardada !== null && <p className="ajustes-aviso estado--bien" role="status" data-cuenta-guardada>{t('cuentas.guardada', { nombre: guardada })}</p>}
      <TusCuentas puente={puente} cuentas={cuentas} proveedores={lista} locales={locales} alReintentar={() => void leerSusCuentas()}
        alBorrada={(id) => { setGuardada(null); setCuentas((c) => (c.estado === 'listo' ? { estado: 'listo', dato: c.dato.filter((x) => x.id !== id) } : c)); avisarCambioDeCuentas(null) }}
        alAñadir={() => { setGuardada(null); setVista({ que: 'elegir' }) }} />
      <ModelosDelEquipo proveedores={lista} locales={locales} alMirar={(id) => void mirarLocal(id)} bajar={vista.que === 'lista' && vista.bajar === true}
        alNemotron={() => setVista({ que: 'nemotron', desde: 'lista' })} deNemotron={vista.que === 'lista' && vista.nemotron === true} />
      <Bloque id="cuentas-claude" titulo={t('cuentas.claude.titulo')}>
        <div className="ajuste ajuste--primero">
          <div><div className="ajuste__nombre">{t('cuentas.claude.nombre')}</div><div className="ajuste__texto">{t('cuentas.claude.texto')}</div></div>
          <div className="ajuste__control"><button type="button" className="boton boton--secundario" onClick={alUsarDesdeTuAgente} data-hace="cuentas-usar-desde-tu-agente">{t('cuentas.claude.boton')}</button></div>
        </div>
      </Bloque>
    </div>
  )
}

function Bloque({ id, titulo, texto, children }: { id: string; titulo: string; texto?: string; children: ReactNode }): ReactElement {
  return (
    <section className="bloque" data-bloque={id} aria-label={titulo}>
      <div className="bloque__cabecera"><div className="bloque__textos"><h2 className="bloque__titulo">{titulo}</h2>{texto && <p className="bloque__texto">{texto}</p>}</div></div>
      <div className="bloque__cuerpo">{children}</div>
    </section>
  )
}

const Insignia = ({ tono, children }: { tono: 'bien' | 'mirar' | 'contorno'; children: ReactNode }) => <span className={`insignia insignia--${tono}`}>{children}</span>

// ---------------------------------------------------------------- la lista

/** No se sabe qué cuentas hay (`cuentas.json` roto o ilegible, o el lanzador no contesta): en la lista y antes de escribir otra clave. */
function NoSeSabenCuentas({ texto, alReintentar }: { texto: string; alReintentar: () => void }): ReactElement {
  return (
    <div className="ajuste ajuste--primero" data-cuentas-no-se-sabe>
      <p className="ajustes-aviso estado--mirar" role="alert">{t('cuentas.tuyas.noSeSabe', { texto })}</p>
      <div className="ajuste__control"><button type="button" className="boton boton--secundario boton--peq" onClick={alReintentar} data-hace="cuentas-reintentar">{t('cuentas.reintentar')}</button></div>
    </div>
  )
}

function TusCuentas({ puente, cuentas, proveedores, locales, alReintentar, alBorrada, alAñadir }: {
  puente: PuenteAgentes; cuentas: Cargando<CuentaDeLista[]>; proveedores: ProveedorDeLista[]; locales: Record<Local, Cargando<ModelosLocales>>
  alReintentar: () => void; alBorrada: (id: string) => void; alAñadir: () => void
}): ReactElement {
  const [confirmar, setConfirmar] = useState<string | null>(null)
  const [borrando, setBorrando] = useState<string | null>(null)
  const [mal, setMal] = useState<{ id: string; texto: string } | null>(null)
  const borrar = async (id: string) => {
    setBorrando(id)
    setMal(null)
    const r = await pedir(puente, { tipo: 'cuenta.borrar', cuenta: id }, leerNada, PLAZO_MS, () => alBorrada(id))
    setBorrando(null)
    setConfirmar(null)
    if (r.ok) alBorrada(id)
    else setMal({ id, texto: r.texto })
  }
  const filas = cuentas.estado === 'listo' ? cuentas.dato : []
  return (
    <Bloque id="cuentas-tuyas" titulo={t('cuentas.tuyas.titulo')} texto={t('cuentas.tuyas.texto')}>
      {cuentas.estado === 'cargando' && <p className="ajustes-nota">{t('cuentas.tuyas.preguntando')}</p>}
      {cuentas.estado === 'mal' && <NoSeSabenCuentas texto={cuentas.texto} alReintentar={alReintentar} />}
      {cuentas.estado === 'listo' && filas.length === 0 && <p className="ajustes-nota" data-cuentas-ninguna>{t('cuentas.tuyas.ninguna')}</p>}
      {filas.map((c) => {
        const p = proveedores.find((x) => x.id === (c.tipo === 'clave_api' ? 'anthropic' : c.proveedor)) ?? null
        const local = p !== null && esLocal(p.id)
        const loc = local ? locales[p.id as Local] : null
        const avisoLocal = loc?.estado === 'listo' ? loc.dato.modelos.find((m) => m.id === c.modelo)?.aviso ?? null : null
        const que = c.tipo === 'clave_api' ? t('cuentas.fila.antes') : [local ? t('cuentas.fila.enTuEquipo') : p ? nombreDeProveedor(p) : c.proveedor, c.modelo].filter(Boolean).join(' · ')
        const insignia = !c.para_lanzar ? <Insignia tono="mirar">{t('cuentas.insignia.noSirve')}</Insignia>
          : c.tipo === 'clave_api' ? <Insignia tono="contorno">{t('cuentas.insignia.sinComprobar')}</Insignia>
          : p && !pide(p, 'clave') && !pide(p, 'clave_opcional') ? <Insignia tono="contorno">{t('cuentas.insignia.sinClave')}</Insignia>
          : c.comprobada === true ? <Insignia tono="bien">{t('cuentas.insignia.comprobada')}</Insignia>
          : <Insignia tono="mirar">{t('cuentas.insignia.sinComprobar')}</Insignia>
        const linea = lineaDeCuenta(c, p)
        return (
          <div key={c.id} className="ajuste cuenta-fila" data-cuenta={c.id}>
            <div>
              <div className="ajuste__nombre"><span data-cuenta-nombre>{c.nombre}</span> <span className="texto-3 texto-peq">· {que}</span> {insignia}</div>
              {(linea || avisoLocal) && <div className="ajuste__texto">{avisoLocal && <span className="texto-mirar">{avisoLocal} </span>}{linea}</div>}
              {mal?.id === c.id && <p className="ajustes-aviso estado--falla" role="alert">{t('cuentas.borrar.mal', { texto: mal.texto })}</p>}
            </div>
            <div className="ajuste__control">
              {confirmar === c.id ? (
                <>
                  <span className="texto-peq confirmar">{t('cuentas.borrar.pregunta')}</span>
                  <button type="button" className="boton boton--peq boton--peligro" disabled={borrando !== null} onClick={() => void borrar(c.id)} data-hace="cuentas-borrar-si">{borrando === c.id ? t('cuentas.borrar.borrando') : t('cuentas.borrar.si')}</button>
                  <button type="button" className="boton boton--secundario boton--peq" disabled={borrando !== null} onClick={() => setConfirmar(null)} data-hace="cuentas-borrar-no">{t('cuentas.borrar.no')}</button>
                </>
              ) : (
                <button type="button" className="boton boton--fantasma boton--peq" aria-label={t('cuentas.borrar.etiqueta', { nombre: c.nombre })} onClick={() => { setMal(null); setConfirmar(c.id) }} data-hace="cuentas-borrar">{t('cuentas.borrar')}</button>
              )}
            </div>
          </div>
        )
      })}
      <div className="cuentas-pie">
        <button type="button" className="boton boton--contorno" onClick={alAñadir} data-hace="cuentas-anadir"><IconoMas />{t('cuentas.anadir')}</button>
      </div>
    </Bloque>
  )
}

function ModelosDelEquipo({ proveedores, locales, alMirar, bajar, alNemotron, deNemotron }: {
  proveedores: ProveedorDeLista[]; locales: Record<Local, Cargando<ModelosLocales>>; alMirar: (id: Local) => void; bajar: boolean; alNemotron: () => void; deNemotron: boolean
}): ReactElement {
  const caja = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (bajar) caja.current?.scrollIntoView({ block: 'start' })
  }, [bajar])
  const ids = LOCALES.filter((id) => proveedores.length === 0 || proveedores.some((p) => p.id === id))
  return (
    <div ref={caja} className="cuentas-equipo">
      <Bloque id="cuentas-equipo" titulo={t('cuentas.equipo.titulo')} texto={t('cuentas.equipo.texto')}>
        {ids.map((id) => {
          const p = proveedores.find((x) => x.id === id)
          const nombre = p ? nombreDeProveedor(p) : id
          const l = locales[id]
          return (
            <div key={id} data-equipo={id}>
              <div className="ajuste cuentas-equipo__fila">
                <div>
                  <div className="ajuste__nombre">{nombre}{' '}
                    {l.estado === 'cargando' ? <Insignia tono="contorno">{t('cuentas.equipo.mirando')}</Insignia>
                      : l.estado === 'listo' && l.dato.en_marcha ? <Insignia tono="bien">{t('cuentas.equipo.enMarcha')}</Insignia>
                      : <Insignia tono="contorno">{t('cuentas.equipo.noContesta')}</Insignia>}
                  </div>
                  {l.estado !== 'cargando' && <div className="ajuste__texto" data-equipo-texto>{l.estado === 'listo' ? l.dato.texto : l.texto}</div>}
                </div>
                <div className="ajuste__control">
                  <button type="button" className="boton boton--secundario boton--peq" disabled={l.estado === 'cargando'} aria-label={t('cuentas.equipo.volverAMirarDe', { proveedor: nombre })} onClick={() => alMirar(id)} data-hace="cuentas-volver-a-mirar">{t('cuentas.equipo.volverAMirar')}</button>
                </div>
              </div>
              {l.estado === 'listo' && l.dato.modelos.length > 0 && <TablaLocales modelos={l.dato.modelos} />}
            </div>
          )
        })}
        <NemotronEntry onOpen={alNemotron} focus={deNemotron} />
      </Bloque>
    </div>
  )
}

function TablaLocales({ modelos, elegido, alElegir }: { modelos: ModelosLocales['modelos']; elegido?: string; alElegir?: (id: string) => void }): ReactElement {
  const nombre = useId()
  return (
    <table className={`tabla${alElegir ? ' tabla--elegir' : ''}`} data-tabla-locales>
      <thead><tr>
        {alElegir && <th><span className="solo-lector">{t('cuentas.equipo.col.elegir')}</span></th>}
        <th>{t('cuentas.equipo.col.modelo')}</th><th>{t('cuentas.equipo.col.tamano')}</th><th>{t('cuentas.equipo.col.contexto')}</th><th>{t('cuentas.equipo.col.donde')}</th><th>{t('cuentas.equipo.col.aviso')}</th>
      </tr></thead>
      <tbody>
        {modelos.map((m) => {
          const f = filaDeLocal(m)
          const es = elegido === m.id
          return (
            <tr key={m.id} className={es ? 'es-elegida' : undefined} onClick={alElegir ? () => alElegir(m.id) : undefined} data-modelo-local={m.id}>
              {alElegir && <td><input type="radio" name={nombre} checked={es} onChange={() => alElegir(m.id)} aria-label={t('cuentas.equipo.elegirModelo', { modelo: m.id })} /></td>}
              <td className="mono">{m.id}</td>
              <td className="sec una-linea">{f.tamano}</td>
              <td className="sec una-linea">{f.contexto}</td>
              <td>{m.en_equipo ? <Insignia tono="bien">{t('cuentas.equipo.enTuEquipo')}</Insignia> : <Insignia tono="mirar">{t('cuentas.equipo.enLaNube')}</Insignia>}</td>
              <td className={m.aviso && m.en_equipo ? 'texto-mirar' : 'sec'}>{m.aviso ?? ''}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

// ---------------------------------------------------------------- añadir: migas y elegir proveedor

function Migas({ paso, alVolver, alAñadir, quieto = false }: { paso: 1 | 2 | 3; alVolver: () => void; alAñadir?: () => void; quieto?: boolean }): ReactElement {
  const pasos = [t('cuentas.paso.proveedor'), t('cuentas.paso.datos'), t('cuentas.paso.guardar')]
  return (
    <div className="cabeza-alta">
      <nav aria-label={t('cuentas.migas')} className="cabeza-alta">
        <button type="button" className="boton boton--texto" disabled={quieto} onClick={alVolver} data-hace="cuentas-volver"><IconoVolver />{t('cuentas.migas.volver')}</button>
        <span className="miga-barra" aria-hidden="true">/</span>
        {alAñadir ? <button type="button" className="boton boton--texto" disabled={quieto} onClick={alAñadir} data-hace="cuentas-otro-proveedor">{t('cuentas.migas.anadir')}</button> : <span className="texto-peq" aria-current="page">{t('cuentas.migas.anadir')}</span>}
      </nav>
      <ol className="pasos" aria-label={t('cuentas.pasos')}>
        {pasos.map((x, i) => (
          <li key={i} className={`paso${i + 1 === paso ? ' es-actual' : i + 1 < paso ? ' es-hecho' : ''}`} aria-current={i + 1 === paso ? 'step' : undefined}><b>{i + 1}</b>{x}</li>
        ))}
      </ol>
    </div>
  )
}

function Elegir({ proveedores, locales, alReintentar, alElegir, alNemotron, deNemotron }: {
  proveedores: Cargando<ProveedorDeLista[]>; locales: Record<Local, Cargando<ModelosLocales>>; alReintentar: () => void; alElegir: (id: string) => void; alNemotron: () => void; deNemotron: boolean
}): ReactElement {
  if (proveedores.estado === 'cargando') return <p className="ajustes-nota">{t('cuentas.elegir.preguntando')}</p>
  if (proveedores.estado === 'mal') {
    return (
      <div>
        <p className="ajustes-aviso estado--mirar" role="alert">{t('cuentas.elegir.noSeSabe', { texto: proveedores.texto })}</p>
        <button type="button" className="boton boton--secundario boton--peq" onClick={alReintentar}>{t('cuentas.reintentar')}</button>
      </div>
    )
  }
  const l = proveedores.dato
  const probados = l.filter((p) => !p.sin_probar).map(nombreDeProveedor)
  const grupo = (g: ProveedorDeLista['grupo']) => l.filter((p) => p.grupo === g)
  const tarjeta = (p: ProveedorDeLista) => {
    let texto: ReactNode = tarjetaDeProveedor(p) ?? datosDeProveedor(p)
    let chip: ReactNode = p.id === 'compatible' ? <Insignia tono="contorno">{t('cuentas.chip.pideModelos')}</Insignia>
      : p.se_comprueba ? <Insignia tono="contorno">{t('cuentas.chip.compruebaClave')}</Insignia> : <Insignia tono="mirar">{t('cuentas.chip.sinComprobacion')}</Insignia>
    if (esLocal(p.id)) {
      const c = locales[p.id]
      if (c.estado === 'cargando') { texto = t('cuentas.tarjeta.mirando'); chip = <Insignia tono="contorno">{t('cuentas.equipo.mirando')}</Insignia> }
      else if (c.estado === 'listo' && c.dato.en_marcha) { texto = t('cuentas.tarjeta.enMarcha', { n: c.dato.modelos.length }); chip = <Insignia tono="bien">{t('cuentas.equipo.enMarcha')}</Insignia> }
      else { texto = t('cuentas.tarjeta.noContesta', { host: hostDe(DIRECCION_DE_SERIE[p.id]!) }); chip = <Insignia tono="contorno">{t('cuentas.equipo.noContesta')}</Insignia> }
    }
    return (
      <button key={p.id} type="button" className="tarjeta tarjeta--prov" onClick={() => alElegir(p.id)} data-hace="cuentas-elegir-proveedor" data-valor={p.id}>
        <div className="tarjeta__nombre">{nombreDeProveedor(p)}</div>
        <div className="tarjeta__texto">{texto}</div>
        <div className="tarjeta__chips">{chip}{!p.sin_probar && <Insignia tono="bien">{t('cuentas.chip.probado')}</Insignia>}</div>
      </button>
    )
  }
  const nube = grupo('nube')
  return (
    <>
      <div className="hoja-titulo"><h1>{t('cuentas.elegir.titulo')}</h1><p data-probados>{probados.length > 0 ? t('cuentas.elegir.probados', { nombres: lista(probados) }) : t('cuentas.elegir.ningunoProbado')}</p></div>
      {nube.length > 0 && <>
        <div className="rotulo-gris">{t('cuentas.grupo.nube')} <span className="rotulo-gris__cuenta">{t('cuentas.grupo.nubeNota', { n: nube.length })}</span></div>
        <div className="tarjetas tarjetas--3" data-grupo="nube">{nube.map(tarjeta)}</div>
      </>}
      {grupo('equipo').length > 0 && <>
        <div className="rotulo-gris">{t('cuentas.grupo.equipo')} <span className="rotulo-gris__cuenta">{t('cuentas.grupo.equipoNota')}</span></div>
        <div className="tarjetas tarjetas--3" data-grupo="equipo">{grupo('equipo').map(tarjeta)}</div>
        <NemotronEntry onOpen={alNemotron} focus={deNemotron} />
      </>}
      {grupo('otro').length > 0 && <>
        <div className="rotulo-gris">{t('cuentas.grupo.otro')}</div>
        <div className="tarjetas tarjetas--3" data-grupo="otro">{grupo('otro').map(tarjeta)}</div>
      </>}
      <p className="nota-baja">{t('cuentas.elegir.noEstan')}</p>
    </>
  )
}

// ---------------------------------------------------------------- añadir: los datos, comprobar y guardar

type Comprobado = { version: number; r: ComprobacionCuenta } | null
type Mirado = { version: number; locales: Cargando<ModelosLocales>; comprobacion: ComprobacionCuenta | null } | null
type FalloGuardar = { codigo: string; texto: string } | null

function Fila({ nombre, para, ayuda, mal, children }: { nombre: string; para?: string; ayuda?: ReactNode; mal?: string; children: ReactNode }): ReactElement {
  return (
    <div className="formulario__fila">
      {para ? <label className="formulario__nombre" htmlFor={para}>{nombre}</label> : <span className="formulario__nombre">{nombre}</span>}
      <div className="formulario__valor">
        {children}
        {ayuda && <div className="formulario__ayuda">{ayuda}</div>}
        {mal && <div className="formulario__mal" role="alert" data-mal>{mal}</div>}
      </div>
    </div>
  )
}

function Resultado({ tono, titulo, children, datos }: { tono: 'bien' | 'falla' | 'mirar' | 'neutro'; titulo: string; children?: ReactNode; datos?: string }): ReactElement {
  const icono: TonoIcono = tono === 'neutro' ? 'sin_hacer' : tono
  return (
    <div className={`resultado resultado--${tono}`} role="status" data-resultado={datos ?? tono}>
      <span className={`estado--${tono === 'neutro' ? 'sin-hacer' : tono}`}><IconoVeredicto tono={icono} /></span>
      <div><div className="resultado__titulo">{titulo}</div>{children}</div>
    </div>
  )
}

function FormularioCuenta({ puente, p, modelo, alVolver, alElegirOtro, alGuardar }: {
  puente: PuenteAgentes; p: ProveedorDeLista; modelo?: string; alVolver: () => void; alElegirOtro: () => void; alGuardar: (c: CuentaDeLista) => void
}): ReactElement {
  const [f, setF] = useState<Formulario>(() => ({ ...formularioDe(p), ...(modelo === undefined ? {} : { modelo }) }))
  /** Sube con cada cambio de lo que se comprueba (clave, acceso, espacio, dirección, API): un resultado de antes ya no vale. */
  const [version, setVersion] = useState(0)
  const [mal, setMal] = useState<Partial<Record<CampoFormulario, string>>>({})
  const [comprobando, setComprobando] = useState(false)
  const [comprobado, setComprobado] = useState<Comprobado>(null)
  const [mirado, setMirado] = useState<Mirado>(null)
  const guardando = useSyncExternalStore(suscribirGuardando, guardandoCuenta)
  const [fallo, setFallo] = useState<FalloGuardar>(null)
  const [sinAlmacen, setSinAlmacen] = useState(false)
  const vivo = useRef(true)
  useEffect(() => () => { vivo.current = false }, [])
  const id = useId()
  const local = esLocal(p.id)
  const nombre = nombreDeProveedor(p)
  const conLlamada = seComprueba(p, f)
  const clave = f.clave

  const poner = (k: CampoFormulario, v: string) => {
    setF((x) => ({ ...x, [k]: v }))
    setMal((m) => ({ ...m, [k]: undefined }))
    setFallo(null)
    if (k !== 'nombre' && k !== 'modelo') setVersion((n) => n + 1)
    if (k === 'clave') setSinAlmacen(false)
  }
  const salir = (a: () => void) => {
    setF((x) => ({ ...x, clave: '' }))
    a()
  }

  // Los del equipo: qué hay (y si está en marcha) al abrir y con «Volver a mirar».
  const mirar = useCallback(async (fo: Formulario, v: number) => {
    const m = paraMandar(p, fo, false)
    if (!m.ok) {
      setMal(m.mal)
      return
    }
    setMirado({ version: v, locales: { estado: 'cargando' }, comprobacion: null })
    const [l, c] = await Promise.all([
      pedir(puente, { tipo: 'modelos.locales', proveedor: p.id as Local, ...(m.clave ? { clave: m.clave } : {}), ...(m.opciones ? { opciones: m.opciones } : {}) }, leerLocales),
      pedir(puente, { tipo: 'cuenta.comprobar', proveedor: p.id, ...(m.clave ? { clave: m.clave } : {}), ...(m.opciones ? { opciones: m.opciones } : {}) }, leerComprobacion),
    ])
    if (!vivo.current) return
    const loc = deContestado(l)
    setMirado({ version: v, locales: loc, comprobacion: c.ok ? c.dato : null })
    if (loc.estado === 'listo') setF((x) => ({ ...x, modelo: localChoice(x.modelo, modelo, loc.dato.modelos).model }))
  }, [p, puente, modelo])
  const primera = useRef(true)
  useEffect(() => {
    if (local && primera.current) {
      primera.current = false
      void mirar(f, version)
    }
  }, [local, mirar, f, version])

  const comprobar = async () => {
    const m = paraMandar(p, f, false)
    setFallo(null)
    if (!m.ok) {
      setMal(m.mal)
      return
    }
    setComprobando(true)
    const v = version
    const r = await pedir(puente, { tipo: 'cuenta.comprobar', proveedor: p.id, ...(m.clave ? { clave: m.clave } : {}), ...(m.opciones ? { opciones: m.opciones } : {}) }, leerComprobacion)
    if (!vivo.current) return
    setComprobando(false)
    if (r.ok) {
      setComprobado({ version: v, r: r.dato })
      const elegibles = modelosParaElegir(p, r.dato.modelos ?? null)
      setF((x) => (elegibles.some((e) => e.id === x.modelo) || (p.modelos.length === 0 && elegibles.length === 0) ? x : { ...x, modelo: elegibles[0]?.id ?? '' }))
    } else {
      setComprobado(null)
      setFallo({ codigo: r.codigo, texto: r.texto })
    }
  }

  const guardar = async () => {
    const m = paraMandar(p, f, true)
    setFallo(null)
    if (!m.ok) {
      setMal(m.mal)
      return
    }
    ponerGuardando(true)
    const r = await pedir(puente, { tipo: 'cuenta.guardar', nombre: m.nombre, proveedor: p.id, modelo: m.modelo, ...(m.clave ? { clave: m.clave } : {}), ...(m.opciones ? { opciones: m.opciones } : {}) }, leerGuardada, PLAZO_MS, (g) => {
      avisarCambioDeCuentas(vivo.current ? g.cuenta.id : null)
      if (vivo.current && !guardandoCuenta()) salir(() => alGuardar(g.cuenta))
    }).finally(() => ponerGuardando(false))
    // Aunque este formulario ya no esté, la lista y la columna tienen que saberlo.
    if (r.ok) avisarCambioDeCuentas(r.dato.cuenta.id)
    if (!vivo.current) return
    if (r.ok) {
      salir(() => alGuardar(r.dato.cuenta))
      return
    }
    if (r.codigo === 'sin_almacen') setSinAlmacen(true)
    else if (r.codigo === 'no_contesta' || r.codigo === 'raro') setFallo({ codigo: 'no_se_sabe', texto: t('cuentas.guardar.noSeSabe') })
    else setFallo({ codigo: r.codigo, texto: r.texto })
    if (r.codigo === 'clave_no_vale') setComprobado(null)
  }

  // Qué se puede guardar ya.
  const hecho = comprobado && comprobado.version === version ? comprobado.r : null
  const loc = mirado && mirado.version === version && mirado.locales.estado === 'listo' ? mirado.locales.dato : null
  const missing = local && loc !== null && loc.en_marcha && localChoice(f.modelo, modelo, loc.modelos).missing
  const comprobados = hecho?.modelos ?? null
  const elegibles = modelosParaElegir(p, comprobados)
  const escribirModelo = !local && p.modelos.length === 0 && hecho?.vale === true && elegibles.length === 0
  const modeloDeLista = p.modelos.find((m) => m.id === f.modelo)
  const listo = local ? loc !== null && loc.en_marcha && loc.modelos.some((m) => m.id === f.modelo)
    : conLlamada ? hecho?.vale === true && f.modelo.trim() !== ''
    : f.modelo.trim() !== ''
  const puedeGuardar = listo && !guardando && !comprobando && !sinAlmacen
  const porQue = !listo ? (local ? t('cuentas.guardar.antesLocal') : t('cuentas.guardar.antes')) : null
  const paso: 2 | 3 = hecho || loc?.en_marcha || (!local && !conLlamada) ? 3 : 2
  const subtitulo = local ? (p.id === 'ollama' ? t('cuentas.form.equipoOllama') : t('cuentas.form.equipo'))
    : p.id === 'compatible' ? t('cuentas.form.compatible') : p.protocolo === 'openai' ? t('cuentas.form.openai') : t('cuentas.form.anthropic')
  const acceso = accesoElegido(p, f)
  const aviso = avisoDeProveedor(p)
  const limpio = (s: string) => sinClave(s, clave)

  return (
    <>
      <Migas paso={paso} alVolver={() => salir(alVolver)} alAñadir={() => salir(alElegirOtro)} quieto={guardando} />
      <div className="hoja-titulo"><h1>{nombre}</h1><p>{subtitulo}</p></div>
      {p.sin_probar && <p className="aviso-cuenta" data-sin-probar><span className="estado--mirar"><IconoVeredicto tono="mirar" /></span><span>{t('cuentas.form.sinProbar')}</span></p>}
      <div className="formulario" data-formulario>
        <Fila nombre={t('cuentas.campo.nombre')} para={`${id}-nombre`} mal={mal.nombre}>
          <input id={`${id}-nombre`} className="campo campo--largo" value={f.nombre} maxLength={MAX_NOMBRE} onChange={(e) => poner('nombre', e.target.value)} data-campo="nombre" />
        </Fila>
        {pide(p, 'acceso') && (
          <Fila nombre={t('cuentas.campo.acceso')} para={`${id}-acceso`} ayuda={<>{t('cuentas.campo.accesoAyuda')}{acceso && notaDeAcceso(p, acceso) ? ` ${notaDeAcceso(p, acceso)}` : ''}</>}>
            <select id={`${id}-acceso`} className="campo campo--largo" value={f.acceso} onChange={(e) => poner('acceso', e.target.value)} data-campo="acceso">
              {p.accesos.map((a) => <option key={a.id} value={a.id}>{nombreDeAcceso(p, a)}</option>)}
            </select>
          </Fila>
        )}
        {pideEspacio(p, f) && (
          <Fila nombre={t('cuentas.campo.espacio')} para={`${id}-espacio`} ayuda={t('cuentas.campo.espacioAyuda')} mal={mal.espacio}>
            <input id={`${id}-espacio`} className="campo campo--largo mono" value={f.espacio} spellCheck={false} autoComplete="off" onChange={(e) => poner('espacio', e.target.value)} data-campo="espacio" />
          </Fila>
        )}
        {(pide(p, 'url') || pide(p, 'url_local')) && (
          <Fila nombre={t('cuentas.campo.direccion')} para={`${id}-url`} ayuda={pide(p, 'url_local') ? t('cuentas.campo.direccionLocal', { proveedor: nombre }) : t('cuentas.campo.direccionOtro')} mal={mal.url}>
            <input id={`${id}-url`} className="campo campo--largo mono" value={f.url} spellCheck={false} autoComplete="off" placeholder={DIRECCION_DE_SERIE[p.id] ?? 'https://'} onChange={(e) => poner('url', e.target.value)} data-campo="url" />
          </Fila>
        )}
        {pide(p, 'protocolo') && (
          <Fila nombre={t('cuentas.campo.api')}>
            <span className="segmentado" role="group" aria-label={t('cuentas.campo.api')}>
              {(['openai', 'anthropic'] as const).map((x) => (
                <button key={x} type="button" className="segmentado__opcion" aria-pressed={f.protocolo === x} onClick={() => poner('protocolo', x)} data-hace="cuentas-api" data-valor={x}>{t(x === 'openai' ? 'cuentas.campo.api.openai' : 'cuentas.campo.api.anthropic')}</button>
              ))}
            </span>
          </Fila>
        )}
        {(pide(p, 'clave') || pide(p, 'clave_opcional')) && (
          <Fila nombre={t('cuentas.campo.clave')} para={`${id}-clave`} mal={mal.clave}
            ayuda={pide(p, 'clave') ? t('cuentas.campo.claveAyuda') : p.id === 'lmstudio' ? t('cuentas.campo.claveLmstudio') : t('cuentas.campo.claveOpcionalAyuda')}>
            {/* Sin `value`: React copiaría la clave al atributo `value` del HTML. Así solo está en el campo y en el estado. */}
            <input id={`${id}-clave`} className="campo campo--largo mono" type="password" defaultValue="" autoComplete="off" spellCheck={false}
              placeholder={pide(p, 'clave') ? undefined : t('cuentas.campo.claveOpcional')} onChange={(e) => poner('clave', e.target.value)} data-campo="clave" />
          </Fila>
        )}
        {!local && (
          <Fila nombre={t('cuentas.campo.modelo')} para={`${id}-modelo`} mal={mal.modelo}
            ayuda={p.modelos.length > 0 ? `${t('cuentas.campo.modeloLista', { proveedor: nombre })}${modeloDeLista && notaDeModelo(p, modeloDeLista) ? ` ${notaDeModelo(p, modeloDeLista)}` : ''}` : escribirModelo ? t('cuentas.campo.modeloEscribir') : p.id === 'compatible' ? t('cuentas.campo.modeloDelServidor') : t('cuentas.campo.modeloAlComprobar', { proveedor: nombre })}>
            {escribirModelo
              ? <input id={`${id}-modelo`} className="campo campo--largo mono" value={f.modelo} spellCheck={false} autoComplete="off" onChange={(e) => poner('modelo', e.target.value)} data-campo="modelo" />
              : (
                <select id={`${id}-modelo`} className="campo campo--largo" value={f.modelo} disabled={elegibles.length === 0} onChange={(e) => poner('modelo', e.target.value)} data-campo="modelo">
                  {elegibles.length === 0 && <option value="">{t('cuentas.campo.modeloAntes')}</option>}
                  {elegibles.map((m) => <option key={m.id} value={m.id}>{m.texto}</option>)}
                </select>
              )}
          </Fila>
        )}
        <div className="datos"><IconoInfo /><span><b>{t('cuentas.datos')}</b> {datosDeProveedor(p)}</span></div>
        {aviso && !local && <div className="datos" data-aviso-proveedor><span className="estado--mirar"><IconoVeredicto tono="mirar" /></span><span>{aviso}</span></div>}
      </div>

      {!local && conLlamada && (
        <div className="comprobar-fila">
          <button type="button" className="boton boton--secundario" disabled={comprobando || guardando} onClick={() => void comprobar()} data-hace="cuentas-comprobar">{comprobando ? t('cuentas.comprobando') : t('cuentas.comprobar')}</button>
          <span className="texto-mini texto-3">{p.id === 'compatible' ? t('cuentas.comprobar.ayudaOtro') : t('cuentas.comprobar.ayuda')}</span>
        </div>
      )}
      {!local && !conLlamada && (
        <Resultado tono="neutro" titulo={t('cuentas.sinLlamada.titulo', { proveedor: nombre })} datos="sin-llamada"><div className="resultado__texto">{t('cuentas.sinLlamada.texto')}</div></Resultado>
      )}
      {!local && hecho && (
        hecho.vale === true ? (
          <Resultado tono={hecho.sin_saldo ? 'mirar' : 'bien'} titulo={limpio(hecho.texto)} datos={hecho.sin_saldo ? 'sin-saldo' : 'vale'}>{(hecho.saldo ?? []).map((s, i) => <div key={i} className="resultado__texto">{lineaDeSaldo(s)}</div>)}</Resultado>
        ) : hecho.vale === false ? (
          <Resultado tono="falla" titulo={limpio(hecho.texto)} datos="no-vale"><div className="resultado__texto">{t('cuentas.resultado.noVale')}</div></Resultado>
        ) : (
          <Resultado tono="mirar" titulo={limpio(hecho.texto)} datos="no-se-sabe"><div className="resultado__texto">{t('cuentas.resultado.noSeSabe')}</div></Resultado>
        )
      )}

      {missing && <Resultado tono="mirar" titulo={t('cuentas.local.missing', { model: f.modelo, provider: nombre })} datos="local-missing"><div className="resultado__texto">{t('cuentas.local.missingText')}</div></Resultado>}
      {local && <Locales p={p} mirado={mirado && mirado.version === version ? mirado : null} elegido={f.modelo} alElegir={(m) => poner('modelo', m)} alMirar={() => void mirar(f, version)} limpio={limpio} />}

      {!local && modeloDeLista && sinPrecio(modeloDeLista) && p.grupo === 'nube' && (
        <p className="aviso-cuenta" data-sin-precio><span className="estado--mirar"><IconoVeredicto tono="mirar" /></span><span>{t('cuentas.sinPrecio')}</span></p>
      )}
      {sinAlmacen && (
        <Resultado tono="falla" titulo={t('cuentas.sinAlmacen.titulo')} datos="sin-almacen">
          <div className="resultado__texto">{t('cuentas.sinAlmacen.texto')}</div>
          <div className="resultado__texto">{t('cuentas.sinAlmacen.local')}</div>
        </Resultado>
      )}
      {fallo?.codigo === 'no_se_sabe' && <Resultado tono="mirar" titulo={fallo.texto} datos="no-se-sabe-si-guardo"><div className="resultado__texto">{t('cuentas.guardar.noSeSabeTexto')}</div></Resultado>}
      {fallo && fallo.codigo !== 'no_se_sabe' && <Resultado tono="falla" titulo={limpio(fallo.texto)} datos="fallo"><div className="resultado__texto">{t('cuentas.noGuardada')}</div></Resultado>}

      <div className="pie-form">
        <span className="texto-mini texto-3 pie-nota">
          {local ? (p.id === 'ollama' ? <>{t('cuentas.local.faltaOllama', { orden: '\u0000' }).split('\u0000')[0]}<span className="codigo-linea">ollama pull</span>{t('cuentas.local.faltaOllama', { orden: '\u0000' }).split('\u0000')[1]}</> : t('cuentas.local.faltaLmstudio'))
            : conLlamada ? t('cuentas.guardar.nota') : null}
        </span>
        <button type="button" className="boton boton--secundario" disabled={guardando} onClick={() => salir(alVolver)} data-hace="cuentas-cancelar">{t('cuentas.cancelar')}</button>
        <button type="button" className={conLlamada || local ? 'boton' : 'boton boton--secundario'} disabled={!puedeGuardar} aria-describedby={porQue ? `${id}-porque` : undefined} onClick={() => void guardar()} data-hace="cuentas-guardar">
          {guardando ? t('cuentas.guardando') : conLlamada || local ? t('cuentas.guardar') : t('cuentas.guardarSinComprobar')}
        </button>
        {porQue && <span id={`${id}-porque`} className="solo-lector">{porQue}</span>}
      </div>
    </>
  )
}

function Locales({ p, mirado, elegido, alElegir, alMirar, limpio }: { p: ProveedorDeLista; mirado: Mirado; elegido: string; alElegir: (id: string) => void; alMirar: () => void; limpio: (s: string) => string }): ReactElement {
  const nombre = nombreDeProveedor(p)
  const aviso = avisoDeProveedor(p)
  const l = mirado?.locales ?? { estado: 'cargando' as const }
  const volver = <button type="button" className="boton boton--secundario boton--peq" disabled={l.estado === 'cargando'} onClick={alMirar} data-hace="cuentas-volver-a-mirar">{t('cuentas.equipo.volverAMirar')}</button>
  return (
    <>
      {l.estado === 'cargando' && <p className="ajustes-nota" role="status">{t('cuentas.tarjeta.mirando')}</p>}
      {l.estado === 'mal' && <Resultado tono="mirar" titulo={limpio(l.texto)} datos="local-mal"><div>{volver}</div></Resultado>}
      {l.estado === 'listo' && (l.dato.en_marcha && l.dato.modelos.length > 0 ? (
        <Resultado tono="bien" titulo={limpio(mirado?.comprobacion?.vale === true ? mirado.comprobacion.texto : l.dato.texto)} datos="local-en-marcha">
          <div className="resultado__texto">{t('cuentas.local.elige')}{aviso ? ` ${aviso}` : ''}</div>
        </Resultado>
      ) : (
        <Resultado tono="mirar" titulo={limpio(l.dato.texto)} datos="local-apagado"><div>{volver}</div></Resultado>
      ))}
      <div className="rotulo-gris">{t('cuentas.local.modelos')}{l.estado === 'listo' && l.dato.modelos.length > 0 && <span className="rotulo-gris__cuenta"> {l.dato.modelos.length}</span>}</div>
      {l.estado === 'listo' && l.dato.modelos.length > 0
        ? <TablaLocales modelos={l.dato.modelos} elegido={elegido} alElegir={alElegir} />
        : <p className="ajustes-nota">{t('cuentas.local.seVen', { proveedor: nombre })}</p>}
      {l.estado === 'listo' && l.dato.en_marcha && <div>{volver}</div>}
    </>
  )
}
