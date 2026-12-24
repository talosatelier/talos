//! Núcleo de TALOS: trabajos en disco, turnos, supervisor, estado y cancelar (D-008, D-013).
//!
//! No hay demonio: `lanzar` escribe el trabajo y suelta un supervisor por trabajo; `estado` y `cancelar` solo leen
//! y escriben ficheros. El núcleo no interpreta `datos` de ningún recibo.

pub mod consulta;
pub mod corto;
pub mod cotejar;
pub mod disco;
pub mod ejecutores;
pub mod grupo;
pub mod lanzar;
pub mod old_project;
pub mod ordenes;
pub mod recibos;
pub mod reloj;
pub mod rutas;
pub mod shell;
pub mod supervisor;
pub mod trabajo;

use std::fs::OpenOptions;
use std::io;
use std::os::fd::AsRawFd;
use std::time::Duration;

use talos_contrato::{sha256_hex, validar_recibo, Recibo, Trabajo};

use crate::recibos::{montar_recibo_del_trabajador, recibo_del_nucleo, CodigoNucleo, DatosCierre};
use crate::reloj::Reloj;
use crate::rutas::{Rutas, RutasTrabajo};
use crate::trabajo::{CierrePendiente, EstadoInterno, Fase};

/// Latido más viejo que esto con el supervisor vivo = supervisor colgado: `estado` lo mata y cierra el trabajo.
pub const LATIDO_MAX_POR_DEFECTO: Duration = Duration::from_secs(60);
/// Lo más que espera un supervisor a que haya sitio en el disco para cerrar; después sale y deja el cierre anotado
/// para el siguiente `estado` (`TALOS_MAX_SPACE_WAIT_S`).
pub const ESPERA_SITIO_MAX_POR_DEFECTO: Duration = Duration::from_secs(600);
/// D-036: lo que tiene un trabajo para limpiar entre SIGTERM y `cgroup.kill` al pararlo (`cancelar`, tiempo agotado,
/// cierre sin supervisor). `TALOS_GRACE_S` la cambia (pensada para pruebas; `gracia_s` por orden, pendiente).
pub const GRACIA_POR_DEFECTO: Duration = Duration::from_secs(5);
/// D-041: tope de la gracia (por debajo de los 10 s de `cancelar`, D-025).
pub const GRACIA_MAX: Duration = Duration::from_secs(8);

/// La gracia de D-036: `TALOS_GRACE_S` (segundos enteros) o [`GRACIA_POR_DEFECTO`].
pub fn gracia_del_entorno() -> Duration {
    gracia_de(std::env::var("TALOS_GRACE_S").ok().as_deref())
}

/// D-041 (H6): la gracia de un texto. Sin él, o si no es un entero sin signo, [`GRACIA_POR_DEFECTO`]; si pasa de
/// [`GRACIA_MAX`], el tope. Nunca falla.
pub fn gracia_de(texto: Option<&str>) -> Duration {
    texto
        .and_then(|s| s.trim().parse::<u64>().ok())
        .map(|s| Duration::from_secs(s).min(GRACIA_MAX))
        .unwrap_or(GRACIA_POR_DEFECTO)
}

pub struct Nucleo {
    pub rutas: Rutas,
    pub reloj: Box<dyn Reloj>,
    pub latido_max: Duration,
    pub espera_sitio_max: Duration,
    /// D-036: entre SIGTERM y `cgroup.kill` al parar un trabajo.
    pub gracia: Duration,
    /// La ruta de `systemd-run` (el servidor MCP la resuelve al arrancar, D-039); `None` = por su nombre (la terminal).
    pub systemd_run: Option<std::path::PathBuf>,
    /// D-036: la de `fusermount3` (o `fusermount`), resuelta al arrancar por el servidor MCP y pasada a sus
    /// supervisores; `None` = se busca en el PATH al cerrar.
    pub fusermount: Option<std::path::PathBuf>,
}

impl Nucleo {
    pub fn new(rutas: Rutas, reloj: Box<dyn Reloj>) -> Nucleo {
        Nucleo {
            rutas,
            reloj,
            latido_max: LATIDO_MAX_POR_DEFECTO,
            espera_sitio_max: ESPERA_SITIO_MAX_POR_DEFECTO,
            gracia: GRACIA_POR_DEFECTO,
            systemd_run: None,
            fusermount: None,
        }
    }

