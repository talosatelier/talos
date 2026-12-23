//! Arranque y vida del servidor (§1): argumentos, carpetas, clave, puerto, la línea de arranque y los tres hilos que
//! lo paran o lo alimentan (entrada estándar cerrada → sale con 0; SIGTERM/SIGINT → sale con 0; el vigilante de
//! cambios). Configuración que no vale → mensaje llano en stderr y salida 2, sin servir nada.

use std::ffi::OsString;
use std::io::{Read, Write};
use std::net::{Ipv4Addr, TcpListener};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use serde_json::json;

use crate::acceso::{origen_valido, Acceso};
use crate::carpeta::Carpeta;
use crate::http::{atender, ocupado, Servidor, LATIDO};
use crate::proyecto::{registrar, vaciar_registro, Proyecto};
use crate::rafagas::{vigilar, Difusor};

pub const FORMATO_ARRANQUE: &str = "talos-app-start/1";
/// Conexiones atendidas a la vez como mucho; las demás esperan en la cola del sistema.
const CONEXIONES_MAX: usize = 64;
/// Conexiones sin plaza a las que se contesta el 503 a la vez; si pasan de aquí, se cierran sin contestar.
const PORTEROS_MAX: usize = 16;
/// Variable para pruebas: el latido de `eventos` en milisegundos (sin ella, 15 s).
pub const VARIABLE_LATIDO: &str = "TALOS_APP_HEARTBEAT_MS";

const USO: &str =
    "Usage: talos-ventana --project <folder> [--state <folder>] [--origin <origin>]… [--port <n>]";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub proyecto: PathBuf,
    pub estado: Option<PathBuf>,
    pub origenes: Vec<String>,
    pub puerto: u16,
}

/// Los argumentos (sin el nombre del programa). `Err`: el mensaje para quien lanzó.
pub fn leer_argumentos(args: &[OsString]) -> Result<Config, String> {
    let mut proyecto = None;
    let mut estado = None;
    let mut origenes = Vec::new();
    let mut puerto = None;
    let mut i = args.iter();
    while let Some(a) = i.next() {
        let nombre = a.to_string_lossy();
        let mut valor = || {
            i.next()
                .cloned()
                .ok_or_else(|| format!("`{nombre}` is missing its value. {USO}"))
        };
        match nombre.as_ref() {
            "--project" if proyecto.is_none() => proyecto = Some(PathBuf::from(valor()?)),
            "--state" if estado.is_none() => estado = Some(PathBuf::from(valor()?)),
            "--port" if puerto.is_none() => {
                let v = valor()?;
                let n = v.to_str().and_then(|t| t.parse::<u16>().ok()).ok_or_else(|| {
                    format!(
                        "`--port {}` is not a port number (0 to 65535; 0 = whichever the system gives).",
                        v.to_string_lossy()
                    )
                })?;
                puerto = Some(n);
            }
            "--origin" => {
                let v = valor()?;
                let o = v.to_str().filter(|o| origen_valido(o)).ok_or_else(|| {
                    format!(
                        "`--origin {}` is not a page origin: it has to be scheme://host[:port], with no path or \
                         wildcards (for example talos://ventana or http://127.0.0.1:5173). `null` and `*` are not \
                         valid.",
                        v.to_string_lossy()
                    )
                })?;
                origenes.push(o.to_string());
            }
            "--project" | "--state" | "--port" => {
                return Err(format!("`{nombre}` goes only once. {USO}"))
            }
            _ => return Err(format!("Unknown argument “{nombre}”. {USO}")),
        }
    }
    let proyecto = proyecto.ok_or_else(|| format!("`--project` is missing. {USO}"))?;
    Ok(Config {
        proyecto,
        estado,
        origenes,
        puerto: puerto.unwrap_or(0),
    })
}

