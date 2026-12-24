//! `talos submit`: escribe el trabajo en disco, suelta su supervisor y vuelve enseguida con el id.

use std::ffi::OsString;
use std::fs::{File, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStringExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::time::{Duration, Instant};

use std::sync::atomic::{AtomicU64, Ordering};

use sha2::{Digest, Sha256};
use talos_contrato::{
    hex, id_trabajo, Catalogo, Componentes, Entrada, EntradaPedida, Peticion, Trabajo,
    FORMATO_TRABAJO,
};

use crate::consulta;
use crate::cotejar::cotejar;
use crate::disco::{
    abrir_bajo, abrir_para_cerrojo, es_sin_espacio, escribir_atomico, intentar_cerrojo,
    poner_cloexec,
};
use crate::ejecutores::{Ejecutores, VERSION_DESCONOCIDA};
use crate::old_project;
use crate::recibos::{es_reintentable, recibo_del_nucleo, CodigoNucleo, REINTENTABLES};
use crate::rutas::{problema_carpeta_estado, RutasTrabajo};
use crate::trabajo::{EstadoInterno, Fase, Respuesta, FORMATO_ESTADO_INTERNO};
use crate::{leer_estado, recibo_publicado, Nucleo};

/// Cuánto espera `lanzar` a que el supervisor diga que arrancó; pasado esto lo mata y cierra el trabajo.
const ESPERA_ARRANQUE: Duration = Duration::from_secs(10);
/// Entradas como mucho en una petición (D-034); `entrada_max_mb` es el tope de la suma.
pub const ENTRADAS_MAX: usize = 64;
/// Intentos anteriores que se guardan en `attempts/` (D-040); al apartar uno más, se borra el más antiguo.
pub const INTENTOS_MAX: usize = 5;

/// La carpeta base de una llamada, ya abierta: las entradas se abren bajando desde este descriptor (D-030) y las
/// raíces del servidor MCP se comparan con su ruta resuelta (D-029), no con el texto que se dio.
pub struct CarpetaBase {
    dir: File,
    /// La ruta resuelta del descriptor abierto (`/proc/self/fd/N`).
    pub ruta: PathBuf,
}

fn abrir_carpeta(carpeta: &Path) -> io::Result<File> {
    use std::os::unix::fs::OpenOptionsExt;
    OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_PATH | libc::O_DIRECTORY | libc::O_CLOEXEC)
        .open(carpeta)
}

impl CarpetaBase {
    /// Abre `carpeta` (`O_PATH | O_DIRECTORY`; un enlace en la propia carpeta se sigue) y lee su ruta resuelta. Es la
    /// de la terminal (la carpeta actual); por MCP, [`CarpetaBase::bajo_raiz`].
    pub fn abrir(carpeta: &Path) -> io::Result<CarpetaBase> {
        let dir = abrir_carpeta(carpeta)?;
        let ruta = std::fs::read_link(format!("/proc/self/fd/{}", dir.as_raw_fd()))?;
        Ok(CarpetaBase { dir, ruta })
    }

    /// What to say if it is a project of before ([`crate::old_project`]).
    pub fn old_project(&self) -> Option<String> {
        old_project::in_folder(&self.dir, &self.ruta)
    }

    /// D-038: `rel` (relativa, sin `..`) bajando desde el descriptor de la raíz, sin salir de ella
    /// ([`crate::disco::abrir_carpeta_bajo`]). La ruta es la de la raíz más `rel`, sin volver a resolver nada.
    pub fn bajo_raiz(raiz: &Raiz, rel: &Path) -> io::Result<CarpetaBase> {
        let texto = rel.to_str().ok_or_else(|| {
            io::Error::new(io::ErrorKind::InvalidFilename, "the path is not UTF-8 text")
        })?;
        let dir = crate::disco::abrir_carpeta_bajo(&raiz.dir, texto)?;
        let ruta = match rel.as_os_str().is_empty() {
            true => raiz.ruta.clone(),
            false => raiz.ruta.join(rel),
        };
        Ok(CarpetaBase { dir, ruta })
    }
}

/// Una raíz permitida del servidor MCP (D-029, D-038), abierta al arrancar: su descriptor no se vuelve a resolver.
pub struct Raiz {
    /// Como se dio, absoluta (relativa a la carpeta del servidor si se dio relativa), sin `.` ni `..` de texto.
    pub dada: PathBuf,
    /// Resuelta al arrancar.
    pub ruta: PathBuf,
    dir: File,
}

