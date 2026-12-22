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

pub const FORMATO_ARRANQUE: &str = "talos-ventana-arranque/1";
/// Conexiones atendidas a la vez como mucho; las demás esperan en la cola del sistema.
const CONEXIONES_MAX: usize = 64;
/// Conexiones sin plaza a las que se contesta el 503 a la vez; si pasan de aquí, se cierran sin contestar.
const PORTEROS_MAX: usize = 16;
/// Variable para pruebas: el latido de `eventos` en milisegundos (sin ella, 15 s).
pub const VARIABLE_LATIDO: &str = "TALOS_VENTANA_LATIDO_MS";

const USO: &str = "Uso: talos-ventana --proyecto <carpeta> [--estado <carpeta>] [--origen <origen>]… [--puerto <n>]";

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
                .ok_or_else(|| format!("A «{nombre}» le falta su valor. {USO}"))
        };
        match nombre.as_ref() {
            "--proyecto" if proyecto.is_none() => proyecto = Some(PathBuf::from(valor()?)),
            "--estado" if estado.is_none() => estado = Some(PathBuf::from(valor()?)),
            "--puerto" if puerto.is_none() => {
                let v = valor()?;
                let n = v.to_str().and_then(|t| t.parse::<u16>().ok()).ok_or_else(|| {
                    format!(
                        "«--puerto {}» no es un número de puerto (0 a 65535; 0 = el que dé el sistema).",
                        v.to_string_lossy()
                    )
                })?;
                puerto = Some(n);
            }
            "--origen" => {
                let v = valor()?;
                let o = v.to_str().filter(|o| origen_valido(o)).ok_or_else(|| {
                    format!(
                        "«--origen {}» no es un origen de página: tiene que ser esquema://anfitrión[:puerto], sin \
                         ruta ni comodines (por ejemplo talos://ventana o http://127.0.0.1:5173). «null» y «*» no \
                         valen.",
                        v.to_string_lossy()
                    )
                })?;
                origenes.push(o.to_string());
            }
            "--proyecto" | "--estado" | "--puerto" => {
                return Err(format!("«{nombre}» va una sola vez. {USO}"))
            }
            _ => return Err(format!("No sé qué es «{nombre}». {USO}")),
        }
    }
    let proyecto = proyecto.ok_or_else(|| format!("Falta «--proyecto». {USO}"))?;
    Ok(Config {
        proyecto,
        estado,
        origenes,
        puerto: puerto.unwrap_or(0),
    })
}

/// Abre las dos carpetas. Que no existan, no sean carpetas, el estado no tenga `trabajos/` o una quede dentro de la
/// otra: `Err` con el mensaje.
pub fn abrir_carpetas(c: &Config) -> Result<(Carpeta, Option<Carpeta>), String> {
    let proyecto = Carpeta::abrir(&c.proyecto).map_err(|e| {
        format!(
            "La carpeta del proyecto «{}» no existe o no es una carpeta ({e}).",
            c.proyecto.display()
        )
    })?;
    let Some(ruta_estado) = &c.estado else {
        return Ok((proyecto, None));
    };
    let estado = Carpeta::abrir(ruta_estado).map_err(|e| {
        format!(
            "La carpeta de estado «{}» no existe o no es una carpeta ({e}).",
            ruta_estado.display()
        )
    })?;
    if estado.ruta.starts_with(&proyecto.ruta) || proyecto.ruta.starts_with(&estado.ruta) {
        return Err(format!(
            "La carpeta de estado ({}) y la del proyecto ({}) no pueden estar una dentro de la otra: el estado es del \
             núcleo y el proyecto, del diseño.",
            estado.ruta.display(),
            proyecto.ruta.display()
        ));
    }
    if estado.abrir_subcarpeta("trabajos").is_err() {
        return Err(format!(
            "La carpeta de estado «{}» no es una carpeta de estado de TALOS: no tiene trabajos/.",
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
                "{VARIABLE_LATIDO}={} no vale: milisegundos de 1 a 3600000 (sin la variable, 15 s).",
                v.to_string_lossy()
            )
        })
}

/// Las órdenes declaradas con su versión, por el mismo camino que el núcleo (`contratos/ordenes/` y
/// `TALOS_ORDENES_EXTRA`). Si no se pueden leer, ninguna (y se dice en el registro).
pub fn ordenes_declaradas() -> Vec<(String, String)> {
    let extra = std::env::var_os("TALOS_ORDENES_EXTRA")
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
                "no se pueden leer las órdenes declaradas: {}; «salud» las dará vacías",
                r.a_json()
            ));
            Vec::new()
        }
    }
}

