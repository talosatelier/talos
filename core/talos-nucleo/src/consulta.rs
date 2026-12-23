//! `talos estado` y `talos cancelar`: solo leen y escriben ficheros. Si el supervisor murió, cierran el trabajo.

use std::io::{self, Read, Seek, SeekFrom};
use std::os::unix::ffi::OsStringExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use talos_contrato::{es_id_valido, Progreso, Trabajo, FORMATO_TRABAJO};

use crate::disco;
use crate::disco::{
    abrir_para_cerrojo, cerrojo_cogido_por_otro, es_sin_espacio, escribir_atomico, intentar_cerrojo,
};
use crate::grupo::{
    avisar_grupo, es_ambito_del_trabajo, grupo_de_procesos_del_trabajador,
    grupo_de_procesos_poblado, matar_grupo, matar_y_esperar, parar_grupo, parar_grupo_de_procesos,
    sigue_vivo,
};
use crate::recibos::{recibo_del_nucleo, CodigoNucleo};
use crate::reloj::latido_viejo;
use crate::rutas::{problema_carpeta_estado, RutasTrabajo};
use crate::trabajo::{estado_visible, EstadoInterno, Fase, Respuesta, FORMATO_ESTADO_INTERNO};
use crate::{
    es_de_otra_version, leer_cierre_reservado, leer_estado, leer_trabajo, recibo_publicado, Nucleo,
};

/// Lo más que se puede esperar en `estado --esperar` (D-008).
pub const ESPERA_MAX: Duration = Duration::from_secs(30);
/// Lo que espera `cancelar` al recibo antes de devolver el estado.
pub const ESPERA_CANCELAR: Duration = Duration::from_secs(10);
const PASO: Duration = Duration::from_millis(20);
/// Lo que se deja al final del plazo de una llamada para cerrar el trabajo tras la gracia (matar, publicar).
const MARGEN_CIERRE: Duration = Duration::from_millis(500);

fn trabajo_existente(n: &Nucleo, id: &str) -> Result<RutasTrabajo, Respuesta> {
    if !es_id_valido(id) {
        return Err(Respuesta::error(
            "id_invalido",
            "The job id is not a SHA-256 in hexadecimal (64 characters 0-9a-f).",
        ));
    }
    let rt = n.rutas.trabajo(id);
    if !rt.dir.is_dir() {
        if let Some(m) = problema_carpeta_estado(&n.rutas.raiz, false) {
            return Err(Respuesta::error("carpeta_estado_invalida", m));
        }
        return Err(Respuesta::Error {
            codigo: "trabajo_desconocido",
            mensaje: format!(
                "There is no job with that id in {}.",
                n.rutas.raiz.display()
            ),
            id_trabajo: Some(id.into()),
        });
    }
    Ok(rt)
}

/// D-038 (por MCP): el trabajo solo existe para este servidor si su carpeta base (la de `estado.json`, que la
/// escribió el núcleo al lanzar) queda dentro de una de sus raíces. Si no, o si no se puede saber (estado ilegible),
/// `trabajo_desconocido` con el mismo mensaje que un id que no existe.
pub fn visible_desde(
    n: &Nucleo,
    id: &str,
    raices: &[crate::lanzar::Raiz],
) -> Result<(), Respuesta> {
    let rt = trabajo_existente(n, id)?;
    let carpeta = disco::leer_acotado(&rt.estado, crate::ESTADO_MAX, false)
        .ok()
        .and_then(|b| serde_json::from_slice::<serde_json::Value>(&b).ok())
        .and_then(|v| {
            v.get("carpeta_base")
                .and_then(|c| c.as_str())
                .map(PathBuf::from)
        });
    let dentro = carpeta.is_some_and(|c| {
        c.is_absolute()
            && !c.components().any(|x| x == std::path::Component::ParentDir)
            && raices
                .iter()
                .any(|r| c.starts_with(&r.ruta) || c.starts_with(&r.dada))
    });
    if dentro {
        return Ok(());
    }
    Err(Respuesta::Error {
        codigo: "trabajo_desconocido",
        mensaje: format!(
            "There is no job with that id in {}.",
            n.rutas.raiz.display()
        ),
        id_trabajo: Some(id.into()),
    })
}