impl Raiz {
    pub fn abrir(dada: &Path) -> io::Result<Raiz> {
        let absoluta = if dada.is_absolute() {
            dada.to_path_buf()
        } else {
            std::env::current_dir()?.join(dada)
        };
        let ruta = std::fs::canonicalize(&absoluta)?;
        let dir = abrir_carpeta(&ruta)?;
        let mut limpia = PathBuf::new();
        for c in absoluta.components() {
            match c {
                std::path::Component::ParentDir => {
                    limpia.pop();
                }
                std::path::Component::CurDir => {}
                otro => limpia.push(otro),
            }
        }
        Ok(Raiz {
            dada: limpia,
            ruta,
            dir,
        })
    }
}

pub struct Lanzamiento<'a> {
    pub peticion: &'a [u8],
    /// Contenido del fichero de ejecutores, o por qué no se pudo leer.
    pub ejecutores: Result<Vec<u8>, String>,
    /// Carpeta base (absoluta): las rutas de las entradas son relativas a ella.
    pub cwd: &'a Path,
    /// `cwd` ya abierta (la orden genérica la abre antes, para comprobar las raíces sobre el mismo descriptor);
    /// `None` = se abre aquí.
    pub base: Option<&'a CarpetaBase>,
    /// Las órdenes declaradas: dicen qué entradas son recibos de otra orden (D-140).
    pub catalogo: &'a Catalogo,
    /// Las raíces del servidor MCP (D-038); `None` por la terminal.
    pub raices: Option<&'a [Raiz]>,
    /// `--retry` (D-021): volver a ejecutar un trabajo cerrado por el núcleo con un código reintentable.
    pub reintentar: bool,
}