/// Abre las dos carpetas. Que no existan, no sean carpetas, el estado no tenga `jobs/` o una quede dentro de la
/// otra: `Err` con el mensaje.
pub fn abrir_carpetas(c: &Config) -> Result<(Carpeta, Option<Carpeta>), String> {
    let proyecto = Carpeta::abrir(&c.proyecto).map_err(|e| {
        format!(
            "The project folder “{}” does not exist or is not a folder ({e}).",
            c.proyecto.display()
        )
    })?;
    let Some(ruta_estado) = &c.estado else {
        return Ok((proyecto, None));
    };
    let estado = Carpeta::abrir(ruta_estado).map_err(|e| {
        format!(
            "The state folder “{}” does not exist or is not a folder ({e}).",
            ruta_estado.display()
        )
    })?;
    if estado.ruta.starts_with(&proyecto.ruta) || proyecto.ruta.starts_with(&estado.ruta) {
        return Err(format!(
            "The state folder ({}) and the project folder ({}) cannot be one inside the other: the state belongs to \
             the core and the project to the design.",
            estado.ruta.display(),
            proyecto.ruta.display()
        ));
    }
    if estado.abrir_subcarpeta("jobs").is_err() {
        return Err(format!(
            "The state folder “{}” is not a TALOS state folder: it has no jobs/.",
            estado.ruta.display()
        ));
    }
    Ok((proyecto, Some(estado)))
}

/// El latido de `eventos`: [`VARIABLE_LATIDO`] (milisegundos, 1 a 3 600 000) o 15 s.
pub fn latido(valor: Option<OsString>) -> Result<Duration, String> {
    let Some(v) = valor else {
        return Ok(LATIDO);
    };
    v.to_str()
        .and_then(|t| t.parse::<u64>().ok())
        .filter(|n| (1..=3_600_000).contains(n))
        .map(Duration::from_millis)
        .ok_or_else(|| {
            format!(
                "{VARIABLE_LATIDO}={} is not valid: milliseconds from 1 to 3600000 (without the variable, 15 s).",
                v.to_string_lossy()
            )
        })
}

/// Las órdenes declaradas con su versión, por el mismo camino que el núcleo (`contracts/commands/` y
/// `TALOS_EXTRA_COMMANDS`). Si no se pueden leer, ninguna (y se dice en el registro).
pub fn ordenes_declaradas() -> Vec<(String, String)> {
    let extra = std::env::var_os("TALOS_EXTRA_COMMANDS")
        .filter(|v| !v.is_empty())
        .map(PathBuf::from);
    match talos_nucleo::ordenes::catalogo(extra.as_deref()) {
        Ok(c) => c
            .ordenes()
            .iter()
            .map(|o| (o.declaracion.nombre.clone(), o.declaracion.version.clone()))
            .collect(),
        Err(r) => {
            registrar(&format!(
                "the declared commands cannot be read: {}; `/api/v1/health` will give them empty",
                r.a_json()
            ));
            Vec::new()
        }
    }
}

fn clave_nueva() -> Result<String, String> {
    let mut b = [0u8; 32];
    getrandom::fill(&mut b)
        .map_err(|e| format!("the system generator gives no random numbers ({e})"))?;
    Ok(talos_contrato::hex(&b))
}

/// Lo que se espera a que el registro escriba lo pendiente antes de salir (sin registro, nada: §8.1).
const VACIAR_AL_SALIR: Duration = Duration::from_millis(200);

/// No arranca: el mensaje al registro y el código de salida.
fn no_arranca(mensaje: &str, codigo: i32) -> i32 {
    registrar(mensaje);
    vaciar_registro(Duration::from_secs(1));
    codigo
}

/// Sale con 0 tras apuntar por qué. Apuntarlo no puede impedir salir: `registrar` no espera ni entra en pánico.
fn salir(por_que: &str) -> ! {
    registrar(por_que);
    vaciar_registro(VACIAR_AL_SALIR);
    std::process::exit(0)
}