    /// Una línea en `log.txt` del trabajo. Si no se puede escribir, se pierde la línea, no el trabajo.
    pub fn registrar(&self, rt: &RutasTrabajo, nivel: &str, mensaje: &str) {
        let linea = format!("{} [{nivel}] {mensaje}", self.reloj.ahora().iso8601());
        let _ = disco::anadir_linea(&rt.registro, &linea);
    }

    pub fn guardar_estado(&self, rt: &RutasTrabajo, e: &EstadoInterno) -> io::Result<()> {
        let bytes = serde_json::to_vec_pretty(e).expect("the state always converts to JSON");
        disco::escribir_atomico(&rt.estado, &bytes)
    }

    /// Publica el recibo y marca el trabajo como acabado. Solo lo llama quien tiene el cerrojo de cierre, y solo
    /// vale lo que publica el núcleo (A1): antes de enlazar `receipt.json` anota su huella en `status.json`, y un
    /// `receipt.json` que ya estuviera y no sea el anotado (lo escribió otro, o es un enlace) se aparta.
    /// `fin_ms` (reloj monótono) es hasta dónde cuenta `segundos`; `None` = ahora (B3: quien cierra sin supervisor da
    /// el último latido anotado). Devuelve el recibo que quedó publicado.
    pub fn cerrar(
        &self,
        rt: &RutasTrabajo,
        e: &mut EstadoInterno,
        recibo: &Recibo,
        fin_ms: Option<i64>,
    ) -> io::Result<Recibo> {
        if let Ok(Some(ya)) = recibo_publicado(rt, e) {
            return Ok(ya);
        }
        // Antes de publicar: quien recibe el recibo encuentra la carpeta del trabajo sin montajes muertos (D-036).
        self.desmontar_restos(rt);
        // `segundos`: desde que el trabajo empezó a correr hasta ahora, que se publica (o hasta `fin_ms`);
        // `segundos_en_cola`: lo que esperó antes. Con el reloj monótono (en otro arranque del sistema no se sabe: 0).
        let mut recibo = recibo.clone();
        let ahora = self.reloj.monotono_ms();
        let tramo = |desde: i64, hasta: i64| ((hasta - desde).max(0) as f64) / 1000.0;
        let fin = fin_ms.map_or(ahora, |f| f.min(ahora));
        recibo.contexto.segundos = e
            .corriendo_monotono_ms
            .map(|c| tramo(c, fin))
            .unwrap_or(0.0);
        recibo.contexto.segundos_en_cola = e
            .lanzado_monotono_ms
            .map(|l| tramo(l, e.corriendo_monotono_ms.unwrap_or(ahora)));
        let recibo = &recibo;
        let bytes = serde_json::to_vec_pretty(recibo).expect("a receipt always converts to JSON");
        let tmp = disco::escribir_temporal(&rt.recibo, &bytes, true)?;
        let antes = (e.fase, e.recibo_sha256.take());
        e.fase = Fase::Acabado;
        e.recibo_sha256 = Some(sha256_hex(&bytes));
        let enlazado = self.guardar_estado(rt, e).and_then(|()| {
            for _ in 0..5 {
                match std::fs::hard_link(&tmp, &rt.recibo) {
                    Ok(()) => return Ok(()),
                    Err(err) if err.kind() == io::ErrorKind::AlreadyExists => {
                        self.apartar_recibo_ajeno(rt)
                    }
                    Err(err) => return Err(err),
                }
            }
            Err(io::Error::other(
                "receipt.json comes back every time it is moved aside",
            ))
        });
        let _ = std::fs::remove_file(&tmp);
        if let Err(err) = enlazado {
            (e.fase, e.recibo_sha256) = antes;
            return Err(err);
        }
        disco::sincronizar_carpeta(&rt.recibo);
        // Quien cierra ya mató lo que quedaba del trabajo: nadie más escribe en sus temporales.
        match std::fs::remove_dir_all(&rt.tmp) {
            Err(err) if err.kind() != io::ErrorKind::NotFound => self.registrar(
                rt,
                "aviso",
                &format!("could not delete the job's tmp/: {err}"),
            ),
            _ => {}
        }
        self.registrar(
            rt,
            "info",
            &format!(
                "receipt published: {} / {}",
                recibo.codigo,
                veredicto(recibo)
            ),
        );
        Ok(recibo.clone())
    }