pub fn lanzar(n: &Nucleo, l: Lanzamiento<'_>) -> Respuesta {
    let peticion = match Peticion::leer(l.peticion) {
        Ok(p) => p,
        Err(e) => {
            let r = Respuesta::error("invalid_request", e.to_string());
            return or_old_project(r, CarpetaBase::abrir(l.cwd).ok().as_ref());
        }
    };
    let ejecutores = match l.ejecutores.and_then(|b| Ejecutores::leer(&b)) {
        Ok(e) => e,
        Err(e) => {
            return Respuesta::error("invalid_executors", format!("Invalid executors file: {e}"))
        }
    };
    let abierta;
    let base = match l.base {
        Some(b) => b,
        None => match CarpetaBase::abrir(l.cwd) {
            Ok(b) => {
                abierta = b;
                &abierta
            }
            Err(e) => {
                return Respuesta::error(
                    "internal_failure",
                    format!("The base folder {} cannot be opened: {e}", l.cwd.display()),
                )
            }
        },
    };
    let nueva = match carpeta_nueva(n) {
        Ok(d) => d,
        Err(e) => return error_de_carpeta_estado(n, &e),
    };
    let entradas = match copiar_entradas(
        base,
        &peticion.entradas,
        &RutasTrabajo::en(nueva.clone()).entradas,
        ejecutores.entrada_max_mb.saturating_mul(1 << 20),
        &n.rutas.raiz,
    ) {
        Ok(e) => e,
        Err(r) => {
            let _ = quitar_carpeta(&nueva);
            return or_old_project(r, Some(base));
        }
    };
    // Before a job is launched on a file that no check reads: the error would not say what happens.
    if let Some(said) = old_input(base, &entradas, &RutasTrabajo::en(nueva.clone()).entradas) {
        let _ = quitar_carpeta(&nueva);
        return old_project::answer(said);
    }
    // D-140: antes de mirar si el trabajo ya existe. Con un recibo retocado tampoco se sirve lo que se hizo con él.
    if let Err(r) = cotejar(
        n,
        l.catalogo,
        l.raices,
        &peticion.orden,
        &entradas,
        &RutasTrabajo::en(nueva.clone()).entradas,
    ) {
        let _ = quitar_carpeta(&nueva);
        return r;
    }
    let ejecutor = ejecutores.ordenes.get(&peticion.orden).cloned();
    let version_orden = ejecutor
        .as_ref()
        .map(|e| e.version.clone())
        .unwrap_or_else(|| VERSION_DESCONOCIDA.into());
    let id = id_trabajo(&Componentes {
        orden: &peticion.orden,
        version_orden: &version_orden,
        entradas: entradas
            .iter()
            .map(|e| (e.papel.as_str(), e.sha256.as_str()))
            .collect(),
        umbrales: &peticion.umbrales,
        parametros: &peticion.parametros,
    });
    let rt = n.rutas.trabajo(&id);
    let existe = rt.dir.exists();
    if existe && !l.reintentar {
        let _ = quitar_carpeta(&nueva);
        return consulta::estado(n, &id, Duration::ZERO);
    }
    let ahora = n.reloj.ahora();
    let trabajo = Trabajo {
        formato: FORMATO_TRABAJO.into(),
        id_trabajo: id.clone(),
        // El trabajador lee las copias que se pesaron, no la carpeta de quien lanza (C1).
        carpeta_base: rt.entradas.to_string_lossy().into_owned(),
        orden: peticion.orden.clone(),
        version_orden: version_orden.clone(),
        entradas,
        umbrales: peticion.umbrales.clone(),
        parametros: peticion.parametros.clone(),
    };
    let mut estado = EstadoInterno {
        formato: FORMATO_ESTADO_INTERNO.into(),
        id_trabajo: id.clone(),
        carpeta_base: base.ruta.to_string_lossy().into_owned(),
        orden: peticion.orden.clone(),
        version_orden,
        fase: Fase::Lanzando,
        lanzado_ms: ahora.unix_ms,
        lanzado: ahora.iso8601(),
        lanzado_monotono_ms: Some(n.reloj.monotono_ms()),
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
        turnos: ejecutores.turnos,
        permitir_sin_tope: ejecutores.permitir_sin_tope,
        registro_max_mb: ejecutores.registro_max_mb,
        ejecutor,
        recibo_sha256: None,
        cierre_pendiente: None,
    };
    let creado = if existe {
        match preparar_reintento(n, &rt, &nueva, &trabajo, &estado) {
            Ok(Ok(c)) => Ok(Some(c)),
            Ok(Err(r)) => {
                let _ = quitar_carpeta(&nueva);
                return r;
            }
            Err(e) => {
                let _ = quitar_carpeta(&nueva);
                Err(e)
            }
        }
    } else {
        crear_trabajo(n, &rt, &nueva, &trabajo, &estado)
    };
    let cierre = match creado {
        Ok(Some(c)) => c,
        // Otro `lanzar` con la misma petición ganó la carrera: es el mismo trabajo.
        Ok(None) => return consulta::estado(n, &id, Duration::ZERO),
        Err(e) => {
            return Respuesta::error(
                "internal_failure",
                format!("The job could not be written to disk: {e}"),
            )
        }
    };
    let rt = n.rutas.trabajo(&id);
    n.registrar(
        &rt,
        "info",
        &format!(
            "job launched: command `{}` {}",
            estado.orden, estado.version_orden
        ),
    );

    if estado.ejecutor.is_none() {
        let conocidas: Vec<&str> = ejecutores.ordenes.keys().map(String::as_str).collect();
        let mensaje = format!(
            "The command `{}` is not in the executors file (it has: {}).",
            estado.orden,
            if conocidas.is_empty() {
                "none".to_string()
            } else {
                conocidas.join(", ")
            }
        );
        return cerrar_aqui(
            n,
            &rt,
            &mut estado,
            &trabajo,
            CodigoNucleo::OrdenDesconocida,
            mensaje,
        );
    }

    match soltar_y_esperar(n, &rt, &id, &cierre, false) {
        Arranque::Arrancado => consulta::estado(n, &id, Duration::ZERO),
        Arranque::Fallo(detalle) => {
            n.registrar(
                &rt,
                "error",
                &format!("the scope with a memory limit could not be opened: {detalle}"),
            );
            if estado.permitir_sin_tope {
                n.registrar(
                    &rt,
                    "aviso",
                    "allow_without_limit: the job runs without a memory limit",
                );
                match soltar_y_esperar(n, &rt, &id, &cierre, true) {
                    Arranque::Arrancado => consulta::estado(n, &id, Duration::ZERO),
                    Arranque::Fallo(d) => {
                        n.registrar(
                            &rt,
                            "error",
                            &format!("the supervisor without a limit did not start either: {d}"),
                        );
                        let mensaje = "The job's supervisor never started.".to_string();
                        cerrar_aqui(n, &rt, &mut estado, &trabajo, CodigoNucleo::Caida, mensaje)
                    }
                }
            } else {
                let mb = estado
                    .ejecutor
                    .as_ref()
                    .map(|e| e.memoria_max_mb)
                    .unwrap_or(0);
                let mensaje = format!(
                    "The memory limit of {mb} MiB could not be set: no user systemd scope was opened."
                );
                cerrar_aqui(
                    n,
                    &rt,
                    &mut estado,
                    &trabajo,
                    CodigoNucleo::TopeNoDisponible,
                    mensaje,
                )
            }
        }
    }
}