/// Todo el programa. Devuelve el código de salida si no llega a servir (los caminos normales salen desde sus hilos).
pub fn principal() -> i32 {
    // Un pánico apunta su mensaje por el registro (que no espera) y no directamente en stderr, que puede estar roto o
    // atascado.
    std::panic::set_hook(Box::new(|info| registrar(&format!("panic: {info}"))));
    let args: Vec<OsString> = std::env::args_os().skip(1).collect();
    let preparado = leer_argumentos(&args).and_then(|c| {
        let latido = latido(std::env::var_os(VARIABLE_LATIDO))?;
        let (proyecto, estado) = abrir_carpetas(&c)?;
        if let Some(said) = proyecto.old_project() {
            return Err(said);
        }
        let escucha = TcpListener::bind((Ipv4Addr::LOCALHOST, c.puerto)).map_err(|e| {
            format!(
                "Cannot listen on 127.0.0.1:{} ({e}): is it in use?",
                c.puerto
            )
        })?;
        Ok((c, latido, proyecto, estado, escucha))
    });
    let (config, latido, proyecto, estado, escucha) = match preparado {
        Ok(p) => p,
        Err(m) => return no_arranca(&m, 2),
    };
    let puerto = match escucha.local_addr() {
        Ok(a) => a.port(),
        Err(e) => {
            return no_arranca(
                &format!("there is no way to know which port it is listening on ({e})"),
                1,
            )
        }
    };
    let clave = match clave_nueva() {
        Ok(k) => k,
        Err(m) => return no_arranca(&m, 1),
    };
    let mut senales = match signal_hook::iterator::Signals::new([libc::SIGTERM, libc::SIGINT]) {
        Ok(s) => s,
        Err(e) => return no_arranca(&format!("SIGTERM and SIGINT cannot be handled ({e})"), 1),
    };
    let servidor: &'static Servidor = Box::leak(Box::new(Servidor {
        proyecto: Proyecto::new(proyecto, estado, ordenes_declaradas()),
        difusor: Difusor::new(),
        acceso: Acceso {
            puerto,
            clave: clave.clone(),
            origenes: config.origenes,
        },
        latido,
        oyentes: AtomicUsize::new(0),
    }));
    // Muere con quien lo lanzó: cuando se cierra su entrada estándar, sale con 0.
    std::thread::spawn(|| {
        let mut entrada = std::io::stdin().lock();
        let mut trozo = [0u8; 256];
        while matches!(entrada.read(&mut trozo), Ok(n) if n > 0) {}
        salir("standard input has closed: exiting");
    });
    std::thread::spawn(move || match senales.forever().next() {
        Some(s) => salir(&format!("signal {s}: exiting")),
        None => salir("signals can no longer be handled: exiting"),
    });
    std::thread::spawn(move || vigilar(&servidor.proyecto.carpeta, &servidor.difusor));
    let linea = json!({
        "format": FORMATO_ARRANQUE,
        "url": format!("http://127.0.0.1:{puerto}"),
        "key": clave,
        "version": crate::VERSION,
        "pid": std::process::id(),
    });
    {
        let mut salida = std::io::stdout().lock();
        if writeln!(salida, "{linea}")
            .and_then(|()| salida.flush())
            .is_err()
        {
            return no_arranca("the start line cannot be written to standard output", 1);
        }
    }
    registrar(&format!(
        "{} listening on http://127.0.0.1:{puerto} (project {})",
        crate::VERSION,
        servidor.proyecto.carpeta.ruta.display()
    ));
    let activas: &'static AtomicUsize = Box::leak(Box::new(AtomicUsize::new(0)));
    let porteros: &'static AtomicUsize = Box::leak(Box::new(AtomicUsize::new(0)));
    // Nunca se deja de aceptar (§8.8): sin plaza, 503 `ocupado`.
    loop {
        let conexion = match escucha.accept() {
            Ok((c, _)) => c,
            Err(e) => {
                registrar(&format!("a connection could not be accepted: {e}"));
                std::thread::sleep(Duration::from_millis(10));
                continue;
            }
        };
        // La plaza se devuelve al acabar, también si `atender` entra en pánico.
        let hilo = if let Some(plaza) = Plaza::tomar(activas, CONEXIONES_MAX) {
            std::thread::Builder::new()
                .name("conexion".into())
                .spawn(move || atender(servidor, conexion, Some(plaza)))
        } else if let Some(portero) = Plaza::tomar(porteros, PORTEROS_MAX) {
            std::thread::Builder::new()
                .name("busy".into())
                .spawn(move || ocupado(servidor, conexion, Some(portero)))
        } else {
            registrar("no free slot even to answer 503: closing without answering");
            continue;
        };
        if let Err(e) = hilo {
            // El cierre que no llegó a correr se suelta aquí, y con él la plaza.
            registrar(&format!(
                "a thread could not be opened for a connection: {e}"
            ));
        }
    }
}