/// D-031: `estado.json` dañado y un `recibo.json` en la carpeta: sin el estado no se sabe si lo publicó el núcleo, así
/// que ni se sirve ni se sustituye, y no se toca nada. `None` si no hay `recibo.json`.
fn danado_con_recibo(rt: &RutasTrabajo, err: &io::Error) -> Option<Respuesta> {
    std::fs::symlink_metadata(&rt.recibo).ok()?;
    Some(Respuesta::Error {
        codigo: "estado_ilegible",
        mensaje: format!(
            "The job's estado.json cannot be read ({err}) and {} holds a recibo.json that has not been checked: \
             without the state there is no way to know whether the core published it, so it is neither served nor \
             replaced. Nothing has been touched; a person has to look at that folder.",
            rt.dir.display()
        ),
        id_trabajo: rt.dir.file_name().map(|s| s.to_string_lossy().into_owned()),
    })
}

/// D-031: el estado lo escribió otra versión de TALOS. No se toca nada (ni se cierra, ni se mata, ni se aparta).
fn de_otra_version(rt: &RutasTrabajo, err: &io::Error) -> Respuesta {
    Respuesta::Error {
        codigo: "estado_de_otra_version",
        mensaje: format!(
            "The job's state ({}) was written by another version of TALOS: {err}. Nothing has been touched.",
            rt.estado.display()
        ),
        id_trabajo: rt.dir.file_name().map(|s| s.to_string_lossy().into_owned()),
    }
}

/// `Some` si `estado.json` es de otra versión: entonces quien lo lee no sigue.
fn si_de_otra_version(rt: &RutasTrabajo) -> Option<Respuesta> {
    match leer_estado(rt) {
        Err(e) if es_de_otra_version(&e) => Some(de_otra_version(rt, &e)),
        _ => None,
    }
}

/// Devuelve el recibo si el trabajo acabó (o lo acaba de cerrar como `caida`), o su estado tras esperar como mucho
/// `esperar`.
pub fn estado(n: &Nucleo, id: &str, esperar: Duration) -> Respuesta {
    let rt = match trabajo_existente(n, id) {
        Ok(rt) => rt,
        Err(r) => return r,
    };
    if let Some(r) = si_de_otra_version(&rt) {
        return r;
    }
    let inicio = Instant::now();
    // D-036 en el cierre sin supervisor: la gracia no pasa del plazo más largo de una llamada (D-025).
    revisar_hasta(
        n,
        &rt,
        inicio + esperar.min(ESPERA_MAX),
        inicio + ESPERA_MAX - MARGEN_CIERRE,
    )
}

/// El bucle de [`estado`] con los plazos ya calculados por quien llama (D-041, H2): espera el recibo hasta `fin` y
/// ninguna gracia de un cierre sin supervisor pasa de `limite`.
fn revisar_hasta(n: &Nucleo, rt: &RutasTrabajo, fin: Instant, limite: Instant) -> Respuesta {
    let rt = rt.clone();
    loop {
        if let Some(r) = publicado(&rt) {
            return Respuesta::Recibo(Box::new(r));
        }
        let mut sin_sitio = None;
        match revisar_supervisor(n, &rt, limite) {
            // Sin sitio el trabajo sigue en curso: se espera como si corriera.
            Ok(Some(r)) if es_sin_espacio_r(&r) => sin_sitio = Some(r),
            Ok(Some(r)) => return r,
            Ok(None) => {}
            Err(e) => {
                return Respuesta::error(
                    "fallo_interno",
                    format!("The job could not be checked: {e}"),
                )
            }
        }
        let ahora = Instant::now();
        if ahora >= fin {
            return sin_sitio.unwrap_or_else(|| visible(n, &rt));
        }
        std::thread::sleep(PASO.min(fin - ahora));
    }
}

/// El recibo que publicó el núcleo, si lo hay y vale. Lo que no vale aquí se ignora: lo resuelve quien cierra.
fn publicado(rt: &RutasTrabajo) -> Option<talos_contrato::Recibo> {
    let e = leer_estado(rt).ok()?;
    recibo_publicado(rt, &e).ok().flatten()
}