fn cerrar_aqui(
    n: &Nucleo,
    rt: &RutasTrabajo,
    estado: &mut EstadoInterno,
    trabajo: &Trabajo,
    codigo: CodigoNucleo,
    mensaje: String,
) -> Respuesta {
    let recibo = recibo_del_nucleo(
        codigo,
        mensaje,
        &estado.datos_cierre(trabajo, &rt.dir),
        n.reloj.ahora(),
    );
    match n.cerrar(rt, estado, &recibo, None) {
        Ok(r) => Respuesta::Recibo(Box::new(r)),
        Err(e) => Respuesta::error(
            "internal_failure",
            format!("The receipt could not be written: {e}"),
        ),
    }
}

/// Carpeta temporal donde se monta un trabajo antes de publicarlo: `jobs/.nuevo-<pid>-<nanos>-<n>`.
fn carpeta_nueva(n: &Nucleo) -> io::Result<PathBuf> {
    static SECUENCIA: AtomicU64 = AtomicU64::new(0);
    let trabajos = n.rutas.trabajos();
    std::fs::create_dir_all(&trabajos)?;
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos())
        .unwrap_or(0);
    let tmp = trabajos.join(format!(
        ".nuevo-{}-{nanos}-{}",
        std::process::id(),
        SECUENCIA.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&tmp)?;
    Ok(tmp)
}

/// Borra una carpeta temporal aunque tenga copias de solo lectura dentro.
fn quitar_carpeta(dir: &Path) -> io::Result<()> {
    std::fs::remove_dir_all(dir)
}

fn error_de_carpeta_estado(n: &Nucleo, e: &io::Error) -> Respuesta {
    if es_sin_espacio(e) {
        return Respuesta::error(
            "no_space",
            format!(
                "No room left on the disk of the state folder {}: free some space and call again.",
                n.rutas.raiz.display()
            ),
        );
    }
    let mensaje = problema_carpeta_estado(&n.rutas.raiz, true).unwrap_or_else(|| {
        format!(
            "The state folder {} could not be created or used ({e}). It is where TALOS keeps the jobs: it has to be \
             a folder with write permission (or a place where one can be created); it is chosen with TALOS_STATE \
             (absolute path), XDG_STATE_HOME or HOME.",
            n.rutas.raiz.display()
        )
    });
    Respuesta::error("invalid_state_folder", mensaje)
}

/// A call from a project of before that is not understood, or that asks for a file that is not there, fails because of that:
/// it is what is said. Any other error stays as it is.
pub fn or_old_project(r: Respuesta, base: Option<&CarpetaBase>) -> Respuesta {
    const BECAUSE: [&str; 4] = [
        "incorrect_usage",
        "invalid_request",
        "invalid_arguments",
        "unreadable_input",
    ];
    let because = matches!(&r, Respuesta::Error { codigo, .. } if BECAUSE.contains(codigo));
    match base.filter(|_| because).and_then(CarpetaBase::old_project) {
        Some(said) => old_project::answer(said),
        None => r,
    }
}

/// The first of the inputs, already copied to `copies`, that is a file of before.
fn old_input(base: &CarpetaBase, inputs: &[Entrada], copies: &Path) -> Option<String> {
    inputs
        .iter()
        .filter(|e| e.ruta.to_ascii_lowercase().ends_with(".json"))
        .find_map(|e| {
            let head = old_project::beginning(File::open(copies.join(&e.ruta)).ok()?);
            old_project::in_file(&base.dir, &base.ruta, &e.ruta, &head)
        })
}