    /// D-036 (2): lo que quede montado bajo la carpeta del trabajo (un FUSE muerto de un AppImage) se desmonta con
    /// `fusermount -u -z`. Si no hay con qué, o falla, una línea en `log.txt` con la ruta y la orden que lo
    /// arregla. Nunca hace fallar el cierre.
    fn desmontar_restos(&self, rt: &RutasTrabajo) {
        let Ok(mountinfo) = std::fs::read_to_string("/proc/self/mountinfo") else {
            return;
        };
        let carpeta = std::fs::canonicalize(&rt.dir).unwrap_or_else(|_| rt.dir.clone());
        let montajes = disco::montajes_bajo(&mountinfo, &carpeta);
        if montajes.is_empty() {
            return;
        }
        let programa = self.fusermount.clone().or_else(buscar_fusermount);
        for (punto, tipo) in montajes {
            let hecho = match &programa {
                Some(p) => std::process::Command::new(p)
                    .args(["-u", "-z"])
                    .arg(&punto)
                    .stdin(std::process::Stdio::null())
                    .stdout(std::process::Stdio::null())
                    .stderr(std::process::Stdio::piped())
                    .output()
                    .map_err(|e| format!("{} does not start: {e}", p.display()))
                    .and_then(|o| match o.status.success() {
                        true => Ok(()),
                        false => Err(format!(
                            "{} -u -z exited with {}: {}",
                            p.display(),
                            o.status,
                            String::from_utf8_lossy(&o.stderr).trim()
                        )),
                    }),
                None => Err("neither fusermount3 nor fusermount is on the PATH".into()),
            };
            match hecho {
                Ok(()) => self.registrar(
                    rt,
                    "info",
                    &format!(
                        "unmounted {} ({tipo}), left behind by the job",
                        punto.display()
                    ),
                ),
                Err(motivo) => {
                    let orden = match tipo.starts_with("fuse") {
                        true => format!(
                            "{} -u -z '{}'",
                            programa
                                .as_deref()
                                .and_then(|p| p.file_name())
                                .map(|n| n.to_string_lossy().into_owned())
                                .unwrap_or_else(|| "fusermount3".into()),
                            punto.display()
                        ),
                        false => format!("umount -l '{}' (as root)", punto.display()),
                    };
                    self.registrar(
                        rt,
                        "aviso",
                        &format!(
                            "still mounted: {} ({tipo}); it could not be unmounted ({motivo}): fix it with `{orden}`",
                            punto.display()
                        ),
                    )
                }
            }
        }
    }

    /// El recibo que corresponde a un cierre anotado: el del trabajador (leído de nuevo de `output/` con tope y
    /// validado) o el del núcleo con su código. Lo usan el supervisor y quien cierre si el supervisor ya no está.
    pub fn recibo_pendiente(
        &self,
        rt: &RutasTrabajo,
        e: &EstadoInterno,
        trabajo: &Trabajo,
        cp: &CierrePendiente,
    ) -> Recibo {
        let datos = e.datos_cierre(trabajo, &rt.dir);
        let (codigo, mensaje) = match cp.codigo.as_deref() {
            Some(c) => (
                CodigoNucleo::desde(c).unwrap_or(CodigoNucleo::Caida),
                cp.mensaje.clone(),
            ),
            None => match self.recibo_del_trabajador(rt, &datos, cp.segundos) {
                Ok(r) => return r,
                Err(par) => par,
            },
        };
        recibo_del_nucleo(codigo, mensaje, &datos, self.reloj.ahora())
    }