fn visible(n: &Nucleo, rt: &RutasTrabajo) -> Respuesta {
    match leer_estado(rt) {
        Ok(e) => {
            let latido = e.latido_ms.map(|ms| {
                crate::reloj::Ahora {
                    unix_ms: ms,
                    desfase_s: n.reloj.ahora().desfase_s,
                }
                .iso8601()
            });
            Respuesta::Estado(estado_visible(
                &e,
                ultimo_progreso(&rt.progreso),
                rt.cancelar.exists(),
                latido,
                &rt.dir.to_string_lossy(),
            ))
        }
        Err(e) if es_de_otra_version(&e) => de_otra_version(rt, &e),
        Err(e) => Respuesta::error(
            "estado_ilegible",
            format!("estado.json cannot be read: {e}"),
        ),
    }
}

/// Si nadie tiene el cerrojo de cierre y no hay recibo, el supervisor murió (o no llegó a arrancar): se mata lo que
/// quede del trabajo y se cierra como `caida` (o `cancelado` si se pidió). Con el cerrojo cogido, nadie más cierra a
/// la vez. Si el supervisor vive pero su latido es viejo, se le mata para cerrarlo en la vuelta siguiente.
fn revisar_supervisor(
    n: &Nucleo,
    rt: &RutasTrabajo,
    limite: Instant,
) -> io::Result<Option<Respuesta>> {
    let cierre = abrir_para_cerrojo(&rt.cierre)?;
    if !intentar_cerrojo(&cierre)? {
        // Con el disco lleno el supervisor no puede latir: no está colgado, está esperando sitio (A2).
        if cerrojo_cogido_por_otro(&rt.espacio) {
            return Ok(Some(sin_espacio(n, rt)));
        }
        // Si estaba colgado y se le mató, el cerrojo ya está libre: se cierra en esta misma vuelta (H2), así lo
        // que se devuelve al acabar el plazo es el recibo y no «corriendo».
        if !matar_si_colgado(n, rt, limite) || !intentar_cerrojo(&cierre)? {
            return Ok(None);
        }
    }
    let mut e = match leer_estado(rt) {
        Ok(e) => e,
        Err(err) if es_de_otra_version(&err) => return Ok(Some(de_otra_version(rt, &err))),
        Err(err) => return cerrar_sin_estado(n, rt, &err, limite),
    };
    match recibo_publicado(rt, &e) {
        Ok(Some(r)) => return Ok(Some(Respuesta::Recibo(Box::new(r)))),
        // El núcleo lo publicó y lo que hay ahora no es eso: no se sirve.
        Err(motivo) if e.recibo_sha256.is_some() => {
            return Ok(Some(Respuesta::Error {
                codigo: "recibo_ilegible",
                mensaje: format!(
                    "{motivo}: it is not served. The details of the job are in {}.",
                    rt.dir.display()
                ),
                id_trabajo: Some(e.id_trabajo.clone()),
            }))
        }
        _ => {}
    }
    matar_restos(n, rt, &e, limite);
    let trabajo = leer_trabajo(rt).unwrap_or_else(|_| Trabajo {
        formato: FORMATO_TRABAJO.into(),
        id_trabajo: e.id_trabajo.clone(),
        carpeta_base: e.carpeta_base.clone(),
        orden: e.orden.clone(),
        version_orden: e.version_orden.clone(),
        entradas: vec![],
        umbrales: Default::default(),
        parametros: Default::default(),
    });
    if let Some(cp) = e
        .cierre_pendiente
        .clone()
        .or_else(|| leer_cierre_reservado(rt))
    {
        n.registrar(
            rt,
            "info",
            "the supervisor is gone and left a note of how it ended: that is what gets published",
        );
        let recibo = n.recibo_pendiente(rt, &e, &trabajo, &cp);
        // B3: lo que anotó el supervisor del trabajador, o hasta su último latido.
        let fin = match cp.codigo {
            None => e
                .corriendo_monotono_ms
                .map(|c| c + (cp.segundos * 1000.0).round() as i64),
            Some(_) => e.latido_monotono_ms,
        };
        return publicar_o_esperar_sitio(n, rt, &mut e, &recibo, fin);
    }
    let (codigo, mensaje) = if rt.cancelar.exists() {
        (
            CodigoNucleo::Cancelado,
            "It was cancelled; the supervisor was already gone.".to_string(),
        )
    } else if e.fase == Fase::Lanzando {
        (
            CodigoNucleo::Caida,
            "The job's supervisor never started.".to_string(),
        )
    } else {
        (
            CodigoNucleo::Caida,
            "The job's supervisor died without writing the receipt.".to_string(),
        )
    };
    n.registrar(
        rt,
        "error",
        &format!(
            "job with no supervisor and no receipt (phase {:?}): closing it",
            e.fase
        ),
    );
    let recibo = recibo_del_nucleo(
        codigo,
        mensaje,
        &e.datos_cierre(&trabajo, &rt.dir),
        n.reloj.ahora(),
    );
    // B3: `segundos` hasta el último latido del supervisor, no hasta que alguien pregunta.
    let fin = e.latido_monotono_ms;
    publicar_o_esperar_sitio(n, rt, &mut e, &recibo, fin)
}