/// Copia cada entrada a `<destino>/<path>` y calcula su huella en la misma pasada, por bloques (C1): el
/// trabajador lee esa copia y el recibo lleva su huella. Cada entrada se abre bajando desde el descriptor de la
/// carpeta base, sin salir de ella (D-023, D-030), y se copia y se pesa lo que se abrió: la ruta no se vuelve a
/// resolver. Solo ficheros regulares; como mucho [`ENTRADAS_MAX`] y `tope` bytes entre todas (D-034). La misma ruta
/// nombrada varias veces se copia y se pesa una vez (se guarda su huella; la copia no se vuelve a leer).
fn copiar_entradas(
    base: &CarpetaBase,
    pedidas: &[EntradaPedida],
    destino: &Path,
    tope: u64,
    raiz_estado: &Path,
) -> Result<Vec<Entrada>, Respuesta> {
    use std::collections::BTreeMap;
    use std::io::{Read, Write};
    use std::os::unix::fs::{MetadataExt, PermissionsExt};
    if pedidas.len() > ENTRADAS_MAX {
        return Err(Respuesta::error(
            "input_not_allowed",
            format!(
                "The request has {} inputs and the limit is {ENTRADAS_MAX} per request.",
                pedidas.len()
            ),
        ));
    }
    let demasiado = |ruta: &str, bytes: u64| {
        Respuesta::error(
            "input_not_allowed",
            format!(
                "With the input “{ruta}”, the inputs reach {bytes} bytes or more, and the limit for the request is \
                 {} MiB for all of them together (max_input_mb in the executors file).",
                tope >> 20
            ),
        )
    };
    let no_admitida = |ruta: &str, e: &dyn std::fmt::Display| {
        Respuesta::error(
            "input_not_allowed",
            format!(
                "The input “{ruta}” is not valid: {e}. It has to be a regular file inside the base folder {}.",
                base.ruta.display()
            ),
        )
    };
    // Cada copia, una vez: ruta pedida, (dispositivo, inodo) del origen, huella y bytes.
    let mut copiadas: BTreeMap<PathBuf, (String, (u64, u64), String, u64)> = BTreeMap::new();
    let mut total = 0u64;
    let mut entradas = Vec::new();
    for pedida in pedidas {
        let ruta = pedida.ruta.as_str();
        let copia = destino.join(ruta);
        let entrada = |sha256: &String, bytes: u64| Entrada {
            papel: pedida.papel.clone(),
            ruta: pedida.ruta.clone(),
            sha256: sha256.clone(),
            bytes,
        };
        if let Some((_, _, sha, bytes)) = copiadas.get(&copia).filter(|(r, ..)| r == ruta) {
            entradas.push(entrada(sha, *bytes));
            continue;
        }
        let mut origen = match abrir_bajo(&base.dir, ruta) {
            Ok(f) => f,
            Err(e) if e.kind() == io::ErrorKind::InvalidInput => return Err(no_admitida(ruta, &e)),
            Err(e) => {
                return Err(Respuesta::error(
                    "unreadable_input",
                    format!(
                        "The input “{ruta}” could not be read in {}: {e}",
                        base.ruta.display()
                    ),
                ))
            }
        };
        let meta = origen.metadata().map_err(|e| {
            Respuesta::error(
                "unreadable_input",
                format!("The input “{ruta}” could not be read: {e}"),
            )
        })?;
        let de_origen = (meta.dev(), meta.ino());
        // Otra forma de la misma ruta (`a/./b` y `a/b`): la misma copia, si es el mismo fichero.
        if let Some((primera, ya, sha, bytes)) = copiadas.get(&copia) {
            if *ya != de_origen {
                return Err(no_admitida(
                    ruta,
                    &format!("it goes to the same copy as “{primera}” and is not the same file"),
                ));
            }
            entradas.push(entrada(sha, *bytes));
            continue;
        }
        if total.saturating_add(meta.len()) > tope {
            return Err(demasiado(ruta, total.saturating_add(meta.len())));
        }
        let escribir = |e: io::Error| {
            if es_sin_espacio(&e) {
                Respuesta::error(
                    "no_space",
                    format!(
                        "No room left in the state folder {} to copy the input “{ruta}”.",
                        raiz_estado.display()
                    ),
                )
            } else {
                Respuesta::error(
                    "internal_failure",
                    format!("The input “{ruta}” could not be copied to the job: {e}"),
                )
            }
        };
        if let Some(padre) = copia.parent() {
            std::fs::create_dir_all(padre).map_err(escribir)?;
        }
        let mut hasher = Sha256::new();
        let mut bytes = 0u64;
        let mut salida = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&copia)
            .map_err(escribir)?;
        let mut bloque = vec![0u8; 1 << 16];
        loop {
            let leidos = match origen.read(&mut bloque) {
                Ok(0) => break,
                Ok(k) => k,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => {
                    return Err(Respuesta::error(
                        "unreadable_input",
                        format!("The input “{ruta}” could not be read: {e}"),
                    ))
                }
            };
            bytes += leidos as u64;
            if total + bytes > tope {
                return Err(demasiado(ruta, total + bytes));
            }
            hasher.update(&bloque[..leidos]);
            salida.write_all(&bloque[..leidos]).map_err(escribir)?;
        }
        drop(salida);
        std::fs::set_permissions(&copia, std::fs::Permissions::from_mode(0o444))
            .map_err(escribir)?;
        total += bytes;
        let sha = hex(&hasher.finalize());
        entradas.push(entrada(&sha, bytes));
        copiadas.insert(copia, (ruta.to_string(), de_origen, sha, bytes));
    }
    Ok(entradas)
}