    /// Lee `output/receipt.json` sin seguir enlaces, sin bloquear y con tope, y monta el recibo final. `Err` lleva
    /// el código del núcleo y el mensaje; el detalle va al registro.
    pub fn recibo_del_trabajador(
        &self,
        rt: &RutasTrabajo,
        datos: &DatosCierre<'_>,
        segundos: f64,
    ) -> Result<Recibo, (CodigoNucleo, String)> {
        let bytes = match disco::leer_acotado(&rt.salida_recibo(), RECIBO_TRABAJADOR_MAX, false) {
            Ok(b) => b,
            Err(err) if err.kind() == io::ErrorKind::NotFound => {
                self.registrar(
                    rt,
                    "error",
                    "the worker finished without errors but left no receipt",
                );
                return Err((
                    CodigoNucleo::Caida,
                    "The worker finished without writing its receipt.".into(),
                ));
            }
            Err(err) => {
                self.registrar(rt, "error", &format!("worker's receipt: {err}"));
                let m = if err.kind() == io::ErrorKind::FileTooLarge {
                    format!(
                        "The worker's receipt is over {} MiB: the receipt is small and the details go in the details \
                         folder.",
                        RECIBO_TRABAJADOR_MAX >> 20
                    )
                } else {
                    format!("The worker's receipt cannot be read: {err}.")
                };
                return Err((CodigoNucleo::ReciboInvalido, m));
            }
        };
        montar_recibo_del_trabajador(&bytes, datos, self.reloj.ahora(), segundos).map_err(|fallos| {
            for f in &fallos {
                self.registrar(rt, "error", &format!("worker's receipt: {f}"));
            }
            (
                CodigoNucleo::ReciboInvalido,
                format!(
                    "The worker returned a receipt that does not comply with talos-receipt/1 (failures: {}; details \
                     in log.txt).",
                    fallos.len()
                ),
            )
        })
    }

    /// Un `receipt.json` que no publicó el núcleo no gana: se le cambia el nombre (no se borra, para poder mirarlo).
    fn apartar_recibo_ajeno(&self, rt: &RutasTrabajo) {
        let nombre = format!(
            "receipt.foreign-{}-{}.json",
            self.reloj.ahora().unix_ms,
            std::process::id()
        );
        match std::fs::rename(&rt.recibo, rt.dir.join(&nombre)) {
            Ok(()) => self.registrar(
                rt,
                "error",
                &format!(
                    "there was a receipt.json that the core did not publish: moved aside as {nombre}, it does not \
                     count"
                ),
            ),
            Err(err) => self.registrar(
                rt,
                "error",
                &format!("could not move aside a receipt.json that is not the core's: {err}"),
            ),
        }
    }
}

/// `fusermount3` o, si no, `fusermount`, en las carpetas absolutas del PATH.
fn buscar_fusermount() -> Option<std::path::PathBuf> {
    use std::os::unix::fs::PermissionsExt;
    let path = std::env::var_os("PATH")?;
    ["fusermount3", "fusermount"].iter().find_map(|nombre| {
        std::env::split_paths(&path)
            .filter(|d| d.is_absolute())
            .map(|d| d.join(nombre))
            .find(|c| {
                std::fs::metadata(c)
                    .is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
            })
    })
}

fn veredicto(r: &Recibo) -> String {
    serde_json::to_value(r.veredicto)
        .ok()
        .and_then(|v| v.as_str().map(String::from))
        .unwrap_or_default()
}

/// Tope del recibo que escribe el trabajador en `output/` (A3): el detalle va en la carpeta de detalle.
pub const RECIBO_TRABAJADOR_MAX: u64 = 1 << 20;
/// Tope de lectura de `status.json`, que escribe el núcleo (lo controla el núcleo, pero vive junto al trabajador).
pub const ESTADO_MAX: u64 = 1 << 20;
/// Tope de lectura de `request.json` del trabajo y del recibo publicado (llevan la lista de entradas).
pub const PUBLICADO_MAX: u64 = 32 << 20;
/// Tope de la petición que recibe `lanzar` (B2): 10.000 entradas caben de sobra.
pub const PETICION_MAX: u64 = 8 << 20;
/// Tope del fichero de ejecutores (B2).
pub const EJECUTORES_MAX: u64 = 1 << 20;

/// Un `status.json` que escribió otra versión de TALOS (D-031): otro formato de la familia `talos-estado-interno/`,
/// o el de este binario con campos que no conoce. Quien lo lee no toca nada.
#[derive(Debug)]
pub struct EstadoDeOtraVersion(pub String);