/// B1: `estado.json` dañado y nadie con el cerrojo (el supervisor ya no está). Si hay un `recibo.json`, no se puede
/// comprobar que lo publicó el núcleo: ni se sirve ni se sustituye, y no se toca nada (D-031, `estado_ilegible`). Si
/// no lo hay, se para lo que quede del ámbito que anotó el supervisor en `ambito` (no se busca por el nombre: dos
/// carpetas de estado pueden tener un trabajo con el mismo id) y, si `peticion.json` se lee, se cierra como `caida`
/// con lo que dice (así `--reintentar` vuelve a valer). Sin petición tampoco, el error dice cómo volver a empezar.
fn cerrar_sin_estado(
    n: &Nucleo,
    rt: &RutasTrabajo,
    err: &io::Error,
    limite: Instant,
) -> io::Result<Option<Respuesta>> {
    let id = rt
        .dir
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or_default()
        .to_string();
    if let Some(r) = danado_con_recibo(rt, err) {
        return Ok(Some(r));
    }
    n.registrar(
        rt,
        "error",
        &format!("estado.json unreadable and no supervisor: {err}"),
    );
    // El ámbito, de `ambito` (lo escribe el supervisor aparte); solo si es el de este trabajo (M2).
    let ambito = disco::leer_acotado(&rt.ambito, 4096, false)
        .ok()
        .map(|b| PathBuf::from(std::ffi::OsString::from_vec(b)))
        .filter(|g| es_ambito_del_trabajo(g, &id));
    if let Some(g) = ambito {
        n.registrar(
            rt,
            "aviso",
            &format!("stopping the job's scope {}", g.display()),
        );
        parar_ambito(n, &g, limite);
    }
    let trabajo = match leer_trabajo(rt) {
        Ok(t) if t.id_trabajo == id => t,
        _ => {
            return Ok(Some(Respuesta::Error {
                codigo: "estado_ilegible",
                mensaje: format!(
                    "Neither estado.json nor peticion.json of the job can be read ({err}); whatever was left of the \
                     job has been stopped. To run it again, delete the folder {} and repeat the call.",
                    rt.dir.display()
                ),
                id_trabajo: Some(id),
            }))
        }
    };
    let ahora = n.reloj.ahora();
    let mut e = EstadoInterno {
        formato: FORMATO_ESTADO_INTERNO.into(),
        id_trabajo: id,
        carpeta_base: trabajo.carpeta_base.clone(),
        orden: trabajo.orden.clone(),
        version_orden: trabajo.version_orden.clone(),
        fase: Fase::Corriendo,
        lanzado_ms: ahora.unix_ms,
        lanzado: ahora.iso8601(),
        lanzado_monotono_ms: None,
        corriendo_monotono_ms: None,
        latido_ms: None,
        latido_monotono_ms: None,
        pid_supervisor: None,
        arranque_supervisor: None,
        grupo: None,
        sin_tope: false,
        pid_trabajador: None,
        arranque_trabajador: None,
        turno: None,
        turnos: 1,
        permitir_sin_tope: false,
        registro_max_mb: 64,
        ejecutor: None,
        recibo_sha256: None,
        cierre_pendiente: None,
    };
    let recibo = recibo_del_nucleo(
        CodigoNucleo::Caida,
        "The job's state (estado.json) was damaged and its supervisor was already gone: whatever was left was \
         stopped."
            .into(),
        &e.datos_cierre(&trabajo, &rt.dir),
        ahora,
    );
    publicar_o_esperar_sitio(n, rt, &mut e, &recibo, None)
}