/// `--retry` sobre un trabajo que ya existe (D-021). Con su cerrojo de cierre cogido: solo si su recibo es
/// del núcleo y de un código reintentable, o si su estado es de un formato anterior (D-040, sin interpretarlo), aparta
/// el intento a `attempts/<n>/` (petición, estado, recibo, registro, progreso, salida y copias), pone las copias recién
/// hechas y deja el trabajo listo para soltar su supervisor otra vez. Se guardan los [`INTENTOS_MAX`] últimos.
/// `Ok(Err(r))` = la respuesta que hay que dar en su lugar.
fn preparar_reintento(
    n: &Nucleo,
    rt: &RutasTrabajo,
    nueva: &Path,
    trabajo: &Trabajo,
    estado: &EstadoInterno,
) -> io::Result<Result<File, Respuesta>> {
    let id = &trabajo.id_trabajo;
    let cierre = abrir_para_cerrojo(&rt.cierre)?;
    // Con el recibo ya publicado, el supervisor puede tardar unos milisegundos en salir y soltar el cerrojo.
    let fin = Instant::now() + ESPERA_ARRANQUE;
    while !intentar_cerrojo(&cierre)? {
        let cerrado = leer_estado(rt)
            .ok()
            .is_some_and(|e| matches!(recibo_publicado(rt, &e), Ok(Some(_))));
        if !cerrado || Instant::now() > fin {
            return Ok(Err(consulta::estado(n, id, Duration::ZERO)));
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    // D-040: de un formato anterior y sin supervisor (el cerrojo es nuestro): se aparta entero, sin leer nada más.
    let anterior = crate::formato_anterior(rt);
    let que = match &anterior {
        Some(formato) => format!("state in format “{formato}”, not interpreted"),
        None => {
            let guardado = leer_estado(rt)
                .ok()
                .and_then(|e| recibo_publicado(rt, &e).ok().flatten());
            let Some(recibo) = guardado else {
                // Sin recibo todavía (o sin supervisor): `estado` dice qué pasa, y lo cierra si hace falta.
                drop(cierre);
                return Ok(Err(consulta::estado(n, id, Duration::ZERO)));
            };
            if !es_reintentable(&recibo) {
                let de_quien = if recibo
                    .herramientas
                    .first()
                    .is_some_and(|h| h.nombre == "talos-nucleo")
                {
                    "from the core"
                } else {
                    "from the operation"
                };
                return Ok(Err(Respuesta::Error {
                    codigo: "retry_not_allowed",
                    mensaje: format!(
                        "The stored receipt is `{}`, {de_quien}: retrying (--retry from the terminal, \
                         retry: true over MCP) only runs again the jobs that the core closed with {}. Without \
                         asking for it, the same call returns that receipt. {}",
                        recibo.codigo,
                        REINTENTABLES.map(|c| c.codigo()).join(", "),
                        recibo.que_si_funcionaria.unwrap_or_default()
                    ),
                    id_trabajo: Some(id.clone()),
                }));
            }
            format!("`{}`", recibo.codigo)
        }
    };
    let intentos = rt.dir.join("attempts");
    // H7: `intentos` tiene que ser una carpeta de verdad; un enlace o un fichero no se sigue ni se toca.
    match std::fs::symlink_metadata(&intentos) {
        Ok(m) if m.is_dir() => {}
        Ok(_) => {
            return Ok(Err(Respuesta::Error {
                codigo: "unreadable_state",
                mensaje: format!(
                    "{} is not a folder (it is a link or a file): a retry would put the previous attempt there, so \
                     nothing is moved or deleted. A person has to look at that folder.",
                    intentos.display()
                ),
                id_trabajo: Some(id.clone()),
            }))
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => std::fs::create_dir(&intentos)?,
        Err(e) => return Err(e),
    }
    // D-041 (H5): lo que quede vivo del ámbito que anotó el supervisor del intento viejo se para antes de apartarlo
    // (en dos tiempos); de su estado no se lee nada.
    let parado = anterior
        .as_ref()
        .and_then(|_| crate::disco::leer_acotado(&rt.ambito, 4096, false).ok())
        .map(|b| PathBuf::from(std::ffi::OsString::from_vec(b)))
        .filter(|g| crate::grupo::es_ambito_del_trabajo(g, id) && g.exists());
    if let Some(ambito) = &parado {
        consulta::parar_ambito(n, ambito, Instant::now() + crate::GRACIA_MAX);
    }
    // Numerados del 1 en adelante; con el tope (D-040) faltan los primeros, así que el siguiente es el mayor + 1.
    let mut guardados: Vec<u64> = std::fs::read_dir(&intentos)?
        .flatten()
        .filter_map(|f| f.file_name().to_str().and_then(|s| s.parse().ok()))
        .collect();
    guardados.sort_unstable();
    let k = guardados.last().map_or(1, |u| u + 1);
    let destino = intentos.join(k.to_string());
    std::fs::create_dir(&destino)?;
    for f in std::fs::read_dir(&rt.dir)?.flatten() {
        let nombre = f.file_name();
        let s = nombre.to_string_lossy();
        let se_queda = matches!(s.as_ref(), "attempts" | "close.lock" | "space.lock");
        if !se_queda {
            std::fs::rename(f.path(), destino.join(&nombre))?;
        }
    }
    let copias = RutasTrabajo::en(nueva.to_path_buf()).entradas;
    if copias.exists() {
        std::fs::rename(&copias, &rt.entradas)?;
    }
    std::fs::create_dir(&rt.salida)?;
    let bytes = serde_json::to_vec_pretty(trabajo).expect("the job always converts to JSON");
    escribir_atomico(&rt.peticion, &bytes)?;
    n.guardar_estado(rt, estado)?;
    let _ = quitar_carpeta(nueva);
    n.registrar(
        rt,
        "info",
        &format!("retry requested: the previous attempt ({que}) stays in attempts/{k}/"),
    );
    if let Some(ambito) = &parado {
        n.registrar(
            rt,
            "aviso",
            &format!(
                "before moving it aside, whatever was still alive in the scope {} of the previous attempt was \
                 stopped",
                ambito.display()
            ),
        );
    }
    // D-040 (R11): cada intento guarda sus copias de las entradas; se quedan los INTENTOS_MAX últimos.
    guardados.push(k);
    let sobran = guardados.len().saturating_sub(INTENTOS_MAX);
    for viejo in &guardados[..sobran] {
        match std::fs::remove_dir_all(intentos.join(viejo.to_string())) {
            Ok(()) => n.registrar(
                rt,
                "info",
                &format!("attempts/{viejo}/ deleted: the last {INTENTOS_MAX} are kept"),
            ),
            Err(e) => n.registrar(
                rt,
                "aviso",
                &format!("could not delete attempts/{viejo}/: {e}"),
            ),
        }
    }
    Ok(Ok(cierre))
}

/// Termina de escribir el trabajo en su carpeta temporal (que ya tiene las copias de las entradas), con el cerrojo
/// de cierre cogido, y la publica con un cambio de nombre. `Ok(None)` si ya existía.
fn crear_trabajo(
    n: &Nucleo,
    rt: &RutasTrabajo,
    tmp: &Path,
    trabajo: &Trabajo,
    estado: &EstadoInterno,
) -> io::Result<Option<File>> {
    let resultado = (|| {
        let rtmp = RutasTrabajo::en(tmp.to_path_buf());
        std::fs::create_dir(&rtmp.salida)?;
        abrir_para_cerrojo(&rtmp.espacio)?;
        let cierre = abrir_para_cerrojo(&rtmp.cierre)?;
        if !intentar_cerrojo(&cierre)? {
            return Err(io::Error::other("the lock of a newly created job is taken"));
        }
        let peticion = serde_json::to_vec_pretty(trabajo).expect("the job always converts to JSON");
        escribir_atomico(&rtmp.peticion, &peticion)?;
        n.guardar_estado(&rtmp, estado)?;
        OpenOptions::new()
            .create(true)
            .append(true)
            .open(&rtmp.registro)?;
        Ok(cierre)
    })();
    let cierre = match resultado {
        Ok(c) => c,
        Err(e) => {
            let _ = quitar_carpeta(tmp);
            return Err(e);
        }
    };
    match std::fs::rename(tmp, &rt.dir) {
        Ok(()) => Ok(Some(cierre)),
        Err(_) if rt.dir.exists() => {
            let _ = quitar_carpeta(tmp);
            Ok(None)
        }
        Err(e) => {
            let _ = quitar_carpeta(tmp);
            Err(e)
        }
    }
}

enum Arranque {
    Arrancado,
    /// No arrancó, o no dijo nada en `ESPERA_ARRANQUE` y se le mató (`lanzar` sigue con el cerrojo y cierra).
    Fallo(String),
}

fn soltar_y_esperar(
    n: &Nucleo,
    rt: &RutasTrabajo,
    id: &str,
    cierre: &File,
    sin_tope: bool,
) -> Arranque {
    let mut hijo = match soltar_supervisor(n, rt, id, cierre, sin_tope) {
        Ok(h) => h,
        Err(e) => return Arranque::Fallo(format!("could not run: {e}")),
    };
    let inicio = Instant::now();
    loop {
        if arrancado(rt) {
            recoger(hijo);
            return Arranque::Arrancado;
        }
        match hijo.try_wait() {
            Ok(Some(st)) => {
                return if arrancado(rt) {
                    Arranque::Arrancado
                } else {
                    Arranque::Fallo(describir(st))
                };
            }
            Ok(None) => {}
            Err(e) => return Arranque::Fallo(format!("could not wait for the supervisor: {e}")),
        }
        if inicio.elapsed() > ESPERA_ARRANQUE {
            // Sin `queued` no hay trabajador todavía: basta con matar al hijo.
            let _ = hijo.kill();
            let _ = hijo.wait();
            return Arranque::Fallo(format!(
                "it did not say it was starting within {} s and was killed",
                ESPERA_ARRANQUE.as_secs()
            ));
        }
        std::thread::sleep(Duration::from_millis(2));
    }
}

/// El supervisor es hijo de quien lanza hasta que este sale. Un proceso que vive mucho (`talos-mcp`) lo recoge
/// al acabar, para que no queden zombis.
fn recoger(mut hijo: Child) {
    std::thread::spawn(move || {
        let _ = hijo.wait();
    });
}

fn arrancado(rt: &RutasTrabajo) -> bool {
    leer_estado(rt)
        .map(|e| e.fase != Fase::Lanzando)
        .unwrap_or(false)
}

fn describir(st: ExitStatus) -> String {
    use std::os::unix::process::ExitStatusExt;
    match (st.code(), st.signal()) {
        (Some(c), _) => format!("it exited with code {c}"),
        (_, Some(s)) => format!("it was killed by signal {s}"),
        _ => "it ended without a code".into(),
    }
}

/// Supervisor desligado: nueva sesión, sin terminal, con el cerrojo de cierre heredado. Con tope, dentro de su
/// propio ámbito de systemd con `Delegate=yes`. Sale del binario que está corriendo, no de su ruta (D-037): se
/// hereda un descriptor de `/proc/self/exe` y se ejecuta `/proc/self/fd/<n>` (con `--scope`, `systemd-run` hace
/// `execve` en su mismo proceso, que tiene ese descriptor). Si el fichero de la ruta cambia (un `cargo build`, o
/// quien escriba ahí), los trabajos siguen saliendo del binario que se arrancó.
fn soltar_supervisor(
    n: &Nucleo,
    rt: &RutasTrabajo,
    id: &str,
    cierre: &File,
    sin_tope: bool,
) -> io::Result<Child> {
    let fd = cierre.as_raw_fd();
    let imagen = File::open("/proc/self/exe")?;
    let fd_imagen = imagen.as_raw_fd();
    let programa = PathBuf::from(format!("/proc/self/fd/{fd_imagen}"));
    let mut argumentos: Vec<OsString> = vec![
        "supervise".into(),
        "--state".into(),
        n.rutas.raiz.clone().into_os_string(),
        "--fd-close".into(),
        fd.to_string().into(),
        "--fd-image".into(),
        fd_imagen.to_string().into(),
    ];
    if sin_tope {
        argumentos.push("--without-limit".into());
    }
    if let Some(f) = &n.fusermount {
        argumentos.push("--fusermount".into());
        argumentos.push(f.clone().into_os_string());
    }
    argumentos.push(id.into());
    let mut cmd = if sin_tope {
        let mut c = Command::new(&programa);
        c.args(&argumentos);
        c
    } else {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0);
        let mut c = Command::new(n.systemd_run.as_deref().unwrap_or(Path::new("systemd-run")));
        c.args([
            "--user",
            "--scope",
            "--quiet",
            "--collect",
            "-p",
            "Delegate=yes",
        ])
        .arg(format!(
            "--unit=talos-{}-{}-{nanos}",
            &id[..16],
            std::process::id()
        ))
        .arg(format!("--description=TALOS job {}", &id[..16]))
        .arg("--")
        .arg(&programa)
        .args(&argumentos);
        c
    };
    let registro = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&rt.registro)?;
    cmd.stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(registro);
    // SAFETY: entre fork y exec solo se llaman `setsid` y `fcntl`, seguras tras fork.
    unsafe {
        cmd.pre_exec(move || {
            if libc::setsid() < 0 {
                return Err(io::Error::last_os_error());
            }
            poner_cloexec(fd, false)?;
            poner_cloexec(fd_imagen, false)
        });
    }
    let hijo = cmd.spawn();
    drop(imagen);
    hijo
}