impl std::fmt::Display for EstadoDeOtraVersion {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for EstadoDeOtraVersion {}

/// `true` si el error de [`leer_estado`] es [`EstadoDeOtraVersion`] (y no un estado dañado).
pub fn es_de_otra_version(e: &io::Error) -> bool {
    e.get_ref().is_some_and(|i| i.is::<EstadoDeOtraVersion>())
}

/// Lee `status.json`. Si es de otra versión, el error lleva [`EstadoDeOtraVersion`] ([`es_de_otra_version`]);
/// cualquier otro error (truncado, basura, falta un campo) es un estado dañado.
pub fn leer_estado(rt: &RutasTrabajo) -> io::Result<EstadoInterno> {
    use crate::trabajo::{
        plantilla_estado_interno, FAMILIA_ESTADO_INTERNO, FORMATO_ESTADO_INTERNO,
    };
    let bytes = disco::leer_acotado(&rt.estado, ESTADO_MAX, false)?;
    let danado = |e: serde_json::Error| io::Error::new(io::ErrorKind::InvalidData, e);
    let valor: serde_json::Value = serde_json::from_slice(&bytes).map_err(danado)?;
    let otra = |que: String| {
        io::Error::new(
            io::ErrorKind::InvalidData,
            EstadoDeOtraVersion(format!(
                "{que}; this binary reads “{FORMATO_ESTADO_INTERNO}”"
            )),
        )
    };
    if let Some(campos) = valor.as_object() {
        match campos.get("format").and_then(|f| f.as_str()) {
            Some(f) if f == FORMATO_ESTADO_INTERNO => {
                // A cualquier nivel (R5): un campo nuevo dentro de `ejecutor` también es de otra versión.
                let mut ajenos = vec![];
                crate::trabajo::campos_ajenos(&valor, &plantilla_estado_interno(), "", &mut ajenos);
                if !ajenos.is_empty() {
                    return Err(otra(format!(
                        "it has fields this binary does not know ({})",
                        ajenos.join(", ")
                    )));
                }
            }
            Some(f) if f.starts_with(FAMILIA_ESTADO_INTERNO) => {
                return Err(otra(format!("it is in format “{f}”")))
            }
            // S6: sin `formato` de la familia no es un estado de TALOS de ninguna versión: está dañado.
            _ => {
                let formato = campos
                    .get("format")
                    .map_or("none".into(), |v| v.to_string());
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    format!(
                        "its format ({formato}) is not of the “{FAMILIA_ESTADO_INTERNO}” family"
                    ),
                ));
            }
        }
    }
    serde_json::from_value(valor).map_err(danado)
}

/// D-040: `Some(formato)` si `status.json` es de la familia `talos-estado-interno/` con un número MENOR que el de este
/// binario (lo escribió una versión anterior): un entero sin signo ni ceros delante, de 1 al de este binario − 1. Solo
/// se mira `formato`: lo demás no se interpreta.
pub fn formato_anterior(rt: &RutasTrabajo) -> Option<String> {
    use crate::trabajo::{FAMILIA_ESTADO_INTERNO, FORMATO_ESTADO_INTERNO};
    let bytes = disco::leer_acotado(&rt.estado, ESTADO_MAX, false).ok()?;
    let valor: serde_json::Value = serde_json::from_slice(&bytes).ok()?;
    let formato = valor.get("format")?.as_str()?;
    // H8: un entero escrito sin signo ni ceros delante (`/0`, `/01`, `/+1`, `/1.5` no son «anteriores»).
    let numero = |f: &str| {
        let n = f.strip_prefix(FAMILIA_ESTADO_INTERNO)?;
        let bien = !n.is_empty() && !n.starts_with('0') && n.bytes().all(|c| c.is_ascii_digit());
        bien.then(|| n.parse::<u32>().ok()).flatten()
    };
    (numero(formato)? < numero(FORMATO_ESTADO_INTERNO)?).then(|| formato.to_string())
}

/// Tamaño del hueco de `cierre.reserva`: lo anotado (código, mensaje y segundos) cabe de sobra.
pub const RESERVA_CIERRE: u64 = 4096;

/// Reserva el hueco de `cierre.reserva` con `posix_fallocate`, mientras hay sitio. Después se escribe encima sin
/// pedir sitio nuevo al disco.
pub fn reservar_cierre(rt: &RutasTrabajo) -> io::Result<()> {
    let f = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .open(&rt.reserva)?;
    // SAFETY: `posix_fallocate` sobre un descriptor nuestro; devuelve el error, no toca memoria.
    let r = unsafe { libc::posix_fallocate(f.as_raw_fd(), 0, RESERVA_CIERRE as i64) };
    if r != 0 {
        return Err(io::Error::from_raw_os_error(r));
    }
    Ok(())
}