fn clave_nueva() -> Result<String, String> {
    let mut b = [0u8; 32];
    getrandom::fill(&mut b)
        .map_err(|e| format!("el generador del sistema no da números al azar ({e})"))?;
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
    std::panic::set_hook(Box::new(|info| registrar(&format!("pánico: {info}"))));
    let args: Vec<OsString> = std::env::args_os().skip(1).collect();
    let preparado = leer_argumentos(&args).and_then(|c| {
        let latido = latido(std::env::var_os(VARIABLE_LATIDO))?;
        let (proyecto, estado) = abrir_carpetas(&c)?;
        let escucha = TcpListener::bind((Ipv4Addr::LOCALHOST, c.puerto)).map_err(|e| {
            format!(
                "No se puede escuchar en 127.0.0.1:{} ({e}): ¿está ocupado?",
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
        Err(e) => return no_arranca(&format!("no se sabe en qué puerto escucha ({e})"), 1),
    };
    let clave = match clave_nueva() {
        Ok(k) => k,
        Err(m) => return no_arranca(&m, 1),
    };
    let mut senales = match signal_hook::iterator::Signals::new([libc::SIGTERM, libc::SIGINT]) {
        Ok(s) => s,
        Err(e) => return no_arranca(&format!("no se pueden atender SIGTERM y SIGINT ({e})"), 1),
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
        salir("la entrada estándar se ha cerrado: salgo");
    });
    std::thread::spawn(move || match senales.forever().next() {
        Some(s) => salir(&format!("señal {s}: salgo")),
        None => salir("las señales ya no se pueden atender: salgo"),
    });
    std::thread::spawn(move || vigilar(&servidor.proyecto.carpeta, &servidor.difusor));
    let linea = json!({
        "formato": FORMATO_ARRANQUE,
        "url": format!("http://127.0.0.1:{puerto}"),
        "clave": clave,
        "version": crate::VERSION,
        "pid": std::process::id(),
    });
    {
        let mut salida = std::io::stdout().lock();
        if writeln!(salida, "{linea}")
            .and_then(|()| salida.flush())
            .is_err()
        {
            return no_arranca(
                "no se puede escribir la línea de arranque en la salida estándar",
                1,
            );
        }
    }
    registrar(&format!(
        "{} escuchando en http://127.0.0.1:{puerto} (proyecto {})",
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
                registrar(&format!("no se pudo aceptar una conexión: {e}"));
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
                .name("ocupado".into())
                .spawn(move || ocupado(servidor, conexion, Some(portero)))
        } else {
            registrar("sin plaza libre ni para contestar 503: se cierra sin responder");
            continue;
        };
        if let Err(e) = hilo {
            // El cierre que no llegó a correr se suelta aquí, y con él la plaza.
            registrar(&format!("no se pudo abrir un hilo para una conexión: {e}"));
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
            "--proyecto",
            "/p",
            "--origen",
            "talos://ventana",
            "--estado",
            "/e",
            "--origen",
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
            leer_argumentos(&args(&["--proyecto", "/p", "--puerto", "8080"]))
                .unwrap()
                .puerto,
            8080
        );
    }

    #[test]
    fn argumentos_que_no_valen_dicen_que_falla() {
        for (a, dice) in [
            (vec![], "Falta «--proyecto»"),
            (vec!["--proyecto"], "le falta su valor"),
            (vec!["--proyecto", "/p", "--proyecto", "/q"], "una sola vez"),
            (
                vec!["--proyecto", "/p", "--puerto", "70000"],
                "no es un número de puerto",
            ),
            (vec!["--proyecto", "/p", "--origen", "*"], "no es un origen"),
            (
                vec!["--proyecto", "/p", "--origen", "null"],
                "no es un origen",
            ),
            (vec!["--proyecto", "/p", "--clave", "x"], "No sé qué es"),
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
        for n in ["aguanta", "encaja", "medir", "se_imprime", "simula"] {
            assert!(nombres.contains(&n), "{nombres:?}");
        }
        assert!(o.iter().all(|(_, v)| talos_contrato::es_version_valida(v)));
    }
}