fn publicar_o_esperar_sitio(
    n: &Nucleo,
    rt: &RutasTrabajo,
    e: &mut crate::trabajo::EstadoInterno,
    recibo: &talos_contrato::Recibo,
    fin_ms: Option<i64>,
) -> io::Result<Option<Respuesta>> {
    match n.cerrar(rt, e, recibo, fin_ms) {
        Ok(publicado) => Ok(Some(Respuesta::Recibo(Box::new(publicado)))),
        Err(err) if es_sin_espacio(&err) => Ok(Some(sin_espacio(n, rt))),
        Err(err) => Err(err),
    }
}

fn es_sin_espacio_r(r: &Respuesta) -> bool {
    matches!(r, Respuesta::Estado(v) if v["estado"] == "sin_espacio")
}

/// El trabajo tiene (o tendrá) su resultado, pero no se puede publicar hasta que haya sitio en el disco.
fn sin_espacio(n: &Nucleo, rt: &RutasTrabajo) -> Respuesta {
    let mut r = visible(n, rt);
    if let Respuesta::Estado(v) = &mut r {
        v["estado"] = "sin_espacio".into();
        v["codigo"] = "sin_espacio".into();
        v["mensaje"] = format!(
            "The disk of the state folder {} is full: the job's result is published as soon as there is room. Free \
             some space and ask again.",
            n.rutas.raiz.display()
        )
        .into();
    }
    r
}

/// El ámbito que dice `estado.json`, solo si es el de este trabajo (M2). Si no, se anota y no se toca.
fn ambito_valido(
    n: &Nucleo,
    rt: &RutasTrabajo,
    e: &crate::trabajo::EstadoInterno,
) -> Option<PathBuf> {
    let g = e.grupo.as_ref()?;
    let ruta = PathBuf::from(g);
    if es_ambito_del_trabajo(&ruta, &e.id_trabajo) {
        Some(ruta)
    } else {
        n.registrar(
            rt,
            "error",
            &format!(
                "estado.json says group “{g}”, which is not this job's talos-{}-*.scope scope: ignored",
                &e.id_trabajo[..16.min(e.id_trabajo.len())]
            ),
        );
        None
    }
}

/// Mata lo que quede de un trabajo cuyo supervisor ya no está: todo su ámbito (y espera a que se vacíe, antes de
/// cerrar), o su grupo de procesos si no hay tope.
fn matar_restos(n: &Nucleo, rt: &RutasTrabajo, e: &crate::trabajo::EstadoInterno, limite: Instant) {
    let fin_gracia = (Instant::now() + n.gracia).min(limite);
    if e.grupo.is_some() {
        if let Some(g) = ambito_valido(n, rt, e) {
            parar_ambito(n, &g, limite);
        }
    } else if let (Some(pid), Some(arranque)) = (e.pid_trabajador, e.arranque_trabajador) {
        // D-036 sin grupo de control: SIGTERM al grupo de procesos, la gracia y SIGKILL al grupo entero aunque el
        // líder ya no viva (D-041, H3: un hijo suyo que ignora SIGTERM sobrevivía).
        parar_grupo_de_procesos(pid, arranque, fin_gracia);
    }
}

/// D-036 sobre el ámbito de un trabajo sin supervisor que responda: primero `trabajo/` en dos tiempos (SIGTERM, la
/// gracia —sin pasar de `limite`— y `cgroup.kill`) y luego el ámbito entero, como antes. Así un supervisor parado, que
/// sigue en `sup/`, no hace esperar la gracia entera.
pub(crate) fn parar_ambito(n: &Nucleo, ambito: &Path, limite: Instant) {
    let fin_gracia = (Instant::now() + n.gracia).min(limite);
    let _ = parar_grupo(&ambito.join("trabajo"), fin_gracia, Duration::from_secs(5));
    let _ = matar_y_esperar(ambito, Duration::from_secs(5));
}