/// Escribe lo anotado encima del hueco reservado (relleno con espacios hasta el final): no necesita sitio nuevo.
pub fn escribir_cierre_reservado(rt: &RutasTrabajo, cp: &CierrePendiente) -> io::Result<()> {
    use std::os::unix::fs::FileExt;
    let mut bytes = serde_json::to_vec(cp).expect("the note always converts to JSON");
    if bytes.len() as u64 > RESERVA_CIERRE {
        return Err(io::Error::other("the note does not fit in cierre.reserva"));
    }
    bytes.resize(RESERVA_CIERRE as usize, b' ');
    let f = OpenOptions::new().write(true).open(&rt.reserva)?;
    if f.metadata()?.len() < RESERVA_CIERRE {
        return Err(io::Error::other(
            "cierre.reserva does not have its space reserved",
        ));
    }
    f.write_all_at(&bytes, 0)?;
    f.sync_data()
}

/// Lo anotado en `cierre.reserva`, si hay algo entero y legible.
pub fn leer_cierre_reservado(rt: &RutasTrabajo) -> Option<CierrePendiente> {
    let bytes = disco::leer_acotado(&rt.reserva, RESERVA_CIERRE, false).ok()?;
    let texto = std::str::from_utf8(&bytes)
        .ok()?
        .trim_end_matches([' ', '\0']);
    serde_json::from_str(texto).ok()
}

pub fn leer_trabajo(rt: &RutasTrabajo) -> io::Result<Trabajo> {
    let bytes = disco::leer_acotado(&rt.peticion, PUBLICADO_MAX, false)?;
    serde_json::from_slice(&bytes).map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))
}

/// El recibo que publicó el núcleo (A1). `Ok(None)` si todavía no hay ninguno anotado en `status.json` o si el
/// anotado aún no está en disco. `Err` (con el motivo) si hay un `receipt.json` que no vale: no es un fichero
/// regular, no es el que se anotó, no cumple el esquema o es de otro trabajo. Nunca lee más de [`PUBLICADO_MAX`].
pub fn recibo_publicado(rt: &RutasTrabajo, e: &EstadoInterno) -> Result<Option<Recibo>, String> {
    let Some(anotada) = e.recibo_sha256.as_deref() else {
        return Ok(None);
    };
    let bytes = match disco::leer_acotado(&rt.recibo, PUBLICADO_MAX, false) {
        Ok(b) => b,
        Err(err) if err.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(err) => return Err(format!("receipt.json: {err}")),
    };
    if sha256_hex(&bytes) != anotada {
        return Err(
            "receipt.json is not the one the core published (its fingerprint is not the recorded one)".into(),
        );
    }
    let valor: serde_json::Value =
        serde_json::from_slice(&bytes).map_err(|err| format!("receipt.json is not JSON: {err}"))?;
    validar_recibo(&valor)
        .map_err(|f| format!("receipt.json does not comply with the schema: {f:?}"))?;
    if valor.get("job_id").and_then(|v| v.as_str()) != Some(e.id_trabajo.as_str()) {
        return Err("receipt.json belongs to another job".into());
    }
    serde_json::from_value(valor)
        .map(Some)
        .map_err(|err| format!("receipt.json does not fit the type: {err}"))
}

#[cfg(test)]
mod pruebas {
    use super::*;

    /// D-041 (H6): la gracia del entorno nunca hace caer nada: tope 8 s; lo que no es un entero sin signo, 5 s.
    #[test]
    fn la_gracia_del_entorno_tiene_tope_y_lo_raro_da_la_de_serie() {
        let s = Duration::from_secs;
        for (texto, esperada) in [
            (None, s(5)),
            (Some("0"), s(0)),
            (Some("3"), s(3)),
            (Some(" 8 "), s(8)),
            (Some("9"), s(8)),
            (Some("18446744073709551615"), s(8)),
            (Some("99999999999999999999999"), s(5)),
            (Some("-1"), s(5)),
            (Some("2.5"), s(5)),
            (Some("abc"), s(5)),
            (Some(""), s(5)),
        ] {
            assert_eq!(gracia_de(texto), esperada, "{texto:?}");
        }
    }
}