/// Una plaza de un tope (conexiones, oyentes de eventos, respuestas de ocupado): se toma si queda alguna y se
/// devuelve al soltarse (también en un pánico).
pub struct Plaza<'a>(&'a AtomicUsize);

impl<'a> Plaza<'a> {
    /// Una plaza de `activas` si hay menos de `tope`.
    pub fn tomar(activas: &'a AtomicUsize, tope: usize) -> Option<Plaza<'a>> {
        let mut n = activas.load(Ordering::SeqCst);
        while n < tope {
            match activas.compare_exchange_weak(n, n + 1, Ordering::SeqCst, Ordering::SeqCst) {
                Ok(_) => return Some(Plaza(activas)),
                Err(ahora) => n = ahora,
            }
        }
        None
    }
}

impl Drop for Plaza<'_> {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::SeqCst);
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn una_conexion_que_entra_en_panico_devuelve_su_plaza() {
        let activas: &'static AtomicUsize = Box::leak(Box::new(AtomicUsize::new(0)));
        let r = std::thread::spawn(move || {
            let _plaza = Plaza::tomar(activas, 1).unwrap();
            assert_eq!(activas.load(Ordering::SeqCst), 1);
            assert!(Plaza::tomar(activas, 1).is_none());
            panic!("pánico de prueba");
        })
        .join();
        assert!(r.is_err());
        assert_eq!(activas.load(Ordering::SeqCst), 0);
    }

    fn args(a: &[&str]) -> Vec<OsString> {
        a.iter().map(OsString::from).collect()
    }

    #[test]
    fn los_argumentos_dan_la_configuracion_con_puerto_cero_de_serie() {
        let c = leer_argumentos(&args(&[
            "--project",
            "/p",
            "--origin",
            "talos://ventana",
            "--state",
            "/e",
            "--origin",
            "http://127.0.0.1:5173",
        ]))
        .unwrap();
        assert_eq!(
            c,
            Config {
                proyecto: "/p".into(),
                estado: Some("/e".into()),
                origenes: vec!["talos://ventana".into(), "http://127.0.0.1:5173".into()],
                puerto: 0,
            }
        );
        assert_eq!(
            leer_argumentos(&args(&["--project", "/p", "--port", "8080"]))
                .unwrap()
                .puerto,
            8080
        );
    }

    #[test]
    fn argumentos_que_no_valen_dicen_que_falla() {
        for (a, dice) in [
            (vec![], "`--project` is missing"),
            (vec!["--project"], "is missing its value"),
            (vec!["--project", "/p", "--project", "/q"], "only once"),
            (
                vec!["--project", "/p", "--port", "70000"],
                "is not a port number",
            ),
            (
                vec!["--project", "/p", "--origin", "*"],
                "is not a page origin",
            ),
            (
                vec!["--project", "/p", "--origin", "null"],
                "is not a page origin",
            ),
            (vec!["--project", "/p", "--key", "x"], "Unknown argument"),
        ] {
            let e = leer_argumentos(&args(&a)).unwrap_err();
            assert!(e.contains(dice), "{a:?}: {e}");
        }
    }

    #[test]
    fn el_latido_de_las_pruebas_tiene_que_ser_un_numero_de_milisegundos() {
        assert_eq!(latido(None).unwrap(), Duration::from_secs(15));
        assert_eq!(
            latido(Some("250".into())).unwrap(),
            Duration::from_millis(250)
        );
        for malo in ["0", "-1", "x", "", "3600001"] {
            assert!(latido(Some(malo.into())).is_err(), "{malo}");
        }
    }

    #[test]
    fn las_ordenes_declaradas_salen_de_contratos_con_su_version() {
        let o = ordenes_declaradas();
        let nombres: Vec<&str> = o.iter().map(|(n, _)| n.as_str()).collect();
        for n in ["holds", "fits", "measure", "prints", "simulate"] {
            assert!(nombres.contains(&n), "{nombres:?}");
        }
        assert!(o.iter().all(|(_, v)| talos_contrato::es_version_valida(v)));
    }
}