/// `true` si el supervisor estaba colgado y ya no vive (se le mató).
fn matar_si_colgado(n: &Nucleo, rt: &RutasTrabajo, limite: Instant) -> bool {
    let Ok(e) = leer_estado(rt) else {
        return false;
    };
    let (Some(latido), Some(pid), Some(arranque)) = (
        e.latido_monotono_ms,
        e.pid_supervisor,
        e.arranque_supervisor,
    ) else {
        return false;
    };
    let ahora = n.reloj.monotono_ms();
    if !latido_viejo(latido, ahora, n.latido_max) || !sigue_vivo(pid, arranque) {
        return false;
    }
    let edad_ms = ahora - latido;
    n.registrar(
        rt,
        "error",
        &format!(
            "supervisor {pid} with no heartbeat for {} s: killing it",
            edad_ms / 1000
        ),
    );
    matar_restos(n, rt, &e, limite);
    // SAFETY: `kill` no toca memoria; el pid es el del supervisor (mismo instante de arranque).
    unsafe { libc::kill(pid, libc::SIGKILL) };
    let hasta = Instant::now() + Duration::from_secs(1);
    while sigue_vivo(pid, arranque) && Instant::now() < hasta {
        std::thread::sleep(Duration::from_millis(5));
    }
    !sigue_vivo(pid, arranque)
}

/// Pide cancelar: deja la marca, mata el grupo del trabajador y espera el recibo `cancelado`.
pub fn cancelar(n: &Nucleo, id: &str) -> Respuesta {
    let rt = match trabajo_existente(n, id) {
        Ok(rt) => rt,
        Err(r) => return r,
    };
    if let Some(r) = publicado(&rt) {
        return Respuesta::Recibo(Box::new(r));
    }
    // El estado se mira ANTES de dejar la marca (R12): de otra versión, o dañado con un recibo, no se escribe nada.
    match leer_estado(&rt) {
        Err(e) if es_de_otra_version(&e) => return de_otra_version(&rt, &e),
        Err(e) => {
            if let Some(r) = danado_con_recibo(&rt, &e) {
                return r;
            }
        }
        Ok(_) => {}
    }
    if let Err(e) = escribir_atomico(&rt.cancelar, n.reloj.ahora().iso8601().as_bytes()) {
        return Respuesta::error(
            "fallo_interno",
            format!("The cancel mark could not be left: {e}"),
        );
    }
    n.registrar(&rt, "info", "cancellation requested");
    // D-036: SIGTERM ya; el que remata tras la gracia es el supervisor. Si no lo hace (parado, colgado), lo hace esta
    // llamada mientras espera el recibo, que no pasa de ESPERA_CANCELAR (D-025). Los dos plazos, una vez (D-041, H2).
    let inicio = Instant::now();
    let fin_gracia = inicio + n.gracia;
    let fin = inicio + ESPERA_CANCELAR;
    let senal = |sig: i32| {
        if let Ok(e) = leer_estado(&rt) {
            if e.grupo.is_some() {
                if let Some(g) = ambito_valido(n, &rt, &e) {
                    match sig {
                        libc::SIGTERM => avisar_grupo(&g.join("trabajo")),
                        _ => {
                            let _ = matar_grupo(&g.join("trabajo"));
                        }
                    }
                }
            } else if let (Some(pid), Some(arranque)) = (e.pid_trabajador, e.arranque_trabajador) {
                // H3: al grupo de procesos del trabajador, viva o no el líder.
                if grupo_de_procesos_del_trabajador(pid, arranque) && grupo_de_procesos_poblado(pid)
                {
                    // SAFETY: `kill` no toca memoria; el grupo es el del trabajador.
                    unsafe { libc::kill(-pid, sig) };
                }
            }
        }
    };
    senal(libc::SIGTERM);
    let mut rematado = false;
    loop {
        let r = revisar_hasta(n, &rt, Instant::now(), fin - MARGEN_CIERRE);
        if !matches!(r, Respuesta::Estado(_)) || Instant::now() >= fin {
            return r;
        }
        if !rematado && Instant::now() >= fin_gracia {
            senal(libc::SIGKILL);
            rematado = true;
        }
        std::thread::sleep(PASO.min(fin.saturating_duration_since(Instant::now())));
    }
}

/// La última línea completa de `progreso.jsonl` (lee solo el final del fichero).
pub fn ultimo_progreso(ruta: &Path) -> Option<Progreso> {
    let mut f = std::fs::File::open(ruta).ok()?;
    let largo = f.metadata().ok()?.len();
    let desde = largo.saturating_sub(64 * 1024);
    f.seek(SeekFrom::Start(desde)).ok()?;
    let mut cola = Vec::new();
    f.read_to_end(&mut cola).ok()?;
    cola.split(|b| *b == b'\n')
        .rev()
        .skip(1) // lo que va tras el último salto de línea está a medias
        .find_map(|l| serde_json::from_slice::<Progreso>(l).ok())
}
